"""Stage-5b seed temporary real-PostgreSQL probes (schemas kept).

Environment gate ``ALPHAPILOT_STAGE5B_SEED_PROBE=1``.  Real builder
(5432 read-only, pinned KB blobs, real M01 members), real loader and
real M12Service on 5434 temporary schemas only.  This probe never writes the formal isolated schema, public is only
counted, and the
stage-1..5a asset identity is recomputed read-only.

D10 approved (Mira #15 7723940078): the production predicate only
recognises the formal isolated schema, so this probe verifies load
form, JSONB readback digests, tampering, rollback and
same-literals-other-schema ST5 here; the six exact positive reads and
a genuinely issued proof wait for digest confirmation and formal load.
No doubles, no prefix relaxation, credentials only via PGPASSFILE.
"""

from __future__ import annotations

import copy
from datetime import date
import hashlib
import json
import os
import time
from typing import Any

from core.contracts.m12 import (
    FormalHistorySnapshotRequest, OperationChannel, SnapshotDomain,
)
from core.contracts.rs05_seed import Stage5bSeedProof
from engines.support_engine.rs05_stage5b_seed import (
    AUTHORIZED_DOMAINS_BY_PRINCIPAL, ISOLATED_SCHEMA, PACKAGE_ID,
    REQUEST_CUTOFF_AT, SEED_DOMAIN_ORDER, SEED_SPECS, TARGET_DATE,
    SeedSnapshot, audit_evidence_from_package_audit, compute_seed_digest,
    package_audit_record, validate_seed_package_shape,
    validate_seed_row_shape,
)
from runtime.e2e_stage5b_seed import (
    FORMAL_SEED_DATABASE, M12_CONNECT_PARAMS, SeedBlocked, build_seed_package,
    ensure_isolated_seed_database, load_seed_package, seed_reader_context,
    validate_formal_invariant_target, validate_seed_target,
)

SEED_PROBE_CONNECT_PARAMS = {
    **M12_CONNECT_PARAMS,
    "dbname": "alphapilot_cmd_iso_stage5b_seed_probe",
}
FORMAL_INVARIANT_CONNECT_PARAMS = {
    **M12_CONNECT_PARAMS,
    "dbname": FORMAL_SEED_DATABASE,
}

STAGE5A_ASSET_IDENTITY = (
    "862ff5ee72683bba5e69d037235b48c8945662c7c988ad3e9b40e7dd9c400a9a")
_COLUMNS = ("snapshot_domain,snapshot_version,trade_date,cutoff_at,"
            "snapshot_as_of_basis,contains_same_day_t_cmd_changes,"
            "coverage_status,is_verified_legal_empty,seed_provenance,records,"
            "isolated_unconfirmed_candidates,candidate_channel_status,"
            "content_digest")


def _connect(connect_params):
    import psycopg2
    from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(options="-c statement_timeout=30000 -c timezone=UTC",
                            **connect_params)


def _insert_rows(schema: str, rows, audit=None, *,
                 connect_params=SEED_PROBE_CONNECT_PARAMS) -> None:
    from source_adapters.market.m12_postgres import SEED_PACKAGE_AUDIT_TABLE
    connection = _connect(connect_params)
    try:
        with connection.cursor() as cursor:
            for row in rows:
                cursor.execute(
                    f'INSERT INTO "{schema}"."m12_formal_history_snapshots" '
                    f"({_COLUMNS}) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,"
                    "%s::jsonb,%s::jsonb,%s,%s)",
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
            if audit is not None:
                cursor.execute(
                    f'INSERT INTO "{schema}"."{SEED_PACKAGE_AUDIT_TABLE}" '
                    "(package_id,record_json) VALUES (%s,%s::jsonb)",
                    (PACKAGE_ID, json.dumps(audit, ensure_ascii=False)))
        connection.commit()
    finally:
        connection.close()


def _counts(schema: str, *,
            connect_params=SEED_PROBE_CONNECT_PARAMS) -> dict[str, int]:
    from source_adapters.market.m12_postgres import SEED_PACKAGE_AUDIT_TABLE
    connection = _connect(connect_params)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            out = {}
            for table in ("m12_formal_history_snapshots", SEED_PACKAGE_AUDIT_TABLE,
                          "m12_assets"):
                cursor.execute(f'SELECT count(*) FROM "{schema}"."{table}"')
                out[table] = int(cursor.fetchone()[0])
            return out
    finally:
        connection.rollback()
        connection.close()


def _blocked_load(package, schema, *, connect_params) -> str:
    from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE
    try:
        load_seed_package(package, schema=schema, formal=False,
                          connect_params=connect_params,
                          pgpassfile=DEFAULT_PGPASSFILE)
    except SeedBlocked as exc:
        return str(exc)
    raise AssertionError(f"load into {schema} was not blocked")


def _request(module, domain, **kw):
    return FormalHistorySnapshotRequest(
        context=seed_reader_context(module, run_id="stage5b-seed-probe",
                                    correlation_id="stage5b-seed-probe"),
        operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
        snapshot_domain=SnapshotDomain(domain),
        snapshot_version=kw.pop("version", SEED_SPECS[domain].version),
        trade_date=kw.pop("trade_date", TARGET_DATE), **kw)


def _envelope(service, request) -> dict[str, Any]:
    env = service.read_formal_history_snapshot(request)
    return {"status": env.read_status.value, "records": len(env.records),
            "codes": [d.code for d in env.diagnostics],
            "messages": [d.message for d in env.diagnostics]}


def _tamper_cases(package) -> dict[str, str]:
    """Real package copies; digest recomputed except the stale-digest case."""
    cases: dict[str, tuple[str, Any, bool]] = {}

    def case(name, domain, mutate, redigest=True):
        cases[name] = (domain, mutate, redigest)

    case("N03_stale_digest", "REGISTRY_LIVE_IDENTITY",
         lambda r, a: r["records"][0].update(mainline_name="tampered"), False)
    case("N07_same_day_cmd", "ACTIVE_POOL_T_MINUS_1",
         lambda r, a: r.update(contains_same_day_t_cmd_changes=True))
    case("N11_semiconductor_scope", "LIVE_SCOPE",
         lambda r, a: r["records"][0].update(mainline_id="ml_9013944_recap"))
    case("N12_live_three", "REGISTRY_LIVE_IDENTITY",
         lambda r, a: [x.update(is_live=False) for x in r["records"]
                       if x["mainline_id"] == "ml_9014636_202605"])
    case("N13_override_overwrites_formal", "LIVE_SCOPE",
         lambda r, a: r["records"][0]["member_overrides"][0].update(
             already_in_formal_scope=True))
    case("N14_600601_single_date", "LIVE_SCOPE",
         lambda r, a: r["records"][1]["member_overrides"][0].update(
             ruling_dates=["2026-12-04"]))
    case("N15_override_wrong_line", "LIVE_SCOPE",
         lambda r, a: r["records"][2].update(
             member_overrides=copy.deepcopy(r["records"][0]["member_overrides"])))
    case("N16_role_cmd_true", "PRIOR_ROLE_T_MINUS_1",
         lambda r, a: r["records"][0].update(is_cmd_effective=True))
    case("N17_pool_cmd_time", "ACTIVE_POOL_T_MINUS_1",
         lambda r, a: r["records"][0].update(
             cmd_applied_at="2026-12-04T15:00:00+08:00"))
    case("N18_second_leader_to_zhongjun", "PRIOR_ROLE_T_MINUS_1",
         lambda r, a: r["records"][0]["temporary_role_sidecar"][1].update(
             role_original="中军", temporary_role_type="TEMPORARY_ZHONGJUN"))
    case("N19_unknown_line_filled", "PRIOR_ROLE_T_MINUS_1",
         lambda r, a: r["records"][1].update(role_presence_state="TEMPORARY_PRESENT"))
    case("N20_confirmed_at_filled", "PRIOR_ROLE_T_MINUS_1",
         lambda r, a: r["records"][0]["temporary_role_sidecar"][0].update(
             confirmed_at="2026-12-02T15:00:00+08:00"))
    case("N21_pool_exact_duplicate", "ACTIVE_POOL_T_MINUS_1",
         lambda r, a: r["records"].__setitem__(-1, copy.deepcopy(r["records"][0])))
    case("N23_exited_back_in_pool", "ACTIVE_POOL_T_MINUS_1",
         lambda r, a: r["records"][0].update(stock_code="603960",
                                             stock_id="603960.SH"))
    case("N24_big_yang_clock_reset", "ACTIVE_POOL_T_MINUS_1",
         lambda r, a: r["records"][0]["big_yang_agent_review"].update(
             clock_reset_applied=True))
    case("N26_fade_legal_empty", "FORMAL_FADE_CMD",
         lambda r, a: r.update(is_verified_legal_empty=True))
    case("N27_fade_verified", "FORMAL_FADE_CMD",
         lambda r, a: r.update(coverage_status="VERIFIED"))
    out = {}
    for name, (domain, mutate, redigest) in cases.items():
        row = copy.deepcopy(package[domain].row)
        audit = copy.deepcopy(package[domain].audit_evidence)
        mutate(row, audit)
        if redigest:
            row["content_digest"] = compute_seed_digest(row, audit)
        violation = validate_seed_row_shape(row, audit,
                                            require_approved_digest=False)
        if violation is None:
            raise AssertionError(f"{name} was not refused")
        out[name] = violation
    # N04: self-consistent redigest outside the confirmed set is refused.
    row, audit = package["LIVE_SCOPE"].row, package["LIVE_SCOPE"].audit_evidence
    changed = copy.deepcopy(row); changed["records"][0]["mainline_name"] = "tampered"
    changed["content_digest"] = compute_seed_digest(changed, audit)
    out["N04_unapproved_digest"] = validate_seed_row_shape(changed, audit)
    # N05: domain+version crossed.
    crossed = {**copy.deepcopy(row),
               "snapshot_version": SEED_SPECS["REGISTRY_LIVE_IDENTITY"].version}
    out["N05_domain_version_cross"] = validate_seed_row_shape(
        crossed, audit, require_approved_digest=False)
    # N22: a mainline-history stock revived as a mainline qualification.
    pool = copy.deepcopy(package["ACTIVE_POOL_T_MINUS_1"])
    pool.row["records"][0]["domain_type"] = "MAINLINE"
    pool.row["content_digest"] = compute_seed_digest(pool.row, pool.audit_evidence)
    out["N22_mainline_qualification"] = validate_seed_row_shape(
        pool.row, pool.audit_evidence, require_approved_digest=False)
    # N25: ACTIVE != OBSERVATION.
    changed = dict(package)
    obs = copy.deepcopy(package["OBSERVATION_POOL_T_MINUS_1"])
    obs.row["records"][0]["stock_name"] = "tampered"
    obs.row["content_digest"] = compute_seed_digest(obs.row, obs.audit_evidence)
    changed["OBSERVATION_POOL_T_MINUS_1"] = obs
    out["N25_pool_mismatch"] = validate_seed_package_shape(
        changed, require_approved_digest=False)
    # N28 (audit leg): a replaced source pin breaks the package audit.
    record = package_audit_record(package, confirmed_digest_ref=None)
    record["source_sha256"][0]["sha256"] = "0" * 64
    out["N28_source_pin_replaced"] = audit_evidence_from_package_audit(
        record, "LIVE_SCOPE", require_confirmed_ref=False)[1]
    if any(v is None for v in out.values()):
        raise AssertionError(f"unrefused tamper cases: {out}")
    return out


def _stage5a_identity_and_public(
        *, connect_params=FORMAL_INVARIANT_CONNECT_PARAMS) -> dict[str, Any]:
    expected_db = validate_formal_invariant_target(connect_params)
    connection = _connect(connect_params)
    try:
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT current_database()")
            live_db = str(cursor.fetchone()[0])
            if live_db != expected_db:
                raise SeedBlocked(
                    f"formal invariant connection mismatch: expected "
                    f"{expected_db!r}, got {live_db!r}")
            cursor.execute("SHOW transaction_read_only")
            tx_read_only = str(cursor.fetchone()[0]).strip().lower()
            if tx_read_only != "on":
                raise SeedBlocked(
                    "formal invariant check requires READ ONLY transaction")
            cursor.execute(
                "SELECT producer_module,artifact_kind,natural_version_key,"
                "pinned_version_ref,trade_date,content_digest "
                'FROM "e2e_20261203_internal"."m12_assets"')
            names = [c[0] for c in cursor.description]
            assets = []
            for row in cursor.fetchall():
                item = dict(zip(names, row))
                item["trade_date"] = item["trade_date"].isoformat()
                assets.append(item)
            assets.sort(key=lambda a: tuple(a[k] for k in names))
            digest = hashlib.sha256(json.dumps(
                assets, sort_keys=True, ensure_ascii=False,
                separators=(",", ":")).encode("utf-8")).hexdigest()
            public = {}
            for table in ("m12_assets", "m12_audit_records",
                          "m12_formal_history_snapshots"):
                cursor.execute(f'SELECT count(*) FROM "public"."{table}"')
                public[table] = int(cursor.fetchone()[0])
            cursor.execute("SELECT count(*) FROM information_schema.schemata "
                           "WHERE schema_name=%s", (ISOLATED_SCHEMA,))
            formal = int(cursor.fetchone()[0])
            return {"dbname": live_db, "transaction_read_only": tx_read_only,
                    "stage5a_assets": len(assets), "stage5a_identity": digest,
                    "public": public, "formal_schema_present": formal}
    finally:
        connection.rollback()
        connection.close()


def run_probe(
        *, connect_params=SEED_PROBE_CONNECT_PARAMS,
        formal_connect_params=FORMAL_INVARIANT_CONNECT_PARAMS,
) -> dict[str, Any]:
    from engines.support_engine.m12_collaboration import (
        M12Service, _determine_snapshot_truth_configured)
    from source_adapters.market.m12_postgres import (
        DEFAULT_PGPASSFILE, SEED_PACKAGE_AUDIT_TABLE, STAGE1_SHAPE,
        bootstrap_m12)

    base = f"e2e_stage5b_seed_test_{os.getpid()}_{int(time.time())}"
    schemas = {name: f"{base}_{name}" for name in ("a", "b", "c", "d")}
    write_dbname = validate_seed_target(
        schema=schemas["a"], formal=False, connect_params=connect_params)
    formal_dbname = validate_formal_invariant_target(formal_connect_params)
    if write_dbname == formal_dbname:
        raise SeedBlocked(
            "isolated write target and formal invariant target must not match")
    package = build_seed_package(pgpassfile=DEFAULT_PGPASSFILE)
    again = build_seed_package(pgpassfile=DEFAULT_PGPASSFILE)
    digests = {d: package[d].row["content_digest"] for d in SEED_DOMAIN_ORDER}
    package_shape_violation = validate_seed_package_shape(
        package, require_approved_digest=False)
    if package_shape_violation:
        raise SeedBlocked(package_shape_violation)
    db_created = ensure_isolated_seed_database(
        connect_params=connect_params, pgpassfile=DEFAULT_PGPASSFILE)
    out: dict[str, Any] = {
        "write_dbname": write_dbname,
        "isolated_db_created": db_created,
        "formal_invariant_dbname": formal_dbname,
        "schemas": schemas, "schemas_retained": True,
        "confirmed_digests": digests,
        "record_counts": {d: len(package[d].row["records"])
                          for d in SEED_DOMAIN_ORDER},
        "build_twice_identical": (
            digests == {d: again[d].row["content_digest"]
                        for d in SEED_DOMAIN_ORDER}
            and all(package[d].row["records"] == again[d].row["records"]
                    and package[d].audit_evidence == again[d].audit_evidence
                    for d in SEED_DOMAIN_ORDER)),
        "package_shape_violation": package_shape_violation,
        "tamper": _tamper_cases(package),
    }
    repositories = {name: bootstrap_m12(schema=schema, shape=STAGE1_SHAPE,
                                        pgpassfile=DEFAULT_PGPASSFILE,
                                        **connect_params)
                    for name, schema in schemas.items()}
    if any(repo.dbname != write_dbname for repo in repositories.values()):
        raise SeedBlocked(
            "isolated probe repository dbname drifted from write target")
    first = load_seed_package(package, schema=schemas["a"], formal=False,
                              connect_params=connect_params,
                              pgpassfile=DEFAULT_PGPASSFILE)
    second = load_seed_package(package, schema=schemas["a"], formal=False,
                               connect_params=connect_params,
                               pgpassfile=DEFAULT_PGPASSFILE)
    out["load"] = {"first_reused": first.reused, "second_reused": second.reused,
                   "counts": _counts(schemas["a"], connect_params=connect_params)}
    # JSONB readback: recompute every digest from stored row + audit.
    repository = repositories["a"]
    audit = repository.get_stage5b_seed_package_audit(package_id=PACKAGE_ID)
    stored = {}
    for domain in SEED_DOMAIN_ORDER:
        row = repository.get_snapshot(
            snapshot_domain=domain,
            snapshot_version=SEED_SPECS[domain].version)
        evidence, violation = audit_evidence_from_package_audit(
            audit, domain, require_confirmed_ref=False)
        if row is None or violation is not None:
            raise AssertionError(f"readback {domain}: {violation}")
        stored[domain] = SeedSnapshot(row, evidence)
    out["jsonb_readback"] = {
        "digests_equal": {d: stored[d].row["content_digest"] == digests[d]
                          and compute_seed_digest(stored[d].row,
                                                  stored[d].audit_evidence)
                          == digests[d] for d in SEED_DOMAIN_ORDER},
        "package_shape_violation": validate_seed_package_shape(
            stored, require_approved_digest=False),
        "fade": {"records": list(stored["FORMAL_FADE_CMD"].row["records"]),
                 "coverage": stored["FORMAL_FADE_CMD"].row["coverage_status"],
                 "legal_empty":
                     stored["FORMAL_FADE_CMD"].row["is_verified_legal_empty"]}}

    service = M12Service(repository)
    # N01: existing seed-provenance row outside the closed set.
    outside = {**copy.deepcopy(package["FORMAL_FADE_CMD"].row),
               "snapshot_version": "rs05-unregistered-seed-v1"}
    _insert_rows(schemas["a"], [outside], connect_params=connect_params)
    out["service"] = {
        "N01_outside_set_st4": _envelope(service, _request(
            "M11", "FORMAL_FADE_CMD", version="rs05-unregistered-seed-v1")),
        "N06_wrong_target": _envelope(service, _request(
            "M11", "LIVE_SCOPE", trade_date=date(2026, 12, 8))),
        "N08_other_schema_st5": _envelope(
            service, _request("M11", "LIVE_SCOPE")),
        "N09_principal_domain": _envelope(
            service, _request("M09", "ACTIVE_POOL_T_MINUS_1")),
        "N10_filter": _envelope(service, _request(
            "M11", "ACTIVE_POOL_T_MINUS_1", domain_filter="MAINLINE")),
    }
    # r2: the exact stored literals (row + package audit) under the
    # retained pre-r2 schema name are ST5 with zero records.  Pure
    # classifier call only: the old schema is never opened or written.
    _truth, _code, _records, _diags = _determine_snapshot_truth_configured(
        _request("M11", "LIVE_SCOPE"), stored["LIVE_SCOPE"].row,
        "e2e_20261207_stage5b_seed_internal", audit)
    out["r2_same_literals_old_schema"] = {
        "formal_schema": ISOLATED_SCHEMA,
        "old_schema": "e2e_20261207_stage5b_seed_internal",
        "truth": _truth, "code": _code, "records": len(_records),
        "messages": [d.message for d in _diags]}
    # N02: seed identity missing in the partial schema (before its load).
    _insert_rows(schemas["b"], [package["REGISTRY_LIVE_IDENTITY"].row],
                 connect_params=connect_params)
    out["service"]["N02_missing"] = _envelope(
        M12Service(repositories["b"]), _request("M11", "LIVE_SCOPE"))
    # N30: partial / audit missing / same key different digest.
    _insert_rows(schemas["c"],
                 [package[d].row for d in SEED_DOMAIN_ORDER],
                 connect_params=connect_params)
    tampered = [copy.deepcopy(package[d].row) for d in SEED_DOMAIN_ORDER]
    tampered[1]["content_digest"] = "0" * 64
    _insert_rows(schemas["d"], tampered,
                 audit=package_audit_record(package, confirmed_digest_ref=None),
                 connect_params=connect_params)
    out["N30"] = {
        "partial": _blocked_load(package, schemas["b"],
                                 connect_params=connect_params),
        "audit_missing": _blocked_load(package, schemas["c"],
                                       connect_params=connect_params),
        "different_digest": _blocked_load(package, schemas["d"],
                                           connect_params=connect_params),
        "counts_after": {n: _counts(schemas[n], connect_params=connect_params)
                         for n in ("b", "c", "d")}}
    # Formal gate: refused without the exact confirmation reference.
    try:
        load_seed_package(package, schema=ISOLATED_SCHEMA, formal=True,
                          connect_params=connect_params,
                          pgpassfile=DEFAULT_PGPASSFILE)
        raise AssertionError("formal load was not refused")
    except SeedBlocked as exc:
        out["formal_gate"] = str(exc)
    # N31: immutability triggers, each in its own real transaction.
    import psycopg2
    out["N31"] = {}
    for name, sql in (
            ("update", f'UPDATE "{schemas["a"]}"."m12_formal_history_snapshots" '
                       "SET coverage_status='VERIFIED'"),
            ("delete", f'DELETE FROM "{schemas["a"]}"."{SEED_PACKAGE_AUDIT_TABLE}"'),
            ("truncate", f'TRUNCATE "{schemas["a"]}"."{SEED_PACKAGE_AUDIT_TABLE}"')):
        connection = _connect(connect_params)
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql)
            connection.commit()
            raise AssertionError(f"{name} was not refused by the database")
        except psycopg2.Error as exc:
            connection.rollback()
            out["N31"][name] = str(exc).strip().splitlines()[0]
        finally:
            connection.close()
    # N36 (pre-confirmation leg): no proof issues here, self-made fails.
    proof = Stage5bSeedProof(
        proof_id="self-made", package_id=PACKAGE_ID, schema=schemas["a"],
        principal_id="M11", correlation_id="stage5b-seed-probe",
        target_trade_date=TARGET_DATE, request_cutoff_at=REQUEST_CUTOFF_AT,
        snapshot_identities=tuple((d, SEED_SPECS[d].version, digests[d])
                                  for d in SEED_DOMAIN_ORDER),
        authorized_domains=AUTHORIZED_DOMAINS_BY_PRINCIPAL["M11"],
        projection_ids=(), issued_by_read_port_id=service.read_port_id)
    out["N36_pre_confirmation"] = {
        "issued": service.issue_stage5b_seed_proof(
            seed_reader_context("M11", run_id="p",
                                correlation_id="stage5b-seed-probe"), ()),
        "self_made_verified": service.verify_stage5b_seed_proof(
            proof, principal_id="M11", correlation_id="stage5b-seed-probe",
            target_trade_date=TARGET_DATE)}
    out["invariants"] = _stage5a_identity_and_public(
        connect_params=formal_connect_params)
    out["counts_a_final"] = _counts(
        schemas["a"], connect_params=connect_params)
    ok = (out["build_twice_identical"] and out["package_shape_violation"] is None
          and not first.reused and second.reused
          and all(out["jsonb_readback"]["digests_equal"].values())
          and out["jsonb_readback"]["package_shape_violation"] is None
          and all(v["status"] == "BLOCKED" and v["records"] == 0
                  for v in out["service"].values())
          and out["service"]["N01_outside_set_st4"]["codes"]
          == ["M12_SEED_UNVERIFIED_OR_UNAPPROVED"]
          and out["write_dbname"] == write_dbname
          and out["invariants"]["dbname"] == FORMAL_SEED_DATABASE
          and out["invariants"]["transaction_read_only"] == "on"
          and out["write_dbname"] != out["invariants"]["dbname"]
          and out["invariants"]["stage5a_identity"] == STAGE5A_ASSET_IDENTITY
          and set(out["invariants"]["public"].values()) == {0}
          and out["r2_same_literals_old_schema"]["truth"] == "ST5"
          and out["r2_same_literals_old_schema"]["records"] == 0
          and out["N36_pre_confirmation"] == {"issued": None,
                                              "self_made_verified": False})
    out["ok"] = bool(ok)
    return out


def main() -> int:
    if os.environ.get("ALPHAPILOT_STAGE5B_SEED_PROBE") != "1":
        print(json.dumps({"probe": "NOT_RUN",
                          "reason": "ALPHAPILOT_STAGE5B_SEED_PROBE=1 required"}))
        return 2
    out = run_probe()
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
