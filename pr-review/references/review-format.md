# Review format, checklist and signal guide

## Finding template

```markdown
### [Blocker] SQL built with an f-string in find_user
- **Where:** `app/db.py:7`
- **Trigger:** `find_user(conn, "x' OR '1'='1")` — any email containing a quote.
- **Impact:** The quote breaks out of the string literal and changes the query; callers can read other users' rows.
- **Evidence:** `sql = f"SELECT * FROM users WHERE email = '{email}'"`
- **Fix:** Use a parameterized query: `conn.execute("SELECT * FROM users WHERE email = ?", (email,))`.
- **Test:** Add `test_find_user_rejects_quote` calling `find_user(conn, "o'hara@x.io")` and asserting it returns `None`.
```

Severity labels:

- **Blocker** — a security hole, data loss, crash, or broken core behavior on a realistic path. Request changes.
- **Should-fix** — a real defect or risk with a narrower trigger, a missing test for new behavior, a regression waiting to happen. Approve with comments or request changes depending on count.
- **Nit** — small, optional improvement. Never block on nits.

Verdict line: `Verdict: Request changes — 2 blockers, 2 should-fix.`

## Review checklist

**Function and contract**
- [ ] Does the change do what the PR description says, including edge cases it implies?
- [ ] Return shape, exceptions, CLI flags, API responses, events and file formats: are all callers/users updated?
- [ ] Removed or renamed public symbols: any remaining references?
- [ ] Off-by-one, empty input, missing key, None/null, first and last item.

**Security**
- [ ] Untrusted input reaching SQL, shell, HTML, templates, file paths, redirects or deserialization.
- [ ] Secrets or credentials in code, config, logs or tests.
- [ ] Auth and permission checks on new endpoints or actions.
- [ ] TLS verification, weak hashing, disabled security flags.

**Reliability and failure paths**
- [ ] Errors caught narrowly; nothing swallowed silently; failures visible to callers or logs.
- [ ] Timeouts, retries, partial writes, cleanup on failure.
- [ ] Shared state, ordering, double execution, concurrency.

**Compatibility and data**
- [ ] Migrations, backfills, old records, old clients, feature flags.
- [ ] Dependency, CI and config changes: pinned, justified, reversible.

**Tests**
- [ ] Each new behavior and each fixed bug has a test that fails without the change.
- [ ] Assertions check outcomes, not just that the call did not raise.
- [ ] No skipped, deleted or loosened tests without a stated reason.

**Performance**
- [ ] N+1 queries, unbounded loops or reads, work repeated inside a loop.

## Signal-to-check table (`pr_digest.py`)

| Signal | Severity | What to verify in context |
| --- | --- | --- |
| `sec.dynamic_exec` | high | Is the input attacker-controlled? `eval`/`exec`/`new Function` on it is a blocker even in "trusted" scripts. |
| `sec.shell_true` / `os.system` | high | Does the command contain any variable part? Require an argument list; quoting is not a fix. |
| `sec.unsafe_deserialize` | high | `pickle`/`marshal`/`yaml.load` on data from disk, network or a queue. `yaml.safe_load` is fine. |
| `sec.tls_verify_off` | high | `verify=False` anywhere outside a test is a blocker unless scoped and documented. |
| `sec.hardcoded_secret` | high | Live credential? Move to env/secret store, and note that it is already in git history so it should be rotated. Placeholders are skipped by the script. |
| `sec.sql_concat` | medium | Formatting or concatenating a variable into SQL. Require parameter binding; string escaping is not a fix. |
| `sec.html_sink` | medium | `innerHTML`, `dangerouslySetInnerHTML`, `document.write` with non-constant input. Require sanitizing or `textContent`. |
| `sec.weak_hash` | low | MD5/SHA1 for passwords or signatures is a finding; as a non-security checksum it is fine. |
| `err.broad_except` | medium | Does `except Exception` / bare `except` hide a failure the caller must see? Is there logging or re-raise? |
| `misc.todo_added` | low | Is the unfinished work required for this PR to be correct? If yes, blocker; if no, nit. |
| `misc.debug_leftover` | low | Remove, or replace with the project logger. |
| `test.skip_added` | medium | Why is it skipped, is there a linked issue, and what regression goes unguarded meanwhile? |
| `test.test_file_deleted` | high | What coverage was lost and where did it move? Flag unless the file was replaced in the same PR. |

Digest notes also surface `test files changed`, `assertions +added -removed` and `deps`/`ci`/`migration` files; treat "no test files changed" as a prompt to ask which test covers the new behavior, not as an automatic finding.

## Worked example: `assets/example.diff`

The diff adds a SQL helper, a subprocess runner, a settings module, a dependency and two tests. `pr_digest.py` reports 7 signals (2 high, 4 medium, 1 low). A good review turns them into:

1. **[Blocker] SQL built with an f-string in `find_user`** — `app/db.py:7`. Trigger: an email containing a quote (`x' OR '1'='1`). Impact: query logic is rewritten; returns or leaks other rows. Fix: `conn.execute("SELECT * FROM users WHERE email = ?", (email,))`. Test: the skipped `test_find_user_special_chars` case would have caught it.
2. **[Blocker] `run()` executes through a shell and swallows every failure** — `app/runner.py:5-7`. Trigger: a command whose arguments include user input (shell injection), or any failing command (the `except Exception: pass` returns `None`, so callers hit `AttributeError` on `.returncode` later, far from the cause). Fix: argument list, drop `shell=True`, let `CalledProcessError` propagate or re-raise a typed error.
3. **[Should-fix] API key committed to the repository** — `app/settings.py:1`. Trigger: anyone with repo read access. Impact: live key exposure that persists in git history. Fix: read from the environment, rotate the key, add the file to `.gitignore` if needed.
4. **[Should-fix] New behavior untested and one test skipped** — `tests/test_db.py:9`. `delete_user` and `find_user` have no passing tests; `@pytest.mark.skip(reason="flaky")` disables the only special-character case. Fix: parameterize the SQL, keep the test enabled, add a test for `delete_user`.
5. **[Nit] `# TODO return a proper result object`** — `app/runner.py:9`. Either file a follow-up or return a small result object now.

`Verdict: Request changes — 2 blockers, 2 should-fix, 1 nit.` The `sec.sql_concat` hit on `app/db.py:11` is folded into finding 1's fix (same pattern, same remedy); `requirements.txt` (`requests==2.31.0`) is pinned and needs no comment beyond confirming the dependency is intended.
