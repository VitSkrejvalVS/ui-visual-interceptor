"""Security boundary tests for UI Interceptor v3.2."""
from __future__ import annotations

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

import copytool
import editor


class TestSecurityBoundaries(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        self.review = Path(self.tmp.name) / "review"
        self.outside = Path(self.tmp.name) / "outside_secret.png"
        self.outside.write_bytes(b"\x89PNG\r\n\x1a\nSECRET")

        (self.root / "en.lproj").mkdir(parents=True)
        (self.root / "assets").mkdir(parents=True)
        (self.root / "en.lproj" / "Localizable.strings").write_text(
            '"safe.title" = "Hello World";\n', encoding="utf-8"
        )
        (self.root / "assets" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\nOK")
        (self.root / "assets" / "icon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", encoding="utf-8")
        # Create a symlink pointing outside root
        os.symlink(self.outside, self.root / "assets" / "escape.png")

        copytool.scan(self.root, self.review, pregenerate=True)
        self.server, self.app = editor.create_server(self.review / "catalog.json", self.root, host="127.0.0.1", port=0)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body: str | None = None, headers: dict | None = None) -> tuple[int, dict, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            data = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, data
        finally:
            conn.close()

    def test_refuses_non_loopback_bind(self) -> None:
        with self.assertRaises(ValueError):
            editor.create_server(self.review / "catalog.json", self.root, host="0.0.0.0", port=0)

    def test_csp_and_security_headers(self) -> None:
        status, headers, html = self._req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("script-src 'self'", headers.get("content-security-policy", ""))
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("x-frame-options"), "DENY")
        # Token injected via meta tag, not inline script
        self.assertIn(f'content="{self.app.token}"'.encode(), html)

    def test_cross_origin_and_missing_token_rejected(self) -> None:
        entry = self.app.catalog[0]
        payload = json.dumps([{"id": entry["id"], "original": entry["text"], "text": "Hacked"}])

        # Missing token -> 403
        st, _, _ = self._req("POST", "/changes", payload, {"Content-Type": "application/json"})
        self.assertEqual(st, 403)

        # Evil Origin -> 403 even with valid token
        st2, _, _ = self._req(
            "POST",
            "/changes",
            payload,
            {
                "Content-Type": "application/json",
                "X-Review-Token": self.app.token,
                "Origin": "https://evil.example",
            },
        )
        self.assertEqual(st2, 403)

        # Evil Host header (DNS rebinding) -> 403
        st3, _, _ = self._req("GET", "/catalog", headers={"Host": "evil.example:80"})
        self.assertEqual(st3, 403)

    def test_html_js_injection_and_malicious_layout_sanitized(self) -> None:
        malicious_layout = {
            "id": "xss.test",
            "name": "<script>alert(1)</script>",
            "framework": "generic",
            "layout": {
                "id": "root",
                "type": "vstack",
                "properties": {
                    "backgroundColor": "url(https://attacker.example/exfil)",
                    "color": "expression(alert(1))",
                    "assetPath": "../../etc/passwd",
                },
                "children": [
                    {"id": "t1", "type": "text", "syntheticText": "<img src=x onerror=alert(1)>"}
                ],
            },
        }
        st, _, body = self._req(
            "POST",
            "/layout/manual",
            json.dumps(malicious_layout),
            {"Content-Type": "application/json", "X-Review-Token": self.app.token},
        )
        self.assertEqual(st, 200)
        saved = json.loads(body)["screen"]
        props = saved["layout"]["properties"]
        self.assertNotIn("backgroundColor", props)
        self.assertNotIn("color", props)
        self.assertNotIn("assetPath", props)

    def test_directory_traversal_symlink_and_svg_sandbox(self) -> None:
        # Traversal blocked
        st1, _, _ = self._req("GET", "/asset?path=../../outside_secret.png")
        self.assertEqual(st1, 404)

        # Symlink escape blocked
        st2, _, _ = self._req("GET", "/asset?path=assets/escape.png")
        self.assertEqual(st2, 404)

        # Non-asset directory blocked
        st3, _, _ = self._req("GET", "/asset?path=en.lproj/Localizable.strings")
        self.assertEqual(st3, 404)

        # Valid local PNG allowed
        st4, _, data4 = self._req("GET", "/asset?path=assets/logo.png")
        self.assertEqual(st4, 200)
        self.assertTrue(data4.startswith(b"\x89PNG"))

        # Valid SVG served with sandbox CSP to block script execution
        st5, hdrs5, _ = self._req("GET", "/asset?path=assets/icon.svg")
        self.assertEqual(st5, 200)
        self.assertIn("sandbox", hdrs5.get("content-security-policy", ""))

    def test_replica_sanitizer_blocks_xss_scripts_and_remote_css(self) -> None:
        malicious_replica = (
            "<style>@import url(https://evil.example/a.css); .x { background: url(https://evil.example/b.png); color: var(--ui-text); }</style>"
            "<section data-variant='default' data-variant-label='Main'><div onclick='alert(1)' data-text-ref='safe.title'>Hello</div></section>"
            "<div data-sheet='add-item' data-sheet-label='Add Sheet'><div class='sheet-card'>Modal</div></div>"
            "<script>window.pwned = true;</script>"
            "<img src='javascript:alert(1)' onerror='alert(2)'>"
            "<svg viewBox='0 0 24 24'><circle cx='12' cy='12' r='10'/></svg>"
        )
        st, _, body = self._req(
            "POST",
            "/replica",
            json.dumps({"screenId": "dashboard", "html": malicious_replica}),
            {"Content-Type": "application/json", "X-Review-Token": self.app.token},
        )
        self.assertEqual(st, 200)
        rep = json.loads(body)["replica"]
        self.assertNotIn("<script", rep["html"].lower())
        self.assertNotIn("onclick", rep["html"].lower())
        self.assertNotIn("onerror", rep["html"].lower())
        self.assertNotIn("javascript:", rep["html"].lower())
        self.assertNotIn("https://evil.example", rep["html"].lower())
        self.assertIn('data-text-ref="safe.title"', rep["html"])
        self.assertIn("<svg", rep["html"])
        self.assertEqual(rep["refs"], ["safe.title"])
        self.assertEqual(rep["variants"], [{"id": "default", "name": "Main"}])
        self.assertEqual(rep["sheets"], [{"id": "add-item", "name": "Add Sheet"}])

    def test_script_injection_rejected_in_direct_localization_edit(self) -> None:
        entry = self.app.catalog[0]
        payload = json.dumps([{"id": entry["id"], "original": entry["text"], "text": "<script>alert(1)</script>"}])
        st, _, body = self._req(
            "POST",
            "/changes",
            payload,
            {"Content-Type": "application/json", "X-Review-Token": self.app.token},
        )
        self.assertEqual(st, 200)
        res = json.loads(body)
        # Rejected by direct.py safe character validation (< >)
        self.assertEqual(len(res["success"]), 0)
        self.assertEqual(len(res["errors"]), 1)


if __name__ == "__main__":
    unittest.main()
