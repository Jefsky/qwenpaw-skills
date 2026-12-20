# -*- coding: utf-8 -*-
"""Tests for evidence_log.py. Run: python -m unittest scripts.test_evidence_log -v"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import evidence_log as el

ASSETS = HERE.parent / "assets"
EXAMPLE = json.loads((ASSETS / "example-investigation.json").read_text(encoding="utf-8"))


def run(obj: dict) -> dict:
    return el.evaluate(el.validate_investigation(obj))


def hyp(result: dict, hid: str) -> dict:
    return next(h for h in result["hypotheses"] if h["id"] == hid)


def base_obj() -> dict:
    return {
        "question": "Does X cause Y?",
        "sub_questions": [{"id": "SQ1", "text": "Is X related to Y?", "status": "answered"}],
        "hypotheses": [{"id": "H1", "statement": "X causes Y", "status": "testing"}],
    }


def ev(eid: str, stance: str, strength: str, target: str = "H1", sub: str = "SQ1") -> dict:
    return {"id": eid, "sub_question": sub, "target": target, "stance": stance, "strength": strength,
            "source": "test source", "summary": "test finding"}


class ExampleTests(unittest.TestCase):
    def setUp(self):
        self.result = run(EXAMPLE)

    def test_reads_and_scores(self):
        h1, h2, h3 = hyp(self.result, "H1"), hyp(self.result, "H2"), hyp(self.result, "H3")
        self.assertEqual((h1["computed_read"], h1["support_score"], h1["refute_score"]), ("leaning supported", 3.0, 0.0))
        self.assertEqual((h2["computed_read"], h2["support_score"], h2["refute_score"]), ("leaning supported", 5.0, 0.0))
        self.assertEqual((h3["computed_read"], h3["support_score"], h3["refute_score"]), ("leaning refuted", 0.0, 2.0))
        self.assertEqual(h1["evidence_ids"], ["E1"])
        self.assertEqual(h2["evidence_ids"], ["E2", "E3", "E4"])
        self.assertEqual(h3["evidence_ids"], ["E5"])
        self.assertEqual(h1["warnings"], [])
        self.assertEqual(h2["warnings"], [])
        self.assertEqual(h3["warnings"], ["evidence reads leaning refuted but the status is still testing"])

    def test_sub_questions_and_readiness(self):
        counts = {sq["id"]: sq["evidence_count"] for sq in self.result["sub_questions"]}
        self.assertEqual(counts, {"SQ1": 1, "SQ2": 3, "SQ3": 1})
        readiness = self.result["readiness"]
        self.assertFalse(readiness["ready"])
        self.assertEqual(readiness["blockers"], [
            "SQ3 is still open: Does the same drag correction hold for a much lighter ball, such as a table-tennis ball?"])
        self.assertEqual(readiness["untested_hypotheses"], [])
        self.assertEqual(readiness["high_uncertainties"], [])
        self.assertEqual((readiness["answered_sub_questions"], readiness["total_sub_questions"]), (2, 3))
        self.assertEqual((readiness["supported_hypotheses"], readiness["total_hypotheses"]), (2, 3))

    def test_markdown(self):
        report = el.format_markdown(self.result)
        self.assertTrue(report.startswith(
            "# Investigation log: A tennis ball is dropped from a height of 1.0 m. How fast does it hit the floor, "
            "and does air resistance matter?\n"))
        self.assertIn("Sub-questions: 3 (2 answered) | Hypotheses: 3 | Evidence: 5 | Plan revisions: 2 | Uncertainties: 2", report)
        self.assertIn("| SQ2 | How much does air drag change the impact speed of a tennis ball over 1.0 m? | answered | 3 |", report)
        self.assertIn("| H3 | Air resistance is negligible for any ball dropped from 1.0 m. | testing | 0 | 2 | leaning refuted |", report)
        self.assertIn("- **H3 warning**: evidence reads leaning refuted but the status is still testing", report)
        self.assertIn("- **H1** if true: v = sqrt(2 g h) = 4.43 m/s for g = 9.81 m/s^2 and h = 1.0 m; falsified by:", report)
        self.assertIn("| E2 | SQ2 | H2 | supports | moderate |", report)
        self.assertIn("(value: 4.43 m/s)", report)
        self.assertIn("- **R1** (trigger: the initial plan): Planned to record the drop", report)
        self.assertIn("- **R2** (trigger: E5): Dropped the general claim", report)
        self.assertIn("| U1 | Frame timing of the phone video", report)
        self.assertIn("- Status: not ready to answer. Remaining gaps:", report)
        self.assertIn("  - SQ3 is still open:", report)


class ScoringTests(unittest.TestCase):
    def test_mixed_evidence_and_conflict(self):
        obj = base_obj()
        obj["hypotheses"] = [
            {"id": "H1", "statement": "A", "status": "testing"},
            {"id": "H2", "statement": "B", "status": "supported"},
        ]
        obj["evidence"] = [
            ev("E1", "supports", "moderate", "H1"),
            ev("E2", "mixed", "moderate", "H1"),
            ev("E3", "supports", "strong", "H2"),
            ev("E4", "refutes", "strong", "H2"),
        ]
        result = run(obj)
        h1, h2 = hyp(result, "H1"), hyp(result, "H2")
        self.assertEqual((h1["support_score"], h1["refute_score"], h1["computed_read"]), (3.0, 1.0, "leaning supported"))
        self.assertEqual(h1["warnings"], ["evidence reads leaning supported but the status is still testing"])
        self.assertEqual((h2["support_score"], h2["refute_score"], h2["computed_read"]), (3.0, 3.0, "inconclusive (conflicting)"))
        self.assertEqual(h2["warnings"], ["declared supported but the evidence reads inconclusive (conflicting)"])
        report = el.format_markdown(result)
        self.assertIn("| H2 | B | supported | 3 | 3 | inconclusive (conflicting) |", report)

    def test_declared_refuted_mismatch(self):
        obj = base_obj()
        obj["hypotheses"] = [{"id": "H1", "statement": "A", "status": "refuted"}]
        obj["evidence"] = [ev("E1", "supports", "strong")]
        result = run(obj)
        self.assertEqual(hyp(result, "H1")["computed_read"], "leaning supported")
        self.assertEqual(hyp(result, "H1")["warnings"], ["declared refuted but the evidence reads leaning supported"])

    def test_weak_untested_and_abandoned(self):
        obj = base_obj()
        obj["sub_questions"].append({"id": "SQ2", "text": "second", "status": "open"})
        obj["hypotheses"] = [
            {"id": "H1", "statement": "weak one", "status": "testing"},
            {"id": "H2", "statement": "no evidence", "status": "testing"},
            {"id": "H3", "statement": "dropped idea", "status": "abandoned"},
            {"id": "H4", "statement": "neutral only", "status": "open"},
        ]
        obj["evidence"] = [
            ev("E1", "supports", "weak", "H1"),
            ev("E2", "neutral", "strong", "H4"),
        ]
        result = run(obj)
        self.assertEqual(hyp(result, "H1")["computed_read"], "inconclusive (weak)")
        self.assertEqual(hyp(result, "H1")["warnings"], [])
        self.assertEqual(hyp(result, "H2")["computed_read"], "untested")
        self.assertEqual(hyp(result, "H4")["computed_read"], "untested")
        readiness = result["readiness"]
        self.assertFalse(readiness["ready"])
        self.assertEqual(readiness["untested_hypotheses"], ["H2", "H4"])
        self.assertIn("SQ2 is still open: second", readiness["blockers"])
        self.assertIn("H2 has no informative evidence yet: no evidence", readiness["blockers"])
        self.assertIn("H4 has no informative evidence yet: neutral only", readiness["blockers"])
        self.assertNotIn("H3", " ".join(readiness["blockers"]))
        self.assertEqual(len(readiness["blockers"]), 3)

    def test_ready_with_high_uncertainty(self):
        obj = base_obj()
        obj["hypotheses"][0]["status"] = "supported"
        obj["evidence"] = [ev("E1", "supports", "strong")]
        obj["uncertainties"] = [
            {"id": "U1", "text": "small sample", "kind": "sampling", "impact": "high", "how_to_reduce": "collect more"},
            {"id": "U2", "text": "old instrument", "kind": "measurement", "impact": "low"},
        ]
        result = run(obj)
        readiness = result["readiness"]
        self.assertTrue(readiness["ready"])
        self.assertEqual(readiness["blockers"], [])
        self.assertEqual(readiness["high_uncertainties"], ["U1"])
        report = el.format_markdown(result)
        self.assertIn("- Status: ready to answer. State every high-impact uncertainty next to the answer.", report)
        self.assertIn("- High-impact uncertainties: U1", report)
        self.assertIn("| U2 | old instrument | measurement | low | - |", report)

    def test_weak_opposing_evidence_is_weak_not_conflicting(self):
        obj = base_obj()
        obj["evidence"] = [ev("E1", "supports", "weak"), ev("E2", "refutes", "weak")]
        result = run(obj)
        self.assertEqual(hyp(result, "H1")["computed_read"], "inconclusive (weak)")

    def test_defaults_and_empty_sections(self):
        obj = {"question": "Q?", "sub_questions": [{"id": "SQ1", "text": "S"}], "hypotheses": [{"id": "H1", "statement": "H"}]}
        result = run(obj)
        self.assertEqual(result["context"], "")
        self.assertEqual(result["sub_questions"][0]["status"], "open")
        self.assertEqual(result["hypotheses"][0]["declared_status"], "testing")
        self.assertEqual(result["hypotheses"][0]["prediction"], "")
        self.assertEqual(result["revisions"], [])
        self.assertEqual(result["uncertainties"], [])
        report = el.format_markdown(result)
        self.assertIn("- No evidence recorded yet.", report)
        self.assertIn("- No revisions recorded yet.", report)
        self.assertIn("- No uncertainties recorded.", report)
        self.assertNotIn("Context:", report)

    def test_evidence_defaults_and_value(self):
        obj = base_obj()
        obj["evidence"] = [ev("E1", "supports", "strong") | {"value": 4.5}]
        result = run(obj)
        self.assertEqual(result["evidence"][0]["type"], "other")
        self.assertEqual(result["evidence"][0]["value"], 4.5)
        self.assertIn("(value: 4.5)", el.format_markdown(result))


class ValidationTests(unittest.TestCase):
    def assert_error(self, obj, fragment: str):
        with self.assertRaises(el.DataError) as ctx:
            el.validate_investigation(obj)
        self.assertIn(fragment, str(ctx.exception))

    def test_top_level_errors(self):
        self.assert_error([], "JSON object")
        self.assert_error({**base_obj(), "extra": 1}, "unknown field")
        self.assert_error({k: v for k, v in base_obj().items() if k != "question"}, "'question'")
        self.assert_error({**base_obj(), "question": "  "}, "'question'")
        obj = base_obj()
        obj["sub_questions"] = []
        self.assert_error(obj, "non-empty 'sub_questions' list")
        obj = base_obj()
        obj["hypotheses"] = []
        self.assert_error(obj, "non-empty 'hypotheses' list")

    def test_duplicates_and_choices(self):
        obj = base_obj()
        obj["sub_questions"].append({"id": "SQ1", "text": "dup"})
        self.assert_error(obj, "duplicate sub-question id 'SQ1'")
        obj = base_obj()
        obj["sub_questions"][0]["status"] = "done"
        self.assert_error(obj, "expected one of: open, answered, revised, abandoned")
        obj = base_obj()
        obj["hypotheses"].append({"id": "H1", "statement": "dup"})
        self.assert_error(obj, "duplicate hypothesis id 'H1'")
        obj = base_obj()
        obj["hypotheses"][0]["status"] = "proven"
        self.assert_error(obj, "expected one of: open, testing, supported, refuted, inconclusive, revised, abandoned")

    def test_evidence_errors(self):
        def with_evidence(**overrides):
            obj = base_obj()
            item = ev("E1", "supports", "strong") | overrides
            obj["evidence"] = [item]
            return obj

        self.assert_error(with_evidence(bogus=1), "unknown field")
        self.assert_error(with_evidence(stance="agrees"), "expected one of: supports, refutes, mixed, neutral")
        self.assert_error(with_evidence(strength="very"), "expected one of: strong, moderate, weak")
        self.assert_error(with_evidence(sub_question="SQ9"), "unknown sub_question 'SQ9'")
        self.assert_error(with_evidence(target="H9"), "unknown hypothesis 'H9'")
        self.assert_error(with_evidence(type="rumour"), "expected one of: measurement")
        self.assert_error(with_evidence(value={"a": 1}), "string or a number")
        self.assert_error(with_evidence(value=True), "string or a number")
        self.assert_error(with_evidence(summary=" "), "'summary'")
        obj = base_obj()
        obj["evidence"] = [ev("E1", "supports", "strong"), ev("E1", "refutes", "weak")]
        self.assert_error(obj, "duplicate evidence id 'E1'")

    def test_revision_and_uncertainty_errors(self):
        obj = base_obj()
        obj["revisions"] = [{"id": "R1", "trigger": "E9", "change": "something"}]
        self.assert_error(obj, "trigger 'E9' is not an evidence id or 'initial'")
        obj = base_obj()
        obj["revisions"] = [{"id": "R1", "trigger": "initial", "change": "a"},
                            {"id": "R1", "trigger": "initial", "change": "b"}]
        self.assert_error(obj, "duplicate revision id 'R1'")
        obj = base_obj()
        obj["revisions"] = [{"id": "R1", "trigger": "initial"}]
        self.assert_error(obj, "'change'")
        obj = base_obj()
        obj["uncertainties"] = [{"id": "U1", "text": "t", "kind": "luck", "impact": "high"}]
        self.assert_error(obj, "expected one of: measurement, model, sampling, assumption, knowledge-gap, conflict")
        obj = base_obj()
        obj["uncertainties"] = [{"id": "U1", "text": "t", "kind": "model", "impact": "huge"}]
        self.assert_error(obj, "expected one of: high, medium, low")
        obj = base_obj()
        obj["uncertainties"] = [{"id": "U1", "text": "t", "kind": "model", "impact": "low"},
                                {"id": "U1", "text": "u", "kind": "model", "impact": "low"}]
        self.assert_error(obj, "duplicate uncertainty id 'U1'")


class CliTests(unittest.TestCase):
    def test_cli_markdown_json_out_and_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="evidence-log-cli-"))
        out_file = tmp / "nested" / "report.md"

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = el.main([str(ASSETS / "example-investigation.json"), "--out", str(out_file)])
        self.assertEqual(code, 0)
        self.assertIn("# Investigation log:", buffer.getvalue())
        self.assertEqual(out_file.read_text(encoding="utf-8"), buffer.getvalue())

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = el.main([str(ASSETS / "example-investigation.json"), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buffer.getvalue())
        self.assertEqual(len(data["hypotheses"]), 3)
        self.assertFalse(data["readiness"]["ready"])
        self.assertEqual([h["warnings"] for h in data["hypotheses"] if h["warnings"]], [
            ["evidence reads leaning refuted but the status is still testing"]])

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = el.main([str(tmp / "missing.json")])
        self.assertEqual(code, 2)

        bad = tmp / "bad.json"
        bad.write_text("{oops", encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = el.main([str(bad)])
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", buffer.getvalue())

        broken = copy.deepcopy(EXAMPLE)
        broken["evidence"][0]["target"] = "H9"
        broken_path = tmp / "broken.json"
        broken_path.write_text(json.dumps(broken), encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = el.main([str(broken_path)])
        self.assertEqual(code, 2)
        self.assertIn("unknown hypothesis 'H9'", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
