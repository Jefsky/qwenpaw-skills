# Method, formulas and answer template

## Input fields

| Field | Required | Meaning |
| --- | --- | --- |
| `label` | yes | Period name, unique (`FY2024`, `2025Q3`); list periods oldest to newest |
| `revenue` | yes | Revenue for the period, must be > 0 |
| `net_profit` | yes | Net profit / net income attributable to shareholders |
| `operating_cash_flow` | yes | Net cash from operating activities |
| `cost_of_revenue` | no | Cost of goods sold / cost of revenue |
| `operating_income` | no | Operating profit |
| `capex` | no | Cash capital expenditure, entered as a positive number |
| `receivables` | no | Trade receivables, end of period |
| `inventory` | no | Inventory, end of period |
| `payables` | no | Trade payables, end of period |
| `total_assets` | no | Total assets, end of period |
| `total_equity` | no | Total equity, end of period |
| `current_assets`, `current_liabilities` | no | Accepted and validated, not used by the current formulas |

Top-level fields: `company`, `currency`, `units`, `source` (all strings, optional except `periods`). Unknown fields anywhere are rejected so typos surface immediately.

## Formulas (all derived by the script)

| Metric | Formula | Reading |
| --- | --- | --- |
| Growth | `(current − previous) / |previous| × 100` | Uses the absolute previous value; note negative or near-zero bases |
| Gross margin | `(revenue − cost_of_revenue) / revenue` | Price, cost and mix pressure |
| Operating margin | `operating_income / revenue` | Core profitability before financing and tax |
| Net margin | `net_profit / revenue` | Bottom-line profitability |
| OCF margin | `operating_cash_flow / revenue` | How much of each revenue unit turns into operating cash |
| Free cash flow | `operating_cash_flow − capex` | Cash left after maintaining and growing the asset base |
| Cash conversion | `operating_cash_flow / net_profit` (only when net profit > 0) | Below ~0.8× suggests profit is not turning into cash |
| Accrual ratio | `(net_profit − operating_cash_flow) / average total_assets` | Share of assets tied up in non-cash earnings; above +10% is a classic red flag (Sloan) |
| DSO | `average receivables / revenue × 365` | Days to collect from customers; rising = slower collection or looser terms |
| DIO | `average inventory / cost_of_revenue × 365` | Days stock sits before sale; rising = demand mismatch or planned build |
| DPO | `average payables / cost_of_revenue × 365` | Days taken to pay suppliers; rising = stretched suppliers (can flatter cash flow) |
| Cash cycle | `DSO + DIO − DPO` | Days cash is tied up in working capital |

Averages use the current and previous period ending balances. The first period therefore reports n/a for the accrual ratio, DSO, DIO, DPO and cash cycle; growth and change columns are n/a for it too.

## Signal catalog

| Code | Severity | Fires when | Look at next |
| --- | --- | --- | --- |
| `trend.net_loss` | high | Net profit < 0 | One-off items vs recurring losses |
| `trend.negative_ocf` | high | Operating cash flow < 0 | Working-capital timing vs structural cash burn |
| `trend.revenue_decline` | medium | Revenue growth ≤ −10% | Volume vs price vs disposal of a business |
| `trend.negative_fcf` | medium | `OCF − capex` < 0 | Capex plans, guidance, maintenance vs growth spend |
| `trend.profit_cash_divergence` | medium | Net profit growth > +5% and OCF growth < −5% | Cash-flow statement: working capital, non-cash items, one-off gains |
| `quality.low_cash_conversion` | medium | `OCF / net profit` < 0.80 | Receivables, inventory, revenue recognition, capitalized costs |
| `quality.high_accruals` | medium | Accrual ratio > 10% of average total assets | Which accrual components drive the gap |
| `margin.gross_margin_decline` | medium | Gross margin change ≤ −1.0 pp | Price, input costs, product mix, inventory write-downs |
| `working_capital.dso_up` | medium | DSO change ≥ +5 days | Payment terms, customer mix, channel stuffing, collection problems |
| `working_capital.receivables_outpace_revenue` | medium | Receivables growth ≥ revenue growth + 10 pp | Revenue quality; billing to slow payers; factoring |
| `working_capital.dio_up` | medium | DIO change ≥ +5 days | Planned build vs slowing sales, obsolescence |
| `working_capital.cash_cycle_up` | low | Cash cycle change ≥ +10 days | How much cash the longer cycle absorbs and whether it reverses |

## Answer template

```markdown
## What changed
- FY2025 revenue 1,500.0 (+13.6% vs FY2024); net profit 148.0 (+17.5%); operating cash flow 30.0 (−72.7%). [reported; growth derived]

## Trends worth examining
- Profit rose while operating cash flow fell (FY2024 and FY2025).
- Cash conversion 0.20× and accrual ratio 10.1% in FY2025 (derived).
- DSO 57.8 days (+8.7) and DIO 102.4 days (+11.7); receivables +31.7% vs revenue +13.6%.

## What the company discloses
- "<quoted explanation>" — FY2025 annual report, MD&A, p. 42.
- No disclosure found on the inventory build in the provided material.

## Inference (mine, not the company's)
- The gap between profit and cash is consistent with revenue being recognised ahead of collection and stock building faster than sales; the disclosed reasons above explain roughly half of the receivables increase. This would be confirmed by an aged receivables note and refuted by a disclosed factoring arrangement.

## Open questions
- Which accrual components drive the 10.1% accrual ratio?
- Is the FY2025 capex increase a peak, and what does guidance say?
```

Rules for the template: every number carries its source class (reported vs derived); quotes carry document/section; "No disclosure found" is a valid, honest entry; inferences name what would confirm or refute them.

## Pitfalls

- **Negative or near-zero base:** growth percentages explode or flip sign; always report the two levels next to the percentage.
- **Quarterly data are seasonal:** compare Q3 with Q3, not with Q2; make revenue and cost proportional when comparing quarters of different length (the script assumes 365-day periods).
- **Restatements and fiscal-year changes:** do not mix pre- and post-restatement figures; label the periods accordingly.
- **Ending balance vs average:** the script uses average balances for day ratios. A business with strong growth shows higher day counts on average balances than the textbook ending-balance shortcut suggests.
- **DPO rising** flatters operating cash flow; it is not automatically good news.
- **Thresholds are screens, not verdicts:** a single year over a threshold is a question; a multi-year pattern of divergence, rising day counts and shrinking cash conversion is a stronger reason to dig.
- **Fictional or partial data:** say so. The bundled example is fictional and exists only to demonstrate the mechanics.

## Worked reading of `assets/example-company.json`

The fictional retailer grows revenue every year (+15.0%, +14.8%, +13.6%) and net profit every year (+13.7%, +16.7%, +17.5%), but operating cash flow falls from FY2024 (−12.0%) and collapses in FY2025 (−72.7% to 30.0). Cash conversion drops from 1.26× to 0.20×, the accrual ratio turns 10.1%, free cash flow is −45.0, gross margin slips 1.3 pp, DSO rises to 57.8 days, DIO to 102.4 days and the cash cycle lengthens to 114.4 days. The digest reports 15 signals (13 medium, 2 low); the right answer does not repeat all 15 but traces the one story they share and says what the filings do or do not explain.
