"""Frozen M09 Contract v0.1.1 public contracts (Mainline Cycle State Study, RC-09a / RC-09b / RC-10-R1 / RC-10-R2 / RC-11).

Pure immutable dataclasses, enums, constants, registered OPEN items, canonical
error/diagnostic codes, and explicit pinned-version Protocol boundaries.

Zero SQL, zero database connections, zero modifications to existing modules,
zero fallback/mock/stub logic, zero formal rulings/CMD side effects, and strict
Phase 1A CURRENT_READ enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Mapping, Protocol

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,      # FAILED(6) > BLOCKED(5) > UNKNOWN(4) > NOT_EVALUABLE(3) > PARTIAL(2) > COMPLETE(1)
    PublishEligibility,  # PUBLISHABLE / PUBLISHABLE_WITH_LIMITS / WITHHELD / NOT_PUBLISHED
    SaveStatus,          # SAVED / SAVE_FAILED / NOT_ATTEMPTED
)


# ---------------------------------------------------------------------------
# Version, Schema, Policy & Constant Definitions (Contract §2.3)
# ---------------------------------------------------------------------------

DIGEST_SCHEMA_VERSION = "M09-DIGEST-v1"
RULE_VERSION_DEFAULT = "M09-v0.1"
CONTRACT_VERSION_M09 = "M09-v0.1.1"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
BELIEF_PROXY_USAGE_MODE = "REFERENCE_DISPLAY_ONLY"
EXTERNAL_REFERENCE_MODE = "EXTERNAL_REFERENCE_ONLY"
F10_RETIRED_STATUS = "SOURCE_RETIRED"
DEPENDENCY_NONE = "NONE"

ALLOWED_CALENDAR_EXCHANGES: frozenset[str] = frozenset({"SSE"})
M10_PRE_STAGE_ALLOWED = "RC-08a_PRE_CYCLE"
M10_POST_STAGE_FORBIDDEN = "RC-08b_POST_CYCLE"

FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset(
    {"latest", "current", "newest", "head", "default", "*"}
)

# Forbidden core input tokens per Design §2.1(9), §3.1 & Contract §1.2, §3.1(2)
FORBIDDEN_INPUT_TOKENS: frozenset[str] = frozenset(
    {
        "prior_cycle_state",
        "yesterday_cycle_state",
        "prev_cycle_state",
        "previous_cycle_state",
        "m09_prior_cycle",
        "final_cycle_state",
        "fade_lock",
        "fade_unlock",
        "double_break_lock",
        "auto_revive",
        "cumulative_level",
        "cycle_level",
        "level_upgrade_trigger",
        "level_downgrade_trigger",
        "rc-08b",
        "rc_08b",
        "rc-08b_post_cycle",
        "m10_post_cycle",
        "m10_post_final_role",
        "unconfirmed_nomination_as_live",
        "m05_nomination_as_live",
        "trigger_m06_reeval",
        "trigger_m07_reeval",
        "m06_m07_reeval",
        "re_evaluate_m06",
        "re_evaluate_m07",
        "raw[35]",
        "jiuyan_raw_35",
        "raw_35",
        "final_mainline_alive",
        "llm_alive_override",
        "llm_survival_override",
        "pct_chg_limit_proxy",
        "proxy_minus_9_5_pct",
    }
)


# ---------------------------------------------------------------------------
# Canonical Error & Diagnostic Codes (Contract §3.3 — 46 Frozen Codes)
# ---------------------------------------------------------------------------

M09_INVALID_REQUEST_CONTEXT = "M09_INVALID_REQUEST_CONTEXT"
M09_INVALID_CUTOFF = "M09_INVALID_CUTOFF"
M09_CUTOFF_ORDER_VIOLATION = "M09_CUTOFF_ORDER_VIOLATION"
M09_FORBIDDEN_INPUT_DETECTED = "M09_FORBIDDEN_INPUT_DETECTED"
M09_CALENDAR_READ_FAILED = "M09_CALENDAR_READ_FAILED"
M09_CALENDAR_EXCHANGE_BLOCKED = "M09_CALENDAR_EXCHANGE_BLOCKED"
M09_CALENDAR_UNKNOWN = "M09_CALENDAR_UNKNOWN"
M09_MARKET_CLOSED = "M09_MARKET_CLOSED"
M09_LIVE_SNAPSHOT_READ_FAILED = "M09_LIVE_SNAPSHOT_READ_FAILED"
M09_AP_R7_NOT_LIVE_OR_BLOCKED = "M09_AP_R7_NOT_LIVE_OR_BLOCKED"
M09_ZERO_LIVE_DAY = "M09_ZERO_LIVE_DAY"
M09_EMPTY_VERIFIED_SCOPE = "M09_EMPTY_VERIFIED_SCOPE"
M09_LIVE_OR_SCOPE_UNKNOWN = "M09_LIVE_OR_SCOPE_UNKNOWN"
M09_UPSTREAM_READ_FAILED = "M09_UPSTREAM_READ_FAILED"
M09_UPSTREAM_UNPINNED_OR_MISMATCH = "M09_UPSTREAM_UNPINNED_OR_MISMATCH"
M09_M01_DF07_BLOCKED = "M09_M01_DF07_BLOCKED"
M09_F10_SOURCE_RETIRED = "M09_F10_SOURCE_RETIRED"
M09_THEME_SERIES_UNAVAILABLE = "M09_THEME_SERIES_UNAVAILABLE"
M09_BELIEF_REF_NOT_PROVIDED_OR_UNPUBLISHED = "M09_BELIEF_REF_NOT_PROVIDED_OR_UNPUBLISHED"
M09_BELIEF_REF_REJECTED_BINDING_MISMATCH = "M09_BELIEF_REF_REJECTED_BINDING_MISMATCH"
M09_TRANSITION_COMPARISON_UNAPPROVED = "M09_TRANSITION_COMPARISON_UNAPPROVED"
M09_OPEN_RULE_TBD = "M09_OPEN_RULE_TBD"
M09_E2_EXCLUDED_OLD_SCOPE = "M09_E2_EXCLUDED_OLD_SCOPE"
M09_E2_EXCLUDED_DISALLOWED_PUBLISH = "M09_E2_EXCLUDED_DISALLOWED_PUBLISH"
M09_E2_EXCLUDED_INVALID_COMPARISON_DIM = "M09_E2_EXCLUDED_INVALID_COMPARISON_DIM"
M09_E2_MISSING_LIVE_MAINLINE = "M09_E2_MISSING_LIVE_MAINLINE"
M09_E2_INSUFFICIENT_COMPARABLE_MAINLINES = "M09_E2_INSUFFICIENT_COMPARABLE_MAINLINES"
M09_R1_PIERCE_ONLY_REQUIRES_ANALYST = "M09_R1_PIERCE_ONLY_REQUIRES_ANALYST"
M09_R1_FORM_B_RULE_TBD = "M09_R1_FORM_B_RULE_TBD"
M09_R2_INVALID_COUNT_OR_DENOM = "M09_R2_INVALID_COUNT_OR_DENOM"
M09_R2_BENCHMARK_BASIS_MISMATCH = "M09_R2_BENCHMARK_BASIS_MISMATCH"
M09_R2_COVERAGE_INSUFFICIENT_OR_ZERO_DENOM = "M09_R2_COVERAGE_INSUFFICIENT_OR_ZERO_DENOM"
M09_R2_EXTREME_OBSERVATION_AWAITING_TONY = "M09_R2_EXTREME_OBSERVATION_AWAITING_TONY"
M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN = "M09_R2_ZERO_LIMIT_UP_RATIO_UNKNOWN"
M09_R2_LIMIT_UP_COUNT_UNKNOWN = "M09_R2_LIMIT_UP_COUNT_UNKNOWN"
M09_R2_RELATIVE_BENCHMARK_MISSING = "M09_R2_RELATIVE_BENCHMARK_MISSING"
M09_R2_PATH_B_RULE_TBD = "M09_R2_PATH_B_RULE_TBD"
M09_R2_M02_BENCHMARK_FAILED_PATH_A_PRESERVED = "M09_R2_M02_BENCHMARK_FAILED_PATH_A_PRESERVED"
M09_E5_INVALID_WINDOW_OR_REF = "M09_E5_INVALID_WINDOW_OR_REF"
M09_E5_HISTORY_READ_UNKNOWN = "M09_E5_HISTORY_READ_UNKNOWN"
M09_E5_ZERO_ELIGIBLE_HISTORY = "M09_E5_ZERO_ELIGIBLE_HISTORY"
M09_E5_EFFECTIVE_VERSION_CONFLICT = "M09_E5_EFFECTIVE_VERSION_CONFLICT"
M09_E5_DISCONTINUITY_GAP_DETECTED = "M09_E5_DISCONTINUITY_GAP_DETECTED"
M09_INVARIANT_VIOLATION = "M09_INVARIANT_VIOLATION"
M09_INTERNAL_ENGINE_FAILED = "M09_INTERNAL_ENGINE_FAILED"
M09_M12_SAVE_FAILED = "M09_M12_SAVE_FAILED"
M09_PINNED_VERSION_MISMATCH = "M09_PINNED_VERSION_MISMATCH"
M09_STUDY_VERSION_CONFLICT = "M09_STUDY_VERSION_CONFLICT"


# ---------------------------------------------------------------------------
# Registered OPEN-M09-01..11 (Design v0.1.1 §9.2 & Contract v0.1.1 §7 — verbatim)
# ---------------------------------------------------------------------------

M09_OPEN_ITEMS: tuple[tuple[str, str], ...] = (
    (
        "OPEN-M09-01",
        "OQ-24 multi-axis enums, 6-node sentiment conflict priority, short-window climax criteria (D-10), 4-state trend formulas, and 5-level risk mapping pending Owner decision; fail-closed NOT_EVALUABLE",
    ),
    (
        "OPEN-M09-02",
        "OQ-05 / A-1 / R-c2 R1 structural fade criteria (linked with M03 RC-03.3/03.4) and Form B unilateral crash X%/N thresholds pending calibration & Owner decision; observation-only and fail-closed",
    ),
    (
        "OPEN-M09-03",
        "OQ-05 / A-2 / R-c3 R2 ordinary big-loss Path B composite thresholds, mainline big-loss basis (-5% alignment), and coverage threshold theta_r2_cov pending Owner decision; fail-closed UNKNOWN/observation-only",
    ),
    (
        "OPEN-M09-04",
        "OQ-05 / B-3 / O-07 fade candidate confirmation handover, AP-R11b formal fade human review, and Live exit domain CMD contract pending Owner decision; M09 emits observation/candidate evidence only",
    ),
    (
        "OPEN-M09-05",
        "OQ-03 / OQ-01 single-line style classification/switching rules and E2 cross-mainline primacy composite ranking metric pending Owner decision; style_label/primacy_rank=None and NOT_EVALUABLE",
    ),
    (
        "OPEN-M09-06",
        "OQ-11 / A-3 synchronous failure sufficiency conditions, high-amount members decline role in risk rules, and final M10 RC-08a adapter field alignment pending Owner & M10 decision",
    ),
    (
        "OPEN-M09-07",
        "OQ-19 / A-4 / R-c8 Tushare large-order net flow risk resonance thresholds and M01 B/C supply (DF-07, FLOW.TRADED_AMOUNT, FLOW.RANK, non-SSE calendar) pending Owner & M01 verification; F10 remains SOURCE_RETIRED",
    ),
    (
        "OPEN-M09-08",
        "C-1 / AP-R8b daily strength/weakness label formula, window gap expression, effective historical E1 version selection rule, and optional transition comparison criteria pending Owner & M12 decision; fail-closed NOT_EVALUABLE/UNKNOWN",
    ),
    (
        "OPEN-M09-09",
        "C-3 / DF-06b authoritative mainline price series producer and CURRENT_BASKET vs VENDOR_INDEX boundary pending Owner & upstream contract; fail-closed NOT_EVALUABLE until DF-06b supplied",
    ),
    (
        "OPEN-M09-10",
        "OQ-18 / OQ-26 / R-a3 formal belief-layer quantitative metric, Phase 1B controlled S-leg boundary, Layer C M06/M07 re-evaluation cadence, and Julia 12-04 seed snapshot visibility in M12 RS-05 pending Owner decision",
    ),
    (
        "OPEN-M09-11",
        "Contract protocol side CLOSED in v0.1.1; Phase 1A staging confirmation, unmerged upstream adapter field alignment (M02/M06/M07/M10/M12), and rollout scope tracked with Owner",
    ),
)

E1_DEFAULT_OPEN_DISCLOSURES: tuple[str, ...] = (
    "OPEN-M09-01",
    "OPEN-M09-05",
    "OPEN-M09-06",
    "OPEN-M09-07",
    "OPEN-M09-08",
    "OPEN-M09-09",
    "OPEN-M09-10",
)

E2_DEFAULT_OPEN_DISCLOSURES: tuple[str, ...] = (
    "OPEN-M09-05",
    "OPEN-M09-07",
)

E3_DEFAULT_OPEN_DISCLOSURES: tuple[str, ...] = (
    "OPEN-M09-02",
    "OPEN-M09-04",
    "OPEN-M09-09",
)

E4_DEFAULT_OPEN_DISCLOSURES: tuple[str, ...] = (
    "OPEN-M09-03",
    "OPEN-M09-04",
)

E5_DEFAULT_OPEN_DISCLOSURES: tuple[str, ...] = (
    "OPEN-M09-08",
)


# ---------------------------------------------------------------------------
# Unified Status & Domain Enums (Contract §2.1 — Closed Sets)
# ---------------------------------------------------------------------------


class M09EntryKind(str, Enum):
    E1_SINGLE_CYCLE = "E1_SINGLE_CYCLE"
    E2_CROSS_COMPARISON = "E2_CROSS_COMPARISON"
    E3_FADE_R1 = "E3_FADE_R1"
    E4_FADE_R2 = "E4_FADE_R2"
    E5_PERSISTENCE = "E5_PERSISTENCE"


class LiveAdmissionStatus(str, Enum):
    ADMITTED_LIVE_EXISTING = "ADMITTED_LIVE_EXISTING"
    BLOCKED_NOT_LIVE_OR_UNVERIFIED = "BLOCKED_NOT_LIVE_OR_UNVERIFIED"
    NOT_EVALUABLE_ZERO_LIVE_OR_EMPTY_SCOPE = "NOT_EVALUABLE_ZERO_LIVE_OR_EMPTY_SCOPE"
    NOT_EVALUABLE_MARKET_CLOSED = "NOT_EVALUABLE_MARKET_CLOSED"
    UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE = "UNKNOWN_LIVE_OR_SCOPE_UNVERIFIABLE"
    FAILED_ADMISSION_READ = "FAILED_ADMISSION_READ"


class LeaderAnchorStatus(str, Enum):
    """Strictly separates formal anchor present, legal no-formal-leader, and prior identity UNKNOWN."""

    FORMAL_ANCHOR_PRESENT = "FORMAL_ANCHOR_PRESENT"
    NO_FORMAL_LEADER = "NO_FORMAL_LEADER"
    ANCHOR_UNKNOWN = "ANCHOR_UNKNOWN"


class ZhongjunAnchorSetStatus(str, Enum):
    """Strictly separates non-empty formal zhongjun set, legal empty set, and UNKNOWN (AP-R16)."""

    FORMAL_ANCHORS_PRESENT = "FORMAL_ANCHORS_PRESENT"
    NO_FORMAL_ZHONGJUN = "NO_FORMAL_ZHONGJUN"
    ANCHOR_SET_UNKNOWN = "ANCHOR_SET_UNKNOWN"


class LeaderFourState(str, Enum):
    """AP-R14a / R-c10 approved identity fact; strictly decoupled from sentiment_axis."""

    OLD_LEADER_VALID = "OLD_LEADER_VALID"
    FAILED_WITH_VALID_REPLACEMENT = "FAILED_WITH_VALID_REPLACEMENT"
    FAILED_CONFIRMED_NO_REPLACEMENT = "FAILED_CONFIRMED_NO_REPLACEMENT"
    FAILED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY = (
        "FAILED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY"
    )


class BeliefRefStatus(str, Enum):
    CONSUMED_PINNED = "CONSUMED_PINNED"
    NOT_PROVIDED_OR_UNPUBLISHED = "NOT_PROVIDED_OR_UNPUBLISHED"
    REF_REJECTED_BINDING_MISMATCH = "REF_REJECTED_BINDING_MISMATCH"


class OptionalTransitionStatus(str, Enum):
    """Always NOT_EVALUABLE until OPEN-M09-08 is approved & frozen; never defaults to FLAT."""

    NOT_EVALUABLE = "NOT_EVALUABLE"
    NOT_COMPARABLE = "NOT_COMPARABLE"
    UPGRADE = "UPGRADE"
    FLAT = "FLAT"
    DOWNGRADE = "DOWNGRADE"


class R1FormAStructuralState(str, Enum):
    """D-6 three-layer non-true semantics consuming pinned M03 RC-03.3/03.4 evidence."""

    NO_PIERCE = "NO_PIERCE"                                  # S1
    PIERCE_ONLY_OBSERVING = "PIERCE_ONLY_OBSERVING"          # S2
    EFFECTIVE_BREAK_CONFIRMED = "EFFECTIVE_BREAK_CONFIRMED"  # S3
    SINGLE_ROUND_REFUTED = "SINGLE_ROUND_REFUTED"            # S4
    INVALIDATED_NEW_HIGH = "INVALIDATED_NEW_HIGH"            # S5
    UNKNOWN_NOT_YET_OBSERVED = "UNKNOWN_NOT_YET_OBSERVED"    # S6a
    EVIDENCE_UNKNOWN = "EVIDENCE_UNKNOWN"                    # S6b


class R1FormBObservationState(str, Enum):
    """R-c2 Form B unilateral crash 4-dimension observation tri-state."""

    NO_CRASH_EVIDENCE = "NO_CRASH_EVIDENCE"                  # B1
    OBSERVATION_ACTIVE = "OBSERVATION_ACTIVE"                # B2
    UNKNOWN_OR_TBD = "UNKNOWN_OR_TBD"                        # B3


class R1SignalLayer(str, Enum):
    CANDIDATE_ELIGIBLE_FROM_FORM_A = "CANDIDATE_ELIGIBLE_FROM_FORM_A"
    OBSERVATION_SIGNAL_PIERCE_ONLY = "OBSERVATION_SIGNAL_PIERCE_ONLY"
    OBSERVATION_SIGNAL_FORM_B = "OBSERVATION_SIGNAL_FORM_B"
    NO_FADE_SIGNAL = "NO_FADE_SIGNAL"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class R1NextStepAuthority(str, Enum):
    NONE = "NONE"
    ANALYST_OBSERVATION_AND_CONFIRMATION = "ANALYST_OBSERVATION_AND_CONFIRMATION"
    HANDOVER_R1_CANDIDATE_TO_AP_R11B = "HANDOVER_R1_CANDIDATE_TO_AP_R11B"


class R2CoverageState(str, Enum):
    RELIABLE_COVERAGE = "RELIABLE_COVERAGE"                        # MC1
    UPSTREAM_DF07_BLOCKED = "UPSTREAM_DF07_BLOCKED"                # MC2
    INSUFFICIENT_OR_ZERO_DENOM = "INSUFFICIENT_OR_ZERO_DENOM"      # MC3


class R2PathBState(str, Enum):
    FROZEN_RULE_TRIGGERED = "FROZEN_RULE_TRIGGERED"                                # EB1
    NO_COLLAPSE_EVIDENCE = "NO_COLLAPSE_EVIDENCE"                                  # EB2
    RULE_TBD_OBSERVATION_ONLY = "RULE_TBD_OBSERVATION_ONLY"                        # EB3
    UNKNOWN_ZERO_LIMIT_UP_OR_NO_BENCHMARK = "UNKNOWN_ZERO_LIMIT_UP_OR_NO_BENCHMARK"  # EB4
    BLOCKED_BASIS_OR_COUNT_INVALID = "BLOCKED_BASIS_OR_COUNT_INVALID"
    FAILED_M02_BENCHMARK = "FAILED_M02_BENCHMARK"                                  # R2-P1b


class R2SignalLayer(str, Enum):
    OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY = (
        "OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY"
    )
    CANDIDATE_ELIGIBLE_PATH_B_FROZEN_ONLY = "CANDIDATE_ELIGIBLE_PATH_B_FROZEN_ONLY"
    OBSERVATION_SIGNAL_PATH_B_RULE_TBD = "OBSERVATION_SIGNAL_PATH_B_RULE_TBD"
    NO_FADE_SIGNAL = "NO_FADE_SIGNAL"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class R2ConfirmationAuthority(str, Enum):
    NONE = "NONE"
    OWNER_TONY_REQUIRED = "OWNER_TONY_REQUIRED"
    FROZEN_PATH_B_AUTHORITY = "FROZEN_PATH_B_AUTHORITY"


class HistoryDayRecordClass(str, Enum):
    """E5 historical open-day classification: separates eligible E1 from two non-effective gap classes."""

    ELIGIBLE_VALID_E1 = "ELIGIBLE_VALID_E1"
    GAP_NO_RECORD = "GAP_NO_RECORD"
    GAP_SAVED_NON_EFFECTIVE_AUDIT = "GAP_SAVED_NON_EFFECTIVE_AUDIT"


# ---------------------------------------------------------------------------
# Upstream Read Projection DTOs & Explicit Pinned-Version Protocols (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalendarDayView:
    read_status: ArtifactStatus  # COMPLETE / BLOCKED / UNKNOWN / FAILED
    exchange: str                # Phase 1A only "SSE" authorized; non-SSE returns BLOCKED
    trade_date: date
    is_open: bool | None
    open_trading_dates_window: tuple[date, ...] = ()
    read_semantics: str = READ_SEMANTICS_PHASE1A
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class LiveScopeEntryView:
    mainline_id: str
    is_live_existing: bool
    scope_version: str | None
    member_stock_ids: tuple[str, ...]
    member_root_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class PinnedLiveSnapshotReadResult:
    """M12 RS-05 explicit pinned-version read-only snapshot (never provides latest)."""

    read_status: ArtifactStatus  # COMPLETE / BLOCKED / UNKNOWN / FAILED
    live_snapshot_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    live_entries: tuple[LiveScopeEntryView, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ComparisonDimensionEvidence:
    """Authoritative primacy comparison dimension slot carried by E1 and projected read-only by E2."""

    status: ArtifactStatus
    evidence_ref: str | None
    basis_id: str | None = None
    value_str: str | None = None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class FormalZhongjunAnchorRef:
    """Single effective formal zhongjun anchor projected without collapsing multi-anchor sets."""

    stock_id: str
    perf_ref: str | None = None


@dataclass(frozen=True)
class M01MainlineFactsView:
    """M01 foundational fact projection over a verified deduplicated Scope (CURRENT_READ)."""

    read_status: ArtifactStatus
    trade_date: date
    read_semantics: str
    breadth_status: ArtifactStatus
    member_count: int
    adv_count: int | None
    dec_count: int | None
    flat_count: int | None
    big_loss_count: int | None
    tushare_large_net_yuan: str | None
    f10_source_status: str
    df07_limit_status: ArtifactStatus
    known_limit_denom: int | None = None
    unknown_or_na_limit_count: int | None = None
    limit_up_count: int | None = None
    limit_down_count: int | None = None
    big_loss_known_denom: int | None = None
    big_loss_unknown_or_na_count: int | None = None
    big_loss_threshold_basis_id: str | None = None
    big_loss_denom_basis_id: str | None = None
    turnover_activity_density: ComparisonDimensionEvidence | None = None
    capital_inflow_continuity: ComparisonDimensionEvidence | None = None
    upward_breadth_evidence: ComparisonDimensionEvidence | None = None
    high_amount_members_perf_ref: str | None = None
    broad_member_decline_ref: str | None = None
    relay_and_breadth_deterioration_refs: tuple[str, ...] = ()
    institutional_evidence_refs: tuple[str, ...] = ()
    speculative_evidence_refs: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M02MarketEnvView:
    """M12 saved pinned-version M02 projection."""

    read_status: ArtifactStatus
    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    summary_ref: str | None = None
    market_big_loss_ref: str | None = None
    market_big_loss_count: int | None = None
    market_big_loss_known_denom: int | None = None
    market_big_loss_coverage_ratio: str | None = None
    market_big_loss_threshold_basis_id: str | None = None
    market_big_loss_denom_basis_id: str | None = None
    relative_benchmark_status: ArtifactStatus = ArtifactStatus.NOT_EVALUABLE
    market_belief_context_ref: str | None = None
    external_reference_mode: str = EXTERNAL_REFERENCE_MODE
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M03TechnicalEvidenceView:
    """M12 saved pinned-version M03 & upstream DF-06b mainline series projection."""

    read_status: ArtifactStatus
    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    mainline_id: str | None
    scope_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    df06b_series_available: bool | None = None
    price_series_basis: str | None = None
    rc03_3_4_frozen: bool | None = None
    form_a_state: R1FormAStructuralState | None = None
    form_b_state: R1FormBObservationState | None = None
    form_b_break_depth_obs: str | None = None
    form_b_close_recovery_obs: str | None = None
    form_b_lower_lows_obs: str | None = None
    form_b_volume_and_member_collapse_obs: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M10PreRoleFactsView:
    """M12 saved pinned-version M10 pre-cycle RC-08a projection (RC-08b strictly forbidden)."""

    read_status: ArtifactStatus
    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    source_stage: str | None
    mainline_id: str | None
    scope_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    leader_anchor_status: LeaderAnchorStatus | None = None
    prior_formal_leader_id: str | None = None
    leader_four_state: LeaderFourState | None = None
    formal_zhongjun_anchor_set_status: ZhongjunAnchorSetStatus | None = None
    formal_zhongjun_anchors: tuple[FormalZhongjunAnchorRef, ...] = ()
    formal_zhongjun_set_perf_ref: str | None = None
    challenge_evidence_refs: tuple[str, ...] = ()
    unconfirmed_candidate_stock_ids: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class OptionalBeliefAssetView:
    """M12 published pinned-version M06/M07 optional read-only projection for E1 belief layer."""

    read_status: ArtifactStatus
    source_module: str  # "M06" | "M07"
    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    mainline_id: str | None
    member_root_ids: tuple[str, ...]
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    qualitative_summary_refs: tuple[str, ...] = ()
    belief_proxy_view_ref: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedE1ReadResult:
    """M12 pinned-version E1 read result for E2 / E5 read-only consumption."""

    read_status: ArtifactStatus
    save_status: SaveStatus
    pinned_version_ref: str | None
    result: SingleMainlineCycleResult | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class HistoricalE1DaySlice:
    """E5 per-trading-day historical E1 read-only slice with authoritative echo verification."""

    trade_date: date
    record_class: HistoryDayRecordClass
    mainline_id: str | None
    read_semantics: str | None
    pinned_version_ref: str | None
    save_status: SaveStatus | None
    artifact_status: ArtifactStatus | None
    publish_eligibility: PublishEligibility | None
    cutoff_at: datetime | None
    daily_strength_label: str | None = None
    risk_observation_confirmed: bool | None = None
    effective_version_conflict: bool = False


@dataclass(frozen=True)
class HistoricalE1SeriesReadResult:
    read_status: ArtifactStatus
    mainline_id: str | None
    window_start_date: date | None = None
    window_end_date: date | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    slices: tuple[HistoricalE1DaySlice, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


class M01M09FactReadPort(Protocol):
    """M01 public read-only port (never connects directly to DB, never exposes latest)."""

    def read_calendar(
        self,
        *,
        exchange: str,
        trade_date: date,
        window_start_date: date | None,
        purpose: str,
    ) -> CalendarDayView: ...

    def read_mainline_facts(
        self,
        *,
        trade_date: date,
        mainline_id: str,
        scope_version: str,
        dedup_member_stock_ids: tuple[str, ...],
        purpose: str,
    ) -> M01MainlineFactsView: ...


class M12M09AssetReadPort(Protocol):
    """M12 explicit pinned-version read-only consumption port (never provides latest)."""

    def read_pinned_live_snapshot(
        self,
        *,
        live_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedLiveSnapshotReadResult: ...

    def read_pinned_m02_market_env(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> M02MarketEnvView: ...

    def read_pinned_m03_technical(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> M03TechnicalEvidenceView: ...

    def read_pinned_m10_pre_role(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> M10PreRoleFactsView: ...

    def read_optional_pinned_belief_asset(
        self,
        *,
        source_module: str,
        pinned_version_ref: str,
        purpose: str,
    ) -> OptionalBeliefAssetView: ...

    def read_pinned_e1_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedE1ReadResult: ...

    def read_historical_e1_series(
        self,
        *,
        mainline_id: str,
        window_start_date: date,
        window_end_date: date,
        pinned_e1_refs_by_date: tuple[tuple[date, str], ...] | None,
        purpose: str,
    ) -> HistoricalE1SeriesReadResult: ...


# ---------------------------------------------------------------------------
# Five Independent Request DTOs (Contract §2.3 — Verbatim)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SingleMainlineCycleRequest:
    """E1 (RC-09a) request."""

    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    exchange: str
    mainline_id: str
    live_snapshot_version: str
    m02_pinned_version_ref: str | None
    m03_pinned_version_ref: str | None
    m10_pre_pinned_version_ref: str | None
    m06_pinned_version_ref: str | None = None
    m07_pinned_version_ref: str | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M09EntryKind = M09EntryKind.E1_SINGLE_CYCLE


@dataclass(frozen=True)
class CrossMainlineComparisonRequest:
    """E2 (RC-09b) request."""

    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    exchange: str
    live_snapshot_version: str
    pinned_e1_version_refs: tuple[str, ...]
    m02_pinned_version_ref: str | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M09EntryKind = M09EntryKind.E2_CROSS_COMPARISON


@dataclass(frozen=True)
class FadeR1StructuralRequest:
    """E3 (RC-10-R1) request."""

    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    exchange: str
    mainline_id: str
    live_snapshot_version: str
    m03_pinned_version_ref: str | None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M09EntryKind = M09EntryKind.E3_FADE_R1


@dataclass(frozen=True)
class FadeR2SentimentRequest:
    """E4 (RC-10-R2) request."""

    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    exchange: str
    mainline_id: str
    live_snapshot_version: str
    m02_pinned_version_ref: str | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M09EntryKind = M09EntryKind.E4_FADE_R2


@dataclass(frozen=True)
class MainlinePersistenceRequest:
    """E5 (RC-11) request."""

    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    exchange: str
    mainline_id: str
    live_snapshot_version: str
    window_start_date: date
    pinned_e1_refs_by_date: tuple[tuple[date, str], ...] | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M09EntryKind = M09EntryKind.E5_PERSISTENCE


# ---------------------------------------------------------------------------
# E1 Immutable Output Sub-DTOs & Artifact DTO (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SectionStatusEntry:
    component: str  # "ADMISSION" | "CORE_AXES" | "BELIEF_REFS" | "INVARIANT_GUARD"
    status: ArtifactStatus


@dataclass(frozen=True)
class MarketEnvAxisView:
    status: ArtifactStatus
    m02_pinned_version_ref: str | None
    summary_ref: str | None
    external_reference_mode: str = EXTERNAL_REFERENCE_MODE
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class SingleLineStyleAxisView:
    status: ArtifactStatus
    style_label: str | None
    institutional_evidence_refs: tuple[str, ...] = ()
    speculative_evidence_refs: tuple[str, ...] = ()
    contains_cross_line_ranking: bool = False
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class SentimentAxisView:
    status: ArtifactStatus
    sentiment_node: str | None
    short_window_climax_observation: str | None = None
    decoupled_from_leader_four_state: bool = True
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrendAxisView:
    status: ArtifactStatus
    trend_state: str | None
    price_series_basis: str | None = None
    m03_pinned_version_ref: str | None = None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RiskAxisView:
    status: ArtifactStatus
    risk_level: str | None
    tushare_large_net_yuan: str | None = None
    f10_source_status: str = F10_RETIRED_STATUS
    weighted_score_disabled: bool = True
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class OptionalTransitionComparisonView:
    """Isolated post-core read-only channel; always NOT_EVALUABLE until OPEN-M09-08 frozen."""

    status: OptionalTransitionStatus = OptionalTransitionStatus.NOT_EVALUABLE
    isolated_post_core_channel: bool = True
    used_in_core_calculation: bool = False
    prior_e1_pinned_ref: str | None = None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class SingleMainlineMultiAxisState:
    market_env_axis: MarketEnvAxisView
    single_line_style_axis: SingleLineStyleAxisView
    sentiment_axis: SentimentAxisView
    trend_axis: TrendAxisView
    risk_axis: RiskAxisView
    optional_transition_comparison: OptionalTransitionComparisonView


@dataclass(frozen=True)
class ZhongjunThreeTierEvidence:
    """Three-tier physical separation for zhongjun evidence (v1.2 §10 / AP-R16)."""

    formal_zhongjun_anchor_set_status: ZhongjunAnchorSetStatus
    formal_zhongjun_anchors: tuple[FormalZhongjunAnchorRef, ...]
    formal_zhongjun_set_perf_ref: str | None
    high_amount_members_perf_ref: str | None
    broad_member_decline_ref: str | None
    high_amount_not_zhongjun_identity: bool = True


@dataclass(frozen=True)
class PrimacyComparisonFacts:
    """Three capital-cohesion reference dimensions carried by E1 and projected read-only by E2."""

    turnover_activity_density: ComparisonDimensionEvidence
    capital_inflow_continuity: ComparisonDimensionEvidence
    upward_breadth: ComparisonDimensionEvidence


@dataclass(frozen=True)
class IsolatedUnconfirmedCandidatesRef:
    """M10 RC-08a category-4 unconfirmed candidate isolation zone."""

    candidate_stock_ids: tuple[str, ...] = ()
    not_formal_role_anchor: bool = True


@dataclass(frozen=True)
class SingleMainlineEvidenceLayer:
    member_count: int
    breadth_status: ArtifactStatus
    adv_count: int | None
    dec_count: int | None
    flat_count: int | None
    big_loss_count: int | None
    tushare_large_net_yuan: str | None
    f10_source_status: str
    df07_limit_status: ArtifactStatus
    limit_up_count: int | None
    limit_down_count: int | None
    m03_pinned_version_ref: str | None
    m10_pre_pinned_version_ref: str | None
    prior_formal_leader_id: str | None
    leader_anchor_status: LeaderAnchorStatus
    leader_four_state: LeaderFourState | None
    challenge_evidence_refs: tuple[str, ...]
    zhongjun_three_tier: ZhongjunThreeTierEvidence
    isolated_unconfirmed_candidates: IsolatedUnconfirmedCandidatesRef
    primacy_comparison_facts: PrimacyComparisonFacts


@dataclass(frozen=True)
class SingleMainlineBeliefLayer:
    m06_ref_status: BeliefRefStatus
    m06_pinned_version_ref: str | None
    m06_qualitative_summary_refs: tuple[str, ...]
    m07_ref_status: BeliefRefStatus
    m07_pinned_version_ref: str | None
    m07_belief_proxy_view_ref: str | None
    m02_market_belief_context_ref: str | None
    m07_belief_proxy_usage_mode: str = BELIEF_PROXY_USAGE_MODE
    formal_belief_metric_frozen: bool = False
    m06_m07_re_evaluation_triggered: bool = False


@dataclass(frozen=True)
class SingleMainlineCycleResult:
    """Entry E1 (RC-09a) immutable research artifact."""

    entry_kind: M09EntryKind
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    read_semantics: str
    live_snapshot_version: str | None
    mainline_id: str | None
    scope_version: str | None
    live_admission_status: LiveAdmissionStatus
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    core_dependency_refs: tuple[str, ...]
    multi_axis_state: SingleMainlineMultiAxisState | None
    evidence_layer: SingleMainlineEvidenceLayer | None
    belief_layer: SingleMainlineBeliefLayer | None
    open_rule_disclosures: tuple[str, ...]
    component_statuses: tuple[SectionStatusEntry, ...]
    content_digest: str
    formal_fade_confirmed: bool = False
    live_exit_applied: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---------------------------------------------------------------------------
# E2 Immutable Output DTOs (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ParticipatingMainlineRef:
    mainline_id: str
    scope_version: str
    e1_pinned_version_ref: str
    e1_artifact_status: ArtifactStatus
    e1_publish_eligibility: PublishEligibility


@dataclass(frozen=True)
class ExcludedOrMissingMainlineDisclosure:
    mainline_id: str | None
    e1_pinned_version_ref: str | None
    exclusion_reason_codes: tuple[str, ...]


@dataclass(frozen=True)
class PrimacyComparisonRow:
    mainline_id: str
    e1_pinned_version_ref: str
    turnover_activity_density: ComparisonDimensionEvidence
    capital_inflow_continuity: ComparisonDimensionEvidence
    upward_breadth: ComparisonDimensionEvidence
    primacy_rank: int | None = None


@dataclass(frozen=True)
class StyleComparisonRow:
    mainline_id: str
    e1_pinned_version_ref: str
    style_axis_status: ArtifactStatus
    style_label: str | None
    institutional_evidence_refs: tuple[str, ...] = ()
    speculative_evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class CrossMainlineComparisonResult:
    """Entry E2 (RC-09b) immutable research artifact."""

    entry_kind: M09EntryKind
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    read_semantics: str
    live_snapshot_version: str | None
    live_admission_status: LiveAdmissionStatus
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    participating_mainline_refs: tuple[ParticipatingMainlineRef, ...]
    excluded_or_missing_mainlines: tuple[ExcludedOrMissingMainlineDisclosure, ...]
    primacy_ranking_status: ArtifactStatus
    primacy_comparison_evidence: tuple[PrimacyComparisonRow, ...]
    style_comparison_view: tuple[StyleComparisonRow, ...]
    open_rule_disclosures: tuple[str, ...]
    content_digest: str
    backwrite_to_single_line: bool = False
    formal_fade_confirmed: bool = False
    live_exit_applied: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---------------------------------------------------------------------------
# E3 Immutable Output DTOs (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class R1FormAEvidence:
    status: ArtifactStatus
    structural_state: R1FormAStructuralState | None
    m03_pinned_version_ref: str | None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class R1FormBObservation:
    status: ArtifactStatus
    observation_state: R1FormBObservationState | None
    break_depth_obs: str | None = None
    close_recovery_obs: str | None = None
    lower_lows_obs: str | None = None
    volume_and_member_collapse_obs: str | None = None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class R1FormCPierceOnlyObservation:
    pierce_detected: bool | None
    direct_candidate_eligible: bool = False
    required_next_step: R1NextStepAuthority = R1NextStepAuthority.NONE


@dataclass(frozen=True)
class FadeR1StructuralResult:
    """Entry E3 (RC-10-R1) immutable research artifact."""

    entry_kind: M09EntryKind
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    read_semantics: str
    live_snapshot_version: str | None
    mainline_id: str | None
    scope_version: str | None
    live_admission_status: LiveAdmissionStatus
    price_series_basis: str | None
    form_a_pullback_break_evidence: R1FormAEvidence | None
    form_b_unilateral_crash_observation: R1FormBObservation | None
    form_c_pierce_only_observation: R1FormCPierceOnlyObservation | None
    r1_signal_layer: R1SignalLayer
    direct_candidate_eligible: bool
    required_next_step: R1NextStepAuthority
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    open_rule_disclosures: tuple[str, ...]
    content_digest: str
    r2_dependency: str = DEPENDENCY_NONE
    cycle_risk_gate_dependency: str = DEPENDENCY_NONE
    formal_fade_confirmed: bool = False
    live_exit_applied: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---------------------------------------------------------------------------
# E4 Immutable Output DTOs (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class R2CoverageAudit:
    dedup_member_count: int
    known_limit_denom: int | None
    unknown_or_na_count: int | None
    coverage_ratio: str | None
    coverage_state: R2CoverageState
    m02_benchmark_pinned_ref: str | None = None


@dataclass(frozen=True)
class R2PathAResult:
    status: ArtifactStatus
    limit_down_count: int | None
    known_limit_denom: int | None
    limit_down_ratio: str | None
    threshold_ge_50pct_hit: bool | None
    direct_candidate_eligible: bool = False
    candidate_confirmation_authority: R2ConfirmationAuthority = (
        R2ConfirmationAuthority.NONE
    )
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class R2PathBResult:
    status: ArtifactStatus
    path_b_state: R2PathBState
    mainline_big_loss_count: int | None
    mainline_big_loss_known_denom: int | None
    mainline_big_loss_unknown_or_na_count: int | None
    mainline_big_loss_coverage_ratio: str | None
    mainline_big_loss_ratio: str | None
    mainline_big_loss_threshold_basis_id: str | None
    mainline_big_loss_denom_basis_id: str | None
    mainline_limit_up_count: int | None
    zero_limit_up_fact: bool | None
    loss_to_limit_up_ratio: str | None
    relative_benchmark_status: ArtifactStatus
    benchmark_basis_matched: bool | None
    m02_market_big_loss_ref: str | None = None
    m02_market_big_loss_known_denom: int | None = None
    m02_market_big_loss_coverage_ratio: str | None = None
    m02_market_big_loss_threshold_basis_id: str | None = None
    m02_market_big_loss_denom_basis_id: str | None = None
    relay_and_breadth_deterioration_refs: tuple[str, ...] = ()
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class FadeR2SentimentResult:
    """Entry E4 (RC-10-R2) immutable research artifact."""

    entry_kind: M09EntryKind
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    read_semantics: str
    live_snapshot_version: str | None
    mainline_id: str | None
    scope_version: str | None
    live_admission_status: LiveAdmissionStatus
    coverage_and_denominator_audit: R2CoverageAudit | None
    path_a_extreme_limit_down: R2PathAResult | None
    path_b_ordinary_big_loss_observation: R2PathBResult | None
    r2_signal_layer: R2SignalLayer
    direct_candidate_eligible: bool
    candidate_confirmation_authority: R2ConfirmationAuthority
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    open_rule_disclosures: tuple[str, ...]
    content_digest: str
    r1_dependency: str = DEPENDENCY_NONE
    cycle_risk_gate_dependency: str = DEPENDENCY_NONE
    formal_fade_confirmed: bool = False
    live_exit_applied: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---------------------------------------------------------------------------
# E5 Immutable Output DTOs (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PersistenceMetricValue:
    status: ArtifactStatus
    days: int | None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class StrengthPersistenceStats:
    consecutive_strong_days: PersistenceMetricValue
    consecutive_weak_days: PersistenceMetricValue


@dataclass(frozen=True)
class GapDayAuditEntry:
    trade_date: date
    record_class: HistoryDayRecordClass
    saved_pinned_version_ref: str | None = None
    saved_artifact_status: ArtifactStatus | None = None
    saved_publish_eligibility: PublishEligibility | None = None


@dataclass(frozen=True)
class MainlinePersistenceResult:
    """Entry E5 (RC-11) immutable research artifact."""

    entry_kind: M09EntryKind
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    read_semantics: str
    live_snapshot_version: str | None
    mainline_id: str | None
    live_admission_status: LiveAdmissionStatus
    calendar_window_start: date | None
    calendar_window_end: date | None
    open_trading_day_count: int
    source_e1_pinned_version_refs: tuple[str, ...]
    consecutive_analyzed_trading_days: PersistenceMetricValue
    strength_persistence_stats: StrengthPersistenceStats
    risk_observation_persistence_stats: PersistenceMetricValue
    missing_trading_dates: tuple[date, ...]
    gap_and_discontinuity_audit: tuple[GapDayAuditEntry, ...]
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    open_rule_disclosures: tuple[str, ...]
    content_digest: str
    backwrite_to_cycle_or_fade: bool = False
    triggers_live_or_fade: bool = False
    formal_fade_confirmed: bool = False
    live_exit_applied: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


M09Artifact = (
    SingleMainlineCycleResult
    | CrossMainlineComparisonResult
    | FadeR1StructuralResult
    | FadeR2SentimentResult
    | MainlinePersistenceResult
)


# ---------------------------------------------------------------------------
# M12 Append-Only Handover Port (RW), Run Output & Public Entry Port (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M09HandoverReceipt:
    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    error_code: str | None = None


class M12M09HandoverPort(Protocol):
    """Append-only research asset save port (RW). Never overwrites or writes formal ledgers."""

    def save_m09_artifact(
        self,
        artifact: M09Artifact,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M09HandoverReceipt: ...


@dataclass(frozen=True)
class M09RunOutput:
    entry_kind: M09EntryKind
    artifact: M09Artifact | None
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


class M09PublicEntryPort(Protocol):
    """Five independent M09 public entrypoints (zero cross-entry callbacks)."""

    def run_single_mainline_cycle(
        self,
        request: SingleMainlineCycleRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput: ...

    def run_cross_mainline_comparison(
        self,
        request: CrossMainlineComparisonRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput: ...

    def run_fade_r1_structural(
        self,
        request: FadeR1StructuralRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput: ...

    def run_fade_r2_sentiment(
        self,
        request: FadeR2SentimentRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput: ...

    def run_mainline_persistence(
        self,
        request: MainlinePersistenceRequest,
        *,
        fact_port: M01M09FactReadPort,
        asset_port: M12M09AssetReadPort,
        handover_port: M12M09HandoverPort | None = None,
    ) -> M09RunOutput: ...


# ---------------------------------------------------------------------------
# Pure-Function Input Bundles (Zero-Mock Offline Deterministic Evaluation)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M09E1PureInputs:
    calendar: CalendarDayView | None = None
    live_snapshot: PinnedLiveSnapshotReadResult | None = None
    m01_facts: M01MainlineFactsView | None = None
    m02_env: M02MarketEnvView | None = None
    m03_tech: M03TechnicalEvidenceView | None = None
    m10_pre: M10PreRoleFactsView | None = None
    m06_belief: OptionalBeliefAssetView | None = None
    m07_belief: OptionalBeliefAssetView | None = None
    injected_payload: Mapping[str, object] | None = None


@dataclass(frozen=True)
class M09E2PureInputs:
    calendar: CalendarDayView | None = None
    live_snapshot: PinnedLiveSnapshotReadResult | None = None
    pinned_e1_results: tuple[PinnedE1ReadResult, ...] = ()
    m02_env: M02MarketEnvView | None = None
    injected_payload: Mapping[str, object] | None = None


@dataclass(frozen=True)
class M09E3PureInputs:
    calendar: CalendarDayView | None = None
    live_snapshot: PinnedLiveSnapshotReadResult | None = None
    m03_tech: M03TechnicalEvidenceView | None = None
    injected_payload: Mapping[str, object] | None = None


@dataclass(frozen=True)
class M09E4PureInputs:
    calendar: CalendarDayView | None = None
    live_snapshot: PinnedLiveSnapshotReadResult | None = None
    m01_facts: M01MainlineFactsView | None = None
    m02_env: M02MarketEnvView | None = None
    m02_read_failed: bool = False
    m02_read_error_message: str | None = None
    injected_payload: Mapping[str, object] | None = None


@dataclass(frozen=True)
class M09E5PureInputs:
    calendar: CalendarDayView | None = None
    live_snapshot: PinnedLiveSnapshotReadResult | None = None
    history_series: HistoricalE1SeriesReadResult | None = None
    injected_payload: Mapping[str, object] | None = None
