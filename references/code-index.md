# Code index and DS drift

`$KK` is the helper launcher from [helpers.md](helpers.md).

The DS registry (`design/sources.json`) records the design system as declared.
The shipped app often differs: it keeps old values, wraps DS parts, or adds
tokens the DS never had. `kkdesign_code` reads the tokens the app's code
declares into `design/code-index.json` and reports where they drift from the
DS. The index is kept apart from the registry on purpose: the DS stays the
reference and the code is what gets compared with it. Merging code values into
the registry would make the conformance check compare code with itself.

The index is optional. `init` asks once whether to make it (see
[project-kit.md](project-kit.md#code-index-optional-ask-once)); the user can ask
for it any time later.

## What is read

Reading is static: no file is executed, imported or built. Coverage is always
`partial`, and each root lists what it could not read under `limitations`.

| Platform | Files | Modes |
|---|---|---|
| `web` | CSS custom properties in `:root`, `html`, `:host`, `body` or a theme selector, and SCSS/Less variables, in `.css .scss .less .pcss` | A selector or media query that names `dark` gives mode `dark` |
| `ios` | Asset-catalog colors: `*.xcassets/**/*.colorset/Contents.json` | The dark luminosity appearance gives mode `dark` |
| `android` | `<color>` and `<dimen>` in `res/values*/*.xml` | `values-night` gives mode `dark` |

Not read yet: JS/TS theme objects and CSS-in-JS, Swift/SwiftUI and
Kotlin/Compose code, component inventories, custom properties scoped to
component selectors, high-contrast or system asset colors, and Android
qualified folders other than `values-night`. Build folders (`node_modules`,
`build`, `Pods`, `DerivedData`, `.gradle`, ...) and symbolic links are skipped.

Aliases (`var(--x)`, `$x`, `@color/x`) are followed to their value inside the
same root and recorded under `aliasOf`. Android `#AARRGGBB` colors are stored as
`#rrggbbaa`.

## Index

Pick the app's code folders with the user. Paths are project-relative; give one
`--platform` per `--root`, in order:

```sh
$KK kkdesign_code index --project "$PROJECT" \
  --root web/src --platform web --root ios/App --platform ios
```

The output is a preview: token counts per root, tokens added, removed and
changed since the last index, files skipped and why, and limitations. Show it,
then run the same command with `--write` to save `design/code-index.json`.
`--include` and `--exclude` take project-relative globs for the given roots.

Running `index` with no `--root` rescans the stored roots. Giving some roots
rescans only those and keeps the others.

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
`design/conformance.json` (default 16). A code value matches when it equals any
value of the DS token in any mode.

| Finding | Meaning |
|---|---|
| `valueMismatch` | Same name as a DS token, different value. |
| `nameDiffers` | Same value as a DS token, another name: probably the same token. |
| `codeOnly` | A value no DS token has. |
| `dsUnused` | A DS token no code token matches by name or value. |

`nameDiffers` and `dsUnused` are hints, not verdicts, because the index is
partial. Do not rename tokens, change the DS or edit code from this report
without the user's decision. When the code has dark values and the registry has
no modes, the report says so in `limitations` instead of guessing.

## When to use it

- In `design`, before choosing tokens for a new screen, run `drift` when
  `design/code-index.json` exists. Prefer DS tokens the app already uses; when
  the closest DS token is in `valueMismatch`, tell the user which value the app
  ships and ask which one the design should follow.
- In `refresh`, when the index exists, offer to rerun `index` and show the
  `drift` report next to the plan report. The code index is not part of the
  refresh plan and is never written by `apply`.
- `kkdesign_code validate --project "$PROJECT"` checks the file;
  `kkdesign_project validate` checks it too when it exists.
