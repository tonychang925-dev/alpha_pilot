"""CMD slice-4: controlled-entry service layer over the isolated CMD
database (PostgreSQL form).

Segment 1 bodies (acceptance binding slice):

* PERM-38b (frozen design SS8.2 item 4, SS13.12.2): the controlled
  failure-audit interface.  The caller is authenticated from its own
  database session through ``cmd_sec.verify_current_principal`` --
  never from payload claims.  An EXECUTION_FAILURE report lands only
  when the measured caller equals the target attempt's recorded
  executor / producer principal.  A report about another principal's
  attempt is BLOCKED, and the rejection itself is recorded by
  CMD_FAILURE_AUDITOR as an ADMISSION_REJECTION row whose principal
  triple is the measured caller (the would-be forger), never the
  target.  An unauthenticated caller is BLOCKED and recorded with an
  all-NULL principal triple (SS8.2: an unauthenticated request never
  forges a principal reference).  All failure-audit rows are written
  by the failure auditor's own session, per SS8.2 items 2-3.

  SS8.2 item 3 failure-terminal pairing (slice-4 segment-1 fix,
  method A): a landed EXECUTION_FAILURE report is written by the
  failure auditor in ONE transaction on its own connection -- the
  FailedAttemptAuditLedger row (rollback_confirmed and
  failure_outcome taken from the report parameters, never
  hardcoded), the paired CommandAttemptResultEventLedger failure
  terminal (failure_audit_ref bound to the audit row, recorded_by
  the auditor), and, for a deterministic rejection, the
  QueueVersionEventLedger COMMAND_BLOCKED_TERMINAL row releasing
  the queue topic.  Any failed write rolls the whole package back;
  the error propagates.  The outcome is derived mechanically from
  the reported termination kind: DETERMINISTIC_REJECTION ->
  BLOCKED, TECHNICAL_FAILURE -> FAILED (SS8.2 item 3 / SS3.9.2).
  Re-reporting the same request completes a pair that is already
  landed instead of duplicating it.

* ENV-18 (frozen design SS13.12.3, SS9.2.1, SS9.11 G03): the M12
  read gate's environment first criterion.  The presented
  environment binding is derived mechanically from the real
  database identity (pg_control_system / database oid / schema
  oid) plus the environment kind -- never payload-reported.  When
  the presented binding differs from the persisted row's binding
  digest the gate returns ST5 and withholds the payload; on
  equality the row is returned through the reader's own session.

Every operation runs through real login-role sessions; no doubles
anywhere in the chain.  Formal verdicts stay NOT_RUN; this module
is isolated live evidence only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib

import psycopg2

from core.contracts.cmd import EnvironmentBinding, digest_of
from source_adapters.market import cmd_identity_postgres as identity

KIND_OF_PID = {pid: kind for kind, _group, pid in identity.PRINCIPALS}
KIND_OF_PID[identity.FIXTURE_PRINCIPAL_ID] = identity.FIXTURE_KIND
AUDITOR_PID = next(
    pid for kind, _group, pid in identity.PRINCIPALS
    if kind == "CMD_FAILURE_AUDITOR")

# SS8.2 closes failure_code only as "non-empty canonical code"; the
# caller-mismatch rejection has no literal code in the frozen
# design, so this self-chosen code is registered as S4-REG-01 for
# Mira's ruling.  CALLER_UNAUTHENTICATED is the literal already
# used by the frozen SS8.2 fixture family.
CALLER_MISMATCH_CODE = "FAILURE_REPORT_CALLER_MISMATCH"
UNAUTHENTICATED_CODE = "CALLER_UNAUTHENTICATED"
# SS8.2 closes failure_code only as "non-empty canonical code"; an
# authenticated report naming an attempt that does not exist has no
# literal code in the frozen design either, so this self-chosen
# code is registered as S4-REG-04 for Mira's ruling.
ATTEMPT_NOT_FOUND_CODE = "ATTEMPT_NOT_FOUND"

# SS8.2 item 3 / SS3.9.2: the self-report path accepts exactly the
# two failure termination kinds; the failure outcome is derived
# mechanically (deterministic rejection rollback -> BLOCKED,
# technical fault rollback -> FAILED), never chosen freely.
TERMINATION_OUTCOMES = {
    "DETERMINISTIC_REJECTION": "BLOCKED",
    "TECHNICAL_FAILURE": "FAILED",
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class FailureReportResult:
    status: str  # "LANDED" or "BLOCKED"
    failed_audit_id: str
    failure_code: str
    failure_outcome: str = "BLOCKED"
    attempt_result_event_id: str = None
    queue_event_id: str = None


def authenticate_caller(dbname: str, caller_pid: str,
                        binding_digest: str):
    """Measure the caller from its own database session.

    Returns the measured principal triple, or None when the session
    principal does not verify (unknown principal id, revoked
    identity, or registration mismatch).  Transport errors are not
    swallowed: they propagate to the caller of the interface.
    """
    kind = KIND_OF_PID.get(caller_pid)
    if kind is None:
        return None
    conn = identity.role_connection(dbname, caller_pid)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cmd_sec.verify_current_principal("
                "%s, %s, %s, %s, %s)",
                (binding_digest, caller_pid, kind,
                 identity.registration_id_for(caller_pid), [kind]))
            ok = bool(cur.fetchone()[0])
    finally:
        conn.close()
    if not ok:
        return None
    return {
        "principal_id": caller_pid,
        "principal_kind": kind,
        "principal_verified_identity_ref":
            identity.registration_id_for(caller_pid),
    }


def _failed_audit_id(request_ref: str, failure_code: str) -> str:
    raw = f"{request_ref}|{failure_code}".encode("utf-8")
    return "faa-s4-" + hashlib.sha256(raw).hexdigest()[:24]


def _faa_fields(*, failed_audit_id: str, attempt_id, attempt_kind: str,
                command_id, failure_class: str, failure_code: str,
                failure_detail_ref: str, request_ref: str, principal,
                binding_digest: str, observed_at: datetime,
                failure_outcome: str,
                rollback_confirmed: bool) -> dict:
    return {
        "attempt_id": attempt_id,
        "attempt_kind": attempt_kind,
        "command_id": command_id,
        "environment_binding": binding_digest,
        "failed_audit_id": failed_audit_id,
        "failure_class": failure_class,
        "failure_code": failure_code,
        "failure_detail_ref": failure_detail_ref,
        "failure_outcome": failure_outcome,
        "observed_at": observed_at,
        "principal_id": principal["principal_id"] if principal else None,
        "principal_kind":
            principal["principal_kind"] if principal else None,
        "principal_verified_identity_ref":
            principal["principal_verified_identity_ref"]
            if principal else None,
        "production_manifest_ref": None,
        "request_ref": request_ref,
        "rollback_confirmed": rollback_confirmed,
    }


_FAA_INSERT_SQL = """
    INSERT INTO cmd_core.failed_attempt_audit_ledger (
        failed_audit_id, attempt_id, command_id,
        attempt_kind, failure_class, failure_code,
        failure_outcome, failure_detail_ref,
        request_ref, production_manifest_ref,
        rollback_confirmed, principal_id,
        principal_kind,
        principal_verified_identity_ref,
        environment_binding_digest, observed_at,
        audit_digest)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
            %s, %s, %s, %s, %s, %s, %s)
    """


def _insert_faa(cur, fields: dict, binding_digest: str) -> None:
    audit_digest = digest_of("FailedAttemptAuditRecord", fields)
    cur.execute(
        _FAA_INSERT_SQL,
        (fields["failed_audit_id"], fields["attempt_id"],
         fields["command_id"], fields["attempt_kind"],
         fields["failure_class"], fields["failure_code"],
         fields["failure_outcome"], fields["failure_detail_ref"],
         fields["request_ref"], None, fields["rollback_confirmed"],
         fields["principal_id"], fields["principal_kind"],
         fields["principal_verified_identity_ref"],
         binding_digest, fields["observed_at"], audit_digest))


def _land_faa(dbname: str, *, failed_audit_id: str, attempt_id,
              attempt_kind: str, command_id, failure_class: str,
              failure_code: str, failure_detail_ref: str,
              request_ref: str, principal, binding_digest: str,
              observed_at: datetime) -> str:
    """Land one FailedAttemptAuditRecord through the failure
    auditor's own session (SS8.2: CMD_FAILURE_AUDITOR is the only
    writer).  Idempotent on failed_audit_id.  Used for the
    ADMISSION_REJECTION branches, whose outcome is BLOCKED by
    definition; EXECUTION_FAILURE reports go through
    _land_failure_pair so the SS8.2 item-3 terminal pairing lands
    in the same transaction."""
    fields = _faa_fields(
        failed_audit_id=failed_audit_id, attempt_id=attempt_id,
        attempt_kind=attempt_kind, command_id=command_id,
        failure_class=failure_class, failure_code=failure_code,
        failure_detail_ref=failure_detail_ref,
        request_ref=request_ref, principal=principal,
        binding_digest=binding_digest, observed_at=observed_at,
        failure_outcome="BLOCKED", rollback_confirmed=True)
    conn = identity.role_connection(dbname, AUDITOR_PID)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE failed_audit_id = %s", (failed_audit_id,))
            if int(cur.fetchone()[0]) == 0:
                _insert_faa(cur, fields, binding_digest)
        conn.commit()
    finally:
        conn.close()
    return failed_audit_id


def _auditor_triple() -> dict:
    return {
        "principal_id": AUDITOR_PID,
        "principal_kind": KIND_OF_PID[AUDITOR_PID],
        "principal_verified_identity_ref":
            identity.registration_id_for(AUDITOR_PID),
    }


def _paired_ids(attempt_id: str, failed_audit_id: str):
    care_id = "care-s4-" + hashlib.sha256(
        f"{attempt_id}|{failed_audit_id}".encode("utf-8")
    ).hexdigest()[:24]
    return care_id


def _read_queue_version_id(dbname: str, caller_pid: str,
                           command_id: str):
    """Resolve the command's queue version through the caller's
    own session (the draft ledger's SELECT policy admits the
    executor role; the failure auditor's role is not admitted
    there, so this read belongs to the caller leg).  Returns the
    queue_version_id or None."""
    conn = identity.role_connection(dbname, caller_pid)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT queue_version_id FROM "
                "cmd_core.command_draft_ledger "
                "WHERE command_id = %s", (command_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def _read_blocked_terminal(dbname: str, caller_pid: str,
                           queue_version_id: str):
    """Read the queue version's COMMAND_BLOCKED_TERMINAL, if one
    already landed, through the caller's own session.  This read
    also belongs to the caller leg: the queue ledger's SELECT
    policy cannot be evaluated by the failure auditor's
    deliberately narrow session (its proposer branch reaches
    tables the auditor may not read -- measured, slice-4 segment-1
    fix), while the executor / draft-builder sessions read it
    directly.  The read only routes idempotency; the release
    write itself still has to pass the queue ledger's INSERT
    policy inside the auditor's transaction.  Returns
    (event_id, linked_record_ref) or None."""
    conn = identity.role_connection(dbname, caller_pid)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT event_id, linked_record_ref FROM "
                "cmd_core.queue_version_event_ledger "
                "WHERE queue_version_id = %s AND event_kind = "
                "'COMMAND_BLOCKED_TERMINAL'", (queue_version_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    return (row[0], row[1]) if row else None


def _land_failure_pair(dbname: str, *, attempt: dict, caller: dict,
                       failure_code: str, failure_detail_ref: str,
                       request_ref: str, binding_digest: str,
                       termination_kind: str,
                       queue_version_id,
                       existing_terminal,
                       observed_at: datetime):
    """SS8.2 item 3: land the EXECUTION_FAILURE audit row and its
    paired failure terminal in ONE transaction on the failure
    auditor's own connection, in the fixed order audit row ->
    result event -> (deterministic rejection only) queue terminal
    event.  rollback_confirmed is True here by interface contract
    (the caller reports a main transaction it measured as rolled
    back); failure_outcome is derived from termination_kind.
    Re-reporting the same request completes the already-landed
    pair instead of duplicating it; a conflicting terminal already
    bound to another audit row makes the result-event insert fail
    and rolls the whole package back, leaving zero residue."""
    outcome = TERMINATION_OUTCOMES[termination_kind]
    fid = _failed_audit_id(request_ref, failure_code)
    care_id = _paired_ids(attempt["attempt_id"], fid)
    auditor = _auditor_triple()
    qve_id = None
    if existing_terminal is not None:
        if existing_terminal[1] != care_id:
            raise ValueError(
                "controlled failure-audit interface: queue "
                f"version {queue_version_id!r} is already "
                f"terminal under {existing_terminal[0]} linked "
                f"to {existing_terminal[1]}, cannot rebind to "
                f"this report's terminal {care_id}")
        qve_id = existing_terminal[0]
    conn = identity.role_connection(dbname, AUDITOR_PID)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT attempt_id, failure_outcome FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE failed_audit_id = %s", (fid,))
            existing_faa = cur.fetchone()
            if existing_faa is None:
                _insert_faa(cur, _faa_fields(
                    failed_audit_id=fid,
                    attempt_id=attempt["attempt_id"],
                    attempt_kind="COMMAND_ATTEMPT",
                    command_id=attempt["command_id"],
                    failure_class="EXECUTION_FAILURE",
                    failure_code=failure_code,
                    failure_detail_ref=failure_detail_ref,
                    request_ref=request_ref, principal=caller,
                    binding_digest=binding_digest,
                    observed_at=observed_at,
                    failure_outcome=outcome,
                    rollback_confirmed=True), binding_digest)
            elif (existing_faa[0] != attempt["attempt_id"]
                    or existing_faa[1] != outcome):
                raise ValueError(
                    "controlled failure-audit interface: request "
                    f"{request_ref!r} already landed as audit "
                    f"{fid} with attempt/outcome {existing_faa}, "
                    f"cannot rebind to {attempt['attempt_id']}/"
                    f"{outcome}")
            cur.execute(
                "SELECT attempt_result_event_id, failure_audit_ref "
                "FROM cmd_core.command_attempt_result_event_ledger "
                "WHERE attempt_id = %s AND result_status IN "
                "('SUCCEEDED', 'BLOCKED', 'FAILED')",
                (attempt["attempt_id"],))
            existing_care = cur.fetchone()
            paired = (existing_care is not None
                      and existing_care[1] == fid)
            if not paired:
                fields = {
                    "attempt_id": attempt["attempt_id"],
                    "attempt_result_event_id": care_id,
                    "attempt_termination_kind": termination_kind,
                    "command_group_id": attempt["command_group_id"],
                    "command_id": attempt["command_id"],
                    "execution_idempotency_key":
                        attempt["execution_idempotency_key"],
                    "executor_principal_id":
                        attempt["executor_principal_id"],
                    "executor_principal_kind":
                        attempt["executor_principal_kind"],
                    "executor_verified_identity_ref":
                        attempt["executor_verified_identity_ref"],
                    "failure_audit_ref": fid,
                    "finished_at": observed_at,
                    "group_attempt_id": attempt["group_attempt_id"],
                    "receipt_ref": None,
                    "recorded_by_principal_id":
                        auditor["principal_id"],
                    "recorded_by_principal_kind":
                        auditor["principal_kind"],
                    "recorded_by_verified_identity_ref":
                        auditor["principal_verified_identity_ref"],
                    "result_status": outcome,
                }
                result_digest = digest_of(
                    "CommandAttemptResultEvent", fields)
                cur.execute(
                    """
                    INSERT INTO
                    cmd_core.command_attempt_result_event_ledger (
                        attempt_result_event_id, attempt_id,
                        group_attempt_id, command_group_id,
                        command_id, execution_idempotency_key,
                        result_status, attempt_termination_kind,
                        failure_audit_ref, receipt_ref,
                        executor_principal_id,
                        executor_principal_kind,
                        executor_verified_identity_ref,
                        recorded_by_principal_id,
                        recorded_by_principal_kind,
                        recorded_by_verified_identity_ref,
                        environment_binding_digest, finished_at,
                        result_digest)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                            NULL, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s)
                    """,
                    (care_id, attempt["attempt_id"],
                     attempt["group_attempt_id"],
                     attempt["command_group_id"],
                     attempt["command_id"],
                     attempt["execution_idempotency_key"],
                     outcome, termination_kind, fid,
                     attempt["executor_principal_id"],
                     attempt["executor_principal_kind"],
                     attempt["executor_verified_identity_ref"],
                     auditor["principal_id"],
                     auditor["principal_kind"],
                     auditor["principal_verified_identity_ref"],
                     binding_digest, observed_at, result_digest))
            if (termination_kind == "DETERMINISTIC_REJECTION"
                    and existing_terminal is None):
                qve_id = "qve-s4-" + hashlib.sha256(
                    f"{queue_version_id}|{care_id}".encode("utf-8")
                ).hexdigest()[:24]
                # Insert under a savepoint as the race backstop
                # behind the caller-leg existence read: a
                # conflict on the terminal-state unique index
                # alone proves the release already landed and is
                # absorbed at the savepoint -- every other error
                # still rolls the whole package back.
                cur.execute("SAVEPOINT s4_qve_insert")
                try:
                    cur.execute(
                        """
                        INSERT INTO
                        cmd_core.queue_version_event_ledger (
                            event_id, queue_version_id,
                            environment_binding_digest, theme_id,
                            event_kind, actor_principal_id,
                            actor_principal_kind,
                            actor_verified_identity_ref,
                            held_reason, held_from_state,
                            linked_record_kind, linked_record_ref,
                            occurred_at, event_digest)
                        VALUES (%s, %s, %s, NULL,
                                'COMMAND_BLOCKED_TERMINAL',
                                %s, %s, %s, NULL, NULL,
                                'SINGLE_ATTEMPT_RESULT_EVENT', %s,
                                %s, %s)
                        """,
                        (qve_id, queue_version_id, binding_digest,
                         auditor["principal_id"],
                         auditor["principal_kind"],
                         auditor["principal_verified_identity_ref"],
                         care_id, observed_at,
                         hashlib.sha256(
                             f"qve:{qve_id}".encode("utf-8")
                         ).hexdigest()))
                except psycopg2.errors.UniqueViolation as exc:
                    if (exc.diag.constraint_name
                            != "uq_qve_terminal_state"):
                        raise
                    cur.execute(
                        "ROLLBACK TO SAVEPOINT s4_qve_insert")
                cur.execute("RELEASE SAVEPOINT s4_qve_insert")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return fid, care_id, qve_id


def _read_attempt(dbname: str, attempt_id: str):
    """Read the target command attempt through the failure
    auditor's own session (ca_select_policy admits the auditor
    role).  Returns the row dict or None."""
    conn = identity.role_connection(dbname, AUDITOR_PID)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT attempt_id, command_id, "
                "executor_principal_id, executor_principal_kind, "
                "executor_verified_identity_ref, "
                "environment_binding_digest, "
                "execution_idempotency_key, group_attempt_id, "
                "command_group_id FROM "
                "cmd_core.command_attempt_ledger "
                "WHERE attempt_id = %s", (attempt_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "attempt_id": row[0],
        "command_id": row[1],
        "executor_principal_id": row[2],
        "executor_principal_kind": row[3],
        "executor_verified_identity_ref": row[4],
        "environment_binding_digest": row[5],
        "execution_idempotency_key": row[6],
        "group_attempt_id": row[7],
        "command_group_id": row[8],
    }


def report_execution_failure(dbname: str, *, caller_pid: str,
                             attempt_id: str, failure_code: str,
                             failure_detail_ref: str,
                             request_ref: str, binding_digest: str,
                             termination_kind: str,
                             rollback_confirmed: bool,
                             observed_at: datetime = None,
                             ) -> FailureReportResult:
    """The SS8.2 controlled failure-audit interface (PERM-38b body).

    Authentication precedes attempt resolution: an unauthenticated
    caller is rejected before the target attempt is read, and the
    rejection lands with attempt_kind NONE and an all-NULL
    principal triple.  An authenticated caller reporting another
    principal's attempt is BLOCKED and the rejection lands as an
    ADMISSION_REJECTION bound to the target attempt with the
    measured caller as principal.  An authenticated caller naming
    an attempt that does not exist is BLOCKED and the rejection
    lands as an ADMISSION_REJECTION with attempt_kind NONE (no
    nonexistent attempt is bound; registered as S4-REG-04).

    A caller reporting its own attempt lands the SS8.2 item-3
    pair: the EXECUTION_FAILURE audit row and the paired failure
    terminal, in one auditor transaction (see _land_failure_pair).
    Parameter contract (registered as S4-REG-05): termination_kind
    and rollback_confirmed are both required parameters with no
    defaults -- omitting either is a call error, never a silent
    assumption.  termination_kind is closed to
    DETERMINISTIC_REJECTION / TECHNICAL_FAILURE and
    the failure outcome is derived from it mechanically;
    rollback_confirmed must be exactly True -- the caller reports
    a main transaction it measured as rolled back.  An unconfirmed
    rollback is not a failure terminal at all (it belongs to the
    executor's own COMMIT_UNKNOWN result event), so the interface
    refuses it with an explicit error and lands nothing.
    """
    observed_at = observed_at or _now()
    caller = authenticate_caller(dbname, caller_pid, binding_digest)
    if caller is None:
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, UNAUTHENTICATED_CODE),
            attempt_id=None, attempt_kind="NONE", command_id=None,
            failure_class="ADMISSION_REJECTION",
            failure_code=UNAUTHENTICATED_CODE,
            failure_detail_ref=failure_detail_ref,
            request_ref=request_ref, principal=None,
            binding_digest=binding_digest, observed_at=observed_at)
        return FailureReportResult(
            "BLOCKED", fid, UNAUTHENTICATED_CODE)
    attempt = _read_attempt(dbname, attempt_id)
    if attempt is None:
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, ATTEMPT_NOT_FOUND_CODE),
            attempt_id=None, attempt_kind="NONE", command_id=None,
            failure_class="ADMISSION_REJECTION",
            failure_code=ATTEMPT_NOT_FOUND_CODE,
            failure_detail_ref=failure_detail_ref,
            request_ref=request_ref, principal=caller,
            binding_digest=binding_digest, observed_at=observed_at)
        return FailureReportResult(
            "BLOCKED", fid, ATTEMPT_NOT_FOUND_CODE)
    if attempt["executor_principal_id"] != caller["principal_id"]:
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, CALLER_MISMATCH_CODE),
            attempt_id=attempt_id, attempt_kind="COMMAND_ATTEMPT",
            command_id=attempt["command_id"],
            failure_class="ADMISSION_REJECTION",
            failure_code=CALLER_MISMATCH_CODE,
            failure_detail_ref=failure_detail_ref,
            request_ref=request_ref, principal=caller,
            binding_digest=binding_digest, observed_at=observed_at)
        return FailureReportResult(
            "BLOCKED", fid, CALLER_MISMATCH_CODE)
    if termination_kind not in TERMINATION_OUTCOMES:
        raise ValueError(
            "controlled failure-audit interface: "
            f"termination_kind {termination_kind!r} is outside "
            f"the closed pair {sorted(TERMINATION_OUTCOMES)}")
    if rollback_confirmed is not True:
        raise ValueError(
            "controlled failure-audit interface: an "
            "EXECUTION_FAILURE report requires the caller's "
            "measured rollback_confirmed=True; an unconfirmed "
            "rollback lands no failure terminal (SS8.2 item 3)")
    queue_version_id = None
    existing_terminal = None
    if termination_kind == "DETERMINISTIC_REJECTION":
        queue_version_id = _read_queue_version_id(
            dbname, caller_pid, attempt["command_id"])
        if queue_version_id is None:
            raise ValueError(
                "controlled failure-audit interface: no draft "
                f"visible to caller {caller_pid!r} for command "
                f"{attempt['command_id']!r}; cannot release the "
                "queue topic for a deterministic rejection")
        existing_terminal = _read_blocked_terminal(
            dbname, caller_pid, queue_version_id)
    fid, care_id, qve_id = _land_failure_pair(
        dbname, attempt=attempt, caller=caller,
        failure_code=failure_code,
        failure_detail_ref=failure_detail_ref,
        request_ref=request_ref, binding_digest=binding_digest,
        termination_kind=termination_kind,
        queue_version_id=queue_version_id,
        existing_terminal=existing_terminal,
        observed_at=observed_at)
    return FailureReportResult(
        "LANDED", fid, failure_code,
        failure_outcome=TERMINATION_OUTCOMES[termination_kind],
        attempt_result_event_id=care_id, queue_event_id=qve_id)


@dataclass(frozen=True)
class GateResult:
    status: str  # "OK" or "ST5"
    row: dict | None
    presented_binding_digest: str
    row_binding_digest: str | None


def derive_presented_binding(dbname: str, reader_pid: str,
                             env_kind: str,
                             run_scope: str = None) -> str:
    """Derive the presented environment binding mechanically from
    the real database identity plus the environment kind (SS9.2.1:
    the binding is derived from the real connection, never from
    payload self-report).  An ISOLATED binding additionally binds
    the run scope, exactly as the deployment derivation does."""
    conn = identity.role_connection(dbname, reader_pid)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT system_identifier FROM pg_control_system()")
            sysid = int(cur.fetchone()[0])
            cur.execute(
                "SELECT oid FROM pg_database "
                "WHERE datname = current_database()")
            dboid = int(cur.fetchone()[0])
            cur.execute(
                "SELECT oid FROM pg_namespace "
                "WHERE nspname = 'cmd_core'")
            nsoid = int(cur.fetchone()[0])
    finally:
        conn.close()
    return EnvironmentBinding.derive(
        sysid, dboid, nsoid, "cmd_core", env_kind,
        run_scope).binding_digest


def read_section_via_gate(dbname: str, *, reader_pid: str,
                          env_kind: str, snapshot_domain: str,
                          snapshot_version: str,
                          trade_date,
                          run_scope: str = None) -> GateResult:
    """The M12 read gate's environment first criterion (SS9.11
    G03, ENV-18 landing): read one persisted formal-history section
    row through the reader's own session; when the mechanically
    derived presented binding differs from the row's binding the
    gate returns ST5 and withholds the payload."""
    presented = derive_presented_binding(
        dbname, reader_pid, env_kind, run_scope)
    conn = identity.role_connection(dbname, reader_pid)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT environment_binding_digest, "
                "snapshot_domain, snapshot_version, trade_date, "
                "coverage_status FROM "
                "cmd_core.formal_history_snapshot "
                "WHERE snapshot_domain = %s "
                "AND snapshot_version = %s AND trade_date = %s",
                (snapshot_domain, snapshot_version, trade_date))
            row = cur.fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError(
            f"read gate: section row ({snapshot_domain}, "
            f"{snapshot_version}, {trade_date}) not visible to "
            f"reader session {reader_pid!r}")
    row_digest = row[0]
    if row_digest != presented:
        return GateResult("ST5", None, presented, row_digest)
    return GateResult(
        "OK",
        {"snapshot_domain": row[1], "snapshot_version": row[2],
         "trade_date": row[3], "coverage_status": row[4]},
        presented, row_digest)
