"""One-time controlled RS-05 internal-anchor loader (section 6.3).

5432 is one REPEATABLE READ READ ONLY transaction.  5434 snapshot+audit are
one transaction in the caller-selected isolated schema.  This is not an M12
write port, seed, CMD, or daily writer.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping

from core.contracts.m12 import Rs05InternalAnchorAuditRecord
from engines.support_engine.rs05_internal_anchor import (
    ANCHOR_ATTESTATION_ID, ANCHOR_BASIS, ANCHOR_CUTOFF_AT, ANCHOR_DIGEST_SCHEMA_VERSION,
    ANCHOR_DOMAIN, ANCHOR_SNAPSHOT_VERSION, ANCHOR_TRADE_DATE, LIVE_RECORD_SOURCE,
    REGISTRY_RECORD_SOURCE, compute_internal_anchor_digest, member_set_sha256,
    validate_internal_anchor_row,
)
from source_adapters.market.m12_postgres import (
    ANCHOR_AUDIT_TABLE, decode_typed_json, encode_typed_json,
)

LOADER_VERSION = "rs05-internal-anchor-loader-v1"
AUTHORIZATION_REF = ("integration-contract-v0.1 section 6; dispatch #15 7646087378; "
                     "ruling #15 7651887337")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class AnchorLoadError(RuntimeError):
    pass


@dataclass(frozen=True)
class AnchorLoadResult:
    row: dict[str, Any]
    content_digest: str
    audit: Rs05InternalAnchorAuditRecord
    reused: bool


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _dicts(cursor) -> list[dict[str, Any]]:
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def read_anchor_source(*, source_dsn: str, mainlines_input: Path,
                       mainlines_strong_input: Path, expected_mainlines_sha256: str,
                       expected_strong_sha256: str, expected_record_count: int,
                       expected_live_count: int) -> tuple[dict[str, Any], str, str, dict[str, Any]]:
    import psycopg2

    mainlines_sha = _sha256_file(mainlines_input)
    strong_sha = _sha256_file(mainlines_strong_input)
    if mainlines_sha != expected_mainlines_sha256 or strong_sha != expected_strong_sha256:
        raise AnchorLoadError(
            f"12-03 input SHA mismatch: mainlines={mainlines_sha}, strong={strong_sha}")
    mainlines = json.loads(mainlines_input.read_text(encoding="utf-8"))
    strong = json.loads(mainlines_strong_input.read_text(encoding="utf-8"))

    connection = psycopg2.connect(source_dsn, options="-c statement_timeout=30000 -c lock_timeout=10000")
    connection.set_session(isolation_level="REPEATABLE READ", readonly=True,
                           autocommit=False)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT attestation_id, database_identity, member_mainline_ids, "
                "removed_mainline_ids, member_set_sha256::text AS member_set_sha256, "
                "attested_by, attested_at, basis, decision_ref, superseded_at "
                "FROM mainline_live_initialization_attestation ORDER BY attestation_id")
            attestations = _dicts(cursor)
            cursor.execute("SELECT mainline_id FROM mainline_live ORDER BY mainline_id")
            live_ids = [r["mainline_id"] for r in _dicts(cursor)]
            cursor.execute(
                "SELECT mainline_id, mainline_name, canonical_subject_key, identity_status, "
                "valid_from, valid_to FROM mainline_registry ORDER BY mainline_id")
            registry = _dicts(cursor)
        connection.rollback()
    finally:
        connection.close()

    active = [a for a in attestations if a["superseded_at"] is None]
    if len(active) != 1:
        raise AnchorLoadError(f"expected one unsuperseded attestation, got {len(active)}")
    attestation = active[0]
    members = attestation["member_mainline_ids"]
    if (attestation["attestation_id"] != ANCHOR_ATTESTATION_ID
            or attestation["attested_by"] != "Tony"
            or not isinstance(members, list)
            or len(members) != len(set(members))
            or set(members) != set(live_ids)
            or member_set_sha256(members) != attestation["member_set_sha256"].strip()):
        raise AnchorLoadError("attestation identity/member/hash validation failed")
    input_ids = [r.get("mainline_id") for r in mainlines]
    strong_ids = [r.get("mainline_id") for r in strong]
    if set(input_ids) != set(live_ids) or len(input_ids) != len(live_ids):
        raise AnchorLoadError("12-03 mainlines input is not exactly the Live set")
    if not set(live_ids) <= set(strong_ids) or "ml_9013944_recap" in live_ids:
        raise AnchorLoadError("strong input/Live relationship validation failed")
    confirmed = [r for r in registry if r["identity_status"] == "confirmed"]
    if len(confirmed) != expected_record_count or len(live_ids) != expected_live_count:
        raise AnchorLoadError(
            f"authorization-view count assertion failed: records={len(confirmed)}, "
            f"live={len(live_ids)}; stop and report, do not adjust counts")
    if not set(live_ids) <= {r["mainline_id"] for r in confirmed}:
        raise AnchorLoadError("Live ID outside confirmed registry")

    if any(r["valid_from"] is None for r in confirmed):
        raise AnchorLoadError("confirmed registry row missing valid_from")
    live = set(live_ids)
    records = []
    for r in sorted(confirmed, key=lambda x: x["mainline_id"]):
        is_live = r["mainline_id"] in live
        records.append({
            "mainline_id": r["mainline_id"],
            "root_id": r["canonical_subject_key"],
            "mainline_name": r["mainline_name"],
            "identity_status": "confirmed",
            "is_live": is_live,
            "record_source": LIVE_RECORD_SOURCE if is_live else REGISTRY_RECORD_SOURCE,
            "is_confirmed": True,
            "is_cmd_effective": False,
            "cmd_applied_at": None,
            "attestation_id": ANCHOR_ATTESTATION_ID if is_live else None,
            "attested_at": attestation["attested_at"].isoformat() if is_live else None,
            "member_set_sha256": attestation["member_set_sha256"].strip() if is_live else None,
            "valid_from": r["valid_from"].isoformat(),
            "valid_to": r["valid_to"].isoformat() if r["valid_to"] else None,
        })
    row = {
        "snapshot_domain": ANCHOR_DOMAIN,
        "snapshot_version": ANCHOR_SNAPSHOT_VERSION,
        "trade_date": ANCHOR_TRADE_DATE,
        "cutoff_at": ANCHOR_CUTOFF_AT,
        "snapshot_as_of_basis": ANCHOR_BASIS,
        "contains_same_day_t_cmd_changes": False,
        "coverage_status": "VERIFIED",
        "is_verified_legal_empty": False,
        "seed_provenance": None,
        "records": records,
        "isolated_unconfirmed_candidates": [],
        "candidate_channel_status": None,
    }
    violation = validate_internal_anchor_row(row)
    if violation:
        raise AnchorLoadError(f"constructed anchor violates closed predicates: {violation}")
    source = {"attestation": {k: (v.isoformat() if isinstance(v, datetime) else v)
                              for k, v in attestation.items()},
              "registry_total": len(registry), "strong_mainline_ids": strong_ids}
    return row, mainlines_sha, strong_sha, source


def write_anchor_transaction(*, row: Mapping[str, Any], audit: Rs05InternalAnchorAuditRecord,
                             schema: str, connect_params: Mapping[str, Any],
                             pgpassfile: str | None) -> AnchorLoadResult:
    """5434 single transaction; reuse same digest, reject any difference."""
    import psycopg2

    if not _IDENTIFIER.fullmatch(schema):
        raise AnchorLoadError(f"invalid schema {schema!r}")
    violation = validate_internal_anchor_row(row)
    if violation:
        raise AnchorLoadError(violation)
    digest = compute_internal_anchor_digest(row)
    if audit.content_digest != digest:
        raise AnchorLoadError("audit digest does not match snapshot digest")
    if pgpassfile:
        os.environ["PGPASSFILE"] = pgpassfile  # reference only; never read here
    snapshots = f'"{schema}"."m12_formal_history_snapshots"'
    audits = f'"{schema}"."{ANCHOR_AUDIT_TABLE}"'
    connection = psycopg2.connect(
        options="-c statement_timeout=30000 -c lock_timeout=10000 -c timezone=UTC",
        **connect_params)
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                f"SELECT snapshot_domain,snapshot_version,trade_date,cutoff_at,"
                f"snapshot_as_of_basis,contains_same_day_t_cmd_changes,coverage_status,"
                f"is_verified_legal_empty,seed_provenance,records,"
                f"isolated_unconfirmed_candidates,candidate_channel_status,content_digest "
                f"FROM {snapshots} WHERE snapshot_domain=%s AND snapshot_version=%s",
                (ANCHOR_DOMAIN, ANCHOR_SNAPSHOT_VERSION))
            existing = _dicts(cursor)
            cursor.execute(
                f"SELECT content_digest,record_json FROM {audits} "
                "WHERE snapshot_domain=%s AND snapshot_version=%s",
                (ANCHOR_DOMAIN, ANCHOR_SNAPSHOT_VERSION))
            existing_audit = _dicts(cursor)
            if existing or existing_audit:
                if len(existing) != 1 or len(existing_audit) != 1:
                    raise AnchorLoadError("partial anchor snapshot/audit state")
                stored = existing[0]
                stored_digest = stored.pop("content_digest")
                if validate_internal_anchor_row(stored):
                    raise AnchorLoadError("stored anchor violates closed predicates")
                recomputed = compute_internal_anchor_digest(stored)
                if stored_digest != recomputed or recomputed != digest \
                        or existing_audit[0]["content_digest"] != digest:
                    raise AnchorLoadError(
                        f"same anchor version different digest: stored={stored_digest}, "
                        f"recomputed={recomputed}, new={digest}")
                result = AnchorLoadResult(stored, digest,
                                          decode_typed_json(existing_audit[0]["record_json"]), True)
            else:
                cursor.execute(
                    f"INSERT INTO {snapshots} (snapshot_domain,snapshot_version,trade_date,"
                    "cutoff_at,snapshot_as_of_basis,contains_same_day_t_cmd_changes,"
                    "coverage_status,is_verified_legal_empty,seed_provenance,records,"
                    "isolated_unconfirmed_candidates,candidate_channel_status,content_digest) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s)",
                    (row["snapshot_domain"], row["snapshot_version"], row["trade_date"],
                     row["cutoff_at"], row["snapshot_as_of_basis"],
                     row["contains_same_day_t_cmd_changes"], row["coverage_status"],
                     row["is_verified_legal_empty"], row["seed_provenance"],
                     json.dumps(row["records"], ensure_ascii=False),
                     json.dumps(list(row["isolated_unconfirmed_candidates"]), ensure_ascii=False),
                     row["candidate_channel_status"], digest))
                cursor.execute(
                    f"INSERT INTO {audits} (snapshot_domain,snapshot_version,content_digest,record_json) "
                    "VALUES (%s,%s,%s,%s::jsonb)",
                    (ANCHOR_DOMAIN, ANCHOR_SNAPSHOT_VERSION, digest,
                     json.dumps(encode_typed_json(audit), ensure_ascii=False)))
                result = AnchorLoadResult(dict(row), digest, audit, False)
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def load_internal_anchor(*, source_dsn: str, mainlines_input: Path,
                         mainlines_strong_input: Path, expected_mainlines_sha256: str,
                         expected_strong_sha256: str, expected_record_count: int,
                         expected_live_count: int, schema: str,
                         connect_params: Mapping[str, Any], pgpassfile: str | None,
                         produced_at: datetime | None = None) -> tuple[AnchorLoadResult, dict[str, Any]]:
    row, mainlines_sha, strong_sha, source = read_anchor_source(
        source_dsn=source_dsn, mainlines_input=mainlines_input,
        mainlines_strong_input=mainlines_strong_input,
        expected_mainlines_sha256=expected_mainlines_sha256,
        expected_strong_sha256=expected_strong_sha256,
        expected_record_count=expected_record_count,
        expected_live_count=expected_live_count)
    digest = compute_internal_anchor_digest(row)
    live = [r for r in row["records"] if r["is_live"]]
    audit = Rs05InternalAnchorAuditRecord(
        snapshot_domain=ANCHOR_DOMAIN, snapshot_version=ANCHOR_SNAPSHOT_VERSION,
        content_digest=digest, digest_schema_version=ANCHOR_DIGEST_SCHEMA_VERSION,
        authorization_ref=AUTHORIZATION_REF, source_attestation_id=ANCHOR_ATTESTATION_ID,
        source_member_set_sha256=live[0]["member_set_sha256"],
        mainlines_input_sha256=mainlines_sha,
        mainlines_strong_input_sha256=strong_sha,
        produced_at=produced_at or datetime.now(timezone.utc),
        loader_version=LOADER_VERSION, record_count=len(row["records"]),
        live_count=len(live))
    return write_anchor_transaction(
        row=row, audit=audit, schema=schema, connect_params=connect_params,
        pgpassfile=pgpassfile), source
