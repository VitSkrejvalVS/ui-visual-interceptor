"""Integration tests covering all 6 framework adapters, shared components, mixed monorepo, and structured localization editing."""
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
from preview.extractor import PreviewExtractor


class TestFrameworkAdapters(unittest.TestCase):
    def test_swiftui_full_extraction_variants_and_shared_component(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "swift_app"
            review = Path(tmp) / "review"
            (root / "Components").mkdir(parents=True)
            (root / "Views" / "Groups").mkdir(parents=True)
            (root / "Localizable.xcstrings").write_text(
                json.dumps({
                    "sourceLanguage": "en",
                    "strings": {
                        "groups.title": {"localizations": {"en": {"stringUnit": {"value": "Group View"}}}},
                        "groups.description": {"localizations": {"en": {"stringUnit": {"value": "Collaborate with teammates"}}}},
                        "groups.create": {"localizations": {"en": {"stringUnit": {"value": "Create Group"}}}},
                        "groups.empty": {"localizations": {"en": {"stringUnit": {"value": "No groups yet"}}}},
                        "groups.delete_confirm": {"localizations": {"en": {"stringUnit": {"value": "Delete Group?"}}}},
                    },
                }),
                encoding="utf-8",
            )
            (root / "Components" / "PrimaryButton.swift").write_text(
                'import SwiftUI\n'
                'struct PrimaryButton: View {\n'
                '  var body: some View {\n'
                '    Button("groups.create") {}\n'
                '      .buttonStyle(.borderedProminent)\n'
                '      .cornerRadius(12)\n'
                '  }\n'
                '}\n',
                encoding="utf-8",
            )
            (root / "Views" / "Groups" / "GroupOverview.swift").write_text(
                'import SwiftUI\n'
                'struct GroupOverview: View {\n'
                '  var body: some View {\n'
                '    NavigationStack {\n'
                '      VStack(alignment: .center, spacing: 16) {\n'
                '        Text(String(localized: "groups.title"))\n'
                '          .font(.title)\n'
                '          .foregroundStyle(.primary)\n'
                '        Image(systemName: "person.2")\n'
                '        if items.isEmpty {\n'
                '          Text("groups.empty")\n'
                '        } else {\n'
                '          Text("groups.description")\n'
                '            .lineLimit(2)\n'
                '          PrimaryButton()\n'
                '        }\n'
                '        Chart {}\n'
                '        CustomUnsupportedWidget()\n'
                '      }\n'
                '      .padding(20)\n'
                '      .navigationTitle("groups.title")\n'
                '      .alert("groups.delete_confirm", isPresented: $showAlert) {\n'
                '        Button("Delete", role: .destructive) {}\n'
                '      }\n'
                '      .sheet(isPresented: $showSheet) {\n'
                '        VStack { Text("groups.create") }\n'
                '      }\n'
                '    }\n'
                '  }\n'
                '}\n',
                encoding="utf-8",
            )

            res = copytool.scan(root, review, pregenerate=True)
            self.assertIn("swiftui", res["frameworks"])
            layouts = json.loads((review / "layouts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(layouts["screens"]), 1)
            sc = layouts["screens"][0]
            self.assertEqual(sc["framework"], "swiftui")
            self.assertEqual(sc["group"], "Groups")
            # Variants: Default + Empty State + Alert Dialog + Modal Sheet
            variant_names = [v["name"] for v in sc["variants"]]
            self.assertIn("Default", variant_names)
            self.assertIn("Empty State", variant_names)
            self.assertIn("Alert Dialog", variant_names)
            self.assertIn("Modal Sheet", variant_names)
            # Shared component resolved & unsupported tracked
            self.assertIn("primarybutton", sc["dependencies"])
            self.assertEqual(len(sc["unsupported"]), 1)
            self.assertEqual(sc["unsupported"][0]["name"], "CustomUnsupportedWidget")

    def test_react_adapter_and_json_localization_direct_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "react_app"
            review = Path(tmp) / "review"
            (root / "src" / "locales").mkdir(parents=True)
            (root / "src" / "pages" / "settings").mkdir(parents=True)
            (root / "package.json").write_text('{"dependencies":{"react":"18.2.0","react-dom":"18.2.0"}}', encoding="utf-8")
            (root / "src" / "locales" / "en.json").write_text(
                json.dumps({
                    "settings": {
                        "notifications": {
                            "heading": "Notification Settings",
                            "save": "Save Preferences",
                        }
                    }
                }, indent=2),
                encoding="utf-8",
            )
            (root / "src" / "pages" / "settings" / "NotificationsPage.tsx").write_text(
                "import React from 'react';\n"
                "export function NotificationsPage({ t, showBanner }: any) {\n"
                "  return (\n"
                "    <section className=\"flex flex-col gap-4 p-6 bg-white rounded-xl\">\n"
                "      <h1 className=\"text-2xl font-bold\">{t('settings.notifications.heading')}</h1>\n"
                "      <input type=\"text\" placeholder=\"Email address\" />\n"
                "      <button className=\"bg-blue-600 text-white rounded-lg\">{t('settings.notifications.save')}</button>\n"
                "      {showBanner && <dialog><p>Saved!</p></dialog>}\n"
                "    </section>\n"
                "  );\n"
                "}\n",
                encoding="utf-8",
            )

            res = copytool.scan(root, review, pregenerate=True)
            self.assertIn("react", res["frameworks"])
            layouts = json.loads((review / "layouts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(layouts["screens"]), 1)
            sc = layouts["screens"][0]
            self.assertEqual(sc["framework"], "react")
            self.assertGreaterEqual(len(sc["variants"]), 2)

            # Test direct editing & undo on JSON localization dictionary
            catalog = json.loads((review / "catalog.json").read_text(encoding="utf-8"))
            items = {x["id"]: x for x in catalog}
            entry = next(x for x in catalog if x.get("key") == "settings.notifications.heading")
            self.assertEqual(entry["mode"], "json_dict")
            direct.edit(root, review, entry, "Alert Preferences")
            updated_json = json.loads((root / "src" / "locales" / "en.json").read_text(encoding="utf-8"))
            self.assertEqual(updated_json["settings"]["notifications"]["heading"], "Alert Preferences")
            self.assertEqual(updated_json["settings"]["notifications"]["save"], "Save Preferences")

            direct.undo(root, review, items, entry["id"])
            reverted_json = json.loads((root / "src" / "locales" / "en.json").read_text(encoding="utf-8"))
            self.assertEqual(reverted_json["settings"]["notifications"]["heading"], "Notification Settings")

    def test_react_native_adapter_and_stylesheet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rn_app"
            review = Path(tmp) / "review"
            (root / "screens").mkdir(parents=True)
            (root / "package.json").write_text('{"dependencies":{"react-native":"0.74.0"}}', encoding="utf-8")
            (root / "screens" / "ProfileScreen.tsx").write_text(
                "import React from 'react';\n"
                "import { SafeAreaView, Text, Pressable, TextInput, Switch, StyleSheet } from 'react-native';\n"
                "export function ProfileScreen() {\n"
                "  return (\n"
                "    <SafeAreaView style={styles.container}>\n"
                "      <Text style={styles.title}>Your Profile</Text>\n"
                "      <TextInput placeholder=\"Display name\" />\n"
                "      <Switch />\n"
                "      <Pressable style={styles.cta}><Text>Update Profile</Text></Pressable>\n"
                "    </SafeAreaView>\n"
                "  );\n"
                "}\n"
                "const styles = StyleSheet.create({\n"
                "  container: { padding: 20, backgroundColor: '#F8FAFC' },\n"
                "  title: { fontSize: 24, fontWeight: '700' },\n"
                "  cta: { borderRadius: 10 }\n"
                "});\n",
                encoding="utf-8",
            )
            res = copytool.scan(root, review, pregenerate=True)
            self.assertIn("react-native", res["frameworks"])
            layouts = json.loads((review / "layouts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(layouts["screens"]), 1)
            sc = layouts["screens"][0]
            self.assertEqual(sc["framework"], "react-native")
            self.assertEqual(sc["layout"]["properties"].get("backgroundColor"), "#F8FAFC")

    def test_flutter_adapter_and_arb_direct_edit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "flutter_app"
            review = Path(tmp) / "review"
            (root / "lib" / "l10n").mkdir(parents=True)
            (root / "lib" / "screens").mkdir(parents=True)
            (root / "pubspec.yaml").write_text("name: demo_flutter\n", encoding="utf-8")
            (root / "lib" / "l10n" / "app_en.arb").write_text(
                json.dumps({
                    "@@locale": "en",
                    "dashboardTitle": "Spending Trends",
                    "@dashboardTitle": {"description": "Main dashboard header"},
                    "exportCta": "Export CSV",
                }, indent=2),
                encoding="utf-8",
            )
            (root / "lib" / "screens" / "trends_screen.dart").write_text(
                "import 'package:flutter/material.dart';\n"
                "class TrendsScreen extends StatelessWidget {\n"
                "  Widget build(BuildContext context) {\n"
                "    return Scaffold(\n"
                "      appBar: AppBar(title: Text(AppLocalizations.of(context)!.dashboardTitle)),\n"
                "      body: Padding(\n"
                "        padding: EdgeInsets.all(16),\n"
                "        child: Column(\n"
                "          children: [\n"
                "            Text(l10n.dashboardTitle, style: TextStyle(fontSize: 24, fontWeight: FontWeight.bold)),\n"
                "            ElevatedButton(onPressed: null, child: Text(l10n.exportCta)),\n"
                "            Divider(),\n"
                "          ],\n"
                "        ),\n"
                "      ),\n"
                "    );\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            res = copytool.scan(root, review, pregenerate=True)
            self.assertIn("flutter", res["frameworks"])
            layouts = json.loads((review / "layouts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(layouts["screens"]), 1)
            self.assertEqual(layouts["screens"][0]["framework"], "flutter")

            # Direct ARB edit preserving @metadata
            catalog = json.loads((review / "catalog.json").read_text(encoding="utf-8"))
            items = {x["id"]: x for x in catalog}
            entry = next(x for x in catalog if x.get("key") == "dashboardTitle")
            self.assertEqual(entry["mode"], "arb")
            direct.edit(root, review, entry, "Monthly Trends")
            arb = json.loads((root / "lib" / "l10n" / "app_en.arb").read_text(encoding="utf-8"))
            self.assertEqual(arb["dashboardTitle"], "Monthly Trends")
            self.assertEqual(arb["@dashboardTitle"]["description"], "Main dashboard header")
            direct.undo(root, review, items, entry["id"])
            arb2 = json.loads((root / "lib" / "l10n" / "app_en.arb").read_text(encoding="utf-8"))
            self.assertEqual(arb2["dashboardTitle"], "Spending Trends")

    def test_native_html_adapter_and_generic_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "web_app"
            review = Path(tmp) / "review"
            root.mkdir()
            (root / "styles.css").write_text(":root { --primary-color: #1D4ED8; } .hero { padding: 24px; }", encoding="utf-8")
            (root / "checkout.html").write_text(
                "<!doctype html><html><body>"
                "<header><h1>Checkout</h1></header>"
                "<main class='hero'><p>Review your order before paying.</p>"
                "<form><input placeholder='Coupon code'><button>Place Order</button></form>"
                "<script>alert('xss')</script></main></body></html>",
                encoding="utf-8",
            )
            res = copytool.scan(root, review, pregenerate=True)
            self.assertIn("html", res["frameworks"])
            layouts = json.loads((review / "layouts.json").read_text(encoding="utf-8"))
            self.assertEqual(len(layouts["screens"]), 1)
            serialized = json.dumps(layouts["screens"][0])
            self.assertNotIn("alert('xss')", serialized)

            # Test generic fallback for an unmapped screen ID
            catalog = json.loads((review / "catalog.json").read_text(encoding="utf-8"))
            extractor = PreviewExtractor(root, review)
            fb = extractor.get_screen_layout("nonexistent.screen", catalog)
            self.assertEqual(fb["framework"], "generic")
            self.assertEqual(fb["confidence"], "low")

    def test_mixed_framework_monorepo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "monorepo"
            review = Path(tmp) / "review"
            (root / "ios" / "Views").mkdir(parents=True)
            (root / "web").mkdir(parents=True)
            (root / "ios" / "Views" / "WelcomeView.swift").write_text(
                'import SwiftUI\nstruct WelcomeView: View { var body: some View { VStack { Text("iOS Welcome") } } }\n',
                encoding="utf-8",
            )
            (root / "web" / "landing.html").write_text("<html><body><h1>Web Landing</h1></body></html>", encoding="utf-8")
            res = copytool.scan(root, review, pregenerate=True)
            self.assertIn("swiftui", res["frameworks"])
            self.assertIn("html", res["frameworks"])
            self.assertEqual(res["screens"], 2)


if __name__ == "__main__":
    unittest.main()
