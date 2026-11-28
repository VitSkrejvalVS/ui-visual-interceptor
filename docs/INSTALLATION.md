# Installation & Usage

UI Interceptor v3.2.0 requires **Python 3.9+** and **zero third-party runtime dependencies**.

## 1. Install for Codex / Agent Skills

Install the `ui-interceptor/` folder globally or per-project:

```sh
# Global installation (recommended)
unzip ui-interceptor-v3.2.0.zip -d ~/.agents/skills/

# Or project-local installation
unzip ui-interceptor-v3.2.0.zip -d /path/to/project/.agents/skills/
```

Verify `~/.agents/skills/ui-interceptor/SKILL.md` exists.

## 2. Install for Claude Code

```sh
# User-level Claude Code skills directory
mkdir -p ~/.claude/skills
unzip ui-interceptor-v3.2.0.zip -d ~/.claude/skills/

# Or project-level
mkdir -p /path/to/project/.claude/skills
unzip ui-interceptor-v3.2.0.zip -d /path/to/project/.claude/skills/
```

## 3. Standalone Operation (No AI Agent Required)

```sh
# Step 1: Scan project into a private review directory outside git
python3 ~/.agents/skills/ui-interceptor/copytool.py scan \
  --root /path/to/your-app \
  --review /tmp/my-app-copy-review

# Optional: Pre-generate all supported screen layouts upfront
python3 ~/.agents/skills/ui-interceptor/copytool.py preview \
  --root /path/to/your-app \
  --review /tmp/my-app-copy-review --all

# Step 2: Launch the three-panel Visual Context Editor
python3 ~/.agents/skills/ui-interceptor/editor.py \
  /tmp/my-app-copy-review/catalog.json \
  --root /path/to/your-app
```

Open the printed `http://127.0.0.1:<port>` address in any modern desktop or mobile browser.

## 4. Upgrading from v3.1 (`ui-copy-editor`)

- Existing `copytool.py scan --root ... --review ...`, `copytool.py apply`, `editor.py <catalog> --root ...`, and `screen-map.json` commands remain fully compatible.
- Incompatible v3.1 caches are upgraded cleanly on the next scan without affecting source files.
- Remove the old `ui-copy-editor` skill folder once `ui-interceptor` is installed to avoid duplicate triggers.
