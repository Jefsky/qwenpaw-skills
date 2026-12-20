# -*- coding: utf-8 -*-
"""Tests for gradebook.py. Run: python -m unittest scripts.test_gradebook -v"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import gradebook as gb

ASSETS = HERE.parent / "assets"
RUBRIC_OBJ = json.loads((ASSETS / "example-rubric.json").read_text(encoding="utf-8"))
SCORES_TEXT = (ASSETS / "example-scores.csv").read_text(encoding="utf-8")


def build(rubric_obj: dict | None = None, csv_text: str | None = None) -> dict:
    rubric = gb.validate_rubric(rubric_obj or RUBRIC_OBJ)
    rows = gb.parse_scores_csv(csv_text if csv_text is not None else SCORES_TEXT)
    return gb.evaluate(rubric, rows)


def simple_rubric() -> dict:
    return {"title": "Mini quiz", "pass_percent": 50, "questions": [
        {"id": "A", "title": "First", "points": 4},
        {"id": "B", "title": "Second", "points": 6},
    ]}


class ExampleTests(unittest.TestCase):
    def setUp(self):
        self.result = build()
        self.students = {s["id"]: s for s in self.result["students"]}
        self.stats = {q["id"]: q["stats"] for q in self.result["questions"]}

    def test_totals_and_pass(self):
        self.assertEqual(self.result["total_points"], 20.0)
        totals = {sid: s["total"] for sid, s in self.students.items()}
        self.assertEqual(totals, {"S01": 16.0, "S02": 13.0, "S03": 9.0, "S04": 20.0, "S05": 10.0, "S06": 9.0})
        self.assertAlmostEqual(self.students["S01"]["percent"], 80.0)
        passed = [sid for sid, s in self.students.items() if s["passed"]]
        self.assertEqual(passed, ["S01", "S02", "S04"])
        self.assertEqual(self.students["S06"]["missing"], ["Q4"])
        self.assertEqual(self.students["S06"]["scores"]["Q4"], 0.0)

    def test_question_stats(self):
        q1, q2, q3, q4 = self.stats["Q1"], self.stats["Q2"], self.stats["Q3"], self.stats["Q4"]
        self.assertAlmostEqual(q1["mean"], 20 / 6)
        self.assertAlmostEqual(q1["mean_pct"], 83.333, places=2)
        self.assertEqual((q1["full_marks"], q1["zeros"], q1["difficulty"]), (5, 1, "Easy"))
        self.assertAlmostEqual(q1["discrimination"], 0.5)
        self.assertEqual(q2["difficulty"], "Easy")
        self.assertAlmostEqual(q2["discrimination"], 0.0)
        self.assertEqual((q3["full_marks"], q3["zeros"], q3["difficulty"]), (1, 1, "Hard"))
        self.assertAlmostEqual(q3["mean"], 2.0)
        self.assertAlmostEqual(q3["mean_pct"], 33.333, places=2)
        self.assertAlmostEqual(q3["discrimination"], (6 + 2) / 12 - (2 + 1) / 12)
        self.assertEqual(q4["difficulty"], "Moderate")
        self.assertAlmostEqual(q4["discrimination"], 0.75)

    def test_review_items(self):
        got = [(i["student_id"], i["question_id"], i["code"]) for i in self.result["review_items"]]
        self.assertEqual(got, [
            ("S03", "Q1", "missing_reason"),
            ("S03", "Q1", "unexpected_zero"),
            ("S04", "Q3", "unexpected_full"),
            ("S05", "Q2", "flag:illegible-working"),
            ("S06", "Q4", "missing_answer"),
        ])
        self.assertEqual({sid: s["review_count"] for sid, s in self.students.items()},
                         {"S01": 0, "S02": 0, "S03": 2, "S04": 1, "S05": 1, "S06": 1})

    def test_common_difficulties(self):
        difficulties = self.result["common_difficulties"]
        self.assertEqual([d["question_id"] for d in difficulties], ["Q3", "Q4"])
        self.assertEqual(difficulties[0]["reasons"],
                         [{"reason": "common denominator 6 found, fractions not converted", "count": 2}])
        self.assertEqual(difficulties[1]["reasons"], [])
        self.assertAlmostEqual(difficulties[0]["mean_pct"], 33.333, places=2)

    def test_class_markdown(self):
        report = gb.format_class_markdown(self.result)
        self.assertTrue(report.startswith("# Class report: Grade 6 Fractions Quiz\n"))
        self.assertIn("Subject: Mathematics | Students: 6 | Questions: 4 | Total points: 20 | Pass mark: 60%", report)
        self.assertIn("- Mean total: 12.83 / 20 (64.2%)", report)
        self.assertIn("- Median total: 11.5 / 20 (57.5%)", report)
        self.assertIn("- Pass rate: 3 of 6 students (50.0%)", report)
        self.assertIn("| Q1 | Simplify 6/8 | 4 | 3.33 | 83.3% | 5 | 1 | +0.50 | Easy |", report)
        self.assertIn("| Q3 | Add 1/2 + 1/3 | 6 | 2.00 | 33.3% | 1 | 1 | +0.42 | Hard |", report)
        self.assertIn("## Common difficulties (class mean below 70%)", report)
        self.assertIn('Repeated deduction reason (2 students): "common denominator 6 found, fractions not converted"', report)
        self.assertIn("## Answers flagged for teacher review (5)", report)
        self.assertIn("| S04 Noah Kim | 4 | 4 | 6 | 6 | 20 | 100.0% | 1 |", report)
        self.assertIn("| S01 Ava Patel | 4 | 4 | 2 | 6 | 16 | 80.0% | - |", report)

    def test_student_markdown(self):
        flagged = gb.format_student_markdown(self.result, self.students["S05"])
        self.assertTrue(flagged.startswith("# S05 - Leo Park\n"))
        self.assertIn("Total: 10 / 20 (50.0%) - Below pass mark (60%)", flagged)
        self.assertIn("[flag: illegible-working]", flagged)
        self.assertIn("Answers flagged for teacher review:", flagged)
        clean = gb.format_student_markdown(self.result, self.students["S01"])
        self.assertIn("(80.0%) - Pass", clean)
        self.assertIn("No answers flagged for teacher review.", clean)
        self.assertNotIn("missing_reason", clean)
        missing = gb.format_student_markdown(self.result, self.students["S06"])
        self.assertIn("No entry recorded; counted as 0.", missing)
        self.assertIn("missing_answer", missing)


class ValidationTests(unittest.TestCase):
    def assert_rubric_error(self, obj: dict, fragment: str):
        with self.assertRaises(gb.DataError) as ctx:
            gb.validate_rubric(obj)
        self.assertIn(fragment, str(ctx.exception))

    def assert_scores_error(self, text: str, fragment: str):
        with self.assertRaises(gb.DataError) as ctx:
            gb.parse_scores_csv(text)
        self.assertIn(fragment, str(ctx.exception))

    def test_rubric_errors(self):
        base = {"title": "Quiz", "questions": [{"id": "Q1", "title": "T", "points": 4}]}
        self.assert_rubric_error([], "JSON object")
        self.assert_rubric_error({"title": "Quiz", "questions": []}, "non-empty list")
        self.assert_rubric_error({**base, "extra": 1}, "unknown rubric field")
        self.assert_rubric_error({**base, "title": " "}, "title")
        self.assert_rubric_error({**base, "pass_percent": 120}, "pass_percent")
        self.assert_rubric_error({"title": "Quiz", "questions": [{"id": "Q1", "title": "T", "points": 0}]}, "greater than zero")
        self.assert_rubric_error({"title": "Quiz", "questions": [
            {"id": "Q1", "title": "T", "points": 4}, {"id": "Q1", "title": "U", "points": 2}]}, "duplicate question id")
        self.assert_rubric_error({"title": "Quiz", "questions": [
            {"id": "Q1", "title": "T", "points": 4, "bogus": 1}]}, "unknown field")
        self.assert_rubric_error({"title": "Quiz", "questions": [{"id": "Q1", "title": "T", "points": 4,
            "criteria": [{"id": "c1", "description": "a", "points": 3}]}]}, "criteria points sum to 3")
        self.assert_rubric_error({"title": "Quiz", "questions": [{"id": "Q1", "title": "T", "points": 4,
            "criteria": [{"id": "c1", "description": "a", "points": 2}, {"id": "c1", "description": "b", "points": 2}]}]}, "duplicate criterion")

    def test_scores_csv_errors(self):
        header = "student_id,student_name,question_id,score,comment,flags\n"
        self.assert_scores_error("", "empty")
        self.assert_scores_error("student_id,student_name,score\nS1,A,Q1,4\n", "missing column")
        self.assert_scores_error(header + "S1,A,Q1,4,ok,,extra-col-value\n", "more values than")
        self.assert_scores_error(header, "no data rows")
        self.assert_scores_error(header + ",A,Q1,4,\n", "student_id")
        self.assert_scores_error(header + "S1,,Q1,4,\n", "student_name")
        self.assert_scores_error(header + "S1,A,,4,\n", "question_id")
        self.assert_scores_error(header + "S1,A,Q1,four,\n", "not a number")
        self.assert_scores_error(header + "S1,A,Q1,nan,\n", "finite")

    def test_evaluate_errors(self):
        rubric = gb.validate_rubric(simple_rubric())
        header = "student_id,student_name,question_id,score,comment,flags\n"

        def run(text: str, fragment: str):
            rows = gb.parse_scores_csv(header + text)
            with self.assertRaises(gb.DataError) as ctx:
                gb.evaluate(rubric, rows)
            self.assertIn(fragment, str(ctx.exception))

        run("S1,A,Q1,4,\n", "unknown question_id")
        run("S1,A,A,4,\nS1,A,A,3,\n", "duplicate score")
        run("S1,A,A,5,\n", "outside 0..4")
        run("S1,A,A,-1,\n", "outside 0..4")
        run("S1,A,A,4,\nS1,Alice,B,6,\n", "is named both")


class EdgeTests(unittest.TestCase):
    def test_small_class_has_no_discrimination(self):
        rubric = gb.validate_rubric(simple_rubric())
        text = ("student_id,student_name,question_id,score,comment,flags\n"
                "S1,A,A,4,,\nS1,A,B,6,,\n"
                "S2,B,A,2,partial,\nS2,B,B,3,partial,\n"
                "S3,C,A,1,partial,\nS3,C,B,1,partial,\n")
        result = gb.evaluate(rubric, gb.parse_scores_csv(text))
        self.assertTrue(all(q["stats"]["discrimination"] is None for q in result["questions"]))
        report = gb.format_class_markdown(result)
        self.assertIn("| n/a |", report)
        self.assertEqual(result["review_items"], [])  # small class: no unexpected_zero/full flags
        self.assertNotIn("- Mean total: " + "nan", report)

    def test_decimal_scores_and_review_flags(self):
        rubric = gb.validate_rubric({"title": "Half points", "questions": [{"id": "A", "title": "T", "points": 2.5}]})
        text = ("student_id,student_name,question_id,score,comment,flags\n"
                "S1,A,A,1.5,step missing,\n"
                "S2,B,A,2.5,,\n"
                "S3,C,A,0.5,\"ok | pipe\",illegible; teacher-call\n")
        result = gb.evaluate(rubric, gb.parse_scores_csv(text))
        self.assertAlmostEqual(result["students"][2]["percent"], 20.0)
        codes = [(i["student_id"], i["code"]) for i in result["review_items"]]
        self.assertEqual(codes, [("S3", "flag:illegible"), ("S3", "flag:teacher-call")])
        student_md = gb.format_student_markdown(result, result["students"][2])
        self.assertIn("ok \\| pipe", student_md)
        self.assertIn("0.5 / 2.5", student_md)
        class_md = gb.format_class_markdown(result)
        self.assertTrue(class_md.startswith("# Class report: Half points\n"))
        self.assertIn("Pass rate: 2 of 3 students (66.7%)", class_md)
        self.assertIn("| S3 C | 0.5 | 0.5 | 20.0% | 2 |", class_md)

    def test_optional_flags_column_can_be_omitted(self):
        rubric = gb.validate_rubric(simple_rubric())
        text = ("student_id,student_name,question_id,score,comment\n"
                "S1,A,A,4,ok\nS1,A,B,6,\n")
        rows = gb.parse_scores_csv(text)
        self.assertEqual(rows[0]["flags"], [])
        result = gb.evaluate(rubric, rows)
        self.assertEqual(result["students"][0]["total"], 10.0)
        self.assertEqual(result["review_items"], [])

    def test_comments_normalized_for_repeated_reasons(self):
        rubric = gb.validate_rubric(simple_rubric())
        text = ("student_id,student_name,question_id,score,comment,flags\n"
                "S1,A,B,2,Missing units.,\nS1,A,A,0,,\n"
                "S2,B,B,2,missing   units,\nS2,B,A,0,,\n"
                "S3,C,B,2,Missing units,\nS3,C,A,0,,\n"
                "S4,D,B,1,Other reason.,\nS4,D,A,2,partial,\n")
        result = gb.evaluate(rubric, gb.parse_scores_csv(text))
        difficulties = result["common_difficulties"]
        self.assertEqual([d["question_id"] for d in difficulties], ["A", "B"])
        self.assertEqual(difficulties[0]["reasons"], [])
        self.assertEqual(difficulties[1]["reasons"], [{"reason": "missing units", "count": 3}])


class CliTests(unittest.TestCase):
    def test_cli_reports_json_out_and_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="gradebook-cli-"))
        out_dir = tmp / "reports"

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = gb.main([str(ASSETS / "example-rubric.json"), str(ASSETS / "example-scores.csv"), "--out", str(out_dir)])
        self.assertEqual(code, 0)
        self.assertIn("# Class report: Grade 6 Fractions Quiz", buffer.getvalue())
        self.assertIn("Wrote ", buffer.getvalue())
        self.assertTrue((out_dir / "class-report.md").exists())
        self.assertTrue((out_dir / "students" / "S06.md").exists())
        self.assertEqual(len(list((out_dir / "students").glob("*.md"))), 6)

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = gb.main([str(ASSETS / "example-rubric.json"), str(ASSETS / "example-scores.csv"), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buffer.getvalue())
        self.assertEqual(len(data["students"]), 6)
        self.assertEqual(len(data["review_items"]), 5)
        self.assertNotIn("flags", data["students"][0])

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = gb.main([str(tmp / "missing.json"), str(ASSETS / "example-scores.csv")])
        self.assertEqual(code, 2)

        bad = tmp / "bad.json"
        bad.write_text("{oops", encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = gb.main([str(bad), str(ASSETS / "example-scores.csv")])
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
