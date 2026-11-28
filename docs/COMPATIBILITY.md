# Framework & Localization Compatibility Matrix

UI Interceptor explicitly distinguishes **text extraction**, **visual preview**, and **direct localization editing**.

## Framework Support

| Framework | Detection | Layout & Component Preview | Styling & Tokens | Variants & States | Shared Components | Limitations |
|---|---|---|---|---|---|---|
| **SwiftUI** | `import SwiftUI` / `: View` | VStack, HStack, ZStack, Lazy*Stack/Grid, List, Form, Section, NavigationStack/SplitView, TabView, ScrollView, Chart, Text, Label, Button, Toggle, TextField, SecureField, TextEditor, Picker, Menu, Slider, Stepper, Image, ProgressView, Gauge, Spacer, Divider | Modifiers (`.font`, `.fontWeight`, `.foregroundStyle/Color`, `.background`, `.tint`, `.padding`, `.frame`, `.cornerRadius`, `.clipShape`, `.shadow`, `.opacity`, `.multilineTextAlignment`, `.lineLimit`, `.truncationMode`, `.buttonStyle`), `.xcassets` light/dark colors, Theme constants | `if`/`else`, `switch`, `.sheet`, `.alert`, `.confirmationDialog` | Cross-file custom `View` structs with cycle detection | Dynamic `@ViewBuilder` closures, computed runtime expressions, and custom Canvas/Metal rendering use placeholders |
| **React (JSX/TSX)** | `package.json` / `.tsx`/`.jsx` | HTML semantic elements, fragments, forms, buttons, inputs, lists, tables, dialogs, custom components | Inline `style={{...}}`, common Tailwind utility classes, static CSS classes, `:root` CSS vars | `cond && <El/>`, `cond ? <A/> : <B/>` | Custom PascalCase components | Zero-npm conservative parser; dynamic spread props (`{...props}`) and CSS-in-JS runtime styles are not evaluated |
| **React Native** | `react-native` dependency/imports | `View`, `SafeAreaView`, `ScrollView`, `FlatList`, `SectionList`, `Text`, `Pressable`, `TouchableOpacity`, `Button`, `TextInput`, `Switch`, `Image`, `Modal`, `ActivityIndicator` | `StyleSheet.create` static definitions, inline style objects, `numberOfLines` | `Modal` extracted as variant | Custom RN components | Dynamic `Animated` styles and `Platform.select` expressions fall back to defaults |
| **Flutter (Dart)** | `pubspec.yaml` / `.dart` | `Scaffold`, `AppBar`, `Column`, `Row`, `Stack`, `Container`, `Padding`, `Center`, `Expanded`, `Flexible`, `SizedBox`, `Text`, `RichText`, Buttons, `TextField`, `Switch`, `Checkbox`, `ListView`, `ListTile`, `GridView`, `Card`, `Divider`, `Image`, `Icon`, `BottomNavigationBar`, `Dialog`, `BottomSheet`, `ProgressIndicator` | `TextStyle`, `EdgeInsets`, `BoxDecoration`, `Colors.*`, `Color(0xAARRGGBB)`, `BorderRadius.circular`, `maxLines`, `ThemeData` | Extracted dialogs / bottom sheets | Reusable widget classes | Custom `CustomPainter`, complex `Builder` closures, and runtime themes degrade to placeholders |
| **Native HTML/CSS** | `.html` / `.htm` | Semantic HTML (`header`, `nav`, `main`, `section`, `article`, `h1-h6`, `p`, `button`, `a`, `form`, `input`, `textarea`, `select`, `ul`/`ol`, `table`, `dialog`, `img`, `hr`, `progress`) | Static `.class` rules, `:root` CSS variables (light & dark) | Default static structure | N/A | Dynamic client-side DOM templating (JS strings) is never executed |
| **Unsupported / Generic** | Fallback | Graceful low-confidence catalog preview or `manual-layouts.json` | Default palette + any extracted tokens | Manual / agent-defined | Supported in manual schema | Requires manual or agent-assisted layout for higher fidelity |

## Localization Formats

| Format | Extraction | Direct Editing | Reversible Undo | Notes |
|---|---|---|---|---|
| Apple `.strings` | Full | Yes | Yes | Preserves comments and formatting |
| Apple `.xcstrings` | Simple `stringUnit` | Yes | Yes | Variations/substitutions flagged as `unresolved` for manual review |
| JSON dictionaries (`locales/*.json`, `i18n/*.json`, etc.) | Nested & flat string maps | Yes | Yes | Preserves unrelated keys and detected indentation |
| Flutter `.arb` | String entries + `@key` descriptions | Yes | Yes | Preserves `@@locale` and `@key` metadata |
| Source literals (Swift/JSX/Dart/HTML) | Conservative discovery | Queued (`changes.json`) | N/A | Reviewed before modifying source code |
