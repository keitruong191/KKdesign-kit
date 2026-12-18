"""Build a synthetic Figma-variable registry for testing a figma-to-DTCG conversion.

Every name, id, key and value here is made up ("Acme"). The fixture copies only the
*shape* of a real Figma-variable registry, so it can be shared and committed:
  - 3 collections: primitives (1 mode), color modes (light/dark), typography (inter/sf-pro)
  - plain values: COLOR, FLOAT (dimension, font weight), STRING (font family and non-font)
  - VARIABLE_ALIAS across collections
  - alias + opacity in one mode (no DTCG form; resolvedValuesByMode holds the answer)
  - a remote variable that duplicates a local one by name
  - a token whose path is also a group prefix (needs $root)
  - names with a trailing " (…)" suffix, two of which collide once the suffix is stripped
Usage: python3 -I make_fixture.py OUT.json
"""
import json, sys

FILE_KEY = "SYNTHETICfileKey000000"
C_PRIM, C_MODES, C_TYPE = ("VariableCollectionId:1:100", "VariableCollectionId:1:200",
                           "VariableCollectionId:1:300")
M_STYLE, M_LIGHT, M_DARK, M_INTER, M_SF = "1:0", "2:0", "2:1", "3:0", "3:1"

collections = [
    (C_PRIM, "_Primitives", [(M_STYLE, "Style")], M_STYLE),
    (C_MODES, "Color modes", [(M_LIGHT, "Light mode"), (M_DARK, "Dark mode")], M_LIGHT),
    (C_TYPE, "Typography", [(M_INTER, "Inter"), (M_SF, "SF Pro")], M_INTER),
]

def rgb(h, a=1):
    h = h.lstrip("#")
    return {"r": int(h[0:2], 16) / 255, "g": int(h[2:4], 16) / 255, "b": int(h[4:6], 16) / 255, "a": a}

def alias(vid):
    return {"type": "VARIABLE_ALIAS", "id": vid}

n = [0]
variables, by_name = [], {}

def var(name, coll, rtype, values, resolved=None, scopes=("ALL_SCOPES",), remote=False, desc=""):
    n[0] += 1
    vid = f"VariableID:9:{n[0]}"
    snap = {"id": vid, "key": f"synthetic{n[0]:04d}", "name": name, "description": desc,
            "remote": remote, "resolvedType": rtype, "scopes": list(scopes),
            "valuesByMode": values, "variableCollectionId": coll,
            "resolvedValuesByMode": resolved or {}, "codeSyntax": {}, "hiddenFromPublishing": False}
    variables.append(snap)
    if not remote:
        by_name[name] = vid
    return vid

# --- primitives (single mode) ---
P = lambda name, v, **kw: var(name, C_PRIM, kw.pop("t", "COLOR"), {M_STYLE: v}, {M_STYLE: v}, **kw)
white = P("Colors/Base/white", rgb("#ffffff"))
black = P("Colors/Base/black", rgb("#000000"))
P("Colors/Base/white", rgb("#ffffff"), remote=True)                    # remote duplicate
g50 = P("Colors/Gray/50", rgb("#f9fafb"))
g500 = P("Colors/Gray/500", rgb("#6b7280"))
g900 = P("Colors/Gray/900", rgb("#111827"))
g950 = P("Colors/Gray/950 (darkest)", rgb("#030712"))                   # suffix stripped
P("Colors/Gray/950", rgb("#04070f"))                                    # ...collides -> keep original segments
b500 = P("Colors/Brand/500", rgb("#3b82f6"))
b600 = P("Colors/Brand/600", rgb("#2563eb"))
P("Colors/Brand", rgb("#3b82f6"))                                       # token + group prefix -> $root
sp4 = P("Spacing/spacing-xs (4px)", 4, t="FLOAT", scopes=("GAP",))
sp8 = P("Spacing/spacing-md (8px)", 8, t="FLOAT", scopes=("GAP",))
P("Radius/radius-sm", 4, t="FLOAT", scopes=("CORNER_RADIUS",))
P("Font weight/regular", 400, t="FLOAT", scopes=("FONT_WEIGHT",))
P("Font weight/semibold", 600, t="FLOAT", scopes=("FONT_WEIGHT",))
inter = P("Font family/font-family-body", "Inter", t="STRING", scopes=("FONT_FAMILY",))
P("Meta/build-label", "v1.0 sample", t="STRING", scopes=("TEXT_CONTENT",))  # non-font STRING -> skipped

# --- color modes (light/dark) ---
def CM(name, light, dark, rl, rd, **kw):
    return var(name, C_MODES, "COLOR", {M_LIGHT: light, M_DARK: dark}, {M_LIGHT: rl, M_DARK: rd}, **kw)
CM("Colors/Background/bg-primary", alias(white), alias(g950), rgb("#ffffff"), rgb("#030712"))
CM("Colors/Background/bg-secondary", alias(g50), alias(g900), rgb("#f9fafb"), rgb("#111827"))
CM("Colors/Text/text-primary", alias(g900), alias(white), rgb("#111827"), rgb("#ffffff"))
CM("Colors/Text/text-tertiary", alias(g500), alias(g500), rgb("#6b7280"), rgb("#6b7280"))
CM("Colors/Foreground/fg-brand", alias(b600), alias(b500), rgb("#2563eb"), rgb("#3b82f6"))
CM("Colors/Background/bg-overlay",                                       # alias + opacity in light
   {"color": alias(g950), "opacity": 80}, alias(white),
   rgb("#030712", 0.8), rgb("#ffffff"), desc="Scrim behind modals")
CM("Colors/Border/border-primary", rgb("#e5e7eb"), rgb("#374151"), rgb("#e5e7eb"), rgb("#374151"))

# --- typography (inter / sf pro) ---
var("Typography/font-family-display", C_TYPE, "STRING",
    {M_INTER: alias(inter), M_SF: "SF Pro"}, {M_INTER: "Inter", M_SF: "SF Pro"}, scopes=("FONT_FAMILY",))
var("Typography/gap-paragraph", C_TYPE, "FLOAT",
    {M_INTER: alias(sp8), M_SF: alias(sp4)}, {M_INTER: 8, M_SF: 4}, scopes=("GAP",))

prov = {"capturedAt": "2026-01-01T00:00:00Z", "sourceFileKey": FILE_KEY, "verification": "synthetic"}
tokens = [{"id": s["id"], "name": s["name"], "sourceId": "synthetic-figma-variables",
           "data": {"origin": "synthetic", "records": [{"kind": "variable", "provenance": prov, "snapshot": s}]}}
          for s in variables]
modes = []
for cid, cname, ms, default in collections:
    coll = {"id": cid, "name": cname, "defaultModeId": default,
            "modes": [{"modeId": m, "name": mn} for m, mn in ms],
            "variableCount": sum(1 for s in variables if s["variableCollectionId"] == cid)}
    for m, mn in ms:
        modes.append({"id": f"{cid}/{m}", "name": mn, "sourceId": "synthetic-figma-modes",
                      "data": {"origin": "synthetic", "records": [{"kind": "collection-mode", "provenance": prov,
                               "snapshot": {"id": f"{cid}/{m}", "name": mn, "mode": {"modeId": m, "name": mn},
                                            "collection": coll}}]}})

reg = {"kind": "source-registry", "schemaVersion": "1.0.0", "precedence": "later-source-wins", "overrides": [],
       "sources": [], "assets": {"tokens": tokens, "modes": modes, "styles": [], "components": [], "variants": []}}
json.dump(reg, open(sys.argv[1], "w"), indent=1)
print(json.dumps({"variables": len(variables), "modes": len(modes)}))
