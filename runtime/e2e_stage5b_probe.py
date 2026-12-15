"""Stage-5b integration probes on retained temporary PostgreSQL schemas.

Real formal payloads are read by pinned ref and re-saved only into
``e2e_stage5b_integration_test_<pid>_<ts>_<letter>`` schemas.  No doubles,
no public writes, no fabricated CMD/time/proof.
"""
from __future__ import annotations

import copy
from dataclasses import replace
from datetime import date, timedelta
import json
import os
import time
from typing import Any

from core.contracts.m11 import AdmissionDisposition, MainlinePoolAdmissionRequest
from core.contracts.m12 import (
    ArtifactSaveRequest, AssetCategory, AuthorityClass, OperationChannel,
    PinnedAssetReadRequest, WritePortKind)
from core.contracts.rs05_seed import Stage5bSeedProof
from engines.support_engine.m12_collaboration import M12Service, default_digest_verifiers
from engines.support_engine.rs05_stage5b_seed import (
    APPROVED_DIGESTS, AUTHORIZED_DOMAINS_BY_PRINCIPAL, ISOLATED_SCHEMA,
    PACKAGE_ID, REQUEST_CUTOFF_AT, SEED_DOMAIN_ORDER, SEED_SPECS, TARGET_DATE,
    audit_evidence_from_package_audit, compute_seed_digest, package_audit_record)
from engines.theme_engine.m11_strong_stock import (
    _seed_proof_ok, _seed_temporary_present, compute_content_digest)
from runtime.e2e_stage5a_m03 import STAGE5B_M03_SPEC, m03_context
from runtime.e2e_stage5b_adapters import (
    CUTOFF_AT, M11Ports, POOL_VERSION, ROLE_VERSION, SCOPE_VERSION,
    Stage5bState, m03_channel, obtain_seed, producer_context)
from runtime.e2e_stage5b_reconcile import ReconcileBlocked, validate_filtered_strong
from runtime.e2e_stage5b_seed import (
    M12_CONNECT_PARAMS, SeedBlocked, build_seed_package, load_seed_package)
from source_adapters.market.m12_postgres import DEFAULT_PGPASSFILE, STAGE1_SHAPE, bootstrap_m12


def _connect():
    import psycopg2
    os.environ.setdefault("PGPASSFILE", DEFAULT_PGPASSFILE)
    return psycopg2.connect(options="-c statement_timeout=60000 -c timezone=UTC", **M12_CONNECT_PARAMS)


def _counts(schema):
    c = _connect()
    try:
        with c.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            out = {}
            for t in ("m12_assets", "m12_formal_history_snapshots", "m12_rs05_stage5b_seed_audits"):
                cur.execute(f'SELECT count(*) FROM "{schema}"."{t}"'); out[t] = int(cur.fetchone()[0])
            return out
    finally:
        c.rollback(); c.close()


def _read(service, asset):
    r = service.read_pinned_asset(PinnedAssetReadRequest(
        context=producer_context("M11", run_id="stage5b-probe", correlation_id="stage5b-probe"),
        operation_channel=OperationChannel.READ_PINNED,
        pinned_version_ref=asset["pinned_version_ref"],
        expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
        expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        expected_producer_module=asset["producer_module"],
        expected_artifact_kind=asset["artifact_kind"]))
    if r.payload_view is None:
        raise AssertionError(f"formal pinned read failed {asset} {r.diagnostics}")
    return r


def _request(readback, payload=None, **changes):
    d = readback.descriptor; p = payload if payload is not None else readback.payload_view
    context = (m03_context(run_id="stage5b-probe", correlation_id="stage5b-probe", spec=STAGE5B_M03_SPEC)
               if d.producer_module == "M03" else
               producer_context(d.producer_module, run_id="stage5b-probe", correlation_id="stage5b-probe"))
    values = dict(
        context=context, operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW, asset_category=d.asset_category,
        authority_class=d.authority_class, producer_module=d.producer_module,
        artifact_kind=d.artifact_kind, natural_version_key=d.natural_version_key,
        subject_ref=d.subject_ref, target_scope_key=d.target_scope_key,
        trade_date=d.trade_date, cutoff_at=d.cutoff_at, read_semantics=d.read_semantics,
        contract_version=d.contract_version, rule_version=d.rule_version,
        digest_schema_version=d.digest_schema_version, content_digest=p.content_digest,
        artifact_status=d.artifact_status, digest_publish_eligibility=d.digest_publish_eligibility,
        payload_envelope=p, evidence_refs=d.evidence_refs,
        upstream_pinned_refs=d.upstream_pinned_refs, handover_edges=(),
        scope_version=d.scope_version,
        parameter_version=("M03-PARAM-v2" if False else None),
        limitations_and_open_disclosures=d.limitations_and_open_disclosures)
    # Descriptor does not carry parameter_version; M03 caller supplies it.
    values.update(changes)
    return ArtifactSaveRequest(**values)


def _receipt(r):
    return {"save_status": r.save_status.value, "pinned": r.pinned_version_ref,
            "reused": bool(r.idempotent_reused), "error_code": r.error_code,
            "diagnostics": [f"{d.code}:{d.message}" for d in r.diagnostics]}


def run_probe() -> dict[str, Any]:
    from runtime.e2e_stage5b import database_state
    from runtime.e2e_stage5a_m03 import PARAMETER_VERSION_V2
    base = f"e2e_stage5b_integration_test_{os.getpid()}_{int(time.time())}"
    schemas = {x: f"{base}_{x}" for x in ("a", "b")}
    services = {x: M12Service(bootstrap_m12(schema=s, shape=STAGE1_SHAPE,
                                            pgpassfile=DEFAULT_PGPASSFILE, **M12_CONNECT_PARAMS))
                for x, s in schemas.items()}
    formal = M12Service(bootstrap_m12(schema=ISOLATED_SCHEMA, shape=STAGE1_SHAPE,
                                      pgpassfile=DEFAULT_PGPASSFILE, **M12_CONNECT_PARAMS))
    out: dict[str, Any] = {"schemas": schemas, "schemas_retained": True}
    # N28, item by item, real package copies; every load blocked, zero rows.
    package = build_seed_package(pgpassfile=DEFAULT_PGPASSFILE)
    audit = package_audit_record(package, confirmed_digest_ref=None)
    audit["source_sha256"][0]["sha256"] = "0" * 64
    out["N28"] = {"source_sha_replaced": audit_evidence_from_package_audit(
        audit, "LIVE_SCOPE", require_confirmed_ref=False)[1]}
    for name, domain, key, value in (
            ("ledger_778", "ACTIVE_POOL_T_MINUS_1", "pool_ledger_lines", 778),
            ("by_id_in_domain", "PRIOR_ROLE_T_MINUS_1", "identity_facts_by_id", {}),
            ("leader_evidence_in_domain", "PRIOR_ROLE_T_MINUS_1", "leader_evidence", {}),
            ("rs_in_domain", "LIVE_SCOPE", "rs_facts", {})):
        changed = copy.deepcopy(package)
        changed[domain].audit_evidence[key] = value
        changed[domain].row["content_digest"] = compute_seed_digest(
            changed[domain].row, changed[domain].audit_evidence)
        try:
            load_seed_package(changed, schema=schemas["b"], formal=False,
                              pgpassfile=DEFAULT_PGPASSFILE)
            raise AssertionError(f"N28 {name} not blocked")
        except SeedBlocked as exc:
            out["N28"][name] = str(exc)
    out["N28"]["counts_after"] = _counts(schemas["b"])
    # N29
    out["N29"] = {}
    for name, rows in (
            ("unfiltered", [{"stock_code": "000001", "per_mainline": {"ml_9013944_recap": {}},
                             "reconcile_lines": ["ml_9013944_recap"],
                             "primary_mainline": "ml_9013944_recap",
                             "original_primary_mainline": "ml_9013944_recap"}]),
            ("primary_rechosen", [{"stock_code": "000001", "per_mainline": {},
                                   "reconcile_lines": ["ml_9014636_202605"],
                                   "primary_mainline": "ml_9014636_202605",
                                   "original_primary_mainline": "ml_9013944_recap"}])):
        try:
            validate_filtered_strong(rows); raise AssertionError(name)
        except ReconcileBlocked as exc:
            out["N29"][name] = str(exc)
    assets = database_state()["assets"]
    def find(module, kind):
        return next(a for a in assets if a["producer_module"] == module and a["artifact_kind"] == kind)
    e1_assets = [a for a in assets if a["producer_module"] == "M11"
                 and a["artifact_kind"] == "E1_MAINLINE_POOL_ADMISSION"]
    e1 = _read(formal, e1_assets[0]) if e1_assets else None
    e3 = _read(formal, find("M11", "E3_POOL_LIFECYCLE_STUDY"))
    m03_asset = next(a for a in assets if a["producer_module"] == "M03")
    m03 = _read(formal, m03_asset)
    temp = services["a"]
    # Positive real save/readback/double-save in temporary schema.
    first = temp.save_artifact(_request(e3)); second = temp.save_artifact(_request(e3))
    readback = _read(temp, {"producer_module": "M11", "artifact_kind": "E3_POOL_LIFECYCLE_STUDY",
                            "pinned_version_ref": first.pinned_version_ref})
    out["positive_temp"] = {"first": _receipt(first), "second": _receipt(second),
                            "readback_digest": readback.payload_view.content_digest,
                            "counts": _counts(schemas["a"])}
    # N32 wrong/unregistered kinds.  None is passed through the real guard.
    out["N32"] = {}
    for name, req in (
            *( (("e1_as_e2", _request(e1, artifact_kind="INDEPENDENT_TWO_BOARD_OBSERVATION")),) if e1 else () ),
            ("e3_as_e2", _request(e3, artifact_kind="INDEPENDENT_TWO_BOARD_OBSERVATION")),
            ("kind_none", _request(e3, artifact_kind=None)),
            ("unregistered", _request(e3, artifact_kind="E2_CROSS_COMPARISON"))):
        out["N32"][name] = _receipt(temp.save_artifact(req))
    routes = default_digest_verifiers().registered_routes()
    out["N32"]["routes"] = [list(r) for r in routes if r[0] in ("M09", "M10", "M11")]
    out["N32"]["counts_after"] = _counts(schemas["a"])
    # N33 M03 closed sample / cutoff / channel / fake saved.
    p = m03.payload_view
    out["N33"] = {
        "date_20261208": _receipt(temp.save_artifact(_request(
            m03, replace(p, analysis_date=date(2026, 12, 8)),
            trade_date=date(2026, 12, 8), parameter_version=PARAMETER_VERSION_V2))),
        "wrong_cutoff": _receipt(temp.save_artifact(_request(
            m03, replace(p, cutoff_at=p.cutoff_at + timedelta(seconds=1)),
            cutoff_at=p.cutoff_at + timedelta(seconds=1), parameter_version=PARAMETER_VERSION_V2)))}
    state = Stage5bState(service=formal)
    out["N33"]["non_sse_channel"] = list(m03_channel(state, "000001.SZ"))
    missing = M11Ports(state).read_pinned_m03_stock_result(
        pinned_version_ref="m12:fake-saved", stock_id="000001.SZ", purpose="probe")
    out["N33"]["fake_saved"] = {"status": missing.read_status.value,
                                "codes": [d.code for d in missing.diagnostics]}
    # N34 pending positive disposition, digest honestly recomputed.
    if e1 is None:
        out["N34"] = {"status": "BLOCKED_NO_FORMAL_M11_E1_ASSET",
                      "reason": "M10 BLOCKED -> M09 E1 BLOCKED/unreadable; no E1 payload to tamper, none fabricated"}
    else:
        p1 = e1.payload_view
        items = (replace(p1.admission_items[0],
                         admission_disposition=AdmissionDisposition.ADMISSION_PROPOSED),
                 *p1.admission_items[1:])
        changed = replace(p1, admission_items=items)
        changed = replace(changed, content_digest=compute_content_digest(changed))
        out["N34"] = _receipt(temp.save_artifact(_request(e1, changed)))
    # N35 same key different digest; old digest with new payload.
    p3 = e3.payload_view
    altered = replace(p3, open_rule_disclosures=(*p3.open_rule_disclosures, "PROBE_ALTERED"))
    altered_digest = replace(altered, content_digest=compute_content_digest(altered))
    out["N35"] = {"same_key_different_digest": _receipt(temp.save_artifact(_request(e3, altered_digest))),
                  "old_digest_new_payload": _receipt(temp.save_artifact(_request(e3, altered))),
                  "counts_after": _counts(schemas["a"]),
                  "old_digest": _read(temp, {"producer_module": "M11",
                                              "artifact_kind": "E3_POOL_LIFECYCLE_STUDY",
                                              "pinned_version_ref": first.pinned_version_ref}).payload_view.content_digest}
    # N36 genuine proof replay.
    proved = Stage5bState(service=formal)
    obtain_seed(proved, run_id="stage5b-probe", correlation_id="stage5b-probe")
    proof = proved.proofs["M11"]
    self_made = Stage5bSeedProof(
        proof_id="self-made", package_id=PACKAGE_ID, schema=ISOLATED_SCHEMA,
        principal_id="M11", correlation_id="stage5b-probe", target_trade_date=TARGET_DATE,
        request_cutoff_at=REQUEST_CUTOFF_AT,
        snapshot_identities=tuple((d, SEED_SPECS[d].version, APPROVED_DIGESTS[d]) for d in SEED_DOMAIN_ORDER),
        authorized_domains=AUTHORIZED_DOMAINS_BY_PRINCIPAL["M11"], projection_ids=(),
        issued_by_read_port_id=formal.read_port_id)
    out["N36"] = {
        "same_context": formal.verify_stage5b_seed_proof(proof, principal_id="M11", correlation_id="stage5b-probe", target_trade_date=TARGET_DATE),
        "cross_principal": formal.verify_stage5b_seed_proof(proof, principal_id="M09", correlation_id="stage5b-probe", target_trade_date=TARGET_DATE),
        "cross_correlation": formal.verify_stage5b_seed_proof(proof, principal_id="M11", correlation_id="other", target_trade_date=TARGET_DATE),
        "cross_date": formal.verify_stage5b_seed_proof(proof, principal_id="M11", correlation_id="stage5b-probe", target_trade_date=date(2026, 12, 8)),
        "cross_schema_service": temp.verify_stage5b_seed_proof(proof, principal_id="M11", correlation_id="stage5b-probe", target_trade_date=TARGET_DATE),
        "self_made": formal.verify_stage5b_seed_proof(self_made, principal_id="M11", correlation_id="stage5b-probe", target_trade_date=TARGET_DATE)}
    # N36 engine level: the same genuine proof through the M11
    # consumption gate.  Expected correlation comes from the caller,
    # never from the proof; another current correlation fails closed
    # and the temporary-line exception stays unavailable.
    engine_request = MainlinePoolAdmissionRequest(
        trade_date=TARGET_DATE, cutoff_at=CUTOFF_AT, run_id="stage5b-probe",
        purpose="stage5b-probe", target_mainline_id="ml_9013933_202605",
        live_snapshot_version=SCOPE_VERSION, pool_snapshot_version=POOL_VERSION,
        role_snapshot_version=ROLE_VERSION,
        m09_e1_pinned_version_ref="m12:probe-not-read",
        target_path_ids=("PATH_GENE",))
    matched = proved.consumption("stage5b-probe")
    replayed = proved.consumption("stage5b-other-run")
    blank_refused = False
    try:
        proved.consumption("  ")
    except ValueError:
        blank_refused = True
    out["N36_engine"] = {
        "matched_proof_ok": _seed_proof_ok(matched, engine_request),
        "matched_temporary_present": _seed_temporary_present(matched, engine_request),
        "cross_correlation_proof_ok": _seed_proof_ok(replayed, engine_request),
        "cross_correlation_temporary_present": _seed_temporary_present(replayed, engine_request),
        "blank_expected_refused": blank_refused}
    # D9 table gate, read-only.
    c = _connect()
    try:
        with c.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SELECT table_schema FROM information_schema.tables WHERE table_name=%s ORDER BY 1",
                        ("m12_rs05_stage5b_seed_audits",))
            out["D9_audit_table_schemas"] = [r[0] for r in cur.fetchall()]
    finally:
        c.rollback(); c.close()
    out["invariants"] = {k: database_state()[k] for k in ("public", "stage1_5a_assets", "stage1_5a_identity")}
    out["ok"] = bool(
        out["N28"]["counts_after"]["m12_formal_history_snapshots"] == 0
        and out["positive_temp"]["first"]["save_status"] == "SAVED"
        and out["positive_temp"]["second"]["reused"]
        and all(v["save_status"] != "SAVED" for k, v in out["N32"].items() if isinstance(v, dict) and "save_status" in v)
        and out["N34"].get("save_status") != "SAVED"
        and out["N36"]["same_context"] is True
        and not any(v for k, v in out["N36"].items() if k != "same_context")
        and out["N36_engine"] == {
            "matched_proof_ok": True, "matched_temporary_present": True,
            "cross_correlation_proof_ok": False,
            "cross_correlation_temporary_present": False,
            "blank_expected_refused": True}
        and "public" not in out["D9_audit_table_schemas"]
        and "e2e_20261203_internal" not in out["D9_audit_table_schemas"])
    return out


def main() -> int:
    if os.environ.get("ALPHAPILOT_STAGE5B_PROBE") != "1":
        print(json.dumps({"probe": "NOT_RUN", "reason": "ALPHAPILOT_STAGE5B_PROBE=1 required"})); return 2
    out = run_probe()
    text = json.dumps(out, ensure_ascii=False, indent=2, default=str)
    if os.environ.get("ALPHAPILOT_STAGE5B_PROBE_OUTPUT"):
        open(os.environ["ALPHAPILOT_STAGE5B_PROBE_OUTPUT"], "w").write(text)
    print(text)
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
