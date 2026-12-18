# Web prototype workflow

Use this route only after an explicit prototype request selects `html_prototype`
or `react_prototype`: a local, interactive demonstration of the agreed feature,
not a production app, scoped to the selected project and artifact root. It
supplements the [design workflow](design.md), [prototype workflow](prototype.md)
and [source adapter contract](../docs/source-adapters.md); reuse their task,
evidence, lesson-review and handoff contracts, with no second schema or
generator. Helpers only record and check records; they never generate, render,
launch or execute prototype code or task-supplied commands.

## Quick HTML prototype (no `init`)

When the user explicitly asks for an HTML prototype in a project without a kit,
skip Setup, `init` and helpers. Resolve the brief as below, write one
self-contained [HTML route](#html-route) demo under a folder the user names, and
record `Design system: not provided`. Use neutral, accessible styling; do not
imitate a DS or invent product rules. Its README lists simulated behavior and
every gap: no DS sources, task record or lesson review, and browser observation
only if actually performed. Suggest `init` for DS fidelity or a tracked
handoff; the rest of this guide applies to initialized projects.

## Choose the route and resolve the brief

- `html_prototype`: standalone HTML/CSS/JavaScript that opens locally, with no
  Node, CDN, Figma or newly installed package.
- `react_prototype`: a source entry wired to a real, working project runtime and
  DS implementation; JSX alone is not runnable. Reuse the existing package
  manager, lockfile and dependencies when they work; do not pin a bundler or UI
  library for every project.
- Figma stays on the [Figma route](prototype.md); run both renderers only on
  explicit request.

If neither the brief nor context picks an output, ask Figma, HTML or React; never
default. Resolve outcome, users, content, entry/end, primary and alternative
flows, back/cancel/reset, required and excluded states, viewport(s), acceptance
criteria and what is simulated. Mark unknowns as open questions and block only
the affected work instead of inventing behavior.

First inspect the project's product context, profile, source registry,
lessons/index and in-scope references; record platform, renderer, destination,
source revision/hash, modes and reference identities. The browser is a renderer,
not a platform: a native or adaptive profile keeps its platform and lessons, and
a browser approximation is not native fidelity or acceptance.

## Plan before implementation

Begin one `design-task` through the existing launcher before changing the
prototype, keeping the existing schema, lifecycle, lesson review/hash, evidence
wrapper and schema version. Record at least:

- `delivery`: exactly `html_prototype` or `react_prototype`;
- `platform`: the product/profile platform, never `web` just because the demo
  opens in a browser;
- `target.destination`: `design/prototypes/<taskId>` (project-relative);
- objective, users, flows, content, viewport/reference, required and
  not-applicable states (each with a reason, covering every row of the
  [state checklist](design.md#state-checklist)), acceptance criteria,
  decisions, exceptions and open questions;
- `flows` with stable IDs, entry/end and relevant actions/states, and
  acceptance criteria with stable IDs so scenarios and evidence map to them.
  These describe the brief, not an executable graph or DSL;
- `sourceDecisions` for important surfaces/components/tokens/variants:
  `surface`, real `sourceId`, `assetIds`, `revisionOrHash`, `implementation`
  (`reuse-code` or `recreated`), `codeReference` when applicable, and notes;
- `designPlan` with the shared fields (layout decisions, state dispositions,
  reference examples), separating product layout from browser representation;
- scoped `exceptions` and `openQuestions`, including missing sources, browser
  approximation and unverified states.

Use real registry identities and provenance. When the Figma file has Code
Connect, read the mapping with `get_code_connect_map` for the components in
scope ([Figma tools](figma-tools.md)). A mapped component is the first
candidate for `reuse-code`: put its `source` path (and import) in
`codeReference`, check that the file exists in this project, and save the raw
map as `code-connect` evidence. A mapping shows intent recorded in Figma, not
that the code renders the same variant; inspect it like any project component
and record a mismatch as an exception. Prefer suitable project component
code after inspecting its render/variant behavior; otherwise recreate what
tokens, specs or references support (`implementation: recreated`), keeping
semantic token/theme bindings. A source snapshot proves identities and coverage,
not importability or rendered conformance. Never invent or guess IDs, values,
aliases, modes or behavior. Record a scoped exception for an unsupported detail;
if missing core context would make the product unrecognizable, block that part
rather than substituting a generic DS.

Resolve a stale or invalid profile, target, source state or lesson review before
begin; begin validation rejects unresolved or mismatched planning (for example
an iOS profile relabelled web) before any artifact mutation.

## Build a bounded, runnable demonstration

Keep prototype source, fixtures and run instructions under the artifact root,
outside `design/tasks/<taskId>`:

```text
design/
  tasks/<taskId>/
    task.json
    evidence-0001.json
    captures/...
  prototypes/<taskId>/
    README.md
    index.html, styles.css, script.js       # HTML; files may be combined
    package.json, source entry, ...         # React only when needed
```

Create never overwrites output; editing an existing root needs explicit scope
and fresh inspection. If another writer changed the destination since
inspection, stop and re-read. Keep one writer per artifact (a single winning
`begin` does not make concurrent editing safe). If the React port is busy,
report it and the launch prerequisite; do not change runtime, retry endlessly or
switch renderer.

For several flows in one prototype, the main agent can give each flow to a
`kk-designer` agent that owns only that flow's files, when the user agrees;
see [parallel agents](parallel.md).

Build only the shell needed to place the feature in the product, with the
selected DS; do not clone the product or swap the DS. Implement entry, main path,
key alternatives, result, retry/edit and back/cancel as applicable. Every
actionable control must work; mark out-of-scope controls unavailable.

Use synthetic data and in-session state. Simulate loading, error, success,
delay, permissions and similar only when scoped, and label them: a state change
or deterministic local branch is not validation, service behavior or backend
integration. Add no business HTTP/API calls, authentication, production
storage, backend architecture or random data/outcomes.

Use deterministic outcomes and delays. Reset restores the initial fixture and
entry, clears demo state and cancels pending timeouts. Repeated submit must not
duplicate results; back/cancel keep or clear form data as the brief says.
Default to memory; required persistence uses a demo-only namespace that reset
clears, never unrelated storage.

### HTML route

Dependency-free and openable as a local file: local CSS/JavaScript and
project-supplied assets only, with no Node, CDN, Figma, external API or network
fetch. Avoid browser features that block local opening unless a permitted local
launch is documented. Files existing is not evidence of browser behavior.

### React route

Keep prototype source under the artifact root. Put standalone app/package
metadata there when the project runtime cannot run it without changing config
outside scope; when reusing the project runtime, record the real
project-relative launch cwd and command. Never silently modify the primary app's
configuration. Use the real project components/theme when available, otherwise
recreate only supported DS details and say so. If a compatible runtime or
dependencies are missing, report the exact prerequisite; source JSX is not a
runnable artifact.

## Artifact and launch contract

The task stays a `design-task`; add no web-specific task or evidence schema. On
web handoff add a nonempty `handoff.artifacts` array whose items record:

- `entry`: project-relative path to the actual HTML entry or the source entry of
  the React app that was run;
- `instructions`: project-relative path to the demo README under the artifact
  root;
- `launch.mode`: `file` or `command` (React must use `command`);
- for `command`, `launch.cwd` (existing project-relative directory; `.` is the
  project root) and `launch.argv` (nonempty array of strings).

Artifact paths and cwd are relative to the **project root** and must stay inside
it; `entry` and `instructions` must also be inside `target.destination`. Reject
URL, absolute, traversal, symlink, missing and directory-as-entry paths; cwd
must exist and not escape through a symlink. `cwd: .` may describe a reused
project runtime but is never a server document root: any local server binds to
loopback and serves only the artifact root. Do not put package/app JSON under
`design/tasks/<taskId>`. Evidence references stay task-directory-relative (for
example `captures/...`); an observed loopback HTTP address is descriptive
evidence, not a remote HTTPS reference.

The README gives prerequisites, exact launch steps (HTML: open the local entry;
React: real runtime prerequisite and command/cwd, never implying missing
dependencies exist), viewport/setup when relevant, a demo script mapped to
acceptance criteria, reset/retry, and simulated behavior, limitations and gaps.
Launch metadata is for a person or authorized agent; the helper never runs it.

## Browser observation and evidence

Run the recorded launch in the permitted environment, open the browser at the
planned viewport and exercise every in-scope scenario. Source inspection,
builds, schema validation and artifact presence do not establish browser
behavior. If the browser, a reference or a scenario is unavailable, keep the
task `in_progress`, name the blocked state and reason, and report no visual or
flow pass.

Inspect and capture the states that apply to the brief:

| Surface | Relevant states and observation |
|---|---|
| App shell/list | Initial and after create/reset; compare navigation, layout, type and spacing with the product reference. |
| Form | Empty, populated, return from review, cancel/reopen as scoped; check displayed data and actual component/variant/token use. |
| Review | Initial and after edit; reflects input, and long content fits the scoped layout. |
| Feedback/result | Scoped simulated loading/error/success and retry, labelled as simulation. |
| Reset | From applicable success/error/loading; capture the entry immediately and after any pending delay would have elapsed. |
| Non-web profile | Same scenarios at the selected viewport against the permitted reference; state browser/native limits, claim no native fidelity. |

Each screenshot names its task/scenario/state, viewport and comparison source.
Screenshots do not replace interaction observation, nor imported code visual
inspection. Invent no pixel-diff threshold without an agreed baseline.

Record browser/version, viewport, launch/entry, actions and results, captures,
DS comparison/provenance, simulations and gaps as `screenshot`, `a11y-scan`,
`snapshot` or `audit` evidence, keeping simulation distinct from live
observation. Keep unwrapped
JSON payloads outside `design/tasks` (validation reports JSON there that is not
wrapped evidence as an attachment that cannot be cited), images in the task's
`captures/`, and add payloads through the helper. Run task check and foundation validation before handoff.
For a project with a source registry, also run the
[conformance check](conformance.md) on the prototype's source files and resolve
or record each finding before handoff.

### Accessibility and breakpoint check (WCAG 2.2 AA)

With browser launch authorized and Playwright plus `@axe-core/playwright`
already in the project (the kit installs neither), run from the project
directory:

```sh
node "$SKILL_DIR/scripts/prototype_a11y_check.mjs" \
  --url "file://$PROJECT/design/prototypes/$TASK_ID/index.html" \
  --out "$PROJECT/design/a11y/$TASK_ID/<run>" --widths 375,768,1280
```

It accepts only `file:` or loopback URLs and a new output directory. Per width
it writes a full-page screenshot, an axe JSON scan with WCAG 2.2 AA tags and an
accessibility-tree snapshot, then walks focus with Tab and notes elements with
no visible indicator or covered/off-screen focus (axe cannot test keyboard
use). `summary.json` is the evidence payload; record it with
`--type a11y-scan`, referencing the files (from the task directory, for example
`../../a11y/<taskId>/<run>/axe-375.json`). Record screenshots you compare with
the brief as `screenshot` evidence.

Treat the output as evidence, not a verdict: zero violations is not a pass,
`incomplete` items need a person, and the focus walk needs a human check of
order and visibility. Never mark a criterion, task or handoff approved because
the scan is clean. Without the packages or a browser, record the check as
blocked; another browser tool with axe-core gives equivalent evidence when it
records the same fields.

## Handoff and failure behavior

Keep the shared handoff fields `frameLinks`, `createdNodeIds`,
`modifiedNodeIds`, `checks`, `remainingGaps` and `requirementStateMapping`. For
web the three canvas fields may be empty; never invent frame links or node IDs.
Delivered web requires valid `handoff.artifacts`, every `checks` item citing
existing evidence filenames, and each acceptance requirement mapped to its
observed state; `blockedDisposition` or fake frame links bypass nothing. The
integrity check also catches an entry/instructions file removed after handoff.
A failed validation or write keeps the prior task status.

Keep `in_progress`, with a specific blocked disposition/gap, while proof is
missing or work is interrupted; files, builds or schema checks never complete
delivery. If generation stops partway, inventory what exists; never delete user
files as rollback. On write,
permission or installation failure, report the exact operation and
prerequisite; do not change permissions.

Launching for browser verification needs its own authorization, separate from
writing launch metadata. Once granted, run only the selected task's recorded
launch/README steps and record the exact command in evidence. Do not persist
credentials; read only declared/authorized inputs and write only authorized
files in the artifact root.
