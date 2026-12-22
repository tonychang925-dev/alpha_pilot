"""CMD slice-4 probe: acceptance binding (segment 1).

Deploys the slices 1-3 isolated CMD stack (identity trust root,
domain ledgers, permission matrix) into an isolated database on
the 5434 drill cluster (delivery database
``alphapilot_cmd_iso_slice4``; the integration test passes a fresh
HEAD-bound database through the same code path), then runs the
slice-4 segment-1 live evidence steps for the controlled-entry
service layer (``cmd_controlled_entry_postgres``):

  PERM-38b body (SS8.2 item 4): an executor reporting its own
  attempt's failure lands the EXECUTION_FAILURE record through the
  controlled interface; a draft builder reporting the executor's
  attempt is BLOCKED and the rejection lands as an
  ADMISSION_REJECTION bound to the measured caller; a revoked
  (unauthenticated) caller is BLOCKED and lands with an all-NULL
  principal triple.

  ENV-18 landing (SS9.11 G03): the M12 consumer reader presenting
  a mechanically derived FORMAL environment binding against an
  ISOLATED-bound persisted section row is intercepted by the read
  gate's environment first criterion (ST5, payload withheld);
  presenting the ISOLATED binding passes the gate and returns the
  row through the reader's own session.

Every step runs against the real database with real login roles --
no doubles anywhere in the chain.  Formal verdicts stay NOT_RUN;
this probe is isolated live evidence only.
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from source_adapters.market import cmd_controlled_entry_postgres as entry  # noqa: E402
from source_adapters.market import cmd_domain_postgres as domain  # noqa: E402
from source_adapters.market import cmd_identity_postgres as identity  # noqa: E402
from source_adapters.market import cmd_matrix_postgres as matrix  # noqa: E402

EXPECTED_PROBE_STEPS = 9

DELIVERY_DB = "alphapilot_cmd_iso_slice4"
DELIVERY_RUN_SCOPE = "cmd-slice4-delivery-20261222"

CE = "cmd_executor_01"
CDB = "cmd_draft_builder_01"
M12 = "m12_consumer_reader_01"
REGISTRAR_PID = next(pid for kind, _, pid in identity.PRINCIPALS
                     if kind == identity.REGISTRAR_KIND)


def _admin(dbname: str):
    return identity.admin_connection(dbname)


def _admin_faa(dbname: str, failed_audit_id: str):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT failure_class, failure_code, principal_id, "
                "principal_kind, attempt_id, attempt_kind FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE failed_audit_id = %s", (failed_audit_id,))
            return cur.fetchone()
    finally:
        conn.close()


def run_probe(dbname: str = DELIVERY_DB,
              run_scope: str = DELIVERY_RUN_SCOPE) -> dict:
    steps: list = []

    def step(name: str, ok: bool, detail: str) -> None:
        steps.append({"step": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise AssertionError(f"probe step failed: {name}: {detail}")

    now = datetime.now(timezone.utc)

    # -- deploy + binding ------------------------------------------------
    identity.deploy(dbname)
    admin = _admin(dbname)
    try:
        binding = identity.derive_binding(admin, run_scope=run_scope)
    finally:
        admin.close()
    env = binding.binding_digest
    seed = identity.bootstrap_registrar(dbname, binding, now)

    # -- register the full chain through the registrar's own session -----
    session = identity.RegistrarSession(dbname)
    try:
        for kind, _group, principal_id in identity.PRINCIPALS:
            if principal_id == REGISTRAR_PID:
                continue
            if session.read(principal_id) is None:
                session.register(binding, kind, principal_id, now)
        if session.read(identity.FIXTURE_PRINCIPAL_ID) is None:
            session.register(binding, identity.FIXTURE_KIND,
                             identity.FIXTURE_PRINCIPAL_ID, now)
        total = session.count_registrations()
    finally:
        session.close()
    step("s4_chain_registered",
         total == len(identity.PRINCIPALS) + 1,
         f"registrations={total}/{len(identity.PRINCIPALS) + 1} "
         f"({len(identity.PRINCIPALS)} principals + 1 revocation "
         f"fixture), registrar seed {seed.principal_id} digest "
         f"verified, binding derived from run_scope {run_scope!r}")

    # -- domain ledgers + fixtures ---------------------------------------
    deployed_domain = domain.deploy_domain(dbname)
    fx = domain.DomainFixtures(dbname, binding)
    fx.build()
    fx.build_drafts_and_approvals()
    step("s4_domain_deployed",
         deployed_domain["tables"] == 13,
         f"domain tables={deployed_domain['tables']}/13; fixture "
         f"drafts and approvals built")
    fx._insert_attempt("att-s4-0001", "cmd-iso-0001",
                       fx.ids["draft_single_digest"])
    fx._insert_attempt("att-s4-0002", "cmd-iso-0001",
                       fx.ids["draft_single_digest"])

    # -- permission matrix + snapshot fixtures ---------------------------
    deployed_matrix = matrix.deploy_matrix(dbname)
    mfx = matrix.MatrixFixtures(dbname, binding)
    mfx.build()
    mfx.build_command_pair()
    mfx.build_snapshots_and_events()
    step("s4_matrix_deployed",
         deployed_matrix["tables"] == 33,
         f"matrix tables={deployed_matrix['tables']}/33; snapshot "
         f"fixtures built (formal_history_snapshot rows present)")

    # -- PERM-38b: self report lands --------------------------------------
    res_self = entry.report_execution_failure(
        dbname, caller_pid=CE, attempt_id="att-s4-0001",
        failure_code="DETERMINISTIC_REJECTION",
        failure_detail_ref="detail:s4:self-report",
        request_ref="req:s4:self-report-0001", binding_digest=env)
    row = _admin_faa(dbname, res_self.failed_audit_id)
    step("perm_38b_self_report_lands",
         res_self.status == "LANDED" and row is not None
         and row[0] == "EXECUTION_FAILURE"
         and row[1] == "DETERMINISTIC_REJECTION"
         and row[2] == CE and row[4] == "att-s4-0001",
         f"SS8.2 item 4 general case: executor {CE} reporting its "
         f"own attempt att-s4-0001 landed EXECUTION_FAILURE row "
         f"{res_self.failed_audit_id} through the failure "
         f"auditor's session (readback {row})")

    # -- PERM-38b: forged report blocked ----------------------------------
    res_forged = entry.report_execution_failure(
        dbname, caller_pid=CDB, attempt_id="att-s4-0002",
        failure_code="DETERMINISTIC_REJECTION",
        failure_detail_ref="detail:s4:forged-report",
        request_ref="req:s4:forged-report-0001", binding_digest=env)
    row = _admin_faa(dbname, res_forged.failed_audit_id)
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE attempt_id = 'att-s4-0002' "
                "AND failure_class = 'EXECUTION_FAILURE'")
            forged_exec_rows = int(cur.fetchone()[0])
    finally:
        conn.close()
    step("perm_38b_forged_report_blocked",
         res_forged.status == "BLOCKED"
         and res_forged.failure_code == entry.CALLER_MISMATCH_CODE
         and row is not None and row[0] == "ADMISSION_REJECTION"
         and row[1] == entry.CALLER_MISMATCH_CODE
         and row[2] == CDB and row[4] == "att-s4-0002"
         and forged_exec_rows == 0,
         f"SS8.2 item 4 hard gate / PERM-38b: draft builder {CDB} "
         f"reporting executor {CE}'s attempt att-s4-0002 was "
         f"BLOCKED; the rejection landed as ADMISSION_REJECTION "
         f"{res_forged.failed_audit_id} with the measured caller "
         f"as principal (readback {row}); zero EXECUTION_FAILURE "
         f"rows exist for the target attempt "
         f"({forged_exec_rows}) -- no failure was forged")

    # -- PERM-38b: unauthenticated caller blocked --------------------------
    session = identity.RegistrarSession(dbname)
    try:
        target = session.read(identity.FIXTURE_PRINCIPAL_ID)
        if target is not None:
            existing = session.read(identity.FIXTURE_PRINCIPAL_ID)
            conn = _admin(dbname)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT count(*) FROM "
                        "cmd_core.identity_revocation_event "
                        "WHERE identity_registration_ref = %s",
                        (existing.identity_registration_id,))
                    already = int(cur.fetchone()[0])
            finally:
                conn.close()
            if already == 0:
                session.revoke(binding, target, now,
                               "reason:s4:unauthenticated-fixture")
    finally:
        session.close()
    res_unauth = entry.report_execution_failure(
        dbname, caller_pid=identity.FIXTURE_PRINCIPAL_ID,
        attempt_id="att-s4-0001",
        failure_code="DETERMINISTIC_REJECTION",
        failure_detail_ref="detail:s4:unauthenticated-report",
        request_ref="req:s4:unauthenticated-0001",
        binding_digest=env)
    row = _admin_faa(dbname, res_unauth.failed_audit_id)
    step("perm_38b_unauthenticated_blocked",
         res_unauth.status == "BLOCKED"
         and res_unauth.failure_code == entry.UNAUTHENTICATED_CODE
         and row is not None and row[0] == "ADMISSION_REJECTION"
         and row[2] is None and row[3] is None
         and row[4] is None and row[5] == "NONE",
         f"SS8.2: the revoked fixture principal's report was "
         f"BLOCKED before attempt resolution; the rejection "
         f"landed as ADMISSION_REJECTION "
         f"{res_unauth.failed_audit_id} with attempt_kind NONE "
         f"and an all-NULL principal triple (readback {row}) -- "
         f"no principal was forged")

    # -- ENV-18: read gate environment first criterion ---------------------
    conn = identity.role_connection(dbname, M12)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT snapshot_domain, snapshot_version, "
                "trade_date FROM cmd_core.formal_history_snapshot "
                "ORDER BY snapshot_domain, snapshot_version, "
                "trade_date LIMIT 1")
            target_row = cur.fetchone()
    finally:
        conn.close()
    if target_row is None:
        raise AssertionError(
            "env-18: no formal_history_snapshot row visible to "
            "the M12 consumer session")
    dom, ver, tdate = target_row
    gate_formal = entry.read_section_via_gate(
        dbname, reader_pid=M12, env_kind="FORMAL",
        snapshot_domain=dom, snapshot_version=ver, trade_date=tdate)
    step("env_18_formal_binding_st5",
         gate_formal.status == "ST5" and gate_formal.row is None
         and gate_formal.row_binding_digest == env
         and gate_formal.presented_binding_digest != env,
         f"SS9.11 G03 / ENV-18: M12 reader presenting the "
         f"mechanically derived FORMAL binding "
         f"({gate_formal.presented_binding_digest[:12]}...) "
         f"against the ISOLATED-bound section row ({dom}, {ver}, "
         f"{tdate}) was intercepted by the environment first "
         f"criterion: ST5, payload withheld")
    gate_iso = entry.read_section_via_gate(
        dbname, reader_pid=M12, env_kind="ISOLATED",
        snapshot_domain=dom, snapshot_version=ver, trade_date=tdate,
        run_scope=run_scope)
    step("env_18_isolated_binding_passes",
         gate_iso.status == "OK" and gate_iso.row is not None
         and gate_iso.presented_binding_digest == env
         and gate_iso.row["snapshot_domain"] == dom,
         f"SS9.11 G03 positive control: the same reader "
         f"presenting the ISOLATED binding passed the gate and "
         f"read the row through its own session "
         f"({gate_iso.row})")

    # -- public terminal check ---------------------------------------------
    counts = identity.public_counts()
    step("public_terminal_zero",
         all(v == 0 for v in counts.values()),
         f"alphapilot_m12 public terminal check, all zero: "
         f"{counts}")

    return {"ok": True, "steps": steps, "registrations": total,
            "public": counts}


if __name__ == "__main__":
    result = run_probe()
    for s in result["steps"]:
        print(f"{'PASS' if s['ok'] else 'FAIL'} {s['step']}: "
              f"{s['detail']}")
    print(f"registrations={result['registrations']} "
          f"public={result['public']}")
