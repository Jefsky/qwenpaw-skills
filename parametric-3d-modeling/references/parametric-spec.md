# Parametric spec reference

## Top level

| Key | Required | Meaning |
|-----|----------|---------|
| `name` | no | Model name written into STL `solid` / OBJ `o` (sanitised to `[A-Za-z0-9_.-]`, default: spec file stem) |
| `parameters` | no | Object mapping parameter names to numbers or expressions. Names must match `[A-Za-z_][A-Za-z0-9_]*`; later entries may reference earlier ones |
| `parts` | yes | Non-empty list of part objects |

## Part object

Common fields for every part:

| Field | Default | Notes |
|-------|---------|-------|
| `name` | `partN` | Shown in the CLI summary |
| `primitive` | required | `box`, `sphere`, `cylinder`, `cone` or `torus` |
| `translate` | `[0, 0, 0]` | Applied last |
| `rotate` | `[0, 0, 0]` | Degrees around X, then Y, then Z, around the part origin; applied before translate |
| `scale` | `1` | Uniform, must be > 0; applied first |

Primitive-specific fields (any other field is rejected):

| Primitive | Required | Optional (default) | Notes |
|-----------|----------|--------------------|-------|
| `box` | `size`: `[x, y, z]` | — | Each entry > 0 |
| `sphere` | `radius` | `segments` (32), `rings` (16) | 3–256 segments, 2–256 rings |
| `cylinder` | `radius`, `height` | `segments` (32) | 3–256 segments |
| `cone` | `radius`, `height` | `segments` (32) | 3–256 segments; base at `z = -height/2`, apex at `+height/2` |
| `torus` | `major_radius`, `minor_radius` | `major_segments` (32), `minor_segments` (16) | `0 < minor_radius < major_radius`, 3–256 segments |

All primitives are generated around the local origin: box/sphere/torus centre, cylinder centre, cone base-to-apex between `-h/2` and `+h/2`.

## Expressions

Any numeric field (`parameters` values, part numbers, `--set` values) may be a string expression:

```json
{"parameters": {"base_h": 6, "post_h": 70},
 "parts": [{"primitive": "box", "size": ["post_h/10", 8, "post_h"], "translate": [0, 0, "base_h+post_h/2"]}]}
```

- Allowed: numbers, parameter names, `+ - * / // % **`, unary `+ -`, parentheses.
- Defined in an expression: every parameter, including the ones defined earlier in `parameters`.
- Rejected with a specific message: unknown names, calls/subscripts/attributes, zero division, overflow, non-finite results.
- `--set name=value` overrides a parameter after the spec is read; `value` may itself be an expression over the other parameters (for example `--set post_h=base_h*12`).

## CLI

```text
python scripts/params2mesh.py SPEC [--out PATH] [--format stl|stl-binary|obj] [--set NAME=VALUE ...] [--list]
```

- `--list` prints the model name, resolved parameters and parts, then exits 0 (no `--out` needed).
- Format defaults to the `--out` extension: `.stl` → ASCII STL, `.obj` → OBJ. `stl-binary` is only selectable with `--format`.
- Exit codes: `0` success, `2` spec/argument error (message on stdout, no traceback).
- Output parent directories are created; an existing output file is overwritten (the script is deterministic for the same spec and parameters).

## Summary fields

- `triangles` / `vertices` — totals after merging parts.
- `bounding box` — overall min/max per axis and size.
- `signed volume` — `(1/6) Σ v0 · (v1 × v2)` over all triangles; equals the true volume for outward-wound closed shells (multi-shell sums are additive when shells do not overlap). Negative means winding is inward.

## Accuracy notes

- Sphere, cylinder, cone and torus volumes are slightly below the analytic value because they are inscribed polyhedra; with default segments the difference is about 1% and shrinks as segments grow.
- STL output floats use 6 significant digits (`%.6e`); OBJ uses 6 decimals.
- Binary STL layout: 80-byte header, `uint32` triangle count, then 50 bytes per triangle (`12 × float32` normal + vertices, `uint16` attribute 0).

## Troubleshooting

| Message | Fix |
|---------|-----|
| `unknown parameter 'x'` | Add `x` to `parameters`, or pass `--set x=1` only for declared parameters |
| `box requires size` | Provide `size`: `[x, y, z]` expressions or numbers |
| `unknown field(s): radius` | Field belongs to another primitive; remove it or change `primitive` |
| `segments must be an integer between 3 and 256` | Use a whole number in range |
| `cannot infer a format from 'model.txt'` | Use `.stl` / `.obj` or pass `--format` |
| `signed volume` negative | A transform mirrored the part (negative scale is rejected; check specs edited by hand) |
