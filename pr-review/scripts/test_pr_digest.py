# -*- coding: utf-8 -*-
"""Tests for pr_digest.py. Run: python -m unittest scripts.test_pr_digest -v"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import pr_digest as pd

EXAMPLE = (HERE.parent / "assets" / "example.diff").read_text(encoding="utf-8")


def one_file_diff(path: str, added_lines: list[str], removed_lines: list[str] | None = None) -> str:
    removed_lines = removed_lines or []
    context = " context"
    body = [context]
    body += ["-" + line for line in removed_lines]
    body += ["+" + line for line in added_lines]
    body.append(context)
    old_count = 2 + len(removed_lines)
    new_count = 2 + len(added_lines)
    return (
        f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
        f"@@ -1,{old_count} +1,{new_count} @@\n" + "\n".join(body) + "\n"
    )


class ParseTests(unittest.TestCase):
    def test_basic_parse(self):
        diff = (
            "diff --git a/src/a.py b/src/a.py\nindex 1111111..2222222 100644\n--- a/src/a.py\n+++ b/src/a.py\n"
            "@@ -1,3 +1,4 @@\n x = 1\n-y = 2\n+y = 3\n+z = 4\n print(x)\n"
            "diff --git a/docs/new.md b/docs/new.md\nnew file mode 100644\n--- /dev/null\n+++ b/docs/new.md\n"
            "@@ -0,0 +1,2 @@\n+# Title\n+Body\n"
        )
        result = pd.analyze(diff)
        files = result["files"]
        self.assertEqual([f["path"] for f in files], ["src/a.py", "docs/new.md"])
        self.assertEqual((files[0]["status"], files[0]["added"], files[0]["removed"]), ("modified", 2, 1))
        self.assertEqual((files[1]["status"], files[1]["added"], files[1]["removed"]), ("added", 2, 0))
        self.assertEqual(result["summary"]["added"], 4)
        self.assertEqual(result["summary"]["removed"], 1)
        self.assertEqual(result["summary"]["source_files"], 1)
        self.assertEqual(result["notes"][0], "No test files changed alongside 1 non-test code file(s).")
        self.assertTrue(result["notes"][-1].startswith("No risky patterns matched"))

    def test_rename_and_hunk_edge_cases(self):
        diff = (
            "diff --git a/old.sql b/new.sql\nsimilarity index 90%\nrename from old.sql\nrename to new.sql\n"
            "--- a/old.sql\n+++ b/new.sql\n@@ -1,2 +1,2 @@\n--- old comment\n+++ new comment\n SELECT 1;\n"
            "diff --git a/x.txt b/x.txt\n--- a/x.txt\n+++ b/x.txt\n@@ -1,1 +1,1 @@\n-a\n\\ No newline at end of file\n+b\n"
        )
        result = pd.analyze(diff)
        renamed = result["files"][0]
        self.assertEqual((renamed["path"], renamed["status"]), ("new.sql", "renamed"))
        self.assertEqual((renamed["added"], renamed["removed"]), (1, 1))
        parsed = pd.parse_diff(diff)[0]
        self.assertEqual([line["kind"] for line in parsed["lines"]], ["-", "+"])
        self.assertEqual(parsed["lines"][0]["text"], "-- old comment")
        self.assertEqual(parsed["lines"][1]["text"], "++ new comment")
        self.assertEqual((result["files"][1]["added"], result["files"][1]["removed"]), (1, 1))

    def test_empty_or_garbage_diff_raises(self):
        for text in ("", "just some prose\nno diff here\n"):
            with self.assertRaises(pd.DiffError):
                pd.analyze(text)


class ExampleDiffTests(unittest.TestCase):
    def setUp(self):
        self.result = pd.analyze(EXAMPLE)
        self.codes = Counter(item["code"] for item in self.result["signals"])
        self.by_path = {item["path"]: item for item in self.result["files"]}

    def test_summary(self):
        summary = self.result["summary"]
        self.assertEqual((summary["files"], summary["source_files"], summary["test_files"]), (5, 4, 1))
        self.assertEqual((summary["added"], summary["removed"]), (26, 1))
        self.assertEqual(summary["by_severity"], {"high": 2, "medium": 4, "low": 1})
        self.assertEqual(summary["signals"], 7)

    def test_signal_codes_and_lines(self):
        expected = {
            "sec.shell_true": 1, "sec.hardcoded_secret": 1, "sec.sql_concat": 2,
            "err.broad_except": 1, "test.skip_added": 1, "misc.todo_added": 1,
        }
        self.assertEqual(dict(self.codes), expected)
        secret = next(s for s in self.result["signals"] if s["code"] == "sec.hardcoded_secret")
        self.assertEqual((secret["path"], secret["line"], secret["severity"]), ("app/settings.py", 1, "high"))
        shell = next(s for s in self.result["signals"] if s["code"] == "sec.shell_true")
        self.assertEqual((shell["path"], shell["line"]), ("app/runner.py", 5))
        sql_lines = sorted(s["line"] for s in self.result["signals"] if s["code"] == "sec.sql_concat")
        self.assertEqual(sql_lines, [7, 11])

    def test_file_flags(self):
        self.assertEqual(self.by_path["app/settings.py"]["flags"], ["added"])
        self.assertEqual(self.by_path["tests/test_db.py"]["flags"], ["tests"])
        self.assertEqual(self.by_path["requirements.txt"]["flags"], ["deps"])
        self.assertEqual(self.by_path["app/db.py"]["flags"], [])
        self.assertEqual(self.by_path["app/db.py"]["signals"], 2)

    def test_sorted_by_severity(self):
        order = {"high": 0, "medium": 1, "low": 2}
        ranks = [order[item["severity"]] for item in self.result["signals"]]
        self.assertEqual(ranks, sorted(ranks))

    def test_notes(self):
        notes = "\n".join(self.result["notes"])
        self.assertIn("assertions in added/removed lines: +2 -0", notes)
        self.assertIn("deps files: requirements.txt", notes)
        self.assertNotIn("No test files changed", notes)

    def test_markdown_report(self):
        report = pd.format_markdown("example.diff", self.result)
        self.assertTrue(report.startswith("# PR digest: example.diff\n"))
        self.assertIn("signals: 7 (high 2, medium 4, low 1)", report)
        self.assertIn("### High", report)
        self.assertIn("[sec.hardcoded_secret] app/settings.py:1", report)
        self.assertIn("| tests/test_db.py | modified | 7 | 0 | tests | 1 |", report)
        self.assertNotIn("sk-live-9f2a7c41d8e64b10", report)
        self.assertIn('API_KEY = "***"', report)


class SignalRuleTests(unittest.TestCase):
    def codes(self, added: list[str], path: str = "src/app.py") -> list[str]:
        result = pd.analyze(one_file_diff(path, added))
        return [item["code"] for item in result["signals"]]

    def test_sql_parameterized_is_clean(self):
        self.assertEqual(self.codes(['cursor.execute("SELECT * FROM users WHERE id = ?", (uid,))']), [])
        self.assertEqual(self.codes(['cursor.execute("SELECT * FROM users WHERE id = %s", [uid])']), [])
        self.assertIn("sec.sql_concat", self.codes(['cursor.execute(f"SELECT * FROM users WHERE id = {uid}")']))
        self.assertIn("sec.sql_concat", self.codes(['q = "DELETE FROM users WHERE id = {}".format(uid)']))
        self.assertIn("sec.sql_concat", self.codes(['q = "INSERT INTO users (name) VALUES (%s)" % name']))
        self.assertIn("sec.sql_concat", self.codes(['q = "UPDATE users SET name = \'" + name + "\'"']))

    def test_secret_placeholders_are_skipped(self):
        self.assertEqual(self.codes(['api_key = "your-api-key-here"']), [])
        self.assertEqual(self.codes(['password = "changeme"']), [])
        self.assertEqual(self.codes(['token = "EXAMPLE_TOKEN_VALUE"']), [])
        self.assertIn("sec.hardcoded_secret", self.codes(['token = "ghp_abcdef1234567890"']))
        self.assertIn("sec.hardcoded_secret", self.codes(['key = "AKIAIOSFODNN7EXAMPLE"']))
        self.assertIn("sec.hardcoded_secret", self.codes(['client_secret: str = "s3cr3t-value-99"']))

    def test_high_value_signals(self):
        for line, code in [
            ("result = eval(user_input)", "sec.dynamic_exec"),
            ("data = pickle.loads(payload)", "sec.unsafe_deserialize"),
            ("cfg = yaml.load(text)", "sec.unsafe_deserialize"),
            ("requests.get(url, verify=False)", "sec.tls_verify_off"),
            ("os.system('ls ' + name)", "sec.shell_true"),
        ]:
            self.assertIn(code, self.codes([line]), line)
        self.assertEqual(self.codes(["cfg = yaml.load(text, Loader=yaml.SafeLoader)"]), [])
        self.assertEqual(self.codes(["cfg = yaml.safe_load(text)"]), [])

    def test_medium_and_low_signals(self):
        self.assertIn("sec.html_sink", self.codes(["el.innerHTML = userInput;"]))
        self.assertIn("sec.weak_hash", self.codes(["h = hashlib.md5(pw).hexdigest()"]))
        self.assertIn("err.broad_except", self.codes(["except Exception:"]))
        self.assertIn("err.broad_except", self.codes(["except:"]))
        self.assertIn("err.broad_except", self.codes(["catch () {"]))
        self.assertIn("misc.todo_added", self.codes(["# FIXME handle empty list"]))
        self.assertIn("misc.debug_leftover", self.codes(["print(debug_value)"]))
        self.assertEqual(self.codes(["except ValueError:"]), [])
        self.assertEqual(self.codes(["# a normal comment"]), [])

    def test_skip_only_in_test_files(self):
        self.assertEqual(self.codes(['@pytest.mark.skip(reason="slow")'], path="src/app.py"), [])
        self.assertIn("test.skip_added", self.codes(['@pytest.mark.skip(reason="slow")'], path="tests/test_app.py"))
        self.assertIn("test.skip_added", self.codes(["it.skip('later', () => {})"], path="web/app.test.js"))

    def test_deleted_test_file(self):
        diff = (
            "diff --git a/tests/test_old.py b/tests/test_old.py\ndeleted file mode 100644\n"
            "--- a/tests/test_old.py\n+++ /dev/null\n@@ -1,3 +0,0 @@\n-def test_a():\n-    assert True\n-    assert 1 == 1\n"
        )
        result = pd.analyze(diff)
        self.assertEqual(result["files"][0]["status"], "deleted")
        self.assertEqual(result["files"][0]["flags"], ["deleted", "tests"])
        self.assertEqual(result["summary"]["by_severity"], {"high": 1})
        self.assertEqual(result["signals"][0]["code"], "test.test_file_deleted")
        self.assertTrue(any("Fewer assertions added than removed" in note for note in result["notes"]))
        self.assertEqual(result["summary"]["source_files"], 0)


class FlagTests(unittest.TestCase):
    def test_flags(self):
        cases = {
            "src/app.py": [],
            "tests/conftest.py": ["tests"],
            ".github/workflows/ci.yml": ["ci"],
            "Dockerfile": ["ci"],
            "migrations/0002_add_users.sql": ["migration"],
            "docs/guide.md": ["docs"],
            "config/settings.yaml": ["config"],
            "requirements-dev.txt": ["deps"],
            "pyproject.toml": ["deps"],
        }
        for path, expected in cases.items():
            self.assertEqual(pd.file_flags(path, "modified"), expected, path)
        self.assertEqual(pd.file_flags("src/new.py", "added"), ["added"])


class CliTests(unittest.TestCase):
    def test_cli_markdown_json_and_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="pr-digest-"))
        diff = tmp / "pr.diff"
        diff.write_text(EXAMPLE, encoding="utf-8")

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = pd.main([str(diff)])
        self.assertEqual(code, 0)
        self.assertIn("# PR digest:", buffer.getvalue())

        out = tmp / "digest.json"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = pd.main([str(diff), "--json", "--out", str(out)])
        self.assertEqual(code, 0)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["summary"]["signals"], 7)
        self.assertEqual(len(data["files"]), 5)

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = pd.main([str(tmp / "missing.diff")])
        self.assertEqual(code, 2)

        bad = tmp / "not-a-diff.txt"
        bad.write_text("hello world\n", encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = pd.main([str(bad)])
        self.assertEqual(code, 2)
        self.assertIn("error:", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
