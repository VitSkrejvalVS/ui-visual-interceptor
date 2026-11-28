# Localization Editing & Migration Reference

## Direct Editing Support Matrix

| Format | Mode | Automatic Extraction | Direct Atomic Edit | Reversible Undo | Preserves |
|---|---|---|---|---|---|
| Apple `.strings` | `literal` | Yes | Yes | Yes | Escaping, keys, surrounding comments/lines |
| Apple `.xcstrings` | `xcstrings` | Yes (simple `stringUnit`) | Yes | Yes | Keys, locales, state, unrelated units |
| JSON dictionaries | `json_dict` | Yes (nested & flat) | Yes | Yes | Nested structure, indentation, unrelated keys |
| Flutter `.arb` | `arb` | Yes | Yes | Yes | `@@locale`, `@key` metadata, descriptions, unrelated keys |
| Source UI literals (Swift/JSX/Dart/HTML) | `manual` | Discovery only | No (queued in `changes.json`) | N/A | Requires targeted agent or human edit |

## Safety Guards in `direct.py`

Direct edits are refused (and flagged for manual review) when:
- Placeholder sets differ between original and edited text (`%s`, `%@`, `%1$@`, `{name}`, `{{count}}`, `${var}`).
- Control characters (`\x00-\x1f`), backslashes (`\`), or angle brackets (`<`, `>`) appear in simple localization values.
- Source file content changed externally since scan or concurrently during write (optimistic concurrency check).
- Complex `.xcstrings` variations/substitutions (plural rules / device variants) are encountered — those are counted as `unresolved` and left untouched for manual/agent review.

## Migration Guidelines (Agent-Assisted)

1. Only migrate hardcoded UI strings into localization resources when requested by the user.
2. Work in small, verifiable batches using the project's existing native localization system.
3. Preserve interpolation, pluralization, accessibility labels, locale fallbacks, and build target membership.
4. Never change copy wording or add translations without user approval.
5. Validate with project build/tests and rescan after migration.
