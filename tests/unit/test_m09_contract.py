"""Pure-function unit acceptance tests for M09 Contract v0.1.1 (U-M09-01 .. U-M09-12).

Strictly zero mocks, zero stubs, zero fake port doubles, zero fallback logic:
all tests pass pure immutable typed dataclasses into deterministic M09 pure
functions and verify exact Contract §3, §4, §6.1 & Golden Vector specifications.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone, tzinfo
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m09 import (
    BELIEF_PROXY_USAGE_MODE,
    DEPENDENCY_NONE,
    DIGEST_SCHEMA_VERSION,
    F10_RETIRED_STATUS,
    M09_AP_R7_NOT_LIVE_OR_BLOCKED,
    M09_BELIEF_REF_NOT_PROVIDED_OR_UNPUBLISHED,
    M09_BELIEF_REF_REJECTED_BINDING_MISMATCH,
    M09_CALENDAR_EXCHANGE_BLOCKED,
    M09_CALENDAR_READ_FAILED,
    M09_CALENDAR_UNKNOWN,
    M09_CUTOFF_ORDER_VIOLATION,
    M09_E2_EXCLUDED_DISALLOWED_PUBLISH,
    M09_E2_EXCLUDED_INVALID_COMPARISON_DIM,
    M09_E2_EXCLUDED_OLD_SCOPE,
    M09_E2_INSUFFICIENT_COMPARABLE_MAINLINES,
    M09_E2_MISSING_LIVE_MAINLINE,
    M09_E5_DISCONTINUITY_GAP_DETECTED,
    M09_E5_EFFECTIVE_VERSION_CONFLICT,
    M09_E5_HISTORY_READ_UNKNOWN,
    M09_E5_INVALID_WINDOW_OR_REF,
    M09_E5_ZERO_ELIGIBLE_HISTORY,
    M09_EMPTY_VERIFIED_SCOPE,
    M09_FORBIDDEN_INPUT_DETECTED,
    M09_INVALID_CUTOFF,
    M09_INVALID_REQUEST_CONTEXT,
    M09_INVARIANT_VIOLATION,
    M09_LIVE_OR_SCOPE_UNKNOWN,
    M09_LIVE_SNAPSHOT_READ_FAILED,
    M09_M01_DF07_BLOCKED,
    M09_M12_SAVE_FAILED,
    M09_MARKET_CLOSED,
    M09_OPEN_ITEMS,
    M09_OPEN_RULE_TBD,
    M09_PINNED_VERSION_MISMATCH,
    M09_R1_FORM_B_RULE_TBD,
    M09_R1_PIERCE_ONLY_REQUIRES_ANALYST,
    M09_R2_BENCHMARK_BASIS_MISMATCH,
    M09_R2_COVERAGE_INSUFFICIENT_OR_ZERO_DENOM,
    M09_R2_EXTREME_OBSERVATION_AWAITING_TONY,
    M09_R2_INVALID_COUNT_OR_DENOM,
    M09_R2_LIMIT_UP_COUNT_UNKNOWN,
    M09_R2_M02_BENCHMARK_FAILED_PATH_A_PRESERVED,
    M09_R2_PATH_B_RULE_TBD,
    M09_R2_RELATIVE_BENCHMARK_MISSING,
    M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN,
    M09_STUDY_VERSION_CONFLICT,
    M09_THEME_SERIES_UNAVAILABLE,
    M09_TRANSITION_COMPARISON_UNAPPROVED,
    M09_UPSTREAM_READ_FAILED,
    M09_ZERO_LIVE_DAY,
    M10_POST_STAGE_FORBIDDEN,
    M10_PRE_STAGE_ALLOWED,
    READ_SEMANTICS_PHASE1A,
    RULE_VERSION_DEFAULT,
    BeliefRefStatus,
    CalendarDayView,
    ComparisonDimensionEvidence,
    CrossMainlineComparisonRequest,
    CrossMainlineComparisonResult,
    FadeR1StructuralRequest,
    FadeR1StructuralResult,
    FadeR2SentimentRequest,
    FadeR2SentimentResult,
    FormalZhongjunAnchorRef,
    HistoricalE1DaySlice,
    HistoricalE1SeriesReadResult,
    HistoryDayRecordClass,
    LeaderAnchorStatus,
    LeaderFourState,
    LiveAdmissionStatus,
    LiveScopeEntryView,
    M01MainlineFactsView,
    M02MarketEnvView,
    M03TechnicalEvidenceView,
    M09E1PureInputs,
    M09E2PureInputs,
    M09E3PureInputs,
    M09E4PureInputs,
    M09E5PureInputs,
    M09EntryKind,
    M09HandoverReceipt,
    M10PreRoleFactsView,
    MainlinePersistenceRequest,
    MainlinePersistenceResult,
    OptionalBeliefAssetView,
    OptionalTransitionComparisonView,
    OptionalTransitionStatus,
    PinnedE1ReadResult,
    PinnedLiveSnapshotReadResult,
    PrimacyComparisonFacts,
    R1FormAStructuralState,
    R1FormBObservationState,
    R1NextStepAuthority,
    R1SignalLayer,
    R2ConfirmationAuthority,
    R2CoverageState,
    R2PathBState,
    R2SignalLayer,
    SingleMainlineCycleRequest,
    SingleMainlineCycleResult,
    ZhongjunAnchorSetStatus,
)
from engines.theme_engine.m09_mainline_cycle import (
    apply_handover_receipt,
    canonical_digest_preimage,
    compute_content_digest,
    derive_study_version,
    enforce_m09_invariants,
    evaluate_cross_mainline_comparison_from_inputs,
    evaluate_fade_r1_structural_from_inputs,
    evaluate_fade_r2_sentiment_from_inputs,
    evaluate_mainline_persistence_from_inputs,
    evaluate_r1_r2_joint_non_veto,
    evaluate_single_mainline_cycle_from_inputs,
    resolve_e1_20_cell,
    resolve_e2_18_cell,
    resolve_e3_18_cell,
    resolve_e4_16_cell,
    verify_m09_digest,
    verify_m09_invariants,
)


TZ_SH = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
CUTOFF_SH = datetime(2026, 12, 3, 16, 30, 0, tzinfo=TZ_SH)
CUTOFF_UTC = datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc)
CUTOFF_FUTURE = datetime(2026, 12, 3, 17, 0, 0, tzinfo=TZ_SH)
LIVE_SNAP_V1 = "m12:live:20261203:v1"
ML1 = "ML-2026-001"
ML2 = "ML-2026-002"
ML3 = "ML-2026-003"
SCOPE1 = "scope-ml001-20261203-v1"
SCOPE2 = "scope-ml002-20261203-v1"
SCOPE3 = "scope-ml003-20261203-v1"
M02_REF = "m12:m02:20261203:v1"
M03_REF = "m12:m03:20261203:ML-2026-001:v1"
M10A_REF = "m12:m10a:20261203:ML-2026-001:v1"
M06_REF = "m12:m06:20261203:ML-2026-001:v1"
M07_REF = "m12:m07:20261203:ML-2026-001:v1"
PURPOSE = "M09_UNIT_TEST"

GV1_EXPECTED_BYTES = 4460
GV1_EXPECTED_SHA256 = (
    "d0b7a2542a6b50b83d7802c789e91437b934dd381052eb00ed2bde5269fd49a5"
)
GV2_EXPECTED_BYTES = 2803
GV2_EXPECTED_SHA256 = (
    "9e1d4868d2cb3ed5e7dba1de8811ba01dedeabb3628020fa5a031a9e535c5e7a"
)


class _NullOffsetTz(tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NULL_OFFSET"


def _cal_open(
    day: date = DAY,
    open_window: tuple[date, ...] = (),
    exchange: str = "SSE",
) -> CalendarDayView:
    return CalendarDayView(
        read_status=ArtifactStatus.COMPLETE,
        exchange=exchange,
        trade_date=day,
        is_open=True,
        open_trading_dates_window=open_window,
    )


def _members(n: int) -> tuple[str, ...]:
    return tuple(f"6000{i:02d}.SH" for i in range(1, n + 1))


def _live_snap(
    entries: tuple[LiveScopeEntryView, ...] | None = None,
    *,
    version: str = LIVE_SNAP_V1,
    day: date = DAY,
    cutoff: datetime = CUTOFF_SH,
    read_status: ArtifactStatus = ArtifactStatus.COMPLETE,
) -> PinnedLiveSnapshotReadResult:
    if entries is None:
        entries = (
            LiveScopeEntryView(
                mainline_id=ML1,
                is_live_existing=True,
                scope_version=SCOPE1,
                member_stock_ids=_members(20),
                member_root_ids=("ROOT-A",),
            ),
        )
    return PinnedLiveSnapshotReadResult(
        read_status=read_status,
        live_snapshot_version=version,
        trade_date=day,
        cutoff_at=cutoff,
        read_semantics=READ_SEMANTICS_PHASE1A,
        live_entries=entries,
    )


def _m01_e1_gv1() -> M01MainlineFactsView:
    return M01MainlineFactsView(
        read_status=ArtifactStatus.COMPLETE,
        trade_date=DAY,
        read_semantics=READ_SEMANTICS_PHASE1A,
        breadth_status=ArtifactStatus.COMPLETE,
        member_count=20,
        adv_count=14,
        dec_count=5,
        flat_count=1,
        big_loss_count=1,
        tushare_large_net_yuan="125000000.5",
        f10_source_status=F10_RETIRED_STATUS,
        df07_limit_status=ArtifactStatus.COMPLETE,
        limit_up_count=2,
        limit_down_count=0,
        high_amount_members_perf_ref="m01:high_amount:20261203:ML-2026-001",
        broad_member_decline_ref="m01:breadth:20261203:ML-2026-001",
        institutional_evidence_refs=("m01:flow:tushare:20261203:ML-2026-001",),
        speculative_evidence_refs=("m01:df07:20261203:ML-2026-001",),
    )


def _m02_gv1(*, cutoff: datetime = CUTOFF_SH) -> M02MarketEnvView:
    return M02MarketEnvView(
        read_status=ArtifactStatus.COMPLETE,
        pinned_version_ref=M02_REF,
        save_status=SaveStatus.SAVED,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        artifact_status=ArtifactStatus.PARTIAL,
        trade_date=DAY,
        cutoff_at=cutoff,
        read_semantics=READ_SEMANTICS_PHASE1A,
        summary_ref="m12:m02:20261203:v1:summary",
        market_belief_context_ref=M02_REF,
    )


def _m10a_gv1(
    *,
    source_stage: str = M10_PRE_STAGE_ALLOWED,
    leader_status: LeaderAnchorStatus = LeaderAnchorStatus.FORMAL_ANCHOR_PRESENT,
    leader_id: str | None = "600001.SH",
    leader_four_state: LeaderFourState | None = LeaderFourState.OLD_LEADER_VALID,
    zj_status: ZhongjunAnchorSetStatus = ZhongjunAnchorSetStatus.NO_FORMAL_ZHONGJUN,
    zj_anchors: tuple[FormalZhongjunAnchorRef, ...] = (),
    candidates: tuple[str, ...] = ("600519.SH",),
) -> M10PreRoleFactsView:
    return M10PreRoleFactsView(
        read_status=ArtifactStatus.COMPLETE,
        pinned_version_ref=M10A_REF,
        save_status=SaveStatus.SAVED,
        publish_eligibility=PublishEligibility.PUBLISHABLE,
        artifact_status=ArtifactStatus.COMPLETE,
        source_stage=source_stage,
        mainline_id=ML1,
        scope_version=SCOPE1,
        trade_date=DAY,
        cutoff_at=CUTOFF_SH,
        read_semantics=READ_SEMANTICS_PHASE1A,
        leader_anchor_status=leader_status,
        prior_formal_leader_id=leader_id,
        leader_four_state=leader_four_state,
        formal_zhongjun_anchor_set_status=zj_status,
        formal_zhongjun_anchors=zj_anchors,
        unconfirmed_candidate_stock_ids=candidates,
    )


def _req_e1(
    *,
    cutoff: datetime = CUTOFF_SH,
    run_id: str = "run-e1-01",
    exchange: str = "SSE",
    mainline_id: str = ML1,
    read_semantics: str = READ_SEMANTICS_PHASE1A,
    live_snapshot_version: str = LIVE_SNAP_V1,
    m02_ref: str | None = M02_REF,
    m03_ref: str | None = None,
    m10_ref: str | None = M10A_REF,
    m06_ref: str | None = None,
    m07_ref: str | None = None,
    study_version: str | None = "m09-e1-20261203-ML-2026-001-v1",
    persist_to_m12: bool = False,
) -> SingleMainlineCycleRequest:
    return SingleMainlineCycleRequest(
        trade_date=DAY,
        cutoff_at=cutoff,
        run_id=run_id,
        purpose=PURPOSE,
        exchange=exchange,
        mainline_id=mainline_id,
        live_snapshot_version=live_snapshot_version,
        m02_pinned_version_ref=m02_ref,
        m03_pinned_version_ref=m03_ref,
        m10_pre_pinned_version_ref=m10_ref,
        m06_pinned_version_ref=m06_ref,
        m07_pinned_version_ref=m07_ref,
        read_semantics=read_semantics,
        rule_version=RULE_VERSION_DEFAULT,
        study_version=study_version,
        persist_to_m12=persist_to_m12,
    )


def _make_admitted_e1_for_e2(
    ml_id: str,
    scope_ver: str,
    e1_ref: str,
    *,
    artifact_status: ArtifactStatus = ArtifactStatus.COMPLETE,
    publish_eligibility: PublishEligibility = PublishEligibility.PUBLISHABLE,
    style_status: ArtifactStatus = ArtifactStatus.COMPLETE,
    turnover_dim: ComparisonDimensionEvidence | None = None,
    inflow_dim: ComparisonDimensionEvidence | None = None,
    breadth_dim: ComparisonDimensionEvidence | None = None,
    cutoff: datetime = CUTOFF_SH,
) -> SingleMainlineCycleResult:
    """Build a genuine immutable SingleMainlineCycleResult DTO for E2 testing."""

    base_out = evaluate_single_mainline_cycle_from_inputs(
        _req_e1(
            mainline_id=ml_id,
            study_version=e1_ref,
            cutoff=cutoff,
            m10_ref=f"m12:m10a:20261203:{ml_id}:v1",
        ),
        M09E1PureInputs(
            calendar=_cal_open(),
            live_snapshot=_live_snap(
                (LiveScopeEntryView(ml_id, True, scope_ver, _members(20)),)
            ),
            m01_facts=_m01_e1_gv1(),
            m02_env=_m02_gv1(cutoff=cutoff),
            m10_pre=replace(
                _m10a_gv1(),
                pinned_version_ref=f"m12:m10a:20261203:{ml_id}:v1",
                mainline_id=ml_id,
                scope_version=scope_ver,
                cutoff_at=cutoff,
            ),
        ),
    )
    assert isinstance(base_out.artifact, SingleMainlineCycleResult)
    art = base_out.artifact
    assert art.multi_axis_state is not None
    assert art.evidence_layer is not None

    t_dim = turnover_dim or ComparisonDimensionEvidence(
        status=ArtifactStatus.COMPLETE,
        evidence_ref=f"m01:turnover:20261203:{ml_id}",
        basis_id="M01_TURNOVER_DENSITY_V1",
        value_str="0.42",
    )
    c_dim = inflow_dim or ComparisonDimensionEvidence(
        status=ArtifactStatus.COMPLETE,
        evidence_ref=f"m01:inflow:20261203:{ml_id}",
        basis_id="M01_CAPITAL_CONTINUITY_V1",
        value_str="0.65",
    )
    b_dim = breadth_dim or ComparisonDimensionEvidence(
        status=ArtifactStatus.COMPLETE,
        evidence_ref=f"m01:breadth:20261203:{ml_id}",
        basis_id="M01_BREADTH_ADV_DEC_FLAT_V1",
        value_str="0.7",
    )

    updated_ma = replace(
        art.multi_axis_state,
        single_line_style_axis=replace(
            art.multi_axis_state.single_line_style_axis,
            status=style_status,
        ),
    )
    updated_ev = replace(
        art.evidence_layer,
        primacy_comparison_facts=PrimacyComparisonFacts(
            turnover_activity_density=t_dim,
            capital_inflow_continuity=c_dim,
            upward_breadth=b_dim,
        ),
    )
    updated = replace(
        art,
        artifact_status=artifact_status,
        digest_publish_eligibility=publish_eligibility,
        publish_eligibility=publish_eligibility,
        multi_axis_state=updated_ma,
        evidence_layer=updated_ev,
    )
    return replace(updated, content_digest=compute_content_digest(updated))


class M09ContractUnitTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # U-M09-01: Admission, AP-R7, forbidden sources, CURRENT_READ, cutoff, SSE
    # ------------------------------------------------------------------
    def test_u_m09_01_admission_ap_r7_forbidden_cutoff_and_sse(self) -> None:
        # Registered OPEN-M09-01..11 preserved verbatim
        self.assertEqual(11, len(M09_OPEN_ITEMS))
        self.assertEqual(
            [f"OPEN-M09-{i:02d}" for i in range(1, 12)],
            [item[0] for item in M09_OPEN_ITEMS],
        )

        # (a1) Valid LIVE_EXISTING admitted into Stage B
        out_ok = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=_m10a_gv1(),
            ),
        )
        assert isinstance(out_ok.artifact, SingleMainlineCycleResult)
        self.assertEqual(
            LiveAdmissionStatus.ADMITTED_LIVE_EXISTING,
            out_ok.artifact.live_admission_status,
        )
        self.assertEqual(READ_SEMANTICS_PHASE1A, out_ok.artifact.read_semantics)

        # (a2) Unconfirmed nomination / Root-only / exited non-Live -> BLOCKED
        snap_not_live = _live_snap(
            (
                LiveScopeEntryView(
                    mainline_id=ML1,
                    is_live_existing=False,
                    scope_version=SCOPE1,
                    member_stock_ids=_members(5),
                ),
            )
        )
        out_not_live = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(calendar=_cal_open(), live_snapshot=snap_not_live),
        )
        assert out_not_live.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_not_live.artifact.artifact_status)
        self.assertEqual(
            PublishEligibility.WITHHELD, out_not_live.artifact.digest_publish_eligibility
        )
        self.assertIn(
            M09_AP_R7_NOT_LIVE_OR_BLOCKED,
            {d.code for d in out_not_live.artifact.diagnostics},
        )

        # (a3) 0 Live day -> NOT_EVALUABLE (legal empty)
        out_zero_live = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(calendar=_cal_open(), live_snapshot=_live_snap(())),
        )
        assert out_zero_live.artifact is not None
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE, out_zero_live.artifact.artifact_status
        )
        self.assertIn(M09_ZERO_LIVE_DAY, {d.code for d in out_zero_live.artifact.diagnostics})

        # (a4) Market closed -> NOT_EVALUABLE
        cal_closed = CalendarDayView(ArtifactStatus.COMPLETE, "SSE", DAY, False)
        out_closed = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(), M09E1PureInputs(calendar=cal_closed)
        )
        assert out_closed.artifact is not None
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE, out_closed.artifact.artifact_status
        )
        self.assertEqual(
            LiveAdmissionStatus.NOT_EVALUABLE_MARKET_CLOSED,
            out_closed.artifact.live_admission_status,
        )
        self.assertIn(M09_MARKET_CLOSED, {d.code for d in out_closed.artifact.diagnostics})

        # (a5) Legal 0-member Scope -> NOT_EVALUABLE
        snap_empty_scope = _live_snap(
            (LiveScopeEntryView(ML1, True, SCOPE1, ()),)
        )
        out_empty_scope = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(calendar=_cal_open(), live_snapshot=snap_empty_scope),
        )
        assert out_empty_scope.artifact is not None
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE, out_empty_scope.artifact.artifact_status
        )
        self.assertIn(
            M09_EMPTY_VERIFIED_SCOPE, {d.code for d in out_empty_scope.artifact.diagnostics}
        )

        # (a6) Live snapshot UNKNOWN or target Scope missing -> UNKNOWN (NEVER treated as legal empty!)
        out_snap_unk = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(read_status=ArtifactStatus.UNKNOWN),
            ),
        )
        assert out_snap_unk.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_snap_unk.artifact.artifact_status)
        self.assertIn(
            M09_LIVE_OR_SCOPE_UNKNOWN, {d.code for d in out_snap_unk.artifact.diagnostics}
        )

        snap_scope_missing = _live_snap(
            (
                LiveScopeEntryView(ML1, True, None, ()),
                LiveScopeEntryView(ML2, True, SCOPE2, _members(10)),
            )
        )
        out_scope_unk = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(mainline_id=ML1),
            M09E1PureInputs(calendar=_cal_open(), live_snapshot=snap_scope_missing),
        )
        assert out_scope_unk.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_scope_unk.artifact.artifact_status)
        self.assertIn(
            M09_LIVE_OR_SCOPE_UNKNOWN, {d.code for d in out_scope_unk.artifact.diagnostics}
        )
        # Healthy sibling ML2 in the same snapshot is NOT blocked by ML1's missing scope
        out_ml2_ok = evaluate_fade_r1_structural_from_inputs(
            FadeR1StructuralRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="run-ml2",
                purpose=PURPOSE,
                exchange="SSE",
                mainline_id=ML2,
                live_snapshot_version=LIVE_SNAP_V1,
                m03_pinned_version_ref=None,
                persist_to_m12=False,
            ),
            M09E3PureInputs(calendar=_cal_open(), live_snapshot=snap_scope_missing),
        )
        assert out_ml2_ok.artifact is not None
        self.assertEqual(
            LiveAdmissionStatus.ADMITTED_LIVE_EXISTING,
            out_ml2_ok.artifact.live_admission_status,
        )

        # (a7) P1 calendar / live_snapshot FAILED -> artifact=None, job_status=FAILED, WITHHELD
        out_cal_fail = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=CalendarDayView(ArtifactStatus.FAILED, "SSE", DAY, None)
            ),
        )
        self.assertIsNone(out_cal_fail.artifact)
        self.assertEqual(ArtifactStatus.FAILED, out_cal_fail.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_cal_fail.publish_eligibility)
        self.assertIn(
            M09_CALENDAR_READ_FAILED,
            {d.code for d in out_cal_fail.handover_diagnostics},
        )
        out_snap_fail = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(read_status=ArtifactStatus.FAILED),
            ),
        )
        self.assertIsNone(out_snap_fail.artifact)
        self.assertEqual(ArtifactStatus.FAILED, out_snap_fail.job_status)
        self.assertIn(
            M09_LIVE_SNAPSHOT_READ_FAILED,
            {d.code for d in out_snap_fail.handover_diagnostics},
        )

        # (b) Forbidden inputs hard interception -> BLOCKED + M09_FORBIDDEN_INPUT_DETECTED
        for label, payload in (
            ("yesterday_cycle", {"prior_cycle_state": "fermentation"}),
            ("fade_lock", {"fade_lock": True}),
            ("cumulative_level", {"cumulative_level": 3}),
            ("m10_post", {"rc-08b_post_cycle": "m12:m10b:v1"}),
            ("m06_reeval", {"trigger_m06_reeval": True}),
            ("jiuyan_raw35", {"raw[35]": "secret"}),
            ("llm_alive", {"final_mainline_alive": True}),
        ):
            with self.subTest(forbidden=label):
                out_forb = evaluate_single_mainline_cycle_from_inputs(
                    _req_e1(),
                    M09E1PureInputs(
                        calendar=_cal_open(),
                        live_snapshot=_live_snap(),
                        injected_payload=payload,
                    ),
                )
                assert out_forb.artifact is not None
                self.assertEqual(ArtifactStatus.BLOCKED, out_forb.artifact.artifact_status)
                self.assertIn(
                    M09_FORBIDDEN_INPUT_DETECTED,
                    {d.code for d in out_forb.artifact.diagnostics},
                )

        # M10 RC-08b stage directly rejected
        out_rc08b = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=_m10a_gv1(source_stage=M10_POST_STAGE_FORBIDDEN),
            ),
        )
        assert out_rc08b.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_rc08b.artifact.artifact_status)
        self.assertIn(
            M09_FORBIDDEN_INPUT_DETECTED,
            {d.code for d in out_rc08b.artifact.diagnostics},
        )

        # (c) STRICT_PIT, naive cutoff, null-offset tz, implicit latest, non-SSE, cutoff inversion -> BLOCKED
        out_pit = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(read_semantics="STRICT_PIT"), M09E1PureInputs()
        )
        assert out_pit.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_pit.artifact.artifact_status)
        self.assertEqual(READ_SEMANTICS_PHASE1A, out_pit.artifact.read_semantics)
        self.assertIn(
            M09_INVALID_REQUEST_CONTEXT, {d.code for d in out_pit.artifact.diagnostics}
        )

        for bad_cut in (
            datetime(2026, 12, 3, 16, 30, 0),
            datetime(2026, 12, 3, 16, 30, 0, tzinfo=_NullOffsetTz()),
        ):
            out_cut = evaluate_single_mainline_cycle_from_inputs(
                _req_e1(cutoff=bad_cut), M09E1PureInputs()
            )
            assert out_cut.artifact is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_cut.artifact.artifact_status)
            self.assertIn(
                M09_INVALID_CUTOFF, {d.code for d in out_cut.artifact.diagnostics}
            )

        out_latest = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(live_snapshot_version="latest"), M09E1PureInputs()
        )
        assert out_latest.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_latest.artifact.artifact_status)
        self.assertIn(
            M09_INVALID_REQUEST_CONTEXT,
            {d.code for d in out_latest.artifact.diagnostics},
        )

        out_szse = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(exchange="SZSE"), M09E1PureInputs(calendar=_cal_open(exchange="SZSE"))
        )
        assert out_szse.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_szse.artifact.artifact_status)
        self.assertIn(
            M09_CALENDAR_EXCHANGE_BLOCKED,
            {d.code for d in out_szse.artifact.diagnostics},
        )

        # UTC-normalized causal inversion: upstream cutoff > request cutoff -> BLOCKED
        out_inv = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(cutoff=CUTOFF_SH),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(cutoff=CUTOFF_FUTURE),
            ),
        )
        assert out_inv.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_inv.artifact.artifact_status)
        self.assertIn(
            M09_CUTOFF_ORDER_VIOLATION, {d.code for d in out_inv.artifact.diagnostics}
        )

        # Calendar UNKNOWN -> UNKNOWN
        out_cal_unk = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=CalendarDayView(ArtifactStatus.UNKNOWN, "SSE", DAY, None)
            ),
        )
        assert out_cal_unk.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_cal_unk.artifact.artifact_status)
        self.assertIn(M09_CALENDAR_UNKNOWN, {d.code for d in out_cal_unk.artifact.diagnostics})

    # ------------------------------------------------------------------
    # U-M09-02: E1 daily independence, optional_transition_comparison isolation & invariants
    # ------------------------------------------------------------------
    def test_u_m09_02_daily_independence_transition_isolation_and_invariants(self) -> None:
        inputs = M09E1PureInputs(
            calendar=_cal_open(),
            live_snapshot=_live_snap(),
            m01_facts=_m01_e1_gv1(),
            m02_env=_m02_gv1(),
            m10_pre=_m10a_gv1(),
        )
        out_a = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(run_id="run-1"), inputs
        )
        out_b = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(run_id="run-2"), inputs
        )
        assert isinstance(out_a.artifact, SingleMainlineCycleResult)
        assert isinstance(out_b.artifact, SingleMainlineCycleResult)
        self.assertEqual(out_a.artifact.content_digest, out_b.artifact.content_digest)
        self.assertEqual(
            canonical_digest_preimage(out_a.artifact),
            canonical_digest_preimage(out_b.artifact),
        )

        # optional_transition_comparison isolated & unapproved -> NOT_EVALUABLE, prior ref None
        assert out_a.artifact.multi_axis_state is not None
        otc = out_a.artifact.multi_axis_state.optional_transition_comparison
        self.assertEqual(OptionalTransitionStatus.NOT_EVALUABLE, otc.status)
        self.assertTrue(otc.isolated_post_core_channel)
        self.assertFalse(otc.used_in_core_calculation)
        self.assertIsNone(otc.prior_e1_pinned_ref)
        self.assertIn(M09_TRANSITION_COMPARISON_UNAPPROVED, otc.reason_codes)
        self.assertTrue(
            all("m09" not in ref.lower() for ref in out_a.artifact.core_dependency_refs)
        )

        # Invariant guard violations -> FAILED + M09_INVARIANT_VIOLATION + cleared conclusions
        tampered_variants = [
            replace(out_a.artifact, formal_fade_confirmed=True),
            replace(out_a.artifact, live_exit_applied=True),
            replace(out_a.artifact, read_semantics="STRICT_PIT"),
            replace(
                out_a.artifact,
                core_dependency_refs=(*out_a.artifact.core_dependency_refs, "m09-e1-20261202-v1"),
            ),
            replace(
                out_a.artifact,
                multi_axis_state=replace(
                    out_a.artifact.multi_axis_state,
                    optional_transition_comparison=OptionalTransitionComparisonView(
                        status=OptionalTransitionStatus.UPGRADE,
                        isolated_post_core_channel=True,
                        used_in_core_calculation=False,
                        prior_e1_pinned_ref="m09-e1-20261202-v1",
                    ),
                ),
            ),
            replace(
                out_a.artifact,
                multi_axis_state=replace(
                    out_a.artifact.multi_axis_state,
                    sentiment_axis=replace(
                        out_a.artifact.multi_axis_state.sentiment_axis,
                        decoupled_from_leader_four_state=False,
                    ),
                ),
            ),
            replace(
                out_a.artifact,
                multi_axis_state=replace(
                    out_a.artifact.multi_axis_state,
                    risk_axis=replace(
                        out_a.artifact.multi_axis_state.risk_axis,
                        weighted_score_disabled=False,
                    ),
                ),
            ),
        ]
        for idx, tampered in enumerate(tampered_variants):
            with self.subTest(tampered_idx=idx):
                viols = verify_m09_invariants(tampered)
                self.assertTrue(len(viols) >= 1)
                enforced = enforce_m09_invariants(tampered)
                assert isinstance(enforced, SingleMainlineCycleResult)
                self.assertEqual(ArtifactStatus.FAILED, enforced.artifact_status)
                self.assertEqual(
                    PublishEligibility.WITHHELD, enforced.digest_publish_eligibility
                )
                self.assertIsNone(enforced.multi_axis_state)
                self.assertIn(
                    M09_INVARIANT_VIOLATION, {d.code for d in enforced.diagnostics}
                )
                self.assertTrue(verify_m09_digest(enforced))

    # ------------------------------------------------------------------
    # U-M09-03: RC-08a 4-category isolation, R-c10 leader decoupling, multi-zhongjun set & F10
    # ------------------------------------------------------------------
    def test_u_m09_03_rc08a_isolation_leader_decoupling_multi_zhongjun_and_f10(self) -> None:
        # (a)(c)(d)(e) Multi-zhongjun set (A weak + B strong) projected losslessly sorted by stock_id
        m10_multi_zj = _m10a_gv1(
            leader_four_state=LeaderFourState.FAILED_CONFIRMED_NO_REPLACEMENT,
            zj_status=ZhongjunAnchorSetStatus.FORMAL_ANCHORS_PRESENT,
            zj_anchors=(
                FormalZhongjunAnchorRef("601318.SH", "m01:perf:601318.SH:strong"),
                FormalZhongjunAnchorRef("600036.SH", "m01:perf:600036.SH:weak"),
            ),
            candidates=("600519.SH", "300750.SZ"),
        )
        out = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=m10_multi_zj,
            ),
        )
        assert isinstance(out.artifact, SingleMainlineCycleResult)
        assert out.artifact.evidence_layer is not None
        assert out.artifact.multi_axis_state is not None
        ev = out.artifact.evidence_layer
        # Category-4 unconfirmed candidates physically isolated
        self.assertEqual(("300750.SZ", "600519.SH"), ev.isolated_unconfirmed_candidates.candidate_stock_ids)
        self.assertTrue(ev.isolated_unconfirmed_candidates.not_formal_role_anchor)
        # Leader four-state decoupled from sentiment axis (R-c10)
        self.assertEqual(
            LeaderFourState.FAILED_CONFIRMED_NO_REPLACEMENT, ev.leader_four_state
        )
        self.assertTrue(out.artifact.multi_axis_state.sentiment_axis.decoupled_from_leader_four_state)
        self.assertIsNone(out.artifact.multi_axis_state.sentiment_axis.sentiment_node)
        # Both zhongjun anchors projected without collapsing to single ID
        zj = ev.zhongjun_three_tier
        self.assertEqual(
            ZhongjunAnchorSetStatus.FORMAL_ANCHORS_PRESENT,
            zj.formal_zhongjun_anchor_set_status,
        )
        self.assertEqual(
            ("600036.SH", "601318.SH"),
            tuple(a.stock_id for a in zj.formal_zhongjun_anchors),
        )
        self.assertTrue(zj.high_amount_not_zhongjun_identity)
        # F10 SOURCE_RETIRED never FAILED; Tushare preserved independently
        self.assertEqual(F10_RETIRED_STATUS, ev.f10_source_status)
        self.assertEqual("125000000.5", ev.tushare_large_net_yuan)
        self.assertNotEqual(ArtifactStatus.FAILED, out.artifact.artifact_status)

        # (b) Legal NO_FORMAL_LEADER vs ANCHOR_UNKNOWN strictly separated
        out_no_leader = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=_m10a_gv1(
                    leader_status=LeaderAnchorStatus.NO_FORMAL_LEADER,
                    leader_id=None,
                    leader_four_state=None,
                ),
            ),
        )
        assert isinstance(out_no_leader.artifact, SingleMainlineCycleResult)
        assert out_no_leader.artifact.evidence_layer is not None
        self.assertEqual(
            LeaderAnchorStatus.NO_FORMAL_LEADER,
            out_no_leader.artifact.evidence_layer.leader_anchor_status,
        )
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_no_leader.artifact.artifact_status)

        out_unk_leader = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=_m10a_gv1(
                    leader_status=LeaderAnchorStatus.ANCHOR_UNKNOWN,
                    leader_id=None,
                    leader_four_state=None,
                    zj_status=ZhongjunAnchorSetStatus.ANCHOR_SET_UNKNOWN,
                    zj_anchors=(),
                ),
            ),
        )
        assert isinstance(out_unk_leader.artifact, SingleMainlineCycleResult)
        assert out_unk_leader.artifact.evidence_layer is not None
        self.assertEqual(
            LeaderAnchorStatus.ANCHOR_UNKNOWN,
            out_unk_leader.artifact.evidence_layer.leader_anchor_status,
        )
        self.assertEqual(
            ZhongjunAnchorSetStatus.ANCHOR_SET_UNKNOWN,
            out_unk_leader.artifact.evidence_layer.zhongjun_three_tier.formal_zhongjun_anchor_set_status,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, out_unk_leader.artifact.artifact_status)
        self.assertEqual(
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            out_unk_leader.artifact.digest_publish_eligibility,
        )

        # Candidate masquerading as formal leader -> BLOCKED + M09_FORBIDDEN_INPUT_DETECTED
        out_masq = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=_m10a_gv1(
                    leader_id="600519.SH", candidates=("600519.SH",)
                ),
            ),
        )
        assert out_masq.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_masq.artifact.artifact_status)
        self.assertIn(
            M09_FORBIDDEN_INPUT_DETECTED, {d.code for d in out_masq.artifact.diagnostics}
        )

    # ------------------------------------------------------------------
    # U-M09-04: E1 evidence/belief split, optional M06/M07 zero re-eval & 20-cell exhaustive proof
    # ------------------------------------------------------------------
    def test_u_m09_04_belief_split_zero_reeval_and_20_cell_exhaustive(self) -> None:
        m06_ok = OptionalBeliefAssetView(
            read_status=ArtifactStatus.COMPLETE,
            source_module="M06",
            pinned_version_ref=M06_REF,
            save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility.PUBLISHABLE,
            artifact_status=ArtifactStatus.COMPLETE,
            mainline_id=ML1,
            member_root_ids=("ROOT-A",),
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            qualitative_summary_refs=("m06:logic:summary:1",),
        )
        m07_ok = OptionalBeliefAssetView(
            read_status=ArtifactStatus.COMPLETE,
            source_module="M07",
            pinned_version_ref=M07_REF,
            save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            artifact_status=ArtifactStatus.PARTIAL,
            mainline_id=ML1,
            member_root_ids=("ROOT-A",),
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            belief_proxy_view_ref="m07:proxy:view:1",
        )
        out_both = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(m06_ref=M06_REF, m07_ref=M07_REF),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=_m10a_gv1(),
                m06_belief=m06_ok,
                m07_belief=m07_ok,
            ),
        )
        assert isinstance(out_both.artifact, SingleMainlineCycleResult)
        assert out_both.artifact.belief_layer is not None
        bl = out_both.artifact.belief_layer
        self.assertEqual(BeliefRefStatus.CONSUMED_PINNED, bl.m06_ref_status)
        self.assertEqual(BeliefRefStatus.CONSUMED_PINNED, bl.m07_ref_status)
        self.assertEqual(BELIEF_PROXY_USAGE_MODE, bl.m07_belief_proxy_usage_mode)
        self.assertFalse(bl.formal_belief_metric_frozen)
        self.assertFalse(bl.m06_m07_re_evaluation_triggered)

        # Unpublished M06 + scope-mismatched M07 -> never block E1 core, zero re-evaluation
        m06_unpub = replace(m06_ok, publish_eligibility=PublishEligibility.WITHHELD)
        m07_mismatch = replace(m07_ok, mainline_id="ML-OTHER", member_root_ids=("ROOT-X",))
        out_lim = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(m06_ref=M06_REF, m07_ref=M07_REF),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(),
                m10_pre=_m10a_gv1(),
                m06_belief=m06_unpub,
                m07_belief=m07_mismatch,
            ),
        )
        assert isinstance(out_lim.artifact, SingleMainlineCycleResult)
        assert out_lim.artifact.belief_layer is not None
        self.assertEqual(
            BeliefRefStatus.NOT_PROVIDED_OR_UNPUBLISHED,
            out_lim.artifact.belief_layer.m06_ref_status,
        )
        self.assertEqual(
            BeliefRefStatus.REF_REJECTED_BINDING_MISMATCH,
            out_lim.artifact.belief_layer.m07_ref_status,
        )
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_lim.artifact.artifact_status)
        self.assertIn(
            M09_BELIEF_REF_NOT_PROVIDED_OR_UNPUBLISHED,
            {d.code for d in out_lim.artifact.diagnostics},
        )
        self.assertIn(
            M09_BELIEF_REF_REJECTED_BINDING_MISMATCH,
            {d.code for d in out_lim.artifact.diagnostics},
        )
        self.assertFalse(out_lim.artifact.belief_layer.m06_m07_re_evaluation_triggered)

        # Exhaustive 20-cell proof: D_core(5) x O_opt(2) x I_guard(2) = 20 cells
        expected_i1 = {
            (ArtifactStatus.COMPLETE, True): (ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE),
            (ArtifactStatus.COMPLETE, False): (ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            (ArtifactStatus.PARTIAL, True): (ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            (ArtifactStatus.PARTIAL, False): (ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            (ArtifactStatus.NOT_EVALUABLE, True): (ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD),
            (ArtifactStatus.NOT_EVALUABLE, False): (ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD),
            (ArtifactStatus.UNKNOWN, True): (ArtifactStatus.UNKNOWN, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            (ArtifactStatus.UNKNOWN, False): (ArtifactStatus.UNKNOWN, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            (ArtifactStatus.BLOCKED, True): (ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD),
            (ArtifactStatus.BLOCKED, False): (ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD),
        }
        cell_count = 0
        for d_core in (
            ArtifactStatus.COMPLETE,
            ArtifactStatus.PARTIAL,
            ArtifactStatus.NOT_EVALUABLE,
            ArtifactStatus.UNKNOWN,
            ArtifactStatus.BLOCKED,
        ):
            for o_opt in (True, False):
                for inv_ok in (True, False):
                    cell_count += 1
                    got = resolve_e1_20_cell(
                        d_core, o_opt_complete=o_opt, invariant_ok=inv_ok
                    )
                    if not inv_ok:
                        self.assertEqual(
                            (ArtifactStatus.FAILED, PublishEligibility.WITHHELD), got
                        )
                    else:
                        self.assertEqual(expected_i1[(d_core, o_opt)], got)
        self.assertEqual(20, cell_count)

    # ------------------------------------------------------------------
    # U-M09-05: E2 4-point admission, real E1 3-dim projection, exclusions & 18-cell proof
    # ------------------------------------------------------------------
    def test_u_m09_05_e2_admission_3dim_projection_exclusions_and_18_cell(self) -> None:
        snap_3 = _live_snap(
            (
                LiveScopeEntryView(ML1, True, SCOPE1, _members(10)),
                LiveScopeEntryView(ML2, True, SCOPE2, _members(10)),
                LiveScopeEntryView(ML3, True, SCOPE3, _members(10)),
            )
        )
        e1_ml1 = _make_admitted_e1_for_e2(ML1, SCOPE1, "m12:e1:ml1:v1")
        e1_ml2 = _make_admitted_e1_for_e2(ML2, SCOPE2, "m12:e1:ml2:v1")

        # (a) Positive 2-mainline genuine E1 3-dim projection (zero recomputation)
        req_e2 = CrossMainlineComparisonRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-e2-pos",
            purpose=PURPOSE,
            exchange="SSE",
            live_snapshot_version=LIVE_SNAP_V1,
            pinned_e1_version_refs=("m12:e1:ml1:v1", "m12:e1:ml2:v1"),
            persist_to_m12=False,
        )
        out_pos = evaluate_cross_mainline_comparison_from_inputs(
            req_e2,
            M09E2PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap_3,
                pinned_e1_results=(
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml1:v1", e1_ml1),
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml2:v1", e1_ml2),
                ),
            ),
        )
        assert isinstance(out_pos.artifact, CrossMainlineComparisonResult)
        self.assertEqual(2, len(out_pos.artifact.participating_mainline_refs))
        self.assertEqual(2, len(out_pos.artifact.primacy_comparison_evidence))
        self.assertEqual(2, len(out_pos.artifact.style_comparison_view))
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_pos.artifact.primacy_ranking_status)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_pos.artifact.artifact_status)
        self.assertFalse(out_pos.artifact.backwrite_to_single_line)
        # Missing ML3 disclosed separately
        self.assertEqual(1, len(out_pos.artifact.excluded_or_missing_mainlines))
        self.assertEqual(ML3, out_pos.artifact.excluded_or_missing_mainlines[0].mainline_id)
        self.assertIn(
            M09_E2_MISSING_LIVE_MAINLINE,
            out_pos.artifact.excluded_or_missing_mainlines[0].exclusion_reason_codes,
        )
        # Verbatim projection check
        row1 = out_pos.artifact.primacy_comparison_evidence[0]
        assert e1_ml1.evidence_layer is not None
        self.assertEqual(
            e1_ml1.evidence_layer.primacy_comparison_facts.turnover_activity_density,
            row1.turnover_activity_density,
        )
        self.assertIsNone(row1.primacy_rank)

        # (b) Missing / invalid comparison dimension counterexample -> excluded with M09_E2_EXCLUDED_INVALID_COMPARISON_DIM
        e1_ml2_bad_dim = _make_admitted_e1_for_e2(
            ML2,
            SCOPE2,
            "m12:e1:ml2:baddim",
            turnover_dim=ComparisonDimensionEvidence(
                status=ArtifactStatus.NOT_EVALUABLE,
                evidence_ref=None,
                basis_id=None,
                reason_codes=(M09_OPEN_RULE_TBD,),
            ),
        )
        out_baddim = evaluate_cross_mainline_comparison_from_inputs(
            replace(req_e2, pinned_e1_version_refs=("m12:e1:ml1:v1", "m12:e1:ml2:baddim")),
            M09E2PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap_3,
                pinned_e1_results=(
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml1:v1", e1_ml1),
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml2:baddim", e1_ml2_bad_dim),
                ),
            ),
        )
        assert isinstance(out_baddim.artifact, CrossMainlineComparisonResult)
        self.assertEqual(1, len(out_baddim.artifact.participating_mainline_refs))
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_baddim.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_baddim.artifact.digest_publish_eligibility)
        excl_by_ml = {e.mainline_id: e for e in out_baddim.artifact.excluded_or_missing_mainlines}
        self.assertIn(
            M09_E2_EXCLUDED_INVALID_COMPARISON_DIM,
            excl_by_ml[ML2].exclusion_reason_codes,
        )

        # (c) 1 valid + 1 old same-day Scope + 1 WITHHELD -> only 1 admitted -> NOT_EVALUABLE / WITHHELD
        e1_ml2_old_scope = _make_admitted_e1_for_e2(ML2, "scope-ml002-20261203-v0-old", "m12:e1:ml2:oldscope")
        e1_ml3_withheld = _make_admitted_e1_for_e2(
            ML3, SCOPE3, "m12:e1:ml3:withheld", publish_eligibility=PublishEligibility.WITHHELD
        )
        out_mix = evaluate_cross_mainline_comparison_from_inputs(
            replace(
                req_e2,
                pinned_e1_version_refs=(
                    "m12:e1:ml1:v1",
                    "m12:e1:ml2:oldscope",
                    "m12:e1:ml3:withheld",
                ),
            ),
            M09E2PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap_3,
                pinned_e1_results=(
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml1:v1", e1_ml1),
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml2:oldscope", e1_ml2_old_scope),
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml3:withheld", e1_ml3_withheld),
                ),
            ),
        )
        assert isinstance(out_mix.artifact, CrossMainlineComparisonResult)
        self.assertEqual(1, len(out_mix.artifact.participating_mainline_refs))
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_mix.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_mix.artifact.digest_publish_eligibility)
        excl_mix = {e.mainline_id: e for e in out_mix.artifact.excluded_or_missing_mainlines}
        self.assertIn(M09_E2_EXCLUDED_OLD_SCOPE, excl_mix[ML2].exclusion_reason_codes)
        self.assertIn(M09_E2_EXCLUDED_DISALLOWED_PUBLISH, excl_mix[ML3].exclusion_reason_codes)
        self.assertIn(
            M09_E2_INSUFFICIENT_COMPARABLE_MAINLINES,
            {d.code for d in out_mix.artifact.diagnostics},
        )

        # 0 admitted on non-zero Live day -> BLOCKED / WITHHELD
        out_zero_admitted = evaluate_cross_mainline_comparison_from_inputs(
            replace(req_e2, pinned_e1_version_refs=("m12:e1:ml2:oldscope", "m12:e1:ml3:withheld")),
            M09E2PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap_3,
                pinned_e1_results=(
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml2:oldscope", e1_ml2_old_scope),
                    PinnedE1ReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, "m12:e1:ml3:withheld", e1_ml3_withheld),
                ),
            ),
        )
        assert out_zero_admitted.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_zero_admitted.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_zero_admitted.artifact.digest_publish_eligibility)

        # Exhaustive 18-cell proof for E2
        cells = 0
        for comp_count in (0, 1, 2):
            for batch_mode in ("CLEAN", "EXCLUDED_OR_PARTIAL", "FAILED"):
                for frozen in (True, False):
                    cells += 1
                    st, pub = resolve_e2_18_cell(
                        comp_count,
                        is_zero_live_day=(comp_count == 0 and batch_mode == "CLEAN"),
                        has_failure=(batch_mode == "FAILED"),
                        has_request_block=(comp_count == 0 and batch_mode == "EXCLUDED_OR_PARTIAL"),
                        has_exclusions_or_partial=(batch_mode == "EXCLUDED_OR_PARTIAL"),
                        ranking_formula_frozen=frozen,
                    )
                    if batch_mode == "FAILED":
                        self.assertEqual((ArtifactStatus.FAILED, PublishEligibility.WITHHELD), (st, pub))
                    elif comp_count == 0 and batch_mode == "EXCLUDED_OR_PARTIAL":
                        self.assertEqual((ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD), (st, pub))
                    elif comp_count < 2 or not frozen:
                        self.assertEqual((ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD), (st, pub))
                    elif batch_mode == "EXCLUDED_OR_PARTIAL":
                        self.assertEqual((ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS), (st, pub))
                    else:
                        self.assertEqual((ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE), (st, pub))
        self.assertEqual(18, cells)

    # ------------------------------------------------------------------
    # U-M09-06: E3 (RC-10-R1) D-6 3-layer non-true, Ruling 3, Form B & cells 3/15 anti-counterexample
    # ------------------------------------------------------------------
    def test_u_m09_06_e3_r1_all_21_states_and_cells_3_15(self) -> None:
        req_e3 = FadeR1StructuralRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-e3",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            m03_pinned_version_ref=M03_REF,
            persist_to_m12=False,
        )

        # (a) R1-PRE-N: DF-06b unavailable or RC-03.3/03.4 unfrozen -> NOT_EVALUABLE
        m03_unavail = M03TechnicalEvidenceView(
            read_status=ArtifactStatus.COMPLETE,
            pinned_version_ref=M03_REF,
            save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility.PUBLISHABLE,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            mainline_id=ML1,
            scope_version=SCOPE1,
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            df06b_series_available=False,
            price_series_basis=None,
            rc03_3_4_frozen=False,
        )
        out_pre_n = evaluate_fade_r1_structural_from_inputs(
            req_e3,
            M09E3PureInputs(calendar=_cal_open(), live_snapshot=_live_snap(), m03_tech=m03_unavail),
        )
        assert isinstance(out_pre_n.artifact, FadeR1StructuralResult)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_pre_n.artifact.artifact_status)
        self.assertEqual(R1SignalLayer.NOT_EVALUABLE, out_pre_n.artifact.r1_signal_layer)
        self.assertFalse(out_pre_n.artifact.direct_candidate_eligible)
        self.assertIn(M09_THEME_SERIES_UNAVAILABLE, {d.code for d in out_pre_n.artifact.diagnostics})

        # R1-PRE-B & FAILED
        out_pre_b = evaluate_fade_r1_structural_from_inputs(
            req_e3,
            M09E3PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m03_tech=replace(m03_unavail, artifact_status=ArtifactStatus.BLOCKED),
            ),
        )
        assert out_pre_b.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_pre_b.artifact.artifact_status)

        out_pre_f = evaluate_fade_r1_structural_from_inputs(
            req_e3,
            M09E3PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m03_tech=replace(m03_unavail, read_status=ArtifactStatus.FAILED),
            ),
        )
        assert out_pre_f.artifact is not None
        self.assertEqual(ArtifactStatus.FAILED, out_pre_f.artifact.artifact_status)

        def _m03_ready(
            fa: R1FormAStructuralState,
            fb: R1FormBObservationState,
            *,
            all_obs: bool = True,
        ) -> M03TechnicalEvidenceView:
            return M03TechnicalEvidenceView(
                read_status=ArtifactStatus.COMPLETE,
                pinned_version_ref=M03_REF,
                save_status=SaveStatus.SAVED,
                publish_eligibility=PublishEligibility.PUBLISHABLE,
                artifact_status=ArtifactStatus.COMPLETE,
                mainline_id=ML1,
                scope_version=SCOPE1,
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                read_semantics=READ_SEMANTICS_PHASE1A,
                df06b_series_available=True,
                price_series_basis="CURRENT_BASKET",
                rc03_3_4_frozen=True,
                form_a_state=fa,
                form_b_state=fb,
                form_b_break_depth_obs="-4.2%" if all_obs else None,
                form_b_close_recovery_obs="NO_RECOVERY" if all_obs else None,
                form_b_lower_lows_obs="2D_LOWER_LOW" if all_obs else None,
                form_b_volume_and_member_collapse_obs="HIGH_VOL_DECLINE" if all_obs else None,
            )

        # (b) S3 effective break -> CANDIDATE_ELIGIBLE_FROM_FORM_A, direct=True, formal_fade=False
        out_s3 = evaluate_fade_r1_structural_from_inputs(
            req_e3,
            M09E3PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(),
                m03_tech=_m03_ready(
                    R1FormAStructuralState.EFFECTIVE_BREAK_CONFIRMED,
                    R1FormBObservationState.NO_CRASH_EVIDENCE,
                ),
            ),
        )
        assert isinstance(out_s3.artifact, FadeR1StructuralResult)
        self.assertEqual(R1SignalLayer.CANDIDATE_ELIGIBLE_FROM_FORM_A, out_s3.artifact.r1_signal_layer)
        self.assertTrue(out_s3.artifact.direct_candidate_eligible)
        self.assertEqual(R1NextStepAuthority.HANDOVER_R1_CANDIDATE_TO_AP_R11B, out_s3.artifact.required_next_step)
        self.assertFalse(out_s3.artifact.formal_fade_confirmed)
        self.assertFalse(out_s3.artifact.live_exit_applied)
        self.assertEqual(DEPENDENCY_NONE, out_s3.artifact.r2_dependency)
        self.assertEqual(DEPENDENCY_NONE, out_s3.artifact.cycle_risk_gate_dependency)

        # S2 pierce-only & S4 single-round refuted -> Ruling 3: direct_candidate_eligible=False, analyst required
        for st in (
            R1FormAStructuralState.PIERCE_ONLY_OBSERVING,
            R1FormAStructuralState.SINGLE_ROUND_REFUTED,
        ):
            out_p = evaluate_fade_r1_structural_from_inputs(
                req_e3,
                M09E3PureInputs(
                    calendar=_cal_open(),
                    live_snapshot=_live_snap(),
                    m03_tech=_m03_ready(st, R1FormBObservationState.NO_CRASH_EVIDENCE),
                ),
            )
            assert isinstance(out_p.artifact, FadeR1StructuralResult)
            self.assertEqual(R1SignalLayer.OBSERVATION_SIGNAL_PIERCE_ONLY, out_p.artifact.r1_signal_layer)
            self.assertFalse(out_p.artifact.direct_candidate_eligible)
            self.assertEqual(
                R1NextStepAuthority.ANALYST_OBSERVATION_AND_CONFIRMATION,
                out_p.artifact.required_next_step,
            )
            assert out_p.artifact.form_a_pullback_break_evidence is not None
            self.assertEqual(st, out_p.artifact.form_a_pullback_break_evidence.structural_state)
            self.assertIn(M09_R1_PIERCE_ONLY_REQUIRES_ANALYST, {d.code for d in out_p.artifact.diagnostics})

        # (c) Cells 3 & 15 anti-counterexamples: S1/S5 + B3 NEVER emit NO_FADE_SIGNAL!
        for fa in (R1FormAStructuralState.NO_PIERCE, R1FormAStructuralState.INVALIDATED_NEW_HIGH):
            # B3 evidence unknown -> UNKNOWN / PUBLISHABLE_WITH_LIMITS
            out_unk = evaluate_fade_r1_structural_from_inputs(
                req_e3,
                M09E3PureInputs(
                    calendar=_cal_open(),
                    live_snapshot=_live_snap(),
                    m03_tech=_m03_ready(fa, R1FormBObservationState.UNKNOWN_OR_TBD, all_obs=False),
                ),
            )
            assert isinstance(out_unk.artifact, FadeR1StructuralResult)
            self.assertNotEqual(R1SignalLayer.NO_FADE_SIGNAL, out_unk.artifact.r1_signal_layer)
            self.assertEqual(R1SignalLayer.UNKNOWN, out_unk.artifact.r1_signal_layer)
            self.assertEqual(ArtifactStatus.UNKNOWN, out_unk.artifact.artifact_status)
            self.assertEqual(
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                out_unk.artifact.digest_publish_eligibility,
            )
            assert out_unk.artifact.form_a_pullback_break_evidence is not None
            self.assertEqual(fa, out_unk.artifact.form_a_pullback_break_evidence.structural_state)

            # B3 rule-only TBD -> NOT_EVALUABLE / WITHHELD
            out_tbd = evaluate_fade_r1_structural_from_inputs(
                req_e3,
                M09E3PureInputs(
                    calendar=_cal_open(),
                    live_snapshot=_live_snap(),
                    m03_tech=_m03_ready(fa, R1FormBObservationState.UNKNOWN_OR_TBD, all_obs=True),
                ),
            )
            assert isinstance(out_tbd.artifact, FadeR1StructuralResult)
            self.assertNotEqual(R1SignalLayer.NO_FADE_SIGNAL, out_tbd.artifact.r1_signal_layer)
            self.assertEqual(R1SignalLayer.NOT_EVALUABLE, out_tbd.artifact.r1_signal_layer)
            self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_tbd.artifact.artifact_status)
            self.assertEqual(PublishEligibility.WITHHELD, out_tbd.artifact.digest_publish_eligibility)
            self.assertIn(M09_R1_FORM_B_RULE_TBD, {d.code for d in out_tbd.artifact.diagnostics})

            # Only S1/S5 + B1 emits NO_FADE_SIGNAL
            out_none = evaluate_fade_r1_structural_from_inputs(
                req_e3,
                M09E3PureInputs(
                    calendar=_cal_open(),
                    live_snapshot=_live_snap(),
                    m03_tech=_m03_ready(fa, R1FormBObservationState.NO_CRASH_EVIDENCE),
                ),
            )
            assert isinstance(out_none.artifact, FadeR1StructuralResult)
            self.assertEqual(R1SignalLayer.NO_FADE_SIGNAL, out_none.artifact.r1_signal_layer)
            self.assertEqual(ArtifactStatus.COMPLETE, out_none.artifact.artifact_status)

        # Exhaustive 18-cell sweep
        fa_states = (
            R1FormAStructuralState.NO_PIERCE,
            R1FormAStructuralState.PIERCE_ONLY_OBSERVING,
            R1FormAStructuralState.EFFECTIVE_BREAK_CONFIRMED,
            R1FormAStructuralState.SINGLE_ROUND_REFUTED,
            R1FormAStructuralState.INVALIDATED_NEW_HIGH,
            R1FormAStructuralState.EVIDENCE_UNKNOWN,
        )
        fb_states = (
            R1FormBObservationState.NO_CRASH_EVIDENCE,
            R1FormBObservationState.OBSERVATION_ACTIVE,
            R1FormBObservationState.UNKNOWN_OR_TBD,
        )
        count = 0
        for fa in fa_states:
            for fb in fb_states:
                count += 1
                sig, elig, _, st, _ = resolve_e3_18_cell(fa, fb, form_b_evidence_unknown=True)
                if sig is R1SignalLayer.NO_FADE_SIGNAL:
                    self.assertIn(fa, (R1FormAStructuralState.NO_PIERCE, R1FormAStructuralState.INVALIDATED_NEW_HIGH))
                    self.assertEqual(R1FormBObservationState.NO_CRASH_EVIDENCE, fb)
                if elig:
                    self.assertEqual(R1FormAStructuralState.EFFECTIVE_BREAK_CONFIRMED, fa)
                self.assertIn(st, (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN))
        self.assertEqual(18, count)

    # ------------------------------------------------------------------
    # U-M09-07: E4 (RC-10-R2) exact >=50%, Tony lock, precision boundary, counts, DF-07 & R2-P1b
    # ------------------------------------------------------------------
    def test_u_m09_07_e4_r2_exact_50pct_tony_counts_df07_and_m02_isolation(self) -> None:
        snap10 = _live_snap((LiveScopeEntryView(ML1, True, SCOPE1, _members(10)),))
        req_e4 = FadeR2SentimentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-e4",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            m02_pinned_version_ref=M02_REF,
            persist_to_m12=False,
        )
        m02_bench = M02MarketEnvView(
            read_status=ArtifactStatus.COMPLETE,
            pinned_version_ref=M02_REF,
            save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            artifact_status=ArtifactStatus.PARTIAL,
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            market_big_loss_ref="m12:m02:20261203:v1:e05",
            market_big_loss_count=1150,
            market_big_loss_known_denom=5000,
            market_big_loss_coverage_ratio="1",
            market_big_loss_threshold_basis_id="BASIS_BIG_LOSS_V1",
            market_big_loss_denom_basis_id="BASIS_KNOWN_DENOM_V1",
            relative_benchmark_status=ArtifactStatus.PARTIAL,
        )

        # (a1) Reliable coverage 5/10 (>=50%) -> OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY, OWNER_TONY_REQUIRED
        m01_50 = M01MainlineFactsView(
            read_status=ArtifactStatus.COMPLETE,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            breadth_status=ArtifactStatus.COMPLETE,
            member_count=10,
            adv_count=0,
            dec_count=10,
            flat_count=0,
            big_loss_count=6,
            tushare_large_net_yuan=None,
            f10_source_status=F10_RETIRED_STATUS,
            df07_limit_status=ArtifactStatus.COMPLETE,
            known_limit_denom=10,
            unknown_or_na_limit_count=0,
            limit_up_count=1,
            limit_down_count=5,
            big_loss_known_denom=10,
            big_loss_unknown_or_na_count=0,
            big_loss_threshold_basis_id="BASIS_BIG_LOSS_V1",
            big_loss_denom_basis_id="BASIS_KNOWN_DENOM_V1",
        )
        out_50 = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(calendar=_cal_open(), live_snapshot=snap10, m01_facts=m01_50, m02_env=m02_bench),
        )
        assert isinstance(out_50.artifact, FadeR2SentimentResult)
        self.assertEqual(
            R2SignalLayer.OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY,
            out_50.artifact.r2_signal_layer,
        )
        self.assertFalse(out_50.artifact.direct_candidate_eligible)
        self.assertEqual(
            R2ConfirmationAuthority.OWNER_TONY_REQUIRED,
            out_50.artifact.candidate_confirmation_authority,
        )
        assert out_50.artifact.path_a_extreme_limit_down is not None
        self.assertTrue(out_50.artifact.path_a_extreme_limit_down.threshold_ge_50pct_hit)
        self.assertFalse(out_50.artifact.path_a_extreme_limit_down.direct_candidate_eligible)
        self.assertEqual(
            R2ConfirmationAuthority.OWNER_TONY_REQUIRED,
            out_50.artifact.path_a_extreme_limit_down.candidate_confirmation_authority,
        )
        self.assertIn(
            M09_R2_EXTREME_OBSERVATION_AWAITING_TONY,
            {d.code for d in out_50.artifact.diagnostics},
        )

        # (a2) Precision boundary counterexample: 499_999_999 / 1_000_000_000
        # Displays as "0.5" at 8dp rounding, yet exact 2*499_999_999 < 1_000_000_000 -> False!
        from engines.theme_engine.m09_mainline_cycle import format_decimal_ratio

        self.assertEqual("0.5", format_decimal_ratio(499_999_999, 1_000_000_000))
        self.assertFalse(2 * 499_999_999 >= 1_000_000_000)
        # Verify via resolve_e4_16_cell & full check with 1000-member boundary 499/1000
        self.assertEqual(
            R2SignalLayer.OBSERVATION_SIGNAL_PATH_B_RULE_TBD,
            resolve_e4_16_cell(
                R2CoverageState.RELIABLE_COVERAGE,
                threshold_ge_50pct_hit=(2 * 499_999_999 >= 1_000_000_000),
                path_b_state=R2PathBState.RULE_TBD_OBSERVATION_ONLY,
            )[0],
        )

        # (b1) DF-07 BLOCKED -> BLOCKED / WITHHELD
        out_df07_blk = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap10,
                m01_facts=replace(m01_50, df07_limit_status=ArtifactStatus.BLOCKED),
                m02_env=m02_bench,
            ),
        )
        assert isinstance(out_df07_blk.artifact, FadeR2SentimentResult)
        self.assertEqual(ArtifactStatus.BLOCKED, out_df07_blk.artifact.artifact_status)
        self.assertEqual(R2SignalLayer.BLOCKED, out_df07_blk.artifact.r2_signal_layer)
        self.assertIn(M09_M01_DF07_BLOCKED, {d.code for d in out_df07_blk.artifact.diagnostics})

        # (b2) Invalid/contradictory counts -> deterministic BLOCKED + M09_R2_INVALID_COUNT_OR_DENOM
        invalid_m01_cases = [
            replace(m01_50, limit_down_count=11),  # > known_limit_denom
            replace(m01_50, known_limit_denom=8, unknown_or_na_limit_count=1),  # 8+1 != 10
            replace(m01_50, limit_down_count=-1),  # negative
            replace(m01_50, limit_up_count=6, limit_down_count=5),  # 6+5 > 10
        ]
        for idx, bad_m01 in enumerate(invalid_m01_cases):
            with self.subTest(invalid_count_idx=idx):
                out_bad = evaluate_fade_r2_sentiment_from_inputs(
                    req_e4,
                    M09E4PureInputs(
                        calendar=_cal_open(),
                        live_snapshot=snap10,
                        m01_facts=bad_m01,
                        m02_env=m02_bench,
                    ),
                )
                assert isinstance(out_bad.artifact, FadeR2SentimentResult)
                self.assertEqual(ArtifactStatus.BLOCKED, out_bad.artifact.artifact_status)
                self.assertIn(
                    M09_R2_INVALID_COUNT_OR_DENOM,
                    {d.code for d in out_bad.artifact.diagnostics},
                )
                assert out_bad.artifact.path_a_extreme_limit_down is not None
                self.assertIsNone(out_bad.artifact.path_a_extreme_limit_down.threshold_ge_50pct_hit)

        # (b3) Missing / zero denom / insufficient coverage -> UNKNOWN (never defaults to 0!)
        for label, unk_m01 in (
            ("none_denom", replace(m01_50, known_limit_denom=None)),
            ("zero_denom", replace(m01_50, known_limit_denom=0, unknown_or_na_limit_count=10, limit_down_count=0, limit_up_count=0)),
            ("none_ld", replace(m01_50, limit_down_count=None)),
            ("partial_cov", replace(m01_50, known_limit_denom=4, unknown_or_na_limit_count=6, limit_down_count=3)),
        ):
            with self.subTest(cov_unk=label):
                out_unk = evaluate_fade_r2_sentiment_from_inputs(
                    req_e4,
                    M09E4PureInputs(
                        calendar=_cal_open(),
                        live_snapshot=snap10,
                        m01_facts=unk_m01,
                        m02_env=m02_bench,
                    ),
                )
                assert isinstance(out_unk.artifact, FadeR2SentimentResult)
                self.assertEqual(ArtifactStatus.UNKNOWN, out_unk.artifact.artifact_status)
                self.assertEqual(R2SignalLayer.UNKNOWN, out_unk.artifact.r2_signal_layer)
                self.assertIn(
                    M09_R2_COVERAGE_INSUFFICIENT_OR_ZERO_DENOM,
                    {d.code for d in out_unk.artifact.diagnostics},
                )

        # (c) R2-P1b M02 benchmark failure isolation: propagates FAILED/WITHHELD while preserving Path A >=50%!
        out_p1b = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap10,
                m01_facts=m01_50,
                m02_env=None,
                m02_read_failed=True,
                m02_read_error_message="TimeoutError: M02 read timed out",
            ),
        )
        assert isinstance(out_p1b.artifact, FadeR2SentimentResult)
        self.assertEqual(ArtifactStatus.FAILED, out_p1b.artifact.artifact_status)
        self.assertEqual(ArtifactStatus.FAILED, out_p1b.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_p1b.artifact.digest_publish_eligibility)
        self.assertEqual(R2SignalLayer.FAILED, out_p1b.artifact.r2_signal_layer)
        self.assertFalse(out_p1b.artifact.direct_candidate_eligible)
        self.assertEqual(
            R2ConfirmationAuthority.OWNER_TONY_REQUIRED,
            out_p1b.artifact.candidate_confirmation_authority,
        )
        # Path A observation evidence PRESERVED intact!
        assert out_p1b.artifact.path_a_extreme_limit_down is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_p1b.artifact.path_a_extreme_limit_down.status)
        self.assertTrue(out_p1b.artifact.path_a_extreme_limit_down.threshold_ge_50pct_hit)
        self.assertEqual("0.5", out_p1b.artifact.path_a_extreme_limit_down.limit_down_ratio)
        assert out_p1b.artifact.path_b_ordinary_big_loss_observation is not None
        self.assertEqual(
            R2PathBState.FAILED_M02_BENCHMARK,
            out_p1b.artifact.path_b_ordinary_big_loss_observation.path_b_state,
        )
        self.assertIn(
            M09_R2_M02_BENCHMARK_FAILED_PATH_A_PRESERVED,
            {d.code for d in out_p1b.artifact.diagnostics},
        )

    # ------------------------------------------------------------------
    # U-M09-08: E4 Path B basis/denom verification, market-wide selloff negative, tri-state zero limit-up & 16-cell
    # ------------------------------------------------------------------
    def test_u_m09_08_e4_path_b_basis_selloff_tristate_and_16_cell(self) -> None:
        snap100 = _live_snap((LiveScopeEntryView(ML1, True, SCOPE1, _members(100)),))
        req_e4 = FadeR2SentimentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-e4-b",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            m02_pinned_version_ref=M02_REF,
            persist_to_m12=False,
        )
        m02_selloff = M02MarketEnvView(
            read_status=ArtifactStatus.COMPLETE,
            pinned_version_ref=M02_REF,
            save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility.PUBLISHABLE,
            artifact_status=ArtifactStatus.COMPLETE,
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            market_big_loss_ref="m12:m02:20261203:v1:e05",
            market_big_loss_count=1150,  # 23% broad market selloff (5/29 negative case)
            market_big_loss_known_denom=5000,
            market_big_loss_coverage_ratio="1",
            market_big_loss_threshold_basis_id="BASIS_MINUS_5PCT_V1",
            market_big_loss_denom_basis_id="BASIS_KNOWN_DENOM_V1",
            relative_benchmark_status=ArtifactStatus.COMPLETE,
        )

        # (a) 40% mainline big loss vs 23% broad market selloff -> NEVER auto-triggers candidate
        m01_40 = M01MainlineFactsView(
            read_status=ArtifactStatus.COMPLETE,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            breadth_status=ArtifactStatus.COMPLETE,
            member_count=100,
            adv_count=20,
            dec_count=80,
            flat_count=0,
            big_loss_count=40,
            tushare_large_net_yuan=None,
            f10_source_status=F10_RETIRED_STATUS,
            df07_limit_status=ArtifactStatus.COMPLETE,
            known_limit_denom=100,
            unknown_or_na_limit_count=0,
            limit_up_count=4,
            limit_down_count=10,  # < 50%
            big_loss_known_denom=100,
            big_loss_unknown_or_na_count=0,
            big_loss_threshold_basis_id="BASIS_MINUS_5PCT_V1",
            big_loss_denom_basis_id="BASIS_KNOWN_DENOM_V1",
        )
        out_selloff = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(calendar=_cal_open(), live_snapshot=snap100, m01_facts=m01_40, m02_env=m02_selloff),
        )
        assert isinstance(out_selloff.artifact, FadeR2SentimentResult)
        self.assertFalse(out_selloff.artifact.direct_candidate_eligible)
        self.assertEqual(
            R2SignalLayer.OBSERVATION_SIGNAL_PATH_B_RULE_TBD,
            out_selloff.artifact.r2_signal_layer,
        )
        assert out_selloff.artifact.path_b_ordinary_big_loss_observation is not None
        self.assertTrue(out_selloff.artifact.path_b_ordinary_big_loss_observation.benchmark_basis_matched)
        self.assertEqual("0.4", out_selloff.artifact.path_b_ordinary_big_loss_observation.mainline_big_loss_ratio)
        self.assertFalse(out_selloff.artifact.path_b_ordinary_big_loss_observation.zero_limit_up_fact)
        self.assertIn(M09_R2_PATH_B_RULE_TBD, {d.code for d in out_selloff.artifact.diagnostics})

        # (b1) Basis mismatch counterexample (even when M02 relative_benchmark_status==COMPLETE) -> BLOCKED!
        m01_diff_basis = replace(
            m01_40,
            big_loss_known_denom=50,
            big_loss_unknown_or_na_count=50,
            big_loss_threshold_basis_id="BASIS_MINUS_7PCT_OTHER",
        )
        out_mismatch = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(calendar=_cal_open(), live_snapshot=snap100, m01_facts=m01_diff_basis, m02_env=m02_selloff),
        )
        assert isinstance(out_mismatch.artifact, FadeR2SentimentResult)
        self.assertEqual(ArtifactStatus.BLOCKED, out_mismatch.artifact.artifact_status)
        self.assertIn(M09_R2_BENCHMARK_BASIS_MISMATCH, {d.code for d in out_mismatch.artifact.diagnostics})
        assert out_mismatch.artifact.path_b_ordinary_big_loss_observation is not None
        self.assertFalse(out_mismatch.artifact.path_b_ordinary_big_loss_observation.benchmark_basis_matched)
        self.assertIsNone(out_mismatch.artifact.path_b_ordinary_big_loss_observation.mainline_big_loss_ratio)

        # (b2) Missing big_loss_known_denom -> UNKNOWN, mainline_big_loss_ratio=None (NEVER uses member_count=100!)
        m01_no_denom = replace(m01_40, big_loss_known_denom=None, big_loss_unknown_or_na_count=None)
        out_no_denom = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(calendar=_cal_open(), live_snapshot=snap100, m01_facts=m01_no_denom, m02_env=m02_selloff),
        )
        assert isinstance(out_no_denom.artifact, FadeR2SentimentResult)
        self.assertEqual(ArtifactStatus.UNKNOWN, out_no_denom.artifact.artifact_status)
        assert out_no_denom.artifact.path_b_ordinary_big_loss_observation is not None
        self.assertIsNone(out_no_denom.artifact.path_b_ordinary_big_loss_observation.mainline_big_loss_ratio)
        self.assertIn(M09_R2_RELATIVE_BENCHMARK_MISSING, {d.code for d in out_no_denom.artifact.diagnostics})

        # (b3) Invalid big_loss count (> known_denom) -> BLOCKED
        out_bad_bl = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap100,
                m01_facts=replace(m01_40, big_loss_count=60, big_loss_known_denom=50, big_loss_unknown_or_na_count=50),
                m02_env=m02_selloff,
            ),
        )
        assert out_bad_bl.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_bad_bl.artifact.artifact_status)
        self.assertIn(M09_R2_INVALID_COUNT_OR_DENOM, {d.code for d in out_bad_bl.artifact.diagnostics})

        # (c) Tri-state limit-up: ==0 -> True/None; is None -> None/None (NEVER False!)
        out_zero_lu = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap100,
                m01_facts=replace(m01_40, limit_up_count=0),
                m02_env=m02_selloff,
            ),
        )
        assert isinstance(out_zero_lu.artifact, FadeR2SentimentResult)
        assert out_zero_lu.artifact.path_b_ordinary_big_loss_observation is not None
        self.assertIs(True, out_zero_lu.artifact.path_b_ordinary_big_loss_observation.zero_limit_up_fact)
        self.assertIsNone(out_zero_lu.artifact.path_b_ordinary_big_loss_observation.loss_to_limit_up_ratio)
        self.assertIn(M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN, {d.code for d in out_zero_lu.artifact.diagnostics})

        # Path A 60% + Path B limit_up_count=None -> zero_limit_up_fact MUST be None (never False!)
        out_none_lu = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap100,
                m01_facts=replace(m01_40, limit_down_count=60, limit_up_count=None),
                m02_env=m02_selloff,
            ),
        )
        assert isinstance(out_none_lu.artifact, FadeR2SentimentResult)
        assert out_none_lu.artifact.path_b_ordinary_big_loss_observation is not None
        self.assertIsNone(out_none_lu.artifact.path_b_ordinary_big_loss_observation.zero_limit_up_fact)
        self.assertIsNone(out_none_lu.artifact.path_b_ordinary_big_loss_observation.loss_to_limit_up_ratio)
        self.assertIn(M09_R2_LIMIT_UP_COUNT_UNKNOWN, {d.code for d in out_none_lu.artifact.diagnostics})

        # Exhaustive 16-cell sweep
        path_b_4 = (
            R2PathBState.FROZEN_RULE_TRIGGERED,
            R2PathBState.NO_COLLAPSE_EVIDENCE,
            R2PathBState.RULE_TBD_OBSERVATION_ONLY,
            R2PathBState.UNKNOWN_ZERO_LIMIT_UP_OR_NO_BENCHMARK,
        )
        cells = 0
        for cov, hit_opts in (
            (R2CoverageState.RELIABLE_COVERAGE, (True, False)),
            (R2CoverageState.UPSTREAM_DF07_BLOCKED, (None,)),
            (R2CoverageState.INSUFFICIENT_OR_ZERO_DENOM, (None,)),
        ):
            for hit in hit_opts:
                for pb in path_b_4:
                    cells += 1
                    sig, elig, auth, st, _ = resolve_e4_16_cell(
                        cov, threshold_ge_50pct_hit=hit, path_b_state=pb
                    )
                    if cov is R2CoverageState.RELIABLE_COVERAGE and hit is True:
                        self.assertEqual(
                            R2SignalLayer.OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY, sig
                        )
                        self.assertFalse(elig)
                        self.assertEqual(R2ConfirmationAuthority.OWNER_TONY_REQUIRED, auth)
                    if cov is R2CoverageState.UPSTREAM_DF07_BLOCKED:
                        self.assertEqual(ArtifactStatus.BLOCKED, st)
                    if cov is R2CoverageState.INSUFFICIENT_OR_ZERO_DENOM:
                        self.assertEqual(ArtifactStatus.UNKNOWN, st)
        self.assertEqual(16, cells)

    # ------------------------------------------------------------------
    # U-M09-09: R1 x R2 36-cell joint non-veto & zero E1 risk-gate dependency
    # ------------------------------------------------------------------
    def test_u_m09_09_r1_r2_36_cell_non_veto_and_no_e1_risk_gate(self) -> None:
        snap10 = _live_snap((LiveScopeEntryView(ML1, True, SCOPE1, _members(10)),))
        req_r1 = FadeR1StructuralRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-r1-ind",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            m03_pinned_version_ref=M03_REF,
            persist_to_m12=False,
        )
        req_r2 = FadeR2SentimentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-r2-ind",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            m02_pinned_version_ref=None,
            persist_to_m12=False,
        )

        # Case (a): R1=UNKNOWN paired with R2>=50% -> R2 preserved, zero veto
        r1_unk = evaluate_fade_r1_structural_from_inputs(
            req_r1,
            M09E3PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap10,
                m03_tech=M03TechnicalEvidenceView(
                    read_status=ArtifactStatus.COMPLETE,
                    pinned_version_ref=M03_REF,
                    save_status=SaveStatus.SAVED,
                    publish_eligibility=PublishEligibility.PUBLISHABLE,
                    artifact_status=ArtifactStatus.COMPLETE,
                    mainline_id=ML1,
                    scope_version=SCOPE1,
                    trade_date=DAY,
                    cutoff_at=CUTOFF_SH,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    df06b_series_available=True,
                    price_series_basis="CURRENT_BASKET",
                    rc03_3_4_frozen=True,
                    form_a_state=R1FormAStructuralState.UNKNOWN_NOT_YET_OBSERVED,
                    form_b_state=R1FormBObservationState.UNKNOWN_OR_TBD,
                ),
            ),
        ).artifact
        r2_50 = evaluate_fade_r2_sentiment_from_inputs(
            req_r2,
            M09E4PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap10,
                m01_facts=M01MainlineFactsView(
                    read_status=ArtifactStatus.COMPLETE,
                    trade_date=DAY,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    breadth_status=ArtifactStatus.COMPLETE,
                    member_count=10,
                    adv_count=0,
                    dec_count=10,
                    flat_count=0,
                    big_loss_count=8,
                    tushare_large_net_yuan=None,
                    f10_source_status=F10_RETIRED_STATUS,
                    df07_limit_status=ArtifactStatus.COMPLETE,
                    known_limit_denom=10,
                    unknown_or_na_limit_count=0,
                    limit_up_count=0,
                    limit_down_count=6,
                ),
            ),
        ).artifact
        assert isinstance(r1_unk, FadeR1StructuralResult)
        assert isinstance(r2_50, FadeR2SentimentResult)
        joint_a = evaluate_r1_r2_joint_non_veto(r1_unk, r2_50)
        self.assertEqual(ArtifactStatus.UNKNOWN, joint_a["r1_status"])
        self.assertTrue(joint_a["r2_preserved"])
        self.assertFalse(joint_a["r2_vetoed_by_r1"])
        self.assertEqual(
            R2SignalLayer.OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY,
            joint_a["r2_signal_layer"],
        )

        # Case (b): R2=BLOCKED paired with R1=S3 effective break -> R1 preserved, zero veto
        r1_s3 = evaluate_fade_r1_structural_from_inputs(
            req_r1,
            M09E3PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap10,
                m03_tech=M03TechnicalEvidenceView(
                    read_status=ArtifactStatus.COMPLETE,
                    pinned_version_ref=M03_REF,
                    save_status=SaveStatus.SAVED,
                    publish_eligibility=PublishEligibility.PUBLISHABLE,
                    artifact_status=ArtifactStatus.COMPLETE,
                    mainline_id=ML1,
                    scope_version=SCOPE1,
                    trade_date=DAY,
                    cutoff_at=CUTOFF_SH,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    df06b_series_available=True,
                    price_series_basis="CURRENT_BASKET",
                    rc03_3_4_frozen=True,
                    form_a_state=R1FormAStructuralState.EFFECTIVE_BREAK_CONFIRMED,
                    form_b_state=R1FormBObservationState.NO_CRASH_EVIDENCE,
                ),
            ),
        ).artifact
        r2_blk = evaluate_fade_r2_sentiment_from_inputs(
            req_r2,
            M09E4PureInputs(
                calendar=_cal_open(),
                live_snapshot=snap10,
                m01_facts=M01MainlineFactsView(
                    read_status=ArtifactStatus.COMPLETE,
                    trade_date=DAY,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    breadth_status=ArtifactStatus.COMPLETE,
                    member_count=10,
                    adv_count=2,
                    dec_count=8,
                    flat_count=0,
                    big_loss_count=3,
                    tushare_large_net_yuan=None,
                    f10_source_status=F10_RETIRED_STATUS,
                    df07_limit_status=ArtifactStatus.BLOCKED,
                ),
            ),
        ).artifact
        assert isinstance(r1_s3, FadeR1StructuralResult)
        assert isinstance(r2_blk, FadeR2SentimentResult)
        joint_b = evaluate_r1_r2_joint_non_veto(r1_s3, r2_blk)
        self.assertTrue(joint_b["r1_preserved"])
        self.assertFalse(joint_b["r1_vetoed_by_r2"])
        self.assertEqual(ArtifactStatus.BLOCKED, joint_b["r2_status"])

        # Exhaustive 6 x 6 = 36 cells non-veto verification
        all_6 = (
            ArtifactStatus.COMPLETE,
            ArtifactStatus.PARTIAL,
            ArtifactStatus.NOT_EVALUABLE,
            ArtifactStatus.UNKNOWN,
            ArtifactStatus.BLOCKED,
            ArtifactStatus.FAILED,
        )
        grid_count = 0
        for s1 in all_6:
            for s2 in all_6:
                grid_count += 1
                j = evaluate_r1_r2_joint_non_veto(
                    replace(r1_s3, artifact_status=s1),
                    replace(r2_50, artifact_status=s2),
                )
                self.assertEqual(s1 in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL), j["r1_preserved"])
                self.assertEqual(s2 in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL), j["r2_preserved"])
                self.assertFalse(j["r1_vetoed_by_r2"])
                self.assertFalse(j["r2_vetoed_by_r1"])
                self.assertEqual(DEPENDENCY_NONE, j["r1_dependency"])
                self.assertEqual(DEPENDENCY_NONE, j["r2_dependency"])
                self.assertEqual(DEPENDENCY_NONE, j["cycle_risk_gate_dependency_r1"])
                self.assertEqual(DEPENDENCY_NONE, j["cycle_risk_gate_dependency_r2"])
        self.assertEqual(36, grid_count)

    # ------------------------------------------------------------------
    # U-M09-10: E5 (RC-11) slice binding, read_status separation, sandwich gap & conflict precedence
    # ------------------------------------------------------------------
    def test_u_m09_10_e5_persistence_binding_sandwich_gap_and_conflict(self) -> None:
        # Open trading dates with a weekend (2026-11-28 Sat, 2026-11-29 Sun skipped)
        d_m4 = date(2026, 11, 27)  # Fri
        d_m3 = date(2026, 11, 30)  # Mon
        d_m2 = date(2026, 12, 1)   # Tue (sandwich gap day)
        d_m1 = date(2026, 12, 2)   # Wed
        d_0 = date(2026, 12, 3)    # Thu (trade_date)
        open_win = (d_m4, d_m3, d_m2, d_m1, d_0)

        def _valid_slice(d: date, ref: str, *, risk: bool | None = True) -> HistoricalE1DaySlice:
            return HistoricalE1DaySlice(
                trade_date=d,
                record_class=HistoryDayRecordClass.ELIGIBLE_VALID_E1,
                mainline_id=ML1,
                read_semantics=READ_SEMANTICS_PHASE1A,
                pinned_version_ref=ref,
                save_status=SaveStatus.SAVED,
                artifact_status=ArtifactStatus.PARTIAL,
                publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                cutoff_at=datetime(d.year, d.month, d.day, 16, 0, 0, tzinfo=TZ_SH),
                daily_strength_label=None,
                risk_observation_confirmed=risk,
            )

        req_e5 = MainlinePersistenceRequest(
            trade_date=d_0,
            cutoff_at=CUTOFF_SH,
            run_id="run-e5",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            window_start_date=d_m4,
            persist_to_m12=False,
        )

        # (a) Sandwich gap day T-2: both GAP_NO_RECORD and GAP_SAVED_NON_EFFECTIVE_AUDIT (saved FAILED/WITHHELD)
        for gap_kind, gap_slice in (
            (
                "no_record",
                HistoricalE1DaySlice(
                    trade_date=d_m2,
                    record_class=HistoryDayRecordClass.GAP_NO_RECORD,
                    mainline_id=None,
                    read_semantics=None,
                    pinned_version_ref=None,
                    save_status=None,
                    artifact_status=None,
                    publish_eligibility=None,
                    cutoff_at=None,
                ),
            ),
            (
                "saved_failed_audit",
                HistoricalE1DaySlice(
                    trade_date=d_m2,
                    record_class=HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT,
                    mainline_id=ML1,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    pinned_version_ref="m12:e1:20261201:failed",
                    save_status=SaveStatus.SAVED,
                    artifact_status=ArtifactStatus.FAILED,
                    publish_eligibility=PublishEligibility.WITHHELD,
                    cutoff_at=datetime(2026, 12, 1, 16, 0, 0, tzinfo=TZ_SH),
                ),
            ),
        ):
            with self.subTest(sandwich_gap=gap_kind):
                series = HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.COMPLETE,
                    mainline_id=ML1,
                    window_start_date=d_m4,
                    window_end_date=d_0,
                    slices=(
                        _valid_slice(d_m4, "m12:e1:20261127:v1", risk=True),
                        _valid_slice(d_m3, "m12:e1:20261130:v1", risk=True),
                        gap_slice,
                        _valid_slice(d_m1, "m12:e1:20261202:v1", risk=True),
                        _valid_slice(d_0, "m12:e1:20261203:v1", risk=True),
                    ),
                )
                out = evaluate_mainline_persistence_from_inputs(
                    req_e5,
                    M09E5PureInputs(
                        calendar=_cal_open(d_0, open_win),
                        live_snapshot=_live_snap(),
                        history_series=series,
                    ),
                )
                assert isinstance(out.artifact, MainlinePersistenceResult)
                # Saved FAILED audit does NOT trigger today's E5 read failure!
                self.assertEqual(ArtifactStatus.PARTIAL, out.artifact.artifact_status)
                self.assertEqual(5, out.artifact.open_trading_day_count)  # weekend stripped
                # Consecutive analyzed days interrupted at T-2 -> 2 (NEVER bridged to 4!)
                self.assertEqual(2, out.artifact.consecutive_analyzed_trading_days.days)
                self.assertEqual(ArtifactStatus.PARTIAL, out.artifact.consecutive_analyzed_trading_days.status)
                # Risk observation independently counts 2
                self.assertEqual(2, out.artifact.risk_observation_persistence_stats.days)
                # Strength stats NOT_EVALUABLE, days=None
                self.assertEqual(
                    ArtifactStatus.NOT_EVALUABLE,
                    out.artifact.strength_persistence_stats.consecutive_strong_days.status,
                )
                self.assertIsNone(
                    out.artifact.strength_persistence_stats.consecutive_strong_days.days
                )
                self.assertEqual((d_m2,), out.artifact.missing_trading_dates)
                self.assertEqual(1, len(out.artifact.gap_and_discontinuity_audit))
                self.assertEqual(
                    gap_slice.record_class,
                    out.artifact.gap_and_discontinuity_audit[0].record_class,
                )
                self.assertFalse(out.artifact.backwrite_to_cycle_or_fade)
                self.assertFalse(out.artifact.triggers_live_or_fade)
                self.assertIn(
                    M09_E5_DISCONTINUITY_GAP_DETECTED,
                    {d.code for d in out.artifact.diagnostics},
                )

        # (b) Echo mismatch, wrong mainline_id, non-CURRENT_READ, unsaved draft, out-of-window -> BLOCKED
        req_pinned = replace(
            req_e5, pinned_e1_refs_by_date=((d_m1, "m12:e1:expected-A"), (d_0, "m12:e1:20261203:v1"))
        )
        out_echo_bad = evaluate_mainline_persistence_from_inputs(
            req_pinned,
            M09E5PureInputs(
                calendar=_cal_open(d_0, open_win),
                live_snapshot=_live_snap(),
                history_series=HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.COMPLETE,
                    mainline_id=ML1,
                    window_start_date=d_m4,
                    window_end_date=d_0,
                    slices=(
                        _valid_slice(d_m1, "m12:e1:returned-B"),
                        _valid_slice(d_0, "m12:e1:20261203:v1"),
                    ),
                ),
            ),
        )
        assert out_echo_bad.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_echo_bad.artifact.artifact_status)
        self.assertIn(M09_E5_INVALID_WINDOW_OR_REF, {d.code for d in out_echo_bad.artifact.diagnostics})

        bad_slice_cases = [
            replace(_valid_slice(d_0, "m12:e1:v1"), mainline_id="ML-OTHER"),
            replace(_valid_slice(d_0, "m12:e1:v1"), read_semantics="STRICT_PIT"),
            replace(_valid_slice(d_0, "m12:e1:v1"), save_status=SaveStatus.NOT_ATTEMPTED),
            _valid_slice(date(2026, 12, 4), "m12:e1:future"),  # > trade_date
        ]
        for idx, b_sl in enumerate(bad_slice_cases):
            with self.subTest(bad_slice_idx=idx):
                out_b = evaluate_mainline_persistence_from_inputs(
                    req_e5,
                    M09E5PureInputs(
                        calendar=_cal_open(d_0, open_win),
                        live_snapshot=_live_snap(),
                        history_series=HistoricalE1SeriesReadResult(
                            read_status=ArtifactStatus.COMPLETE,
                            mainline_id=ML1,
                            slices=(b_sl,),
                        ),
                    ),
                )
                assert out_b.artifact is not None
                self.assertEqual(ArtifactStatus.BLOCKED, out_b.artifact.artifact_status)
                self.assertIn(M09_E5_INVALID_WINDOW_OR_REF, {d.code for d in out_b.artifact.diagnostics})

        # (c) History read_status BLOCKED / UNKNOWN with empty slices NEVER collapses to NOT_EVALUABLE!
        out_blk_empty = evaluate_mainline_persistence_from_inputs(
            req_e5,
            M09E5PureInputs(
                calendar=_cal_open(d_0, open_win),
                live_snapshot=_live_snap(),
                history_series=HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.BLOCKED, mainline_id=ML1, slices=()
                ),
            ),
        )
        assert out_blk_empty.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_blk_empty.artifact.artifact_status)

        out_unk_empty = evaluate_mainline_persistence_from_inputs(
            req_e5,
            M09E5PureInputs(
                calendar=_cal_open(d_0, open_win),
                live_snapshot=_live_snap(),
                history_series=HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.UNKNOWN, mainline_id=ML1, slices=()
                ),
            ),
        )
        assert out_unk_empty.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_unk_empty.artifact.artifact_status)
        self.assertIn(M09_E5_HISTORY_READ_UNKNOWN, {d.code for d in out_unk_empty.artifact.diagnostics})

        # (d) effective_version_conflict causing 0 eligible samples -> UNKNOWN (precedence over NOT_EVALUABLE!)
        out_conflict = evaluate_mainline_persistence_from_inputs(
            req_e5,
            M09E5PureInputs(
                calendar=_cal_open(d_0, open_win),
                live_snapshot=_live_snap(),
                history_series=HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.COMPLETE,
                    mainline_id=ML1,
                    slices=(
                        HistoricalE1DaySlice(
                            trade_date=d_0,
                            record_class=HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT,
                            mainline_id=ML1,
                            read_semantics=READ_SEMANTICS_PHASE1A,
                            pinned_version_ref=None,
                            save_status=SaveStatus.SAVED,
                            artifact_status=None,
                            publish_eligibility=None,
                            cutoff_at=CUTOFF_SH,
                            effective_version_conflict=True,
                        ),
                    ),
                ),
            ),
        )
        assert isinstance(out_conflict.artifact, MainlinePersistenceResult)
        self.assertEqual(ArtifactStatus.UNKNOWN, out_conflict.artifact.artifact_status)
        self.assertIsNone(out_conflict.artifact.consecutive_analyzed_trading_days.days)
        self.assertIn(
            M09_E5_EFFECTIVE_VERSION_CONFLICT,
            {d.code for d in out_conflict.artifact.diagnostics},
        )

        # (e) Pure 0 eligible samples -> NOT_EVALUABLE; M12 read FAILED -> FAILED
        out_zero = evaluate_mainline_persistence_from_inputs(
            req_e5,
            M09E5PureInputs(
                calendar=_cal_open(d_0, open_win),
                live_snapshot=_live_snap(),
                history_series=HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.COMPLETE, mainline_id=ML1, slices=()
                ),
            ),
        )
        assert isinstance(out_zero.artifact, MainlinePersistenceResult)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_zero.artifact.artifact_status)
        self.assertIsNone(out_zero.artifact.consecutive_analyzed_trading_days.days)
        self.assertIn(M09_E5_ZERO_ELIGIBLE_HISTORY, {d.code for d in out_zero.artifact.diagnostics})

        out_read_fail = evaluate_mainline_persistence_from_inputs(
            req_e5,
            M09E5PureInputs(
                calendar=_cal_open(d_0, open_win),
                live_snapshot=_live_snap(),
                history_series=HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.FAILED, mainline_id=ML1, slices=()
                ),
            ),
        )
        assert out_read_fail.artifact is not None
        self.assertEqual(ArtifactStatus.FAILED, out_read_fail.artifact.artifact_status)
        self.assertIn(M09_UPSTREAM_READ_FAILED, {d.code for d in out_read_fail.artifact.diagnostics})

    # ------------------------------------------------------------------
    # U-M09-11: M12 3-state handover, unsaved isolation & full complement failure
    # ------------------------------------------------------------------
    def test_u_m09_11_m12_handover_3_state_and_complete_complement_failure(self) -> None:
        # Build a PUBLISHABLE_WITH_LIMITS E4 artifact (GV-2) to verify NOT_PUBLISHED override
        snap10 = _live_snap((LiveScopeEntryView(ML1, True, SCOPE1, _members(10)),))
        m01_gv2 = M01MainlineFactsView(
            read_status=ArtifactStatus.COMPLETE,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            breadth_status=ArtifactStatus.COMPLETE,
            member_count=10,
            adv_count=0,
            dec_count=10,
            flat_count=0,
            big_loss_count=8,
            tushare_large_net_yuan=None,
            f10_source_status=F10_RETIRED_STATUS,
            df07_limit_status=ArtifactStatus.COMPLETE,
            known_limit_denom=10,
            unknown_or_na_limit_count=0,
            limit_up_count=0,
            limit_down_count=6,
            big_loss_known_denom=10,
            big_loss_unknown_or_na_count=0,
            big_loss_threshold_basis_id="BASIS_BIG_LOSS_SAMPLE_V1",
            big_loss_denom_basis_id="BASIS_KNOWN_DENOM_SAMPLE_V1",
            relay_and_breadth_deterioration_refs=("m01:breadth:20261203:ML-2026-001",),
        )
        m02_gv2 = M02MarketEnvView(
            read_status=ArtifactStatus.COMPLETE,
            pinned_version_ref=M02_REF,
            save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            artifact_status=ArtifactStatus.PARTIAL,
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            market_big_loss_ref="m12:m02:20261203:v1:e05",
            market_big_loss_known_denom=5000,
            market_big_loss_coverage_ratio="1",
            market_big_loss_threshold_basis_id="BASIS_BIG_LOSS_SAMPLE_V1",
            market_big_loss_denom_basis_id="BASIS_KNOWN_DENOM_SAMPLE_V1",
            relative_benchmark_status=ArtifactStatus.PARTIAL,
        )
        req_e4 = FadeR2SentimentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-handover",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            m02_pinned_version_ref=M02_REF,
            study_version="m09-e4-20261203-ML-2026-001-v1",
            persist_to_m12=False,
        )
        # (a) persist_to_m12=False -> NOT_ATTEMPTED, positive eligibility forced to NOT_PUBLISHED
        out_unsaved = evaluate_fade_r2_sentiment_from_inputs(
            req_e4,
            M09E4PureInputs(calendar=_cal_open(), live_snapshot=snap10, m01_facts=m01_gv2, m02_env=m02_gv2),
        )
        assert out_unsaved.artifact is not None
        art = out_unsaved.artifact
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_unsaved.save_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, art.digest_publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_unsaved.publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, art.publish_eligibility)
        self.assertEqual(ArtifactStatus.PARTIAL, out_unsaved.job_status)
        self.assertTrue(verify_m09_digest(art))
        self.assertEqual(GV2_EXPECTED_SHA256, art.content_digest)

        # (b) persist_to_m12=True complete complement of save failures
        failure_cases: list[tuple[str, M09HandoverReceipt | None, str | None, str]] = [
            ("exception", None, "RuntimeError: disk full", M09_M12_SAVE_FAILED),
            ("none_receipt", None, None, M09_M12_SAVE_FAILED),
            ("save_failed", M09HandoverReceipt(SaveStatus.SAVE_FAILED, None, None), None, M09_M12_SAVE_FAILED),
            (
                "version_conflict",
                M09HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, error_code=M09_STUDY_VERSION_CONFLICT),
                None,
                M09_STUDY_VERSION_CONFLICT,
            ),
            ("anomalous_not_attempted", M09HandoverReceipt(SaveStatus.NOT_ATTEMPTED, "m12:ref:1", art.content_digest), None, M09_M12_SAVE_FAILED),
            ("blank_ref", M09HandoverReceipt(SaveStatus.SAVED, "   ", art.content_digest), None, M09_M12_SAVE_FAILED),
            ("none_digest", M09HandoverReceipt(SaveStatus.SAVED, "m12:ref:1", None), None, M09_PINNED_VERSION_MISMATCH),
            ("mismatch_digest", M09HandoverReceipt(SaveStatus.SAVED, "m12:ref:1", "0" * 64), None, M09_PINNED_VERSION_MISMATCH),
        ]
        for label, receipt, exc_msg, expected_code in failure_cases:
            with self.subTest(handover_failure=label):
                res = apply_handover_receipt(
                    art, persist_to_m12=True, receipt=receipt, handover_exception=exc_msg
                )
                assert res.artifact is not None
                self.assertEqual(SaveStatus.SAVE_FAILED, res.save_status)
                self.assertIsNone(res.pinned_version_ref)
                self.assertEqual(PublishEligibility.NOT_PUBLISHED, res.publish_eligibility)
                self.assertEqual(PublishEligibility.NOT_PUBLISHED, res.artifact.publish_eligibility)
                self.assertEqual(ArtifactStatus.FAILED, res.job_status)
                # Computed content & digest completely untouched!
                self.assertEqual(art.artifact_status, res.artifact.artifact_status)
                self.assertEqual(art.digest_publish_eligibility, res.artifact.digest_publish_eligibility)
                self.assertEqual(art.content_digest, res.artifact.content_digest)
                self.assertTrue(verify_m09_digest(res.artifact))
                self.assertIn(expected_code, {d.code for d in res.handover_diagnostics})

        # (c) Valid SAVED & idempotent rerun
        ok_receipt = M09HandoverReceipt(
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m09-e4:20261203:ML-2026-001:v1",
            echoed_content_digest=art.content_digest,
        )
        res_ok_1 = apply_handover_receipt(art, persist_to_m12=True, receipt=ok_receipt)
        res_ok_2 = apply_handover_receipt(art, persist_to_m12=True, receipt=ok_receipt)
        self.assertEqual(SaveStatus.SAVED, res_ok_1.save_status)
        self.assertEqual(SaveStatus.SAVED, res_ok_2.save_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, res_ok_1.publish_eligibility)
        self.assertEqual("m12:m09-e4:20261203:ML-2026-001:v1", res_ok_1.pinned_version_ref)
        self.assertEqual(ArtifactStatus.PARTIAL, res_ok_1.job_status)

    # ------------------------------------------------------------------
    # U-M09-12: M09-DIGEST-v1 Golden Vectors GV-1 & GV-2, version collision-freedom & determinism
    # ------------------------------------------------------------------
    def test_u_m09_12_golden_vectors_and_deterministic_rerun(self) -> None:
        # (a) GV-1: E1_SINGLE_CYCLE exact 4,460 bytes & SHA-256
        out_gv1_sh = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(cutoff=CUTOFF_SH, run_id="run-gv1-sh", persist_to_m12=False),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(cutoff=CUTOFF_SH),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(cutoff=CUTOFF_SH),
                m10_pre=_m10a_gv1(),
            ),
        )
        assert out_gv1_sh.artifact is not None
        pre_gv1 = canonical_digest_preimage(out_gv1_sh.artifact).encode("utf-8")
        self.assertEqual(GV1_EXPECTED_BYTES, len(pre_gv1))
        self.assertEqual(GV1_EXPECTED_SHA256, out_gv1_sh.artifact.content_digest)
        self.assertEqual(DIGEST_SCHEMA_VERSION, out_gv1_sh.artifact.digest_schema_version)

        # (b) GV-2: E4_FADE_R2 exact 2,803 bytes & SHA-256
        snap10 = _live_snap((LiveScopeEntryView(ML1, True, SCOPE1, _members(10)),))
        m01_gv2 = M01MainlineFactsView(
            read_status=ArtifactStatus.COMPLETE,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            breadth_status=ArtifactStatus.COMPLETE,
            member_count=10,
            adv_count=0,
            dec_count=10,
            flat_count=0,
            big_loss_count=8,
            tushare_large_net_yuan=None,
            f10_source_status=F10_RETIRED_STATUS,
            df07_limit_status=ArtifactStatus.COMPLETE,
            known_limit_denom=10,
            unknown_or_na_limit_count=0,
            limit_up_count=0,
            limit_down_count=6,
            big_loss_known_denom=10,
            big_loss_unknown_or_na_count=0,
            big_loss_threshold_basis_id="BASIS_BIG_LOSS_SAMPLE_V1",
            big_loss_denom_basis_id="BASIS_KNOWN_DENOM_SAMPLE_V1",
            relay_and_breadth_deterioration_refs=("m01:breadth:20261203:ML-2026-001",),
        )
        m02_gv2 = M02MarketEnvView(
            read_status=ArtifactStatus.COMPLETE,
            pinned_version_ref=M02_REF,
            save_status=SaveStatus.SAVED,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            artifact_status=ArtifactStatus.PARTIAL,
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            market_big_loss_ref="m12:m02:20261203:v1:e05",
            market_big_loss_known_denom=5000,
            market_big_loss_coverage_ratio="1",
            market_big_loss_threshold_basis_id="BASIS_BIG_LOSS_SAMPLE_V1",
            market_big_loss_denom_basis_id="BASIS_KNOWN_DENOM_SAMPLE_V1",
            relative_benchmark_status=ArtifactStatus.PARTIAL,
        )
        req_gv2 = FadeR2SentimentRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="run-gv2-sh",
            purpose=PURPOSE,
            exchange="SSE",
            mainline_id=ML1,
            live_snapshot_version=LIVE_SNAP_V1,
            m02_pinned_version_ref=M02_REF,
            study_version="m09-e4-20261203-ML-2026-001-v1",
            persist_to_m12=False,
        )
        out_gv2 = evaluate_fade_r2_sentiment_from_inputs(
            req_gv2,
            M09E4PureInputs(calendar=_cal_open(), live_snapshot=snap10, m01_facts=m01_gv2, m02_env=m02_gv2),
        )
        assert out_gv2.artifact is not None
        pre_gv2 = canonical_digest_preimage(out_gv2.artifact).encode("utf-8")
        self.assertEqual(GV2_EXPECTED_BYTES, len(pre_gv2))
        self.assertEqual(GV2_EXPECTED_SHA256, out_gv2.artifact.content_digest)

        # (c) +08:00 vs UTC, different run_id, unsaved vs saved -> identical digest & default study_version
        out_gv1_utc = evaluate_single_mainline_cycle_from_inputs(
            _req_e1(cutoff=CUTOFF_UTC, run_id="run-gv1-utc-other", persist_to_m12=False),
            M09E1PureInputs(
                calendar=_cal_open(),
                live_snapshot=_live_snap(cutoff=CUTOFF_UTC),
                m01_facts=_m01_e1_gv1(),
                m02_env=_m02_gv1(cutoff=CUTOFF_UTC),
                m10_pre=_m10a_gv1(),
            ),
        )
        assert out_gv1_utc.artifact is not None
        self.assertEqual(GV1_EXPECTED_SHA256, out_gv1_utc.artifact.content_digest)

        # Default study_version stability across TZ & run_id, collision-freedom across pinned inputs
        v_sh = derive_study_version(_req_e1(cutoff=CUTOFF_SH, run_id="r1", study_version=None))
        v_utc = derive_study_version(_req_e1(cutoff=CUTOFF_UTC, run_id="r2", study_version=None))
        v_diff_m02 = derive_study_version(
            _req_e1(cutoff=CUTOFF_SH, run_id="r1", m02_ref="m12:m02:20261203:v2", study_version=None)
        )
        v_diff_m06 = derive_study_version(
            _req_e1(cutoff=CUTOFF_SH, run_id="r1", m06_ref=M06_REF, study_version=None)
        )
        self.assertEqual(v_sh, v_utc)
        self.assertTrue(v_sh.startswith("m09-e1-20261203-ML-2026-001-"))
        self.assertNotEqual(v_sh, v_diff_m02)
        self.assertNotEqual(v_sh, v_diff_m06)


if __name__ == "__main__":
    unittest.main()
