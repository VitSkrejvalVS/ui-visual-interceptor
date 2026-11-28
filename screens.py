"""Deterministic hierarchical screen grouping with optional project overrides."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

FEATURE_FOLDERS = frozenset({
    "onboarding",
    "settings",
    "dashboard",
    "trends",
    "transactions",
    "groups",
    "group",
    "auth",
    "authentication",
    "profile",
    "account",
    "home",
    "billing",
    "subscription",
    "notifications",
    "checkout",
    "search",
    "analytics",
    "reports",
})

GENERIC_STEMS = frozenset({
    "localizable",
    "strings",
    "main",
    "infoplist",
    "index",
    "app",
    "messages",
    "translations",
    "common",
    "en",
    "de",
    "fr",
    "es",
    "cs",
    "ja",
    "zh",
    "ko",
    "pt",
    "it",
})


def label(s: str) -> str:
    """Turn a filename, identifier or key segment into a human-readable screen title."""
    s = re.sub(r"(?:Screen|Page|Controller|ViewController|Activity|Fragment)$", "", s, flags=re.I)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s)
    return re.sub(r"[_-]+", " ", s).strip().title()


def slugify(s: str) -> str:
    """Create a stable lowercase slug for screen and group identifiers."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", ".", s.strip().lower()).strip(".")
    return cleaned or "unassigned"


def parse_override(raw: Any) -> Tuple[str, str]:
    """Parse an override string ('Group / Screen' or 'Screen') or dict ({group, screen})."""
    if isinstance(raw, dict):
        grp = str(raw.get("group") or "").strip()
        scr = str(raw.get("screen") or grp or "Unassigned").strip()
        return grp, scr
    s = str(raw).strip()
    if "/" in s:
        parts = [p.strip() for p in s.split("/") if p.strip()]
        if len(parts) >= 2:
            return parts[0], parts[-1]
    return "", s or "Unassigned"


def infer_hierarchy(entry: Dict[str, Any], overrides: Dict[str, Any]) -> Tuple[str, str, str]:
    """Return (screen_group, screen_name, stable_screen_id) for a catalog entry."""
    key = entry.get("key", "") or ""
    rel_file = entry.get("file", "")
    path = Path(rel_file)

    keys_map = overrides.get("keys", {}) if isinstance(overrides, dict) else {}
    files_map = overrides.get("files", {}) if isinstance(overrides, dict) else {}

    explicit = keys_map.get(key) if key else None
    if not explicit:
        explicit = files_map.get(rel_file)

    if explicit:
        grp, scr = parse_override(explicit)
        sid = slugify(f"{grp}.{scr}" if grp and grp.lower() != scr.lower() else scr)
        return grp, scr, sid

    # 1. Source UI files (manual / extracted UI literals)
    if entry.get("mode") == "manual":
        stem_label = label(path.stem) or "Unassigned"
        parent_group = ""
        for part in path.parts[:-1]:
            if part.lower() in FEATURE_FOLDERS:
                parent_group = label(part)
                break
        if parent_group and parent_group.lower() == stem_label.lower():
            return "", stem_label, slugify(stem_label)
        if parent_group:
            return parent_group, stem_label, slugify(f"{parent_group}.{stem_label}")
        return "", stem_label, slugify(stem_label)

    # 2. Semantic localization key prefixes (e.g. onboarding.welcome.title or settings.notifications.enable)
    if key and re.match(r"^[A-Za-z][A-Za-z0-9_-]*[./][A-Za-z0-9_-]+", key) and not re.search(r"\s", key):
        segs = [seg for seg in re.split(r"[./]", key) if seg]
        if len(segs) >= 3:
            grp = label(segs[0])
            scr = label(segs[1])
            if grp and scr and grp.lower() != scr.lower():
                return grp, scr, slugify(f"{segs[0]}.{segs[1]}")
            return "", grp or "Unassigned", slugify(segs[0])
        if len(segs) >= 2:
            scr = label(segs[0]) or "Unassigned"
            return "", scr, slugify(segs[0])

    # 3. File stem fallback if descriptive
    if path.stem.lower() not in GENERIC_STEMS:
        scr = label(path.stem) or "Unassigned"
        return "", scr, slugify(scr)

    return "", "Unassigned", "unassigned"


def group(rows: List[Dict[str, Any]], overrides: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Assign screen, screenGroup, screenId and screenPath deterministically to catalog entries."""
    ov = overrides or {}
    for x in rows:
        grp, scr, sid = infer_hierarchy(x, ov)
        x["screen"] = scr
        x["screenId"] = sid
        x["screenGroup"] = grp
        x["screenPath"] = [grp, scr] if grp else [scr]
    return rows


def build_screen_tree(
    catalog: List[Dict[str, Any]],
    extra_screens: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Build a deterministic nested hierarchy of screen groups and screens for navigation."""
    groups_map: Dict[str, Dict[str, Any]] = {}
    standalone: Dict[str, Dict[str, Any]] = {}

    def ensure_screen(sid: str, name: str, grp: str, framework: str = "", source: str = "", variants: int = 1, confidence: str = "") -> Dict[str, Any]:
        if grp:
            g_id = slugify(grp)
            g_node = groups_map.setdefault(
                g_id,
                {"id": g_id, "name": grp, "isGroup": True, "count": 0, "children": {}},
            )
            s_node = g_node["children"].setdefault(
                sid,
                {
                    "id": sid,
                    "name": name,
                    "group": grp,
                    "isGroup": False,
                    "count": 0,
                    "framework": framework,
                    "source": source,
                    "variantCount": variants,
                    "confidence": confidence,
                },
            )
            if framework and not s_node["framework"]:
                s_node["framework"] = framework
            if source and not s_node["source"]:
                s_node["source"] = source
            if variants > s_node["variantCount"]:
                s_node["variantCount"] = variants
            if confidence and not s_node["confidence"]:
                s_node["confidence"] = confidence
            return s_node
        s_node = standalone.setdefault(
            sid,
            {
                "id": sid,
                "name": name,
                "group": "",
                "isGroup": False,
                "count": 0,
                "framework": framework,
                "source": source,
                "variantCount": variants,
                "confidence": confidence,
            },
        )
        if framework and not s_node["framework"]:
            s_node["framework"] = framework
        if source and not s_node["source"]:
            s_node["source"] = source
        if variants > s_node["variantCount"]:
            s_node["variantCount"] = variants
        if confidence and not s_node["confidence"]:
            s_node["confidence"] = confidence
        return s_node

    for entry in catalog:
        sid = entry.get("screenId") or slugify(entry.get("screen", "Unassigned"))
        name = entry.get("screen") or "Unassigned"
        grp = entry.get("screenGroup") or ""
        node = ensure_screen(sid, name, grp)
        node["count"] += 1

    catalog_sids = {
        (entry.get("screenId") or slugify(entry.get("screen", "Unassigned")))
        for entry in catalog
    }
    for sc in extra_screens or []:
        sid = sc.get("id")
        if not sid:
            continue
        # Avoid cluttering the navigator with 0-text sub-components/helper structs
        if catalog and sid not in catalog_sids:
            continue
        ensure_screen(
            sid,
            sc.get("name") or label(sid),
            sc.get("group") or "",
            framework=sc.get("framework") or "",
            source=sc.get("source") or "",
            variants=len(sc.get("variants") or []) or 1,
            confidence=sc.get("confidence") or "",
        )

    result: List[Dict[str, Any]] = []
    for g_node in sorted(groups_map.values(), key=lambda item: item["name"].lower()):
        children_list = sorted(g_node["children"].values(), key=lambda item: item["name"].lower())
        result.append({
            "id": g_node["id"],
            "name": g_node["name"],
            "isGroup": True,
            "count": sum(c["count"] for c in children_list),
            "children": children_list,
        })

    for s_node in sorted(
        standalone.values(),
        key=lambda item: (item["id"] == "unassigned", item["name"].lower()),
    ):
        result.append(s_node)

    return result
