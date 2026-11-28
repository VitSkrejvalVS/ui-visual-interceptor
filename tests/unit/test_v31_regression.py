"""Regression test suite verifying all UI Copy Editor v3.1 features remain intact."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

import copytool
import direct
import screens


class TestV31Regressions(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        self.review = Path(self.tmp.name) / "review"
        self.root.mkdir(parents=True)
        self.review.mkdir(parents=True)

        # Create Apple .strings, .xcstrings, and SwiftUI files
        (self.root / "en.lproj").mkdir(parents=True)
        (self.root / "en.lproj" / "Localizable.strings").write_text(
            '"onboarding.welcome.title" = "Welcome Home";\n'
            '"settings.notifications.enable" = "Enable Alerts";\n'
            '"generic_ok" = "OK";\n',
            encoding="utf-8",
        )
        (self.root / "de.lproj").mkdir(parents=True)
        (self.root / "de.lproj" / "Localizable.strings").write_text(
            '"onboarding.welcome.title" = "Willkommen";\n',
            encoding="utf-8",
        )
        (self.root / "Localizable.xcstrings").write_text(
            json.dumps(
                {
                    "sourceLanguage": "en",
                    "strings": {
                        "groups.title": {
                            "localizations": {
                                "en": {"stringUnit": {"state": "translated", "value": "Group View"}},
                                "cs": {"stringUnit": {"state": "translated", "value": "Skupiny"}},
                            }
                        },
                        "groups.count": {
                            "localizations": {
                                "en": {"stringUnit": {"state": "translated", "value": "%lld members"}},
                            }
                        },
                    },
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        (self.root / "Views").mkdir(parents=True)
        (self.root / "Views" / "GroupView.swift").write_text(
            'import SwiftUI\nstruct GroupView: View {\n'
            '  var body: some View {\n'
            '    VStack { Text("Manual Label"); Button("Create Group") {} }\n'
            '  }\n'
            '}\n',
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_scan_incremental_cache_and_grouping(self) -> None:
        res1 = copytool.scan(self.root, self.review)
        self.assertEqual(res1["files"], 4)
        self.assertEqual(res1["cached"], 0)
        self.assertGreaterEqual(res1["strings"], 8)

        # Second scan should hit cache for all 4 files
        res2 = copytool.scan(self.root, self.review)
        self.assertEqual(res2["cached"], 4)

        catalog = json.loads((self.review / "catalog.json").read_text(encoding="utf-8"))
        by_key = {(x.get("key"), x.get("locale")): x for x in catalog if x.get("key")}
        self.assertEqual(by_key[("onboarding.welcome.title", "en")]["screenGroup"], "Onboarding")
        self.assertEqual(by_key[("onboarding.welcome.title", "en")]["screen"], "Welcome")
        self.assertEqual(by_key[("generic_ok", "en")]["screen"], "Unassigned")

    def test_custom_screen_map_overrides(self) -> None:
        (self.review / "screen-map.json").write_text(
            json.dumps({
                "keys": {"generic_ok": "Settings / General"},
                "files": {"Views/GroupView.swift": "Group View / Overview"},
            }),
            encoding="utf-8",
        )
        copytool.scan(self.root, self.review)
        catalog = json.loads((self.review / "catalog.json").read_text(encoding="utf-8"))
        ok_entry = next(x for x in catalog if x.get("key") == "generic_ok")
        self.assertEqual(ok_entry["screenGroup"], "Settings")
        self.assertEqual(ok_entry["screen"], "General")

    def test_direct_edit_conflict_detection_and_undo(self) -> None:
        copytool.scan(self.root, self.review)
        catalog = json.loads((self.review / "catalog.json").read_text(encoding="utf-8"))
        items = {x["id"]: x for x in catalog}

        # Direct edit on .strings
        entry_str = next(x for x in catalog if x.get("key") == "onboarding.welcome.title" and x["locale"] == "en")
        direct.edit(self.root, self.review, entry_str, "Welcome Back")
        self.assertIn('"Welcome Back"', (self.root / "en.lproj" / "Localizable.strings").read_text(encoding="utf-8"))

        # Undo restores original value
        direct.undo(self.root, self.review, items, entry_str["id"])
        self.assertIn('"Welcome Home"', (self.root / "en.lproj" / "Localizable.strings").read_text(encoding="utf-8"))

        # Direct edit on .xcstrings
        entry_xc = next(x for x in catalog if x.get("key") == "groups.title" and x["locale"] == "en")
        direct.edit(self.root, self.review, entry_xc, "Shared Groups")
        xc_data = json.loads((self.root / "Localizable.xcstrings").read_text(encoding="utf-8"))
        self.assertEqual(xc_data["strings"]["groups.title"]["localizations"]["en"]["stringUnit"]["value"], "Shared Groups")

        # Placeholder mismatch rejected
        entry_ph = next(x for x in catalog if x.get("key") == "groups.count")
        with self.assertRaises(ValueError):
            direct.edit(self.root, self.review, entry_ph, "no placeholder")

        # Conflict detection when file changes externally
        xc_data["strings"]["groups.title"]["localizations"]["en"]["stringUnit"]["value"] = "External Edit"
        (self.root / "Localizable.xcstrings").write_text(json.dumps(xc_data), encoding="utf-8")
        with self.assertRaises(ValueError):
            direct.edit(self.root, self.review, entry_xc, "Conflicting Edit")

    def test_apply_dry_run_and_write(self) -> None:
        copytool.scan(self.root, self.review)
        catalog = json.loads((self.review / "catalog.json").read_text(encoding="utf-8"))
        entry = next(x for x in catalog if x.get("key") == "onboarding.welcome.title" and x["locale"] == "en")
        (self.review / "changes.json").write_text(
            json.dumps([{"id": entry["id"], "original": entry["text"], "text": "Hello World"}]),
            encoding="utf-8",
        )
        dry = copytool.apply(self.root, self.review, write=False)
        self.assertEqual(dry["safe"], 1)
        self.assertIn('"Welcome Home"', (self.root / "en.lproj" / "Localizable.strings").read_text(encoding="utf-8"))

        applied = copytool.apply(self.root, self.review, write=True)
        self.assertEqual(applied["safe"], 1)
        self.assertIn('"Hello World"', (self.root / "en.lproj" / "Localizable.strings").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
