# Contributing to UI Interceptor

## Running Tests

```sh
# Run all unit, integration, framework, security, API, and performance tests
python3 -m unittest discover -s ui-interceptor/tests -t ui-interceptor -p "test_*.py" -v

# Syntax-check browser scripts
node --check ui-interceptor/web/components.js
node --check ui-interceptor/web/preview.js
node --check ui-interceptor/web/editor.js
```

Optional Playwright browser tests (`tests/browser/test_editor_playwright.py`) run automatically when `playwright` is installed in a dev environment and are skipped otherwise.

## Adding a New Framework Adapter

1. Create `preview/adapters/<framework>.py` subclassing `BaseAdapter`.
2. Implement `detect()`, `discover_sources()`, and `extract_file()` using conservative static parsing (Python stdlib only; never execute user code).
3. Emit schema-compliant IR nodes via `make_node()` and `self.build_valid_screen()`.
4. Register the adapter in `preview/extractor.py` (`_get_registered_adapters()`).
5. Add synthetic project tests in `tests/integration/test_framework_adapters.py` and update `docs/COMPATIBILITY.md`.

## Design Principles

- Zero mandatory third-party runtime dependencies.
- Preview failures must never block text editing.
- Never overwrite `manual-layouts.json` during automated scans.
- Maintain strict security boundaries (no raw HTML injection, no remote fetches, loopback-only server).
