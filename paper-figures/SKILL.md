---
name: paper-figures
description: Turn a paper's methods and results into editable, publication-ready SVG figures (bar, grouped bar, line, scatter with fit line, method flow diagram) from a small JSON spec that can be edited or rerun to regenerate. Use when asked to create figures, plots, comparison charts or method diagrams for a research paper, thesis, report or slides from numbers, a table, or described results.
license: Apache-2.0
---

# Paper Figures

Build clean SVG figures from a JSON spec: the spec is the editable source, the SVG is the editable output, and rerunning the script regenerates both after any change.

## Workflow

1. Extract the numbers first: means, error bars, x/y values, categories and series names. Never invent data points; if the source lacks a value (for example an error bar), leave that field out and tell the user.
2. Choose the chart:
   - `bar` — one value per category (methods, models, conditions); add `error` for error bars, `highlight: true` on the key bar.
   - `grouped_bar` — several `series` per category (ablations, subsets).
   - `line` — ordered or numeric `x` with one or more `series` (training curves, thresholds), optional `error`.
   - `scatter` — numeric `points`, optional `group`, `fit: true` for a dashed least-squares line.
   - `flow` — method or pipeline diagram from ordered `steps` (horizontal up to 4 steps, vertical for more).
3. Write the spec (one JSON object, or a list of objects each with a unique `name`). Copy the shape of `assets/example-figures.json`; all fields are in `references/chart-guide.md`.
4. Render:
   ```bash
   python scripts/make_figure.py spec.json --out out/figure.svg          # single spec -> one file
   python scripts/make_figure.py spec.json --out out/figures/            # list of specs -> one SVG per name
   ```
   `--out` directories are created; invalid specs exit with code 2 and name the offending field.
5. Verify before reporting: compare the spec numbers with the source, open the SVG (or state that you only validated the text), then report each file path, its type and title, and anything omitted for lack of data.

## Style defaults

- Colorblind-safe Okabe-Ito palette (`#0072B2`, `#E69F00`, `#009E73`, `#CC79A7`, `#56B4E9`, `#D55E00`); one highlighted bar turns vermilion.
- Error bars with caps, value labels on bars (auto-hidden when crowded), legend for 2+ series, light horizontal gridlines, nice tick steps, white background, `aria-label` on the root `<svg>`.
- Default canvas 720×460 (flow: 860 wide, or 640 vertical); override with `width` / `height` per spec.
- Output is plain SVG text grouped by layer (`title`, `legend`, `axes`, `bars`/`series`/`points`/`steps`), so it stays editable in Inkscape/Illustrator or by text edit.

## Rules

- Always set axis labels with units (`y_label: "Accuracy (%)"`); use `y_range` when comparing figures that must share a scale.
- Do not truncate a bar axis at a value that hides the comparison; if `y_range` excludes zero, say it in the caption.
- For method diagrams keep each `detail` under about 50 characters; it wraps at 26 characters per line.
- Tests: `PYTHONUTF8=1 python -m unittest scripts.test_figures -v` (21 tests, stdlib only).

## Resources

- `scripts/make_figure.py` — spec validation, layout, tick scaling and SVG writers for all five figure types.
- `scripts/test_figures.py` — unit tests (structure, ticks, errors, CLI).
- `assets/example-figures.json` — five worked specs: accuracy bar, grouped ablation, training curves, correlation scatter, method flow.
- `references/chart-guide.md` — every field per figure type, defaults, and a submission checklist.
