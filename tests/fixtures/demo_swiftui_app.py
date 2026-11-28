"""Synthetic SwiftUI demo app fixture for browser interaction testing and documentation screenshots."""
from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path


def _write_demo_png(path: Path, width: int = 120, height: int = 64) -> None:
    """Write a small valid RGB PNG image (teal gradient card banner) using stdlib zlib."""
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            r = int(49 + (x / width) * 35)
            g = int(92 + (y / height) * 55)
            b = int(77 + ((x + y) / (width + height)) * 60)
            raw.extend((r, g, b))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def create_demo_swiftui_app(root: Path) -> None:
    """Generate a realistic synthetic multi-screen SwiftUI app for browser tests & screenshots."""
    (root / "Assets.xcassets" / "PrimaryBrand.colorset").mkdir(parents=True, exist_ok=True)
    (root / "Assets.xcassets" / "GroupBanner.imageset").mkdir(parents=True, exist_ok=True)
    (root / "Components").mkdir(parents=True, exist_ok=True)
    (root / "Views" / "Onboarding").mkdir(parents=True, exist_ok=True)
    (root / "Views" / "Groups").mkdir(parents=True, exist_ok=True)
    (root / "Views" / "Settings").mkdir(parents=True, exist_ok=True)

    # Asset catalog brand color (Light + Dark)
    (root / "Assets.xcassets" / "PrimaryBrand.colorset" / "Contents.json").write_text(
        json.dumps({
            "colors": [
                {"color": {"components": {"red": "0.192", "green": "0.361", "blue": "0.302"}}},
                {
                    "appearances": [{"appearance": "luminosity", "value": "dark"}],
                    "color": {"components": {"red": "0.38", "green": "0.75", "blue": "0.62"}},
                },
            ]
        }, indent=2),
        encoding="utf-8",
    )
    _write_demo_png(root / "Assets.xcassets" / "GroupBanner.imageset" / "group_banner.png")

    # Localization String Catalog (.xcstrings) with English and Czech
    (root / "Localizable.xcstrings").write_text(
        json.dumps({
            "sourceLanguage": "en",
            "strings": {
                "groups.overview.title": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Shared Groups"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Sdílené skupiny"}},
                    }
                },
                "groups.overview.description": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Split household expenses and track shared budgets effortlessly."}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Rozdělte společné výdaje a sledujte rodinný rozpočet."}},
                    }
                },
                "groups.overview.create": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Create Group"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Vytvořit skupinu"}},
                    }
                },
                "groups.overview.join": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Join Existing Group"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Připojit se ke skupině"}},
                    }
                },
                "groups.overview.empty": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "You have not joined any groups yet."}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Zatím nejste v žádné skupině."}},
                    }
                },
                "groups.overview.delete_alert": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Leave this group?"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Opustit tuto skupinu?"}},
                    }
                },
                "onboarding.welcome.title": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Welcome to Ledgerly"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Vítejte v Ledgerly"}},
                    }
                },
                "onboarding.welcome.subtitle": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Understand every recurring bill in seconds."}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Mějte přehled o každé pravidelné platbě."}},
                    }
                },
                "common.continue": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Continue"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Pokračovat"}},
                    }
                },
                "settings.notifications.title": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Notifications"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Oznámení"}},
                    }
                },
                "settings.notifications.daily": {
                    "localizations": {
                        "en": {"stringUnit": {"state": "translated", "value": "Daily spending summary"}},
                        "cs": {"stringUnit": {"state": "translated", "value": "Denní souhrn výdajů"}},
                    }
                },
            },
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Reusable shared component
    (root / "Components" / "ContinueFooterButton.swift").write_text(
        'import SwiftUI\n'
        'struct ContinueFooterButton: View {\n'
        '  var body: some View {\n'
        '    Button("common.continue") {}\n'
        '      .buttonStyle(.borderedProminent)\n'
        '      .cornerRadius(12)\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )

    # Groups Overview screen (with variants, image asset, chart, lineLimit, shared component)
    (root / "Views" / "Groups" / "GroupOverviewView.swift").write_text(
        'import SwiftUI\n'
        'struct GroupOverviewView: View {\n'
        '  var body: some View {\n'
        '    NavigationStack {\n'
        '      VStack(alignment: .center, spacing: 14) {\n'
        '        Image("GroupBanner")\n'
        '        Image(systemName: "person.2")\n'
        '        Text("groups.overview.title")\n'
        '          .font(.title)\n'
        '          .foregroundStyle(.primary)\n'
        '        if groups.isEmpty {\n'
        '          Text("groups.overview.empty")\n'
        '            .foregroundStyle(.secondary)\n'
        '          Button("groups.overview.create") {}\n'
        '            .buttonStyle(.borderedProminent)\n'
        '        } else {\n'
        '          Text("groups.overview.description")\n'
        '            .multilineTextAlignment(.center)\n'
        '            .lineLimit(2)\n'
        '          Button("groups.overview.create") {}\n'
        '            .buttonStyle(.borderedProminent)\n'
        '          Button("groups.overview.join") {}\n'
        '            .buttonStyle(.bordered)\n'
        '          Chart {}\n'
        '        }\n'
        '        ContinueFooterButton()\n'
        '      }\n'
        '      .padding(20)\n'
        '      .navigationTitle("groups.overview.title")\n'
        '      .alert("groups.overview.delete_alert", isPresented: $confirmLeave) {\n'
        '        Button("groups.overview.join") {}\n'
        '      }\n'
        '    }\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )

    # Onboarding Welcome screen
    (root / "Views" / "Onboarding" / "WelcomeView.swift").write_text(
        'import SwiftUI\n'
        'struct WelcomeView: View {\n'
        '  var body: some View {\n'
        '    VStack(alignment: .center, spacing: 16) {\n'
        '      Image(systemName: "star")\n'
        '      Text("onboarding.welcome.title")\n'
        '        .font(.largeTitle)\n'
        '      Text("onboarding.welcome.subtitle")\n'
        '        .foregroundStyle(.secondary)\n'
        '      ContinueFooterButton()\n'
        '    }\n'
        '    .padding(24)\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )

    # Settings Notifications screen
    (root / "Views" / "Settings" / "NotificationsView.swift").write_text(
        'import SwiftUI\n'
        'struct NotificationsView: View {\n'
        '  var body: some View {\n'
        '    Form {\n'
        '      Section("settings.notifications.title") {\n'
        '        Toggle("settings.notifications.daily", isOn: $dailySummary)\n'
        '        ContinueFooterButton()\n'
        '      }\n'
        '    }\n'
        '    .navigationTitle("settings.notifications.title")\n'
        '  }\n'
        '}\n',
        encoding="utf-8",
    )


if __name__ == "__main__":
    import sys
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("./demo_app")
    create_demo_swiftui_app(out)
    print(f"Created demo SwiftUI app in {out}")
