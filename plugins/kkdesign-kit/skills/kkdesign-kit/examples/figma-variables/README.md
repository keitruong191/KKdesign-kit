# Synthetic Figma-variable registry

Made-up data ("Acme"): no real names, ids or values. It has the shape of a
registry whose tokens are Figma variable snapshots
(`assets.tokens[].data.records[0].snapshot`) and is the test input for
`kkdesign_sources figma-to-dtcg`.

- `make_fixture.py OUT.json` rebuilds `registry.json` (27 variables,
  3 collections, 5 modes).

| Case | Result of `figma-to-dtcg` |
|---|---|
| `VARIABLE_ALIAS` across collections | `{Path.to.token}` |
| Alias + opacity (`bg-overlay`, light) | The resolved color with `alpha: 0.8` (DTCG has no alias + opacity form) |
| Remote variable with a local variable's name | Skipped; aliases point at the local one |
| A token that is also a group (`Colors/Brand`) | `$root` |
| Trailing ` (4px)` | Dropped (`spacing-xs`) |
| Dropping it would collide (`950 (darkest)` and `950`) | Both keep their names |
| STRING that is not a font family | Skipped |
| FLOAT with the `FONT_WEIGHT` scope | `fontWeight` |
| Light/dark collection, Inter/SF Pro collection | Modifiers `theme` (default `light`) and `typography` (default `inter`) |
