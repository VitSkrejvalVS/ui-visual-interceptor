"""Optional Playwright browser interaction test suite (dev-only dependency).

Run with: pytest tests/browser/test_editor_playwright.py
Skipped automatically when playwright is not installed in the environment.
"""
from __future__ import annotations

import sys
import tempfile
import threading
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

try:
    from playwright.sync_api import sync_playwright  # type: ignore
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

import copytool
import editor
from tests.fixtures.demo_swiftui_app import create_demo_swiftui_app


@unittest.skipUnless(HAS_PLAYWRIGHT, "Playwright not installed (optional dev dependency)")
class TestPlaywrightBrowserInteractions(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "demo"
        self.review = Path(self.tmp.name) / "review"
        create_demo_swiftui_app(self.root)
        copytool.scan(self.root, self.review, pregenerate=True)
        self.server, self.app = editor.create_server(self.review / "catalog.json", self.root, host="127.0.0.1", port=0)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def test_three_panel_bidirectional_live_edit_variants_devices_and_undo(self) -> None:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.goto(self.url, wait_until="networkidle")

            # 1. Persistent screen navigator & nested groups
            self.assertGreater(page.locator(".nav-item").count(), 2)
            page.locator('.nav-item[data-screen-id*="group"]').first.click()
            page.wait_for_selector("#preview-canvas .ui-node")

            # 2. Textbox focus highlights preview & preserves keyboard focus
            ta = page.locator(".entry textarea").first
            ta.focus()
            self.assertGreater(page.locator("#preview-canvas .preview-highlight").count(), 0)

            # 3. Live text update without modifying disk + Reset restores submitted
            original = ta.input_value()
            ta.fill("Live Preview Updated Copy")
            page.wait_for_timeout(80)
            self.assertIn("Live Preview Updated Copy", page.locator("#preview-canvas").inner_text())
            page.locator(".entry .secondary-btn", has_text="Reset").first.click()
            self.assertEqual(ta.input_value(), original)

            # 4. Individual submit + Undo
            ta.fill("Persisted Copy Edit")
            page.locator(".entry .primary-btn", has_text="Submit").first.click()
            page.wait_for_selector('button:has-text("Undo last edit")')
            page.locator('button:has-text("Undo last edit")').first.click()
            page.wait_for_timeout(120)
            self.assertEqual(ta.input_value(), original)

            # 5. Variant, device width, appearance, collapse & responsive view
            page.select_option("#device-select", "320")
            page.select_option("#appearance-select", "dark")
            self.assertEqual(page.locator("#preview-viewport").get_attribute("data-appearance"), "dark")

            page.click("#toggle-preview-btn")
            self.assertIn("preview-collapsed", page.locator("#workspace").get_attribute("class") or "")
            page.click("#toggle-preview-btn")

            # 6. Overflow warning on very long button text
            btn_card = page.locator('.entry[data-text-ref="groups.overview.create"] textarea').first
            btn_card.fill("An Extremely Long Button Label Designed To Trigger Advisory Overflow Warning In Mobile Viewport")
            page.wait_for_timeout(150)
            self.assertFalse(page.locator("#overflow-banner").is_hidden())

            browser.close()


if __name__ == "__main__":
    unittest.main()
