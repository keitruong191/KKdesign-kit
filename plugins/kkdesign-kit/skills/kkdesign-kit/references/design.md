# Design workflow

The design command is an agent-orchestrated workflow. The helper records a plan and
real evidence; it does not connect to Figma, inspect a canvas, draw, mutate nodes,
run a visual check, or publish. Resolve the request with the user and use the
user-authorized design tool manually. The design task record is the pre-mutation
contract; do not begin canvas changes until it is complete and stored.
[Figma tools](figma-tools.md) maps each step below to a specific Figma tool.

`$KK` is the helper launcher from [helpers.md](helpers.md). `PROJECT` is the
user's selected project kit; the generic synthetic example is
`"$SKILL_DIR/examples/minimal"`.

## 1. Resolve and record before mutation

1. Read the request and identify its brief/source, outcome, users, flows, target
   platform, delivery destination (file/page/frame or equivalent), reference
   instances/assets, target viewport/modes, required and explicitly inapplicable
   states, constraints, content, and acceptance criteria. Mark unknowns as open
   questions; do not invent product requirements. Go through the
   [state checklist](#state-checklist) for every surface in scope.
2. Find the flow and reference screens. Use the links the user gave; without
   them, when `design/screens.json` exists, run `kkdesign_screens find`
   ([Figma tools](figma-tools.md#indexing-screens-and-flows)) with the flow's
   words before searching the file, and read each hit live because the index can
   be stale. A hit that is gone means the index is out of date: say so and offer
   to re-index that page. To extend a flow, `kkdesign_screens gaps` lists the
   states its screens lack and `find --flow` gives `nextScreen`, the spot for a
   new screen; confirm unclear states with the user, record the flow's section
   ID as `target.flowId`, and clone the closest screen of that flow. Without an
   index, search the file and mention once that indexing screens makes later
   tasks faster.
   When `design/code-index.json` exists, run `kkdesign_code drift`
   ([code index](code-index.md#when-to-use-it)) before choosing tokens. Where
   the app ships another value and no choice is recorded, ask which side wins
   and record it with `kkdesign_code decide`; designs still bind the DS token.
   Inspect existing destination frames and actual reference instances/assets in
   the live design tool (with the Figma MCP server: `get_metadata`,
   `get_design_context`, and `search_design_system` for reusable assets).
   Record identifiers/links and observed properties, variants, bindings, and
   editability. A component definition alone does not
   establish its instance behavior. If the tool is unavailable, record the
   specific blocked inspection as a gap; do not claim the destination was read.
3. Resolve the installed project's design profile and active lessons. Review
   every active lesson applicable to the platform and record `apply` or
   `not-applicable` plus a reason. Keep verification pending until there is
   task evidence. Resolve current sourceHash from `design/lessons-index.json`.
4. Make design decisions before editing: reuse an instance where suitable;
   bind semantic variables/styles instead of hard-coded values when supported;
   prefer Auto Layout/native responsive constraints where suitable. Record a
   reason for each override, local exception, or scoped fallback, plus its
   exact affected surface and scope. Do not detach or replace components merely
   for convenience.
5. Build a complete task JSON from the task template/contract. It must have
   `kind: design-task`, `status: in_progress`, a unique `taskId`, objective,
   platform, `productProfileId`, resolved nonempty `target`, planned `designPlan`,
   and current reviewed `lessonReview` (nonempty entries). Preserve remaining
   task fields and contract schema. For example, from an initialized project's
   `design/` directory, copy `task-template.json` to a temporary file, fill it
   using the provided request and observations, and pass that file to:

   ```sh
   $KK kkdesign_task begin \
     --project "$PROJECT" --record /path/to/complete-task.json
   ```

   `begin` rejects stale/incomplete lesson review, invalid profiles/platforms,
   unresolved destination/planning, invalid contracts, and existing task IDs. It
   creates only `design/tasks/<taskId>/task.json`; it never replaces task data.
   If it rejects the record, resolve the reported preflight item before invoking
   `begin` again.

   End-to-end synthetic example: the minimal kit's
   [Figma source registry](../examples/minimal/design/sources.json) (fake file
   key `EXAMPLEKEY123`), [demo task](../examples/minimal/design/tasks/demo/task.json)
   and [handoff record](../examples/minimal/design/handoff-demo.json). Keep
   handoff records outside `design/tasks/`. There, `task.json` and every file
   that claims to be task evidence are validated; other JSON is kept as an
   unchecked attachment, reported as a warning and never citable as evidence.

### State checklist

Before planning, decide each state below for every surface in scope. Put it in
the task's `states.required`, or in `states.notApplicable` with a one-line
reason. An unknown answer is an open question, not a silent omission.

| State | Decide |
|---|---|
| Color modes | Every mode the product supports (for example light and dark), using the DS mode or variable collection, not recolored copies. |
| Long and translated text | Longest realistic strings, translated text (short labels can double in length), large numbers and missing values. |
| Right-to-left | Whether an RTL language is in scope; if so, mirrored layout, icons and reading order. |
| Loading | Initial load, slow load and in-place refresh; what stays usable meanwhile. |
| Empty | First use, no results and cleared data, each with a next step. |
| Error | Validation, failed request, offline and permission denied, each with what happened and how to recover. |

Add other states the brief needs (success, partial data, disabled, destructive
confirmation). Verification in step 2 covers every required state, not only the
default frame.

## 2. Execute and verify the design

1. Follow the agreed scope. Reuse existing components/assets, retain semantic
   bindings, use appropriate Auto Layout/responsive behavior, and implement all
   required states. Keep decisions and exceptions scoped to the exact instance
   or surface.
2. After each meaningful change, read back persisted destination properties,
   not merely the intended values: geometry/constraints, component and variant,
   semantic variable/style bindings, typography, modes, editability, and link.
   Capture a genuine screenshot/render or tool readback (`get_metadata` and
   `get_screenshot` with the Figma MCP server). Check actual visual
   output against the brief, viewport, reference, acceptance criteria, and every
   required state. Fix only defects confirmed in readback and repeat the check.
3. Preserve evidence as received. Make a JSON payload file describing actual
   observation records, captured images, or tool results; do not generate a
   pass-result payload from this helper. Example:

   ```sh
   $KK kkdesign_task evidence \
     --project "$PROJECT" --task-id "$TASK_ID" --type snapshot \
     --description "Actual saved settings frame readback and viewport capture" \
     --payload /path/to/real-readback.json --historical-status current \
     --reference captures/settings.png
   ```

   Each evidence record is wrapped in the existing task-evidence contract and
   gets a hash of its payload. Payload should say how, where, and when it was
   captured and distinguish a fixture or simulation from live evidence. Local
   references must exist under the project; remote references must be
   credential-free HTTPS URLs. Evidence files append as `evidence-NNNN.json`
   beside `task.json`; unrelated records are never overwritten. The default
   `historicalStatus` is `historical`; select `current` only when the supplied
   payload genuinely records current task evidence. The helper does not determine
   recency, truth, pass/fail, or fresh/live status from JSON validity.

   Run the offline integrity check before handoff:

   ```sh
   $KK kkdesign_task check \
     --project "$PROJECT" --task-id "$TASK_ID"
   ```

   It verifies task/evidence schemas, payload hashes, local references, and
   evidence citations. Its `checked` status is not a design or visual pass.

4. Record complete handoff JSON with direct frame/state links, created/modified
   node IDs, requirement-to-state mapping, decisions, evidence-linked checks,
   and remaining gaps/questions. Each `checks` item must cite an existing
   evidence filename in its `evidence` array. Example:

   ```sh
   $KK kkdesign_task handoff \
     --project "$PROJECT" --task-id "$TASK_ID" \
     --record /path/to/evidence-linked-handoff.json --status design_delivered
   ```
   A handoff record has the standard task `handoff` fields plus
   `requirementStateMapping`; see the synthetic
   [handoff example](../examples/minimal/design/handoff-demo.json). Its IDs and
   URLs are placeholders, not evidence. For unavailable tools, keep status
   `in_progress` and add a specific `blockedDisposition` to the handoff.
   When the result has `screenIndex.notIndexed`, re-index the flow's section
   ([Figma tools](figma-tools.md#indexing-screens-and-flows)) after the user
   agrees, so later tasks find the new screens.

   `design_delivered` requires at least one recorded evidence record; no check
   result is generated. Keep status `in_progress` while the handoff is partial.
   A handoff with remaining gaps can still be delivered only when those gaps are
   stated explicitly; do not present them as verified behavior.

The task evidence wrapper validates offline shape and payload hash only; the
project's core validator checks file references and contract integrity. Report
unavailable tools as scoped blocked evidence, clearly naming the uninspected
destination, unverified requirements/states, and resulting questions.
