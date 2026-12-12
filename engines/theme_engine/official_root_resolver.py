"""Deterministic official-L1 resolver shared by both CH4 M01-U01 lanes.

The resolver consumes only explicitly identified, content-hash-verified catalog
and taxonomy snapshots.  It performs no I/O, creates no roots, and never picks
one parent when the verified taxonomy exposes more than one.

Transplanted verbatim (semantics unchanged) from ai_theme_app main
77f34fe042ec615d9f2fa387e2aaf58c5be73065,
stock_processing_service/domain/services/u01_official_root_resolver.py
(full 308 lines; only the contract import path is re-pointed to the
transplanted core.contracts.u01_snapshot_contract).  Integration
contract v0.1 section 5.3; no runtime cross-repo import.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, is_dataclass
from enum import Enum
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Sequence

from core.contracts.u01_snapshot_contract import (
    ContractError,
    SNAPSHOT_HASH_SPECS,
    SnapshotRef,
    hash_row_stream,
)


class RootResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    MULTI_ROOT = "MULTI_ROOT"
    CYCLE = "CYCLE"
    UNRESOLVED = "UNRESOLVED"


@dataclass(frozen=True)
class TaxonomyEdge:
    parent_subject_key: str
    child_subject_key: str
    relation_type: str
    source_file: str | None


@dataclass(frozen=True)
class RootResolution:
    status: RootResolutionStatus
    subject_key: str
    root_keys: tuple[str, ...]
    mapping_paths: tuple[tuple[str, ...], ...]
    diagnostics: tuple[str, ...]


class OfficialRootResolver:
    """Resolve subjects upward against one verified official catalog snapshot."""

    def __init__(
        self,
        catalog_records: Iterable[Mapping[str, Any] | Any],
        *,
        catalog_snapshot_ref: SnapshotRef,
        taxonomy_records: Iterable[Mapping[str, Any] | Any],
        taxonomy_snapshot_ref: SnapshotRef,
    ) -> None:
        _validate_snapshot_ref(catalog_snapshot_ref, "official_root_catalog_v1")
        _validate_snapshot_ref(taxonomy_snapshot_ref, "taxonomy_v1")
        # The two assets are independent snapshots and may reside in
        # different databases: the publication contract (design
        # section 2A.5) binds each asset to its own database identity
        # (catalog on the catalog database, node universe and edge set
        # on the taxonomy database).  Each ref is verified against its
        # own content below; that the pair belongs to one verified
        # publication is enforced by the mapper and the formal
        # assembly, which compare these refs against the run's
        # consumed snapshots and the publication verification.

        catalog_rows = _exact_rows(catalog_records, "official_root_catalog_v1")
        taxonomy_rows = _exact_rows(taxonomy_records, "taxonomy_v1")

        # The content identities are checked before any row is consumed as a
        # root or parent edge.  Semantic validation follows hash verification.
        _verify_snapshot_content(catalog_rows, catalog_snapshot_ref, "catalog")
        _verify_snapshot_content(taxonomy_rows, taxonomy_snapshot_ref, "taxonomy")

        root_names = _validate_catalog(catalog_rows, catalog_snapshot_ref.snapshot_id)
        parents = _validate_taxonomy(taxonomy_rows)

        self._catalog_snapshot_ref = catalog_snapshot_ref
        self._taxonomy_snapshot_ref = taxonomy_snapshot_ref
        self._root_names = MappingProxyType(root_names)
        self._parents = MappingProxyType(
            {
                child: tuple(sorted(parent_keys))
                for child, parent_keys in parents.items()
            }
        )
        self._taxonomy_edge_count = len(taxonomy_rows)
        self._cache: dict[str, RootResolution] = {}

    @property
    def catalog_snapshot_ref(self) -> SnapshotRef:
        return self._catalog_snapshot_ref

    @property
    def taxonomy_snapshot_ref(self) -> SnapshotRef:
        return self._taxonomy_snapshot_ref

    @property
    def root_keys(self) -> frozenset:
        return frozenset(self._root_names)

    @property
    def root_catalog_record_count(self) -> int:
        return len(self._root_names)

    @property
    def taxonomy_edge_count(self) -> int:
        return self._taxonomy_edge_count

    def resolve(self, subject_key: str) -> RootResolution:
        key = _numeric_key("subject_key", subject_key)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        if key in self._root_names:
            result = RootResolution(
                status=RootResolutionStatus.RESOLVED,
                subject_key=key,
                root_keys=(key,),
                mapping_paths=((key,),),
                diagnostics=(),
            )
            self._cache[key] = result
            return result

        roots: set[str] = set()
        paths: set[tuple[str, ...]] = set()
        diagnostics: set[str] = set()

        def walk(node: str, path: tuple[str, ...]) -> None:
            if node in path[:-1]:
                diagnostics.add(f"TAXONOMY_CYCLE:{'->'.join(path)}")
                return
            if node in self._root_names:
                roots.add(node)
                paths.add(path)
                return
            parents = self._parents.get(node, ())
            if not parents:
                if len(path) == 1:
                    diagnostics.add(f"NO_PARENT:{node}")
                else:
                    diagnostics.add(f"NON_OFFICIAL_TERMINAL:{node}")
                return
            if len(parents) > 1:
                diagnostics.add(f"MULTI_PARENT:{node}:{'|'.join(parents)}")
            for parent in parents:
                walk(parent, (*path, parent))

        walk(key, (key,))
        if any(item.startswith("TAXONOMY_CYCLE:") for item in diagnostics):
            status = RootResolutionStatus.CYCLE
        elif len(roots) > 1:
            status = RootResolutionStatus.MULTI_ROOT
        elif len(roots) == 1:
            status = RootResolutionStatus.RESOLVED
        else:
            status = RootResolutionStatus.UNRESOLVED

        result = RootResolution(
            status=status,
            subject_key=key,
            root_keys=tuple(sorted(roots)),
            mapping_paths=tuple(sorted(paths)),
            diagnostics=tuple(sorted(diagnostics)),
        )
        self._cache[key] = result
        return result

    def resolve_many(self, subject_keys: Sequence[str]) -> tuple[RootResolution, ...]:
        keys = sorted({_numeric_key("subject_key", key) for key in subject_keys})
        return tuple(self.resolve(key) for key in keys)


def _validate_snapshot_ref(snapshot_ref: SnapshotRef, expected_kind: str) -> None:
    if (
        snapshot_ref.snapshot_kind != expected_kind
        or snapshot_ref.hash_spec != SNAPSHOT_HASH_SPECS[expected_kind]
    ):
        raise ContractError(
            f"snapshot must use the normative {expected_kind} hash spec"
        )
    if not snapshot_ref.snapshot_id.strip():
        raise ContractError(f"{expected_kind} snapshot batch/id must be non-empty")


def _exact_rows(
    records: Iterable[Mapping[str, Any] | Any], spec_name: str
) -> tuple[dict[str, Any], ...]:
    expected = set(SNAPSHOT_HASH_SPECS[spec_name].columns)
    rows: list[dict[str, Any]] = []
    for index, record in enumerate(records):
        if isinstance(record, Mapping):
            row = dict(record)
        elif is_dataclass(record) and not isinstance(record, type):
            row = asdict(record)
        else:
            raise ContractError(
                f"{spec_name} row {index} must be a mapping or dataclass"
            )
        if set(row) != expected:
            raise ContractError(
                f"{spec_name} row {index} columns mismatch: "
                f"expected={SNAPSHOT_HASH_SPECS[spec_name].columns!r}, got={tuple(row)!r}"
            )
        rows.append(
            {column: row[column] for column in SNAPSHOT_HASH_SPECS[spec_name].columns}
        )
    return tuple(rows)


def _verify_snapshot_content(
    rows: tuple[dict[str, Any], ...], snapshot_ref: SnapshotRef, label: str
) -> None:
    actual = hash_row_stream(rows, snapshot_ref.hash_spec)
    if actual != snapshot_ref.content_hash:
        raise ContractError(
            f"{label} content hash mismatch: "
            f"expected={snapshot_ref.content_hash}, actual={actual}"
        )


def _validate_catalog(
    rows: tuple[dict[str, Any], ...], verified_batch_id: str
) -> dict[str, str]:
    if not rows:
        raise ContractError("verified official L1 catalog must not be empty")
    if not verified_batch_id.strip():
        raise ContractError("verified catalog batch id must be non-empty")

    roots: dict[str, str] = {}
    for row in rows:
        key = _numeric_key("official root subject_key", row["subject_key"])
        if key in roots:
            raise ContractError(f"duplicate official root subject_key: {key}")
        name = row["subject_name"]
        if not isinstance(name, str) or not name.strip():
            raise ContractError(f"official root subject_name must be non-empty: {key}")
        parent = row["parent_subject_key"]
        if parent is not None:
            if parent == "":
                raise ContractError(
                    f"official root parent cannot be an empty string: {key}"
                )
            raise ContractError(f"official L1 root cannot have a parent: {key}")
        if row["node_level"] != 1:
            raise ContractError(f"official catalog row is not L1: {key}")
        if row["source_type"] != "jyhf_full_theme_list":
            raise ContractError(f"official root source_type is invalid: {key}")
        batch_id = row["ingest_batch_id"]
        if not isinstance(batch_id, str) or not batch_id.strip():
            raise ContractError(f"official root batch id must be non-empty: {key}")
        if batch_id != verified_batch_id:
            raise ContractError(
                f"official root batch differs from explicit snapshot batch: {key}"
            )
        roots[key] = name
    return roots


def _validate_taxonomy(rows: tuple[dict[str, Any], ...]) -> dict[str, set[str]]:
    if not rows:
        raise ContractError("verified taxonomy snapshot must not be empty")
    parents: dict[str, set[str]] = defaultdict(set)
    identities: set[tuple[str, str, str]] = set()
    for row in rows:
        parent = _non_blank_key(
            "taxonomy parent_subject_key", row["parent_subject_key"]
        )
        child = _non_blank_key("taxonomy child_subject_key", row["child_subject_key"])
        relation_type = row["relation_type"]
        if not isinstance(relation_type, str) or not relation_type.strip():
            raise ContractError("taxonomy relation_type must be non-empty")
        source_file = row["source_file"]
        if source_file is not None and (
            not isinstance(source_file, str) or not source_file.strip()
        ):
            raise ContractError(
                "taxonomy source_file must be None or a non-empty string"
            )
        identity = (parent, child, relation_type)
        if identity in identities:
            raise ContractError(
                f"duplicate taxonomy edge: {parent}->{child}:{relation_type}"
            )
        identities.add(identity)
        parents[child].add(parent)
    return parents


def _numeric_key(label: str, value: Any) -> str:
    value = _non_blank_key(label, value)
    if value != value.strip() or not value.isdigit():
        raise ContractError(f"{label} must be a numeric key: {value!r}")
    return value


def _non_blank_key(label: str, value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{label} must be a non-empty string")
    if value != value.strip():
        raise ContractError(f"{label} cannot contain surrounding whitespace: {value!r}")
    return value
