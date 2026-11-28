# Troubleshooting & Recovery

## Common Issues

| Symptom | Cause | Resolution |
|---|---|---|
| Preview shows **Low · generic** fallback | Source file uses an unsupported framework or dynamic ViewBuilder/render function | Text editing remains fully functional. Optionally author a compact layout in `REVIEW/manual-layouts.json` (protected from rescans). |
| **Circular component reference detected** | Two reusable components reference each other recursively | Cycle is broken automatically with an `unsupported` placeholder node; inspect `REVIEW/components.json` (`cycles` field). |
| **Source changed; rescan before editing** | Target localization file was edited outside UI Interceptor since the last scan | Stop `editor.py`, resolve or discard pending `changes.json`, run `copytool.py scan`, and relaunch `editor.py`. |
| **Complex formatting or placeholders: manual review required** | Edited text altered placeholders (`%@`, `{count}`, etc.) or contains `<`, `>`, `\` | Keep placeholders matching the original string, or apply the edit manually in source. |
| Screen grouped under **Unassigned** or wrong feature | Generic filename (`Localizable.strings`) or non-prefixed key | Create `REVIEW/screen-map.json` with `keys` / `files` mappings (supports `"Group / Screen"`), then rescan. |
| Local image shows placeholder instead of asset | Asset is outside permitted asset directories, is a symlink, or uses a remote URL | Only verified local images in project asset directories (`assets`, `images`, `Assets.xcassets`, `public`, `static`, `resources`) are served. |
| `Pending approvals` error on `scan` | `REVIEW/changes.json` still has queued manual approvals | Apply or clear `REVIEW/changes.json` first, or scan into a new review directory. |
| Server refuses to start with `Refusing to bind outside loopback` | Non-loopback `--host` passed | Use default `127.0.0.1` (loopback only). |
