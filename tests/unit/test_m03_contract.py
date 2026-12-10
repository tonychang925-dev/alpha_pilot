"""Pure-function unit tests for M03 Contract v0.1.6 (zero mocks, zero stubs, zero port doubles)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone, tzinfo
import decimal
from decimal import Decimal
import unittest

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from core.contracts.m03 import (
    CAPABILITY_RC03_1,
    CAPABILITY_RC03_1_E01_MA20_CANDIDATE,
    CAPABILITY_RC03_2,
    CAPABILITY_RC03_3,
    CAPABILITY_RC03_4,
    CAPABILITY_RC03_5,
    DEFAULT_CONTRACT_VERSION,
    DRAFT_CONTRACT_VERSION,
    INPUT_CAP_CALENDAR,
    INPUT_CAP_EQUITY_ADJ_FACTOR,
    INPUT_CAP_EQUITY_BASIC,
    INPUT_CAP_EQUITY_DAILY,
    INPUT_CAP_INDEX_DAILY,
    PHASE1A_STANDARD_DEFERRED_GAPS,
    CapabilityStatusEntry,
    CompositeStatus,
    DeferredGapRecord,
    FieldStatus,
    GateCategory,
    HandoverReceipt,
    InputQuality,
    M03AnalysisRequest,
    M03ObjectInputBundle,
    M03ParameterSet,
    M03TargetSpec,
    MetricValue,
    ObjectType,
    ObjectWindowCheck,
    PublishEligibility,
    ResultUsage,
    SaveStatus,
    SubResultStatus,
)
from engines.market_state_engine.m03_kline_pattern import (
    apply_handover_receipt,
    canonical_digest_preimage,
    compute_content_digest,
    compute_index_adjacent_return,
    compute_qfq_series,
    compute_sma,
    evaluate_batch_from_inputs,
    evaluate_calendar_gate,
    evaluate_e01_ma20_candidate,
    evaluate_object_from_inputs,
    evaluate_sub_result_status,
    normalize_decimal,
    synthesize_status,
    validate_request,
)
from source_adapters.market.m01_postgres import (
    AdjustmentFactorRow,
    CalendarRow,
    EquityBasicRow,
    EquityDailyRow,
    IndexDailyRow,
)

TZ_SHANGHAI = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
CUTOFF_SH = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)

# Contract §4.3 draft golden vector (M03-v0.1.6-DRAFT)
GOLDEN_DRAFT_BYTES = 10510
GOLDEN_DRAFT_SHA256 = (
    "4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399"
)

# Recomputed frozen golden vector per Contract §4.2.1 (M03-v0.1.6)
GOLDEN_FROZEN_BYTES = 10504
GOLDEN_FROZEN_SHA256 = (
    "a5721f2864080cdcbe8572a882ac59b016dc397cbc67e57b8f5e662dbde7ec31"
)


class _NullOffsetTz(tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NULL_OFFSET"


def _make_u_m03_01_fixture(
    *, contract_version: str = DRAFT_CONTRACT_VERSION, strict_pit: bool = False
) -> tuple[M03AnalysisRequest, M03ObjectInputBundle]:
    start = date(2026, 11, 20)
    end = DAY
    all_dates = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    closed = {
        date(2026, 11, 21),
        date(2026, 11, 22),
        date(2026, 11, 28),
        date(2026, 11, 29),
    }
    open_dates = [d for d in all_dates if d not in closed]

    cal_rows = tuple(
        CalendarRow("SSE", d, d not in closed, None, None, None) for d in all_dates
    )
    closes = [
        Decimal(x) for x in (220, 224, 228, 232, 236, 120, 118, 116, 114, 112)
    ]
    factors = [Decimal("10")] * 5 + [Decimal("20")] * 5

    eq_rows = tuple(
        EquityDailyRow(
            "600519.SH",
            d,
            None,
            c,
            c,
            c,
            c,
            c,
            Decimal("0"),
            Decimal("20000"),
            Decimal("224000000"),
            "tushare",
            None,
            None,
        )
        for d, c in zip(open_dates, closes)
    )
    adj_rows = tuple(
        AdjustmentFactorRow("600519.SH", d, f) for d, f in zip(open_dates, factors)
    )
    basic_rows = tuple(
        EquityBasicRow(
            "600519.SH",
            d,
            Decimal("0.42"),
            Decimal("0.85"),
            None if d == end else Decimal("1.0"),
            Decimal("100000"),
            "tushare.daily_basic",
            None,
            None,
        )
        for d in open_dates
    )
    target = M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE")
    req = M03AnalysisRequest(
        analysis_date=end,
        window_start=start,
        cutoff_at=CUTOFF_SH,
        targets=(target,),
        purpose="M03_KLINE_ANALYSIS",
        run_id="u-m03-01",
        strict_pit=strict_pit,
        parameter_set=M03ParameterSet(),
        input_snapshot_refs=(
            (INPUT_CAP_CALENDAR, "snap-cal-sse-20261203"),
            (INPUT_CAP_EQUITY_DAILY, "snap-eq-600519SH-20261203"),
            (INPUT_CAP_EQUITY_ADJ_FACTOR, "snap-adj-600519SH-20261203"),
            (INPUT_CAP_EQUITY_BASIC, "snap-basic-600519SH-20261203"),
        ),
        contract_version=contract_version,
    )
    bundle = M03ObjectInputBundle(
        target=target,
        calendar_result=ReadResult(cal_rows, "OK", "trade_calendar", Scope.ids("SSE")),
        equity_daily_result=ReadResult(
            eq_rows, "OK", "stock_daily_snapshot:tushare", Scope.ids("600519.SH")
        ),
        adj_factor_result=ReadResult(
            adj_rows,
            "OK",
            "stock_adj_factor_daily:tushare",
            Scope.ids("600519.SH"),
        ),
        equity_basic_result=ReadResult(
            basic_rows,
            "OK",
            "stock_daily_basic_snapshot:tushare.daily_basic",
            Scope.ids("600519.SH"),
        ),
    )
    return req, bundle


def _make_n_open_days_calendar(n_open: int, end_date: date = DAY) -> tuple[date, tuple[CalendarRow, ...], tuple[date, ...]]:
    """Build a valid weekday-open SSE calendar ending on end_date with exactly n_open open days."""
    dates_rev: list[date] = []
    open_rev: list[date] = []
    cur = end_date
    while len(open_rev) < n_open:
        dates_rev.append(cur)
        if cur.weekday() < 5:
            open_rev.append(cur)
        cur -= timedelta(days=1)
    all_dates = list(reversed(dates_rev))
    open_dates = tuple(reversed(open_rev))
    open_set = set(open_dates)
    rows = tuple(
        CalendarRow("SSE", d, d in open_set, None, None, None) for d in all_dates
    )
    return all_dates[0], rows, open_dates


class M03ContractPureFunctionTests(unittest.TestCase):
    def test_u_m03_01_golden_vector_draft_and_recomputed_frozen(self):
        # 1. Exact Contract §4.3 M03-v0.1.6-DRAFT golden vector (10510 bytes)
        req_draft, bundle = _make_u_m03_01_fixture(contract_version=DRAFT_CONTRACT_VERSION)
        out = evaluate_object_from_inputs(req_draft, bundle)
        self.assertIsNotNone(out.result)
        self.assertIsNone(out.audit_record)
        res = out.result
        assert res is not None

        self.assertEqual(CompositeStatus.PARTIAL, res.composite_status)
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS, res.digest_publish_eligibility
        )
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS, res.publish_eligibility
        )
        self.assertEqual(ResultUsage.VALID_RESEARCH, res.result_usage)

        self.assertEqual(SubResultStatus.PARTIAL, res.rc03_1.status)
        self.assertEqual(InputQuality.OK, res.rc03_1.input_quality)
        self.assertEqual("QFQ@2026-12-03", res.rc03_1.price_basis)
        self.assertEqual(Decimal("112"), res.rc03_1.factual_metrics.close_value.value)
        ma_map = dict(res.rc03_1.factual_metrics.ma_values)
        self.assertEqual(Decimal("116"), ma_map[5].value)
        self.assertEqual(FieldStatus.VALID, ma_map[5].status)
        self.assertEqual(Decimal("115"), ma_map[10].value)
        self.assertEqual(FieldStatus.VALID, ma_map[10].status)
        for p in (20, 30, 60, 120):
            self.assertIsNone(ma_map[p].value)
            self.assertEqual(FieldStatus.NOT_EVALUABLE, ma_map[p].status)
            self.assertEqual("WINDOW_INSUFFICIENT", ma_map[p].reason)
        self.assertIs(True, res.rc03_1.factual_metrics.rc5_below_ma10.value)
        self.assertEqual(FieldStatus.VALID, res.rc03_1.factual_metrics.rc5_below_ma10.status)

        self.assertEqual(SubResultStatus.PARTIAL, res.rc03_2.status)
        self.assertEqual(InputQuality.PARTIAL, res.rc03_2.input_quality)
        self.assertIsNone(res.rc03_2.factual_metrics.volume_ratio.value)
        self.assertEqual(FieldStatus.UNKNOWN, res.rc03_2.factual_metrics.volume_ratio.status)
        self.assertEqual(Decimal("0.42"), res.rc03_2.factual_metrics.turnover_rate_pct.value)
        self.assertEqual(Decimal("0.85"), res.rc03_2.factual_metrics.turnover_rate_f_pct.value)

        cal_ev = [e for e in res.rc03_1.completeness_evidences if e.capability_id == INPUT_CAP_CALENDAR][0]
        self.assertEqual(14, cal_ev.expected_key_count)
        self.assertEqual((), cal_ev.extra_keys)
        self.assertEqual((), cal_ev.missing_keys)

        preimage_draft = canonical_digest_preimage(res)
        self.assertEqual(GOLDEN_DRAFT_BYTES, len(preimage_draft))
        self.assertEqual(GOLDEN_DRAFT_SHA256, res.content_digest)
        self.assertEqual(GOLDEN_DRAFT_SHA256, compute_content_digest(res))

        # 2. Recomputed frozen golden vector (M03-v0.1.6 per Contract §4.2.1 & §4.3)
        req_frozen, _ = _make_u_m03_01_fixture(contract_version=DEFAULT_CONTRACT_VERSION)
        out_frozen = evaluate_object_from_inputs(req_frozen, bundle)
        assert out_frozen.result is not None
        preimage_frozen = canonical_digest_preimage(out_frozen.result)
        self.assertEqual(GOLDEN_FROZEN_BYTES, len(preimage_frozen))
        self.assertEqual(GOLDEN_FROZEN_SHA256, out_frozen.result.content_digest)
        self.assertEqual(GOLDEN_FROZEN_SHA256, compute_content_digest(out_frozen.result))

        # 3. Deterministic rerun with different run_id yields identical content_digest
        req_rerun = replace(req_frozen, run_id="different-run-id-999")
        out_rerun = evaluate_object_from_inputs(req_rerun, bundle)
        assert out_rerun.result is not None
        self.assertEqual(out_frozen.result.content_digest, out_rerun.result.content_digest)

    def test_u_m03_02_120_day_full_ma_never_claims_complete_while_tbd(self):
        start, cal_rows, open_dates = _make_n_open_days_calendar(120, DAY)
        eq_rows = tuple(
            EquityDailyRow(
                "600519.SH",
                d,
                None,
                Decimal(100 + k),
                Decimal(100 + k),
                Decimal(100 + k),
                Decimal(100 + k),
                Decimal(100 + k - 1),
                Decimal("0"),
                Decimal("10000"),
                Decimal("220000000"),
                "tushare",
                None,
                None,
            )
            for k, d in enumerate(open_dates, start=1)
        )
        adj_rows = tuple(
            AdjustmentFactorRow("600519.SH", d, Decimal("10")) for d in open_dates
        )
        basic_rows = tuple(
            EquityBasicRow(
                "600519.SH",
                d,
                Decimal("0.50"),
                Decimal("1.00"),
                Decimal("1.25"),
                Decimal("100000"),
                "tushare.daily_basic",
                None,
                None,
            )
            for d in open_dates
        )
        target = M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE")
        req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=start,
            cutoff_at=CUTOFF_SH,
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="u-m03-02",
        )
        bundle = M03ObjectInputBundle(
            target=target,
            calendar_result=ReadResult(cal_rows, "OK", "trade_calendar", Scope.ids("SSE")),
            equity_daily_result=ReadResult(eq_rows, "OK", "stock_daily_snapshot:tushare", Scope.ids("600519.SH")),
            adj_factor_result=ReadResult(adj_rows, "OK", "stock_adj_factor_daily:tushare", Scope.ids("600519.SH")),
            equity_basic_result=ReadResult(basic_rows, "OK", "stock_daily_basic_snapshot:tushare.daily_basic", Scope.ids("600519.SH")),
        )
        out = evaluate_object_from_inputs(req, bundle)
        res = out.result
        assert res is not None

        # Must remain PARTIAL because TBD F_opt fields are NOT_EVALUABLE (Rule 6)
        self.assertEqual(CompositeStatus.PARTIAL, res.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, res.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, res.result_usage)

        expected_ma = {
            5: "218",
            10: "215.5",
            20: "210.5",
            30: "205.5",
            60: "190.5",
            120: "160.5",
        }
        ma_map = dict(res.rc03_1.factual_metrics.ma_values)
        for period, exp_str in expected_ma.items():
            self.assertEqual(FieldStatus.VALID, ma_map[period].status)
            self.assertEqual(exp_str, normalize_decimal(ma_map[period].value))
        self.assertIs(False, res.rc03_1.factual_metrics.rc5_below_ma10.value)
        self.assertEqual(FieldStatus.VALID, res.rc03_1.factual_metrics.rc5_below_ma10.status)
        self.assertEqual(FieldStatus.NOT_EVALUABLE, res.rc03_1.factual_metrics.slope_metric.status)
        self.assertEqual(FieldStatus.NOT_EVALUABLE, res.rc03_1.factual_metrics.rs_metric.status)
        self.assertEqual(FieldStatus.NOT_EVALUABLE, res.rc03_2.factual_metrics.volume_relative_ma.status)
        self.assertEqual(FieldStatus.NOT_EVALUABLE, res.rc03_2.factual_metrics.high_volume_bar.status)

    def test_u_m03_03a_03b_synthesis_deferred_publishability(self):
        core_complete = (
            CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, SubResultStatus.COMPLETE),
            CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, SubResultStatus.COMPLETE),
        )
        # U-M03-03A: version-independent empty deferred -> PUBLISHABLE
        dec_a = synthesize_status(core_complete, deferred_gaps=(), enforce_phase1a_deferred=False)
        self.assertEqual(CompositeStatus.COMPLETE, dec_a.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE, dec_a.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, dec_a.result_usage)

        # U-M03-03B: Phase 1A required deferred -> PUBLISHABLE_WITH_LIMITS
        dec_b = synthesize_status(
            core_complete,
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
            enforce_phase1a_deferred=True,
        )
        self.assertEqual(CompositeStatus.COMPLETE, dec_b.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec_b.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, dec_b.result_usage)

    def test_u_m03_04a_04b_open9_scheme_a_and_index_identity_cross_check(self):
        # U-M03-04A: SZSE equity blocked
        for obj_id, exch in (
            ("000001.SZ", "SZSE"),
            ("000001.SZ", "SSE"),  # suffix mismatch cannot bypass
            ("430047.BJ", "BSE"),
            ("600519.SH", "SZSE"),  # exchange mismatch cannot bypass
        ):
            target = M03TargetSpec(obj_id, ObjectType.EQUITY, exch)
            req = M03AnalysisRequest(
                analysis_date=DAY,
                window_start=date(2026, 11, 20),
                cutoff_at=CUTOFF_SH,
                targets=(target,),
                purpose="M03_KLINE_ANALYSIS",
                run_id="u-m03-04a",
            )
            out = evaluate_object_from_inputs(req, M03ObjectInputBundle(target=target))
            res = out.result
            assert res is not None
            self.assertEqual(CompositeStatus.BLOCKED, res.composite_status)
            self.assertEqual(PublishEligibility.WITHHELD, res.publish_eligibility)
            self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, res.result_usage)
            self.assertTrue(any(d.code == "BLOCKED_SOURCE_PERMISSION" for d in res.diagnostics))

        # U-M03-04B: Market index spoofed exchange="SSE" blocked by three-way cross-check
        bad_idx = M03TargetSpec("NON_SSE:IDX_FIXTURE", ObjectType.MARKET_INDEX, "SSE")
        req_b = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=DAY,
            cutoff_at=CUTOFF_SH,
            targets=(bad_idx,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="u-m03-04b",
        )
        idx_row = IndexDailyRow(
            "NON_SSE:IDX_FIXTURE",
            "NON_SSE",
            "IDX_FIXTURE",
            DAY,
            None,
            Decimal("100"),
            Decimal("101"),
            Decimal("99"),
            Decimal("100"),
            None,
            None,
            Decimal("1000"),
            None,
            "akshare",
            None,
            None,
        )
        out_b = evaluate_object_from_inputs(
            req_b,
            M03ObjectInputBundle(
                target=bad_idx,
                index_daily_result=ReadResult(
                    (idx_row,), "PARTIAL", "index_daily_kline:akshare", Scope.ids("NON_SSE:IDX_FIXTURE")
                ),
            ),
        )
        assert out_b.result is not None
        self.assertEqual(CompositeStatus.BLOCKED, out_b.result.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_b.result.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, out_b.result.result_usage)
        diag_codes = {d.code for d in out_b.result.diagnostics}
        self.assertIn("BLOCKED_SOURCE_PERMISSION", diag_codes)
        self.assertIn("INDEX_MARKET_IDENTITY_NOT_SSE_OR_UNVERIFIED", diag_codes)

        # Unverified SSE-like index 1:000300 also blocked per OPEN-M03-IDX-ID
        unverified_idx = M03TargetSpec("1:000300", ObjectType.MARKET_INDEX, "SSE")
        out_u = evaluate_object_from_inputs(
            replace(req_b, targets=(unverified_idx,)),
            M03ObjectInputBundle(target=unverified_idx),
        )
        assert out_u.result is not None
        self.assertEqual(CompositeStatus.BLOCKED, out_u.result.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_u.result.publish_eligibility)

    def test_u_m03_05_strict_pit_fail_closed(self):
        req, bundle = _make_u_m03_01_fixture(strict_pit=True)
        pit_eq = ReadResult(
            (),
            "UNKNOWN",
            "stock_daily_snapshot:tushare",
            Scope.ids("600519.SH"),
            diagnostics=(Diagnostic("UNKNOWN_KNOWN_AT", "no known_at"),),
            read_semantics="PIT_REJECTED",
        )
        pit_adj = ReadResult(
            (),
            "UNKNOWN",
            "stock_adj_factor_daily:tushare",
            Scope.ids("600519.SH"),
            diagnostics=(Diagnostic("UNKNOWN_KNOWN_AT", "no known_at"),),
            read_semantics="PIT_REJECTED",
        )
        out = evaluate_object_from_inputs(
            req,
            replace(bundle, equity_daily_result=pit_eq, adj_factor_result=pit_adj),
        )
        res = out.result
        assert res is not None
        self.assertEqual(CompositeStatus.UNKNOWN, res.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, res.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, res.result_usage)
        self.assertEqual("PIT_REJECTED", res.provenance.read_semantics)
        self.assertTrue(any(d.code == "UNKNOWN_KNOWN_AT" for d in res.diagnostics))

    def test_u_m03_06a_06b_and_m03_s03_adj_factor_fail_closed_no_raw_fallback(self):
        req, bundle = _make_u_m03_01_fixture()

        # U-M03-06A: factor(T) == 0 -> ADJUSTMENT_FACTOR_NOT_POSITIVE
        assert bundle.adj_factor_result is not None
        bad_adj_rows = tuple(
            replace(r, factor=Decimal("0")) if r.trade_date == DAY else r
            for r in bundle.adj_factor_result.rows
        )
        out_a = evaluate_object_from_inputs(
            req,
            replace(
                bundle,
                adj_factor_result=replace(bundle.adj_factor_result, rows=bad_adj_rows),
            ),
        )
        assert out_a.result is not None
        self.assertEqual(CompositeStatus.UNKNOWN, out_a.result.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_a.result.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, out_a.result.result_usage)
        self.assertIsNone(out_a.result.rc03_1.factual_metrics.close_value.value)
        self.assertEqual(
            "ADJUSTMENT_FACTOR_NOT_POSITIVE",
            out_a.result.rc03_1.factual_metrics.close_value.reason,
        )
        self.assertTrue(
            any(d.code == "ADJUSTMENT_FACTOR_NOT_POSITIVE" for d in out_a.result.diagnostics)
        )

        # U-M03-06B: missing factor(T) -> ADJUSTMENT_INPUT_MISSING_OR_INVALID
        missing_t_rows = tuple(
            r for r in bundle.adj_factor_result.rows if r.trade_date != DAY
        )
        out_b = evaluate_object_from_inputs(
            req,
            replace(
                bundle,
                adj_factor_result=replace(bundle.adj_factor_result, rows=missing_t_rows),
            ),
        )
        assert out_b.result is not None
        self.assertEqual(CompositeStatus.UNKNOWN, out_b.result.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_b.result.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, out_b.result.result_usage)
        self.assertIsNone(out_b.result.rc03_1.factual_metrics.close_value.value)
        self.assertTrue(
            any(
                d.code == "ADJUSTMENT_INPUT_MISSING_OR_INVALID"
                for d in out_b.result.diagnostics
            )
        )

        # M03-S03: missing factor on an earlier traded day d < T -> still UNKNOWN, never raw fallback
        missing_earlier = tuple(bundle.adj_factor_result.rows[1:])
        out_c = evaluate_object_from_inputs(
            req,
            replace(
                bundle,
                adj_factor_result=replace(bundle.adj_factor_result, rows=missing_earlier),
            ),
        )
        assert out_c.result is not None
        self.assertEqual(CompositeStatus.UNKNOWN, out_c.result.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_c.result.publish_eligibility)
        self.assertIsNone(out_c.result.rc03_1.factual_metrics.close_value.value)

    def test_u_m03_07_market_index_anchor_and_b_field_blocking(self):
        start, cal_rows, open_dates = _make_n_open_days_calendar(20, DAY)
        idx_rows = []
        for idx, d in enumerate(open_dates):
            if idx < 19:
                o = h = l = c = Decimal("3600.000")
            else:
                o = Decimal("3657.994")
                h = Decimal("3673.763")
                l = Decimal("3649.466")
                c = Decimal("3664.021")
            idx_rows.append(
                IndexDailyRow(
                    "1:000001",
                    "1",
                    "000001",
                    d,
                    "上证指数",
                    o,
                    h,
                    l,
                    c,
                    None,
                    None,
                    Decimal("412345600"),
                    None,
                    "akshare",
                    None,
                    None,
                )
            )
        target = M03TargetSpec("1:000001", ObjectType.MARKET_INDEX, "SSE")
        req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=start,
            cutoff_at=CUTOFF_SH,
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="u-m03-07",
        )
        out = evaluate_object_from_inputs(
            req,
            M03ObjectInputBundle(
                target=target,
                calendar_result=ReadResult(cal_rows, "OK", "trade_calendar", Scope.ids("SSE")),
                index_daily_result=ReadResult(
                    tuple(idx_rows), "PARTIAL", "index_daily_kline:akshare", Scope.ids("1:000001")
                ),
            ),
        )
        res = out.result
        assert res is not None
        self.assertEqual(CompositeStatus.PARTIAL, res.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, res.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, res.result_usage)
        self.assertEqual("RAW", res.price_basis)
        ma_map = dict(res.rc03_1.factual_metrics.ma_values)
        self.assertEqual(FieldStatus.VALID, ma_map[20].status)
        self.assertEqual("3603.20105", normalize_decimal(ma_map[20].value))
        self.assertEqual(FieldStatus.BLOCKED, res.rc03_2.factual_metrics.amount_yuan.status)
        self.assertEqual("UNKNOWN", res.rc03_2.volume_unit)
        self.assertEqual(FieldStatus.NOT_APPLICABLE, res.rc03_2.factual_metrics.turnover_rate_pct.status)
        self.assertEqual(FieldStatus.NOT_APPLICABLE, res.rc03_2.factual_metrics.turnover_rate_f_pct.status)
        self.assertEqual(FieldStatus.NOT_APPLICABLE, res.rc03_2.factual_metrics.volume_ratio.status)
        self.assertEqual(FieldStatus.NOT_APPLICABLE, res.rc03_1.factual_metrics.rc5_below_ma10.status)

    def test_u_m03_08a_08b_08c_valid_zero_zero_denom_and_adjacent_k1_return(self):
        # U-M03-08A: valid zero
        z = compute_index_adjacent_return(Decimal("3664.021"), Decimal("3664.021"))
        self.assertEqual(FieldStatus.VALID, z.status)
        self.assertEqual("0", normalize_decimal(z.value))
        self.assertIsNone(z.reason)

        # U-M03-08B: zero denominator -> UNKNOWN, never "0"
        zd = compute_index_adjacent_return(Decimal("0"), Decimal("3664.021"))
        self.assertEqual(FieldStatus.UNKNOWN, zd.status)
        self.assertIsNone(zd.value)
        self.assertEqual("ZERO_OR_MISSING_DENOMINATOR", zd.reason)

        # U-M03-08C: 3-day window 100 -> 110 -> 121 binds strictly to k=1 -> 0.1 (not 0.21)
        start, cal_rows, open_dates = _make_n_open_days_calendar(3, DAY)
        idx_rows = tuple(
            IndexDailyRow(
                "1:000001",
                "1",
                "000001",
                d,
                "上证指数",
                c,
                c,
                c,
                c,
                None,
                None,
                Decimal("1000"),
                None,
                "akshare",
                None,
                None,
            )
            for d, c in zip(open_dates, (Decimal("100"), Decimal("110"), Decimal("121")))
        )
        target = M03TargetSpec("1:000001", ObjectType.MARKET_INDEX, "SSE")
        req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=start,
            cutoff_at=CUTOFF_SH,
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="u-m03-08c",
        )
        out = evaluate_object_from_inputs(
            req,
            M03ObjectInputBundle(
                target=target,
                calendar_result=ReadResult(cal_rows, "OK", "trade_calendar", Scope.ids("SSE")),
                index_daily_result=ReadResult(
                    idx_rows, "PARTIAL", "index_daily_kline:akshare", Scope.ids("1:000001")
                ),
            ),
        )
        assert out.result is not None
        ret = out.result.rc03_1.factual_metrics.index_period_return
        self.assertEqual(FieldStatus.VALID, ret.status)
        self.assertEqual("0.1", normalize_decimal(ret.value))
        self.assertIsNone(ret.reason)

    def test_u_m03_09_duplicate_key_conflict(self):
        req, bundle = _make_u_m03_01_fixture()
        assert bundle.equity_daily_result is not None
        dup_rows = bundle.equity_daily_result.rows + (bundle.equity_daily_result.rows[-1],)
        out = evaluate_object_from_inputs(
            req,
            replace(
                bundle,
                equity_daily_result=replace(bundle.equity_daily_result, rows=dup_rows),
            ),
        )
        res = out.result
        assert res is not None
        self.assertEqual(InputQuality.UNKNOWN, res.rc03_1.input_quality)
        self.assertEqual(CompositeStatus.UNKNOWN, res.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, res.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, res.result_usage)
        self.assertTrue(any(d.code == "CONFLICT_DUPLICATE_KEY" for d in res.diagnostics))
        eq_ev = [
            e
            for e in res.rc03_1.completeness_evidences
            if e.capability_id == INPUT_CAP_EQUITY_DAILY
        ][0]
        self.assertEqual(("600519.SH@2026-12-03",), eq_ev.duplicate_keys)

    def test_u_m03_10_theme_index_not_evaluable(self):
        target = M03TargetSpec("THEME:AI_COMPUTE", ObjectType.THEME_INDEX, "SSE")
        req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 11, 20),
            cutoff_at=CUTOFF_SH,
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="u-m03-10",
        )
        out = evaluate_object_from_inputs(req, M03ObjectInputBundle(target=target))
        res = out.result
        assert res is not None
        self.assertEqual(CompositeStatus.NOT_EVALUABLE, res.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, res.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, res.result_usage)
        self.assertTrue(any(d.code == "M03_THEME_SERIES_UNAVAILABLE" for d in res.diagnostics))

    def test_u_m03_11_sse_closed_day_preserves_calendar_evidence(self):
        closed_day = date(2026, 12, 5)
        target = M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE")
        req = M03AnalysisRequest(
            analysis_date=closed_day,
            window_start=closed_day,
            cutoff_at=datetime(2026, 12, 5, 16, 0, 0, tzinfo=TZ_SHANGHAI),
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="u-m03-11",
        )
        cal_res = ReadResult(
            (CalendarRow("SSE", closed_day, False, date(2026, 12, 4), date(2026, 12, 7), None),),
            "OK",
            "trade_calendar",
            Scope.ids("SSE"),
        )
        out = evaluate_object_from_inputs(
            req, M03ObjectInputBundle(target=target, calendar_result=cal_res)
        )
        res = out.result
        assert res is not None
        self.assertEqual(CompositeStatus.NOT_EVALUABLE, res.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, res.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, res.result_usage)
        self.assertTrue(any(d.code == "M03_MARKET_CLOSED" for d in res.diagnostics))
        cal_ev = res.rc03_1.completeness_evidences[0]
        self.assertEqual(("SSE@2026-12-05",), cal_ev.unique_returned_keys)

    def test_u_m03_12_hfq_and_equity_raw_blocked(self):
        for basis, exp_code in (
            ("HFQ", "M03_HFQ_ANCHOR_UNFROZEN"),
            ("RAW", "M03_EQUITY_UNADJUSTED_FORBIDDEN"),
        ):
            target = M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE", price_basis_requested=basis)
            req = M03AnalysisRequest(
                analysis_date=DAY,
                window_start=date(2026, 11, 20),
                cutoff_at=CUTOFF_SH,
                targets=(target,),
                purpose="M03_KLINE_ANALYSIS",
                run_id=f"u-m03-12-{basis}",
            )
            out = evaluate_object_from_inputs(req, M03ObjectInputBundle(target=target))
            res = out.result
            assert res is not None
            self.assertEqual(CompositeStatus.BLOCKED, res.composite_status)
            self.assertEqual(PublishEligibility.WITHHELD, res.publish_eligibility)
            self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, res.result_usage)
            self.assertTrue(any(d.code == exp_code for d in res.diagnostics))

    def test_u_m03_13a_to_13g_and_full_6x6_synthesis_matrix(self):
        # U-M03-13A: empty core set
        d_a = synthesize_status((), deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS)
        self.assertEqual(CompositeStatus.FAILED, d_a.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, d_a.publish_eligibility)
        self.assertTrue(any(d.code == "M03_INVALID_CORE_CAPABILITY_SET" for d in d_a.diagnostics))

        # U-M03-13B: multi-fault FAILED + UNKNOWN -> FAILED + M03_ALL_CORE_UNAVAILABLE
        d_b = synthesize_status(
            (
                CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, SubResultStatus.FAILED),
                CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, SubResultStatus.UNKNOWN),
            ),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        )
        self.assertEqual(CompositeStatus.FAILED, d_b.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, d_b.publish_eligibility)
        self.assertTrue(d_b.all_core_unavailable)
        self.assertTrue(any(d.code == "M03_ALL_CORE_UNAVAILABLE" for d in d_b.diagnostics))

        # U-M03-13C: BLOCKED + NOT_EVALUABLE -> BLOCKED + M03_ALL_CORE_UNAVAILABLE
        d_c = synthesize_status(
            (
                CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, SubResultStatus.BLOCKED),
                CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, SubResultStatus.NOT_EVALUABLE),
            ),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        )
        self.assertEqual(CompositeStatus.BLOCKED, d_c.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, d_c.publish_eligibility)
        self.assertTrue(any(d.code == "M03_ALL_CORE_UNAVAILABLE" for d in d_c.diagnostics))

        # U-M03-13D: NON_CORE FAILED does not escalate COMPLETE cores to FAILED
        d_d = synthesize_status(
            (
                CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, SubResultStatus.COMPLETE),
                CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, SubResultStatus.COMPLETE),
                CapabilityStatusEntry(CAPABILITY_RC03_1_E01_MA20_CANDIDATE, GateCategory.NON_CORE, SubResultStatus.FAILED),
            ),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        )
        self.assertEqual(CompositeStatus.PARTIAL, d_d.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, d_d.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, d_d.result_usage)

        # U-M03-13E: cross-set duplicate capability_id
        d_e = synthesize_status(
            (
                CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, SubResultStatus.PARTIAL),
                CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, SubResultStatus.PARTIAL),
                CapabilityStatusEntry(CAPABILITY_RC03_3, GateCategory.NON_CORE, SubResultStatus.PARTIAL),
            ),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        )
        self.assertEqual(CompositeStatus.FAILED, d_e.composite_status)
        self.assertTrue(any(d.code == "M03_DUPLICATE_CAPABILITY_ENTRY" for d in d_e.diagnostics))

        # U-M03-13F: OUT_OF_PHASE1A rejected
        d_f = synthesize_status(
            (
                CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, SubResultStatus.PARTIAL),
                CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, SubResultStatus.PARTIAL),
                CapabilityStatusEntry(CAPABILITY_RC03_5, GateCategory.OUT_OF_PHASE1A, SubResultStatus.NOT_EVALUABLE),
            ),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        )
        self.assertEqual(CompositeStatus.FAILED, d_f.composite_status)
        self.assertTrue(any(d.code == "M03_INVALID_GATE_CATEGORY" for d in d_f.diagnostics))

        # U-M03-13G: missing required Phase 1A deferred gap
        d_g = synthesize_status(
            (
                CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, SubResultStatus.PARTIAL),
                CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, SubResultStatus.PARTIAL),
            ),
            deferred_gaps=(PHASE1A_STANDARD_DEFERRED_GAPS[0],),
            enforce_phase1a_deferred=True,
        )
        self.assertEqual(CompositeStatus.FAILED, d_g.composite_status)
        self.assertTrue(any(d.code == "M03_MISSING_REQUIRED_DEFERRED_GAP" for d in d_g.diagnostics))

        # Exhaustive 6x6 synthesis matrix verification (36 cells)
        all_states = (
            SubResultStatus.COMPLETE,
            SubResultStatus.PARTIAL,
            SubResultStatus.NOT_EVALUABLE,
            SubResultStatus.UNKNOWN,
            SubResultStatus.BLOCKED,
            SubResultStatus.FAILED,
        )
        for core_s in all_states:
            for non_core_s in all_states:
                dec = synthesize_status(
                    (
                        CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, core_s),
                        CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, core_s),
                        CapabilityStatusEntry(CAPABILITY_RC03_1_E01_MA20_CANDIDATE, GateCategory.NON_CORE, non_core_s),
                    ),
                    deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
                )
                if core_s in (
                    SubResultStatus.NOT_EVALUABLE,
                    SubResultStatus.UNKNOWN,
                    SubResultStatus.BLOCKED,
                    SubResultStatus.FAILED,
                ):
                    self.assertEqual(CompositeStatus(core_s.value), dec.composite_status)
                    self.assertEqual(PublishEligibility.WITHHELD, dec.publish_eligibility)
                    self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, dec.result_usage)
                elif core_s is SubResultStatus.PARTIAL:
                    self.assertEqual(CompositeStatus.PARTIAL, dec.composite_status)
                    self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec.publish_eligibility)
                elif non_core_s is SubResultStatus.COMPLETE:
                    self.assertEqual(CompositeStatus.COMPLETE, dec.composite_status)
                    self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec.publish_eligibility)
                else:
                    self.assertEqual(CompositeStatus.PARTIAL, dec.composite_status)
                    self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec.publish_eligibility)

    def test_u_m03_14_batch_object_isolation_zero_stubs(self):
        req_a, bundle_a = _make_u_m03_01_fixture(contract_version=DRAFT_CONTRACT_VERSION)
        target_b = M03TargetSpec("600000.SH", ObjectType.EQUITY, "SSE")
        bundle_b = M03ObjectInputBundle(
            target=target_b,
            calendar_result=bundle_a.calendar_result,
            equity_daily_result=ReadResult(
                (),
                "FAILED",
                "stock_daily_snapshot:tushare",
                Scope.ids("600000.SH"),
                diagnostics=(Diagnostic("FAILED_SOURCE", "read failed"),),
            ),
            adj_factor_result=ReadResult((), "OK", "stock_adj_factor_daily:tushare", Scope.ids("600000.SH")),
            equity_basic_result=ReadResult((), "OK", "stock_daily_basic_snapshot:tushare.daily_basic", Scope.ids("600000.SH")),
        )
        batch_req = replace(req_a, targets=(bundle_a.target, target_b))
        batch_out = evaluate_batch_from_inputs(batch_req, (bundle_a, bundle_b))
        self.assertEqual(2, len(batch_out.results))

        out_a, out_b = batch_out.results
        assert out_a.result is not None and out_b.result is not None
        self.assertEqual(CompositeStatus.PARTIAL, out_a.result.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_a.result.publish_eligibility)
        self.assertEqual(GOLDEN_DRAFT_SHA256, out_a.result.content_digest)

        self.assertEqual(CompositeStatus.FAILED, out_b.result.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_b.result.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, out_b.result.result_usage)

    def test_u_m03_15a_15b_15c_handover_receipt_verification(self):
        req, bundle = _make_u_m03_01_fixture(contract_version=DRAFT_CONTRACT_VERSION)
        res = evaluate_object_from_inputs(req, bundle).result
        assert res is not None

        # U-M03-15A: SAVE_FAILED
        out_a = apply_handover_receipt(
            res,
            HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, error_code="DB_WRITE_ERR"),
        )
        assert out_a.result is not None
        self.assertEqual(SaveStatus.SAVE_FAILED, out_a.save_status)
        self.assertIsNone(out_a.pinned_version_ref)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_a.result.digest_publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_a.result.publish_eligibility)
        self.assertEqual(GOLDEN_DRAFT_SHA256, out_a.result.content_digest)
        self.assertTrue(any(d.code == "M03_HANDOVER_FAILED" for d in out_a.handover_diagnostics))

        # U-M03-15B: SAVED but digest mismatch
        out_b = apply_handover_receipt(
            res,
            HandoverReceipt(SaveStatus.SAVED, "m12-v1", "0" * 64, error_code=None),
        )
        assert out_b.result is not None
        self.assertEqual(SaveStatus.SAVE_FAILED, out_b.save_status)
        self.assertIsNone(out_b.pinned_version_ref)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_b.result.publish_eligibility)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_b.result.digest_publish_eligibility)
        self.assertTrue(any(d.code == "M03_HANDOVER_DIGEST_MISMATCH" for d in out_b.handover_diagnostics))

        # U-M03-15C: SAVED but blank pinned_version_ref
        out_c = apply_handover_receipt(
            res,
            HandoverReceipt(SaveStatus.SAVED, "   ", GOLDEN_DRAFT_SHA256, error_code=None),
        )
        assert out_c.result is not None
        self.assertEqual(SaveStatus.SAVE_FAILED, out_c.save_status)
        self.assertIsNone(out_c.pinned_version_ref)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_c.result.publish_eligibility)
        self.assertTrue(any(d.code == "M03_HANDOVER_BLANK_VERSION_REF" for d in out_c.handover_diagnostics))

        # Valid SAVED receipt succeeds and preserves publish_eligibility
        out_ok = apply_handover_receipt(
            res,
            HandoverReceipt(SaveStatus.SAVED, "m12-pinned-v1", GOLDEN_DRAFT_SHA256, error_code=None),
        )
        assert out_ok.result is not None
        self.assertEqual(SaveStatus.SAVED, out_ok.save_status)
        self.assertEqual("m12-pinned-v1", out_ok.pinned_version_ref)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_ok.result.publish_eligibility)
        self.assertEqual((), out_ok.handover_diagnostics)

        # Exception during handover -> SAVE_FAILED / NOT_PUBLISHED
        out_exc = apply_handover_receipt(res, None, exception=RuntimeError("m12 down"))
        assert out_exc.result is not None
        self.assertEqual(SaveStatus.SAVE_FAILED, out_exc.save_status)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_exc.result.publish_eligibility)

    def test_u_m03_16a_to_16d_calendar_fail_closed(self):
        target = M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE")
        req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=date(2026, 12, 2),
            cutoff_at=CUTOFF_SH,
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="u-m03-16",
        )
        cases = (
            (
                "16A_UNKNOWN",
                ReadResult(
                    (),
                    "UNKNOWN",
                    "trade_calendar",
                    Scope.ids("SSE"),
                    diagnostics=(Diagnostic("UNKNOWN_TRADING_CALENDAR", "incomplete"),),
                ),
                CompositeStatus.UNKNOWN,
            ),
            (
                "16B_PARTIAL",
                ReadResult(
                    (CalendarRow("SSE", DAY, True, None, None, None),),
                    "PARTIAL",
                    "trade_calendar",
                    Scope.ids("SSE"),
                    diagnostics=(Diagnostic("MISSING_REQUESTED_KEY", "missing day"),),
                ),
                CompositeStatus.UNKNOWN,
            ),
            (
                "16C_EMPTY_OK",
                ReadResult((), "OK", "trade_calendar", Scope.ids("SSE")),
                CompositeStatus.UNKNOWN,
            ),
            (
                "16D_CONFLICT",
                ReadResult(
                    (),
                    "UNKNOWN",
                    "trade_calendar",
                    Scope.ids("SSE"),
                    diagnostics=(Diagnostic("CONFLICT_PREVIOUS_OPEN", "pretrade disagrees"),),
                ),
                CompositeStatus.UNKNOWN,
            ),
            (
                "FAILED",
                ReadResult((), "FAILED", "trade_calendar", Scope.ids("SSE")),
                CompositeStatus.FAILED,
            ),
            (
                "BLOCKED",
                ReadResult((), "BLOCKED", "trade_calendar", Scope.ids("SSE")),
                CompositeStatus.BLOCKED,
            ),
        )
        for label, cal_res, expected_l4 in cases:
            with self.subTest(label=label):
                out = evaluate_object_from_inputs(
                    req, M03ObjectInputBundle(target=target, calendar_result=cal_res)
                )
                assert out.result is not None
                self.assertEqual(expected_l4, out.result.composite_status)
                self.assertEqual(PublishEligibility.WITHHELD, out.result.publish_eligibility)
                self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, out.result.result_usage)

    def test_u_m03_17_field_level_failed_never_downgraded(self):
        status = evaluate_sub_result_status(
            f_req=(
                FieldStatus.VALID,
                FieldStatus.VALID,
                FieldStatus.FAILED,
                FieldStatus.VALID,
            ),
            f_opt=(FieldStatus.VALID, FieldStatus.VALID),
            f_not_applicable=(FieldStatus.NOT_APPLICABLE,),
            required_source_qualities=(InputQuality.OK, InputQuality.OK),
        )
        self.assertEqual(SubResultStatus.FAILED, status)

    def test_u_m03_18_source_ok_decoupled_from_window_insufficient(self):
        req, bundle = _make_u_m03_01_fixture()
        out = evaluate_object_from_inputs(req, bundle)
        res = out.result
        assert res is not None
        self.assertEqual(SubResultStatus.PARTIAL, res.rc03_1.status)
        self.assertEqual(InputQuality.OK, res.rc03_1.input_quality)
        for ev in res.rc03_1.completeness_evidences:
            self.assertEqual(InputQuality.OK, ev.source_quality)
        eq_ev = [
            e for e in res.rc03_1.completeness_evidences if e.capability_id == INPUT_CAP_EQUITY_DAILY
        ][0]
        ma20_chk = [w for w in eq_ev.window_checks if w.metric_name == "ma20"][0]
        self.assertEqual(20, ma20_chk.required_window)
        self.assertEqual(10, ma20_chk.observed_trading_days)
        self.assertFalse(ma20_chk.satisfied)

    def test_u_m03_19_decimal_determinism_independent_of_ambient_context(self):
        series = [Decimal("10")] * 29 + [Decimal("12")]
        # Deliberately corrupt ambient Decimal context to prove isolation
        with decimal.localcontext() as ctx:
            ctx.prec = 6
            ctx.rounding = decimal.ROUND_DOWN
            ma30 = compute_sma(series, 30)
        self.assertEqual("10.06666667", normalize_decimal(ma30))
        self.assertEqual("0", normalize_decimal(Decimal("-0.000")))
        self.assertEqual("100", normalize_decimal(Decimal("1E+2")))
        with self.assertRaises(ValueError):
            normalize_decimal(Decimal("NaN"))
        with self.assertRaises(ValueError):
            normalize_decimal(Decimal("Infinity"))

    def test_u_m03_20_21_21b_21c_and_22_source_propagation_and_mixed_u(self):
        all_valid_req = (FieldStatus.VALID,) * 4
        all_valid_opt = (FieldStatus.VALID,) * 3
        ok_wc = (ObjectWindowCheck("600519.SH", "daily_volume_price_on_t", 1, 10, True),)

        # U-M03-20: source PARTIAL -> L3=PARTIAL
        self.assertEqual(
            SubResultStatus.PARTIAL,
            evaluate_sub_result_status(
                f_req=all_valid_req,
                f_opt=all_valid_opt,
                required_source_qualities=(InputQuality.OK, InputQuality.PARTIAL),
                window_checks=ok_wc,
            ),
        )
        # U-M03-21: source UNKNOWN -> L3=UNKNOWN
        self.assertEqual(
            SubResultStatus.UNKNOWN,
            evaluate_sub_result_status(
                f_req=all_valid_req,
                f_opt=all_valid_opt,
                required_source_qualities=(InputQuality.OK, InputQuality.UNKNOWN),
                window_checks=ok_wc,
            ),
        )
        # U-M03-21B: source BLOCKED -> L3=BLOCKED
        self.assertEqual(
            SubResultStatus.BLOCKED,
            evaluate_sub_result_status(
                f_req=all_valid_req,
                f_opt=all_valid_opt,
                required_source_qualities=(InputQuality.OK, InputQuality.BLOCKED),
                window_checks=ok_wc,
            ),
        )
        # U-M03-21C: source NOT_EVALUABLE -> L3=NOT_EVALUABLE
        self.assertEqual(
            SubResultStatus.NOT_EVALUABLE,
            evaluate_sub_result_status(
                f_req=all_valid_req,
                f_opt=all_valid_opt,
                required_source_qualities=(InputQuality.OK, InputQuality.NOT_EVALUABLE),
                window_checks=ok_wc,
            ),
        )
        # U-M03-22: F_req mixed BLOCKED + NOT_EVALUABLE -> BLOCKED
        self.assertEqual(
            SubResultStatus.BLOCKED,
            evaluate_sub_result_status(
                f_req=(
                    FieldStatus.BLOCKED,
                    FieldStatus.BLOCKED,
                    FieldStatus.NOT_EVALUABLE,
                    FieldStatus.NOT_EVALUABLE,
                ),
                f_opt=all_valid_opt,
                required_source_qualities=(InputQuality.OK, InputQuality.OK),
                window_checks=ok_wc,
            ),
        )

    def test_dev_m03_01_unknown_and_rule6_discipline(self):
        # 1. Source-level UNKNOWN (e.g. duplicate/extra key on earlier date T-3 in EQUITY_BASIC)
        #    MUST NOT be masked/downgraded to PARTIAL by Rule 6 when F_opt has PARAMETER_TBD!
        req, bundle = _make_u_m03_01_fixture()
        assert bundle.equity_basic_result is not None
        # Add an extra key outside expected open-session scope in EQUITY_BASIC
        extra_row = replace(
            bundle.equity_basic_result.rows[0], stock_id="600000.SH"
        )
        tainted_basic = replace(
            bundle.equity_basic_result,
            rows=bundle.equity_basic_result.rows + (extra_row,),
        )
        out = evaluate_object_from_inputs(
            req, replace(bundle, equity_basic_result=tainted_basic)
        )
        res = out.result
        assert res is not None
        self.assertEqual(SubResultStatus.UNKNOWN, res.rc03_2.status)
        self.assertEqual(CompositeStatus.UNKNOWN, res.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, res.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, res.result_usage)

        # 2. Field-level F_opt=UNKNOWN (volume_ratio=None, source_quality=PARTIAL)
        #    MUST still hit Rule 6 -> PARTIAL and NOT escalate to L3=UNKNOWN!
        status_opt_unknown = evaluate_sub_result_status(
            f_req=(FieldStatus.VALID,) * 4,
            f_opt=(
                FieldStatus.UNKNOWN,
                FieldStatus.NOT_EVALUABLE,
                FieldStatus.NOT_EVALUABLE,
            ),
            required_source_qualities=(InputQuality.OK, InputQuality.PARTIAL),
        )
        self.assertEqual(SubResultStatus.PARTIAL, status_opt_unknown)

    def test_dev_m03_02_window_start_fail_closed_no_invented_default(self):
        target = M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE")
        # Omitting window_start (None) must fail closed, never invent a default lookback
        req_missing = M03AnalysisRequest(
            analysis_date=DAY,
            cutoff_at=CUTOFF_SH,
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="dev-m03-02",
        )
        audit = validate_request(req_missing)
        self.assertIsNotNone(audit)
        assert audit is not None
        self.assertEqual("M03_WINDOW_START_REQUIRED", audit.failure_code)
        self.assertEqual(CompositeStatus.FAILED, audit.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, audit.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, audit.result_usage)

        # window_start > analysis_date must fail closed
        req_inverted = replace(req_missing, window_start=date(2026, 12, 4))
        audit_inv = validate_request(req_inverted)
        self.assertIsNotNone(audit_inv)
        assert audit_inv is not None
        self.assertEqual("M03_INVALID_DATE_WINDOW", audit_inv.failure_code)

        # Naive or null-offset cutoff_at must fail closed
        req_naive = replace(
            req_missing,
            window_start=date(2026, 11, 20),
            cutoff_at=datetime(2026, 12, 3, 16, 0, 0),
        )
        self.assertEqual("M03_INVALID_CUTOFF", validate_request(req_naive).failure_code)
        req_null_off = replace(
            req_missing,
            window_start=date(2026, 11, 20),
            cutoff_at=datetime(2026, 12, 3, 16, 0, 0, tzinfo=_NullOffsetTz()),
        )
        self.assertEqual("M03_INVALID_CUTOFF", validate_request(req_null_off).failure_code)

    def test_m03_s06_newly_listed_45_day_window_in_120_day_calendar(self):
        start, cal_rows, open_dates = _make_n_open_days_calendar(120, DAY)
        recent_45 = open_dates[-45:]
        eq_rows = tuple(
            EquityDailyRow(
                "603999.SH",
                d,
                None,
                Decimal("50"),
                Decimal("51"),
                Decimal("49"),
                Decimal("50"),
                Decimal("50"),
                Decimal("0"),
                Decimal("1000"),
                Decimal("5000000"),
                "tushare",
                None,
                None,
            )
            for d in recent_45
        )
        adj_rows = tuple(
            AdjustmentFactorRow("603999.SH", d, Decimal("1.0")) for d in recent_45
        )
        basic_rows = tuple(
            EquityBasicRow(
                "603999.SH",
                d,
                Decimal("1.5"),
                Decimal("2.5"),
                Decimal("1.1"),
                Decimal("10000"),
                "tushare.daily_basic",
                None,
                None,
            )
            for d in recent_45
        )
        target = M03TargetSpec("603999.SH", ObjectType.EQUITY, "SSE")
        req = M03AnalysisRequest(
            analysis_date=DAY,
            window_start=start,
            cutoff_at=CUTOFF_SH,
            targets=(target,),
            purpose="M03_KLINE_ANALYSIS",
            run_id="m03-s06",
        )
        out = evaluate_object_from_inputs(
            req,
            M03ObjectInputBundle(
                target=target,
                calendar_result=ReadResult(cal_rows, "OK", "trade_calendar", Scope.ids("SSE")),
                equity_daily_result=ReadResult(eq_rows, "PARTIAL", "stock_daily_snapshot:tushare", Scope.ids("603999.SH")),
                adj_factor_result=ReadResult(adj_rows, "PARTIAL", "stock_adj_factor_daily:tushare", Scope.ids("603999.SH")),
                equity_basic_result=ReadResult(basic_rows, "PARTIAL", "stock_daily_basic_snapshot:tushare.daily_basic", Scope.ids("603999.SH")),
            ),
        )
        res = out.result
        assert res is not None
        self.assertEqual(CompositeStatus.PARTIAL, res.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, res.publish_eligibility)
        ma_map = dict(res.rc03_1.factual_metrics.ma_values)
        for p in (5, 10, 20, 30):
            self.assertEqual(FieldStatus.VALID, ma_map[p].status)
            self.assertEqual("50", normalize_decimal(ma_map[p].value))
        for p in (60, 120):
            self.assertEqual(FieldStatus.NOT_EVALUABLE, ma_map[p].status)
            self.assertEqual("WINDOW_INSUFFICIENT", ma_map[p].reason)
        eq_ev = [
            e for e in res.rc03_1.completeness_evidences if e.capability_id == INPUT_CAP_EQUITY_DAILY
        ][0]
        ma60_chk = [w for w in eq_ev.window_checks if w.metric_name == "ma60"][0]
        self.assertEqual(45, ma60_chk.observed_trading_days)
        self.assertFalse(ma60_chk.satisfied)

    def test_e01_ma20_candidate_remains_tbd_not_evaluable(self):
        cand = evaluate_e01_ma20_candidate(
            MetricValue(Decimal("3664.021"), FieldStatus.VALID, None, "index-point"),
            MetricValue(Decimal("3603.20105"), FieldStatus.VALID, None, "index-point"),
            parameter_set=M03ParameterSet(),
        )
        self.assertEqual(FieldStatus.NOT_EVALUABLE, cand.status)
        self.assertEqual("PARAMETER_TBD", cand.reason)
        self.assertIsNone(cand.value)


if __name__ == "__main__":
    unittest.main()
