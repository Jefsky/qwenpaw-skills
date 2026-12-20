# QwenPaw plugin anatomy (SDK 1.2.0, QwenPaw 2.x)

## Manifest (`plugin.json`)

| Field | Value in the scaffold | Notes |
|-------|----------------------|-------|
| `id` | lowercase-hyphen | Also the folder name inside the zip and the install folder name |
| `name` | display name | Shown in the marketplace and plugin list |
| `version` | `1.0.0` | Bump on every marketplace upload; a version can only be published once |
| `type` | `tool` | Tool plugins register callable tools for the agent |
| `description` | one sentence | English or Chinese, no trailing period needed |
| `author` | your name | Shown on the plugin page |
| `entry.backend` | `main.py` | Python entry file, loaded by the host |
| `dependencies` | `[]` | Third-party packages only; standard library is always available |
| `qwenpaw_version` | `min 2.0.0`, `max 2.99.0` | Host compatibility range |
| `sdk.version` | `1.2.0` | Public plugin SDK version |
| `sdk.capabilities` | `["tools","logging"]` | Add `"storage"` when the plugin calls `call.storage`; add others only when used |

## Entry contract (`main.py`)

```python
from qwenpaw.plugins import PluginContext, SDKAccessError, SDKError
from qwenpaw.plugins.tools import ToolContext, ToolResult, ToolSpec
import core


class Plugin:
    async def handler(self, call: ToolContext, arguments: dict) -> ToolResult:
        ...

    def register(self, context: PluginContext) -> None:
        context.register_tool(ToolSpec(
            name="my_tool",
            description="What it does, when to call it.",
            handler=self.handler,
            input_schema={"type": "object", "properties": {...}, "required": [...], "additionalProperties": False},
            enabled=True,
            tool_type="file",   # "file" for workspace file tools; "network" is the default
            timeout=60,
        ))


plugin = Plugin()
```

- The host validates arguments against `input_schema` before calling the handler:
  wrong types or unknown keys raise before your code runs, so `additionalProperties: false` is required.
- `ToolResult.text(text, is_error=True)` reports an expected failure to the agent; uncaught exceptions abort the tool call and look like a crash.
- `ToolContext` gives you `workspace_id`, `storage`, `logger` and `workspace_ops`:
  - `await call.workspace_ops.resolve_path(text)` → absolute `Path` inside the workspace, or raises `SDKAccessError`.
  - `call.workspace_ops.directory` → workspace root `Path`.
  - `call.storage.read_json(name, default)` / `write_json(name, data)` / `awrite_json(name, data)` → per-workspace storage.
  - `call.logger.info("event", fields={...})` → structured plugin log line.

## Safety checklist

- [ ] Every filesystem path comes from `resolve_path`; reject `SDKAccessError` with a short tool error.
- [ ] Outputs never overwrite an existing file unless the caller passes `overwrite: true`; back up first when they do.
- [ ] Arguments are validated by the schema and re-checked in the handler for semantic rules (ranges, enums).
- [ ] Errors are short, actionable sentences; no tracebacks in tool output.
- [ ] No network calls and no model calls unless the user explicitly asked for them.
- [ ] No secrets or machine-specific absolute paths in code, tests, README or zip.

## Gates (what good looks like)

```bash
PYTHONUTF8=1 python -m unittest discover -s tests -v
# Ran N tests ... OK (skipped=M)        <- host tests skip on plain python

PYTHONUTF8=1 python scripts/build_zip.py
# built dist/<id>-<version>.zip (... bytes)

PYTHONUTF8=1 <qwenpaw-venv>/python -m unittest tests.test_plugin_host -v
# Ran K tests ... OK

PYTHONUTF8=1 <qwenpaw-venv>/python -m unittest discover -s tests -v   # optional double check
PYTHONUTF8=1 <qwenpaw-venv>/python scripts/verify_dist.py
# checker: ok=True runtime_checked=True compatibility=compatible findings=[]
# host smoke: PASS (...)
```

The official checker (`python -m qwenpaw.plugins.check <plugin_dir> --runtime`) must be run from outside the plugin directory; the verifier handles that for you.

## Publishing (AgentScope Plugin Marketplace)

1. `scripts/build_zip.py` builds a zip whose single top-level folder contains only runtime files
   (`plugin.json`, `main.py`, `core.py`, `README.md`, `LICENSE`).
2. Upload the zip at https://platform.agentscope.io/plugins/publish, check the parsed fields
   (type Tool, entry `main.py`, SDK 1.2.0, QwenPaw range), pick Tool as plugin type, add the
   repository URL and changelog, confirm the license, then submit for security scan.
3. The page shows `Scanning` for about two minutes, then the plugin detail page shows
   `Safe` / `Passed platform security check`.
4. Install locally with `qwenpaw plugin install ./<id>` or from the marketplace page.

## Common failure modes

| Symptom | Cause | Fix |
|---------|-------|-----|
| Checker: missing `plugin` export | `main.py` has no module-level `plugin = Plugin()` | Add it |
| Checker: entry backend not found | `entry.backend` name differs from the file | Use `main.py` |
| Host test: tool not registered | `enabled=False`, or `register_tool` not called | Set `enabled=True` |
| `additionalProperties` error in host test | Schema lacks `additionalProperties: false` | Add it |
| Escape test passes unexpectedly | Path handled with `Path(...)` instead of `resolve_path` | Resolve through `workspace_ops.resolve_path` |
| Zip rejected by marketplace | runtime folder nesting or missing `plugin.json` at folder root | Rebuild with `scripts/build_zip.py` |
