"""Stage-5b assembly root: proved seed -> M02/M03/M10/M09/M11, D8 double run."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any

from core.contracts import m09 as C9
from core.contracts import m10 as C10
from core.contracts import m11 as C11
from core.contracts.m05 import SaveStatus
from engines.support_engine.m12_collaboration import M12Service
from engines.support_engine.rs05_stage5b_seed import (
    APPROVED_DIGESTS, CONFIRMED_DIGEST_REF, ISOLATED_SCHEMA,
    SEED_DOMAIN_ORDER, validate_seed_package_shape)
from engines.theme_engine.m09_mainline_cycle import (
    run_fade_r1_structural, run_fade_r2_sentiment, run_single_mainline_cycle)
from engines.theme_engine.m10_role_research import run_pre_cycle_role_facts
from engines.theme_engine.m11_strong_stock import M11StrongStockServiceImpl
from runtime.e2e_stage2_common import save_and_readback
from runtime.e2e_stage2_m02m04 import m02_payload_equal
from runtime.e2e_stage5a_m03 import STAGE5B_M03_SPEC, m03_context, m03_save_request
from runtime.e2e_stage5b_adapters import (
    CUTOFF_AT, FADE_VERSION, M09Ports, M10Ports, M11Ports, POOL_VERSION,
    ROLE_VERSION, SCOPE_VERSION, Stage5bBlocked, Stage5bState, TRADE_DATE,
    approved_board_code_table, m03_channel, m11_bindings, obtain_seed)
from runtime.e2e_stage5b_seed import (
    FORMAL_SEED_DATABASE, M12_CONNECT_PARAMS, SeedBlocked, build_seed_package,
    ensure_isolated_seed_database, load_seed_package,
    validate_formal_invariant_target, validate_seed_target,
)
from runtime.e2e_stage5b_supply import (
    M03_WINDOW_START, PURPOSE, build_stage5b_m02_save_request,
    compute_stage5b_m03, m02_supply_summary, read_stage5b_stock_supply,
    run_stage5b_m02_composite, stage5b_m01, stock_supply_summary)
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12

NOT_RUN = ("M09 E2_CROSS_COMPARISON", "M09 E5_PERSISTENCE",
           "M10 E2_POST_CYCLE_ROLE_STUDY", "M11 E2_INDEPENDENT_TWO_BOARD_OBSERVATION",
           "M02 EQUITY_DAILY_ANCHOR (D7)", "CMD", "FORMAL_HISTORY", "PUBLISH",
           "MERGE", "FREEZE", "OTHER_DATES", "DF06B_NO_SUPPLY")
STAGE5B_RUNNER_CONNECT_PARAMS = {
    **M12_CONNECT_PARAMS,
    "dbname": "alphapilot_cmd_iso_stage5b",
}
FORMAL_INVARIANT_CONNECT_PARAMS = {
    **M12_CONNECT_PARAMS,
    "dbname": FORMAL_SEED_DATABASE,
}


def _connect(connect_params):
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(
        options="-c statement_timeout=60000 -c timezone=UTC",
        **connect_params)


def database_state(
        schema: str = ISOLATED_SCHEMA, *,
        connect_params=STAGE5B_RUNNER_CONNECT_PARAMS,
        formal_connect_params=FORMAL_INVARIANT_CONNECT_PARAMS,
) -> dict[str, Any]:
    expected_formal = validate_formal_invariant_target(formal_connect_params)

    def _assets(cursor, sch):
        cursor.execute(
            "SELECT producer_module,artifact_kind,natural_version_key,"
            "pinned_version_ref,trade_date,content_digest "
            f'FROM "{sch}"."m12_assets"')
        names = [c[0] for c in cursor.description]
        rows = []
        for row in cursor.fetchall():
            item = dict(zip(names, row))
            item["trade_date"] = item["trade_date"].isoformat()
            rows.append(item)
        rows.sort(key=lambda a: tuple(a[k] for k in names))
        return rows

    def _digest(rows):
        return hashlib.sha256(json.dumps(
            rows, sort_keys=True, ensure_ascii=False,
            separators=(",", ":")).encode()).hexdigest()

    iso_conn = _connect(connect_params)
    try:
        with iso_conn.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT current_database()")
            iso_db = str(cursor.fetchone()[0])
            mine = _assets(cursor, schema)
            counts = {}
            for table in ("m12_assets", "m12_audit_records",
                          "m12_formal_history_snapshots",
                          "m12_rs05_stage5b_seed_audits"):
                cursor.execute(f'SELECT count(*) FROM "{schema}"."{table}"')
                counts[table] = int(cursor.fetchone()[0])
    finally:
        iso_conn.rollback()
        iso_conn.close()

    formal_conn = _connect(formal_connect_params)
    try:
        with formal_conn.cursor() as cursor:
            cursor.execute("SET TRANSACTION READ ONLY")
            cursor.execute("SELECT current_database()")
            formal_db = str(cursor.fetchone()[0])
            if formal_db != expected_formal:
                raise SeedBlocked(
                    f"formal invariant connection mismatch: expected "
                    f"{expected_formal!r}, got {formal_db!r}")
            cursor.execute("SHOW transaction_read_only")
            if str(cursor.fetchone()[0]).strip().lower() != "on":
                raise SeedBlocked(
                    "formal invariant check requires READ ONLY transaction")
            prior = _assets(cursor, "e2e_20261203_internal")
            public = {}
            for table in ("m12_assets", "m12_audit_records",
                          "m12_formal_history_snapshots"):
                cursor.execute(f'SELECT count(*) FROM "public"."{table}"')
                public[table] = int(cursor.fetchone()[0])
    finally:
        formal_conn.rollback()
        formal_conn.close()

    return {"dbname": iso_db, "formal_invariant_dbname": formal_db,
            "schema": schema, "counts": counts, "assets": mine,
            "identity_digest": _digest(mine),
            "composition": dict(Counter(
                f"{a['producer_module']}/{a['artifact_kind']}" for a in mine)),
            "stage1_5a_assets": len(prior),
            "stage1_5a_identity": _digest(prior),
            "public": public}


def _out(output: Any) -> dict[str, Any]:
    p = getattr(output, "artifact", None)
    return {"job_status": output.job_status.value, "save_status": output.save_status.value,
            "pinned": output.pinned_version_ref,
            "artifact": None if p is None else {
                "study_version": p.study_version, "digest": p.content_digest,
                "status": p.artifact_status.value,
                "eligibility": p.digest_publish_eligibility.value},
            "diagnostics": [f"{d.code}:{d.message}" for d in output.handover_diagnostics]}


def run_once(*, service, m01, run_id: str, correlation_id: str, m03_computation,
             expected_source_hashes=None, expected_m02_digest=None) -> dict[str, Any]:
    state = Stage5bState(service=service)
    seed = obtain_seed(state, run_id=run_id, correlation_id=correlation_id)
    state.supply = read_stage5b_stock_supply(m01, board_code_table=approved_board_code_table())
    if state.supply.df07.status != "COMPLETE":
        raise Stage5bBlocked(f"DF-07 window {state.supply.df07.status}")
    hashes = dict(state.supply.source_hashes)
    hashes["m03_cross_section"] = m03_computation.summary["cross_section_digest"]
    if expected_source_hashes is not None and hashes != expected_source_hashes:
        raise Stage5bBlocked(f"SOURCE_DRIFT { {k:(expected_source_hashes.get(k), v) for k,v in hashes.items() if expected_source_hashes.get(k)!=v} }")
    state.calendar = m01.read_calendar(exchange="SSE", start_date=TRADE_DATE,
                                       end_date=TRADE_DATE, purpose=PURPOSE)
    # M02 composite only (D7), zero-write compute first for drift stop.
    m02 = run_stage5b_m02_composite(m01, run_id=run_id)
    if m02.composite is None:
        raise Stage5bBlocked(f"M02 composite absent {m02_supply_summary(m02)}")
    if expected_m02_digest and m02.composite.content_digest != expected_m02_digest:
        raise Stage5bBlocked("SOURCE_DRIFT M02 digest changed")
    req = build_stage5b_m02_save_request(m02.composite, run_id=run_id, correlation_id=correlation_id)
    receipt, readback, diags = save_and_readback(service, req, payload_equal=m02_payload_equal)
    if receipt.save_status is not SaveStatus.SAVED or readback is None or diags:
        raise Stage5bBlocked(f"M02 save {receipt} {diags}")
    state.m02_ref = receipt.pinned_version_ref
    state.readbacks[state.m02_ref] = readback
    result: dict[str, Any] = {"run_id": run_id, "seed": seed, "source_hashes": hashes,
                              "supply": stock_supply_summary(state.supply),
                              "m02": {**m02_supply_summary(m02), "pinned": state.m02_ref,
                                      "reused": bool(receipt.idempotent_reused)},
                              "calendar_quality": state.calendar.quality}
    # M03 computed once by caller, saved each run.
    ctx = m03_context(run_id=run_id, correlation_id=correlation_id, spec=STAGE5B_M03_SPEC)
    m03_saves = []
    for p in m03_computation.results:
        r, rb, d = save_and_readback(service, m03_save_request(p, ctx))
        if r.save_status is not SaveStatus.SAVED or rb is None or d:
            raise Stage5bBlocked(f"M03 save {p.object_id} {r} {d}")
        state.readbacks[r.pinned_version_ref] = rb
        if p.object_type.value == "EQUITY":
            state.m03[p.object_id] = r.pinned_version_ref
        m03_saves.append({"object_id": p.object_id, "digest": p.content_digest,
                          "status": p.composite_status.value, "pinned": r.pinned_version_ref,
                          "reused": bool(r.idempotent_reused)})
    result["m03"] = {"summary": dict(m03_computation.summary), "saved": len(m03_saves),
                     "reused": sum(x["reused"] for x in m03_saves), "assets": m03_saves}
    lines = sorted(state.scope)
    sidecar = {e.mainline_id: e for e in state.sidecar()}
    # M10 E1 four lines: all saved SSE member M03 bound (D5).
    result["m10"] = {}
    for mid in lines:
        bindings, evidence = [], []
        for sid in state.members(mid):
            ref = state.m03.get(sid)
            if sid.endswith(".SH") and ref:
                bindings.append(C10.M03StockBinding(sid, ref))
                evidence.append(f"m03-binding:{sid}:CHANNEL1:{ref}")
            else:
                evidence.append(f"m03-unbound:{sid}:{'NON_SSE_NOT_EVALUABLE' if not sid.endswith('.SH') else 'SSE_NO_M03_ASSET_NOT_EVALUABLE'}")
        ports = M10Ports(state, evidence=state.common_evidence(*evidence, sidecar[mid].evidence_ref),
                         upstream=(SCOPE_VERSION, ROLE_VERSION, *[b.m03_pinned_version_ref for b in bindings]))
        output = run_pre_cycle_role_facts(C10.PreCycleRoleFactsRequest(
            trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT, run_id=run_id, purpose=PURPOSE,
            target_mainline_id=mid, live_snapshot_version=SCOPE_VERSION,
            role_snapshot_version=ROLE_VERSION, m03_stock_bindings=tuple(bindings)),
            m01_port=ports, m12_history_port=ports, m12_artifact_port=ports, handover_port=ports)
        result["m10"][mid] = _out(output)
    # M09 E1/E3/E4
    result["m09"] = {}
    for mid in lines:
        result["m09"][mid] = {}
        if mid not in state.m10_refs:
            result["m09"][mid]["E1"] = {"blocked": "M10 asset not saved"}
        else:
            ports = M09Ports(state, evidence=state.common_evidence(sidecar[mid].evidence_ref),
                             upstream=(SCOPE_VERSION, state.m02_ref, state.m10_refs[mid]))
            result["m09"][mid]["E1"] = _out(run_single_mainline_cycle(C9.SingleMainlineCycleRequest(
                TRADE_DATE, CUTOFF_AT, run_id, PURPOSE, "SSE", mid, SCOPE_VERSION,
                state.m02_ref, None, state.m10_refs[mid]),
                fact_port=ports, asset_port=ports, handover_port=ports))
        ports = M09Ports(state, evidence=state.common_evidence(sidecar[mid].evidence_ref, "df06b:no-supply"),
                         upstream=(SCOPE_VERSION,))
        result["m09"][mid]["E3"] = _out(run_fade_r1_structural(C9.FadeR1StructuralRequest(
            TRADE_DATE, CUTOFF_AT, run_id, PURPOSE, "SSE", mid, SCOPE_VERSION, None),
            fact_port=ports, asset_port=ports, handover_port=ports))
        ports = M09Ports(state, evidence=state.common_evidence(sidecar[mid].evidence_ref),
                         upstream=(SCOPE_VERSION, state.m02_ref))
        result["m09"][mid]["E4"] = _out(run_fade_r2_sentiment(C9.FadeR2SentimentRequest(
            TRADE_DATE, CUTOFF_AT, run_id, PURPOSE, "SSE", mid, SCOPE_VERSION, state.m02_ref),
            fact_port=ports, asset_port=ports, handover_port=ports))
    # M11 E1 four lines + E3
    result["m11_e1"] = {}
    for mid in lines:
        if mid not in state.m09_e1_refs:
            result["m11_e1"][mid] = {"blocked": "M09 E1 pinned readback not available"}; continue
        bindings, evidence = m11_bindings(state, state.members(mid))
        ports = M11Ports(state, evidence=state.common_evidence(*evidence, sidecar[mid].evidence_ref),
                         upstream=(SCOPE_VERSION, POOL_VERSION, ROLE_VERSION, state.m09_e1_refs[mid],
                                   *[b.m03_pinned_version_ref for b in bindings if b.m03_pinned_version_ref]))
        svc = M11StrongStockServiceImpl(m01_port=ports, history_port=ports, upstream_port=ports,
                                        handover_port=ports, seed_consumption=state.consumption(correlation_id))
        output = svc.run_mainline_pool_admission(C11.MainlinePoolAdmissionRequest(
            trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT, run_id=run_id, purpose=PURPOSE,
            target_mainline_id=mid, live_snapshot_version=SCOPE_VERSION,
            pool_snapshot_version=POOL_VERSION, role_snapshot_version=ROLE_VERSION,
            m09_e1_pinned_version_ref=state.m09_e1_refs[mid],
            target_path_ids=("PATH_GENE", "PATH_STRONG_TREND", "PATH_ZHONGJUN"),
            m03_stock_bindings=bindings,
            strong_v17_gate_status=C11.StrongV17GateStatus.CONTRACT_AUDIT_PENDING))
        item = _out(output)
        if output.artifact is not None:
            item["dispositions"] = dict(Counter(i.admission_disposition.value for i in output.artifact.admission_items))
            item["items"] = len(output.artifact.admission_items)
        result["m11_e1"][mid] = item
    pool_ids = [r["stock_id"] for r in state.records["ACTIVE_POOL_T_MINUS_1"]]
    bindings, evidence = m11_bindings(state, pool_ids)
    ports = M11Ports(state, evidence=state.common_evidence(*evidence),
                     upstream=(POOL_VERSION, ROLE_VERSION, FADE_VERSION,
                               *[b.m03_pinned_version_ref for b in bindings if b.m03_pinned_version_ref]))
    svc = M11StrongStockServiceImpl(m01_port=ports, history_port=ports, upstream_port=ports,
                                    handover_port=ports, seed_consumption=state.consumption(correlation_id))
    output = svc.run_pool_lifecycle_study(C11.PoolLifecycleStudyRequest(
        trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT, run_id=run_id, purpose=PURPOSE,
        pool_snapshot_version=POOL_VERSION, role_snapshot_version=ROLE_VERSION,
        formal_fade_snapshot_version=FADE_VERSION, m03_stock_bindings=bindings))
    result["m11_e3"] = _out(output)
    if output.artifact is not None:
        result["m11_e3"]["items"] = len(output.artifact.lifecycle_items)
        result["m11_e3"]["recommendations"] = dict(Counter(
            i.lifecycle_recommendation.value for i in output.artifact.lifecycle_items))
    result["saves"] = state.saves
    result["not_run"] = list(NOT_RUN)
    result["_state"] = state
    return result


def run_double(
        *, schema: str = ISOLATED_SCHEMA,
        connect_params=STAGE5B_RUNNER_CONNECT_PARAMS,
        formal_connect_params=FORMAL_INVARIANT_CONNECT_PARAMS,
) -> dict[str, Any]:
    """D8 same-process adjacent runs; M03 computed once, drift stops."""
    if schema != ISOLATED_SCHEMA:
        raise Stage5bBlocked("formal double run only in isolated schema")
    write_dbname = validate_seed_target(
        schema=schema, formal=True, connect_params=connect_params)
    formal_dbname = validate_formal_invariant_target(formal_connect_params)
    if write_dbname == formal_dbname:
        raise SeedBlocked(
            "isolated write target and formal invariant target must not match")
    package = build_seed_package(pgpassfile=DEFAULT_PGPASSFILE)
    violation = validate_seed_package_shape(
        package, require_approved_digest=True)
    if violation:
        raise Stage5bBlocked(violation)
    if CONFIRMED_DIGEST_REF is None:
        raise Stage5bBlocked("seed digest confirmation reference is absent")
    digests = {d: package[d].row["content_digest"] for d in SEED_DOMAIN_ORDER}
    if digests != dict(APPROVED_DIGESTS):
        raise Stage5bBlocked(f"seed digest mismatch, not refreshed: {digests}")
    ensure_isolated_seed_database(
        connect_params=connect_params, pgpassfile=DEFAULT_PGPASSFILE)
    service = M12Service(bootstrap_m12(schema=schema, shape=STAGE1_SHAPE,
                                       pgpassfile=DEFAULT_PGPASSFILE,
                                       **connect_params))
    loaded = load_seed_package(package, schema=schema, formal=True,
                               confirmed_digest_ref=CONFIRMED_DIGEST_REF,
                               connect_params=connect_params,
                               pgpassfile=DEFAULT_PGPASSFILE)
    precheck_state = Stage5bState(service=service)
    seed_precheck = obtain_seed(precheck_state, run_id="stage5b-20261207-precheck",
                                correlation_id="stage5b-20261207-precheck")
    m01 = stage5b_m01()
    before = database_state(
        schema, connect_params=connect_params,
        formal_connect_params=formal_connect_params)
    m03 = compute_stage5b_m03(m01, window_start=M03_WINDOW_START)
    first = run_once(service=service, m01=m01, run_id="stage5b-20261207-run-1",
                     correlation_id="stage5b-20261207-run-1", m03_computation=m03)
    middle = database_state(
        schema, connect_params=connect_params,
        formal_connect_params=formal_connect_params)
    second = run_once(service=service, m01=m01, run_id="stage5b-20261207-run-2",
                      correlation_id="stage5b-20261207-run-2", m03_computation=m03,
                      expected_source_hashes=first["source_hashes"],
                      expected_m02_digest=first["m02"]["content_digest"])
    after = database_state(
        schema, connect_params=connect_params,
        formal_connect_params=formal_connect_params)
    for r in (first, second):
        r.pop("_state", None)
    return {"seed_load_reused": loaded.reused, "seed_precheck": seed_precheck,
            "before": before, "first": first, "middle": middle, "second": second,
            "after": after,
            "second_zero_new_assets": middle["assets"] == after["assets"],
            "second_zero_new_snapshots": middle["counts"]["m12_formal_history_snapshots"] == after["counts"]["m12_formal_history_snapshots"],
            "audit_delta_second": after["counts"]["m12_audit_records"] - middle["counts"]["m12_audit_records"],
            "not_run": list(NOT_RUN)}


def verify_dump(path: str, *, expected_bytes: int | None = None,
                expected_sha256: str | None = None) -> dict[str, Any]:
    """Verify a manual dump only; never dump or restore automatically."""
    data = Path(path).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    pg_restore = os.environ.get("PG_RESTORE") or shutil.which("pg_restore") or next(
        (str(x) for x in Path("/usr/local/Cellar").glob("postgresql@*/**/bin/pg_restore")), "pg_restore")
    toc = subprocess.check_output([pg_restore, "--list", path], text=True)
    lines = [x for x in toc.splitlines() if ISOLATED_SCHEMA in x]
    return {"path": path, "bytes": len(data), "sha256": digest,
            "bytes_ok": expected_bytes is None or len(data) == expected_bytes,
            "sha256_ok": expected_sha256 is None or digest == expected_sha256,
            "toc_stage5b_lines": lines,
            "toc_has_assets": any("m12_assets" in x for x in lines),
            "toc_has_seed_audit": any("m12_rs05_stage5b_seed_audits" in x for x in lines),
            "toc_has_triggers": any("TRIGGER" in x for x in lines)}


def main() -> int:
    if os.environ.get("ALPHAPILOT_STAGE5B_FORMAL") != "1":
        print(json.dumps({"run": "NOT_RUN", "reason": "ALPHAPILOT_STAGE5B_FORMAL=1 required"}))
        return 2
    out = run_double()
    Path(os.environ.get("ALPHAPILOT_STAGE5B_OUTPUT", "/tmp/stage5b-double-run.json")).write_text(
        json.dumps(out, ensure_ascii=False, indent=2, default=str))
    print(json.dumps({"composition": out["after"]["composition"], "counts": out["after"]["counts"],
                      "identity": out["after"]["identity_digest"],
                      "second_zero_new_assets": out["second_zero_new_assets"],
                      "public": out["after"]["public"],
                      "stage1_5a": out["after"]["stage1_5a_identity"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
