# Changelog

All notable changes to **UI Interceptor** are documented in this file.

## [3.2.0] — Visual Context Editor (2026-11-28)

Rebranded from *UI Copy Editor* (`ui-copy-editor`) to **UI Interceptor** (`ui-interceptor`) while preserving full backward compatibility with v3.1 workflows, CLI arguments, and review data structures.

### Added — Stage 1: Visual Context Foundation
- Responsive **three-panel editor**: persistent nested Screen Navigator (left), Editable Texts (center), collapsible & resizable Visual Preview (right), plus narrow-viewport Editor/Preview tabs.
- **Bidirectional selection**: textbox focus highlights all matching preview occurrences and scrolls primary occurrence into view without stealing keyboard focus; preview click focuses the corresponding textbox without triggering app logic.
- **Live text preview**: debounced in-place DOM updates separating original, submitted, and unsubmitted draft states.
- **Intermediate layout representation (`schemaVersion: 1`)** with validation, depth/node limits, and CSS/asset sanitization (`preview/schema.py`).
- **Reusable zero-framework HTML/CSS/JS component renderer** (`web/components.js`, `web/preview.js`, `web/preview.css`).
- **Syntax-aware SwiftUI layout extractor** (`preview/adapters/swiftui.py`).

### Added — Stage 2: Visual Fidelity
- **Styling extraction** across SwiftUI modifiers, Tailwind utilities, inline styles, React Native `StyleSheet.create`, Flutter `TextStyle`/`EdgeInsets`/`BoxDecoration`, and static CSS classes.
- **Normalized design token system** (`preview/design_tokens.py`) extracting Apple `.xcassets` light/dark colors, Swift theme constants, CSS custom properties, and Flutter `ThemeData`.
- **Device presets** (Compact 320 px through Desktop 1440 px + custom width), zoom/fit controls, and **App Default / Light / Dark appearance modes**.
- **Advisory text overflow & readability indicators** using browser layout measurements.
- **Safe local asset serving** (`/asset?path=...` with traversal/symlink protection and SVG sandboxing) and synthetic placeholders for charts, icons, and unsupported widgets.
- **Screen states & variants** (conditional branches, `.sheet`, `.alert`, `.confirmationDialog`, `Modal`) and **preview confidence indicators** (`High` / `Medium` / `Low`) with unresolved-component inspector.

### Added — Stage 3: Expanded Framework & Localization Support
- Modular framework adapter architecture (`preview/adapters/base.py`) supporting mixed-framework monorepos.
- Static adapters for **React (JSX/TSX)**, **React Native**, **Flutter (Dart)**, **Native HTML/CSS**, and **Generic fallback**.
- **Shared component dependency graph** (`preview/dependencies.py`) with reverse-dependency invalidation and circular reference detection.
- **Independent versioned caches** (`preview/cache.py`) with structural fingerprinting so localization-only edits never regenerate layouts, plus overwrite-protected `manual-layouts.json`.
- Safe direct atomic editing and reversible undo for **JSON localization dictionaries** and **Flutter `.arb`** files in addition to Apple `.strings` and `.xcstrings`.
- Hardened local server security (`Host`/`Origin`/`X-Review-Token` validation, strict CSP with zero inline scripts, loopback-only enforcement).
- Comprehensive unit, framework, security, HTTP API, optional Playwright, and performance benchmark suites plus GitHub Actions CI.

## [3.1.0] — Screen Navigator (Prior Release)
- Persistent screen navigator with text counts, clickable anchors, search/language filtering, and `screen-map.json` overrides.
- Direct editing and reversible undo for Apple `.strings` and `.xcstrings`, incremental scanning, and conflict detection.
