"""Performance benchmark tests for 10/100, 50/1,000, and 100/5,000 synthetic apps."""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[2]
if str(SKILL_DIR) not in sys.path:
    sys.path.insert(0, str(SKILL_DIR))

import copytool
import editor
from preview.extractor import PreviewExtractor


def _generate_synthetic_swiftui_project(root: Path, num_screens: int, total_texts: int) -> None:
    (root / "Views").mkdir(parents=True, exist_ok=True)
    (root / "en.lproj").mkdir(parents=True, exist_ok=True)

    texts_per_screen = max(1, total_texts // num_screens)
    strings_lines = []
    for s in range(num_screens):
        sname = f"Feature{s:03d}View"
        body_lines = []
        for t in range(texts_per_screen):
            key = f"feature{s:03d}.screen.item{t:03d}"
            strings_lines.append(f'"{key}" = "Sample copy {s}-{t}";')
            if t == 0:
                body_lines.append(f'        Text("{key}").font(.title)')
            elif t == texts_per_screen - 1:
                body_lines.append(f'        Button("{key}") {{}}.buttonStyle(.borderedProminent)')
            elif t < 8:
                body_lines.append(f'        Text("{key}")')
        swift = (
            "import SwiftUI\n"
            f"struct {sname}: View {{\n"
            "  var body: some View {\n"
            "    VStack(spacing: 12) {\n"
            + "\n".join(body_lines)
            + "\n    }.padding(16)\n"
            "  }\n"
            "}\n"
        )
        (root / "Views" / f"{sname}.swift").write_text(swift, encoding="utf-8")

    (root / "en.lproj" / "Localizable.strings").write_text("\n".join(strings_lines) + "\n", encoding="utf-8")


def run_benchmark(num_screens: int, total_texts: int) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "app"
        review = Path(tmp) / "review"
        _generate_synthetic_swiftui_project(root, num_screens, total_texts)

        t0 = time.perf_counter()
        scan1 = copytool.scan(root, review, pregenerate=True)
        initial_scan_ms = (time.perf_counter() - t0) * 1000.0

        # Incremental scan with NO changes
        t1 = time.perf_counter()
        scan_noop = copytool.scan(root, review, pregenerate=True)
        noop_scan_ms = (time.perf_counter() - t1) * 1000.0

        # Incremental scan after isolated localization value edit (text-only)
        loc_path = root / "en.lproj" / "Localizable.strings"
        loc_txt = loc_path.read_text(encoding="utf-8").replace("Sample copy 0-0", "Updated copy 0-0", 1)
        loc_path.write_text(loc_txt, encoding="utf-8")
        t2 = time.perf_counter()
        scan_loc = copytool.scan(root, review, pregenerate=True)
        loc_edit_scan_ms = (time.perf_counter() - t2) * 1000.0

        # Incremental scan after isolated structural edit to 1 screen
        v0 = root / "Views" / "Feature000View.swift"
        v0.write_text(v0.read_text(encoding="utf-8").replace("VStack", "HStack", 1), encoding="utf-8")
        t3 = time.perf_counter()
        scan_struct = copytool.scan(root, review, pregenerate=True)
        struct_edit_scan_ms = (time.perf_counter() - t3) * 1000.0

        # Editor startup + single lazy layout fetch
        t4 = time.perf_counter()
        srv, app = editor.create_server(review / "catalog.json", root, host="127.0.0.1", port=0)
        editor_startup_ms = (time.perf_counter() - t4) * 1000.0
        t5 = time.perf_counter()
        _ = app.get_layout("feature000view")
        layout_fetch_ms = (time.perf_counter() - t5) * 1000.0
        srv.server_close()

        report = json.loads((review / "preview-report.json").read_text(encoding="utf-8"))
        return {
            "screens": num_screens,
            "targetTexts": total_texts,
            "actualStrings": scan1["strings"],
            "initialScanMs": round(initial_scan_ms, 1),
            "noopIncrementalScanMs": round(noop_scan_ms, 1),
            "textOnlyIncrementalScanMs": round(loc_edit_scan_ms, 1),
            "textOnlyLayoutsRegenerated": scan_loc["layouts_generated"],
            "structuralEditScanMs": round(struct_edit_scan_ms, 1),
            "structuralFilesReprocessed": report.get("filesReprocessed", 0),
            "structuralLayoutsCached": scan_struct["layouts_cached"],
            "noopCacheHitRatePct": round((scan_noop["cached"] / max(1, scan_noop["files"])) * 100.0, 1),
            "editorStartupMs": round(editor_startup_ms, 1),
            "cachedLayoutFetchMs": round(layout_fetch_ms, 2),
        }


class TestPerformanceBenchmarks(unittest.TestCase):
    def test_benchmarks_all_tiers(self) -> None:
        tiers = [(10, 100), (50, 1000), (100, 5000)]
        results = []
        for sc, tx in tiers:
            r = run_benchmark(sc, tx)
            results.append(r)
            # Verify caching guarantees hold at every scale
            self.assertEqual(r["textOnlyLayoutsRegenerated"], 0)
            self.assertEqual(r["structuralFilesReprocessed"], 1)
            self.assertEqual(r["noopCacheHitRatePct"], 100.0)
        print("\nBENCHMARK_RESULTS=" + json.dumps(results, indent=2))


if __name__ == "__main__":
    unittest.main()
