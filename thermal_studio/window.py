"""Interactive desktop editor for one receipt image at a time."""

from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import asdict
from math import remainder
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSettings, QTimer, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSlider, QStylePainter, QToolButton,
    QVBoxLayout, QWidget,
)

from . import APP_NAME
from .imaging import DPI, HEAD_DOTS, Settings, load_image, original_on_paper, render
from .preview import ReceiptPreview, ZOOM_LEVELS, tone_strip
from .printer import prepare_receipt, print_receipt


MODES = {
    "photo": ("Photo dither", "Smooth shading for photographs and gradients."),
    "ordered": ("Ordered dither", "A regular dot pattern for shaded illustrations."),
    "threshold": ("Black & white threshold", "A sharp cutoff for logos, lettering and line art."),
}
FILE_TYPES = "Images (*.png *.jpg *.jpeg *.jfif *.webp *.tif *.tiff *.gif *.bmp *.avif);;All files (*)"


def label(text, name):
    widget = QLabel(text)
    widget.setObjectName(name)
    return widget


class ElidedLabel(QLabel):
    """Keep the full accessible text while drawing within the allocated width."""

    def __init__(self, name):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def paintEvent(self, event):
        rect = self.contentsRect()
        text = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideMiddle, rect.width())
        painter = QStylePainter(self)
        painter.drawItemText(rect, self.alignment(), self.palette(), self.isEnabled(), text,
                             QPalette.ColorRole.WindowText)


def panel(name, layout_type, margins, spacing):
    widget = QWidget()
    widget.setObjectName(name)
    layout = layout_type(widget)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return widget, layout


class Slider(QWidget):
    def __init__(self, title, low, high, value, unit=""):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        row = QHBoxLayout()
        caption = label(title, "fieldLabel")
        row.addWidget(caption)
        row.addStretch()
        readout = label("", "sliderValue")
        row.addWidget(readout)
        layout.addLayout(row)
        self.control = QSlider(Qt.Orientation.Horizontal)
        self.control.setRange(low, high)
        self.control.setValue(value)
        self.control.setAccessibleName(title)
        caption.setBuddy(self.control)
        self.control.valueChanged.connect(lambda n: readout.setText(
            f"{n:+d}" if title == "Darkness" and n else f"{n}{unit}"))
        readout.setText(f"{value}{unit}")
        layout.addWidget(self.control)


class Events(QObject):
    rendered = Signal(int, object, str)
    printed = Signal(str, str)


class Studio(QMainWindow):
    def __init__(self, path=None):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon.fromTheme("printer"))
        self.setMinimumSize(620, 380)
        available = self.screen().availableGeometry()
        self.resize(min(1080, available.width()), min(755, available.height() - 48))
        self.setAcceptDrops(True)
        self.source = tone_strip()
        self.path = None
        self.receipt = None
        self.source_proof = None
        self.revision = 0
        self.future = None
        self.printing = False
        # Keep the existing settings file across the application rename.
        self.preferences = QSettings("Bumblebee", "Thermal Print Studio")
        self.work = ThreadPoolExecutor(max_workers=1, thread_name_prefix="receipt-preview")
        self.spool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="receipt-print")
        self.events = Events(self)
        self.events.rendered.connect(self.rendered)
        self.events.printed.connect(self.printed)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(65)
        self.timer.timeout.connect(self.start_render)
        self.build_ui()
        self.restore_tones()
        self.set_source(self.source, None)
        if path:
            self.open_path(path)

    def build_ui(self):
        root, stack = panel("studio", QVBoxLayout, (0, 0, 0, 0), 0)
        self.setCentralWidget(root)
        head, row = panel("header", QHBoxLayout, (24, 15, 22, 15), 12)
        titles = QVBoxLayout()
        titles.setSpacing(3)
        titles.addWidget(label(APP_NAME, "appTitle"))
        titles.addWidget(label("Epson TM-T70II · 80 mm receipt printer", "subtitle"))
        row.addLayout(titles)
        row.addStretch()
        open_button = QToolButton()
        open_button.setText("Open image…")
        open_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        open_button.setToolTip("Open an image (Ctrl+O), or drop a file into the window")
        menu = QMenu(open_button)
        menu.addAction("Open tone test strip", lambda: self.set_source(tone_strip(), None))
        open_button.setMenu(menu)
        open_button.clicked.connect(self.choose_image)
        row.addWidget(open_button)
        stack.addWidget(head)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        stage, stage_layout = panel("workspace", QVBoxLayout, (0, 0, 0, 0), 0)
        bar, bar_layout = panel("previewBar", QHBoxLayout, (10, 8, 10, 8), 4)
        self.preview_heading = label("Receipt preview", "sectionTitle")
        self.preview_heading.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bar_layout.addWidget(self.preview_heading, 1)
        bar_layout.addStretch()
        self.preview = ReceiptPreview()
        self.preview.setToolTip("Drag to pan. Scroll to move, or hold Ctrl and scroll to zoom.")
        self.navigation, nav_layout = panel("previewNavigation", QHBoxLayout, (0, 0, 0, 0), 4)
        self.view = QComboBox()
        self.view.addItems(["Print result", "Original"])
        self.view.setAccessibleName("Preview image")
        nav_layout.addWidget(self.view)
        self.zoom_out = self.zoom_button(-1)
        nav_layout.addWidget(self.zoom_out)
        self.zoom = QComboBox()
        self.zoom.addItem("Fit receipt", "fit")
        self.zoom.addItem("Fit width", "width")
        for percent in ZOOM_LEVELS:
            self.zoom.addItem(f"{percent}%", str(percent))
        self.zoom.setAccessibleName("Preview zoom")
        self.zoom.setToolTip("Preview magnification. At 100%, each printer dot fills one logical pixel.")
        nav_layout.addWidget(self.zoom)
        self.zoom_in = self.zoom_button(1)
        nav_layout.addWidget(self.zoom_in)
        bar_layout.addWidget(self.navigation)
        bar.installEventFilter(self)
        stage_layout.addWidget(bar)
        stage_layout.addWidget(self.preview, 1)
        self.info = label("", "paperInfo")
        self.info.setWordWrap(True)
        stage_layout.addWidget(self.info)
        body.addWidget(stage, 1)
        body.addWidget(self.build_controls())
        stack.addLayout(body, 1)

        foot, actions = panel("footer", QHBoxLayout, (20, 12, 20, 12), 10)
        self.feedback = ElidedLabel("feedback")
        actions.addWidget(self.feedback, 1)
        self.save_button = QPushButton("Save PNG…")
        self.save_button.clicked.connect(self.save_png)
        self.print_button = QPushButton()
        self.print_button.setObjectName("primary")
        self.print_button.clicked.connect(self.submit)
        actions.addWidget(self.save_button)
        actions.addWidget(self.print_button)
        stack.addWidget(foot)
        self.view.currentIndexChanged.connect(self.show_proof)
        self.zoom.currentIndexChanged.connect(lambda i: self.preview.set_zoom(self.zoom.itemData(i)))
        self.preview.zoomChanged.connect(lambda mode: self.zoom.setCurrentIndex(self.zoom.findData(mode)))
        self.preview.zoomStepsAvailable.connect(self.enable_zoom_buttons)
        for key, slot in [(QKeySequence.StandardKey.Open, self.choose_image),
                          (QKeySequence.StandardKey.SaveAs, self.save_png),
                          (QKeySequence.StandardKey.Print, self.submit),
                          (QKeySequence.StandardKey.ZoomIn, lambda: self.preview.step_zoom(1)),
                          (QKeySequence.StandardKey.ZoomOut, lambda: self.preview.step_zoom(-1))]:
            QShortcut(QKeySequence(key), self, activated=slot)

    def zoom_button(self, direction):
        name = "Zoom in" if direction > 0 else "Zoom out"
        button = QToolButton()
        button.setProperty("zoomStep", True)
        button.setText("+" if direction > 0 else "−")
        button.setAccessibleName(name)
        button.setToolTip(name)
        button.setFixedWidth(29)
        button.clicked.connect(lambda: self.preview.step_zoom(direction))
        return button

    def enable_zoom_buttons(self, can_reduce, can_enlarge):
        self.zoom_out.setEnabled(can_reduce)
        self.zoom_in.setEnabled(can_enlarge)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched.objectName() == "previewBar":
            layout = watched.layout()
            space = layout.contentsRect().width() - self.navigation.sizeHint().width() - layout.spacing() * 2
            self.preview_heading.setVisible(space >= self.preview_heading.sizeHint().width())
        return super().eventFilter(watched, event)

    def build_controls(self):
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFixedWidth(300)
        side, form = panel("sidebar", QVBoxLayout, (20, 18, 20, 15), 10)
        self.filename = ElidedLabel("filename")
        self.fileinfo = label("", "detail")
        form.addWidget(self.filename)
        form.addWidget(self.fileinfo)
        form.addSpacing(7)
        form.addWidget(label("Size & rotation", "sectionTitle"))
        self.width = Slider("Print width", 10, 100, 100, "%")
        form.addWidget(self.width)
        turn = QHBoxLayout()
        self.rotate_left = QPushButton("Rotate left")
        self.rotate_left.setIcon(QIcon.fromTheme("object-rotate-left"))
        self.rotate_left.setToolTip("Turn the image 90° counterclockwise")
        self.rotate_left.clicked.connect(lambda: self.set_rotation(self.rotation.value() - 90))
        self.rotate_right = QPushButton("Rotate right")
        self.rotate_right.setIcon(QIcon.fromTheme("object-rotate-right"))
        self.rotate_right.setToolTip("Turn the image 90° clockwise")
        self.rotate_right.clicked.connect(lambda: self.set_rotation(self.rotation.value() + 90))
        turn.addWidget(self.rotate_left)
        turn.addWidget(self.rotate_right)
        form.addLayout(turn)
        angle_row = QHBoxLayout()
        angle_label = label("Angle", "fieldLabel")
        angle_row.addWidget(angle_label)
        angle_row.addStretch()
        self.rotation = QDoubleSpinBox()
        self.rotation.setAccessibleName("Image rotation angle")
        self.rotation.setToolTip("Positive angles turn clockwise. Enter 0° for the original orientation.")
        self.rotation.setDecimals(1)
        self.rotation.setRange(-180, 180)
        self.rotation.setSingleStep(0.1)
        self.rotation.setSuffix("°")
        angle_label.setBuddy(self.rotation)
        angle_row.addWidget(self.rotation)
        form.addLayout(angle_row)
        form.addSpacing(8)
        form.addWidget(label("Tone & detail", "sectionTitle"))
        self.mode = QComboBox()
        self.mode.setAccessibleName("Halftone method")
        for value, (name, _) in MODES.items():
            self.mode.addItem(name, value)
        self.method_hint = label("", "detail")
        self.method_hint.setWordWrap(True)
        form.addWidget(self.mode)
        form.addWidget(self.method_hint)
        self.auto = QCheckBox("Auto levels")
        self.auto.setToolTip("Stretch the image’s light and dark tones to the available range")
        form.addWidget(self.auto)
        self.darkness = Slider("Darkness", -100, 100, 0)
        self.contrast = Slider("Contrast", 50, 200, 100, "%")
        self.threshold = Slider("Threshold", 0, 255, 128)
        self.sliders = dict(scale_percent=self.width, darkness=self.darkness,
                            contrast=self.contrast, threshold=self.threshold)
        for item in (self.darkness, self.contrast, self.threshold):
            form.addWidget(item)
        form.addStretch()
        reset = QPushButton("Reset adjustments")
        reset.clicked.connect(lambda: self.apply_settings(Settings()))
        form.addWidget(reset)
        for item in self.sliders.values():
            item.control.valueChanged.connect(self.changed)
        self.mode.currentIndexChanged.connect(self.changed)
        self.auto.toggled.connect(self.changed)
        self.rotation.valueChanged.connect(self.changed)
        scroll.setWidget(side)
        return scroll

    def settings(self):
        numbers = {key: item.control.value() for key, item in self.sliders.items()}
        return Settings(**numbers, mode=self.mode.currentData(), rotation=self.rotation.value(),
                        auto_levels=self.auto.isChecked())

    def set_rotation(self, degrees):
        self.rotation.setValue(remainder(degrees, 360))

    def apply_settings(self, settings):
        for name, item in self.sliders.items():
            item.control.setValue(getattr(settings, name))
        self.mode.setCurrentIndex(self.mode.findData(settings.mode))
        self.set_rotation(settings.rotation)
        self.auto.setChecked(settings.auto_levels)
        self.changed()

    def restore_tones(self):
        values = asdict(Settings())
        try:
            for key in values.keys() - {"rotation"}:
                values[key] = self.preferences.value(key, values[key], type=type(values[key]))
            if values["mode"] not in MODES:
                values["mode"] = "photo"
            self.apply_settings(Settings(**values))
        except (TypeError, ValueError):
            self.apply_settings(Settings())

    def choose_image(self):
        file, _ = QFileDialog.getOpenFileName(self, "Open image",
                    str(self.path.parent) if self.path else "", FILE_TYPES)
        if file:
            self.open_path(file)

    def open_path(self, path):
        try:
            path = Path(path).resolve()
            source = load_image(path)
        except (ValueError, OSError, SyntaxError) as exc:
            QMessageBox.warning(self, "Could not open image", str(exc))
            return
        self.set_source(source, path)

    def set_source(self, source, path):
        self.source, self.path = source, path
        self.filename.setText(path.name if path else "Tone test strip")
        self.filename.setToolTip(str(path) if path else "Built-in reference for checking printed tones")
        self.fileinfo.setText(f"{source.width:,} × {source.height:,} px")
        self.rotation.setValue(0)
        self.view.setCurrentIndex(0)
        self.preview.set_zoom("fit")
        self.preview.verticalScrollBar().setValue(0)
        self.preview.horizontalScrollBar().setValue(0)
        self.preview.set_image(message="Preparing preview…")
        self.changed()

    def changed(self):
        self.revision += 1
        self.receipt = self.source_proof = None
        self.save_button.setEnabled(False)
        self.print_button.setEnabled(False)
        self.print_button.setText("Sending…" if self.printing else
                                  ("Print image" if self.path else "Print tone strip"))
        mode = self.mode.currentData()
        self.method_hint.setText(MODES[mode][1])
        self.threshold.setVisible(mode == "threshold")
        if not self.printing:
            self.feedback.setText("Updating preview…")
        self.timer.start()

    def start_render(self):
        if self.future:
            self.future.cancel()
        source, settings, revision = self.source, self.settings(), self.revision

        def calculate():
            receipt = prepare_receipt(render(source, settings))
            return receipt, original_on_paper(source, settings)

        self.future = self.work.submit(calculate)

        def done(future):
            try:
                images = future.result()
            except CancelledError:
                return
            except Exception as exc:
                self.events.rendered.emit(revision, None, str(exc))
            else:
                self.events.rendered.emit(revision, images, "")
        self.future.add_done_callback(done)

    def rendered(self, revision, images, error):
        if revision != self.revision:
            return
        if error:
            self.preview.set_image(message=error)
            self.info.setText("80 mm roll   ·   180 dpi")
            if not self.printing:
                self.feedback.setText("Adjust the image to prepare a printable preview.")
            return
        self.receipt, self.source_proof = images
        self.show_proof()
        self.save_button.setEnabled(True)
        self.print_button.setEnabled(not self.printing)
        width = round(HEAD_DOTS * self.width.control.value() / 100)
        mm = 25.4 / DPI
        self.info.setText(f"Image   {width * mm:.1f} × {self.receipt.height * mm:.1f} mm"
                          f"     ·     {width} × {self.receipt.height:,} dots")
        if not self.printing:
            self.feedback.setText("80 mm roll   ·   180 dpi")

    def show_proof(self):
        if self.receipt is not None:
            self.preview.set_image(self.source_proof if self.view.currentIndex() else self.receipt)

    def save_png(self):
        if self.receipt is None:
            return
        suggested = self.path.with_name(self.path.stem + "-receipt.png") if self.path else Path("tone-strip.png")
        file, _ = QFileDialog.getSaveFileName(self, "Save printable image", str(suggested), "PNG image (*.png)")
        if file:
            try:
                self.receipt.save(file, format="PNG", dpi=(DPI, DPI))
            except OSError as exc:
                QMessageBox.warning(self, "Could not save image", str(exc))
            else:
                self.feedback.setText(f"Saved {Path(file).name}")

    def submit(self):
        if self.receipt is None or self.printing:
            return
        self.printing = True
        self.view.setCurrentIndex(0)
        self.print_button.setEnabled(False)
        self.print_button.setText("Sending…")
        self.feedback.setText("Sending receipt to CUPS…")
        future = self.spool.submit(print_receipt, self.receipt)

        def done(job):
            try:
                job_id = job.result()
            except Exception as exc:
                self.events.printed.emit("", str(exc))
            else:
                self.events.printed.emit(job_id, "")
        future.add_done_callback(done)

    def printed(self, job_id, error):
        self.printing = False
        self.print_button.setEnabled(self.receipt is not None)
        self.print_button.setText("Print image" if self.path else "Print tone strip")
        if error:
            self.feedback.setText("Submission unconfirmed.")
            QMessageBox.warning(self, "Print submission", error)
        else:
            self.feedback.setText(f"Queued   ·   {job_id}")

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()
            self.open_path(urls[0].toLocalFile())

    def closeEvent(self, event):
        if self.printing:
            self.feedback.setText("Waiting for CUPS to confirm the job…")
            event.ignore()
            return
        self.timer.stop()
        for name, value in asdict(self.settings()).items():
            if name != "rotation":
                self.preferences.setValue(name, value)
        self.work.shutdown(wait=True, cancel_futures=True)
        self.spool.shutdown(wait=True)
        super().closeEvent(event)
