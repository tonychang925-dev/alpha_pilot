"""Pure deterministic M10 Leader & Zhongjun Research engine (Contract v0.1.1, Design v0.1.1).

Two independent public capability entrypoints (zero reverse callbacks, zero shared mutable state):
- E1 (RC-08a): Pre-cycle role fact preparation (100% deterministic M-leg)
  - C1: Request guard, CURRENT_READ & aware cutoff_at check, forbidden input hard interception
  - C2: P1->P5 calendar & AP-R7 Live/Scope admission
  - C3/C4: 4-category role fact ingestion, T-1 prior anchor separation, AP-R13 single-leader
    uniqueness, M01 echo guard, M03 non-SSE localized isolation, AP-R14b strict-greater height
    surpass, Channel A/B physical separation, 25-cell F_perf x F_chal & 48-cell E1 state resolution
- E2 (RC-08b): Post-cycle role study & proposals (deterministic M-leg skeleton; S-leg disabled)
  - C1/C2: P1->P5 admission + 36-cell U_08a x U_M09E1 cross-upstream pinned dual binding & causal
    version chain verification (m09_e1.consumed_rc08a_pinned_version_ref == rc08a_pinned_version_ref)
  - C5: Single-role independent routing (leader_anchor_state & zhongjun_anchor_state), R-c10
    sentiment-decoupled leader four-state study, AP-R16 zhongjun continuity, AP-R17b multi-mainline
    isolation, R-c7 UNKNOWN proposal block, unfrozen OPEN-M10-01/03/04 fail-closed, 32-cell merge
- C6 (Shared): 7 hard invariants guard, M10-DIGEST-v1 canonical SHA-256, M12 append-only RW handover

Zero SQL, zero database connections, zero LLM calls, zero formal CMD/ledger writes,
zero trading advice, zero fallback/mock/stub logic, strict Phase 1A CURRENT_READ.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from decimal import Context, Decimal, InvalidOperation, ROUND_HALF_EVEN
import hashlib
import json
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m10 import (
    BROAD_MEMBER_DECLINE_OWNER,
    DIGEST_SCHEMA_VERSION,
    F10_SOURCE_RETIRED_STATUS,
    FORBIDDEN_COMMON_INPUT_MARKERS,
    FORBIDDEN_E1_ONLY_INPUT_MARKERS,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    FORBIDDEN_ROLE_RECORD_SOURCES,
    M09_SINGLE_CYCLE_ENTRY_KIND,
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
    M10_PEAK_WINDOW_RULE_TBD,
    M10_PINNED_VERSION_MISMATCH,
    M10_PRIOR_IDENTITY_UNKNOWN,
    M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
    M10_PRIOR_ROLE_READ_FAILED,
    M10_STUDY_RULE_TBD,
    M10_STUDY_VERSION_CONFLICT,
    M10_UNAPPLIED_CONFIRMATION_EXCLUDED,
    M10_ZERO_LIVE_DAY,
    OPEN_DISCLOSURE_M10_01,
    OPEN_DISCLOSURE_M10_02,
    OPEN_DISCLOSURE_M10_03,
    OPEN_DISCLOSURE_M10_04,
    PRIOR_ANCHOR_BASIS_T_MINUS_1,
    READ_SEMANTICS_PHASE1A,
    SSE_AUTHORIZED_EXCHANGE,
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
    M10PostCycleRunOutput,
    M10PreCycleRunOutput,
    M10RoleResearchService,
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
    ZhongjunContinuityState,
    ZhongjunContinuityStudy,
    ZhongjunEvidencePartition,
)

# ---------------------------------------------------------------------------
# Status Total Order, Decimal/UTC Normalization & Digest Helpers
# ---------------------------------------------------------------------------

STATUS_SEVERITY: Mapping[ArtifactStatus, int] = {
    ArtifactStatus.COMPLETE: 1,
    ArtifactStatus.PARTIAL: 2,
    ArtifactStatus.NOT_EVALUABLE: 3,
    ArtifactStatus.UNKNOWN: 4,
    ArtifactStatus.BLOCKED: 5,
    ArtifactStatus.FAILED: 6,
}

FACT_SEVERITY: Mapping[FactSectionState, int] = {
    FactSectionState.NOT_APPLICABLE: 0,
    FactSectionState.COMPLETE: 1,
    FactSectionState.PARTIAL: 2,
    FactSectionState.NOT_EVALUABLE: 3,
    FactSectionState.UNKNOWN: 4,
    FactSectionState.BLOCKED: 5,
}

_DECIMAL_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)

_SCOPE_UNKNOWN_DIAG_CODES: frozenset[str] = frozenset(
    {
        M10_LIVE_OR_SCOPE_UNKNOWN,
        "SCOPE_MEMBERS_UNKNOWN",
        "UNKNOWN_SCOPE_MEMBERS",
    }
)


def max_artifact_status(*statuses: ArtifactStatus) -> ArtifactStatus:
    """Strict 6-state total order: FAILED > BLOCKED > UNKNOWN > NOT_EVALUABLE > PARTIAL > COMPLETE."""

    if not statuses:
        return ArtifactStatus.COMPLETE
    return max(statuses, key=lambda s: STATUS_SEVERITY[s])


def is_valid_aware_datetime(value: object) -> bool:
    if not isinstance(value, datetime):
        return False
    if value.tzinfo is None:
        return False
    return value.tzinfo.utcoffset(value) is not None


def to_utc_micro_iso(dt: datetime) -> str:
    if not is_valid_aware_datetime(dt):
        raise ValueError("datetime must be timezone-aware with non-None utcoffset")
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def normalize_decimal_str(value: str | Decimal | int | None) -> str | None:
    """Normalize decimal string under Context(prec=28, ROUND_HALF_EVEN), no scientific notation."""

    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"Boolean is not a valid decimal value: {value!r}")
    if isinstance(value, float):
        raise ValueError(f"Binary float forbidden in M10 decimal normalization: {value!r}")
    try:
        raw = str(value).strip()
        if raw == "":
            raise ValueError("Empty string is not a valid decimal value")
        d = _DECIMAL_CTX.create_decimal(raw)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Invalid decimal string: {value!r}") from exc
    if not d.is_finite():
        raise ValueError(f"Non-finite decimal forbidden: {value!r}")
    if d == 0:
        return "0"
    norm = d.normalize(_DECIMAL_CTX)
    formatted = format(norm, "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    if formatted in ("", "-0"):
        return "0"
    return formatted


def is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def is_forbidden_implicit_version(token: object) -> bool:
    if not isinstance(token, str):
        return True
    stripped = token.strip()
    if stripped == "":
        return True
    lowered = stripped.lower()
    if lowered in FORBIDDEN_IMPLICIT_VERSION_TOKENS:
        return True
    if lowered.endswith(":latest") or lowered.endswith("/latest"):
        return True
    return False


def _canonical_json(obj: Any) -> str:
    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def build_proposal_id(
    *,
    study_version: str,
    proposal_kind: RoleCandidateProposalKind,
    target_role_type: FormalRoleType,
    stock_id: str,
) -> str:
    return (
        f"{study_version}:prop:{proposal_kind.value}:"
        f"{target_role_type.value}:{stock_id}"
    )


def derive_default_study_version(
    request: PreCycleRoleFactsRequest | PostCycleRoleStudyRequest,
) -> str:
    """Derive deterministic study_version (Contract §4.1), excluding run_id/purpose/persist_to_m12."""

    if request.study_version is not None:
        return request.study_version
    mainline_key = request.target_mainline_id.strip()
    cutoff_utc = to_utc_micro_iso(request.cutoff_at)
    if isinstance(request, PreCycleRoleFactsRequest):
        entry_short = "e1"
        bindings_seed = [
            {"stock_id": b.stock_id, "m03_pinned_version_ref": b.m03_pinned_version_ref}
            for b in sorted(
                request.m03_stock_bindings,
                key=lambda b: (b.stock_id, b.m03_pinned_version_ref),
            )
        ]
        version_seed: dict[str, Any] = {
            "entry_kind": M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS.value,
            "trade_date": request.trade_date.isoformat(),
            "cutoff_at": cutoff_utc,
            "exchange": request.exchange,
            "read_semantics": request.read_semantics,
            "rule_version": request.rule_version,
            "target_mainline_id": request.target_mainline_id,
            "live_snapshot_version": request.live_snapshot_version,
            "role_snapshot_version": request.role_snapshot_version,
            "m03_stock_bindings": bindings_seed,
        }
    else:
        entry_short = "e2"
        bindings_seed = [
            {"stock_id": b.stock_id, "m03_pinned_version_ref": b.m03_pinned_version_ref}
            for b in sorted(
                request.supplementary_m03_bindings,
                key=lambda b: (b.stock_id, b.m03_pinned_version_ref),
            )
        ]
        version_seed = {
            "entry_kind": M10EntryKind.E2_POST_CYCLE_ROLE_STUDY.value,
            "trade_date": request.trade_date.isoformat(),
            "cutoff_at": cutoff_utc,
            "exchange": request.exchange,
            "read_semantics": request.read_semantics,
            "rule_version": request.rule_version,
            "target_mainline_id": request.target_mainline_id,
            "live_snapshot_version": request.live_snapshot_version,
            "rc08a_pinned_version_ref": request.rc08a_pinned_version_ref,
            "m09_e1_pinned_version_ref": request.m09_e1_pinned_version_ref,
            "supplementary_m03_bindings": bindings_seed,
        }
    fingerprint = hashlib.sha256(_canonical_json(version_seed).encode("utf-8")).hexdigest()[:16]
    return f"m10-{entry_short}-{request.trade_date.strftime('%Y%m%d')}-{mainline_key}-{fingerprint}"


# ---------------------------------------------------------------------------
# M10-DIGEST-v1 Serialization (Contract §4.1 & §4.2)
# ---------------------------------------------------------------------------


def _serialize_diagnostic(d: Diagnostic) -> dict[str, Any]:
    return {
        "code": d.code,
        "field": d.field,
        "key": list(d.key) if d.key is not None else None,
        "message": d.message,
    }


def _diag_sort_key(d: Diagnostic) -> tuple[str, str, tuple[str, ...], str]:
    key_tuple = tuple(str(x) for x in d.key) if d.key is not None else ()
    return (d.code, d.field or "", key_tuple, d.message)


def _dedup_and_sort_diagnostics(diags: Sequence[Diagnostic]) -> tuple[Diagnostic, ...]:
    seen: set[tuple[str, str | None, tuple[str, ...] | None, str]] = set()
    unique: list[Diagnostic] = []
    for d in diags:
        sig = (
            d.code,
            d.field,
            tuple(str(x) for x in d.key) if d.key is not None else None,
            d.message,
        )
        if sig not in seen:
            seen.add(sig)
            unique.append(d)
    unique.sort(key=_diag_sort_key)
    return tuple(unique)


def _serialize_component_status(c: ComponentStatusRecord) -> dict[str, Any]:
    return {
        "component": c.component.value,
        "reason_code": c.reason_code,
        "status": c.status.value,
    }


def _serialize_formal_anchor_record(r: FormalAnchorIdentityRecord) -> dict[str, Any]:
    return {
        "cmd_applied_at": to_utc_micro_iso(r.cmd_applied_at),
        "effective_from": r.effective_from.isoformat(),
        "in_current_scope": r.in_current_scope,
        "mainline_id": r.mainline_id,
        "multi_mainline_scope_isolated": r.multi_mainline_scope_isolated,
        "role_record_id": r.role_record_id,
        "role_type": r.role_type.value,
        "stock_id": r.stock_id,
    }


def _serialize_stock_perf(p: StockObjectivePerfFact) -> dict[str, Any]:
    return {
        "amount_yuan": normalize_decimal_str(p.amount_yuan),
        "close_price": normalize_decimal_str(p.close_price),
        "df07_limit_status": p.df07_limit_status.value,
        "f10_source_status": p.f10_source_status,
        "is_limit_down": p.is_limit_down,
        "is_limit_up": p.is_limit_up,
        "is_role_reconfirmation": p.is_role_reconfirmation,
        "m01_fact_status": p.m01_fact_status.value,
        "m03_deferred_breakout_status": p.m03_deferred_breakout_status.value,
        "m03_non_sse_blocked": p.m03_non_sse_blocked,
        "m03_pinned_version_ref": p.m03_pinned_version_ref,
        "m03_tech_status": p.m03_tech_status.value,
        "pct_chg": normalize_decimal_str(p.pct_chg),
        "rc5_below_ma10": p.rc5_below_ma10,
        "stock_id": p.stock_id,
        "streak_count": p.streak_count,
        "turnover_rate_f_pct": normalize_decimal_str(p.turnover_rate_f_pct),
        "turnover_rate_pct": normalize_decimal_str(p.turnover_rate_pct),
        "tushare_large_net_yuan": normalize_decimal_str(p.tushare_large_net_yuan),
        "volume_ratio": normalize_decimal_str(p.volume_ratio),
    }


def _serialize_height_surpass_fact(f: HeightSurpassChallengerFact) -> dict[str, Any]:
    return {
        "challenger_streak": f.challenger_streak,
        "is_formal_replacement": f.is_formal_replacement,
        "prior_leader_round_peak_streak": f.prior_leader_round_peak_streak,
        "stock_id": f.stock_id,
        "strictly_surpassed": f.strictly_surpassed,
    }


def _serialize_channel_a(ch: ChannelAFormalAndObjectiveFacts) -> dict[str, Any]:
    anchors = ch.prior_formal_role_anchors
    perf = ch.anchor_t_day_performance_facts
    zj = perf.zhongjun_evidence_partition
    chal = ch.t_day_challenge_facts
    hs = chal.height_surpass_facts
    return {
        "anchor_t_day_performance_facts": {
            "formal_leader_perf": (
                _serialize_stock_perf(perf.formal_leader_perf)
                if perf.formal_leader_perf is not None
                else None
            ),
            "is_role_reconfirmation": perf.is_role_reconfirmation,
            "leader_perf_state": perf.leader_perf_state.value,
            "zhongjun_evidence_partition": {
                "broad_member_decline_owner": zj.broad_member_decline_owner,
                "formal_zhongjun_anchor_perf": [
                    _serialize_stock_perf(x)
                    for x in sorted(zj.formal_zhongjun_anchor_perf, key=lambda x: x.stock_id)
                ],
                "formal_zhongjun_perf_state": zj.formal_zhongjun_perf_state.value,
                "high_amount_members_perf": [
                    _serialize_stock_perf(x)
                    for x in sorted(zj.high_amount_members_perf, key=lambda x: x.stock_id)
                ],
                "high_amount_members_perf_state": zj.high_amount_members_perf_state.value,
                "high_amount_not_zhongjun_identity": zj.high_amount_not_zhongjun_identity,
            },
        },
        "prior_formal_role_anchors": {
            "anchor_aggregate_state": anchors.anchor_aggregate_state.value,
            "ap_r13_single_leader_verified": anchors.ap_r13_single_leader_verified,
            "formal_leader": (
                _serialize_formal_anchor_record(anchors.formal_leader)
                if anchors.formal_leader is not None
                else None
            ),
            "formal_zhongjuns": [
                _serialize_formal_anchor_record(r)
                for r in sorted(
                    anchors.formal_zhongjuns,
                    key=lambda r: (r.stock_id, r.role_record_id),
                )
            ],
            "leader_anchor_state": anchors.leader_anchor_state.value,
            "same_day_t_cmd_excluded": anchors.same_day_t_cmd_excluded,
            "snapshot_as_of_basis": anchors.snapshot_as_of_basis,
            "zhongjun_anchor_state": anchors.zhongjun_anchor_state.value,
        },
        "t_day_challenge_facts": {
            "auto_leader_reelection_performed": chal.auto_leader_reelection_performed,
            "challenge_section_state": chal.challenge_section_state.value,
            "height_surpass_facts": {
                "evaluation_state": hs.evaluation_state.value,
                "peak_window_rule_ref": hs.peak_window_rule_ref,
                "prior_leader_round_peak_streak": hs.prior_leader_round_peak_streak,
                "prior_leader_stock_id": hs.prior_leader_stock_id,
                "reason_code": hs.reason_code,
                "surpass_facts": [
                    _serialize_height_surpass_fact(sf)
                    for sf in sorted(hs.surpass_facts, key=lambda sf: sf.stock_id)
                ],
            },
            "member_strength_and_turnover_observations": [
                _serialize_stock_perf(x)
                for x in sorted(
                    chal.member_strength_and_turnover_observations,
                    key=lambda x: x.stock_id,
                )
            ],
        },
    }


def _serialize_channel_b(ch: IsolatedUnconfirmedCandidatesChannel) -> dict[str, Any]:
    return {
        "auto_confirm_on_effective_date": ch.auto_confirm_on_effective_date,
        "candidate_channel_status": ch.candidate_channel_status.value,
        "candidates": [
            {
                "auto_confirm_on_effective_date": c.auto_confirm_on_effective_date,
                "candidate_id": c.candidate_id,
                "effective_from": c.effective_from.isoformat() if c.effective_from is not None else None,
                "formal_authority": c.formal_authority.value,
                "mainline_id": c.mainline_id,
                "nominated_on_date": c.nominated_on_date.isoformat(),
                "not_formal_role_anchor": c.not_formal_role_anchor,
                "source_ref": c.source_ref,
                "stock_id": c.stock_id,
                "target_role_type": c.target_role_type.value,
            }
            for c in sorted(ch.candidates, key=lambda c: (c.candidate_id, c.stock_id))
        ],
        "formal_authority": ch.formal_authority.value,
        "not_formal_role_anchor": ch.not_formal_role_anchor,
    }


def _serialize_e2_factual_layer(layer: E2FactualEvidenceLayer) -> dict[str, Any]:
    return {
        "m09_e1_artifact_status": layer.m09_e1_artifact_status.value,
        "m09_e1_consumed_rc08a_pinned_version_ref": layer.m09_e1_consumed_rc08a_pinned_version_ref,
        "m09_e1_pinned_version_ref": layer.m09_e1_pinned_version_ref,
        "m09_risk_axis_ref": layer.m09_risk_axis_ref,
        "m09_sentiment_axis_ref": layer.m09_sentiment_axis_ref,
        "m09_style_evidence_ref": layer.m09_style_evidence_ref,
        "m09_trend_axis_ref": layer.m09_trend_axis_ref,
        "prior_formal_leader_stock_id": layer.prior_formal_leader_stock_id,
        "prior_formal_zhongjun_stock_ids": sorted(set(layer.prior_formal_zhongjun_stock_ids)),
        "prior_leader_anchor_state": layer.prior_leader_anchor_state.value,
        "prior_zhongjun_anchor_state": layer.prior_zhongjun_anchor_state.value,
        "rc08a_artifact_status": layer.rc08a_artifact_status.value,
        "rc08a_pinned_version_ref": layer.rc08a_pinned_version_ref,
        "supplementary_m03_refs": sorted(set(layer.supplementary_m03_refs)),
    }


def _serialize_proposal(p: RoleCandidateProposal) -> dict[str, Any]:
    return {
        "evidence_refs": sorted(set(p.evidence_refs)),
        "is_formal_role_ruling": p.is_formal_role_ruling,
        "mainline_id": p.mainline_id,
        "proposal_id": p.proposal_id,
        "proposal_kind": p.proposal_kind.value,
        "rationale_code": p.rationale_code,
        "requires_ap_r6_authorization": p.requires_ap_r6_authorization,
        "stock_id": p.stock_id,
        "target_role_type": p.target_role_type.value,
        "trading_advice_generated": p.trading_advice_generated,
    }


def _serialize_e2_research_layer(layer: E2ResearchJudgmentLayer) -> dict[str, Any]:
    ls = layer.leader_four_state_study
    zs = layer.zhongjun_continuity_study
    mm = layer.multi_mainline_isolation_audit
    return {
        "leader_four_state_study": {
            "bound_to_m09_sentiment_axis": ls.bound_to_m09_sentiment_axis,
            "invalidation_evidence_refs": sorted(set(ls.invalidation_evidence_refs)),
            "leader_four_state": ls.leader_four_state.value if ls.leader_four_state is not None else None,
            "prior_leader_stock_id": ls.prior_leader_stock_id,
            "reason_codes": sorted(set(ls.reason_codes)),
            "replacement_candidate_stock_ids": sorted(set(ls.replacement_candidate_stock_ids)),
            "single_role_anchor_state": ls.single_role_anchor_state.value,
            "study_status": ls.study_status.value,
        },
        "multi_mainline_isolation_audit": {
            "bound_mainline_id": mm.bound_mainline_id,
            "cross_mainline_role_inference_applied": mm.cross_mainline_role_inference_applied,
            "pool_eligibility_mutated": mm.pool_eligibility_mutated,
        },
        "role_candidate_proposals": [
            _serialize_proposal(p)
            for p in sorted(
                layer.role_candidate_proposals,
                key=lambda p: (
                    p.proposal_kind.value,
                    p.target_role_type.value,
                    p.stock_id,
                    p.proposal_id,
                ),
            )
        ],
        "zhongjun_continuity_study": {
            "continuity_state": zs.continuity_state.value if zs.continuity_state is not None else None,
            "dual_role_stock_ids": sorted(set(zs.dual_role_stock_ids)),
            "evidence_refs": sorted(set(zs.evidence_refs)),
            "high_amount_members_not_zhongjun_verified": zs.high_amount_members_not_zhongjun_verified,
            "prior_zhongjun_stock_ids": sorted(set(zs.prior_zhongjun_stock_ids)),
            "reason_codes": sorted(set(zs.reason_codes)),
            "single_role_anchor_state": zs.single_role_anchor_state.value,
            "study_status": zs.study_status.value,
            "zero_limit_up_exempt_observed": zs.zero_limit_up_exempt_observed,
        },
    }


def build_digest_preimage(
    artifact: PreCycleRoleFactsResult | PostCycleRoleStudyResult,
) -> dict[str, Any]:
    """Build exact M10-DIGEST-v1 preimage dict (26 keys for E1, 30 keys for E2).

    Explicitly excludes: content_digest, publish_eligibility, run_id.
    """

    comp_list = [
        _serialize_component_status(c)
        for c in sorted(artifact.component_statuses, key=lambda c: c.component.value)
    ]
    diag_list = [
        _serialize_diagnostic(d)
        for d in sorted(artifact.diagnostics, key=_diag_sort_key)
    ]
    if isinstance(artifact, PreCycleRoleFactsResult):
        return {
            "artifact_status": artifact.artifact_status.value,
            "channel_a_facts": (
                _serialize_channel_a(artifact.channel_a_facts)
                if artifact.channel_a_facts is not None
                else None
            ),
            "channel_b_isolated_candidates": (
                _serialize_channel_b(artifact.channel_b_isolated_candidates)
                if artifact.channel_b_isolated_candidates is not None
                else None
            ),
            "component_statuses": comp_list,
            "cutoff_at": to_utc_micro_iso(artifact.cutoff_at),
            "diagnostics": diag_list,
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "entry_kind": artifact.entry_kind.value,
            "formal_cmd_triggered": artifact.formal_cmd_triggered,
            "has_coexisting_not_evaluable": artifact.has_coexisting_not_evaluable,
            "is_formal_role_ruling": artifact.is_formal_role_ruling,
            "live_admission_status": artifact.live_admission_status.value,
            "live_snapshot_version": artifact.live_snapshot_version,
            "m03_pinned_version_refs": sorted(set(artifact.m03_pinned_version_refs)),
            "m09_cycle_dependency": artifact.m09_cycle_dependency.value,
            "mainline_id": artifact.mainline_id,
            "open_rule_disclosures": sorted(set(artifact.open_rule_disclosures)),
            "read_semantics": artifact.read_semantics,
            "role_adjudication_performed": artifact.role_adjudication_performed,
            "role_snapshot_version": artifact.role_snapshot_version,
            "rule_version": artifact.rule_version,
            "scope_version": artifact.scope_version,
            "study_version": artifact.study_version,
            "trade_date": artifact.trade_date.isoformat(),
            "trading_advice_generated": artifact.trading_advice_generated,
        }
    return {
        "artifact_status": artifact.artifact_status.value,
        "backwrite_to_m09": artifact.backwrite_to_m09,
        "component_statuses": comp_list,
        "cutoff_at": to_utc_micro_iso(artifact.cutoff_at),
        "diagnostics": diag_list,
        "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
        "digest_schema_version": artifact.digest_schema_version,
        "entry_kind": artifact.entry_kind.value,
        "factual_evidence_layer": (
            _serialize_e2_factual_layer(artifact.factual_evidence_layer)
            if artifact.factual_evidence_layer is not None
            else None
        ),
        "formal_cmd_triggered": artifact.formal_cmd_triggered,
        "has_coexisting_not_evaluable": artifact.has_coexisting_not_evaluable,
        "is_formal_role_ruling": artifact.is_formal_role_ruling,
        "isolated_unconfirmed_candidates_view": (
            _serialize_channel_b(artifact.isolated_unconfirmed_candidates_view)
            if artifact.isolated_unconfirmed_candidates_view is not None
            else None
        ),
        "live_admission_status": artifact.live_admission_status.value,
        "live_snapshot_version": artifact.live_snapshot_version,
        "m03_pinned_version_refs": sorted(set(artifact.m03_pinned_version_refs)),
        "m09_cycle_dependency": artifact.m09_cycle_dependency.value,
        "m09_e1_consumed_rc08a_pinned_version_ref": artifact.m09_e1_consumed_rc08a_pinned_version_ref,
        "m09_e1_pinned_version_ref": artifact.m09_e1_pinned_version_ref,
        "mainline_id": artifact.mainline_id,
        "open_rule_disclosures": sorted(set(artifact.open_rule_disclosures)),
        "rc08a_pinned_version_ref": artifact.rc08a_pinned_version_ref,
        "read_semantics": artifact.read_semantics,
        "research_judgment_layer": (
            _serialize_e2_research_layer(artifact.research_judgment_layer)
            if artifact.research_judgment_layer is not None
            else None
        ),
        "rule_version": artifact.rule_version,
        "s_leg_invoked": artifact.s_leg_invoked,
        "scope_version": artifact.scope_version,
        "study_version": artifact.study_version,
        "trade_date": artifact.trade_date.isoformat(),
        "trading_advice_generated": artifact.trading_advice_generated,
    }


def serialize_digest_preimage(
    artifact: PreCycleRoleFactsResult | PostCycleRoleStudyResult,
) -> bytes:
    return _canonical_json(build_digest_preimage(artifact)).encode("utf-8")


def compute_content_digest(
    artifact: PreCycleRoleFactsResult | PostCycleRoleStudyResult,
) -> str:
    return hashlib.sha256(serialize_digest_preimage(artifact)).hexdigest()


# ---------------------------------------------------------------------------
# Pure Seven Hard Invariants Guard (Contract §2.4 & C6)
# ---------------------------------------------------------------------------


def check_m10_invariants(
    artifact: PreCycleRoleFactsResult | PostCycleRoleStudyResult,
) -> tuple[Diagnostic, ...]:
    """Validate all 7 hard invariants on any non-None E1 or E2 artifact.

    Zero silent correction: any violation emits M10_INVARIANT_VIOLATION.
    """

    violations: list[Diagnostic] = []

    def fail(field: str, msg: str) -> None:
        violations.append(
            Diagnostic(
                code=M10_INVARIANT_VIOLATION,
                field=field,
                key=(artifact.mainline_id,),
                message=msg,
            )
        )

    # Invariant 1: Research layer zero formal ruling & zero trading advice
    if artifact.is_formal_role_ruling is not False:
        fail("is_formal_role_ruling", "M10 artifact must have is_formal_role_ruling=False")
    if artifact.formal_cmd_triggered is not False:
        fail("formal_cmd_triggered", "M10 artifact must have formal_cmd_triggered=False")
    if artifact.trading_advice_generated is not False:
        fail("trading_advice_generated", "M10 artifact must have trading_advice_generated=False")

    # Invariant 7: CURRENT_READ, aware cutoff_at, and status/eligibility consistency
    if artifact.read_semantics != READ_SEMANTICS_PHASE1A:
        fail("read_semantics", f"Phase 1A read_semantics must be CURRENT_READ, got {artifact.read_semantics!r}")
    if not is_valid_aware_datetime(artifact.cutoff_at):
        fail("cutoff_at", "cutoff_at must be a timezone-aware datetime with non-None utcoffset")
    if not isinstance(artifact.artifact_status, ArtifactStatus):
        fail("artifact_status", f"artifact_status must be ArtifactStatus, got {artifact.artifact_status!r}")
    if (
        not isinstance(artifact.digest_publish_eligibility, PublishEligibility)
        or artifact.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED
    ):
        fail(
            "digest_publish_eligibility",
            f"digest_publish_eligibility must be PUBLISHABLE/PUBLISHABLE_WITH_LIMITS/WITHHELD, got {artifact.digest_publish_eligibility!r}",
        )
    if not isinstance(artifact.has_coexisting_not_evaluable, bool):
        fail("has_coexisting_not_evaluable", "has_coexisting_not_evaluable must be bool")
    elif isinstance(artifact.artifact_status, ArtifactStatus) and isinstance(artifact.digest_publish_eligibility, PublishEligibility):
        if (
            artifact.artifact_status is ArtifactStatus.COMPLETE
            and artifact.digest_publish_eligibility is not PublishEligibility.PUBLISHABLE
        ):
            fail("digest_publish_eligibility", "COMPLETE artifact must have digest_publish_eligibility=PUBLISHABLE")
        elif (
            artifact.artifact_status is ArtifactStatus.PARTIAL
            and artifact.digest_publish_eligibility is not PublishEligibility.PUBLISHABLE_WITH_LIMITS
        ):
            fail("digest_publish_eligibility", "PARTIAL artifact must have digest_publish_eligibility=PUBLISHABLE_WITH_LIMITS")
        elif artifact.artifact_status is ArtifactStatus.UNKNOWN:
            if artifact.digest_publish_eligibility is PublishEligibility.PUBLISHABLE:
                fail("digest_publish_eligibility", "UNKNOWN artifact must NEVER have digest_publish_eligibility=PUBLISHABLE")
            elif (
                artifact.has_coexisting_not_evaluable is True
                and artifact.digest_publish_eligibility is not PublishEligibility.WITHHELD
            ):
                fail(
                    "digest_publish_eligibility",
                    "UNKNOWN with coexisting NOT_EVALUABLE must cap digest_publish_eligibility to WITHHELD",
                )
        elif (
            artifact.artifact_status in (ArtifactStatus.NOT_EVALUABLE, ArtifactStatus.BLOCKED, ArtifactStatus.FAILED)
            and artifact.digest_publish_eligibility is not PublishEligibility.WITHHELD
        ):
            fail(
                "digest_publish_eligibility",
                f"{artifact.artifact_status.value} artifact must have digest_publish_eligibility=WITHHELD",
            )

    if isinstance(artifact, PreCycleRoleFactsResult):
        # Invariant 2 (E1): One-way anti-loop & T-1 prior anchor boundary
        if artifact.entry_kind is not M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS:
            fail("entry_kind", "E1 artifact entry_kind must be E1_PRE_CYCLE_ROLE_FACTS")
        if artifact.m09_cycle_dependency is not M09CycleDependency.NONE:
            fail("m09_cycle_dependency", "E1 m09_cycle_dependency must be NONE")
        if artifact.role_adjudication_performed is not False:
            fail("role_adjudication_performed", "E1 role_adjudication_performed must be False")

        # Invariant 3 (E1 Channel B isolation)
        cand_ids: set[str] = set()
        if artifact.channel_b_isolated_candidates is not None:
            cb = artifact.channel_b_isolated_candidates
            if cb.not_formal_role_anchor is not True:
                fail("channel_b_isolated_candidates", "Channel B not_formal_role_anchor must be True")
            if cb.formal_authority is not FormalAuthorityLevel.NONE:
                fail("channel_b_isolated_candidates", "Channel B formal_authority must be NONE")
            if cb.auto_confirm_on_effective_date is not False:
                fail("channel_b_isolated_candidates", "Channel B auto_confirm_on_effective_date must be False")
            for item in cb.candidates:
                cand_ids.add(item.candidate_id)
                if item.not_formal_role_anchor is not True:
                    fail("channel_b_isolated_candidates", f"Candidate {item.candidate_id} not_formal_role_anchor must be True")
                if item.formal_authority is not FormalAuthorityLevel.NONE:
                    fail("channel_b_isolated_candidates", f"Candidate {item.candidate_id} formal_authority must be NONE")
                if item.auto_confirm_on_effective_date is not False:
                    fail("channel_b_isolated_candidates", f"Candidate {item.candidate_id} auto_confirm_on_effective_date must be False")

        if artifact.channel_a_facts is not None:
            ch_a = artifact.channel_a_facts
            anchors = ch_a.prior_formal_role_anchors
            perf = ch_a.anchor_t_day_performance_facts
            zj_part = perf.zhongjun_evidence_partition
            chal = ch_a.t_day_challenge_facts
            hs = chal.height_surpass_facts

            # Invariant 2 (E1 T-1 boundary)
            if anchors.snapshot_as_of_basis != PRIOR_ANCHOR_BASIS_T_MINUS_1:
                fail("prior_formal_role_anchors", "snapshot_as_of_basis must be T_MINUS_1_PRIOR_ANCHOR")
            if anchors.same_day_t_cmd_excluded is not True:
                fail("prior_formal_role_anchors", "same_day_t_cmd_excluded must be True")

            # Invariant 3 (Candidate isolation against Channel A)
            anchor_record_ids: set[str] = set()
            if anchors.formal_leader is not None:
                anchor_record_ids.add(anchors.formal_leader.role_record_id)
            for zr in anchors.formal_zhongjuns:
                anchor_record_ids.add(zr.role_record_id)
            if cand_ids & anchor_record_ids:
                fail("prior_formal_role_anchors", "Channel B candidate leaked into Channel A formal anchors")

            # Invariant 4 (AP-R13 single formal leader uniqueness)
            if anchors.ap_r13_single_leader_verified is not True:
                fail("prior_formal_role_anchors", "ap_r13_single_leader_verified must be True")
            if anchors.leader_anchor_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT:
                if anchors.formal_leader is None:
                    fail("prior_formal_role_anchors", "FORMAL_ANCHOR_PRESENT requires non-None formal_leader")
                elif anchors.formal_leader.role_type is not FormalRoleType.FORMAL_LEADER:
                    fail("prior_formal_role_anchors", "formal_leader.role_type must be FORMAL_LEADER")
                elif anchors.formal_leader.multi_mainline_scope_isolated is not True:
                    fail("prior_formal_role_anchors", "formal_leader.multi_mainline_scope_isolated must be True")
            else:
                if anchors.formal_leader is not None:
                    fail("prior_formal_role_anchors", "Non-PRESENT leader_anchor_state must have formal_leader=None")

            # Invariant 5 (E1 zhongjun independence, 3-layer partition & height surpass)
            if anchors.zhongjun_anchor_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT:
                if len(anchors.formal_zhongjuns) < 1:
                    fail("prior_formal_role_anchors", "FORMAL_ANCHOR_PRESENT zhongjun requires >= 1 formal_zhongjuns")
                for zr in anchors.formal_zhongjuns:
                    if zr.role_type is not FormalRoleType.FORMAL_ZHONGJUN:
                        fail("prior_formal_role_anchors", "formal_zhongjuns entry must have role_type=FORMAL_ZHONGJUN")
                    if zr.multi_mainline_scope_isolated is not True:
                        fail("prior_formal_role_anchors", "formal_zhongjuns entry must have multi_mainline_scope_isolated=True")
            else:
                if len(anchors.formal_zhongjuns) != 0:
                    fail("prior_formal_role_anchors", "Non-PRESENT zhongjun_anchor_state must have empty formal_zhongjuns")

            if zj_part.high_amount_not_zhongjun_identity is not True:
                fail("zhongjun_evidence_partition", "high_amount_not_zhongjun_identity must be True")
            if zj_part.broad_member_decline_owner != BROAD_MEMBER_DECLINE_OWNER:
                fail("zhongjun_evidence_partition", "broad_member_decline_owner must be M01/M09")
            if perf.is_role_reconfirmation is not False:
                fail("anchor_t_day_performance_facts", "is_role_reconfirmation must be False")
            if perf.formal_leader_perf is not None and perf.formal_leader_perf.is_role_reconfirmation is not False:
                fail("formal_leader_perf", "StockObjectivePerfFact.is_role_reconfirmation must be False")
            for sp in zj_part.formal_zhongjun_anchor_perf + zj_part.high_amount_members_perf + chal.member_strength_and_turnover_observations:
                if sp.is_role_reconfirmation is not False:
                    fail("stock_objective_perf", f"{sp.stock_id} is_role_reconfirmation must be False")
            if chal.auto_leader_reelection_performed is not False:
                fail("t_day_challenge_facts", "auto_leader_reelection_performed must be False")

            if anchors.leader_anchor_state is PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR:
                if hs.evaluation_state is not FactSectionState.NOT_APPLICABLE:
                    fail("height_surpass_facts", "LEGALLY_NO_FORMAL_ANCHOR must set height_surpass_facts to NOT_APPLICABLE")
                if hs.prior_leader_round_peak_streak is not None:
                    fail("height_surpass_facts", "LEGALLY_NO_FORMAL_ANCHOR must have prior_leader_round_peak_streak=None (never 0)")
            elif anchors.leader_anchor_state is PriorRoleAnchorState.IDENTITY_UNKNOWN:
                if hs.evaluation_state is FactSectionState.NOT_APPLICABLE:
                    fail("height_surpass_facts", "IDENTITY_UNKNOWN must NEVER set height_surpass_facts to NOT_APPLICABLE")

            for sf in hs.surpass_facts:
                if sf.strictly_surpassed != (sf.challenger_streak > sf.prior_leader_round_peak_streak):
                    fail("height_surpass_facts", f"{sf.stock_id} strictly_surpassed violates strict-greater rule")
                if sf.is_formal_replacement is not False:
                    fail("height_surpass_facts", f"{sf.stock_id} is_formal_replacement must be False")

    else:
        # E2 PostCycleRoleStudyResult invariants
        if artifact.entry_kind is not M10EntryKind.E2_POST_CYCLE_ROLE_STUDY:
            fail("entry_kind", "E2 artifact entry_kind must be E2_POST_CYCLE_ROLE_STUDY")
        if artifact.m09_cycle_dependency is not M09CycleDependency.PINNED_E1_READ_ONLY:
            fail("m09_cycle_dependency", "E2 m09_cycle_dependency must be PINNED_E1_READ_ONLY")
        if artifact.backwrite_to_m09 is not False:
            fail("backwrite_to_m09", "E2 backwrite_to_m09 must be False")
        if artifact.s_leg_invoked is not False:
            fail("s_leg_invoked", "E2 s_leg_invoked must be False in Phase 1A")

        # Invariant 3 (E2 Channel B pass-through isolation)
        if artifact.isolated_unconfirmed_candidates_view is not None:
            cb = artifact.isolated_unconfirmed_candidates_view
            if cb.not_formal_role_anchor is not True:
                fail("isolated_unconfirmed_candidates_view", "isolated_unconfirmed_candidates_view not_formal_role_anchor must be True")
            if cb.formal_authority is not FormalAuthorityLevel.NONE:
                fail("isolated_unconfirmed_candidates_view", "isolated_unconfirmed_candidates_view formal_authority must be NONE")
            if cb.auto_confirm_on_effective_date is not False:
                fail("isolated_unconfirmed_candidates_view", "isolated_unconfirmed_candidates_view auto_confirm_on_effective_date must be False")
            for item in cb.candidates:
                if item.not_formal_role_anchor is not True or item.formal_authority is not FormalAuthorityLevel.NONE or item.auto_confirm_on_effective_date is not False:
                    fail("isolated_unconfirmed_candidates_view", f"Isolated candidate {item.candidate_id} violates isolation constants")

        # Invariant 2 (E2 causal version chain)
        if artifact.factual_evidence_layer is not None:
            fel = artifact.factual_evidence_layer
            if (
                not is_non_empty_str(fel.m09_e1_consumed_rc08a_pinned_version_ref)
                or fel.m09_e1_consumed_rc08a_pinned_version_ref != fel.rc08a_pinned_version_ref
                or fel.rc08a_pinned_version_ref != artifact.rc08a_pinned_version_ref
            ):
                fail(
                    "factual_evidence_layer",
                    "E2 causal version chain mismatch: m09_e1_consumed_rc08a_pinned_version_ref must equal rc08a_pinned_version_ref",
                )

        # Invariants 1, 5, 6 (E2 research judgment layer)
        if artifact.research_judgment_layer is not None:
            rjl = artifact.research_judgment_layer
            if artifact.factual_evidence_layer is None:
                fail("research_judgment_layer", "research_judgment_layer requires non-None factual_evidence_layer")
            else:
                fel = artifact.factual_evidence_layer
                if rjl.leader_four_state_study.single_role_anchor_state is not fel.prior_leader_anchor_state:
                    fail("leader_four_state_study", "single_role_anchor_state must match factual prior_leader_anchor_state")
                if rjl.zhongjun_continuity_study.single_role_anchor_state is not fel.prior_zhongjun_anchor_state:
                    fail("zhongjun_continuity_study", "single_role_anchor_state must match factual prior_zhongjun_anchor_state")

            if rjl.leader_four_state_study.bound_to_m09_sentiment_axis is not False:
                fail("leader_four_state_study", "bound_to_m09_sentiment_axis must be False (Owner R-c10)")
            if (
                rjl.leader_four_state_study.leader_four_state
                is LeaderFourState.INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY
                and rjl.leader_four_state_study.study_status is not ArtifactStatus.UNKNOWN
            ):
                fail("leader_four_state_study", "S4 (INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY) requires study_status=UNKNOWN")
            if rjl.zhongjun_continuity_study.high_amount_members_not_zhongjun_verified is not True:
                fail("zhongjun_continuity_study", "high_amount_members_not_zhongjun_verified must be True")
            mm = rjl.multi_mainline_isolation_audit
            if mm.bound_mainline_id != artifact.mainline_id:
                fail("multi_mainline_isolation_audit", "bound_mainline_id must match artifact.mainline_id")
            if mm.cross_mainline_role_inference_applied is not False:
                fail("multi_mainline_isolation_audit", "cross_mainline_role_inference_applied must be False")
            if mm.pool_eligibility_mutated is not False:
                fail("multi_mainline_isolation_audit", "pool_eligibility_mutated must be False")

            # Whole-artifact proposal gate & per-proposal invariants
            if artifact.artifact_status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL) and len(rjl.role_candidate_proposals) > 0:
                fail("role_candidate_proposals", "role_candidate_proposals must be empty unless artifact_status in {COMPLETE, PARTIAL}")
            for p in rjl.role_candidate_proposals:
                if p.mainline_id != artifact.mainline_id:
                    fail("role_candidate_proposals", f"Proposal {p.proposal_id} mainline_id {p.mainline_id!r} != {artifact.mainline_id!r}")
                if not is_non_empty_str(p.stock_id):
                    fail("role_candidate_proposals", f"Proposal {p.proposal_id} requires non-blank stock_id")
                if not is_non_empty_str(p.rationale_code):
                    fail("role_candidate_proposals", f"Proposal {p.proposal_id} requires non-blank rationale_code")
                expected_pid = build_proposal_id(
                    study_version=artifact.study_version,
                    proposal_kind=p.proposal_kind,
                    target_role_type=p.target_role_type,
                    stock_id=p.stock_id,
                )
                if p.proposal_id != expected_pid:
                    fail("role_candidate_proposals", f"Proposal ID {p.proposal_id!r} must match deterministic format {expected_pid!r}")
                if p.requires_ap_r6_authorization is not True:
                    fail("role_candidate_proposals", f"Proposal {p.proposal_id} must set requires_ap_r6_authorization=True")
                if p.is_formal_role_ruling is not False:
                    fail("role_candidate_proposals", f"Proposal {p.proposal_id} must set is_formal_role_ruling=False")
                if p.trading_advice_generated is not False:
                    fail("role_candidate_proposals", f"Proposal {p.proposal_id} must set trading_advice_generated=False")
                if len(p.evidence_refs) < 1 or any(not is_non_empty_str(ref) for ref in p.evidence_refs):
                    fail("role_candidate_proposals", f"Proposal {p.proposal_id} requires >= 1 non-blank evidence_refs")
                if (
                    p.proposal_kind is RoleCandidateProposalKind.FIRST_TIME_LEADER_CANDIDATE
                    and rjl.leader_four_state_study.single_role_anchor_state is not PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
                ):
                    fail(
                        "role_candidate_proposals",
                        "FIRST_TIME_LEADER_CANDIDATE is only permitted when leader_anchor_state==LEGALLY_NO_FORMAL_ANCHOR",
                    )

    return _dedup_and_sort_diagnostics(violations)


# ---------------------------------------------------------------------------
# Pure State-Machine Merge Functions (Exhaustive Tables A.2, A.3, A.4)
# ---------------------------------------------------------------------------


def merge_e1_observation_state(
    f_perf: FactSectionState,
    f_chal: FactSectionState,
    *,
    perf_coexisting_ne: bool = False,
    chal_coexisting_ne: bool = False,
) -> tuple[ArtifactStatus, bool]:
    """25-cell F_perf x F_chal -> (F_obs ArtifactStatus, has_coexisting_not_evaluable).

    Exact implementation of Design Appendix A.2 sub-table.
    NOT_APPLICABLE acts as identity element (COMPLETE severity).
    """

    def _eff(s: FactSectionState) -> ArtifactStatus:
        if s is FactSectionState.NOT_APPLICABLE:
            return ArtifactStatus.COMPLETE
        return ArtifactStatus(s.value)

    eff_p = _eff(f_perf)
    eff_c = _eff(f_chal)
    merged = max_artifact_status(eff_p, eff_c)
    if merged is ArtifactStatus.BLOCKED:
        return ArtifactStatus.BLOCKED, False
    if merged is ArtifactStatus.UNKNOWN:
        coexisting = (
            perf_coexisting_ne
            or chal_coexisting_ne
            or eff_p is ArtifactStatus.NOT_EVALUABLE
            or eff_c is ArtifactStatus.NOT_EVALUABLE
        )
        return ArtifactStatus.UNKNOWN, coexisting
    if merged is ArtifactStatus.NOT_EVALUABLE:
        return ArtifactStatus.NOT_EVALUABLE, True
    if merged is ArtifactStatus.PARTIAL:
        return ArtifactStatus.PARTIAL, False
    return ArtifactStatus.COMPLETE, False


def resolve_e1_artifact_state(
    *,
    p_anchor: PriorAnchorAggregateState,
    f_obs_status: ArtifactStatus,
    f_obs_coexisting_ne: bool,
    candidate_channel_status: CandidateChannelStatus,
    invariants_passed: bool,
) -> tuple[ArtifactStatus, bool, PublishEligibility]:
    """48-cell P_anchor (4) x F_obs (6) x I_guard (2) + CB1/CB2 Channel B cap.

    Exact implementation of Design Appendix A.2 table.
    """

    if not invariants_passed:
        return ArtifactStatus.FAILED, False, PublishEligibility.WITHHELD
    if p_anchor is PriorAnchorAggregateState.PA4_CONFLICT_OR_BLOCKED:
        return ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD
    if f_obs_status is ArtifactStatus.BLOCKED:
        return ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD
    if p_anchor is PriorAnchorAggregateState.PA3_IDENTITY_UNKNOWN:
        coexisting = f_obs_coexisting_ne or (f_obs_status is ArtifactStatus.NOT_EVALUABLE)
        pub = (
            PublishEligibility.WITHHELD
            if coexisting
            else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        )
        return ArtifactStatus.UNKNOWN, coexisting, pub
    # PA1_PRESENT or PA2_LEGALLY_NO_ANCHOR
    if f_obs_status is ArtifactStatus.UNKNOWN:
        pub = (
            PublishEligibility.WITHHELD
            if f_obs_coexisting_ne
            else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        )
        return ArtifactStatus.UNKNOWN, f_obs_coexisting_ne, pub
    if f_obs_status is ArtifactStatus.NOT_EVALUABLE:
        return ArtifactStatus.NOT_EVALUABLE, True, PublishEligibility.WITHHELD
    if f_obs_status is ArtifactStatus.PARTIAL:
        return ArtifactStatus.PARTIAL, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    # f_obs_status is COMPLETE
    if candidate_channel_status is CandidateChannelStatus.COMPLETE:
        return ArtifactStatus.COMPLETE, False, PublishEligibility.PUBLISHABLE
    # CB2: PARTIAL or UNKNOWN Channel B caps COMPLETE -> PARTIAL
    return ArtifactStatus.PARTIAL, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS


def _cap_e1_state_for_m03_limits(
    state: tuple[ArtifactStatus, bool, PublishEligibility],
    *,
    m03_publishable_with_limits: bool,
) -> tuple[ArtifactStatus, bool, PublishEligibility]:
    """Propagate a bound M03 PUBLISHABLE_WITH_LIMITS ceiling to the whole E1 artifact.

    M03 Contract section 3.4 makes COMPLETE plus the mandatory Phase 1A
    deferred gaps PUBLISHABLE_WITH_LIMITS.  That limitation may not be
    laundered into a COMPLETE / PUBLISHABLE M10 artifact.  Only the
    otherwise-COMPLETE state is capped, to PARTIAL /
    PUBLISHABLE_WITH_LIMITS; every heavier state (and its coexisting-NE
    flag and eligibility, including WITHHELD) is returned unchanged.
    The M03 view itself is never rewritten: its deferred slot is carried
    in StockObjectivePerfFact and its diagnostics in the artifact.
    """

    if m03_publishable_with_limits and state[0] is ArtifactStatus.COMPLETE:
        return ArtifactStatus.PARTIAL, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    return state


def resolve_e2_b2_binding_state(
    *,
    u_08a: str,
    u_m09: str,
    rc08a_u4_coexisting_ne: bool = False,
    m09_u4_coexisting_ne: bool = False,
) -> tuple[str, ArtifactStatus | None, bool, PublishEligibility | None]:
    """36-cell U_08a (U1..U6) x U_M09E1 (U1..U6) admission table (Design Appendix A.3).

    Returns (group_id, short_circuit_status_or_None, has_coexisting_ne, digest_pub_or_None).
    Only G13 (U6 x U6) returns short_circuit_status=None to enter Stage B3.
    """

    valid_u = {"U1", "U2", "U3", "U4", "U5", "U6"}
    if u_08a not in valid_u or u_m09 not in valid_u:
        raise ValueError(f"Invalid U-state pair: ({u_08a!r}, {u_m09!r})")

    # G1, G2 (11 cells) -> FAILED / WITHHELD
    if u_08a == "U1":
        return "G1", ArtifactStatus.FAILED, False, PublishEligibility.WITHHELD
    if u_m09 == "U1":
        return "G2", ArtifactStatus.FAILED, False, PublishEligibility.WITHHELD

    # G3..G6 (16 cells) -> BLOCKED / WITHHELD
    if u_08a == "U2":
        return "G3", ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD
    if u_08a == "U3":
        return "G4", ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD
    if u_m09 == "U2":
        return "G5", ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD
    if u_m09 == "U3":
        return "G6", ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD

    # G7..G10 (5 cells) -> UNKNOWN
    if u_08a == "U4" and u_m09 in ("U4", "U6"):
        coexisting = rc08a_u4_coexisting_ne or (u_m09 == "U4" and m09_u4_coexisting_ne)
        pub = PublishEligibility.WITHHELD if coexisting else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        return "G7", ArtifactStatus.UNKNOWN, coexisting, pub
    if u_08a == "U6" and u_m09 == "U4":
        coexisting = m09_u4_coexisting_ne
        pub = PublishEligibility.WITHHELD if coexisting else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        return "G8", ArtifactStatus.UNKNOWN, coexisting, pub
    if u_08a == "U4" and u_m09 == "U5":
        return "G9", ArtifactStatus.UNKNOWN, True, PublishEligibility.WITHHELD
    if u_08a == "U5" and u_m09 == "U4":
        return "G10", ArtifactStatus.UNKNOWN, True, PublishEligibility.WITHHELD

    # G11, G12 (3 cells) -> NOT_EVALUABLE / WITHHELD
    if u_08a == "U5" and u_m09 in ("U5", "U6"):
        return "G11", ArtifactStatus.NOT_EVALUABLE, True, PublishEligibility.WITHHELD
    if u_08a == "U6" and u_m09 == "U5":
        return "G12", ArtifactStatus.NOT_EVALUABLE, True, PublishEligibility.WITHHELD

    # G13 (1 cell: U6 x U6) -> enter Stage B3
    return "G13", None, False, None


def resolve_e2_b3_study_state(
    *,
    l_res: ArtifactStatus,
    z_res: ArtifactStatus,
    upstream_both_complete: bool,
    invariants_passed: bool,
) -> tuple[ArtifactStatus, bool, PublishEligibility]:
    """32-cell L_res (4) x Z_res (4) x I_guard (2) study merge (Design Appendix A.4)."""

    allowed = {
        ArtifactStatus.COMPLETE,
        ArtifactStatus.PARTIAL,
        ArtifactStatus.NOT_EVALUABLE,
        ArtifactStatus.UNKNOWN,
    }
    if l_res not in allowed or z_res not in allowed:
        raise ValueError(f"Invalid B3 study sub-states: ({l_res!r}, {z_res!r})")

    if not invariants_passed:
        return ArtifactStatus.FAILED, False, PublishEligibility.WITHHELD

    if ArtifactStatus.UNKNOWN in (l_res, z_res):
        coexisting_ne = ArtifactStatus.NOT_EVALUABLE in (l_res, z_res)
        pub = (
            PublishEligibility.WITHHELD
            if coexisting_ne
            else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        )
        return ArtifactStatus.UNKNOWN, coexisting_ne, pub

    if ArtifactStatus.NOT_EVALUABLE in (l_res, z_res):
        return ArtifactStatus.NOT_EVALUABLE, True, PublishEligibility.WITHHELD

    if l_res is ArtifactStatus.COMPLETE and z_res is ArtifactStatus.COMPLETE:
        if upstream_both_complete:
            return ArtifactStatus.COMPLETE, False, PublishEligibility.PUBLISHABLE
        return ArtifactStatus.PARTIAL, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS

    return ArtifactStatus.PARTIAL, False, PublishEligibility.PUBLISHABLE_WITH_LIMITS


# ---------------------------------------------------------------------------
# C1: Request Guard & Forbidden Input Interception
# ---------------------------------------------------------------------------


def _contains_marker(text: str, markers: tuple[str, ...]) -> str | None:
    lowered = text.lower()
    for m in markers:
        if m in lowered:
            return m
    return None


def _scan_forbidden_inputs(
    request: PreCycleRoleFactsRequest | PostCycleRoleStudyRequest,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []
    is_e1 = isinstance(request, PreCycleRoleFactsRequest)
    markers = (
        FORBIDDEN_COMMON_INPUT_MARKERS + FORBIDDEN_E1_ONLY_INPUT_MARKERS
        if is_e1
        else FORBIDDEN_COMMON_INPUT_MARKERS
    )

    fields_to_scan: list[tuple[str, str]] = [
        ("purpose", request.purpose if isinstance(request.purpose, str) else ""),
        ("rule_version", request.rule_version if isinstance(request.rule_version, str) else ""),
        ("live_snapshot_version", request.live_snapshot_version if isinstance(request.live_snapshot_version, str) else ""),
    ]
    if is_e1:
        fields_to_scan.append(
            ("role_snapshot_version", request.role_snapshot_version if isinstance(request.role_snapshot_version, str) else "")
        )
        for b in request.m03_stock_bindings:
            fields_to_scan.append(("m03_stock_bindings", b.m03_pinned_version_ref))
    else:
        fields_to_scan.append(
            ("rc08a_pinned_version_ref", request.rc08a_pinned_version_ref if isinstance(request.rc08a_pinned_version_ref, str) else "")
        )
        fields_to_scan.append(
            ("m09_e1_pinned_version_ref", request.m09_e1_pinned_version_ref if isinstance(request.m09_e1_pinned_version_ref, str) else "")
        )
        for b in request.supplementary_m03_bindings:
            fields_to_scan.append(("supplementary_m03_bindings", b.m03_pinned_version_ref))

    for fname, val in fields_to_scan:
        hit = _contains_marker(val, markers)
        if hit is not None:
            diags.append(
                Diagnostic(
                    code=M10_FORBIDDEN_INPUT_DETECTED,
                    field=fname,
                    key=(hit,),
                    message=f"Forbidden input marker {hit!r} detected in {fname}.",
                )
            )

    for k, v in request.extra_inputs:
        k_str = str(k)
        v_str = str(v)
        hit = _contains_marker(k_str, markers) or _contains_marker(v_str, markers)
        if hit is not None:
            diags.append(
                Diagnostic(
                    code=M10_FORBIDDEN_INPUT_DETECTED,
                    field="extra_inputs",
                    key=(k_str, hit),
                    message=f"Forbidden input payload {k_str!r} ({hit!r}) rejected by C1.",
                )
            )
    return diags


def _validate_request_p1(
    request: PreCycleRoleFactsRequest | PostCycleRoleStudyRequest,
) -> list[Diagnostic]:
    diags: list[Diagnostic] = []

    if not is_valid_aware_datetime(request.cutoff_at):
        diags.append(
            Diagnostic(
                code=M10_INVALID_CUTOFF,
                field="cutoff_at",
                message="request.cutoff_at must be a timezone-aware datetime with non-None utcoffset.",
            )
        )

    if request.read_semantics != READ_SEMANTICS_PHASE1A:
        diags.append(
            Diagnostic(
                code=M10_INVALID_REQUEST_CONTEXT,
                field="read_semantics",
                message=f"Phase 1A requires read_semantics='CURRENT_READ', got {request.read_semantics!r}.",
            )
        )

    required_strings: list[tuple[str, object]] = [
        ("run_id", request.run_id),
        ("purpose", request.purpose),
        ("target_mainline_id", request.target_mainline_id),
        ("rule_version", request.rule_version),
    ]
    for fname, fval in required_strings:
        if not is_non_empty_str(fval):
            diags.append(
                Diagnostic(
                    code=M10_INVALID_REQUEST_CONTEXT,
                    field=fname,
                    message=f"Required field {fname!r} must be a non-empty string.",
                )
            )

    version_fields: list[tuple[str, object]] = [
        ("live_snapshot_version", request.live_snapshot_version),
    ]
    if isinstance(request, PreCycleRoleFactsRequest):
        version_fields.append(("role_snapshot_version", request.role_snapshot_version))
        bindings = request.m03_stock_bindings
        bindings_field = "m03_stock_bindings"
    else:
        version_fields.append(("rc08a_pinned_version_ref", request.rc08a_pinned_version_ref))
        version_fields.append(("m09_e1_pinned_version_ref", request.m09_e1_pinned_version_ref))
        bindings = request.supplementary_m03_bindings
        bindings_field = "supplementary_m03_bindings"

    for fname, fval in version_fields:
        if is_forbidden_implicit_version(fval):
            diags.append(
                Diagnostic(
                    code=M10_INVALID_REQUEST_CONTEXT,
                    field=fname,
                    message=f"Explicit pinned version required for {fname!r}; empty or implicit latest forbidden.",
                )
            )

    if request.study_version is not None:
        if is_forbidden_implicit_version(request.study_version):
            diags.append(
                Diagnostic(
                    code=M10_INVALID_REQUEST_CONTEXT,
                    field="study_version",
                    message="Explicit study_version must be non-empty and not implicit latest.",
                )
            )

    seen_stocks: set[str] = set()
    for b in bindings:
        if not is_non_empty_str(b.stock_id) or is_forbidden_implicit_version(b.m03_pinned_version_ref):
            diags.append(
                Diagnostic(
                    code=M10_INVALID_REQUEST_CONTEXT,
                    field=bindings_field,
                    key=(b.stock_id,),
                    message="M03 stock binding requires non-empty stock_id and explicit pinned_version_ref.",
                )
            )
        elif b.stock_id in seen_stocks:
            diags.append(
                Diagnostic(
                    code=M10_INVALID_REQUEST_CONTEXT,
                    field=bindings_field,
                    key=(b.stock_id,),
                    message=f"Duplicate M03 stock binding for {b.stock_id!r}.",
                )
            )
        else:
            seen_stocks.add(b.stock_id)

    diags.extend(_scan_forbidden_inputs(request))

    if request.exchange != SSE_AUTHORIZED_EXCHANGE:
        diags.append(
            Diagnostic(
                code=M10_CALENDAR_EXCHANGE_BLOCKED,
                field="exchange",
                key=(request.exchange,),
                message=f"Only SSE calendar exchange is authorized in Phase 1A, got {request.exchange!r}.",
            )
        )

    return diags


# ---------------------------------------------------------------------------
# C2: Shared Pre-Admission (P2 -> P5)
# ---------------------------------------------------------------------------


class _AdmissionOutcome:
    __slots__ = (
        "kind",
        "artifact_status",
        "scope_version",
        "member_stock_ids",
        "diagnostics",
    )

    def __init__(
        self,
        *,
        kind: str,  # "PRE_FAILED" | "PRE_BLOCKED" | "EARLY_ARTIFACT" | "PASS"
        artifact_status: ArtifactStatus,
        scope_version: str | None = None,
        member_stock_ids: tuple[str, ...] = (),
        diagnostics: Sequence[Diagnostic] = (),
    ) -> None:
        self.kind = kind
        self.artifact_status = artifact_status
        self.scope_version = scope_version
        self.member_stock_ids = member_stock_ids
        self.diagnostics = tuple(diagnostics)


def _run_shared_admission(
    request: PreCycleRoleFactsRequest | PostCycleRoleStudyRequest,
    *,
    m01_port: M10M01FactReadPort,
    m12_history_port: M10M12FormalHistoryReadPort,
) -> _AdmissionOutcome:
    # P2: Pre-admission read technical failures (Contract §3.1 P2 literal priority over P3).
    # Both read_calendar and read_pinned_live_snapshot are checked for P2 FAILED before P3
    # returns BLOCKED / UNKNOWN / NOT_EVALUABLE on calendar state.
    # (Contract tension registered: Contract §3.1 P2 > P3 literal priority vs Design §3.1 step 2
    # / Contract §3.1 P3(3b) parenthetical "(仅开市日进入)" which is preserved at P3b below.)
    try:
        cal = m01_port.read_calendar(
            exchange=request.exchange,
            trade_date=request.trade_date,
            purpose=request.purpose,
        )
    except Exception as exc:
        return _AdmissionOutcome(
            kind="PRE_FAILED",
            artifact_status=ArtifactStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code=M10_CALENDAR_READ_FAILED,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message=f"read_calendar raised {type(exc).__name__}: {exc}",
                ),
            ),
        )

    if cal is None or cal.read_status is ArtifactStatus.FAILED:
        extra = cal.diagnostics if cal is not None else ()
        return _AdmissionOutcome(
            kind="PRE_FAILED",
            artifact_status=ArtifactStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code=M10_CALENDAR_READ_FAILED,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message="read_calendar returned FAILED.",
                ),
                *extra,
            ),
        )

    try:
        live = m12_history_port.read_pinned_live_snapshot(
            live_snapshot_version=request.live_snapshot_version,
            trade_date=request.trade_date,
            purpose=request.purpose,
        )
    except Exception as exc:
        return _AdmissionOutcome(
            kind="PRE_FAILED",
            artifact_status=ArtifactStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code=M10_LIVE_SNAPSHOT_READ_FAILED,
                    field="live_snapshot",
                    key=(request.live_snapshot_version,),
                    message=f"read_pinned_live_snapshot raised {type(exc).__name__}: {exc}",
                ),
            ),
        )

    if live is None or live.read_status is ArtifactStatus.FAILED:
        extra = live.diagnostics if live is not None else ()
        return _AdmissionOutcome(
            kind="PRE_FAILED",
            artifact_status=ArtifactStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code=M10_LIVE_SNAPSHOT_READ_FAILED,
                    field="live_snapshot",
                    key=(request.live_snapshot_version,),
                    message="read_pinned_live_snapshot returned FAILED.",
                ),
                *extra,
            ),
        )

    # P3a: Calendar checks (strictly before P3b live_snapshot BLOCKED/mismatch checks)
    if (
        cal.read_status is ArtifactStatus.BLOCKED
        or cal.read_status not in (ArtifactStatus.COMPLETE, ArtifactStatus.UNKNOWN)
        or cal.exchange != SSE_AUTHORIZED_EXCHANGE
        or cal.trade_date != request.trade_date
        or cal.read_semantics != READ_SEMANTICS_PHASE1A
    ):
        return _AdmissionOutcome(
            kind="PRE_BLOCKED",
            artifact_status=ArtifactStatus.BLOCKED,
            diagnostics=(
                Diagnostic(
                    code=M10_CALENDAR_EXCHANGE_BLOCKED,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message="Calendar read blocked or echoed mismatched exchange/trade_date/read_semantics.",
                ),
                *cal.diagnostics,
            ),
        )

    if cal.read_status is ArtifactStatus.UNKNOWN or cal.is_open is None:
        return _AdmissionOutcome(
            kind="EARLY_ARTIFACT",
            artifact_status=ArtifactStatus.UNKNOWN,
            diagnostics=(
                Diagnostic(
                    code=M10_CALENDAR_UNKNOWN,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message="Calendar open state is UNKNOWN.",
                ),
                *cal.diagnostics,
            ),
        )

    if cal.is_open is False:
        return _AdmissionOutcome(
            kind="EARLY_ARTIFACT",
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            diagnostics=(
                Diagnostic(
                    code=M10_MARKET_CLOSED,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message="Requested trade_date is a verified non-trading day.",
                ),
                *cal.diagnostics,
            ),
        )

    # P3b: Live snapshot blocked / echo / cutoff order checks (entered only on open trading day)
    req_utc = request.cutoff_at.astimezone(timezone.utc)
    if live.cutoff_at is not None:
        if not is_valid_aware_datetime(live.cutoff_at):
            return _AdmissionOutcome(
                kind="PRE_BLOCKED",
                artifact_status=ArtifactStatus.BLOCKED,
                diagnostics=(
                    Diagnostic(
                        code=M10_INVALID_CUTOFF,
                        field="live_snapshot.cutoff_at",
                        key=(request.live_snapshot_version,),
                        message="live_snapshot.cutoff_at must be timezone-aware.",
                    ),
                    *live.diagnostics,
                ),
            )
        if live.cutoff_at.astimezone(timezone.utc) > req_utc:
            return _AdmissionOutcome(
                kind="PRE_BLOCKED",
                artifact_status=ArtifactStatus.BLOCKED,
                diagnostics=(
                    Diagnostic(
                        code=M10_CUTOFF_ORDER_VIOLATION,
                        field="live_snapshot.cutoff_at",
                        key=(request.live_snapshot_version,),
                        message="live_snapshot.cutoff_at exceeds request.cutoff_at in UTC.",
                    ),
                    *live.diagnostics,
                ),
            )

    if (
        live.read_status is ArtifactStatus.BLOCKED
        or live.read_status not in (
            ArtifactStatus.COMPLETE,
            ArtifactStatus.PARTIAL,
            ArtifactStatus.UNKNOWN,
        )
        or live.read_semantics != READ_SEMANTICS_PHASE1A
        or (
            live.live_snapshot_version is not None
            and live.live_snapshot_version != request.live_snapshot_version
        )
        or (
            live.trade_date is not None
            and live.trade_date != request.trade_date
        )
        or (
            live.read_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            and (
                live.live_snapshot_version is None
                or live.trade_date is None
                or live.cutoff_at is None
            )
        )
    ):
        return _AdmissionOutcome(
            kind="PRE_BLOCKED",
            artifact_status=ArtifactStatus.BLOCKED,
            diagnostics=(
                Diagnostic(
                    code=M10_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="live_snapshot",
                    key=(request.live_snapshot_version,),
                    message="Pinned live snapshot is BLOCKED or mismatched on version/trade_date/read_semantics/cutoff.",
                ),
                *live.diagnostics,
            ),
        )

    # P3c: UNKNOWN snapshot and COMPLETE verified empty snapshot BEFORE target lookup
    if live.read_status is ArtifactStatus.UNKNOWN:
        return _AdmissionOutcome(
            kind="EARLY_ARTIFACT",
            artifact_status=ArtifactStatus.UNKNOWN,
            diagnostics=(
                Diagnostic(
                    code=M10_LIVE_OR_SCOPE_UNKNOWN,
                    field="live_snapshot",
                    key=(request.live_snapshot_version,),
                    message="Pinned live snapshot is UNKNOWN; never misclassified as empty or non-live.",
                ),
                *live.diagnostics,
            ),
        )

    if live.read_status is ArtifactStatus.COMPLETE and live.live_entries == ():
        return _AdmissionOutcome(
            kind="EARLY_ARTIFACT",
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            diagnostics=(
                Diagnostic(
                    code=M10_ZERO_LIVE_DAY,
                    field="live_snapshot",
                    key=(request.live_snapshot_version, request.trade_date.isoformat()),
                    message="Verified zero-live trading day (COMPLETE empty live_entries).",
                ),
                *live.diagnostics,
            ),
        )

    # P4: Trusted COMPLETE/PARTIAL snapshot AP-R7 target & Scope check
    matches = [e for e in live.live_entries if e.mainline_id == request.target_mainline_id]
    if len(matches) != 1:
        if live.read_status is ArtifactStatus.PARTIAL and len(matches) == 0:
            target_cov_unknown = (
                live.live_entries == ()
                or any(
                    (
                        getattr(ci, "coverage_state", None) == "UNKNOWN"
                        and getattr(getattr(ci, "object_key", None), "parts", ())
                        == (request.target_mainline_id,)
                    )
                    or (
                        isinstance(ci, dict)
                        and ci.get("coverage_state") == "UNKNOWN"
                        and tuple((ci.get("object_key") or {}).get("components") or ())
                        == (request.target_mainline_id,)
                    )
                    for ci in live.coverage_items
                )
            )
            if target_cov_unknown:
                return _AdmissionOutcome(
                    kind="EARLY_ARTIFACT",
                    artifact_status=ArtifactStatus.UNKNOWN,
                    diagnostics=(
                        Diagnostic(
                            code=M10_LIVE_OR_SCOPE_UNKNOWN,
                            field="live_snapshot",
                            key=(request.target_mainline_id,),
                            message="Target mainline coverage is UNKNOWN in PARTIAL live snapshot.",
                        ),
                        *live.diagnostics,
                    ),
                )
        return _AdmissionOutcome(
            kind="PRE_BLOCKED",
            artifact_status=ArtifactStatus.BLOCKED,
            diagnostics=(
                Diagnostic(
                    code=M10_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="target_mainline_id",
                    key=(request.target_mainline_id,),
                    message="Target mainline is absent or duplicated in verified non-empty live snapshot.",
                ),
                *live.diagnostics,
            ),
        )
    entry: LiveScopeEntryView = matches[0]
    if (
        entry.is_live_existing is not True
        or is_forbidden_implicit_version(entry.scope_version)
    ):
        return _AdmissionOutcome(
            kind="PRE_BLOCKED",
            artifact_status=ArtifactStatus.BLOCKED,
            diagnostics=(
                Diagnostic(
                    code=M10_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="target_mainline_id",
                    key=(request.target_mainline_id,),
                    message="Target mainline is not LIVE_EXISTING or lacks a valid pinned scope_version (AP-R7).",
                ),
                *live.diagnostics,
            ),
        )
    assert entry.scope_version is not None

    has_scope_unknown_diag = any(d.code in _SCOPE_UNKNOWN_DIAG_CODES for d in live.diagnostics)
    if (
        entry.member_stock_ids is None
        or has_scope_unknown_diag
        or any(not is_non_empty_str(sid) for sid in entry.member_stock_ids)
    ):
        return _AdmissionOutcome(
            kind="EARLY_ARTIFACT",
            artifact_status=ArtifactStatus.UNKNOWN,
            scope_version=entry.scope_version,
            diagnostics=(
                Diagnostic(
                    code=M10_LIVE_OR_SCOPE_UNKNOWN,
                    field="scope_members",
                    key=(request.target_mainline_id, entry.scope_version),
                    message="Target mainline Scope member resolution is unverifiable (UNKNOWN).",
                ),
                *live.diagnostics,
            ),
        )

    if len(entry.member_stock_ids) == 0:
        return _AdmissionOutcome(
            kind="EARLY_ARTIFACT",
            artifact_status=ArtifactStatus.NOT_EVALUABLE,
            scope_version=entry.scope_version,
            diagnostics=(
                Diagnostic(
                    code=M10_EMPTY_VERIFIED_SCOPE,
                    field="scope_members",
                    key=(request.target_mainline_id, entry.scope_version),
                    message="Target LIVE_EXISTING mainline has a verified empty 0-member Scope.",
                ),
                *live.diagnostics,
            ),
        )

    # P5: Pass
    dedup_members = tuple(sorted(set(entry.member_stock_ids)))
    return _AdmissionOutcome(
        kind="PASS",
        artifact_status=ArtifactStatus.COMPLETE,
        scope_version=entry.scope_version,
        member_stock_ids=dedup_members,
        diagnostics=live.diagnostics,
    )


# ---------------------------------------------------------------------------
# C6: Finalize Artifact (Invariants + Digest + Append-Only M12 RW Handover)
# ---------------------------------------------------------------------------


def _finalize_and_handover_e1(
    draft: PreCycleRoleFactsResult,
    *,
    request: PreCycleRoleFactsRequest,
    handover_port: M10M12HandoverPort | None,
) -> M10PreCycleRunOutput:
    invariant_diags = check_m10_invariants(draft)
    if invariant_diags:
        merged_diags = _dedup_and_sort_diagnostics((*draft.diagnostics, *invariant_diags))
        comp_map = {c.component: c for c in draft.component_statuses}
        comp_map[M10StageId.INVARIANT_AND_HANDOVER] = ComponentStatusRecord(
            M10StageId.INVARIANT_AND_HANDOVER,
            ArtifactStatus.FAILED,
            M10_INVARIANT_VIOLATION,
        )
        failed_artifact = replace(
            draft,
            channel_a_facts=None,
            channel_b_isolated_candidates=None,
            artifact_status=ArtifactStatus.FAILED,
            has_coexisting_not_evaluable=False,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            component_statuses=tuple(
                comp_map[k] for k in sorted(comp_map, key=lambda c: c.value)
            ),
            diagnostics=merged_diags,
        )
        # Re-normalize non-violating guard fields? NO — zero silent correction!
        # Compute digest if cutoff_at is aware, else empty string on invalid cutoff.
        digest = compute_content_digest(failed_artifact) if is_valid_aware_datetime(failed_artifact.cutoff_at) else ""
        failed_artifact = replace(failed_artifact, content_digest=digest)
        return M10PreCycleRunOutput(
            artifact=failed_artifact,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=invariant_diags,
        )

    # Compute deterministic content_digest before persistence
    sorted_diags = _dedup_and_sort_diagnostics(draft.diagnostics)
    sorted_comps = tuple(sorted(draft.component_statuses, key=lambda c: c.component.value))
    sorted_m03 = tuple(sorted(set(draft.m03_pinned_version_refs)))
    sorted_open = tuple(sorted(set(draft.open_rule_disclosures)))
    clean = replace(
        draft,
        m03_pinned_version_refs=sorted_m03,
        component_statuses=sorted_comps,
        open_rule_disclosures=sorted_open,
        diagnostics=sorted_diags,
    )
    digest = compute_content_digest(clean)
    ready = replace(clean, content_digest=digest)

    # Stage C: 3-state handover
    if not request.persist_to_m12:
        outer_pub = (
            PublishEligibility.WITHHELD
            if ready.digest_publish_eligibility is PublishEligibility.WITHHELD
            else PublishEligibility.NOT_PUBLISHED
        )
        final_art = replace(ready, publish_eligibility=outer_pub)
        return M10PreCycleRunOutput(
            artifact=final_art,
            job_status=final_art.artifact_status,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=outer_pub,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    # persist_to_m12 == True: must satisfy all 3 success conditions
    if handover_port is None:
        fail_diag = Diagnostic(
            code=M10_M12_SAVE_FAILED,
            field="handover_port",
            key=(ready.study_version,),
            message="persist_to_m12=True but no M10M12HandoverPort was provided.",
        )
        final_art = replace(ready, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return M10PreCycleRunOutput(
            artifact=final_art,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=(fail_diag,),
        )

    try:
        receipt = handover_port.save_pre_cycle_role_facts(
            ready,
            run_id=request.run_id,
            cutoff_at=request.cutoff_at,
        )
    except Exception as exc:
        fail_diag = Diagnostic(
            code=M10_M12_SAVE_FAILED,
            field="handover_port",
            key=(ready.study_version,),
            message=f"save_pre_cycle_role_facts raised {type(exc).__name__}: {exc}",
        )
        final_art = replace(ready, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return M10PreCycleRunOutput(
            artifact=final_art,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=(fail_diag,),
        )

    ok, err_diag = _validate_handover_receipt(receipt, expected_digest=ready.content_digest, study_version=ready.study_version)
    if ok:
        assert receipt is not None
        final_art = replace(ready, publish_eligibility=ready.digest_publish_eligibility)
        return M10PreCycleRunOutput(
            artifact=final_art,
            job_status=final_art.artifact_status,
            save_status=SaveStatus.SAVED,
            publish_eligibility=ready.digest_publish_eligibility,
            pinned_version_ref=receipt.pinned_version_ref,
            handover_diagnostics=(),
        )

    final_art = replace(ready, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
    return M10PreCycleRunOutput(
        artifact=final_art,
        job_status=ArtifactStatus.FAILED,
        save_status=SaveStatus.SAVE_FAILED,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        pinned_version_ref=None,
        handover_diagnostics=(err_diag,) if err_diag is not None else (),
    )


def _finalize_and_handover_e2(
    draft: PostCycleRoleStudyResult,
    *,
    request: PostCycleRoleStudyRequest,
    handover_port: M10M12HandoverPort | None,
) -> M10PostCycleRunOutput:
    invariant_diags = check_m10_invariants(draft)
    if invariant_diags:
        merged_diags = _dedup_and_sort_diagnostics((*draft.diagnostics, *invariant_diags))
        comp_map = {c.component: c for c in draft.component_statuses}
        comp_map[M10StageId.INVARIANT_AND_HANDOVER] = ComponentStatusRecord(
            M10StageId.INVARIANT_AND_HANDOVER,
            ArtifactStatus.FAILED,
            M10_INVARIANT_VIOLATION,
        )
        failed_artifact = replace(
            draft,
            factual_evidence_layer=None,
            research_judgment_layer=None,
            isolated_unconfirmed_candidates_view=None,
            artifact_status=ArtifactStatus.FAILED,
            has_coexisting_not_evaluable=False,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            component_statuses=tuple(
                comp_map[k] for k in sorted(comp_map, key=lambda c: c.value)
            ),
            diagnostics=merged_diags,
        )
        digest = compute_content_digest(failed_artifact) if is_valid_aware_datetime(failed_artifact.cutoff_at) else ""
        failed_artifact = replace(failed_artifact, content_digest=digest)
        return M10PostCycleRunOutput(
            artifact=failed_artifact,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=invariant_diags,
        )

    sorted_diags = _dedup_and_sort_diagnostics(draft.diagnostics)
    sorted_comps = tuple(sorted(draft.component_statuses, key=lambda c: c.component.value))
    sorted_m03 = tuple(sorted(set(draft.m03_pinned_version_refs)))
    sorted_open = tuple(sorted(set(draft.open_rule_disclosures)))
    clean = replace(
        draft,
        m03_pinned_version_refs=sorted_m03,
        component_statuses=sorted_comps,
        open_rule_disclosures=sorted_open,
        diagnostics=sorted_diags,
    )
    digest = compute_content_digest(clean)
    ready = replace(clean, content_digest=digest)

    if not request.persist_to_m12:
        outer_pub = (
            PublishEligibility.WITHHELD
            if ready.digest_publish_eligibility is PublishEligibility.WITHHELD
            else PublishEligibility.NOT_PUBLISHED
        )
        final_art = replace(ready, publish_eligibility=outer_pub)
        return M10PostCycleRunOutput(
            artifact=final_art,
            job_status=final_art.artifact_status,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=outer_pub,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    if handover_port is None:
        fail_diag = Diagnostic(
            code=M10_M12_SAVE_FAILED,
            field="handover_port",
            key=(ready.study_version,),
            message="persist_to_m12=True but no M10M12HandoverPort was provided.",
        )
        final_art = replace(ready, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return M10PostCycleRunOutput(
            artifact=final_art,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=(fail_diag,),
        )

    try:
        receipt = handover_port.save_post_cycle_role_study(
            ready,
            run_id=request.run_id,
            cutoff_at=request.cutoff_at,
        )
    except Exception as exc:
        fail_diag = Diagnostic(
            code=M10_M12_SAVE_FAILED,
            field="handover_port",
            key=(ready.study_version,),
            message=f"save_post_cycle_role_study raised {type(exc).__name__}: {exc}",
        )
        final_art = replace(ready, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        return M10PostCycleRunOutput(
            artifact=final_art,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.SAVE_FAILED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
            pinned_version_ref=None,
            handover_diagnostics=(fail_diag,),
        )

    ok, err_diag = _validate_handover_receipt(receipt, expected_digest=ready.content_digest, study_version=ready.study_version)
    if ok:
        assert receipt is not None
        final_art = replace(ready, publish_eligibility=ready.digest_publish_eligibility)
        return M10PostCycleRunOutput(
            artifact=final_art,
            job_status=final_art.artifact_status,
            save_status=SaveStatus.SAVED,
            publish_eligibility=ready.digest_publish_eligibility,
            pinned_version_ref=receipt.pinned_version_ref,
            handover_diagnostics=(),
        )

    final_art = replace(ready, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
    return M10PostCycleRunOutput(
        artifact=final_art,
        job_status=ArtifactStatus.FAILED,
        save_status=SaveStatus.SAVE_FAILED,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        pinned_version_ref=None,
        handover_diagnostics=(err_diag,) if err_diag is not None else (),
    )


def _validate_handover_receipt(
    receipt: M10HandoverReceipt | None,
    *,
    expected_digest: str,
    study_version: str,
) -> tuple[bool, Diagnostic | None]:
    if receipt is None:
        return False, Diagnostic(
            code=M10_M12_SAVE_FAILED,
            field="handover_receipt",
            key=(study_version,),
            message="Handover port returned None.",
        )
    if receipt.error_code == M10_STUDY_VERSION_CONFLICT:
        return False, Diagnostic(
            code=M10_STUDY_VERSION_CONFLICT,
            field="study_version",
            key=(study_version,),
            message="M12 rejected save due to study_version content_digest conflict.",
        )
    if receipt.save_status is not SaveStatus.SAVED:
        return False, Diagnostic(
            code=M10_M12_SAVE_FAILED,
            field="save_status",
            key=(study_version,),
            message=f"M12 save returned non-SAVED status: {receipt.save_status!r}.",
        )
    if not is_non_empty_str(receipt.pinned_version_ref):
        return False, Diagnostic(
            code=M10_M12_SAVE_FAILED,
            field="pinned_version_ref",
            key=(study_version,),
            message="M12 save returned empty or blank pinned_version_ref.",
        )
    if receipt.echoed_content_digest != expected_digest:
        return False, Diagnostic(
            code=M10_PINNED_VERSION_MISMATCH,
            field="echoed_content_digest",
            key=(study_version,),
            message="M12 save echoed_content_digest does not match artifact content_digest.",
        )
    return True, None


# ---------------------------------------------------------------------------
# Entrypoint E1 (RC-08a): Pre-Cycle Role Facts Preparation (C1->C2->C3->C4->C6)
# ---------------------------------------------------------------------------


def _build_e1_early_artifact(
    *,
    request: PreCycleRoleFactsRequest,
    study_version: str,
    scope_version: str | None,
    live_admission_status: ArtifactStatus,
    artifact_status: ArtifactStatus,
    has_coexisting_ne: bool,
    digest_pub: PublishEligibility,
    stage_statuses: tuple[ComponentStatusRecord, ...],
    diagnostics: Sequence[Diagnostic],
    open_disclosures: Sequence[str] = (),
    m03_refs: Sequence[str] = (),
) -> PreCycleRoleFactsResult:
    return PreCycleRoleFactsResult(
        entry_kind=M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS,
        study_version=study_version,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        run_id=request.run_id,
        rule_version=request.rule_version,
        read_semantics=READ_SEMANTICS_PHASE1A,
        mainline_id=request.target_mainline_id,
        live_snapshot_version=request.live_snapshot_version,
        scope_version=scope_version,
        role_snapshot_version=request.role_snapshot_version,
        m03_pinned_version_refs=tuple(sorted(set(m03_refs))),
        live_admission_status=live_admission_status,
        channel_a_facts=None,
        channel_b_isolated_candidates=None,
        m09_cycle_dependency=M09CycleDependency.NONE,
        role_adjudication_performed=False,
        is_formal_role_ruling=False,
        formal_cmd_triggered=False,
        trading_advice_generated=False,
        artifact_status=artifact_status,
        has_coexisting_not_evaluable=has_coexisting_ne,
        digest_publish_eligibility=digest_pub,
        publish_eligibility=digest_pub,
        component_statuses=stage_statuses,
        open_rule_disclosures=tuple(sorted(set(open_disclosures))),
        diagnostics=_dedup_and_sort_diagnostics(diagnostics),
        content_digest="",
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )


def _merge_fact_states(states: Sequence[FactSectionState]) -> tuple[FactSectionState, bool]:
    """Merge non-empty FactSectionState values with NOT_APPLICABLE as identity; track UNKNOWN+NE."""

    non_na = [s for s in states if s is not FactSectionState.NOT_APPLICABLE]
    if not non_na:
        return FactSectionState.NOT_APPLICABLE, False
    worst = max(non_na, key=lambda s: FACT_SEVERITY[s])
    coexisting_ne = (
        worst is FactSectionState.UNKNOWN
        and FactSectionState.NOT_EVALUABLE in non_na
    )
    return worst, coexisting_ne


def _fact_state_from_artifact_status(s: ArtifactStatus) -> FactSectionState:
    if s is ArtifactStatus.BLOCKED:
        return FactSectionState.BLOCKED
    if s is ArtifactStatus.UNKNOWN:
        return FactSectionState.UNKNOWN
    if s is ArtifactStatus.NOT_EVALUABLE:
        return FactSectionState.NOT_EVALUABLE
    if s is ArtifactStatus.PARTIAL:
        return FactSectionState.PARTIAL
    return FactSectionState.COMPLETE


def run_pre_cycle_role_facts(
    request: PreCycleRoleFactsRequest,
    *,
    m01_port: M10M01FactReadPort,
    m12_history_port: M10M12FormalHistoryReadPort,
    m12_artifact_port: M10M12UpstreamArtifactReadPort,
    handover_port: M10M12HandoverPort | None = None,
) -> M10PreCycleRunOutput:
    """Public Entrypoint E1 (RC-08a): Pre-cycle role fact preparation (100% deterministic M-leg)."""

    try:
        # C1 / P1: Request guard (zero upstream calls)
        p1_diags = _validate_request_p1(request)
        if p1_diags:
            return M10PreCycleRunOutput(
                artifact=None,
                job_status=ArtifactStatus.BLOCKED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
                handover_diagnostics=_dedup_and_sort_diagnostics(p1_diags),
            )

        # C2 / P2->P5: Calendar & AP-R7 Live/Scope admission
        adm = _run_shared_admission(
            request,
            m01_port=m01_port,
            m12_history_port=m12_history_port,
        )
        if adm.kind == "PRE_FAILED":
            return M10PreCycleRunOutput(
                artifact=None,
                job_status=ArtifactStatus.FAILED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
                handover_diagnostics=_dedup_and_sort_diagnostics(adm.diagnostics),
            )
        if adm.kind == "PRE_BLOCKED":
            return M10PreCycleRunOutput(
                artifact=None,
                job_status=ArtifactStatus.BLOCKED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
                handover_diagnostics=_dedup_and_sort_diagnostics(adm.diagnostics),
            )

        study_version = derive_default_study_version(request)
        if adm.kind == "EARLY_ARTIFACT":
            reason_code = adm.diagnostics[0].code if adm.diagnostics else None
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=adm.scope_version,
                live_admission_status=adm.artifact_status,
                artifact_status=adm.artifact_status,
                has_coexisting_ne=(adm.artifact_status is ArtifactStatus.NOT_EVALUABLE),
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, adm.artifact_status, reason_code),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=adm.diagnostics,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        assert adm.scope_version is not None
        scope_version = adm.scope_version
        scope_members = adm.member_stock_ids
        scope_member_set = set(scope_members)
        diags: list[Diagnostic] = list(adm.diagnostics)
        open_disclosures: list[str] = []
        req_utc = request.cutoff_at.astimezone(timezone.utc)

        # C3 Step 3a: Read T-1 prior formal role snapshot + Category 4 isolated candidates
        try:
            role_snap = m12_history_port.read_pinned_prior_role_snapshot(
                role_snapshot_version=request.role_snapshot_version,
                mainline_id=request.target_mainline_id,
                trade_date=request.trade_date,
                purpose=request.purpose,
            )
        except Exception as exc:
            diags.append(
                Diagnostic(
                    code=M10_PRIOR_ROLE_READ_FAILED,
                    field="role_snapshot",
                    key=(request.role_snapshot_version,),
                    message=f"read_pinned_prior_role_snapshot raised {type(exc).__name__}: {exc}",
                )
            )
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.FAILED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.FAILED, M10_PRIOR_ROLE_READ_FAILED),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        if role_snap is None or role_snap.read_status is ArtifactStatus.FAILED:
            if role_snap is not None:
                diags.extend(role_snap.diagnostics)
            diags.append(
                Diagnostic(
                    code=M10_PRIOR_ROLE_READ_FAILED,
                    field="role_snapshot",
                    key=(request.role_snapshot_version,),
                    message="read_pinned_prior_role_snapshot returned FAILED.",
                )
            )
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.FAILED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.FAILED, M10_PRIOR_ROLE_READ_FAILED),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        diags.extend(role_snap.diagnostics)
        boundary_reason = _validate_prior_role_snapshot_boundary(
            role_snap, request=request, req_utc=req_utc, diags=diags
        )
        if boundary_reason is not None:
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.BLOCKED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.BLOCKED, boundary_reason),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        # Parse effective CMD records (AP-R6 dual-timestamp & AP-R13 single-leader check)
        extract_diags: list[Diagnostic] = []
        eff_leaders, eff_zhongjuns, role_conflict_code = _extract_effective_prior_anchors(
            role_snap,
            mainline_id=request.target_mainline_id,
            scope_member_set=scope_member_set,
            diags=extract_diags,
        )
        if role_conflict_code is not None:
            diags.extend(extract_diags)
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.BLOCKED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.BLOCKED, role_conflict_code),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        # Single-role independent anchor states:
        # When role_snap.read_status is UNKNOWN, NEVER accept snapshot-carried PRESENT/LEGALLY
        # states or anchor records as verified (Design §6.2 E1-P3, Contract §3.2(1)2);
        # force IDENTITY_UNKNOWN so the artifact is capped at UNKNOWN (or worse) and never COMPLETE.
        if role_snap.read_status is ArtifactStatus.UNKNOWN:
            leader_state = PriorRoleAnchorState.IDENTITY_UNKNOWN
            zhongjun_state = PriorRoleAnchorState.IDENTITY_UNKNOWN
            eff_leaders = []
            eff_zhongjuns = []
        else:
            diags.extend(extract_diags)
            leader_state = role_snap.leader_anchor_state  # validated non-None above
            zhongjun_state = role_snap.zhongjun_anchor_state
            assert leader_state is not None and zhongjun_state is not None

        # Verify state <-> effective record cardinality consistency
        cardinality_err = _verify_anchor_state_cardinality(
            leader_state=leader_state,
            eff_leaders=eff_leaders,
            zhongjun_state=zhongjun_state,
            eff_zhongjuns=eff_zhongjuns,
            mainline_id=request.target_mainline_id,
            diags=diags,
        )
        if cardinality_err is not None:
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.BLOCKED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.BLOCKED, cardinality_err),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        formal_leader: FormalAnchorIdentityRecord | None = eff_leaders[0] if eff_leaders else None
        formal_zhongjuns: tuple[FormalAnchorIdentityRecord, ...] = tuple(
            sorted(eff_zhongjuns, key=lambda r: (r.stock_id, r.role_record_id))
        )

        if leader_state is PriorRoleAnchorState.IDENTITY_UNKNOWN:
            diags.append(
                Diagnostic(
                    code=M10_PRIOR_IDENTITY_UNKNOWN,
                    field="leader_anchor_state",
                    key=(request.target_mainline_id,),
                    message="Prior formal leader identity is UNKNOWN; never coerced to LEGALLY_NO_FORMAL_ANCHOR.",
                )
            )
        if zhongjun_state is PriorRoleAnchorState.IDENTITY_UNKNOWN:
            diags.append(
                Diagnostic(
                    code=M10_PRIOR_IDENTITY_UNKNOWN,
                    field="zhongjun_anchor_state",
                    key=(request.target_mainline_id,),
                    message="Prior formal zhongjun identity is UNKNOWN; never coerced to LEGALLY_NO_FORMAL_ANCHOR.",
                )
            )

        if (
            leader_state is PriorRoleAnchorState.IDENTITY_UNKNOWN
            or zhongjun_state is PriorRoleAnchorState.IDENTITY_UNKNOWN
        ):
            p_anchor = PriorAnchorAggregateState.PA3_IDENTITY_UNKNOWN
        elif (
            leader_state is PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
            and zhongjun_state is PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
        ):
            p_anchor = PriorAnchorAggregateState.PA2_LEGALLY_NO_ANCHOR
        else:
            p_anchor = PriorAnchorAggregateState.PA1_PRESENT

        # Channel B: Category 4 isolated unconfirmed candidates
        cand_items: list[IsolatedCandidateItem] = []
        for c in role_snap.unconfirmed_candidates:
            cand_items.append(
                IsolatedCandidateItem(
                    candidate_id=c.candidate_id,
                    mainline_id=c.mainline_id,
                    target_role_type=c.target_role_type,
                    stock_id=c.stock_id,
                    nominated_on_date=c.nominated_on_date,
                    effective_from=c.effective_from,
                    source_ref=c.source_ref,
                    not_formal_role_anchor=True,
                    formal_authority=FormalAuthorityLevel.NONE,
                    auto_confirm_on_effective_date=False,
                )
            )
        cand_items.sort(key=lambda c: (c.candidate_id, c.stock_id))
        cand_channel_status = (
            role_snap.candidate_channel_status
            if role_snap.candidate_channel_status is not None
            else CandidateChannelStatus.UNKNOWN
        )
        if cand_channel_status is not CandidateChannelStatus.COMPLETE:
            diags.append(
                Diagnostic(
                    code=M10_CANDIDATE_CHANNEL_DEGRADED,
                    field="channel_b_isolated_candidates",
                    key=(request.target_mainline_id, cand_channel_status.value),
                    message=f"Channel B candidate_channel_status is {cand_channel_status.value}.",
                )
            )
        channel_b = IsolatedUnconfirmedCandidatesChannel(
            candidate_channel_status=cand_channel_status,
            candidates=tuple(cand_items),
            not_formal_role_anchor=True,
            formal_authority=FormalAuthorityLevel.NONE,
            auto_confirm_on_effective_date=False,
        )

        # C3 Step 3b: M01 read for (scope_members U prior_formal_anchors) with echo guard
        anchor_stock_ids: set[str] = set()
        if formal_leader is not None:
            anchor_stock_ids.add(formal_leader.stock_id)
        for zr in formal_zhongjuns:
            anchor_stock_ids.add(zr.stock_id)
        requested_stock_ids = tuple(sorted(scope_member_set | anchor_stock_ids))

        try:
            m01_res = m01_port.read_scope_stock_facts(
                trade_date=request.trade_date,
                stock_ids=requested_stock_ids,
                purpose=request.purpose,
            )
        except Exception as exc:
            diags.append(
                Diagnostic(
                    code=M10_M01_FACT_READ_FAILED,
                    field="m01_stock_facts",
                    key=(request.target_mainline_id,),
                    message=f"read_scope_stock_facts raised {type(exc).__name__}: {exc}",
                )
            )
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.FAILED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.FAILED, M10_M01_FACT_READ_FAILED),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        if (
            m01_res is None
            or m01_res.read_status is ArtifactStatus.FAILED
            or any(sf.m01_fact_status is ArtifactStatus.FAILED for sf in m01_res.stock_facts)
        ):
            if m01_res is not None:
                diags.extend(m01_res.diagnostics)
            diags.append(
                Diagnostic(
                    code=M10_M01_FACT_READ_FAILED,
                    field="m01_stock_facts",
                    key=(request.target_mainline_id,),
                    message="M01 read_scope_stock_facts returned FAILED.",
                )
            )
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.FAILED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.FAILED, M10_M01_FACT_READ_FAILED),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        diags.extend(m01_res.diagnostics)
        m01_echo_err = _validate_m01_echo_guard(
            m01_res,
            expected_trade_date=request.trade_date,
            requested_stock_ids=requested_stock_ids,
            diags=diags,
        )
        if m01_echo_err is not None:
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.BLOCKED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.BLOCKED, m01_echo_err),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        m01_by_id: dict[str, M01StockFactView] = {sf.stock_id: sf for sf in m01_res.stock_facts}
        missing_m01_ids = sorted(set(requested_stock_ids) - set(m01_by_id))
        if m01_res.read_status is ArtifactStatus.UNKNOWN or missing_m01_ids:
            diags.append(
                Diagnostic(
                    code=M10_M01_ROWS_MISSING_UNKNOWN,
                    field="m01_stock_facts",
                    key=(request.target_mainline_id, *missing_m01_ids),
                    message="M01 returned UNKNOWN or omitted one or more requested stock_ids.",
                )
            )
        if any(sf.f10_source_status == F10_SOURCE_RETIRED_STATUS for sf in m01_res.stock_facts):
            diags.append(
                Diagnostic(
                    code=M10_F10_SOURCE_RETIRED,
                    field="f10_source_status",
                    key=(request.target_mainline_id,),
                    message="M01 FLOW.F10.NET is SOURCE_RETIRED; preserved as disclosure without failing.",
                )
            )

        # C3 Step 3b (cont.): Read bound M03 pinned stock technical evidence
        m03_views: dict[str, M03StockTechnicalView | None] = {}
        m03_slot_status: dict[str, ArtifactStatus] = {}
        m03_non_sse_flags: dict[str, bool] = {}
        m03_bound_refs: list[str] = []
        m03_read_failed_diag: Diagnostic | None = None
        for binding in sorted(request.m03_stock_bindings, key=lambda b: b.stock_id):
            m03_bound_refs.append(binding.m03_pinned_version_ref)
            try:
                m03_read = m12_artifact_port.read_pinned_m03_stock_result(
                    pinned_version_ref=binding.m03_pinned_version_ref,
                    stock_id=binding.stock_id,
                    purpose=request.purpose,
                )
            except Exception as exc:
                m03_read_failed_diag = Diagnostic(
                    code=M10_M03_READ_FAILED,
                    field="m03_stock_bindings",
                    key=(binding.stock_id, binding.m03_pinned_version_ref),
                    message=f"read_pinned_m03_stock_result raised {type(exc).__name__}: {exc}",
                )
                break
            if (
                m03_read is None
                or m03_read.read_status is ArtifactStatus.FAILED
                or (m03_read.result is not None and m03_read.result.artifact_status is ArtifactStatus.FAILED)
            ):
                if m03_read is not None:
                    diags.extend(m03_read.diagnostics)
                m03_read_failed_diag = Diagnostic(
                    code=M10_M03_READ_FAILED,
                    field="m03_stock_bindings",
                    key=(binding.stock_id, binding.m03_pinned_version_ref),
                    message="Pinned M03 stock result returned FAILED.",
                )
                break

            diags.extend(m03_read.diagnostics)
            st, non_sse, view = _validate_pinned_m03_read(
                m03_read,
                binding=binding,
                expected_trade_date=request.trade_date,
                req_utc=req_utc,
                diags=diags,
            )
            m03_views[binding.stock_id] = view
            m03_slot_status[binding.stock_id] = st
            m03_non_sse_flags[binding.stock_id] = non_sse

        if m03_read_failed_diag is not None:
            diags.append(m03_read_failed_diag)
            draft = _build_e1_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.FAILED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ArtifactStatus.FAILED, M10_M03_READ_FAILED),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
                m03_refs=m03_bound_refs,
            )
            return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

        # Build StockObjectivePerfFact for every requested stock_id
        binding_ref_by_stock = {b.stock_id: b.m03_pinned_version_ref for b in request.m03_stock_bindings}
        perf_facts: dict[str, StockObjectivePerfFact] = {}
        anchor_perf_states: dict[str, FactSectionState] = {}
        member_obs_states: dict[str, FactSectionState] = {}
        high_amount_states: dict[str, FactSectionState] = {}
        df07_blocked_seen = False

        for sid in requested_stock_ids:
            m01_sf = m01_by_id.get(sid)
            m03_view = m03_views.get(sid)
            has_m03_binding = sid in binding_ref_by_stock
            m03_st = m03_slot_status.get(sid, ArtifactStatus.NOT_EVALUABLE)
            m03_non_sse = m03_non_sse_flags.get(sid, False)

            if m01_sf is None:
                fact = StockObjectivePerfFact(
                    stock_id=sid,
                    m01_fact_status=ArtifactStatus.UNKNOWN,
                    close_price=None,
                    pct_chg=None,
                    amount_yuan=None,
                    turnover_rate_pct=None,
                    turnover_rate_f_pct=None,
                    volume_ratio=None,
                    tushare_large_net_yuan=None,
                    f10_source_status=F10_SOURCE_RETIRED_STATUS,
                    df07_limit_status=ArtifactStatus.UNKNOWN,
                    is_limit_up=None,
                    is_limit_down=None,
                    streak_count=None,
                    m03_pinned_version_ref=binding_ref_by_stock.get(sid),
                    m03_tech_status=m03_st,
                    m03_non_sse_blocked=m03_non_sse,
                    rc5_below_ma10=m03_view.rc5_below_ma10 if m03_view is not None else None,
                    m03_deferred_breakout_status=(
                        m03_view.deferred_rc03_3_4_status
                        if m03_view is not None
                        else ArtifactStatus.NOT_EVALUABLE
                    ),
                    is_role_reconfirmation=False,
                )
                perf_facts[sid] = fact
                st_a = FactSectionState.BLOCKED if (has_m03_binding and m03_st is ArtifactStatus.BLOCKED) else FactSectionState.UNKNOWN
                anchor_perf_states[sid] = st_a
                member_obs_states[sid] = st_a
                high_amount_states[sid] = FactSectionState.UNKNOWN
                continue

            diags.extend(m01_sf.diagnostics)
            if m01_sf.df07_limit_status is ArtifactStatus.BLOCKED:
                df07_blocked_seen = True

            # Propagate M01 read-level UNKNOWN/PARTIAL into stock fact & slot states (Contract §3.2(1)3(c))
            m01_row_status = max_artifact_status(m01_sf.m01_fact_status, m01_res.read_status)
            fact = StockObjectivePerfFact(
                stock_id=sid,
                m01_fact_status=m01_row_status,
                close_price=normalize_decimal_str(m01_sf.close_price),
                pct_chg=normalize_decimal_str(m01_sf.pct_chg),
                amount_yuan=normalize_decimal_str(m01_sf.amount_yuan),
                turnover_rate_pct=normalize_decimal_str(m01_sf.turnover_rate_pct),
                turnover_rate_f_pct=normalize_decimal_str(m01_sf.turnover_rate_f_pct),
                volume_ratio=normalize_decimal_str(m01_sf.volume_ratio),
                tushare_large_net_yuan=normalize_decimal_str(m01_sf.tushare_large_net_yuan),
                f10_source_status=m01_sf.f10_source_status,
                df07_limit_status=m01_sf.df07_limit_status,
                is_limit_up=m01_sf.is_limit_up,
                is_limit_down=m01_sf.is_limit_down,
                streak_count=m01_sf.streak_count,
                m03_pinned_version_ref=binding_ref_by_stock.get(sid),
                m03_tech_status=m03_st,
                m03_non_sse_blocked=m03_non_sse,
                rc5_below_ma10=m03_view.rc5_below_ma10 if m03_view is not None else None,
                m03_deferred_breakout_status=(
                    m03_view.deferred_rc03_3_4_status
                    if m03_view is not None
                    else ArtifactStatus.NOT_EVALUABLE
                ),
                is_role_reconfirmation=False,
            )
            perf_facts[sid] = fact

            # Effective M01 A-class state (optional volume_ratio=None degrades COMPLETE->PARTIAL)
            m01_eff = m01_row_status
            if m01_eff is ArtifactStatus.COMPLETE and m01_sf.volume_ratio is None:
                m01_eff = ArtifactStatus.PARTIAL
            high_amount_states[sid] = _fact_state_from_artifact_status(m01_eff)

            # Anchor & member state combines M01 + DF-07 + bound M03
            components_st: list[ArtifactStatus] = [m01_eff, m01_sf.df07_limit_status]
            if has_m03_binding:
                components_st.append(m03_st)
            combined_st = max_artifact_status(*components_st)
            anchor_perf_states[sid] = _fact_state_from_artifact_status(combined_st)
            member_obs_states[sid] = _fact_state_from_artifact_status(combined_st)

        if df07_blocked_seen:
            diags.append(
                Diagnostic(
                    code=M10_M01_DF07_BLOCKED,
                    field="df07_limit_status",
                    key=(request.target_mainline_id,),
                    message="M01 DF-07 true limit/streak facts are BLOCKED; pct_chg proxy is forbidden.",
                )
            )

        # Category 2: Anchor T-day performance & 3-layer Zhongjun partition
        if leader_state is PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR:
            leader_perf_state = FactSectionState.NOT_APPLICABLE
            formal_leader_perf: StockObjectivePerfFact | None = None
        elif leader_state is PriorRoleAnchorState.IDENTITY_UNKNOWN:
            leader_perf_state = FactSectionState.UNKNOWN
            formal_leader_perf = None
        else:
            assert formal_leader is not None
            leader_perf_state = anchor_perf_states[formal_leader.stock_id]
            formal_leader_perf = perf_facts[formal_leader.stock_id]

        formal_zhongjun_ids = {z.stock_id for z in formal_zhongjuns}
        if zhongjun_state is PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR:
            zj_perf_state = FactSectionState.NOT_APPLICABLE
            zj_anchor_perf: tuple[StockObjectivePerfFact, ...] = ()
            zj_coexisting_ne = False
        elif zhongjun_state is PriorRoleAnchorState.IDENTITY_UNKNOWN:
            zj_perf_state = FactSectionState.UNKNOWN
            zj_anchor_perf = ()
            zj_coexisting_ne = False
        else:
            zj_anchor_perf = tuple(
                perf_facts[sid] for sid in sorted(formal_zhongjun_ids)
            )
            zj_perf_state, zj_coexisting_ne = _merge_fact_states(
                [anchor_perf_states[sid] for sid in sorted(formal_zhongjun_ids)]
            )

        # Layer 2: High-amount scope members (strictly current Scope, never out-of-scope anchors,
        # never formal zhongjuns, never formal leader per GV-1; zero invented amount threshold per OPEN-M10-03)
        formal_leader_ids = {formal_leader.stock_id} if formal_leader is not None else set()
        high_amount_ids = tuple(sorted(scope_member_set - formal_zhongjun_ids - formal_leader_ids))
        high_amount_perf = tuple(perf_facts[sid] for sid in high_amount_ids)
        if high_amount_ids:
            high_amount_state, _ = _merge_fact_states(
                [high_amount_states[sid] for sid in high_amount_ids]
            )
        else:
            high_amount_state = FactSectionState.NOT_APPLICABLE

        zj_partition = ZhongjunEvidencePartition(
            formal_zhongjun_perf_state=zj_perf_state,
            formal_zhongjun_anchor_perf=zj_anchor_perf,
            high_amount_members_perf_state=high_amount_state,
            high_amount_members_perf=high_amount_perf,
            high_amount_not_zhongjun_identity=True,
            broad_member_decline_owner=BROAD_MEMBER_DECLINE_OWNER,
        )
        anchor_t_day_perf = AnchorTDayPerformanceFacts(
            leader_perf_state=leader_perf_state,
            formal_leader_perf=formal_leader_perf,
            zhongjun_evidence_partition=zj_partition,
            is_role_reconfirmation=False,
        )

        # Compute F_perf (neutral NOT_APPLICABLE on PA2; merges present anchor sides on PA1)
        if p_anchor is PriorAnchorAggregateState.PA2_LEGALLY_NO_ANCHOR:
            f_perf = FactSectionState.NOT_APPLICABLE
            perf_coexisting_ne = False
        else:
            perf_sides: list[FactSectionState] = []
            if leader_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT:
                perf_sides.append(leader_perf_state)
            if zhongjun_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT:
                perf_sides.append(zj_perf_state)
            f_perf, side_coexisting_ne = _merge_fact_states(perf_sides)
            perf_coexisting_ne = side_coexisting_ne or zj_coexisting_ne

        # Category 3: T-day challenge facts & AP-R14b height surpass
        height_surpass, hs_coexisting_ne = _build_height_surpass_facts(
            mainline_id=request.target_mainline_id,
            leader_state=leader_state,
            formal_leader=formal_leader,
            scope_members=scope_members,
            m01_by_id=m01_by_id,
            m01_read_status=m01_res.read_status,
            diags=diags,
            open_disclosures=open_disclosures,
        )

        # Category 3 member observations exclude formal leader (aligned with GV-1 & height_surpass challengers)
        challenge_member_ids = tuple(sid for sid in scope_members if sid not in formal_leader_ids)
        member_obs = tuple(perf_facts[sid] for sid in challenge_member_ids)
        member_obs_merged, member_coexisting_ne = _merge_fact_states(
            [member_obs_states[sid] for sid in challenge_member_ids]
        )
        f_chal, chal_pair_coexisting_ne = _merge_fact_states(
            [height_surpass.evaluation_state, member_obs_merged]
        )
        chal_coexisting_ne = hs_coexisting_ne or member_coexisting_ne or chal_pair_coexisting_ne

        t_day_challenge = TDayChallengeFacts(
            challenge_section_state=f_chal,
            height_surpass_facts=height_surpass,
            member_strength_and_turnover_observations=member_obs,
            auto_leader_reelection_performed=False,
        )

        # C4: Assemble Channel A + Channel B & resolve 25-cell + 48-cell states
        prior_anchors = PriorFormalRoleAnchors(
            leader_anchor_state=leader_state,
            formal_leader=formal_leader,
            zhongjun_anchor_state=zhongjun_state,
            formal_zhongjuns=formal_zhongjuns,
            anchor_aggregate_state=p_anchor,
            snapshot_as_of_basis=PRIOR_ANCHOR_BASIS_T_MINUS_1,
            same_day_t_cmd_excluded=True,
            ap_r13_single_leader_verified=True,
        )
        channel_a = ChannelAFormalAndObjectiveFacts(
            prior_formal_role_anchors=prior_anchors,
            anchor_t_day_performance_facts=anchor_t_day_perf,
            t_day_challenge_facts=t_day_challenge,
        )

        f_obs_status, f_obs_coexisting_ne = merge_e1_observation_state(
            f_perf,
            f_chal,
            perf_coexisting_ne=perf_coexisting_ne,
            chal_coexisting_ne=chal_coexisting_ne,
        )
        artifact_status, has_coexisting_ne, digest_pub = _cap_e1_state_for_m03_limits(
            resolve_e1_artifact_state(
                p_anchor=p_anchor,
                f_obs_status=f_obs_status,
                f_obs_coexisting_ne=f_obs_coexisting_ne,
                candidate_channel_status=cand_channel_status,
                invariants_passed=True,
            ),
            m03_publishable_with_limits=any(
                view is not None
                and view.publish_eligibility is PublishEligibility.PUBLISHABLE_WITH_LIMITS
                for view in m03_views.values()
            ),
        )

        reason_code = _pick_primary_reason_code(artifact_status, diags)
        ingest_status = f_obs_status if p_anchor not in (PriorAnchorAggregateState.PA3_IDENTITY_UNKNOWN, PriorAnchorAggregateState.PA4_CONFLICT_OR_BLOCKED) else artifact_status
        stage_statuses = (
            ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M10StageId.ROLE_FACT_INGEST, ingest_status, reason_code if ingest_status is not ArtifactStatus.COMPLETE else None),
            ComponentStatusRecord(M10StageId.PRE_CYCLE_ASSEMBLE, artifact_status, reason_code if artifact_status is not ArtifactStatus.COMPLETE else None),
            ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
        )

        draft = PreCycleRoleFactsResult(
            entry_kind=M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS,
            study_version=study_version,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            read_semantics=READ_SEMANTICS_PHASE1A,
            mainline_id=request.target_mainline_id,
            live_snapshot_version=request.live_snapshot_version,
            scope_version=scope_version,
            role_snapshot_version=request.role_snapshot_version,
            m03_pinned_version_refs=tuple(sorted(set(m03_bound_refs))),
            live_admission_status=ArtifactStatus.COMPLETE,
            channel_a_facts=channel_a,
            channel_b_isolated_candidates=channel_b,
            m09_cycle_dependency=M09CycleDependency.NONE,
            role_adjudication_performed=False,
            is_formal_role_ruling=False,
            formal_cmd_triggered=False,
            trading_advice_generated=False,
            artifact_status=artifact_status,
            has_coexisting_not_evaluable=has_coexisting_ne,
            digest_publish_eligibility=digest_pub,
            publish_eligibility=digest_pub,
            component_statuses=stage_statuses,
            open_rule_disclosures=tuple(sorted(set(open_disclosures))),
            diagnostics=_dedup_and_sort_diagnostics(diags),
            content_digest="",
            digest_schema_version=DIGEST_SCHEMA_VERSION,
        )
        return _finalize_and_handover_e1(draft, request=request, handover_port=handover_port)

    except Exception as exc:
        return M10PreCycleRunOutput(
            artifact=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code=M10_INTERNAL_ENGINE_FAILED,
                    field="m10_e1_engine",
                    message=f"Unhandled internal engine exception: {type(exc).__name__}: {exc}",
                ),
            ),
        )


def _validate_prior_role_snapshot_boundary(
    snap: PinnedPriorRoleSnapshotReadResult,
    *,
    request: PreCycleRoleFactsRequest,
    req_utc: datetime,
    diags: list[Diagnostic],
) -> str | None:
    if snap.read_status is ArtifactStatus.BLOCKED or snap.read_status not in (
        ArtifactStatus.COMPLETE,
        ArtifactStatus.PARTIAL,
        ArtifactStatus.UNKNOWN,
    ):
        diags.append(
            Diagnostic(
                code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                field="role_snapshot",
                key=(request.role_snapshot_version,),
                message=f"Prior role snapshot read_status is {snap.read_status!r} (BLOCKED).",
            )
        )
        return M10_PRIOR_ROLE_BOUNDARY_VIOLATION

    if snap.cutoff_at is not None:
        if not is_valid_aware_datetime(snap.cutoff_at):
            diags.append(
                Diagnostic(
                    code=M10_INVALID_CUTOFF,
                    field="role_snapshot.cutoff_at",
                    key=(request.role_snapshot_version,),
                    message="role_snapshot.cutoff_at must be timezone-aware.",
                )
            )
            return M10_INVALID_CUTOFF
        if snap.cutoff_at.astimezone(timezone.utc) > req_utc:
            diags.append(
                Diagnostic(
                    code=M10_CUTOFF_ORDER_VIOLATION,
                    field="role_snapshot.cutoff_at",
                    key=(request.role_snapshot_version,),
                    message="role_snapshot.cutoff_at exceeds request.cutoff_at in UTC.",
                )
            )
            return M10_CUTOFF_ORDER_VIOLATION
    elif snap.read_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        diags.append(
            Diagnostic(
                code=M10_INVALID_CUTOFF,
                field="role_snapshot.cutoff_at",
                key=(request.role_snapshot_version,),
                message="COMPLETE/PARTIAL role_snapshot requires aware cutoff_at.",
            )
        )
        return M10_INVALID_CUTOFF

    if (
        snap.read_semantics != READ_SEMANTICS_PHASE1A
        or snap.role_snapshot_version != request.role_snapshot_version
        or snap.mainline_id != request.target_mainline_id
        or snap.trade_date != request.trade_date
        or snap.snapshot_as_of_basis != PRIOR_ANCHOR_BASIS_T_MINUS_1
        or snap.contains_same_day_t_cmd_changes is not False
    ):
        diags.append(
            Diagnostic(
                code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                field="role_snapshot",
                key=(request.role_snapshot_version,),
                message="Prior role snapshot violates T-1 prior anchor boundary, version/mainline/date/CURRENT_READ match, or contains_same_day_t_cmd_changes=False.",
            )
        )
        return M10_PRIOR_ROLE_BOUNDARY_VIOLATION

    if snap.read_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        if snap.leader_anchor_state is None or snap.zhongjun_anchor_state is None:
            diags.append(
                Diagnostic(
                    code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                    field="role_snapshot",
                    key=(request.role_snapshot_version,),
                    message="COMPLETE/PARTIAL prior role snapshot must explicitly populate leader_anchor_state and zhongjun_anchor_state.",
                )
            )
            return M10_PRIOR_ROLE_BOUNDARY_VIOLATION

    for cand in snap.unconfirmed_candidates:
        if (
            cand.is_confirmed is not False
            or cand.mainline_id != request.target_mainline_id
            or not is_non_empty_str(cand.candidate_id)
            or not is_non_empty_str(cand.stock_id)
            or not is_non_empty_str(cand.source_ref)
        ):
            diags.append(
                Diagnostic(
                    code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                    field="unconfirmed_candidates",
                    key=(cand.candidate_id,),
                    message="Category 4 unconfirmed candidate violates is_confirmed=False or mainline/field contract.",
                )
            )
            return M10_PRIOR_ROLE_BOUNDARY_VIOLATION

    return None


def _extract_effective_prior_anchors(
    snap: PinnedPriorRoleSnapshotReadResult,
    *,
    mainline_id: str,
    scope_member_set: set[str],
    diags: list[Diagnostic],
) -> tuple[list[FormalAnchorIdentityRecord], list[FormalAnchorIdentityRecord], str | None]:
    eff_leaders: list[FormalAnchorIdentityRecord] = []
    eff_zhongjuns: list[FormalAnchorIdentityRecord] = []

    def _process(records: Sequence[FormalRoleRecordView], expected_role: FormalRoleType, target: list[FormalAnchorIdentityRecord]) -> str | None:
        for rec in records:
            if rec.mainline_id != mainline_id or rec.role_type is not expected_role:
                diags.append(
                    Diagnostic(
                        code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                        field="prior_formal_role_anchors",
                        key=(rec.role_record_id,),
                        message="Formal role record mainline_id or role_type mismatch.",
                    )
                )
                return M10_PRIOR_ROLE_BOUNDARY_VIOLATION
            if (
                not is_non_empty_str(rec.role_record_id)
                or not is_non_empty_str(rec.stock_id)
                or not is_non_empty_str(rec.record_source)
                or rec.record_source.strip().upper() in FORBIDDEN_ROLE_RECORD_SOURCES
            ):
                diags.append(
                    Diagnostic(
                        code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                        field="record_source",
                        key=(rec.role_record_id, rec.record_source),
                        message=f"Illegal formal role record_source {rec.record_source!r} or blank identifier.",
                    )
                )
                return M10_PRIOR_ROLE_BOUNDARY_VIOLATION

            # Dual-timestamp AP-R6 / AP-R14a(c): unapplied confirmation excluded from effective anchor
            if rec.is_cmd_effective is not True or rec.cmd_applied_at is None:
                diags.append(
                    Diagnostic(
                        code=M10_UNAPPLIED_CONFIRMATION_EXCLUDED,
                        field="prior_formal_role_anchors",
                        key=(rec.role_record_id, rec.stock_id),
                        message="Analyst confirmation without CMD application (cmd_applied_at=None or is_cmd_effective!=True) excluded per AP-R6.",
                    )
                )
                continue

            if not is_valid_aware_datetime(rec.cmd_applied_at):
                diags.append(
                    Diagnostic(
                        code=M10_INVALID_CUTOFF,
                        field="cmd_applied_at",
                        key=(rec.role_record_id,),
                        message="Formal role record cmd_applied_at must be timezone-aware.",
                    )
                )
                return M10_INVALID_CUTOFF

            in_scope = rec.stock_id in scope_member_set
            if not in_scope:
                diags.append(
                    Diagnostic(
                        code=M10_ANCHOR_OUTSIDE_CURRENT_SCOPE,
                        field="in_current_scope",
                        key=(mainline_id, rec.stock_id, rec.role_record_id),
                        message=f"Prior formal {expected_role.value} {rec.stock_id} is outside current Scope; identity preserved with structural diagnostic.",
                    )
                )
            target.append(
                FormalAnchorIdentityRecord(
                    role_record_id=rec.role_record_id,
                    mainline_id=rec.mainline_id,
                    role_type=rec.role_type,
                    stock_id=rec.stock_id,
                    effective_from=rec.effective_from,
                    cmd_applied_at=rec.cmd_applied_at,
                    in_current_scope=in_scope,
                    multi_mainline_scope_isolated=True,
                )
            )
        return None

    err = _process(snap.prior_formal_leaders, FormalRoleType.FORMAL_LEADER, eff_leaders)
    if err is not None:
        return [], [], err
    if len(eff_leaders) >= 2:
        diags.append(
            Diagnostic(
                code=M10_AP_R13_DUPLICATE_LEADER_CONFLICT,
                field="prior_formal_leaders",
                key=(mainline_id, *[r.stock_id for r in eff_leaders]),
                message="AP-R13 violation: >= 2 effective formal leaders for same mainline and effective timestamp.",
            )
        )
        return [], [], M10_AP_R13_DUPLICATE_LEADER_CONFLICT

    err = _process(snap.prior_formal_zhongjuns, FormalRoleType.FORMAL_ZHONGJUN, eff_zhongjuns)
    if err is not None:
        return [], [], err

    # Verify Channel B candidate IDs did not leak into Category 1 record IDs
    cand_ids = {c.candidate_id for c in snap.unconfirmed_candidates}
    formal_ids = {r.role_record_id for r in eff_leaders + eff_zhongjuns}
    if cand_ids & formal_ids:
        diags.append(
            Diagnostic(
                code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                field="prior_formal_role_anchors",
                key=(mainline_id,),
                message="Unconfirmed candidate ID collided with Category 1 formal role record ID.",
            )
        )
        return [], [], M10_PRIOR_ROLE_BOUNDARY_VIOLATION

    return eff_leaders, eff_zhongjuns, None


def _verify_anchor_state_cardinality(
    *,
    leader_state: PriorRoleAnchorState,
    eff_leaders: Sequence[FormalAnchorIdentityRecord],
    zhongjun_state: PriorRoleAnchorState,
    eff_zhongjuns: Sequence[FormalAnchorIdentityRecord],
    mainline_id: str,
    diags: list[Diagnostic],
) -> str | None:
    if leader_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT and len(eff_leaders) != 1:
        diags.append(
            Diagnostic(
                code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                field="leader_anchor_state",
                key=(mainline_id,),
                message="leader_anchor_state=FORMAL_ANCHOR_PRESENT requires exactly 1 effective formal leader.",
            )
        )
        return M10_PRIOR_ROLE_BOUNDARY_VIOLATION
    if leader_state is not PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT and len(eff_leaders) > 0:
        diags.append(
            Diagnostic(
                code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                field="leader_anchor_state",
                key=(mainline_id,),
                message="Non-PRESENT leader_anchor_state cannot carry effective formal leader records.",
            )
        )
        return M10_PRIOR_ROLE_BOUNDARY_VIOLATION
    if zhongjun_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT and len(eff_zhongjuns) < 1:
        diags.append(
            Diagnostic(
                code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                field="zhongjun_anchor_state",
                key=(mainline_id,),
                message="zhongjun_anchor_state=FORMAL_ANCHOR_PRESENT requires >= 1 effective formal zhongjun record.",
            )
        )
        return M10_PRIOR_ROLE_BOUNDARY_VIOLATION
    if zhongjun_state is not PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT and len(eff_zhongjuns) > 0:
        diags.append(
            Diagnostic(
                code=M10_PRIOR_ROLE_BOUNDARY_VIOLATION,
                field="zhongjun_anchor_state",
                key=(mainline_id,),
                message="Non-PRESENT zhongjun_anchor_state cannot carry effective formal zhongjun records.",
            )
        )
        return M10_PRIOR_ROLE_BOUNDARY_VIOLATION
    return None


def _validate_m01_echo_guard(
    m01_res: M01ScopeRoleFactsReadResult,
    *,
    expected_trade_date: date,
    requested_stock_ids: tuple[str, ...],
    diags: list[Diagnostic],
) -> str | None:
    if (
        m01_res.read_status is ArtifactStatus.BLOCKED
        or m01_res.read_status not in (
            ArtifactStatus.COMPLETE,
            ArtifactStatus.PARTIAL,
            ArtifactStatus.UNKNOWN,
        )
        or m01_res.trade_date != expected_trade_date
        or m01_res.read_semantics != READ_SEMANTICS_PHASE1A
    ):
        diags.append(
            Diagnostic(
                code=M10_M01_ECHO_MISMATCH_BLOCKED,
                field="m01_stock_facts",
                message="M01 read_scope_stock_facts blocked or echoed mismatched trade_date/read_semantics.",
            )
        )
        return M10_M01_ECHO_MISMATCH_BLOCKED

    req_set = set(requested_stock_ids)
    seen: set[str] = set()
    for sf in m01_res.stock_facts:
        if not isinstance(sf.m01_fact_status, ArtifactStatus) or not isinstance(
            sf.df07_limit_status, ArtifactStatus
        ):
            diags.append(
                Diagnostic(
                    code=M10_M01_ECHO_MISMATCH_BLOCKED,
                    field="m01_stock_facts",
                    key=(sf.stock_id,),
                    message=f"M01 returned invalid/None status for stock_id {sf.stock_id!r}.",
                )
            )
            return M10_M01_ECHO_MISMATCH_BLOCKED
        if sf.stock_id in seen:
            diags.append(
                Diagnostic(
                    code=M10_M01_ECHO_MISMATCH_BLOCKED,
                    field="m01_stock_facts",
                    key=(sf.stock_id,),
                    message=f"M01 returned duplicate stock_id {sf.stock_id!r}.",
                )
            )
            return M10_M01_ECHO_MISMATCH_BLOCKED
        if sf.stock_id not in req_set:
            diags.append(
                Diagnostic(
                    code=M10_M01_ECHO_MISMATCH_BLOCKED,
                    field="m01_stock_facts",
                    key=(sf.stock_id,),
                    message=f"M01 returned out-of-request stock_id {sf.stock_id!r}.",
                )
            )
            return M10_M01_ECHO_MISMATCH_BLOCKED
        seen.add(sf.stock_id)
    return None


def _validate_pinned_m03_read(
    m03_read: PinnedM03ReadResult,
    *,
    binding: M03StockBinding,
    expected_trade_date: date,
    req_utc: datetime,
    diags: list[Diagnostic],
) -> tuple[ArtifactStatus, bool, M03StockTechnicalView | None]:
    if m03_read.read_status is not ArtifactStatus.COMPLETE or m03_read.result is None:
        diags.append(
            Diagnostic(
                code=M10_M03_BINDING_OR_UNPINNED_BLOCKED,
                field="m03_stock_bindings",
                key=(binding.stock_id, binding.m03_pinned_version_ref),
                message="Pinned M03 read was not COMPLETE or returned None.",
            )
        )
        return ArtifactStatus.BLOCKED, False, None

    view = m03_read.result
    diags.extend(view.diagnostics)
    if not is_valid_aware_datetime(view.cutoff_at):
        diags.append(
            Diagnostic(
                code=M10_INVALID_CUTOFF,
                field="m03.cutoff_at",
                key=(binding.stock_id, binding.m03_pinned_version_ref),
                message="Pinned M03 cutoff_at must be timezone-aware.",
            )
        )
        return ArtifactStatus.BLOCKED, False, view
    if view.cutoff_at.astimezone(timezone.utc) > req_utc:
        diags.append(
            Diagnostic(
                code=M10_CUTOFF_ORDER_VIOLATION,
                field="m03.cutoff_at",
                key=(binding.stock_id, binding.m03_pinned_version_ref),
                message="Pinned M03 cutoff_at exceeds request.cutoff_at in UTC.",
            )
        )
        return ArtifactStatus.BLOCKED, False, view

    if (
        view.save_status is not SaveStatus.SAVED
        or view.pinned_version_ref != binding.m03_pinned_version_ref
        or view.stock_id != binding.stock_id
        or view.trade_date != expected_trade_date
        or view.read_semantics != READ_SEMANTICS_PHASE1A
    ):
        diags.append(
            Diagnostic(
                code=M10_M03_BINDING_OR_UNPINNED_BLOCKED,
                field="m03_stock_bindings",
                key=(binding.stock_id, binding.m03_pinned_version_ref),
                message="Pinned M03 result unsaved or mismatched on pinned_version_ref/stock_id/trade_date/CURRENT_READ.",
            )
        )
        return ArtifactStatus.BLOCKED, False, view

    if view.blocked_source_permission is True:
        diags.append(
            Diagnostic(
                code=M10_M03_NON_SSE_BLOCKED,
                field="m03_tech_status",
                key=(binding.stock_id, view.exchange),
                message=f"Non-SSE stock {binding.stock_id} M03 technical evidence isolated as BLOCKED (OPEN #9 Option A); M01 facts preserved.",
            )
        )
        return ArtifactStatus.BLOCKED, True, view

    if (
        not isinstance(view.artifact_status, ArtifactStatus)
        or not isinstance(view.publish_eligibility, PublishEligibility)
        or view.publish_eligibility is PublishEligibility.NOT_PUBLISHED
        or view.artifact_status is ArtifactStatus.BLOCKED
        or not _is_valid_m03_eligibility_combo(view.artifact_status, view.publish_eligibility)
    ):
        diags.append(
            Diagnostic(
                code=M10_M03_BINDING_OR_UNPINNED_BLOCKED,
                field="m03_tech_status",
                key=(binding.stock_id, binding.m03_pinned_version_ref),
                message=(
                    f"Pinned M03 result for {binding.stock_id} is BLOCKED, has None/invalid status, "
                    f"or violates status/publish_eligibility combination ({view.artifact_status!r}, {view.publish_eligibility!r})."
                ),
            )
        )
        return ArtifactStatus.BLOCKED, False, view

    return view.artifact_status, False, view


def _is_valid_m03_eligibility_combo(
    artifact_status: ArtifactStatus,
    publish_eligibility: PublishEligibility,
) -> bool:
    if artifact_status is ArtifactStatus.COMPLETE:
        # M03 Contract section 3.4 / U-M03-03B: mandatory deferred gaps
        # cap a COMPLETE M03 at PUBLISHABLE_WITH_LIMITS; no-deferred
        # versions are PUBLISHABLE.  COMPLETE + WITHHELD stays illegal.
        return publish_eligibility in (
            PublishEligibility.PUBLISHABLE,
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        )
    if artifact_status is ArtifactStatus.PARTIAL:
        return publish_eligibility is PublishEligibility.PUBLISHABLE_WITH_LIMITS
    if artifact_status is ArtifactStatus.UNKNOWN:
        return publish_eligibility in (
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            PublishEligibility.WITHHELD,
        )
    if artifact_status is ArtifactStatus.NOT_EVALUABLE:
        return publish_eligibility is PublishEligibility.WITHHELD
    return False


def _build_height_surpass_facts(
    *,
    mainline_id: str,
    leader_state: PriorRoleAnchorState,
    formal_leader: FormalAnchorIdentityRecord | None,
    scope_members: tuple[str, ...],
    m01_by_id: Mapping[str, M01StockFactView],
    m01_read_status: ArtifactStatus,
    diags: list[Diagnostic],
    open_disclosures: list[str],
) -> tuple[HeightSurpassFacts, bool]:
    # Case 1: LEGALLY_NO_FORMAL_ANCHOR -> NOT_APPLICABLE (never 0 peak, never TBD block)
    if leader_state is PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR:
        return (
            HeightSurpassFacts(
                evaluation_state=FactSectionState.NOT_APPLICABLE,
                prior_leader_stock_id=None,
                prior_leader_round_peak_streak=None,
                peak_window_rule_ref=None,
                surpass_facts=(),
                reason_code=None,
            ),
            False,
        )

    # Case 2: IDENTITY_UNKNOWN -> NEVER NOT_APPLICABLE
    if leader_state is PriorRoleAnchorState.IDENTITY_UNKNOWN:
        any_df07_blocked = any(
            (m01_by_id[sid].df07_limit_status is ArtifactStatus.BLOCKED)
            for sid in scope_members
            if sid in m01_by_id
        )
        if any_df07_blocked:
            return (
                HeightSurpassFacts(
                    evaluation_state=FactSectionState.BLOCKED,
                    prior_leader_stock_id=None,
                    prior_leader_round_peak_streak=None,
                    peak_window_rule_ref=None,
                    surpass_facts=(),
                    reason_code=M10_M01_DF07_BLOCKED,
                ),
                False,
            )
        return (
            HeightSurpassFacts(
                evaluation_state=FactSectionState.UNKNOWN,
                prior_leader_stock_id=None,
                prior_leader_round_peak_streak=None,
                peak_window_rule_ref=None,
                surpass_facts=(),
                reason_code=M10_PRIOR_IDENTITY_UNKNOWN,
            ),
            False,
        )

    # Case 3: FORMAL_ANCHOR_PRESENT
    assert formal_leader is not None
    leader_sid = formal_leader.stock_id
    leader_fact = m01_by_id.get(leader_sid)
    challenger_ids = tuple(sid for sid in scope_members if sid != leader_sid)

    # Check DF-07 BLOCKED first
    if (leader_fact is not None and leader_fact.df07_limit_status is ArtifactStatus.BLOCKED) or any(
        (m01_by_id[sid].df07_limit_status is ArtifactStatus.BLOCKED)
        for sid in challenger_ids
        if sid in m01_by_id
    ):
        return (
            HeightSurpassFacts(
                evaluation_state=FactSectionState.BLOCKED,
                prior_leader_stock_id=leader_sid,
                prior_leader_round_peak_streak=None,
                peak_window_rule_ref=None,
                surpass_facts=(),
                reason_code=M10_M01_DF07_BLOCKED,
            ),
            False,
        )

    # Determine streak-chain availability & peak window rule availability
    window_ref = (
        leader_fact.peak_window_rule_ref
        if leader_fact is not None and is_non_empty_str(leader_fact.peak_window_rule_ref)
        else None
    )
    window_tbd = window_ref is None

    streak_unknown = (
        m01_read_status is ArtifactStatus.UNKNOWN
        or leader_fact is None
        or leader_fact.df07_limit_status is ArtifactStatus.UNKNOWN
        or any(
            (sid not in m01_by_id)
            or (m01_by_id[sid].df07_limit_status is ArtifactStatus.UNKNOWN)
            or (m01_by_id[sid].streak_count is None)
            for sid in challenger_ids
        )
    )

    if window_tbd:
        open_disclosures.append(OPEN_DISCLOSURE_M10_02)
        diags.append(
            Diagnostic(
                code=M10_PEAK_WINDOW_RULE_TBD,
                field="height_surpass_facts",
                key=(mainline_id, leader_sid),
                message="OPEN-M10-02 peak lookback window is unfrozen; height surpass marked NOT_EVALUABLE.",
            )
        )
        if streak_unknown:
            return (
                HeightSurpassFacts(
                    evaluation_state=FactSectionState.UNKNOWN,
                    prior_leader_stock_id=leader_sid,
                    prior_leader_round_peak_streak=None,
                    peak_window_rule_ref=None,
                    surpass_facts=(),
                    reason_code=M10_M01_ROWS_MISSING_UNKNOWN,
                ),
                True,
            )
        return (
            HeightSurpassFacts(
                evaluation_state=FactSectionState.NOT_EVALUABLE,
                prior_leader_stock_id=leader_sid,
                prior_leader_round_peak_streak=None,
                peak_window_rule_ref=None,
                surpass_facts=(),
                reason_code=M10_PEAK_WINDOW_RULE_TBD,
            ),
            False,
        )

    # Peak window rule is frozen; verify peak streak & challenger streaks are known
    assert leader_fact is not None
    if streak_unknown or leader_fact.prior_round_peak_streak is None:
        return (
            HeightSurpassFacts(
                evaluation_state=FactSectionState.UNKNOWN,
                prior_leader_stock_id=leader_sid,
                prior_leader_round_peak_streak=leader_fact.prior_round_peak_streak,
                peak_window_rule_ref=window_ref,
                surpass_facts=(),
                reason_code=M10_M01_ROWS_MISSING_UNKNOWN,
            ),
            False,
        )

    prior_peak = leader_fact.prior_round_peak_streak
    surpass_items: list[HeightSurpassChallengerFact] = []
    any_partial = (
        m01_read_status is ArtifactStatus.PARTIAL
        or leader_fact.df07_limit_status is ArtifactStatus.PARTIAL
    )
    for sid in challenger_ids:
        cf = m01_by_id[sid]
        assert cf.streak_count is not None
        if cf.df07_limit_status is ArtifactStatus.PARTIAL:
            any_partial = True
        surpass_items.append(
            HeightSurpassChallengerFact(
                stock_id=sid,
                challenger_streak=cf.streak_count,
                prior_leader_round_peak_streak=prior_peak,
                strictly_surpassed=(cf.streak_count > prior_peak),
                is_formal_replacement=False,
            )
        )
    surpass_items.sort(key=lambda x: x.stock_id)
    eval_state = FactSectionState.PARTIAL if any_partial else FactSectionState.COMPLETE
    return (
        HeightSurpassFacts(
            evaluation_state=eval_state,
            prior_leader_stock_id=leader_sid,
            prior_leader_round_peak_streak=prior_peak,
            peak_window_rule_ref=window_ref,
            surpass_facts=tuple(surpass_items),
            reason_code=None,
        ),
        False,
    )


def _pick_primary_reason_code(
    status: ArtifactStatus,
    diags: Sequence[Diagnostic],
) -> str | None:
    if status is ArtifactStatus.COMPLETE or not diags:
        return None
    non_info = [
        d.code
        for d in diags
        if d.code not in (M10_F10_SOURCE_RETIRED, M10_UNAPPLIED_CONFIRMATION_EXCLUDED, M10_ANCHOR_OUTSIDE_CURRENT_SCOPE)
    ]
    return non_info[0] if non_info else diags[0].code


# ---------------------------------------------------------------------------
# Entrypoint E2 (RC-08b): Post-Cycle Role Study & Proposals (C1->C2->C5->C6)
# ---------------------------------------------------------------------------


def _build_e2_early_artifact(
    *,
    request: PostCycleRoleStudyRequest,
    study_version: str,
    scope_version: str | None,
    m09_consumed_rc08a_ref: str | None,
    live_admission_status: ArtifactStatus,
    artifact_status: ArtifactStatus,
    has_coexisting_ne: bool,
    digest_pub: PublishEligibility,
    stage_statuses: tuple[ComponentStatusRecord, ...],
    diagnostics: Sequence[Diagnostic],
    factual_evidence_layer: E2FactualEvidenceLayer | None = None,
    research_judgment_layer: E2ResearchJudgmentLayer | None = None,
    isolated_candidates: IsolatedUnconfirmedCandidatesChannel | None = None,
    open_disclosures: Sequence[str] = (),
    m03_refs: Sequence[str] = (),
) -> PostCycleRoleStudyResult:
    return PostCycleRoleStudyResult(
        entry_kind=M10EntryKind.E2_POST_CYCLE_ROLE_STUDY,
        study_version=study_version,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        run_id=request.run_id,
        rule_version=request.rule_version,
        read_semantics=READ_SEMANTICS_PHASE1A,
        mainline_id=request.target_mainline_id,
        live_snapshot_version=request.live_snapshot_version,
        scope_version=scope_version,
        rc08a_pinned_version_ref=request.rc08a_pinned_version_ref,
        m09_e1_pinned_version_ref=request.m09_e1_pinned_version_ref,
        m09_e1_consumed_rc08a_pinned_version_ref=m09_consumed_rc08a_ref,
        m03_pinned_version_refs=tuple(sorted(set(m03_refs))),
        live_admission_status=live_admission_status,
        factual_evidence_layer=factual_evidence_layer,
        research_judgment_layer=research_judgment_layer,
        isolated_unconfirmed_candidates_view=isolated_candidates,
        m09_cycle_dependency=M09CycleDependency.PINNED_E1_READ_ONLY,
        backwrite_to_m09=False,
        s_leg_invoked=False,
        is_formal_role_ruling=False,
        formal_cmd_triggered=False,
        trading_advice_generated=False,
        artifact_status=artifact_status,
        has_coexisting_not_evaluable=has_coexisting_ne,
        digest_publish_eligibility=digest_pub,
        publish_eligibility=digest_pub,
        component_statuses=stage_statuses,
        open_rule_disclosures=tuple(sorted(set(open_disclosures))),
        diagnostics=_dedup_and_sort_diagnostics(diagnostics),
        content_digest="",
        digest_schema_version=DIGEST_SCHEMA_VERSION,
    )


def _is_valid_saved_eligibility_combo(
    artifact_status: object,
    publish_eligibility: object,
    has_coexisting_ne: object,
) -> bool:
    """Strict fail-closed status x publish_eligibility x has_coexisting_ne guard for saved upstream artifacts."""

    if (
        not isinstance(artifact_status, ArtifactStatus)
        or not isinstance(publish_eligibility, PublishEligibility)
        or not isinstance(has_coexisting_ne, bool)
        or publish_eligibility is PublishEligibility.NOT_PUBLISHED
    ):
        return False
    if artifact_status is ArtifactStatus.COMPLETE:
        return publish_eligibility is PublishEligibility.PUBLISHABLE and has_coexisting_ne is False
    if artifact_status is ArtifactStatus.PARTIAL:
        return publish_eligibility is PublishEligibility.PUBLISHABLE_WITH_LIMITS and has_coexisting_ne is False
    if artifact_status is ArtifactStatus.UNKNOWN:
        if has_coexisting_ne is True:
            return publish_eligibility is PublishEligibility.WITHHELD
        return publish_eligibility is PublishEligibility.PUBLISHABLE_WITH_LIMITS
    if artifact_status is ArtifactStatus.NOT_EVALUABLE:
        return publish_eligibility is PublishEligibility.WITHHELD
    return False


def _classify_rc08a_upstream(
    read_res: PinnedRC08aReadResult | None,
    *,
    request: PostCycleRoleStudyRequest,
    scope_version: str,
    req_utc: datetime,
    diags: list[Diagnostic],
) -> tuple[str, bool]:
    """Classify pinned RC-08a into U1..U6 and return (U_code, u4_coexisting_ne)."""

    if (
        read_res is None
        or read_res.read_status is ArtifactStatus.FAILED
        or (read_res.result is not None and read_res.result.artifact_status is ArtifactStatus.FAILED)
    ):
        if read_res is not None:
            diags.extend(read_res.diagnostics)
        diags.append(
            Diagnostic(
                code=M10_E2_UPSTREAM_READ_FAILED,
                field="rc08a_pinned_version_ref",
                key=(request.rc08a_pinned_version_ref,),
                message="Pinned RC-08a read or artifact is FAILED.",
            )
        )
        return "U1", False

    diags.extend(read_res.diagnostics)
    res = read_res.result
    if (
        read_res.read_status is not ArtifactStatus.COMPLETE
        or res is None
        or read_res.save_status is not SaveStatus.SAVED
        or not is_non_empty_str(read_res.pinned_version_ref)
        or read_res.pinned_version_ref != request.rc08a_pinned_version_ref
        or res.entry_kind is not M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS
        or res.mainline_id != request.target_mainline_id
        or res.scope_version != scope_version
        or res.trade_date != request.trade_date
        or res.read_semantics != READ_SEMANTICS_PHASE1A
    ):
        diags.append(
            Diagnostic(
                code=M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH,
                field="rc08a_pinned_version_ref",
                key=(request.rc08a_pinned_version_ref,),
                message="Pinned RC-08a missing, unsaved, or mismatched on ref/mainline/scope/trade_date/CURRENT_READ.",
            )
        )
        return "U2", False

    if not is_valid_aware_datetime(res.cutoff_at):
        diags.append(
            Diagnostic(
                code=M10_INVALID_CUTOFF,
                field="rc08a.cutoff_at",
                key=(request.rc08a_pinned_version_ref,),
                message="Pinned RC-08a cutoff_at must be timezone-aware.",
            )
        )
        return "U2", False

    if res.cutoff_at.astimezone(timezone.utc) > req_utc:
        diags.append(
            Diagnostic(
                code=M10_CUTOFF_ORDER_VIOLATION,
                field="rc08a.cutoff_at",
                key=(request.rc08a_pinned_version_ref,),
                message="Pinned RC-08a cutoff_at exceeds E2 request.cutoff_at in UTC.",
            )
        )
        return "U2", False

    # U3: BLOCKED, None/unrecognized status, inner/outer publish_eligibility mismatch,
    # contradictory status/eligibility combo, or contract/invariant violation.
    if (
        not isinstance(res.artifact_status, ArtifactStatus)
        or res.artifact_status is ArtifactStatus.BLOCKED
        or not isinstance(res.has_coexisting_not_evaluable, bool)
        or not isinstance(read_res.publish_eligibility, PublishEligibility)
        or not isinstance(res.publish_eligibility, PublishEligibility)
        or not isinstance(res.digest_publish_eligibility, PublishEligibility)
        or read_res.publish_eligibility is not res.publish_eligibility
        or read_res.publish_eligibility is not res.digest_publish_eligibility
        or not _is_valid_saved_eligibility_combo(
            res.artifact_status,
            read_res.publish_eligibility,
            res.has_coexisting_not_evaluable,
        )
        or len(check_m10_invariants(res)) > 0
    ):
        diags.append(
            Diagnostic(
                code=M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED,
                field="rc08a_pinned_version_ref",
                key=(request.rc08a_pinned_version_ref,),
                message=(
                    "Pinned RC-08a is BLOCKED, violates isolation invariants, has inner/outer "
                    "publish_eligibility mismatch, or has None/contradictory status & eligibility."
                ),
            )
        )
        return "U3", False

    if res.artifact_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        if res.channel_a_facts is None:
            diags.append(
                Diagnostic(
                    code=M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED,
                    field="rc08a_pinned_version_ref",
                    key=(request.rc08a_pinned_version_ref,),
                    message="Pinned COMPLETE/PARTIAL RC-08a is missing channel_a_facts.",
                )
            )
            return "U3", False
        return "U6", False

    if res.artifact_status is ArtifactStatus.UNKNOWN:
        coexisting = res.has_coexisting_not_evaluable or (
            read_res.publish_eligibility is PublishEligibility.WITHHELD
        )
        return "U4", coexisting

    if res.artifact_status is ArtifactStatus.NOT_EVALUABLE:
        return "U5", True

    diags.append(
        Diagnostic(
            code=M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED,
            field="rc08a_pinned_version_ref",
            key=(request.rc08a_pinned_version_ref,),
            message=f"Pinned RC-08a has unrecognized artifact_status {res.artifact_status!r}.",
        )
    )
    return "U3", False


def _classify_m09_e1_upstream(
    read_res: PinnedM09E1ReadResult | None,
    *,
    rc08a_result: PreCycleRoleFactsResult | None,
    request: PostCycleRoleStudyRequest,
    scope_version: str,
    req_utc: datetime,
    diags: list[Diagnostic],
) -> tuple[str, bool]:
    """Classify pinned M09 E1 into U1..U6 and return (U_code, u4_coexisting_ne)."""

    if (
        read_res is None
        or read_res.read_status is ArtifactStatus.FAILED
        or (read_res.result is not None and read_res.result.artifact_status is ArtifactStatus.FAILED)
    ):
        if read_res is not None:
            diags.extend(read_res.diagnostics)
        diags.append(
            Diagnostic(
                code=M10_E2_UPSTREAM_READ_FAILED,
                field="m09_e1_pinned_version_ref",
                key=(request.m09_e1_pinned_version_ref,),
                message="Pinned M09 E1 read or artifact is FAILED.",
            )
        )
        return "U1", False

    diags.extend(read_res.diagnostics)
    view = read_res.result
    if (
        read_res.read_status is not ArtifactStatus.COMPLETE
        or view is None
        or view.save_status is not SaveStatus.SAVED
        or not is_non_empty_str(view.pinned_version_ref)
        or view.pinned_version_ref != request.m09_e1_pinned_version_ref
        or view.mainline_id != request.target_mainline_id
        or view.scope_version != scope_version
        or view.trade_date != request.trade_date
        or view.read_semantics != READ_SEMANTICS_PHASE1A
    ):
        diags.append(
            Diagnostic(
                code=M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH,
                field="m09_e1_pinned_version_ref",
                key=(request.m09_e1_pinned_version_ref,),
                message="Pinned M09 E1 missing, unsaved, or mismatched on ref/mainline/scope/trade_date/CURRENT_READ.",
            )
        )
        return "U2", False

    # Causal version chain consistency check (ZERO callback to M09, ZERO recalculation)
    if (
        not is_non_empty_str(view.consumed_rc08a_pinned_version_ref)
        or view.consumed_rc08a_pinned_version_ref != request.rc08a_pinned_version_ref
    ):
        diags.append(
            Diagnostic(
                code=M10_E2_CAUSAL_VERSION_CHAIN_MISMATCH,
                field="consumed_rc08a_pinned_version_ref",
                key=(
                    request.rc08a_pinned_version_ref,
                    view.consumed_rc08a_pinned_version_ref or "",
                ),
                message="M09 E1 consumed_rc08a_pinned_version_ref is blank or disagrees with bound rc08a_pinned_version_ref; rejected without M09 callback.",
            )
        )
        return "U2", False

    # Cutoff aware & UTC causal partial order: rc08a <= m09_e1 <= request
    if not is_valid_aware_datetime(view.cutoff_at):
        diags.append(
            Diagnostic(
                code=M10_INVALID_CUTOFF,
                field="m09_e1.cutoff_at",
                key=(request.m09_e1_pinned_version_ref,),
                message="Pinned M09 E1 cutoff_at must be timezone-aware.",
            )
        )
        return "U2", False

    m09_utc = view.cutoff_at.astimezone(timezone.utc)
    if m09_utc > req_utc:
        diags.append(
            Diagnostic(
                code=M10_CUTOFF_ORDER_VIOLATION,
                field="m09_e1.cutoff_at",
                key=(request.m09_e1_pinned_version_ref,),
                message="Pinned M09 E1 cutoff_at exceeds E2 request.cutoff_at in UTC.",
            )
        )
        return "U2", False

    if rc08a_result is not None and is_valid_aware_datetime(rc08a_result.cutoff_at):
        if rc08a_result.cutoff_at.astimezone(timezone.utc) > m09_utc:
            diags.append(
                Diagnostic(
                    code=M10_CUTOFF_ORDER_VIOLATION,
                    field="m09_e1.cutoff_at",
                    key=(request.rc08a_pinned_version_ref, request.m09_e1_pinned_version_ref),
                    message="Causal cutoff order violated: rc08a.cutoff_at > m09_e1.cutoff_at in UTC.",
                )
            )
            return "U2", False

    # U3: BLOCKED, None/unrecognized status, non-E1_SINGLE_CYCLE, missing bool
    # has_coexisting_not_evaluable, or contradictory status/publish_eligibility combo.
    diags.extend(view.diagnostics)
    if (
        not isinstance(view.artifact_status, ArtifactStatus)
        or view.artifact_status is ArtifactStatus.BLOCKED
        or view.entry_kind != M09_SINGLE_CYCLE_ENTRY_KIND
        or not isinstance(view.has_coexisting_not_evaluable, bool)
        or not _is_valid_saved_eligibility_combo(
            view.artifact_status,
            view.publish_eligibility,
            view.has_coexisting_not_evaluable,
        )
    ):
        diags.append(
            Diagnostic(
                code=M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED,
                field="m09_e1_pinned_version_ref",
                key=(request.m09_e1_pinned_version_ref,),
                message=(
                    "Pinned M09 E1 is BLOCKED, not E1_SINGLE_CYCLE, missing bool "
                    "has_coexisting_not_evaluable, or has None/contradictory status & eligibility."
                ),
            )
        )
        return "U3", False

    if view.artifact_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        return "U6", False

    if view.artifact_status is ArtifactStatus.UNKNOWN:
        coexisting = view.has_coexisting_not_evaluable or (
            view.publish_eligibility is PublishEligibility.WITHHELD
        )
        return "U4", coexisting

    if view.artifact_status is ArtifactStatus.NOT_EVALUABLE:
        return "U5", True

    diags.append(
        Diagnostic(
            code=M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED,
            field="m09_e1_pinned_version_ref",
            key=(request.m09_e1_pinned_version_ref,),
            message=f"Pinned M09 E1 has unrecognized artifact_status {view.artifact_status!r}.",
        )
    )
    return "U3", False


_ALLOWED_B3_SUB_STATUSES: frozenset[ArtifactStatus] = frozenset(
    {
        ArtifactStatus.COMPLETE,
        ArtifactStatus.PARTIAL,
        ArtifactStatus.NOT_EVALUABLE,
        ArtifactStatus.UNKNOWN,
    }
)

_LEADER_SLOT_PROPOSAL_KINDS: frozenset[RoleCandidateProposalKind] = frozenset(
    {
        RoleCandidateProposalKind.FIRST_TIME_LEADER_CANDIDATE,
        RoleCandidateProposalKind.POSITION_CHALLENGER_CANDIDATE,
        RoleCandidateProposalKind.LEADER_REPLACEMENT_PROPOSAL,
        RoleCandidateProposalKind.ROLE_REVOCATION_REVIEW_PROPOSAL,
    }
)

_ZHONGJUN_SLOT_PROPOSAL_KINDS: frozenset[RoleCandidateProposalKind] = frozenset(
    {
        RoleCandidateProposalKind.ZHONGJUN_CANDIDATE_PROPOSAL,
        RoleCandidateProposalKind.ROLE_REVOCATION_REVIEW_PROPOSAL,
    }
)


def _validate_slot_proposals(
    proposals: object,
    *,
    slot_field: str,
    mainline_id: str,
    study_version: str,
    expected_role_type: FormalRoleType,
    allowed_kinds: frozenset[RoleCandidateProposalKind],
    anchor_state: PriorRoleAnchorState,
    leader_four_state: LeaderFourState | None = None,
) -> list[Diagnostic]:
    errs: list[Diagnostic] = []

    def bad(msg: str) -> None:
        errs.append(
            Diagnostic(
                code=M10_INVARIANT_VIOLATION,
                field=slot_field,
                key=(mainline_id,),
                message=msg,
            )
        )

    if not isinstance(proposals, (tuple, list)):
        bad(f"{slot_field} proposals must be tuple or list, got {type(proposals).__name__}.")
        return errs

    for idx, p in enumerate(proposals):
        if not isinstance(p, RoleCandidateProposal):
            bad(f"{slot_field} proposal[{idx}] must be RoleCandidateProposal, got {type(p).__name__}.")
            continue
        if not isinstance(p.proposal_kind, RoleCandidateProposalKind):
            bad(f"{slot_field} proposal[{idx}] has invalid proposal_kind {p.proposal_kind!r}.")
            continue
        if not isinstance(p.target_role_type, FormalRoleType):
            bad(f"{slot_field} proposal[{idx}] has invalid target_role_type {p.target_role_type!r}.")
            continue
        if p.target_role_type is not expected_role_type:
            bad(f"{slot_field} proposal {p.proposal_id!r} target_role_type must be {expected_role_type.value}.")
        if p.proposal_kind not in allowed_kinds:
            bad(f"{slot_field} proposal {p.proposal_id!r} kind {p.proposal_kind.value} is disallowed for {slot_field}.")
        if p.mainline_id != mainline_id:
            bad(f"{slot_field} proposal {p.proposal_id!r} mainline_id {p.mainline_id!r} != {mainline_id!r} (AP-R17b).")
        if not is_non_empty_str(p.stock_id):
            bad(f"{slot_field} proposal[{idx}] requires non-blank stock_id.")
        if not is_non_empty_str(p.rationale_code):
            bad(f"{slot_field} proposal {p.proposal_id!r} requires non-blank rationale_code.")
        expected_pid = build_proposal_id(
            study_version=study_version,
            proposal_kind=p.proposal_kind,
            target_role_type=p.target_role_type,
            stock_id=p.stock_id,
        )
        if p.proposal_id != expected_pid:
            bad(f"{slot_field} proposal_id {p.proposal_id!r} != expected {expected_pid!r}.")
        if p.requires_ap_r6_authorization is not True:
            bad(f"{slot_field} proposal {p.proposal_id!r} must set requires_ap_r6_authorization=True.")
        if p.is_formal_role_ruling is not False:
            bad(f"{slot_field} proposal {p.proposal_id!r} must set is_formal_role_ruling=False.")
        if p.trading_advice_generated is not False:
            bad(f"{slot_field} proposal {p.proposal_id!r} must set trading_advice_generated=False.")
        if not isinstance(p.evidence_refs, (tuple, list)) or len(p.evidence_refs) < 1 or any(
            not is_non_empty_str(ref) for ref in p.evidence_refs
        ):
            bad(f"{slot_field} proposal {p.proposal_id!r} requires >= 1 non-blank evidence_refs.")
        if (
            p.proposal_kind is RoleCandidateProposalKind.FIRST_TIME_LEADER_CANDIDATE
            and anchor_state is not PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
        ):
            bad("FIRST_TIME_LEADER_CANDIDATE requires leader_anchor_state==LEGALLY_NO_FORMAL_ANCHOR.")
        if p.proposal_kind is RoleCandidateProposalKind.LEADER_REPLACEMENT_PROPOSAL and (
            anchor_state is not PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
            or leader_four_state is not LeaderFourState.INVALIDATED_WITH_VALID_REPLACEMENT
        ):
            bad("LEADER_REPLACEMENT_PROPOSAL requires FORMAL_ANCHOR_PRESENT and INVALIDATED_WITH_VALID_REPLACEMENT (S2).")
        if (
            p.proposal_kind is RoleCandidateProposalKind.ROLE_REVOCATION_REVIEW_PROPOSAL
            and anchor_state is not PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
        ):
            bad(f"ROLE_REVOCATION_REVIEW_PROPOSAL requires {slot_field} anchor_state==FORMAL_ANCHOR_PRESENT.")
    return errs


def _validate_leader_rule_slot_output(
    raw_output: object,
    *,
    mainline_id: str,
    study_version: str,
    leader_anchor_state: PriorRoleAnchorState,
    factual_layer: E2FactualEvidenceLayer,
) -> tuple[LeaderFourStateStudy | None, tuple[RoleCandidateProposal, ...], tuple[Diagnostic, ...], list[Diagnostic]]:
    errs: list[Diagnostic] = []

    def bad(msg: str) -> None:
        errs.append(
            Diagnostic(
                code=M10_INVARIANT_VIOLATION,
                field="leader_rule_slot",
                key=(mainline_id,),
                message=msg,
            )
        )

    if not isinstance(raw_output, tuple) or len(raw_output) != 3:
        bad("leader_rule_slot must return a 3-tuple (LeaderFourStateStudy, proposals, diagnostics).")
        return None, (), (), errs

    study, proposals, slot_diags = raw_output
    if not isinstance(study, LeaderFourStateStudy):
        bad(f"leader_rule_slot[0] must be LeaderFourStateStudy, got {type(study).__name__}.")
        return None, (), (), errs
    if not isinstance(slot_diags, (tuple, list)) or any(not isinstance(d, Diagnostic) for d in slot_diags):
        bad("leader_rule_slot[2] must be a sequence of Diagnostic.")
        return None, (), (), errs

    if not isinstance(study.study_status, ArtifactStatus) or study.study_status not in _ALLOWED_B3_SUB_STATUSES:
        bad(f"leader_rule_slot study_status {study.study_status!r} not in allowed B3 states.")
    if study.single_role_anchor_state is not leader_anchor_state:
        bad(f"leader_rule_slot single_role_anchor_state {study.single_role_anchor_state!r} != {leader_anchor_state!r}.")
    if study.prior_leader_stock_id != factual_layer.prior_formal_leader_stock_id:
        bad("leader_rule_slot prior_leader_stock_id disagrees with factual_evidence_layer.")
    if study.bound_to_m09_sentiment_axis is not False:
        bad("leader_rule_slot must set bound_to_m09_sentiment_axis=False (Owner R-c10).")
    if not isinstance(study.leader_four_state, LeaderFourState):
        bad(f"leader_rule_slot leader_four_state must be LeaderFourState, got {study.leader_four_state!r}.")
    else:
        lfs = study.leader_four_state
        st = study.study_status
        if leader_anchor_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT:
            if lfs in (LeaderFourState.NO_PRIOR_LEADER_LEGALLY, LeaderFourState.PRIOR_IDENTITY_UNKNOWN):
                bad(f"leader_rule_slot state {lfs.value} contradicts FORMAL_ANCHOR_PRESENT.")
            elif lfs is LeaderFourState.NOT_EVALUABLE_RULE_TBD:
                if st is not ArtifactStatus.NOT_EVALUABLE:
                    bad("NOT_EVALUABLE_RULE_TBD requires study_status=NOT_EVALUABLE.")
            elif lfs is LeaderFourState.INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY:
                if st is not ArtifactStatus.UNKNOWN:
                    bad("S4 (INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY) requires study_status=UNKNOWN.")
                if len(study.replacement_candidate_stock_ids) > 0:
                    bad("S4 must not fabricate replacement_candidate_stock_ids.")
            else:
                if st not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
                    bad(f"Leader state {lfs.value} requires study_status in {{COMPLETE, PARTIAL}}, got {st!r}.")
                if lfs is LeaderFourState.INVALIDATED_CONFIRMED_NO_REPLACEMENT and len(study.replacement_candidate_stock_ids) > 0:
                    bad("S3 (INVALIDATED_CONFIRMED_NO_REPLACEMENT) must not carry replacement_candidate_stock_ids.")
                if lfs is LeaderFourState.INVALIDATED_WITH_VALID_REPLACEMENT and (
                    len(study.invalidation_evidence_refs) < 1 or len(study.replacement_candidate_stock_ids) < 1
                ):
                    bad("S2 (INVALIDATED_WITH_VALID_REPLACEMENT) requires invalidation_evidence_refs and replacement_candidate_stock_ids.")
        else:
            # LEGALLY_NO_FORMAL_ANCHOR
            if lfs is LeaderFourState.NOT_EVALUABLE_RULE_TBD:
                if st is not ArtifactStatus.NOT_EVALUABLE:
                    bad("NOT_EVALUABLE_RULE_TBD requires study_status=NOT_EVALUABLE.")
            elif lfs is LeaderFourState.NO_PRIOR_LEADER_LEGALLY:
                if st not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN):
                    bad(f"NO_PRIOR_LEADER_LEGALLY requires study_status in {{COMPLETE, PARTIAL, UNKNOWN}}, got {st!r}.")
            else:
                bad(f"LEGALLY_NO_FORMAL_ANCHOR cannot emit prior-leader state {lfs.value}.")

    errs.extend(
        _validate_slot_proposals(
            proposals,
            slot_field="leader_rule_slot",
            mainline_id=mainline_id,
            study_version=study_version,
            expected_role_type=FormalRoleType.FORMAL_LEADER,
            allowed_kinds=_LEADER_SLOT_PROPOSAL_KINDS,
            anchor_state=leader_anchor_state,
            leader_four_state=study.leader_four_state if isinstance(study.leader_four_state, LeaderFourState) else None,
        )
    )
    if errs:
        return None, (), (), errs
    return study, tuple(proposals), tuple(slot_diags), errs


def _validate_zhongjun_rule_slot_output(
    raw_output: object,
    *,
    mainline_id: str,
    study_version: str,
    zhongjun_anchor_state: PriorRoleAnchorState,
    factual_layer: E2FactualEvidenceLayer,
    dual_role_sids: tuple[str, ...],
) -> tuple[ZhongjunContinuityStudy | None, tuple[RoleCandidateProposal, ...], tuple[Diagnostic, ...], list[Diagnostic]]:
    errs: list[Diagnostic] = []

    def bad(msg: str) -> None:
        errs.append(
            Diagnostic(
                code=M10_INVARIANT_VIOLATION,
                field="zhongjun_rule_slot",
                key=(mainline_id,),
                message=msg,
            )
        )

    if not isinstance(raw_output, tuple) or len(raw_output) != 3:
        bad("zhongjun_rule_slot must return a 3-tuple (ZhongjunContinuityStudy, proposals, diagnostics).")
        return None, (), (), errs

    study, proposals, slot_diags = raw_output
    if not isinstance(study, ZhongjunContinuityStudy):
        bad(f"zhongjun_rule_slot[0] must be ZhongjunContinuityStudy, got {type(study).__name__}.")
        return None, (), (), errs
    if not isinstance(slot_diags, (tuple, list)) or any(not isinstance(d, Diagnostic) for d in slot_diags):
        bad("zhongjun_rule_slot[2] must be a sequence of Diagnostic.")
        return None, (), (), errs

    if not isinstance(study.study_status, ArtifactStatus) or study.study_status not in _ALLOWED_B3_SUB_STATUSES:
        bad(f"zhongjun_rule_slot study_status {study.study_status!r} not in allowed B3 states.")
    if study.single_role_anchor_state is not zhongjun_anchor_state:
        bad(f"zhongjun_rule_slot single_role_anchor_state {study.single_role_anchor_state!r} != {zhongjun_anchor_state!r}.")
    if tuple(sorted(set(study.prior_zhongjun_stock_ids))) != factual_layer.prior_formal_zhongjun_stock_ids:
        bad("zhongjun_rule_slot prior_zhongjun_stock_ids disagrees with factual_evidence_layer.")
    if tuple(sorted(set(study.dual_role_stock_ids))) != dual_role_sids:
        bad("zhongjun_rule_slot dual_role_stock_ids disagrees with factual_evidence_layer.")
    if study.high_amount_members_not_zhongjun_verified is not True:
        bad("zhongjun_rule_slot must set high_amount_members_not_zhongjun_verified=True.")
    if not isinstance(study.continuity_state, ZhongjunContinuityState):
        bad(f"zhongjun_rule_slot continuity_state must be ZhongjunContinuityState, got {study.continuity_state!r}.")
    else:
        cs = study.continuity_state
        st = study.study_status
        if zhongjun_anchor_state is PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT:
            if cs in (ZhongjunContinuityState.NO_PRIOR_ZHONGJUN_LEGALLY, ZhongjunContinuityState.PRIOR_IDENTITY_UNKNOWN):
                bad(f"zhongjun_rule_slot state {cs.value} contradicts FORMAL_ANCHOR_PRESENT.")
            elif cs is ZhongjunContinuityState.NOT_EVALUABLE_RULE_TBD:
                if st is not ArtifactStatus.NOT_EVALUABLE:
                    bad("NOT_EVALUABLE_RULE_TBD requires study_status=NOT_EVALUABLE.")
            elif st is ArtifactStatus.NOT_EVALUABLE:
                bad(f"study_status=NOT_EVALUABLE requires NOT_EVALUABLE_RULE_TBD, got {cs.value}.")
        else:
            # LEGALLY_NO_FORMAL_ANCHOR
            if cs is ZhongjunContinuityState.NOT_EVALUABLE_RULE_TBD:
                if st is not ArtifactStatus.NOT_EVALUABLE:
                    bad("NOT_EVALUABLE_RULE_TBD requires study_status=NOT_EVALUABLE.")
            elif cs is ZhongjunContinuityState.NO_PRIOR_ZHONGJUN_LEGALLY:
                if st not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN):
                    bad(f"NO_PRIOR_ZHONGJUN_LEGALLY requires study_status in {{COMPLETE, PARTIAL, UNKNOWN}}, got {st!r}.")
            else:
                bad(f"LEGALLY_NO_FORMAL_ANCHOR cannot emit prior-zhongjun state {cs.value}.")

    errs.extend(
        _validate_slot_proposals(
            proposals,
            slot_field="zhongjun_rule_slot",
            mainline_id=mainline_id,
            study_version=study_version,
            expected_role_type=FormalRoleType.FORMAL_ZHONGJUN,
            allowed_kinds=_ZHONGJUN_SLOT_PROPOSAL_KINDS,
            anchor_state=zhongjun_anchor_state,
        )
    )
    if errs:
        return None, (), (), errs
    return study, tuple(proposals), tuple(slot_diags), errs


def _build_e2_factual_layer(
    *,
    rc08a_ref: str,
    rc08a_res: PreCycleRoleFactsResult,
    m09_ref: str,
    m09_view: M09SingleCycleView,
    supplementary_m03_refs: Sequence[str],
) -> E2FactualEvidenceLayer:
    if rc08a_res.channel_a_facts is not None:
        anchors = rc08a_res.channel_a_facts.prior_formal_role_anchors
        leader_state = anchors.leader_anchor_state
        leader_sid = anchors.formal_leader.stock_id if anchors.formal_leader is not None else None
        zhongjun_state = anchors.zhongjun_anchor_state
        zhongjun_sids = tuple(sorted({z.stock_id for z in anchors.formal_zhongjuns}))
    else:
        leader_state = PriorRoleAnchorState.IDENTITY_UNKNOWN
        leader_sid = None
        zhongjun_state = PriorRoleAnchorState.IDENTITY_UNKNOWN
        zhongjun_sids = ()

    assert m09_view.consumed_rc08a_pinned_version_ref is not None
    return E2FactualEvidenceLayer(
        rc08a_pinned_version_ref=rc08a_ref,
        rc08a_artifact_status=rc08a_res.artifact_status,
        prior_leader_anchor_state=leader_state,
        prior_formal_leader_stock_id=leader_sid,
        prior_zhongjun_anchor_state=zhongjun_state,
        prior_formal_zhongjun_stock_ids=zhongjun_sids,
        m09_e1_pinned_version_ref=m09_ref,
        m09_e1_consumed_rc08a_pinned_version_ref=m09_view.consumed_rc08a_pinned_version_ref,
        m09_e1_artifact_status=m09_view.artifact_status,
        m09_style_evidence_ref=m09_view.style_evidence_ref,
        m09_sentiment_axis_ref=m09_view.sentiment_axis_ref,
        m09_trend_axis_ref=m09_view.trend_axis_ref,
        m09_risk_axis_ref=m09_view.risk_axis_ref,
        supplementary_m03_refs=tuple(sorted(set(supplementary_m03_refs))),
    )


def run_post_cycle_role_study(
    request: PostCycleRoleStudyRequest,
    *,
    m01_port: M10M01FactReadPort,
    m12_history_port: M10M12FormalHistoryReadPort,
    m12_artifact_port: M10M12UpstreamArtifactReadPort,
    handover_port: M10M12HandoverPort | None = None,
    leader_rule_slot: M10LeaderStudyRuleSlot | None = None,
    zhongjun_rule_slot: M10ZhongjunStudyRuleSlot | None = None,
) -> M10PostCycleRunOutput:
    """Public Entrypoint E2 (RC-08b): Post-cycle role study & candidate proposals.

    Phase 1A default: leader_rule_slot=None, zhongjun_rule_slot=None (fail-closed
    NOT_EVALUABLE_RULE_TBD for unfrozen OPEN-M10-01/03/04). Zero M09 backwrite,
    zero S-leg invocation, zero formal role ruling, zero trading advice.
    """

    try:
        # C1 / P1: Request guard (zero upstream calls)
        p1_diags = _validate_request_p1(request)
        if p1_diags:
            return M10PostCycleRunOutput(
                artifact=None,
                job_status=ArtifactStatus.BLOCKED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
                handover_diagnostics=_dedup_and_sort_diagnostics(p1_diags),
            )

        # C2 / P2->P5: Calendar & AP-R7 Live/Scope admission
        adm = _run_shared_admission(
            request,
            m01_port=m01_port,
            m12_history_port=m12_history_port,
        )
        if adm.kind == "PRE_FAILED":
            return M10PostCycleRunOutput(
                artifact=None,
                job_status=ArtifactStatus.FAILED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
                handover_diagnostics=_dedup_and_sort_diagnostics(adm.diagnostics),
            )
        if adm.kind == "PRE_BLOCKED":
            return M10PostCycleRunOutput(
                artifact=None,
                job_status=ArtifactStatus.BLOCKED,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
                handover_diagnostics=_dedup_and_sort_diagnostics(adm.diagnostics),
            )

        study_version = derive_default_study_version(request)
        if adm.kind == "EARLY_ARTIFACT":
            reason_code = adm.diagnostics[0].code if adm.diagnostics else None
            draft = _build_e2_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=adm.scope_version,
                m09_consumed_rc08a_ref=None,
                live_admission_status=adm.artifact_status,
                artifact_status=adm.artifact_status,
                has_coexisting_ne=(adm.artifact_status is ArtifactStatus.NOT_EVALUABLE),
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, adm.artifact_status, reason_code),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=adm.diagnostics,
            )
            return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

        assert adm.scope_version is not None
        scope_version = adm.scope_version
        diags: list[Diagnostic] = list(adm.diagnostics)
        req_utc = request.cutoff_at.astimezone(timezone.utc)

        # C2 Stage B2: Read pinned RC-08a and pinned M09 E1 (read-only, zero M09 callback)
        rc08a_read: PinnedRC08aReadResult | None = None
        rc08a_exc: Exception | None = None
        try:
            rc08a_read = m12_artifact_port.read_pinned_rc08a_result(
                pinned_version_ref=request.rc08a_pinned_version_ref,
                purpose=request.purpose,
            )
        except Exception as exc:
            rc08a_exc = exc

        m09_read: PinnedM09E1ReadResult | None = None
        m09_exc: Exception | None = None
        try:
            m09_read = m12_artifact_port.read_pinned_m09_e1_result(
                pinned_version_ref=request.m09_e1_pinned_version_ref,
                purpose=request.purpose,
            )
        except Exception as exc:
            m09_exc = exc

        if rc08a_exc is not None:
            diags.append(
                Diagnostic(
                    code=M10_E2_UPSTREAM_READ_FAILED,
                    field="rc08a_pinned_version_ref",
                    key=(request.rc08a_pinned_version_ref,),
                    message=f"read_pinned_rc08a_result raised {type(rc08a_exc).__name__}: {rc08a_exc}",
                )
            )
            u_08a, rc08a_u4_ne = "U1", False
        else:
            u_08a, rc08a_u4_ne = _classify_rc08a_upstream(
                rc08a_read,
                request=request,
                scope_version=scope_version,
                req_utc=req_utc,
                diags=diags,
            )

        rc08a_res = rc08a_read.result if rc08a_read is not None else None
        if m09_exc is not None:
            diags.append(
                Diagnostic(
                    code=M10_E2_UPSTREAM_READ_FAILED,
                    field="m09_e1_pinned_version_ref",
                    key=(request.m09_e1_pinned_version_ref,),
                    message=f"read_pinned_m09_e1_result raised {type(m09_exc).__name__}: {m09_exc}",
                )
            )
            u_m09, m09_u4_ne = "U1", False
        else:
            u_m09, m09_u4_ne = _classify_m09_e1_upstream(
                m09_read,
                rc08a_result=rc08a_res,
                request=request,
                scope_version=scope_version,
                req_utc=req_utc,
                diags=diags,
            )

        m09_view = m09_read.result if m09_read is not None else None
        m09_consumed_ref = m09_view.consumed_rc08a_pinned_version_ref if m09_view is not None else None

        group_id, b2_status, b2_coexisting_ne, b2_pub = resolve_e2_b2_binding_state(
            u_08a=u_08a,
            u_m09=u_m09,
            rc08a_u4_coexisting_ne=rc08a_u4_ne,
            m09_u4_coexisting_ne=m09_u4_ne,
        )

        # Short-circuit G1..G12
        if b2_status is not None:
            assert b2_pub is not None
            factual_layer: E2FactualEvidenceLayer | None = None
            research_layer: E2ResearchJudgmentLayer | None = None
            isolated_view: IsolatedUnconfirmedCandidatesChannel | None = None
            open_disc: list[str] = []

            if b2_status in (ArtifactStatus.UNKNOWN, ArtifactStatus.NOT_EVALUABLE):
                assert rc08a_res is not None and m09_view is not None
                factual_layer = _build_e2_factual_layer(
                    rc08a_ref=request.rc08a_pinned_version_ref,
                    rc08a_res=rc08a_res,
                    m09_ref=request.m09_e1_pinned_version_ref,
                    m09_view=m09_view,
                    supplementary_m03_refs=(),
                )
                isolated_view = rc08a_res.channel_b_isolated_candidates
                open_disc.extend(rc08a_res.open_rule_disclosures)

            if b2_status is ArtifactStatus.UNKNOWN:
                assert factual_layer is not None
                diags.append(
                    Diagnostic(
                        code=M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS,
                        field="research_judgment_layer",
                        key=(request.target_mainline_id, group_id),
                        message="Upstream RC-08a or M09 E1 is UNKNOWN; R-c7 blocks all formal role candidate proposals.",
                    )
                )
                l_state_enum = (
                    LeaderFourState.PRIOR_IDENTITY_UNKNOWN
                    if factual_layer.prior_leader_anchor_state is PriorRoleAnchorState.IDENTITY_UNKNOWN
                    else None
                )
                z_state_enum = (
                    ZhongjunContinuityState.PRIOR_IDENTITY_UNKNOWN
                    if factual_layer.prior_zhongjun_anchor_state is PriorRoleAnchorState.IDENTITY_UNKNOWN
                    else None
                )
                dual_sids = tuple(
                    sorted(
                        ({factual_layer.prior_formal_leader_stock_id} if factual_layer.prior_formal_leader_stock_id else set())
                        & set(factual_layer.prior_formal_zhongjun_stock_ids)
                    )
                )
                research_layer = E2ResearchJudgmentLayer(
                    leader_four_state_study=LeaderFourStateStudy(
                        study_status=ArtifactStatus.UNKNOWN,
                        single_role_anchor_state=factual_layer.prior_leader_anchor_state,
                        leader_four_state=l_state_enum,
                        prior_leader_stock_id=factual_layer.prior_formal_leader_stock_id,
                        bound_to_m09_sentiment_axis=False,
                        reason_codes=(M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS,),
                    ),
                    zhongjun_continuity_study=ZhongjunContinuityStudy(
                        study_status=ArtifactStatus.UNKNOWN,
                        single_role_anchor_state=factual_layer.prior_zhongjun_anchor_state,
                        continuity_state=z_state_enum,
                        prior_zhongjun_stock_ids=factual_layer.prior_formal_zhongjun_stock_ids,
                        dual_role_stock_ids=dual_sids,
                        zero_limit_up_exempt_observed=False,
                        high_amount_members_not_zhongjun_verified=True,
                        reason_codes=(M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS,),
                    ),
                    role_candidate_proposals=(),
                    multi_mainline_isolation_audit=MultiMainlineIsolationAudit(
                        bound_mainline_id=request.target_mainline_id,
                        cross_mainline_role_inference_applied=False,
                        pool_eligibility_mutated=False,
                    ),
                )
            elif b2_status is ArtifactStatus.NOT_EVALUABLE:
                diags.append(
                    Diagnostic(
                        code=M10_E2_UPSTREAM_NOT_EVALUABLE,
                        field="admission_and_binding",
                        key=(request.target_mainline_id, group_id),
                        message="Pinned upstream RC-08a or M09 E1 is NOT_EVALUABLE; E2 fails closed with zero proposals.",
                    )
                )

            primary_reason = _pick_primary_reason_code(b2_status, diags)
            draft = _build_e2_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                m09_consumed_rc08a_ref=m09_consumed_ref,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=b2_status,
                has_coexisting_ne=b2_coexisting_ne,
                digest_pub=b2_pub,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, b2_status, primary_reason),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                ),
                diagnostics=diags,
                factual_evidence_layer=factual_layer,
                research_judgment_layer=research_layer,
                isolated_candidates=isolated_view,
                open_disclosures=open_disc,
            )
            return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

        # Stage B3 (G13: U6 x U6): Optional supplementary M03 bindings check (E2-SUPP-FAIL / E2-SUPP-BLOCK)
        assert rc08a_res is not None and m09_view is not None
        supp_m03_refs: list[str] = []
        for binding in sorted(request.supplementary_m03_bindings, key=lambda b: b.stock_id):
            supp_m03_refs.append(binding.m03_pinned_version_ref)
            try:
                m03_read = m12_artifact_port.read_pinned_m03_stock_result(
                    pinned_version_ref=binding.m03_pinned_version_ref,
                    stock_id=binding.stock_id,
                    purpose=request.purpose,
                )
            except Exception as exc:
                diags.append(
                    Diagnostic(
                        code=M10_M03_READ_FAILED,
                        field="supplementary_m03_bindings",
                        key=(binding.stock_id, binding.m03_pinned_version_ref),
                        message=f"Supplementary M03 read raised {type(exc).__name__}: {exc}",
                    )
                )
                draft = _build_e2_early_artifact(
                    request=request,
                    study_version=study_version,
                    scope_version=scope_version,
                    m09_consumed_rc08a_ref=m09_consumed_ref,
                    live_admission_status=ArtifactStatus.COMPLETE,
                    artifact_status=ArtifactStatus.FAILED,
                    has_coexisting_ne=False,
                    digest_pub=PublishEligibility.WITHHELD,
                    stage_statuses=(
                        ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.FAILED, M10_M03_READ_FAILED),
                        ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                    ),
                    diagnostics=diags,
                    m03_refs=supp_m03_refs,
                )
                return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

            if (
                m03_read is None
                or m03_read.read_status is ArtifactStatus.FAILED
                or (m03_read.result is not None and m03_read.result.artifact_status is ArtifactStatus.FAILED)
            ):
                if m03_read is not None:
                    diags.extend(m03_read.diagnostics)
                diags.append(
                    Diagnostic(
                        code=M10_M03_READ_FAILED,
                        field="supplementary_m03_bindings",
                        key=(binding.stock_id, binding.m03_pinned_version_ref),
                        message="Supplementary pinned M03 stock result returned FAILED.",
                    )
                )
                draft = _build_e2_early_artifact(
                    request=request,
                    study_version=study_version,
                    scope_version=scope_version,
                    m09_consumed_rc08a_ref=m09_consumed_ref,
                    live_admission_status=ArtifactStatus.COMPLETE,
                    artifact_status=ArtifactStatus.FAILED,
                    has_coexisting_ne=False,
                    digest_pub=PublishEligibility.WITHHELD,
                    stage_statuses=(
                        ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.FAILED, M10_M03_READ_FAILED),
                        ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                    ),
                    diagnostics=diags,
                    m03_refs=supp_m03_refs,
                )
                return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

            diags.extend(m03_read.diagnostics)
            m03_st, _, _ = _validate_pinned_m03_read(
                m03_read,
                binding=binding,
                expected_trade_date=request.trade_date,
                req_utc=req_utc,
                diags=diags,
            )
            if m03_st is ArtifactStatus.BLOCKED:
                reason = _pick_primary_reason_code(ArtifactStatus.BLOCKED, diags)
                draft = _build_e2_early_artifact(
                    request=request,
                    study_version=study_version,
                    scope_version=scope_version,
                    m09_consumed_rc08a_ref=m09_consumed_ref,
                    live_admission_status=ArtifactStatus.COMPLETE,
                    artifact_status=ArtifactStatus.BLOCKED,
                    has_coexisting_ne=False,
                    digest_pub=PublishEligibility.WITHHELD,
                    stage_statuses=(
                        ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.BLOCKED, reason),
                        ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                    ),
                    diagnostics=diags,
                    m03_refs=supp_m03_refs,
                )
                return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

        # C5: Assemble factual_evidence_layer verbatim & route strictly by single-role anchor states
        factual_layer = _build_e2_factual_layer(
            rc08a_ref=request.rc08a_pinned_version_ref,
            rc08a_res=rc08a_res,
            m09_ref=request.m09_e1_pinned_version_ref,
            m09_view=m09_view,
            supplementary_m03_refs=supp_m03_refs,
        )
        leader_anchor_state = factual_layer.prior_leader_anchor_state
        zhongjun_anchor_state = factual_layer.prior_zhongjun_anchor_state
        dual_role_sids = tuple(
            sorted(
                ({factual_layer.prior_formal_leader_stock_id} if factual_layer.prior_formal_leader_stock_id else set())
                & set(factual_layer.prior_formal_zhongjun_stock_ids)
            )
        )

        open_disclosures: list[str] = list(rc08a_res.open_rule_disclosures)

        # Leader single-role independent study
        leader_unfrozen = leader_rule_slot is None
        if leader_unfrozen:
            leader_study = LeaderFourStateStudy(
                study_status=ArtifactStatus.NOT_EVALUABLE,
                single_role_anchor_state=leader_anchor_state,
                leader_four_state=LeaderFourState.NOT_EVALUABLE_RULE_TBD,
                prior_leader_stock_id=factual_layer.prior_formal_leader_stock_id,
                replacement_candidate_stock_ids=(),
                invalidation_evidence_refs=(),
                bound_to_m09_sentiment_axis=False,
                reason_codes=(M10_STUDY_RULE_TBD,),
            )
            leader_proposals: tuple[RoleCandidateProposal, ...] = ()
            open_disclosures.extend((OPEN_DISCLOSURE_M10_01, OPEN_DISCLOSURE_M10_04))
        else:
            assert leader_rule_slot is not None
            try:
                raw_leader = leader_rule_slot.evaluate_leader_study(
                    mainline_id=request.target_mainline_id,
                    trade_date=request.trade_date,
                    study_version=study_version,
                    leader_anchor_state=leader_anchor_state,
                    factual_evidence=factual_layer,
                    rc08a_result=rc08a_res,
                    m09_e1_view=m09_view,
                )
            except Exception as exc:
                diags.append(
                    Diagnostic(
                        code=M10_INTERNAL_ENGINE_FAILED,
                        field="leader_rule_slot",
                        key=(request.target_mainline_id,),
                        message=f"leader_rule_slot raised {type(exc).__name__}: {exc}",
                    )
                )
                draft = _build_e2_early_artifact(
                    request=request,
                    study_version=study_version,
                    scope_version=scope_version,
                    m09_consumed_rc08a_ref=m09_consumed_ref,
                    live_admission_status=ArtifactStatus.COMPLETE,
                    artifact_status=ArtifactStatus.FAILED,
                    has_coexisting_ne=False,
                    digest_pub=PublishEligibility.WITHHELD,
                    stage_statuses=(
                        ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.FAILED, M10_INTERNAL_ENGINE_FAILED),
                        ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                    ),
                    diagnostics=diags,
                    m03_refs=supp_m03_refs,
                )
                return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

            val_leader, leader_proposals, l_diags, l_slot_errs = _validate_leader_rule_slot_output(
                raw_leader,
                mainline_id=request.target_mainline_id,
                study_version=study_version,
                leader_anchor_state=leader_anchor_state,
                factual_layer=factual_layer,
            )
            if l_slot_errs or val_leader is None:
                diags.extend(l_slot_errs)
                draft = _build_e2_early_artifact(
                    request=request,
                    study_version=study_version,
                    scope_version=scope_version,
                    m09_consumed_rc08a_ref=m09_consumed_ref,
                    live_admission_status=ArtifactStatus.COMPLETE,
                    artifact_status=ArtifactStatus.FAILED,
                    has_coexisting_ne=False,
                    digest_pub=PublishEligibility.WITHHELD,
                    stage_statuses=(
                        ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.FAILED, M10_INVARIANT_VIOLATION),
                        ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.FAILED, M10_INVARIANT_VIOLATION),
                    ),
                    diagnostics=diags,
                    m03_refs=supp_m03_refs,
                )
                return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)
            leader_study = val_leader
            diags.extend(l_diags)

        # Zhongjun single-role independent study
        zhongjun_unfrozen = zhongjun_rule_slot is None
        if zhongjun_unfrozen:
            zhongjun_study = ZhongjunContinuityStudy(
                study_status=ArtifactStatus.NOT_EVALUABLE,
                single_role_anchor_state=zhongjun_anchor_state,
                continuity_state=ZhongjunContinuityState.NOT_EVALUABLE_RULE_TBD,
                prior_zhongjun_stock_ids=factual_layer.prior_formal_zhongjun_stock_ids,
                dual_role_stock_ids=dual_role_sids,
                zero_limit_up_exempt_observed=False,
                high_amount_members_not_zhongjun_verified=True,
                evidence_refs=(),
                reason_codes=(M10_STUDY_RULE_TBD,),
            )
            zhongjun_proposals: tuple[RoleCandidateProposal, ...] = ()
            open_disclosures.extend((OPEN_DISCLOSURE_M10_03, OPEN_DISCLOSURE_M10_04))
        else:
            assert zhongjun_rule_slot is not None
            try:
                raw_zhongjun = zhongjun_rule_slot.evaluate_zhongjun_study(
                    mainline_id=request.target_mainline_id,
                    trade_date=request.trade_date,
                    study_version=study_version,
                    zhongjun_anchor_state=zhongjun_anchor_state,
                    factual_evidence=factual_layer,
                    rc08a_result=rc08a_res,
                    m09_e1_view=m09_view,
                )
            except Exception as exc:
                diags.append(
                    Diagnostic(
                        code=M10_INTERNAL_ENGINE_FAILED,
                        field="zhongjun_rule_slot",
                        key=(request.target_mainline_id,),
                        message=f"zhongjun_rule_slot raised {type(exc).__name__}: {exc}",
                    )
                )
                draft = _build_e2_early_artifact(
                    request=request,
                    study_version=study_version,
                    scope_version=scope_version,
                    m09_consumed_rc08a_ref=m09_consumed_ref,
                    live_admission_status=ArtifactStatus.COMPLETE,
                    artifact_status=ArtifactStatus.FAILED,
                    has_coexisting_ne=False,
                    digest_pub=PublishEligibility.WITHHELD,
                    stage_statuses=(
                        ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.FAILED, M10_INTERNAL_ENGINE_FAILED),
                        ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
                    ),
                    diagnostics=diags,
                    m03_refs=supp_m03_refs,
                )
                return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

            val_zhongjun, zhongjun_proposals, z_diags, z_slot_errs = _validate_zhongjun_rule_slot_output(
                raw_zhongjun,
                mainline_id=request.target_mainline_id,
                study_version=study_version,
                zhongjun_anchor_state=zhongjun_anchor_state,
                factual_layer=factual_layer,
                dual_role_sids=dual_role_sids,
            )
            if z_slot_errs or val_zhongjun is None:
                diags.extend(z_slot_errs)
                draft = _build_e2_early_artifact(
                    request=request,
                    study_version=study_version,
                    scope_version=scope_version,
                    m09_consumed_rc08a_ref=m09_consumed_ref,
                    live_admission_status=ArtifactStatus.COMPLETE,
                    artifact_status=ArtifactStatus.FAILED,
                    has_coexisting_ne=False,
                    digest_pub=PublishEligibility.WITHHELD,
                    stage_statuses=(
                        ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                        ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.FAILED, M10_INVARIANT_VIOLATION),
                        ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.FAILED, M10_INVARIANT_VIOLATION),
                    ),
                    diagnostics=diags,
                    m03_refs=supp_m03_refs,
                )
                return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)
            zhongjun_study = val_zhongjun
            diags.extend(z_diags)

        # Cross-slot duplicate proposal_id check (fail-closed)
        all_slot_proposals = (*leader_proposals, *zhongjun_proposals)
        if len({p.proposal_id for p in all_slot_proposals}) != len(all_slot_proposals):
            diags.append(
                Diagnostic(
                    code=M10_INVARIANT_VIOLATION,
                    field="role_candidate_proposals",
                    key=(request.target_mainline_id,),
                    message="Duplicate proposal_id returned by rule slots.",
                )
            )
            draft = _build_e2_early_artifact(
                request=request,
                study_version=study_version,
                scope_version=scope_version,
                m09_consumed_rc08a_ref=m09_consumed_ref,
                live_admission_status=ArtifactStatus.COMPLETE,
                artifact_status=ArtifactStatus.FAILED,
                has_coexisting_ne=False,
                digest_pub=PublishEligibility.WITHHELD,
                stage_statuses=(
                    ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
                    ComponentStatusRecord(M10StageId.POST_CYCLE_STUDY, ArtifactStatus.FAILED, M10_INVARIANT_VIOLATION),
                    ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.FAILED, M10_INVARIANT_VIOLATION),
                ),
                diagnostics=diags,
                m03_refs=supp_m03_refs,
            )
            return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

        if leader_unfrozen and zhongjun_unfrozen:
            diags.append(
                Diagnostic(
                    code=M10_STUDY_RULE_TBD,
                    field="research_judgment_layer",
                    key=(request.target_mainline_id,),
                    message="OPEN-M10-01/03/04 rules are unfrozen; leader four-state and zhongjun continuity marked NOT_EVALUABLE.",
                )
            )
        elif leader_unfrozen:
            diags.append(
                Diagnostic(
                    code=M10_STUDY_RULE_TBD,
                    field="leader_four_state_study",
                    key=(request.target_mainline_id,),
                    message="OPEN-M10-01/04 rules are unfrozen; leader four-state marked NOT_EVALUABLE.",
                )
            )
        elif zhongjun_unfrozen:
            diags.append(
                Diagnostic(
                    code=M10_STUDY_RULE_TBD,
                    field="zhongjun_continuity_study",
                    key=(request.target_mainline_id,),
                    message="OPEN-M10-03/04 rules are unfrozen; zhongjun continuity marked NOT_EVALUABLE.",
                )
            )

        # 32-cell L_res x Z_res merge
        upstream_both_complete = (
            rc08a_res.artifact_status is ArtifactStatus.COMPLETE
            and m09_view.artifact_status is ArtifactStatus.COMPLETE
        )
        artifact_status, has_coexisting_ne, digest_pub = resolve_e2_b3_study_state(
            l_res=leader_study.study_status,
            z_res=zhongjun_study.study_status,
            upstream_both_complete=upstream_both_complete,
            invariants_passed=True,
        )

        # Whole-artifact proposal hard gate (Contract §3.2(2)(3), U-M10-12(b), U-M10-14(b))
        proposals_allowed = (
            artifact_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            and leader_study.study_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            and zhongjun_study.study_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
        )
        if proposals_allowed:
            combined_proposals = tuple(
                sorted(
                    (*leader_proposals, *zhongjun_proposals),
                    key=lambda p: (
                        p.proposal_kind.value,
                        p.target_role_type.value,
                        p.stock_id,
                        p.proposal_id,
                    ),
                )
            )
        else:
            combined_proposals = ()
            if artifact_status is ArtifactStatus.UNKNOWN:
                diags.append(
                    Diagnostic(
                        code=M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS,
                        field="role_candidate_proposals",
                        key=(request.target_mainline_id,),
                        message="Whole-artifact status is UNKNOWN (R-c7 / E2-P3); role_candidate_proposals forced empty.",
                    )
                )

        research_layer = E2ResearchJudgmentLayer(
            leader_four_state_study=leader_study,
            zhongjun_continuity_study=zhongjun_study,
            role_candidate_proposals=combined_proposals,
            multi_mainline_isolation_audit=MultiMainlineIsolationAudit(
                bound_mainline_id=request.target_mainline_id,
                cross_mainline_role_inference_applied=False,
                pool_eligibility_mutated=False,
            ),
        )

        primary_reason = _pick_primary_reason_code(artifact_status, diags)
        stage_statuses = (
            ComponentStatusRecord(M10StageId.REQUEST_GUARD, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(M10StageId.ADMISSION_AND_BINDING, ArtifactStatus.COMPLETE),
            ComponentStatusRecord(
                M10StageId.POST_CYCLE_STUDY,
                artifact_status,
                primary_reason if artifact_status is not ArtifactStatus.COMPLETE else None,
            ),
            ComponentStatusRecord(M10StageId.INVARIANT_AND_HANDOVER, ArtifactStatus.COMPLETE),
        )

        draft = PostCycleRoleStudyResult(
            entry_kind=M10EntryKind.E2_POST_CYCLE_ROLE_STUDY,
            study_version=study_version,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            read_semantics=READ_SEMANTICS_PHASE1A,
            mainline_id=request.target_mainline_id,
            live_snapshot_version=request.live_snapshot_version,
            scope_version=scope_version,
            rc08a_pinned_version_ref=request.rc08a_pinned_version_ref,
            m09_e1_pinned_version_ref=request.m09_e1_pinned_version_ref,
            m09_e1_consumed_rc08a_pinned_version_ref=m09_consumed_ref,
            m03_pinned_version_refs=tuple(sorted(set(supp_m03_refs))),
            live_admission_status=ArtifactStatus.COMPLETE,
            factual_evidence_layer=factual_layer,
            research_judgment_layer=research_layer,
            isolated_unconfirmed_candidates_view=rc08a_res.channel_b_isolated_candidates,
            m09_cycle_dependency=M09CycleDependency.PINNED_E1_READ_ONLY,
            backwrite_to_m09=False,
            s_leg_invoked=False,
            is_formal_role_ruling=False,
            formal_cmd_triggered=False,
            trading_advice_generated=False,
            artifact_status=artifact_status,
            has_coexisting_not_evaluable=has_coexisting_ne,
            digest_publish_eligibility=digest_pub,
            publish_eligibility=digest_pub,
            component_statuses=stage_statuses,
            open_rule_disclosures=tuple(sorted(set(open_disclosures))),
            diagnostics=_dedup_and_sort_diagnostics(diags),
            content_digest="",
            digest_schema_version=DIGEST_SCHEMA_VERSION,
        )
        return _finalize_and_handover_e2(draft, request=request, handover_port=handover_port)

    except Exception as exc:
        return M10PostCycleRunOutput(
            artifact=None,
            job_status=ArtifactStatus.FAILED,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.WITHHELD,
            pinned_version_ref=None,
            handover_diagnostics=(
                Diagnostic(
                    code=M10_INTERNAL_ENGINE_FAILED,
                    field="m10_e2_engine",
                    message=f"Unhandled internal engine exception: {type(exc).__name__}: {exc}",
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Concrete Public Service Facade (M10RoleResearchService)
# ---------------------------------------------------------------------------


class M10RoleResearchEngine(M10RoleResearchService):
    """Concrete M10 service exposing two independent public entrypoints (RC-08a / RC-08b)."""

    def __init__(
        self,
        *,
        m01_port: M10M01FactReadPort,
        m12_history_port: M10M12FormalHistoryReadPort,
        m12_artifact_port: M10M12UpstreamArtifactReadPort,
        handover_port: M10M12HandoverPort | None = None,
        leader_rule_slot: M10LeaderStudyRuleSlot | None = None,
        zhongjun_rule_slot: M10ZhongjunStudyRuleSlot | None = None,
    ) -> None:
        self._m01_port = m01_port
        self._m12_history_port = m12_history_port
        self._m12_artifact_port = m12_artifact_port
        self._handover_port = handover_port
        self._leader_rule_slot = leader_rule_slot
        self._zhongjun_rule_slot = zhongjun_rule_slot

    def run_pre_cycle_role_facts(
        self,
        request: PreCycleRoleFactsRequest,
    ) -> M10PreCycleRunOutput:
        return run_pre_cycle_role_facts(
            request,
            m01_port=self._m01_port,
            m12_history_port=self._m12_history_port,
            m12_artifact_port=self._m12_artifact_port,
            handover_port=self._handover_port,
        )

    def run_post_cycle_role_study(
        self,
        request: PostCycleRoleStudyRequest,
    ) -> M10PostCycleRunOutput:
        return run_post_cycle_role_study(
            request,
            m01_port=self._m01_port,
            m12_history_port=self._m12_history_port,
            m12_artifact_port=self._m12_artifact_port,
            handover_port=self._handover_port,
            leader_rule_slot=self._leader_rule_slot,
            zhongjun_rule_slot=self._zhongjun_rule_slot,
        )
