"""Stage-5a temporary real-PostgreSQL probes (own unique schema, kept).

Environment gate ``ALPHAPILOT_STAGE5A_PROBE=1``.  Schema
``e2e_stage5a_test_{pid}_{time}`` on 5434, STAGE1_SHAPE, retained and
printed; formal/public get no service reads (public row counts are
read-only SQL through acceptance_row_counts).  This probe covers the
parts independent of final M03 numbers: real M11 save/readback,
idempotent reuse, codec round-trip, tampered digest/kind/scope,
unregistered kind, same study_version different meta conflict, and
the legal-empty literals refused outside the isolated schema (the
public-same-literals path simulated in the probe schema, never by
writing public).  M03 probes stay NOT_RUN here until M03 reconciliation
closes.  5432 read-only; credentials only via PGPASSFILE reference.
"""

from __future__ import annotations

from dataclasses import replace
import json
import os
import time
from typing import Any

from core.contracts.m01 import Diagnostic
from core.contracts.m12 import (
    FormalHistorySnapshotRequest, OperationChannel, SnapshotDomain,
)
from runtime.e2e_stage1 import M12_CONNECT_PARAMS
from runtime.e2e_stage5a_closeout import (
    m11_context, m11_save_request, save_stage5a_m11,
)
from runtime.e2e_stage5a_m11 import (
    LEGAL_EMPTY_DOMAIN, LEGAL_EMPTY_VERSION, TRADE_DATE, legal_empty_row,
    run_stage5a_m11,
)


def _codes(receipt: Any) -> list[str]:
    return [d.code for d in receipt.diagnostics]


def main() -> int:
    if os.environ.get("ALPHAPILOT_STAGE5A_PROBE") != "1":
        print(json.dumps({"probe": "NOT_RUN",
                          "reason": "ALPHAPILOT_STAGE5A_PROBE=1 required"}))
        return 2
    import psycopg2
    from engines.support_engine.m12_collaboration import M12Service
    from source_adapters.market.m12_postgres import (
        DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12, decode_typed_json,
        encode_typed_json)
    schema = f"e2e_stage5a_test_{os.getpid()}_{int(time.time())}"
    repository = bootstrap_m12(schema=schema, shape=STAGE1_SHAPE,
                               pgpassfile=DEFAULT_PGPASSFILE,
                               **M12_CONNECT_PARAMS)
    service = M12Service(repository)
    print(json.dumps({"probe_schema_created": schema}), flush=True)
    run = run_stage5a_m11(run_id="stage5a-probe-a")
    out: dict[str, Any] = {"schema": schema, "schema_retained": True,
                           "m03_probes": "NOT_RUN_PENDING_M03_RECONCILIATION"}
    out["codec_roundtrip"] = (
        decode_typed_json(encode_typed_json(run.artifact)) == run.artifact)
    out["m11_save"] = save_stage5a_m11(
        service, run, run_id="stage5a-probe-a", correlation_id="stage5a-probe")
    again = run_stage5a_m11(run_id="stage5a-probe-b")
    out["m11_idempotent"] = save_stage5a_m11(
        service, again, run_id="stage5a-probe-b",
        correlation_id="stage5a-probe")
    base = m11_save_request(run, m11_context(
        run_id="stage5a-probe-neg", correlation_id="stage5a-probe"))
    negatives = {
        "tampered_digest": replace(base, content_digest="0" * 64),
        "wrong_kind": replace(base, artifact_kind="INDEPENDENT_TWO_BOARD"),
        "unregistered_kind": replace(base, digest_schema_version="M11-DIGEST-v9"),
        "wrong_scope": replace(base, target_scope_key="MARKET_WIDE"),
        "mixed_day": replace(base, trade_date=TRADE_DATE.replace(day=4)),
    }
    # Same derived study_version, genuinely different content: one extra
    # contract diagnostic, digest recomputed by the M11 engine itself.
    from engines.theme_engine.m11_strong_stock import compute_content_digest
    changed = replace(run.artifact, content_digest="", diagnostics=(
        *run.artifact.diagnostics,
        Diagnostic("M11_M01_ROWS_MISSING_UNKNOWN", "stage5a probe conflict",
                   field="stock_id", key=("600000.SH",))))
    changed = replace(changed, content_digest=compute_content_digest(changed))
    negatives["same_study_version_different_digest"] = replace(
        base, payload_envelope=changed, content_digest=changed.content_digest)
    out["negatives"] = {}
    for name, request in negatives.items():
        receipt = service.save_artifact(request)
        out["negatives"][name] = {"save_status": receipt.save_status.value,
                                  "error_code": receipt.error_code,
                                  "codes": _codes(receipt)}
    # Legal-empty literals in a non-isolated schema: classifier must refuse.
    row = legal_empty_row()
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    connection = psycopg2.connect(
        options="-c statement_timeout=30000", **M12_CONNECT_PARAMS)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f'INSERT INTO "{schema}"."m12_formal_history_snapshots" '
                "(snapshot_domain,snapshot_version,trade_date,cutoff_at,"
                "snapshot_as_of_basis,contains_same_day_t_cmd_changes,"
                "coverage_status,is_verified_legal_empty,seed_provenance,"
                "records,isolated_unconfirmed_candidates,"
                "candidate_channel_status,content_digest) VALUES "
                "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,NULL)",
                (row["snapshot_domain"], row["snapshot_version"],
                 row["trade_date"], row["cutoff_at"],
                 row["snapshot_as_of_basis"],
                 row["contains_same_day_t_cmd_changes"],
                 row["coverage_status"], row["is_verified_legal_empty"],
                 row["seed_provenance"], json.dumps(row["records"]),
                 json.dumps(row["isolated_unconfirmed_candidates"]),
                 row["candidate_channel_status"]))
        connection.commit()
    finally:
        connection.close()
    envelope = service.read_formal_history_snapshot(FormalHistorySnapshotRequest(
        context=m11_context(run_id="stage5a-probe-legal",
                            correlation_id="stage5a-probe"),
        operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
        snapshot_domain=SnapshotDomain.OBSERVATION_POOL_T_MINUS_1,
        snapshot_version=LEGAL_EMPTY_VERSION, trade_date=TRADE_DATE,
        expected_as_of_basis="T_MINUS_1_POOL_BASELINE"))
    out["legal_empty_outside_isolated"] = {
        "domain": LEGAL_EMPTY_DOMAIN, "status": envelope.read_status.value,
        "records": len(envelope.records),
        "codes": [d.code for d in envelope.diagnostics],
        "messages": [d.message for d in envelope.diagnostics]}
    out["row_counts"] = repository.acceptance_row_counts()
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    ok = (out["codec_roundtrip"]
          and out["m11_save"]["save_status"] == "SAVED"
          and out["m11_idempotent"]["save_status"] == "SAVED"
          and out["m11_idempotent"]["reused"]
          and all(v["save_status"] != "SAVED"
                  for v in out["negatives"].values())
          and out["legal_empty_outside_isolated"]["status"] == "BLOCKED"
          and set(out["row_counts"]["public"].values()) == {0})
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
