"""Direct localization edits with optimistic concurrency and reversible history.

Supports deterministic atomic editing for:
- Apple .strings (mode='literal')
- Apple .xcstrings (mode='xcstrings')
- JSON localization dictionaries (mode='json_dict')
- Flutter ARB files (mode='arb')
"""
from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

from copytool import PLACE, extract, load, read, safe, save

DIRECT_MODES = frozenset({"literal", "xcstrings", "json_dict", "arb"})


def atomic(p: Path, s: str) -> None:
    """Write text atomically to p preserving original file mode."""
    fd, tmp = tempfile.mkstemp(dir=p.parent)
    os.close(fd)
    try:
        Path(tmp).write_bytes(s.encode("utf-8"))
        os.chmod(tmp, p.stat().st_mode & 0o777)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _detect_json_indent(raw: str) -> int:
    for line in raw.splitlines():
        m = re.match(r"^( +)\"", line)
        if m:
            return len(m.group(1))
    return 2


def _set_nested_json_key(obj: Dict[str, Any], path_parts: List[str], old: str, new: str) -> None:
    curr: Any = obj
    for part in path_parts[:-1]:
        if not isinstance(curr, dict) or part not in curr:
            raise ValueError("Localization key path not found; rescan before editing")
        curr = curr[part]
    leaf = path_parts[-1]
    if not isinstance(curr, dict) or curr.get(leaf) != old:
        raise ValueError("Source changed; rescan before editing")
    curr[leaf] = new


def replace(root: Path, x: Dict[str, Any], old: str, new: str) -> None:
    """Validate and apply a single deterministic localization update."""
    if (
        not isinstance(new, str)
        or sorted(PLACE.findall(old)) != sorted(PLACE.findall(new))
        or re.search(r"[<>\\]|[\x00-\x1f]", old + new)
    ):
        raise ValueError("Complex formatting or placeholders: manual review required")

    p = safe(root, x["file"])
    s = read(p)
    mode = x.get("mode")

    if mode == "xcstrings":
        obj = json.loads(s)
        unit = obj["strings"][x["key"]]["localizations"][x["locale"]]["stringUnit"]
        if unit["value"] != old:
            raise ValueError("Source changed; rescan before editing")
        unit["value"] = new
        result = json.dumps(obj, ensure_ascii=False, indent=_detect_json_indent(s)) + "\n"
    elif mode == "literal":
        rows, _ = extract(x["file"], s)
        matches = [r for r in rows if r["id"] == x["id"]]
        if len(matches) != 1 or matches[0]["text"] != old:
            raise ValueError("Source changed or ambiguous key")
        r = matches[0]
        result = s[: r["start"]] + json.dumps(new, ensure_ascii=False) + s[r["end"] :]
    elif mode == "json_dict":
        obj = json.loads(s)
        key_path = x.get("keyPath")
        if isinstance(key_path, list) and key_path:
            _set_nested_json_key(obj, key_path, old, new)
        else:
            if not isinstance(obj, dict) or obj.get(x["key"]) != old:
                raise ValueError("Source changed; rescan before editing")
            obj[x["key"]] = new
        result = json.dumps(obj, ensure_ascii=False, indent=_detect_json_indent(s)) + "\n"
    elif mode == "arb":
        obj = json.loads(s)
        if not isinstance(obj, dict) or obj.get(x["key"]) != old:
            raise ValueError("Source changed; rescan before editing")
        # Preserve @metadata entries and all other keys untouched
        obj[x["key"]] = new
        result = json.dumps(obj, ensure_ascii=False, indent=_detect_json_indent(s)) + "\n"
    else:
        raise ValueError("Unsupported direct edit")

    if read(p) != s:
        raise ValueError("Concurrent source change")
    atomic(p, result)


def edit(root: Path, review: Path, x: Dict[str, Any], new: str) -> None:
    """Apply a direct localization edit and record reversible history."""
    old = x["text"]
    history = load(review / "history.json", [])
    if old == new:
        return
    replace(root, x, old, new)
    history.append({"id": x["id"], "entry": dict(x), "old": old, "new": new, "time": time.time()})
    save(review / "history.json", history)
    x["text"] = new


def undo(root: Path, review: Path, items: Dict[str, Dict[str, Any]], ident: str) -> None:
    """Revert the most recent non-undone direct edit for an entry."""
    history = load(review / "history.json", [])
    idx = next(
        (i for i in range(len(history) - 1, -1, -1) if history[i]["id"] == ident and not history[i].get("undone")),
        None,
    )
    if idx is None:
        raise ValueError("No edit to undo")
    h = history[idx]
    x = items[ident]
    if x["text"] != h["new"]:
        raise ValueError("Current value does not match history")
    replace(root, x, h["new"], h["old"])
    x["text"] = h["old"]
    h["undone"] = True
    save(review / "history.json", history)
