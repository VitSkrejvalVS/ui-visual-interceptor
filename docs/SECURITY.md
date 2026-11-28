# Security & Privacy Guarantees

Every guarantee listed below is implemented in code and verified by automated security tests (`tests/integration/test_security.py`).

## Verified Controls

1. **Loopback-Only Binding (`editor.py`):**
   - `create_server()` strictly enforces loopback hosts (`127.0.0.1`, `localhost`, `::1`) and raises `ValueError` for non-loopback hosts such as `0.0.0.0`.
2. **Host, Origin & CSRF Protection (`editor.py`):**
   - Validates `Host` header against the active loopback bind address (blocks DNS rebinding).
   - Rejects cross-origin `POST` requests via `Origin` header validation.
   - Requires a per-session random `X-Review-Token` (`secrets.token_urlsafe(24)`) on all state-changing endpoints (`/changes`, `/undo`, `/layout/manual`).
   - Enforces a 5 MB payload size ceiling on `POST` requests.
3. **Strict Content Security Policy & Safe DOM Rendering (`editor.py`, `web/components.js`):**
   - Serves the editor with `Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'` (zero inline scripts; token passed via `<meta name="review-token">`).
   - All extracted texts and layout fields are rendered strictly via `document.createElement` and `textContent` — never `innerHTML`.
4. **No Execution of Project Code:**
   - All SwiftUI, React, React Native, Flutter, and HTML extractors perform conservative static parsing only. Project JavaScript, TypeScript, Swift, Dart, and HTML `<script>` blocks are never executed.
5. **CSS & Layout Sanitization (`preview/schema.py`, `web/components.js`):**
   - Enforces allowlisted style property keys and strict value patterns; strips `url(...)`, `@import`, `expression(...)`, `javascript:`, `vbscript:`, `data:`, `behavior:`, `-moz-binding`, and HTML tags.
   - Enforces `MAX_LAYOUT_DEPTH = 24` and `MAX_NODES_PER_SCREEN = 1500` to prevent denial-of-service from deeply nested or malicious layouts.
6. **Local Asset Sandboxing (`editor.py`, `copytool.py`):**
   - `safe()` resolves and normalizes all paths, blocks `..` directory traversal, and rejects symlinks anywhere along the path.
   - `/asset?path=...` serves only verified image extensions (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.svg`, `.ico`) within permitted project asset directories, capped at 10 MB.
   - `.svg` assets are served with `Content-Security-Policy: sandbox; default-src 'none'` and `X-Content-Type-Options: nosniff` to prevent SVG script execution.
   - Remote assets are never fetched automatically.
7. **Atomic Conflict-Safe Source Writes (`direct.py`):**
   - Validates placeholder parity and rejects `<`, `>`, `\`, and control characters in direct localization edits.
   - Re-reads source file immediately before replacing via `tempfile.mkstemp` + `os.replace` to prevent clobbering concurrent external changes.
8. **Zero Telemetry & Local-First Privacy:**
   - Makes zero outbound network calls, sends no telemetry, and stores review artifacts in a user-chosen private directory outside tracked source.
