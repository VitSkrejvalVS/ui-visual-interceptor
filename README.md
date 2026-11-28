# UI Interceptor v3.2.0 — Visual Context Editor

**UI Interceptor** is a lightweight, local-first, token-efficient Agent Skill and standalone browser tool for reviewing and editing application UI copy while seeing a **1:1 sandboxed HTML/CSS visual preview** (with automatic deterministic IR fallback) of every screen, state, and modal sheet — without running the application, simulator, or production backend.

- **Product:** UI Interceptor
- **Skill ID:** `ui-interceptor`
- **Version:** `v3.2.0` (*Visual Context Editor*)
- **Runtime:** Python 3.9+ standard library only (zero mandatory runtime dependencies)
- **Compatibility:** Codex, Claude Code, and any Agent Skills-compatible coding agent — or standalone without an AI agent.

---

## Visual Overview

### 1:1 Multi-View Gallery & Bidirectional Highlighting (Light Mode)
Every alternative screen state (`[data-variant]`) and modal sheet (`[data-sheet]`) renders side-by-side (or stacked on narrower panels) in labelled device frames. Focusing a textbox highlights and scrolls directly to the corresponding element without colliding with interactive buttons.

![UI Interceptor v3.2 Light Mode Side-by-Side All Views Gallery](docs/screenshots/editor-light-highlight.png)

### Dark Mode Design Tokens & Modal Sheets Side-by-Side
Extracts native Light/Dark tokens (including Apple `.xcassets` color sets, CSS variables, Tailwind classes, React Native `StyleSheet`, and Flutter `ThemeData`) and renders alternate states and slide-up sheets simultaneously with live synchronized editing.

![UI Interceptor v3.2 Dark Mode Shared View and Modal Sheet](docs/screenshots/editor-dark-sheets.png)

### Live In-Place Editing, Compact Mobile Viewport (320 px) & Advisory Overflow Detection
Typing updates all matching preview frames in place without touching disk until explicit Submit, while flagging long drafts with advisory overflow notices across Compact Mobile, Standard Mobile, Tablet, Watch, and Desktop viewports.

![UI Interceptor v3.2 Dark Mode Live Edit and Advisory Overflow Detection](docs/screenshots/editor-dark-overflow.png)

### Responsive iPad Landscape (1024×768) & 1-Click Orientation Rotation (`↻`)
Adapts 1:1 replicas automatically across iPhone Portrait, iPhone Landscape, iPad Portrait, and iPad Landscape (`data-device-class` + `data-orientation`) — here showing a 55% / 45% iPad Landscape map-and-list split with automatic Swift adaptive color palette extraction.

![UI Interceptor v3.2 iPad Landscape 2-Column Map Split](docs/screenshots/editor-ipad-landscape-light.png)

### iPhone Landscape (844×390) Multi-View Gallery (Dark Mode)
Rotate any device preset with `↻` to verify landscape layouts and multi-state views stacked cleanly without overlapping frames or portrait notches.

![UI Interceptor v3.2 iPhone Landscape Dark Mode Multi-View Gallery](docs/screenshots/editor-iphone-landscape-dark.png)

*Screenshots captured from the live v3.2.0 editor running against two real multi-screen SwiftUI apps with 1:1 sandboxed HTML/CSS replicas.*

---

## Key Capabilities

### Stage 1 — Visual Context Foundation
- **Three-panel responsive editor:**
  - **Left:** Persistent, collapsible nested screen & feature hierarchy navigator with clickable anchors, per-screen text counts, dirty indicators, and active highlighting.
  - **Center:** Editable copy cards with original vs. draft text, component type, localization key, collapsible source metadata, conditional individual Submit/Reset buttons, bulk Submit, shared-key warnings, and per-entry Undo.
  - **Right:** Independently scrollable, collapsible, drag-resizable visual preview (with `Editor` / `Preview` tab switching on narrow windows).
- **Bidirectional selection:** Focusing a textbox highlights all corresponding occurrences in the preview and scrolls the primary occurrence into view while keeping keyboard focus in the textbox. Clicking any text-bearing preview control focuses the matching textbox without triggering real app logic.
- **Live text preview:** Instant debounced in-place DOM updates as you type. Original text, submitted text, and drafts are tracked independently; source files are never touched until explicit Submit.
- **Intermediate layout representation & reusable renderer:** Framework-independent versioned schema (`schemaVersion: 1`) rendered through a single safe native HTML/CSS/JS component registry.

### Stage 2 — Visual Fidelity
- **Styling extraction & design tokens:** Extracts static colors, typography, spacing, corner radii, padding, alignment, opacity, line limits, and Apple `.xcassets` light/dark color sets into `design-tokens.json`, applied via CSS custom properties.
- **Device & appearance switching:** Compact Mobile (`320 px`), Standard Mobile (`390 px`), Large Mobile (`430 px`), Tablet Portrait (`768 px`), Tablet Landscape (`1024 px`), Desktop (`1440 px`), custom widths, Fit/Zoom controls, and App Default / Light / Dark modes — zero AI calls required.
- **Screen states & variants:** Statically detects conditional branches (`if`/`else`, `switch`, JSX conditionals), `.sheet`, `.alert`, `.confirmationDialog`, and `Modal` definitions as selectable variants (labeled `extracted`, `inferred`, `manual`, or `agent`).
- **Advisory text overflow & readability indicators:** Browser-based detection for clipping, `lineLimit` overflow, long button labels, and excessive expansion relative to original copy. Clearly labeled as advisory and never blocks submission.
- **Local assets & synthetic placeholders:** Safely renders verified local project image assets from permitted asset directories; renders lightweight synthetic charts, gauges, icons, and placeholders for unsupported components.
- **Preview confidence:** Displays `High`, `Medium`, or `Low` extraction confidence with an expandable inspector listing unresolved components.

### Stage 3 — Expanded Framework & Localization Support
- **Modular framework adapters:** SwiftUI (primary), React (JSX/TSX), React Native, Flutter (Dart), Native HTML/CSS, and Generic fallback — including mixed-framework monorepos.
- **Shared component dependency tracking:** Reusable components are tracked with reverse-dependency selective invalidation and cycle detection.
- **Direct atomic localization editing:** Apple `.strings`, Apple `.xcstrings`, JSON localization dictionaries, and Flutter `.arb` files, all with optimistic concurrency checks, placeholder safety validation, and reversible undo history.

---

## Quick Start (Standalone or with an AI Agent)

```sh
# 1. Scan your application into a private review directory (outside git)
python3 /path/to/ui-interceptor/copytool.py scan \
  --root /path/to/your-app \
  --review /path/to/private-review

# Optional: pre-generate all supported screen layouts upfront
python3 /path/to/ui-interceptor/copytool.py preview \
  --root /path/to/your-app \
  --review /path/to/private-review --all

# 2. Launch the local visual context editor
python3 /path/to/ui-interceptor/editor.py \
  /path/to/private-review/catalog.json \
  --root /path/to/your-app
```

Open the printed `http://127.0.0.1:<port>` URL in your browser.

For Codex and Claude Code installation instructions, see [docs/INSTALLATION.md](docs/INSTALLATION.md).

---

## Framework & Localization Compatibility Matrix

| Framework | Text Discovery | Layout & Style Preview | Direct Localization Editing | Notes |
|---|---|---|---|---|
| **SwiftUI** | Automatic (`.strings`, `.xcstrings`, Swift UI literals) | **High** (containers, controls, modifiers, sheets, alerts, variants, `.xcassets` tokens, shared views) | `.strings`, `.xcstrings` | Static parsing only; dynamic ViewBuilder builders degrade gracefully |
| **React (JSX/TSX)** | Automatic (JSON dicts, JSX text/attrs) | **High/Medium** (HTML/JSX, Tailwind utilities, inline styles, i18next/FormatJS, conditionals) | JSON dictionaries | Conservative zero-npm parser; JS expressions not executed |
| **React Native** | Automatic (JSON dicts, JSX text/attrs) | **High/Medium** (core RN primitives, `StyleSheet.create`, modals, i18next/FormatJS) | JSON dictionaries | Dynamic style computations use defaults |
| **Flutter (Dart)** | Automatic (`.arb`, Dart text literals) | **High/Medium** (Scaffold, layout/control widgets, TextStyle/EdgeInsets/BoxDecoration, `ThemeData`, `l10n`) | `.arb` (preserves `@meta`) | Static widget tree parser; no Flutter SDK needed |
| **Native HTML/CSS** | Automatic (JSON dicts, semantic HTML text) | **High** (stdlib `HTMLParser`, static CSS classes & CSS vars, `data-i18n`) | JSON dictionaries | Never injects raw project HTML into editor DOM |
| **Other / Generic** | Agent-assisted / manual | **Low (fallback)** or **Manual/Agent layout** (`manual-layouts.json`) | Manual / agent-assisted | Manually authored layouts are never overwritten |

See [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) for detailed component coverage and known limitations.

---

## Token-Efficient Architecture & Independent Caches

Routine operations require **zero AI model calls**: project scanning, hashing, cache comparison, supported text/layout extraction, design tokens, screen navigation, browser rendering, bidirectional highlighting, live text updates, device/appearance/variant switching, search/filtering, overflow checks, direct localization submissions, and undo.

Independent versioned caches under `REVIEW/` prevent unnecessary work:
- **Localization value edited:** Only refreshes text values — `0` layouts regenerated.
- **Single screen structure edited:** Regenerates only that screen's layout (`1` file reprocessed).
- **Shared component edited:** Selectively invalidates only dependent screens.
- **Manual/agent layouts (`manual-layouts.json`):** Protected from incremental scan overwrites.

---

## Preview Accuracy Limitations

UI Interceptor is a **visual context copy editor**, not a native emulator or browser-accurate layout engine:
- Rendered previews approximate native SwiftUI, React Native, Flutter, and web layout behavior using standard HTML/CSS primitives.
- Browser-based overflow measurements (`scrollWidth`, `clientWidth`, `scrollHeight`, `clientHeight`) are **advisory** and cannot replace testing on target devices with real system fonts and Dynamic Type / accessibility scaling.
- Dynamically computed expressions, runtime state, remote images, and proprietary third-party widgets are represented as synthetic placeholders.

---

## Security & Privacy Summary

- Local server binds strictly to loopback (`127.0.0.1` / `localhost` / `::1`) and refuses non-loopback hosts.
- Enforces `Host` validation, `Origin` validation, `X-Review-Token` CSRF protection, strict `Content-Security-Policy` (`script-src 'self'`), and request size limits.
- Never executes extracted Swift, JS/TS, Dart, or HTML code; never injects raw HTML into the editor DOM; strips unsafe CSS (`url(...)`, `expression(...)`, `javascript:`); never fetches remote assets.
- Local `/asset` serving blocks path traversal, blocks symlinks, restricts to permitted asset directories and safe extensions, and serves SVGs with `Content-Security-Policy: sandbox`.
- Zero telemetry; no mandatory external services.

See [docs/SECURITY.md](docs/SECURITY.md) for full verified security controls.

---

## Documentation Index

- [SKILL.md](SKILL.md) — Agent invocation instructions
- [CHANGELOG.md](CHANGELOG.md) — Release history
- [docs/INSTALLATION.md](docs/INSTALLATION.md) — Codex, Claude Code & standalone setup
- [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md) — Detailed framework & localization matrix
- [docs/SECURITY.md](docs/SECURITY.md) — Verified security and privacy model
- [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md) — Adding adapters, tests and fixtures
- [references/](references/) — Progressive technical references for agents and maintainers
