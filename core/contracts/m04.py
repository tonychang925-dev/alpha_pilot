"""Frozen M04 Contract v0.1 public contracts (Theme Root Mapping & Evidence Organization).

Covers RC-01 (Deterministic Root Mapping) and RC-02 (Full-Source Evidence Organization)
plus exact M12 Contract v0.1 handover boundary DTOs and protocols.

Pure immutable dataclasses, enums, constants, and Protocol boundaries.
Zero SQL, zero database connections, zero M01/M02/M03 modifications,
zero fallback/mock/stub logic, and zero invented S-leg thresholds.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence

from core.contracts.m01 import (
    Diagnostic,
    DirectorySnapshotView,
    OfficialL1CatalogSnapshot,
    ReadResult,
    Scope,
    TaxonomyEdgesSnapshot,
    validate_mapping_paths,
)


# ---------------------------------------------------------------------------
# Version, Module & Canonical Ordering Constants (Contract §2.1 & §6.2)
# ---------------------------------------------------------------------------

CONTRACT_VERSION_DRAFT = "M04-v0.1-DRAFT"
CONTRACT_VERSION_FROZEN = "M04-v0.1"
M01_CONTRACT_VERSION_BOUND = "M01-v0.3"
M12_CONTRACT_VERSION_BOUND = "M12-v0.1"
M04_PRODUCER_MODULE = "M04"
M04_RULE_VERSION = "M04-RULES-v0.1"
DIGEST_SCHEMA_VERSION = "M04-DIGEST-v2"  # v2: dual-snapshot directory_view + mapping_paths (integration v0.1 §5.3)
CROSS_ROOT_UNION_RULE = "DEDUPLICATED_STOCK_UNION_NO_SUM"
INDUSTRY_LOGIC_CLAIM_DOMAIN = "INDUSTRY_LOGIC_ONLY"

CANONICAL_ARTIFACT_ORDER: tuple[str, ...] = (
    "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST",
    "OFFICIAL_ROOT_FUNDING_SCOPE",
    "JYHF_EVENT_EVIDENCE",
    "JIUYAN_EVENT_EVIDENCE",
    "JIUYAN_INDUSTRY_LOGIC_EVIDENCE",
)

M04_ARTIFACT_SUBJECT_REFS: Mapping[str, str] = {
    "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": "market:m04_membership_manifest",
    "OFFICIAL_ROOT_FUNDING_SCOPE": "market:m04_official_root_scope",
    "JYHF_EVENT_EVIDENCE": "market:m04_jyhf_events",
    "JIUYAN_EVENT_EVIDENCE": "market:m04_jiuyan_events",
    "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": "market:m04_jiuyan_industry_logic",
}

M04_ARTIFACT_KEY_SLUGS: Mapping[str, str] = {
    "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": "manifest",
    "OFFICIAL_ROOT_FUNDING_SCOPE": "root-scope",
    "JYHF_EVENT_EVIDENCE": "jyhf-ev",
    "JIUYAN_EVENT_EVIDENCE": "jiuyan-ev",
    "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": "jiuyan-logic",
}

FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset(
    {"latest", "current", "newest", "head", "default", "*"}
)

# Registered OPEN items from Design v0.1.3 §10 & Contract v0.1 §8 (preserved verbatim)
M04_OPEN_ITEMS: tuple[tuple[str, str], ...] = (
    ("OPEN-M04-01", "JYHF matched event authorized M01 read port unavailable; P1 remains BLOCKED"),
    # OPEN-M04-02 CLOSED by integration contract v0.1 §5.5 erratum: the
    # level=1 count=0 premise was a wrong-table query against the L2/L3
    # staging table; the official catalog is confirmed since 2026-10-29.
    ("OPEN-M04-03", "Full T-day subject_id enumeration port unavailable (directory-only enumeration); manifest remains PARTIAL and negative binding claims fail-closed UNKNOWN"),
    ("OPEN-M04-04", "Jiuyan source_visible_at and captured_at timestamps unavailable in M01 DTO; fields remain UNKNOWN"),
    ("OPEN-M04-05", "Computing-power nine-node cross-root exception unfrozen; only general deduplicated union applies"),
    ("OPEN-M04-06", "Jiuyan S-leg semantic extraction and six-state attribution authority unverified/unapproved; S-leg remains NOT_ENABLED / NOT_EVALUABLE"),
    ("OPEN-M04-07", "Six-state attribution thresholds, phrase alias mappings, and confirmation criteria TBD; zero thresholds invented"),
    ("OPEN-M04-08", "Cross-day event timeline public query excluded from M04 (owned by M06 / CH1-M02-U01)"),
    ("OPEN-M04-09", "Phase 1A M-leg vs S-leg staging boundary preserved per frozen Design §5.5"),
)


# ---------------------------------------------------------------------------
# Unified Status, Attribution & Semantic Enums (Contract §2.1)
# ---------------------------------------------------------------------------


class ArtifactStatus(str, Enum):
    """Strict 6-state total order: FAILED(6) > BLOCKED(5) > UNKNOWN(4) > NOT_EVALUABLE(3) > PARTIAL(2) > COMPLETE(1)."""

    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class FieldStatus(str, Enum):
    VALID = "VALID"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class AttributionState(str, Enum):
    """AP-R39a / AP-R39b canonical six-state attribution; only ATTRIBUTED is confirmed."""

    ATTRIBUTED = "ATTRIBUTED"
    UNIQUE_CANDIDATE = "UNIQUE_CANDIDATE"
    AMBIGUOUS_ROOT = "AMBIGUOUS_ROOT"
    CONFLICTED = "CONFLICTED"
    UNMAPPED = "UNMAPPED"
    NO_OFFICIAL_MEMBER_ROOT = "NO_OFFICIAL_MEMBER_ROOT"


class EvidenceQueueType(str, Enum):
    CONFIRMED = "CONFIRMED"
    CANDIDATE = "CANDIDATE"
    REJECTED_DIAGNOSTIC = "REJECTED_DIAGNOSTIC"


class CoverageScope(str, Enum):
    DIRECTORY_ENUMERABLE_ONLY = "DIRECTORY_ENUMERABLE_ONLY"
    FULL_ENUMERATION_VERIFIED = "FULL_ENUMERATION_VERIFIED"


class ProducerAuthorityKind(str, Enum):
    NOT_ENABLED = "NOT_ENABLED"
    # Stage-2 erratum (13-item ruling item 6): research-agent candidate /
    # research path only.  Not a production authority; OPEN-M04-06 stays
    # open, ATTRIBUTED and confirmed queues stay forbidden for this kind.
    RESEARCH_AGENT = "RESEARCH_AGENT"
    DETERMINISTIC_RULE = "DETERMINISTIC_RULE"
    APPROVED_MODEL = "APPROVED_MODEL"
    HUMAN_AUTHORITY = "HUMAN_AUTHORITY"


class PublishEligibility(str, Enum):
    PUBLISHABLE = "PUBLISHABLE"
    PUBLISHABLE_WITH_LIMITS = "PUBLISHABLE_WITH_LIMITS"
    WITHHELD = "WITHHELD"
    NOT_PUBLISHED = "NOT_PUBLISHED"


class SaveStatus(str, Enum):
    SAVED = "SAVED"
    SAVE_FAILED = "SAVE_FAILED"
    NOT_ATTEMPTED = "NOT_ATTEMPTED"


# ---------------------------------------------------------------------------
# M12 Handover Boundary Enums, DTOs & Protocols (Mirror of M12 Contract v0.1 §2.1–§3.1)
# Defined locally so M04 remains self-contained before M12 lands in core/contracts/m12.py.
# ---------------------------------------------------------------------------


class OperationChannel(str, Enum):
    RW_SAVE = "RW_SAVE"
    CW_SAVE = "CW_SAVE"
    WR_SAVE = "WR_SAVE"
    OP_SAVE = "OP_SAVE"
    READ_PINNED = "READ_PINNED"
    READ_RS05_SNAPSHOT = "READ_RS05_SNAPSHOT"
    READ_RS05_SERIES = "READ_RS05_SERIES"
    VERIFY_HANDOVER = "VERIFY_HANDOVER"
    AGGREGATE_WHOLE_NODE = "AGGREGATE_WHOLE_NODE"


class WritePortKind(str, Enum):
    RW = "RW"
    CW = "CW"
    WR = "WR"
    OP = "OP"


class AssetCategory(str, Enum):
    CORE_AUTHORITATIVE = "CORE_AUTHORITATIVE"
    APPLICATION_WORKSHOP = "APPLICATION_WORKSHOP"
    REPORT = "REPORT"
    CONTROLLED_OPINION = "CONTROLLED_OPINION"


class AuthorityClass(str, Enum):
    CORE_AUTHORITATIVE_RESEARCH = "CORE_AUTHORITATIVE_RESEARCH"
    WORKSHOP_APPLICATION_STUDY = "WORKSHOP_APPLICATION_STUDY"
    REPORT_DOCUMENT = "REPORT_DOCUMENT"
    CONTROLLED_OPINION_NOTE = "CONTROLLED_OPINION_NOTE"


class ExecutionMode(str, Enum):
    PRODUCTION_LOCAL = "PRODUCTION_LOCAL"
    WORKSHOP_EXPERIMENT = "WORKSHOP_EXPERIMENT"
    READONLY_REPLAY = "READONLY_REPLAY"
    A04_FILE_VERIFICATION = "A04_FILE_VERIFICATION"


class CallerKind(str, Enum):
    CORE_PRODUCER = "CORE_PRODUCER"
    APP_WORKSHOP_RUNNER = "APP_WORKSHOP_RUNNER"
    REPORT_GENERATOR = "REPORT_GENERATOR"
    AI_OPINION_AGENT = "AI_OPINION_AGENT"
    AUTHORIZED_READER = "AUTHORIZED_READER"
    TEMP_EXPLORER = "TEMP_EXPLORER"


class SnapshotDomain(str, Enum):
    REGISTRY_LIVE_IDENTITY = "REGISTRY_LIVE_IDENTITY"
    LIVE_SCOPE = "LIVE_SCOPE"
    PRIOR_ROLE_T_MINUS_1 = "PRIOR_ROLE_T_MINUS_1"
    ACTIVE_POOL_T_MINUS_1 = "ACTIVE_POOL_T_MINUS_1"
    OBSERVATION_POOL_T_MINUS_1 = "OBSERVATION_POOL_T_MINUS_1"
    FORMAL_FADE_CMD = "FORMAL_FADE_CMD"


ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND: Mapping[CallerKind, frozenset[WritePortKind]] = {
    CallerKind.CORE_PRODUCER: frozenset({WritePortKind.RW}),
    CallerKind.APP_WORKSHOP_RUNNER: frozenset({WritePortKind.CW}),
    CallerKind.REPORT_GENERATOR: frozenset({WritePortKind.WR}),
    CallerKind.AI_OPINION_AGENT: frozenset({WritePortKind.OP}),
    CallerKind.AUTHORIZED_READER: frozenset(),
    CallerKind.TEMP_EXPLORER: frozenset(),
}

READONLY_EXECUTION_MODES: frozenset[ExecutionMode] = frozenset(
    {
        ExecutionMode.READONLY_REPLAY,
        ExecutionMode.A04_FILE_VERIFICATION,
    }
)


@dataclass(frozen=True)
class VerifiedCallerPrincipal:
    """Trusted caller principal bound by controlled entry / runtime environment."""

    principal_id: str
    caller_kind: CallerKind
    execution_mode_bound: ExecutionMode
    allowed_write_ports: frozenset[WritePortKind]
    allowed_producer_modules: frozenset[str]
    allowed_artifact_kinds_by_module: Mapping[str, frozenset[str]]
    allowed_read_asset_categories: frozenset[AssetCategory]
    allowed_plan_ids: frozenset[str] = frozenset()
    allowed_formal_history_domains: frozenset[SnapshotDomain] = frozenset()
    allowed_historical_e1_series: bool = False
    allowed_coexisting_ne_withheld_observe: bool = False
    on_demand_ap_r50_authorized: bool = False


@dataclass(frozen=True)
class ExecutionContext:
    """Immutable single-step execution context (run_id & correlation_id excluded from digests)."""

    run_id: str
    correlation_id: str
    verified_caller_principal: VerifiedCallerPrincipal | None
    caller_id: str
    caller_kind: CallerKind
    execution_mode: ExecutionMode
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    purpose: str
    plan_id: str | None = None
    plan_version: str | None = None


@dataclass(frozen=True)
class EvidenceRef:
    """RS-03 minimal evidence reference record (AP-R49 / DA-05)."""

    evidence_id: str
    source_system: str
    source_original_id: str
    cutoff_at: datetime
    source_quality: str
    adapter_or_rule_version: str
    license_and_retention_class: str
    input_batch_or_revision: str | None = None
    event_time: datetime | None = None
    visible_or_imported_at: datetime | None = None
    unit_and_basis: str | None = None
    snapshot_or_stable_ref: str | None = None
    content_hash: str | None = None
    verification_limit_note: str | None = None


@dataclass(frozen=True)
class ArtifactSaveRequest:
    """Unified append-only M12 asset save request (M12 Contract v0.1 §2.3)."""

    context: ExecutionContext
    operation_channel: OperationChannel
    target_write_port: WritePortKind
    asset_category: AssetCategory
    authority_class: AuthorityClass
    producer_module: str
    artifact_kind: str
    natural_version_key: str
    subject_ref: str
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    contract_version: str
    rule_version: str
    digest_schema_version: str
    content_digest: str
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    payload_envelope: Any
    evidence_refs: tuple[EvidenceRef, ...]
    upstream_pinned_refs: tuple[str, ...] = ()
    handover_edges: tuple[Any, ...] = ()
    scope_version: str | None = None
    parent_version_ref: str | None = None
    parameter_version: str | None = None
    limitations_and_open_disclosures: tuple[str, ...] = ()
    plan_id: str | None = None
    plan_version: str | None = None
    scope_tag: str | None = None
    filter_rationale_refs: tuple[str, ...] = ()
    pool_change_refs: tuple[str, ...] = ()
    report_type: str | None = None
    template_version: str | None = None
    referenced_pinned_versions: tuple[str, ...] = ()
    approval_state: str | None = None
    stale_flag: bool | None = None
    human_confirmation_refs: tuple[str, ...] = ()
    contains_formal_state_mutation_intent: bool = False


@dataclass(frozen=True)
class PayloadIntegrityCheckResult:
    is_valid: bool
    verified_digest: str | None
    error_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class SaveHandoverReceipt:
    """Unified M12 save handover receipt (100% isomorphic to HandoverReceipt)."""

    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    idempotent_reused: bool = False
    error_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M12DigestVerifierProtocol(Protocol):
    def verify_payload_and_metadata(
        self,
        *,
        request: ArtifactSaveRequest,
    ) -> PayloadIntegrityCheckResult: ...


class M12AssetWritePort(Protocol):
    def save_artifact(
        self,
        request: ArtifactSaveRequest,
    ) -> SaveHandoverReceipt: ...


# ---------------------------------------------------------------------------
# Upstream Read Port DTOs & Protocols (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThemeDirectoryRow:
    """Aligned with M01 Contract v0.3 read_theme_directory public row projection."""

    raw_subject_id: str
    name: str | None
    level: int | None
    parent_source_id: str | None
    ancestors_raw: str | None
    source: str
    source_version: str
    source_batch: str


@dataclass(frozen=True)
class ThemeMemberRow:
    """Aligned with M01 Contract v0.3 read_theme_members public row projection."""

    subject_source_id: str
    stock_source_id: str
    member_date: date
    source_batch: str | None = None
    subject_name: str | None = None
    stock_name: str | None = None


@dataclass(frozen=True)
class JiuyanRawGroupRow:
    group_index: int
    action_field_id: str | None
    field_name: str | None
    reported_count: int | None
    reason: str | None


@dataclass(frozen=True)
class JiuyanRawMemberRow:
    group_index: int
    member_index: int
    source_stock_code: str | None
    stock_code: str | None
    exchange_prefix: str | None
    stock_name: str | None
    expound: str | None


@dataclass(frozen=True)
class JiuyanBatchRow:
    """Aligned with M01 Contract v0.3 read_jiuyan_batch; carries imported_at only."""

    batch_id: str
    trade_date: date
    source_sha256: str
    imported_at: datetime
    group_count: int
    member_count: int
    groups: tuple[JiuyanRawGroupRow, ...]
    members: tuple[JiuyanRawMemberRow, ...]


@dataclass(frozen=True)
class JyhfMatchedEventRow:
    """Logical input contract for future authorized M01 JYHF matched events (OPEN-M04-01)."""

    event_id: str
    trade_date: date
    raw_subject_key: str
    source: str
    source_visible_at: datetime | None = None
    captured_at: datetime | None = None
    imported_at: datetime | None = None
    title: str | None = None


class M04M01ReadPort(Protocol):
    """Sole authorized read-only upstream boundary for M04 (zero direct DB access)."""

    def read_theme_directory(
        self,
        *,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[ThemeDirectoryRow]: ...

    def read_official_l1_catalog(
        self,
        *,
        verified_batch_id: str,
        purpose: str,
        expected_content_hash: str,
    ) -> OfficialL1CatalogSnapshot: ...

    def read_taxonomy_edges(
        self,
        *,
        purpose: str,
        signed_row_count: int | None = None,
        signed_content_hash: str | None = None,
    ) -> TaxonomyEdgesSnapshot: ...

    def read_theme_members(
        self,
        *,
        trade_date: date,
        subject_ids: Sequence[str],
        purpose: str,
    ) -> ReadResult[ThemeMemberRow]: ...

    def read_jiuyan_batch(
        self,
        *,
        trade_date: date,
        batch_id: str | None,
        purpose: str,
    ) -> ReadResult[JiuyanBatchRow]: ...

    def read_jyhf_matched_events(
        self,
        *,
        trade_date: date,
        purpose: str,
    ) -> ReadResult[JyhfMatchedEventRow]: ...


# ---------------------------------------------------------------------------
# Controlled S-Leg Port DTOs & Protocol (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ProducerAuthorityRef:
    authority_kind: ProducerAuthorityKind
    authority_id: str | None = None
    authority_version: str | None = None


@dataclass(frozen=True)
class SpanReference:
    claim_id: str
    start_offset: int
    end_offset: int
    quoted_text: str


@dataclass(frozen=True)
class SemanticClaimCandidate:
    claim_id: str
    group_index: int
    member_index: int
    stock_id: str | None
    claim_text: str
    span_ref: SpanReference
    attribution_state: AttributionState
    candidate_l1_root_id: str | None
    reason_code: str | None = None


@dataclass(frozen=True)
class SemanticLegOutput:
    status: ArtifactStatus
    producer_authority: ProducerAuthorityRef
    claims: tuple[SemanticClaimCandidate, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


# ---------------------------------------------------------------------------
# Public Entrypoint 1: RC-01(M) Deterministic Root Map DTOs (Contract §2.3(1))
# ---------------------------------------------------------------------------

_NATIVE_ROOT_ENTRY_ALLOWED_STATUSES: frozenset[ArtifactStatus] = frozenset(
    {
        ArtifactStatus.COMPLETE,
        ArtifactStatus.UNKNOWN,
        ArtifactStatus.NOT_EVALUABLE,
        ArtifactStatus.BLOCKED,
        ArtifactStatus.FAILED,
    }
)


@dataclass(frozen=True)
class DeterministicRootMapRequest:
    """RC-01(M) request DTO; structurally excludes M05 candidate scope or backfill dates."""

    subject_keys: tuple[str, ...]
    purpose: str
    cutoff_at: datetime
    directory_view: DirectorySnapshotView | None = None
    strict_pit: bool = False


@dataclass(frozen=True)
class RootMapEntry:
    """Native RC-01(M) per-key result DTO enforcing Contract §2.4 Invariant 3."""

    raw_subject_key: str
    status: ArtifactStatus
    verified_l1_root_id: str | None
    root_mapping_path: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    mapping_paths: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self) -> None:
        if self.status not in _NATIVE_ROOT_ENTRY_ALLOWED_STATUSES:
            raise ValueError(
                f"RootMapEntry.status must be in {{COMPLETE, UNKNOWN, NOT_EVALUABLE, BLOCKED, FAILED}}, got {self.status!r}"
            )
        if self.status is ArtifactStatus.COMPLETE:
            if (
                self.verified_l1_root_id is None
                or not isinstance(self.verified_l1_root_id, str)
                or self.verified_l1_root_id.strip() == ""
                or len(self.root_mapping_path) < 1
                or self.root_mapping_path[0] != self.verified_l1_root_id
            ):
                raise ValueError(
                    "COMPLETE RootMapEntry requires non-empty verified_l1_root_id == root_mapping_path[0]"
                )
        else:
            if self.verified_l1_root_id is not None or self.root_mapping_path != ():
                raise ValueError(
                    f"Non-COMPLETE RootMapEntry ({self.status.value}) must have verified_l1_root_id=None and root_mapping_path=()"
                )
        validate_mapping_paths(
            self.mapping_paths,
            root_id=self.verified_l1_root_id,
            root_mapping_path=self.root_mapping_path,
            label="RootMapEntry",
        )


@dataclass(frozen=True)
class DeterministicRootMapResponse:
    directory_view: DirectorySnapshotView | None
    read_semantics: str
    status: ArtifactStatus
    entries: tuple[RootMapEntry, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


# ---------------------------------------------------------------------------
# Public Entrypoint 2: Deterministic Span Validator DTO (Contract §2.3(2))
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SpanValidationResult:
    claim_id: str
    status: ArtifactStatus
    validated_start: int | None
    validated_end: int | None
    matched_text: str | None
    reason_code: str | None = None


# ---------------------------------------------------------------------------
# Public Entrypoint 3: RC-02 Evidence Organization DTOs (Contract §2.3(3))
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TimeFieldValue:
    value: datetime | None
    status: FieldStatus
    reason: str | None = None


@dataclass(frozen=True)
class TripartiteTimestamps:
    """Strict tripartite timestamp separation; imported_at must never spoof source_visible_at/captured_at."""

    source_visible_at: TimeFieldValue
    captured_at: TimeFieldValue
    imported_at: TimeFieldValue


@dataclass(frozen=True)
class M04EvidenceRunRequest:
    """RC-02 single-day full-evidence request DTO; structurally forbids M05 filter or cross-day backfill."""

    trade_date: date
    cutoff_at: datetime
    run_id: str
    purpose: str
    jiuyan_batch_id: str | None = None
    directory_view: DirectorySnapshotView | None = None
    strict_pit: bool = False
    contract_version: str = CONTRACT_VERSION_DRAFT


@dataclass(frozen=True)
class SubjectStockMembershipRecord:
    subject_key: str
    stock_id: str
    member_date: date
    source_batch: str | None = None


def _check_publish_eligibility_invariant(
    digest_publish_eligibility: PublishEligibility,
    publish_eligibility: PublishEligibility,
) -> None:
    if digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
        raise ValueError("digest_publish_eligibility must never be NOT_PUBLISHED")
    if (
        publish_eligibility is not PublishEligibility.NOT_PUBLISHED
        and publish_eligibility is not digest_publish_eligibility
    ):
        raise ValueError(
            "publish_eligibility must equal digest_publish_eligibility unless overwritten to NOT_PUBLISHED"
        )


def _check_read_semantics_invariant(read_semantics: str) -> None:
    if read_semantics not in ("CURRENT_READ", "PIT_REJECTED"):
        raise ValueError(
            f"Phase 1A read_semantics must be 'CURRENT_READ' or 'PIT_REJECTED', got {read_semantics!r}"
        )


@dataclass(frozen=True)
class SubjectMembershipCoverageManifest:
    """Layer 1 of two-layer scope separation: directory-enumerable memberships & 5 coverage fields."""

    artifact_kind: str
    trade_date: date
    cutoff_at: datetime
    directory_view: DirectorySnapshotView | None
    read_semantics: str
    contract_version: str
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    requested_subject_count: int
    returned_subject_count: int
    absent_within_requested_count: int
    enumeration_completeness: FieldStatus
    coverage_scope: CoverageScope
    directory_request_coverage_ratio: str | None
    full_table_coverage_status: FieldStatus
    memberships: tuple[SubjectStockMembershipRecord, ...]
    content_digest: str
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST":
            raise ValueError("invalid artifact_kind for SubjectMembershipCoverageManifest")
        _check_read_semantics_invariant(self.read_semantics)
        _check_publish_eligibility_invariant(
            self.digest_publish_eligibility, self.publish_eligibility
        )
        if not (self.requested_subject_count >= self.returned_subject_count >= 0):
            raise ValueError(
                "must satisfy requested_subject_count >= returned_subject_count >= 0"
            )
        if (
            self.absent_within_requested_count
            != self.requested_subject_count - self.returned_subject_count
        ):
            raise ValueError(
                "absent_within_requested_count must equal requested - returned"
            )
        if self.coverage_scope is CoverageScope.DIRECTORY_ENUMERABLE_ONLY:
            if self.enumeration_completeness is not FieldStatus.UNKNOWN:
                raise ValueError(
                    "DIRECTORY_ENUMERABLE_ONLY requires enumeration_completeness == FieldStatus.UNKNOWN"
                )
            if self.full_table_coverage_status is not FieldStatus.UNKNOWN:
                raise ValueError(
                    "DIRECTORY_ENUMERABLE_ONLY requires full_table_coverage_status == FieldStatus.UNKNOWN"
                )


@dataclass(frozen=True)
class VerifiedRootMemberScope:
    verified_l1_root_id: str
    member_subject_keys: tuple[str, ...]
    deduplicated_stock_ids: tuple[str, ...]


@dataclass(frozen=True)
class OfficialRootFundingScope:
    """Layer 2 of two-layer scope separation: verified L1 Root funding scope (UNKNOWN when L1=0)."""

    artifact_kind: str
    trade_date: date
    cutoff_at: datetime
    directory_view: DirectorySnapshotView | None
    read_semantics: str
    contract_version: str
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    verified_root_scopes: tuple[VerifiedRootMemberScope, ...]
    cross_root_union_rule: str
    content_digest: str
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != "OFFICIAL_ROOT_FUNDING_SCOPE":
            raise ValueError("invalid artifact_kind for OfficialRootFundingScope")
        if self.cross_root_union_rule != CROSS_ROOT_UNION_RULE:
            raise ValueError(
                f"cross_root_union_rule must be {CROSS_ROOT_UNION_RULE!r}"
            )
        _check_read_semantics_invariant(self.read_semantics)
        _check_publish_eligibility_invariant(
            self.digest_publish_eligibility, self.publish_eligibility
        )
        if len(self.verified_root_scopes) == 0 and self.artifact_status in (
            ArtifactStatus.COMPLETE,
            ArtifactStatus.PARTIAL,
        ):
            raise ValueError(
                "OfficialRootFundingScope with 0 verified roots cannot be COMPLETE or PARTIAL"
            )


@dataclass(frozen=True)
class JyhfEventEvidenceRecord:
    event_id: str
    raw_subject_key: str
    verified_l1_root_id: str | None
    root_mapping_path: tuple[str, ...]
    source: str
    timestamps: TripartiteTimestamps
    status: ArtifactStatus
    diagnostics: tuple[Diagnostic, ...] = ()
    mapping_paths: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self) -> None:
        validate_mapping_paths(
            self.mapping_paths,
            root_id=self.verified_l1_root_id,
            root_mapping_path=self.root_mapping_path,
            label="JyhfEventEvidenceRecord",
        )


@dataclass(frozen=True)
class JyhfEventEvidenceArtifact:
    """Product 1: AP-R38 JYHF official theme T-day news event evidence."""

    artifact_kind: str
    trade_date: date
    cutoff_at: datetime
    directory_view: DirectorySnapshotView | None
    read_semantics: str
    contract_version: str
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    records: tuple[JyhfEventEvidenceRecord, ...]
    content_digest: str
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != "JYHF_EVENT_EVIDENCE":
            raise ValueError("invalid artifact_kind for JyhfEventEvidenceArtifact")
        _check_read_semantics_invariant(self.read_semantics)
        _check_publish_eligibility_invariant(
            self.digest_publish_eligibility, self.publish_eligibility
        )


@dataclass(frozen=True)
class JiuyanPrepRecord:
    """C6-Prep shared M-leg preparation record (never replaces Product 2/3 S-leg status)."""

    trade_date: date
    batch_id: str | None
    source_sha256: str | None
    timestamps: TripartiteTimestamps
    group_count: int | None
    member_count: int | None
    recall_coverage_scope: CoverageScope
    status: ArtifactStatus
    diagnostics: tuple[Diagnostic, ...] = ()


class M04SemanticLegPort(Protocol):
    """Controlled S-leg port; extract_and_attribute_events and extract_and_attribute_industry_logic are strictly isolated."""

    def extract_and_attribute_events(
        self,
        *,
        trade_date: date,
        prep: JiuyanPrepRecord,
        directory_view: DirectorySnapshotView | None,
    ) -> SemanticLegOutput: ...

    def extract_and_attribute_industry_logic(
        self,
        *,
        trade_date: date,
        prep: JiuyanPrepRecord,
        directory_view: DirectorySnapshotView | None,
    ) -> SemanticLegOutput: ...


@dataclass(frozen=True)
class JiuyanClaimEvidenceRecord:
    claim_id: str
    batch_id: str
    trade_date: date
    group_index: int
    member_index: int
    stock_id: str
    verified_l1_root_id: str
    official_member_subject_keys: tuple[str, ...]
    attribution_state: AttributionState
    queue_type: EvidenceQueueType
    claim_text: str
    span_validation: SpanValidationResult
    timestamps: TripartiteTimestamps
    producer_authority: ProducerAuthorityRef

    def __post_init__(self) -> None:
        if self.span_validation.status is not ArtifactStatus.COMPLETE:
            raise ValueError("JiuyanClaimEvidenceRecord requires COMPLETE span_validation")
        if len(self.official_member_subject_keys) < 1:
            raise ValueError(
                "JiuyanClaimEvidenceRecord requires non-empty official_member_subject_keys"
            )
        if self.queue_type is EvidenceQueueType.CONFIRMED:
            if self.attribution_state is not AttributionState.ATTRIBUTED:
                raise ValueError("CONFIRMED queue only accepts ATTRIBUTED records")
        elif self.queue_type is EvidenceQueueType.CANDIDATE:
            if self.attribution_state is not AttributionState.UNIQUE_CANDIDATE:
                raise ValueError("CANDIDATE queue only accepts UNIQUE_CANDIDATE records")
        else:
            raise ValueError(
                "JiuyanClaimEvidenceRecord queue_type must be CONFIRMED or CANDIDATE"
            )


@dataclass(frozen=True)
class JiuyanRejectedAttributionRecord:
    claim_id: str
    batch_id: str
    group_index: int
    member_index: int
    stock_id: str | None
    attribution_state: AttributionState
    queue_type: EvidenceQueueType
    reason_code: str
    span_validation: SpanValidationResult
    timestamps: TripartiteTimestamps
    producer_authority: ProducerAuthorityRef
    candidate_l1_root_id: str | None = None
    observed_member_l1_root_ids: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.queue_type is not EvidenceQueueType.REJECTED_DIAGNOSTIC:
            raise ValueError(
                "JiuyanRejectedAttributionRecord must have queue_type == REJECTED_DIAGNOSTIC"
            )


@dataclass(frozen=True)
class JiuyanEventEvidenceArtifact:
    """Product 2: AP-R39a Jiuyan T-day limit-up attribution event evidence."""

    artifact_kind: str
    trade_date: date
    cutoff_at: datetime
    batch_id: str | None
    directory_view: DirectorySnapshotView | None
    read_semantics: str
    contract_version: str
    producer_authority: ProducerAuthorityRef
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    confirmed_queue: tuple[JiuyanClaimEvidenceRecord, ...]
    candidate_queue: tuple[JiuyanClaimEvidenceRecord, ...]
    rejected_diagnostics: tuple[JiuyanRejectedAttributionRecord, ...]
    content_digest: str
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != "JIUYAN_EVENT_EVIDENCE":
            raise ValueError("invalid artifact_kind for JiuyanEventEvidenceArtifact")
        _check_read_semantics_invariant(self.read_semantics)
        _check_publish_eligibility_invariant(
            self.digest_publish_eligibility, self.publish_eligibility
        )
        for rec in self.confirmed_queue:
            if (
                rec.queue_type is not EvidenceQueueType.CONFIRMED
                or rec.attribution_state is not AttributionState.ATTRIBUTED
                or rec.trade_date != self.trade_date
            ):
                raise ValueError("confirmed_queue invariant violation")
        for rec in self.candidate_queue:
            if (
                rec.queue_type is not EvidenceQueueType.CANDIDATE
                or rec.attribution_state is not AttributionState.UNIQUE_CANDIDATE
                or rec.trade_date != self.trade_date
            ):
                raise ValueError("candidate_queue invariant violation")


@dataclass(frozen=True)
class JiuyanIndustryLogicEvidenceArtifact:
    """Product 3: AP-R39b Jiuyan industry logic evidence."""

    artifact_kind: str
    claim_domain: str
    candidate_eligible_for_formal_mainline: bool
    trade_date: date
    cutoff_at: datetime
    batch_id: str | None
    directory_view: DirectorySnapshotView | None
    read_semantics: str
    contract_version: str
    producer_authority: ProducerAuthorityRef
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    confirmed_dataset: tuple[JiuyanClaimEvidenceRecord, ...]
    candidate_dataset: tuple[JiuyanClaimEvidenceRecord, ...]
    rejected_diagnostics: tuple[JiuyanRejectedAttributionRecord, ...]
    content_digest: str
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != "JIUYAN_INDUSTRY_LOGIC_EVIDENCE":
            raise ValueError(
                "invalid artifact_kind for JiuyanIndustryLogicEvidenceArtifact"
            )
        if self.claim_domain != INDUSTRY_LOGIC_CLAIM_DOMAIN:
            raise ValueError(
                f"claim_domain must be {INDUSTRY_LOGIC_CLAIM_DOMAIN!r}"
            )
        if self.candidate_eligible_for_formal_mainline is not False:
            raise ValueError(
                "candidate_eligible_for_formal_mainline must always be False"
            )
        _check_read_semantics_invariant(self.read_semantics)
        _check_publish_eligibility_invariant(
            self.digest_publish_eligibility, self.publish_eligibility
        )
        for rec in self.confirmed_dataset:
            if (
                rec.queue_type is not EvidenceQueueType.CONFIRMED
                or rec.attribution_state is not AttributionState.ATTRIBUTED
                or rec.trade_date != self.trade_date
            ):
                raise ValueError("confirmed_dataset invariant violation")
        for rec in self.candidate_dataset:
            if (
                rec.queue_type is not EvidenceQueueType.CANDIDATE
                or rec.attribution_state is not AttributionState.UNIQUE_CANDIDATE
                or rec.trade_date != self.trade_date
            ):
                raise ValueError("candidate_dataset invariant violation")


# ---------------------------------------------------------------------------
# Handover, Run Output & Pure Offline Input Bundle DTOs (Contract §2.3(4))
# ---------------------------------------------------------------------------

M04ArtifactUnion = (
    SubjectMembershipCoverageManifest
    | OfficialRootFundingScope
    | JyhfEventEvidenceArtifact
    | JiuyanEventEvidenceArtifact
    | JiuyanIndustryLogicEvidenceArtifact
)


@dataclass(frozen=True)
class HandoverReceipt:
    """100% isomorphic to M12 Contract v0.1 SaveHandoverReceipt."""

    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    idempotent_reused: bool = False
    error_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M04M12HandoverPort(Protocol):
    """Append-only M12 handover port (adapts M12AssetWritePort.save_artifact)."""

    def save_m04_artifact(
        self,
        artifact_kind: str,
        artifact: M04ArtifactUnion,
        *,
        m12_context: ExecutionContext,
        evidence_refs: tuple[EvidenceRef, ...],
        natural_version_key: str,
        parent_version_ref: str | None = None,
    ) -> HandoverReceipt: ...


@dataclass(frozen=True)
class ArtifactHandoverResult:
    artifact_kind: str
    save_status: SaveStatus
    pinned_version_ref: str | None
    publish_eligibility: PublishEligibility
    handover_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M04EvidenceRunOutput:
    """No global business summary status; all 6 optional fields are either all-None (S1) or all-non-None (S2–S4)."""

    run_id: str
    trade_date: date
    cutoff_at: datetime
    job_status: ArtifactStatus
    jiuyan_prep: JiuyanPrepRecord | None
    membership_manifest: SubjectMembershipCoverageManifest | None
    official_root_funding_scope: OfficialRootFundingScope | None
    jyhf_event_evidence: JyhfEventEvidenceArtifact | None
    jiuyan_event_evidence: JiuyanEventEvidenceArtifact | None
    jiuyan_industry_logic_evidence: JiuyanIndustryLogicEvidenceArtifact | None
    handover_results: tuple[ArtifactHandoverResult, ...] = ()
    job_diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        six = (
            self.jiuyan_prep,
            self.membership_manifest,
            self.official_root_funding_scope,
            self.jyhf_event_evidence,
            self.jiuyan_event_evidence,
            self.jiuyan_industry_logic_evidence,
        )
        all_none = all(item is None for item in six)
        all_present = all(item is not None for item in six)
        if not (all_none or all_present):
            raise ValueError(
                "M04EvidenceRunOutput 6 optional fields must be either all None (S1) or all non-None (S2–S4)"
            )
        if all_none:
            if self.handover_results != ():
                raise ValueError("S1 all-None output must have empty handover_results")
        else:
            if len(self.handover_results) != len(CANONICAL_ARTIFACT_ORDER):
                raise ValueError(
                    "Non-None M04EvidenceRunOutput must carry exactly 5 handover_results in CANONICAL_ARTIFACT_ORDER"
                )


@dataclass(frozen=True)
class M04PureInputBundle:
    """Pure immutable typed input bundle for offline deterministic evaluation (zero mocks/stubs)."""

    directory_result: ReadResult[ThemeDirectoryRow] | None = None
    directory_exception: str | None = None
    catalog_snapshot: OfficialL1CatalogSnapshot | None = None
    taxonomy_snapshot: TaxonomyEdgesSnapshot | None = None
    snapshot_exception: str | None = None
    members_result: ReadResult[ThemeMemberRow] | None = None
    members_exception: str | None = None
    jyhf_events_result: ReadResult[JyhfMatchedEventRow] | None = None
    jyhf_events_exception: str | None = None
    jiuyan_batch_result: ReadResult[JiuyanBatchRow] | None = None
    jiuyan_batch_exception: str | None = None
    full_enumeration_verified: bool = False
    jiuyan_source_visible_at: TimeFieldValue | None = None
    jiuyan_captured_at: TimeFieldValue | None = None
    event_leg_enabled: bool = False
    event_leg_output: SemanticLegOutput | None = None
    event_leg_exception: str | None = None
    industry_logic_leg_enabled: bool = False
    industry_logic_leg_output: SemanticLegOutput | None = None
    industry_logic_leg_exception: str | None = None
    binding_source_override_status: ArtifactStatus | None = None
