# QwenPaw Skills

A collection of self-contained Agent Skills for QwenPaw / Qoder and other agents that load the Agent Skills format (`SKILL.md` with YAML frontmatter plus optional `scripts/`, `references/` and `assets/`). Every skill is in English, every script uses only the Python standard library and needs no network access, and each script ships with unit tests and a worked example that can be checked by hand.

## Skills

| Skill | What it does | Script |
| --- | --- | --- |
| [qwenpaw-plugin-scaffold](./qwenpaw-plugin-scaffold/SKILL.md) | Scaffold a working QwenPaw 2.x tool plugin from a short brief: manifest, tool wrapper, stdlib core, tests, zip builder and dist verifier. | `scaffold.py` |
| [parametric-3d-modeling](./parametric-3d-modeling/SKILL.md) | Turn a JSON parameter spec (named parameters, arithmetic expressions, box / cylinder / sphere / cone parts) into an ASCII or binary STL or an OBJ mesh; change one parameter with `--set` and regenerate. | `params2mesh.py` |
| [paper-figures](./paper-figures/SKILL.md) | Generate editable SVG figures for papers from a JSON spec: bar, grouped bar, line, scatter and flow diagrams, with colour-blind-safe palette and consistent typography. | `make_figure.py` |
| [frontend-refinement](./frontend-refinement/SKILL.md) | Audit a single HTML page for generic copy, weak semantics, missing accessible names, layout and interaction risks, then guide a tailored redesign against the intended audience. | `audit_page.py` |
| [pr-review](./pr-review/SKILL.md) | Summarize a unified diff for pull-request review: per-file stats, risky additions (hardcoded secrets, command execution, unsafe deserialization, SQL/HTML sinks, broad exception handlers, skipped tests) and test-coverage notes, as a triage aid to verify in context. | `pr_digest.py` |
| [financial-statement-analysis](./financial-statement-analysis/SKILL.md) | Analyze reported revenue, net profit and operating cash flow across periods: growth, margins, cash conversion, accrual ratio, working-capital days, and follow-up questions, keeping disclosed facts apart from derived signals. | `fsa.py` |
| [assignment-grading](./assignment-grading/SKILL.md) | Turn rubric-based per-question scores into per-student reports, per-question statistics, common difficulties and a list of answers that need the teacher's review. | `gradebook.py` |
| [urban-spatial-analysis](./urban-spatial-analysis/SKILL.md) | Measure public facility coverage and access gaps from latitude/longitude points: nearest-facility distances, coverage shares at thresholds, underserved areas, a ranked shortlist of candidate sites, plus a report, an SVG map and GeoJSON. | `site_coverage.py` |
| [scientific-problem-solving](./scientific-problem-solving/SKILL.md) | Keep a scientific investigation honest: sub-questions, hypotheses with predictions and falsification conditions, weighted evidence, status mismatch warnings, plan revisions, uncertainties and a readiness check. | `evidence_log.py` |

## Use

1. Copy a skill folder into your agent's skills directory (for example `~/.qoder-cn/skills/<skill-name>/`), or unpack the skill's zip there.
2. Ask for the task in plain words; the `description` in `SKILL.md` tells the agent when the skill applies.
3. Each `SKILL.md` lists the exact commands. For example:

```bash
python scripts/evidence_log.py assets/example-investigation.json --out report.md
python scripts/site_coverage.py --facilities assets/example-facilities.csv --demand assets/example-demand.csv --candidates assets/example-candidates.csv --out reports/
python scripts/gradebook.py assets/example-rubric.json assets/example-scores.csv --out reports/
```

Scripts print `error: ...` and exit with code 2 on invalid input, and `--json` gives the same result in machine-readable form.

## Tests

Run from inside a skill folder, with Python 3.10 or newer:

```bash
cd assignment-grading
python -m unittest scripts.test_gradebook -v
```

| Skill | Tests |
| --- | --- |
| parametric-3d-modeling | 18 |
| paper-figures | 21 |
| frontend-refinement | 13 |
| pr-review | 17 |
| financial-statement-analysis | 13 |
| assignment-grading | 14 |
| urban-spatial-analysis | 24 |
| scientific-problem-solving | 15 |

`qwenpaw-plugin-scaffold` is verified by generating a demo plugin and running its generated tests and the official QwenPaw plugin checker.

## License

Apache-2.0. See [LICENSE](./LICENSE).
