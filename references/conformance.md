# Design-system conformance check

`kkdesign_conform` is a rule-based check, with no AI, network or browser, that
compares UI source files with the project's source registry. Use it in
`review` and after building an HTML/React `prototype`, on files the user
selected. It reads files and prints a report; it never edits them.

```sh
$KK kkdesign_conform check --project "$PROJECT" "$PROJECT/src" --format json
```

`$KK` is the launcher from [helpers.md](helpers.md). Paths are files or
directories inside the project; `--files-from FILE` (or `-` for stdin) adds one
path per line. The registry is `PROJECT/design/sources.json` (`--registry` for
another file); the config is `PROJECT/design/conformance.json` when it exists
(`--config` for another file). `kkdesign_conform rules` lists the rules.

## Rules

| Rule | Default | Finds |
|---|---|---|
| `raw-color-has-token` | warning | A hex, `rgb()`, `hsl()`, `oklch()` or `oklab()` literal equal to a registry color token value (any mode, aliases followed). The finding names the token. |
| `color-off-palette` | note | A color literal that matches no registry color token. |
| `spacing-off-scale` | warning | A px/rem (or React unitless) `margin`, `padding` or `gap` value that is not a spacing token value. `0`, `auto`, `var()`/`calc()` and %, em, vw are not checked. |
| `component-outside-ds` | warning | A JSX/Vue/Svelte component imported from a package that is not a declared DS module. Relative imports are the project's own components and are not flagged. Not run on Swift or Kotlin. |

Files: `.css .scss .less .pcss .html .htm .js .jsx .ts .tsx .mjs .cjs .vue
.svelte .swift .kt`. CSS custom property (`--x: #fff`) and preprocessor variable lines are
token definitions and are skipped. HTML is checked in `<style>`, `style=""` and
color attributes (`fill`, `stroke`, ...); scripts in string literals, style
objects and CSS-in-JS templates. `node_modules`, `dist`, `build`, `.next`,
`coverage`, `vendor`, `.git`, `.kkdesign-kit` and minified files are skipped.

Swift and Kotlin files are read with patterns, not compiled. Color rules check
color calls: `Color(red:green:blue:)`, `UIColor(red:...)`, `Color(hex:)`,
`Color(white:)` and `#colorLiteral` in Swift; `Color(0xAARRGGBB)`,
`Color(red, green, blue)`, `parseColor` and `toColorInt` in Kotlin. The finding
shows the call and its hex. The spacing rule checks literal numbers in SwiftUI
`.padding(...)` (with edges or `EdgeInsets`) and stack `spacing:`, and literal
`.dp` values in Compose `padding(...)`, `PaddingValues(...)` and
`Arrangement.spacedBy(...)`; `pt` and `dp` count as px. Type- and file-level
constants and Material color scheme arguments are token definitions and are
skipped; constants inside SwiftUI views are checked. Values from variables
(`Spacing.md`, `Color.brand`) are not findings. `Pods`, `Carthage`,
`DerivedData`, `.build`, `.swiftpm` and `.gradle` are skipped too.

A rule that has no input is not run, and the report says why: color rules need
a color token with a readable value; the spacing rule needs tokens whose id or
name has `space`, `spacing`, `spacer`, `gap` or `gutter` (or a Figma `GAP`
scope), or `spacing.scale` in the config; the component rule needs
`components.modules`.

## Config: `design/conformance.json`

The user writes this file; the kit never creates it. Every key is optional.
Example: [conformance.json](../examples/conformance/conformance.json).

```json
{
  "schemaVersion": "1.0.0",
  "kind": "conformance-config",
  "rules": {"color-off-palette": "off"},
  "include": ["src/**"],
  "exclude": ["src/legacy/**"],
  "spacing": {"scale": ["4px", "8px"], "allow": ["1px"], "remBase": 16, "properties": ["inset"]},
  "colors": {"allow": ["#000000"]},
  "components": {"modules": ["@acme/ui", "@acme/ui/*"], "allow": ["Icon"], "allowModules": ["@acme/router"]},
  "ignore": [{"path": "src/print.css", "rules": ["color-off-palette"], "values": ["#000"], "reason": "Print uses black"}]
}
```

- `rules` sets a level (`error`, `warning`, `note`) or `off` per rule.
- `spacing.scale` replaces the scale read from tokens; `allow` adds values.
- `components.modules` are glob patterns matched against the import text.
  React, Next, Vue, Svelte, React Native and router packages are always allowed.
- `hook` (`enabled`, `level`) controls the optional hook below for this project.
- `drift` (`componentPrefixes`, `exclude`) is read only by `kkdesign_code drift`;
  see [code-index.md](code-index.md#drift).
- `ignore` is the exception list. Each entry needs a `reason` and at least one
  of `path` (glob), `rules`, `values`. Matches move to `suppressed`.

In a file, a comment holding `kkdesign-conform-ignore-line`,
`kkdesign-conform-ignore-next-line` or `kkdesign-conform-ignore-file`,
optionally followed by rule ids, suppresses findings in the same way.

## Output and exit codes

`--format json` (default) prints a `conformance-report`: `inputs` (counts and
spacing scale), `rules` (level, enabled, reason when not run), `files`
(`checked`, `skipped` with reasons), `findings`, `suppressed` and `summary`.
Each finding has `ruleId`, `level`, `path` (project-relative), `line`,
`column`, `endColumn`, `value`, `message`, `fingerprint` and, where there is
one, `suggestion` (matching tokens, or nearest scale steps).
`--format sarif` prints SARIF 2.1.0 for code scanning or an editor;
`--format text` prints one line per finding. `--output FILE` writes a new file.

| Exit | Meaning |
|---|---|
| 0 | No finding at or above `--fail-on` (default `warning`; `none` always 0). |
| 1 | At least one such finding. |
| 2 | Bad arguments, registry or config. |

Unsupported, missing, excluded or outside-project paths are listed in
`files.skipped`, not errors, so a caller can pass any edited file.

## Optional hook (off by default)

The kit enables no hook. On the user's explicit request, a PostToolUse hook can
run this check on each UI file the agent writes and give the findings back to
the agent as context. It never blocks or undoes an edit, exits 0, and does
nothing for files outside a project with `design/sources.json`, unsupported
file types, notes-only results (default level `warning`) or a project whose
config has `"hook": {"enabled": false}` (`"level"` picks the lowest level
shown). An invalid config is reported to the agent instead of findings.

Add or update it with the helper, which keeps other hooks in the file and
replaces an older kkdesign_conform entry:

```sh
$KK kkdesign_conform hook-config --harness claude --write "$PROJECT/.claude/settings.local.json"
$KK kkdesign_conform hook-config --harness codex --write "$HOME/.codex/hooks.json"
```

Without `--write` it prints the JSON to add by hand; `--remove FILE` takes it
out. The command holds this installed copy's absolute path, so:

- Claude Code: use `.claude/settings.local.json` (not committed) or
  `~/.claude/settings.json`. Matcher `Write|Edit|MultiEdit`; the hook reads
  `tool_input.file_path`.
- Codex: use `~/.codex/hooks.json` (or a trusted project's
  `.codex/hooks.json`), then review and trust it in `/hooks`; Codex runs no
  untrusted hook and asks again after any change. Matcher
  `apply_patch|Edit|Write`; the hook reads the file names in the patch.
- After updating the kit, run the same `--write` again: the old path stops
  working, and the agent shows the hook's error until it is replaced.
- Windows (`--platform windows`, the default there) writes a Windows
  PowerShell 5.1 launcher command; it is not yet verified on a Windows agent.

## Reporting

A finding is evidence about source text, not a visual or DS review: values set
at runtime, through theme objects, utility classes, named colors or color
functions other than `rgb()`, `hsl()`, `oklch()` and `oklab()` are not seen,
and a clean report is not a pass. In a review, cite the finding with its file
and line and check it against the rendered target before calling it a defect. To keep it with a prototype task, save the JSON report outside
`design/tasks` and record it as `audit` evidence.
