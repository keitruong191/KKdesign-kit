# Command menu

Show this menu with file-reading tools only, with no Python, execution or
provisioning. Always include Setup and this status block:

```text
Plugin: loaded
Runtime: not checked (run Setup)
External tools: unverified
```

Update Runtime only from a real Setup/helper verification result; never infer
readiness from Python on PATH, a directory, a schema check or a marker. Update
External tools only after the specific tool is connected and tested.

| Command | Availability | Purpose | Guide |
|---|---|---|---|
| Setup | Available; needs authorized local execution, no existing Python | Check, ask consent when needed, prepare and verify the runtime. | [setup.md](setup.md) |
| init | Available | Scan declared sources and stage a project-kit plan. | [project-kit.md](project-kit.md) |
| refresh | Available | Compare source revisions, review changes, apply a recoverable update. | [project-kit.md](project-kit.md) |
| design system | Available; downloading needs the user's agreement and network access | Start a project from shadcn/ui: pick a brand color and components, fetch from the original source, recolor or add components later. | [design-systems.md](design-systems.md) |
| screens | Available; scanning needs saved Figma MCP `get_metadata` output | Index the design file's flows and screens; find a flow, its reference screens, the states it lacks and where a new screen goes. | [figma-tools.md](figma-tools.md#indexing-screens-and-flows) |
| code | Available; reads web CSS/SCSS/Less and JS/TS themes, iOS asset colors and Swift, Android resources and Kotlin/Compose, and component names | Index the tokens and components the app's code declares, report where they drift from the DS, record which side wins and show it in a comparison table; for JSX/TSX, print what a component is made of or where it is used. | [code-index.md](code-index.md) |
| design | Available; canvas changes need a live design tool | Execute a scoped task; read back structure and inspect renders. | [design.md](design.md) |
| review | Available; quick review of a screenshot, Figma link or URL needs no Setup or `init` | UX, visual, accessibility and DS findings; no edits. | [review.md](review.md) |
| prototype | Available on explicit request; Figma needs its authenticated tool, HTML a local file/browser (quick HTML needs no `init`), React a suitable runtime and DS | Create or edit one selected prototype target: Figma, HTML or React. | [prototype.md](prototype.md), then [prototype-web.md](prototype-web.md) for HTML/React only |
| doctor | Available; read-only, installs nothing | Report what is ready (runtime, Figma MCP, browser, project kit), what is missing and what to do next. | [doctor.md](doctor.md) |
| learn | Available | Capture feedback and lessons with evidence; regenerate the index. | [learn.md](learn.md) |
| package | Maintainer only | Build a portable ZIP for inspection or archive; not an install, Setup or release channel. | [packaging.md](packaging.md) |

Helper-dependent commands need a verified runtime and the launcher in
[helpers.md](helpers.md); a missing or untrusted runtime reports
Setup/inspection required. Plugin install, update and removal use the host's
native plugin controls ([Claude](../docs/claude-marketplace.md),
[Codex](../docs/codex-marketplace.md)); the standalone `update`, `rollback`
and `uninstall` lifecycle is legacy, for [existing standalone copies](../docs/legacy-maintenance.md) only.

For a large review or HTML/React prototype, [parallel agents](parallel.md)
can split the work by flow, platform or lens; suggest it and wait for the
user's agreement. Load extra docs only when needed: [contracts](../docs/contracts.md) for a
contract question, [product profiles](../docs/product-profiles.md) for profile
provenance, [installation](../docs/installation.md) for installation help and
[compatibility](../docs/compatibility.md) for platform or acceptance status.
Schemas, templates and synthetic examples are bundled; read only the files needed.
