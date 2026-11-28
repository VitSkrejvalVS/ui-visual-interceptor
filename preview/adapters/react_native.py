"""Conservative static React Native adapter.

Zero npm dependencies; never executes JS/TS.
Supports View, SafeAreaView, ScrollView, FlatList, SectionList, Text, Pressable,
TouchableOpacity, Button, TextInput, Switch, Image, Modal, ActivityIndicator,
StyleSheet.create definitions, and i18next / FormatJS / JSON localization.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from screens import FEATURE_FOLDERS, label, slugify
from ..schema import make_node
from .base import BaseAdapter, TextCatalogLookup, find_balanced, line_number
from .react import (
    COMPONENT_DECL_RE,
    I18N_CALL_RE,
    _find_return_jsx,
    extract_jsx_tree,
    parse_inline_style_object,
)

STYLESHEET_RE = re.compile(r"StyleSheet\.create\s*\(\s*\{")


def extract_rn_stylesheets(content: str) -> Dict[str, Dict[str, Any]]:
    """Parse static StyleSheet.create({ name: { ... } }) blocks."""
    styles: Dict[str, Dict[str, Any]] = {}
    for m in STYLESHEET_RE.finditer(content):
        brace = m.end() - 1
        end = find_balanced(content, brace, "{", "}")
        if end == -1:
            continue
        inner = content[brace + 1 : end]
        i = 0
        n = len(inner)
        while i < n:
            nm = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*:\s*\{", inner[i:])
            if not nm:
                break
            style_name = nm.group(1)
            b_pos = i + nm.end() - 1
            b_end = find_balanced(inner, b_pos, "{", "}")
            if b_end == -1:
                break
            styles[style_name] = parse_inline_style_object(inner[b_pos + 1 : b_end])
            i = b_end + 1
    return styles


class ReactNativeAdapter(BaseAdapter):
    """Static React Native JSX/TSX layout adapter."""

    framework = "react-native"
    extensions = (".tsx", ".jsx", ".js", ".ts")

    def detect(self, root: Path, all_files: List[Path]) -> bool:
        pkg = root / "package.json"
        if pkg.exists():
            try:
                if '"react-native"' in pkg.read_text(encoding="utf-8", errors="ignore"):
                    return True
            except OSError:
                pass
        for p in all_files:
            if p.suffix.lower() in self.extensions:
                try:
                    head = p.read_text(encoding="utf-8", errors="ignore")[:2000]
                except OSError:
                    continue
                if "from 'react-native'" in head or 'from "react-native"' in head:
                    return True
        return False

    def discover_sources(self, root: Path, all_files: List[Path]) -> List[Path]:
        out: List[Path] = []
        for p in all_files:
            if p.suffix.lower() not in (".tsx", ".jsx", ".js"):
                continue
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:2500]
            except OSError:
                continue
            if "react-native" in head:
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
        sheet_styles = extract_rn_stylesheets(content)
        screens: List[Dict[str, Any]] = []
        components: Dict[str, Dict[str, Any]] = {}

        parent_group = ""
        for part in file_path.relative_to(root).parts[:-1]:
            if part.lower() in FEATURE_FOLDERS:
                parent_group = label(part)
                break

        for m in COMPONENT_DECL_RE.finditer(content):
            cname = m.group(1) or m.group(2)
            if not cname:
                continue
            opener = m.end() - 1
            end = find_balanced(content, opener, content[opener], "}" if content[opener] == "{" else ")")
            if end == -1:
                continue
            ret = _find_return_jsx(content[opener + 1 : end])
            if not ret:
                continue
            jsx_src, rel_off = ret
            base_line = line_number(content, opener + 1 + rel_off)
            ast_nodes = extract_jsx_tree(jsx_src, base_line)
            if not ast_nodes:
                continue

            variants: List[Dict[str, Any]] = []
            unsupported: List[Dict[str, Any]] = []
            deps: Set[str] = set()
            counter = [0]

            ir_children = [
                n for n in (
                    self._ast_to_ir(a, file_rel, sheet_styles, lookup, asset_index, variants, unsupported, deps, counter)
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
                cname.endswith(s) for s in ("Button", "Card", "Header", "Row", "Badge")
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
            sc = self.build_valid_screen({
                "id": scr_id,
                "name": disp,
                "group": scr_group,
                "framework": self.framework,
                "source": file_rel,
                "confidence": "medium" if unsupported else "high",
                "confidenceReasons": [f"{len(unsupported)} unresolved component(s)"] if unsupported else [],
                "dependencies": sorted(deps),
                "layout": root_node,
                "variants": all_variants,
                "unsupported": unsupported,
                "frameworkMeta": {"component": cname},
            })
            if sc:
                screens.append(sc)

        return screens, components

    def _resolve_style_attr(self, style_attr: str, sheet_styles: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        props: Dict[str, Any] = {}
        # Match styles.foo references (works for single style={styles.foo} and arrays style={[styles.a, styles.b]})
        for ref_name in re.findall(r"\bstyles\.([A-Za-z_][A-Za-z0-9_]*)", style_attr):
            if ref_name in sheet_styles:
                props.update(sheet_styles[ref_name])
        props.update(parse_inline_style_object(style_attr))
        return props

    def _extract_text(self, children_ast: List[Dict[str, Any]], file_rel: str, lookup: TextCatalogLookup) -> Tuple[Optional[str], Optional[str]]:
        for ch in children_ast:
            if "expr" in ch:
                m = I18N_CALL_RE.search(ch["expr"])
                if m:
                    key = m.group(1) or m.group(2)
                    return lookup.resolve(key=key, file_rel=file_rel) or key, key
            if "text" in ch:
                t = ch["text"]
                return lookup.resolve(text=t, file_rel=file_rel), t
        return None, None

    def _ast_to_ir(
        self,
        ast: Dict[str, Any],
        file_rel: str,
        sheet_styles: Dict[str, Dict[str, Any]],
        lookup: TextCatalogLookup,
        asset_index: Dict[str, str],
        variants: List[Dict[str, Any]],
        unsupported: List[Dict[str, Any]],
        deps: Set[str],
        counter: List[int],
    ) -> Optional[Dict[str, Any]]:
        counter[0] += 1
        nid = f"rn-{counter[0]}"
        line = ast.get("line", 1)
        src = {"file": file_rel, "line": line}

        if "expr" in ast:
            m = I18N_CALL_RE.search(ast["expr"])
            if m:
                key = m.group(1) or m.group(2)
                return make_node(nid, "text", text_ref=lookup.resolve(key=key, file_rel=file_rel) or key, source=src)
            return None
        if "text" in ast:
            t = ast["text"]
            ref = lookup.resolve(text=t, file_rel=file_rel)
            return make_node(nid, "text", text_ref=ref, source=src, synthetic_text=None if ref else t)

        tag = ast.get("tag", "View")
        attrs = ast.get("attrs") or {}
        children_ast = ast.get("children") or []
        props = self._resolve_style_attr(attrs.get("style", ""), sheet_styles)

        if tag == "Text":
            tref, raw = self._extract_text(children_ast, file_rel, lookup)
            if "numberOfLines" in attrs:
                nl = re.search(r"\d+", attrs["numberOfLines"])
                if nl:
                    props["lineLimit"] = int(nl.group(0))
            ntype = "heading" if isinstance(props.get("fontSize"), (int, float)) and props["fontSize"] >= 20 else "text"
            return make_node(nid, ntype, text_ref=tref, properties=props, source=src, synthetic_text=None if tref else raw)

        if tag in ("Pressable", "TouchableOpacity", "TouchableHighlight", "Button"):
            title_attr = attrs.get("title", "").strip("{}'\"")
            if title_attr:
                m_i18n = I18N_CALL_RE.search(title_attr)
                tref = (lookup.resolve(key=m_i18n.group(1) or m_i18n.group(2), file_rel=file_rel) or (m_i18n.group(1) or m_i18n.group(2))) if m_i18n else lookup.resolve(text=title_attr, file_rel=file_rel)
                return make_node(nid, "button", text_ref=tref, properties={"style": "primary", **props}, source=src, synthetic_text=None if tref else title_attr)
            ir_ch = [x for x in (self._ast_to_ir(c, file_rel, sheet_styles, lookup, asset_index, variants, unsupported, deps, counter) for c in children_ast) if x]
            # Flatten simple Pressable > Text into button with textRef
            if len(ir_ch) == 1 and ir_ch[0]["type"] in ("text", "heading"):
                return make_node(nid, "button", text_ref=ir_ch[0].get("textRef"), properties={"style": "primary", **props}, source=src, synthetic_text=ir_ch[0].get("syntheticText"))
            return make_node(nid, "button", properties={"style": "primary", **props}, children=ir_ch, source=src)

        if tag == "TextInput":
            ph = attrs.get("placeholder", "").strip("{}'\"")
            m_i18n = I18N_CALL_RE.search(ph)
            tref = (lookup.resolve(key=m_i18n.group(1) or m_i18n.group(2), file_rel=file_rel) or (m_i18n.group(1) or m_i18n.group(2))) if m_i18n else lookup.resolve(text=ph, file_rel=file_rel)
            ir_type = "textarea" if "multiline" in attrs else "input"
            return make_node(nid, ir_type, text_ref=tref, properties=props, source=src, synthetic_text=None if tref else (ph or "Enter text"))

        if tag == "Switch":
            return make_node(nid, "toggle", properties={"checked": True, **props}, source=src, synthetic_text="Switch")

        if tag == "Image":
            src_expr = attrs.get("source", "")
            req_m = re.search(r"require\s*\(\s*['\"]([^'\"]+)['\"]\s*\)", src_expr)
            asset = self.resolve_asset(req_m.group(1), asset_index) if req_m else None
            if asset:
                props["assetPath"] = asset
            props["alt"] = attrs.get("accessibilityLabel", "Image")
            return make_node(nid, "image", properties=props, source=src)

        if tag == "ActivityIndicator":
            return make_node(nid, "progress", properties=props, source=src)

        ir_ch = [x for x in (self._ast_to_ir(c, file_rel, sheet_styles, lookup, asset_index, variants, unsupported, deps, counter) for c in children_ast) if x]

        if tag == "Modal":
            sheet = make_node(nid, "sheet", properties=props, children=ir_ch, source=src)
            variants.append({"id": f"modal-{counter[0]}", "name": "Modal", "source": "extracted", "layout": sheet})
            return None
        if tag in ("FlatList", "SectionList"):
            return make_node(nid, "list", properties={"synthetic": True, **props}, children=ir_ch or [make_node(f"{nid}-row", "card", synthetic_text="List item")], source=src)
        if tag == "ScrollView":
            if "horizontal" in attrs:
                props["direction"] = "horizontal"
            return make_node(nid, "scroll", properties=props, children=ir_ch, source=src)
        if tag in ("View", "SafeAreaView", "Fragment"):
            ctype = "hstack" if props.get("direction") == "row" else "vstack"
            return make_node(nid, ctype, properties=props, children=ir_ch, source=src)

        cid = slugify(tag)
        deps.add(cid)
        return make_node(nid, "component_ref", component_ref=cid, properties={"name": tag, **props}, children=ir_ch or None, source=src, confidence="medium")
