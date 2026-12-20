---
name: qwenpaw-plugin-scaffold
description: Turn a natural-language idea into an installable QwenPaw 2.x tool plugin with a manifest, host wrapper, pure core, tests, zip builder and official runtime verification. Use when asked to build, scaffold, generate, package, or verify a QwenPaw plugin, or when a developer describes a capability QwenPaw agents should call as a plugin tool.
license: Apache-2.0
---

# QwenPaw Plugin Scaffold

Generate a working `type=tool` plugin from a brief, replace the sample logic, then verify it with the official QwenPaw checker before publishing.

## Workflow

1. Pin the brief down to four things: plugin `id` (lowercase-hyphen, e.g. `csv-peek`), display name, a one-sentence description written for the agent, and the snake_case tool name(s) the agent will call. If the user gave only an idea, choose sensible names and say so.
2. Scaffold the project next to the user's work (never inside this skill folder):
   ```bash
   python scripts/scaffold.py ./<id> --id <id> --name "<Display Name>" --description "<one sentence>" --tool <tool_name> --author "<author>"
   ```
   The generated project already passes every gate below; it ships a sample "text file stats" tool so you can see a working pattern end to end.
3. Replace the sample logic:
   - `core.py` holds the deterministic, stdlib-only logic. It never imports `qwenpaw`.
   - `main.py` validates arguments, resolves workspace paths, calls `core`, and formats `ToolResult`. Update `ToolSpec.name`, `description`, `input_schema` (with `additionalProperties: false`) and the handler together.
   - Update `tests/test_core.py`, the sample call in `tests/test_plugin_host.py`, and `SAMPLE_FILES` / `SAMPLE_ARGS` / `EXPECTED_TEXT` in `scripts/verify_dist.py`.
   - Update `README.md` (tool table) and add any capabilities you start using to `sdk.capabilities` in `plugin.json`.
4. Run the gates in order:
   ```bash
   PYTHONUTF8=1 python -m unittest discover -s tests -v
   PYTHONUTF8=1 python scripts/build_zip.py
   PYTHONUTF8=1 <qwenpaw-venv>/python -m unittest tests.test_plugin_host -v
   PYTHONUTF8=1 <qwenpaw-venv>/python scripts/verify_dist.py
   ```
   `<qwenpaw-venv>` is an interpreter with QwenPaw 2.x installed (for example `D:/Tools/qwenpaw-venv/Scripts/python.exe`). Without it, only the host tests skip; say so instead of claiming them passed.
5. Report the result: plugin id, tool names, which gates ran with what output, the zip path/size, and the install command `qwenpaw plugin install ./<id>`.

## Design rules that keep plugins installable

- **One backend file entry**: `plugin.json` `entry.backend` must be `main.py`, and `main.py` must expose a module-level `plugin` object built from `Plugin`.
- **Register in `register(context)`**: every `ToolSpec` needs `enabled=True`, a JSON schema with `additionalProperties: false`, and a handler returning `ToolResult.text(...)` (use `is_error=True` for expected failures instead of raising).
- **Workspace paths go through `call.workspace_ops.resolve_path(text)`** and nothing else. Catch `SDKAccessError` and turn it into a tool error so `../` and absolute escapes are rejected.
- **Pure core stays pure**: no network, no model calls, no `qwenpaw` imports in `core.py`; that is what makes the stdlib unit tests runnable anywhere.
- **State belongs in `call.storage`** (workspace-isolated) and is written through `write_json` / `awrite_json`; treat missing or corrupt state as empty instead of crashing.
- **Never overwrite silently**: if a tool writes files, refuse existing targets by default, back up before an explicit overwrite, and offer an undo path.

## Resources

- `scripts/scaffold.py` — generates the full plugin project (`--help` lists options; refuses to overwrite a non-empty directory unless `--force`).
- `references/plugin-anatomy.md` — manifest fields, handler contract, manifest capabilities, publishing checklist, and the exact gates.
- `assets/LICENSE` — Apache 2.0 text copied into each generated project.
