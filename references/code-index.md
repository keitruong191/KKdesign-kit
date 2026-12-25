# Code index and DS drift

`$KK` is the helper launcher from [helpers.md](helpers.md).

The DS registry (`design/sources.json`) records the design system as declared.
The shipped app often differs: it keeps old values, wraps DS parts, or adds
tokens the DS never had. `kkdesign_code` reads the tokens and components the
app's code declares into `design/code-index.json` and reports where they drift
from the DS. The index is kept apart from the registry on purpose: the DS stays the
reference and the code is what gets compared with it. Merging code values into
the registry would make the conformance check compare code with itself.

The index is optional. `init` asks once whether to make it (see
[project-kit.md](project-kit.md#code-index-optional-ask-once)); the user can ask
for it any time later.

## What is read

Reading is static: no file is executed, imported or built. Coverage is always
`partial`, and each root lists what it could not read under `limitations`.
Each platform has readers; all run by default and `--readers` picks some.

| Platform | Reader | Reads | Modes |
|---|---|---|---|
| `web` | `css` | CSS custom properties in `:root`, `html`, `:host`, `body` or a theme selector, and SCSS/Less variables, in `.css .scss .less .pcss` | A selector or media query that names `dark` gives mode `dark` |
| `web` | `js-theme` | Plain string and number literals in the object literals of `theme.*`, `tokens.*`, `*.theme.*` and `tailwind.config.*` (Tailwind: `theme` and `theme.extend` colors, spacing, borderRadius), plus `--theme-file` globs | A `dark` key in the path gives mode `dark` |
| `ios` | `xcassets` | Asset-catalog colors: `*.xcassets/**/*.colorset/Contents.json` | The dark luminosity appearance gives mode `dark` |
| `ios` | `swift` | Type- and file-level constants and one-expression computed properties (`static var primary: Color { .neutral900 }`) set to `Color(red:green:blue:)`, `Color(.sRGB, ...)`, `UIColor(red:...)`, `Color(hex:)`, `Color(white:)`, `#colorLiteral`, or `Color("Asset")` (an alias of the colorset), or another constant (`.neutral900`, `Palette.blue`); light/dark helpers such as `.adaptive(light: a, dark: b)` or `Color(light:dark:)` whose two values are colors or constants; token tables written as `switch` (`func spacing(_ t: SpacingToken) -> CGFloat { switch t { case .md: 12 } }` gives `spacing.md`, `var value: CGFloat { switch self { ... } }` in `enum RadiusToken` gives `RadiusToken.md`) where a case returns one value; numbers in types or names about spacing, padding, radius, corner, size or layout, as `pt`, unless the name also speaks of app logic (page, limit, count, batch, pixel, cache, timeout ...), as in `pageSize` or `maxPixelSize` | A light/dark helper gives mode `dark` |
| `android` | `android-xml` | `<color>` and `<dimen>` in `res/values*/*.xml` | `values-night` gives mode `dark` |
| `android` | `compose` | File- and object-level `val`s set to `Color(0xAARRGGBB)`, `Color(red, green, blue[, alpha])`, `parseColor`/`toColorInt`, `colorResource(R.color.x)` or `16.dp`/`14.sp`; `lightColorScheme`/`darkColorScheme` (and Material 2 `lightColors`/`darkColors`) arguments as `colorScheme.<slot>` | The dark scheme gives mode `dark` |
| all | `components` | Component names: SwiftUI `struct X: View`, public `@Composable fun X(`, exported PascalCase functions, consts and classes in `.jsx/.tsx`, also through `export { Card }` or `export default Card` when declared in the same file (re-exports and React contexts are left out), and `.vue/.svelte` files under a `components` folder (or `--components` globs) | None |

The `swift`, `compose` and `js-theme` readers use patterns, not a compiler, so
their tokens carry `confidence: heuristic` (the others `exact`); the drift
report and the table mark them so the user checks the file. Not read: computed
properties with more than one statement, other expressions, `#if` branches,
`if (darkTheme)` code, system colors (`.white`, `.primary`: a helper that
points at one is counted as an alias outside the index), closure-based dynamic
colors (`UIColor { traits in ... }`), switch cases with `default` or several
statements, constants inside functions and SwiftUI views, 8-digit hex
strings in Swift helpers (ARGB or RGBA is not guessed), JS variables, imports,
spreads, function calls such as `createTheme(...)`, template strings,
CSS-in-JS in components, custom properties scoped to component selectors,
high-contrast or system asset colors, and Android qualified folders other than
`values-night`. Test folders, previews, build folders (`node_modules`,
`build`, `Pods`, `DerivedData`, `.gradle`, ...) and symbolic links are skipped.

Aliases (`var(--x)`, `$x`, `@color/x`, `Color("Asset")`, `colorResource`, a
constant set to another constant) are followed to their value inside the same
root and recorded under `aliasOf`. Android `#AARRGGBB` and Compose
`Color(0xAARRGGBB)` colors are stored as `#rrggbbaa`; a Compose
`Color(0xRRGGBB)` without alpha is transparent, as on the device.

Schema `1.0.0` and `1.1.0` indexes from earlier versions are still read; the next
`index --write` rewrites them as `1.2.0` with the current readers. Component
relations are there only after that.

## Index

Pick the app's code folders with the user. Paths are project-relative; give one
`--platform` per `--root`, in order:

```sh
$KK kkdesign_code index --project "$PROJECT" \
  --root web/src --platform web --root ios/App --platform ios
```

The output is a preview: token counts per root and per reader, components,
tokens and components added, removed and changed since the last index, files
skipped and why, and limitations. Show it, then run the same command with
`--write` to save `design/code-index.json`. `--include` and `--exclude` take
project-relative globs for the given roots; `--readers swift,components` limits
the readers; `--theme-file GLOB` adds JS/TS theme files; `--components GLOB`
says which files declare components. All are stored with the root.

For web roots the output also counts `pages` and `relations`, described under
[Component tree](#component-tree).

Running `index` with no `--root` rescans the stored roots. Giving some roots
rescans only those and keeps the others.

## Component tree

For `.jsx/.tsx` files the index records which component uses which. `tree`
prints it from the index alone and writes nothing:

```sh
$KK kkdesign_code tree --project "$PROJECT" --component src/app/home/page.tsx
$KK kkdesign_code tree --project "$PROJECT" --used-by Button
$KK kkdesign_code tree --project "$PROJECT"
```

`--component` shows what a page or component is made of, `--used-by` where a
component is used, and neither lists the pages and the most used components.
Both take a name, an id or, for `--component`, a file; a name that fits several
components is refused with their ids. `--depth` limits the levels (default 4)
and `--format json` returns data.

```
Page  src/app/home/page.tsx:3
├─ AppSidebar
│  └─ NavMain
│     └─ Button
└─ SiteHeader
   ├─ Button
   └─ Chip  (@acme/ui)
```

`(*)` marks a branch shown above, `(+3)` three more below the depth limit.

In `design/code-index.json`, `uses` holds the ids a component renders. What a
private helper of the file renders counts for the exported component that uses
it. `packageUses` holds components from packages declared as the DS in
`components.modules` of `design/conformance.json`, as `@acme/ui#Chip`; other
packages are not recorded. Rows with a `role` exist for the tree only and are
never compared with the DS: `page` is a page or other component outside the
component folders, `duplicate` a component whose name another file already gave
to the index.

The tree says which component uses which, not how elements nest or in what
order they show. Components passed as props (`icon={Star}`), loaded with
`lazy()` or `dynamic()`, or chosen at run time (`<Comp>`) are not read, so a
component that `--used-by` does not list may still be used: search the code
before calling one unused. Vue, Svelte, Swift and Compose files give names only.

## Drift

```sh
$KK kkdesign_code drift --project "$PROJECT" --format text
```

`drift` compares the index with the registry (`--registry` for another file)
and never writes. Names are matched after lower-casing, splitting camelCase and
`. - _ /`, and dropping prefixes such as `color` or `theme`, so
`--color-text-primary`, `TextPrimary`, `text_primary` and `color.text.primary`
are the same name. Values are matched with a 1/255 color and 0.01px tolerance;
`dp`, `pt` and `sp` count as px, and `rem` uses `spacing.remBase` from
`design/conformance.json` (default 16). Each code mode is compared with the
same DS mode (`byMode` in the JSON): a code dark value must equal the DS dark
value. DS modes are labelled `dark` when their name holds "dark" and `default`
for "light", "default" or the base value; a resolver mode that leaves a token
out keeps its default there. When the DS has no such mode, the code value is
compared with every value of the token and the row says so. Each mismatched
mode carries a `delta`: ΔE (CIE76) for colors, with "barely visible" under 2,
"visible" up to 10 and "clearly different" above, or the px difference.

| Finding | Meaning |
|---|---|
| `valueMismatch` | Same name as a DS token, different value. |
| `nameDiffers` | Same value as a DS token, another name: probably the same token. |
| `codeOnly` | A value no DS token has. |
| `dsUnused` | A DS token no code token matches by name or value. |
| `componentCodeOnly` | A code component no DS component matches by name (`PrimaryButton` = "Primary Button" = "Primarybutton"; a trailing `View`, `Component`, `Wrapper`, `Container` or `Selector` is ignored, and a DS name `Forms/Dropdown` also matches `Dropdown`). In `.jsx/.tsx`, a component declared beside a matched one and named after it (`CardHeader` beside `Card`) is a part of it: counted in `summary.componentParts`, not listed. |
| `componentDsUnused` | A DS component no code component matches by name. |

Two keys of `design/conformance.json` tune the report, both optional:

```json
"drift": {"componentPrefixes": ["XX"], "exclude": ["*.pageSize", "ios:component:Debug*"]}
```

- `componentPrefixes`: name prefixes the app puts on its own wrappers. They are
  stripped before matching, so `XXButton` matches "Button" and
  `XXDropDownSelector` matches "Dropdown". A prefix only counts when an
  upper-case letter follows it and the rest has a lower-case letter (`XXL`
  stays `XXL`). When few components match and most share a leading capital
  prefix, `limitations` names it as a candidate; ask the user before adding it.
- `exclude`: globs (case-insensitive) on code token or component names or ids
  to leave out, for constants that are not UI values. `summary.excluded` counts
  them.

When `summary.dsTokens` is 0 because the registry holds Figma variable
snapshots the drift cannot read, convert them with `kkdesign_sources
figma-to-dtcg` ([source adapters](../docs/source-adapters.md)) and scan the
result as a local source.

`nameDiffers`, `dsUnused` and `componentDsUnused` are hints, not verdicts,
because the index is partial. Components are compared by name only, not by
look or props. Do not rename tokens, change the DS or edit code from this report
without the user's decision. When the code has dark values and the registry has
no modes, the report says so in `limitations` instead of guessing.

## Choices: which side wins

The user decides, per drifting token, which side is right. The kit records the
choice and never edits the code or the DS because of it: the to-do is theirs.
New designs always use the DS token, whatever the choice; the choice explains
why a design may differ from the shipped app.

| Choice | Meaning | To-do for the user |
|---|---|---|
| `code` | The app value is right (code wins). | Update the DS. |
| `ds` | The DS value is right (DS wins). | Change the code. |
| `intentional` | Keep both on purpose; needs `--reason`. | None. |

```sh
$KK kkdesign_code decide --project "$PROJECT" --code web:--color-text-primary \
  --mode default --choice code --reason "Shipped in 2.3, approved by brand"
```

For a component only in code the choices are `ds` (replace it with a DS
component in the app) or `intentional` (app-specific on purpose); `code` is
refused, because designs cannot use a component the DS does not have.
`--code` takes the component id, such as `ios:component:PromoBanner`.

Record a choice only when the user states it; never pick one for them. `--code`
is the code token id from the drift report; `--ds` is needed when the token
matches several DS tokens (`nameDiffers`); `--mode` limits the choice to one
mode of a `valueMismatch` (default `all`). Only a token that drifts now can be
decided; `dsUnused` cannot. The output is a preview; run the same command with
`--write` to save `design/drift-decisions.json`, and `--clear` to remove a
choice. Each choice keeps both values at the time it was made. `--import FILE`
merges every choice of a file saved or copied from the comparison table.

`drift` then gives each row a `state`:

| State | When |
|---|---|
| `open` | Drifts, no choice yet. |
| `decided` | Drifts, and both values are the same as when chosen. |
| `stale` | A value changed since the choice: confirm it again; the old choice is not applied. |
| `resolved` | The drift is gone (listed under `decisions`, kept for the record). |
| `gone` | The code or DS token no longer exists (listed under `decisions`). |

## Comparison table

```sh
$KK kkdesign_code drift --project "$PROJECT" --html --format text
```

`--html` rebuilds `design/code-drift.html`: one self-contained page, no
network, with a row per token and mode, color swatches, the difference, the
choice with its date and reason, its state, what designs use and what is left
to do. Rebuild it after every `decide --write` and every `index --write`, so it
always matches `design/drift-decisions.json`. Both files are meant to be
committed, so people who do not run the kit can open the table.

The user can also choose on the page itself. Each row has a choice menu and a
reason field; picks are kept in the browser until saved, and nothing is written
until the user presses a button:

- **Save choices** (Chrome, Edge and other Chromium browsers): the user picks
  `design/drift-decisions.json` once and allows writing. The page reads the
  file again, merges the new choices by code token, DS token and mode, and
  writes it, so choices the agent saved meanwhile are kept.
- **Download file** or **Copy** (any browser): the merged file is downloaded
  or copied. Merge it with
  `$KK kkdesign_code decide --project "$PROJECT" --import FILE --write`.

After a save, rebuild the page with `drift --html`. Do not edit the page by
hand; it is regenerated.

## When to use it

- In `design`, before choosing tokens for a new screen, run `drift` when
  `design/code-index.json` exists. Prefer DS tokens the app already uses. For a
  DS token the design needs whose row is `open` or `stale`, tell the user which
  value the app ships, ask once which side wins and record it with `decide`.
  Do not ask again for a `decided` row. Bind the DS token in every case; for a
  `code` choice, note in the task that the design uses the DS token while the
  app ships another value by the user's choice, and link
  `design/code-drift.html`. Conformance needs no exception for it.
- In `refresh`, when the index exists, offer to rerun `index`, then run
  `drift --html` and show the report next to the plan report, naming rows that
  became `stale` or `resolved`. The code index, the choices and the table are
  not part of the refresh plan and are never written by `apply`.
- `kkdesign_code validate --project "$PROJECT"` checks the index and the
  choices; `kkdesign_project validate` checks them too when they exist.
