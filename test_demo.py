"""Optional. Run python test_demo.py after installing Playwright and Chromium."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import shutil
import threading
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def test_walkthrough():
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        def cli(*args, status=0):
            process = subprocess.run([sys.executable, str(ROOT / "proofpick.py"), *args],
                                     capture_output=True, cwd=tmp, timeout=20)
            assert process.returncode == status, process.stderr
            return process.stdout.decode("utf-8")

        cli("demo", "practice")
        assert "Ambiguous" in cli("plan", "practice/cards", "practice/review.txt", status=1)
        results = {}
        for card, name in [("a", "approved.txt"), ("b", "approved-b.txt")]:
            output = cli("pack", "practice/cards", "practice/" + name, card)
            cli("verify", card)
            rows = json.loads((Path(tmp) / card / "manifest.json").read_text(encoding="utf-8"))
            results[card] = (["photos/" + row["path"] for row in rows["files"]] +
                             ["manifest.json"], output)

        browser = pw.chromium.launch(executable_path=os.environ.get("CHROME_BIN"))
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        for width in [320, 390, 768, 831, 1024, 1366]:
            page.set_viewport_size({"width": width, "height": 900})
            page.goto((ROOT / "index.html").as_uri())
            def check_size():
                assert page.evaluate("document.documentElement.scrollWidth") <= width
                assert page.evaluate("""[...document.querySelectorAll('button, pre, .bar')]
                    .every(el => el.scrollWidth <= el.clientWidth + 1)"""), width
            check_size()
            assert page.locator("#state").text_content() == "On hold"
            for card, (paths, output) in results.items():
                button = page.locator("#" + card)
                button.focus()
                page.keyboard.press("Enter")
                assert button.get_attribute("aria-pressed") == "true"
                assert page.locator("#report pre").text_content().splitlines() == paths
                assert page.locator(".summary").text_content() in output
                check_size()
                if os.environ.get("SNAP_DIR") and card == "a":
                    page.screenshot(path=Path(os.environ["SNAP_DIR"]) / f"view{width}.png",
                                    full_page=True)
            page.locator("#reset").click()
            assert "Ambiguous" in page.locator("#report").text_content()
            assert not page.locator('[aria-pressed=true]').count()
            assert not errors, errors
            print(f"OK  {width}px • both choices agree with the CLI and reset correctly")
        assert page.locator("a[download]").count() == 0
        site = Path(tmp) / "site"
        site.mkdir()
        for name in ("index.html", "proofpick.py"):
            shutil.copyfile(ROOT / name, site / name)
        handler = partial(SimpleHTTPRequestHandler, directory=str(site))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                page.goto(f"http://127.0.0.1:{server.server_port}/")
                with page.expect_download(timeout=8000) as event:
                    page.locator("a[download]").click()
                assert event.value.path().read_bytes() == (ROOT / "proofpick.py").read_bytes()
            finally:
                server.shutdown()
        assert not errors, errors
        print("OK  Same-origin download is byte-for-byte identical")
        browser.close()


if __name__ == "__main__":
    test_walkthrough()
