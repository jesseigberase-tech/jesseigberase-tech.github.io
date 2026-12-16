# Heat exchanger CAD scripts

Three scripts take a process duty to a finished model and drawing. All dimensions flow
through `design.json`, so the 3D model, drawing and BOM always agree.

| Step | Script | Runs with | Output |
|---|---|---|---|
| 1. Size | `sizing.py` | any Python 3 | `design.json` + console report |
| 2. Model | `build_model.py` | FreeCAD 1.0 Python (`freecadcmd`) | `out/heat_exchanger.FCStd`, `.step`, `.glb`, `bom.json` |
| 3. Drawing | `make_drawing.py` | FreeCAD 1.0 Python | `out/ga_drawing.svg` |

```bash
python3 sizing.py
freecadcmd build_model.py      # or <FreeCAD>/usr/bin/python build_model.py
freecadcmd make_drawing.py
```

Edit the `BASIS` dictionary at the top of `sizing.py` (flows, temperatures, tube size and
length, fouling, design pressure) and re-run all three steps to get a new exchanger.

`web/` holds the three.js viewer source (`viewer.js`, bundled with esbuild into
`../hx-viewer.js`), and the Playwright scripts used for the renders (`render.mjs`) and to
convert the SVG drawing to PDF/PNG (`sheet.cjs`).
