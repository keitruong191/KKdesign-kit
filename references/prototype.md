# Explicit prototype workflow

Prototype work is separate from design and review and starts only from an
explicit request for a prototype or prototype changes.

## Select one delivery route

Resolve the requested output from the user's brief. If the brief and context do
not identify it, ask whether the user wants Figma, HTML, or React; do not assume
a target, generate multiple renderers, or accept a `--target` flag. This route
selection is part of the agent conversation, not a new CLI option.

All targets share the selected project's product context, profile, sources,
lessons, task record, design-system decisions and evidence contract. Keep the
product platform/profile unchanged when a browser is merely the demo surface.
Resolve and inspect actual DS sources before choosing reuse or recreation; record
provenance and scoped gaps rather than substituting a convenient generic system.
Helpers only record and check supplied data: they do not generate, render, or
execute commands from a source or task. Keep demo artifacts in the selected
disposable project under their declared destination, outside the installed skill
and task/evidence directories.

After shared planning, follow exactly one route:

- **Figma:** continue with the authenticated Plugin API graph and preview
  workflow below (with the Figma MCP server, `use_figma` runs Plugin API code;
  see [Figma tools](figma-tools.md)). Preserve its existing graph semantics, readback and native
  verification boundary.
- **HTML or React:** follow [prototype-web.md](prototype-web.md). HTML can run
  as a local file without Node or a CDN. React needs an environment suitable
  for the selected React runtime and DS; reuse a working project package
  manager/lockfile when available. Browser verification needs browser
  capability.

Do not require a particular browser vendor, MCP server, Hoangsa, or Impeccable
installation.

## Resolve the graph before editing

Before any graph mutation, record a `design-task` with the requested brief,
platform, destination file/page, source/target frame IDs, direct links, reference
instances, all relevant entry points, and current existing reactions. Specify
required and excluded states, every edge, trigger, navigation method, transition,
back/cancel behavior, and validation scenarios. Decide every row of the
[state checklist](design.md#state-checklist) (color modes, long/translated text,
RTL, loading, empty, error) as required or not applicable with a reason.
Resolve ambiguous behavior with
the user or mark it as an open question and block the affected edge. Review the
applicable lessons before beginning the mutation (see [design.md](design.md)).
The task CLI's `begin` command refuses an unresolved destination, planning record,
or incomplete/stale lesson review.

For Figma `NAVIGATE`, destinations must be different top-level frames on the
same page; a state nested under a layout board is not valid. If requested frames
are nested, record the limitation and resolve placement in the task before
applying edges; for authorized copies, promoting the frames to the page while
preserving geometry and modes avoids duplicate screens. Never silently reparent a product frame or redirect an edge to a
wrapper.

A concrete transfer-flow graph should name its page and entry point, cover normal
and invalid paths, and separate design-tool simulation from application logic:

```json
{
  "entryPoints": [{"pageId": "PageID", "frameId": "Home", "name": "Transfer"}],
  "edges": [
    {"from":"Home", "to":"Form", "trigger":{"type":"ON_CLICK"}, "navigation":"NAVIGATE",
     "transition":{"type":"DISSOLVE", "duration":0.2, "easing":{"type":"EASE_IN_AND_OUT"}}},
    {"from":"Form", "to":"Invalid", "trigger":{"type":"ON_CLICK"}, "navigation":"NAVIGATE",
     "transition":{"type":"DISSOLVE", "duration":0.2, "easing":{"type":"EASE_IN_AND_OUT"}}},
    {"from":"Invalid", "to":"Form", "trigger":{"type":"ON_CLICK"}, "navigation":"NAVIGATE",
     "transition":null},
    {"from":"Form", "to":"Complete", "trigger":{"type":"ON_CLICK"}, "navigation":"NAVIGATE",
     "transition":null},
    {"from":"Form", "action":"BACK", "trigger":{"type":"ON_CLICK"}},
    {"from":"Form", "to":"Home", "trigger":{"type":"ON_CLICK"}, "navigation":"NAVIGATE",
     "transition":null}
  ]
}
```

Names are illustrative placeholders, not live node IDs. The Form-to-Invalid
click only simulates an invalid branch; a frame reaction does not evaluate input.
If true conditional behavior is required, model and verify it with Plugin API
variables/conditional actions (the helper does not implement it). Record each
validation scenario's simulated behavior separately from real application
validation.

Entry points: before and after adding edges, read the page's existing flow
starting points and reactions (`page.flowStartingPoints` and
`page.prototypeStartNode?.id` are read-only in the Plugin API) and record each
entry point's name/ID. Connecting the first edge on a page may create one
automatically. The helper never chooses or modifies an entry point:
`entryPoints` above is planning/handoff data, and `applyPrototypeGraph` consumes
only `edges`. Create or change a flow starting point manually, only with explicit
user authorization, following Figma's
[flow-management guide](https://help.figma.com/hc/en-us/articles/360039823894-Create-and-manage-prototype-flows).

Test scenarios must cover entry, every principal path, invalid input,
retry/edit, cancel/back (including back-history) and disabled/inapplicable
actions. Record actual preview behavior for each rather than inferring it from
the edge list.

## Optional Figma Plugin API graph helper

`scripts/figma_prototype.js` exports `applyPrototypeGraph(figma, graph, authorized)`
for use inside an existing Figma plugin context and writes only when the caller
passes `authorized === true`. It validates all edges and node IDs before writing,
supports `ON_CLICK`, `ON_HOVER`, `ON_PRESS`, `ON_DRAG` and `AFTER_TIMEOUT`
triggers, `NODE` navigation (`NAVIGATE`, `OVERLAY`, `SWAP`, `SCROLL_TO`,
`CHANGE_TO`), and explicit `BACK`/`CLOSE` actions. It appends edges via
`setReactionsAsync` without replacing existing reactions, reads them back,
checks existing reactions are unchanged and attempts to restore changed nodes if
a write or readback fails. A stored timeout value is not proof of playback
timing; inspect the delay in preview before claiming timing behavior.

It refuses unknown destinations, unsupported triggers/actions, duplicate edges in
the requested graph and semantically matching edges already persisted on a source.
Native serialization defaults such as `resetVideoPosition: false` do not permit a
duplicate to bypass that check; rejection happens before any graph write.

The supported enum values follow the
[Figma Plugin API Trigger](https://developers.figma.com/docs/plugins/api/Trigger/),
[Action](https://developers.figma.com/docs/plugins/api/Action/),
[Transition](https://developers.figma.com/docs/plugins/api/Transition/), and
[Reaction](https://developers.figma.com/docs/plugins/api/Reaction/) contracts.

The helper does not create or delete frames, infer interactions, simulate
behavior, or capture evidence. Use an existing authorized Plugin API project that
can include this module; this package does not provide a plugin manifest or claim
the module can be run as a standalone shell script. Plugin API write/readback is
not equivalent to a preview test. If a usable plugin context is unavailable,
record that as blocked evidence and do not claim graph changes.

## Verify and hand off

After a requested graph change, inspect persisted reactions on every affected
node and verify source and destination IDs, triggers, navigation, and transitions.
Then run the prototype in the design tool's preview and exercise every specified
path, including back/cancel and invalid/error paths. Record actual persisted
readback separately from actual simulated/preview behavior; label fixture-only
or simulated evidence explicitly. Fix only observed defects, then repeat the
applicable preview paths and readback. Capture direct entry-point and state
links, edge-to-requirement mapping, decisions, evidence, and remaining
questions in the task handoff. The CLI only stores supplied records; it never
creates graph edges or passes tests.
