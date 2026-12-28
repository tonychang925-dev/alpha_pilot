"""Stage-5b narrow-seed package builder and dedicated loader.

Sources, all read-only: the seven seed files at the pinned KB commit
(byte count and SHA-256 checked before parsing, never the branch HEAD
ledger), one 5432 ``REPEATABLE READ READ ONLY`` transaction for the
four identity tables plus the listing suffix authority (timezone
``Asia/Shanghai``; a ``+08:00`` literal is POSIX-inverted by this
PostgreSQL and corrupts every digest), and the real M01
``read_theme_members`` port for 2026-12-04 scope members.  Any pin,
count or suffix-resolution failure blocks the whole package; nothing
is guessed from code segments, backfilled from another date, or
silently refreshed.

D3/D9/D10 approved by Mira #15 7723940078 (see
``engines.support_engine.rs05_stage5b_seed``): 2026-12-04 members with
four missing keys disclosed, audit evidence inside the digest and in
one whole-package audit record.

The loader is deliberately not an M12 write port.  Formal loading is
refused until ``APPROVED_DIGESTS`` holds the Mira-confirmed six
literals and the caller names the exact confirmation reference; no
environment variable bypasses that gate.  Callers bootstrap the
schema shape first (``bootstrap_m12(shape=STAGE1_SHAPE)``); this module
never creates the formal schema on a refused load.  Credentials only
via the ``PGPASSFILE`` reference, never read or logged.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from typing import Any, Mapping, Sequence

import jcs

from core.contracts.m12 import (
    AssetCategory, CallerKind, ExecutionContext, ExecutionMode,
    SnapshotDomain, VerifiedCallerPrincipal,
)
from engines.support_engine.rs05_internal_anchor import member_set_sha256
from engines.support_engine.rs05_stage5b_seed import (
    APPROVED_DIGESTS, ATTESTATION_ID, AUTHORIZED_DOMAINS_BY_PRINCIPAL,
    BIG_YANG_24, CONFIRMED_DIGEST_REF, DIGEST_SCHEMA, ISOLATED_SCHEMA,
    SEED_SCHEMA_WHITELIST,
    PACKAGE_ID, REQUEST_CUTOFF_AT, SEED_DATE, SEED_DOMAIN_ORDER,
    SEED_PROVENANCE, SEED_SPECS, SNAPSHOT_CUTOFF_AT, SOURCE_SHA256,
    TARGET_DATE, SeedSnapshot, compute_seed_digest, package_audit_record,
    validate_seed_package_shape,
)

SEED_PURPOSE = "E2E_STAGE5B_SEED_20261204_FOR_20261207_INTERNAL"
KB_REPO = Path("/Users/admin/Documents/ai-theme-knowledge")
SEED_COMMIT = "7abb0da958b1698d1e6ecf3af5e5f4e3c6ee200c"
SOURCE_DSN = "dbname=stock_data_test host=127.0.0.1 port=5432"
M12_CONNECT_PARAMS = {"host": "127.0.0.1", "port": 5434,
                      "dbname": "alphapilot_m12", "user": "alphapilot"}
FORMAL_SEED_DATABASE = "alphapilot_m12"
ISO_SEED_DATABASE_PREFIX = "alphapilot_cmd_iso_"
_P = "project-control/pan-hou-fu-pan/scripts/"
# (path, bytes); SHA-256 pins live in SOURCE_SHA256.
SEED_FILES = {
    "pool_ledger": (_P + "ch3_m02_u01/ledger/pool_events.jsonl", 337373),
    "pool_state": (_P + "ch3_m02_u02/runs-2026-12-04/pool-state-2026-12-04.json", 218101),
    "pool_view": (_P + "ch3_m02_u03/runs-2026-12-04/pool-view-2026-12-04.json", 69806),
    "strong": (_P + "ch3_m02_u01/runs-2026-12-04/strong-2026-12-04.json", 4652029),
    "independent": (_P + "ch3_m02_u01/runs-2026-12-04/independent-2026-12-04.json", 7859),
    "identity_facts": (_P + "ch3_m01_u01/runs-2026-12-04/identity-facts-2026-12-04.json", 2899),
    "mainlines_strong": (_P + "ch3_m02_u01/inputs/mainlines-strong-2026-12-04.json", 2333),
}
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SOURCE_PINS = {i["source_id"]: i["sha256"] for i in SOURCE_SHA256}


class SeedBlocked(RuntimeError):
    pass


@dataclass(frozen=True)
class SeedLoadResult:
    schema: str
    formal: bool
    reused: bool
    digests: dict[str, str]


def validate_seed_target(*, schema: str, formal: bool,
                         connect_params: Mapping[str, Any]) -> str:
    """Bind a seed environment to one database namespace.

    ``public`` is the formal package and can exist only in
    ``alphapilot_m12``.  Every isolated/probe package must use a
    dedicated ``alphapilot_cmd_iso_*`` database; an isolated schema
    inside the formal database is deliberately not accepted.
    """
    dbname = connect_params.get("dbname")
    if not isinstance(dbname, str) or not _IDENTIFIER.fullmatch(dbname):
        raise SeedBlocked("seed target requires an explicit valid dbname")
    if formal:
        if schema not in SEED_SCHEMA_WHITELIST:
            raise SeedBlocked("formal seed load only into a whitelist schema")
        if schema == "public":
            if dbname != FORMAL_SEED_DATABASE:
                raise SeedBlocked(
                    "formal public seed is bound to alphapilot_m12")
        elif not dbname.startswith(ISO_SEED_DATABASE_PREFIX):
            raise SeedBlocked(
                "isolated seed is bound to an alphapilot_cmd_iso_* database")
    else:
        if dbname == FORMAL_SEED_DATABASE \
                or not dbname.startswith(ISO_SEED_DATABASE_PREFIX):
            raise SeedBlocked(
                "temporary seed is bound to an alphapilot_cmd_iso_* database")
    return dbname


def validate_isolated_seed_database(
        connect_params: Mapping[str, Any]) -> str:
    """Reject formal or non-isolated database names before any connection."""
    dbname = connect_params.get("dbname")
    if not isinstance(dbname, str) or not _IDENTIFIER.fullmatch(dbname):
        raise SeedBlocked("isolated seed runner requires an explicit valid dbname")
    if dbname == FORMAL_SEED_DATABASE \
            or not dbname.startswith(ISO_SEED_DATABASE_PREFIX):
        raise SeedBlocked(
            f"isolated seed runner refuses database {dbname!r}; "
            f"expected {ISO_SEED_DATABASE_PREFIX}*")
    return dbname


def validate_formal_invariant_target(
        connect_params: Mapping[str, Any]) -> str:
    """Require read-only invariant checks to target formal DB alphapilot_m12."""
    dbname = connect_params.get("dbname")
    if not isinstance(dbname, str) or not _IDENTIFIER.fullmatch(dbname):
        raise SeedBlocked("formal invariant check requires an explicit valid dbname")
    if dbname != FORMAL_SEED_DATABASE:
        raise SeedBlocked(
            f"formal invariant check must target {FORMAL_SEED_DATABASE!r}; "
            f"got {dbname!r}")
    return dbname


def ensure_isolated_seed_database(
        *, connect_params: Mapping[str, Any],
        pgpassfile: str | None = None,
        maintenance_dbname: str = "postgres") -> bool:
    """Idempotently create an isolated alphapilot_cmd_iso_* database.

    Validates the isolated database whitelist BEFORE importing/connecting,
    so formal ``alphapilot_m12`` and any non-``alphapilot_cmd_iso_*`` name
    fail closed without opening any network connection.  Uses a non-formal
    maintenance database (default ``postgres``) for ``CREATE DATABASE`` so
    the formal database is never opened for DDL.  Returns ``True`` if the
    database was created and ``False`` if it already existed.
    """
    dbname = validate_isolated_seed_database(connect_params)
    if not isinstance(maintenance_dbname, str) \
            or not _IDENTIFIER.fullmatch(maintenance_dbname) \
            or maintenance_dbname == FORMAL_SEED_DATABASE:
        raise SeedBlocked(
            "maintenance_dbname must be a valid non-formal database name")

    import psycopg2

    if pgpassfile:
        os.environ["PGPASSFILE"] = pgpassfile  # reference only
    admin_params = {**connect_params, "dbname": maintenance_dbname}
    connection = psycopg2.connect(
        options="-c statement_timeout=30000 -c lock_timeout=10000 -c timezone=UTC",
        **admin_params)
    connection.autocommit = True
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (dbname,))
            if cursor.fetchone() is not None:
                return False
            try:
                cursor.execute(f'CREATE DATABASE "{dbname}"')
                return True
            except psycopg2.errors.DuplicateDatabase:
                return False
    finally:
        connection.close()


def seed_reader_principal(module: str) -> VerifiedCallerPrincipal:
    """Minimal package-local reader; producers build their own RW one.

    A new principal object per module with exactly the registered seed
    domains.  The stage-5a M11 principal is not widened or reused.
    """
    if module not in AUTHORIZED_DOMAINS_BY_PRINCIPAL:
        raise SeedBlocked(f"no stage-5b seed principal for {module!r}")
    return VerifiedCallerPrincipal(
        principal_id=module, caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset(),
        allowed_producer_modules=frozenset({module}),
        allowed_artifact_kinds_by_module={module: frozenset()},
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_plan_ids=frozenset(),
        allowed_formal_history_domains=frozenset(
            SnapshotDomain(d) for d in AUTHORIZED_DOMAINS_BY_PRINCIPAL[module]),
        on_demand_ap_r50_authorized=False)


def seed_reader_context(module: str, *, run_id: str,
                        correlation_id: str) -> ExecutionContext:
    principal = seed_reader_principal(module)
    return ExecutionContext(
        run_id=run_id, correlation_id=correlation_id,
        verified_caller_principal=principal, caller_id=module,
        caller_kind=principal.caller_kind,
        execution_mode=principal.execution_mode_bound,
        trade_date=TARGET_DATE, cutoff_at=REQUEST_CUTOFF_AT,
        read_semantics="CURRENT_READ", purpose=SEED_PURPOSE)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canon_digest(value: Any) -> str:
    return _sha(json.dumps(value, sort_keys=True, ensure_ascii=False,
                           separators=(",", ":")).encode("utf-8"))


def read_pinned_seed_files(kb_repo: Path = KB_REPO) -> dict[str, Any]:
    """Pinned blobs only; bytes+SHA first, parse second, else BLOCKED."""
    data: dict[str, Any] = {}
    for name, (path, size) in SEED_FILES.items():
        blob = subprocess.check_output(
            ["git", "-C", str(kb_repo), "show", f"{SEED_COMMIT}:{path}"])
        if len(blob) != size or _sha(blob) != _SOURCE_PINS[f"seed_file_{name}"]:
            raise SeedBlocked(f"seed file pin mismatch: {name} "
                              f"bytes={len(blob)} sha256={_sha(blob)}")
        data[name] = ([json.loads(line) for line in blob.decode("utf-8").splitlines()
                       if line.strip()] if name == "pool_ledger"
                      else json.loads(blob))
    return data


def _dicts(cursor) -> list[dict[str, Any]]:
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def build_seed_package(*, kb_repo: Path = KB_REPO, source_dsn: str = SOURCE_DSN,
                       pgpassfile: str | None = None) -> dict[str, SeedSnapshot]:
    """Deterministic six-snapshot candidate package; writes nothing."""
    import psycopg2
    from source_adapters.market.m01_postgres import (
        PostgresM01Adapter, psycopg2_connection_factory)

    if pgpassfile:
        os.environ["PGPASSFILE"] = pgpassfile  # reference only
    data = read_pinned_seed_files(kb_repo)
    connection = psycopg2.connect(
        source_dsn, options="-c statement_timeout=30000 -c lock_timeout=10000")
    connection.set_session(isolation_level="REPEATABLE READ", readonly=True,
                           autocommit=False)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL timezone='Asia/Shanghai'")

            def query(sql, params=()):
                cursor.execute(sql, params)
                return _dicts(cursor)

            tables = {}
            for name, table, order in (
                    ("registry", "mainline_registry", "mainline_id"),
                    ("live", "mainline_live", "mainline_id"),
                    ("attestation", "mainline_live_initialization_attestation",
                     "attestation_id"),
                    ("scope", "mainline_scope_version", "mainline_id,version_no")):
                tables[name] = [r["j"] for r in query(
                    f"SELECT to_jsonb(x) AS j FROM {table} x ORDER BY {order}")]
            db_sha = {n: _canon_digest(v) for n, v in tables.items()}
            db_sha["registry_confirmed"] = _canon_digest(
                [r for r in tables["registry"]
                 if r["identity_status"] == "confirmed"])
            # Short keys registry/live/attestation/scope: the registered
            # combined preimage shape, measured in recon A/C.
            db_sha["combined"] = _canon_digest(tables)
            expected = {k[5:]: v for k, v in _SOURCE_PINS.items()
                        if k.startswith("5432_")}
            if db_sha != expected:
                raise SeedBlocked(f"5432 four-table digest changed, stop and "
                                  f"register (never refresh): {db_sha}")
            live_ids = [r["mainline_id"] for r in tables["live"]]
            registry = {r["mainline_id"]: r for r in tables["registry"]}
            attestation = tables["attestation"][0]
            if (len(tables["attestation"]) != 1
                    or attestation["attestation_id"] != ATTESTATION_ID
                    or attestation["superseded_at"] is not None
                    or member_set_sha256(live_ids)
                    != attestation["member_set_sha256"].strip()):
                raise SeedBlocked("DB-LIVE-001 attestation validation failed")
            scopes = {r["mainline_id"]: r for r in tables["scope"]
                      if r["mainline_id"] in live_ids}
            if sorted(scopes) != sorted(live_ids):
                raise SeedBlocked("Live scope rows missing")

            def subject_keys(scope):
                return ([scope["anchor_key"]] + list(scope["branch_keys_json"])
                        + list(scope["related_keys_json"]))

            all_keys = sorted({k for s in scopes.values() for k in subject_keys(s)})
            m01 = PostgresM01Adapter(psycopg2_connection_factory(source_dsn),
                                     allowed_all_purposes=(SEED_PURPOSE,))
            members = m01.read_theme_members(
                trade_date=SEED_DATE, subject_ids=all_keys, purpose=SEED_PURPOSE)
            if members.quality not in ("OK", "PARTIAL"):
                raise SeedBlocked(f"M01 2026-12-04 members quality "
                                  f"{members.quality}: {members.diagnostics}")
            by_key: dict[str, list] = defaultdict(list)
            for row in members.rows:
                by_key[row.subject_source_id].append(row)

            needed = {r.stock_source_id for r in members.rows}
            needed |= {s["stock_code"] for s in data["pool_state"]["states"]}
            for mainline in data["mainlines_strong"]:
                needed |= set(mainline.get("member_overrides") or ())
            for value in data["identity_facts"]["mainlines"].values():
                needed |= {r["stock_code"]
                           for r in value["records"] + value["ended_records"]}
            needed |= {r["stock_code"] for r in data["pool_ledger"]
                       if r.get("stock_code")}
            needed |= {r["stock_code"] for r in data["strong"]["records"]}
            suffix: dict[str, str] = {}
            for row in query(
                    "SELECT ts_code,list_status FROM stock_listing "
                    "WHERE left(ts_code,6)=ANY(%s) ORDER BY ts_code",
                    (sorted(needed),)):
                code = row["ts_code"][:6]
                if code in suffix:
                    raise SeedBlocked(f"ambiguous stock suffix {code}")
                suffix[code] = row["ts_code"]
            if sorted(needed - set(suffix)):
                raise SeedBlocked(f"stock suffix unresolved "
                                  f"{sorted(needed - set(suffix))}")
        connection.rollback()
    finally:
        connection.close()

    def sid(code: str) -> str:
        return suffix[code]

    identity_records = []
    for r in sorted((x for x in tables["registry"]
                     if x["identity_status"] == "confirmed"),
                    key=lambda x: x["mainline_id"]):
        is_live = r["mainline_id"] in live_ids
        identity_records.append({
            "mainline_id": r["mainline_id"], "root_id": r["canonical_subject_key"],
            "mainline_name": r["mainline_name"], "identity_status": "confirmed",
            "is_live": is_live,
            "record_source": ("OWNER_ATTESTED_DB_LIVE_001_INITIALIZATION" if is_live
                              else "MAINLINE_REGISTRY_CONFIRMED"),
            "is_confirmed": True, "is_cmd_effective": False, "cmd_applied_at": None,
            "attestation_id": attestation["attestation_id"] if is_live else None,
            "attested_at": attestation["attested_at"] if is_live else None,
            "member_set_sha256": (attestation["member_set_sha256"].strip()
                                  if is_live else None),
            "valid_from": r["valid_from"], "valid_to": r["valid_to"]})

    strong_input = {m["mainline_id"]: m for m in data["mainlines_strong"]}
    scope_records, scope_summary = [], {}
    for mid in sorted(live_ids):
        scope, keys = scopes[mid], subject_keys(scopes[mid])
        if keys != [str(k) for k in strong_input[mid]["subject_keys"]]:
            raise SeedBlocked(f"scope keys vs pinned input {mid}")
        roles = {scope["anchor_key"]: "ANCHOR",
                 **{k: "BRANCH" for k in scope["branch_keys_json"]},
                 **{k: "RELATED" for k in scope["related_keys_json"]}}
        key_rows, formal = [], {}
        for key in keys:
            rows = by_key.get(key, [])
            codes = sorted({r.stock_source_id for r in rows})
            if len(codes) != len(rows):
                raise SeedBlocked(f"duplicate member rows {key}")
            key_rows.append({
                "subject_key": key, "key_role": roles[key],
                "status": "PRESENT" if rows else "MISSING_REQUESTED_KEY",
                "ingest_batch_ids": sorted({r.source_batch for r in rows}),
                "member_stock_codes": codes})
            for code in codes:
                formal.setdefault(code, []).append(key)
        partial = any(k["status"] != "PRESENT" for k in key_rows)
        basis = strong_input[mid]["basis"]
        overrides = [{
            "stock_code": code, "stock_id": sid(code),
            # Both ruling dates stay when the basis records both; the
            # builder never picks one.
            "ruling_dates": re.findall(
                rf"{code} 经 Tony (\d{{4}}-\d{{2}}-\d{{2}}) 裁定", basis),
            "basis_text": basis,
            "source_file_sha256": _SOURCE_PINS["seed_file_mainlines_strong"],
            "already_in_formal_scope": code in formal}
            for code in strong_input[mid].get("member_overrides") or ()]
        effective = {c: "FORMAL_SCOPE" for c in formal}
        for override in overrides:
            effective.setdefault(override["stock_code"], "SEED_OVERRIDE")
        record = {
            "mainline_id": mid, "mainline_name": registry[mid]["mainline_name"],
            "root_id": registry[mid]["canonical_subject_key"],
            "is_live_existing": True,
            "scope_version": "v" + str(scope["version_no"]),
            "scope_version_no": scope["version_no"],
            "scope_valid_from": scope["valid_from"],
            "scope_valid_to_excl": scope["valid_to_excl"],
            "anchor_key": scope["anchor_key"],
            "branch_keys": list(scope["branch_keys_json"]),
            "related_keys": list(scope["related_keys_json"]),
            "excluded_keys": list(scope["excluded_keys_json"]),
            "subject_keys": keys, "scope_source": scope["source"],
            "scope_source_review_id": scope["source_review_id"],
            "scope_operator": scope["operator"],
            "scope_created_at": scope["created_at"],
            "member_resolution": {
                "trade_date": SEED_DATE.isoformat(),
                "source_table": "subject_stock_daily_snapshot",
                "read_port": "M01 read_theme_members",
                "status": "PARTIAL" if partial else "OK", "keys": key_rows},
            "formal_members": [{"stock_code": c, "stock_id": sid(c),
                                "subject_keys": formal[c]}
                               for c in sorted(formal, key=sid)],
            "formal_member_stock_ids": sorted(sid(c) for c in formal),
            "member_overrides": overrides,
            "effective_seed_members": [{"stock_code": c, "stock_id": sid(c),
                                        "origin": effective[c]}
                                       for c in sorted(effective, key=sid)],
            "member_stock_ids": sorted(sid(c) for c in effective),
            # D3 approved (7723940078): honest False on the PARTIAL line.
            "scope_members_verified": not partial,
            "record_source": "R_A3_DB_LIVE_001_SCOPE_WITH_SEED_OVERLAY",
            "is_confirmed": True, "is_cmd_effective": False, "cmd_applied_at": None}
        scope_records.append(record)
        scope_summary[mid] = {
            "formal": len(formal),
            "overrides": [o["stock_code"] for o in overrides],
            "effective": len(effective),
            "missing_keys": [k["subject_key"] for k in key_rows
                             if k["status"] != "PRESENT"],
            "formal_stock_ids_sha256": _canon_digest(
                record["formal_member_stock_ids"]),
            "effective_stock_ids_sha256": _canon_digest(record["member_stock_ids"])}

    role_records = []
    for mid in sorted(live_ids):
        value = data["identity_facts"]["mainlines"][registry[mid]["mainline_name"]]
        sidecar = []
        for r in value["records"]:
            if r["stock_code"] in value["leaders"]:
                array = "leaders"
            elif r["stock_code"] in value["zhongjun"]:
                # Source array only; the recorded role (龙二) governs and
                # is never upgraded to zhongjun.
                array = "zhongjun"
            else:
                raise SeedBlocked(f"role record outside source arrays {mid}")
            sidecar.append({
                "stock_code": r["stock_code"], "stock_id": sid(r["stock_code"]),
                "stock_name": r["stock_name"], "role_original": r["role"],
                "temporary_role_type": {"龙头": "TEMPORARY_LEADER",
                                        "龙二": "TEMPORARY_SECOND_LEADER"}[r["role"]],
                "anchor_kind": r["anchor_kind"],
                "effective_from": r["effective_from"],
                "effective_to": r["effective_to"],
                "confirmed_at": r["confirmed_at"], "known_at": r["known_at"],
                "known_at_note": r["known_at_note"], "source_text": r["source"],
                "source_array": array,
                "is_cmd_effective": False, "cmd_applied_at": None})
        ended = [{
            "stock_code": r["stock_code"], "stock_id": sid(r["stock_code"]),
            "stock_name": r["stock_name"], "role_original": r["role"],
            "anchor_kind": r["anchor_kind"], "effective_from": r["effective_from"],
            "effective_to": r["effective_to"], "source_text": r["source"],
            "replaced_by_stock_code": r.get("replaced_by"),
            "replaced_by_stock_id": (sid(r["replaced_by"])
                                     if r.get("replaced_by") else None),
            "is_cmd_effective": False, "cmd_applied_at": None}
            for r in value["ended_records"]]
        role_records.append({
            "mainline_id": mid, "mainline_name": registry[mid]["mainline_name"],
            "root_id": registry[mid]["canonical_subject_key"],
            "role_presence_state": "TEMPORARY_PRESENT" if sidecar else "IDENTITY_UNKNOWN",
            "identity_status_original": value["identity_status"],
            "formal_leader_anchor_state": "IDENTITY_UNKNOWN",
            "formal_zhongjun_anchor_state": "IDENTITY_UNKNOWN",
            "active_formal_roles": [], "revoked_formal_roles": [],
            "temporary_role_sidecar": sidecar, "ended_temporary_records": ended,
            "record_source": "R_A3_TEMPORARY_OWNER_CONFIRMATION_SEED",
            "is_confirmed": False, "is_cmd_effective": False, "cmd_applied_at": None})

    ledger = data["pool_ledger"]
    entries = {r["event_key"]: r for r in ledger if r["event_type"] == "ENTRY_EVENT"}
    exits = [r for r in ledger if r["event_type"] == "EXIT_EVENT"]
    exit_by_ref = {r["ref_entry_key"]: r for r in exits}
    if (len(ledger), len(entries), len(exits)) != (610, 379, 230):
        raise SeedBlocked("ledger counts must be 610/379/230")
    states = data["pool_state"]["states"]
    view = {r["event_key"]: r for r in data["pool_view"]["in_pool"]}
    in_pool = [s for s in states if s["current_membership_status"] == "IN_POOL"]
    out_pool = [s for s in states if s["current_membership_status"] != "IN_POOL"]
    if (len(in_pool), len(out_pool)) != (149, 16):
        raise SeedBlocked("pool counts must be 149/16")
    if {s["event_key"] for s in in_pool} != set(entries) - set(exit_by_ref):
        raise SeedBlocked("ledger open set != pool-state in-pool set")
    if tuple(s["stock_code"] for s in states
             if s["big_yang_candidates_agent_review"]) != BIG_YANG_24:
        raise SeedBlocked("24 big-yang list mismatch")

    def pool_record(state):
        entry = entries[state["event_key"]]
        return {
            "stock_id": sid(state["stock_code"]),
            "domain_type": "INDEPENDENT_TWO_BOARD",
            "domain_id": "INDEPENDENT_TWO_BOARD",
            "path_id": "PATH_INDEPENDENT_TWO_BOARD",
            "stock_code": state["stock_code"], "stock_name": state["stock_name"],
            "event_key": state["event_key"],
            "entry_path_original": state["entry_path"],
            "admitted_trade_date": state["trigger_date"],
            "trigger_date": state["trigger_date"],
            "boards_on_trigger": entry.get("boards_on_trigger"),
            "clock": {k: state[k] for k in (
                "last_confirmed_strong_at", "clock_base", "clock_days_since_strong",
                "timer_days", "role_exempt", "identity_ended",
                "missing_days_clock_paused")},
            "big_yang_agent_review": {
                "candidates": state["big_yang_candidates_agent_review"],
                "agent_review": state["agent_review"],
                "threshold_status": "P_UNRULED", "clock_reset_applied": False,
                "strong_again_confirmed": False},
            "origin_attribution": "independent_leader:" + state["event_key"],
            "record_source": "R_A3_20261204_POOL_STATE_LEDGER_SEED",
            "is_confirmed": False, "is_effective": False,
            "is_cmd_effective": False, "cmd_applied_at": None,
            "source_state_record": state, "source_ledger_entry": entry,
            "source_pool_view_record": view.get(state["event_key"])}

    pool_records = sorted(
        (pool_record(s) for s in in_pool),
        key=lambda r: (r["stock_id"], r["domain_type"], r["domain_id"], r["path_id"]))
    mainline_exited = [{"entry": e, "exit": exit_by_ref[e["event_key"]],
                        "stock_id": sid(e["stock_code"])}
                       for e in entries.values() if e["entry_path"] == "mainline_strong"]
    if len(mainline_exited) != 23:
        raise SeedBlocked("mainline history must be 23, all exited")
    pool_audit = {
        "big_yang_24_stock_codes": list(BIG_YANG_24),
        "big_yang_exited_not_in_pool": [{
            "stock_code": s["stock_code"], "stock_id": sid(s["stock_code"]),
            "state": s, "ledger_entry": entries[s["event_key"]],
            "ledger_exit": exit_by_ref[s["event_key"]]}
            for s in states if s["stock_code"] in ("603960", "603955")],
        "exits_20261204": [{
            "stock_code": s["stock_code"], "stock_id": sid(s["stock_code"]),
            "state": s, "ledger_exit": exit_by_ref[s["event_key"]]}
            for s in out_pool],
        "mainline_strong_history_all_exited": sorted(
            mainline_exited, key=lambda x: x["entry"]["event_key"]),
        "independent_20261204": data["independent"],
        "pool_state_meta": {k: data["pool_state"][k] for k in (
            "script", "rule_version", "trade_date", "basis", "params",
            "open_cycles", "exits_written")}}

    payloads = {
        "REGISTRY_LIVE_IDENTITY": (identity_records, {
            "attestation": attestation, "registry_total": 36, "confirmed": 33,
            "live": 4,
            "void_duplicate_ids": sorted(
                r["mainline_id"] for r in tables["registry"]
                if r["identity_status"] != "confirmed"),
            "scope_rows_total": 35}),
        "LIVE_SCOPE": (scope_records, {
            "member_resolution_note": (
                "12-04 subject 快照缺口照实披露：缺键=MISSING_REQUESTED_KEY，"
                "VERIFIED 只指种子转写精确，不指 taxonomy 完整"),
            "summary": scope_summary}),
        "PRIOR_ROLE_T_MINUS_1": (role_records, {
            "identity_facts_meta": {k: data["identity_facts"][k] for k in (
                "script", "rule_version", "trade_date", "anchor_source",
                "anchor_kind", "note")}}),
        "ACTIVE_POOL_T_MINUS_1": (pool_records, pool_audit),
        "OBSERVATION_POOL_T_MINUS_1": (pool_records, pool_audit),
        "FORMAL_FADE_CMD": ([], {
            "status": "UNKNOWN", "live_mainline_ids": sorted(live_ids),
            "formal_fade_record_refs": [],
            "note": "无正式退潮与 Live 退出 CMD 证据；空记录非合法空，M09 观察不入载荷"}),
    }
    package = {}
    for domain in SEED_DOMAIN_ORDER:
        spec, (records, audit) = SEED_SPECS[domain], payloads[domain]
        row = {
            "snapshot_domain": domain, "snapshot_version": spec.version,
            "trade_date": TARGET_DATE, "cutoff_at": SNAPSHOT_CUTOFF_AT,
            "snapshot_as_of_basis": spec.basis,
            "contains_same_day_t_cmd_changes": False,
            "coverage_status": spec.coverage_status,
            "is_verified_legal_empty": False, "seed_provenance": SEED_PROVENANCE,
            "records": records, "isolated_unconfirmed_candidates": [],
            "candidate_channel_status": spec.candidate_channel_status,
            "content_digest": ""}
        row["content_digest"] = compute_seed_digest(row, audit)
        package[domain] = SeedSnapshot(row, audit)
    violation = validate_seed_package_shape(package, require_approved_digest=False)
    if violation:
        raise SeedBlocked(f"built package violates closed predicates: {violation}")
    return package


def seed_digest_registration(
        package: Mapping[str, SeedSnapshot]) -> dict[str, Any]:
    """Candidate registration payload; explicitly unconfirmed."""
    return {
        "package_id": PACKAGE_ID, "digest_schema_version": DIGEST_SCHEMA,
        "status": "CANDIDATE_UNCONFIRMED_PENDING_MIRA_D3_D9_AND_DIGEST_CONFIRMATION",
        "seed_date": SEED_DATE.isoformat(), "target_date": TARGET_DATE.isoformat(),
        "source_sha256": [dict(i) for i in SOURCE_SHA256],
        "domains": {d: {"snapshot_version": SEED_SPECS[d].version,
                        "record_count": len(package[d].row["records"]),
                        "content_digest": package[d].row["content_digest"]}
                    for d in SEED_DOMAIN_ORDER}}


def _field_equal(stored: Any, wanted: Any) -> bool:
    """Field equality; JSON containers by JCS bytes (JSONB numerics)."""
    if isinstance(wanted, (list, tuple, dict)):
        return (isinstance(stored, (list, tuple, dict))
                and jcs.canonicalize(_plain(stored))
                == jcs.canonicalize(_plain(wanted)))
    return stored == wanted and type(stored) is type(wanted) \
        if isinstance(wanted, bool) else stored == wanted


def _plain(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def load_seed_package(package: Mapping[str, SeedSnapshot], *, schema: str,
                      formal: bool, confirmed_digest_ref: str | None = None,
                      connect_params: Mapping[str, Any] = M12_CONNECT_PARAMS,
                      pgpassfile: str | None = None) -> SeedLoadResult:
    """One transaction: all absent inserts, all equal reuses, else rollback.

    ``formal=True`` additionally requires a whitelist schema (the
    isolated schema or the formal public schema), the six
    Mira-confirmed digest literals in code and the exact confirmation
    reference.  ``formal=False`` is temporary-probe only and refuses
    the formal, public and stage-1..5a schemas outright.
    """
    import psycopg2
    from source_adapters.market.m12_postgres import SEED_PACKAGE_AUDIT_TABLE

    if not _IDENTIFIER.fullmatch(schema):
        raise SeedBlocked(f"invalid schema {schema!r}")
    expected_dbname = validate_seed_target(
        schema=schema, formal=formal, connect_params=connect_params)
    if formal:
        if set(APPROVED_DIGESTS) != set(SEED_DOMAIN_ORDER) \
                or CONFIRMED_DIGEST_REF is None:
            raise SeedBlocked("six digests not Mira-confirmed; formal load refused")
        if confirmed_digest_ref != CONFIRMED_DIGEST_REF:
            raise SeedBlocked("confirmed_digest_ref must equal the code literal")
    else:
        if schema in (ISOLATED_SCHEMA, "e2e_20261207_stage5b_seed_internal",
                      "public", "e2e_20261203_internal"):
            raise SeedBlocked("temporary seed load refused in formal/public/5a schema")
        if confirmed_digest_ref is not None:
            raise SeedBlocked("temporary seed load carries no confirmation reference")
    violation = validate_seed_package_shape(package,
                                            require_approved_digest=formal)
    if violation:
        raise SeedBlocked(violation)
    audit = package_audit_record(package,
                                 confirmed_digest_ref=confirmed_digest_ref)
    if pgpassfile:
        os.environ["PGPASSFILE"] = pgpassfile  # reference only
    snapshots = f'"{schema}"."m12_formal_history_snapshots"'
    audits = f'"{schema}"."{SEED_PACKAGE_AUDIT_TABLE}"'
    columns = ("snapshot_domain,snapshot_version,trade_date,cutoff_at,"
               "snapshot_as_of_basis,contains_same_day_t_cmd_changes,"
               "coverage_status,is_verified_legal_empty,seed_provenance,"
               "records,isolated_unconfirmed_candidates,"
               "candidate_channel_status,content_digest")
    connection = psycopg2.connect(
        options="-c statement_timeout=30000 -c lock_timeout=10000 -c timezone=UTC",
        **connect_params)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            live_dbname = str(cursor.fetchone()[0])
            if live_dbname != expected_dbname:
                raise SeedBlocked(
                    f"seed connection database mismatch: expected "
                    f"{expected_dbname!r}, got {live_dbname!r}")
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",
                           (f"{schema}:{PACKAGE_ID}",))
            existing = {}
            for domain in SEED_DOMAIN_ORDER:
                cursor.execute(
                    f"SELECT {columns} FROM {snapshots} "
                    "WHERE snapshot_domain=%s AND snapshot_version=%s",
                    (domain, SEED_SPECS[domain].version))
                rows = _dicts(cursor)
                if rows:
                    existing[domain] = rows[0]
            cursor.execute(f"SELECT package_id,record_json FROM {audits} "
                           "WHERE package_id=%s", (PACKAGE_ID,))
            existing_audit = _dicts(cursor)
            if not existing and not existing_audit:
                for domain in SEED_DOMAIN_ORDER:
                    row = package[domain].row
                    cursor.execute(
                        f"INSERT INTO {snapshots} ({columns}) VALUES "
                        "(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s)",
                        (row["snapshot_domain"], row["snapshot_version"],
                         row["trade_date"], row["cutoff_at"],
                         row["snapshot_as_of_basis"],
                         row["contains_same_day_t_cmd_changes"],
                         row["coverage_status"], row["is_verified_legal_empty"],
                         row["seed_provenance"],
                         json.dumps(row["records"], ensure_ascii=False),
                         json.dumps(list(row["isolated_unconfirmed_candidates"]),
                                    ensure_ascii=False),
                         row["candidate_channel_status"], row["content_digest"]))
                cursor.execute(
                    f"INSERT INTO {audits} (package_id,record_json) "
                    "VALUES (%s,%s::jsonb)",
                    (PACKAGE_ID, json.dumps(audit, ensure_ascii=False)))
                reused = False
            elif len(existing) == len(SEED_DOMAIN_ORDER) and len(existing_audit) == 1:
                for domain in SEED_DOMAIN_ORDER:
                    stored, wanted = existing[domain], package[domain].row
                    unequal = [k for k in wanted
                               if not _field_equal(stored.get(k), wanted[k])]
                    if unequal:
                        raise SeedBlocked(
                            f"same seed key different fields {domain}: {unequal}")
                if not _field_equal(existing_audit[0]["record_json"], audit):
                    raise SeedBlocked("seed package audit differs from the package")
                reused = True
            else:
                raise SeedBlocked(
                    f"partial seed state: snapshots={sorted(existing)}, "
                    f"audits={len(existing_audit)}; whole package rolled back")
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
    return SeedLoadResult(
        schema=schema, formal=formal, reused=reused,
        digests={d: package[d].row["content_digest"] for d in SEED_DOMAIN_ORDER})


def main(argv: Sequence[str] | None = None) -> int:
    """Print the candidate digest registration; loads nothing."""
    if argv:
        raise SeedBlocked("e2e_stage5b_seed takes no arguments and loads nothing")
    print(json.dumps(seed_digest_registration(build_seed_package()),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
