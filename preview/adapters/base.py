"""Base framework adapter interface and shared static analysis helpers."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..schema import make_node, sanitize_asset_path, validate_screen_layout


class TextCatalogLookup:
    """Fast lookup from extracted literal text or localization key to catalog entry IDs."""

    def __init__(self, catalog: List[Dict[str, Any]]):
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.by_key: Dict[str, List[Dict[str, Any]]] = {}
        self.by_file_text: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        self.by_text: Dict[str, List[Dict[str, Any]]] = {}
        self.by_file_text_lines: Dict[Tuple[str, str], List[Tuple[int, Dict[str, Any]]]] = {}

        for entry in catalog:
            self.by_id[entry["id"]] = entry
            key = entry.get("key")
            if key:
                self.by_key.setdefault(key, []).append(entry)
            text = entry.get("text")
            if isinstance(text, str):
                self.by_file_text.setdefault((entry.get("file", ""), text), []).append(entry)
                self.by_text.setdefault(text, []).append(entry)
                loc = entry.get("locator") or ""
                lm = re.match(r"line (\d+)", loc) if isinstance(loc, str) else None
                if lm:
                    self.by_file_text_lines.setdefault((entry.get("file", ""), text), []).append((int(lm.group(1)), entry))

    def resolve(self, *, key: Optional[str] = None, text: Optional[str] = None, file_rel: Optional[str] = None, line: Optional[int] = None) -> Optional[str]:
        """Resolve a localization key or literal string to a stable catalog reference.

        Returns the localization key when entries are keyed (so switching language updates
        automatically), or the catalog entry ID for unkeyed literal entries.
        """
        if key and key in self.by_key:
            return key
        if text and text in self.by_key:
            return text
        if text and file_rel and line and (file_rel, text) in self.by_file_text_lines:
            # Prefer the occurrence closest to the parsed source line (handles repeated literals)
            _, e = min(self.by_file_text_lines[(file_rel, text)], key=lambda t: abs(t[0] - line))
            return e.get("key") or e["id"]
        if text and file_rel and (file_rel, text) in self.by_file_text:
            e = self.by_file_text[(file_rel, text)][0]
            return e.get("key") or e["id"]
        if text and text in self.by_text:
            e = self.by_text[text][0]
            return e.get("key") or e["id"]
        return None


class BaseAdapter(ABC):
    """Modular adapter contract implemented by each supported UI framework."""

    framework: str = "generic"
    extensions: Tuple[str, ...] = ()

    @abstractmethod
    def detect(self, root: Path, all_files: List[Path]) -> bool:
        """Return True if this framework is present in the project."""

    @abstractmethod
    def discover_sources(self, root: Path, all_files: List[Path]) -> List[Path]:
        """Return source files belonging to this framework."""

    @abstractmethod
    def extract_file(
        self,
        root: Path,
        file_path: Path,
        content: str,
        lookup: TextCatalogLookup,
        tokens: Dict[str, Any],
        asset_index: Dict[str, str],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        """Extract (screens, shared_components) from a single source file.

        Must never execute project source code.
        """

    def build_valid_screen(self, raw_screen: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        clean, _ = validate_screen_layout(raw_screen)
        return clean

    @staticmethod
    def resolve_asset(name: str, asset_index: Dict[str, str]) -> Optional[str]:
        """Safely map an image asset name or relative path to a verified project asset path."""
        if not name:
            return None
        cleaned = name.strip().strip("\"'")
        if cleaned in asset_index:
            return asset_index[cleaned]
        stem = Path(cleaned).stem.lower()
        if stem in asset_index:
            return asset_index[stem]
        safe_rel = sanitize_asset_path(cleaned)
        if safe_rel and safe_rel in asset_index.values():
            return safe_rel
        return None


def find_balanced(text: str, start: int, open_ch: str, close_ch: str) -> int:
    """Find matching closing delimiter starting at `start` (where text[start] == open_ch).

    Respects single/double-quoted strings and // or /* */ comments. Returns -1 if unmatched.
    """
    n = len(text)
    if start >= n or text[start] != open_ch:
        return -1
    depth = 0
    i = start
    in_str: Optional[str] = None
    in_line_comment = False
    in_block_comment = False

    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue
        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue

        if ch == "/" and nxt == "/":
            in_line_comment = True
            i += 2
            continue
        if ch == "/" and nxt == "*":
            in_block_comment = True
            i += 2
            continue
        if ch in ('"', "'", "`"):
            in_str = ch
            i += 1
            continue

        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def split_top_level(text: str, sep: str = ",") -> List[str]:
    """Split text by sep only at bracket/paren/brace depth 0 outside strings."""
    parts: List[str] = []
    cur: List[str] = []
    depth_p = depth_b = depth_c = 0
    in_str: Optional[str] = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_str:
            cur.append(ch)
            if ch == "\\" and i + 1 < n:
                cur.append(text[i + 1])
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'", "`"):
            in_str = ch
            cur.append(ch)
        elif ch == "(":
            depth_p += 1
            cur.append(ch)
        elif ch == ")":
            depth_p = max(0, depth_p - 1)
            cur.append(ch)
        elif ch == "[":
            depth_b += 1
            cur.append(ch)
        elif ch == "]":
            depth_b = max(0, depth_b - 1)
            cur.append(ch)
        elif ch == "{":
            depth_c += 1
            cur.append(ch)
        elif ch == "}":
            depth_c = max(0, depth_c - 1)
            cur.append(ch)
        elif ch == sep and depth_p == 0 and depth_b == 0 and depth_c == 0:
            part = "".join(cur).strip()
            if part:
                parts.append(part)
            cur = []
        else:
            cur.append(ch)
        i += 1
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def unquote_literal(raw: str) -> Optional[str]:
    """Safely extract a static single or double quoted string literal."""
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1]
        return inner.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t")
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        inner = s[1:-1]
        return inner.replace("\\'", "'").replace("\\n", "\n").replace("\\t", "\t")
    return None


def line_number(source: str, offset: int) -> int:
    return source.count("\n", 0, max(0, offset)) + 1


def make_unsupported(node_id: str, name: str, line: int, reason: str, file_rel: str) -> Dict[str, Any]:
    return make_node(
        node_id,
        "unsupported",
        properties={"originalComponent": name, "reason": reason},
        source={"file": file_rel, "line": line},
        confidence="low",
    )
