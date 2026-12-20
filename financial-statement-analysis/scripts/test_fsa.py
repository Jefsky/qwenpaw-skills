# -*- coding: utf-8 -*-
"""Tests for fsa.py. Run: python -m unittest scripts.test_fsa -v"""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fsa

EXAMPLE = json.loads((HERE.parent / "assets" / "example-company.json").read_text(encoding="utf-8"))


def by_label(result: dict) -> dict:
    return {period["label"]: period for period in result["periods"]}


class ExampleDataTests(unittest.TestCase):
    def setUp(self):
        self.result = fsa.analyze(EXAMPLE)
        self.periods = by_label(self.result)
        self.codes = Counter(item["code"] for item in self.result["signals"])

    def test_reported_values_unchanged(self):
        self.assertEqual(self.periods["FY2025"]["reported"]["revenue"], 1500.0)
        self.assertEqual(self.periods["FY2025"]["reported"]["operating_cash_flow"], 30.0)
        self.assertEqual(self.periods["FY2022"]["reported"]["net_profit"], 95.0)
        self.assertEqual(self.result["company"], "Northwind Retail (fictional)")
        self.assertEqual((self.result["currency"], self.result["units"]), ("USD", "millions"))

    def test_derived_metrics(self):
        fy2025 = self.periods["FY2025"]["derived"]
        self.assertAlmostEqual(fy2025["revenue_growth_pct"], 13.636, places=2)
        self.assertAlmostEqual(fy2025["ocf_growth_pct"], -72.727, places=2)
        self.assertAlmostEqual(fy2025["gross_margin_pct"], 37.0, places=3)
        self.assertAlmostEqual(fy2025["fcf"], -45.0)
        self.assertAlmostEqual(fy2025["cash_conversion"], 30 / 148, places=5)
        self.assertAlmostEqual(fy2025["accrual_ratio"], 118 / 1165, places=5)
        self.assertAlmostEqual(fy2025["dso_days"], 237.5 / 1500 * 365, places=4)
        self.assertAlmostEqual(fy2025["dio_days"], 265 / 945 * 365, places=4)
        self.assertAlmostEqual(fy2025["dpo_days"], 118.5 / 945 * 365, places=4)
        self.assertAlmostEqual(fy2025["cash_cycle_days"], fy2025["dso_days"] + fy2025["dio_days"] - fy2025["dpo_days"], places=6)
        self.assertAlmostEqual(fy2025["dso_change_days"], 237.5 / 1500 * 365 - 177.5 / 1320 * 365, places=4)

    def test_first_period_average_based_ratios_are_none(self):
        fy2022 = self.periods["FY2022"]["derived"]
        for key in ("revenue_growth_pct", "gross_margin_change_pp", "accrual_ratio", "dso_days", "dio_days", "dpo_days", "cash_cycle_days"):
            self.assertIsNone(fy2022.get(key), key)
        self.assertAlmostEqual(fy2022["net_margin_pct"], 9.5, places=3)
        self.assertAlmostEqual(fy2022["fcf"], 85.0)

    def test_signals(self):
        expected = {
            "working_capital.receivables_outpace_revenue": 3,
            "trend.profit_cash_divergence": 2,
            "working_capital.dso_up": 2,
            "working_capital.dio_up": 2,
            "working_capital.cash_cycle_up": 2,
            "trend.negative_fcf": 1,
            "quality.low_cash_conversion": 1,
            "quality.high_accruals": 1,
            "margin.gross_margin_decline": 1,
        }
        self.assertEqual(dict(self.codes), expected)
        self.assertEqual(len(self.result["signals"]), 15)
        high_fy2025 = {s["code"] for s in self.result["signals"] if s["period"] == "FY2025"}
        self.assertTrue({"trend.negative_fcf", "quality.low_cash_conversion", "quality.high_accruals",
                         "margin.gross_margin_decline", "trend.profit_cash_divergence"} <= high_fy2025)
        # FY2023 has the first average-based ratios, so no day-change signals fire there
        self.assertEqual({s["code"] for s in self.result["signals"] if s["period"] == "FY2023"},
                         {"working_capital.receivables_outpace_revenue"})

    def test_signals_sorted_by_severity_and_have_questions(self):
        order = {"high": 0, "medium": 1, "low": 2}
        ranks = [order[item["severity"]] for item in self.result["signals"]]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(len(self.result["questions"]), len(self.result["signals"]))
        self.assertTrue(all(item["question"] for item in self.result["signals"]))
        self.assertTrue(all(item["period"] in item["question"] for item in self.result["signals"]))

    def test_markdown_report(self):
        report = fsa.format_markdown(self.result)
        for heading in ("# Financial statement analysis: Northwind Retail (fictional)",
                        "## Reported figures (as supplied, USD millions)",
                        "## Derived metrics (calculated by this script)",
                        "## Trends worth examining",
                        "## Follow-up questions (not conclusions)",
                        "## Method and thresholds"):
            self.assertIn(heading, report)
        self.assertIn("| Revenue | 1,000.0 | 1,150.0 | 1,320.0 | 1,500.0 |", report)
        self.assertIn("| Free cash flow (OCF - capex) | 85.0 | 80.0 | 50.0 | -45.0 |", report)
        self.assertIn("| Cash conversion (OCF / net profit) | 1.26x | 1.16x | 0.87x | 0.20x |", report)
        self.assertIn("quality.high_accruals", report)
        self.assertIn("(1) what the company discloses", report)
        self.assertNotIn("nan", report.lower().split("financial")[0])
        self.assertNotIn("None", report)


class EdgeCaseTests(unittest.TestCase):
    def two_periods(self, first: dict, second: dict) -> dict:
        base = {"label": "P1", "revenue": 100.0, "net_profit": 10.0, "operating_cash_flow": 12.0}
        nxt = {"label": "P2", "revenue": 110.0, "net_profit": 11.0, "operating_cash_flow": 12.5}
        base.update(first)
        nxt.update(second)
        return {"company": "Test Co", "periods": [base, nxt]}

    def test_minimal_input_has_no_signals(self):
        result = fsa.analyze(self.two_periods({}, {}))
        self.assertEqual(result["signals"], [])
        self.assertEqual(result["periods"][1]["derived"]["fcf"], None)
        self.assertEqual(result["periods"][1]["derived"]["gross_margin_pct"], None)
        self.assertEqual(result["periods"][1]["derived"]["accrual_ratio"], None)
        self.assertAlmostEqual(result["periods"][1]["derived"]["cash_conversion"], 12.5 / 11.0, places=5)
        report = fsa.format_markdown(result)
        self.assertNotIn("Gross margin", report.split("## Derived metrics")[1].split("## Trends")[0])
        self.assertIn("No trend signal passed its threshold", report)

    def test_loss_and_negative_ocf(self):
        result = fsa.analyze(self.two_periods({}, {"net_profit": -5.0, "operating_cash_flow": -8.0}))
        codes = {s["code"]: s for s in result["signals"]}
        self.assertEqual(codes["trend.net_loss"]["severity"], "high")
        self.assertEqual(codes["trend.negative_ocf"]["severity"], "high")
        self.assertIsNone(result["periods"][1]["derived"]["cash_conversion"])
        self.assertIn("trend.negative_ocf", [s["code"] for s in result["signals"]])

    def test_growth_uses_absolute_previous_value(self):
        result = fsa.analyze(self.two_periods({"net_profit": -100.0, "operating_cash_flow": -10.0}, {"net_profit": 50.0, "operating_cash_flow": 20.0}))
        growth = result["periods"][1]["derived"]
        self.assertAlmostEqual(growth["net_profit_growth_pct"], 150.0, places=6)
        self.assertAlmostEqual(growth["ocf_growth_pct"], 300.0, places=6)
        self.assertNotIn("trend.profit_cash_divergence", [s["code"] for s in result["signals"]])

    def test_revenue_decline_signal(self):
        result = fsa.analyze(self.two_periods({"revenue": 100.0}, {"revenue": 85.0, "net_profit": 9.0, "operating_cash_flow": 10.0}))
        self.assertIn("trend.revenue_decline", [s["code"] for s in result["signals"]])
        self.assertAlmostEqual(result["periods"][1]["derived"]["revenue_growth_pct"], -15.0, places=6)

    def test_working_capital_chain(self):
        def period(label, revenue, cost, profit, ocf, capex, receivables, inventory, payables, assets):
            return {"label": label, "revenue": revenue, "cost_of_revenue": cost, "net_profit": profit,
                    "operating_cash_flow": ocf, "capex": capex, "receivables": receivables,
                    "inventory": inventory, "payables": payables, "total_assets": assets}

        data = {"company": "Chain Co", "periods": [
            period("P0", 100.0, 60.0, 10.0, 12.0, 4.0, 20.0, 15.0, 10.0, 200.0),
            period("P1", 102.0, 61.0, 11.0, 11.0, 5.0, 22.0, 16.0, 10.0, 205.0),
            period("P2", 105.0, 64.0, 30.0, 5.0, 9.0, 40.0, 30.0, 11.0, 210.0),
        ]}
        result = fsa.analyze(data)
        p2_codes = {s["code"] for s in result["signals"] if s["period"] == "P2"}
        self.assertTrue({
            "working_capital.dso_up", "working_capital.dio_up", "working_capital.cash_cycle_up",
            "working_capital.receivables_outpace_revenue", "quality.low_cash_conversion",
            "quality.high_accruals", "trend.negative_fcf", "trend.profit_cash_divergence",
        } <= p2_codes, sorted(p2_codes))
        derived = result["periods"][2]["derived"]
        self.assertAlmostEqual(derived["dso_days"], 31.0 / 105.0 * 365, places=4)
        self.assertAlmostEqual(derived["dio_days"], 23.0 / 64.0 * 365, places=4)
        self.assertAlmostEqual(derived["dpo_days"], 10.5 / 64.0 * 365, places=4)
        self.assertAlmostEqual(derived["accrual_ratio"], 25.0 / 207.5, places=6)
        self.assertAlmostEqual(derived["cash_conversion"], 5.0 / 30.0, places=6)


class ValidationTests(unittest.TestCase):
    def assert_error(self, data, fragment: str):
        with self.assertRaises(fsa.DataError) as ctx:
            fsa.analyze(data)
        self.assertIn(fragment, str(ctx.exception))

    def test_schema_errors(self):
        self.assert_error([], "top level")
        self.assert_error({"periods": []}, "non-empty list")
        self.assert_error({"periods": [], "bogus": 1}, "unknown top-level")
        self.assert_error({"company": 5, "periods": [{"label": "P1", "revenue": 1, "net_profit": 1, "operating_cash_flow": 1}]}, "must be a string")
        self.assert_error({"periods": [{"label": "P1", "revenue": 1, "net_profit": 1}]}, "missing required field 'operating_cash_flow'")
        self.assert_error({"periods": [{"label": "", "revenue": 1, "net_profit": 1, "operating_cash_flow": 1}]}, "label")
        self.assert_error({"periods": [{"label": "P1", "revenue": 1, "net_profit": 1, "operating_cash_flow": 1, "extra": 2}]}, "unknown field")
        self.assert_error({"periods": [{"label": "P1", "revenue": "100", "net_profit": 1, "operating_cash_flow": 1}]}, "must be a number")
        self.assert_error({"periods": [{"label": "P1", "revenue": 1, "net_profit": True, "operating_cash_flow": 1}]}, "must be a number")
        self.assert_error({"periods": [{"label": "P1", "revenue": 0, "net_profit": 1, "operating_cash_flow": 1}]}, "greater than zero")
        self.assert_error({"periods": [{"label": "P1", "revenue": 10, "net_profit": 1, "operating_cash_flow": 1, "receivables": -1}]}, "not be negative")
        self.assert_error({"periods": [
            {"label": "P1", "revenue": 10, "net_profit": 1, "operating_cash_flow": 1},
            {"label": "P1", "revenue": 12, "net_profit": 1, "operating_cash_flow": 1},
        ]}, "duplicate period label")


class CliTests(unittest.TestCase):
    def test_cli_markdown_json_and_errors(self):
        tmp = Path(tempfile.mkdtemp(prefix="fsa-cli-"))
        data = tmp / "company.json"
        data.write_text(json.dumps(EXAMPLE), encoding="utf-8")

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = fsa.main([str(data)])
        self.assertEqual(code, 0)
        self.assertIn("# Financial statement analysis: Northwind Retail (fictional)", buffer.getvalue())

        out = tmp / "result.json"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = fsa.main([str(data), "--json", "--out", str(out)])
        self.assertEqual(code, 0)
        parsed = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(len(parsed["periods"]), 4)
        self.assertEqual(len(parsed["signals"]), 15)
        self.assertEqual(parsed["thresholds"], fsa.THRESHOLDS)

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = fsa.main([str(tmp / "missing.json")])
        self.assertEqual(code, 2)

        bad_json = tmp / "bad.json"
        bad_json.write_text("{not json", encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = fsa.main([str(bad_json)])
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", buffer.getvalue())

        bad_schema = tmp / "bad-schema.json"
        bad_schema.write_text(json.dumps({"periods": [{"label": "P1"}]}), encoding="utf-8")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = fsa.main([str(bad_schema)])
        self.assertEqual(code, 2)
        self.assertIn("missing required field", buffer.getvalue())


if __name__ == "__main__":
    unittest.main()
