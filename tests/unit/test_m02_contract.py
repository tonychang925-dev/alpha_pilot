from __future__ import annotations

import decimal
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone, tzinfo
from decimal import Decimal

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from core.contracts.m02 import (
    DIGEST_SCHEMA_VERSION,
    PHASE1A_STANDARD_DEFERRED_GAPS,
    CapabilityStatusEntry,
    CompositeStatus,
    E01IndexSubResult,
    E02BreadthSubResult,
    E05LossEffectSubResult,
    E08CapitalSubResult,
    ExtReferenceSubResult,
    FieldStatus,
    GateCategory,
    HandoverReceipt,
    IndexFieldRecord,
    InputQuality,
    InputSourceProvenance,
    M12HandoverPort,
    MarketEnvironmentComposite,
    MarketEnvironmentRequest,
    MarketScopeEvidence,
    ProvenanceRecord,
    PublishEligibility,
    ResultUsage,
    SaveStatus,
    SubResultStatus,
)
from engines.market_state_engine.m02_market_env import (
    apply_handover_receipt,
    assemble_composite,
    build_e01_sub_result,
    build_e02_e05_sub_results,
    build_e08_sub_result,
    canonical_digest_preimage,
    compute_content_digest,
    default_ext_references,
    evaluate_calendar_gate,
    normalize_decimal,
    run_market_environment,
    synthesize_status,
    validate_request,
)
from source_adapters.market.m01_postgres import (
    CalendarRow,
    EquityDailyRow,
    IndexDailyRow,
    MoneyflowRow,
)


TZ_SHANGHAI = timezone(timedelta(hours=8))
TRADE_DAY = date(2026, 12, 3)
CUTOFF_SH = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_UTC = datetime(2026, 12, 3, 8, 0, 0, tzinfo=timezone.utc)
GOLDEN_SHA256 = "b18efef1948ea553c5a8a3aaa346567ad9b0f14372b26b638c40fe3743c351e2"


class _NullOffsetTz(tzinfo):
    """Timezone whose utcoffset() returns None (Python tz-aware edge case)."""

    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NULL_OFFSET"


def _make_golden_composite() -> MarketEnvironmentComposite:
    """Construct the exact §4.5 Golden Vector composite."""
    f01_fields = (
        IndexFieldRecord(
            index_id="1:000001",
            field_name="open",
            value=Decimal("3657.9940"),
            unit="index-point",
            status=FieldStatus.VALID,
            reason=None,
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="high",
            value=Decimal("3673.7630"),
            unit="index-point",
            status=FieldStatus.VALID,
            reason=None,
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="low",
            value=Decimal("3649.4660"),
            unit="index-point",
            status=FieldStatus.VALID,
            reason=None,
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="close",
            value=Decimal("3664.0210"),
            unit="index-point",
            status=FieldStatus.VALID,
            reason=None,
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="pre_close",
            value=None,
            unit="index-point",
            status=FieldStatus.BLOCKED,
            reason="BLOCKED_UPSTREAM_DEFAULT_ZERO",
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="pct_chg",
            value=None,
            unit="percent",
            status=FieldStatus.BLOCKED,
            reason="BLOCKED_UPSTREAM_DEFAULT_ZERO",
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="volume_raw",
            value=Decimal("412345600"),
            unit="UNKNOWN",
            status=FieldStatus.VALID,
            reason="VOLUME_UNIT_UNKNOWN",
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="amount_yuan",
            value=None,
            unit="CNY",
            status=FieldStatus.BLOCKED,
            reason="BLOCKED_NUMERIC_PROFILE",
        ),
        IndexFieldRecord(
            index_id="1:000001",
            field_name="ma20_position",
            value=None,
            unit="UNKNOWN",
            status=FieldStatus.BLOCKED,
            reason="M02_M03_UNAVAILABLE",
        ),
    )
    e01 = E01IndexSubResult(
        status=SubResultStatus.PARTIAL,
        input_quality=InputQuality.PARTIAL,
        f01_fields=f01_fields,
        ma20_status=FieldStatus.BLOCKED,
        diagnostics=(
            Diagnostic(
                code="M02_M03_UNAVAILABLE",
                message="m03 unfrozen",
                field="ma20_position",
                key=("1:000001",),
            ),
        ),
    )
    e02 = E02BreadthSubResult(
        status=SubResultStatus.COMPLETE,
        input_quality=InputQuality.OK,
        scope_complete=True,
        advance_count=1,
        decline_count=1,
        flat_count=0,
        known_count=2,
        unknown_count=0,
        total_count=2,
        advance_ratio=Decimal("0.5"),
        coverage=Decimal("1"),
        shared_breadth_snapshot_id="snap-breadth-golden-1",
        diagnostics=(),
    )
    e05 = E05LossEffectSubResult(
        status=SubResultStatus.COMPLETE,
        input_quality=InputQuality.OK,
        scope_complete=True,
        big_loss_threshold_pct=Decimal("-5"),
        big_loss_count=0,
        known_count=2,
        total_count=2,
        coverage=Decimal("1"),
        loss_effect_ratio=None,
        loss_effect_ratio_status=FieldStatus.BLOCKED,
        shared_breadth_snapshot_id="snap-breadth-golden-1",
        diagnostics=(),
    )
    e08 = E08CapitalSubResult(
        status=SubResultStatus.COMPLETE,
        input_quality=InputQuality.OK,
        scope_complete=True,
        tushare_large_net_total_yuan=Decimal("14834100.00"),
        tushare_valid_stock_count=2,
        tushare_missing_stock_count=0,
        tushare_excluded_post_cutoff_count=0,
        tushare_scope_missing_stock_count=0,
        tushare_source_versions=("tushare-moneyflow-v1",),
        tushare_available_at_min=datetime(2026, 12, 3, 7, 30, 0, tzinfo=timezone.utc),
        tushare_available_at_max=datetime(2026, 12, 3, 7, 35, 0, tzinfo=timezone.utc),
        tushare_input_snapshot_ref="snap-mf-20261203",
        f10_status=FieldStatus.SOURCE_RETIRED,
        index_turnover_status=FieldStatus.BLOCKED,
        stock_agg_turnover_status=FieldStatus.BLOCKED,
        capital_confluence_status=FieldStatus.NOT_EVALUABLE,
        diagnostics=(
            Diagnostic(
                code="M02_F10_SOURCE_RETIRED",
                message="f10 source retired",
                field="f10_status",
                key=None,
            ),
        ),
    )
    provenance = ProvenanceRecord(
        m01_contract_version="M01-v0.3",
        m03_version=None,
        strict_pit=True,
        live_context_present=False,
        scope_complete=True,
        scope_evidence_authority="GOLDEN_FIXTURE_UNIVERSE",
        scope_evidence_version="GOLDEN-SCOPE-v1",
        input_qualities=(
            ("M02.E01.BASE", InputQuality.PARTIAL),
            ("M02.E02.BREADTH", InputQuality.OK),
            ("M02.E05.BIG_LOSS", InputQuality.OK),
            ("M02.E08.TUSHARE_FLOW", InputQuality.OK),
        ),
        input_sources=(
            InputSourceProvenance(
                capability_id="M02.CALENDAR",
                source="trade_calendar",
                read_semantics="PIT",
                input_quality=InputQuality.OK,
                row_count=1,
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref="snap-cal-20261203",
                provenance_limitation="UPSTREAM_NO_SOURCE_VERSION_OR_ROW_AVAILABLE_AT",
            ),
            InputSourceProvenance(
                capability_id="M02.E01.BASE",
                source="index_daily_kline:akshare",
                read_semantics="PIT",
                input_quality=InputQuality.PARTIAL,
                row_count=1,
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref="snap-idx-20261203",
                provenance_limitation="UPSTREAM_NO_SOURCE_VERSION_OR_ROW_AVAILABLE_AT",
            ),
            InputSourceProvenance(
                capability_id="M02.E02.BREADTH",
                source="stock_daily_snapshot:tushare",
                read_semantics="PIT",
                input_quality=InputQuality.OK,
                row_count=2,
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref="snap-eq-20261203",
                provenance_limitation="UPSTREAM_NO_SOURCE_VERSION_OR_ROW_AVAILABLE_AT",
            ),
            InputSourceProvenance(
                capability_id="M02.E05.BIG_LOSS",
                source="stock_daily_snapshot:tushare",
                read_semantics="PIT",
                input_quality=InputQuality.OK,
                row_count=2,
                source_versions=(),
                available_at_min=None,
                available_at_max=None,
                input_snapshot_ref="snap-eq-20261203",
                provenance_limitation="UPSTREAM_NO_SOURCE_VERSION_OR_ROW_AVAILABLE_AT",
            ),
            InputSourceProvenance(
                capability_id="M02.E08.TUSHARE_FLOW",
                source="stock_fund_flow_daily:tushare/moneyflow/order_size_flow",
                read_semantics="PIT",
                input_quality=InputQuality.OK,
                row_count=2,
                source_versions=("tushare-moneyflow-v1",),
                available_at_min=datetime(2026, 12, 3, 7, 30, 0, tzinfo=timezone.utc),
                available_at_max=datetime(2026, 12, 3, 7, 35, 0, tzinfo=timezone.utc),
                input_snapshot_ref="snap-mf-20261203",
                provenance_limitation=None,
            ),
        ),
    )
    base = MarketEnvironmentComposite(
        trade_date=TRADE_DAY,
        cutoff_at=CUTOFF_SH,
        run_id="golden-run-1",
        rule_version="M02-v0.3",
        content_digest="0" * 64,
        composite_status=CompositeStatus.PARTIAL,
        digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        result_usage=ResultUsage.VALID_RESEARCH,
        e01=e01,
        e02=e02,
        e05=e05,
        e08=e08,
        ext_references=default_ext_references(),
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        provenance=provenance,
        diagnostics=(),
    )
    return replace(base, content_digest=compute_content_digest(base))


def _make_complete_entries(
    *,
    e01: SubResultStatus = SubResultStatus.COMPLETE,
    e02: SubResultStatus = SubResultStatus.COMPLETE,
    e05: SubResultStatus = SubResultStatus.COMPLETE,
    e08: SubResultStatus = SubResultStatus.COMPLETE,
    ma20: SubResultStatus = SubResultStatus.COMPLETE,
    e06: SubResultStatus = SubResultStatus.COMPLETE,
    e07: SubResultStatus = SubResultStatus.COMPLETE,
    e01_reason: str | None = None,
    e02_reason: str | None = None,
    e05_reason: str | None = None,
    e08_reason: str | None = None,
) -> tuple[CapabilityStatusEntry, ...]:
    return (
        CapabilityStatusEntry("M02.E01.BASE", GateCategory.CORE_GATE, e01, e01_reason),
        CapabilityStatusEntry("M02.E02.BREADTH", GateCategory.CORE_GATE, e02, e02_reason),
        CapabilityStatusEntry("M02.E05.BIG_LOSS", GateCategory.CORE_GATE, e05, e05_reason),
        CapabilityStatusEntry("M02.E08.TUSHARE_FLOW", GateCategory.CORE_GATE, e08, e08_reason),
        CapabilityStatusEntry("M02.E01.MA20", GateCategory.NON_CORE_GATE, ma20),
        CapabilityStatusEntry("M02.E06.EXT_MOMENTUM", GateCategory.NON_CORE_GATE, e06),
        CapabilityStatusEntry("M02.E07.EXT_SENTIMENT", GateCategory.NON_CORE_GATE, e07),
    )


def _make_complete_sub_results() -> tuple[
    E01IndexSubResult, E02BreadthSubResult, E05LossEffectSubResult, E08CapitalSubResult, ProvenanceRecord
]:
    """Pure-function synthesis fixture where all 4 core sub-results & MA20 are COMPLETE."""
    golden = _make_golden_composite()
    complete_f01 = tuple(
        replace(f, status=FieldStatus.VALID, value=Decimal("1"), reason=None)
        if f.field_name == "ma20_position"
        else f
        for f in golden.e01.f01_fields
    )
    e01 = E01IndexSubResult(
        status=SubResultStatus.COMPLETE,
        input_quality=InputQuality.OK,
        f01_fields=complete_f01,
        ma20_status=FieldStatus.VALID,
        diagnostics=(),
    )
    return e01, golden.e02, golden.e05, golden.e08, golden.provenance


def _make_index_read(
    *,
    read_semantics: str = "PIT",
    quality: str = "OK",
) -> ReadResult[IndexDailyRow]:
    row = IndexDailyRow(
        index_id="1:000001",
        market="1",
        index_code="000001",
        trade_date=TRADE_DAY,
        name="上证指数",
        open=Decimal("3657.9940"),
        high=Decimal("3673.7630"),
        low=Decimal("3649.4660"),
        close=Decimal("3664.0210"),
        pre_close=None,
        pct_chg=None,
        volume_raw=Decimal("412345600"),
        amount_yuan=None,
        source="akshare",
        created_at=None,
        updated_at=None,
    )
    return ReadResult(
        rows=(row,),
        quality=quality,
        source="index_daily_kline:akshare",
        scope=Scope.ids("1:000001"),
        read_semantics=read_semantics,
        diagnostics=(),
    )


def _make_equity_read(
    pct_chgs: tuple[Decimal | None, ...],
    *,
    read_semantics: str = "PIT",
    quality: str = "OK",
) -> ReadResult[EquityDailyRow]:
    rows = tuple(
        EquityDailyRow(
            stock_id=f"00000{i + 1}.SZ",
            trade_date=TRADE_DAY,
            name=f"Stock{i + 1}",
            open=Decimal("10.0"),
            high=Decimal("10.5"),
            low=Decimal("9.5"),
            close=Decimal("10.0"),
            pre_close=Decimal("10.0"),
            pct_chg=pct,
            volume_shou=Decimal("1000"),
            amount_yuan=Decimal("1000000"),
            source="tushare",
            created_at=None,
            updated_at=None,
        )
        for i, pct in enumerate(pct_chgs)
    )
    return ReadResult(
        rows=rows,
        quality=quality,
        source="stock_daily_snapshot:tushare",
        scope=Scope.all(),
        read_semantics=read_semantics,
        diagnostics=(),
    )


def _make_moneyflow_row(
    stock_id: str,
    *,
    buy_lg: Decimal | None = Decimal("10000000"),
    sell_lg: Decimal | None = Decimal("5000000"),
    buy_elg: Decimal | None = Decimal("3000000"),
    sell_elg: Decimal | None = Decimal("1000000"),
    source_quality: str = "OK",
    source_version: str | None = "tushare-moneyflow-v1",
    available_at: datetime | None = datetime(2026, 12, 3, 7, 30, 0, tzinfo=timezone.utc),
    collected_at: datetime | None = datetime(2026, 12, 3, 7, 31, 0, tzinfo=timezone.utc),
) -> MoneyflowRow:
    return MoneyflowRow(
        stock_id=stock_id,
        trade_date=TRADE_DAY,
        buy_elg_yuan=buy_elg,
        buy_lg_yuan=buy_lg,
        sell_elg_yuan=sell_elg,
        sell_lg_yuan=sell_lg,
        available_at=available_at,
        collected_at=collected_at,
        created_at=None,
        source="tushare",
        source_endpoint="moneyflow",
        source_version=source_version,
        semantic_type="order_size_flow",
        source_quality=source_quality,
        not_owner_identity=True,
    )


class M02ContractPureFunctionTests(unittest.TestCase):
    """Pure-function unit tests for M02 Contract v0.3 (ZERO mocks, stubs, or test doubles)."""

    # ------------------------------------------------------------------
    # U-M02-10c: Golden Vector & Context-Independent Decimal Normalization
    # ------------------------------------------------------------------
    def test_u_m02_10c_golden_vector_and_decimal_boundaries(self):
        golden = _make_golden_composite()
        preimage = canonical_digest_preimage(golden)
        self.assertEqual(6413, len(preimage))
        self.assertEqual(GOLDEN_SHA256, golden.content_digest)
        self.assertEqual(GOLDEN_SHA256, compute_content_digest(golden))

        # Equivalent UTC cutoff_at, different run_id / shared_breadth_snapshot_id,
        # and post-save NOT_PUBLISHED override must produce the exact same digest.
        mutated = replace(
            golden,
            run_id="golden-run-999",
            cutoff_at=CUTOFF_UTC,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            e02=replace(golden.e02, shared_breadth_snapshot_id="snap-other-999"),
            e05=replace(golden.e05, shared_breadth_snapshot_id="snap-other-999"),
        )
        self.assertEqual(GOLDEN_SHA256, compute_content_digest(mutated))

        # MN-02: All 5 Decimal boundary classes under prec=6, prec=28, prec=50
        vectors = (
            (Decimal("123456789012345678901234567890.1234567890"), "123456789012345678901234567890.123456789"),
            (Decimal("1E-40"), "0.0000000000000000000000000000000000000001"),
            (Decimal("-1.0500E-32"), "-0.0000000000000000000000000000000105"),
            (Decimal("3657.9940"), "3657.994"),
            (Decimal("14834100.00"), "14834100"),
            (Decimal("1.20E+3"), "1200"),
            (Decimal("-0"), "0"),
            (Decimal("-0.00"), "0"),
            (Decimal("-0E-40"), "0"),
        )
        hi_prec_comp = replace(
            golden,
            e08=replace(
                golden.e08,
                tushare_large_net_total_yuan=Decimal("123456789012345678901234567890.1234567890"),
            ),
        )
        digests_by_prec = []
        for prec in (6, 28, 50):
            with decimal.localcontext() as ctx:
                ctx.prec = prec
                for raw, expected in vectors:
                    self.assertEqual(expected, normalize_decimal(raw), f"prec={prec}, raw={raw}")
                digests_by_prec.append(compute_content_digest(hi_prec_comp))
        self.assertEqual(1, len(set(digests_by_prec)))

        for bad in (Decimal("NaN"), Decimal("Infinity"), Decimal("-Infinity")):
            with self.assertRaises(ValueError):
                normalize_decimal(bad)

    # ------------------------------------------------------------------
    # U-M02-11: Full 6x6 Synthesis Matrix (36 x 2 = 72 cases)
    # ------------------------------------------------------------------
    def test_u_m02_11_full_6x6_synthesis_matrix(self):
        statuses = (
            SubResultStatus.COMPLETE,
            SubResultStatus.PARTIAL,
            SubResultStatus.NOT_EVALUABLE,
            SubResultStatus.UNKNOWN,
            SubResultStatus.BLOCKED,
            SubResultStatus.FAILED,
        )
        expected_matrix = {
            (SubResultStatus.COMPLETE, SubResultStatus.COMPLETE): (
                CompositeStatus.COMPLETE,
                PublishEligibility.PUBLISHABLE,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.COMPLETE, SubResultStatus.PARTIAL): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.COMPLETE, SubResultStatus.NOT_EVALUABLE): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.COMPLETE, SubResultStatus.UNKNOWN): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.COMPLETE, SubResultStatus.BLOCKED): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.COMPLETE, SubResultStatus.FAILED): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.PARTIAL, SubResultStatus.COMPLETE): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.PARTIAL, SubResultStatus.PARTIAL): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.PARTIAL, SubResultStatus.NOT_EVALUABLE): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.PARTIAL, SubResultStatus.UNKNOWN): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.PARTIAL, SubResultStatus.BLOCKED): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
            (SubResultStatus.PARTIAL, SubResultStatus.FAILED): (
                CompositeStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                ResultUsage.VALID_RESEARCH,
            ),
        }
        for core_s in (
            SubResultStatus.NOT_EVALUABLE,
            SubResultStatus.UNKNOWN,
            SubResultStatus.BLOCKED,
            SubResultStatus.FAILED,
        ):
            for non_core_s in statuses:
                expected_matrix[(core_s, non_core_s)] = (
                    CompositeStatus(core_s.value),
                    PublishEligibility.WITHHELD,
                    ResultUsage.AUDIT_RECORD_ONLY,
                )

        self.assertEqual(36, len(expected_matrix))

        for core_s in statuses:
            for non_core_s in statuses:
                exp_comp, exp_pub, exp_usage = expected_matrix[(core_s, non_core_s)]
                entries = _make_complete_entries(e01=core_s, ma20=non_core_s)

                dec_a = synthesize_status(entries, deferred_gaps=())
                self.assertEqual(exp_comp, dec_a.composite_status, f"A ({core_s}, {non_core_s})")
                self.assertEqual(exp_pub, dec_a.publish_eligibility, f"A ({core_s}, {non_core_s})")
                self.assertEqual(exp_usage, dec_a.result_usage, f"A ({core_s}, {non_core_s})")
                self.assertFalse(dec_a.all_core_unavailable)

                dec_b = synthesize_status(entries, deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS)
                exp_pub_b = (
                    PublishEligibility.PUBLISHABLE_WITH_LIMITS
                    if exp_pub == PublishEligibility.PUBLISHABLE
                    else exp_pub
                )
                self.assertEqual(exp_comp, dec_b.composite_status, f"B ({core_s}, {non_core_s})")
                self.assertEqual(exp_pub_b, dec_b.publish_eligibility, f"B ({core_s}, {non_core_s})")
                self.assertEqual(exp_usage, dec_b.result_usage, f"B ({core_s}, {non_core_s})")
                self.assertFalse(dec_b.all_core_unavailable)

    # ------------------------------------------------------------------
    # U-M02-01: 0 Live, Phase 1A MA20=BLOCKED vs Pure Synthesis Complete
    # ------------------------------------------------------------------
    def test_u_m02_01_zero_live_and_synthesis_paths(self):
        golden = _make_golden_composite()
        self.assertFalse(golden.provenance.live_context_present)
        self.assertEqual(SubResultStatus.PARTIAL, golden.e01.status)
        self.assertEqual(CompositeStatus.PARTIAL, golden.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, golden.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, golden.result_usage)

        e01, e02, e05, e08, prov = _make_complete_sub_results()
        ext_ok = (
            ExtReferenceSubResult("M02.E06.EXT_MOMENTUM", SubResultStatus.COMPLETE),
            ExtReferenceSubResult("M02.E07.EXT_SENTIMENT", SubResultStatus.COMPLETE),
        )
        comp_with_gaps = assemble_composite(
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_UTC,
            run_id="r-complete-gaps",
            rule_version="M02-v0.3",
            e01=e01,
            e02=e02,
            e05=e05,
            e08=e08,
            ext_references=ext_ok,
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
            provenance=prov,
            ma20_sub_status=SubResultStatus.COMPLETE,
        )
        self.assertEqual(CompositeStatus.COMPLETE, comp_with_gaps.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, comp_with_gaps.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, comp_with_gaps.result_usage)

        comp_no_gaps = assemble_composite(
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_UTC,
            run_id="r-complete-nogaps",
            rule_version="M02-v0.3",
            e01=e01,
            e02=e02,
            e05=e05,
            e08=e08,
            ext_references=ext_ok,
            deferred_gaps=(),
            provenance=prov,
            ma20_sub_status=SubResultStatus.COMPLETE,
        )
        self.assertEqual(CompositeStatus.COMPLETE, comp_no_gaps.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE, comp_no_gaps.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, comp_no_gaps.result_usage)

    # ------------------------------------------------------------------
    # U-M02-02a / 02b / 02c: All-Core Unavailable & Single-Core FAILED
    # ------------------------------------------------------------------
    def test_u_m02_02_all_core_and_single_core_failures(self):
        dec_a = synthesize_status(
            _make_complete_entries(
                e01=SubResultStatus.UNKNOWN,
                e02=SubResultStatus.UNKNOWN,
                e05=SubResultStatus.UNKNOWN,
                e08=SubResultStatus.UNKNOWN,
                e01_reason="M02_PIT_UNPROVEN",
                e02_reason="M02_PIT_UNPROVEN",
                e05_reason="M02_PIT_UNPROVEN",
                e08_reason="M02_PIT_UNPROVEN",
            )
        )
        self.assertEqual(CompositeStatus.UNKNOWN, dec_a.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, dec_a.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, dec_a.result_usage)
        self.assertTrue(dec_a.all_core_unavailable)
        all_core_diag = [d for d in dec_a.diagnostics if d.code == "M02_ALL_CORE_UNAVAILABLE"]
        self.assertEqual(1, len(all_core_diag))
        self.assertEqual("core_gate", all_core_diag[0].field)
        self.assertEqual(
            (
                ("M02.E01.BASE", "UNKNOWN", "M02_PIT_UNPROVEN"),
                ("M02.E02.BREADTH", "UNKNOWN", "M02_PIT_UNPROVEN"),
                ("M02.E05.BIG_LOSS", "UNKNOWN", "M02_PIT_UNPROVEN"),
                ("M02.E08.TUSHARE_FLOW", "UNKNOWN", "M02_PIT_UNPROVEN"),
            ),
            all_core_diag[0].key,
        )

        dec_b = synthesize_status(
            _make_complete_entries(
                e01=SubResultStatus.BLOCKED,
                e02=SubResultStatus.FAILED,
                e05=SubResultStatus.UNKNOWN,
                e08=SubResultStatus.NOT_EVALUABLE,
                e01_reason="BLOCKED_IDX",
                e02_reason="M02_CORE_SOURCE_FAILED",
                e05_reason="UNKNOWN_LOSS",
                e08_reason="NOT_EVAL_FLOW",
            )
        )
        self.assertEqual(CompositeStatus.FAILED, dec_b.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, dec_b.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, dec_b.result_usage)
        self.assertTrue(dec_b.all_core_unavailable)
        self.assertEqual(
            (
                ("M02.E01.BASE", "BLOCKED", "BLOCKED_IDX"),
                ("M02.E02.BREADTH", "FAILED", "M02_CORE_SOURCE_FAILED"),
                ("M02.E05.BIG_LOSS", "UNKNOWN", "UNKNOWN_LOSS"),
                ("M02.E08.TUSHARE_FLOW", "NOT_EVALUABLE", "NOT_EVAL_FLOW"),
            ),
            dec_b.diagnostics[0].key,
        )

        dec_c = synthesize_status(
            _make_complete_entries(e02=SubResultStatus.FAILED, e02_reason="M02_CORE_SOURCE_FAILED")
        )
        self.assertEqual(CompositeStatus.FAILED, dec_c.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, dec_c.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, dec_c.result_usage)
        self.assertFalse(dec_c.all_core_unavailable)
        self.assertFalse(any(d.code == "M02_ALL_CORE_UNAVAILABLE" for d in dec_c.diagnostics))

    # ------------------------------------------------------------------
    # U-M02-03a / 03b: Valid big_loss_count == 0 & EXT-HAOGE denom 0
    # ------------------------------------------------------------------
    def test_u_m02_03_valid_zero_and_ext_denom_zero(self):
        eq = _make_equity_read((Decimal("1.0"), Decimal("-1.0")), read_semantics="PIT")
        scope = MarketScopeEvidence(
            scope_complete=True,
            legal_scope_members=frozenset({"000001.SZ", "000002.SZ"}),
            authority_source="AUTH_UNIVERSE",
            evidence_version="v1",
        )
        e02, e05 = build_e02_e05_sub_results(
            eq,
            trade_date=TRADE_DAY,
            strict_pit=True,
            market_scope=scope,
            snapshot_id="snap-zero-loss",
        )
        self.assertEqual(InputQuality.OK, e05.input_quality)
        self.assertEqual(0, e05.big_loss_count)
        self.assertEqual(SubResultStatus.COMPLETE, e05.status)
        self.assertEqual(e02.shared_breadth_snapshot_id, e05.shared_breadth_snapshot_id)

        dec_b = synthesize_status(
            _make_complete_entries(e07=SubResultStatus.PARTIAL),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        )
        self.assertEqual(CompositeStatus.PARTIAL, dec_b.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec_b.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, dec_b.result_usage)

    # ------------------------------------------------------------------
    # U-M02-04a / 04b / 04c: F-01 9 fields & Dual Turnover Isolation
    # ------------------------------------------------------------------
    def test_u_m02_04_f01_fields_and_turnover_isolation(self):
        idx = _make_index_read(read_semantics="PIT", quality="OK")
        e01 = build_e01_sub_result(idx, index_ids=("1:000001",), trade_date=TRADE_DAY, strict_pit=True)
        self.assertEqual(9, len(e01.f01_fields))
        by_name = {f.field_name: f for f in e01.f01_fields}
        for name in ("open", "high", "low", "close"):
            self.assertEqual(FieldStatus.VALID, by_name[name].status)
            self.assertEqual("index-point", by_name[name].unit)
        self.assertEqual(FieldStatus.VALID, by_name["volume_raw"].status)
        self.assertEqual("UNKNOWN", by_name["volume_raw"].unit)
        self.assertEqual("VOLUME_UNIT_UNKNOWN", by_name["volume_raw"].reason)
        for name in ("pre_close", "pct_chg", "amount_yuan"):
            self.assertIsNone(by_name[name].value)
            self.assertEqual(FieldStatus.BLOCKED, by_name[name].status)
        self.assertIsNone(by_name["ma20_position"].value)
        self.assertEqual(FieldStatus.BLOCKED, by_name["ma20_position"].status)
        self.assertEqual(SubResultStatus.PARTIAL, e01.status)
        self.assertEqual(InputQuality.PARTIAL, e01.input_quality)

        for turnover_status in (SubResultStatus.BLOCKED, SubResultStatus.UNKNOWN):
            gaps = tuple(
                replace(g, sub_result_status=turnover_status)
                if g.capability_id == "M02.E08.TURNOVER"
                else g
                for g in PHASE1A_STANDARD_DEFERRED_GAPS
            )
            dec = synthesize_status(_make_complete_entries(), deferred_gaps=gaps)
            self.assertEqual(CompositeStatus.COMPLETE, dec.composite_status)
            self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec.publish_eligibility)
            self.assertEqual(ResultUsage.VALID_RESEARCH, dec.result_usage)

    # ------------------------------------------------------------------
    # U-M02-05a / 05b / 05c / 05d: Tushare Moneyflow & F10 Retired
    # ------------------------------------------------------------------
    def test_u_m02_05a_f10_retired_and_provenance(self):
        rows = (
            _make_moneyflow_row(
                "000001.SZ",
                available_at=datetime(2026, 12, 3, 7, 30, 0, tzinfo=timezone.utc),
            ),
            _make_moneyflow_row(
                "000002.SZ",
                available_at=datetime(2026, 12, 3, 7, 35, 0, tzinfo=timezone.utc),
            ),
        )
        mf = ReadResult(
            rows=rows,
            quality="OK",
            source="stock_fund_flow_daily:tushare/moneyflow/order_size_flow",
            scope=Scope.all(),
            read_semantics="PIT",
        )
        scope = MarketScopeEvidence(
            scope_complete=True,
            legal_scope_members=frozenset({"000001.SZ", "000002.SZ"}),
            authority_source="AUTH",
            evidence_version="v1",
        )
        e08 = build_e08_sub_result(
            mf,
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_UTC,
            strict_pit=True,
            market_scope=scope,
            input_snapshot_ref="snap-mf-01",
        )
        self.assertEqual(FieldStatus.SOURCE_RETIRED, e08.f10_status)
        self.assertEqual(SubResultStatus.COMPLETE, e08.status)
        self.assertEqual(InputQuality.OK, e08.input_quality)
        self.assertEqual(("tushare-moneyflow-v1",), e08.tushare_source_versions)
        self.assertEqual(datetime(2026, 12, 3, 7, 30, 0, tzinfo=timezone.utc), e08.tushare_available_at_min)
        self.assertEqual(datetime(2026, 12, 3, 7, 35, 0, tzinfo=timezone.utc), e08.tushare_available_at_max)
        self.assertEqual("snap-mf-01", e08.tushare_input_snapshot_ref)
        self.assertTrue(any(d.code == "M02_F10_SOURCE_RETIRED" for d in e08.diagnostics))

    def test_u_m02_05b_mixed_five_rows_three_counters(self):
        rows = (
            _make_moneyflow_row("000001.SZ", buy_lg=Decimal("100"), sell_lg=Decimal("0"), buy_elg=Decimal("0"), sell_elg=Decimal("0")),
            _make_moneyflow_row("000002.SZ", buy_lg=Decimal("200"), sell_lg=Decimal("0"), buy_elg=Decimal("0"), sell_elg=Decimal("0")),
            _make_moneyflow_row("000003.SZ", source_quality="PARTIAL"),
            _make_moneyflow_row("000004.SZ", buy_lg=None),
            _make_moneyflow_row(
                "000005.SZ",
                available_at=datetime(2026, 12, 3, 9, 0, 0, tzinfo=timezone.utc),
            ),
        )
        mf = ReadResult(
            rows=rows,
            quality="OK",
            source="stock_fund_flow_daily:tushare/moneyflow/order_size_flow",
            scope=Scope.all(),
            read_semantics="PIT",
        )
        scope = MarketScopeEvidence(
            scope_complete=True,
            legal_scope_members=frozenset({"000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ"}),
            authority_source="AUTH",
            evidence_version="v1",
        )
        e08 = build_e08_sub_result(
            mf,
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_UTC,
            strict_pit=True,
            market_scope=scope,
        )
        self.assertEqual(Decimal("300"), e08.tushare_large_net_total_yuan)
        self.assertEqual(2, e08.tushare_valid_stock_count)
        self.assertEqual(2, e08.tushare_missing_stock_count)
        self.assertEqual(1, e08.tushare_excluded_post_cutoff_count)
        self.assertEqual(0, e08.tushare_scope_missing_stock_count)
        self.assertEqual(SubResultStatus.PARTIAL, e08.status)
        codes = {d.code for d in e08.diagnostics}
        self.assertIn("MONEYFLOW_SOURCE_QUALITY_NOT_OK", codes)
        self.assertIn("MONEYFLOW_COMPONENT_MISSING_OR_INVALID", codes)
        self.assertIn("M02_POST_CUTOFF_EXCLUDED", codes)

    def test_u_m02_05c_empty_valid_set_returns_none_unknown(self):
        cases = (
            (_make_moneyflow_row("000001.SZ", available_at=datetime(2026, 12, 3, 9, 0, 0, tzinfo=timezone.utc)),),
            (_make_moneyflow_row("000001.SZ", available_at=None, collected_at=datetime(2026, 12, 3, 7, 0, 0, tzinfo=timezone.utc)),),
            (_make_moneyflow_row("000001.SZ", source_quality="UNKNOWN"),),
            (_make_moneyflow_row("000001.SZ", buy_elg=None),),
        )
        scope = MarketScopeEvidence(
            scope_complete=True,
            legal_scope_members=frozenset({"000001.SZ"}),
            authority_source="AUTH",
            evidence_version="v1",
        )
        for rows in cases:
            mf = ReadResult(rows=rows, quality="OK", source="mf", scope=Scope.all(), read_semantics="PIT")
            e08 = build_e08_sub_result(
                mf,
                trade_date=TRADE_DAY,
                cutoff_at_utc=CUTOFF_UTC,
                strict_pit=True,
                market_scope=scope,
            )
            self.assertEqual(0, e08.tushare_valid_stock_count)
            self.assertIsNone(e08.tushare_large_net_total_yuan)
            self.assertEqual(SubResultStatus.UNKNOWN, e08.status)
            dec = synthesize_status(_make_complete_entries(e08=e08.status))
            self.assertEqual(CompositeStatus.UNKNOWN, dec.composite_status)
            self.assertEqual(PublishEligibility.WITHHELD, dec.publish_eligibility)
            self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, dec.result_usage)

    def test_u_m02_05d_valid_zero_offset_sum(self):
        rows = (
            _make_moneyflow_row("000001.SZ", buy_lg=Decimal("100"), sell_lg=Decimal("0"), buy_elg=Decimal("0"), sell_elg=Decimal("0")),
            _make_moneyflow_row("000002.SZ", buy_lg=Decimal("0"), sell_lg=Decimal("100"), buy_elg=Decimal("0"), sell_elg=Decimal("0")),
        )
        mf = ReadResult(rows=rows, quality="OK", source="mf", scope=Scope.all(), read_semantics="PIT")
        scope = MarketScopeEvidence(
            scope_complete=True,
            legal_scope_members=frozenset({"000001.SZ", "000002.SZ"}),
            authority_source="AUTH",
            evidence_version="v1",
        )
        e08 = build_e08_sub_result(
            mf,
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_UTC,
            strict_pit=True,
            market_scope=scope,
        )
        self.assertEqual(2, e08.tushare_valid_stock_count)
        self.assertEqual(Decimal("0"), e08.tushare_large_net_total_yuan)
        self.assertEqual(SubResultStatus.COMPLETE, e08.status)

    # ------------------------------------------------------------------
    # U-M02-06a / 06b: MA20 BLOCKED vs FAILED
    # ------------------------------------------------------------------
    def test_u_m02_06_ma20_blocked_and_failed(self):
        idx = _make_index_read(read_semantics="PIT")
        e01_blocked = build_e01_sub_result(
            idx, index_ids=("1:000001",), trade_date=TRADE_DAY, strict_pit=True, ma20_status=FieldStatus.BLOCKED
        )
        self.assertEqual(FieldStatus.BLOCKED, e01_blocked.ma20_status)
        self.assertEqual(SubResultStatus.PARTIAL, e01_blocked.status)
        self.assertTrue(any(d.code == "M02_M03_UNAVAILABLE" for d in e01_blocked.diagnostics))

        e01_failed = build_e01_sub_result(
            idx,
            index_ids=("1:000001",),
            trade_date=TRADE_DAY,
            strict_pit=True,
            ma20_status=FieldStatus.FAILED,
            ma20_reason="M02_M03_FAILED",
        )
        self.assertEqual(FieldStatus.FAILED, e01_failed.ma20_status)
        self.assertEqual(SubResultStatus.PARTIAL, e01_failed.status)
        self.assertTrue(any(d.code == "M02_M03_FAILED" for d in e01_failed.diagnostics))

        dec_failed = synthesize_status(
            _make_complete_entries(e01=SubResultStatus.PARTIAL, ma20=SubResultStatus.FAILED),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
        )
        self.assertEqual(CompositeStatus.PARTIAL, dec_failed.composite_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec_failed.publish_eligibility)
        self.assertEqual(ResultUsage.VALID_RESEARCH, dec_failed.result_usage)

    # ------------------------------------------------------------------
    # U-M02-07a / 07b / 07c / 07d: PIT Boundaries & Request Validation
    # ------------------------------------------------------------------
    def test_u_m02_07_pit_and_request_validation(self):
        mf_curr = ReadResult(
            rows=(_make_moneyflow_row("000001.SZ"),),
            quality="OK",
            source="mf",
            scope=Scope.all(),
            read_semantics="CURRENT_READ",
        )
        e08_curr = build_e08_sub_result(
            mf_curr,
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_UTC,
            strict_pit=True,
            market_scope=None,
        )
        self.assertEqual(SubResultStatus.UNKNOWN, e08_curr.status)
        self.assertIsNone(e08_curr.tushare_large_net_total_yuan)
        dec_b = synthesize_status(_make_complete_entries(e08=e08_curr.status))
        self.assertEqual(CompositeStatus.UNKNOWN, dec_b.composite_status)
        self.assertFalse(dec_b.all_core_unavailable)

        naive_req = MarketEnvironmentRequest(
            trade_date=TRADE_DAY,
            cutoff_at=datetime(2026, 12, 3, 16, 0, 0),
            index_ids=("1:000001",),
            purpose="M02_MARKET_ENV",
            run_id="r-naive",
        )
        out1 = validate_request(naive_req)
        self.assertIsNotNone(out1)
        self.assertIsNone(out1.composite)
        self.assertEqual("M02_INVALID_CUTOFF", out1.audit_record.failure_code)
        self.assertEqual(CompositeStatus.FAILED, out1.audit_record.composite_status)
        self.assertEqual(PublishEligibility.WITHHELD, out1.audit_record.publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out1.save_status)

        fake_aware_req = MarketEnvironmentRequest(
            trade_date=TRADE_DAY,
            cutoff_at=datetime(2026, 12, 3, 16, 0, 0, tzinfo=_NullOffsetTz()),
            index_ids=("1:000001",),
            purpose="M02_MARKET_ENV",
            run_id="r-fake-tz",
        )
        out2 = validate_request(fake_aware_req)
        self.assertIsNotNone(out2)
        self.assertEqual("M02_INVALID_CUTOFF", out2.audit_record.failure_code)

        unauth_req = MarketEnvironmentRequest(
            trade_date=TRADE_DAY,
            cutoff_at=CUTOFF_SH,
            index_ids=("1:000001",),
            purpose="M02_MARKET_ENV",
            run_id="r-unauth",
            strict_pit=False,
        )
        out3 = validate_request(unauth_req, allow_current_read=False)
        self.assertIsNotNone(out3)
        self.assertEqual("M02_CURRENT_READ_NOT_AUTHORIZED", out3.audit_record.failure_code)

        ok_req = MarketEnvironmentRequest(
            trade_date=TRADE_DAY,
            cutoff_at=CUTOFF_SH,
            index_ids=("1:000001",),
            purpose="M02_MARKET_ENV",
            run_id="r-ok",
        )
        self.assertTrue(ok_req.strict_pit)
        self.assertIsNone(validate_request(ok_req))

    # ------------------------------------------------------------------
    # U-M02-08a / 08b: M12 Save Failure Branches & Non-Revocation
    # ------------------------------------------------------------------
    def test_u_m02_08_handover_receipt_branches_and_non_revocation(self):
        e01, e02, e05, e08, prov = _make_complete_sub_results()
        ext_ok = (
            ExtReferenceSubResult("M02.E06.EXT_MOMENTUM", SubResultStatus.COMPLETE),
            ExtReferenceSubResult("M02.E07.EXT_SENTIMENT", SubResultStatus.COMPLETE),
        )
        for gaps, expected_pre_pub in (
            ((), PublishEligibility.PUBLISHABLE),
            (PHASE1A_STANDARD_DEFERRED_GAPS, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
        ):
            comp = assemble_composite(
                trade_date=TRADE_DAY,
                cutoff_at_utc=CUTOFF_UTC,
                run_id="run-save-test",
                rule_version="M02-v0.3",
                e01=e01,
                e02=e02,
                e05=e05,
                e08=e08,
                ext_references=ext_ok,
                deferred_gaps=gaps,
                provenance=prov,
                ma20_sub_status=SubResultStatus.COMPLETE,
            )
            self.assertEqual(CompositeStatus.COMPLETE, comp.composite_status)
            self.assertEqual(expected_pre_pub, comp.digest_publish_eligibility)
            pre_digest = comp.content_digest

            failure_cases = (
                ("exception", None, RuntimeError("m12 disk full"), "M02_M12_SAVE_FAILED"),
                (
                    "save_failed_status",
                    HandoverReceipt(SaveStatus.SAVE_FAILED, None, pre_digest, "DB_ERR"),
                    None,
                    "M02_M12_SAVE_FAILED",
                ),
                (
                    "blank_pinned_ref",
                    HandoverReceipt(SaveStatus.SAVED, "   ", pre_digest),
                    None,
                    "M02_M12_SAVE_FAILED",
                ),
                (
                    "digest_mismatch",
                    HandoverReceipt(SaveStatus.SAVED, "pin-001", "f" * 64),
                    None,
                    "M02_PINNED_VERSION_MISMATCH",
                ),
            )
            for label, receipt, exc, expected_code in failure_cases:
                out = apply_handover_receipt(comp, receipt, exception=exc)
                self.assertEqual(CompositeStatus.COMPLETE, out.composite.composite_status, label)
                self.assertEqual(expected_pre_pub, out.composite.digest_publish_eligibility, label)
                self.assertEqual(PublishEligibility.NOT_PUBLISHED, out.composite.publish_eligibility, label)
                self.assertEqual(SaveStatus.SAVE_FAILED, out.save_status, label)
                self.assertIsNone(out.pinned_version_ref, label)
                self.assertEqual(pre_digest, out.composite.content_digest, label)
                self.assertEqual(pre_digest, compute_content_digest(out.composite), label)
                self.assertTrue(
                    any(d.code == expected_code for d in out.handover_diagnostics),
                    label,
                )

        # U-M02-08b: M12HandoverPort exposes only append-only save_core_research
        public_methods = [m for m in dir(M12HandoverPort) if not m.startswith("_")]
        self.assertEqual(["save_core_research"], public_methods)

    # ------------------------------------------------------------------
    # U-M02-09a / 09b / 09c / 09d: Deferred Gaps Isolation
    # ------------------------------------------------------------------
    def test_u_m02_09_deferred_gaps_isolation(self):
        ids = [g.capability_id for g in PHASE1A_STANDARD_DEFERRED_GAPS]
        self.assertEqual(sorted(ids), ids)
        self.assertEqual(6, len(ids))

        for cap_id, status in (
            ("M02.E04.RELAY", SubResultStatus.BLOCKED),
            ("M02.E04.RELAY", SubResultStatus.UNKNOWN),
            ("M02.CORE_STOCKS", SubResultStatus.NOT_EVALUABLE),
            ("M02.PERSISTENCE", SubResultStatus.NOT_EVALUABLE),
            ("M02.PERSISTENCE", SubResultStatus.UNKNOWN),
            ("M02.PERSISTENCE", SubResultStatus.FAILED),
        ):
            gaps = tuple(
                replace(g, sub_result_status=status) if g.capability_id == cap_id else g
                for g in PHASE1A_STANDARD_DEFERRED_GAPS
            )
            dec = synthesize_status(_make_complete_entries(), deferred_gaps=gaps)
            self.assertEqual(CompositeStatus.COMPLETE, dec.composite_status)
            self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec.publish_eligibility)
            self.assertEqual(ResultUsage.VALID_RESEARCH, dec.result_usage)

    # ------------------------------------------------------------------
    # U-M02-10a / 10b: Deterministic Rerun Across Timezones & Run IDs
    # ------------------------------------------------------------------
    def test_u_m02_10a_10b_deterministic_rerun(self):
        e01, e02, e05, e08, prov = _make_complete_sub_results()
        comp1 = assemble_composite(
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_SH,
            run_id="run-1",
            rule_version="M02-v0.3",
            e01=e01,
            e02=replace(e02, shared_breadth_snapshot_id="snap-1"),
            e05=replace(e05, shared_breadth_snapshot_id="snap-1"),
            e08=e08,
            ext_references=default_ext_references(),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
            provenance=prov,
            ma20_sub_status=SubResultStatus.COMPLETE,
        )
        comp2 = assemble_composite(
            trade_date=TRADE_DAY,
            cutoff_at_utc=CUTOFF_UTC,
            run_id="run-2",
            rule_version="M02-v0.3",
            e01=e01,
            e02=replace(e02, shared_breadth_snapshot_id="snap-2"),
            e05=replace(e05, shared_breadth_snapshot_id="snap-2"),
            e08=e08,
            ext_references=default_ext_references(),
            deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
            provenance=prov,
            ma20_sub_status=SubResultStatus.COMPLETE,
        )
        self.assertEqual(comp1.content_digest, comp2.content_digest)
        out1 = apply_handover_receipt(
            comp1, HandoverReceipt(SaveStatus.SAVED, "pin-1", comp1.content_digest)
        )
        out2 = apply_handover_receipt(
            comp2, HandoverReceipt(SaveStatus.SAVED, "pin-2", comp2.content_digest)
        )
        self.assertEqual(SaveStatus.SAVED, out1.save_status)
        self.assertEqual(SaveStatus.SAVED, out2.save_status)
        self.assertEqual(out1.composite.content_digest, out2.composite.content_digest)

    # ------------------------------------------------------------------
    # U-M02-12a / 12b: EXT-HAOGE Hidden Flag & Partial/Not-Evaluable
    # ------------------------------------------------------------------
    def test_u_m02_12_ext_hidden_and_statuses(self):
        for ext_status in (SubResultStatus.PARTIAL, SubResultStatus.NOT_EVALUABLE):
            ext = ExtReferenceSubResult(
                capability_id="M02.E07.EXT_SENTIMENT",
                status=ext_status,
                internal_table_hidden_from_client=True,
            )
            self.assertTrue(ext.internal_table_hidden_from_client)
            dec = synthesize_status(
                _make_complete_entries(e07=ext_status),
                deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS,
            )
            self.assertEqual(CompositeStatus.PARTIAL, dec.composite_status)
            self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, dec.publish_eligibility)
            self.assertEqual(ResultUsage.VALID_RESEARCH, dec.result_usage)

    # ------------------------------------------------------------------
    # U-M02-13: Synthesis Framework Exception on Missing Core Capability
    # ------------------------------------------------------------------
    def test_u_m02_13_missing_core_capability_raises_value_error(self):
        incomplete_entries = (
            CapabilityStatusEntry("M02.E01.BASE", GateCategory.CORE_GATE, SubResultStatus.COMPLETE),
        )
        with self.assertRaises(ValueError):
            synthesize_status(incomplete_entries)

    # ------------------------------------------------------------------
    # U-M02-14: Scope.ALL Completeness & Anti-Circular Proof (H-02)
    # ------------------------------------------------------------------
    def test_u_m02_14_scope_completeness_and_anti_circular_proof(self):
        eq = _make_equity_read((Decimal("1.0"), Decimal("-1.0")), read_semantics="PIT")
        e02, e05 = build_e02_e05_sub_results(
            eq, trade_date=TRADE_DAY, strict_pit=True, market_scope=None, snapshot_id="snap-unproven"
        )
        self.assertFalse(e02.scope_complete)
        self.assertFalse(e05.scope_complete)
        self.assertEqual(SubResultStatus.PARTIAL, e02.status)
        self.assertEqual(InputQuality.PARTIAL, e02.input_quality)
        self.assertEqual(SubResultStatus.PARTIAL, e05.status)
        self.assertEqual(InputQuality.PARTIAL, e05.input_quality)
        self.assertTrue(any(d.code == "M02_SCOPE_COMPLETENESS_UNPROVEN" for d in e02.diagnostics))

        mf = ReadResult(
            rows=(_make_moneyflow_row("000001.SZ"), _make_moneyflow_row("000002.SZ")),
            quality="OK",
            source="mf",
            scope=Scope.all(),
            read_semantics="PIT",
        )
        e08_unproven = build_e08_sub_result(
            mf, trade_date=TRADE_DAY, cutoff_at_utc=CUTOFF_UTC, strict_pit=True, market_scope=None
        )
        self.assertFalse(e08_unproven.scope_complete)
        self.assertIsNone(e08_unproven.tushare_scope_missing_stock_count)
        self.assertEqual(SubResultStatus.PARTIAL, e08_unproven.status)
        self.assertEqual(InputQuality.PARTIAL, e08_unproven.input_quality)
        self.assertTrue(any(d.code == "M02_SCOPE_COMPLETENESS_UNPROVEN" for d in e08_unproven.diagnostics))

        scope3 = MarketScopeEvidence(
            scope_complete=True,
            legal_scope_members=frozenset({"000001.SZ", "000002.SZ", "000003.SZ"}),
            authority_source="AUTH",
            evidence_version="v1",
        )
        e08_missing = build_e08_sub_result(
            mf, trade_date=TRADE_DAY, cutoff_at_utc=CUTOFF_UTC, strict_pit=True, market_scope=scope3
        )
        self.assertEqual(2, e08_missing.tushare_valid_stock_count)
        self.assertEqual(0, e08_missing.tushare_missing_stock_count)
        self.assertEqual(1, e08_missing.tushare_scope_missing_stock_count)
        self.assertEqual(SubResultStatus.PARTIAL, e08_missing.status)
        self.assertTrue(any(d.code == "M02_SCOPE_COVERAGE_INCOMPLETE" for d in e08_missing.diagnostics))

        scope1 = MarketScopeEvidence(
            scope_complete=True,
            legal_scope_members=frozenset({"000001.SZ"}),
            authority_source="AUTH",
            evidence_version="v1",
        )
        e08_extra = build_e08_sub_result(
            mf, trade_date=TRADE_DAY, cutoff_at_utc=CUTOFF_UTC, strict_pit=True, market_scope=scope1
        )
        self.assertEqual(SubResultStatus.UNKNOWN, e08_extra.status)
        self.assertIsNone(e08_extra.tushare_large_net_total_yuan)
        self.assertTrue(any(d.code == "EXTRA_SCOPE_MEMBER" for d in e08_extra.diagnostics))

    # ------------------------------------------------------------------
    # P1 Targeted Fix: Trading Calendar Admission Gate
    # ------------------------------------------------------------------
    def test_calendar_admission_gate_all_branches_and_zero_core_reads_on_reject(self):
        def _cal_row(
            *,
            exchange: str = "SSE",
            trade_date: date = TRADE_DAY,
            is_open: bool = True,
        ) -> CalendarRow:
            return CalendarRow(
                exchange=exchange,
                trade_date=trade_date,
                is_open=is_open,
                prev_trade_date=date(2026, 12, 2),
                next_trade_date=date(2026, 12, 4),
                loaded_at=None,
            )

        req = MarketEnvironmentRequest(
            trade_date=TRADE_DAY,
            cutoff_at=CUTOFF_UTC,
            index_ids=("1:000001",),
            purpose="M02_MARKET_ENV",
            run_id="r-cal-gate",
        )

        # Minimal read-only port recording downstream core read counts
        class _CalendarGatePort:
            def __init__(self, cal_res: ReadResult[CalendarRow]):
                self._cal_res = cal_res
                self.core_calls: list[str] = []

            def read_calendar(self, *, exchange, start_date, end_date, purpose):
                return self._cal_res

            def read_index_daily(self, *, start_date, end_date, scope, purpose):
                self.core_calls.append("read_index_daily")
                return _make_index_read(read_semantics="PIT", quality="OK")

            def read_equity_daily(self, *, start_date, end_date, scope, purpose, strict_pit=False):
                self.core_calls.append("read_equity_daily")
                return _make_equity_read((Decimal("1.0"), Decimal("-1.0")), read_semantics="PIT")

            def read_moneyflow(self, *, start_date, end_date, scope, purpose):
                self.core_calls.append("read_moneyflow")
                return ReadResult(
                    rows=(_make_moneyflow_row("000001.SZ"),),
                    quality="OK",
                    source="mf",
                    scope=Scope.all(),
                    read_semantics="PIT",
                )

        # 1. Open SSE trading day with quality=OK -> admitted, proceeds to core reads
        cal_open = ReadResult(
            rows=(_cal_row(is_open=True),),
            quality="OK",
            source="trade_calendar",
            scope=Scope.ids("SSE"),
        )
        self.assertIsNone(evaluate_calendar_gate(req, cal_open))
        open_port = _CalendarGatePort(cal_open)
        open_out = run_market_environment(req, m01=open_port, m12=None)
        self.assertIsNotNone(open_out.composite)
        self.assertIsNone(open_out.audit_record)
        self.assertEqual(
            ["read_index_daily", "read_equity_daily", "read_moneyflow"],
            open_port.core_calls,
        )

        # 2. Confirmed closed SSE non-trading day -> NOT_EVALUABLE, zero core reads
        cal_closed = ReadResult(
            rows=(_cal_row(is_open=False),),
            quality="OK",
            source="trade_calendar",
            scope=Scope.ids("SSE"),
            diagnostics=(Diagnostic("CAL_HOLIDAY", "weekend or holiday"),),
        )
        closed_port = _CalendarGatePort(cal_closed)
        closed_out = run_market_environment(req, m01=closed_port, m12=None)
        self.assertIsNone(closed_out.composite)
        self.assertIsNotNone(closed_out.audit_record)
        self.assertEqual(CompositeStatus.NOT_EVALUABLE, closed_out.audit_record.composite_status)
        self.assertEqual("M02_NON_TRADING_DAY", closed_out.audit_record.failure_code)
        self.assertEqual(PublishEligibility.WITHHELD, closed_out.audit_record.publish_eligibility)
        self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, closed_out.audit_record.result_usage)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, closed_out.save_status)
        self.assertTrue(any(d.code == "CAL_HOLIDAY" for d in closed_out.audit_record.diagnostics))
        self.assertEqual([], closed_port.core_calls)

        # 3-7. All fail-closed UNKNOWN cases (must NOT convert to FAILED, preserve original diagnostics, zero core reads)
        orig_diag = Diagnostic("UPSTREAM_CAL_WARN", "original calendar diagnostic")
        reject_cases = (
            (
                "empty_rows",
                ReadResult(
                    rows=(),
                    quality="OK",
                    source="trade_calendar",
                    scope=Scope.ids("SSE"),
                    diagnostics=(orig_diag,),
                ),
                "M02_CALENDAR_MISSING",
            ),
            (
                "unknown_quality_with_row",
                ReadResult(
                    rows=(_cal_row(is_open=True),),
                    quality="UNKNOWN",
                    source="trade_calendar",
                    scope=Scope.ids("SSE"),
                    diagnostics=(orig_diag,),
                ),
                "M02_CALENDAR_UNAVAILABLE",
            ),
            (
                "partial_quality_with_open_row",
                ReadResult(
                    rows=(_cal_row(is_open=True),),
                    quality="PARTIAL",
                    source="trade_calendar",
                    scope=Scope.ids("SSE"),
                    diagnostics=(orig_diag,),
                ),
                "M02_CALENDAR_UNAVAILABLE",
            ),
            (
                "duplicate_or_conflicting_rows",
                ReadResult(
                    rows=(_cal_row(is_open=True), _cal_row(is_open=False)),
                    quality="OK",
                    source="trade_calendar",
                    scope=Scope.ids("SSE"),
                    diagnostics=(orig_diag,),
                ),
                "M02_CALENDAR_CONFLICT",
            ),
            (
                "wrong_exchange",
                ReadResult(
                    rows=(_cal_row(exchange="SZSE", is_open=True),),
                    quality="OK",
                    source="trade_calendar",
                    scope=Scope.ids("SSE"),
                    diagnostics=(orig_diag,),
                ),
                "M02_CALENDAR_INVALID_RECORD",
            ),
            (
                "wrong_trade_date",
                ReadResult(
                    rows=(_cal_row(trade_date=date(2026, 12, 2), is_open=True),),
                    quality="OK",
                    source="trade_calendar",
                    scope=Scope.ids("SSE"),
                    diagnostics=(orig_diag,),
                ),
                "M02_CALENDAR_INVALID_RECORD",
            ),
        )
        for label, cal_res, expected_code in reject_cases:
            port = _CalendarGatePort(cal_res)
            out = run_market_environment(req, m01=port, m12=None)
            self.assertIsNone(out.composite, label)
            self.assertIsNotNone(out.audit_record, label)
            self.assertEqual(CompositeStatus.UNKNOWN, out.audit_record.composite_status, label)
            self.assertEqual(expected_code, out.audit_record.failure_code, label)
            self.assertEqual(PublishEligibility.WITHHELD, out.audit_record.publish_eligibility, label)
            self.assertEqual(ResultUsage.AUDIT_RECORD_ONLY, out.audit_record.result_usage, label)
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status, label)
            self.assertIn(orig_diag, out.audit_record.diagnostics, label)
            self.assertEqual([], port.core_calls, label)


if __name__ == "__main__":
    unittest.main()
