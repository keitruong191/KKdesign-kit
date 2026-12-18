# Figma tools

Which Figma tool to use for each step of `init`, `design`, `review` and
`prototype`. The kit does not install or sign in to any Figma tool; it uses one
the host already connected. Tool names below are those of Figma's official MCP
server ([tools reference](https://developers.figma.com/docs/figma-mcp-server/tools-and-prompts));
check your own tool list, since names and availability change. Listed tools
mean `connected`, not `authenticated` ([doctor](doctor.md)).

## With the official Figma MCP server

| Step | Tool | Use it for |
|---|---|---|
| Find the target | `get_metadata` | Lightweight XML outline of a node: IDs, names, types, positions, sizes. With no node ID it lists the pages. Use it to locate frames and to fetch only the nodes you need. |
| Read structure and code hints | `get_design_context` | Layout, styles and a code reference for one node. Treat its code as a reference to adapt, not final code. |
| Read tokens | `get_variable_defs` | Variables and styles used in the selection, with values resolved for that selection. |
| Check the render | `get_screenshot` | Image of one node. This is the visual readback after every meaningful change. |
| Find DS assets before building | `search_design_system` | Components, variables and styles across connected libraries (remote server only). Search before creating anything. |
| Edit the canvas | `use_figma` | Plugin API writes (remote server only). Insert library instances and bind existing variables; never redraw a DS component or paste raw values that a variable covers. |
| Read code mappings | `get_code_connect_map` | Code components mapped to Figma components, when the file has Code Connect. Save the output as `code-connect` evidence; [prototype-web.md](prototype-web.md) uses it to pick components. |

Rules that apply with these tools:

- **Read before and after writing.** Before a change, read the destination with
  `get_metadata`/`get_design_context`. After it, read back with `get_metadata`
  (structure) and `get_screenshot` (render). The tool's success message is not
  readback.
- **Reuse, then bind.** Prefer an instance found through `search_design_system`
  over a new frame, and a bound variable over a literal value. Record each
  exception in the task with its reason, as [design.md](design.md) requires.
- **Selection scope.** `get_variable_defs` and `get_metadata` only describe the
  nodes you pass. They are not a library inventory; say so wherever their output
  is used as evidence.
- **Rate limits.** View and Collab seats get up to 20 read calls a month; Full
  and Dev seats get daily and per-minute limits that depend on the plan
  ([rate limits](https://developers.figma.com/docs/figma-mcp-server/rate-limits-access/)).
  Batch reads by node, and report a refused call as a blocked step rather than
  retrying in a loop.
- **Evidence.** Save the actual tool output you rely on (XML, JSON or image) in
  the project and record it with `kkdesign_task evidence`. Never describe a
  render you did not capture.

## Building `init` sources from MCP output

The Figma REST variables endpoint needs an Enterprise plan, so most designers
cannot let `init` read variables over REST. MCP output works on any plan with
MCP access:

1. Call `get_metadata` with no node ID to list the pages, then on the page or
   frame that holds the library components (a screens page shows only
   `instance` elements, so it yields no components). Call `get_variable_defs`
   on a frame or layer, not a page: on a page it fails with "nothing selected".
   Variables come only from what that frame uses, so pick a frame that uses the
   tokens you need. Save each tool's text output unchanged in the project, for
   example `design/captures/variable-defs.json` and `design/captures/metadata.xml`;
   the note Figma appends after the XML can stay.
2. Convert them into a capture file (`$KK` is the launcher from
   [helpers.md](helpers.md)):

   ```sh
   $KK kkdesign_sources capture-from-mcp \
     --location "https://www.figma.com/design/<FILE_KEY>/<NAME>" \
     --variables "$PROJECT/design/captures/variable-defs.json" \
     --metadata "$PROJECT/design/captures/metadata.xml" \
     --out "$PROJECT/design/captures/figma-mcp.json"
   ```

   Either input may be omitted. The command never overwrites an existing file.
3. Declare the capture in the source config and continue with
   [project-kit.md](project-kit.md):

   ```json
   {"id": "figma-library", "provider": "figma",
    "location": "https://www.figma.com/design/<FILE_KEY>/<NAME>",
    "nodeIds": ["<NODE_ID>"], "capture": "design/captures/figma-mcp.json"}
   ```

The registry marks this source `transport: mcp-capture` with `partial`
tokens/components/variants, `unavailable` modes and revision `unknown`; tell the
user what that means before they rely on it. Format details are in
[source adapters](../docs/source-adapters.md).

## Indexing screens and flows

`design/screens.json` is an optional index of the file's flows and screens. A
section is a flow (sections can nest); a frame placed directly on a page or in a
section is a screen. Labels, inner frames, components and instances are not
indexed. The last part of a screen name after ` · `, ` / ` or ` - ` gives its
state when it names one (`Login · Error`, `Consent · Checked`).

1. Call `get_metadata` with no node ID to list the pages, then once with the
   page ID of each page the user picked. Save each output unchanged, for
   example `design/captures/screens/<page>.xml`. A section or frame ID also
   works when a page is too large; its scope is then that node.
2. Preview, show the report to the user, then write:

   ```sh
   $KK kkdesign_screens index --project "$PROJECT" \
     --location "https://www.figma.com/design/<FILE_KEY>/<NAME>" \
     --metadata "$PROJECT/design/captures/screens/<page>.xml"
   ```

   Repeat `--metadata` for more pages, and add `--write` once the user agrees.
   The report lists `added`, `relinked`, `changed`, `missing`,
   `needsConfirmation` and `pruned` entries.
3. Run the same command again to refresh the index. Only the scanned pages are
   compared; other pages stay as they are. When a node ID changed, the entry is
   relinked by itself if exactly one new node has the same name and section, or
   the same section, position and size. A same-named node in another section,
   or more than one candidate, goes to `needsConfirmation`: ask the user, then
   pass each confirmed pair as `--link OLD_ID=NEW_ID`. A node that is gone
   becomes `missing` and stays listed; `--prune` drops entries that were
   already missing and still are.

Find a flow and its screens, or screens by words:

```sh
$KK kkdesign_screens find --project "$PROJECT" --flow "login"
$KK kkdesign_screens find --project "$PROJECT" --query "login error" --page "iOS"
```

`find --flow` lists the flow's screens with their states, the state kinds the
flow has, and `nextScreen`: where a new screen can go, right of the flow's last
screen in the section's coordinates, with the usual gap and size.
`fitsInSection: false` means the section must grow to hold it.

List the states each screen of a flow still lacks:

```sh
$KK kkdesign_screens gaps --project "$PROJECT" --flow "login" --task "$TASK_ID"
```

Screens are grouped by name without the state part (`Login · Error` and
`Login · Loading` are both `Login`). Without `--task`, the required states are
loading, empty and error from the [state checklist](design.md#state-checklist);
`--task` uses the task's `states.required` minus `states.notApplicable`, and
`--require loading,success` names them directly. Frames with no content are
listed as `placeholders`. A missing state is a question for the task or the
user, not a verdict, and a state drawn inside a frame without its own name is
not seen.

After designing new screens, keep the index current without scanning the whole
page: save `get_metadata` of the flow's section and pass it to `index`. A known
section is put back under its page and parent sections, and screens of that
section that are gone become `missing`. `kkdesign_task handoff` lists created
node IDs the index does not have yet under `screenIndex`.

The index is only as fresh as its last scan: read a node live with
`get_metadata` before relying on it, and re-index when it is gone.

## Without the MCP server

- **Reading sources for `init`:** use the read-only Plugin API exporter
  `scripts/figma_capture.js` in an authorized Figma plugin context, or the REST
  API with `FIGMA_ACCESS_TOKEN` (variables need Enterprise). See
  [source adapters](../docs/source-adapters.md).
- **Canvas edits and readback:** need an authenticated Figma tool. Without one,
  record the blocked step as a scoped gap in the task; do not claim the canvas
  was read or changed.
- **Review:** review only the supplied screenshot or export and mark
  canvas-only checks (bindings, variants, instances) as `not assessed`.
