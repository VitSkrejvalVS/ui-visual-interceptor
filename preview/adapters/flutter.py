"""Conservative static Flutter (Dart) widget tree adapter.

Never executes Dart code or requires Flutter SDK.
Parses StatelessWidget / StatefulWidget build() methods, layout & control widgets,
TextStyle/EdgeInsets/BoxDecoration/Colors, ThemeData, ARB localization references
(AppLocalizations.of(context)!.key / l10n.key), and reusable widgets.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from screens import FEATURE_FOLDERS, label, slugify
from ..design_tokens import _argb_hex_to_css
from ..schema import make_node
from .base import (
    BaseAdapter,
    TextCatalogLookup,
    find_balanced,
    line_number,
    split_top_level,
    unquote_literal,
)

WIDGET_CLASS_RE = re.compile(
    r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)\s+extends\s+(?:StatelessWidget|StatefulWidget|State<([A-Za-z_][A-Za-z0-9_]*)>)\s*\{"
)
BUILD_METHOD_RE = re.compile(r"\bWidget\s+build\s*\(\s*BuildContext\s+[A-Za-z_][A-Za-z0-9_]*\s*\)\s*\{")
L10N_REF_RE = re.compile(
    r"(?:AppLocalizations\.of\([^)]+\)!?|l10n|S\.of\([^)]+\)|S\.current)\.([A-Za-z_][A-Za-z0-9_]*)"
)

FLUTTER_COLORS: Dict[str, str] = {
    "white": "#FFFFFF",
    "black": "#111418",
    "grey": "#6B7280",
    "red": "#DC2626",
    "blue": "#2563EB",
    "green": "#16A34A",
    "orange": "#EA580C",
    "amber": "#F59E0B",
    "purple": "#7C3AED",
    "teal": "#0D9488",
    "indigo": "#4F46E5",
    "transparent": "transparent",
}


def _extract_named_arg(args: List[str], name: str) -> Optional[str]:
    prefix = f"{name}:"
    for a in args:
        stripped = a.strip()
        if stripped.startswith(prefix):
            return stripped[len(prefix) :].strip()
    return None


def _parse_flutter_color(expr: Optional[str]) -> Optional[str]:
    if not expr:
        return None
    m_hex = re.search(r"Color\s*\(\s*0x([0-9a-fA-F]{8})\s*\)", expr)
    if m_hex:
        return _argb_hex_to_css(m_hex.group(1))
    m_col = re.search(r"Colors\.([a-zA-Z]+)", expr)
    if m_col and m_col.group(1) in FLUTTER_COLORS:
        return FLUTTER_COLORS[m_col.group(1)]
    return None


def _parse_edge_insets(expr: Optional[str], props: Dict[str, Any]) -> None:
    if not expr:
        return
    m_all = re.search(r"EdgeInsets\.all\s*\(\s*(\d+(?:\.\d+)?)", expr)
    if m_all:
        props["padding"] = float(m_all.group(1))
        return
    m_sym = re.search(r"EdgeInsets\.symmetric\s*\(([^)]*)\)", expr)
    if m_sym:
        inner = m_sym.group(1)
        mh = re.search(r"horizontal\s*:\s*(\d+(?:\.\d+)?)", inner)
        mv = re.search(r"vertical\s*:\s*(\d+(?:\.\d+)?)", inner)
        if mh:
            props["paddingLeft"] = props["paddingRight"] = float(mh.group(1))
        if mv:
            props["paddingTop"] = props["paddingBottom"] = float(mv.group(1))


def _parse_text_style(expr: Optional[str], props: Dict[str, Any]) -> None:
    if not expr:
        return
    ms = re.search(r"fontSize\s*:\s*(\d+(?:\.\d+)?)", expr)
    if ms:
        props["fontSize"] = float(ms.group(1))
    mw = re.search(r"FontWeight\.(w\d{3}|bold|normal)", expr)
    if mw:
        w = mw.group(1)
        props["fontWeight"] = 700 if w == "bold" else (400 if w == "normal" else int(w[1:]))
    mc = re.search(r"color\s*:\s*([^,)]+)", expr)
    if mc:
        col = _parse_flutter_color(mc.group(1))
        if col:
            props["color"] = col


class _FlutterParser:
    def __init__(self, file_rel: str, lookup: TextCatalogLookup, asset_index: Dict[str, str]):
        self.file_rel = file_rel
        self.lookup = lookup
        self.asset_index = asset_index
        self.counter = 0
        self.unsupported: List[Dict[str, Any]] = []
        self.dependencies: Set[str] = set()
        self.variants: List[Dict[str, Any]] = []

    def next_id(self, prefix: str) -> str:
        self.counter += 1
        return f"flt-{prefix}-{self.counter}"

    def _resolve_text_expr(self, expr: str) -> Tuple[Optional[str], Optional[str]]:
        s = expr.strip()
        lm = L10N_REF_RE.search(s)
        if lm:
            key = lm.group(1)
            return self.lookup.resolve(key=key, file_rel=self.file_rel) or key, key
        lit = unquote_literal(s)
        if lit is not None:
            return self.lookup.resolve(text=lit, file_rel=self.file_rel), lit
        m = re.search(r"['\"]([^'\"\\\n]{1,180})['\"]", s)
        if m:
            raw = m.group(1)
            return self.lookup.resolve(text=raw, file_rel=self.file_rel), raw
        return None, None

    def parse_widget(self, expr: str, line: int = 1, depth: int = 0) -> Optional[Dict[str, Any]]:
        if depth > 20:
            return None
        s = expr.strip()
        if s.startswith("const "):
            s = s[6:].strip()
        if s.startswith("return "):
            s = s[7:].strip()
        s = s.rstrip(";").strip()
        if not s:
            return None

        # Match WidgetName( ... ) or WidgetName.named( ... )
        m = re.match(r"([A-Z][A-Za-z0-9_]*)(?:\.([A-Za-z0-9_]+))?\s*\(", s)
        if not m:
            return None
        wname = m.group(1)
        wctor = m.group(2) or ""
        open_p = m.end() - 1
        end_p = find_balanced(s, open_p, "(", ")")
        if end_p == -1:
            return None
        args_raw = s[open_p + 1 : end_p]
        args = split_top_level(args_raw, ",")
        pos_args = [a for a in args if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*\s*:", a)]
        src = {"file": self.file_rel, "line": line}
        props: Dict[str, Any] = {}

        if wname == "Scaffold":
            children: List[Dict[str, Any]] = []
            appbar = _extract_named_arg(args, "appBar")
            if appbar:
                ab = self.parse_widget(appbar, line, depth + 1)
                if ab:
                    children.append(ab)
            body = _extract_named_arg(args, "body")
            if body:
                bd = self.parse_widget(body, line, depth + 1)
                if bd:
                    children.append(bd)
            bnb = _extract_named_arg(args, "bottomNavigationBar")
            if bnb:
                bn = self.parse_widget(bnb, line, depth + 1)
                if bn:
                    children.append(bn)
            bg = _parse_flutter_color(_extract_named_arg(args, "backgroundColor"))
            if bg:
                props["backgroundColor"] = bg
            return make_node(self.next_id("scaffold"), "vstack", properties={"spacing": 0, **props}, children=children, source=src)

        if wname == "AppBar":
            title_arg = _extract_named_arg(args, "title")
            t_node = self.parse_widget(title_arg, line, depth + 1) if title_arg else None
            tref = t_node.get("textRef") if t_node else None
            syn = t_node.get("syntheticText") if t_node else "App"
            return make_node(self.next_id("appbar"), "navigation", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else syn)

        if wname in ("Column", "Row", "Stack", "ListView", "GridView"):
            ch_arg = _extract_named_arg(args, "children")
            children = self._parse_widget_list(ch_arg, line, depth + 1) if ch_arg else []
            ir_map = {"Column": "vstack", "Row": "hstack", "Stack": "zstack", "ListView": "list", "GridView": "grid"}
            if wname == "GridView":
                cc = _extract_named_arg(args, "crossAxisCount")
                if cc and cc.isdigit():
                    props["columns"] = int(cc)
            return make_node(self.next_id(wname.lower()), ir_map[wname], properties=props, children=children, source=src)

        if wname in ("Container", "Padding", "Center", "Expanded", "Flexible", "SafeArea", "SingleChildScrollView", "Card"):
            _parse_edge_insets(_extract_named_arg(args, "padding"), props)
            col = _parse_flutter_color(_extract_named_arg(args, "color"))
            if col:
                props["backgroundColor"] = col
            dec = _extract_named_arg(args, "decoration")
            if dec:
                dcol = _parse_flutter_color(dec)
                if dcol:
                    props["backgroundColor"] = dcol
                rm = re.search(r"BorderRadius\.circular\s*\(\s*(\d+(?:\.\d+)?)", dec)
                if rm:
                    props["borderRadius"] = float(rm.group(1))
            if wname == "Center":
                props["alignment"] = "center"
            child_expr = _extract_named_arg(args, "child")
            child = self.parse_widget(child_expr, line, depth + 1) if child_expr else None
            if wname == "Card":
                return make_node(self.next_id("card"), "card", properties=props, children=[child] if child else [], source=src)
            if wname == "SingleChildScrollView":
                return make_node(self.next_id("scroll"), "scroll", properties=props, children=[child] if child else [], source=src)
            if child and not props:
                return child
            return make_node(self.next_id(wname.lower()), "vstack", properties=props, children=[child] if child else [], source=src)

        if wname == "SizedBox":
            h = _extract_named_arg(args, "height")
            w = _extract_named_arg(args, "width")
            if h and re.match(r"^\d+(?:\.\d+)?$", h):
                props["height"] = float(h)
            if w and re.match(r"^\d+(?:\.\d+)?$", w):
                props["width"] = float(w)
            return make_node(self.next_id("spacer"), "spacer", properties=props, source=src)

        if wname in ("Text", "RichText"):
            first = pos_args[0] if pos_args else (_extract_named_arg(args, "text") or "")
            tref, raw = self._resolve_text_expr(first)
            _parse_text_style(_extract_named_arg(args, "style"), props)
            ml = _extract_named_arg(args, "maxLines")
            if ml and ml.isdigit():
                props["lineLimit"] = int(ml)
            ntype = "heading" if isinstance(props.get("fontSize"), (int, float)) and props["fontSize"] >= 20 else "text"
            return make_node(self.next_id(ntype), ntype, text_ref=tref, properties=props, source=src, synthetic_text=None if tref else (raw or "Text"))

        if wname in ("ElevatedButton", "TextButton", "OutlinedButton", "FilledButton", "IconButton"):
            style_map = {
                "ElevatedButton": "primary",
                "FilledButton": "primary",
                "OutlinedButton": "secondary",
                "TextButton": "plain",
                "IconButton": "plain",
            }
            props["style"] = style_map[wname]
            child_expr = _extract_named_arg(args, "child") or _extract_named_arg(args, "label")
            child = self.parse_widget(child_expr, line, depth + 1) if child_expr else None
            if child and child["type"] in ("text", "heading"):
                return make_node(self.next_id("btn"), "button", text_ref=child.get("textRef"), properties=props, source=src, synthetic_text=child.get("syntheticText"))
            return make_node(self.next_id("btn"), "button", properties=props, children=[child] if child else None, source=src, synthetic_text=None if child else wname)

        if wname in ("TextField", "TextFormField"):
            dec = _extract_named_arg(args, "decoration") or ""
            hint_m = re.search(r"(?:hintText|labelText)\s*:\s*([^,)]+)", dec)
            tref, raw = self._resolve_text_expr(hint_m.group(1)) if hint_m else (None, "Enter text")
            return make_node(self.next_id("input"), "input", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else raw)

        if wname in ("Switch", "SwitchListTile", "Checkbox", "CheckboxListTile"):
            title_arg = _extract_named_arg(args, "title")
            t_node = self.parse_widget(title_arg, line, depth + 1) if title_arg else None
            tref = t_node.get("textRef") if t_node else None
            syn = t_node.get("syntheticText") if t_node else wname
            return make_node(self.next_id("toggle"), "toggle", text_ref=tref, properties={"checked": True}, source=src, synthetic_text=None if tref else syn)

        if wname == "ListTile":
            children = []
            for field in ("title", "subtitle"):
                fe = _extract_named_arg(args, field)
                if fe:
                    fn = self.parse_widget(fe, line, depth + 1)
                    if fn:
                        children.append(fn)
            return make_node(self.next_id("tile"), "card", properties={"padding": 10}, children=children, source=src)

        if wname == "Divider":
            return make_node(self.next_id("divider"), "divider", source=src)

        if wname == "Icon":
            iname = pos_args[0].replace("Icons.", "") if pos_args else "star"
            return make_node(self.next_id("icon"), "icon", properties={"name": iname}, source=src)

        if wname == "Image":
            src_arg = pos_args[0] if pos_args else ""
            _, raw_p = self._resolve_text_expr(src_arg)
            asset = BaseAdapter.resolve_asset(raw_p or "", self.asset_index)
            if asset:
                props["assetPath"] = asset
            props["alt"] = raw_p or "Flutter Image"
            return make_node(self.next_id("image"), "image", properties=props, source=src)

        if wname in ("BottomNavigationBar", "NavigationBar"):
            items_arg = _extract_named_arg(args, "items") or _extract_named_arg(args, "destinations") or ""
            labels = re.findall(r"label\s*:\s*['\"]([^'\"]+)['\"]", items_arg)
            return make_node(self.next_id("tabs"), "tabs", properties={"tabItems": labels or ["Home", "Search", "Settings"]}, source=src)

        if wname in ("AlertDialog", "Dialog", "BottomSheet"):
            title_arg = _extract_named_arg(args, "title")
            t_node = self.parse_widget(title_arg, line, depth + 1) if title_arg else None
            content_arg = _extract_named_arg(args, "content")
            c_node = self.parse_widget(content_arg, line, depth + 1) if content_arg else None
            ntype = "sheet" if wname == "BottomSheet" else "alert"
            return make_node(
                self.next_id(ntype),
                ntype,
                text_ref=t_node.get("textRef") if t_node else None,
                children=[c_node] if c_node else None,
                source=src,
                synthetic_text=(t_node.get("syntheticText") if t_node else wname),
            )

        if wname in ("CircularProgressIndicator", "LinearProgressIndicator"):
            return make_node(self.next_id("progress"), "progress", source=src)

        # Custom widget reference
        cid = slugify(wname)
        self.dependencies.add(cid)
        return make_node(self.next_id(cid), "component_ref", component_ref=cid, properties={"name": wname}, source=src, confidence="medium")

    def _parse_widget_list(self, list_expr: str, line: int, depth: int) -> List[Dict[str, Any]]:
        lb = list_expr.find("[")
        if lb == -1:
            return []
        rb = find_balanced(list_expr, lb, "[", "]")
        if rb == -1:
            return []
        items = split_top_level(list_expr[lb + 1 : rb], ",")
        out: List[Dict[str, Any]] = []
        for item in items:
            node = self.parse_widget(item, line, depth)
            if node:
                out.append(node)
        return out


class FlutterAdapter(BaseAdapter):
    """Static Flutter/Dart adapter."""

    framework = "flutter"
    extensions = (".dart",)

    def detect(self, root: Path, all_files: List[Path]) -> bool:
        if (root / "pubspec.yaml").exists():
            return True
        return any(p.suffix.lower() == ".dart" for p in all_files)

    def discover_sources(self, root: Path, all_files: List[Path]) -> List[Path]:
        return [p for p in all_files if p.suffix.lower() == ".dart"]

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
        screens: List[Dict[str, Any]] = []
        components: Dict[str, Dict[str, Any]] = {}

        parent_group = ""
        for part in file_path.relative_to(root).parts[:-1]:
            if part.lower() in FEATURE_FOLDERS:
                parent_group = label(part)
                break

        for cm in WIDGET_CLASS_RE.finditer(content):
            cls_name = cm.group(2) or cm.group(1)
            brace = cm.end() - 1
            end = find_balanced(content, brace, "{", "}")
            if end == -1:
                continue
            cls_body = content[brace + 1 : end]
            bm = BUILD_METHOD_RE.search(cls_body)
            if not bm:
                continue
            b_brace = bm.end() - 1
            b_end = find_balanced(cls_body, b_brace, "{", "}")
            if b_end == -1:
                continue
            build_body = cls_body[b_brace + 1 : b_end]
            ret_m = re.search(r"\breturn\s+", build_body)
            if not ret_m:
                continue
            expr = build_body[ret_m.end() :]
            parser = _FlutterParser(file_rel, lookup, asset_index)
            root_node = parser.parse_widget(expr, line_number(content, brace + 1 + b_brace + ret_m.end()))
            if not root_node:
                continue

            is_comp = "widgets" in [p.lower() for p in file_path.parts] or "components" in [p.lower() for p in file_path.parts]
            if is_comp:
                cid = slugify(cls_name)
                components[cid] = {
                    "id": cid,
                    "name": cls_name,
                    "framework": self.framework,
                    "source": file_rel,
                    "dependencies": sorted(parser.dependencies),
                    "layout": root_node,
                }
                continue

            disp = label(cls_name)
            scr_group = "" if (not parent_group or parent_group.lower() == disp.lower()) else parent_group
            scr_id = slugify(f"{scr_group}.{disp}" if scr_group else disp)
            sc = self.build_valid_screen({
                "id": scr_id,
                "name": disp,
                "group": scr_group,
                "framework": self.framework,
                "source": file_rel,
                "confidence": "medium" if parser.unsupported else "high",
                "dependencies": sorted(parser.dependencies),
                "layout": root_node,
                "variants": [{"id": "default", "name": "Default", "source": "extracted", "layout": root_node}] + parser.variants,
                "unsupported": parser.unsupported,
                "frameworkMeta": {"widget": cls_name},
            })
            if sc:
                screens.append(sc)

        return screens, components
