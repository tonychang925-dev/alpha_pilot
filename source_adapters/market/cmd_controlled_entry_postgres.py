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


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class FailureReportResult:
    status: str  # "LANDED" or "BLOCKED"
    failed_audit_id: str
    failure_code: str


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


def _land_faa(dbname: str, *, failed_audit_id: str, attempt_id,
              attempt_kind: str, command_id, failure_class: str,
              failure_code: str, failure_detail_ref: str,
              request_ref: str, principal, binding_digest: str,
              observed_at: datetime) -> str:
    """Land one FailedAttemptAuditRecord through the failure
    auditor's own session (SS8.2: CMD_FAILURE_AUDITOR is the only
    writer).  Idempotent on failed_audit_id."""
    fields = {
        "attempt_id": attempt_id,
        "attempt_kind": attempt_kind,
        "command_id": command_id,
        "environment_binding": binding_digest,
        "failed_audit_id": failed_audit_id,
        "failure_class": failure_class,
        "failure_code": failure_code,
        "failure_detail_ref": failure_detail_ref,
        "failure_outcome": "BLOCKED",
        "observed_at": observed_at,
        "principal_id": principal["principal_id"] if principal else None,
        "principal_kind":
            principal["principal_kind"] if principal else None,
        "principal_verified_identity_ref":
            principal["principal_verified_identity_ref"]
            if principal else None,
        "production_manifest_ref": None,
        "request_ref": request_ref,
        "rollback_confirmed": True,
    }
    audit_digest = digest_of("FailedAttemptAuditRecord", fields)
    conn = identity.role_connection(dbname, AUDITOR_PID)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.failed_attempt_audit_ledger "
                "WHERE failed_audit_id = %s", (failed_audit_id,))
            if int(cur.fetchone()[0]) == 0:
                cur.execute(
                    """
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
                    """,
                    (failed_audit_id, attempt_id, command_id,
                     attempt_kind, failure_class, failure_code,
                     "BLOCKED", failure_detail_ref, request_ref, None,
                     True, fields["principal_id"],
                     fields["principal_kind"],
                     fields["principal_verified_identity_ref"],
                     binding_digest, observed_at, audit_digest))
        conn.commit()
    finally:
        conn.close()
    return failed_audit_id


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
                "environment_binding_digest FROM "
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
    }


def report_execution_failure(dbname: str, *, caller_pid: str,
                             attempt_id: str, failure_code: str,
                             failure_detail_ref: str,
                             request_ref: str, binding_digest: str,
                             observed_at: datetime = None,
                             ) -> FailureReportResult:
    """The SS8.2 controlled failure-audit interface (PERM-38b body).

    Authentication precedes attempt resolution: an unauthenticated
    caller is rejected before the target attempt is read, and the
    rejection lands with attempt_kind NONE and an all-NULL
    principal triple.  An authenticated caller reporting another
    principal's attempt is BLOCKED and the rejection lands as an
    ADMISSION_REJECTION bound to the target attempt with the
    measured caller as principal.  A caller reporting its own
    attempt lands the EXECUTION_FAILURE record.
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
        raise ValueError(
            f"controlled failure-audit interface: attempt "
            f"{attempt_id!r} not found for authenticated caller "
            f"{caller_pid!r}")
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
    fid = _land_faa(
        dbname,
        failed_audit_id=_failed_audit_id(request_ref, failure_code),
        attempt_id=attempt_id, attempt_kind="COMMAND_ATTEMPT",
        command_id=attempt["command_id"],
        failure_class="EXECUTION_FAILURE",
        failure_code=failure_code,
        failure_detail_ref=failure_detail_ref,
        request_ref=request_ref, principal=caller,
        binding_digest=binding_digest, observed_at=observed_at)
    return FailureReportResult("LANDED", fid, failure_code)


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
