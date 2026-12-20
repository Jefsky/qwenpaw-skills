# -*- coding: utf-8 -*-
"""Analyze reported financial figures across periods: growth, margins, cash conversion,
accrual ratio and working-capital days, with trend signals and follow-up questions.
Stdlib only, no network access.

Usage:
    python scripts/fsa.py data.json
    python scripts/fsa.py data.json --json
    python scripts/fsa.py data.json --out report.md

Reported figures are copied unchanged from the input; every ratio is derived by this
script and labelled as such. Signals are prompts for examination, not conclusions.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REQUIRED = ("label", "revenue", "net_profit", "operating_cash_flow")
OPTIONAL = (
    "cost_of_revenue", "operating_income", "capex", "receivables", "inventory",
    "payables", "total_assets", "total_equity", "current_assets", "current_liabilities",
)
PERIOD_KEYS = REQUIRED + OPTIONAL
TOP_LEVEL_KEYS = {"company", "currency", "units", "source", "periods"}
NON_NEGATIVE = {
    "cost_of_revenue", "capex", "receivables", "inventory", "payables",
    "total_assets", "total_equity", "current_assets", "current_liabilities",
}

REPORTED_ROWS = [
    ("revenue", "Revenue"),
    ("cost_of_revenue", "Cost of revenue"),
    ("operating_income", "Operating income"),
    ("net_profit", "Net profit"),
    ("operating_cash_flow", "Operating cash flow"),
    ("capex", "Capital expenditure"),
    ("receivables", "Receivables"),
    ("inventory", "Inventory"),
    ("payables", "Payables"),
    ("total_assets", "Total assets"),
    ("total_equity", "Total equity"),
]

DERIVED_ROWS = [
    ("revenue_growth_pct", "Revenue growth", "growth"),
    ("net_profit_growth_pct", "Net profit growth", "growth"),
    ("ocf_growth_pct", "Operating cash flow growth", "growth"),
    ("gross_margin_pct", "Gross margin", "pct"),
    ("operating_margin_pct", "Operating margin", "pct"),
    ("net_margin_pct", "Net margin", "pct"),
    ("ocf_margin_pct", "Operating cash flow margin", "pct"),
    ("fcf", "Free cash flow (OCF - capex)", "num"),
    ("cash_conversion", "Cash conversion (OCF / net profit)", "ratio"),
    ("accrual_ratio", "Accrual ratio (/ average total assets)", "accrual"),
    ("dso_days", "Days sales outstanding", "days"),
    ("dio_days", "Days inventory outstanding", "days"),
    ("dpo_days", "Days payables outstanding", "days"),
    ("cash_cycle_days", "Cash cycle (DSO + DIO - DPO)", "days"),
]

THRESHOLDS = {
    "cash_conversion_min": 0.80,
    "accrual_ratio_max": 0.10,
    "gross_margin_drop_pp": 1.0,
    "dso_up_days": 5.0,
    "dio_up_days": 5.0,
    "cash_cycle_up_days": 10.0,
    "receivables_outpace_revenue_pp": 10.0,
    "profit_growth_pct": 5.0,
    "ocf_decline_pct": -5.0,
    "revenue_decline_pct": -10.0,
}
DAYS_PER_YEAR = 365.0
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


class DataError(ValueError):
    pass


# ---------------------------------------------------------------------- input
def load_data(obj: dict) -> dict:
    if not isinstance(obj, dict):
        raise DataError("top level must be a JSON object")
    unknown = set(obj) - TOP_LEVEL_KEYS
    if unknown:
        raise DataError("unknown top-level field(s): " + ", ".join(sorted(unknown)))
    for key in ("company", "currency", "units", "source"):
        if obj.get(key) is not None and not isinstance(obj[key], str):
            raise DataError(f"'{key}' must be a string")
    periods = obj.get("periods")
    if not isinstance(periods, list) or not periods:
        raise DataError("'periods' must be a non-empty list, ordered oldest to newest")
    seen: set[str] = set()
    clean: list[dict] = []
    for index, raw in enumerate(periods):
        where = f"periods[{index}]"
        if not isinstance(raw, dict):
            raise DataError(f"{where} must be an object")
        unknown = set(raw) - set(PERIOD_KEYS)
        if unknown:
            raise DataError(f"{where} has unknown field(s): " + ", ".join(sorted(unknown)))
        label = raw.get("label")
        if not isinstance(label, str) or not label.strip():
            raise DataError(f"{where}.label must be a non-empty string")
        label = label.strip()
        if label in seen:
            raise DataError(f"duplicate period label '{label}'")
        seen.add(label)
        for key in REQUIRED[1:]:
            if key not in raw or raw[key] is None:
                raise DataError(f"{where} ('{label}') is missing required field '{key}'")
        item: dict = {"label": label}
        for key in PERIOD_KEYS[1:]:
            value = raw.get(key)
            if value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise DataError(f"{where}.{key} must be a number")
            value = float(value)
            if value != value or value in (float("inf"), float("-inf")):
                raise DataError(f"{where}.{key} must be a finite number")
            if key == "revenue" and value <= 0:
                raise DataError(f"{where}.revenue must be greater than zero")
            if key in NON_NEGATIVE and value < 0:
                raise DataError(f"{where}.{key} must not be negative")
            item[key] = value
        clean.append(item)
    return {
        "company": (obj.get("company") or "Untitled company").strip() or "Untitled company",
        "currency": (obj.get("currency") or "").strip(),
        "units": (obj.get("units") or "").strip(),
        "source": (obj.get("source") or "").strip(),
        "periods": clean,
    }


# ---------------------------------------------------------------------- calculations
def _growth(current: float, previous: float | None) -> float | None:
    if previous is None or previous == 0:
        return None
    return (current - previous) / abs(previous) * 100.0


def _average(period: dict, previous: dict | None, key: str) -> float | None:
    if key not in period or previous is None or key not in previous:
        return None
    return (period[key] + previous[key]) / 2.0


def derive(periods: list[dict]) -> list[dict]:
    rows: list[dict] = []
    previous = None
    for period in periods:
        revenue = period["revenue"]
        net_profit = period["net_profit"]
        ocf = period["operating_cash_flow"]
        cost = period.get("cost_of_revenue")
        derived: dict = {}
        derived["net_margin_pct"] = net_profit / revenue * 100.0
        derived["ocf_margin_pct"] = ocf / revenue * 100.0
        derived["gross_margin_pct"] = (revenue - cost) / revenue * 100.0 if cost is not None else None
        op_income = period.get("operating_income")
        derived["operating_margin_pct"] = op_income / revenue * 100.0 if op_income is not None else None
        capex = period.get("capex")
        derived["fcf"] = ocf - capex if capex is not None else None
        avg_assets = _average(period, previous, "total_assets")
        derived["accrual_ratio"] = (net_profit - ocf) / avg_assets if avg_assets else None
        derived["cash_conversion"] = ocf / net_profit if net_profit > 0 else None
        avg_receivables = _average(period, previous, "receivables")
        avg_inventory = _average(period, previous, "inventory")
        avg_payables = _average(period, previous, "payables")
        derived["dso_days"] = avg_receivables / revenue * DAYS_PER_YEAR if avg_receivables is not None else None
        derived["dio_days"] = avg_inventory / cost * DAYS_PER_YEAR if avg_inventory is not None and cost else None
        derived["dpo_days"] = avg_payables / cost * DAYS_PER_YEAR if avg_payables is not None and cost else None
        if None not in (derived["dso_days"], derived["dio_days"], derived["dpo_days"]):
            derived["cash_cycle_days"] = derived["dso_days"] + derived["dio_days"] - derived["dpo_days"]
        else:
            derived["cash_cycle_days"] = None
        if previous is not None:
            derived["revenue_growth_pct"] = _growth(revenue, previous["revenue"])
            derived["net_profit_growth_pct"] = _growth(net_profit, previous["net_profit"])
            derived["ocf_growth_pct"] = _growth(ocf, previous["operating_cash_flow"])
            derived["receivables_growth_pct"] = (
                _growth(period["receivables"], previous["receivables"])
                if "receivables" in period and "receivables" in previous else None
            )
            prev_derived = rows[-1]["derived"]
            for key, change_key in (
                ("gross_margin_pct", "gross_margin_change_pp"),
                ("dso_days", "dso_change_days"),
                ("dio_days", "dio_change_days"),
                ("dpo_days", "dpo_change_days"),
                ("cash_cycle_days", "cash_cycle_change_days"),
            ):
                current_value = derived.get(key)
                prior_value = prev_derived.get(key)
                derived[change_key] = (
                    current_value - prior_value
                    if current_value is not None and prior_value is not None else None
                )
        rows.append({"label": period["label"], "input": period, "derived": derived})
        previous = period
    return rows


# ---------------------------------------------------------------------- signals
def detect_signals(rows: list[dict]) -> list[dict]:
    signals: list[dict] = []

    for index, row in enumerate(rows):
        period = row["input"]
        derived = row["derived"]
        label = row["label"]
        previous_label = rows[index - 1]["label"] if index else None

        def add(code: str, severity: str, message: str, question: str) -> None:
            signals.append({"code": code, "period": label, "severity": severity, "message": message, "question": question})

        revenue_growth = derived.get("revenue_growth_pct")
        if revenue_growth is not None and revenue_growth <= THRESHOLDS["revenue_decline_pct"]:
            add("trend.revenue_decline", "medium",
                f"Revenue fell {abs(revenue_growth):.1f}% vs {previous_label}.",
                f"{label}: what drove the revenue decline, and what does management say about demand or pricing?")
        if period["net_profit"] < 0:
            add("trend.net_loss", "high",
                f"Net loss of {_fmt_num(abs(period['net_profit']))} in {label}.",
                f"{label}: which items turned the result negative, and are they one-off?")
        if period["operating_cash_flow"] < 0:
            add("trend.negative_ocf", "high",
                f"Operating cash flow is negative ({_fmt_num(period['operating_cash_flow'])}) in {label}.",
                f"{label}: is the operating cash outflow temporary working-capital timing or structural?")
        fcf = derived.get("fcf")
        if fcf is not None and fcf < 0:
            add("trend.negative_fcf", "medium",
                f"Free cash flow (OCF minus capex) is negative ({_fmt_num(fcf)}) in {label}.",
                f"{label}: is the capex level a temporary investment peak or a recurring need?")
        profit_growth = derived.get("net_profit_growth_pct")
        ocf_growth = derived.get("ocf_growth_pct")
        if profit_growth is not None and ocf_growth is not None \
                and profit_growth > THRESHOLDS["profit_growth_pct"] and ocf_growth < THRESHOLDS["ocf_decline_pct"]:
            add("trend.profit_cash_divergence", "medium",
                f"Net profit rose {profit_growth:.1f}% while operating cash flow fell {abs(ocf_growth):.1f}% vs {previous_label}.",
                f"{label}: what changed in working capital or non-cash items between {previous_label} and {label}?")
        conversion = derived.get("cash_conversion")
        if conversion is not None and conversion < THRESHOLDS["cash_conversion_min"]:
            add("quality.low_cash_conversion", "medium",
                f"Operating cash flow is {conversion:.2f}x net profit (below {THRESHOLDS['cash_conversion_min']:.2f}x).",
                f"{label}: why is profit not converting into cash? Check receivables, inventory and revenue recognition.")
        accrual = derived.get("accrual_ratio")
        if accrual is not None and accrual > THRESHOLDS["accrual_ratio_max"]:
            add("quality.high_accruals", "medium",
                f"Accrual ratio (net profit minus OCF, over average total assets) is {accrual * 100:.1f}% "
                f"(above {THRESHOLDS['accrual_ratio_max'] * 100:.0f}%).",
                f"{label}: which accrual components (receivables, inventory, capitalized costs) drive the gap between profit and cash?")
        margin_change = derived.get("gross_margin_change_pp")
        if margin_change is not None and margin_change <= -THRESHOLDS["gross_margin_drop_pp"]:
            add("margin.gross_margin_decline", "medium",
                f"Gross margin fell {abs(margin_change):.1f} pp to {derived['gross_margin_pct']:.1f}% vs {previous_label}.",
                f"{label}: is the gross margin decline from price, cost or product mix, and what does the company disclose?")
        dso_change = derived.get("dso_change_days")
        if dso_change is not None and dso_change >= THRESHOLDS["dso_up_days"]:
            add("working_capital.dso_up", "medium",
                f"Days sales outstanding rose {dso_change:.1f} days to {derived['dso_days']:.1f} vs {previous_label}.",
                f"{label}: are customers paying slower, or did payment terms or channel mix change?")
        receivables_growth = derived.get("receivables_growth_pct")
        if receivables_growth is not None and revenue_growth is not None \
                and receivables_growth - revenue_growth >= THRESHOLDS["receivables_outpace_revenue_pp"]:
            add("working_capital.receivables_outpace_revenue", "medium",
                f"Receivables grew {receivables_growth:.1f}% while revenue grew {revenue_growth:.1f}%.",
                f"{label}: is revenue being pulled forward or billed to slower-paying customers?")
        dio_change = derived.get("dio_change_days")
        if dio_change is not None and dio_change >= THRESHOLDS["dio_up_days"]:
            add("working_capital.dio_up", "medium",
                f"Inventory days rose {dio_change:.1f} days to {derived['dio_days']:.1f} vs {previous_label}.",
                f"{label}: is the inventory build planned for demand, or are sales slower than expected?")
        cycle_change = derived.get("cash_cycle_change_days")
        if cycle_change is not None and cycle_change >= THRESHOLDS["cash_cycle_up_days"]:
            add("working_capital.cash_cycle_up", "low",
                f"Cash conversion cycle lengthened {cycle_change:.1f} days to {derived['cash_cycle_days']:.1f}.",
                f"{label}: how much cash is tied up in the longer cycle, and is the change expected to reverse?")

    signals.sort(key=lambda item: SEVERITY_ORDER[item["severity"]])
    return signals


# ---------------------------------------------------------------------- analysis
def analyze(obj: dict) -> dict:
    data = load_data(obj)
    rows = derive(data["periods"])
    signals = detect_signals(rows)
    questions = [item["question"] for item in signals]
    periods = [{"label": row["label"], "reported": dict(row["input"]), "derived": row["derived"]} for row in rows]
    return {
        "company": data["company"], "currency": data["currency"], "units": data["units"], "source": data["source"],
        "periods": periods, "signals": signals, "questions": questions, "thresholds": dict(THRESHOLDS),
    }


# ---------------------------------------------------------------------- formatting
def _fmt_num(value: float | None) -> str:
    return "n/a" if value is None else f"{value:,.1f}"


def _fmt(value: float | None, kind: str) -> str:
    if value is None:
        return "n/a"
    if kind == "growth":
        return f"{value:+.1f}%"
    if kind == "pct":
        return f"{value:.1f}%"
    if kind == "ratio":
        return f"{value:.2f}x"
    if kind == "accrual":
        return f"{value * 100:.1f}%"
    if kind == "days":
        return f"{value:.1f}"
    return f"{value:,.1f}"


def format_markdown(result: dict) -> str:
    labels = [p["label"] for p in result["periods"]]
    unit_bits = [bit for bit in (result["currency"], result["units"]) if bit]
    units = " ".join(unit_bits) if unit_bits else "as supplied"

    lines = [f"# Financial statement analysis: {result['company']}", ""]
    meta = [f"Periods: {', '.join(labels)}", f"Figures in: {units}"]
    if result.get("source"):
        meta.append(f"Source: {result['source']}")
    lines.append(" | ".join(meta))
    lines.append("")

    lines.append(f"## Reported figures (as supplied, {units})")
    lines.append("")
    lines.append("| Figure | " + " | ".join(labels) + " |")
    lines.append("| --- | " + " | ".join("---" for _ in labels) + " |")
    for key, title in REPORTED_ROWS:
        if not any(key in p["reported"] for p in result["periods"]):
            continue
        cells = [_fmt_num(p["reported"].get(key)) for p in result["periods"]]
        lines.append(f"| {title} | " + " | ".join(cells) + " |")
    lines.append("")

    lines.append("## Derived metrics (calculated by this script)")
    lines.append("")
    lines.append("| Metric | " + " | ".join(labels) + " |")
    lines.append("| --- | " + " | ".join("---" for _ in labels) + " |")
    for key, title, kind in DERIVED_ROWS:
        values = [p["derived"].get(key) for p in result["periods"]]
        if all(value is None for value in values):
            continue
        lines.append(f"| {title} | " + " | ".join(_fmt(value, kind) for value in values) + " |")
    lines.append("")

    lines.append("## Trends worth examining")
    lines.append("")
    if result["signals"]:
        for signal in result["signals"]:
            lines.append(f"- **{signal['period']} | {signal['severity']} | `{signal['code']}`** - {signal['message']}")
    else:
        lines.append("- No trend signal passed its threshold. That is not a clean bill of health: read the statements and notes.")
    lines.append("")

    lines.append("## Follow-up questions (not conclusions)")
    lines.append("")
    if result["questions"]:
        for question in result["questions"]:
            lines.append(f"- {question}")
    lines.append("- For every item above, record separately: (1) what the company discloses (MD&A, footnotes, auditor notes) "
                 "with a quote or reference, and (2) your own inference. Do not present an inference as a disclosed fact.")
    lines.append("")

    lines.append("## Method and thresholds")
    lines.append("")
    lines.append("- Reported figures are copied unchanged from the input. Everything under Derived is computed here and rounded for display.")
    lines.append("- Growth = (current - previous) / |previous|; margins = result / revenue; free cash flow = OCF - capex; "
                 "cash conversion = OCF / net profit (only when net profit > 0).")
    lines.append("- Accrual ratio = (net profit - OCF) / average total assets. DSO, DIO, DPO = average balance / (revenue or cost of revenue) x 365. "
                 "Cash cycle = DSO + DIO - DPO. Averages use the current and previous period, so average-based ratios are n/a for the first period.")
    lines.append("- Signal thresholds: cash conversion < 0.80; accrual ratio > 10%; gross margin change <= -1.0 pp; "
                 "DSO or DIO change >= +5 days; cash cycle change >= +10 days; receivables growth >= revenue growth + 10 pp; "
                 "net profit growth > +5% with OCF growth < -5%; revenue decline <= -10%; negative OCF, negative FCF or net loss.")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze reported financial figures across periods.")
    parser.add_argument("data", help="Path to a JSON file with company figures by period")
    parser.add_argument("--json", action="store_true", help="Print the result as JSON instead of Markdown")
    parser.add_argument("--out", help="Also write the report to this file")
    args = parser.parse_args(argv)
    try:
        obj = json.loads(Path(args.data).read_text(encoding="utf-8"))
        result = analyze(obj)
    except OSError as exc:
        print(f"error: cannot read {args.data}: {exc}")
        return 2
    except json.JSONDecodeError as exc:
        print(f"error: {args.data} is not valid JSON: {exc}")
        return 2
    except DataError as exc:
        print(f"error: {exc}")
        return 2
    if args.json:
        report = json.dumps({"input": args.data, **result}, ensure_ascii=False, indent=2) + "\n"
    else:
        report = format_markdown(result)
    if args.out:
        try:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(report, encoding="utf-8")
        except OSError as exc:
            print(f"error: cannot write {args.out}: {exc}")
            return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
