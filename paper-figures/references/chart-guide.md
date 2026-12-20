# Chart guide

Every spec is a JSON object with a `type` and an optional `name` (file stem when rendering a list; must be a plain file name). Common keys: `title`, `width` (320–2000, default 720), `height` (240–1400, default 460), `y_range` `[low, high]`, `y_label`, `x_label`. Colors must be hex strings like `#0072B2`.

## bar

```json
{"type": "bar", "title": "Accuracy", "y_label": "Accuracy (%)", "x_label": "Method", "y_range": [60, 88],
 "data": [{"label": "Baseline", "value": 71.2, "error": 1.4},
          {"label": "Ours", "value": 78.9, "error": 0.9, "highlight": true, "color": "#0072B2"}]}
```

- `data` (required, non-empty): objects with `label`, `value`, optional `error` (drawn as capped bars, sign ignored), optional `highlight: true` (vermilion) or `color`.
- Value labels are drawn above/below each bar when there are 14 or fewer bars.
- Bars start at zero; with negative values and no `y_range`, the axis expands to include zero and negative ticks.
- Category labels rotate −30° when there are more than 8 bars or any label is longer than 10 characters (extra bottom margin is added automatically).

## grouped_bar

```json
{"type": "grouped_bar", "categories": ["In-domain", "Shifted"],
 "series": [{"name": "Full model", "values": [82.4, 74.1], "error": [0.8, 1.2]},
            {"name": "w/o module A", "values": [79.0, 68.3]}]}
```

- `categories` (required): group labels; `series` (required): each needs `name` and `values` with one number per category.
- `error` is optional per series and must match the number of categories; per-series `color` overrides the palette.
- Legend appears automatically; value labels appear while categories × series ≤ 12.

## line

```json
{"type": "line", "x": [0, 1, 2, 3],
 "series": [{"name": "Train", "y": [1.0, 0.8, 0.6, 0.5]},
            {"name": "Val", "y": [1.1, 0.9, 0.75, 0.7], "error": [0.05, 0.05, 0.05, 0.05]}]}
```

- `x`: shared numeric x values (one per point). `series`: each `y` must have `len(x)` numbers; `error` optional of the same length.
- Optional `x_range: [low, high]` and `x_ticks: [0, 2, 4, 6]` to control the x axis (otherwise a 5% padding and nice ticks).
- Markers are white-filled circles in the series color; lines are 2.2 px with round joins.

## scatter

```json
{"type": "scatter", "fit": true, "x_label": "Predicted confidence", "y_label": "Observed accuracy",
 "points": [{"x": 0.15, "y": 0.12, "group": "In-domain"}, {"x": 0.2, "y": 0.15, "group": "Shifted"}]}
```

- `points` (required): `x`, `y`, optional `group` string. Groups are colored in first-seen order; a legend appears when there is more than one group.
- `group_colors`: optional object mapping group name → hex color.
- `fit: true` draws one dashed least-squares line through all points (needs at least two distinct x values).
- Optional `x_range: [low, high]`; y axis is padded and widened to whole ticks automatically.

## flow

```json
{"type": "flow", "title": "Method overview", "direction": "horizontal",
 "steps": [{"title": "Raw inputs", "detail": "paired samples from two public datasets"},
           {"title": "Encoder", "detail": "shared backbone, frozen first two blocks"}]}
```

- `steps` (required, non-empty): ordered boxes with `title` and optional `detail` (wrapped at 26 characters per line).
- `direction`: `horizontal` (default when steps ≤ 4; boxes in one row with arrows) or `vertical` (stacked with down arrows; default for 5+ steps).
- `color` (border/arrows, default `#0072B2`) and `fill` (box fill, default `#EAF3FA`).
- Box height grows with the longest wrapped detail; `height` for vertical flows expands when needed to fit all steps.

## Output contract

- Files start with `<?xml version="1.0" encoding="UTF-8"?>` and contain `<title>` plus `<g id="...">` layers; background is a white rect, so figures paste cleanly into papers and slides.
- Deterministic: the same spec always produces byte-identical output.
- CLI: `python scripts/make_figure.py SPEC --out PATH`; exit 0 with `wrote <path> (<n> bytes)` per file, exit 2 with `error: ...` for bad specs, bad JSON or duplicate names in a list.

## Checklist before calling a figure done

- [ ] Numbers in the spec match the source table/text exactly (no invented points, error bars only where reported).
- [ ] Both axes labelled, units included.
- [ ] Comparisons that share a scale use the same `y_range`.
- [ ] Title states what is measured and the direction ("higher is better") when it is not obvious.
- [ ] Values in the summary match what the user asked to show; missing data is reported as missing.
