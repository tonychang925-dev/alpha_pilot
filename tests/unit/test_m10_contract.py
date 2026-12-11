"""Offline pure-function and contract unit tests for M10 Contract v0.1.1 (U-M10-01 .. U-M10-19).

Zero unittest.mock, zero stub/fake/fallback shortcuts, zero SQL.
Uses explicit immutable contract DTOs, explicit in-memory repository implementations
of the M10 Protocols, pure state-machine verification across all exhaustive proof cells
(Stage A 5 states, Stage B1 25+48+1 cells, Stage B2 36 cells, Stage B3 2+32 cells, Stage C 3 states),
and byte-exact verification of M10-DIGEST-v1 Golden Vectors GV-1 and GV-2.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m03 import (
    CompositeStatus as M03CompositeStatus,
    M03FrameworkAuditRecord,
    M03ObjectRunOutput,
    ObjectType as M03ObjectType,
    PublishEligibility as M03PublishEligibility,
    ResultUsage as M03ResultUsage,
)
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m10 import (
    DIGEST_SCHEMA_VERSION,
    M10_ANCHOR_OUTSIDE_CURRENT_SCOPE,
    M10_AP_R7_NOT_LIVE_OR_BLOCKED,
    M10_AP_R13_DUPLICATE_LEADER_CONFLICT,
    M10_CALENDAR_EXCHANGE_BLOCKED,
    M10_CALENDAR_READ_FAILED,
    M10_CALENDAR_UNKNOWN,
    M10_CANDIDATE_CHANNEL_DEGRADED,
    M10_CUTOFF_ORDER_VIOLATION,
    M10_E2_CAUSAL_VERSION_CHAIN_MISMATCH,
    M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED,
    M10_E2_UPSTREAM_NOT_EVALUABLE,
    M10_E2_UPSTREAM_READ_FAILED,
    M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS,
    M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH,
    M10_EMPTY_VERIFIED_SCOPE,
    M10_F10_SOURCE_RETIRED,
    M10_FORBIDDEN_INPUT_DETECTED,
    M10_INTERNAL_ENGINE_FAILED,
    M10_INVALID_CUTOFF,
    M10_INVALID_REQUEST_CONTEXT,
    M10_INVARIANT_VIOLATION,
    M10_LIVE_OR_SCOPE_UNKNOWN,
    M10_LIVE_SNAPSHOT_READ_FAILED,
    M10_M01_DF07_BLOCKED,
    M10_M01_ECHO_MISMATCH_BLOCKED,
    M10_M01_FACT_READ_FAILED,
    M10_M01_ROWS_MISSING_UNKNOWN,
    M10_M03_BINDING_OR_UNPINNED_BLOCKED,
    M10_M03_NON_SSE_BLOCKED,
    M10_M03_READ_FAILED,
    M10_M12_SAVE_FAILED,
    M10_MARKET_CLOSED,
    M10_OPEN_ITEMS,
    M10_PEAK_WINDOW_RULE_TBD,
    M10_PINNED_VERSION_MISMATCH,
    M10_PRIOR_IDENTITY_UNKNOWN,
    M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
    M10_PRIOR_ROLE_READ_FAILED,
    M10_STUDY_RULE_TBD,
    M10_STUDY_VERSION_CONFLICT,
    M10_UNAPPLIED_CONFIRMATION_EXCLUDED,
    M10_ZERO_LIVE_DAY,
    PRIOR_ANCHOR_BASIS_T_MINUS_1,
    READ_SEMANTICS_PHASE1A,
    AnchorTDayPerformanceFacts,
    CalendarDayView,
    CandidateChannelStatus,
    ChannelAFormalAndObjectiveFacts,
    ComponentStatusRecord,
    E2FactualEvidenceLayer,
    E2ResearchJudgmentLayer,
    FactSectionState,
    FormalAnchorIdentityRecord,
    FormalAuthorityLevel,
    FormalRoleRecordView,
    FormalRoleType,
    HeightSurpassChallengerFact,
    HeightSurpassFacts,
    IsolatedCandidateItem,
    IsolatedUnconfirmedCandidatesChannel,
    LeaderFourState,
    LeaderFourStateStudy,
    LiveScopeEntryView,
    M01ScopeRoleFactsReadResult,
    M01StockFactView,
    M03StockBinding,
    M03StockTechnicalView,
    M09CycleDependency,
    M09SingleCycleView,
    M10EntryKind,
    M10HandoverReceipt,
    M10LeaderStudyRuleSlot,
    M10M01FactReadPort,
    M10M12FormalHistoryReadPort,
    M10M12HandoverPort,
    M10M12UpstreamArtifactReadPort,
    M10StageId,
    M10ZhongjunStudyRuleSlot,
    MultiMainlineIsolationAudit,
    PinnedLiveSnapshotReadResult,
    PinnedM03ReadResult,
    PinnedM09E1ReadResult,
    PinnedPriorRoleSnapshotReadResult,
    PinnedRC08aReadResult,
    PostCycleRoleStudyRequest,
    PostCycleRoleStudyResult,
    PreCycleRoleFactsRequest,
    PreCycleRoleFactsResult,
    PriorAnchorAggregateState,
    PriorFormalRoleAnchors,
    PriorRoleAnchorState,
    RoleCandidateProposal,
    RoleCandidateProposalKind,
    StockObjectivePerfFact,
    TDayChallengeFacts,
    UnconfirmedRoleCandidateView,
    ZhongjunContinuityState,
    ZhongjunContinuityStudy,
    ZhongjunEvidencePartition,
)
from engines.theme_engine.m10_role_research import (
    M10RoleResearchEngine,
    build_digest_preimage,
    build_proposal_id,
    check_m10_invariants,
    compute_content_digest,
    derive_default_study_version,
    merge_e1_observation_state,
    normalize_decimal_str,
    resolve_e1_artifact_state,
    resolve_e2_b2_binding_state,
    resolve_e2_b3_study_state,
    run_post_cycle_role_study,
    run_pre_cycle_role_facts,
    serialize_digest_preimage,
)
from source_adapters.market.m10_m01_bridge import project_m03_output_to_m10_view

TZ8 = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
PREV_DAY = date(2026, 12, 2)
CUTOFF_LIVE = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ8)
CUTOFF_E1 = datetime(2026, 12, 3, 16, 30, 0, tzinfo=TZ8)
CUTOFF_M09 = datetime(2026, 12, 3, 16, 45, 0, tzinfo=TZ8)
CUTOFF_E2 = datetime(2026, 12, 3, 17, 0, 0, tzinfo=TZ8)
CMD_APPLIED_T_MINUS_1 = datetime(2026, 12, 2, 11, 15, 0, tzinfo=timezone.utc)

ML_ID = "ML-2026-001"
LIVE_VER = "m12:live:20261203:v1"
SCOPE_VER = "scope-ml001-20261203-v1"
ROLE_VER = "m12:role-prior:20261203:v1"
RC08A_REF = "m12:m10-e1:20261203:ML-2026-001:v1"
M09_E1_REF = "m12:m09-e1:20261203:ML-2026-001:v1"


# ---------------------------------------------------------------------------
# Explicit In-Memory Typed Port Implementations (Zero Mock / Zero Bypass)
# ---------------------------------------------------------------------------


class InMemoryM01FactStore(M10M01FactReadPort):
    def __init__(
        self,
        *,
        calendar_view: CalendarDayView | None = None,
        calendar_exc: Exception | None = None,
        stock_facts_result: M01ScopeRoleFactsReadResult | None = None,
        stock_facts_exc: Exception | None = None,
    ) -> None:
        self.calendar_view = calendar_view or CalendarDayView(
            read_status=ArtifactStatus.COMPLETE,
            exchange="SSE",
            trade_date=DAY,
            is_open=True,
            prev_trade_date=PREV_DAY,
        )
        self.calendar_exc = calendar_exc
        self.stock_facts_result = stock_facts_result
        self.stock_facts_exc = stock_facts_exc
        self.requested_stock_ids_log: list[tuple[str, ...]] = []

    def read_calendar(
        self,
        *,
        exchange: str,
        trade_date: date,
        purpose: str,
    ) -> CalendarDayView:
        if self.calendar_exc is not None:
            raise self.calendar_exc
        return self.calendar_view

    def read_scope_stock_facts(
        self,
        *,
        trade_date: date,
        stock_ids: tuple[str, ...],
        purpose: str,
    ) -> M01ScopeRoleFactsReadResult:
        self.requested_stock_ids_log.append(stock_ids)
        if self.stock_facts_exc is not None:
            raise self.stock_facts_exc
        assert self.stock_facts_result is not None
        return self.stock_facts_result


class InMemoryM12HistoryStore(M10M12FormalHistoryReadPort):
    def __init__(
        self,
        *,
        live_snapshot: PinnedLiveSnapshotReadResult | None = None,
        live_exc: Exception | None = None,
        prior_role_snapshot: PinnedPriorRoleSnapshotReadResult | None = None,
        role_exc: Exception | None = None,
    ) -> None:
        self.live_snapshot = live_snapshot or PinnedLiveSnapshotReadResult(
            read_status=ArtifactStatus.COMPLETE,
            live_snapshot_version=LIVE_VER,
            trade_date=DAY,
            cutoff_at=CUTOFF_LIVE,
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_entries=(
                LiveScopeEntryView(
                    mainline_id=ML_ID,
                    is_live_existing=True,
                    scope_version=SCOPE_VER,
                    member_stock_ids=("600001.SH", "600519.SH"),
                ),
            ),
        )
        self.live_exc = live_exc
        self.prior_role_snapshot = prior_role_snapshot
        self.role_exc = role_exc

    def read_pinned_live_snapshot(
        self,
        *,
        live_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedLiveSnapshotReadResult:
        if self.live_exc is not None:
            raise self.live_exc
        return self.live_snapshot

    def read_pinned_prior_role_snapshot(
        self,
        *,
        role_snapshot_version: str,
        mainline_id: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedPriorRoleSnapshotReadResult:
        if self.role_exc is not None:
            raise self.role_exc
        assert self.prior_role_snapshot is not None
        return self.prior_role_snapshot


class InMemoryM12ArtifactStore(M10M12UpstreamArtifactReadPort):
    def __init__(
        self,
        *,
        m03_map: dict[tuple[str, str], PinnedM03ReadResult] | None = None,
        m03_exc: Exception | None = None,
        rc08a_map: dict[str, PinnedRC08aReadResult] | None = None,
        rc08a_exc: Exception | None = None,
        m09_map: dict[str, PinnedM09E1ReadResult] | None = None,
        m09_exc: Exception | None = None,
    ) -> None:
        self.m03_map = m03_map or {}
        self.m03_exc = m03_exc
        self.rc08a_map = rc08a_map or {}
        self.rc08a_exc = rc08a_exc
        self.m09_map = m09_map or {}
        self.m09_exc = m09_exc
        self.m09_read_calls: int = 0

    def read_pinned_m03_stock_result(
        self,
        *,
        pinned_version_ref: str,
        stock_id: str,
        purpose: str,
    ) -> PinnedM03ReadResult:
        if self.m03_exc is not None:
            raise self.m03_exc
        return self.m03_map.get(
            (pinned_version_ref, stock_id),
            PinnedM03ReadResult(read_status=ArtifactStatus.BLOCKED, result=None),
        )

    def read_pinned_rc08a_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedRC08aReadResult:
        if self.rc08a_exc is not None:
            raise self.rc08a_exc
        return self.rc08a_map.get(
            pinned_version_ref,
            PinnedRC08aReadResult(
                read_status=ArtifactStatus.BLOCKED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
                result=None,
            ),
        )

    def read_pinned_m09_e1_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM09E1ReadResult:
        self.m09_read_calls += 1
        if self.m09_exc is not None:
            raise self.m09_exc
        return self.m09_map.get(
            pinned_version_ref,
            PinnedM09E1ReadResult(read_status=ArtifactStatus.BLOCKED, result=None),
        )


class InMemoryM12HandoverStore(M10M12HandoverPort):
    """Append-only M12 RW store enforcing idempotency & M10_STUDY_VERSION_CONFLICT."""

    def __init__(
        self,
        *,
        forced_receipt: M10HandoverReceipt | None = None,
        return_none: bool = False,
        raise_exc: Exception | None = None,
    ) -> None:
        self.forced_receipt = forced_receipt
        self.return_none = return_none
        self.raise_exc = raise_exc
        self.saved: dict[tuple[M10EntryKind, str], tuple[str, str]] = {}
        self.call_count: int = 0

    def _save(self, entry_kind: M10EntryKind, study_version: str, content_digest: str) -> M10HandoverReceipt:
        self.call_count += 1
        if self.raise_exc is not None:
            raise self.raise_exc
        if self.return_none:
            return None  # type: ignore[return-value]
        if self.forced_receipt is not None:
            return self.forced_receipt
        key = (entry_kind, study_version)
        if key in self.saved:
            existing_ref, existing_digest = self.saved[key]
            if existing_digest == content_digest:
                return M10HandoverReceipt(
                    save_status=SaveStatus.SAVED,
                    pinned_version_ref=existing_ref,
                    echoed_content_digest=existing_digest,
                )
            return M10HandoverReceipt(
                save_status=SaveStatus.SAVE_FAILED,
                pinned_version_ref=None,
                echoed_content_digest=None,
                error_code=M10_STUDY_VERSION_CONFLICT,
            )
        ref = f"m12:{entry_kind.value}:{study_version}"
        self.saved[key] = (ref, content_digest)
        return M10HandoverReceipt(
            save_status=SaveStatus.SAVED,
            pinned_version_ref=ref,
            echoed_content_digest=content_digest,
        )

    def save_pre_cycle_role_facts(
        self,
        result: PreCycleRoleFactsResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M10HandoverReceipt:
        return self._save(result.entry_kind, result.study_version, result.content_digest)

    def save_post_cycle_role_study(
        self,
        result: PostCycleRoleStudyResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M10HandoverReceipt:
        return self._save(result.entry_kind, result.study_version, result.content_digest)


# ---------------------------------------------------------------------------
# Explicit Frozen-Rule Strategy Evaluators (Contract §6.1 U-M10-07/11/12/14)
# ---------------------------------------------------------------------------


class ExplicitLeaderRulePolicy(M10LeaderStudyRuleSlot):
    """Explicit deterministic vector evaluator for verifying Stage B3 single-role routing & gates."""

    def __init__(
        self,
        *,
        status_by_anchor: dict[PriorRoleAnchorState, ArtifactStatus],
        state_by_anchor: dict[PriorRoleAnchorState, LeaderFourState],
        proposals_factory=None,
    ) -> None:
        self.status_by_anchor = status_by_anchor
        self.state_by_anchor = state_by_anchor
        self.proposals_factory = proposals_factory
        self.observed_anchor_states: list[PriorRoleAnchorState] = []

    def evaluate_leader_study(
        self,
        *,
        mainline_id: str,
        trade_date: date,
        study_version: str,
        leader_anchor_state: PriorRoleAnchorState,
        factual_evidence: E2FactualEvidenceLayer,
        rc08a_result: PreCycleRoleFactsResult,
        m09_e1_view: M09SingleCycleView,
    ) -> tuple[LeaderFourStateStudy, tuple[RoleCandidateProposal, ...], tuple[Diagnostic, ...]]:
        self.observed_anchor_states.append(leader_anchor_state)
        st = self.status_by_anchor[leader_anchor_state]
        fs = self.state_by_anchor[leader_anchor_state]
        proposals = (
            self.proposals_factory(study_version, mainline_id, leader_anchor_state, factual_evidence)
            if self.proposals_factory is not None
            else ()
        )
        return (
            LeaderFourStateStudy(
                study_status=st,
                single_role_anchor_state=leader_anchor_state,
                leader_four_state=fs,
                prior_leader_stock_id=factual_evidence.prior_formal_leader_stock_id,
                replacement_candidate_stock_ids=(
                    tuple(sorted({p.stock_id for p in proposals}))
                    if fs is LeaderFourState.INVALIDATED_WITH_VALID_REPLACEMENT
                    else ()
                ),
                invalidation_evidence_refs=(
                    ("ev:invalidation:01",)
                    if fs in (
                        LeaderFourState.INVALIDATED_WITH_VALID_REPLACEMENT,
                        LeaderFourState.INVALIDATED_CONFIRMED_NO_REPLACEMENT,
                        LeaderFourState.INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY,
                    )
                    else ()
                ),
                bound_to_m09_sentiment_axis=False,
                reason_codes=(),
            ),
            proposals,
            (),
        )


class ExplicitZhongjunRulePolicy(M10ZhongjunStudyRuleSlot):
    """Explicit deterministic vector evaluator for verifying Stage B3 single-role zhongjun routing."""

    def __init__(
        self,
        *,
        status_by_anchor: dict[PriorRoleAnchorState, ArtifactStatus],
        state_by_anchor: dict[PriorRoleAnchorState, ZhongjunContinuityState],
        proposals_factory=None,
        zero_limit_up_exempt: bool = False,
    ) -> None:
        self.status_by_anchor = status_by_anchor
        self.state_by_anchor = state_by_anchor
        self.proposals_factory = proposals_factory
        self.zero_limit_up_exempt = zero_limit_up_exempt
        self.observed_anchor_states: list[PriorRoleAnchorState] = []

    def evaluate_zhongjun_study(
        self,
        *,
        mainline_id: str,
        trade_date: date,
        study_version: str,
        zhongjun_anchor_state: PriorRoleAnchorState,
        factual_evidence: E2FactualEvidenceLayer,
        rc08a_result: PreCycleRoleFactsResult,
        m09_e1_view: M09SingleCycleView,
    ) -> tuple[ZhongjunContinuityStudy, tuple[RoleCandidateProposal, ...], tuple[Diagnostic, ...]]:
        self.observed_anchor_states.append(zhongjun_anchor_state)
        st = self.status_by_anchor[zhongjun_anchor_state]
        cs = self.state_by_anchor[zhongjun_anchor_state]
        dual = tuple(
            sorted(
                ({factual_evidence.prior_formal_leader_stock_id} if factual_evidence.prior_formal_leader_stock_id else set())
                & set(factual_evidence.prior_formal_zhongjun_stock_ids)
            )
        )
        proposals = (
            self.proposals_factory(study_version, mainline_id, zhongjun_anchor_state, factual_evidence)
            if self.proposals_factory is not None
            else ()
        )
        return (
            ZhongjunContinuityStudy(
                study_status=st,
                single_role_anchor_state=zhongjun_anchor_state,
                continuity_state=cs,
                prior_zhongjun_stock_ids=factual_evidence.prior_formal_zhongjun_stock_ids,
                dual_role_stock_ids=dual,
                zero_limit_up_exempt_observed=self.zero_limit_up_exempt,
                high_amount_members_not_zhongjun_verified=True,
                evidence_refs=("ev:zhongjun:01",),
                reason_codes=(),
            ),
            proposals,
            (),
        )


# ---------------------------------------------------------------------------
# Typed Fixture Builders
# ---------------------------------------------------------------------------


def _make_m01_stock(
    stock_id: str,
    *,
    status: ArtifactStatus = ArtifactStatus.COMPLETE,
    close: str = "24.80",
    pct_chg: str = "10.00",
    amount: str = "1856000000.50",
    turnover: str = "8.32",
    turnover_f: str = "12.45",
    volume_ratio: str | None = "1.65",
    tushare_net: str | None = "142000000.25",
    df07_status: ArtifactStatus = ArtifactStatus.COMPLETE,
    is_limit_up: bool | None = True,
    is_limit_down: bool | None = False,
    streak: int | None = 4,
    peak: int | None = 5,
    peak_rule: str | None = "RULE-PEAK-V1",
) -> M01StockFactView:
    return M01StockFactView(
        stock_id=stock_id,
        m01_fact_status=status,
        close_price=close,
        pct_chg=pct_chg,
        amount_yuan=amount,
        turnover_rate_pct=turnover,
        turnover_rate_f_pct=turnover_f,
        volume_ratio=volume_ratio,
        tushare_large_net_yuan=tushare_net,
        f10_source_status="SOURCE_RETIRED",
        df07_limit_status=df07_status,
        is_limit_up=is_limit_up,
        is_limit_down=is_limit_down,
        streak_count=streak,
        prior_round_peak_streak=peak,
        peak_window_rule_ref=peak_rule,
    )


def _make_m03_view(
    stock_id: str,
    ref: str,
    *,
    exchange: str = "SSE",
    status: ArtifactStatus = ArtifactStatus.COMPLETE,
    save_status: SaveStatus = SaveStatus.SAVED,
    cutoff_at: datetime = CUTOFF_LIVE,
    rc5_below_ma10: bool | None = False,
    blocked_perm: bool = False,
) -> PinnedM03ReadResult:
    return PinnedM03ReadResult(
        read_status=ArtifactStatus.COMPLETE,
        result=M03StockTechnicalView(
            pinned_version_ref=ref,
            save_status=save_status,
            publish_eligibility=(
                PublishEligibility.PUBLISHABLE
                if status is ArtifactStatus.COMPLETE
                else PublishEligibility.PUBLISHABLE_WITH_LIMITS
                if status is ArtifactStatus.PARTIAL
                else PublishEligibility.WITHHELD
            ),
            artifact_status=status,
            stock_id=stock_id,
            exchange=exchange,
            trade_date=DAY,
            cutoff_at=cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A,
            rc03_1_status=status,
            rc03_2_status=status,
            rc5_below_ma10=rc5_below_ma10,
            deferred_rc03_3_4_status=ArtifactStatus.NOT_EVALUABLE,
            blocked_source_permission=blocked_perm,
        ),
    )


def _make_formal_role(
    role_record_id: str,
    role_type: FormalRoleType,
    stock_id: str,
    *,
    mainline_id: str = ML_ID,
    effective_from: date = PREV_DAY,
    cmd_applied_at: datetime | None = CMD_APPLIED_T_MINUS_1,
    is_cmd_effective: bool | None = True,
    record_source: str = "M12_FORMAL_CMD",
) -> FormalRoleRecordView:
    return FormalRoleRecordView(
        role_record_id=role_record_id,
        mainline_id=mainline_id,
        role_type=role_type,
        stock_id=stock_id,
        effective_from=effective_from,
        cmd_applied_at=cmd_applied_at,
        is_cmd_effective=is_cmd_effective,
        record_source=record_source,
    )


def _make_e1_request(**overrides) -> PreCycleRoleFactsRequest:
    base = dict(
        trade_date=DAY,
        cutoff_at=CUTOFF_E1,
        run_id="run-e1-001",
        purpose="M10_PRE_CYCLE_ROLE_FACTS",
        target_mainline_id=ML_ID,
        live_snapshot_version=LIVE_VER,
        role_snapshot_version=ROLE_VER,
        m03_stock_bindings=(
            M03StockBinding("600001.SH", "m12:m03:20261203:600001.SH:v1"),
            M03StockBinding("600519.SH", "m12:m03:20261203:600519.SH:v1"),
        ),
        persist_to_m12=False,
    )
    base.update(overrides)
    return PreCycleRoleFactsRequest(**base)


def _make_e2_request(**overrides) -> PostCycleRoleStudyRequest:
    base = dict(
        trade_date=DAY,
        cutoff_at=CUTOFF_E2,
        run_id="run-e2-001",
        purpose="M10_POST_CYCLE_ROLE_STUDY",
        target_mainline_id=ML_ID,
        live_snapshot_version=LIVE_VER,
        rc08a_pinned_version_ref=RC08A_REF,
        m09_e1_pinned_version_ref=M09_E1_REF,
        persist_to_m12=False,
    )
    base.update(overrides)
    return PostCycleRoleStudyRequest(**base)


def _produce_valid_rc08a(
    *,
    leader_state: PriorRoleAnchorState = PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
    leader_stock: str = "600001.SH",
    zhongjun_state: PriorRoleAnchorState = PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
    zhongjun_stocks: tuple[str, ...] = (),
    peak_rule: str | None = "RULE-PEAK-V1",
    m01_status: ArtifactStatus = ArtifactStatus.COMPLETE,
    volume_ratio: str | None = "1.65",
    cand_status: CandidateChannelStatus = CandidateChannelStatus.COMPLETE,
) -> PreCycleRoleFactsResult:
    leaders = (
        (_make_formal_role("role-ldr-01", FormalRoleType.FORMAL_LEADER, leader_stock),)
        if leader_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
        else ()
    )
    zhongjuns = tuple(
        _make_formal_role(f"role-zj-{i}", FormalRoleType.FORMAL_ZHONGJUN, s)
        for i, s in enumerate(zhongjun_stocks, 1)
    )
    snap = PinnedPriorRoleSnapshotReadResult(
        read_status=ArtifactStatus.COMPLETE,
        role_snapshot_version=ROLE_VER,
        mainline_id=ML_ID,
        trade_date=DAY,
        cutoff_at=CUTOFF_LIVE,
        read_semantics=READ_SEMANTICS_PHASE1A,
        snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
        contains_same_day_t_cmd_changes=False,
        leader_anchor_state=leader_state,
        prior_formal_leaders=leaders,
        zhongjun_anchor_state=zhongjun_state,
        prior_formal_zhongjuns=zhongjuns,
        candidate_channel_status=cand_status,
        unconfirmed_candidates=(
            UnconfirmedRoleCandidateView(
                candidate_id="cand-ml001-20261202-01",
                mainline_id=ML_ID,
                target_role_type=FormalRoleType.FORMAL_LEADER,
                stock_id="600519.SH",
                nominated_on_date=PREV_DAY,
                effective_from=DAY,
                is_confirmed=False,
                source_ref="m12:role-cand:20261202:01",
            ),
        ),
    )
    m01 = InMemoryM01FactStore(
        stock_facts_result=M01ScopeRoleFactsReadResult(
            read_status=m01_status,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stock_facts=(
                _make_m01_stock("600001.SH", status=m01_status, volume_ratio=volume_ratio, streak=4, peak=5, peak_rule=peak_rule),
                _make_m01_stock("600519.SH", status=m01_status, volume_ratio=volume_ratio, close="51.20", pct_chg="3.25", amount="3120000000", streak=0, peak=None, peak_rule=None),
            ),
        )
    )
    hist = InMemoryM12HistoryStore(prior_role_snapshot=snap)
    art = InMemoryM12ArtifactStore(
        m03_map={
            ("m12:m03:20261203:600001.SH:v1", "600001.SH"): _make_m03_view("600001.SH", "m12:m03:20261203:600001.SH:v1"),
            ("m12:m03:20261203:600519.SH:v1", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:20261203:600519.SH:v1"),
        }
    )
    handover = InMemoryM12HandoverStore()
    out = run_pre_cycle_role_facts(
        _make_e1_request(persist_to_m12=True),
        m01_port=m01,
        m12_history_port=hist,
        m12_artifact_port=art,
        handover_port=handover,
    )
    assert out.artifact is not None
    return out.artifact


def _make_m09_view(
    *,
    status: ArtifactStatus = ArtifactStatus.COMPLETE,
    pub: PublishEligibility = PublishEligibility.PUBLISHABLE,
    consumed_ref: str | None = RC08A_REF,
    has_coexisting_ne: bool | None = False,
    entry_kind: str = "E1_SINGLE_CYCLE",
    save_status: SaveStatus = SaveStatus.SAVED,
    pinned_ref: str | None = M09_E1_REF,
    cutoff_at: datetime = CUTOFF_M09,
    trade_date: date = DAY,
    scope_version: str | None = SCOPE_VER,
    mainline_id: str = ML_ID,
) -> PinnedM09E1ReadResult:
    return PinnedM09E1ReadResult(
        read_status=ArtifactStatus.COMPLETE,
        result=M09SingleCycleView(
            pinned_version_ref=pinned_ref,
            save_status=save_status,
            publish_eligibility=pub,
            artifact_status=status,
            entry_kind=entry_kind,
            mainline_id=mainline_id,
            scope_version=scope_version,
            trade_date=trade_date,
            cutoff_at=cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A,
            consumed_rc08a_pinned_version_ref=consumed_ref,
            has_coexisting_not_evaluable=has_coexisting_ne,
            style_evidence_ref="m09:style:20261203:ML-2026-001:v1",
            sentiment_axis_ref="m09:sent:20261203:ML-2026-001:v1",
            trend_axis_ref="m09:trend:20261203:ML-2026-001:v1",
            risk_axis_ref="m09:risk:20261203:ML-2026-001:v1",
        ),
    )


# ---------------------------------------------------------------------------
# Unit Test Suite (U-M10-01 .. U-M10-19 + Exhaustive Proof Matrix Tests)
# ---------------------------------------------------------------------------


class TestM10ContractUnit(unittest.TestCase):
    def test_open_items_registered_verbatim(self) -> None:
        self.assertEqual(10, len(M10_OPEN_ITEMS))
        ids = [row[0] for row in M10_OPEN_ITEMS]
        self.assertEqual([f"OPEN-M10-{i:02d}" for i in range(1, 11)], ids)

    # U-M10-01: AP-R7 Live/Scope admission, pre-admission BLOCKED (artifact=None), COMPLETE empty vs UNKNOWN empty
    def test_u_m10_01_ap_r7_admission_and_empty_vs_unknown(self) -> None:
        art = InMemoryM12ArtifactStore()

        # (b) Pre-admission BLOCKED cases -> artifact=None, job_status=BLOCKED, WITHHELD, NOT_ATTEMPTED
        blocked_requests = [
            (_make_e1_request(read_semantics="STRICT_PIT"), M10_INVALID_REQUEST_CONTEXT),
            (_make_e1_request(read_semantics="PIT_VERIFIED"), M10_INVALID_REQUEST_CONTEXT),
            (_make_e1_request(live_snapshot_version="latest"), M10_INVALID_REQUEST_CONTEXT),
            (_make_e1_request(role_snapshot_version="LATEST"), M10_INVALID_REQUEST_CONTEXT),
            (_make_e1_request(cutoff_at=datetime(2026, 12, 3, 16, 30, 0)), M10_INVALID_CUTOFF),
            (_make_e1_request(exchange="SZSE"), M10_CALENDAR_EXCHANGE_BLOCKED),
            (_make_e1_request(study_version="   "), M10_INVALID_REQUEST_CONTEXT),
            (
                _make_e1_request(
                    m03_stock_bindings=(
                        M03StockBinding("600001.SH", "v1"),
                        M03StockBinding("600001.SH", "v2"),
                    )
                ),
                M10_INVALID_REQUEST_CONTEXT,
            ),
        ]
        m01_ok = InMemoryM01FactStore()
        hist_ok = InMemoryM12HistoryStore()
        for req, expected_code in blocked_requests:
            out = run_pre_cycle_role_facts(
                req, m01_port=m01_ok, m12_history_port=hist_ok, m12_artifact_port=art
            )
            self.assertIsNone(out.artifact)
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
            self.assertIsNone(out.pinned_version_ref)
            self.assertIn(expected_code, {d.code for d in out.handover_diagnostics})

        # Non-LIVE_EXISTING target in trusted non-empty COMPLETE live snapshot -> BLOCKED (artifact=None)
        hist_not_live = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                read_status=ArtifactStatus.COMPLETE,
                live_snapshot_version=LIVE_VER,
                trade_date=DAY,
                cutoff_at=CUTOFF_LIVE,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_entries=(
                    LiveScopeEntryView(ML_ID, is_live_existing=False, scope_version=SCOPE_VER, member_stock_ids=("600001.SH",)),
                ),
            )
        )
        out_not_live = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01_ok, m12_history_port=hist_not_live, m12_artifact_port=art
        )
        self.assertIsNone(out_not_live.artifact)
        self.assertEqual(ArtifactStatus.BLOCKED, out_not_live.job_status)
        self.assertIn(M10_AP_R7_NOT_LIVE_OR_BLOCKED, {d.code for d in out_not_live.handover_diagnostics})

        # live_snapshot cutoff > request cutoff -> M10_CUTOFF_ORDER_VIOLATION (artifact=None)
        hist_future = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                read_status=ArtifactStatus.COMPLETE,
                live_snapshot_version=LIVE_VER,
                trade_date=DAY,
                cutoff_at=datetime(2026, 12, 3, 18, 0, 0, tzinfo=TZ8),
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_entries=(),
            )
        )
        out_future = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01_ok, m12_history_port=hist_future, m12_artifact_port=art
        )
        self.assertIsNone(out_future.artifact)
        self.assertEqual(ArtifactStatus.BLOCKED, out_future.job_status)
        self.assertIn(M10_CUTOFF_ORDER_VIOLATION, {d.code for d in out_future.handover_diagnostics})

        # (c) Legal empty side: closed market, COMPLETE empty live_entries (M10_ZERO_LIVE_DAY), verified 0-member scope
        m01_closed = InMemoryM01FactStore(
            calendar_view=CalendarDayView(ArtifactStatus.COMPLETE, "SSE", DAY, is_open=False)
        )
        out_closed = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01_closed, m12_history_port=hist_ok, m12_artifact_port=art
        )
        assert out_closed.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_closed.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_closed.publish_eligibility)
        self.assertIn(M10_MARKET_CLOSED, {d.code for d in out_closed.artifact.diagnostics})

        hist_zero_live = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                read_status=ArtifactStatus.COMPLETE,
                live_snapshot_version=LIVE_VER,
                trade_date=DAY,
                cutoff_at=CUTOFF_LIVE,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_entries=(),
            )
        )
        out_zero_live = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01_ok, m12_history_port=hist_zero_live, m12_artifact_port=art
        )
        assert out_zero_live.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_zero_live.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_zero_live.publish_eligibility)
        self.assertIn(M10_ZERO_LIVE_DAY, {d.code for d in out_zero_live.artifact.diagnostics})

        hist_empty_scope = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                read_status=ArtifactStatus.COMPLETE,
                live_snapshot_version=LIVE_VER,
                trade_date=DAY,
                cutoff_at=CUTOFF_LIVE,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_entries=(LiveScopeEntryView(ML_ID, True, SCOPE_VER, member_stock_ids=()),),
            )
        )
        out_empty_scope = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01_ok, m12_history_port=hist_empty_scope, m12_artifact_port=art
        )
        assert out_empty_scope.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_empty_scope.artifact.artifact_status)
        self.assertIn(M10_EMPTY_VERIFIED_SCOPE, {d.code for d in out_empty_scope.artifact.diagnostics})

        # (d) UNKNOWN side: calendar UNKNOWN, live_snapshot UNKNOWN with live_entries=() -> UNKNOWN (NOT BLOCKED, NOT NOT_EVALUABLE!)
        m01_cal_unk = InMemoryM01FactStore(
            calendar_view=CalendarDayView(ArtifactStatus.UNKNOWN, "SSE", DAY, is_open=None)
        )
        out_cal_unk = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01_cal_unk, m12_history_port=hist_ok, m12_artifact_port=art
        )
        assert out_cal_unk.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_cal_unk.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_cal_unk.publish_eligibility)
        self.assertIn(M10_CALENDAR_UNKNOWN, {d.code for d in out_cal_unk.artifact.diagnostics})

        hist_live_unk = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                read_status=ArtifactStatus.UNKNOWN,
                live_snapshot_version=LIVE_VER,
                trade_date=DAY,
                cutoff_at=CUTOFF_LIVE,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_entries=(),
            )
        )
        out_live_unk = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01_ok, m12_history_port=hist_live_unk, m12_artifact_port=art
        )
        assert out_live_unk.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_live_unk.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_live_unk.publish_eligibility)
        self.assertIn(M10_LIVE_OR_SCOPE_UNKNOWN, {d.code for d in out_live_unk.artifact.diagnostics})

        # (e) Calendar & live read failures -> artifact=None, job_status=FAILED, WITHHELD, NOT_ATTEMPTED
        out_cal_fail = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=InMemoryM01FactStore(calendar_exc=RuntimeError("db down")),
            m12_history_port=hist_ok,
            m12_artifact_port=art,
        )
        self.assertIsNone(out_cal_fail.artifact)
        self.assertEqual(ArtifactStatus.FAILED, out_cal_fail.job_status)
        self.assertIn(M10_CALENDAR_READ_FAILED, {d.code for d in out_cal_fail.handover_diagnostics})

        out_live_fail = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=m01_ok,
            m12_history_port=InMemoryM12HistoryStore(live_exc=RuntimeError("m12 timeout")),
            m12_artifact_port=art,
        )
        self.assertIsNone(out_live_fail.artifact)
        self.assertEqual(ArtifactStatus.FAILED, out_live_fail.job_status)
        self.assertIn(M10_LIVE_SNAPSHOT_READ_FAILED, {d.code for d in out_live_fail.handover_diagnostics})

    # U-M10-02: E1 independent verification, 4-category physical separation & Channel A/B isolation
    def test_u_m10_02_e1_independent_four_category_and_dual_channel(self) -> None:
        res = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            leader_stock="600001.SH",
            zhongjun_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            zhongjun_stocks=("600519.SH",),
            peak_rule="RULE-PEAK-V1",
        )
        self.assertEqual(ArtifactStatus.COMPLETE, res.artifact_status)
        self.assertEqual(M09CycleDependency.NONE, res.m09_cycle_dependency)
        self.assertFalse(res.role_adjudication_performed)
        self.assertFalse(res.is_formal_role_ruling)
        self.assertFalse(res.formal_cmd_triggered)
        self.assertFalse(res.trading_advice_generated)
        assert res.channel_a_facts is not None and res.channel_b_isolated_candidates is not None
        self.assertEqual("600001.SH", res.channel_a_facts.prior_formal_role_anchors.formal_leader.stock_id)  # type: ignore[union-attr]
        self.assertEqual(("600519.SH",), tuple(z.stock_id for z in res.channel_a_facts.prior_formal_role_anchors.formal_zhongjuns))
        self.assertTrue(res.channel_b_isolated_candidates.not_formal_role_anchor)
        self.assertEqual(FormalAuthorityLevel.NONE, res.channel_b_isolated_candidates.formal_authority)
        self.assertFalse(res.channel_b_isolated_candidates.auto_confirm_on_effective_date)
        self.assertEqual(1, len(res.channel_b_isolated_candidates.candidates))
        self.assertEqual((), check_m10_invariants(res))

    # U-M10-03: Anti-loop & forbidden input hard interception
    def test_u_m10_03_forbidden_input_hard_interception(self) -> None:
        m01 = InMemoryM01FactStore()
        hist = InMemoryM12HistoryStore()
        art = InMemoryM12ArtifactStore()

        e1_forbidden = [
            _make_e1_request(extra_inputs=(("m09_cycle_input", "v1"),)),
            _make_e1_request(extra_inputs=(("rc08b_result", "v1"),)),
            _make_e1_request(extra_inputs=(("legacy_csv", "roles.csv"),)),
            _make_e1_request(extra_inputs=(("auto_promote_nominated", True),)),
            _make_e1_request(extra_inputs=(("m4e_score_override", 62),)),
            _make_e1_request(extra_inputs=(("jiuyan_raw35", "theme_leader_candidate"),)),
            _make_e1_request(extra_inputs=(("execute_cmd", "REPLACE_LEADER"),)),
            _make_e1_request(extra_inputs=(("trading_advice", "BUY"),)),
        ]
        for req in e1_forbidden:
            out = run_pre_cycle_role_facts(req, m01_port=m01, m12_history_port=hist, m12_artifact_port=art)
            self.assertIsNone(out.artifact)
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
            self.assertIn(M10_FORBIDDEN_INPUT_DETECTED, {d.code for d in out.handover_diagnostics})

        e2_forbidden = [
            _make_e2_request(extra_inputs=(("legacy_csv", "roles.csv"),)),
            _make_e2_request(extra_inputs=(("m4e_weight", "0.40"),)),
            _make_e2_request(extra_inputs=(("raw[35]", "x"),)),
            _make_e2_request(extra_inputs=(("write_cmd", True),)),
            _make_e2_request(extra_inputs=(("sell_signal", True),)),
        ]
        for req in e2_forbidden:
            out = run_post_cycle_role_study(req, m01_port=m01, m12_history_port=hist, m12_artifact_port=art)
            self.assertIsNone(out.artifact)
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertIn(M10_FORBIDDEN_INPUT_DETECTED, {d.code for d in out.handover_diagnostics})

    # U-M10-04: AP-R13 duplicate leader conflict, dual-timestamp AP-R6, T-1 vs T-day CMD separation
    def test_u_m10_04_ap_r13_dual_timestamp_and_t_minus_1_separation(self) -> None:
        m01 = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.COMPLETE,
                trade_date=DAY,
                read_semantics=READ_SEMANTICS_PHASE1A,
                stock_facts=(
                    _make_m01_stock("600001.SH"),
                    _make_m01_stock("600519.SH", streak=2),
                ),
            )
        )
        art = InMemoryM12ArtifactStore(
            m03_map={
                ("m12:m03:20261203:600001.SH:v1", "600001.SH"): _make_m03_view("600001.SH", "m12:m03:20261203:600001.SH:v1"),
                ("m12:m03:20261203:600519.SH:v1", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:20261203:600519.SH:v1"),
            }
        )

        # (a) Duplicate effective formal leaders -> M10_AP_R13_DUPLICATE_LEADER_CONFLICT (BLOCKED)
        dup_snap = PinnedPriorRoleSnapshotReadResult(
            read_status=ArtifactStatus.COMPLETE,
            role_snapshot_version=ROLE_VER,
            mainline_id=ML_ID,
            trade_date=DAY,
            cutoff_at=CUTOFF_LIVE,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
            contains_same_day_t_cmd_changes=False,
            leader_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            prior_formal_leaders=(
                _make_formal_role("r1", FormalRoleType.FORMAL_LEADER, "600001.SH"),
                _make_formal_role("r2", FormalRoleType.FORMAL_LEADER, "600519.SH"),
            ),
            zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            candidate_channel_status=CandidateChannelStatus.COMPLETE,
        )
        out_dup = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01, m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=dup_snap), m12_artifact_port=art
        )
        assert out_dup.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_dup.artifact.artifact_status)
        self.assertIn(M10_AP_R13_DUPLICATE_LEADER_CONFLICT, {d.code for d in out_dup.artifact.diagnostics})

        # (b) Analyst-confirmed record without CMD applied (cmd_applied_at=None) excluded, old leader preserved
        approval_gap_snap = PinnedPriorRoleSnapshotReadResult(
            read_status=ArtifactStatus.COMPLETE,
            role_snapshot_version=ROLE_VER,
            mainline_id=ML_ID,
            trade_date=DAY,
            cutoff_at=CUTOFF_LIVE,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
            contains_same_day_t_cmd_changes=False,
            leader_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            prior_formal_leaders=(
                _make_formal_role("r1-effective", FormalRoleType.FORMAL_LEADER, "600001.SH"),
                _make_formal_role("r2-unapplied", FormalRoleType.FORMAL_LEADER, "600519.SH", cmd_applied_at=None, is_cmd_effective=False),
            ),
            zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            candidate_channel_status=CandidateChannelStatus.COMPLETE,
        )
        out_gap = run_pre_cycle_role_facts(
            _make_e1_request(), m01_port=m01, m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=approval_gap_snap), m12_artifact_port=art
        )
        assert out_gap.artifact is not None and out_gap.artifact.channel_a_facts is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_gap.artifact.artifact_status)
        self.assertEqual("600001.SH", out_gap.artifact.channel_a_facts.prior_formal_role_anchors.formal_leader.stock_id)  # type: ignore[union-attr]
        self.assertIn(M10_UNAPPLIED_CONFIRMATION_EXCLUDED, {d.code for d in out_gap.artifact.diagnostics})

        # (c) Same-day T CMD changes contaminated (True or None) or wrong basis -> M10_PRIOR_ROLE_BOUNDARY_VIOLATION
        for bad_flag, bad_basis in [
            (True, PRIOR_ANCHOR_BASIS_T_MINUS_1),
            (None, PRIOR_ANCHOR_BASIS_T_MINUS_1),
            (False, "T_DAY_POST_CMD"),
        ]:
            bad_snap = replace(
                approval_gap_snap,
                contains_same_day_t_cmd_changes=bad_flag,
                snapshot_as_of_basis=bad_basis,
                prior_formal_leaders=(_make_formal_role("r1", FormalRoleType.FORMAL_LEADER, "600001.SH"),),
            )
            out_bad = run_pre_cycle_role_facts(
                _make_e1_request(), m01_port=m01, m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=bad_snap), m12_artifact_port=art
            )
            assert out_bad.artifact is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_bad.artifact.artifact_status)
            self.assertIn(M10_PRIOR_ROLE_BOUNDARY_VIOLATION, {d.code for d in out_bad.artifact.diagnostics})

    # U-M10-05: LEGALLY_NO_FORMAL_ANCHOR vs IDENTITY_UNKNOWN strict separation
    def test_u_m10_05_legally_no_anchor_vs_identity_unknown(self) -> None:
        res_no_ldr = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            zhongjun_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
        )
        assert res_no_ldr.channel_a_facts is not None
        self.assertEqual(ArtifactStatus.COMPLETE, res_no_ldr.artifact_status)
        self.assertIsNone(res_no_ldr.channel_a_facts.prior_formal_role_anchors.formal_leader)
        self.assertEqual(FactSectionState.NOT_APPLICABLE, res_no_ldr.channel_a_facts.anchor_t_day_performance_facts.leader_perf_state)

        res_unk_ldr = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.IDENTITY_UNKNOWN,
            zhongjun_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
        )
        self.assertEqual(ArtifactStatus.UNKNOWN, res_unk_ldr.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, res_unk_ldr.digest_publish_eligibility)
        self.assertIn(M10_PRIOR_IDENTITY_UNKNOWN, {d.code for d in res_unk_ldr.diagnostics})

    # U-M10-06: AP-R14b strict-greater height surpass, equality False, LEGALLY_NO_FORMAL_ANCHOR NOT_APPLICABLE, PA2+FC2->PARTIAL
    def test_u_m10_06_height_surpass_strict_greater_and_no_prior_leader_na(self) -> None:
        def _run_hs(
            *,
            leader_state: PriorRoleAnchorState = PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            challenger_streak: int | None = 6,
            peak: int | None = 5,
            peak_rule: str | None = "RULE-PEAK-V1",
            df07_status: ArtifactStatus = ArtifactStatus.COMPLETE,
            volume_ratio: str | None = "1.5",
        ) -> PreCycleRoleFactsResult:
            leaders = (
                (_make_formal_role("r-ldr", FormalRoleType.FORMAL_LEADER, "600001.SH"),)
                if leader_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
                else ()
            )
            snap = PinnedPriorRoleSnapshotReadResult(
                read_status=ArtifactStatus.COMPLETE,
                role_snapshot_version=ROLE_VER,
                mainline_id=ML_ID,
                trade_date=DAY,
                cutoff_at=CUTOFF_LIVE,
                read_semantics=READ_SEMANTICS_PHASE1A,
                snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
                contains_same_day_t_cmd_changes=False,
                leader_anchor_state=leader_state,
                prior_formal_leaders=leaders,
                zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
                candidate_channel_status=CandidateChannelStatus.COMPLETE,
            )
            m01 = InMemoryM01FactStore(
                stock_facts_result=M01ScopeRoleFactsReadResult(
                    read_status=ArtifactStatus.COMPLETE,
                    trade_date=DAY,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    stock_facts=(
                        _make_m01_stock("600001.SH", df07_status=df07_status, streak=4, peak=peak, peak_rule=peak_rule, volume_ratio=volume_ratio),
                        _make_m01_stock("600519.SH", df07_status=df07_status, streak=challenger_streak, peak=None, peak_rule=None, volume_ratio=volume_ratio),
                    ),
                )
            )
            out = run_pre_cycle_role_facts(
                _make_e1_request(m03_stock_bindings=()),
                m01_port=m01,
                m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap),
                m12_artifact_port=InMemoryM12ArtifactStore(),
            )
            assert out.artifact is not None
            return out.artifact

        # (a) 6 > 5 -> strictly_surpassed=True, is_formal_replacement=False
        r_gt = _run_hs(challenger_streak=6, peak=5)
        assert r_gt.channel_a_facts is not None
        hs_gt = r_gt.channel_a_facts.t_day_challenge_facts.height_surpass_facts
        self.assertEqual(FactSectionState.COMPLETE, hs_gt.evaluation_state)
        self.assertEqual(1, len(hs_gt.surpass_facts))
        self.assertTrue(hs_gt.surpass_facts[0].strictly_surpassed)
        self.assertFalse(hs_gt.surpass_facts[0].is_formal_replacement)

        # (b) 5 == 5 -> strictly_surpassed=False
        r_eq = _run_hs(challenger_streak=5, peak=5)
        assert r_eq.channel_a_facts is not None
        self.assertFalse(r_eq.channel_a_facts.t_day_challenge_facts.height_surpass_facts.surpass_facts[0].strictly_surpassed)

        # (c) DF-07 BLOCKED -> BLOCKED
        r_blk = _run_hs(df07_status=ArtifactStatus.BLOCKED, challenger_streak=None, peak=None, peak_rule=None)
        assert r_blk.channel_a_facts is not None
        self.assertEqual(FactSectionState.BLOCKED, r_blk.channel_a_facts.t_day_challenge_facts.height_surpass_facts.evaluation_state)
        self.assertEqual(ArtifactStatus.BLOCKED, r_blk.artifact_status)

        # (d) Peak window TBD -> NOT_EVALUABLE (M10_PEAK_WINDOW_RULE_TBD)
        r_tbd = _run_hs(peak=None, peak_rule=None)
        assert r_tbd.channel_a_facts is not None
        self.assertEqual(FactSectionState.NOT_EVALUABLE, r_tbd.channel_a_facts.t_day_challenge_facts.height_surpass_facts.evaluation_state)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, r_tbd.artifact_status)
        self.assertIn(M10_PEAK_WINDOW_RULE_TBD, {d.code for d in r_tbd.diagnostics})

        # (e) Missing streak chain -> UNKNOWN
        r_unk = _run_hs(challenger_streak=None, peak=5, peak_rule="RULE-PEAK-V1")
        assert r_unk.channel_a_facts is not None
        self.assertEqual(FactSectionState.UNKNOWN, r_unk.channel_a_facts.t_day_challenge_facts.height_surpass_facts.evaluation_state)
        self.assertEqual(ArtifactStatus.UNKNOWN, r_unk.artifact_status)

        # (f) LEGALLY_NO_FORMAL_ANCHOR -> NOT_APPLICABLE (peak=None, NOT 0!), even when peak window TBD
        r_na = _run_hs(leader_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, peak=None, peak_rule=None)
        assert r_na.channel_a_facts is not None
        hs_na = r_na.channel_a_facts.t_day_challenge_facts.height_surpass_facts
        self.assertEqual(FactSectionState.NOT_APPLICABLE, hs_na.evaluation_state)
        self.assertIsNone(hs_na.prior_leader_round_peak_streak)
        self.assertEqual(ArtifactStatus.COMPLETE, r_na.artifact_status)

        # Contrast: IDENTITY_UNKNOWN must NEVER be NOT_APPLICABLE
        r_id_unk = _run_hs(leader_state=PriorRoleAnchorState.IDENTITY_UNKNOWN, peak=None, peak_rule=None)
        assert r_id_unk.channel_a_facts is not None
        self.assertNotEqual(FactSectionState.NOT_APPLICABLE, r_id_unk.channel_a_facts.t_day_challenge_facts.height_surpass_facts.evaluation_state)
        self.assertEqual(ArtifactStatus.UNKNOWN, r_id_unk.artifact_status)

        # (g) PA2 (LEGALLY_NO_FORMAL_ANCHOR x2) + FC2 (PARTIAL via volume_ratio=None) -> PARTIAL / PUBLISHABLE_WITH_LIMITS
        r_pa2_fc2 = _run_hs(leader_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, volume_ratio=None)
        self.assertEqual(ArtifactStatus.PARTIAL, r_pa2_fc2.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, r_pa2_fc2.digest_publish_eligibility)

    # U-M10-07: Zhongjun 3-layer partition, cross-day inheritance, dual-role independence & distinct revocation IDs
    def test_u_m10_07_zhongjun_partition_dual_role_and_revocation_ids(self) -> None:
        # (a) No formal zhongjun -> Layer 1 NOT_APPLICABLE, high-amount member strictly in Layer 2
        res_no_zj = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            zhongjun_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
        )
        assert res_no_zj.channel_a_facts is not None
        zj_part = res_no_zj.channel_a_facts.anchor_t_day_performance_facts.zhongjun_evidence_partition
        self.assertEqual(FactSectionState.NOT_APPLICABLE, zj_part.formal_zhongjun_perf_state)
        self.assertEqual((), zj_part.formal_zhongjun_anchor_perf)
        self.assertTrue(zj_part.high_amount_not_zhongjun_identity)
        self.assertIn("600519.SH", {x.stock_id for x in zj_part.high_amount_members_perf})

        # (b) & (c) Dual-role same stock (600001.SH holds BOTH formal leader & formal zhongjun)
        res_dual = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            leader_stock="600001.SH",
            zhongjun_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            zhongjun_stocks=("600001.SH",),
        )
        art_store = InMemoryM12ArtifactStore(
            rc08a_map={
                RC08A_REF: PinnedRC08aReadResult(
                    ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, res_dual
                )
            },
            m09_map={M09_E1_REF: _make_m09_view()},
        )

        # Weakened-still-valid zhongjun + dual-role preserved
        l_pol_valid = ExplicitLeaderRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.PRIOR_LEADER_STILL_VALID},
        )
        z_pol_weak = ExplicitZhongjunRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ZhongjunContinuityState.PRIOR_ZHONGJUN_WEAKENED_STILL_VALID},
            zero_limit_up_exempt=True,
        )
        out_weak = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            leader_rule_slot=l_pol_valid,
            zhongjun_rule_slot=z_pol_weak,
        )
        assert out_weak.artifact is not None and out_weak.artifact.research_judgment_layer is not None
        zs = out_weak.artifact.research_judgment_layer.zhongjun_continuity_study
        self.assertEqual(ZhongjunContinuityState.PRIOR_ZHONGJUN_WEAKENED_STILL_VALID, zs.continuity_state)
        self.assertEqual(("600001.SH",), zs.dual_role_stock_ids)
        self.assertTrue(zs.zero_limit_up_exempt_observed)

        # Dual-role revocation: both sides emit ROLE_REVOCATION_REVIEW_PROPOSAL for 600001.SH -> distinct proposal_ids!
        def _ldr_rev(sv, ml, _anc, _fel):
            return (
                RoleCandidateProposal(
                    proposal_id=build_proposal_id(
                        study_version=sv,
                        proposal_kind=RoleCandidateProposalKind.ROLE_REVOCATION_REVIEW_PROPOSAL,
                        target_role_type=FormalRoleType.FORMAL_LEADER,
                        stock_id="600001.SH",
                    ),
                    proposal_kind=RoleCandidateProposalKind.ROLE_REVOCATION_REVIEW_PROPOSAL,
                    mainline_id=ml,
                    stock_id="600001.SH",
                    target_role_type=FormalRoleType.FORMAL_LEADER,
                    evidence_refs=("ev:ldr:rev",),
                    rationale_code="LEADER_REVOCATION_REVIEW",
                ),
            )

        def _zj_rev(sv, ml, _anc, _fel):
            return (
                RoleCandidateProposal(
                    proposal_id=build_proposal_id(
                        study_version=sv,
                        proposal_kind=RoleCandidateProposalKind.ROLE_REVOCATION_REVIEW_PROPOSAL,
                        target_role_type=FormalRoleType.FORMAL_ZHONGJUN,
                        stock_id="600001.SH",
                    ),
                    proposal_kind=RoleCandidateProposalKind.ROLE_REVOCATION_REVIEW_PROPOSAL,
                    mainline_id=ml,
                    stock_id="600001.SH",
                    target_role_type=FormalRoleType.FORMAL_ZHONGJUN,
                    evidence_refs=("ev:zj:rev",),
                    rationale_code="ZHONGJUN_REVOCATION_REVIEW",
                ),
            )

        out_rev = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            leader_rule_slot=ExplicitLeaderRulePolicy(
                status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
                state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.INVALIDATED_CONFIRMED_NO_REPLACEMENT},
                proposals_factory=_ldr_rev,
            ),
            zhongjun_rule_slot=ExplicitZhongjunRulePolicy(
                status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
                state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ZhongjunContinuityState.CHANGE_OR_REVOCATION_PROPOSED},
                proposals_factory=_zj_rev,
            ),
        )
        assert out_rev.artifact is not None and out_rev.artifact.research_judgment_layer is not None
        props = out_rev.artifact.research_judgment_layer.role_candidate_proposals
        self.assertEqual(2, len(props))
        self.assertEqual({FormalRoleType.FORMAL_LEADER, FormalRoleType.FORMAL_ZHONGJUN}, {p.target_role_type for p in props})
        self.assertEqual(2, len({p.proposal_id for p in props}))
        self.assertTrue(all(p.requires_ap_r6_authorization and not p.is_formal_role_ruling for p in props))

    # U-M10-08: M03 non-SSE localized isolation, F10 SOURCE_RETIRED, R-c5 MA10 non-invalidation
    def test_u_m10_08_m03_non_sse_f10_retired_and_ma10_non_invalidation(self) -> None:
        # (a) .SZ formal leader: M03 non-SSE BLOCKED isolated, M01 facts preserved
        hist_sz = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                read_status=ArtifactStatus.COMPLETE,
                live_snapshot_version=LIVE_VER,
                trade_date=DAY,
                cutoff_at=CUTOFF_LIVE,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_entries=(LiveScopeEntryView(ML_ID, True, SCOPE_VER, ("000001.SZ", "600519.SH")),),
            ),
            prior_role_snapshot=PinnedPriorRoleSnapshotReadResult(
                read_status=ArtifactStatus.COMPLETE,
                role_snapshot_version=ROLE_VER,
                mainline_id=ML_ID,
                trade_date=DAY,
                cutoff_at=CUTOFF_LIVE,
                read_semantics=READ_SEMANTICS_PHASE1A,
                snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
                contains_same_day_t_cmd_changes=False,
                leader_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
                prior_formal_leaders=(_make_formal_role("r-sz", FormalRoleType.FORMAL_LEADER, "000001.SZ"),),
                zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
                candidate_channel_status=CandidateChannelStatus.COMPLETE,
            ),
        )
        m01_sz = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.COMPLETE,
                trade_date=DAY,
                read_semantics=READ_SEMANTICS_PHASE1A,
                stock_facts=(
                    _make_m01_stock("000001.SZ", close="12.34", tushare_net="55000000"),
                    _make_m01_stock("600519.SH"),
                ),
            )
        )
        art_sz = InMemoryM12ArtifactStore(
            m03_map={
                ("m12:m03:sz", "000001.SZ"): _make_m03_view("000001.SZ", "m12:m03:sz", exchange="SZSE", status=ArtifactStatus.BLOCKED, rc5_below_ma10=None, blocked_perm=True),
                ("m12:m03:sh", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:sh", exchange="SSE", status=ArtifactStatus.COMPLETE, rc5_below_ma10=True),
            }
        )
        out_sz = run_pre_cycle_role_facts(
            _make_e1_request(
                m03_stock_bindings=(
                    M03StockBinding("000001.SZ", "m12:m03:sz"),
                    M03StockBinding("600519.SH", "m12:m03:sh"),
                )
            ),
            m01_port=m01_sz,
            m12_history_port=hist_sz,
            m12_artifact_port=art_sz,
        )
        assert out_sz.artifact is not None and out_sz.artifact.channel_a_facts is not None
        ldr_perf = out_sz.artifact.channel_a_facts.anchor_t_day_performance_facts.formal_leader_perf
        assert ldr_perf is not None
        self.assertTrue(ldr_perf.m03_non_sse_blocked)
        self.assertEqual(ArtifactStatus.BLOCKED, ldr_perf.m03_tech_status)
        self.assertEqual("12.34", ldr_perf.close_price)
        self.assertEqual("55000000", ldr_perf.tushare_large_net_yuan)
        self.assertEqual("SOURCE_RETIRED", ldr_perf.f10_source_status)
        self.assertIn(M10_M03_NON_SSE_BLOCKED, {d.code for d in out_sz.artifact.diagnostics})
        self.assertIn(M10_F10_SOURCE_RETIRED, {d.code for d in out_sz.artifact.diagnostics})
        self.assertNotEqual(ArtifactStatus.FAILED, out_sz.artifact.artifact_status)

        # (c) .SH leader with rc5_below_ma10=True: recorded as factual only, E2 remains NOT_EVALUABLE (never auto-invalidated)
        obs_sh = [
            x for x in out_sz.artifact.channel_a_facts.t_day_challenge_facts.member_strength_and_turnover_observations
            if x.stock_id == "600519.SH"
        ][0]
        self.assertTrue(obs_sh.rc5_below_ma10)
        self.assertFalse(obs_sh.is_role_reconfirmation)

    # U-M10-09: E2 pinned dual binding, UTC cutoff partial order & causal version chain mismatch
    def test_u_m10_09_e2_dual_binding_cutoff_order_and_causal_version_chain(self) -> None:
        rc08a_v1 = _produce_valid_rc08a()
        m01 = InMemoryM01FactStore()
        hist = InMemoryM12HistoryStore()

        # (a) Unsaved RC-08a -> BLOCKED (M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH)
        out_unsaved = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.NOT_ATTEMPTED, PublishEligibility.NOT_PUBLISHED, RC08A_REF, rc08a_v1)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out_unsaved.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_unsaved.artifact.artifact_status)
        self.assertIn(M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH, {d.code for d in out_unsaved.artifact.diagnostics})

        # (b) UTC cutoff order: rc08a.cutoff_at (16:30+08 = 08:30Z) > m09_e1.cutoff_at (08:20Z) -> BLOCKED (M10_CUTOFF_ORDER_VIOLATION)
        out_cutoff = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc08a_v1)},
                m09_map={M09_E1_REF: _make_m09_view(cutoff_at=datetime(2026, 12, 3, 8, 20, 0, tzinfo=timezone.utc))},
            ),
        )
        assert out_cutoff.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_cutoff.artifact.artifact_status)
        self.assertIn(M10_CUTOFF_ORDER_VIOLATION, {d.code for d in out_cutoff.artifact.diagnostics})

        # Positive UTC vs +08:00 mixed timezone: rc08a(08:30Z) <= m09(08:45Z) <= request(17:00+08=09:00Z) -> passes B2
        out_tz_ok = run_post_cycle_role_study(
            _make_e2_request(cutoff_at=datetime(2026, 12, 3, 9, 0, 0, tzinfo=timezone.utc)),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc08a_v1)},
                m09_map={M09_E1_REF: _make_m09_view(cutoff_at=datetime(2026, 12, 3, 8, 45, 0, tzinfo=timezone.utc))},
            ),
        )
        assert out_tz_ok.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_tz_ok.artifact.artifact_status)  # Passed B2 into B3 rule TBD!

        # (c) M09 E2 cross-comparison substituted for E1_SINGLE_CYCLE or has_coexisting_not_evaluable=None -> BLOCKED
        for bad_m09 in [
            _make_m09_view(entry_kind="E2_CROSS_COMPARISON"),
            _make_m09_view(has_coexisting_ne=None),
            _make_m09_view(status=ArtifactStatus.BLOCKED, pub=PublishEligibility.WITHHELD),
        ]:
            out_bad = run_post_cycle_role_study(
                _make_e2_request(),
                m01_port=m01,
                m12_history_port=hist,
                m12_artifact_port=InMemoryM12ArtifactStore(
                    rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc08a_v1)},
                    m09_map={M09_E1_REF: bad_m09},
                ),
            )
            assert out_bad.artifact is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_bad.artifact.artifact_status)
            self.assertIn(M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED, {d.code for d in out_bad.artifact.diagnostics})

        # (d) Causal version chain mismatch: M09 E1 consumed V1 (or blank), E2 binds V2 -> BLOCKED, zero M09 callback
        for bad_consumed in ["m12:m10-e1:20261203:ML-2026-001:v1", "", None]:
            art_chain = InMemoryM12ArtifactStore(
                rc08a_map={
                    "m12:m10-e1:20261203:ML-2026-001:v2": PinnedRC08aReadResult(
                        ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, "m12:m10-e1:20261203:ML-2026-001:v2", rc08a_v1
                    )
                },
                m09_map={M09_E1_REF: _make_m09_view(consumed_ref=bad_consumed)},
            )
            out_chain = run_post_cycle_role_study(
                _make_e2_request(rc08a_pinned_version_ref="m12:m10-e1:20261203:ML-2026-001:v2"),
                m01_port=m01,
                m12_history_port=hist,
                m12_artifact_port=art_chain,
            )
            assert out_chain.artifact is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_chain.artifact.artifact_status)
            self.assertEqual(PublishEligibility.WITHHELD, out_chain.artifact.digest_publish_eligibility)
            self.assertIn(M10_E2_CAUSAL_VERSION_CHAIN_MISMATCH, {d.code for d in out_chain.artifact.diagnostics})
            self.assertEqual(1, art_chain.m09_read_calls)  # Single read, zero retry/recalc callback

    # U-M10-10: Exhaustive 36-cell E2 Stage B2 binding table + end-to-end R-c7 UNKNOWN / NOT_EVALUABLE checks
    def test_u_m10_10_e2_36_cell_binding_and_r_c7_unknown_consumption(self) -> None:
        # Exhaustive 36-cell pure table verification
        u_states = ("U1", "U2", "U3", "U4", "U5", "U6")
        counts = {"FAILED": 0, "BLOCKED": 0, "UNKNOWN": 0, "NOT_EVALUABLE": 0, "PASS": 0}
        for u_a in u_states:
            for u_b in u_states:
                grp, st, coex, pub = resolve_e2_b2_binding_state(u_08a=u_a, u_m09=u_b)
                if st is None:
                    counts["PASS"] += 1
                    self.assertEqual("G13", grp)
                    self.assertEqual(("U6", "U6"), (u_a, u_b))
                else:
                    counts[st.value] += 1
                    if st is ArtifactStatus.UNKNOWN:
                        if "U5" in (u_a, u_b):
                            self.assertTrue(coex)
                            self.assertEqual(PublishEligibility.WITHHELD, pub)
                        else:
                            self.assertFalse(coex)
                            self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, pub)
                    else:
                        self.assertEqual(PublishEligibility.WITHHELD, pub)
        self.assertEqual({"FAILED": 11, "BLOCKED": 16, "UNKNOWN": 5, "NOT_EVALUABLE": 3, "PASS": 1}, counts)

        # End-to-end U4/U5/U6 consumption
        rc08a_complete = _produce_valid_rc08a()
        rc08a_unk = _produce_valid_rc08a(leader_state=PriorRoleAnchorState.IDENTITY_UNKNOWN)
        rc08a_ne = _produce_valid_rc08a(peak_rule=None)
        m01 = InMemoryM01FactStore()
        hist = InMemoryM12HistoryStore()

        # U6 x U4 (pure UNKNOWN M09) -> UNKNOWN / PUBLISHABLE_WITH_LIMITS & zero proposals
        out_u6_u4 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc08a_complete)},
                m09_map={M09_E1_REF: _make_m09_view(status=ArtifactStatus.UNKNOWN, pub=PublishEligibility.PUBLISHABLE_WITH_LIMITS, has_coexisting_ne=False)},
            ),
        )
        assert out_u6_u4.artifact is not None and out_u6_u4.artifact.research_judgment_layer is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_u6_u4.artifact.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_u6_u4.artifact.digest_publish_eligibility)
        self.assertEqual((), out_u6_u4.artifact.research_judgment_layer.role_candidate_proposals)
        self.assertIn(M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS, {d.code for d in out_u6_u4.artifact.diagnostics})

        # U4 x U5 -> UNKNOWN / WITHHELD (has_coexisting_not_evaluable=True)
        out_u4_u5 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE_WITH_LIMITS, RC08A_REF, rc08a_unk)},
                m09_map={M09_E1_REF: _make_m09_view(status=ArtifactStatus.NOT_EVALUABLE, pub=PublishEligibility.WITHHELD, has_coexisting_ne=True)},
            ),
        )
        assert out_u4_u5.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_u4_u5.artifact.artifact_status)
        self.assertTrue(out_u4_u5.artifact.has_coexisting_not_evaluable)
        self.assertEqual(PublishEligibility.WITHHELD, out_u4_u5.artifact.digest_publish_eligibility)

        # U6 x U5 -> NOT_EVALUABLE / WITHHELD
        out_u6_u5 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc08a_complete)},
                m09_map={M09_E1_REF: _make_m09_view(status=ArtifactStatus.NOT_EVALUABLE, pub=PublishEligibility.WITHHELD, has_coexisting_ne=True)},
            ),
        )
        assert out_u6_u5.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_u6_u5.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_u6_u5.artifact.digest_publish_eligibility)
        self.assertIn(M10_E2_UPSTREAM_NOT_EVALUABLE, {d.code for d in out_u6_u5.artifact.diagnostics})

        # U5 x U6 -> NOT_EVALUABLE / WITHHELD
        out_u5_u6 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.WITHHELD, RC08A_REF, rc08a_ne)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out_u5_u6.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_u5_u6.artifact.artifact_status)

    # U-M10-11: Single-role independent routing (zhongjun present + no leader, leader present + no zhongjun)
    def test_u_m10_11_single_role_independent_routing(self) -> None:
        # (a) Zhongjun Z present + LEGALLY_NO_FORMAL_ANCHOR leader (joint E1 PA1_PRESENT!)
        rc_zj_only = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            zhongjun_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            zhongjun_stocks=("600519.SH",),
        )
        assert rc_zj_only.channel_a_facts is not None
        self.assertEqual(PriorAnchorAggregateState.PA1_PRESENT, rc_zj_only.channel_a_facts.prior_formal_role_anchors.anchor_aggregate_state)

        l_pol = ExplicitLeaderRulePolicy(
            status_by_anchor={
                PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE,
                PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ArtifactStatus.COMPLETE,
            },
            state_by_anchor={
                PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.PRIOR_LEADER_STILL_VALID,
                PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: LeaderFourState.NO_PRIOR_LEADER_LEGALLY,
            },
        )
        z_pol = ExplicitZhongjunRulePolicy(
            status_by_anchor={
                PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE,
                PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ArtifactStatus.COMPLETE,
            },
            state_by_anchor={
                PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ZhongjunContinuityState.PRIOR_ZHONGJUN_STILL_VALID,
                PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ZhongjunContinuityState.NO_PRIOR_ZHONGJUN_LEGALLY,
            },
        )
        out_a = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_zj_only)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
            leader_rule_slot=l_pol,
            zhongjun_rule_slot=z_pol,
        )
        assert out_a.artifact is not None and out_a.artifact.research_judgment_layer is not None
        self.assertEqual(PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, out_a.artifact.research_judgment_layer.leader_four_state_study.single_role_anchor_state)
        self.assertEqual(LeaderFourState.NO_PRIOR_LEADER_LEGALLY, out_a.artifact.research_judgment_layer.leader_four_state_study.leader_four_state)
        self.assertEqual(PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT, out_a.artifact.research_judgment_layer.zhongjun_continuity_study.single_role_anchor_state)
        self.assertEqual(ZhongjunContinuityState.PRIOR_ZHONGJUN_STILL_VALID, out_a.artifact.research_judgment_layer.zhongjun_continuity_study.continuity_state)

        # (b) Leader L present + LEGALLY_NO_FORMAL_ANCHOR zhongjun (joint E1 PA1_PRESENT!)
        rc_ldr_only = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            zhongjun_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
        )
        out_b = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_ldr_only)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
            leader_rule_slot=l_pol,
            zhongjun_rule_slot=z_pol,
        )
        assert out_b.artifact is not None and out_b.artifact.research_judgment_layer is not None
        self.assertEqual(LeaderFourState.PRIOR_LEADER_STILL_VALID, out_b.artifact.research_judgment_layer.leader_four_state_study.leader_four_state)
        self.assertEqual(ZhongjunContinuityState.NO_PRIOR_ZHONGJUN_LEGALLY, out_b.artifact.research_judgment_layer.zhongjun_continuity_study.continuity_state)

    # U-M10-12: R-c10 S1/S2/S3/S4 sentiment decoupling, whole-artifact proposal gate & mixed S4+COMPLETE counterexample
    def test_u_m10_12_leader_four_state_proposals_and_mixed_unknown_gate(self) -> None:
        rc = _produce_valid_rc08a()
        art_store = InMemoryM12ArtifactStore(
            rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc)},
            m09_map={M09_E1_REF: _make_m09_view()},
        )
        z_complete_with_prop = ExplicitZhongjunRulePolicy(
            status_by_anchor={PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ZhongjunContinuityState.NO_PRIOR_ZHONGJUN_LEGALLY},
            proposals_factory=lambda sv, ml, _a, _f: (
                RoleCandidateProposal(
                    proposal_id=build_proposal_id(
                        study_version=sv,
                        proposal_kind=RoleCandidateProposalKind.ZHONGJUN_CANDIDATE_PROPOSAL,
                        target_role_type=FormalRoleType.FORMAL_ZHONGJUN,
                        stock_id="600519.SH",
                    ),
                    proposal_kind=RoleCandidateProposalKind.ZHONGJUN_CANDIDATE_PROPOSAL,
                    mainline_id=ml,
                    stock_id="600519.SH",
                    target_role_type=FormalRoleType.FORMAL_ZHONGJUN,
                    evidence_refs=("ev:zj:cand",),
                    rationale_code="ZHONGJUN_CANDIDATE",
                ),
            ),
        )

        # S2 (INVALIDATED_WITH_VALID_REPLACEMENT) + COMPLETE zhongjun -> proposals emitted
        l_s2 = ExplicitLeaderRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.INVALIDATED_WITH_VALID_REPLACEMENT},
            proposals_factory=lambda sv, ml, _a, _f: (
                RoleCandidateProposal(
                    proposal_id=build_proposal_id(
                        study_version=sv,
                        proposal_kind=RoleCandidateProposalKind.LEADER_REPLACEMENT_PROPOSAL,
                        target_role_type=FormalRoleType.FORMAL_LEADER,
                        stock_id="600519.SH",
                    ),
                    proposal_kind=RoleCandidateProposalKind.LEADER_REPLACEMENT_PROPOSAL,
                    mainline_id=ml,
                    stock_id="600519.SH",
                    target_role_type=FormalRoleType.FORMAL_LEADER,
                    evidence_refs=("ev:inv", "ev:rep"),
                    rationale_code="LEADER_REPLACEMENT",
                ),
            ),
        )
        out_s2 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            leader_rule_slot=l_s2,
            zhongjun_rule_slot=z_complete_with_prop,
        )
        assert out_s2.artifact is not None and out_s2.artifact.research_judgment_layer is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_s2.artifact.artifact_status)
        self.assertFalse(out_s2.artifact.research_judgment_layer.leader_four_state_study.bound_to_m09_sentiment_axis)
        kinds = [p.proposal_kind for p in out_s2.artifact.research_judgment_layer.role_candidate_proposals]
        self.assertIn(RoleCandidateProposalKind.LEADER_REPLACEMENT_PROPOSAL, kinds)
        self.assertIn(RoleCandidateProposalKind.ZHONGJUN_CANDIDATE_PROPOSAL, kinds)

        # (b) Mixed sub-state counterexample: L_res = S4 (UNKNOWN) + Z_res = COMPLETE (with zhongjun proposal)
        # -> Whole artifact UNKNOWN / PUBLISHABLE_WITH_LIMITS and role_candidate_proposals == ()!
        l_s4 = ExplicitLeaderRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.UNKNOWN},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY},
        )
        out_s4 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            leader_rule_slot=l_s4,
            zhongjun_rule_slot=z_complete_with_prop,
        )
        assert out_s4.artifact is not None and out_s4.artifact.research_judgment_layer is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_s4.artifact.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_s4.artifact.digest_publish_eligibility)
        self.assertEqual(LeaderFourState.INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY, out_s4.artifact.research_judgment_layer.leader_four_state_study.leader_four_state)
        self.assertEqual(ArtifactStatus.COMPLETE, out_s4.artifact.research_judgment_layer.zhongjun_continuity_study.study_status)
        self.assertEqual((), out_s4.artifact.research_judgment_layer.role_candidate_proposals)

    # U-M10-13: AP-R17b multi-mainline 3-layer isolation & zero M09 backwrite
    def test_u_m10_13_multi_mainline_isolation_and_zero_m09_backwrite(self) -> None:
        rc = _produce_valid_rc08a()
        out = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out.artifact is not None and out.artifact.research_judgment_layer is not None
        mm = out.artifact.research_judgment_layer.multi_mainline_isolation_audit
        self.assertEqual(ML_ID, mm.bound_mainline_id)
        self.assertFalse(mm.cross_mainline_role_inference_applied)
        self.assertFalse(mm.pool_eligibility_mutated)
        self.assertFalse(out.artifact.backwrite_to_m09)
        self.assertFalse(out.artifact.s_leg_invoked)

    # U-M10-14: Unfrozen OPEN-M10-01/03/04 fail-closed & mixed sub-state counterexamples
    def test_u_m10_14_unfrozen_rules_fail_closed_and_mixed_substates(self) -> None:
        rc = _produce_valid_rc08a()
        art_store = InMemoryM12ArtifactStore(
            rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc)},
            m09_map={M09_E1_REF: _make_m09_view()},
        )
        # (a) Default Phase 1A (both rule slots None) -> NOT_EVALUABLE / WITHHELD, zero proposals
        out_tbd = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
        )
        assert out_tbd.artifact is not None and out_tbd.artifact.research_judgment_layer is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_tbd.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_tbd.artifact.digest_publish_eligibility)
        self.assertEqual(LeaderFourState.NOT_EVALUABLE_RULE_TBD, out_tbd.artifact.research_judgment_layer.leader_four_state_study.leader_four_state)
        self.assertEqual(ZhongjunContinuityState.NOT_EVALUABLE_RULE_TBD, out_tbd.artifact.research_judgment_layer.zhongjun_continuity_study.continuity_state)
        self.assertEqual((), out_tbd.artifact.research_judgment_layer.role_candidate_proposals)
        self.assertIn(M10_STUDY_RULE_TBD, {d.code for d in out_tbd.artifact.diagnostics})

        # (b1) Mixed: leader frozen COMPLETE (with proposal) + zhongjun unfrozen TBD -> NOT_EVALUABLE / WITHHELD & proposals=()
        l_complete = ExplicitLeaderRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.INVALIDATED_WITH_VALID_REPLACEMENT},
            proposals_factory=lambda sv, ml, _a, _f: (
                RoleCandidateProposal(
                    proposal_id=build_proposal_id(
                        study_version=sv,
                        proposal_kind=RoleCandidateProposalKind.LEADER_REPLACEMENT_PROPOSAL,
                        target_role_type=FormalRoleType.FORMAL_LEADER,
                        stock_id="600519.SH",
                    ),
                    proposal_kind=RoleCandidateProposalKind.LEADER_REPLACEMENT_PROPOSAL,
                    mainline_id=ml,
                    stock_id="600519.SH",
                    target_role_type=FormalRoleType.FORMAL_LEADER,
                    evidence_refs=("ev:inv", "ev:rep"),
                    rationale_code="LEADER_REPLACEMENT",
                ),
            ),
        )
        out_mix1 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            leader_rule_slot=l_complete,
            zhongjun_rule_slot=None,
        )
        assert out_mix1.artifact is not None and out_mix1.artifact.research_judgment_layer is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_mix1.artifact.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_mix1.artifact.digest_publish_eligibility)
        self.assertEqual(ArtifactStatus.COMPLETE, out_mix1.artifact.research_judgment_layer.leader_four_state_study.study_status)
        self.assertEqual((), out_mix1.artifact.research_judgment_layer.role_candidate_proposals)

        # (b2) Mixed: leader S4 (UNKNOWN) + zhongjun unfrozen TBD (NOT_EVALUABLE) -> UNKNOWN / WITHHELD (has_coexisting_not_evaluable=True) & proposals=()
        l_s4 = ExplicitLeaderRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.UNKNOWN},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY},
        )
        out_mix2 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            leader_rule_slot=l_s4,
            zhongjun_rule_slot=None,
        )
        assert out_mix2.artifact is not None and out_mix2.artifact.research_judgment_layer is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_mix2.artifact.artifact_status)
        self.assertTrue(out_mix2.artifact.has_coexisting_not_evaluable)
        self.assertEqual(PublishEligibility.WITHHELD, out_mix2.artifact.digest_publish_eligibility)
        self.assertEqual((), out_mix2.artifact.research_judgment_layer.role_candidate_proposals)

    # U-M10-15: E1 coexisting NOT_EVALUABLE flag, Channel B CB1/CB2 cap, plus full 25+48 cell proof
    def test_u_m10_15_e1_coexisting_ne_channel_b_and_exhaustive_48_cells(self) -> None:
        # Exhaustive 25-cell F_perf x F_chal verification
        perf_vals = (
            FactSectionState.NOT_APPLICABLE,
            FactSectionState.PARTIAL,
            FactSectionState.NOT_EVALUABLE,
            FactSectionState.UNKNOWN,
            FactSectionState.BLOCKED,
        )
        chal_vals = (
            FactSectionState.COMPLETE,
            FactSectionState.PARTIAL,
            FactSectionState.NOT_EVALUABLE,
            FactSectionState.UNKNOWN,
            FactSectionState.BLOCKED,
        )
        for fp in perf_vals:
            for fc in chal_vals:
                obs_st, coex = merge_e1_observation_state(fp, fc)
                if fp is FactSectionState.BLOCKED or fc is FactSectionState.BLOCKED:
                    self.assertEqual(ArtifactStatus.BLOCKED, obs_st)
                elif fp is FactSectionState.UNKNOWN or fc is FactSectionState.UNKNOWN:
                    self.assertEqual(ArtifactStatus.UNKNOWN, obs_st)
                    expected_coex = (fp is FactSectionState.NOT_EVALUABLE or fc is FactSectionState.NOT_EVALUABLE)
                    self.assertEqual(expected_coex, coex)

        # Exhaustive 48-cell P_anchor x F_obs x I_guard verification
        f_obs_cases = (
            (ArtifactStatus.COMPLETE, False),
            (ArtifactStatus.PARTIAL, False),
            (ArtifactStatus.NOT_EVALUABLE, True),
            (ArtifactStatus.UNKNOWN, False),
            (ArtifactStatus.UNKNOWN, True),
            (ArtifactStatus.BLOCKED, False),
        )
        checked = 0
        for pa in PriorAnchorAggregateState:
            for obs_st, obs_coex in f_obs_cases:
                for inv_ok in (True, False):
                    checked += 1
                    st_cb1, coex_cb1, pub_cb1 = resolve_e1_artifact_state(
                        p_anchor=pa,
                        f_obs_status=obs_st,
                        f_obs_coexisting_ne=obs_coex,
                        candidate_channel_status=CandidateChannelStatus.COMPLETE,
                        invariants_passed=inv_ok,
                    )
                    if not inv_ok:
                        self.assertEqual((ArtifactStatus.FAILED, PublishEligibility.WITHHELD), (st_cb1, pub_cb1))
                    elif pa is PriorAnchorAggregateState.PA4_CONFLICT_OR_BLOCKED or obs_st is ArtifactStatus.BLOCKED:
                        self.assertEqual((ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD), (st_cb1, pub_cb1))
                    elif st_cb1 is ArtifactStatus.UNKNOWN and coex_cb1:
                        self.assertEqual(PublishEligibility.WITHHELD, pub_cb1)
                    elif pa in (PriorAnchorAggregateState.PA1_PRESENT, PriorAnchorAggregateState.PA2_LEGALLY_NO_ANCHOR) and obs_st is ArtifactStatus.COMPLETE:
                        self.assertEqual((ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE), (st_cb1, pub_cb1))
                        # Verify CB2 cap: COMPLETE -> PARTIAL / PUBLISHABLE_WITH_LIMITS
                        for cb2 in (CandidateChannelStatus.PARTIAL, CandidateChannelStatus.UNKNOWN):
                            st_cb2, _, pub_cb2 = resolve_e1_artifact_state(
                                p_anchor=pa,
                                f_obs_status=obs_st,
                                f_obs_coexisting_ne=obs_coex,
                                candidate_channel_status=cb2,
                                invariants_passed=True,
                            )
                            self.assertEqual((ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS), (st_cb2, pub_cb2))
        self.assertEqual(48, checked)

        # End-to-end (b) Channel A COMPLETE + Channel B PARTIAL/UNKNOWN -> PARTIAL / PUBLISHABLE_WITH_LIMITS
        for cb_st in (CandidateChannelStatus.PARTIAL, CandidateChannelStatus.UNKNOWN):
            res_cb2 = _produce_valid_rc08a(cand_status=cb_st)
            self.assertEqual(ArtifactStatus.PARTIAL, res_cb2.artifact_status)
            self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, res_cb2.digest_publish_eligibility)
            self.assertIn(M10_CANDIDATE_CHANNEL_DEGRADED, {d.code for d in res_cb2.diagnostics})

        # End-to-end (a) PA3 + NOT_EVALUABLE -> UNKNOWN, has_coexisting_not_evaluable=True, WITHHELD
        snap_pa3_ne = PinnedPriorRoleSnapshotReadResult(
            read_status=ArtifactStatus.COMPLETE,
            role_snapshot_version=ROLE_VER,
            mainline_id=ML_ID,
            trade_date=DAY,
            cutoff_at=CUTOFF_LIVE,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
            contains_same_day_t_cmd_changes=False,
            leader_anchor_state=PriorRoleAnchorState.IDENTITY_UNKNOWN,
            zhongjun_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            prior_formal_zhongjuns=(_make_formal_role("r-zj", FormalRoleType.FORMAL_ZHONGJUN, "600519.SH"),),
            candidate_channel_status=CandidateChannelStatus.COMPLETE,
        )
        m01_pa3 = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.COMPLETE,
                trade_date=DAY,
                read_semantics=READ_SEMANTICS_PHASE1A,
                stock_facts=(
                    _make_m01_stock("600001.SH"),
                    _make_m01_stock("600519.SH"),
                ),
            )
        )
        art_ne = InMemoryM12ArtifactStore(
            m03_map={
                ("m12:m03:zj", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:zj", status=ArtifactStatus.NOT_EVALUABLE),
            }
        )
        out_pa3_ne = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=(M03StockBinding("600519.SH", "m12:m03:zj"),)),
            m01_port=m01_pa3,
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_pa3_ne),
            m12_artifact_port=art_ne,
        )
        assert out_pa3_ne.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_pa3_ne.artifact.artifact_status)
        self.assertTrue(out_pa3_ne.artifact.has_coexisting_not_evaluable)
        self.assertEqual(PublishEligibility.WITHHELD, out_pa3_ne.artifact.digest_publish_eligibility)

    # U-M10-16: All 7 hard invariants violation checks & upstream read FAILED propagation + B3 32-cell proof
    def test_u_m10_16_seven_invariants_and_failed_propagation_and_b3_32_cells(self) -> None:
        # Exhaustive 32-cell E2 Stage B3 pure table verification
        b3_vals = (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.NOT_EVALUABLE, ArtifactStatus.UNKNOWN)
        b3_checked = 0
        for l_s in b3_vals:
            for z_s in b3_vals:
                for inv in (True, False):
                    b3_checked += 1
                    st, coex, pub = resolve_e2_b3_study_state(
                        l_res=l_s, z_res=z_s, upstream_both_complete=True, invariants_passed=inv
                    )
                    if not inv:
                        self.assertEqual((ArtifactStatus.FAILED, PublishEligibility.WITHHELD), (st, pub))
                    elif ArtifactStatus.UNKNOWN in (l_s, z_s):
                        self.assertEqual(ArtifactStatus.UNKNOWN, st)
                        if ArtifactStatus.NOT_EVALUABLE in (l_s, z_s):
                            self.assertTrue(coex)
                            self.assertEqual(PublishEligibility.WITHHELD, pub)
                        else:
                            self.assertFalse(coex)
                            self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, pub)
                    elif ArtifactStatus.NOT_EVALUABLE in (l_s, z_s):
                        self.assertEqual((ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD), (st, pub))
                    elif l_s is ArtifactStatus.COMPLETE and z_s is ArtifactStatus.COMPLETE:
                        self.assertEqual((ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE), (st, pub))
                    else:
                        self.assertEqual((ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS), (st, pub))
        self.assertEqual(32, b3_checked)

        # Trigger all 7 invariants on E1/E2 artifacts
        valid_e1 = _produce_valid_rc08a()
        self.assertEqual((), check_m10_invariants(valid_e1))
        for bad_e1 in [
            replace(valid_e1, is_formal_role_ruling=True),                                # Inv 1
            replace(valid_e1, formal_cmd_triggered=True),                                 # Inv 1
            replace(valid_e1, trading_advice_generated=True),                             # Inv 1
            replace(valid_e1, m09_cycle_dependency=M09CycleDependency.PINNED_E1_READ_ONLY),  # Inv 2
            replace(valid_e1, role_adjudication_performed=True),                          # Inv 2
            replace(valid_e1, read_semantics="STRICT_PIT"),                               # Inv 7
            replace(valid_e1, artifact_status=ArtifactStatus.UNKNOWN, has_coexisting_not_evaluable=True, digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS),  # Inv 7
            replace(
                valid_e1,
                channel_b_isolated_candidates=replace(valid_e1.channel_b_isolated_candidates, not_formal_role_anchor=False),  # type: ignore[arg-type]
            ),  # Inv 3
        ]:
            diags = check_m10_invariants(bad_e1)
            self.assertTrue(len(diags) >= 1)
            self.assertTrue(all(d.code == M10_INVARIANT_VIOLATION for d in diags))

        # E2 invariants (Inv 2 causal chain, Inv 5 single-role & multi-mainline, Inv 6 sentiment decoupling & S-leg)
        out_e2 = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, valid_e1)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out_e2.artifact is not None and out_e2.artifact.research_judgment_layer is not None and out_e2.artifact.factual_evidence_layer is not None
        valid_e2 = out_e2.artifact
        self.assertEqual((), check_m10_invariants(valid_e2))
        for bad_e2 in [
            replace(valid_e2, backwrite_to_m09=True),
            replace(valid_e2, s_leg_invoked=True),
            replace(valid_e2, factual_evidence_layer=replace(valid_e2.factual_evidence_layer, m09_e1_consumed_rc08a_pinned_version_ref="other")),
            replace(
                valid_e2,
                research_judgment_layer=replace(
                    valid_e2.research_judgment_layer,
                    leader_four_state_study=replace(valid_e2.research_judgment_layer.leader_four_state_study, bound_to_m09_sentiment_axis=True),
                ),
            ),
            replace(
                valid_e2,
                research_judgment_layer=replace(
                    valid_e2.research_judgment_layer,
                    multi_mainline_isolation_audit=MultiMainlineIsolationAudit(ML_ID, cross_mainline_role_inference_applied=True),
                ),
            ),
        ]:
            diags = check_m10_invariants(bad_e2)
            self.assertTrue(len(diags) >= 1)
            self.assertTrue(all(d.code == M10_INVARIANT_VIOLATION for d in diags))

        # Upstream read exceptions propagate FAILED (role_snapshot, M03, RC-08a, M09 E1, supplementary M03)
        out_role_fail = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(role_exc=RuntimeError("rs05 crash")),
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        assert out_role_fail.artifact is not None
        self.assertEqual(ArtifactStatus.FAILED, out_role_fail.artifact.artifact_status)
        self.assertIn(M10_PRIOR_ROLE_READ_FAILED, {d.code for d in out_role_fail.artifact.diagnostics})

        out_m03_fail = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=InMemoryM01FactStore(
                stock_facts_result=M01ScopeRoleFactsReadResult(
                    ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A, (_make_m01_stock("600001.SH"), _make_m01_stock("600519.SH"))
                )
            ),
            m12_history_port=InMemoryM12HistoryStore(
                prior_role_snapshot=PinnedPriorRoleSnapshotReadResult(
                    ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
                    PRIOR_ANCHOR_BASIS_T_MINUS_1, False, PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
                    (), PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (), CandidateChannelStatus.COMPLETE, ()
                )
            ),
            m12_artifact_port=InMemoryM12ArtifactStore(m03_exc=RuntimeError("m03 io")),
        )
        assert out_m03_fail.artifact is not None
        self.assertEqual(ArtifactStatus.FAILED, out_m03_fail.artifact.artifact_status)
        self.assertIn(M10_M03_READ_FAILED, {d.code for d in out_m03_fail.artifact.diagnostics})

        out_e2_rc_fail = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(rc08a_exc=RuntimeError("rc08a io")),
        )
        assert out_e2_rc_fail.artifact is not None
        self.assertEqual(ArtifactStatus.FAILED, out_e2_rc_fail.artifact.artifact_status)
        self.assertIn(M10_E2_UPSTREAM_READ_FAILED, {d.code for d in out_e2_rc_fail.artifact.diagnostics})

        # E2 supplementary M03 short-circuits (E2-SUPP-FAIL & E2-SUPP-BLOCK)
        out_supp_fail = run_post_cycle_role_study(
            _make_e2_request(supplementary_m03_bindings=(M03StockBinding("600001.SH", "m12:m03:s1"),)),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(
                m03_exc=RuntimeError("supp m03 io"),
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, valid_e1)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out_supp_fail.artifact is not None
        self.assertEqual(ArtifactStatus.FAILED, out_supp_fail.artifact.artifact_status)

        out_supp_blk = run_post_cycle_role_study(
            _make_e2_request(supplementary_m03_bindings=(M03StockBinding("000001.SZ", "m12:m03:sz"),)),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(
                m03_map={("m12:m03:sz", "000001.SZ"): _make_m03_view("000001.SZ", "m12:m03:sz", exchange="SZSE", status=ArtifactStatus.BLOCKED, blocked_perm=True)},
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, valid_e1)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out_supp_blk.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_supp_blk.artifact.artifact_status)

    # U-M10-17: M12 append-only handover 3-state coverage, full failure complement & idempotency
    def test_u_m10_17_m12_handover_3_states_and_idempotency(self) -> None:
        snap = PinnedPriorRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
            PRIOR_ANCHOR_BASIS_T_MINUS_1, False, PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            (), PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (), CandidateChannelStatus.COMPLETE, ()
        )
        m01 = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                (_make_m01_stock("600001.SH"), _make_m01_stock("600519.SH")),
            )
        )
        hist = InMemoryM12HistoryStore(prior_role_snapshot=snap)
        art = InMemoryM12ArtifactStore()

        # (a) persist_to_m12=False -> NOT_ATTEMPTED, positive eligibility forced to NOT_PUBLISHED, digest unchanged
        out_unreq = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=(), persist_to_m12=False),
            m01_port=m01, m12_history_port=hist, m12_artifact_port=art, handover_port=InMemoryM12HandoverStore(),
        )
        assert out_unreq.artifact is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_unreq.artifact.artifact_status)
        self.assertEqual(ArtifactStatus.COMPLETE, out_unreq.job_status)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_unreq.save_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE, out_unreq.artifact.digest_publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_unreq.publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_unreq.artifact.publish_eligibility)
        self.assertEqual(out_unreq.artifact.content_digest, compute_content_digest(out_unreq.artifact))
        expected_digest = out_unreq.artifact.content_digest

        # (b) All save failure complement cases when persist_to_m12=True
        failure_ports = [
            (None, M10_M12_SAVE_FAILED),
            (InMemoryM12HandoverStore(raise_exc=RuntimeError("disk full")), M10_M12_SAVE_FAILED),
            (InMemoryM12HandoverStore(return_none=True), M10_M12_SAVE_FAILED),
            (InMemoryM12HandoverStore(forced_receipt=M10HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, M10_STUDY_VERSION_CONFLICT)), M10_STUDY_VERSION_CONFLICT),
            (InMemoryM12HandoverStore(forced_receipt=M10HandoverReceipt(SaveStatus.NOT_ATTEMPTED, "ref", expected_digest)), M10_M12_SAVE_FAILED),
            (InMemoryM12HandoverStore(forced_receipt=M10HandoverReceipt(SaveStatus.SAVED, "   ", expected_digest)), M10_M12_SAVE_FAILED),
            (InMemoryM12HandoverStore(forced_receipt=M10HandoverReceipt(SaveStatus.SAVED, "m12:ref:1", "0" * 64)), M10_PINNED_VERSION_MISMATCH),
            (InMemoryM12HandoverStore(forced_receipt=M10HandoverReceipt(SaveStatus.SAVED, "m12:ref:1", None)), M10_PINNED_VERSION_MISMATCH),
        ]
        for port, expected_err in failure_ports:
            out_f = run_pre_cycle_role_facts(
                _make_e1_request(m03_stock_bindings=(), persist_to_m12=True),
                m01_port=m01, m12_history_port=hist, m12_artifact_port=art, handover_port=port,
            )
            assert out_f.artifact is not None
            self.assertEqual(ArtifactStatus.COMPLETE, out_f.artifact.artifact_status)
            self.assertEqual(PublishEligibility.PUBLISHABLE, out_f.artifact.digest_publish_eligibility)
            self.assertEqual(expected_digest, out_f.artifact.content_digest)
            self.assertEqual(expected_digest, compute_content_digest(out_f.artifact))
            self.assertEqual(SaveStatus.SAVE_FAILED, out_f.save_status)
            self.assertIsNone(out_f.pinned_version_ref)
            self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_f.publish_eligibility)
            self.assertEqual(ArtifactStatus.FAILED, out_f.job_status)
            self.assertIn(expected_err, {d.code for d in out_f.handover_diagnostics})

        # (c) Idempotent save with same (entry_kind, study_version) & same digest -> SAVED; different digest -> CONFLICT
        store = InMemoryM12HandoverStore()
        out_s1 = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=(), persist_to_m12=True, study_version="sv-idem-1"),
            m01_port=m01, m12_history_port=hist, m12_artifact_port=art, handover_port=store,
        )
        out_s2 = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=(), persist_to_m12=True, study_version="sv-idem-1", run_id="run-2"),
            m01_port=m01, m12_history_port=hist, m12_artifact_port=art, handover_port=store,
        )
        self.assertEqual(SaveStatus.SAVED, out_s1.save_status)
        self.assertEqual(SaveStatus.SAVED, out_s2.save_status)
        self.assertEqual(out_s1.pinned_version_ref, out_s2.pinned_version_ref)

        # Different content with same study_version -> M10_STUDY_VERSION_CONFLICT
        m01_diff = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                (_make_m01_stock("600001.SH", close="99.99"), _make_m01_stock("600519.SH")),
            )
        )
        out_conflict = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=(), persist_to_m12=True, study_version="sv-idem-1"),
            m01_port=m01_diff, m12_history_port=hist, m12_artifact_port=art, handover_port=store,
        )
        self.assertEqual(SaveStatus.SAVE_FAILED, out_conflict.save_status)
        self.assertEqual(ArtifactStatus.FAILED, out_conflict.job_status)
        self.assertIn(M10_STUDY_VERSION_CONFLICT, {d.code for d in out_conflict.handover_diagnostics})

    # U-M10-18: M10-DIGEST-v1 Golden Vectors GV-1 & GV-2, default study_version collision-free & TZ invariance
    def test_u_m10_18_golden_vectors_and_deterministic_study_version(self) -> None:
        # GV-1: exact 5,307 bytes, 26 top keys, exact SHA-256
        gv1_ldr = StockObjectivePerfFact(
            stock_id="600001.SH",
            m01_fact_status=ArtifactStatus.COMPLETE,
            close_price="24.80",
            pct_chg="10.00",
            amount_yuan="1856000000.50",
            turnover_rate_pct="8.32",
            turnover_rate_f_pct="12.45",
            volume_ratio="1.65",
            tushare_large_net_yuan="142000000.25",
            f10_source_status="SOURCE_RETIRED",
            df07_limit_status=ArtifactStatus.COMPLETE,
            is_limit_up=True,
            is_limit_down=False,
            streak_count=4,
            m03_pinned_version_ref="m12:m03:20261203:600001.SH:v1",
            m03_tech_status=ArtifactStatus.COMPLETE,
            m03_non_sse_blocked=False,
            rc5_below_ma10=False,
            m03_deferred_breakout_status=ArtifactStatus.NOT_EVALUABLE,
            is_role_reconfirmation=False,
        )
        gv1_mem = StockObjectivePerfFact(
            stock_id="600519.SH",
            m01_fact_status=ArtifactStatus.COMPLETE,
            close_price="51.20",
            pct_chg="3.25",
            amount_yuan="3120000000.00",
            turnover_rate_pct="4.20",
            turnover_rate_f_pct="6.10",
            volume_ratio="1.20",
            tushare_large_net_yuan="210000000.00",
            f10_source_status="SOURCE_RETIRED",
            df07_limit_status=ArtifactStatus.COMPLETE,
            is_limit_up=False,
            is_limit_down=False,
            streak_count=0,
            m03_pinned_version_ref="m12:m03:20261203:600519.SH:v1",
            m03_tech_status=ArtifactStatus.COMPLETE,
            m03_non_sse_blocked=False,
            rc5_below_ma10=False,
            m03_deferred_breakout_status=ArtifactStatus.NOT_EVALUABLE,
            is_role_reconfirmation=False,
        )
        gv1 = PreCycleRoleFactsResult(
            entry_kind=M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS,
            study_version="m10-e1-20261203-ML-2026-001-v1",
            trade_date=DAY,
            cutoff_at=CUTOFF_E1,
            run_id="run-gv1-a",
            rule_version="M10-v0.1",
            read_semantics=READ_SEMANTICS_PHASE1A,
            mainline_id=ML_ID,
            live_snapshot_version=LIVE_VER,
            scope_version=SCOPE_VER,
            role_snapshot_version=ROLE_VER,
            m03_pinned_version_refs=("m12:m03:20261203:600001.SH:v1", "m12:m03:20261203:600519.SH:v1"),
            live_admission_status=ArtifactStatus.COMPLETE,
            channel_a_facts=ChannelAFormalAndObjectiveFacts(
                prior_formal_role_anchors=PriorFormalRoleAnchors(
                    leader_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
                    formal_leader=FormalAnchorIdentityRecord(
                        role_record_id="role-ml001-ldr-001",
                        mainline_id=ML_ID,
                        role_type=FormalRoleType.FORMAL_LEADER,
                        stock_id="600001.SH",
                        effective_from=PREV_DAY,
                        cmd_applied_at=CMD_APPLIED_T_MINUS_1,
                        in_current_scope=True,
                        multi_mainline_scope_isolated=True,
                    ),
                    zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
                    formal_zhongjuns=(),
                    anchor_aggregate_state=PriorAnchorAggregateState.PA1_PRESENT,
                ),
                anchor_t_day_performance_facts=AnchorTDayPerformanceFacts(
                    leader_perf_state=FactSectionState.COMPLETE,
                    formal_leader_perf=gv1_ldr,
                    zhongjun_evidence_partition=ZhongjunEvidencePartition(
                        formal_zhongjun_perf_state=FactSectionState.NOT_APPLICABLE,
                        formal_zhongjun_anchor_perf=(),
                        high_amount_members_perf_state=FactSectionState.COMPLETE,
                        high_amount_members_perf=(gv1_mem,),
                        high_amount_not_zhongjun_identity=True,
                    ),
                ),
                t_day_challenge_facts=TDayChallengeFacts(
                    challenge_section_state=FactSectionState.NOT_EVALUABLE,
                    height_surpass_facts=HeightSurpassFacts(
                        evaluation_state=FactSectionState.NOT_EVALUABLE,
                        prior_leader_stock_id="600001.SH",
                        prior_leader_round_peak_streak=None,
                        peak_window_rule_ref=None,
                        surpass_facts=(),
                        reason_code=M10_PEAK_WINDOW_RULE_TBD,
                    ),
                    member_strength_and_turnover_observations=(gv1_mem,),
                ),
            ),
            channel_b_isolated_candidates=IsolatedUnconfirmedCandidatesChannel(
                candidate_channel_status=CandidateChannelStatus.COMPLETE,
                candidates=(
                    IsolatedCandidateItem(
                        candidate_id="cand-ml001-20261202-01",
                        mainline_id=ML_ID,
                        target_role_type=FormalRoleType.FORMAL_LEADER,
                        stock_id="600519.SH",
                        nominated_on_date=PREV_DAY,
                        effective_from=DAY,
                        source_ref="m12:role-cand:20261202:01",
                    ),
                ),
            ),
            m09_cycle_dependency=M09CycleDependency.NONE,
            role_adjudication_performed=False,
            is_formal_role_ruling=False,
            formal_cmd_triggered=False,
            trading_advice_generated=False,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            has_coexisting_not_evaluable=True,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            component_statuses=(
                ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.NOT_EVALUABLE, M10_PEAK_WINDOW_RULE_TBD),
                ComponentStatusRecord(M10StageId.PRE_CYCLE_ASSEMBLE, ArtifactStatus.NOT_EVALUABLE, M10_PEAK_WINDOW_RULE_TBD),
                ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
            ),
            open_rule_disclosures=("OPEN-M10-02:PEAK_LOOKBACK_WINDOW_TBD",),
            diagnostics=(
                Diagnostic(M10_F10_SOURCE_RETIRED, "M01 FLOW.F10.NET is SOURCE_RETIRED; preserved as disclosure without failing.", "f10_source_status", (ML_ID,)),
                Diagnostic(M10_PEAK_WINDOW_RULE_TBD, "OPEN-M10-02 peak lookback window is unfrozen; height surpass marked NOT_EVALUABLE.", "height_surpass_facts", (ML_ID, "600001.SH")),
            ),
            content_digest="",
        )
        self.assertEqual(26, len(build_digest_preimage(gv1)))
        self.assertEqual(5307, len(serialize_digest_preimage(gv1)))
        self.assertEqual(
            "292c2baedac3f241d07db6d12bc1d975a08dd0c865eb3fd9f50d55e485333a4a",
            compute_content_digest(gv1),
        )
        # Equivalent UTC cutoff, different run_id, NOT_PUBLISHED outer override -> identical digest
        gv1_utc = replace(
            gv1,
            cutoff_at=datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc),
            run_id="run-gv1-different",
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        )
        self.assertEqual(compute_content_digest(gv1), compute_content_digest(gv1_utc))

        # GV-2: exact 3,816 bytes, 30 top keys, exact SHA-256
        gv2 = PostCycleRoleStudyResult(
            entry_kind=M10EntryKind.E2_POST_CYCLE_ROLE_STUDY,
            study_version="m10-e2-20261203-ML-2026-001-v1",
            trade_date=DAY,
            cutoff_at=CUTOFF_E2,
            run_id="run-gv2-a",
            rule_version="M10-v0.1",
            read_semantics=READ_SEMANTICS_PHASE1A,
            mainline_id=ML_ID,
            live_snapshot_version=LIVE_VER,
            scope_version=SCOPE_VER,
            rc08a_pinned_version_ref=RC08A_REF,
            m09_e1_pinned_version_ref=M09_E1_REF,
            m09_e1_consumed_rc08a_pinned_version_ref=RC08A_REF,
            m03_pinned_version_refs=(),
            live_admission_status=ArtifactStatus.COMPLETE,
            factual_evidence_layer=E2FactualEvidenceLayer(
                rc08a_pinned_version_ref=RC08A_REF,
                rc08a_artifact_status=ArtifactStatus.COMPLETE,
                prior_leader_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
                prior_formal_leader_stock_id="600001.SH",
                prior_zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
                prior_formal_zhongjun_stock_ids=(),
                m09_e1_pinned_version_ref=M09_E1_REF,
                m09_e1_consumed_rc08a_pinned_version_ref=RC08A_REF,
                m09_e1_artifact_status=ArtifactStatus.COMPLETE,
                m09_style_evidence_ref="m09:style:20261203:ML-2026-001:v1",
                m09_sentiment_axis_ref="m09:sent:20261203:ML-2026-001:v1",
                m09_trend_axis_ref="m09:trend:20261203:ML-2026-001:v1",
                m09_risk_axis_ref="m09:risk:20261203:ML-2026-001:v1",
            ),
            research_judgment_layer=E2ResearchJudgmentLayer(
                leader_four_state_study=LeaderFourStateStudy(
                    study_status=ArtifactStatus.NOT_EVALUABLE,
                    single_role_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
                    leader_four_state=LeaderFourState.NOT_EVALUABLE_RULE_TBD,
                    prior_leader_stock_id="600001.SH",
                    reason_codes=(M10_STUDY_RULE_TBD,),
                ),
                zhongjun_continuity_study=ZhongjunContinuityStudy(
                    study_status=ArtifactStatus.NOT_EVALUABLE,
                    single_role_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
                    continuity_state=ZhongjunContinuityState.NOT_EVALUABLE_RULE_TBD,
                    reason_codes=(M10_STUDY_RULE_TBD,),
                ),
                role_candidate_proposals=(),
                multi_mainline_isolation_audit=MultiMainlineIsolationAudit(bound_mainline_id=ML_ID),
            ),
            isolated_unconfirmed_candidates_view=gv1.channel_b_isolated_candidates,
            m09_cycle_dependency=M09CycleDependency.PINNED_E1_READ_ONLY,
            backwrite_to_m09=False,
            s_leg_invoked=False,
            is_formal_role_ruling=False,
            formal_cmd_triggered=False,
            trading_advice_generated=False,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            has_coexisting_not_evaluable=True,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            component_statuses=(
                ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.NOT_EVALUABLE, M10_STUDY_RULE_TBD),
                ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
            ),
            open_rule_disclosures=(
                "OPEN-M10-01:LEADER_FOUR_STATE_DETAIL_TBD",
                "OPEN-M10-03:ZHONGJUN_CRITERIA_TBD",
                "OPEN-M10-04:SEVERE_BREAKDOWN_STANDARD_TBD",
            ),
            diagnostics=(
                Diagnostic(M10_STUDY_RULE_TBD, "OPEN-M10-01/03/04 rules are unfrozen; leader four-state and zhongjun continuity marked NOT_EVALUABLE.", "research_judgment_layer", (ML_ID,)),
            ),
            content_digest="",
        )
        self.assertEqual(30, len(build_digest_preimage(gv2)))
        self.assertEqual(3816, len(serialize_digest_preimage(gv2)))
        self.assertEqual(
            "e0394265a634d45e484349fb685b77aaa1ebcae8c1ea2189d350c74180f60bc5",
            compute_content_digest(gv2),
        )

        # Default study_version stability & collision freedom
        sv_a = derive_default_study_version(_make_e1_request(run_id="r1", cutoff_at=CUTOFF_E1))
        sv_b = derive_default_study_version(_make_e1_request(run_id="r2", cutoff_at=datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc)))
        sv_c = derive_default_study_version(_make_e1_request(role_snapshot_version="m12:role-prior:20261203:v2"))
        self.assertEqual(sv_a, sv_b)
        self.assertNotEqual(sv_a, sv_c)

        # Decimal normalization checks
        self.assertEqual("10", normalize_decimal_str("10.00"))
        self.assertEqual("3120000000", normalize_decimal_str("3120000000.00"))
        self.assertEqual("0", normalize_decimal_str("-0.00"))
        self.assertIsNone(normalize_decimal_str(None))
        with self.assertRaises(ValueError):
            normalize_decimal_str(1.23)  # type: ignore[arg-type]

    # U-M10-19: M01 echo guard (trade_date/read_semantics/extra/dup/missing/FAILED) & out-of-scope prior anchor
    def test_u_m10_19_m01_echo_guard_and_anchor_outside_scope(self) -> None:
        snap_in = PinnedPriorRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
            PRIOR_ANCHOR_BASIS_T_MINUS_1, False, PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            (_make_formal_role("r-ldr", FormalRoleType.FORMAL_LEADER, "600001.SH"),),
            PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (), CandidateChannelStatus.COMPLETE, ()
        )
        hist_in = InMemoryM12HistoryStore(prior_role_snapshot=snap_in)
        art = InMemoryM12ArtifactStore()

        # (a) trade_date mismatch & read_semantics mismatch -> BLOCKED (M10_M01_ECHO_MISMATCH_BLOCKED)
        for bad_m01 in [
            M01ScopeRoleFactsReadResult(ArtifactStatus.COMPLETE, PREV_DAY, READ_SEMANTICS_PHASE1A, (_make_m01_stock("600001.SH"), _make_m01_stock("600519.SH"))),
            M01ScopeRoleFactsReadResult(ArtifactStatus.COMPLETE, DAY, "STRICT_PIT", (_make_m01_stock("600001.SH"), _make_m01_stock("600519.SH"))),
            # (b) Extra out-of-request stock_id & duplicate stock_id
            M01ScopeRoleFactsReadResult(ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A, (_make_m01_stock("600001.SH"), _make_m01_stock("600999.SH"))),
            M01ScopeRoleFactsReadResult(ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A, (_make_m01_stock("600001.SH"), _make_m01_stock("600001.SH"), _make_m01_stock("600519.SH"))),
        ]:
            out = run_pre_cycle_role_facts(
                _make_e1_request(m03_stock_bindings=()),
                m01_port=InMemoryM01FactStore(stock_facts_result=bad_m01),
                m12_history_port=hist_in,
                m12_artifact_port=art,
            )
            assert out.artifact is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.artifact.artifact_status)
            self.assertIn(M10_M01_ECHO_MISMATCH_BLOCKED, {d.code for d in out.artifact.diagnostics})

        # (c) Missing requested stock row (even when read_status=COMPLETE) -> UNKNOWN (M10_M01_ROWS_MISSING_UNKNOWN)
        m01_miss = M01ScopeRoleFactsReadResult(
            ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A, (_make_m01_stock("600001.SH"),)
        )
        out_miss = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=()),
            m01_port=InMemoryM01FactStore(stock_facts_result=m01_miss),
            m12_history_port=hist_in,
            m12_artifact_port=art,
        )
        assert out_miss.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_miss.artifact.artifact_status)
        self.assertIn(M10_M01_ROWS_MISSING_UNKNOWN, {d.code for d in out_miss.artifact.diagnostics})

        # (d) M01 read FAILED / exception / stock FAILED -> FAILED (M10_M01_FACT_READ_FAILED)
        for m01_fail_store in [
            InMemoryM01FactStore(stock_facts_exc=RuntimeError("m01 err")),
            InMemoryM01FactStore(stock_facts_result=M01ScopeRoleFactsReadResult(ArtifactStatus.FAILED, DAY, READ_SEMANTICS_PHASE1A, ())),
            InMemoryM01FactStore(stock_facts_result=M01ScopeRoleFactsReadResult(ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A, (_make_m01_stock("600001.SH", status=ArtifactStatus.FAILED), _make_m01_stock("600519.SH")))),
        ]:
            out_fail = run_pre_cycle_role_facts(
                _make_e1_request(m03_stock_bindings=()),
                m01_port=m01_fail_store,
                m12_history_port=hist_in,
                m12_artifact_port=art,
            )
            assert out_fail.artifact is not None
            self.assertEqual(ArtifactStatus.FAILED, out_fail.artifact.artifact_status)
            self.assertIn(M10_M01_FACT_READ_FAILED, {d.code for d in out_fail.artifact.diagnostics})

        # (e) Prior formal anchor outside current Scope: included in M01 requested_stock_ids,
        # in_current_scope=False + M10_ANCHOR_OUTSIDE_CURRENT_SCOPE, preserved in Cat 2, NEVER mixed into Cat 3 or Layer 2!
        snap_out = PinnedPriorRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
            PRIOR_ANCHOR_BASIS_T_MINUS_1, False, PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            (_make_formal_role("r-ldr-out", FormalRoleType.FORMAL_LEADER, "600888.SH"),),
            PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (), CandidateChannelStatus.COMPLETE, ()
        )
        m01_out_store = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                (
                    _make_m01_stock("600001.SH"),
                    _make_m01_stock("600519.SH"),
                    _make_m01_stock("600888.SH", close="18.00", peak=5, peak_rule="RULE-PEAK-V1"),
                ),
            )
        )
        out_oos = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=()),
            m01_port=m01_out_store,
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_out),
            m12_artifact_port=art,
        )
        assert out_oos.artifact is not None and out_oos.artifact.channel_a_facts is not None
        self.assertEqual([("600001.SH", "600519.SH", "600888.SH")], m01_out_store.requested_stock_ids_log)
        ldr_rec = out_oos.artifact.channel_a_facts.prior_formal_role_anchors.formal_leader
        assert ldr_rec is not None
        self.assertEqual("600888.SH", ldr_rec.stock_id)
        self.assertFalse(ldr_rec.in_current_scope)
        self.assertIn(M10_ANCHOR_OUTSIDE_CURRENT_SCOPE, {d.code for d in out_oos.artifact.diagnostics})
        self.assertEqual("600888.SH", out_oos.artifact.channel_a_facts.anchor_t_day_performance_facts.formal_leader_perf.stock_id)  # type: ignore[union-attr]
        # Must NEVER appear in Layer 2 high_amount_members_perf or Cat 3 member_strength_and_turnover_observations
        self.assertNotIn("600888.SH", {x.stock_id for x in out_oos.artifact.channel_a_facts.anchor_t_day_performance_facts.zhongjun_evidence_partition.high_amount_members_perf})
        self.assertNotIn("600888.SH", {x.stock_id for x in out_oos.artifact.channel_a_facts.t_day_challenge_facts.member_strength_and_turnover_observations})

    def test_service_facade_two_independent_entrypoints(self) -> None:
        rc = _produce_valid_rc08a()
        svc = M10RoleResearchEngine(
            m01_port=InMemoryM01FactStore(
                stock_facts_result=M01ScopeRoleFactsReadResult(
                    ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                    (_make_m01_stock("600001.SH"), _make_m01_stock("600519.SH")),
                )
            ),
            m12_history_port=InMemoryM12HistoryStore(
                prior_role_snapshot=PinnedPriorRoleSnapshotReadResult(
                    ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
                    PRIOR_ANCHOR_BASIS_T_MINUS_1, False, PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
                    (), PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (), CandidateChannelStatus.COMPLETE, ()
                )
            ),
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        e1_out = svc.run_pre_cycle_role_facts(_make_e1_request(m03_stock_bindings=()))
        e2_out = svc.run_post_cycle_role_study(_make_e2_request())
        assert e1_out.artifact is not None and e2_out.artifact is not None
        self.assertEqual(M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS, e1_out.artifact.entry_kind)
        self.assertEqual(ArtifactStatus.COMPLETE, e1_out.artifact.artifact_status)
        self.assertEqual(M10EntryKind.E2_POST_CYCLE_ROLE_STUDY, e2_out.artifact.entry_kind)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, e2_out.artifact.artifact_status)
        self.assertEqual(DIGEST_SCHEMA_VERSION, e1_out.artifact.digest_schema_version)
        self.assertEqual(DIGEST_SCHEMA_VERSION, e2_out.artifact.digest_schema_version)

    def test_additional_e2_handover_s1_s3_first_time_guard_and_fp4_fc3_coexistence(self) -> None:
        # 1. E2 Stage A pre-admission parity (market closed, zero live day, STRICT_PIT)
        m01_closed = InMemoryM01FactStore(
            calendar_view=CalendarDayView(ArtifactStatus.COMPLETE, "SSE", DAY, is_open=False)
        )
        out_e2_closed = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=m01_closed,
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        assert out_e2_closed.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_e2_closed.artifact.artifact_status)
        self.assertIn(M10_MARKET_CLOSED, {d.code for d in out_e2_closed.artifact.diagnostics})

        out_e2_pit = run_post_cycle_role_study(
            _make_e2_request(read_semantics="STRICT_PIT"),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        self.assertIsNone(out_e2_pit.artifact)
        self.assertEqual(ArtifactStatus.BLOCKED, out_e2_pit.job_status)

        # 2. E2 handover save success + save failure complement (anomalous NOT_ATTEMPTED)
        rc = _produce_valid_rc08a()
        art_store = InMemoryM12ArtifactStore(
            rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc)},
            m09_map={M09_E1_REF: _make_m09_view()},
        )
        rw_store = InMemoryM12HandoverStore()
        out_e2_saved = run_post_cycle_role_study(
            _make_e2_request(persist_to_m12=True),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            handover_port=rw_store,
        )
        assert out_e2_saved.artifact is not None
        self.assertEqual(SaveStatus.SAVED, out_e2_saved.save_status)
        self.assertIsNotNone(out_e2_saved.pinned_version_ref)
        self.assertEqual(PublishEligibility.WITHHELD, out_e2_saved.publish_eligibility)

        out_e2_save_fail = run_post_cycle_role_study(
            _make_e2_request(persist_to_m12=True),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            handover_port=InMemoryM12HandoverStore(
                forced_receipt=M10HandoverReceipt(SaveStatus.NOT_ATTEMPTED, "ref", out_e2_saved.artifact.content_digest)
            ),
        )
        assert out_e2_save_fail.artifact is not None
        self.assertEqual(SaveStatus.SAVE_FAILED, out_e2_save_fail.save_status)
        self.assertEqual(ArtifactStatus.FAILED, out_e2_save_fail.job_status)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_e2_save_fail.publish_eligibility)
        self.assertEqual(out_e2_saved.artifact.content_digest, out_e2_save_fail.artifact.content_digest)

        # 3. FIRST_TIME_LEADER_CANDIDATE rejected by C6 invariant when prior leader exists
        l_bad_first_time = ExplicitLeaderRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.PRIOR_LEADER_STILL_VALID},
            proposals_factory=lambda sv, ml, _a, _f: (
                RoleCandidateProposal(
                    proposal_id=build_proposal_id(
                        study_version=sv,
                        proposal_kind=RoleCandidateProposalKind.FIRST_TIME_LEADER_CANDIDATE,
                        target_role_type=FormalRoleType.FORMAL_LEADER,
                        stock_id="600519.SH",
                    ),
                    proposal_kind=RoleCandidateProposalKind.FIRST_TIME_LEADER_CANDIDATE,
                    mainline_id=ml,
                    stock_id="600519.SH",
                    target_role_type=FormalRoleType.FORMAL_LEADER,
                    evidence_refs=("ev:illegal:first",),
                    rationale_code="ILLEGAL_FIRST_TIME",
                ),
            ),
        )
        z_ok = ExplicitZhongjunRulePolicy(
            status_by_anchor={PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ZhongjunContinuityState.NO_PRIOR_ZHONGJUN_LEGALLY},
        )
        out_bad_ft = run_post_cycle_role_study(
            _make_e2_request(),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=art_store,
            leader_rule_slot=l_bad_first_time,
            zhongjun_rule_slot=z_ok,
        )
        assert out_bad_ft.artifact is not None
        self.assertEqual(ArtifactStatus.FAILED, out_bad_ft.artifact.artifact_status)
        self.assertIn(M10_INVARIANT_VIOLATION, {d.code for d in out_bad_ft.artifact.diagnostics})

        # 4. E1 end-to-end FP4 (UNKNOWN zhongjun perf) + FC3 (NOT_EVALUABLE peak window TBD) -> UNKNOWN / WITHHELD (coexisting NE)
        snap_fp4_fc3 = PinnedPriorRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
            PRIOR_ANCHOR_BASIS_T_MINUS_1, False, PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            (_make_formal_role("r-ldr", FormalRoleType.FORMAL_LEADER, "600001.SH"),),
            PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            (_make_formal_role("r-zj", FormalRoleType.FORMAL_ZHONGJUN, "600888.SH"),),
            CandidateChannelStatus.COMPLETE, (),
        )
        m01_fp4_fc3 = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                (
                    _make_m01_stock("600001.SH", peak=None, peak_rule=None),
                    _make_m01_stock("600519.SH", streak=3),
                    # 600888.SH intentionally missing -> FP4 UNKNOWN while height_surpass is FC3 NOT_EVALUABLE!
                ),
            )
        )
        out_fp4_fc3 = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=()),
            m01_port=m01_fp4_fc3,
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_fp4_fc3),
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        assert out_fp4_fc3.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_fp4_fc3.artifact.artifact_status)
        self.assertTrue(out_fp4_fc3.artifact.has_coexisting_not_evaluable)
        self.assertEqual(PublishEligibility.WITHHELD, out_fp4_fc3.artifact.digest_publish_eligibility)

    # -----------------------------------------------------------------------
    # Pre-Review Revision Regression Tests (Items 1..8)
    # -----------------------------------------------------------------------

    def test_reg_01_layer2_cat3_composition_and_end_to_end_gv1_gv2(self) -> None:
        # 1. End-to-end E1 engine run with exact GV-1 inputs MUST produce GV-1 byte-for-byte
        #    (600001.SH formal leader in Scope excluded from Layer 2 & Cat 3; only 600519.SH in both)
        gv1_snap = PinnedPriorRoleSnapshotReadResult(
            read_status=ArtifactStatus.COMPLETE,
            role_snapshot_version=ROLE_VER,
            mainline_id=ML_ID,
            trade_date=DAY,
            cutoff_at=CUTOFF_LIVE,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
            contains_same_day_t_cmd_changes=False,
            leader_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            prior_formal_leaders=(
                _make_formal_role("role-ml001-ldr-001", FormalRoleType.FORMAL_LEADER, "600001.SH"),
            ),
            zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            prior_formal_zhongjuns=(),
            candidate_channel_status=CandidateChannelStatus.COMPLETE,
            unconfirmed_candidates=(
                UnconfirmedRoleCandidateView(
                    candidate_id="cand-ml001-20261202-01",
                    mainline_id=ML_ID,
                    target_role_type=FormalRoleType.FORMAL_LEADER,
                    stock_id="600519.SH",
                    nominated_on_date=PREV_DAY,
                    effective_from=DAY,
                    is_confirmed=False,
                    source_ref="m12:role-cand:20261202:01",
                ),
            ),
        )
        gv1_m01 = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                read_status=ArtifactStatus.COMPLETE,
                trade_date=DAY,
                read_semantics=READ_SEMANTICS_PHASE1A,
                stock_facts=(
                    _make_m01_stock(
                        "600001.SH",
                        close="24.80",
                        pct_chg="10.00",
                        amount="1856000000.50",
                        turnover="8.32",
                        turnover_f="12.45",
                        volume_ratio="1.65",
                        tushare_net="142000000.25",
                        is_limit_up=True,
                        is_limit_down=False,
                        streak=4,
                        peak=None,
                        peak_rule=None,
                    ),
                    _make_m01_stock(
                        "600519.SH",
                        close="51.20",
                        pct_chg="3.25",
                        amount="3120000000.00",
                        turnover="4.20",
                        turnover_f="6.10",
                        volume_ratio="1.20",
                        tushare_net="210000000.00",
                        is_limit_up=False,
                        is_limit_down=False,
                        streak=0,
                        peak=None,
                        peak_rule=None,
                    ),
                ),
            )
        )
        gv1_art_store = InMemoryM12ArtifactStore(
            m03_map={
                ("m12:m03:20261203:600001.SH:v1", "600001.SH"): _make_m03_view("600001.SH", "m12:m03:20261203:600001.SH:v1"),
                ("m12:m03:20261203:600519.SH:v1", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:20261203:600519.SH:v1"),
            }
        )
        out_gv1 = run_pre_cycle_role_facts(
            _make_e1_request(study_version="m10-e1-20261203-ML-2026-001-v1"),
            m01_port=gv1_m01,
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=gv1_snap),
            m12_artifact_port=gv1_art_store,
        )
        assert out_gv1.artifact is not None and out_gv1.artifact.channel_a_facts is not None
        ch_a = out_gv1.artifact.channel_a_facts
        self.assertEqual("600001.SH", ch_a.anchor_t_day_performance_facts.formal_leader_perf.stock_id)  # type: ignore[union-attr]
        self.assertEqual(
            ("600519.SH",),
            tuple(x.stock_id for x in ch_a.anchor_t_day_performance_facts.zhongjun_evidence_partition.high_amount_members_perf),
        )
        self.assertEqual(
            ("600519.SH",),
            tuple(x.stock_id for x in ch_a.t_day_challenge_facts.member_strength_and_turnover_observations),
        )
        self.assertEqual(5307, len(serialize_digest_preimage(out_gv1.artifact)))
        self.assertEqual(
            "292c2baedac3f241d07db6d12bc1d975a08dd0c865eb3fd9f50d55e485333a4a",
            out_gv1.artifact.content_digest,
        )

        # 2. End-to-end E2 engine run reproduces exact GV-2 (3,816 bytes & SHA-256)
        rc08a_complete_for_gv2 = _produce_valid_rc08a(
            leader_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            leader_stock="600001.SH",
            zhongjun_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            peak_rule="RULE-PEAK-V1",
        )
        out_gv2 = run_post_cycle_role_study(
            _make_e2_request(study_version="m10-e2-20261203-ML-2026-001-v1"),
            m01_port=InMemoryM01FactStore(),
            m12_history_port=InMemoryM12HistoryStore(),
            m12_artifact_port=InMemoryM12ArtifactStore(
                rc08a_map={
                    RC08A_REF: PinnedRC08aReadResult(
                        ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc08a_complete_for_gv2
                    )
                },
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out_gv2.artifact is not None
        self.assertEqual(3816, len(serialize_digest_preimage(out_gv2.artifact)))
        self.assertEqual(
            "e0394265a634d45e484349fb685b77aaa1ebcae8c1ea2189d350c74180f60bc5",
            out_gv2.artifact.content_digest,
        )

        # 3. Edge case: Leader + distinct Zhongjun + 3rd member in Scope
        #    Layer 2 excludes BOTH leader & zhongjun; Cat 3 excludes leader only (zhongjun may challenge leader)
        hist_3 = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                ArtifactStatus.COMPLETE, LIVE_VER, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
                (LiveScopeEntryView(ML_ID, True, SCOPE_VER, ("600001.SH", "600519.SH", "601318.SH")),),
            ),
            prior_role_snapshot=PinnedPriorRoleSnapshotReadResult(
                ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
                PRIOR_ANCHOR_BASIS_T_MINUS_1, False,
                PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
                (_make_formal_role("r-ldr", FormalRoleType.FORMAL_LEADER, "600001.SH"),),
                PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
                (_make_formal_role("r-zj", FormalRoleType.FORMAL_ZHONGJUN, "600519.SH"),),
                CandidateChannelStatus.COMPLETE, (),
            ),
        )
        m01_3 = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                (
                    _make_m01_stock("600001.SH", peak=5, peak_rule="RULE-PEAK-V1"),
                    _make_m01_stock("600519.SH", streak=2),
                    _make_m01_stock("601318.SH", streak=1),
                ),
            )
        )
        out_3 = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=()),
            m01_port=m01_3,
            m12_history_port=hist_3,
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        assert out_3.artifact is not None and out_3.artifact.channel_a_facts is not None
        ch_a_3 = out_3.artifact.channel_a_facts
        self.assertEqual(
            ("600519.SH",),
            tuple(x.stock_id for x in ch_a_3.anchor_t_day_performance_facts.zhongjun_evidence_partition.formal_zhongjun_anchor_perf),
        )
        self.assertEqual(
            ("601318.SH",),
            tuple(x.stock_id for x in ch_a_3.anchor_t_day_performance_facts.zhongjun_evidence_partition.high_amount_members_perf),
        )
        self.assertEqual(
            ("600519.SH", "601318.SH"),
            tuple(x.stock_id for x in ch_a_3.t_day_challenge_facts.member_strength_and_turnover_observations),
        )

        # 4. Edge case: Leader is sole member in Scope -> Layer 2 & Cat 3 member obs are empty (NOT_APPLICABLE)
        hist_solo = InMemoryM12HistoryStore(
            live_snapshot=PinnedLiveSnapshotReadResult(
                ArtifactStatus.COMPLETE, LIVE_VER, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
                (LiveScopeEntryView(ML_ID, True, SCOPE_VER, ("600001.SH",)),),
            ),
            prior_role_snapshot=PinnedPriorRoleSnapshotReadResult(
                ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
                PRIOR_ANCHOR_BASIS_T_MINUS_1, False,
                PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
                (_make_formal_role("r-ldr", FormalRoleType.FORMAL_LEADER, "600001.SH"),),
                PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (),
                CandidateChannelStatus.COMPLETE, (),
            ),
        )
        m01_solo = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                (_make_m01_stock("600001.SH", peak=5, peak_rule="RULE-PEAK-V1"),),
            )
        )
        out_solo = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=()),
            m01_port=m01_solo,
            m12_history_port=hist_solo,
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        assert out_solo.artifact is not None and out_solo.artifact.channel_a_facts is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_solo.artifact.artifact_status)
        self.assertEqual((), out_solo.artifact.channel_a_facts.anchor_t_day_performance_facts.zhongjun_evidence_partition.high_amount_members_perf)
        self.assertEqual(FactSectionState.NOT_APPLICABLE, out_solo.artifact.channel_a_facts.anchor_t_day_performance_facts.zhongjun_evidence_partition.high_amount_members_perf_state)
        self.assertEqual((), out_solo.artifact.channel_a_facts.t_day_challenge_facts.member_strength_and_turnover_observations)

    def test_reg_02_m01_read_status_unknown_and_partial_propagation(self) -> None:
        # All requested rows present and every per-stock m01_fact_status=COMPLETE,
        # but read_status is UNKNOWN or PARTIAL -> MUST propagate to affected slots & artifact!
        snap_pa1 = PinnedPriorRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
            PRIOR_ANCHOR_BASIS_T_MINUS_1, False,
            PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            (_make_formal_role("r-ldr", FormalRoleType.FORMAL_LEADER, "600001.SH"),),
            PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (),
            CandidateChannelStatus.COMPLETE, (),
        )
        snap_pa2 = PinnedPriorRoleSnapshotReadResult(
            ArtifactStatus.COMPLETE, ROLE_VER, ML_ID, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A,
            PRIOR_ANCHOR_BASIS_T_MINUS_1, False,
            PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (),
            PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR, (),
            CandidateChannelStatus.COMPLETE, (),
        )
        m03_art = InMemoryM12ArtifactStore(
            m03_map={
                ("m12:m03:20261203:600001.SH:v1", "600001.SH"): _make_m03_view("600001.SH", "m12:m03:20261203:600001.SH:v1"),
                ("m12:m03:20261203:600519.SH:v1", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:20261203:600519.SH:v1"),
            }
        )

        # (a) Row-complete, per-stock COMPLETE, read_status=UNKNOWN, peak rule frozen -> UNKNOWN / PUBLISHABLE_WITH_LIMITS
        m01_unk_complete_rows = M01ScopeRoleFactsReadResult(
            read_status=ArtifactStatus.UNKNOWN,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stock_facts=(
                _make_m01_stock("600001.SH", status=ArtifactStatus.COMPLETE, peak=5, peak_rule="RULE-PEAK-V1"),
                _make_m01_stock("600519.SH", status=ArtifactStatus.COMPLETE, streak=3),
            ),
        )
        out_unk = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=InMemoryM01FactStore(stock_facts_result=m01_unk_complete_rows),
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_pa1),
            m12_artifact_port=m03_art,
        )
        assert out_unk.artifact is not None and out_unk.artifact.channel_a_facts is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_unk.artifact.artifact_status)
        self.assertFalse(out_unk.artifact.has_coexisting_not_evaluable)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_unk.artifact.digest_publish_eligibility)
        self.assertIn(M10_M01_ROWS_MISSING_UNKNOWN, {d.code for d in out_unk.artifact.diagnostics})
        ch_unk = out_unk.artifact.channel_a_facts
        self.assertEqual(FactSectionState.UNKNOWN, ch_unk.anchor_t_day_performance_facts.leader_perf_state)
        self.assertEqual(FactSectionState.UNKNOWN, ch_unk.anchor_t_day_performance_facts.zhongjun_evidence_partition.high_amount_members_perf_state)
        self.assertEqual(FactSectionState.UNKNOWN, ch_unk.t_day_challenge_facts.height_surpass_facts.evaluation_state)
        self.assertEqual(FactSectionState.UNKNOWN, ch_unk.t_day_challenge_facts.challenge_section_state)
        self.assertEqual(ArtifactStatus.UNKNOWN, ch_unk.anchor_t_day_performance_facts.formal_leader_perf.m01_fact_status)  # type: ignore[union-attr]

        # (b) Row-complete, per-stock COMPLETE, read_status=UNKNOWN + peak rule TBD -> UNKNOWN / WITHHELD (coexisting NE)
        m01_unk_tbd = M01ScopeRoleFactsReadResult(
            read_status=ArtifactStatus.UNKNOWN,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stock_facts=(
                _make_m01_stock("600001.SH", status=ArtifactStatus.COMPLETE, peak=None, peak_rule=None),
                _make_m01_stock("600519.SH", status=ArtifactStatus.COMPLETE, streak=3),
            ),
        )
        out_unk_tbd = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=InMemoryM01FactStore(stock_facts_result=m01_unk_tbd),
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_pa1),
            m12_artifact_port=m03_art,
        )
        assert out_unk_tbd.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_unk_tbd.artifact.artifact_status)
        self.assertTrue(out_unk_tbd.artifact.has_coexisting_not_evaluable)
        self.assertEqual(PublishEligibility.WITHHELD, out_unk_tbd.artifact.digest_publish_eligibility)

        # (c) Row-complete, per-stock COMPLETE, read_status=PARTIAL -> PARTIAL / PUBLISHABLE_WITH_LIMITS (NEVER COMPLETE!)
        m01_partial_complete_rows = M01ScopeRoleFactsReadResult(
            read_status=ArtifactStatus.PARTIAL,
            trade_date=DAY,
            read_semantics=READ_SEMANTICS_PHASE1A,
            stock_facts=(
                _make_m01_stock("600001.SH", status=ArtifactStatus.COMPLETE, peak=5, peak_rule="RULE-PEAK-V1"),
                _make_m01_stock("600519.SH", status=ArtifactStatus.COMPLETE, streak=3),
            ),
        )
        out_part = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=InMemoryM01FactStore(stock_facts_result=m01_partial_complete_rows),
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_pa1),
            m12_artifact_port=m03_art,
        )
        assert out_part.artifact is not None and out_part.artifact.channel_a_facts is not None
        self.assertEqual(ArtifactStatus.PARTIAL, out_part.artifact.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_part.artifact.digest_publish_eligibility)
        ch_part = out_part.artifact.channel_a_facts
        self.assertEqual(FactSectionState.PARTIAL, ch_part.anchor_t_day_performance_facts.leader_perf_state)
        self.assertEqual(FactSectionState.PARTIAL, ch_part.anchor_t_day_performance_facts.zhongjun_evidence_partition.high_amount_members_perf_state)
        self.assertEqual(FactSectionState.PARTIAL, ch_part.t_day_challenge_facts.height_surpass_facts.evaluation_state)
        self.assertEqual(FactSectionState.PARTIAL, ch_part.t_day_challenge_facts.challenge_section_state)

        # (d) PA2 (no anchors) + read_status=UNKNOWN / PARTIAL -> still UNKNOWN / PARTIAL (never COMPLETE)
        out_pa2_unk = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=()),
            m01_port=InMemoryM01FactStore(stock_facts_result=m01_unk_complete_rows),
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_pa2),
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        assert out_pa2_unk.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_pa2_unk.artifact.artifact_status)

        out_pa2_part = run_pre_cycle_role_facts(
            _make_e1_request(m03_stock_bindings=()),
            m01_port=InMemoryM01FactStore(stock_facts_result=m01_partial_complete_rows),
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_pa2),
            m12_artifact_port=InMemoryM12ArtifactStore(),
        )
        assert out_pa2_part.artifact is not None
        self.assertEqual(ArtifactStatus.PARTIAL, out_pa2_part.artifact.artifact_status)

    def test_reg_03_role_snapshot_unknown_cannot_promote_present_or_legally_no_anchor(self) -> None:
        m01_ok = InMemoryM01FactStore(
            stock_facts_result=M01ScopeRoleFactsReadResult(
                ArtifactStatus.COMPLETE, DAY, READ_SEMANTICS_PHASE1A,
                (
                    _make_m01_stock("600001.SH", peak=5, peak_rule="RULE-PEAK-V1"),
                    _make_m01_stock("600519.SH", streak=3),
                ),
            )
        )
        art_ok = InMemoryM12ArtifactStore(
            m03_map={
                ("m12:m03:20261203:600001.SH:v1", "600001.SH"): _make_m03_view("600001.SH", "m12:m03:20261203:600001.SH:v1"),
                ("m12:m03:20261203:600519.SH:v1", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:20261203:600519.SH:v1"),
            }
        )

        # (a) read_status=UNKNOWN carrying PRESENT leader + LEGALLY_NO_FORMAL_ANCHOR zhongjun
        snap_unk_present = PinnedPriorRoleSnapshotReadResult(
            read_status=ArtifactStatus.UNKNOWN,
            role_snapshot_version=ROLE_VER,
            mainline_id=ML_ID,
            trade_date=DAY,
            cutoff_at=CUTOFF_LIVE,
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
            contains_same_day_t_cmd_changes=False,
            leader_anchor_state=PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT,
            prior_formal_leaders=(_make_formal_role("r-unverified", FormalRoleType.FORMAL_LEADER, "600001.SH"),),
            zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            prior_formal_zhongjuns=(),
            candidate_channel_status=CandidateChannelStatus.COMPLETE,
            unconfirmed_candidates=(),
        )
        out_a = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=m01_ok,
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_unk_present),
            m12_artifact_port=art_ok,
        )
        assert out_a.artifact is not None and out_a.artifact.channel_a_facts is not None
        anchors_a = out_a.artifact.channel_a_facts.prior_formal_role_anchors
        self.assertEqual(PriorRoleAnchorState.IDENTITY_UNKNOWN, anchors_a.leader_anchor_state)
        self.assertIsNone(anchors_a.formal_leader)
        self.assertEqual(PriorRoleAnchorState.IDENTITY_UNKNOWN, anchors_a.zhongjun_anchor_state)
        self.assertEqual((), anchors_a.formal_zhongjuns)
        self.assertEqual(PriorAnchorAggregateState.PA3_IDENTITY_UNKNOWN, anchors_a.anchor_aggregate_state)
        self.assertEqual(FactSectionState.UNKNOWN, out_a.artifact.channel_a_facts.t_day_challenge_facts.height_surpass_facts.evaluation_state)
        self.assertEqual(ArtifactStatus.UNKNOWN, out_a.artifact.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_a.artifact.digest_publish_eligibility)
        self.assertIn(M10_PRIOR_IDENTITY_UNKNOWN, {d.code for d in out_a.artifact.diagnostics})
        self.assertEqual((), check_m10_invariants(out_a.artifact))

        # (b) read_status=UNKNOWN carrying LEGALLY_NO_FORMAL_ANCHOR on both sides -> NEVER COMPLETE!
        snap_unk_legally_none = replace(
            snap_unk_present,
            leader_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
            prior_formal_leaders=(),
            zhongjun_anchor_state=PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR,
        )
        out_b = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=m01_ok,
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_unk_legally_none),
            m12_artifact_port=art_ok,
        )
        assert out_b.artifact is not None and out_b.artifact.channel_a_facts is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_b.artifact.artifact_status)
        self.assertEqual(PriorRoleAnchorState.IDENTITY_UNKNOWN, out_b.artifact.channel_a_facts.prior_formal_role_anchors.leader_anchor_state)
        self.assertEqual(PriorRoleAnchorState.IDENTITY_UNKNOWN, out_b.artifact.channel_a_facts.prior_formal_role_anchors.zhongjun_anchor_state)

        # (c) read_status=UNKNOWN + coexisting M03 NOT_EVALUABLE -> UNKNOWN / WITHHELD
        art_ne = InMemoryM12ArtifactStore(
            m03_map={
                ("m12:m03:20261203:600001.SH:v1", "600001.SH"): _make_m03_view("600001.SH", "m12:m03:20261203:600001.SH:v1", status=ArtifactStatus.NOT_EVALUABLE),
                ("m12:m03:20261203:600519.SH:v1", "600519.SH"): _make_m03_view("600519.SH", "m12:m03:20261203:600519.SH:v1", status=ArtifactStatus.COMPLETE),
            }
        )
        out_c = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=m01_ok,
            m12_history_port=InMemoryM12HistoryStore(prior_role_snapshot=snap_unk_present),
            m12_artifact_port=art_ne,
        )
        assert out_c.artifact is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, out_c.artifact.artifact_status)
        self.assertTrue(out_c.artifact.has_coexisting_not_evaluable)
        self.assertEqual(PublishEligibility.WITHHELD, out_c.artifact.digest_publish_eligibility)

    def test_reg_04_05_bridge_m03_audit_explicit_context_no_fallback_and_unsaved_pin_guard(self) -> None:
        valid_audit = M03FrameworkAuditRecord(
            analysis_date=DAY,
            cutoff_at_raw=CUTOFF_E1.isoformat(),
            object_id="000001.SZ",
            object_type=M03ObjectType.EQUITY,
            exchange="SZSE",
            run_id="m03-audit-01",
            contract_version="0.1.6",
            composite_status=M03CompositeStatus.BLOCKED,
            publish_eligibility=M03PublishEligibility.WITHHELD,
            result_usage=M03ResultUsage.AUDIT_RECORD_ONLY,
            failure_code="BLOCKED_SOURCE_PERMISSION",
            diagnostics=(),
        )
        valid_out = M03ObjectRunOutput(
            object_id="000001.SZ",
            result=None,
            audit_record=valid_audit,
            save_status=SaveStatus.NOT_ATTEMPTED,
            pinned_version_ref=None,
        )
        view = project_m03_output_to_m10_view(
            valid_out,
            pinned_version_ref=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            context_trade_date=DAY,
            context_cutoff_at=datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc),  # equivalent UTC
        )
        self.assertEqual("000001.SZ", view.stock_id)
        self.assertEqual("SZSE", view.exchange)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, view.save_status)
        self.assertIsNone(view.pinned_version_ref)
        self.assertTrue(view.blocked_source_permission)

        # Fabricated pinned_version_ref when save_status=NOT_ATTEMPTED -> fail-closed ValueError
        with self.assertRaises(ValueError):
            project_m03_output_to_m10_view(
                valid_out,
                pinned_version_ref="m12:m03:fake:v1",
                save_status=SaveStatus.NOT_ATTEMPTED,
                context_trade_date=DAY,
                context_cutoff_at=CUTOFF_E1,
            )
        # SAVED without pinned_version_ref -> fail-closed ValueError
        with self.assertRaises(ValueError):
            project_m03_output_to_m10_view(
                valid_out,
                pinned_version_ref=None,
                save_status=SaveStatus.SAVED,
                context_trade_date=DAY,
                context_cutoff_at=CUTOFF_E1,
            )
        # Missing/mismatched/naive audit fields -> ZERO fallback substitution, fail-closed ValueError
        for bad_audit in [
            replace(valid_audit, analysis_date=None),
            replace(valid_audit, analysis_date=PREV_DAY),
            replace(valid_audit, cutoff_at_raw=None),
            replace(valid_audit, cutoff_at_raw="2026-12-03T16:30:00"),  # naive
            replace(valid_audit, cutoff_at_raw=CUTOFF_E2.isoformat()),  # mismatched UTC
            replace(valid_audit, object_id=None),
            replace(valid_audit, exchange=None),
        ]:
            bad_out = M03ObjectRunOutput(
                object_id="000001.SZ",
                result=None,
                audit_record=bad_audit,
                save_status=SaveStatus.NOT_ATTEMPTED,
                pinned_version_ref=None,
            )
            with self.assertRaises(ValueError):
                project_m03_output_to_m10_view(
                    bad_out,
                    pinned_version_ref=None,
                    save_status=SaveStatus.NOT_ATTEMPTED,
                    context_trade_date=DAY,
                    context_cutoff_at=CUTOFF_E1,
                )
        # Naive context_cutoff_at -> fail-closed ValueError
        with self.assertRaises(ValueError):
            project_m03_output_to_m10_view(
                valid_out,
                pinned_version_ref=None,
                save_status=SaveStatus.NOT_ATTEMPTED,
                context_trade_date=DAY,
                context_cutoff_at=datetime(2026, 12, 3, 16, 30, 0),
            )

    def test_reg_06_eligibility_combination_guards_and_rc08a_cross_check(self) -> None:
        rc_ok = _produce_valid_rc08a()
        rc_unk = _produce_valid_rc08a(leader_state=PriorRoleAnchorState.IDENTITY_UNKNOWN)
        rc_ne = _produce_valid_rc08a(peak_rule=None)
        rc_part = _produce_valid_rc08a(volume_ratio=None)
        m01 = InMemoryM01FactStore()
        hist = InMemoryM12HistoryStore()

        # 1. RC-08a inner vs outer publish_eligibility mismatch -> BLOCKED (U3)
        rc_inner_withheld = replace(rc_ok, publish_eligibility=PublishEligibility.WITHHELD)
        rc_inner_not_pub = replace(rc_ok, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        for bad_rc_read in [
            # Outer PUBLISHABLE vs inner WITHHELD / NOT_PUBLISHED
            PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_inner_withheld),
            PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_inner_not_pub),
            # Outer PUBLISHABLE_WITH_LIMITS vs inner COMPLETE+PUBLISHABLE
            PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE_WITH_LIMITS, RC08A_REF, rc_ok),
            # Contradictory combos: UNKNOWN+PUBLISHABLE, NOT_EVALUABLE+PUBLISHABLE, PARTIAL+PUBLISHABLE, None status
            PinnedRC08aReadResult(
                ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF,
                replace(rc_unk, digest_publish_eligibility=PublishEligibility.PUBLISHABLE, publish_eligibility=PublishEligibility.PUBLISHABLE),
            ),
            PinnedRC08aReadResult(
                ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF,
                replace(rc_ne, digest_publish_eligibility=PublishEligibility.PUBLISHABLE, publish_eligibility=PublishEligibility.PUBLISHABLE),
            ),
            PinnedRC08aReadResult(
                ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF,
                replace(rc_part, digest_publish_eligibility=PublishEligibility.PUBLISHABLE, publish_eligibility=PublishEligibility.PUBLISHABLE),
            ),
            PinnedRC08aReadResult(
                ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.WITHHELD, RC08A_REF,
                replace(rc_ok, artifact_status=None),  # type: ignore[arg-type]
            ),
            PinnedRC08aReadResult(
                ArtifactStatus.COMPLETE, SaveStatus.SAVED, None, RC08A_REF, rc_ok,  # type: ignore[arg-type]
            ),
        ]:
            out = run_post_cycle_role_study(
                _make_e2_request(),
                m01_port=m01,
                m12_history_port=hist,
                m12_artifact_port=InMemoryM12ArtifactStore(
                    rc08a_map={RC08A_REF: bad_rc_read},
                    m09_map={M09_E1_REF: _make_m09_view()},
                ),
            )
            assert out.artifact is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.artifact.artifact_status)
            self.assertIn(M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED, {d.code for d in out.artifact.diagnostics})

        # 2. M09 E1 contradictory combos & None status (must NEVER silently fall into U5 NOT_EVALUABLE!)
        for bad_m09 in [
            _make_m09_view(status=ArtifactStatus.UNKNOWN, pub=PublishEligibility.PUBLISHABLE, has_coexisting_ne=False),
            _make_m09_view(status=ArtifactStatus.UNKNOWN, pub=PublishEligibility.PUBLISHABLE_WITH_LIMITS, has_coexisting_ne=True),
            _make_m09_view(status=ArtifactStatus.UNKNOWN, pub=PublishEligibility.WITHHELD, has_coexisting_ne=False),
            _make_m09_view(status=ArtifactStatus.NOT_EVALUABLE, pub=PublishEligibility.PUBLISHABLE, has_coexisting_ne=True),
            _make_m09_view(status=ArtifactStatus.NOT_EVALUABLE, pub=PublishEligibility.PUBLISHABLE_WITH_LIMITS, has_coexisting_ne=True),
            _make_m09_view(status=ArtifactStatus.PARTIAL, pub=PublishEligibility.PUBLISHABLE, has_coexisting_ne=False),
            _make_m09_view(status=ArtifactStatus.COMPLETE, pub=PublishEligibility.PUBLISHABLE_WITH_LIMITS, has_coexisting_ne=False),
            _make_m09_view(status=None, pub=PublishEligibility.WITHHELD, has_coexisting_ne=False),  # type: ignore[arg-type]
            _make_m09_view(status=ArtifactStatus.COMPLETE, pub=None, has_coexisting_ne=False),  # type: ignore[arg-type]
        ]:
            out = run_post_cycle_role_study(
                _make_e2_request(),
                m01_port=m01,
                m12_history_port=hist,
                m12_artifact_port=InMemoryM12ArtifactStore(
                    rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_ok)},
                    m09_map={M09_E1_REF: bad_m09},
                ),
            )
            assert out.artifact is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.artifact.artifact_status)
            self.assertIn(M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED, {d.code for d in out.artifact.diagnostics})

        # 3. Contradictory M03 status/eligibility rejected as BLOCKED (M10_M03_BINDING_OR_UNPINNED_BLOCKED)
        bad_m03_unk_pub = PinnedM03ReadResult(
            read_status=ArtifactStatus.COMPLETE,
            result=replace(
                _make_m03_view("600001.SH", "m12:m03:bad", status=ArtifactStatus.UNKNOWN).result,  # type: ignore[arg-type]
                publish_eligibility=PublishEligibility.PUBLISHABLE,
            ),
        )
        out_bad_m03 = run_post_cycle_role_study(
            _make_e2_request(supplementary_m03_bindings=(M03StockBinding("600001.SH", "m12:m03:bad"),)),
            m01_port=m01,
            m12_history_port=hist,
            m12_artifact_port=InMemoryM12ArtifactStore(
                m03_map={("m12:m03:bad", "600001.SH"): bad_m03_unk_pub},
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_ok)},
                m09_map={M09_E1_REF: _make_m09_view()},
            ),
        )
        assert out_bad_m03.artifact is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_bad_m03.artifact.artifact_status)
        self.assertIn(M10_M03_BINDING_OR_UNPINNED_BLOCKED, {d.code for d in out_bad_m03.artifact.diagnostics})

        # 4. Invariants guard rejects contradictory artifact status/eligibility directly
        for bad_inv_art in [
            replace(rc_unk, digest_publish_eligibility=PublishEligibility.PUBLISHABLE),
            replace(rc_ne, digest_publish_eligibility=PublishEligibility.PUBLISHABLE),
            replace(rc_ok, digest_publish_eligibility=PublishEligibility.WITHHELD),
            replace(rc_part, digest_publish_eligibility=PublishEligibility.PUBLISHABLE),
            replace(rc_ok, artifact_status=None),  # type: ignore[arg-type]
        ]:
            self.assertTrue(len(check_m10_invariants(bad_inv_art)) >= 1)

    def test_reg_07_e2_supp_m03_unknown_ne_partial_and_rule_slot_validation(self) -> None:
        rc_ok = _produce_valid_rc08a()
        l_ok = ExplicitLeaderRulePolicy(
            status_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT: LeaderFourState.PRIOR_LEADER_STILL_VALID},
        )
        z_ok = ExplicitZhongjunRulePolicy(
            status_by_anchor={PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ArtifactStatus.COMPLETE},
            state_by_anchor={PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR: ZhongjunContinuityState.NO_PRIOR_ZHONGJUN_LEGALLY},
        )

        # (a) E2 supplementary M03 UNKNOWN / NOT_EVALUABLE / PARTIAL does NOT alter B3 final status
        for supp_status, supp_pub in [
            (ArtifactStatus.UNKNOWN, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            (ArtifactStatus.UNKNOWN, PublishEligibility.WITHHELD),
            (ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD),
            (ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
        ]:
            supp_view = PinnedM03ReadResult(
                read_status=ArtifactStatus.COMPLETE,
                result=replace(
                    _make_m03_view("600001.SH", "m12:m03:supp", status=supp_status).result,  # type: ignore[arg-type]
                    publish_eligibility=supp_pub,
                ),
            )
            art_store = InMemoryM12ArtifactStore(
                m03_map={("m12:m03:supp", "600001.SH"): supp_view},
                rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_ok)},
                m09_map={M09_E1_REF: _make_m09_view()},
            )
            out_comp = run_post_cycle_role_study(
                _make_e2_request(supplementary_m03_bindings=(M03StockBinding("600001.SH", "m12:m03:supp"),)),
                m01_port=InMemoryM01FactStore(),
                m12_history_port=InMemoryM12HistoryStore(),
                m12_artifact_port=art_store,
                leader_rule_slot=l_ok,
                zhongjun_rule_slot=z_ok,
            )
            assert out_comp.artifact is not None and out_comp.artifact.factual_evidence_layer is not None
            self.assertEqual(ArtifactStatus.COMPLETE, out_comp.artifact.artifact_status)
            self.assertEqual(PublishEligibility.PUBLISHABLE, out_comp.artifact.digest_publish_eligibility)
            self.assertEqual(("m12:m03:supp",), out_comp.artifact.factual_evidence_layer.supplementary_m03_refs)

            # With default unfrozen rules -> remains NOT_EVALUABLE / WITHHELD
            out_tbd = run_post_cycle_role_study(
                _make_e2_request(supplementary_m03_bindings=(M03StockBinding("600001.SH", "m12:m03:supp"),)),
                m01_port=InMemoryM01FactStore(),
                m12_history_port=InMemoryM12HistoryStore(),
                m12_artifact_port=art_store,
            )
            assert out_tbd.artifact is not None
            self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_tbd.artifact.artifact_status)

        # (b) Rule-slot output validation wired & fail-closed before proposal gating
        base_art_store = InMemoryM12ArtifactStore(
            rc08a_map={RC08A_REF: PinnedRC08aReadResult(ArtifactStatus.COMPLETE, SaveStatus.SAVED, PublishEligibility.PUBLISHABLE, RC08A_REF, rc_ok)},
            m09_map={M09_E1_REF: _make_m09_view()},
        )

        class _BadShapeLeaderSlot:
            def evaluate_leader_study(self, **_kwargs):
                return ("not_a_study",)

        class _CrashingLeaderSlot:
            def evaluate_leader_study(self, **_kwargs):
                raise RuntimeError("rule slot crash")

        class _BadS4WithReplacementSlot:
            def evaluate_leader_study(self, *, leader_anchor_state, factual_evidence, **_kwargs):
                return (
                    LeaderFourStateStudy(
                        study_status=ArtifactStatus.UNKNOWN,
                        single_role_anchor_state=leader_anchor_state,
                        leader_four_state=LeaderFourState.INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY,
                        prior_leader_stock_id=factual_evidence.prior_formal_leader_stock_id,
                        replacement_candidate_stock_ids=("600519.SH",),  # Forbidden on S4!
                        bound_to_m09_sentiment_axis=False,
                    ),
                    (),
                    (),
                )

        class _CrossMainlineProposalLeaderSlot:
            def evaluate_leader_study(self, *, study_version, leader_anchor_state, factual_evidence, **_kwargs):
                return (
                    LeaderFourStateStudy(
                        study_status=ArtifactStatus.COMPLETE,
                        single_role_anchor_state=leader_anchor_state,
                        leader_four_state=LeaderFourState.PRIOR_LEADER_STILL_VALID,
                        prior_leader_stock_id=factual_evidence.prior_formal_leader_stock_id,
                        bound_to_m09_sentiment_axis=False,
                    ),
                    (
                        RoleCandidateProposal(
                            proposal_id=build_proposal_id(
                                study_version=study_version,
                                proposal_kind=RoleCandidateProposalKind.POSITION_CHALLENGER_CANDIDATE,
                                target_role_type=FormalRoleType.FORMAL_LEADER,
                                stock_id="600519.SH",
                            ),
                            proposal_kind=RoleCandidateProposalKind.POSITION_CHALLENGER_CANDIDATE,
                            mainline_id="ML-OTHER-999",  # Cross-mainline AP-R17b violation!
                            stock_id="600519.SH",
                            target_role_type=FormalRoleType.FORMAL_LEADER,
                            evidence_refs=("ev:1",),
                            rationale_code="CHALLENGER",
                        ),
                    ),
                    (),
                )

        class _BadZhongjunStateSlot:
            def evaluate_zhongjun_study(self, *, zhongjun_anchor_state, factual_evidence, **_kwargs):
                return (
                    ZhongjunContinuityStudy(
                        study_status=ArtifactStatus.COMPLETE,
                        single_role_anchor_state=zhongjun_anchor_state,
                        # Contradicts LEGALLY_NO_FORMAL_ANCHOR!
                        continuity_state=ZhongjunContinuityState.PRIOR_ZHONGJUN_STILL_VALID,
                        prior_zhongjun_stock_ids=factual_evidence.prior_formal_zhongjun_stock_ids,
                        dual_role_stock_ids=(),
                        high_amount_members_not_zhongjun_verified=True,
                    ),
                    (),
                    (),
                )

        # Bad shape, S4 fabricated replacement, cross-mainline proposal (even with zhongjun_rule_slot=None!)
        for bad_l_slot, z_slot, expected_code in [
            (_BadShapeLeaderSlot(), z_ok, M10_INVARIANT_VIOLATION),
            (_CrashingLeaderSlot(), z_ok, M10_INTERNAL_ENGINE_FAILED),
            (_BadS4WithReplacementSlot(), z_ok, M10_INVARIANT_VIOLATION),
            (_CrossMainlineProposalLeaderSlot(), None, M10_INVARIANT_VIOLATION),
            (l_ok, _BadZhongjunStateSlot(), M10_INVARIANT_VIOLATION),
        ]:
            out_bad = run_post_cycle_role_study(
                _make_e2_request(),
                m01_port=InMemoryM01FactStore(),
                m12_history_port=InMemoryM12HistoryStore(),
                m12_artifact_port=base_art_store,
                leader_rule_slot=bad_l_slot,  # type: ignore[arg-type]
                zhongjun_rule_slot=z_slot,  # type: ignore[arg-type]
            )
            assert out_bad.artifact is not None
            self.assertEqual(ArtifactStatus.FAILED, out_bad.artifact.artifact_status)
            self.assertEqual(PublishEligibility.WITHHELD, out_bad.artifact.digest_publish_eligibility)
            self.assertIsNone(out_bad.artifact.research_judgment_layer)
            self.assertIn(expected_code, {d.code for d in out_bad.artifact.diagnostics})

    def test_reg_08_p2_combined_fault_literal_priority(self) -> None:
        # Contract §3.1 P2 literal priority over P3:
        # When calendar returns BLOCKED / UNKNOWN / is_open=False (P3a) AND live_snapshot read
        # fails/raises (P2), P2 FAILED wins on both E1 and E2.
        art = InMemoryM12ArtifactStore()
        cal_p3_variants = [
            CalendarDayView(ArtifactStatus.BLOCKED, "SSE", DAY, is_open=None),
            CalendarDayView(ArtifactStatus.UNKNOWN, "SSE", DAY, is_open=None),
            CalendarDayView(ArtifactStatus.COMPLETE, "SSE", DAY, is_open=False),
        ]
        live_p2_fail_stores = [
            InMemoryM12HistoryStore(live_exc=RuntimeError("m12 live timeout")),
            InMemoryM12HistoryStore(
                live_snapshot=PinnedLiveSnapshotReadResult(
                    ArtifactStatus.FAILED, LIVE_VER, DAY, CUTOFF_LIVE, READ_SEMANTICS_PHASE1A, ()
                )
            ),
        ]
        for cal_v in cal_p3_variants:
            for hist_fail in live_p2_fail_stores:
                out_e1 = run_pre_cycle_role_facts(
                    _make_e1_request(),
                    m01_port=InMemoryM01FactStore(calendar_view=cal_v),
                    m12_history_port=hist_fail,
                    m12_artifact_port=art,
                )
                self.assertIsNone(out_e1.artifact)
                self.assertEqual(ArtifactStatus.FAILED, out_e1.job_status)
                self.assertEqual(PublishEligibility.WITHHELD, out_e1.publish_eligibility)
                self.assertIn(M10_LIVE_SNAPSHOT_READ_FAILED, {d.code for d in out_e1.handover_diagnostics})

                out_e2 = run_post_cycle_role_study(
                    _make_e2_request(),
                    m01_port=InMemoryM01FactStore(calendar_view=cal_v),
                    m12_history_port=hist_fail,
                    m12_artifact_port=art,
                )
                self.assertIsNone(out_e2.artifact)
                self.assertEqual(ArtifactStatus.FAILED, out_e2.job_status)
                self.assertIn(M10_LIVE_SNAPSHOT_READ_FAILED, {d.code for d in out_e2.handover_diagnostics})

        # Contrast: closed market (P3a) + live_snapshot BLOCKED (NOT FAILED) -> P3a M10_MARKET_CLOSED wins (P3b not entered!)
        out_closed_live_blk = run_pre_cycle_role_facts(
            _make_e1_request(),
            m01_port=InMemoryM01FactStore(calendar_view=CalendarDayView(ArtifactStatus.COMPLETE, "SSE", DAY, is_open=False)),
            m12_history_port=InMemoryM12HistoryStore(
                live_snapshot=PinnedLiveSnapshotReadResult(
                    ArtifactStatus.BLOCKED, LIVE_VER, DAY, None, READ_SEMANTICS_PHASE1A, ()
                )
            ),
            m12_artifact_port=art,
        )
        assert out_closed_live_blk.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_closed_live_blk.artifact.artifact_status)
        self.assertIn(M10_MARKET_CLOSED, {d.code for d in out_closed_live_blk.artifact.diagnostics})


if __name__ == "__main__":
    unittest.main()
