"""Resolver H2-01..21 transcribed verbatim from ai_theme_app main
77f34fe042ec615d9f2fa387e2aaf58c5be73065
stock_processing_service/tests/unit/test_u01_official_root_resolver.py
(imports re-pointed only; pure rows + real hashes, zero mocks).

RM01..31 (test_u01_root_mapping.py) per-item disposition, stage 1:
- Row semantics RM01 direct L1, RM02 L2, RM03 L3 path, RM04 multi-parent
  converging, RM05 multi-root, RM06 no-parent kept, RM07 structural top,
  RM08 cycle, RM15 same-name different ids: covered by H2 below plus the
  M04 adapter tests (all paths, root-first, UNKNOWN rows kept).
- RM10 non-numeric key: covered in M04 adapter test (NON_NUMERIC_KEY).
- Not applicable, formal assembly/admission not transplanted (§5.3):
  RM09 trade-date mapper input, RM11/RM12/RM13 key verification &
  provenance, RM14 unverified-edge gate, RM16-RM20 batch gates,
  RM21-RM25 admission policy/groups, RM26 mapper DTO face,
  RM28-RM31 empty-batch policy.  None is counted as PASS.
- RM27 static forbidden references: checked by stage-1 grep closure
  (no ancestors main chain / old triple in M04/M05), not a unit PASS.
"""

from __future__ import annotations

from copy import deepcopy

import pytest

from core.contracts.u01_snapshot_contract import (
    ContractError,
    PITStatus,
    SNAPSHOT_HASH_SPECS,
    SnapshotRef,
    hash_row_stream,
)
from engines.theme_engine.official_root_resolver import (
    OfficialRootResolver,
    RootResolutionStatus,
)


DB = "db.test:5432/stock_data_test"
CATALOG = [
    {
        "subject_key": "100",
        "subject_name": "Root A",
        "parent_subject_key": None,
        "node_level": 1,
        "source_type": "jyhf_full_theme_list",
        "ingest_batch_id": "batch-a",
    },
    {
        "subject_key": "200",
        "subject_name": "Root B",
        "parent_subject_key": None,
        "node_level": 1,
        "source_type": "jyhf_full_theme_list",
        "ingest_batch_id": "batch-a",
    },
]
TAXONOMY = [
    {
        "parent_subject_key": "100",
        "child_subject_key": "110",
        "relation_type": "parent",
        "source_file": None,
    },
    {
        "parent_subject_key": "110",
        "child_subject_key": "111",
        "relation_type": "parent",
        "source_file": None,
    },
    {
        "parent_subject_key": "100",
        "child_subject_key": "900",
        "relation_type": "parent",
        "source_file": None,
    },
    {
        "parent_subject_key": "200",
        "child_subject_key": "900",
        "relation_type": "parent",
        "source_file": None,
    },
    {
        "parent_subject_key": "701",
        "child_subject_key": "700",
        "relation_type": "parent",
        "source_file": None,
    },
    {
        "parent_subject_key": "700",
        "child_subject_key": "701",
        "relation_type": "parent",
        "source_file": None,
    },
    {
        "parent_subject_key": "899",
        "child_subject_key": "800",
        "relation_type": "parent",
        "source_file": None,
    },
]


def ref(kind: str, snapshot_id: str, rows: list[dict], *, db: str = DB) -> SnapshotRef:
    return SnapshotRef(
        snapshot_kind=kind,
        snapshot_id=snapshot_id,
        database_identity=db,
        content_hash=hash_row_stream(rows, SNAPSHOT_HASH_SPECS[kind]),
        hash_spec=SNAPSHOT_HASH_SPECS[kind],
        pit_status=PITStatus.SOURCE_AVAILABILITY_UNKNOWN,
        pit_evidence_refs=(),
    )


def resolver(
    catalog: list[dict] | None = None,
    taxonomy: list[dict] | None = None,
    *,
    catalog_ref: SnapshotRef | None = None,
    taxonomy_ref: SnapshotRef | None = None,
) -> OfficialRootResolver:
    catalog_rows = deepcopy(CATALOG if catalog is None else catalog)
    taxonomy_rows = deepcopy(TAXONOMY if taxonomy is None else taxonomy)
    return OfficialRootResolver(
        catalog_rows,
        catalog_snapshot_ref=catalog_ref
        or ref("official_root_catalog_v1", "batch-a", catalog_rows),
        taxonomy_records=taxonomy_rows,
        taxonomy_snapshot_ref=taxonomy_ref
        or ref("taxonomy_v1", "taxonomy-a", taxonomy_rows),
    )


def test_h2_01_direct_l1():
    result = resolver().resolve("100")
    assert result.status is RootResolutionStatus.RESOLVED
    assert result.root_keys == ("100",)
    assert result.mapping_paths == (("100",),)
    assert result.diagnostics == ()


def test_h2_02_l2_to_l1():
    result = resolver().resolve("110")
    assert result.status is RootResolutionStatus.RESOLVED
    assert result.root_keys == ("100",)
    assert result.mapping_paths == (("110", "100"),)


def test_h2_03_l3_to_l2_to_l1():
    result = resolver().resolve("111")
    assert result.status is RootResolutionStatus.RESOLVED
    assert result.mapping_paths == (("111", "110", "100"),)


def test_h2_04_multi_parent_multi_root_is_preserved():
    result = resolver().resolve("900")
    assert result.status is RootResolutionStatus.MULTI_ROOT
    assert result.root_keys == ("100", "200")
    assert result.mapping_paths == (("900", "100"), ("900", "200"))
    assert result.diagnostics == ("MULTI_PARENT:900:100|200",)


def test_h2_05_many_subjects_are_deduplicated_and_sorted():
    results = resolver().resolve_many(("900", "110", "110"))
    assert tuple(result.subject_key for result in results) == ("110", "900")
    assert results[0].root_keys == ("100",)
    assert results[1].root_keys == ("100", "200")


def test_h2_06_parentless_subject_is_not_empty_success():
    result = resolver().resolve("999")
    assert result.status is RootResolutionStatus.UNRESOLVED
    assert result.root_keys == ()
    assert result.mapping_paths == ()
    assert result.diagnostics == ("NO_PARENT:999",)


def test_h2_07_non_official_terminal_is_not_a_root():
    result = resolver().resolve("800")
    assert result.status is RootResolutionStatus.UNRESOLVED
    assert result.root_keys == ()
    assert result.mapping_paths == ()
    assert result.diagnostics == ("NON_OFFICIAL_TERMINAL:899",)


def test_h2_08_cycle_is_visible():
    result = resolver().resolve("700")
    assert result.status is RootResolutionStatus.CYCLE
    assert result.root_keys == ()
    assert result.diagnostics == ("TAXONOMY_CYCLE:700->701->700",)


def test_h2_09_blank_subject_key_fails_closed():
    with pytest.raises(ContractError, match="subject_key must be a non-empty string"):
        resolver().resolve("")


def test_h2_10_catalog_hash_mismatch_is_rejected_before_use():
    bad_ref = SnapshotRef(
        snapshot_kind="official_root_catalog_v1",
        snapshot_id="batch-a",
        database_identity=DB,
        content_hash="0" * 64,
        hash_spec=SNAPSHOT_HASH_SPECS["official_root_catalog_v1"],
        pit_status=PITStatus.SOURCE_AVAILABILITY_UNKNOWN,
        pit_evidence_refs=(),
    )
    with pytest.raises(ContractError, match="catalog content hash mismatch"):
        resolver(catalog_ref=bad_ref)


def test_h2_11_tampered_parent_fails_hash_before_semantics():
    rows = deepcopy(CATALOG)
    rows[0]["parent_subject_key"] = ""
    with pytest.raises(ContractError, match="catalog content hash mismatch"):
        resolver(rows, catalog_ref=ref("official_root_catalog_v1", "batch-a", CATALOG))


def test_h2_12_empty_string_parent_is_invalid_even_with_matching_hash():
    rows = deepcopy(CATALOG)
    rows[0]["parent_subject_key"] = ""
    with pytest.raises(ContractError, match="parent cannot be an empty string"):
        resolver(rows)


def test_h2_13_empty_batch_id_is_invalid():
    with pytest.raises(ContractError, match="snapshot_id must be a non-empty string"):
        SnapshotRef(
            snapshot_kind="official_root_catalog_v1",
            snapshot_id="",
            database_identity=DB,
            content_hash="0" * 64,
            hash_spec=SNAPSHOT_HASH_SPECS["official_root_catalog_v1"],
            pit_status=PITStatus.SOURCE_AVAILABILITY_UNKNOWN,
            pit_evidence_refs=(),
        )


def test_h2_14_mixed_catalog_batches_are_rejected():
    rows = deepcopy(CATALOG)
    rows[0]["ingest_batch_id"] = "batch-b"
    with pytest.raises(ContractError, match="differs from explicit snapshot batch"):
        resolver(rows)


def test_h2_15_duplicate_root_key_is_rejected():
    rows = deepcopy(CATALOG)
    rows.append(deepcopy(rows[0]))
    with pytest.raises(ContractError, match="duplicate official root subject_key"):
        resolver(rows)


def test_h2_16_cross_database_snapshots_are_accepted():
    # Design section 2A.5 binds each asset to its own database (in
    # the published model the catalog and the edge set live in
    # different databases); the resolver accepts the pair, and
    # binding the pair to one verified publication is enforced
    # downstream by the mapper and the formal assembly.
    taxonomy_ref = ref(
        "taxonomy_v1", "taxonomy-a", TAXONOMY, db="db.test:5433/stock_data_test"
    )
    instance = resolver(taxonomy_ref=taxonomy_ref)
    assert instance.taxonomy_snapshot_ref.database_identity == (
        "db.test:5433/stock_data_test"
    )
    assert instance.catalog_snapshot_ref.database_identity == DB
    result = instance.resolve("111")
    assert result.status is RootResolutionStatus.RESOLVED
    assert result.root_keys == ("100",)


def test_h2_17_wrong_catalog_snapshot_kind_is_rejected():
    wrong_ref = ref("taxonomy_v1", "taxonomy-a", TAXONOMY)
    with pytest.raises(ContractError, match="normative official_root_catalog_v1"):
        resolver(catalog_ref=wrong_ref)


def test_h2_18_taxonomy_hash_mismatch_is_rejected():
    bad_ref = SnapshotRef(
        snapshot_kind="taxonomy_v1",
        snapshot_id="taxonomy-a",
        database_identity=DB,
        content_hash="0" * 64,
        hash_spec=SNAPSHOT_HASH_SPECS["taxonomy_v1"],
        pit_status=PITStatus.SOURCE_AVAILABILITY_UNKNOWN,
        pit_evidence_refs=(),
    )
    with pytest.raises(ContractError, match="taxonomy content hash mismatch"):
        resolver(taxonomy_ref=bad_ref)


def test_h2_19_duplicate_taxonomy_edge_is_rejected():
    rows = deepcopy(TAXONOMY)
    rows.append(deepcopy(rows[0]))
    with pytest.raises(ContractError, match="duplicate taxonomy edge"):
        resolver(taxonomy=rows)


def test_h2_20_blank_taxonomy_parent_is_rejected():
    rows = deepcopy(TAXONOMY)
    rows[0]["parent_subject_key"] = ""
    with pytest.raises(
        ContractError, match="taxonomy parent_subject_key must be a non-empty string"
    ):
        resolver(taxonomy=rows)


def test_h2_21_explicit_catalog_batch_names_are_data_not_code_rules():
    results = []
    for batch in ("phase_d_20261029", "p2_phase1_subject_node"):
        catalog = [
            {
                "subject_key": "100",
                "subject_name": "Root A",
                "parent_subject_key": None,
                "node_level": 1,
                "source_type": "jyhf_full_theme_list",
                "ingest_batch_id": batch,
            }
        ]
        taxonomy = [
            {
                "parent_subject_key": "100",
                "child_subject_key": "110",
                "relation_type": "parent",
                "source_file": None,
            }
        ]
        instance = resolver(
            catalog,
            taxonomy,
            catalog_ref=ref("official_root_catalog_v1", batch, catalog),
            taxonomy_ref=ref("taxonomy_v1", f"taxonomy:{batch}", taxonomy),
        )
        assert instance.resolve("110") == instance.resolve("110")
        results.append(instance.resolve("110"))
    assert results[0].root_keys == results[1].root_keys == ("100",)
