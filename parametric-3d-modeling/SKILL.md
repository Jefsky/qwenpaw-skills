---
name: parametric-3d-modeling
description: Build adjustable 3D models from dimensions by writing a JSON parameter spec and regenerating STL or OBJ meshes whenever a dimension or sketch requirement changes. Use when asked to create a parametric 3D model, a printable stand, bracket, enclosure or simple sculpture from measurements, or to change a model's dimensions and regenerate it.
license: Apache-2.0
---

# Parametric 3D Modeling

Turn dimensions into a small JSON spec, generate a closed triangle mesh, and regenerate it with new numbers instead of redrawing geometry.

## Workflow

1. List the driving dimensions as named parameters and sketch the model as parts: `box`, `sphere`, `cylinder`, `cone`, `torus`, positioned with `translate` / `rotate` / `scale`. Express every derived size as an arithmetic expression over the parameters.
2. Write `model.json` (copy the shape of `assets/phone-stand.json`; full field reference in `references/parametric-spec.md`).
3. Inspect parameters and parts:
   ```bash
   python scripts/params2mesh.py model.json --list
   ```
4. Generate the mesh (`.stl` ASCII by default, `.obj`, or `--format stl-binary`):
   ```bash
   python scripts/params2mesh.py model.json --out out/stand.stl
   ```
5. Change key dimensions without touching geometry — pass `--set` (repeatable, may reference other parameters) and regenerate to a new file:
   ```bash
   python scripts/params2mesh.py model.json --set post_h=95 --set base_w=100 --out out/stand-tall.stl
   ```
6. Read the printed summary before reporting success: `signed volume` must be positive (a negative value means inward-pointing normals), and the bounding box must match the expected overall size. Mention that the file is one closed shell per part, not a boolean-merged solid.

## Spec in one glance

```json
{
  "name": "bracket",
  "parameters": {"len": 120, "w": 30, "t": 4},
  "parts": [
    {"name": "plate", "primitive": "box", "size": ["len", "w", "t"], "translate": [0, 0, "t/2"]},
    {"name": "boss", "primitive": "cylinder", "radius": "t*1.5", "height": "t*3", "segments": 48}
  ]
}
```

- Primitives (all centered on their local origin): `box` needs `size` `[x, y, z]`; `sphere` needs `radius` (optional `segments` 32, `rings` 16); `cylinder` and `cone` need `radius` and `height` (optional `segments` 32); `torus` needs `major_radius` and `minor_radius` (optional `major_segments` 32, `minor_segments` 16).
- Any numeric field accepts a number or an arithmetic expression over the parameters: `+ - * / // % **` and parentheses only. Other names or calls are rejected.
- Common part fields: `name`, `translate` `[x, y, z]`, `rotate` `[rx, ry, rz]` in degrees applied X then Y then Z, `scale` (uniform, > 0). Order: scale, rotate, translate.
- Unknown fields, missing required fields, non-positive sizes, out-of-range segment counts and invalid expressions exit with code 2 and name the offending part/field.

## Rules

- Keep the spec next to the models it produces; regeneration should be one command. Never hand-edit generated STL/OBJ files.
- There is no boolean subtraction: holes or cut-outs are separate parts or omitted. Say so instead of implying a single fused solid.
- Keep units consistent (millimetres are the convention for printing); values are unitless in the file.
- Tests run with plain Python: `PYTHONUTF8=1 python -m unittest scripts.test_params2mesh -v` (18 tests).

## Resources

- `scripts/params2mesh.py` — spec validator, expression evaluator, five primitive builders, transforms, STL/OBJ writers, CLI.
- `scripts/test_params2mesh.py` — unit tests covering primitive volumes, expressions, overrides, writers and error cases.
- `assets/phone-stand.json` — worked example: 10 parameters, 3 parts, regenerates to a taller/wider version with `--set`.
- `references/parametric-spec.md` — full field reference, defaults, limits, transform order and troubleshooting.
