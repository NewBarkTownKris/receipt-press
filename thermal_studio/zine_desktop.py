"""Run the standalone zine editor in a native Qt window on this computer."""

import errno
import json
import os
import socket
import sys
import threading
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QEvent, QLockFile, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWebEngineCore import (
    QWebEngineDownloadRequest, QWebEngineLoadingInfo, QWebEnginePage, QWebEngineProfile,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMainWindow, QMessageBox

from .web_server import ReceiptServer


APP_NAME = "Thermal Zine Studio"
LOOPBACK = "127.0.0.1"


class DesktopServer(ReceiptServer):
    # The saved origin must belong to this process whenever the editor is open.
    allow_reuse_port = False
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


@contextmanager
def local_editor(data_dir):
    """Keep the same private browser origin across sessions so IndexedDB survives."""
    data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = QLockFile(str(data_dir / "studio.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        if lock.error() == QLockFile.LockError.LockFailedError:
            raise RuntimeError("Thermal Zine Studio is already open. Switch to its existing window.")
        raise OSError(f"Cannot lock the studio data folder at {data_dir}.")
    try:
        port_file = data_dir / "loopback-port.txt"
        port = 0
        if port_file.exists():
            raw = port_file.read_text(encoding="ascii").strip()
            if not raw.isascii() or not raw.isdecimal() or not 1 <= int(raw) <= 65535:
                raise ValueError(f"The saved editor port in {port_file} is invalid.")
            port = int(raw)
        try:
            server = DesktopServer((LOOPBACK, port), standalone_zine=True)
        except OSError as exc:
            if port and exc.errno in {errno.EADDRINUSE, errno.EACCES, 10013, 10048}:
                raise RuntimeError(f"Local port {port} is unavailable. Close the program using it "
                                   "and reopen the studio to access your print queue.") from exc
            raise
        with server:
            if not port:
                temporary = port_file.with_suffix(".tmp")
                temporary.write_text(str(server.server_port) + "\n", encoding="ascii")
                temporary.replace(port_file)
            listener = threading.Thread(target=server.serve_forever, args=(0.15,), name="zine-editor")
            listener.start()
            try:
                health = HTTPConnection(LOOPBACK, server.server_port, timeout=4)
                try:
                    health.request("GET", "/healthz")
                    response = health.getresponse()
                    if response.status != 200 or json.loads(response.read()) != {"status": "ok"}:
                        raise RuntimeError("The local zine editor could not start.")
                finally:
                    health.close()
                yield QUrl(f"http://{LOOPBACK}:{server.server_port}/")
            finally:
                server.shutdown()
                listener.join()
    finally:
        lock.unlock()


class StudioPage(QWebEnginePage):
    def __init__(self, profile, parent, home):
        super().__init__(profile, parent)
        self.home = home
        self.newWindowRequested.connect(self.open_link)

    def acceptNavigationRequest(self, url, navigation_type, is_main_frame):
        if (is_main_frame and url.scheme() == "http" and url.host() == LOOPBACK
                and url.port() == self.home.port() and not url.userInfo()
                and url.path() in {"/", "/zine", "/zine/"}):
            return True
        if (is_main_frame and navigation_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked
                and url.scheme() in {"http", "https"}):
            QDesktopServices.openUrl(url)
        return False

    def open_link(self, request):
        if request.isUserInitiated() and request.requestedUrl().scheme() in {"http", "https"}:
            QDesktopServices.openUrl(request.requestedUrl())


class StudioWindow(QMainWindow):
    def __init__(self, profile, home):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        available = self.screen().availableGeometry()
        self.resize(min(1240, available.width()), min(850, available.height()))
        self.printer = None
        self.downloads = set()
        self.close_pending = False
        self.export_dir = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation))
        self.view = QWebEngineView(self)
        self.setCentralWidget(self.view)
        page = StudioPage(profile, self.view, home)
        self.view.setPage(page)
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.view.printRequested.connect(self.print_queue)
        self.view.printFinished.connect(self.print_finished)
        profile.downloadRequested.connect(self.save_download)
        page.loadingChanged.connect(self.loading_changed)
        page.renderProcessTerminated.connect(self.renderer_stopped)
        self.view.load(home)

    def notify(self, message):
        self.view.page().runJavaScript(f"if (typeof status === 'function') status({json.dumps(message)});")

    def save_download(self, request):
        if request.page() != self.view.page() or request.isSavePageDownload():
            request.cancel()
            return
        name = Path(request.suggestedFileName()).name or "thermal-zine"
        filters = {".png": "PNG image (*.png)", ".json": "Zine project (*.json)"}
        selected, _ = QFileDialog.getSaveFileName(self, "Export from Thermal Zine Studio",
                                                  str(self.export_dir / name),
                                                  filters.get(Path(name).suffix.lower(), "All files (*)"))
        if not selected:
            request.cancel()
            self.notify("Export canceled")
            return
        destination = Path(selected)
        self.export_dir = destination.parent
        request.setDownloadDirectory(str(destination.parent))
        request.setDownloadFileName(destination.name)
        self.downloads.add(request)
        request.isFinishedChanged.connect(self.download_finished)
        request.accept()

    def download_finished(self):
        request = self.sender()
        if not request.isFinished():
            return
        self.downloads.discard(request)
        if request.state() == QWebEngineDownloadRequest.DownloadState.DownloadInterrupted:
            QMessageBox.warning(self, "Export failed", request.interruptReasonString())
        elif request.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
            self.notify("Saved " + request.downloadFileName())
        request.deleteLater()
        self.finish_pending_close()

    def print_queue(self):
        if self.printer is not None:
            return
        # WebEngine renders asynchronously and borrows the printer until printFinished.
        self.printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        self.printer.setDocName(APP_NAME)
        if self.printer.outputFormat() == QPrinter.OutputFormat.PdfFormat:
            self.printer.setResolution(360)
        dialog = QPrintDialog(self.printer, self)
        dialog.setWindowTitle("Print zine queue")
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.view.setEnabled(False)
            self.view.print(self.printer)
        else:
            self.printer = None
            self.finish_pending_close()
        dialog.deleteLater()

    def print_finished(self, success):
        self.printer = None
        self.view.setEnabled(True)
        if not success:
            QMessageBox.warning(self, "Print failed", "The selected printer could not finish the job.")
        self.finish_pending_close()

    def finish_pending_close(self):
        if self.close_pending and self.printer is None and not self.downloads:
            QTimer.singleShot(0, self.close)

    def closeEvent(self, event):
        if self.printer is not None or self.downloads:
            self.close_pending = True
            event.ignore()
            return
        super().closeEvent(event)

    def loading_changed(self, info):
        if info.status() == QWebEngineLoadingInfo.LoadStatus.LoadFailedStatus and info.url() == self.view.page().home:
            self.retry_editor("The editor could not load its local page. " + info.errorString())

    def renderer_stopped(self, termination_status, code):
        self.retry_editor("The editor stopped. Reload it to continue editing.")

    def retry_editor(self, message):
        if self.isVisible() and not self.close_pending:
            buttons = QMessageBox.StandardButton
            answer = QMessageBox.warning(self, APP_NAME, message, buttons.Retry | buttons.Close)
            if answer == buttons.Retry:
                self.view.reload()
            else:
                self.close()


def run_window(app, data_dir, cache_dir, home):
    profile = QWebEngineProfile("zine-studio", app)
    profile.setPersistentStoragePath(str(data_dir / "browser"))
    profile.setCachePath(str(cache_dir / "browser-cache"))
    try:
        window = StudioWindow(profile, home)
        try:
            window.show()
            return app.exec()
        finally:
            # Release the page before its named profile flushes IndexedDB and cookies.
            window.deleteLater()
            QCoreApplication.sendPostedEvents(window, QEvent.Type.DeferredDelete)
    finally:
        profile.deleteLater()
        QCoreApplication.sendPostedEvents(profile, QEvent.Type.DeferredDelete)


def main():
    app = QApplication(sys.argv)
    app.setOrganizationName(APP_NAME)
    app.setApplicationName(APP_NAME)
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("zine_icon.png"))))
    locations = QStandardPaths.StandardLocation
    custom_dir = os.getenv("THERMAL_ZINE_STUDIO_DATA_DIR")
    data_dir = Path(custom_dir) if custom_dir else Path(QStandardPaths.writableLocation(locations.AppLocalDataLocation))
    cache_dir = data_dir if custom_dir else Path(QStandardPaths.writableLocation(locations.CacheLocation))
    try:
        with local_editor(data_dir) as home:
            return run_window(app, data_dir, cache_dir, home)
    except (HTTPException, OSError, RuntimeError, ValueError) as exc:
        QMessageBox.critical(None, APP_NAME, str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
