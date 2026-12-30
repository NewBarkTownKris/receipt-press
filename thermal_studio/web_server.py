"""LAN browser editor using the desktop renderer and a configured CUPS queue."""

import argparse
import json
import math
import os
import re
import secrets
import shutil
import signal
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from urllib.parse import unquote, urlsplit

from PIL import Image

from .bitmap import prepare_receipt
from .imaging import DPI, HEAD_DOTS, Settings, load_image, original_on_paper, render
from .tone_strip import tone_strip
from .zine import LABEL_FIELDS, load_templates, render_project
from .zine_sources import asset_loader


UPLOAD_LIMIT = 32 * 1024 * 1024
ZINE_JSON_LIMIT = 12 * 1024 * 1024
SESSION_TTL = 30 * 60
MAX_SESSIONS = 12
MAX_PRINT_ATTEMPTS = 256
ASSETS = Path(__file__).with_name("web")
WEB_TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
             ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
             ".ico": "image/x-icon", ".woff2": "font/woff2"}
STANDALONE_ONLY = find_spec(f"{__package__}.printer") is None


class RequestError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def token():
    return secrets.token_urlsafe(24)


@dataclass
class Source:
    name: str
    width: int
    height: int
    sample: bool
    id: str = field(default_factory=token)

    def describe(self):
        return {"id": self.id, "name": self.name, "width": self.width, "height": self.height}


@dataclass
class Proof:
    id: str
    directory: tempfile.TemporaryDirectory
    settings: Settings | None  # Single images have a separate original proof.
    height: int

    @classmethod
    def save(cls, parent, bitmap, *, settings=None, original=None):
        folder = tempfile.TemporaryDirectory(dir=parent)
        try:
            bitmap.save(Path(folder.name) / "preview.png", dpi=(DPI, DPI), compress_level=3)
            if original is not None:
                original.save(Path(folder.name) / "original.png", compress_level=3)
            return cls(token(), folder, settings, bitmap.height)
        except Exception:
            folder.cleanup()
            raise

    def describe(self):
        url = "/api/proofs/" + self.id
        result = {
            "proof_id": self.id, "width": HEAD_DOTS, "height": self.height,
            "image_width": HEAD_DOTS, "preview_url": url + "/preview.png",
            "download_url": url + "/download.png",
        }
        if self.settings is not None:
            result["image_width"] = round(HEAD_DOTS * self.settings.scale_percent / 100)
            result["original_url"] = url + "/original.png"
        return result


@dataclass
class Session:
    csrf: str = field(default_factory=token)
    directory: tempfile.TemporaryDirectory = field(
        default_factory=lambda: tempfile.TemporaryDirectory(prefix="receipt-press-"))
    lock: threading.Lock = field(default_factory=threading.Lock)
    source: Source | None = None
    proof: Proof | None = None
    zine_proof: Proof | None = None
    attempts: dict = field(default_factory=dict)
    touched: float = field(default_factory=time.monotonic)
    active: int = 0

    def replace_source(self, source):
        if self.proof:
            self.proof.directory.cleanup()
        self.proof = None
        self.source = source

    def close(self):
        if self.proof:
            self.proof.directory.cleanup()
        if self.zine_proof:
            self.zine_proof.directory.cleanup()
        self.directory.cleanup()

    def current_proof(self, proof_id):
        for proof in (self.proof, self.zine_proof):
            if proof is not None and proof.id == proof_id:
                return proof
        raise RequestError(409, "This preview is no longer current. Generate a new preview.")


class Editor:
    def __init__(self):
        self.sessions = {}
        self.sessions_lock = threading.Lock()
        self.imaging_lock = threading.Lock()
        # Only the last decoded source is cached. Other browsers retain their compressed uploads.
        self.cached_id = None
        self.cached_image = None
        self.cache_touched = 0.0

    def expire(self):
        cutoff = time.monotonic() - SESSION_TTL
        with self.sessions_lock:
            idle = [key for key, session in self.sessions.items() if session.touched < cutoff and not session.active]
            for key in idle:
                self.sessions.pop(key).close()
        if self.cache_touched < cutoff and self.imaging_lock.acquire(blocking=False):
            try:
                if self.cache_touched < cutoff:
                    self.cached_id = self.cached_image = None
            finally:
                self.imaging_lock.release()

    def close(self):
        for session in self.sessions.values():
            session.close()
        self.sessions.clear()
        self.cached_id = self.cached_image = None

    @contextmanager
    def session(self, key, create=False):
        with self.sessions_lock:
            session = self.sessions.get(key)
            if session is None:
                if not create:
                    raise RequestError(401, "This editing session expired. Reload the page and open your image again.")
                if len(self.sessions) >= MAX_SESSIONS:
                    raise RequestError(503, "All editing sessions are in use. Try again later.")
                key, session = token(), Session()
                self.sessions[key] = session
            session.active += 1
        try:
            with session.lock:
                yield key, session
        finally:
            with self.sessions_lock:
                session.touched = time.monotonic()
                session.active -= 1

    @contextmanager
    def imaging(self):
        if not self.imaging_lock.acquire(timeout=12):
            raise RequestError(503, "The image processor is busy. Try again shortly.")
        try:
            yield
        finally:
            self.imaging_lock.release()

    def cache(self, source, image):
        self.cached_id, self.cached_image = source.id, image
        self.cache_touched = time.monotonic()

    def set_source(self, session, name, upload=None):
        with self.imaging():
            try:
                image = load_image(upload, preserve_alpha=True) if upload else tone_strip()
            except (ValueError, OSError, SyntaxError, EOFError) as exc:
                raise RequestError(422, str(exc) if isinstance(exc, ValueError) else
                                   "Could not decode that image. Try a PNG, JPEG, WebP or TIFF file.") from exc
            source = Source(name, *image.size, sample=upload is None)
            destination = Path(session.directory.name) / "source"
            if upload:
                upload.replace(destination)
            else:
                destination.unlink(missing_ok=True)
            session.replace_source(source)
            self.cache(source, image)
        return {"source": source.describe()}

    def render(self, session, data):
        source = session.source
        if source is None or data.get("source_id") != source.id:
            raise RequestError(409, "The source image changed. Open it again before rendering.")
        settings = parse_settings(data.get("settings"))
        if session.proof and settings == session.proof.settings:
            return session.proof.describe()
        with self.imaging():
            if self.cached_id != source.id:
                path = Path(session.directory.name) / "source"
                self.cache(source, tone_strip() if source.sample else load_image(path, preserve_alpha=True))
            self.cache_touched = time.monotonic()
            receipt = prepare_receipt(render(self.cached_image, settings))
            original = original_on_paper(self.cached_image, settings)
            proof = Proof.save(session.directory.name, receipt, settings=settings, original=original)
        if session.proof:
            session.proof.directory.cleanup()
        session.proof = proof
        return proof.describe()

    def render_zine(self, session, data):
        project, index = data.get("project"), data.get("page_index")
        if not isinstance(project, dict):
            raise RequestError(400, "Expected a zine project.")
        if index is not None and (type(index) is not int or index < 0):
            raise RequestError(400, "Choose a page or the whole zine.")
        with self.imaging():
            receipt = render_project(project, asset_loader(project), page_index=index)
            proof = Proof.save(session.directory.name, receipt)
        if session.zine_proof:
            session.zine_proof.directory.cleanup()
        session.zine_proof = proof
        return proof.describe()

    def print(self, session, data):
        from .printer import print_receipt

        proof_id, request_id = data.get("proof_id"), data.get("request_id")
        if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", request_id):
            raise RequestError(400, "A print request ID is required.")
        previous = session.attempts.get(request_id)
        if previous:
            prior_id, status, reply = previous
            if prior_id != proof_id:
                raise RequestError(409, "This print request already belongs to another preview.")
            if status != 200:
                raise RequestError(status, reply)
            return {"job_id": reply}
        proof = session.current_proof(proof_id)
        if len(session.attempts) >= MAX_PRINT_ATTEMPTS:
            raise RequestError(429, "This session has reached its print limit.")
        # The session lock serializes retries. Store uncertain outcomes too: a lost
        # CUPS acknowledgement must never trigger an automatic second paper receipt.
        session.attempts[request_id] = (proof_id, 502, "Check the printer queue before printing again.")
        try:
            with Image.open(Path(proof.directory.name) / "preview.png") as bitmap:
                job = print_receipt(bitmap)
        except (ValueError, OSError, RuntimeError) as exc:
            message = str(exc)
            session.attempts[request_id] = (proof_id, 502, message)
            raise RequestError(502, message) from exc
        session.attempts[request_id] = (proof_id, 200, job)
        return {"job_id": job}


def parse_settings(values):
    defaults = asdict(Settings())
    if not isinstance(values, dict) or values.keys() - defaults.keys():
        raise RequestError(400, "Expected image adjustment settings.")
    merged = defaults | values
    for name in ("scale_percent", "darkness", "contrast", "threshold"):
        if type(merged[name]) is not int:
            raise RequestError(400, f"{name} must be a whole number.")
    for name in ("auto_levels", "invert"):
        if type(merged[name]) is not bool:
            raise RequestError(400, f"{name} must be true or false.")
    angle = merged["rotation"]
    if (type(angle) not in (int, float) or not -360 <= angle <= 360 or not math.isfinite(angle)
            or not isinstance(merged["mode"], str)):
        raise RequestError(400, "Choose a valid rotation and tone mode.")
    for name, low, high in (("scale_percent", 10, 100), ("darkness", -100, 100),
                            ("contrast", 50, 200), ("threshold", 0, 255)):
        if not low <= merged[name] <= high:
            raise RequestError(400, f"{name} must be between {low} and {high}.")
    return Settings(**merged)


def checked_host(value):
    try:
        parts = urlsplit("//" + value)
        # Validate the port even when we only need the hostname.
        parts.port
        if (not parts.hostname or parts.username is not None or parts.path or parts.query or parts.fragment
                or re.search(r"[\s,\\]", value)):
            return None
        return parts.hostname.lower()
    except ValueError:
        return None


class Handler(BaseHTTPRequestHandler):
    server_version = "ReceiptPress"

    @property
    def session_cookie(self):
        # Cookies are shared across ports on a hostname. Both apps can run side by side.
        return "thermal_zine_session" if self.server.standalone_zine else "receipt_press_session"

    def setup(self):
        self.request.settimeout(20)
        super().setup()

    def headers_for(self, status, mime, size):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")

    def json(self, data, status=200, cookie=None):
        body = json.dumps(data, ensure_ascii=True).encode()
        self.headers_for(status, "application/json; charset=utf-8", len(body))
        if cookie:
            self.send_header("Set-Cookie", f"{self.session_cookie}={cookie}; Path=/; HttpOnly; SameSite=Strict")
        self.end_headers()
        self.wfile.write(body)

    def file(self, path, mime, download_name=None):
        with path.open("rb") as file:
            self.headers_for(200, mime, os.fstat(file.fileno()).st_size)
            if download_name:
                self.send_header("Content-Disposition", f'attachment; filename="{download_name}"')
            self.end_headers()
            shutil.copyfileobj(file, self.wfile)

    def read_size(self, limit):
        if self.headers.get("Transfer-Encoding") is not None:
            raise RequestError(400, "Send a body with a known content length.")
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
            raise RequestError(411, "A valid content length is required.")
        size = int(lengths[0])
        if size > limit:
            raise RequestError(413, "Upload an image of 32 MiB or smaller." if limit == UPLOAD_LIMIT else
                               "The request is too large.")
        return size

    def read_json(self, limit=8192):
        size = self.read_size(limit)
        if self.headers.get_content_type() != "application/json":
            raise RequestError(415, "Send adjustments as JSON.")
        body = self.rfile.read(size)
        try:
            data = json.loads(body)
        except (ValueError, RecursionError) as exc:
            raise RequestError(400, "Invalid JSON request.") from exc
        if not isinstance(data, dict) or len(body) != size:
            raise RequestError(400, "Expected a JSON object.")
        return data

    def upload(self, session):
        size = self.read_size(UPLOAD_LIMIT)
        if not size:
            raise RequestError(400, "Select an image file to upload.")
        name = unquote(self.headers.get("X-Image-Name", "Image"))
        name = re.sub(r"[\x00-\x1f\x7f]", "", name.replace("\\", "/").split("/")[-1])[:255] or "Image"
        path = Path(session.directory.name) / "upload"
        deadline = time.monotonic() + 120
        try:
            with path.open("wb") as target:
                while size:
                    if time.monotonic() > deadline:
                        raise RequestError(408, "The image upload timed out. Try again.")
                    chunk = self.rfile.read1(min(size, 64 * 1024))
                    if not chunk:
                        raise RequestError(400, "Image upload was interrupted.")
                    target.write(chunk)
                    size -= len(chunk)
            return self.server.editor.set_source(session, name, path)
        finally:
            path.unlink(missing_ok=True)

    def do_GET(self):
        self.handle_editor_request()

    def do_POST(self):
        self.handle_editor_request()

    def handle_editor_request(self):
        try:
            self.route()
        except RequestError as exc:
            self.json({"error": str(exc)}, exc.status)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except ValueError as exc:
            self.json({"error": str(exc)}, 422)
        except Exception:
            self.log_error("Unexpected error handling the editor request")
            self.json({"error": "The server could not complete this request."}, 500)

    def route(self):
        hosts = self.headers.get_all("Host") or []
        if len(hosts) != 1 or checked_host(hosts[0]) not in self.server.allowed_hosts:
            raise RequestError(403, "This hostname is not configured for this editor.")
        path = urlsplit(self.path).path
        if self.server.standalone_zine and path in {
            "/api/image", "/api/render", "/api/sample", "/api/print", "/studio.css", "/studio.js"
        }:
            raise RequestError(404, "Unknown zine editor resource.")
        if self.command == "GET":
            if path == "/healthz":
                self.json({"status": "ok"})
                return
            if path == "/api/zine/templates":
                self.json({"templates": load_templates(), "label_fields": LABEL_FIELDS})
                return
            home = "zine.html" if self.server.standalone_zine else "index.html"
            pages = {"/": home, "/zine": "zine.html", "/zine/": "zine.html"}
            if path in pages or re.fullmatch(r"/[a-zA-Z0-9_-]+\.(?:js|css|svg|png|ico|woff2)", path):
                asset = ASSETS / pages.get(path, path[1:])
                if not asset.is_file():
                    raise RequestError(404, "Asset not found.")
                self.file(asset, WEB_TYPES[asset.suffix])
                return
        is_session = self.command == "GET" and path == "/api/session"
        cookies = SimpleCookie()
        try:
            cookies.load(self.headers.get("Cookie", ""))
        except CookieError:
            pass
        cookie = cookies.get(self.session_cookie)
        editor = self.server.editor
        with editor.session(cookie.value if cookie else None, create=is_session) as (key, session):
            if is_session:
                printer_name = None
                if not self.server.standalone_zine:
                    from .printer import load_destination

                    try:
                        printer_name = load_destination().name
                    except ValueError:
                        pass  # Editing and export work before a printer is configured.
                self.json({"csrf": session.csrf, "source": session.source.describe() if session.source else None,
                           "printer_name": printer_name, "standalone_zine": self.server.standalone_zine}, cookie=key)
                return
            if self.command == "POST":
                origin = self.headers.get("Origin")
                if (origin is not None and origin.lower() not in ("http://" + hosts[0].lower(),
                                                                 "https://" + hosts[0].lower())
                        or self.headers.get("Sec-Fetch-Site") == "cross-site"
                        or self.headers.get("X-Receipt-CSRF") != session.csrf):
                    raise RequestError(403, "Reload the editor to start a valid request.")
                if path == "/api/image":
                    result = self.upload(session)
                elif path == "/api/sample":
                    if self.headers.get("Transfer-Encoding") or self.headers.get("Content-Length", "0") != "0":
                        raise RequestError(400, "The sample request must be empty.")
                    result = editor.set_source(session, "Tone test strip", None)
                elif path == "/api/render":
                    result = editor.render(session, self.read_json())
                elif path == "/api/zine/render":
                    result = editor.render_zine(session, self.read_json(ZINE_JSON_LIMIT))
                elif path == "/api/print":
                    result = editor.print(session, self.read_json())
                else:
                    raise RequestError(404, "Unknown editor action.")
                self.json(result)
                return
            match = re.fullmatch(r"/api/proofs/([\w-]+)/(preview|original|download)\.png", path)
            if match:
                proof = session.current_proof(match[1])
                if match[2] == "original" and proof.settings is None:
                    raise RequestError(404, "A zine has only a composed preview.")
                filename = "original.png" if match[2] == "original" else "preview.png"
                download = None
                if match[2] == "download":
                    download = "zine.png" if proof is session.zine_proof else "receipt.png"
                self.file(Path(proof.directory.name) / filename, "image/png", download)
                return
            raise RequestError(404, "Unknown editor resource.")

    def log_request(self, code="-", size="-"):
        # Request paths can contain private preview tokens.
        self.log_message("%s %s", self.command, code)

    def log_message(self, format, *args):
        # Windowed Windows/macOS executables can start without a console stream.
        if sys.stderr is not None:
            super().log_message(format, *args)


class ReceiptServer(ThreadingHTTPServer):
    daemon_threads = False
    request_queue_size = 24

    def __init__(self, address, allowed_hosts=(), *, standalone_zine=False):
        self.standalone_zine = standalone_zine or STANDALONE_ONLY
        self.editor = Editor()
        self.slots = threading.BoundedSemaphore(16)
        self.allowed_hosts = {"127.0.0.1", "::1", "localhost", socket.gethostname().lower()}
        if address[0] not in ("", "0.0.0.0", "::"):
            self.allowed_hosts.add(address[0].lower())
        self.allowed_hosts.update(host.lower() for host in allowed_hosts if host)
        if ":" in address[0]:
            self.address_family = socket.AF_INET6
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if self.slots.acquire(blocking=False):
            try:
                super().process_request(request, client_address)
            except BaseException:
                self.slots.release()
                raise
        else:
            try:
                request.settimeout(1)
                request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
            self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def service_actions(self):
        super().service_actions()
        self.editor.expire()

    def server_close(self):
        super().server_close()
        self.editor.close()


def main(*, standalone_zine=False):
    parser = argparse.ArgumentParser(description="Host Thermal Zine Studio or the Receipt Press image editor.")
    parser.add_argument("--zine-only", action="store_true", default=standalone_zine or STANDALONE_ONLY,
                        help="Serve Thermal Zine Studio as the standalone web app at /")
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, help="Listen port (Receipt Press: 8787, standalone zine studio: 8788)")
    parser.add_argument("--allowed-host", action="append", default=[],
                        help="Additional browser hostname or IP (repeatable)")
    args = parser.parse_args()
    allowed = args.allowed_host + [h.strip() for h in os.getenv("RECEIPT_PRESS_ALLOWED_HOSTS", "").split(",")]
    port = args.port if args.port is not None else (8788 if args.zine_only else 8787)
    app_name = "Thermal Zine Studio" if args.zine_only else "Receipt Press"
    with ReceiptServer((args.bind, port), allowed, standalone_zine=args.zine_only) as server:
        print(f"{app_name} listening on {args.bind}:{server.server_port}", flush=True)
        # Let service managers stop the listener and clean up temporary photos
        # after any current requests have finished.
        signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def zine_main():
    main(standalone_zine=True)


if __name__ == "__main__":
    main()
