---
name: scientific-problem-solving
description: Break a scientific or quantitative question into sub-questions and testable hypotheses, weigh the evidence for and against each hypothesis, record plan revisions and uncertainties, and report whether the question can be answered yet. Use when asked to investigate a scientific question, plan an evidence-based inquiry, decide what evidence to gather and how to test it, check whether a conclusion follows from the evidence, or keep an investigation ledger with remaining uncertainties.
license: Apache-2.0
---

# Scientific Problem Solving

Keep an investigation honest from question to answer: split it into sub-questions, state hypotheses that could be wrong, attach evidence with a source and a stance, and let a script flag contradictions before any answer is written.

## Workflow

1. **Restate the question in one sentence.** Fix the quantities, units and conditions it depends on (object, height, medium, precision). If the question hides two questions, split it and say so.
2. **Break it into sub-questions.** Each sub-question must be answerable by a calculation, a measurement, a dataset or a cited source. Give every sub-question an id (`SQ1`, `SQ2`, ...) and a status (`open`, `answered`, `revised`, `abandoned`).
3. **State hypotheses before gathering evidence.** For each hypothesis write: the statement, a `prediction` if it is true, a `falsified_by` condition that would show it is wrong, and a status (`testing` until the evidence decides). A hypothesis without a falsification condition is a belief, not a hypothesis.
4. **Gather evidence and log each item** in `investigation.json` with: `id`, `sub_question`, `target` hypothesis, `stance` (`supports`, `refutes`, `mixed`, `neutral`), `strength` (`strong`, `moderate`, `weak`), `type` (`measurement`, `observation`, `calculation`, `literature`, `simulation`, `dataset`, or `other`), `source`, `summary`, and `value` when there is a number. Compute before asserting: run the formula, check the dataset, cite the source with what it actually says.
5. **Run the ledger after every round:**
   ```bash
   python scripts/evidence_log.py investigation.json
   python scripts/evidence_log.py investigation.json --out report.md
   python scripts/evidence_log.py investigation.json --json
   ```
   Read the warnings: they mean the declared hypothesis status disagrees with the evidence. Fix the evidence, or record why it is still insufficient, or change the status.
6. **Revise the plan when evidence contradicts it.** When an item changes the sub-questions or hypotheses (a general claim is too broad, a measurement is too coarse to decide), add a revision with `trigger` set to the evidence id (or `initial`) and what changed and why. Do not silently overwrite earlier hypotheses; narrow them and keep the trail.
7. **Record uncertainties as you go.** Each entry needs `kind` (`measurement`, `model`, `sampling`, `assumption`, `knowledge-gap`, `conflict`) and `impact` (`high`, `medium`, `low`), plus `how_to_reduce` when one exists.
8. **Answer only when the ledger is ready.** If the report says not ready, either close the remaining gaps or report them as open. Lead the answer with the direct answer, support it with the evidence ids and values, and state every high-impact uncertainty next to the answer. Never present a hypothesis the evidence reads as weak or conflicting as settled.

## Rules

- Evidence is what was measured, observed, computed or published; a hypothesis is what you claim. Never log a hypothesis as `supports` evidence for itself.
- Strength is about how directly and precisely the item bears on the hypothesis, not how impressive it is: `strong` = direct, precise, controlled or exact; `moderate` = sound but approximate, indirect or single-source; `weak` = indicative only (coarse measurement, small sample, rough estimate).
- A calculation counts as evidence only when its inputs and formula are in `source`, so another person can recompute it.
- `neutral` evidence informs the sub-question but not the hypothesis (a fact that neither supports nor refutes); `mixed` evidence counts half for each side.
- Do not change a declared hypothesis status to `supported` or `refuted` unless the computed read agrees; the script warns on every mismatch and that warning must be resolved or explained before the final answer.
- An investigation with no uncertainties listed has usually not looked for them. List at least the uncertainties you actually found, and never invent one to fill the table.
- The scores are a bookkeeping aid (3 / 2 / 1 per strength), not a statistical test. Use them to spot contradictions, not to manufacture certainty.
- Keep personal or sensitive data out of the ledger; cite the source instead.

## Ledger shape

`investigation.json` top-level keys: `question` (required), `context`, `sub_questions` (required, non-empty), `hypotheses` (required, non-empty), `evidence`, `revisions`, `uncertainties`. Unknown keys are rejected so a typo cannot silently drop a field. See `references/method.md` for every field, the scoring and read rules, and the revision loop.

## Resources

- `scripts/evidence_log.py` — stdlib validator, scorer and report writer: `--json` for the machine-readable result, `--out FILE` to write the report (Markdown, or JSON with `--json`). Exits 2 with `error: ...` on invalid input.
- `scripts/test_evidence_log.py` — 15 unit tests (example numbers, scoring and conflict reads, warnings, readiness, validation, CLI).
- `assets/example-investigation.json` — worked example: a tennis ball dropped from 1.0 m, with a hypothesis revised after a drag calculation for a table-tennis ball.
- `references/method.md` — full field tables, weights and read thresholds, revision loop, readiness rules, worked reading of the example.
