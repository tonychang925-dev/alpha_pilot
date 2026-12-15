"""Stage-5b supply real-database reads (5432 SELECT-only, zero writes).

Gated by STAGE5B_SUPPLY_REAL_DB=1; the M03 full computation (about 206s
measured) is separately gated by STAGE5B_SUPPLY_M03_REAL_DB=1 so it is
never rerun casually.  Assertions are structural and date-exact: measured
counts belong in the delivery report, not as frozen expectations over a
CURRENT_READ source that can drift.
"""

from __future__ import annotations

import os
import unittest

from runtime import e2e_stage5b_supply as supply
from runtime.e2e_stage5a_m03 import (
    STAGE5B_M03_SPEC, m03_attribution_problems, m03_context, m03_save_request,
)

REAL = os.environ.get("STAGE5B_SUPPLY_REAL_DB") == "1"
REAL_M03 = os.environ.get("STAGE5B_SUPPLY_M03_REAL_DB") == "1"


@unittest.skipUnless(REAL, "STAGE5B_SUPPLY_REAL_DB=1 required")
class Stage5bSupplyRealDbTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m01 = supply.stage5b_m01()

    def test_m02_composite_zero_write(self):
        output = supply.run_stage5b_m02_composite(
            self.m01, run_id="stage5b-supply-real-db")
        self.assertIsNotNone(output.composite)
        self.assertEqual(output.save_status.value, "NOT_ATTEMPTED")
        self.assertEqual(output.composite.trade_date, supply.TRADE_DATE)
        self.assertEqual(output.composite.cutoff_at, supply.CUTOFF_AT)
        self.assertEqual(len(output.composite.e01.f01_fields), 63)
        self.assertGreater(output.composite.e02.known_count, 0)
        request = supply.build_stage5b_m02_save_request(
            output.composite, run_id="stage5b-supply-real-db",
            correlation_id="stage5b-supply-real-db")
        self.assertEqual(request.artifact_kind, "MARKET_ENVIRONMENT_COMPOSITE")
        self.assertEqual(request.context.purpose, supply.PURPOSE)
        self.assertTrue(request.natural_version_key.startswith("m02-20261207-"))

    def test_df07_default_no_table_keeps_sse_main_unknown(self):
        window = supply.read_stage5b_df07_window(self.m01)
        self.assertEqual(window.status, "COMPLETE")
        self.assertIsNone(window.board_code_table_ref)
        self.assertEqual(window.snapshots[0].trade_date, supply.TRADE_DATE)
        self.assertGreaterEqual(len(window.snapshots), 7)
        main = [r for r in window.snapshots[0].rows
                if r.stock_id[:3] in ("600", "601", "603", "605")
                and r.stock_id.endswith(".SH")]
        self.assertTrue(main)
        self.assertTrue(all(r.board is None and r.status == "UNKNOWN"
                            for r in main))
        self.assertEqual(len(window.facts), len(window.snapshots[0].rows))
        self.assertTrue(all(f.evidence_refs for f in window.facts))

    def test_df07_explicit_approved_table(self):
        # D2 approved (#15 7723940078) for stage-5b 2026-12-07 only.
        from runtime.e2e_stage5a_m11 import APPROVED_CODE_TABLE_ROWS, code_table_ref
        from source_adapters.market.m01_postgres import (
            BoardCodeTableBinding, BoardCodeTableEntry,
        )
        binding = BoardCodeTableBinding(code_table_ref(), tuple(
            BoardCodeTableEntry(r.exchange, r.suffix, r.prefix3, r.board.value,
                                r.effective_from, r.effective_to)
            for r in APPROVED_CODE_TABLE_ROWS))
        window = supply.read_stage5b_df07_window(self.m01,
                                                 board_code_table=binding)
        self.assertEqual(window.status, "COMPLETE")
        self.assertEqual(window.board_code_table_ref, binding.ref)
        main = [r for r in window.snapshots[0].rows
                if r.stock_id[:3] in ("600", "601", "603", "605")
                and r.stock_id.endswith(".SH")]
        self.assertTrue(all(r.board == "MAIN" for r in main))

    def test_stock_supply_legs_and_hashes(self):
        result = supply.read_stage5b_stock_supply(self.m01)
        self.assertGreater(len(result.daily.rows), 0)
        self.assertGreater(len(result.basic.rows), 0)
        self.assertGreater(len(result.moneyflow.rows), 0)
        for kind in ("calendar", "equity_daily", "equity_basic", "moneyflow",
                     "df07:2026-12-07"):
            self.assertEqual(len(result.source_hashes[kind]), 64)
        self.assertTrue(all(r.trade_date == supply.TRADE_DATE
                            for r in result.daily.rows))


@unittest.skipUnless(REAL_M03, "STAGE5B_SUPPLY_M03_REAL_DB=1 required")
class Stage5bM03RealDbTest(unittest.TestCase):
    def test_m03_20261207_once(self):
        computation = supply.compute_stage5b_m03(
            supply.stage5b_m01(),
            window_start=supply.M03_WINDOW_START)
        summary = computation.summary
        self.assertEqual(summary["trade_date"], "2026-12-07")
        self.assertEqual(summary["index_objects"], 1)
        self.assertGreater(summary["sse_equity_objects"], 0)
        self.assertGreater(summary["universe_count"],
                           summary["sse_equity_objects"])
        context = m03_context(run_id="stage5b-supply-m03",
                              correlation_id="stage5b-supply-m03",
                              spec=STAGE5B_M03_SPEC)
        for payload in (computation.results[0], computation.results[-1]):
            request = m03_save_request(payload, context)
            self.assertEqual(m03_attribution_problems(
                request, payload, payload.content_digest), [])
            self.assertFalse(any("NOT_CONNECTED" in x for x in
                                 request.limitations_and_open_disclosures))


if __name__ == "__main__":
    unittest.main()
