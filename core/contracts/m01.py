"""Frozen M01 v0.3 public contracts.

Business payloads are represented by dedicated dataclasses in the adapter module;
``ReadResult`` only carries common query metadata and diagnostics.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import re
from enum import Enum
from typing import Generic, TypeVar


class AvailabilityStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    SOURCE_RETIRED = "SOURCE_RETIRED"


class ScopeKind(str, Enum):
    ALL = "ALL"
    IDS = "IDS"
    EMPTY = "EMPTY"


@dataclass(frozen=True)
class Scope:
    kind: ScopeKind
    identifiers: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind is ScopeKind.IDS and not self.identifiers:
            raise ValueError("IDS scope must contain at least one identifier")
        if self.kind is not ScopeKind.IDS and self.identifiers:
            raise ValueError(f"{self.kind.value} scope cannot contain identifiers")
        if len(self.identifiers) != len(set(self.identifiers)):
            raise ValueError("scope identifiers must be unique")

    @classmethod
    def all(cls) -> "Scope":
        return cls(ScopeKind.ALL)

    @classmethod
    def ids(cls, *identifiers: str) -> "Scope":
        return cls(ScopeKind.IDS, tuple(identifiers))

    @classmethod
    def empty(cls) -> "Scope":
        return cls(ScopeKind.EMPTY)


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    field: str | None = None
    key: tuple[object, ...] | None = None


T = TypeVar("T")


@dataclass(frozen=True)
class ReadResult(Generic[T]):
    rows: tuple[T, ...]
    quality: str
    source: str
    scope: Scope
    requested_keys: tuple[str, ...] = ()
    returned_keys: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    read_semantics: str = "CURRENT_READ"


@dataclass(frozen=True)
class IndicatorAvailability:
    indicator_id: str
    status: AvailabilityStatus
    reason: str | None
    definition_version: str = "M01-v0.3"


@dataclass(frozen=True)
class ProviderCapability:
    capability_id: str
    source_id: str
    fields: tuple[str, ...]
    units: tuple[tuple[str, str], ...]
    status: AvailabilityStatus
    evidence: str


# The 24 A-class rows in Contract v0.3 §2. FLOW.F10.NET is A-class as an
# explicitly retired source state; it is not a positive data capability.
A_CLASS_INDICATORS: tuple[str, ...] = (
    "CAL.OPEN",
    "CAL.PREV",
    "MEMBER.EDGE",
    "EQ.OPEN",
    "EQ.HIGH",
    "EQ.LOW",
    "EQ.CLOSE",
    "IDX.OPEN",
    "IDX.HIGH",
    "IDX.LOW",
    "IDX.CLOSE",
    "EQ.PREV_CLOSE",
    "EQ.VOLUME",
    "EQ.AMOUNT",
    "EQ.TURNOVER",
    "EQ.ADJ_FACTOR",
    "BREADTH.ADV",
    "BREADTH.DEC",
    "BREADTH.FLAT",
    "BREADTH.KNOWN_DENOM",
    "FLOW.F10.NET",
    "FLOW.TUSHARE.LARGE_NET",
    "EVENT.JIUYAN",
    "MATERIAL.JIUYAN",
)


# B/C indicators are deliberately represented only by their rejection path.
# Reasons are specific enough for callers to diagnose the missing evidence.
_BLOCKED_INDICATORS: dict[str, tuple[AvailabilityStatus, str]] = {
    "SECURITY.BOARD": (AvailabilityStatus.BLOCKED, "BLOCKED_HISTORICAL_BOARD_EVIDENCE"),
    "SECURITY.ST": (AvailabilityStatus.BLOCKED, "BLOCKED_HISTORICAL_ST_COVERAGE"),
    "SECURITY.HALT": (AvailabilityStatus.UNKNOWN, "UNKNOWN_AUTHORITATIVE_HALT_SOURCE"),
    "SECURITY.LIMIT_REGIME": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "ID.MAP": (AvailabilityStatus.BLOCKED, "BLOCKED_IDENTITY_AUTHORITY"),
    "SERIES.PROVIDER": (AvailabilityStatus.BLOCKED, "BLOCKED_SERIES_DEFINITION"),
    "SERIES.CURRENT": (AvailabilityStatus.BLOCKED, "BLOCKED_C3_SCOPE_WEIGHT_ANCHOR"),
    "SERIES.PIT": (AvailabilityStatus.BLOCKED, "UNKNOWN_KNOWN_AT"),
    "EQ.LIMIT_UP": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.LIMIT_DOWN": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.STREAK": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_AND_HALT_EVIDENCE"),
    "BREADTH.LIMIT_UP_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_FACT_COVERAGE"),
    "BREADTH.LIMIT_DOWN_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_FACT_COVERAGE"),
    "BREADTH.STREAK_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "BREADTH.MAX_STREAK": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "BREADTH.LOSS_EFFECT_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_FACT_COVERAGE"),
    "EQ.LIMIT_UP_PRICE": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.LIMIT_DOWN_PRICE": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.BIG_BULL_AMPLITUDE": (AvailabilityStatus.BLOCKED, "OWNER_CONFIRMATION_PENDING_GE_COMPARISON"),
    "RELAY.FIRST_QUEUE": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "RELAY.STREAK_QUEUE": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "RELAY.RED_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.BIG_LOSS_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.UP_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.OBSERVED_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.MISSING_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.RED_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.BIG_LOSS_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.UP_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.ONE_TO_TWO_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.STREAK_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.NOT_UP_GREEN_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "FLOW.TRADED_AMOUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_SCOPE_COVERAGE"),
    "FLOW.RANK": (AvailabilityStatus.BLOCKED, "BLOCKED_RANK_TIE_POLICY"),
    # Erratum (integration v0.1 §5): the snapshot_agg official hotspot
    # rank port now exists (read_official_hotspots); EVENT.JYHF stays the
    # separate matched-event indicator, still without an entrypoint.
    "EVENT.JYHF": (AvailabilityStatus.UNKNOWN, "UNKNOWN_JYHF_MATCHED_EVENT_ENTRYPOINT"),
    "IDX.PREV_CLOSE": (AvailabilityStatus.BLOCKED, "BLOCKED_UPSTREAM_DEFAULT_ZERO"),
    "IDX.PCT_CHG": (AvailabilityStatus.BLOCKED, "BLOCKED_UPSTREAM_DEFAULT_ZERO"),
    "IDX.AMOUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_NUMERIC_PROFILE"),
}


def indicator_availability(indicator_id: str) -> IndicatorAvailability:
    if indicator_id == "FLOW.F10.NET":
        return IndicatorAvailability(
            indicator_id,
            AvailabilityStatus.SOURCE_RETIRED,
            "SOURCE_RETIRED",
        )
    if indicator_id in A_CLASS_INDICATORS:
        return IndicatorAvailability(indicator_id, AvailabilityStatus.AVAILABLE, None)
    blocked = _BLOCKED_INDICATORS.get(indicator_id)
    if blocked is not None:
        return IndicatorAvailability(indicator_id, blocked[0], blocked[1])
    return IndicatorAvailability(
        indicator_id,
        AvailabilityStatus.BLOCKED,
        "UNSUPPORTED_INDICATOR",
    )


# ---------------------------------------------------------------------------
# Official-root snapshot credentials (integration contract v0.1 §5.1-§5.3,
# F-02/F-03, R3-02).  Content identity (spec/rows/hash/database/binding and
# content-deterministic diagnostics) is kept apart from run audit fields
# (read_at / run_diagnostics): only the former enters directory_view,
# digests and natural keys.
# ---------------------------------------------------------------------------

RUN_BOUND_SNAPSHOT_NOT_PUBLICATION = "RUN_BOUND_SNAPSHOT_NOT_PUBLICATION"
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class SnapshotContentIdentity:
    snapshot_kind: str
    snapshot_id: str
    hash_spec_name: str
    row_count: int
    content_hash: str
    database_identity: str
    read_semantics: str = "CURRENT_READ"
    binding_annotation: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        for label, value in (
            ("snapshot_kind", self.snapshot_kind),
            ("snapshot_id", self.snapshot_id),
            ("hash_spec_name", self.hash_spec_name),
            ("database_identity", self.database_identity),
        ):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{label} must be a non-empty string")
        if not isinstance(self.content_hash, str) or not _SHA256_HEX.fullmatch(self.content_hash):
            raise ValueError("content_hash must be lowercase SHA-256 hex")
        if not isinstance(self.row_count, int) or self.row_count < 0:
            raise ValueError("row_count must be a non-negative int")
        if self.read_semantics != "CURRENT_READ":
            raise ValueError("snapshot read_semantics must be CURRENT_READ")


@dataclass(frozen=True)
class DirectorySnapshotView:
    """directory_view: the two snapshot content identities, no read_at."""

    catalog: SnapshotContentIdentity
    taxonomy: SnapshotContentIdentity

    def __post_init__(self) -> None:
        if self.catalog.snapshot_kind != "official_root_catalog_v1":
            raise ValueError("catalog identity must be official_root_catalog_v1")
        if self.taxonomy.snapshot_kind != "taxonomy_v1":
            raise ValueError("taxonomy identity must be taxonomy_v1")
        if self.taxonomy.binding_annotation != RUN_BOUND_SNAPSHOT_NOT_PUBLICATION:
            raise ValueError("taxonomy identity must carry RUN_BOUND_SNAPSHOT_NOT_PUBLICATION")


def _diagnostic_digest_json(d: Diagnostic) -> dict:
    return {
        "code": d.code,
        "field": d.field,
        "key": list(d.key) if d.key is not None else None,
        "message": d.message,
    }


def snapshot_content_identity_digest_json(identity: SnapshotContentIdentity) -> dict:
    return {
        "binding_annotation": identity.binding_annotation,
        "content_hash": identity.content_hash,
        "database_identity": identity.database_identity,
        "diagnostics": [_diagnostic_digest_json(d) for d in identity.diagnostics],
        "hash_spec_name": identity.hash_spec_name,
        "read_semantics": identity.read_semantics,
        "row_count": identity.row_count,
        "snapshot_id": identity.snapshot_id,
        "snapshot_kind": identity.snapshot_kind,
    }


def directory_view_digest_json(view: DirectorySnapshotView | None) -> dict | None:
    if view is None:
        return None
    return {
        "catalog": snapshot_content_identity_digest_json(view.catalog),
        "taxonomy": snapshot_content_identity_digest_json(view.taxonomy),
    }


@dataclass(frozen=True)
class OfficialL1CatalogRow:
    # Exactly the official_root_catalog_v1 columns.
    subject_key: str
    subject_name: str
    parent_subject_key: str | None
    node_level: int
    source_type: str
    ingest_batch_id: str


@dataclass(frozen=True)
class TaxonomyEdgeRow:
    # Exactly the taxonomy_v1 columns (source id projected away).
    parent_subject_key: str
    child_subject_key: str
    relation_type: str
    source_file: str | None


@dataclass(frozen=True)
class OfficialL1CatalogSnapshot:
    status: str  # COMPLETE / BLOCKED / FAILED (empty, hash mismatch and read failure stay distinct)
    rows: tuple[OfficialL1CatalogRow, ...]
    content_identity: SnapshotContentIdentity | None
    read_at: datetime
    run_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class TaxonomyEdgesSnapshot:
    status: str  # COMPLETE / BLOCKED / FAILED
    rows: tuple[TaxonomyEdgeRow, ...]
    content_identity: SnapshotContentIdentity | None
    read_at: datetime
    run_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class SnapshotRunAuditEntry:
    snapshot_kind: str
    snapshot_id: str
    content_hash: str
    hash_spec_name: str
    row_count: int
    database_identity: str
    read_at: datetime
    read_semantics: str = "CURRENT_READ"
    run_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class DirectorySnapshotRunAuditRecord:
    """Per-run audit (R3-02); persisted by the assembly, never in payloads."""

    run_id: str
    correlation_id: str
    catalog: SnapshotRunAuditEntry
    taxonomy: SnapshotRunAuditEntry


def snapshot_run_audit_entry(
    identity: SnapshotContentIdentity,
    *,
    read_at: datetime,
    run_diagnostics: tuple[Diagnostic, ...] = (),
) -> SnapshotRunAuditEntry:
    return SnapshotRunAuditEntry(
        snapshot_kind=identity.snapshot_kind,
        snapshot_id=identity.snapshot_id,
        content_hash=identity.content_hash,
        hash_spec_name=identity.hash_spec_name,
        row_count=identity.row_count,
        database_identity=identity.database_identity,
        read_at=read_at,
        read_semantics=identity.read_semantics,
        run_diagnostics=run_diagnostics,
    )


@dataclass(frozen=True)
class HotspotBatchCredential:
    """snapshot_agg build-run credential (B-3); warnings/finished_at are
    carried for reconciliation only and never enter digests, natural keys
    or EvidenceRef idempotency fields."""

    provider: str
    run_id: int
    status: str
    affected_rows: int
    row_count: int
    warnings: tuple[str, ...] = ()
    finished_at: datetime | None = None


def validate_mapping_paths(
    mapping_paths: tuple[tuple[str, ...], ...],
    *,
    root_id: str | None,
    root_mapping_path: tuple[str, ...],
    label: str,
) -> None:
    """F-01: all paths root-first, deduplicated, lexicographic; the single
    root_mapping_path is exactly the first path (both empty when no root)."""
    if tuple(sorted(set(mapping_paths))) != tuple(mapping_paths):
        raise ValueError(f"{label}.mapping_paths must be deduplicated and sorted")
    if root_id is None:
        if mapping_paths != () or root_mapping_path != ():
            raise ValueError(f"{label} without a root must have empty paths")
        return
    if not mapping_paths or root_mapping_path != mapping_paths[0]:
        raise ValueError(f"{label}.root_mapping_path must equal mapping_paths[0]")
    if any(not path or path[0] != root_id for path in mapping_paths):
        raise ValueError(f"{label}.mapping_paths must all be root-first")


# ---------------------------------------------------------------------------
# Stage-2 read-only ports (13-item ruling items 7/12 + DF-07 B8/B9).
# New DTOs only: no stage-1 DTO is reshaped, so pinned stage-1 assets keep
# decoding under the exact typed-JSON field-set rule.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class JiuyanCommittedBatchHeader:
    """Committed Jiuyan batch header identity/counts/SHA only (no raw text)."""

    batch_id: str
    trade_date: date
    source_sha256: str
    imported_at: datetime
    group_count: int
    member_count: int
    status: str


@dataclass(frozen=True)
class Df07LimitFactRow:
    stock_id: str
    code6: str
    trade_date: date
    status: str  # LIMIT_UP / LIMIT_DOWN / NORMAL / UNKNOWN / NOT_APPLICABLE
    is_st: bool | None
    board: str | None  # STAR / CHINEXT / BSE / MAIN / None (unproven)
    has_bar: bool
    close: Decimal | None
    pre_close: Decimal | None
    list_date: date | None
    new_listing: bool | None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Df07LimitFactsSnapshot:
    status: str  # COMPLETE / BLOCKED / FAILED
    trade_date: date
    rows: tuple[Df07LimitFactRow, ...]
    content_hash: str | None
    calendar_basis: str  # SSE_ONLY_UNPROVEN_FOR_SZSE_BSE
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ThsHotReasonRow:
    code6: str
    reason_raw: str | None
    reason_tags: tuple[str, ...]
    collected_at: datetime | None
    trade_date: date | None = None
    source_name: str | None = None


@dataclass(frozen=True)
class ThsHotReasonSnapshot:
    status: str  # COMPLETE / BLOCKED / FAILED
    trade_date: date
    rows: tuple[ThsHotReasonRow, ...]
    content_hash: str | None
    diagnostics: tuple[Diagnostic, ...] = ()
