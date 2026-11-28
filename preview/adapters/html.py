"""Safe native HTML/CSS adapter using Python stdlib html.parser.

Never injects raw extracted HTML into the editor DOM; converts semantic HTML
elements into intermediate layout nodes and parses static CSS rules safely.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from screens import FEATURE_FOLDERS, label, slugify
from ..schema import make_node, sanitize_css_value
from .base import BaseAdapter, TextCatalogLookup

CSS_RULE_RE = re.compile(r"\.([a-zA-Z0-9_-]+)\s*\{([^{}]+)\}")

CSS_PROP_MAP = {
    "color": "color",
    "background-color": "backgroundColor",
    "background": "backgroundColor",
    "font-size": "fontSize",
    "font-weight": "fontWeight",
    "text-align": "textAlign",
    "padding": "padding",
    "margin": "margin",
    "gap": "spacing",
    "border-radius": "borderRadius",
    "border-color": "borderColor",
    "opacity": "opacity",
}


def parse_static_css_classes(css_text: str) -> Dict[str, Dict[str, Any]]:
    """Extract safe static visual properties from CSS class rules."""
    rules: Dict[str, Dict[str, Any]] = {}
    for cls_name, body in CSS_RULE_RE.findall(css_text):
        props: Dict[str, Any] = {}
        for decl in body.split(";"):
            if ":" not in decl:
                continue
            k, v = decl.split(":", 1)
            k = k.strip().lower()
            v = v.strip()
            if k in CSS_PROP_MAP:
                target = CSS_PROP_MAP[k]
                cleaned = sanitize_css_value(target, v)
                if cleaned is not None:
                    props[target] = cleaned
            elif k == "display" and v == "grid":
                props["direction"] = "grid"
            elif k == "flex-direction" and v == "row":
                props["direction"] = "row"
        if props:
            rules[cls_name] = props
    return rules


class _SafeHtmlTreeBuilder(HTMLParser):
    """Convert HTML into a clean intermediate node tree, stripping scripts & unsafe markup."""

    SKIP_TAGS = frozenset({"script", "style", "head", "meta", "link", "noscript", "iframe", "object", "embed"})
    VOID_TAGS = frozenset({"img", "input", "hr", "br", "meta", "link", "source"})

    def __init__(self, file_rel: str, lookup: TextCatalogLookup, css_classes: Dict[str, Dict[str, Any]], asset_index: Dict[str, str]):
        super().__init__(convert_charrefs=True)
        self.file_rel = file_rel
        self.lookup = lookup
        self.css_classes = css_classes
        self.asset_index = asset_index
        self.skip_depth = 0
        self.counter = 0
        self.stack: List[Dict[str, Any]] = [{"tag": "root", "attrs": {}, "children": [], "text": [], "line": 1}]

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return
        attr_dict = {k.lower(): (v or "") for k, v in attrs}
        el = {"tag": t, "attrs": attr_dict, "children": [], "text": [], "line": self.getpos()[0]}
        self.stack[-1]["children"].append(el)
        if t not in self.VOID_TAGS:
            self.stack.append(el)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if self.skip_depth > 0:
            return
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx]["tag"] == t:
                del self.stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        txt = re.sub(r"\s+", " ", data).strip()
        if txt:
            self.stack[-1]["text"].append(txt)

    def build_ir(self) -> Dict[str, Any]:
        root = self.stack[0]
        children = [n for n in (self._convert(c) for c in root["children"]) if n is not None]
        if len(children) == 1 and children[0]["type"] in ("vstack", "section", "navigation"):
            return children[0]
        return make_node("html-root", "vstack", properties={"spacing": 14, "padding": 16}, children=children, source={"file": self.file_rel, "line": 1})

    def _next_id(self, prefix: str) -> str:
        self.counter += 1
        return f"html-{prefix}-{self.counter}"

    def _style_for_attrs(self, attrs: Dict[str, str]) -> Dict[str, Any]:
        props: Dict[str, Any] = {}
        for cls in attrs.get("class", "").split():
            if cls in self.css_classes:
                props.update(self.css_classes[cls])
        return props

    def _convert(self, el: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        tag = el["tag"]
        attrs = el["attrs"]
        props = self._style_for_attrs(attrs)
        src = {"file": self.file_rel, "line": el["line"]}
        i18n_key = attrs.get("data-i18n") or attrs.get("data-l10n")
        raw_text = " ".join(el["text"]).strip()

        def resolve_ref() -> Tuple[Optional[str], Optional[str]]:
            ref = self.lookup.resolve(key=i18n_key, text=raw_text or None, file_rel=self.file_rel)
            if not ref and i18n_key:
                ref = i18n_key
            return ref, (raw_text or i18n_key or None)

        if tag in ("html", "body", "main", "div", "footer", "aside"):
            ch = [n for n in (self._convert(c) for c in el["children"]) if n is not None]
            if not ch and raw_text:
                ref, txt = resolve_ref()
                return make_node(self._next_id("text"), "text", text_ref=ref, properties=props, source=src, synthetic_text=None if ref else txt)
            if not ch:
                return None
            ctype = "grid" if props.get("direction") == "grid" else ("hstack" if props.get("direction") == "row" else "vstack")
            return make_node(self._next_id(tag), ctype, properties=props, children=ch, source=src)

        if tag in ("header", "nav"):
            ch = [n for n in (self._convert(c) for c in el["children"]) if n is not None]
            return make_node(self._next_id("nav"), "navigation", properties=props, children=ch, source=src)

        if tag in ("section", "article"):
            ch = [n for n in (self._convert(c) for c in el["children"]) if n is not None]
            return make_node(self._next_id("section"), "section", properties=props, children=ch, source=src)

        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            ref, txt = resolve_ref()
            props["level"] = int(tag[1])
            return make_node(self._next_id("heading"), "heading", text_ref=ref, properties=props, source=src, synthetic_text=None if ref else txt)

        if tag in ("p", "span", "label", "li", "figcaption"):
            ref, txt = resolve_ref()
            if not ref and not txt:
                ch = [n for n in (self._convert(c) for c in el["children"]) if n is not None]
                return make_node(self._next_id("box"), "hstack", properties=props, children=ch, source=src) if ch else None
            return make_node(self._next_id("text"), "text", text_ref=ref, properties=props, source=src, synthetic_text=None if ref else txt)

        if tag in ("button", "a"):
            ref, txt = resolve_ref()
            props.setdefault("style", "link" if tag == "a" else "primary")
            return make_node(self._next_id("btn"), "button", text_ref=ref, properties=props, source=src, synthetic_text=None if ref else (txt or "Button"))

        if tag == "form":
            ch = [n for n in (self._convert(c) for c in el["children"]) if n is not None]
            return make_node(self._next_id("form"), "form", properties=props, children=ch, source=src)

        if tag == "input":
            itype = attrs.get("type", "text").lower()
            if itype in ("checkbox", "radio"):
                ref = self.lookup.resolve(key=i18n_key, text=attrs.get("aria-label"), file_rel=self.file_rel)
                return make_node(self._next_id("toggle"), "toggle", text_ref=ref, properties=props, source=src, synthetic_text=None if ref else (attrs.get("aria-label") or "Option"))
            if itype == "submit":
                val = attrs.get("value") or "Submit"
                ref = self.lookup.resolve(key=i18n_key, text=val, file_rel=self.file_rel)
                return make_node(self._next_id("btn"), "button", text_ref=ref, properties={"style": "primary", **props}, source=src, synthetic_text=None if ref else val)
            ph = attrs.get("placeholder") or "Input"
            ref = self.lookup.resolve(key=i18n_key, text=ph, file_rel=self.file_rel)
            return make_node(self._next_id("input"), "input", text_ref=ref, properties=props, source=src, synthetic_text=None if ref else ph)

        if tag == "textarea":
            ph = attrs.get("placeholder") or "Message"
            ref = self.lookup.resolve(key=i18n_key, text=ph, file_rel=self.file_rel)
            return make_node(self._next_id("textarea"), "textarea", text_ref=ref, properties=props, source=src, synthetic_text=None if ref else ph)

        if tag == "select":
            return make_node(self._next_id("picker"), "picker", properties=props, source=src, synthetic_text=attrs.get("aria-label") or "Select")

        if tag in ("ul", "ol"):
            ch = [n for n in (self._convert(c) for c in el["children"]) if n is not None]
            return make_node(self._next_id("list"), "list", properties=props, children=ch, source=src)

        if tag == "table":
            headers: List[str] = []
            rows: List[List[str]] = []
            for sub in self._walk(el):
                if sub["tag"] == "th":
                    headers.append(" ".join(sub["text"]).strip())
                elif sub["tag"] == "tr":
                    cells = [" ".join(c["text"]).strip() for c in sub["children"] if c["tag"] == "td"]
                    if cells:
                        rows.append(cells)
            return make_node(self._next_id("table"), "table", properties={"headers": headers, "rows": rows, **props}, source=src)

        if tag == "dialog":
            ch = [n for n in (self._convert(c) for c in el["children"]) if n is not None]
            return make_node(self._next_id("dialog"), "dialog", properties=props, children=ch, source=src)

        if tag == "img":
            asset = BaseAdapter.resolve_asset(attrs.get("src", ""), self.asset_index)
            if asset:
                props["assetPath"] = asset
            props["alt"] = attrs.get("alt") or "Image"
            return make_node(self._next_id("img"), "image", properties=props, source=src)

        if tag == "hr":
            return make_node(self._next_id("divider"), "divider", source=src)
        if tag == "progress":
            return make_node(self._next_id("progress"), "progress", properties=props, source=src)

        return None

    def _walk(self, el: Dict[str, Any]) -> List[Dict[str, Any]]:
        out = [el]
        for c in el["children"]:
            out.extend(self._walk(c))
        return out


class HtmlAdapter(BaseAdapter):
    """Static native web (HTML/CSS) adapter."""

    framework = "html"
    extensions = (".html", ".htm")

    def detect(self, root: Path, all_files: List[Path]) -> bool:
        return any(p.suffix.lower() in self.extensions for p in all_files)

    def discover_sources(self, root: Path, all_files: List[Path]) -> List[Path]:
        return [p for p in all_files if p.suffix.lower() in self.extensions]

    def extract_file(
        self,
        root: Path,
        file_path: Path,
        content: str,
        lookup: TextCatalogLookup,
        tokens: Dict[str, Any],
        asset_index: Dict[str, str],
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        file_rel = file_path.relative_to(root).as_posix()

        # Collect static CSS classes from sibling .css files or inline <style> blocks
        css_chunks = re.findall(r"<style[^>]*>([\s\S]*?)</style>", content, flags=re.IGNORECASE)
        for css_file in file_path.parent.glob("*.css"):
            try:
                css_chunks.append(css_file.read_text(encoding="utf-8", errors="ignore"))
            except OSError:
                continue
        css_classes = parse_static_css_classes("\n".join(css_chunks))

        builder = _SafeHtmlTreeBuilder(file_rel, lookup, css_classes, asset_index)
        builder.feed(content)
        root_node = builder.build_ir()

        parent_group = ""
        for part in file_path.relative_to(root).parts[:-1]:
            if part.lower() in FEATURE_FOLDERS:
                parent_group = label(part)
                break

        disp = label(file_path.stem)
        scr_group = "" if (not parent_group or parent_group.lower() == disp.lower()) else parent_group
        scr_id = slugify(f"{scr_group}.{disp}" if scr_group else disp)
        sc = self.build_valid_screen({
            "id": scr_id,
            "name": disp,
            "group": scr_group,
            "framework": self.framework,
            "source": file_rel,
            "confidence": "high",
            "layout": root_node,
            "variants": [{"id": "default", "name": "Default", "source": "extracted", "layout": root_node}],
        })
        return ([sc] if sc else []), {}
