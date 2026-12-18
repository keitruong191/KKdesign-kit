# Parallel agents

A large review or HTML/React prototype can be split across agents that run at
the same time: one agent per flow, per platform or per review lens. The main
agent (the one the user talks to) splits the work, briefs each agent, merges
the results and is the only one that records anything in the project.

## Ask before splitting

Each agent reads the kit's docs again, so a split costs more tokens than doing
the same work in one agent (about 70k tokens per reviewer agent in the kit's
own check). Split only when the scope is large: two or more platforms, three
or more flows, or several lenses on many screens. Suggest the split, say how
many agents and what each covers, and start only when the user agrees. Never
split a small review.

## The two agents

| Agent | Claude Code plugin | Codex | Writes |
|---|---|---|---|
| Reviewer | `kkdesign-kit:kk-reviewer` | `kk_reviewer` | Nothing |
| Prototype editor | `kkdesign-kit:kk-designer` | `kk_designer` | Only the prototype files it owns |

- **Claude Code plugin:** both agents ship with the plugin in
  [`agents/`](../agents/kk-reviewer.md). The reviewer cannot use the file
  editing tools.
- **Codex:** a plugin cannot ship agents. Copy
  [`kk_reviewer.toml`](../templates/codex-agents/kk_reviewer.toml) and
  [`kk_designer.toml`](../templates/codex-agents/kk_designer.toml) into the
  project's `.codex/agents/` (or `~/.codex/agents/`) only when the user asks.
  Codex agents inherit the main agent's sandbox and approvals, so "read only"
  is an instruction there, not an enforced limit.
- **No packaged agents** (Codex without the copied files, or a legacy
  standalone install): use the host's general agent and paste the agent file's
  body, below its front matter, at the start of each brief.

## Brief each agent

Give every agent `SKILL_DIR`, its one slice, the exact targets and the
project context paths it may read (PRODUCT.md, DS sources, scoped lessons).
List the other slices so it does not cover them. Agents start with no memory
of this conversation: put everything they need in the brief.

Split so that slices do not overlap:

- **By flow:** one agent per flow from the [screen index](figma-tools.md#indexing-screens-and-flows), with that flow's frames or prototype files.
- **By platform:** one agent per platform from PRODUCT.md's `## Platform`
  section, following [platform review](review/platforms.md).
- **By lens:** for example accessibility, DS conformance, copy, states, from
  [review lenses](review/lenses.md).

## Review in parallel

1. Read PRODUCT.md and the screen index, choose the slices and get the user's
   agreement.
2. Start one `kk-reviewer` per slice. Each returns JSON with the finding fields
   of [review.md](review.md#evidence-and-findings) plus `inspected`,
   `notAssessed`, `outOfSlice` and `blockers`.
3. Merge: drop duplicates, combine one systemic cause seen in several slices
   into one finding that lists every location, settle severities across slices
   with review.md's severity rules, and carry every `notAssessed` item and
   blocker into the coverage section.
4. Write **one** report with the [report template](review/report-template.md).
   A slice that failed or was blocked is `not assessed`, never a pass.

## Edit a prototype in parallel

Only inside an explicit `prototype` request for an HTML or React prototype
([prototype-web.md](prototype-web.md)). Figma and other canvases stay with
one agent; parallel canvas editing is not supported.

1. The main agent records the task and begins it, as prototype-web.md says,
   and builds the shared parts first: shell, theme, shared components.
2. It gives each `kk-designer` one flow and the exact files under
   `design/prototypes/<taskId>/` that the agent owns. Two agents never own the
   same file. Shared files stay with the main agent.
3. Each agent returns its changed files, the states it built, gaps and
   `sharedChangeRequests`. The main agent makes the shared changes itself.
4. The main agent records evidence and handoff. A **separate** `kk-reviewer`,
   not the agent that edited, checks each flow; then the main agent runs the
   browser checks in prototype-web.md.

A change to task records, evidence, lessons, the screen index or DS sources is
always the main agent's.

## Choose a model

The agent files set no model, so each agent uses the main agent's model unless
the user chose otherwise (in Claude Code the `CLAUDE_CODE_SUBAGENT_MODEL`
environment variable; in Codex the `model` line of the copied file). Do not
pick a smaller model on your own. A smaller model is reasonable for narrow,
mechanical slices, such as source conformance or a structured-record
readback, when the user agrees. Keep the main agent's model for flow,
platform and visual judgment. In the kit's check on its synthetic fixtures,
the smaller Claude models found the same seeded defects; that check says
nothing about judgment on real designs.

## Limits

Running agents in parallel does not make a result verified. Every
evidence boundary in [review.md](review.md) still applies, and the merged report
claims only what some agent actually inspected.
