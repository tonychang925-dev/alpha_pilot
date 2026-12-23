"""CMD slice-4 probe: acceptance binding (segments 1-2).

Deploys the slices 1-3 isolated CMD stack (identity trust root,
domain ledgers, permission matrix) into an isolated database on
the 5434 drill cluster (delivery database
``alphapilot_cmd_iso_slice4``; the integration test passes a fresh
HEAD-bound database through the same code path), then runs the
slice-4 live evidence steps for the controlled-entry service layer
(``cmd_controlled_entry_postgres``):

Segment 1:
  PERM-38b body (SS8.2 item 4) & SS8.2 item 3 failure-terminal
  pairing (method A); ENV-18 landing (SS9.11 G03).

Segment 2:
  CMD-A10 body (SS5.6, SS4.4.2, S3-REG-23): controlled explicit
  version-registry query interface ``list_snapshot_versions`` --
  unallocated CMD_VERSION_READER BLOCKED with ADMISSION_REJECTION
  and zero existence leakage across populated vs empty domains;
  partial-allocation / non-reader / unauthenticated callers
  BLOCKED; allocated reader returns explicit version list;
  non-formal domain / bad basis / implicit token refused.

  CMD-A13 acceptance row body (SS3.10, SS3.3.1, SS3.9.1, SS3.9.3,
  SS5.5, S3-REG-24): controlled pre-execution withdrawal interface
  ``withdraw_before_execution`` -- withdrawing an APPLIED command
  returns BLOCKED with zero decision/queue writes and an
  ADMISSION_REJECTION row; legal OWNER_APPROVED withdrawal commits
  OwnerDecisionEvent + QueueVersionEvent(WITHDRAWN) atomically with
  zero failure-audit rows; already-WITHDRAWN / COMMIT_UNKNOWN /
  terminal-BLOCKED / partial-commit consistency violation /
  non-owner / unauthenticated attempts are all BLOCKED; bare
  APPLYING with zero committed objects is withdrawable; real
  cross-session concurrency proves SS5.5 advisory lock
  serialization.

Every step runs against the real database with real login roles --
no doubles anywhere in the chain.  Formal verdicts stay NOT_RUN;
this probe is isolated live evidence only.
"""

from __future__ import annotations

import hashlib
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from psycopg2.extras import Json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.contracts.cmd import digest_of, environment_lock_key  # noqa: E402
from source_adapters.market import cmd_controlled_entry_postgres as entry  # noqa: E402
from source_adapters.market import cmd_domain_postgres as domain  # noqa: E402
from source_adapters.market import cmd_identity_postgres as identity  # noqa: E402
from source_adapters.market import cmd_matrix_postgres as matrix  # noqa: E402

EXPECTED_PROBE_STEPS = 25

DELIVERY_DB = "alphapilot_cmd_iso_slice4"
DELIVERY_RUN_SCOPE = "cmd-slice4-delivery-20261222"

CE = "cmd_executor_01"
CDB = "cmd_draft_builder_01"
M12 = "m12_consumer_reader_01"
CVR = "cmd_version_reader_01"
OA = "owner_approver_01"
AI_OP = "ai_op_01"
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
                "principal_kind, attempt_id, attempt_kind, "
                "failure_outcome, rollback_confirmed FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE failed_audit_id = %s", (failed_audit_id,))
            return cur.fetchone()
    finally:
        conn.close()


def _admin_care_terminal(dbname: str, attempt_id: str):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT attempt_result_event_id, result_status, "
                "attempt_termination_kind, failure_audit_ref, "
                "recorded_by_principal_id FROM "
                "cmd_core.command_attempt_result_event_ledger "
                "WHERE attempt_id = %s AND result_status IN "
                "('SUCCEEDED', 'BLOCKED', 'FAILED')", (attempt_id,))
            return cur.fetchone()
    finally:
        conn.close()


def _admin_blocked_terminals(dbname: str, queue_version_id: str):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT event_id, linked_record_ref FROM "
                "cmd_core.queue_version_event_ledger "
                "WHERE queue_version_id = %s AND event_kind = "
                "'COMMAND_BLOCKED_TERMINAL'", (queue_version_id,))
            return cur.fetchall()
    finally:
        conn.close()


def _admin_faa_count_by_request(dbname: str, request_ref: str):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE request_ref = %s", (request_ref,))
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def _admin_faa_command_id(dbname: str, failed_audit_id: str):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT command_id FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE failed_audit_id = %s", (failed_audit_id,))
            row = cur.fetchone()
            return row[0] if row else None
    finally:
        conn.close()


def _admin_ode_rows(dbname: str, command_id: str):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT decision_event_id, approval_ref, command_id, "
                "command_digest, decision_kind, owner_principal_id, "
                "owner_principal_kind, owner_verified_identity_ref, "
                "environment_binding_digest, reason_ref, decided_at, "
                "decision_digest "
                "FROM cmd_core.owner_decision_event_ledger "
                "WHERE command_id = %s "
                "AND decision_kind = 'WITHDRAW_BEFORE_EXECUTION'",
                (command_id,))
            return cur.fetchall()
    finally:
        conn.close()


def _admin_qve_rows(dbname: str, queue_version_id: str,
                    event_kind: str = None):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            if event_kind is None:
                cur.execute(
                    "SELECT event_id, event_kind, linked_record_kind, "
                    "linked_record_ref "
                    "FROM cmd_core.queue_version_event_ledger "
                    "WHERE queue_version_id = %s "
                    "ORDER BY occurred_at ASC, event_id ASC",
                    (queue_version_id,))
            else:
                cur.execute(
                    "SELECT event_id, event_kind, linked_record_kind, "
                    "linked_record_ref "
                    "FROM cmd_core.queue_version_event_ledger "
                    "WHERE queue_version_id = %s AND event_kind = %s "
                    "ORDER BY occurred_at ASC, event_id ASC",
                    (queue_version_id, event_kind))
            return cur.fetchall()
    finally:
        conn.close()


def _admin_svr_count(dbname: str, snapshot_domain: str) -> int:
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.snapshot_version_registry "
                "WHERE snapshot_domain = %s", (snapshot_domain,))
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def _seed_a13_chain(dbname: str, fx, mfx, env: str,
                    now: datetime) -> dict:
    """Build dedicated CMD-A13 isolated fixtures through real login
    roles (idempotent across dual-process runs):
      - cmd-s4-a13-applied: complete APPLIED chain (draft -> approval ->
        queue COMMAND_APPLIED -> attempt SUCCEEDED -> command_ledger +
        command_audit_ledger + domain_event_ledger + publication_set +
        applied_command_receipt)
      - cmd-s4-a13-approved: clean OWNER_APPROVED unexecuted chain
      - cmd-s4-a13-commit-unk: OWNER_APPROVED with unclosed COMMIT_UNKNOWN
      - cmd-s4-a13-partial: OWNER_APPROVED with domain_event_ledger row
        only (zero receipt, zero command_ledger -- partial commit)
      - cmd-s4-a13-applying: OWNER_APPROVED with bare APPLYING attempt
        (zero result events, zero committed objects)
    """
    sys_digest = domain._fixture_digest("proposal:sys-iso-0001:v1")
    ar_digest = fx.ids["ar_review"]["review_digest"]
    base_t = now - timedelta(seconds=600)

    def _register_qv(qv_id: str, gen: int):
        fx._insert_if_absent(
            fx.CDB, "queue_version_registration", "queue_version_id",
            qv_id,
            """
            INSERT INTO cmd_core.queue_version_registration (
                queue_version_id, theme_id, environment_binding_digest,
                proposal_ref, proposal_version, proposal_digest,
                queue_generation, subject_key_digest,
                prior_queue_version_id, requeue_reason, registered_at)
            VALUES (%s, NULL, %s, 'pr-iso-sys-0001', 1, %s, %s, %s,
                    NULL, NULL, %s)
            """,
            (qv_id, env, sys_digest, gen,
             domain._fixture_digest(f"subj:{qv_id}"), base_t))

    def _build_approved_base(cmd_id: str, qv_id: str, oa_id: str,
                             gen: int) -> str:
        _register_qv(qv_id, gen)
        draft_digest = fx._insert_draft(
            cmd_id, "ANNOTATE_MAINLINE", "pr-iso-sys-0001", sys_digest,
            qv_id, review_ref="ar-iso-0001")
        fx._insert_approval(
            oa_id, cmd_id, draft_digest,
            review_ref="ar-iso-0001", review_digest=ar_digest)
        fx.insert_qve(fx.CDB, f"qve-{cmd_id}-1", qv_id,
                      "ENQUEUED_PENDING", base_t + timedelta(seconds=10))
        fx.insert_qve(fx.AR, f"qve-{cmd_id}-2", qv_id,
                      "ANALYST_CONFIRMED", base_t + timedelta(seconds=20),
                      "ANALYST_REVIEW", "ar-iso-0001")
        fx.insert_qve(fx.OA, f"qve-{cmd_id}-3", qv_id,
                      "OWNER_APPROVED", base_t + timedelta(seconds=30),
                      "OWNER_APPROVAL", oa_id)
        return draft_digest

    def _insert_executor_care(event_id: str, attempt_id: str,
                              command_id: str, result_status: str,
                              term_kind, receipt_ref):
        e_pid, e_kind, e_ref = fx._triple(fx.CE)
        finished_at = base_t + timedelta(seconds=50)
        idem = f"idem:{attempt_id}"
        fields = {
            "attempt_id": attempt_id,
            "attempt_result_event_id": event_id,
            "attempt_termination_kind": term_kind,
            "command_group_id": None,
            "command_id": command_id,
            "execution_idempotency_key": idem,
            "executor_principal_id": e_pid,
            "executor_principal_kind": e_kind,
            "executor_verified_identity_ref": e_ref,
            "failure_audit_ref": None,
            "finished_at": finished_at,
            "group_attempt_id": None,
            "receipt_ref": receipt_ref,
            "recorded_by_principal_id": e_pid,
            "recorded_by_principal_kind": e_kind,
            "recorded_by_verified_identity_ref": e_ref,
            "result_status": result_status,
        }
        result_digest = digest_of("CommandAttemptResultEvent", fields)
        fx._insert_if_absent(
            fx.CE, "command_attempt_result_event_ledger",
            "attempt_result_event_id", event_id,
            """
            INSERT INTO cmd_core.command_attempt_result_event_ledger (
                attempt_result_event_id, attempt_id, group_attempt_id,
                command_group_id, command_id,
                execution_idempotency_key, result_status,
                attempt_termination_kind, failure_audit_ref,
                receipt_ref, executor_principal_id,
                executor_principal_kind,
                executor_verified_identity_ref,
                recorded_by_principal_id, recorded_by_principal_kind,
                recorded_by_verified_identity_ref,
                environment_binding_digest, finished_at,
                result_digest)
            VALUES (%s, %s, NULL, NULL, %s, %s, %s, %s, NULL, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (event_id, attempt_id, command_id, idem, result_status,
             term_kind, receipt_ref, e_pid, e_kind, e_ref,
             e_pid, e_kind, e_ref, env, finished_at, result_digest))

    digests = {}
    # 1. Complete APPLIED chain (CMD-A13 core target)
    d_app = _build_approved_base(
        "cmd-s4-a13-applied", "qv-s4-a13-applied",
        "oa-s4-a13-applied", 101)
    digests["applied"] = d_app
    fx._insert_attempt("att-s4-a13-applied", "cmd-s4-a13-applied", d_app)
    cmd_row = mfx._command_row(
        "cmd-s4-a13-applied", "s4:idem:a13-applied")
    cmd_row["command_kind"] = "ANNOTATE_MAINLINE"
    cmd_row["target_domain"] = "FORMAL_ANNOTATION"
    cmd_row["approval_ref"] = "oa-s4-a13-applied"
    cmd_row["execution_idempotency_key"] = "idem:att-s4-a13-applied"
    mfx._put(mfx.CE, "command_ledger", "command_id", cmd_row)
    audit_row = dict(mfx.rows["command_audit_ledger"])
    audit_row["audit_id"] = "ca-s4-a13-applied"
    audit_row["command_id"] = "cmd-s4-a13-applied"
    audit_row["command_digest"] = d_app
    audit_row["approval_ref"] = "oa-s4-a13-applied"
    audit_row["publication_set_ref"] = "ps-s4-a13-applied"
    audit_row["audit_digest"] = hashlib.sha256(
        b"s4:ca:a13-applied").hexdigest()
    mfx._put(mfx.CE, "command_audit_ledger", "audit_id", audit_row)
    mfx._put(mfx.CE, "domain_event_ledger", "domain_event_id", {
        "domain_event_id": "de-s4-a13-applied",
        "environment_binding_digest": env,
        "command_id": "cmd-s4-a13-applied",
        "command_group_id": None,
        "group_execution_order": 0,
        "snapshot_domain": "FORMAL_ANNOTATION",
        "object_key": Json({"domain": "FORMAL_ANNOTATION",
                            "parts": ["ml-s4-a13-applied"]}),
        "event_kind": "ANNOTATION_RECORD",
        "event_mutation_kind": "CREATED",
        "event_body": Json({}),
        "cmd_applied_at": base_t + timedelta(seconds=40),
        **mfx._triple(mfx.CE, "executor"),
        "event_digest": hashlib.sha256(
            b"s4:de:a13-applied").hexdigest(),
    })
    mfx._put(mfx.CE, "publication_set_ledger", "publication_set_id", {
        "publication_set_id": "ps-s4-a13-applied",
        "environment_binding_digest": env,
        "command_group_id": None,
        "command_ids": Json(["cmd-s4-a13-applied"]),
        "produced_snapshot_refs": Json([]),
        "ledger_event_refs": Json(["de-s4-a13-applied"]),
        "companion_bindings": Json([]),
        "cmd_applied_at": base_t + timedelta(seconds=40),
        "publication_digest": hashlib.sha256(
            b"s4:ps:a13-applied").hexdigest(),
    })
    mfx._put(mfx.CE, "applied_command_receipt", "receipt_id", {
        "receipt_id": "acr-s4-a13-applied",
        "environment_binding_digest": env,
        "command_id": "cmd-s4-a13-applied",
        "command_group_id": None,
        "execution_idempotency_key": "idem:att-s4-a13-applied",
        "approval_ref": "oa-s4-a13-applied",
        "command_digest": d_app,
        "cmd_applied_at": base_t + timedelta(seconds=40),
        "publication_set_ref": "ps-s4-a13-applied",
        "after_snapshot_refs": Json([]),
        "establish_key_bindings": Json([]),
        "in_tx_readback_checklist_digest": hashlib.sha256(
            b"s4:rb:a13-applied").hexdigest(),
        "approved_effect_snapshot_digest": hashlib.sha256(
            b"s4:eff:a13-applied").hexdigest(),
        "receipt_digest": hashlib.sha256(
            b"s4:acr:a13-applied").hexdigest(),
    })
    fx.insert_qve(fx.CE, "qve-cmd-s4-a13-applied-4",
                  "qv-s4-a13-applied", "COMMAND_APPLIED",
                  base_t + timedelta(seconds=45),
                  "APPLIED_COMMAND_RECEIPT", "acr-s4-a13-applied")
    _insert_executor_care(
        "care-s4-a13-applied", "att-s4-a13-applied",
        "cmd-s4-a13-applied", "SUCCEEDED", "NORMAL_COMPLETION",
        "acr-s4-a13-applied")

    # 2. Clean OWNER_APPROVED unexecuted chain (CMD-A11 positive)
    digests["approved"] = _build_approved_base(
        "cmd-s4-a13-approved", "qv-s4-a13-approved",
        "oa-s4-a13-approved", 102)

    # 3. OWNER_APPROVED with unclosed COMMIT_UNKNOWN (CMD-A31e)
    d_cu = _build_approved_base(
        "cmd-s4-a13-commit-unk", "qv-s4-a13-commit-unk",
        "oa-s4-a13-commit-unk", 103)
    digests["commit_unk"] = d_cu
    fx._insert_attempt("att-s4-a13-commit-unk",
                       "cmd-s4-a13-commit-unk", d_cu)
    _insert_executor_care(
        "care-s4-a13-commit-unk", "att-s4-a13-commit-unk",
        "cmd-s4-a13-commit-unk", "COMMIT_UNKNOWN", None, None)

    # 4. OWNER_APPROVED with partial domain_event_ledger residue only
    digests["partial"] = _build_approved_base(
        "cmd-s4-a13-partial", "qv-s4-a13-partial",
        "oa-s4-a13-partial", 104)
    mfx._put(mfx.CE, "domain_event_ledger", "domain_event_id", {
        "domain_event_id": "de-s4-a13-partial",
        "environment_binding_digest": env,
        "command_id": "cmd-s4-a13-partial",
        "command_group_id": None,
        "group_execution_order": 0,
        "snapshot_domain": "FORMAL_ANNOTATION",
        "object_key": Json({"domain": "FORMAL_ANNOTATION",
                            "parts": ["ml-s4-a13-partial"]}),
        "event_kind": "ANNOTATION_RECORD",
        "event_mutation_kind": "CREATED",
        "event_body": Json({}),
        "cmd_applied_at": base_t + timedelta(seconds=40),
        **mfx._triple(mfx.CE, "executor"),
        "event_digest": hashlib.sha256(
            b"s4:de:a13-partial").hexdigest(),
    })

    # 5. OWNER_APPROVED with bare APPLYING attempt (zero committed
    # objects; withdrawable per SS3.10 timing 1)
    d_apg = _build_approved_base(
        "cmd-s4-a13-applying", "qv-s4-a13-applying",
        "oa-s4-a13-applying", 105)
    digests["applying"] = d_apg
    fx._insert_attempt("att-s4-a13-applying",
                       "cmd-s4-a13-applying", d_apg)

    # 6. DRAFT-only command (no OwnerApprovalRecord)
    _register_qv("qv-s4-a13-draft", 106)
    digests["draft"] = fx._insert_draft(
        "cmd-s4-a13-draft", "ANNOTATE_MAINLINE", "pr-iso-sys-0001",
        sys_digest, "qv-s4-a13-draft", review_ref="ar-iso-0001")
    fx.insert_qve(fx.CDB, "qve-cmd-s4-a13-draft-1", "qv-s4-a13-draft",
                  "ENQUEUED_PENDING", base_t + timedelta(seconds=10))
    fx.insert_qve(fx.AR, "qve-cmd-s4-a13-draft-2", "qv-s4-a13-draft",
                  "ANALYST_CONFIRMED", base_t + timedelta(seconds=20),
                  "ANALYST_REVIEW", "ar-iso-0001")
    return digests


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
    # att-s4-0003 carries a fixture-landed failure pair (audit row
    # + blocked terminal) so the interface's whole-package rollback
    # negative can run against an already-terminal attempt;
    # att-s4-0004 is the technical-failure self-report target.
    fx._insert_attempt("att-s4-0003", "cmd-iso-0001",
                       fx.ids["draft_single_digest"])
    fx._insert_failure_audit("faa-s4-0003", "att-s4-0003",
                             "cmd-iso-0001")
    fx._insert_blocked_result("care-s4-0003", "att-s4-0003",
                              "cmd-iso-0001", "idem:att-s4-0003",
                              "faa-s4-0003")
    fx._insert_attempt("att-s4-0004", "cmd-iso-0001",
                       fx.ids["draft_single_digest"])
    # Queue approval chain for cmd-iso-0001's draft queue version,
    # so the SS8.2 item-3 COMMAND_BLOCKED_TERMINAL release has a
    # live OWNER_APPROVED head to terminate (same fixture chain
    # shape as the slice-3 probe).
    fx.insert_qve(fx.CDB, "qve-s4-chain-0001", "qv-iso-op-0001",
                  "ENQUEUED_PENDING", now - timedelta(seconds=300))
    fx.insert_qve(fx.AR, "qve-s4-chain-0002", "qv-iso-op-0001",
                  "ANALYST_CONFIRMED",
                  now - timedelta(seconds=240),
                  "ANALYST_REVIEW", "ar-iso-0001")
    fx.insert_qve(fx.OA, "qve-s4-chain-0003", "qv-iso-op-0001",
                  "OWNER_APPROVED", now - timedelta(seconds=180),
                  "OWNER_APPROVAL", "oa-iso-0001")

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
        request_ref="req:s4:self-report-0001", binding_digest=env,
        termination_kind="DETERMINISTIC_REJECTION",
        rollback_confirmed=True)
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

    # -- PERM-38b: SS8.2 item 3 failure-terminal pairing -------------------
    care_self = _admin_care_terminal(dbname, "att-s4-0001")
    qve_self = _admin_blocked_terminals(dbname, "qv-iso-op-0001")
    step("perm_38b_pair_terminal_landed",
         res_self.attempt_result_event_id is not None
         and care_self is not None
         and care_self[0] == res_self.attempt_result_event_id
         and care_self[1] == "BLOCKED"
         and care_self[2] == "DETERMINISTIC_REJECTION"
         and care_self[3] == res_self.failed_audit_id
         and care_self[4] == entry.AUDITOR_PID
         and row is not None and row[6] == "BLOCKED"
         and row[7] is True
         and len(qve_self) == 1
         and qve_self[0][0] == res_self.queue_event_id
         and qve_self[0][1] == res_self.attempt_result_event_id,
         f"SS8.2 item 3 pairing (method A): the same auditor "
         f"transaction landed the paired failure terminal "
         f"{care_self} -- BLOCKED / DETERMINISTIC_REJECTION, "
         f"failure_audit_ref bound to {res_self.failed_audit_id}, "
         f"recorded_by the failure auditor; the audit row "
         f"carries failure_outcome BLOCKED with "
         f"rollback_confirmed=True explicitly passed in the "
         f"report parameters; the "
         f"queue topic was released by exactly one "
         f"COMMAND_BLOCKED_TERMINAL {qve_self} linked to the "
         f"paired terminal -- the attempt is terminal, not "
         f"dangling")

    # -- PERM-38b: forged report blocked ----------------------------------
    res_forged = entry.report_execution_failure(
        dbname, caller_pid=CDB, attempt_id="att-s4-0002",
        failure_code="DETERMINISTIC_REJECTION",
        failure_detail_ref="detail:s4:forged-report",
        request_ref="req:s4:forged-report-0001", binding_digest=env,
        termination_kind="DETERMINISTIC_REJECTION",
        rollback_confirmed=True)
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
        binding_digest=env,
        termination_kind="DETERMINISTIC_REJECTION",
        rollback_confirmed=True)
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

    # -- PERM-38b: technical failure lands the FAILED terminal -------------
    res_tech = entry.report_execution_failure(
        dbname, caller_pid=CE, attempt_id="att-s4-0004",
        failure_code="TECHNICAL_FAILURE",
        failure_detail_ref="detail:s4:technical-failure",
        request_ref="req:s4:technical-failure-0001",
        binding_digest=env, termination_kind="TECHNICAL_FAILURE",
        rollback_confirmed=True)
    row_tech = _admin_faa(dbname, res_tech.failed_audit_id)
    care_tech = _admin_care_terminal(dbname, "att-s4-0004")
    qve_after_tech = _admin_blocked_terminals(
        dbname, "qv-iso-op-0001")
    step("perm_38b_technical_failure_pair",
         res_tech.status == "LANDED"
         and res_tech.failure_outcome == "FAILED"
         and res_tech.queue_event_id is None
         and row_tech is not None
         and row_tech[0] == "EXECUTION_FAILURE"
         and row_tech[6] == "FAILED" and row_tech[7] is True
         and care_tech is not None
         and care_tech[0] == res_tech.attempt_result_event_id
         and care_tech[1] == "FAILED"
         and care_tech[2] == "TECHNICAL_FAILURE"
         and care_tech[3] == res_tech.failed_audit_id
         and care_tech[4] == entry.AUDITOR_PID
         and len(qve_after_tech) == 1,
         f"SS8.2 item 3 outcome derivation: a TECHNICAL_FAILURE "
         f"report landed the FAILED terminal {care_tech} bound "
         f"to audit row {res_tech.failed_audit_id} "
         f"(failure_outcome FAILED, readback {row_tech}); no "
         f"COMMAND_BLOCKED_TERMINAL was added for a technical "
         f"fault (queue events still {qve_after_tech}) -- the "
         f"outcome is no longer hardcoded BLOCKED")

    # -- PERM-38b: conflicting terminal rolls the whole package back -------
    rollback_sqlstate = None
    try:
        entry.report_execution_failure(
            dbname, caller_pid=CE, attempt_id="att-s4-0003",
            failure_code="TECHNICAL_FAILURE",
            failure_detail_ref="detail:s4:rollback-negative",
            request_ref="req:s4:rollback-negative-0001",
            binding_digest=env, termination_kind="TECHNICAL_FAILURE",
            rollback_confirmed=True)
    except Exception as exc:  # noqa: BLE001 -- sqlstate asserted
        rollback_sqlstate = getattr(exc, "pgcode", None)
    residue = _admin_faa_count_by_request(
        dbname, "req:s4:rollback-negative-0001")
    care_fixture = _admin_care_terminal(dbname, "att-s4-0003")
    step("perm_38b_pair_rollback_negative",
         rollback_sqlstate == "23505" and residue == 0
         and care_fixture is not None
         and care_fixture[0] == "care-s4-0003"
         and care_fixture[3] == "faa-s4-0003",
         f"SS8.2 item 3 atomicity negative: reporting att-s4-0003, "
         f"already terminal under fixture audit row faa-s4-0003, "
         f"as a technical failure wrote the audit row first and "
         f"then failed on the terminal uniqueness constraint "
         f"(sqlstate {rollback_sqlstate}); the whole package "
         f"rolled back -- zero audit rows carry the negative "
         f"request ({residue}) and the fixture pair is intact "
         f"({care_fixture}); no partial pair can dangle")

    # -- PERM-38b: unconfirmed rollback refused, nothing lands -------------
    refused_error = None
    try:
        entry.report_execution_failure(
            dbname, caller_pid=CE, attempt_id="att-s4-0004",
            failure_code="TECHNICAL_FAILURE",
            failure_detail_ref="detail:s4:unconfirmed-rollback",
            request_ref="req:s4:unconfirmed-rollback-0001",
            binding_digest=env, termination_kind="TECHNICAL_FAILURE",
            rollback_confirmed=False)
    except ValueError as exc:
        refused_error = str(exc)
    refused_residue = _admin_faa_count_by_request(
        dbname, "req:s4:unconfirmed-rollback-0001")
    step("perm_38b_unconfirmed_rollback_refused",
         refused_error is not None and refused_residue == 0,
         f"S4-REG-05 parameter contract: a self report with "
         f"rollback_confirmed=False was refused with an explicit "
         f"error ({refused_error}) and landed nothing "
         f"({refused_residue} audit rows) -- rollback evidence "
         f"is a real parameter now, not a hardcoded True; an "
         f"unconfirmed rollback is no failure terminal (SS8.2 "
         f"item 3)")

    # -- PERM-38b: nonexistent attempt lands an admission rejection --------
    res_missing = entry.report_execution_failure(
        dbname, caller_pid=CE, attempt_id="att-s4-9999",
        failure_code="DETERMINISTIC_REJECTION",
        failure_detail_ref="detail:s4:attempt-not-found",
        request_ref="req:s4:attempt-not-found-0001",
        binding_digest=env,
        termination_kind="DETERMINISTIC_REJECTION",
        rollback_confirmed=True)
    row_missing = _admin_faa(dbname, res_missing.failed_audit_id)
    step("perm_38b_attempt_not_found_rejection",
         res_missing.status == "BLOCKED"
         and res_missing.failure_code
         == entry.ATTEMPT_NOT_FOUND_CODE
         and row_missing is not None
         and row_missing[0] == "ADMISSION_REJECTION"
         and row_missing[1] == entry.ATTEMPT_NOT_FOUND_CODE
         and row_missing[2] == CE and row_missing[4] is None
         and row_missing[5] == "NONE",
         f"S4-REG-04: an authenticated report naming the "
         f"nonexistent attempt att-s4-9999 was BLOCKED and the "
         f"rejection landed as ADMISSION_REJECTION "
         f"{res_missing.failed_audit_id} with attempt_kind NONE "
         f"and the measured caller as principal (readback "
         f"{row_missing}) -- no silent exception, no binding to "
         f"a nonexistent attempt")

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

    # =====================================================================
    # Segment 2: CMD-A10 controlled version-registry entry (SS5.6, SS4.4.2)
    # =====================================================================
    svr_live_admin = _admin_svr_count(dbname, "LIVE_SCOPE")
    svr_reg_admin = _admin_svr_count(dbname, "REGISTRY_LIVE_IDENTITY")
    fixture_date = matrix._FIXTURE_EPOCH.date()

    a10_cvr_live = entry.list_snapshot_versions(
        dbname, caller_pid=CVR, snapshot_domain="LIVE_SCOPE",
        trade_date=fixture_date,
        snapshot_as_of_basis="LIVE_SCOPE_LEDGER_AS_OF",
        binding_digest=env, request_ref="req:s4:a10-cvr-live-0001")
    a10_cvr_faa = _admin_faa(dbname, a10_cvr_live.failed_audit_id)
    step("cmd_a10_unallocated_version_reader_blocked",
         svr_live_admin >= 1
         and a10_cvr_live.status == "BLOCKED"
         and a10_cvr_live.entries is None
         and a10_cvr_live.failure_code
         == entry.DOMAIN_READ_NOT_ALLOCATED_CODE
         and a10_cvr_faa is not None
         and a10_cvr_faa[0] == "ADMISSION_REJECTION"
         and a10_cvr_faa[1] == entry.DOMAIN_READ_NOT_ALLOCATED_CODE
         and a10_cvr_faa[2] == CVR
         and a10_cvr_faa[3] == "CMD_VERSION_READER"
         and a10_cvr_faa[5] == "NONE"
         and a10_cvr_faa[6] == "BLOCKED",
         f"CMD-A10 body (SS5.6 / SS4.4.2): unallocated "
         f"CMD_VERSION_READER {CVR} querying populated LIVE_SCOPE "
         f"(admin rows={svr_live_admin}) returned BLOCKED with "
         f"entries=None; ADMISSION_REJECTION landed as "
         f"{a10_cvr_live.failed_audit_id} (readback {a10_cvr_faa})")

    a10_cvr_empty = entry.list_snapshot_versions(
        dbname, caller_pid=CVR, snapshot_domain="REGISTRY_LIVE_IDENTITY",
        trade_date=fixture_date,
        snapshot_as_of_basis="REGISTRY_LEDGER_AS_OF",
        binding_digest=env, request_ref="req:s4:a10-cvr-empty-0001")
    step("cmd_a10_zero_existence_leakage",
         svr_reg_admin == 0
         and a10_cvr_empty.status == "BLOCKED"
         and a10_cvr_empty.entries is None
         and a10_cvr_empty.failure_code == a10_cvr_live.failure_code
         and a10_cvr_empty.failed_audit_id is not None,
         f"CMD-A10 SS5.6 zero existence leakage: querying empty "
         f"unallocated REGISTRY_LIVE_IDENTITY (admin rows="
         f"{svr_reg_admin}) produced the exact same BLOCKED / "
         f"entries=None / {a10_cvr_empty.failure_code} outcome as "
         f"populated LIVE_SCOPE (admin rows={svr_live_admin})")

    a10_cdb = entry.list_snapshot_versions(
        dbname, caller_pid=CDB, snapshot_domain="LIVE_SCOPE",
        trade_date=fixture_date,
        snapshot_as_of_basis="LIVE_SCOPE_LEDGER_AS_OF",
        binding_digest=env, request_ref="req:s4:a10-cdb-live-0001")
    a10_aiop = entry.list_snapshot_versions(
        dbname, caller_pid=AI_OP, snapshot_domain="LIVE_SCOPE",
        trade_date=fixture_date,
        snapshot_as_of_basis="LIVE_SCOPE_LEDGER_AS_OF",
        binding_digest=env, request_ref="req:s4:a10-aiop-live-0001")
    a10_revoked = entry.list_snapshot_versions(
        dbname, caller_pid=identity.FIXTURE_PRINCIPAL_ID,
        snapshot_domain="LIVE_SCOPE", trade_date=fixture_date,
        snapshot_as_of_basis="LIVE_SCOPE_LEDGER_AS_OF",
        binding_digest=env, request_ref="req:s4:a10-revoked-0001")
    a10_rev_faa = _admin_faa(dbname, a10_revoked.failed_audit_id)
    step("cmd_a10_partial_and_non_reader_blocked",
         a10_cdb.status == "BLOCKED" and a10_cdb.entries is None
         and a10_cdb.failure_code == entry.DOMAIN_READ_NOT_ALLOCATED_CODE
         and a10_aiop.status == "BLOCKED" and a10_aiop.entries is None
         and a10_aiop.failure_code
         == entry.DOMAIN_READ_NOT_ALLOCATED_CODE
         and a10_revoked.status == "BLOCKED"
         and a10_revoked.entries is None
         and a10_revoked.failure_code == entry.UNAUTHENTICATED_CODE
         and a10_rev_faa is not None
         and a10_rev_faa[2] is None and a10_rev_faa[3] is None,
         f"CMD-A10 boundary controls: CMD_DRAFT_BUILDER (holds only "
         f"OBSERVATION allocation) BLOCKED ({a10_cdb.failed_audit_id}); "
         f"AI_OP (non-reader role) BLOCKED ({a10_aiop.failed_audit_id}); "
         f"revoked principal BLOCKED with all-NULL triple "
         f"({a10_rev_faa})")

    a10_m12_live = entry.list_snapshot_versions(
        dbname, caller_pid=M12, snapshot_domain="LIVE_SCOPE",
        trade_date=fixture_date,
        snapshot_as_of_basis="LIVE_SCOPE_LEDGER_AS_OF",
        binding_digest=env, request_ref="req:s4:a10-m12-live-0001")
    a10_m12_empty = entry.list_snapshot_versions(
        dbname, caller_pid=M12, snapshot_domain="REGISTRY_LIVE_IDENTITY",
        trade_date=fixture_date,
        snapshot_as_of_basis="REGISTRY_LEDGER_AS_OF",
        binding_digest=env, request_ref="req:s4:a10-m12-empty-0001")
    step("cmd_a10_allocated_reader_explicit_list",
         a10_m12_live.status == "OK"
         and a10_m12_live.failed_audit_id is None
         and a10_m12_live.entries is not None
         and len(a10_m12_live.entries) == 1
         and a10_m12_live.entries[0]["registry_entry_id"]
         == "svr-mx-0001"
         and a10_m12_live.entries[0]["snapshot_version"]
         == "v-mx-live-0001"
         and a10_m12_live.entries[0]["revision"] == 1
         and a10_m12_empty.status == "OK"
         and a10_m12_empty.entries == ()
         and a10_m12_empty.failed_audit_id is None,
         f"CMD-A10 positive control: allocated reader {M12} (outside "
         f"bypass list, verified via allowed_formal_history_domains) "
         f"received OK with explicit LIVE_SCOPE entry "
         f"{a10_m12_live.entries[0]['snapshot_version']} (rev 1) and "
         f"OK with empty tuple () on allocated empty domain "
         f"REGISTRY_LIVE_IDENTITY")

    a10_guard_errors = []
    for label, kwargs in (
            ("observation_domain", dict(
                caller_pid=M12,
                snapshot_domain="OBSERVATION_POOL_T_MINUS_1",
                trade_date=fixture_date,
                snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE",
                binding_digest=env,
                request_ref="req:s4:a10-guard-obs")),
            ("mismatched_basis", dict(
                caller_pid=M12, snapshot_domain="LIVE_SCOPE",
                trade_date=fixture_date,
                snapshot_as_of_basis="REGISTRY_LEDGER_AS_OF",
                binding_digest=env,
                request_ref="req:s4:a10-guard-basis")),
            ("implicit_latest_token", dict(
                caller_pid=M12, snapshot_domain="LIVE_SCOPE",
                trade_date=fixture_date,
                snapshot_as_of_basis="latest",
                binding_digest=env,
                request_ref="req:s4:a10-guard-latest")),
            ("non_date_trade_date", dict(
                caller_pid=M12, snapshot_domain="LIVE_SCOPE",
                trade_date=now,
                snapshot_as_of_basis="LIVE_SCOPE_LEDGER_AS_OF",
                binding_digest=env,
                request_ref="req:s4:a10-guard-date")),
    ):
        try:
            entry.list_snapshot_versions(dbname, **kwargs)
        except ValueError as exc:
            a10_guard_errors.append((label, str(exc)))
    guard_residue = sum(
        _admin_faa_count_by_request(dbname, r) for r in (
            "req:s4:a10-guard-obs", "req:s4:a10-guard-basis",
            "req:s4:a10-guard-latest", "req:s4:a10-guard-date"))
    step("cmd_a10_contract_parameter_guards",
         len(a10_guard_errors) == 4 and guard_residue == 0,
         f"CMD-A10 SS5.6 / U07 parameter guards: all 4 invalid inputs "
         f"(observation domain, wrong basis, implicit 'latest' token, "
         f"datetime trade_date) raised ValueError with zero audit "
         f"residue ({guard_residue}): "
         f"{[x[0] for x in a10_guard_errors]}")

    # =====================================================================
    # Segment 2: CMD-A13 controlled pre-execution withdrawal entry (SS3.10)
    # =====================================================================
    a13_digests = _seed_a13_chain(dbname, fx, mfx, env, now)

    res_a13_applied = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-applied",
        reason_ref="reason:s4:a13-applied-attempt",
        request_ref="req:s4:a13-applied-0001", binding_digest=env)
    ode_applied = _admin_ode_rows(dbname, "cmd-s4-a13-applied")
    qve_applied_wd = _admin_qve_rows(
        dbname, "qv-s4-a13-applied", "WITHDRAWN")
    faa_applied = _admin_faa(dbname, res_a13_applied.failed_audit_id)
    faa_applied_cmd = _admin_faa_command_id(
        dbname, res_a13_applied.failed_audit_id)
    step("cmd_a13_applied_withdrawal_blocked",
         res_a13_applied.status == "BLOCKED"
         and res_a13_applied.decision_event_id is None
         and res_a13_applied.queue_event_id is None
         and res_a13_applied.failure_code
         == entry.WITHDRAW_ALREADY_APPLIED_CODE
         and res_a13_applied.derived_command_state == "APPLIED"
         and not res_a13_applied.consistency_violation
         and len(ode_applied) == 0
         and len(qve_applied_wd) == 0
         and faa_applied_cmd == "cmd-s4-a13-applied"
         and faa_applied is not None
         and faa_applied[0] == "ADMISSION_REJECTION"
         and faa_applied[1] == entry.WITHDRAW_ALREADY_APPLIED_CODE
         and faa_applied[2] == OA
         and faa_applied[3] == "OWNER_APPROVER"
         and faa_applied[5] == "NONE"
         and faa_applied[6] == "BLOCKED",
         f"CMD-A13 acceptance row body (SS3.10): OWNER_APPROVER {OA} "
         f"attempting WITHDRAW_BEFORE_EXECUTION on APPLIED command "
         f"cmd-s4-a13-applied was refused BLOCKED "
         f"({res_a13_applied.failure_code}); owner_decision_event "
         f"rows={len(ode_applied)}, queue WITHDRAWN rows="
         f"{len(qve_applied_wd)}; ADMISSION_REJECTION landed as "
         f"{res_a13_applied.failed_audit_id} (readback {faa_applied})")

    res_a13_pos = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-approved",
        reason_ref="reason:s4:a13-valid-withdraw",
        request_ref="req:s4:a13-valid-withdraw-0001", binding_digest=env)
    ode_pos = _admin_ode_rows(dbname, "cmd-s4-a13-approved")
    qve_pos_wd = _admin_qve_rows(
        dbname, "qv-s4-a13-approved", "WITHDRAWN")
    faa_pos_count = _admin_faa_count_by_request(
        dbname, "req:s4:a13-valid-withdraw-0001")
    ode_digest_ok = False
    if len(ode_pos) == 1:
        r = ode_pos[0]
        recomputed_ode = digest_of("OwnerDecisionEvent", {
            "approval_ref": r[1],
            "command_digest": r[3],
            "command_id": r[2],
            "decided_at": r[10],
            "decision_event_id": r[0],
            "decision_kind": r[4],
            "environment_binding": r[8],
            "owner_principal_id": r[5],
            "owner_principal_kind": r[6],
            "owner_verified_identity_ref": r[7],
            "reason_ref": r[9],
        })
        ode_digest_ok = (recomputed_ode == r[11])
    step("cmd_a13_owner_approved_withdraw_lands",
         res_a13_pos.status == "WITHDRAWN"
         and res_a13_pos.failed_audit_id is None
         and res_a13_pos.derived_command_state == "WITHDRAWN"
         and len(ode_pos) == 1
         and ode_pos[0][0] == res_a13_pos.decision_event_id
         and ode_pos[0][1] == "oa-s4-a13-approved"
         and ode_pos[0][3] == a13_digests["approved"]
         and ode_pos[0][5] == OA
         and ode_digest_ok
         and len(qve_pos_wd) == 1
         and qve_pos_wd[0][0] == res_a13_pos.queue_event_id
         and qve_pos_wd[0][2] == "OWNER_DECISION_EVENT"
         and qve_pos_wd[0][3] == res_a13_pos.decision_event_id
         and faa_pos_count == 0,
         f"CMD-A13 positive control (SS3.10 / CMD-A11 shape): "
         f"OWNER_APPROVED cmd-s4-a13-approved withdrawn atomically; "
         f"OwnerDecisionEvent {res_a13_pos.decision_event_id} digest "
         f"recomputed OK + QueueVersionEvent(WITHDRAWN) "
         f"{res_a13_pos.queue_event_id} linked; zero failure-audit "
         f"rows ({faa_pos_count}, SS8.2 item 1)")

    res_rewd = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-approved",
        reason_ref="reason:s4:a13-rewithdraw",
        request_ref="req:s4:a13-rewithdraw-0001", binding_digest=env)
    res_cu = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-commit-unk",
        reason_ref="reason:s4:a13-commit-unk",
        request_ref="req:s4:a13-commit-unk-0001", binding_digest=env)
    res_blk = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-iso-0001",
        reason_ref="reason:s4:a13-blocked-term",
        request_ref="req:s4:a13-blocked-term-0001", binding_digest=env)
    res_draft = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-draft",
        reason_ref="reason:s4:a13-draft-only",
        request_ref="req:s4:a13-draft-only-0001", binding_digest=env)
    step("cmd_a13_terminal_and_commit_unknown_blocked",
         res_rewd.status == "BLOCKED"
         and res_rewd.failure_code == entry.WITHDRAW_STATE_NOT_APPROVED_CODE
         and res_rewd.derived_command_state == "WITHDRAWN"
         and len(_admin_ode_rows(dbname, "cmd-s4-a13-approved")) == 1
         and res_cu.status == "BLOCKED"
         and res_cu.failure_code == entry.WITHDRAW_COMMIT_UNKNOWN_CODE
         and len(_admin_ode_rows(dbname, "cmd-s4-a13-commit-unk")) == 0
         and len(_admin_qve_rows(
             dbname, "qv-s4-a13-commit-unk", "WITHDRAWN")) == 0
         and res_blk.status == "BLOCKED"
         and res_blk.failure_code == entry.WITHDRAW_STATE_NOT_APPROVED_CODE
         and len(_admin_ode_rows(dbname, "cmd-iso-0001")) == 0
         and res_draft.status == "BLOCKED"
         and res_draft.failure_code
         == entry.WITHDRAW_STATE_NOT_APPROVED_CODE
         and res_draft.derived_command_state == "DRAFT"
         and len(_admin_ode_rows(dbname, "cmd-s4-a13-draft")) == 0,
         f"CMD-A13 SS3.10 state-machine guards: re-withdrawing terminal "
         f"WITHDRAWN blocked ({res_rewd.failure_code}, ode still 1); "
         f"unclosed COMMIT_UNKNOWN blocked ({res_cu.failure_code}, "
         f"SS3.10 timing 3 / CMD-A31e, ode=0); terminal BLOCKED "
         f"cmd-iso-0001 blocked ({res_blk.failure_code}, SS3.10 "
         f"timing 2, ode=0); unapproved DRAFT cmd-s4-a13-draft blocked "
         f"({res_draft.failure_code}, state=DRAFT, ode=0)")

    res_partial = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-partial",
        reason_ref="reason:s4:a13-partial-commit",
        request_ref="req:s4:a13-partial-0001", binding_digest=env)
    step("cmd_a13_partial_commit_violation_blocked",
         res_partial.status == "BLOCKED"
         and res_partial.failure_code == entry.WITHDRAW_PARTIAL_COMMIT_CODE
         and res_partial.consistency_violation is True
         and len(_admin_ode_rows(dbname, "cmd-s4-a13-partial")) == 0
         and len(_admin_qve_rows(
             dbname, "qv-s4-a13-partial", "WITHDRAWN")) == 0,
         f"CMD-A13 SS3.10 partial-commit guard (S4-REG-09): "
         f"cmd-s4-a13-partial carries zero receipt and zero "
         f"command_ledger but 1 domain_event_ledger row (invisible to "
         f"OWNER_APPROVER under RLS); lock-protected CMD_AUDIT_READER "
         f"check caught it -> BLOCKED ({res_partial.failure_code}, "
         f"consistency_violation=True, ode=0)")

    res_applying = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-applying",
        reason_ref="reason:s4:a13-bare-applying",
        request_ref="req:s4:a13-bare-applying-0001", binding_digest=env)
    ode_applying = _admin_ode_rows(dbname, "cmd-s4-a13-applying")
    qve_applying = _admin_qve_rows(
        dbname, "qv-s4-a13-applying", "WITHDRAWN")
    faa_applying = _admin_faa_count_by_request(
        dbname, "req:s4:a13-bare-applying-0001")
    step("cmd_a13_bare_applying_withdraw_lands",
         res_applying.status == "WITHDRAWN"
         and res_applying.failed_audit_id is None
         and len(ode_applying) == 1
         and len(qve_applying) == 1
         and faa_applying == 0,
         f"CMD-A13 SS3.10 timing 1: bare APPLYING attempt "
         f"att-s4-a13-applying with zero committed objects and no "
         f"COMMIT_UNKNOWN allowed withdrawal -> WITHDRAWN "
         f"({res_applying.decision_event_id}, zero faa rows)")

    res_non_owner = entry.withdraw_before_execution(
        dbname, caller_pid=CE, command_id="cmd-s4-a13-applied",
        reason_ref="reason:s4:a13-non-owner",
        request_ref="req:s4:a13-non-owner-0001", binding_digest=env)
    res_unauth_wd = entry.withdraw_before_execution(
        dbname, caller_pid=identity.FIXTURE_PRINCIPAL_ID,
        command_id="cmd-s4-a13-applied",
        reason_ref="reason:s4:a13-unauth",
        request_ref="req:s4:a13-unauth-0001", binding_digest=env)
    faa_unauth_wd = _admin_faa(dbname, res_unauth_wd.failed_audit_id)
    res_missing_wd = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-nonexistent",
        reason_ref="reason:s4:a13-missing",
        request_ref="req:s4:a13-missing-0001", binding_digest=env)
    faa_missing_wd = _admin_faa(dbname, res_missing_wd.failed_audit_id)
    faa_missing_cmd = _admin_faa_command_id(
        dbname, res_missing_wd.failed_audit_id)

    # Real cross-session concurrency proof of SS5.5 advisory lock:
    # hold pg_advisory_xact_lock(environment_lock_key(env)) on a second
    # real login session while withdraw_before_execution runs.
    lock_held = threading.Event()
    holder_times = {}

    def _hold_env_lock():
        lconn = identity.role_connection(dbname, CE)
        try:
            with lconn.cursor() as lcur:
                lcur.execute(
                    "SELECT pg_advisory_xact_lock(%s)",
                    (environment_lock_key(env),))
                lock_held.set()
                time.sleep(0.15)
                holder_times["release"] = time.monotonic()
            lconn.commit()
        finally:
            lconn.close()

    t_holder = threading.Thread(target=_hold_env_lock)
    t_holder.start()
    assert lock_held.wait(timeout=5.0), "lock holder did not acquire lock"
    res_locked = entry.withdraw_before_execution(
        dbname, caller_pid=OA, command_id="cmd-s4-a13-applied",
        reason_ref="reason:s4:a13-lock-proof",
        request_ref="req:s4:a13-lock-proof-0001", binding_digest=env)
    t_after_withdraw = time.monotonic()
    t_holder.join(timeout=5.0)
    lock_serialized = (
        "release" in holder_times
        and t_after_withdraw >= holder_times["release"]
        and res_locked.status == "BLOCKED"
        and res_locked.failure_code == entry.WITHDRAW_ALREADY_APPLIED_CODE
    )
    step("cmd_a13_caller_auth_and_env_lock_serialized",
         res_non_owner.status == "BLOCKED"
         and res_non_owner.failure_code
         == entry.WITHDRAW_CALLER_NOT_OWNER_CODE
         and res_unauth_wd.status == "BLOCKED"
         and res_unauth_wd.failure_code == entry.UNAUTHENTICATED_CODE
         and faa_unauth_wd is not None
         and faa_unauth_wd[2] is None and faa_unauth_wd[3] is None
         and res_missing_wd.status == "BLOCKED"
         and res_missing_wd.failure_code
         == entry.WITHDRAW_COMMAND_NOT_FOUND_CODE
         and faa_missing_wd is not None and faa_missing_wd[4] is None
         and faa_missing_cmd is None
         and lock_serialized,
         f"CMD-A13 caller auth + SS5.5 env lock: non-owner {CE} "
         f"BLOCKED ({res_non_owner.failure_code}); revoked principal "
         f"BLOCKED with NULL triple ({faa_unauth_wd}); unknown command "
         f"BLOCKED ({res_missing_wd.failure_code}); concurrent "
         f"pg_advisory_xact_lock serialization verified "
         f"(t_done >= t_release)")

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
