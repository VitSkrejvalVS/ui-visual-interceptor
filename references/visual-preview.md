# Visual Preview & Renderer Reference

## Reusable Zero-Framework Renderer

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
