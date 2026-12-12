"""Controlled AlphaPilot e2e stage-1 assembly root and run entrypoint.

Registered name: ``runtime.e2e_stage1``.  Example (stage 3, after its
backup gate)::

    /opt/miniconda3/bin/python -m runtime.e2e_stage1 \
      --run-id e2e-20261203-run-1 \
      --output /path/to/stage1-reconciliation-run-1.json

The assembly, not a module payload, binds the minimal M05 principal and
injects batch/hashes/cutoff/schema.  5432 is read-only; 5434 credentials
are referenced only through PGPASSFILE.  Directory audit failure stops the
run before anchor/M05 business saving.
"""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, dataclass, is_dataclass
from datetime import date, datetime
from enum import Enum
import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

from core.contracts.m01 import DirectorySnapshotRunAuditRecord, DirectorySnapshotView, snapshot_run_audit_entry
from core.contracts.m05 import CandidateDiscoveryRequest, HotspotBatchReadResult, SaveStatus
from core.contracts.m12 import (
    AssetCategory, CallerKind, ExecutionContext, ExecutionMode, SnapshotDomain,
    VerifiedCallerPrincipal, WritePortKind,
)
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_internal_anchor import (
    ANCHOR_CUTOFF_AT, ANCHOR_SNAPSHOT_VERSION, ANCHOR_TRADE_DATE,
)
from engines.theme_engine.m05_hotspot_discovery import run_m05_candidate_discovery
from runtime.e2e_stage1_adapters import M12M05HistoryAdapter, M12M05SaveAdapter
from runtime.rs05_anchor_loader import load_internal_anchor
from source_adapters.jyhf.m05_m01_bridge import M04ToM05RootMapBridge
from source_adapters.market.m01_postgres import PostgresM01Adapter, psycopg2_connection_factory
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12

PURPOSE = "E2E_STAGE1_20261203_INTERNAL"
SCHEMA = "e2e_20261203_internal"
SOURCE_DSN = "dbname=stock_data_test host=127.0.0.1 port=5432"
M12_CONNECT_PARAMS = {"host": "127.0.0.1", "port": 5434,
                      "dbname": "alphapilot_m12", "user": "alphapilot"}
VERIFIED_BATCH_ID = "phase_d_20261029"
SIGNED_CATALOG_HASH = "dcfff4eb4f57044eb4a6f3ad2f1b499ac57eba543f99b23624fb77e935c93682"
SIGNED_TAXONOMY_ROWS = 8730
SIGNED_TAXONOMY_HASH = "0af67481aa5b019cd04c9b8da06921ced6762084486d5d7abaa6f6ed2f0001d0"
KB = Path("/Users/admin/Documents/ai-theme-knowledge")
MAINLINES_INPUT = KB / "project-control/pan-hou-fu-pan/scripts/ch3_m02_u01/inputs/mainlines-2026-12-03.json"
MAINLINES_STRONG_INPUT = KB / "project-control/pan-hou-fu-pan/scripts/ch3_m02_u01/inputs/mainlines-strong-2026-12-03.json"
MAINLINES_SHA256 = "27c227d05c31c293d7a4dd111f9e07b155fce3b262055236b9727af149319232"
MAINLINES_STRONG_SHA256 = "ea2cb221d87d1b589854aced037de6ae9aaefd415fbe0eccc8263284b24eedc8"
V2_PATH = KB / "project-control/pan-hou-fu-pan/reports/publish-2026-12-03-review-v2.md"
V2_SHA256 = "bf1cf694387d108ea2dc3347e098842e4f207c43cf618c906a76b707b40504c0"


class Stage1Blocked(RuntimeError):
    pass


@dataclass(frozen=True)
class Stage1RunResult:
    run_id: str
    output_path: Path
    save_status: SaveStatus
    pinned_version_ref: str | None
    candidate_set_version: str | None


class _BoundHotspotBatchPort:
    """The one real M01 hotspot read, bound by the assembly (like snapshots)."""
    def __init__(self, result: HotspotBatchReadResult) -> None:
        self._result = result

    def read_official_hotspots(self, *, trade_date: date, batch_id: str | None, purpose: str):
        if trade_date != ANCHOR_TRADE_DATE or batch_id != self._result.batch_id or purpose != PURPOSE:
            raise Stage1Blocked("M05 hotspot request does not match assembly-bound real read")
        return self._result


class _RecordingRootMapBridge(M04ToM05RootMapBridge):
    entries: tuple = ()

    def resolve_deterministic_roots(self, *, subject_keys: Sequence[str], directory_view, purpose: str):
        self.entries = super().resolve_deterministic_roots(
            subject_keys=subject_keys, directory_view=directory_view, purpose=purpose)
        return self.entries


def _principal() -> VerifiedCallerPrincipal:
    return VerifiedCallerPrincipal(
        principal_id="M05", caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({"M05"}),
        allowed_artifact_kinds_by_module={"M05": frozenset({"FIXED_CANDIDATE_SET"})},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_formal_history_domains=frozenset({SnapshotDomain.REGISTRY_LIVE_IDENTITY}))


def _jsonable(value: Any) -> Any:
    if is_dataclass(value):
        return {k: _jsonable(v) for k, v in asdict(value).items()}
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (set, frozenset)):
        return sorted(_jsonable(v) for v in value)
    return value




def run_stage1(*, run_id: str, output_path: Path, correlation_id: str | None = None,
               schema: str = SCHEMA, source_dsn: str = SOURCE_DSN,
               pgpassfile: str | None = DEFAULT_PGPASSFILE) -> Stage1RunResult:
    if not run_id.strip():
        raise ValueError("run_id is required")
    correlation_id = correlation_id or run_id
    if hashlib.sha256(V2_PATH.read_bytes()).hexdigest() != V2_SHA256:
        raise Stage1Blocked("Julia v2 SHA-256 mismatch; stop")
    repository = bootstrap_m12(schema=schema, shape=STAGE1_SHAPE, pgpassfile=pgpassfile,
                               **M12_CONNECT_PARAMS)
    service = M12Service(repository)
    m01 = PostgresM01Adapter(psycopg2_connection_factory(source_dsn),
                             allowed_all_purposes={PURPOSE})
    catalog = m01.read_official_l1_catalog(
        verified_batch_id=VERIFIED_BATCH_ID, purpose=PURPOSE,
        expected_content_hash=SIGNED_CATALOG_HASH)
    taxonomy = m01.read_taxonomy_edges(
        purpose=PURPOSE, signed_row_count=SIGNED_TAXONOMY_ROWS,
        signed_content_hash=SIGNED_TAXONOMY_HASH)
    if catalog.status != "COMPLETE" or taxonomy.status != "COMPLETE" \
            or catalog.content_identity is None or taxonomy.content_identity is None:
        raise Stage1Blocked(
            f"snapshot read blocked: catalog={catalog.status} {catalog.run_diagnostics}; "
            f"taxonomy={taxonomy.status} {taxonomy.run_diagnostics}")
    view = DirectorySnapshotView(catalog.content_identity, taxonomy.content_identity)
    audit = DirectorySnapshotRunAuditRecord(
        run_id=run_id, correlation_id=correlation_id,
        catalog=snapshot_run_audit_entry(catalog.content_identity, read_at=catalog.read_at,
                                         run_diagnostics=catalog.run_diagnostics),
        taxonomy=snapshot_run_audit_entry(taxonomy.content_identity, read_at=taxonomy.read_at,
                                          run_diagnostics=taxonomy.run_diagnostics))
    repository.append_directory_snapshot_audit(audit)  # failure = whole run stops

    anchor, anchor_source = load_internal_anchor(
        source_dsn=source_dsn, mainlines_input=MAINLINES_INPUT,
        mainlines_strong_input=MAINLINES_STRONG_INPUT,
        expected_mainlines_sha256=MAINLINES_SHA256,
        expected_strong_sha256=MAINLINES_STRONG_SHA256,
        expected_record_count=33, expected_live_count=4,
        schema=schema, connect_params=M12_CONNECT_PARAMS, pgpassfile=pgpassfile)

    principal = _principal()
    context = ExecutionContext(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=principal, caller_id=principal.principal_id,
        caller_kind=principal.caller_kind, execution_mode=principal.execution_mode_bound,
        trade_date=ANCHOR_TRADE_DATE, cutoff_at=ANCHOR_CUTOFF_AT,
        read_semantics="CURRENT_READ", purpose=PURPOSE)
    history = M12M05HistoryAdapter(service, context=context,
                                   snapshot_version=ANCHOR_SNAPSHOT_VERSION)
    envelope = history.load()
    if envelope.read_status.value != "COMPLETE":
        raise Stage1Blocked(f"anchor read {envelope.read_status.value}: {envelope.diagnostics}")

    hotspots = m01.read_official_hotspots(trade_date=ANCHOR_TRADE_DATE, batch_id=None,
                                          purpose=PURPOSE)
    if hotspots.status.value != "COMPLETE" or hotspots.credential is None or not hotspots.batch_id:
        raise Stage1Blocked(f"hotspot read {hotspots.status.value}: {hotspots.diagnostics}")
    root_bridge = _RecordingRootMapBridge(
        catalog_snapshot=catalog, taxonomy_snapshot=taxonomy, cutoff_at=ANCHOR_CUTOFF_AT)
    save = M12M05SaveAdapter(service, context=context, credential=hotspots.credential,
                             anchor_version=ANCHOR_SNAPSHOT_VERSION,
                             anchor_digest=anchor.content_digest)
    output = run_m05_candidate_discovery(
        CandidateDiscoveryRequest(
            trade_date=ANCHOR_TRADE_DATE, cutoff_at=ANCHOR_CUTOFF_AT, run_id=run_id,
            purpose=PURPOSE, hotspot_batch_id=hotspots.batch_id, directory_view=view,
            m12_snapshot_version=ANCHOR_SNAPSHOT_VERSION, inclusion_rules=()),
        m01_hotspot_port=_BoundHotspotBatchPort(hotspots),
        m04_root_map_port=root_bridge, m12_history_port=history,
        m12_handover_port=save,
        verified_l1_catalog_roots=tuple(r.subject_key for r in catalog.rows),
        candidate_set_version_override=None)
    candidate = output.candidate_set
    entries = {e.raw_subject_key: e for e in root_bridge.entries}
    rows = []
    for record in hotspots.records:
        entry = entries.get(record.raw_subject_key)
        rows.append({"hotspot": _jsonable(record), "root_map": _jsonable(entry)})
    classifications = Counter(c.identity_classification.value for c in candidate.candidates) if candidate else {}
    v2_lines = [line for line in V2_PATH.read_text(encoding="utf-8").splitlines()
                if "LIVE_EXISTING" in line or "FIRST_TIME" in line]
    differences = [
        {"field": "taxonomy_rows", "ap": taxonomy.content_identity.row_count,
         "signed": SIGNED_TAXONOMY_ROWS,
         "delta": taxonomy.content_identity.row_count - SIGNED_TAXONOMY_ROWS,
         "classification": "源数据更正", "evidence": taxonomy.content_identity.snapshot_id,
         "disposition": "RUN_BOUND_SNAPSHOT_NOT_PUBLICATION; not 11-26 publication verification"},
        {"field": "taxonomy_hash", "ap": taxonomy.content_identity.content_hash,
         "signed": SIGNED_TAXONOMY_HASH, "classification": "源数据更正",
         "evidence": "taxonomy_v1 recomputed in M01", "disposition": "difference retained"},
        {"field": "unmapped_hotspots", "ap": len(candidate.unmapped_hotspots) if candidate else None,
         "classification": "UNKNOWN-BLOCKED",
         "evidence": [r for r in rows if not r["root_map"] or r["root_map"]["status"] != "COMPLETE"],
         "disposition": "explicit per-row UNKNOWN; no name root, no coverage threshold"},
        {"field": "v2_identity_scope", "ap_classifications": dict(classifications),
         "v2_lines": v2_lines, "classification": "口径差（事前登记）",
         "evidence": f"{V2_PATH} sha256={V2_SHA256}",
         "disposition": "acceptance compares deterministic facts zero-tolerance and attributes judgment scope per row"},
    ]
    artifact = {
        "stage": "e2e-stage1", "run_id": run_id, "correlation_id": correlation_id,
        "trade_date": ANCHOR_TRADE_DATE.isoformat(), "cutoff_at": ANCHOR_CUTOFF_AT.isoformat(),
        "schema": schema, "read_semantics": "CURRENT_READ",
        "credentials": {
            "catalog": _jsonable(catalog.content_identity), "catalog_read_at": catalog.read_at.isoformat(),
            "catalog_run_diagnostics": _jsonable(catalog.run_diagnostics),
            "taxonomy": _jsonable(taxonomy.content_identity), "taxonomy_read_at": taxonomy.read_at.isoformat(),
            "taxonomy_run_diagnostics": _jsonable(taxonomy.run_diagnostics),
            "signed_catalog_hash": SIGNED_CATALOG_HASH,
            "signed_taxonomy": {"rows": SIGNED_TAXONOMY_ROWS, "hash": SIGNED_TAXONOMY_HASH},
            "directory_audit": _jsonable(audit),
            "hotspot_batch_id": hotspots.batch_id, "hotspot": _jsonable(hotspots.credential),
            "anchor_row": _jsonable(anchor.row), "anchor_digest": anchor.content_digest,
            "anchor_audit": _jsonable(anchor.audit), "anchor_reused": anchor.reused,
            "anchor_source": _jsonable(anchor_source), "anchor_envelope": _jsonable(envelope),
            "v2": {"path": str(V2_PATH), "sha256": V2_SHA256},
        },
        "rows": rows, "candidate_set": _jsonable(candidate),
        "job_status": output.job_status.value, "save_status": output.save_status.value,
        "pinned_version_ref": output.pinned_version_ref,
        "save_receipt": _jsonable(save.last_receipt), "readback": _jsonable(save.last_readback),
        "handover_diagnostics": _jsonable((*output.handover_diagnostics, *save.last_diagnostics)),
        "counts": {"hotspots": len(hotspots.records), "root_entries": len(root_bridge.entries),
                    "candidates": len(candidate.candidates) if candidate else None,
                    "unmapped": len(candidate.unmapped_hotspots) if candidate else None,
                    "classifications": dict(classifications)},
        "differences": differences,
        "disclosures": ["内部验收锚，源 DB-LIVE-001，非 AlphaPilot 正式历史",
                        "CURRENT_READ; not PIT", "same-content rerun payload.run_id is first run value"],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                           encoding="utf-8")
    return Stage1RunResult(run_id, output_path, output.save_status,
                           output.pinned_version_ref,
                           candidate.candidate_set_version if candidate else None)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AlphaPilot e2e stage-1 internal run")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--correlation-id")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--schema", default=SCHEMA)
    args = parser.parse_args(argv)
    result = run_stage1(run_id=args.run_id, correlation_id=args.correlation_id,
                        output_path=args.output, schema=args.schema)
    print(json.dumps(_jsonable(result), ensure_ascii=False, sort_keys=True))
    return 0 if result.save_status is SaveStatus.SAVED else 2


if __name__ == "__main__":
    sys.exit(main())
