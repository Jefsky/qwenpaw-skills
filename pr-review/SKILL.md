---
name: pr-review
description: "Review a GitHub pull request or patch in context: summarize the diff, flag risky additions such as injection, hardcoded secrets, skipped tests and swallowed errors, and write findings that state where the issue is, what triggers it and what it affects. Use when asked to review a PR, GitHub pull request, patch or diff, or to check code changes for functional, security, regression or test-coverage risks before merge."
license: Apache-2.0
---

# Pull Request Review

Review a change the way a careful teammate would: read the diff **and** the code around it, find real risks, and report each one with where it occurs, what triggers it and what it affects.

## Workflow

1. **Gather the change and its context.**
   - Diff: `gh pr diff <number> > pr.diff` or `git diff <base>...<head> > pr.diff`.
   - Intent: the PR title and description (`gh pr view <number>`); if neither exists, infer it from the diff and say you did.
   - Context: for every changed file, read the full file, its callers and its existing tests. A hunk alone hides contract changes and regressions outside the diff.
2. **Run the digest** for a structured triage of the diff:
   ```bash
   python scripts/pr_digest.py pr.diff --out digest.md
   python scripts/pr_digest.py pr.diff --json
   ```
   It reports per-file stats, flags (added/deleted/renamed, tests, deps, ci, migration, docs) and candidate signals (injection sinks, hardcoded secrets, dynamic SQL, broad excepts, skipped or deleted tests, TODOs, debug output). Signals are candidates, not verdicts: confirm each against the surrounding code and drop false positives.
3. **Read for what regex cannot see.** For each changed function or behavior check:
   - contract changes: return shape, raised errors, CLI flags, API responses, file formats, database schema; are all callers updated?
   - input at trust boundaries: user input, file contents, HTTP responses, shell arguments, HTML output;
   - failure paths: what happens on error, timeout, empty input, retry — and is an error swallowed or turned into a misleading success?
   - state and concurrency: shared mutable state, ordering assumptions, double execution;
   - compatibility: old data, old clients, feature flags, migrations;
   - performance traps: N+1 queries, unbounded loops, loading whole files into memory.
4. **Check the tests.** Does each new behavior have a test? Do assertions pin the behavior or only that it does not crash? Were tests skipped, deleted or loosened? If a test is missing, name the exact case that should be added.
5. **Write the review** in the format in `references/review-format.md`: verdict first, then findings ordered by severity. Open with one paragraph on what the PR does and what you checked.

## Rules

- Only report a finding you believe is real after reading context. If you could not verify something, say so explicitly as an open question instead of asserting it.
- Each finding needs **Where** (`path:line`), **Trigger** (concrete input or sequence), **Impact** (what breaks or is exposed), **Evidence** (the quoted line or the missing branch) and **Suggested fix** (including the test that would catch it).
- Use line numbers from the diff or from files you actually read. Never guess a line number.
- Do not copy secrets, tokens or credentials from the diff into the review; cite `path:line` and say the value is redacted.
- Skip pure style preferences. Report only what affects correctness, security, reliability, maintainability of the change, or the PR's stated goal. Out-of-scope issues go in a separate short "Out of scope" list.
- If nothing blocking is found, say so plainly and list what you checked plus residual risks or questions. Do not invent findings to sound thorough.

## Verdict

End with one of: **Approve**, **Approve with comments**, **Request changes**, followed by one sentence with the reason and the count by severity (e.g. "1 blocker, 2 should-fix").

## Resources

- `scripts/pr_digest.py` — unified diff parser and signal scanner: `pr_digest.py DIFF [--json] [--out REPORT]`; exit 0 with a report, 2 for unreadable input or non-diff text.
- `scripts/test_pr_digest.py` — 17 unit tests (parser, example diff, each signal rule, flags, CLI).
- `assets/example.diff` — a realistic 5-file diff with 2 high, 4 medium and 1 low signal for practice and for the worked example.
- `references/review-format.md` — finding template, severity definitions, the review checklist, signal-to-check table and a worked review of `assets/example.diff`.
