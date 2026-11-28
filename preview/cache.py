"""Independent versioned caches with structural fingerprinting and selective invalidation."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import CACHE_VERSION, SCHEMA_VERSION

STRING_LITERAL_RE = re.compile(r'"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'')
COMMENT_RE = re.compile(r"//[^\n]*|/\*[\s\S]*?\*/")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def structural_fingerprint(text: str, suffix: str) -> str:
    """Hash source structure while normalizing plain string literal values.

    Text-only literal edits preserve the structural fingerprint so layouts do
    not need unnecessary regeneration when only copy changes.
    """
    no_comments = COMMENT_RE.sub("", text)
    if suffix.lower() in {".swift", ".tsx", ".jsx", ".ts", ".js", ".dart"}:
        normalized = STRING_LITERAL_RE.sub('""', no_comments)
    elif suffix.lower() in {".html", ".htm"}:
        # Preserve tag structure & attributes, normalize visible text between tags
        normalized = re.sub(r">([^<]+)<", "><", no_comments)
    else:
        normalized = no_comments
    collapsed = re.sub(r"\s+", " ", normalized).strip()
    return sha256_text(collapsed)


def load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


class CacheStore:
    """Manages independent versioned caches inside the review directory.

    Caches:
    - caches/discovery-cache.json    : discovered files and metadata
    - cache.json                     : text extraction cache (backward compatible with v3.1)
    - caches/localization-cache.json : parsed localization dictionaries
    - caches/screen-cache.json       : screen hierarchy & mappings
    - layout-cache.json              : per-screen extracted layouts + structural fingerprints
    - caches/tokens-cache.json       : extracted design tokens + theme file hashes
    - caches/components-cache.json   : shared reusable components + dependency graph
    - manual-layouts.json            : manually authored or agent-assisted layouts (never auto-overwritten)
    """

    def __init__(self, review_dir: Path):
        self.review = review_dir
        self.caches_dir = review_dir / "caches"
        self.discovery_path = self.caches_dir / "discovery-cache.json"
        self.text_path = review_dir / "cache.json"
        self.localization_path = self.caches_dir / "localization-cache.json"
        self.screen_path = self.caches_dir / "screen-cache.json"
        self.layout_cache_path = review_dir / "layout-cache.json"
        self.tokens_cache_path = self.caches_dir / "tokens-cache.json"
        self.components_cache_path = self.caches_dir / "components-cache.json"
        self.manual_layouts_path = review_dir / "manual-layouts.json"

    def _load_versioned(self, path: Path, default_payload: Dict[str, Any]) -> Dict[str, Any]:
        raw = load_json(path, None)
        if not isinstance(raw, dict):
            return dict(default_payload)
        if raw.get("cacheVersion") != CACHE_VERSION or raw.get("schemaVersion", SCHEMA_VERSION) != SCHEMA_VERSION:
            return dict(default_payload)
        return raw

    def _save_versioned(self, path: Path, payload: Dict[str, Any]) -> None:
        out = dict(payload)
        out["cacheVersion"] = CACHE_VERSION
        out["schemaVersion"] = SCHEMA_VERSION
        save_json(path, out)

    # Discovery cache
    def load_discovery(self) -> Dict[str, Any]:
        return self._load_versioned(self.discovery_path, {"files": {}})

    def save_discovery(self, files_meta: Dict[str, Any]) -> None:
        self._save_versioned(self.discovery_path, {"files": files_meta})

    # Localization cache
    def load_localization(self) -> Dict[str, Any]:
        return self._load_versioned(self.localization_path, {"files": {}, "keyIndex": {}})

    def save_localization(self, data: Dict[str, Any]) -> None:
        self._save_versioned(self.localization_path, data)

    # Screen identification cache
    def load_screens(self) -> Dict[str, Any]:
        return self._load_versioned(self.screen_path, {"screens": {}, "mapHash": ""})

    def save_screens(self, data: Dict[str, Any]) -> None:
        self._save_versioned(self.screen_path, data)

    # Layout cache
    def load_layouts(self) -> Dict[str, Any]:
        return self._load_versioned(self.layout_cache_path, {"screens": {}, "fileFingerprints": {}})

    def save_layouts(self, data: Dict[str, Any]) -> None:
        self._save_versioned(self.layout_cache_path, data)

    # Design tokens cache
    def load_tokens(self) -> Dict[str, Any]:
        return self._load_versioned(self.tokens_cache_path, {"themeHash": "", "tokens": None})

    def save_tokens(self, theme_hash: str, tokens: Dict[str, Any]) -> None:
        self._save_versioned(self.tokens_cache_path, {"themeHash": theme_hash, "tokens": tokens})

    # Shared components cache
    def load_components(self) -> Dict[str, Any]:
        return self._load_versioned(self.components_cache_path, {"components": {}, "screenDependencies": {}, "fileHashes": {}})

    def save_components(self, data: Dict[str, Any]) -> None:
        self._save_versioned(self.components_cache_path, data)

    # Manual / agent-assisted layouts (NEVER overwritten by incremental scans)
    def load_manual_layouts(self) -> Dict[str, Dict[str, Any]]:
        raw = load_json(self.manual_layouts_path, {})
        if not isinstance(raw, dict):
            return {}
        screens = raw.get("screens") if "screens" in raw and isinstance(raw["screens"], dict) else raw
        return {k: v for k, v in screens.items() if isinstance(v, dict)}

    def save_manual_layout(self, screen_id: str, screen_def: Dict[str, Any]) -> None:
        existing = self.load_manual_layouts()
        copy_def = dict(screen_def)
        copy_def["manual"] = True
        existing[screen_id] = copy_def
        save_json(self.manual_layouts_path, {"schemaVersion": SCHEMA_VERSION, "screens": existing})
