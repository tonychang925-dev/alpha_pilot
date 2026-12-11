"""M11 SELECT-only real-data acceptance at the frozen 2026-12-03 anchor."""

from __future__ import annotations

from datetime import date
import os
import unittest

from core.contracts.m05 import ArtifactStatus
from source_adapters.market.m01_postgres import PostgresM01Adapter, psycopg2_connection_factory
from source_adapters.market.m11_m01_bridge import M11M01Bridge


RUN_REAL = os.environ.get("M11_REAL_DB") == "1"
DB_DSN = os.environ.get("M11_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432")
DAY = date(2026, 12, 3)
PURPOSE = "M11_STRONG_STOCK_RESEARCH"


@unittest.skipUnless(RUN_REAL, "set M11_REAL_DB=1 for SELECT-only real DB acceptance")
class M11RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        m01 = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN), allowed_all_purposes={PURPOSE}
        )
        cls.bridge = M11M01Bridge(m01)

    def test_t_m11_01_calendar_is_real_current_read(self):
        calendar = self.bridge.read_calendar(exchange="SSE", trade_date=DAY, purpose=PURPOSE)
        self.assertEqual(ArtifactStatus.COMPLETE, calendar.read_status)
        self.assertTrue(calendar.is_open)
        self.assertEqual("CURRENT_READ", calendar.read_semantics)
        self.assertEqual(DAY, calendar.trade_date)

    def test_t_m11_02_real_baseline_df07_is_fail_closed(self):
        batch = self.bridge.read_stock_admission_facts(
            trade_date=DAY, stock_ids=("600519.SH",), purpose=PURPOSE
        )
        # H2: echo-clean batch is PARTIAL (DF-07 is a per-stock BLOCKED fact,
        # not a batch BLOCKED echo failure); proven facts are retained.
        self.assertEqual(ArtifactStatus.PARTIAL, batch.read_status)
        self.assertIn("M11_M01_DF07_BLOCKED", [d.code for d in batch.diagnostics])
        self.assertNotIn("M11_M01_ECHO_MISMATCH_BLOCKED", [d.code for d in batch.diagnostics])
        self.assertFalse(batch.market_df07_available)
        self.assertEqual(1, len(batch.stock_facts))
        fact = batch.stock_facts[0]
        self.assertEqual(ArtifactStatus.BLOCKED, fact.df07_limit_status)
        self.assertIsNone(fact.is_limit_up_t)
        self.assertIsNone(fact.is_limit_up_t_minus_1)
        self.assertIsNone(fact.streak_days)
        self.assertIsNotNone(fact.unadjusted_close_price)
        # The baseline does not evidence historical board/ST authority either.
        self.assertEqual(ArtifactStatus.UNKNOWN, fact.security_attr_status)
        self.assertIsNone(fact.board)
        self.assertIsNone(fact.is_st)


if __name__ == "__main__":
    unittest.main()
