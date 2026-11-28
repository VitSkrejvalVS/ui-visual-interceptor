"""Conservative static React (JSX/TSX) adapter.

Zero npm dependencies; never executes JavaScript or TypeScript.
Supports JSX/TSX trees, fragments, HTML elements, custom reusable components,
inline styles, static Tailwind utilities, CSS classes, i18next/FormatJS/JSON
localization references, and static conditional rendering variants.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from screens import FEATURE_FOLDERS, label, slugify
from ..schema import make_node, sanitize_css_value
from .base import BaseAdapter, TextCatalogLookup, find_balanced, line_number, make_unsupported

TAILWIND_SPACE: Dict[str, int] = {
    "0": 0, "1": 4, "2": 8, "3": 12, "4": 16, "5": 20, "6": 24, "8": 32, "10": 40, "12": 48,
}

TAILWIND_TEXT_SIZE: Dict[str, int] = {
    "text-xs": 12, "text-sm": 14, "text-base": 16, "text-lg": 18, "text-xl": 20,
    "text-2xl": 24, "text-3xl": 30, "text-4xl": 36,
}

TAILWIND_WEIGHT: Dict[str, int] = {
    "font-light": 300, "font-normal": 400, "font-medium": 500,
    "font-semibold": 600, "font-bold": 700, "font-extrabold": 800,
}

TAILWIND_RADIUS: Dict[str, int] = {
    "rounded": 6, "rounded-sm": 4, "rounded-md": 8, "rounded-lg": 12,
    "rounded-xl": 16, "rounded-2xl": 20, "rounded-full": 999,
}

TAILWIND_COLORS: Dict[str, str] = {
    "white": "#FFFFFF",
    "black": "#111418",
    "slate-50": "#F8FAFC", "slate-100": "#F1F5F9", "slate-500": "#64748B", "slate-700": "#334155", "slate-900": "#0F172A",
    "gray-50": "#F9FAFB", "gray-100": "#F3F4F6", "gray-500": "#6B7280", "gray-600": "#4B5563", "gray-800": "#1F2937", "gray-900": "#111827",
    "blue-500": "#3B82F6", "blue-600": "#2563EB", "blue-700": "#1D4ED8",
    "emerald-600": "#059669", "green-600": "#16A34A", "red-600": "#DC2626",
    "indigo-600": "#4F46E5", "amber-500": "#F59E0B",
}

I18N_CALL_RE = re.compile(
    r"""(?:^|[^\w])(?:t|i18n\.t|translate)\s*\(\s*['"]([^'"\\]+)['"]|formatMessage\s*\(\s*\{\s*id\s*:\s*['"]([^'"\\]+)['"]"""
)

COMPONENT_DECL_RE = re.compile(
    r"(?:export\s+(?:default\s+)?)?(?:function\s+([A-Z][A-Za-z0-9_]*)\s*\([^)]*\)\s*(?::\s*[^{]+)?\{|(?:const|let)\s+([A-Z][A-Za-z0-9_]*)\s*(?::[^=]+)?=\s*(?:\([^)]*\)|[A-Za-z0-9_]+)\s*=>\s*[\({])"
)


def parse_tailwind_classes(class_str: str) -> Tuple[Optional[str], Dict[str, Any]]:
    """Map common static Tailwind utility classes to safe IR layout properties."""
    props: Dict[str, Any] = {}
    layout_hint: Optional[str] = None
    tokens = class_str.split()
    is_flex = "flex" in tokens
    is_grid = "grid" in tokens
    if is_grid:
        layout_hint = "grid"
    elif is_flex:
        layout_hint = "hstack" if "flex-row" in tokens else ("vstack" if "flex-col" in tokens else "hstack")

    for tok in tokens:
        if tok in TAILWIND_TEXT_SIZE:
            props["fontSize"] = TAILWIND_TEXT_SIZE[tok]
        elif tok in TAILWIND_WEIGHT:
            props["fontWeight"] = TAILWIND_WEIGHT[tok]
        elif tok in TAILWIND_RADIUS:
            props["borderRadius"] = TAILWIND_RADIUS[tok]
        elif tok == "text-center":
            props["textAlign"] = "center"
        elif tok == "text-right":
            props["textAlign"] = "right"
        elif tok == "text-left":
            props["textAlign"] = "left"
        elif tok == "items-center":
            props["alignment"] = "center"
        elif tok == "items-start":
            props["alignment"] = "start"
        elif tok == "items-end":
            props["alignment"] = "end"
        elif tok == "justify-between":
            props["justify"] = "space-between"
        elif tok == "justify-center":
            props["justify"] = "center"
        elif tok == "shadow" or tok == "shadow-sm":
            props["shadow"] = "sm"
        elif tok == "shadow-md":
            props["shadow"] = "md"
        elif tok == "shadow-lg":
            props["shadow"] = "lg"
        elif tok == "truncate":
            props["lineLimit"] = 1
        elif tok.startswith("line-clamp-"):
            n = tok[len("line-clamp-"):]
            if n.isdigit():
                props["lineLimit"] = int(n)
        elif tok.startswith("grid-cols-"):
            n = tok[len("grid-cols-"):]
            if n.isdigit():
                props["columns"] = int(n)
        elif tok.startswith("gap-") and tok[4:] in TAILWIND_SPACE:
            props["spacing"] = TAILWIND_SPACE[tok[4:]]
        elif tok.startswith("space-y-") and tok[8:] in TAILWIND_SPACE:
            props["spacing"] = TAILWIND_SPACE[tok[8:]]
        elif tok.startswith("p-") and tok[2:] in TAILWIND_SPACE:
            props["padding"] = TAILWIND_SPACE[tok[2:]]
        elif tok.startswith("px-") and tok[3:] in TAILWIND_SPACE:
            props["paddingLeft"] = TAILWIND_SPACE[tok[3:]]
            props["paddingRight"] = TAILWIND_SPACE[tok[3:]]
        elif tok.startswith("py-") and tok[3:] in TAILWIND_SPACE:
            props["paddingTop"] = TAILWIND_SPACE[tok[3:]]
            props["paddingBottom"] = TAILWIND_SPACE[tok[3:]]
        elif tok.startswith("bg-") and tok[3:] in TAILWIND_COLORS:
            props["backgroundColor"] = TAILWIND_COLORS[tok[3:]]
        elif tok.startswith("text-") and tok[5:] in TAILWIND_COLORS:
            props["color"] = TAILWIND_COLORS[tok[5:]]
    return layout_hint, props


def parse_inline_style_object(style_expr: str) -> Dict[str, Any]:
    """Conservatively parse static key/value pairs in JSX style={{ ... }}."""
    props: Dict[str, Any] = {}
    key_map = {
        "color": "color",
        "backgroundColor": "backgroundColor",
        "fontSize": "fontSize",
        "fontWeight": "fontWeight",
        "textAlign": "textAlign",
        "padding": "padding",
        "paddingTop": "paddingTop",
        "paddingBottom": "paddingBottom",
        "paddingLeft": "paddingLeft",
        "paddingRight": "paddingRight",
        "margin": "margin",
        "gap": "spacing",
        "borderRadius": "borderRadius",
        "borderColor": "borderColor",
        "borderWidth": "borderWidth",
        "width": "width",
        "height": "height",
        "opacity": "opacity",
        "flexDirection": "direction",
        "alignItems": "alignment",
    }
    for m in re.finditer(r"\b([a-zA-Z]+)\s*:\s*(?:'([^']*)'|\"([^\"]*)\"|(-?\d+(?:\.\d+)?))", style_expr):
        k = m.group(1)
        if k not in key_map:
            continue
        target_k = key_map[k]
        raw_v: Any = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else float(m.group(4)))
        if target_k == "fontWeight" and isinstance(raw_v, float):
            raw_v = int(raw_v)
        cleaned = sanitize_css_value(target_k, raw_v)
        if cleaned is not None:
            props[target_k] = cleaned
    return props


def parse_jsx_attributes(attr_str: str) -> Dict[str, str]:
    """Parse static string and balanced-brace JSX attributes."""
    attrs: Dict[str, str] = {}
    i = 0
    n = len(attr_str)
    while i < n:
        while i < n and attr_str[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        m = re.match(r"([A-Za-z_][A-Za-z0-9_:-]*)", attr_str[i:])
        if not m:
            i += 1
            continue
        name = m.group(1)
        j = i + len(name)
        while j < n and attr_str[j] in " \t":
            j += 1
        if j < n and attr_str[j] == "=":
            j += 1
            while j < n and attr_str[j] in " \t":
                j += 1
            if j < n and attr_str[j] in ('"', "'"):
                q = attr_str[j]
                end = attr_str.find(q, j + 1)
                if end == -1:
                    break
                attrs[name] = attr_str[j + 1 : end]
                i = end + 1
            elif j < n and attr_str[j] == "{":
                end = find_balanced(attr_str, j, "{", "}")
                if end == -1:
                    break
                attrs[name] = "{" + attr_str[j + 1 : end].strip() + "}"
                i = end + 1
            else:
                i = j
        else:
            attrs[name] = "true"
            i = j
    return attrs


def extract_jsx_tree(jsx: str, base_line: int = 1) -> List[Dict[str, Any]]:
    """Parse JSX tags, fragments and text/expression children into lightweight AST dicts."""
    nodes: List[Dict[str, Any]] = []
    i = 0
    n = len(jsx)

    while i < n:
        ch = jsx[i]
        if ch == "<":
            # Skip JSX/HTML comments or closing tags
            if jsx.startswith("</", i):
                break
            if jsx.startswith("<!--", i):
                end_c = jsx.find("-->", i + 4)
                i = n if end_c == -1 else end_c + 3
                continue
            # Fragment <>...</>
            if jsx.startswith("<>", i):
                close_pos = _find_matching_jsx_close(jsx, i + 2, "")
                if close_pos == -1:
                    i += 2
                    continue
                inner = jsx[i + 2 : close_pos]
                nodes.append({
                    "tag": "Fragment",
                    "attrs": {},
                    "children": extract_jsx_tree(inner, base_line + jsx.count("\n", 0, i)),
                    "line": base_line + jsx.count("\n", 0, i),
                })
                i = close_pos + 3
                continue

            tm = re.match(r"<([A-Za-z][A-Za-z0-9_.]*)", jsx[i:])
            if not tm:
                i += 1
                continue
            tag = tm.group(1)
            attr_start = i + len(tm.group(0))
            tag_end, self_closing = _find_jsx_open_tag_end(jsx, attr_start)
            if tag_end == -1:
                i = attr_start
                continue
            attr_raw = jsx[attr_start : tag_end - (1 if self_closing else 0)].strip()
            attrs = parse_jsx_attributes(attr_raw)
            cur_line = base_line + jsx.count("\n", 0, i)
            if self_closing:
                nodes.append({"tag": tag, "attrs": attrs, "children": [], "line": cur_line})
                i = tag_end + 1
                continue
            close_pos = _find_matching_jsx_close(jsx, tag_end + 1, tag)
            if close_pos == -1:
                nodes.append({"tag": tag, "attrs": attrs, "children": [], "line": cur_line})
                i = tag_end + 1
                continue
            inner = jsx[tag_end + 1 : close_pos]
            nodes.append({
                "tag": tag,
                "attrs": attrs,
                "children": extract_jsx_tree(inner, base_line + jsx.count("\n", 0, tag_end + 1)),
                "line": cur_line,
            })
            close_tag_end = jsx.find(">", close_pos)
            i = n if close_tag_end == -1 else close_tag_end + 1
            continue

        if ch == "{":
            end_b = find_balanced(jsx, i, "{", "}")
            if end_b == -1:
                i += 1
                continue
            expr = jsx[i + 1 : end_b].strip()
            if expr and not expr.startswith("/*"):
                nodes.append({"expr": expr, "line": base_line + jsx.count("\n", 0, i)})
            i = end_b + 1
            continue

        # Plain text until next < or {
        next_special = n
        for sym in ("<", "{"):
            pos = jsx.find(sym, i)
            if pos != -1 and pos < next_special:
                next_special = pos
        txt = re.sub(r"\s+", " ", jsx[i:next_special]).strip()
        if txt:
            nodes.append({"text": txt, "line": base_line + jsx.count("\n", 0, i)})
        i = next_special

    return nodes


def _find_jsx_open_tag_end(jsx: str, start: int) -> Tuple[int, bool]:
    i = start
    n = len(jsx)
    in_str: Optional[str] = None
    brace_depth = 0
    while i < n:
        ch = jsx[i]
        if in_str:
            if ch == "\\":
                i += 2
                continue
            if ch == in_str:
                in_str = None
            i += 1
            continue
        if ch in ('"', "'", "`"):
            in_str = ch
        elif ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        elif ch == ">" and brace_depth == 0:
            self_closing = i > start and jsx[i - 1] == "/"
            return i, self_closing
        i += 1
    return -1, False


def _find_matching_jsx_close(jsx: str, start: int, tag: str) -> int:
    i = start
    n = len(jsx)
    depth = 1
    open_pat = re.compile(rf"<{re.escape(tag)}(?=[\s/>])") if tag else None
    close_token = f"</{tag}>" if tag else "</>"

    while i < n:
        if jsx[i] == "{":
            eb = find_balanced(jsx, i, "{", "}")
            i = (eb + 1) if eb != -1 else (i + 1)
            continue
        if jsx.startswith(close_token, i):
            depth -= 1
            if depth == 0:
                return i
            i += len(close_token)
            continue
        if tag == "" and jsx.startswith("<>", i):
            depth += 1
            i += 2
            continue
        if open_pat and open_pat.match(jsx, i):
            te, sc = _find_jsx_open_tag_end(jsx, i + 1 + len(tag))
            if te != -1:
                if not sc:
                    depth += 1
                i = te + 1
                continue
        i += 1
    return -1


def _find_return_jsx(func_body: str) -> Optional[Tuple[str, int]]:
    """Locate the primary JSX return expression inside a React component body."""
    m = re.search(r"\breturn\s*\(\s*(<)", func_body)
    if m:
        open_p = func_body.find("(", m.start())
        end_p = find_balanced(func_body, open_p, "(", ")")
        if end_p != -1:
            return func_body[open_p + 1 : end_p].strip(), open_p + 1
    m2 = re.search(r"\breturn\s+(<[A-Za-z>])", func_body)
    if m2:
        return func_body[m2.start(1) :].strip(), m2.start(1)
    # Arrow function implicit return starting directly with <
    stripped = func_body.lstrip()
    if stripped.startswith("<"):
        return stripped, len(func_body) - len(stripped)
    return None


class ReactAdapter(BaseAdapter):
    """Static React (web JSX/TSX) layout & styling adapter."""

    framework = "react"
    extensions = (".tsx", ".jsx")

    def detect(self, root: Path, all_files: List[Path]) -> bool:
        pkg = root / "package.json"
        if pkg.exists():
            try:
                txt = pkg.read_text(encoding="utf-8", errors="ignore")
                if '"react-native"' in txt and '"react-dom"' not in txt and '"next"' not in txt:
                    return False
                if '"react"' in txt or '"react-dom"' in txt or '"next"' in txt:
                    return True
            except OSError:
                pass
        for p in all_files:
            if p.suffix.lower() in self.extensions:
                try:
                    head = p.read_text(encoding="utf-8", errors="ignore")[:2500]
                except OSError:
                    continue
                if "react-native" not in head and ("from 'react'" in head or 'from "react"' in head or "<div" in head or "<section" in head):
                    return True
        return False

    def discover_sources(self, root: Path, all_files: List[Path]) -> List[Path]:
        out: List[Path] = []
        for p in all_files:
            if p.suffix.lower() not in self.extensions:
                continue
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:1500]
            except OSError:
                continue
            if "from 'react-native'" in head or 'from "react-native"' in head:
                continue
            out.append(p)
        return out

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

        found_any = False
        for m in COMPONENT_DECL_RE.finditer(content):
            cname = m.group(1) or m.group(2)
            if not cname:
                continue
            opener_pos = m.end() - 1
            open_ch = content[opener_pos]
            close_ch = "}" if open_ch == "{" else ")"
            end_pos = find_balanced(content, opener_pos, open_ch, close_ch)
            if end_pos == -1:
                continue
            body = content[opener_pos + 1 : end_pos]
            ret = _find_return_jsx(body)
            if not ret:
                continue
            jsx_src, rel_off = ret
            base_line = line_number(content, opener_pos + 1 + rel_off)
            ast_nodes = extract_jsx_tree(jsx_src, base_line=base_line)
            if not ast_nodes:
                continue

            found_any = True
            variants: List[Dict[str, Any]] = []
            unsupported: List[Dict[str, Any]] = []
            deps: Set[str] = set()
            counter = [0]

            ir_children = [
                n for n in (
                    self._ast_to_ir(a, file_rel, lookup, asset_index, variants, unsupported, deps, counter)
                    for a in ast_nodes
                )
                if n is not None
            ]
            if not ir_children:
                continue

            root_node = ir_children[0] if len(ir_children) == 1 else make_node(
                f"{slugify(cname)}-root", "vstack", properties={"spacing": 12, "padding": 16}, children=ir_children, source={"file": file_rel, "line": base_line}
            )

            is_comp = "components" in [p.lower() for p in file_path.parts] or any(
                cname.endswith(s) for s in ("Button", "Card", "Header", "Footer", "Row", "Input", "Badge")
            )
            if is_comp:
                cid = slugify(cname)
                components[cid] = {
                    "id": cid,
                    "name": cname,
                    "framework": self.framework,
                    "source": file_rel,
                    "dependencies": sorted(deps),
                    "layout": root_node,
                }
                if "components" in [p.lower() for p in file_path.parts]:
                    continue

            disp = label(cname)
            scr_group = "" if (not parent_group or parent_group.lower() == disp.lower()) else parent_group
            scr_id = slugify(f"{scr_group}.{disp}" if scr_group else disp)
            all_variants = [{"id": "default", "name": "Default", "source": "extracted", "layout": root_node}] + variants
            conf = "medium" if unsupported else "high"
            reasons = [f"{len(unsupported)} unresolved custom React component(s)"] if unsupported else []

            sc = self.build_valid_screen({
                "id": scr_id,
                "name": disp,
                "group": scr_group,
                "framework": self.framework,
                "source": file_rel,
                "confidence": conf,
                "confidenceReasons": reasons,
                "dependencies": sorted(deps),
                "layout": root_node,
                "variants": all_variants,
                "unsupported": unsupported,
                "frameworkMeta": {"component": cname},
            })
            if sc:
                screens.append(sc)

        return screens, components

    def _resolve_inline_text(
        self,
        ast_children: List[Dict[str, Any]],
        file_rel: str,
        lookup: TextCatalogLookup,
    ) -> Tuple[Optional[str], Optional[str]]:
        for ch in ast_children:
            if "expr" in ch:
                m = I18N_CALL_RE.search(ch["expr"])
                if m:
                    key = m.group(1) or m.group(2)
                    ref = lookup.resolve(key=key, file_rel=file_rel) or key
                    return ref, key
            if "text" in ch:
                t = ch["text"]
                ref = lookup.resolve(text=t, file_rel=file_rel)
                return ref, t
        return None, None

    def _ast_to_ir(
        self,
        ast: Dict[str, Any],
        file_rel: str,
        lookup: TextCatalogLookup,
        asset_index: Dict[str, str],
        variants: List[Dict[str, Any]],
        unsupported: List[Dict[str, Any]],
        deps: Set[str],
        counter: List[int],
    ) -> Optional[Dict[str, Any]]:
        counter[0] += 1
        nid = f"react-{counter[0]}"
        line = ast.get("line", 1)
        src = {"file": file_rel, "line": line}

        # Expression node: check i18n call or conditional JSX (cond ? <A/> : <B/> or cond && <A/>)
        if "expr" in ast:
            expr = ast["expr"]
            m_i18n = I18N_CALL_RE.search(expr)
            if m_i18n:
                key = m_i18n.group(1) or m_i18n.group(2)
                ref = lookup.resolve(key=key, file_rel=file_rel) or key
                return make_node(nid, "text", text_ref=ref, source=src)
            if "&&" in expr and "<" in expr:
                cond, rhs = expr.split("&&", 1)
                sub = extract_jsx_tree(rhs.strip().strip("()"), base_line=line)
                sub_ir = [
                    x for x in (self._ast_to_ir(s, file_rel, lookup, asset_index, variants, unsupported, deps, counter) for s in sub)
                    if x is not None
                ]
                if sub_ir:
                    vname = label(re.sub(r"[^a-zA-Z0-9]+", " ", cond))[:28] or "Conditional State"
                    variants.append({
                        "id": slugify(vname),
                        "name": vname,
                        "source": "inferred",
                        "condition": cond.strip()[:100],
                        "layout": sub_ir[0] if len(sub_ir) == 1 else make_node(f"{nid}-var", "vstack", children=sub_ir),
                    })
                return None
            if "?" in expr and ":" in expr and "<" in expr:
                cond_part, rest = expr.split("?", 1)
                branches = rest.split(":", 1)
                a_ir = [
                    x for x in (self._ast_to_ir(s, file_rel, lookup, asset_index, variants, unsupported, deps, counter) for s in extract_jsx_tree(branches[0].strip().strip("()"), line))
                    if x is not None
                ]
                b_ir = [
                    x for x in (self._ast_to_ir(s, file_rel, lookup, asset_index, variants, unsupported, deps, counter) for s in extract_jsx_tree(branches[1].strip().strip("()"), line))
                    if x is not None
                ]
                if b_ir:
                    vname = f"Alt ({cond_part.strip()[:22]})"
                    variants.append({
                        "id": slugify(vname),
                        "name": vname,
                        "source": "inferred",
                        "condition": cond_part.strip()[:100],
                        "layout": b_ir[0] if len(b_ir) == 1 else make_node(f"{nid}-alt", "vstack", children=b_ir),
                    })
                return a_ir[0] if a_ir else None
            return None

        if "text" in ast:
            txt = ast["text"]
            ref = lookup.resolve(text=txt, file_rel=file_rel)
            return make_node(nid, "text", text_ref=ref, source=src, synthetic_text=None if ref else txt)

        tag = ast.get("tag", "div")
        attrs = ast.get("attrs") or {}
        children_ast = ast.get("children") or []
        props: Dict[str, Any] = {}
        layout_hint: Optional[str] = None

        if "className" in attrs:
            layout_hint, tw_props = parse_tailwind_classes(attrs["className"].strip("{}'\""))
            props.update(tw_props)
        if "style" in attrs:
            props.update(parse_inline_style_object(attrs["style"]))

        # FormatJS <FormattedMessage id="..." />
        if tag == "FormattedMessage" and "id" in attrs:
            key = attrs["id"].strip("{}'\"")
            ref = lookup.resolve(key=key, file_rel=file_rel) or key
            return make_node(nid, "text", text_ref=ref, properties=props, source=src)

        low = tag.lower()
        if low in ("h1", "h2", "h3", "h4", "h5", "h6"):
            tref, raw = self._resolve_inline_text(children_ast, file_rel, lookup)
            props["level"] = int(low[1])
            return make_node(nid, "heading", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else raw)

        if low in ("p", "span", "label", "small", "strong"):
            tref, raw = self._resolve_inline_text(children_ast, file_rel, lookup)
            if tref or raw:
                return make_node(nid, "text", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else raw)

        if low in ("button", "a"):
            tref, raw = self._resolve_inline_text(children_ast, file_rel, lookup)
            props.setdefault("style", "link" if low == "a" else "primary")
            return make_node(nid, "button", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else (raw or "Button"))

        if low == "input":
            itype = attrs.get("type", "text").strip("'\"")
            if itype == "checkbox":
                tref = lookup.resolve(text=attrs.get("aria-label"), file_rel=file_rel)
                return make_node(nid, "toggle", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else attrs.get("aria-label", "Option"))
            ph = attrs.get("placeholder", "").strip("{}'\"")
            m_i18n = I18N_CALL_RE.search(ph)
            if m_i18n:
                key = m_i18n.group(1) or m_i18n.group(2)
                tref = lookup.resolve(key=key, file_rel=file_rel) or key
            else:
                tref = lookup.resolve(text=ph, file_rel=file_rel)
            return make_node(nid, "input", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else (ph or "Input"))

        if low == "textarea":
            ph = attrs.get("placeholder", "").strip("{}'\"")
            tref = lookup.resolve(text=ph, file_rel=file_rel)
            return make_node(nid, "textarea", text_ref=tref, properties=props, source=src, synthetic_text=None if tref else (ph or "Text area"))

        if low == "select":
            return make_node(nid, "picker", properties=props, source=src, synthetic_text=attrs.get("aria-label") or "Select option")

        if low == "img":
            src_attr = attrs.get("src", "").strip("{}'\"")
            asset = self.resolve_asset(src_attr, asset_index)
            if asset:
                props["assetPath"] = asset
            props["alt"] = attrs.get("alt", "Image")
            return make_node(nid, "image", properties=props, source=src)

        if low == "hr":
            return make_node(nid, "divider", source=src)

        # Container elements
        ir_children = [
            x for x in (self._ast_to_ir(c, file_rel, lookup, asset_index, variants, unsupported, deps, counter) for c in children_ast)
            if x is not None
        ]

        if low in ("nav", "header"):
            return make_node(nid, "navigation", properties=props, children=ir_children, source=src)
        if low == "form":
            return make_node(nid, "form", properties=props, children=ir_children, source=src)
        if low in ("section", "article"):
            return make_node(nid, "section", properties=props, children=ir_children, source=src)
        if low in ("ul", "ol"):
            return make_node(nid, "list", properties=props, children=ir_children, source=src)
        if low == "dialog":
            return make_node(nid, "dialog", properties=props, children=ir_children, source=src)
        if low == "table":
            return make_node(nid, "table", properties=props, children=ir_children, source=src)

        # Custom React component (PascalCase)
        if tag[0].isupper() and tag != "Fragment":
            cid = slugify(tag)
            deps.add(cid)
            if ir_children:
                return make_node(nid, "card", properties=props, children=ir_children, source=src)
            return make_node(nid, "component_ref", component_ref=cid, properties={"name": tag, **props}, source=src, confidence="medium")

        container_type = layout_hint or ("hstack" if props.get("direction") == "row" else "vstack")
        if not ir_children:
            return None
        return make_node(nid, container_type, properties=props, children=ir_children, source=src)
