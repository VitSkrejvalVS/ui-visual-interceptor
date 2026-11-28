# Intermediate Layout Schema Reference (`schemaVersion: 1`)

Layouts are stored separately from `catalog.json` inside the private review directory (`layouts.json`, `layout-cache.json`, `components.json`, `design-tokens.json`, and `manual-layouts.json`).

## Core Rules

- Never duplicate editable text values inside layout definitions as the source of truth; reference `catalog.json` entries by localization key (`key`) or entry `id` via `textRef`, `labelRef`, or `placeholderRef`.
- `syntheticText` is allowed only for unmapped or synthetic placeholder copy when no catalog entry exists.
- All layout documents are validated and sanitized by `preview/schema.py` (`MAX_LAYOUT_DEPTH = 24`, `MAX_NODES_PER_SCREEN = 1500`, `MAX_VARIANTS_PER_SCREEN = 24`).
- Unsafe CSS properties (`url(...)`, `@import`, `expression(...)`, `javascript:`, `<...>`) and unsafe asset paths (`..`, absolute paths, remote URLs, non-image extensions) are rejected or stripped.

## Supported Node Types

- **Containers:** `vstack`, `hstack`, `zstack`, `grid`, `scroll`, `section`, `form`, `card`, `list`, `navigation`, `toolbar`, `tabs`, `sheet`, `alert`, `dialog`, `table`
- **Text & Controls:** `heading`, `text`, `button`, `toggle`, `input`, `textarea`, `picker`, `menu`, `slider`, `stepper`, `badge`
- **Media & Synthetic:** `icon`, `image`, `chart`, `progress`, `gauge`, `spacer`, `divider`
- **Composition & Fallback:** `component_ref`, `unsupported`

## Screen Object Structure

```json
{
  "schemaVersion": 1,
  "screens": [
    {
      "id": "groups.overview",
      "name": "Group View",
      "group": "Groups",
      "framework": "swiftui",
      "source": "Views/Groups/GroupOverviewView.swift",
      "confidence": "high",
      "confidenceReasons": [],
      "manual": false,
      "dependencies": ["continuefooterbutton"],
      "layout": { "id": "root", "type": "vstack", "properties": { "spacing": 16, "padding": 20 }, "children": [] },
      "variants": [
        { "id": "default", "name": "Default", "source": "extracted", "layout": {} },
        { "id": "empty.state", "name": "Empty State", "source": "inferred", "condition": "groups.isEmpty", "layout": {} }
      ],
      "unsupported": []
    }
  ]
}
```

## Manual & Agent-Assisted Layouts

Save custom or agent-generated screen layouts in `REVIEW/manual-layouts.json` (or `POST /layout/manual` with valid session token):

```json
{
  "schemaVersion": 1,
  "screens": {
    "billing.paywall": {
      "id": "billing.paywall",
      "name": "Paywall",
      "group": "Billing",
      "framework": "generic",
      "manual": true,
      "confidence": "low",
      "layout": { "id": "pw-root", "type": "vstack", "children": [] }
    }
  }
}
```

Manual layouts are **never overwritten** during incremental rescans.
