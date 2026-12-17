# Source adapters

`kkdesign_sources.py` reads design-system inputs without executing source content or changing a source checkout. It exports:

- `scan_sources(config, base) -> dict`: scan declarations in order and return a normalized source registry. `base` is the directory containing the user-supplied source configuration.
- `validate_registry(registry) -> list[str]`: return integrity diagnostics (an empty list means the registry's structural checks pass; it is not proof of design correctness or approval).

The runtime uses Python 3.9+ standard-library APIs only. A declaration has an `id` slug, `provider` (`local`, `git`, or `figma`), and `location`. Git may additionally specify `ref` and `subdir`; Figma may specify `nodeIds`. Local and Git locations are project-relative paths from `base`, never absolute paths. Git defaults to `HEAD` and the repository root. A subdirectory selects files at that committed tree path.

## Supported local/Git file formats

A source directory/tree contains `ds.json`, `tokens.json` and/or `tokens.resolver.json` (but `ds.json` and the DTCG files may not both provide tokens). `ds.json` is the normalized interchange format:

```json
{
  "schemaVersion": "1.0.0",
  "tokens": [{"id": "color.brand", "name": "Brand", "data": {"$type": "color", "$value": "#2457A6"}}],
  "styles": [], "components": [], "variants": [], "modes": []
}
```

All five arrays are optional and default to empty. A category present with `[]` has `empty` coverage; an absent category has `undeclared` coverage. Each row requires a unique category-local `id`, a non-empty `name`, and an object `data`. Adapter output retains only these fields plus its `sourceId`; arbitrary source metadata is not propagated.

### DTCG tokens (`tokens.json`, `tokens.resolver.json`)

`tokens.json` is read as the [DTCG Format Module 2025.10](https://www.designtokens.org/TR/2025.10/format/),
a Community Group report rather than a W3C Standard:

- A token is an object with `$value`. Its `$type` is, in order, its own
  `$type`, the type of the token its alias points to, or the closest group's
  `$type`. A token with no type from any of these fails the scan. An alias
  whose own explicit `$type` differs from its target's fails, and so does an
  alias cycle.
- Token IDs are the dot-joined group path. Names must not be empty or contain
  `.`, `{` or `}`. A group's `$root` token keeps `$root` in its ID
  (`color.accent.$root`), matching the `{color.accent.$root}` alias form.
- Token data keeps `$type`, `$value`, `$description`, `$extensions` and
  `$deprecated` (inherited from the group when the token has none).
- Group `$extends` (`"{group}"` or `{"$ref": "#/group"}`) copies the
  referenced group; the extending group's own tokens win. Cycles fail.
- Aliases (`{group.token}`) and `$ref` JSON Pointers are kept as authored,
  never resolved into invented values. Aliases to tokens outside the source,
  pointers that do not resolve or point into another file, and `$type` values
  outside the format are listed in the source's `limitations`.
- An explicit top-level `$modes` object still produces mode assets. It is a
  kit extension, not part of DTCG; modes are never inferred from names or values.

A source can instead carry `tokens.resolver.json`, read as the
[DTCG Resolver Module 2025.10](https://www.designtokens.org/TR/2025.10/resolver/)
(`version: "2025.10"`, `sets`, `modifiers` with `contexts` and optional
`default`, `resolutionOrder`). `$ref` names token files beside it by relative
path (a leading `./` is allowed, `..` is not, with an optional `#/pointer`), `#/sets/<name>`, or, in
`resolutionOrder`, `#/modifiers/<name>`; inline token objects are allowed in
sources. The resolved document with every modifier at its default context gives
the tokens. Each context becomes a mode asset `<modifier>/<context>` whose data
is `{modifier, context, default, tokens}`, where `tokens` holds only the tokens
that differ from the defaults. A modifier without a default is left out of the
base tokens, with a limitation. A `tokens.json` beside a resolver must be
referenced by it. The content hash covers the resolver and every file it reads;
Git sources read them from the selected commit.

`examples/sources/dtcg/` is a synthetic example with aliases, `$root`,
`$extends`, `$deprecated` and a light/dark theme modifier.

### Export to DTCG

`kkdesign_sources export-dtcg --registry design/sources.json --out DIR` writes
the registry's tokens as a DTCG 2025.10 `tokens.json` and, when the registry
has resolver modes, a `tokens.resolver.json` whose modifiers rebuild them. It
never overwrites a file. Only tokens whose data already has `$type` and
`$value` are exported; Figma variables, MCP values and `$modes`/Figma modes
are listed under `skipped` with a reason instead of being converted by guess.
An ID that is both a token and a group prefix (`color` and `color.text`) is
skipped too; use `$root` for the group's own token. Scanning an exported
directory gives back the same tokens and modes. The DTCG spec recommends the
`.tokens.json` extension; rename the file if your tool expects it.

### Figma variables to DTCG

`kkdesign_sources figma-to-dtcg --registry FILE --out DIR` converts Figma
variables into a DTCG 2025.10 source: `tokens.json`, `tokens.resolver.json`
and one `contexts/<modifier>-<context>.json` per mode. It reads the kit's own
Figma variable data and registries whose tokens hold Figma snapshots in
`data.records[].snapshot`, and never overwrites a file. The rules are fixed,
so the same input always gives the same files:

- The default mode of each collection is the base value. Every other mode of a
  multi-mode collection becomes a context of a resolver modifier, holding only
  the tokens whose value differs there. A collection with light/dark modes is
  the modifier `theme`; others are named after the collection. Context names
  drop a trailing "mode" (`Light mode` → `light`).
- `VARIABLE_ALIAS` becomes `{path}`. An alias to a remote variable that has a
  local copy of the same name points at the local one; the remote copy is
  skipped.
- An alias with an opacity has no DTCG form, so it becomes the resolved color
  of that mode with `alpha`.
- COLOR → `color` (sRGB components plus `hex`), FLOAT → `dimension` in `px`
  (`fontWeight` with the `FONT_WEIGHT` scope, `number` with only `OPACITY`),
  STRING with the `FONT_FAMILY` scope → `fontFamily`. Other strings and
  booleans are skipped with a reason.
- Names split on `/`; a trailing ` (...)` is dropped unless that would collide;
  a token that is also a group moves to `$root`. The variable id, name and
  collection stay in `$extensions.com.kkdesign.figma`.

Declare the output directory as a local source to scan it. In any resolver
source, a context token that only changes `$value` keeps the `$type` of the
base token. `examples/figma-variables/` is a synthetic input with every case.

Local source directories reject symlink path components and symlink source files. Paths cannot be absolute or traverse outside `base`. Git first resolves the selected ref to an immutable commit, then uses argument-vector `git show` reads from that exact commit with inherited `GIT_*` variables removed. It does not check out files or run source scripts/hooks. A Git source is still local and must remain under `base`.

Example Git declaration (the repository must already exist under the config
directory; cloning/fetching/authentication is an explicit external step):

```json
{"sources":[{"id":"committed-ds","provider":"git","location":"repository","ref":"HEAD","subdir":"tokens"}]}
```

This reads committed `tokens/ds.json` and/or `tokens/tokens.json`. Dirty working
files are ignored. Git revision changes are ordinary refreshes; changing provider,
repository location or selected subdirectory needs an explicit migration plan.

Normalized asset data rejects credential-like object keys, credential-bearing URLs, and common absolute machine-path forms. Diagnostics identify the field path but never echo values. This is a best-effort persistence guard, not exhaustive secret detection; review input exports before storing them.

## Figma

Figma locations must be credential-free HTTPS URLs in the `www.figma.com/design/KEY[/title]` or `/file/KEY[/title]` form; query strings such as `node-id` are dropped from the stored location. Reads use the REST file and local-variable GET endpoints with an eight-second timeout and a 10 MiB per-response ceiling. Set `FIGMA_ACCESS_TOKEN` in the process environment; the token is never put in the registry, source location, or error text. `nodeIds` restricts the file request, subject to Figma's inclusion of ancestors and dependencies. Native component/set identities, property definitions and observed variant properties are retained. File style maps provide metadata, not resolved style definitions. Inaccessible variables produce `unavailable` coverage and explicit limitations.

The [file endpoint](https://developers.figma.com/docs/rest-api/file-endpoints/) is not a guaranteed exhaustive published-library inventory. Its components, variants and styles are reported as partial metadata. The [local variables endpoint](https://developers.figma.com/docs/rest-api/variables-endpoints/) requires an eligible Enterprise full member and `file_variables:read` permission. Variable modes preserve both native collection ID and mode ID; the composite registry identity `<collectionId>/<modeId>` avoids collisions across collections without inventing a Figma import key. Provider metadata never proves importability or live rendering.

### Offline Figma captures

For deterministic/offline ingestion, a `figma` declaration keeps its canonical Figma URL in `location` and may specify a project-relative `capture` JSON file. The file has `schemaVersion: "1.0.0"`, `kind: "figma-capture"`, native `fileKey`, optional `version`/`lastModified`, native `document`, arrays `components`, `componentSets`, and `styles`, and optional `variables` containing `variables` and `variableCollections` as arrays or ID-keyed objects. Native camelCase and snake_case IDs are accepted. Optional `captureCounts`, `missingNodeIds`, and `unavailableProperties` preserve evidence of incomplete capture: short inventories, unavailable properties, and missing nodes are marked `partial`, missing variables `unavailable`, omitted categories `undeclared`, and explicitly empty arrays `empty`. Records preserve only whitelisted native fields as asset data; asset IDs are selected from native `node_id`, `nodeId`, `id`, or `key` fields (no substitute IDs are generated). Missing `version` is stated as `unknown` and recorded as a limitation; the canonical file content hash remains available. Captures are read-only inputs and must themselves be produced through an authorized workflow. `examples/sources/figma-capture.json` is fabricated public test data, not an export.

The bundled `scripts/figma_capture.js` is a static read-only Plugin API exporter.
Set `FIGMA_NODE_IDS` to the explicitly authorized source nodes before executing it
in an authenticated Figma context. It makes no document mutations. Styles and
variables are capped at two each by default for bounded bridge responses; change
the explicit limits only when the transport can return the complete result.
Capture counts, unavailable properties, missing nodes and serialization limits
remain visible. Capture ingestion retains supported native style values and
component variant/property definitions and verifies `fileKey` against the
declared URL. REST revision is unknown when the Plugin API cannot expose it;
content hashes are not fabricated REST versions. Private captures stay outside
this repository; only the synthetic capture example is bundled.

### Captures from Figma MCP output

`kkdesign_sources capture-from-mcp --location URL [--variables FILE] [--metadata FILE] --out FILE`
turns saved output of the official Figma MCP server into a capture, so `init`
can read Figma tokens without the Enterprise-only REST variables endpoint. The
workflow is in [Figma tools](../references/figma-tools.md).

- `--variables` is the `get_variable_defs` text: a JSON object of variable or
  style name to resolved value. Each entry becomes a token whose ID and name are
  the Figma name and whose data is `{"resolvedValue": ...}`. MCP gives no native
  variable IDs, collections or modes, so none are invented.
- `--metadata` is the `get_metadata` XML. `symbol` elements (Figma's tag for a
  component) and `component` elements become components, keeping their native
  node `id` and `name`. Live output (checked December 2026) has no tag for a
  component set: it is a `frame` whose children are variant components named
  `Prop=Value, Prop=Value`. Such a frame becomes a component set, its children
  get `componentSetId` and parsed `variantProperties`, and a limitation says the
  set was inferred. A `component-set` element is also accepted. Other
  elements, including `instance`, are ignored, and the command notes when no
  component was found. Control characters that Figma allows in layer names
  but XML forbids are removed, with a count in the limitations. Text after the
  XML (Figma appends a usage note) is ignored. DOCTYPE and ENTITY declarations
  are rejected.
- The output has `origin: "figma-mcp"` and is checked like any capture
  (file-key match, credential and path guards). The command refuses to
  overwrite an existing file.

Scanning an MCP capture gives `transport: "mcp-capture"`, revision `unknown`
(content hash is the revision evidence), `partial` tokens/components/variants
because the output covers only the selected nodes, and `unavailable` modes.
Plugin API captures may set `origin: "figma-plugin"` (the default); other
origins are rejected.

The token reader does not execute Style Dictionary, JS, CSS or Swift sources.
Tokens and components declared in app code (CSS, JS/TS themes, Swift, Kotlin,
asset catalogs, Android resources) are indexed separately by `kkdesign_code` into
`design/code-index.json`, not into this registry; see
[Code index and DS drift](../references/code-index.md).

## Registry and precedence

The result has `schemaVersion: "1.0.0"`, `kind: "source-registry"`, five merged asset lists, ordered per-source snapshots, `precedence: "later-source-wins"`, and `overrides`. Each snapshot contains `id`, `provider`, credential-free `location`, provider revision, SHA-256 `contentHash`, UTC `capturedAt`, category `coverage`, `limitations`, and its own normalized assets. Asset identity is the source's native ID (Figma) or declared logical ID/path (local interchange/DTCG); same identity in a category is overlaid by the later source. Each overlay adds an `{category,id,fromSourceId,toSourceId}` record. Do not use `capturedAt` to compare source identity or determine whether design inputs changed.
Coverage values are `available`, `empty`, `partial`, `unavailable`, or `undeclared`; `partial` and `unavailable` always have limitations explaining the incomplete source. Snapshot integrity includes typed provenance, per-source asset ownership, category-local ID uniqueness, and exact recomputation of merged assets and overrides from ordered snapshots.

Example inputs in `examples/sources/` are entirely synthetic. They demonstrate local inputs and a later-source token override; they contain no private Figma data or credentials.
