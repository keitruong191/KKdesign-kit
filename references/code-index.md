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

`nameDiffers` and `dsUnused` are hints, not verdicts, because the index is
partial. Do not rename tokens, change the DS or edit code from this report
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
