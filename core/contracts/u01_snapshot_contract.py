"""U01 snapshot hash specs / SnapshotRef, transplanted verbatim (semantics unchanged).

Source: ai_theme_app main 77f34fe042ec615d9f2fa387e2aaf58c5be73065,
stock_processing_service/domain/contracts/u01_run_contract.py
(lines 21-44, 85-246, 577-587; the full six-spec SNAPSHOT_HASH_SPECS table is
copied whole so no spec is silently altered).  Integration contract v0.1
section 5.1/5.3.  Code transcription only; no runtime cross-repo import.
CURRENT_READ assembly uses PITStatus.PIT_UNVERIFIED with empty
pit_evidence_refs (registered engineering shape; no PIT claim).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
import re
from typing import Any, Iterable, Mapping

import jcs


_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ORDER_RE = re.compile(r"^([a-z][a-z0-9_]*) ASC NULLS FIRST$")


class ContractError(ValueError):
    """A fail-closed contract violation."""


def _non_empty(label: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{label} must be a non-empty string")


def _sha256(label: str, value: str) -> None:
    if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
        raise ContractError(f"{label} must be lowercase SHA-256 hex")


class PITStatus(str, Enum):
    AS_KNOWN_AT_T_PROVEN = "AS_KNOWN_AT_T_PROVEN"
    AS_KNOWN_AT_T_PLUS_1_OPEN = "AS_KNOWN_AT_T_PLUS_1_OPEN"
    POST_HOC_RESEARCH_ONLY = "POST_HOC_RESEARCH_ONLY"
    PIT_UNVERIFIED = "PIT_UNVERIFIED"
    SOURCE_AVAILABILITY_UNKNOWN = "SOURCE_AVAILABILITY_UNKNOWN"


@dataclass(frozen=True)
class SnapshotHashSpec:
    """Exact projected columns and deterministic row order for a snapshot hash."""

    name: str
    columns: tuple[str, ...]
    order_by: tuple[str, ...]

    def __post_init__(self) -> None:
        _non_empty("hash spec name", self.name)
        if not self.columns or len(set(self.columns)) != len(self.columns):
            raise ContractError("snapshot hash columns must be non-empty and unique")
        order_columns: list[str] = []
        for term in self.order_by:
            match = _ORDER_RE.fullmatch(term)
            if match is None:
                raise ContractError(f"unsupported ORDER BY term: {term!r}")
            order_columns.append(match.group(1))
        if not order_columns or any(column not in self.columns for column in order_columns):
            raise ContractError("ORDER BY columns must be a non-empty subset of projected columns")

    @property
    def order_columns(self) -> tuple[str, ...]:
        return tuple(_ORDER_RE.fullmatch(term).group(1) for term in self.order_by)  # type: ignore[union-attr]


SNAPSHOT_HASH_SPECS: Mapping[str, SnapshotHashSpec] = {
    "jyhf_event_subject_v1": SnapshotHashSpec(
        name="jyhf_event_subject_v1",
        columns=(
            "event_id", "subject_key", "event_source_trace_id", "map_source_trace_id",
            "source_category", "mapping_source", "event_time", "mapped_at",
            "source_available_at", "summary_content_hash",
        ),
        order_by=("event_id ASC NULLS FIRST", "subject_key ASC NULLS FIRST"),
    ),
    "jiuyan_raw_v1": SnapshotHashSpec(
        name="jiuyan_raw_v1",
        columns=(
            "trade_date", "stock_code", "field_name", "expound_content_hash",
            "source_file", "source_sha256", "loaded_at",
        ),
        order_by=(
            "trade_date ASC NULLS FIRST", "stock_code ASC NULLS FIRST",
            "field_name ASC NULLS FIRST",
        ),
    ),
    "official_root_catalog_v1": SnapshotHashSpec(
        name="official_root_catalog_v1",
        columns=(
            "subject_key", "subject_name", "parent_subject_key", "node_level",
            "source_type", "ingest_batch_id",
        ),
        order_by=("subject_key ASC NULLS FIRST",),
    ),
    "taxonomy_v1": SnapshotHashSpec(
        name="taxonomy_v1",
        columns=(
            "parent_subject_key", "child_subject_key", "relation_type", "source_file",
        ),
        order_by=(
            "parent_subject_key ASC NULLS FIRST", "child_subject_key ASC NULLS FIRST",
            "relation_type ASC NULLS FIRST",
        ),
    ),
    "taxonomy_node_universe_v1": SnapshotHashSpec(
        name="taxonomy_node_universe_v1",
        columns=("subject_key",),
        order_by=("subject_key ASC NULLS FIRST",),
    ),
    "subject_membership_v1": SnapshotHashSpec(
        name="subject_membership_v1",
        columns=(
            "trade_date", "subject_key", "stock_id", "ingest_batch_id",
            "source_available_at",
        ),
        order_by=(
            "trade_date ASC NULLS FIRST", "subject_key ASC NULLS FIRST",
            "stock_id ASC NULLS FIRST",
        ),
    ),
}


def canonical_json_v1(value: Any) -> bytes:
    """RFC 8785/JCS bytes; NaN/Infinity and non-JSON values are rejected."""

    try:
        return jcs.canonicalize(value)
    except (TypeError, ValueError) as exc:
        raise ContractError(f"value is not canonical_json_v1 compatible: {exc}") from exc


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json_v1(value)).hexdigest()


def hash_row_stream(rows: Iterable[Mapping[str, Any]], spec: SnapshotHashSpec) -> str:
    """Hash exact row projections after the spec's deterministic ascending order."""

    projected: list[dict[str, Any]] = []
    expected = set(spec.columns)
    for index, row in enumerate(rows):
        if set(row) != expected:
            raise ContractError(
                f"row {index} columns mismatch: expected={spec.columns!r}, got={tuple(row)!r}"
            )
        projected.append({column: row[column] for column in spec.columns})
    projected.sort(key=lambda row: tuple(_sortable(row[column]) for column in spec.order_columns))
    return canonical_sha256(
        {
            "spec": spec.name,
            "columns": list(spec.columns),
            "order_by": list(spec.order_by),
            "rows": projected,
        }
    )


@dataclass(frozen=True)
class SnapshotRef:
    snapshot_kind: str
    snapshot_id: str
    database_identity: str
    content_hash: str
    hash_spec: SnapshotHashSpec
    pit_status: PITStatus
    pit_evidence_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        for label, value in (
            ("snapshot_kind", self.snapshot_kind),
            ("snapshot_id", self.snapshot_id),
            ("database_identity", self.database_identity),
        ):
            _non_empty(label, value)
        _sha256("content_hash", self.content_hash)
        if any(not ref.strip() for ref in self.pit_evidence_refs):
            raise ContractError("pit_evidence_refs cannot contain blank values")
        if len(set(self.pit_evidence_refs)) != len(self.pit_evidence_refs):
            raise ContractError("pit_evidence_refs cannot contain duplicates")
        if not self.pit_evidence_refs and self.pit_status is PITStatus.AS_KNOWN_AT_T_PROVEN:
            raise ContractError("AS_KNOWN_AT_T_PROVEN requires concrete PIT evidence refs")

    def identity_payload(self) -> dict[str, Any]:
        return {
            "snapshot_kind": self.snapshot_kind,
            "snapshot_id": self.snapshot_id,
            "database_identity": self.database_identity,
            "content_hash": self.content_hash,
            "hash_spec": {
                "name": self.hash_spec.name,
                "columns": list(self.hash_spec.columns),
                "order_by": list(self.hash_spec.order_by),
            },
            "pit_status": self.pit_status.value,
            "pit_evidence_refs": sorted(self.pit_evidence_refs),
        }

    @property
    def identity_hash(self) -> str:
        return canonical_sha256(self.identity_payload())


def _sortable(value: Any) -> tuple[int, Any]:
    if value is None:
        return (0, b"")
    if isinstance(value, bool):
        return (1, canonical_json_v1(value))
    if isinstance(value, (int, float)):
        canonical_json_v1(value)  # reject NaN/Infinity before comparison
        return (2, value)
    if isinstance(value, str):
        return (3, value.encode("utf-8"))
    raise ContractError("ORDER BY values must be null, boolean, number, or string")
