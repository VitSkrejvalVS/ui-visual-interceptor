"""Syntax-aware static SwiftUI layout & styling adapter.

Never executes Swift code. Uses balanced-delimiter scanning to parse View structs,
view builder hierarchies, modifier chains, static conditional variants, sheets,
alerts, design constants and reusable custom components.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from screens import FEATURE_FOLDERS, label, slugify
from ..schema import make_node, sanitize_css_value
from .base import (
    BaseAdapter,
    TextCatalogLookup,
    find_balanced,
    line_number,
    make_unsupported,
    split_top_level,
    unquote_literal,
)

SWIFTUI_CONTAINERS: Dict[str, str] = {
    "VStack": "vstack",
    "LazyVStack": "vstack",
    "HStack": "hstack",
    "LazyHStack": "hstack",
    "ZStack": "zstack",
    "LazyVGrid": "grid",
    "LazyHGrid": "grid",
    "Grid": "grid",
    "GridRow": "hstack",
    "List": "list",
    "Form": "form",
    "Section": "section",
    "Group": "vstack",
    "GroupBox": "card",
    "NavigationStack": "navigation",
    "NavigationView": "navigation",
    "NavigationSplitView": "navigation",
    "TabView": "tabs",
    "ScrollView": "scroll",
    "ForEach": "list",
    "Chart": "chart",
    "GeometryReader": "vstack",
    "ToolbarItem": "hstack",
    "ToolbarItemGroup": "hstack",
    "AnyLayout": "hstack",
}

SWIFTUI_CONTROLS: Set[str] = {
    "Text",
    "Label",
    "Button",
    "NavigationLink",
    "Link",
    "LabeledContent",
    "DatePicker",
    "ContentUnavailableView",
    "Toggle",
    "TextField",
    "SecureField",
    "TextEditor",
    "Picker",
    "Menu",
    "Slider",
    "Stepper",
    "Spacer",
    "Divider",
    "Image",
    "AsyncImage",
    "ProgressView",
    "Gauge",
    "EmptyView",
    "Color",
    "RoundedRectangle",
    "Rectangle",
    "Circle",
    "Capsule",
    "SectorMark",
    "BarMark",
    "LineMark",
    "AreaMark",
    "PointMark",
    "RuleMark",
}

SWIFT_FONT_STYLES: Dict[str, Tuple[int, int]] = {
    "largeTitle": (34, 700),
    "title": (28, 700),
    "title2": (22, 600),
    "title3": (20, 600),
    "headline": (17, 600),
    "subheadline": (15, 400),
    "body": (17, 400),
    "callout": (16, 400),
    "footnote": (13, 400),
    "caption": (12, 400),
    "caption2": (11, 400),
}

SWIFT_FONT_WEIGHTS: Dict[str, int] = {
    "ultraLight": 200,
    "thin": 200,
    "light": 300,
    "regular": 400,
    "medium": 500,
    "semibold": 600,
    "bold": 700,
    "heavy": 800,
    "black": 900,
}

SWIFT_NAMED_COLORS: Dict[str, str] = {
    "primary": "var(--ui-text)",
    "secondary": "var(--ui-muted)",
    "accentColor": "var(--ui-accent)",
    "white": "#FFFFFF",
    "black": "#111418",
    "gray": "#6B7280",
    "red": "#DC2626",
    "blue": "#2563EB",
    "green": "#16A34A",
    "orange": "#EA580C",
    "yellow": "#CA8A04",
    "purple": "#7C3AED",
    "pink": "#DB2777",
    "teal": "#0D9488",
    "indigo": "#4F46E5",
    "mint": "#10B981",
    "cyan": "#0891B2",
    "brown": "#92400E",
    "clear": "transparent",
}

SWIFT_ALIGNMENT_MAP: Dict[str, str] = {
    "leading": "leading",
    "trailing": "trailing",
    "center": "center",
    "top": "top",
    "bottom": "bottom",
    "topLeading": "leading",
    "topTrailing": "trailing",
    "bottomLeading": "leading",
    "bottomTrailing": "trailing",
}

STRUCT_VIEW_RE = re.compile(
    r"\bstruct\s+([A-Za-z_][A-Za-z0-9_]*)\s*(?:<[^>]+>)?\s*:\s*([^{]+)\{"
)
BODY_PROP_RE = re.compile(r"\bvar\s+body\s*:\s*some\s+View\s*\{")
HELPER_VIEW_RE = re.compile(r"\b(?:var|func)\s+([A-Za-z_][A-Za-z0-9_]*)(?:\s*\([^)]*\))?\s*(?::|->)\s*some\s+View\s*\{")
LOC_CALL_RE = re.compile(
    r'(?:String\s*\(\s*localized\s*:\s*|NSLocalizedString\s*\(\s*|LocalizedStringKey\s*\(\s*)"((?:[^"\\\n]|\\.)*)"'
)


def _strip_comments(code: str) -> str:
    """Replace comments with spaces while preserving line numbers."""
    out: List[str] = []
    i = 0
    n = len(code)
    in_str = False
    while i < n:
        ch = code[i]
        nxt = code[i + 1] if i + 1 < n else ""
        if in_str:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(code[i + 1])
                i += 2
                continue
            if ch == '"':
                in_str = False
            i += 1
            continue
        if ch == '"':
            in_str = True
            out.append(ch)
            i += 1
            continue
        if ch == "/" and nxt == "/":
            while i < n and code[i] != "\n":
                out.append(" ")
                i += 1
            continue
        if ch == "/" and nxt == "*":
            out.append("  ")
            i += 2
            while i < n and not (code[i] == "*" and i + 1 < n and code[i + 1] == "/"):
                out.append("\n" if code[i] == "\n" else " ")
                i += 1
            if i + 1 < n:
                out.append("  ")
                i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _resolve_color_expr(expr: str, tokens: Dict[str, Any]) -> Optional[str]:
    s = expr.strip()
    if not s:
        return None
    # Color("AssetName")
    m = re.match(r'^Color\s*\(\s*"([^"]+)"\s*\)$', s)
    if m:
        cname = m.group(1)
        named = tokens.get("namedColors") or {}
        if cname in named:
            return named[cname]
        if cname.lower() in named:
            return named[cname.lower()]
        return "var(--ui-primary)"
    # Color.red or .primary or Theme.primary
    m2 = re.match(r"^(?:Color|Theme|DesignTokens|AppColors)?\.([A-Za-z0-9_]+)$", s)
    if m2:
        key = m2.group(1)
        named = tokens.get("namedColors") or {}
        if key in named:
            return named[key]
        if key.lower() in named:
            return named[key.lower()]
        if key in SWIFT_NAMED_COLORS:
            return SWIFT_NAMED_COLORS[key]
        if key.lower() in (tokens.get("colors") or {}):
            return f"var(--ui-{key.lower()})"
    # Color(hex: "#...")
    m3 = re.search(r"#[0-9a-fA-F]{6,8}", s)
    if m3:
        return sanitize_css_value("color", m3.group(0))
    return None


def _extract_string_arg(arg_str: str) -> Tuple[Optional[str], Optional[str]]:
    """Return (localization_key, raw_literal) from an argument expression."""
    s = arg_str.strip()
    loc_m = LOC_CALL_RE.search(s)
    if loc_m:
        key = loc_m.group(1)
        return key, key
    lit = unquote_literal(s)
    if lit is not None:
        return None, lit
    # Match first quoted string in simple expression like titleKey: "groups.title"
    m = re.search(r'"((?:[^"\\\n]|\\.)*)"', s)
    if m:
        val = m.group(1).replace('\\"', '"').replace("\\n", "\n")
        return None, val
    return None, None


class _SwiftViewParser:
    """Recursive-descent parser for a SwiftUI ViewBuilder block."""

    def __init__(
        self,
        source: str,
        file_rel: str,
        lookup: TextCatalogLookup,
        tokens: Dict[str, Any],
        asset_index: Dict[str, str],
        helper_bodies: Dict[str, str],
        known_views: Set[str],
    ):
        self.source = source
        self.file_rel = file_rel
        self.lookup = lookup
        self.tokens = tokens
        self.asset_index = asset_index
        self.helper_bodies = helper_bodies
        self.known_views = known_views
        self.counter = 0
        self.unsupported: List[Dict[str, Any]] = []
        self.dependencies: Set[str] = set()
        self.variants: List[Dict[str, Any]] = []
        self.nav_title_ref: Optional[str] = None
        self.nav_title_text: Optional[str] = None

    def next_id(self, prefix: str) -> str:
        self.counter += 1
        return f"{prefix}-{self.counter}"

    def resolve_text(self, arg: str) -> Tuple[Optional[str], Optional[str]]:
        loc_key, raw_text = _extract_string_arg(arg)
        ref = self.lookup.resolve(key=loc_key, text=raw_text, file_rel=self.file_rel, line=getattr(self, "_line", None))
        return ref, raw_text

    def parse_block(self, block: str, base_offset: int, depth: int = 0) -> List[Dict[str, Any]]:
        if depth > 18:
            return []
        nodes: List[Dict[str, Any]] = []
        i = 0
        n = len(block)

        while i < n:
            # Skip whitespace & semicolons
            while i < n and block[i] in " \t\r\n;":
                i += 1
            if i >= n:
                break

            # Skip variable declarations inside ViewBuilder (let x = ...)
            if re.match(r"\b(?:let|var)\s+", block[i:]):
                nl = block.find("\n", i)
                i = n if nl == -1 else nl + 1
                continue

            # Conditional: if <cond> { ... } else { ... }
            if re.match(r"\bif\b", block[i:]):
                node_list, next_i = self._parse_if(block, i, base_offset, depth)
                nodes.extend(node_list)
                i = next_i
                continue

            # Switch statement: switch <expr> { case ...: ... }
            if re.match(r"\bswitch\b", block[i:]):
                node_list, next_i = self._parse_switch(block, i, base_offset, depth)
                nodes.extend(node_list)
                i = next_i
                continue

            # Identifier (View call or helper property)
            m = re.match(r"([A-Za-z_][A-Za-z0-9_]*)", block[i:])
            if not m:
                i += 1
                continue

            name = m.group(1)
            start_pos = i
            j = i + len(name)
            while j < n and block[j] in " \t":
                j += 1

            args_str = ""
            body_str: Optional[str] = None
            body_offset = base_offset + j

            # Optional (...) arguments
            if j < n and block[j] == "(":
                end_p = find_balanced(block, j, "(", ")")
                if end_p == -1:
                    i = j + 1
                    continue
                args_str = block[j + 1 : end_p]
                j = end_p + 1
                while j < n and block[j] in " \t":
                    j += 1

            # Optional trailing closure { ... }
            if j < n and block[j] == "{":
                end_c = find_balanced(block, j, "{", "}")
                if end_c == -1:
                    i = j + 1
                    continue
                body_str = block[j + 1 : end_c]
                body_offset = base_offset + j + 1
                j = end_c + 1

            # Handle multiple trailing closures like Button { action } label: { ... }
            extra_closures: Dict[str, Tuple[str, int]] = {}
            while True:
                k = j
                while k < n and block[k] in " \t\r\n":
                    k += 1
                lm = re.match(r"([a-zA-Z_][a-zA-Z0-9_]*)\s*:\s*\{", block[k:])
                if lm:
                    brace_pos = k + lm.end() - 1
                    end_ec = find_balanced(block, brace_pos, "{", "}")
                    if end_ec != -1:
                        extra_closures[lm.group(1)] = (block[brace_pos + 1 : end_ec], base_offset + brace_pos + 1)
                        j = end_ec + 1
                        continue
                break

            # Parse chained modifiers (.padding(), .font(.headline), .sheet(...), etc.)
            modifiers: List[Tuple[str, str, Optional[str], int]] = []
            while True:
                k = j
                while k < n and block[k] in " \t\r\n":
                    k += 1
                if k < n and block[k] == ".":
                    mm = re.match(r"\.([A-Za-z_][A-Za-z0-9_]*)", block[k:])
                    if not mm:
                        break
                    mod_name = mm.group(1)
                    mk = k + len(mm.group(0))
                    while mk < n and block[mk] in " \t":
                        mk += 1
                    mod_args = ""
                    mod_body: Optional[str] = None
                    mod_body_off = base_offset + mk
                    if mk < n and block[mk] == "(":
                        ep = find_balanced(block, mk, "(", ")")
                        if ep != -1:
                            mod_args = block[mk + 1 : ep]
                            mk = ep + 1
                            while mk < n and block[mk] in " \t":
                                mk += 1
                    if mk < n and block[mk] == "{":
                        ec = find_balanced(block, mk, "{", "}")
                        if ec != -1:
                            mod_body = block[mk + 1 : ec]
                            mod_body_off = base_offset + mk + 1
                            mk = ec + 1
                    modifiers.append((mod_name, mod_args, mod_body, mod_body_off))
                    j = mk
                    continue
                break

            node = self._build_element(
                name,
                args_str,
                body_str,
                body_offset,
                extra_closures,
                modifiers,
                line_number(self.source, base_offset + start_pos),
                depth,
            )
            if node is not None:
                nodes.append(node)
            i = max(j, i + 1)

        return nodes

    def _parse_if(self, block: str, start: int, base_offset: int, depth: int) -> Tuple[List[Dict[str, Any]], int]:
        n = len(block)
        brace = block.find("{", start)
        if brace == -1:
            return [], n
        cond = block[start + 2 : brace].strip()
        end_then = find_balanced(block, brace, "{", "}")
        if end_then == -1:
            return [], n
        then_body = block[brace + 1 : end_then]
        then_nodes = self.parse_block(then_body, base_offset + brace + 1, depth + 1)

        j = end_then + 1
        while j < n and block[j] in " \t\r\n":
            j += 1

        else_nodes: List[Dict[str, Any]] = []
        if re.match(r"\belse\b", block[j:]):
            ej = j + 4
            while ej < n and block[ej] in " \t\r\n":
                ej += 1
            if ej < n and block[ej] == "{":
                end_else = find_balanced(block, ej, "{", "}")
                if end_else != -1:
                    else_body = block[ej + 1 : end_else]
                    else_nodes = self.parse_block(else_body, base_offset + ej + 1, depth + 1)
                    j = end_else + 1
            elif re.match(r"\bif\b", block[ej:]):
                else_nodes, j = self._parse_if(block, ej, base_offset, depth + 1)

        # Register inferred variant for recognizable state branches
        variant_label = self._classify_condition_variant(cond)
        if else_nodes and then_nodes:
            # Put primary populated/else branch in default if cond is empty/loading/error
            is_special = any(k in cond.lower() for k in ("isempty", "empty", "loading", "error", "show", "presenting"))
            primary = else_nodes if is_special else then_nodes
            alt = then_nodes if is_special else else_nodes
            alt_name = variant_label or (f"When {cond[:32]}" if is_special else f"Alternate ({cond[:28]})")
            self.variants.append({
                "id": slugify(alt_name),
                "name": alt_name,
                "source": "inferred",
                "condition": cond[:120],
                "layout": make_node(self.next_id("variant-root"), "vstack", properties={"spacing": 14, "padding": 16}, children=alt, confidence="medium"),
            })
            return primary, j

        if then_nodes and variant_label:
            self.variants.append({
                "id": slugify(variant_label),
                "name": variant_label,
                "source": "inferred",
                "condition": cond[:120],
                "layout": make_node(self.next_id("variant-root"), "vstack", properties={"spacing": 14, "padding": 16}, children=then_nodes, confidence="medium"),
            })
        return then_nodes, j

    def _parse_switch(self, block: str, start: int, base_offset: int, depth: int) -> Tuple[List[Dict[str, Any]], int]:
        n = len(block)
        brace = block.find("{", start)
        if brace == -1:
            return [], n
        end_sw = find_balanced(block, brace, "{", "}")
        if end_sw == -1:
            return [], n
        inner = block[brace + 1 : end_sw]
        cases = list(re.finditer(r"\b(case\s+[^:\n]+|default)\s*:", inner))
        first_nodes: List[Dict[str, Any]] = []
        for idx, cm in enumerate(cases):
            c_start = cm.end()
            c_end = cases[idx + 1].start() if idx + 1 < len(cases) else len(inner)
            c_body = inner[c_start:c_end]
            c_nodes = self.parse_block(c_body, base_offset + brace + 1 + c_start, depth + 1)
            case_label = label(cm.group(1).replace("case ", "").replace(".", "").strip()) or f"State {idx + 1}"
            if idx == 0:
                first_nodes = c_nodes
            elif c_nodes:
                self.variants.append({
                    "id": slugify(case_label),
                    "name": case_label,
                    "source": "inferred",
                    "condition": cm.group(1).strip()[:100],
                    "layout": make_node(self.next_id("switch-root"), "vstack", properties={"spacing": 14, "padding": 16}, children=c_nodes, confidence="medium"),
                })
        return first_nodes, end_sw + 1

    @staticmethod
    def _classify_condition_variant(cond: str) -> Optional[str]:
        low = cond.lower()
        if "empty" in low:
            return "Empty State"
        if "loading" in low or "isbusy" in low or "fetching" in low:
            return "Loading State"
        if "error" in low or "failed" in low:
            return "Error State"
        if "authenticated" in low or "signedin" in low or "loggedin" in low:
            return "Unauthenticated State" if "!" in cond else "Authenticated State"
        if "paywall" in low or "pro" in low or "subscribed" in low:
            return "Paywall State"
        if "expanded" in low:
            return "Expanded Section"
        return None

    def _build_element(
        self,
        name: str,
        args_str: str,
        body_str: Optional[str],
        body_offset: int,
        extra_closures: Dict[str, Tuple[str, int]],
        modifiers: List[Tuple[str, str, Optional[str], int]],
        line: int,
        depth: int,
    ) -> Optional[Dict[str, Any]]:
        src = {"file": self.file_rel, "line": line}
        props: Dict[str, Any] = {}
        node: Optional[Dict[str, Any]] = None
        self._line = line

        # Helper property/method inside the same struct
        if name in self.helper_bodies and name not in SWIFTUI_CONTAINERS and name not in SWIFTUI_CONTROLS:
            helper_children = self.parse_block(self.helper_bodies[name], 0, depth + 1)
            if len(helper_children) == 1:
                node = helper_children[0]
            elif helper_children:
                node = make_node(self.next_id(name.lower()), "vstack", properties={"spacing": 10}, children=helper_children, source=src)

        elif name in SWIFTUI_CONTAINERS:
            ir_type = SWIFTUI_CONTAINERS[name]
            self._parse_container_args(name, args_str, props)
            children: List[Dict[str, Any]] = []
            if name == "Section":
                # Section("Header") { ... } or Section(header: Text(...)) { ... }
                tref, raw_t = self.resolve_text(args_str)
                if tref or raw_t:
                    props["title"] = raw_t or ""
                    if tref:
                        children.append(make_node(self.next_id("section-hdr"), "heading", text_ref=tref, properties={"level": 3, "fontSize": 13, "fontWeight": 600, "color": "var(--ui-muted)"}, source=src, synthetic_text=None if tref else raw_t))
            if body_str is not None:
                if name == "Chart" and "SectorMark" in body_str:
                    props["chartKind"] = "donut"
                # Strip closure parameter prefix like "item in" for ForEach
                cleaned_body = re.sub(r"^\s*[A-Za-z_][A-Za-z0-9_,\s\(\)]*\bin\b", "", body_str, count=1) if name in ("ForEach", "GeometryReader") else body_str
                children.extend(self.parse_block(cleaned_body, body_offset, depth + 1))
            if name == "ForEach" and children:
                # Duplicate synthetic preview row once to convey list repetition cleanly
                props["synthetic"] = True
            node = make_node(self.next_id(ir_type), ir_type, properties=props, children=children, source=src)

        elif name == "Text":
            tref, raw_t = self.resolve_text(args_str)
            node = make_node(
                self.next_id("text"),
                "text",
                text_ref=tref,
                properties=props,
                source=src,
                synthetic_text=None if tref else (raw_t or "Dynamic text"),
            )

        elif name == "Label":
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            icon_name = None
            for p in parts[1:]:
                if "systemImage" in p or "image" in p:
                    _, icon_name = _extract_string_arg(p)
            if icon_name:
                props["icon"] = icon_name
            node = make_node(
                self.next_id("label"),
                "text",
                text_ref=tref,
                properties=props,
                source=src,
                synthetic_text=None if tref else raw_t,
            )

        elif name in ("Button", "NavigationLink", "Link"):
            parts = split_top_level(args_str)
            tref = raw_t = None
            btn_children: List[Dict[str, Any]] = []
            if parts:
                for p in parts:
                    if not p.startswith("action:") and not p.startswith("destination:") and not p.startswith("role:"):
                        tref, raw_t = self.resolve_text(p)
                        if tref or raw_t:
                            break
                    if "role:" in p and "destructive" in p:
                        props["style"] = "destructive"
            if "label" in extra_closures:
                lb, loff = extra_closures["label"]
                btn_children = self.parse_block(lb, loff, depth + 1)
                props.setdefault("style", "card-action")
            elif body_str is not None and not tref and not raw_t and name in ("NavigationLink", "Link"):
                btn_children = self.parse_block(body_str, body_offset, depth + 1)
            if name in ("NavigationLink", "Link"):
                props.setdefault("style", "link")
            node = make_node(
                self.next_id("button"),
                "button",
                text_ref=tref,
                properties=props,
                children=btn_children if btn_children else None,
                source=src,
                synthetic_text=None if (tref or btn_children) else (raw_t or "Action"),
            )

        elif name == "LabeledContent":
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            val_text = "—"
            for p in parts[1:]:
                if p.startswith("value:"):
                    _, vt = _extract_string_arg(p[6:])
                    val_text = vt or "Sample value"
            left_node = make_node(self.next_id("kv-k"), "text", text_ref=tref, source=src, synthetic_text=None if tref else (raw_t or "Label"))
            right_node = make_node(self.next_id("kv-v"), "text", properties={"color": "var(--ui-muted)", "textAlign": "right"}, source=src, synthetic_text=val_text)
            node = make_node(self.next_id("labeled"), "hstack", properties={"justify": "space-between", "alignment": "center"}, children=[left_node, right_node], source=src)

        elif name == "DatePicker":
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            left_node = make_node(self.next_id("dp-k"), "text", text_ref=tref, source=src, synthetic_text=None if tref else (raw_t or "Date"))
            pill_node = make_node(self.next_id("dp-v"), "badge", properties={"padding": 6, "borderRadius": 8}, source=src, synthetic_text="Nov 2026")
            node = make_node(self.next_id("datepicker"), "hstack", properties={"justify": "space-between", "alignment": "center"}, children=[left_node, pill_node], source=src)

        elif name == "ContentUnavailableView":
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            icon_name = "exclamationmark.circle"
            for p in parts[1:]:
                if "systemImage" in p:
                    _, ic = _extract_string_arg(p)
                    if ic:
                        icon_name = ic
            children = [
                make_node(self.next_id("empty-ic"), "icon", properties={"name": icon_name}, source=src),
                make_node(self.next_id("empty-title"), "heading", text_ref=tref, properties={"level": 3, "textAlign": "center"}, source=src, synthetic_text=None if tref else (raw_t or "Unavailable")),
            ]
            node = make_node(self.next_id("empty-view"), "vstack", properties={"alignment": "center", "spacing": 10, "padding": 28}, children=children, source=src)

        elif name == "Toggle":
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            props["checked"] = True
            node = make_node(self.next_id("toggle"), "toggle", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else (raw_t or "Toggle"))

        elif name in ("TextField", "SecureField", "TextEditor"):
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            ir_t = "textarea" if name == "TextEditor" else "input"
            if name == "SecureField":
                props["style"] = "password"
            node = make_node(self.next_id(ir_t), ir_t, text_ref=tref, placeholder_ref=tref, properties=props, source=src, synthetic_text=None if tref else (raw_t or "Enter text..."))

        elif name in ("Picker", "Menu"):
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            children = self.parse_block(body_str, body_offset, depth + 1) if body_str else []
            node = make_node(self.next_id(name.lower()), name.lower(), text_ref=tref, properties=props, children=children or None, source=src, synthetic_text=None if tref else (raw_t or name))

        elif name in ("Slider", "Stepper"):
            parts = split_top_level(args_str)
            tref, raw_t = self.resolve_text(parts[0]) if parts else (None, None)
            node = make_node(self.next_id(name.lower()), name.lower(), text_ref=tref, properties=props, source=src, synthetic_text=None if tref else (raw_t or name))

        elif name == "Image":
            sys_m = re.search(r'systemName\s*:\s*"([^"]+)"', args_str)
            if sys_m:
                props["name"] = sys_m.group(1)
                node = make_node(self.next_id("icon"), "icon", properties=props, source=src)
            else:
                _, img_name = _extract_string_arg(args_str)
                asset_rel = BaseAdapter.resolve_asset(img_name or "", self.asset_index)
                if asset_rel:
                    props["assetPath"] = asset_rel
                props["alt"] = img_name or "Image"
                node = make_node(self.next_id("image"), "image", properties=props, source=src)

        elif name == "AsyncImage":
            props["alt"] = "Remote image placeholder"
            props["synthetic"] = True
            node = make_node(self.next_id("image"), "image", properties=props, source=src, confidence="medium")

        elif name == "Spacer":
            node = make_node(self.next_id("spacer"), "spacer", source=src)
        elif name == "Divider":
            node = make_node(self.next_id("divider"), "divider", source=src)
        elif name == "ProgressView":
            tref, raw_t = self.resolve_text(args_str) if args_str else (None, None)
            node = make_node(self.next_id("progress"), "progress", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else raw_t)
        elif name == "Gauge":
            tref, raw_t = self.resolve_text(args_str) if args_str else (None, None)
            node = make_node(self.next_id("gauge"), "gauge", text_ref=tref, properties={"value": 68, "min": 0, "max": 100}, source=src, synthetic_text=None if tref else raw_t)
        elif name in ("EmptyView", "Color", "RoundedRectangle", "Rectangle", "Circle", "Capsule", "SectorMark", "BarMark", "LineMark", "AreaMark", "PointMark", "RuleMark"):
            return None
        elif name[0].isupper():
            # Reusable custom component or unsupported third-party component
            comp_slug = slugify(name)
            tref, raw_t = self.resolve_text(args_str) if args_str else (None, None)
            slot_children = self.parse_block(body_str, body_offset, depth + 1) if body_str else []
            if name in self.known_views:
                self.dependencies.add(comp_slug)
                node = make_node(
                    self.next_id(comp_slug),
                    "component_ref",
                    text_ref=tref,
                    component_ref=comp_slug,
                    properties={"name": name},
                    children=slot_children or None,
                    source=src,
                    confidence="high",
                )
            else:
                self.unsupported.append({"name": name, "line": line, "reason": "Custom or third-party SwiftUI view not resolved in project"})
                node = make_unsupported(self.next_id("unsupported"), name, line, "Unresolved custom SwiftUI view", self.file_rel)
                if tref:
                    node["textRef"] = tref
                if slot_children:
                    node["children"] = slot_children

        if node is None:
            return None

        # Apply SwiftUI modifiers
        self._apply_modifiers(node, modifiers, depth)
        return node

    def _parse_container_args(self, name: str, args_str: str, props: Dict[str, Any]) -> None:
        if not args_str.strip():
            return
        sp_m = re.search(r"\bspacing\s*:\s*(\d+(?:\.\d+)?)", args_str)
        if sp_m:
            props["spacing"] = float(sp_m.group(1))
        al_m = re.search(r"\balignment\s*:\s*\.([A-Za-z0-9_]+)", args_str)
        if al_m and al_m.group(1) in SWIFT_ALIGNMENT_MAP:
            props["alignment"] = SWIFT_ALIGNMENT_MAP[al_m.group(1)]
        if name in ("LazyVGrid", "LazyHGrid"):
            count_m = re.search(r"count\s*:\s*(\d+)", args_str)
            props["columns"] = int(count_m.group(1)) if count_m else 2
        if name == "ScrollView" and ".horizontal" in args_str:
            props["direction"] = "horizontal"

    def _apply_modifiers(
        self,
        node: Dict[str, Any],
        modifiers: List[Tuple[str, str, Optional[str], int]],
        depth: int,
    ) -> None:
        props = dict(node.get("properties") or {})
        for mod_name, mod_args, mod_body, mod_off in modifiers:
            if mod_name == "font":
                m_style = re.search(r"\.([A-Za-z0-9_]+)", mod_args)
                if m_style and m_style.group(1) in SWIFT_FONT_STYLES:
                    size, weight = SWIFT_FONT_STYLES[m_style.group(1)]
                    props["fontSize"] = size
                    props.setdefault("fontWeight", weight)
                    if m_style.group(1) in ("largeTitle", "title", "title2", "title3", "headline") and node["type"] == "text":
                        node["type"] = "heading"
                        props["level"] = 1 if m_style.group(1) in ("largeTitle", "title") else 2
                if ".bold()" in mod_args:
                    props["fontWeight"] = 700
                elif ".semibold()" in mod_args:
                    props["fontWeight"] = 600
                m_sz = re.search(r"size\s*:\s*(\d+(?:\.\d+)?)", mod_args)
                if m_sz:
                    props["fontSize"] = float(m_sz.group(1))
                m_w = re.search(r"weight\s*\(\s*\.([A-Za-z0-9_]+)\s*\)|weight\s*:\s*\.([A-Za-z0-9_]+)", mod_args)
                if m_w:
                    wk = m_w.group(1) or m_w.group(2)
                    if wk in SWIFT_FONT_WEIGHTS:
                        props["fontWeight"] = SWIFT_FONT_WEIGHTS[wk]
            elif mod_name == "fontWeight":
                m_w = re.search(r"\.([A-Za-z0-9_]+)", mod_args)
                if m_w and m_w.group(1) in SWIFT_FONT_WEIGHTS:
                    props["fontWeight"] = SWIFT_FONT_WEIGHTS[m_w.group(1)]
            elif mod_name in ("foregroundStyle", "foregroundColor"):
                c = _resolve_color_expr(mod_args, self.tokens)
                if c:
                    props["color"] = c
            elif mod_name == "background":
                # Handle .background(Color("BudgetSurface"), in: RoundedRectangle(cornerRadius: 14))
                first_arg = split_top_level(mod_args)[0] if mod_args.strip() else ""
                c = _resolve_color_expr(first_arg, self.tokens) or _resolve_color_expr(mod_args, self.tokens)
                if c:
                    props["backgroundColor"] = c
                if "RoundedRectangle" in mod_args or (mod_body and "RoundedRectangle" in mod_body):
                    props.setdefault("backgroundColor", "var(--ui-surface)")
                    rc = re.search(r"cornerRadius\s*:\s*(\d+(?:\.\d+)?)", mod_args + (mod_body or ""))
                    props["borderRadius"] = float(rc.group(1)) if rc else 12
                elif "Capsule" in mod_args:
                    props["borderRadius"] = 999
            elif mod_name == "tint":
                c = _resolve_color_expr(mod_args, self.tokens)
                if c:
                    props["accentColor"] = c
            elif mod_name == "padding":
                num_m = re.search(r"(\d+(?:\.\d+)?)", mod_args)
                val = float(num_m.group(1)) if num_m else 16
                if ".horizontal" in mod_args:
                    props["paddingLeft"] = val
                    props["paddingRight"] = val
                elif ".vertical" in mod_args:
                    props["paddingTop"] = val
                    props["paddingBottom"] = val
                elif ".top" in mod_args:
                    props["paddingTop"] = val
                elif ".bottom" in mod_args:
                    props["paddingBottom"] = val
                elif ".leading" in mod_args:
                    props["paddingLeft"] = val
                elif ".trailing" in mod_args:
                    props["paddingRight"] = val
                else:
                    props["padding"] = val
            elif mod_name == "frame":
                for dim in ("width", "height", "minWidth", "maxWidth", "minHeight", "maxHeight"):
                    if re.search(rf"\b{dim}\s*:\s*\.infinity\b", mod_args):
                        props[dim] = "100%"
                    else:
                        dm = re.search(rf"\b{dim}\s*:\s*(\d+(?:\.\d+)?)", mod_args)
                        if dm:
                            props[dim] = float(dm.group(1))
                if dim_al := re.search(r"\balignment\s*:\s*\.([A-Za-z0-9_]+)", mod_args):
                    if dim_al.group(1) in SWIFT_ALIGNMENT_MAP:
                        props["alignment"] = SWIFT_ALIGNMENT_MAP[dim_al.group(1)]
            elif mod_name == "cornerRadius":
                rm = re.search(r"(\d+(?:\.\d+)?)", mod_args)
                if rm:
                    props["borderRadius"] = float(rm.group(1))
            elif mod_name == "clipShape":
                if "Capsule" in mod_args or "Circle" in mod_args:
                    props["borderRadius"] = 999
                else:
                    rm = re.search(r"cornerRadius\s*:\s*(\d+(?:\.\d+)?)", mod_args)
                    props["borderRadius"] = float(rm.group(1)) if rm else 12
            elif mod_name == "shadow":
                props["shadow"] = "md"
            elif mod_name == "opacity":
                om = re.search(r"(\d+(?:\.\d+)?)", mod_args)
                if om:
                    props["opacity"] = float(om.group(1))
            elif mod_name == "multilineTextAlignment":
                am = re.search(r"\.([A-Za-z0-9_]+)", mod_args)
                if am and am.group(1) in SWIFT_ALIGNMENT_MAP:
                    props["textAlign"] = SWIFT_ALIGNMENT_MAP[am.group(1)]
            elif mod_name == "lineLimit":
                lm = re.search(r"(\d+)", mod_args)
                if lm:
                    props["lineLimit"] = int(lm.group(1))
            elif mod_name == "truncationMode":
                tm = re.search(r"\.(head|middle|tail)", mod_args)
                if tm:
                    props["truncationMode"] = tm.group(1)
            elif mod_name == "minimumScaleFactor":
                sm = re.search(r"(\d+(?:\.\d+)?)", mod_args)
                if sm:
                    props["minimumScaleFactor"] = float(sm.group(1))
            elif mod_name == "controlSize":
                cm = re.search(r"\.([A-Za-z]+)", mod_args)
                if cm:
                    props["controlSize"] = cm.group(1).lower()
            elif mod_name == "buttonStyle":
                if "borderedProminent" in mod_args or "Primary" in mod_args:
                    props["style"] = "primary"
                elif "bordered" in mod_args or "Secondary" in mod_args:
                    props["style"] = "secondary"
                elif "plain" in mod_args or "borderless" in mod_args:
                    props["style"] = "plain"
            elif mod_name == "navigationTitle":
                tref, raw_t = self.resolve_text(mod_args)
                self.nav_title_ref = tref
                self.nav_title_text = raw_t
            elif mod_name == "tabItem" and mod_body:
                tab_nodes = self.parse_block(mod_body, mod_off, depth + 1)
                if tab_nodes:
                    props["label"] = tab_nodes[0].get("syntheticText") or tab_nodes[0].get("textRef") or "Tab"
            elif mod_name == "sheet" and mod_body:
                sheet_children = self.parse_block(mod_body, mod_off, depth + 1)
                if sheet_children:
                    self.variants.append({
                        "id": self.next_id("sheet"),
                        "name": "Modal Sheet",
                        "source": "extracted",
                        "condition": mod_args.strip()[:100] or "sheet",
                        "layout": make_node(self.next_id("sheet-box"), "sheet", properties={"padding": 20}, children=sheet_children),
                    })
            elif mod_name in ("alert", "confirmationDialog"):
                tref, raw_t = self.resolve_text(mod_args)
                dialog_children = self.parse_block(mod_body, mod_off, depth + 1) if mod_body else []
                alert_node = make_node(
                    self.next_id(mod_name),
                    "alert" if mod_name == "alert" else "dialog",
                    text_ref=tref,
                    properties={"title": raw_t or mod_name.title()},
                    children=dialog_children or None,
                    synthetic_text=None if tref else (raw_t or "Confirmation"),
                )
                self.variants.append({
                    "id": self.next_id(mod_name),
                    "name": "Alert Dialog" if mod_name == "alert" else "Confirmation Dialog",
                    "source": "extracted",
                    "condition": mod_args.strip()[:100],
                    "layout": alert_node,
                })
            elif mod_name == "toolbar" and mod_body:
                tb_children = self.parse_block(mod_body, mod_off, depth + 1)
                if tb_children:
                    node.setdefault("children", []).insert(0, make_node(self.next_id("toolbar"), "toolbar", children=tb_children))
            elif mod_name in ("safeAreaInset", "confirmationFooter") and mod_body:
                footer_children = self.parse_block(mod_body, mod_off, depth + 1)
                if footer_children:
                    node.setdefault("children", []).append(
                        make_node(
                            self.next_id("footer"),
                            "section",
                            properties={"role": "footer", "padding": 14, "backgroundColor": "var(--ui-surface)"},
                            children=footer_children,
                        )
                    )

        node["properties"] = props


class SwiftUIAdapter(BaseAdapter):
    """Static SwiftUI adapter supporting views, modifiers, variants, localization and tokens."""

    framework = "swiftui"
    extensions = (".swift",)

    def detect(self, root: Path, all_files: List[Path]) -> bool:
        for p in all_files:
            if p.suffix.lower() == ".swift":
                try:
                    head = p.read_text(encoding="utf-8", errors="ignore")[:4000]
                except OSError:
                    continue
                if "import SwiftUI" in head or ": View" in head:
                    return True
        return False

    def discover_sources(self, root: Path, all_files: List[Path]) -> List[Path]:
        return [p for p in all_files if p.suffix.lower() == ".swift"]

    def extract_file(
        self,
        root: Path,
        file_path: Path,
        content: str,
        lookup: TextCatalogLookup,
        tokens: Dict[str, Any],
        asset_index: Dict[str, str],
        known_views: Optional[Set[str]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
        if "View" not in content:
            return [], {}
        cleaned = _strip_comments(content)
        file_rel = file_path.relative_to(root).as_posix()
        known = set(known_views or set())

        # Collect all View structs declared in this file
        structs: List[Tuple[str, str, int]] = []
        for m in STRUCT_VIEW_RE.finditer(cleaned):
            sname = m.group(1)
            conformance = m.group(2)
            if not re.search(r"\bView\b", conformance):
                continue
            if sname.endswith("Previews") or sname.endswith("PreviewProvider"):
                continue
            brace_pos = m.end() - 1
            end_pos = find_balanced(cleaned, brace_pos, "{", "}")
            if end_pos == -1:
                continue
            structs.append((sname, cleaned[brace_pos + 1 : end_pos], brace_pos + 1))
            known.add(sname)

        if not structs:
            return [], {}

        screens: List[Dict[str, Any]] = []
        components: Dict[str, Dict[str, Any]] = {}

        # Determine feature group from folder hierarchy
        parent_group = ""
        for part in file_path.relative_to(root).parts[:-1]:
            if part.lower() in FEATURE_FOLDERS:
                parent_group = label(part)
                break

        for sname, sbody, s_offset in structs:
            bm = BODY_PROP_RE.search(sbody)
            if not bm:
                continue
            b_brace = bm.end() - 1
            b_end = find_balanced(sbody, b_brace, "{", "}")
            if b_end == -1:
                continue
            body_inner = sbody[b_brace + 1 : b_end]

            # Extract helper `var foo: some View { ... }` in the same struct
            helpers: Dict[str, str] = {}
            for hm in HELPER_VIEW_RE.finditer(sbody):
                hname = hm.group(1)
                if hname == "body":
                    continue
                hbrace = hm.end() - 1
                hend = find_balanced(sbody, hbrace, "{", "}")
                if hend != -1:
                    helpers[hname] = sbody[hbrace + 1 : hend]

            parser = _SwiftViewParser(
                cleaned,
                file_rel,
                lookup,
                tokens,
                asset_index,
                helpers,
                known - {sname},
            )
            children = parser.parse_block(body_inner, s_offset + b_brace + 1)
            if not children:
                continue

            if len(children) == 1 and children[0]["type"] in ("vstack", "hstack", "zstack", "navigation", "tabs", "scroll", "list", "form"):
                root_node = children[0]
            else:
                root_node = make_node(
                    f"{slugify(sname)}-root",
                    "vstack",
                    properties={"spacing": 14, "padding": 16},
                    children=children,
                    source={"file": file_rel, "line": line_number(cleaned, s_offset)},
                )

            if parser.nav_title_ref or parser.nav_title_text:
                nav_hdr = make_node(
                    f"{slugify(sname)}-nav-title",
                    "navigation",
                    text_ref=parser.nav_title_ref,
                    properties={"title": parser.nav_title_text or ""},
                    synthetic_text=None if parser.nav_title_ref else parser.nav_title_text,
                )
                root_node = make_node(
                    f"{slugify(sname)}-screen",
                    "vstack",
                    properties={"spacing": 0, "padding": 0},
                    children=[nav_hdr, root_node],
                )

            # Decide if this struct is a reusable shared component or a top-level screen
            is_component = (
                "components" in [p.lower() for p in file_path.parts]
                or "shared" in [p.lower() for p in file_path.parts]
                or any(sname.endswith(suf) for suf in ("Button", "Row", "Card", "Badge", "Header", "Footer", "Field", "Cell", "Pill", "Banner"))
            ) and len(structs) >= 1

            comp_id = slugify(sname)
            if is_component:
                components[comp_id] = {
                    "id": comp_id,
                    "name": sname,
                    "framework": self.framework,
                    "source": file_rel,
                    "dependencies": sorted(parser.dependencies),
                    "layout": root_node,
                }
                # If file only contains this component and no screen, don't force an empty screen unless it has direct catalog strings
                if len(structs) > 1 or "components" in [p.lower() for p in file_path.parts]:
                    continue

            disp_name = label(sname)
            if parent_group and parent_group.lower() == disp_name.lower():
                scr_group = ""
                scr_id = slugify(disp_name)
            elif parent_group:
                scr_group = parent_group
                scr_id = slugify(f"{parent_group}.{disp_name}")
            else:
                scr_group = ""
                scr_id = slugify(disp_name)

            confidence = "high"
            reasons: List[str] = []
            if parser.unsupported:
                confidence = "medium"
                reasons.append(f"{len(parser.unsupported)} unresolved custom component(s)")

            is_watch = "watch" in file_rel.lower()
            screen_metrics = (
                {"width": 198, "height": 242, "aspectRatio": "9:11", "platform": "watchOS"}
                if is_watch
                else {"width": 390, "height": 844, "aspectRatio": "9:19.5", "platform": "iOS"}
            )

            variants = [{"id": "default", "name": "Default", "source": "extracted", "layout": root_node}] + parser.variants
            screen_obj = self.build_valid_screen({
                "id": scr_id,
                "name": disp_name,
                "group": scr_group,
                "framework": self.framework,
                "source": file_rel,
                "confidence": confidence,
                "confidenceReasons": reasons,
                "dependencies": sorted(parser.dependencies),
                "layout": root_node,
                "variants": variants,
                "unsupported": parser.unsupported,
                "screenMetrics": screen_metrics,
                "frameworkMeta": {"struct": sname},
            })
            if screen_obj:
                screens.append(screen_obj)

        return screens, components
