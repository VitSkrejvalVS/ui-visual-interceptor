#!/usr/bin/env python3
"""Conservative deterministic UI copy extraction, layout indexing and safe application."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from screens import build_screen_tree, group

SKIP = {
    ".git",
    ".build",
    "build",
    "dist",
    "node_modules",
    "Pods",
    "vendor",
    "DerivedData",
    ".agents",
    ".ui-copy",
    ".next",
    ".nuxt",
    ".dart_tool",
    "coverage",
    "Tests",
    "tests",
    "__tests__",
    "__pycache__",
}

SWIFT = re.compile(
    r'\b(Text|Button|Label|Toggle|Section|navigationTitle|accessibilityLabel|accessibilityHint|alert|confirmationDialog|TextField|SecureField)\s*\(\s*("(?:[^"\\\n]|\\.)*")'
)
STRINGS = re.compile(r'^\s*("(?:[^"\\\n]|\\.)*")\s*=\s*("(?:[^"\\\n]|\\.)*")\s*;', re.M)
PLACE = re.compile(
    r"%(?:\d+\$)?(?:[-+0 #]*\d*(?:\.\d+)?(?:ll|l|z)?[a-zA-Z@%])|\{\{[^{}]+\}\}|\$\{[^{}]+\}|\{[^{}]+\}"
)

LOCALE_DIR_NAMES = frozenset({"locales", "locale", "i18n", "l10n", "translations", "lang", "langs", "messages"})
LOCALE_CODE_RE = re.compile(r"^(?:[a-z]{2}(?:[-_][A-Za-z]{2,4})?)$")

JSX_TEXT_RE = re.compile(
    r"<(h[1-6]|p|button|a|label|span|li|th|td|Text|Button|Title|Heading)\b[^>]*>\s*([^<>{}\n][^<>{}]*?)\s*</\1>"
)
JSX_ATTR_RE = re.compile(r'\b(placeholder|aria-label|title|alt)\s*=\s*"([^"\\\n]{2,140})"')
DART_TEXT_RE = re.compile(
    r"\b(Text|ElevatedButton|TextButton|OutlinedButton|AppBar)\s*\(\s*(?:const\s+)?['\"]([^'\"\\\n]{1,180})['\"]"
)
HTML_TEXT_RE = re.compile(
    r"<(h[1-6]|p|button|a|label|li|th|td|title|caption)\b[^>]*>\s*([^<>\n][^<>]{0,200}?)\s*</\1>",
    re.IGNORECASE,
)

SOURCE_SUFFIXES = frozenset({
    ".swift",
    ".strings",
    ".xcstrings",
    ".arb",
    ".json",
    ".tsx",
    ".jsx",
    ".ts",
    ".js",
    ".dart",
    ".html",
    ".htm",
})


def digest(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def load(p: Path, default: Any) -> Any:
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def save(p: Path, x: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(x, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read(p: Path) -> str:
    return p.read_bytes().decode("utf-8")


def safe(root: Path, rel: str) -> Path:
    """Resolve a project-relative path while preventing traversal and symlink escapes."""
    raw = Path(rel)
    if raw.is_absolute() or ".." in raw.parts:
        raise ValueError(f"Unsafe path outside project root: {rel}")
    candidate = root / raw
    # Reject symlinks anywhere along the path
    cur = root
    for part in raw.parts:
        cur = cur / part
        if cur.is_symlink():
            raise ValueError(f"Symlink access denied: {rel}")
    p = candidate.resolve()
    p.relative_to(root.resolve())
    return p


def is_localization_json(rel_path: str) -> bool:
    """Conservatively identify JSON localization dictionary files (not package.json/tsconfig/etc.)."""
    p = Path(rel_path)
    if p.suffix.lower() != ".json":
        return False
    lower_name = p.name.lower()
    if lower_name in {
        "package.json",
        "package-lock.json",
        "tsconfig.json",
        "jsconfig.json",
        "contents.json",
        "composer.json",
        "manifest.json",
        "app.json",
        "eas.json",
        "angular.json",
        "settings.json",
    }:
        return False
    parts_lower = [part.lower() for part in p.parts[:-1]]
    if any(part in LOCALE_DIR_NAMES for part in parts_lower):
        return True
    if LOCALE_CODE_RE.match(p.stem) and any(part in {"public", "src", "assets", "resources", "static"} for part in parts_lower):
        return True
    if lower_name.endswith(".i18n.json") or lower_name.endswith(".messages.json"):
        return True
    return False


def infer_json_locale(rel_path: str) -> str:
    p = Path(rel_path)
    if LOCALE_CODE_RE.match(p.stem):
        return p.stem
    for part in reversed(p.parts[:-1]):
        if LOCALE_CODE_RE.match(part):
            return part
    return "source"


def _flatten_json_strings(obj: Any, prefix: List[str], out: List[Tuple[str, List[str], str]]) -> int:
    """Flatten nested JSON string dictionaries; return count of non-string/complex entries."""
    unresolved = 0
    if not isinstance(obj, dict):
        return 1
    for k, v in obj.items():
        if not isinstance(k, str):
            unresolved += 1
            continue
        path = prefix + [k]
        if isinstance(v, str):
            out.append((".".join(path), path, v))
        elif isinstance(v, dict):
            unresolved += _flatten_json_strings(v, path, out)
        else:
            unresolved += 1
    return unresolved


def discover_project_files(root: Path, review: Optional[Path] = None) -> List[Path]:
    """List non-symlink project files excluding build/vcs/review directories."""
    try:
        names = (
            subprocess.check_output(
                ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                stderr=subprocess.DEVNULL,
            )
            .decode("utf-8", errors="ignore")
            .split("\0")
        )
        candidates: Iterable[Path] = (root / n for n in sorted(set(names)) if n)
    except (subprocess.CalledProcessError, FileNotFoundError):
        candidates = (
            Path(d) / n
            for d, dirs, ns in os.walk(root)
            for _ in [dirs.__setitem__(slice(None), [x for x in sorted(dirs) if x not in SKIP and not x.startswith(".")])]
            for n in sorted(ns)
        )

    out: List[Path] = []
    root_resolved = root.resolve()
    review_resolved = review.resolve() if review else None
    for p in candidates:
        try:
            if p.is_symlink() or not p.is_file():
                continue
            rel_parts = p.relative_to(root).parts
            if any(x in SKIP for x in rel_parts):
                continue
            resolved = p.resolve()
            if not resolved.is_relative_to(root_resolved):
                continue
            if review_resolved and resolved.is_relative_to(review_resolved):
                continue
            out.append(p)
        except (OSError, ValueError):
            continue
    return out


def files(root: Path, review: Path) -> Iterable[Path]:
    """Yield copy-relevant source and localization files."""
    for p in discover_project_files(root, review):
        suf = p.suffix.lower()
        if suf in {".swift", ".strings", ".xcstrings", ".arb", ".tsx", ".jsx", ".dart", ".html", ".htm"}:
            yield p
        elif suf == ".json" and is_localization_json(p.relative_to(root).as_posix()):
            yield p


def extract(rel: str, s: str) -> Tuple[List[Dict[str, Any]], int]:
    """Deterministically extract UI text entries from a single file."""
    out: List[Dict[str, Any]] = []
    unresolved = 0

    def add(text: str, kind: str, loc: str, **extra: Any) -> None:
        out.append(
            dict(
                id=digest(rel + "\0" + loc)[:24],
                text=text,
                screen=Path(rel).stem,
                kind=kind,
                locale=extra.pop("locale", "source"),
                file=rel,
                locator=loc,
                **extra,
            )
        )

    if rel.endswith(".xcstrings"):
        obj = json.loads(s)
        for key, entry in obj.get("strings", {}).items():
            for lang, loc in entry.get("localizations", {}).items():
                unit = loc.get("stringUnit", {})
                val = unit.get("value")
                if isinstance(val, str):
                    add(val, "Localization", json.dumps([key, lang], ensure_ascii=False), locale=lang, mode="xcstrings", key=key)
                if loc.get("variations") or loc.get("substitutions"):
                    unresolved += 1
            if not entry.get("localizations"):
                unresolved += 1
    elif rel.endswith(".strings"):
        for m in STRINGS.finditer(s):
            raw = m.group(2)
            try:
                val = json.loads(raw)
                key = json.loads(m.group(1))
            except ValueError:
                unresolved += 1
                continue
            if not val.strip():
                continue
            locale = next((x[:-6] for x in Path(rel).parts if x.endswith(".lproj")), "source")
            add(val, "Localization", key, locale=locale, mode="literal", key=key, start=m.start(2), end=m.end(2), raw=raw)
    elif rel.endswith(".arb"):
        obj = json.loads(s)
        if not isinstance(obj, dict):
            return [], 1
        locale = obj.get("@@locale") or infer_json_locale(rel)
        for key, val in obj.items():
            if key.startswith("@"):
                continue
            if isinstance(val, str):
                meta = obj.get(f"@{key}", {}) if isinstance(obj.get(f"@{key}"), dict) else {}
                ctx = meta.get("description") if isinstance(meta.get("description"), str) else ""
                extra: Dict[str, Any] = {"locale": locale, "mode": "arb", "key": key}
                if ctx:
                    extra["context"] = ctx
                add(val, "Localization", key, **extra)
            else:
                unresolved += 1
    elif rel.endswith(".json") and is_localization_json(rel):
        obj = json.loads(s)
        locale = infer_json_locale(rel)
        flat: List[Tuple[str, List[str], str]] = []
        unresolved += _flatten_json_strings(obj, [], flat)
        for key, key_path, val in flat:
            if not val.strip():
                continue
            add(val, "Localization", key, locale=locale, mode="json_dict", key=key, keyPath=key_path)
    elif rel.endswith(".swift"):
        # Swift regex is discovery only: matches in comments and localization keys need human/agent review.
        for m in SWIFT.finditer(s):
            raw = m.group(2)
            try:
                val = json.loads(raw)
            except ValueError:
                unresolved += 1
                continue
            if not val.strip():
                continue
            add(val, m.group(1), f"line {s.count(chr(10), 0, m.start()) + 1}, offset {m.start(2)}", mode="manual")
    elif rel.endswith((".tsx", ".jsx")):
        for m in JSX_TEXT_RE.finditer(s):
            val = re.sub(r"\s+", " ", m.group(2)).strip()
            if not val or val.startswith("{"):
                continue
            add(val, m.group(1), f"line {s.count(chr(10), 0, m.start()) + 1}, offset {m.start(2)}", mode="manual")
        for m in JSX_ATTR_RE.finditer(s):
            val = m.group(2).strip()
            if not val:
                continue
            add(val, m.group(1), f"line {s.count(chr(10), 0, m.start()) + 1}, offset {m.start(2)}", mode="manual")
    elif rel.endswith(".dart"):
        for m in DART_TEXT_RE.finditer(s):
            val = m.group(2).strip()
            if not val:
                continue
            add(val, m.group(1), f"line {s.count(chr(10), 0, m.start()) + 1}, offset {m.start(2)}", mode="manual")
    elif rel.endswith((".html", ".htm")):
        for m in HTML_TEXT_RE.finditer(s):
            val = re.sub(r"\s+", " ", m.group(2)).strip()
            if not val:
                continue
            add(val, m.group(1).lower(), f"line {s.count(chr(10), 0, m.start()) + 1}, offset {m.start(2)}", mode="manual")

    return out, unresolved


def remap_entries_to_layout_screens(
    catalog: List[Dict[str, Any]],
    ref_screens: Dict[str, List[str]],
    screen_info: Dict[str, Dict[str, str]],
    screen_map: Dict[str, Any],
) -> int:
    """Assign each entry to the extracted layout screen that actually renders it.

    Ensures the navigator screen and the visual preview always match. Explicit
    screen-map.json overrides win. Keyed localization entries are remapped only
    when used by exactly one screen; source literals prefer screens from their own file.
    """
    keys_ov = (screen_map or {}).get("keys", {}) if isinstance(screen_map, dict) else {}
    files_ov = (screen_map or {}).get("files", {}) if isinstance(screen_map, dict) else {}
    screens_ov = (screen_map or {}).get("screens", {}) if isinstance(screen_map, dict) else {}
    from screens import parse_override, slugify
    moved = 0
    for x in catalog:
        if (x.get("key") and x["key"] in keys_ov) or x.get("file") in files_ov:
            continue
        ref = x.get("key") or x["id"]
        sids = [s for s in ref_screens.get(ref, []) if s in screen_info]
        if sids and (x.get("mode") == "manual" or len(sids) == 1):
            same_file = [s for s in sids if screen_info[s].get("source") == x.get("file")]
            sid = (same_file or sids)[0]
            info = screen_info[sid]
            grp = info.get("group") or ""
            x["screenId"] = sid
            x["screen"] = info.get("name") or sid
            x["screenGroup"] = grp
            x["screenPath"] = [grp, x["screen"]] if grp else [x["screen"]]
            moved += 1
        # Apply optional screen-level consolidation overrides (e.g. merging sub-views into parent screens)
        cur_sid = x.get("screenId") or ""
        if cur_sid in screens_ov:
            grp, scr = parse_override(screens_ov[cur_sid])
            x["screenGroup"] = grp
            x["screen"] = scr
            x["screenId"] = slugify(f"{grp}.{scr}" if grp and grp.lower() != scr.lower() else scr)
            x["screenPath"] = [grp, scr] if grp else [scr]
            moved += 1
    return moved


def scan(root: Path, review: Path, *, pregenerate: bool = False, verbose: bool = False) -> Dict[str, Any]:
    """Incrementally scan project texts, screen hierarchy, tokens and optional layouts."""
    if load(review / "changes.json", []):
        raise SystemExit("Pending approvals: use a new review directory or apply first.")

    cache = load(review / "cache.json", {})
    new: Dict[str, Any] = {}
    catalog: List[Dict[str, Any]] = []
    missed: List[str] = []
    reused = 0
    loc_files_cache: Dict[str, Any] = {}

    for p in files(root, review):
        rel = p.relative_to(root).as_posix()
        try:
            s = read(p)
            h = digest(s)
            old = cache.get(rel, {})
            if old.get("hash") == h and old.get("version") == 3:
                rec = old
                reused += 1
            else:
                rows, n = extract(rel, s)
                rec = {"hash": h, "version": 3, "rows": rows, "unresolved": n}
            new[rel] = rec
            catalog.extend(rec["rows"])
            if p.suffix.lower() in {".strings", ".xcstrings", ".arb", ".json"}:
                loc_files_cache[rel] = {"hash": h, "count": len(rec["rows"])}
        except (ValueError, OSError):
            missed.append(rel)

    ids: Dict[str, Any] = {}
    duplicates = set()
    for x in catalog:
        if x["id"] in ids:
            duplicates.add(x["id"])
        ids[x["id"]] = x
    catalog = [x for x in catalog if x["id"] not in duplicates]

    screen_map = load(review / "screen-map.json", {})
    group(catalog, screen_map)

    # Index preview metadata & tokens (and optionally pregenerate layouts)
    preview_summary: Dict[str, Any] = {}
    try:
        from preview.cache import CacheStore
        from preview.extractor import PreviewExtractor

        cache_store = CacheStore(review)
        key_index: Dict[str, List[str]] = {}
        for x in catalog:
            if x.get("key"):
                key_index.setdefault(x["key"], []).append(x["id"])
        cache_store.save_localization({"files": loc_files_cache, "keyIndex": key_index})

        extractor = PreviewExtractor(root, review)
        preview_summary = extractor.index_project(catalog, pregenerate=pregenerate)
        # Also include any cached 1:1 HTML/CSS replica bindings in ref_screens
        from preview.html_replica import list_replicas, load_replica
        ref_screens = preview_summary.pop("refScreens", {}) or {}
        screen_info = preview_summary.pop("screenInfo", {}) or {}
        for rep_sid in list_replicas(review):
            rep = load_replica(review, rep_sid)
            if not rep:
                continue
            if rep_sid not in screen_info:
                parts = rep_sid.split(".", 1)
                if len(parts) == 2 and parts[0] in ("settings", "onboarding", "groups", "transactions", "billing"):
                    screen_info[rep_sid] = {"name": parts[1].replace(".", " ").title(), "group": parts[0].title(), "source": ""}
                else:
                    screen_info[rep_sid] = {"name": rep_sid.replace(".", " ").title(), "group": "", "source": ""}
            for ref in rep.get("refs") or []:
                ref_screens.setdefault(ref, [])
                if rep_sid not in ref_screens[ref]:
                    ref_screens[ref].insert(0, rep_sid)
        remap_entries_to_layout_screens(catalog, ref_screens, screen_info, screen_map)
        # Update sharedScreens info on catalog entries if discovered
        shared_map = preview_summary.get("sharedKeyScreens") or {}
        for x in catalog:
            k = x.get("key") or x.get("id")
            if k in shared_map and len(shared_map[k]) > 1:
                x["sharedScreens"] = shared_map[k]
    except Exception as exc:
        # Preview failure must never break text scanning!
        preview_summary = {"error": str(exc), "screens": 0, "cachedLayouts": 0}

    save(review / "cache.json", new)
    save(review / "catalog.json", catalog)
    save(
        review / "scan-report.json",
        {
            "skipped_files": missed,
            "duplicate_ids": sorted(duplicates),
            "preview": preview_summary,
        },
    )

    summary: Dict[str, Any] = {
        "files": len(new),
        "cached": reused,
        "strings": len(catalog),
        "manual": sum(x["mode"] == "manual" for x in catalog),
        "unresolved": sum(x["unresolved"] for x in new.values()),
        "skipped_files": len(missed),
        "duplicate_ids": len(duplicates),
        "frameworks": preview_summary.get("frameworks", []),
        "screens": preview_summary.get("screens", 0),
        "layouts_generated": preview_summary.get("layoutsGenerated", 0),
        "layouts_cached": preview_summary.get("layoutsCached", 0),
    }
    if verbose:
        summary["preview_report"] = str(review / "preview-report.json")
    print(json.dumps(summary))
    return summary


def apply(root: Path, review: Path, write: bool) -> Dict[str, Any]:
    """Dry-run or apply queued safe localization approvals."""
    catalog = {x["id"]: x for x in load(review / "catalog.json", [])}
    cache = load(review / "cache.json", {})
    changes = load(review / "changes.json", [])
    groups: Dict[str, List[Tuple[Dict[str, Any], str]]] = {}
    issues: List[Dict[str, Any]] = []
    applied: List[str] = []

    for e in changes:
        x = catalog.get(e.get("id"))
        val = e.get("text")
        if not x or e.get("original") != x["text"] or not isinstance(val, str):
            issues.append({"id": e.get("id"), "reason": "invalid approval"})
            continue
        if (
            x.get("mode") not in ("literal", "xcstrings", "json_dict", "arb")
            or sorted(PLACE.findall(x["text"])) != sorted(PLACE.findall(val))
            or re.search(r"[<>\\]|[\x00-\x1f]", x["text"] + val)
        ):
            issues.append({"id": x["id"], "reason": "manual review required"})
            continue
        groups.setdefault(x["file"], []).append((x, val))

    for rel, es in groups.items():
        try:
            p = safe(root, rel)
            s = read(p)
            if digest(s) != cache.get(rel, {}).get("hash"):
                raise ValueError("source changed since scan")
            mode = es[0][0]["mode"]
            if mode == "xcstrings":
                obj = json.loads(s)
                for x, val in es:
                    unit = obj["strings"][x["key"]]["localizations"][x["locale"]]["stringUnit"]
                    if unit["value"] != x["text"]:
                        raise ValueError("value mismatch")
                    old = json.dumps(x["text"], ensure_ascii=False)
                    matches = list(re.finditer(r'("value"\s*:\s*)' + re.escape(old) + r"(?=\s*[,}])", s))
                    if len(matches) != 1:
                        raise ValueError("ambiguous JSON value token")
                    m = matches[0]
                    a = m.start() + len(m.group(1))
                    s = s[:a] + json.dumps(val, ensure_ascii=False) + s[m.end() :]
                    unit["value"] = val
                if json.loads(s) != obj:
                    raise ValueError("JSON validation failed")
            elif mode == "literal":
                for x, val in sorted(es, key=lambda t: t[0]["start"], reverse=True):
                    a, b = x["start"], x["end"]
                    if s[a:b] != x["raw"]:
                        raise ValueError("literal mismatch")
                    s = s[:a] + json.dumps(val, ensure_ascii=False) + s[b:]
            elif mode in ("json_dict", "arb"):
                obj = json.loads(s)
                for x, val in es:
                    kp = x.get("keyPath")
                    if mode == "json_dict" and isinstance(kp, list) and kp:
                        curr = obj
                        for part in kp[:-1]:
                            curr = curr[part]
                        if curr[kp[-1]] != x["text"]:
                            raise ValueError("value mismatch")
                        curr[kp[-1]] = val
                    else:
                        if obj.get(x["key"]) != x["text"]:
                            raise ValueError("value mismatch")
                        obj[x["key"]] = val
                s = json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
            if write:
                if digest(read(p)) != cache[rel]["hash"]:
                    raise ValueError("source changed during apply")
                fd, tmp = tempfile.mkstemp(dir=p.parent)
                os.close(fd)
                try:
                    Path(tmp).write_bytes(s.encode("utf-8"))
                    os.chmod(tmp, p.stat().st_mode & 0o777)
                    os.replace(tmp, p)
                finally:
                    if os.path.exists(tmp):
                        os.unlink(tmp)
            applied.extend(x["id"] for x, _ in es)
        except (OSError, ValueError, KeyError) as e:
            issues.extend({"id": x["id"], "reason": str(e)} for x, _ in es)

    save(review / "apply-report.json", {"written": write, "safe_ids": applied, "issues": issues})
    if write:
        save(review / "changes.json", [e for e in changes if e.get("id") not in applied])
        save(review / "applied.json", load(review / "applied.json", []) + [e for e in changes if e.get("id") in applied])

    result = {"written": write, "safe": len(applied), "needs_review": len(issues), "report": "apply-report.json"}
    print(json.dumps(result))
    return result


def preview_cmd(root: Path, review: Path, screen_id: Optional[str], generate_all: bool, verbose: bool) -> Dict[str, Any]:
    """Generate or inspect cached visual layouts on demand or for all screens."""
    from preview.extractor import PreviewExtractor

    catalog = load(review / "catalog.json", [])
    extractor = PreviewExtractor(root, review)
    if screen_id:
        layout = extractor.get_screen_layout(screen_id, catalog)
        out = {
            "screen": screen_id,
            "found": layout is not None,
            "framework": layout.get("framework") if layout else None,
            "confidence": layout.get("confidence") if layout else None,
            "variants": len(layout.get("variants") or []) if layout else 0,
        }
        if verbose and layout:
            out["layout"] = layout
    else:
        out = extractor.index_project(catalog, pregenerate=True)
    print(json.dumps(out))
    return out


def status_cmd(review: Path) -> Dict[str, Any]:
    """Return compact review session status without dumping full catalogs."""
    catalog = load(review / "catalog.json", [])
    changes = load(review / "changes.json", [])
    history = load(review / "history.json", [])
    report = load(review / "preview-report.json", {})
    out = {
        "strings": len(catalog),
        "screens": len({x.get("screenId") or x.get("screen") for x in catalog}),
        "pending_changes": len(changes),
        "undoable_edits": len({h["id"] for h in history if not h.get("undone")}),
        "frameworks": report.get("frameworks", []),
        "cached_layouts": report.get("layoutsCached", 0),
        "unresolved_screens": len(report.get("unresolvedScreens", [])),
    }
    print(json.dumps(out))
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="UI Interceptor v3.2 CLI")
    p.add_argument("command", choices=["scan", "apply", "preview", "status"])
    p.add_argument("--root", required=False)
    p.add_argument("--review", required=True)
    p.add_argument("--write", action="store_true")
    p.add_argument("--pregenerate", action="store_true", help="Pre-generate all supported screen layouts during scan")
    p.add_argument("--screen", help="Generate layout for a single screen ID")
    p.add_argument("--all", action="store_true", help="Pre-generate all screen layouts")
    p.add_argument("--verbose", action="store_true")
    a = p.parse_args()
    review = Path(a.review).resolve()

    if a.command == "status":
        status_cmd(review)
        return
    if not a.root:
        raise SystemExit("--root is required for this command")
    root = Path(a.root).resolve()

    if a.command == "scan":
        scan(root, review, pregenerate=a.pregenerate, verbose=a.verbose)
    elif a.command == "apply":
        apply(root, review, a.write)
    elif a.command == "preview":
        preview_cmd(root, review, a.screen, a.all, a.verbose)


if __name__ == "__main__":
    main()
