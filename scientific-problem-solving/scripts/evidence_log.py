# -*- coding: utf-8 -*-
"""Keep a scientific investigation honest: sub-questions, hypotheses, evidence,
plan revisions and uncertainties in one JSON ledger. The script validates the
references between entries, weighs evidence for and against each hypothesis,
flags status mismatches and reports what still blocks an answer. Stdlib only.

Usage:
    python scripts/evidence_log.py investigation.json
    python scripts/evidence_log.py investigation.json --out report.md
    python scripts/evidence_log.py investigation.json --json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

STRENGTH_WEIGHTS = {"strong": 3.0, "moderate": 2.0, "weak": 1.0}
STANCE_FACTORS = {"supports": 1.0, "refutes": 1.0, "mixed": 0.5, "neutral": 0.0}
STANCES = ("supports", "refutes", "mixed", "neutral")
STRENGTHS = ("strong", "moderate", "weak")
EVIDENCE_TYPES = ("measurement", "observation", "calculation", "literature", "simulation", "dataset")
SUB_QUESTION_STATUSES = ("open", "answered", "revised", "abandoned")
HYPOTHESIS_STATUSES = ("open", "testing", "supported", "refuted", "inconclusive", "revised", "abandoned")
UNCERTAINTY_KINDS = ("measurement", "model", "sampling", "assumption", "knowledge-gap", "conflict")
IMPACTS = ("high", "medium", "low")
TOP_LEVEL_KEYS = ("question", "context", "sub_questions", "hypotheses", "evidence", "revisions", "uncertainties")
MIN_LEAN_SCORE = 2.0


class DataError(ValueError):
    pass


# ---------------------------------------------------------------------- validation
def _unknown(obj: dict, allowed: tuple[str, ...], where: str) -> None:
    unknown = set(obj) - set(allowed)
    if unknown:
        raise DataError(f"{where} has unknown field(s): " + ", ".join(sorted(unknown)))


def _text(obj: dict, key: str, where: str, required: bool = True, default: str = "") -> str:
    value = obj.get(key, None)
    if value is None:
        if required:
            raise DataError(f"{where} needs a non-empty '{key}'")
        return default
    if not isinstance(value, str):
        raise DataError(f"{where} '{key}' must be a string")
    if required and not value.strip():
        raise DataError(f"{where} needs a non-empty '{key}'")
    return value.strip()


def _choice(obj: dict, key: str, choices: tuple[str, ...], where: str, default: str | None = None) -> str:
    value = obj.get(key, default)
    if value is None:
        raise DataError(f"{where} needs '{key}' (one of: {', '.join(choices)})")
    if value not in choices:
        raise DataError(f"{where} '{key}' is '{value}'; expected one of: {', '.join(choices)}")
    return value


def _list(obj: dict, key: str, where: str, required: bool = False) -> list:
    value = obj.get(key, None)
    if value is None:
        if required:
            raise DataError(f"{where} needs a non-empty '{key}' list")
        return []
    if not isinstance(value, list):
        raise DataError(f"{where} '{key}' must be a list")
    if required and not value:
        raise DataError(f"{where} needs a non-empty '{key}' list")
    return value


def validate_investigation(obj: dict) -> dict:
    if not isinstance(obj, dict):
        raise DataError("investigation must be a JSON object")
    _unknown(obj, TOP_LEVEL_KEYS, "investigation")
    question = _text(obj, "question", "investigation")
    context = _text(obj, "context", "investigation", required=False)

    sub_questions: list[dict] = []
    seen: set[str] = set()
    for index, raw in enumerate(_list(obj, "sub_questions", "investigation", required=True)):
        where = f"sub_questions[{index}]"
        if not isinstance(raw, dict):
            raise DataError(f"{where} must be an object")
        _unknown(raw, ("id", "text", "status"), where)
        sq_id = _text(raw, "id", where)
        if sq_id in seen:
            raise DataError(f"duplicate sub-question id '{sq_id}'")
        seen.add(sq_id)
        sub_questions.append({
            "id": sq_id, "text": _text(raw, "text", where),
            "status": _choice(raw, "status", SUB_QUESTION_STATUSES, where, default="open"),
        })
    sub_ids = {sq["id"] for sq in sub_questions}

    hypotheses: list[dict] = []
    seen = set()
    for index, raw in enumerate(_list(obj, "hypotheses", "investigation", required=True)):
        where = f"hypotheses[{index}]"
        if not isinstance(raw, dict):
            raise DataError(f"{where} must be an object")
        _unknown(raw, ("id", "statement", "prediction", "falsified_by", "status"), where)
        h_id = _text(raw, "id", where)
        if h_id in seen:
            raise DataError(f"duplicate hypothesis id '{h_id}'")
        seen.add(h_id)
        hypotheses.append({
            "id": h_id, "statement": _text(raw, "statement", where),
            "prediction": _text(raw, "prediction", where, required=False),
            "falsified_by": _text(raw, "falsified_by", where, required=False),
            "declared_status": _choice(raw, "status", HYPOTHESIS_STATUSES, where, default="testing"),
        })
    hyp_ids = {h["id"] for h in hypotheses}

    evidence: list[dict] = []
    seen = set()
    for index, raw in enumerate(_list(obj, "evidence", "investigation")):
        where = f"evidence[{index}]"
        if not isinstance(raw, dict):
            raise DataError(f"{where} must be an object")
        _unknown(raw, ("id", "sub_question", "target", "stance", "strength", "type",
                       "source", "summary", "value", "date"), where)
        e_id = _text(raw, "id", where)
        if e_id in seen:
            raise DataError(f"duplicate evidence id '{e_id}'")
        seen.add(e_id)
        sq_ref = _text(raw, "sub_question", where)
        if sq_ref not in sub_ids:
            raise DataError(f"{where} ('{e_id}') refers to unknown sub_question '{sq_ref}'")
        target = _text(raw, "target", where)
        if target not in hyp_ids:
            raise DataError(f"{where} ('{e_id}') refers to unknown hypothesis '{target}'")
        item = {
            "id": e_id, "sub_question": sq_ref, "target": target,
            "stance": _choice(raw, "stance", STANCES, where),
            "strength": _choice(raw, "strength", STRENGTHS, where),
            "source": _text(raw, "source", where),
            "summary": _text(raw, "summary", where),
            "type": _text(raw, "type", where, required=False, default="other"),
            "date": _text(raw, "date", where, required=False),
        }
        if item["type"] != "other" and item["type"] not in EVIDENCE_TYPES:
            raise DataError(f"{where} 'type' is '{item['type']}'; expected one of: {', '.join(EVIDENCE_TYPES)}")
        value = raw.get("value", None)
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                raise DataError(f"{where} 'value' must be a string or a number")
            item["value"] = value.strip() if isinstance(value, str) else value
        evidence.append(item)
    evidence_ids = {e["id"] for e in evidence}

    revisions: list[dict] = []
    seen = set()
    for index, raw in enumerate(_list(obj, "revisions", "investigation")):
        where = f"revisions[{index}]"
        if not isinstance(raw, dict):
            raise DataError(f"{where} must be an object")
        _unknown(raw, ("id", "trigger", "change", "reason"), where)
        r_id = _text(raw, "id", where)
        if r_id in seen:
            raise DataError(f"duplicate revision id '{r_id}'")
        seen.add(r_id)
        trigger = _text(raw, "trigger", where)
        if trigger != "initial" and trigger not in evidence_ids:
            raise DataError(f"{where} ('{r_id}') trigger '{trigger}' is not an evidence id or 'initial'")
        revisions.append({"id": r_id, "trigger": trigger, "change": _text(raw, "change", where),
                          "reason": _text(raw, "reason", where, required=False)})

    uncertainties: list[dict] = []
    seen = set()
    for index, raw in enumerate(_list(obj, "uncertainties", "investigation")):
        where = f"uncertainties[{index}]"
        if not isinstance(raw, dict):
            raise DataError(f"{where} must be an object")
        _unknown(raw, ("id", "text", "kind", "impact", "how_to_reduce"), where)
        u_id = _text(raw, "id", where)
        if u_id in seen:
            raise DataError(f"duplicate uncertainty id '{u_id}'")
        seen.add(u_id)
        uncertainties.append({
            "id": u_id, "text": _text(raw, "text", where),
            "kind": _choice(raw, "kind", UNCERTAINTY_KINDS, where),
            "impact": _choice(raw, "impact", IMPACTS, where),
            "how_to_reduce": _text(raw, "how_to_reduce", where, required=False),
        })

    return {
        "question": question, "context": context,
        "sub_questions": sub_questions, "hypotheses": hypotheses, "evidence": evidence,
        "revisions": revisions, "uncertainties": uncertainties,
    }


# ---------------------------------------------------------------------- evaluation
def _read_evidence(support: float, refute: float, informative: int) -> str:
    if informative == 0:
        return "untested"
    if support < MIN_LEAN_SCORE and refute < MIN_LEAN_SCORE:
        return "inconclusive (weak)"
    if support >= MIN_LEAN_SCORE and support >= 2.0 * refute:
        return "leaning supported"
    if refute >= MIN_LEAN_SCORE and refute >= 2.0 * support:
        return "leaning refuted"
    return "inconclusive (conflicting)"


def evaluate(data: dict) -> dict:
    by_target: dict[str, list[dict]] = {h["id"]: [] for h in data["hypotheses"]}
    for item in data["evidence"]:
        by_target[item["target"]].append(item)
    evidence_by_sq = {sq["id"]: 0 for sq in data["sub_questions"]}
    for item in data["evidence"]:
        evidence_by_sq[item["sub_question"]] += 1

    hypotheses = []
    for h in data["hypotheses"]:
        items = by_target[h["id"]]
        support = 0.0
        refute = 0.0
        informative = 0
        for item in items:
            weight = STRENGTH_WEIGHTS[item["strength"]]
            factor = STANCE_FACTORS[item["stance"]]
            if factor > 0:
                informative += 1
            support += weight * factor if item["stance"] in ("supports", "mixed") else 0.0
            refute += weight * factor if item["stance"] in ("refutes", "mixed") else 0.0
        computed = _read_evidence(support, refute, informative)
        declared = h["declared_status"]
        warnings = []
        if declared == "supported" and computed != "leaning supported":
            warnings.append(f"declared supported but the evidence reads {computed}")
        elif declared == "refuted" and computed != "leaning refuted":
            warnings.append(f"declared refuted but the evidence reads {computed}")
        elif declared in ("open", "testing") and computed in ("leaning supported", "leaning refuted"):
            warnings.append(f"evidence reads {computed} but the status is still {declared}")
        hypotheses.append({
            **h,
            "evidence_ids": [item["id"] for item in items],
            "support_score": support,
            "refute_score": refute,
            "computed_read": computed,
            "warnings": warnings,
        })

    sub_questions = [
        {**sq, "evidence_count": evidence_by_sq[sq["id"]]} for sq in data["sub_questions"]
    ]

    blockers = []
    for sq in sub_questions:
        if sq["status"] == "open":
            blockers.append(f"{sq['id']} is still open: {sq['text']}")
    untested = []
    for h in hypotheses:
        if h["computed_read"] == "untested" and h["declared_status"] not in ("abandoned", "revised"):
            untested.append(h["id"])
            blockers.append(f"{h['id']} has no informative evidence yet: {h['statement']}")
    high_uncertainties = [u["id"] for u in data["uncertainties"] if u["impact"] == "high"]
    readiness = {
        "ready": not blockers,
        "blockers": blockers,
        "untested_hypotheses": untested,
        "high_uncertainties": high_uncertainties,
        "answered_sub_questions": sum(1 for sq in sub_questions if sq["status"] in ("answered", "abandoned")),
        "total_sub_questions": len(sub_questions),
        "supported_hypotheses": sum(1 for h in hypotheses if h["computed_read"] == "leaning supported"),
        "total_hypotheses": len(hypotheses),
    }
    return {
        "question": data["question"], "context": data["context"],
        "sub_questions": sub_questions, "hypotheses": hypotheses, "evidence": data["evidence"],
        "revisions": data["revisions"], "uncertainties": data["uncertainties"], "readiness": readiness,
    }


# ---------------------------------------------------------------------- report
def _cell(text: str) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def _score(value: float) -> str:
    return f"{value:g}"


def format_markdown(result: dict) -> str:
    readiness = result["readiness"]
    lines = [f"# Investigation log: {result['question']}", ""]
    if result["context"]:
        lines.append(f"Context: {result['context']}")
        lines.append("")
    lines.append(f"Sub-questions: {len(result['sub_questions'])} "
                 f"({readiness['answered_sub_questions']} answered) | Hypotheses: {len(result['hypotheses'])} | "
                 f"Evidence: {len(result['evidence'])} | Plan revisions: {len(result['revisions'])} | "
                 f"Uncertainties: {len(result['uncertainties'])}")
    lines.append("")

    lines.append("## Sub-questions")
    lines.append("")
    lines.append("| Id | Sub-question | Status | Evidence |")
    lines.append("| --- | --- | --- | --- |")
    for sq in result["sub_questions"]:
        lines.append(f"| {sq['id']} | {_cell(sq['text'])} | {sq['status']} | {sq['evidence_count']} |")
    lines.append("")

    lines.append("## Hypotheses")
    lines.append("")
    lines.append("| Id | Hypothesis | Declared | For | Against | Evidence read |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for h in result["hypotheses"]:
        lines.append(f"| {h['id']} | {_cell(h['statement'])} | {h['declared_status']} | "
                     f"{_score(h['support_score'])} | {_score(h['refute_score'])} | {h['computed_read']} |")
    lines.append("")
    for h in result["hypotheses"]:
        if h["prediction"] or h["falsified_by"]:
            parts = []
            if h["prediction"]:
                parts.append(f"if true: {h['prediction']}")
            if h["falsified_by"]:
                parts.append(f"falsified by: {h['falsified_by']}")
            lines.append(f"- **{h['id']}** " + "; ".join(parts))
    warned = [h for h in result["hypotheses"] if h["warnings"]]
    for h in warned:
        for warning in h["warnings"]:
            lines.append(f"- **{h['id']} warning**: {warning}")
    if not any(h["prediction"] or h["falsified_by"] for h in result["hypotheses"]) and not warned:
        lines.append("- No predictions recorded.")
    lines.append("")
    lines.append("Scores: strong = 3, moderate = 2, weak = 1; mixed counts half for each side; neutral counts 0. "
                 "A hypothesis leans supported or refuted when its score is at least 2 and at least twice the opposing score.")
    lines.append("")

    lines.append("## Evidence")
    lines.append("")
    if result["evidence"]:
        lines.append("| Id | Sub-question | Target | Stance | Strength | Source | Finding |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for e in result["evidence"]:
            finding = e["summary"]
            if "value" in e:
                finding = f"{finding} (value: {e['value']})"
            lines.append(f"| {e['id']} | {e['sub_question']} | {e['target']} | {e['stance']} | {e['strength']} | "
                         f"{_cell(e['source'])} | {_cell(finding)} |")
    else:
        lines.append("- No evidence recorded yet.")
    lines.append("")

    lines.append("## Revisions to the plan")
    lines.append("")
    if result["revisions"]:
        for r in result["revisions"]:
            trigger = "the initial plan" if r["trigger"] == "initial" else r["trigger"]
            reason = f" Reason: {r['reason']}" if r["reason"] else ""
            lines.append(f"- **{r['id']}** (trigger: {trigger}): {r['change']}{reason}")
    else:
        lines.append("- No revisions recorded yet.")
    lines.append("")

    lines.append("## Uncertainties")
    lines.append("")
    if result["uncertainties"]:
        lines.append("| Id | Uncertainty | Kind | Impact | How to reduce |")
        lines.append("| --- | --- | --- | --- | --- |")
        for u in result["uncertainties"]:
            lines.append(f"| {u['id']} | {_cell(u['text'])} | {u['kind']} | {u['impact']} | "
                         f"{_cell(u['how_to_reduce']) or '-'} |")
    else:
        lines.append("- No uncertainties recorded. An investigation with none listed has usually not looked for them.")
    lines.append("")

    lines.append("## Readiness")
    lines.append("")
    lines.append(f"- Sub-questions answered: {readiness['answered_sub_questions']} of {readiness['total_sub_questions']}")
    lines.append(f"- Hypotheses leaning supported: {readiness['supported_hypotheses']} of {readiness['total_hypotheses']}")
    untested_text = ", ".join(readiness["untested_hypotheses"]) if readiness["untested_hypotheses"] else "none"
    lines.append(f"- Untested hypotheses: {untested_text}")
    high_text = ", ".join(readiness["high_uncertainties"]) if readiness["high_uncertainties"] else "none"
    lines.append(f"- High-impact uncertainties: {high_text}")
    if readiness["ready"]:
        lines.append("- Status: ready to answer. State every high-impact uncertainty next to the answer.")
    else:
        lines.append("- Status: not ready to answer. Remaining gaps:")
        for blocker in readiness["blockers"]:
            lines.append(f"  - {blocker}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate an investigation ledger and report evidence, reads and readiness.")
    parser.add_argument("investigation", help="Path to the investigation JSON")
    parser.add_argument("--json", action="store_true", help="Print the result as JSON instead of Markdown")
    parser.add_argument("--out", help="Also write the report to this file")
    args = parser.parse_args(argv)
    try:
        obj = json.loads(Path(args.investigation).read_text(encoding="utf-8"))
        result = evaluate(validate_investigation(obj))
    except OSError as exc:
        print(f"error: cannot read {args.investigation}: {exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: {args.investigation} is not valid JSON: {exc}")
        return 2
    except DataError as exc:
        print(f"error: {exc}")
        return 2
    if args.json:
        report = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    else:
        report = format_markdown(result)
    if args.out:
        try:
            out_path = Path(args.out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(report, encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write {args.out}: {exc}")
            return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
