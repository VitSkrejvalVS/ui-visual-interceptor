# Framework Adapters Reference

All adapters inherit from `BaseAdapter` (`preview/adapters/base.py`), run purely on Python 3.9+ stdlib without executing project code, and emit the same intermediate layout representation. Multiple adapters can run simultaneously in mixed-framework monorepos.

## Adapter Interface

Each adapter implements:
- `detect(root, all_files) -> bool`
- `discover_sources(root, all_files) -> List[Path]`
- `extract_file(root, file_path, content, lookup, tokens, asset_index) -> (screens, shared_components)`

## Implemented Adapters

1. **SwiftUI (`preview/adapters/swiftui.py`)**
   - Balanced-delimiter parser (comments & strings stripped safely; never regex-only for hierarchy).
   - Containers/controls: `VStack`, `HStack`, `ZStack`, `LazyVStack`, `LazyHStack`, `LazyVGrid`, `LazyHGrid`, `Grid`, `List`, `Form`, `Section`, `GroupBox`, `NavigationStack`, `NavigationView`, `NavigationSplitView`, `TabView`, `ScrollView`, `ForEach`, `Chart`, `Text`, `Label`, `Button`, `NavigationLink`, `Toggle`, `TextField`, `SecureField`, `TextEditor`, `Picker`, `Menu`, `Slider`, `Stepper`, `Spacer`, `Divider`, `Image`, `AsyncImage`, `ProgressView`, `Gauge`.
   - Modifiers: `.font`, `.fontWeight`, `.foregroundStyle`, `.foregroundColor`, `.background`, `.tint`, `.padding`, `.frame`, `.cornerRadius`, `.clipShape`, `.shadow`, `.opacity`, `.multilineTextAlignment`, `.lineLimit`, `.truncationMode`, `.minimumScaleFactor`, `.buttonStyle`, `.navigationTitle`, `.tabItem`, `.sheet`, `.alert`, `.confirmationDialog`, `.toolbar`.
   - Localization & tokens: `String(localized:)`, `NSLocalizedString`, `LocalizedStringKey`, `.xcstrings`, `.strings`, `.xcassets/*.colorset`, static theme structs.
   - Variants: `if`/`else`, `switch`, `.sheet`, `.alert`, `.confirmationDialog`.

2. **React (`preview/adapters/react.py`)**
   - Conservative static JSX/TSX tree parser; zero npm dependencies.
   - Supports functional components, fragments (`<>...</>`), HTML elements, inline `style={{...}}`, common Tailwind utilities (`flex`, `grid`, `gap-*`, `p-*`, `px-*`, `py-*`, `text-*`, `font-*`, `rounded-*`, `bg-*`, `line-clamp-*`, `truncate`), `t('key')`, `formatMessage({id})`, `<FormattedMessage id="" />`, and `cond && <Modal/>` / `cond ? <A/> : <B/>` variants.

3. **React Native (`preview/adapters/react_native.py`)**
   - Recognizes `View`, `SafeAreaView`, `ScrollView`, `FlatList`, `SectionList`, `Text`, `Pressable`, `TouchableOpacity`, `TouchableHighlight`, `Button`, `TextInput`, `Switch`, `Image`, `Modal`, `ActivityIndicator`.
   - Parses static `StyleSheet.create({ ... })` definitions and resolves `styles.foo` / `[styles.a, styles.b]`.

4. **Flutter (`preview/adapters/flutter.py`)**
   - Balanced-parenthesis Dart widget parser (`StatelessWidget` / `StatefulWidget` `build()`).
   - Recognizes `Scaffold`, `AppBar`, `Column`, `Row`, `Stack`, `Container`, `Padding`, `Center`, `Expanded`, `Flexible`, `SizedBox`, `Text`, `RichText`, `ElevatedButton`, `TextButton`, `OutlinedButton`, `FilledButton`, `IconButton`, `TextField`, `TextFormField`, `Switch`, `SwitchListTile`, `Checkbox`, `CheckboxListTile`, `ListView`, `ListTile`, `GridView`, `Card`, `Divider`, `Image`, `Icon`, `BottomNavigationBar`, `NavigationBar`, `Dialog`, `AlertDialog`, `BottomSheet`, `CircularProgressIndicator`.
   - Resolves `AppLocalizations.of(context)!.key` / `l10n.key` against `.arb` files and extracts `ThemeData` colors.

5. **Native HTML/CSS (`preview/adapters/html.py`)**
   - Uses Python stdlib `html.parser.HTMLParser`; strips `<script>`, `<style>`, `<iframe>`, `<object>`, `<embed>`.
   - Converts semantic HTML into IR nodes, parses static `.class` rules and `:root` CSS variables, and maps `data-i18n` / `data-l10n`.

6. **Generic Fallback (`preview/adapters/generic.py`)**
   - Builds a graceful low-confidence preview from catalog entries when no framework layout exists, and preserves `manual-layouts.json`.
