"""Pure snapshot fixtures: constructed rows + real transplanted hashes."""
from dataclasses import asdict
from datetime import datetime, timezone

from core.contracts.m01 import (
    RUN_BOUND_SNAPSHOT_NOT_PUBLICATION, Diagnostic, DirectorySnapshotView,
    OfficialL1CatalogRow, OfficialL1CatalogSnapshot, SnapshotContentIdentity,
    TaxonomyEdgeRow, TaxonomyEdgesSnapshot,
)
from core.contracts.u01_snapshot_contract import SNAPSHOT_HASH_SPECS, hash_row_stream

READ_AT = datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc)
BATCH = "phase_d_test"
DB = "127.0.0.1:5432/stock_data_test"


def catalog_snapshot(roots=(("1001", "医药生物"), ("1002", "算力基础设施")), *, batch=BATCH):
    rows = tuple(OfficialL1CatalogRow(k, n, None, 1, "jyhf_full_theme_list", batch) for k, n in roots)
    h = hash_row_stream([asdict(r) for r in rows], SNAPSHOT_HASH_SPECS["official_root_catalog_v1"])
    return OfficialL1CatalogSnapshot("COMPLETE", rows, SnapshotContentIdentity(
        "official_root_catalog_v1", batch, "official_root_catalog_v1", len(rows), h, DB), READ_AT)


def taxonomy_snapshot(edges=(("1001", "10"), ("1002", "20"))):
    rows = tuple(TaxonomyEdgeRow(p, c, "child", None) for p, c in edges)
    h = hash_row_stream([asdict(r) for r in rows], SNAPSHOT_HASH_SPECS["taxonomy_v1"])
    return TaxonomyEdgesSnapshot("COMPLETE", rows, SnapshotContentIdentity(
        "taxonomy_v1", f"taxonomy_v1:{h}", "taxonomy_v1", len(rows), h, DB,
        binding_annotation=RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
        diagnostics=(Diagnostic(RUN_BOUND_SNAPSHOT_NOT_PUBLICATION, f"rows={len(rows)}, content_hash={h}"),)), READ_AT)


def snapshot_view(catalog=None, taxonomy=None):
    c = catalog or catalog_snapshot(); t = taxonomy or taxonomy_snapshot()
    return DirectorySnapshotView(c.content_identity, t.content_identity)
