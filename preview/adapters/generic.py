"""Generic fallback adapter for unsupported frameworks and manual/agent-assisted layouts."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

from screens import label, slugify
from ..schema import make_node
from .base import BaseAdapter, TextCatalogLookup


class GenericFallbackAdapter(BaseAdapter):
    """Produces graceful catalog-derived previews when no framework layout exists.

    Never overwrites manually authored or agent-assisted layouts.
    """

    framework = "generic"
    extensions = ()

    def detect(self, root: Path, all_files: List[Path]) -> bool:
        return True

    def discover_sources(self, root: Path, all_files: List[Path]) -> List[Path]:
        return []

    def extract_file(
        self,
        root: Path,
        file_path: Path,
        content: str,
        lookup: TextCatalogLookup,
        tokens: Dict[str, Any],
        asset_index: Dict[str, str],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        return [], {}

    def build_fallback_screen(
        self,
        screen_id: str,
        screen_name: str,
        screen_group: str,
        entries: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        """Build a clean low-confidence fallback screen from catalog entries."""
        seen_refs = set()
        children: List[Dict[str, Any]] = [
            make_node(
                f"{screen_id}-hdr",
                "navigation",
                properties={"title": screen_name or label(screen_id)},
                confidence="low",
            )
        ]

        for idx, entry in enumerate(entries):
            ref = entry.get("key") or entry["id"]
            if ref in seen_refs:
                continue
            seen_refs.add(ref)
            kind = (entry.get("kind") or "text").lower()
            if "button" in kind or "cta" in (entry.get("key") or "").lower() or "action" in (entry.get("key") or "").lower():
                ntype = "button"
                props = {"style": "primary"}
            elif "title" in kind or "heading" in kind or (entry.get("key") or "").endswith((".title", ".heading")):
                ntype = "heading"
                props = {"level": 2}
            elif "field" in kind or "input" in kind or "placeholder" in kind:
                ntype = "input"
                props = {}
            elif "toggle" in kind or "switch" in kind:
                ntype = "toggle"
                props = {"checked": True}
            else:
                ntype = "text"
                props = {}
            children.append(
                make_node(
                    f"{screen_id}-item-{idx}",
                    ntype,
                    text_ref=ref,
                    properties=props,
                    source={"file": entry.get("file", "")},
                    confidence="low",
                )
            )

        root_node = make_node(
            f"{screen_id}-fallback-root",
            "vstack",
            properties={"spacing": 12, "padding": 16},
            children=children,
            confidence="low",
        )
        screen = self.build_valid_screen({
            "id": screen_id or slugify(screen_name),
            "name": screen_name or label(screen_id),
            "group": screen_group,
            "framework": "generic",
            "source": entries[0].get("file", "") if entries else "",
            "confidence": "low",
            "confidenceReasons": ["Generated fallback from text catalog; no supported layout extracted"],
            "manual": False,
            "layout": root_node,
            "variants": [
                {
                    "id": "default",
                    "name": "Catalog Fallback",
                    "source": "inferred",
                    "layout": root_node,
                }
            ],
            "unsupported": [],
        })
        assert screen is not None
        return screen
