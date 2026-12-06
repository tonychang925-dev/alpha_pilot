from __future__ import annotations

import json
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from core.contracts.m02 import (
    CompositeStatus,
    FieldStatus,
    InputQuality,
    MarketEnvironmentRequest,
    PublishEligibility,
    ResultUsage,
    SaveStatus,
    SubResultStatus,
)
from engines.market_state_engine.m02_market_env import (
    compute_content_digest,
    run_market_environment,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter, psycopg2_connection_factory


RUN_REAL = os.environ.get("M02_REAL_DB") == "1"
DB_DSN = os.environ.get("M02_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432")
PURPOSE = "M02_MARKET_ENV"
DAY = date(2026, 12, 3)
TZ_SHANGHAI = timezone(timedelta(hours=8))
# End-of-day cutoff in +08:00 (2026-12-03 23:59:59+08:00 -> 2026-12-03T15:59:59Z)
CUTOFF_EOD = datetime(2026, 12, 3, 23, 59, 59, tzinfo=TZ_SHANGHAI)


@unittest.skipUnless(RUN_REAL, "set M02_REAL_DB=1 for SELECT-only real DB acceptance")
class M02RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE},
        )
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls):
        print("M02_REAL_ACTUAL=" + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str))

    def test_t_m02_00_strict_pit_fail_closed_and_unauth_rejection(self):
        # Strict PIT default must fail-closed on M01 81c3d3e CURRENT_READ / PIT_REJECTED
        req = MarketEnvironmentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            index_ids=("1:000001",),
            purpose=PURPOSE,
            run_id="m02-real-pit-run-1",
        )
        out = run_market_environment(req, m01=self.adapter, m12=None)
        self.assertIsNotNone(out.composite)
        self.assertIsNone(out.audit_record)
        comp = out.composite
        self.assertEqual(CompositeStatus.UNKNOWN, comp.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, comp.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, comp.result_usage)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
        self.assertEqual(SubResultStatus.UNKNOWN, comp.e01.status)
        self.assertEqual(SubResultStatus.UNKNOWN, comp.e02.status)
        self.assertEqual(SubResultStatus.UNKNOWN, comp.e05.status)
        self.assertEqual(SubResultStatus.UNKNOWN, comp.e08.status)
        self.assertTrue(any(d.code == "M02_ALL_CORE_UNAVAILABLE" for d in comp.diagnostics))
        self.assertEqual(6, len(comp.deferred_gaps))
        self.assertEqual(comp.content_digest, compute_content_digest(comp))

        # Unauthorized strict_pit=False (allow_current_read=False) must short-circuit
        unauth_req = MarketEnvironmentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            index_ids=("1:000001",),
            strict_pit=False,
            purpose=PURPOSE,
            run_id="m02-real-unauth-run-1",
        )
        unauth_out = run_market_environment(unauth_req, m01=self.adapter, m12=None, allow_current_read=False)
        self.assertIsNone(unauth_out.composite)
        self.assertIsNotNone(unauth_out.audit_record)
        self.assertEqual("M02_CURRENT_READ_NOT_AUTHORIZED", unauth_out.audit_record.failure_code)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, unauth_out.save_status)

        self.actual["t_m02_00"] = {
            "composite_status": comp.composite_status.value,
            "publish_eligibility": comp.publish_eligibility.value,
            "result_usage": comp.result_usage.value,
            "content_digest": comp.content_digest,
        }

    def test_t_m02_01_to_05_phase1a_current_read_real_db(self):
        # Owner-authorized Phase 1A CURRENT_READ restricted path (PR #16 comments 7455908713 & 7455991956)
        req1 = MarketEnvironmentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            index_ids=("1:000001",),
            strict_pit=False,
            purpose=PURPOSE,
            run_id="m02-real-run-1",
        )
        out1 = run_market_environment(req1, m01=self.adapter, m12=None, allow_current_read=True)
        self.assertIsNotNone(out1.composite)
        self.assertIsNone(out1.audit_record)
        comp = out1.composite

        # T-M02-01: E01 F-01 9 fields on 2026-12-03
        e01 = comp.e01
        self.assertEqual(9, len(e01.f01_fields))
        f01 = {f.field_name: f for f in e01.f01_fields}
        self.assertEqual(Decimal("3657.994"), f01["open"].value.quantize(Decimal("0.001")))
        self.assertEqual(Decimal("3673.763"), f01["high"].value.quantize(Decimal("0.001")))
        self.assertEqual(Decimal("3649.466"), f01["low"].value.quantize(Decimal("0.001")))
        self.assertEqual(Decimal("3664.021"), f01["close"].value.quantize(Decimal("0.001")))
        for name in ("open", "high", "low", "close"):
            self.assertEqual(FieldStatus.VALID, f01[name].status)
            self.assertEqual("index-point", f01[name].unit)
        self.assertIsNotNone(f01["volume_raw"].value)
        self.assertEqual(FieldStatus.VALID, f01["volume_raw"].status)
        self.assertEqual("UNKNOWN", f01["volume_raw"].unit)
        self.assertEqual("VOLUME_UNIT_UNKNOWN", f01["volume_raw"].reason)
        for name in ("pre_close", "pct_chg", "amount_yuan"):
            self.assertIsNone(f01[name].value)
            self.assertEqual(FieldStatus.BLOCKED, f01[name].status)
        self.assertIsNone(f01["ma20_position"].value)
        self.assertEqual(FieldStatus.BLOCKED, f01["ma20_position"].status)
        self.assertEqual(SubResultStatus.PARTIAL, e01.status)
        self.assertEqual(InputQuality.PARTIAL, e01.input_quality)

        # T-M02-02: E02 & E05 shared compute_breadth on 2026-12-03
        e02 = comp.e02
        e05 = comp.e05
        self.assertFalse(e02.scope_complete)
        self.assertFalse(e05.scope_complete)
        self.assertEqual(e02.shared_breadth_snapshot_id, e05.shared_breadth_snapshot_id)
        self.assertEqual(5576, e02.total_count)
        self.assertEqual(3534, e02.advance_count)
        self.assertEqual(1866, e02.decline_count)
        self.assertEqual(176, e02.flat_count)
        self.assertEqual(0, e02.unknown_count)
        self.assertEqual(117, e05.big_loss_count)
        self.assertIsNone(e05.loss_effect_ratio)
        self.assertEqual(FieldStatus.BLOCKED, e05.loss_effect_ratio_status)
        self.assertEqual(SubResultStatus.PARTIAL, e02.status)
        self.assertEqual(SubResultStatus.PARTIAL, e05.status)

        # T-M02-03: E08 Tushare moneyflow & F10 retired
        e08 = comp.e08
        self.assertFalse(e08.scope_complete)
        self.assertIsNone(e08.tushare_scope_missing_stock_count)
        self.assertEqual(FieldStatus.SOURCE_RETIRED, e08.f10_status)
        self.assertEqual(FieldStatus.BLOCKED, e08.index_turnover_status)
        self.assertEqual(FieldStatus.BLOCKED, e08.stock_agg_turnover_status)
        self.assertEqual(FieldStatus.NOT_EVALUABLE, e08.capital_confluence_status)
        self.assertGreater(e08.tushare_valid_stock_count, 0)
        self.assertIsNotNone(e08.tushare_large_net_total_yuan)
        self.assertIsNotNone(e08.tushare_available_at_min)
        self.assertIsNotNone(e08.tushare_available_at_max)
        self.assertEqual(SubResultStatus.PARTIAL, e08.status)

        # Verify 3-counter partition == len(read_moneyflow.rows)
        mf_source = [s for s in comp.provenance.input_sources if s.capability_id == "M02.E08.TUSHARE_FLOW"][0]
        self.assertEqual(
            mf_source.row_count,
            e08.tushare_valid_stock_count
            + e08.tushare_missing_stock_count
            + e08.tushare_excluded_post_cutoff_count,
        )

        # T-M02-04: Composite status & 6 deferred gaps
        self.assertEqual(CompositeStatus.PARTIAL, comp.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, comp.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, comp.result_usage)
        self.assertEqual(6, len(comp.deferred_gaps))
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out1.save_status)

        # T-M02-05: Deterministic rerun with different run_id
        req2 = MarketEnvironmentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            index_ids=("1:000001",),
            strict_pit=False,
            purpose=PURPOSE,
            run_id="m02-real-run-2",
        )
        out2 = run_market_environment(req2, m01=self.adapter, m12=None, allow_current_read=True)
        self.assertIsNotNone(out2.composite)
        self.assertEqual(out1.composite.content_digest, out2.composite.content_digest)
        self.assertEqual(out2.composite.content_digest, compute_content_digest(out2.composite))

        self.actual["t_m02_phase1a"] = {
            "composite_status": comp.composite_status.value,
            "publish_eligibility": comp.publish_eligibility.value,
            "result_usage": comp.result_usage.value,
            "e01_close": str(f01["close"].value),
            "e02_total": e02.total_count,
            "e02_adv_dec_flat": [e02.advance_count, e02.decline_count, e02.flat_count],
            "e05_big_loss_count": e05.big_loss_count,
            "e08_valid": e08.tushare_valid_stock_count,
            "e08_missing": e08.tushare_missing_stock_count,
            "e08_excluded": e08.tushare_excluded_post_cutoff_count,
            "e08_net_yuan": str(e08.tushare_large_net_total_yuan),
            "e08_source_versions": list(e08.tushare_source_versions),
            "e08_avail_min": str(e08.tushare_available_at_min),
            "e08_avail_max": str(e08.tushare_available_at_max),
            "content_digest": comp.content_digest,
        }


if __name__ == "__main__":
    unittest.main()
