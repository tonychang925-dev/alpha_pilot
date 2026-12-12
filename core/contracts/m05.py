"""Frozen M05 Contract v0.1.2 public contracts (Hotspot Candidate Discovery, RC-07a).

Pure immutable dataclasses, enums, constants, invariants, and Protocol boundaries.
Zero SQL, zero database connections, zero modifications to M01/M02/M03/M04,
zero fallback/mock/stub logic, and strict Phase 1A CURRENT_READ enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Mapping, Protocol, Sequence

from core.contracts.m01 import (
    Diagnostic,
    DirectorySnapshotView,
    HotspotBatchCredential,
    validate_mapping_paths,
)


# ---------------------------------------------------------------------------
# Version, Schema, Policy & Registered OPEN Constants (Contract §2.3 & §7)
# ---------------------------------------------------------------------------

DIGEST_SCHEMA_VERSION = "M05-DIGEST-v2"  # v2: dual-snapshot directory_view + mapping_paths (integration v0.1 §5.3)
RULE_VERSION_DEFAULT = "M05-v0.1"
CONTRACT_VERSION_M05 = "M05-v0.1.2"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
M05_PRODUCER_MODULE = "M05"
M05_ARTIFACT_KIND = "FIXED_CANDIDATE_SET"

FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset(
    {"latest", "current", "newest", "head", "default", "*"}
)

# Forbidden hotspot entry sources per AP-R2(a), AP-R38, AP-R39a, AP-R39b & Contract §1.2 / §3.1(1)
FORBIDDEN_HOTSPOT_SOURCE_TOKENS: frozenset[str] = frozenset(
    {
        "ap-r38",
        "ap_r38",
        "ap-r39a",
        "ap_r39a",
        "ap-r39b",
        "ap_r39b",
        "jyhf_event",
        "jyhf_events",
        "jyhf_event_evidence",
        "jyhf_matched_events",
        "jyhf_raw",
        "m04_jyhf_events",
        "jiuyan",
        "jiuyan_event",
        "jiuyan_events",
        "jiuyan_event_evidence",
        "jiuyan_industry_logic",
        "jiuyan_industry_logic_evidence",
        "jiuyan_attribution",
        "m04_jiuyan_events",
        "m04_jiuyan_industry_logic",
        "recap_news",
        "recap_news_event",
        "raw_news",
    }
)

# Forbidden aggregation bases per AP-R3, Design §4.2 & Contract §3.1(4)
FORBIDDEN_AGGREGATION_BASES: frozenset[str] = frozenset(
    {
        "BIG_INTO_SMALL",
        "NAME_SIMILARITY",
        "KEYWORD_OVERLAP",
        "STOCK_OVERLAP",
        "SEMANTIC_SIMILARITY",
        "VIRTUAL_ROOT",
        "UNVERIFIED",
    }
)

# Registered OPEN #1-#5 from Design v0.1.2 §9.2 & Contract v0.1.2 §7 (preserved verbatim; zero self-arbitration)
M05_OPEN_ITEMS: tuple[tuple[str, str], ...] = (
    (
        "OPEN-M05-01",
        "M01 official hotspot public read port authorization and heat-rank admission criteria pending M01 extension and Owner approval (subject_rank_daily 2026-12-03 913 rows is candidate reference only)",
    ),
    (
        "OPEN-M05-02",
        "Approved supplemental hotspot source registry and authorization credential rules pending Owner decision (Phase 1A default empty)",
    ),
    (
        "OPEN-M05-03",
        "Authoritative deterministic InclusionRule table source, update mechanism, and multi-inclusion disambiguation (C subset A and C subset B with A, B unrelated) pending Owner/Contract decision; default empty rules and candidate-level BLOCKED on conflict",
    ),
    (
        "OPEN-M05-04",
        "Analyst merge directive authority, approval criteria, and orchestration ownership for triggering M06/M07/M08 re-evaluation pending M12 collaboration protocol and Owner decision",
    ),
    (
        "OPEN-M05-05",
        "Phase 1A staging confirmation (Design §7): deliver RC-07a deterministic contracts and pure/port skeleton first; strict PIT/Replay, unapproved supplemental sources, and AP-R6 formal ledger writes excluded from Phase 1A initial scope; M04 official L1 directory entities and M12 read-only history identity port remain upstream hard prerequisites",
    ),
)


# ---------------------------------------------------------------------------
# Unified Status & Domain Enums (Contract §2.1)
# ---------------------------------------------------------------------------


class ArtifactStatus(str, Enum):
    """Unified 6-state total order: FAILED > BLOCKED > UNKNOWN > NOT_EVALUABLE > PARTIAL > COMPLETE."""

    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class IdentityClassification(str, Enum):
    FIRST_TIME = "FIRST_TIME"
    HISTORICAL_RESTART = "HISTORICAL_RESTART"
    LIVE_EXISTING = "LIVE_EXISTING"
    BLOCKED = "BLOCKED"


class DownstreamDispatchEligibility(str, Enum):
    ELIGIBLE_FOR_EVALUATION = "ELIGIBLE_FOR_EVALUATION"
    SKIPPED_LIVE_EXISTING = "SKIPPED_LIVE_EXISTING"
    STOPPED_BLOCKED = "STOPPED_BLOCKED"


class PublishEligibility(str, Enum):
    PUBLISHABLE = "PUBLISHABLE"
    PUBLISHABLE_WITH_LIMITS = "PUBLISHABLE_WITH_LIMITS"
    WITHHELD = "WITHHELD"
    NOT_PUBLISHED = "NOT_PUBLISHED"


class SaveStatus(str, Enum):
    SAVED = "SAVED"
    SAVE_FAILED = "SAVE_FAILED"
    NOT_ATTEMPTED = "NOT_ATTEMPTED"


class LivePresenceStatus(str, Enum):
    NOT_LIVE = "NOT_LIVE"
    LIVE_MATCH = "LIVE_MATCH"
    LIVE_CONFLICT = "LIVE_CONFLICT"
    LIVE_UNAVAILABLE = "LIVE_UNAVAILABLE"


_M04_ENTRY_ALLOWED_STATUSES: frozenset[ArtifactStatus] = frozenset(
    {
        ArtifactStatus.COMPLETE,
        ArtifactStatus.UNKNOWN,
        ArtifactStatus.FAILED,
    }
)

_UNMAPPED_ALLOWED_STATUSES: frozenset[ArtifactStatus] = frozenset(
    {
        ArtifactStatus.UNKNOWN,
        ArtifactStatus.FAILED,
    }
)

_EXPECTED_DISPATCH_BY_CLASSIFICATION: Mapping[
    IdentityClassification, DownstreamDispatchEligibility
] = {
    IdentityClassification.FIRST_TIME: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.HISTORICAL_RESTART: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
    IdentityClassification.LIVE_EXISTING: DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
    IdentityClassification.BLOCKED: DownstreamDispatchEligibility.STOPPED_BLOCKED,
}


# ---------------------------------------------------------------------------
# Upstream Read Port DTOs & Protocols (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RawHotspotRecord:
    raw_subject_key: str | None
    source: str
    batch_id: str
    trade_date: date
    rank: int | None = None
    heat_score: str | None = None  # Pass-through string only; zero invented numeric thresholds


@dataclass(frozen=True)
class HotspotBatchReadResult:
    status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    batch_id: str | None
    source: str
    records: tuple[RawHotspotRecord, ...]
    read_semantics: str = READ_SEMANTICS_PHASE1A
    diagnostics: tuple[Diagnostic, ...] = ()
    credential: HotspotBatchCredential | None = None


@dataclass(frozen=True)
class M04RootMapEntry:
    raw_subject_key: str
    status: ArtifactStatus  # COMPLETE / UNKNOWN / FAILED only (aligned with M04 v0.1.3; no BLOCKED)
    verified_l1_root_id: str | None
    root_mapping_path: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    mapping_paths: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self) -> None:
        if self.status not in _M04_ENTRY_ALLOWED_STATUSES:
            raise ValueError(
                f"M04RootMapEntry.status must be in {{COMPLETE, UNKNOWN, FAILED}}, got {self.status!r}"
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
                    "COMPLETE M04RootMapEntry requires non-empty verified_l1_root_id == root_mapping_path[0]"
                )
        else:
            if self.verified_l1_root_id is not None or self.root_mapping_path != ():
                raise ValueError(
                    f"Non-COMPLETE M04RootMapEntry ({self.status.value}) must have verified_l1_root_id=None and root_mapping_path=()"
                )
        validate_mapping_paths(
            self.mapping_paths,
            root_id=self.verified_l1_root_id,
            root_mapping_path=self.root_mapping_path,
            label="M04RootMapEntry",
        )


@dataclass(frozen=True)
class InclusionRule:
    rule_id: str
    small_root_id: str
    large_root_id: str
    authority_version: str


@dataclass(frozen=True)
class AggregationProposal:
    """Typed non-authoritative or prohibited merge proposal evaluated by C2 anti-prohibition guards."""

    proposal_id: str
    source_root_id: str
    target_root_id: str
    basis: str


@dataclass(frozen=True)
class HistoryIdentityRecord:
    root_id: str
    # COMPLETE: valid readable; BLOCKED: precondition/snapshot conflict/port unready (does not escalate to FAILED);
    # FAILED: real technical read failure (candidate BLOCKED and batch/job propagates FAILED)
    registry_status: ArtifactStatus
    active_permanent_mainline_ids: tuple[str, ...]  # length 0 / 1 / N(>=2)
    live_status: LivePresenceStatus
    live_mainline_id: str | None = None
    echoed_m12_snapshot_version: str | None = None  # Actual authoritative M12 snapshot version echoed (CURRENT_READ)
    diagnostics: tuple[Diagnostic, ...] = ()


class M01HotspotReadPort(Protocol):
    def read_official_hotspots(
        self,
        *,
        trade_date: date,
        batch_id: str | None,
        purpose: str,
    ) -> HotspotBatchReadResult: ...


class M04RootMapPort(Protocol):
    def resolve_deterministic_roots(
        self,
        *,
        subject_keys: Sequence[str],
        directory_view: DirectorySnapshotView | None,
        purpose: str,
    ) -> tuple[M04RootMapEntry, ...]: ...


class M12HistoryIdentityPort(Protocol):
    def read_root_history_identity(
        self,
        *,
        trade_date: date,
        root_id: str,
        m12_snapshot_version: str | None,
        purpose: str,
    ) -> HistoryIdentityRecord: ...


# ---------------------------------------------------------------------------
# Request, Output & Handover DTOs (Contract §2.3 & §2.4 Invariants)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AnalystMergeDirective:
    parent_candidate_set_version: str
    representative_root_id: str
    member_root_ids: tuple[str, ...]
    operator_id: str
    reason: str
    directive_id: str


@dataclass(frozen=True)
class CandidateDiscoveryRequest:
    trade_date: date
    cutoff_at: datetime  # Must be timezone-aware with utcoffset() is not None
    run_id: str
    purpose: str
    hotspot_batch_id: str | None = None
    directory_view: DirectorySnapshotView | None = None  # dual-snapshot content identities (F-02)
    m12_snapshot_version: str | None = None  # Authoritative M12 CURRENT_READ snapshot version (Registry + Live)
    inclusion_rules: tuple[InclusionRule, ...] = ()
    analyst_merge: AnalystMergeDirective | None = None
    rule_version: str = RULE_VERSION_DEFAULT


@dataclass(frozen=True)
class RawHotspotRef:
    raw_subject_key: str
    source: str
    batch_id: str
    verified_l1_root_id: str | None = None  # Verbatim copy of M04RootMapEntry.verified_l1_root_id
    root_mapping_path: tuple[str, ...] = ()  # Verbatim copy of M04RootMapEntry.root_mapping_path
    mapping_paths: tuple[tuple[str, ...], ...] = ()  # Verbatim copy of all M04 paths (F-01)

    def __post_init__(self) -> None:
        validate_mapping_paths(
            self.mapping_paths,
            root_id=self.verified_l1_root_id,
            root_mapping_path=self.root_mapping_path,
            label="RawHotspotRef",
        )


@dataclass(frozen=True)
class AppliedInclusionRecord:
    rule_id: str
    small_root_id: str
    large_root_id: str


@dataclass(frozen=True)
class AggregationEvidence:
    raw_hotspot_refs: tuple[RawHotspotRef, ...]
    inclusion_rules_applied: tuple[AppliedInclusionRecord, ...] = ()
    analyst_merge_ref: str | None = None


@dataclass(frozen=True)
class MemberIdentityDiagnostic:
    member_root_id: str
    query_status: ArtifactStatus  # COMPLETE / FAILED / BLOCKED (never blocks representative classification)
    active_permanent_mainline_ids: tuple[str, ...] = ()
    live_status: LivePresenceStatus = LivePresenceStatus.NOT_LIVE
    live_mainline_id: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class UnmappedHotspotRecord:
    raw_subject_key: str | None
    source: str
    batch_id: str
    status: ArtifactStatus  # UNKNOWN or FAILED
    reason_code: str
    verified_l1_root_id: str | None = None  # Must always be None per Contract §2.4(5)
    root_mapping_path: tuple[str, ...] = ()  # Must always be () per Contract §2.4(5)
    mapping_paths: tuple[tuple[str, ...], ...] = ()  # Must always be () (F-01)

    def __post_init__(self) -> None:
        if self.status not in _UNMAPPED_ALLOWED_STATUSES:
            raise ValueError(
                f"UnmappedHotspotRecord.status must be UNKNOWN or FAILED, got {self.status!r}"
            )
        if self.verified_l1_root_id is not None:
            raise ValueError(
                "UnmappedHotspotRecord.verified_l1_root_id must always be None"
            )
        if self.root_mapping_path != ():
            raise ValueError(
                "UnmappedHotspotRecord.root_mapping_path must always be ()"
            )
        if self.mapping_paths != ():
            raise ValueError("UnmappedHotspotRecord.mapping_paths must always be ()")


@dataclass(frozen=True)
class CandidateCluster:
    representative_root_id: str
    member_root_ids: tuple[str, ...]  # Non-empty, deduplicated, sorted ascending, must include representative_root_id
    aggregation_evidence: AggregationEvidence
    identity_classification: IdentityClassification
    resolved_mainline_id: str | None
    downstream_dispatch_eligibility: DownstreamDispatchEligibility
    member_identity_diagnostics: tuple[MemberIdentityDiagnostic, ...] = ()

    def __post_init__(self) -> None:
        # Contract §2.4 Invariant 1
        if (
            not isinstance(self.representative_root_id, str)
            or self.representative_root_id.strip() == ""
        ):
            raise ValueError("representative_root_id must be a non-empty string")
        if not self.member_root_ids:
            raise ValueError("member_root_ids must be non-empty")
        canonical_members = tuple(sorted(set(self.member_root_ids)))
        if canonical_members != self.member_root_ids:
            raise ValueError(
                "member_root_ids must be deduplicated and sorted ascending"
            )
        if self.representative_root_id not in self.member_root_ids:
            raise ValueError(
                "member_root_ids must contain representative_root_id"
            )

        # Contract §2.4 Invariant 2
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
                self.resolved_mainline_id is None
                or not isinstance(self.resolved_mainline_id, str)
                or self.resolved_mainline_id.strip() == ""
            ):
                raise ValueError(
                    f"resolved_mainline_id must be a non-empty string for {self.identity_classification.value}"
                )

        # Contract §2.4 Invariant 3
        expected_dispatch = _EXPECTED_DISPATCH_BY_CLASSIFICATION[
            self.identity_classification
        ]
        if self.downstream_dispatch_eligibility is not expected_dispatch:
            raise ValueError(
                f"downstream_dispatch_eligibility for {self.identity_classification.value} "
                f"must be {expected_dispatch.value}, got {self.downstream_dispatch_eligibility.value}"
            )


@dataclass(frozen=True)
class FixedCandidateSet:
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    candidate_set_version: str
    parent_candidate_set_version: str | None
    hotspot_batch_id: str | None
    directory_view: DirectorySnapshotView | None  # Verbatim copy of request.directory_view
    read_semantics: str  # Phase 1A constant "CURRENT_READ"
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    candidates: tuple[CandidateCluster, ...]
    unmapped_hotspots: tuple[UnmappedHotspotRecord, ...]
    content_digest: str
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        # Contract §2.4 Invariant 4
        if self.read_semantics != READ_SEMANTICS_PHASE1A:
            raise ValueError(
                f"FixedCandidateSet.read_semantics must be {READ_SEMANTICS_PHASE1A!r}, "
                f"got {self.read_semantics!r}"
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


@dataclass(frozen=True)
class HandoverReceipt:
    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    error_code: str | None = None


class M12CandidateHandoverPort(Protocol):
    def save_candidate_set(
        self,
        candidate_set: FixedCandidateSet,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> HandoverReceipt: ...


@dataclass(frozen=True)
class CandidateDiscoveryRunOutput:
    candidate_set: FixedCandidateSet | None
    job_status: ArtifactStatus  # Explicitly FAILED when technical or save failure occurs
    save_status: SaveStatus
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


# ---------------------------------------------------------------------------
# Pure Offline Input Bundle DTO (zero mocks/stubs/fakes in unit tests)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M05PureInputBundle:
    """Pure immutable typed input bundle for offline deterministic M05 evaluation."""

    hotspot_batch_result: HotspotBatchReadResult | None = None
    hotspot_read_exception: str | None = None
    m04_entries: tuple[M04RootMapEntry, ...] | None = None
    m04_read_exception: str | None = None
    history_by_root: tuple[tuple[str, HistoryIdentityRecord], ...] = ()
    history_exception_by_root: tuple[tuple[str, str], ...] = ()
    verified_l1_catalog_roots: tuple[str, ...] | None = None
    aggregation_proposals: tuple[AggregationProposal, ...] = ()
    parent_candidate_set: FixedCandidateSet | None = None
    candidate_set_version_override: str | None = None
    handover_receipt: HandoverReceipt | None = None
    handover_exception: str | None = None
    attempt_handover: bool = False
