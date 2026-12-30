"""Exercise the HTTP application over in-memory connections without printing."""

import base64
import http.client
import io
import json
import random
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote

try:
    from PIL import Image
except ModuleNotFoundError:
    raise unittest.SkipTest("Receipt Press web tests require Pillow.")

from thermal_studio import printer, web_server as web
from thermal_studio.imaging import Settings, original_on_paper, render
from thermal_studio.printer import prepare_receipt


class MemorySocket:
    def __init__(self, raw):
        self.input = io.BytesIO(raw)
        self.output = io.BytesIO()

    def makefile(self, *args):
        return self.input

    def sendall(self, data):
        self.output.write(data)

    def settimeout(self, seconds):
        pass


class Client:
    def __init__(self, server):
        self.server = server
        self.cookie = ""
        self.csrf = ""

    def request(self, method, path, data=b"", **headers):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        fields = {"Host": "receipt.local:8787", "Cookie": self.cookie, "Content-Length": str(len(data)),
                  "Origin": "http://receipt.local:8787", "X-Receipt-CSRF": self.csrf} | headers
        line = f"{method} {path} HTTP/1.0\r\n"
        head = "".join(f"{k}: {v}\r\n" for k, v in fields.items())
        sock = MemorySocket((line + head + "\r\n").encode("ascii") + data)
        web.Handler(sock, ("127.0.0.1", 30000), self.server)
        response = http.client.HTTPResponse(MemorySocket(sock.output.getvalue()))
        response.begin()
        body = response.read()
        if response.headers.get_content_type() == "application/json":
            body = json.loads(body)
        return response.status, body, response.headers

    def open(self):
        status, body, headers = self.request("GET", "/api/session")
        if status != 200:
            raise AssertionError(body)
        self.csrf = body["csrf"]
        self.cookie = headers["Set-Cookie"].split(";")[0]
        return body, headers


class WebWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.editor = web.Editor()
        self.addCleanup(self.editor.close)
        self.enterContext(patch.object(web.Handler, "log_message"))
        self.enterContext(patch.object(printer, "load_destination", return_value=SimpleNamespace(name="Test printer")))
        self.server = SimpleNamespace(editor=self.editor, allowed_hosts={"receipt.local"}, standalone_zine=False)
        self.client = Client(self.server)

    def test_standalone_zine_serves_and_exports_on_its_own_without_a_printer(self):
        integrated, _ = self.client.open()
        self.assertFalse(integrated["standalone_zine"])
        self.assertTrue(self.client.cookie.startswith("receipt_press_session="))
        _, home, _ = self.client.request("GET", "/")
        self.assertIn(b"/studio.js", home)
        self.server.standalone_zine = True
        self.assertEqual(self.client.request("POST", "/api/zine/render", {})[0], 401)
        with patch.object(printer, "load_destination", return_value=SimpleNamespace(name="Private printer")) as configured:
            standalone, _ = self.client.open()
            configured.assert_not_called()
        self.assertTrue(standalone["standalone_zine"])
        self.assertIsNone(standalone["printer_name"])
        self.assertTrue(self.client.cookie.startswith("thermal_zine_session="))
        for path in ["/", "/zine", "/zine/"]:
            status, home, _ = self.client.request("GET", path)
            self.assertEqual(status, 200)
            self.assertIn(b"/zine.js", home)
            self.assertNotIn(b"/studio.js", home)
        for path in ["/api/image", "/api/render", "/api/sample"]:
            self.assertEqual(self.client.request("POST", path)[0], 404)
        self.assertEqual(self.client.request("GET", "/healthz")[0], 200)
        _, catalog, _ = self.client.request("GET", "/api/zine/templates")
        project = {"version": 1, "pages": [catalog["templates"]["contact-sheet"]], "assets": {}}
        status, proof, _ = self.client.request("POST", "/api/zine/render", {"project": project})
        self.assertEqual(status, 200, proof)
        status, exported, _ = self.client.request("GET", proof["download_url"])
        self.assertEqual(status, 200)
        with Image.open(io.BytesIO(exported)) as png:
            self.assertEqual((png.mode, png.size), ("1", (512, 720)))
        with patch.object(printer, "print_receipt") as spool:
            message = {"proof_id": proof["proof_id"], "request_id": "standalone-print"}
            self.assertEqual(self.client.request("POST", "/api/print", message)[0], 404)
            spool.assert_not_called()

    def sample_proof(self):
        self.client.open()
        status, body, _ = self.client.request("POST", "/api/sample")
        self.assertEqual(status, 200)
        status, proof, _ = self.client.request("POST", "/api/render", {"source_id": body["source"]["id"], "settings": {}})
        self.assertEqual(status, 200)
        return proof

    def test_uploaded_image_matches_desktop_preview_export_original_and_spooled_dots(self):
        opened, headers = self.client.open()
        self.assertIsNone(opened["source"])
        self.assertEqual(opened["printer_name"], "Test printer")
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        source = Image.new("RGB", (129, 78), "silver")
        source.paste("green", (0, 10, 41, 57))
        blob = io.BytesIO()
        source.save(blob, "PNG")
        status, upload, _ = self.client.request("POST", "/api/image", blob.getvalue(),
                                                **{"X-Image-Name": quote("../café.png")})
        self.assertEqual(status, 200)
        self.assertEqual(upload["source"]["name"], "café.png")
        values = {"rotation": -32.5, "darkness": 15, "mode": "ordered", "scale_percent": 65, "invert": True}
        status, proof, _ = self.client.request("POST", "/api/render",
                                              {"source_id": upload["source"]["id"], "settings": values})
        self.assertEqual(status, 200)
        self.assertEqual(proof["image_width"], round(512 * 0.65))
        settings = Settings(**values)
        expected = prepare_receipt(render(source, settings))
        status, preview, _ = self.client.request("GET", proof["preview_url"])
        self.assertEqual(status, 200)
        self.assertEqual(Image.open(io.BytesIO(preview)).tobytes(), expected.tobytes())
        status, saved, headers = self.client.request("GET", proof["download_url"])
        self.assertEqual(saved, preview)
        self.assertIn("attachment", headers["Content-Disposition"])
        self.assertAlmostEqual(Image.open(io.BytesIO(saved)).info["dpi"][0], 180, delta=0.1)
        status, original, _ = self.client.request("GET", proof["original_url"])
        self.assertEqual(Image.open(io.BytesIO(original)).tobytes(), original_on_paper(source, settings).tobytes())
        submitted = []

        def spool(bitmap):
            submitted.append(bitmap.tobytes())
            return "receipt-17"

        message = {"proof_id": proof["proof_id"], "request_id": "print-1"}
        with patch.object(printer, "print_receipt", side_effect=spool):
            for _ in range(2):
                status, result, _ = self.client.request("POST", "/api/print", message)
                self.assertEqual((status, result), (200, {"job_id": "receipt-17"}))
        self.assertEqual(submitted, [expected.tobytes()])

    def test_invert_prints_white_artwork_on_transparent_paper(self):
        self.client.open()
        source = Image.new("RGBA", (512, 16), (255, 255, 255, 0))
        for index, alpha in enumerate((0, 64, 128, 255)):
            source.paste((255, 255, 255, alpha), (index * 128, 0, (index + 1) * 128, 16))
        blob = io.BytesIO()
        source.save(blob, "PNG")
        status, upload, _ = self.client.request("POST", "/api/image", blob.getvalue())
        self.assertEqual(status, 200)
        settings = {"invert": True, "mode": "ordered", "auto_levels": False}
        status, proof, _ = self.client.request("POST", "/api/render",
                                               {"source_id": upload["source"]["id"], "settings": settings})
        self.assertEqual(status, 200)
        status, saved, _ = self.client.request("GET", proof["download_url"])
        self.assertEqual(status, 200)
        with Image.open(io.BytesIO(saved)) as dots:
            coverage = [dots.crop((x, 0, x + 128, 16)).histogram()[0] for x in range(0, 512, 128)]
        self.assertEqual(coverage, [0, 512, 1024, 2048])
        status, original, _ = self.client.request("GET", proof["original_url"])
        self.assertEqual(status, 200)
        with Image.open(io.BytesIO(original)) as preview:
            self.assertEqual(preview.getextrema(), ((255, 255),) * 3)

    def test_session_isolation_stale_proof_and_source_replacement(self):
        proof = self.sample_proof()
        other = Client(self.server)
        other.open()
        self.assertEqual(other.request("GET", proof["original_url"])[0], 409)
        self.assertEqual(other.request("POST", "/api/print", {"request_id": "one", "proof_id": proof["proof_id"]})[0], 409)
        _, current, _ = self.client.request("GET", "/api/session")
        source_id = current["source"]["id"]
        status, new, _ = self.client.request("POST", "/api/render", {"source_id": source_id, "settings": {"invert": True}})
        self.assertEqual(status, 200)
        self.assertNotEqual(proof["proof_id"], new["proof_id"])
        self.assertEqual(self.client.request("GET", proof["download_url"])[0], 409)
        self.assertEqual(self.client.request("POST", "/api/print", {"request_id": "two", "proof_id": proof["proof_id"]})[0], 409)
        status, _, _ = self.client.request("POST", "/api/sample")
        self.assertEqual(status, 200)
        self.assertEqual(self.client.request("POST", "/api/render", {"source_id": source_id, "settings": {}})[0], 409)
        self.assertEqual(self.client.request("GET", new["preview_url"])[0], 409)

    def test_limits_invalid_upload_and_browser_request_checks(self):
        self.assertEqual(self.client.request("GET", "/healthz")[0], 200)
        self.assertEqual(self.client.request("GET", "/api/session", Host="elsewhere.local:8787")[0], 403)
        self.assertEqual(self.client.request("POST", "/api/sample")[0], 401)
        proof = self.sample_proof()
        for forged in ({"Origin": "http://elsewhere.local"}, {"X-Receipt-CSRF": "bad"}, {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.client.request("POST", "/api/sample", **forged)[0], 403)
        self.assertEqual(self.client.request("POST", "/api/image", **{"Content-Length": str(web.UPLOAD_LIMIT + 1)})[0], 413)
        self.assertEqual(self.client.request("POST", "/api/image", b"broken")[0], 422)
        self.assertEqual(self.client.request("GET", proof["preview_url"])[0], 200)
        _, state, _ = self.client.request("GET", "/api/session")
        for settings in ({"auto_levels": 1}, {"invert": 1}, {"invert": "false"}, {"invert": None},
                         {"threshold": 999}, {"mode": "color"}, {"rotation": []}, {"unknown": 1}):
            status, _, _ = self.client.request("POST", "/api/render", {"source_id": state["source"]["id"], "settings": settings})
            self.assertTrue(400 <= status < 500)

    def test_uncertain_print_outcome_replays_without_submitting_a_second_job(self):
        proof = self.sample_proof()
        body = {"proof_id": proof["proof_id"], "request_id": "copy-1"}
        entered, release = threading.Event(), threading.Event()

        def delayed(bitmap):
            entered.set()
            release.wait(3)
            raise RuntimeError("Check the queue before printing again.")

        with patch.object(printer, "print_receipt", side_effect=delayed) as spool, ThreadPoolExecutor(2) as workers:
            first = workers.submit(self.client.request, "POST", "/api/print", body)
            self.assertTrue(entered.wait(2))
            duplicate = workers.submit(self.client.request, "POST", "/api/print", body)
            release.set()
            for response in (first.result(), duplicate.result()):
                self.assertEqual(response[0], 502)
                self.assertIn("Check the queue", response[1]["error"])
            spool.assert_called_once()

    def test_expired_files_are_removed_and_cookie_cannot_resume_session(self):
        self.sample_proof()
        key = self.client.cookie.split("=", 1)[1]
        session = self.editor.sessions[key]
        directory = web.Path(session.directory.name)
        session.touched = self.editor.cache_touched = time.monotonic() - web.SESSION_TTL - 1
        self.editor.expire()
        self.assertFalse(directory.exists())
        self.assertIsNone(self.editor.cached_image)
        self.assertEqual(self.client.request("POST", "/api/sample")[0], 401)
        _, new, _ = self.client.request("GET", "/api/session")
        self.assertIsNone(new["source"])

    def test_zine_proofs_can_be_edited_exported_and_printed_beside_an_image(self):
        single = self.sample_proof()
        status, catalog, _ = self.client.request("GET", "/api/zine/templates")
        self.assertEqual(status, 200)
        templates = catalog["templates"]
        self.assertEqual(set(catalog["label_fields"]), set(templates))
        footer = catalog["label_fields"]["photographic-essay"]["footer_left"]
        self.assertTrue(footer["label"])
        self.assertGreaterEqual(footer["max_length"], len(footer["default"]))
        self.assertEqual(set(templates), {"photographic-essay", "negative-collage", "experimental-typography",
                                          "contact-sheet", "collectible-receipt"})
        negative = io.BytesIO()
        Image.frombytes("L", (128, 128), random.Random(9).randbytes(128 * 128)).save(negative, "PNG")
        data_url = "data:image/png;base64," + base64.b64encode(negative.getvalue()).decode("ascii")
        project = {"version": 1, "pages": [templates["photographic-essay"], templates["contact-sheet"]],
                   "assets": {"upload-001": data_url}}
        first_panel = project["pages"][0]["panels"][0]
        first_panel["asset"] = "upload-001"
        render_url = "/api/zine/render"
        selected = {"project": project, "page_index": 0}
        status, first, _ = self.client.request("POST", render_url, selected)
        self.assertEqual(status, 200, first)
        _, preview, _ = self.client.request("GET", first["preview_url"])
        for bad_labels in (None, [], {"missing_label": "X"}, {"footer_left": False},
                           {"footer_left": "X" * (footer["max_length"] + 1)}, {"footer_left": "A\x00B"}):
            project["pages"][0]["labels"] = bad_labels
            with self.subTest(labels=bad_labels):
                self.assertEqual(self.client.request("POST", render_url, selected)[0], 422)
        project["pages"][0]["labels"] = {"footer_left": "Edition no. 2"}
        first_panel["settings"]["invert"] = not first_panel["settings"].get("invert", False)
        status, edited, _ = self.client.request("POST", render_url, selected)
        self.assertEqual(status, 200, edited)
        self.assertNotEqual(self.client.request("GET", edited["preview_url"])[1], preview)
        self.assertEqual(self.client.request("GET", first["download_url"])[0], 409)

        status, whole, _ = self.client.request("POST", render_url, {"project": project, "page_index": None})
        self.assertEqual(status, 200, whole)
        self.assertGreater(whole["height"], edited["height"])
        self.assertEqual(self.client.request("GET", single["original_url"])[0], 200)
        first_panel["asset"] = "upload-missing"
        self.assertEqual(self.client.request("POST", render_url, selected)[0], 422)
        self.assertEqual(self.client.request("POST", "/api/sample")[0], 200)
        status, preview, _ = self.client.request("GET", whole["preview_url"])
        self.assertEqual(status, 200)
        status, download, headers = self.client.request("GET", whole["download_url"])
        self.assertEqual(status, 200)
        self.assertEqual(download, preview)
        self.assertIn('filename="zine.png"', headers["Content-Disposition"])
        with Image.open(io.BytesIO(download)) as decoded:
            self.assertEqual((decoded.mode, decoded.size), ("1", (512, whole["height"])))
            self.assertAlmostEqual(decoded.info["dpi"][0], 180, delta=0.02)
            expected = decoded.tobytes()

        other = Client(self.server)
        other.open()
        self.assertEqual(other.request("GET", whole["preview_url"])[0], 409)
        submitted = []

        def spool(bitmap):
            submitted.append(bitmap.tobytes())
            return "mock-zine-1"

        message = {"proof_id": whole["proof_id"], "request_id": "zine-print-1"}
        with patch.object(printer, "print_receipt", side_effect=spool):
            self.assertEqual(other.request("POST", "/api/print", message)[0], 409)
            self.assertEqual(self.client.request("POST", "/api/print", message | {"proof_id": edited["proof_id"]})[0], 409)
            for _ in range(2):
                status, response, _ = self.client.request("POST", "/api/print", message)
                self.assertEqual((status, response), (200, {"job_id": "mock-zine-1"}))
        self.assertEqual(submitted, [expected])

    def test_zine_render_requires_an_editing_session_and_bounded_valid_project(self):
        status, page, headers = self.client.request("GET", "/zine")
        self.assertEqual((status, headers.get_content_type()), (200, "text/html"))
        self.assertIn(b"/zine.js", page)
        url = "/api/zine/render"
        self.assertEqual(self.client.request("POST", url, {})[0], 401)
        self.client.open()
        self.assertEqual(self.client.request("POST", url, {}, **{"X-Receipt-CSRF": "wrong"})[0], 403)
        self.assertEqual(self.client.request("POST", url, {}, **{"Content-Length": str(web.ZINE_JSON_LIMIT + 1)})[0], 413)
        self.assertEqual(self.client.request("POST", url, {"project": []})[0], 400)
        for index in (-1, False, "0", 0.5):
            self.assertEqual(self.client.request("POST", url, {"project": {}, "page_index": index})[0], 400)


if __name__ == "__main__":
    unittest.main()
