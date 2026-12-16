# Doctor: what is ready

`doctor` reports what is ready, what is missing and what to do next. It is
read-only: it never installs, downloads, provisions, signs in, launches a
browser, changes settings or writes project files. A missing item is reported,
not fixed. Guardrails are in SKILL.md.

## Checks

1. **Runtime.** If the session allows local execution, run one read-only helper
   probe with the launcher from [helpers.md](helpers.md):

   ```sh
   $KK kkdesign_core --help
   ```

   Helper usage text means the launcher verified the private runtime. `Setup
   required` or a trust/ownership error means not ready; report the message.
   Never run Setup, add `--consent` or repair a cache from `doctor`. If execution
   is unavailable or denied, report `not checked`.
2. **Figma.** Look at your own tool list for a Figma MCP server (for example
   tools named `get_design_context`, `get_screenshot` or `use_figma`). Listed
   tools mean `connected`, not `authenticated`; only a successful read the user
   asked for proves access. Do not call a Figma tool just to test it.
3. **Browser.** Look at your tool list for browser or Playwright tools. With
   local execution, you may also check presence without running anything that
   installs: `command -v` for `chromium`, `google-chrome` or `firefox`, and
   whether the project already has `node_modules/.bin/playwright`. Never run
   `npx`, a package manager or a browser launch.
4. **Project kit.** Using file reads only, note whether the selected project has
   `PRODUCT.md`, `DESIGN.md` and `design/sources.json`.

## Report

```text
Plugin: loaded
Runtime: ready | Setup required | not checked (<reason>)
Figma MCP: connected (not authenticated) | not connected
Browser: tools available | local browser found | not found
Project kit: initialized | not initialized
Next: <one action per missing item>
```

Map next actions: Runtime → choose `Setup`; Figma → connect and sign in to the
Figma MCP server in the host; Browser → enable a browser tool in the host or
ask the user to install one; Project kit → `init` (quick `review` and quick
HTML `prototype` work without it). A ready line proves presence only, not live
rendering, accessibility or approval.
