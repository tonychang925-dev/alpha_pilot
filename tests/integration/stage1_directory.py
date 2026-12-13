"""Shared real directory-snapshot injection for stage-1 integration tests.

Reads each snapshot once through M01 with the assembly's explicit batch and
signed hashes.  It contains no SQL and no substitute data.
"""

from core.contracts.m01 import DirectorySnapshotView
from runtime.e2e_stage1 import (
    SIGNED_CATALOG_HASH, SIGNED_TAXONOMY_HASH, SIGNED_TAXONOMY_ROWS,
    VERIFIED_BATCH_ID,
)


def load_directory_snapshots(m01, purpose):
    catalog = m01.read_official_l1_catalog(
        verified_batch_id=VERIFIED_BATCH_ID, purpose=purpose,
        expected_content_hash=SIGNED_CATALOG_HASH)
    taxonomy = m01.read_taxonomy_edges(
        purpose=purpose, signed_row_count=SIGNED_TAXONOMY_ROWS,
        signed_content_hash=SIGNED_TAXONOMY_HASH)
    if catalog.status != "COMPLETE" or taxonomy.status != "COMPLETE" \
            or catalog.content_identity is None or taxonomy.content_identity is None:
        raise AssertionError(
            f"directory snapshots not COMPLETE: {catalog.status} {catalog.run_diagnostics}; "
            f"{taxonomy.status} {taxonomy.run_diagnostics}")
    return catalog, taxonomy, DirectorySnapshotView(
        catalog.content_identity, taxonomy.content_identity)


def absent_numeric_key(catalog, taxonomy):
    known = {r.subject_key for r in catalog.rows}
    known.update(r.parent_subject_key for r in taxonomy.rows)
    known.update(r.child_subject_key for r in taxonomy.rows)
    candidate = 999999999
    while str(candidate) in known:
        candidate += 1
    return str(candidate)
