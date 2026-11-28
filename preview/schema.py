"""Framework-independent intermediate layout schema, validation and sanitization."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from . import SCHEMA_VERSION

MAX_LAYOUT_DEPTH = 24
MAX_NODES_PER_SCREEN = 1500
MAX_STRING_LEN = 2000
MAX_VARIANTS_PER_SCREEN = 24

VALID_NODE_TYPES = frozenset({
    "vstack",
    "hstack",
    "zstack",
    "grid",
    "heading",
    "text",
    "button",
    "toggle",
    "input",
    "textarea",
    "picker",
    "menu",
    "slider",
    "stepper",
    "section",
    "list",
    "form",
    "navigation",
    "tabs",
    "scroll",
    "chart",
    "image",
    "icon",
    "spacer",
    "divider",
    "progress",
    "gauge",
    "sheet",
    "alert",
    "dialog",
    "toolbar",
    "card",
    "table",
    "badge",
    "component_ref",
    "unsupported",
})

VALID_CONFIDENCE = frozenset({"high", "medium", "low"})
VALID_VARIANT_SOURCES = frozenset({"extracted", "inferred", "manual", "agent"})

ALLOWED_STYLE_KEYS = frozenset({
    "spacing",
    "padding",
    "paddingTop",
    "paddingRight",
    "paddingBottom",
    "paddingLeft",
    "margin",
    "marginTop",
    "marginRight",
    "marginBottom",
    "marginLeft",
    "alignment",
    "justify",
    "direction",
    "columns",
    "color",
    "backgroundColor",
    "accentColor",
    "borderColor",
    "borderWidth",
    "borderRadius",
    "shadow",
    "fontSize",
    "fontWeight",
    "fontStyle",
    "textAlign",
    "lineLimit",
    "truncationMode",
    "minimumScaleFactor",
    "width",
    "height",
    "minWidth",
    "maxWidth",
    "minHeight",
    "maxHeight",
    "flex",
    "alignSelf",
    "controlSize",
    "opacity",
    "style",
    "variant",
    "name",
    "icon",
    "assetPath",
    "alt",
    "placeholder",
    "checked",
    "value",
    "min",
    "max",
    "level",
    "chartKind",
    "label",
    "tabItems",
    "rows",
    "headers",
    "role",
    "title",
    "synthetic",
    "reason",
    "originalComponent",
    "constraintType",
})

UNSAFE_CSS_PATTERN = re.compile(
    r"(?:url\s*\(|@import|expression\s*\(|javascript:|vbscript:|data:|behavior\s*:|-moz-binding|<[^>]*>|\\0|/\*)",
    re.IGNORECASE,
)

SAFE_COLOR_PATTERN = re.compile(
    r"^(?:#[0-9a-fA-F]{3,8}|rgba?\(\s*[\d.,\s%]+\)|hsla?\(\s*[\d.,\s%deg]+\)|var\(--[a-zA-Z0-9_-]+\)|transparent|inherit|currentColor|[a-zA-Z]{3,24})$"
)

SAFE_DIMENSION_PATTERN = re.compile(
    r"^(?:auto|fit-content|max-content|min-content|full|\d+(?:\.\d+)?(?:px|%|em|rem|vh|vw)?)$"
)

SAFE_ALIGNMENT_VALUES = frozenset({
    "leading",
    "trailing",
    "center",
    "top",
    "bottom",
    "start",
    "end",
    "left",
    "right",
    "stretch",
    "baseline",
    "space-between",
    "space-around",
    "space-evenly",
    "fill",
})

SAFE_ASSET_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico"})


def sanitize_scalar_text(value: Any, max_len: int = MAX_STRING_LEN) -> str:
    """Coerce a scalar to bounded plain string with control chars stripped."""
    if value is None:
        return ""
    s = str(value)
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", s)
    if len(s) > max_len:
        return s[:max_len]
    return s


def sanitize_asset_path(value: Any) -> Optional[str]:
    """Allow only safe relative asset paths with known image extensions."""
    if not isinstance(value, str):
        return None
    raw = value.strip().replace("\\", "/")
    if not raw or raw.startswith("/") or "://" in raw or raw.startswith("data:"):
        return None
    parts = [p for p in raw.split("/") if p]
    if not parts or any(p in (".", "..") or "\x00" in p for p in parts):
        return None
    lower = parts[-1].lower()
    if not any(lower.endswith(ext) for ext in SAFE_ASSET_EXTS):
        return None
    return "/".join(parts)


def sanitize_css_value(key: str, value: Any) -> Any:
    """Validate and sanitize a single property value to prevent CSS/XSS injection."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if key == "opacity":
            return max(0.0, min(1.0, float(value)))
        if key in ("lineLimit", "columns", "level"):
            return max(1, min(100, int(value)))
        if key == "fontWeight":
            return max(100, min(900, int(value)))
        return max(-2000.0, min(10000.0, value))
    if isinstance(value, list):
        if key in ("tabItems", "headers"):
            return [sanitize_scalar_text(x, 120) for x in value[:12]]
        if key == "rows":
            return [
                [sanitize_scalar_text(cell, 160) for cell in row[:12]]
                if isinstance(row, list)
                else [sanitize_scalar_text(row, 160)]
                for row in value[:20]
            ]
        return None
    if not isinstance(value, str):
        return None

    clean = sanitize_scalar_text(value, 240).strip()
    if not clean:
        return None
    if key == "assetPath":
        return sanitize_asset_path(clean)
    if key in ("name", "icon", "alt", "placeholder", "label", "title", "reason", "originalComponent", "style", "variant", "chartKind", "role", "truncationMode", "constraintType"):
        return clean
    if UNSAFE_CSS_PATTERN.search(clean):
        return None
    if key in ("color", "backgroundColor", "accentColor", "borderColor"):
        return clean if SAFE_COLOR_PATTERN.match(clean) else None
    if key in ("width", "height", "minWidth", "maxWidth", "minHeight", "maxHeight", "spacing", "padding", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "margin", "marginTop", "marginRight", "marginBottom", "marginLeft", "borderRadius", "borderWidth", "fontSize"):
        if SAFE_DIMENSION_PATTERN.match(clean) or clean.startswith("var(--"):
            return clean
        return None
    if key in ("alignment", "justify", "textAlign"):
        return clean.lower() if clean.lower() in SAFE_ALIGNMENT_VALUES else None
    if key == "fontWeight":
        allowed_weights = {"thin", "ultralight", "light", "regular", "normal", "medium", "semibold", "bold", "heavy", "black", "100", "200", "300", "400", "500", "600", "700", "800", "900"}
        return clean.lower() if clean.lower() in allowed_weights else None
    if key == "fontStyle":
        return clean.lower() if clean.lower() in {"normal", "italic"} else None
    if key == "alignSelf":
        return clean.lower() if clean.lower() in SAFE_ALIGNMENT_VALUES else None
    if key == "controlSize":
        return clean.lower() if clean.lower() in {"mini", "small", "regular", "large", "extralarge"} else None
    if key == "direction":
        return clean.lower() if clean.lower() in {"row", "column", "horizontal", "vertical"} else None
    if key == "shadow":
        if clean.lower() in {"none", "sm", "md", "lg", "subtle", "card", "elevated"}:
            return clean.lower()
        return None
    return clean if len(clean) <= 80 else None


def sanitize_properties(props: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Return a new sanitized copy of layout node properties."""
    if not isinstance(props, dict):
        return {}
    out: Dict[str, Any] = {}
    for k, v in props.items():
        if k not in ALLOWED_STYLE_KEYS:
            continue
        cleaned = sanitize_css_value(k, v)
        if cleaned is not None:
            out[k] = cleaned
    return out


def make_node(
    node_id: str,
    node_type: str,
    *,
    text_ref: Optional[str] = None,
    label_ref: Optional[str] = None,
    placeholder_ref: Optional[str] = None,
    component_ref: Optional[str] = None,
    properties: Optional[Dict[str, Any]] = None,
    children: Optional[List[Dict[str, Any]]] = None,
    source: Optional[Dict[str, Any]] = None,
    confidence: str = "high",
    synthetic_text: Optional[str] = None,
) -> Dict[str, Any]:
    """Construct a schema-compliant layout node without mutating inputs."""
    ntype = node_type if node_type in VALID_NODE_TYPES else "unsupported"
    node: Dict[str, Any] = {
        "id": sanitize_scalar_text(node_id, 120) or "node",
        "type": ntype,
        "properties": sanitize_properties(properties),
        "confidence": confidence if confidence in VALID_CONFIDENCE else "medium",
    }
    if text_ref:
        node["textRef"] = sanitize_scalar_text(text_ref, 240)
    if label_ref:
        node["labelRef"] = sanitize_scalar_text(label_ref, 240)
    if placeholder_ref:
        node["placeholderRef"] = sanitize_scalar_text(placeholder_ref, 240)
    if component_ref:
        node["componentRef"] = sanitize_scalar_text(component_ref, 160)
    if synthetic_text is not None:
        node["syntheticText"] = sanitize_scalar_text(synthetic_text, 240)
    if isinstance(source, dict):
        src: Dict[str, Any] = {}
        if source.get("file"):
            src["file"] = sanitize_scalar_text(source["file"], 300)
        if isinstance(source.get("line"), int) and source["line"] >= 1:
            src["line"] = source["line"]
        if src:
            node["source"] = src
    if children:
        node["children"] = list(children)
    return node


def validate_node(
    node: Any,
    *,
    depth: int = 0,
    counter: Optional[List[int]] = None,
    errors: Optional[List[str]] = None,
) -> Optional[Dict[str, Any]]:
    """Validate and sanitize a layout node tree, enforcing depth & node limits."""
    if counter is None:
        counter = [0]
    if errors is None:
        errors = []
    if not isinstance(node, dict):
        errors.append("Layout node must be an object")
        return None
    if depth > MAX_LAYOUT_DEPTH:
        errors.append(f"Layout exceeded maximum nesting depth ({MAX_LAYOUT_DEPTH})")
        return make_node(
            f"depth-limit-{counter[0]}",
            "unsupported",
            properties={"reason": "Maximum nesting depth exceeded"},
            confidence="low",
        )
    counter[0] += 1
    if counter[0] > MAX_NODES_PER_SCREEN:
        errors.append(f"Layout exceeded maximum node limit ({MAX_NODES_PER_SCREEN})")
        return None

    raw_type = node.get("type", "unsupported")
    node_type = raw_type if raw_type in VALID_NODE_TYPES else "unsupported"
    if raw_type not in VALID_NODE_TYPES:
        errors.append(f"Unknown node type '{raw_type}', degraded to unsupported")

    props = sanitize_properties(node.get("properties"))
    if raw_type not in VALID_NODE_TYPES and "originalComponent" not in props:
        props["originalComponent"] = sanitize_scalar_text(raw_type, 80)

    clean_children: List[Dict[str, Any]] = []
    raw_children = node.get("children")
    if isinstance(raw_children, list):
        for child in raw_children:
            if counter[0] >= MAX_NODES_PER_SCREEN:
                errors.append("Truncated remaining children due to node limit")
                break
            validated = validate_node(child, depth=depth + 1, counter=counter, errors=errors)
            if validated is not None:
                clean_children.append(validated)

    return make_node(
        node.get("id", f"node-{counter[0]}"),
        node_type,
        text_ref=node.get("textRef"),
        label_ref=node.get("labelRef"),
        placeholder_ref=node.get("placeholderRef"),
        component_ref=node.get("componentRef"),
        properties=props,
        children=clean_children if clean_children else None,
        source=node.get("source"),
        confidence=node.get("confidence", "medium"),
        synthetic_text=node.get("syntheticText"),
    )


def validate_screen_layout(screen: Any) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    """Validate and sanitize a single screen layout definition."""
    errors: List[str] = []
    if not isinstance(screen, dict):
        return None, ["Screen definition must be an object"]

    screen_id = sanitize_scalar_text(screen.get("id"), 160)
    if not screen_id:
        return None, ["Screen definition missing 'id'"]

    name = sanitize_scalar_text(screen.get("name") or screen_id, 160)
    framework = sanitize_scalar_text(screen.get("framework") or "generic", 40).lower()
    source = sanitize_scalar_text(screen.get("source") or "", 300)
    confidence = screen.get("confidence", "medium")
    if confidence not in VALID_CONFIDENCE:
        confidence = "medium"

    raw_layout = screen.get("layout")
    clean_layout = validate_node(raw_layout, errors=errors) if raw_layout else None
    if clean_layout is None:
        clean_layout = make_node(f"{screen_id}-root", "vstack", properties={"spacing": 12, "padding": 16}, confidence="low")

    variants_out: List[Dict[str, Any]] = []
    raw_variants = screen.get("variants")
    if isinstance(raw_variants, list):
        for idx, var in enumerate(raw_variants[:MAX_VARIANTS_PER_SCREEN]):
            if not isinstance(var, dict):
                continue
            vid = sanitize_scalar_text(var.get("id") or f"variant-{idx}", 80)
            vname = sanitize_scalar_text(var.get("name") or vid.title(), 120)
            vsrc = var.get("source", "extracted")
            if vsrc not in VALID_VARIANT_SOURCES:
                vsrc = "inferred"
            vlayout = validate_node(var.get("layout"), errors=errors) if var.get("layout") else clean_layout
            if vlayout is None:
                continue
            vobj: Dict[str, Any] = {
                "id": vid,
                "name": vname,
                "source": vsrc,
                "layout": vlayout,
            }
            if var.get("condition"):
                vobj["condition"] = sanitize_scalar_text(var["condition"], 160)
            variants_out.append(vobj)

    if not variants_out:
        variants_out.append({
            "id": "default",
            "name": "Default",
            "source": "manual" if screen.get("manual") else "extracted",
            "layout": clean_layout,
        })

    unsupported_out: List[Dict[str, Any]] = []
    if isinstance(screen.get("unsupported"), list):
        for u in screen["unsupported"][:100]:
            if isinstance(u, dict):
                unsupported_out.append({
                    "name": sanitize_scalar_text(u.get("name", "Unknown"), 100),
                    "line": u["line"] if isinstance(u.get("line"), int) else None,
                    "reason": sanitize_scalar_text(u.get("reason", "Unsupported component"), 200),
                })

    raw_metrics = screen.get("screenMetrics")
    screen_metrics: Optional[Dict[str, Any]] = None
    if isinstance(raw_metrics, dict):
        mw = raw_metrics.get("width")
        mh = raw_metrics.get("height")
        if isinstance(mw, (int, float)) and isinstance(mh, (int, float)) and 120 <= mw <= 3840 and 120 <= mh <= 3840:
            screen_metrics = {
                "width": int(round(mw)),
                "height": int(round(mh)),
                "aspectRatio": sanitize_scalar_text(raw_metrics.get("aspectRatio") or f"{int(round(mw))}:{int(round(mh))}", 24),
                "platform": sanitize_scalar_text(raw_metrics.get("platform") or framework, 32),
            }

    clean_screen: Dict[str, Any] = {
        "id": screen_id,
        "name": name,
        "group": sanitize_scalar_text(screen.get("group") or "", 120),
        "framework": framework,
        "source": source,
        "confidence": confidence,
        "confidenceReasons": [sanitize_scalar_text(r, 200) for r in (screen.get("confidenceReasons") or [])[:20]],
        "manual": bool(screen.get("manual", False)),
        "dependencies": [sanitize_scalar_text(d, 160) for d in (screen.get("dependencies") or [])[:100]],
        "layout": clean_layout,
        "variants": variants_out,
        "unsupported": unsupported_out,
        "frameworkMeta": screen.get("frameworkMeta") if isinstance(screen.get("frameworkMeta"), dict) else {},
    }
    if screen_metrics:
        clean_screen["screenMetrics"] = screen_metrics
    return clean_screen, errors


def validate_layouts_document(doc: Any) -> Tuple[Dict[str, Any], List[str]]:
    """Validate a complete layouts.json document."""
    errors: List[str] = []
    if not isinstance(doc, dict):
        return {"schemaVersion": SCHEMA_VERSION, "screens": []}, ["Layouts document must be an object"]
    version = doc.get("schemaVersion", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        errors.append(f"Unsupported schemaVersion {version}; expected {SCHEMA_VERSION}")
    screens_out: List[Dict[str, Any]] = []
    for raw in doc.get("screens", []):
        clean, errs = validate_screen_layout(raw)
        errors.extend(errs)
        if clean is not None:
            screens_out.append(clean)
    return {"schemaVersion": SCHEMA_VERSION, "screens": screens_out}, errors
