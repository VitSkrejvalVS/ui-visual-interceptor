# Visual Preview & Renderer Reference

## 1:1 Sandboxed HTML/CSS Screen Replicas

For pixel-accurate visual context, any screen can provide a cached static HTML+CSS replica at `REVIEW/previews/<screenId>.html` (and optional `<screenId>.css`):
- Bind editable copy with `data-text-ref="<catalog-id-or-key>"`.
- Support screen states/steps using `[data-variant="<id>" data-variant-label="<Name>"]` and modal overlays using `<div data-sheet="<id>" data-sheet-label="<Name>"><div class="sheet-card">...</div></div>`.
- **Multi-view gallery (default for multi-state screens):** When a screen declares multiple `[data-variant]` states and/or `[data-sheet]` overlays, the preview defaults to **All Views** gallery mode — displaying every alternative view and modal sheet in its own labelled device frame side-by-side (or stacked when the panel is narrower). Every frame live-updates in place as you type, and every `[data-text-ref]` click purely selects the textbox without colliding with navigation/action buttons. Users can click the `All Views (N)` pill (or any frame's label pill) to switch into **Single View** interactive mode where non-text chrome controls (`data-goto-variant`, `data-open-sheet`, `data-close-sheet`, `data-goto-screen`, `data-toggle-class`) simulate transitions safely with zero JS inside the iframe. Focusing a textbox in Single View automatically reveals its `[data-variant]` or `[data-sheet]`.
- Style with extracted tokens (`--ui-background`, `--ui-surface`, `--ui-text`, `--ui-muted`, `--ui-border`, `--ui-accent`, `--ui-primary`, `--ui-accentForeground`, and `--color-<assetname>`).
- **Security:** Sanitized by `preview/html_replica.py` (blocks `<script>`, `<iframe>`, `<object>`, `<embed>`, `on*=` attributes, `javascript:` URLs, `@import`, and remote `url(http...)`) and rendered inside `<iframe sandbox="allow-same-origin">` with script execution disabled.
- The preview toolbar provides a `1:1 HTML` / `IR View` toggle whenever a replica exists, defaulting to `1:1 HTML`.

## Reusable Zero-Framework Renderer (IR Fallback)

- `web/components.js`: Maps all intermediate node types to safe DOM elements using `document.createElement` and `textContent` (never `innerHTML` for extracted content).
- `web/preview.js`: Manages lazy `/layout?screen=<id>` loading, design token CSS variables, viewport sizing/zoom, Light/Dark appearance modes, variant switching, bidirectional highlighting, debounced `requestAnimationFrame` text patching, and advisory overflow checks.
- `web/editor.js`: Coordinates three-panel state, separate `originals` / `submitted` / `drafts` maps, screen navigator tree, search/locale/status filters, individual & bulk Submit, Reset, and Undo.

## Bidirectional Synchronization

- **Textbox -> Preview:** Focusing a textarea highlights all matching preview nodes (`.preview-highlight`) and scrolls the primary occurrence into view while keeping keyboard focus inside the textarea.
- **Preview -> Textbox:** Clicking any text-bearing preview control locates the matching entry (staying on the current screen if present), scrolls to the card, focuses the textarea, and highlights the preview node. Preview controls never execute app logic.

## Live Updates & State Integrity

- Typing updates only matching DOM text targets in-place via `requestAnimationFrame` without rebuilding the preview DOM.
- Disk files are untouched until explicit Submit.
- Drafts survive switching screens, languages, screen variants, device presets, and appearance modes.
- Reset restores the latest submitted value; Undo updates both source file and preview immediately.

## Advisory Overflow Detection

- Checks `scrollWidth > clientWidth`, `scrollHeight > clientHeight`, known `lineLimit` constraints, long button labels, and >220% text expansion relative to original length.
- Recalculates on text input, viewport width change, appearance change, variant change, and locale switch.
- Advisory only: never blocks submission and does not replace native device testing.
