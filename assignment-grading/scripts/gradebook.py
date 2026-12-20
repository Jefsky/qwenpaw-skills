# -*- coding: utf-8 -*-
"""Turn rubric-based scores into per-student reports, per-question statistics, common
difficulties and a list of answers that need the teacher's review. Stdlib only.

Usage:
    python scripts/gradebook.py rubric.json scores.csv
    python scripts/gradebook.py rubric.json scores.csv --out reports/
    python scripts/gradebook.py rubric.json scores.csv --json

The script does not grade answers: it takes the per-question scores and deduction
reasons recorded against the rubric and checks them for consistency and patterns.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

HARD_THRESHOLD = 0.60
EASY_THRESHOLD = 0.80
DIFFICULTY_REPORT_PCT = 70.0
UNEXPECTED_ZERO_MEAN = 0.80
UNEXPECTED_FULL_MEAN = 0.40
DISCRIMINATION_FRACTION = 0.27
SD_GROUP_MIN_STUDENTS = 4
EPSILON = 1e-9

REQUIRED_COLUMNS = ("student_id", "student_name", "question_id", "score", "comment")
OPTIONAL_COLUMNS = ("flags",)


class DataError(ValueError):
    pass


# ---------------------------------------------------------------------- rubric
def validate_rubric(obj: dict) -> dict:
    if not isinstance(obj, dict):
        raise DataError("rubric must be a JSON object")
    unknown = set(obj) - {"title", "subject", "pass_percent", "questions"}
    if unknown:
        raise DataError("unknown rubric field(s): " + ", ".join(sorted(unknown)))
    title = obj.get("title")
    if not isinstance(title, str) or not title.strip():
        raise DataError("rubric 'title' must be a non-empty string")
    pass_percent = obj.get("pass_percent", 60)
    if isinstance(pass_percent, bool) or not isinstance(pass_percent, (int, float)) or not (0 <= pass_percent <= 100):
        raise DataError("'pass_percent' must be a number between 0 and 100")
    raw_questions = obj.get("questions")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise DataError("rubric 'questions' must be a non-empty list")
    questions = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_questions):
        where = f"questions[{index}]"
        if not isinstance(raw, dict):
            raise DataError(f"{where} must be an object")
        unknown = set(raw) - {"id", "title", "points", "criteria"}
        if unknown:
            raise DataError(f"{where} has unknown field(s): " + ", ".join(sorted(unknown)))
        qid = raw.get("id")
        if not isinstance(qid, str) or not qid.strip():
            raise DataError(f"{where}.id must be a non-empty string")
        qid = qid.strip()
        if qid in seen:
            raise DataError(f"duplicate question id '{qid}'")
        seen.add(qid)
        qtitle = raw.get("title")
        if not isinstance(qtitle, str) or not qtitle.strip():
            raise DataError(f"{where} ('{qid}') needs a non-empty 'title'")
        points = raw.get("points")
        if isinstance(points, bool) or not isinstance(points, (int, float)) or points <= 0:
            raise DataError(f"{where} ('{qid}') 'points' must be a number greater than zero")
        criteria = []
        raw_criteria = raw.get("criteria", [])
        if not isinstance(raw_criteria, list):
            raise DataError(f"{where} ('{qid}') 'criteria' must be a list")
        criterion_ids: set[str] = set()
        for c_index, criterion in enumerate(raw_criteria):
            c_where = f"{where}.criteria[{c_index}]"
            if not isinstance(criterion, dict):
                raise DataError(f"{c_where} must be an object")
            c_unknown = set(criterion) - {"id", "description", "points"}
            if c_unknown:
                raise DataError(f"{c_where} has unknown field(s): " + ", ".join(sorted(c_unknown)))
            cid = criterion.get("id")
            desc = criterion.get("description")
            c_points = criterion.get("points")
            if not isinstance(cid, str) or not cid.strip():
                raise DataError(f"{c_where}.id must be a non-empty string")
            if cid in criterion_ids:
                raise DataError(f"{where} ('{qid}') has duplicate criterion id '{cid}'")
            criterion_ids.add(cid)
            if not isinstance(desc, str) or not desc.strip():
                raise DataError(f"{c_where} needs a non-empty 'description'")
            if isinstance(c_points, bool) or not isinstance(c_points, (int, float)) or c_points <= 0:
                raise DataError(f"{c_where} 'points' must be a number greater than zero")
            criteria.append({"id": cid.strip(), "description": desc.strip(), "points": float(c_points)})
        if criteria:
            criteria_total = sum(item["points"] for item in criteria)
            if abs(criteria_total - float(points)) > 1e-6:
                raise DataError(
                    f"question '{qid}': criteria points sum to {criteria_total:g} but the question is worth {float(points):g}"
                )
        questions.append({"id": qid, "title": qtitle.strip(), "points": float(points), "criteria": criteria})
    subject = obj.get("subject")
    return {
        "title": title.strip(),
        "subject": subject.strip() if isinstance(subject, str) and subject.strip() else "",
        "pass_percent": float(pass_percent),
        "questions": questions,
    }


# ---------------------------------------------------------------------- scores
def parse_scores_csv(text: str) -> list[dict]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if reader.fieldnames is None:
        raise DataError("scores file is empty")
    headers = [(name or "").strip() for name in reader.fieldnames]
    missing = [name for name in REQUIRED_COLUMNS if name not in headers]
    if missing:
        raise DataError("scores CSV is missing column(s): " + ", ".join(missing))
    unknown = [name for name in headers if name not in REQUIRED_COLUMNS + OPTIONAL_COLUMNS]
    if unknown:
        raise DataError("scores CSV has unknown column(s): " + ", ".join(unknown))
    rows: list[dict] = []
    for line_no, raw in enumerate(reader, start=2):
        extra = raw.pop(None, None)
        if extra:
            raise DataError(f"row {line_no}: has more values than the header columns")
        record = {(key or "").strip(): (value or "").strip() for key, value in raw.items() if key is not None}
        if not any(record.values()):
            continue
        student_id = record.get("student_id", "")
        student_name = record.get("student_name", "")
        question_id = record.get("question_id", "")
        if not student_id:
            raise DataError(f"row {line_no}: 'student_id' is empty")
        if not student_name:
            raise DataError(f"row {line_no}: 'student_name' is empty")
        if not question_id:
            raise DataError(f"row {line_no}: 'question_id' is empty")
        try:
            score = float(record.get("score", ""))
        except ValueError:
            raise DataError(f"row {line_no}: score '{record.get('score', '')}' is not a number") from None
        if math.isnan(score) or math.isinf(score):
            raise DataError(f"row {line_no}: score must be a finite number")
        flags = [token.strip() for token in re.split(r"[;,]", record.get("flags", "")) if token.strip()]
        rows.append({
            "row": line_no, "student_id": student_id, "student_name": student_name, "question_id": question_id,
            "score": score, "comment": record.get("comment", ""), "flags": flags,
        })
    if not rows:
        raise DataError("scores file has no data rows")
    return rows


# ---------------------------------------------------------------------- evaluation
def _normalize_comment(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip()).lower().rstrip(".")


def _fmt_points(value: float) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _difficulty(mean_pct: float) -> str:
    if mean_pct >= EASY_THRESHOLD * 100:
        return "Easy"
    if mean_pct >= HARD_THRESHOLD * 100:
        return "Moderate"
    return "Hard"


def evaluate(rubric: dict, rows: list[dict]) -> dict:
    questions = rubric["questions"]
    q_index = {q["id"]: i for i, q in enumerate(questions)}
    q_map = {q["id"]: q for q in questions}
    total_points = sum(q["points"] for q in questions)

    students: dict[str, dict] = {}
    seen_cells: dict[tuple[str, str], int] = {}
    for row in rows:
        qid = row["question_id"]
        if qid not in q_map:
            raise DataError(f"row {row['row']}: unknown question_id '{qid}' (rubric has: {', '.join(q_index)})")
        cell = (row["student_id"], qid)
        if cell in seen_cells:
            raise DataError(f"row {row['row']}: duplicate score for student '{row['student_id']}' on '{qid}' (first at row {seen_cells[cell]})")
        seen_cells[cell] = row["row"]
        max_points = q_map[qid]["points"]
        if row["score"] < -EPSILON or row["score"] > max_points + EPSILON:
            raise DataError(f"row {row['row']}: score {_fmt_points(row['score'])} is outside 0..{_fmt_points(max_points)} for '{qid}'")
        student = students.setdefault(row["student_id"], {
            "id": row["student_id"], "name": row["student_name"],
            "scores": {}, "comments": {}, "flags": {}, "missing": [],
        })
        if student["name"] != row["student_name"]:
            raise DataError(f"row {row['row']}: student '{row['student_id']}' is named both '{student['name']}' and '{row['student_name']}'")
        student["scores"][qid] = float(row["score"])
        student["comments"][qid] = row["comment"]
        student["flags"][qid] = row["flags"]

    ordered_students = sorted(students.values(), key=lambda s: s["id"])
    for student in ordered_students:
        for q in questions:
            if q["id"] not in student["scores"]:
                student["missing"].append(q["id"])
                student["scores"][q["id"]] = 0.0
                student["comments"][q["id"]] = ""
                student["flags"][q["id"]] = []
        student["total"] = sum(student["scores"][q["id"]] for q in questions)
        student["percent"] = student["total"] / total_points * 100.0
        student["passed"] = student["percent"] >= rubric["pass_percent"] - 1e-9

    n = len(ordered_students)
    stats: dict[str, dict] = {}
    for q in questions:
        qid, points = q["id"], q["points"]
        values = [s["scores"][qid] for s in ordered_students]
        mean = sum(values) / n
        variance = sum((v - mean) ** 2 for v in values) / n
        stats[qid] = {
            "count": n, "mean": mean, "mean_pct": mean / points * 100.0,
            "p_value": mean / points,
            "full_marks": sum(1 for v in values if abs(v - points) <= EPSILON),
            "zeros": sum(1 for v in values if abs(v) <= EPSILON),
            "stddev": math.sqrt(variance),
            "discrimination": None,
            "difficulty": _difficulty(mean / points * 100.0),
        }

    if n >= SD_GROUP_MIN_STUDENTS:
        k = max(1, math.ceil(DISCRIMINATION_FRACTION * n))
        ranked = sorted(ordered_students, key=lambda s: (-s["total"], s["id"]))
        upper, lower = ranked[:k], ranked[-k:]
        for q in questions:
            qid, points = q["id"], q["points"]
            p_upper = sum(s["scores"][qid] for s in upper) / (k * points)
            p_lower = sum(s["scores"][qid] for s in lower) / (k * points)
            stats[qid]["discrimination"] = p_upper - p_lower

    # ---- answers flagged for teacher review
    review_items: list[dict] = []

    def flag(student: dict, qid: str, code: str, message: str) -> None:
        review_items.append({
            "student_id": student["id"], "student_name": student["name"], "question_id": qid,
            "code": code, "message": message,
        })

    for student in ordered_students:
        for q in questions:
            qid, points = q["id"], q["points"]
            score = student["scores"][qid]
            comment = student["comments"][qid]
            if qid in student["missing"]:
                flag(student, qid, "missing_answer", f"no entry recorded for {qid}; counted as 0")
                continue
            for token in student["flags"][qid]:
                flag(student, qid, f"flag:{token}", f"grader flag: {token}")
            if score < points - EPSILON and not comment.strip():
                flag(student, qid, "missing_reason", f"score {_fmt_points(score)}/{_fmt_points(points)} has no deduction reason recorded")
            q_stats = stats[qid]
            if abs(score) <= EPSILON and q_stats["mean_pct"] >= UNEXPECTED_ZERO_MEAN * 100:
                flag(student, qid, "unexpected_zero", f"scored 0 on a question the class averaged {q_stats['mean_pct']:.1f}%")
            if abs(score - points) <= EPSILON and q_stats["mean_pct"] <= UNEXPECTED_FULL_MEAN * 100:
                flag(student, qid, "unexpected_full",
                     f"full marks on a question the class averaged {q_stats['mean_pct']:.1f}%; check the working")

    review_items.sort(key=lambda item: (item["student_id"], q_index[item["question_id"]], item["code"]))
    for student in ordered_students:
        student["review_count"] = sum(1 for item in review_items if item["student_id"] == student["id"])

    # ---- common difficulties
    difficulties = []
    for q in questions:
        qid = q["id"]
        q_stats = stats[qid]
        if q_stats["mean_pct"] >= DIFFICULTY_REPORT_PCT:
            continue
        reasons: Counter = Counter()
        for student in ordered_students:
            if qid in student["missing"]:
                continue
            if student["scores"][qid] < q["points"] - EPSILON:
                normalized = _normalize_comment(student["comments"][qid])
                if normalized:
                    reasons[normalized] += 1
        repeated = [{"reason": text, "count": count} for text, count in reasons.most_common(3) if count >= 2]
        difficulties.append({
            "question_id": qid, "title": q["title"], "mean": q_stats["mean"], "points": q["points"],
            "mean_pct": q_stats["mean_pct"], "full_marks": q_stats["full_marks"], "count": n,
            "reasons": repeated,
        })
    difficulties.sort(key=lambda item: item["mean_pct"])

    return {
        "title": rubric["title"], "subject": rubric["subject"], "pass_percent": rubric["pass_percent"],
        "total_points": total_points,
        "questions": [{"id": q["id"], "title": q["title"], "points": q["points"], "stats": stats[q["id"]]} for q in questions],
        "students": ordered_students,
        "common_difficulties": difficulties,
        "review_items": review_items,
    }


# ---------------------------------------------------------------------- formatting
def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", text).replace("|", "\\|").strip()


def format_class_markdown(result: dict) -> str:
    questions = result["questions"]
    students = result["students"]
    n = len(students)
    totals = sorted(s["total"] for s in students)
    mean_total = sum(totals) / n
    median_total = (totals[n // 2] if n % 2 else (totals[n // 2 - 1] + totals[n // 2]) / 2)
    passed = sum(1 for s in students if s["passed"])
    total_points = result["total_points"]

    lines = [f"# Class report: {result['title']}", ""]
    head = [f"Students: {n}", f"Questions: {len(questions)}", f"Total points: {_fmt_points(total_points)}",
            f"Pass mark: {_fmt_points(result['pass_percent'])}%"]
    if result.get("subject"):
        head.insert(0, f"Subject: {result['subject']}")
    lines.append(" | ".join(head))
    lines.append("")

    lines.append("## Class summary")
    lines.append("")
    lines.append(f"- Mean total: {mean_total:.2f} / {_fmt_points(total_points)} ({mean_total / total_points * 100:.1f}%)")
    lines.append(f"- Median total: {_fmt_points(median_total)} / {_fmt_points(total_points)} ({median_total / total_points * 100:.1f}%)")
    lines.append(f"- Range: {_fmt_points(totals[0])} - {_fmt_points(totals[-1])}")
    lines.append(f"- Pass rate: {passed} of {n} students ({passed / n * 100:.1f}%)")
    lines.append("")

    lines.append("## Question analysis")
    lines.append("")
    lines.append("| Question | Title | Max | Mean | Mean % | Full marks | Zero | Discrimination | Difficulty |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for q in questions:
        st = q["stats"]
        disc = "n/a" if st["discrimination"] is None else f"{st['discrimination']:+.2f}"
        lines.append(
            f"| {q['id']} | {_cell(q['title'])} | {_fmt_points(q['points'])} | {st['mean']:.2f} | "
            f"{st['mean_pct']:.1f}% | {st['full_marks']} | {st['zeros']} | {disc} | {st['difficulty']} |"
        )
    lines.append("")
    lines.append("Discrimination = share of marks earned by the top 27% of students minus the bottom 27% (by total); "
                 "above +0.30 is good, near 0 means the question does not separate stronger and weaker students, "
                 "negative means stronger students did worse. Shown only with 4 or more students.")
    lines.append("")

    lines.append(f"## Common difficulties (class mean below {DIFFICULTY_REPORT_PCT:.0f}%)")
    lines.append("")
    if result["common_difficulties"]:
        for item in result["common_difficulties"]:
            lines.append(f"- **{item['question_id']} - {item['title']}**: mean {_fmt_points(item['mean'])} / "
                         f"{_fmt_points(item['points'])} ({item['mean_pct']:.1f}%); {item['full_marks']} of {item['count']} students full marks.")
            for reason in item["reasons"]:
                lines.append(f"  - Repeated deduction reason ({reason['count']} students): \"{reason['reason']}\"")
    else:
        lines.append("- No question fell below the threshold.")
    lines.append("")

    lines.append(f"## Answers flagged for teacher review ({len(result['review_items'])})")
    lines.append("")
    if result["review_items"]:
        for item in result["review_items"]:
            lines.append(f"- **{item['student_id']} {item['student_name']} - {item['question_id']}** (`{item['code']}`): {item['message']}")
    else:
        lines.append("- No answers flagged for teacher review.")
    lines.append("")

    lines.append("## Students")
    lines.append("")
    header = "| Student | " + " | ".join(q["id"] for q in questions) + " | Total | % | Review |"
    divider = "| --- | " + " | ".join("---" for _ in questions) + " | --- | --- | --- |"
    lines.append(header)
    lines.append(divider)
    for student in students:
        cells = [_fmt_points(student["scores"][q["id"]]) for q in questions]
        review = str(student["review_count"]) if student["review_count"] else "-"
        lines.append(f"| {student['id']} {_cell(student['name'])} | " + " | ".join(cells) +
                     f" | {_fmt_points(student['total'])} | {student['percent']:.1f}% | {review} |")
    return "\n".join(lines) + "\n"


def format_student_markdown(result: dict, student: dict) -> str:
    status = "Pass" if student["passed"] else f"Below pass mark ({_fmt_points(result['pass_percent'])}%)"
    lines = [f"# {student['id']} - {student['name']}", ""]
    lines.append(f"**{result['title']}** - Total: {_fmt_points(student['total'])} / {_fmt_points(result['total_points'])} "
                 f"({student['percent']:.1f}%) - {status}")
    lines.append("")
    lines.append("| Question | Score | Comment |")
    lines.append("| --- | --- | --- |")
    for q in result["questions"]:
        qid = q["id"]
        comment = student["comments"][qid]
        if qid in student["missing"]:
            comment = "No entry recorded; counted as 0."
        if not comment and not student["flags"][qid] and student["scores"][qid] >= q["points"] - EPSILON:
            comment = "-"
        if student["flags"][qid]:
            tokens = ", ".join(student["flags"][qid])
            comment = (comment + f" [flag: {tokens}]").strip()
        lines.append(f"| {qid} - {_cell(q['title'])} | {_fmt_points(student['scores'][qid])} / {_fmt_points(q['points'])} | {_cell(comment) or '-'} |")
    lines.append("")
    items = [item for item in result["review_items"] if item["student_id"] == student["id"]]
    if items:
        lines.append("Answers flagged for teacher review:")
        lines.append("")
        for item in items:
            lines.append(f"- {item['question_id']} (`{item['code']}`): {item['message']}")
    else:
        lines.append("No answers flagged for teacher review.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build class and per-student grading reports from a rubric and scores.")
    parser.add_argument("rubric", help="Path to the rubric JSON")
    parser.add_argument("scores", help="Path to the scores CSV (student_id, student_name, question_id, score, comment[, flags])")
    parser.add_argument("--json", action="store_true", help="Print the result as JSON instead of the class report")
    parser.add_argument("--out", help="Directory to write class-report.md and students/<student_id>.md into")
    args = parser.parse_args(argv)
    try:
        rubric = validate_rubric(json.loads(Path(args.rubric).read_text(encoding="utf-8")))
        rows = parse_scores_csv(Path(args.scores).read_text(encoding="utf-8"))
        result = evaluate(rubric, rows)
    except OSError as exc:
        print(f"error: cannot read input: {exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: rubric is not valid JSON: {exc}")
        return 2
    except DataError as exc:
        print(f"error: {exc}")
        return 2

    class_report = format_class_markdown(result)
    if args.out:
        try:
            out_dir = Path(args.out)
            (out_dir / "students").mkdir(parents=True, exist_ok=True)
            (out_dir / "class-report.md").write_text(class_report, encoding="utf-8")
            for student in result["students"]:
                (out_dir / "students" / f"{student['id']}.md").write_text(
                    format_student_markdown(result, student), encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write to {args.out}: {exc}")
            return 2

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if args.json:
        public = dict(result)
        public["students"] = [
            {key: value for key, value in student.items() if key != "flags"}
            for student in result["students"]
        ]
        sys.stdout.write(json.dumps(public, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(class_report)
        if args.out:
            count = len(result["students"])
            sys.stdout.write(f"\nWrote {args.out}/class-report.md and {count} student report(s) under {args.out}/students/.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
