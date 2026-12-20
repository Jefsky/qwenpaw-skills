# -*- coding: utf-8 -*-
"""Tests for audit_page.py. Run: python -m unittest scripts.test_audit_page -v"""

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
import audit_page as ap

GOOD_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="Plan the next book you will read and keep a weekly log.">
  <title>Reading Tracker - plan your next book</title>
</head>
<body>
  <main>
    <h1>Track what you read this week</h1>
    <img src="cover.png" alt="Book cover of the current pick" width="320" height="180">
    <form>
      <label for="email">Email address</label>
      <input id="email" type="email" name="email">
      <button type="submit">Save reading goal</button>
    </form>
    <a href="/books">Browse the catalogue</a>
  </main>
</body>
</html>
"""


def audit(html: str) -> list[dict]:
    return ap.audit_html(html)


def codes(findings: list[dict]) -> set[str]:
    return {item["code"] for item in findings}


def counts(findings: list[dict]) -> Counter:
    return Counter(item["code"] for item in findings)


class CleanPageTests(unittest.TestCase):
    def test_clean_page_has_no_findings(self):
        findings = audit(GOOD_PAGE)
        self.assertEqual(findings, [], json.dumps(findings, indent=1))


class ExamplePageTests(unittest.TestCase):
    def setUp(self):
        html = (HERE.parent / "assets" / "example-before.html").read_text(encoding="utf-8")
        self.findings = audit(html)
        self.codes = codes(self.findings)
        self.counts = counts(self.findings)

    def test_expected_checks_fire(self):
        expected = {
            "doc.lang", "doc.title_length", "doc.viewport", "doc.meta_description",
            "landmark.main_missing", "heading.skip", "img.alt_missing", "img.no_dimensions",
            "link.placeholder_href", "control.name_missing", "input.label_missing",
            "id.duplicate", "script.head_blocking", "style.fixed_width", "style.tiny_font",
            "copy.generic", "copy.placeholder",
        }
        self.assertTrue(expected.issubset(self.codes), sorted(expected - self.codes))
        self.assertEqual(self.counts["link.placeholder_href"], 2)
        self.assertEqual(self.counts["img.alt_missing"], 1)
        self.assertEqual(self.counts["id.duplicate"], 1)
        self.assertEqual(self.counts["input.label_missing"], 1)
        self.assertEqual(self.counts["control.name_missing"], 1)

    def test_findings_sorted_by_severity(self):
        order = {"high": 0, "medium": 1, "low": 2}
        ranks = [order[item["severity"]] for item in self.findings]
        self.assertEqual(ranks, sorted(ranks))
        self.assertTrue(all(item["fix"] for item in self.findings))

    def test_markdown_report(self):
        report = ap.format_markdown("example-before.html", self.findings)
        self.assertIn("# Frontend audit: example-before.html", report)
        self.assertIn("## High", report)
        self.assertIn("[doc.viewport]", report)
        self.assertIn("fix: ", report)


class IndividualCheckTests(unittest.TestCase):
    def wrap(self, body: str, head: str = "", lang: str = "en") -> str:
        return (
            "<!DOCTYPE html><html lang=\"" + lang + "\"><head>"
            "<meta name=\"viewport\" content=\"width=device-width\"><meta name=\"description\" content=\"d\">"
            "<title>A specific page title for testing</title>" + head + "</head><body><main>" + body + "</main></body></html>"
        )

    def test_img_alt_missing(self):
        self.assertIn("img.alt_missing", codes(audit(self.wrap("<img src=\"a.png\" width=\"1\" height=\"1\">"))))
        self.assertNotIn("img.alt_missing", codes(audit(self.wrap("<img src=\"a.png\" alt=\"\" width=\"1\" height=\"1\">"))))
        self.assertNotIn("img.alt_missing", codes(audit(self.wrap("<img src=\"a.png\" alt=\"Chart\" width=\"1\" height=\"1\">"))))

    def test_accessible_names(self):
        clean = audit(self.wrap("<button aria-label=\"Close dialog\"></button><a href=\"/x\"><img src=\"i.png\" alt=\"Home\" width=\"1\" height=\"1\"></a>"))
        self.assertNotIn("control.name_missing", codes(clean))
        findings = audit(self.wrap("<button></button>"))
        self.assertIn("control.name_missing", codes(findings))
        self.assertEqual([f["severity"] for f in findings if f["code"] == "control.name_missing"], ["high"])

    def test_labels(self):
        ok = audit(self.wrap(
            "<label for=\"q\">Search</label><input id=\"q\">"
            "<label>Name <input type=\"text\"></label>"
            "<input aria-label=\"Age\"><input type=\"hidden\" name=\"t\">"
        ))
        self.assertNotIn("input.label_missing", codes(ok))
        bad = audit(self.wrap("<input type=\"email\"><textarea></textarea>"))
        self.assertEqual(counts(bad)["input.label_missing"], 2)

    def test_style_rules(self):
        ok = audit(self.wrap("<div style=\"max-width: 1100px; font-size: 13px\">text</div>"))
        self.assertNotIn("style.fixed_width", codes(ok))
        self.assertNotIn("style.tiny_font", codes(ok))
        bad = audit(self.wrap("<div style=\"width: 720px; font-size: 11px\">text</div>"))
        self.assertIn("style.fixed_width", codes(bad))
        self.assertIn("style.tiny_font", codes(bad))

    def test_script_in_head(self):
        blocking = audit(self.wrap("", head="<script src=\"app.js\"></script>"))
        self.assertIn("script.head_blocking", codes(blocking))
        for safe in ("<script src=\"app.js\" defer></script>", "<script type=\"module\" src=\"app.js\"></script>"):
            self.assertNotIn("script.head_blocking", codes(audit(self.wrap("", head=safe))))
        self.assertNotIn("script.head_blocking", codes(audit(self.wrap("<script src=\"app.js\"></script>"))))

    def test_headings_ids_links(self):
        two_h1 = audit(self.wrap("<h1>A</h1><h1>B</h1>"))
        self.assertIn("heading.h1_count", codes(two_h1))
        skipped = audit(self.wrap("<h1>A</h1><h4>D</h4>"))
        self.assertIn("heading.skip", codes(skipped))
        dup = audit(self.wrap("<div id=\"a\"></div><div id=\"a\"></div>"))
        self.assertIn("id.duplicate", codes(dup))
        blank = audit(self.wrap("<a href=\"#\" aria-label=\"Top\">x</a>"))
        self.assertIn("link.placeholder_href", codes(blank))
        fresh = audit(self.wrap("<a href=\"/x\" target=\"_blank\" rel=\"noopener\">x</a>"))
        self.assertNotIn("a.blank_no_rel", codes(fresh))

    def test_document_basics(self):
        bare = audit("<html><body><h1>Hi</h1></body></html>")
        self.assertTrue({"doc.doctype", "doc.lang", "doc.title_missing", "doc.viewport", "landmark.main_missing"} <= codes(bare))

    def test_generic_copy_phrases(self):
        findings = audit(self.wrap("<p>Lorem ipsum dolor sit amet. Welcome to our website. Click here to learn more. Copyright 20XX.</p>"))
        messages = " ".join(item["message"] for item in findings if item["code"].startswith("copy."))
        for fragment in ("lorem ipsum", "welcome to our website", "click here", "learn more", "20xx"):
            self.assertIn(fragment, messages.lower())


class CliTests(unittest.TestCase):
    def test_cli_markdown_json_and_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="audit-cli-"))
        page = tmp / "page.html"
        page.write_text(GOOD_PAGE, encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = ap.main([str(page)])
        self.assertEqual(code, 0)
        self.assertIn("Findings: 0", buffer.getvalue())

        bad = tmp / "bad.html"
        bad.write_text("<html><body><button></button></body></html>", encoding="utf-8")
        out = tmp / "report.json"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = ap.main([str(bad), "--json", "--out", str(out)])
        self.assertEqual(code, 0)
        data = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(data["count"], len(data["findings"]))
        self.assertIn("control.name_missing", {item["code"] for item in data["findings"]})

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = ap.main([str(tmp / "missing.html")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
