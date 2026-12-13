"""Frozen M06 Contract v0.1 public contracts (Industry Logic Evaluation, RC-05).

Implements frozen M06 Detailed Design v0.1.1 and Contract v0.1, plus DEV-M06-01
(trusted composition root assembly & signed/expiring verifier attestation) and
DEV-M06-02 (strict Root-only fact grouping without premature corroboration).

Pure immutable dataclasses, enums, constants, invariants, and Protocol boundaries.
Zero SQL, zero database connections, zero market fields, zero modifications to
M01/M02/M03/M04/M05, zero fallback/mock/stub logic, and strict Phase 1A CURRENT_READ.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
import re
from typing import Any, Mapping, Protocol, Sequence

from core.contracts.m01 import Diagnostic, DirectorySnapshotView
from core.contracts.m04 import (
    ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND,
    READONLY_EXECUTION_MODES,
    ArtifactSaveRequest,
    AssetCategory,
    AttributionState,
    AuthorityClass,
    CallerKind,
    EvidenceQueueType,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    FieldStatus,
    JiuyanClaimEvidenceRecord,
    JiuyanEventEvidenceArtifact,
    JiuyanIndustryLogicEvidenceArtifact,
    JiuyanRejectedAttributionRecord,
    JyhfEventEvidenceArtifact,
    JyhfEventEvidenceRecord,
    M12AssetWritePort,
    M12DigestVerifierProtocol,
    OperationChannel,
    PayloadIntegrityCheckResult,
    ProducerAuthorityRef,
    RootMapEntry,
    SaveHandoverReceipt,
    SnapshotDomain,
    TripartiteTimestamps,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m05 import (
    ArtifactStatus,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    PublishEligibility,
    SaveStatus,
)


# ---------------------------------------------------------------------------
# Version, Module, Schema & Guard Constants (Contract §2.1 & §8)
# ---------------------------------------------------------------------------

CONTRACT_VERSION_DRAFT = "M06-v0.1-DRAFT"
CONTRACT_VERSION_FROZEN = "M06-v0.1"
M04_CONTRACT_VERSION_BOUND = "M04-v0.1-DRAFT"
M05_CONTRACT_VERSION_BOUND = "M05-v0.1.2"
M08_CONTRACT_VERSION_BOUND = "M08-v0.1.1"
M12_CONTRACT_VERSION_BOUND = "M12-v0.1"

M06_PRODUCER_MODULE = "M06"
M06_ARTIFACT_KIND = "INDUSTRY_LOGIC_EVALUATION"
M06_M_LEG_RULE_VERSION = "M06-RULES-v0.1"
DIGEST_SCHEMA_VERSION = "M06-DIGEST-v1"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
READ_SEMANTICS_PIT_REJECTED = "PIT_REJECTED"

# 阶段2研究隔离产物（13项批复第9/10项定 kind/自然键/四绑定；以下
# schema/rule 字面为工程定形，交付明文登记，不冒充 Owner 冻结判据）。
M06_RESEARCH_ARTIFACT_KIND = "INDUSTRY_LOGIC_RESEARCH_EVALUATION"
M06_RESEARCH_DIGEST_SCHEMA_VERSION = "M06-RESEARCH-DIGEST-v1"
M06_RESEARCH_EVIDENCE_SET_SCHEMA = "M06-RESEARCH-EVIDENCE-SET-v1"
M06_RESEARCH_RULE_VERSION = "M06-RESEARCH-RULES-v0.1"
M06_RESEARCH_DRAFT_ENVELOPE_SCHEMA = "M06-RESEARCH-DRAFT-ENVELOPE-v1"

# OPEN-M06-04: logic_type enum unfrozen -> non-terminal outputs strictly require "UNKNOWN"
LOGIC_TYPE_ENUM_FROZEN = False
LOGIC_TYPE_UNFROZEN_SLOT_VALUE = "UNKNOWN"

# OPEN-M06-09 & DEV-M06-02: sole legal grouping basis prior to deterministic event correlation key freeze
EVENT_GROUPING_BASIS_ROOT_ONLY = "VERIFIED_L1_ROOT_ONLY"

M04_TRACK_KEY_SLUGS: Mapping[str, str] = {
    "JYHF_EVENT_EVIDENCE": "jyhf-ev",
    "JIUYAN_EVENT_EVIDENCE": "jiuyan-ev",
    "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": "jiuyan-logic",
}

FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset(
    {"latest", "current", "newest", "head", "default", "*"}
)

# Forbidden market fields and raw unmapped text keys (Contract §2.1 & AP-R5a(a)-(d))
FORBIDDEN_MARKET_KEYS: frozenset[str] = frozenset(
    {
        "pct_chg",
        "change_pct",
        "limit_up",
        "limit_down",
        "consecutive_limit_up",
        "volume",
        "amount",
        "turnover_rate",
        "main_net_inflow",
        "large_order_net",
        "market_breadth",
        "kline_pattern",
        "m02_result",
        "m03_result",
        "m07_result",
        "effective_market_state",
    }
)

FORBIDDEN_RAW_DATA_KEYS: frozenset[str] = frozenset(
    {
        "raw_expound",
        "raw_news_text",
        "raw_jyhf_rows",
    }
)

FORBIDDEN_MARKET_OR_RAW_KEYS: frozenset[str] = (
    FORBIDDEN_MARKET_KEYS | FORBIDDEN_RAW_DATA_KEYS
)

# Forbidden S-leg authority self-declaration keys in request/extra_attributes (Contract §2.1 & DEV-M06-01)
FORBIDDEN_AUTHORITY_SELF_DECL_KEYS: frozenset[str] = frozenset(
    {
        "authorization_approved",
        "s_leg_authority_config",
        "s_leg_authority_grant",
        "s_leg_authority_verifier",
        "s_leg_authority_binding",
        "verified_grant",
        "owner_authorization_record_ref",
    }
)

# Registered OPEN-M06-01..10 from frozen Design v0.1.1 §9.2 & Contract v0.1 §8 (preserved verbatim)
M06_OPEN_ITEMS: tuple[tuple[str, str], ...] = (
    (
        "OPEN-M06-01",
        "OQ-18 remaining sub-item: formal quantitative belief-layer metric unfrozen; M06 outputs qualitative belief refs only with formal_belief_metric_frozen=False",
    ),
    (
        "OPEN-M06-02",
        "S-leg LLM call budget upper bound, timeout, and governance policy unfrozen (TBD); zero invented defaults",
    ),
    (
        "OPEN-M06-03",
        "Operational grading thresholds for logic_level (STRONG / MODERATE / WEAK) unfrozen (TBD); only four-value enum and WEAK unique triplet invariant enforced",
    ),
    (
        "OPEN-M06-04",
        "Authoritative logic_type enum and classification criteria unfrozen; LOGIC_TYPE_ENUM_FROZEN=False enforces logic_type=='UNKNOWN' on non-terminal outputs and rejects non-'UNKNOWN' drafts with FAILED",
    ),
    (
        "OPEN-M06-05",
        "Fast/slow line operational boundaries (major catalyst, minimum cross-day count) and default window rules (OQ-04) unfrozen; explicit EvaluationWindow required and ambiguous line_classification fails to UNKNOWN (PARTIAL)",
    ),
    (
        "OPEN-M06-06",
        "Operational sufficiency threshold for counter-evidence ('sufficient counter-evidence') unfrozen (TBD); FALSE strictly requires confirmed counter_evidence_refs + SUFFICIENT + rationale, else FAILED; insufficient evidence yields UNKNOWN",
    ),
    (
        "OPEN-M06-07",
        "S-leg approved producer authority whitelist, physical attestation store, and human-authority derivation approval boundary (O-07/OQ-27) unfrozen; Phase 1A defaults to NOT_ENABLED and requires trusted composition root assembly + signed/expiring verifier authentication (DEV-M06-01)",
    ),
    (
        "OPEN-M06-08",
        "WORKSHOP_SPECIFIED authorization credential format and M12 save domain boundary (RW vs CW) unfrozen; RW persistence for WORKSHOP_SPECIFIED fails closed with F10 M06_WORKSHOP_SAVE_POLICY_UNFROZEN",
    ),
    (
        "OPEN-M06-09",
        "M04 strong-typed fields aligned; deterministic cross-day event correlation key, semantic clustering algorithm, and cross-Root grouping criteria remain OPEN (DEV-M06-02: strict VERIFIED_L1_ROOT_ONLY grouping, multi_source_corroborated=False, single_source_only=True, corroboration status UNKNOWN)",
    ),
    (
        "OPEN-M06-10",
        "Phase 1A M-leg vs S-leg staging confirmation (Design §7) and M12 M06-DIGEST-v1 verifier registration gate (OPEN-M12-05) preserved",
    ),
)


# ---------------------------------------------------------------------------
# Downstream M08 & M12 Boundary Enums / DTOs
# Defined locally so M06 remains self-contained before core/contracts/m08.py
# and core/contracts/m12.py land (exact 1-to-1 match to M08 v0.1.1 & M12 v0.1).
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


@dataclass(frozen=True)
class M06LogicResultView:
    """Exact 25-field projection aligned 1-to-1 with M08 Contract v0.1.1 §2.2."""

    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    trade_date: date
    cutoff_at: datetime
    evaluation_window_end_date: date
    read_semantics: str
    scope_source_type: str
    m05_candidate_set_version: str | None
    representative_root_id: str
    member_root_ids: tuple[str, ...]
    m05_identity_classification: IdentityClassification | None
    mainline_id: str | None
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
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class HandoverEdgeRecord:
    """Immutable M12 handover edge record placeholder aligned with M12 Contract v0.1."""

    edge_id: str
    consumer_node_id: str
    producer_module: str
    artifact_kind: str
    requested_pinned_version_ref: str
    verdict: str
    reason_code: str | None = None


# ---------------------------------------------------------------------------
# M06 Unified Domain Enums (Contract §2.1)
# ---------------------------------------------------------------------------


class ScopeSourceType(str, Enum):
    M05_CANDIDATE = "M05_CANDIDATE"
    M12_LIVE_MAINLINE = "M12_LIVE_MAINLINE"
    WORKSHOP_SPECIFIED = "WORKSHOP_SPECIFIED"


class M04EvidenceTrack(str, Enum):
    """Aligned with M04 Contract v0.1 three independent evidence artifacts."""

    JYHF_EVENT_EVIDENCE = "JYHF_EVENT_EVIDENCE"
    JIUYAN_EVENT_EVIDENCE = "JIUYAN_EVENT_EVIDENCE"
    JIUYAN_INDUSTRY_LOGIC_EVIDENCE = "JIUYAN_INDUSTRY_LOGIC_EVIDENCE"


class PinnedReadStatus(str, Enum):
    """Narrowed 3-state enum for explicit pinned read ports (string-compatible with ArtifactStatus)."""

    COMPLETE = "COMPLETE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class SlegAuthorityKind(str, Enum):
    """Controlled S-leg authority kind; Phase 1A defaults to NOT_ENABLED (OPEN-M06-07)."""

    NOT_ENABLED = "NOT_ENABLED"
    APPROVED_MODEL = "APPROVED_MODEL"
    CONTROLLED_RULE = "CONTROLLED_RULE"
    HUMAN_AUTHORITY = "HUMAN_AUTHORITY"


class SlegAuthorizationVerificationStatus(str, Enum):
    """Closed verification status from authenticated independent S-leg authority verifier."""

    VERIFIED_APPROVED = "VERIFIED_APPROVED"
    NOT_ENABLED = "NOT_ENABLED"
    UNVERIFIED = "UNVERIFIED"
    REVOKED_OR_REJECTED = "REVOKED_OR_REJECTED"
    VERIFIER_UNAVAILABLE = "VERIFIER_UNAVAILABLE"


class RootMatchRole(str, Enum):
    REPRESENTATIVE_ROOT = "REPRESENTATIVE_ROOT"
    MEMBER_ROOT = "MEMBER_ROOT"


class EvidencePolarity(str, Enum):
    SUPPORTING = "SUPPORTING"
    COUNTER = "COUNTER"
    NEUTRAL_CONTEXT = "NEUTRAL_CONTEXT"
    CONFLICTING = "CONFLICTING"


class RejectionStage(str, Enum):
    NONE = "NONE"
    PRECHECK_ADMISSION = "PRECHECK_ADMISSION"
    EVIDENCE_READ_AND_MATCH = "EVIDENCE_READ_AND_MATCH"
    S_LEG_AUTHORIZATION = "S_LEG_AUTHORIZATION"
    S_LEG_EXECUTION = "S_LEG_EXECUTION"
    INVARIANT_VALIDATION = "INVARIANT_VALIDATION"
    M12_SAVE_HANDOVER = "M12_SAVE_HANDOVER"


# Canonical 9 legal triplets out of the 48-cell Cartesian product (Proof A)
LEGAL_TRIPLETS: frozenset[tuple[LogicState, LogicLevel, LineClassification]] = frozenset(
    {
        # TRUE (7 legal cells: 1, 2, 4, 5, 6, 8, 11)
        (LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE),
        (LogicState.TRUE, LogicLevel.STRONG, LineClassification.SLOW_LINE),
        (LogicState.TRUE, LogicLevel.STRONG, LineClassification.UNKNOWN),
        (LogicState.TRUE, LogicLevel.MODERATE, LineClassification.FAST_LINE),
        (LogicState.TRUE, LogicLevel.MODERATE, LineClassification.SLOW_LINE),
        (LogicState.TRUE, LogicLevel.MODERATE, LineClassification.UNKNOWN),
        (LogicState.TRUE, LogicLevel.WEAK, LineClassification.WEAK_LOGIC_CANDIDATE),
        # FALSE (1 conditional legal cell: 32; requires sufficient confirmed counter-evidence)
        (LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN),
        # UNKNOWN (1 legal cell: 48)
        (LogicState.UNKNOWN, LogicLevel.UNKNOWN, LineClassification.UNKNOWN),
    }
)


# ---------------------------------------------------------------------------
# Upstream Read Port DTOs & Protocol (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PinnedM04TrackReadResult:
    """Single-day, single-track pinned M04 artifact read projection."""

    track: M04EvidenceTrack
    trade_date: date
    read_status: PinnedReadStatus
    save_status: SaveStatus | None
    pinned_version_ref: str | None
    artifact: (
        JyhfEventEvidenceArtifact
        | JiuyanEventEvidenceArtifact
        | JiuyanIndustryLogicEvidenceArtifact
        | None
    )
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM05CandidateReadResult:
    """Source 1 (M05_CANDIDATE) pinned FixedCandidateSet read projection."""

    read_status: PinnedReadStatus
    save_status: SaveStatus | None
    pinned_version_ref: str | None
    candidate_set: FixedCandidateSet | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class LiveMainlineScopeRecord:
    """Source 2 (M12_LIVE_MAINLINE) RS-05 LIVE_SCOPE formal live scope projection."""

    mainline_id: str
    scope_version: str
    representative_root_id: str
    member_root_ids: tuple[str, ...]
    l1_verification_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class LiveMainlineScopeReadResult:
    """M12 RS-05 LIVE_SCOPE single-mainline read projection (bypasses AP-R4 new-candidate gate)."""

    read_status: ArtifactStatus
    echoed_snapshot_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    is_verified_legal_empty: bool | None
    record: LiveMainlineScopeRecord | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class WorkshopL1ProofReadResult:
    """Source 3 (WORKSHOP_SPECIFIED) M04 RC-01(M) official L1 eligibility proof projection."""

    read_status: ArtifactStatus
    directory_view: DirectorySnapshotView | None
    entries: tuple[RootMapEntry, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


class M06UpstreamReadPort(Protocol):
    """Sole authorized upstream read-only port for M06 (no get_latest_*, no raw DB, no market fields)."""

    def read_pinned_m04_track(
        self,
        *,
        track: M04EvidenceTrack,
        trade_date: date,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM04TrackReadResult: ...

    def read_pinned_m05_candidate_set(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM05CandidateReadResult: ...

    def read_live_mainline_scope(
        self,
        *,
        mainline_id: str,
        snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> LiveMainlineScopeReadResult: ...

    def verify_workshop_l1_roots(
        self,
        *,
        member_root_ids: Sequence[str],
        l1_verification_refs: Sequence[str],
        cutoff_at: datetime,
        purpose: str,
    ) -> WorkshopL1ProofReadResult: ...


# ---------------------------------------------------------------------------
# Trusted Composition Root, S-Leg Authority Verification & Semantic Port (Contract §2.2 & DEV-M06-01)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TrustedSlegVerifierIdentity:
    """Authenticated S-leg verifier implementation identity registered by trusted composition root."""

    verifier_impl_id: str
    verifier_impl_version: str
    attestation_ref: str


@dataclass(frozen=True)
class VerifiedSlegAuthorityGrant:
    """S-leg authority grant bound solely inside ControlledM06Evaluator by trusted composition root."""

    authority_kind: SlegAuthorityKind = SlegAuthorityKind.NOT_ENABLED
    authority_id: str | None = None
    authority_version: str | None = None
    rule_version: str | None = None
    owner_authorization_record_ref: str | None = None
    verification_status: SlegAuthorizationVerificationStatus = (
        SlegAuthorizationVerificationStatus.NOT_ENABLED
    )
    max_calls_per_object: int | None = None  # OPEN-M06-02 (TBD)
    timeout_seconds: float | None = None  # OPEN-M06-02 (TBD)


@dataclass(frozen=True)
class SlegAuthorityVerificationResult:
    """Result from authenticated independent S-leg authority verification port."""

    verification_status: SlegAuthorizationVerificationStatus
    verified_grant: VerifiedSlegAuthorityGrant | None = None
    verifier_identity: TrustedSlegVerifierIdentity | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M06SlegAuthorityVerificationPort(Protocol):
    """Independent S-leg authority verification port; duck-typed unregistered implementations are rejected."""

    @property
    def verifier_identity(self) -> TrustedSlegVerifierIdentity: ...

    def verify_s_leg_authority(
        self,
        *,
        injected_grant: VerifiedSlegAuthorityGrant,
        trade_date: date,
        cutoff_at: datetime,
        purpose: str,
    ) -> SlegAuthorityVerificationResult: ...


@dataclass(frozen=True)
class TrustedSlegAuthorityBinding:
    """Immutable internal S-leg authority binding assembled exclusively by trusted composition root."""

    assembler_principal: VerifiedCallerPrincipal
    grant: VerifiedSlegAuthorityGrant
    verifier: M06SlegAuthorityVerificationPort
    registered_verifier_identity: TrustedSlegVerifierIdentity


@dataclass(frozen=True)
class EvidencePolarityAssessment:
    """Post-S-leg per-evidence polarity assessment (never embedded into M-leg pre-built timeline)."""

    evidence_ref_id: str
    polarity: EvidencePolarity


@dataclass(frozen=True)
class EvaluationWindow:
    """Explicit trading-date evaluation window (OQ-04; implicit default window forbidden)."""

    start_date: date
    end_date: date
    trading_dates: tuple[date, ...]


@dataclass(frozen=True)
class DailyM04PinnedRefs:
    """Single-day explicit pinned refs for all three M04 evidence tracks."""

    trade_date: date
    jyhf_event_ref: str
    jiuyan_event_ref: str
    jiuyan_industry_logic_ref: str


@dataclass(frozen=True)
class LegalResearchScopeRef:
    """Explicit legal fixed research scope reference (mutually exclusive across 3 sources)."""

    scope_source_type: ScopeSourceType
    scope_version: str
    representative_root_id: str
    member_root_ids: tuple[str, ...]
    mainline_id: str | None = None
    m05_pinned_version_ref: str | None = None
    m05_candidate_set_version: str | None = None
    m05_identity_classification: IdentityClassification | None = None
    m12_live_snapshot_version: str | None = None
    l1_verification_refs: tuple[str, ...] = ()
    workshop_authorization_ref: str | None = None


@dataclass(frozen=True)
class IndustryLogicEvalRequest:
    """Single-object evaluation request DTO (structurally forbids market fields & S-leg self-declaration)."""

    trade_date: date
    cutoff_at: datetime
    evaluation_window: EvaluationWindow
    scope_ref: LegalResearchScopeRef
    m04_pinned_refs_by_date: tuple[DailyM04PinnedRefs, ...]
    run_id: str
    purpose: str
    read_semantics: str = READ_SEMANTICS_PHASE1A
    strict_pit: bool = False
    m_leg_rule_version: str = M06_M_LEG_RULE_VERSION
    contract_version: str = CONTRACT_VERSION_DRAFT
    evaluation_version: str | None = None
    persist_to_m12: bool = True
    extra_attributes: Mapping[str, object] | None = None


@dataclass(frozen=True)
class ConfirmedEvidenceRef:
    """Confirmed evidence pool immutable traceable reference (confirmed M04 records only)."""

    evidence_ref_id: str
    source_track: M04EvidenceTrack
    trade_date: date
    m04_pinned_version_ref: str
    source_record_id: str
    verified_l1_root_id: str
    match_role: RootMatchRole
    batch_id: str | None
    span_start: int | None
    span_end: int | None
    span_quoted_text: str | None
    source_visible_at_utc: str | None
    source_visible_at_status: FieldStatus
    captured_at_utc: str | None
    captured_at_status: FieldStatus
    imported_at_utc: str | None
    imported_at_status: FieldStatus

    def __post_init__(self) -> None:
        if (
            self.source_visible_at_status is not FieldStatus.VALID
            and self.source_visible_at_utc is not None
        ):
            raise ValueError(
                "ConfirmedEvidenceRef.source_visible_at_utc must be None when status != VALID"
            )
        if (
            self.captured_at_status is not FieldStatus.VALID
            and self.captured_at_utc is not None
        ):
            raise ValueError(
                "ConfirmedEvidenceRef.captured_at_utc must be None when status != VALID"
            )


@dataclass(frozen=True)
class IsolatedAuditEvidenceRef:
    """Candidate and rejected diagnostic isolated pool record (never enters formal judgment)."""

    audit_ref_id: str
    source_track: M04EvidenceTrack
    trade_date: date
    m04_pinned_version_ref: str
    source_record_id: str
    origin_pool: str
    reason_code: str | None
    not_used_in_formal_judgment: bool = True

    def __post_init__(self) -> None:
        if self.not_used_in_formal_judgment is not True:
            raise ValueError(
                "IsolatedAuditEvidenceRef.not_used_in_formal_judgment must always be True"
            )


@dataclass(frozen=True)
class TimelineEventEntry:
    """M-leg pre-built deterministic fact timeline entry (structurally zero polarity/S-leg fields)."""

    trade_date: date
    evidence_ref_id: str
    source_track: M04EvidenceTrack
    verified_l1_root_id: str
    match_role: RootMatchRole
    intraday_order_known: bool


@dataclass(frozen=True)
class CrossDayEventGroup:
    """M-leg deterministic Root-level fact group (OPEN-M06-09 & DEV-M06-02).

    Under VERIFIED_L1_ROOT_ONLY (before deterministic event correlation key freeze):
    - Strictly groups by a single verified_l1_root_id (no cross-Root merging);
    - Same-Root records across multiple M04 tracks NEVER prove same-event multi-source corroboration;
    - multi_source_corroborated is strictly False; single_source_only is strictly True (meaning uncorroborated);
    - corroboration_status property explicitly reports FieldStatus.UNKNOWN.
    """

    group_id: str
    grouping_key: str
    grouping_basis: str
    verified_l1_root_ids: tuple[str, ...]
    event_dates: tuple[date, ...]
    evidence_ref_ids: tuple[str, ...]
    multi_source_corroborated: bool
    single_source_only: bool

    def __post_init__(self) -> None:
        if self.multi_source_corroborated == self.single_source_only:
            raise ValueError(
                "multi_source_corroborated and single_source_only must be mutually exclusive"
            )
        if self.grouping_basis == EVENT_GROUPING_BASIS_ROOT_ONLY:
            if len(self.verified_l1_root_ids) != 1:
                raise ValueError(
                    "VERIFIED_L1_ROOT_ONLY group must contain exactly one verified_l1_root_id"
                )
            if self.multi_source_corroborated is not False or self.single_source_only is not True:
                raise ValueError(
                    "DEV-M06-02 / OPEN-M06-09: VERIFIED_L1_ROOT_ONLY cannot assert multi_source_corroborated=True"
                )

    @property
    def corroboration_status(self) -> FieldStatus:
        """Explicit tri-state disclosure (DEV-M06-02): UNKNOWN prior to OPEN-M06-09 freeze."""

        if self.grouping_basis == EVENT_GROUPING_BASIS_ROOT_ONLY:
            return FieldStatus.UNKNOWN
        return FieldStatus.VALID


@dataclass(frozen=True)
class CrossDayLogicTimeline:
    """M-leg deterministic cross-day timeline and Root-level fact collection (owned solely by M06)."""

    timeline_ref: str
    window_start_date: date
    window_end_date: date
    timeline_entries: tuple[TimelineEventEntry, ...]
    cross_day_event_groups: tuple[CrossDayEventGroup, ...]
    active_confirmed_days: int
    first_confirmed_date: date | None
    latest_confirmed_date: date | None
    window_gap_dates: tuple[date, ...]
    has_intraday_time_precision_gap: bool
    confirmed_evidence_empty: bool


@dataclass(frozen=True)
class ConflictAndCandidateAudit:
    """Physical isolation container separating pro/con conflict & candidate/rejected records from confirmed pool."""

    has_pro_con_conflict: bool
    conflict_summary: str | None
    isolated_candidate_refs: tuple[IsolatedAuditEvidenceRef, ...]
    isolated_rejected_refs: tuple[IsolatedAuditEvidenceRef, ...]
    isolated_from_confirmed_pool: bool = True

    def __post_init__(self) -> None:
        if self.isolated_from_confirmed_pool is not True:
            raise ValueError(
                "ConflictAndCandidateAudit.isolated_from_confirmed_pool must always be True"
            )


@dataclass(frozen=True)
class SlegEvaluationInput:
    """Pure industry-evidence context delivered to S-leg (zero market fields, zero raw text)."""

    trade_date: date
    cutoff_at: datetime
    evaluation_window: EvaluationWindow
    scope_ref: LegalResearchScopeRef
    confirmed_evidence_catalog: tuple[ConfirmedEvidenceRef, ...]
    timeline: CrossDayLogicTimeline
    isolated_audit_context: ConflictAndCandidateAudit
    verified_authority: VerifiedSlegAuthorityGrant


@dataclass(frozen=True)
class SlegSemanticDraft:
    """Unvalidated S-leg semantic draft; always forced through M-leg C5 invariant gate."""

    status: ArtifactStatus
    logic_state: LogicState | None
    logic_level: LogicLevel | None
    line_classification: LineClassification | None
    logic_type: str | None
    evidence_polarity_assessments: tuple[EvidencePolarityAssessment, ...] = ()
    supporting_evidence_refs: tuple[str, ...] = ()
    counter_evidence_refs: tuple[str, ...] = ()
    counter_evidence_sufficiency: CounterEvidenceSufficiency | None = None
    counter_evidence_sufficiency_rationale: str | None = None
    has_pro_con_conflict: bool = False
    conflict_summary: str | None = None
    drivers_and_cohesion: str | None = None
    causality_summary: str | None = None
    reasoning_summary: str | None = None
    line_classification_rationale: str | None = None
    calls_consumed: int = 0
    diagnostics: tuple[Diagnostic, ...] = ()


class M06SemanticEvalPort(Protocol):
    """Controlled S-leg semantic evaluation port (invoked only after trusted assembly & verification)."""

    def evaluate_industry_logic_semantics(
        self,
        *,
        eval_input: SlegEvaluationInput,
    ) -> SlegSemanticDraft: ...


@dataclass(frozen=True)
class QualitativeBeliefOutput:
    """AP-R24 qualitative belief-layer representation (zero invented OQ-18 numeric belief scores)."""

    belief_layer_qualitative_refs: tuple[str, ...]
    drivers_and_cohesion: str | None
    causality_summary: str | None
    reasoning_summary: str | None
    line_classification_rationale: str | None
    formal_belief_metric_frozen: bool = False

    def __post_init__(self) -> None:
        if self.formal_belief_metric_frozen is not False:
            raise ValueError(
                "QualitativeBeliefOutput.formal_belief_metric_frozen must always be False (OPEN-M06-01)"
            )


@dataclass(frozen=True)
class TrackCoverageSummary:
    source_track: M04EvidenceTrack
    window_track_status: ArtifactStatus
    usable_days_count: int
    gap_dates: tuple[date, ...]
    confirmed_matched_count: int
    isolated_candidate_count: int
    isolated_rejected_count: int


@dataclass(frozen=True)
class EvidenceCoverageAudit:
    track_summaries: tuple[TrackCoverageSummary, ...]
    usable_track_count: int
    representative_root_hit_count: int
    member_root_hit_count: int
    window_gap_dates: tuple[date, ...]
    has_source_visible_time_unknown: bool
    has_captured_time_unknown: bool
    has_non_blocking_gap: bool


@dataclass(frozen=True)
class RejectionInfo:
    is_rejected: bool
    stage: RejectionStage
    reason_codes: tuple[str, ...]
    detail: str | None = None


@dataclass(frozen=True)
class StageStatusAudit:
    """Independent per-stage status audit (stages never overwrite one another)."""

    admission_status: ArtifactStatus
    evidence_timeline_status: ArtifactStatus
    s_leg_status: ArtifactStatus
    validation_gate_status: ArtifactStatus


@dataclass(frozen=True)
class SlegProducerAuthorityMeta:
    """Verified S-leg authority metadata; defaults to NOT_ENABLED with None refs when unverified."""

    authority_kind: SlegAuthorityKind
    authority_id: str | None = None
    authority_version: str | None = None
    owner_authorization_record_ref: str | None = None
    calls_consumed: int = 0


@dataclass(frozen=True)
class IndustryLogicEvaluationResult:
    """Immutable single-object M06 core artifact (31 preimage keys + content_digest + outer publish_eligibility)."""

    artifact_kind: str
    evaluation_version: str
    trade_date: date
    cutoff_at: datetime
    evaluation_window: EvaluationWindow
    scope_ref: LegalResearchScopeRef
    m04_pinned_refs: tuple[str, ...]
    read_semantics: str
    contract_version: str
    m_leg_rule_version: str
    s_leg_producer_authority: SlegProducerAuthorityMeta
    logic_state: LogicState | None
    logic_level: LogicLevel | None
    line_classification: LineClassification | None
    logic_type: str | None
    supporting_evidence_refs: tuple[str, ...]
    counter_evidence_refs: tuple[str, ...]
    counter_evidence_sufficiency: CounterEvidenceSufficiency | None
    counter_evidence_sufficiency_rationale: str | None
    evidence_polarity_assessments: tuple[EvidencePolarityAssessment, ...]
    confirmed_evidence_catalog: tuple[ConfirmedEvidenceRef, ...]
    conflict_and_candidate_audit: ConflictAndCandidateAudit
    timeline: CrossDayLogicTimeline | None
    qualitative_belief: QualitativeBeliefOutput
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    rejection_info: RejectionInfo
    evidence_coverage_audit: EvidenceCoverageAudit | None
    stage_statuses: StageStatusAudit
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != M06_ARTIFACT_KIND:
            raise ValueError(
                f"IndustryLogicEvaluationResult.artifact_kind must be {M06_ARTIFACT_KIND!r}"
            )
        if self.read_semantics not in (READ_SEMANTICS_PHASE1A, READ_SEMANTICS_PIT_REJECTED):
            raise ValueError(
                f"read_semantics must be CURRENT_READ or PIT_REJECTED, got {self.read_semantics!r}"
            )
        if self.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
            raise ValueError(
                "digest_publish_eligibility must never be NOT_PUBLISHED"
            )
        if (
            self.publish_eligibility is not PublishEligibility.NOT_PUBLISHED
            and self.publish_eligibility is not self.digest_publish_eligibility
        ):
            raise ValueError(
                "publish_eligibility must equal digest_publish_eligibility unless overwritten to NOT_PUBLISHED"
            )
        # Terminal / F6b vs non-terminal triplet & logic_type invariants (Contract §2.4(3)-(7))
        is_terminal_no_triplet = self.artifact_status in (
            ArtifactStatus.BLOCKED,
            ArtifactStatus.FAILED,
            ArtifactStatus.NOT_EVALUABLE,
        ) or (
            self.artifact_status is ArtifactStatus.UNKNOWN
            and self.logic_state is None
            and self.stage_statuses.s_leg_status is ArtifactStatus.NOT_EVALUABLE
        )
        if is_terminal_no_triplet:
            if not (
                self.logic_state is None
                and self.logic_level is None
                and self.line_classification is None
                and self.logic_type is None
            ):
                raise ValueError(
                    "Terminal / F6b IndustryLogicEvaluationResult must have all triplet fields and logic_type set to None"
                )
        else:
            triplet = (self.logic_state, self.logic_level, self.line_classification)
            if triplet not in LEGAL_TRIPLETS:
                raise ValueError(
                    f"Non-terminal triplet {triplet!r} is not in the 9 legal cells of the 48-cell space"
                )
            if not LOGIC_TYPE_ENUM_FROZEN and self.logic_type != LOGIC_TYPE_UNFROZEN_SLOT_VALUE:
                raise ValueError(
                    f"While OPEN-M06-04 is open, non-terminal logic_type must be {LOGIC_TYPE_UNFROZEN_SLOT_VALUE!r}, got {self.logic_type!r}"
                )
            confirmed_ids = {c.evidence_ref_id for c in self.confirmed_evidence_catalog}
            isolated_ids = {
                r.audit_ref_id for r in self.conflict_and_candidate_audit.isolated_candidate_refs
            } | {
                r.audit_ref_id for r in self.conflict_and_candidate_audit.isolated_rejected_refs
            }
            if self.logic_state is LogicState.TRUE:
                if len(self.supporting_evidence_refs) < 1:
                    raise ValueError(
                        "TRUE logic_state requires at least 1 confirmed supporting_evidence_ref"
                    )
            if self.logic_state is LogicState.FALSE:
                if (
                    len(self.counter_evidence_refs) < 1
                    or self.counter_evidence_sufficiency is not CounterEvidenceSufficiency.SUFFICIENT
                    or self.counter_evidence_sufficiency_rationale is None
                    or self.counter_evidence_sufficiency_rationale.strip() == ""
                ):
                    raise ValueError(
                        "FALSE logic_state requires confirmed counter_evidence_refs, SUFFICIENT, and non-blank rationale"
                    )
            for ref in self.supporting_evidence_refs:
                if ref not in confirmed_ids or ref in isolated_ids:
                    raise ValueError(
                        f"supporting_evidence_ref {ref!r} violates confirmed-pool closure or isolation"
                    )
            for ref in self.counter_evidence_refs:
                if ref not in confirmed_ids or ref in isolated_ids:
                    raise ValueError(
                        f"counter_evidence_ref {ref!r} violates confirmed-pool closure or isolation"
                    )


# ---------------------------------------------------------------------------
# 阶段2研究隔离产物 DTO（与正式确认池分命名空间，永不进 M08 正式消费）
# ---------------------------------------------------------------------------

_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class ResearchEvidenceRef:
    """可引证研究证据：仅 root 命中、span COMPLETE、带 claim_text 的
    UNIQUE_CANDIDATE 候选记录。claim_text 本体不重复落研究产物，靠
    M04 pinned ref + claim_id + span 回读复核；claim_text_sha256 绑内容。"""

    evidence_ref_id: str  # research: 命名空间
    source_track: M04EvidenceTrack
    trade_date: date
    m04_pinned_version_ref: str
    m04_content_digest: str
    claim_id: str
    batch_id: str
    group_index: int
    member_index: int
    stock_id: str
    verified_l1_root_id: str
    match_role: RootMatchRole
    attribution_state: AttributionState
    official_member_subject_keys: tuple[str, ...]
    claim_text_sha256: str
    span_start: int | None
    span_end: int | None
    span_matched_text: str | None
    timestamps: TripartiteTimestamps
    producer_authority: ProducerAuthorityRef

    def __post_init__(self) -> None:
        if not self.evidence_ref_id.startswith("research:"):
            raise ValueError("ResearchEvidenceRef.evidence_ref_id must use research: namespace")
        if self.attribution_state is not AttributionState.UNIQUE_CANDIDATE:
            raise ValueError(
                "citable research evidence is UNIQUE_CANDIDATE only; "
                "ATTRIBUTED belongs to the formal pool, other states are audit-only"
            )
        if not _SHA256_HEX_RE.fullmatch(self.claim_text_sha256 or ""):
            raise ValueError("claim_text_sha256 must be lowercase SHA-256 hex")


@dataclass(frozen=True)
class ResearchAuditRef:
    """研究审计目录项（拒识/未确认），draft 不可引证。"""

    audit_ref_id: str  # research-audit: 命名空间
    source_track: M04EvidenceTrack
    trade_date: date
    m04_pinned_version_ref: str
    source_record_id: str
    attribution_state: AttributionState | None
    reason_code: str | None
    not_citable_in_research_judgment: bool = True

    def __post_init__(self) -> None:
        if not self.audit_ref_id.startswith("research-audit:"):
            raise ValueError("ResearchAuditRef.audit_ref_id must use research-audit: namespace")
        if self.not_citable_in_research_judgment is not True:
            raise ValueError("ResearchAuditRef.not_citable_in_research_judgment must always be True")


@dataclass(frozen=True)
class JiuyanSourceShaVerification:
    """受控原文口复核记录（批复第7项口径：prep.source_sha256 与重读批头
    精确相等 + 头计数=组/成员行数 + batch/日期/committed 三绑定；
    jsonb 已失原字节形，不宣称源文件字节级复算）。"""

    trade_date: date
    batch_id: str
    prep_source_sha256: str
    reread_batch_source_sha256: str
    declared_group_count: int
    actual_group_count: int
    declared_member_count: int
    actual_member_count: int
    committed: bool

    def __post_init__(self) -> None:
        if self.prep_source_sha256 != self.reread_batch_source_sha256:
            raise ValueError("Jiuyan source SHA mismatch: prep != reread batch head")
        if self.declared_group_count != self.actual_group_count:
            raise ValueError("CONFLICT_DECLARED_COUNTS: group count")
        if self.declared_member_count != self.actual_member_count:
            raise ValueError("CONFLICT_DECLARED_COUNTS: member count")
        if self.committed is not True:
            raise ValueError("Jiuyan batch must be committed")


@dataclass(frozen=True)
class IndustryLogicResearchEvaluation:
    """阶段2研究判定独立隔离产物（批复第9项）。

    同 CORE_AUTHORITATIVE 存储类别 + 独立 kind/自然键命名空间；类别是
    存储面，不代表正式确认。恒 WITHHELD，永不进 M08 正式消费。draft
    唯一形状 SlegSemanticDraft，四绑定（文件 SHA-256 + 证据 ref 集摘要
    + 窗口 + scope）在本 DTO 与载入层承载。正式未保存（如 F5）时
    formal_pinned_version_ref=None，不造正式 ref。
    """

    artifact_kind: str
    trade_date: date
    cutoff_at: datetime
    evaluation_window: EvaluationWindow
    scope_ref: LegalResearchScopeRef
    m04_pinned_refs: tuple[str, ...]
    formal_evaluation_version: str | None
    formal_artifact_status: ArtifactStatus
    formal_pinned_version_ref: str | None
    research_evidence_catalog: tuple[ResearchEvidenceRef, ...]
    research_audit_catalog: tuple[ResearchAuditRef, ...]
    evidence_ref_set_digest: str
    evidence_ref_set_schema: str
    draft: SlegSemanticDraft
    draft_file_sha256: str
    judge_id: str
    judge_rule_version: str
    source_sha_verifications: tuple[JiuyanSourceShaVerification, ...]
    read_semantics: str
    contract_version: str
    rule_version: str
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str
    digest_schema_version: str = M06_RESEARCH_DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != M06_RESEARCH_ARTIFACT_KIND:
            raise ValueError(f"artifact_kind must be {M06_RESEARCH_ARTIFACT_KIND!r}")
        if self.read_semantics != READ_SEMANTICS_PHASE1A:
            raise ValueError("research read_semantics must be CURRENT_READ")
        if self.contract_version != CONTRACT_VERSION_FROZEN:
            raise ValueError(
                f"research contract_version must be frozen {CONTRACT_VERSION_FROZEN!r}; "
                "DRAFT rejected (stage-2 registration)"
            )
        if self.digest_schema_version != M06_RESEARCH_DIGEST_SCHEMA_VERSION:
            raise ValueError("research digest_schema_version mismatch")
        if self.evidence_ref_set_schema != M06_RESEARCH_EVIDENCE_SET_SCHEMA:
            raise ValueError("research evidence_ref_set_schema mismatch")
        if self.scope_ref.scope_source_type is not ScopeSourceType.M05_CANDIDATE:
            raise ValueError("stage-2 research scope is M05_CANDIDATE only; Live/workshop not touched")
        if type(self.draft) is not SlegSemanticDraft:
            raise ValueError("draft must be exactly SlegSemanticDraft")
        if self.artifact_status not in (ArtifactStatus.PARTIAL, ArtifactStatus.UNKNOWN):
            raise ValueError("research artifact_status is PARTIAL (draft COMPLETE) or UNKNOWN only")
        if (
            self.digest_publish_eligibility is not PublishEligibility.WITHHELD
            or self.publish_eligibility is not PublishEligibility.WITHHELD
        ):
            raise ValueError("research product is always WITHHELD; never publishable")
        for label, value in (
            ("draft_file_sha256", self.draft_file_sha256),
            ("evidence_ref_set_digest", self.evidence_ref_set_digest),
        ):
            if not _SHA256_HEX_RE.fullmatch(value or ""):
                raise ValueError(f"{label} must be lowercase SHA-256 hex")
        if not (self.judge_id or "").strip() or not (self.judge_rule_version or "").strip():
            raise ValueError("judge_id / judge_rule_version must be non-blank")
        citable = {r.evidence_ref_id for r in self.research_evidence_catalog}
        audit = {r.audit_ref_id for r in self.research_audit_catalog}
        if len(citable) != len(self.research_evidence_catalog):
            raise ValueError("duplicate research evidence_ref_id")
        if citable & audit:
            raise ValueError("research citable/audit namespaces overlap")
        for ref in (*self.draft.supporting_evidence_refs, *self.draft.counter_evidence_refs):
            if ref not in citable:
                raise ValueError(f"draft cites non-citable research ref {ref!r}")


@dataclass(frozen=True)
class M06HandoverReceipt:
    """100% isomorphic to M12 Contract v0.1 SaveHandoverReceipt."""

    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    idempotent_reused: bool = False
    error_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M06M12HandoverPort(Protocol):
    """Append-only core research write port (adapts M12AssetWritePort.save_artifact, RW)."""

    def save_industry_logic_result(
        self,
        result: IndustryLogicEvaluationResult,
        *,
        m12_context: ExecutionContext,
        evidence_refs: tuple[EvidenceRef, ...],
        upstream_pinned_refs: tuple[str, ...],
        handover_edges: tuple[HandoverEdgeRecord, ...] = (),
        parent_version_ref: str | None = None,
    ) -> M06HandoverReceipt: ...


@dataclass(frozen=True)
class IndustryLogicEvalRunOutput:
    """Single-object evaluation run output DTO."""

    result: IndustryLogicEvaluationResult | None
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class IndustryLogicBatchEvalRequest:
    """Batch multi-object isolated evaluation request DTO."""

    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    targets: tuple[IndustryLogicEvalRequest, ...]


@dataclass(frozen=True)
class IndustryLogicBatchEvalRunOutput:
    """Batch multi-object evaluation run output DTO."""

    run_id: str
    trade_date: date
    cutoff_at: datetime
    batch_status: ArtifactStatus
    job_status: ArtifactStatus
    results: tuple[IndustryLogicEvalRunOutput, ...]
    batch_diagnostics: tuple[Diagnostic, ...] = ()


class ControlledM06Evaluator(Protocol):
    """Controlled M06 evaluation entrypoint assembled exclusively by trusted composition root.

    Public methods never expose s_leg_authority_grant or s_leg_authority_verifier parameters.
    """

    def evaluate_industry_logic(
        self,
        request: IndustryLogicEvalRequest,
        *,
        m12_context: ExecutionContext | None = None,
        parent_version_ref: str | None = None,
    ) -> IndustryLogicEvalRunOutput: ...

    def evaluate_industry_logic_batch(
        self,
        request: IndustryLogicBatchEvalRequest,
        *,
        m12_context: ExecutionContext | None = None,
    ) -> IndustryLogicBatchEvalRunOutput: ...


__all__ = [
    "ResearchEvidenceRef",
    "ResearchAuditRef",
    "ProducerAuthorityRef",
    "M06_RESEARCH_RULE_VERSION",
    "M06_RESEARCH_EVIDENCE_SET_SCHEMA",
    "M06_RESEARCH_DRAFT_ENVELOPE_SCHEMA",
    "M06_RESEARCH_DIGEST_SCHEMA_VERSION",
    "M06_RESEARCH_ARTIFACT_KIND",
    "JiuyanSourceShaVerification",
    "IndustryLogicResearchEvaluation",
    "DirectorySnapshotView",
    "ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND",
    "ArtifactSaveRequest",
    "ArtifactStatus",
    "AssetCategory",
    "AttributionState",
    "AuthorityClass",
    "CONTRACT_VERSION_DRAFT",
    "CONTRACT_VERSION_FROZEN",
    "CallerKind",
    "ConfirmedEvidenceRef",
    "ConflictAndCandidateAudit",
    "ControlledM06Evaluator",
    "CounterEvidenceSufficiency",
    "CrossDayEventGroup",
    "CrossDayLogicTimeline",
    "DIGEST_SCHEMA_VERSION",
    "DailyM04PinnedRefs",
    "Diagnostic",
    "DownstreamDispatchEligibility",
    "EVENT_GROUPING_BASIS_ROOT_ONLY",
    "EvaluationWindow",
    "EvidenceCoverageAudit",
    "EvidencePolarity",
    "EvidencePolarityAssessment",
    "EvidenceQueueType",
    "EvidenceRef",
    "ExecutionContext",
    "ExecutionMode",
    "FORBIDDEN_AUTHORITY_SELF_DECL_KEYS",
    "FORBIDDEN_IMPLICIT_VERSION_TOKENS",
    "FORBIDDEN_MARKET_KEYS",
    "FORBIDDEN_MARKET_OR_RAW_KEYS",
    "FORBIDDEN_RAW_DATA_KEYS",
    "FieldStatus",
    "FixedCandidateSet",
    "HandoverEdgeRecord",
    "IdentityClassification",
    "IndustryLogicBatchEvalRequest",
    "IndustryLogicBatchEvalRunOutput",
    "IndustryLogicEvalRequest",
    "IndustryLogicEvalRunOutput",
    "IndustryLogicEvaluationResult",
    "IsolatedAuditEvidenceRef",
    "JiuyanClaimEvidenceRecord",
    "JiuyanEventEvidenceArtifact",
    "JiuyanIndustryLogicEvidenceArtifact",
    "JiuyanRejectedAttributionRecord",
    "JyhfEventEvidenceArtifact",
    "JyhfEventEvidenceRecord",
    "LEGAL_TRIPLETS",
    "LOGIC_TYPE_ENUM_FROZEN",
    "LOGIC_TYPE_UNFROZEN_SLOT_VALUE",
    "LegalResearchScopeRef",
    "LineClassification",
    "LiveMainlineScopeReadResult",
    "LiveMainlineScopeRecord",
    "LogicLevel",
    "LogicState",
    "M04EvidenceTrack",
    "M04_CONTRACT_VERSION_BOUND",
    "M04_TRACK_KEY_SLUGS",
    "M05_CONTRACT_VERSION_BOUND",
    "M06HandoverReceipt",
    "M06LogicResultView",
    "M06M12HandoverPort",
    "M06SemanticEvalPort",
    "M06SlegAuthorityVerificationPort",
    "M06UpstreamReadPort",
    "M06_ARTIFACT_KIND",
    "M06_M_LEG_RULE_VERSION",
    "M06_OPEN_ITEMS",
    "M06_PRODUCER_MODULE",
    "M08_CONTRACT_VERSION_BOUND",
    "M12AssetWritePort",
    "M12DigestVerifierProtocol",
    "M12_CONTRACT_VERSION_BOUND",
    "OperationChannel",
    "PayloadIntegrityCheckResult",
    "PinnedM04TrackReadResult",
    "PinnedM05CandidateReadResult",
    "PinnedReadStatus",
    "PublishEligibility",
    "QualitativeBeliefOutput",
    "READONLY_EXECUTION_MODES",
    "READ_SEMANTICS_PHASE1A",
    "READ_SEMANTICS_PIT_REJECTED",
    "RejectionInfo",
    "RejectionStage",
    "RootMapEntry",
    "RootMatchRole",
    "SaveHandoverReceipt",
    "SaveStatus",
    "ScopeSourceType",
    "SlegAuthorityKind",
    "SlegAuthorityVerificationResult",
    "SlegAuthorizationVerificationStatus",
    "SlegEvaluationInput",
    "SlegProducerAuthorityMeta",
    "SlegSemanticDraft",
    "SnapshotDomain",
    "StageStatusAudit",
    "TimelineEventEntry",
    "TrackCoverageSummary",
    "TripartiteTimestamps",
    "TrustedSlegAuthorityBinding",
    "TrustedSlegVerifierIdentity",
    "VerifiedCallerPrincipal",
    "VerifiedSlegAuthorityGrant",
    "WorkshopL1ProofReadResult",
    "WritePortKind",
]
