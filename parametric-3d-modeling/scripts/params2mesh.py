# -*- coding: utf-8 -*-
"""Parametric mesh generator: JSON spec -> STL (ASCII / binary) or OBJ.

Usage:
    python scripts/params2mesh.py spec.json --out out/model.stl
    python scripts/params2mesh.py spec.json --set post_h=90 --set base_w=120 --out out/tall.stl
    python scripts/params2mesh.py spec.json --list
    python scripts/params2mesh.py spec.json --out out/model.obj --format obj

Spec (JSON):
    {
      "name": "phone-stand",
      "parameters": {"base_w": 80, "post_h": 70},
      "parts": [
        {"name": "base", "primitive": "box", "size": ["base_w", 60, 6], "translate": [0, 0, 3]},
        {"name": "post", "primitive": "box", "size": [12, "base_w/8", "post_h"], "translate": [0, 0, "post_h/2+3"]}
      ]
    }

Numeric fields may be numbers or arithmetic expressions over the parameters
(+ - * / // % ** and parentheses). Re-run with new --set values to regenerate.
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import struct
import sys
from pathlib import Path

NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
MAX_SEGMENTS = 256
COMMON_PART_KEYS = {"name", "primitive", "translate", "rotate", "scale"}
PRIMITIVE_KEYS = {
    "box": {"size"},
    "sphere": {"radius", "segments", "rings"},
    "cylinder": {"radius", "height", "segments"},
    "cone": {"radius", "height", "segments"},
    "torus": {"major_radius", "minor_radius", "major_segments", "minor_segments"},
}


class SpecError(Exception):
    """Invalid spec, parameter or argument."""


# --------------------------------------------------------------------------- expressions

_ALLOWED_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a ** b,
}
_ALLOWED_UNARY = {ast.UAdd: lambda a: a, ast.USub: lambda a: -a}


def _eval_node(node: ast.AST, env: dict[str, float]) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in env:
            known = ", ".join(sorted(env)) or "(none)"
            raise SpecError(f"unknown parameter '{node.id}' (known: {known})")
        return float(env[node.id])
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINOPS:
        try:
            return _ALLOWED_BINOPS[type(node.op)](_eval_node(node.left, env), _eval_node(node.right, env))
        except ZeroDivisionError as exc:
            raise SpecError("division by zero in expression") from exc
        except OverflowError as exc:
            raise SpecError("expression overflow") from exc
    if isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        return _ALLOWED_UNARY[type(node.op)](_eval_node(node.operand, env))
    raise SpecError("only numbers, parameter names, + - * / // % ** and parentheses are allowed")


def evaluate(value, env: dict[str, float], label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise SpecError(f"{label} must be a number or an expression string")
    if isinstance(value, (int, float)):
        result = float(value)
    else:
        text = value.strip()
        if not text or len(text) > 200:
            raise SpecError(f"{label}: empty or too long expression")
        try:
            tree = ast.parse(text, mode="eval")
        except SyntaxError as exc:
            raise SpecError(f"{label}: invalid expression '{text}'") from exc
        result = _eval_node(tree, env)
    if not math.isfinite(result):
        raise SpecError(f"{label} is not a finite number")
    return result


def evaluate_vector(value, env: dict[str, float], label: str, length: int) -> list[float]:
    if not isinstance(value, list) or len(value) != length:
        raise SpecError(f"{label} must be a list of {length} numbers or expressions")
    return [evaluate(item, env, f"{label}[{i}]") for i, item in enumerate(value)]


def evaluate_int(value, env: dict[str, float], label: str, low: int, high: int) -> int:
    number = evaluate(value, env, label)
    if number != int(number) or not (low <= int(number) <= high):
        raise SpecError(f"{label} must be an integer between {low} and {high} (got {value!r})")
    return int(number)


# --------------------------------------------------------------------------- primitives

def make_box(args: dict, env: dict) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    size = evaluate_vector(args.get("size"), env, "size", 3)
    if any(part <= 0 for part in size):
        raise SpecError("box size entries must be greater than 0")
    hx, hy, hz = (part / 2 for part in size)
    verts = [(-hx, -hy, -hz), (hx, -hy, -hz), (hx, hy, -hz), (-hx, hy, -hz),
             (-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz)]
    faces = [(0, 3, 2), (0, 2, 1), (4, 5, 6), (4, 6, 7), (0, 1, 5), (0, 5, 4),
             (1, 2, 6), (1, 6, 5), (2, 3, 7), (2, 7, 6), (3, 0, 4), (3, 4, 7)]
    return verts, faces


def make_sphere(args: dict, env: dict) -> tuple[list, list]:
    radius = evaluate(args.get("radius"), env, "radius")
    if radius <= 0:
        raise SpecError("sphere radius must be greater than 0")
    segments = evaluate_int(args.get("segments", 32), env, "segments", 3, MAX_SEGMENTS)
    rings = evaluate_int(args.get("rings", 16), env, "rings", 2, MAX_SEGMENTS)
    verts = [(0.0, 0.0, radius)]
    for i in range(1, rings):
        theta = math.pi * i / rings
        z = radius * math.cos(theta)
        rr = radius * math.sin(theta)
        for j in range(segments):
            phi = 2 * math.pi * j / segments
            verts.append((rr * math.cos(phi), rr * math.sin(phi), z))
    bottom = len(verts)
    verts.append((0.0, 0.0, -radius))
    faces = []
    ring_start = lambda i: 1 + (i - 1) * segments  # noqa: E731
    for j in range(segments):
        faces.append((0, ring_start(1) + j, ring_start(1) + (j + 1) % segments))
    for i in range(1, rings - 1):
        upper, lower = ring_start(i), ring_start(i + 1)
        for j in range(segments):
            jn = (j + 1) % segments
            faces.append((upper + j, lower + j, lower + jn))
            faces.append((upper + j, lower + jn, upper + jn))
    last = ring_start(rings - 1)
    for j in range(segments):
        faces.append((bottom, last + (j + 1) % segments, last + j))
    return verts, faces


def make_cylinder(args: dict, env: dict) -> tuple[list, list]:
    radius = evaluate(args.get("radius"), env, "radius")
    height = evaluate(args.get("height"), env, "height")
    if radius <= 0 or height <= 0:
        raise SpecError("cylinder radius and height must be greater than 0")
    segments = evaluate_int(args.get("segments", 32), env, "segments", 3, MAX_SEGMENTS)
    hz = height / 2
    verts = []
    for j in range(segments):
        phi = 2 * math.pi * j / segments
        verts.append((radius * math.cos(phi), radius * math.sin(phi), -hz))
    for j in range(segments):
        phi = 2 * math.pi * j / segments
        verts.append((radius * math.cos(phi), radius * math.sin(phi), hz))
    bottom_center = len(verts)
    verts.append((0.0, 0.0, -hz))
    top_center = len(verts)
    verts.append((0.0, 0.0, hz))
    faces = []
    for j in range(segments):
        jn = (j + 1) % segments
        b, bn, t, tn = j, jn, segments + j, segments + jn
        faces.append((t, b, bn))
        faces.append((t, bn, tn))
        faces.append((top_center, t, tn))
        faces.append((bottom_center, bn, b))
    return verts, faces


def make_cone(args: dict, env: dict) -> tuple[list, list]:
    radius = evaluate(args.get("radius"), env, "radius")
    height = evaluate(args.get("height"), env, "height")
    if radius <= 0 or height <= 0:
        raise SpecError("cone radius and height must be greater than 0")
    segments = evaluate_int(args.get("segments", 32), env, "segments", 3, MAX_SEGMENTS)
    hz = height / 2
    verts = []
    for j in range(segments):
        phi = 2 * math.pi * j / segments
        verts.append((radius * math.cos(phi), radius * math.sin(phi), -hz))
    base_center = len(verts)
    verts.append((0.0, 0.0, -hz))
    apex = len(verts)
    verts.append((0.0, 0.0, hz))
    faces = []
    for j in range(segments):
        jn = (j + 1) % segments
        faces.append((apex, j, jn))
        faces.append((base_center, jn, j))
    return verts, faces


def make_torus(args: dict, env: dict) -> tuple[list, list]:
    major = evaluate(args.get("major_radius"), env, "major_radius")
    minor = evaluate(args.get("minor_radius"), env, "minor_radius")
    if major <= 0 or minor <= 0:
        raise SpecError("torus major_radius and minor_radius must be greater than 0")
    if minor >= major:
        raise SpecError("torus minor_radius must be smaller than major_radius")
    major_segments = evaluate_int(args.get("major_segments", 32), env, "major_segments", 3, MAX_SEGMENTS)
    minor_segments = evaluate_int(args.get("minor_segments", 16), env, "minor_segments", 3, MAX_SEGMENTS)
    verts = []
    for i in range(major_segments):
        u = 2 * math.pi * i / major_segments
        for j in range(minor_segments):
            v = 2 * math.pi * j / minor_segments
            rr = major + minor * math.cos(v)
            verts.append((rr * math.cos(u), rr * math.sin(u), minor * math.sin(v)))
    idx = lambda i, j: (i % major_segments) * minor_segments + (j % minor_segments)  # noqa: E731
    faces = []
    for i in range(major_segments):
        for j in range(minor_segments):
            a, b, c, d = idx(i, j), idx(i + 1, j), idx(i + 1, j + 1), idx(i, j + 1)
            faces.append((a, b, c))
            faces.append((a, c, d))
    return verts, faces


PRIMITIVES = {
    "box": (make_box, {"size"}),
    "sphere": (make_sphere, {"radius"}),
    "cylinder": (make_cylinder, {"radius", "height"}),
    "cone": (make_cone, {"radius", "height"}),
    "torus": (make_torus, {"major_radius", "minor_radius"}),
}


# --------------------------------------------------------------------------- transforms

def _rotate(point, degrees):
    x, y, z = point
    rx, ry, rz = (math.radians(v) for v in degrees)
    cx, sx, cy, sy, cz, sz = math.cos(rx), math.sin(rx), math.cos(ry), math.sin(ry), math.cos(rz), math.sin(rz)
    y, z = y * cx - z * sx, y * sx + z * cx
    x, z = x * cy + z * sy, -x * sy + z * cy
    x, y = x * cz - y * sz, x * sz + y * cz
    return x, y, z


def _transform(verts, scale, rotate, translate):
    out = []
    for x, y, z in verts:
        x, y, z = _rotate((x * scale, y * scale, z * scale), rotate)
        out.append((x + translate[0], y + translate[1], z + translate[2]))
    return out


# --------------------------------------------------------------------------- spec

def load_spec(path: Path) -> dict:
    try:
        spec = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SpecError(f"cannot read spec: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise SpecError(f"spec is not valid JSON: {exc}") from exc
    if not isinstance(spec, dict):
        raise SpecError("spec root must be a JSON object")
    return spec


def resolve_parameters(spec: dict, overrides: dict[str, float]) -> dict[str, float]:
    raw = spec.get("parameters", {})
    if not isinstance(raw, dict):
        raise SpecError("'parameters' must be an object mapping names to numbers")
    env: dict[str, float] = {}
    for key, value in raw.items():
        if not NAME_RE.match(key):
            raise SpecError(f"parameter name '{key}' must match [A-Za-z_][A-Za-z0-9_]*")
        env[key] = evaluate(value, env, f"parameters.{key}")
    for key, value in overrides.items():
        if key not in env:
            known = ", ".join(sorted(env)) or "(none)"
            raise SpecError(f"--set {key}: unknown parameter (known: {known})")
        env[key] = evaluate(value, env, f"--set {key}")
    return env


def build_mesh(spec: dict, env: dict[str, float]):
    parts = spec.get("parts")
    if not isinstance(parts, list) or not parts:
        raise SpecError("'parts' must be a non-empty list")
    all_verts: list[tuple[float, float, float]] = []
    all_faces: list[tuple[int, int, int]] = []
    summary = []
    for index, part in enumerate(parts):
        label = f"parts[{index}]"
        if not isinstance(part, dict):
            raise SpecError(f"{label} must be an object")
        name = part.get("name") or f"part{index + 1}"
        if not isinstance(name, str):
            raise SpecError(f"{label}.name must be a string")
        primitive = part.get("primitive")
        if primitive not in PRIMITIVES:
            raise SpecError(f"{label} ({name}): primitive must be one of {', '.join(PRIMITIVES)}")
        unknown = sorted(set(part) - COMMON_PART_KEYS - PRIMITIVE_KEYS[primitive])
        if unknown:
            raise SpecError(f"{label} ({name}): unknown field(s): {', '.join(unknown)}")
        maker, required = PRIMITIVES[primitive]
        missing = sorted(key for key in required if key not in part)
        if missing:
            raise SpecError(f"{label} ({name}): {primitive} requires {', '.join(missing)}")
        verts, faces = maker(part, env)
        scale = evaluate(part.get("scale", 1), env, f"{label}.scale")
        if scale <= 0:
            raise SpecError(f"{label}.scale must be greater than 0")
        rotate = evaluate_vector(part.get("rotate", [0, 0, 0]), env, f"{label}.rotate", 3)
        translate = evaluate_vector(part.get("translate", [0, 0, 0]), env, f"{label}.translate", 3)
        verts = _transform(verts, scale, rotate, translate)
        offset = len(all_verts)
        all_verts.extend(verts)
        all_faces.extend((a + offset, b + offset, c + offset) for a, b, c in faces)
        summary.append({"name": name, "primitive": primitive, "triangles": len(faces)})
    return all_verts, all_faces, summary


# --------------------------------------------------------------------------- geometry stats

def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def signed_volume(verts, faces) -> float:
    total = 0.0
    for a, b, c in faces:
        total += _dot(verts[a], _cross(verts[b], verts[c]))
    return total / 6.0


def bounding_box(verts):
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


# --------------------------------------------------------------------------- writers

def _normal(a, b, c):
    nx, ny, nz = _cross(_sub(b, a), _sub(c, a))
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length == 0:
        return 0.0, 0.0, 0.0
    return nx / length, ny / length, nz / length


def _clean_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", name) or "model"


def write_ascii_stl(path: Path, name: str, verts, faces) -> None:
    lines = [f"solid {_clean_name(name)}"]
    for a, b, c in faces:
        va, vb, vc = verts[a], verts[b], verts[c]
        nx, ny, nz = _normal(va, vb, vc)
        lines.append(f"  facet normal {nx:.6e} {ny:.6e} {nz:.6e}")
        lines.append("    outer loop")
        for v in (va, vb, vc):
            lines.append(f"      vertex {v[0]:.6e} {v[1]:.6e} {v[2]:.6e}")
        lines.append("    endloop")
        lines.append("  endfacet")
    lines.append(f"endsolid {_clean_name(name)}")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")


def write_binary_stl(path: Path, name: str, verts, faces) -> None:
    header = f"binary stl {_clean_name(name)}".encode("ascii", "replace")[:80].ljust(80, b" ")
    chunks = [header, struct.pack("<I", len(faces))]
    for a, b, c in faces:
        va, vb, vc = verts[a], verts[b], verts[c]
        nx, ny, nz = _normal(va, vb, vc)
        chunks.append(struct.pack("<12fH", nx, ny, nz, *va, *vb, *vc, 0))
    path.write_bytes(b"".join(chunks))


def write_obj(path: Path, name: str, verts, faces) -> None:
    lines = [f"# parametric mesh: {_clean_name(name)}", f"o {_clean_name(name)}"]
    for x, y, z in verts:
        lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
    for a, b, c in faces:
        lines.append(f"f {a + 1} {b + 1} {c + 1}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


WRITERS = {"stl": write_ascii_stl, "stl-binary": write_binary_stl, "obj": write_obj}


# --------------------------------------------------------------------------- CLI

def _parse_overrides(items: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for item in items:
        if "=" not in item:
            raise SpecError(f"--set expects name=value, got '{item}'")
        key, text = item.split("=", 1)
        key = key.strip()
        text = text.strip()
        if not NAME_RE.match(key):
            raise SpecError(f"--set name '{key}' is not a valid parameter name")
        if not text:
            raise SpecError(f"--set {key}: value is empty")
        out[key] = text
    return out


def _format_value(value: float) -> str:
    return str(int(value)) if value == int(value) else f"{value:g}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a mesh from a parametric JSON spec.")
    parser.add_argument("spec", help="Path to the JSON model spec")
    parser.add_argument("--out", help="Output mesh path (.stl or .obj)")
    parser.add_argument("--format", choices=["stl", "stl-binary", "obj"], help="Output format (default: infer from --out)")
    parser.add_argument("--set", dest="overrides", action="append", default=[], metavar="NAME=VALUE",
                        help="Override a parameter (repeatable), e.g. --set height=90")
    parser.add_argument("--list", action="store_true", help="List parameters and parts, then exit")
    args = parser.parse_args(argv)

    try:
        spec = load_spec(Path(args.spec))
        env = resolve_parameters(spec, _parse_overrides(args.overrides))
        name = spec.get("name") or Path(args.spec).stem
        if args.list:
            print(f"model: {name}")
            print("parameters:")
            for key in spec.get("parameters", {}):
                print(f"  {key} = {_format_value(env[key])}")
            for index, part in enumerate(spec.get("parts", [])):
                label = part.get("name") or f"part{index + 1}" if isinstance(part, dict) else f"part{index + 1}"
                primitive = part.get("primitive", "?") if isinstance(part, dict) else "?"
                print(f"  part {label}: {primitive}")
            return 0
        if not args.out:
            raise SpecError("--out is required unless --list is used")
        out_path = Path(args.out)
        fmt = args.format or out_path.suffix.lower().lstrip(".")
        if fmt not in WRITERS:
            raise SpecError(f"cannot infer a format from '{out_path.name}' (use .stl, .obj or --format)")
        verts, faces, summary = build_mesh(spec, env)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        WRITERS[fmt](out_path, str(name), verts, faces)
        (lo, hi) = bounding_box(verts)
        size = tuple(round(hi[i] - lo[i], 4) for i in range(3))
        volume = signed_volume(verts, faces)
        print(f"model: {name} -> {out_path.as_posix()} ({fmt})")
        for item in summary:
            print(f"  part {item['name']}: {item['primitive']}, {item['triangles']} triangles")
        print(f"triangles: {len(faces)}, vertices: {len(verts)}")
        print(f"bounding box: x {lo[0]:.4g}..{hi[0]:.4g}, y {lo[1]:.4g}..{hi[1]:.4g}, z {lo[2]:.4g}..{hi[2]:.4g} (size {size[0]} x {size[1]} x {size[2]})")
        print(f"signed volume: {volume:.6g}" + ("  (WARNING: negative, normals point inward)" if volume < 0 else ""))
        return 0
    except SpecError as exc:
        print(f"error: {exc}")
        return 2
    except OSError as exc:
        print(f"error: cannot write output: {exc}")
        return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
