"""Frozen M08 Contract v0.1.1 public contracts (Mainline Establishment Adjudication, RC-07b).

Pure immutable dataclasses, closed enums, constants, invariants, and Protocol boundaries.
Zero SQL, zero database connections, zero modifications to existing M01-M05 interfaces,
zero fallback/mock/stub logic, and strict Phase 1A CURRENT_READ enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Mapping, Protocol

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,                 # FAILED > BLOCKED > UNKNOWN > NOT_EVALUABLE > PARTIAL > COMPLETE
    CandidateCluster,
    DownstreamDispatchEligibility,  # ELIGIBLE_FOR_EVALUATION / SKIPPED_LIVE_EXISTING / STOPPED_BLOCKED
    FixedCandidateSet,
    IdentityClassification,         # FIRST_TIME / HISTORICAL_RESTART / LIVE_EXISTING / BLOCKED
    MemberIdentityDiagnostic,
    PublishEligibility,             # PUBLISHABLE / PUBLISHABLE_WITH_LIMITS / WITHHELD / NOT_PUBLISHED
    SaveStatus,                     # SAVED / SAVE_FAILED / NOT_ATTEMPTED
)


# ---------------------------------------------------------------------------
# Version, Schema, Policy & Registered OPEN Constants (Contract §2.3 & §7)
# ---------------------------------------------------------------------------

DIGEST_SCHEMA_VERSION = "M08-DIGEST-v1"
RULE_VERSION_DEFAULT = "M08-v0.1"
CONTRACT_VERSION_M08 = "M08-v0.1.1"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
BELIEF_PROXY_USAGE_MODE = "REFERENCE_DISPLAY_ONLY"
M08_PRODUCER_MODULE = "M08"
M08_ARTIFACT_KIND = "MAINLINE_ESTABLISHMENT_ADJUDICATION"
M08_SUBJECT_REF = "market:m08_mainline_establishment_adjudication"
M08_ADJUDICATION_VERSION_CONFLICT = "M08_ADJUDICATION_VERSION_CONFLICT"
# Stage-3 save disclosures approved 2026-12-13 (approval 7673494118 item 4).
# Stored in deterministic sorted order; run/time literals are forbidden here.
M08_STAGE3_REQUIRED_LIMITATIONS: tuple[str, ...] = tuple(sorted((
    "CURRENT_READ_NOT_PIT",
    "FORMAL_S_LEG_NOT_ENABLED",
    "HANDOVER_EDGES_NOT_ISSUED_STAGE3",
    "C4_CREDIBLE_UNKNOWN_PROTOCOL_STAGE3",
    "REVIEW_QUEUE_PROPOSAL_NOT_FORMAL_EFFECT",
    "STALE_MARKING_UNRULED",
    "RETENTION_UNRULED",
)))

FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset(
    {"latest", "current", "newest", "head", "default", "*"}
)

FORBIDDEN_INPUT_KEYS: frozenset[str] = frozenset(
    {
        # Raw M01 / M03 / M04 payloads
        "raw_m01",
        "raw_m03",
        "raw_m04",
        "m01_rows",
        "m03_result",
        "m04_raw",
        "equity_daily",
        "index_daily",
        "moneyflow",
        "kline_pattern",
        "raw_expound",
        "raw_news",
        "raw_jyhf",
        # Matrix override parameters
        "matrix_override",
        "override_matrix_row",
        "override_mainline_decision",
        "override_one_day_tour_decision",
        "force_established",
        "llm_override",
        "custom_thresholds",
        # Diagnostic injection into matrix
        "inject_member_identity_diagnostics",
        "inject_local_representative_diagnostics",
        "use_diagnostics_in_matrix",
        "local_representative_override",
    }
)

# Registered OPEN-M08-01..07 from Design v0.1.1 §9.2 & Contract v0.1.1 §7,
# synchronised only where the frozen integration contract / stage-3 approval
# 7673494118 fixed the shape. Unapproved remainders stay OPEN fail-closed;
# no item below is promoted beyond that approval.
M08_OPEN_ITEMS: tuple[tuple[str, str, str], ...] = (
    (
        "OPEN-M08-01",
        "APPROVED_C4_STAGE3_APPENDIX_AUDIT_PENDING",
        "Approved C4 protocol (integration contract section 4; stage-3 approval 7673494118 item 1, appendix route, rule M08-v0.1 / M08-DIGEST-v1 unchanged, upgrade-vs-appendix classification left to Codex audit): a candidate whose sole admission violation is M07 WITHHELD, exactly matching SAVED pinned echo, full scope binding, cutoff partial order, effective UNKNOWN, artifact UNKNOWN, S1-S3 coverage and has_internal_scope_conflict exact False, enters ROW_10; every other WITHHELD/NOT_PUBLISHED, S4, internal conflict, binding/cutoff/contract violation or M06 rejection remains ROW_12, and M06 has no symmetric exception",
    ),
    (
        "OPEN-M08-02",
        "CLOSED",
        "Frozen in M08 Contract v0.1.1 §3.1(2): all cutoff_at must be aware datetimes compared in normalized UTC with causal non-decreasing partial order m05.cutoff_at <= m06.cutoff_at <= request.cutoff_at and m05.cutoff_at <= m07.cutoff_at <= request.cutoff_at; M06 and M07 are parallel with no mutual ordering or invented max-skew threshold",
    ),
    (
        "OPEN-M08-03",
        "OPEN",
        "Enqueue filter is frozen to ESTABLISHED/NO only (integration contract section 4); the OPEN remainder is the review-end/AP-R6 consumer protocol and cross-version deduplication keys, pending Owner and AP-R6 decision, with no formal effect from enqueue",
    ),
    (
        "OPEN-M08-04",
        "OPEN",
        "Stage-3 minimal re-evaluation only: explicit new pinned refs/subset derive a new adjudication_version, old versions are retained unoverwritten and parent_version_ref stays None; stale marking, effective-version selection and analyst merges remain OPEN/UNKNOWN pending M12/M14 and Owner decision, and cross-version mixing rejects with M08_SCOPE_BINDING_MISMATCH",
    ),
    (
        "OPEN-M08-05",
        "M08_CLOSED_UPSTREAM_ADAPTER_ALIGNMENT_PENDING",
        "M08 immutable DTOs, enums, canonical error codes, M08-DIGEST-v1, and Golden Vector are frozen in M08 Contract v0.1.1; M06LogicResultView and M07MarketResultView align with M06/M07 contracts and will connect to real M06/M07 producers once merged",
    ),
    (
        "OPEN-M08-06",
        "OPEN",
        "Stage-3 first round only: Daily Row and Review Queue persist as logical projections inside the single immutable M08 batch asset via append-only RW, with zero formal ledger writes; any physical split, retention and remaining O-07/OQ-27 authority sub-items remain OPEN pending M12 Contract and Owner decision",
    ),
    (
        "OPEN-M08-07",
        "OPEN",
        "Phase 1A staging scope and initial production activation confirmation pending Owner freeze; AP-R6 CMD formal ledger writes, strict PIT/Replay, LLM matrix overrides, and intraday adjudication are excluded from Phase 1A initial scope",
    ),
)


# ---------------------------------------------------------------------------
# Upstream Read-Only View Closed Enums (Contract §2.1)
# ---------------------------------------------------------------------------


class LogicState(str, Enum):
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"


class LogicLevel(str, Enum):
    STRONG = "STRONG"
    MODERATE = "MODERATE"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"


class LineClassification(str, Enum):
    FAST_LINE = "FAST_LINE"
    SLOW_LINE = "SLOW_LINE"
    WEAK_LOGIC_CANDIDATE = "WEAK_LOGIC_CANDIDATE"
    UNKNOWN = "UNKNOWN"


class CounterEvidenceSufficiency(str, Enum):
    SUFFICIENT = "SUFFICIENT"
    INSUFFICIENT = "INSUFFICIENT"
    UNKNOWN = "UNKNOWN"


class EffectiveMarketState(str, Enum):
    STRONG = "STRONG"
    MEDIUM = "MEDIUM"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"


class ScopeCoverageState(str, Enum):
    FULL_COVERED = "FULL_COVERED"                      # S1
    LOCAL_REP_ONLY = "LOCAL_REP_ONLY"                  # S2
    INSUFFICIENT_COVERAGE = "INSUFFICIENT_COVERAGE"    # S3
    UNRESOLVED_OR_CONFLICT = "UNRESOLVED_OR_CONFLICT"  # S4


# ---------------------------------------------------------------------------
# M08 Adjudication Domain Closed Enums (Contract §2.1)
# ---------------------------------------------------------------------------


class MainlineDecision(str, Enum):
    ESTABLISHED = "ESTABLISHED"
    NOT_ESTABLISHED = "NOT_ESTABLISHED"
    PENDING = "PENDING"
    BLOCKED = "BLOCKED"


class OneDayTourDecision(str, Enum):
    YES = "YES"
    NO = "NO"
    UNKNOWN = "UNKNOWN"


class AdjudicationDisposition(str, Enum):
    MATRIX_ADJUDICATED = "MATRIX_ADJUDICATED"
    REJECTED_MATRIX_ROW_12 = "REJECTED_MATRIX_ROW_12"
    STOPPED_M05_BLOCKED = "STOPPED_M05_BLOCKED"
    SKIPPED_LIVE_EXISTING = "SKIPPED_LIVE_EXISTING"
    FAILED_TECHNICAL = "FAILED_TECHNICAL"


class RecommendationAction(str, Enum):
    PROPOSE_NEW_MAINLINE = "PROPOSE_NEW_MAINLINE"
    PROPOSE_HISTORICAL_RESTART = "PROPOSE_HISTORICAL_RESTART"
    OBSERVE_NOT_ESTABLISHED = "OBSERVE_NOT_ESTABLISHED"
    REJECT_ONE_DAY_TOUR = "REJECT_ONE_DAY_TOUR"
    HOLD_PENDING = "HOLD_PENDING"
    BLOCKED_NO_RECOMMENDATION = "BLOCKED_NO_RECOMMENDATION"
    SKIPPED_EXISTING_LIVE = "SKIPPED_EXISTING_LIVE"
    NONE_TECHNICAL_FAILURE = "NONE_TECHNICAL_FAILURE"


class MatrixRowId(str, Enum):
    ROW_01 = "ROW_01"
    ROW_02 = "ROW_02"
    ROW_03 = "ROW_03"
    ROW_04 = "ROW_04"
    ROW_05 = "ROW_05"
    ROW_06 = "ROW_06"
    ROW_07 = "ROW_07"
    ROW_08 = "ROW_08"
    ROW_09 = "ROW_09"
    ROW_10 = "ROW_10"
    ROW_11 = "ROW_11"
    ROW_12 = "ROW_12"


_EXPECTED_DISPATCH_BY_IDENTITY: Mapping[
    IdentityClassification, DownstreamDispatchEligibility
] = {
    IdentityClassification.FIRST_TIME: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.HISTORICAL_RESTART: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.LIVE_EXISTING: DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
    IdentityClassification.BLOCKED: DownstreamDispatchEligibility.STOPPED_BLOCKED,
}

_ADJUDICATED_ROWS: frozenset[MatrixRowId] = frozenset(
    {
        MatrixRowId.ROW_01,
        MatrixRowId.ROW_02,
        MatrixRowId.ROW_03,
        MatrixRowId.ROW_04,
        MatrixRowId.ROW_05,
        MatrixRowId.ROW_06,
        MatrixRowId.ROW_07,
        MatrixRowId.ROW_08,
        MatrixRowId.ROW_09,
        MatrixRowId.ROW_10,
        MatrixRowId.ROW_11,
    }
)


# ---------------------------------------------------------------------------
# Upstream Read-Only Port Views & Protocols (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PinnedM05ReadResult:
    read_status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    save_status: SaveStatus
    pinned_version_ref: str | None
    candidate_set: FixedCandidateSet | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M06LogicResultView:
    """Read-only projection of a pinned M06 result consumed by M08 (Contract §2.2)."""

    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    trade_date: date
    cutoff_at: datetime
    evaluation_window_end_date: date
    read_semantics: str
    scope_source_type: str  # Admission allows only "M05_CANDIDATE"
    m05_candidate_set_version: str | None
    representative_root_id: str
    member_root_ids: tuple[str, ...]
    m05_identity_classification: IdentityClassification | None
    mainline_id: str | None
    logic_state: LogicState | None
    logic_level: LogicLevel | None
    line_classification: LineClassification | None
    logic_type: str | None  # Unfrozen slot aligned with M06 OPEN-M06-04
    supporting_evidence_refs: tuple[str, ...] = ()
    counter_evidence_refs: tuple[str, ...] = ()
    counter_evidence_sufficiency: CounterEvidenceSufficiency | None = None
    timeline_ref: str | None = None
    belief_layer_qualitative_refs: tuple[str, ...] = ()
    m04_pinned_refs: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM06ReadResult:
    read_status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    result: M06LogicResultView | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M07MarketResultView:
    """Read-only projection of a pinned M07 result consumed by M08 (Contract §2.2)."""

    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    scope_source_kind: str  # Admission allows only "M05_CANDIDATE"
    scope_version: str | None  # Must equal M05.candidate_set_version
    representative_root_id: str
    member_root_ids: tuple[str, ...]
    scope_coverage_state: ScopeCoverageState
    effective_market_state: EffectiveMarketState  # Only market field permitted in 12-row matrix
    has_internal_scope_conflict: bool | None  # Required authoritative flag (NO default; None/non-bool fails closed)
    credibility_diagnostic_refs: tuple[str, ...] = ()
    evidence_bundle_ref: str | None = None
    belief_proxy_reference_view_ref: str | None = None  # Always REFERENCE_DISPLAY_ONLY
    local_representative_diagnostic_refs: tuple[str, ...] = ()  # Isolated diagnostics only
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM07ReadResult:
    read_status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    result: M07MarketResultView | None
    diagnostics: tuple[Diagnostic, ...] = ()


class M12AdjudicationAssetReadPort(Protocol):
    """Explicit pinned-version read-only consumption port (trusted M12 projection boundary; no implicit latest)."""

    def read_pinned_m05_candidate_set(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM05ReadResult: ...

    def read_pinned_m06_logic_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM06ReadResult: ...

    def read_pinned_m07_market_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM07ReadResult: ...


# ---------------------------------------------------------------------------
# Request, Evidence, Three Deliverable Objects & Handover DTOs (Contract §2.3 & §2.4)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CandidateEvalBinding:
    representative_root_id: str
    m06_pinned_version_ref: str | None
    m07_pinned_version_ref: str | None


@dataclass(frozen=True)
class MainlineAdjudicationRequest:
    trade_date: date
    cutoff_at: datetime  # Must be timezone-aware with utcoffset() is not None
    run_id: str
    purpose: str
    m05_pinned_version_ref: str
    candidate_eval_bindings: tuple[CandidateEvalBinding, ...] = ()
    # None=all M05.candidates; ()=explicit empty target subset (NOT_EVALUABLE); out-of-set member=batch BLOCKED
    target_representative_root_ids: tuple[str, ...] | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    adjudication_version: str | None = None
    persist_to_m12: bool = True


@dataclass(frozen=True)
class CandidateScopeSnapshot:
    """Verified legal scope and identity snapshot; never carries illegal IDs or unsorted/duplicate members."""

    m05_pinned_version_ref: str
    m05_candidate_set_version: str
    representative_root_id: str
    member_root_ids: tuple[str, ...]  # Sorted ascending, deduplicated, contains representative_root_id
    identity_classification: IdentityClassification
    resolved_mainline_id: str | None
    downstream_dispatch_eligibility: DownstreamDispatchEligibility

    def __post_init__(self) -> None:
        if (
            not isinstance(self.m05_pinned_version_ref, str)
            or self.m05_pinned_version_ref.strip() == ""
        ):
            raise ValueError("m05_pinned_version_ref must be a non-empty string")
        if (
            not isinstance(self.m05_candidate_set_version, str)
            or self.m05_candidate_set_version.strip() == ""
        ):
            raise ValueError("m05_candidate_set_version must be a non-empty string")
        if (
            not isinstance(self.representative_root_id, str)
            or self.representative_root_id.strip() == ""
        ):
            raise ValueError("representative_root_id must be a non-empty string")
        if not self.member_root_ids:
            raise ValueError("member_root_ids must be non-empty")
        if any(not isinstance(m, str) or m.strip() == "" for m in self.member_root_ids):
            raise ValueError("member_root_ids must contain only non-empty strings")
        if tuple(sorted(set(self.member_root_ids))) != self.member_root_ids:
            raise ValueError("member_root_ids must be deduplicated and sorted ascending")
        if self.representative_root_id not in self.member_root_ids:
            raise ValueError("member_root_ids must contain representative_root_id")
        if not isinstance(self.identity_classification, IdentityClassification):
            raise ValueError("identity_classification must be an IdentityClassification")
        if not isinstance(self.downstream_dispatch_eligibility, DownstreamDispatchEligibility):
            raise ValueError("downstream_dispatch_eligibility must be a DownstreamDispatchEligibility")
        expected_dispatch = _EXPECTED_DISPATCH_BY_IDENTITY[self.identity_classification]
        if self.downstream_dispatch_eligibility is not expected_dispatch:
            raise ValueError(
                f"downstream_dispatch_eligibility for {self.identity_classification.value} "
                f"must be {expected_dispatch.value}, got {self.downstream_dispatch_eligibility.value}"
            )
        if self.identity_classification in (
            IdentityClassification.FIRST_TIME,
            IdentityClassification.BLOCKED,
        ):
            if self.resolved_mainline_id is not None:
                raise ValueError(
                    f"resolved_mainline_id must be None for {self.identity_classification.value}"
                )
        else:
            if (
                not isinstance(self.resolved_mainline_id, str)
                or self.resolved_mainline_id.strip() == ""
            ):
                raise ValueError(
                    f"resolved_mainline_id must be a non-empty string for {self.identity_classification.value}"
                )


@dataclass(frozen=True)
class UnverifiedScopeEvidence:
    """Raw unverified scope/identity evidence retained verbatim for M05 cluster invariant rejections."""

    m05_pinned_version_ref: str
    m05_candidate_set_version: str
    raw_representative_root_id: str | None
    raw_member_root_ids: tuple[str, ...]  # Retains original order and duplicates verbatim
    raw_identity_classification: str | None
    raw_resolved_mainline_id: str | None
    raw_downstream_dispatch_eligibility: str | None


@dataclass(frozen=True)
class LogicEvidenceRef:
    m06_pinned_version_ref: str
    logic_state: LogicState | None
    logic_level: LogicLevel | None
    line_classification: LineClassification | None
    logic_type: str | None
    supporting_evidence_refs: tuple[str, ...] = ()
    counter_evidence_refs: tuple[str, ...] = ()
    counter_evidence_sufficiency: CounterEvidenceSufficiency | None = None
    timeline_ref: str | None = None
    belief_layer_qualitative_refs: tuple[str, ...] = ()
    m04_pinned_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class MarketEvidenceRef:
    m07_pinned_version_ref: str
    effective_market_state: EffectiveMarketState | None
    scope_coverage_state: ScopeCoverageState | None
    credibility_diagnostic_refs: tuple[str, ...] = ()
    evidence_bundle_ref: str | None = None
    belief_proxy_reference_view_ref: str | None = None
    belief_proxy_usage_mode: str = BELIEF_PROXY_USAGE_MODE  # Hard invariant: always REFERENCE_DISPLAY_ONLY

    def __post_init__(self) -> None:
        if self.belief_proxy_usage_mode != BELIEF_PROXY_USAGE_MODE:
            raise ValueError(
                f"MarketEvidenceRef.belief_proxy_usage_mode must be {BELIEF_PROXY_USAGE_MODE!r}, "
                f"got {self.belief_proxy_usage_mode!r}"
            )


@dataclass(frozen=True)
class IsolatedDiagnosticsRef:
    m05_member_identity_diagnostics: tuple[MemberIdentityDiagnostic, ...] = ()
    m07_local_representative_diagnostic_refs: tuple[str, ...] = ()
    not_used_in_matrix: bool = True  # Hard invariant: always True

    def __post_init__(self) -> None:
        if self.not_used_in_matrix is not True:
            raise ValueError("IsolatedDiagnosticsRef.not_used_in_matrix must always be True")


@dataclass(frozen=True)
class MainlineEstablishmentDecision:
    """Deliverable 1: Decision (per-candidate adjudication recommendation, isolated from Daily Row / Review Queue)."""

    decision_id: str
    scope_snapshot: CandidateScopeSnapshot | None  # Non-None for verified candidates; None iff M05 invariant violation
    adjudication_disposition: AdjudicationDisposition
    matched_matrix_row: MatrixRowId | None
    mainline_decision: MainlineDecision | None
    one_day_tour_decision: OneDayTourDecision | None
    recommendation_action: RecommendationAction
    candidate_status: ArtifactStatus
    decision_reason_codes: tuple[str, ...]
    summary_rationale: str
    unverified_scope_evidence: UnverifiedScopeEvidence | None = None  # Strictly XOR with scope_snapshot
    logic_evidence_ref: LogicEvidenceRef | None = None
    market_evidence_ref: MarketEvidenceRef | None = None
    isolated_diagnostics_ref: IsolatedDiagnosticsRef = IsolatedDiagnosticsRef()
    m06_pinned_version_ref: str | None = None
    m07_pinned_version_ref: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        # Contract §2.4 Invariant 1: strict XOR between scope_snapshot and unverified_scope_evidence
        has_scope = self.scope_snapshot is not None
        has_unverified = self.unverified_scope_evidence is not None
        if has_scope == has_unverified:
            raise ValueError(
                "MainlineEstablishmentDecision must satisfy (scope_snapshot is not None) ^ "
                "(unverified_scope_evidence is not None)"
            )
        if not has_scope:
            if (
                self.adjudication_disposition is not AdjudicationDisposition.REJECTED_MATRIX_ROW_12
                or "M08_M05_CLUSTER_INVARIANT_VIOLATION" not in self.decision_reason_codes
            ):
                raise ValueError(
                    "scope_snapshot=None is permitted only for REJECTED_MATRIX_ROW_12 with "
                    "M08_M05_CLUSTER_INVARIANT_VIOLATION"
                )

        # Contract §2.4 Invariant 2: strict disposition bindings
        disp = self.adjudication_disposition
        if disp is AdjudicationDisposition.MATRIX_ADJUDICATED:
            if self.matched_matrix_row not in _ADJUDICATED_ROWS:
                raise ValueError(
                    f"MATRIX_ADJUDICATED requires matched_matrix_row in ROW_01..ROW_11, got {self.matched_matrix_row!r}"
                )
            if self.mainline_decision not in (
                MainlineDecision.ESTABLISHED,
                MainlineDecision.NOT_ESTABLISHED,
                MainlineDecision.PENDING,
            ):
                raise ValueError(
                    f"MATRIX_ADJUDICATED requires mainline_decision in {{ESTABLISHED, NOT_ESTABLISHED, PENDING}}, "
                    f"got {self.mainline_decision!r}"
                )
            if self.one_day_tour_decision not in (
                OneDayTourDecision.YES,
                OneDayTourDecision.NO,
                OneDayTourDecision.UNKNOWN,
            ):
                raise ValueError(
                    f"MATRIX_ADJUDICATED requires valid one_day_tour_decision, got {self.one_day_tour_decision!r}"
                )
            if (
                self.logic_evidence_ref is None
                or self.market_evidence_ref is None
                or not self.m06_pinned_version_ref
                or not self.m07_pinned_version_ref
            ):
                raise ValueError(
                    "MATRIX_ADJUDICATED requires non-None logic_evidence_ref, market_evidence_ref, "
                    "m06_pinned_version_ref, and m07_pinned_version_ref"
                )
        elif disp in (
            AdjudicationDisposition.REJECTED_MATRIX_ROW_12,
            AdjudicationDisposition.STOPPED_M05_BLOCKED,
        ):
            if (
                self.matched_matrix_row is not MatrixRowId.ROW_12
                or self.mainline_decision is not MainlineDecision.BLOCKED
                or self.one_day_tour_decision is not OneDayTourDecision.UNKNOWN
                or self.recommendation_action is not RecommendationAction.BLOCKED_NO_RECOMMENDATION
                or self.candidate_status is not ArtifactStatus.BLOCKED
            ):
                raise ValueError(
                    f"{disp.value} requires ROW_12, BLOCKED/UNKNOWN, BLOCKED_NO_RECOMMENDATION, candidate_status=BLOCKED"
                )
        elif disp is AdjudicationDisposition.SKIPPED_LIVE_EXISTING:
            if (
                self.matched_matrix_row is not None
                or self.mainline_decision is not None
                or self.one_day_tour_decision is not None
                or self.recommendation_action is not RecommendationAction.SKIPPED_EXISTING_LIVE
                or self.candidate_status is not ArtifactStatus.NOT_EVALUABLE
            ):
                raise ValueError(
                    "SKIPPED_LIVE_EXISTING requires None row/decisions, SKIPPED_EXISTING_LIVE, NOT_EVALUABLE"
                )
            assert self.scope_snapshot is not None
            if (
                self.scope_snapshot.identity_classification is not IdentityClassification.LIVE_EXISTING
                or not self.scope_snapshot.resolved_mainline_id
            ):
                raise ValueError(
                    "SKIPPED_LIVE_EXISTING requires LIVE_EXISTING identity with non-empty resolved_mainline_id"
                )
        elif disp is AdjudicationDisposition.FAILED_TECHNICAL:
            if (
                self.matched_matrix_row is not None
                or self.mainline_decision is not None
                or self.one_day_tour_decision is not None
                or self.recommendation_action is not RecommendationAction.NONE_TECHNICAL_FAILURE
                or self.candidate_status is not ArtifactStatus.FAILED
            ):
                raise ValueError(
                    "FAILED_TECHNICAL requires None row/decisions, NONE_TECHNICAL_FAILURE, FAILED"
                )

        # Contract §2.4 Invariant 3: identity path separation for establishment proposals
        if self.recommendation_action is RecommendationAction.PROPOSE_NEW_MAINLINE:
            if (
                self.scope_snapshot is None
                or self.scope_snapshot.identity_classification is not IdentityClassification.FIRST_TIME
                or self.scope_snapshot.resolved_mainline_id is not None
            ):
                raise ValueError(
                    "PROPOSE_NEW_MAINLINE requires FIRST_TIME with resolved_mainline_id=None"
                )
        elif self.recommendation_action is RecommendationAction.PROPOSE_HISTORICAL_RESTART:
            if (
                self.scope_snapshot is None
                or self.scope_snapshot.identity_classification is not IdentityClassification.HISTORICAL_RESTART
                or not self.scope_snapshot.resolved_mainline_id
            ):
                raise ValueError(
                    "PROPOSE_HISTORICAL_RESTART requires HISTORICAL_RESTART with non-empty resolved_mainline_id"
                )


@dataclass(frozen=True)
class DailyAdjudicationRowProjection:
    """Deliverable 2: Daily Row (per-candidate logical archive projection; persisted only when save_status == SAVED)."""

    trade_date: date
    adjudication_version: str
    decision_id: str
    representative_root_id: str | None
    member_root_ids: tuple[str, ...] | None
    identity_classification: IdentityClassification | None
    resolved_mainline_id: str | None
    matched_matrix_row: MatrixRowId | None
    mainline_decision: MainlineDecision | None
    one_day_tour_decision: OneDayTourDecision | None
    recommendation_action: RecommendationAction
    candidate_status: ArtifactStatus
    m05_pinned_version_ref: str
    m06_pinned_version_ref: str | None
    m07_pinned_version_ref: str | None


@dataclass(frozen=True)
class ReviewQueueProposal:
    """Deliverable 3: Review Queue (read-only AP-R6 proposal projection; never triggers formal writes)."""

    proposal_id: str
    trade_date: date
    representative_root_id: str
    member_root_ids: tuple[str, ...]
    identity_classification: IdentityClassification  # FIRST_TIME or HISTORICAL_RESTART only
    resolved_mainline_id: str | None  # None for FIRST_TIME; non-empty exact ID for HISTORICAL_RESTART
    recommendation_action: RecommendationAction  # PROPOSE_NEW_MAINLINE / PROPOSE_HISTORICAL_RESTART
    mainline_decision: MainlineDecision          # ESTABLISHED (frozen enqueue filter)
    one_day_tour_decision: OneDayTourDecision    # NO (frozen enqueue filter)
    decision_id: str
    requires_human_confirmation: bool = True     # Hard invariant: always True
    formal_effect_applied: bool = False          # Hard invariant: always False

    def __post_init__(self) -> None:
        if self.requires_human_confirmation is not True:
            raise ValueError("ReviewQueueProposal.requires_human_confirmation must always be True")
        if self.formal_effect_applied is not False:
            raise ValueError("ReviewQueueProposal.formal_effect_applied must always be False")
        if self.mainline_decision is not MainlineDecision.ESTABLISHED:
            raise ValueError(
                "ReviewQueueProposal requires mainline_decision=ESTABLISHED (frozen enqueue filter)"
            )
        if self.one_day_tour_decision is not OneDayTourDecision.NO:
            raise ValueError(
                "ReviewQueueProposal requires one_day_tour_decision=NO (frozen enqueue filter)"
            )
        if self.identity_classification is IdentityClassification.FIRST_TIME:
            if (
                self.resolved_mainline_id is not None
                or self.recommendation_action is not RecommendationAction.PROPOSE_NEW_MAINLINE
            ):
                raise ValueError(
                    "FIRST_TIME ReviewQueueProposal requires resolved_mainline_id=None and PROPOSE_NEW_MAINLINE"
                )
        elif self.identity_classification is IdentityClassification.HISTORICAL_RESTART:
            if (
                not isinstance(self.resolved_mainline_id, str)
                or self.resolved_mainline_id.strip() == ""
                or self.recommendation_action is not RecommendationAction.PROPOSE_HISTORICAL_RESTART
            ):
                raise ValueError(
                    "HISTORICAL_RESTART ReviewQueueProposal requires non-empty resolved_mainline_id "
                    "and PROPOSE_HISTORICAL_RESTART"
                )
        else:
            raise ValueError(
                "ReviewQueueProposal.identity_classification must be FIRST_TIME or HISTORICAL_RESTART"
            )


@dataclass(frozen=True)
class MainlineAdjudicationBatchResult:
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    adjudication_version: str
    m05_pinned_version_ref: str
    m05_candidate_set_version: str | None
    read_semantics: str  # Phase 1A constant "CURRENT_READ"
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility  # Immutable pre-save eligibility (in digest)
    publish_eligibility: PublishEligibility         # Outer effective eligibility (excluded from digest)
    decisions: tuple[MainlineEstablishmentDecision, ...]
    daily_row_projections: tuple[DailyAdjudicationRowProjection, ...]
    review_queue_proposals: tuple[ReviewQueueProposal, ...]
    content_digest: str
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        # Contract §2.4 Invariant 6
        if self.read_semantics != READ_SEMANTICS_PHASE1A:
            raise ValueError(
                f"MainlineAdjudicationBatchResult.read_semantics must be {READ_SEMANTICS_PHASE1A!r}, "
                f"got {self.read_semantics!r}"
            )
        if self.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
            raise ValueError("digest_publish_eligibility must never be NOT_PUBLISHED")
        if (
            self.publish_eligibility is not PublishEligibility.NOT_PUBLISHED
            and self.publish_eligibility is not self.digest_publish_eligibility
        ):
            raise ValueError(
                "publish_eligibility must equal digest_publish_eligibility unless overwritten to NOT_PUBLISHED"
            )
        # Contract §2.4 Invariant 5: 1-to-1 ordered correspondence between decisions and daily_row_projections
        if len(self.decisions) != len(self.daily_row_projections):
            raise ValueError("decisions and daily_row_projections must have identical length")
        for dec, row in zip(self.decisions, self.daily_row_projections):
            if dec.decision_id != row.decision_id:
                raise ValueError(
                    f"daily_row_projections out of sync with decisions: {dec.decision_id!r} != {row.decision_id!r}"
                )
            if dec.scope_snapshot is None:
                if (
                    row.representative_root_id is not None
                    or row.member_root_ids is not None
                    or row.identity_classification is not None
                    or row.resolved_mainline_id is not None
                ):
                    raise ValueError(
                        "DailyAdjudicationRowProjection scope/identity columns must be None when "
                        "Decision.scope_snapshot is None"
                    )
            else:
                snap = dec.scope_snapshot
                if (
                    row.representative_root_id != snap.representative_root_id
                    or row.member_root_ids != snap.member_root_ids
                    or row.identity_classification is not snap.identity_classification
                    or row.resolved_mainline_id != snap.resolved_mainline_id
                ):
                    raise ValueError(
                        "DailyAdjudicationRowProjection scope/identity columns must match Decision.scope_snapshot"
                    )


@dataclass(frozen=True)
class AdjudicationHandoverReceipt:
    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    error_code: str | None = None
    # F-12 stage-3 tail extension (approval 7673494118 item 4): appended
    # after error_code so existing three/four positional call sites keep
    # binding the fourth position to error_code. Receipts never enter the
    # M08-DIGEST-v1 preimage.
    idempotent_reused: bool = False
    diagnostics: tuple[Diagnostic, ...] = ()
    persisted_at: datetime | None = None


class M12AdjudicationHandoverPort(Protocol):
    """Append-only core research write port (RW); never deletes, revokes, overwrites, or writes formal ledgers."""

    def save_adjudication_batch(
        self,
        batch_result: MainlineAdjudicationBatchResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> AdjudicationHandoverReceipt: ...


@dataclass(frozen=True)
class MainlineAdjudicationRunOutput:
    batch_result: MainlineAdjudicationBatchResult | None  # None on pre-batch M05 FAILED or skeleton exception
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility  # Matches batch_result.publish_eligibility; WITHHELD when batch_result is None
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.batch_result is None:
            if self.publish_eligibility is not PublishEligibility.WITHHELD:
                raise ValueError(
                    "publish_eligibility must be WITHHELD when batch_result is None"
                )
        else:
            if self.publish_eligibility is not self.batch_result.publish_eligibility:
                raise ValueError(
                    "MainlineAdjudicationRunOutput.publish_eligibility must match "
                    "batch_result.publish_eligibility"
                )


# ---------------------------------------------------------------------------
# Pure Offline Input Bundle DTO (zero mocks/stubs/fakes in unit tests)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M08PureInputBundle:
    """Pure immutable typed input bundle for offline deterministic M08 evaluation."""

    m05_read_result: PinnedM05ReadResult | None = None
    m05_read_exception: str | None = None
    m06_reads_by_ref: tuple[tuple[str, PinnedM06ReadResult], ...] = ()
    m06_exceptions_by_ref: tuple[tuple[str, str], ...] = ()
    m07_reads_by_ref: tuple[tuple[str, PinnedM07ReadResult], ...] = ()
    m07_exceptions_by_ref: tuple[tuple[str, str], ...] = ()
    handover_receipt: AdjudicationHandoverReceipt | None = None
    handover_exception: str | None = None
    extra_payload: tuple[tuple[str, object], ...] = ()


__all__ = [
    "AdjudicationDisposition",
    "AdjudicationHandoverReceipt",
    "ArtifactStatus",
    "BELIEF_PROXY_USAGE_MODE",
    "CONTRACT_VERSION_M08",
    "CandidateCluster",
    "CandidateEvalBinding",
    "CandidateScopeSnapshot",
    "CounterEvidenceSufficiency",
    "DIGEST_SCHEMA_VERSION",
    "DailyAdjudicationRowProjection",
    "Diagnostic",
    "DownstreamDispatchEligibility",
    "EffectiveMarketState",
    "FORBIDDEN_IMPLICIT_VERSION_TOKENS",
    "FORBIDDEN_INPUT_KEYS",
    "FixedCandidateSet",
    "IdentityClassification",
    "IsolatedDiagnosticsRef",
    "LineClassification",
    "LogicEvidenceRef",
    "LogicLevel",
    "LogicState",
    "M06LogicResultView",
    "M07MarketResultView",
    "M08PureInputBundle",
    "M08_ARTIFACT_KIND",
    "M08_ADJUDICATION_VERSION_CONFLICT",
    "M08_OPEN_ITEMS",
    "M08_PRODUCER_MODULE",
    "M08_STAGE3_REQUIRED_LIMITATIONS",
    "M08_SUBJECT_REF",
    "M12AdjudicationAssetReadPort",
    "M12AdjudicationHandoverPort",
    "MainlineAdjudicationBatchResult",
    "MainlineAdjudicationRequest",
    "MainlineAdjudicationRunOutput",
    "MainlineDecision",
    "MainlineEstablishmentDecision",
    "MarketEvidenceRef",
    "MatrixRowId",
    "MemberIdentityDiagnostic",
    "OneDayTourDecision",
    "PinnedM05ReadResult",
    "PinnedM06ReadResult",
    "PinnedM07ReadResult",
    "PublishEligibility",
    "READ_SEMANTICS_PHASE1A",
    "RULE_VERSION_DEFAULT",
    "RecommendationAction",
    "ReviewQueueProposal",
    "SaveStatus",
    "ScopeCoverageState",
    "UnverifiedScopeEvidence",
]
