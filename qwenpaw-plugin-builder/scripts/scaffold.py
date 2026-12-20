# -*- coding: utf-8 -*-
"""Scaffold a working QwenPaw 2.x tool plugin from a short brief.

Usage:
    python scripts/scaffold.py ./my-plugin --id my-plugin --name "My Plugin" \
        --description "One sentence for the agent." --tool my_tool_analyze [--author "Name"] [--force]

The generated project is a complete, offline-testable plugin:
manifest, host wrapper (main.py), pure-stdlib core (core.py), unit tests,
a PluginTestHost integration test, zip builder and a dist verifier.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
TOOL_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def _render(text: str, values: dict[str, str]) -> str:
    for key, value in values.items():
        text = text.replace(f"@@{key}@@", value)
    return text


PLUGIN_JSON = """{
  "id": "@@ID@@",
  "name": "@@NAME@@",
  "version": "1.0.0",
  "type": "tool",
  "description": "@@DESC_JSON@@",
  "author": "@@AUTHOR@@",
  "entry": {"backend": "main.py"},
  "dependencies": [],
  "qwenpaw_version": {"min": "2.0.0", "max": "2.99.0"},
  "sdk": {"version": "1.2.0", "capabilities": ["tools", "logging"]}
}
"""

CORE_PY = '''# -*- coding: utf-8 -*-
"""Pure-stdlib logic for @@NAME@@. Keep qwenpaw imports out of this file."""

from __future__ import annotations


class PluginError(Exception):
    """Domain error surfaced to the agent as a tool error."""


# EDIT: replace analyze() and format_report() with the real deterministic logic.
def analyze(text: str) -> dict:
    lines = text.splitlines()
    words = text.split()
    return {
        "characters": len(text),
        "characters_no_spaces": sum(1 for ch in text if not ch.isspace()),
        "words": len(words),
        "lines": len(lines),
        "longest_line": max((len(line) for line in lines), default=0),
    }


def format_report(stats: dict, path: str) -> str:
    return (
        f"Text stats for {path}\\n"
        f"- characters: {stats['characters']} (without whitespace: {stats['characters_no_spaces']})\\n"
        f"- words: {stats['words']}\\n"
        f"- lines: {stats['lines']} (longest line: {stats['longest_line']} chars)"
    )
'''

MAIN_PY = '''# -*- coding: utf-8 -*-
"""@@NAME@@ plugin entry: workspace-safe tool over the pure core."""

from __future__ import annotations

from qwenpaw.plugins import PluginContext, SDKAccessError, SDKError
from qwenpaw.plugins.tools import ToolContext, ToolResult, ToolSpec

import core

TOOL_NAME = "@@TOOL@@"
MAX_BYTES = 2 * 1024 * 1024


def _string_arg(arguments: dict, key: str, *, required: bool = False) -> str:
    value = arguments.get(key, "")
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise core.PluginError(f"Argument {key} must be a string")
    value = value.strip()
    if required and not value:
        raise core.PluginError(f"Missing required argument: {key}")
    return value


class Plugin:
    async def analyze(self, call: ToolContext, arguments: dict) -> ToolResult:
        try:
            path_text = _string_arg(arguments, "path", required=True)
            # EDIT: every workspace path must go through resolve_path().
            try:
                path = await call.workspace_ops.resolve_path(path_text)
            except SDKAccessError as exc:
                raise core.PluginError(
                    f"path must stay inside the workspace: {path_text} ({exc})"
                ) from exc
            if not path.is_file():
                raise core.PluginError(f"File not found in workspace: {path_text}")
            if path.stat().st_size > MAX_BYTES:
                raise core.PluginError(f"File is larger than {MAX_BYTES} bytes: {path_text}")
            text = path.read_text(encoding="utf-8", errors="replace")
            stats = core.analyze(text)
            call.logger.info(
                "@@TOOL@@",
                fields={"workspace_id": call.workspace_id, "words": stats["words"]},
            )
            return ToolResult.text(core.format_report(stats, path_text))
        except core.PluginError as exc:
            return ToolResult.text(str(exc), is_error=True)
        except SDKError as exc:
            return ToolResult.text(f"Workspace access denied: {exc}", is_error=True)
        except OSError as exc:
            return ToolResult.text(f"Could not read file: {exc}", is_error=True)

    def register(self, context: PluginContext) -> None:
        # EDIT: tool name, description, input_schema and handler must stay in sync.
        context.register_tool(
            ToolSpec(
                name=TOOL_NAME,
                description="@@DESC@@",
                handler=self.analyze,
                input_schema={
                    "type": "object",
                    "properties": {
                        "path": {
                            "type": "string",
                            "description": "Text file path relative to the workspace",
                        },
                    },
                    "required": ["path"],
                    "additionalProperties": False,
                },
                enabled=True,
                tool_type="file",
                timeout=60,
            ),
        )


plugin = Plugin()
'''

TEST_CORE = '''# -*- coding: utf-8 -*-
"""Stdlib-only unit tests for the pure core. Run: python -m unittest discover -s tests -v"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import core


class CoreTests(unittest.TestCase):
    def test_analyze_counts(self):
        stats = core.analyze("hello world\\nsecond line\\n")
        self.assertEqual(stats["characters"], 24)
        self.assertEqual(stats["characters_no_spaces"], 20)
        self.assertEqual(stats["words"], 4)
        self.assertEqual(stats["lines"], 2)
        self.assertEqual(stats["longest_line"], 11)

    def test_analyze_empty_text(self):
        stats = core.analyze("")
        self.assertEqual(stats, {
            "characters": 0,
            "characters_no_spaces": 0,
            "words": 0,
            "lines": 0,
            "longest_line": 0,
        })

    def test_format_report_mentions_path(self):
        text = core.format_report(core.analyze("one two"), "notes/a.txt")
        self.assertIn("notes/a.txt", text)
        self.assertIn("words: 2", text)


if __name__ == "__main__":
    unittest.main()
'''

TEST_HOST = '''# -*- coding: utf-8 -*-
"""Integration tests against the real QwenPaw public SDK PluginTestHost.

Run with the QwenPaw interpreter:
    <qwenpaw-venv>/python -m unittest tests.test_plugin_host -v
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from qwenpaw.plugins.testing import PluginTestHost
except Exception:  # plain python without QwenPaw installed
    PluginTestHost = None

TOOL_NAME = "@@TOOL@@"


def text_of(result) -> str:
    return "".join(block.text for block in result.content)


@unittest.skipIf(PluginTestHost is None, "QwenPaw runtime is not installed in this interpreter")
class PluginHostTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="@@ID@@-host-")).resolve()
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))
        self.workspace = self.tmp / "workspaces" / "test"
        self.workspace.mkdir(parents=True, exist_ok=True)

    async def test_tool_registered_and_called(self):
        notes = self.workspace / "notes"
        notes.mkdir(parents=True, exist_ok=True)
        (notes / "hello.txt").write_text("hello world\\nsecond line\\n", encoding="utf-8")

        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            tools = await host.available_tools(workspace_id="test")
            self.assertIn(TOOL_NAME, tools)

            result = await host.call_tool(TOOL_NAME, {"path": "notes/hello.txt"})
            self.assertFalse(result.is_error, text_of(result))
            text = text_of(result)
            self.assertIn("Text stats for notes/hello.txt", text)
            self.assertIn("words: 4", text)
            self.assertIn("lines: 2", text)

    async def test_missing_file_and_workspace_escape_are_rejected(self):
        (self.tmp / "outside.txt").write_text("secret", encoding="utf-8")

        async with PluginTestHost(self.tmp) as host:
            await host.load(ROOT)
            await host.available_tools(workspace_id="test")

            missing = await host.call_tool(TOOL_NAME, {"path": "nope.txt"})
            self.assertTrue(missing.is_error)
            self.assertIn("File not found in workspace", text_of(missing))

            escape = await host.call_tool(TOOL_NAME, {"path": "../outside.txt"})
            self.assertTrue(escape.is_error)
            self.assertIn("inside the workspace", text_of(escape))

            absolute = await host.call_tool(TOOL_NAME, {"path": str(self.tmp / "outside.txt")})
            self.assertTrue(absolute.is_error)
            self.assertIn("inside the workspace", text_of(absolute))

            with self.assertRaises(Exception):
                await host.call_tool(TOOL_NAME, {})
            with self.assertRaises(Exception):
                await host.call_tool(TOOL_NAME, {"path": "a.txt", "extra": 1})


if __name__ == "__main__":
    unittest.main()
'''

BUILD_ZIP = '''# -*- coding: utf-8 -*-
"""Build the marketplace zip for @@NAME@@ (runtime files only)."""

from __future__ import annotations

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = ("plugin.json", "main.py", "core.py", "README.md", "LICENSE")


def main() -> int:
    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    out_dir = ROOT / "dist"
    out_dir.mkdir(exist_ok=True)
    archive = out_dir / f"{manifest['id']}-{manifest['version']}.zip"

    missing = [name for name in INCLUDE if not (ROOT / name).is_file()]
    if missing:
        print("missing files:", missing)
        return 1

    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name in INCLUDE:
            zf.write(ROOT / name, arcname=f"{manifest['id']}/{name}")

    data = archive.read_bytes()
    print(f"built {archive.relative_to(ROOT).as_posix()} ({len(data)} bytes)")
    print(f"sha256 {hashlib.sha256(data).hexdigest()}")
    with zipfile.ZipFile(archive) as zf:
        for item in zf.infolist():
            print(f"  {item.filename}  {item.file_size} bytes")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
'''

VERIFY_DIST = '''# -*- coding: utf-8 -*-
"""Verify the built zip: unzip, run the official checker, run a PluginTestHost smoke call.

Run with the QwenPaw interpreter (needs 2.x installed):
    <qwenpaw-venv>/python scripts/verify_dist.py
"""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL_NAME = "@@TOOL@@"
# EDIT: keep this sample call in sync with your tool's input_schema.
SAMPLE_FILES = {"sample.txt": "hello world\\nsecond line\\n"}
SAMPLE_ARGS = {"path": "sample.txt"}
EXPECTED_TEXT = "words: 4"


def extract_zip(archive: Path, target: Path) -> Path:
    with zipfile.ZipFile(archive) as zf:
        bad = zf.testzip()
        if bad is not None:
            raise SystemExit(f"corrupt zip member: {bad}")
        zf.extractall(target)
    plugin_dirs = [path.parent for path in target.rglob("plugin.json")]
    if len(plugin_dirs) != 1:
        raise SystemExit(f"expected one plugin.json in zip, found {len(plugin_dirs)}")
    return plugin_dirs[0]


def run_checker(plugin_dir: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "qwenpaw.plugins.check", str(plugin_dir), "--runtime"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=str(plugin_dir.parent),
    )
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"checker output is not JSON: {exc}\\n{proc.stdout[:500]}\\n{proc.stderr[:500]}"
        )


def text_of(result) -> str:
    return "".join(block.text for block in result.content)


async def smoke(plugin_dir: Path, host_root: Path) -> None:
    from qwenpaw.plugins.testing import PluginTestHost

    workspace = host_root / "workspaces" / "test"
    workspace.mkdir(parents=True, exist_ok=True)
    for name, content in SAMPLE_FILES.items():
        target = workspace / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    async with PluginTestHost(host_root) as host:
        await host.load(plugin_dir)
        tools = await host.available_tools(workspace_id="test")
        if TOOL_NAME not in tools:
            raise SystemExit(f"tool not registered: {TOOL_NAME} (have {sorted(tools)})")
        result = await host.call_tool(TOOL_NAME, SAMPLE_ARGS)
        if result.is_error or EXPECTED_TEXT not in text_of(result):
            raise SystemExit(f"smoke call failed: {text_of(result)}")
    print(f"host smoke: PASS (tool {TOOL_NAME} registered, sample call returned expected text)")


def main() -> int:
    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    archive = ROOT / "dist" / f"{manifest['id']}-{manifest['version']}.zip"
    if not archive.is_file():
        print(f"missing archive: {archive} (run scripts/build_zip.py first)")
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="@@ID@@-dist-")).resolve()
    try:
        extracted = extract_zip(archive, tmp / "extracted")
        report = run_checker(extracted)
        print(
            "checker: ok={ok} runtime_checked={rt} compatibility={compat} findings={findings}".format(
                ok=report.get("ok"),
                rt=report.get("runtime_checked"),
                compat=report.get("compatibility"),
                findings=report.get("findings"),
            )
        )
        if not report.get("ok") or not report.get("runtime_checked") or report.get("compatibility") != "compatible":
            return 1
        asyncio.run(smoke(extracted, tmp / "host"))
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
'''

README = """# @@NAME@@

@@DESC@@

## Install

```bash
qwenpaw plugin install ./@@ID@@      # from the folder that contains this plugin
```

Requires QwenPaw 2.0.0 or newer (tested with the QwenPaw 2.x SDK 1.2.0).

## Tool

| Tool | Arguments | Returns |
|------|-----------|---------|
| `@@TOOL@@` | `path` (string, required): workspace-relative text file | character / word / line statistics |

## Verify locally

```bash
PYTHONUTF8=1 python -m unittest discover -s tests -v
PYTHONUTF8=1 python scripts/build_zip.py
PYTHONUTF8=1 <qwenpaw-venv>/python -m unittest tests.test_plugin_host -v
PYTHONUTF8=1 <qwenpaw-venv>/python scripts/verify_dist.py
```

## License

Apache License 2.0
"""

GITIGNORE = """__pycache__/
*.py[cod]
dist/
.DS_Store
Thumbs.db
"""


def build_files(values: dict[str, str]) -> dict[str, str]:
    desc_json = values["DESC"].replace("\\", "\\\\").replace('"', '\\"')
    local = dict(values, DESC_JSON=desc_json)
    files = {
        "plugin.json": _render(PLUGIN_JSON, local),
        "core.py": _render(CORE_PY, local),
        "main.py": _render(MAIN_PY, local),
        "tests/test_core.py": _render(TEST_CORE, local),
        "tests/test_plugin_host.py": _render(TEST_HOST, local),
        "scripts/build_zip.py": _render(BUILD_ZIP, local),
        "scripts/verify_dist.py": _render(VERIFY_DIST, local),
        "README.md": _render(README, local),
        ".gitignore": GITIGNORE,
    }
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Scaffold a QwenPaw tool plugin.")
    parser.add_argument("output", help="Directory to create for the new plugin")
    parser.add_argument("--id", required=True, help="Plugin id (lowercase-hyphen, e.g. text-stats)")
    parser.add_argument("--name", required=True, help="Display name")
    parser.add_argument("--description", required=True, help="One-sentence plugin description")
    parser.add_argument("--tool", required=True, help="Tool name the agent will call (snake_case)")
    parser.add_argument("--author", default="", help="Author name (optional)")
    parser.add_argument("--force", action="store_true", help="Write into a non-empty directory")
    args = parser.parse_args(argv)

    if not ID_RE.match(args.id):
        print(f"error: --id must match {ID_RE.pattern}")
        return 2
    if not TOOL_RE.match(args.tool):
        print(f"error: --tool must match {TOOL_RE.pattern}")
        return 2
    name = args.name.strip()
    desc = args.description.strip()
    if not name or not desc:
        print("error: --name and --description must not be empty")
        return 2

    out = Path(args.output).resolve()
    if out.exists() and any(out.iterdir()) and not args.force:
        print(f"error: {out} is not empty (use --force to write into it anyway)")
        return 2

    values = {"ID": args.id, "NAME": name, "DESC": desc, "TOOL": args.tool, "AUTHOR": args.author.strip()}
    files = build_files(values)
    license_src = SKILL_DIR / "assets" / "LICENSE"
    if license_src.is_file():
        files["LICENSE"] = license_src.read_text(encoding="utf-8")

    for rel, content in files.items():
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")

    print(f"scaffolded {args.id} -> {out}")
    for rel in sorted(files):
        print(f"  {rel}")
    print("next:")
    print(f"  cd {out}")
    print("  PYTHONUTF8=1 python -m unittest discover -s tests -v")
    print("  PYTHONUTF8=1 python scripts/build_zip.py")
    print("  PYTHONUTF8=1 <qwenpaw-venv>/python -m unittest tests.test_plugin_host -v")
    print("  PYTHONUTF8=1 <qwenpaw-venv>/python scripts/verify_dist.py")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
