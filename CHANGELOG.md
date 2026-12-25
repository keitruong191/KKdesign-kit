# Changelog

## Unreleased

- **Start a project from shadcn/ui.** `init` now asks whether you have a
  design system, want to start from shadcn/ui or have none yet. The new
  `kkdesign_systems` helper fetches shadcn/ui 4.24.1 from its own repository,
  and the type, spacing and shadow scales it builds on from Tailwind CSS
  4.3.0, only after you agree to the listed files. The kit ships addresses and
  checksums, not the design system. The foundation always comes whole; you
  choose the components, and the ones they need come along.
- **Your brand color in the foundation.** One hex color sets primary, focus
  ring and sidebar colors in light and dark, with readable text on each, and
  a preview page shows the result. You can change it later (`brand`) or fetch
  more components (`add`) without losing it. See
  [design systems](references/design-systems.md).
- **`oklch()` and `oklab()` colors are read**
  ([issue #75](https://github.com/keitruong191/kkdesign-kit/issues/75)). The
  conformance check and the code index skipped them without a word, although
  `oklch()` is the default color format of shadcn/ui and Tailwind CSS v4. Both
  now convert them to sRGB, in CSS, Tailwind `[...]` classes, token strings and
  DTCG `oklch`/`oklab` values, so off-palette colors are reported and matching ones name their token. An `oklch()` or `oklab()`
  literal may differ from the token by one step per channel, because such
  values are usually rounded. Projects that use these colors can see new
  findings.
- **Web components exported in a list are indexed**
  ([issue #78](https://github.com/keitruong191/kkdesign-kit/issues/78)). The
  code index skipped `export { Card, CardTitle }` and `export default Card`,
  so an app built on shadcn/ui looked as if it used no DS component. Both are
  read now. Parts such as `CardHeader` beside a matched `Card` are counted in
  the drift report instead of being listed as "only in code". React contexts
  are no longer indexed as components. Run `kkdesign_code index --write` again
  to update an existing index.
- **Component tree for web apps**
  ([issue #79](https://github.com/keitruong191/kkdesign-kit/issues/79)). The
  code index now records which JSX/TSX component uses which, pages included.
  `kkdesign_code tree --component Page` prints what a screen is made of and
  `--used-by Button` where a component is used. The tree is printed on demand,
  not stored. The index schema is now `1.2.0`; older indexes are still read and
  get the relations with the next `index --write`. See
  [code index](references/code-index.md#component-tree).
- `rgb()` and `hsl()` with underscores, as in `bg-[rgb(36_87_166)]`, are
  checked too.

## 0.10.0 — Parallel agents for large reviews and prototypes

Install commands use the release tags `v0.10.0-claude` and `v0.10.0-codex`;
the commits are listed on the GitHub release.

- **Two packaged agents.** The Claude Code plugin now ships
  `kkdesign-kit:kk-reviewer`, which reviews one flow, platform or lens and
  cannot edit files, and `kkdesign-kit:kk-designer`, which edits only the
  HTML/React prototype files of one flow that the main agent gives it. Both
  return JSON that the main agent merges.
- **Codex.** Codex plugins cannot ship agents, so the same agents come as
  `templates/codex-agents/kk_reviewer.toml` and `kk_designer.toml` to copy
  into `.codex/agents/`.
- **[Parallel agents guide](references/parallel.md).** When to split (and to
  ask the user first, since each agent costs tokens), how to brief each
  agent, how the main agent merges findings into one report, and why the main
  agent stays the only one that writes task records, evidence and shared
  files. Parallel editing of Figma is not supported yet.
- **No model is pinned.** The agents use the main agent's model or the one the
  user set. A first check on the kit's synthetic review fixtures found the
  same seeded defects with Haiku, Sonnet and Opus.

## 0.9.3 — A drift report that fits real apps

Install commands use the release tags `v0.9.3-claude` and `v0.9.3-codex`;
the commits are listed on the GitHub release.

[Issue #66](https://github.com/keitruong191/kkdesign-kit/issues/66): fixes
from a first real run of `drift` on two Swift apps.

- **App-logic numbers are no longer read as spacing.** A Swift number whose
  name also speaks of paging, limits, counts, batches, pixels, caches or
  timeouts (`pageSize`, `maxPixelSize`, `streamingBatchSize`) is skipped,
  even when the name holds `size`. The root's limitations say so.
- **Leave tokens out of drift.** `drift.exclude` in `design/conformance.json`
  takes globs on code token or component names or ids; the report counts
  what it left out.
- **Prefixed components match the DS.** `drift.componentPrefixes` (for example
  `["XX"]`) strips the app's own prefix, so `XXButton` matches "Button".
  Matching also ignores a trailing `Wrapper`, `Container` or `Selector`,
  treats "Drop Down" and "Dropdown" as one name, and matches the last part of
  a DS name such as `Forms/Dropdown`. When few components match and most
  share a leading capital prefix, the report names it as a candidate.
- **Swift semantic tokens are read.** One-expression computed properties
  (`static var primary: Color { .neutral900 }`), light/dark helpers
  (`.adaptive(light:dark:)`, `Color(light:dark:)`, which give a default and a
  dark value) and token tables written as a `switch`
  (`func spacing(_ t: SpacingToken) -> CGFloat { switch t { case .md: 12 } }`)
  now land in the index. `.neutral900` is looked up the way Swift does: in the
  same type, then in the declared type (`Color.neutral900`).
- **Figma variables to DTCG.** `kkdesign_sources figma-to-dtcg --registry FILE
  --out DIR` turns Figma variables (the kit's own capture data or
  `data.records[].snapshot` snapshots) into a DTCG source with a resolver:
  light/dark becomes the `theme` modifier, other mode sets their own
  modifier, aliases become `{path}`, an alias to a remote copy points at the
  local variable, and an alias with an opacity becomes its resolved color.
  Scan the result as a local source and `drift` sees the DS tokens and their
  dark values. `drift` points at the command when it finds no readable DS
  token.
- **Resolver context files can leave out `$type`.** A context token that only
  changes `$value` keeps the type of the same token in the base set.

## 0.9.2 — Read Swift, Compose and JS themes, and list components

The release that ships 0.9.0, 0.9.1 and 0.9.2 together: 0.9.0 and 0.9.1 were
never tagged on their own. Install commands use the release tags
`v0.9.2-claude` and `v0.9.2-codex`; the commits are listed on the GitHub
release.

Third step of
[issue #61](https://github.com/keitruong191/kkdesign-kit/issues/61): the code
index now reads the places where many apps really keep their tokens.

- **Swift and SwiftUI.** Colors such as `Color(red:green:blue:)`,
  `UIColor(red:...)`, `Color(hex: "#...")` and `#colorLiteral`, and spacing or
  radius numbers in types like `enum Spacing`, are read from Swift files.
  `Color("BrandPrimary")` follows the asset-catalog color of that name.
- **Kotlin and Compose.** `Color(0xFF2457A6)`, `16.dp` and the
  `lightColorScheme`/`darkColorScheme` of a Material theme are read; the dark
  scheme becomes mode `dark`, so light and dark are compared separately.
- **JS/TS themes.** Literal values in `theme.ts`, `tokens.ts`, `*.theme.ts` and
  `tailwind.config.js` are read. Add other files with `--theme-file`.
- **Marked as heuristic.** Swift, Kotlin and JS are read with patterns, not a
  compiler. Those rows say "heuristic" in the report and the table, so you know
  to check the file. Dynamic colors and computed values are listed under
  limitations instead of being guessed.
- **Components.** The index now lists component names (SwiftUI views, public
  `@Composable` functions, exported web components) and the drift report shows
  components only in code and DS components the app does not use. For a
  component only in code you can choose "use a DS component" or "app-specific
  on purpose"; the choice is kept like token choices. Components are compared
  by name only; comparing how they look comes later.
- **Conformance for Swift and Kotlin.** `kkdesign_conform` and the optional
  edit hook now check `.swift` and `.kt` files: raw colors that equal a DS
  token, colors outside the palette, and padding or stack spacing off the
  spacing scale. Token definitions are not reported.
- **Choose what to read.** `--readers` turns readers on or off per root, for
  example `--readers xcassets,components`. Existing 0.9.0/0.9.1 indexes still
  work and are upgraded on the next `index --write`.
- **Desktop apps in the install guide.** `docs/installation.md` now covers
  Codex in the ChatGPT desktop app and Claude Desktop (Code tab, Cowork, Chat).
  Codex in the ChatGPT app was checked on macOS: the CLI install appears in
  **Plugins**, and the menu and doctor run in a chat. See
  `docs/verification/desktop-apps.md`. The Claude Desktop Code tab was checked
  too: the 0.8.0 menu rendered in a local session.

## 0.9.1 — Compare code and DS side by side, and keep your choices

Not tagged separately; shipped in 0.9.2.

Builds on the 0.9.0 drift report
([issue #61](https://github.com/keitruong191/kkdesign-kit/issues/61)).

- **Comparison table.** `kkdesign_code drift --html` writes
  `design/code-drift.html`: a page you open in any browser that shows, for each
  token that drifts, the code value and the DS value side by side with color
  swatches, how far apart they are, which side you chose and what is left to
  do. It needs no network, so you can commit it and share it.
- **Choose right in the table.** Each row has a menu (code wins, DS wins, keep
  both on purpose) and a reason box. Press **Save choices** in Chrome or Edge
  to write `design/drift-decisions.json` directly; in other browsers download
  or copy the file and run `kkdesign_code decide --import`. Nothing is written
  until you press a button.
- **Your choice is remembered.** Tell the agent "code wins", "DS wins" or "keep
  both on purpose" for a token, and `kkdesign_code decide` keeps it in
  `design/drift-decisions.json` with the date, your reason and both values at
  that moment. The agent stops asking about that token. The kit still never
  edits your code or your DS: the to-do is yours.
- **Designs stay on the DS.** New designs always use the DS token, even when
  you chose "code wins"; the table and the task explain why the design differs
  from the app.
- **Refresh keeps it current.** When a value changes after you chose, the row
  asks you to confirm again instead of applying the old choice. When you fix
  the drift, the row moves to "resolved" and stays as a record.
- **Light and dark compared separately.** Each code mode is now compared with
  the same DS mode, so a light value that only matches the DS dark value is
  reported. This can show drift that 0.9.0 missed.

## 0.9.0 — See where the app drifts from the DS

Not tagged separately; shipped in 0.9.2.

A new feature, so the middle number goes up. First phase of
[issue #61](https://github.com/keitruong191/kkdesign-kit/issues/61).

- **Code index (optional).** The new `kkdesign_code` helper reads the tokens
  your app's code declares and keeps them in `design/code-index.json`: CSS
  custom properties and SCSS/Less variables on the web, asset-catalog colors on
  iOS, and `colors.xml`/`dimens.xml` on Android, with dark values as mode
  `dark`. Nothing is run or built; files are read as text. The index is kept
  apart from `design/sources.json`, so the DS stays the reference.
- **Drift report.** `kkdesign_code drift` compares the code with the DS and
  lists tokens with the same name but another value, the same value under
  another name, values the DS does not have, and DS tokens the code never
  uses. `TextPrimary`, `text_primary` and `--color-text-primary` count as the
  same name as `color.text.primary`.
- **Where it shows up.** `init` asks once whether to index the code (default
  no); `refresh` offers to rerun it and shows the drift next to the plan
  report; `design` checks the drift before choosing tokens. `kkdesign_project
  validate` checks the index when it exists, and the agent pointer block
  mentions it.
- **Not yet.** Swift/SwiftUI and Kotlin/Compose code, JS/TS theme objects,
  component lists and conformance checks on `.swift`/`.kt` files come in the
  next phases. Each root says what it could not read.

## 0.8.0 — Index screens and flows

A new feature, so the middle number goes up. Install commands use the release
tags `v0.8.0-claude` and `v0.8.0-codex`; the commits are listed on the GitHub
release.

- **Screen and flow index (optional).** The new `kkdesign_screens` helper reads
  the Figma MCP `get_metadata` output of the pages you pick and writes
  `design/screens.json`. Each section is a flow and each frame directly on a
  page or in a section is a screen, with its page, section path, size, link and
  the state its name shows (`Login · Error` is an error state). `init` still
  indexes only the design system; the agent asks once whether to index screens
  too, and you can run it any time later.
- **Find reference screens without searching the file.** `kkdesign_screens find
  --flow login` lists the login flow's screens and their states; `--query`
  searches screen, section and page names in any language, accents ignored.
  The design workflow looks here before searching Figma and reads each hit live
  before using it.
- **The index stays current.** Running `index` again compares only the pages you
  scanned. A screen whose node id changed is relinked when exactly one new
  screen has the same name and section, or the same section, position and size;
  the old id is kept in `previousIds`. A same-named screen in another section,
  or several candidates, is listed for you to confirm (`--link OLD=NEW`).
  Deleted screens are marked `missing` instead of disappearing; `--prune`
  removes them. Nothing is written without `--write`.
- **What a flow still lacks.** `kkdesign_screens gaps --flow login` groups the
  flow's screens by name without the state part and lists, per screen, which
  of loading, empty and error it has no frame for. `--task` takes the required
  and not-applicable states from a task instead, `--require` names them.
  Empty placeholder frames are listed too. A missing state is a question to
  confirm, not a verdict.
- **Where a new screen goes.** `find --flow` returns `nextScreen`: the spot to
  the right of the flow's last screen, in section coordinates, with the usual
  gap and frame size, and whether the section must grow.
- **Re-index one flow.** `index` accepts `get_metadata` of a single section: a
  known section is placed back under its page and parent sections, and its
  deleted screens become `missing`. After a handoff, `kkdesign_task handoff`
  lists created node ids that the index does not have yet (`screenIndex`).
- `validate` also checks `design/screens.json` when it exists, and projects get
  the new `screen-index.schema.json`. The agent pointer block mentions the
  index, so `refresh` updates that block.

## 0.7.1 — Fixes for projects upgraded from 0.5.x

Bug fixes only, so the last number goes up. Reported in issue #50. Install
commands use the release tags `v0.7.1-claude` and `v0.7.1-codex`; the commits
are listed on the GitHub release.

- **Old task files no longer block `refresh`/`apply`.** `validate` used to
  treat every `*.json` under `design/tasks/` as task evidence, so raw
  captures, design-tool readbacks, payloads and unwrapped 0.5.x evidence
  failed with hundreds of errors and blocked every refresh plan. Now only
  `task.json` and files that claim to be task evidence (`kind:
  "task-evidence"` or the task-evidence `$schema`) are checked, in any
  subfolder. Other JSON stays as task history: one warning per task lists
  it, and it cannot be cited as evidence. Nothing in `design/tasks/` is
  rewritten.
- **No more false conflict on `design/lessons-index.json`.** `kkdesign_learn`
  now writes the index with the same sorted keys as `kkdesign_project`, so a
  refresh after `learn author` or `learn supersede` shows it as unchanged. A
  managed JSON file whose content matches and only differs in key order or
  formatting is rewritten in canonical form instead of being reported as a
  conflict.
- **Helpers work when the plugin folder is reached through a symlink.** Some
  multi-profile launchers link a profile's `plugins` folder to
  `~/.claude/plugins`; every helper then failed with `Symlink conflict`. On
  macOS and Linux the package root is now resolved once to its real path, and
  that path must be owned by you (or root) and not changeable by other
  users; if it is not, the error names the resolved path to check. Windows
  still rejects reparse points.

## 0.7.0 — Design-system conformance check

New features, so the middle number goes up. Install commands use the release
tags `v0.7.0-claude` and `v0.7.0-codex`; the commits are listed on the GitHub
release.

### Design-system conformance check

- New helper `kkdesign_conform check` reads UI source files (CSS, HTML,
  JS/TS/JSX/TSX, Vue, Svelte) and the project's `design/sources.json`, with no
  AI or network, and reports raw colors that equal a token
  (`raw-color-has-token`), colors outside the palette (`color-off-palette`),
  margin/padding/gap off the spacing scale (`spacing-off-scale`) and
  components imported from a package that is not a DS module
  (`component-outside-ds`).
- Output as JSON, SARIF 2.1.0 (for GitHub code scanning or an editor) or
  text. Exit code 0 = clean, 1 = findings at or above `--fail-on`, 2 = bad
  input.
- Optional `design/conformance.json` sets rule levels, include/exclude, the
  spacing scale, DS component modules and an exception list where every entry
  needs a reason. `kkdesign-conform-ignore-line` comments suppress one line.
- Guide: `references/conformance.md`; review and web prototype guides point to
  it. Synthetic example in `examples/conformance/`.

### Optional conformance hook

- Off by default; installing the kit still enables no hook.
  `kkdesign_conform hook-config --harness claude|codex --write FILE` adds a
  PostToolUse hook to a Claude Code settings file or a Codex `hooks.json`
  (other hooks are kept; `--remove FILE` takes it out; without `--write` it
  prints the JSON).
- After the agent writes a UI file in a project with `design/sources.json`,
  the hook runs the check on that file and gives warnings back to the agent as
  context. It never blocks an edit and always exits 0. Turn it off for one
  project with `"hook": {"enabled": false}` in `design/conformance.json`.

### Docs

- Codex upgrade steps now cover an older registration named
  `kkdesign-kit@kkdesign-kit-marketplace` (repository added without `--ref`),
  which the previous recipe could not remove.

## 0.6.0 — First stable release

KKdesign-kit is already used on real projects, so 0.6.0 drops the alpha label.
The code is the same as 0.6.0a2; only the version number changes. From here on,
a release that only fixes bugs raises the last number (0.6.1), and a release
with new features or a breaking change raises the middle number (0.7.0).

Install commands use the release tags `v0.6.0-claude` and `v0.6.0-codex`; the
commits are listed on the GitHub release.

## 0.6.0a2 — Refresh report and DTCG 2025.10 prerelease

Phase 6 (P2) of the improvement plan. Install commands use the release tags
`v0.6.0a2-claude` and `v0.6.0a2-codex`; the commits are listed on the GitHub
release.

### Refresh report

- `init`/`refresh` plans carry a readable report: source revisions before and
  after, asset counts, the data keys that changed (old → new value), and the
  tasks (objective, status, screens) and design files that mention a removed
  or changed asset. `kkdesign_project report --plan ID` prints it as Markdown
  or JSON. `apply` refuses a plan whose report was edited.

### DTCG 2025.10 tokens

- `tokens.json` follows the DTCG Format Module 2025.10: `$root` tokens,
  group `$extends`, `$deprecated`, type taken from an alias target, alias
  cycle and type-mismatch errors. Names containing `.`, `{` or `}` are now
  rejected (they were silently flattened before). Unresolved aliases,
  pointers and non-standard types are listed as source limitations.
- `tokens.resolver.json` (DTCG Resolver Module 2025.10) is read as a token
  source; each modifier context, such as a light/dark theme, becomes a mode
  holding only the tokens it changes.
- `kkdesign_sources export-dtcg` writes registry tokens back as DTCG
  `tokens.json` plus a resolver for theme modes; provider-native Figma data is
  listed as skipped, not converted by guess.

### Plugin manifests

- Claude: `displayName`, `homepage`, `repository`, `documentationUrl`,
  `keywords`. No `userConfig` token, `CLAUDE_PLUGIN_DATA` runtime or
  `engines`; the reasons are in `docs/claude-marketplace.md`.
- Codex: keywords, homepage, repository and fuller `interface` fields. The
  `.codex-plugin/plugin.json` layout stays: Codex CLI 0.177.4 loses version,
  interface and keywords with a root-only `plugin.json`
  (`docs/verification/codex-plugin-layout.md`,
  `scripts/smoke_codex_plugin_layout.py`).

## 0.6.0a1 — Figma MCP and browser evidence prerelease

Phase 5 of the improvement plan. Install commands use the release tags
`v0.6.0a1-claude` and `v0.6.0a1-codex`; the commits are listed on the GitHub
release.

### Figma MCP

- New `references/figma-tools.md`: which official Figma MCP tool to use for
  each step (`get_metadata`, `get_design_context`, `get_variable_defs`,
  `get_screenshot`, `search_design_system`, `use_figma`,
  `get_code_connect_map`), and the fallback without MCP. `design`,
  `prototype`, `review` and `init` link to it.
- `kkdesign_sources capture-from-mcp` builds a Figma capture from saved
  `get_variable_defs` and `get_metadata` output, so `init` can read Figma
  tokens on any plan with MCP access, without the Enterprise REST variables
  endpoint. The registry records these sources as `transport: mcp-capture`
  with partial coverage and no modes. Checked against live MCP output from a
  real file.
- Figma source locations no longer need a title segment, so a pasted
  `figma.com/file/KEY?node-id=…` link works.
- `get_metadata` has no component-set tag, so a frame whose children are all
  variant-named components becomes a component set, with `componentSetId`
  and `variantProperties` on its variants. Control characters in layer names
  no longer break parsing.

### Planning and review

- `design` and `prototype` planning has a required state checklist: color
  modes, long and translated text, right-to-left, loading, empty and error.
  Each is planned as required or recorded as not applicable with a reason.
- A new PRODUCT.md has a `## Platform` section (`ios`, `android`, `web`,
  `macos`, `windows`, `adaptive`), filled from `product.platforms` in the
  context or left `not decided`. Review uses it to apply Apple HIG, Material 3,
  Windows or web conventions, and stops reporting a correct native convention
  as a defect.

### Evidence and accessibility

- New evidence types `screenshot`, `a11y-scan` and `code-connect`.
- `scripts/prototype_a11y_check.mjs` captures, per breakpoint, a screenshot,
  an axe-core WCAG 2.2 AA scan and an accessibility-tree snapshot of a local
  HTML/React prototype, plus a keyboard focus walk. It uses the project's own
  Playwright and `@axe-core/playwright`, installs nothing, accepts only
  `file:` and loopback URLs, and marks its output `evidence-only`.
- React prototypes use Code Connect mappings from `get_code_connect_map` as
  the first candidate for reused components, recorded as `code-connect`
  evidence.
- Review has a WCAG 2.2 AA accessibility focus and lens. The `contrast`
  record now computes the ratio from opaque `#RRGGBB` colors and takes the AA
  requirement from `textClass` (`normal-text`, `large-text`, `non-text`);
  translucent colors or a recorded ratio that disagrees with the colors are
  reported as unassessed.

## 0.5.0a4 — Stability and data integrity prerelease

New version so providers do not keep serving the cached `0.5.0a3` bytes.
The first release with tags: install commands use `v0.5.0a4-claude` and
`v0.5.0a4-codex`, and the commits are listed on the GitHub release.

### Source scanning

- Reject an asset id that `ds.json` and `tokens.json` both define, in any
  category, at scan time. Before, such a scan succeeded and produced a
  registry that `validate` rejected. Duplicate native ids in Figma captures
  and variable payloads are rejected too.
- `kkdesign_sources` now has a CLI: `scan --config PATH [--base DIR]` and
  `validate --registry PATH`, with JSON output and a non-zero exit on error.
- One Figma file-key parser handles branch URLs and `//` in paths. Capture
  and REST share one type-checked variables parser; truncated capture values
  mark coverage `partial`.

### Writes and locks

- One shared atomic write (unique temp file, fsync, replace) for project,
  task, learn and the lessons index. A leftover `task.json.tmp` no longer
  blocks handoff, and evidence can no longer be left truncated.
- Project and learn locks record nonce, host, pid and time, and recover a
  stale lock left by a dead process on the same host without racing a new
  owner. Old lock formats are still recognised.
- Task, evidence and lessons-index files are written with LF line endings on
  every platform.
- `validate` reports the package version from `manifest.json`.

### Project kit

- `init` and `refresh` accept `--agent-pointer AGENTS.md` / `--agent-pointer
  CLAUDE.md`, given only with the user's consent. The plan adds a short block
  between `kkdesign-kit:pointer` markers that points agents to PRODUCT.md and
  DESIGN.md, keeping the rest of the file. `refresh` updates an existing block
  in place. The block is written only on `apply` and can be rolled back.

### CI

- Add a lint job (`ruff check`, `compileall`), Python 3.13 in the test
  matrix, job timeouts, and cancellation of superseded runs.
- Workflows read the version from `manifest.json`; a test keeps
  `install.sh` in step with it.
- A `claude-plugin-validate` job installs a pinned Claude Code CLI and runs
  `claude plugin validate --strict` on the plugin and marketplace manifests
  and on the built Claude marketplace. It needs no login or API key. The
  marketplace manifest gains `metadata.description`, which `--strict` requires.
- A weekly `Scheduled network smoke` workflow (also manual) runs
  `smoke_posix_setup.py` and `smoke_standalone_migration.py` on Linux and
  macOS. They download pinned runtimes but use no credentials, and never run
  on pull requests.
- A new `Marketplace release tags` workflow, after approval, creates
  `v<version>` on the canonical source commit and `v<version>-claude` and
  `v<version>-codex` on the published snapshots, then a draft release listing
  them. It first checks that both snapshots' provenance, catalogs and source
  agree on one version and that `main` contains the source commit, and it
  refuses to move an existing tag. The historical portable release workflow
  creates no tags, so the "do not dispatch it" rule still holds. From the next
  release, install commands will use these tags; `0.5.0a3` has none. Codex CLI
  0.177.4 was measured accepting a tag as `--ref`.

## 0.5.0a3 — Setup integrity fix prerelease

### Setup bundle integrity

- Ignore Claude Code's per-process `.in_use/<pid>` lock markers when verifying
  an installed bundle. Setup on an intact `0.5.0a2` plugin cache failed with
  `Bundle integrity or version mismatch` because the marker was hashed as an
  unexpected file. Only regular files directly under the top-level `.in_use/`
  directory are excluded; any other extra or modified file still fails.
- New version so providers do not keep serving the cached `0.5.0a2` bytes.
- Published `review/codex-0.5.0a3` and `review/claude-0.5.0a3` snapshots built
  from source commit `df2e7ab`. Their distribution commits are `000139…`
  (Codex) and `657594…` (Claude Code); install and upgrade guides pin those
  distribution commits, not the source commit. The `0.5.0a2` refs remain
  unchanged for historical review.

### Marketplace upgrade guidance

- Separate new installation from existing-source migration in the README and
  provider guides. Chain registration and installation with `&&` so a failed
  source change cannot silently reinstall the old snapshot.
- Gate Claude installation on the expected snapshot clone commit (introduced
  for a2; the guides now check the a3 distribution commit `657594…`). Explain plugin
  versus marketplace declaration scopes; the user-scope upgrade retains plugin
  data and ends disabled until explicitly enabled.
- Extend the opt-in remote marketplace probe with prior-source inputs for real
  old-to-new migration, disabled-state handling and compatible runtime reuse.
  These source-only changes do not rebuild or republish frozen a1/a2 snapshots.

### Publication privacy

- Remove internal development sessions from the tracked source tree while
  preserving local copies and Git history. Ignore local assistant state,
  credential/profile files, dependency trees and diagnostics.
- Prune private/local resource paths from canonical package collection, retain
  ordinary public extensions, and fail when a required resource is excluded.
  Reject private resource entries in intact receipted bundles before repackaging.
- Keep published a1/a2 distribution refs and provenance unchanged. This is
  source-only hardening, not a rebuilt or republished `0.5.0a2` snapshot.

## 0.5.0a2 — DS-first interactive prototype prerelease

### DS-first interactive prototypes

- Select Figma, standalone HTML, or React explicitly for prototype requests;
  preserve design/review boundaries and the selected product platform/profile.
- Add bounded project artifacts, inert launch metadata, artifact-only handoff,
  and shared task/evidence validation without requiring Figma for web delivery.
- Preserve user-owned React runtime trees during refresh while validating actual
  delivered artifacts. Include synthetic token/spec and optional code-DS inputs.
- Record real browser-flow verification separately from native harness/Figma
  acceptance, remaining native scope failures, and human design approval.
- Isolate dispatcher-backed prototype tests from developer HOME/cache using the
  existing verified-runtime fixture and Windows ACL setup. Retain fail-closed
  startup and distinguish artifact rejection from an unconfigured runtime.

## 0.5.0a1 — Marketplace and Setup preview history

### Persistent marketplace review sources

- Publish separate built Codex and Claude Code review snapshots in the existing
  public repository, with canonical revision, artifact hashes and file inventory.
- Replace source placeholders with native commands for actual review refs;
  record immutable distribution revisions and provider ref/lifecycle limits.
- Verify remote native install, fresh-session discovery, cache relocation and
  removal in clean profiles; keep authenticated menu/human/platform acceptance
  separate from review-source availability.

### Marketplace onboarding and acceptance handoff

- Replace README/installation standalone acquisition with marketplace → agent
  Setup → project workflow guidance for both namespaced provider invocations.
  Keep historical standalone maintenance separate from new-user installation.
- Consolidate actual install/discovery/runtime/helper/lifecycle evidence and
  pending OS/CPU/provider surfaces in one support matrix, without claiming
  full acceptance or treating helper checks as authenticated agent behavior.
- Document actionable consent/network/policy/cache/conflict recovery and a
  practical native/publication/non-dev acceptance checklist with safe feedback.
  Persistent public review sources are now available; production approval and
  observed usability remain pending.


- Add internal macOS Setup without existing Python/Node, using pinned CPython
  3.12.12 artifacts, HTTPS/SHA-256 verification before execution, private
  staging/locking and full bootstrap-cache verification before reuse.
- Preserve system Python, shell settings, plugin files and product data. Reject
  changed runtime files as well as changed interpreters before helper execution.
- Verify actual relocated missing-Python Setup, dependency provisioning, reuse
  and helpers on macOS ARM64. Intel native/provider/human acceptance remains
  separate.

### Standalone migration

- Discover both harnesses' user, explicit project and ancestor standalone
  locations during Setup, with version, ownership and conflict diagnostics.
- Require separate consent for every intact managed copy and verify the native
  plugin, private runtime and actual helpers before deactivation. Retain old
  copies and ledgers outside active discovery, plus historical backups, project
  data and shared runtimes; preserve modified, unmanaged or ambiguous copies.
- Recheck under locks and restore caught partial moves. Pass project and
  migration choices through both OS entrypoints; restart the provider session
  after deactivation. Native human/usability acceptance remains separate.

### Native lifecycle compatibility

- Reuse native runtimes by exact dependency digest and explicit runtime contract,
  independently of provider, package version, plugin root and project. Isolate
  changed contracts in new caches; require Setup consent before acquisition and
  preserve prior environments for other consumers.
- Keep native lifecycle under provider control. Explain enable/disable,
  uninstall cache retention and reinstall verification in the agent; do not
  provision on native installation or run a second installer lifecycle.
- Add regression coverage for changed dependency/contract refusal and retained
  consumer reuse, plus an opt-in two-provider native lifecycle probe using
  isolated profiles, actual updates, real shared runtimes and helper execution.
  Authenticated agent consent/menus/usability remain external acceptance.

### Trusted helper runtime

- Both providers invoke the canonical dispatcher through verified POSIX or native
  PowerShell helper mode, with explicit arbitrary package roots, quoted arguments
  and no system Python, activation or provisioning during helper invocation.
- Verify bootstrap integrity before startup and runtime ownership, requirements
  and receipts before dispatch; reject missing/tampered caches and project
  executable paths. Keep plugin/project bytes unchanged on trust failures.
- Migrate active skill/workflow instructions, including package and extracted
  verification, and OS smoke callers. Exercise the package/verify route through
  unified helper mode without PATH Python; descriptor-free regression fixtures
  remove root provider markers before dispatch. Legacy
  standalone maintainer tooling retains its separate historical prerequisites.
- Native provider sessions and Linux/Windows/Intel acceptance remain pending;
  relocated package execution is separate from native provider discovery.

### Linux runtime

- Extend the canonical internal shell Setup to GNU/Linux, with pinned CPython
  artifacts for GNU libc 2.28+ x86_64/ARM64 and no dependency on system Python,
  Node, venv or ensurepip. Reject unsupported libc/CPU before download.
- Use native SHA-256, ownership/permission checks and deterministic full-tree
  verification in private user storage. Preserve macOS pins/cache receipts;
  migrate packaging, agent instructions and smoke to the shared POSIX entrypoint.
- Native Linux missing-Python and missing-venv/ensurepip acceptance remains
  pending available Linux resources; macOS smoke does not establish Linux support.

### Windows runtime

- Add native Windows PowerShell 5.1 Setup for x64/ARM64, with pinned HTTPS
  CPython acquisition, SHA-256 before extraction/execution, private staging,
  exclusive locking and full inventory checks before reuse.
- Verify Windows ownership, ACLs and reparse-point ancestry in both bootstrap
  and shared runtime readiness; preserve unowned/corrupt caches and respect
  execution policy. No Python/Node, WSL, Git Bash, admin or PATH changes.
- Ship the canonical bootstrap/security helper in both marketplace adapters.
  Add native boundary tests and relocated acquisition/helper smoke; actual
  Windows/provider acceptance awaits resources and is not inferred from macOS.

### Shared Setup changes

- Implement shared explicit Setup with streamed phases, consent before new
  runtime provisioning, a private requirements-matched cache, verification
  receipts and real dependency-backed helper smoke before readiness.
- Reuse verified runtimes without redundant download consent; reject unowned,
  missing or changed runtimes and preserve existing data on errors. Expose
  actionable network, write, local-execution and policy guidance.
- Enable the existing Python helper dispatcher after trusted Setup. Native lifecycle compatibility is implemented; authenticated provider/usability
  acceptance remains separate pending work.

### Earlier packaging changes

- Add native Codex catalog/descriptor packaging from canonical resources, with
  local-executor metadata, isolated lifecycle verification and explicit surface
  limits. Menu/Setup remain readable without Python; Setup is now available with the prerequisites above.

- Add a Claude Code plugin descriptor and private-marketplace catalog sharing
  the canonical root skill and resources, with a deterministic allowlisted
  marketplace builder and integrity inventory.
- Add a readable Setup route and distinguish loaded instructions, runtime
  Setup required and external tools unverified. Plugin helper execution is
  gated on the trusted runtime prepared by Setup.
- Keep install/removal under native provider controls with no install hooks,
  automatic provisioning, standalone fallback or project-data lifecycle changes.
- No public release, official listing, runtime readiness or cross-platform
  native acceptance is claimed by this packaging change.
