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

Segment 2 bodies (CMD-A10 + CMD-A13 acceptance rows):

* CMD-A10 (frozen design SS5.6, SS4.4.2, SS13.5; S3-REG-23): the
  controlled version-registry query interface
  ``list_snapshot_versions``.  Lists explicit versions by
  ``(snapshot_domain, trade_date, snapshot_as_of_basis)`` with zero
  ``latest`` / default / max-revision auto-selection.  Before
  touching ``snapshot_version_registry`` the caller is authenticated
  from its own login session and checked against the SS8.6 reader
  set plus ``cmd_sec.verify_current_principal_domain_read`` on its
  own session; an unallocated or unauthorized reader is rejected
  BLOCKED (entries=None, ADMISSION_REJECTION landed by
  CMD_FAILURE_AUDITOR) without leaking whether any rows exist in
  that domain.

* CMD-A13 (frozen design SS3.10, SS3.3.1, SS3.9.1, SS3.9.3, SS5.5,
  SS13.5; S3-REG-24): the controlled pre-execution withdrawal
  interface ``withdraw_before_execution``.  Only an authenticated
  OWNER_APPROVER may withdraw, and only after acquiring the SS5.5
  environment-level advisory transaction lock
  ``pg_advisory_xact_lock(environment_lock_key(binding_digest))``
  and mechanically proving inside the lock that (1) the command is
  in persistent state OWNER_APPROVED, (2) no unclosed COMMIT_UNKNOWN
  attempt exists, and (3) zero committed AppliedCommandReceipt,
  CommandLedger, or DomainEventLedger objects exist.  Attempting to
  withdraw an APPLIED command (CMD-A13) or any other out-of-table
  state is refused BLOCKED with zero decision/queue writes and an
  ADMISSION_REJECTION row landed by CMD_FAILURE_AUDITOR; partial
  committed objects are flagged as a consistency violation.  A
  legitimate withdrawal commits OwnerDecisionEventLedger
  (WITHDRAW_BEFORE_EXECUTION) + QueueVersionEventLedger (WITHDRAWN)
  atomically in the OWNER_APPROVER lock transaction and writes zero
  FailedAttemptAuditLedger rows (SS8.2 item 1).

Every operation runs through real login-role sessions; no doubles
anywhere in the chain.  Formal verdicts stay NOT_RUN; this module
is isolated live evidence only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib

import psycopg2

from core.contracts.cmd import (
    EnvironmentBinding,
    digest_of,
    environment_lock_key,
    require_sha256_hex,
)
from source_adapters.market import cmd_identity_postgres as identity

KIND_OF_PID = {pid: kind for kind, _group, pid in identity.PRINCIPALS}
KIND_OF_PID[identity.FIXTURE_PRINCIPAL_ID] = identity.FIXTURE_KIND
AUDITOR_PID = next(
    pid for kind, _group, pid in identity.PRINCIPALS
    if kind == "CMD_FAILURE_AUDITOR")
AUDIT_READER_PID = next(
    pid for kind, _group, pid in identity.PRINCIPALS
    if kind == "CMD_AUDIT_READER")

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


# ---------------------------------------------------------------------------
# Segment 2: CMD-A10 controlled version-registry entry (SS5.6, SS4.4.2)
# ---------------------------------------------------------------------------

# SS1.4.1 / SS5.6: SnapshotVersionRegistry covers the seven formal CMD
# domains; OBSERVATION_POOL_T_MINUS_1 is strictly separated from the
# formal version registry.  Each formal domain has one fixed basis.
FORMAL_DOMAIN_BASIS = {
    "REGISTRY_LIVE_IDENTITY": "REGISTRY_LEDGER_AS_OF",
    "LIVE_SCOPE": "LIVE_SCOPE_LEDGER_AS_OF",
    "PRIOR_ROLE_T_MINUS_1": "T_MINUS_1_PRIOR_ANCHOR",
    "ACTIVE_POOL_T_MINUS_1": "T_MINUS_1_POOL_BASELINE",
    "FORMAL_FADE_CMD": "FORMAL_FADE_LEDGER_AS_OF",
    "FORMAL_ANNOTATION": "FORMAL_ANNOTATION_LEDGER_AS_OF",
    "SAME_DAY_ROLE_AS_OF_T": "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T",
}

# SS8.6 snapshot_version_registry SELECT reader set (matches
# cmd_matrix_postgres._GRANTS).
VERSION_REGISTRY_READER_KINDS = frozenset({
    "CMD_DRAFT_BUILDER",
    "ANALYST_REVIEWER",
    "OWNER_APPROVER",
    "CMD_RUN_AUTHORIZER",
    "CMD_INITIALIZATION_AUTHORIZER",
    "CMD_EXECUTOR",
    "CMD_VERSION_READER",
    "M12_CONSUMER_READER",
    "CMD_AUDIT_READER",
})

# SS4.4.2 TPL-SEL-DOMAIN bypass list on snapshot_version_registry.
VERSION_REGISTRY_BYPASS_KINDS = ["CMD_EXECUTOR", "CMD_AUDIT_READER"]

# SS5.6 / U07: forbidden implicit version selection tokens.
FORBIDDEN_IMPLICIT_TOKENS = frozenset({
    "latest", "current", "newest", "head", "default", "*",
})

# Self-chosen admission-rejection code for unallocated/unauthorized
# version-registry domain queries (registered as S4-REG-07).
DOMAIN_READ_NOT_ALLOCATED_CODE = "VERSION_REGISTRY_DOMAIN_NOT_ALLOCATED"


@dataclass(frozen=True)
class VersionListResult:
    status: str  # "OK" or "BLOCKED"
    entries: tuple | None  # None when BLOCKED; tuple of dicts when OK
    failure_code: str | None = None
    failed_audit_id: str | None = None


def _require_non_blank(value, field_name: str) -> str:
    if type(value) is not str or not value.strip():
        raise ValueError(
            f"{field_name} must be a non-empty, non-whitespace str")
    return value


def _require_aware_dt(value, field_name: str) -> datetime:
    if value is None:
        return _now()
    if (type(value) is not datetime
            or value.tzinfo is None
            or value.utcoffset() is None):
        raise ValueError(
            f"{field_name} must be a timezone-aware datetime")
    return value


def list_snapshot_versions(dbname: str, *, caller_pid: str,
                           snapshot_domain: str,
                           trade_date: date,
                           snapshot_as_of_basis: str,
                           binding_digest: str,
                           request_ref: str,
                           observed_at: datetime = None,
                           ) -> VersionListResult:
    """SS5.6 / SS4.4.2 controlled version-registry query (CMD-A10 body).

    Lists explicit ``SnapshotVersionRegistryEntry`` rows matching
    ``(snapshot_domain, trade_date, snapshot_as_of_basis)`` without
    providing ``latest``, default selection, or max-revision
    auto-selection (SS5.6 / U07).

    Authentication and per-domain read authorization run BEFORE any
    query against ``snapshot_version_registry`` so an unauthorized or
    unallocated caller receives an identical ``BLOCKED`` response
    (``entries=None``, ``ADMISSION_REJECTION`` landed by
    ``CMD_FAILURE_AUDITOR``) regardless of whether zero or many rows
    exist in the target domain (zero existence leakage, SS5.6).
    """
    _require_non_blank(caller_pid, "caller_pid")
    _require_non_blank(request_ref, "request_ref")
    require_sha256_hex(binding_digest, "binding_digest")
    if (type(snapshot_domain) is not str
            or snapshot_domain not in FORMAL_DOMAIN_BASIS):
        raise ValueError(
            "version registry query: snapshot_domain "
            f"{snapshot_domain!r} is outside the seven formal CMD "
            f"domains {sorted(FORMAL_DOMAIN_BASIS)}")
    if type(trade_date) is not date:
        raise ValueError(
            "version registry query: trade_date must be an exact "
            f"datetime.date, got {type(trade_date).__name__}")
    expected_basis = FORMAL_DOMAIN_BASIS[snapshot_domain]
    if (type(snapshot_as_of_basis) is not str
            or snapshot_as_of_basis.strip().lower()
            in FORBIDDEN_IMPLICIT_TOKENS
            or snapshot_as_of_basis != expected_basis):
        raise ValueError(
            "version registry query: snapshot_as_of_basis "
            f"{snapshot_as_of_basis!r} does not match the SS1.4.1 "
            f"fixed basis {expected_basis!r} for {snapshot_domain!r}")

    observed_at = _require_aware_dt(observed_at, "observed_at")
    caller = authenticate_caller(dbname, caller_pid, binding_digest)
    if caller is None:
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, UNAUTHENTICATED_CODE),
            attempt_id=None, attempt_kind="NONE", command_id=None,
            failure_class="ADMISSION_REJECTION",
            failure_code=UNAUTHENTICATED_CODE,
            failure_detail_ref=f"detail:a10:unauth:{request_ref}",
            request_ref=request_ref, principal=None,
            binding_digest=binding_digest, observed_at=observed_at)
        return VersionListResult(
            "BLOCKED", None, UNAUTHENTICATED_CODE, fid)

    if caller["principal_kind"] not in VERSION_REGISTRY_READER_KINDS:
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, DOMAIN_READ_NOT_ALLOCATED_CODE),
            attempt_id=None, attempt_kind="NONE", command_id=None,
            failure_class="ADMISSION_REJECTION",
            failure_code=DOMAIN_READ_NOT_ALLOCATED_CODE,
            failure_detail_ref=f"detail:a10:role:{request_ref}",
            request_ref=request_ref, principal=caller,
            binding_digest=binding_digest, observed_at=observed_at)
        return VersionListResult(
            "BLOCKED", None, DOMAIN_READ_NOT_ALLOCATED_CODE, fid)

    conn = identity.role_connection(dbname, caller_pid)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cmd_sec.verify_current_principal_domain_read("
                "%s, %s, %s)",
                (binding_digest, snapshot_domain,
                 VERSION_REGISTRY_BYPASS_KINDS))
            permitted = bool(cur.fetchone()[0])
            if not permitted:
                rows = None
            else:
                cur.execute(
                    "SELECT registry_entry_id, "
                    "environment_binding_digest, snapshot_domain, "
                    "trade_date, snapshot_as_of_basis, revision, "
                    "snapshot_version, ledger_as_of, assembled_at, "
                    "coverage_status, is_verified_legal_empty, "
                    "content_digest, companion_refs, origin_kind, "
                    "authorization_ref "
                    "FROM cmd_core.snapshot_version_registry "
                    "WHERE environment_binding_digest = %s "
                    "AND snapshot_domain = %s "
                    "AND trade_date = %s "
                    "AND snapshot_as_of_basis = %s "
                    "ORDER BY revision ASC, snapshot_version ASC",
                    (binding_digest, snapshot_domain, trade_date,
                     snapshot_as_of_basis))
                rows = cur.fetchall()
    finally:
        conn.close()

    if rows is None:
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, DOMAIN_READ_NOT_ALLOCATED_CODE),
            attempt_id=None, attempt_kind="NONE", command_id=None,
            failure_class="ADMISSION_REJECTION",
            failure_code=DOMAIN_READ_NOT_ALLOCATED_CODE,
            failure_detail_ref=f"detail:a10:domain:{request_ref}",
            request_ref=request_ref, principal=caller,
            binding_digest=binding_digest, observed_at=observed_at)
        return VersionListResult(
            "BLOCKED", None, DOMAIN_READ_NOT_ALLOCATED_CODE, fid)

    entries = tuple(
        {
            "registry_entry_id": r[0],
            "environment_binding_digest": r[1],
            "snapshot_domain": r[2],
            "trade_date": r[3],
            "snapshot_as_of_basis": r[4],
            "revision": r[5],
            "snapshot_version": r[6],
            "ledger_as_of": r[7],
            "assembled_at": r[8],
            "coverage_status": r[9],
            "is_verified_legal_empty": r[10],
            "content_digest": r[11],
            "companion_refs": r[12],
            "origin_kind": r[13],
            "authorization_ref": r[14],
        }
        for r in rows
    )
    return VersionListResult("OK", entries, None, None)


# ---------------------------------------------------------------------------
# Segment 2: CMD-A13 controlled pre-execution withdrawal entry
# (SS3.10, SS3.3.1, SS3.9.1, SS3.9.3, SS5.5, SS8.2)
# ---------------------------------------------------------------------------

# Self-chosen admission-rejection codes for out-of-table withdrawal
# attempts (registered as S4-REG-08).
WITHDRAW_CALLER_NOT_OWNER_CODE = "WITHDRAW_CALLER_NOT_OWNER"
WITHDRAW_COMMAND_NOT_FOUND_CODE = "WITHDRAW_COMMAND_NOT_FOUND"
WITHDRAW_ALREADY_APPLIED_CODE = "WITHDRAW_BLOCKED_COMMAND_APPLIED"
WITHDRAW_PARTIAL_COMMIT_CODE = "WITHDRAW_PARTIAL_COMMIT_CONSISTENCY_VIOLATION"
WITHDRAW_COMMIT_UNKNOWN_CODE = "WITHDRAW_BLOCKED_COMMIT_UNKNOWN"
WITHDRAW_APPROVAL_DIGEST_MISMATCH_CODE = "WITHDRAW_APPROVAL_DIGEST_MISMATCH"
WITHDRAW_STATE_NOT_APPROVED_CODE = "WITHDRAW_STATE_NOT_OWNER_APPROVED"

_QUEUE_EVENT_TO_STATE = {
    "ENQUEUED_PENDING": "PENDING_REVIEW",
    "ENQUEUED_HELD": "HELD_FOR_REVIEW",
    "HELD_RELEASED_TO_PRIOR_STATE": "PENDING_REVIEW",
    "ANALYST_CONFIRMED": "REVIEW_CONFIRMED",
    "ANALYST_REJECTED": "ANALYST_REJECTED",
    "OWNER_APPROVED": "OWNER_APPROVED",
    "OWNER_APPROVED_DIRECT": "OWNER_APPROVED",
    "OWNER_NOT_APPROVED": "OWNER_NOT_APPROVED",
    "WITHDRAWN": "WITHDRAWN",
    "COMMAND_APPLIED": "APPLIED",
    "COMMAND_BLOCKED_TERMINAL": "COMMAND_BLOCKED",
    "MARKED_NOT_SELECTED": "NOT_SELECTED",
    "OWNER_CONFIRMED_R2_FADE_CANDIDATE":
        "R2_CANDIDATE_CONFIRMED_AWAITING_R1",
}

_TERMINAL_QUEUE_EVENT_KINDS = frozenset({
    "ANALYST_REJECTED",
    "OWNER_NOT_APPROVED",
    "WITHDRAWN",
    "COMMAND_APPLIED",
    "COMMAND_BLOCKED_TERMINAL",
    "MARKED_NOT_SELECTED",
    "OWNER_CONFIRMED_R2_FADE_CANDIDATE",
})


@dataclass(frozen=True)
class WithdrawalResult:
    status: str  # "WITHDRAWN" or "BLOCKED"
    decision_event_id: str | None
    queue_event_id: str | None
    failure_code: str | None = None
    failed_audit_id: str | None = None
    derived_command_state: str | None = None
    consistency_violation: bool = False


def _decision_event_id(command_id: str, request_ref: str) -> str:
    raw = f"{command_id}|{request_ref}".encode("utf-8")
    return "ode-s4-" + hashlib.sha256(raw).hexdigest()[:24]


def _withdraw_qve_id(queue_version_id: str,
                     decision_event_id: str) -> str:
    raw = f"{queue_version_id}|{decision_event_id}".encode("utf-8")
    return "qve-s4-wd-" + hashlib.sha256(raw).hexdigest()[:22]


def _derive_queue_state_from_events(events: list) -> str | None:
    """Derive a queue version's state from its ordered event sequence
    (occurred_at ASC, event_id ASC).  Terminal events dominate; multiple
    distinct terminal events fail closed as INCONSISTENT_TERMINALS."""
    if not events:
        return None
    terminals = [e for e in events if e[1] in _TERMINAL_QUEUE_EVENT_KINDS]
    if terminals:
        distinct = {e[1] for e in terminals}
        if len(distinct) > 1:
            return "INCONSISTENT_TERMINALS"
        return _QUEUE_EVENT_TO_STATE.get(terminals[-1][1])
    return _QUEUE_EVENT_TO_STATE.get(events[-1][1])


def _read_lock_protected_audit_facts(dbname: str, *,
                                     binding_digest: str,
                                     command_id: str) -> dict:
    """Read domain_event_ledger + command_attempt_ledger +
    command_attempt_result_event_ledger through CMD_AUDIT_READER's
    own read-only session while OWNER_APPROVER holds the SS5.5
    environment-level advisory lock (S4-REG-09).

    OWNER_APPROVER holds no SELECT grant on attempt ledgers and zero
    formal-domain allocation on domain_event_ledger (SS8.6 / S3-REG-05);
    delegating this read-only inspection to CMD_AUDIT_READER strictly
    inside OWNER_APPROVER's held advisory lock preserves narrow SS8.6
    grants while closing the RLS blind spot on committed domain events
    and COMMIT_UNKNOWN / terminal attempts.
    """
    conn = identity.role_connection(dbname, AUDIT_READER_PID)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM cmd_core.domain_event_ledger "
                "WHERE environment_binding_digest = %s "
                "AND command_id = %s",
                (binding_digest, command_id))
            domain_event_count = int(cur.fetchone()[0])

            cur.execute(
                "SELECT attempt_id FROM cmd_core.command_attempt_ledger "
                "WHERE environment_binding_digest = %s "
                "AND command_id = %s "
                "ORDER BY attempt_started_at ASC, attempt_id ASC",
                (binding_digest, command_id))
            attempt_ids = [r[0] for r in cur.fetchall()]

            has_succeeded = False
            has_unclosed_commit_unknown = False
            has_blocked_terminal = False
            for aid in attempt_ids:
                cur.execute(
                    "SELECT attempt_result_event_id, result_status, "
                    "attempt_termination_kind "
                    "FROM cmd_core.command_attempt_result_event_ledger "
                    "WHERE environment_binding_digest = %s "
                    "AND attempt_id = %s "
                    "ORDER BY finished_at ASC, "
                    "attempt_result_event_id ASC",
                    (binding_digest, aid))
                res_rows = cur.fetchall()
                terminals = [
                    r for r in res_rows
                    if r[1] in ("SUCCEEDED", "BLOCKED", "FAILED")
                ]
                if terminals:
                    for _eid, status, term_kind in terminals:
                        if status == "SUCCEEDED":
                            has_succeeded = True
                        elif (status == "BLOCKED"
                              and term_kind in (
                                  "DETERMINISTIC_REJECTION",
                                  "CONSISTENCY_VIOLATION")):
                            has_blocked_terminal = True
                elif any(r[1] == "COMMIT_UNKNOWN" for r in res_rows):
                    has_unclosed_commit_unknown = True
    finally:
        conn.close()
    return {
        "domain_event_count": domain_event_count,
        "attempt_ids": tuple(attempt_ids),
        "has_succeeded": has_succeeded,
        "has_unclosed_commit_unknown": has_unclosed_commit_unknown,
        "has_blocked_terminal": has_blocked_terminal,
    }


def withdraw_before_execution(dbname: str, *, caller_pid: str,
                              command_id: str,
                              reason_ref: str,
                              request_ref: str,
                              binding_digest: str,
                              observed_at: datetime = None,
                              ) -> WithdrawalResult:
    """SS3.10 controlled pre-execution withdrawal entry (CMD-A13 body).

    Acquires the SS5.5 environment-level advisory transaction lock
    ``pg_advisory_xact_lock(environment_lock_key(binding_digest))`` on
    the authenticated OWNER_APPROVER session and verifies inside the
    lock:
      1. Command persistent state is OWNER_APPROVED (not APPLIED,
         DRAFT, NOT_APPROVED, WITHDRAWN, or terminal BLOCKED);
      2. No unclosed COMMIT_UNKNOWN attempt exists (SS3.10 timing 3);
      3. Zero committed AppliedCommandReceipt, CommandLedger, or
         DomainEventLedger objects exist for ``command_id`` (a bare
         APPLYING attempt with zero committed objects is allowed per
         SS3.10 timing 1; partial committed objects are refused as a
         consistency violation).

    When all mechanical guards pass, OwnerDecisionEventLedger
    (WITHDRAW_BEFORE_EXECUTION) and QueueVersionEventLedger (WITHDRAWN)
    commit atomically in the same OWNER_APPROVER transaction, writing
    zero FailedAttemptAuditLedger rows (SS8.2 item 1).  Out-of-table
    or refused withdrawal attempts (including CMD-A13: withdrawing an
    APPLIED command) roll back the lock transaction with zero
    decision/queue writes, land an ADMISSION_REJECTION row via
    CMD_FAILURE_AUDITOR (SS3.9.3 / SS8.2 item 2), and return BLOCKED.
    """
    _require_non_blank(caller_pid, "caller_pid")
    _require_non_blank(command_id, "command_id")
    _require_non_blank(reason_ref, "reason_ref")
    _require_non_blank(request_ref, "request_ref")
    require_sha256_hex(binding_digest, "binding_digest")

    observed_at = _require_aware_dt(observed_at, "observed_at")
    caller = authenticate_caller(dbname, caller_pid, binding_digest)
    if caller is None:
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, UNAUTHENTICATED_CODE),
            attempt_id=None, attempt_kind="NONE", command_id=None,
            failure_class="ADMISSION_REJECTION",
            failure_code=UNAUTHENTICATED_CODE,
            failure_detail_ref=f"detail:a13:unauth:{request_ref}",
            request_ref=request_ref, principal=None,
            binding_digest=binding_digest, observed_at=observed_at)
        return WithdrawalResult(
            "BLOCKED", None, None, UNAUTHENTICATED_CODE, fid, None)

    if caller["principal_kind"] != "OWNER_APPROVER":
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(
                request_ref, WITHDRAW_CALLER_NOT_OWNER_CODE),
            attempt_id=None, attempt_kind="NONE", command_id=None,
            failure_class="ADMISSION_REJECTION",
            failure_code=WITHDRAW_CALLER_NOT_OWNER_CODE,
            failure_detail_ref=f"detail:a13:role:{request_ref}",
            request_ref=request_ref, principal=caller,
            binding_digest=binding_digest, observed_at=observed_at)
        return WithdrawalResult(
            "BLOCKED", None, None, WITHDRAW_CALLER_NOT_OWNER_CODE,
            fid, None)

    expected_ode_id = _decision_event_id(command_id, request_ref)
    lock_key = environment_lock_key(binding_digest)

    refusal = None  # (failure_code, derived_state, audit_cmd_id, violation)
    landed = None   # (decision_event_id, queue_event_id)

    conn = identity.role_connection(dbname, caller_pid)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(%s)", (lock_key,))

            cur.execute(
                "SELECT command_id, draft_digest, queue_version_id, "
                "command_group_id FROM cmd_core.command_draft_ledger "
                "WHERE environment_binding_digest = %s "
                "AND command_id = %s",
                (binding_digest, command_id))
            draft = cur.fetchone()
            if draft is None:
                refusal = (WITHDRAW_COMMAND_NOT_FOUND_CODE, None, None,
                           False)
            else:
                draft_digest = draft[1]
                queue_version_id = draft[2]
                command_group_id = draft[3]
                member_ids = (command_id,)
                if command_group_id is not None:
                    cur.execute(
                        "SELECT member_command_ids "
                        "FROM cmd_core.command_group_ledger "
                        "WHERE environment_binding_digest = %s "
                        "AND command_group_id = %s",
                        (binding_digest, command_group_id))
                    grp_row = cur.fetchone()
                    if grp_row and grp_row[0]:
                        member_ids = tuple(grp_row[0])

                cur.execute(
                    "SELECT approval_id, approval_decision, "
                    "command_digest "
                    "FROM cmd_core.owner_approval_ledger "
                    "WHERE environment_binding_digest = %s "
                    "AND command_id = %s",
                    (binding_digest, command_id))
                approval = cur.fetchone()

                cur.execute(
                    "SELECT decision_event_id, approval_ref, "
                    "owner_principal_id "
                    "FROM cmd_core.owner_decision_event_ledger "
                    "WHERE environment_binding_digest = %s "
                    "AND command_id = %s "
                    "AND decision_kind = 'WITHDRAW_BEFORE_EXECUTION'",
                    (binding_digest, command_id))
                existing_ode = cur.fetchone()

                cur.execute(
                    "SELECT theme_id "
                    "FROM cmd_core.queue_version_registration "
                    "WHERE environment_binding_digest = %s "
                    "AND queue_version_id = %s",
                    (binding_digest, queue_version_id))
                qvr = cur.fetchone()
                theme_id = qvr[0] if qvr else None

                cur.execute(
                    "SELECT event_id, event_kind, linked_record_ref "
                    "FROM cmd_core.queue_version_event_ledger "
                    "WHERE environment_binding_digest = %s "
                    "AND queue_version_id = %s "
                    "ORDER BY occurred_at ASC, event_id ASC",
                    (binding_digest, queue_version_id))
                qve_rows = cur.fetchall()
                queue_state = _derive_queue_state_from_events(qve_rows)
                existing_qve_wd = next(
                    (r for r in qve_rows if r[1] == "WITHDRAWN"), None)

                cur.execute(
                    "SELECT count(*) "
                    "FROM cmd_core.applied_command_receipt "
                    "WHERE environment_binding_digest = %s "
                    "AND command_id = ANY(%s)",
                    (binding_digest, list(member_ids)))
                has_receipt = int(cur.fetchone()[0]) > 0

                cur.execute(
                    "SELECT count(*) FROM cmd_core.command_ledger "
                    "WHERE environment_binding_digest = %s "
                    "AND command_id = ANY(%s)",
                    (binding_digest, list(member_ids)))
                has_command_ledger = int(cur.fetchone()[0]) > 0

                has_domain_events = False
                has_succeeded = False
                has_commit_unknown = False
                has_blocked_terminal = False
                for mid in member_ids:
                    af = _read_lock_protected_audit_facts(
                        dbname, binding_digest=binding_digest,
                        command_id=mid)
                    has_domain_events = (
                        has_domain_events or af["domain_event_count"] > 0)
                    has_succeeded = has_succeeded or af["has_succeeded"]
                    has_commit_unknown = (
                        has_commit_unknown
                        or af["has_unclosed_commit_unknown"])
                    has_blocked_terminal = (
                        has_blocked_terminal or af["has_blocked_terminal"])

                full_applied_objects = has_receipt and has_command_ledger
                any_committed_object = (
                    has_receipt or has_command_ledger
                    or has_domain_events)

                # 1. Partial-commit or APPLIED+WITHDRAWN consistency check
                if ((has_receipt != has_command_ledger)
                        or (has_domain_events
                            and not full_applied_objects)
                        or (has_succeeded and not full_applied_objects)
                        or (queue_state == "APPLIED"
                            and not full_applied_objects)
                        or (queue_state == "INCONSISTENT_TERMINALS")
                        or ((any_committed_object
                             or queue_state == "APPLIED")
                            and existing_ode is not None)):
                    refusal = (WITHDRAW_PARTIAL_COMMIT_CODE,
                               "APPLIED" if full_applied_objects
                               else queue_state,
                               command_id, True)
                # 2. CMD-A13: APPLIED command cannot be withdrawn
                elif full_applied_objects or has_succeeded:
                    refusal = (WITHDRAW_ALREADY_APPLIED_CODE, "APPLIED",
                               command_id, False)
                # 3. Existing withdrawal: idempotent replay vs new attempt
                elif existing_ode is not None:
                    if (existing_ode[0] == expected_ode_id
                            and approval is not None
                            and existing_ode[1] == approval[0]
                            and existing_ode[2] == caller["principal_id"]
                            and existing_qve_wd is not None
                            and existing_qve_wd[2] == existing_ode[0]):
                        landed = (existing_ode[0], existing_qve_wd[0])
                    else:
                        refusal = (WITHDRAW_STATE_NOT_APPROVED_CODE,
                                   "WITHDRAWN", command_id, False)
                # 4. SS3.10 timing 3 / CMD-A31e: COMMIT_UNKNOWN forbids
                # withdrawal until SS7.11 reconciliation closes it
                elif has_commit_unknown:
                    refusal = (WITHDRAW_COMMIT_UNKNOWN_CODE,
                               "OWNER_APPROVED", command_id, False)
                # 5. Persistent state must be OWNER_APPROVED
                elif approval is None:
                    refusal = (WITHDRAW_STATE_NOT_APPROVED_CODE, "DRAFT",
                               command_id, False)
                elif approval[1] != "APPROVED":
                    refusal = (WITHDRAW_STATE_NOT_APPROVED_CODE,
                               approval[1], command_id, False)
                elif approval[2] != draft_digest:
                    refusal = (WITHDRAW_APPROVAL_DIGEST_MISMATCH_CODE,
                               "DRAFT", command_id, False)
                elif has_blocked_terminal:
                    refusal = (WITHDRAW_STATE_NOT_APPROVED_CODE,
                               "BLOCKED", command_id, False)
                elif queue_state != "OWNER_APPROVED":
                    refusal = (WITHDRAW_STATE_NOT_APPROVED_CODE,
                               queue_state, command_id, False)
                else:
                    # All SS3.10 mechanical proofs hold inside the lock:
                    # commit OwnerDecisionEvent + QueueVersionEvent
                    # atomically on OWNER_APPROVER's own session.
                    ode_fields = {
                        "approval_ref": approval[0],
                        "command_digest": draft_digest,
                        "command_id": command_id,
                        "decided_at": observed_at,
                        "decision_event_id": expected_ode_id,
                        "decision_kind": "WITHDRAW_BEFORE_EXECUTION",
                        "environment_binding": binding_digest,
                        "owner_principal_id": caller["principal_id"],
                        "owner_principal_kind": caller["principal_kind"],
                        "owner_verified_identity_ref":
                            caller["principal_verified_identity_ref"],
                        "reason_ref": reason_ref,
                    }
                    decision_digest = digest_of(
                        "OwnerDecisionEvent", ode_fields)
                    cur.execute(
                        """
                        INSERT INTO cmd_core.owner_decision_event_ledger (
                            decision_event_id, approval_ref, command_id,
                            command_digest, decision_kind,
                            owner_principal_id, owner_principal_kind,
                            owner_verified_identity_ref,
                            environment_binding_digest, reason_ref,
                            decided_at, decision_digest)
                        VALUES (%s, %s, %s, %s,
                                'WITHDRAW_BEFORE_EXECUTION',
                                %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (expected_ode_id, approval[0], command_id,
                         draft_digest, caller["principal_id"],
                         caller["principal_kind"],
                         caller["principal_verified_identity_ref"],
                         binding_digest, reason_ref, observed_at,
                         decision_digest))
                    qve_id = _withdraw_qve_id(
                        queue_version_id, expected_ode_id)
                    cur.execute(
                        """
                        INSERT INTO cmd_core.queue_version_event_ledger (
                            event_id, queue_version_id,
                            environment_binding_digest, theme_id,
                            event_kind, actor_principal_id,
                            actor_principal_kind,
                            actor_verified_identity_ref, held_reason,
                            held_from_state, linked_record_kind,
                            linked_record_ref, occurred_at, event_digest)
                        VALUES (%s, %s, %s, %s, 'WITHDRAWN',
                                %s, %s, %s, NULL, NULL,
                                'OWNER_DECISION_EVENT', %s, %s, %s)
                        """,
                        (qve_id, queue_version_id, binding_digest,
                         theme_id, caller["principal_id"],
                         caller["principal_kind"],
                         caller["principal_verified_identity_ref"],
                         expected_ode_id, observed_at,
                         hashlib.sha256(
                             f"qve:{qve_id}".encode("utf-8")
                         ).hexdigest()))
                    landed = (expected_ode_id, qve_id)
        if refusal is not None:
            conn.rollback()
        else:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    if refusal is not None:
        code, derived_state, audit_cmd_id, violation = refusal
        fid = _land_faa(
            dbname,
            failed_audit_id=_failed_audit_id(request_ref, code),
            attempt_id=None, attempt_kind="NONE",
            command_id=audit_cmd_id,
            failure_class="ADMISSION_REJECTION",
            failure_code=code,
            failure_detail_ref=f"detail:a13:{code}:{request_ref}",
            request_ref=request_ref, principal=caller,
            binding_digest=binding_digest, observed_at=observed_at)
        return WithdrawalResult(
            "BLOCKED", None, None, code, fid, derived_state, violation)

    return WithdrawalResult(
        "WITHDRAWN", landed[0], landed[1], None, None, "WITHDRAWN", False)


# ---------------------------------------------------------------------------
# Segment 3: AC-06 post-commit readback & M12 G01-G14 read gate re-exports
# (implemented in source_adapters/market/cmd_ac06_readback_postgres.py)
# ---------------------------------------------------------------------------

from source_adapters.market.cmd_ac06_readback_postgres import (  # noqa: E402,F401
    APPLICABLE_CONSUMERS_BY_DOMAIN,
    PROJECTION_SKIP_CODE,
    ConsumerAdapterVerification,
    ConsumptionGateVerdict,
    FormalReadGateResult,
    PostCommitDomainOutcome,
    PostCommitReadbackAuthError,
    PostCommitReadbackConflictError,
    check_post_commit_consumption_gate,
    compute_persisted_snapshot_digest,
    compute_post_commit_readback_digest,
    read_audit_access_record,
    read_formal_snapshot_g01_g14,
    reduce_pool_ledger_as_of,
    verify_command_post_commit_readback,
    verify_domain_consumer_adapters,
    verify_production_result_set_post_commit_readback,
)
