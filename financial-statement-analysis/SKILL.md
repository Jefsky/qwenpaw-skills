---
name: financial-statement-analysis
description: Trace revenue, net profit and operating cash flow across reporting periods from public financial figures; compute growth, margins, cash conversion, accrual ratio and working-capital days; flag trends worth examining; and keep the company's disclosed explanations separate from the agent's own inferences. Use when asked to analyze financial statements, compare reporting periods, assess earnings quality or cash-flow trends, or interpret annual or quarterly results.
license: Apache-2.0
---

# Financial Statement Analysis

Turn reported figures into a period comparison, flag the trends that deserve a closer look, and answer in a way that never blurs what the company disclosed with what you inferred.

## Workflow

1. **Extract the reported figures first.** From the source statements (annual report, 10-K/10-Q, earnings release), collect for each period, oldest to newest:
   - required: `label`, `revenue`, `net_profit`, `operating_cash_flow`;
   - optional (sharper analysis when present): `cost_of_revenue`, `operating_income`, `capex`, `receivables`, `inventory`, `payables`, `total_assets`, `total_equity`.
   Keep the same units and currency across periods (state them in `currency` and `units`), record where each figure came from in `source`, and never fill a missing number by estimate: leave the field out and say the metric is n/a. Save the figures as JSON in the shape of `assets/example-company.json`.
2. **Run the analysis script:**
   ```bash
   python scripts/fsa.py data.json --out report.md
   python scripts/fsa.py data.json --json
   ```
   The report keeps three layers apart: *Reported figures* (copied unchanged from your input), *Derived metrics* (calculated, with formulas listed), and *Trends worth examining* + *Follow-up questions* (prompts, not conclusions). Exit code 2 with `error: ...` means the JSON is unreadable or a field is invalid.
3. **Check every signal against the actual statements.** Read the cash-flow statement detail, MD&A and the relevant footnotes (receivables, inventory, revenue recognition, capex). For each trend decide: explained by a disclosed item, partly explained, or unexplained.
4. **Answer the user's question in layers** (template in `references/fsa-method.md`):
   - **What changed** — the reported figures and the derived metrics that moved.
   - **Trends worth examining** — the signals that matter for the question, with numbers.
   - **What the company discloses** — quote or cite (document, section, page). If you did not find a disclosure, write "no disclosure found in the provided material".
   - **Inference** — label it as yours, show the reasoning, and say what would confirm or refute it.
   - **Open questions and missing data** — what to read next.
5. **Verify before reporting:** numbers in the answer match the script output or the source, every derived figure is identified as derived, and no inference appears under the "disclosed" heading.

## Rules

- Reported values are facts from the source; derived ratios are calculations; both are different from explanations. Keep the three visually distinct in any answer.
- Never invent a figure, a growth rate, or a company statement. When a metric is n/a because data is missing, say so and name the missing field.
- Growth uses the absolute value of the previous period, so a swing from loss to profit reads as positive. Say when the base period was negative or near zero, because the percentage is then not meaningful on its own.
- Compare like periods (fiscal year vs fiscal year; quarter vs same quarter last year). Note fiscal-year changes, restatements and 52/53-week years; the script assumes 365 days.
- The script's thresholds are generic screening heuristics. A signal firing is a reason to look, not proof of a problem; a quiet report is not proof of quality.
- Do not give investment advice or price targets unless the user explicitly asks for an opinion; if they do, separate it clearly from the analysis.

## Input shape

```json
{
  "company": "Example Co",
  "currency": "USD",
  "units": "millions",
  "source": "FY2025 annual report, consolidated income statement and cash-flow statement",
  "periods": [
    {"label": "FY2024", "revenue": 1320, "cost_of_revenue": 815, "operating_income": 170,
     "net_profit": 126, "operating_cash_flow": 110, "capex": 60,
     "receivables": 205, "inventory": 230, "payables": 112, "total_assets": 1080, "total_equity": 545},
    {"label": "FY2025", "revenue": 1500, "cost_of_revenue": 945, "operating_income": 185,
     "net_profit": 148, "operating_cash_flow": 30, "capex": 75,
     "receivables": 270, "inventory": 300, "payables": 125, "total_assets": 1250, "total_equity": 620}
  ]
}
```

`capex` is a positive number (cash spent on capital expenditure). List periods oldest to newest; the first period gets n/a for average-based ratios (accrual ratio, DSO, DIO, DPO, cash cycle) because the opening balance is unknown.

## Resources

- `scripts/fsa.py` — stdlib analyzer: `fsa.py DATA.json [--json] [--out REPORT]`; validates the schema and exits 2 with a specific message on bad input.
- `scripts/test_fsa.py` — 13 unit tests (example data metrics and signals, edge cases, validation, CLI).
- `assets/example-company.json` — four fictional periods showing a profit-up / cash-down pattern; clearly labelled fictional, safe to use for practice.
- `references/fsa-method.md` — field reference, formulas, signal catalog, the layered answer template, pitfalls and a worked reading of the example.
