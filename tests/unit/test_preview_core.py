"""Unit tests for layout schema, sanitization, design tokens, dependencies, and independent caches."""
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
from preview.cache import CacheStore, structural_fingerprint
from preview.dependencies import DependencyGraph
from preview.design_tokens import extract_design_tokens
from preview.extractor import PreviewExtractor
from preview.schema import (
    MAX_LAYOUT_DEPTH,
    make_node,
    sanitize_asset_path,
    sanitize_css_value,
    validate_layouts_document,
    validate_screen_layout,
)


class TestSchemaAndSanitization(unittest.TestCase):
    def test_valid_layout_document(self) -> None:
        doc = {
            "schemaVersion": 1,
            "screens": [
                {
                    "id": "groups.overview",
                    "name": "Group View",
                    "framework": "swiftui",
                    "source": "Views/GroupView.swift",
                    "confidence": "high",
                    "layout": {
                        "id": "root",
                        "type": "vstack",
                        "properties": {"spacing": 16, "padding": 20, "alignment": "center"},
                        "children": [
                            {"id": "h1", "type": "heading", "textRef": "groups.title"},
                            {"id": "btn", "type": "button", "textRef": "groups.create", "properties": {"style": "primary"}},
                        ],
                    },
                }
            ],
        }
        clean, errors = validate_layouts_document(doc)
        self.assertEqual(errors, [])
        self.assertEqual(len(clean["screens"]), 1)
        self.assertEqual(clean["screens"][0]["layout"]["children"][0]["textRef"], "groups.title")

    def test_unsafe_css_and_asset_paths_rejected(self) -> None:
        self.assertIsNone(sanitize_css_value("backgroundColor", "url(https://evil.example/x.png)"))
        self.assertIsNone(sanitize_css_value("color", "expression(alert(1))"))
        self.assertIsNone(sanitize_css_value("color", "javascript:alert(1)"))
        self.assertEqual(sanitize_css_value("color", "#315C4D"), "#315C4D")
        self.assertEqual(sanitize_css_value("color", "var(--ui-primary)"), "var(--ui-primary)")

        self.assertIsNone(sanitize_asset_path("../secret.png"))
        self.assertIsNone(sanitize_asset_path("/etc/passwd"))
        self.assertIsNone(sanitize_asset_path("https://evil.example/img.png"))
        self.assertIsNone(sanitize_asset_path("assets/script.js"))
        self.assertEqual(sanitize_asset_path("assets/hero.png"), "assets/hero.png")

    def test_excessive_nesting_capped(self) -> None:
        node = {"id": "leaf", "type": "text", "textRef": "a"}
        for i in range(MAX_LAYOUT_DEPTH + 6):
            node = {"id": f"n-{i}", "type": "vstack", "children": [node]}
        clean, errors = validate_screen_layout({"id": "deep", "name": "Deep", "layout": node})
        self.assertIsNotNone(clean)
        self.assertTrue(any("nesting depth" in e for e in errors))


class TestDependencyGraphAndCycles(unittest.TestCase):
    def test_cycle_detection_and_safe_expansion(self) -> None:
        g = DependencyGraph()
        g.register_component(
            "comp_a",
            {
                "id": "comp_a",
                "source": "Components/A.swift",
                "dependencies": ["comp_b"],
                "layout": make_node("a", "vstack", children=[make_node("ref-b", "component_ref", component_ref="comp_b")]),
            },
        )
        g.register_component(
            "comp_b",
            {
                "id": "comp_b",
                "source": "Components/B.swift",
                "dependencies": ["comp_a"],
                "layout": make_node("b", "vstack", children=[make_node("ref-a", "component_ref", component_ref="comp_a")]),
            },
        )
        g.set_screen_dependencies("home", ["comp_a"])

        cycles = g.detect_cycles()
        self.assertTrue(len(cycles) >= 1)

        root = make_node("root", "vstack", children=[make_node("call-a", "component_ref", component_ref="comp_a")])
        expanded = g.resolve_node_references(root)
        # Should terminate safely with circular reference marker
        serialized = json.dumps(expanded)
        self.assertIn("Circular component reference", serialized)

        # Selective reverse invalidation
        _, affected_screens = g.affected_by_files({"Components/B.swift"})
        self.assertIn("home", affected_screens)


class TestCachingAndFingerprints(unittest.TestCase):
    def test_structural_fingerprint_ignores_text_only_changes(self) -> None:
        s1 = 'struct A: View { var body: some View { VStack { Text("Hello World") } } }'
        s2 = 'struct A: View { var body: some View { VStack { Text("Updated Copy!") } } }'
        s3 = 'struct A: View { var body: some View { HStack { Text("Updated Copy!") } } }'
        self.assertEqual(structural_fingerprint(s1, ".swift"), structural_fingerprint(s2, ".swift"))
        self.assertNotEqual(structural_fingerprint(s1, ".swift"), structural_fingerprint(s3, ".swift"))

    def test_localization_change_does_not_regenerate_layout_and_manual_layout_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "app"
            review = Path(tmp) / "review"
            (root / "Views").mkdir(parents=True)
            (root / "en.lproj").mkdir(parents=True)
            (root / "en.lproj" / "Localizable.strings").write_text(
                '"home.title" = "Welcome";\n"home.cta" = "Start";\n', encoding="utf-8"
            )
            (root / "Views" / "HomeView.swift").write_text(
                'import SwiftUI\nstruct HomeView: View {\n'
                '  var body: some View { VStack { Text("home.title"); Button("home.cta") {} } }\n'
                '}\n',
                encoding="utf-8",
            )
            r1 = copytool.scan(root, review, pregenerate=True)
            self.assertEqual(r1["layouts_generated"], 1)

            # Save a protected manual layout for another screen
            cs = CacheStore(review)
            cs.save_manual_layout("custom.screen", {
                "id": "custom.screen",
                "name": "Custom Screen",
                "framework": "generic",
                "layout": make_node("m-root", "vstack", children=[make_node("m-t", "heading", synthetic_text="Custom")]),
            })

            # Modify ONLY localization value (not Swift structure)
            (root / "en.lproj" / "Localizable.strings").write_text(
                '"home.title" = "Welcome Back";\n"home.cta" = "Get Started";\n', encoding="utf-8"
            )
            r2 = copytool.scan(root, review, pregenerate=True)
            self.assertEqual(r2["layouts_generated"], 0)
            self.assertEqual(r2["layouts_cached"], 1)

            # Manual layout must remain intact
            layouts = json.loads((review / "layouts.json").read_text(encoding="utf-8"))
            ids = {s["id"]: s for s in layouts["screens"]}
            self.assertIn("custom.screen", ids)
            self.assertTrue(ids["custom.screen"]["manual"])

    def test_design_token_extraction_xcassets_and_css(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cset = root / "Assets.xcassets" / "PrimaryBrand.colorset"
            cset.mkdir(parents=True)
            (cset / "Contents.json").write_text(
                json.dumps({
                    "colors": [
                        {"color": {"components": {"red": "0.192", "green": "0.361", "blue": "0.302"}}},
                        {"appearances": [{"appearance": "luminosity", "value": "dark"}], "color": {"components": {"red": "0.4", "green": "0.7", "blue": "0.6"}}},
                    ]
                }),
                encoding="utf-8",
            )
            tokens = extract_design_tokens(root, [cset / "Contents.json"])
            self.assertEqual(tokens["source"], "extracted")
            self.assertEqual(tokens["colors"]["primary"], "#315C4D")
            self.assertEqual(tokens["darkColors"]["primary"], "#66B299")


if __name__ == "__main__":
    unittest.main()
