"""Pure-function unit acceptance tests for M08 Contract v0.1.1 (U-M08-01 .. U-M08-13).

Strictly zero mocks, zero stubs, zero fake port doubles:
all tests pass pure immutable typed dataclasses into deterministic M08 pure functions.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone, tzinfo
import itertools
import unittest

from core.contracts.m01 import Diagnostic
from tests.unit.snapshot_fixtures import snapshot_view
from core.contracts.m05 import (
    AggregationEvidence,
    ArtifactStatus,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    LivePresenceStatus,
    MemberIdentityDiagnostic,
    PublishEligibility,
    RawHotspotRef,
    SaveStatus,
)
from core.contracts.m08 import (
    BELIEF_PROXY_USAGE_MODE,
    DIGEST_SCHEMA_VERSION,
    M08_OPEN_ITEMS,
    READ_SEMANTICS_PHASE1A,
    RULE_VERSION_DEFAULT,
    AdjudicationDisposition,
    AdjudicationHandoverReceipt,
    CandidateEvalBinding,
    CandidateScopeSnapshot,
    CounterEvidenceSufficiency,
    EffectiveMarketState,
    IsolatedDiagnosticsRef,
    LineClassification,
    LogicLevel,
    LogicState,
    M06LogicResultView,
    M07MarketResultView,
    M08PureInputBundle,
    MainlineAdjudicationRequest,
    MainlineDecision,
    MarketEvidenceRef,
    MatrixRowId,
    OneDayTourDecision,
    PinnedM05ReadResult,
    PinnedM06ReadResult,
    PinnedM07ReadResult,
    RecommendationAction,
    ReviewQueueProposal,
    ScopeCoverageState,
)
from engines.decision_engine.m08_mainline_adjudication import (
    VALID_M06_TRIPLETS,
    adjudicate_matrix_cell,
    aggregate_batch_status,
    apply_adjudication_handover_receipt,
    canonical_digest_preimage,
    compute_content_digest,
    derive_adjudication_version,
    evaluate_mainline_adjudication_from_inputs,
    verify_m08_digest,
)


TZ_SHANGHAI = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
DAY_PREV = date(2026, 12, 2)
CUTOFF_M05 = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_M06 = datetime(2026, 12, 3, 16, 10, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_M07 = datetime(2026, 12, 3, 16, 15, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_M08_SH = datetime(2026, 12, 3, 16, 30, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_M08_UTC = datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc)
M05_SET_VER = "m05-20261203-v1"
M05_PIN_REF = "m12:m05:20261203:v1"
PURPOSE = "M08_MAINLINE_ADJUDICATION"

GOLDEN_BYTES = 7073
GOLDEN_SHA256 = "5becc89f24aff429cd86bf927012c5c92e35524f81f0a533ab8e14fed11488b6"


class _NullOffsetTz(tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NULL_OFFSET"


def _make_cluster(
    rep: str,
    members: tuple[str, ...] | None = None,
    *,
    identity: IdentityClassification = IdentityClassification.FIRST_TIME,
    resolved_mainline_id: str | None = None,
    member_diags: tuple[MemberIdentityDiagnostic, ...] = (),
) -> CandidateCluster:
    m_tuple = members if members is not None else (rep,)
    dispatch_map = {
        IdentityClassification.FIRST_TIME: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.HISTORICAL_RESTART: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.LIVE_EXISTING: DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
        IdentityClassification.BLOCKED: DownstreamDispatchEligibility.STOPPED_BLOCKED,
    }
    return CandidateCluster(
        representative_root_id=rep,
        member_root_ids=m_tuple,
        aggregation_evidence=AggregationEvidence(
            raw_hotspot_refs=(
                RawHotspotRef(
                    raw_subject_key=rep,
                    source="official_hotspot_rank",
                    batch_id="hot-20261203-01",
                    verified_l1_root_id=rep,
                    root_mapping_path=(rep,),
                    mapping_paths=((rep,),),
                ),
            ),
        ),
        identity_classification=identity,
        resolved_mainline_id=resolved_mainline_id,
        downstream_dispatch_eligibility=dispatch_map[identity],
        member_identity_diagnostics=member_diags,
    )


def _make_corrupted_cluster(
    *,
    rep: str | None,
    members: tuple[str, ...],
    identity: IdentityClassification | object,
    resolved_mainline_id: str | None,
    dispatch: DownstreamDispatchEligibility | object,
) -> CandidateCluster:
    """Construct a bypassed/corrupted CandidateCluster mimicking invalid storage payload."""

    obj = object.__new__(CandidateCluster)
    object.__setattr__(obj, "representative_root_id", rep)
    object.__setattr__(obj, "member_root_ids", members)
    object.__setattr__(
        obj,
        "aggregation_evidence",
        AggregationEvidence(raw_hotspot_refs=()),
    )
    object.__setattr__(obj, "identity_classification", identity)
    object.__setattr__(obj, "resolved_mainline_id", resolved_mainline_id)
    object.__setattr__(obj, "downstream_dispatch_eligibility", dispatch)
    object.__setattr__(obj, "member_identity_diagnostics", ())
    return obj


def _make_m05_set(
    candidates: tuple[CandidateCluster, ...],
    *,
    trade_date: date = DAY,
    cutoff_at: datetime = CUTOFF_M05,
    artifact_status: ArtifactStatus = ArtifactStatus.COMPLETE,
    digest_publish: PublishEligibility | None = None,
    publish: PublishEligibility | None = None,
    candidate_set_version: str = M05_SET_VER,
    diagnostics: tuple[Diagnostic, ...] = (),
) -> FixedCandidateSet:
    if digest_publish is None:
        if artifact_status is ArtifactStatus.COMPLETE:
            digest_publish = PublishEligibility.PUBLISHABLE
        elif artifact_status is ArtifactStatus.PARTIAL:
            digest_publish = PublishEligibility.PUBLISHABLE_WITH_LIMITS
        else:
            digest_publish = PublishEligibility.WITHHELD
    eff_publish = publish if publish is not None else digest_publish
    return FixedCandidateSet(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id="m05-run-01",
        rule_version="M05-v0.1",
        candidate_set_version=candidate_set_version,
        parent_candidate_set_version=None,
        hotspot_batch_id="hot-20261203-01",
        directory_view=snapshot_view(),
        read_semantics=READ_SEMANTICS_PHASE1A,
        artifact_status=artifact_status,
        digest_publish_eligibility=digest_publish,
        publish_eligibility=eff_publish,
        candidates=candidates,
        unmapped_hotspots=(),
        content_digest="0" * 64,
        diagnostics=diagnostics,
    )


def _make_m05_read(
    candidate_set: FixedCandidateSet | None,
    *,
    read_status: ArtifactStatus = ArtifactStatus.COMPLETE,
    save_status: SaveStatus = SaveStatus.SAVED,
    pinned_version_ref: str | None = M05_PIN_REF,
    diagnostics: tuple[Diagnostic, ...] = (),
) -> PinnedM05ReadResult:
    return PinnedM05ReadResult(
        read_status=read_status,
        save_status=save_status,
        pinned_version_ref=pinned_version_ref,
        candidate_set=candidate_set,
        diagnostics=diagnostics,
    )


def _make_m06_view(
    rep: str,
    members: tuple[str, ...] | None = None,
    *,
    pinned_ref: str | None = None,
    identity: IdentityClassification = IdentityClassification.FIRST_TIME,
    mainline_id: str | None = None,
    logic_state: LogicState | None = LogicState.TRUE,
    logic_level: LogicLevel | None = LogicLevel.STRONG,
    line_classification: LineClassification | None = LineClassification.FAST_LINE,
    logic_type: str | None = "UNKNOWN",
    supporting_refs: tuple[str, ...] | None = None,
    counter_refs: tuple[str, ...] | None = None,
    counter_sufficiency: CounterEvidenceSufficiency | None = None,
    artifact_status: ArtifactStatus | None = None,
    publish_eligibility: PublishEligibility | None = None,
    save_status: SaveStatus = SaveStatus.SAVED,
    trade_date: date = DAY,
    eval_end_date: date = DAY,
    cutoff_at: datetime = CUTOFF_M06,
    read_semantics: str = READ_SEMANTICS_PHASE1A,
    scope_source_type: str = "M05_CANDIDATE",
    m05_candidate_set_version: str | None = M05_SET_VER,
    timeline_ref: str | None = None,
    qualitative_refs: tuple[str, ...] | None = None,
    m04_pinned_refs: tuple[str, ...] = ("m12:m04:20261203:t1:v1",),
    diagnostics: tuple[Diagnostic, ...] = (),
) -> M06LogicResultView:
    m_tuple = members if members is not None else (rep,)
    ref = pinned_ref if pinned_ref is not None else f"m12:m06:20261203:root{rep}:v1"
    if supporting_refs is None:
        supporting_refs = (
            (f"m04:ev:20261203:{rep.zfill(3)}",)
            if logic_state is LogicState.TRUE
            else ()
        )
    if counter_refs is None:
        counter_refs = (
            (f"m04:counter:20261203:{rep.zfill(3)}",)
            if logic_state is LogicState.FALSE
            else ()
        )
    if counter_sufficiency is None and logic_state is LogicState.FALSE:
        counter_sufficiency = CounterEvidenceSufficiency.SUFFICIENT
    if artifact_status is None:
        artifact_status = (
            ArtifactStatus.UNKNOWN
            if logic_state is LogicState.UNKNOWN
            else ArtifactStatus.COMPLETE
        )
    if publish_eligibility is None:
        publish_eligibility = (
            PublishEligibility.PUBLISHABLE_WITH_LIMITS
            if artifact_status is ArtifactStatus.UNKNOWN
            else PublishEligibility.PUBLISHABLE
        )
    return M06LogicResultView(
        pinned_version_ref=ref,
        save_status=save_status,
        publish_eligibility=publish_eligibility,
        artifact_status=artifact_status,
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        evaluation_window_end_date=eval_end_date,
        read_semantics=read_semantics,
        scope_source_type=scope_source_type,
        m05_candidate_set_version=m05_candidate_set_version,
        representative_root_id=rep,
        member_root_ids=m_tuple,
        m05_identity_classification=identity,
        mainline_id=mainline_id,
        logic_state=logic_state,
        logic_level=logic_level,
        line_classification=line_classification,
        logic_type=logic_type,
        supporting_evidence_refs=supporting_refs,
        counter_evidence_refs=counter_refs,
        counter_evidence_sufficiency=counter_sufficiency,
        timeline_ref=timeline_ref if timeline_ref is not None else f"m06:tl:20261203:root{rep}",
        belief_layer_qualitative_refs=(
            qualitative_refs
            if qualitative_refs is not None
            else (f"m06:qual:20261203:root{rep}",)
        ),
        m04_pinned_refs=m04_pinned_refs,
        diagnostics=diagnostics,
    )


def _make_m07_view(
    rep: str,
    members: tuple[str, ...] | None = None,
    *,
    pinned_ref: str | None = None,
    effective_market_state: EffectiveMarketState = EffectiveMarketState.STRONG,
    scope_coverage_state: ScopeCoverageState = ScopeCoverageState.FULL_COVERED,
    has_internal_scope_conflict: bool | None = False,
    artifact_status: ArtifactStatus | None = None,
    publish_eligibility: PublishEligibility | None = None,
    save_status: SaveStatus = SaveStatus.SAVED,
    trade_date: date = DAY,
    cutoff_at: datetime = CUTOFF_M07,
    read_semantics: str = READ_SEMANTICS_PHASE1A,
    scope_source_kind: str = "M05_CANDIDATE",
    scope_version: str | None = M05_SET_VER,
    credibility_diagnostic_refs: tuple[str, ...] = (),
    evidence_bundle_ref: str | None = None,
    belief_proxy_ref: str | None = None,
    local_rep_diag_refs: tuple[str, ...] = (),
    diagnostics: tuple[Diagnostic, ...] = (),
) -> M07MarketResultView:
    m_tuple = members if members is not None else (rep,)
    ref = pinned_ref if pinned_ref is not None else f"m12:m07:20261203:root{rep}:v1"
    if artifact_status is None:
        artifact_status = (
            ArtifactStatus.UNKNOWN
            if effective_market_state is EffectiveMarketState.UNKNOWN
            else ArtifactStatus.COMPLETE
        )
    if publish_eligibility is None:
        publish_eligibility = (
            PublishEligibility.PUBLISHABLE_WITH_LIMITS
            if artifact_status is ArtifactStatus.UNKNOWN
            else PublishEligibility.PUBLISHABLE
        )
    return M07MarketResultView(
        pinned_version_ref=ref,
        save_status=save_status,
        publish_eligibility=publish_eligibility,
        artifact_status=artifact_status,
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        read_semantics=read_semantics,
        scope_source_kind=scope_source_kind,
        scope_version=scope_version,
        representative_root_id=rep,
        member_root_ids=m_tuple,
        scope_coverage_state=scope_coverage_state,
        effective_market_state=effective_market_state,
        has_internal_scope_conflict=has_internal_scope_conflict,
        credibility_diagnostic_refs=credibility_diagnostic_refs,
        evidence_bundle_ref=(
            evidence_bundle_ref
            if evidence_bundle_ref is not None
            else f"m07:eb:20261203:root{rep}"
        ),
        belief_proxy_reference_view_ref=(
            belief_proxy_ref
            if belief_proxy_ref is not None
            else f"m07:proxy:20261203:root{rep}"
        ),
        local_representative_diagnostic_refs=local_rep_diag_refs,
        diagnostics=diagnostics,
    )


def _make_req(
    *,
    bindings: tuple[CandidateEvalBinding, ...] = (),
    targets: tuple[str, ...] | None = None,
    cutoff_at: datetime = CUTOFF_M08_SH,
    run_id: str = "m08-unit-01",
    purpose: str = PURPOSE,
    m05_ref: str = M05_PIN_REF,
    read_semantics: str = READ_SEMANTICS_PHASE1A,
    rule_version: str = RULE_VERSION_DEFAULT,
    adjudication_version: str | None = "m08-20261203-v1",
    persist_to_m12: bool = False,
) -> MainlineAdjudicationRequest:
    return MainlineAdjudicationRequest(
        trade_date=DAY,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose=purpose,
        m05_pinned_version_ref=m05_ref,
        candidate_eval_bindings=bindings,
        target_representative_root_ids=targets,
        read_semantics=read_semantics,
        rule_version=rule_version,
        adjudication_version=adjudication_version,
        persist_to_m12=persist_to_m12,
    )


def _build_golden_inputs() -> tuple[MainlineAdjudicationRequest, M08PureInputBundle]:
    """Exact Contract §4.2 Golden Vector inputs."""

    c1 = _make_cluster("1", ("1", "2"), identity=IdentityClassification.FIRST_TIME)
    c129 = _make_cluster(
        "129",
        ("129",),
        identity=IdentityClassification.LIVE_EXISTING,
        resolved_mainline_id="ML-2026-001",
    )
    c205 = _make_cluster(
        "205",
        ("205",),
        identity=IdentityClassification.HISTORICAL_RESTART,
        resolved_mainline_id="ML-2025-009",
    )
    m05_set = _make_m05_set(
        (c1, c129, c205),
        artifact_status=ArtifactStatus.PARTIAL,
        digest_publish=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
    )
    m06_1 = _make_m06_view(
        "1",
        ("1", "2"),
        identity=IdentityClassification.FIRST_TIME,
        mainline_id=None,
        logic_state=LogicState.TRUE,
        logic_level=LogicLevel.STRONG,
        line_classification=LineClassification.FAST_LINE,
        supporting_refs=("m04:ev:20261203:001",),
    )
    m07_1 = _make_m07_view(
        "1",
        ("1", "2"),
        effective_market_state=EffectiveMarketState.STRONG,
        scope_coverage_state=ScopeCoverageState.FULL_COVERED,
        has_internal_scope_conflict=False,
    )
    m06_205 = _make_m06_view(
        "205",
        ("205",),
        identity=IdentityClassification.HISTORICAL_RESTART,
        mainline_id="ML-2025-009",
        logic_state=LogicState.TRUE,
        logic_level=LogicLevel.WEAK,
        line_classification=LineClassification.WEAK_LOGIC_CANDIDATE,
        supporting_refs=("m04:ev:20261203:205",),
    )
    m07_205 = _make_m07_view(
        "205",
        ("205",),
        effective_market_state=EffectiveMarketState.STRONG,
        scope_coverage_state=ScopeCoverageState.FULL_COVERED,
        has_internal_scope_conflict=False,
    )
    req = _make_req(
        bindings=(
            CandidateEvalBinding("1", m06_1.pinned_version_ref, m07_1.pinned_version_ref),
            CandidateEvalBinding(
                "205", m06_205.pinned_version_ref, m07_205.pinned_version_ref
            ),
        ),
        adjudication_version="m08-20261203-v1",
        persist_to_m12=False,
    )
    bundle = M08PureInputBundle(
        m05_read_result=_make_m05_read(m05_set),
        m06_reads_by_ref=(
            (m06_1.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_1)),
            (
                m06_205.pinned_version_ref or "",
                PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_205),
            ),
        ),
        m07_reads_by_ref=(
            (m07_1.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_1)),
            (
                m07_205.pinned_version_ref or "",
                PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_205),
            ),
        ),
    )
    return req, bundle


class M08ContractPureFunctionTests(unittest.TestCase):
    # ------------------------------------------------------------------
    # DTO Invariants & Registered OPEN Items
    # ------------------------------------------------------------------
    def test_dto_invariants_and_open_items_preserved(self) -> None:
        open_ids = [item[0] for item in M08_OPEN_ITEMS]
        self.assertEqual(
            [f"OPEN-M08-0{i}" for i in range(1, 8)],
            open_ids,
        )
        open_status_map = {item[0]: item[1] for item in M08_OPEN_ITEMS}
        self.assertEqual("APPROVED_C4_STAGE3_APPENDIX_AUDIT_PENDING",
                         open_status_map["OPEN-M08-01"])
        self.assertEqual("CLOSED", open_status_map["OPEN-M08-02"])
        self.assertEqual("OPEN", open_status_map["OPEN-M08-03"])
        self.assertEqual("OPEN", open_status_map["OPEN-M08-04"])
        self.assertEqual("OPEN", open_status_map["OPEN-M08-06"])
        self.assertEqual("OPEN", open_status_map["OPEN-M08-07"])

        with self.assertRaises(ValueError):
            IsolatedDiagnosticsRef(not_used_in_matrix=False)
        with self.assertRaises(ValueError):
            MarketEvidenceRef(
                m07_pinned_version_ref="m12:m07:1",
                effective_market_state=EffectiveMarketState.STRONG,
                scope_coverage_state=ScopeCoverageState.FULL_COVERED,
                belief_proxy_usage_mode="COMPOSITE_SCORE",
            )
        with self.assertRaises(ValueError):
            ReviewQueueProposal(
                proposal_id="p1",
                trade_date=DAY,
                representative_root_id="1",
                member_root_ids=("1",),
                identity_classification=IdentityClassification.FIRST_TIME,
                resolved_mainline_id=None,
                recommendation_action=RecommendationAction.PROPOSE_NEW_MAINLINE,
                mainline_decision=MainlineDecision.ESTABLISHED,
                one_day_tour_decision=OneDayTourDecision.NO,
                decision_id="d1",
                requires_human_confirmation=False,
            )
        with self.assertRaises(ValueError):
            ReviewQueueProposal(
                proposal_id="p1",
                trade_date=DAY,
                representative_root_id="1",
                member_root_ids=("1",),
                identity_classification=IdentityClassification.FIRST_TIME,
                resolved_mainline_id=None,
                recommendation_action=RecommendationAction.PROPOSE_NEW_MAINLINE,
                mainline_decision=MainlineDecision.ESTABLISHED,
                one_day_tour_decision=OneDayTourDecision.NO,
                decision_id="d1",
                formal_effect_applied=True,
            )
        with self.assertRaises(ValueError):
            CandidateScopeSnapshot(
                m05_pinned_version_ref=M05_PIN_REF,
                m05_candidate_set_version=M05_SET_VER,
                representative_root_id="1",
                member_root_ids=("1",),
                identity_classification=IdentityClassification.FIRST_TIME,
                resolved_mainline_id="ML-ILLEGAL",
                downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
            )

    # ------------------------------------------------------------------
    # U-M08-01: Precheck BLOCKED, M05 read counterexamples, forbidden input & cutoff partial order
    # ------------------------------------------------------------------
    def test_u_m08_01_precheck_m05_read_forbidden_and_cutoff_order(self) -> None:
        # (a) naive cutoff / utcoffset=None
        for bad_cutoff in (
            datetime(2026, 12, 3, 16, 30, 0),
            datetime(2026, 12, 3, 16, 30, 0, tzinfo=_NullOffsetTz()),
        ):
            out = evaluate_mainline_adjudication_from_inputs(
                _make_req(cutoff_at=bad_cutoff, adjudication_version=None),
                M08PureInputBundle(),
            )
            assert out.batch_result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.batch_result.artifact_status)
            self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
            self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
            self.assertIn("M08_INVALID_CUTOFF", {d.code for d in out.batch_result.diagnostics})
            self.assertTrue(verify_m08_digest(out.batch_result))

        # STRICT_PIT / PIT_VERIFIED / empty m05_ref / implicit latest / blank explicit version / dup bindings
        for bad_req in (
            _make_req(read_semantics="STRICT_PIT"),
            _make_req(read_semantics="PIT_VERIFIED"),
            _make_req(m05_ref="   "),
            _make_req(m05_ref="latest"),
            _make_req(adjudication_version="   "),
            _make_req(
                bindings=(
                    CandidateEvalBinding("1", "m06:a", "m07:a"),
                    CandidateEvalBinding("1", "m06:b", "m07:b"),
                )
            ),
        ):
            out = evaluate_mainline_adjudication_from_inputs(bad_req, M08PureInputBundle())
            assert out.batch_result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.batch_result.artifact_status)
            self.assertEqual(READ_SEMANTICS_PHASE1A, out.batch_result.read_semantics)
            self.assertIn(
                "M08_INVALID_REQUEST_CONTEXT",
                {d.code for d in out.batch_result.diagnostics},
            )

        # Forbidden inputs (raw M01/M03/M04, matrix override, diagnostic injection)
        for bad_extra in (
            {"raw_m01": [{"ts_code": "000001.SZ"}]},
            {"matrix_override": {"1": "ESTABLISHED"}},
            {"inject_local_representative_diagnostics": True},
        ):
            out = evaluate_mainline_adjudication_from_inputs(
                _make_req(),
                M08PureInputBundle(),
                extra_payload=bad_extra,
            )
            assert out.batch_result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.batch_result.artifact_status)
            self.assertIn(
                "M08_FORBIDDEN_INPUT_DETECTED",
                {d.code for d in out.batch_result.diagnostics},
            )

        # Out-of-bounds target_representative_root_ids
        c1 = _make_cluster("1")
        m05_set = _make_m05_set((c1,))
        out_oob = evaluate_mainline_adjudication_from_inputs(
            _make_req(targets=("1", "999")),
            M08PureInputBundle(m05_read_result=_make_m05_read(m05_set)),
        )
        assert out_oob.batch_result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_oob.batch_result.artifact_status)
        self.assertIn(
            "M08_INVALID_REQUEST_CONTEXT",
            {d.code for d in out_oob.batch_result.diagnostics},
        )

        # (b) M05 read_status != COMPLETE (BLOCKED, UNKNOWN, PARTIAL, NOT_EVALUABLE) even with non-None candidate_set
        upstream_diag = Diagnostic(
            code="M12_READ_PORT_GUARD",
            field="m05",
            message="persisted metadata incomplete",
        )
        for bad_read_status in (
            ArtifactStatus.BLOCKED,
            ArtifactStatus.UNKNOWN,
            ArtifactStatus.PARTIAL,
            ArtifactStatus.NOT_EVALUABLE,
        ):
            out_bad_read = evaluate_mainline_adjudication_from_inputs(
                _make_req(),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(
                        m05_set,
                        read_status=bad_read_status,
                        diagnostics=(upstream_diag,),
                    )
                ),
            )
            assert out_bad_read.batch_result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_bad_read.batch_result.artifact_status)
            codes = {d.code for d in out_bad_read.batch_result.diagnostics}
            self.assertIn("M08_M05_BATCH_BLOCKED", codes)
            self.assertIn("M12_READ_PORT_GUARD", codes)

        # M05 echoed pinned_version_ref mismatch, unsaved, wrong trade_date, naive cutoff, WITHHELD, positive+empty
        for bad_m05_read, exp_code in (
            (_make_m05_read(m05_set, pinned_version_ref="m12:m05:20261203:v2"), "M08_M05_BATCH_BLOCKED"),
            (_make_m05_read(m05_set, save_status=SaveStatus.NOT_ATTEMPTED), "M08_M05_BATCH_BLOCKED"),
            (_make_m05_read(_make_m05_set((c1,), trade_date=DAY_PREV)), "M08_M05_BATCH_BLOCKED"),
            (
                _make_m05_read(_make_m05_set((c1,), cutoff_at=datetime(2026, 12, 3, 16, 0, 0))),
                "M08_INVALID_CUTOFF",
            ),
            (
                _make_m05_read(
                    _make_m05_set(
                        (c1,),
                        artifact_status=ArtifactStatus.BLOCKED,
                        digest_publish=PublishEligibility.WITHHELD,
                    )
                ),
                "M08_M05_BATCH_BLOCKED",
            ),
            (
                _make_m05_read(
                    _make_m05_set(
                        (),
                        artifact_status=ArtifactStatus.COMPLETE,
                        digest_publish=PublishEligibility.PUBLISHABLE,
                    )
                ),
                "M08_M05_BATCH_BLOCKED",
            ),
        ):
            out_bad = evaluate_mainline_adjudication_from_inputs(
                _make_req(m05_ref="m12:m05:20261203:v1"),
                M08PureInputBundle(m05_read_result=bad_m05_read),
            )
            assert out_bad.batch_result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_bad.batch_result.artifact_status)
            self.assertIn(exp_code, {d.code for d in out_bad.batch_result.diagnostics})

        # (c) cutoff_at partial order allowed with mixed +08:00 / UTC and both m06 < m07 and m07 < m06
        for m06_dt, m07_dt in (
            (
                datetime(2026, 12, 3, 8, 5, 0, tzinfo=timezone.utc),
                datetime(2026, 12, 3, 16, 20, 0, tzinfo=TZ_SHANGHAI),
            ),
            (
                datetime(2026, 12, 3, 16, 20, 0, tzinfo=TZ_SHANGHAI),
                datetime(2026, 12, 3, 8, 5, 0, tzinfo=timezone.utc),
            ),
            (CUTOFF_M05, CUTOFF_M08_UTC),
        ):
            m06_ok = _make_m06_view("1", cutoff_at=m06_dt)
            m07_ok = _make_m07_view("1", cutoff_at=m07_dt)
            out_ok = evaluate_mainline_adjudication_from_inputs(
                _make_req(
                    cutoff_at=CUTOFF_M08_UTC,
                    bindings=(
                        CandidateEvalBinding(
                            "1", m06_ok.pinned_version_ref, m07_ok.pinned_version_ref
                        ),
                    ),
                ),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=(
                        (m06_ok.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok)),
                    ),
                    m07_reads_by_ref=(
                        (m07_ok.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_ok)),
                    ),
                ),
            )
            assert out_ok.batch_result is not None
            self.assertEqual(ArtifactStatus.COMPLETE, out_ok.batch_result.artifact_status)
            self.assertEqual(MatrixRowId.ROW_02, out_ok.batch_result.decisions[0].matched_matrix_row)

        # (d) cutoff_at partial order violations: m05 > request -> batch BLOCKED; m06 < m05 / m07 > request -> ROW_12
        m05_future = _make_m05_set(
            (c1,),
            cutoff_at=datetime(2026, 12, 3, 16, 45, 0, tzinfo=TZ_SHANGHAI),
        )
        out_m05_future = evaluate_mainline_adjudication_from_inputs(
            _make_req(cutoff_at=CUTOFF_M08_SH),
            M08PureInputBundle(m05_read_result=_make_m05_read(m05_future)),
        )
        assert out_m05_future.batch_result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_m05_future.batch_result.artifact_status)
        self.assertIn(
            "M08_CUTOFF_ORDER_VIOLATION",
            {d.code for d in out_m05_future.batch_result.diagnostics},
        )

        m06_early = _make_m06_view(
            "1", cutoff_at=datetime(2026, 12, 3, 15, 59, 0, tzinfo=TZ_SHANGHAI)
        )
        m07_late = _make_m07_view(
            "1", cutoff_at=datetime(2026, 12, 3, 16, 31, 0, tzinfo=TZ_SHANGHAI)
        )
        m06_naive = _make_m06_view("1", cutoff_at=datetime(2026, 12, 3, 16, 10, 0))
        m07_naive = _make_m07_view("1", cutoff_at=datetime(2026, 12, 3, 16, 15, 0))
        for bad_m06, bad_m07, exp_code in (
            (m06_early, _make_m07_view("1"), "M08_CUTOFF_ORDER_VIOLATION"),
            (_make_m06_view("1"), m07_late, "M08_CUTOFF_ORDER_VIOLATION"),
            (m06_naive, _make_m07_view("1"), "M08_INVALID_CUTOFF"),
            (_make_m06_view("1"), m07_naive, "M08_INVALID_CUTOFF"),
        ):
            out_viol = evaluate_mainline_adjudication_from_inputs(
                _make_req(
                    bindings=(
                        CandidateEvalBinding(
                            "1", bad_m06.pinned_version_ref, bad_m07.pinned_version_ref
                        ),
                    )
                ),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=(
                        (bad_m06.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, bad_m06)),
                    ),
                    m07_reads_by_ref=(
                        (bad_m07.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, bad_m07)),
                    ),
                ),
            )
            assert out_viol.batch_result is not None
            dec = out_viol.batch_result.decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
            self.assertEqual(MainlineDecision.BLOCKED, dec.mainline_decision)
            self.assertEqual(OneDayTourDecision.UNKNOWN, dec.one_day_tour_decision)
            self.assertIn(exp_code, dec.decision_reason_codes)

    # ------------------------------------------------------------------
    # U-M08-02: Exhaustive 36 legal cells x 2 eligible identity paths = 72 cells
    # ------------------------------------------------------------------
    def test_u_m08_02_exhaustive_72_legal_cells(self) -> None:
        expected_table: dict[
            tuple[tuple[LogicState, LogicLevel, LineClassification], EffectiveMarketState],
            tuple[MatrixRowId, MainlineDecision, OneDayTourDecision, str, ArtifactStatus],
        ] = {
            # L1: (TRUE, STRONG, FAST_LINE)
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE), EffectiveMarketState.STRONG): (MatrixRowId.ROW_02, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_02, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE), EffectiveMarketState.WEAK): (MatrixRowId.ROW_01, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L2: (TRUE, MODERATE, FAST_LINE)
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.FAST_LINE), EffectiveMarketState.STRONG): (MatrixRowId.ROW_02, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.FAST_LINE), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_02, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.FAST_LINE), EffectiveMarketState.WEAK): (MatrixRowId.ROW_01, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.FAST_LINE), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L3: (TRUE, STRONG, SLOW_LINE)
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.SLOW_LINE), EffectiveMarketState.STRONG): (MatrixRowId.ROW_03, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.SLOW_LINE), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_03, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.SLOW_LINE), EffectiveMarketState.WEAK): (MatrixRowId.ROW_04, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.NO, "OBS", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.SLOW_LINE), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L4: (TRUE, MODERATE, SLOW_LINE)
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.SLOW_LINE), EffectiveMarketState.STRONG): (MatrixRowId.ROW_03, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.SLOW_LINE), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_03, MainlineDecision.ESTABLISHED, OneDayTourDecision.NO, "EST", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.SLOW_LINE), EffectiveMarketState.WEAK): (MatrixRowId.ROW_04, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.NO, "OBS", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.SLOW_LINE), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L5: (TRUE, STRONG, UNKNOWN)
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.UNKNOWN), EffectiveMarketState.STRONG): (MatrixRowId.ROW_05, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.UNKNOWN), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_05, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.UNKNOWN), EffectiveMarketState.WEAK): (MatrixRowId.ROW_05, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.TRUE, LogicLevel.STRONG, LineClassification.UNKNOWN), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L6: (TRUE, MODERATE, UNKNOWN)
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.UNKNOWN), EffectiveMarketState.STRONG): (MatrixRowId.ROW_05, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.UNKNOWN), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_05, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.UNKNOWN), EffectiveMarketState.WEAK): (MatrixRowId.ROW_05, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.TRUE, LogicLevel.MODERATE, LineClassification.UNKNOWN), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L7: (TRUE, WEAK, WEAK_LOGIC_CANDIDATE)
            ((LogicState.TRUE, LogicLevel.WEAK, LineClassification.WEAK_LOGIC_CANDIDATE), EffectiveMarketState.STRONG): (MatrixRowId.ROW_06, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.YES, "ODT", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.WEAK, LineClassification.WEAK_LOGIC_CANDIDATE), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_07, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.NO, "OBS", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.WEAK, LineClassification.WEAK_LOGIC_CANDIDATE), EffectiveMarketState.WEAK): (MatrixRowId.ROW_07, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.NO, "OBS", ArtifactStatus.COMPLETE),
            ((LogicState.TRUE, LogicLevel.WEAK, LineClassification.WEAK_LOGIC_CANDIDATE), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L8: (FALSE, UNKNOWN, UNKNOWN)
            ((LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.STRONG): (MatrixRowId.ROW_08, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.YES, "ODT", ArtifactStatus.COMPLETE),
            ((LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_09, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.NO, "OBS", ArtifactStatus.COMPLETE),
            ((LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.WEAK): (MatrixRowId.ROW_09, MainlineDecision.NOT_ESTABLISHED, OneDayTourDecision.NO, "OBS", ArtifactStatus.COMPLETE),
            ((LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            # L9: (UNKNOWN, UNKNOWN, UNKNOWN)
            ((LogicState.UNKNOWN, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.STRONG): (MatrixRowId.ROW_11, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.UNKNOWN, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.MEDIUM): (MatrixRowId.ROW_11, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.UNKNOWN, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.WEAK): (MatrixRowId.ROW_11, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
            ((LogicState.UNKNOWN, LogicLevel.UNKNOWN, LineClassification.UNKNOWN), EffectiveMarketState.UNKNOWN): (MatrixRowId.ROW_10, MainlineDecision.PENDING, OneDayTourDecision.UNKNOWN, "HOLD", ArtifactStatus.UNKNOWN),
        }
        self.assertEqual(36, len(expected_table))

        cells_checked = 0
        for (triplet, mkt_state), (exp_row, exp_ml, exp_odt, tag, exp_status) in expected_table.items():
            ls, ll, lc = triplet
            for identity, rmid in (
                (IdentityClassification.FIRST_TIME, None),
                (IdentityClassification.HISTORICAL_RESTART, "ML-2025-001"),
            ):
                if tag == "EST":
                    exp_action = (
                        RecommendationAction.PROPOSE_NEW_MAINLINE
                        if identity is IdentityClassification.FIRST_TIME
                        else RecommendationAction.PROPOSE_HISTORICAL_RESTART
                    )
                elif tag == "OBS":
                    exp_action = RecommendationAction.OBSERVE_NOT_ESTABLISHED
                elif tag == "ODT":
                    exp_action = RecommendationAction.REJECT_ONE_DAY_TOUR
                else:
                    exp_action = RecommendationAction.HOLD_PENDING

                c = _make_cluster("10", ("10",), identity=identity, resolved_mainline_id=rmid)
                m05_set = _make_m05_set((c,))
                m06 = _make_m06_view(
                    "10",
                    ("10",),
                    identity=identity,
                    mainline_id=rmid,
                    logic_state=ls,
                    logic_level=ll,
                    line_classification=lc,
                )
                m07 = _make_m07_view(
                    "10",
                    ("10",),
                    effective_market_state=mkt_state,
                    scope_coverage_state=(
                        ScopeCoverageState.LOCAL_REP_ONLY
                        if mkt_state is EffectiveMarketState.UNKNOWN
                        else ScopeCoverageState.FULL_COVERED
                    ),
                    has_internal_scope_conflict=False,
                )
                out = evaluate_mainline_adjudication_from_inputs(
                    _make_req(
                        bindings=(
                            CandidateEvalBinding(
                                "10", m06.pinned_version_ref, m07.pinned_version_ref
                            ),
                        )
                    ),
                    M08PureInputBundle(
                        m05_read_result=_make_m05_read(m05_set),
                        m06_reads_by_ref=(
                            (m06.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06)),
                        ),
                        m07_reads_by_ref=(
                            (m07.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07)),
                        ),
                    ),
                )
                assert out.batch_result is not None
                dec = out.batch_result.decisions[0]
                self.assertEqual(AdjudicationDisposition.MATRIX_ADJUDICATED, dec.adjudication_disposition)
                self.assertEqual(exp_row, dec.matched_matrix_row)
                self.assertEqual(exp_ml, dec.mainline_decision)
                self.assertEqual(exp_odt, dec.one_day_tour_decision)
                self.assertEqual(exp_action, dec.recommendation_action)
                self.assertEqual(exp_status, dec.candidate_status)
                assert dec.scope_snapshot is not None
                self.assertEqual(rmid, dec.scope_snapshot.resolved_mainline_id)

                if ls is LogicState.UNKNOWN and mkt_state is EffectiveMarketState.UNKNOWN:
                    self.assertEqual(
                        (
                            "M08_LOGIC_AND_MARKET_BOTH_UNKNOWN",
                            "M08_MATRIX_LOGIC_UNKNOWN",
                            "M08_MATRIX_MARKET_UNKNOWN",
                        ),
                        dec.decision_reason_codes,
                    )

                # One-day-tour YES strictly iff ROW_06 or ROW_08
                self.assertEqual(
                    exp_row in (MatrixRowId.ROW_06, MatrixRowId.ROW_08),
                    dec.one_day_tour_decision is OneDayTourDecision.YES,
                )
                cells_checked += 1

        self.assertEqual(72, cells_checked)

    # ------------------------------------------------------------------
    # U-M08-03: Market UNKNOWN + untrusted input / internal S4 conflict (ROW_12 > ROW_10)
    # ------------------------------------------------------------------
    def test_u_m08_03_market_unknown_with_untrusted_or_s4_conflict_rejects_row_12(self) -> None:
        c = _make_cluster("1")
        m05_set = _make_m05_set((c,))
        m06_ok = _make_m06_view("1")
        m07_credible_unk = _make_m07_view(
            "1",
            effective_market_state=EffectiveMarketState.UNKNOWN,
            scope_coverage_state=ScopeCoverageState.LOCAL_REP_ONLY,
            has_internal_scope_conflict=False,
        )

        # (a) M06 missing / unpinned / binding mismatch / illegal triplet alongside M07 UNKNOWN
        cases_a: list[tuple[PinnedM06ReadResult | None, M07MarketResultView, str]] = [
            (None, m07_credible_unk, "M08_UPSTREAM_MISSING_OR_UNPINNED"),
            (
                PinnedM06ReadResult(
                    ArtifactStatus.COMPLETE,
                    replace(m06_ok, save_status=SaveStatus.NOT_ATTEMPTED),
                ),
                m07_credible_unk,
                "M08_UPSTREAM_MISSING_OR_UNPINNED",
            ),
            (
                PinnedM06ReadResult(
                    ArtifactStatus.COMPLETE,
                    replace(m06_ok, m05_candidate_set_version="m05-other-v9"),
                ),
                m07_credible_unk,
                "M08_SCOPE_BINDING_MISMATCH",
            ),
            (
                PinnedM06ReadResult(
                    ArtifactStatus.COMPLETE,
                    replace(m06_ok, logic_level=LogicLevel.WEAK),
                ),
                m07_credible_unk,
                "M08_M06_CONTRACT_VIOLATION",
            ),
        ]
        # (b) M07 NOT_PUBLISHED (credible WITHHELD now enters ROW_10 under
        # the approved C4 protocol; see M08Stage3C4ReceiptQueueTests) or unsaved
        cases_b: list[tuple[PinnedM06ReadResult | None, M07MarketResultView, str]] = [
            (
                PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok),
                replace(m07_credible_unk, publish_eligibility=PublishEligibility.NOT_PUBLISHED),
                "M08_M07_PUBLISH_DISALLOWED",
            ),
            (
                PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok),
                replace(m07_credible_unk, save_status=SaveStatus.NOT_ATTEMPTED),
                "M08_UPSTREAM_MISSING_OR_UNPINNED",
            ),
        ]
        # (c) Same pinned binding, valid M06, M07 SAVED & PUBLISHABLE_WITH_LIMITS, but S4 or internal conflict
        cases_c: list[tuple[PinnedM06ReadResult | None, M07MarketResultView, str]] = [
            (
                PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok),
                replace(
                    m07_credible_unk,
                    scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                    has_internal_scope_conflict=False,
                ),
                "M08_M07_SCOPE_CONFLICT",
            ),
            (
                PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok),
                replace(
                    m07_credible_unk,
                    scope_coverage_state=ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
                    has_internal_scope_conflict=True,
                ),
                "M08_M07_SCOPE_CONFLICT",
            ),
            (
                PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok),
                replace(
                    m07_credible_unk,
                    scope_coverage_state=ScopeCoverageState.FULL_COVERED,
                    has_internal_scope_conflict=True,
                ),
                "M08_M07_SCOPE_CONFLICT",
            ),
        ]

        for m06_read, m07_view, expected_code in (*cases_a, *cases_b, *cases_c):
            m06_ref = m06_ok.pinned_version_ref or ""
            m07_ref = m07_view.pinned_version_ref or ""
            m06_reads = ((m06_ref, m06_read),) if m06_read is not None else ()
            out = evaluate_mainline_adjudication_from_inputs(
                _make_req(bindings=(CandidateEvalBinding("1", m06_ref, m07_ref),)),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=m06_reads,
                    m07_reads_by_ref=(
                        (m07_ref, PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_view)),
                    ),
                ),
            )
            assert out.batch_result is not None
            dec = out.batch_result.decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
            self.assertEqual(AdjudicationDisposition.REJECTED_MATRIX_ROW_12, dec.adjudication_disposition)
            self.assertEqual(MainlineDecision.BLOCKED, dec.mainline_decision)
            self.assertEqual(OneDayTourDecision.UNKNOWN, dec.one_day_tour_decision)
            self.assertEqual(ArtifactStatus.BLOCKED, dec.candidate_status)
            self.assertIn(expected_code, dec.decision_reason_codes)

    # ------------------------------------------------------------------
    # U-M08-04: LIVE_EXISTING skip, M05 BLOCKED isolation, M05 invariant rejection & tripartite PARTIAL
    # ------------------------------------------------------------------
    def test_u_m08_04_live_skip_m05_blocked_invariant_rejection_and_partial(self) -> None:
        c_a = _make_cluster("10", ("10",), identity=IdentityClassification.FIRST_TIME)
        c_b = _make_cluster(
            "20",
            ("20",),
            identity=IdentityClassification.LIVE_EXISTING,
            resolved_mainline_id="ML-002",
        )
        c_c = _make_cluster("30", ("30",), identity=IdentityClassification.BLOCKED)
        c_d = _make_corrupted_cluster(
            rep="40",
            members=("41", "40", "40"),  # unsorted + duplicate
            identity=IdentityClassification.FIRST_TIME,
            resolved_mainline_id="ML-ILLEGAL",  # illegal ID on FIRST_TIME
            dispatch=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        )
        m05_diag_c = Diagnostic(
            code="M05_MULTI_IDENTITY_CONFLICT",
            field="resolved_mainline_id",
            key=("30",),
            message="Multiple historical mainline IDs found",
        )
        m05_set = _make_m05_set(
            (c_a, c_b, c_c, c_d),
            artifact_status=ArtifactStatus.PARTIAL,
            digest_publish=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            diagnostics=(m05_diag_c,),
        )
        m06_a = _make_m06_view("10")
        m07_a = _make_m07_view("10")
        out = evaluate_mainline_adjudication_from_inputs(
            _make_req(
                bindings=(
                    CandidateEvalBinding(
                        "10", m06_a.pinned_version_ref, m07_a.pinned_version_ref
                    ),
                )
            ),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(m05_set),
                m06_reads_by_ref=(
                    (m06_a.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_a)),
                ),
                m07_reads_by_ref=(
                    (m07_a.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_a)),
                ),
            ),
        )
        assert out.batch_result is not None
        batch = out.batch_result
        self.assertEqual(ArtifactStatus.PARTIAL, batch.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, batch.digest_publish_eligibility)
        self.assertEqual(4, len(batch.decisions))
        self.assertEqual(4, len(batch.daily_row_projections))
        self.assertTrue(verify_m08_digest(batch))

        # Ordering: verified candidates ("10", "20", "30") first, unverified ("40" corrupted) last
        dec_a, dec_b, dec_c, dec_d = batch.decisions
        row_a, row_b, row_c, row_d = batch.daily_row_projections

        # A: FIRST_TIME -> ESTABLISHED/NO, candidate_status=PARTIAL (from M05=PARTIAL)
        self.assertEqual(MainlineDecision.ESTABLISHED, dec_a.mainline_decision)
        self.assertEqual(OneDayTourDecision.NO, dec_a.one_day_tour_decision)
        self.assertEqual(RecommendationAction.PROPOSE_NEW_MAINLINE, dec_a.recommendation_action)
        self.assertEqual(ArtifactStatus.PARTIAL, dec_a.candidate_status)

        # B: LIVE_EXISTING -> SKIPPED_LIVE_EXISTING, exact ML-002
        self.assertEqual(AdjudicationDisposition.SKIPPED_LIVE_EXISTING, dec_b.adjudication_disposition)
        self.assertIsNone(dec_b.mainline_decision)
        self.assertIsNone(dec_b.one_day_tour_decision)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, dec_b.candidate_status)
        assert dec_b.scope_snapshot is not None
        self.assertEqual("ML-002", dec_b.scope_snapshot.resolved_mainline_id)
        self.assertEqual("ML-002", row_b.resolved_mainline_id)

        # C: M05 BLOCKED -> STOPPED_M05_BLOCKED, ROW_12, upstream diagnostic preserved
        self.assertEqual(AdjudicationDisposition.STOPPED_M05_BLOCKED, dec_c.adjudication_disposition)
        self.assertEqual(MatrixRowId.ROW_12, dec_c.matched_matrix_row)
        self.assertEqual(MainlineDecision.BLOCKED, dec_c.mainline_decision)
        self.assertEqual(OneDayTourDecision.UNKNOWN, dec_c.one_day_tour_decision)
        self.assertIn("M05_MULTI_IDENTITY_CONFLICT", {d.code for d in dec_c.diagnostics})

        # D: M05 invariant violation -> scope_snapshot=None, unverified_scope_evidence verbatim, Daily Row 4 cols None
        self.assertEqual(AdjudicationDisposition.REJECTED_MATRIX_ROW_12, dec_d.adjudication_disposition)
        self.assertEqual(MatrixRowId.ROW_12, dec_d.matched_matrix_row)
        self.assertEqual(MainlineDecision.BLOCKED, dec_d.mainline_decision)
        self.assertEqual(OneDayTourDecision.UNKNOWN, dec_d.one_day_tour_decision)
        self.assertEqual(("M08_M05_CLUSTER_INVARIANT_VIOLATION",), dec_d.decision_reason_codes)
        self.assertIsNone(dec_d.scope_snapshot)
        assert dec_d.unverified_scope_evidence is not None
        self.assertEqual("40", dec_d.unverified_scope_evidence.raw_representative_root_id)
        self.assertEqual(("41", "40", "40"), dec_d.unverified_scope_evidence.raw_member_root_ids)
        self.assertEqual("ML-ILLEGAL", dec_d.unverified_scope_evidence.raw_resolved_mainline_id)
        self.assertEqual(dec_d.decision_id, row_d.decision_id)
        self.assertIsNone(row_d.representative_root_id)
        self.assertIsNone(row_d.member_root_ids)
        self.assertIsNone(row_d.identity_classification)
        self.assertIsNone(row_d.resolved_mainline_id)
        self.assertTrue(dec_d.decision_id.startswith("m08-20261203-v1:unverified:"))

        # Also verify duplicate representative_root_id in M05 FixedCandidateSet isolates both clusters
        dup_set = _make_m05_set((_make_cluster("50"), _make_cluster("50")))
        out_dup = evaluate_mainline_adjudication_from_inputs(
            _make_req(),
            M08PureInputBundle(m05_read_result=_make_m05_read(dup_set)),
        )
        assert out_dup.batch_result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_dup.batch_result.artifact_status)
        self.assertEqual(2, len(out_dup.batch_result.decisions))
        self.assertTrue(all(d.scope_snapshot is None for d in out_dup.batch_result.decisions))
        self.assertNotEqual(
            out_dup.batch_result.decisions[0].decision_id,
            out_dup.batch_result.decisions[1].decision_id,
        )
        self.assertTrue(out_dup.batch_result.decisions[0].decision_id.endswith(":1"))
        self.assertTrue(out_dup.batch_result.decisions[1].decision_id.endswith(":2"))

    # ------------------------------------------------------------------
    # U-M08-05: 156 illegal logic combinations & M06/M07 contract + scope conflict guards
    # ------------------------------------------------------------------
    def test_u_m08_05_156_illegal_triplets_and_contract_guards(self) -> None:
        c = _make_cluster("1")
        m05_set = _make_m05_set((c,))

        # (a) All 39 illegal triplets x 4 market states = 156 combinations + None component
        all_triplets = list(itertools.product(LogicState, LogicLevel, LineClassification))
        illegal_triplets = [t for t in all_triplets if t not in VALID_M06_TRIPLETS]
        self.assertEqual(39, len(illegal_triplets))

        checked = 0
        for ls, ll, lc in illegal_triplets:
            for mkt in EffectiveMarketState:
                m06 = _make_m06_view(
                    "1",
                    logic_state=ls,
                    logic_level=ll,
                    line_classification=lc,
                    supporting_refs=("ev1",),
                    counter_refs=("ce1",),
                    counter_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
                    artifact_status=ArtifactStatus.COMPLETE,
                    publish_eligibility=PublishEligibility.PUBLISHABLE,
                )
                m07 = _make_m07_view("1", effective_market_state=mkt)
                out = evaluate_mainline_adjudication_from_inputs(
                    _make_req(
                        bindings=(
                            CandidateEvalBinding(
                                "1", m06.pinned_version_ref, m07.pinned_version_ref
                            ),
                        )
                    ),
                    M08PureInputBundle(
                        m05_read_result=_make_m05_read(m05_set),
                        m06_reads_by_ref=(
                            (m06.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06)),
                        ),
                        m07_reads_by_ref=(
                            (m07.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07)),
                        ),
                    ),
                )
                assert out.batch_result is not None
                dec = out.batch_result.decisions[0]
                self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
                self.assertEqual(MainlineDecision.BLOCKED, dec.mainline_decision)
                self.assertEqual(OneDayTourDecision.UNKNOWN, dec.one_day_tour_decision)
                self.assertIn("M08_M06_CONTRACT_VIOLATION", dec.decision_reason_codes)
                checked += 1
        self.assertEqual(156, checked)

        # Triplet containing None
        m06_none = _make_m06_view("1", logic_state=None)
        m07_ok = _make_m07_view("1")
        out_none = evaluate_mainline_adjudication_from_inputs(
            _make_req(
                bindings=(
                    CandidateEvalBinding(
                        "1", m06_none.pinned_version_ref, m07_ok.pinned_version_ref
                    ),
                )
            ),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(m05_set),
                m06_reads_by_ref=(
                    (m06_none.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_none)),
                ),
                m07_reads_by_ref=(
                    (m07_ok.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_ok)),
                ),
            ),
        )
        assert out_none.batch_result is not None
        self.assertIn(
            "M08_M06_CONTRACT_VIOLATION",
            out_none.batch_result.decisions[0].decision_reason_codes,
        )

        # (b) TRUE missing/blank supporting refs; FALSE missing/blank counter refs or non-SUFFICIENT
        bad_m06_cases = [
            _make_m06_view("1", supporting_refs=()),
            _make_m06_view("1", supporting_refs=("   ",)),
            _make_m06_view(
                "1",
                logic_state=LogicState.FALSE,
                logic_level=LogicLevel.UNKNOWN,
                line_classification=LineClassification.UNKNOWN,
                counter_refs=(),
                counter_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
            ),
            _make_m06_view(
                "1",
                logic_state=LogicState.FALSE,
                logic_level=LogicLevel.UNKNOWN,
                line_classification=LineClassification.UNKNOWN,
                counter_refs=("  ",),
                counter_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
            ),
            _make_m06_view(
                "1",
                logic_state=LogicState.FALSE,
                logic_level=LogicLevel.UNKNOWN,
                line_classification=LineClassification.UNKNOWN,
                counter_refs=("ce1",),
                counter_sufficiency=CounterEvidenceSufficiency.INSUFFICIENT,
            ),
            _make_m06_view(
                "1",
                logic_state=LogicState.FALSE,
                logic_level=LogicLevel.UNKNOWN,
                line_classification=LineClassification.UNKNOWN,
                counter_refs=("ce1",),
                counter_sufficiency=CounterEvidenceSufficiency.UNKNOWN,
            ),
            replace(
                _make_m06_view(
                    "1",
                    logic_state=LogicState.FALSE,
                    logic_level=LogicLevel.UNKNOWN,
                    line_classification=LineClassification.UNKNOWN,
                    counter_refs=("ce1",),
                ),
                counter_evidence_sufficiency=None,
            ),
            # Status contradiction: L9 with COMPLETE
            _make_m06_view(
                "1",
                logic_state=LogicState.UNKNOWN,
                logic_level=LogicLevel.UNKNOWN,
                line_classification=LineClassification.UNKNOWN,
                artifact_status=ArtifactStatus.COMPLETE,
            ),
        ]
        for bad_m06 in bad_m06_cases:
            out = evaluate_mainline_adjudication_from_inputs(
                _make_req(
                    bindings=(
                        CandidateEvalBinding(
                            "1", bad_m06.pinned_version_ref, m07_ok.pinned_version_ref
                        ),
                    )
                ),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=(
                        (bad_m06.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, bad_m06)),
                    ),
                    m07_reads_by_ref=(
                        (m07_ok.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_ok)),
                    ),
                ),
            )
            assert out.batch_result is not None
            dec = out.batch_result.decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
            self.assertIn("M08_M06_CONTRACT_VIOLATION", dec.decision_reason_codes)

        # (c) M07 has_internal_scope_conflict=None/non-bool, invalid enum, positive with LOCAL_REP_ONLY, status mismatch
        m06_ok = _make_m06_view("1")
        bad_m07_contract = [
            _make_m07_view("1", has_internal_scope_conflict=None),
            _make_m07_view("1", has_internal_scope_conflict=0),  # type: ignore[arg-type]
            _make_m07_view("1", has_internal_scope_conflict="False"),  # type: ignore[arg-type]
            _make_m07_view("1", effective_market_state="SUPER_STRONG"),  # type: ignore[arg-type]
            _make_m07_view("1", scope_coverage_state=ScopeCoverageState.LOCAL_REP_ONLY),
            _make_m07_view(
                "1",
                effective_market_state=EffectiveMarketState.STRONG,
                artifact_status=ArtifactStatus.UNKNOWN,
            ),
            _make_m07_view(
                "1",
                effective_market_state=EffectiveMarketState.UNKNOWN,
                artifact_status=ArtifactStatus.COMPLETE,
            ),
        ]
        for bad_m07 in bad_m07_contract:
            out = evaluate_mainline_adjudication_from_inputs(
                _make_req(
                    bindings=(
                        CandidateEvalBinding(
                            "1", m06_ok.pinned_version_ref, bad_m07.pinned_version_ref
                        ),
                    )
                ),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=(
                        (m06_ok.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok)),
                    ),
                    m07_reads_by_ref=(
                        (bad_m07.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, bad_m07)),
                    ),
                ),
            )
            assert out.batch_result is not None
            dec = out.batch_result.decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
            self.assertIn("M08_M07_CONTRACT_VIOLATION", dec.decision_reason_codes)

        # (d) Positive market state (STRONG + FULL_COVERED + COMPLETE) with has_internal_scope_conflict=True -> ROW_12
        m07_pos_conflict = _make_m07_view(
            "1",
            effective_market_state=EffectiveMarketState.STRONG,
            scope_coverage_state=ScopeCoverageState.FULL_COVERED,
            has_internal_scope_conflict=True,
            artifact_status=ArtifactStatus.COMPLETE,
        )
        out_pos_conf = evaluate_mainline_adjudication_from_inputs(
            _make_req(
                bindings=(
                    CandidateEvalBinding(
                        "1", m06_ok.pinned_version_ref, m07_pos_conflict.pinned_version_ref
                    ),
                )
            ),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(m05_set),
                m06_reads_by_ref=(
                    (m06_ok.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok)),
                ),
                m07_reads_by_ref=(
                    (
                        m07_pos_conflict.pinned_version_ref or "",
                        PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_pos_conflict),
                    ),
                ),
            ),
        )
        assert out_pos_conf.batch_result is not None
        dec_conf = out_pos_conf.batch_result.decisions[0]
        self.assertEqual(MatrixRowId.ROW_12, dec_conf.matched_matrix_row)
        self.assertEqual(MainlineDecision.BLOCKED, dec_conf.mainline_decision)
        self.assertIn("M08_M07_SCOPE_CONFLICT", dec_conf.decision_reason_codes)

    # ------------------------------------------------------------------
    # U-M08-06: Non-COMPLETE M06/M07 reads, missing/unpinned, binding mismatches
    # ------------------------------------------------------------------
    def test_u_m08_06_m06_m07_non_complete_read_unpinned_and_binding_mismatches(self) -> None:
        c = _make_cluster(
            "1",
            ("1", "2"),
            identity=IdentityClassification.HISTORICAL_RESTART,
            resolved_mainline_id="ML-2025-009",
        )
        m05_set = _make_m05_set((c,))
        m06_ok = _make_m06_view(
            "1",
            ("1", "2"),
            identity=IdentityClassification.HISTORICAL_RESTART,
            mainline_id="ML-2025-009",
        )
        m07_ok = _make_m07_view("1", ("1", "2"))
        m06_ref = m06_ok.pinned_version_ref or ""
        m07_ref = m07_ok.pinned_version_ref or ""

        # Non-COMPLETE read_status on M06 and M07 even when result is populated; preserves read diagnostics
        m06_port_diag = Diagnostic(code="M12_M06_META_MISSING", message="missing m06 auth meta")
        m07_port_diag = Diagnostic(code="M12_M07_META_MISSING", message="missing m07 auth meta")
        for non_complete in (ArtifactStatus.BLOCKED, ArtifactStatus.UNKNOWN, ArtifactStatus.NOT_EVALUABLE):
            out_m06_nc = evaluate_mainline_adjudication_from_inputs(
                _make_req(bindings=(CandidateEvalBinding("1", m06_ref, m07_ref),)),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=(
                        (m06_ref, PinnedM06ReadResult(non_complete, m06_ok, (m06_port_diag,))),
                    ),
                    m07_reads_by_ref=(
                        (m07_ref, PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_ok)),
                    ),
                ),
            )
            assert out_m06_nc.batch_result is not None
            dec = out_m06_nc.batch_result.decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
            self.assertIn("M08_UPSTREAM_MISSING_OR_UNPINNED", dec.decision_reason_codes)
            self.assertIn("M12_M06_META_MISSING", {d.code for d in dec.diagnostics})
            self.assertIsNone(dec.logic_evidence_ref)

            out_m07_nc = evaluate_mainline_adjudication_from_inputs(
                _make_req(bindings=(CandidateEvalBinding("1", m06_ref, m07_ref),)),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=(
                        (m06_ref, PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok)),
                    ),
                    m07_reads_by_ref=(
                        (m07_ref, PinnedM07ReadResult(non_complete, m07_ok, (m07_port_diag,))),
                    ),
                ),
            )
            assert out_m07_nc.batch_result is not None
            dec7 = out_m07_nc.batch_result.decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec7.matched_matrix_row)
            self.assertIn("M08_UPSTREAM_MISSING_OR_UNPINNED", dec7.decision_reason_codes)
            self.assertIn("M12_M07_META_MISSING", {d.code for d in dec7.diagnostics})
            self.assertIsNone(dec7.market_evidence_ref)

        # Binding mismatch cases
        mismatch_cases: list[tuple[M06LogicResultView, M07MarketResultView, str]] = [
            (replace(m06_ok, pinned_version_ref="m12:m06:wrong"), m07_ok, "M08_UPSTREAM_MISSING_OR_UNPINNED"),
            (m06_ok, replace(m07_ok, pinned_version_ref=""), "M08_UPSTREAM_MISSING_OR_UNPINNED"),
            (replace(m06_ok, member_root_ids=("1",)), m07_ok, "M08_SCOPE_BINDING_MISMATCH"),
            (m06_ok, replace(m07_ok, member_root_ids=("2", "1")), "M08_SCOPE_BINDING_MISMATCH"),
            (replace(m06_ok, m05_candidate_set_version="m05-v2"), m07_ok, "M08_SCOPE_BINDING_MISMATCH"),
            (m06_ok, replace(m07_ok, scope_version="m05-v2"), "M08_SCOPE_BINDING_MISMATCH"),
            (replace(m06_ok, mainline_id="ML-WRONG"), m07_ok, "M08_SCOPE_BINDING_MISMATCH"),
            (replace(m06_ok, evaluation_window_end_date=DAY_PREV), m07_ok, "M08_SCOPE_BINDING_MISMATCH"),
            (m06_ok, replace(m07_ok, trade_date=DAY_PREV), "M08_SCOPE_BINDING_MISMATCH"),
            (replace(m06_ok, scope_source_type="WORKSHOP_SPECIFIED"), m07_ok, "M08_SCOPE_BINDING_MISMATCH"),
            (m06_ok, replace(m07_ok, scope_source_kind="M12_LIVE_EXISTING"), "M08_SCOPE_BINDING_MISMATCH"),
        ]
        for m06_v, m07_v, exp_code in mismatch_cases:
            out = evaluate_mainline_adjudication_from_inputs(
                _make_req(bindings=(CandidateEvalBinding("1", m06_ref, m07_ref),)),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=((m06_ref, PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_v)),),
                    m07_reads_by_ref=((m07_ref, PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_v)),),
                ),
            )
            assert out.batch_result is not None
            dec = out.batch_result.decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
            self.assertIn(exp_code, dec.decision_reason_codes)

    # ------------------------------------------------------------------
    # U-M08-07: Diagnostic isolation (constraint 10) & AP-R24 evidence/belief separation
    # ------------------------------------------------------------------
    def test_u_m08_07_diagnostic_isolation_and_evidence_belief_separation(self) -> None:
        member_diag = MemberIdentityDiagnostic(
            member_root_id="2",
            query_status=ArtifactStatus.COMPLETE,
            active_permanent_mainline_ids=("ML-HISTORICAL-MEMBER",),
            live_status=LivePresenceStatus.LIVE_MATCH,
            live_mainline_id="ML-HISTORICAL-MEMBER",
        )
        c_plain = _make_cluster("1", ("1", "2"))
        c_with_diag = _make_cluster("1", ("1", "2"), member_diags=(member_diag,))
        m06_ok = _make_m06_view("1", ("1", "2"))
        m07_plain = _make_m07_view("1", ("1", "2"))
        m07_with_diag = _make_m07_view(
            "1", ("1", "2"), local_rep_diag_refs=("m07:local_rep:root1:diag1",)
        )
        req = _make_req(
            bindings=(
                CandidateEvalBinding("1", m06_ok.pinned_version_ref, m07_plain.pinned_version_ref),
            )
        )
        out_plain = evaluate_mainline_adjudication_from_inputs(
            req,
            M08PureInputBundle(
                m05_read_result=_make_m05_read(_make_m05_set((c_plain,))),
                m06_reads_by_ref=((m06_ok.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok)),),
                m07_reads_by_ref=((m07_plain.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_plain)),),
            ),
        )
        out_diag = evaluate_mainline_adjudication_from_inputs(
            req,
            M08PureInputBundle(
                m05_read_result=_make_m05_read(_make_m05_set((c_with_diag,))),
                m06_reads_by_ref=((m06_ok.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_ok)),),
                m07_reads_by_ref=((m07_with_diag.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_with_diag)),),
            ),
        )
        assert out_plain.batch_result is not None and out_diag.batch_result is not None
        d_plain = out_plain.batch_result.decisions[0]
        d_diag = out_diag.batch_result.decisions[0]

        self.assertEqual(d_plain.matched_matrix_row, d_diag.matched_matrix_row)
        self.assertEqual(d_plain.mainline_decision, d_diag.mainline_decision)
        self.assertEqual(d_plain.one_day_tour_decision, d_diag.one_day_tour_decision)
        self.assertEqual(d_plain.recommendation_action, d_diag.recommendation_action)
        self.assertEqual(d_plain.summary_rationale, d_diag.summary_rationale)
        self.assertTrue(d_diag.isolated_diagnostics_ref.not_used_in_matrix)
        self.assertEqual((member_diag,), d_diag.isolated_diagnostics_ref.m05_member_identity_diagnostics)
        self.assertEqual(
            ("m07:local_rep:root1:diag1",),
            d_diag.isolated_diagnostics_ref.m07_local_representative_diagnostic_refs,
        )
        assert d_diag.market_evidence_ref is not None and d_diag.logic_evidence_ref is not None
        self.assertEqual(BELIEF_PROXY_USAGE_MODE, d_diag.market_evidence_ref.belief_proxy_usage_mode)
        self.assertFalse(hasattr(d_diag, "belief_score"))
        self.assertFalse(hasattr(d_diag.market_evidence_ref, "belief_score"))

    # ------------------------------------------------------------------
    # U-M08-08: Legal empty target batches -> NOT_EVALUABLE / WITHHELD / M08_EMPTY_ELIGIBLE_BATCH
    # ------------------------------------------------------------------
    def test_u_m08_08_legal_empty_target_batches(self) -> None:
        # (a) M05 confirmed legal zero-hotspot empty batch
        m05_empty = _make_m05_set(
            (),
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            digest_publish=PublishEligibility.WITHHELD,
        )
        out_a = evaluate_mainline_adjudication_from_inputs(
            _make_req(), M08PureInputBundle(m05_read_result=_make_m05_read(m05_empty))
        )
        # (b) Valid M05 with explicit empty target_representative_root_ids=()
        m05_nonempty = _make_m05_set((_make_cluster("1"),))
        out_b = evaluate_mainline_adjudication_from_inputs(
            _make_req(targets=()),
            M08PureInputBundle(m05_read_result=_make_m05_read(m05_nonempty)),
        )
        # (c) All candidates LIVE_EXISTING (B1)
        m05_all_live = _make_m05_set(
            (
                _make_cluster(
                    "129",
                    identity=IdentityClassification.LIVE_EXISTING,
                    resolved_mainline_id="ML-2026-001",
                ),
            )
        )
        out_c = evaluate_mainline_adjudication_from_inputs(
            _make_req(),
            M08PureInputBundle(m05_read_result=_make_m05_read(m05_all_live)),
        )

        for out, exp_dec_count in ((out_a, 0), (out_b, 0), (out_c, 1)):
            assert out.batch_result is not None
            self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out.batch_result.artifact_status)
            self.assertEqual(PublishEligibility.WITHHELD, out.batch_result.digest_publish_eligibility)
            self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
            self.assertEqual(exp_dec_count, len(out.batch_result.decisions))
            self.assertIn(
                "M08_EMPTY_ELIGIBLE_BATCH",
                {d.code for d in out.batch_result.diagnostics},
            )

    # ------------------------------------------------------------------
    # U-M08-09: Exhaustive B1..B8 batch aggregation monotonicity & isolation
    # ------------------------------------------------------------------
    def test_u_m08_09_batch_8_combinations_monotonicity_and_isolation(self) -> None:
        # Build one representative decision of each candidate_status via real pipeline
        c_def = _make_cluster("1")
        c_unk = _make_cluster("2")
        c_blk = _make_cluster("3", identity=IdentityClassification.BLOCKED)
        c_live = _make_cluster(
            "4",
            identity=IdentityClassification.LIVE_EXISTING,
            resolved_mainline_id="ML-LIVE",
        )
        m06_1 = _make_m06_view("1")
        m07_1 = _make_m07_view("1")
        m06_2 = _make_m06_view(
            "2",
            logic_state=LogicState.UNKNOWN,
            logic_level=LogicLevel.UNKNOWN,
            line_classification=LineClassification.UNKNOWN,
        )
        m07_2 = _make_m07_view("2")

        def _run_subset(clusters: tuple[CandidateCluster, ...], m05_status: ArtifactStatus = ArtifactStatus.COMPLETE):
            m05_set = _make_m05_set(clusters, artifact_status=m05_status)
            return evaluate_mainline_adjudication_from_inputs(
                _make_req(
                    bindings=(
                        CandidateEvalBinding("1", m06_1.pinned_version_ref, m07_1.pinned_version_ref),
                        CandidateEvalBinding("2", m06_2.pinned_version_ref, m07_2.pinned_version_ref),
                    )
                ),
                M08PureInputBundle(
                    m05_read_result=_make_m05_read(m05_set),
                    m06_reads_by_ref=(
                        (m06_1.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_1)),
                        (m06_2.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_2)),
                    ),
                    m07_reads_by_ref=(
                        (m07_1.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_1)),
                        (m07_2.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_2)),
                    ),
                ),
            )

        cases = [
            ("B1", (c_live,), ArtifactStatus.COMPLETE, ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD),
            ("B2", (c_blk,), ArtifactStatus.PARTIAL, ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD),
            ("B3", (c_unk,), ArtifactStatus.COMPLETE, ArtifactStatus.UNKNOWN, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            ("B4", (c_unk, c_blk), ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            ("B5_COMPLETE", (c_def, c_live), ArtifactStatus.COMPLETE, ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE),
            ("B5_PARTIAL", (c_def, c_live), ArtifactStatus.PARTIAL, ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            ("B6", (c_def, c_blk), ArtifactStatus.PARTIAL, ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            ("B7", (c_def, c_unk), ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
            ("B8", (c_def, c_unk, c_blk, c_live), ArtifactStatus.PARTIAL, ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS),
        ]
        for label, clusters, m05_st, exp_st, exp_pub in cases:
            out = _run_subset(clusters, m05_st)
            assert out.batch_result is not None
            self.assertEqual(exp_st, out.batch_result.artifact_status, label)
            self.assertEqual(exp_pub, out.batch_result.digest_publish_eligibility, label)
            # Also confirm direct pure helper matches
            st2, pub2 = aggregate_batch_status(
                out.batch_result.decisions, m05_artifact_status=m05_st
            )
            self.assertEqual((exp_st, exp_pub), (st2, pub2), label)

    # ------------------------------------------------------------------
    # U-M08-10: Technical FAILED upward propagation (AP-R31(a))
    # ------------------------------------------------------------------
    def test_u_m08_10_technical_failed_upward_propagation(self) -> None:
        # (a) M05 read exception / read_status=FAILED / M05.artifact_status=FAILED
        m05_failed_set = _make_m05_set(
            (),
            artifact_status=ArtifactStatus.FAILED,
            digest_publish=PublishEligibility.WITHHELD,
        )
        for bundle in (
            M08PureInputBundle(m05_read_exception="RuntimeError: db down"),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(None, read_status=ArtifactStatus.FAILED)
            ),
            M08PureInputBundle(m05_read_result=_make_m05_read(m05_failed_set)),
        ):
            out = evaluate_mainline_adjudication_from_inputs(_make_req(), bundle)
            self.assertIsNone(out.batch_result)
            self.assertEqual(ArtifactStatus.FAILED, out.job_status)
            self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
            self.assertIn("M08_M05_READ_FAILED", {d.code for d in out.handover_diagnostics})

        # (b) Candidate A healthy ESTABLISHED/NO; Candidate B M06 or M07 FAILED -> A preserved, batch FAILED
        c_a = _make_cluster("1")
        c_b = _make_cluster("2")
        m05_set = _make_m05_set((c_a, c_b))
        m06_a = _make_m06_view("1")
        m07_a = _make_m07_view("1")
        m06_b = _make_m06_view("2")
        m07_b = _make_m07_view("2")
        req = _make_req(
            bindings=(
                CandidateEvalBinding("1", m06_a.pinned_version_ref, m07_a.pinned_version_ref),
                CandidateEvalBinding("2", m06_b.pinned_version_ref, m07_b.pinned_version_ref),
            )
        )

        fail_bundles = [
            M08PureInputBundle(
                m05_read_result=_make_m05_read(m05_set),
                m06_reads_by_ref=((m06_a.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_a)),),
                m06_exceptions_by_ref=((m06_b.pinned_version_ref or "", "TimeoutError: m06"),),
                m07_reads_by_ref=(
                    (m07_a.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_a)),
                    (m07_b.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_b)),
                ),
            ),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(m05_set),
                m06_reads_by_ref=(
                    (m06_a.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_a)),
                    (m06_b.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_b)),
                ),
                m07_reads_by_ref=(
                    (m07_a.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_a)),
                    (m07_b.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.FAILED, None)),
                ),
            ),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(m05_set),
                m06_reads_by_ref=(
                    (m06_a.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_a)),
                    (
                        m06_b.pinned_version_ref or "",
                        PinnedM06ReadResult(
                            ArtifactStatus.COMPLETE,
                            replace(m06_b, artifact_status=ArtifactStatus.FAILED),
                        ),
                    ),
                ),
                m07_reads_by_ref=(
                    (m07_a.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_a)),
                    (m07_b.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_b)),
                ),
            ),
        ]
        for fb in fail_bundles:
            out = evaluate_mainline_adjudication_from_inputs(req, fb)
            assert out.batch_result is not None
            self.assertEqual(ArtifactStatus.FAILED, out.batch_result.artifact_status)
            self.assertEqual(PublishEligibility.WITHHELD, out.batch_result.digest_publish_eligibility)
            self.assertEqual(ArtifactStatus.FAILED, out.job_status)
            dec_a, dec_b = out.batch_result.decisions
            self.assertEqual(MainlineDecision.ESTABLISHED, dec_a.mainline_decision)
            self.assertEqual(OneDayTourDecision.NO, dec_a.one_day_tour_decision)
            self.assertEqual(AdjudicationDisposition.FAILED_TECHNICAL, dec_b.adjudication_disposition)
            self.assertIsNone(dec_b.mainline_decision)
            self.assertIsNone(dec_b.one_day_tour_decision)
            self.assertEqual(ArtifactStatus.FAILED, dec_b.candidate_status)

    # ------------------------------------------------------------------
    # U-M08-11: Three deliverables, OPEN-M08-03 gate, unsaved isolation & full failure complement
    # ------------------------------------------------------------------
    def test_u_m08_11_deliverables_queue_gate_unsaved_and_all_save_failures(self) -> None:
        req, bundle = _build_golden_inputs()
        # Add a PENDING/UNKNOWN candidate to confirm OPEN-M08-03 excludes PENDING/UNKNOWN as well as ODT YES
        out_unsaved = evaluate_mainline_adjudication_from_inputs(req, bundle)
        assert out_unsaved.batch_result is not None
        batch = out_unsaved.batch_result

        # (a) 3 deliverables separated; only root "1" (ESTABLISHED/NO) enqueues
        self.assertEqual(3, len(batch.decisions))
        self.assertEqual(3, len(batch.daily_row_projections))
        self.assertEqual(1, len(batch.review_queue_proposals))
        prop = batch.review_queue_proposals[0]
        self.assertEqual("1", prop.representative_root_id)
        self.assertTrue(prop.requires_human_confirmation)
        self.assertFalse(prop.formal_effect_applied)
        self.assertEqual(MainlineDecision.ESTABLISHED, prop.mainline_decision)
        self.assertEqual(OneDayTourDecision.NO, prop.one_day_tour_decision)

        # Also test explicit PENDING/UNKNOWN, NOT_ESTABLISHED/NO, NOT_ESTABLISHED/YES, and HISTORICAL_RESTART ESTABLISHED/NO
        c_hr = _make_cluster(
            "10",
            identity=IdentityClassification.HISTORICAL_RESTART,
            resolved_mainline_id="ML-2024-007",
        )
        c_pend = _make_cluster("20", identity=IdentityClassification.FIRST_TIME)
        c_obs = _make_cluster("30", identity=IdentityClassification.FIRST_TIME)
        m06_hr = _make_m06_view(
            "10",
            identity=IdentityClassification.HISTORICAL_RESTART,
            mainline_id="ML-2024-007",
            line_classification=LineClassification.SLOW_LINE,
            artifact_status=ArtifactStatus.PARTIAL,
            publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        )
        m07_hr = _make_m07_view("10", effective_market_state=EffectiveMarketState.MEDIUM)
        m06_pend = _make_m06_view("20", line_classification=LineClassification.UNKNOWN)
        m07_pend = _make_m07_view("20", effective_market_state=EffectiveMarketState.STRONG)
        m06_obs = _make_m06_view("30", line_classification=LineClassification.SLOW_LINE)
        m07_obs = _make_m07_view("30", effective_market_state=EffectiveMarketState.WEAK)
        out_mix = evaluate_mainline_adjudication_from_inputs(
            _make_req(
                bindings=(
                    CandidateEvalBinding("10", m06_hr.pinned_version_ref, m07_hr.pinned_version_ref),
                    CandidateEvalBinding("20", m06_pend.pinned_version_ref, m07_pend.pinned_version_ref),
                    CandidateEvalBinding("30", m06_obs.pinned_version_ref, m07_obs.pinned_version_ref),
                )
            ),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(_make_m05_set((c_hr, c_pend, c_obs))),
                m06_reads_by_ref=(
                    (m06_hr.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_hr)),
                    (m06_pend.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_pend)),
                    (m06_obs.pinned_version_ref or "", PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06_obs)),
                ),
                m07_reads_by_ref=(
                    (m07_hr.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_hr)),
                    (m07_pend.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_pend)),
                    (m07_obs.pinned_version_ref or "", PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07_obs)),
                ),
            ),
        )
        assert out_mix.batch_result is not None
        # Only HISTORICAL_RESTART ESTABLISHED/NO (root "10") enqueues; PENDING/UNKNOWN ("20") and OBSERVE ("30") do NOT
        self.assertEqual(1, len(out_mix.batch_result.review_queue_proposals))
        hr_prop = out_mix.batch_result.review_queue_proposals[0]
        self.assertEqual("10", hr_prop.representative_root_id)
        self.assertEqual("ML-2024-007", hr_prop.resolved_mainline_id)
        self.assertEqual(RecommendationAction.PROPOSE_HISTORICAL_RESTART, hr_prop.recommendation_action)
        self.assertEqual(ArtifactStatus.PARTIAL, out_mix.batch_result.decisions[0].candidate_status)

        # (b) persist_to_m12=False -> keeps computed status/digest, forces outer NOT_PUBLISHED
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_unsaved.save_status)
        self.assertEqual(ArtifactStatus.PARTIAL, batch.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, batch.digest_publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, batch.publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_unsaved.publish_eligibility)
        self.assertTrue(verify_m08_digest(batch))

        # (c) Initiated save (persist_to_m12=True) complete failure complement
        failure_cases: list[tuple[AdjudicationHandoverReceipt | None, str | None, str]] = [
            (None, "IOError: connection refused", "M08_M12_SAVE_FAILED"),
            (None, None, "M08_M12_SAVE_FAILED"),
            (
                AdjudicationHandoverReceipt(SaveStatus.SAVE_FAILED, None, None, "M12_DISK_FULL"),
                None,
                "M08_M12_SAVE_FAILED",
            ),
            (
                AdjudicationHandoverReceipt(
                    SaveStatus.SAVE_FAILED, None, None, "M08_ADJUDICATION_VERSION_CONFLICT"
                ),
                None,
                "M08_ADJUDICATION_VERSION_CONFLICT",
            ),
            # Anomalous NOT_ATTEMPTED receipt even when ref and digest are populated!
            (
                AdjudicationHandoverReceipt(
                    SaveStatus.NOT_ATTEMPTED, "m12:m08:v1", batch.content_digest
                ),
                None,
                "M08_M12_SAVE_FAILED",
            ),
            (
                AdjudicationHandoverReceipt(SaveStatus.SAVED, None, batch.content_digest),
                None,
                "M08_M12_SAVE_FAILED",
            ),
            (
                AdjudicationHandoverReceipt(SaveStatus.SAVED, "   ", batch.content_digest),
                None,
                "M08_M12_SAVE_FAILED",
            ),
            (
                AdjudicationHandoverReceipt(SaveStatus.SAVED, "m12:m08:v1", None),
                None,
                "M08_PINNED_VERSION_MISMATCH",
            ),
            (
                AdjudicationHandoverReceipt(SaveStatus.SAVED, "m12:m08:v1", "f" * 64),
                None,
                "M08_PINNED_VERSION_MISMATCH",
            ),
        ]
        for receipt, exc_msg, exp_diag_code in failure_cases:
            out_fail = apply_adjudication_handover_receipt(
                batch,
                persist_to_m12=True,
                receipt=receipt,
                save_exception=exc_msg,
            )
            assert out_fail.batch_result is not None
            self.assertEqual(SaveStatus.SAVE_FAILED, out_fail.save_status)
            self.assertIsNone(out_fail.pinned_version_ref)
            self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_fail.publish_eligibility)
            self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_fail.batch_result.publish_eligibility)
            self.assertEqual(ArtifactStatus.FAILED, out_fail.job_status)
            # Computed artifact_status, digest_publish_eligibility, content_digest untouched
            self.assertEqual(batch.artifact_status, out_fail.batch_result.artifact_status)
            self.assertEqual(
                batch.digest_publish_eligibility,
                out_fail.batch_result.digest_publish_eligibility,
            )
            self.assertEqual(batch.content_digest, out_fail.batch_result.content_digest)
            self.assertTrue(verify_m08_digest(out_fail.batch_result))
            self.assertIn(exp_diag_code, {d.code for d in out_fail.handover_diagnostics})

    # ------------------------------------------------------------------
    # U-M08-12: M08-DIGEST-v1 Golden Vector (7,073 bytes) & deterministic rerun
    # ------------------------------------------------------------------
    def test_u_m08_12_golden_vector_and_deterministic_rerun(self) -> None:
        req, bundle = _build_golden_inputs()
        out = evaluate_mainline_adjudication_from_inputs(req, bundle)
        assert out.batch_result is not None
        batch = out.batch_result

        preimage_bytes = canonical_digest_preimage(batch).encode("utf-8")
        self.assertEqual(GOLDEN_BYTES, len(preimage_bytes))
        self.assertEqual(GOLDEN_SHA256, batch.content_digest)
        self.assertEqual(GOLDEN_SHA256, compute_content_digest(batch))
        self.assertEqual(DIGEST_SCHEMA_VERSION, batch.digest_schema_version)

        # Equivalent UTC cutoff + different run_id + saved vs unsaved vs save-failed -> identical SHA-256
        out_utc = evaluate_mainline_adjudication_from_inputs(
            replace(req, cutoff_at=CUTOFF_M08_UTC, run_id="different-run-id-999"),
            bundle,
        )
        assert out_utc.batch_result is not None
        self.assertEqual(GOLDEN_SHA256, out_utc.batch_result.content_digest)

        out_saved = apply_adjudication_handover_receipt(
            batch,
            persist_to_m12=True,
            receipt=AdjudicationHandoverReceipt(
                SaveStatus.SAVED, "m12:m08:20261203:v1", GOLDEN_SHA256
            ),
        )
        assert out_saved.batch_result is not None
        self.assertEqual(GOLDEN_SHA256, out_saved.batch_result.content_digest)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_saved.publish_eligibility)
        self.assertEqual(SaveStatus.SAVED, out_saved.save_status)

        out_failed = apply_adjudication_handover_receipt(
            batch,
            persist_to_m12=True,
            receipt=AdjudicationHandoverReceipt(SaveStatus.SAVE_FAILED, None, None),
        )
        assert out_failed.batch_result is not None
        self.assertEqual(GOLDEN_SHA256, out_failed.batch_result.content_digest)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_failed.publish_eligibility)

    # ------------------------------------------------------------------
    # U-M08-13: Default version identity determinism, anti-collision & version conflict
    # ------------------------------------------------------------------
    def test_u_m08_13_default_version_anti_collision_and_version_conflict(self) -> None:
        req_base, bundle = _build_golden_inputs()
        req_a = replace(req_base, adjudication_version=None, run_id="run-a", cutoff_at=CUTOFF_M08_SH)
        req_b = replace(
            req_base,
            adjudication_version=None,
            run_id="run-b",
            purpose="ANOTHER_PURPOSE",
            cutoff_at=CUTOFF_M08_UTC,
            candidate_eval_bindings=tuple(reversed(req_base.candidate_eval_bindings)),
        )
        out_a = evaluate_mainline_adjudication_from_inputs(req_a, bundle)
        out_b = evaluate_mainline_adjudication_from_inputs(req_b, bundle)
        assert out_a.batch_result is not None and out_b.batch_result is not None
        self.assertEqual(out_a.batch_result.adjudication_version, out_b.batch_result.adjudication_version)
        self.assertEqual(out_a.batch_result.content_digest, out_b.batch_result.content_digest)
        self.assertEqual(
            [d.decision_id for d in out_a.batch_result.decisions],
            [d.decision_id for d in out_b.batch_result.decisions],
        )
        self.assertEqual(
            [p.proposal_id for p in out_a.batch_result.review_queue_proposals],
            [p.proposal_id for p in out_b.batch_result.review_queue_proposals],
        )

        # Target ordering invariance
        v_t1 = derive_adjudication_version(
            replace(req_a, target_representative_root_ids=("205", "1")),
            m05_candidate_set_version=M05_SET_VER,
        )
        v_t2 = derive_adjudication_version(
            replace(req_a, target_representative_root_ids=("1", "205", "1")),
            m05_candidate_set_version=M05_SET_VER,
        )
        self.assertEqual(v_t1, v_t2)

        # (b) Anti-collision under same M05: changing M06/M07 ref, or target None vs ("1",) vs ()
        v_all = out_a.batch_result.adjudication_version
        v_sub = derive_adjudication_version(
            replace(req_a, target_representative_root_ids=("1",)),
            m05_candidate_set_version=M05_SET_VER,
        )
        v_empty = derive_adjudication_version(
            replace(req_a, target_representative_root_ids=()),
            m05_candidate_set_version=M05_SET_VER,
        )
        v_diff_m06 = derive_adjudication_version(
            replace(
                req_a,
                candidate_eval_bindings=(
                    CandidateEvalBinding(
                        "1", "m12:m06:20261203:root1:v2", "m12:m07:20261203:root1:v1"
                    ),
                    req_a.candidate_eval_bindings[1],
                ),
            ),
            m05_candidate_set_version=M05_SET_VER,
        )
        v_diff_m07 = derive_adjudication_version(
            replace(
                req_a,
                candidate_eval_bindings=(
                    CandidateEvalBinding(
                        "1", "m12:m06:20261203:root1:v1", "m12:m07:20261203:root1:v2"
                    ),
                    req_a.candidate_eval_bindings[1],
                ),
            ),
            m05_candidate_set_version=M05_SET_VER,
        )
        distinct_versions = {v_all, v_sub, v_empty, v_diff_m06, v_diff_m07}
        self.assertEqual(5, len(distinct_versions))

        # (c) Version conflict vs idempotent reuse
        req_persist = replace(req_base, persist_to_m12=True)
        out_conflict = evaluate_mainline_adjudication_from_inputs(
            req_persist,
            replace(
                bundle,
                handover_receipt=AdjudicationHandoverReceipt(
                    save_status=SaveStatus.SAVE_FAILED,
                    pinned_version_ref=None,
                    echoed_content_digest=None,
                    error_code="M08_ADJUDICATION_VERSION_CONFLICT",
                ),
            ),
        )
        self.assertEqual(SaveStatus.SAVE_FAILED, out_conflict.save_status)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_conflict.publish_eligibility)
        self.assertEqual(ArtifactStatus.FAILED, out_conflict.job_status)
        self.assertIn(
            "M08_ADJUDICATION_VERSION_CONFLICT",
            {d.code for d in out_conflict.handover_diagnostics},
        )

        # Idempotent reuse: same adjudication_version + same content_digest -> SAVED
        out_idem = evaluate_mainline_adjudication_from_inputs(
            req_persist,
            replace(
                bundle,
                handover_receipt=AdjudicationHandoverReceipt(
                    save_status=SaveStatus.SAVED,
                    pinned_version_ref="m12:m08:20261203:v1",
                    echoed_content_digest=GOLDEN_SHA256,
                ),
            ),
        )
        self.assertEqual(SaveStatus.SAVED, out_idem.save_status)
        self.assertEqual("m12:m08:20261203:v1", out_idem.pinned_version_ref)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_idem.publish_eligibility)
        self.assertEqual(ArtifactStatus.PARTIAL, out_idem.job_status)

    # ------------------------------------------------------------------
    # Defensive guard check on adjudicate_matrix_cell
    # ------------------------------------------------------------------
    def test_adjudicate_matrix_cell_defensive_row_12_guard(self) -> None:
        row, ml, odt, act, codes, st = adjudicate_matrix_cell(
            logic_state=LogicState.TRUE,
            logic_level=LogicLevel.WEAK,
            line_classification=LineClassification.FAST_LINE,  # illegal triplet
            effective_market_state=EffectiveMarketState.STRONG,
            identity_classification=IdentityClassification.FIRST_TIME,
            m05_artifact_status=ArtifactStatus.COMPLETE,
            m06_artifact_status=ArtifactStatus.COMPLETE,
            m07_artifact_status=ArtifactStatus.COMPLETE,
        )
        self.assertEqual(MatrixRowId.ROW_12, row)
        self.assertEqual(MainlineDecision.BLOCKED, ml)
        self.assertEqual(OneDayTourDecision.UNKNOWN, odt)
        self.assertEqual(RecommendationAction.BLOCKED_NO_RECOMMENDATION, act)
        self.assertEqual(ArtifactStatus.BLOCKED, st)
        self.assertIn("M08_M06_CONTRACT_VIOLATION", codes)


class M08Stage3C4ReceiptQueueTests(unittest.TestCase):
    """Stage-3 C4 narrow exception, F-12 receipt and queue closure.

    Pure immutable rows into the real engine only; no doubles of any layer.
    """

    def _evaluate_one(self, m06, m07):
        out = evaluate_mainline_adjudication_from_inputs(
            _make_req(bindings=(CandidateEvalBinding(
                "1", m06.pinned_version_ref, m07.pinned_version_ref),)),
            M08PureInputBundle(
                m05_read_result=_make_m05_read(_make_m05_set((_make_cluster("1"),))),
                m06_reads_by_ref=((
                    m06.pinned_version_ref or "",
                    PinnedM06ReadResult(ArtifactStatus.COMPLETE, m06)),),
                m07_reads_by_ref=((
                    m07.pinned_version_ref or "",
                    PinnedM07ReadResult(ArtifactStatus.COMPLETE, m07)),),
            ),
        )
        assert out.batch_result is not None
        return out.batch_result

    def _credible_withheld(self, coverage):
        return _make_m07_view(
            "1",
            effective_market_state=EffectiveMarketState.UNKNOWN,
            scope_coverage_state=coverage,
            has_internal_scope_conflict=False,
            artifact_status=ArtifactStatus.UNKNOWN,
            publish_eligibility=PublishEligibility.WITHHELD,
            diagnostics=(Diagnostic(
                code="M07_COVERAGE_UNKNOWN", field="scope_coverage_state",
                key=("1",), message="upstream credible unknown"),),
        )

    def test_c4_credible_withheld_unknown_s1_s3_enters_row_10(self) -> None:
        for coverage in (ScopeCoverageState.FULL_COVERED,
                         ScopeCoverageState.LOCAL_REP_ONLY,
                         ScopeCoverageState.INSUFFICIENT_COVERAGE):
            with self.subTest(coverage=coverage):
                batch = self._evaluate_one(
                    _make_m06_view("1"), self._credible_withheld(coverage))
                dec = batch.decisions[0]
                self.assertEqual(MatrixRowId.ROW_10, dec.matched_matrix_row)
                self.assertEqual(AdjudicationDisposition.MATRIX_ADJUDICATED,
                                 dec.adjudication_disposition)
                self.assertNotIn("M08_M07_PUBLISH_DISALLOWED",
                                 dec.decision_reason_codes)
                codes = {d.code for d in dec.diagnostics}
                self.assertIn("M07_COVERAGE_UNKNOWN", codes)  # payload diag kept
                self.assertNotIn("M08_M07_PUBLISH_DISALLOWED", codes)
                self.assertEqual((), batch.review_queue_proposals)
        # Existing publishable path is not tightened by C4.
        dec = self._evaluate_one(
            _make_m06_view("1"),
            replace(self._credible_withheld(ScopeCoverageState.LOCAL_REP_ONLY),
                    publish_eligibility=PublishEligibility.PUBLISHABLE),
        ).decisions[0]
        self.assertEqual(MatrixRowId.ROW_10, dec.matched_matrix_row)

    def test_c4_untrusted_or_conflicting_withheld_stays_row_12(self) -> None:
        base = self._credible_withheld(ScopeCoverageState.LOCAL_REP_ONLY)
        cases = {
            "s4": (replace(base, scope_coverage_state=(
                        ScopeCoverageState.UNRESOLVED_OR_CONFLICT)),
                   "M08_M07_SCOPE_CONFLICT"),
            "conflict_true": (replace(base, has_internal_scope_conflict=True),
                              "M08_M07_SCOPE_CONFLICT"),
            "conflict_none": (replace(base, has_internal_scope_conflict=None),
                              "M08_M07_CONTRACT_VIOLATION"),
            "binding": (replace(base, scope_version="m05-other-v9"),
                        "M08_SCOPE_BINDING_MISMATCH"),
            "cutoff": (replace(base, cutoff_at=CUTOFF_M08_SH + timedelta(minutes=1)),
                       "M08_CUTOFF_ORDER_VIOLATION"),
            "blocked_artifact": (replace(base, artifact_status=ArtifactStatus.BLOCKED),
                                 "M08_M07_CONTRACT_VIOLATION"),
            "not_evaluable": (replace(
                                  base,
                                  artifact_status=ArtifactStatus.NOT_EVALUABLE),
                              "M08_M07_CONTRACT_VIOLATION"),
            "not_published": (replace(
                                  base,
                                  publish_eligibility=PublishEligibility.NOT_PUBLISHED),
                              "M08_M07_PUBLISH_DISALLOWED"),
            "unsaved": (replace(base, save_status=SaveStatus.NOT_ATTEMPTED),
                        "M08_UPSTREAM_MISSING_OR_UNPINNED"),
            "withheld_positive": (
                _make_m07_view(
                    "1", effective_market_state=EffectiveMarketState.STRONG,
                    scope_coverage_state=ScopeCoverageState.FULL_COVERED,
                    artifact_status=ArtifactStatus.COMPLETE,
                    publish_eligibility=PublishEligibility.WITHHELD),
                "M08_M07_PUBLISH_DISALLOWED"),
            "positive_non_full": (
                _make_m07_view(
                    "1", effective_market_state=EffectiveMarketState.STRONG,
                    scope_coverage_state=ScopeCoverageState.LOCAL_REP_ONLY),
                "M08_M07_CONTRACT_VIOLATION"),
        }
        for name, (m07, expected) in cases.items():
            with self.subTest(case=name):
                dec = self._evaluate_one(_make_m06_view("1"), m07).decisions[0]
                self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
                self.assertIn(expected, dec.decision_reason_codes)

    def test_c4_row_12_priority_and_no_m06_exception(self) -> None:
        credible = self._credible_withheld(ScopeCoverageState.INSUFFICIENT_COVERAGE)
        # Any M06 rejection keeps the whole candidate on ROW_12, with the
        # M07 publish violation still reported: the exemption applies only
        # when it is the candidate's sole violation.
        dec = self._evaluate_one(
            replace(_make_m06_view("1"), m05_candidate_set_version="m05-other-v9"),
            credible).decisions[0]
        self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
        self.assertIn("M08_SCOPE_BINDING_MISMATCH", dec.decision_reason_codes)
        self.assertIn("M08_M07_PUBLISH_DISALLOWED", dec.decision_reason_codes)
        # M06 has no symmetric exception, even for a legal triplet, and the
        # formal S-leg NOT_EVALUABLE/null shape is never let through.
        for m06 in (
            replace(_make_m06_view("1"),
                    publish_eligibility=PublishEligibility.WITHHELD),
            _make_m06_view(
                "1", logic_state=None, logic_level=None,
                line_classification=None, logic_type=None,
                artifact_status=ArtifactStatus.NOT_EVALUABLE,
                publish_eligibility=PublishEligibility.WITHHELD),
        ):
            dec = self._evaluate_one(m06, _make_m07_view("1")).decisions[0]
            self.assertEqual(MatrixRowId.ROW_12, dec.matched_matrix_row)
            self.assertIn("M08_M06_PUBLISH_DISALLOWED", dec.decision_reason_codes)

    def test_queue_36_legal_cells_no_leak(self) -> None:
        cells = established = 0
        for logic_state, logic_level, line in sorted(
                VALID_M06_TRIPLETS, key=lambda t: tuple(x.value for x in t)):
            for market in EffectiveMarketState:
                m06 = _make_m06_view(
                    "1", logic_state=logic_state, logic_level=logic_level,
                    line_classification=line)
                if market is EffectiveMarketState.UNKNOWN:
                    m07 = self._credible_withheld(
                        ScopeCoverageState.INSUFFICIENT_COVERAGE)
                else:
                    m07 = _make_m07_view("1", effective_market_state=market)
                batch = self._evaluate_one(m06, m07)
                dec = batch.decisions[0]
                cells += 1
                self.assertEqual(AdjudicationDisposition.MATRIX_ADJUDICATED,
                                 dec.adjudication_disposition)
                if dec.mainline_decision is MainlineDecision.ESTABLISHED:
                    established += 1
                    self.assertEqual(OneDayTourDecision.NO,
                                     dec.one_day_tour_decision)
                    self.assertEqual(1, len(batch.review_queue_proposals))
                    prop = batch.review_queue_proposals[0]
                    self.assertTrue(prop.requires_human_confirmation)
                    self.assertFalse(prop.formal_effect_applied)
                else:
                    self.assertEqual((), batch.review_queue_proposals)
        self.assertEqual(36, cells)
        self.assertGreater(established, 0)

    def test_receipt_tail_extension_and_diagnostics_passthrough(self) -> None:
        # Old positional shape: fourth position is still error_code.
        old = AdjudicationHandoverReceipt(
            SaveStatus.SAVE_FAILED, None, None, "M08_ADJUDICATION_VERSION_CONFLICT")
        self.assertEqual("M08_ADJUDICATION_VERSION_CONFLICT", old.error_code)
        self.assertFalse(old.idempotent_reused)
        self.assertEqual((), old.diagnostics)
        self.assertIsNone(old.persisted_at)

        req, bundle = _build_golden_inputs()
        batch = evaluate_mainline_adjudication_from_inputs(req, bundle).batch_result
        assert batch is not None
        diag = Diagnostic(code="M12_VERSION_CONFLICT", field="natural_version_key",
                          key=(batch.adjudication_version,),
                          message="original M12 diagnostic")
        saved = apply_adjudication_handover_receipt(
            batch, persist_to_m12=True,
            receipt=AdjudicationHandoverReceipt(
                SaveStatus.SAVED, "m12:m08:v1", batch.content_digest,
                idempotent_reused=True, diagnostics=(diag,),
                persisted_at=datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc)))
        self.assertEqual(SaveStatus.SAVED, saved.save_status)
        self.assertEqual((diag,), saved.handover_diagnostics)
        # Conflict: mapped M08 code plus the original M12 diagnostic.
        conflict = apply_adjudication_handover_receipt(
            batch, persist_to_m12=True,
            receipt=replace(old, diagnostics=(diag,)))
        self.assertEqual(SaveStatus.SAVE_FAILED, conflict.save_status)
        self.assertEqual(
            {"M08_ADJUDICATION_VERSION_CONFLICT", "M12_VERSION_CONFLICT"},
            {d.code for d in conflict.handover_diagnostics})
        # Non-None persisted_at must be aware UTC; reused only on SAVED.
        for receipt in (
            AdjudicationHandoverReceipt(
                SaveStatus.SAVED, "m12:m08:v1", batch.content_digest,
                persisted_at=datetime(2026, 12, 3, 16, 0)),
            AdjudicationHandoverReceipt(
                SaveStatus.SAVED, "m12:m08:v1", batch.content_digest,
                persisted_at=CUTOFF_M08_SH),
            AdjudicationHandoverReceipt(
                SaveStatus.SAVE_FAILED, None, None, "X", idempotent_reused=True),
        ):
            out = apply_adjudication_handover_receipt(
                batch, persist_to_m12=True, receipt=receipt)
            self.assertEqual(SaveStatus.SAVE_FAILED, out.save_status)
            self.assertIn("M08_M12_SAVE_FAILED",
                          {d.code for d in out.handover_diagnostics})

if __name__ == "__main__":
    unittest.main()
