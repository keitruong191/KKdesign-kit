# Initialize and refresh a project kit

`$KK` is the helper launcher from [helpers.md](helpers.md).

## Inputs and authority

1. Resolve the selected project, declared source config and optional scoped
   context file. Inspect existing PRODUCT.md, DESIGN.md, `design/profiles/`,
   canonical lessons and task history. Do not infer product capabilities from DS
   examples, or macOS rules from iOS/Android references.
2. Read [source adapters](../docs/source-adapters.md) for exact formats and
   capabilities. Only scan declared sources. For a Figma library without an
   Enterprise plan, build the source from Figma MCP output as in
   [Figma tools](figma-tools.md#building-init-sources-from-mcp-output).
3. Read [project lifecycle](../docs/project-kits.md) for context provenance and
   plan inspection. Missing facts stay open; ask only about unresolved decisions
   that materially change product/platform/surface scope. Pass confirmed
   platforms as `product.platforms` in the context so PRODUCT.md gets its
   `## Platform` section. Operate/Read/Persuade/
   Experience belong to the surface/task, not a global product default.

## Which design system

On `init`, when the user has not named a source, ask once which one applies:

1. They have a design system: declare it as a source, as below.
2. They want a ready one: offer shadcn/ui (web) and follow
   [design systems](design-systems.md). It ends with a source config for this
   `init`.
3. Neither yet: `init` needs at least one source, so leave it for later. Say
   that `review` and a quick HTML prototype work without it.

Do not offer option 2 unprompted when the project already has sources.

## Plan, inspect, authorize

```sh
$KK kkdesign_project init --project "<PROJECT>" --sources "<SOURCE_CONFIG>"
$KK kkdesign_project refresh --project "<PROJECT>" --sources "<SOURCE_CONFIG>"
```

Both commands stage a reviewable plan, not an implicit write authorization.
Show the user the plan's `report` (Markdown: source revisions, asset changes
with old and new values, affected tasks and screens, conflicts) before asking
to apply; `$KK kkdesign_project report --project "<PROJECT>" --plan "<PLAN_ID>"`
prints it again. Add coverage limits and migration requirements from the plan.
A source relocation/replacement needs an explicit migration reason; preserve old
source history, lesson IDs, product decisions and task records.

### Agent pointer (optional, consent required)

On `init`, ask once whether to add a short block to the project's `AGENTS.md`
and/or `CLAUDE.md` so any agent finds PRODUCT.md and DESIGN.md. Only with a yes,
add `--agent-pointer AGENTS.md` and/or `--agent-pointer CLAUDE.md` to the
command. Declined: omit the flag and nothing is planned for those files. The
block sits between `<!-- kkdesign-kit:pointer:start -->` and
`<!-- kkdesign-kit:pointer:end -->`; the rest of the file is kept. `refresh`
updates an existing block in place and never adds a second one. Show the
block's diff with the rest of the plan; it is written only on `apply`.

### Screen index (optional, ask once)

On `init`, in the same turn as the pointer question, ask once whether to also
index the screens and flows of the design file, and which pages hold screens.
Say what it is for: later design tasks find the flow and reference screens in
the index instead of searching the file. The default is no: `init` indexes the
design system only. With a yes, after `apply` follow
[Indexing screens and flows](figma-tools.md#indexing-screens-and-flows). The
user can ask for it at any later time too. On `refresh`, when
`design/screens.json` exists, offer to re-index the scanned pages; the screen
index is not part of the refresh plan.

### Code index (optional, ask once)

On `init`, in the same turn as the pointer and screen-index questions, ask once
whether to also index the app's code, and which folders and platforms (web, iOS,
Android). Say what it is for: the kit then sees where the shipped app drifts from
the DS, for example an old color or a token the DS lacks. The default is no.
With a yes, after `apply` follow [Code index and DS drift](code-index.md). On
`refresh`, when `design/code-index.json` exists, offer to rerun `kkdesign_code
index`, then rebuild the comparison table with `kkdesign_code drift --html` and
show the report next to the plan report, naming choices that need confirming
again; the code index, `design/drift-decisions.json` and
`design/code-drift.html` are not part of the refresh plan.

Apply only when the user authorized the specific plan. A request to initialize
or refresh authorizes scanning/planning, not overwriting conflicting files.

```sh
$KK kkdesign_project apply --project "<PROJECT>" --plan "<PLAN_ID>"
$KK kkdesign_project validate --project "<PROJECT>"
```

If source access or formats fail, report the exact missing prerequisite and do
not fabricate assets. On interruption inspect the journal and use `recover`;
use `rollback` to restore a completed prior kit. Do not delete locks or journals
blindly. Keep raw private scans/evidence in the selected project, never copy
credentials or machine-specific paths into generated files or public packages.

Validation proves offline registry/foundation integrity only.
