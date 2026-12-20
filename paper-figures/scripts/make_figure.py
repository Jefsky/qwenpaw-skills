# -*- coding: utf-8 -*-
"""Editable SVG figures from a JSON spec: bar, grouped_bar, line, scatter, flow.

Usage:
    python scripts/make_figure.py spec.json --out out/figure.svg
    python scripts/make_figure.py spec.json --out out/figures/     # directory: one SVG per spec in a list

A spec is one JSON object, or a JSON list of objects (then --out must be a directory).
Output is plain SVG text with one element group per visual layer, so it can be
opened in a vector editor or regenerated after editing the spec.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from xml.sax.saxutils import escape

PALETTE = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#333333"]
FONT = "Helvetica, Arial, 'Noto Sans', sans-serif"
TYPES = ("bar", "grouped_bar", "line", "scatter", "flow")


class FigureError(Exception):
    """Invalid spec or data."""


# --------------------------------------------------------------------------- helpers

def _num(value, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FigureError(f"{label} must be a number")
    number = float(value)
    if not math.isfinite(number):
        raise FigureError(f"{label} must be finite")
    return number


def _fmt(value: float) -> str:
    if abs(value) < 1e-12:
        value = 0.0
    text = f"{value:.6g}"
    return text.replace("-0", "0") if text.startswith("-0") and float(text) == 0 else text


def _color(value, default: str) -> str:
    if value is None:
        return default
    if not isinstance(value, str) or not value.startswith("#") or len(value) not in (4, 7):
        raise FigureError(f"color must be a hex string like #0072B2, got {value!r}")
    return value


def nice_step(lo: float, hi: float, count: int = 5) -> float:
    raw = (hi - lo) / max(1, count)
    magnitude = 10 ** math.floor(math.log10(raw))
    for multiple in (1, 2, 2.5, 5, 10):
        if raw <= multiple * magnitude + 1e-12:
            return multiple * magnitude
    return 10 * magnitude


def nice_ticks(lo: float, hi: float, count: int = 5) -> list[float]:
    if hi <= lo:
        hi = lo + 1.0
    step = nice_step(lo, hi, count)
    start = math.ceil(lo / step - 1e-9) * step
    ticks = []
    value = start
    while value <= hi + step * 1e-9:
        ticks.append(round(value, 10))
        value += step
    return ticks


class Svg:
    def __init__(self, width: float, height: float, title: str = ""):
        self.width = width
        self.height = height
        self.parts: list[str] = []
        self.title = title

    def add(self, fragment: str) -> None:
        self.parts.append(fragment)

    def rect(self, x, y, w, h, fill="#000000", stroke="none", sw=1.0, rx=0.0, opacity=None):
        extra = f' opacity="{opacity}"' if opacity is not None else ""
        self.add(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{rx:.2f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{extra}/>'
        )

    def line(self, x1, y1, x2, y2, stroke="#333333", sw=1.5, dash: str | None = None):
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(
            f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
            f'stroke="{stroke}" stroke-width="{sw}"{extra}/>'
        )

    def circle(self, cx, cy, r, fill="#000000", stroke="none", sw=1.0):
        self.add(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>')

    def text(self, x, y, content, size=12, anchor="start", weight="normal", fill="#222222", rotate=None):
        transform = f' transform="rotate({rotate} {x:.2f} {y:.2f})"' if rotate is not None else ""
        self.add(
            f'<text x="{x:.2f}" y="{y:.2f}" font-family="{FONT}" font-size="{size}" '
            f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}"{transform}>{escape(str(content))}</text>'
        )

    def render(self) -> str:
        body = "\n  ".join(self.parts)
        return (
            f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.width:.0f}" height="{self.height:.0f}" '
            f'viewBox="0 0 {self.width:.0f} {self.height:.0f}" role="img" aria-label="{escape(self.title or "figure")}">\n'
            f'  <title>{escape(self.title or "figure")}</title>\n'
            f'  <rect x="0" y="0" width="{self.width:.0f}" height="{self.height:.0f}" fill="#ffffff"/>\n'
            f'  {body}\n</svg>\n'
        )


def _spec_numbers(spec: dict, key: str, default: float, low: float, high: float) -> float:
    value = spec.get(key, default)
    number = _num(value, key)
    if not (low <= number <= high):
        raise FigureError(f"{key} must be between {low:g} and {high:g}")
    return number


class Axes:
    """Plot frame with nice ticks; maps data coordinates to pixels."""

    def __init__(self, svg: Svg, spec: dict, xlo, xhi, ylo, yhi, x_label, y_label, bottom_margin=58.0):
        self.svg = svg
        self.left = 74.0
        self.right = svg.width - 28.0
        self.top = 74.0
        self.bottom = svg.height - bottom_margin
        self.xlo, self.xhi = xlo, xhi
        self.x_label, self.y_label = x_label, y_label
        if spec.get("y_range") is not None:
            self.ylo, self.yhi = ylo, yhi
            self.y_ticks = nice_ticks(ylo, yhi, 5)
        else:
            # widen the padded data range to whole tick steps so nothing is clipped
            step = nice_step(ylo, yhi, 5)
            self.ylo = round(math.floor(ylo / step + 1e-9) * step, 10)
            self.yhi = round(math.ceil(yhi / step - 1e-9) * step, 10)
            self.y_ticks = nice_ticks(self.ylo, self.yhi, 5)
        self.x_ticks = None

    def sx(self, value):
        return self.left + (value - self.xlo) / (self.xhi - self.xlo or 1.0) * (self.right - self.left)

    def sy(self, value):
        return self.bottom - (value - self.ylo) / (self.yhi - self.ylo or 1.0) * (self.bottom - self.top)

    def draw_frame(self):
        svg = self.svg
        svg.add('<g id="axes">')
        for tick in self.y_ticks:
            if not (self.ylo - 1e-9 <= tick <= self.yhi + 1e-9):
                continue
            y = self.sy(tick)
            svg.line(self.left, y, self.right, y, stroke="#e6e6e6", sw=1.0)
            svg.line(self.left - 5, y, self.left, y, stroke="#333333", sw=1.2)
            svg.text(self.left - 9, y + 4, _fmt(tick), size=11, anchor="end", fill="#333333")
        svg.line(self.left, self.top, self.left, self.bottom, stroke="#333333", sw=1.4)
        svg.line(self.left, self.bottom, self.right, self.bottom, stroke="#333333", sw=1.4)
        if self.x_ticks:
            for pos, label in self.x_ticks:
                svg.line(pos, self.bottom, pos, self.bottom + 5, stroke="#333333", sw=1.2)
                svg.text(pos, self.bottom + 20, label, size=11, anchor="middle", fill="#333333")
        if self.y_label:
            mid = (self.top + self.bottom) / 2
            svg.text(20, mid, self.y_label, size=12, anchor="middle", fill="#333333", rotate=-90)
        if self.x_label:
            svg.text((self.left + self.right) / 2, self.svg.height - 14, self.x_label, size=12, anchor="middle", fill="#333333")
        svg.add("</g>")


def _title(svg: Svg, spec: dict, default: str = "") -> None:
    title = spec.get("title", default)
    if not isinstance(title, str):
        raise FigureError("title must be a string")
    svg.title = title
    if title:
        svg.add('<g id="title">')
        svg.text(24, 30, title, size=16, weight="bold")
        svg.add("</g>")


def _legend(svg: Svg, entries: list[tuple[str, str]], y: float = 46.0) -> None:
    if len(entries) < 2:
        return
    widths = [22 + 7.0 * len(name) + 16 for name, _ in entries]
    total = sum(widths)
    x = min(svg.width - 28 - total, svg.width - 28 - total)
    x = max(x, 74.0)
    svg.add('<g id="legend">')
    for (name, color), item_w in zip(entries, widths):
        svg.rect(x, y - 9, 12, 12, fill=color, rx=2)
        svg.text(x + 17, y + 1, name, size=11, fill="#333333")
        x += item_w
    svg.add("</g>")


def _value_range(spec: dict, values: list[float], errors: list[float], label: str) -> tuple[float, float]:
    lows = [v - e for v, e in zip(values, errors)] + values
    highs = [v + e for v, e in zip(values, errors)] + values
    lo, hi = min(lows), max(highs)
    if spec.get("y_range") is not None:
        pair = spec["y_range"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise FigureError(f"{label}: y_range must be [low, high]")
        lo2, hi2 = _num(pair[0], f"{label}.y_range[0]"), _num(pair[1], f"{label}.y_range[1]")
        if hi2 <= lo2:
            raise FigureError(f"{label}: y_range high must be greater than low")
        return lo2, hi2
    if hi == lo:
        pad = abs(hi) * 0.1 or 1.0
        return lo - pad, hi + pad
    pad = (hi - lo) * 0.08
    return lo - pad, hi + pad


def _label_list(spec: dict, key: str, count: int) -> list[str]:
    labels = spec.get(key)
    if labels is None:
        return [str(i + 1) for i in range(count)]
    if not isinstance(labels, list) or len(labels) != count:
        raise FigureError(f"{key} must be a list of {count} strings")
    return [str(item) for item in labels]


def _numbers(value, label: str, count: int | None = None) -> list[float]:
    if not isinstance(value, list):
        raise FigureError(f"{label} must be a list of numbers")
    if count is not None and len(value) != count:
        raise FigureError(f"{label} must have {count} entries, got {len(value)}")
    return [_num(item, f"{label}[{i}]") for i, item in enumerate(value)]


# --------------------------------------------------------------------------- charts

def draw_bar(spec: dict) -> str:
    data = spec.get("data")
    if not isinstance(data, list) or not data or not all(isinstance(item, dict) for item in data):
        raise FigureError("bar: 'data' must be a non-empty list of {label, value} objects")
    labels = [str(item.get("label", i + 1)) for i, item in enumerate(data)]
    values = [_num(item.get("value"), f"data[{i}].value") for i, item in enumerate(data)]
    errors = [abs(_num(item.get("error", 0), f"data[{i}].error")) for i, item in enumerate(data)]
    width = _spec_numbers(spec, "width", 720, 320, 2000)
    height = _spec_numbers(spec, "height", 460, 240, 1400)
    svg = Svg(width, height)
    _title(svg, spec, "Bar chart")
    ylo, yhi = _value_range(spec, values, errors, "bar")
    rotated = len(labels) > 8 or any(len(item) > 10 for item in labels)
    axes = Axes(svg, spec, 0.0, 1.0, ylo, yhi, spec.get("x_label", ""), spec.get("y_label", ""),
                bottom_margin=58.0 + (28.0 if rotated else 0.0))
    band = (axes.right - axes.left) / len(values)
    base = axes.sy(0.0) if ylo < 0 else axes.bottom
    base = min(max(base, axes.top), axes.bottom)
    axes.draw_frame()
    svg.add('<g id="bars">')
    show_values = len(values) <= 14
    for i, (label, value, error) in enumerate(zip(labels, values, errors)):
        color = _color(data[i].get("color"), PALETTE[0] if not data[i].get("highlight") else PALETTE[5])
        cx = axes.left + band * (i + 0.5)
        bar_w = min(64.0, band * 0.62)
        top = min(axes.sy(value), base)
        bar_h = abs(axes.sy(value) - base)
        svg.rect(cx - bar_w / 2, top, bar_w, bar_h, fill=color, rx=1.5)
        if error > 0:
            hi_y, lo_y = axes.sy(value + error), axes.sy(value - error)
            svg.line(cx, hi_y, cx, lo_y, stroke="#222222", sw=1.3)
            svg.line(cx - 5, hi_y, cx + 5, hi_y, stroke="#222222", sw=1.3)
            svg.line(cx - 5, lo_y, cx + 5, lo_y, stroke="#222222", sw=1.3)
        if show_values:
            label_y = (axes.sy(value + error) - 7) if value >= 0 else (axes.sy(value - error) + 15)
            svg.text(cx, label_y, _fmt(value), size=11, anchor="middle", fill="#222222")
        if rotated:
            svg.text(cx + 2, axes.bottom + 16, label, size=11, anchor="end", fill="#333333", rotate=-30)
        else:
            svg.text(cx, axes.bottom + 20, label, size=11, anchor="middle", fill="#333333")
    svg.add("</g>")
    return svg.render()


def draw_grouped_bar(spec: dict) -> str:
    categories = spec.get("categories")
    series = spec.get("series")
    if not isinstance(categories, list) or not categories:
        raise FigureError("grouped_bar: 'categories' must be a non-empty list")
    if not isinstance(series, list) or not series:
        raise FigureError("grouped_bar: 'series' must be a non-empty list of {name, values}")
    labels = [str(item) for item in categories]
    names, matrix, err_matrix = [], [], []
    all_values: list[float] = []
    all_errors: list[float] = []
    for s_index, item in enumerate(series):
        if not isinstance(item, dict) or "values" not in item:
            raise FigureError(f"grouped_bar: series[{s_index}] needs 'name' and 'values'")
        names.append(str(item.get("name", f"series {s_index + 1}")))
        values = _numbers(item["values"], f"series[{s_index}].values", len(labels))
        errors = ([abs(_num(e, f"series[{s_index}].error[{i}]")) for i, e in enumerate(item["error"])]
                  if item.get("error") is not None else [0.0] * len(labels))
        if item.get("error") is not None and len(errors) != len(labels):
            raise FigureError(f"series[{s_index}].error must have {len(labels)} entries")
        matrix.append(values)
        err_matrix.append(errors)
        all_values.extend(values)
        all_errors.extend(errors)
    width = _spec_numbers(spec, "width", 720, 320, 2000)
    height = _spec_numbers(spec, "height", 460, 240, 1400)
    svg = Svg(width, height)
    _title(svg, spec, "Grouped bar chart")
    ylo, yhi = _value_range(spec, all_values, all_errors, "grouped_bar")
    axes = Axes(svg, spec, 0.0, 1.0, ylo, yhi, spec.get("x_label", ""), spec.get("y_label", ""))
    colors = [_color(item.get("color"), PALETTE[i % len(PALETTE)]) for i, item in enumerate(series)]
    _legend(svg, list(zip(names, colors)))
    band = (axes.right - axes.left) / len(labels)
    group_w = band * 0.72
    bar_w = group_w / len(names)
    base = axes.sy(0.0) if ylo < 0 else axes.bottom
    base = min(max(base, axes.top), axes.bottom)
    axes.draw_frame()
    svg.add('<g id="bars">')
    show_values = len(labels) * len(names) <= 12
    for c_index, label in enumerate(labels):
        start = axes.left + band * c_index + (band - group_w) / 2
        for s_index, name in enumerate(names):
            value = matrix[s_index][c_index]
            error = err_matrix[s_index][c_index]
            x = start + bar_w * s_index
            cx = x + bar_w / 2
            svg.rect(x + 0.6, min(axes.sy(value), base), bar_w - 1.2, abs(axes.sy(value) - base), fill=colors[s_index], rx=1.5)
            if error > 0:
                hi_y, lo_y = axes.sy(value + error), axes.sy(value - error)
                svg.line(cx, hi_y, cx, lo_y, stroke="#222222", sw=1.1)
                svg.line(cx - 3.5, hi_y, cx + 3.5, hi_y, stroke="#222222", sw=1.1)
                svg.line(cx - 3.5, lo_y, cx + 3.5, lo_y, stroke="#222222", sw=1.1)
            if show_values:
                label_y = (axes.sy(value + error) - 6) if value >= 0 else (axes.sy(value - error) + 14)
                svg.text(cx, label_y, _fmt(value), size=10, anchor="middle", fill="#222222")
        svg.text(axes.left + band * (c_index + 0.5), axes.bottom + 20, label, size=11, anchor="middle", fill="#333333")
    svg.add("</g>")
    return svg.render()


def draw_line(spec: dict) -> str:
    xs = _numbers(spec.get("x"), "line.x")
    series = spec.get("series")
    if not isinstance(series, list) or not series:
        raise FigureError("line: 'series' must be a non-empty list of {name, y}")
    width = _spec_numbers(spec, "width", 720, 320, 2000)
    height = _spec_numbers(spec, "height", 460, 240, 1400)
    names, ys, errors = [], [], []
    all_values, all_errors = [], []
    for s_index, item in enumerate(series):
        if not isinstance(item, dict) or "y" not in item:
            raise FigureError(f"line: series[{s_index}] needs 'name' and 'y'")
        names.append(str(item.get("name", f"series {s_index + 1}")))
        values = _numbers(item["y"], f"series[{s_index}].y", len(xs))
        errs = ([abs(_num(e, f"series[{s_index}].error[{i}]")) for i, e in enumerate(item["error"])]
                if item.get("error") is not None else [0.0] * len(xs))
        if len(errs) != len(xs):
            raise FigureError(f"series[{s_index}].error must have {len(xs)} entries")
        ys.append(values)
        errors.append(errs)
        all_values.extend(values)
        all_errors.extend(errs)
    svg = Svg(width, height)
    _title(svg, spec, "Line chart")
    ylo, yhi = _value_range(spec, all_values, all_errors, "line")
    if "x_range" in spec:
        pair = spec["x_range"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise FigureError("line: x_range must be [low, high]")
        xlo, xhi = _num(pair[0], "x_range[0]"), _num(pair[1], "x_range[1]")
        if xhi <= xlo:
            raise FigureError("line: x_range high must be greater than low")
    else:
        xlo, xhi = min(xs), max(xs)
        if xhi == xlo:
            pad = abs(xlo) * 0.1 or 1.0
            xlo, xhi = xlo - pad, xhi + pad
        else:
            pad = (xhi - xlo) * 0.05
            xlo, xhi = xlo - pad, xhi + pad
    axes = Axes(svg, spec, xlo, xhi, ylo, yhi, spec.get("x_label", ""), spec.get("y_label", ""))
    x_tick_values = nice_ticks(xlo, xhi, 6)
    if spec.get("x_ticks") is not None:
        x_tick_values = _numbers(spec["x_ticks"], "line.x_ticks")
    axes.x_ticks = [(axes.sx(v), _fmt(v)) for v in x_tick_values if xlo - 1e-9 <= v <= xhi + 1e-9]
    colors = [_color(item.get("color"), PALETTE[i % len(PALETTE)]) for i, item in enumerate(series)]
    _legend(svg, list(zip(names, colors)))
    axes.draw_frame()
    svg.add('<g id="series">')
    for s_index, values in enumerate(ys):
        color = colors[s_index]
        points = " ".join(f"{axes.sx(x):.2f},{axes.sy(y):.2f}" for x, y in zip(xs, values))
        svg.add(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>')
        for x, y, e in zip(xs, values, errors[s_index]):
            cx, cy = axes.sx(x), axes.sy(y)
            if e > 0:
                svg.line(cx, axes.sy(y - e), cx, axes.sy(y + e), stroke=color, sw=1.2)
                svg.line(cx - 3.5, axes.sy(y + e), cx + 3.5, axes.sy(y + e), stroke=color, sw=1.2)
                svg.line(cx - 3.5, axes.sy(y - e), cx + 3.5, axes.sy(y - e), stroke=color, sw=1.2)
            svg.circle(cx, cy, 3.4, fill="#ffffff", stroke=color, sw=2.0)
    svg.add("</g>")
    return svg.render()


def _least_squares(points: list[tuple[float, float]]) -> tuple[float, float] | None:
    n = len(points)
    if n < 2:
        return None
    mean_x = sum(p[0] for p in points) / n
    mean_y = sum(p[1] for p in points) / n
    denom = sum((p[0] - mean_x) ** 2 for p in points)
    if denom == 0:
        return None
    slope = sum((p[0] - mean_x) * (p[1] - mean_y) for p in points) / denom
    return slope, mean_y - slope * mean_x


def draw_scatter(spec: dict) -> str:
    points = spec.get("points")
    if not isinstance(points, list) or not points:
        raise FigureError("scatter: 'points' must be a non-empty list of {x, y, group?}")
    parsed = []
    for i, item in enumerate(points):
        if not isinstance(item, dict):
            raise FigureError(f"scatter: points[{i}] must be an object")
        parsed.append((_num(item.get("x"), f"points[{i}].x"), _num(item.get("y"), f"points[{i}].y"), str(item.get("group", ""))))
    width = _spec_numbers(spec, "width", 720, 320, 2000)
    height = _spec_numbers(spec, "height", 460, 240, 1400)
    svg = Svg(width, height)
    _title(svg, spec, "Scatter plot")
    xs = [p[0] for p in parsed]
    ys = [p[1] for p in parsed]
    ylo, yhi = _value_range(spec, ys, [0.0] * len(ys), "scatter")
    if "x_range" in spec:
        pair = spec["x_range"]
        if not isinstance(pair, list) or len(pair) != 2:
            raise FigureError("scatter: x_range must be [low, high]")
        xlo, xhi = _num(pair[0], "x_range[0]"), _num(pair[1], "x_range[1]")
    else:
        xlo, xhi = min(xs), max(xs)
        pad = (xhi - xlo) * 0.06 if xhi > xlo else abs(xlo) * 0.1 or 1.0
        xlo, xhi = xlo - pad, xhi + pad
    axes = Axes(svg, spec, xlo, xhi, ylo, yhi, spec.get("x_label", ""), spec.get("y_label", ""))
    axes.x_ticks = [(axes.sx(v), _fmt(v)) for v in nice_ticks(xlo, xhi, 6) if xlo - 1e-9 <= v <= xhi + 1e-9]
    groups: list[str] = []
    for _, _, group in parsed:
        if group not in groups:
            groups.append(group)
    colors = {group: _color(spec.get("group_colors", {}).get(group) if isinstance(spec.get("group_colors"), dict) else None,
                             PALETTE[i % len(PALETTE)]) for i, group in enumerate(groups)}
    if len(groups) > 1:
        _legend(svg, [(group or "all", colors[group]) for group in groups])
    axes.draw_frame()
    svg.add('<g id="points">')
    if spec.get("fit"):
        fit = _least_squares([(p[0], p[1]) for p in parsed])
        if fit is not None:
            slope, intercept = fit
            x1, x2 = xlo, xhi
            svg.line(axes.sx(x1), axes.sy(slope * x1 + intercept), axes.sx(x2), axes.sy(slope * x2 + intercept),
                     stroke="#333333", sw=1.6, dash="6 4")
    for x, y, group in parsed:
        svg.circle(axes.sx(x), axes.sy(y), 4.2, fill=colors[group], stroke="#ffffff", sw=0.8)
    svg.add("</g>")
    return svg.render()


def _wrap(text: str, limit: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= limit or not current:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]


def draw_flow(spec: dict) -> str:
    steps = spec.get("steps")
    if not isinstance(steps, list) or not steps or not all(isinstance(s, dict) for s in steps):
        raise FigureError("flow: 'steps' must be a non-empty list of {title, detail?} objects")
    direction = spec.get("direction", "horizontal" if len(steps) <= 4 else "vertical")
    if direction not in ("horizontal", "vertical"):
        raise FigureError("flow: direction must be 'horizontal' or 'vertical'")
    width = _spec_numbers(spec, "width", 860 if direction == "horizontal" else 640, 320, 2400)
    margin = 28.0
    wrapped = [(str(step.get("title", "")), _wrap(str(step.get("detail", "")), 26)) for step in steps]
    color = _color(spec.get("color"), PALETTE[0])
    fill = _color(spec.get("fill"), "#EAF3FA")
    if direction == "horizontal":
        gap = 34.0
        box_w = (width - 2 * margin - gap * (len(steps) - 1)) / len(steps)
        lines_max = max(len(d) for _, d in wrapped)
        box_h = 52.0 + 16.0 * lines_max + (6.0 if any(d != [""] for _, d in wrapped) else 0.0)
        height = _spec_numbers(spec, "height", 96 + box_h, 120, 1400)
        top = (height - box_h) / 2 + 12
        svg = Svg(width, height)
        _title(svg, spec, "Method overview")
        svg.add('<g id="steps">')
        centers = []
        for i, (title, detail) in enumerate(wrapped):
            x = margin + i * (box_w + gap)
            svg.rect(x, top, box_w, box_h, fill=fill, stroke=color, sw=1.8, rx=10)
            svg.text(x + box_w / 2, top + 26, title, size=13, weight="bold", anchor="middle", fill="#11324d")
            for line_index, line in enumerate(detail):
                if line:
                    svg.text(x + box_w / 2, top + 46 + 16 * line_index, line, size=11, anchor="middle", fill="#33506a")
            centers.append((x, x + box_w))
        for i in range(len(centers) - 1):
            x1 = centers[i][1] + 4
            x2 = centers[i + 1][0] - 5
            y = top + box_h / 2
            svg.line(x1, y, x2, y, stroke=color, sw=2.0)
            svg.add(f'<polygon points="{x2},{y} {x2 - 8},{y - 5} {x2 - 8},{y + 5}" fill="{color}"/>')
        svg.add("</g>")
        return svg.render()
    # vertical
    box_w = width - 2 * margin - 24
    heights = [44.0 + 16.0 * len(d) for _, d in wrapped]
    gap = 26.0
    content_h = sum(heights) + gap * (len(steps) - 1)
    height = max(_spec_numbers(spec, "height", int(content_h + 110), 160, 1600), content_h + 86)
    svg = Svg(width, height)
    _title(svg, spec, "Method overview")
    svg.add('<g id="steps">')
    y = 52.0
    x = margin + 12
    for i, ((title, detail), box_h) in enumerate(zip(wrapped, heights)):
        svg.rect(x, y, box_w, box_h, fill=fill, stroke=color, sw=1.8, rx=10)
        svg.text(x + 16, y + 24, title, size=13, weight="bold", fill="#11324d")
        for line_index, line in enumerate(detail):
            svg.text(x + 16, y + 42 + 16 * line_index, line, size=11, fill="#33506a")
        if i < len(steps) - 1:
            cx = x + box_w / 2
            svg.line(cx, y + box_h + 3, cx, y + box_h + gap - 5, stroke=color, sw=2.0)
            svg.add(f'<polygon points="{cx},{y + box_h + gap - 2} {cx - 5},{y + box_h + gap - 10} {cx + 5},{y + box_h + gap - 10}" fill="{color}"/>')
        y += box_h + gap
    svg.add("</g>")
    return svg.render()


DRAWERS = {
    "bar": draw_bar,
    "grouped_bar": draw_grouped_bar,
    "line": draw_line,
    "scatter": draw_scatter,
    "flow": draw_flow,
}


def render_spec(spec) -> tuple[str, str]:
    """Return (file_stem, svg_text) for one figure spec."""
    if not isinstance(spec, dict):
        raise FigureError("a figure spec must be a JSON object")
    kind = spec.get("type")
    if kind not in DRAWERS:
        raise FigureError(f"type must be one of: {', '.join(TYPES)}")
    name = spec.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise FigureError("name must be a non-empty string")
    stem = name.strip() if name else kind
    if any(ch in stem for ch in '\\/:*?"<>|') or stem in (".", ".."):
        raise FigureError("name must be a plain file name (no path separators)")
    return stem, DRAWERS[kind](spec)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render editable SVG figures from JSON specs.")
    parser.add_argument("spec", help="JSON file with one spec object or a list of spec objects")
    parser.add_argument("--out", required=True, help="Output .svg file (single spec) or directory (list of specs)")
    args = parser.parse_args(argv)
    try:
        raw = Path(args.spec).read_text(encoding="utf-8")
        data = json.loads(raw)
        specs = data if isinstance(data, list) else [data]
        if not specs:
            raise FigureError("spec list is empty")
        out = Path(args.out)
        written = []
        if len(specs) > 1 and out.suffix.lower() == ".svg":
            raise FigureError("a list of specs needs a directory for --out, not a .svg file")
        if len(specs) == 1 and out.suffix.lower() != "" and not out.is_dir():
            stem, svg = render_spec(specs[0])
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(svg, encoding="utf-8")
            written.append(out)
        else:
            out.mkdir(parents=True, exist_ok=True)
            seen = set()
            for spec in specs:
                stem, svg = render_spec(spec)
                if stem in seen:
                    raise FigureError(f"duplicate figure name '{stem}' in a multi-spec file; set distinct 'name' values")
                seen.add(stem)
                target = out / f"{stem}.svg"
                target.write_text(svg, encoding="utf-8")
                written.append(target)
        for path in written:
            print(f"wrote {path.as_posix()} ({path.stat().st_size} bytes)")
        return 0
    except FigureError as exc:
        print(f"error: {exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: spec is not valid JSON: {exc}")
        return 2
    except OSError as exc:
        print(f"error: {exc}")
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
