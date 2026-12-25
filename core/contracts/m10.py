"""Frozen M10 Contract v0.1.1 public contracts (Leader & Zhongjun Research, RC-08a / RC-08b).

Pure immutable dataclasses, closed enums, constants, registered OPEN items,
and explicit pinned-version Protocol boundaries.

Zero SQL, zero database connections, zero implicit ``latest`` queries,
zero modifications to M01-M05, zero fallback/mock/stub logic,
and strict Phase 1A CURRENT_READ enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Protocol

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,      # Unified 6-state total order: FAILED > BLOCKED > UNKNOWN > NOT_EVALUABLE > PARTIAL > COMPLETE
    PublishEligibility,  # PUBLISHABLE / PUBLISHABLE_WITH_LIMITS / WITHHELD / NOT_PUBLISHED
    SaveStatus,          # SAVED / SAVE_FAILED / NOT_ATTEMPTED
)

# ---------------------------------------------------------------------------
# Version, Schema, Boundary & Registered OPEN Constants (Contract §2.1 & §7)
# ---------------------------------------------------------------------------

DIGEST_SCHEMA_VERSION = "M10-DIGEST-v1"
RULE_VERSION_DEFAULT = "M10-v0.1"
CONTRACT_VERSION_M10 = "M10-v0.1.1"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
PRIOR_ANCHOR_BASIS_T_MINUS_1 = "T_MINUS_1_PRIOR_ANCHOR"
BROAD_MEMBER_DECLINE_OWNER = "M01/M09"
F10_SOURCE_RETIRED_STATUS = "SOURCE_RETIRED"
SSE_AUTHORIZED_EXCHANGE = "SSE"
M09_SINGLE_CYCLE_ENTRY_KIND = "E1_SINGLE_CYCLE"

# Canonical OPEN disclosure tags (aligned with Contract §4.2 Golden Vectors)
OPEN_DISCLOSURE_M10_01 = "OPEN-M10-01:LEADER_FOUR_STATE_DETAIL_TBD"
OPEN_DISCLOSURE_M10_02 = "OPEN-M10-02:PEAK_LOOKBACK_WINDOW_TBD"
OPEN_DISCLOSURE_M10_03 = "OPEN-M10-03:ZHONGJUN_CRITERIA_TBD"
OPEN_DISCLOSURE_M10_04 = "OPEN-M10-04:SEVERE_BREAKDOWN_STANDARD_TBD"

# Forbidden implicit version tokens (Contract §3.1 P1)
FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset(
    {"latest", "current", "newest", "head", "default", "*"}
)

# Forbidden formal role record sources (Contract §2.2 & §3.2)
FORBIDDEN_ROLE_RECORD_SOURCES: frozenset[str] = frozenset(
    {
        "LEGACY_CSV",
        "UNCONFIRMED_NOMINATED",
        "CSV",
        "LEGACY_REPORT",
        "OLD_REPORT",
        "NOMINATED",
        "M4E_SCORE",
        "JIUYAN_RAW35",
    }
)

# Forbidden input markers scanned by C1 (Contract §3.1 P1 & Design §3.2 C1)
FORBIDDEN_COMMON_INPUT_MARKERS: tuple[str, ...] = (
    "legacy_csv",
    "csv_anchor",
    "history_csv",
    "nominated_auto_confirm",
    "promote_nominated",
    "auto_promote_nominated",
    "m4e_score",
    "m4e_weight",
    "m4e_62",
    "jiuyan_raw35",
    "raw[35]",
    "raw_35",
    "theme_leader_candidate",
    "write_cmd",
    "execute_cmd",
    "formal_cmd",
    "write_ledger",
    "trading_advice",
    "place_order",
    "buy_signal",
    "sell_signal",
    "challengers_pre",
    "auto_replace_leader",
)

FORBIDDEN_E1_ONLY_INPUT_MARKERS: tuple[str, ...] = (
    "m09_cycle",
    "m09_e1",
    "rc_09",
    "rc09",
    "rc_08b",
    "rc08b",
    "post_cycle_role_study",
    "e2_post_cycle",
)

# Canonical error and diagnostic codes (Contract §3.3)
M10_INVALID_REQUEST_CONTEXT = "M10_INVALID_REQUEST_CONTEXT"
M10_INVALID_CUTOFF = "M10_INVALID_CUTOFF"
M10_CUTOFF_ORDER_VIOLATION = "M10_CUTOFF_ORDER_VIOLATION"
M10_FORBIDDEN_INPUT_DETECTED = "M10_FORBIDDEN_INPUT_DETECTED"
M10_CALENDAR_READ_FAILED = "M10_CALENDAR_READ_FAILED"
M10_CALENDAR_EXCHANGE_BLOCKED = "M10_CALENDAR_EXCHANGE_BLOCKED"
M10_CALENDAR_UNKNOWN = "M10_CALENDAR_UNKNOWN"
M10_MARKET_CLOSED = "M10_MARKET_CLOSED"
M10_LIVE_SNAPSHOT_READ_FAILED = "M10_LIVE_SNAPSHOT_READ_FAILED"
M10_AP_R7_NOT_LIVE_OR_BLOCKED = "M10_AP_R7_NOT_LIVE_OR_BLOCKED"
M10_ZERO_LIVE_DAY = "M10_ZERO_LIVE_DAY"
M10_EMPTY_VERIFIED_SCOPE = "M10_EMPTY_VERIFIED_SCOPE"
M10_LIVE_OR_SCOPE_UNKNOWN = "M10_LIVE_OR_SCOPE_UNKNOWN"
M10_PRIOR_ROLE_READ_FAILED = "M10_PRIOR_ROLE_READ_FAILED"
M10_PRIOR_ROLE_BOUNDARY_VIOLATION = "M10_PRIOR_ROLE_BOUNDARY_VIOLATION"
M10_AP_R13_DUPLICATE_LEADER_CONFLICT = "M10_AP_R13_DUPLICATE_LEADER_CONFLICT"
M10_UNAPPLIED_CONFIRMATION_EXCLUDED = "M10_UNAPPLIED_CONFIRMATION_EXCLUDED"
M10_ANCHOR_OUTSIDE_CURRENT_SCOPE = "M10_ANCHOR_OUTSIDE_CURRENT_SCOPE"
M10_PRIOR_IDENTITY_UNKNOWN = "M10_PRIOR_IDENTITY_UNKNOWN"
M10_M01_FACT_READ_FAILED = "M10_M01_FACT_READ_FAILED"
M10_M01_ECHO_MISMATCH_BLOCKED = "M10_M01_ECHO_MISMATCH_BLOCKED"
M10_M01_ROWS_MISSING_UNKNOWN = "M10_M01_ROWS_MISSING_UNKNOWN"
M10_M01_DF07_BLOCKED = "M10_M01_DF07_BLOCKED"
M10_F10_SOURCE_RETIRED = "M10_F10_SOURCE_RETIRED"
M10_M03_READ_FAILED = "M10_M03_READ_FAILED"
M10_M03_NON_SSE_BLOCKED = "M10_M03_NON_SSE_BLOCKED"
M10_M03_BINDING_OR_UNPINNED_BLOCKED = "M10_M03_BINDING_OR_UNPINNED_BLOCKED"
M10_PEAK_WINDOW_RULE_TBD = "M10_PEAK_WINDOW_RULE_TBD"
M10_CANDIDATE_CHANNEL_DEGRADED = "M10_CANDIDATE_CHANNEL_DEGRADED"
M10_E2_UPSTREAM_READ_FAILED = "M10_E2_UPSTREAM_READ_FAILED"
M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH = "M10_E2_UPSTREAM_UNPINNED_OR_MISMATCH"
M10_E2_CAUSAL_VERSION_CHAIN_MISMATCH = "M10_E2_CAUSAL_VERSION_CHAIN_MISMATCH"
M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED = "M10_E2_UPSTREAM_BLOCKED_OR_DISALLOWED"
M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS = (
    "M10_E2_UPSTREAM_UNKNOWN_R_C7_BLOCKED_PROPOSALS"
)
M10_E2_UPSTREAM_NOT_EVALUABLE = "M10_E2_UPSTREAM_NOT_EVALUABLE"
M10_STUDY_RULE_TBD = "M10_STUDY_RULE_TBD"
M10_INVARIANT_VIOLATION = "M10_INVARIANT_VIOLATION"
M10_INTERNAL_ENGINE_FAILED = "M10_INTERNAL_ENGINE_FAILED"
M10_M12_SAVE_FAILED = "M10_M12_SAVE_FAILED"
M10_PINNED_VERSION_MISMATCH = "M10_PINNED_VERSION_MISMATCH"
M10_STUDY_VERSION_CONFLICT = "M10_STUDY_VERSION_CONFLICT"

# Registered OPEN-M10-01 .. OPEN-M10-10 verbatim from Contract v0.1.1 §7 (zero self-arbitration)
M10_OPEN_ITEMS: tuple[tuple[str, str, str], ...] = (
    (
        "OPEN-M10-01",
        "OPEN",
        "OQ-11 / B-5 / A-3 leader four-state detailed raw evidence, style differences (hot-money vs institutional), and replacement ranking criteria pending Owner arbitration; fail-closed NOT_EVALUABLE_RULE_TBD (M10_STUDY_RULE_TBD)",
    ),
    (
        "OPEN-M10-02",
        "OPEN",
        "OQ-11 / AP-R14b(a) height surpass peak lookback window and halt interruption streak rule pending Owner arbitration; fail-closed NOT_EVALUABLE (M10_PEAK_WINDOW_RULE_TBD) when prior leader exists (or BLOCKED while DF-07 blocked)",
    ),
    (
        "OPEN-M10-03",
        "OPEN",
        "OQ-11 / AP-R16(c) institutional zhongjun trend/fund/leadership criteria and high-amount collective decline status pending Owner arbitration; fail-closed NOT_EVALUABLE_RULE_TBD (M10_STUDY_RULE_TBD)",
    ),
    (
        "OPEN-M10-04",
        "OPEN",
        "AP-R16(a)(b) / R-c4 severe breakdown technical standard source-of-truth verification pending Owner arbitration (scoring-gate C53 MUST NOT substitute for severe breakdown standard); fail-closed NOT_EVALUABLE (M10_STUDY_RULE_TBD)",
    ),
    (
        "OPEN-M10-05",
        "OPEN",
        "OQ-22 / B-9 / AP-R15(c) legacy nomination/challenger pre-cycle scoping boundary and T-1 pool completeness independence pending Owner arbitration; E1 strictly objective facts only",
    ),
    (
        "OPEN-M10-06",
        "OPEN",
        "A-3 / OQ-11 synchronous invalidation sufficient conditions, RC-08a <-> M09 typed interface final names, and M09 E1 consumed_rc08a_pinned_version_ref adapter field alignment pending Owner and M09/M10 alignment",
    ),
    (
        "OPEN-M10-07",
        "OPEN",
        "M03 non-SSE equity technical evidence supply (.SZ/.BJ) and M01 DF-07/DF-08 certified opening pending Owner arbitration; fail-closed BLOCKED with localized isolation",
    ),
    (
        "OPEN-M10-08",
        "OPEN",
        "OQ-09 / OQ-21 / OQ-27 / R-a3 M12 RS-05 formal role snapshot contract, 12-04 frozen seed snapshot verification, and AP-R6 review queue / independent CMD handover contract pending M12/CMD/Owner arbitration",
    ),
    (
        "OPEN-M10-09",
        "PARTIAL_CLOSED",
        "cutoff_at UTC causal non-decreasing partial order CLOSED in Contract §3.1; optional RC-08b AI semantic S-leg (AP-R47 / OQ-26) physically isolated and disabled in Phase 1A (s_leg_invoked=False)",
    ),
    (
        "OPEN-M10-10",
        "PARTIAL_CLOSED",
        "Contract v0.1.1 protocol/DTO/error codes/M10-DIGEST-v1/GV-1/GV-2 CLOSED; Phase 1A staging confirmation and cross-module M09/M12 adapter field alignment remain tracked",
    ),
)


# ---------------------------------------------------------------------------
# Closed Domain Enums (Contract §2.1)
# ---------------------------------------------------------------------------


class M10EntryKind(str, Enum):
    E1_PRE_CYCLE_ROLE_FACTS = "E1_PRE_CYCLE_ROLE_FACTS"    # RC-08a
    E2_POST_CYCLE_ROLE_STUDY = "E2_POST_CYCLE_ROLE_STUDY"  # RC-08b


class FormalRoleType(str, Enum):
    FORMAL_LEADER = "FORMAL_LEADER"
    FORMAL_ZHONGJUN = "FORMAL_ZHONGJUN"


class PriorRoleAnchorState(str, Enum):
    """Single-role prior formal anchor 3-state (leader & zhongjun independently determined)."""

    FORMAL_ANCHOR_PRESENT = "FORMAL_ANCHOR_PRESENT"
    LEGALLY_NO_FORMAL_ANCHOR = "LEGALLY_NO_FORMAL_ANCHOR"
    IDENTITY_UNKNOWN = "IDENTITY_UNKNOWN"


class PriorAnchorAggregateState(str, Enum):
    """E1 artifact-level quality aggregation only; NEVER replaces single-role anchor state in E2."""

    PA1_PRESENT = "PA1_PRESENT"
    PA2_LEGALLY_NO_ANCHOR = "PA2_LEGALLY_NO_ANCHOR"
    PA3_IDENTITY_UNKNOWN = "PA3_IDENTITY_UNKNOWN"
    PA4_CONFLICT_OR_BLOCKED = "PA4_CONFLICT_OR_BLOCKED"


class FactSectionState(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    NOT_APPLICABLE = "NOT_APPLICABLE"  # Neutral only on LEGALLY_NO_FORMAL_ANCHOR; NEVER on IDENTITY_UNKNOWN


class CandidateChannelStatus(str, Enum):
    """Channel B (Category 4 isolated unconfirmed candidates) quality; verified 0 items is COMPLETE."""

    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"


class FormalAuthorityLevel(str, Enum):
    NONE = "NONE"


class M09CycleDependency(str, Enum):
    NONE = "NONE"                              # E1 (RC-08a) invariant
    PINNED_E1_READ_ONLY = "PINNED_E1_READ_ONLY"  # E2 (RC-08b) invariant


class LeaderFourState(str, Enum):
    """Leader research judgment states (Owner R-c10; decoupled from M09 sentiment axis)."""

    PRIOR_LEADER_STILL_VALID = "PRIOR_LEADER_STILL_VALID"                                          # S1
    INVALIDATED_WITH_VALID_REPLACEMENT = "INVALIDATED_WITH_VALID_REPLACEMENT"                      # S2
    INVALIDATED_CONFIRMED_NO_REPLACEMENT = "INVALIDATED_CONFIRMED_NO_REPLACEMENT"                  # S3
    INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY = (
        "INVALIDATED_REPLACEMENT_UNKNOWN_OR_CANDIDATE_ONLY"                                        # S4
    )
    NO_PRIOR_LEADER_LEGALLY = "NO_PRIOR_LEADER_LEGALLY"
    PRIOR_IDENTITY_UNKNOWN = "PRIOR_IDENTITY_UNKNOWN"
    NOT_EVALUABLE_RULE_TBD = "NOT_EVALUABLE_RULE_TBD"


class ZhongjunContinuityState(str, Enum):
    """Zhongjun continuity research states (AP-R16 cross-day inheritance & dual-role independence)."""

    PRIOR_ZHONGJUN_STILL_VALID = "PRIOR_ZHONGJUN_STILL_VALID"
    PRIOR_ZHONGJUN_WEAKENED_STILL_VALID = "PRIOR_ZHONGJUN_WEAKENED_STILL_VALID"
    CHANGE_OR_REVOCATION_PROPOSED = "CHANGE_OR_REVOCATION_PROPOSED"
    NO_PRIOR_ZHONGJUN_LEGALLY = "NO_PRIOR_ZHONGJUN_LEGALLY"
    PRIOR_IDENTITY_UNKNOWN = "PRIOR_IDENTITY_UNKNOWN"
    NOT_EVALUABLE_RULE_TBD = "NOT_EVALUABLE_RULE_TBD"


class RoleCandidateProposalKind(str, Enum):
    """Five E2 research candidate proposal kinds (all require AP-R6 authorization)."""

    FIRST_TIME_LEADER_CANDIDATE = "FIRST_TIME_LEADER_CANDIDATE"
    POSITION_CHALLENGER_CANDIDATE = "POSITION_CHALLENGER_CANDIDATE"
    LEADER_REPLACEMENT_PROPOSAL = "LEADER_REPLACEMENT_PROPOSAL"
    ZHONGJUN_CANDIDATE_PROPOSAL = "ZHONGJUN_CANDIDATE_PROPOSAL"
    ROLE_REVOCATION_REVIEW_PROPOSAL = "ROLE_REVOCATION_REVIEW_PROPOSAL"


class M10StageId(str, Enum):
    """Externally observable stage diagnostic keys."""

    REQUEST_GUARD = "REQUEST_GUARD"
    ADMISSION_AND_BINDING = "ADMISSION_AND_BINDING"
    ROLE_FACT_INGEST = "ROLE_FACT_INGEST"
    PRE_CYCLE_ASSEMBLE = "PRE_CYCLE_ASSEMBLE"
    POST_CYCLE_STUDY = "POST_CYCLE_STUDY"
    INVARIANT_AND_HANDOVER = "INVARIANT_AND_HANDOVER"


# ---------------------------------------------------------------------------
# Upstream Read-Only Projection DTOs & Port Protocols (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CalendarDayView:
    read_status: ArtifactStatus          # COMPLETE / BLOCKED / UNKNOWN / FAILED
    exchange: str                        # Phase 1A only "SSE" authorized
    trade_date: date
    is_open: bool | None
    prev_trade_date: date | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M01StockFactView:
    """Read-only M01 T-day stock fact projection (CURRENT_READ)."""

    stock_id: str
    m01_fact_status: ArtifactStatus      # COMPLETE / PARTIAL / BLOCKED / UNKNOWN / FAILED
    close_price: str | None
    pct_chg: str | None
    amount_yuan: str | None
    turnover_rate_pct: str | None
    turnover_rate_f_pct: str | None
    volume_ratio: str | None
    tushare_large_net_yuan: str | None
    f10_source_status: str               # Phase 1A always "SOURCE_RETIRED"
    df07_limit_status: ArtifactStatus    # Day-1 real state BLOCKED
    is_limit_up: bool | None = None
    is_limit_down: bool | None = None
    streak_count: int | None = None
    prior_round_peak_streak: int | None = None
    peak_window_rule_ref: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M01ScopeRoleFactsReadResult:
    """Read-only M01 projection for explicit requested stock_ids (echo-guarded)."""

    read_status: ArtifactStatus          # COMPLETE / PARTIAL / BLOCKED / UNKNOWN / FAILED
    trade_date: date | None
    read_semantics: str
    stock_facts: tuple[M01StockFactView, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class LiveScopeEntryView:
    mainline_id: str
    is_live_existing: bool
    scope_version: str | None
    member_stock_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class PinnedLiveSnapshotReadResult:
    """M12 RS-05 explicit pinned-version Live/Scope snapshot (no implicit latest)."""

    read_status: ArtifactStatus          # COMPLETE / PARTIAL (IF-02) / BLOCKED / UNKNOWN / FAILED
    live_snapshot_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    live_entries: tuple[LiveScopeEntryView, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    coverage_items: tuple[Any, ...] = ()


@dataclass(frozen=True)
class FormalRoleRecordView:
    """M12 RS-05 formal role record separating effective_from and cmd_applied_at."""

    role_record_id: str
    mainline_id: str
    role_type: FormalRoleType
    stock_id: str
    effective_from: date
    cmd_applied_at: datetime | None
    is_cmd_effective: bool | None        # Required authoritative flag (no default)
    record_source: str


@dataclass(frozen=True)
class UnconfirmedRoleCandidateView:
    """M12 RS-05 Category 4 unconfirmed role candidate (physically isolated from Category 1)."""

    candidate_id: str
    mainline_id: str
    target_role_type: FormalRoleType
    stock_id: str
    nominated_on_date: date
    effective_from: date | None
    is_confirmed: bool | None            # Required authoritative flag (no default); must be False
    source_ref: str


@dataclass(frozen=True)
class PinnedPriorRoleSnapshotReadResult:
    """M12 RS-05 explicit pinned T-1 prior role snapshot (isolated from T-day CMD changes)."""

    read_status: ArtifactStatus                         # COMPLETE / PARTIAL (IF-02) / BLOCKED / UNKNOWN / FAILED
    role_snapshot_version: str | None
    mainline_id: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    snapshot_as_of_basis: str | None                    # Must be "T_MINUS_1_PRIOR_ANCHOR"
    contains_same_day_t_cmd_changes: bool | None        # Required authoritative flag; must be False
    leader_anchor_state: PriorRoleAnchorState | None
    prior_formal_leaders: tuple[FormalRoleRecordView, ...] = ()
    zhongjun_anchor_state: PriorRoleAnchorState | None = None
    prior_formal_zhongjuns: tuple[FormalRoleRecordView, ...] = ()
    candidate_channel_status: CandidateChannelStatus | None = None
    unconfirmed_candidates: tuple[UnconfirmedRoleCandidateView, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    coverage_items: tuple[Any, ...] = ()


@dataclass(frozen=True)
class M03StockTechnicalView:
    """M12 pinned M03 stock technical evidence projection (SSE-only OPEN #9 Option A)."""

    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    stock_id: str
    exchange: str
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    rc03_1_status: ArtifactStatus
    rc03_2_status: ArtifactStatus
    rc5_below_ma10: bool | None
    deferred_rc03_3_4_status: ArtifactStatus
    blocked_source_permission: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM03ReadResult:
    read_status: ArtifactStatus          # COMPLETE / BLOCKED / FAILED
    result: M03StockTechnicalView | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M09SingleCycleView:
    """M12 pinned M09 single-mainline E1 (RC-09a) projection."""

    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    entry_kind: str                      # Must be "E1_SINGLE_CYCLE"
    mainline_id: str
    scope_version: str | None
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    consumed_rc08a_pinned_version_ref: str | None  # Required causal version chain reference
    has_coexisting_not_evaluable: bool | None      # Required authoritative flag
    style_evidence_ref: str | None = None
    sentiment_axis_ref: str | None = None
    trend_axis_ref: str | None = None
    risk_axis_ref: str | None = None
    cycle_summary_ref: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM09E1ReadResult:
    read_status: ArtifactStatus          # COMPLETE / BLOCKED / FAILED
    result: M09SingleCycleView | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedRC08aReadResult:
    read_status: ArtifactStatus          # COMPLETE / BLOCKED / FAILED
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    result: PreCycleRoleFactsResult | None
    diagnostics: tuple[Diagnostic, ...] = ()


class M10M01FactReadPort(Protocol):
    """M01 read-only fact port (CURRENT_READ; zero writes; zero pct_chg limit proxy)."""

    def read_calendar(
        self,
        *,
        exchange: str,
        trade_date: date,
        purpose: str,
    ) -> CalendarDayView: ...

    def read_scope_stock_facts(
        self,
        *,
        trade_date: date,
        stock_ids: tuple[str, ...],
        purpose: str,
    ) -> M01ScopeRoleFactsReadResult: ...


class M10M12FormalHistoryReadPort(Protocol):
    """M12 RS-05 explicit pinned-version formal history read port (no implicit latest)."""

    def read_pinned_live_snapshot(
        self,
        *,
        live_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedLiveSnapshotReadResult: ...

    def read_pinned_prior_role_snapshot(
        self,
        *,
        role_snapshot_version: str,
        mainline_id: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedPriorRoleSnapshotReadResult: ...


class M10M12UpstreamArtifactReadPort(Protocol):
    """M12 pinned upstream research artifact read port (no implicit latest)."""

    def read_pinned_m03_stock_result(
        self,
        *,
        pinned_version_ref: str,
        stock_id: str,
        purpose: str,
    ) -> PinnedM03ReadResult: ...

    def read_pinned_rc08a_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedRC08aReadResult: ...

    def read_pinned_m09_e1_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM09E1ReadResult: ...


# ---------------------------------------------------------------------------
# Entrypoint Request, Immutable Artifact & Handover DTOs (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ComponentStatusRecord:
    component: M10StageId
    status: ArtifactStatus
    reason_code: str | None = None


@dataclass(frozen=True)
class M03StockBinding:
    stock_id: str
    m03_pinned_version_ref: str


@dataclass(frozen=True)
class FormalAnchorIdentityRecord:
    """Verified Category 1 T-1 prior formal anchor record (CMD-effective only)."""

    role_record_id: str
    mainline_id: str
    role_type: FormalRoleType
    stock_id: str
    effective_from: date
    cmd_applied_at: datetime
    in_current_scope: bool
    multi_mainline_scope_isolated: bool = True


@dataclass(frozen=True)
class PriorFormalRoleAnchors:
    """Channel A Category 1: T-1 prior formal anchors (leader & zhongjun independent)."""

    leader_anchor_state: PriorRoleAnchorState
    formal_leader: FormalAnchorIdentityRecord | None
    zhongjun_anchor_state: PriorRoleAnchorState
    formal_zhongjuns: tuple[FormalAnchorIdentityRecord, ...]
    anchor_aggregate_state: PriorAnchorAggregateState
    snapshot_as_of_basis: str = PRIOR_ANCHOR_BASIS_T_MINUS_1
    same_day_t_cmd_excluded: bool = True
    ap_r13_single_leader_verified: bool = True


@dataclass(frozen=True)
class StockObjectivePerfFact:
    """Single stock T-day objective performance evidence (never role reconfirmation)."""

    stock_id: str
    m01_fact_status: ArtifactStatus
    close_price: str | None
    pct_chg: str | None
    amount_yuan: str | None
    turnover_rate_pct: str | None
    turnover_rate_f_pct: str | None
    volume_ratio: str | None
    tushare_large_net_yuan: str | None
    f10_source_status: str
    df07_limit_status: ArtifactStatus
    is_limit_up: bool | None
    is_limit_down: bool | None
    streak_count: int | None
    m03_pinned_version_ref: str | None
    m03_tech_status: ArtifactStatus
    m03_non_sse_blocked: bool
    rc5_below_ma10: bool | None
    m03_deferred_breakout_status: ArtifactStatus
    is_role_reconfirmation: bool = False


@dataclass(frozen=True)
class ZhongjunEvidencePartition:
    """Physical three-layer zhongjun evidence partition (aligned with M09 v0.1.1 §2.2)."""

    formal_zhongjun_perf_state: FactSectionState
    formal_zhongjun_anchor_perf: tuple[StockObjectivePerfFact, ...] = ()
    high_amount_members_perf_state: FactSectionState = FactSectionState.NOT_EVALUABLE
    high_amount_members_perf: tuple[StockObjectivePerfFact, ...] = ()
    high_amount_not_zhongjun_identity: bool = True
    broad_member_decline_owner: str = BROAD_MEMBER_DECLINE_OWNER


@dataclass(frozen=True)
class AnchorTDayPerformanceFacts:
    """Channel A Category 2: prior formal anchor T-day objective performance."""

    leader_perf_state: FactSectionState
    formal_leader_perf: StockObjectivePerfFact | None
    zhongjun_evidence_partition: ZhongjunEvidencePartition
    is_role_reconfirmation: bool = False


@dataclass(frozen=True)
class HeightSurpassChallengerFact:
    """AP-R14b strict-greater height surpass fact (equality is False; never formal replacement)."""

    stock_id: str
    challenger_streak: int
    prior_leader_round_peak_streak: int
    strictly_surpassed: bool
    is_formal_replacement: bool = False


@dataclass(frozen=True)
class HeightSurpassFacts:
    """AP-R14b height surpass container (NOT_APPLICABLE with None peak on LEGALLY_NO_FORMAL_ANCHOR)."""

    evaluation_state: FactSectionState
    prior_leader_stock_id: str | None
    prior_leader_round_peak_streak: int | None
    peak_window_rule_ref: str | None
    surpass_facts: tuple[HeightSurpassChallengerFact, ...] = ()
    reason_code: str | None = None


@dataclass(frozen=True)
class TDayChallengeFacts:
    """Channel A Category 3: objective T-day challenge facts (zero auto leader reelection)."""

    challenge_section_state: FactSectionState
    height_surpass_facts: HeightSurpassFacts
    member_strength_and_turnover_observations: tuple[StockObjectivePerfFact, ...] = ()
    auto_leader_reelection_performed: bool = False


@dataclass(frozen=True)
class ChannelAFormalAndObjectiveFacts:
    """E1 Channel A: Categories 1-3 (physically excludes Category 4 unconfirmed candidates)."""

    prior_formal_role_anchors: PriorFormalRoleAnchors
    anchor_t_day_performance_facts: AnchorTDayPerformanceFacts
    t_day_challenge_facts: TDayChallengeFacts


@dataclass(frozen=True)
class IsolatedCandidateItem:
    """Category 4 unconfirmed role candidate item (physically isolated; never auto-confirmed)."""

    candidate_id: str
    mainline_id: str
    target_role_type: FormalRoleType
    stock_id: str
    nominated_on_date: date
    effective_from: date | None
    source_ref: str
    not_formal_role_anchor: bool = True
    formal_authority: FormalAuthorityLevel = FormalAuthorityLevel.NONE
    auto_confirm_on_effective_date: bool = False


@dataclass(frozen=True)
class IsolatedUnconfirmedCandidatesChannel:
    """E1 Channel B (and E2 pass-through view): Category 4 isolated unconfirmed candidates."""

    candidate_channel_status: CandidateChannelStatus
    candidates: tuple[IsolatedCandidateItem, ...] = ()
    not_formal_role_anchor: bool = True
    formal_authority: FormalAuthorityLevel = FormalAuthorityLevel.NONE
    auto_confirm_on_effective_date: bool = False


# ---- Entrypoint E1 (RC-08a) Request & Immutable Result DTOs ----


@dataclass(frozen=True)
class PreCycleRoleFactsRequest:
    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    target_mainline_id: str
    live_snapshot_version: str
    role_snapshot_version: str
    m03_stock_bindings: tuple[M03StockBinding, ...] = ()
    exchange: str = SSE_AUTHORIZED_EXCHANGE
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    extra_inputs: tuple[tuple[str, object], ...] = ()


@dataclass(frozen=True)
class PreCycleRoleFactsResult:
    """Entrypoint E1 (RC-08a) immutable research artifact (26 digest keys + 3 excluded = 29 fields)."""

    entry_kind: M10EntryKind
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str                                       # Excluded from digest preimage
    rule_version: str
    read_semantics: str
    mainline_id: str
    live_snapshot_version: str
    scope_version: str | None
    role_snapshot_version: str
    m03_pinned_version_refs: tuple[str, ...]
    live_admission_status: ArtifactStatus
    channel_a_facts: ChannelAFormalAndObjectiveFacts | None
    channel_b_isolated_candidates: IsolatedUnconfirmedCandidatesChannel | None
    m09_cycle_dependency: M09CycleDependency
    role_adjudication_performed: bool
    is_formal_role_ruling: bool
    formal_cmd_triggered: bool
    trading_advice_generated: bool
    artifact_status: ArtifactStatus
    has_coexisting_not_evaluable: bool
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility           # Excluded from digest preimage
    component_statuses: tuple[ComponentStatusRecord, ...]
    open_rule_disclosures: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str                               # Excluded from digest preimage
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---- Entrypoint E2 (RC-08b) Sub-DTOs, Request & Immutable Result DTOs ----


@dataclass(frozen=True)
class E2FactualEvidenceLayer:
    """E2 factual evidence layer: verbatim references to pinned RC-08a and M09 E1."""

    rc08a_pinned_version_ref: str
    rc08a_artifact_status: ArtifactStatus
    prior_leader_anchor_state: PriorRoleAnchorState
    prior_formal_leader_stock_id: str | None
    prior_zhongjun_anchor_state: PriorRoleAnchorState
    prior_formal_zhongjun_stock_ids: tuple[str, ...]
    m09_e1_pinned_version_ref: str
    m09_e1_consumed_rc08a_pinned_version_ref: str
    m09_e1_artifact_status: ArtifactStatus
    m09_style_evidence_ref: str | None = None
    m09_sentiment_axis_ref: str | None = None
    m09_trend_axis_ref: str | None = None
    m09_risk_axis_ref: str | None = None
    supplementary_m03_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class LeaderFourStateStudy:
    """E2 leader four-state study (strictly single-role leader_anchor_state; decoupled from sentiment)."""

    study_status: ArtifactStatus
    single_role_anchor_state: PriorRoleAnchorState
    leader_four_state: LeaderFourState | None
    prior_leader_stock_id: str | None
    replacement_candidate_stock_ids: tuple[str, ...] = ()
    invalidation_evidence_refs: tuple[str, ...] = ()
    bound_to_m09_sentiment_axis: bool = False
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class ZhongjunContinuityStudy:
    """E2 zhongjun continuity study (strictly single-role zhongjun_anchor_state)."""

    study_status: ArtifactStatus
    single_role_anchor_state: PriorRoleAnchorState
    continuity_state: ZhongjunContinuityState | None
    prior_zhongjun_stock_ids: tuple[str, ...] = ()
    dual_role_stock_ids: tuple[str, ...] = ()
    zero_limit_up_exempt_observed: bool = False
    high_amount_members_not_zhongjun_verified: bool = True
    evidence_refs: tuple[str, ...] = ()
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RoleCandidateProposal:
    """Single E2 research candidate proposal (one-way AP-R6 queue handover only; never formal ruling)."""

    proposal_id: str
    proposal_kind: RoleCandidateProposalKind
    mainline_id: str
    stock_id: str
    target_role_type: FormalRoleType
    evidence_refs: tuple[str, ...]
    rationale_code: str
    requires_ap_r6_authorization: bool = True
    is_formal_role_ruling: bool = False
    trading_advice_generated: bool = False


@dataclass(frozen=True)
class MultiMainlineIsolationAudit:
    """AP-R17b multi-mainline three-layer isolation audit statement."""

    bound_mainline_id: str
    cross_mainline_role_inference_applied: bool = False
    pool_eligibility_mutated: bool = False


@dataclass(frozen=True)
class E2ResearchJudgmentLayer:
    """E2 research judgment layer (physically separated from factual_evidence_layer)."""

    leader_four_state_study: LeaderFourStateStudy
    zhongjun_continuity_study: ZhongjunContinuityStudy
    role_candidate_proposals: tuple[RoleCandidateProposal, ...]
    multi_mainline_isolation_audit: MultiMainlineIsolationAudit


@dataclass(frozen=True)
class PostCycleRoleStudyRequest:
    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    target_mainline_id: str
    live_snapshot_version: str
    rc08a_pinned_version_ref: str
    m09_e1_pinned_version_ref: str
    supplementary_m03_bindings: tuple[M03StockBinding, ...] = ()
    exchange: str = SSE_AUTHORIZED_EXCHANGE
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    extra_inputs: tuple[tuple[str, object], ...] = ()


@dataclass(frozen=True)
class PostCycleRoleStudyResult:
    """Entrypoint E2 (RC-08b) immutable research artifact (30 digest keys + 3 excluded = 33 fields)."""

    entry_kind: M10EntryKind
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str                                       # Excluded from digest preimage
    rule_version: str
    read_semantics: str
    mainline_id: str
    live_snapshot_version: str
    scope_version: str | None
    rc08a_pinned_version_ref: str
    m09_e1_pinned_version_ref: str
    m09_e1_consumed_rc08a_pinned_version_ref: str | None
    m03_pinned_version_refs: tuple[str, ...]
    live_admission_status: ArtifactStatus
    factual_evidence_layer: E2FactualEvidenceLayer | None
    research_judgment_layer: E2ResearchJudgmentLayer | None
    isolated_unconfirmed_candidates_view: IsolatedUnconfirmedCandidatesChannel | None
    m09_cycle_dependency: M09CycleDependency
    backwrite_to_m09: bool
    s_leg_invoked: bool
    is_formal_role_ruling: bool
    formal_cmd_triggered: bool
    trading_advice_generated: bool
    artifact_status: ArtifactStatus
    has_coexisting_not_evaluable: bool
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility           # Excluded from digest preimage
    component_statuses: tuple[ComponentStatusRecord, ...]
    open_rule_disclosures: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str                               # Excluded from digest preimage
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Explicit Strategy Rule Slots for Unfrozen OPEN-M10-01/03/04 (Design §7.1)
# ---------------------------------------------------------------------------


class M10LeaderStudyRuleSlot(Protocol):
    """Explicit strategy slot activated ONLY after Owner freezes OPEN-M10-01/04.

    Phase 1A default is None (fail-closed NOT_EVALUABLE_RULE_TBD).
    """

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
    ) -> tuple[LeaderFourStateStudy, tuple[RoleCandidateProposal, ...], tuple[Diagnostic, ...]]: ...


class M10ZhongjunStudyRuleSlot(Protocol):
    """Explicit strategy slot activated ONLY after Owner freezes OPEN-M10-03/04.

    Phase 1A default is None (fail-closed NOT_EVALUABLE_RULE_TBD).
    """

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
    ) -> tuple[ZhongjunContinuityStudy, tuple[RoleCandidateProposal, ...], tuple[Diagnostic, ...]]: ...


# ---------------------------------------------------------------------------
# M12 Append-Only Handover Port (RW) & Public Service Protocol (Contract §2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M10HandoverReceipt:
    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    error_code: str | None = None


class M10M12HandoverPort(Protocol):
    """Append-only core research write port (RW); zero formal ledger/CMD mutations."""

    def save_pre_cycle_role_facts(
        self,
        result: PreCycleRoleFactsResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M10HandoverReceipt: ...

    def save_post_cycle_role_study(
        self,
        result: PostCycleRoleStudyResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M10HandoverReceipt: ...


@dataclass(frozen=True)
class M10PreCycleRunOutput:
    artifact: PreCycleRoleFactsResult | None
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M10PostCycleRunOutput:
    artifact: PostCycleRoleStudyResult | None
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


class M10RoleResearchService(Protocol):
    """M10 two independent public capability entrypoints (RC-08a and RC-08b)."""

    def run_pre_cycle_role_facts(
        self,
        request: PreCycleRoleFactsRequest,
    ) -> M10PreCycleRunOutput: ...

    def run_post_cycle_role_study(
        self,
        request: PostCycleRoleStudyRequest,
    ) -> M10PostCycleRunOutput: ...
