"""Real-database SELECT-only integration acceptance tests for M03 Contract v0.1.6.

Strictly uses 2026-12-03 acceptance day and historical dates <= 2026-12-03.
2026-12-04 data is strictly forbidden and never queried.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import os
import unittest

from core.contracts.m03 import (
    CompositeStatus,
    FieldStatus,
    InputQuality,
    M03AnalysisRequest,
    M03TargetSpec,
    ObjectType,
    PublishEligibility,
    ResultUsage,
    SaveStatus,
    SubResultStatus,
)
from engines.market_state_engine.m03_kline_pattern import (
    compute_content_digest,
    normalize_decimal,
    run_kline_analysis,
)
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)

RUN_REAL = os.environ.get("M03_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M03_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
PURPOSE = "M03_KLINE_ANALYSIS"
DAY = date(2026, 12, 3)
CLOSED_DAY = date(2026, 11, 29)  # Confirmed Sunday strictly <= 2026-12-03
TZ_SHANGHAI = timezone(timedelta(hours=8))
CUTOFF_EOD = datetime(2026, 12, 3, 23, 59, 59, tzinfo=TZ_SHANGHAI)


@unittest.skipUnless(
    RUN_REAL, "set M03_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M03RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE},
        )
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls):
        print(
            "M03_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    def test_t_m03_01_sse_equity_10d_and_120d_full_window_real_db(self):
        # 1. 10-open-day window (2026-11-20..2026-12-03): MA5/MA10 valid, MA20..120 NOT_EVALUABLE
        target = M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE")
        req_10d = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 11, 20),
            cutoff_at=CUTOFF_EOD,
            targets=(target,),
            purpose=PURPOSE,
            run_id="m03-real-10d-1",
            strict_pit=False,
        )
        batch_10d = run_kline_analysis(req_10d, m01=self.adapter, m12=None)
        self.assertEqual(1, len(batch_10d.results))
        out_10d = batch_10d.results[0]
        self.assertIsNotNone(out_10d.result)
        self.assertIsNone(out_10d.audit_record)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_10d.save_status)
        res_10d = out_10d.result
        assert res_10d is not None

        self.assertEqual(CompositeStatus.PARTIAL, res_10d.composite_status)
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS, res_10d.publish_eligibility
        )
        self.assertEqual(ResultUsage.VALID_RESEARCH, res_10d.result_usage)
        self.assertEqual("QFQ@2026-12-03", res_10d.price_basis)
        self.assertEqual("CURRENT_READ", res_10d.provenance.read_semantics)
        self.assertEqual(InputQuality.OK, res_10d.rc03_1.input_quality)
        self.assertEqual(SubResultStatus.PARTIAL, res_10d.rc03_1.status)
        self.assertEqual(Decimal("1485"), res_10d.rc03_1.factual_metrics.close_value.value)
        ma_10d = dict(res_10d.rc03_1.factual_metrics.ma_values)
        self.assertEqual(FieldStatus.VALID, ma_10d[5].status)
        self.assertEqual(FieldStatus.VALID, ma_10d[10].status)
        for p in (20, 30, 60, 120):
            self.assertEqual(FieldStatus.NOT_EVALUABLE, ma_10d[p].status)
            self.assertEqual("WINDOW_INSUFFICIENT", ma_10d[p].reason)
        self.assertEqual(FieldStatus.VALID, res_10d.rc03_1.factual_metrics.rc5_below_ma10.status)
        self.assertEqual(
            Decimal("0.2387"), res_10d.rc03_2.factual_metrics.turnover_rate_pct.value
        )
        self.assertEqual(
            Decimal("0.5245"), res_10d.rc03_2.factual_metrics.turnover_rate_f_pct.value
        )
        self.assertEqual(
            FieldStatus.UNKNOWN, res_10d.rc03_2.factual_metrics.volume_ratio.status
        )
        self.assertIsNone(res_10d.rc03_2.factual_metrics.volume_ratio.value)
        self.assertEqual(res_10d.content_digest, compute_content_digest(res_10d))

        # 2. 122-open-day window (2026-06-08..2026-12-03): all 6 MAs valid, still PARTIAL due to TBD
        req_120d = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 6, 8),
            cutoff_at=CUTOFF_EOD,
            targets=(target,),
            purpose=PURPOSE,
            run_id="m03-real-120d-1",
            strict_pit=False,
        )
        batch_120d = run_kline_analysis(req_120d, m01=self.adapter, m12=None)
        res_120d = batch_120d.results[0].result
        assert res_120d is not None
        self.assertEqual(CompositeStatus.PARTIAL, res_120d.composite_status)
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS, res_120d.publish_eligibility
        )
        self.assertEqual(InputQuality.OK, res_120d.rc03_1.input_quality)
        ma_120d = dict(res_120d.rc03_1.factual_metrics.ma_values)
        for p in (5, 10, 20, 30, 60, 120):
            self.assertEqual(FieldStatus.VALID, ma_120d[p].status)
            self.assertIsNotNone(ma_120d[p].value)
        # 5-day and 10-day MAs must match between 10d and 120d runs
        self.assertEqual(ma_10d[5].value, ma_120d[5].value)
        self.assertEqual(ma_10d[10].value, ma_120d[10].value)

        # Deterministic rerun with different run_id produces identical digest
        req_120d_rerun = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 6, 8),
            cutoff_at=CUTOFF_EOD,
            targets=(target,),
            purpose=PURPOSE,
            run_id="m03-real-120d-2",
            strict_pit=False,
        )
        res_120d_2 = run_kline_analysis(req_120d_rerun, m01=self.adapter, m12=None).results[0].result
        assert res_120d_2 is not None
        self.assertEqual(res_120d.content_digest, res_120d_2.content_digest)

        self.actual["t_m03_01_600519SH"] = {
            "close_qfq": normalize_decimal(res_120d.rc03_1.factual_metrics.close_value.value),
            "ma_values": {
                str(p): normalize_decimal(ma_120d[p].value) for p in (5, 10, 20, 30, 60, 120)
            },
            "rc5_below_ma10": res_120d.rc03_1.factual_metrics.rc5_below_ma10.value,
            "turnover_rate_pct": normalize_decimal(
                res_120d.rc03_2.factual_metrics.turnover_rate_pct.value
            ),
            "turnover_rate_f_pct": normalize_decimal(
                res_120d.rc03_2.factual_metrics.turnover_rate_f_pct.value
            ),
            "volume_ratio_status": res_120d.rc03_2.factual_metrics.volume_ratio.status.value,
            "content_digest_120d": res_120d.content_digest,
        }

    def test_t_m03_02_sse_market_index_1_000001_real_db(self):
        target = M03TargetSpec("1:000001", ObjectType.MARKET_INDEX, "SSE")
        req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 6, 8),
            cutoff_at=CUTOFF_EOD,
            targets=(target,),
            purpose=PURPOSE,
            run_id="m03-real-idx-1",
            strict_pit=False,
        )
        out = run_kline_analysis(req, m01=self.adapter, m12=None).results[0]
        res = out.result
        assert res is not None
        self.assertEqual(CompositeStatus.PARTIAL, res.composite_status)
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS, res.publish_eligibility
        )
        self.assertEqual(ResultUsage.VALID_RESEARCH, res.result_usage)
        self.assertEqual("RAW", res.price_basis)
        self.assertEqual(
            "3664.021",
            normalize_decimal(res.rc03_1.factual_metrics.close_value.value),
        )
        ma_map = dict(res.rc03_1.factual_metrics.ma_values)
        for p in (5, 10, 20, 30, 60, 120):
            self.assertEqual(FieldStatus.VALID, ma_map[p].status)
        self.assertEqual(
            FieldStatus.VALID, res.rc03_1.factual_metrics.index_period_return.status
        )
        self.assertEqual(
            FieldStatus.NOT_APPLICABLE, res.rc03_1.factual_metrics.rc5_below_ma10.status
        )
        self.assertEqual(
            FieldStatus.BLOCKED, res.rc03_2.factual_metrics.amount_yuan.status
        )
        self.assertEqual("UNKNOWN", res.rc03_2.volume_unit)
        self.assertEqual(
            FieldStatus.NOT_APPLICABLE,
            res.rc03_2.factual_metrics.turnover_rate_pct.status,
        )
        self.assertEqual(
            FieldStatus.NOT_APPLICABLE,
            res.rc03_2.factual_metrics.turnover_rate_f_pct.status,
        )
        self.assertEqual(res.content_digest, compute_content_digest(res))

        self.actual["t_m03_02_1_000001"] = {
            "close": normalize_decimal(res.rc03_1.factual_metrics.close_value.value),
            "ma20": normalize_decimal(ma_map[20].value),
            "index_period_return": normalize_decimal(
                res.rc03_1.factual_metrics.index_period_return.value
            ),
            "content_digest": res.content_digest,
        }

    def test_t_m03_03_strict_pit_non_sse_closed_day_and_dev_m03_02_real_db(self):
        # 1. Strict PIT fail-closed against real PostgresM01Adapter
        pit_req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 11, 20),
            cutoff_at=CUTOFF_EOD,
            targets=(
                M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE"),
                M03TargetSpec("1:000001", ObjectType.MARKET_INDEX, "SSE"),
            ),
            purpose=PURPOSE,
            run_id="m03-real-pit-1",
            strict_pit=True,
        )
        pit_batch = run_kline_analysis(pit_req, m01=self.adapter, m12=None)
        for item in pit_batch.results:
            assert item.result is not None
            self.assertEqual(CompositeStatus.UNKNOWN, item.result.composite_status)
            self.assertEqual(PublishEligibility.WITHHELD, item.result.publish_eligibility)
            self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, item.result.result_usage)
            self.assertEqual("PIT_REJECTED", item.result.provenance.read_semantics)
            self.assertTrue(
                any(d.code == "UNKNOWN_KNOWN_AT" for d in item.result.diagnostics)
            )

        # 2. Mixed batch isolation: SSE equity + SSE index + SZSE equity + THEME_INDEX
        mix_req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 11, 20),
            cutoff_at=CUTOFF_EOD,
            targets=(
                M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE"),
                M03TargetSpec("000001.SZ", ObjectType.EQUITY, "SZSE"),
                M03TargetSpec("1:000001", ObjectType.MARKET_INDEX, "SSE"),
                M03TargetSpec("THEME:AI", ObjectType.THEME_INDEX, "SSE"),
            ),
            purpose=PURPOSE,
            run_id="m03-real-mix-1",
            strict_pit=False,
        )
        mix_batch = run_kline_analysis(mix_req, m01=self.adapter, m12=None)
        by_id = {r.object_id: r.result for r in mix_batch.results}
        self.assertEqual(CompositeStatus.PARTIAL, by_id["600519.SH"].composite_status)
        self.assertEqual(CompositeStatus.BLOCKED, by_id["000001.SZ"].composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, by_id["000001.SZ"].publish_eligibility)
        self.assertEqual(CompositeStatus.PARTIAL, by_id["1:000001"].composite_status)
        self.assertEqual(CompositeStatus.NOT_EVALUABLE, by_id["THEME:AI"].composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, by_id["THEME:AI"].publish_eligibility)

        # 3. Real SSE closed day (2026-11-29 Sunday <= 2026-12-03) -> NOT_EVALUABLE
        closed_req = M03AnalysisRequest(
            analysis_date=CLOSED_DAY,
            window_start=CLOSED_DAY,
            cutoff_at=datetime(2026, 11, 29, 23, 59, 59, tzinfo=TZ_SHANGHAI),
            targets=(M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE"),),
            purpose=PURPOSE,
            run_id="m03-real-closed-1",
        )
        closed_res = run_kline_analysis(closed_req, m01=self.adapter, m12=None).results[0].result
        assert closed_res is not None
        self.assertEqual(CompositeStatus.NOT_EVALUABLE, closed_res.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, closed_res.publish_eligibility)
        self.assertTrue(any(d.code == "M03_MARKET_CLOSED" for d in closed_res.diagnostics))

        # 4. DEV-M03-02: missing window_start fails closed immediately without inventing default
        no_start_req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=None,
            cutoff_at=CUTOFF_EOD,
            targets=(M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE"),),
            purpose=PURPOSE,
            run_id="m03-real-nostart-1",
        )
        no_start_out = run_kline_analysis(no_start_req, m01=self.adapter, m12=None).results[0]
        self.assertIsNone(no_start_out.result)
        self.assertIsNotNone(no_start_out.audit_record)
        assert no_start_out.audit_record is not None
        self.assertEqual("M03_WINDOW_START_REQUIRED", no_start_out.audit_record.failure_code)
        self.assertEqual(PublishEligibility.WITHHELD, no_start_out.audit_record.publish_eligibility)


if __name__ == "__main__":
    unittest.main()
