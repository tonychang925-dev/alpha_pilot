"""CMD slice-4 probe: acceptance binding (segments 1-4).

Deploys the slices 1-3 isolated CMD stack (identity trust root,
domain ledgers, permission matrix) into an isolated database on
the 5434 drill cluster (delivery database
``alphapilot_cmd_iso_slice4``; the integration test passes a fresh
HEAD-bound database through the same code path), then runs the
slice-4 live evidence steps for the controlled-entry service layer
(``cmd_controlled_entry_postgres`` and ``cmd_ac06_readback_postgres``)
and segment-4 acceptance-binding preparation
(``cmd_slice4_seg4_prep``):

Segment 1:
  PERM-38b body (SS8.2 item 4) & SS8.2 item 3 failure-terminal
  pairing (method A); ENV-18 landing (SS9.11 G03).

Segment 2:
  CMD-A10 body (SS5.6, SS4.4.2, S3-REG-23) & CMD-A13 acceptance row
  body (SS3.10, SS3.3.1, SS3.9.1, SS3.9.3, SS5.5, S3-REG-24).

Segment 3:
  AC-06 consumption leg body (Contract line 389, Design SS7.10,
  SS8.1.1, SS8.6, SS9.11 G01-G14, SS13.8 CMD-R01a-R19b):
  dual-fractal post-commit readback (per-domain SNAPSHOT_READBACK
  through real G01-G14 gate + domain-applicable real M09/M10/M11/M14
  consumer adapters; watermark-bound LEDGER_ONLY_READBACK with full
  ledger reduction, same-watermark projection verification, late
  readback CMD-R16a disclosure, projection drift CMD-R16b BLOCKED,
  structural ST5 BLOCKED, G14 audit fail-closed CMD-R12a FAILED,
  historical pool G11 CMD-R13, principal/env/executor zero-write
  isolation, and per-domain idempotency / anti-contradiction).

Segment 4:
  Acceptance-binding execution preparation (formal verdicts A04/A11/
  A12/A13/FINAL remain NOT_RUN): A04 RUN_BOUND dual-path comparison
  (live 5432 SELECT-only vs isolated read-only file snapshot + price/
  ratio tamper negatives + disconnected ATA independence + zero
  production file-fallback scan), A11 CMD & five-module sample
  integrity + M09 BLOCKED asymmetry + record-header hard gate check,
  A12 fail-closed check against existing M14WorkshopAssemblyService
  (OPEN-M14-03), and evidence artifact reconciliation.

Every step runs against the real database with real login roles --
no doubles anywhere in the chain.  Formal verdicts stay NOT_RUN;
this probe is isolated live evidence only.
"""

from __future__ import annotations

import hashlib
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from psycopg2.extras import Json

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.contracts import m10 as C10  # noqa: E402
from core.contracts import m11 as C11  # noqa: E402
from core.contracts.cmd import (  # noqa: E402
    UB13_BASELINE_REASON_CODE,
    CmdContractError,
    CoverageItem,
    ObjectKey,
    TypedFormalObject,
    UnifiedFormalRecordHeader,
    assert_payload_forbids_record_header,
    derive_expected_effect_specs,
    digest_of,
    environment_lock_key,
    validate_record_source,
)
from core.contracts.m05 import ArtifactStatus  # noqa: E402
from engines.cmd_engine import write_set  # noqa: E402
from engines.theme_engine import (  # noqa: E402
    m10_role_research,
    m11_strong_stock,
)
from runtime import cmd_slice4_seg4_prep as seg4  # noqa: E402
from source_adapters.market import cmd_ac06_readback_postgres as ac06  # noqa: E402
from source_adapters.market import cmd_controlled_entry_postgres as entry  # noqa: E402
from source_adapters.market import cmd_domain_postgres as domain  # noqa: E402
from source_adapters.market import cmd_identity_postgres as identity  # noqa: E402
from source_adapters.market import cmd_matrix_postgres as matrix  # noqa: E402
from source_adapters.market.cmd_postgres import build_m01_calendar_port  # noqa: E402

EXPECTED_PROBE_STEPS = 58

# Dedicated isolated delivery DB for RH-REG-02 Option B parity:
# leaves pre-existing alphapilot_cmd_iso_ub13_consumption,
# alphapilot_cmd_iso_record_header and alphapilot_cmd_iso_slice4 untouched.
DELIVERY_DB = "alphapilot_cmd_iso_rh_reg02"
DELIVERY_RUN_SCOPE = "cmd-rh-reg02-delivery-20261225"

_RH_SHA_SRC = hashlib.sha256(b"s4:rh:source:digest").hexdigest()
_RH_SHA_BASE = hashlib.sha256(b"s4:rh:baseline:digest").hexdigest()


def _rh_cmd_header(
    record_source: str,
    *,
    origin_cmd: str,
    origin_at: datetime,
    last_cmd: str | None = None,
    last_at: datetime | None = None,
    origin_approval: str = "oa-iso-0001",
    last_approval: str | None = None,
) -> dict:
    return UnifiedFormalRecordHeader.for_cmd(
        origin_command_id=origin_cmd,
        origin_approval_ref=origin_approval,
        origin_cmd_applied_at=origin_at,
        last_change_command_id=origin_cmd if last_cmd is None else last_cmd,
        last_change_approval_ref=(
            origin_approval if last_approval is None else last_approval
        ),
        last_change_cmd_applied_at=origin_at if last_at is None else last_at,
        record_source=record_source,
    ).to_json_dict()


def _rh_baseline_header(
    record_source: str,
    *,
    source_ref: str = "baseline:s4:rh:init-001",
    source_digest: str = _RH_SHA_BASE,
    manifest_ref: str = "im-mx-0001",
) -> dict:
    return UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref=source_ref,
        baseline_source_digest=source_digest,
        initialization_manifest_ref=manifest_ref,
        record_source=record_source,
    ).to_json_dict()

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


def _admin_svr_count(dbname: str, snapshot_domain: str,
                     trade_date: date = None) -> int:
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            if trade_date is None:
                cur.execute(
                    "SELECT count(*) FROM "
                    "cmd_core.snapshot_version_registry "
                    "WHERE snapshot_domain = %s", (snapshot_domain,))
            else:
                cur.execute(
                    "SELECT count(*) FROM "
                    "cmd_core.snapshot_version_registry "
                    "WHERE snapshot_domain = %s AND trade_date = %s",
                    (snapshot_domain, trade_date))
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


def _admin_pcr_rows(dbname: str, *, publication_set_ref: str = None,
                    production_result_set_ref: str = None):
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            if publication_set_ref is not None:
                cur.execute(
                    "SELECT readback_id, readback_kind, target_domain, "
                    "receipt_ref, publication_set_ref, "
                    "production_result_set_ref, consumer_principal_id, "
                    "consumer_principal_kind, "
                    "consumer_verified_identity_ref, snapshot_refs, "
                    "verified_ledger_as_of, verified_ledger_event_refs, "
                    "reduction_preview_digest, readback_status, "
                    "diagnostics, verified_at, record_digest "
                    "FROM cmd_core.post_commit_readback_record "
                    "WHERE publication_set_ref = %s "
                    "ORDER BY target_domain ASC, readback_id ASC",
                    (publication_set_ref,))
            else:
                cur.execute(
                    "SELECT readback_id, readback_kind, target_domain, "
                    "receipt_ref, publication_set_ref, "
                    "production_result_set_ref, consumer_principal_id, "
                    "consumer_principal_kind, "
                    "consumer_verified_identity_ref, snapshot_refs, "
                    "verified_ledger_as_of, verified_ledger_event_refs, "
                    "reduction_preview_digest, readback_status, "
                    "diagnostics, verified_at, record_digest "
                    "FROM cmd_core.post_commit_readback_record "
                    "WHERE production_result_set_ref = %s "
                    "ORDER BY target_domain ASC, readback_id ASC",
                    (production_result_set_ref,))
            return cur.fetchall()
    finally:
        conn.close()


def _recompute_pcr_digest_matches(row: tuple, env: str) -> bool:
    fields = {
        "consumer_principal_id": row[6],
        "consumer_principal_kind": row[7],
        "consumer_verified_identity_ref": row[8],
        "diagnostics": row[14],
        "environment_binding": env,
        "production_result_set_ref": row[5],
        "publication_set_ref": row[4],
        "readback_id": row[0],
        "readback_kind": row[1],
        "readback_status": row[13],
        "receipt_ref": row[3],
        "reduction_preview_digest": row[12],
        "snapshot_refs": row[9],
        "target_domain": row[2],
        "verified_at": row[15],
        "verified_ledger_as_of": row[10],
        "verified_ledger_event_refs": row[11],
    }
    return ac06.compute_post_commit_readback_digest(fields) == row[16]


def _seed_ac06_snapshot_and_registry(
    mfx, *, env: str, domain_name: str, version: str, trade_date: date,
    ledger_as_of: datetime, cutoff_at: datetime, origin_kind: str,
    records: list, historical_records: list = None,
    same_day_changes: list = None, same_day_refs: list = None,
    contains_same_day: bool = False, companion_refs: list = None,
    command_refs: list = None, authorization_refs: list = None,
    run_manifest_ref: str = None, revision: int = 1,
    registry_entry_id: str, tamper_registry_digest: bool = False,
    coverage_items: list = None, coverage_status: str = "VERIFIED",
    read_status: str = "COMPLETE",
    is_verified_legal_empty: bool | None = None,
    diagnostics: list = None,
) -> str:
    """Persist one G01-G14-compliant formal_history_snapshot + matching
    snapshot_version_registry row through CMD_EXECUTOR's own session
    (idempotent on snapshot_version / registry_entry_id)."""
    historical_records = historical_records or []
    same_day_changes = same_day_changes or []
    same_day_refs = same_day_refs or []
    companion_refs = companion_refs or []
    command_refs = command_refs or []
    authorization_refs = authorization_refs or ["oa-iso-0001"]
    basis = ac06.FORMAL_DOMAIN_BASIS[domain_name]
    cov_items = [] if coverage_items is None else list(coverage_items)
    diags_list = [] if diagnostics is None else list(diagnostics)
    if read_status == "COMPLETE":
        is_legal_empty = (
            (len(records) == 0)
            if is_verified_legal_empty is None
            else is_verified_legal_empty
        )
    else:
        is_legal_empty = None
    cov_enum = {
        "enumeration_status": "VERIFIED",
        "object_count": len(cov_items) if cov_items else len(records),
    }
    snap_fields = {
        "authorization_refs": authorization_refs,
        "candidate_channel_status": None,
        "command_refs": command_refs,
        "companion_snapshot_refs": companion_refs,
        "contains_same_day_t_cmd_changes": contains_same_day,
        "coverage_enumeration": cov_enum,
        "coverage_items": cov_items,
        "coverage_status": coverage_status,
        "cutoff_at": cutoff_at,
        "diagnostics": diags_list,
        "digest_schema_version": ac06.DIGEST_SCHEMA_V1,
        "environment_binding": env,
        "historical_records": historical_records,
        "is_verified_legal_empty": is_legal_empty,
        "isolated_unconfirmed_candidates": [],
        "ledger_as_of": ledger_as_of,
        "origin_kind": origin_kind,
        "parent_snapshot_refs": [],
        "read_semantics": "CURRENT_READ",
        "records": records,
        "run_manifest_ref": run_manifest_ref,
        "same_day_role_changes": same_day_changes,
        "same_day_role_cmd_change_refs": same_day_refs,
        "seed_provenance": None,
        "snapshot_as_of_basis": basis,
        "snapshot_domain": domain_name,
        "snapshot_version": version,
        "trade_date": trade_date,
    }
    content_digest = ac06.compute_persisted_snapshot_digest(snap_fields)
    fhs_row = {
        "environment_binding_digest": env,
        "snapshot_domain": domain_name,
        "snapshot_version": version,
        "trade_date": trade_date,
        "cutoff_at": cutoff_at,
        "ledger_as_of": ledger_as_of,
        "snapshot_as_of_basis": basis,
        "read_semantics": "CURRENT_READ",
        "contains_same_day_t_cmd_changes": contains_same_day,
        "coverage_status": coverage_status,
        "coverage_enumeration": Json(cov_enum),
        "coverage_items": Json(cov_items),
        "is_verified_legal_empty": is_legal_empty,
        "origin_kind": origin_kind,
        "parent_snapshot_refs": Json([]),
        "companion_snapshot_refs": Json(companion_refs),
        "command_refs": Json(command_refs),
        "authorization_refs": Json(authorization_refs),
        "run_manifest_ref": run_manifest_ref,
        "seed_provenance": Json(None),
        "records": Json(records),
        "historical_records": Json(historical_records),
        "same_day_role_changes": Json(same_day_changes),
        "same_day_role_cmd_change_refs": Json(same_day_refs),
        "isolated_unconfirmed_candidates": Json([]),
        "candidate_channel_status": Json(None),
        "diagnostics": Json(diags_list),
        "content_digest": content_digest,
        "digest_schema_version": ac06.DIGEST_SCHEMA_V1,
        "read_status": read_status,
    }
    if not mfx._exists("cmd_core", "formal_history_snapshot",
                       "snapshot_version", version):
        mfx.insert_row(mfx.CE, "formal_history_snapshot", fhs_row)

    reg_digest = (
        hashlib.sha256(f"tampered:{version}".encode("utf-8")).hexdigest()
        if tamper_registry_digest else content_digest
    )
    mfx._put(mfx.CE, "snapshot_version_registry", "registry_entry_id", {
        "registry_entry_id": registry_entry_id,
        "environment_binding_digest": env,
        "snapshot_domain": domain_name,
        "trade_date": trade_date,
        "snapshot_as_of_basis": basis,
        "revision": revision,
        "snapshot_version": version,
        "ledger_as_of": ledger_as_of,
        "assembled_at": cutoff_at,
        "coverage_status": coverage_status,
        "is_verified_legal_empty": is_legal_empty,
        "content_digest": reg_digest,
        "companion_refs": Json(companion_refs),
        "origin_kind": origin_kind,
        "authorization_ref": authorization_refs[0],
    })
    return content_digest


def _seed_ac06_command_commit(
    mfx, *, env: str, command_id: str, command_kind: str, target_domain: str,
    pub_set_id: str, receipt_id: str, audit_id: str, cmd_applied_at: datetime,
    produced_snapshot_refs: list, domain_events: list,
):
    """Persist one committed isolated command tuple (command_ledger,
    command_audit_ledger, domain_event_ledger, publication_set_ledger,
    applied_command_receipt) through CMD_EXECUTOR's own session."""
    idem = f"idem:{command_id}"
    cmd_row = mfx._command_row(command_id, f"ac06:{command_id}")
    cmd_row["command_kind"] = command_kind
    cmd_row["target_domain"] = target_domain
    cmd_row["execution_idempotency_key"] = idem
    cmd_row["cmd_applied_at"] = cmd_applied_at
    mfx._put(mfx.CE, "command_ledger", "command_id", cmd_row)

    audit_row = dict(mfx.rows["command_audit_ledger"])
    audit_row["audit_id"] = audit_id
    audit_row["command_id"] = command_id
    audit_row["command_kind"] = command_kind
    audit_row["target_domain"] = target_domain
    audit_row["cmd_applied_at"] = cmd_applied_at
    audit_row["publication_set_ref"] = pub_set_id
    audit_row["after_snapshot_refs"] = Json(produced_snapshot_refs)
    audit_row["audit_digest"] = hashlib.sha256(
        f"ac06:ca:{command_id}".encode("utf-8")).hexdigest()
    mfx._put(mfx.CE, "command_audit_ledger", "audit_id", audit_row)

    ev_ids = []
    for ev in domain_events:
        ev_ids.append(ev["domain_event_id"])
        mfx._put(mfx.CE, "domain_event_ledger", "domain_event_id", {
            "domain_event_id": ev["domain_event_id"],
            "environment_binding_digest": env,
            "command_id": command_id,
            "command_group_id": None,
            "group_execution_order": 0,
            "snapshot_domain": ev["snapshot_domain"],
            "object_key": Json(ev["object_key"]),
            "event_kind": ev["event_kind"],
            "event_mutation_kind": ev["event_mutation_kind"],
            "event_body": Json(ev["event_body"]),
            "cmd_applied_at": cmd_applied_at,
            **mfx._triple(mfx.CE, "executor"),
            "event_digest": hashlib.sha256(
                f"ac06:de:{ev['domain_event_id']}".encode("utf-8")
            ).hexdigest(),
        })
    ev_ids.sort()
    mfx._put(mfx.CE, "publication_set_ledger", "publication_set_id", {
        "publication_set_id": pub_set_id,
        "environment_binding_digest": env,
        "command_group_id": None,
        "command_ids": Json([command_id]),
        "produced_snapshot_refs": Json(produced_snapshot_refs),
        "ledger_event_refs": Json(ev_ids),
        "companion_bindings": Json([]),
        "cmd_applied_at": cmd_applied_at,
        "publication_digest": hashlib.sha256(
            f"ac06:ps:{pub_set_id}".encode("utf-8")).hexdigest(),
    })
    mfx._put(mfx.CE, "applied_command_receipt", "receipt_id", {
        "receipt_id": receipt_id,
        "environment_binding_digest": env,
        "command_id": command_id,
        "command_group_id": None,
        "execution_idempotency_key": idem,
        "approval_ref": "oa-iso-0001",
        "command_digest": hashlib.sha256(
            f"ac06:cd:{command_id}".encode("utf-8")).hexdigest(),
        "cmd_applied_at": cmd_applied_at,
        "publication_set_ref": pub_set_id,
        "after_snapshot_refs": Json(produced_snapshot_refs),
        "establish_key_bindings": Json([]),
        "in_tx_readback_checklist_digest": hashlib.sha256(
            f"ac06:chk:{command_id}".encode("utf-8")).hexdigest(),
        "approved_effect_snapshot_digest": hashlib.sha256(
            f"ac06:eff:{command_id}".encode("utf-8")).hexdigest(),
        "receipt_digest": hashlib.sha256(
            f"ac06:acr:{receipt_id}".encode("utf-8")).hexdigest(),
    })


def _seed_ac06_chain(dbname: str, mfx, env: str) -> dict:
    """Build dedicated AC-06 isolated fixtures through real CMD_EXECUTOR
    login sessions (idempotent across separate-process dual runs).

    All dates use real 5432 SSE open trading day 2026-12-03 (with
    T-1 = 2026-12-02) so G05 M01 read_calendar checks execute against
    real trading calendar truth.
    """
    utc8 = timezone(timedelta(hours=8))
    t_day = date(2026, 12, 3)  # real SSE open trading day
    t_closed = date(2026, 12, 5)  # real SSE Saturday (closed)
    t0_init = datetime(2026, 12, 1, 15, 0, 0, tzinfo=utc8)
    t_t1_p1 = datetime(2026, 12, 2, 10, 0, 0, tzinfo=utc8)
    t_t1_p2 = datetime(2026, 12, 2, 14, 0, 0, tzinfo=utc8)
    t_t1_eod = datetime(2026, 12, 2, 15, 0, 0, tzinfo=utc8)
    t_day_10 = datetime(2026, 12, 3, 10, 0, 0, tzinfo=utc8)
    t_day_11 = datetime(2026, 12, 3, 11, 0, 0, tzinfo=utc8)
    t_day_cut = datetime(2026, 12, 3, 15, 30, 0, tzinfo=utc8)

    # Remove only the synthetic slice-3 matrix placeholder seg-mx-0001
    # from the mutable non-source ActivePoolSegmentProjection table
    # through CMD_EXECUTOR (SS8.6 sole DELETE holder on this non-source
    # index table; zero mutation to any immutable ledger table).
    ce_conn = identity.role_connection(dbname, CE)
    try:
        with ce_conn.cursor() as cur:
            cur.execute(
                "DELETE FROM cmd_core.active_pool_segment_projection "
                "WHERE environment_binding_digest = %s "
                "AND active_segment_id = 'seg-mx-0001'",
                (env,))
        ce_conn.commit()
    finally:
        ce_conn.close()

    # 1. ESTABLISH_MAINLINE producing REGISTRY_LIVE_IDENTITY + LIVE_SCOPE
    # (r1 companions for role/fade/anno/prior_role; r2 dedicated AC-06
    # readback publication set ps-s4-ac06-est2 so delivery DB preserves
    # any historical immutable rows untouched).
    v_reg = "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r1"
    v_scope = "cmd:iso:LIVE_SCOPE:2026-12-03:LIVE_SCOPE_LEDGER_AS_OF:r1"
    _est_reg_rec = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "cmd-test-ac06-001",
        "canonical_subject_key": "subj:cmd-test-ac06-001",
        "identity_cycle_id": "cyc-ac06-001",
        "identity_status": None,
        "is_live": True,
        "valid_from": "2026-12-03",
        "valid_to": None,
        "current_scope_version": "scope-ac06-v1",
        **_rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-s4-ac06-est",
                         origin_at=t_day_10),
    }
    _est_scope_rec = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": "cmd-test-ac06-001",
        "identity_cycle_id": "cyc-ac06-001",
        "scope_version": "scope-ac06-v1",
        "member_root_ids": ["root-ac06-001"],
        "member_stock_ids": ["000001.SZ", "600519.SH"],
        "scope_members_verified": True,
        "member_overrides": [],
        "source_asset_ref": "asset:m08:ac06-001",
        "source_version_ref": "ver:m08:ac06-001",
        "source_digest": _RH_SHA_SRC,
        "source_as_of": t_t1_eod.isoformat(),
        "source_cutoff_at": t_day_10.isoformat(),
        "root_member_mapping_ref": "map:root:ac06-001",
        "valid_from": "2026-12-03",
        "valid_to": None,
        **_rh_cmd_header("CMD_SCOPE", origin_cmd="cmd-s4-ac06-est",
                         origin_at=t_day_10),
    }
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY", version=v_reg,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[_est_reg_rec],
        companion_refs=[{"domain": "LIVE_SCOPE", "snapshot_version": v_scope}],
        command_refs=["cmd-s4-ac06-est"],
        revision=1, registry_entry_id="svr-s4-ac06-reg-1",
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="LIVE_SCOPE", version=v_scope,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[_est_scope_rec],
        companion_refs=[{"domain": "REGISTRY_LIVE_IDENTITY",
                         "snapshot_version": v_reg}],
        command_refs=["cmd-s4-ac06-est"],
        revision=10, registry_entry_id="svr-s4-ac06-scope-1",
    )
    v_reg2 = "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r2"
    v_scope2 = "cmd:iso:LIVE_SCOPE:2026-12-03:LIVE_SCOPE_LEDGER_AS_OF:r2"
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY", version=v_reg2,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[{
            **_est_reg_rec,
            **_rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-s4-ac06-est2",
                             origin_at=t_day_10),
        }],
        companion_refs=[{"domain": "LIVE_SCOPE", "snapshot_version": v_scope2}],
        command_refs=["cmd-s4-ac06-est2"],
        revision=2, registry_entry_id="svr-s4-ac06-reg-2",
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="LIVE_SCOPE", version=v_scope2,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[{
            **_est_scope_rec,
            **_rh_cmd_header("CMD_SCOPE", origin_cmd="cmd-s4-ac06-est2",
                             origin_at=t_day_10),
        }],
        companion_refs=[{"domain": "REGISTRY_LIVE_IDENTITY",
                         "snapshot_version": v_reg2}],
        command_refs=["cmd-s4-ac06-est2"],
        revision=11, registry_entry_id="svr-s4-ac06-scope-2",
    )
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-est2",
        command_kind="ESTABLISH_MAINLINE",
        target_domain="REGISTRY_LIVE_IDENTITY",
        pub_set_id="ps-s4-ac06-est2", receipt_id="acr-s4-ac06-est2",
        audit_id="ca-s4-ac06-est2", cmd_applied_at=t_day_10,
        produced_snapshot_refs=[
            ["REGISTRY_LIVE_IDENTITY", v_reg2],
            ["LIVE_SCOPE", v_scope2],
        ],
        domain_events=[
            {
                "domain_event_id": "de-s4-ac06-est2-reg",
                "snapshot_domain": "REGISTRY_LIVE_IDENTITY",
                "object_key": {"domain": "REGISTRY_LIVE_IDENTITY",
                               "parts": ["cmd-test-ac06-001"]},
                "event_kind": "REGISTRY_RECORD",
                "event_mutation_kind": "CREATED",
                "event_body": {"mainline_id": "cmd-test-ac06-001",
                               "identity_cycle_id": "cyc-ac06-001"},
            },
            {
                "domain_event_id": "de-s4-ac06-est2-scope",
                "snapshot_domain": "LIVE_SCOPE",
                "object_key": {"domain": "LIVE_SCOPE",
                               "parts": ["cmd-test-ac06-001"]},
                "event_kind": "SCOPE_RECORD",
                "event_mutation_kind": "CREATED",
                "event_body": {"mainline_id": "cmd-test-ac06-001",
                               "scope_version": "scope-ac06-v1"},
            },
        ],
    )

    # 2. REVOKE_ROLE producing SAME_DAY_ROLE_AS_OF_T (applicable: M11 only)
    v_sdrole = (
        "cmd:iso:SAME_DAY_ROLE_AS_OF_T:2026-12-03:"
        "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T:r1"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="SAME_DAY_ROLE_AS_OF_T", version=v_sdrole,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[],
        historical_records=[{
            "record_kind": "ROLE_TENURE",
            "role_record_id": "role-s4-ac06-rev1",
            "mainline_id": "cmd-test-ac06-001",
            "identity_cycle_id": "cyc-ac06-001",
            "stock_id": "600519.SH",
            "role_type": "FORMAL_LEADER",
            "valid_from": "2026-12-02",
            "valid_to": "2026-12-03",
            "effective_from": "2026-12-02",
            "revoked_or_replaced_trade_date": "2026-12-03",
            "revoked_cmd_applied_at": t_day_10.isoformat(),
            "ended_trade_date": None,
            "ended_cmd_applied_at": None,
            **_rh_cmd_header("CMD_ROLE", origin_cmd="cmd-s4-ac06-role-init",
                             origin_at=t_t1_eod, last_cmd="cmd-s4-ac06-role",
                             last_at=t_day_10),
        }],
        same_day_changes=[{
            "record_kind": "ROLE_CHANGE_EVENT",
            "role_change_event_id": "rc-s4-ac06-rev1",
            "change_kind": "REVOKE_ROLE",
            "mainline_id": "cmd-test-ac06-001",
            "identity_cycle_id": "cyc-ac06-001",
            "role_type": "FORMAL_LEADER",
            "old_stock_id": "600519.SH",
            "new_stock_id": None,
            "old_role_record_id": "role-s4-ac06-rev1",
            "new_role_record_id": None,
            "business_effective_date": "2026-12-03",
            "valid_from": "2026-12-02",
            "valid_to": "2026-12-03",
            "revoked_or_replaced_trade_date": "2026-12-03",
            "revoked_cmd_applied_at": t_day_10.isoformat(),
            "ended_trade_date": None,
            "ended_cmd_applied_at": None,
            "evidence_refs": ["ev:ac06:role-rev1"],
            **_rh_cmd_header("CMD_ROLE_CHANGE", origin_cmd="cmd-s4-ac06-role",
                             origin_at=t_day_10),
        }],
        same_day_refs=["role-s4-ac06-rev1"],
        contains_same_day=True,
        command_refs=["cmd-s4-ac06-role"],
        revision=1, registry_entry_id="svr-s4-ac06-sdrole-1",
    )
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-role",
        command_kind="REVOKE_ROLE", target_domain="SAME_DAY_ROLE_AS_OF_T",
        pub_set_id="ps-s4-ac06-role", receipt_id="acr-s4-ac06-role",
        audit_id="ca-s4-ac06-role", cmd_applied_at=t_day_10,
        produced_snapshot_refs=[["SAME_DAY_ROLE_AS_OF_T", v_sdrole]],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-role-rev1",
            "snapshot_domain": "SAME_DAY_ROLE_AS_OF_T",
            "object_key": {"domain": "SAME_DAY_ROLE_AS_OF_T",
                           "parts": ["cmd-test-ac06-001", "cyc-ac06-001",
                                     "FORMAL_LEADER"]},
            "event_kind": "ROLE_TENURE",
            "event_mutation_kind": "REVOKED",
            "event_body": {"role_record_id": "role-s4-ac06-rev1"},
        }],
    )

    # 3. EXIT_LIVE(CONFIRMED_FORMAL_FADE) producing FORMAL_FADE_CMD
    # (applicable: M11 + M14 only)
    v_fade = "cmd:iso:FORMAL_FADE_CMD:2026-12-03:FORMAL_FADE_LEDGER_AS_OF:r1"
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="FORMAL_FADE_CMD", version=v_fade,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[
            {
                "record_kind": "FADE_CONFIRMATION_EVENT",
                "fade_event_id": "fade-s4-ac06-001",
                "mainline_id": "cmd-test-ac06-002",
                "identity_cycle_id": "cyc-ac06-002",
                "business_effective_date": "2026-12-02",
                "candidate_asset_ref": "asset:m11:fade-ac06-001",
                "candidate_version_ref": "ver:m11:fade-ac06-001",
                "candidate_digest": _RH_SHA_SRC,
                "candidate_live_snapshot_version": v_reg,
                "candidate_scope_version": "scope-ac06-v1",
                "evidence_refs": ["ev:ac06:fade-001"],
                **_rh_cmd_header("CMD_FADE_CONFIRMATION",
                                 origin_cmd="cmd-s4-ac06-fade-conf",
                                 origin_at=t_t1_eod),
            },
            {
                "record_kind": "LIVE_EXIT_EVENT",
                "live_exit_event_id": "exit-s4-ac06-001",
                "mainline_id": "cmd-test-ac06-002",
                "identity_cycle_id": "cyc-ac06-002",
                "business_effective_date": "2026-12-03",
                "exit_basis_kind": "CONFIRMED_FORMAL_FADE",
                "related_fade_event_ref": "fade-s4-ac06-001",
                "evidence_refs": ["ev:ac06:exit-001"],
                **_rh_cmd_header("CMD_LIVE_EXIT",
                                 origin_cmd="cmd-s4-ac06-fade",
                                 origin_at=t_day_10),
            },
        ],
        command_refs=["cmd-s4-ac06-fade"],
        revision=1, registry_entry_id="svr-s4-ac06-fade-1",
    )
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-fade",
        command_kind="EXIT_LIVE", target_domain="FORMAL_FADE_CMD",
        pub_set_id="ps-s4-ac06-fade", receipt_id="acr-s4-ac06-fade",
        audit_id="ca-s4-ac06-fade", cmd_applied_at=t_day_10,
        produced_snapshot_refs=[["FORMAL_FADE_CMD", v_fade]],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-fade-exit",
            "snapshot_domain": "FORMAL_FADE_CMD",
            "object_key": {"domain": "FORMAL_FADE_CMD",
                           "parts": ["cmd-test-ac06-002", "cyc-ac06-002"]},
            "event_kind": "LIVE_EXIT_EVENT",
            "event_mutation_kind": "CREATED",
            "event_body": {"live_exit_event_id": "exit-s4-ac06-001"},
        }],
    )

    # 4. T-1 PRIOR_ROLE_T_MINUS_1 production result set (M10 + M11 + M14)
    v_prior_role = (
        "cmd:iso:PRIOR_ROLE_T_MINUS_1:2026-12-03:T_MINUS_1_PRIOR_ANCHOR:r1"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="PRIOR_ROLE_T_MINUS_1", version=v_prior_role,
        trade_date=t_day, ledger_as_of=t_t1_eod, cutoff_at=t_t1_eod,
        origin_kind="LEDGER_AS_OF_DERIVATION",
        records=[{
            "record_kind": "ROLE_TENURE",
            "role_record_id": "role-s4-ac06-t1-01",
            "mainline_id": "cmd-test-ac06-001",
            "identity_cycle_id": "cyc-ac06-001",
            "stock_id": "600519.SH",
            "role_type": "FORMAL_LEADER",
            "valid_from": "2026-12-01",
            "valid_to": None,
            "effective_from": "2026-12-01",
            "revoked_or_replaced_trade_date": None,
            "revoked_cmd_applied_at": None,
            "ended_trade_date": None,
            "ended_cmd_applied_at": None,
            **_rh_cmd_header("CMD_ROLE", origin_cmd="cmd-s4-ac06-role-t0",
                             origin_at=t0_init),
        }],
        contains_same_day=False,
        command_refs=[],
        authorization_refs=["ra-mx-0001"],
        run_manifest_ref="rm-mx-0001",
        revision=1, registry_entry_id="svr-s4-ac06-prole-1",
    )
    mfx._put(mfx.CE, "snapshot_production_result_set_ledger", "result_set_id", {
        "result_set_id": "sprs-s4-ac06-prior-role",
        "environment_binding_digest": env,
        "production_kind": "DERIVATION",
        "manifest_ref": "rm-mx-0001",
        "manifest_digest": hashlib.sha256(b"ac06:rm:prole").hexdigest(),
        "authorization_ref": "ra-mx-0001",
        "produced_snapshot_refs": Json([["PRIOR_ROLE_T_MINUS_1", v_prior_role]]),
        "production_registration_refs": Json(["spreg-mx-0001"]),
        "companion_bindings": Json([]),
        "ledger_as_of": t_t1_eod,
        "assembled_at": t_t1_eod,
        "in_tx_readback_checklist_digest":
            hashlib.sha256(b"ac06:chk:prole").hexdigest(),
        "result_set_digest": hashlib.sha256(b"ac06:sprs:prole").hexdigest(),
    })

    # 5. ANNOTATE_MAINLINE producing FORMAL_ANNOTATION (honestly () adapters)
    v_anno = (
        "cmd:iso:FORMAL_ANNOTATION:2026-12-03:"
        "FORMAL_ANNOTATION_LEDGER_AS_OF:r1"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="FORMAL_ANNOTATION", version=v_anno,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[{
            "record_kind": "MAINLINE_ANNOTATION",
            "annotation_id": "anno-s4-ac06-001",
            "mainline_id": "cmd-test-ac06-001",
            "identity_cycle_id": "cyc-ac06-001",
            "annotation_kind": "OBSERVATION",
            "business_effective_date": "2026-12-03",
            "evidence_refs": ["ev:ac06:anno-001"],
            "proposal_ref": "pr-iso-sys-0001",
            "proposal_digest": _RH_SHA_SRC,
            **_rh_cmd_header("CMD_FORMAL_ANNOTATION",
                             origin_cmd="cmd-s4-ac06-anno",
                             origin_at=t_day_10),
        }],
        command_refs=["cmd-s4-ac06-anno"],
        revision=1, registry_entry_id="svr-s4-ac06-anno-1",
    )
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-anno",
        command_kind="ANNOTATE_MAINLINE", target_domain="FORMAL_ANNOTATION",
        pub_set_id="ps-s4-ac06-anno", receipt_id="acr-s4-ac06-anno",
        audit_id="ca-s4-ac06-anno", cmd_applied_at=t_day_10,
        produced_snapshot_refs=[["FORMAL_ANNOTATION", v_anno]],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-anno-1",
            "snapshot_domain": "FORMAL_ANNOTATION",
            "object_key": {"domain": "FORMAL_ANNOTATION",
                           "parts": ["cmd-test-ac06-001", "cyc-ac06-001"]},
            "event_kind": "MAINLINE_ANNOTATION",
            "event_mutation_kind": "CREATED",
            "event_body": {"annotation_id": "anno-s4-ac06-001"},
        }],
    )

    # 6. Structural ST5 negative: registry digest mismatch on LIVE_SCOPE
    v_bad_st5 = "cmd:iso:LIVE_SCOPE:2026-12-03:LIVE_SCOPE_LEDGER_AS_OF:r99"
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="LIVE_SCOPE", version=v_bad_st5,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[{
            **_est_scope_rec,
            "mainline_id": "cmd-test-ac06-bad",
            "scope_version": "scope-ac06-bad",
            "member_stock_ids": ["600519.SH"],
            "member_root_ids": ["root-ac06-bad"],
            **_rh_cmd_header("CMD_SCOPE", origin_cmd="cmd-s4-ac06-bad-st5",
                             origin_at=t_day_10),
        }],
        command_refs=["cmd-s4-ac06-bad-st5"],
        revision=99, registry_entry_id="svr-s4-ac06-bad-st5",
        tamper_registry_digest=True,
    )
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-bad-st5",
        command_kind="ESTABLISH_MAINLINE", target_domain="LIVE_SCOPE",
        pub_set_id="ps-s4-ac06-bad-st5", receipt_id="acr-s4-ac06-bad-st5",
        audit_id="ca-s4-ac06-bad-st5", cmd_applied_at=t_day_10,
        produced_snapshot_refs=[["LIVE_SCOPE", v_bad_st5]],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-bad-st5",
            "snapshot_domain": "LIVE_SCOPE",
            "object_key": {"domain": "LIVE_SCOPE",
                           "parts": ["cmd-test-ac06-bad"]},
            "event_kind": "SCOPE_RECORD",
            "event_mutation_kind": "CREATED",
            "event_body": {"scope_version": "scope-ac06-bad"},
        }],
    )

    # 7. CMD-R12a G14 audit fail-closed target command
    v_r12a = (
        "cmd:iso:FORMAL_ANNOTATION:2026-12-03:"
        "FORMAL_ANNOTATION_LEDGER_AS_OF:r2"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="FORMAL_ANNOTATION", version=v_r12a,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_day_cut,
        origin_kind="COMMAND",
        records=[{
            "record_kind": "MAINLINE_ANNOTATION",
            "annotation_id": "anno-s4-ac06-r12a",
            "mainline_id": "cmd-test-ac06-001",
            "identity_cycle_id": "cyc-ac06-001",
            "annotation_kind": "OBSERVATION",
            "business_effective_date": "2026-12-03",
            "evidence_refs": ["ev:ac06:r12a"],
            "proposal_ref": "pr-iso-sys-0001",
            "proposal_digest": _RH_SHA_SRC,
            **_rh_cmd_header("CMD_FORMAL_ANNOTATION",
                             origin_cmd="cmd-s4-ac06-r12a",
                             origin_at=t_day_10),
        }],
        command_refs=["cmd-s4-ac06-r12a"],
        revision=2, registry_entry_id="svr-s4-ac06-r12a",
    )
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-r12a",
        command_kind="ANNOTATE_MAINLINE", target_domain="FORMAL_ANNOTATION",
        pub_set_id="ps-s4-ac06-r12a", receipt_id="acr-s4-ac06-r12a",
        audit_id="ca-s4-ac06-r12a", cmd_applied_at=t_day_10,
        produced_snapshot_refs=[["FORMAL_ANNOTATION", v_r12a]],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-r12a",
            "snapshot_domain": "FORMAL_ANNOTATION",
            "object_key": {"domain": "FORMAL_ANNOTATION",
                           "parts": ["cmd-test-ac06-r12a"]},
            "event_kind": "MAINLINE_ANNOTATION",
            "event_mutation_kind": "CREATED",
            "event_body": {"annotation_id": "anno-s4-ac06-r12a"},
        }],
    )

    # 8. Pure-ledger pool commands + InitializationBaseline + CMD-R13
    # historical T-1 ACTIVE_POOL_T_MINUS_1 snapshot
    v_pool_init = (
        "cmd:iso:ACTIVE_POOL_T_MINUS_1:2026-12-02:T_MINUS_1_POOL_BASELINE:r0"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="ACTIVE_POOL_T_MINUS_1", version=v_pool_init,
        trade_date=date(2026, 12, 2), ledger_as_of=t0_init, cutoff_at=t0_init,
        origin_kind="INITIALIZATION", records=[], contains_same_day=False,
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=1,
        registry_entry_id="svr-s4-ac06-pool-init",
    )

    qkey_p1 = {
        "stock_id": "600519.SH",
        "domain_type": "MAINLINE",
        "domain_id": "cmd-test-ac06-001",
        "path_id": "PATH_GENE",
    }
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-pool-p1",
        command_kind="ADMIT_POOL_QUALIFICATION",
        target_domain="ACTIVE_POOL_T_MINUS_1",
        pub_set_id="ps-s4-ac06-pool-p1", receipt_id="acr-s4-ac06-pool-p1",
        audit_id="ca-s4-ac06-pool-p1", cmd_applied_at=t_t1_p1,
        produced_snapshot_refs=[],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-pool-p1",
            "snapshot_domain": "ACTIVE_POOL_T_MINUS_1",
            "object_key": {"domain": "ACTIVE_POOL_T_MINUS_1",
                           "parts": ["600519.SH", "MAINLINE",
                                     "cmd-test-ac06-001", "PATH_GENE"]},
            "event_kind": "POOL_QUALIFICATION_RECORD",
            "event_mutation_kind": "CREATED",
            "event_body": {
                "record_kind": "POOL_QUALIFICATION_RECORD",
                "qualification_segment_id": "seg-s4-ac06-p1",
                "previous_qualification_segment_id": None,
                "qualification_key": qkey_p1,
                "entry_trade_date": "2026-12-02",
                "admitted_trade_date": "2026-12-02",
                "origin_attribution": "m11:e1:ac06-p1",
                "related_observation_ref": None,
                "scope_version_ref": "scope-ac06-v1",
                "identity_cycle_id": "cyc-ac06-001",
                "registry_identity_ref": v_reg,
                "is_effective": True,
                **_rh_cmd_header("CMD_POOL", origin_cmd="cmd-s4-ac06-pool-p1",
                                 origin_at=t_t1_p1),
            },
        }],
    )

    # Historical T-1 ACTIVE_POOL_T_MINUS_1 snapshot at t1 (before P2 exit)
    # for CMD-R13 G11 historical ledger-as-of reduction proof.
    v_pool_hist = (
        "cmd:iso:ACTIVE_POOL_T_MINUS_1:2026-12-03:T_MINUS_1_POOL_BASELINE:r1"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="ACTIVE_POOL_T_MINUS_1", version=v_pool_hist,
        trade_date=t_day, ledger_as_of=t_t1_p1, cutoff_at=t_t1_p1,
        origin_kind="LEDGER_AS_OF_DERIVATION",
        records=[{
            "record_kind": "POOL_QUALIFICATION_RECORD",
            "qualification_segment_id": "seg-s4-ac06-p1",
            "previous_qualification_segment_id": None,
            "qualification_key": qkey_p1,
            "entry_trade_date": "2026-12-02",
            "admitted_trade_date": "2026-12-02",
            "origin_attribution": "m11:e1:ac06-p1",
            "related_observation_ref": None,
            "scope_version_ref": "scope-ac06-v1",
            "identity_cycle_id": "cyc-ac06-001",
            "registry_identity_ref": v_reg,
            "is_effective": True,
            **_rh_cmd_header("CMD_POOL", origin_cmd="cmd-s4-ac06-pool-p1",
                             origin_at=t_t1_p1),
        }],
        contains_same_day=False, command_refs=[],
        authorization_refs=["ra-mx-0001"], run_manifest_ref="rm-mx-0001",
        revision=1, registry_entry_id="svr-s4-ac06-pool-hist",
    )
    mfx._put(mfx.CE, "snapshot_production_result_set_ledger", "result_set_id", {
        "result_set_id": "sprs-s4-ac06-hist-pool",
        "environment_binding_digest": env,
        "production_kind": "DERIVATION",
        "manifest_ref": "rm-mx-0001",
        "manifest_digest": hashlib.sha256(b"ac06:rm:hpool").hexdigest(),
        "authorization_ref": "ra-mx-0001",
        "produced_snapshot_refs": Json([["ACTIVE_POOL_T_MINUS_1", v_pool_hist]]),
        "production_registration_refs": Json(["spreg-mx-0001"]),
        "companion_bindings": Json([]),
        "ledger_as_of": t_t1_p1,
        "assembled_at": t_t1_p1,
        "in_tx_readback_checklist_digest":
            hashlib.sha256(b"ac06:chk:hpool").hexdigest(),
        "result_set_digest": hashlib.sha256(b"ac06:sprs:hpool").hexdigest(),
    })

    # P2 EXIT_POOL_QUALIFICATION at t2 > t1 (exits seg-s4-ac06-p1)
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-pool-p2",
        command_kind="EXIT_POOL_QUALIFICATION",
        target_domain="ACTIVE_POOL_T_MINUS_1",
        pub_set_id="ps-s4-ac06-pool-p2", receipt_id="acr-s4-ac06-pool-p2",
        audit_id="ca-s4-ac06-pool-p2", cmd_applied_at=t_t1_p2,
        produced_snapshot_refs=[],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-pool-p2",
            "snapshot_domain": "ACTIVE_POOL_T_MINUS_1",
            "object_key": {"domain": "ACTIVE_POOL_T_MINUS_1",
                           "parts": ["600519.SH", "MAINLINE",
                                     "cmd-test-ac06-001", "PATH_GENE"]},
            "event_kind": "POOL_EXIT_EVENT",
            "event_mutation_kind": "EXITED",
            "event_body": {
                "target_qualification_segment_id": "seg-s4-ac06-p1",
                "qualification_key": qkey_p1,
                "exit_reason": "EXIT_RECOMMENDED_MA10_BREAK",
            },
        }],
    )

    # P3 ADMIT_POOL_QUALIFICATION at t3 (matching ActivePoolSegmentProjection)
    qkey_p3 = {
        "stock_id": "000001.SZ",
        "domain_type": "MAINLINE",
        "domain_id": "cmd-test-ac06-001",
        "path_id": "PATH_STRONG_TREND",
    }
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-pool-p3",
        command_kind="ADMIT_POOL_QUALIFICATION",
        target_domain="ACTIVE_POOL_T_MINUS_1",
        pub_set_id="ps-s4-ac06-pool-p3", receipt_id="acr-s4-ac06-pool-p3",
        audit_id="ca-s4-ac06-pool-p3", cmd_applied_at=t_day_10,
        produced_snapshot_refs=[],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-pool-p3",
            "snapshot_domain": "ACTIVE_POOL_T_MINUS_1",
            "object_key": {"domain": "ACTIVE_POOL_T_MINUS_1",
                           "parts": ["000001.SZ", "MAINLINE",
                                     "cmd-test-ac06-001",
                                     "PATH_STRONG_TREND"]},
            "event_kind": "POOL_QUALIFICATION_RECORD",
            "event_mutation_kind": "CREATED",
            "event_body": {
                "record_kind": "POOL_QUALIFICATION_RECORD",
                "qualification_segment_id": "seg-s4-ac06-p3",
                "previous_qualification_segment_id": None,
                "qualification_key": qkey_p3,
                "entry_trade_date": "2026-12-03",
                "admitted_trade_date": "2026-12-03",
                "origin_attribution": "m11:e1:ac06-p3",
                "related_observation_ref": None,
                "scope_version_ref": "scope-ac06-v1",
                "identity_cycle_id": "cyc-ac06-001",
                "registry_identity_ref": v_reg,
                "is_effective": True,
                **_rh_cmd_header("CMD_POOL", origin_cmd="cmd-s4-ac06-pool-p3",
                                 origin_at=t_day_10),
            },
        }],
    )
    mfx._put(mfx.CE, "active_pool_segment_projection", "active_segment_id", {
        "environment_binding_digest": env,
        "snapshot_domain": "ACTIVE_POOL_T_MINUS_1",
        "qualification_key": Json(qkey_p3),
        "active_segment_id": "seg-s4-ac06-p3",
        "identity_cycle_id": "cyc-ac06-001",
        "last_command_id": "cmd-s4-ac06-pool-p3",
        "last_maintenance_ref": "maint:ac06:p3",
        "maintenance_kind": "COMMAND_APPLIED",
        "updated_at": t_day_10,
    })

    return {
        "trade_date": t_day,
        "closed_date": t_closed,
        "cutoff_at": t_day_cut,
        "t_t1_p1": t_t1_p1,
        "t_t1_p2": t_t1_p2,
        "t_t1_eod": t_t1_eod,
        "t_day_10": t_day_10,
        "t_day_11": t_day_11,
        "v_reg": v_reg,
        "v_scope": v_scope,
        "v_sdrole": v_sdrole,
        "v_fade": v_fade,
        "v_prior_role": v_prior_role,
        "v_anno": v_anno,
        "v_bad_st5": v_bad_st5,
        "v_r12a": v_r12a,
        "v_pool_hist": v_pool_hist,
    }


def _seed_ac06_pool_p4_drift(mfx, env: str, t_day_11: datetime) -> dict:
    """Seed P4 ADMIT_POOL_QUALIFICATION at latest watermark t4 > t3
    WITHOUT inserting seg-s4-ac06-p4 into ActivePoolSegmentProjection
    (real same-watermark drift fixture for CMD-R16b)."""
    qkey_p4 = {
        "stock_id": "600036.SH",
        "domain_type": "MAINLINE",
        "domain_id": "cmd-test-ac06-001",
        "path_id": "PATH_GENE",
    }
    _seed_ac06_command_commit(
        mfx, env=env, command_id="cmd-s4-ac06-pool-p4",
        command_kind="ADMIT_POOL_QUALIFICATION",
        target_domain="ACTIVE_POOL_T_MINUS_1",
        pub_set_id="ps-s4-ac06-pool-p4", receipt_id="acr-s4-ac06-pool-p4",
        audit_id="ca-s4-ac06-pool-p4", cmd_applied_at=t_day_11,
        produced_snapshot_refs=[],
        domain_events=[{
            "domain_event_id": "de-s4-ac06-pool-p4",
            "snapshot_domain": "ACTIVE_POOL_T_MINUS_1",
            "object_key": {"domain": "ACTIVE_POOL_T_MINUS_1",
                           "parts": ["600036.SH", "MAINLINE",
                                     "cmd-test-ac06-001", "PATH_GENE"]},
            "event_kind": "POOL_QUALIFICATION_RECORD",
            "event_mutation_kind": "CREATED",
            "event_body": {
                "record_kind": "POOL_QUALIFICATION_RECORD",
                "qualification_segment_id": "seg-s4-ac06-p4",
                "previous_qualification_segment_id": None,
                "qualification_key": qkey_p4,
                "entry_trade_date": "2026-12-03",
                "admitted_trade_date": "2026-12-03",
                "origin_attribution": "m11:e1:ac06-p4",
                "related_observation_ref": None,
                "scope_version_ref": "scope-ac06-v1",
                "identity_cycle_id": "cyc-ac06-001",
                "registry_identity_ref": "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r1",
                "is_effective": True,
                **_rh_cmd_header("CMD_POOL", origin_cmd="cmd-s4-ac06-pool-p4",
                                 origin_at=t_day_11),
            },
        }],
    )
    return qkey_p4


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
        binding = identity.derive_binding(
            admin, run_scope=run_scope, env_tag="iso",
            role_prefix=identity.ENV_ROLE_PREFIXES["iso"],
            credential_file=identity.ENV_PGPASSFILES["iso"])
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
    fixture_date = matrix._FIXTURE_EPOCH.date()
    svr_live_admin = _admin_svr_count(dbname, "LIVE_SCOPE", fixture_date)
    svr_reg_admin = _admin_svr_count(
        dbname, "REGISTRY_LIVE_IDENTITY", fixture_date)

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

    # =====================================================================
    # Segment 3: AC-06 post-commit readback consumption leg (Contract L389,
    # Design SS7.10 / SS8.1.1 / SS9.11 G01-G14 / SS13.8 CMD-R01a-R19b)
    # =====================================================================
    cal_port = build_m01_calendar_port()
    ac_fx = _seed_ac06_chain(dbname, mfx, env)
    t_day = ac_fx["trade_date"]
    t_cut = ac_fx["cutoff_at"]

    # 3.1 ESTABLISH_MAINLINE -> per-domain SNAPSHOT_READBACK
    # (REGISTRY_LIVE_IDENTITY + LIVE_SCOPE; applicable: M09/M10/M11/M14)
    est_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-est2", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-est", correlation_id="corr-s4-ac06-est",
        run_scope=run_scope, calendar_port=cal_port,
    )
    est_rows = _admin_pcr_rows(dbname, publication_set_ref="ps-s4-ac06-est2")
    est_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for o in est_outcomes for aid in o.audit_ids
    ]
    est_consumers = {
        o.target_domain: tuple(a.consumer for a in o.adapter_results)
        for o in est_outcomes
    }
    est_gate_ok = all(
        ac06.check_post_commit_consumption_gate(
            dbname, consumer_pid=M12, env_kind="ISOLATED",
            target_domain=dom, publication_set_ref="ps-s4-ac06-est2",
            run_scope=run_scope,
        ).status == "ALLOWED"
        for dom in ("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE")
    )
    step(
        "ac06_snapshot_readback_establish_live_scope",
        len(est_outcomes) == 2
        and len(est_rows) == 2
        and all(
            o.readback_kind == "SNAPSHOT_READBACK"
            and o.readback_status == "VERIFIED"
            and len(o.snapshot_refs) == 1
            and o.snapshot_refs[0][0] == o.target_domain
            and o.verified_ledger_as_of == ac_fx["t_day_10"]
            and o.reduction_preview_digest is None
            and all(a.status == "VERIFIED" for a in o.adapter_results)
            for o in est_outcomes
        )
        and est_consumers["REGISTRY_LIVE_IDENTITY"]
        == ("M09", "M10", "M11", "M14")
        and est_consumers["LIVE_SCOPE"] == ("M09", "M10", "M11", "M14")
        and all(_recompute_pcr_digest_matches(r, env) for r in est_rows)
        and all(r[12] is None for r in est_rows)
        and len(est_audits) >= 2
        and all(a is not None and a["auth_decision"] == "ALLOWED"
                and a["verified_caller_principal_id"] == M12
                for a in est_audits)
        and est_gate_ok,
        f"AC-06 SNAPSHOT_READBACK (ESTABLISH_MAINLINE): 2 per-domain "
        f"VERIFIED rows (REGISTRY_LIVE_IDENTITY + LIVE_SCOPE), "
        f"reduction_preview_digest=None, 17-key record_digest recomputed OK, "
        f"applicable real adapters={est_consumers}, AuditAccessRecord "
        f"landed={len(est_audits)} (CMD_AUDIT_READER readback ALLOWED)",
    )

    # 3.2 REVOKE_ROLE -> SAME_DAY_ROLE_AS_OF_T (applicable: M11 only)
    role_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-role", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-role", correlation_id="corr-s4-ac06-role",
        run_scope=run_scope, calendar_port=cal_port,
    )
    role_rows = _admin_pcr_rows(dbname, publication_set_ref="ps-s4-ac06-role")
    role_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in role_outcomes[0].audit_ids
    ]
    step(
        "ac06_snapshot_readback_same_day_role_m11",
        len(role_outcomes) == 1
        and len(role_rows) == 1
        and role_outcomes[0].readback_kind == "SNAPSHOT_READBACK"
        and role_outcomes[0].readback_status == "VERIFIED"
        and role_outcomes[0].target_domain == "SAME_DAY_ROLE_AS_OF_T"
        and role_outcomes[0].snapshot_refs
        == (("SAME_DAY_ROLE_AS_OF_T", ac_fx["v_sdrole"]),)
        and role_outcomes[0].reduction_preview_digest is None
        and tuple(a.consumer for a in role_outcomes[0].adapter_results)
        == ("M11",)
        and role_outcomes[0].adapter_results[0].status == "VERIFIED"
        and _recompute_pcr_digest_matches(role_rows[0], env)
        and len(role_audits) == 1
        and role_audits[0] is not None
        and role_audits[0]["auth_decision"] == "ALLOWED",
        f"AC-06 SNAPSHOT_READBACK (SAME_DAY_ROLE_AS_OF_T): VERIFIED via "
        f"applicable adapter M11 only "
        f"({role_outcomes[0].adapter_results[0].detail}); M09/M10/M14 not "
        f"forced; AuditAccessRecord {role_audits[0]['audit_id']} persisted",
    )

    # 3.3 EXIT_LIVE(CONFIRMED_FORMAL_FADE) -> FORMAL_FADE_CMD (M11 + M14 only)
    fade_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-fade", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-fade", correlation_id="corr-s4-ac06-fade",
        run_scope=run_scope, calendar_port=cal_port,
    )
    fade_rows = _admin_pcr_rows(dbname, publication_set_ref="ps-s4-ac06-fade")
    fade_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in fade_outcomes[0].audit_ids
    ]
    step(
        "ac06_snapshot_readback_formal_fade_m11_m14",
        len(fade_outcomes) == 1
        and len(fade_rows) == 1
        and fade_outcomes[0].readback_kind == "SNAPSHOT_READBACK"
        and fade_outcomes[0].readback_status == "VERIFIED"
        and fade_outcomes[0].target_domain == "FORMAL_FADE_CMD"
        and fade_outcomes[0].reduction_preview_digest is None
        and tuple(a.consumer for a in fade_outcomes[0].adapter_results)
        == ("M11", "M14")
        and all(a.status == "VERIFIED"
                for a in fade_outcomes[0].adapter_results)
        and _recompute_pcr_digest_matches(fade_rows[0], env)
        and len(fade_audits) == 1
        and fade_audits[0] is not None
        and fade_audits[0]["auth_decision"] == "ALLOWED",
        f"AC-06 SNAPSHOT_READBACK (FORMAL_FADE_CMD): VERIFIED via "
        f"applicable adapters M11 + M14 only (M09/M10 not forced); "
        f"AuditAccessRecord {fade_audits[0]['audit_id']} persisted",
    )

    # 3.4 T-1 PRIOR_ROLE_T_MINUS_1 production result set (M10 + M11 + M14)
    prole_outcomes = ac06.verify_production_result_set_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        production_result_set_id="sprs-s4-ac06-prior-role",
        trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-prole", correlation_id="corr-s4-ac06-prole",
        run_scope=run_scope, calendar_port=cal_port,
    )
    prole_rows = _admin_pcr_rows(
        dbname, production_result_set_ref="sprs-s4-ac06-prior-role")
    prole_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in prole_outcomes[0].audit_ids
    ]
    step(
        "ac06_snapshot_readback_prior_role_t1_m10_m11_m14",
        len(prole_outcomes) == 1
        and len(prole_rows) == 1
        and prole_outcomes[0].readback_kind == "SNAPSHOT_READBACK"
        and prole_outcomes[0].readback_status == "VERIFIED"
        and prole_outcomes[0].target_domain == "PRIOR_ROLE_T_MINUS_1"
        and prole_outcomes[0].verified_ledger_as_of == ac_fx["t_t1_eod"]
        and prole_outcomes[0].reduction_preview_digest is None
        and prole_rows[0][3] is None and prole_rows[0][4] is None
        and prole_rows[0][5] == "sprs-s4-ac06-prior-role"
        and tuple(a.consumer for a in prole_outcomes[0].adapter_results)
        == ("M10", "M11", "M14")
        and all(a.status == "VERIFIED"
                for a in prole_outcomes[0].adapter_results)
        and _recompute_pcr_digest_matches(prole_rows[0], env)
        and len(prole_audits) == 1
        and prole_audits[0] is not None
        and prole_audits[0]["auth_decision"] == "ALLOWED",
        f"AC-06 SNAPSHOT_READBACK (PRIOR_ROLE_T_MINUS_1 T-1 derivation): "
        f"VERIFIED via applicable adapters M10 + M11 + M14 only (M09 not "
        f"forced); production_result_set_ref bound with receipt/pubset NULL; "
        f"AuditAccessRecord {prole_audits[0]['audit_id']} persisted",
    )

    # 3.5 ANNOTATE_MAINLINE -> FORMAL_ANNOTATION (honestly () adapters,
    # G01-G14 + AuditAccessRecord + PostCommitReadbackRecord verified)
    anno_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-anno", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-anno", correlation_id="corr-s4-ac06-anno",
        run_scope=run_scope, calendar_port=cal_port,
    )
    anno_rows = _admin_pcr_rows(dbname, publication_set_ref="ps-s4-ac06-anno")
    anno_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in anno_outcomes[0].audit_ids
    ]
    step(
        "ac06_snapshot_readback_formal_annotation_gate_only",
        len(anno_outcomes) == 1
        and len(anno_rows) == 1
        and anno_outcomes[0].readback_kind == "SNAPSHOT_READBACK"
        and anno_outcomes[0].readback_status == "VERIFIED"
        and anno_outcomes[0].target_domain == "FORMAL_ANNOTATION"
        and anno_outcomes[0].reduction_preview_digest is None
        and anno_outcomes[0].adapter_results == ()
        and _recompute_pcr_digest_matches(anno_rows[0], env)
        and len(anno_audits) == 1
        and anno_audits[0] is not None
        and anno_audits[0]["auth_decision"] == "ALLOWED",
        f"AC-06 SNAPSHOT_READBACK (FORMAL_ANNOTATION): G01-G14 + "
        f"AuditAccessRecord {anno_audits[0]['audit_id']} + "
        f"PostCommitReadbackRecord VERIFIED; applicable consumer adapters="
        f"() honestly disclosed (IF-11 FormalAnnotationReadResult not yet "
        f"in frozen M12/M14 contracts, zero fabricated adapter)",
    )

    # 3.6 Pure-ledger ADMIT_POOL_QUALIFICATION on-time LEDGER_ONLY_READBACK
    # (P3 is at t_latest on fresh Run 1; on Run 2 P4 is already present and
    # P3's already-landed VERIFIED record is idempotently reused).
    p3_existing_before = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-pool-p3")
    p3_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-pool-p3", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-p3", correlation_id="corr-s4-ac06-p3",
        run_scope=run_scope, calendar_port=cal_port,
    )
    p3_rows = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-pool-p3")
    p3_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in p3_outcomes[0].audit_ids
    ]
    p3_on_time_first_run = (
        len(p3_existing_before) == 0
        and p3_outcomes[0].reused is False
        and p3_outcomes[0].diagnostics == ()
    )
    p3_idempotent_rerun = (
        len(p3_existing_before) == 1
        and p3_outcomes[0].reused is True
    )
    step(
        "ac06_ledger_only_readback_ontime_verified",
        len(p3_outcomes) == 1
        and len(p3_rows) == 1
        and p3_outcomes[0].readback_kind == "LEDGER_ONLY_READBACK"
        and p3_outcomes[0].readback_status == "VERIFIED"
        and p3_outcomes[0].snapshot_refs == ()
        and p3_outcomes[0].verified_ledger_as_of == ac_fx["t_day_10"]
        and p3_outcomes[0].verified_ledger_event_refs
        == ("de-s4-ac06-pool-p3",)
        and type(p3_outcomes[0].reduction_preview_digest) is str
        and len(p3_outcomes[0].reduction_preview_digest) == 64
        and _recompute_pcr_digest_matches(p3_rows[0], env)
        and (p3_on_time_first_run or p3_idempotent_rerun)
        and len(p3_audits) == 1
        and p3_audits[0] is not None
        and p3_audits[0]["auth_decision"] == "ALLOWED",
        f"AC-06 LEDGER_ONLY_READBACK (ADMIT_POOL P3): snapshot_refs=(), "
        f"verified_ledger_as_of==cmd_applied_at, "
        f"verified_ledger_event_refs=('de-s4-ac06-pool-p3',), "
        f"reduction_preview_digest={p3_outcomes[0].reduction_preview_digest[:12]}..., "
        f"mode={'first-run-ontime-projection-checked' if p3_on_time_first_run else 'rerun-idempotent-reuse'}, "
        f"AuditAccessRecord {p3_audits[0]['audit_id']} persisted",
    )

    # 3.7 Late LEDGER_ONLY_READBACK (CMD-R16a): P1 (ADMIT) at t1 and P2
    # (EXIT) at t2 > t1 (both < t_latest); late readback judges strictly
    # by each receipt watermark's full ledger reduction and discloses
    # PROJECTION_CHECK_SKIPPED_SUPERSEDED_BY_NEWER_LEDGER_WATERMARK.
    p1_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-pool-p1", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-p1-late", correlation_id="corr-s4-ac06-p1-late",
        run_scope=run_scope, calendar_port=cal_port,
    )
    p1_rows = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-pool-p1")
    p1_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in p1_outcomes[0].audit_ids
    ]
    p1_diag_codes = [d.code for d in p1_outcomes[0].diagnostics]
    p2_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-pool-p2", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-p2-exit", correlation_id="corr-s4-ac06-p2-exit",
        run_scope=run_scope, calendar_port=cal_port,
    )
    p2_rows = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-pool-p2")
    p2_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in p2_outcomes[0].audit_ids
    ]
    p2_diag_codes = [d.code for d in p2_outcomes[0].diagnostics]
    step(
        "ac06_ledger_only_readback_late_superseded_verified",
        len(p1_outcomes) == 1
        and len(p1_rows) == 1
        and p1_outcomes[0].readback_kind == "LEDGER_ONLY_READBACK"
        and p1_outcomes[0].readback_status == "VERIFIED"
        and p1_outcomes[0].snapshot_refs == ()
        and p1_outcomes[0].verified_ledger_as_of == ac_fx["t_t1_p1"]
        and p1_outcomes[0].verified_ledger_event_refs
        == ("de-s4-ac06-pool-p1",)
        and type(p1_outcomes[0].reduction_preview_digest) is str
        and len(p1_outcomes[0].reduction_preview_digest) == 64
        and ac06.PROJECTION_SKIP_CODE in p1_diag_codes
        and _recompute_pcr_digest_matches(p1_rows[0], env)
        and len(p1_audits) == 1
        and p1_audits[0] is not None
        and p1_audits[0]["auth_decision"] == "ALLOWED"
        and len(p2_outcomes) == 1
        and len(p2_rows) == 1
        and p2_outcomes[0].readback_kind == "LEDGER_ONLY_READBACK"
        and p2_outcomes[0].readback_status == "VERIFIED"
        and p2_outcomes[0].snapshot_refs == ()
        and p2_outcomes[0].verified_ledger_as_of == ac_fx["t_t1_p2"]
        and p2_outcomes[0].verified_ledger_event_refs
        == ("de-s4-ac06-pool-p2",)
        and p2_outcomes[0].reduction_preview_digest
        != p1_outcomes[0].reduction_preview_digest
        and ac06.PROJECTION_SKIP_CODE in p2_diag_codes
        and _recompute_pcr_digest_matches(p2_rows[0], env)
        and len(p2_audits) == 1
        and p2_audits[0] is not None
        and p2_audits[0]["auth_decision"] == "ALLOWED",
        f"CMD-R16a late LEDGER_ONLY_READBACK (ADMIT P1 at t1 + EXIT P2 at "
        f"t2 < t_latest): both VERIFIED via watermark full ledger reduction "
        f"(snapshot_refs=(), distinct previews, not falsely BLOCKED by "
        f"evolved projection), diagnostics={p1_diag_codes}, "
        f"AuditAccessRecord {p1_audits[0]['audit_id']} & "
        f"{p2_audits[0]['audit_id']} persisted",
    )

    # 3.8 Same-watermark projection drift (CMD-R16b): seed P4 at latest
    # watermark t4 WITHOUT seg-s4-ac06-p4 in ActivePoolSegmentProjection ->
    # lands PostCommitReadbackRecord(LEDGER_ONLY_READBACK, BLOCKED), leaves
    # committed history intact, blocks consumption for P4 scope.
    qkey_p4 = _seed_ac06_pool_p4_drift(mfx, env, ac_fx["t_day_11"])
    p4_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-pool-p4", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-p4-drift", correlation_id="corr-s4-ac06-p4-drift",
        run_scope=run_scope, calendar_port=cal_port,
    )
    p4_rows = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-pool-p4")
    p4_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in p4_outcomes[0].audit_ids
    ]
    p4_gate = ac06.check_post_commit_consumption_gate(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        target_domain="ACTIVE_POOL_T_MINUS_1",
        publication_set_ref="ps-s4-ac06-pool-p4", run_scope=run_scope,
    )
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM cmd_core.domain_event_ledger "
                "WHERE domain_event_id = 'de-s4-ac06-pool-p4'")
            p4_event_still_present = int(cur.fetchone()[0]) == 1
    finally:
        conn.close()
    step(
        "ac06_ledger_only_readback_projection_drift_blocked",
        len(p4_outcomes) == 1
        and len(p4_rows) == 1
        and p4_outcomes[0].readback_kind == "LEDGER_ONLY_READBACK"
        and p4_outcomes[0].readback_status == "BLOCKED"
        and p4_outcomes[0].snapshot_refs == ()
        and "PROJECTION_DIVERGENCE"
        in [d.code for d in p4_outcomes[0].diagnostics]
        and _recompute_pcr_digest_matches(p4_rows[0], env)
        and p4_event_still_present
        and p4_gate.status == "BLOCKED"
        and p4_gate.reason_code == "POST_COMMIT_READBACK_BLOCKED"
        and len(p4_audits) == 1
        and p4_audits[0] is not None
        and p4_audits[0]["auth_decision"] == "DENIED",
        f"CMD-R16b same-watermark projection drift (P4 at t_latest): "
        f"landed PostCommitReadbackRecord(BLOCKED, PROJECTION_DIVERGENCE), "
        f"committed ledger row intact (zero rollback/delete), consumption "
        f"gate={p4_gate.status}({p4_gate.reason_code}), AuditAccessRecord "
        f"{p4_audits[0]['audit_id']} DENIED",
    )

    # 3.9 Structural G08 ST5 mismatch -> SNAPSHOT_READBACK BLOCKED,
    # committed history untouched, affected scope consumption blocked.
    bad_outcomes = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-bad-st5", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-bad-st5", correlation_id="corr-s4-ac06-bad-st5",
        run_scope=run_scope, calendar_port=cal_port,
    )
    bad_rows = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-bad-st5")
    bad_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in bad_outcomes[0].audit_ids
    ]
    bad_gate = ac06.check_post_commit_consumption_gate(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        target_domain="LIVE_SCOPE",
        publication_set_ref="ps-s4-ac06-bad-st5", run_scope=run_scope,
    )
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM cmd_core.formal_history_snapshot "
                "WHERE snapshot_version = %s", (ac_fx["v_bad_st5"],))
            bad_snap_still_present = int(cur.fetchone()[0]) == 1
    finally:
        conn.close()
    step(
        "ac06_snapshot_readback_structural_st5_blocked",
        len(bad_outcomes) == 1
        and len(bad_rows) == 1
        and bad_outcomes[0].readback_kind == "SNAPSHOT_READBACK"
        and bad_outcomes[0].readback_status == "BLOCKED"
        and bad_outcomes[0].reduction_preview_digest is None
        and "G08_THREE_WAY_DIGEST_MISMATCH"
        in [d.code for d in bad_outcomes[0].diagnostics]
        and _recompute_pcr_digest_matches(bad_rows[0], env)
        and bad_snap_still_present
        and bad_gate.status == "BLOCKED"
        and bad_gate.reason_code == "POST_COMMIT_READBACK_BLOCKED"
        and len(bad_audits) == 1
        and bad_audits[0] is not None
        and bad_audits[0]["auth_decision"] == "DENIED"
        and bad_audits[0]["deny_reason_code"]
        == "G08_THREE_WAY_DIGEST_MISMATCH",
        f"AC-06 structural ST5 failure: G08 three-way digest mismatch -> "
        f"PostCommitReadbackRecord(SNAPSHOT_READBACK, BLOCKED, "
        f"reduction_preview_digest=None), committed snapshot untouched, "
        f"consumption gate={bad_gate.status}({bad_gate.reason_code}), "
        f"AuditAccessRecord {bad_audits[0]['audit_id']} DENIED",
    )

    # 3.10 Technical G14 audit failure (CMD-R12a): deterministic PG REVOKE
    # INSERT on audit_access_record from role_m12_consumer_reader -> read
    # gate fails closed with FAILED (zero payload), readback lands FAILED,
    # committed history untouched, consumption blocked; GRANT restored in
    # finally.
    r12a_outcomes = None
    admin_r12a = _admin(dbname)
    try:
        with admin_r12a.cursor() as cur:
            cur.execute(
                "REVOKE INSERT ON TABLE cmd_core.audit_access_record "
                "FROM role_m12_consumer_reader")
        admin_r12a.commit()
        r12a_outcomes = ac06.verify_command_post_commit_readback(
            dbname, consumer_pid=M12, env_kind="ISOLATED",
            receipt_id="acr-s4-ac06-r12a", trade_date=t_day, cutoff_at=t_cut,
            run_id="run-s4-ac06-r12a", correlation_id="corr-s4-ac06-r12a",
            run_scope=run_scope, calendar_port=cal_port,
        )
    finally:
        with admin_r12a.cursor() as cur:
            cur.execute(
                "GRANT INSERT ON TABLE cmd_core.audit_access_record "
                "TO role_m12_consumer_reader")
        admin_r12a.commit()
        admin_r12a.close()
    r12a_rows = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-r12a")
    r12a_gate = ac06.check_post_commit_consumption_gate(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        target_domain="FORMAL_ANNOTATION",
        publication_set_ref="ps-s4-ac06-r12a", run_scope=run_scope,
    )
    step(
        "ac06_readback_g14_audit_failure_failed",
        r12a_outcomes is not None
        and len(r12a_outcomes) == 1
        and len(r12a_rows) == 1
        and r12a_outcomes[0].readback_kind == "SNAPSHOT_READBACK"
        and r12a_outcomes[0].readback_status == "FAILED"
        and r12a_outcomes[0].reduction_preview_digest is None
        and r12a_outcomes[0].audit_ids == ()
        and "G14_AUDIT_WRITE_FAILED"
        in [d.code for d in r12a_outcomes[0].diagnostics]
        and _recompute_pcr_digest_matches(r12a_rows[0], env)
        and r12a_gate.status == "BLOCKED"
        and r12a_gate.reason_code == "POST_COMMIT_READBACK_FAILED",
        f"CMD-R12a G14 fail-closed technical fault: real PG REVOKE INSERT "
        f"on audit_access_record -> G14 42501 -> read gate FAILED (zero "
        f"payload) -> PostCommitReadbackRecord(FAILED), consumption "
        f"gate={r12a_gate.status}({r12a_gate.reason_code}); GRANT restored",
    )

    # 3.11 Authority & G01/G03/G05/executor zero-write guards
    exec_refused = False
    try:
        ac06.verify_command_post_commit_readback(
            dbname, consumer_pid=CE, env_kind="ISOLATED",
            receipt_id="acr-s4-ac06-est2", trade_date=t_day, cutoff_at=t_cut,
            run_id="run-s4-ac06-exec-neg",
            correlation_id="corr-s4-ac06-exec-neg",
            run_scope=run_scope, calendar_port=cal_port,
        )
    except ac06.PostCommitReadbackAuthError:
        exec_refused = True

    exec_direct_sqlstate = None
    ce_conn = identity.role_connection(dbname, CE)
    try:
        with ce_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cmd_core.post_commit_readback_record (
                    readback_id, environment_binding_digest, readback_kind,
                    target_domain, receipt_ref, publication_set_ref,
                    production_result_set_ref, consumer_principal_id,
                    consumer_principal_kind, consumer_verified_identity_ref,
                    snapshot_refs, verified_ledger_as_of,
                    verified_ledger_event_refs, reduction_preview_digest,
                    readback_status, diagnostics, verified_at, record_digest)
                VALUES ('pcr-s4-exec-neg', %s, 'SNAPSHOT_READBACK',
                        'LIVE_SCOPE', 'acr-s4-ac06-est2', 'ps-s4-ac06-est2',
                        NULL, %s, 'CMD_EXECUTOR', %s, '[]'::jsonb, %s,
                        '[]'::jsonb, NULL, 'VERIFIED', '[]'::jsonb, %s, %s)
                """,
                (env, CE, identity.registration_id_for(CE), t_day, t_day,
                 hashlib.sha256(b"exec-neg").hexdigest()))
        ce_conn.commit()
    except Exception as exc:  # noqa: BLE001 -- sqlstate asserted
        exec_direct_sqlstate = getattr(exc, "pgcode", None)
        ce_conn.rollback()
    finally:
        ce_conn.close()

    revoked_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=identity.FIXTURE_PRINCIPAL_ID, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY",
        snapshot_version=ac_fx["v_reg"], trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-revoked", correlation_id="corr-s4-ac06-revoked",
        run_scope=run_scope, calendar_port=cal_port,
    )
    revoked_audit = ac06.read_audit_access_record(
        dbname, revoked_gate.audit_id)
    unalloc_domain_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="UNALLOCATED_DOMAIN_PROBE",
        snapshot_version=ac_fx["v_reg"], trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-g02", correlation_id="corr-s4-ac06-g02",
        run_scope=run_scope, calendar_port=cal_port,
    )
    unalloc_audit = ac06.read_audit_access_record(
        dbname, unalloc_domain_gate.audit_id)
    formal_env_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="FORMAL",
        snapshot_domain="REGISTRY_LIVE_IDENTITY",
        snapshot_version=ac_fx["v_reg"], trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-formal", correlation_id="corr-s4-ac06-formal",
        run_scope=None, calendar_port=cal_port,
    )
    closed_day_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY",
        snapshot_version=ac_fx["v_reg"], trade_date=ac_fx["closed_date"],
        cutoff_at=t_cut, run_id="run-s4-ac06-closed",
        correlation_id="corr-s4-ac06-closed", run_scope=run_scope,
        calendar_port=cal_port,
    )
    implicit_ver_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY",
        snapshot_version="latest", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-latest", correlation_id="corr-s4-ac06-latest",
        run_scope=run_scope, calendar_port=cal_port,
    )
    step(
        "ac06_principal_env_authority_and_executor_zero_write",
        exec_refused
        and exec_direct_sqlstate == "42501"
        and revoked_gate.read_status == "BLOCKED"
        and revoked_gate.envelope is None
        and revoked_audit is not None
        and revoked_audit["auth_decision"] == "DENIED"
        and revoked_audit["verified_caller_principal_id"] is None
        and revoked_audit["declared_caller_id"]
        == identity.FIXTURE_PRINCIPAL_ID
        and unalloc_domain_gate.read_status == "BLOCKED"
        and unalloc_domain_gate.truth_code == "G02_DENIED"
        and unalloc_audit is not None
        and unalloc_audit["deny_reason_code"] == "M12_PERMISSION_DENIED"
        and formal_env_gate.read_status == "BLOCKED"
        and formal_env_gate.truth_code == "ST5"
        and formal_env_gate.envelope is None
        and closed_day_gate.read_status == "BLOCKED"
        and closed_day_gate.truth_code == "G05_CALENDAR"
        and "NON_TRADING_DAY_READ_REQUEST"
        in [d.code for d in closed_day_gate.diagnostics]
        and closed_day_gate.envelope is None
        and implicit_ver_gate.read_status == "BLOCKED"
        and implicit_ver_gate.truth_code == "G04_INVALID"
        and implicit_ver_gate.envelope is None,
        f"AC-06 authority & G01-G05 guards: CMD_EXECUTOR refused "
        f"(service + DB 42501 zero write); revoked principal BLOCKED "
        f"(G01 DENIED, verified_caller=NULL, declared={identity.FIXTURE_PRINCIPAL_ID}); "
        f"unallocated domain -> G02 M12_PERMISSION_DENIED; FORMAL -> G03 ST5; "
        f"closed day 2026-12-05 -> G05 NON_TRADING_DAY_READ_REQUEST; "
        f"implicit 'latest' -> G04_INVALID",
    )

    # 3.12 Per-domain idempotency reuse & anti-contradiction guard
    est_replay = ac06.verify_command_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        receipt_id="acr-s4-ac06-est2", trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-est-replay",
        correlation_id="corr-s4-ac06-est-replay",
        run_scope=run_scope, calendar_port=cal_port,
    )
    est_rows_after = _admin_pcr_rows(
        dbname, publication_set_ref="ps-s4-ac06-est2")

    # Temporarily restore seg-s4-ac06-p4 in ActivePoolSegmentProjection so
    # re-running P4 computes VERIFIED against the already-landed BLOCKED
    # record -> must deterministically refuse with
    # PostCommitReadbackConflictError; remove seg-s4-ac06-p4 in finally.
    conflict_refused = False
    ce_conn = identity.role_connection(dbname, CE)
    try:
        with ce_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cmd_core.active_pool_segment_projection (
                    environment_binding_digest, snapshot_domain,
                    qualification_key, active_segment_id,
                    identity_cycle_id, last_command_id,
                    last_maintenance_ref, maintenance_kind, updated_at)
                VALUES (%s, 'ACTIVE_POOL_T_MINUS_1', %s, 'seg-s4-ac06-p4',
                        'cyc-ac06-001', 'cmd-s4-ac06-pool-p4',
                        'maint:ac06:p4-tmp', 'COMMAND_APPLIED', %s)
                ON CONFLICT DO NOTHING
                """,
                (env, Json(qkey_p4), ac_fx["t_day_11"]))
        ce_conn.commit()
        try:
            ac06.verify_command_post_commit_readback(
                dbname, consumer_pid=M12, env_kind="ISOLATED",
                receipt_id="acr-s4-ac06-pool-p4", trade_date=t_day,
                cutoff_at=t_cut, run_id="run-s4-ac06-p4-conflict",
                correlation_id="corr-s4-ac06-p4-conflict",
                run_scope=run_scope, calendar_port=cal_port,
            )
        except ac06.PostCommitReadbackConflictError:
            conflict_refused = True
    finally:
        with ce_conn.cursor() as cur:
            cur.execute(
                "DELETE FROM cmd_core.active_pool_segment_projection "
                "WHERE environment_binding_digest = %s "
                "AND active_segment_id = 'seg-s4-ac06-p4'",
                (env,))
        ce_conn.commit()
        ce_conn.close()

    # DB-level partial unique index uq_pcr_env_pubset_domain backstop (23505)
    dup_sqlstate = None
    m12_conn = identity.role_connection(dbname, M12)
    try:
        with m12_conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cmd_core.post_commit_readback_record (
                    readback_id, environment_binding_digest, readback_kind,
                    target_domain, receipt_ref, publication_set_ref,
                    production_result_set_ref, consumer_principal_id,
                    consumer_principal_kind, consumer_verified_identity_ref,
                    snapshot_refs, verified_ledger_as_of,
                    verified_ledger_event_refs, reduction_preview_digest,
                    readback_status, diagnostics, verified_at, record_digest)
                VALUES ('pcr-s4-dup-neg', %s, 'SNAPSHOT_READBACK',
                        'REGISTRY_LIVE_IDENTITY', 'acr-s4-ac06-est2',
                        'ps-s4-ac06-est2', NULL, %s, 'M12_CONSUMER_READER',
                        %s, '[]'::jsonb, %s, '[]'::jsonb, NULL, 'BLOCKED',
                        '[]'::jsonb, %s, %s)
                """,
                (env, M12, identity.registration_id_for(M12),
                 ac_fx["t_day_10"], ac_fx["t_day_10"],
                 hashlib.sha256(b"dup-neg").hexdigest()))
        m12_conn.commit()
    except Exception as exc:  # noqa: BLE001 -- sqlstate asserted
        dup_sqlstate = getattr(exc, "pgcode", None)
        m12_conn.rollback()
    finally:
        m12_conn.close()

    step(
        "ac06_idempotency_and_contradiction_guard",
        len(est_replay) == 2
        and all(o.reused is True for o in est_replay)
        and [o.readback_id for o in est_replay]
        == [o.readback_id for o in est_outcomes]
        and len(est_rows_after) == 2
        and conflict_refused
        and len(_admin_pcr_rows(
            dbname, publication_set_ref="ps-s4-ac06-pool-p4")) == 1
        and dup_sqlstate == "23505",
        f"AC-06 idempotency & anti-contradiction: consistent rerun reused "
        f"2/2 readback_ids with zero new rows; contradictory VERIFIED-over-"
        f"BLOCKED rerun deterministically refused "
        f"(PostCommitReadbackConflictError); direct duplicate INSERT hit "
        f"DB partial unique index uq_pcr_env_pubset_domain (sqlstate "
        f"{dup_sqlstate})",
    )

    # 3.13 Historical T-1 ACTIVE_POOL_T_MINUS_1 snapshot (CMD-R13):
    # segment seg-s4-ac06-p1 was active at t1 and EXITED at t2 (absent from
    # current ActivePoolSegmentProjection); G11 verifies against t1 full
    # ledger reduction + M11 _validate_pool_snapshot + M14
    # project_implicated_anchor -> VERIFIED!
    hpool_outcomes = ac06.verify_production_result_set_post_commit_readback(
        dbname, consumer_pid=M12, env_kind="ISOLATED",
        production_result_set_id="sprs-s4-ac06-hist-pool",
        trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ac06-r13", correlation_id="corr-s4-ac06-r13",
        run_scope=run_scope, calendar_port=cal_port,
    )
    hpool_rows = _admin_pcr_rows(
        dbname, production_result_set_ref="sprs-s4-ac06-hist-pool")
    hpool_audits = [
        ac06.read_audit_access_record(dbname, aid)
        for aid in hpool_outcomes[0].audit_ids
    ]
    step(
        "ac06_historical_pool_snapshot_g11_r13_verified",
        len(hpool_outcomes) == 1
        and len(hpool_rows) == 1
        and hpool_outcomes[0].readback_kind == "SNAPSHOT_READBACK"
        and hpool_outcomes[0].readback_status == "VERIFIED"
        and hpool_outcomes[0].target_domain == "ACTIVE_POOL_T_MINUS_1"
        and hpool_outcomes[0].verified_ledger_as_of == ac_fx["t_t1_p1"]
        and hpool_outcomes[0].reduction_preview_digest is None
        and tuple(a.consumer for a in hpool_outcomes[0].adapter_results)
        == ("M11", "M14")
        and all(a.status == "VERIFIED"
                for a in hpool_outcomes[0].adapter_results)
        and _recompute_pcr_digest_matches(hpool_rows[0], env)
        and len(hpool_audits) == 1
        and hpool_audits[0] is not None
        and hpool_audits[0]["auth_decision"] == "ALLOWED",
        f"CMD-R13 G11 historical pool snapshot at t1 (after t2 exit evolved "
        f"ActivePoolSegmentProjection): verified via t1 full ledger "
        f"reduction + M11 _validate_pool_snapshot + M14 "
        f"project_implicated_anchor -> VERIFIED; AuditAccessRecord "
        f"{hpool_audits[0]['audit_id']} persisted",
    )

    # -- Segment 4: acceptance-binding execution preparation (NOT_RUN) -----
    import json as _json

    a04_res = seg4.run_a04_dual_path_prep()
    step(
        "seg4_a04_run_bound_dual_path_reconciled",
        a04_res["ok"]
        and a04_res["formal_a04_verdict"] == "NOT_RUN"
        and a04_res["dual_path_comparison"]["matched"] is True
        and a04_res["dual_path_comparison"]["mismatch_count"] == 0
        and a04_res["path1_ata_select_only_audit"]["all_readonly_on"] is True
        and a04_res["path1_ata_select_only_audit"]["commit_calls"] == 0
        and a04_res["path2_isolated_file_audit"]["ata_db_calls"] == 0,
        f"A04 RUN_BOUND ({a04_res['run_bound_id']}) Path1 ATA SELECT-only "
        f"({a04_res['path1_ata_select_only_audit']['query_count']} queries, "
        f"0 commits) vs Path2 isolated files (0 ATA calls, 8 files verified): "
        f"0 mismatches across 7 datasets (taxonomy={a04_res['dual_path_comparison']['key_metrics_reconciled']['taxonomy_run_bound_rows']} "
        f"RUN_BOUND); formal A04=NOT_RUN",
    )

    neg = a04_res["negatives"]
    step(
        "seg4_a04_negatives_tamper_offline_no_fallback",
        neg["price_anchor_tamper_negative"]["ok"] is True
        and neg["ratio_tolerance_tamper_negative"]["ok"] is True
        and neg["disconnected_ata_independence"]["ok"] is True
        and neg["zero_production_file_fallback"]["ok"] is True
        and neg["zero_production_file_fallback"]["hits"] == [],
        f"A04 negatives: price tamper (000001.SZ close) pinpointed, ratio "
        f"tamper (>1e-9 on pct_chg) pinpointed, disconnected ATA Path2 "
        f"independent (0 ATA calls), production scan "
        f"({neg['zero_production_file_fallback']['files_scanned']} files, "
        f"0 file-fallback hits)",
    )

    a11_res = seg4.run_a11_sample_integrity_checks()
    step(
        "seg4_a11_samples_m09_asymmetry_and_hard_gate",
        a11_res["ok"] is True
        and a11_res["record_header_hard_gate_implemented"] is True
        and a11_res["m09_blocked_save_not_readback_guard_present"] is True
        and a11_res["a11_readiness"]
        == "RECORD_HEADER_LANDED_AWAITING_FORMAL_ACCEPTANCE_GATES"
        and a11_res["formal_a11_verdict"] == "NOT_RUN",
        f"A11 CMD + M02/M05/M09/M10/M12 sample registry verified; M09 "
        f"BLOCKED save-not-readback guard intact; UnifiedFormalRecordHeader "
        f"hard gate landed (readiness={a11_res['a11_readiness']}, "
        f"formal A11=NOT_RUN)",
    )

    a12_res = seg4.run_a12_fail_closed_check()
    step(
        "seg4_a12_fail_closed_open_m14_03",
        a12_res["ok"] is True
        and a12_res["new_entry_invented"] is False
        and a12_res["self_selected_business_params"] is False
        and a12_res["hard_gate_constants"]["OPEN_M14_03_A12_WHITELIST_FROZEN"] is True
        and a12_res["case_approved_frozen_whitelist"]["pp_gate_passed_baseline_read_failed"] is True
        and a12_res["case_default_unfrozen_policy"]["fail_closed_ok"] is True
        and a12_res["case_adversarial_self_claimed_frozen_dto"]["fail_closed_ok"] is True
        and a12_res["formal_a12_verdict"] == "NOT_RUN",
        "A12 M14WorkshopAssemblyService entry verified after OPEN-M14-03 "
        "freeze 2026-12-28 (unfrozen & adversarial self-claimed policies "
        "BLOCKED M14_INVALID_A12_PARAM_SPEC; approved requested_return_unit "
        "whitelist passes PP then None ports fail closed at baseline read; "
        "formal A12 verdict from runtime/a12_probe.py, prep formal=NOT_RUN)",
    )

    ev_a04 = _json.loads(
        seg4.A04_COMPARISON_EVIDENCE_PATH.read_text(encoding="utf-8")
    )
    ev_a12 = _json.loads(
        seg4.A12_EVIDENCE_PATH.read_text(encoding="utf-8")
    )
    ev_manifest = _json.loads(
        (seg4.A04_SNAPSHOT_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    step(
        "seg4_evidence_files_reconciled",
        ev_manifest["run_bound_id"] == seg4.A04_RUN_BOUND_ID
        and ev_manifest["formal_a04_verdict"] == "NOT_RUN"
        and ev_a04["ok"] is True
        and ev_a04["formal_a04_verdict"] == "NOT_RUN"
        and ev_a12["ok"] is True
        and ev_a12["formal_a12_verdict"] == "NOT_RUN"
        and (seg4.EVIDENCE_DIR / "a11_samples_registry.md").is_file(),
        "Segment-4 committed evidence files reconciled (manifest, A04 "
        "comparison JSON, A11 sample registry MD, A12 fail-closed JSON; "
        "all formal verdicts NOT_RUN)",
    )

    # =====================================================================
    # Record-Header Hard Gate live 5434 probes (SS2.1, SS2.1.1, SS2.11.1,
    # SS9.11 G10 ST5) -- real PG 5434 roles, zero doubles
    # =====================================================================
    t_t1_p1 = ac_fx["t_t1_p1"]
    t_t1_eod = ac_fx["t_t1_eod"]
    t_day_10 = ac_fx["t_day_10"]

    _rh_reg_biz = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "cmd-test-rh-001",
        "canonical_subject_key": "subj:cmd-test-rh-001",
        "identity_cycle_id": "cyc-rh-001",
        "identity_status": None,
        "is_live": True,
        "valid_from": "2026-12-02",
        "valid_to": None,
        "current_scope_version": "scope-rh-v1",
    }

    # RH-1: CMD fractal positive (origin < last_change == cmd_applied_at)
    v_rh_cmd = "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r50"
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY", version=v_rh_cmd,
        trade_date=t_day, ledger_as_of=t_day_10, cutoff_at=t_cut,
        origin_kind="COMMAND",
        records=[{
            **_rh_reg_biz,
            **_rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-rh-origin-01",
                             origin_at=t_t1_p1, last_cmd="cmd-rh-last-02",
                             last_at=t_day_10),
        }],
        command_refs=["cmd-rh-last-02"],
        revision=50, registry_entry_id="svr-s4-rh-cmd-pos",
    )
    rh_cmd_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY", snapshot_version=v_rh_cmd,
        trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-rh-cmd-pos", correlation_id="corr-s4-rh-cmd-pos",
        run_scope=run_scope, calendar_port=cal_port,
    )
    rh_cmd_audit = ac06.read_audit_access_record(dbname, rh_cmd_gate.audit_id)
    step(
        "rh_cmd_fractal_positive",
        rh_cmd_gate.read_status == "COMPLETE"
        and rh_cmd_gate.truth_code == "ST1"
        and rh_cmd_gate.envelope is not None
        and len(rh_cmd_gate.envelope.records) == 1
        and rh_cmd_gate.envelope.records[0]["record_provenance_kind"] == "CMD"
        and rh_cmd_gate.envelope.records[0]["is_cmd_effective"] is True
        and rh_cmd_gate.envelope.records[0]["is_confirmed"] is True
        and rh_cmd_gate.envelope.records[0]["baseline_source_ref"] is None
        and rh_cmd_audit is not None
        and rh_cmd_audit["auth_decision"] == "ALLOWED",
        f"SS2.1 CMD fractal positive: 14-field UnifiedFormalRecordHeader "
        f"(origin<last_change==cmd_applied_at, is_cmd_effective=True, "
        f"baseline triple NULL) read via G01-G14 -> COMPLETE (ST1), "
        f"AuditAccessRecord {rh_cmd_audit['audit_id']} ALLOWED",
    )

    # RH-2: INITIALIZATION_BASELINE fractal positive (is_cmd_effective=None,
    # all 7 CMD fields None, valid_from <= local_date_utc8(ledger_as_of))
    v_rh_base = "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r51"
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY", version=v_rh_base,
        trade_date=t_day, ledger_as_of=t_t1_eod, cutoff_at=t_cut,
        origin_kind="INITIALIZATION",
        records=[{
            **_rh_reg_biz,
            "valid_from": "2026-12-01",
            **_rh_baseline_header("CMD_IDENTITY"),
        }],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001",
        revision=51, registry_entry_id="svr-s4-rh-base-pos",
    )
    rh_base_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY", snapshot_version=v_rh_base,
        trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-rh-base-pos", correlation_id="corr-s4-rh-base-pos",
        run_scope=run_scope, calendar_port=cal_port,
    )
    rh_base_audit = ac06.read_audit_access_record(dbname, rh_base_gate.audit_id)
    step(
        "rh_baseline_fractal_positive",
        rh_base_gate.read_status == "COMPLETE"
        and rh_base_gate.truth_code == "ST1"
        and rh_base_gate.envelope is not None
        and len(rh_base_gate.envelope.records) == 1
        and rh_base_gate.envelope.records[0]["record_provenance_kind"]
        == "INITIALIZATION_BASELINE"
        and rh_base_gate.envelope.records[0]["is_cmd_effective"] is None
        and rh_base_gate.envelope.records[0]["cmd_applied_at"] is None
        and rh_base_gate.envelope.records[0]["is_confirmed"] is True
        and rh_base_audit is not None
        and rh_base_audit["auth_decision"] == "ALLOWED",
        f"SS2.1 INITIALIZATION_BASELINE fractal positive: 14-field header "
        f"(all 7 CMD fields NULL, is_cmd_effective=None, baseline triple "
        f"verified, valid_from<=ledger_as_of) read via G01-G14 -> COMPLETE "
        f"(ST1), AuditAccessRecord {rh_base_audit['audit_id']} ALLOWED",
    )

    # RH-3: Cross-fractal violations refused (write-side + live DB G10 ST5)
    rh_cross_write_blocked = 0
    for bad_kwargs in (
        dict(record_provenance_kind="CMD", origin_command_id="cmd-1",
             origin_approval_ref="oa-1", origin_cmd_applied_at=t_t1_p1,
             last_change_command_id="cmd-1", last_change_approval_ref="oa-1",
             last_change_cmd_applied_at=t_t1_p1, cmd_applied_at=t_t1_p1,
             baseline_source_ref="baseline:leak", baseline_source_digest=None,
             initialization_manifest_ref=None, record_source="CMD_IDENTITY",
             is_cmd_effective=True, is_confirmed=True),
        dict(record_provenance_kind="CMD", origin_command_id="cmd-1",
             origin_approval_ref="oa-1", origin_cmd_applied_at=t_t1_p1,
             last_change_command_id="cmd-1", last_change_approval_ref="oa-1",
             last_change_cmd_applied_at=t_t1_p1, cmd_applied_at=t_t1_p1,
             baseline_source_ref=None, baseline_source_digest=None,
             initialization_manifest_ref=None, record_source="CMD_IDENTITY",
             is_cmd_effective=None, is_confirmed=True),
        dict(record_provenance_kind="INITIALIZATION_BASELINE",
             origin_command_id=None, origin_approval_ref=None,
             origin_cmd_applied_at=None, last_change_command_id=None,
             last_change_approval_ref=None, last_change_cmd_applied_at=None,
             cmd_applied_at=t_t1_p1, baseline_source_ref="baseline:init:01",
             baseline_source_digest=_RH_SHA_BASE,
             initialization_manifest_ref="im-mx-0001",
             record_source="CMD_IDENTITY", is_cmd_effective=None,
             is_confirmed=True),
        dict(record_provenance_kind="INITIALIZATION_BASELINE",
             origin_command_id=None, origin_approval_ref=None,
             origin_cmd_applied_at=None, last_change_command_id=None,
             last_change_approval_ref=None, last_change_cmd_applied_at=None,
             cmd_applied_at=None, baseline_source_ref="baseline:init:01",
             baseline_source_digest=_RH_SHA_BASE,
             initialization_manifest_ref="im-mx-0001",
             record_source="CMD_IDENTITY", is_cmd_effective=True,
             is_confirmed=True),
    ):
        try:
            UnifiedFormalRecordHeader(**bad_kwargs)
        except CmdContractError:
            rh_cross_write_blocked += 1

    v_rh_bad_cross = (
        "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r52"
    )
    bad_cross_rec = {
        **_rh_reg_biz,
        **_rh_baseline_header("CMD_IDENTITY"),
        "cmd_applied_at": t_t1_p1.isoformat(),
        "is_cmd_effective": True,
    }
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY",
        version=v_rh_bad_cross, trade_date=t_day, ledger_as_of=t_day_10,
        cutoff_at=t_cut, origin_kind="INITIALIZATION",
        records=[bad_cross_rec], command_refs=[],
        authorization_refs=["ia-mx-0001"], run_manifest_ref="im-mx-0001",
        revision=52, registry_entry_id="svr-s4-rh-bad-cross",
    )
    rh_cross_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY",
        snapshot_version=v_rh_bad_cross, trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-rh-bad-cross", correlation_id="corr-s4-rh-bad-cross",
        run_scope=run_scope, calendar_port=cal_port,
    )
    rh_cross_audit = ac06.read_audit_access_record(
        dbname, rh_cross_gate.audit_id)
    step(
        "rh_cross_fractal_violations_rejected",
        rh_cross_write_blocked == 4
        and rh_cross_gate.read_status == "BLOCKED"
        and rh_cross_gate.truth_code == "ST5"
        and rh_cross_gate.envelope is None
        and rh_cross_audit is not None
        and rh_cross_audit["auth_decision"] == "DENIED"
        and rh_cross_audit["deny_reason_code"] == "G10_RECORD_HEADER_INVALID",
        f"SS2.1 cross-fractal violations refused: 4/4 write-side "
        f"CmdContractError + live DB hybrid baseline/CMD row -> G10 ST5 "
        f"({rh_cross_audit['deny_reason_code']}, envelope=None, "
        f"AuditAccessRecord {rh_cross_audit['audit_id']} DENIED)",
    )

    # RH-4: SS2.1.1 record_source cross-binding & 16-value forbidden set
    # (write-side + live DB G10 ST5)
    rh_src_write_blocked = 0
    for src_val, obj_k, dom_n in (
        ("CMD_SCOPE", "REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY"),
        ("CMD_LIVE_EXIT", "FADE_CONFIRMATION_EVENT", "FORMAL_FADE_CMD"),
        ("TMP_MEMORY", "REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY"),
        ("JIUYAN_RAW35", "ROLE_TENURE", "PRIOR_ROLE_T_MINUS_1"),
    ):
        try:
            validate_record_source(src_val, object_kind=obj_k, domain=dom_n)
        except CmdContractError:
            rh_src_write_blocked += 1

    rh_src_gates = []
    for idx_s, (ver_s, reg_s, bad_src) in enumerate((
        ("cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r53",
         "svr-s4-rh-src-cross", "CMD_SCOPE"),
        ("cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r54",
         "svr-s4-rh-src-tmp", "TMP_MEMORY"),
        ("cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r55",
         "svr-s4-rh-src-m10", "JIUYAN_RAW35"),
    ), start=53):
        bad_src_rec = {
            **_rh_reg_biz,
            **_rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-rh-src",
                             origin_at=t_t1_p1),
            "record_source": bad_src,
        }
        _seed_ac06_snapshot_and_registry(
            mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY",
            version=ver_s, trade_date=t_day, ledger_as_of=t_day_10,
            cutoff_at=t_cut, origin_kind="COMMAND",
            records=[bad_src_rec], command_refs=["cmd-rh-src"],
            revision=idx_s, registry_entry_id=reg_s,
        )
        g_res = ac06.read_formal_snapshot_g01_g14(
            dbname, caller_pid=M12, env_kind="ISOLATED",
            snapshot_domain="REGISTRY_LIVE_IDENTITY", snapshot_version=ver_s,
            trade_date=t_day, cutoff_at=t_cut,
            run_id=f"run-s4-rh-src-{idx_s}",
            correlation_id=f"corr-s4-rh-src-{idx_s}",
            run_scope=run_scope, calendar_port=cal_port,
        )
        g_aud = ac06.read_audit_access_record(dbname, g_res.audit_id)
        rh_src_gates.append((bad_src, g_res, g_aud))
    step(
        "rh_record_source_cross_bind_and_forbidden_rejected",
        rh_src_write_blocked == 4
        and all(
            g.read_status == "BLOCKED" and g.truth_code == "ST5"
            and g.envelope is None and a is not None
            and a["auth_decision"] == "DENIED"
            and a["deny_reason_code"] == "G10_RECORD_SOURCE_FORBIDDEN"
            for _s, g, a in rh_src_gates
        ),
        "SS2.1.1 record_source cross-domain/cross-kind & forbidden set "
        "(CMD_SCOPE on REGISTRY, TMP_MEMORY M12, JIUYAN_RAW35 M10): 4/4 "
        "write-side blocked + 3/3 live DB reads -> G10 ST5 "
        "(G10_RECORD_SOURCE_FORBIDDEN, envelope=None, DENIED audited)",
    )

    # RH-5: Command payload self-filling header fields + TypedFormalObject
    # DRAFT_FORM vs EFFECTIVE_FORM fractal guards
    rh_payload_blocked = 0
    for bad_key, bad_val in (
        ("record_provenance_kind", "CMD"),
        ("cmd_applied_at", t_day_10.isoformat()),
        ("record_source", "CMD_IDENTITY"),
        ("is_cmd_effective", True),
        ("record_header", {"record_source": "CMD_IDENTITY"}),
    ):
        try:
            derive_expected_effect_specs(
                "ANNOTATE_MAINLINE",
                {
                    "mainline_id": "cmd-test-rh-001",
                    "identity_cycle_id": "cyc-rh-001",
                    "annotation_kind": "OBSERVATION",
                    "business_effective_date": "2026-12-03",
                    bad_key: bad_val,
                },
            )
        except CmdContractError:
            rh_payload_blocked += 1

    tfo_key = ObjectKey("REGISTRY_LIVE_IDENTITY", ("cmd-test-rh-001",))
    tfo_biz = {k: v for k, v in _rh_reg_biz.items() if k != "record_kind"}
    tfo_draft = TypedFormalObject(
        object_kind="REGISTRY_RECORD", lifecycle_form="DRAFT_FORM",
        domain="REGISTRY_LIVE_IDENTITY", object_key=tfo_key,
        typed_body=tfo_biz, record_header=None,
    )
    tfo_draft_hdr_refused = False
    try:
        TypedFormalObject(
            object_kind="REGISTRY_RECORD", lifecycle_form="DRAFT_FORM",
            domain="REGISTRY_LIVE_IDENTITY", object_key=tfo_key,
            typed_body=tfo_biz,
            record_header=UnifiedFormalRecordHeader.from_mapping(
                _rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-rh-tfo",
                               origin_at=t_t1_p1)),
        )
    except CmdContractError:
        tfo_draft_hdr_refused = True
    tfo_eff_none_refused = False
    try:
        TypedFormalObject(
            object_kind="REGISTRY_RECORD", lifecycle_form="EFFECTIVE_FORM",
            domain="REGISTRY_LIVE_IDENTITY", object_key=tfo_key,
            typed_body=tfo_biz, record_header=None,
        )
    except CmdContractError:
        tfo_eff_none_refused = True
    tfo_eff = TypedFormalObject(
        object_kind="REGISTRY_RECORD", lifecycle_form="EFFECTIVE_FORM",
        domain="REGISTRY_LIVE_IDENTITY", object_key=tfo_key,
        typed_body=tfo_biz,
        record_header=UnifiedFormalRecordHeader.from_mapping(
            _rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-rh-tfo",
                           origin_at=t_t1_p1)),
    )
    step(
        "rh_payload_self_fill_and_typed_formal_object_guards",
        rh_payload_blocked == 5
        and tfo_draft.record_header is None
        and tfo_draft_hdr_refused
        and tfo_eff_none_refused
        and tfo_eff.record_header is not None
        and tfo_eff.record_header.record_source == "CMD_IDENTITY",
        "SS2.1 payload self-fill refusal (5/5 header keys blocked at "
        "derive_expected_effect_specs) + SS2.11.1 TypedFormalObject "
        "DRAFT_FORM(record_header=None) vs EFFECTIVE_FORM(non-null "
        "UnifiedFormalRecordHeader) verified",
    )

    # RH-6: G10 ST5 live DB negatives for missing origin key (S01r),
    # cmd_applied_at mismatch (S03r), T-1 same-day leakage (S05r), and
    # non-exact bool (S07r)
    rec_s01r = {
        **_rh_reg_biz,
        **_rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-rh-s01r",
                         origin_at=t_t1_p1),
    }
    del rec_s01r["origin_command_id"]

    rec_s03r = {
        **_rh_reg_biz,
        **_rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-rh-s03r",
                         origin_at=t_t1_p1, last_at=t_day_10),
    }
    rec_s03r["cmd_applied_at"] = t_t1_p1.isoformat()

    rec_s05r = {
        "record_kind": "ROLE_TENURE",
        "role_record_id": "role-rh-s05r",
        "mainline_id": "cmd-test-rh-001",
        "identity_cycle_id": "cyc-rh-001",
        "role_type": "FORMAL_LEADER",
        "stock_id": "600519.SH",
        "valid_from": "2026-12-01",
        "valid_to": None,
        "effective_from": "2026-12-01",
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **_rh_cmd_header("CMD_ROLE", origin_cmd="cmd-rh-s05r",
                         origin_at=t_t1_p1, last_at=t_day_10),
    }

    rec_s07r = {
        **_rh_reg_biz,
        "is_live": "true",
        **_rh_cmd_header("CMD_IDENTITY", origin_cmd="cmd-rh-s07r",
                         origin_at=t_t1_p1),
    }

    rh_g10_cases = [
        ("s01r", "REGISTRY_LIVE_IDENTITY",
         "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r56",
         "svr-s4-rh-s01r", 56, t_day_10, t_cut, rec_s01r,
         "G10_RECORD_HEADER_MISSING_KEYS"),
        ("s03r", "REGISTRY_LIVE_IDENTITY",
         "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r57",
         "svr-s4-rh-s03r", 57, t_day_10, t_cut, rec_s03r,
         "G10_RECORD_HEADER_INVALID"),
        ("s05r", "PRIOR_ROLE_T_MINUS_1",
         "cmd:iso:PRIOR_ROLE_T_MINUS_1:2026-12-03:T_MINUS_1_PRIOR_ANCHOR:r60",
         "svr-s4-rh-s05r-g10", 60, t_t1_eod, t_t1_eod, rec_s05r,
         "G10_TEMPORAL_CHAIN_VIOLATION"),
        ("s07r", "REGISTRY_LIVE_IDENTITY",
         "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r59",
         "svr-s4-rh-s07r", 59, t_day_10, t_cut, rec_s07r,
         "G10_NON_EXACT_BOOL"),
    ]
    rh_g10_results = []
    for tag, dom_n, ver_s, reg_s, rev_n, la_dt, cut_dt, bad_r, exp_code in rh_g10_cases:
        _seed_ac06_snapshot_and_registry(
            mfx, env=env, domain_name=dom_n, version=ver_s,
            trade_date=t_day, ledger_as_of=la_dt, cutoff_at=cut_dt,
            origin_kind=("LEDGER_AS_OF_DERIVATION"
                         if dom_n == "PRIOR_ROLE_T_MINUS_1" else "COMMAND"),
            records=[bad_r],
            command_refs=([] if dom_n == "PRIOR_ROLE_T_MINUS_1"
                          else [f"cmd-rh-{tag}"]),
            authorization_refs=(["ra-mx-0001"]
                                if dom_n == "PRIOR_ROLE_T_MINUS_1"
                                else ["oa-iso-0001"]),
            run_manifest_ref=("rm-mx-0001"
                              if dom_n == "PRIOR_ROLE_T_MINUS_1" else None),
            revision=rev_n, registry_entry_id=reg_s,
        )
        g_res = ac06.read_formal_snapshot_g01_g14(
            dbname, caller_pid=M12, env_kind="ISOLATED",
            snapshot_domain=dom_n, snapshot_version=ver_s,
            trade_date=t_day, cutoff_at=t_cut,
            run_id=f"run-s4-rh-{tag}", correlation_id=f"corr-s4-rh-{tag}",
            run_scope=run_scope, calendar_port=cal_port,
        )
        g_aud = ac06.read_audit_access_record(dbname, g_res.audit_id)
        rh_g10_results.append((tag, exp_code, g_res, g_aud))
    step(
        "rh_g10_read_gate_st5_temporal_and_keys",
        all(
            g.read_status == "BLOCKED" and g.truth_code == "ST5"
            and g.envelope is None and a is not None
            and a["auth_decision"] == "DENIED"
            and a["deny_reason_code"] == exp_code
            for _tag, exp_code, g, a in rh_g10_results
        ),
        "SS9.11 G10 live DB ST5 negatives (4/4): S01r missing origin key, "
        "S03r cmd_applied_at mismatch, S05r T-1 same-day leakage, S07r "
        "non-exact bool -> all BLOCKED (ST5, envelope=None, DENIED audited)",
    )

    # =====================================================================
    # UB-13 Consumption Propagation Live Probe (7 steps, SS2.1 / SS9.5 /
    # SS9.6 / SS9.12 / IF-02/03/04/06/09, Contract SS4.5 / SS5)
    # =====================================================================
    def _ub13_cov_item(dom_n: str, comps: tuple[str, ...], state: str,
                       ver_ref: str, obs_dt: datetime | None,
                       reason: str | None = None) -> dict:
        if state == "UNKNOWN":
            return CoverageItem(
                object_key=ObjectKey(dom_n, comps),
                coverage_state="UNKNOWN",
                reason_code=reason or UB13_BASELINE_REASON_CODE,
            ).to_json_dict()
        return CoverageItem(
            object_key=ObjectKey(dom_n, comps),
            coverage_state=state,
            source_snapshot_ref=ver_ref,
            source_digest=_RH_SHA_SRC,
            evidence_refs=(ver_ref,),
            reason_code=None,
            observed_at=obs_dt,
        ).to_json_dict()

    ub13_cmd_leader = {
        "record_kind": "ROLE_TENURE",
        "role_record_id": "role-ub13-cmd-l1",
        "mainline_id": "cmd-test-ub13-001",
        "identity_cycle_id": "cyc-ub13-001",
        "role_type": "FORMAL_LEADER",
        "stock_id": "600519.SH",
        "valid_from": "2026-12-01",
        "valid_to": None,
        "effective_from": "2026-12-01",
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **_rh_cmd_header("CMD_ROLE", origin_cmd="cmd-ub13-role-l1",
                         origin_at=t_t1_p1),
    }
    ub13_base_zj = {
        "record_kind": "ROLE_TENURE",
        "role_record_id": "role-ub13-base-z1",
        "mainline_id": "cmd-test-ub13-001",
        "identity_cycle_id": "cyc-ub13-001",
        "role_type": "FORMAL_ZHONGJUN",
        "stock_id": "000001.SZ",
        "valid_from": "2026-12-01",
        "valid_to": None,
        "effective_from": "2026-12-01",
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **_rh_baseline_header("CMD_ROLE"),
    }
    ub13_base_leader = {
        "record_kind": "ROLE_TENURE",
        "role_record_id": "role-ub13-base-l1",
        "mainline_id": "cmd-test-ub13-001",
        "identity_cycle_id": "cyc-ub13-001",
        "role_type": "FORMAL_LEADER",
        "stock_id": "600519.SH",
        "valid_from": "2026-12-01",
        "valid_to": None,
        "effective_from": "2026-12-01",
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **_rh_baseline_header("CMD_ROLE"),
    }

    # UB13-1: Role domain mixed (CMD leader + baseline zhongjun) -> PARTIAL
    v_ub13_role_mix = (
        "cmd:iso:PRIOR_ROLE_T_MINUS_1:2026-12-03:T_MINUS_1_PRIOR_ANCHOR:r70"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="PRIOR_ROLE_T_MINUS_1",
        version=v_ub13_role_mix, trade_date=t_day, ledger_as_of=t_t1_eod,
        cutoff_at=t_t1_eod, origin_kind="LEDGER_AS_OF_DERIVATION",
        records=[ub13_cmd_leader, ub13_base_zj],
        coverage_items=[
            _ub13_cov_item(
                "PRIOR_ROLE_T_MINUS_1",
                ("cmd-test-ub13-001", "cyc-ub13-001", "FORMAL_LEADER"),
                "VERIFIED_PRESENT", v_ub13_role_mix, t_t1_eod,
            ),
            _ub13_cov_item(
                "PRIOR_ROLE_T_MINUS_1",
                ("cmd-test-ub13-001", "cyc-ub13-001", "FORMAL_ZHONGJUN"),
                "VERIFIED_PRESENT", v_ub13_role_mix, t_t1_eod,
            ),
        ],
        command_refs=[], authorization_refs=["ra-mx-0001"],
        run_manifest_ref="rm-mx-0001", revision=70,
        registry_entry_id="svr-s4-ub13-role-mix",
    )
    ub13_role_mix_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="PRIOR_ROLE_T_MINUS_1",
        snapshot_version=v_ub13_role_mix, trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ub13-role-mix",
        correlation_id="corr-s4-ub13-role-mix",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m10_mix, m10_eff_l, m10_eff_z, _m10_d, m10_err = (
        ac06.project_m10_prior_role_snapshot(
            ub13_role_mix_gate, mainline_id="cmd-test-ub13-001",
            trade_date=t_day, scope_member_set={"600519.SH", "000001.SZ"},
        )
    )
    m10_mix_req = C10.PreCycleRoleFactsRequest(
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-ub13-role-mix",
        purpose="CMD_UB13_PROBE", target_mainline_id="cmd-test-ub13-001",
        live_snapshot_version="v-live", role_snapshot_version=v_ub13_role_mix,
    )
    m10_vdiags = []
    m10_bnd_err = m10_role_research._validate_prior_role_snapshot_boundary(
        m10_mix, request=m10_mix_req,
        req_utc=t_cut.astimezone(timezone.utc), diags=m10_vdiags,
    )
    m10_card_err = m10_role_research._verify_anchor_state_cardinality(
        leader_state=m10_mix.leader_anchor_state, eff_leaders=m10_eff_l,
        zhongjun_state=m10_mix.zhongjun_anchor_state, eff_zhongjuns=m10_eff_z,
        mainline_id="cmd-test-ub13-001", diags=m10_vdiags,
    )
    m11_role_mix, m11_role_mix_err = ac06.project_m11_role_snapshot(
        ub13_role_mix_gate, trade_date=t_day
    )
    m11_mix_req = C11.MainlinePoolAdmissionRequest(
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-ub13-role-mix",
        purpose="CMD_UB13_PROBE", target_mainline_id="cmd-test-ub13-001",
        live_snapshot_version="v-live", pool_snapshot_version="v-pool",
        role_snapshot_version=v_ub13_role_mix,
        m09_e1_pinned_version_ref="m09-e1", target_path_ids=("PATH_GENE",),
    )
    m11_role_mix_diag = m11_strong_stock._validate_role_snapshot(
        m11_role_mix, expected_version=v_ub13_role_mix,
        request=m11_mix_req, e1=True,
    )
    step(
        "ub13_role_mixed_partial_m10_and_m11",
        ub13_role_mix_gate.read_status == "PARTIAL"
        and ub13_role_mix_gate.envelope is not None
        and ub13_role_mix_gate.envelope.read_status is ArtifactStatus.PARTIAL
        and ub13_role_mix_gate.envelope.is_verified_legal_empty is None
        and len(ub13_role_mix_gate.envelope.records) == 1
        and any(d.code == UB13_BASELINE_REASON_CODE
                for d in ub13_role_mix_gate.envelope.diagnostics)
        and m10_err is None and m10_bnd_err is None and m10_card_err is None
        and m10_mix.read_status is ArtifactStatus.PARTIAL
        and m10_mix.leader_anchor_state is C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
        and m10_mix.zhongjun_anchor_state is C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
        and len(m10_mix.prior_formal_leaders) == 1
        and m10_mix.prior_formal_zhongjuns == ()
        and len(m10_eff_l) == 1 and m10_eff_z == ()
        and any(d.code == UB13_BASELINE_REASON_CODE for d in m10_mix.diagnostics)
        and m11_role_mix_err is None and m11_role_mix_diag is None
        and m11_role_mix.read_status is ArtifactStatus.PARTIAL
        and len(m11_role_mix.entries) == 1
        and m11_role_mix.entries[0].leader_presence_state
        is C11.FormalRolePresenceState.PRESENT
        and m11_role_mix.entries[0].zhongjun_presence_state
        is C11.FormalRolePresenceState.IDENTITY_UNKNOWN
        and len(m11_role_mix.entries[0].active_formal_roles) == 1
        and any(d.code == UB13_BASELINE_REASON_CODE
                for d in m11_role_mix.diagnostics),
        "UB-13 role mixed (CMD leader + baseline zhongjun) via live DB "
        "G01-G14 -> IF-09 envelope PARTIAL (is_verified_legal_empty=None) + "
        "M10 IF-02 PARTIAL (leader PRESENT/1 FormalAnchorIdentityRecord, "
        "zhongjun IDENTITY_UNKNOWN, baseline excluded) + M11 IF-03/04 "
        "PARTIAL (leader=PRESENT, zhongjun=IDENTITY_UNKNOWN) + "
        "BASELINE_CMD_TIME_UNAVAILABLE diagnostics",
    )

    # UB13-2: Role domain all-baseline -> UNKNOWN (never VERIFIED_ABSENT) +
    # pure CMD control -> COMPLETE
    v_ub13_role_all = (
        "cmd:iso:PRIOR_ROLE_T_MINUS_1:2026-12-03:T_MINUS_1_PRIOR_ANCHOR:r71"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="PRIOR_ROLE_T_MINUS_1",
        version=v_ub13_role_all, trade_date=t_day, ledger_as_of=t_t1_eod,
        cutoff_at=t_t1_eod, origin_kind="INITIALIZATION",
        records=[ub13_base_leader, ub13_base_zj],
        coverage_items=[
            _ub13_cov_item(
                "PRIOR_ROLE_T_MINUS_1",
                ("cmd-test-ub13-001", "cyc-ub13-001", "FORMAL_LEADER"),
                "VERIFIED_PRESENT", v_ub13_role_all, t_t1_eod,
            ),
            _ub13_cov_item(
                "PRIOR_ROLE_T_MINUS_1",
                ("cmd-test-ub13-001", "cyc-ub13-001", "FORMAL_ZHONGJUN"),
                "VERIFIED_PRESENT", v_ub13_role_all, t_t1_eod,
            ),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=71,
        registry_entry_id="svr-s4-ub13-role-all",
    )
    ub13_role_all_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="PRIOR_ROLE_T_MINUS_1",
        snapshot_version=v_ub13_role_all, trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ub13-role-all",
        correlation_id="corr-s4-ub13-role-all",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m10_all, m10_all_l, m10_all_z, _d2, m10_all_err = (
        ac06.project_m10_prior_role_snapshot(
            ub13_role_all_gate, mainline_id="cmd-test-ub13-001",
            trade_date=t_day,
        )
    )
    m11_role_all, m11_role_all_err = ac06.project_m11_role_snapshot(
        ub13_role_all_gate, trade_date=t_day
    )
    v_ub13_role_cmd = (
        "cmd:iso:PRIOR_ROLE_T_MINUS_1:2026-12-03:T_MINUS_1_PRIOR_ANCHOR:r72"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="PRIOR_ROLE_T_MINUS_1",
        version=v_ub13_role_cmd, trade_date=t_day, ledger_as_of=t_t1_eod,
        cutoff_at=t_t1_eod, origin_kind="LEDGER_AS_OF_DERIVATION",
        records=[ub13_cmd_leader],
        coverage_items=[
            _ub13_cov_item(
                "PRIOR_ROLE_T_MINUS_1",
                ("cmd-test-ub13-001", "cyc-ub13-001", "FORMAL_LEADER"),
                "VERIFIED_PRESENT", v_ub13_role_cmd, t_t1_eod,
            ),
            _ub13_cov_item(
                "PRIOR_ROLE_T_MINUS_1",
                ("cmd-test-ub13-001", "cyc-ub13-001", "FORMAL_ZHONGJUN"),
                "VERIFIED_ABSENT", v_ub13_role_cmd, t_t1_eod,
            ),
        ],
        command_refs=[], authorization_refs=["ra-mx-0001"],
        run_manifest_ref="rm-mx-0001", revision=72,
        registry_entry_id="svr-s4-ub13-role-cmd",
    )
    ub13_role_cmd_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="PRIOR_ROLE_T_MINUS_1",
        snapshot_version=v_ub13_role_cmd, trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ub13-role-cmd",
        correlation_id="corr-s4-ub13-role-cmd",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m10_cmd, m10_cmd_l, _m10_cmd_z, _d3, m10_cmd_err = (
        ac06.project_m10_prior_role_snapshot(
            ub13_role_cmd_gate, mainline_id="cmd-test-ub13-001",
            trade_date=t_day,
        )
    )
    m11_role_cmd, m11_role_cmd_err = ac06.project_m11_role_snapshot(
        ub13_role_cmd_gate, trade_date=t_day
    )
    step(
        "ub13_role_all_baseline_unknown_and_cmd_complete",
        ub13_role_all_gate.read_status == "UNKNOWN"
        and ub13_role_all_gate.envelope.records == ()
        and ub13_role_all_gate.envelope.is_verified_legal_empty is None
        and all(ci.coverage_state == "UNKNOWN"
                and ci.reason_code == UB13_BASELINE_REASON_CODE
                for ci in ub13_role_all_gate.coverage_items)
        and m10_all_err is None and m10_all.read_status is ArtifactStatus.UNKNOWN
        and m10_all.leader_anchor_state is C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
        and m10_all.zhongjun_anchor_state is C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
        and m10_all.prior_formal_leaders == () and m10_all.prior_formal_zhongjuns == ()
        and m10_all_l == () and m10_all_z == ()
        and m11_role_all_err is None
        and m11_role_all.read_status is ArtifactStatus.UNKNOWN
        and m11_role_all.entries == ()
        and ub13_role_cmd_gate.read_status == "COMPLETE"
        and m10_cmd_err is None and m10_cmd.read_status is ArtifactStatus.COMPLETE
        and len(m10_cmd_l) == 1
        and m11_role_cmd_err is None
        and m11_role_cmd.read_status is ArtifactStatus.COMPLETE
        and not any(d.code == UB13_BASELINE_REASON_CODE
                    for d in ub13_role_cmd_gate.diagnostics),
        "UB-13 role all-baseline -> UNKNOWN (envelope records=(), M10 "
        "IDENTITY_UNKNOWN x2 / 0 anchors, M11 entries=(), never "
        "VERIFIED_ABSENT) + pure CMD control -> COMPLETE (zero UB-13 diag)",
    )

    # UB13-3 & UB13-4: Pool domain (ACTIVE_POOL_T_MINUS_1) on real SSE open
    # day 2026-12-04 (T-1 = 2026-12-03, strictly after AC-06 t_day_11 so
    # dual-process AC-06 pool assertions stay 100% isolated).
    tz8 = timezone(timedelta(hours=8))
    t_day4 = date(2026, 12, 4)
    t_day4_cut = datetime(2026, 12, 4, 16, 0, tzinfo=tz8)
    t_ub13_pool_cmd_wm = datetime(2026, 12, 3, 11, 30, tzinfo=tz8)
    t_ub13_pool_mix_wm = datetime(2026, 12, 3, 14, 30, tzinfo=tz8)
    t_ub13_pool_all_wm = datetime(2026, 12, 2, 14, 30, tzinfo=tz8)

    ub13_pool_p3 = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "seg-s4-ac06-p3",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "000001.SZ",
            "domain_type": "MAINLINE",
            "domain_id": "cmd-test-ac06-001",
            "path_id": "PATH_STRONG_TREND",
        },
        "entry_trade_date": "2026-12-03",
        "admitted_trade_date": "2026-12-03",
        "origin_attribution": "m11:e1:ac06-p3",
        "related_observation_ref": None,
        "scope_version_ref": "scope-ac06-v1",
        "identity_cycle_id": "cyc-ac06-001",
        "registry_identity_ref": ac_fx["v_reg"],
        "is_effective": True,
        **_rh_cmd_header("CMD_POOL", origin_cmd="cmd-s4-ac06-pool-p3",
                         origin_at=t_day_10),
    }
    ub13_pool_p4 = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "seg-s4-ac06-p4",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "600036.SH",
            "domain_type": "MAINLINE",
            "domain_id": "cmd-test-ac06-001",
            "path_id": "PATH_GENE",
        },
        "entry_trade_date": "2026-12-03",
        "admitted_trade_date": "2026-12-03",
        "origin_attribution": "m11:e1:ac06-p4",
        "related_observation_ref": None,
        "scope_version_ref": "scope-ac06-v1",
        "identity_cycle_id": "cyc-ac06-001",
        "registry_identity_ref": ac_fx["v_reg"],
        "is_effective": True,
        **_rh_cmd_header("CMD_POOL", origin_cmd="cmd-s4-ac06-pool-p4",
                         origin_at=ac_fx["t_day_11"]),
    }
    ub13_pool_base = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "seg-ub13-base-001",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "600519.SH",
            "domain_type": "MAINLINE",
            "domain_id": "cmd-test-ub13-001",
            "path_id": "PATH_GENE",
        },
        "entry_trade_date": "2026-12-01",
        "admitted_trade_date": "2026-12-01",
        "origin_attribution": "baseline:pool:ub13",
        "related_observation_ref": None,
        "scope_version_ref": "scope-ub13-v1",
        "identity_cycle_id": "cyc-ub13-001",
        "registry_identity_ref": ac_fx["v_reg"],
        "is_effective": None,
        **_rh_baseline_header("CMD_POOL"),
    }
    k_p3 = ("000001.SZ", "MAINLINE", "cmd-test-ac06-001", "PATH_STRONG_TREND")
    k_p4 = ("600036.SH", "MAINLINE", "cmd-test-ac06-001", "PATH_GENE")
    k_pbase = ("600519.SH", "MAINLINE", "cmd-test-ub13-001", "PATH_GENE")

    # UB13-3: Pool mixed (CMD p3/p4 + baseline seg-ub13-base-001) -> PARTIAL
    v_ub13_pool_mix = (
        "cmd:iso:ACTIVE_POOL_T_MINUS_1:2026-12-04:T_MINUS_1_POOL_BASELINE:r73"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="ACTIVE_POOL_T_MINUS_1",
        version=v_ub13_pool_mix, trade_date=t_day4,
        ledger_as_of=t_ub13_pool_mix_wm, cutoff_at=t_ub13_pool_mix_wm,
        origin_kind="INITIALIZATION",
        records=[ub13_pool_p3, ub13_pool_p4, ub13_pool_base],
        coverage_items=[
            _ub13_cov_item("ACTIVE_POOL_T_MINUS_1", k_p3,
                           "VERIFIED_PRESENT", v_ub13_pool_mix,
                           t_ub13_pool_mix_wm),
            _ub13_cov_item("ACTIVE_POOL_T_MINUS_1", k_p4,
                           "VERIFIED_PRESENT", v_ub13_pool_mix,
                           t_ub13_pool_mix_wm),
            _ub13_cov_item("ACTIVE_POOL_T_MINUS_1", k_pbase,
                           "VERIFIED_PRESENT", v_ub13_pool_mix,
                           t_ub13_pool_mix_wm),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=73,
        registry_entry_id="svr-s4-ub13-pool-mix",
    )
    ub13_pool_mix_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="ACTIVE_POOL_T_MINUS_1",
        snapshot_version=v_ub13_pool_mix, trade_date=t_day4,
        cutoff_at=t_day4_cut, run_id="run-s4-ub13-pool-mix",
        correlation_id="corr-s4-ub13-pool-mix",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m11_pool_mix, m11_pool_mix_err = ac06.project_m11_pool_snapshot(
        ub13_pool_mix_gate, trade_date=t_day4
    )
    m11_pool_req4 = C11.MainlinePoolAdmissionRequest(
        trade_date=t_day4, cutoff_at=t_day4_cut, run_id="run-s4-ub13-pool",
        purpose="CMD_UB13_PROBE", target_mainline_id="cmd-test-ac06-001",
        live_snapshot_version="v-live", pool_snapshot_version=v_ub13_pool_mix,
        role_snapshot_version="v-role", m09_e1_pinned_version_ref="m09-e1",
        target_path_ids=("PATH_GENE",),
    )
    m11_pool_mix_diag = m11_strong_stock._validate_pool_snapshot(
        m11_pool_mix, expected_version=v_ub13_pool_mix,
        request=m11_pool_req4, domain_filter=None,
    )
    pbase_cov = next(
        (ci for ci in m11_pool_mix.coverage_items
         if ci.object_key.parts == k_pbase),
        None,
    )
    step(
        "ub13_pool_mixed_partial_m11",
        ub13_pool_mix_gate.read_status == "PARTIAL"
        and ub13_pool_mix_gate.envelope is not None
        and ub13_pool_mix_gate.envelope.read_status is ArtifactStatus.PARTIAL
        and ub13_pool_mix_gate.envelope.is_verified_legal_empty is None
        and m11_pool_mix_err is None and m11_pool_mix_diag is None
        and m11_pool_mix.read_status is ArtifactStatus.PARTIAL
        and {r.qualification_key.stock_id
             for r in m11_pool_mix.active_records} == {"000001.SZ", "600036.SH"}
        and pbase_cov is not None and pbase_cov.coverage_state == "UNKNOWN"
        and pbase_cov.reason_code == UB13_BASELINE_REASON_CODE
        and any(d.code == UB13_BASELINE_REASON_CODE
                for d in m11_pool_mix.diagnostics),
        "UB-13 pool mixed (CMD p3/p4 + baseline seg-ub13-base-001) via live "
        "DB G01-G14 (incl. G11 full ledger reduction) -> PARTIAL, baseline "
        "excluded from active_records, four-tuple key UNKNOWN (never "
        "VERIFIED_ABSENT), M11 _validate_pool_snapshot PASS",
    )

    # UB13-4: Pool all-baseline -> UNKNOWN + pure CMD control -> COMPLETE
    v_ub13_pool_all = (
        "cmd:iso:ACTIVE_POOL_T_MINUS_1:2026-12-03:T_MINUS_1_POOL_BASELINE:r74"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="ACTIVE_POOL_T_MINUS_1",
        version=v_ub13_pool_all, trade_date=t_day,
        ledger_as_of=t_ub13_pool_all_wm, cutoff_at=t_ub13_pool_all_wm,
        origin_kind="LEDGER_AS_OF_DERIVATION",
        records=[],
        coverage_items=[
            _ub13_cov_item("ACTIVE_POOL_T_MINUS_1", k_pbase,
                           "UNKNOWN", v_ub13_pool_all, None,
                           UB13_BASELINE_REASON_CODE),
        ],
        coverage_status="UNKNOWN", read_status="UNKNOWN",
        is_verified_legal_empty=None,
        diagnostics=[{
            "code": UB13_BASELINE_REASON_CODE,
            "message": "UB-13 baseline pool segment lacks CMD time",
            "field": "coverage_items",
            "key": ["ACTIVE_POOL_T_MINUS_1", *k_pbase],
        }],
        command_refs=[], authorization_refs=["ra-mx-0001"],
        run_manifest_ref="rm-mx-0001", revision=74,
        registry_entry_id="svr-s4-ub13-pool-all",
    )
    ub13_pool_all_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="ACTIVE_POOL_T_MINUS_1",
        snapshot_version=v_ub13_pool_all, trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ub13-pool-all",
        correlation_id="corr-s4-ub13-pool-all",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m11_pool_all, m11_pool_all_err = ac06.project_m11_pool_snapshot(
        ub13_pool_all_gate, trade_date=t_day
    )
    v_ub13_pool_cmd = (
        "cmd:iso:ACTIVE_POOL_T_MINUS_1:2026-12-04:T_MINUS_1_POOL_BASELINE:r75"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="ACTIVE_POOL_T_MINUS_1",
        version=v_ub13_pool_cmd, trade_date=t_day4,
        ledger_as_of=t_ub13_pool_cmd_wm, cutoff_at=t_ub13_pool_cmd_wm,
        origin_kind="LEDGER_AS_OF_DERIVATION",
        records=[ub13_pool_p3, ub13_pool_p4],
        coverage_items=[
            _ub13_cov_item("ACTIVE_POOL_T_MINUS_1", k_p3,
                           "VERIFIED_PRESENT", v_ub13_pool_cmd,
                           t_ub13_pool_cmd_wm),
            _ub13_cov_item("ACTIVE_POOL_T_MINUS_1", k_p4,
                           "VERIFIED_PRESENT", v_ub13_pool_cmd,
                           t_ub13_pool_cmd_wm),
        ],
        command_refs=[], authorization_refs=["ra-mx-0001"],
        run_manifest_ref="rm-mx-0001", revision=75,
        registry_entry_id="svr-s4-ub13-pool-cmd",
    )
    ub13_pool_cmd_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="ACTIVE_POOL_T_MINUS_1",
        snapshot_version=v_ub13_pool_cmd, trade_date=t_day4,
        cutoff_at=t_day4_cut, run_id="run-s4-ub13-pool-cmd",
        correlation_id="corr-s4-ub13-pool-cmd",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m11_pool_cmd, m11_pool_cmd_err = ac06.project_m11_pool_snapshot(
        ub13_pool_cmd_gate, trade_date=t_day4
    )
    step(
        "ub13_pool_all_baseline_unknown_and_cmd_complete",
        ub13_pool_all_gate.read_status == "UNKNOWN"
        and ub13_pool_all_gate.envelope.records == ()
        and m11_pool_all_err is None
        and m11_pool_all.read_status is ArtifactStatus.UNKNOWN
        and m11_pool_all.active_records == ()
        and any(d.code == UB13_BASELINE_REASON_CODE
                for d in m11_pool_all.diagnostics)
        and ub13_pool_cmd_gate.read_status == "COMPLETE"
        and m11_pool_cmd_err is None
        and m11_pool_cmd.read_status is ArtifactStatus.COMPLETE
        and len(m11_pool_cmd.active_records) == 2
        and not any(d.code == UB13_BASELINE_REASON_CODE
                    for d in ub13_pool_cmd_gate.diagnostics),
        "UB-13 pool all-baseline -> UNKNOWN (active_records=(), "
        "BASELINE_CMD_TIME_UNAVAILABLE, never VERIFIED_ABSENT) + pure CMD "
        "control -> COMPLETE (2 active_records, zero UB-13 diag)",
    )

    # UB13-5 & UB13-6: Fade domain (FORMAL_FADE_CMD)
    ub13_fade_cmd_conf = {
        "record_kind": "FADE_CONFIRMATION_EVENT",
        "fade_event_id": "fade-ub13-cmd-1",
        "mainline_id": "cmd-test-ub13-a",
        "identity_cycle_id": "cyc-ub13-a1",
        "business_effective_date": "2026-12-03",
        "candidate_asset_ref": "m09:r1:ub13",
        "candidate_version_ref": "v-m09-r1-ub13",
        "candidate_digest": _RH_SHA_SRC,
        "candidate_live_snapshot_version": ac_fx["v_reg"],
        "candidate_scope_version": "scope-ac06-v1",
        "evidence_refs": ["ev:fade:ub13:a"],
        **_rh_cmd_header("CMD_FADE_CONFIRMATION",
                         origin_cmd="cmd-ub13-fade-a", origin_at=t_day_10),
    }
    ub13_fade_cmd_exit = {
        "record_kind": "LIVE_EXIT_EVENT",
        "live_exit_event_id": "exit-ub13-cmd-1",
        "mainline_id": "cmd-test-ub13-a",
        "identity_cycle_id": "cyc-ub13-a1",
        "business_effective_date": "2026-12-03",
        "exit_basis_kind": "CONFIRMED_FORMAL_FADE",
        "related_fade_event_ref": "fade-ub13-cmd-1",
        "evidence_refs": ["ev:exit:ub13:a"],
        **_rh_cmd_header("CMD_LIVE_EXIT",
                         origin_cmd="cmd-ub13-exit-a", origin_at=t_day_10),
    }
    ub13_fade_base_conf = {
        "record_kind": "FADE_CONFIRMATION_EVENT",
        "fade_event_id": "fade-ub13-base-1",
        "mainline_id": "cmd-test-ub13-b",
        "identity_cycle_id": "cyc-ub13-b1",
        "business_effective_date": "2026-12-01",
        "candidate_asset_ref": "m09:r1:ub13:base",
        "candidate_version_ref": "v-m09-r1-base",
        "candidate_digest": _RH_SHA_BASE,
        "candidate_live_snapshot_version": ac_fx["v_reg"],
        "candidate_scope_version": "scope-ac06-v1",
        "evidence_refs": ["ev:fade:ub13:b"],
        **_rh_baseline_header("CMD_FADE_CONFIRMATION"),
    }
    ub13_fade_base_exit = {
        "record_kind": "LIVE_EXIT_EVENT",
        "live_exit_event_id": "exit-ub13-base-1",
        "mainline_id": "cmd-test-ub13-c",
        "identity_cycle_id": "cyc-ub13-c1",
        "business_effective_date": "2026-12-01",
        "exit_basis_kind": "OWNER_APPROVED_NON_FADE",
        "related_fade_event_ref": None,
        "evidence_refs": ["ev:exit:ub13:c"],
        **_rh_baseline_header("CMD_LIVE_EXIT"),
    }

    v_ub13_fade_mix = (
        "cmd:iso:FORMAL_FADE_CMD:2026-12-03:FORMAL_FADE_LEDGER_AS_OF:r76"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="FORMAL_FADE_CMD",
        version=v_ub13_fade_mix, trade_date=t_day, ledger_as_of=t_day_10,
        cutoff_at=t_cut, origin_kind="LEDGER_AS_OF_DERIVATION",
        records=[
            ub13_fade_cmd_conf, ub13_fade_cmd_exit,
            ub13_fade_base_conf, ub13_fade_base_exit,
        ],
        coverage_items=[
            _ub13_cov_item("FORMAL_FADE_CMD",
                           ("cmd-test-ub13-a", "cyc-ub13-a1"),
                           "VERIFIED_PRESENT", v_ub13_fade_mix, t_day_10),
            _ub13_cov_item("FORMAL_FADE_CMD",
                           ("cmd-test-ub13-b", "cyc-ub13-b1"),
                           "VERIFIED_PRESENT", v_ub13_fade_mix, t_day_10),
            _ub13_cov_item("FORMAL_FADE_CMD",
                           ("cmd-test-ub13-c", "cyc-ub13-c1"),
                           "VERIFIED_PRESENT", v_ub13_fade_mix, t_day_10),
        ],
        command_refs=[], authorization_refs=["ra-mx-0001"],
        run_manifest_ref="rm-mx-0001", revision=76,
        registry_entry_id="svr-s4-ub13-fade-mix",
    )
    ub13_fade_mix_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="FORMAL_FADE_CMD", snapshot_version=v_ub13_fade_mix,
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-ub13-fade-mix",
        correlation_id="corr-s4-ub13-fade-mix",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m11_fade_mix, m11_fade_mix_err = ac06.project_m11_fade_snapshot(
        ub13_fade_mix_gate, trade_date=t_day
    )
    m11_fade_mix_diag = m11_strong_stock._validate_fade_snapshot(
        m11_fade_mix, expected_version=v_ub13_fade_mix, request=m11_mix_req,
    )
    fade_mix_by_mid = {e.mainline_id: e for e in m11_fade_mix.entries}
    step(
        "ub13_fade_mixed_partial_if06_m11",
        ub13_fade_mix_gate.read_status == "PARTIAL"
        and ub13_fade_mix_gate.envelope.read_status is ArtifactStatus.PARTIAL
        and ub13_fade_mix_gate.envelope.is_verified_legal_empty is None
        and m11_fade_mix_err is None and m11_fade_mix_diag is None
        and m11_fade_mix.read_status is ArtifactStatus.PARTIAL
        and fade_mix_by_mid["cmd-test-ub13-a"].fade_state
        is C11.FormalFadeRecordState.EXITED_FORMAL_FADE
        and fade_mix_by_mid["cmd-test-ub13-b"].fade_state
        is C11.FormalFadeRecordState.FADE_STATUS_UNKNOWN
        and fade_mix_by_mid["cmd-test-ub13-b"].record_source == ""
        and fade_mix_by_mid["cmd-test-ub13-c"].fade_state
        is C11.FormalFadeRecordState.FADE_STATUS_UNKNOWN
        and fade_mix_by_mid["cmd-test-ub13-c"].record_source == ""
        and any(d.code == UB13_BASELINE_REASON_CODE
                for d in m11_fade_mix.diagnostics),
        "UB-13 fade mixed (CMD EXITED_FORMAL_FADE + baseline fade_conf + "
        "baseline live_exit) via live DB G01-G14 -> PARTIAL, IF-06 "
        "deterministic FADE_STATUS_UNKNOWN (record_source='', never "
        "LIVE_EXISTING/VERIFIED_ABSENT), M11 _validate_fade_snapshot PASS",
    )

    v_ub13_fade_all = (
        "cmd:iso:FORMAL_FADE_CMD:2026-12-03:FORMAL_FADE_LEDGER_AS_OF:r77"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="FORMAL_FADE_CMD",
        version=v_ub13_fade_all, trade_date=t_day, ledger_as_of=t_day_10,
        cutoff_at=t_cut, origin_kind="INITIALIZATION",
        records=[ub13_fade_base_conf],
        coverage_items=[
            _ub13_cov_item("FORMAL_FADE_CMD",
                           ("cmd-test-ub13-b", "cyc-ub13-b1"),
                           "VERIFIED_PRESENT", v_ub13_fade_all, t_day_10),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=77,
        registry_entry_id="svr-s4-ub13-fade-all",
    )
    ub13_fade_all_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="FORMAL_FADE_CMD", snapshot_version=v_ub13_fade_all,
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-ub13-fade-all",
        correlation_id="corr-s4-ub13-fade-all",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m11_fade_all, m11_fade_all_err = ac06.project_m11_fade_snapshot(
        ub13_fade_all_gate, trade_date=t_day
    )
    v_ub13_fade_cmd = (
        "cmd:iso:FORMAL_FADE_CMD:2026-12-03:FORMAL_FADE_LEDGER_AS_OF:r78"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="FORMAL_FADE_CMD",
        version=v_ub13_fade_cmd, trade_date=t_day, ledger_as_of=t_day_10,
        cutoff_at=t_cut, origin_kind="COMMAND",
        records=[ub13_fade_cmd_conf, ub13_fade_cmd_exit],
        coverage_items=[
            _ub13_cov_item("FORMAL_FADE_CMD",
                           ("cmd-test-ub13-a", "cyc-ub13-a1"),
                           "VERIFIED_PRESENT", v_ub13_fade_cmd, t_day_10),
            _ub13_cov_item("FORMAL_FADE_CMD",
                           ("cmd-test-ub13-live", "cyc-ub13-live1"),
                           "VERIFIED_ABSENT", v_ub13_fade_cmd, t_day_10),
        ],
        command_refs=["cmd-ub13-exit-a"], authorization_refs=["oa-iso-0001"],
        revision=78, registry_entry_id="svr-s4-ub13-fade-cmd",
    )
    ub13_fade_cmd_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="FORMAL_FADE_CMD", snapshot_version=v_ub13_fade_cmd,
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-ub13-fade-cmd",
        correlation_id="corr-s4-ub13-fade-cmd",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m11_fade_cmd, m11_fade_cmd_err = ac06.project_m11_fade_snapshot(
        ub13_fade_cmd_gate, trade_date=t_day
    )
    step(
        "ub13_fade_all_baseline_unknown_and_cmd_complete",
        ub13_fade_all_gate.read_status == "UNKNOWN"
        and ub13_fade_all_gate.envelope.records == ()
        and m11_fade_all_err is None
        and m11_fade_all.read_status is ArtifactStatus.UNKNOWN
        and m11_fade_all.entries == ()
        and any(d.code == UB13_BASELINE_REASON_CODE
                for d in m11_fade_all.diagnostics)
        and ub13_fade_cmd_gate.read_status == "COMPLETE"
        and m11_fade_cmd_err is None
        and m11_fade_cmd.read_status is ArtifactStatus.COMPLETE
        and len(m11_fade_cmd.entries) == 2
        and not any(d.code == UB13_BASELINE_REASON_CODE
                    for d in ub13_fade_cmd_gate.diagnostics),
        "UB-13 fade all-baseline -> UNKNOWN (entries=(), "
        "BASELINE_CMD_TIME_UNAVAILABLE) + pure CMD control -> COMPLETE "
        "(EXITED_FORMAL_FADE + LIVE_EXISTING, zero UB-13 diag)",
    )

    # UB13-7: Non-time-field LiveScopeEntryView (M10 & M11) projects
    # COMPLETE from verified INITIALIZATION_BASELINE registry + scope
    v_ub13_reg_base = (
        "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r79"
    )
    v_ub13_scope_base = (
        "cmd:iso:LIVE_SCOPE:2026-12-03:LIVE_SCOPE_LEDGER_AS_OF:r79"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY",
        version=v_ub13_reg_base, trade_date=t_day, ledger_as_of=t_t1_eod,
        cutoff_at=t_cut, origin_kind="INITIALIZATION",
        records=[{
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": "cmd-test-ub13-live",
            "canonical_subject_key": "subj:cmd-test-ub13-live",
            "identity_cycle_id": "cyc-ub13-live1",
            "identity_status": None,
            "is_live": True,
            "valid_from": "2026-12-01",
            "valid_to": None,
            "current_scope_version": "scope-ub13-base-v1",
            **_rh_baseline_header("CMD_IDENTITY"),
        }],
        coverage_items=[
            _ub13_cov_item("REGISTRY_LIVE_IDENTITY",
                           ("cmd-test-ub13-live",),
                           "VERIFIED_PRESENT", v_ub13_reg_base, t_t1_eod),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=79,
        registry_entry_id="svr-s4-ub13-reg-base",
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="LIVE_SCOPE",
        version=v_ub13_scope_base, trade_date=t_day, ledger_as_of=t_t1_eod,
        cutoff_at=t_cut, origin_kind="INITIALIZATION",
        records=[{
            "record_kind": "SCOPE_RECORD",
            "mainline_id": "cmd-test-ub13-live",
            "identity_cycle_id": "cyc-ub13-live1",
            "scope_version": "scope-ub13-base-v1",
            "member_root_ids": ["root-ub13-1"],
            "member_stock_ids": ["600519.SH"],
            "scope_members_verified": True,
            "member_overrides": [],
            "source_asset_ref": "asset:ub13:scope",
            "source_version_ref": "v-ub13-scope-src",
            "source_digest": _RH_SHA_BASE,
            "source_as_of": t_t1_eod.isoformat(),
            "source_cutoff_at": t_t1_eod.isoformat(),
            "root_member_mapping_ref": "map:ub13:1",
            "valid_from": "2026-12-01",
            "valid_to": None,
            **_rh_baseline_header("CMD_SCOPE"),
        }],
        coverage_items=[
            _ub13_cov_item("LIVE_SCOPE", ("cmd-test-ub13-live",),
                           "VERIFIED_PRESENT", v_ub13_scope_base, t_t1_eod),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=79,
        registry_entry_id="svr-s4-ub13-scope-base",
    )
    ub13_reg_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY",
        snapshot_version=v_ub13_reg_base, trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ub13-reg-base",
        correlation_id="corr-s4-ub13-reg-base",
        run_scope=run_scope, calendar_port=cal_port,
    )
    ub13_scope_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="LIVE_SCOPE",
        snapshot_version=v_ub13_scope_base, trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-ub13-scope-base",
        correlation_id="corr-s4-ub13-scope-base",
        run_scope=run_scope, calendar_port=cal_port,
    )
    m10_live_v = ac06._verify_m10_live_scope(
        ub13_reg_gate, ub13_scope_gate,
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-ub13-live-m10",
        cal_port=cal_port,
    )
    m11_live_v = ac06._verify_m11_live_scope(
        ub13_reg_gate, ub13_scope_gate,
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-ub13-live-m11",
    )
    step(
        "ub13_live_scope_baseline_projects_complete_unharmed",
        ub13_reg_gate.read_status == "COMPLETE"
        and ub13_scope_gate.read_status == "COMPLETE"
        and ub13_reg_gate.ub13_keys == frozenset()
        and ub13_scope_gate.ub13_keys == frozenset()
        and not any(d.code == UB13_BASELINE_REASON_CODE
                    for d in (*ub13_reg_gate.diagnostics,
                              *ub13_scope_gate.diagnostics))
        and m10_live_v.status == "VERIFIED"
        and m11_live_v.status == "VERIFIED",
        f"UB-13 non-time-field LiveScopeEntryView control: verified "
        f"INITIALIZATION_BASELINE REGISTRY_LIVE_IDENTITY + LIVE_SCOPE -> "
        f"COMPLETE (zero UB-13 diag), M10 ({m10_live_v.detail}) & "
        f"M11 ({m11_live_v.detail}) both VERIFIED",
    )

    # =====================================================================
    # RH-REG-02 Option B (Tony 2026-12-25) live 5434 probes:
    # write-side _validate_snapshot_coverage & read-side G10 parity on
    # INITIALIZATION_BASELINE valid_from <= local_date_utc8(ledger_as_of)
    # =====================================================================
    def _rh_reg02_write_check(dom_name: str, rec: dict) -> str | None:
        key = write_set._record_object_key(rec)
        enum_b, items_b, st_b, empty_b = write_set._build_snapshot_coverage(
            dom_name,
            universe_keys=[key],
            records=[rec],
            historical_records=[],
            snapshot_version=f"v-rhreg02-probe-{dom_name}",
            ledger_as_of_iso=t_t1_eod.isoformat(),
            enumeration_verified=True,
            enumeration_source_ref=f"enum:rhreg02:probe:{dom_name}",
        )
        try:
            write_set._validate_snapshot_coverage(
                dom_name,
                enumeration=enum_b,
                items=items_b,
                records=[rec],
                historical_records=[],
                same_day_role_changes=[],
                coverage_status=st_b,
                is_verified_legal_empty=empty_b,
                cutoff_at=t_t1_eod.isoformat(),
                trade_date=t_day.isoformat(),
            )
        except write_set.Slice2Blocked as exc:
            return exc.failure_code
        return None

    # RH-REG-02 Step 1 (negative): baseline SCOPE / REGISTRY / ROLE with
    # valid_from == trade_date (2026-12-03 > watermark date 2026-12-02)
    # -> write-side BLOCKED (SNAPSHOT_COVERAGE_VALIDATION_FAILED) AND
    # live 5434 DB G01-G14 read-side ST5 (G10_TEMPORAL_CHAIN_VIOLATION)
    _rh_reg02_bad_scope = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": "cmd-test-rhreg02-bad",
        "identity_cycle_id": "cyc-rhreg02-bad1",
        "scope_version": "scope-rhreg02-bad-v1",
        "member_root_ids": ["root-rhreg02-1"],
        "member_stock_ids": ["600519.SH"],
        "scope_members_verified": True,
        "member_overrides": [],
        "source_asset_ref": "asset:rhreg02:scope",
        "source_version_ref": "v-rhreg02-scope-src",
        "source_digest": _RH_SHA_BASE,
        "source_as_of": t_t1_eod.isoformat(),
        "source_cutoff_at": t_t1_eod.isoformat(),
        "root_member_mapping_ref": "map:rhreg02:1",
        "valid_from": "2026-12-03",
        "valid_to": None,
        **_rh_baseline_header("CMD_SCOPE"),
    }
    _rh_reg02_bad_reg = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "cmd-test-rhreg02-bad",
        "canonical_subject_key": "subj:cmd-test-rhreg02-bad",
        "identity_cycle_id": "cyc-rhreg02-bad1",
        "identity_status": "confirmed",
        "is_live": True,
        "valid_from": "2026-12-03",
        "valid_to": None,
        "current_scope_version": "scope-rhreg02-bad-v1",
        **_rh_baseline_header("CMD_IDENTITY"),
    }
    _rh_reg02_bad_role = {
        "record_kind": "ROLE_TENURE",
        "role_record_id": "role-rhreg02-bad-01",
        "mainline_id": "cmd-test-rhreg02-bad",
        "identity_cycle_id": "cyc-rhreg02-bad1",
        "role_type": "FORMAL_LEADER",
        "stock_id": "600519.SH",
        "valid_from": "2026-12-03",
        "valid_to": None,
        "effective_from": "2026-12-03",
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **_rh_baseline_header("CMD_ROLE"),
    }
    _w_bad_scope = _rh_reg02_write_check("LIVE_SCOPE", _rh_reg02_bad_scope)
    _w_bad_reg = _rh_reg02_write_check(
        "REGISTRY_LIVE_IDENTITY", _rh_reg02_bad_reg)
    _w_bad_role = _rh_reg02_write_check(
        "PRIOR_ROLE_T_MINUS_1", _rh_reg02_bad_role)

    v_rh_reg02_bad_scope = (
        "cmd:iso:LIVE_SCOPE:2026-12-03:REGISTRY_LEDGER_AS_OF:r80"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="LIVE_SCOPE",
        version=v_rh_reg02_bad_scope,
        trade_date=t_day, ledger_as_of=t_t1_eod, cutoff_at=t_cut,
        origin_kind="INITIALIZATION",
        records=[_rh_reg02_bad_scope],
        coverage_items=[
            _ub13_cov_item("LIVE_SCOPE", ("cmd-test-rhreg02-bad",),
                           "VERIFIED_PRESENT", v_rh_reg02_bad_scope,
                           t_t1_eod),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=80,
        registry_entry_id="svr-s4-rhreg02-bad-scope",
    )
    rh_reg02_bad_read = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="LIVE_SCOPE",
        snapshot_version=v_rh_reg02_bad_scope,
        trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-rhreg02-bad-scope",
        correlation_id="corr-s4-rhreg02-bad-scope",
        run_scope=run_scope, calendar_port=cal_port,
    )
    rh_reg02_bad_audit = ac06.read_audit_access_record(
        dbname, rh_reg02_bad_read.audit_id)
    step(
        "rh_reg02_write_and_read_gates_block_baseline_valid_from_after_watermark",
        _w_bad_scope == "SNAPSHOT_COVERAGE_VALIDATION_FAILED"
        and _w_bad_reg == "SNAPSHOT_COVERAGE_VALIDATION_FAILED"
        and _w_bad_role == "SNAPSHOT_COVERAGE_VALIDATION_FAILED"
        and rh_reg02_bad_read.truth_code == "ST5"
        and rh_reg02_bad_read.read_status == "BLOCKED"
        and rh_reg02_bad_read.envelope is None
        and any(d.code == "G10_TEMPORAL_CHAIN_VIOLATION"
                for d in rh_reg02_bad_read.diagnostics)
        and rh_reg02_bad_audit is not None
        and rh_reg02_bad_audit["auth_decision"] == "DENIED"
        and rh_reg02_bad_audit["deny_reason_code"]
        == "G10_TEMPORAL_CHAIN_VIOLATION",
        f"RH-REG-02 Option B parity negative: baseline valid_from=2026-12-03 > "
        f"watermark local date 2026-12-02 -> write gate BLOCKED "
        f"(SCOPE={_w_bad_scope}, REG={_w_bad_reg}, ROLE={_w_bad_role}) & "
        f"live 5434 G01-G14 read gate ST5 (G10_TEMPORAL_CHAIN_VIOLATION, "
        f"audit={rh_reg02_bad_audit['audit_id']} DENIED)",
    )

    # RH-REG-02 Step 2 (positive): baseline Scope & Registry with original
    # issuance date valid_from == watermark date (2026-12-02 <= 2026-12-02)
    # pass both write-side _validate_snapshot_coverage AND live 5434
    # G01-G14 read gate + real M10/M11 live-scope consumer adapters
    _rh_reg02_ok_reg = {
        **_rh_reg02_bad_reg,
        "mainline_id": "cmd-test-rhreg02-ok",
        "canonical_subject_key": "subj:cmd-test-rhreg02-ok",
        "identity_cycle_id": "cyc-rhreg02-ok1",
        "current_scope_version": "scope-rhreg02-ok-v1",
        "valid_from": "2026-12-02",
    }
    _rh_reg02_ok_scope = {
        **_rh_reg02_bad_scope,
        "mainline_id": "cmd-test-rhreg02-ok",
        "identity_cycle_id": "cyc-rhreg02-ok1",
        "scope_version": "scope-rhreg02-ok-v1",
        "valid_from": "2026-12-02",
    }
    _w_ok_reg = _rh_reg02_write_check(
        "REGISTRY_LIVE_IDENTITY", _rh_reg02_ok_reg)
    _w_ok_scope = _rh_reg02_write_check("LIVE_SCOPE", _rh_reg02_ok_scope)

    v_rh_reg02_ok_reg = (
        "cmd:iso:REGISTRY_LIVE_IDENTITY:2026-12-03:REGISTRY_LEDGER_AS_OF:r81"
    )
    v_rh_reg02_ok_scope = (
        "cmd:iso:LIVE_SCOPE:2026-12-03:REGISTRY_LEDGER_AS_OF:r81"
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="REGISTRY_LIVE_IDENTITY",
        version=v_rh_reg02_ok_reg,
        trade_date=t_day, ledger_as_of=t_t1_eod, cutoff_at=t_cut,
        origin_kind="INITIALIZATION",
        records=[_rh_reg02_ok_reg],
        coverage_items=[
            _ub13_cov_item("REGISTRY_LIVE_IDENTITY", ("cmd-test-rhreg02-ok",),
                           "VERIFIED_PRESENT", v_rh_reg02_ok_reg, t_t1_eod),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=81,
        registry_entry_id="svr-s4-rhreg02-ok-reg",
    )
    _seed_ac06_snapshot_and_registry(
        mfx, env=env, domain_name="LIVE_SCOPE",
        version=v_rh_reg02_ok_scope,
        trade_date=t_day, ledger_as_of=t_t1_eod, cutoff_at=t_cut,
        origin_kind="INITIALIZATION",
        records=[_rh_reg02_ok_scope],
        coverage_items=[
            _ub13_cov_item("LIVE_SCOPE", ("cmd-test-rhreg02-ok",),
                           "VERIFIED_PRESENT", v_rh_reg02_ok_scope, t_t1_eod),
        ],
        command_refs=[], authorization_refs=["ia-mx-0001"],
        run_manifest_ref="im-mx-0001", revision=81,
        registry_entry_id="svr-s4-rhreg02-ok-scope",
    )
    rh_reg02_ok_reg_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="REGISTRY_LIVE_IDENTITY",
        snapshot_version=v_rh_reg02_ok_reg,
        trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-rhreg02-ok-reg",
        correlation_id="corr-s4-rhreg02-ok-reg",
        run_scope=run_scope, calendar_port=cal_port,
    )
    rh_reg02_ok_scope_gate = ac06.read_formal_snapshot_g01_g14(
        dbname, caller_pid=M12, env_kind="ISOLATED",
        snapshot_domain="LIVE_SCOPE",
        snapshot_version=v_rh_reg02_ok_scope,
        trade_date=t_day, cutoff_at=t_cut,
        run_id="run-s4-rhreg02-ok-scope",
        correlation_id="corr-s4-rhreg02-ok-scope",
        run_scope=run_scope, calendar_port=cal_port,
    )
    rh_reg02_m10_v = ac06._verify_m10_live_scope(
        rh_reg02_ok_reg_gate, rh_reg02_ok_scope_gate,
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-rhreg02-ok-m10",
        cal_port=cal_port,
    )
    rh_reg02_m11_v = ac06._verify_m11_live_scope(
        rh_reg02_ok_reg_gate, rh_reg02_ok_scope_gate,
        trade_date=t_day, cutoff_at=t_cut, run_id="run-s4-rhreg02-ok-m11",
    )
    step(
        "rh_reg02_baseline_scope_valid_from_le_watermark_write_and_read_pass",
        _w_ok_reg is None
        and _w_ok_scope is None
        and rh_reg02_ok_reg_gate.read_status == "COMPLETE"
        and rh_reg02_ok_reg_gate.truth_code == "ST1"
        and rh_reg02_ok_scope_gate.read_status == "COMPLETE"
        and rh_reg02_ok_scope_gate.truth_code == "ST1"
        and rh_reg02_m10_v.status == "VERIFIED"
        and rh_reg02_m11_v.status == "VERIFIED",
        f"RH-REG-02 Option B positive boundary: baseline REGISTRY+SCOPE with "
        f"valid_from=2026-12-02 == watermark local date 2026-12-02 -> write "
        f"gate PASS, live 5434 G01-G14 COMPLETE (ST1), M10 ({rh_reg02_m10_v.detail}) "
        f"& M11 ({rh_reg02_m11_v.detail}) VERIFIED",
    )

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
