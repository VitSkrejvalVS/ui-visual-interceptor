"""End-to-end server & browser-contract tests (runs with zero external dependencies)."""
from __future__ import annotations

import http.client
import json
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
from tests.fixtures.demo_swiftui_app import create_demo_swiftui_app


class TestEditorServerFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "demo"
        self.review = Path(self.tmp.name) / "review"
        create_demo_swiftui_app(self.root)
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

    def _req(self, method: str, path: str, body: str | None = None, headers: dict | None = None) -> tuple[int, bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def test_full_assets_catalog_lazy_layout_submit_and_undo(self) -> None:
        for asset in ("/", "/editor.css", "/preview.css", "/components.js", "/preview.js", "/editor.js"):
            st, body = self._req("GET", asset)
            self.assertEqual(st, 200, f"Failed serving {asset}")
            self.assertGreater(len(body), 100)

        st, body = self._req("GET", "/catalog")
        self.assertEqual(st, 200)
        cat_state = json.loads(body)
        self.assertGreaterEqual(len(cat_state["catalog"]), 20)
        self.assertEqual(cat_state["tokens"]["colors"]["primary"], "#315C4D")

        # Verify screen tree has nested groups
        groups = [n for n in cat_state["screenTree"] if n.get("isGroup")]
        self.assertTrue(len(groups) >= 2)

        # Verify lazy layout fetch for Group Overview using the entry's mapped screenId
        title_entry = next(x for x in cat_state["catalog"] if x.get("key") == "groups.overview.title" and x["locale"] == "en")
        st_l, body_l = self._req("GET", f"/layout?screen={title_entry['screenId']}")
        self.assertEqual(st_l, 200)
        lay = json.loads(body_l)
        self.assertTrue(lay["ok"])
        self.assertEqual(lay["screen"]["framework"], "swiftui")
        self.assertGreaterEqual(len(lay["screen"]["variants"]), 3)

        # Verify local banner asset is served safely
        st_a, data_a = self._req("GET", "/asset?path=Assets.xcassets/GroupBanner.imageset/group_banner.png")
        self.assertEqual(st_a, 200)
        self.assertTrue(data_a.startswith(b"\x89PNG"))

        # Individual submit + undo through HTTP API
        entry = next(x for x in cat_state["catalog"] if x.get("key") == "groups.overview.create" and x["locale"] == "en")
        st_s, body_s = self._req(
            "POST",
            "/changes",
            json.dumps([{"id": entry["id"], "original": entry["text"], "text": "Start New Group"}]),
            {"Content-Type": "application/json", "X-Review-Token": self.app.token},
        )
        self.assertEqual(st_s, 200)
        res_s = json.loads(body_s)
        self.assertEqual(res_s["success"], [entry["id"]])
        self.assertIn(entry["id"], res_s["undoable"])

        # Undo via HTTP API
        st_u, body_u = self._req(
            "POST",
            "/undo",
            json.dumps({"id": entry["id"]}),
            {"Content-Type": "application/json", "X-Review-Token": self.app.token},
        )
        self.assertEqual(st_u, 200)
        res_u = json.loads(body_u)
        reverted = next(x for x in res_u["catalog"] if x["id"] == entry["id"])
        self.assertEqual(reverted["text"], "Create Group")


if __name__ == "__main__":
    unittest.main()
