"""Sanitized 1:1 HTML/CSS screen replica loader, validator, and ref extractor.

Allows each application screen to have a faithful static HTML+CSS replica
cached under REVIEW/previews/<screenId>.html with `data-text-ref="<id-or-key>"`
attributes bound to catalog.json entries.

Security invariants:
- Never permits <script>, <iframe>, <object>, <embed>, <base>, <link>, or <meta>.
- Strips all on* event handlers and javascript:/vbscript:/remote http(s) URLs.
- Sanitizes <style> rules against @import, expression(), behavior:, and remote url().
- Rendered inside <iframe sandbox="allow-same-origin"> (no allow-scripts).
"""
from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .schema import sanitize_asset_path

MAX_REPLICA_BYTES = 512_000

BLOCKED_TAGS = frozenset({
    "script",
    "iframe",
    "frame",
    "frameset",
    "object",
    "embed",
    "applet",
    "base",
    "link",
    "meta",
    "noscript",
    "foreignobject",
})

VOID_TAGS = frozenset({
    "area", "base", "br", "col", "hr", "img", "input", "source", "track", "wbr",
})

SAFE_SVG_TAGS = frozenset({
    "svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon",
    "defs", "lineargradient", "radialgradient", "stop", "clippath", "text", "tspan",
})

SAFE_HTML_TAGS = frozenset({
    "div", "span", "p", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "footer", "nav", "main", "section", "article", "aside",
    "ul", "ol", "li", "dl", "dt", "dd",
    "button", "a", "label", "input", "textarea", "select", "option", "form", "fieldset", "legend",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td",
    "img", "figure", "figcaption", "hr", "br", "strong", "em", "small", "b", "i", "code",
    "progress", "meter", "dialog", "details", "summary", "style",
}) | SAFE_SVG_TAGS

UNSAFE_CSS_DECL_RE = re.compile(
    r"(?:@import|expression\s*\(|javascript:|vbscript:|behavior\s*:|-moz-binding|url\s*\(\s*['\"]?\s*(?:https?:|//|data:|javascript:))",
    re.IGNORECASE,
)

SAFE_ATTR_PREFIXES = ("data-", "aria-")
SAFE_ATTRS = frozenset({
    "id", "class", "style", "role", "title", "alt", "src", "type", "value", "placeholder",
    "checked", "disabled", "readonly", "tabindex", "min", "max", "step", "rows", "cols",
    "colspan", "rowspan", "width", "height", "viewbox", "fill", "stroke", "stroke-width",
    "stroke-linecap", "stroke-linejoin", "stroke-dasharray", "stroke-dashoffset", "opacity",
    "fill-opacity", "stroke-opacity", "d", "cx", "cy", "r", "rx", "ry", "x", "y", "x1", "y1",
    "x2", "y2", "points", "transform", "offset", "stop-color", "stop-opacity", "xmlns",
    "preserveaspectratio", "text-anchor", "font-size", "font-weight",
})


def sanitize_css_block(css: str) -> str:
    """Remove remote URLs, @import, and legacy script-executing CSS constructs."""
    # Remove CSS comments first
    cleaned = re.sub(r"/\*[\s\S]*?\*/", "", css)
    # Remove any @import rule
    cleaned = re.sub(r"@import[^;]*;?", "", cleaned, flags=re.IGNORECASE)
    # Neutralize dangerous url(...) or expression(...)
    cleaned = re.sub(
        r"url\s*\([^)]*\)",
        lambda m: m.group(0) if re.match(r"url\s*\(\s*['\"]?/asset\?path=", m.group(0), re.I) else "none",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"expression\s*\([^)]*\)", "none", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:javascript|vbscript)\s*:", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?:behavior|-moz-binding)\s*:[^;}]*;?", "", cleaned, flags=re.IGNORECASE)
    return cleaned


def _sanitize_inline_style(val: str) -> Optional[str]:
    if UNSAFE_CSS_DECL_RE.search(val):
        return sanitize_css_block(val)
    return val


class _ReplicaSanitizer(HTMLParser):
    """Parse and re-serialize a replica HTML fragment safely while collecting refs & variants."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.parts: List[str] = []
        self.skip_depth = 0
        self.in_style = False
        self.style_buf: List[str] = []
        self.text_refs: Set[str] = set()
        self.variants: List[Dict[str, str]] = []
        self._seen_variants: Set[str] = set()
        self.sheets: List[Dict[str, str]] = []
        self._seen_sheets: Set[str] = set()

    def _clean_attrs(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> List[Tuple[str, str]]:
        cleaned: List[Tuple[str, str]] = []
        for raw_k, raw_v in attrs:
            k = raw_k.lower()
            v = raw_v or ""
            if k.startswith("on"):
                continue
            if not (k in SAFE_ATTRS or k.startswith(SAFE_ATTR_PREFIXES)):
                continue
            if k == "style":
                sv = _sanitize_inline_style(v)
                if sv:
                    cleaned.append((k, sv))
                continue
            if k == "src":
                # Only allow verified /asset?path=... or safe relative project image paths
                if v.startswith("/asset?path="):
                    cleaned.append((k, v))
                else:
                    safe_p = sanitize_asset_path(v)
                    if safe_p:
                        cleaned.append((k, f"/asset?path={safe_p}"))
                continue
            if k == "href":
                # Never allow external navigation links inside preview
                continue
            if k == "data-text-ref" and v.strip():
                self.text_refs.add(v.strip())
            if k == "data-variant" and v.strip():
                vid = v.strip()
                if vid not in self._seen_variants:
                    self._seen_variants.add(vid)
                    self.variants.append({"id": vid, "name": vid.replace("-", " ").replace("_", " ").title()})
            if k == "data-sheet" and v.strip():
                sid = v.strip()
                if sid not in self._seen_sheets:
                    self._seen_sheets.add(sid)
                    self.sheets.append({"id": sid, "name": sid.replace("-", " ").replace("_", " ").title()})
            cleaned.append((k, v))
        return cleaned

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in BLOCKED_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        if t == "style":
            self.in_style = True
            self.style_buf = []
            return
        if t not in SAFE_HTML_TAGS:
            return
        # Update variant / sheet display label if provided
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if "data-variant" in attr_map and "data-variant-label" in attr_map:
            vid = attr_map["data-variant"].strip()
            vlabel = attr_map["data-variant-label"].strip()
            if vid and vlabel:
                if vid not in self._seen_variants:
                    self._seen_variants.add(vid)
                    self.variants.append({"id": vid, "name": vlabel})
                else:
                    for item in self.variants:
                        if item["id"] == vid:
                            item["name"] = vlabel
        if "data-sheet" in attr_map and "data-sheet-label" in attr_map:
            sid = attr_map["data-sheet"].strip()
            slabel = attr_map["data-sheet-label"].strip()
            if sid and slabel:
                if sid not in self._seen_sheets:
                    self._seen_sheets.add(sid)
                    self.sheets.append({"id": sid, "name": slabel})
                else:
                    for item in self.sheets:
                        if item["id"] == sid:
                            item["name"] = slabel
        clean = self._clean_attrs(t, attrs)
        attr_str = "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in clean)
        self.parts.append(f"<{t}{attr_str}>")

    def handle_startendtag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in BLOCKED_TAGS or self.skip_depth > 0 or t not in SAFE_HTML_TAGS:
            return
        clean = self._clean_attrs(t, attrs)
        attr_str = "".join(f' {k}="{html.escape(v, quote=True)}"' for k, v in clean)
        self.parts.append(f"<{t}{attr_str}/>")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in BLOCKED_TAGS:
            if self.skip_depth > 0:
                self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return
        if t == "style":
            self.in_style = False
            safe_css = sanitize_css_block("".join(self.style_buf))
            if safe_css.strip():
                self.parts.append(f"<style>{safe_css}</style>")
            self.style_buf = []
            return
        if t not in SAFE_HTML_TAGS or t in VOID_TAGS:
            return
        self.parts.append(f"</{t}>")

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        if self.in_style:
            self.style_buf.append(data)
        else:
            self.parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if self.skip_depth > 0 or self.in_style:
            return
        self.parts.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self.skip_depth > 0 or self.in_style:
            return
        self.parts.append(f"&#{name};")


def sanitize_replica_html(raw_html: str) -> Dict[str, Any]:
    """Sanitize raw replica HTML+CSS and return {html, refs, variants}."""
    if len(raw_html.encode("utf-8")) > MAX_REPLICA_BYTES:
        raise ValueError("Replica HTML exceeds maximum size limit")
    parser = _ReplicaSanitizer()
    parser.feed(raw_html)
    parser.close()
    return {
        "html": "".join(parser.parts),
        "refs": sorted(parser.text_refs),
        "variants": parser.variants,
        "sheets": parser.sheets,
    }


def replica_path(review_dir: Path, screen_id: str) -> Optional[Path]:
    """Return safe path REVIEW/previews/<screenId>.html if screen_id is valid."""
    if not screen_id or not re.match(r"^[a-zA-Z0-9._-]+$", screen_id) or ".." in screen_id:
        return None
    previews_dir = (review_dir / "previews").resolve()
    p = (previews_dir / f"{screen_id}.html").resolve()
    if not p.is_relative_to(previews_dir):
        return None
    return p


def load_replica(review_dir: Path, screen_id: str) -> Optional[Dict[str, Any]]:
    """Load and sanitize a cached 1:1 HTML/CSS replica for screen_id if present."""
    p = replica_path(review_dir, screen_id)
    if p is None or not p.is_file() or p.is_symlink():
        return None
    raw = p.read_text(encoding="utf-8")
    css_path = p.with_suffix(".css")
    if css_path.is_file() and not css_path.is_symlink():
        raw_css = css_path.read_text(encoding="utf-8")
        raw = f"<style>{raw_css}</style>\n{raw}"
    data = sanitize_replica_html(raw)
    data["screenId"] = screen_id
    return data


def save_replica(review_dir: Path, screen_id: str, raw_html: str) -> Dict[str, Any]:
    """Validate, sanitize and save a 1:1 HTML/CSS replica into REVIEW/previews/."""
    p = replica_path(review_dir, screen_id)
    if p is None:
        raise ValueError("Invalid screen ID for replica")
    cleaned = sanitize_replica_html(raw_html)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(cleaned["html"], encoding="utf-8")
    cleaned["screenId"] = screen_id
    return cleaned


def list_replicas(review_dir: Path) -> List[str]:
    """Return sorted list of screen IDs that have cached 1:1 HTML/CSS replicas."""
    d = review_dir / "previews"
    if not d.is_dir():
        return []
    return sorted(p.stem for p in d.glob("*.html") if p.is_file() and not p.is_symlink())
