"""Check a built Thermal Zine Studio executable in an isolated desktop profile.

Run with Python, Pillow and Playwright installed; Qt supplies the browser.
"""

import argparse
import base64
import io
import json
import os
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen


@contextmanager
def desktop(command, profile):
    # Qt accepts a host and port for DevTools. Expose it only to the local test.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        "THERMAL_ZINE_STUDIO_DATA_DIR": str(profile),
        "QTWEBENGINE_REMOTE_DEBUGGING": f"127.0.0.1:{port}",
    }
    endpoint = f"http://127.0.0.1:{port}"
    with subprocess.Popen(command, cwd=profile, env=env) as process:
        try:
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"Desktop exited during startup with code {process.returncode}")
                try:
                    with urlopen(endpoint + "/json/list", timeout=1) as response:
                        if any(target.get("type") == "page" for target in json.load(response)):
                            break
                except OSError:
                    pass
                time.sleep(0.15)
            else:
                raise TimeoutError("The desktop window did not become available")
            yield endpoint
        finally:
            if process.poll() is None:
                if os.name == "nt":
                    # Without /F, taskkill posts WM_CLOSE to our specific GUI process.
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T"], check=False, timeout=10)
                else:
                    process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()


def inspect_studio(page):
    from PIL import Image
    from playwright.sync_api import expect

    local_url = urlsplit(page.url)
    assert local_url.scheme == "http" and local_url.hostname == "127.0.0.1", page.url
    unexpected = []

    def local_only(route):
        req_url = urlsplit(route.request.url)
        if req_url.scheme in {"http", "https"} and (
            req_url.netloc != local_url.netloc or req_url.path == "/api/print"
        ):
            unexpected.append(route.request.url)
            route.abort()
        else:
            route.continue_()

    page.route("**/*", local_only)
    page.reload()
    add = page.locator("#add-to-queue")
    expect(page).to_have_title("Thermal Zine Studio")
    expect(add).to_be_enabled(timeout=30_000)
    expect(page.locator("#print")).to_be_hidden()
    # The local runtime must include both the title typeface and the pixel toolbar.
    assert page.evaluate(r"""async () => {
        const faces = await document.fonts.load('16px Silkscreen');
        const mark = document.querySelector('.studio-mark');
        const url = getComputedStyle(mark).backgroundImage.match(/^url\("(.*)"\)$/);
        const sprite = new Image();
        sprite.src = url[1];
        await sprite.decode();
        return faces.length === 1 && sprite.naturalWidth === 220 && sprite.naturalHeight === 20;
    }""")
    templates = page.locator("#template")
    choices = templates.locator("option").evaluate_all("options => options.map(o => o.value)")
    assert set(choices) == {
        "photographic-essay", "negative-collage", "experimental-typography",
        "contact-sheet", "collectible-receipt",
    }
    for choice in choices:
        templates.select_option(choice)
        expect(add).to_be_enabled()
        expect(page.locator("#proof-image")).to_have_js_property("naturalWidth", 512)

    # Exercise the new panel mode in the installed renderer, including the PNG import path.
    source = io.BytesIO()
    Image.linear_gradient("L").save(source, "PNG")
    page.locator("#panel-file").set_input_files({
        "name": "shaded.png", "mimeType": "image/png", "buffer": source.getvalue(),
    })
    expect(page.locator("#asset")).to_have_value("upload-shaded")
    page.locator("#mode").select_option(label="Shaded document")
    expect(page.locator("#auto")).not_to_be_checked()
    expect(add).to_be_enabled()

    # Capture the same finished PNG the native Save dialog receives, without choosing a user file.
    page.evaluate("""() => {
        const blobs = new Map();
        const makeURL = URL.createObjectURL.bind(URL);
        URL.createObjectURL = blob => {
            const url = makeURL(blob);
            blobs.set(url, blob);
            return url;
        };
        document.addEventListener('click', event => {
            const anchor = event.target.closest('a[download]');
            if (!anchor) return;
            event.preventDefault();
            const reader = new FileReader();
            reader.onload = () => { document.documentElement.dataset.exported = reader.result; };
            reader.readAsDataURL(blobs.get(anchor.href));
        });
    }""")
    page.locator("#save-png").click()
    downloaded = page.locator("html[data-exported]").get_attribute("data-exported")
    png = base64.b64decode(downloaded.split(",", 1)[1], validate=True)
    with Image.open(io.BytesIO(png)) as image:
        assert image.format == "PNG" and image.mode == "1" and image.size == (512, 720)
        assert len(image.getcolors()) == 2

    add.click()
    expect(page.locator("#queue-count")).to_have_text("1")
    # Save the edit before reloading so the unsaved-changes prompt stays out of the test.
    page.locator("#save-project").click()
    saved = page.locator("html[data-exported^='data:application/json']").get_attribute("data-exported")
    project = json.loads(base64.b64decode(saved.split(",", 1)[1]))
    assert project["pages"][0]["template"] == choices[-1]
    assert project["pages"][0]["panels"][0]["settings"]["mode"] == "sauvola"
    assert project["assets"]["upload-shaded"] == "data:image/png;base64," + base64.b64encode(
        source.getvalue()).decode("ascii")
    page.reload()
    page.locator("#open-queue").click()
    expect(page.locator("#print-queue")).to_be_enabled()
    thumbnail = page.locator("#queue-list li img").get_attribute("src")
    assert base64.b64decode(thumbnail.split(",", 1)[1], validate=True) == png
    page.locator("#close-queue").click()

    # A freshly extracted desktop app must fit every folio after leaving a zoomed-in page.
    for _ in range(4):
        page.locator("#add-page").click()
    page.locator("#zoom").select_option("400")
    page.locator("#scope").select_option("strip")
    tiles = page.locator("#page-overview > li")
    expect(tiles).to_have_count(5)
    expect(page.locator("#zoom")).to_have_value("fit")
    expect(add).to_be_enabled()
    for index in range(5):
        expect(tiles.nth(index)).to_be_in_viewport(ratio=0.99)
    assert not unexpected, unexpected


def main():
    from playwright.sync_api import sync_playwright

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        profile = Path(tmp).resolve()
        with desktop([str(args.executable.resolve(strict=True))], profile) as endpoint, sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(endpoint, no_defaults=True)
            page = browser.contexts[0].pages[0]
            page.wait_for_url("http://127.0.0.1:*/**")
            inspect_studio(page)
    print("Desktop smoke passed: offline templates, PNG export, local queue and five-page overview.")


if __name__ == "__main__":
    main()
