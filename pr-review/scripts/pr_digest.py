# -*- coding: utf-8 -*-
"""Summarize a unified diff for pull-request review: per-file stats, risky additions
and test-coverage notes. Stdlib only, no network access.

Usage:
    python scripts/pr_digest.py pr.diff
    python scripts/pr_digest.py pr.diff --json
    python scripts/pr_digest.py pr.diff --out digest.md

The digest is a triage aid: every signal is a candidate to verify by reading the
surrounding code, not a confirmed bug.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(.*)$")

DEPENDENCY_FILES = {
    "package.json", "package-lock.json", "pyproject.toml", "poetry.lock", "pipfile",
    "pipfile.lock", "go.mod", "go.sum", "cargo.toml", "cargo.lock", "pom.xml",
    "build.gradle", "build.gradle.kts", "gemfile", "gemfile.lock", "composer.json",
    "pnpm-lock.yaml", "yarn.lock", "uv.lock",
}
CI_HINTS = (".github/workflows/", ".gitlab-ci.yml", "dockerfile", "jenkinsfile", ".circleci/", "azure-pipelines.yml")
MIGRATION_HINTS = ("migrations/", "alembic/", "db/migrate", "schema.sql")
DOC_SUFFIXES = (".md", ".rst", ".txt", ".adoc")
CONFIG_SUFFIXES = (".yml", ".yaml", ".json", ".toml", ".ini", ".cfg", ".conf")

SECRET_NAME = r"(?:password|passwd|pwd|api[_-]?key|apikey|secret|token|access[_-]?key|auth[_-]?key|client[_-]?secret|private[_-]?key)"
SECRET_RE = re.compile(
    r"""(?i)\b""" + SECRET_NAME + r"""\b\s*(?::\s*[A-Za-z_][\w\[\]., ]*)?\s*=\s*["']([^"']{6,})["']"""
)
AWS_KEY_RE = re.compile(r"\bAKIA[0-9A-Z]{16}\b")
PRIVATE_KEY_RE = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")
PLACEHOLDER_WORDS = ("your", "example", "placeholder", "changeme", "change-me", "dummy", "fake", "sample", "***", "<", "xxx")
SQL_RE = re.compile(r"\b(?:select\s+.+\s+from|insert\s+into|update\s+\w+\s+set|delete\s+from)\b", re.IGNORECASE)
ASSERT_RE = re.compile(r"\bassert\w*\b|\bexpect\s*\(|\.toBe\(|\.toEqual\(|pytest\.raises|assertRaises|assertThat\b")
SKIP_TEST_RE = re.compile(r"@pytest\.mark\.skip|@unittest\.skip|\.skip\s*\(|\bxit\s*\(|\bxdescribe\s*\(|\btest\.skip\s*\(|\bit\.skip\s*\(")
FIXME_RE = re.compile(r"\b(?:TODO|FIXME|HACK|XXX)\b")
DEBUG_RE = re.compile(r"^\s*(?:print\s*\(|console\.log\s*\(|debugger\b|breakpoint\s*\(|pdb\.set_trace\s*\()")
BROAD_EXCEPT_RE = re.compile(r"^\s*except\s*(?:Exception|BaseException)?\s*(?:as\s+\w+\s*)?:") 
BROAD_CATCH_RE = re.compile(r"\bcatch\s*\(\s*\)\s*\{")


class DiffError(ValueError):
    pass


# ---------------------------------------------------------------------- parsing
def _clean_path(raw: str) -> str:
    path = raw.split("\t")[0].strip()
    if path.startswith('"') and path.endswith('"') and len(path) >= 2:
        path = path[1:-1]
    if path != "/dev/null":
        for prefix in ("a/", "b/"):
            if path.startswith(prefix):
                path = path[2:]
                break
    return path.replace("\\", "/")


def _new_file(old_path: str, new_path: str) -> dict:
    if old_path == "/dev/null":
        status, path = "added", new_path
    elif new_path == "/dev/null":
        status, path = "deleted", old_path
    elif old_path != new_path:
        status, path = "renamed", new_path
    else:
        status, path = "modified", new_path
    return {
        "path": path, "old_path": old_path, "new_path": new_path, "status": status,
        "added": 0, "removed": 0, "hunks": 0, "lines": [],
    }


def parse_diff(text: str) -> list[dict]:
    files: list[dict] = []
    current: dict | None = None
    pending_old = "/dev/null"
    old_left = new_left = 0
    old_line = new_line = 0
    for raw in text.splitlines():
        if old_left > 0 or new_left > 0:
            if raw.startswith("\\"):
                continue
            if raw.startswith("+"):
                new_left -= 1
                current["lines"].append({"kind": "+", "text": raw[1:], "old_line": old_line, "new_line": new_line})
                current["added"] += 1
                new_line += 1
                continue
            if raw.startswith("-"):
                old_left -= 1
                current["lines"].append({"kind": "-", "text": raw[1:], "old_line": old_line, "new_line": new_line})
                current["removed"] += 1
                old_line += 1
                continue
            if raw.startswith(" ") or raw == "":
                old_left -= 1
                new_left -= 1
                old_line += 1
                new_line += 1
                continue
            old_left = new_left = 0
        if raw.startswith("diff --git "):
            current = None
        elif raw.startswith("--- "):
            pending_old = _clean_path(raw[4:])
        elif raw.startswith("+++ "):
            current = _new_file(pending_old, _clean_path(raw[4:]))
            files.append(current)
        else:
            match = HUNK_RE.match(raw)
            if match and current is not None:
                old_line = int(match.group(1))
                old_left = int(match.group(2)) if match.group(2) is not None else 1
                new_line = int(match.group(3))
                new_left = int(match.group(4)) if match.group(4) is not None else 1
                current["hunks"] += 1
    return [item for item in files if item["added"] or item["removed"] or item["status"] != "modified"]


# ---------------------------------------------------------------------- classification
def is_test_path(path: str) -> bool:
    lower = path.lower()
    base = lower.rsplit("/", 1)[-1]
    if base.startswith("test_") or "_test." in base or ".test." in base or ".spec." in base or base.endswith("_spec.rb"):
        return True
    return any(marker in "/" + lower for marker in ("/tests/", "/test/", "/__tests__/", "/spec/", "/e2e/"))


def file_flags(path: str, status: str) -> list[str]:
    lower = path.lower()
    base = lower.rsplit("/", 1)[-1]
    flags: list[str] = []
    if status in ("added", "deleted", "renamed"):
        flags.append(status)
    if is_test_path(path):
        flags.append("tests")
    if base in DEPENDENCY_FILES or (base.startswith("requirements") and base.endswith((".txt", ".in"))):
        flags.append("deps")
    if any(hint in lower for hint in CI_HINTS):
        flags.append("ci")
    if any(hint in lower for hint in MIGRATION_HINTS):
        flags.append("migration")
    if base.endswith(DOC_SUFFIXES) and "deps" not in flags:
        flags.append("docs")
    elif base.endswith(CONFIG_SUFFIXES) and not ({"ci", "deps"} & set(flags)):
        flags.append("config")
    return flags


# ---------------------------------------------------------------------- signals
def _sql_is_dynamic(code: str) -> bool:
    if not SQL_RE.search(code):
        return False
    if re.search(r"""\bf["']""", code) or ".format(" in code:
        return True
    if re.search(r"""["']\s*%\s*[\(\[\w]""", code):
        return True
    if re.search(r"""["']\s*\+\s*[A-Za-z_]""", code) or re.search(r"""[A-Za-z_\)\]]\s*\+\s*["']""", code):
        return True
    return False


def line_signals(text: str, is_test: bool) -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []

    def hit(code: str, severity: str, message: str) -> None:
        found.append((code, severity, message))

    if re.search(r"\b(?:eval|exec)\s*\(|new\s+Function\s*\(", text):
        hit("sec.dynamic_exec", "high", "dynamic code execution (eval/exec) can run untrusted input")
    if re.search(r"\bshell\s*=\s*True\b", text) or re.search(r"\bos\.system\s*\(", text):
        hit("sec.shell_true", "high", "command runs through a shell; pass an argument list instead")
    if re.search(r"\bpickle\.loads?\s*\(|\bmarshal\.loads\s*\(|\byaml\.load\s*\(", text) \
            and "SafeLoader" not in text and "safe_load" not in text:
        hit("sec.unsafe_deserialize", "high", "unsafe deserialization (pickle/marshal/yaml.load); use safe_load or JSON")
    if re.search(r"\bverify\s*=\s*False\b", text):
        hit("sec.tls_verify_off", "high", "TLS certificate verification disabled")
    secret_match = SECRET_RE.search(text)
    secret_value = secret_match.group(1).lower() if secret_match else ""
    if (secret_match and not any(word in secret_value for word in PLACEHOLDER_WORDS)) \
            or AWS_KEY_RE.search(text) or PRIVATE_KEY_RE.search(text):
        hit("sec.hardcoded_secret", "high", "hardcoded credential or key; load it from the environment or a secret store")
    if _sql_is_dynamic(text):
        hit("sec.sql_concat", "medium", "SQL built by formatting or concatenation; use parameterized queries")
    if re.search(r"\binnerHTML\s*=|dangerouslySetInnerHTML|document\.write\s*\(", text):
        hit("sec.html_sink", "medium", "raw HTML sink; sanitize untrusted input or use textContent")
    if re.search(r"hashlib\.(?:md5|sha1)\s*\(|createHash\(\s*[\"'](?:md5|sha1)[\"']", text):
        hit("sec.weak_hash", "low", "MD5/SHA1 are unsuitable for passwords or signatures")
    if BROAD_EXCEPT_RE.search(text) or BROAD_CATCH_RE.search(text):
        hit("err.broad_except", "medium", "broad or bare except/catch hides failures; catch the specific error")
    if FIXME_RE.search(text):
        hit("misc.todo_added", "low", "unresolved TODO/FIXME added to the codebase")
    if DEBUG_RE.search(text):
        hit("misc.debug_leftover", "low", "debug output or breakpoint left in the change")
    if is_test and SKIP_TEST_RE.search(text):
        hit("test.skip_added", "medium", "test skipped in this change")
    return found


def _snippet(text: str, secret: bool) -> str:
    snippet = text.strip()
    if secret:
        snippet = SECRET_RE.sub(lambda m: m.group(0).replace(m.group(1), "***"), snippet)
        snippet = AWS_KEY_RE.sub("AKIA***", snippet)
        snippet = PRIVATE_KEY_RE.sub("-----BEGIN PRIVATE KEY-----", snippet)
    if len(snippet) > 110:
        snippet = snippet[:107] + "..."
    return snippet


# ---------------------------------------------------------------------- analysis
def analyze(text: str) -> dict:
    parsed = parse_diff(text)
    if not parsed:
        raise DiffError("no file changes found; pass the output of `git diff` or `gh pr diff`")
    files = []
    signals = []
    for item in parsed:
        is_test = is_test_path(item["path"])
        flags = file_flags(item["path"], item["status"])
        file_signal_count = 0
        for line in item["lines"]:
            if line["kind"] != "+":
                continue
            hits = line_signals(line["text"], is_test)
            for code, severity, message in hits:
                signals.append({
                    "code": code, "severity": severity, "path": item["path"], "line": line["new_line"],
                    "message": message, "snippet": _snippet(line["text"], code == "sec.hardcoded_secret"),
                    "status": item["status"],
                })
                file_signal_count += 1
        if item["status"] == "deleted" and is_test:
            signals.append({
                "code": "test.test_file_deleted", "severity": "high", "path": item["path"], "line": 1,
                "message": "test file removed in this change", "snippet": "", "status": item["status"],
            })
            file_signal_count += 1
        files.append({
            "path": item["path"], "status": item["status"], "added": item["added"], "removed": item["removed"],
            "flags": flags, "signals": file_signal_count,
        })

    signals.sort(key=lambda s: (SEVERITY_ORDER[s["severity"]], s["path"], s["line"], s["code"]))
    by_severity: dict[str, int] = {}
    for signal in signals:
        by_severity[signal["severity"]] = by_severity.get(signal["severity"], 0) + 1

    test_files = [f for f in files if "tests" in f["flags"]]
    source_files = [f for f in files if "tests" not in f["flags"] and "docs" not in f["flags"]]
    added_asserts = removed_asserts = 0
    for item in parsed:
        if not is_test_path(item["path"]):
            continue
        for line in item["lines"]:
            if ASSERT_RE.search(line["text"]):
                if line["kind"] == "+":
                    added_asserts += 1
                else:
                    removed_asserts += 1

    notes: list[str] = []
    if source_files and not test_files:
        notes.append(f"No test files changed alongside {len(source_files)} non-test code file(s).")
    if test_files:
        notes.append(f"Test files changed: {len(test_files)}; assertions in added/removed lines: +{added_asserts} -{removed_asserts}.")
        if removed_asserts > added_asserts:
            notes.append("Fewer assertions added than removed; check that coverage did not shrink.")
    for flag in ("migration", "ci", "deps"):
        named = [f["path"] for f in files if flag in f["flags"]]
        if named:
            notes.append(f"{flag} files: " + ", ".join(named))
    if not signals:
        notes.append("No risky patterns matched; the change still needs a read of the surrounding code.")

    summary = {
        "files": len(files), "added": sum(f["added"] for f in files), "removed": sum(f["removed"] for f in files),
        "source_files": len(source_files), "test_files": len(test_files),
        "by_severity": by_severity, "signals": len(signals),
    }
    return {"files": files, "signals": signals, "notes": notes, "summary": summary}


# ---------------------------------------------------------------------- output
def format_markdown(name: str, result: dict) -> str:
    summary = result["summary"]
    sev = summary["by_severity"]
    lines = [f"# PR digest: {name}", ""]
    lines.append(
        f"Files: {summary['files']} ({summary['source_files']} code, {summary['test_files']} test) | "
        f"lines +{summary['added']} -{summary['removed']} | signals: {summary['signals']} "
        f"(high {sev.get('high', 0)}, medium {sev.get('medium', 0)}, low {sev.get('low', 0)})"
    )
    lines.append("")
    lines.append("## Signals")
    if result["signals"]:
        for severity in ("high", "medium", "low"):
            group = [s for s in result["signals"] if s["severity"] == severity]
            if not group:
                continue
            lines.append("")
            lines.append(f"### {severity.capitalize()}")
            for item in group:
                lines.append(f"- [{item['code']}] {item['path']}:{item['line']} - {item['message']}")
                if item["snippet"]:
                    lines.append("  code: `" + item["snippet"].replace("`", "'") + "`")
    else:
        lines.append("")
        lines.append("No risky patterns matched.")
    lines.append("")
    lines.append("## Files")
    lines.append("")
    lines.append("| File | Status | + | - | Flags | Signals |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for item in result["files"]:
        flags = ", ".join(item["flags"]) or "-"
        lines.append(f"| {item['path']} | {item['status']} | {item['added']} | {item['removed']} | {flags} | {item['signals']} |")
    lines.append("")
    lines.append("## Notes")
    lines.append("")
    for note in result["notes"]:
        lines.append(f"- {note}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Summarize a unified diff for pull-request review.")
    parser.add_argument("diff", help="Path to a unified diff file (output of `git diff` or `gh pr diff`)")
    parser.add_argument("--json", action="store_true", help="Print the digest as JSON instead of Markdown")
    parser.add_argument("--out", help="Also write the report to this file")
    args = parser.parse_args(argv)
    try:
        text = Path(args.diff).read_text(encoding="utf-8", errors="replace")
        result = analyze(text)
    except OSError as exc:
        print(f"error: cannot read {args.diff}: {exc}")
        return 2
    except DiffError as exc:
        print(f"error: {exc}")
        return 2
    if args.json:
        report = json.dumps({"diff": args.diff, **result}, ensure_ascii=False, indent=2) + "\n"
    else:
        report = format_markdown(args.diff, result)
    if args.out:
        try:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(report, encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write {args.out}: {exc}")
            return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
