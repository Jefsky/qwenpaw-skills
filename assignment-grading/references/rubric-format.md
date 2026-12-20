# Rubric format, review rules and statistics

## Rubric JSON

Top-level fields (unknown fields anywhere are rejected so typos surface immediately):

| Field | Required | Meaning |
| --- | --- | --- |
| `title` | yes | Assignment title, shown in reports |
| `questions` | yes | Non-empty list, in the order they appear on the paper |
| `subject` | no | Subject name, shown in the class report header |
| `pass_percent` | no | Pass mark as a percentage of total points, 0-100, default 60 |

Each question:

| Field | Required | Meaning |
| --- | --- | --- |
| `id` | yes | Unique short id (`Q1`, `A`, `Task-2`) |
| `title` | yes | Question text or short label |
| `points` | yes | Maximum points, greater than zero, decimals allowed |
| `criteria` | no | List of `{id, description, points}`; when present their points must sum to the question's `points`; criterion ids are unique within the question |

## Scores CSV

Columns: `student_id`, `student_name`, `question_id`, `score`, `comment` (all required) and `flags` (optional). The header must be present; unknown columns and rows with more values than columns are rejected. Blank lines are skipped.

- `student_id` is the key: one name per id; a row giving the same id a different name is an error.
- One row per student and question. A second row for the same pair is a duplicate error.
- `score` is a finite number from 0 up to the question's `points`.
- `comment` is the deduction reason. Quote it if it contains a comma or quote.
- `flags` holds grader flags separated by `;` (a comma also works, so cells with commas need quotes). Examples: `illegible`, `suspected-copying`, `alternative-method`, `off-rubric-credit`, `transcription-unclear`. The script does not interpret them; each token becomes a `flag:<token>` review item.
- A student or question with no row is kept: the score is counted as 0, the question is listed under `missing`, and `missing_answer` is raised for review. A row with score 0 is different from a missing row, and the report distinguishes them.

## Automatic review items

| Code | Raised when | What the teacher should do |
| --- | --- | --- |
| `missing_answer` | No row for that student and question | Check the submission exists; enter the mark if it was simply not recorded |
| `flag:<token>` | The row's `flags` cell names `<token>` | Look at the answer: illegible working, suspected copying, an alternative method, a mark outside the rubric |
| `missing_reason` | Score below full marks and the comment is blank | Record why the mark was deducted |
| `unexpected_zero` | Score 0 on a question where the class mean is 80% or more | Re-read: easy question, so the zero may be a slip or a non-attempt |
| `unexpected_full` | Full marks on a question where the class mean is 40% or less | Check the working, especially if it matches another script |

`missing_answer` replaces the other automatic checks for that cell: a missing row is not also checked for a missing reason or an unexpected zero. Items are ordered by student, then question order on the paper, then code.

## Statistics

| Figure | Definition |
| --- | --- |
| Total, percent, passed | Sum of scores; percent of total points; `percent >= pass_percent` |
| Class mean, median, range | Over student totals; shown as points and as percent of total points |
| Pass rate | Students at or above the pass mark |
| Question mean, mean % | Average score on the question; as percent of its points |
| p-value | Mean divided by maximum points (same as mean % as a fraction) |
| Full marks, zeros | Counts of students at the maximum and at zero |
| Difficulty | Easy at 80% or above, Moderate at 60% or above, Hard below 60% |
| Discrimination | Share of the question's marks earned by the top 27% of students by total, minus the bottom 27%. Shown as n/a with fewer than 4 students. Above +0.30 is good, near 0 means the question does not separate stronger and weaker students, negative means the stronger students did worse |
| Common difficulties | Questions with class mean below 70%, weakest first. Up to three deduction reasons recorded for 2 or more students (case, spacing and trailing punctuation ignored) |

The 80% / 40% / 70% / 27% / 4-student thresholds are fixed constants at the top of `scripts/gradebook.py`; change them there if a course uses different conventions.

## Re-grade loop

1. Run the script.
2. Read the review list and the student report for every flagged student.
3. Re-check those answers against the rubric; edit `scores.csv` (score, comment or flags).
4. Run the script again. A flag disappears when its cause is fixed, for example a zero re-read as 4, a comment filled in, or a flag removed after a closer look.
5. Repeat until the review list only holds items the teacher must judge personally (a suspected copy, an alternative method worth credit).

## Worked reading of the example

`assets/example-rubric.json` + `assets/example-scores.csv`: 6 students, 4 questions, 20 points, pass mark 60%.

- Totals: S01 16, S02 13, S03 9, S04 20, S05 10, S06 9 (S06 has no Q4 row). Mean 12.83 (64.2%), median 11.5, pass rate 3 of 6.
- Question analysis: Q1 mean 3.33 (83.3%, Easy, discrimination +0.50); Q2 mean 3.50 (87.5%, Easy, +0.00); Q3 mean 2.00 (33.3%, Hard, +0.42); Q4 mean 4.00 (66.7%, Moderate, +0.75).
- Common difficulties: Q3 (33.3%) with the repeated reason "common denominator 6 found, fractions not converted" (S02 and S06); Q4 (66.7%) with no repeated reason.
- Review list (5 items): S03 Q1 `missing_reason` and `unexpected_zero` (zero on a question the class averaged 83.3%, with no comment); S04 Q3 `unexpected_full` (full marks on the hardest question); S05 Q2 `flag:illegible-working`; S06 Q4 `missing_answer`.
- Note that Q2's discrimination of +0.00 is not a fault in the data: five students got at least half marks, so the question says little about who is stronger. Q4's +0.75 mostly reflects S06's missing row.
