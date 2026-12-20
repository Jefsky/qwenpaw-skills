---
name: assignment-grading
description: Grade a batch of assignments against a teacher's rubric, record each student's per-question score and reason for deductions, then produce per-student reports, a class summary, common difficulties and a list of answers that need the teacher's review. Use when asked to grade homework, quizzes, worksheets or exams from a rubric, to turn marks into student and class reports, or to analyze which questions a class struggled with and which answers a teacher should double-check.
license: Apache-2.0
---

# Assignment Grading and Class Analysis

Grade every answer against the rubric, keep a reason for every deducted mark, and let a script turn the scored sheet into consistent student reports, class statistics and a review list for the teacher.

## Workflow

1. **Pin down the rubric before grading.** You need one entry per question: `id`, `title`, `points`, optionally `criteria` (parts whose points must add up to the question's points). Ask for the rubric or answer key if the user did not provide one; if you derive it from the assignment, show it and confirm before scoring. `pass_percent` defaults to 60. Write it in the shape of `assets/example-rubric.json` (schema in `references/rubric-format.md`).
2. **Grade each answer against the rubric.** For every student and every question record one row:
   - `student_id`, `student_name`, `question_id`, `score`, `comment`, `flags`.
   - `comment` is the reason for the deduction, tied to the criterion that was not met (name the criterion id when the rubric has them). Full marks need no comment. Every score below full marks needs one; the script flags a missing reason.
   - Write repeated mistakes with the same wording so the class analysis can count them ("Common denominator 6 found, fractions not converted.").
   - `flags` is a `;`-separated list of things a person must look at: `illegible`, `suspected-copying`, `alternative-method`, `off-rubric-credit`, and so on. Flags do not change the score.
   - An answer that is missing or blank: leave the row out. The script counts it as 0 and flags `missing_answer`. Never invent a score for an answer you did not see.
   Save the sheet as CSV (one row per student and question).
3. **Run the script:**
   ```bash
   python scripts/gradebook.py rubric.json scores.csv
   python scripts/gradebook.py rubric.json scores.csv --out reports/
   python scripts/gradebook.py rubric.json scores.csv --json
   ```
   It validates the rubric and sheet, then reports the class summary, per-question statistics, common difficulties, the review list and the score table. `--out DIR` writes `DIR/class-report.md` and `DIR/students/<student_id>.md`. Exit code 2 with `error: ...` means the input is invalid or inconsistent (wrong sum of criteria points, unknown question id, score outside the range, duplicate row, name change for one student id, and so on); fix the data and run again.
4. **Work the review list.** Read every flagged item and re-check that answer: a missing reason needs a comment, a zero on an easy question may be a transcription slip, full marks on a hard question may be copied or generously marked, a grader flag needs the teacher's eye. Correct the CSV (score, comment or flags) and re-run; the report is only as good as the sheet.
5. **Report to the user**, in this order: class summary numbers, common difficulties with the repeated deduction reasons, answers flagged for teacher review with what to check, then the paths to the class report and student reports. Say that scores are your grading against the rubric and that the teacher's review list is the place final judgement happens.

## Rules

- Award marks only against the rubric. If an answer is correct by a method the rubric does not cover, flag it `alternative-method` instead of silently inventing points.
- Every deducted mark carries a reason; every reason references what the rubric asked for, not the student.
- Keep wording stable across students for the same mistake, otherwise repeated reasons are not counted and common difficulties lose their evidence.
- The statistics describe this batch only: a small class (fewer than 4 students) gets no discrimination index, and a low class mean on a topic you already drilled is not proof the topic is hard.
- A clean report from the script means the sheet is consistent, not that the marking is right. Spot-check a few full-mark and zero answers yourself.
- Student names and scores are personal data. Keep the reports local unless the user asks to share them, and do not add names or details the sheet does not contain.

## Input shape

`rubric.json` (criteria are optional; when present their points must sum to the question's points):

```json
{
  "title": "Grade 6 Fractions Quiz",
  "subject": "Mathematics",
  "pass_percent": 60,
  "questions": [
    {"id": "Q1", "title": "Simplify 6/8", "points": 4, "criteria": [
      {"id": "Q1a", "description": "Divides numerator and denominator by the same factor", "points": 2},
      {"id": "Q1b", "description": "States 3/4 in lowest terms", "points": 2}
    ]}
  ]
}
```

`scores.csv` (header required; `flags` is optional; quote any field that contains a comma, quote or pipe):

```csv
student_id,student_name,question_id,score,comment,flags
S01,Ava Patel,Q1,4,,
S05,Leo Park,Q2,2,"Comparison is correct; working is crossed out.",illegible-working
```

## Resources

- `scripts/gradebook.py` — stdlib report builder: `gradebook.py RUBRIC.json SCORES.csv [--json] [--out DIR]`; validates both inputs and exits 2 with a specific message on bad data.
- `scripts/test_gradebook.py` — 14 unit tests (example sheet totals and statistics, review items, formatting, validation, small-class and decimal edge cases, CLI).
- `assets/example-rubric.json`, `assets/example-scores.csv` — six-student fractions quiz with deliberate review cases (a zero without a reason, a surprise full mark, an illegible flag, one missing answer); fictional, safe to use for practice.
- `references/rubric-format.md` — rubric and CSV field reference, automatic review rules, definitions of every statistic, the re-grade loop and a worked reading of the example.
