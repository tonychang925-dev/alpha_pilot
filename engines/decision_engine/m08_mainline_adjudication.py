"""Pure M08 Mainline Establishment Adjudication engine (Contract v0.1.1, Design v0.1.1, RC-07b).

100% deterministic module:
- C1: Request precheck, M05 batch admission, cluster invariant validation, M06/M07 binding/cutoff/contract guards
- C2: 12-row Logic x Market deterministic adjudication matrix (36 legal cells + 156 illegal triplet rejections)
- C3: Evidence/belief layer separation (AP-R24) and diagnostic physical isolation (boundary constraint 10)
- C4: Candidate status/action finalization, 8-combination batch aggregation (B1-B8 + FAILED), 3-deliverable projection
- C5: Immutable packaging, M08-DIGEST-v1 deterministic SHA-256, and append-only M12 handover (zero-swallow failure)

Zero SQL, zero database connections, zero LLM calls, zero formal ledger writes,
zero fallback/mock/stub logic, and strict Phase 1A CURRENT_READ enforcement.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import fields, replace
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    MemberIdentityDiagnostic,
    PublishEligibility,
    SaveStatus,
)
from core.contracts.m08 import (
    BELIEF_PROXY_USAGE_MODE,
    DIGEST_SCHEMA_VERSION,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    FORBIDDEN_INPUT_KEYS,
    M08_ADJUDICATION_VERSION_CONFLICT,
    READ_SEMANTICS_PHASE1A,
    AdjudicationDisposition,
    AdjudicationHandoverReceipt,
    CandidateEvalBinding,
    CandidateScopeSnapshot,
    CounterEvidenceSufficiency,
    DailyAdjudicationRowProjection,
    EffectiveMarketState,
    IsolatedDiagnosticsRef,
    LineClassification,
    LogicEvidenceRef,
    LogicLevel,
    LogicState,
    M06LogicResultView,
    M07MarketResultView,
    M08PureInputBundle,
    M12AdjudicationAssetReadPort,
    M12AdjudicationHandoverPort,
    MainlineAdjudicationBatchResult,
    MainlineAdjudicationRequest,
    MainlineAdjudicationRunOutput,
    MainlineDecision,
    MainlineEstablishmentDecision,
    MarketEvidenceRef,
    MatrixRowId,
    OneDayTourDecision,
    PinnedM05ReadResult,
    PinnedM06ReadResult,
    PinnedM07ReadResult,
    RecommendationAction,
    ReviewQueueProposal,
    ScopeCoverageState,
    UnverifiedScopeEvidence,
)


# ---------------------------------------------------------------------------
# Closed Valid M06 Logic Triplets & Constants (Contract §3.1(2) & §3.2)
# ---------------------------------------------------------------------------

VALID_M06_TRIPLETS: frozenset[tuple[LogicState, LogicLevel, LineClassification]] = (
    frozenset(
        {
            (LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE),            # L1
            (LogicState.TRUE, LogicLevel.MODERATE, LineClassification.FAST_LINE),          # L2
            (LogicState.TRUE, LogicLevel.STRONG, LineClassification.SLOW_LINE),            # L3
            (LogicState.TRUE, LogicLevel.MODERATE, LineClassification.SLOW_LINE),          # L4
            (LogicState.TRUE, LogicLevel.STRONG, LineClassification.UNKNOWN),              # L5
            (LogicState.TRUE, LogicLevel.MODERATE, LineClassification.UNKNOWN),            # L6
            (LogicState.TRUE, LogicLevel.WEAK, LineClassification.WEAK_LOGIC_CANDIDATE),   # L7
            (LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN),            # L8
            (LogicState.UNKNOWN, LogicLevel.UNKNOWN, LineClassification.UNKNOWN),          # L9
        }
    )
)

_EXPECTED_DISPATCH_BY_IDENTITY: Mapping[
    IdentityClassification, DownstreamDispatchEligibility
] = {
    IdentityClassification.FIRST_TIME: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.HISTORICAL_RESTART: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.LIVE_EXISTING: DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
    IdentityClassification.BLOCKED: DownstreamDispatchEligibility.STOPPED_BLOCKED,
}

_REQUEST_ALLOWED_FIELDS: frozenset[str] = frozenset(
    f.name for f in fields(MainlineAdjudicationRequest)
)

_POSITIVE_MARKET_STATES: frozenset[EffectiveMarketState] = frozenset(
    {
        EffectiveMarketState.STRONG,
        EffectiveMarketState.MEDIUM,
        EffectiveMarketState.WEAK,
    }
)

_CREDIBLE_UNKNOWN_COVERAGE_STATES: frozenset[ScopeCoverageState] = frozenset(
    {
        ScopeCoverageState.FULL_COVERED,
        ScopeCoverageState.LOCAL_REP_ONLY,
        ScopeCoverageState.INSUFFICIENT_COVERAGE,
    }
)


# ---------------------------------------------------------------------------
# Time, Canonical JSON & Validation Helpers
# ---------------------------------------------------------------------------


def is_valid_aware_datetime(value: object) -> bool:
    if not isinstance(value, datetime):
        return False
    if value.tzinfo is None:
        return False
    return value.tzinfo.utcoffset(value) is not None


def _is_plain_date(value: object) -> bool:
    return isinstance(value, date) and not isinstance(value, datetime)


def to_utc_micro_iso(dt: datetime) -> str:
    if not is_valid_aware_datetime(dt):
        raise ValueError("datetime must be timezone-aware with non-None utcoffset")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _serialize_cutoff_for_seed_or_digest(dt: object) -> str | None:
    if is_valid_aware_datetime(dt):
        assert isinstance(dt, datetime)
        return to_utc_micro_iso(dt)
    if isinstance(dt, datetime):
        return f"INVALID_CUTOFF:{dt.isoformat()}"
    return None


def _is_non_blank_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def is_forbidden_implicit_version(token: object) -> bool:
    if not _is_non_blank_str(token):
        return True
    assert isinstance(token, str)
    return token.strip().lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS


def _is_canonical_member_tuple(members: object) -> bool:
    if not isinstance(members, (tuple, list)) or len(members) == 0:
        return False
    if any(not _is_non_blank_str(m) for m in members):
        return False
    tup = tuple(members)
    return tuple(sorted(set(tup))) == tup


def _canonical_json(obj: Any) -> str:
    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _dedup_sort_diagnostics(
    diagnostics: Sequence[Diagnostic],
) -> tuple[Diagnostic, ...]:
    seen: dict[tuple[str, str, str, str], Diagnostic] = {}
    for d in diagnostics:
        key_list = list(d.key) if d.key is not None else []
        sort_key = (d.code, d.field or "", _canonical_json(key_list), d.message)
        if sort_key not in seen:
            seen[sort_key] = d
    return tuple(seen[k] for k in sorted(seen))


def _sort_member_identity_diagnostics(
    items: Sequence[MemberIdentityDiagnostic] | None,
) -> tuple[MemberIdentityDiagnostic, ...]:
    if not items:
        return ()
    return tuple(sorted(items, key=lambda m: m.member_root_id))


def _serialize_diagnostics_for_digest(
    diagnostics: Sequence[Diagnostic],
) -> list[dict[str, Any]]:
    ordered = _dedup_sort_diagnostics(diagnostics)
    return [
        {
            "code": d.code,
            "field": d.field,
            "key": list(d.key) if d.key is not None else None,
            "message": d.message,
        }
        for d in ordered
    ]


def _serialize_member_diagnostic_for_digest(
    m: MemberIdentityDiagnostic,
) -> dict[str, Any]:
    return {
        "active_permanent_mainline_ids": sorted(m.active_permanent_mainline_ids),
        "diagnostics": _serialize_diagnostics_for_digest(m.diagnostics),
        "live_mainline_id": m.live_mainline_id,
        "live_status": m.live_status.value,
        "member_root_id": m.member_root_id,
        "query_status": m.query_status.value,
    }


def _serialize_unverified_scope_evidence(
    ev: UnverifiedScopeEvidence,
) -> dict[str, Any]:
    # Contract §4.1: preserve raw_member_root_ids verbatim (never sort or deduplicate)
    return {
        "m05_candidate_set_version": ev.m05_candidate_set_version,
        "m05_pinned_version_ref": ev.m05_pinned_version_ref,
        "raw_downstream_dispatch_eligibility": ev.raw_downstream_dispatch_eligibility,
        "raw_identity_classification": ev.raw_identity_classification,
        "raw_member_root_ids": list(ev.raw_member_root_ids),
        "raw_representative_root_id": ev.raw_representative_root_id,
        "raw_resolved_mainline_id": ev.raw_resolved_mainline_id,
    }


def _compute_unverified_ev_hash_12(ev: UnverifiedScopeEvidence) -> str:
    payload = _canonical_json(_serialize_unverified_scope_evidence(ev)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:12]


# ---------------------------------------------------------------------------
# Deterministic Version Identity Derivation (Contract §4.1)
# ---------------------------------------------------------------------------


def derive_adjudication_version(
    request: MainlineAdjudicationRequest,
    *,
    m05_candidate_set_version: str | None,
) -> str:
    """Derive deterministic immutable adjudication_version (Contract §4.1).

    If request.adjudication_version is explicitly provided and valid, returns it verbatim.
    Otherwise binds exact 8 deterministic inputs (excluding run_id, purpose, persist_to_m12)
    so identical reruns match and distinct bindings/subsets/cutoffs never collide.
    """

    if request.adjudication_version is not None and not is_forbidden_implicit_version(
        request.adjudication_version
    ):
        return request.adjudication_version

    sorted_bindings = sorted(
        request.candidate_eval_bindings,
        key=lambda b: (
            b.representative_root_id if isinstance(b.representative_root_id, str) else "",
            b.m06_pinned_version_ref or "",
            b.m07_pinned_version_ref or "",
        ),
    )
    bindings_seed = [
        {
            "m06_pinned_version_ref": b.m06_pinned_version_ref,
            "m07_pinned_version_ref": b.m07_pinned_version_ref,
            "representative_root_id": b.representative_root_id,
        }
        for b in sorted_bindings
    ]

    if request.target_representative_root_ids is None:
        targets_seed: list[str] | None = None
    else:
        targets_seed = sorted(set(request.target_representative_root_ids))

    trade_date_iso = (
        request.trade_date.isoformat() if _is_plain_date(request.trade_date) else None
    )
    trade_date_compact = (
        request.trade_date.strftime("%Y%m%d")
        if _is_plain_date(request.trade_date)
        else "00000000"
    )

    version_seed = {
        "candidate_eval_bindings": bindings_seed,
        "cutoff_at": _serialize_cutoff_for_seed_or_digest(request.cutoff_at),
        "m05_candidate_set_version": m05_candidate_set_version,
        "m05_pinned_version_ref": request.m05_pinned_version_ref,
        "read_semantics": request.read_semantics,
        "rule_version": request.rule_version,
        "target_representative_root_ids": targets_seed,
        "trade_date": trade_date_iso,
    }
    input_fingerprint = hashlib.sha256(
        _canonical_json(version_seed).encode("utf-8")
    ).hexdigest()[:16]

    if _is_non_blank_str(m05_candidate_set_version):
        return f"m08-{trade_date_compact}-{m05_candidate_set_version}-{input_fingerprint}"
    return f"m08-{trade_date_compact}-precheck-{input_fingerprint}"


# ---------------------------------------------------------------------------
# Deterministic Digest Engine (M08-DIGEST-v1, Contract §4.1 & §4.2)
# ---------------------------------------------------------------------------


def _decision_order_key(dec: MainlineEstablishmentDecision) -> tuple[int, str]:
    if dec.scope_snapshot is not None:
        return (0, dec.scope_snapshot.representative_root_id)
    return (1, dec.decision_id)


def _serialize_decision_for_digest(
    dec: MainlineEstablishmentDecision,
) -> dict[str, Any]:
    if dec.scope_snapshot is not None:
        snap = dec.scope_snapshot
        scope_dict: dict[str, Any] | None = {
            "downstream_dispatch_eligibility": snap.downstream_dispatch_eligibility.value,
            "identity_classification": snap.identity_classification.value,
            "m05_candidate_set_version": snap.m05_candidate_set_version,
            "m05_pinned_version_ref": snap.m05_pinned_version_ref,
            "member_root_ids": sorted(snap.member_root_ids),
            "representative_root_id": snap.representative_root_id,
            "resolved_mainline_id": snap.resolved_mainline_id,
        }
    else:
        scope_dict = None

    unverified_dict = (
        _serialize_unverified_scope_evidence(dec.unverified_scope_evidence)
        if dec.unverified_scope_evidence is not None
        else None
    )

    if dec.logic_evidence_ref is not None:
        le = dec.logic_evidence_ref
        logic_dict: dict[str, Any] | None = {
            "belief_layer_qualitative_refs": sorted(le.belief_layer_qualitative_refs),
            "counter_evidence_refs": sorted(le.counter_evidence_refs),
            "counter_evidence_sufficiency": (
                le.counter_evidence_sufficiency.value
                if isinstance(le.counter_evidence_sufficiency, Enum)
                else le.counter_evidence_sufficiency
            ),
            "line_classification": (
                le.line_classification.value
                if isinstance(le.line_classification, Enum)
                else le.line_classification
            ),
            "logic_level": (
                le.logic_level.value
                if isinstance(le.logic_level, Enum)
                else le.logic_level
            ),
            "logic_state": (
                le.logic_state.value
                if isinstance(le.logic_state, Enum)
                else le.logic_state
            ),
            "logic_type": le.logic_type,
            "m04_pinned_refs": sorted(le.m04_pinned_refs),
            "m06_pinned_version_ref": le.m06_pinned_version_ref,
            "supporting_evidence_refs": sorted(le.supporting_evidence_refs),
            "timeline_ref": le.timeline_ref,
        }
    else:
        logic_dict = None

    if dec.market_evidence_ref is not None:
        me = dec.market_evidence_ref
        market_dict: dict[str, Any] | None = {
            "belief_proxy_reference_view_ref": me.belief_proxy_reference_view_ref,
            "belief_proxy_usage_mode": me.belief_proxy_usage_mode,
            "credibility_diagnostic_refs": sorted(me.credibility_diagnostic_refs),
            "effective_market_state": (
                me.effective_market_state.value
                if isinstance(me.effective_market_state, Enum)
                else me.effective_market_state
            ),
            "evidence_bundle_ref": me.evidence_bundle_ref,
            "m07_pinned_version_ref": me.m07_pinned_version_ref,
            "scope_coverage_state": (
                me.scope_coverage_state.value
                if isinstance(me.scope_coverage_state, Enum)
                else me.scope_coverage_state
            ),
        }
    else:
        market_dict = None

    iso = dec.isolated_diagnostics_ref
    iso_dict = {
        "m05_member_identity_diagnostics": [
            _serialize_member_diagnostic_for_digest(m)
            for m in sorted(
                iso.m05_member_identity_diagnostics, key=lambda x: x.member_root_id
            )
        ],
        "m07_local_representative_diagnostic_refs": sorted(
            iso.m07_local_representative_diagnostic_refs
        ),
        "not_used_in_matrix": iso.not_used_in_matrix,
    }

    return {
        "adjudication_disposition": dec.adjudication_disposition.value,
        "candidate_status": dec.candidate_status.value,
        "decision_id": dec.decision_id,
        "decision_reason_codes": sorted(set(dec.decision_reason_codes)),
        "diagnostics": _serialize_diagnostics_for_digest(dec.diagnostics),
        "isolated_diagnostics_ref": iso_dict,
        "logic_evidence_ref": logic_dict,
        "m06_pinned_version_ref": dec.m06_pinned_version_ref,
        "m07_pinned_version_ref": dec.m07_pinned_version_ref,
        "mainline_decision": (
            dec.mainline_decision.value if dec.mainline_decision is not None else None
        ),
        "market_evidence_ref": market_dict,
        "matched_matrix_row": (
            dec.matched_matrix_row.value if dec.matched_matrix_row is not None else None
        ),
        "one_day_tour_decision": (
            dec.one_day_tour_decision.value
            if dec.one_day_tour_decision is not None
            else None
        ),
        "recommendation_action": dec.recommendation_action.value,
        "scope_snapshot": scope_dict,
        "summary_rationale": dec.summary_rationale,
        "unverified_scope_evidence": unverified_dict,
    }


def _serialize_daily_row_for_digest(
    row: DailyAdjudicationRowProjection,
) -> dict[str, Any]:
    return {
        "adjudication_version": row.adjudication_version,
        "candidate_status": row.candidate_status.value,
        "decision_id": row.decision_id,
        "identity_classification": (
            row.identity_classification.value
            if row.identity_classification is not None
            else None
        ),
        "m05_pinned_version_ref": row.m05_pinned_version_ref,
        "m06_pinned_version_ref": row.m06_pinned_version_ref,
        "m07_pinned_version_ref": row.m07_pinned_version_ref,
        "mainline_decision": (
            row.mainline_decision.value if row.mainline_decision is not None else None
        ),
        "matched_matrix_row": (
            row.matched_matrix_row.value if row.matched_matrix_row is not None else None
        ),
        "member_root_ids": (
            sorted(row.member_root_ids) if row.member_root_ids is not None else None
        ),
        "one_day_tour_decision": (
            row.one_day_tour_decision.value
            if row.one_day_tour_decision is not None
            else None
        ),
        "recommendation_action": row.recommendation_action.value,
        "representative_root_id": row.representative_root_id,
        "resolved_mainline_id": row.resolved_mainline_id,
        "trade_date": row.trade_date.isoformat(),
    }


def _serialize_review_queue_proposal_for_digest(
    prop: ReviewQueueProposal,
) -> dict[str, Any]:
    return {
        "decision_id": prop.decision_id,
        "formal_effect_applied": prop.formal_effect_applied,
        "identity_classification": prop.identity_classification.value,
        "mainline_decision": prop.mainline_decision.value,
        "member_root_ids": sorted(prop.member_root_ids),
        "one_day_tour_decision": prop.one_day_tour_decision.value,
        "proposal_id": prop.proposal_id,
        "recommendation_action": prop.recommendation_action.value,
        "representative_root_id": prop.representative_root_id,
        "requires_human_confirmation": prop.requires_human_confirmation,
        "resolved_mainline_id": prop.resolved_mainline_id,
        "trade_date": prop.trade_date.isoformat(),
    }


def canonical_digest_preimage(batch_result: MainlineAdjudicationBatchResult) -> str:
    """Build canonical M08-DIGEST-v1 UTF-8 JSON preimage (Contract §4.1 & §4.2).

    Explicitly excludes content_digest, publish_eligibility, run_id, and handover metadata.
    """

    ordered_pairs = sorted(
        zip(batch_result.decisions, batch_result.daily_row_projections),
        key=lambda pair: _decision_order_key(pair[0]),
    )
    ordered_decisions = [p[0] for p in ordered_pairs]
    ordered_rows = [p[1] for p in ordered_pairs]
    ordered_proposals = sorted(
        batch_result.review_queue_proposals,
        key=lambda p: p.representative_root_id,
    )

    preimage = {
        "adjudication_version": batch_result.adjudication_version,
        "artifact_status": batch_result.artifact_status.value,
        "cutoff_at": _serialize_cutoff_for_seed_or_digest(batch_result.cutoff_at),
        "daily_row_projections": [
            _serialize_daily_row_for_digest(r) for r in ordered_rows
        ],
        "decisions": [_serialize_decision_for_digest(d) for d in ordered_decisions],
        "diagnostics": _serialize_diagnostics_for_digest(batch_result.diagnostics),
        "digest_publish_eligibility": batch_result.digest_publish_eligibility.value,
        "digest_schema_version": batch_result.digest_schema_version,
        "m05_candidate_set_version": batch_result.m05_candidate_set_version,
        "m05_pinned_version_ref": batch_result.m05_pinned_version_ref,
        "read_semantics": batch_result.read_semantics,
        "review_queue_proposals": [
            _serialize_review_queue_proposal_for_digest(p) for p in ordered_proposals
        ],
        "rule_version": batch_result.rule_version,
        "trade_date": (
            batch_result.trade_date.isoformat()
            if _is_plain_date(batch_result.trade_date)
            else str(batch_result.trade_date)
        ),
    }
    return _canonical_json(preimage)


def compute_content_digest(batch_result: MainlineAdjudicationBatchResult) -> str:
    """Compute M08-DIGEST-v1 64-char lowercase hex SHA-256."""

    preimage_bytes = canonical_digest_preimage(batch_result).encode("utf-8")
    return hashlib.sha256(preimage_bytes).hexdigest()


def verify_m08_digest(batch_result: MainlineAdjudicationBatchResult) -> bool:
    """Verify batch_result.content_digest matches recomputed M08-DIGEST-v1."""

    return (
        batch_result.digest_schema_version == DIGEST_SCHEMA_VERSION
        and compute_content_digest(batch_result) == batch_result.content_digest
    )


# ---------------------------------------------------------------------------
# C2: 12-Row Logic x Market Deterministic Matrix (Contract §3.2)
# ---------------------------------------------------------------------------


def adjudicate_matrix_cell(
    *,
    logic_state: LogicState,
    logic_level: LogicLevel,
    line_classification: LineClassification,
    effective_market_state: EffectiveMarketState,
    identity_classification: IdentityClassification,
    m05_artifact_status: ArtifactStatus,
    m06_artifact_status: ArtifactStatus,
    m07_artifact_status: ArtifactStatus,
) -> tuple[
    MatrixRowId,
    MainlineDecision,
    OneDayTourDecision,
    RecommendationAction,
    tuple[str, ...],
    ArtifactStatus,
]:
    """Evaluate 36 legal cells of the 12-row Logic x Market matrix (ROW_01..ROW_11).

    Defensive guard: any non-legal triplet, invalid market state, or non-eligible identity
    falls closed to ROW_12 (BLOCKED / UNKNOWN).
    """

    triplet = (logic_state, logic_level, line_classification)
    if (
        triplet not in VALID_M06_TRIPLETS
        or not isinstance(effective_market_state, EffectiveMarketState)
        or identity_classification
        not in (
            IdentityClassification.FIRST_TIME,
            IdentityClassification.HISTORICAL_RESTART,
        )
    ):
        return (
            MatrixRowId.ROW_12,
            MainlineDecision.BLOCKED,
            OneDayTourDecision.UNKNOWN,
            RecommendationAction.BLOCKED_NO_RECOMMENDATION,
            ("M08_M06_CONTRACT_VIOLATION",),
            ArtifactStatus.BLOCKED,
        )

    # Strict mutually exclusive evaluation order (Contract §3.2):
    # 1. Market UNKNOWN -> ROW_10
    if effective_market_state is EffectiveMarketState.UNKNOWN:
        if logic_state is LogicState.UNKNOWN:
            reason_codes = (
                "M08_LOGIC_AND_MARKET_BOTH_UNKNOWN",
                "M08_MATRIX_LOGIC_UNKNOWN",
                "M08_MATRIX_MARKET_UNKNOWN",
            )
        else:
            reason_codes = ("M08_MATRIX_MARKET_UNKNOWN",)
        return (
            MatrixRowId.ROW_10,
            MainlineDecision.PENDING,
            OneDayTourDecision.UNKNOWN,
            RecommendationAction.HOLD_PENDING,
            reason_codes,
            ArtifactStatus.UNKNOWN,
        )

    # 2. Logic UNKNOWN (L9) with non-UNKNOWN market -> ROW_11
    if logic_state is LogicState.UNKNOWN:
        return (
            MatrixRowId.ROW_11,
            MainlineDecision.PENDING,
            OneDayTourDecision.UNKNOWN,
            RecommendationAction.HOLD_PENDING,
            ("M08_MATRIX_LOGIC_UNKNOWN",),
            ArtifactStatus.UNKNOWN,
        )

    # 3. Line UNKNOWN (L5 / L6) with non-UNKNOWN market -> ROW_05
    if (
        logic_state is LogicState.TRUE
        and logic_level in (LogicLevel.STRONG, LogicLevel.MODERATE)
        and line_classification is LineClassification.UNKNOWN
    ):
        return (
            MatrixRowId.ROW_05,
            MainlineDecision.PENDING,
            OneDayTourDecision.UNKNOWN,
            RecommendationAction.HOLD_PENDING,
            ("M08_MATRIX_LINE_UNKNOWN",),
            ArtifactStatus.UNKNOWN,
        )

    # 4. Deterministic branches (ROW_01..04, ROW_06..09)
    tripartite_status = (
        ArtifactStatus.COMPLETE
        if (
            m05_artifact_status is ArtifactStatus.COMPLETE
            and m06_artifact_status is ArtifactStatus.COMPLETE
            and m07_artifact_status is ArtifactStatus.COMPLETE
        )
        else ArtifactStatus.PARTIAL
    )
    establish_action = (
        RecommendationAction.PROPOSE_NEW_MAINLINE
        if identity_classification is IdentityClassification.FIRST_TIME
        else RecommendationAction.PROPOSE_HISTORICAL_RESTART
    )

    if (
        logic_state is LogicState.TRUE
        and logic_level in (LogicLevel.STRONG, LogicLevel.MODERATE)
        and line_classification is LineClassification.FAST_LINE
    ):
        row = (
            MatrixRowId.ROW_01
            if effective_market_state is EffectiveMarketState.WEAK
            else MatrixRowId.ROW_02
        )
        return (
            row,
            MainlineDecision.ESTABLISHED,
            OneDayTourDecision.NO,
            establish_action,
            ("M08_MATRIX_ESTABLISHED",),
            tripartite_status,
        )

    if (
        logic_state is LogicState.TRUE
        and logic_level in (LogicLevel.STRONG, LogicLevel.MODERATE)
        and line_classification is LineClassification.SLOW_LINE
    ):
        if effective_market_state in (
            EffectiveMarketState.MEDIUM,
            EffectiveMarketState.STRONG,
        ):
            return (
                MatrixRowId.ROW_03,
                MainlineDecision.ESTABLISHED,
                OneDayTourDecision.NO,
                establish_action,
                ("M08_MATRIX_ESTABLISHED",),
                tripartite_status,
            )
        return (
            MatrixRowId.ROW_04,
            MainlineDecision.NOT_ESTABLISHED,
            OneDayTourDecision.NO,
            RecommendationAction.OBSERVE_NOT_ESTABLISHED,
            ("M08_MATRIX_NOT_ESTABLISHED",),
            tripartite_status,
        )

    if (
        logic_state is LogicState.TRUE
        and logic_level is LogicLevel.WEAK
        and line_classification is LineClassification.WEAK_LOGIC_CANDIDATE
    ):
        if effective_market_state is EffectiveMarketState.STRONG:
            return (
                MatrixRowId.ROW_06,
                MainlineDecision.NOT_ESTABLISHED,
                OneDayTourDecision.YES,
                RecommendationAction.REJECT_ONE_DAY_TOUR,
                ("M08_MATRIX_ONE_DAY_TOUR",),
                tripartite_status,
            )
        return (
            MatrixRowId.ROW_07,
            MainlineDecision.NOT_ESTABLISHED,
            OneDayTourDecision.NO,
            RecommendationAction.OBSERVE_NOT_ESTABLISHED,
            ("M08_MATRIX_NOT_ESTABLISHED",),
            tripartite_status,
        )

    # L8: (FALSE, UNKNOWN, UNKNOWN) with confirmed sufficient counter-evidence
    if effective_market_state is EffectiveMarketState.STRONG:
        return (
            MatrixRowId.ROW_08,
            MainlineDecision.NOT_ESTABLISHED,
            OneDayTourDecision.YES,
            RecommendationAction.REJECT_ONE_DAY_TOUR,
            ("M08_MATRIX_ONE_DAY_TOUR",),
            tripartite_status,
        )
    return (
        MatrixRowId.ROW_09,
        MainlineDecision.NOT_ESTABLISHED,
        OneDayTourDecision.NO,
        RecommendationAction.OBSERVE_NOT_ESTABLISHED,
        ("M08_MATRIX_NOT_ESTABLISHED",),
        tripartite_status,
    )


# ---------------------------------------------------------------------------
# C4: 8-Combination Batch Aggregation (B1..B8 + FAILED, Contract §3.3)
# ---------------------------------------------------------------------------


def aggregate_batch_status(
    decisions: Sequence[MainlineEstablishmentDecision],
    *,
    m05_artifact_status: ArtifactStatus,
) -> tuple[ArtifactStatus, PublishEligibility]:
    """Deterministic batch aggregation (FAILED priority + B1..B8 exhaustive table)."""

    if any(d.candidate_status is ArtifactStatus.FAILED for d in decisions):
        return ArtifactStatus.FAILED, PublishEligibility.WITHHELD

    definitive_statuses = [
        d.candidate_status
        for d in decisions
        if d.candidate_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
    ]
    has_definitive = len(definitive_statuses) > 0
    has_unknown = any(d.candidate_status is ArtifactStatus.UNKNOWN for d in decisions)
    has_blocked = any(d.candidate_status is ArtifactStatus.BLOCKED for d in decisions)

    # B1: all skipped LIVE_EXISTING (0 definitive, 0 unknown, 0 blocked)
    if not has_definitive and not has_unknown and not has_blocked:
        return ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD
    # B2: all non-skipped candidates blocked
    if not has_definitive and not has_unknown and has_blocked:
        return ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD
    # B3 & B4: 0 definitive + >=1 unknown (+ optional blocked) -> UNKNOWN (never escalate to PARTIAL)
    if not has_definitive and has_unknown:
        return ArtifactStatus.UNKNOWN, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    # B5: >=1 definitive, 0 unknown, 0 blocked
    if has_definitive and not has_unknown and not has_blocked:
        if m05_artifact_status is ArtifactStatus.COMPLETE and all(
            s is ArtifactStatus.COMPLETE for s in definitive_statuses
        ):
            return ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE
        return ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    # B6, B7, B8: >=1 definitive with unknown and/or isolated blocked
    return ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS


# ---------------------------------------------------------------------------
# C5: Handover 3-State Semantics (Zero-Swallow, Zero-Gap, Contract §3.3 & §5)
# ---------------------------------------------------------------------------


def apply_adjudication_handover_receipt(
    batch_result: MainlineAdjudicationBatchResult,
    *,
    persist_to_m12: bool,
    receipt: AdjudicationHandoverReceipt | None = None,
    save_exception: str | None = None,
) -> MainlineAdjudicationRunOutput:
    """Apply M12 append-only handover 3-state semantics without altering digest/content."""

    # Case 1: persistence not requested
    if not persist_to_m12:
        outer_publish = (
            PublishEligibility.WITHHELD
            if batch_result.digest_publish_eligibility is PublishEligibility.WITHHELD
            else PublishEligibility.NOT_PUBLISHED
        )
        final_batch = replace(batch_result, publish_eligibility=outer_publish)
        return MainlineAdjudicationRunOutput(
            batch_result=final_batch,
            job_status=final_batch.artifact_status,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=outer_publish,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    # Case 2 & 3: persistence initiated -> fail-closed complement unless ALL 3 conditions hold
    handover_diags: list[Diagnostic] = []
    receipt_diags: list[Diagnostic] = []
    if save_exception is None and isinstance(receipt, AdjudicationHandoverReceipt):
        # F-12: receipt diagnostics are contract data, never swallowed on
        # either the saved or the failed path.
        if isinstance(receipt.diagnostics, tuple) and all(
            isinstance(d, Diagnostic) for d in receipt.diagnostics
        ):
            receipt_diags.extend(receipt.diagnostics)
        else:
            handover_diags.append(
                Diagnostic(
                    code="M08_M12_SAVE_FAILED",
                    field="diagnostics",
                    key=(batch_result.adjudication_version,),
                    message="M12 save receipt diagnostics must be a tuple of Diagnostic",
                )
            )
        if receipt.persisted_at is not None and (
            not is_valid_aware_datetime(receipt.persisted_at)
            or receipt.persisted_at.utcoffset() != timedelta(0)
        ):
            handover_diags.append(
                Diagnostic(
                    code="M08_M12_SAVE_FAILED",
                    field="persisted_at",
                    key=(batch_result.adjudication_version,),
                    message="M12 save receipt persisted_at must be aware UTC when present",
                )
            )
        if type(receipt.idempotent_reused) is not bool or (
            receipt.idempotent_reused
            and receipt.save_status is not SaveStatus.SAVED
        ):
            handover_diags.append(
                Diagnostic(
                    code="M08_M12_SAVE_FAILED",
                    field="idempotent_reused",
                    key=(batch_result.adjudication_version,),
                    message="idempotent_reused must be an exact bool and True only on SAVED",
                )
            )
    if save_exception is not None:
        handover_diags.append(
            Diagnostic(
                code="M08_M12_SAVE_FAILED",
                field="m12_handover_port",
                key=(batch_result.adjudication_version,),
                message=f"M12 save_adjudication_batch raised exception: {save_exception}",
            )
        )
    elif receipt is None or not isinstance(receipt, AdjudicationHandoverReceipt):
        handover_diags.append(
            Diagnostic(
                code="M08_M12_SAVE_FAILED",
                field="m12_handover_port",
                key=(batch_result.adjudication_version,),
                message="M12 save_adjudication_batch returned None or non-receipt payload",
            )
        )
    elif receipt.save_status is not SaveStatus.SAVED:
        if receipt.error_code == M08_ADJUDICATION_VERSION_CONFLICT:
            handover_diags.append(
                Diagnostic(
                    code=M08_ADJUDICATION_VERSION_CONFLICT,
                    field="adjudication_version",
                    key=(batch_result.adjudication_version,),
                    message=(
                        "adjudication_version already exists in M12 with a different content_digest; "
                        "silent overwrite is forbidden"
                    ),
                )
            )
        else:
            err_detail = f" (error_code={receipt.error_code})" if receipt.error_code else ""
            handover_diags.append(
                Diagnostic(
                    code="M08_M12_SAVE_FAILED",
                    field="save_status",
                    key=(batch_result.adjudication_version,),
                    message=(
                        f"M12 save receipt returned non-SAVED status "
                        f"{getattr(receipt.save_status, 'value', receipt.save_status)!r}{err_detail}"
                    ),
                )
            )
    elif is_forbidden_implicit_version(receipt.pinned_version_ref):
        handover_diags.append(
            Diagnostic(
                code="M08_M12_SAVE_FAILED",
                field="pinned_version_ref",
                key=(batch_result.adjudication_version,),
                message="M12 save receipt returned empty, blank, or implicit pinned_version_ref",
            )
        )
    elif (
        receipt.echoed_content_digest is None
        or receipt.echoed_content_digest != batch_result.content_digest
    ):
        handover_diags.append(
            Diagnostic(
                code="M08_PINNED_VERSION_MISMATCH",
                field="echoed_content_digest",
                key=(batch_result.adjudication_version,),
                message=(
                    f"M12 echoed_content_digest {receipt.echoed_content_digest!r} does not match "
                    f"batch_result.content_digest {batch_result.content_digest!r}"
                ),
            )
        )

    if handover_diags:
        # Failure: preserve computed artifact_status, digest_publish_eligibility, content_digest verbatim
        failed_batch = replace(
            batch_result,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        )
        return MainlineAdjudicationRunOutput(
            batch_result=failed_batch,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=_dedup_sort_diagnostics(
                [*receipt_diags, *handover_diags]
            ),
        )

    assert receipt is not None and receipt.pinned_version_ref is not None
    saved_batch = replace(
        batch_result,
        publish_eligibility=batch_result.digest_publish_eligibility,
    )
    return MainlineAdjudicationRunOutput(
        batch_result=saved_batch,
        job_status=saved_batch.artifact_status,
        save_status=SaveStatus.SAVED,
        publish_eligibility=saved_batch.publish_eligibility,
        pinned_version_ref=receipt.pinned_version_ref,
        handover_diagnostics=_dedup_sort_diagnostics(receipt_diags),
    )


# ---------------------------------------------------------------------------
# Internal Helpers: Batch Builder, Projections, Precheck & Candidate Pipeline
# ---------------------------------------------------------------------------


def _build_daily_row(
    decision: MainlineEstablishmentDecision,
    *,
    trade_date: date,
    adjudication_version: str,
    m05_pinned_version_ref: str,
) -> DailyAdjudicationRowProjection:
    if decision.scope_snapshot is None:
        return DailyAdjudicationRowProjection(
            trade_date=trade_date,
            adjudication_version=adjudication_version,
            decision_id=decision.decision_id,
            representative_root_id=None,
            member_root_ids=None,
            identity_classification=None,
            resolved_mainline_id=None,
            matched_matrix_row=decision.matched_matrix_row,
            mainline_decision=decision.mainline_decision,
            one_day_tour_decision=decision.one_day_tour_decision,
            recommendation_action=decision.recommendation_action,
            candidate_status=decision.candidate_status,
            m05_pinned_version_ref=m05_pinned_version_ref,
            m06_pinned_version_ref=decision.m06_pinned_version_ref,
            m07_pinned_version_ref=decision.m07_pinned_version_ref,
        )
    snap = decision.scope_snapshot
    return DailyAdjudicationRowProjection(
        trade_date=trade_date,
        adjudication_version=adjudication_version,
        decision_id=decision.decision_id,
        representative_root_id=snap.representative_root_id,
        member_root_ids=snap.member_root_ids,
        identity_classification=snap.identity_classification,
        resolved_mainline_id=snap.resolved_mainline_id,
        matched_matrix_row=decision.matched_matrix_row,
        mainline_decision=decision.mainline_decision,
        one_day_tour_decision=decision.one_day_tour_decision,
        recommendation_action=decision.recommendation_action,
        candidate_status=decision.candidate_status,
        m05_pinned_version_ref=m05_pinned_version_ref,
        m06_pinned_version_ref=decision.m06_pinned_version_ref,
        m07_pinned_version_ref=decision.m07_pinned_version_ref,
    )


def _build_review_queue_proposals(
    decisions: Sequence[MainlineEstablishmentDecision],
    *,
    trade_date: date,
    adjudication_version: str,
) -> tuple[ReviewQueueProposal, ...]:
    """Frozen enqueue filter: only verified ESTABLISHED / NO candidates generate proposals."""

    proposals: list[ReviewQueueProposal] = []
    for dec in decisions:
        if (
            dec.scope_snapshot is not None
            and dec.adjudication_disposition is AdjudicationDisposition.MATRIX_ADJUDICATED
            and dec.mainline_decision is MainlineDecision.ESTABLISHED
            and dec.one_day_tour_decision is OneDayTourDecision.NO
        ):
            snap = dec.scope_snapshot
            proposals.append(
                ReviewQueueProposal(
                    proposal_id=f"{adjudication_version}:rq:{snap.representative_root_id}",
                    trade_date=trade_date,
                    representative_root_id=snap.representative_root_id,
                    member_root_ids=snap.member_root_ids,
                    identity_classification=snap.identity_classification,
                    resolved_mainline_id=snap.resolved_mainline_id,
                    recommendation_action=dec.recommendation_action,
                    mainline_decision=MainlineDecision.ESTABLISHED,
                    one_day_tour_decision=OneDayTourDecision.NO,
                    decision_id=dec.decision_id,
                    requires_human_confirmation=True,
                    formal_effect_applied=False,
                )
            )
    proposals.sort(key=lambda p: p.representative_root_id)
    return tuple(proposals)


def _build_batch_result(
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    rule_version: str,
    adjudication_version: str,
    m05_pinned_version_ref: str,
    m05_candidate_set_version: str | None,
    artifact_status: ArtifactStatus,
    digest_publish_eligibility: PublishEligibility,
    decisions: Sequence[MainlineEstablishmentDecision],
    diagnostics: Sequence[Diagnostic],
) -> MainlineAdjudicationBatchResult:
    ordered_decisions = tuple(sorted(decisions, key=_decision_order_key))
    daily_rows = tuple(
        _build_daily_row(
            dec,
            trade_date=trade_date,
            adjudication_version=adjudication_version,
            m05_pinned_version_ref=m05_pinned_version_ref,
        )
        for dec in ordered_decisions
    )
    proposals = _build_review_queue_proposals(
        ordered_decisions,
        trade_date=trade_date,
        adjudication_version=adjudication_version,
    )
    sorted_diags = _dedup_sort_diagnostics(diagnostics)
    draft = MainlineAdjudicationBatchResult(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        rule_version=rule_version,
        adjudication_version=adjudication_version,
        m05_pinned_version_ref=m05_pinned_version_ref,
        m05_candidate_set_version=m05_candidate_set_version,
        read_semantics=READ_SEMANTICS_PHASE1A,
        artifact_status=artifact_status,
        digest_publish_eligibility=digest_publish_eligibility,
        publish_eligibility=digest_publish_eligibility,
        decisions=ordered_decisions,
        daily_row_projections=daily_rows,
        review_queue_proposals=proposals,
        content_digest="",
        diagnostics=sorted_diags,
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )
    digest = compute_content_digest(draft)
    return replace(draft, content_digest=digest)


def _detect_forbidden_inputs(
    request: MainlineAdjudicationRequest,
    extra_payload: Mapping[str, object] | Sequence[tuple[str, object]] | None,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    # Check unexpected attributes attached to request (e.g. subclass or dynamic injection)
    req_vars = getattr(request, "__dict__", {})
    for attr_name in sorted(req_vars):
        if attr_name not in _REQUEST_ALLOWED_FIELDS:
            diags.append(
                Diagnostic(
                    code="M08_FORBIDDEN_INPUT_DETECTED",
                    field=attr_name,
                    message=f"Forbidden or non-whitelisted request attribute detected: {attr_name!r}",
                )
            )
    if extra_payload:
        items = (
            extra_payload.items()
            if isinstance(extra_payload, Mapping)
            else extra_payload
        )
        for raw_key, _val in items:
            key_str = str(raw_key)
            norm = key_str.strip().lower()
            reason = (
                "matches forbidden raw/override/diagnostic-injection key"
                if norm in FORBIDDEN_INPUT_KEYS
                else "non-whitelisted extra input payload is forbidden"
            )
            diags.append(
                Diagnostic(
                    code="M08_FORBIDDEN_INPUT_DETECTED",
                    field=key_str,
                    message=f"Forbidden input key {key_str!r}: {reason}",
                )
            )
    return diags


def _validate_request_context(
    request: MainlineAdjudicationRequest,
    extra_payload: Mapping[str, object] | Sequence[tuple[str, object]] | None,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    diags.extend(_detect_forbidden_inputs(request, extra_payload))

    if not _is_plain_date(request.trade_date):
        diags.append(
            Diagnostic(
                code="M08_INVALID_REQUEST_CONTEXT",
                field="trade_date",
                message="trade_date must be a datetime.date instance",
            )
        )
    if not is_valid_aware_datetime(request.cutoff_at):
        diags.append(
            Diagnostic(
                code="M08_INVALID_CUTOFF",
                field="cutoff_at",
                message="request.cutoff_at must be a timezone-aware datetime with non-None utcoffset",
            )
        )
    if not _is_non_blank_str(request.run_id):
        diags.append(
            Diagnostic(
                code="M08_INVALID_REQUEST_CONTEXT",
                field="run_id",
                message="run_id must be a non-empty string",
            )
        )
    if not _is_non_blank_str(request.purpose):
        diags.append(
            Diagnostic(
                code="M08_INVALID_REQUEST_CONTEXT",
                field="purpose",
                message="purpose must be a non-empty string",
            )
        )
    if is_forbidden_implicit_version(request.m05_pinned_version_ref):
        diags.append(
            Diagnostic(
                code="M08_INVALID_REQUEST_CONTEXT",
                field="m05_pinned_version_ref",
                message="m05_pinned_version_ref must be an explicit non-empty pinned version reference",
            )
        )
    if not _is_non_blank_str(request.rule_version):
        diags.append(
            Diagnostic(
                code="M08_INVALID_REQUEST_CONTEXT",
                field="rule_version",
                message="rule_version must be a non-empty string",
            )
        )
    if request.adjudication_version is not None and is_forbidden_implicit_version(
        request.adjudication_version
    ):
        diags.append(
            Diagnostic(
                code="M08_INVALID_REQUEST_CONTEXT",
                field="adjudication_version",
                message="explicit adjudication_version must be a non-empty, non-implicit string",
            )
        )
    if request.read_semantics != READ_SEMANTICS_PHASE1A:
        diags.append(
            Diagnostic(
                code="M08_INVALID_REQUEST_CONTEXT",
                field="read_semantics",
                message=(
                    f"Phase 1A requires read_semantics={READ_SEMANTICS_PHASE1A!r}, "
                    f"got {request.read_semantics!r}"
                ),
            )
        )

    seen_binding_roots: set[str] = set()
    for binding in request.candidate_eval_bindings:
        rep = binding.representative_root_id
        if not _is_non_blank_str(rep):
            diags.append(
                Diagnostic(
                    code="M08_INVALID_REQUEST_CONTEXT",
                    field="candidate_eval_bindings",
                    message="CandidateEvalBinding.representative_root_id must be a non-empty string",
                )
            )
            continue
        if rep in seen_binding_roots:
            diags.append(
                Diagnostic(
                    code="M08_INVALID_REQUEST_CONTEXT",
                    field="candidate_eval_bindings",
                    key=(rep,),
                    message=f"Duplicate CandidateEvalBinding for representative_root_id={rep!r}",
                )
            )
        seen_binding_roots.add(rep)

    return diags


def _validate_m05_cluster_invariants(
    cluster: CandidateCluster,
    *,
    rep_counts: Mapping[object, int],
) -> list[str]:
    violations: list[str] = []
    rep = getattr(cluster, "representative_root_id", None)
    members = getattr(cluster, "member_root_ids", None)
    ident = getattr(cluster, "identity_classification", None)
    rmid = getattr(cluster, "resolved_mainline_id", None)
    disp = getattr(cluster, "downstream_dispatch_eligibility", None)

    if not _is_non_blank_str(rep):
        violations.append("representative_root_id must be a non-empty string")
    elif rep_counts.get(rep, 0) > 1:
        violations.append(f"duplicate representative_root_id={rep!r} in M05 FixedCandidateSet")

    if not _is_canonical_member_tuple(members):
        violations.append(
            "member_root_ids must be non-empty, deduplicated, sorted ascending non-empty strings"
        )
    elif _is_non_blank_str(rep) and rep not in members:
        violations.append("member_root_ids must contain representative_root_id")

    if not isinstance(ident, IdentityClassification):
        violations.append(f"invalid identity_classification: {ident!r}")
    else:
        if ident in (IdentityClassification.FIRST_TIME, IdentityClassification.BLOCKED):
            if rmid is not None:
                violations.append(
                    f"resolved_mainline_id must be None for {ident.value}, got {rmid!r}"
                )
        else:
            if not _is_non_blank_str(rmid):
                violations.append(
                    f"resolved_mainline_id must be a non-empty string for {ident.value}"
                )
        expected_disp = _EXPECTED_DISPATCH_BY_IDENTITY[ident]
        if not isinstance(disp, DownstreamDispatchEligibility) or disp is not expected_disp:
            violations.append(
                f"downstream_dispatch_eligibility must be {expected_disp.value} for {ident.value}, got {disp!r}"
            )

    if not isinstance(disp, DownstreamDispatchEligibility):
        if "downstream_dispatch_eligibility" not in " ".join(violations):
            violations.append(f"invalid downstream_dispatch_eligibility: {disp!r}")

    return violations


def _build_unverified_scope_evidence(
    cluster: CandidateCluster,
    *,
    m05_pinned_version_ref: str,
    m05_candidate_set_version: str,
) -> UnverifiedScopeEvidence:
    raw_rep = getattr(cluster, "representative_root_id", None)
    raw_members = getattr(cluster, "member_root_ids", ())
    raw_ident = getattr(cluster, "identity_classification", None)
    raw_rmid = getattr(cluster, "resolved_mainline_id", None)
    raw_disp = getattr(cluster, "downstream_dispatch_eligibility", None)

    return UnverifiedScopeEvidence(
        m05_pinned_version_ref=m05_pinned_version_ref,
        m05_candidate_set_version=m05_candidate_set_version,
        raw_representative_root_id=(
            raw_rep
            if isinstance(raw_rep, str)
            else (None if raw_rep is None else str(raw_rep))
        ),
        raw_member_root_ids=(
            tuple(str(m) for m in raw_members)
            if isinstance(raw_members, (tuple, list))
            else ()
        ),
        raw_identity_classification=(
            raw_ident.value
            if isinstance(raw_ident, Enum)
            else (None if raw_ident is None else str(raw_ident))
        ),
        raw_resolved_mainline_id=(
            raw_rmid
            if isinstance(raw_rmid, str)
            else (None if raw_rmid is None else str(raw_rmid))
        ),
        raw_downstream_dispatch_eligibility=(
            raw_disp.value
            if isinstance(raw_disp, Enum)
            else (None if raw_disp is None else str(raw_disp))
        ),
    )


def _validate_m06_for_candidate(
    *,
    binding: CandidateEvalBinding | None,
    m06_read: PinnedM06ReadResult | None,
    scope_snapshot: CandidateScopeSnapshot,
    request: MainlineAdjudicationRequest,
    m05_cutoff_utc: datetime,
    req_cutoff_utc: datetime,
) -> tuple[M06LogicResultView | None, list[str], list[Diagnostic]]:
    """Validate M06 U2..U5 admission guards. Assumes P1 FAILED was already checked."""

    reason_codes: list[str] = []
    diags: list[Diagnostic] = []

    if binding is None or is_forbidden_implicit_version(binding.m06_pinned_version_ref):
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m06_pinned_version_ref",
                key=(scope_snapshot.representative_root_id,),
                message="Missing, empty, or implicit m06_pinned_version_ref binding",
            )
        )
        return None, reason_codes, diags

    assert binding.m06_pinned_version_ref is not None
    if m06_read is None:
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m06_read",
                key=(scope_snapshot.representative_root_id, binding.m06_pinned_version_ref),
                message="M06 pinned read result is missing",
            )
        )
        return None, reason_codes, diags

    # Always preserve read port diagnostics (Contract §2.2 & §3.1(2))
    diags.extend(m06_read.diagnostics)

    # Only read_status == COMPLETE may pass normal admission; non-COMPLETE ignores result payload
    if m06_read.read_status is not ArtifactStatus.COMPLETE or m06_read.result is None:
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m06_read.read_status",
                key=(scope_snapshot.representative_root_id, binding.m06_pinned_version_ref),
                message=(
                    f"M06 read_status={getattr(m06_read.read_status, 'value', m06_read.read_status)!r} "
                    f"or result is None"
                ),
            )
        )
        return None, reason_codes, diags

    m06 = m06_read.result
    diags.extend(m06.diagnostics)

    # U2: Save status & exact pinned_version_ref echo
    if (
        m06.save_status is not SaveStatus.SAVED
        or is_forbidden_implicit_version(m06.pinned_version_ref)
        or m06.pinned_version_ref != binding.m06_pinned_version_ref
    ):
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m06.pinned_version_ref",
                key=(scope_snapshot.representative_root_id, binding.m06_pinned_version_ref),
                message=(
                    f"M06 save_status={getattr(m06.save_status, 'value', m06.save_status)!r}, "
                    f"pinned_version_ref={m06.pinned_version_ref!r}, expected={binding.m06_pinned_version_ref!r}"
                ),
            )
        )

    # U3: Publish eligibility
    if m06.publish_eligibility not in (
        PublishEligibility.PUBLISHABLE,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS,
    ):
        reason_codes.append("M08_M06_PUBLISH_DISALLOWED")
        diags.append(
            Diagnostic(
                code="M08_M06_PUBLISH_DISALLOWED",
                field="m06.publish_eligibility",
                key=(scope_snapshot.representative_root_id,),
                message=(
                    f"M06 publish_eligibility={getattr(m06.publish_eligibility, 'value', m06.publish_eligibility)!r} "
                    f"is disallowed for M08 consumption"
                ),
            )
        )

    # U4: Scope, version, identity, trade_date, window end_date, CURRENT_READ binding
    binding_mismatches: list[str] = []
    if m06.scope_source_type != "M05_CANDIDATE":
        binding_mismatches.append(f"scope_source_type={m06.scope_source_type!r}")
    if m06.m05_candidate_set_version != scope_snapshot.m05_candidate_set_version:
        binding_mismatches.append(
            f"m05_candidate_set_version={m06.m05_candidate_set_version!r} != {scope_snapshot.m05_candidate_set_version!r}"
        )
    if m06.representative_root_id != scope_snapshot.representative_root_id:
        binding_mismatches.append(
            f"representative_root_id={m06.representative_root_id!r} != {scope_snapshot.representative_root_id!r}"
        )
    if (
        not _is_canonical_member_tuple(m06.member_root_ids)
        or tuple(m06.member_root_ids) != scope_snapshot.member_root_ids
    ):
        binding_mismatches.append("member_root_ids mismatch or non-canonical ordering")
    if m06.m05_identity_classification is not scope_snapshot.identity_classification:
        binding_mismatches.append(
            f"m05_identity_classification={m06.m05_identity_classification!r} != {scope_snapshot.identity_classification!r}"
        )
    if m06.mainline_id != scope_snapshot.resolved_mainline_id:
        binding_mismatches.append(
            f"mainline_id={m06.mainline_id!r} != {scope_snapshot.resolved_mainline_id!r}"
        )
    if m06.trade_date != request.trade_date:
        binding_mismatches.append(
            f"trade_date={m06.trade_date!r} != {request.trade_date!r}"
        )
    if m06.evaluation_window_end_date != request.trade_date:
        binding_mismatches.append(
            f"evaluation_window_end_date={m06.evaluation_window_end_date!r} != {request.trade_date!r}"
        )
    if m06.read_semantics != READ_SEMANTICS_PHASE1A:
        binding_mismatches.append(f"read_semantics={m06.read_semantics!r}")

    if binding_mismatches:
        reason_codes.append("M08_SCOPE_BINDING_MISMATCH")
        diags.append(
            Diagnostic(
                code="M08_SCOPE_BINDING_MISMATCH",
                field="m06_scope_binding",
                key=(scope_snapshot.representative_root_id,),
                message="M06 binding mismatch: " + "; ".join(binding_mismatches),
            )
        )

    # U4: cutoff_at aware & UTC partial order m05 <= m06 <= request
    if not is_valid_aware_datetime(m06.cutoff_at):
        reason_codes.append("M08_INVALID_CUTOFF")
        diags.append(
            Diagnostic(
                code="M08_INVALID_CUTOFF",
                field="m06.cutoff_at",
                key=(scope_snapshot.representative_root_id,),
                message="M06 cutoff_at must be a timezone-aware datetime with non-None utcoffset",
            )
        )
    else:
        m06_utc = m06.cutoff_at.astimezone(timezone.utc)
        if m06_utc < m05_cutoff_utc or m06_utc > req_cutoff_utc:
            reason_codes.append("M08_CUTOFF_ORDER_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M08_CUTOFF_ORDER_VIOLATION",
                    field="m06.cutoff_at",
                    key=(scope_snapshot.representative_root_id,),
                    message=(
                        f"M06 cutoff_at ({to_utc_micro_iso(m06.cutoff_at)}) violates "
                        f"m05.cutoff_at <= m06.cutoff_at <= request.cutoff_at"
                    ),
                )
            )

    # U5: 9 legal triplets + supporting/counter evidence guards + status self-consistency
    contract_violations: list[str] = []
    triplet_enums_valid = (
        isinstance(m06.logic_state, LogicState)
        and isinstance(m06.logic_level, LogicLevel)
        and isinstance(m06.line_classification, LineClassification)
    )
    triplet = (m06.logic_state, m06.logic_level, m06.line_classification)
    if not triplet_enums_valid or triplet not in VALID_M06_TRIPLETS:
        contract_violations.append(f"illegal M06 logic triplet: {triplet!r}")
    else:
        if m06.logic_state is LogicState.TRUE:
            if (
                not m06.supporting_evidence_refs
                or any(not _is_non_blank_str(ref) for ref in m06.supporting_evidence_refs)
            ):
                contract_violations.append(
                    "logic_state=TRUE requires >=1 non-blank supporting_evidence_ref"
                )
            if m06.artifact_status not in (
                ArtifactStatus.COMPLETE,
                ArtifactStatus.PARTIAL,
            ):
                contract_violations.append(
                    f"L1-L7 requires M06 artifact_status in {{COMPLETE, PARTIAL}}, got {m06.artifact_status!r}"
                )
        elif m06.logic_state is LogicState.FALSE:
            if (
                not m06.counter_evidence_refs
                or any(not _is_non_blank_str(ref) for ref in m06.counter_evidence_refs)
            ):
                contract_violations.append(
                    "logic_state=FALSE requires >=1 non-blank counter_evidence_ref"
                )
            if m06.counter_evidence_sufficiency is not CounterEvidenceSufficiency.SUFFICIENT:
                contract_violations.append(
                    f"logic_state=FALSE requires counter_evidence_sufficiency=SUFFICIENT, "
                    f"got {m06.counter_evidence_sufficiency!r}"
                )
            if m06.artifact_status not in (
                ArtifactStatus.COMPLETE,
                ArtifactStatus.PARTIAL,
            ):
                contract_violations.append(
                    f"L8 requires M06 artifact_status in {{COMPLETE, PARTIAL}}, got {m06.artifact_status!r}"
                )
        elif m06.logic_state is LogicState.UNKNOWN:
            if m06.artifact_status is not ArtifactStatus.UNKNOWN:
                contract_violations.append(
                    f"L9 requires M06 artifact_status=UNKNOWN, got {m06.artifact_status!r}"
                )

    if contract_violations:
        reason_codes.append("M08_M06_CONTRACT_VIOLATION")
        diags.append(
            Diagnostic(
                code="M08_M06_CONTRACT_VIOLATION",
                field="m06_contract",
                key=(scope_snapshot.representative_root_id,),
                message="M06 contract violation: " + "; ".join(contract_violations),
            )
        )

    return m06, reason_codes, diags


def _validate_m07_for_candidate(
    *,
    binding: CandidateEvalBinding | None,
    m07_read: PinnedM07ReadResult | None,
    scope_snapshot: CandidateScopeSnapshot,
    request: MainlineAdjudicationRequest,
    m05_cutoff_utc: datetime,
    req_cutoff_utc: datetime,
) -> tuple[M07MarketResultView | None, list[str], list[Diagnostic], Diagnostic | None]:
    """Validate M07 U2..U5 admission guards and global scope conflict guard. Assumes P1 FAILED checked.

    The fourth value is the synthesised publish diagnostic only when the
    M07 side exactly matches the approved C4 credible-UNKNOWN shape and
    carries no other M07 rejection. The publish code itself stays in the
    returned codes: the candidate pipeline may exempt it only after it has
    collected every M06+M07 rejection and found this one violation alone,
    so ROW_12 priority is structural, not branch-order luck.
    """

    reason_codes: list[str] = []
    diags: list[Diagnostic] = []

    if binding is None or is_forbidden_implicit_version(binding.m07_pinned_version_ref):
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m07_pinned_version_ref",
                key=(scope_snapshot.representative_root_id,),
                message="Missing, empty, or implicit m07_pinned_version_ref binding",
            )
        )
        return None, reason_codes, diags, None

    assert binding.m07_pinned_version_ref is not None
    if m07_read is None:
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m07_read",
                key=(scope_snapshot.representative_root_id, binding.m07_pinned_version_ref),
                message="M07 pinned read result is missing",
            )
        )
        return None, reason_codes, diags, None

    # Always preserve read port diagnostics (Contract §2.2 & §3.1(2))
    diags.extend(m07_read.diagnostics)

    # Only read_status == COMPLETE may pass normal admission; non-COMPLETE ignores result payload
    if m07_read.read_status is not ArtifactStatus.COMPLETE or m07_read.result is None:
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m07_read.read_status",
                key=(scope_snapshot.representative_root_id, binding.m07_pinned_version_ref),
                message=(
                    f"M07 read_status={getattr(m07_read.read_status, 'value', m07_read.read_status)!r} "
                    f"or result is None"
                ),
            )
        )
        return None, reason_codes, diags, None

    m07 = m07_read.result
    diags.extend(m07.diagnostics)

    # U2: Save status & exact pinned_version_ref echo
    if (
        m07.save_status is not SaveStatus.SAVED
        or is_forbidden_implicit_version(m07.pinned_version_ref)
        or m07.pinned_version_ref != binding.m07_pinned_version_ref
    ):
        reason_codes.append("M08_UPSTREAM_MISSING_OR_UNPINNED")
        diags.append(
            Diagnostic(
                code="M08_UPSTREAM_MISSING_OR_UNPINNED",
                field="m07.pinned_version_ref",
                key=(scope_snapshot.representative_root_id, binding.m07_pinned_version_ref),
                message=(
                    f"M07 save_status={getattr(m07.save_status, 'value', m07.save_status)!r}, "
                    f"pinned_version_ref={m07.pinned_version_ref!r}, expected={binding.m07_pinned_version_ref!r}"
                ),
            )
        )

    # U4: Scope, version, trade_date, CURRENT_READ binding
    binding_mismatches: list[str] = []
    if m07.scope_source_kind != "M05_CANDIDATE":
        binding_mismatches.append(f"scope_source_kind={m07.scope_source_kind!r}")
    if m07.scope_version != scope_snapshot.m05_candidate_set_version:
        binding_mismatches.append(
            f"scope_version={m07.scope_version!r} != {scope_snapshot.m05_candidate_set_version!r}"
        )
    if m07.representative_root_id != scope_snapshot.representative_root_id:
        binding_mismatches.append(
            f"representative_root_id={m07.representative_root_id!r} != {scope_snapshot.representative_root_id!r}"
        )
    if (
        not _is_canonical_member_tuple(m07.member_root_ids)
        or tuple(m07.member_root_ids) != scope_snapshot.member_root_ids
    ):
        binding_mismatches.append("member_root_ids mismatch or non-canonical ordering")
    if m07.trade_date != request.trade_date:
        binding_mismatches.append(
            f"trade_date={m07.trade_date!r} != {request.trade_date!r}"
        )
    if m07.read_semantics != READ_SEMANTICS_PHASE1A:
        binding_mismatches.append(f"read_semantics={m07.read_semantics!r}")

    if binding_mismatches:
        reason_codes.append("M08_SCOPE_BINDING_MISMATCH")
        diags.append(
            Diagnostic(
                code="M08_SCOPE_BINDING_MISMATCH",
                field="m07_scope_binding",
                key=(scope_snapshot.representative_root_id,),
                message="M07 binding mismatch: " + "; ".join(binding_mismatches),
            )
        )

    # U4: cutoff_at aware & UTC partial order m05 <= m07 <= request
    if not is_valid_aware_datetime(m07.cutoff_at):
        reason_codes.append("M08_INVALID_CUTOFF")
        diags.append(
            Diagnostic(
                code="M08_INVALID_CUTOFF",
                field="m07.cutoff_at",
                key=(scope_snapshot.representative_root_id,),
                message="M07 cutoff_at must be a timezone-aware datetime with non-None utcoffset",
            )
        )
    else:
        m07_utc = m07.cutoff_at.astimezone(timezone.utc)
        if m07_utc < m05_cutoff_utc or m07_utc > req_cutoff_utc:
            reason_codes.append("M08_CUTOFF_ORDER_VIOLATION")
            diags.append(
                Diagnostic(
                    code="M08_CUTOFF_ORDER_VIOLATION",
                    field="m07.cutoff_at",
                    key=(scope_snapshot.representative_root_id,),
                    message=(
                        f"M07 cutoff_at ({to_utc_micro_iso(m07.cutoff_at)}) violates "
                        f"m05.cutoff_at <= m07.cutoff_at <= request.cutoff_at"
                    ),
                )
            )

    # U5: Semantic contract guards & global scope conflict guard
    contract_violations: list[str] = []
    market_state_valid = isinstance(m07.effective_market_state, EffectiveMarketState)
    coverage_valid = isinstance(m07.scope_coverage_state, ScopeCoverageState)
    conflict_flag_valid = type(m07.has_internal_scope_conflict) is bool

    if not market_state_valid:
        contract_violations.append(
            f"invalid effective_market_state: {m07.effective_market_state!r}"
        )
    if not coverage_valid:
        contract_violations.append(
            f"invalid scope_coverage_state: {m07.scope_coverage_state!r}"
        )
    if not conflict_flag_valid:
        contract_violations.append(
            f"has_internal_scope_conflict must be an explicit bool (never None/default), "
            f"got {m07.has_internal_scope_conflict!r}"
        )

    # Global scope conflict interception (applies to positive states AND UNKNOWN alike)
    has_scope_conflict = (
        (coverage_valid and m07.scope_coverage_state is ScopeCoverageState.UNRESOLVED_OR_CONFLICT)
        or (conflict_flag_valid and m07.has_internal_scope_conflict is True)
    )
    if has_scope_conflict:
        reason_codes.append("M08_M07_SCOPE_CONFLICT")
        diags.append(
            Diagnostic(
                code="M08_M07_SCOPE_CONFLICT",
                field="m07_scope_conflict",
                key=(scope_snapshot.representative_root_id,),
                message=(
                    f"M07 scope conflict/unresolved detected: "
                    f"scope_coverage_state={getattr(m07.scope_coverage_state, 'value', m07.scope_coverage_state)!r}, "
                    f"has_internal_scope_conflict={m07.has_internal_scope_conflict!r}"
                ),
            )
        )
    elif market_state_valid and coverage_valid and conflict_flag_valid:
        if m07.effective_market_state in _POSITIVE_MARKET_STATES:
            if m07.scope_coverage_state is not ScopeCoverageState.FULL_COVERED:
                contract_violations.append(
                    f"positive effective_market_state={m07.effective_market_state.value} "
                    f"requires FULL_COVERED, got {m07.scope_coverage_state.value}"
                )
            if m07.artifact_status not in (
                ArtifactStatus.COMPLETE,
                ArtifactStatus.PARTIAL,
            ):
                contract_violations.append(
                    f"positive effective_market_state={m07.effective_market_state.value} "
                    f"requires M07 artifact_status in {{COMPLETE, PARTIAL}}, got {m07.artifact_status!r}"
                )
        elif m07.effective_market_state is EffectiveMarketState.UNKNOWN:
            if m07.artifact_status is not ArtifactStatus.UNKNOWN:
                contract_violations.append(
                    f"effective_market_state=UNKNOWN requires M07 artifact_status=UNKNOWN, "
                    f"got {m07.artifact_status!r}"
                )
            if m07.scope_coverage_state not in _CREDIBLE_UNKNOWN_COVERAGE_STATES:
                contract_violations.append(
                    f"credible UNKNOWN requires scope_coverage_state in S1..S3, "
                    f"got {m07.scope_coverage_state!r}"
                )

    if contract_violations:
        reason_codes.append("M08_M07_CONTRACT_VIOLATION")
        diags.append(
            Diagnostic(
                code="M08_M07_CONTRACT_VIOLATION",
                field="m07_contract",
                key=(scope_snapshot.representative_root_id,),
                message="M07 contract violation: " + "; ".join(contract_violations),
            )
        )

    # U3 (deferred to the end, C4 approval 7673494118 item 1): every other
    # M07 rejection above is already collected. WITHHELD is exemptible only
    # for the exact credible-UNKNOWN shape; NOT_PUBLISHED and every other
    # non-publishable value are never exemptible. The existing
    # PUBLISHABLE/PUBLISHABLE_WITH_LIMITS path is not tightened here, and
    # the positive FULL_COVERED gate above is not relaxed.
    c4_exemptible_diag: Diagnostic | None = None
    if m07.publish_eligibility not in (
        PublishEligibility.PUBLISHABLE,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS,
    ):
        credible_withheld_unknown = (
            not reason_codes
            and m07.publish_eligibility is PublishEligibility.WITHHELD
            and m07_read.read_status is ArtifactStatus.COMPLETE
            and m07.save_status is SaveStatus.SAVED
            and not is_forbidden_implicit_version(m07.pinned_version_ref)
            and m07.pinned_version_ref == binding.m07_pinned_version_ref
            and not binding_mismatches
            and is_valid_aware_datetime(m07.cutoff_at)
            and m05_cutoff_utc
            <= m07.cutoff_at.astimezone(timezone.utc)
            <= req_cutoff_utc
            and m07.effective_market_state is EffectiveMarketState.UNKNOWN
            and m07.artifact_status is ArtifactStatus.UNKNOWN
            and m07.scope_coverage_state in _CREDIBLE_UNKNOWN_COVERAGE_STATES
            and type(m07.has_internal_scope_conflict) is bool
            and m07.has_internal_scope_conflict is False
        )
        publish_diag = Diagnostic(
            code="M08_M07_PUBLISH_DISALLOWED",
            field="m07.publish_eligibility",
            key=(scope_snapshot.representative_root_id,),
            message=(
                f"M07 publish_eligibility={getattr(m07.publish_eligibility, 'value', m07.publish_eligibility)!r} "
                f"is disallowed outside the approved C4 credible UNKNOWN protocol"
            ),
        )
        reason_codes.append("M08_M07_PUBLISH_DISALLOWED")
        diags.append(publish_diag)
        if credible_withheld_unknown:
            c4_exemptible_diag = publish_diag

    return m07, reason_codes, diags, c4_exemptible_diag


def _build_logic_evidence_ref(m06: M06LogicResultView) -> LogicEvidenceRef:
    return LogicEvidenceRef(
        m06_pinned_version_ref=m06.pinned_version_ref or "",
        logic_state=m06.logic_state if isinstance(m06.logic_state, LogicState) else None,
        logic_level=m06.logic_level if isinstance(m06.logic_level, LogicLevel) else None,
        line_classification=(
            m06.line_classification
            if isinstance(m06.line_classification, LineClassification)
            else None
        ),
        logic_type=m06.logic_type,
        supporting_evidence_refs=tuple(sorted(str(x) for x in m06.supporting_evidence_refs)),
        counter_evidence_refs=tuple(sorted(str(x) for x in m06.counter_evidence_refs)),
        counter_evidence_sufficiency=(
            m06.counter_evidence_sufficiency
            if isinstance(m06.counter_evidence_sufficiency, CounterEvidenceSufficiency)
            else None
        ),
        timeline_ref=m06.timeline_ref,
        belief_layer_qualitative_refs=tuple(
            sorted(str(x) for x in m06.belief_layer_qualitative_refs)
        ),
        m04_pinned_refs=tuple(sorted(str(x) for x in m06.m04_pinned_refs)),
    )


def _build_market_evidence_ref(m07: M07MarketResultView) -> MarketEvidenceRef:
    return MarketEvidenceRef(
        m07_pinned_version_ref=m07.pinned_version_ref or "",
        effective_market_state=(
            m07.effective_market_state
            if isinstance(m07.effective_market_state, EffectiveMarketState)
            else None
        ),
        scope_coverage_state=(
            m07.scope_coverage_state
            if isinstance(m07.scope_coverage_state, ScopeCoverageState)
            else None
        ),
        credibility_diagnostic_refs=tuple(
            sorted(str(x) for x in m07.credibility_diagnostic_refs)
        ),
        evidence_bundle_ref=m07.evidence_bundle_ref,
        belief_proxy_reference_view_ref=m07.belief_proxy_reference_view_ref,
        belief_proxy_usage_mode=BELIEF_PROXY_USAGE_MODE,
    )


def _extract_m05_candidate_diagnostics(
    m05_diagnostics: Sequence[Diagnostic],
    representative_root_id: str,
) -> tuple[Diagnostic, ...]:
    matched = [
        d
        for d in m05_diagnostics
        if d.key is not None and representative_root_id in d.key
    ]
    return _dedup_sort_diagnostics(matched)


# ---------------------------------------------------------------------------
# Core Pipeline Orchestrator
# ---------------------------------------------------------------------------


def _evaluate_pipeline(
    *,
    request: MainlineAdjudicationRequest,
    extra_payload: Mapping[str, object] | Sequence[tuple[str, object]] | None,
    m12_read_port: M12AdjudicationAssetReadPort | None,
    m12_handover_port: M12AdjudicationHandoverPort | None,
    pure_bundle: M08PureInputBundle | None,
) -> MainlineAdjudicationRunOutput:
    # Step 0: Request context & forbidden input precheck (Stage A2 request-level)
    precheck_diags = _validate_request_context(request, extra_payload)
    if precheck_diags:
        adj_ver = derive_adjudication_version(request, m05_candidate_set_version=None)
        safe_trade_date = (
            request.trade_date if _is_plain_date(request.trade_date) else date(1970, 1, 1)
        )
        safe_rule_ver = (
            request.rule_version if _is_non_blank_str(request.rule_version) else ""
        )
        safe_m05_ref = (
            request.m05_pinned_version_ref
            if isinstance(request.m05_pinned_version_ref, str)
            else ""
        )
        safe_run_id = request.run_id if isinstance(request.run_id, str) else ""
        blocked_batch = _build_batch_result(
            trade_date=safe_trade_date,
            cutoff_at=request.cutoff_at,
            run_id=safe_run_id,
            rule_version=safe_rule_ver,
            adjudication_version=adj_ver,
            m05_pinned_version_ref=safe_m05_ref,
            m05_candidate_set_version=None,
            artifact_status=ArtifactStatus.BLOCKED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            decisions=(),
            diagnostics=precheck_diags,
        )
        # Invalid request context (e.g. naive cutoff / STRICT_PIT / forbidden payload) must not be handed over to M12
        return MainlineAdjudicationRunOutput(
            batch_result=blocked_batch,
            job_status=ArtifactStatus.BLOCKED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    # Helper to finalize valid-context batch with M12 handover
    def _finalize(batch: MainlineAdjudicationBatchResult) -> MainlineAdjudicationRunOutput:
        if not request.persist_to_m12:
            return apply_adjudication_handover_receipt(batch, persist_to_m12=False)
        if pure_bundle is not None:
            return apply_adjudication_handover_receipt(
                batch,
                persist_to_m12=True,
                receipt=pure_bundle.handover_receipt,
                save_exception=pure_bundle.handover_exception,
            )
        if m12_handover_port is None:
            return apply_adjudication_handover_receipt(
                batch,
                persist_to_m12=True,
                receipt=None,
                save_exception="M12AdjudicationHandoverPort is not provided while persist_to_m12=True",
            )
        try:
            receipt = m12_handover_port.save_adjudication_batch(
                batch,
                run_id=request.run_id,
                cutoff_at=request.cutoff_at,
            )
        except Exception as exc:  # noqa: BLE001
            return apply_adjudication_handover_receipt(
                batch,
                persist_to_m12=True,
                receipt=None,
                save_exception=f"{type(exc).__name__}: {exc}",
            )
        return apply_adjudication_handover_receipt(
            batch,
            persist_to_m12=True,
            receipt=receipt,
            save_exception=None,
        )

    # Step 1: Read M05 pinned FixedCandidateSet (Stage A1 FAILED vs Stage A2 BLOCKED)
    m05_read: PinnedM05ReadResult | None = None
    m05_exc: str | None = None
    if pure_bundle is not None:
        m05_read = pure_bundle.m05_read_result
        m05_exc = pure_bundle.m05_read_exception
    else:
        assert m12_read_port is not None
        try:
            m05_read = m12_read_port.read_pinned_m05_candidate_set(
                pinned_version_ref=request.m05_pinned_version_ref,
                purpose=request.purpose,
            )
        except Exception as exc:  # noqa: BLE001
            m05_exc = f"{type(exc).__name__}: {exc}"

    # Stage A1: Pre-batch M05 technical FAILED -> batch_result=None, job_status=FAILED, WITHHELD, NOT_ATTEMPTED
    if m05_exc is not None:
        return MainlineAdjudicationRunOutput(
            batch_result=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M08_M05_READ_FAILED",
                    field="m05_read",
                    key=(request.m05_pinned_version_ref,),
                    message=f"M05 pinned read raised exception: {m05_exc}",
                ),
            ),
        )

    if (
        m05_read is not None
        and (
            m05_read.read_status is ArtifactStatus.FAILED
            or (
                m05_read.candidate_set is not None
                and m05_read.candidate_set.artifact_status is ArtifactStatus.FAILED
            )
        )
    ):
        a1_diags = list(m05_read.diagnostics)
        a1_diags.append(
            Diagnostic(
                code="M08_M05_READ_FAILED",
                field="m05_read",
                key=(request.m05_pinned_version_ref,),
                message=(
                    f"M05 technical failure: read_status={m05_read.read_status.value}, "
                    f"artifact_status={m05_read.candidate_set.artifact_status.value if m05_read.candidate_set else None}"
                ),
            )
        )
        return MainlineAdjudicationRunOutput(
            batch_result=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=_dedup_sort_diagnostics(a1_diags),
        )

    # Stage A2: M05 batch-level admission checks
    batch_block_diags: list[Diagnostic] = []
    if m05_read is None:
        batch_block_diags.append(
            Diagnostic(
                code="M08_M05_BATCH_BLOCKED",
                field="m05_read",
                key=(request.m05_pinned_version_ref,),
                message="M05 read port returned None",
            )
        )
        m05_set: FixedCandidateSet | None = None
    else:
        batch_block_diags.extend(m05_read.diagnostics)
        # Non-COMPLETE read_status must ignore candidate_set payload (fail-closed)
        if m05_read.read_status is not ArtifactStatus.COMPLETE:
            m05_set = None
            batch_block_diags.append(
                Diagnostic(
                    code="M08_M05_BATCH_BLOCKED",
                    field="m05_read.read_status",
                    key=(request.m05_pinned_version_ref,),
                    message=f"M05 read_status must be COMPLETE, got {m05_read.read_status!r}",
                )
            )
        else:
            m05_set = m05_read.candidate_set
            if m05_set is None:
                batch_block_diags.append(
                    Diagnostic(
                        code="M08_M05_BATCH_BLOCKED",
                        field="m05_read.candidate_set",
                        key=(request.m05_pinned_version_ref,),
                        message="M05 candidate_set is None",
                    )
                )
        if m05_read.save_status is not SaveStatus.SAVED:
            batch_block_diags.append(
                Diagnostic(
                    code="M08_M05_BATCH_BLOCKED",
                    field="m05_read.save_status",
                    key=(request.m05_pinned_version_ref,),
                    message=f"M05 save_status must be SAVED, got {m05_read.save_status!r}",
                )
            )
        if (
            is_forbidden_implicit_version(m05_read.pinned_version_ref)
            or m05_read.pinned_version_ref != request.m05_pinned_version_ref
        ):
            batch_block_diags.append(
                Diagnostic(
                    code="M08_M05_BATCH_BLOCKED",
                    field="m05_read.pinned_version_ref",
                    key=(request.m05_pinned_version_ref,),
                    message=(
                        f"M05 echoed pinned_version_ref {m05_read.pinned_version_ref!r} "
                        f"does not match requested {request.m05_pinned_version_ref!r}"
                    ),
                )
            )

    req_cutoff_utc = request.cutoff_at.astimezone(timezone.utc)
    m05_cutoff_utc: datetime | None = None
    is_legal_empty_m05 = False

    if m05_set is not None:
        if m05_set.read_semantics != READ_SEMANTICS_PHASE1A:
            batch_block_diags.append(
                Diagnostic(
                    code="M08_M05_BATCH_BLOCKED",
                    field="m05.read_semantics",
                    key=(request.m05_pinned_version_ref,),
                    message=f"M05 read_semantics must be CURRENT_READ, got {m05_set.read_semantics!r}",
                )
            )
        if m05_set.trade_date != request.trade_date:
            batch_block_diags.append(
                Diagnostic(
                    code="M08_M05_BATCH_BLOCKED",
                    field="m05.trade_date",
                    key=(request.m05_pinned_version_ref,),
                    message=f"M05 trade_date {m05_set.trade_date!r} != request.trade_date {request.trade_date!r}",
                )
            )
        if not is_valid_aware_datetime(m05_set.cutoff_at):
            batch_block_diags.append(
                Diagnostic(
                    code="M08_INVALID_CUTOFF",
                    field="m05.cutoff_at",
                    key=(request.m05_pinned_version_ref,),
                    message="M05 cutoff_at must be a timezone-aware datetime with non-None utcoffset",
                )
            )
        else:
            m05_cutoff_utc = m05_set.cutoff_at.astimezone(timezone.utc)
            if m05_cutoff_utc > req_cutoff_utc:
                batch_block_diags.append(
                    Diagnostic(
                        code="M08_CUTOFF_ORDER_VIOLATION",
                        field="m05.cutoff_at",
                        key=(request.m05_pinned_version_ref,),
                        message=(
                            f"M05 cutoff_at ({to_utc_micro_iso(m05_set.cutoff_at)}) > "
                            f"request.cutoff_at ({to_utc_micro_iso(request.cutoff_at)})"
                        ),
                    )
                )

        is_legal_empty_m05 = (
            m05_set.artifact_status is ArtifactStatus.NOT_EVALUABLE
            and len(m05_set.candidates) == 0
        )
        if not is_legal_empty_m05:
            if m05_set.publish_eligibility in (
                PublishEligibility.WITHHELD,
                PublishEligibility.NOT_PUBLISHED,
            ):
                batch_block_diags.append(
                    Diagnostic(
                        code="M08_M05_BATCH_BLOCKED",
                        field="m05.publish_eligibility",
                        key=(request.m05_pinned_version_ref,),
                        message=f"M05 publish_eligibility={m05_set.publish_eligibility.value} is disallowed",
                    )
                )
            if m05_set.artifact_status in (
                ArtifactStatus.BLOCKED,
                ArtifactStatus.UNKNOWN,
                ArtifactStatus.NOT_EVALUABLE,
            ):
                batch_block_diags.append(
                    Diagnostic(
                        code="M08_M05_BATCH_BLOCKED",
                        field="m05.artifact_status",
                        key=(request.m05_pinned_version_ref,),
                        message=f"M05 artifact_status={m05_set.artifact_status.value} is disallowed",
                    )
                )
            if (
                m05_set.publish_eligibility
                in (PublishEligibility.PUBLISHABLE, PublishEligibility.PUBLISHABLE_WITH_LIMITS)
                and len(m05_set.candidates) == 0
            ):
                batch_block_diags.append(
                    Diagnostic(
                        code="M08_M05_BATCH_BLOCKED",
                        field="m05.candidates",
                        key=(request.m05_pinned_version_ref,),
                        message="M05 has positive publish_eligibility but empty candidates",
                    )
                )

        # Out-of-bounds target_representative_root_ids check
        if request.target_representative_root_ids is not None and len(
            request.target_representative_root_ids
        ) > 0:
            known_reps = {
                c.representative_root_id
                for c in m05_set.candidates
                if _is_non_blank_str(getattr(c, "representative_root_id", None))
            }
            for target_id in request.target_representative_root_ids:
                if not _is_non_blank_str(target_id) or target_id not in known_reps:
                    batch_block_diags.append(
                        Diagnostic(
                            code="M08_INVALID_REQUEST_CONTEXT",
                            field="target_representative_root_ids",
                            key=(str(target_id),),
                            message=(
                                f"target_representative_root_id {target_id!r} does not belong "
                                f"to M05 FixedCandidateSet"
                            ),
                        )
                    )

    m05_ver_for_batch = (
        m05_set.candidate_set_version
        if (m05_set is not None and _is_non_blank_str(m05_set.candidate_set_version))
        else None
    )
    adjudication_version = derive_adjudication_version(
        request,
        m05_candidate_set_version=m05_ver_for_batch,
    )

    if any(
        d.code
        in (
            "M08_M05_BATCH_BLOCKED",
            "M08_INVALID_CUTOFF",
            "M08_CUTOFF_ORDER_VIOLATION",
            "M08_INVALID_REQUEST_CONTEXT",
        )
        for d in batch_block_diags
    ):
        blocked_batch = _build_batch_result(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            adjudication_version=adjudication_version,
            m05_pinned_version_ref=request.m05_pinned_version_ref,
            m05_candidate_set_version=m05_ver_for_batch,
            artifact_status=ArtifactStatus.BLOCKED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            decisions=(),
            diagnostics=batch_block_diags,
        )
        return _finalize(blocked_batch)

    assert m05_set is not None and m05_cutoff_utc is not None and m05_ver_for_batch is not None

    # Stage A3: Legal empty target batch -> NOT_EVALUABLE / WITHHELD
    if is_legal_empty_m05 or (
        request.target_representative_root_ids is not None
        and len(request.target_representative_root_ids) == 0
    ):
        empty_reason = (
            "M05 confirmed legal zero-hotspot empty batch"
            if is_legal_empty_m05
            else "explicit empty target_representative_root_ids=()"
        )
        empty_batch = _build_batch_result(
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            adjudication_version=adjudication_version,
            m05_pinned_version_ref=request.m05_pinned_version_ref,
            m05_candidate_set_version=m05_ver_for_batch,
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            decisions=(),
            diagnostics=[
                *batch_block_diags,
                Diagnostic(
                    code="M08_EMPTY_ELIGIBLE_BATCH",
                    field="candidates",
                    key=(m05_ver_for_batch,),
                    message=empty_reason,
                ),
            ],
        )
        return _finalize(empty_batch)

    # Stage A4 -> Stage B: Per-candidate adjudication (candidate-level BLOCKED isolation)
    rep_counts: Counter[object] = Counter(
        getattr(c, "representative_root_id", None) for c in m05_set.candidates
    )
    if request.target_representative_root_ids is None:
        selected_clusters = list(m05_set.candidates)
    else:
        target_set = set(request.target_representative_root_ids)
        selected_clusters = [
            c
            for c in m05_set.candidates
            if getattr(c, "representative_root_id", None) in target_set
        ]

    binding_map: dict[str, CandidateEvalBinding] = {
        b.representative_root_id: b for b in request.candidate_eval_bindings
    }
    m06_reads_map = (
        dict(pure_bundle.m06_reads_by_ref) if pure_bundle is not None else {}
    )
    m06_exc_map = (
        dict(pure_bundle.m06_exceptions_by_ref) if pure_bundle is not None else {}
    )
    m07_reads_map = (
        dict(pure_bundle.m07_reads_by_ref) if pure_bundle is not None else {}
    )
    m07_exc_map = (
        dict(pure_bundle.m07_exceptions_by_ref) if pure_bundle is not None else {}
    )

    decisions: list[MainlineEstablishmentDecision] = []
    unverified_occ_counter: Counter[str] = Counter()

    for cluster in selected_clusters:
        m05_member_diags = _sort_member_identity_diagnostics(
            getattr(cluster, "member_identity_diagnostics", ())
        )
        cluster_violations = _validate_m05_cluster_invariants(
            cluster, rep_counts=rep_counts
        )

        # 1. M05 CandidateCluster invariant violation -> isolated REJECTED_MATRIX_ROW_12 with unverified evidence
        if cluster_violations:
            unverified_ev = _build_unverified_scope_evidence(
                cluster,
                m05_pinned_version_ref=request.m05_pinned_version_ref,
                m05_candidate_set_version=m05_ver_for_batch,
            )
            ev_hash_12 = _compute_unverified_ev_hash_12(unverified_ev)
            unverified_occ_counter[ev_hash_12] += 1
            occ = unverified_occ_counter[ev_hash_12]
            decision_id = f"{adjudication_version}:unverified:{ev_hash_12}:{occ}"
            reason_codes = ("M08_M05_CLUSTER_INVARIANT_VIOLATION",)
            decisions.append(
                MainlineEstablishmentDecision(
                    decision_id=decision_id,
                    scope_snapshot=None,
                    adjudication_disposition=AdjudicationDisposition.REJECTED_MATRIX_ROW_12,
                    matched_matrix_row=MatrixRowId.ROW_12,
                    mainline_decision=MainlineDecision.BLOCKED,
                    one_day_tour_decision=OneDayTourDecision.UNKNOWN,
                    recommendation_action=RecommendationAction.BLOCKED_NO_RECOMMENDATION,
                    candidate_status=ArtifactStatus.BLOCKED,
                    decision_reason_codes=reason_codes,
                    summary_rationale=(
                        f"ROW_12:{AdjudicationDisposition.REJECTED_MATRIX_ROW_12.value}"
                        f"->BLOCKED/UNKNOWN({','.join(reason_codes)})"
                    ),
                    unverified_scope_evidence=unverified_ev,
                    logic_evidence_ref=None,
                    market_evidence_ref=None,
                    isolated_diagnostics_ref=IsolatedDiagnosticsRef(
                        m05_member_identity_diagnostics=m05_member_diags,
                        m07_local_representative_diagnostic_refs=(),
                        not_used_in_matrix=True,
                    ),
                    m06_pinned_version_ref=None,
                    m07_pinned_version_ref=None,
                    diagnostics=_dedup_sort_diagnostics(
                        [
                            Diagnostic(
                                code="M08_M05_CLUSTER_INVARIANT_VIOLATION",
                                field="m05_candidate_cluster",
                                key=(decision_id,),
                                message="; ".join(cluster_violations),
                            )
                        ]
                    ),
                )
            )
            continue

        # Verified legal CandidateScopeSnapshot
        scope_snapshot = CandidateScopeSnapshot(
            m05_pinned_version_ref=request.m05_pinned_version_ref,
            m05_candidate_set_version=m05_ver_for_batch,
            representative_root_id=cluster.representative_root_id,
            member_root_ids=tuple(cluster.member_root_ids),
            identity_classification=cluster.identity_classification,
            resolved_mainline_id=cluster.resolved_mainline_id,
            downstream_dispatch_eligibility=cluster.downstream_dispatch_eligibility,
        )
        decision_id = f"{adjudication_version}:{scope_snapshot.representative_root_id}"

        # 2. Short-circuit LIVE_EXISTING (P2: no M06/M07 read, exact resolved_mainline_id preserved)
        if scope_snapshot.identity_classification is IdentityClassification.LIVE_EXISTING:
            decisions.append(
                MainlineEstablishmentDecision(
                    decision_id=decision_id,
                    scope_snapshot=scope_snapshot,
                    adjudication_disposition=AdjudicationDisposition.SKIPPED_LIVE_EXISTING,
                    matched_matrix_row=None,
                    mainline_decision=None,
                    one_day_tour_decision=None,
                    recommendation_action=RecommendationAction.SKIPPED_EXISTING_LIVE,
                    candidate_status=ArtifactStatus.NOT_EVALUABLE,
                    decision_reason_codes=("M08_CANDIDATE_SKIPPED_LIVE_EXISTING",),
                    summary_rationale=(
                        f"SKIPPED_LIVE_EXISTING:{scope_snapshot.resolved_mainline_id}"
                    ),
                    unverified_scope_evidence=None,
                    logic_evidence_ref=None,
                    market_evidence_ref=None,
                    isolated_diagnostics_ref=IsolatedDiagnosticsRef(
                        m05_member_identity_diagnostics=m05_member_diags,
                        m07_local_representative_diagnostic_refs=(),
                        not_used_in_matrix=True,
                    ),
                    m06_pinned_version_ref=None,
                    m07_pinned_version_ref=None,
                    diagnostics=(),
                )
            )
            continue

        # 3. Short-circuit M05 BLOCKED (P3: STOPPED_M05_BLOCKED -> ROW_12, no M06/M07 read)
        if scope_snapshot.identity_classification is IdentityClassification.BLOCKED:
            reason_codes = ("M08_CANDIDATE_M05_BLOCKED",)
            m05_cand_diags = _extract_m05_candidate_diagnostics(
                m05_set.diagnostics, scope_snapshot.representative_root_id
            )
            decisions.append(
                MainlineEstablishmentDecision(
                    decision_id=decision_id,
                    scope_snapshot=scope_snapshot,
                    adjudication_disposition=AdjudicationDisposition.STOPPED_M05_BLOCKED,
                    matched_matrix_row=MatrixRowId.ROW_12,
                    mainline_decision=MainlineDecision.BLOCKED,
                    one_day_tour_decision=OneDayTourDecision.UNKNOWN,
                    recommendation_action=RecommendationAction.BLOCKED_NO_RECOMMENDATION,
                    candidate_status=ArtifactStatus.BLOCKED,
                    decision_reason_codes=reason_codes,
                    summary_rationale=(
                        f"ROW_12:{AdjudicationDisposition.STOPPED_M05_BLOCKED.value}"
                        f"->BLOCKED/UNKNOWN({','.join(reason_codes)})"
                    ),
                    unverified_scope_evidence=None,
                    logic_evidence_ref=None,
                    market_evidence_ref=None,
                    isolated_diagnostics_ref=IsolatedDiagnosticsRef(
                        m05_member_identity_diagnostics=m05_member_diags,
                        m07_local_representative_diagnostic_refs=(),
                        not_used_in_matrix=True,
                    ),
                    m06_pinned_version_ref=None,
                    m07_pinned_version_ref=None,
                    diagnostics=m05_cand_diags,
                )
            )
            continue

        # 4. Eligible candidate (FIRST_TIME or HISTORICAL_RESTART): read M06 & M07 pinned refs
        binding = binding_map.get(scope_snapshot.representative_root_id)
        m06_ref_valid = binding is not None and not is_forbidden_implicit_version(
            binding.m06_pinned_version_ref
        )
        m07_ref_valid = binding is not None and not is_forbidden_implicit_version(
            binding.m07_pinned_version_ref
        )

        m06_read: PinnedM06ReadResult | None = None
        m06_exc: str | None = None
        if m06_ref_valid:
            assert binding is not None and binding.m06_pinned_version_ref is not None
            if pure_bundle is not None:
                m06_exc = m06_exc_map.get(binding.m06_pinned_version_ref)
                m06_read = m06_reads_map.get(binding.m06_pinned_version_ref)
            else:
                assert m12_read_port is not None
                try:
                    m06_read = m12_read_port.read_pinned_m06_logic_result(
                        pinned_version_ref=binding.m06_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:  # noqa: BLE001
                    m06_exc = f"{type(exc).__name__}: {exc}"

        m07_read: PinnedM07ReadResult | None = None
        m07_exc: str | None = None
        if m07_ref_valid:
            assert binding is not None and binding.m07_pinned_version_ref is not None
            if pure_bundle is not None:
                m07_exc = m07_exc_map.get(binding.m07_pinned_version_ref)
                m07_read = m07_reads_map.get(binding.m07_pinned_version_ref)
            else:
                assert m12_read_port is not None
                try:
                    m07_read = m12_read_port.read_pinned_m07_market_result(
                        pinned_version_ref=binding.m07_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:  # noqa: BLE001
                    m07_exc = f"{type(exc).__name__}: {exc}"

        # P1: Technical FAILED check across BOTH M06 and M07 before any P3 rejection
        failed_codes: list[str] = []
        failed_diags: list[Diagnostic] = []

        if m06_exc is not None or (
            m06_read is not None
            and (
                m06_read.read_status is ArtifactStatus.FAILED
                or (
                    m06_read.result is not None
                    and m06_read.result.artifact_status is ArtifactStatus.FAILED
                )
            )
        ):
            failed_codes.append("M08_M06_READ_FAILED")
            if m06_read is not None:
                failed_diags.extend(m06_read.diagnostics)
                if m06_read.result is not None:
                    failed_diags.extend(m06_read.result.diagnostics)
            failed_diags.append(
                Diagnostic(
                    code="M08_M06_READ_FAILED",
                    field="m06_read",
                    key=(scope_snapshot.representative_root_id,),
                    message=(
                        f"M06 read exception: {m06_exc}"
                        if m06_exc is not None
                        else "M06 read_status or artifact_status is FAILED"
                    ),
                )
            )

        if m07_exc is not None or (
            m07_read is not None
            and (
                m07_read.read_status is ArtifactStatus.FAILED
                or (
                    m07_read.result is not None
                    and m07_read.result.artifact_status is ArtifactStatus.FAILED
                )
            )
        ):
            failed_codes.append("M08_M07_READ_FAILED")
            if m07_read is not None:
                failed_diags.extend(m07_read.diagnostics)
                if m07_read.result is not None:
                    failed_diags.extend(m07_read.result.diagnostics)
            failed_diags.append(
                Diagnostic(
                    code="M08_M07_READ_FAILED",
                    field="m07_read",
                    key=(scope_snapshot.representative_root_id,),
                    message=(
                        f"M07 read exception: {m07_exc}"
                        if m07_exc is not None
                        else "M07 read_status or artifact_status is FAILED"
                    ),
                )
            )

        if failed_codes:
            sorted_failed = tuple(sorted(set(failed_codes)))
            decisions.append(
                MainlineEstablishmentDecision(
                    decision_id=decision_id,
                    scope_snapshot=scope_snapshot,
                    adjudication_disposition=AdjudicationDisposition.FAILED_TECHNICAL,
                    matched_matrix_row=None,
                    mainline_decision=None,
                    one_day_tour_decision=None,
                    recommendation_action=RecommendationAction.NONE_TECHNICAL_FAILURE,
                    candidate_status=ArtifactStatus.FAILED,
                    decision_reason_codes=sorted_failed,
                    summary_rationale=f"FAILED_TECHNICAL:{','.join(sorted_failed)}",
                    unverified_scope_evidence=None,
                    logic_evidence_ref=None,
                    market_evidence_ref=None,
                    isolated_diagnostics_ref=IsolatedDiagnosticsRef(
                        m05_member_identity_diagnostics=m05_member_diags,
                        m07_local_representative_diagnostic_refs=(),
                        not_used_in_matrix=True,
                    ),
                    m06_pinned_version_ref=(
                        binding.m06_pinned_version_ref if m06_ref_valid and binding else None
                    ),
                    m07_pinned_version_ref=(
                        binding.m07_pinned_version_ref if m07_ref_valid and binding else None
                    ),
                    diagnostics=_dedup_sort_diagnostics(failed_diags),
                )
            )
            continue

        # P3: Cross-artifact binding, contract & global scope conflict guards
        m06_view, m06_rej_codes, m06_diags = _validate_m06_for_candidate(
            binding=binding,
            m06_read=m06_read,
            scope_snapshot=scope_snapshot,
            request=request,
            m05_cutoff_utc=m05_cutoff_utc,
            req_cutoff_utc=req_cutoff_utc,
        )
        m07_view, m07_rej_codes, m07_diags, c4_exemptible_diag = _validate_m07_for_candidate(
            binding=binding,
            m07_read=m07_read,
            scope_snapshot=scope_snapshot,
            request=request,
            m05_cutoff_utc=m05_cutoff_utc,
            req_cutoff_utc=req_cutoff_utc,
        )

        all_rej_codes = tuple(sorted(set([*m06_rej_codes, *m07_rej_codes])))
        if (
            c4_exemptible_diag is not None
            and all_rej_codes == ("M08_M07_PUBLISH_DISALLOWED",)
        ):
            # C4: the candidate's sole violation, across M06 and M07, is the
            # credible M07 WITHHELD. Drop exactly the synthesised publish
            # diagnostic (no new diagnostic code is invented; the M07
            # payload's own diagnostics stay) and let the matrix decide,
            # which lands a credible market UNKNOWN on ROW_10.
            all_rej_codes = ()
            m07_diags = [d for d in m07_diags if d is not c4_exemptible_diag]
        all_cand_diags = _dedup_sort_diagnostics([*m06_diags, *m07_diags])
        m07_local_rep_diags = (
            tuple(sorted(m07_view.local_representative_diagnostic_refs))
            if m07_view is not None
            else ()
        )
        isolated_ref = IsolatedDiagnosticsRef(
            m05_member_identity_diagnostics=m05_member_diags,
            m07_local_representative_diagnostic_refs=m07_local_rep_diags,
            not_used_in_matrix=True,
        )

        if all_rej_codes:
            decisions.append(
                MainlineEstablishmentDecision(
                    decision_id=decision_id,
                    scope_snapshot=scope_snapshot,
                    adjudication_disposition=AdjudicationDisposition.REJECTED_MATRIX_ROW_12,
                    matched_matrix_row=MatrixRowId.ROW_12,
                    mainline_decision=MainlineDecision.BLOCKED,
                    one_day_tour_decision=OneDayTourDecision.UNKNOWN,
                    recommendation_action=RecommendationAction.BLOCKED_NO_RECOMMENDATION,
                    candidate_status=ArtifactStatus.BLOCKED,
                    decision_reason_codes=all_rej_codes,
                    summary_rationale=(
                        f"ROW_12:{AdjudicationDisposition.REJECTED_MATRIX_ROW_12.value}"
                        f"->BLOCKED/UNKNOWN({','.join(all_rej_codes)})"
                    ),
                    unverified_scope_evidence=None,
                    logic_evidence_ref=(
                        _build_logic_evidence_ref(m06_view)
                        if m06_view is not None
                        else None
                    ),
                    market_evidence_ref=(
                        _build_market_evidence_ref(m07_view)
                        if m07_view is not None
                        else None
                    ),
                    isolated_diagnostics_ref=isolated_ref,
                    m06_pinned_version_ref=(
                        m06_view.pinned_version_ref
                        if m06_view is not None and _is_non_blank_str(m06_view.pinned_version_ref)
                        else None
                    ),
                    m07_pinned_version_ref=(
                        m07_view.pinned_version_ref
                        if m07_view is not None and _is_non_blank_str(m07_view.pinned_version_ref)
                        else None
                    ),
                    diagnostics=all_cand_diags,
                )
            )
            continue

        # P4 / P5: C2 12-row matrix deterministic adjudication (ROW_01..ROW_11)
        assert m06_view is not None and m07_view is not None
        assert (
            m06_view.logic_state is not None
            and m06_view.logic_level is not None
            and m06_view.line_classification is not None
            and m06_view.pinned_version_ref is not None
            and m07_view.pinned_version_ref is not None
        )
        (
            matched_row,
            mainline_dec,
            odt_dec,
            rec_action,
            reason_codes,
            cand_status,
        ) = adjudicate_matrix_cell(
            logic_state=m06_view.logic_state,
            logic_level=m06_view.logic_level,
            line_classification=m06_view.line_classification,
            effective_market_state=m07_view.effective_market_state,
            identity_classification=scope_snapshot.identity_classification,
            m05_artifact_status=m05_set.artifact_status,
            m06_artifact_status=m06_view.artifact_status,
            m07_artifact_status=m07_view.artifact_status,
        )
        summary = (
            f"{matched_row.value}:"
            f"{m06_view.logic_state.value}/{m06_view.logic_level.value}/{m06_view.line_classification.value}"
            f"+{m07_view.effective_market_state.value}"
            f"->{mainline_dec.value}/{odt_dec.value}({rec_action.value})"
        )
        decisions.append(
            MainlineEstablishmentDecision(
                decision_id=decision_id,
                scope_snapshot=scope_snapshot,
                adjudication_disposition=AdjudicationDisposition.MATRIX_ADJUDICATED,
                matched_matrix_row=matched_row,
                mainline_decision=mainline_dec,
                one_day_tour_decision=odt_dec,
                recommendation_action=rec_action,
                candidate_status=cand_status,
                decision_reason_codes=tuple(sorted(set(reason_codes))),
                summary_rationale=summary,
                unverified_scope_evidence=None,
                logic_evidence_ref=_build_logic_evidence_ref(m06_view),
                market_evidence_ref=_build_market_evidence_ref(m07_view),
                isolated_diagnostics_ref=isolated_ref,
                m06_pinned_version_ref=m06_view.pinned_version_ref,
                m07_pinned_version_ref=m07_view.pinned_version_ref,
                diagnostics=all_cand_diags,
            )
        )

    # C4: Batch aggregation (FAILED priority + B1..B8)
    batch_status, digest_publish_elig = aggregate_batch_status(
        decisions,
        m05_artifact_status=m05_set.artifact_status,
    )
    batch_diags: list[Diagnostic] = list(batch_block_diags)
    if batch_status is ArtifactStatus.NOT_EVALUABLE:
        batch_diags.append(
            Diagnostic(
                code="M08_EMPTY_ELIGIBLE_BATCH",
                field="candidates",
                key=(m05_ver_for_batch,),
                message="All target candidates were legally skipped as LIVE_EXISTING",
            )
        )

    batch_result = _build_batch_result(
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        run_id=request.run_id,
        rule_version=request.rule_version,
        adjudication_version=adjudication_version,
        m05_pinned_version_ref=request.m05_pinned_version_ref,
        m05_candidate_set_version=m05_ver_for_batch,
        artifact_status=batch_status,
        digest_publish_eligibility=digest_publish_elig,
        decisions=decisions,
        diagnostics=batch_diags,
    )
    return _finalize(batch_result)


# ---------------------------------------------------------------------------
# Public Entrypoints: Pure Offline Evaluation & Port-Wired Orchestration
# ---------------------------------------------------------------------------


def evaluate_mainline_adjudication_from_inputs(
    request: MainlineAdjudicationRequest,
    bundle: M08PureInputBundle,
    *,
    extra_payload: Mapping[str, object] | None = None,
) -> MainlineAdjudicationRunOutput:
    """Pure deterministic offline evaluation consuming M08PureInputBundle (zero mocks/stubs/fakes)."""

    merged_extra: list[tuple[str, object]] = list(bundle.extra_payload)
    if extra_payload:
        merged_extra.extend(extra_payload.items())
    try:
        return _evaluate_pipeline(
            request=request,
            extra_payload=merged_extra if merged_extra else None,
            m12_read_port=None,
            m12_handover_port=None,
            pure_bundle=bundle,
        )
    except Exception as exc:  # noqa: BLE001
        return MainlineAdjudicationRunOutput(
            batch_result=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M08_INTERNAL_ENGINE_FAILED",
                    field="m08_engine",
                    message=f"M08 internal deterministic engine failure: {type(exc).__name__}: {exc}",
                ),
            ),
        )


def run_m08_mainline_adjudication(
    request: MainlineAdjudicationRequest,
    *,
    m12_read_port: M12AdjudicationAssetReadPort,
    m12_handover_port: M12AdjudicationHandoverPort | None = None,
    extra_payload: Mapping[str, object] | None = None,
) -> MainlineAdjudicationRunOutput:
    """End-to-end M08 RC-07b orchestrator consuming explicit pinned M12 read/write ports."""

    try:
        return _evaluate_pipeline(
            request=request,
            extra_payload=extra_payload,
            m12_read_port=m12_read_port,
            m12_handover_port=m12_handover_port,
            pure_bundle=None,
        )
    except Exception as exc:  # noqa: BLE001
        return MainlineAdjudicationRunOutput(
            batch_result=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code="M08_INTERNAL_ENGINE_FAILED",
                    field="m08_engine",
                    message=f"M08 internal deterministic engine failure: {type(exc).__name__}: {exc}",
                ),
            ),
        )


__all__ = [
    "VALID_M06_TRIPLETS",
    "adjudicate_matrix_cell",
    "aggregate_batch_status",
    "apply_adjudication_handover_receipt",
    "canonical_digest_preimage",
    "compute_content_digest",
    "derive_adjudication_version",
    "evaluate_mainline_adjudication_from_inputs",
    "is_forbidden_implicit_version",
    "is_valid_aware_datetime",
    "run_m08_mainline_adjudication",
    "to_utc_micro_iso",
    "verify_m08_digest",
]
