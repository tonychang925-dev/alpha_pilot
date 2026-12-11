"""Pure M09 Mainline Cycle State Study engine (Contract v0.1.1, Design v0.1.1).

Five independent, physically isolated public entrypoints:
- E1 (RC-09a): Single mainline daily multi-axis cycle state & physical evidence/belief split
- E2 (RC-09b): Cross-live-mainline read-only comparison (4 minimum admission criteria, zero backwrite)
- E3 (RC-10-R1): Independent structural fade study (D-6 3-layer non-true, Ruling 3 pierce-only, Form B 4-dim)
- E4 (RC-10-R2): Independent sentiment fade study (exact integer >=50% + Tony lock, Path B basis/denom guards, R2-P1b M02 isolation)
- E5 (RC-11): Read-only mainline persistence statistics (gap/sandwich interruption, version conflict precedence)

Internal logical decomposition C1-C8:
- C1: Public request validation, entry routing & forbidden-input interception
- C2: AP-R7 Live/Scope admission & SSE calendar verification
- C3: Minimal per-entry upstream ingestion (zero redundant dependencies)
- C4 / C5 / C6-R1 / C6-R2 / C7: Five independent deterministic core engines
- C8: Six-group invariant guard, M09-DIGEST-v1 SHA-256 packaging & M12 append-only handover

Zero SQL, zero database connections, zero LLM calls, zero fallback/mock/stub logic,
zero formal business rulings/CMD writes, and strict Phase 1A CURRENT_READ enforcement.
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
from core.contracts.m09 import (
    ALLOWED_CALENDAR_EXCHANGES,
    BELIEF_PROXY_USAGE_MODE,
    DEPENDENCY_NONE,
    DIGEST_SCHEMA_VERSION,
    E1_DEFAULT_OPEN_DISCLOSURES,
    E2_DEFAULT_OPEN_DISCLOSURES,
    E3_DEFAULT_OPEN_DISCLOSURES,
    E4_DEFAULT_OPEN_DISCLOSURES,
    E5_DEFAULT_OPEN_DISCLOSURES,
    EXTERNAL_REFERENCE_MODE,
    F10_RETIRED_STATUS,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    FORBIDDEN_INPUT_TOKENS,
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
    M09_F10_SOURCE_RETIRED,
    M09_FORBIDDEN_INPUT_DETECTED,
    M09_INTERNAL_ENGINE_FAILED,
    M09_INVALID_CUTOFF,
    M09_INVALID_REQUEST_CONTEXT,
    M09_INVARIANT_VIOLATION,
    M09_LIVE_OR_SCOPE_UNKNOWN,
    M09_LIVE_SNAPSHOT_READ_FAILED,
    M09_M01_DF07_BLOCKED,
    M09_M12_SAVE_FAILED,
    M09_MARKET_CLOSED,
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
    M09_UPSTREAM_UNPINNED_OR_MISMATCH,
    M09_ZERO_LIVE_DAY,
    M10_POST_STAGE_FORBIDDEN,
    M10_PRE_STAGE_ALLOWED,
    READ_SEMANTICS_PHASE1A,
    BeliefRefStatus,
    CalendarDayView,
    ComparisonDimensionEvidence,
    CrossMainlineComparisonRequest,
    CrossMainlineComparisonResult,
    ExcludedOrMissingMainlineDisclosure,
    FadeR1StructuralRequest,
    FadeR1StructuralResult,
    FadeR2SentimentRequest,
    FadeR2SentimentResult,
    FormalZhongjunAnchorRef,
    GapDayAuditEntry,
    HistoricalE1DaySlice,
    HistoricalE1SeriesReadResult,
    HistoryDayRecordClass,
    IsolatedUnconfirmedCandidatesRef,
    LeaderAnchorStatus,
    LeaderFourState,
    LiveAdmissionStatus,
    LiveScopeEntryView,
    M01M09FactReadPort,
    M01MainlineFactsView,
    M02MarketEnvView,
    M03TechnicalEvidenceView,
    M09Artifact,
    M09E1PureInputs,
    M09E2PureInputs,
    M09E3PureInputs,
    M09E4PureInputs,
    M09E5PureInputs,
    M09EntryKind,
    M09HandoverReceipt,
    M09PublicEntryPort,
    M09RunOutput,
    M10PreRoleFactsView,
    M12M09AssetReadPort,
    M12M09HandoverPort,
    MainlinePersistenceRequest,
    MainlinePersistenceResult,
    MarketEnvAxisView,
    OptionalBeliefAssetView,
    OptionalTransitionComparisonView,
    OptionalTransitionStatus,
    ParticipatingMainlineRef,
    PersistenceMetricValue,
    PinnedE1ReadResult,
    PinnedLiveSnapshotReadResult,
    PrimacyComparisonFacts,
    PrimacyComparisonRow,
    R1FormAEvidence,
    R1FormAStructuralState,
    R1FormBObservation,
    R1FormBObservationState,
    R1FormCPierceOnlyObservation,
    R1NextStepAuthority,
    R1SignalLayer,
    R2ConfirmationAuthority,
    R2CoverageAudit,
    R2CoverageState,
    R2PathAResult,
    R2PathBResult,
    R2PathBState,
    R2SignalLayer,
    RiskAxisView,
    SectionStatusEntry,
    SentimentAxisView,
    SingleLineStyleAxisView,
    SingleMainlineBeliefLayer,
    SingleMainlineCycleRequest,
    SingleMainlineCycleResult,
    SingleMainlineEvidenceLayer,
    SingleMainlineMultiAxisState,
    StrengthPersistenceStats,
    StyleComparisonRow,
    TrendAxisView,
    ZhongjunAnchorSetStatus,
    ZhongjunThreeTierEvidence,
)


# ---------------------------------------------------------------------------
# Status Total Order, Time, Decimal & Canonicalization Helpers (Contract §4.1)
# ---------------------------------------------------------------------------

STATUS_SEVERITY: Mapping[ArtifactStatus, int] = {
    ArtifactStatus.COMPLETE: 1,
    ArtifactStatus.PARTIAL: 2,
    ArtifactStatus.NOT_EVALUABLE: 3,
    ArtifactStatus.UNKNOWN: 4,
    ArtifactStatus.BLOCKED: 5,
    ArtifactStatus.FAILED: 6,
}

_DECIMAL_CTX = Context(prec=28, rounding=ROUND_HALF_EVEN)
_QUANT_8 = Decimal("0.00000001")

_ENTRY_SHORT: Mapping[M09EntryKind, str] = {
    M09EntryKind.E1_SINGLE_CYCLE: "e1",
    M09EntryKind.E2_CROSS_COMPARISON: "e2",
    M09EntryKind.E3_FADE_R1: "e3",
    M09EntryKind.E4_FADE_R2: "e4",
    M09EntryKind.E5_PERSISTENCE: "e5",
}

_PUBLISHABLE_ALLOWED: frozenset[PublishEligibility] = frozenset(
    {PublishEligibility.PUBLISHABLE, PublishEligibility.PUBLISHABLE_WITH_LIMITS}
)

_FORBIDDEN_CORE_DEP_MARKERS: tuple[str, ...] = (
    "m09-e1-",
    "m09_e1",
    "m09:e1",
    "rc-08b",
    "rc_08b",
    "m10-e2",
    "m10b",
    "prior_cycle",
    "fade_lock",
    "cumulative_level",
)


def max_artifact_status(*statuses: ArtifactStatus) -> ArtifactStatus:
    """Return unique supremum in strict 6-state total order."""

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


def check_cutoff_not_after(upstream_cutoff: datetime, request_cutoff: datetime) -> bool:
    """Verify UTC-normalized causal non-inversion: upstream.cutoff_at <= request.cutoff_at."""

    if not is_valid_aware_datetime(upstream_cutoff) or not is_valid_aware_datetime(
        request_cutoff
    ):
        return False
    return upstream_cutoff.astimezone(timezone.utc) <= request_cutoff.astimezone(
        timezone.utc
    )


def _is_non_empty_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def is_forbidden_implicit_version(token: str | None) -> bool:
    if token is None or not isinstance(token, str):
        return True
    stripped = token.strip()
    if stripped == "":
        return True
    return stripped.lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS


def _strip_decimal_trailing_zeros(d: Decimal) -> str:
    if not d.is_finite():
        raise ValueError(f"non-finite decimal: {d!r}")
    if d == 0:
        return "0"
    formatted = format(d, "f")
    if "." in formatted:
        formatted = formatted.rstrip("0").rstrip(".")
    return "0" if formatted in ("", "-0") else formatted


def format_decimal_ratio(numerator: int, denominator: int) -> str:
    """Compute exact 28-digit ROUND_HALF_EVEN ratio quantized to 8 dp for display & digest ONLY."""

    if denominator <= 0:
        raise ValueError("denominator must be positive")
    raw = _DECIMAL_CTX.divide(Decimal(numerator), Decimal(denominator))
    quantized = raw.quantize(_QUANT_8, context=_DECIMAL_CTX)
    return _strip_decimal_trailing_zeros(quantized)


def normalize_decimal_str(raw: str | None) -> str | None:
    """Normalize pass-through decimal string without losing exact precision or emitting sci-notation."""

    if raw is None:
        return None
    if not isinstance(raw, str) or raw.strip() == "":
        return None
    try:
        parsed = Decimal(raw.strip())
    except InvalidOperation:
        return None
    if not parsed.is_finite():
        return None
    return _strip_decimal_trailing_zeros(parsed)


def _canonical_json(obj: Any) -> str:
    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _dedup_sort_strs(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(sorted(set(items)))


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


def _serialize_cutoff_for_digest(dt: datetime) -> str:
    if is_valid_aware_datetime(dt):
        return to_utc_micro_iso(dt)
    return dt.isoformat()


def _serialize_comparison_dim(dim: ComparisonDimensionEvidence) -> dict[str, Any]:
    return {
        "basis_id": dim.basis_id,
        "evidence_ref": dim.evidence_ref,
        "reason_codes": sorted(set(dim.reason_codes)),
        "status": dim.status.value,
        "value_str": dim.value_str,
    }


# ---------------------------------------------------------------------------
# Deterministic Version Identity & M09-DIGEST-v1 (Contract §4.1 & §4.2)
# ---------------------------------------------------------------------------


def derive_study_version(
    request: (
        SingleMainlineCycleRequest
        | CrossMainlineComparisonRequest
        | FadeR1StructuralRequest
        | FadeR2SentimentRequest
        | MainlinePersistenceRequest
    ),
) -> str:
    """Return explicit study_version or deterministic m09-{entry}-{YYYYMMDD}-{scope}-{fp16}."""

    if request.study_version is not None and request.study_version.strip() != "":
        return request.study_version

    cutoff_norm = _serialize_cutoff_for_digest(request.cutoff_at)
    seed: dict[str, Any] = {
        "cutoff_at": cutoff_norm,
        "entry_kind": request.entry_kind.value,
        "exchange": request.exchange,
        "live_snapshot_version": request.live_snapshot_version,
        "read_semantics": request.read_semantics,
        "rule_version": request.rule_version,
        "trade_date": request.trade_date.isoformat(),
    }

    if isinstance(request, SingleMainlineCycleRequest):
        scope_key = request.mainline_id.strip() or "invalid"
        seed.update(
            {
                "m02_pinned_version_ref": request.m02_pinned_version_ref,
                "m03_pinned_version_ref": request.m03_pinned_version_ref,
                "m06_pinned_version_ref": request.m06_pinned_version_ref,
                "m07_pinned_version_ref": request.m07_pinned_version_ref,
                "m10_pre_pinned_version_ref": request.m10_pre_pinned_version_ref,
                "mainline_id": request.mainline_id,
            }
        )
    elif isinstance(request, CrossMainlineComparisonRequest):
        scope_key = "cross"
        seed.update(
            {
                "m02_pinned_version_ref": request.m02_pinned_version_ref,
                "pinned_e1_version_refs": sorted(set(request.pinned_e1_version_refs)),
            }
        )
    elif isinstance(request, FadeR1StructuralRequest):
        scope_key = request.mainline_id.strip() or "invalid"
        seed.update(
            {
                "m03_pinned_version_ref": request.m03_pinned_version_ref,
                "mainline_id": request.mainline_id,
            }
        )
    elif isinstance(request, FadeR2SentimentRequest):
        scope_key = request.mainline_id.strip() or "invalid"
        seed.update(
            {
                "m02_pinned_version_ref": request.m02_pinned_version_ref,
                "mainline_id": request.mainline_id,
            }
        )
    elif isinstance(request, MainlinePersistenceRequest):
        scope_key = request.mainline_id.strip() or "invalid"
        refs_norm: list[list[str]] | None
        if request.pinned_e1_refs_by_date is None:
            refs_norm = None
        else:
            refs_norm = [
                [d.isoformat(), ref]
                for d, ref in sorted(
                    request.pinned_e1_refs_by_date, key=lambda pair: (pair[0], pair[1])
                )
            ]
        seed.update(
            {
                "mainline_id": request.mainline_id,
                "pinned_e1_refs_by_date": refs_norm,
                "window_start_date": request.window_start_date.isoformat(),
            }
        )
    else:  # pragma: no cover
        raise TypeError(f"Unsupported M09 request type: {type(request)!r}")

    fp = hashlib.sha256(_canonical_json(seed).encode("utf-8")).hexdigest()[:16]
    entry_short = _ENTRY_SHORT[request.entry_kind]
    return f"m09-{entry_short}-{request.trade_date:%Y%m%d}-{scope_key}-{fp}"


def canonical_digest_preimage(artifact: M09Artifact) -> str:
    """Build exact canonical UTF-8 JSON preimage per M09-DIGEST-v1 (Contract §4.1).

    Explicitly excludes: content_digest, publish_eligibility, run_id.
    Top-level key counts: E1=22, E2=21, E3=26, E4=25, E5=27.
    """

    if isinstance(artifact, SingleMainlineCycleResult):
        multi_axis_obj: dict[str, Any] | None = None
        if artifact.multi_axis_state is not None:
            ma = artifact.multi_axis_state
            multi_axis_obj = {
                "market_env_axis": {
                    "external_reference_mode": ma.market_env_axis.external_reference_mode,
                    "m02_pinned_version_ref": ma.market_env_axis.m02_pinned_version_ref,
                    "reason_codes": sorted(set(ma.market_env_axis.reason_codes)),
                    "status": ma.market_env_axis.status.value,
                    "summary_ref": ma.market_env_axis.summary_ref,
                },
                "optional_transition_comparison": {
                    "isolated_post_core_channel": ma.optional_transition_comparison.isolated_post_core_channel,
                    "prior_e1_pinned_ref": ma.optional_transition_comparison.prior_e1_pinned_ref,
                    "reason_codes": sorted(
                        set(ma.optional_transition_comparison.reason_codes)
                    ),
                    "status": ma.optional_transition_comparison.status.value,
                    "used_in_core_calculation": ma.optional_transition_comparison.used_in_core_calculation,
                },
                "risk_axis": {
                    "f10_source_status": ma.risk_axis.f10_source_status,
                    "reason_codes": sorted(set(ma.risk_axis.reason_codes)),
                    "risk_level": ma.risk_axis.risk_level,
                    "status": ma.risk_axis.status.value,
                    "tushare_large_net_yuan": ma.risk_axis.tushare_large_net_yuan,
                    "weighted_score_disabled": ma.risk_axis.weighted_score_disabled,
                },
                "sentiment_axis": {
                    "decoupled_from_leader_four_state": ma.sentiment_axis.decoupled_from_leader_four_state,
                    "reason_codes": sorted(set(ma.sentiment_axis.reason_codes)),
                    "sentiment_node": ma.sentiment_axis.sentiment_node,
                    "short_window_climax_observation": ma.sentiment_axis.short_window_climax_observation,
                    "status": ma.sentiment_axis.status.value,
                },
                "single_line_style_axis": {
                    "contains_cross_line_ranking": ma.single_line_style_axis.contains_cross_line_ranking,
                    "institutional_evidence_refs": sorted(
                        set(ma.single_line_style_axis.institutional_evidence_refs)
                    ),
                    "reason_codes": sorted(set(ma.single_line_style_axis.reason_codes)),
                    "speculative_evidence_refs": sorted(
                        set(ma.single_line_style_axis.speculative_evidence_refs)
                    ),
                    "status": ma.single_line_style_axis.status.value,
                    "style_label": ma.single_line_style_axis.style_label,
                },
                "trend_axis": {
                    "m03_pinned_version_ref": ma.trend_axis.m03_pinned_version_ref,
                    "price_series_basis": ma.trend_axis.price_series_basis,
                    "reason_codes": sorted(set(ma.trend_axis.reason_codes)),
                    "status": ma.trend_axis.status.value,
                    "trend_state": ma.trend_axis.trend_state,
                },
            }

        evidence_obj: dict[str, Any] | None = None
        if artifact.evidence_layer is not None:
            ev = artifact.evidence_layer
            zj = ev.zhongjun_three_tier
            zj_anchors = sorted(
                {a.stock_id: a for a in zj.formal_zhongjun_anchors}.values(),
                key=lambda a: a.stock_id,
            )
            evidence_obj = {
                "adv_count": ev.adv_count,
                "big_loss_count": ev.big_loss_count,
                "breadth_status": ev.breadth_status.value,
                "challenge_evidence_refs": sorted(set(ev.challenge_evidence_refs)),
                "dec_count": ev.dec_count,
                "df07_limit_status": ev.df07_limit_status.value,
                "f10_source_status": ev.f10_source_status,
                "flat_count": ev.flat_count,
                "isolated_unconfirmed_candidates": {
                    "candidate_stock_ids": sorted(
                        set(ev.isolated_unconfirmed_candidates.candidate_stock_ids)
                    ),
                    "not_formal_role_anchor": ev.isolated_unconfirmed_candidates.not_formal_role_anchor,
                },
                "leader_anchor_status": ev.leader_anchor_status.value,
                "leader_four_state": (
                    ev.leader_four_state.value
                    if ev.leader_four_state is not None
                    else None
                ),
                "limit_down_count": ev.limit_down_count,
                "limit_up_count": ev.limit_up_count,
                "m03_pinned_version_ref": ev.m03_pinned_version_ref,
                "m10_pre_pinned_version_ref": ev.m10_pre_pinned_version_ref,
                "member_count": ev.member_count,
                "primacy_comparison_facts": {
                    "capital_inflow_continuity": _serialize_comparison_dim(
                        ev.primacy_comparison_facts.capital_inflow_continuity
                    ),
                    "turnover_activity_density": _serialize_comparison_dim(
                        ev.primacy_comparison_facts.turnover_activity_density
                    ),
                    "upward_breadth": _serialize_comparison_dim(
                        ev.primacy_comparison_facts.upward_breadth
                    ),
                },
                "prior_formal_leader_id": ev.prior_formal_leader_id,
                "tushare_large_net_yuan": ev.tushare_large_net_yuan,
                "zhongjun_three_tier": {
                    "broad_member_decline_ref": zj.broad_member_decline_ref,
                    "formal_zhongjun_anchor_set_status": zj.formal_zhongjun_anchor_set_status.value,
                    "formal_zhongjun_anchors": [
                        {"perf_ref": a.perf_ref, "stock_id": a.stock_id}
                        for a in zj_anchors
                    ],
                    "formal_zhongjun_set_perf_ref": zj.formal_zhongjun_set_perf_ref,
                    "high_amount_members_perf_ref": zj.high_amount_members_perf_ref,
                    "high_amount_not_zhongjun_identity": zj.high_amount_not_zhongjun_identity,
                },
            }

        belief_obj: dict[str, Any] | None = None
        if artifact.belief_layer is not None:
            bl = artifact.belief_layer
            belief_obj = {
                "formal_belief_metric_frozen": bl.formal_belief_metric_frozen,
                "m02_market_belief_context_ref": bl.m02_market_belief_context_ref,
                "m06_m07_re_evaluation_triggered": bl.m06_m07_re_evaluation_triggered,
                "m06_pinned_version_ref": bl.m06_pinned_version_ref,
                "m06_qualitative_summary_refs": sorted(
                    set(bl.m06_qualitative_summary_refs)
                ),
                "m06_ref_status": bl.m06_ref_status.value,
                "m07_belief_proxy_usage_mode": bl.m07_belief_proxy_usage_mode,
                "m07_belief_proxy_view_ref": bl.m07_belief_proxy_view_ref,
                "m07_pinned_version_ref": bl.m07_pinned_version_ref,
                "m07_ref_status": bl.m07_ref_status.value,
            }

        comp_statuses = sorted(
            artifact.component_statuses, key=lambda c: c.component
        )
        payload: dict[str, Any] = {
            "artifact_status": artifact.artifact_status.value,
            "belief_layer": belief_obj,
            "component_statuses": [
                {"component": c.component, "status": c.status.value}
                for c in comp_statuses
            ],
            "core_dependency_refs": sorted(set(artifact.core_dependency_refs)),
            "cutoff_at": _serialize_cutoff_for_digest(artifact.cutoff_at),
            "diagnostics": _serialize_diagnostics_for_digest(artifact.diagnostics),
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "entry_kind": artifact.entry_kind.value,
            "evidence_layer": evidence_obj,
            "formal_fade_confirmed": artifact.formal_fade_confirmed,
            "live_admission_status": artifact.live_admission_status.value,
            "live_exit_applied": artifact.live_exit_applied,
            "live_snapshot_version": artifact.live_snapshot_version,
            "mainline_id": artifact.mainline_id,
            "multi_axis_state": multi_axis_obj,
            "open_rule_disclosures": sorted(set(artifact.open_rule_disclosures)),
            "read_semantics": artifact.read_semantics,
            "rule_version": artifact.rule_version,
            "scope_version": artifact.scope_version,
            "study_version": artifact.study_version,
            "trade_date": artifact.trade_date.isoformat(),
        }
        return _canonical_json(payload)

    if isinstance(artifact, CrossMainlineComparisonResult):
        part_refs = sorted(
            artifact.participating_mainline_refs, key=lambda r: r.mainline_id
        )
        excl = sorted(
            artifact.excluded_or_missing_mainlines,
            key=lambda e: (e.mainline_id or "", e.e1_pinned_version_ref or ""),
        )
        primacy_rows = sorted(
            artifact.primacy_comparison_evidence, key=lambda r: r.mainline_id
        )
        style_rows = sorted(
            artifact.style_comparison_view, key=lambda r: r.mainline_id
        )
        payload = {
            "artifact_status": artifact.artifact_status.value,
            "backwrite_to_single_line": artifact.backwrite_to_single_line,
            "cutoff_at": _serialize_cutoff_for_digest(artifact.cutoff_at),
            "diagnostics": _serialize_diagnostics_for_digest(artifact.diagnostics),
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "entry_kind": artifact.entry_kind.value,
            "excluded_or_missing_mainlines": [
                {
                    "e1_pinned_version_ref": e.e1_pinned_version_ref,
                    "exclusion_reason_codes": sorted(set(e.exclusion_reason_codes)),
                    "mainline_id": e.mainline_id,
                }
                for e in excl
            ],
            "formal_fade_confirmed": artifact.formal_fade_confirmed,
            "live_admission_status": artifact.live_admission_status.value,
            "live_exit_applied": artifact.live_exit_applied,
            "live_snapshot_version": artifact.live_snapshot_version,
            "open_rule_disclosures": sorted(set(artifact.open_rule_disclosures)),
            "participating_mainline_refs": [
                {
                    "e1_artifact_status": p.e1_artifact_status.value,
                    "e1_pinned_version_ref": p.e1_pinned_version_ref,
                    "e1_publish_eligibility": p.e1_publish_eligibility.value,
                    "mainline_id": p.mainline_id,
                    "scope_version": p.scope_version,
                }
                for p in part_refs
            ],
            "primacy_comparison_evidence": [
                {
                    "capital_inflow_continuity": _serialize_comparison_dim(
                        r.capital_inflow_continuity
                    ),
                    "e1_pinned_version_ref": r.e1_pinned_version_ref,
                    "mainline_id": r.mainline_id,
                    "primacy_rank": r.primacy_rank,
                    "turnover_activity_density": _serialize_comparison_dim(
                        r.turnover_activity_density
                    ),
                    "upward_breadth": _serialize_comparison_dim(r.upward_breadth),
                }
                for r in primacy_rows
            ],
            "primacy_ranking_status": artifact.primacy_ranking_status.value,
            "read_semantics": artifact.read_semantics,
            "rule_version": artifact.rule_version,
            "study_version": artifact.study_version,
            "style_comparison_view": [
                {
                    "e1_pinned_version_ref": r.e1_pinned_version_ref,
                    "institutional_evidence_refs": sorted(
                        set(r.institutional_evidence_refs)
                    ),
                    "mainline_id": r.mainline_id,
                    "speculative_evidence_refs": sorted(
                        set(r.speculative_evidence_refs)
                    ),
                    "style_axis_status": r.style_axis_status.value,
                    "style_label": r.style_label,
                }
                for r in style_rows
            ],
            "trade_date": artifact.trade_date.isoformat(),
        }
        return _canonical_json(payload)

    if isinstance(artifact, FadeR1StructuralResult):
        fa_obj: dict[str, Any] | None = None
        if artifact.form_a_pullback_break_evidence is not None:
            fa = artifact.form_a_pullback_break_evidence
            fa_obj = {
                "m03_pinned_version_ref": fa.m03_pinned_version_ref,
                "reason_codes": sorted(set(fa.reason_codes)),
                "status": fa.status.value,
                "structural_state": (
                    fa.structural_state.value
                    if fa.structural_state is not None
                    else None
                ),
            }
        fb_obj: dict[str, Any] | None = None
        if artifact.form_b_unilateral_crash_observation is not None:
            fb = artifact.form_b_unilateral_crash_observation
            fb_obj = {
                "break_depth_obs": fb.break_depth_obs,
                "close_recovery_obs": fb.close_recovery_obs,
                "lower_lows_obs": fb.lower_lows_obs,
                "observation_state": (
                    fb.observation_state.value
                    if fb.observation_state is not None
                    else None
                ),
                "reason_codes": sorted(set(fb.reason_codes)),
                "status": fb.status.value,
                "volume_and_member_collapse_obs": fb.volume_and_member_collapse_obs,
            }
        fc_obj: dict[str, Any] | None = None
        if artifact.form_c_pierce_only_observation is not None:
            fc = artifact.form_c_pierce_only_observation
            fc_obj = {
                "direct_candidate_eligible": fc.direct_candidate_eligible,
                "pierce_detected": fc.pierce_detected,
                "required_next_step": fc.required_next_step.value,
            }
        payload = {
            "artifact_status": artifact.artifact_status.value,
            "cutoff_at": _serialize_cutoff_for_digest(artifact.cutoff_at),
            "cycle_risk_gate_dependency": artifact.cycle_risk_gate_dependency,
            "diagnostics": _serialize_diagnostics_for_digest(artifact.diagnostics),
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "direct_candidate_eligible": artifact.direct_candidate_eligible,
            "entry_kind": artifact.entry_kind.value,
            "form_a_pullback_break_evidence": fa_obj,
            "form_b_unilateral_crash_observation": fb_obj,
            "form_c_pierce_only_observation": fc_obj,
            "formal_fade_confirmed": artifact.formal_fade_confirmed,
            "live_admission_status": artifact.live_admission_status.value,
            "live_exit_applied": artifact.live_exit_applied,
            "live_snapshot_version": artifact.live_snapshot_version,
            "mainline_id": artifact.mainline_id,
            "open_rule_disclosures": sorted(set(artifact.open_rule_disclosures)),
            "price_series_basis": artifact.price_series_basis,
            "r1_signal_layer": artifact.r1_signal_layer.value,
            "r2_dependency": artifact.r2_dependency,
            "read_semantics": artifact.read_semantics,
            "required_next_step": artifact.required_next_step.value,
            "rule_version": artifact.rule_version,
            "scope_version": artifact.scope_version,
            "study_version": artifact.study_version,
            "trade_date": artifact.trade_date.isoformat(),
        }
        return _canonical_json(payload)

    if isinstance(artifact, FadeR2SentimentResult):
        cov_obj: dict[str, Any] | None = None
        if artifact.coverage_and_denominator_audit is not None:
            cov = artifact.coverage_and_denominator_audit
            cov_obj = {
                "coverage_ratio": cov.coverage_ratio,
                "coverage_state": cov.coverage_state.value,
                "dedup_member_count": cov.dedup_member_count,
                "known_limit_denom": cov.known_limit_denom,
                "m02_benchmark_pinned_ref": cov.m02_benchmark_pinned_ref,
                "unknown_or_na_count": cov.unknown_or_na_count,
            }
        pa_obj: dict[str, Any] | None = None
        if artifact.path_a_extreme_limit_down is not None:
            pa = artifact.path_a_extreme_limit_down
            pa_obj = {
                "candidate_confirmation_authority": pa.candidate_confirmation_authority.value,
                "direct_candidate_eligible": pa.direct_candidate_eligible,
                "known_limit_denom": pa.known_limit_denom,
                "limit_down_count": pa.limit_down_count,
                "limit_down_ratio": pa.limit_down_ratio,
                "reason_codes": sorted(set(pa.reason_codes)),
                "status": pa.status.value,
                "threshold_ge_50pct_hit": pa.threshold_ge_50pct_hit,
            }
        pb_obj: dict[str, Any] | None = None
        if artifact.path_b_ordinary_big_loss_observation is not None:
            pb = artifact.path_b_ordinary_big_loss_observation
            pb_obj = {
                "benchmark_basis_matched": pb.benchmark_basis_matched,
                "loss_to_limit_up_ratio": pb.loss_to_limit_up_ratio,
                "m02_market_big_loss_coverage_ratio": pb.m02_market_big_loss_coverage_ratio,
                "m02_market_big_loss_denom_basis_id": pb.m02_market_big_loss_denom_basis_id,
                "m02_market_big_loss_known_denom": pb.m02_market_big_loss_known_denom,
                "m02_market_big_loss_ref": pb.m02_market_big_loss_ref,
                "m02_market_big_loss_threshold_basis_id": pb.m02_market_big_loss_threshold_basis_id,
                "mainline_big_loss_count": pb.mainline_big_loss_count,
                "mainline_big_loss_coverage_ratio": pb.mainline_big_loss_coverage_ratio,
                "mainline_big_loss_denom_basis_id": pb.mainline_big_loss_denom_basis_id,
                "mainline_big_loss_known_denom": pb.mainline_big_loss_known_denom,
                "mainline_big_loss_ratio": pb.mainline_big_loss_ratio,
                "mainline_big_loss_threshold_basis_id": pb.mainline_big_loss_threshold_basis_id,
                "mainline_big_loss_unknown_or_na_count": pb.mainline_big_loss_unknown_or_na_count,
                "mainline_limit_up_count": pb.mainline_limit_up_count,
                "path_b_state": pb.path_b_state.value,
                "reason_codes": sorted(set(pb.reason_codes)),
                "relative_benchmark_status": pb.relative_benchmark_status.value,
                "relay_and_breadth_deterioration_refs": sorted(
                    set(pb.relay_and_breadth_deterioration_refs)
                ),
                "status": pb.status.value,
                "zero_limit_up_fact": pb.zero_limit_up_fact,
            }
        payload = {
            "artifact_status": artifact.artifact_status.value,
            "candidate_confirmation_authority": artifact.candidate_confirmation_authority.value,
            "coverage_and_denominator_audit": cov_obj,
            "cutoff_at": _serialize_cutoff_for_digest(artifact.cutoff_at),
            "cycle_risk_gate_dependency": artifact.cycle_risk_gate_dependency,
            "diagnostics": _serialize_diagnostics_for_digest(artifact.diagnostics),
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "direct_candidate_eligible": artifact.direct_candidate_eligible,
            "entry_kind": artifact.entry_kind.value,
            "formal_fade_confirmed": artifact.formal_fade_confirmed,
            "live_admission_status": artifact.live_admission_status.value,
            "live_exit_applied": artifact.live_exit_applied,
            "live_snapshot_version": artifact.live_snapshot_version,
            "mainline_id": artifact.mainline_id,
            "open_rule_disclosures": sorted(set(artifact.open_rule_disclosures)),
            "path_a_extreme_limit_down": pa_obj,
            "path_b_ordinary_big_loss_observation": pb_obj,
            "r1_dependency": artifact.r1_dependency,
            "r2_signal_layer": artifact.r2_signal_layer.value,
            "read_semantics": artifact.read_semantics,
            "rule_version": artifact.rule_version,
            "scope_version": artifact.scope_version,
            "study_version": artifact.study_version,
            "trade_date": artifact.trade_date.isoformat(),
        }
        return _canonical_json(payload)

    if isinstance(artifact, MainlinePersistenceResult):
        def _ser_metric(m: PersistenceMetricValue) -> dict[str, Any]:
            return {
                "days": m.days,
                "reason_codes": sorted(set(m.reason_codes)),
                "status": m.status.value,
            }

        gaps = sorted(artifact.gap_and_discontinuity_audit, key=lambda g: g.trade_date)
        missing = sorted(set(artifact.missing_trading_dates))
        payload = {
            "artifact_status": artifact.artifact_status.value,
            "backwrite_to_cycle_or_fade": artifact.backwrite_to_cycle_or_fade,
            "calendar_window_end": (
                artifact.calendar_window_end.isoformat()
                if artifact.calendar_window_end is not None
                else None
            ),
            "calendar_window_start": (
                artifact.calendar_window_start.isoformat()
                if artifact.calendar_window_start is not None
                else None
            ),
            "consecutive_analyzed_trading_days": _ser_metric(
                artifact.consecutive_analyzed_trading_days
            ),
            "cutoff_at": _serialize_cutoff_for_digest(artifact.cutoff_at),
            "diagnostics": _serialize_diagnostics_for_digest(artifact.diagnostics),
            "digest_publish_eligibility": artifact.digest_publish_eligibility.value,
            "digest_schema_version": artifact.digest_schema_version,
            "entry_kind": artifact.entry_kind.value,
            "formal_fade_confirmed": artifact.formal_fade_confirmed,
            "gap_and_discontinuity_audit": [
                {
                    "record_class": g.record_class.value,
                    "saved_artifact_status": (
                        g.saved_artifact_status.value
                        if g.saved_artifact_status is not None
                        else None
                    ),
                    "saved_pinned_version_ref": g.saved_pinned_version_ref,
                    "saved_publish_eligibility": (
                        g.saved_publish_eligibility.value
                        if g.saved_publish_eligibility is not None
                        else None
                    ),
                    "trade_date": g.trade_date.isoformat(),
                }
                for g in gaps
            ],
            "live_admission_status": artifact.live_admission_status.value,
            "live_exit_applied": artifact.live_exit_applied,
            "live_snapshot_version": artifact.live_snapshot_version,
            "mainline_id": artifact.mainline_id,
            "missing_trading_dates": [d.isoformat() for d in missing],
            "open_rule_disclosures": sorted(set(artifact.open_rule_disclosures)),
            "open_trading_day_count": artifact.open_trading_day_count,
            "read_semantics": artifact.read_semantics,
            "risk_observation_persistence_stats": _ser_metric(
                artifact.risk_observation_persistence_stats
            ),
            "rule_version": artifact.rule_version,
            "source_e1_pinned_version_refs": sorted(
                set(artifact.source_e1_pinned_version_refs)
            ),
            "strength_persistence_stats": {
                "consecutive_strong_days": _ser_metric(
                    artifact.strength_persistence_stats.consecutive_strong_days
                ),
                "consecutive_weak_days": _ser_metric(
                    artifact.strength_persistence_stats.consecutive_weak_days
                ),
            },
            "study_version": artifact.study_version,
            "trade_date": artifact.trade_date.isoformat(),
            "triggers_live_or_fade": artifact.triggers_live_or_fade,
        }
        return _canonical_json(payload)

    raise TypeError(f"Unsupported M09 artifact type: {type(artifact)!r}")


def compute_content_digest(artifact: M09Artifact) -> str:
    """Compute M09-DIGEST-v1 SHA-256 hex digest over canonical UTF-8 JSON preimage."""

    return hashlib.sha256(
        canonical_digest_preimage(artifact).encode("utf-8")
    ).hexdigest()


def verify_m09_digest(artifact: M09Artifact) -> bool:
    return compute_content_digest(artifact) == artifact.content_digest


def _seal_artifact(artifact: M09Artifact) -> M09Artifact:
    """Normalize diagnostics/collections and compute immutable M09-DIGEST-v1 digest."""

    sealed = replace(
        artifact,
        diagnostics=_dedup_sort_diagnostics(artifact.diagnostics),
        open_rule_disclosures=_dedup_sort_strs(artifact.open_rule_disclosures),
    )
    digest = compute_content_digest(sealed)
    return replace(sealed, content_digest=digest)


# ---------------------------------------------------------------------------
# Exhaustive State Resolvers (Contract §3.2 & Design §4.3 — Zero Undefined States)
# ---------------------------------------------------------------------------


def resolve_e1_20_cell(
    d_core: ArtifactStatus,
    *,
    o_opt_complete: bool,
    invariant_ok: bool,
) -> tuple[ArtifactStatus, PublishEligibility]:
    """Exact 20-cell closed form: D_core(5) x O_opt(2) x I_guard(2) -> (artifact_status, digest_publish_eligibility)."""

    if not invariant_ok or d_core is ArtifactStatus.FAILED:
        return ArtifactStatus.FAILED, PublishEligibility.WITHHELD
    if d_core is ArtifactStatus.BLOCKED:
        return ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD
    if d_core is ArtifactStatus.UNKNOWN:
        return ArtifactStatus.UNKNOWN, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    if d_core is ArtifactStatus.NOT_EVALUABLE:
        return ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD
    if d_core is ArtifactStatus.PARTIAL:
        return ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    # d_core == COMPLETE
    if not o_opt_complete:
        return ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    return ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE


def resolve_e2_18_cell(
    comparable_count: int,
    *,
    is_zero_live_day: bool,
    has_failure: bool,
    has_request_block: bool,
    has_exclusions_or_partial: bool,
    ranking_formula_frozen: bool = False,
) -> tuple[ArtifactStatus, PublishEligibility]:
    """Exact 18-cell closed form for E2 (RC-09b)."""

    if has_failure:
        return ArtifactStatus.FAILED, PublishEligibility.WITHHELD
    if has_request_block or (comparable_count == 0 and not is_zero_live_day):
        return ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD
    if is_zero_live_day or comparable_count < 2:
        return ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD
    if not ranking_formula_frozen:
        return ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD
    if has_exclusions_or_partial:
        return ArtifactStatus.PARTIAL, PublishEligibility.PUBLISHABLE_WITH_LIMITS
    return ArtifactStatus.COMPLETE, PublishEligibility.PUBLISHABLE


def resolve_e3_18_cell(
    form_a_state: R1FormAStructuralState,
    form_b_state: R1FormBObservationState,
    *,
    form_b_evidence_unknown: bool = False,
) -> tuple[
    R1SignalLayer,
    bool,
    R1NextStepAuthority,
    ArtifactStatus,
    PublishEligibility,
]:
    """Exact 18-cell closed form: P_struct(6) x P_crash(3) for E3 (RC-10-R1)."""

    if form_a_state is R1FormAStructuralState.EFFECTIVE_BREAK_CONFIRMED:
        status = (
            ArtifactStatus.COMPLETE
            if form_b_state is R1FormBObservationState.NO_CRASH_EVIDENCE
            else ArtifactStatus.PARTIAL
        )
        pub = (
            PublishEligibility.PUBLISHABLE
            if status is ArtifactStatus.COMPLETE
            else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        )
        return (
            R1SignalLayer.CANDIDATE_ELIGIBLE_FROM_FORM_A,
            True,
            R1NextStepAuthority.HANDOVER_R1_CANDIDATE_TO_AP_R11B,
            status,
            pub,
        )

    if form_a_state in (
        R1FormAStructuralState.PIERCE_ONLY_OBSERVING,
        R1FormAStructuralState.SINGLE_ROUND_REFUTED,
    ):
        status = (
            ArtifactStatus.COMPLETE
            if form_b_state is R1FormBObservationState.NO_CRASH_EVIDENCE
            else ArtifactStatus.PARTIAL
        )
        pub = (
            PublishEligibility.PUBLISHABLE
            if status is ArtifactStatus.COMPLETE
            else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        )
        return (
            R1SignalLayer.OBSERVATION_SIGNAL_PIERCE_ONLY,
            False,
            R1NextStepAuthority.ANALYST_OBSERVATION_AND_CONFIRMATION,
            status,
            pub,
        )

    if form_a_state in (
        R1FormAStructuralState.NO_PIERCE,
        R1FormAStructuralState.INVALIDATED_NEW_HIGH,
    ):
        if form_b_state is R1FormBObservationState.NO_CRASH_EVIDENCE:
            return (
                R1SignalLayer.NO_FADE_SIGNAL,
                False,
                R1NextStepAuthority.NONE,
                ArtifactStatus.COMPLETE,
                PublishEligibility.PUBLISHABLE,
            )
        if form_b_state is R1FormBObservationState.OBSERVATION_ACTIVE:
            return (
                R1SignalLayer.OBSERVATION_SIGNAL_FORM_B,
                False,
                R1NextStepAuthority.NONE,
                ArtifactStatus.PARTIAL,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            )
        # Cells 3 & 15 anti-counterexample: NEVER emit NO_FADE_SIGNAL when Form B is UNKNOWN_OR_TBD
        if form_b_evidence_unknown:
            return (
                R1SignalLayer.UNKNOWN,
                False,
                R1NextStepAuthority.NONE,
                ArtifactStatus.UNKNOWN,
                PublishEligibility.PUBLISHABLE_WITH_LIMITS,
            )
        return (
            R1SignalLayer.NOT_EVALUABLE,
            False,
            R1NextStepAuthority.NONE,
            ArtifactStatus.NOT_EVALUABLE,
            PublishEligibility.WITHHELD,
        )

    # S6: UNKNOWN_NOT_YET_OBSERVED or EVIDENCE_UNKNOWN
    if form_b_state is R1FormBObservationState.OBSERVATION_ACTIVE:
        return (
            R1SignalLayer.OBSERVATION_SIGNAL_FORM_B,
            False,
            R1NextStepAuthority.NONE,
            ArtifactStatus.UNKNOWN,
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        )
    return (
        R1SignalLayer.UNKNOWN,
        False,
        R1NextStepAuthority.NONE,
        ArtifactStatus.UNKNOWN,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS,
    )


def resolve_e4_16_cell(
    coverage_state: R2CoverageState,
    *,
    threshold_ge_50pct_hit: bool | None,
    path_b_state: R2PathBState,
) -> tuple[
    R2SignalLayer,
    bool,
    R2ConfirmationAuthority,
    ArtifactStatus,
    PublishEligibility,
]:
    """Exact 16-cell (+ blocked/failed path B) closed form for E4 (RC-10-R2)."""

    if path_b_state is R2PathBState.FAILED_M02_BENCHMARK:
        auth = (
            R2ConfirmationAuthority.OWNER_TONY_REQUIRED
            if (
                coverage_state is R2CoverageState.RELIABLE_COVERAGE
                and threshold_ge_50pct_hit is True
            )
            else R2ConfirmationAuthority.NONE
        )
        return (
            R2SignalLayer.FAILED,
            False,
            auth,
            ArtifactStatus.FAILED,
            PublishEligibility.WITHHELD,
        )

    if coverage_state is R2CoverageState.UPSTREAM_DF07_BLOCKED:
        return (
            R2SignalLayer.BLOCKED,
            False,
            R2ConfirmationAuthority.NONE,
            ArtifactStatus.BLOCKED,
            PublishEligibility.WITHHELD,
        )

    if path_b_state is R2PathBState.BLOCKED_BASIS_OR_COUNT_INVALID:
        auth = (
            R2ConfirmationAuthority.OWNER_TONY_REQUIRED
            if (
                coverage_state is R2CoverageState.RELIABLE_COVERAGE
                and threshold_ge_50pct_hit is True
            )
            else R2ConfirmationAuthority.NONE
        )
        return (
            R2SignalLayer.BLOCKED,
            False,
            auth,
            ArtifactStatus.BLOCKED,
            PublishEligibility.WITHHELD,
        )

    if coverage_state is R2CoverageState.INSUFFICIENT_OR_ZERO_DENOM:
        return (
            R2SignalLayer.UNKNOWN,
            False,
            R2ConfirmationAuthority.NONE,
            ArtifactStatus.UNKNOWN,
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        )

    # MC1: RELIABLE_COVERAGE
    if threshold_ge_50pct_hit is True:
        # EA1: >= 50% real limit-down -> ALWAYS strong observation awaiting Tony
        if path_b_state in (
            R2PathBState.FROZEN_RULE_TRIGGERED,
            R2PathBState.NO_COLLAPSE_EVIDENCE,
        ):
            return (
                R2SignalLayer.OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY,
                False,
                R2ConfirmationAuthority.OWNER_TONY_REQUIRED,
                ArtifactStatus.COMPLETE,
                PublishEligibility.PUBLISHABLE,
            )
        return (
            R2SignalLayer.OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY,
            False,
            R2ConfirmationAuthority.OWNER_TONY_REQUIRED,
            ArtifactStatus.PARTIAL,
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        )

    # EA2: < 50%
    if path_b_state is R2PathBState.FROZEN_RULE_TRIGGERED:
        return (
            R2SignalLayer.CANDIDATE_ELIGIBLE_PATH_B_FROZEN_ONLY,
            True,
            R2ConfirmationAuthority.FROZEN_PATH_B_AUTHORITY,
            ArtifactStatus.COMPLETE,
            PublishEligibility.PUBLISHABLE,
        )
    if path_b_state is R2PathBState.NO_COLLAPSE_EVIDENCE:
        return (
            R2SignalLayer.NO_FADE_SIGNAL,
            False,
            R2ConfirmationAuthority.NONE,
            ArtifactStatus.COMPLETE,
            PublishEligibility.PUBLISHABLE,
        )
    if path_b_state is R2PathBState.RULE_TBD_OBSERVATION_ONLY:
        return (
            R2SignalLayer.OBSERVATION_SIGNAL_PATH_B_RULE_TBD,
            False,
            R2ConfirmationAuthority.NONE,
            ArtifactStatus.PARTIAL,
            PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        )
    # EB4: UNKNOWN_ZERO_LIMIT_UP_OR_NO_BENCHMARK
    return (
        R2SignalLayer.UNKNOWN,
        False,
        R2ConfirmationAuthority.NONE,
        ArtifactStatus.UNKNOWN,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS,
    )


def evaluate_r1_r2_joint_non_veto(
    r1_result: FadeR1StructuralResult,
    r2_result: FadeR2SentimentResult,
) -> Mapping[str, Any]:
    """Read-only 36-cell joint non-veto projection proving D-3 / D-7 (zero mutual veto, zero compression)."""

    r1_valid = r1_result.artifact_status in (
        ArtifactStatus.COMPLETE,
        ArtifactStatus.PARTIAL,
    )
    r2_valid = r2_result.artifact_status in (
        ArtifactStatus.COMPLETE,
        ArtifactStatus.PARTIAL,
    )
    return {
        "r1_status": r1_result.artifact_status,
        "r1_signal_layer": r1_result.r1_signal_layer,
        "r1_preserved": r1_valid,
        "r1_vetoed_by_r2": False,
        "r2_status": r2_result.artifact_status,
        "r2_signal_layer": r2_result.r2_signal_layer,
        "r2_preserved": r2_valid,
        "r2_vetoed_by_r1": False,
        "r1_dependency": r2_result.r1_dependency,
        "r2_dependency": r1_result.r2_dependency,
        "cycle_risk_gate_dependency_r1": r1_result.cycle_risk_gate_dependency,
        "cycle_risk_gate_dependency_r2": r2_result.cycle_risk_gate_dependency,
        "compressed_to_single_bool": False,
    }


# ---------------------------------------------------------------------------
# C1: Forbidden Input Scanner & Request Context Validator
# ---------------------------------------------------------------------------


def _string_contains_forbidden_token(text: str) -> str | None:
    lowered = text.strip().lower()
    for token in FORBIDDEN_INPUT_TOKENS:
        if token in lowered:
            return token
    return None


def scan_forbidden_inputs(
    request: (
        SingleMainlineCycleRequest
        | CrossMainlineComparisonRequest
        | FadeR1StructuralRequest
        | FadeR2SentimentRequest
        | MainlinePersistenceRequest
    ),
    injected_payload: Mapping[str, object] | None = None,
) -> tuple[Diagnostic, ...]:
    """Scan request fields and any extra payload for forbidden inputs (C1 hard intercept)."""

    diags: list[Diagnostic] = []

    def _scan_value(field_name: str, val: object) -> None:
        if isinstance(val, str):
            hit = _string_contains_forbidden_token(val)
            if hit is not None:
                diags.append(
                    Diagnostic(
                        code=M09_FORBIDDEN_INPUT_DETECTED,
                        field=field_name,
                        key=(hit,),
                        message=f"Forbidden input token {hit!r} detected in {field_name}",
                    )
                )
        elif isinstance(val, Mapping):
            for k, v in val.items():
                k_str = str(k)
                hit_k = _string_contains_forbidden_token(k_str)
                if hit_k is not None:
                    diags.append(
                        Diagnostic(
                            code=M09_FORBIDDEN_INPUT_DETECTED,
                            field=f"{field_name}.{k_str}",
                            key=(hit_k,),
                            message=f"Forbidden input key {k_str!r} detected ({hit_k!r})",
                        )
                    )
                _scan_value(f"{field_name}.{k_str}", v)
        elif isinstance(val, (tuple, list)):
            for idx, item in enumerate(val):
                _scan_value(f"{field_name}[{idx}]", item)

    _scan_value("purpose", request.purpose)
    _scan_value("rule_version", request.rule_version)
    _scan_value("live_snapshot_version", request.live_snapshot_version)
    if request.study_version is not None:
        _scan_value("study_version", request.study_version)

    if isinstance(request, SingleMainlineCycleRequest):
        _scan_value("mainline_id", request.mainline_id)
        for fname in (
            "m02_pinned_version_ref",
            "m03_pinned_version_ref",
            "m10_pre_pinned_version_ref",
            "m06_pinned_version_ref",
            "m07_pinned_version_ref",
        ):
            v = getattr(request, fname)
            if v is not None:
                _scan_value(fname, v)
    elif isinstance(request, CrossMainlineComparisonRequest):
        if request.m02_pinned_version_ref is not None:
            _scan_value("m02_pinned_version_ref", request.m02_pinned_version_ref)
        _scan_value("pinned_e1_version_refs", request.pinned_e1_version_refs)
    elif isinstance(request, FadeR1StructuralRequest):
        _scan_value("mainline_id", request.mainline_id)
        if request.m03_pinned_version_ref is not None:
            _scan_value("m03_pinned_version_ref", request.m03_pinned_version_ref)
    elif isinstance(request, FadeR2SentimentRequest):
        _scan_value("mainline_id", request.mainline_id)
        if request.m02_pinned_version_ref is not None:
            _scan_value("m02_pinned_version_ref", request.m02_pinned_version_ref)
    elif isinstance(request, MainlinePersistenceRequest):
        _scan_value("mainline_id", request.mainline_id)
        if request.pinned_e1_refs_by_date is not None:
            for d, ref in request.pinned_e1_refs_by_date:
                _scan_value(f"pinned_e1_refs_by_date[{d.isoformat()}]", ref)

    if injected_payload is not None:
        _scan_value("injected_payload", injected_payload)

    return _dedup_sort_diagnostics(diags)


def _validate_request_context(
    request: (
        SingleMainlineCycleRequest
        | CrossMainlineComparisonRequest
        | FadeR1StructuralRequest
        | FadeR2SentimentRequest
        | MainlinePersistenceRequest
    ),
    expected_entry: M09EntryKind,
    injected_payload: Mapping[str, object] | None = None,
) -> tuple[Diagnostic, ...]:
    diags: list[Diagnostic] = []

    if request.entry_kind is not expected_entry:
        diags.append(
            Diagnostic(
                code=M09_INVALID_REQUEST_CONTEXT,
                field="entry_kind",
                key=(request.entry_kind.value, expected_entry.value),
                message=f"Expected entry_kind={expected_entry.value}, got {request.entry_kind.value}",
            )
        )

    if not _is_non_empty_str(request.run_id):
        diags.append(
            Diagnostic(
                code=M09_INVALID_REQUEST_CONTEXT,
                field="run_id",
                message="run_id must be a non-empty string",
            )
        )

    if not _is_non_empty_str(request.purpose):
        diags.append(
            Diagnostic(
                code=M09_INVALID_REQUEST_CONTEXT,
                field="purpose",
                message="purpose must be a non-empty string",
            )
        )

    if not _is_non_empty_str(request.rule_version):
        diags.append(
            Diagnostic(
                code=M09_INVALID_REQUEST_CONTEXT,
                field="rule_version",
                message="rule_version must be a non-empty string",
            )
        )

    if request.read_semantics != READ_SEMANTICS_PHASE1A:
        diags.append(
            Diagnostic(
                code=M09_INVALID_REQUEST_CONTEXT,
                field="read_semantics",
                key=(request.read_semantics,),
                message=(
                    f"Phase 1A strictly requires read_semantics={READ_SEMANTICS_PHASE1A!r}; "
                    f"rejected {request.read_semantics!r}"
                ),
            )
        )

    if not is_valid_aware_datetime(request.cutoff_at):
        diags.append(
            Diagnostic(
                code=M09_INVALID_CUTOFF,
                field="cutoff_at",
                message="cutoff_at must be a timezone-aware datetime with non-None utcoffset",
            )
        )

    if is_forbidden_implicit_version(request.live_snapshot_version):
        diags.append(
            Diagnostic(
                code=M09_INVALID_REQUEST_CONTEXT,
                field="live_snapshot_version",
                key=(request.live_snapshot_version,),
                message="live_snapshot_version must be an explicit pinned version (implicit latest forbidden)",
            )
        )

    if request.study_version is not None and is_forbidden_implicit_version(
        request.study_version
    ):
        diags.append(
            Diagnostic(
                code=M09_INVALID_REQUEST_CONTEXT,
                field="study_version",
                key=(request.study_version,),
                message="Explicit study_version must be non-empty and not an implicit latest sentinel",
            )
        )

    if isinstance(
        request,
        (
            SingleMainlineCycleRequest,
            FadeR1StructuralRequest,
            FadeR2SentimentRequest,
            MainlinePersistenceRequest,
        ),
    ):
        if not _is_non_empty_str(request.mainline_id):
            diags.append(
                Diagnostic(
                    code=M09_INVALID_REQUEST_CONTEXT,
                    field="mainline_id",
                    message="mainline_id must be a non-empty string",
                )
            )

    if isinstance(request, SingleMainlineCycleRequest):
        for fname in (
            "m02_pinned_version_ref",
            "m03_pinned_version_ref",
            "m10_pre_pinned_version_ref",
            "m06_pinned_version_ref",
            "m07_pinned_version_ref",
        ):
            val = getattr(request, fname)
            if val is not None and is_forbidden_implicit_version(val):
                diags.append(
                    Diagnostic(
                        code=M09_INVALID_REQUEST_CONTEXT,
                        field=fname,
                        key=(val,),
                        message=f"{fname} must be an explicit pinned version (implicit latest forbidden)",
                    )
                )
    elif isinstance(request, CrossMainlineComparisonRequest):
        if request.m02_pinned_version_ref is not None and is_forbidden_implicit_version(
            request.m02_pinned_version_ref
        ):
            diags.append(
                Diagnostic(
                    code=M09_INVALID_REQUEST_CONTEXT,
                    field="m02_pinned_version_ref",
                    key=(request.m02_pinned_version_ref,),
                    message="m02_pinned_version_ref must be an explicit pinned version",
                )
            )
        seen_e1_refs: set[str] = set()
        for ref in request.pinned_e1_version_refs:
            if is_forbidden_implicit_version(ref):
                diags.append(
                    Diagnostic(
                        code=M09_INVALID_REQUEST_CONTEXT,
                        field="pinned_e1_version_refs",
                        key=(ref,),
                        message="pinned_e1_version_refs contains blank or implicit latest token",
                    )
                )
            elif ref in seen_e1_refs:
                diags.append(
                    Diagnostic(
                        code=M09_INVALID_REQUEST_CONTEXT,
                        field="pinned_e1_version_refs",
                        key=(ref,),
                        message="Duplicate ref in pinned_e1_version_refs",
                    )
                )
            else:
                seen_e1_refs.add(ref)
    elif isinstance(request, FadeR1StructuralRequest):
        if request.m03_pinned_version_ref is not None and is_forbidden_implicit_version(
            request.m03_pinned_version_ref
        ):
            diags.append(
                Diagnostic(
                    code=M09_INVALID_REQUEST_CONTEXT,
                    field="m03_pinned_version_ref",
                    key=(request.m03_pinned_version_ref,),
                    message="m03_pinned_version_ref must be an explicit pinned version",
                )
            )
    elif isinstance(request, FadeR2SentimentRequest):
        if request.m02_pinned_version_ref is not None and is_forbidden_implicit_version(
            request.m02_pinned_version_ref
        ):
            diags.append(
                Diagnostic(
                    code=M09_INVALID_REQUEST_CONTEXT,
                    field="m02_pinned_version_ref",
                    key=(request.m02_pinned_version_ref,),
                    message="m02_pinned_version_ref must be an explicit pinned version",
                )
            )
    elif isinstance(request, MainlinePersistenceRequest):
        if request.window_start_date > request.trade_date:
            diags.append(
                Diagnostic(
                    code=M09_E5_INVALID_WINDOW_OR_REF,
                    field="window_start_date",
                    key=(
                        request.window_start_date.isoformat(),
                        request.trade_date.isoformat(),
                    ),
                    message="window_start_date cannot be after trade_date",
                )
            )
        if request.pinned_e1_refs_by_date is not None:
            seen_dates: set[date] = set()
            for d, ref in request.pinned_e1_refs_by_date:
                if d < request.window_start_date or d > request.trade_date:
                    diags.append(
                        Diagnostic(
                            code=M09_E5_INVALID_WINDOW_OR_REF,
                            field="pinned_e1_refs_by_date",
                            key=(d.isoformat(),),
                            message="Explicit pinned E1 date is outside [window_start_date, trade_date]",
                        )
                    )
                if d in seen_dates:
                    diags.append(
                        Diagnostic(
                            code=M09_E5_INVALID_WINDOW_OR_REF,
                            field="pinned_e1_refs_by_date",
                            key=(d.isoformat(),),
                            message="Duplicate date in pinned_e1_refs_by_date",
                        )
                    )
                seen_dates.add(d)
                if is_forbidden_implicit_version(ref):
                    diags.append(
                        Diagnostic(
                            code=M09_E5_INVALID_WINDOW_OR_REF,
                            field="pinned_e1_refs_by_date",
                            key=(d.isoformat(), ref),
                            message="Explicit pinned E1 ref is empty or an implicit latest sentinel",
                        )
                    )

    diags.extend(scan_forbidden_inputs(request, injected_payload))
    return _dedup_sort_diagnostics(diags)


# ---------------------------------------------------------------------------
# C2: Calendar & AP-R7 Live / Scope Admission (P1 -> P5 Strictly Exclusive)
# ---------------------------------------------------------------------------


class _AdmissionResult:
    __slots__ = (
        "outcome_status",
        "admission_status",
        "p1_failed",
        "scope_version",
        "dedup_members",
        "member_root_ids",
        "live_entries_by_id",
        "open_trading_dates",
        "diagnostics",
    )

    def __init__(
        self,
        *,
        outcome_status: ArtifactStatus,
        admission_status: LiveAdmissionStatus,
        p1_failed: bool = False,
        scope_version: str | None = None,
        dedup_members: tuple[str, ...] = (),
        member_root_ids: tuple[str, ...] = (),
        live_entries_by_id: Mapping[str, LiveScopeEntryView] | None = None,
        open_trading_dates: tuple[date, ...] = (),
        diagnostics: Sequence[Diagnostic] = (),
    ) -> None:
        self.outcome_status = outcome_status
        self.admission_status = admission_status
        self.p1_failed = p1_failed
        self.scope_version = scope_version
        self.dedup_members = dedup_members
        self.member_root_ids = member_root_ids
        self.live_entries_by_id = dict(live_entries_by_id or {})
        self.open_trading_dates = open_trading_dates
        self.diagnostics = _dedup_sort_diagnostics(diagnostics)


def _evaluate_stage_a_admission(
    *,
    request: (
        SingleMainlineCycleRequest
        | CrossMainlineComparisonRequest
        | FadeR1StructuralRequest
        | FadeR2SentimentRequest
        | MainlinePersistenceRequest
    ),
    expected_entry: M09EntryKind,
    calendar: CalendarDayView | None,
    live_snapshot: PinnedLiveSnapshotReadResult | None,
    injected_payload: Mapping[str, object] | None,
    require_target_scope: bool,
    require_non_empty_members: bool,
) -> _AdmissionResult:
    # P1 technical read failures in provided views take top priority
    if calendar is not None and calendar.read_status is ArtifactStatus.FAILED:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.FAILED,
            admission_status=LiveAdmissionStatus.FAILED_ADMISSION_READ,
            p1_failed=True,
            diagnostics=(
                *calendar.diagnostics,
                Diagnostic(
                    code=M09_CALENDAR_READ_FAILED,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message="M01 read_calendar returned FAILED",
                ),
            ),
        )
    if live_snapshot is not None and live_snapshot.read_status is ArtifactStatus.FAILED:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.FAILED,
            admission_status=LiveAdmissionStatus.FAILED_ADMISSION_READ,
            p1_failed=True,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_LIVE_SNAPSHOT_READ_FAILED,
                    field="live_snapshot",
                    key=(request.live_snapshot_version, request.trade_date.isoformat()),
                    message="M12 read_pinned_live_snapshot returned FAILED",
                ),
            ),
        )

    # P2(a)-(b): Request context validation & forbidden input hard interception
    req_diags = _validate_request_context(request, expected_entry, injected_payload)
    if req_diags:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=req_diags,
        )

    # P2(d): Calendar exchange authorization (SSE only in Phase 1A)
    if request.exchange not in ALLOWED_CALENDAR_EXCHANGES:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                Diagnostic(
                    code=M09_CALENDAR_EXCHANGE_BLOCKED,
                    field="exchange",
                    key=(request.exchange,),
                    message=f"Exchange {request.exchange!r} is not authorized in Phase 1A (SSE only)",
                ),
            ),
        )

    if calendar is None:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.UNKNOWN,
            admission_status=LiveAdmissionStatus.UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE,
            diagnostics=(
                Diagnostic(
                    code=M09_CALENDAR_UNKNOWN,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message="Calendar day view missing",
                ),
            ),
        )

    if (
        calendar.read_status is ArtifactStatus.BLOCKED
        or calendar.exchange not in ALLOWED_CALENDAR_EXCHANGES
    ):
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *calendar.diagnostics,
                Diagnostic(
                    code=M09_CALENDAR_EXCHANGE_BLOCKED,
                    field="calendar",
                    key=(calendar.exchange, request.trade_date.isoformat()),
                    message="Calendar read blocked or unauthorized exchange",
                ),
            ),
        )

    if (
        calendar.read_semantics != READ_SEMANTICS_PHASE1A
        or calendar.trade_date != request.trade_date
    ):
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *calendar.diagnostics,
                Diagnostic(
                    code=M09_INVALID_REQUEST_CONTEXT,
                    field="calendar",
                    key=(calendar.trade_date.isoformat(), calendar.read_semantics),
                    message="Calendar trade_date or read_semantics mismatch",
                ),
            ),
        )

    if (
        calendar.read_status is ArtifactStatus.UNKNOWN
        or calendar.is_open is None
    ):
        return _AdmissionResult(
            outcome_status=ArtifactStatus.UNKNOWN,
            admission_status=LiveAdmissionStatus.UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE,
            diagnostics=(
                *calendar.diagnostics,
                Diagnostic(
                    code=M09_CALENDAR_UNKNOWN,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message="Calendar open state is UNKNOWN or incomplete",
                ),
            ),
        )

    if calendar.read_status is not ArtifactStatus.COMPLETE:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *calendar.diagnostics,
                Diagnostic(
                    code=M09_CALENDAR_EXCHANGE_BLOCKED,
                    field="calendar",
                    key=(calendar.read_status.value,),
                    message=f"Calendar read_status {calendar.read_status.value} not admitted",
                ),
            ),
        )

    # P3(a): Market closed -> early NOT_EVALUABLE
    if calendar.is_open is False:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.NOT_EVALUABLE,
            admission_status=LiveAdmissionStatus.NOT_EVALUABLE_MARKET_CLOSED,
            diagnostics=(
                *calendar.diagnostics,
                Diagnostic(
                    code=M09_MARKET_CLOSED,
                    field="calendar",
                    key=(request.exchange, request.trade_date.isoformat()),
                    message=f"Market is closed on {request.trade_date.isoformat()}",
                ),
            ),
        )

    # Now verify M12 RS-05 pinned Live Snapshot
    if live_snapshot is None:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.UNKNOWN,
            admission_status=LiveAdmissionStatus.UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE,
            diagnostics=(
                Diagnostic(
                    code=M09_LIVE_OR_SCOPE_UNKNOWN,
                    field="live_snapshot",
                    key=(request.live_snapshot_version,),
                    message="Pinned live snapshot missing or unverifiable",
                ),
            ),
        )

    if live_snapshot.read_status is ArtifactStatus.UNKNOWN:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.UNKNOWN,
            admission_status=LiveAdmissionStatus.UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_LIVE_OR_SCOPE_UNKNOWN,
                    field="live_snapshot",
                    key=(request.live_snapshot_version,),
                    message="M12 RS-05 live snapshot status is UNKNOWN (never treated as valid empty)",
                ),
            ),
        )

    if live_snapshot.read_status is not ArtifactStatus.COMPLETE:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="live_snapshot",
                    key=(request.live_snapshot_version, live_snapshot.read_status.value),
                    message=f"M12 RS-05 live snapshot blocked or not COMPLETE ({live_snapshot.read_status.value})",
                ),
            ),
        )

    # Verify version, trade_date, read_semantics, cutoff_at causal order
    if (
        live_snapshot.live_snapshot_version != request.live_snapshot_version
        or live_snapshot.trade_date != request.trade_date
        or live_snapshot.read_semantics != READ_SEMANTICS_PHASE1A
    ):
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="live_snapshot",
                    key=(request.live_snapshot_version,),
                    message="M12 RS-05 live snapshot version, trade_date, or read_semantics mismatch",
                ),
            ),
        )

    if not is_valid_aware_datetime(live_snapshot.cutoff_at):
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_INVALID_CUTOFF,
                    field="live_snapshot.cutoff_at",
                    key=(request.live_snapshot_version,),
                    message="live_snapshot.cutoff_at must be timezone-aware",
                ),
            ),
        )

    assert live_snapshot.cutoff_at is not None
    if not check_cutoff_not_after(live_snapshot.cutoff_at, request.cutoff_at):
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_CUTOFF_ORDER_VIOLATION,
                    field="live_snapshot.cutoff_at",
                    key=(request.live_snapshot_version,),
                    message="live_snapshot.cutoff_at exceeds request.cutoff_at",
                ),
            ),
        )

    # Check duplicate mainline_ids in live_entries
    entries_by_id: dict[str, LiveScopeEntryView] = {}
    for entry in live_snapshot.live_entries:
        if entry.mainline_id in entries_by_id:
            return _AdmissionResult(
                outcome_status=ArtifactStatus.BLOCKED,
                admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
                diagnostics=(
                    *live_snapshot.diagnostics,
                    Diagnostic(
                        code=M09_AP_R7_NOT_LIVE_OR_BLOCKED,
                        field="live_snapshot.live_entries",
                        key=(entry.mainline_id,),
                        message="Duplicate mainline_id in M12 RS-05 live snapshot",
                    ),
                ),
            )
        entries_by_id[entry.mainline_id] = entry

    live_existing_entries = {
        k: v for k, v in entries_by_id.items() if v.is_live_existing
    }

    # P3(b): Verified 0 Live day (only when snapshot explicitly empty)
    if len(live_snapshot.live_entries) == 0:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.NOT_EVALUABLE,
            admission_status=LiveAdmissionStatus.NOT_EVALUABLE_ZERO_LIVE_OR_EMPTY_SCOPE,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_ZERO_LIVE_DAY,
                    field="live_snapshot",
                    key=(request.trade_date.isoformat(),),
                    message="M12 RS-05 verified 0 LIVE_EXISTING mainlines on trade_date",
                ),
            ),
        )

    if not require_target_scope:
        # E2 cross-comparison
        if len(live_existing_entries) == 0:
            return _AdmissionResult(
                outcome_status=ArtifactStatus.NOT_EVALUABLE,
                admission_status=LiveAdmissionStatus.NOT_EVALUABLE_ZERO_LIVE_OR_EMPTY_SCOPE,
                diagnostics=(
                    *live_snapshot.diagnostics,
                    Diagnostic(
                        code=M09_ZERO_LIVE_DAY,
                        field="live_snapshot",
                        key=(request.trade_date.isoformat(),),
                        message="M12 RS-05 verified 0 LIVE_EXISTING mainlines on trade_date",
                    ),
                ),
            )
        return _AdmissionResult(
            outcome_status=ArtifactStatus.COMPLETE,
            admission_status=LiveAdmissionStatus.ADMITTED_LIVE_EXISTING,
            live_entries_by_id=live_existing_entries,
            open_trading_dates=calendar.open_trading_dates_window,
            diagnostics=live_snapshot.diagnostics,
        )

    # Target mainline check for E1 / E3 / E4 / E5
    assert isinstance(
        request,
        (
            SingleMainlineCycleRequest,
            FadeR1StructuralRequest,
            FadeR2SentimentRequest,
            MainlinePersistenceRequest,
        ),
    )
    target_id = request.mainline_id
    target_entry = entries_by_id.get(target_id)
    if target_entry is None or not target_entry.is_live_existing:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="mainline_id",
                    key=(target_id,),
                    message=f"Target {target_id!r} is not an active LIVE_EXISTING mainline (AP-R7 gate)",
                ),
            ),
        )

    # Live entry exists: distinguish missing Scope (UNKNOWN) vs invalid/implicit scope_version (BLOCKED)
    if target_entry.scope_version is None:
        if not require_non_empty_members:
            # E5 only needs verified LIVE_EXISTING mainline_id; scope_version missing still OK if not needed?
            # Wait: Contract §3.1(4) applies to E1-E5 when target mainline scope is unverifiable.
            return _AdmissionResult(
                outcome_status=ArtifactStatus.UNKNOWN,
                admission_status=LiveAdmissionStatus.UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE,
                diagnostics=(
                    *live_snapshot.diagnostics,
                    Diagnostic(
                        code=M09_LIVE_OR_SCOPE_UNKNOWN,
                        field="scope_version",
                        key=(target_id,),
                        message=f"Target LIVE_EXISTING mainline {target_id!r} has missing/unverifiable Scope (UNKNOWN != empty)",
                    ),
                ),
            )
        return _AdmissionResult(
            outcome_status=ArtifactStatus.UNKNOWN,
            admission_status=LiveAdmissionStatus.UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_LIVE_OR_SCOPE_UNKNOWN,
                    field="scope_version",
                    key=(target_id,),
                    message=f"Target LIVE_EXISTING mainline {target_id!r} has missing/unverifiable Scope (UNKNOWN != empty)",
                ),
            ),
        )

    if is_forbidden_implicit_version(target_entry.scope_version):
        return _AdmissionResult(
            outcome_status=ArtifactStatus.BLOCKED,
            admission_status=LiveAdmissionStatus.BLOCKED_NOT_LIVE_OR_UNVERIFIED,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_AP_R7_NOT_LIVE_OR_BLOCKED,
                    field="scope_version",
                    key=(target_id, target_entry.scope_version),
                    message="Target mainline scope_version is blank or an implicit latest sentinel",
                ),
            ),
        )

    dedup_members = tuple(sorted(set(target_entry.member_stock_ids)))
    dedup_roots = tuple(sorted(set(target_entry.member_root_ids)))
    if require_non_empty_members and len(dedup_members) == 0:
        return _AdmissionResult(
            outcome_status=ArtifactStatus.NOT_EVALUABLE,
            admission_status=LiveAdmissionStatus.NOT_EVALUABLE_ZERO_LIVE_OR_EMPTY_SCOPE,
            scope_version=target_entry.scope_version,
            diagnostics=(
                *live_snapshot.diagnostics,
                Diagnostic(
                    code=M09_EMPTY_VERIFIED_SCOPE,
                    field="member_stock_ids",
                    key=(target_id, target_entry.scope_version),
                    message=f"Verified Scope {target_entry.scope_version!r} contains 0 members",
                ),
            ),
        )

    return _AdmissionResult(
        outcome_status=ArtifactStatus.COMPLETE,
        admission_status=LiveAdmissionStatus.ADMITTED_LIVE_EXISTING,
        scope_version=target_entry.scope_version,
        dedup_members=dedup_members,
        member_root_ids=dedup_roots,
        live_entries_by_id=live_existing_entries,
        open_trading_dates=calendar.open_trading_dates_window,
        diagnostics=live_snapshot.diagnostics,
    )


# ---------------------------------------------------------------------------
# C8: Six-Group Hard Invariant Verification & M12 Append-Only Handover
# ---------------------------------------------------------------------------


def verify_m09_invariants(artifact: M09Artifact) -> tuple[Diagnostic, ...]:
    """Verify all 6 hard invariant groups per Contract §2.4 (zero silent repair)."""

    violations: list[Diagnostic] = []

    def _viol(field: str, msg: str) -> None:
        violations.append(
            Diagnostic(
                code=M09_INVARIANT_VIOLATION,
                field=field,
                key=(artifact.entry_kind.value, artifact.study_version),
                message=msg,
            )
        )

    # Group 1: CURRENT_READ & zero formal side effects (unconditional)
    if artifact.read_semantics != READ_SEMANTICS_PHASE1A:
        _viol(
            "read_semantics",
            f"Invariant violation: read_semantics must always be {READ_SEMANTICS_PHASE1A!r}",
        )
    if artifact.formal_fade_confirmed is not False:
        _viol("formal_fade_confirmed", "formal_fade_confirmed must always be False")
    if artifact.live_exit_applied is not False:
        _viol("live_exit_applied", "live_exit_applied must always be False")

    # Group 2 & 3 (E1)
    if isinstance(artifact, SingleMainlineCycleResult):
        for ref in artifact.core_dependency_refs:
            low = ref.lower()
            if any(m in low for m in _FORBIDDEN_CORE_DEP_MARKERS):
                _viol(
                    "core_dependency_refs",
                    f"Forbidden historical M09 or RC-08b reference in core_dependency_refs: {ref!r}",
                )
        if artifact.multi_axis_state is not None:
            ma = artifact.multi_axis_state
            otc = ma.optional_transition_comparison
            if not otc.isolated_post_core_channel:
                _viol(
                    "optional_transition_comparison.isolated_post_core_channel",
                    "optional_transition_comparison must remain isolated post-core channel",
                )
            if otc.used_in_core_calculation:
                _viol(
                    "optional_transition_comparison.used_in_core_calculation",
                    "optional_transition_comparison must never be used in core calculation",
                )
            if (
                otc.status is not OptionalTransitionStatus.NOT_EVALUABLE
                or otc.prior_e1_pinned_ref is not None
            ):
                _viol(
                    "optional_transition_comparison",
                    "Before OPEN-M09-08 approval, optional_transition_comparison must be NOT_EVALUABLE with prior_e1_pinned_ref=None",
                )
            if ma.single_line_style_axis.contains_cross_line_ranking:
                _viol(
                    "single_line_style_axis.contains_cross_line_ranking",
                    "Single-line style axis must never contain cross-line ranking",
                )
            if not ma.sentiment_axis.decoupled_from_leader_four_state:
                _viol(
                    "sentiment_axis.decoupled_from_leader_four_state",
                    "Sentiment axis must remain decoupled from leader_four_state (R-c10)",
                )
            if not ma.risk_axis.weighted_score_disabled:
                _viol(
                    "risk_axis.weighted_score_disabled",
                    "Risk axis weighted total score must remain permanently disabled",
                )
        if artifact.evidence_layer is not None:
            ev = artifact.evidence_layer
            zj = ev.zhongjun_three_tier
            if not zj.high_amount_not_zhongjun_identity:
                _viol(
                    "zhongjun_three_tier.high_amount_not_zhongjun_identity",
                    "high_amount_not_zhongjun_identity must always be True",
                )
            if zj.formal_zhongjun_anchor_set_status is ZhongjunAnchorSetStatus.FORMAL_ANCHORS_PRESENT:
                if len(zj.formal_zhongjun_anchors) < 1:
                    _viol(
                        "zhongjun_three_tier.formal_zhongjun_anchors",
                        "FORMAL_ANCHORS_PRESENT requires >= 1 formal zhongjun anchor",
                    )
                ids = [a.stock_id for a in zj.formal_zhongjun_anchors]
                if ids != sorted(set(ids)):
                    _viol(
                        "zhongjun_three_tier.formal_zhongjun_anchors",
                        "formal_zhongjun_anchors must be strictly sorted unique by stock_id",
                    )
            else:
                if len(zj.formal_zhongjun_anchors) != 0:
                    _viol(
                        "zhongjun_three_tier.formal_zhongjun_anchors",
                        f"{zj.formal_zhongjun_anchor_set_status.value} must have empty formal_zhongjun_anchors",
                    )
            if not ev.isolated_unconfirmed_candidates.not_formal_role_anchor:
                _viol(
                    "isolated_unconfirmed_candidates.not_formal_role_anchor",
                    "not_formal_role_anchor must always be True",
                )
            for dim_name, dim in (
                ("turnover_activity_density", ev.primacy_comparison_facts.turnover_activity_density),
                ("capital_inflow_continuity", ev.primacy_comparison_facts.capital_inflow_continuity),
                ("upward_breadth", ev.primacy_comparison_facts.upward_breadth),
            ):
                if dim.status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
                    if not _is_non_empty_str(dim.evidence_ref) or not _is_non_empty_str(
                        dim.basis_id
                    ):
                        _viol(
                            f"primacy_comparison_facts.{dim_name}",
                            "COMPLETE/PARTIAL ComparisonDimensionEvidence requires non-empty evidence_ref and basis_id",
                        )
        if artifact.belief_layer is not None:
            bl = artifact.belief_layer
            if bl.m07_belief_proxy_usage_mode != BELIEF_PROXY_USAGE_MODE:
                _viol(
                    "belief_layer.m07_belief_proxy_usage_mode",
                    f"m07_belief_proxy_usage_mode must be {BELIEF_PROXY_USAGE_MODE!r}",
                )
            if bl.formal_belief_metric_frozen:
                _viol(
                    "belief_layer.formal_belief_metric_frozen",
                    "formal_belief_metric_frozen must be False (OQ-18 unfrozen)",
                )
            if bl.m06_m07_re_evaluation_triggered:
                _viol(
                    "belief_layer.m06_m07_re_evaluation_triggered",
                    "m06_m07_re_evaluation_triggered must always be False",
                )
        if artifact.artifact_status is ArtifactStatus.FAILED:
            if artifact.multi_axis_state is not None:
                _viol(
                    "multi_axis_state",
                    "FAILED E1 artifact must clear multi_axis_state to None",
                )

    # Group 3 (E2)
    elif isinstance(artifact, CrossMainlineComparisonResult):
        if artifact.backwrite_to_single_line:
            _viol("backwrite_to_single_line", "backwrite_to_single_line must be False")
        if artifact.artifact_status is ArtifactStatus.FAILED:
            if artifact.primacy_comparison_evidence or artifact.style_comparison_view:
                _viol(
                    "primacy_comparison_evidence",
                    "FAILED E2 artifact must clear comparison outputs",
                )

    # Group 4 (E3)
    elif isinstance(artifact, FadeR1StructuralResult):
        if artifact.r2_dependency != DEPENDENCY_NONE:
            _viol("r2_dependency", "r2_dependency must always be NONE")
        if artifact.cycle_risk_gate_dependency != DEPENDENCY_NONE:
            _viol(
                "cycle_risk_gate_dependency",
                "cycle_risk_gate_dependency must always be NONE",
            )
        if (
            artifact.form_c_pierce_only_observation is not None
            and artifact.form_c_pierce_only_observation.direct_candidate_eligible
        ):
            _viol(
                "form_c_pierce_only_observation.direct_candidate_eligible",
                "Form C pierce-only must always have direct_candidate_eligible=False (Ruling 3)",
            )
        if (
            artifact.r1_signal_layer is R1SignalLayer.OBSERVATION_SIGNAL_PIERCE_ONLY
            and artifact.direct_candidate_eligible
        ):
            _viol(
                "direct_candidate_eligible",
                "Pierce-only R1 signal must never set direct_candidate_eligible=True",
            )
        if artifact.artifact_status is ArtifactStatus.FAILED:
            if (
                artifact.r1_signal_layer is not R1SignalLayer.FAILED
                or artifact.direct_candidate_eligible
            ):
                _viol(
                    "r1_signal_layer",
                    "FAILED E3 artifact must have r1_signal_layer=FAILED and direct_candidate_eligible=False",
                )

    # Group 4 (E4)
    elif isinstance(artifact, FadeR2SentimentResult):
        if artifact.r1_dependency != DEPENDENCY_NONE:
            _viol("r1_dependency", "r1_dependency must always be NONE")
        if artifact.cycle_risk_gate_dependency != DEPENDENCY_NONE:
            _viol(
                "cycle_risk_gate_dependency",
                "cycle_risk_gate_dependency must always be NONE",
            )
        pa = artifact.path_a_extreme_limit_down
        cov = artifact.coverage_and_denominator_audit
        pb = artifact.path_b_ordinary_big_loss_observation
        if pa is not None:
            if pa.direct_candidate_eligible:
                _viol(
                    "path_a_extreme_limit_down.direct_candidate_eligible",
                    "Path A direct_candidate_eligible must always be False",
                )
            if pa.threshold_ge_50pct_hit is True:
                if (
                    pa.candidate_confirmation_authority
                    is not R2ConfirmationAuthority.OWNER_TONY_REQUIRED
                ):
                    _viol(
                        "path_a_extreme_limit_down.candidate_confirmation_authority",
                        "Path A >=50% must lock candidate_confirmation_authority=OWNER_TONY_REQUIRED",
                    )
                if artifact.direct_candidate_eligible and (
                    pb is None or pb.path_b_state is not R2PathBState.FROZEN_RULE_TRIGGERED
                ):
                    _viol(
                        "direct_candidate_eligible",
                        "Outer direct_candidate_eligible must remain False when Path B is unfrozen",
                    )
        if cov is not None and cov.coverage_state is R2CoverageState.RELIABLE_COVERAGE:
            if (
                cov.known_limit_denom is None
                or cov.unknown_or_na_count is None
                or pa is None
                or pa.limit_down_count is None
                or not (0 <= pa.limit_down_count <= cov.known_limit_denom <= cov.dedup_member_count)
                or cov.known_limit_denom <= 0
                or cov.known_limit_denom + cov.unknown_or_na_count != cov.dedup_member_count
            ):
                _viol(
                    "coverage_and_denominator_audit",
                    "MC1 count/denominator conservation invariant violated",
                )
            else:
                expected_hit = 2 * pa.limit_down_count >= cov.known_limit_denom
                if pa.threshold_ge_50pct_hit is not expected_hit:
                    _viol(
                        "path_a_extreme_limit_down.threshold_ge_50pct_hit",
                        "threshold_ge_50pct_hit must match exact integer 2*limit_down_count >= known_limit_denom",
                    )
        if pb is not None:
            if pb.mainline_limit_up_count == 0:
                if pb.zero_limit_up_fact is not True or pb.loss_to_limit_up_ratio is not None:
                    _viol(
                        "path_b_ordinary_big_loss_observation",
                        "Zero limit-up requires zero_limit_up_fact=True and loss_to_limit_up_ratio=None",
                    )
            elif pb.mainline_limit_up_count is None:
                if pb.zero_limit_up_fact is not None or pb.loss_to_limit_up_ratio is not None:
                    _viol(
                        "path_b_ordinary_big_loss_observation",
                        "Missing limit-up count requires zero_limit_up_fact=None and loss_to_limit_up_ratio=None",
                    )
            elif pb.mainline_limit_up_count > 0:
                if pb.zero_limit_up_fact is not False:
                    _viol(
                        "path_b_ordinary_big_loss_observation.zero_limit_up_fact",
                        "Positive limit-up count requires zero_limit_up_fact=False",
                    )
            if pb.path_b_state in (
                R2PathBState.FROZEN_RULE_TRIGGERED,
                R2PathBState.NO_COLLAPSE_EVIDENCE,
                R2PathBState.RULE_TBD_OBSERVATION_ONLY,
            ):
                if pb.benchmark_basis_matched is not True:
                    _viol(
                        "path_b_ordinary_big_loss_observation.benchmark_basis_matched",
                        "Path B EB1/EB2/EB3 requires benchmark_basis_matched=True",
                    )
        if artifact.artifact_status is ArtifactStatus.FAILED:
            if (
                artifact.r2_signal_layer is not R2SignalLayer.FAILED
                or artifact.direct_candidate_eligible
            ):
                _viol(
                    "r2_signal_layer",
                    "FAILED E4 artifact must have r2_signal_layer=FAILED and direct_candidate_eligible=False",
                )

    # Group 5 (E5)
    elif isinstance(artifact, MainlinePersistenceResult):
        if artifact.backwrite_to_cycle_or_fade:
            _viol("backwrite_to_cycle_or_fade", "backwrite_to_cycle_or_fade must be False")
        if artifact.triggers_live_or_fade:
            _viol("triggers_live_or_fade", "triggers_live_or_fade must be False")
        gap_dates = tuple(g.trade_date for g in artifact.gap_and_discontinuity_audit)
        if tuple(sorted(artifact.missing_trading_dates)) != artifact.missing_trading_dates:
            _viol("missing_trading_dates", "missing_trading_dates must be sorted ascending")
        if gap_dates != artifact.missing_trading_dates:
            _viol(
                "gap_and_discontinuity_audit",
                "gap_and_discontinuity_audit dates must match missing_trading_dates 1-to-1",
            )
        for m_name, metric in (
            ("consecutive_analyzed_trading_days", artifact.consecutive_analyzed_trading_days),
            (
                "strength_persistence_stats.consecutive_strong_days",
                artifact.strength_persistence_stats.consecutive_strong_days,
            ),
            (
                "strength_persistence_stats.consecutive_weak_days",
                artifact.strength_persistence_stats.consecutive_weak_days,
            ),
            ("risk_observation_persistence_stats", artifact.risk_observation_persistence_stats),
        ):
            if metric.status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
                if metric.days is not None:
                    _viol(
                        m_name,
                        f"Non-VALID/PARTIAL persistence metric ({metric.status.value}) must have days=None",
                    )

    return _dedup_sort_diagnostics(violations)


def enforce_m09_invariants(artifact: M09Artifact) -> M09Artifact:
    """Enforce Contract §2.4 invariants; on any violation clear conclusions and seal as FAILED/WITHHELD."""

    violations = verify_m09_invariants(artifact)
    if not violations:
        return artifact

    merged_diags = _dedup_sort_diagnostics((*artifact.diagnostics, *violations))
    if isinstance(artifact, SingleMainlineCycleResult):
        failed = replace(
            artifact,
            artifact_status=ArtifactStatus.FAILED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            multi_axis_state=None,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            component_statuses=(
                SectionStatusEntry("ADMISSION", ArtifactStatus.COMPLETE),
                SectionStatusEntry("BELIEF_REFS", ArtifactStatus.FAILED),
                SectionStatusEntry("CORE_AXES", ArtifactStatus.FAILED),
                SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.FAILED),
            ),
            diagnostics=merged_diags,
        )
    elif isinstance(artifact, CrossMainlineComparisonResult):
        failed = replace(
            artifact,
            artifact_status=ArtifactStatus.FAILED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            participating_mainline_refs=(),
            primacy_ranking_status=ArtifactStatus.FAILED,
            primacy_comparison_evidence=(),
            style_comparison_view=(),
            backwrite_to_single_line=False,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=merged_diags,
        )
    elif isinstance(artifact, FadeR1StructuralResult):
        failed = replace(
            artifact,
            artifact_status=ArtifactStatus.FAILED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            form_a_pullback_break_evidence=None,
            form_b_unilateral_crash_observation=None,
            form_c_pierce_only_observation=None,
            r1_signal_layer=R1SignalLayer.FAILED,
            direct_candidate_eligible=False,
            required_next_step=R1NextStepAuthority.NONE,
            r2_dependency=DEPENDENCY_NONE,
            cycle_risk_gate_dependency=DEPENDENCY_NONE,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=merged_diags,
        )
    elif isinstance(artifact, FadeR2SentimentResult):
        failed = replace(
            artifact,
            artifact_status=ArtifactStatus.FAILED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            coverage_and_denominator_audit=None,
            path_a_extreme_limit_down=None,
            path_b_ordinary_big_loss_observation=None,
            r2_signal_layer=R2SignalLayer.FAILED,
            direct_candidate_eligible=False,
            candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
            r1_dependency=DEPENDENCY_NONE,
            cycle_risk_gate_dependency=DEPENDENCY_NONE,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=merged_diags,
        )
    elif isinstance(artifact, MainlinePersistenceResult):
        failed_m = PersistenceMetricValue(
            status=ArtifactStatus.FAILED, days=None, reason_codes=(M09_INVARIANT_VIOLATION,)
        )
        failed = replace(
            artifact,
            artifact_status=ArtifactStatus.FAILED,
            digest_publish_eligibility=PublishEligibility.WITHHELD,
            publish_eligibility=PublishEligibility.WITHHELD,
            consecutive_analyzed_trading_days=failed_m,
            strength_persistence_stats=StrengthPersistenceStats(failed_m, failed_m),
            risk_observation_persistence_stats=failed_m,
            backwrite_to_cycle_or_fade=False,
            triggers_live_or_fade=False,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=merged_diags,
        )
    else:  # pragma: no cover
        raise TypeError(f"Unsupported M09 artifact type: {type(artifact)!r}")
    return _seal_artifact(failed)


def apply_handover_receipt(
    artifact: M09Artifact,
    *,
    persist_to_m12: bool,
    receipt: M09HandoverReceipt | None = None,
    handover_exception: str | None = None,
) -> M09RunOutput:
    """Apply M12 3-state handover coverage (Contract §3.2(6) & U-M09-11).

    Never mutates computed content, artifact_status, digest_publish_eligibility, or content_digest.
    """

    if not persist_to_m12:
        final_pub = (
            PublishEligibility.WITHHELD
            if artifact.digest_publish_eligibility is PublishEligibility.WITHHELD
            else PublishEligibility.NOT_PUBLISHED
        )
        updated = replace(artifact, publish_eligibility=final_pub)
        return M09RunOutput(
            entry_kind=artifact.entry_kind,
            artifact=updated,
            job_status=artifact.artifact_status,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=final_pub,
            pinned_version_ref=None,
            handover_diagnostics=(),
        )

    # persist_to_m12 == True: must satisfy ALL 3 success conditions; complete complement -> SAVE_FAILED
    if (
        handover_exception is None
        and receipt is not None
        and receipt.save_status is SaveStatus.SAVED
        and _is_non_empty_str(receipt.pinned_version_ref)
        and receipt.echoed_content_digest == artifact.content_digest
    ):
        final_pub = artifact.digest_publish_eligibility
        updated = replace(artifact, publish_eligibility=final_pub)
        return M09RunOutput(
            entry_kind=artifact.entry_kind,
            artifact=updated,
            job_status=artifact.artifact_status,
            save_status=SaveStatus.SAVED,
            publish_eligibility=final_pub,
            pinned_version_ref=receipt.pinned_version_ref,
            handover_diagnostics=(),
        )

    # Save failure (complete complement)
    if handover_exception is not None:
        code = M09_M12_SAVE_FAILED
        msg = f"M12 save_m09_artifact raised exception: {handover_exception}"
    elif receipt is None:
        code = M09_M12_SAVE_FAILED
        msg = "M12 save_m09_artifact returned None or handover_port was not provided"
    elif receipt.error_code == M09_STUDY_VERSION_CONFLICT:
        code = M09_STUDY_VERSION_CONFLICT
        msg = "M12 rejected study_version conflict (same (entry_kind, study_version) with different content_digest)"
    elif receipt.save_status is not SaveStatus.SAVED:
        code = M09_M12_SAVE_FAILED
        msg = f"M12 save_m09_artifact returned non-SAVED status: {receipt.save_status.value}"
    elif not _is_non_empty_str(receipt.pinned_version_ref):
        code = M09_M12_SAVE_FAILED
        msg = "M12 save_m09_artifact returned empty or blank pinned_version_ref"
    else:
        code = M09_PINNED_VERSION_MISMATCH
        msg = "M12 save_m09_artifact echoed_content_digest does not match artifact.content_digest"

    updated = replace(artifact, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
    return M09RunOutput(
        entry_kind=artifact.entry_kind,
        artifact=updated,
        job_status=ArtifactStatus.FAILED,
        save_status=SaveStatus.SAVE_FAILED,
        publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        pinned_version_ref=None,
        handover_diagnostics=(
            Diagnostic(
                code=code,
                field="m12_handover",
                key=(artifact.entry_kind.value, artifact.study_version),
                message=msg,
            ),
        ),
    )


def _execute_handover(
    artifact: M09Artifact,
    *,
    request_run_id: str,
    request_cutoff_at: datetime,
    persist_to_m12: bool,
    handover_port: M12M09HandoverPort | None,
    pure_receipt: M09HandoverReceipt | None = None,
    pure_exception: str | None = None,
) -> M09RunOutput:
    enforced = enforce_m09_invariants(artifact)
    if not persist_to_m12:
        return apply_handover_receipt(enforced, persist_to_m12=False)
    if handover_port is not None:
        try:
            receipt = handover_port.save_m09_artifact(
                enforced, run_id=request_run_id, cutoff_at=request_cutoff_at
            )
            return apply_handover_receipt(
                enforced, persist_to_m12=True, receipt=receipt
            )
        except Exception as exc:
            return apply_handover_receipt(
                enforced,
                persist_to_m12=True,
                handover_exception=f"{type(exc).__name__}: {exc}",
            )
    return apply_handover_receipt(
        enforced,
        persist_to_m12=True,
        receipt=pure_receipt,
        handover_exception=pure_exception,
    )


def _p1_failed_output(
    entry_kind: M09EntryKind, diagnostics: Sequence[Diagnostic]
) -> M09RunOutput:
    return M09RunOutput(
        entry_kind=entry_kind,
        artifact=None,
        job_status=ArtifactStatus.FAILED,
        save_status=SaveStatus.NOT_ATTEMPTED,
        publish_eligibility=PublishEligibility.WITHHELD,
        pinned_version_ref=None,
        handover_diagnostics=_dedup_sort_diagnostics(diagnostics),
    )


# ---------------------------------------------------------------------------
# C4: Entry E1 (RC-09a) Single Mainline Daily Cycle State
# ---------------------------------------------------------------------------


def _evaluate_optional_belief_ref(
    *,
    source_module: str,
    requested_ref: str | None,
    view: OptionalBeliefAssetView | None,
    mainline_id: str,
    member_root_ids: tuple[str, ...],
    trade_date: date,
    request_cutoff: datetime,
) -> tuple[BeliefRefStatus, str | None, tuple[str, ...], str | None, bool, tuple[Diagnostic, ...]]:
    """Return (ref_status, pinned_ref, m06_summaries, m07_proxy_ref, read_failed, diagnostics)."""

    if requested_ref is None:
        return (
            BeliefRefStatus.NOT_PROVIDED_OR_UNPUBLISHED,
            None,
            (),
            None,
            False,
            (),
        )

    if view is None:
        return (
            BeliefRefStatus.NOT_PROVIDED_OR_UNPUBLISHED,
            None,
            (),
            None,
            False,
            (
                Diagnostic(
                    code=M09_BELIEF_REF_NOT_PROVIDED_OR_UNPUBLISHED,
                    field=f"{source_module.lower()}_pinned_version_ref",
                    key=(mainline_id, requested_ref),
                    message=f"Optional {source_module} belief asset not available",
                ),
            ),
        )

    if (
        view.read_status is ArtifactStatus.FAILED
        or view.artifact_status is ArtifactStatus.FAILED
    ):
        return (
            BeliefRefStatus.NOT_PROVIDED_OR_UNPUBLISHED,
            None,
            (),
            None,
            True,
            (
                *view.diagnostics,
                Diagnostic(
                    code=M09_UPSTREAM_READ_FAILED,
                    field=f"{source_module.lower()}_pinned_version_ref",
                    key=(mainline_id, requested_ref),
                    message=f"Explicit optional {source_module} belief read returned FAILED",
                ),
            ),
        )

    if (
        view.read_status is not ArtifactStatus.COMPLETE
        or view.save_status is not SaveStatus.SAVED
        or view.publish_eligibility not in _PUBLISHABLE_ALLOWED
    ):
        return (
            BeliefRefStatus.NOT_PROVIDED_OR_UNPUBLISHED,
            None,
            (),
            None,
            False,
            (
                *view.diagnostics,
                Diagnostic(
                    code=M09_BELIEF_REF_NOT_PROVIDED_OR_UNPUBLISHED,
                    field=f"{source_module.lower()}_pinned_version_ref",
                    key=(mainline_id, requested_ref),
                    message=f"Optional {source_module} belief asset is unsaved or unpublished",
                ),
            ),
        )

    if not is_valid_aware_datetime(view.cutoff_at):
        return (
            BeliefRefStatus.REF_REJECTED_BINDING_MISMATCH,
            None,
            (),
            None,
            False,
            (
                *view.diagnostics,
                Diagnostic(
                    code=M09_INVALID_CUTOFF,
                    field=f"{source_module.lower()}_pinned_version_ref",
                    key=(mainline_id, requested_ref),
                    message=f"Optional {source_module} belief asset cutoff_at is not aware",
                ),
            ),
        )

    assert view.cutoff_at is not None
    if not check_cutoff_not_after(view.cutoff_at, request_cutoff):
        return (
            BeliefRefStatus.REF_REJECTED_BINDING_MISMATCH,
            None,
            (),
            None,
            False,
            (
                *view.diagnostics,
                Diagnostic(
                    code=M09_CUTOFF_ORDER_VIOLATION,
                    field=f"{source_module.lower()}_pinned_version_ref",
                    key=(mainline_id, requested_ref),
                    message=f"Optional {source_module} belief asset cutoff_at exceeds request.cutoff_at",
                ),
            ),
        )

    scope_match = (view.mainline_id == mainline_id) or (
        view.mainline_id is None
        and len(member_root_ids) > 0
        and set(view.member_root_ids) == set(member_root_ids)
    )
    if (
        view.source_module != source_module
        or view.pinned_version_ref != requested_ref
        or view.read_semantics != READ_SEMANTICS_PHASE1A
        or view.trade_date != trade_date
        or not scope_match
    ):
        return (
            BeliefRefStatus.REF_REJECTED_BINDING_MISMATCH,
            None,
            (),
            None,
            False,
            (
                *view.diagnostics,
                Diagnostic(
                    code=M09_BELIEF_REF_REJECTED_BINDING_MISMATCH,
                    field=f"{source_module.lower()}_pinned_version_ref",
                    key=(mainline_id, requested_ref),
                    message=f"Optional {source_module} belief asset binding/scope/date mismatch (rejected without re-evaluation)",
                ),
            ),
        )

    return (
        BeliefRefStatus.CONSUMED_PINNED,
        view.pinned_version_ref,
        _dedup_sort_strs(view.qualitative_summary_refs),
        view.belief_proxy_view_ref,
        False,
        view.diagnostics,
    )


def evaluate_single_mainline_cycle_from_inputs(
    request: SingleMainlineCycleRequest,
    inputs: M09E1PureInputs,
    *,
    handover_port: M12M09HandoverPort | None = None,
    handover_receipt: M09HandoverReceipt | None = None,
    handover_exception: str | None = None,
) -> M09RunOutput:
    """Pure deterministic E1 (RC-09a) evaluator over immutable typed inputs (zero mocks/I/O)."""

    study_version = derive_study_version(request)
    adm = _evaluate_stage_a_admission(
        request=request,
        expected_entry=M09EntryKind.E1_SINGLE_CYCLE,
        calendar=inputs.calendar,
        live_snapshot=inputs.live_snapshot,
        injected_payload=inputs.injected_payload,
        require_target_scope=True,
        require_non_empty_members=True,
    )
    if adm.p1_failed:
        return _p1_failed_output(M09EntryKind.E1_SINGLE_CYCLE, adm.diagnostics)

    if adm.outcome_status is not ArtifactStatus.COMPLETE:
        early = _seal_artifact(
            SingleMainlineCycleResult(
                entry_kind=M09EntryKind.E1_SINGLE_CYCLE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=(
                    request.live_snapshot_version
                    if not is_forbidden_implicit_version(request.live_snapshot_version)
                    else None
                ),
                mainline_id=request.mainline_id if _is_non_empty_str(request.mainline_id) else None,
                scope_version=adm.scope_version,
                live_admission_status=adm.admission_status,
                artifact_status=adm.outcome_status,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                core_dependency_refs=(),
                multi_axis_state=None,
                evidence_layer=None,
                belief_layer=None,
                open_rule_disclosures=E1_DEFAULT_OPEN_DISCLOSURES,
                component_statuses=(
                    SectionStatusEntry("ADMISSION", adm.outcome_status),
                    SectionStatusEntry("BELIEF_REFS", ArtifactStatus.NOT_EVALUABLE),
                    SectionStatusEntry("CORE_AXES", ArtifactStatus.NOT_EVALUABLE),
                    SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.COMPLETE),
                ),
                content_digest="",
                diagnostics=adm.diagnostics,
            )
        )
        return _execute_handover(
            early,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    assert adm.scope_version is not None
    scope_version = adm.scope_version
    mainline_id = request.mainline_id
    dedup_members = adm.dedup_members
    member_count = len(dedup_members)

    diags: list[Diagnostic] = list(adm.diagnostics)
    core_dep_refs: list[str] = [request.live_snapshot_version]

    # --- Validate M01 facts ---
    m01 = inputs.m01_facts
    if m01 is None:
        m01_failed = True
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="m01_facts",
                key=(mainline_id,),
                message="M01 mainline facts missing",
            )
        )
    elif m01.read_status is ArtifactStatus.FAILED:
        m01_failed = True
        diags.extend(m01.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="m01_facts",
                key=(mainline_id,),
                message="M01 mainline facts returned FAILED",
            )
        )
    else:
        m01_failed = False

    if m01_failed:
        failed_art = _seal_artifact(
            SingleMainlineCycleResult(
                entry_kind=M09EntryKind.E1_SINGLE_CYCLE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                core_dependency_refs=_dedup_sort_strs(core_dep_refs),
                multi_axis_state=None,
                evidence_layer=None,
                belief_layer=None,
                open_rule_disclosures=E1_DEFAULT_OPEN_DISCLOSURES,
                component_statuses=(
                    SectionStatusEntry("ADMISSION", ArtifactStatus.COMPLETE),
                    SectionStatusEntry("BELIEF_REFS", ArtifactStatus.NOT_EVALUABLE),
                    SectionStatusEntry("CORE_AXES", ArtifactStatus.FAILED),
                    SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.COMPLETE),
                ),
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed_art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    assert m01 is not None
    diags.extend(m01.diagnostics)
    core_statuses: list[ArtifactStatus] = []

    if (
        m01.trade_date != request.trade_date
        or m01.read_semantics != READ_SEMANTICS_PHASE1A
        or m01.member_count != member_count
        or m01.read_status is ArtifactStatus.BLOCKED
    ):
        core_statuses.append(ArtifactStatus.BLOCKED)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                field="m01_facts",
                key=(mainline_id,),
                message="M01 facts blocked or trade_date/read_semantics/member_count mismatch",
            )
        )
    elif m01.read_status is ArtifactStatus.UNKNOWN:
        core_statuses.append(ArtifactStatus.UNKNOWN)

    # --- Validate M02 pinned market environment ---
    m02 = inputs.m02_env
    m02_axis_reasons: list[str] = []
    m02_belief_ctx_ref: str | None = None
    if request.m02_pinned_version_ref is None:
        m02_axis_status = ArtifactStatus.BLOCKED
        m02_axis_reasons.append(M09_UPSTREAM_UNPINNED_OR_MISMATCH)
        core_statuses.append(ArtifactStatus.BLOCKED)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                field="m02_pinned_version_ref",
                key=(mainline_id,),
                message="Required pinned M02 reference not provided for E1 market_env_axis",
            )
        )
        market_env_axis = MarketEnvAxisView(
            status=m02_axis_status,
            m02_pinned_version_ref=None,
            summary_ref=None,
            external_reference_mode=EXTERNAL_REFERENCE_MODE,
            reason_codes=tuple(sorted(set(m02_axis_reasons))),
        )
    elif (
        m02 is None
        or m02.read_status is ArtifactStatus.FAILED
        or m02.artifact_status is ArtifactStatus.FAILED
    ):
        if m02 is not None:
            diags.extend(m02.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="m02_pinned_version_ref",
                key=(mainline_id, request.m02_pinned_version_ref),
                message="M02 pinned market environment read returned FAILED",
            )
        )
        failed_art = _seal_artifact(
            SingleMainlineCycleResult(
                entry_kind=M09EntryKind.E1_SINGLE_CYCLE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                core_dependency_refs=_dedup_sort_strs(core_dep_refs),
                multi_axis_state=None,
                evidence_layer=None,
                belief_layer=None,
                open_rule_disclosures=E1_DEFAULT_OPEN_DISCLOSURES,
                component_statuses=(
                    SectionStatusEntry("ADMISSION", ArtifactStatus.COMPLETE),
                    SectionStatusEntry("BELIEF_REFS", ArtifactStatus.NOT_EVALUABLE),
                    SectionStatusEntry("CORE_AXES", ArtifactStatus.FAILED),
                    SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.COMPLETE),
                ),
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed_art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )
    else:
        diags.extend(m02.diagnostics)
        m02_bad_cutoff = not is_valid_aware_datetime(m02.cutoff_at)
        m02_cutoff_inv = (
            False
            if m02_bad_cutoff
            else not check_cutoff_not_after(m02.cutoff_at, request.cutoff_at)  # type: ignore[arg-type]
        )
        if m02_bad_cutoff or m02_cutoff_inv:
            code = M09_INVALID_CUTOFF if m02_bad_cutoff else M09_CUTOFF_ORDER_VIOLATION
            m02_axis_status = ArtifactStatus.BLOCKED
            m02_axis_reasons.append(code)
            core_statuses.append(ArtifactStatus.BLOCKED)
            diags.append(
                Diagnostic(
                    code=code,
                    field="m02_pinned_version_ref",
                    key=(mainline_id, request.m02_pinned_version_ref),
                    message="M02 cutoff_at invalid or violates causal non-inversion",
                )
            )
            market_env_axis = MarketEnvAxisView(
                status=m02_axis_status,
                m02_pinned_version_ref=request.m02_pinned_version_ref,
                summary_ref=None,
                external_reference_mode=EXTERNAL_REFERENCE_MODE,
                reason_codes=tuple(sorted(set(m02_axis_reasons))),
            )
        elif (
            m02.read_status is not ArtifactStatus.COMPLETE
            or m02.save_status is not SaveStatus.SAVED
            or m02.pinned_version_ref != request.m02_pinned_version_ref
            or m02.trade_date != request.trade_date
            or m02.read_semantics != READ_SEMANTICS_PHASE1A
            or m02.publish_eligibility not in _PUBLISHABLE_ALLOWED
        ):
            m02_axis_status = ArtifactStatus.BLOCKED
            m02_axis_reasons.append(M09_UPSTREAM_UNPINNED_OR_MISMATCH)
            core_statuses.append(ArtifactStatus.BLOCKED)
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m02_pinned_version_ref",
                    key=(mainline_id, request.m02_pinned_version_ref),
                    message="M02 asset unsaved, unpublished, blocked, or binding mismatch",
                )
            )
            market_env_axis = MarketEnvAxisView(
                status=m02_axis_status,
                m02_pinned_version_ref=request.m02_pinned_version_ref,
                summary_ref=None,
                external_reference_mode=EXTERNAL_REFERENCE_MODE,
                reason_codes=tuple(sorted(set(m02_axis_reasons))),
            )
        else:
            core_dep_refs.append(m02.pinned_version_ref)
            m02_belief_ctx_ref = m02.market_belief_context_ref
            market_env_axis = MarketEnvAxisView(
                status=m02.artifact_status,
                m02_pinned_version_ref=m02.pinned_version_ref,
                summary_ref=m02.summary_ref,
                external_reference_mode=m02.external_reference_mode,
                reason_codes=(),
            )
            core_statuses.append(m02.artifact_status)

    # --- Validate M10 Pre-Cycle RC-08a (strictly forbidding RC-08b) ---
    m10 = inputs.m10_pre
    leader_anchor_status = LeaderAnchorStatus.ANCHOR_UNKNOWN
    prior_formal_leader_id: str | None = None
    leader_four_state: LeaderFourState | None = None
    zhongjun_set_status = ZhongjunAnchorSetStatus.ANCHOR_SET_UNKNOWN
    zhongjun_anchors: tuple[FormalZhongjunAnchorRef, ...] = ()
    zhongjun_set_perf_ref: str | None = None
    challenge_refs: tuple[str, ...] = ()
    isolated_candidates: tuple[str, ...] = ()
    m10_bound_ref: str | None = None

    if request.m10_pre_pinned_version_ref is None:
        core_statuses.append(ArtifactStatus.BLOCKED)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                field="m10_pre_pinned_version_ref",
                key=(mainline_id,),
                message="Required pinned M10 RC-08a pre-cycle role reference not provided",
            )
        )
    elif (
        m10 is None
        or m10.read_status is ArtifactStatus.FAILED
        or m10.artifact_status is ArtifactStatus.FAILED
    ):
        if m10 is not None:
            diags.extend(m10.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="m10_pre_pinned_version_ref",
                key=(mainline_id, request.m10_pre_pinned_version_ref),
                message="M10 RC-08a pre-cycle role read returned FAILED",
            )
        )
        failed_art = _seal_artifact(
            SingleMainlineCycleResult(
                entry_kind=M09EntryKind.E1_SINGLE_CYCLE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                core_dependency_refs=_dedup_sort_strs(core_dep_refs),
                multi_axis_state=None,
                evidence_layer=None,
                belief_layer=None,
                open_rule_disclosures=E1_DEFAULT_OPEN_DISCLOSURES,
                component_statuses=(
                    SectionStatusEntry("ADMISSION", ArtifactStatus.COMPLETE),
                    SectionStatusEntry("BELIEF_REFS", ArtifactStatus.NOT_EVALUABLE),
                    SectionStatusEntry("CORE_AXES", ArtifactStatus.FAILED),
                    SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.COMPLETE),
                ),
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed_art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )
    else:
        diags.extend(m10.diagnostics)
        if m10.source_stage == M10_POST_STAGE_FORBIDDEN:
            core_statuses.append(ArtifactStatus.BLOCKED)
            diags.append(
                Diagnostic(
                    code=M09_FORBIDDEN_INPUT_DETECTED,
                    field="m10_pre.source_stage",
                    key=(mainline_id, m10.source_stage),
                    message="M10 post-cycle RC-08b is strictly forbidden as E1 input (AP-R41/AP-R42)",
                )
            )
        elif not is_valid_aware_datetime(m10.cutoff_at):
            core_statuses.append(ArtifactStatus.BLOCKED)
            diags.append(
                Diagnostic(
                    code=M09_INVALID_CUTOFF,
                    field="m10_pre.cutoff_at",
                    key=(mainline_id, request.m10_pre_pinned_version_ref),
                    message="M10 RC-08a cutoff_at is not timezone-aware",
                )
            )
        elif not check_cutoff_not_after(m10.cutoff_at, request.cutoff_at):  # type: ignore[arg-type]
            core_statuses.append(ArtifactStatus.BLOCKED)
            diags.append(
                Diagnostic(
                    code=M09_CUTOFF_ORDER_VIOLATION,
                    field="m10_pre.cutoff_at",
                    key=(mainline_id, request.m10_pre_pinned_version_ref),
                    message="M10 RC-08a cutoff_at exceeds request.cutoff_at",
                )
            )
        elif (
            m10.read_status is not ArtifactStatus.COMPLETE
            or m10.save_status is not SaveStatus.SAVED
            or m10.source_stage != M10_PRE_STAGE_ALLOWED
            or m10.pinned_version_ref != request.m10_pre_pinned_version_ref
            or m10.mainline_id != mainline_id
            or m10.scope_version != scope_version
            or m10.trade_date != request.trade_date
            or m10.read_semantics != READ_SEMANTICS_PHASE1A
            or m10.publish_eligibility not in _PUBLISHABLE_ALLOWED
        ):
            core_statuses.append(ArtifactStatus.BLOCKED)
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m10_pre_pinned_version_ref",
                    key=(mainline_id, request.m10_pre_pinned_version_ref),
                    message="M10 RC-08a asset unsaved, unpublished, wrong stage, or binding mismatch",
                )
            )
        else:
            # Verify category-4 unconfirmed candidates never masquerade as formal anchors
            cand_set = set(m10.unconfirmed_candidate_stock_ids)
            zj_by_id: dict[str, FormalZhongjunAnchorRef] = {}
            zj_conflict = False
            for z in m10.formal_zhongjun_anchors:
                if not _is_non_empty_str(z.stock_id):
                    zj_conflict = True
                    break
                if z.stock_id in zj_by_id and zj_by_id[z.stock_id].perf_ref != z.perf_ref:
                    zj_conflict = True
                    break
                zj_by_id[z.stock_id] = z

            candidate_masquerade = (
                (m10.prior_formal_leader_id is not None and m10.prior_formal_leader_id in cand_set)
                or any(sid in cand_set for sid in zj_by_id)
            )
            if candidate_masquerade:
                core_statuses.append(ArtifactStatus.BLOCKED)
                diags.append(
                    Diagnostic(
                        code=M09_FORBIDDEN_INPUT_DETECTED,
                        field="m10_pre.unconfirmed_candidate_stock_ids",
                        key=(mainline_id,),
                        message="Unconfirmed category-4 candidate masquerading as formal leader or zhongjun anchor",
                    )
                )
            else:
                l_status = m10.leader_anchor_status or LeaderAnchorStatus.ANCHOR_UNKNOWN
                z_status = (
                    m10.formal_zhongjun_anchor_set_status
                    or ZhongjunAnchorSetStatus.ANCHOR_SET_UNKNOWN
                )
                l_invalid = (
                    (l_status is LeaderAnchorStatus.FORMAL_ANCHOR_PRESENT and not _is_non_empty_str(m10.prior_formal_leader_id))
                    or (l_status is not LeaderAnchorStatus.FORMAL_ANCHOR_PRESENT and m10.prior_formal_leader_id is not None)
                )
                z_invalid = (
                    zj_conflict
                    or (z_status is ZhongjunAnchorSetStatus.FORMAL_ANCHORS_PRESENT and len(zj_by_id) == 0)
                    or (z_status is not ZhongjunAnchorSetStatus.FORMAL_ANCHORS_PRESENT and len(zj_by_id) > 0)
                )
                if l_invalid or z_invalid:
                    core_statuses.append(ArtifactStatus.BLOCKED)
                    diags.append(
                        Diagnostic(
                            code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                            field="m10_pre",
                            key=(mainline_id, request.m10_pre_pinned_version_ref),
                            message="Inconsistent leader or zhongjun anchor status vs anchor payload",
                        )
                    )
                else:
                    m10_bound_ref = m10.pinned_version_ref
                    core_dep_refs.append(m10.pinned_version_ref)
                    leader_anchor_status = l_status
                    prior_formal_leader_id = m10.prior_formal_leader_id
                    leader_four_state = m10.leader_four_state
                    zhongjun_set_status = z_status
                    zhongjun_anchors = tuple(
                        zj_by_id[k] for k in sorted(zj_by_id)
                    )
                    zhongjun_set_perf_ref = m10.formal_zhongjun_set_perf_ref
                    challenge_refs = _dedup_sort_strs(m10.challenge_evidence_refs)
                    isolated_candidates = _dedup_sort_strs(
                        m10.unconfirmed_candidate_stock_ids
                    )
                    if (
                        leader_anchor_status is LeaderAnchorStatus.ANCHOR_UNKNOWN
                        or zhongjun_set_status is ZhongjunAnchorSetStatus.ANCHOR_SET_UNKNOWN
                        or m10.artifact_status is ArtifactStatus.UNKNOWN
                    ):
                        core_statuses.append(ArtifactStatus.UNKNOWN)
                    else:
                        core_statuses.append(m10.artifact_status)

    # --- Validate M03 Technical Evidence (optional when DF-06b unavailable -> trend_axis NOT_EVALUABLE) ---
    m03 = inputs.m03_tech
    m03_bound_ref: str | None = None
    trend_series_basis: str | None = None
    trend_reasons: list[str] = []
    if request.m03_pinned_version_ref is None:
        trend_status = ArtifactStatus.NOT_EVALUABLE
        trend_reasons.extend([M09_OPEN_RULE_TBD, M09_THEME_SERIES_UNAVAILABLE])
        diags.append(
            Diagnostic(
                code=M09_THEME_SERIES_UNAVAILABLE,
                field="trend_axis",
                key=(mainline_id,),
                message="Upstream DF-06b mainline price series not provided (OPEN-M09-09)",
            )
        )
    elif (
        m03 is None
        or m03.read_status is ArtifactStatus.FAILED
        or m03.artifact_status is ArtifactStatus.FAILED
    ):
        if m03 is not None:
            diags.extend(m03.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="m03_pinned_version_ref",
                key=(mainline_id, request.m03_pinned_version_ref),
                message="M03 technical evidence read returned FAILED",
            )
        )
        failed_art = _seal_artifact(
            SingleMainlineCycleResult(
                entry_kind=M09EntryKind.E1_SINGLE_CYCLE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                core_dependency_refs=_dedup_sort_strs(core_dep_refs),
                multi_axis_state=None,
                evidence_layer=None,
                belief_layer=None,
                open_rule_disclosures=E1_DEFAULT_OPEN_DISCLOSURES,
                component_statuses=(
                    SectionStatusEntry("ADMISSION", ArtifactStatus.COMPLETE),
                    SectionStatusEntry("BELIEF_REFS", ArtifactStatus.NOT_EVALUABLE),
                    SectionStatusEntry("CORE_AXES", ArtifactStatus.FAILED),
                    SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.COMPLETE),
                ),
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed_art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )
    else:
        diags.extend(m03.diagnostics)
        if not is_valid_aware_datetime(m03.cutoff_at):
            trend_status = ArtifactStatus.BLOCKED
            trend_reasons.append(M09_INVALID_CUTOFF)
            diags.append(
                Diagnostic(
                    code=M09_INVALID_CUTOFF,
                    field="m03_pinned_version_ref",
                    key=(mainline_id, request.m03_pinned_version_ref),
                    message="M03 cutoff_at is not timezone-aware",
                )
            )
        elif not check_cutoff_not_after(m03.cutoff_at, request.cutoff_at):  # type: ignore[arg-type]
            trend_status = ArtifactStatus.BLOCKED
            trend_reasons.append(M09_CUTOFF_ORDER_VIOLATION)
            diags.append(
                Diagnostic(
                    code=M09_CUTOFF_ORDER_VIOLATION,
                    field="m03_pinned_version_ref",
                    key=(mainline_id, request.m03_pinned_version_ref),
                    message="M03 cutoff_at exceeds request.cutoff_at",
                )
            )
        elif (
            m03.read_status is not ArtifactStatus.COMPLETE
            or m03.save_status is not SaveStatus.SAVED
            or m03.pinned_version_ref != request.m03_pinned_version_ref
            or m03.mainline_id != mainline_id
            or m03.scope_version != scope_version
            or m03.trade_date != request.trade_date
            or m03.read_semantics != READ_SEMANTICS_PHASE1A
            or m03.publish_eligibility not in _PUBLISHABLE_ALLOWED
        ):
            trend_status = ArtifactStatus.BLOCKED
            trend_reasons.append(M09_UPSTREAM_UNPINNED_OR_MISMATCH)
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m03_pinned_version_ref",
                    key=(mainline_id, request.m03_pinned_version_ref),
                    message="M03 asset unsaved, unpublished, blocked, or binding mismatch",
                )
            )
        else:
            m03_bound_ref = m03.pinned_version_ref
            core_dep_refs.append(m03.pinned_version_ref)
            trend_series_basis = m03.price_series_basis
            if m03.artifact_status is ArtifactStatus.BLOCKED:
                trend_status = ArtifactStatus.BLOCKED
                trend_reasons.append(M09_UPSTREAM_UNPINNED_OR_MISMATCH)
            elif m03.artifact_status is ArtifactStatus.UNKNOWN:
                trend_status = ArtifactStatus.UNKNOWN
            elif m03.df06b_series_available is not True:
                trend_status = ArtifactStatus.NOT_EVALUABLE
                trend_reasons.extend([M09_OPEN_RULE_TBD, M09_THEME_SERIES_UNAVAILABLE])
                diags.append(
                    Diagnostic(
                        code=M09_THEME_SERIES_UNAVAILABLE,
                        field="trend_axis",
                        key=(mainline_id,),
                        message="Upstream DF-06b mainline price series not provided (OPEN-M09-09)",
                    )
                )
            else:
                trend_status = ArtifactStatus.NOT_EVALUABLE
                trend_reasons.append(M09_OPEN_RULE_TBD)

    trend_axis = TrendAxisView(
        status=trend_status,
        trend_state=None,  # OPEN-M09-01 unfrozen
        price_series_basis=trend_series_basis,
        m03_pinned_version_ref=m03_bound_ref,
        reason_codes=_dedup_sort_strs(trend_reasons),
    )
    core_statuses.append(trend_status)

    # --- Build style, sentiment, risk axes (respecting DF-07 BLOCKED & unfrozen OPEN rules) ---
    df07_blocked = m01.df07_limit_status is ArtifactStatus.BLOCKED
    if df07_blocked:
        diags.append(
            Diagnostic(
                code=M09_M01_DF07_BLOCKED,
                field="evidence_layer.df07_limit_status",
                key=(mainline_id,),
                message="M01 DF-07 real limit-up/limit-down facts are BLOCKED; pct_chg proxy forbidden",
            )
        )

    style_reasons = [M09_OPEN_RULE_TBD]
    sentiment_reasons = [M09_OPEN_RULE_TBD]
    risk_reasons = [M09_OPEN_RULE_TBD]
    if df07_blocked or m01.breadth_status is ArtifactStatus.BLOCKED:
        if df07_blocked:
            style_reasons.append(M09_M01_DF07_BLOCKED)
            sentiment_reasons.append(M09_M01_DF07_BLOCKED)
            risk_reasons.append(M09_M01_DF07_BLOCKED)
        style_status = ArtifactStatus.BLOCKED
        sentiment_status = ArtifactStatus.BLOCKED
        risk_status = ArtifactStatus.BLOCKED
    elif m01.breadth_status is ArtifactStatus.UNKNOWN or m01.df07_limit_status is ArtifactStatus.UNKNOWN:
        style_status = ArtifactStatus.UNKNOWN
        sentiment_status = ArtifactStatus.UNKNOWN
        risk_status = ArtifactStatus.UNKNOWN
    else:
        style_status = ArtifactStatus.NOT_EVALUABLE
        sentiment_status = ArtifactStatus.NOT_EVALUABLE
        risk_status = ArtifactStatus.NOT_EVALUABLE

    norm_tushare = normalize_decimal_str(m01.tushare_large_net_yuan)
    single_line_style_axis = SingleLineStyleAxisView(
        status=style_status,
        style_label=None,  # OPEN-M09-05 unfrozen
        institutional_evidence_refs=_dedup_sort_strs(m01.institutional_evidence_refs),
        speculative_evidence_refs=_dedup_sort_strs(m01.speculative_evidence_refs),
        contains_cross_line_ranking=False,
        reason_codes=_dedup_sort_strs(style_reasons),
    )
    sentiment_axis = SentimentAxisView(
        status=sentiment_status,
        sentiment_node=None,  # OPEN-M09-01 unfrozen
        short_window_climax_observation=None,
        decoupled_from_leader_four_state=True,
        reason_codes=_dedup_sort_strs(sentiment_reasons),
    )
    risk_axis = RiskAxisView(
        status=risk_status,
        risk_level=None,  # OPEN-M09-01 unfrozen
        tushare_large_net_yuan=norm_tushare,
        f10_source_status=m01.f10_source_status,
        weighted_score_disabled=True,
        reason_codes=_dedup_sort_strs(risk_reasons),
    )
    optional_transition_comparison = OptionalTransitionComparisonView(
        status=OptionalTransitionStatus.NOT_EVALUABLE,
        isolated_post_core_channel=True,
        used_in_core_calculation=False,
        prior_e1_pinned_ref=None,
        reason_codes=(M09_TRANSITION_COMPARISON_UNAPPROVED,),
    )
    core_statuses.extend([style_status, sentiment_status, risk_status])

    diags.append(
        Diagnostic(
            code=M09_OPEN_RULE_TBD,
            field="multi_axis_state",
            key=(mainline_id,),
            message="Unfrozen M09 business criteria remain NOT_EVALUABLE (OPEN-M09-01/05/06/07/08)",
        )
    )

    multi_axis_state = SingleMainlineMultiAxisState(
        market_env_axis=market_env_axis,
        single_line_style_axis=single_line_style_axis,
        sentiment_axis=sentiment_axis,
        trend_axis=trend_axis,
        risk_axis=risk_axis,
        optional_transition_comparison=optional_transition_comparison,
    )

    # --- Build physical evidence_layer ---
    default_tbd_dim = ComparisonDimensionEvidence(
        status=ArtifactStatus.NOT_EVALUABLE,
        evidence_ref=None,
        basis_id=None,
        value_str=None,
        reason_codes=(M09_OPEN_RULE_TBD,),
    )
    turnover_dim = (
        m01.turnover_activity_density
        if m01.turnover_activity_density is not None
        else default_tbd_dim
    )
    inflow_dim = (
        m01.capital_inflow_continuity
        if m01.capital_inflow_continuity is not None
        else default_tbd_dim
    )
    if m01.upward_breadth_evidence is not None:
        breadth_dim = m01.upward_breadth_evidence
    elif (
        m01.breadth_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
        and m01.adv_count is not None
        and m01.dec_count is not None
        and m01.flat_count is not None
        and (m01.adv_count + m01.dec_count + m01.flat_count) > 0
    ):
        known_b = m01.adv_count + m01.dec_count + m01.flat_count
        breadth_dim = ComparisonDimensionEvidence(
            status=m01.breadth_status,
            evidence_ref=f"m01:breadth:{request.trade_date:%Y%m%d}:{mainline_id}",
            basis_id="M01_BREADTH_ADV_DEC_FLAT_V1",
            value_str=format_decimal_ratio(m01.adv_count, known_b),
            reason_codes=(),
        )
    else:
        breadth_dim = ComparisonDimensionEvidence(
            status=(
                m01.breadth_status
                if m01.breadth_status
                in (ArtifactStatus.BLOCKED, ArtifactStatus.UNKNOWN, ArtifactStatus.NOT_EVALUABLE)
                else ArtifactStatus.UNKNOWN
            ),
            evidence_ref=None,
            basis_id=None,
            value_str=None,
            reason_codes=(),
        )

    evidence_layer = SingleMainlineEvidenceLayer(
        member_count=member_count,
        breadth_status=m01.breadth_status,
        adv_count=m01.adv_count,
        dec_count=m01.dec_count,
        flat_count=m01.flat_count,
        big_loss_count=m01.big_loss_count,
        tushare_large_net_yuan=norm_tushare,
        f10_source_status=m01.f10_source_status,
        df07_limit_status=m01.df07_limit_status,
        limit_up_count=m01.limit_up_count,
        limit_down_count=m01.limit_down_count,
        m03_pinned_version_ref=m03_bound_ref,
        m10_pre_pinned_version_ref=m10_bound_ref,
        prior_formal_leader_id=prior_formal_leader_id,
        leader_anchor_status=leader_anchor_status,
        leader_four_state=leader_four_state,
        challenge_evidence_refs=challenge_refs,
        zhongjun_three_tier=ZhongjunThreeTierEvidence(
            formal_zhongjun_anchor_set_status=zhongjun_set_status,
            formal_zhongjun_anchors=zhongjun_anchors,
            formal_zhongjun_set_perf_ref=zhongjun_set_perf_ref,
            high_amount_members_perf_ref=m01.high_amount_members_perf_ref,
            broad_member_decline_ref=m01.broad_member_decline_ref,
            high_amount_not_zhongjun_identity=True,
        ),
        isolated_unconfirmed_candidates=IsolatedUnconfirmedCandidatesRef(
            candidate_stock_ids=isolated_candidates,
            not_formal_role_anchor=True,
        ),
        primacy_comparison_facts=PrimacyComparisonFacts(
            turnover_activity_density=turnover_dim,
            capital_inflow_continuity=inflow_dim,
            upward_breadth=breadth_dim,
        ),
    )

    # --- Build physical belief_layer (optional read-only M06/M07, zero re-evaluation) ---
    m06_st, m06_ref, m06_sums, _, m06_failed, m06_diags = _evaluate_optional_belief_ref(
        source_module="M06",
        requested_ref=request.m06_pinned_version_ref,
        view=inputs.m06_belief,
        mainline_id=mainline_id,
        member_root_ids=adm.member_root_ids,
        trade_date=request.trade_date,
        request_cutoff=request.cutoff_at,
    )
    m07_st, m07_ref, _, m07_proxy, m07_failed, m07_diags = _evaluate_optional_belief_ref(
        source_module="M07",
        requested_ref=request.m07_pinned_version_ref,
        view=inputs.m07_belief,
        mainline_id=mainline_id,
        member_root_ids=adm.member_root_ids,
        trade_date=request.trade_date,
        request_cutoff=request.cutoff_at,
    )
    diags.extend(m06_diags)
    diags.extend(m07_diags)

    if m06_failed or m07_failed:
        failed_art = _seal_artifact(
            SingleMainlineCycleResult(
                entry_kind=M09EntryKind.E1_SINGLE_CYCLE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                core_dependency_refs=_dedup_sort_strs(core_dep_refs),
                multi_axis_state=None,
                evidence_layer=evidence_layer,
                belief_layer=None,
                open_rule_disclosures=E1_DEFAULT_OPEN_DISCLOSURES,
                component_statuses=(
                    SectionStatusEntry("ADMISSION", ArtifactStatus.COMPLETE),
                    SectionStatusEntry("BELIEF_REFS", ArtifactStatus.FAILED),
                    SectionStatusEntry("CORE_AXES", max_artifact_status(*core_statuses)),
                    SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.COMPLETE),
                ),
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed_art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    belief_layer = SingleMainlineBeliefLayer(
        m06_ref_status=m06_st,
        m06_pinned_version_ref=m06_ref,
        m06_qualitative_summary_refs=m06_sums,
        m07_ref_status=m07_st,
        m07_pinned_version_ref=m07_ref,
        m07_belief_proxy_view_ref=m07_proxy,
        m02_market_belief_context_ref=m02_belief_ctx_ref,
        m07_belief_proxy_usage_mode=BELIEF_PROXY_USAGE_MODE,
        formal_belief_metric_frozen=False,
        m06_m07_re_evaluation_triggered=False,
    )

    o_opt_complete = (
        m06_st is BeliefRefStatus.CONSUMED_PINNED
        and m07_st is BeliefRefStatus.CONSUMED_PINNED
    )
    d_core = max_artifact_status(*core_statuses)
    artifact_status, digest_pub = resolve_e1_20_cell(
        d_core, o_opt_complete=o_opt_complete, invariant_ok=True
    )

    result = _seal_artifact(
        SingleMainlineCycleResult(
            entry_kind=M09EntryKind.E1_SINGLE_CYCLE,
            study_version=study_version,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_snapshot_version=request.live_snapshot_version,
            mainline_id=mainline_id,
            scope_version=scope_version,
            live_admission_status=adm.admission_status,
            artifact_status=artifact_status,
            digest_publish_eligibility=digest_pub,
            publish_eligibility=digest_pub,
            core_dependency_refs=_dedup_sort_strs(core_dep_refs),
            multi_axis_state=multi_axis_state,
            evidence_layer=evidence_layer,
            belief_layer=belief_layer,
            open_rule_disclosures=E1_DEFAULT_OPEN_DISCLOSURES,
            component_statuses=(
                SectionStatusEntry("ADMISSION", ArtifactStatus.COMPLETE),
                SectionStatusEntry(
                    "BELIEF_REFS",
                    ArtifactStatus.COMPLETE if o_opt_complete else ArtifactStatus.PARTIAL,
                ),
                SectionStatusEntry("CORE_AXES", d_core),
                SectionStatusEntry("INVARIANT_GUARD", ArtifactStatus.COMPLETE),
            ),
            content_digest="",
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=diags,
        )
    )
    return _execute_handover(
        result,
        request_run_id=request.run_id,
        request_cutoff_at=request.cutoff_at,
        persist_to_m12=request.persist_to_m12,
        handover_port=handover_port,
        pure_receipt=handover_receipt,
        pure_exception=handover_exception,
    )


# ---------------------------------------------------------------------------
# C5: Entry E2 (RC-09b) Cross-Live-Mainline Horizontal Comparison
# ---------------------------------------------------------------------------


def _is_valid_comparison_dim(dim: ComparisonDimensionEvidence | None) -> bool:
    if dim is None:
        return False
    if dim.status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        return False
    return _is_non_empty_str(dim.evidence_ref) and _is_non_empty_str(dim.basis_id)


def evaluate_cross_mainline_comparison_from_inputs(
    request: CrossMainlineComparisonRequest,
    inputs: M09E2PureInputs,
    *,
    handover_port: M12M09HandoverPort | None = None,
    handover_receipt: M09HandoverReceipt | None = None,
    handover_exception: str | None = None,
) -> M09RunOutput:
    """Pure deterministic E2 (RC-09b) evaluator over pinned E1 artifacts (zero backwrite)."""

    study_version = derive_study_version(request)
    adm = _evaluate_stage_a_admission(
        request=request,
        expected_entry=M09EntryKind.E2_CROSS_COMPARISON,
        calendar=inputs.calendar,
        live_snapshot=inputs.live_snapshot,
        injected_payload=inputs.injected_payload,
        require_target_scope=False,
        require_non_empty_members=False,
    )
    if adm.p1_failed:
        return _p1_failed_output(M09EntryKind.E2_CROSS_COMPARISON, adm.diagnostics)

    if adm.outcome_status is not ArtifactStatus.COMPLETE:
        early = _seal_artifact(
            CrossMainlineComparisonResult(
                entry_kind=M09EntryKind.E2_CROSS_COMPARISON,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=(
                    request.live_snapshot_version
                    if not is_forbidden_implicit_version(request.live_snapshot_version)
                    else None
                ),
                live_admission_status=adm.admission_status,
                artifact_status=adm.outcome_status,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                participating_mainline_refs=(),
                excluded_or_missing_mainlines=(),
                primacy_ranking_status=ArtifactStatus.NOT_EVALUABLE,
                primacy_comparison_evidence=(),
                style_comparison_view=(),
                open_rule_disclosures=E2_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=adm.diagnostics,
            )
        )
        return _execute_handover(
            early,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    diags: list[Diagnostic] = list(adm.diagnostics)
    live_by_id = adm.live_entries_by_id

    # Optional M02 check if requested
    if request.m02_pinned_version_ref is not None:
        m02 = inputs.m02_env
        if (
            m02 is None
            or m02.read_status is ArtifactStatus.FAILED
            or m02.artifact_status is ArtifactStatus.FAILED
        ):
            if m02 is not None:
                diags.extend(m02.diagnostics)
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_READ_FAILED,
                    field="m02_pinned_version_ref",
                    key=(request.m02_pinned_version_ref,),
                    message="Optional M02 reference read returned FAILED",
                )
            )
            failed_art = _seal_artifact(
                CrossMainlineComparisonResult(
                    entry_kind=M09EntryKind.E2_CROSS_COMPARISON,
                    study_version=study_version,
                    trade_date=request.trade_date,
                    cutoff_at=request.cutoff_at,
                    run_id=request.run_id,
                    rule_version=request.rule_version,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    live_snapshot_version=request.live_snapshot_version,
                    live_admission_status=adm.admission_status,
                    artifact_status=ArtifactStatus.FAILED,
                    digest_publish_eligibility=PublishEligibility.WITHHELD,
                    publish_eligibility=PublishEligibility.WITHHELD,
                    participating_mainline_refs=(),
                    excluded_or_missing_mainlines=(),
                    primacy_ranking_status=ArtifactStatus.FAILED,
                    primacy_comparison_evidence=(),
                    style_comparison_view=(),
                    open_rule_disclosures=E2_DEFAULT_OPEN_DISCLOSURES,
                    content_digest="",
                    diagnostics=diags,
                )
            )
            return _execute_handover(
                failed_art,
                request_run_id=request.run_id,
                request_cutoff_at=request.cutoff_at,
                persist_to_m12=request.persist_to_m12,
                handover_port=handover_port,
                pure_receipt=handover_receipt,
                pure_exception=handover_exception,
            )
        if (
            m02.read_status is not ArtifactStatus.COMPLETE
            or m02.save_status is not SaveStatus.SAVED
            or m02.pinned_version_ref != request.m02_pinned_version_ref
            or m02.trade_date != request.trade_date
            or m02.read_semantics != READ_SEMANTICS_PHASE1A
            or not is_valid_aware_datetime(m02.cutoff_at)
            or not check_cutoff_not_after(m02.cutoff_at, request.cutoff_at)  # type: ignore[arg-type]
        ):
            code = (
                M09_INVALID_CUTOFF
                if not is_valid_aware_datetime(m02.cutoff_at)
                else (
                    M09_CUTOFF_ORDER_VIOLATION
                    if not check_cutoff_not_after(m02.cutoff_at, request.cutoff_at)  # type: ignore[arg-type]
                    else M09_UPSTREAM_UNPINNED_OR_MISMATCH
                )
            )
            diags.append(
                Diagnostic(
                    code=code,
                    field="m02_pinned_version_ref",
                    key=(request.m02_pinned_version_ref,),
                    message="M02 reference unsaved, mismatched, or violates cutoff order",
                )
            )
            blocked_art = _seal_artifact(
                CrossMainlineComparisonResult(
                    entry_kind=M09EntryKind.E2_CROSS_COMPARISON,
                    study_version=study_version,
                    trade_date=request.trade_date,
                    cutoff_at=request.cutoff_at,
                    run_id=request.run_id,
                    rule_version=request.rule_version,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    live_snapshot_version=request.live_snapshot_version,
                    live_admission_status=adm.admission_status,
                    artifact_status=ArtifactStatus.BLOCKED,
                    digest_publish_eligibility=PublishEligibility.WITHHELD,
                    publish_eligibility=PublishEligibility.WITHHELD,
                    participating_mainline_refs=(),
                    excluded_or_missing_mainlines=(),
                    primacy_ranking_status=ArtifactStatus.NOT_EVALUABLE,
                    primacy_comparison_evidence=(),
                    style_comparison_view=(),
                    open_rule_disclosures=E2_DEFAULT_OPEN_DISCLOSURES,
                    content_digest="",
                    diagnostics=diags,
                )
            )
            return _execute_handover(
                blocked_art,
                request_run_id=request.run_id,
                request_cutoff_at=request.cutoff_at,
                persist_to_m12=request.persist_to_m12,
                handover_port=handover_port,
                pure_receipt=handover_receipt,
                pure_exception=handover_exception,
            )

    # Index provided pinned E1 reads by pinned_version_ref
    reads_by_ref: dict[str, PinnedE1ReadResult] = {}
    for read_res in inputs.pinned_e1_results:
        if read_res.pinned_version_ref is not None:
            reads_by_ref[read_res.pinned_version_ref] = read_res

    has_failure = False
    has_request_block = False
    loaded_e1: list[tuple[str, SingleMainlineCycleResult]] = []
    seen_mainlines: set[str] = set()

    # Check any provided result that failed even if pinned_version_ref is None
    for read_res in inputs.pinned_e1_results:
        if read_res.read_status is ArtifactStatus.FAILED:
            has_failure = True
            diags.extend(read_res.diagnostics)
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_READ_FAILED,
                    field="pinned_e1_version_refs",
                    key=(read_res.pinned_version_ref,),
                    message="M12 read_pinned_e1_result returned FAILED",
                )
            )

    for req_ref in request.pinned_e1_version_refs:
        read_res = reads_by_ref.get(req_ref)
        if read_res is None:
            has_request_block = True
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"Pinned E1 artifact {req_ref!r} not returned by M12",
                )
            )
            continue
        diags.extend(read_res.diagnostics)
        if read_res.read_status is ArtifactStatus.FAILED:
            has_failure = True
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_READ_FAILED,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"M12 read_pinned_e1_result returned FAILED for {req_ref!r}",
                )
            )
            continue
        if (
            read_res.read_status is not ArtifactStatus.COMPLETE
            or read_res.save_status is not SaveStatus.SAVED
            or read_res.result is None
            or read_res.pinned_version_ref != req_ref
        ):
            has_request_block = True
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"Pinned E1 {req_ref!r} is unsaved, blocked, or ref mismatch",
                )
            )
            continue

        e1 = read_res.result
        if e1.artifact_status is ArtifactStatus.FAILED:
            has_failure = True
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_READ_FAILED,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"Participating E1 {req_ref!r} has artifact_status=FAILED",
                )
            )
            continue
        if (
            e1.entry_kind is not M09EntryKind.E1_SINGLE_CYCLE
            or e1.trade_date != request.trade_date
            or e1.read_semantics != READ_SEMANTICS_PHASE1A
        ):
            has_request_block = True
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"Pinned E1 {req_ref!r} trade_date, entry_kind, or read_semantics mismatch",
                )
            )
            continue
        if not is_valid_aware_datetime(e1.cutoff_at):
            has_request_block = True
            diags.append(
                Diagnostic(
                    code=M09_INVALID_CUTOFF,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"Pinned E1 {req_ref!r} has non-aware cutoff_at",
                )
            )
            continue
        if not check_cutoff_not_after(e1.cutoff_at, request.cutoff_at):
            has_request_block = True
            diags.append(
                Diagnostic(
                    code=M09_CUTOFF_ORDER_VIOLATION,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"Pinned E1 {req_ref!r} cutoff_at exceeds request.cutoff_at",
                )
            )
            continue
        if not _is_non_empty_str(e1.mainline_id):
            has_request_block = True
            diags.append(
                Diagnostic(
                    code=M09_INVALID_REQUEST_CONTEXT,
                    field="pinned_e1_version_refs",
                    key=(req_ref,),
                    message=f"Pinned E1 {req_ref!r} missing mainline_id",
                )
            )
            continue
        assert e1.mainline_id is not None
        if e1.mainline_id in seen_mainlines:
            has_request_block = True
            diags.append(
                Diagnostic(
                    code=M09_INVALID_REQUEST_CONTEXT,
                    field="pinned_e1_version_refs",
                    key=(e1.mainline_id, req_ref),
                    message=f"Duplicate mainline_id {e1.mainline_id!r} in E2 request",
                )
            )
            continue
        seen_mainlines.add(e1.mainline_id)
        loaded_e1.append((req_ref, e1))

    if has_failure:
        failed_art = _seal_artifact(
            CrossMainlineComparisonResult(
                entry_kind=M09EntryKind.E2_CROSS_COMPARISON,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                live_admission_status=adm.admission_status,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                participating_mainline_refs=(),
                excluded_or_missing_mainlines=(),
                primacy_ranking_status=ArtifactStatus.FAILED,
                primacy_comparison_evidence=(),
                style_comparison_view=(),
                open_rule_disclosures=E2_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed_art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    if has_request_block:
        blocked_art = _seal_artifact(
            CrossMainlineComparisonResult(
                entry_kind=M09EntryKind.E2_CROSS_COMPARISON,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                live_admission_status=adm.admission_status,
                artifact_status=ArtifactStatus.BLOCKED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                participating_mainline_refs=(),
                excluded_or_missing_mainlines=(),
                primacy_ranking_status=ArtifactStatus.NOT_EVALUABLE,
                primacy_comparison_evidence=(),
                style_comparison_view=(),
                open_rule_disclosures=E2_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            blocked_art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    # Apply 4 minimum admission criteria to each loaded E1
    participating: list[ParticipatingMainlineRef] = []
    excluded: list[ExcludedOrMissingMainlineDisclosure] = []
    primacy_rows: list[PrimacyComparisonRow] = []
    style_rows: list[StyleComparisonRow] = []
    provided_live_ids: set[str] = set()

    for ref, e1 in loaded_e1:
        assert e1.mainline_id is not None
        ml_id = e1.mainline_id
        reasons: list[str] = []

        # Criterion 2: Current LIVE_EXISTING & exact effective scope_version binding
        live_entry = live_by_id.get(ml_id)
        if live_entry is None:
            reasons.append(M09_AP_R7_NOT_LIVE_OR_BLOCKED)
        else:
            provided_live_ids.add(ml_id)
            if (
                live_entry.scope_version is None
                or e1.scope_version != live_entry.scope_version
            ):
                reasons.append(M09_E2_EXCLUDED_OLD_SCOPE)

        # Criterion 3: Publish eligibility
        if e1.publish_eligibility not in _PUBLISHABLE_ALLOWED:
            reasons.append(M09_E2_EXCLUDED_DISALLOWED_PUBLISH)

        # Criterion 4: Comparison dimension validity (zero recomputation!)
        dims_valid = (
            e1.artifact_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            and e1.multi_axis_state is not None
            and e1.evidence_layer is not None
            and e1.multi_axis_state.single_line_style_axis.status
            in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            and _is_valid_comparison_dim(
                e1.evidence_layer.primacy_comparison_facts.turnover_activity_density
            )
            and _is_valid_comparison_dim(
                e1.evidence_layer.primacy_comparison_facts.capital_inflow_continuity
            )
            and _is_valid_comparison_dim(
                e1.evidence_layer.primacy_comparison_facts.upward_breadth
            )
        )
        if not dims_valid:
            reasons.append(M09_E2_EXCLUDED_INVALID_COMPARISON_DIM)

        if reasons:
            excluded.append(
                ExcludedOrMissingMainlineDisclosure(
                    mainline_id=ml_id,
                    e1_pinned_version_ref=ref,
                    exclusion_reason_codes=_dedup_sort_strs(reasons),
                )
            )
            continue

        assert e1.scope_version is not None
        assert e1.multi_axis_state is not None
        assert e1.evidence_layer is not None
        participating.append(
            ParticipatingMainlineRef(
                mainline_id=ml_id,
                scope_version=e1.scope_version,
                e1_pinned_version_ref=ref,
                e1_artifact_status=e1.artifact_status,
                e1_publish_eligibility=e1.publish_eligibility,
            )
        )
        pf = e1.evidence_layer.primacy_comparison_facts
        primacy_rows.append(
            PrimacyComparisonRow(
                mainline_id=ml_id,
                e1_pinned_version_ref=ref,
                turnover_activity_density=pf.turnover_activity_density,
                capital_inflow_continuity=pf.capital_inflow_continuity,
                upward_breadth=pf.upward_breadth,
                primacy_rank=None,  # OPEN-M09-05 unfrozen
            )
        )
        sa = e1.multi_axis_state.single_line_style_axis
        style_rows.append(
            StyleComparisonRow(
                mainline_id=ml_id,
                e1_pinned_version_ref=ref,
                style_axis_status=sa.status,
                style_label=sa.style_label,
                institutional_evidence_refs=_dedup_sort_strs(
                    sa.institutional_evidence_refs
                ),
                speculative_evidence_refs=_dedup_sort_strs(
                    sa.speculative_evidence_refs
                ),
            )
        )

    # Disclose missing live mainlines
    for ml_id in sorted(live_by_id):
        if ml_id not in provided_live_ids:
            excluded.append(
                ExcludedOrMissingMainlineDisclosure(
                    mainline_id=ml_id,
                    e1_pinned_version_ref=None,
                    exclusion_reason_codes=(M09_E2_MISSING_LIVE_MAINLINE,),
                )
            )

    comparable_count = len(participating)
    has_exclusions_or_partial = (len(excluded) > 0) or any(
        p.e1_artifact_status is ArtifactStatus.PARTIAL for p in participating
    )

    if comparable_count < 2:
        diags.append(
            Diagnostic(
                code=M09_E2_INSUFFICIENT_COMPARABLE_MAINLINES,
                field="participating_mainline_refs",
                key=(comparable_count,),
                message=(
                    f"Only {comparable_count} comparable admitted E1 mainline(s) after 4-point admission filter"
                ),
            )
        )
    else:
        diags.append(
            Diagnostic(
                code=M09_OPEN_RULE_TBD,
                field="primacy_ranking_status",
                key=(comparable_count,),
                message="Cross-mainline primacy ranking formula unfrozen (OPEN-M09-05); parallel objective facts preserved",
            )
        )

    artifact_status, digest_pub = resolve_e2_18_cell(
        comparable_count,
        is_zero_live_day=False,
        has_failure=False,
        has_request_block=False,
        has_exclusions_or_partial=has_exclusions_or_partial,
        ranking_formula_frozen=False,
    )

    # When comparable_count < 2, do NOT fabricate cross-line comparison tables; keep participating ref + exclusions
    final_primacy = tuple(sorted(primacy_rows, key=lambda r: r.mainline_id)) if comparable_count >= 2 else ()
    final_style = tuple(sorted(style_rows, key=lambda r: r.mainline_id)) if comparable_count >= 2 else ()

    result = _seal_artifact(
        CrossMainlineComparisonResult(
            entry_kind=M09EntryKind.E2_CROSS_COMPARISON,
            study_version=study_version,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_snapshot_version=request.live_snapshot_version,
            live_admission_status=adm.admission_status,
            artifact_status=artifact_status,
            digest_publish_eligibility=digest_pub,
            publish_eligibility=digest_pub,
            participating_mainline_refs=tuple(
                sorted(participating, key=lambda p: p.mainline_id)
            ),
            excluded_or_missing_mainlines=tuple(
                sorted(
                    excluded,
                    key=lambda e: (e.mainline_id or "", e.e1_pinned_version_ref or ""),
                )
            ),
            primacy_ranking_status=ArtifactStatus.NOT_EVALUABLE,
            primacy_comparison_evidence=final_primacy,
            style_comparison_view=final_style,
            open_rule_disclosures=E2_DEFAULT_OPEN_DISCLOSURES,
            content_digest="",
            backwrite_to_single_line=False,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=diags,
        )
    )
    return _execute_handover(
        result,
        request_run_id=request.run_id,
        request_cutoff_at=request.cutoff_at,
        persist_to_m12=request.persist_to_m12,
        handover_port=handover_port,
        pure_receipt=handover_receipt,
        pure_exception=handover_exception,
    )


# ---------------------------------------------------------------------------
# C6-R1: Entry E3 (RC-10-R1) Structural Fade Research Engine
# ---------------------------------------------------------------------------


def evaluate_fade_r1_structural_from_inputs(
    request: FadeR1StructuralRequest,
    inputs: M09E3PureInputs,
    *,
    handover_port: M12M09HandoverPort | None = None,
    handover_receipt: M09HandoverReceipt | None = None,
    handover_exception: str | None = None,
) -> M09RunOutput:
    """Pure deterministic E3 (RC-10-R1) evaluator (zero E1 risk gate, zero R2 dependency)."""

    study_version = derive_study_version(request)
    adm = _evaluate_stage_a_admission(
        request=request,
        expected_entry=M09EntryKind.E3_FADE_R1,
        calendar=inputs.calendar,
        live_snapshot=inputs.live_snapshot,
        injected_payload=inputs.injected_payload,
        require_target_scope=True,
        require_non_empty_members=True,
    )
    if adm.p1_failed:
        return _p1_failed_output(M09EntryKind.E3_FADE_R1, adm.diagnostics)

    if adm.outcome_status is not ArtifactStatus.COMPLETE:
        sig_map = {
            ArtifactStatus.BLOCKED: R1SignalLayer.BLOCKED,
            ArtifactStatus.NOT_EVALUABLE: R1SignalLayer.NOT_EVALUABLE,
            ArtifactStatus.UNKNOWN: R1SignalLayer.UNKNOWN,
            ArtifactStatus.FAILED: R1SignalLayer.FAILED,
        }
        early = _seal_artifact(
            FadeR1StructuralResult(
                entry_kind=M09EntryKind.E3_FADE_R1,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=(
                    request.live_snapshot_version
                    if not is_forbidden_implicit_version(request.live_snapshot_version)
                    else None
                ),
                mainline_id=request.mainline_id if _is_non_empty_str(request.mainline_id) else None,
                scope_version=adm.scope_version,
                live_admission_status=adm.admission_status,
                price_series_basis=None,
                form_a_pullback_break_evidence=None,
                form_b_unilateral_crash_observation=None,
                form_c_pierce_only_observation=None,
                r1_signal_layer=sig_map[adm.outcome_status],
                direct_candidate_eligible=False,
                required_next_step=R1NextStepAuthority.NONE,
                artifact_status=adm.outcome_status,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E3_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=adm.diagnostics,
            )
        )
        return _execute_handover(
            early,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    assert adm.scope_version is not None
    scope_version = adm.scope_version
    mainline_id = request.mainline_id
    diags: list[Diagnostic] = list(adm.diagnostics)

    # Pre-gate: DF-06b & M03 RC-03.3/03.4 readiness
    if request.m03_pinned_version_ref is None:
        diags.append(
            Diagnostic(
                code=M09_THEME_SERIES_UNAVAILABLE,
                field="m03_pinned_version_ref",
                key=(mainline_id,),
                message="Upstream DF-06b mainline price series and M03 RC-03.3/03.4 evidence not provided",
            )
        )
        not_eval = _seal_artifact(
            FadeR1StructuralResult(
                entry_kind=M09EntryKind.E3_FADE_R1,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                price_series_basis=None,
                form_a_pullback_break_evidence=None,
                form_b_unilateral_crash_observation=None,
                form_c_pierce_only_observation=None,
                r1_signal_layer=R1SignalLayer.NOT_EVALUABLE,
                direct_candidate_eligible=False,
                required_next_step=R1NextStepAuthority.NONE,
                artifact_status=ArtifactStatus.NOT_EVALUABLE,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E3_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            not_eval,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    m03 = inputs.m03_tech
    if (
        m03 is None
        or m03.read_status is ArtifactStatus.FAILED
        or m03.artifact_status is ArtifactStatus.FAILED
    ):
        if m03 is not None:
            diags.extend(m03.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="m03_pinned_version_ref",
                key=(mainline_id, request.m03_pinned_version_ref),
                message="M03 technical evidence read returned FAILED",
            )
        )
        failed = _seal_artifact(
            FadeR1StructuralResult(
                entry_kind=M09EntryKind.E3_FADE_R1,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                price_series_basis=None,
                form_a_pullback_break_evidence=None,
                form_b_unilateral_crash_observation=None,
                form_c_pierce_only_observation=None,
                r1_signal_layer=R1SignalLayer.FAILED,
                direct_candidate_eligible=False,
                required_next_step=R1NextStepAuthority.NONE,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E3_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    diags.extend(m03.diagnostics)

    # R1-PRE-B: Permission / binding / cutoff checks
    if not is_valid_aware_datetime(m03.cutoff_at) or not check_cutoff_not_after(
        m03.cutoff_at, request.cutoff_at  # type: ignore[arg-type]
    ):
        code = (
            M09_INVALID_CUTOFF
            if not is_valid_aware_datetime(m03.cutoff_at)
            else M09_CUTOFF_ORDER_VIOLATION
        )
        diags.append(
            Diagnostic(
                code=code,
                field="m03_pinned_version_ref",
                key=(mainline_id, request.m03_pinned_version_ref),
                message="M03 cutoff_at invalid or violates causal non-inversion",
            )
        )
        blocked = _seal_artifact(
            FadeR1StructuralResult(
                entry_kind=M09EntryKind.E3_FADE_R1,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                price_series_basis=None,
                form_a_pullback_break_evidence=None,
                form_b_unilateral_crash_observation=None,
                form_c_pierce_only_observation=None,
                r1_signal_layer=R1SignalLayer.BLOCKED,
                direct_candidate_eligible=False,
                required_next_step=R1NextStepAuthority.NONE,
                artifact_status=ArtifactStatus.BLOCKED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E3_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            blocked,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    if (
        m03.read_status is not ArtifactStatus.COMPLETE
        or m03.artifact_status is ArtifactStatus.BLOCKED
        or m03.save_status is not SaveStatus.SAVED
        or m03.pinned_version_ref != request.m03_pinned_version_ref
        or m03.mainline_id != mainline_id
        or m03.scope_version != scope_version
        or m03.trade_date != request.trade_date
        or m03.read_semantics != READ_SEMANTICS_PHASE1A
        or m03.publish_eligibility not in _PUBLISHABLE_ALLOWED
    ):
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                field="m03_pinned_version_ref",
                key=(mainline_id, request.m03_pinned_version_ref),
                message="M03 evidence blocked, unsaved, unpublished, or scope/version mismatch",
            )
        )
        blocked = _seal_artifact(
            FadeR1StructuralResult(
                entry_kind=M09EntryKind.E3_FADE_R1,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                price_series_basis=None,
                form_a_pullback_break_evidence=None,
                form_b_unilateral_crash_observation=None,
                form_c_pierce_only_observation=None,
                r1_signal_layer=R1SignalLayer.BLOCKED,
                direct_candidate_eligible=False,
                required_next_step=R1NextStepAuthority.NONE,
                artifact_status=ArtifactStatus.BLOCKED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E3_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            blocked,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    # R1-PRE-N: DF-06b unavailable or M03 RC-03.3/03.4 unfrozen
    if (
        m03.df06b_series_available is not True
        or m03.rc03_3_4_frozen is not True
        or not _is_non_empty_str(m03.price_series_basis)
    ):
        diags.append(
            Diagnostic(
                code=M09_THEME_SERIES_UNAVAILABLE,
                field="price_series_basis",
                key=(mainline_id, request.m03_pinned_version_ref),
                message="DF-06b mainline price series unavailable or M03 RC-03.3/03.4 rules unfrozen",
            )
        )
        not_eval = _seal_artifact(
            FadeR1StructuralResult(
                entry_kind=M09EntryKind.E3_FADE_R1,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                price_series_basis=m03.price_series_basis,
                form_a_pullback_break_evidence=None,
                form_b_unilateral_crash_observation=None,
                form_c_pierce_only_observation=None,
                r1_signal_layer=R1SignalLayer.NOT_EVALUABLE,
                direct_candidate_eligible=False,
                required_next_step=R1NextStepAuthority.NONE,
                artifact_status=ArtifactStatus.NOT_EVALUABLE,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E3_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            not_eval,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    # 18-cell core evaluation: P_struct(6) x P_crash(3)
    fa_state = m03.form_a_state or R1FormAStructuralState.EVIDENCE_UNKNOWN
    fb_state = m03.form_b_state or R1FormBObservationState.UNKNOWN_OR_TBD

    # Distinguish B3 evidence unknown vs B3 rule-only TBD for cells 3 & 15
    fb_obs_all_present = all(
        _is_non_empty_str(obs)
        for obs in (
            m03.form_b_break_depth_obs,
            m03.form_b_close_recovery_obs,
            m03.form_b_lower_lows_obs,
            m03.form_b_volume_and_member_collapse_obs,
        )
    )
    form_b_evidence_unknown = (
        fb_state is R1FormBObservationState.UNKNOWN_OR_TBD
        and (not fb_obs_all_present or m03.artifact_status is ArtifactStatus.UNKNOWN)
    )

    r1_signal, direct_eligible, next_step, artifact_status, digest_pub = (
        resolve_e3_18_cell(
            fa_state, fb_state, form_b_evidence_unknown=form_b_evidence_unknown
        )
    )

    fa_status = (
        ArtifactStatus.UNKNOWN
        if fa_state
        in (
            R1FormAStructuralState.UNKNOWN_NOT_YET_OBSERVED,
            R1FormAStructuralState.EVIDENCE_UNKNOWN,
        )
        else ArtifactStatus.COMPLETE
    )
    fa_reasons: list[str] = []
    if fa_state in (
        R1FormAStructuralState.PIERCE_ONLY_OBSERVING,
        R1FormAStructuralState.SINGLE_ROUND_REFUTED,
    ):
        fa_reasons.append(M09_R1_PIERCE_ONLY_REQUIRES_ANALYST)
        diags.append(
            Diagnostic(
                code=M09_R1_PIERCE_ONLY_REQUIRES_ANALYST,
                field="form_c_pierce_only_observation",
                key=(mainline_id, fa_state.value),
                message="Ruling 3: pierce-only / single-round refuted requires analyst observation & confirmation (direct_candidate_eligible=False)",
            )
        )

    fb_reasons: list[str] = []
    if fb_state is R1FormBObservationState.NO_CRASH_EVIDENCE:
        fb_status = ArtifactStatus.COMPLETE
    elif fb_state is R1FormBObservationState.OBSERVATION_ACTIVE:
        fb_status = ArtifactStatus.PARTIAL
        fb_reasons.append(M09_R1_FORM_B_RULE_TBD)
        diags.append(
            Diagnostic(
                code=M09_R1_FORM_B_RULE_TBD,
                field="form_b_unilateral_crash_observation",
                key=(mainline_id,),
                message="Form B unilateral crash X%/N thresholds unfrozen (OPEN-M09-02); observation only",
            )
        )
    else:
        fb_status = (
            ArtifactStatus.UNKNOWN
            if form_b_evidence_unknown
            else ArtifactStatus.NOT_EVALUABLE
        )
        fb_reasons.append(M09_R1_FORM_B_RULE_TBD)
        diags.append(
            Diagnostic(
                code=M09_R1_FORM_B_RULE_TBD,
                field="form_b_unilateral_crash_observation",
                key=(mainline_id,),
                message="Form B unilateral crash evidence unknown or X%/N thresholds unfrozen (OPEN-M09-02)",
            )
        )

    if fa_state in (
        R1FormAStructuralState.PIERCE_ONLY_OBSERVING,
        R1FormAStructuralState.SINGLE_ROUND_REFUTED,
    ):
        form_c = R1FormCPierceOnlyObservation(
            pierce_detected=True,
            direct_candidate_eligible=False,
            required_next_step=R1NextStepAuthority.ANALYST_OBSERVATION_AND_CONFIRMATION,
        )
    elif fa_state is R1FormAStructuralState.EFFECTIVE_BREAK_CONFIRMED:
        form_c = R1FormCPierceOnlyObservation(
            pierce_detected=True,
            direct_candidate_eligible=False,
            required_next_step=R1NextStepAuthority.NONE,
        )
    elif fa_state in (
        R1FormAStructuralState.NO_PIERCE,
        R1FormAStructuralState.INVALIDATED_NEW_HIGH,
    ):
        form_c = R1FormCPierceOnlyObservation(
            pierce_detected=False,
            direct_candidate_eligible=False,
            required_next_step=R1NextStepAuthority.NONE,
        )
    else:
        form_c = R1FormCPierceOnlyObservation(
            pierce_detected=None,
            direct_candidate_eligible=False,
            required_next_step=R1NextStepAuthority.NONE,
        )

    result = _seal_artifact(
        FadeR1StructuralResult(
            entry_kind=M09EntryKind.E3_FADE_R1,
            study_version=study_version,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_snapshot_version=request.live_snapshot_version,
            mainline_id=mainline_id,
            scope_version=scope_version,
            live_admission_status=adm.admission_status,
            price_series_basis=m03.price_series_basis,
            form_a_pullback_break_evidence=R1FormAEvidence(
                status=fa_status,
                structural_state=fa_state,
                m03_pinned_version_ref=m03.pinned_version_ref,
                reason_codes=_dedup_sort_strs(fa_reasons),
            ),
            form_b_unilateral_crash_observation=R1FormBObservation(
                status=fb_status,
                observation_state=fb_state,
                break_depth_obs=m03.form_b_break_depth_obs,
                close_recovery_obs=m03.form_b_close_recovery_obs,
                lower_lows_obs=m03.form_b_lower_lows_obs,
                volume_and_member_collapse_obs=m03.form_b_volume_and_member_collapse_obs,
                reason_codes=_dedup_sort_strs(fb_reasons),
            ),
            form_c_pierce_only_observation=form_c,
            r1_signal_layer=r1_signal,
            direct_candidate_eligible=direct_eligible,
            required_next_step=next_step,
            artifact_status=artifact_status,
            digest_publish_eligibility=digest_pub,
            publish_eligibility=digest_pub,
            open_rule_disclosures=E3_DEFAULT_OPEN_DISCLOSURES,
            content_digest="",
            r2_dependency=DEPENDENCY_NONE,
            cycle_risk_gate_dependency=DEPENDENCY_NONE,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=diags,
        )
    )
    return _execute_handover(
        result,
        request_run_id=request.run_id,
        request_cutoff_at=request.cutoff_at,
        persist_to_m12=request.persist_to_m12,
        handover_port=handover_port,
        pure_receipt=handover_receipt,
        pure_exception=handover_exception,
    )


# ---------------------------------------------------------------------------
# C6-R2: Entry E4 (RC-10-R2) Sentiment Fade Research Engine
# ---------------------------------------------------------------------------


def _counts_violate_df07_conservation(
    m01: M01MainlineFactsView, dedup_member_count: int
) -> bool:
    for val in (
        m01.known_limit_denom,
        m01.unknown_or_na_limit_count,
        m01.limit_down_count,
        m01.limit_up_count,
    ):
        if val is not None and (val < 0 or val > dedup_member_count):
            return True
    if (
        m01.known_limit_denom is not None
        and m01.unknown_or_na_limit_count is not None
        and m01.known_limit_denom + m01.unknown_or_na_limit_count != dedup_member_count
    ):
        return True
    if (
        m01.limit_down_count is not None
        and m01.known_limit_denom is not None
        and m01.limit_down_count > m01.known_limit_denom
    ):
        return True
    if (
        m01.limit_up_count is not None
        and m01.known_limit_denom is not None
        and m01.limit_up_count > m01.known_limit_denom
    ):
        return True
    if (
        m01.limit_up_count is not None
        and m01.limit_down_count is not None
        and m01.known_limit_denom is not None
        and m01.limit_up_count + m01.limit_down_count > m01.known_limit_denom
    ):
        return True
    return False


def _counts_violate_big_loss_conservation(
    m01: M01MainlineFactsView,
    m02: M02MarketEnvView | None,
    dedup_member_count: int,
) -> bool:
    for val in (
        m01.big_loss_count,
        m01.big_loss_known_denom,
        m01.big_loss_unknown_or_na_count,
    ):
        if val is not None and (val < 0 or val > dedup_member_count):
            return True
    if (
        m01.big_loss_known_denom is not None
        and m01.big_loss_unknown_or_na_count is not None
        and m01.big_loss_known_denom + m01.big_loss_unknown_or_na_count
        != dedup_member_count
    ):
        return True
    if (
        m01.big_loss_count is not None
        and m01.big_loss_known_denom is not None
        and m01.big_loss_count > m01.big_loss_known_denom
    ):
        return True
    if m02 is not None:
        if m02.market_big_loss_known_denom is not None and m02.market_big_loss_known_denom < 0:
            return True
        if m02.market_big_loss_count is not None and m02.market_big_loss_count < 0:
            return True
        if (
            m02.market_big_loss_count is not None
            and m02.market_big_loss_known_denom is not None
            and m02.market_big_loss_count > m02.market_big_loss_known_denom
        ):
            return True
    return False


def evaluate_fade_r2_sentiment_from_inputs(
    request: FadeR2SentimentRequest,
    inputs: M09E4PureInputs,
    *,
    handover_port: M12M09HandoverPort | None = None,
    handover_receipt: M09HandoverReceipt | None = None,
    handover_exception: str | None = None,
) -> M09RunOutput:
    """Pure deterministic E4 (RC-10-R2) evaluator (zero E1 risk gate, zero R1 dependency, R2-P1b isolation)."""

    study_version = derive_study_version(request)
    adm = _evaluate_stage_a_admission(
        request=request,
        expected_entry=M09EntryKind.E4_FADE_R2,
        calendar=inputs.calendar,
        live_snapshot=inputs.live_snapshot,
        injected_payload=inputs.injected_payload,
        require_target_scope=True,
        require_non_empty_members=True,
    )
    if adm.p1_failed:
        return _p1_failed_output(M09EntryKind.E4_FADE_R2, adm.diagnostics)

    if adm.outcome_status is not ArtifactStatus.COMPLETE:
        sig_map = {
            ArtifactStatus.BLOCKED: R2SignalLayer.BLOCKED,
            ArtifactStatus.NOT_EVALUABLE: R2SignalLayer.NOT_EVALUABLE,
            ArtifactStatus.UNKNOWN: R2SignalLayer.UNKNOWN,
            ArtifactStatus.FAILED: R2SignalLayer.FAILED,
        }
        early = _seal_artifact(
            FadeR2SentimentResult(
                entry_kind=M09EntryKind.E4_FADE_R2,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=(
                    request.live_snapshot_version
                    if not is_forbidden_implicit_version(request.live_snapshot_version)
                    else None
                ),
                mainline_id=request.mainline_id if _is_non_empty_str(request.mainline_id) else None,
                scope_version=adm.scope_version,
                live_admission_status=adm.admission_status,
                coverage_and_denominator_audit=None,
                path_a_extreme_limit_down=None,
                path_b_ordinary_big_loss_observation=None,
                r2_signal_layer=sig_map[adm.outcome_status],
                direct_candidate_eligible=False,
                candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
                artifact_status=adm.outcome_status,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E4_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=adm.diagnostics,
            )
        )
        return _execute_handover(
            early,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    assert adm.scope_version is not None
    scope_version = adm.scope_version
    mainline_id = request.mainline_id
    dedup_member_count = len(adm.dedup_members)
    diags: list[Diagnostic] = list(adm.diagnostics)

    # Step 1: R2-P1a — M01 mandatory read failure -> FAILED, no conclusions on either path
    m01 = inputs.m01_facts
    if m01 is None or m01.read_status is ArtifactStatus.FAILED:
        if m01 is not None:
            diags.extend(m01.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="m01_facts",
                key=(mainline_id,),
                message="M01 mainline facts read failed (R2-P1a)",
            )
        )
        failed = _seal_artifact(
            FadeR2SentimentResult(
                entry_kind=M09EntryKind.E4_FADE_R2,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                coverage_and_denominator_audit=None,
                path_a_extreme_limit_down=None,
                path_b_ordinary_big_loss_observation=None,
                r2_signal_layer=R2SignalLayer.FAILED,
                direct_candidate_eligible=False,
                candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
                artifact_status=ArtifactStatus.FAILED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E4_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            failed,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    diags.extend(m01.diagnostics)

    # Verify M01 binding & member_count == dedup_member_count > 0
    if (
        m01.trade_date != request.trade_date
        or m01.read_semantics != READ_SEMANTICS_PHASE1A
        or m01.member_count != dedup_member_count
        or m01.read_status is ArtifactStatus.BLOCKED
    ):
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                field="m01_facts",
                key=(mainline_id, m01.member_count, dedup_member_count),
                message="M01 facts blocked or trade_date/read_semantics/member_count mismatch",
            )
        )
        blocked = _seal_artifact(
            FadeR2SentimentResult(
                entry_kind=M09EntryKind.E4_FADE_R2,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                coverage_and_denominator_audit=None,
                path_a_extreme_limit_down=None,
                path_b_ordinary_big_loss_observation=None,
                r2_signal_layer=R2SignalLayer.BLOCKED,
                direct_candidate_eligible=False,
                candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
                artifact_status=ArtifactStatus.BLOCKED,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E4_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            blocked,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    # Step 2: Evaluate Path A independently (ZERO M02 dependency)
    path_a_invalid_count = False
    if m01.df07_limit_status is ArtifactStatus.BLOCKED:
        coverage_state = R2CoverageState.UPSTREAM_DF07_BLOCKED
        coverage_ratio_str: str | None = None
        path_a = R2PathAResult(
            status=ArtifactStatus.BLOCKED,
            limit_down_count=None,
            known_limit_denom=None,
            limit_down_ratio=None,
            threshold_ge_50pct_hit=None,
            direct_candidate_eligible=False,
            candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
            reason_codes=(M09_M01_DF07_BLOCKED,),
        )
        diags.append(
            Diagnostic(
                code=M09_M01_DF07_BLOCKED,
                field="path_a_extreme_limit_down",
                key=(mainline_id,),
                message="M01 DF-07 real limit-up/limit-down facts are BLOCKED; pct_chg proxy forbidden",
            )
        )
    elif _counts_violate_df07_conservation(m01, dedup_member_count):
        path_a_invalid_count = True
        coverage_state = R2CoverageState.INSUFFICIENT_OR_ZERO_DENOM
        coverage_ratio_str = None
        path_a = R2PathAResult(
            status=ArtifactStatus.BLOCKED,
            limit_down_count=None,
            known_limit_denom=None,
            limit_down_ratio=None,
            threshold_ge_50pct_hit=None,
            direct_candidate_eligible=False,
            candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
            reason_codes=(M09_R2_INVALID_COUNT_OR_DENOM,),
        )
        diags.append(
            Diagnostic(
                code=M09_R2_INVALID_COUNT_OR_DENOM,
                field="path_a_extreme_limit_down",
                key=(mainline_id,),
                message="Invalid or contradictory DF-07 count/denominator conservation rejected",
            )
        )
    elif (
        m01.df07_limit_status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
        or m01.known_limit_denom is None
        or m01.known_limit_denom == 0
        or m01.unknown_or_na_limit_count is None
        or m01.limit_down_count is None
        or m01.known_limit_denom < dedup_member_count
    ):
        coverage_state = R2CoverageState.INSUFFICIENT_OR_ZERO_DENOM
        coverage_ratio_str = (
            format_decimal_ratio(m01.known_limit_denom, dedup_member_count)
            if (m01.known_limit_denom is not None and dedup_member_count > 0)
            else None
        )
        path_a = R2PathAResult(
            status=ArtifactStatus.UNKNOWN,
            limit_down_count=m01.limit_down_count,
            known_limit_denom=m01.known_limit_denom,
            limit_down_ratio=None,
            threshold_ge_50pct_hit=None,
            direct_candidate_eligible=False,
            candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
            reason_codes=(M09_R2_COVERAGE_INSUFFICIENT_OR_ZERO_DENOM,),
        )
        diags.append(
            Diagnostic(
                code=M09_R2_COVERAGE_INSUFFICIENT_OR_ZERO_DENOM,
                field="coverage_and_denominator_audit",
                key=(mainline_id,),
                message="Insufficient coverage or zero/missing known_limit_denom keeps Path A UNKNOWN",
            )
        )
    else:
        # MC1: RELIABLE_COVERAGE -> exact integer cross-multiplication 2*limit_down >= known_limit_denom
        coverage_state = R2CoverageState.RELIABLE_COVERAGE
        coverage_ratio_str = format_decimal_ratio(
            m01.known_limit_denom, dedup_member_count
        )
        ratio_display = format_decimal_ratio(
            m01.limit_down_count, m01.known_limit_denom
        )
        hit_ge_50 = 2 * m01.limit_down_count >= m01.known_limit_denom
        if hit_ge_50:
            path_a = R2PathAResult(
                status=ArtifactStatus.COMPLETE,
                limit_down_count=m01.limit_down_count,
                known_limit_denom=m01.known_limit_denom,
                limit_down_ratio=ratio_display,
                threshold_ge_50pct_hit=True,
                direct_candidate_eligible=False,
                candidate_confirmation_authority=R2ConfirmationAuthority.OWNER_TONY_REQUIRED,
                reason_codes=(M09_R2_EXTREME_OBSERVATION_AWAITING_TONY,),
            )
            diags.append(
                Diagnostic(
                    code=M09_R2_EXTREME_OBSERVATION_AWAITING_TONY,
                    field="path_a_extreme_limit_down",
                    key=(mainline_id,),
                    message=(
                        "Real limit-down ratio >= 50% is an observation signal requiring "
                        "Owner (Tony) confirmation for fade candidate"
                    ),
                )
            )
        else:
            path_a = R2PathAResult(
                status=ArtifactStatus.COMPLETE,
                limit_down_count=m01.limit_down_count,
                known_limit_denom=m01.known_limit_denom,
                limit_down_ratio=ratio_display,
                threshold_ge_50pct_hit=False,
                direct_candidate_eligible=False,
                candidate_confirmation_authority=R2ConfirmationAuthority.NONE,
                reason_codes=(),
            )

    # Step 3: Evaluate Path B & M02 benchmark with path-level failure isolation (R2-P1b)
    m02 = inputs.m02_env
    m02_failed = inputs.m02_read_failed or (
        request.m02_pinned_version_ref is not None
        and (
            m02 is None
            or m02.read_status is ArtifactStatus.FAILED
            or m02.artifact_status is ArtifactStatus.FAILED
        )
    )

    coverage_audit = R2CoverageAudit(
        dedup_member_count=dedup_member_count,
        known_limit_denom=(
            None if (path_a_invalid_count or coverage_state is R2CoverageState.UPSTREAM_DF07_BLOCKED) else m01.known_limit_denom
        ),
        unknown_or_na_count=(
            None if (path_a_invalid_count or coverage_state is R2CoverageState.UPSTREAM_DF07_BLOCKED) else m01.unknown_or_na_limit_count
        ),
        coverage_ratio=coverage_ratio_str,
        coverage_state=coverage_state,
        m02_benchmark_pinned_ref=request.m02_pinned_version_ref,
    )

    # Tri-state zero_limit_up_fact per Contract §2.4(4) & §3.2(4)
    if m01.limit_up_count is None:
        zero_lu_fact: bool | None = None
    elif m01.limit_up_count == 0:
        zero_lu_fact = True
    else:
        zero_lu_fact = False

    if m02_failed:
        # R2-P1b: Propagate M02 failure truthfully while PRESERVING Path A evidence intact!
        if m02 is not None:
            diags.extend(m02.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_R2_M02_BENCHMARK_FAILED_PATH_A_PRESERVED,
                field="path_b_ordinary_big_loss_observation",
                key=(mainline_id, request.m02_pinned_version_ref),
                message=(
                    "M02 benchmark failed (R2-P1b): propagating FAILED/WITHHELD while "
                    "preserving Path A observation evidence with direct_candidate_eligible=False"
                    + (
                        f" ({inputs.m02_read_error_message})"
                        if inputs.m02_read_error_message
                        else ""
                    )
                ),
            )
        )
        path_b = R2PathBResult(
            status=ArtifactStatus.FAILED,
            path_b_state=R2PathBState.FAILED_M02_BENCHMARK,
            mainline_big_loss_count=m01.big_loss_count,
            mainline_big_loss_known_denom=m01.big_loss_known_denom,
            mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
            mainline_big_loss_coverage_ratio=None,
            mainline_big_loss_ratio=None,
            mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
            mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
            mainline_limit_up_count=m01.limit_up_count,
            zero_limit_up_fact=zero_lu_fact,
            loss_to_limit_up_ratio=None,
            relative_benchmark_status=ArtifactStatus.FAILED,
            benchmark_basis_matched=None,
            m02_market_big_loss_ref=None,
            relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                m01.relay_and_breadth_deterioration_refs
            ),
            reason_codes=(M09_R2_M02_BENCHMARK_FAILED_PATH_A_PRESERVED,),
        )
        r2_sig, direct_el, auth, art_st, dig_pub = resolve_e4_16_cell(
            coverage_state,
            threshold_ge_50pct_hit=path_a.threshold_ge_50pct_hit,
            path_b_state=R2PathBState.FAILED_M02_BENCHMARK,
        )
        res_p1b = _seal_artifact(
            FadeR2SentimentResult(
                entry_kind=M09EntryKind.E4_FADE_R2,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                scope_version=scope_version,
                live_admission_status=adm.admission_status,
                coverage_and_denominator_audit=coverage_audit,
                path_a_extreme_limit_down=path_a,
                path_b_ordinary_big_loss_observation=path_b,
                r2_signal_layer=r2_sig,
                direct_candidate_eligible=direct_el,
                candidate_confirmation_authority=auth,
                artifact_status=art_st,
                digest_publish_eligibility=dig_pub,
                publish_eligibility=dig_pub,
                open_rule_disclosures=E4_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=diags,
            )
        )
        return _execute_handover(
            res_p1b,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    # Check M02 binding/cutoff if m02_pinned_version_ref was provided
    m02_binding_blocked = False
    if request.m02_pinned_version_ref is not None and m02 is not None:
        diags.extend(m02.diagnostics)
        if not is_valid_aware_datetime(m02.cutoff_at):
            m02_binding_blocked = True
            diags.append(
                Diagnostic(
                    code=M09_INVALID_CUTOFF,
                    field="m02_pinned_version_ref",
                    key=(mainline_id, request.m02_pinned_version_ref),
                    message="M02 benchmark cutoff_at is not timezone-aware",
                )
            )
        elif not check_cutoff_not_after(m02.cutoff_at, request.cutoff_at):  # type: ignore[arg-type]
            m02_binding_blocked = True
            diags.append(
                Diagnostic(
                    code=M09_CUTOFF_ORDER_VIOLATION,
                    field="m02_pinned_version_ref",
                    key=(mainline_id, request.m02_pinned_version_ref),
                    message="M02 benchmark cutoff_at exceeds request.cutoff_at",
                )
            )
        elif (
            m02.read_status is not ArtifactStatus.COMPLETE
            or m02.save_status is not SaveStatus.SAVED
            or m02.pinned_version_ref != request.m02_pinned_version_ref
            or m02.trade_date != request.trade_date
            or m02.read_semantics != READ_SEMANTICS_PHASE1A
            or m02.publish_eligibility not in _PUBLISHABLE_ALLOWED
        ):
            m02_binding_blocked = True
            diags.append(
                Diagnostic(
                    code=M09_UPSTREAM_UNPINNED_OR_MISMATCH,
                    field="m02_pinned_version_ref",
                    key=(mainline_id, request.m02_pinned_version_ref),
                    message="M02 benchmark unsaved, unpublished, blocked, or binding mismatch",
                )
            )

    # Path B strong guards: invalid counts -> basis mismatch -> missing denom/benchmark -> tri-state limit-up
    path_b_reasons: list[str] = []
    if m02_binding_blocked:
        path_b = R2PathBResult(
            status=ArtifactStatus.BLOCKED,
            path_b_state=R2PathBState.BLOCKED_BASIS_OR_COUNT_INVALID,
            mainline_big_loss_count=m01.big_loss_count,
            mainline_big_loss_known_denom=m01.big_loss_known_denom,
            mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
            mainline_big_loss_coverage_ratio=None,
            mainline_big_loss_ratio=None,
            mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
            mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
            mainline_limit_up_count=m01.limit_up_count,
            zero_limit_up_fact=zero_lu_fact,
            loss_to_limit_up_ratio=None,
            relative_benchmark_status=ArtifactStatus.BLOCKED,
            benchmark_basis_matched=None,
            m02_market_big_loss_ref=m02.market_big_loss_ref if m02 else None,
            m02_market_big_loss_known_denom=m02.market_big_loss_known_denom if m02 else None,
            m02_market_big_loss_coverage_ratio=m02.market_big_loss_coverage_ratio if m02 else None,
            m02_market_big_loss_threshold_basis_id=m02.market_big_loss_threshold_basis_id if m02 else None,
            m02_market_big_loss_denom_basis_id=m02.market_big_loss_denom_basis_id if m02 else None,
            relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                m01.relay_and_breadth_deterioration_refs
            ),
            reason_codes=(M09_UPSTREAM_UNPINNED_OR_MISMATCH,),
        )
    elif _counts_violate_big_loss_conservation(m01, m02, dedup_member_count):
        diags.append(
            Diagnostic(
                code=M09_R2_INVALID_COUNT_OR_DENOM,
                field="path_b_ordinary_big_loss_observation",
                key=(mainline_id,),
                message="Path B mainline or market big-loss counts violate conservation constraints",
            )
        )
        path_b = R2PathBResult(
            status=ArtifactStatus.BLOCKED,
            path_b_state=R2PathBState.BLOCKED_BASIS_OR_COUNT_INVALID,
            mainline_big_loss_count=m01.big_loss_count,
            mainline_big_loss_known_denom=m01.big_loss_known_denom,
            mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
            mainline_big_loss_coverage_ratio=None,
            mainline_big_loss_ratio=None,
            mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
            mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
            mainline_limit_up_count=m01.limit_up_count,
            zero_limit_up_fact=zero_lu_fact,
            loss_to_limit_up_ratio=None,
            relative_benchmark_status=(
                m02.relative_benchmark_status if m02 is not None else ArtifactStatus.NOT_EVALUABLE
            ),
            benchmark_basis_matched=None,
            m02_market_big_loss_ref=m02.market_big_loss_ref if m02 else None,
            m02_market_big_loss_known_denom=m02.market_big_loss_known_denom if m02 else None,
            m02_market_big_loss_coverage_ratio=m02.market_big_loss_coverage_ratio if m02 else None,
            m02_market_big_loss_threshold_basis_id=m02.market_big_loss_threshold_basis_id if m02 else None,
            m02_market_big_loss_denom_basis_id=m02.market_big_loss_denom_basis_id if m02 else None,
            relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                m01.relay_and_breadth_deterioration_refs
            ),
            reason_codes=(M09_R2_INVALID_COUNT_OR_DENOM,),
        )
    else:
        # Check basis mismatch (both non-empty and disagree -> deterministic BLOCKED even if M02 COMPLETE)
        thresh_both = _is_non_empty_str(m01.big_loss_threshold_basis_id) and (
            m02 is not None and _is_non_empty_str(m02.market_big_loss_threshold_basis_id)
        )
        denom_both = _is_non_empty_str(m01.big_loss_denom_basis_id) and (
            m02 is not None and _is_non_empty_str(m02.market_big_loss_denom_basis_id)
        )
        basis_conflict = (
            thresh_both
            and m01.big_loss_threshold_basis_id != m02.market_big_loss_threshold_basis_id  # type: ignore[union-attr]
        ) or (
            denom_both
            and m01.big_loss_denom_basis_id != m02.market_big_loss_denom_basis_id  # type: ignore[union-attr]
        )
        if basis_conflict:
            diags.append(
                Diagnostic(
                    code=M09_R2_BENCHMARK_BASIS_MISMATCH,
                    field="path_b_ordinary_big_loss_observation",
                    key=(mainline_id,),
                    message="Path B mainline and M02 market big-loss threshold or denominator basis mismatch",
                )
            )
            path_b = R2PathBResult(
                status=ArtifactStatus.BLOCKED,
                path_b_state=R2PathBState.BLOCKED_BASIS_OR_COUNT_INVALID,
                mainline_big_loss_count=m01.big_loss_count,
                mainline_big_loss_known_denom=m01.big_loss_known_denom,
                mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
                mainline_big_loss_coverage_ratio=(
                    format_decimal_ratio(m01.big_loss_known_denom, dedup_member_count)
                    if m01.big_loss_known_denom is not None
                    else None
                ),
                mainline_big_loss_ratio=None,
                mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
                mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
                mainline_limit_up_count=m01.limit_up_count,
                zero_limit_up_fact=zero_lu_fact,
                loss_to_limit_up_ratio=None,
                relative_benchmark_status=m02.relative_benchmark_status,  # type: ignore[union-attr]
                benchmark_basis_matched=False,
                m02_market_big_loss_ref=m02.market_big_loss_ref,  # type: ignore[union-attr]
                m02_market_big_loss_known_denom=m02.market_big_loss_known_denom,  # type: ignore[union-attr]
                m02_market_big_loss_coverage_ratio=m02.market_big_loss_coverage_ratio,  # type: ignore[union-attr]
                m02_market_big_loss_threshold_basis_id=m02.market_big_loss_threshold_basis_id,  # type: ignore[union-attr]
                m02_market_big_loss_denom_basis_id=m02.market_big_loss_denom_basis_id,  # type: ignore[union-attr]
                relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                    m01.relay_and_breadth_deterioration_refs
                ),
                reason_codes=(M09_R2_BENCHMARK_BASIS_MISMATCH,),
            )
        else:
            ml_big_loss_ready = (
                m01.big_loss_count is not None
                and m01.big_loss_known_denom is not None
                and m01.big_loss_known_denom > 0
                and m01.big_loss_unknown_or_na_count is not None
                and m01.big_loss_known_denom == dedup_member_count
                and _is_non_empty_str(m01.big_loss_threshold_basis_id)
                and _is_non_empty_str(m01.big_loss_denom_basis_id)
            )
            m02_bench_ready = (
                m02 is not None
                and m02.relative_benchmark_status
                in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
                and _is_non_empty_str(m02.market_big_loss_ref)
                and m02.market_big_loss_known_denom is not None
                and m02.market_big_loss_known_denom > 0
                and _is_non_empty_str(m02.market_big_loss_coverage_ratio)
                and _is_non_empty_str(m02.market_big_loss_threshold_basis_id)
                and _is_non_empty_str(m02.market_big_loss_denom_basis_id)
            )

            if not ml_big_loss_ready or not m02_bench_ready:
                ml_cov_str = (
                    format_decimal_ratio(m01.big_loss_known_denom, dedup_member_count)
                    if (m01.big_loss_known_denom is not None and dedup_member_count > 0)
                    else None
                )
                path_b_reasons.append(M09_R2_RELATIVE_BENCHMARK_MISSING)
                if not ml_big_loss_ready:
                    path_b_reasons.append(M09_R2_COVERAGE_INSUFFICIENT_OR_ZERO_DENOM)
                if zero_lu_fact is True:
                    path_b_reasons.append(M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN)
                    diags.append(
                        Diagnostic(
                            code=M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN,
                            field="path_b_ordinary_big_loss_observation",
                            key=(mainline_id,),
                            message="Zero limit-up count keeps loss-to-limit-up ratio UNKNOWN while preserving zero_limit_up_fact=true",
                        )
                    )
                elif zero_lu_fact is None:
                    path_b_reasons.append(M09_R2_LIMIT_UP_COUNT_UNKNOWN)
                diags.append(
                    Diagnostic(
                        code=M09_R2_RELATIVE_BENCHMARK_MISSING,
                        field="path_b_ordinary_big_loss_observation",
                        key=(mainline_id,),
                        message="Missing same-basis M02 benchmark or mainline big-loss known denominator/basis",
                    )
                )
                path_b = R2PathBResult(
                    status=ArtifactStatus.UNKNOWN,
                    path_b_state=R2PathBState.UNKNOWN_ZERO_LIMIT_UP_OR_NO_BENCHMARK,
                    mainline_big_loss_count=m01.big_loss_count,
                    mainline_big_loss_known_denom=m01.big_loss_known_denom,
                    mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
                    mainline_big_loss_coverage_ratio=ml_cov_str,
                    mainline_big_loss_ratio=None,  # NEVER proxy with member_count!
                    mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
                    mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
                    mainline_limit_up_count=m01.limit_up_count,
                    zero_limit_up_fact=zero_lu_fact,
                    loss_to_limit_up_ratio=None,
                    relative_benchmark_status=(
                        m02.relative_benchmark_status
                        if m02 is not None
                        else ArtifactStatus.NOT_EVALUABLE
                    ),
                    benchmark_basis_matched=None,
                    m02_market_big_loss_ref=m02.market_big_loss_ref if m02 else None,
                    m02_market_big_loss_known_denom=m02.market_big_loss_known_denom if m02 else None,
                    m02_market_big_loss_coverage_ratio=m02.market_big_loss_coverage_ratio if m02 else None,
                    m02_market_big_loss_threshold_basis_id=m02.market_big_loss_threshold_basis_id if m02 else None,
                    m02_market_big_loss_denom_basis_id=m02.market_big_loss_denom_basis_id if m02 else None,
                    relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                        m01.relay_and_breadth_deterioration_refs
                    ),
                    reason_codes=_dedup_sort_strs(path_b_reasons),
                )
            else:
                # Both mainline & M02 valid and same basis matched!
                assert m01.big_loss_count is not None
                assert m01.big_loss_known_denom is not None
                assert m02 is not None
                ml_cov_str = format_decimal_ratio(
                    m01.big_loss_known_denom, dedup_member_count
                )
                ml_bl_ratio = format_decimal_ratio(
                    m01.big_loss_count, m01.big_loss_known_denom
                )
                if zero_lu_fact is True:
                    # Zero limit-up -> ratio UNKNOWN, zero_limit_up_fact=True (matches GV-2!)
                    diags.append(
                        Diagnostic(
                            code=M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN,
                            field="path_b_ordinary_big_loss_observation",
                            key=(mainline_id,),
                            message="Zero limit-up count keeps loss-to-limit-up ratio UNKNOWN while preserving zero_limit_up_fact=true",
                        )
                    )
                    path_b = R2PathBResult(
                        status=ArtifactStatus.UNKNOWN,
                        path_b_state=R2PathBState.UNKNOWN_ZERO_LIMIT_UP_OR_NO_BENCHMARK,
                        mainline_big_loss_count=m01.big_loss_count,
                        mainline_big_loss_known_denom=m01.big_loss_known_denom,
                        mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
                        mainline_big_loss_coverage_ratio=ml_cov_str,
                        mainline_big_loss_ratio=ml_bl_ratio,
                        mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
                        mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
                        mainline_limit_up_count=0,
                        zero_limit_up_fact=True,
                        loss_to_limit_up_ratio=None,
                        relative_benchmark_status=m02.relative_benchmark_status,
                        benchmark_basis_matched=True,
                        m02_market_big_loss_ref=m02.market_big_loss_ref,
                        m02_market_big_loss_known_denom=m02.market_big_loss_known_denom,
                        m02_market_big_loss_coverage_ratio=m02.market_big_loss_coverage_ratio,
                        m02_market_big_loss_threshold_basis_id=m02.market_big_loss_threshold_basis_id,
                        m02_market_big_loss_denom_basis_id=m02.market_big_loss_denom_basis_id,
                        relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                            m01.relay_and_breadth_deterioration_refs
                        ),
                        reason_codes=(
                            M09_R2_PATH_B_RULE_TBD,
                            M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN,
                        ),
                    )
                elif zero_lu_fact is None:
                    # Missing limit-up count -> zero_limit_up_fact=None (NEVER False!)
                    diags.append(
                        Diagnostic(
                            code=M09_R2_LIMIT_UP_COUNT_UNKNOWN,
                            field="path_b_ordinary_big_loss_observation",
                            key=(mainline_id,),
                            message="Missing mainline limit-up count keeps zero_limit_up_fact=None and Path B UNKNOWN",
                        )
                    )
                    path_b = R2PathBResult(
                        status=ArtifactStatus.UNKNOWN,
                        path_b_state=R2PathBState.UNKNOWN_ZERO_LIMIT_UP_OR_NO_BENCHMARK,
                        mainline_big_loss_count=m01.big_loss_count,
                        mainline_big_loss_known_denom=m01.big_loss_known_denom,
                        mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
                        mainline_big_loss_coverage_ratio=ml_cov_str,
                        mainline_big_loss_ratio=ml_bl_ratio,
                        mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
                        mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
                        mainline_limit_up_count=None,
                        zero_limit_up_fact=None,
                        loss_to_limit_up_ratio=None,
                        relative_benchmark_status=m02.relative_benchmark_status,
                        benchmark_basis_matched=True,
                        m02_market_big_loss_ref=m02.market_big_loss_ref,
                        m02_market_big_loss_known_denom=m02.market_big_loss_known_denom,
                        m02_market_big_loss_coverage_ratio=m02.market_big_loss_coverage_ratio,
                        m02_market_big_loss_threshold_basis_id=m02.market_big_loss_threshold_basis_id,
                        m02_market_big_loss_denom_basis_id=m02.market_big_loss_denom_basis_id,
                        relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                            m01.relay_and_breadth_deterioration_refs
                        ),
                        reason_codes=(
                            M09_R2_LIMIT_UP_COUNT_UNKNOWN,
                            M09_R2_PATH_B_RULE_TBD,
                        ),
                    )
                else:
                    # limit_up_count > 0 & same basis matched; OPEN-M09-03 rules TBD -> EB3 observation only
                    assert m01.limit_up_count is not None and m01.limit_up_count > 0
                    loss_ratio = format_decimal_ratio(
                        m01.big_loss_count, m01.limit_up_count
                    )
                    diags.append(
                        Diagnostic(
                            code=M09_R2_PATH_B_RULE_TBD,
                            field="path_b_ordinary_big_loss_observation",
                            key=(mainline_id,),
                            message="Path B composite big-loss rules unfrozen (OPEN-M09-03); observation only",
                        )
                    )
                    path_b = R2PathBResult(
                        status=ArtifactStatus.PARTIAL,
                        path_b_state=R2PathBState.RULE_TBD_OBSERVATION_ONLY,
                        mainline_big_loss_count=m01.big_loss_count,
                        mainline_big_loss_known_denom=m01.big_loss_known_denom,
                        mainline_big_loss_unknown_or_na_count=m01.big_loss_unknown_or_na_count,
                        mainline_big_loss_coverage_ratio=ml_cov_str,
                        mainline_big_loss_ratio=ml_bl_ratio,
                        mainline_big_loss_threshold_basis_id=m01.big_loss_threshold_basis_id,
                        mainline_big_loss_denom_basis_id=m01.big_loss_denom_basis_id,
                        mainline_limit_up_count=m01.limit_up_count,
                        zero_limit_up_fact=False,
                        loss_to_limit_up_ratio=loss_ratio,
                        relative_benchmark_status=m02.relative_benchmark_status,
                        benchmark_basis_matched=True,
                        m02_market_big_loss_ref=m02.market_big_loss_ref,
                        m02_market_big_loss_known_denom=m02.market_big_loss_known_denom,
                        m02_market_big_loss_coverage_ratio=m02.market_big_loss_coverage_ratio,
                        m02_market_big_loss_threshold_basis_id=m02.market_big_loss_threshold_basis_id,
                        m02_market_big_loss_denom_basis_id=m02.market_big_loss_denom_basis_id,
                        relay_and_breadth_deterioration_refs=_dedup_sort_strs(
                            m01.relay_and_breadth_deterioration_refs
                        ),
                        reason_codes=(M09_R2_PATH_B_RULE_TBD,),
                    )

    # Step 4: Resolve combined E4 outcome
    if path_a_invalid_count:
        r2_sig = R2SignalLayer.BLOCKED
        direct_el = False
        auth = R2ConfirmationAuthority.NONE
        art_st = ArtifactStatus.BLOCKED
        dig_pub = PublishEligibility.WITHHELD
    else:
        r2_sig, direct_el, auth, art_st, dig_pub = resolve_e4_16_cell(
            coverage_state,
            threshold_ge_50pct_hit=path_a.threshold_ge_50pct_hit,
            path_b_state=path_b.path_b_state,
        )

    result = _seal_artifact(
        FadeR2SentimentResult(
            entry_kind=M09EntryKind.E4_FADE_R2,
            study_version=study_version,
            trade_date=request.trade_date,
            cutoff_at=request.cutoff_at,
            run_id=request.run_id,
            rule_version=request.rule_version,
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_snapshot_version=request.live_snapshot_version,
            mainline_id=mainline_id,
            scope_version=scope_version,
            live_admission_status=adm.admission_status,
            coverage_and_denominator_audit=coverage_audit,
            path_a_extreme_limit_down=path_a,
            path_b_ordinary_big_loss_observation=path_b,
            r2_signal_layer=r2_sig,
            direct_candidate_eligible=direct_el,
            candidate_confirmation_authority=auth,
            artifact_status=art_st,
            digest_publish_eligibility=dig_pub,
            publish_eligibility=dig_pub,
            open_rule_disclosures=E4_DEFAULT_OPEN_DISCLOSURES,
            content_digest="",
            r1_dependency=DEPENDENCY_NONE,
            cycle_risk_gate_dependency=DEPENDENCY_NONE,
            formal_fade_confirmed=False,
            live_exit_applied=False,
            diagnostics=diags,
        )
    )
    return _execute_handover(
        result,
        request_run_id=request.run_id,
        request_cutoff_at=request.cutoff_at,
        persist_to_m12=request.persist_to_m12,
        handover_port=handover_port,
        pure_receipt=handover_receipt,
        pure_exception=handover_exception,
    )


# ---------------------------------------------------------------------------
# C7: Entry E5 (RC-11) Mainline Persistence Statistics (Read-Only)
# ---------------------------------------------------------------------------


def _empty_e5_metrics(
    status: ArtifactStatus, reason: str | None = None
) -> tuple[PersistenceMetricValue, StrengthPersistenceStats, PersistenceMetricValue]:
    rc = (reason,) if reason is not None else ()
    m = PersistenceMetricValue(status=status, days=None, reason_codes=rc)
    return m, StrengthPersistenceStats(m, m), m


def evaluate_mainline_persistence_from_inputs(
    request: MainlinePersistenceRequest,
    inputs: M09E5PureInputs,
    *,
    handover_port: M12M09HandoverPort | None = None,
    handover_receipt: M09HandoverReceipt | None = None,
    handover_exception: str | None = None,
) -> M09RunOutput:
    """Pure deterministic E5 (RC-11) persistence statistics evaluator (zero backwrite)."""

    study_version = derive_study_version(request)
    adm = _evaluate_stage_a_admission(
        request=request,
        expected_entry=M09EntryKind.E5_PERSISTENCE,
        calendar=inputs.calendar,
        live_snapshot=inputs.live_snapshot,
        injected_payload=inputs.injected_payload,
        require_target_scope=True,
        require_non_empty_members=False,
    )
    if adm.p1_failed:
        return _p1_failed_output(M09EntryKind.E5_PERSISTENCE, adm.diagnostics)

    if adm.outcome_status is not ArtifactStatus.COMPLETE:
        m_c, m_s, m_r = _empty_e5_metrics(adm.outcome_status)
        early = _seal_artifact(
            MainlinePersistenceResult(
                entry_kind=M09EntryKind.E5_PERSISTENCE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=(
                    request.live_snapshot_version
                    if not is_forbidden_implicit_version(request.live_snapshot_version)
                    else None
                ),
                mainline_id=request.mainline_id if _is_non_empty_str(request.mainline_id) else None,
                live_admission_status=adm.admission_status,
                calendar_window_start=None,
                calendar_window_end=None,
                open_trading_day_count=0,
                source_e1_pinned_version_refs=(),
                consecutive_analyzed_trading_days=m_c,
                strength_persistence_stats=m_s,
                risk_observation_persistence_stats=m_r,
                missing_trading_dates=(),
                gap_and_discontinuity_audit=(),
                artifact_status=adm.outcome_status,
                digest_publish_eligibility=PublishEligibility.WITHHELD,
                publish_eligibility=PublishEligibility.WITHHELD,
                open_rule_disclosures=E5_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                diagnostics=adm.diagnostics,
            )
        )
        return _execute_handover(
            early,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    mainline_id = request.mainline_id
    diags: list[Diagnostic] = list(adm.diagnostics)

    # Open trading dates in [window_start_date, trade_date] (non-trading days stripped)
    open_dates = tuple(
        sorted(
            {
                d
                for d in adm.open_trading_dates
                if request.window_start_date <= d <= request.trade_date
            }
        )
    )
    if request.trade_date not in open_dates:
        # Calendar says is_open=True on trade_date, so ensure calendar window covers trade_date
        open_dates = tuple(sorted({*open_dates, request.trade_date}))

    def _finish_e5(
        status: ArtifactStatus,
        pub: PublishEligibility,
        m_c: PersistenceMetricValue,
        m_s: StrengthPersistenceStats,
        m_r: PersistenceMetricValue,
        source_refs: Sequence[str] = (),
        missing_dates: Sequence[date] = (),
        gap_entries: Sequence[GapDayAuditEntry] = (),
    ) -> M09RunOutput:
        art = _seal_artifact(
            MainlinePersistenceResult(
                entry_kind=M09EntryKind.E5_PERSISTENCE,
                study_version=study_version,
                trade_date=request.trade_date,
                cutoff_at=request.cutoff_at,
                run_id=request.run_id,
                rule_version=request.rule_version,
                read_semantics=READ_SEMANTICS_PHASE1A,
                live_snapshot_version=request.live_snapshot_version,
                mainline_id=mainline_id,
                live_admission_status=adm.admission_status,
                calendar_window_start=request.window_start_date,
                calendar_window_end=request.trade_date,
                open_trading_day_count=len(open_dates),
                source_e1_pinned_version_refs=_dedup_sort_strs(source_refs),
                consecutive_analyzed_trading_days=m_c,
                strength_persistence_stats=m_s,
                risk_observation_persistence_stats=m_r,
                missing_trading_dates=tuple(sorted(set(missing_dates))),
                gap_and_discontinuity_audit=tuple(
                    sorted(gap_entries, key=lambda g: g.trade_date)
                ),
                artifact_status=status,
                digest_publish_eligibility=pub,
                publish_eligibility=pub,
                open_rule_disclosures=E5_DEFAULT_OPEN_DISCLOSURES,
                content_digest="",
                backwrite_to_cycle_or_fade=False,
                triggers_live_or_fade=False,
                formal_fade_confirmed=False,
                live_exit_applied=False,
                diagnostics=diags,
            )
        )
        return _execute_handover(
            art,
            request_run_id=request.run_id,
            request_cutoff_at=request.cutoff_at,
            persist_to_m12=request.persist_to_m12,
            handover_port=handover_port,
            pure_receipt=handover_receipt,
            pure_exception=handover_exception,
        )

    # Step 1: History read_status routing STRICTLY BEFORE sample counting!
    hist = inputs.history_series
    if hist is None or hist.read_status is ArtifactStatus.FAILED:
        if hist is not None:
            diags.extend(hist.diagnostics)
        diags.append(
            Diagnostic(
                code=M09_UPSTREAM_READ_FAILED,
                field="history_series",
                key=(mainline_id,),
                message="M12 historical E1 series read failed",
            )
        )
        m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.FAILED, M09_UPSTREAM_READ_FAILED)
        return _finish_e5(ArtifactStatus.FAILED, PublishEligibility.WITHHELD, m_c, m_s, m_r)

    diags.extend(hist.diagnostics)

    if hist.read_status is ArtifactStatus.BLOCKED:
        diags.append(
            Diagnostic(
                code=M09_E5_INVALID_WINDOW_OR_REF,
                field="history_series",
                key=(mainline_id,),
                message="M12 historical E1 series read returned BLOCKED (never collapsed to 0-sample NOT_EVALUABLE)",
            )
        )
        m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF)
        return _finish_e5(ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r)

    if hist.read_status is ArtifactStatus.UNKNOWN:
        diags.append(
            Diagnostic(
                code=M09_E5_HISTORY_READ_UNKNOWN,
                field="history_series",
                key=(mainline_id,),
                message="M12 historical E1 series read returned UNKNOWN (never collapsed to 0-sample NOT_EVALUABLE)",
            )
        )
        m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.UNKNOWN, M09_E5_HISTORY_READ_UNKNOWN)
        return _finish_e5(ArtifactStatus.UNKNOWN, PublishEligibility.WITHHELD, m_c, m_s, m_r)

    if hist.read_status is not ArtifactStatus.COMPLETE:
        diags.append(
            Diagnostic(
                code=M09_E5_INVALID_WINDOW_OR_REF,
                field="history_series",
                key=(mainline_id, hist.read_status.value),
                message=f"M12 historical E1 series read_status {hist.read_status.value} not admitted",
            )
        )
        m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF)
        return _finish_e5(ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r)

    # Step 2: Outer & per-slice authoritative binding, window, save & metadata verification
    if (
        hist.mainline_id != mainline_id
        or hist.read_semantics != READ_SEMANTICS_PHASE1A
        or (hist.window_start_date is not None and hist.window_start_date != request.window_start_date)
        or (hist.window_end_date is not None and hist.window_end_date != request.trade_date)
    ):
        diags.append(
            Diagnostic(
                code=M09_E5_INVALID_WINDOW_OR_REF,
                field="history_series",
                key=(mainline_id,),
                message="Historical E1 outer mainline_id, read_semantics, or window bounds mismatch",
            )
        )
        m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF)
        return _finish_e5(ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r)

    slices_by_date: dict[date, HistoricalE1DaySlice] = {}
    for sl in hist.slices:
        if sl.trade_date < request.window_start_date or sl.trade_date > request.trade_date:
            diags.append(
                Diagnostic(
                    code=M09_E5_INVALID_WINDOW_OR_REF,
                    field="history_series.slices",
                    key=(sl.trade_date.isoformat(),),
                    message="Historical slice trade_date outside [window_start_date, trade_date]",
                )
            )
            m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF)
            return _finish_e5(ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r)
        if sl.trade_date in slices_by_date:
            diags.append(
                Diagnostic(
                    code=M09_E5_INVALID_WINDOW_OR_REF,
                    field="history_series.slices",
                    key=(sl.trade_date.isoformat(),),
                    message="Duplicate trade_date in historical E1 slices",
                )
            )
            m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF)
            return _finish_e5(ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r)
        slices_by_date[sl.trade_date] = sl

    # Explicit pinned_e1_refs_by_date exact echo check
    if request.pinned_e1_refs_by_date is not None:
        expected_by_date = dict(request.pinned_e1_refs_by_date)
        for exp_d, exp_ref in expected_by_date.items():
            sl = slices_by_date.get(exp_d)
            if (
                sl is None
                or sl.record_class is HistoryDayRecordClass.GAP_NO_RECORD
                or sl.pinned_version_ref != exp_ref
            ):
                diags.append(
                    Diagnostic(
                        code=M09_E5_INVALID_WINDOW_OR_REF,
                        field="pinned_e1_refs_by_date",
                        key=(exp_d.isoformat(), exp_ref),
                        message=f"Explicit pinned E1 ref mismatch or missing for {exp_d.isoformat()}",
                    )
                )
                m_c, m_s, m_r = _empty_e5_metrics(
                    ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF
                )
                return _finish_e5(
                    ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
                )
        for sl_d, sl in slices_by_date.items():
            if (
                sl.record_class is not HistoryDayRecordClass.GAP_NO_RECORD
                and sl_d not in expected_by_date
            ):
                diags.append(
                    Diagnostic(
                        code=M09_E5_INVALID_WINDOW_OR_REF,
                        field="pinned_e1_refs_by_date",
                        key=(sl_d.isoformat(),),
                        message="Unexpected non-gap historical slice outside explicit pinned_e1_refs_by_date",
                    )
                )
                m_c, m_s, m_r = _empty_e5_metrics(
                    ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF
                )
                return _finish_e5(
                    ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
                )

    # Per-slice authoritative identity, save, cutoff & record_class cross-check
    for sl_d, sl in slices_by_date.items():
        if sl.effective_version_conflict:
            if (sl.mainline_id is not None and sl.mainline_id != mainline_id) or (
                sl.read_semantics is not None and sl.read_semantics != READ_SEMANTICS_PHASE1A
            ):
                diags.append(
                    Diagnostic(
                        code=M09_E5_INVALID_WINDOW_OR_REF,
                        field="history_series.slices",
                        key=(sl_d.isoformat(),),
                        message="Conflicting slice carries wrong mainline_id or read_semantics",
                    )
                )
                m_c, m_s, m_r = _empty_e5_metrics(
                    ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF
                )
                return _finish_e5(
                    ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
                )
            continue

        if sl.record_class is HistoryDayRecordClass.GAP_NO_RECORD:
            continue

        # Non-gap slice checks
        if (
            sl.mainline_id != mainline_id
            or sl.read_semantics != READ_SEMANTICS_PHASE1A
            or sl.save_status is not SaveStatus.SAVED
            or is_forbidden_implicit_version(sl.pinned_version_ref)
        ):
            diags.append(
                Diagnostic(
                    code=M09_E5_INVALID_WINDOW_OR_REF,
                    field="history_series.slices",
                    key=(sl_d.isoformat(),),
                    message="Historical slice failed mainline_id, read_semantics, SAVED, or pinned_version_ref verification",
                )
            )
            m_c, m_s, m_r = _empty_e5_metrics(
                ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF
            )
            return _finish_e5(
                ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
            )

        if not is_valid_aware_datetime(sl.cutoff_at):
            diags.append(
                Diagnostic(
                    code=M09_INVALID_CUTOFF,
                    field="history_series.slices",
                    key=(sl_d.isoformat(),),
                    message="Historical slice cutoff_at must be timezone-aware",
                )
            )
            m_c, m_s, m_r = _empty_e5_metrics(ArtifactStatus.BLOCKED, M09_INVALID_CUTOFF)
            return _finish_e5(
                ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
            )

        assert sl.cutoff_at is not None
        if sl_d == request.trade_date and not check_cutoff_not_after(
            sl.cutoff_at, request.cutoff_at
        ):
            diags.append(
                Diagnostic(
                    code=M09_CUTOFF_ORDER_VIOLATION,
                    field="history_series.slices",
                    key=(sl_d.isoformat(),),
                    message="Same-day E1 slice cutoff_at exceeds request.cutoff_at",
                )
            )
            m_c, m_s, m_r = _empty_e5_metrics(
                ArtifactStatus.BLOCKED, M09_CUTOFF_ORDER_VIOLATION
            )
            return _finish_e5(
                ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
            )

        # Independent metadata vs record_class cross-check
        is_meta_effective = (
            sl.save_status is SaveStatus.SAVED
            and sl.artifact_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
            and sl.publish_eligibility in _PUBLISHABLE_ALLOWED
            and not sl.effective_version_conflict
        )
        if sl.record_class is HistoryDayRecordClass.ELIGIBLE_VALID_E1 and not is_meta_effective:
            diags.append(
                Diagnostic(
                    code=M09_E5_INVALID_WINDOW_OR_REF,
                    field="history_series.slices",
                    key=(sl_d.isoformat(),),
                    message="Slice declared ELIGIBLE_VALID_E1 contradicts non-effective metadata",
                )
            )
            m_c, m_s, m_r = _empty_e5_metrics(
                ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF
            )
            return _finish_e5(
                ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
            )
        if (
            sl.record_class is HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT
            and is_meta_effective
        ):
            diags.append(
                Diagnostic(
                    code=M09_E5_INVALID_WINDOW_OR_REF,
                    field="history_series.slices",
                    key=(sl_d.isoformat(),),
                    message="Slice declared GAP_SAVED_NON_EFFECTIVE_AUDIT contradicts effective metadata",
                )
            )
            m_c, m_s, m_r = _empty_e5_metrics(
                ArtifactStatus.BLOCKED, M09_E5_INVALID_WINDOW_OR_REF
            )
            return _finish_e5(
                ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD, m_c, m_s, m_r
            )

    # Step 3: Version conflict takes STRICT precedence over 0 eligible samples!
    conflict_dates = [
        d
        for d in open_dates
        if d in slices_by_date and slices_by_date[d].effective_version_conflict
    ]
    if conflict_dates:
        diags.append(
            Diagnostic(
                code=M09_E5_EFFECTIVE_VERSION_CONFLICT,
                field="history_series.slices",
                key=tuple(d.isoformat() for d in conflict_dates),
                message="Multiple historical E1 versions conflict without frozen effective selection rule (OPEN-M09-08)",
            )
        )
        m_c, m_s, m_r = _empty_e5_metrics(
            ArtifactStatus.UNKNOWN, M09_E5_EFFECTIVE_VERSION_CONFLICT
        )
        return _finish_e5(
            ArtifactStatus.UNKNOWN, PublishEligibility.WITHHELD, m_c, m_s, m_r
        )

    # Step 4: Classify open trading days (non-trading days automatically excluded)
    source_refs: list[str] = []
    missing_dates: list[date] = []
    gap_entries: list[GapDayAuditEntry] = []
    eligible_by_date: dict[date, HistoricalE1DaySlice] = {}

    for d in open_dates:
        sl = slices_by_date.get(d)
        if sl is None or sl.record_class is HistoryDayRecordClass.GAP_NO_RECORD:
            missing_dates.append(d)
            gap_entries.append(
                GapDayAuditEntry(
                    trade_date=d,
                    record_class=HistoryDayRecordClass.GAP_NO_RECORD,
                )
            )
        elif sl.record_class is HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT:
            missing_dates.append(d)
            gap_entries.append(
                GapDayAuditEntry(
                    trade_date=d,
                    record_class=HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT,
                    saved_pinned_version_ref=sl.pinned_version_ref,
                    saved_artifact_status=sl.artifact_status,
                    saved_publish_eligibility=sl.publish_eligibility,
                )
            )
        else:
            eligible_by_date[d] = sl
            assert sl.pinned_version_ref is not None
            source_refs.append(sl.pinned_version_ref)

    if len(eligible_by_date) == 0:
        diags.append(
            Diagnostic(
                code=M09_E5_ZERO_ELIGIBLE_HISTORY,
                field="source_e1_pinned_version_refs",
                key=(mainline_id,),
                message="Zero eligible historical E1 samples in window (never filled with 0)",
            )
        )
        m_c, m_s, m_r = _empty_e5_metrics(
            ArtifactStatus.NOT_EVALUABLE, M09_E5_ZERO_ELIGIBLE_HISTORY
        )
        return _finish_e5(
            ArtifactStatus.NOT_EVALUABLE,
            PublishEligibility.WITHHELD,
            m_c,
            m_s,
            m_r,
            source_refs=(),
            missing_dates=missing_dates,
            gap_entries=gap_entries,
        )

    # Step 5: Compute physically separated statistics with immediate gap interruption
    has_gaps = len(missing_dates) > 0
    if has_gaps:
        diags.append(
            Diagnostic(
                code=M09_E5_DISCONTINUITY_GAP_DETECTED,
                field="missing_trading_dates",
                key=tuple(d.isoformat() for d in missing_dates),
                message="Discontinuity gap detected on open trading date(s); consecutive streak interrupted without bridging",
            )
        )

    # 5a. Consecutive analyzed trading days (reverse from trade_date, immediate break on ANY gap)
    consec_analyzed = 0
    for d in reversed(open_dates):
        if d in eligible_by_date:
            consec_analyzed += 1
        else:
            break
    analyzed_metric = PersistenceMetricValue(
        status=ArtifactStatus.PARTIAL if has_gaps else ArtifactStatus.COMPLETE,
        days=consec_analyzed,
        reason_codes=(M09_E5_DISCONTINUITY_GAP_DETECTED,) if has_gaps else (),
    )

    # 5b. Strength persistence stats (OPEN-M09-08 unfrozen -> always NOT_EVALUABLE, days=None)
    diags.append(
        Diagnostic(
            code=M09_OPEN_RULE_TBD,
            field="strength_persistence_stats",
            key=(mainline_id,),
            message="Daily strength/weakness formula unfrozen (OPEN-M09-08); strength stats remain NOT_EVALUABLE",
        )
    )
    tbd_strength = PersistenceMetricValue(
        status=ArtifactStatus.NOT_EVALUABLE,
        days=None,
        reason_codes=(M09_OPEN_RULE_TBD,),
    )
    strength_stats = StrengthPersistenceStats(
        consecutive_strong_days=tbd_strength,
        consecutive_weak_days=tbd_strength,
    )

    # 5c. Risk observation persistence stats (only proven facts; None/gap interrupts immediately)
    today_slice = eligible_by_date.get(request.trade_date)
    if today_slice is None:
        # Today itself is a gap day -> streak ending at trade_date interrupted at 0 (PARTIAL)
        risk_metric = PersistenceMetricValue(
            status=ArtifactStatus.PARTIAL,
            days=0,
            reason_codes=(M09_E5_DISCONTINUITY_GAP_DETECTED,),
        )
    elif today_slice.risk_observation_confirmed is None:
        risk_metric = PersistenceMetricValue(
            status=ArtifactStatus.NOT_EVALUABLE,
            days=None,
            reason_codes=(M09_OPEN_RULE_TBD,),
        )
    else:
        consec_risk = 0
        risk_interrupted_by_unproven_or_gap = False
        for d in reversed(open_dates):
            sl = eligible_by_date.get(d)
            if sl is None:
                risk_interrupted_by_unproven_or_gap = True
                break
            if sl.risk_observation_confirmed is True:
                consec_risk += 1
            elif sl.risk_observation_confirmed is False:
                break
            else:
                risk_interrupted_by_unproven_or_gap = True
                break
        risk_reasons: list[str] = []
        if has_gaps:
            risk_reasons.append(M09_E5_DISCONTINUITY_GAP_DETECTED)
        risk_status = (
            ArtifactStatus.PARTIAL
            if (has_gaps or risk_interrupted_by_unproven_or_gap)
            else ArtifactStatus.COMPLETE
        )
        risk_metric = PersistenceMetricValue(
            status=risk_status,
            days=consec_risk,
            reason_codes=_dedup_sort_strs(risk_reasons),
        )

    # Phase 1A: strength formula is TBD (OPEN-M09-08), so with >= 1 eligible sample -> PARTIAL / PUBLISHABLE_WITH_LIMITS
    return _finish_e5(
        ArtifactStatus.PARTIAL,
        PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        analyzed_metric,
        strength_stats,
        risk_metric,
        source_refs=source_refs,
        missing_dates=missing_dates,
        gap_entries=gap_entries,
    )


# ---------------------------------------------------------------------------
# C3 + Public Port Orchestrator (Five Independent Public Entrypoints)
# ---------------------------------------------------------------------------


def _safe_read_calendar(
    fact_port: M01M09FactReadPort,
    *,
    exchange: str,
    trade_date: date,
    window_start_date: date | None,
    purpose: str,
) -> CalendarDayView:
    try:
        return fact_port.read_calendar(
            exchange=exchange,
            trade_date=trade_date,
            window_start_date=window_start_date,
            purpose=purpose,
        )
    except Exception as exc:
        return CalendarDayView(
            read_status=ArtifactStatus.FAILED,
            exchange=exchange,
            trade_date=trade_date,
            is_open=None,
            diagnostics=(
                Diagnostic(
                    code=M09_CALENDAR_READ_FAILED,
                    field="calendar",
                    key=(exchange, trade_date.isoformat()),
                    message=f"M01 read_calendar raised {type(exc).__name__}: {exc}",
                ),
            ),
        )


def _safe_read_live_snapshot(
    asset_port: M12M09AssetReadPort,
    *,
    live_snapshot_version: str,
    trade_date: date,
    purpose: str,
) -> PinnedLiveSnapshotReadResult:
    try:
        return asset_port.read_pinned_live_snapshot(
            live_snapshot_version=live_snapshot_version,
            trade_date=trade_date,
            purpose=purpose,
        )
    except Exception as exc:
        return PinnedLiveSnapshotReadResult(
            read_status=ArtifactStatus.FAILED,
            live_snapshot_version=live_snapshot_version,
            trade_date=trade_date,
            cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A,
            diagnostics=(
                Diagnostic(
                    code=M09_LIVE_SNAPSHOT_READ_FAILED,
                    field="live_snapshot",
                    key=(live_snapshot_version, trade_date.isoformat()),
                    message=f"M12 read_pinned_live_snapshot raised {type(exc).__name__}: {exc}",
                ),
            ),
        )


class M09MainlineCycleEngine(M09PublicEntryPort):
    """M09 five-entry public orchestrator enforcing minimal per-entry upstream ingestion (C3)."""

    def run_single_mainline_cycle(
        self,
        request: SingleMainlineCycleRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput:
        try:
            # C1 pre-check before touching external read ports
            if _validate_request_context(request, M09EntryKind.E1_SINGLE_CYCLE):
                return evaluate_single_mainline_cycle_from_inputs(
                    request, M09E1PureInputs(), handover_port=handover_port
                )
            if request.exchange not in ALLOWED_CALENDAR_EXCHANGES:
                return evaluate_single_mainline_cycle_from_inputs(
                    request, M09E1PureInputs(), handover_port=handover_port
                )

            cal = _safe_read_calendar(
                fact_port,
                exchange=request.exchange,
                trade_date=request.trade_date,
                window_start_date=None,
                purpose=request.purpose,
            )
            if cal.read_status is not ArtifactStatus.COMPLETE or cal.is_open is not True:
                return evaluate_single_mainline_cycle_from_inputs(
                    request, M09E1PureInputs(calendar=cal), handover_port=handover_port
                )

            snap = _safe_read_live_snapshot(
                asset_port,
                live_snapshot_version=request.live_snapshot_version,
                trade_date=request.trade_date,
                purpose=request.purpose,
            )
            adm = _evaluate_stage_a_admission(
                request=request,
                expected_entry=M09EntryKind.E1_SINGLE_CYCLE,
                calendar=cal,
                live_snapshot=snap,
                injected_payload=None,
                require_target_scope=True,
                require_non_empty_members=True,
            )
            if adm.outcome_status is not ArtifactStatus.COMPLETE:
                return evaluate_single_mainline_cycle_from_inputs(
                    request,
                    M09E1PureInputs(calendar=cal, live_snapshot=snap),
                    handover_port=handover_port,
                )

            assert adm.scope_version is not None
            try:
                m01 = fact_port.read_mainline_facts(
                    trade_date=request.trade_date,
                    mainline_id=request.mainline_id,
                    scope_version=adm.scope_version,
                    dedup_member_stock_ids=adm.dedup_members,
                    purpose=request.purpose,
                )
            except Exception as exc:
                m01 = M01MainlineFactsView(
                    read_status=ArtifactStatus.FAILED,
                    trade_date=request.trade_date,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    breadth_status=ArtifactStatus.FAILED,
                    member_count=len(adm.dedup_members),
                    adv_count=None,
                    dec_count=None,
                    flat_count=None,
                    big_loss_count=None,
                    tushare_large_net_yuan=None,
                    f10_source_status=F10_RETIRED_STATUS,
                    df07_limit_status=ArtifactStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code=M09_UPSTREAM_READ_FAILED,
                            field="m01_facts",
                            key=(request.mainline_id,),
                            message=f"M01 read_mainline_facts raised {type(exc).__name__}: {exc}",
                        ),
                    ),
                )

            m02: M02MarketEnvView | None = None
            if request.m02_pinned_version_ref is not None:
                try:
                    m02 = asset_port.read_pinned_m02_market_env(
                        pinned_version_ref=request.m02_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m02 = M02MarketEnvView(
                        read_status=ArtifactStatus.FAILED,
                        pinned_version_ref=request.m02_pinned_version_ref,
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        publish_eligibility=PublishEligibility.WITHHELD,
                        artifact_status=ArtifactStatus.FAILED,
                        trade_date=request.trade_date,
                        cutoff_at=None,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        diagnostics=(
                            Diagnostic(
                                code=M09_UPSTREAM_READ_FAILED,
                                field="m02_pinned_version_ref",
                                key=(request.m02_pinned_version_ref,),
                                message=f"M12 read_pinned_m02_market_env raised {type(exc).__name__}: {exc}",
                            ),
                        ),
                    )

            m03: M03TechnicalEvidenceView | None = None
            if request.m03_pinned_version_ref is not None:
                try:
                    m03 = asset_port.read_pinned_m03_technical(
                        pinned_version_ref=request.m03_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m03 = M03TechnicalEvidenceView(
                        read_status=ArtifactStatus.FAILED,
                        pinned_version_ref=request.m03_pinned_version_ref,
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        publish_eligibility=PublishEligibility.WITHHELD,
                        artifact_status=ArtifactStatus.FAILED,
                        mainline_id=request.mainline_id,
                        scope_version=adm.scope_version,
                        trade_date=request.trade_date,
                        cutoff_at=None,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        diagnostics=(
                            Diagnostic(
                                code=M09_UPSTREAM_READ_FAILED,
                                field="m03_pinned_version_ref",
                                key=(request.m03_pinned_version_ref,),
                                message=f"M12 read_pinned_m03_technical raised {type(exc).__name__}: {exc}",
                            ),
                        ),
                    )

            m10_pre: M10PreRoleFactsView | None = None
            if request.m10_pre_pinned_version_ref is not None:
                try:
                    m10_pre = asset_port.read_pinned_m10_pre_role(
                        pinned_version_ref=request.m10_pre_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m10_pre = M10PreRoleFactsView(
                        read_status=ArtifactStatus.FAILED,
                        pinned_version_ref=request.m10_pre_pinned_version_ref,
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        publish_eligibility=PublishEligibility.WITHHELD,
                        artifact_status=ArtifactStatus.FAILED,
                        source_stage=None,
                        mainline_id=request.mainline_id,
                        scope_version=adm.scope_version,
                        trade_date=request.trade_date,
                        cutoff_at=None,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        diagnostics=(
                            Diagnostic(
                                code=M09_UPSTREAM_READ_FAILED,
                                field="m10_pre_pinned_version_ref",
                                key=(request.m10_pre_pinned_version_ref,),
                                message=f"M12 read_pinned_m10_pre_role raised {type(exc).__name__}: {exc}",
                            ),
                        ),
                    )

            m06: OptionalBeliefAssetView | None = None
            if request.m06_pinned_version_ref is not None:
                try:
                    m06 = asset_port.read_optional_pinned_belief_asset(
                        source_module="M06",
                        pinned_version_ref=request.m06_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m06 = OptionalBeliefAssetView(
                        read_status=ArtifactStatus.FAILED,
                        source_module="M06",
                        pinned_version_ref=request.m06_pinned_version_ref,
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        publish_eligibility=PublishEligibility.WITHHELD,
                        artifact_status=ArtifactStatus.FAILED,
                        mainline_id=request.mainline_id,
                        member_root_ids=(),
                        trade_date=request.trade_date,
                        cutoff_at=None,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        diagnostics=(
                            Diagnostic(
                                code=M09_UPSTREAM_READ_FAILED,
                                field="m06_pinned_version_ref",
                                key=(request.m06_pinned_version_ref,),
                                message=f"M12 read_optional_pinned_belief_asset(M06) raised {type(exc).__name__}: {exc}",
                            ),
                        ),
                    )

            m07: OptionalBeliefAssetView | None = None
            if request.m07_pinned_version_ref is not None:
                try:
                    m07 = asset_port.read_optional_pinned_belief_asset(
                        source_module="M07",
                        pinned_version_ref=request.m07_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m07 = OptionalBeliefAssetView(
                        read_status=ArtifactStatus.FAILED,
                        source_module="M07",
                        pinned_version_ref=request.m07_pinned_version_ref,
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        publish_eligibility=PublishEligibility.WITHHELD,
                        artifact_status=ArtifactStatus.FAILED,
                        mainline_id=request.mainline_id,
                        member_root_ids=(),
                        trade_date=request.trade_date,
                        cutoff_at=None,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        diagnostics=(
                            Diagnostic(
                                code=M09_UPSTREAM_READ_FAILED,
                                field="m07_pinned_version_ref",
                                key=(request.m07_pinned_version_ref,),
                                message=f"M12 read_optional_pinned_belief_asset(M07) raised {type(exc).__name__}: {exc}",
                            ),
                        ),
                    )

            return evaluate_single_mainline_cycle_from_inputs(
                request,
                M09E1PureInputs(
                    calendar=cal,
                    live_snapshot=snap,
                    m01_facts=m01,
                    m02_env=m02,
                    m03_tech=m03,
                    m10_pre=m10_pre,
                    m06_belief=m06,
                    m07_belief=m07,
                ),
                handover_port=handover_port,
            )
        except Exception as exc:
            return _p1_failed_output(
                M09EntryKind.E1_SINGLE_CYCLE,
                (
                    Diagnostic(
                        code=M09_INTERNAL_ENGINE_FAILED,
                        field="engine",
                        message=f"M09 E1 internal exception: {type(exc).__name__}: {exc}",
                    ),
                ),
            )

    def run_cross_mainline_comparison(
        self,
        request: CrossMainlineComparisonRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput:
        try:
            if _validate_request_context(request, M09EntryKind.E2_CROSS_COMPARISON):
                return evaluate_cross_mainline_comparison_from_inputs(
                    request, M09E2PureInputs(), handover_port=handover_port
                )
            if request.exchange not in ALLOWED_CALENDAR_EXCHANGES:
                return evaluate_cross_mainline_comparison_from_inputs(
                    request, M09E2PureInputs(), handover_port=handover_port
                )

            cal = _safe_read_calendar(
                fact_port,
                exchange=request.exchange,
                trade_date=request.trade_date,
                window_start_date=None,
                purpose=request.purpose,
            )
            if cal.read_status is not ArtifactStatus.COMPLETE or cal.is_open is not True:
                return evaluate_cross_mainline_comparison_from_inputs(
                    request, M09E2PureInputs(calendar=cal), handover_port=handover_port
                )

            snap = _safe_read_live_snapshot(
                asset_port,
                live_snapshot_version=request.live_snapshot_version,
                trade_date=request.trade_date,
                purpose=request.purpose,
            )
            adm = _evaluate_stage_a_admission(
                request=request,
                expected_entry=M09EntryKind.E2_CROSS_COMPARISON,
                calendar=cal,
                live_snapshot=snap,
                injected_payload=None,
                require_target_scope=False,
                require_non_empty_members=False,
            )
            if adm.outcome_status is not ArtifactStatus.COMPLETE:
                return evaluate_cross_mainline_comparison_from_inputs(
                    request,
                    M09E2PureInputs(calendar=cal, live_snapshot=snap),
                    handover_port=handover_port,
                )

            e1_reads: list[PinnedE1ReadResult] = []
            for ref in request.pinned_e1_version_refs:
                try:
                    e1_reads.append(
                        asset_port.read_pinned_e1_result(
                            pinned_version_ref=ref, purpose=request.purpose
                        )
                    )
                except Exception as exc:
                    e1_reads.append(
                        PinnedE1ReadResult(
                            read_status=ArtifactStatus.FAILED,
                            save_status=SaveStatus.NOT_ATTEMPTED,
                            pinned_version_ref=ref,
                            result=None,
                            diagnostics=(
                                Diagnostic(
                                    code=M09_UPSTREAM_READ_FAILED,
                                    field="pinned_e1_version_refs",
                                    key=(ref,),
                                    message=f"M12 read_pinned_e1_result raised {type(exc).__name__}: {exc}",
                                ),
                            ),
                        )
                    )

            m02: M02MarketEnvView | None = None
            if request.m02_pinned_version_ref is not None:
                try:
                    m02 = asset_port.read_pinned_m02_market_env(
                        pinned_version_ref=request.m02_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m02 = M02MarketEnvView(
                        read_status=ArtifactStatus.FAILED,
                        pinned_version_ref=request.m02_pinned_version_ref,
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        publish_eligibility=PublishEligibility.WITHHELD,
                        artifact_status=ArtifactStatus.FAILED,
                        trade_date=request.trade_date,
                        cutoff_at=None,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        diagnostics=(
                            Diagnostic(
                                code=M09_UPSTREAM_READ_FAILED,
                                field="m02_pinned_version_ref",
                                key=(request.m02_pinned_version_ref,),
                                message=f"M12 read_pinned_m02_market_env raised {type(exc).__name__}: {exc}",
                            ),
                        ),
                    )

            return evaluate_cross_mainline_comparison_from_inputs(
                request,
                M09E2PureInputs(
                    calendar=cal,
                    live_snapshot=snap,
                    pinned_e1_results=tuple(e1_reads),
                    m02_env=m02,
                ),
                handover_port=handover_port,
            )
        except Exception as exc:
            return _p1_failed_output(
                M09EntryKind.E2_CROSS_COMPARISON,
                (
                    Diagnostic(
                        code=M09_INTERNAL_ENGINE_FAILED,
                        field="engine",
                        message=f"M09 E2 internal exception: {type(exc).__name__}: {exc}",
                    ),
                ),
            )

    def run_fade_r1_structural(
        self,
        request: FadeR1StructuralRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput:
        try:
            if _validate_request_context(request, M09EntryKind.E3_FADE_R1):
                return evaluate_fade_r1_structural_from_inputs(
                    request, M09E3PureInputs(), handover_port=handover_port
                )
            if request.exchange not in ALLOWED_CALENDAR_EXCHANGES:
                return evaluate_fade_r1_structural_from_inputs(
                    request, M09E3PureInputs(), handover_port=handover_port
                )

            cal = _safe_read_calendar(
                fact_port,
                exchange=request.exchange,
                trade_date=request.trade_date,
                window_start_date=None,
                purpose=request.purpose,
            )
            if cal.read_status is not ArtifactStatus.COMPLETE or cal.is_open is not True:
                return evaluate_fade_r1_structural_from_inputs(
                    request, M09E3PureInputs(calendar=cal), handover_port=handover_port
                )

            snap = _safe_read_live_snapshot(
                asset_port,
                live_snapshot_version=request.live_snapshot_version,
                trade_date=request.trade_date,
                purpose=request.purpose,
            )
            adm = _evaluate_stage_a_admission(
                request=request,
                expected_entry=M09EntryKind.E3_FADE_R1,
                calendar=cal,
                live_snapshot=snap,
                injected_payload=None,
                require_target_scope=True,
                require_non_empty_members=True,
            )
            if adm.outcome_status is not ArtifactStatus.COMPLETE:
                return evaluate_fade_r1_structural_from_inputs(
                    request,
                    M09E3PureInputs(calendar=cal, live_snapshot=snap),
                    handover_port=handover_port,
                )

            # Minimal ingestion: ONLY M03 (zero M01 facts, zero M02, zero M10, zero E1, zero R2!)
            m03: M03TechnicalEvidenceView | None = None
            if request.m03_pinned_version_ref is not None:
                try:
                    m03 = asset_port.read_pinned_m03_technical(
                        pinned_version_ref=request.m03_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m03 = M03TechnicalEvidenceView(
                        read_status=ArtifactStatus.FAILED,
                        pinned_version_ref=request.m03_pinned_version_ref,
                        save_status=SaveStatus.NOT_ATTEMPTED,
                        publish_eligibility=PublishEligibility.WITHHELD,
                        artifact_status=ArtifactStatus.FAILED,
                        mainline_id=request.mainline_id,
                        scope_version=adm.scope_version,
                        trade_date=request.trade_date,
                        cutoff_at=None,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        diagnostics=(
                            Diagnostic(
                                code=M09_UPSTREAM_READ_FAILED,
                                field="m03_pinned_version_ref",
                                key=(request.m03_pinned_version_ref,),
                                message=f"M12 read_pinned_m03_technical raised {type(exc).__name__}: {exc}",
                            ),
                        ),
                    )

            return evaluate_fade_r1_structural_from_inputs(
                request,
                M09E3PureInputs(calendar=cal, live_snapshot=snap, m03_tech=m03),
                handover_port=handover_port,
            )
        except Exception as exc:
            return _p1_failed_output(
                M09EntryKind.E3_FADE_R1,
                (
                    Diagnostic(
                        code=M09_INTERNAL_ENGINE_FAILED,
                        field="engine",
                        message=f"M09 E3 internal exception: {type(exc).__name__}: {exc}",
                    ),
                ),
            )

    def run_fade_r2_sentiment(
        self,
        request: FadeR2SentimentRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput:
        try:
            if _validate_request_context(request, M09EntryKind.E4_FADE_R2):
                return evaluate_fade_r2_sentiment_from_inputs(
                    request, M09E4PureInputs(), handover_port=handover_port
                )
            if request.exchange not in ALLOWED_CALENDAR_EXCHANGES:
                return evaluate_fade_r2_sentiment_from_inputs(
                    request, M09E4PureInputs(), handover_port=handover_port
                )

            cal = _safe_read_calendar(
                fact_port,
                exchange=request.exchange,
                trade_date=request.trade_date,
                window_start_date=None,
                purpose=request.purpose,
            )
            if cal.read_status is not ArtifactStatus.COMPLETE or cal.is_open is not True:
                return evaluate_fade_r2_sentiment_from_inputs(
                    request, M09E4PureInputs(calendar=cal), handover_port=handover_port
                )

            snap = _safe_read_live_snapshot(
                asset_port,
                live_snapshot_version=request.live_snapshot_version,
                trade_date=request.trade_date,
                purpose=request.purpose,
            )
            adm = _evaluate_stage_a_admission(
                request=request,
                expected_entry=M09EntryKind.E4_FADE_R2,
                calendar=cal,
                live_snapshot=snap,
                injected_payload=None,
                require_target_scope=True,
                require_non_empty_members=True,
            )
            if adm.outcome_status is not ArtifactStatus.COMPLETE:
                return evaluate_fade_r2_sentiment_from_inputs(
                    request,
                    M09E4PureInputs(calendar=cal, live_snapshot=snap),
                    handover_port=handover_port,
                )

            assert adm.scope_version is not None
            # Path A minimal read: M01 facts (zero M02 dependency)
            try:
                m01 = fact_port.read_mainline_facts(
                    trade_date=request.trade_date,
                    mainline_id=request.mainline_id,
                    scope_version=adm.scope_version,
                    dedup_member_stock_ids=adm.dedup_members,
                    purpose=request.purpose,
                )
            except Exception as exc:
                m01 = M01MainlineFactsView(
                    read_status=ArtifactStatus.FAILED,
                    trade_date=request.trade_date,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    breadth_status=ArtifactStatus.FAILED,
                    member_count=len(adm.dedup_members),
                    adv_count=None,
                    dec_count=None,
                    flat_count=None,
                    big_loss_count=None,
                    tushare_large_net_yuan=None,
                    f10_source_status=F10_RETIRED_STATUS,
                    df07_limit_status=ArtifactStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code=M09_UPSTREAM_READ_FAILED,
                            field="m01_facts",
                            key=(request.mainline_id,),
                            message=f"M01 read_mainline_facts raised {type(exc).__name__}: {exc}",
                        ),
                    ),
                )

            # Path B isolated read: M02 benchmark (exceptions isolated per R2-P1b!)
            m02: M02MarketEnvView | None = None
            m02_failed = False
            m02_err: str | None = None
            if request.m02_pinned_version_ref is not None:
                try:
                    m02 = asset_port.read_pinned_m02_market_env(
                        pinned_version_ref=request.m02_pinned_version_ref,
                        purpose=request.purpose,
                    )
                except Exception as exc:
                    m02_failed = True
                    m02_err = f"{type(exc).__name__}: {exc}"

            return evaluate_fade_r2_sentiment_from_inputs(
                request,
                M09E4PureInputs(
                    calendar=cal,
                    live_snapshot=snap,
                    m01_facts=m01,
                    m02_env=m02,
                    m02_read_failed=m02_failed,
                    m02_read_error_message=m02_err,
                ),
                handover_port=handover_port,
            )
        except Exception as exc:
            return _p1_failed_output(
                M09EntryKind.E4_FADE_R2,
                (
                    Diagnostic(
                        code=M09_INTERNAL_ENGINE_FAILED,
                        field="engine",
                        message=f"M09 E4 internal exception: {type(exc).__name__}: {exc}",
                    ),
                ),
            )

    def run_mainline_persistence(
        self,
        request: MainlinePersistenceRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput:
        try:
            if _validate_request_context(request, M09EntryKind.E5_PERSISTENCE):
                return evaluate_mainline_persistence_from_inputs(
                    request, M09E5PureInputs(), handover_port=handover_port
                )
            if request.exchange not in ALLOWED_CALENDAR_EXCHANGES:
                return evaluate_mainline_persistence_from_inputs(
                    request, M09E5PureInputs(), handover_port=handover_port
                )

            cal = _safe_read_calendar(
                fact_port,
                exchange=request.exchange,
                trade_date=request.trade_date,
                window_start_date=request.window_start_date,
                purpose=request.purpose,
            )
            if cal.read_status is not ArtifactStatus.COMPLETE or cal.is_open is not True:
                return evaluate_mainline_persistence_from_inputs(
                    request, M09E5PureInputs(calendar=cal), handover_port=handover_port
                )

            snap = _safe_read_live_snapshot(
                asset_port,
                live_snapshot_version=request.live_snapshot_version,
                trade_date=request.trade_date,
                purpose=request.purpose,
            )
            adm = _evaluate_stage_a_admission(
                request=request,
                expected_entry=M09EntryKind.E5_PERSISTENCE,
                calendar=cal,
                live_snapshot=snap,
                injected_payload=None,
                require_target_scope=True,
                require_non_empty_members=False,
            )
            if adm.outcome_status is not ArtifactStatus.COMPLETE:
                return evaluate_mainline_persistence_from_inputs(
                    request,
                    M09E5PureInputs(calendar=cal, live_snapshot=snap),
                    handover_port=handover_port,
                )

            try:
                hist = asset_port.read_historical_e1_series(
                    mainline_id=request.mainline_id,
                    window_start_date=request.window_start_date,
                    window_end_date=request.trade_date,
                    pinned_e1_refs_by_date=request.pinned_e1_refs_by_date,
                    purpose=request.purpose,
                )
            except Exception as exc:
                hist = HistoricalE1SeriesReadResult(
                    read_status=ArtifactStatus.FAILED,
                    mainline_id=request.mainline_id,
                    window_start_date=request.window_start_date,
                    window_end_date=request.trade_date,
                    diagnostics=(
                        Diagnostic(
                            code=M09_UPSTREAM_READ_FAILED,
                            field="history_series",
                            key=(request.mainline_id,),
                            message=f"M12 read_historical_e1_series raised {type(exc).__name__}: {exc}",
                        ),
                    ),
                )

            return evaluate_mainline_persistence_from_inputs(
                request,
                M09E5PureInputs(
                    calendar=cal, live_snapshot=snap, history_series=hist
                ),
                handover_port=handover_port,
            )
        except Exception as exc:
            return _p1_failed_output(
                M09EntryKind.E5_PERSISTENCE,
                (
                    Diagnostic(
                        code=M09_INTERNAL_ENGINE_FAILED,
                        field="engine",
                        message=f"M09 E5 internal exception: {type(exc).__name__}: {exc}",
                    ),
                ),
            )


_DEFAULT_ENGINE = M09MainlineCycleEngine()


def run_single_mainline_cycle(
    request: SingleMainlineCycleRequest,
    *,
    fact_port: M01M09FactReadPort,
    asset_port: M12M09AssetReadPort,
    handover_port: M12M09HandoverPort | None = None,
) -> M09RunOutput:
    return _DEFAULT_ENGINE.run_single_mainline_cycle(
        request, fact_port=fact_port, asset_port=asset_port, handover_port=handover_port
    )


def run_cross_mainline_comparison(
    request: CrossMainlineComparisonRequest,
    *,
    fact_port: M01M09FactReadPort,
    asset_port: M12M09AssetReadPort,
    handover_port: M12M09HandoverPort | None = None,
) -> M09RunOutput:
    return _DEFAULT_ENGINE.run_cross_mainline_comparison(
        request, fact_port=fact_port, asset_port=asset_port, handover_port=handover_port
    )


def run_fade_r1_structural(
    request: FadeR1StructuralRequest,
    *,
    fact_port: M01M09FactReadPort,
    asset_port: M12M09AssetReadPort,
    handover_port: M12M09HandoverPort | None = None,
) -> M09RunOutput:
    return _DEFAULT_ENGINE.run_fade_r1_structural(
        request, fact_port=fact_port, asset_port=asset_port, handover_port=handover_port
    )


def run_fade_r2_sentiment(
    request: FadeR2SentimentRequest,
    *,
    fact_port: M01M09FactReadPort,
    asset_port: M12M09AssetReadPort,
    handover_port: M12M09HandoverPort | None = None,
) -> M09RunOutput:
    return _DEFAULT_ENGINE.run_fade_r2_sentiment(
        request, fact_port=fact_port, asset_port=asset_port, handover_port=handover_port
    )


def run_mainline_persistence(
    request: MainlinePersistenceRequest,
    *,
    fact_port: M01M09FactReadPort,
    asset_port: M12M09AssetReadPort,
    handover_port: M12M09HandoverPort | None = None,
) -> M09RunOutput:
    return _DEFAULT_ENGINE.run_mainline_persistence(
        request, fact_port=fact_port, asset_port=asset_port, handover_port=handover_port
    )
