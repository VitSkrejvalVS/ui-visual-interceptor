"""Normalized design token extraction across SwiftUI, CSS, Tailwind, React Native and Flutter."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .schema import sanitize_css_value

DEFAULT_TOKENS: Dict[str, Any] = {
    "source": "default",
    "colors": {
        "primary": "#243B58",
        "secondary": "#526174",
        "background": "#F6F7F9",
        "surface": "#FFFFFF",
        "text": "#1C2026",
        "muted": "#667080",
        "border": "#DCE1E8",
        "accent": "#2563EB",
        "destructive": "#DC2626",
        "success": "#16A34A",
    },
    "darkColors": {
        "primary": "#60A5FA",
        "secondary": "#94A3B8",
        "background": "#111418",
        "surface": "#1C2128",
        "text": "#F1F5F9",
        "muted": "#94A3B8",
        "border": "#2E3744",
        "accent": "#60A5FA",
        "destructive": "#F87171",
        "success": "#4ADE80",
    },
    "typography": {
        "largeTitle": {"size": 32, "weight": 700},
        "title": {"size": 24, "weight": 700},
        "heading": {"size": 20, "weight": 600},
        "subheadline": {"size": 15, "weight": 500},
        "body": {"size": 16, "weight": 400},
        "caption": {"size": 12, "weight": 400},
    },
    "spacing": {
        "xs": 4,
        "small": 8,
        "medium": 16,
        "large": 24,
        "xl": 32,
    },
    "radius": {
        "small": 6,
        "medium": 12,
        "large": 20,
        "pill": 999,
    },
    "namedColors": {},
    "namedDarkColors": {},
}

CSS_VAR_RE = re.compile(r"--([a-zA-Z0-9_-]+)\s*:\s*([^;{}]+);")
SWIFT_HEX_COLOR_RE = re.compile(
    r"(?:static\s+)?(?:let|var)\s+([A-Za-z0-9_]+)\s*(?::\s*Color)?\s*=\s*Color\s*\([^)]*(?:hex\s*:\s*[\"']?(#[0-9a-fA-F]{6,8}|0x[0-9a-fA-F]{6,8})[\"']?|red\s*:\s*([\d.]+)\s*,\s*green\s*:\s*([\d.]+)\s*,\s*blue\s*:\s*([\d.]+))",
)
SWIFT_NUMERIC_TOKEN_RE = re.compile(
    r"(?:static\s+)?(?:let|var)\s+([A-Za-z0-9_]+)\s*(?::\s*(?:CGFloat|Double|Int))?\s*=\s*(\d+(?:\.\d+)?)\b"
)
FLUTTER_HEX_RE = re.compile(r"Color\s*\(\s*0x([0-9a-fA-F]{8})\s*\)")
FLUTTER_NAMED_COLOR_RE = re.compile(
    r"(?:primaryColor|scaffoldBackgroundColor|canvasColor|cardColor|primary|secondary|surface|background|error)\s*:\s*(?:const\s+)?Color\s*\(\s*0x([0-9a-fA-F]{8})\s*\)"
)


def _rgba_component(val: Any) -> int:
    try:
        s = str(val).strip()
        if s.startswith("0x") or s.startswith("0X"):
            return max(0, min(255, int(s, 16)))
        f = float(s)
        if f <= 1.0 and "." in s:
            return max(0, min(255, round(f * 255)))
        return max(0, min(255, round(f)))
    except ValueError:
        return 0


def _xcassets_color_to_hex(color_obj: Dict[str, Any]) -> Optional[str]:
    comps = color_obj.get("color", {}).get("components")
    if not isinstance(comps, dict):
        return None
    r = _rgba_component(comps.get("red", 0))
    g = _rgba_component(comps.get("green", 0))
    b = _rgba_component(comps.get("blue", 0))
    return f"#{r:02X}{g:02X}{b:02X}"


def _argb_hex_to_css(hex8: str) -> str:
    """Convert Flutter AARRGGBB 8-digit hex to #RRGGBB or rgba()."""
    a = int(hex8[0:2], 16)
    r = int(hex8[2:4], 16)
    g = int(hex8[4:6], 16)
    b = int(hex8[6:8], 16)
    if a == 255:
        return f"#{r:02X}{g:02X}{b:02X}"
    return f"rgba({r}, {g}, {b}, {round(a / 255.0, 2)})"


def _map_semantic_color(name: str, hex_val: str, target_colors: Dict[str, str], named_colors: Dict[str, str]) -> None:
    clean = sanitize_css_value("color", hex_val)
    if not clean:
        return
    lower = name.lower()
    named_colors[name] = clean
    named_colors[lower] = clean

    # Foreground/text-on-accent tokens must never overwrite accent/primary backgrounds
    if "accentforeground" in lower or "onprimary" in lower or "onaccent" in lower:
        target_colors["accentForeground"] = clean
        return
    if lower in ("accentcolor", "accent"):
        target_colors["accent"] = clean
        target_colors.setdefault("primary", clean)
        if target_colors.get("primary") == DEFAULT_TOKENS["colors"]["primary"] or "tint" in target_colors:
            target_colors["primary"] = clean
        return
    if any(k in lower for k in ("primary", "brand")):
        target_colors["primary"] = clean
    elif "tint" in lower:
        target_colors["tint"] = clean
    elif "accent" in lower:
        target_colors["accent"] = clean
    elif "secondary" in lower:
        target_colors["secondary"] = clean
    elif "muted" in lower:
        target_colors["muted"] = clean
    elif any(k in lower for k in ("surface", "card", "elevated")):
        target_colors["surface"] = clean
    elif any(k in lower for k in ("background", "canvas", "bg")):
        target_colors["background"] = clean
    elif any(k in lower for k in ("danger", "error", "destructive", "incorrect")):
        target_colors["destructive"] = clean
    elif any(k in lower for k in ("success", "correct")):
        target_colors["success"] = clean
    elif lower in ("selection", "tint") or ("tint" in lower and "border" not in lower):
        target_colors["tint"] = clean
    elif (any(k in lower for k in ("border", "divider", "stroke", "separator")) and not lower.startswith("map") and "selection" not in lower):
        target_colors["border"] = clean
    elif any(k in lower for k in ("foreground", "ink", "text")):
        target_colors["text"] = clean


def extract_xcassets_colors(root: Path, files: Iterable[Path]) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, str], Dict[str, str]]:
    """Extract Light and Dark colors from Apple .xcassets/*.colorset/Contents.json."""
    light_sem: Dict[str, str] = {}
    dark_sem: Dict[str, str] = {}
    light_named: Dict[str, str] = {}
    dark_named: Dict[str, str] = {}
    for p in files:
        if p.name != "Contents.json" or ".colorset" not in p.as_posix():
            continue
        colorset_name = p.parent.name.replace(".colorset", "")
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for entry in obj.get("colors", []):
            hex_val = _xcassets_color_to_hex(entry)
            if not hex_val:
                continue
            appearances = entry.get("appearances") or []
            is_dark = any(a.get("appearance") == "luminosity" and a.get("value") == "dark" for a in appearances)
            if is_dark:
                _map_semantic_color(colorset_name, hex_val, dark_sem, dark_named)
            else:
                _map_semantic_color(colorset_name, hex_val, light_sem, light_named)
    return light_sem, dark_sem, light_named, dark_named


def extract_css_tokens(content: str) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, int], Dict[str, int]]:
    """Extract CSS custom properties from stylesheets for light and dark modes."""
    light_colors: Dict[str, str] = {}
    dark_colors: Dict[str, str] = {}
    spacing: Dict[str, int] = {}
    radius: Dict[str, int] = {}

    dark_blocks = re.findall(
        r"(?:@media\s*\(\s*prefers-color-scheme\s*:\s*dark\s*\)|\[data-theme=['\"]dark['\"]\]|\.dark)\s*\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}",
        content,
        flags=re.IGNORECASE,
    )
    dark_text = "\n".join(dark_blocks)

    for var_name, raw_val in CSS_VAR_RE.findall(content):
        val = raw_val.strip()
        lower = var_name.lower()
        color = sanitize_css_value("color", val)
        if color and any(k in lower for k in ("color", "primary", "secondary", "bg", "background", "surface", "accent", "text", "border", "danger", "error", "brand")):
            _map_semantic_color(var_name, color, light_colors, {})
        num_m = re.match(r"^(\d+(?:\.\d+)?)px$", val)
        if num_m:
            n = int(round(float(num_m.group(1))))
            if "radius" in lower:
                if "sm" in lower:
                    radius["small"] = n
                elif "lg" in lower:
                    radius["large"] = n
                else:
                    radius["medium"] = n
            elif "space" in lower or "gap" in lower:
                if "sm" in lower:
                    spacing["small"] = n
                elif "lg" in lower:
                    spacing["large"] = n
                else:
                    spacing["medium"] = n

    for var_name, raw_val in CSS_VAR_RE.findall(dark_text):
        color = sanitize_css_value("color", raw_val.strip())
        if color:
            _map_semantic_color(var_name, color, dark_colors, {})

    return light_colors, dark_colors, spacing, radius


SWIFT_ADAPTIVE_HEX_RE = re.compile(
    r"(?:static\s+)?(?:let|var)\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*[A-Za-z_]*adaptive[A-Za-z_]*\s*\(\s*(?:light\s*:\s*)?0x([0-9a-fA-F]{6})\s*,\s*(?:dark\s*:\s*)?0x([0-9a-fA-F]{6})\s*\)"
)


def extract_swift_tokens(content: str) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, str], Dict[str, str], Dict[str, int], Dict[str, int]]:
    """Extract static Swift design constants (Theme / DesignTokens / Palette / Colors)."""
    colors: Dict[str, str] = {}
    dark_colors: Dict[str, str] = {}
    named: Dict[str, str] = {}
    dark_named: Dict[str, str] = {}
    spacing: Dict[str, int] = {}
    radius: Dict[str, int] = {}

    for m in SWIFT_ADAPTIVE_HEX_RE.finditer(content):
        name = m.group(1)
        light_hex = f"#{m.group(2).upper()}"
        dark_hex = f"#{m.group(3).upper()}"
        _map_semantic_color(name, light_hex, colors, named)
        _map_semantic_color(name, dark_hex, dark_colors, dark_named)

    for m in SWIFT_HEX_COLOR_RE.finditer(content):
        name = m.group(1)
        hex_raw = m.group(2)
        if hex_raw:
            hex_val = "#" + hex_raw[2:] if hex_raw.lower().startswith("0x") else hex_raw
        else:
            r = _rgba_component(m.group(3))
            g = _rgba_component(m.group(4))
            b = _rgba_component(m.group(5))
            hex_val = f"#{r:02X}{g:02X}{b:02X}"
        _map_semantic_color(name, hex_val, colors, named)

    if any(k in content for k in ("Spacing", "Radius", "DesignTokens", "Theme", "CornerRadius")):
        for name, num in SWIFT_NUMERIC_TOKEN_RE.findall(content):
            n = int(round(float(num)))
            lower = name.lower()
            if "radius" in lower or "corner" in lower:
                if "sm" in lower:
                    radius["small"] = n
                elif "lg" in lower:
                    radius["large"] = n
                else:
                    radius["medium"] = n
            elif "space" in lower or "padding" in lower or "gap" in lower:
                if "sm" in lower:
                    spacing["small"] = n
                elif "lg" in lower:
                    spacing["large"] = n
                else:
                    spacing["medium"] = n

    return colors, dark_colors, named, dark_named, spacing, radius


def extract_flutter_tokens(content: str) -> Dict[str, str]:
    """Extract static ThemeData color properties from Dart files."""
    colors: Dict[str, str] = {}
    if "ThemeData" not in content and "ColorScheme" not in content:
        return colors
    for m in re.finditer(
        r"\b(primaryColor|scaffoldBackgroundColor|canvasColor|cardColor|primary|secondary|surface|background|error)\s*:\s*(?:const\s+)?Color\s*\(\s*0x([0-9a-fA-F]{8})\s*\)",
        content,
    ):
        _map_semantic_color(m.group(1), _argb_hex_to_css(m.group(2)), colors, {})
    return colors


def extract_design_tokens(root: Path, all_files: List[Path]) -> Dict[str, Any]:
    """Extract and normalize design tokens across the project without executing code."""
    tokens: Dict[str, Any] = {
        "source": "default",
        "colors": dict(DEFAULT_TOKENS["colors"]),
        "darkColors": dict(DEFAULT_TOKENS["darkColors"]),
        "typography": {k: dict(v) for k, v in DEFAULT_TOKENS["typography"].items()},
        "spacing": dict(DEFAULT_TOKENS["spacing"]),
        "radius": dict(DEFAULT_TOKENS["radius"]),
        "namedColors": {},
        "namedDarkColors": {},
    }
    extracted_sources: List[str] = []

    # 1. Apple Asset Catalog colorsets
    xc_files = [p for p in all_files if p.name == "Contents.json" and ".colorset" in p.as_posix()]
    if xc_files:
        l_sem, d_sem, l_named, d_named = extract_xcassets_colors(root, xc_files)
        if l_sem or d_sem or l_named:
            tokens["colors"].update(l_sem)
            tokens["darkColors"].update(d_sem)
            tokens["namedColors"].update(l_named)
            tokens["namedDarkColors"].update(d_named)
            extracted_sources.append("xcassets")

    # 2. CSS, Swift, Dart, JS/TS theme files
    for p in all_files:
        suf = p.suffix.lower()
        if suf not in {".css", ".scss", ".swift", ".dart", ".ts", ".tsx", ".js", ".jsx", ".json"}:
            continue
        if suf == ".json" and "token" not in p.name.lower() and "theme" not in p.name.lower():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if len(text) > 500_000:
            continue

        if suf in {".css", ".scss"}:
            lc, dc, sp, rad = extract_css_tokens(text)
            if lc or dc or sp or rad:
                tokens["colors"].update(lc)
                tokens["darkColors"].update(dc)
                tokens["spacing"].update(sp)
                tokens["radius"].update(rad)
                extracted_sources.append(p.relative_to(root).as_posix())
        elif suf == ".swift":
            sc, sdc, sn, sdn, sp, rad = extract_swift_tokens(text)
            if sc or sdc or sn or sdn or sp or rad:
                tokens["colors"].update(sc)
                tokens["darkColors"].update(sdc)
                tokens["namedColors"].update(sn)
                tokens["namedDarkColors"].update(sdn)
                tokens["spacing"].update(sp)
                tokens["radius"].update(rad)
                extracted_sources.append(p.relative_to(root).as_posix())
        elif suf == ".dart":
            fc = extract_flutter_tokens(text)
            if fc:
                tokens["colors"].update(fc)
                extracted_sources.append(p.relative_to(root).as_posix())
        elif suf == ".json":
            try:
                obj = json.loads(text)
            except ValueError:
                continue
            if isinstance(obj, dict) and isinstance(obj.get("colors"), dict):
                for k, v in obj["colors"].items():
                    if isinstance(v, str):
                        _map_semantic_color(k, v, tokens["colors"], tokens["namedColors"])
                extracted_sources.append(p.relative_to(root).as_posix())

    if extracted_sources:
        tokens["source"] = "extracted"
        tokens["extractedFrom"] = sorted(set(extracted_sources))[:20]
    return tokens
