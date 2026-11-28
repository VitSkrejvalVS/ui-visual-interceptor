"""Preview extraction orchestrator: multi-framework detection, lazy layout extraction, caching and reports."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from screens import build_screen_tree, slugify
from . import SCHEMA_VERSION
from .adapters.base import BaseAdapter, TextCatalogLookup
from .adapters.generic import GenericFallbackAdapter
from .adapters.swiftui import SwiftUIAdapter
from .cache import CacheStore, save_json, sha256_text, structural_fingerprint
from .dependencies import DependencyGraph
from .design_tokens import extract_design_tokens
from .schema import SAFE_ASSET_EXTS, validate_screen_layout

ASSET_DIR_HINTS = frozenset({
    "assets",
    "images",
    "img",
    "icons",
    "media",
    "resources",
    "public",
    "static",
    "drawable",
    "assets.xcassets",
})


def _get_registered_adapters() -> List[BaseAdapter]:
    """Return all available framework adapters in detection order."""
    adapters: List[BaseAdapter] = [SwiftUIAdapter()]
    # Dynamically include additional Stage 3 adapters when present
    try:
        from .adapters.react_native import ReactNativeAdapter
        adapters.append(ReactNativeAdapter())
    except ImportError:
        pass
    try:
        from .adapters.react import ReactAdapter
        adapters.append(ReactAdapter())
    except ImportError:
        pass
    try:
        from .adapters.flutter import FlutterAdapter
        adapters.append(FlutterAdapter())
    except ImportError:
        pass
    try:
        from .adapters.html import HtmlAdapter
        adapters.append(HtmlAdapter())
    except ImportError:
        pass
    return adapters


def build_asset_index(root: Path, all_files: List[Path]) -> Dict[str, str]:
    """Index safe local image assets within permitted project asset directories."""
    index: Dict[str, str] = {}
    for p in all_files:
        if p.suffix.lower() not in SAFE_ASSET_EXTS:
            continue
        rel = p.relative_to(root).as_posix()
        parts_lower = [part.lower() for part in p.relative_to(root).parts[:-1]]
        in_asset_dir = any(
            part in ASSET_DIR_HINTS or part.endswith(".xcassets") or part.endswith(".imageset")
            for part in parts_lower
        )
        if not in_asset_dir and len(parts_lower) > 0:
            continue
        index[rel] = rel
        index[p.name] = rel
        index[p.stem.lower()] = rel
        # For Apple .imageset folders, index by imageset name
        if p.parent.name.endswith(".imageset"):
            imgset = p.parent.name[: -len(".imageset")]
            index[imgset] = rel
            index[imgset.lower()] = rel
    return index


def _collect_text_refs(node: Dict[str, Any], out: Set[str]) -> None:
    for field in ("textRef", "labelRef", "placeholderRef"):
        val = node.get(field)
        if isinstance(val, str) and val:
            out.add(val)
    for child in node.get("children") or []:
        if isinstance(child, dict):
            _collect_text_refs(child, out)


class PreviewExtractor:
    """Coordinates framework adapters, independent caches, dependency tracking and lazy generation."""

    def __init__(self, root: Path, review: Path):
        self.root = root.resolve()
        self.review = review.resolve()
        self.cache = CacheStore(self.review)
        self.adapters = _get_registered_adapters()
        self.fallback = GenericFallbackAdapter()

    def _discover_files(self) -> List[Path]:
        from copytool import discover_project_files

        return discover_project_files(self.root, self.review)

    def _refresh_tokens(self, all_files: List[Path]) -> Tuple[Dict[str, Any], bool]:
        theme_files = [
            p for p in all_files
            if p.suffix.lower() in {".css", ".scss"}
            or (p.name == "Contents.json" and ".colorset" in p.as_posix())
            or ("theme" in p.name.lower() or "token" in p.name.lower() or "color" in p.name.lower())
        ]
        hash_parts: List[str] = []
        for p in sorted(theme_files):
            try:
                st = p.stat()
                hash_parts.append(f"{p.relative_to(self.root).as_posix()}:{st.st_size}:{int(st.st_mtime)}")
            except OSError:
                continue
        theme_hash = sha256_text("\n".join(hash_parts))
        cached = self.cache.load_tokens()
        if cached.get("themeHash") == theme_hash and isinstance(cached.get("tokens"), dict):
            save_json(self.review / "design-tokens.json", cached["tokens"])
            return cached["tokens"], True

        tokens = extract_design_tokens(self.root, all_files)
        self.cache.save_tokens(theme_hash, tokens)
        save_json(self.review / "design-tokens.json", tokens)
        return tokens, False

    def _detect_active_adapters(self, all_files: List[Path]) -> List[BaseAdapter]:
        return [a for a in self.adapters if a.detect(self.root, all_files)]

    def _known_swift_views(self, swift_files: List[Path]) -> Set[str]:
        views: Set[str] = set()
        pat = re.compile(r"\bstruct\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]+>)?\s*:\s*[^{]*\bView\b")
        for p in swift_files:
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for m in pat.finditer(txt):
                views.add(m.group(1))
        return views

    def index_project(
        self,
        catalog: List[Dict[str, Any]],
        *,
        pregenerate: bool = False,
    ) -> Dict[str, Any]:
        """Discover frameworks, refresh design tokens, selectively invalidate caches, and build screen index."""
        all_files = self._discover_files()
        active_adapters = self._detect_active_adapters(all_files)
        frameworks = [a.framework for a in active_adapters]
        tokens, tokens_cached = self._refresh_tokens(all_files)
        asset_index = build_asset_index(self.root, all_files)
        lookup = TextCatalogLookup(catalog)

        layout_cache = self.cache.load_layouts()
        cached_screens: Dict[str, Dict[str, Any]] = dict(layout_cache.get("screens") or {})
        old_fps: Dict[str, str] = dict(layout_cache.get("fileFingerprints") or {})

        comp_cache = self.cache.load_components()
        dep_graph = DependencyGraph.from_dict(comp_cache)
        old_comp_hashes: Dict[str, str] = dict(comp_cache.get("fileHashes") or {})

        manual_layouts = self.cache.load_manual_layouts()

        # Track file fingerprints to invalidate only structurally changed files
        new_fps: Dict[str, str] = {}
        changed_files: Set[str] = set()
        existing_rel_files: Set[str] = set()
        source_by_adapter: List[Tuple[BaseAdapter, List[Path]]] = []

        for adapter in active_adapters:
            src_files = adapter.discover_sources(self.root, all_files)
            source_by_adapter.append((adapter, src_files))
            for p in src_files:
                rel = p.relative_to(self.root).as_posix()
                existing_rel_files.add(rel)
                try:
                    content = p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                fp = structural_fingerprint(content, p.suffix)
                new_fps[rel] = fp
                if old_fps.get(rel) != fp:
                    changed_files.add(rel)

        # Detect removed files
        removed_files = set(old_fps.keys()) - existing_rel_files

        # Invalidate screens whose source file changed/was removed OR whose shared component changed
        changed_comps, dependent_screens = dep_graph.affected_by_files(changed_files | removed_files)
        for sid in list(cached_screens.keys()):
            sc = cached_screens[sid]
            if sc.get("manual"):
                continue
            if sc.get("source") in changed_files or sc.get("source") in removed_files or sid in dependent_screens:
                cached_screens.pop(sid, None)
        for cid in changed_comps:
            dep_graph.components.pop(cid, None)

        # Record discovery cache
        self.cache.save_discovery({
            rel: {"structuralFingerprint": fp} for rel, fp in new_fps.items()
        })

        swift_files = [p for a, fs in source_by_adapter if a.framework == "swiftui" for p in fs]
        known_swift_views = self._known_swift_views(swift_files) if swift_files else set()

        layouts_generated = 0
        layouts_reused = 0
        files_reprocessed = 0
        screen_source_map: Dict[str, Dict[str, str]] = {}

        # Extract either all changed files (when pregenerate=True or small project <= 25 source files)
        # or only index screen sources for lazy on-demand generation on larger projects
        total_sources = sum(len(fs) for _, fs in source_by_adapter)
        # Extraction is fast (static parsing); always extract so text->screen mapping is accurate.
        should_extract_now = pregenerate or total_sources <= 400

        for adapter, src_files in source_by_adapter:
            for p in src_files:
                rel = p.relative_to(self.root).as_posix()
                # Check if cached screens already cover this unchanged file
                existing_for_file = [s for s in cached_screens.values() if s.get("source") == rel]
                if rel not in changed_files and existing_for_file:
                    layouts_reused += len(existing_for_file)
                    for sc in existing_for_file:
                        screen_source_map[sc["id"]] = {"file": rel, "framework": adapter.framework}
                    continue

                if not should_extract_now:
                    # Lazy index: map inferred screen ID -> source file without full parsing yet
                    inferred_sid = slugify(p.stem)
                    screen_source_map[inferred_sid] = {"file": rel, "framework": adapter.framework}
                    continue

                try:
                    content = p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                files_reprocessed += 1
                if isinstance(adapter, SwiftUIAdapter):
                    sc_list, comp_dict = adapter.extract_file(
                        self.root, p, content, lookup, tokens, asset_index, known_views=known_swift_views
                    )
                else:
                    sc_list, comp_dict = adapter.extract_file(
                        self.root, p, content, lookup, tokens, asset_index
                    )

                for cid, cdef in comp_dict.items():
                    dep_graph.register_component(cid, cdef)
                    old_comp_hashes[cid] = new_fps.get(rel, "")

                for sc in sc_list:
                    sid = sc["id"]
                    # Also register every screen struct as a composable component by its raw struct/component name
                    raw_sym = (sc.get("frameworkMeta") or {}).get("struct") or (sc.get("frameworkMeta") or {}).get("component") or (sc.get("frameworkMeta") or {}).get("widget")
                    if raw_sym:
                        sym_id = slugify(raw_sym)
                        if sym_id not in dep_graph.components:
                            dep_graph.register_component(sym_id, {
                                "id": sym_id,
                                "name": raw_sym,
                                "framework": sc.get("framework", ""),
                                "source": rel,
                                "dependencies": list(sc.get("dependencies") or []),
                                "layout": sc["layout"],
                            })
                    if sid in manual_layouts:
                        # Never overwrite manually authored layout
                        continue
                    cached_screens[sid] = sc
                    dep_graph.set_screen_dependencies(sid, sc.get("dependencies") or [])
                    screen_source_map[sid] = {"file": rel, "framework": adapter.framework}
                    layouts_generated += 1

        # Merge protected manual/agent layouts (never overwritten)
        for sid, m_raw in manual_layouts.items():
            clean_m, _ = validate_screen_layout(m_raw)
            if clean_m:
                clean_m["manual"] = True
                cached_screens[sid] = clean_m

        # Expand shared component references and collect shared key -> screen usage
        resolved_screens: Dict[str, Dict[str, Any]] = {}
        key_to_screens: Dict[str, Set[str]] = {}
        unresolved_screens: List[str] = []

        for sid, sc in cached_screens.items():
            expanded = dict(sc)
            expanded["layout"] = dep_graph.resolve_node_references(sc["layout"])
            exp_variants = []
            for v in sc.get("variants") or []:
                ev = dict(v)
                ev["layout"] = dep_graph.resolve_node_references(v["layout"])
                exp_variants.append(ev)
            expanded["variants"] = exp_variants
            resolved_screens[sid] = expanded

            refs: Set[str] = set()
            _collect_text_refs(expanded["layout"], refs)
            for v in exp_variants:
                _collect_text_refs(v["layout"], refs)
            for r in refs:
                key_to_screens.setdefault(r, set()).add(sid)
            if expanded.get("confidence") == "low" or expanded.get("unsupported"):
                unresolved_screens.append(sid)

        # Save independent caches and public artifacts
        self.cache.save_layouts({"screens": cached_screens, "fileFingerprints": new_fps})
        comp_payload = dep_graph.to_dict()
        comp_payload["fileHashes"] = old_comp_hashes
        self.cache.save_components(comp_payload)
        save_json(self.review / "components.json", comp_payload)

        # Save screens cache (for fast lazy editor startup)
        screen_tree = build_screen_tree(catalog, list(resolved_screens.values()))
        self.cache.save_screens({
            "screens": screen_source_map,
            "tree": screen_tree,
            "frameworks": frameworks,
        })

        layouts_doc = {
            "schemaVersion": SCHEMA_VERSION,
            "screens": sorted(resolved_screens.values(), key=lambda s: s["id"]),
        }
        save_json(self.review / "layouts.json", layouts_doc)

        shared_key_screens = {k: sorted(v) for k, v in key_to_screens.items() if len(v) > 1}
        report = {
            "schemaVersion": SCHEMA_VERSION,
            "frameworks": frameworks or ["generic"],
            "screens": len(resolved_screens),
            "layoutsGenerated": layouts_generated,
            "layoutsCached": layouts_reused,
            "filesReprocessed": files_reprocessed,
            "tokensCached": tokens_cached,
            "sharedComponents": len(dep_graph.components),
            "cycles": dep_graph.detect_cycles(),
            "unresolvedScreens": sorted(set(unresolved_screens)),
            "sharedKeyScreens": shared_key_screens,
        }
        save_json(self.review / "preview-report.json", report)
        out = dict(report)
        out["refScreens"] = {k: sorted(v) for k, v in key_to_screens.items()}
        out["screenInfo"] = {
            sid: {"name": sc.get("name", sid), "group": sc.get("group", ""), "source": sc.get("source", "")}
            for sid, sc in resolved_screens.items()
        }
        return out

    def get_screen_layout(self, screen_id: str, catalog: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Return a single screen's layout from cache, or generate it lazily on demand."""
        # 1. Manual / agent layout always wins
        manual_layouts = self.cache.load_manual_layouts()
        if screen_id in manual_layouts:
            clean, _ = validate_screen_layout(manual_layouts[screen_id])
            if clean:
                clean["manual"] = True
                return clean

        # 2. Check layout cache
        layout_cache = self.cache.load_layouts()
        cached_screens = layout_cache.get("screens") or {}
        comp_cache = self.cache.load_components()
        dep_graph = DependencyGraph.from_dict(comp_cache)

        if screen_id in cached_screens:
            sc = dict(cached_screens[screen_id])
            sc["layout"] = dep_graph.resolve_node_references(sc["layout"])
            sc["variants"] = [
                {**v, "layout": dep_graph.resolve_node_references(v["layout"])}
                for v in (sc.get("variants") or [])
            ]
            return sc

        # 3. Try matching cached screen by suffix, normalized name, or shared textRef overlap
        matching_entries = [
            e for e in catalog
            if (e.get("screenId") or slugify(e.get("screen", ""))) == screen_id
        ]
        target_refs = {e.get("key") or e["id"] for e in matching_entries}

        best_match: Optional[Dict[str, Any]] = None
        best_overlap = 0
        for sid, sc in cached_screens.items():
            if sid == screen_id or sid.endswith("." + screen_id) or slugify(sc.get("name", "")) == screen_id:
                best_match = sc
                break
            if target_refs:
                sc_refs: Set[str] = set()
                _collect_text_refs(sc.get("layout") or {}, sc_refs)
                overlap = len(sc_refs & target_refs)
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_match = sc

        if best_match is not None:
            out = dict(best_match)
            out["layout"] = dep_graph.resolve_node_references(best_match["layout"])
            out["variants"] = [
                {**v, "layout": dep_graph.resolve_node_references(v["layout"])}
                for v in (out.get("variants") or [])
            ]
            return out

        # 4. Lazy on-demand extraction from indexed source file
        screen_cache = self.cache.load_screens()
        src_info = (screen_cache.get("screens") or {}).get(screen_id)
        if not src_info:
            # Check catalog entries for this screen_id to locate a UI source file
            for entry in catalog:
                if (entry.get("screenId") or slugify(entry.get("screen", ""))) == screen_id:
                    rel = entry.get("file", "")
                    if rel.endswith((".swift", ".tsx", ".jsx", ".dart", ".html", ".htm")):
                        src_info = {"file": rel, "framework": ""}
                        break

        if src_info and src_info.get("file"):
            p = (self.root / src_info["file"]).resolve()
            if p.is_file() and p.is_relative_to(self.root):
                all_files = self._discover_files()
                tokens, _ = self._refresh_tokens(all_files)
                asset_index = build_asset_index(self.root, all_files)
                lookup = TextCatalogLookup(catalog)
                content = p.read_text(encoding="utf-8", errors="ignore")
                for adapter in self.adapters:
                    if src_info.get("framework") and adapter.framework != src_info["framework"]:
                        continue
                    if p.suffix.lower() not in adapter.extensions:
                        continue
                    sc_list, comp_dict = adapter.extract_file(self.root, p, content, lookup, tokens, asset_index)
                    for cid, cdef in comp_dict.items():
                        dep_graph.register_component(cid, cdef)
                    if sc_list:
                        chosen = next((s for s in sc_list if s["id"] == screen_id), sc_list[0])
                        cached_screens[chosen["id"]] = chosen
                        layout_cache["screens"] = cached_screens
                        self.cache.save_layouts(layout_cache)
                        chosen["layout"] = dep_graph.resolve_node_references(chosen["layout"])
                        return chosen

        # 5. Graceful fallback generated from catalog entries for this screen
        matching_entries = [
            e for e in catalog
            if (e.get("screenId") or slugify(e.get("screen", ""))) == screen_id
        ]
        sname = matching_entries[0]["screen"] if matching_entries else screen_id
        sgrp = matching_entries[0].get("screenGroup", "") if matching_entries else ""
        return self.fallback.build_fallback_screen(screen_id, sname, sgrp, matching_entries)
