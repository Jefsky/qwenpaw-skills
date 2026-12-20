# Ledger method

## Fields

Top-level object; unknown keys are rejected at every level.

| Key | Required | Notes |
| --- | --- | --- |
| `question` | yes | The question in one sentence |
| `context` | no | Conditions, units, audience or constraints |
| `sub_questions` | yes, non-empty | What must be answered on the way |
| `hypotheses` | yes, non-empty | Claims that could be shown wrong |
| `evidence` | no | Items that bear on a hypothesis; can start empty |
| `revisions` | no | Plan changes and what triggered them |
| `uncertainties` | no | Known limits of the current answer |

Ids must be unique within each list (`SQ1`, `H1`, `E1`, `R1`, `U1`), references are checked (`evidence.sub_question` and `evidence.target` must exist, `revisions.trigger` must be an evidence id or `initial`).

### sub_questions

| Field | Required | Values |
| --- | --- | --- |
| `id`, `text` | yes | Id and the sub-question |
| `status` | no | `open` (default), `answered`, `revised`, `abandoned` |

### hypotheses

| Field | Required | Values |
| --- | --- | --- |
| `id`, `statement` | yes | Id and the claim |
| `prediction` | no | What follows if the hypothesis is true |
| `falsified_by` | no | An observation that would show it is wrong |
| `status` | no | `open`, `testing` (default), `supported`, `refuted`, `inconclusive`, `revised`, `abandoned` |

### evidence

| Field | Required | Values |
| --- | --- | --- |
| `id` | yes | `E1`, ... |
| `sub_question` | yes | An existing sub-question id |
| `target` | yes | An existing hypothesis id |
| `stance` | yes | `supports`, `refutes`, `mixed`, `neutral` |
| `strength` | yes | `strong`, `moderate`, `weak` |
| `type` | no | `measurement`, `observation`, `calculation`, `literature`, `simulation`, `dataset`, or `other` (default) |
| `source` | yes | Where it came from, including the formula or inputs for a calculation |
| `summary` | yes | What the item shows, in one or two sentences |
| `value` | no | String or number; shown next to the finding |
| `date` | no | When the source was produced or retrieved |

### revisions

| Field | Required | Values |
| --- | --- | --- |
| `id` | yes | `R1`, ... |
| `trigger` | yes | `initial` or an evidence id |
| `change` | yes | What changed in the sub-questions or hypotheses |
| `reason` | no | Why the evidence forced the change |

### uncertainties

| Field | Required | Values |
| --- | --- | --- |
| `id` | yes | `U1`, ... |
| `text` | yes | The uncertainty in one sentence |
| `kind` | yes | `measurement`, `model`, `sampling`, `assumption`, `knowledge-gap`, `conflict` |
| `impact` | yes | `high`, `medium`, `low` |
| `how_to_reduce` | no | The cheapest step that would shrink it |

## Weights and reads

Each evidence item contributes `strength` to one or both sides:

| Strength | Weight |
| --- | --- |
| `strong` | 3 |
| `moderate` | 2 |
| `weak` | 1 |

| Stance | For | Against | Informative |
| --- | --- | --- | --- |
| `supports` | full weight | 0 | yes |
| `refutes` | 0 | full weight | yes |
| `mixed` | half weight | half weight | yes |
| `neutral` | 0 | 0 | no |

The computed read for a hypothesis:

1. No informative item (none, or only `neutral`) → `untested`.
2. Both scores below 2 → `inconclusive (weak)`.
3. Support at least 2 and at least twice the opposing score → `leaning supported`.
4. Refute at least 2 and at least twice the opposing score → `leaning refuted`.
5. Otherwise → `inconclusive (conflicting)`.

Consequences worth remembering: two weak items on one side still lean (1 + 1 = 2); one moderate item against nothing already leans (2, and twice 0); a strong item on each side is conflicting (3 vs 3) even before anything else is counted; a moderate `mixed` item plus a moderate `supports` item leans supported (3 vs 1).

## Warnings

The declared `status` is never changed by the script. Instead it warns:

| Declared status | Computed read | Warning |
| --- | --- | --- |
| `supported` | anything but `leaning supported` | `declared supported but the evidence reads ...` |
| `refuted` | anything but `leaning refuted` | `declared refuted but the evidence reads ...` |
| `open` or `testing` | `leaning supported` or `leaning refuted` | `evidence reads ... but the status is still ...` |

`inconclusive`, `revised` and `abandoned` never raise a warning; use `inconclusive` when the evidence conflicts or is too weak, `revised` when the hypothesis was replaced (and record the revision), `abandoned` when it is no longer worth testing.

Every warning must be resolved before the answer: either add the missing evidence, downgrade the declared status, or say in the answer why the declared status stands despite the read.

## Revision loop

1. Start with the sub-questions and hypotheses that follow from the question, a first revision with `trigger: "initial"`, and the cheapest evidence that could discriminate (an estimate or order-of-magnitude calculation often comes before any measurement).
2. After each new evidence item, run the script. A warning or a conflicting read is a decision point.
3. If the evidence breaks a hypothesis, do not delete it: add a revision triggered by that evidence id, narrow or split the hypothesis, add the sub-question it exposes, and keep the old evidence attached to the revised hypothesis only if it still bears on it.
4. Stop gathering when the ledger is ready and the remaining uncertainties are stated; more precision than the question needs is waste.

## Readiness

`ready` is true when there are no blockers:

- an `open` sub-question: `SQn is still open: ...`
- a hypothesis with read `untested` whose declared status is not `revised` or `abandoned`: `Hn has no informative evidence yet: ...`

High-impact uncertainties do not block, but the report says to state each one next to the answer. `answered_sub_questions` counts `answered` and `abandoned`; `supported_hypotheses` counts the computed `leaning supported` reads, not the declared statuses.

## Worked reading of the example

`assets/example-investigation.json`: a tennis ball dropped from 1.0 m.

- H1 (vacuum speed 4.43 m/s): E1 calculation, strong → for 3, against 0, leaning supported; declared supported, no warning.
- H2 (drag slows a tennis ball by under 5%): E2 calculation moderate, E3 literature moderate, E4 phone observation weak → for 5, against 0, leaning supported; declared supported, no warning.
- H3 (drag negligible for any ball): E5 calculation for a table-tennis ball refutes, moderate → for 0, against 2, leaning refuted; declared testing, so the warning "evidence reads leaning refuted but the status is still testing" tells the author to settle H3.
- R2 shows the revision triggered by E5: the general claim was dropped, H2 was restricted to a tennis ball and SQ3 on light balls was added.
- Readiness: SQ1 and SQ2 answered, SQ3 still open → not ready; the single blocker is SQ3. H3 is not untested (it has informative evidence), so it is not a blocker; whether to answer "no" on H3 or keep it open is the author's decision, and the warning makes that decision visible.
- Uncertainties: U1 (frame timing, measurement, medium) and U2 (drag coefficient assumption, model, low); neither is high-impact, so the report does not demand them next to the answer, but they still belong there when the answer concerns the 5% claim.
