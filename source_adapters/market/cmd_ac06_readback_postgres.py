"""CMD slice-4 segment 3: AC-06 post-commit consumption leg body over
the isolated CMD database (PostgreSQL form).

Design & Contract authority:
* Frozen Design v0.1.8 (alpha-pilot-knowledge main 5ef924b0,
  03-Design/AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md):
  SS4.4.2, SS5.6, SS7.4.1, SS7.10, SS8.1.1, SS8.6, SS9.4-SS9.7,
  SS9.11 G01-G14, SS13.8 CMD-R01a-R19b.
* Frozen Contract v0.1 (main 906332aa,
  04-Contracts/AP-PHASE1A-CMD-CONTRACT-v0.1.md):
  SS9.1 AC-06 (line 389), AC-04, AC-05, SS9.2.

Core responsibilities (no scope expansion; zero doubles):
1. Normal M12 formal read gate (G01-G14, SS9.11) running on the
   real ``M12_CONSUMER_READER`` login-role session, mechanically
   deriving ``EnvironmentBinding`` from the real DB connection,
   verifying per-domain read allocation via
   ``cmd_sec.verify_current_principal_domain_read``, validating
   trading days against the real 5432 ``M01 read_calendar`` port,
   recomputing the 28-key ``PersistedFormalHistorySnapshot``
   canonical SHA-256 for three-way comparison, checking active
   intermediate states & projection drift (G12b), issuing an
   in-process trusted projection id (G13), and persisting an
   immutable ``AuditAccessRecord`` fail-closed (G14).
2. Domain-applicable real consumer adapters invoking the frozen
   production engines directly (zero fixed-success adapters):
   - M09: ``m09_mainline_cycle._evaluate_stage_a_admission``
     (REGISTRY_LIVE_IDENTITY + LIVE_SCOPE)
   - M10: ``m10_role_research._run_shared_admission``
     (REGISTRY_LIVE_IDENTITY + LIVE_SCOPE) and
     ``_validate_prior_role_snapshot_boundary`` +
     ``_extract_effective_prior_anchors`` +
     ``_verify_anchor_state_cardinality`` (PRIOR_ROLE_T_MINUS_1)
   - M11: ``m11_strong_stock._validate_live_snapshot``
     (REGISTRY_LIVE_IDENTITY + LIVE_SCOPE),
     ``_validate_pool_snapshot`` (ACTIVE_POOL_T_MINUS_1),
     ``_validate_role_snapshot`` (PRIOR_ROLE_T_MINUS_1 /
     SAME_DAY_ROLE_AS_OF_T), ``_validate_fade_snapshot``
     (FORMAL_FADE_CMD)
   - M14: ``m14_assembly.project_live_anchor``
     (REGISTRY_LIVE_IDENTITY) and ``project_implicated_anchor``
     (LIVE_SCOPE / PRIOR_ROLE_T_MINUS_1 / ACTIVE_POOL_T_MINUS_1 /
     FORMAL_FADE_CMD)
   - FORMAL_ANNOTATION: honestly ``()`` (IF-08/IF-09/IF-11
     FormalAnnotationReadResult not yet landed in frozen M12/M14
     contracts; verified by G01-G14 + AuditAccessRecord +
     PostCommitReadbackRecord(SNAPSHOT_READBACK) only).
3. Dual-fractal ``PostCommitReadbackRecord`` (SS7.10):
   - ``SNAPSHOT_READBACK``: one record per produced domain,
     ``len(snapshot_refs) == 1``, ``verified_ledger_as_of ==
     snapshot.ledger_as_of``, ``reduction_preview_digest is None``.
   - ``LEDGER_ONLY_READBACK``: ``snapshot_refs == ()``,
     ``verified_ledger_as_of == AppliedCommandReceipt.cmd_applied_at``,
     full ledger reduction over ``InitializationBaseline`` +
     ``DomainEventLedger`` at ``verified_ledger_as_of``, exact
     ``verified_ledger_event_refs == PublicationSet.ledger_event_refs``,
     required 64-hex ``reduction_preview_digest``, projection check
     strictly when ``verified_ledger_as_of == t_latest_committed``,
     and late-readback disclosure
     ``PROJECTION_CHECK_SKIPPED_SUPERSEDED_BY_NEWER_LEDGER_WATERMARK``
     when ``verified_ledger_as_of < t_latest_committed``.
4. Failure & idempotency discipline:
   - Structural rejections land ``BLOCKED``; technical faults land
     ``FAILED``; failures are never rewritten to ``VERIFIED`` and
     never roll back or delete committed formal history; affected
     scopes are blocked from downstream consumption.
   - Idempotent reruns reuse consistent records; contradictory
     reruns are deterministically refused.

Formal verdicts remain NOT_RUN; this module provides isolated live
evidence only.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hashlib
import itertools
import threading
from typing import Any, Callable

import psycopg2
from psycopg2.extras import Json

from core.contracts import m09 as C9
from core.contracts import m10 as C10
from core.contracts import m11 as C11
from core.contracts import m12 as C12
from core.contracts import m14 as C14
from core.contracts.cmd import (
    ALLOWED_RECORD_SOURCES_BY_DOMAIN,
    CMD_TIME_REQUIRED_KINDS,
    FORBIDDEN_CMD_RECORD_SOURCES,
    FORMAL_OBJECT_BODY_KEYS,
    RECORD_HEADER_FIELD_SET,
    UB13_BASELINE_REASON_CODE,
    CmdContractError,
    CoverageItem,
    EnvironmentBinding,
    ObjectKey,
    Ub13PropagationResult,
    apply_ub13_propagation,
    canonical_encode,
    digest_of,
    extract_record_header,
    is_ub13_baseline_record,
    require_sha256_hex,
    sha256_hex,
    validate_record_source,
)
from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus
from core.contracts.m12 import (
    AuthorizationDecisionKind,
    ExecutionMode,
    FORBIDDEN_FORMAL_RECORD_SOURCES,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    FormalHistorySnapshotEnvelope,
    OperationChannel,
    READ_SEMANTICS_PHASE1A,
    SnapshotDomain,
    SnapshotEmptyKind,
)
from engines.support_engine import m14_assembly
from engines.theme_engine import (
    m09_mainline_cycle,
    m10_role_research,
    m11_strong_stock,
)
from source_adapters.market import cmd_identity_postgres as identity
from source_adapters.market.cmd_postgres import build_m01_calendar_port

UTC8 = timezone(timedelta(hours=8))

M12_READER_PID = next(
    pid for kind, _group, pid in identity.PRINCIPALS
    if kind == "M12_CONSUMER_READER"
)
AUDIT_READER_PID = next(
    pid for kind, _group, pid in identity.PRINCIPALS
    if kind == "CMD_AUDIT_READER"
)

KIND_OF_PID = {pid: kind for kind, _group, pid in identity.PRINCIPALS}
KIND_OF_PID[identity.FIXTURE_PRINCIPAL_ID] = identity.FIXTURE_KIND

FORMAL_DOMAIN_BASIS = {
    "REGISTRY_LIVE_IDENTITY": "REGISTRY_LEDGER_AS_OF",
    "LIVE_SCOPE": "LIVE_SCOPE_LEDGER_AS_OF",
    "PRIOR_ROLE_T_MINUS_1": "T_MINUS_1_PRIOR_ANCHOR",
    "ACTIVE_POOL_T_MINUS_1": "T_MINUS_1_POOL_BASELINE",
    "FORMAL_FADE_CMD": "FORMAL_FADE_LEDGER_AS_OF",
    "FORMAL_ANNOTATION": "FORMAL_ANNOTATION_LEDGER_AS_OF",
    "SAME_DAY_ROLE_AS_OF_T": "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T",
}

T_MINUS_1_DOMAINS = frozenset({
    "PRIOR_ROLE_T_MINUS_1",
    "ACTIVE_POOL_T_MINUS_1",
})

# SS2.3.4 allowed record kinds per domain for G10 closed-key validation.
_G10_RECORDS_KINDS_BY_DOMAIN: dict[str, frozenset[str]] = {
    "REGISTRY_LIVE_IDENTITY": frozenset({"REGISTRY_RECORD"}),
    "LIVE_SCOPE": frozenset({"SCOPE_RECORD"}),
    "PRIOR_ROLE_T_MINUS_1": frozenset({"ROLE_TENURE"}),
    "SAME_DAY_ROLE_AS_OF_T": frozenset({"ROLE_TENURE"}),
    "ACTIVE_POOL_T_MINUS_1": frozenset({"POOL_QUALIFICATION_RECORD"}),
    "FORMAL_FADE_CMD": frozenset({
        "FADE_CONFIRMATION_EVENT", "LIVE_EXIT_EVENT",
    }),
    "FORMAL_ANNOTATION": frozenset({"MAINLINE_ANNOTATION"}),
}

_G10_BOOL_BUSINESS_FIELDS: dict[str, tuple[str, ...]] = {
    "REGISTRY_RECORD": ("is_live",),
    "SCOPE_RECORD": ("scope_members_verified",),
    "POOL_QUALIFICATION_RECORD": ("is_effective",),
}


def validate_g10_snapshot_records(
    snapshot_domain: str,
    *,
    records: tuple[Any, ...],
    historical_records: tuple[Any, ...],
    same_day_role_changes: tuple[Any, ...],
    ledger_as_of: Any,
    cutoff_at: Any,
    req_cutoff_at: Any,
    trade_date: date,
) -> tuple[str, str, str] | None:
    """SS9.11 G10 full closed-key, fractal UnifiedFormalRecordHeader,
    SS2.1.1 record_source whitelist/forbidden-set, and temporal-chain
    validator.

    Returns ``None`` when every record passes, or ``(code, message,
    field_name)`` to be rejected as ``ST5``.
    """
    if (not _is_aware(ledger_as_of)
            or not _is_aware(cutoff_at)
            or not _is_aware(req_cutoff_at)
            or ledger_as_of > cutoff_at
            or cutoff_at > req_cutoff_at):
        return (
            "G10_CUTOFF_ORDER_VIOLATION",
            "ledger_as_of <= cutoff_at <= req.cutoff_at violated",
            "cutoff_at",
        )
    if snapshot_domain not in _G10_RECORDS_KINDS_BY_DOMAIN:
        return (
            "G10_UNKNOWN_DOMAIN",
            f"unknown snapshot_domain {snapshot_domain!r}",
            "snapshot_domain",
        )
    if (snapshot_domain != "SAME_DAY_ROLE_AS_OF_T"
            and len(same_day_role_changes) > 0):
        return (
            "G10_NON_SAME_DAY_ROLE_CHANGES",
            "only SAME_DAY_ROLE_AS_OF_T may carry same_day_role_changes",
            "same_day_role_changes",
        )

    buckets: list[tuple[str, tuple[Any, ...], frozenset[str]]] = [
        ("records", records, _G10_RECORDS_KINDS_BY_DOMAIN[snapshot_domain]),
    ]
    if historical_records:
        hist_kinds = (
            frozenset({"ROLE_TENURE"})
            if snapshot_domain in ("PRIOR_ROLE_T_MINUS_1",
                                   "SAME_DAY_ROLE_AS_OF_T")
            else frozenset()
        )
        buckets.append(("historical_records", historical_records, hist_kinds))
    if same_day_role_changes:
        buckets.append((
            "same_day_role_changes",
            same_day_role_changes,
            frozenset({"ROLE_CHANGE_EVENT"}),
        ))

    for bucket_name, bucket_recs, allowed_kinds in buckets:
        for rec in bucket_recs:
            if not isinstance(rec, dict):
                return (
                    "G10_RECORD_NOT_OBJECT",
                    f"{bucket_name} element must be object dict",
                    bucket_name,
                )
            if not allowed_kinds:
                return (
                    "G10_UNEXPECTED_BUCKET_RECORDS",
                    f"{snapshot_domain} cannot carry {bucket_name}",
                    bucket_name,
                )
            explicit_kind = rec.get("record_kind")
            if len(allowed_kinds) == 1:
                kind = next(iter(allowed_kinds))
                if "record_kind" in rec and explicit_kind != kind:
                    return (
                        "G10_RECORD_KIND_MISMATCH",
                        f"{bucket_name} record_kind {explicit_kind!r} != "
                        f"expected {kind!r}",
                        "record_kind",
                    )
            else:
                # FORMAL_FADE_CMD: strictly FADE_CONFIRMATION_EVENT or
                # LIVE_EXIT_EVENT (never ambiguous or cross-bound).
                has_fade_id = "fade_event_id" in rec
                has_exit_id = "live_exit_event_id" in rec
                if has_fade_id == has_exit_id:
                    return (
                        "G10_RECORD_KIND_MISMATCH",
                        "FORMAL_FADE_CMD record must uniquely carry either "
                        "fade_event_id or live_exit_event_id",
                        "records",
                    )
                inferred = (
                    "FADE_CONFIRMATION_EVENT" if has_fade_id
                    else "LIVE_EXIT_EVENT"
                )
                if "record_kind" in rec and explicit_kind != inferred:
                    return (
                        "G10_RECORD_KIND_MISMATCH",
                        f"FORMAL_FADE_CMD record_kind {explicit_kind!r} "
                        f"contradicts inferred {inferred!r}",
                        "record_kind",
                    )
                kind = inferred

            # SS2.1.1 record_source whitelist + 16-value forbidden set
            # checked before closed-key detail so forbidden sources report
            # their dedicated code cleanly.
            rsrc = rec.get("record_source")
            try:
                validate_record_source(
                    rsrc, object_kind=kind, domain=snapshot_domain,
                )
            except CmdContractError as exc:
                return (
                    "G10_RECORD_SOURCE_FORBIDDEN",
                    str(exc),
                    "record_source",
                )

            # SS2.1 + SS2.3.4 closed key set (exact business keys +
            # exact 14 UnifiedFormalRecordHeader keys + optional
            # matching record_kind discriminator).
            business_keys = FORMAL_OBJECT_BODY_KEYS[kind]
            base_closed = business_keys | RECORD_HEADER_FIELD_SET
            rec_keys = set(rec.keys())
            missing_hdr = RECORD_HEADER_FIELD_SET - rec_keys
            if missing_hdr:
                return (
                    "G10_RECORD_HEADER_MISSING_KEYS",
                    f"{kind} missing UnifiedFormalRecordHeader keys "
                    f"{sorted(missing_hdr)}",
                    "record_header",
                )
            if rec_keys != base_closed and \
                    rec_keys != (base_closed | {"record_kind"}):
                return (
                    "G10_CLOSED_KEY_SET_MISMATCH",
                    f"{kind} key set mismatch; missing="
                    f"{sorted(base_closed - rec_keys)} extra="
                    f"{sorted(rec_keys - (base_closed | {'record_kind'}), key=repr)}",
                    bucket_name,
                )

            # Exact bool check on boolean business fields (S07r).
            # SS9.6.3 / UB-13: INITIALIZATION_BASELINE POOL_QUALIFICATION_RECORD
            # may carry is_effective=None (rewritten to UNKNOWN by UB-13).
            for bfield in _G10_BOOL_BUSINESS_FIELDS.get(kind, ()):
                val = rec[bfield]
                if (
                    kind == "POOL_QUALIFICATION_RECORD"
                    and bfield == "is_effective"
                    and rec.get("record_provenance_kind")
                    == "INITIALIZATION_BASELINE"
                    and val is None
                ):
                    continue
                if type(val) is not bool:
                    return (
                        "G10_NON_EXACT_BOOL",
                        f"{kind}.{bfield} must be exact bool, got "
                        f"{val!r}",
                        bfield,
                    )

            # SS2.1 14-field fractal header validation & temporal chain.
            try:
                header = extract_record_header(
                    rec, object_kind=kind, domain=snapshot_domain,
                )
            except CmdContractError as exc:
                return (
                    "G10_RECORD_HEADER_INVALID",
                    str(exc),
                    "record_header",
                )

            valid_from_val = None
            if "valid_from" in rec and rec["valid_from"] is not None:
                valid_from_val = _parse_date(rec["valid_from"])
                if valid_from_val is None:
                    return (
                        "G10_INVALID_VALID_FROM",
                        f"{kind}.valid_from is not a valid ISO date: "
                        f"{rec['valid_from']!r}",
                        "valid_from",
                    )

            try:
                header.validate_temporal_chain(
                    ledger_as_of=ledger_as_of,
                    cutoff_at=cutoff_at,
                    req_cutoff_at=req_cutoff_at,
                    domain=snapshot_domain,
                    trade_date=trade_date,
                    valid_from=valid_from_val,
                )
            except CmdContractError as exc:
                return (
                    "G10_TEMPORAL_CHAIN_VIOLATION",
                    str(exc),
                    "cmd_applied_at",
                )

    return None

# SS6.3 / SS9.4-SS9.7 domain-applicable frozen consumer adapters.
# FORMAL_ANNOTATION has no frozen M09/M10/M11/M14 consumer DTO yet
# (IF-08/IF-09/IF-11 pending), so it is honestly ().
APPLICABLE_CONSUMERS_BY_DOMAIN: dict[str, tuple[str, ...]] = {
    "REGISTRY_LIVE_IDENTITY": ("M09", "M10", "M11", "M14"),
    "LIVE_SCOPE": ("M09", "M10", "M11", "M14"),
    "PRIOR_ROLE_T_MINUS_1": ("M10", "M11", "M14"),
    "SAME_DAY_ROLE_AS_OF_T": ("M11",),
    "FORMAL_FADE_CMD": ("M11", "M14"),
    "ACTIVE_POOL_T_MINUS_1": ("M11", "M14"),
    "FORMAL_ANNOTATION": (),
}

PROJECTION_SKIP_CODE = (
    "PROJECTION_CHECK_SKIPPED_SUPERSEDED_BY_NEWER_LEDGER_WATERMARK"
)
READ_PORT_ID = "cmd-m12-read-gate-v1"
DIGEST_SCHEMA_V1 = "CMD-CANONICAL-ENCODING-v1"


class PostCommitReadbackConflictError(ValueError):
    """Raised on deterministic refusal of a contradictory rerun for an
    already-landed (environment, result_set_ref, target_domain)
    PostCommitReadbackRecord."""


class PostCommitReadbackAuthError(PermissionError):
    """Raised when a caller other than an authenticated, domain-allocated
    M12_CONSUMER_READER attempts to execute post-commit readback."""


class _ProjectionRegistry:
    """In-process G13 trusted projection registration (SS9.11 G13)."""

    def __init__(self, read_port_id: str = READ_PORT_ID) -> None:
        self._port_id = read_port_id
        self._lock = threading.Lock()
        self._counter = itertools.count(1)
        self._issued: dict[str, dict[str, Any]] = {}

    def issue(self, *, domain: str, version: str, trade_date: date,
              principal_id: str, binding_digest: str) -> tuple[str, str]:
        with self._lock:
            seq = next(self._counter)
            pid = f"{self._port_id}:proj-{seq:06d}"
            self._issued[pid] = {
                "domain": domain,
                "version": version,
                "trade_date": trade_date,
                "principal_id": principal_id,
                "binding_digest": binding_digest,
            }
            return pid, self._port_id

    def verify(self, projection_id: str | None,
               port_id: str | None) -> bool:
        if not projection_id or port_id != self._port_id:
            return False
        with self._lock:
            return projection_id in self._issued


PROJECTION_REGISTRY = _ProjectionRegistry()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _is_aware(dt: Any) -> bool:
    return (type(dt) is datetime
            and dt.tzinfo is not None
            and dt.utcoffset() is not None)


def _local_date_utc8(dt: datetime) -> date:
    return dt.astimezone(UTC8).date()


def _parse_dt(val: Any) -> datetime | None:
    if type(val) is datetime:
        return val if _is_aware(val) else None
    if type(val) is str and val.strip():
        try:
            text = val.strip()
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = datetime.fromisoformat(text)
            return parsed if _is_aware(parsed) else None
        except ValueError:
            return None
    return None


def _parse_date(val: Any) -> date | None:
    if type(val) is date:
        return val
    if type(val) is str and val.strip():
        try:
            return date.fromisoformat(val.strip())
        except ValueError:
            return None
    return None


def _canon(value: Any) -> Any:
    """Deterministically normalize JSONB-decoded containers into closed
    tuples acceptable by ``canonical_encode`` (no dict/list/float)."""
    if value is None or type(value) in (bool, int, str, date, datetime):
        return value
    if isinstance(value, (list, tuple)):
        return tuple(_canon(v) for v in value)
    if isinstance(value, dict):
        return tuple(
            (str(k), _canon(value[k]))
            for k in sorted(value.keys(), key=lambda x: str(x).encode("utf-8"))
        )
    raise ValueError(
        f"unsupported value type {type(value).__name__} for canonical digest"
    )


def _diag(code: str, message: str, *, field: str | None = None,
          key: tuple[str | int, ...] | None = None) -> Diagnostic:
    return Diagnostic(code=code, message=message, field=field, key=key)


def _diag_to_json(d: Diagnostic) -> dict[str, Any]:
    return {
        "code": d.code,
        "message": d.message,
        "field": d.field,
        "key": list(d.key) if d.key is not None else None,
    }


def _diags_to_canon(diags: tuple[Diagnostic, ...]) -> tuple:
    return tuple(
        (d.code, d.message, d.field,
         tuple(d.key) if d.key is not None else None)
        for d in diags
    )


def compute_persisted_snapshot_digest(fields: dict[str, Any]) -> str:
    """Compute the SS7.4.1 28-key canonical SHA-256 digest for a
    ``PersistedFormalHistorySnapshot`` row."""
    normalized = {
        "authorization_refs": _canon(fields["authorization_refs"]),
        "candidate_channel_status": _canon(fields["candidate_channel_status"]),
        "command_refs": _canon(fields["command_refs"]),
        "companion_snapshot_refs": _canon(fields["companion_snapshot_refs"]),
        "contains_same_day_t_cmd_changes":
            fields["contains_same_day_t_cmd_changes"],
        "coverage_enumeration": _canon(fields["coverage_enumeration"]),
        "coverage_items": _canon(fields["coverage_items"]),
        "coverage_status": fields["coverage_status"],
        "cutoff_at": fields["cutoff_at"],
        "diagnostics": _canon(fields["diagnostics"]),
        "digest_schema_version": fields["digest_schema_version"],
        "environment_binding": fields["environment_binding"],
        "historical_records": _canon(fields["historical_records"]),
        "is_verified_legal_empty": fields["is_verified_legal_empty"],
        "isolated_unconfirmed_candidates":
            _canon(fields["isolated_unconfirmed_candidates"]),
        "ledger_as_of": fields["ledger_as_of"],
        "origin_kind": fields["origin_kind"],
        "parent_snapshot_refs": _canon(fields["parent_snapshot_refs"]),
        "read_semantics": fields["read_semantics"],
        "records": _canon(fields["records"]),
        "run_manifest_ref": fields["run_manifest_ref"],
        "same_day_role_changes": _canon(fields["same_day_role_changes"]),
        "same_day_role_cmd_change_refs":
            _canon(fields["same_day_role_cmd_change_refs"]),
        "seed_provenance": _canon(fields["seed_provenance"]),
        "snapshot_as_of_basis": fields["snapshot_as_of_basis"],
        "snapshot_domain": fields["snapshot_domain"],
        "snapshot_version": fields["snapshot_version"],
        "trade_date": fields["trade_date"],
    }
    return digest_of("PersistedFormalHistorySnapshot", normalized)


def compute_post_commit_readback_digest(fields: dict[str, Any]) -> str:
    """Compute the SS7.4.1 17-key canonical SHA-256 digest for a
    ``PostCommitReadbackRecord`` row."""
    normalized = {
        "consumer_principal_id": fields["consumer_principal_id"],
        "consumer_principal_kind": fields["consumer_principal_kind"],
        "consumer_verified_identity_ref":
            fields["consumer_verified_identity_ref"],
        "diagnostics": _canon(fields["diagnostics"]),
        "environment_binding": fields["environment_binding"],
        "production_result_set_ref": fields["production_result_set_ref"],
        "publication_set_ref": fields["publication_set_ref"],
        "readback_id": fields["readback_id"],
        "readback_kind": fields["readback_kind"],
        "readback_status": fields["readback_status"],
        "receipt_ref": fields["receipt_ref"],
        "reduction_preview_digest": fields["reduction_preview_digest"],
        "snapshot_refs": _canon(fields["snapshot_refs"]),
        "target_domain": fields["target_domain"],
        "verified_at": fields["verified_at"],
        "verified_ledger_as_of": fields["verified_ledger_as_of"],
        "verified_ledger_event_refs":
            _canon(fields["verified_ledger_event_refs"]),
    }
    return digest_of("PostCommitReadbackRecord", normalized)


# ---------------------------------------------------------------------------
# Session-measured environment binding & principal authentication (zero
# trust in payload self-report)
# ---------------------------------------------------------------------------


def derive_session_binding(conn, env_kind: str,
                           run_scope: str | None) -> EnvironmentBinding:
    """Derive ``EnvironmentBinding`` mechanically from the real PG
    connection (SS9.2.1): ``pg_control_system``, ``pg_database.oid``,
    ``pg_namespace.oid('cmd_core')``, ``env_kind``, and ``run_scope``."""
    with conn.cursor() as cur:
        cur.execute("SELECT system_identifier FROM pg_control_system()")
        sysid = int(cur.fetchone()[0])
        cur.execute(
            "SELECT oid FROM pg_database WHERE datname = current_database()"
        )
        dboid = int(cur.fetchone()[0])
        cur.execute(
            "SELECT oid FROM pg_namespace WHERE nspname = 'cmd_core'"
        )
        nsoid = int(cur.fetchone()[0])
    return EnvironmentBinding.derive(
        sysid, dboid, nsoid, "cmd_core", env_kind, run_scope
    )


def measure_m12_consumer_session(
    conn, binding_digest: str, target_domain: str
) -> tuple[dict[str, Any] | None, bool, str | None]:
    """Measure the real session principal and per-domain allocation on
    the caller's own login-role connection.

    Returns ``(principal_triple_or_none, domain_permitted, deny_code)``.
    Never trusts caller-supplied principal strings or identity refs.
    """
    with conn.cursor() as cur:
        cur.execute("SELECT session_user")
        session_role = cur.fetchone()[0]
        cur.execute(
            "SELECT principal_id, principal_kind, "
            "identity_registration_id "
            "FROM cmd_core.trusted_identity_registration "
            "WHERE db_role_name = %s "
            "AND environment_binding_digest = %s "
            "LIMIT 1",
            (session_role, binding_digest),
        )
        reg = cur.fetchone()
        if reg is None:
            return None, False, "QHA2_CALLER_NOT_REGISTERED"
        pid, pkind, reg_id = reg
        cur.execute(
            "SELECT cmd_sec.verify_current_principal("
            "%s, %s, %s, %s, ARRAY['M12_CONSUMER_READER'])",
            (binding_digest, pid, pkind, reg_id),
        )
        ok_principal = bool(cur.fetchone()[0])
        if not ok_principal:
            return None, False, "QHA2_CALLER_NOT_M12_OR_REVOKED"
        triple = {
            "principal_id": pid,
            "principal_kind": pkind,
            "verified_identity_ref": reg_id,
        }
        cur.execute(
            "SELECT cmd_sec.verify_current_principal_domain_read("
            "%s, %s, ARRAY[]::text[])",
            (binding_digest, target_domain),
        )
        domain_ok = bool(cur.fetchone()[0])
        if not domain_ok:
            return triple, False, "M12_PERMISSION_DENIED"
        return triple, True, None


# ---------------------------------------------------------------------------
# G14 fail-closed AuditAccessRecord persistence (SS8.1.1 / SS9.11 G14)
# ---------------------------------------------------------------------------


_AUDIT_ID_LOCK = threading.Lock()
_AUDIT_ID_SEQ = itertools.count(1)


def _next_audit_id(run_id: str, correlation_id: str,
                   target_asset_key: str, decision: str,
                   seq_salt: str) -> str:
    with _AUDIT_ID_LOCK:
        seq = next(_AUDIT_ID_SEQ)
    raw = (
        f"{run_id}|{correlation_id}|{target_asset_key}|"
        f"{decision}|{seq_salt}|{seq}"
    ).encode("utf-8")
    return "aar-s4-" + hashlib.sha256(raw).hexdigest()[:24]


def write_g14_audit_access_record(
    conn,
    *,
    binding_digest: str,
    run_id: str,
    correlation_id: str,
    verified_caller_principal_id: str | None,
    declared_caller_id: str,
    target_asset_key: str,
    auth_decision: AuthorizationDecisionKind,
    deny_reason_code: str | None = None,
    occurred_at: datetime | None = None,
    execution_mode: ExecutionMode = ExecutionMode.PRODUCTION_LOCAL,
    operation_channel: OperationChannel = OperationChannel.READ_RS05_SNAPSHOT,
    declared_producer_module: str | None = None,
) -> str:
    """Persist one immutable ``AuditAccessRecord`` on the caller's
    ``M12_CONSUMER_READER`` connection (G14).

    Raises on any DB/privilege error so G14 fails closed with zero data
    pass-through.
    """
    occurred_at = occurred_at or _now()
    if auth_decision is AuthorizationDecisionKind.ALLOWED:
        if deny_reason_code is not None:
            raise ValueError("ALLOWED audit record must carry deny_reason_code=None")
    else:
        if not deny_reason_code or not deny_reason_code.strip():
            raise ValueError("DENIED audit record requires non-empty deny_reason_code")
    audit_id = _next_audit_id(
        run_id, correlation_id, target_asset_key, auth_decision.value,
        occurred_at.isoformat()
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO cmd_core.audit_access_record (
                audit_id, environment_binding_digest, occurred_at,
                run_id, correlation_id, verified_caller_principal_id,
                declared_caller_id, declared_producer_module,
                execution_mode, operation_channel, target_asset_key,
                auth_decision, deny_reason_code)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                audit_id,
                binding_digest,
                occurred_at,
                run_id,
                correlation_id,
                verified_caller_principal_id,
                declared_caller_id,
                declared_producer_module,
                execution_mode.value,
                operation_channel.value,
                target_asset_key,
                auth_decision.value,
                deny_reason_code,
            ),
        )
    conn.commit()
    return audit_id


def read_audit_access_record(dbname: str, audit_id: str) -> dict[str, Any] | None:
    """Read back an ``AuditAccessRecord`` via ``CMD_AUDIT_READER``'s
    own read-only session (SS8.6 SELECT authority)."""
    conn = identity.role_connection(dbname, AUDIT_READER_PID)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT audit_id, environment_binding_digest, occurred_at, "
                "run_id, correlation_id, verified_caller_principal_id, "
                "declared_caller_id, declared_producer_module, "
                "execution_mode, operation_channel, target_asset_key, "
                "auth_decision, deny_reason_code "
                "FROM cmd_core.audit_access_record "
                "WHERE audit_id = %s",
                (audit_id,),
            )
            row = cur.fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return {
        "audit_id": row[0],
        "environment_binding_digest": row[1],
        "occurred_at": row[2],
        "run_id": row[3],
        "correlation_id": row[4],
        "verified_caller_principal_id": row[5],
        "declared_caller_id": row[6],
        "declared_producer_module": row[7],
        "execution_mode": row[8],
        "operation_channel": row[9],
        "target_asset_key": row[10],
        "auth_decision": row[11],
        "deny_reason_code": row[12],
    }


# ---------------------------------------------------------------------------
# Full ledger reduction helpers (used by G11 historical pool verification
# and LEDGER_ONLY_READBACK watermark reduction)
# ---------------------------------------------------------------------------


def _canonical_pool_key(qkey: Any) -> tuple[str, str, str, str]:
    if isinstance(qkey, dict):
        return (
            str(qkey["stock_id"]),
            str(qkey["domain_type"]),
            str(qkey["domain_id"]),
            str(qkey["path_id"]),
        )
    if isinstance(qkey, (list, tuple)) and len(qkey) == 4:
        return (str(qkey[0]), str(qkey[1]), str(qkey[2]), str(qkey[3]))
    raise ValueError(f"invalid pool qualification_key shape: {qkey!r}")


def reduce_pool_ledger_as_of(
    conn,
    *,
    binding_digest: str,
    target_domain: str,
    watermark: datetime,
) -> dict[str, Any]:
    """Deterministic full ledger reduction over ``InitializationBaseline``
    (``formal_history_snapshot`` with ``origin_kind = 'INITIALIZATION'``
    at ``<= watermark``) + ``DomainEventLedger`` (at ``<= watermark``)
    for ``target_domain`` on the caller's ``M12_CONSUMER_READER`` session.

    Returns active segments, reduced event ids, latest committed domain
    watermark ``t_latest_committed``, and canonical
    ``reduction_preview_digest``.
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT snapshot_version, ledger_as_of, content_digest, records "
            "FROM cmd_core.formal_history_snapshot "
            "WHERE environment_binding_digest = %s "
            "AND snapshot_domain = %s "
            "AND origin_kind = 'INITIALIZATION' "
            "AND ledger_as_of <= %s "
            "ORDER BY ledger_as_of ASC, snapshot_version ASC",
            (binding_digest, target_domain, watermark),
        )
        baseline_rows = cur.fetchall()

        cur.execute(
            "SELECT domain_event_id, command_id, snapshot_domain, "
            "object_key, event_kind, event_mutation_kind, event_body, "
            "cmd_applied_at, event_digest "
            "FROM cmd_core.domain_event_ledger "
            "WHERE environment_binding_digest = %s "
            "AND snapshot_domain = %s "
            "AND cmd_applied_at <= %s "
            "ORDER BY cmd_applied_at ASC, domain_event_id ASC",
            (binding_digest, target_domain, watermark),
        )
        event_rows = cur.fetchall()

        cur.execute(
            "SELECT max(cmd_applied_at) FROM cmd_core.domain_event_ledger "
            "WHERE environment_binding_digest = %s "
            "AND snapshot_domain = %s",
            (binding_digest, target_domain),
        )
        t_latest_committed = cur.fetchone()[0]

    # Reduce active pool segments strictly up to ``watermark``.
    active_by_seg_id: dict[str, dict[str, Any]] = {}
    baseline_parts = []
    for sv, b_as_of, b_digest, b_records in baseline_rows:
        recs = b_records if isinstance(b_records, list) else []
        baseline_parts.append((
            "BASELINE", target_domain, sv, b_as_of, b_digest, _canon(recs),
        ))
        for rec in recs:
            if not isinstance(rec, dict):
                continue
            seg_id = rec.get("qualification_segment_id")
            qkey = rec.get("qualification_key")
            if seg_id and qkey is not None:
                active_by_seg_id[str(seg_id)] = {
                    "qualification_segment_id": str(seg_id),
                    "qualification_key": _canonical_pool_key(qkey),
                    "record": rec,
                }

    event_parts = []
    reduced_event_ids: list[str] = []
    for (eid, cid, sdom, okey, ekind, mut_kind, ebody,
         applied_at, edigest) in event_rows:
        reduced_event_ids.append(eid)
        body = ebody if isinstance(ebody, dict) else {}
        event_parts.append((
            "EVENT", eid, cid, sdom, _canon(okey), ekind, mut_kind,
            _canon(body), applied_at, edigest,
        ))
        if ekind == "POOL_QUALIFICATION_RECORD" or mut_kind in (
                "CREATED", "ADMITTED"):
            seg_id = body.get("qualification_segment_id")
            qkey = body.get("qualification_key")
            if seg_id and qkey is not None:
                active_by_seg_id[str(seg_id)] = {
                    "qualification_segment_id": str(seg_id),
                    "qualification_key": _canonical_pool_key(qkey),
                    "record": body,
                }
        elif ekind == "POOL_EXIT_EVENT" or mut_kind in ("EXITED", "REMOVED"):
            seg_id = (body.get("target_qualification_segment_id")
                      or body.get("qualification_segment_id"))
            if seg_id and str(seg_id) in active_by_seg_id:
                del active_by_seg_id[str(seg_id)]

    active_sorted = tuple(
        sorted(
            (seg_id, info["qualification_key"])
            for seg_id, info in active_by_seg_id.items()
        )
    )
    preview_preimage = (
        target_domain,
        watermark,
        tuple(baseline_parts),
        tuple(event_parts),
        active_sorted,
    )
    reduction_preview_digest = sha256_hex(canonical_encode(preview_preimage))
    return {
        "active_by_seg_id": active_by_seg_id,
        "active_key_pairs": set(active_sorted),
        "reduced_event_ids": tuple(reduced_event_ids),
        "t_latest_committed": t_latest_committed,
        "reduction_preview_digest": reduction_preview_digest,
    }


def read_active_pool_projection_pairs(
    conn, *, binding_digest: str, target_domain: str = "ACTIVE_POOL_T_MINUS_1"
) -> set[tuple[str, tuple[str, str, str, str]]]:
    """Read current ``ActivePoolSegmentProjection`` rows on the caller's
    ``M12_CONSUMER_READER`` session."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT active_segment_id, qualification_key "
            "FROM cmd_core.active_pool_segment_projection "
            "WHERE environment_binding_digest = %s "
            "AND snapshot_domain = %s",
            (binding_digest, target_domain),
        )
        rows = cur.fetchall()
    return {
        (str(seg_id), _canonical_pool_key(qkey))
        for seg_id, qkey in rows
    }


# ---------------------------------------------------------------------------
# G12b active intermediate state & projection drift verification (SS6.11.5)
# ---------------------------------------------------------------------------


def _check_g12b_intermediate_states(
    conn,
    *,
    binding_digest: str,
    target_domain: str,
    watermarks: tuple[datetime, ...],
) -> tuple[tuple[str, ...], bool, list[Diagnostic]]:
    """Compute active intermediate states across ``watermarks`` from
    ``DomainEventLedger`` (excluding released and VOIDed registrations)
    and verify zero drift against ``intermediate_state_registration``
    projection table.

    Returns ``(active_state_ids, drift_detected, diagnostics)``.
    """
    diags: list[Diagnostic] = []
    if not watermarks:
        return (), False, diags
    max_wm = max(watermarks)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT intermediate_state_id, state_kind, mainline_id, "
            "identity_cycle_id, affected_consumer_scopes, created_at, "
            "registration_digest "
            "FROM cmd_core.intermediate_state_registration "
            "WHERE environment_binding_digest = %s "
            "AND created_at <= %s",
            (binding_digest, max_wm),
        )
        reg_rows = cur.fetchall()

        cur.execute(
            "SELECT intermediate_state_ref, released_at "
            "FROM cmd_core.intermediate_state_release_event "
            "WHERE environment_binding_digest = %s "
            "AND released_at <= %s",
            (binding_digest, max_wm),
        )
        rel_rows = cur.fetchall()

        cur.execute(
            "SELECT event_kind, event_mutation_kind, event_body, "
            "cmd_applied_at "
            "FROM cmd_core.domain_event_ledger "
            "WHERE environment_binding_digest = %s "
            "AND event_kind IN ('INTERMEDIATE_STATE_REGISTRATION', "
            "'INTERMEDIATE_STATE_VOID') "
            "AND cmd_applied_at <= %s",
            (binding_digest, max_wm),
        )
        ledger_is_rows = cur.fetchall()

    reg_by_id = {
        r[0]: {
            "id": r[0],
            "state_kind": r[1],
            "mainline_id": r[2],
            "identity_cycle_id": r[3],
            "scopes": tuple(r[4] or ()),
            "created_at": r[5],
            "registration_digest": r[6],
        }
        for r in reg_rows
    }
    released_at_by_id = {r[0]: r[1] for r in rel_rows}
    voided_ids: set[str] = set()
    ledger_reg_digests: dict[str, str | None] = {}
    for ekind, mut_kind, ebody, _applied_at in ledger_is_rows:
        body = ebody if isinstance(ebody, dict) else {}
        is_id = body.get("intermediate_state_id")
        if not is_id:
            continue
        if ekind == "INTERMEDIATE_STATE_VOID" or mut_kind == "VOIDED":
            voided_ids.add(str(is_id))
        else:
            ledger_reg_digests[str(is_id)] = body.get("registration_digest")

    drift = False
    for is_id, expected_digest in ledger_reg_digests.items():
        if is_id not in reg_by_id:
            drift = True
            diags.append(_diag(
                "INTERMEDIATE_STATE_PROJECTION_DRIFT",
                f"intermediate state {is_id} in DomainEventLedger missing "
                "from intermediate_state_registration projection",
                field="intermediate_state_registration",
                key=(is_id,),
            ))
        elif (expected_digest is not None
              and reg_by_id[is_id]["registration_digest"] != expected_digest):
            drift = True
            diags.append(_diag(
                "INTERMEDIATE_STATE_PROJECTION_DRIFT",
                f"intermediate state {is_id} registration_digest drift",
                field="registration_digest",
                key=(is_id,),
            ))

    active_ids: set[str] = set()
    for wm in watermarks:
        for is_id, info in reg_by_id.items():
            if is_id in voided_ids or info["created_at"] > wm:
                continue
            rel_t = released_at_by_id.get(is_id)
            if rel_t is not None and rel_t <= wm:
                continue
            if not info["scopes"] or target_domain in info["scopes"]:
                active_ids.add(is_id)

    return tuple(sorted(active_ids)), drift, diags


# ---------------------------------------------------------------------------
# Normal M12 formal read gate (G01-G14, SS9.11)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FormalReadGateResult:
    read_status: str  # COMPLETE, PARTIAL, UNKNOWN, BLOCKED, FAILED
    truth_code: str
    snapshot_domain: str
    snapshot_version: str
    trade_date: date
    presented_binding_digest: str
    row_binding_digest: str | None
    envelope: FormalHistorySnapshotEnvelope | None
    raw_row: dict[str, Any] | None
    projection_id: str | None
    issued_by_read_port_id: str | None
    audit_id: str | None
    active_intermediate_state_refs: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    coverage_items: tuple[CoverageItem, ...] = ()
    ub13_keys: frozenset[tuple[str, ...]] = frozenset()
    projected_records: tuple[Any, ...] = ()
    projected_historical_records: tuple[Any, ...] = ()


def read_formal_snapshot_g01_g14(
    dbname: str,
    *,
    caller_pid: str,
    env_kind: str,
    snapshot_domain: str,
    snapshot_version: str,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    correlation_id: str,
    run_scope: str | None = None,
    expected_as_of_basis: str | None = None,
    calendar_port: Callable[[str], tuple[bool, str | None] | None] | None = None,
    enforce_trading_day: bool = True,
) -> FormalReadGateResult:
    """Execute the full M12 normal formal read gate (SS9.11 G01-G14).

    * G01: real session principal verification (M12_CONSUMER_READER,
      non-revoked, registered).
    * G02: per-domain allocation check via
      ``cmd_sec.verify_current_principal_domain_read``.
    * G03: mechanically derived ``EnvironmentBinding`` from real DB
      connection (never payload self-report).
    * G04: explicit non-implicit version & row existence.
    * G05: domain/trade_date echo + real ``M01 read_calendar`` check.
    * G06: fixed ``snapshot_as_of_basis`` + T-1 / same-day gates.
    * G07: ``CURRENT_READ`` + ``seed_provenance is None`` (no fallback).
    * G08: 28-key canonical SHA-256 recomputation three-way match
      (``recomputed == row.content_digest == registry.content_digest``).
    * G09: coverage cardinality & legal-empty combination checks.
    * G10: closed record keys, ``record_source`` whitelist & timestamps.
    * G11: role ``role_type`` / single-leader & pool historical
      ledger-as-of full reduction (never current projection table).
    * G12b: active intermediate states & projection drift check.
    * G13: trusted in-process projection registration.
    * G14: fail-closed ``AuditAccessRecord`` INSERT (any INSERT failure
      returns ``FAILED`` with zero payload pass-through).
    """
    if not _is_aware(cutoff_at):
        raise ValueError("cutoff_at must be a timezone-aware datetime")
    if type(trade_date) is not date:
        raise ValueError("trade_date must be an exact datetime.date")

    target_asset_key = f"{snapshot_domain}/{snapshot_version}"
    cal_port = calendar_port
    if cal_port is None and enforce_trading_day:
        cal_port = build_m01_calendar_port()

    def _audit_denial_and_return(
        audit_conn,
        *,
        binding_digest: str,
        verified_pid: str | None,
        truth_code: str,
        deny_code: str,
        row_binding_digest: str | None,
        diags: list[Diagnostic],
    ) -> FormalReadGateResult:
        try:
            aid = write_g14_audit_access_record(
                audit_conn,
                binding_digest=binding_digest,
                run_id=run_id,
                correlation_id=correlation_id,
                verified_caller_principal_id=verified_pid,
                declared_caller_id=caller_pid,
                target_asset_key=target_asset_key,
                auth_decision=AuthorizationDecisionKind.DENIED,
                deny_reason_code=deny_code,
            )
        except Exception as exc:  # noqa: BLE001 -- G14 fail-closed
            try:
                audit_conn.rollback()
            except Exception:  # noqa: BLE001
                pass
            diags.append(_diag(
                "G14_AUDIT_WRITE_FAILED",
                f"G14 AuditAccessRecord write failed: {type(exc).__name__}: {exc}",
                field="audit_access_record",
            ))
            return FormalReadGateResult(
                read_status="FAILED",
                truth_code="G14_FAILED",
                snapshot_domain=snapshot_domain,
                snapshot_version=snapshot_version,
                trade_date=trade_date,
                presented_binding_digest=binding_digest,
                row_binding_digest=row_binding_digest,
                envelope=None,
                raw_row=None,
                projection_id=None,
                issued_by_read_port_id=None,
                audit_id=None,
                active_intermediate_state_refs=(),
                diagnostics=tuple(diags),
            )
        return FormalReadGateResult(
            read_status="BLOCKED",
            truth_code=truth_code,
            snapshot_domain=snapshot_domain,
            snapshot_version=snapshot_version,
            trade_date=trade_date,
            presented_binding_digest=binding_digest,
            row_binding_digest=row_binding_digest,
            envelope=None,
            raw_row=None,
            projection_id=None,
            issued_by_read_port_id=None,
            audit_id=aid,
            active_intermediate_state_refs=(),
            diagnostics=tuple(diags),
        )

    # Open caller session (if caller_pid is a known login role) and
    # derive the presented EnvironmentBinding mechanically (G03).
    if caller_pid not in KIND_OF_PID:
        # Unknown principal id: record unauthenticated DENIED via
        # M12 read-gate service session.
        g_conn = identity.role_connection(dbname, M12_READER_PID)
        try:
            binding = derive_session_binding(g_conn, env_kind, run_scope)
            return _audit_denial_and_return(
                g_conn,
                binding_digest=binding.binding_digest,
                verified_pid=None,
                truth_code="QHA2",
                deny_code="QHA2_UNKNOWN_PRINCIPAL",
                row_binding_digest=None,
                diags=[_diag("QHA2_UNKNOWN_PRINCIPAL",
                             f"unknown caller principal {caller_pid!r}")],
            )
        finally:
            g_conn.close()

    conn = identity.role_connection(dbname, caller_pid)
    try:
        try:
            presented_binding = derive_session_binding(
                conn, env_kind, run_scope
            )
        except Exception as exc:  # noqa: BLE001
            return FormalReadGateResult(
                read_status="FAILED",
                truth_code="G03_ENV_DERIVE_FAILED",
                snapshot_domain=snapshot_domain,
                snapshot_version=snapshot_version,
                trade_date=trade_date,
                presented_binding_digest="",
                row_binding_digest=None,
                envelope=None,
                raw_row=None,
                projection_id=None,
                issued_by_read_port_id=None,
                audit_id=None,
                active_intermediate_state_refs=(),
                diagnostics=(_diag(
                    "G03_ENV_DERIVE_FAILED",
                    f"environment derivation failed: {exc}",
                ),),
            )
        presented = presented_binding.binding_digest

        # G01 + G02: authenticate caller as active M12_CONSUMER_READER
        # holding target_domain read allocation.
        if KIND_OF_PID[caller_pid] != "M12_CONSUMER_READER":
            # Caller cannot write AuditAccessRecord itself (SS8.6);
            # read gate records DENIED via M12 gate session with
            # verified_caller_principal_id=None and declared_caller_id.
            g_conn = identity.role_connection(dbname, M12_READER_PID)
            try:
                iso_binding = derive_session_binding(
                    g_conn, "ISOLATED",
                    run_scope if env_kind == "ISOLATED" else None,
                )
                audit_env = (presented if env_kind == "ISOLATED"
                             else iso_binding.binding_digest)
                return _audit_denial_and_return(
                    g_conn,
                    binding_digest=audit_env,
                    verified_pid=None,
                    truth_code="QHA2",
                    deny_code="QHA2_CALLER_NOT_M12_CONSUMER_READER",
                    row_binding_digest=None,
                    diags=[_diag(
                        "QHA2_CALLER_NOT_M12_CONSUMER_READER",
                        f"caller {caller_pid!r} is not M12_CONSUMER_READER",
                    )],
                )
            finally:
                g_conn.close()

        # Check G03 FORMAL environment presenting against ISOLATED row:
        # if env_kind == FORMAL we still check persisted row binding
        # after authenticating on the DB's real ISOLATED registration
        # OR fail at G01 if no FORMAL registration exists.
        triple, domain_ok, deny_code = measure_m12_consumer_session(
            conn, presented, snapshot_domain
        )
        if triple is None:
            # Check if this is an ENV-18 FORMAL-presented binding
            # against an ISOLATED-bound row (SS9.11 G03 / ENV-18).
            if env_kind == "FORMAL":
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT environment_binding_digest "
                        "FROM cmd_core.formal_history_snapshot "
                        "WHERE snapshot_domain = %s "
                        "AND snapshot_version = %s "
                        "AND trade_date = %s LIMIT 1",
                        (snapshot_domain, snapshot_version, trade_date),
                    )
                    probe_row = cur.fetchone()
                if probe_row is not None and probe_row[0] != presented:
                    row_env = probe_row[0]
                    return _audit_denial_and_return(
                        conn,
                        binding_digest=row_env,
                        verified_pid=caller_pid,
                        truth_code="ST5",
                        deny_code="G03_ENVIRONMENT_BINDING_MISMATCH",
                        row_binding_digest=row_env,
                        diags=[_diag(
                            "G03_ENVIRONMENT_BINDING_MISMATCH",
                            "presented FORMAL binding differs from persisted "
                            "ISOLATED row binding (ST5)",
                            field="environment_binding",
                        )],
                    )
            g_conn = identity.role_connection(dbname, M12_READER_PID)
            try:
                return _audit_denial_and_return(
                    g_conn,
                    binding_digest=presented,
                    verified_pid=None,
                    truth_code="QHA2",
                    deny_code=deny_code or "QHA2_AUTH_DENIED",
                    row_binding_digest=None,
                    diags=[_diag(
                        deny_code or "QHA2_AUTH_DENIED",
                        f"G01 authentication failed for {caller_pid!r}",
                    )],
                )
            finally:
                g_conn.close()

        if not domain_ok:
            return _audit_denial_and_return(
                conn,
                binding_digest=presented,
                verified_pid=triple["principal_id"],
                truth_code="G02_DENIED",
                deny_code="M12_PERMISSION_DENIED",
                row_binding_digest=None,
                diags=[_diag(
                    "M12_PERMISSION_DENIED",
                    f"caller lacks domain read allocation for "
                    f"{snapshot_domain!r}",
                    field="snapshot_domain",
                )],
            )

        # G04: explicit non-implicit snapshot_version
        if (type(snapshot_version) is not str
                or not snapshot_version.strip()
                or snapshot_version.strip().lower()
                in FORBIDDEN_IMPLICIT_VERSION_TOKENS):
            return _audit_denial_and_return(
                conn,
                binding_digest=presented,
                verified_pid=triple["principal_id"],
                truth_code="G04_INVALID",
                deny_code="M12_INVALID_SNAPSHOT_VERSION",
                row_binding_digest=None,
                diags=[_diag(
                    "M12_INVALID_SNAPSHOT_VERSION",
                    f"implicit or blank snapshot_version "
                    f"{snapshot_version!r} forbidden (G04/U07)",
                    field="snapshot_version",
                )],
            )

        # G04 existence + G03 row binding fetch via reader's own session
        with conn.cursor() as cur:
            cur.execute(
                "SELECT environment_binding_digest, snapshot_domain, "
                "snapshot_version, trade_date, cutoff_at, ledger_as_of, "
                "snapshot_as_of_basis, read_semantics, "
                "contains_same_day_t_cmd_changes, coverage_status, "
                "coverage_enumeration, coverage_items, "
                "is_verified_legal_empty, origin_kind, "
                "parent_snapshot_refs, companion_snapshot_refs, "
                "command_refs, authorization_refs, run_manifest_ref, "
                "seed_provenance, records, historical_records, "
                "same_day_role_changes, same_day_role_cmd_change_refs, "
                "isolated_unconfirmed_candidates, "
                "candidate_channel_status, diagnostics, content_digest, "
                "digest_schema_version, read_status "
                "FROM cmd_core.formal_history_snapshot "
                "WHERE snapshot_domain = %s "
                "AND snapshot_version = %s "
                "AND environment_binding_digest = %s",
                (snapshot_domain, snapshot_version, presented),
            )
            fhs_row = cur.fetchone()

            cur.execute(
                "SELECT registry_entry_id, environment_binding_digest, "
                "snapshot_domain, trade_date, snapshot_as_of_basis, "
                "revision, snapshot_version, ledger_as_of, assembled_at, "
                "coverage_status, is_verified_legal_empty, "
                "content_digest, companion_refs, origin_kind, "
                "authorization_ref "
                "FROM cmd_core.snapshot_version_registry "
                "WHERE snapshot_domain = %s "
                "AND snapshot_version = %s "
                "AND environment_binding_digest = %s",
                (snapshot_domain, snapshot_version, presented),
            )
            svr_row = cur.fetchone()

        if fhs_row is None or svr_row is None:
            return _audit_denial_and_return(
                conn,
                binding_digest=presented,
                verified_pid=triple["principal_id"],
                truth_code="G04_NOT_FOUND",
                deny_code="M12_SNAPSHOT_NOT_FOUND",
                row_binding_digest=fhs_row[0] if fhs_row else None,
                diags=[_diag(
                    "M12_SNAPSHOT_NOT_FOUND",
                    f"persisted snapshot or registry row missing for "
                    f"({snapshot_domain}, {snapshot_version})",
                    field="snapshot_version",
                )],
            )

        row_dict = {
            "environment_binding": fhs_row[0],
            "snapshot_domain": fhs_row[1],
            "snapshot_version": fhs_row[2],
            "trade_date": fhs_row[3],
            "cutoff_at": fhs_row[4],
            "ledger_as_of": fhs_row[5],
            "snapshot_as_of_basis": fhs_row[6],
            "read_semantics": fhs_row[7],
            "contains_same_day_t_cmd_changes": fhs_row[8],
            "coverage_status": fhs_row[9],
            "coverage_enumeration": fhs_row[10],
            "coverage_items": fhs_row[11],
            "is_verified_legal_empty": fhs_row[12],
            "origin_kind": fhs_row[13],
            "parent_snapshot_refs": fhs_row[14],
            "companion_snapshot_refs": fhs_row[15],
            "command_refs": fhs_row[16],
            "authorization_refs": fhs_row[17],
            "run_manifest_ref": fhs_row[18],
            "seed_provenance": fhs_row[19],
            "records": fhs_row[20],
            "historical_records": fhs_row[21],
            "same_day_role_changes": fhs_row[22],
            "same_day_role_cmd_change_refs": fhs_row[23],
            "isolated_unconfirmed_candidates": fhs_row[24],
            "candidate_channel_status": fhs_row[25],
            "diagnostics": fhs_row[26],
            "content_digest": fhs_row[27],
            "digest_schema_version": fhs_row[28],
            "read_status": fhs_row[29],
        }
        svr_dict = {
            "registry_entry_id": svr_row[0],
            "environment_binding": svr_row[1],
            "snapshot_domain": svr_row[2],
            "trade_date": svr_row[3],
            "snapshot_as_of_basis": svr_row[4],
            "revision": svr_row[5],
            "snapshot_version": svr_row[6],
            "ledger_as_of": svr_row[7],
            "assembled_at": svr_row[8],
            "coverage_status": svr_row[9],
            "is_verified_legal_empty": svr_row[10],
            "content_digest": svr_row[11],
            "companion_refs": svr_row[12],
            "origin_kind": svr_row[13],
            "authorization_ref": svr_row[14],
        }

        def _st5(code: str, msg: str, field_name: str | None = None):
            return _audit_denial_and_return(
                conn,
                binding_digest=presented,
                verified_pid=triple["principal_id"],
                truth_code="ST5",
                deny_code=code,
                row_binding_digest=row_dict["environment_binding"],
                diags=[_diag(code, msg, field=field_name)],
            )

        # G03: binding equality & FORMAL guards
        if (row_dict["environment_binding"] != presented
                or svr_dict["environment_binding"] != presented):
            return _st5("G03_ENVIRONMENT_BINDING_MISMATCH",
                        "snapshot or registry environment_binding differs",
                        "environment_binding")
        if env_kind == "FORMAL" and (
                run_scope is not None
                or snapshot_version.startswith("cmd-test-")):
            return _st5("G03_FORMAL_ISOLATED_CONTAMINATION",
                        "FORMAL environment forbids run_scope or cmd-test-",
                        "environment_binding")

        # G05: real M01 read_calendar verification + domain/date echo
        if enforce_trading_day:
            if cal_port is None:
                return _audit_denial_and_return(
                    conn,
                    binding_digest=presented,
                    verified_pid=triple["principal_id"],
                    truth_code="G05_CALENDAR",
                    deny_code="UB10_CALENDAR_UNAVAILABLE",
                    row_binding_digest=row_dict["environment_binding"],
                    diags=[_diag("UB10_CALENDAR_UNAVAILABLE",
                                 "M01 read_calendar not supplied (G05/UB-10)")],
                )
            req_cal = cal_port(trade_date.isoformat())
            row_cal = cal_port(row_dict["trade_date"].isoformat())
            if req_cal is None or row_cal is None:
                return _audit_denial_and_return(
                    conn,
                    binding_digest=presented,
                    verified_pid=triple["principal_id"],
                    truth_code="G05_CALENDAR",
                    deny_code="UB10_CALENDAR_DAY_MISSING",
                    row_binding_digest=row_dict["environment_binding"],
                    diags=[_diag("UB10_CALENDAR_DAY_MISSING",
                                 f"M01 read_calendar returned no day for "
                                 f"{trade_date.isoformat()}")],
                )
            cal_diags: list[Diagnostic] = []
            if req_cal[0] is not True:
                cal_diags.append(_diag(
                    "NON_TRADING_DAY_READ_REQUEST",
                    f"request trade_date {trade_date.isoformat()} is closed",
                    field="trade_date",
                ))
            if row_cal[0] is not True:
                cal_diags.append(_diag(
                    "NON_TRADING_DAY_SNAPSHOT_VERSION",
                    f"snapshot trade_date {row_dict['trade_date'].isoformat()}"
                    " is closed",
                    field="trade_date",
                ))
            if cal_diags:
                return _audit_denial_and_return(
                    conn,
                    binding_digest=presented,
                    verified_pid=triple["principal_id"],
                    truth_code="G05_CALENDAR",
                    deny_code=cal_diags[0].code,
                    row_binding_digest=row_dict["environment_binding"],
                    diags=cal_diags,
                )

        if (row_dict["snapshot_domain"] != snapshot_domain
                or svr_dict["snapshot_domain"] != snapshot_domain
                or row_dict["trade_date"] != trade_date
                or svr_dict["trade_date"] != trade_date):
            return _st5("G05_DOMAIN_OR_DATE_MISMATCH",
                        "persisted domain or trade_date does not echo request",
                        "trade_date")

        # G06: fixed basis + T-1 / same-day gates
        fixed_basis = FORMAL_DOMAIN_BASIS.get(snapshot_domain)
        if (fixed_basis is None
                or row_dict["snapshot_as_of_basis"] != fixed_basis
                or svr_dict["snapshot_as_of_basis"] != fixed_basis
                or (expected_as_of_basis is not None
                    and expected_as_of_basis != fixed_basis)):
            return _st5("G06_BASIS_MISMATCH",
                        f"basis {row_dict['snapshot_as_of_basis']!r} != "
                        f"{fixed_basis!r}",
                        "snapshot_as_of_basis")
        if type(row_dict["contains_same_day_t_cmd_changes"]) is not bool:
            return _st5("G06_CONTAINS_SAME_DAY_NOT_BOOL",
                        "contains_same_day_t_cmd_changes must be exact bool",
                        "contains_same_day_t_cmd_changes")
        same_day_refs = tuple(row_dict["same_day_role_cmd_change_refs"] or ())
        if snapshot_domain in T_MINUS_1_DOMAINS:
            if (row_dict["contains_same_day_t_cmd_changes"] is not False
                    or len(same_day_refs) > 0
                    or _local_date_utc8(row_dict["ledger_as_of"])
                    >= trade_date):
                return _st5("G06_T_MINUS_1_ISOLATION_VIOLATION",
                            "T-1 domain violated same-day flag, refs, or "
                            "ledger_as_of < trade_date (UTC+8)",
                            "ledger_as_of")
        elif snapshot_domain == "SAME_DAY_ROLE_AS_OF_T":
            if (tuple(sorted(set(same_day_refs))) != same_day_refs
                    or row_dict["contains_same_day_t_cmd_changes"]
                    != bool(same_day_refs)):
                return _st5("G06_SAME_DAY_REFS_MISMATCH",
                            "SAME_DAY_ROLE_AS_OF_T contains_same_day flag "
                            "inconsistent with same_day_role_cmd_change_refs",
                            "same_day_role_cmd_change_refs")

        # G07: source branch mutual exclusion & no seed fallback
        if row_dict["read_semantics"] != READ_SEMANTICS_PHASE1A:
            return _st5("G07_READ_SEMANTICS_MISMATCH",
                        f"read_semantics {row_dict['read_semantics']!r} != "
                        f"{READ_SEMANTICS_PHASE1A!r}",
                        "read_semantics")
        if row_dict["seed_provenance"] is not None:
            return _st5("G07_SEED_PROVENANCE_FORBIDDEN",
                        f"general CMD branch forbids seed_provenance "
                        f"{row_dict['seed_provenance']!r}",
                        "seed_provenance")

        # G08: three-way canonical SHA-256 digest recomputation
        if row_dict["digest_schema_version"] != DIGEST_SCHEMA_V1:
            return _st5("G08_DIGEST_SCHEMA_MISMATCH",
                        f"digest_schema_version "
                        f"{row_dict['digest_schema_version']!r} != "
                        f"{DIGEST_SCHEMA_V1!r}",
                        "digest_schema_version")
        try:
            recomputed = compute_persisted_snapshot_digest(row_dict)
        except Exception as exc:  # noqa: BLE001
            return _st5("G08_DIGEST_RECOMPUTE_ERROR",
                        f"canonical digest recomputation failed: {exc}",
                        "content_digest")
        if (recomputed != row_dict["content_digest"]
                or recomputed != svr_dict["content_digest"]):
            return _st5("G08_THREE_WAY_DIGEST_MISMATCH",
                        "recomputed != row.content_digest != "
                        "registry.content_digest",
                        "content_digest")

        # G09: coverage cardinality & legal-empty combination checks
        records = tuple(row_dict["records"] or ())
        historical_records = tuple(row_dict["historical_records"] or ())
        cov_items = tuple(row_dict["coverage_items"] or ())
        cov_enum = row_dict["coverage_enumeration"]
        cov_status = row_dict["coverage_status"]
        legal_empty = row_dict["is_verified_legal_empty"]
        persisted_status = row_dict["read_status"]

        if (snapshot_domain not in ("PRIOR_ROLE_T_MINUS_1",
                                    "SAME_DAY_ROLE_AS_OF_T")
                and len(historical_records) > 0):
            return _st5("G09_NON_ROLE_HISTORICAL_RECORDS",
                        "non-role domain cannot carry historical_records",
                        "historical_records")

        enum_status = (cov_enum.get("enumeration_status")
                       if isinstance(cov_enum, dict) else cov_status)
        if persisted_status == "COMPLETE":
            if (enum_status != "VERIFIED"
                    or type(legal_empty) is not bool
                    or legal_empty != (len(records) == 0)):
                return _st5("G09_LEGAL_EMPTY_CONTRADICTION",
                            "COMPLETE snapshot legal-empty / enumeration "
                            "contradiction",
                            "is_verified_legal_empty")
            if any(isinstance(ci, dict)
                   and ci.get("coverage_state") == "UNKNOWN"
                   for ci in cov_items):
                return _st5("G09_COMPLETE_WITH_UNKNOWN_ITEM",
                            "COMPLETE snapshot cannot carry UNKNOWN item",
                            "coverage_items")
        elif persisted_status in ("PARTIAL", "UNKNOWN"):
            if legal_empty is not None:
                return _st5("G09_NON_COMPLETE_LEGAL_EMPTY_NON_NULL",
                            f"{persisted_status} must carry "
                            "is_verified_legal_empty=None",
                            "is_verified_legal_empty")
            if persisted_status == "UNKNOWN" and len(records) > 0:
                return _st5("G09_UNKNOWN_WITH_RECORDS",
                            "UNKNOWN snapshot must carry records=()",
                            "records")
        else:
            return _st5("G09_INVALID_PERSISTED_STATUS",
                        f"unsupported persisted read_status "
                        f"{persisted_status!r}",
                        "read_status")

        # G10: closed record keys, 14-field fractal UnifiedFormalRecordHeader,
        # SS2.1.1 record_source whitelist/forbidden set & temporal chain.
        same_day_changes = tuple(row_dict["same_day_role_changes"] or ())
        g10_err = validate_g10_snapshot_records(
            snapshot_domain,
            records=records,
            historical_records=historical_records,
            same_day_role_changes=same_day_changes,
            ledger_as_of=row_dict["ledger_as_of"],
            cutoff_at=row_dict["cutoff_at"],
            req_cutoff_at=cutoff_at,
            trade_date=trade_date,
        )
        if g10_err is not None:
            return _st5(g10_err[0], g10_err[1], g10_err[2])

        # G11: role invariants (role_type, single active leader) and
        # historical pool reduction at row.ledger_as_of (NEVER current
        # ActivePoolSegmentProjection!).
        if snapshot_domain in ("PRIOR_ROLE_T_MINUS_1",
                               "SAME_DAY_ROLE_AS_OF_T"):
            leaders_by_cycle: dict[tuple[str, str], int] = {}
            for rec in (*records, *historical_records):
                if "role_kind" in rec:
                    return _st5("G11_DEPRECATED_ROLE_KIND",
                                "deprecated key role_kind forbidden (use "
                                "role_type)", "role_kind")
                rtype = rec.get("role_type")
                if rtype not in ("FORMAL_LEADER", "FORMAL_ZHONGJUN"):
                    return _st5("G11_INVALID_ROLE_TYPE",
                                f"invalid role_type {rtype!r}", "role_type")
            for rec in records:
                if rec.get("role_type") == "FORMAL_LEADER":
                    ck = (str(rec.get("mainline_id")),
                          str(rec.get("identity_cycle_id") or ""))
                    leaders_by_cycle[ck] = leaders_by_cycle.get(ck, 0) + 1
                    if leaders_by_cycle[ck] > 1:
                        return _st5("G11_AP_R13_DUPLICATE_LEADER",
                                    f">=2 active leaders for {ck}",
                                    "records")
        elif snapshot_domain == "REGISTRY_LIVE_IDENTITY":
            for rec in records:
                istatus = rec.get("identity_status")
                if istatus not in ("confirmed", "void_duplicate", None):
                    return _st5("G11_INVALID_IDENTITY_STATUS",
                                f"invalid identity_status {istatus!r}",
                                "identity_status")
        elif snapshot_domain == "ACTIVE_POOL_T_MINUS_1":
            # SS9.11 G11 / CMD-R13: verify historical pool snapshot
            # against full ledger reduction at row.ledger_as_of --
            # NEVER against current ActivePoolSegmentProjection.
            reduced = reduce_pool_ledger_as_of(
                conn,
                binding_digest=presented,
                target_domain="ACTIVE_POOL_T_MINUS_1",
                watermark=row_dict["ledger_as_of"],
            )
            snap_pairs: set[tuple[str, tuple[str, str, str, str]]] = set()
            seen_qkeys: set[tuple[str, str, str, str]] = set()
            for rec in records:
                seg_id = rec.get("qualification_segment_id")
                qkey = rec.get("qualification_key")
                if not seg_id or qkey is None:
                    return _st5("G11_POOL_RECORD_MALFORMED",
                                "pool record missing segment_id or key",
                                "records")
                ckey = _canonical_pool_key(qkey)
                if ckey in seen_qkeys:
                    return _st5("G11_POOL_DUPLICATE_KEY",
                                f"duplicate qualification_key {ckey}",
                                "records")
                seen_qkeys.add(ckey)
                snap_pairs.add((str(seg_id), ckey))
            if snap_pairs != reduced["active_key_pairs"]:
                return _st5("G11_POOL_HISTORICAL_REDUCTION_MISMATCH",
                            "ACTIVE_POOL_T_MINUS_1 records diverge from "
                            "ledger reduction at row.ledger_as_of",
                            "records")

        # G12b: active intermediate states & projection drift check
        active_is_refs, is_drift, g12b_diags = _check_g12b_intermediate_states(
            conn,
            binding_digest=presented,
            target_domain=snapshot_domain,
            watermarks=(row_dict["ledger_as_of"],),
        )
        if is_drift:
            return _audit_denial_and_return(
                conn,
                binding_digest=presented,
                verified_pid=triple["principal_id"],
                truth_code="ST5",
                deny_code="INTERMEDIATE_STATE_PROJECTION_DRIFT",
                row_binding_digest=row_dict["environment_binding"],
                diags=g12b_diags,
            )

        # G13: trusted in-process projection registration
        try:
            proj_id, port_id = PROJECTION_REGISTRY.issue(
                domain=snapshot_domain,
                version=snapshot_version,
                trade_date=trade_date,
                principal_id=triple["principal_id"],
                binding_digest=presented,
            )
        except Exception as exc:  # noqa: BLE001
            return FormalReadGateResult(
                read_status="FAILED",
                truth_code="G13_FAILED",
                snapshot_domain=snapshot_domain,
                snapshot_version=snapshot_version,
                trade_date=trade_date,
                presented_binding_digest=presented,
                row_binding_digest=row_dict["environment_binding"],
                envelope=None,
                raw_row=None,
                projection_id=None,
                issued_by_read_port_id=None,
                audit_id=None,
                active_intermediate_state_refs=(),
                diagnostics=(_diag("G13_PROJECTION_FAILED", str(exc)),),
            )

        # G14: fail-closed AuditAccessRecord persistence BEFORE returning data
        try:
            audit_id = write_g14_audit_access_record(
                conn,
                binding_digest=presented,
                run_id=run_id,
                correlation_id=correlation_id,
                verified_caller_principal_id=triple["principal_id"],
                declared_caller_id=caller_pid,
                target_asset_key=target_asset_key,
                auth_decision=AuthorizationDecisionKind.ALLOWED,
                deny_reason_code=None,
            )
        except Exception as exc:  # noqa: BLE001 -- G14 fail-closed
            try:
                conn.rollback()
            except Exception:  # noqa: BLE001
                pass
            return FormalReadGateResult(
                read_status="FAILED",
                truth_code="G14_FAILED",
                snapshot_domain=snapshot_domain,
                snapshot_version=snapshot_version,
                trade_date=trade_date,
                presented_binding_digest=presented,
                row_binding_digest=row_dict["environment_binding"],
                envelope=None,
                raw_row=None,
                projection_id=None,
                issued_by_read_port_id=None,
                audit_id=None,
                active_intermediate_state_refs=(),
                diagnostics=(_diag(
                    "G14_AUDIT_WRITE_FAILED",
                    f"G14 AuditAccessRecord insert failed: "
                    f"{type(exc).__name__}: {exc}",
                    field="audit_access_record",
                ),),
            )

        # Apply SS2.1 / Contract SS4.5 UB-13 three-domain propagation
        # equation (a)-(c) to the read projection.  Non-UB-13 domains
        # (REGISTRY_LIVE_IDENTITY, LIVE_SCOPE, FORMAL_ANNOTATION) pass
        # through unmodified so baseline LiveScopeEntryView projects
        # normally.  Persisted raw_row remains untouched for audit.
        row_diags: list[Diagnostic] = []
        for raw_d in (row_dict.get("diagnostics") or ()):
            if isinstance(raw_d, Diagnostic):
                row_diags.append(raw_d)
            elif isinstance(raw_d, dict) and raw_d.get("code"):
                row_diags.append(Diagnostic(
                    code=str(raw_d["code"]),
                    message=str(raw_d.get("message") or raw_d["code"]),
                    field=raw_d.get("field"),
                    key=tuple(raw_d.get("key") or ()),
                ))
        combined_diags = tuple(row_diags) + tuple(g12b_diags)

        ub13_res = apply_ub13_propagation(
            snapshot_domain,
            records=records,
            historical_records=historical_records,
            coverage_items=cov_items,
            enumeration_status=(
                enum_status if enum_status in ("VERIFIED", "UNKNOWN")
                else "VERIFIED"
            ),
            diagnostics=combined_diags,
        )

        # When UB-13 triggered or coverage_items were explicitly supplied,
        # use the recomputed status/records/legal_empty/empty_kind from
        # SS2.1 (c).  When neither UB-13 nor coverage_items are present
        # (legacy AC-06 fixtures with cov_items=[]), preserve the G09
        # persisted status & records faithfully.
        if ub13_res.ub13_keys or len(cov_items) > 0:
            eff_status = ub13_res.read_status
            eff_records = ub13_res.records
            eff_hist = ub13_res.historical_records
            eff_legal_empty = ub13_res.is_verified_legal_empty
            eff_empty_kind = ub13_res.empty_kind
            eff_cov_items = ub13_res.coverage_items
            eff_diags = ub13_res.diagnostics
        else:
            eff_status = ArtifactStatus(persisted_status)
            eff_records = records if eff_status is not ArtifactStatus.UNKNOWN else ()
            eff_hist = (
                historical_records
                if eff_status is not ArtifactStatus.UNKNOWN
                else ()
            )
            eff_legal_empty = (
                legal_empty if eff_status is ArtifactStatus.COMPLETE else None
            )
            eff_empty_kind = (
                SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY
                if eff_status is ArtifactStatus.COMPLETE and eff_legal_empty is True
                else SnapshotEmptyKind.NON_EMPTY
                if eff_status is ArtifactStatus.COMPLETE
                else None
            )
            eff_cov_items = ()
            eff_diags = combined_diags

        # Construct M12 FormalHistorySnapshotEnvelope (IF-09 minimal
        # carrier: PARTIAL + coverage_items + diagnostics) for the 6
        # frozen SnapshotDomain values (FORMAL_ANNOTATION and
        # SAME_DAY_ROLE_AS_OF_T remain outside frozen m12.SnapshotDomain
        # per S3-REG-05).
        envelope = None
        if snapshot_domain in {d.value for d in SnapshotDomain}:
            envelope = FormalHistorySnapshotEnvelope(
                read_status=eff_status,
                snapshot_domain=SnapshotDomain(snapshot_domain),
                echoed_snapshot_version=snapshot_version,
                trade_date=trade_date,
                cutoff_at=row_dict["cutoff_at"],
                read_semantics=READ_SEMANTICS_PHASE1A,
                snapshot_as_of_basis=row_dict["snapshot_as_of_basis"],
                contains_same_day_t_cmd_changes=
                    row_dict["contains_same_day_t_cmd_changes"],
                is_verified_legal_empty=eff_legal_empty,
                seed_provenance=None,
                records=eff_records,
                isolated_unconfirmed_candidates=(),
                candidate_channel_status=None,
                diagnostics=eff_diags,
                projection_id=proj_id,
                issued_by_read_port_id=port_id,
                empty_kind=eff_empty_kind,
                coverage_items=eff_cov_items,
            )

        truth = (
            "ST2" if eff_status is ArtifactStatus.COMPLETE and eff_legal_empty is True
            else "ST1" if eff_status is ArtifactStatus.COMPLETE
            else "ST_PARTIAL" if eff_status is ArtifactStatus.PARTIAL
            else "ST3"
        )
        return FormalReadGateResult(
            read_status=eff_status.value,
            truth_code=truth,
            snapshot_domain=snapshot_domain,
            snapshot_version=snapshot_version,
            trade_date=trade_date,
            presented_binding_digest=presented,
            row_binding_digest=row_dict["environment_binding"],
            envelope=envelope,
            raw_row=row_dict,
            projection_id=proj_id,
            issued_by_read_port_id=port_id,
            audit_id=audit_id,
            active_intermediate_state_refs=active_is_refs,
            diagnostics=eff_diags,
            coverage_items=eff_cov_items,
            ub13_keys=ub13_res.ub13_keys,
            projected_records=eff_records,
            projected_historical_records=eff_hist,
        )
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Real domain-applicable consumer adapters (M09 / M10 / M11 / M14)
# Every adapter projects real G01-G14 verified persisted snapshots into
# frozen consumer contract DTOs and invokes the REAL production engine
# validators/projectors in engines/ -- zero fixed-success adapters.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConsumerAdapterVerification:
    consumer: str  # M09, M10, M11, M14
    domain: str
    status: str  # VERIFIED, BLOCKED, FAILED
    detail: str
    audit_ids: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


def _find_companion_version(raw_row: dict[str, Any],
                            companion_domain: str) -> str | None:
    refs = raw_row.get("companion_snapshot_refs") or ()
    for item in refs:
        if isinstance(item, dict):
            dom = item.get("domain") or item.get("snapshot_domain")
            ver = item.get("snapshot_version")
            if dom == companion_domain and ver:
                return str(ver)
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            if item[0] == companion_domain and item[1]:
                return str(item[1])
    return None


def _build_joint_live_scope_views(
    reg_gate: FormalReadGateResult,
    scope_gate: FormalReadGateResult,
) -> tuple[list[dict[str, Any]], list[Diagnostic]]:
    """Join G01-G14 verified REGISTRY_LIVE_IDENTITY + LIVE_SCOPE rows
    into verified live entries (SS9.4.1 / SS9.5.1 / SS9.6.2)."""
    diags: list[Diagnostic] = []
    if reg_gate.raw_row is None or scope_gate.raw_row is None:
        return [], [_diag("JOINT_LIVE_SCOPE_MISSING",
                          "registry or scope row missing")]
    scope_by_mid: dict[str, dict[str, Any]] = {}
    for srec in (scope_gate.raw_row["records"] or ()):
        mid = srec.get("mainline_id")
        if mid in scope_by_mid:
            diags.append(_diag("JOINT_DUPLICATE_SCOPE",
                               f"duplicate scope for {mid}"))
            return [], diags
        scope_by_mid[str(mid)] = srec

    joined: list[dict[str, Any]] = []
    for rrec in (reg_gate.raw_row["records"] or ()):
        if rrec.get("is_live") is not True:
            continue
        mid = str(rrec["mainline_id"])
        srec = scope_by_mid.get(mid)
        if srec is None:
            diags.append(_diag("JOINT_MISSING_SCOPE",
                               f"live mainline {mid} missing LIVE_SCOPE row"))
            return [], diags
        expected_sv = rrec.get("current_scope_version")
        actual_sv = srec.get("scope_version")
        if expected_sv and actual_sv != expected_sv:
            diags.append(_diag(
                "JOINT_SCOPE_VERSION_MISMATCH",
                f"mainline {mid} scope_version {actual_sv!r} != "
                f"registry {expected_sv!r}",
            ))
            return [], diags
        joined.append({
            "mainline_id": mid,
            "is_live_existing": True,
            "scope_version": str(actual_sv),
            "member_stock_ids": tuple(sorted(
                set(srec.get("member_stock_ids") or ()))),
            "member_root_ids": tuple(sorted(
                set(srec.get("member_root_ids") or ()))),
            "scope_members_verified": bool(
                srec.get("scope_members_verified", False)),
        })
    joined.sort(key=lambda x: x["mainline_id"])
    return joined, diags


class _RealM10CalendarPort:
    """Real M01 read_calendar adapter for M10 admission verification."""

    def __init__(self, cal_port):
        self._cal = cal_port

    def read_calendar(self, *, exchange: str, trade_date: date,
                      purpose: str) -> C10.CalendarDayView:
        res = self._cal(trade_date.isoformat())
        if res is None:
            return C10.CalendarDayView(
                ArtifactStatus.UNKNOWN, exchange, trade_date,
                None, None, READ_SEMANTICS_PHASE1A,
                (_diag("M01_CALENDAR_MISSING", trade_date.isoformat()),),
            )
        is_open, prev_iso = res
        return C10.CalendarDayView(
            ArtifactStatus.COMPLETE, exchange, trade_date,
            bool(is_open),
            date.fromisoformat(prev_iso) if prev_iso else None,
            READ_SEMANTICS_PHASE1A, (),
        )


class _CmdM10LiveReadPort:
    """Real M10M12FormalHistoryReadPort backed by the G01-G14 read gate."""

    def __init__(self, live_result: C10.PinnedLiveSnapshotReadResult):
        self._live = live_result

    def read_pinned_live_snapshot(
        self, *, live_snapshot_version: str, trade_date: date, purpose: str
    ) -> C10.PinnedLiveSnapshotReadResult:
        return self._live


def _verify_m09_live_scope(
    reg_gate: FormalReadGateResult,
    scope_gate: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    cal_port,
) -> ConsumerAdapterVerification:
    joined, jdiags = _build_joint_live_scope_views(reg_gate, scope_gate)
    if jdiags:
        return ConsumerAdapterVerification(
            "M09", reg_gate.snapshot_domain, "BLOCKED",
            f"M09 joint live/scope check failed: {jdiags[0].code}",
            audit_ids=tuple(a for a in (reg_gate.audit_id, scope_gate.audit_id)
                            if a),
            diagnostics=tuple(jdiags),
        )
    cal_res = cal_port(trade_date.isoformat())
    if cal_res is None:
        return ConsumerAdapterVerification(
            "M09", reg_gate.snapshot_domain, "BLOCKED",
            "M09 M01 calendar missing",
        )
    cal_view = C9.CalendarDayView(
        read_status=ArtifactStatus.COMPLETE,
        exchange="SSE",
        trade_date=trade_date,
        is_open=bool(cal_res[0]),
        open_trading_dates_window=(trade_date,),
        read_semantics=READ_SEMANTICS_PHASE1A,
    )
    entries = tuple(
        C9.LiveScopeEntryView(
            mainline_id=e["mainline_id"],
            is_live_existing=e["is_live_existing"],
            scope_version=e["scope_version"],
            member_stock_ids=e["member_stock_ids"],
            member_root_ids=e["member_root_ids"],
        )
        for e in joined
    )
    live_snap = C9.PinnedLiveSnapshotReadResult(
        read_status=ArtifactStatus.COMPLETE,
        live_snapshot_version=reg_gate.snapshot_version,
        trade_date=trade_date,
        cutoff_at=reg_gate.raw_row["cutoff_at"],
        read_semantics=READ_SEMANTICS_PHASE1A,
        live_entries=entries,
        diagnostics=(),
    )
    target_mid = entries[0].mainline_id if entries else "ml-zero-live-check"
    req = C9.SingleMainlineCycleRequest(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose="CMD_AC06_POST_COMMIT_READBACK",
        exchange="SSE",
        mainline_id=target_mid,
        live_snapshot_version=reg_gate.snapshot_version,
        m02_pinned_version_ref=None,
        m03_pinned_version_ref=None,
        m10_pre_pinned_version_ref=None,
    )
    adm = m09_mainline_cycle._evaluate_stage_a_admission(
        request=req,
        expected_entry=C9.M09EntryKind.E1_SINGLE_CYCLE,
        calendar=cal_view,
        live_snapshot=live_snap,
        injected_payload=None,
        require_target_scope=bool(entries),
        require_non_empty_members=bool(entries),
    )
    expected_ok = (
        adm.admission_status is C9.LiveAdmissionStatus.ADMITTED_LIVE_EXISTING
        if entries
        else adm.admission_status
        is C9.LiveAdmissionStatus.NOT_EVALUABLE_ZERO_LIVE_OR_EMPTY_SCOPE
    )
    if not expected_ok:
        return ConsumerAdapterVerification(
            "M09", reg_gate.snapshot_domain, "BLOCKED",
            f"M09 _evaluate_stage_a_admission rejected: "
            f"{adm.admission_status.value}",
            audit_ids=tuple(a for a in (reg_gate.audit_id, scope_gate.audit_id)
                            if a),
            diagnostics=tuple(adm.diagnostics),
        )
    return ConsumerAdapterVerification(
        "M09", reg_gate.snapshot_domain, "VERIFIED",
        f"M09 _evaluate_stage_a_admission -> {adm.admission_status.value} "
        f"(entries={len(entries)})",
        audit_ids=tuple(a for a in (reg_gate.audit_id, scope_gate.audit_id)
                        if a),
    )


def _verify_m10_live_scope(
    reg_gate: FormalReadGateResult,
    scope_gate: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    cal_port,
) -> ConsumerAdapterVerification:
    live_snap, jdiags = project_m10_live_snapshot(
        reg_gate, scope_gate, trade_date=trade_date
    )
    if live_snap is None or jdiags:
        return ConsumerAdapterVerification(
            "M10", reg_gate.snapshot_domain, "BLOCKED",
            f"M10 joint live/scope check failed: "
            f"{jdiags[0].code if jdiags else 'MISSING'}",
            diagnostics=tuple(jdiags),
        )
    entries = live_snap.live_entries
    target_mid = entries[0].mainline_id if entries else "ml-zero-live-check"
    req = C10.PreCycleRoleFactsRequest(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose="CMD_AC06_POST_COMMIT_READBACK",
        target_mainline_id=target_mid,
        live_snapshot_version=reg_gate.snapshot_version,
        role_snapshot_version="v-ac06-role-placeholder",
    )
    outcome = m10_role_research._run_shared_admission(
        req,
        m01_port=_RealM10CalendarPort(cal_port),
        m12_history_port=_CmdM10LiveReadPort(live_snap),
    )
    ok = (
        outcome.kind == "PASS" if entries
        else (outcome.kind == "EARLY_ARTIFACT"
              and outcome.artifact_status is ArtifactStatus.NOT_EVALUABLE)
    )
    if not ok:
        return ConsumerAdapterVerification(
            "M10", reg_gate.snapshot_domain, "BLOCKED",
            f"M10 _run_shared_admission rejected: kind={outcome.kind}",
            audit_ids=tuple(a for a in (reg_gate.audit_id, scope_gate.audit_id)
                            if a),
            diagnostics=tuple(outcome.diagnostics),
        )
    return ConsumerAdapterVerification(
        "M10", reg_gate.snapshot_domain, "VERIFIED",
        f"M10 _run_shared_admission -> {outcome.kind} "
        f"(scope={outcome.scope_version}, members={len(outcome.member_stock_ids)})",
        audit_ids=tuple(a for a in (reg_gate.audit_id, scope_gate.audit_id)
                        if a),
    )


def _slot_state_m10(cov_state: str) -> C10.PriorRoleAnchorState:
    if cov_state == "VERIFIED_PRESENT":
        return C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
    if cov_state == "VERIFIED_ABSENT":
        return C10.PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
    return C10.PriorRoleAnchorState.IDENTITY_UNKNOWN


def _slot_state_m11(cov_state: str) -> C11.FormalRolePresenceState:
    if cov_state == "VERIFIED_PRESENT":
        return C11.FormalRolePresenceState.PRESENT
    if cov_state == "VERIFIED_ABSENT":
        return C11.FormalRolePresenceState.LEGALLY_NO_ROLE
    return C11.FormalRolePresenceState.IDENTITY_UNKNOWN


def project_m10_live_snapshot(
    reg_gate: FormalReadGateResult,
    scope_gate: FormalReadGateResult,
    *,
    trade_date: date,
) -> tuple[C10.PinnedLiveSnapshotReadResult | None, list[Diagnostic]]:
    """Project G01-G14 verified REGISTRY_LIVE_IDENTITY + LIVE_SCOPE into
    M10 PinnedLiveSnapshotReadResult (SS9.5.1, IF-02).

    LiveScopeEntryView carries no CMD timestamp fields; verified
    INITIALIZATION_BASELINE registry/scope records project normally
    without UB-13 degradation.
    """
    joined, jdiags = _build_joint_live_scope_views(reg_gate, scope_gate)
    if jdiags:
        return None, jdiags
    entries = tuple(
        C10.LiveScopeEntryView(
            mainline_id=e["mainline_id"],
            is_live_existing=e["is_live_existing"],
            scope_version=e["scope_version"],
            member_stock_ids=e["member_stock_ids"],
        )
        for e in joined
    )
    combined_cov = tuple(reg_gate.coverage_items) + tuple(
        scope_gate.coverage_items
    )
    combined_diags = tuple(reg_gate.diagnostics) + tuple(
        scope_gate.diagnostics
    )
    status = ArtifactStatus(reg_gate.read_status)
    if ArtifactStatus(scope_gate.read_status) is ArtifactStatus.PARTIAL and (
        status is ArtifactStatus.COMPLETE
    ):
        status = ArtifactStatus.PARTIAL
    return (
        C10.PinnedLiveSnapshotReadResult(
            read_status=status,
            live_snapshot_version=reg_gate.snapshot_version,
            trade_date=trade_date,
            cutoff_at=reg_gate.raw_row["cutoff_at"],
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_entries=entries if status in (
                ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL
            ) else (),
            diagnostics=combined_diags,
            coverage_items=combined_cov,
        ),
        [],
    )


def project_m10_prior_role_snapshot(
    role_gate: FormalReadGateResult,
    *,
    mainline_id: str,
    trade_date: date,
    scope_member_set: set[str] | None = None,
) -> tuple[
    C10.PinnedPriorRoleSnapshotReadResult | None,
    tuple[C10.FormalAnchorIdentityRecord, ...],
    tuple[C10.FormalAnchorIdentityRecord, ...],
    list[Diagnostic],
    str | None,
]:
    """Project a G01-G14 + UB-13 propagated PRIOR_ROLE_T_MINUS_1 gate
    result into M10 PinnedPriorRoleSnapshotReadResult (IF-02),
    FormalRoleRecordView (SS9.5.3), and FormalAnchorIdentityRecord (SS9.5.4).

    Baseline records (INITIALIZATION_BASELINE with origin_cmd_applied_at=None)
    are NEVER placed into prior_formal_leaders / prior_formal_zhongjuns and
    NEVER produce FormalAnchorIdentityRecord; their slots deterministically
    map to IDENTITY_UNKNOWN with BASELINE_CMD_TIME_UNAVAILABLE diagnostics.
    """
    row = role_gate.raw_row
    if row is None:
        return None, (), (), [_diag("M10_PRIOR_ROLE_ROW_MISSING",
                                    "role_gate raw_row missing")], "M10_PRIOR_ROLE_ROW_MISSING"

    proj_records = (
        role_gate.projected_records
        if (role_gate.ub13_keys or role_gate.coverage_items
            or role_gate.projected_records)
        else tuple(row["records"] or ())
    )
    mid_cov = tuple(
        ci for ci in role_gate.coverage_items
        if len(ci.object_key.parts) >= 3
        and str(ci.object_key.parts[0]) == mainline_id
    )
    # Pick latest identity_cycle_id if multiple cycles appear for mainline_id
    slot_cov_by_role: dict[str, CoverageItem] = {}
    for ci in mid_cov:
        role_k = str(ci.object_key.parts[2])
        prev = slot_cov_by_role.get(role_k)
        if prev is None or str(ci.object_key.parts[1]) >= str(
            prev.object_key.parts[1]
        ):
            slot_cov_by_role[role_k] = ci

    m_recs = [
        r for r in proj_records
        if str(r.get("mainline_id")) == mainline_id
        and not is_ub13_baseline_record(r, domain="PRIOR_ROLE_T_MINUS_1")
    ]
    leaders: list[C10.FormalRoleRecordView] = []
    zhongjuns: list[C10.FormalRoleRecordView] = []
    inferred_scope: set[str] = set()
    for r in m_recs:
        rtype = str(r["role_type"])
        slot_ci = slot_cov_by_role.get(rtype)
        if slot_ci is not None and slot_ci.coverage_state == "UNKNOWN":
            continue
        eff_from = _parse_date(r.get("valid_from") or r.get("effective_from"))
        cmd_at = _parse_dt(
            r.get("origin_cmd_applied_at") or r.get("cmd_applied_at")
        )
        if eff_from is None or cmd_at is None:
            err_msg = (
                f"M10 prior role missing valid_from or cmd_applied_at "
                f"for {mainline_id}"
            )
            return None, (), (), [_diag("M10_PRIOR_ROLE_MALFORMED", err_msg)], err_msg
        view = C10.FormalRoleRecordView(
            role_record_id=str(r["role_record_id"]),
            mainline_id=mainline_id,
            role_type=C10.FormalRoleType(rtype),
            stock_id=str(r["stock_id"]),
            effective_from=eff_from,
            cmd_applied_at=cmd_at,
            is_cmd_effective=r.get("is_cmd_effective"),
            record_source=str(r["record_source"]),
        )
        inferred_scope.add(view.stock_id)
        if view.role_type is C10.FormalRoleType.FORMAL_LEADER:
            leaders.append(view)
        else:
            zhongjuns.append(view)

    leaders.sort(key=lambda v: (v.stock_id, v.role_record_id))
    zhongjuns.sort(key=lambda v: (v.stock_id, v.role_record_id))

    if slot_cov_by_role:
        leader_ci = slot_cov_by_role.get("FORMAL_LEADER")
        zhongjun_ci = slot_cov_by_role.get("FORMAL_ZHONGJUN")
        leader_state = (
            _slot_state_m10(leader_ci.coverage_state)
            if leader_ci is not None
            else (
                C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
                if role_gate.read_status == "UNKNOWN"
                else C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
                if leaders
                else C10.PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
            )
        )
        zhongjun_state = (
            _slot_state_m10(zhongjun_ci.coverage_state)
            if zhongjun_ci is not None
            else (
                C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
                if role_gate.read_status == "UNKNOWN"
                else C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
                if zhongjuns
                else C10.PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
            )
        )
        # SS9.5.2 single-mainline read_status recomputation from the two slots
        verified_slots = sum(
            s is not C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
            for s in (leader_state, zhongjun_state)
        )
        if role_gate.read_status == "UNKNOWN" or verified_slots == 0:
            snap_status = ArtifactStatus.UNKNOWN
            leaders = []
            zhongjuns = []
        elif verified_slots == 2:
            snap_status = ArtifactStatus.COMPLETE
        else:
            snap_status = ArtifactStatus.PARTIAL
    else:
        if role_gate.read_status == "UNKNOWN":
            snap_status = ArtifactStatus.UNKNOWN
            leader_state = C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
            zhongjun_state = C10.PriorRoleAnchorState.IDENTITY_UNKNOWN
            leaders = []
            zhongjuns = []
        else:
            snap_status = ArtifactStatus(role_gate.read_status)
            leader_state = (
                C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
                if leaders
                else C10.PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
            )
            zhongjun_state = (
                C10.PriorRoleAnchorState.FORMAL_ANCHOR_PRESENT
                if zhongjuns
                else C10.PriorRoleAnchorState.LEGALLY_NO_FORMAL_ANCHOR
            )

    # Carry UB-13 / read-gate diagnostics relevant to this mainline or global
    snap_diags = tuple(
        d for d in role_gate.diagnostics
        if not d.key or mainline_id in d.key
    )
    snap = C10.PinnedPriorRoleSnapshotReadResult(
        read_status=snap_status,
        role_snapshot_version=role_gate.snapshot_version,
        mainline_id=mainline_id,
        trade_date=trade_date,
        cutoff_at=row["cutoff_at"],
        read_semantics=READ_SEMANTICS_PHASE1A,
        snapshot_as_of_basis=row["snapshot_as_of_basis"],
        contains_same_day_t_cmd_changes=row["contains_same_day_t_cmd_changes"],
        leader_anchor_state=leader_state,
        prior_formal_leaders=tuple(leaders),
        zhongjun_anchor_state=zhongjun_state,
        prior_formal_zhongjuns=tuple(zhongjuns),
        candidate_channel_status=None,
        unconfirmed_candidates=(),
        diagnostics=snap_diags,
        coverage_items=mid_cov if mid_cov else role_gate.coverage_items,
    )
    eff_diags: list[Diagnostic] = []
    if snap_status is ArtifactStatus.UNKNOWN:
        eff_l: list[C10.FormalAnchorIdentityRecord] = []
        eff_z: list[C10.FormalAnchorIdentityRecord] = []
        err = None
    else:
        eff_l, eff_z, err = m10_role_research._extract_effective_prior_anchors(
            snap,
            mainline_id=mainline_id,
            scope_member_set=(
                scope_member_set
                if scope_member_set is not None
                else inferred_scope
            ),
            diags=eff_diags,
        )
    return snap, tuple(eff_l), tuple(eff_z), eff_diags, err


def project_m11_live_snapshot(
    reg_gate: FormalReadGateResult,
    scope_gate: FormalReadGateResult,
    *,
    trade_date: date,
) -> tuple[C11.PinnedLiveSnapshotReadResult | None, list[Diagnostic]]:
    """Project G01-G14 verified REGISTRY_LIVE_IDENTITY + LIVE_SCOPE into
    M11 PinnedLiveSnapshotReadResult (SS9.6.2, IF-03).

    LiveScopeEntryView carries no CMD timestamp fields; verified
    INITIALIZATION_BASELINE registry/scope records project normally
    without UB-13 degradation.
    """
    joined, jdiags = _build_joint_live_scope_views(reg_gate, scope_gate)
    if jdiags:
        return None, jdiags
    entries = tuple(
        C11.LiveScopeEntryView(
            mainline_id=e["mainline_id"],
            is_live_existing=e["is_live_existing"],
            scope_version=e["scope_version"],
            member_stock_ids=e["member_stock_ids"],
            scope_members_verified=e["scope_members_verified"],
        )
        for e in joined
    )
    combined_cov = tuple(reg_gate.coverage_items) + tuple(
        scope_gate.coverage_items
    )
    combined_diags = tuple(reg_gate.diagnostics) + tuple(
        scope_gate.diagnostics
    )
    status = ArtifactStatus(reg_gate.read_status)
    if ArtifactStatus(scope_gate.read_status) is ArtifactStatus.PARTIAL and (
        status is ArtifactStatus.COMPLETE
    ):
        status = ArtifactStatus.PARTIAL
    return (
        C11.PinnedLiveSnapshotReadResult(
            read_status=status,
            live_snapshot_version=reg_gate.snapshot_version,
            trade_date=trade_date,
            cutoff_at=reg_gate.raw_row["cutoff_at"],
            read_semantics=READ_SEMANTICS_PHASE1A,
            live_entries=entries if status in (
                ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL
            ) else (),
            diagnostics=combined_diags,
            coverage_items=combined_cov,
        ),
        [],
    )


def project_m11_role_snapshot(
    role_gate: FormalReadGateResult,
    *,
    trade_date: date,
) -> tuple[C11.PinnedRoleSnapshotReadResult | None, str | None]:
    """Project G01-G14 + UB-13 propagated PRIOR_ROLE_T_MINUS_1 or
    SAME_DAY_ROLE_AS_OF_T into M11 PinnedRoleSnapshotReadResult (IF-03)
    with per-slot leader_presence_state / zhongjun_presence_state (IF-04).

    Baseline records never enter active_formal_roles / revoked_formal_roles;
    their slots map to IDENTITY_UNKNOWN; UNKNOWN snapshots emit entries=().
    """
    row = role_gate.raw_row
    if row is None:
        return None, "role_gate raw_row missing"
    domain = role_gate.snapshot_domain
    eff_status = ArtifactStatus(role_gate.read_status)

    if eff_status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        return (
            C11.PinnedRoleSnapshotReadResult(
                read_status=eff_status,
                role_snapshot_version=role_gate.snapshot_version,
                trade_date=trade_date,
                cutoff_at=row["cutoff_at"],
                read_semantics=READ_SEMANTICS_PHASE1A,
                snapshot_as_of_basis=row["snapshot_as_of_basis"],
                contains_same_day_t_cmd_changes=False,
                same_day_role_cmd_change_refs=(),
                entries=(),
                diagnostics=role_gate.diagnostics,
                coverage_items=role_gate.coverage_items,
            ),
            None,
        )

    proj_records = (
        role_gate.projected_records
        if (role_gate.ub13_keys or role_gate.coverage_items
            or role_gate.projected_records)
        else tuple(row["records"] or ())
    )
    proj_hist = (
        role_gate.projected_historical_records
        if (role_gate.ub13_keys or role_gate.coverage_items
            or role_gate.projected_historical_records)
        else tuple(row["historical_records"] or ())
    )

    # Index latest-cycle slot coverage per (mainline_id, role_type)
    cov_by_mid: dict[str, dict[str, CoverageItem]] = {}
    for ci in role_gate.coverage_items:
        if len(ci.object_key.parts) >= 3:
            mid = str(ci.object_key.parts[0])
            cyc = str(ci.object_key.parts[1])
            rtype = str(ci.object_key.parts[2])
            slots = cov_by_mid.setdefault(mid, {})
            prev = slots.get(rtype)
            if prev is None or cyc >= str(prev.object_key.parts[1]):
                slots[rtype] = ci

    active_by_mid: dict[str, list[C11.FormalRoleRecordView]] = {}
    revoked_by_mid: dict[str, list[C11.FormalRoleRecordView]] = {}

    for rec in proj_records:
        if is_ub13_baseline_record(rec, domain=domain):
            continue
        mid = str(rec["mainline_id"])
        rtype = str(rec["role_type"])
        slot_ci = cov_by_mid.get(mid, {}).get(rtype)
        if slot_ci is not None and slot_ci.coverage_state == "UNKNOWN":
            continue
        eff_from = _parse_date(rec.get("valid_from") or rec.get("effective_from"))
        cmd_at = _parse_dt(
            rec.get("origin_cmd_applied_at") or rec.get("cmd_applied_at")
        )
        if eff_from is None or cmd_at is None:
            return None, f"M11 role active record missing date/time for {mid}"
        active_by_mid.setdefault(mid, []).append(
            C11.FormalRoleRecordView(
                role_record_id=str(rec["role_record_id"]),
                mainline_id=mid,
                stock_id=str(rec["stock_id"]),
                role_type=rtype,
                effective_from=eff_from,
                cmd_applied_at=cmd_at,
                is_cmd_effective=rec.get("is_cmd_effective"),
                revoked_or_replaced_trade_date=None,
                revoked_cmd_applied_at=None,
                record_source=str(rec["record_source"]),
            )
        )

    for rec in proj_hist:
        if is_ub13_baseline_record(rec, domain=domain):
            continue
        mid = str(rec["mainline_id"])
        rtype = str(rec["role_type"])
        slot_ci = cov_by_mid.get(mid, {}).get(rtype)
        if slot_ci is not None and slot_ci.coverage_state == "UNKNOWN":
            continue
        eff_from = _parse_date(rec.get("valid_from") or rec.get("effective_from"))
        cmd_at = _parse_dt(
            rec.get("origin_cmd_applied_at") or rec.get("cmd_applied_at")
        )
        rev_date = _parse_date(
            rec.get("revoked_or_replaced_trade_date") or rec.get("valid_to")
        )
        rev_at = _parse_dt(
            rec.get("revoked_cmd_applied_at")
            or rec.get("last_change_cmd_applied_at")
        )
        if eff_from is None or cmd_at is None or rev_date is None or rev_at is None:
            return None, f"M11 role revoked record missing date/time for {mid}"
        revoked_by_mid.setdefault(mid, []).append(
            C11.FormalRoleRecordView(
                role_record_id=str(rec["role_record_id"]),
                mainline_id=mid,
                stock_id=str(rec["stock_id"]),
                role_type=rtype,
                effective_from=eff_from,
                cmd_applied_at=cmd_at,
                is_cmd_effective=rec.get("is_cmd_effective"),
                revoked_or_replaced_trade_date=rev_date,
                revoked_cmd_applied_at=rev_at,
                record_source=str(rec["record_source"]),
            )
        )

    all_mids = sorted(
        set(active_by_mid) | set(revoked_by_mid) | set(cov_by_mid)
    )
    entries: list[C11.MainlineRoleSnapshotEntry] = []
    for mid in all_mids:
        act = tuple(sorted(
            active_by_mid.get(mid, ()),
            key=lambda r: (r.role_type, r.stock_id, r.role_record_id),
        ))
        rev = tuple(sorted(
            revoked_by_mid.get(mid, ()),
            key=lambda r: (
                r.revoked_or_replaced_trade_date or date.min,
                r.role_record_id,
            ),
        ))
        slots = cov_by_mid.get(mid, {})
        has_leader = any(r.role_type == "FORMAL_LEADER" for r in act)
        has_zhongjun = any(r.role_type == "FORMAL_ZHONGJUN" for r in act)
        l_ci = slots.get("FORMAL_LEADER")
        z_ci = slots.get("FORMAL_ZHONGJUN")
        l_state = (
            _slot_state_m11(l_ci.coverage_state)
            if l_ci is not None
            else (
                C11.FormalRolePresenceState.PRESENT
                if has_leader
                else C11.FormalRolePresenceState.LEGALLY_NO_ROLE
            )
        )
        z_state = (
            _slot_state_m11(z_ci.coverage_state)
            if z_ci is not None
            else (
                C11.FormalRolePresenceState.PRESENT
                if has_zhongjun
                else C11.FormalRolePresenceState.LEGALLY_NO_ROLE
            )
        )
        entries.append(
            C11.MainlineRoleSnapshotEntry(
                mainline_id=mid,
                role_presence_state=None,
                active_formal_roles=act,
                revoked_formal_roles=rev,
                leader_presence_state=l_state,
                zhongjun_presence_state=z_state,
            )
        )

    return (
        C11.PinnedRoleSnapshotReadResult(
            read_status=eff_status,
            role_snapshot_version=role_gate.snapshot_version,
            trade_date=trade_date,
            cutoff_at=row["cutoff_at"],
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=row["snapshot_as_of_basis"],
            contains_same_day_t_cmd_changes=row["contains_same_day_t_cmd_changes"],
            same_day_role_cmd_change_refs=tuple(
                row["same_day_role_cmd_change_refs"] or ()
            ),
            entries=tuple(entries),
            diagnostics=role_gate.diagnostics,
            coverage_items=role_gate.coverage_items,
        ),
        None,
    )


def project_m11_pool_snapshot(
    pool_gate: FormalReadGateResult,
    *,
    trade_date: date,
    domain_filter: C11.QualificationDomainType | None = None,
) -> tuple[C11.PinnedPoolSnapshotReadResult | None, str | None]:
    """Project G01-G14 + UB-13 propagated ACTIVE_POOL_T_MINUS_1 into
    M11 PinnedPoolSnapshotReadResult (IF-03) and
    ActivePoolQualificationRecordView (SS9.6.3).

    Baseline pool records never enter active_records; their four-tuple
    keys remain UNKNOWN (BASELINE_CMD_TIME_UNAVAILABLE) in coverage_items;
    UNKNOWN snapshots emit active_records=().
    """
    row = pool_gate.raw_row
    if row is None:
        return None, "pool_gate raw_row missing"
    eff_status = ArtifactStatus(pool_gate.read_status)
    if eff_status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        return (
            C11.PinnedPoolSnapshotReadResult(
                read_status=eff_status,
                pool_snapshot_version=pool_gate.snapshot_version,
                trade_date=trade_date,
                cutoff_at=row["cutoff_at"],
                read_semantics=READ_SEMANTICS_PHASE1A,
                snapshot_as_of_basis=row["snapshot_as_of_basis"],
                contains_same_day_t_cmd_changes=row[
                    "contains_same_day_t_cmd_changes"
                ],
                active_records=(),
                rolling_10d_observed_pool_size=None,
                diagnostics=pool_gate.diagnostics,
                coverage_items=pool_gate.coverage_items,
            ),
            None,
        )

    proj_records = (
        pool_gate.projected_records
        if (pool_gate.ub13_keys or pool_gate.coverage_items
            or pool_gate.projected_records)
        else tuple(row["records"] or ())
    )
    active_views: list[C11.ActivePoolQualificationRecordView] = []
    for rec in proj_records:
        if is_ub13_baseline_record(rec, domain="ACTIVE_POOL_T_MINUS_1"):
            continue
        stock_id, dtype, did, pid = _canonical_pool_key(
            rec["qualification_key"]
        )
        if domain_filter is not None and dtype != domain_filter.value:
            continue
        adm_date = _parse_date(
            rec.get("admitted_trade_date") or rec.get("entry_trade_date")
        )
        cmd_at = _parse_dt(
            rec.get("origin_cmd_applied_at") or rec.get("cmd_applied_at")
        )
        if adm_date is None or cmd_at is None:
            return None, "M11 pool record missing admitted_trade_date or cmd_applied_at"
        active_views.append(
            C11.ActivePoolQualificationRecordView(
                qualification_key=C11.QualificationKey(
                    stock_id=stock_id,
                    domain_type=C11.QualificationDomainType(dtype),
                    domain_id=did,
                    path_id=pid,
                ),
                admitted_trade_date=adm_date,
                cmd_applied_at=cmd_at,
                is_effective=rec.get("is_effective"),
                origin_attribution=str(rec["origin_attribution"]),
                record_source=str(rec["record_source"]),
            )
        )
    active_views.sort(
        key=lambda v: (
            v.qualification_key.stock_id,
            v.qualification_key.domain_type.value,
            v.qualification_key.domain_id,
            v.qualification_key.path_id,
        )
    )
    return (
        C11.PinnedPoolSnapshotReadResult(
            read_status=eff_status,
            pool_snapshot_version=pool_gate.snapshot_version,
            trade_date=trade_date,
            cutoff_at=row["cutoff_at"],
            read_semantics=READ_SEMANTICS_PHASE1A,
            snapshot_as_of_basis=row["snapshot_as_of_basis"],
            contains_same_day_t_cmd_changes=row[
                "contains_same_day_t_cmd_changes"
            ],
            active_records=tuple(active_views),
            rolling_10d_observed_pool_size=None,
            diagnostics=pool_gate.diagnostics,
            coverage_items=pool_gate.coverage_items,
        ),
        None,
    )


def project_m11_fade_snapshot(
    fade_gate: FormalReadGateResult,
    *,
    trade_date: date,
) -> tuple[C11.PinnedFormalFadeSnapshotReadResult | None, str | None]:
    """Project G01-G14 + UB-13 propagated FORMAL_FADE_CMD into
    M11 PinnedFormalFadeSnapshotReadResult (IF-03/IF-06) and
    MainlineFormalFadeRecordView (SS9.6.7).

    Deterministic PARTIAL / UB-13 rule (SS2.1 (b) & SS9.6.7):
    * UNKNOWN snapshot -> entries=().
    * PARTIAL/COMPLETE snapshot -> per mainline latest identity_cycle_id:
      - UNKNOWN (including UB-13 baseline fade/exit events) ->
        fade_state=FADE_STATUS_UNKNOWN, record_source="", flags/times=None
        (NEVER VERIFIED_ABSENT or LIVE_EXISTING).
      - Verified CMD FADE_CONFIRMATION_EVENT + LIVE_EXIT_EVENT ->
        EXITED_FORMAL_FADE.
      - VERIFIED_ABSENT -> LIVE_EXISTING (record_source="CMD_IDENTITY").
    """
    row = fade_gate.raw_row
    if row is None:
        return None, "fade_gate raw_row missing"
    eff_status = ArtifactStatus(fade_gate.read_status)
    if eff_status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
        return (
            C11.PinnedFormalFadeSnapshotReadResult(
                read_status=eff_status,
                formal_fade_snapshot_version=fade_gate.snapshot_version,
                trade_date=trade_date,
                cutoff_at=row["cutoff_at"],
                read_semantics=READ_SEMANTICS_PHASE1A,
                entries=(),
                diagnostics=fade_gate.diagnostics,
                coverage_items=fade_gate.coverage_items,
            ),
            None,
        )

    proj_records = (
        fade_gate.projected_records
        if (fade_gate.ub13_keys or fade_gate.coverage_items
            or fade_gate.projected_records)
        else tuple(row["records"] or ())
    )
    entries: list[C11.MainlineFormalFadeRecordView] = []

    if fade_gate.coverage_items:
        # Select latest identity_cycle_id per mainline_id from coverage_items
        latest_cov_by_mid: dict[str, tuple[str, CoverageItem]] = {}
        for ci in fade_gate.coverage_items:
            if len(ci.object_key.parts) >= 2:
                mid = str(ci.object_key.parts[0])
                cyc = str(ci.object_key.parts[1])
                prev = latest_cov_by_mid.get(mid)
                if prev is None or cyc >= prev[0]:
                    latest_cov_by_mid[mid] = (cyc, ci)

        recs_by_cycle: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for rec in proj_records:
            if is_ub13_baseline_record(rec, domain="FORMAL_FADE_CMD"):
                continue
            ck = (str(rec["mainline_id"]), str(rec["identity_cycle_id"]))
            recs_by_cycle.setdefault(ck, []).append(rec)

        for mid in sorted(latest_cov_by_mid):
            cyc, ci = latest_cov_by_mid[mid]
            if ci.coverage_state == "UNKNOWN":
                entries.append(
                    C11.MainlineFormalFadeRecordView(
                        mainline_id=mid,
                        fade_state=C11.FormalFadeRecordState.FADE_STATUS_UNKNOWN,
                        formal_fade_record_ref=None,
                        ap_r11b_confirmed=None,
                        live_exit_cmd_applied=None,
                        cmd_applied_at=None,
                        record_source="",
                    )
                )
                continue
            m_recs = recs_by_cycle.get((mid, cyc), [])
            exit_rec = next(
                (r for r in m_recs
                 if r.get("record_kind") == "LIVE_EXIT_EVENT"
                 or "live_exit_event_id" in r),
                None,
            )
            conf_rec = next(
                (r for r in m_recs
                 if r.get("record_kind") == "FADE_CONFIRMATION_EVENT"
                 or "fade_event_id" in r),
                None,
            )
            if exit_rec is not None and conf_rec is not None:
                cmd_at = _parse_dt(
                    exit_rec.get("origin_cmd_applied_at")
                    or exit_rec.get("cmd_applied_at")
                )
                entries.append(
                    C11.MainlineFormalFadeRecordView(
                        mainline_id=mid,
                        fade_state=C11.FormalFadeRecordState.EXITED_FORMAL_FADE,
                        formal_fade_record_ref=str(
                            exit_rec.get("live_exit_event_id")
                            or conf_rec.get("fade_event_id")
                            or "fade-ref"
                        ),
                        ap_r11b_confirmed=True,
                        live_exit_cmd_applied=True,
                        cmd_applied_at=cmd_at,
                        record_source=str(exit_rec["record_source"]),
                    )
                )
            else:
                # VERIFIED_ABSENT -> LIVE_EXISTING derived from companion
                # identity (SS9.6.7: record_source="CMD_IDENTITY")
                entries.append(
                    C11.MainlineFormalFadeRecordView(
                        mainline_id=mid,
                        fade_state=C11.FormalFadeRecordState.LIVE_EXISTING,
                        formal_fade_record_ref=None,
                        ap_r11b_confirmed=False,
                        live_exit_cmd_applied=False,
                        cmd_applied_at=None,
                        record_source="CMD_IDENTITY",
                    )
                )
    else:
        by_mid: dict[str, list[dict[str, Any]]] = {}
        for rec in proj_records:
            by_mid.setdefault(str(rec["mainline_id"]), []).append(rec)
        for mid, m_recs in sorted(by_mid.items()):
            exit_rec = next(
                (r for r in m_recs
                 if r.get("record_kind") == "LIVE_EXIT_EVENT"
                 or "live_exit_event_id" in r),
                None,
            )
            conf_rec = next(
                (r for r in m_recs
                 if r.get("record_kind") == "FADE_CONFIRMATION_EVENT"
                 or "fade_event_id" in r),
                None,
            )
            if exit_rec is not None and conf_rec is not None:
                cmd_at = _parse_dt(
                    exit_rec.get("origin_cmd_applied_at")
                    or exit_rec.get("cmd_applied_at")
                )
                entries.append(
                    C11.MainlineFormalFadeRecordView(
                        mainline_id=mid,
                        fade_state=C11.FormalFadeRecordState.EXITED_FORMAL_FADE,
                        formal_fade_record_ref=str(
                            exit_rec.get("live_exit_event_id")
                            or conf_rec.get("fade_event_id")
                            or "fade-ref"
                        ),
                        ap_r11b_confirmed=True,
                        live_exit_cmd_applied=True,
                        cmd_applied_at=cmd_at,
                        record_source=str(exit_rec["record_source"]),
                    )
                )
            else:
                ref_rec = conf_rec or m_recs[0]
                entries.append(
                    C11.MainlineFormalFadeRecordView(
                        mainline_id=mid,
                        fade_state=C11.FormalFadeRecordState.LIVE_EXISTING,
                        formal_fade_record_ref=None,
                        ap_r11b_confirmed=False,
                        live_exit_cmd_applied=False,
                        cmd_applied_at=None,
                        record_source=str(ref_rec["record_source"]),
                    )
                )

    return (
        C11.PinnedFormalFadeSnapshotReadResult(
            read_status=eff_status,
            formal_fade_snapshot_version=fade_gate.snapshot_version,
            trade_date=trade_date,
            cutoff_at=row["cutoff_at"],
            read_semantics=READ_SEMANTICS_PHASE1A,
            entries=tuple(entries),
            diagnostics=fade_gate.diagnostics,
            coverage_items=fade_gate.coverage_items,
        ),
        None,
    )


def _verify_m10_prior_role(
    role_gate: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
) -> ConsumerAdapterVerification:
    row = role_gate.raw_row
    mids: set[str] = {
        str(rec["mainline_id"]) for rec in (role_gate.projected_records or ())
    }
    for ci in role_gate.coverage_items:
        if len(ci.object_key.parts) >= 1:
            mids.add(str(ci.object_key.parts[0]))
    if not mids:
        for rec in (row["records"] or ()):
            mids.add(str(rec["mainline_id"]))
    if not mids:
        mids.add("ml-legal-empty")

    req_utc = cutoff_at.astimezone(timezone.utc)
    checked = 0
    for mid in sorted(mids):
        snap, eff_l, eff_z, eff_diags, err = project_m10_prior_role_snapshot(
            role_gate, mainline_id=mid, trade_date=trade_date,
        )
        if snap is None or err is not None:
            return ConsumerAdapterVerification(
                "M10", "PRIOR_ROLE_T_MINUS_1", "BLOCKED",
                f"M10 project_m10_prior_role_snapshot rejected: {err}",
                audit_ids=(role_gate.audit_id,) if role_gate.audit_id else (),
                diagnostics=tuple(eff_diags),
            )
        req = C10.PreCycleRoleFactsRequest(
            trade_date=trade_date,
            cutoff_at=cutoff_at,
            run_id=run_id,
            purpose="CMD_AC06_POST_COMMIT_READBACK",
            target_mainline_id=mid,
            live_snapshot_version="v-ac06-live-companion",
            role_snapshot_version=role_gate.snapshot_version,
        )
        diags: list[Diagnostic] = []
        err = m10_role_research._validate_prior_role_snapshot_boundary(
            snap, request=req, req_utc=req_utc, diags=diags
        )
        if err is not None:
            return ConsumerAdapterVerification(
                "M10", "PRIOR_ROLE_T_MINUS_1", "BLOCKED",
                f"M10 _validate_prior_role_snapshot_boundary rejected: {err}",
                audit_ids=(role_gate.audit_id,) if role_gate.audit_id else (),
                diagnostics=tuple(diags),
            )
        if snap.read_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL):
            assert snap.leader_anchor_state is not None
            assert snap.zhongjun_anchor_state is not None
            err = m10_role_research._verify_anchor_state_cardinality(
                leader_state=snap.leader_anchor_state,
                eff_leaders=eff_l,
                zhongjun_state=snap.zhongjun_anchor_state,
                eff_zhongjuns=eff_z,
                mainline_id=mid,
                diags=diags,
            )
            if err is not None:
                return ConsumerAdapterVerification(
                    "M10", "PRIOR_ROLE_T_MINUS_1", "BLOCKED",
                    f"M10 _verify_anchor_state_cardinality rejected: {err}",
                    audit_ids=(role_gate.audit_id,) if role_gate.audit_id else (),
                    diagnostics=tuple(diags),
                )
        checked += 1

    return ConsumerAdapterVerification(
        "M10", "PRIOR_ROLE_T_MINUS_1", "VERIFIED",
        f"M10 prior-role boundary + anchor extraction + cardinality verified "
        f"(mainlines={checked}, status={role_gate.read_status})",
        audit_ids=(role_gate.audit_id,) if role_gate.audit_id else (),
    )


def _verify_m11_live_scope(
    reg_gate: FormalReadGateResult,
    scope_gate: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
) -> ConsumerAdapterVerification:
    snap, jdiags = project_m11_live_snapshot(
        reg_gate, scope_gate, trade_date=trade_date
    )
    if snap is None or jdiags:
        return ConsumerAdapterVerification(
            "M11", reg_gate.snapshot_domain, "BLOCKED",
            f"M11 joint live/scope check failed: "
            f"{jdiags[0].code if jdiags else 'MISSING'}",
            diagnostics=tuple(jdiags),
        )
    entries = snap.live_entries
    target_mid = entries[0].mainline_id if entries else "ml-zero-live-check"
    req = C11.MainlinePoolAdmissionRequest(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose="CMD_AC06_POST_COMMIT_READBACK",
        target_mainline_id=target_mid,
        live_snapshot_version=reg_gate.snapshot_version,
        pool_snapshot_version="v-ac06-pool",
        role_snapshot_version="v-ac06-role",
        m09_e1_pinned_version_ref="m09-e1-ref",
        target_path_ids=("PATH_GENE",),
    )
    diag = m11_strong_stock._validate_live_snapshot(snap, req)
    ok = (
        diag is None if entries
        else (diag is not None and diag.code == "M11_ZERO_LIVE_DAY")
    )
    if not ok:
        return ConsumerAdapterVerification(
            "M11", reg_gate.snapshot_domain, "BLOCKED",
            f"M11 _validate_live_snapshot rejected: {diag.code}",
            audit_ids=tuple(a for a in (reg_gate.audit_id, scope_gate.audit_id)
                            if a),
            diagnostics=(diag,),
        )
    return ConsumerAdapterVerification(
        "M11", reg_gate.snapshot_domain, "VERIFIED",
        f"M11 _validate_live_snapshot PASS (entries={len(entries)})",
        audit_ids=tuple(a for a in (reg_gate.audit_id, scope_gate.audit_id)
                        if a),
    )


def _verify_m11_role(
    role_gate: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
) -> ConsumerAdapterVerification:
    domain = role_gate.snapshot_domain
    e1 = (domain == "PRIOR_ROLE_T_MINUS_1")
    snap, err = project_m11_role_snapshot(role_gate, trade_date=trade_date)
    if snap is None or err is not None:
        return ConsumerAdapterVerification(
            "M11", domain, "BLOCKED",
            f"M11 project_m11_role_snapshot rejected: {err}",
            audit_ids=(role_gate.audit_id,) if role_gate.audit_id else (),
        )
    all_mids = [e.mainline_id for e in snap.entries]
    req = C11.MainlinePoolAdmissionRequest(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose="CMD_AC06_POST_COMMIT_READBACK",
        target_mainline_id=all_mids[0] if all_mids else "ml-empty",
        live_snapshot_version="v-ac06-live",
        pool_snapshot_version="v-ac06-pool",
        role_snapshot_version=role_gate.snapshot_version,
        m09_e1_pinned_version_ref="m09-e1-ref",
        target_path_ids=("PATH_GENE",),
    )
    diag = m11_strong_stock._validate_role_snapshot(
        snap, expected_version=role_gate.snapshot_version,
        request=req, e1=e1,
    )
    ok = (
        diag is None
        or (
            snap.read_status is ArtifactStatus.UNKNOWN
            and diag.code == "M11_ROLE_SNAPSHOT_UNKNOWN"
        )
    )
    if not ok:
        return ConsumerAdapterVerification(
            "M11", domain, "BLOCKED",
            f"M11 _validate_role_snapshot(e1={e1}) rejected: "
            f"{diag.code}: {diag.message}",
            audit_ids=(role_gate.audit_id,) if role_gate.audit_id else (),
            diagnostics=(diag,),
        )
    return ConsumerAdapterVerification(
        "M11", domain, "VERIFIED",
        f"M11 _validate_role_snapshot(e1={e1}) PASS "
        f"(status={snap.read_status.value}, entries={len(snap.entries)}, "
        f"basis={snap.snapshot_as_of_basis})",
        audit_ids=(role_gate.audit_id,) if role_gate.audit_id else (),
    )


def _verify_m11_fade(
    fade_gate: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
) -> ConsumerAdapterVerification:
    snap, err = project_m11_fade_snapshot(fade_gate, trade_date=trade_date)
    if snap is None or err is not None:
        return ConsumerAdapterVerification(
            "M11", "FORMAL_FADE_CMD", "BLOCKED",
            f"M11 project_m11_fade_snapshot rejected: {err}",
            audit_ids=(fade_gate.audit_id,) if fade_gate.audit_id else (),
        )
    entries = snap.entries
    req = C11.MainlinePoolAdmissionRequest(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose="CMD_AC06_POST_COMMIT_READBACK",
        target_mainline_id=entries[0].mainline_id if entries else "ml-empty",
        live_snapshot_version="v-ac06-live",
        pool_snapshot_version="v-ac06-pool",
        role_snapshot_version="v-ac06-role",
        m09_e1_pinned_version_ref="m09-e1-ref",
        target_path_ids=("PATH_GENE",),
    )
    diag = m11_strong_stock._validate_fade_snapshot(
        snap, expected_version=fade_gate.snapshot_version, request=req
    )
    if diag is not None:
        return ConsumerAdapterVerification(
            "M11", "FORMAL_FADE_CMD", "BLOCKED",
            f"M11 _validate_fade_snapshot rejected: "
            f"{diag.code}: {diag.message}",
            audit_ids=(fade_gate.audit_id,) if fade_gate.audit_id else (),
            diagnostics=(diag,),
        )
    return ConsumerAdapterVerification(
        "M11", "FORMAL_FADE_CMD", "VERIFIED",
        f"M11 _validate_fade_snapshot PASS "
        f"(status={snap.read_status.value}, entries={len(entries)})",
        audit_ids=(fade_gate.audit_id,) if fade_gate.audit_id else (),
    )


def _verify_m11_pool(
    pool_gate: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
) -> ConsumerAdapterVerification:
    snap, err = project_m11_pool_snapshot(
        pool_gate, trade_date=trade_date, domain_filter=None
    )
    if snap is None or err is not None:
        return ConsumerAdapterVerification(
            "M11", "ACTIVE_POOL_T_MINUS_1", "BLOCKED",
            f"M11 project_m11_pool_snapshot rejected: {err}",
            audit_ids=(pool_gate.audit_id,) if pool_gate.audit_id else (),
        )
    req = C11.MainlinePoolAdmissionRequest(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose="CMD_AC06_POST_COMMIT_READBACK",
        target_mainline_id="ml-pool-check",
        live_snapshot_version="v-ac06-live",
        pool_snapshot_version=pool_gate.snapshot_version,
        role_snapshot_version="v-ac06-role",
        m09_e1_pinned_version_ref="m09-e1-ref",
        target_path_ids=("PATH_GENE",),
    )
    diag = m11_strong_stock._validate_pool_snapshot(
        snap, expected_version=pool_gate.snapshot_version,
        request=req, domain_filter=None,
    )
    ok = (
        diag is None
        or (
            snap.read_status is ArtifactStatus.UNKNOWN
            and diag.code == "M11_POOL_SNAPSHOT_UNKNOWN"
        )
    )
    if not ok:
        return ConsumerAdapterVerification(
            "M11", "ACTIVE_POOL_T_MINUS_1", "BLOCKED",
            f"M11 _validate_pool_snapshot rejected: "
            f"{diag.code}: {diag.message}",
            audit_ids=(pool_gate.audit_id,) if pool_gate.audit_id else (),
            diagnostics=(diag,),
        )
    return ConsumerAdapterVerification(
        "M11", "ACTIVE_POOL_T_MINUS_1", "VERIFIED",
        f"M11 _validate_pool_snapshot PASS "
        f"(status={snap.read_status.value}, active_records="
        f"{len(snap.active_records)})",
        audit_ids=(pool_gate.audit_id,) if pool_gate.audit_id else (),
    )


def _verify_m14_anchor(
    gate_res: FormalReadGateResult,
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    correlation_id: str,
) -> ConsumerAdapterVerification:
    domain = gate_res.snapshot_domain
    if gate_res.envelope is None:
        return ConsumerAdapterVerification(
            "M14", domain, "BLOCKED",
            f"M14 requires frozen M12 FormalHistorySnapshotEnvelope for {domain}",
        )
    if not PROJECTION_REGISTRY.verify(
            gate_res.projection_id, gate_res.issued_by_read_port_id):
        return ConsumerAdapterVerification(
            "M14", domain, "BLOCKED",
            "M14 projection_id not registered in trusted read-port registry",
        )
    req = C14.PostMarketAssemblyRequest(
        run_id=run_id,
        correlation_id=correlation_id,
        verified_caller_principal=None,
        declared_caller_id=M12_READER_PID,
        execution_mode=ExecutionMode.PRODUCTION_LOCAL,
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A,
        purpose="CMD_AC06_POST_COMMIT_READBACK",
        plan_id="DEFAULT_POST_MARKET_RECIPE",
        plan_version="v1",
        result_set_version=f"ac06-m14-{domain}-{gate_res.snapshot_version}",
        rs05_snapshot_versions=((SnapshotDomain(domain),
                                 gate_res.snapshot_version),),
    )
    if domain == "REGISTRY_LIVE_IDENTITY":
        proj = m14_assembly.project_live_anchor(
            gate_res.envelope, gate_res.snapshot_version, req
        )
        ok = (
            proj.version_and_date_binding_verified is True
            and proj.live_anchor_verdict in (
                C14.LiveAnchorVerdict.VERIFIED_HAS_LIVE,
                C14.LiveAnchorVerdict.VERIFIED_ZERO_LIVE,
            )
        )
        if not ok:
            return ConsumerAdapterVerification(
                "M14", domain, "BLOCKED",
                f"M14 project_live_anchor rejected: "
                f"{proj.live_anchor_verdict.value}",
                audit_ids=(gate_res.audit_id,) if gate_res.audit_id else (),
                diagnostics=tuple(proj.diagnostics),
            )
        return ConsumerAdapterVerification(
            "M14", domain, "VERIFIED",
            f"M14 project_live_anchor -> {proj.live_anchor_verdict.value} "
            f"(proj={gate_res.projection_id}, "
            f"live_ids={proj.verified_live_mainline_ids})",
            audit_ids=(gate_res.audit_id,) if gate_res.audit_id else (),
        )

    proj = m14_assembly.project_implicated_anchor(
        gate_res.envelope, SnapshotDomain(domain),
        gate_res.snapshot_version, req
    )
    ok = (
        proj.version_and_date_binding_verified is True
        and proj.anchor_verdict is C14.ImplicatedAnchorVerdict.ANCHOR_COMPLETE
    )
    if not ok:
        return ConsumerAdapterVerification(
            "M14", domain, "BLOCKED",
            f"M14 project_implicated_anchor rejected: "
            f"{proj.anchor_verdict.value}",
            audit_ids=(gate_res.audit_id,) if gate_res.audit_id else (),
            diagnostics=tuple(proj.diagnostics),
        )
    return ConsumerAdapterVerification(
        "M14", domain, "VERIFIED",
        f"M14 project_implicated_anchor({domain}) -> "
        f"{proj.anchor_verdict.value} (proj={gate_res.projection_id})",
        audit_ids=(gate_res.audit_id,) if gate_res.audit_id else (),
    )


def verify_domain_consumer_adapters(
    dbname: str,
    *,
    consumer_pid: str,
    env_kind: str,
    run_scope: str | None,
    primary_gate: FormalReadGateResult,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    correlation_id: str,
    calendar_port=None,
    companion_gates: dict[str, FormalReadGateResult] | None = None,
) -> tuple[tuple[ConsumerAdapterVerification, ...], tuple[str, ...]]:
    """Run ONLY the frozen consumer adapters applicable to
    ``primary_gate.snapshot_domain`` (SS6.3 / SS9.4-SS9.7 / AC-06).

    Never forces a command/domain through inapplicable adapters and
    never invents fixed-success adapters.
    """
    domain = primary_gate.snapshot_domain
    applicable = APPLICABLE_CONSUMERS_BY_DOMAIN.get(domain, ())
    if not applicable:
        return (), ()

    cal_port = calendar_port or build_m01_calendar_port()
    companions = dict(companion_gates or {})
    extra_audit_ids: list[str] = []

    def _ensure_companion(comp_domain: str) -> FormalReadGateResult | None:
        if comp_domain in companions:
            return companions[comp_domain]
        comp_ver = _find_companion_version(primary_gate.raw_row, comp_domain)
        if not comp_ver:
            return None
        comp_res = read_formal_snapshot_g01_g14(
            dbname,
            caller_pid=consumer_pid,
            env_kind=env_kind,
            snapshot_domain=comp_domain,
            snapshot_version=comp_ver,
            trade_date=trade_date,
            cutoff_at=cutoff_at,
            run_id=run_id,
            correlation_id=correlation_id,
            run_scope=run_scope,
            calendar_port=cal_port,
        )
        companions[comp_domain] = comp_res
        if comp_res.audit_id:
            extra_audit_ids.append(comp_res.audit_id)
        return comp_res

    results: list[ConsumerAdapterVerification] = []

    if domain in ("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"):
        if domain == "REGISTRY_LIVE_IDENTITY":
            reg_gate = primary_gate
            scope_gate = _ensure_companion("LIVE_SCOPE")
        else:
            scope_gate = primary_gate
            reg_gate = _ensure_companion("REGISTRY_LIVE_IDENTITY")

        if (reg_gate is None or scope_gate is None
                or reg_gate.read_status != "COMPLETE"
                or scope_gate.read_status != "COMPLETE"):
            fail_status = (
                "FAILED"
                if ((reg_gate and reg_gate.read_status == "FAILED")
                    or (scope_gate and scope_gate.read_status == "FAILED"))
                else "BLOCKED"
            )
            for consumer in ("M09", "M10", "M11"):
                results.append(ConsumerAdapterVerification(
                    consumer, domain, fail_status,
                    f"{consumer} companion REGISTRY_LIVE_IDENTITY/LIVE_SCOPE "
                    f"gate unavailable ({fail_status})",
                ))
        else:
            results.append(_verify_m09_live_scope(
                reg_gate, scope_gate, trade_date=trade_date,
                cutoff_at=cutoff_at, run_id=run_id, cal_port=cal_port,
            ))
            results.append(_verify_m10_live_scope(
                reg_gate, scope_gate, trade_date=trade_date,
                cutoff_at=cutoff_at, run_id=run_id, cal_port=cal_port,
            ))
            results.append(_verify_m11_live_scope(
                reg_gate, scope_gate, trade_date=trade_date,
                cutoff_at=cutoff_at, run_id=run_id,
            ))
        results.append(_verify_m14_anchor(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id, correlation_id=correlation_id,
        ))
    elif domain == "PRIOR_ROLE_T_MINUS_1":
        results.append(_verify_m10_prior_role(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id,
        ))
        results.append(_verify_m11_role(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id,
        ))
        results.append(_verify_m14_anchor(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id, correlation_id=correlation_id,
        ))
    elif domain == "SAME_DAY_ROLE_AS_OF_T":
        results.append(_verify_m11_role(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id,
        ))
    elif domain == "FORMAL_FADE_CMD":
        results.append(_verify_m11_fade(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id,
        ))
        results.append(_verify_m14_anchor(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id, correlation_id=correlation_id,
        ))
    elif domain == "ACTIVE_POOL_T_MINUS_1":
        results.append(_verify_m11_pool(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id,
        ))
        results.append(_verify_m14_anchor(
            primary_gate, trade_date=trade_date, cutoff_at=cutoff_at,
            run_id=run_id, correlation_id=correlation_id,
        ))

    return tuple(results), tuple(extra_audit_ids)


# ---------------------------------------------------------------------------
# AC-06 Post-Commit Readback Service (SS7.10 dual fractal)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PostCommitDomainOutcome:
    readback_id: str
    readback_kind: str  # SNAPSHOT_READBACK or LEDGER_ONLY_READBACK
    target_domain: str
    readback_status: str  # VERIFIED, BLOCKED, FAILED
    snapshot_refs: tuple[tuple[str, str], ...]
    verified_ledger_as_of: datetime
    verified_ledger_event_refs: tuple[str, ...]
    reduction_preview_digest: str | None
    record_digest: str
    audit_ids: tuple[str, ...]
    adapter_results: tuple[ConsumerAdapterVerification, ...]
    diagnostics: tuple[Diagnostic, ...]
    reused: bool


def _readback_id_for(binding_digest: str, result_set_ref: str,
                     target_domain: str) -> str:
    raw = f"{binding_digest}|{result_set_ref}|{target_domain}".encode("utf-8")
    return "pcr-s4-" + hashlib.sha256(raw).hexdigest()[:24]


def _persist_or_reuse_pcr(
    conn,
    *,
    binding_digest: str,
    readback_kind: str,
    target_domain: str,
    receipt_ref: str | None,
    publication_set_ref: str | None,
    production_result_set_ref: str | None,
    consumer_triple: dict[str, Any],
    snapshot_refs: tuple[tuple[str, str], ...],
    verified_ledger_as_of: datetime,
    verified_ledger_event_refs: tuple[str, ...],
    reduction_preview_digest: str | None,
    readback_status: str,
    diagnostics: tuple[Diagnostic, ...],
    verified_at: datetime,
) -> tuple[str, str, bool]:
    """Persist one ``PostCommitReadbackRecord`` per
    ``(env, result_set_ref, target_domain)`` on ``M12_CONSUMER_READER``'s
    own session.

    * Reuses an already-landed record when core semantics match.
    * Deterministically raises ``PostCommitReadbackConflictError`` when
      an existing record contradicts the new result (never overwrites,
      never inserts a second contradictory row).
    """
    result_set_ref = publication_set_ref or production_result_set_ref
    assert result_set_ref is not None
    # Enforce SS7.10 strict fractal invariants before persisting.
    if readback_kind == "SNAPSHOT_READBACK":
        if len(snapshot_refs) != 1 or snapshot_refs[0][0] != target_domain:
            raise ValueError(
                "SNAPSHOT_READBACK requires snapshot_refs of length 1 "
                f"matching {target_domain!r}, got {snapshot_refs!r}"
            )
        if reduction_preview_digest is not None:
            raise ValueError(
                "SNAPSHOT_READBACK requires reduction_preview_digest=None"
            )
    elif readback_kind == "LEDGER_ONLY_READBACK":
        if snapshot_refs != ():
            raise ValueError(
                "LEDGER_ONLY_READBACK requires snapshot_refs=()"
            )
        if readback_status == "VERIFIED":
            if not verified_ledger_event_refs:
                raise ValueError(
                    "LEDGER_ONLY_READBACK VERIFIED requires non-empty "
                    "verified_ledger_event_refs"
                )
            require_sha256_hex(
                reduction_preview_digest, "reduction_preview_digest"
            )
    else:
        raise ValueError(f"unsupported readback_kind {readback_kind!r}")

    with conn.cursor() as cur:
        if publication_set_ref is not None:
            cur.execute(
                "SELECT readback_id, readback_kind, target_domain, "
                "receipt_ref, publication_set_ref, "
                "production_result_set_ref, consumer_principal_id, "
                "snapshot_refs, verified_ledger_as_of, "
                "verified_ledger_event_refs, reduction_preview_digest, "
                "readback_status, record_digest "
                "FROM cmd_core.post_commit_readback_record "
                "WHERE environment_binding_digest = %s "
                "AND publication_set_ref = %s "
                "AND target_domain = %s",
                (binding_digest, publication_set_ref, target_domain),
            )
        else:
            cur.execute(
                "SELECT readback_id, readback_kind, target_domain, "
                "receipt_ref, publication_set_ref, "
                "production_result_set_ref, consumer_principal_id, "
                "snapshot_refs, verified_ledger_as_of, "
                "verified_ledger_event_refs, reduction_preview_digest, "
                "readback_status, record_digest "
                "FROM cmd_core.post_commit_readback_record "
                "WHERE environment_binding_digest = %s "
                "AND production_result_set_ref = %s "
                "AND target_domain = %s",
                (binding_digest, production_result_set_ref, target_domain),
            )
        existing = cur.fetchone()
        if existing is not None:
            ex_refs = tuple(tuple(x) for x in (existing[7] or ()))
            ex_ev = tuple(existing[9] or ())
            consistent = (
                existing[1] == readback_kind
                and existing[2] == target_domain
                and existing[3] == receipt_ref
                and existing[4] == publication_set_ref
                and existing[5] == production_result_set_ref
                and existing[6] == consumer_triple["principal_id"]
                and ex_refs == snapshot_refs
                and existing[8] == verified_ledger_as_of
                and ex_ev == verified_ledger_event_refs
                and existing[10] == reduction_preview_digest
                and existing[11] == readback_status
            )
            if not consistent:
                raise PostCommitReadbackConflictError(
                    f"contradictory post-commit readback for "
                    f"({result_set_ref}, {target_domain}): existing "
                    f"status={existing[11]!r} kind={existing[1]!r} "
                    f"preview={existing[10]!r} vs new "
                    f"status={readback_status!r} kind={readback_kind!r} "
                    f"preview={reduction_preview_digest!r}"
                )
            return existing[0], existing[12], True

        readback_id = _readback_id_for(
            binding_digest, result_set_ref, target_domain
        )
        diag_json = [_diag_to_json(d) for d in diagnostics]
        record_fields = {
            "consumer_principal_id": consumer_triple["principal_id"],
            "consumer_principal_kind": consumer_triple["principal_kind"],
            "consumer_verified_identity_ref":
                consumer_triple["verified_identity_ref"],
            "diagnostics": diag_json,
            "environment_binding": binding_digest,
            "production_result_set_ref": production_result_set_ref,
            "publication_set_ref": publication_set_ref,
            "readback_id": readback_id,
            "readback_kind": readback_kind,
            "readback_status": readback_status,
            "receipt_ref": receipt_ref,
            "reduction_preview_digest": reduction_preview_digest,
            "snapshot_refs": [list(r) for r in snapshot_refs],
            "target_domain": target_domain,
            "verified_at": verified_at,
            "verified_ledger_as_of": verified_ledger_as_of,
            "verified_ledger_event_refs": list(verified_ledger_event_refs),
        }
        record_digest = compute_post_commit_readback_digest(record_fields)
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
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                readback_id,
                binding_digest,
                readback_kind,
                target_domain,
                receipt_ref,
                publication_set_ref,
                production_result_set_ref,
                consumer_triple["principal_id"],
                consumer_triple["principal_kind"],
                consumer_triple["verified_identity_ref"],
                Json([list(r) for r in snapshot_refs]),
                verified_ledger_as_of,
                Json(list(verified_ledger_event_refs)),
                reduction_preview_digest,
                readback_status,
                Json(diag_json),
                verified_at,
                record_digest,
            ),
        )
    conn.commit()
    return readback_id, record_digest, False


def verify_command_post_commit_readback(
    dbname: str,
    *,
    consumer_pid: str,
    env_kind: str,
    receipt_id: str,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    correlation_id: str,
    run_scope: str | None = None,
    calendar_port=None,
    expected_reduction_preview_digest: str | None = None,
    verified_at: datetime | None = None,
) -> tuple[PostCommitDomainOutcome, ...]:
    """AC-06 / SS7.10 command-path post-commit readback over the isolated
    CMD database.

    Authenticates ``consumer_pid`` strictly from its own PG login
    session as ``M12_CONSUMER_READER`` (zero payload trust, zero
    ``CMD_EXECUTOR`` write rights), reads persisted
    ``AppliedCommandReceipt``, ``PublicationSetLedger`` and
    ``CommandLedger``, and executes either:
      * Per-domain ``SNAPSHOT_READBACK`` (G01-G14 + applicable real
        consumer adapters + G14 ``AuditAccessRecord``), OR
      * Watermark-bound ``LEDGER_ONLY_READBACK`` (``snapshot_refs == ()``,
        full ledger reduction at ``cmd_applied_at``, projection check
        iff ``verified_ledger_as_of == t_latest_committed``, late
        readback disclosure
        ``PROJECTION_CHECK_SKIPPED_SUPERSEDED_BY_NEWER_LEDGER_WATERMARK``,
        + G14 ``AuditAccessRecord``).
    """
    if not _is_aware(cutoff_at):
        raise ValueError("cutoff_at must be a timezone-aware datetime")
    if consumer_pid not in KIND_OF_PID:
        raise PostCommitReadbackAuthError(
            f"unknown consumer principal {consumer_pid!r}"
        )
    if KIND_OF_PID[consumer_pid] != "M12_CONSUMER_READER":
        raise PostCommitReadbackAuthError(
            f"post-commit readback requires M12_CONSUMER_READER, got "
            f"{KIND_OF_PID[consumer_pid]!r} ({consumer_pid!r})"
        )

    verified_at = verified_at or _now()
    cal_port = calendar_port or build_m01_calendar_port()

    conn = identity.role_connection(dbname, consumer_pid)
    try:
        binding = derive_session_binding(conn, env_kind, run_scope)
        env = binding.binding_digest

        # Measure caller registration before reading any business rows.
        with conn.cursor() as cur:
            cur.execute("SELECT session_user")
            session_role = cur.fetchone()[0]
            cur.execute(
                "SELECT principal_id, principal_kind, "
                "identity_registration_id "
                "FROM cmd_core.trusted_identity_registration "
                "WHERE db_role_name = %s "
                "AND environment_binding_digest = %s LIMIT 1",
                (session_role, env),
            )
            reg = cur.fetchone()
            if reg is None:
                raise PostCommitReadbackAuthError(
                    f"session {session_role!r} not registered in environment"
                )
            cur.execute(
                "SELECT cmd_sec.verify_current_principal("
                "%s, %s, %s, %s, ARRAY['M12_CONSUMER_READER'])",
                (env, reg[0], reg[1], reg[2]),
            )
            if not bool(cur.fetchone()[0]):
                raise PostCommitReadbackAuthError(
                    f"principal {reg[0]!r} failed active M12_CONSUMER_READER "
                    "verification"
                )
            consumer_triple = {
                "principal_id": reg[0],
                "principal_kind": reg[1],
                "verified_identity_ref": reg[2],
            }

            cur.execute(
                "SELECT receipt_id, command_id, cmd_applied_at, "
                "publication_set_ref, after_snapshot_refs "
                "FROM cmd_core.applied_command_receipt "
                "WHERE environment_binding_digest = %s "
                "AND receipt_id = %s",
                (env, receipt_id),
            )
            rec_row = cur.fetchone()
            if rec_row is None:
                raise ValueError(
                    f"applied_command_receipt {receipt_id!r} not found in env"
                )
            _, command_id, cmd_applied_at, pub_set_ref, after_refs_raw = rec_row

            cur.execute(
                "SELECT publication_set_id, produced_snapshot_refs, "
                "ledger_event_refs, cmd_applied_at "
                "FROM cmd_core.publication_set_ledger "
                "WHERE environment_binding_digest = %s "
                "AND publication_set_id = %s",
                (env, pub_set_ref),
            )
            ps_row = cur.fetchone()
            if ps_row is None:
                raise ValueError(
                    f"publication_set_ledger {pub_set_ref!r} not found"
                )
            pub_snap_refs = tuple(
                (str(x[0]), str(x[1])) if isinstance(x, (list, tuple))
                else (str(x["domain"]), str(x["snapshot_version"]))
                for x in (ps_row[1] or ())
            )
            pub_event_refs = tuple(sorted(str(x) for x in (ps_row[2] or ())))

            cur.execute(
                "SELECT command_kind, target_domain "
                "FROM cmd_core.command_ledger "
                "WHERE environment_binding_digest = %s "
                "AND command_id = %s",
                (env, command_id),
            )
            cl_row = cur.fetchone()
            if cl_row is None:
                raise ValueError(
                    f"command_ledger {command_id!r} not found"
                )
            _command_kind, cmd_target_domain = cl_row

        # -------------------------------------------------------------------
        # Fractal 1: SNAPSHOT_READBACK (per produced domain)
        # -------------------------------------------------------------------
        if pub_snap_refs:
            # First run G01-G14 gate for every produced domain so joint
            # REGISTRY_LIVE_IDENTITY + LIVE_SCOPE companions are ready.
            gate_by_domain: dict[str, FormalReadGateResult] = {}
            for dom, ver in pub_snap_refs:
                triple_check, dom_ok, _ = measure_m12_consumer_session(
                    conn, env, dom
                )
                if triple_check is None or not dom_ok:
                    raise PostCommitReadbackAuthError(
                        f"M12_CONSUMER_READER lacks domain allocation for "
                        f"{dom!r}"
                    )
                gate_by_domain[dom] = read_formal_snapshot_g01_g14(
                    dbname,
                    caller_pid=consumer_pid,
                    env_kind=env_kind,
                    snapshot_domain=dom,
                    snapshot_version=ver,
                    trade_date=trade_date,
                    cutoff_at=cutoff_at,
                    run_id=run_id,
                    correlation_id=correlation_id,
                    run_scope=run_scope,
                    calendar_port=cal_port,
                )

            outcomes: list[PostCommitDomainOutcome] = []
            for dom, ver in pub_snap_refs:
                gate = gate_by_domain[dom]
                diags = list(gate.diagnostics)
                audit_ids = [gate.audit_id] if gate.audit_id else []
                adapters: tuple[ConsumerAdapterVerification, ...] = ()

                if gate.read_status == "FAILED":
                    rb_status = "FAILED"
                    wm = cmd_applied_at
                elif gate.read_status == "BLOCKED":
                    rb_status = "BLOCKED"
                    wm = (gate.raw_row["ledger_as_of"]
                          if gate.raw_row else cmd_applied_at)
                else:
                    wm = gate.raw_row["ledger_as_of"]
                    adapters, extra_aids = verify_domain_consumer_adapters(
                        dbname,
                        consumer_pid=consumer_pid,
                        env_kind=env_kind,
                        run_scope=run_scope,
                        primary_gate=gate,
                        trade_date=trade_date,
                        cutoff_at=cutoff_at,
                        run_id=run_id,
                        correlation_id=correlation_id,
                        calendar_port=cal_port,
                        companion_gates=gate_by_domain,
                    )
                    audit_ids.extend(extra_aids)
                    for ar in adapters:
                        diags.extend(ar.diagnostics)
                    if any(a.status == "FAILED" for a in adapters):
                        rb_status = "FAILED"
                    elif any(a.status == "BLOCKED" for a in adapters):
                        rb_status = "BLOCKED"
                    else:
                        rb_status = "VERIFIED"

                v_at = max(verified_at, wm)
                rb_id, rec_digest, reused = _persist_or_reuse_pcr(
                    conn,
                    binding_digest=env,
                    readback_kind="SNAPSHOT_READBACK",
                    target_domain=dom,
                    receipt_ref=receipt_id,
                    publication_set_ref=pub_set_ref,
                    production_result_set_ref=None,
                    consumer_triple=consumer_triple,
                    snapshot_refs=((dom, ver),),
                    verified_ledger_as_of=wm,
                    verified_ledger_event_refs=pub_event_refs,
                    reduction_preview_digest=None,
                    readback_status=rb_status,
                    diagnostics=tuple(diags),
                    verified_at=v_at,
                )
                outcomes.append(PostCommitDomainOutcome(
                    readback_id=rb_id,
                    readback_kind="SNAPSHOT_READBACK",
                    target_domain=dom,
                    readback_status=rb_status,
                    snapshot_refs=((dom, ver),),
                    verified_ledger_as_of=wm,
                    verified_ledger_event_refs=pub_event_refs,
                    reduction_preview_digest=None,
                    record_digest=rec_digest,
                    audit_ids=tuple(audit_ids),
                    adapter_results=adapters,
                    diagnostics=tuple(diags),
                    reused=reused,
                ))
            return tuple(outcomes)

        # -------------------------------------------------------------------
        # Fractal 2: LEDGER_ONLY_READBACK (snapshot_refs == ())
        # -------------------------------------------------------------------
        triple_check, dom_ok, _ = measure_m12_consumer_session(
            conn, env, cmd_target_domain
        )
        if triple_check is None or not dom_ok:
            raise PostCommitReadbackAuthError(
                f"M12_CONSUMER_READER lacks domain allocation for "
                f"{cmd_target_domain!r}"
            )

        watermark = cmd_applied_at
        diags_lo: list[Diagnostic] = []
        rb_status = "VERIFIED"

        # Verify persisted command events in domain_event_ledger
        with conn.cursor() as cur:
            cur.execute(
                "SELECT domain_event_id FROM cmd_core.domain_event_ledger "
                "WHERE environment_binding_digest = %s "
                "AND command_id = %s "
                "AND snapshot_domain = %s "
                "AND cmd_applied_at <= %s "
                "ORDER BY domain_event_id ASC",
                (env, command_id, cmd_target_domain, watermark),
            )
            cmd_event_ids = tuple(r[0] for r in cur.fetchall())

        reduction = reduce_pool_ledger_as_of(
            conn,
            binding_digest=env,
            target_domain=cmd_target_domain,
            watermark=watermark,
        )
        preview_digest = reduction["reduction_preview_digest"]
        t_latest = reduction["t_latest_committed"]

        if not pub_event_refs or pub_event_refs != cmd_event_ids:
            rb_status = "BLOCKED"
            diags_lo.append(_diag(
                "LEDGER_EVENT_REFS_MISMATCH",
                f"PublicationSet ledger_event_refs {pub_event_refs} != "
                f"persisted command events {cmd_event_ids}",
                field="verified_ledger_event_refs",
            ))
        if (expected_reduction_preview_digest is not None
                and preview_digest != expected_reduction_preview_digest):
            rb_status = "BLOCKED"
            diags_lo.append(_diag(
                "REDUCTION_PREVIEW_DIGEST_MISMATCH",
                "recomputed reduction_preview_digest differs from expected",
                field="reduction_preview_digest",
            ))

        # ActivePoolSegmentProjection rule (SS7.10 / CMD-R16a / CMD-R16b):
        # check current projection ONLY when verified_ledger_as_of ==
        # t_latest_committed; late readback (< t_latest_committed) judges
        # strictly by watermark ledger reduction and discloses
        # PROJECTION_CHECK_SKIPPED_SUPERSEDED_BY_NEWER_LEDGER_WATERMARK.
        if t_latest is None or watermark > t_latest:
            rb_status = "BLOCKED"
            diags_lo.append(_diag(
                "LEDGER_WATERMARK_AHEAD_OF_COMMITTED",
                f"verified_ledger_as_of {watermark.isoformat()} exceeds "
                f"latest committed watermark {t_latest}",
                field="verified_ledger_as_of",
            ))
        elif watermark == t_latest:
            if cmd_target_domain == "ACTIVE_POOL_T_MINUS_1":
                actual_proj = read_active_pool_projection_pairs(
                    conn, binding_digest=env, target_domain=cmd_target_domain
                )
                if actual_proj != reduction["active_key_pairs"]:
                    rb_status = "BLOCKED"
                    diags_lo.append(_diag(
                        "PROJECTION_DIVERGENCE",
                        "ActivePoolSegmentProjection diverges from full "
                        "ledger reduction at current watermark",
                        field="active_pool_segment_projection",
                    ))
        else:
            diags_lo.append(_diag(
                PROJECTION_SKIP_CODE,
                f"projection check skipped because newer committed watermark "
                f"{t_latest.isoformat()} supersedes verified_ledger_as_of "
                f"{watermark.isoformat()}",
                field="verified_ledger_as_of",
                key=(t_latest.isoformat(),),
            ))

        # G14 fail-closed AuditAccessRecord on LEDGER_ONLY_READBACK
        lo_asset_key = (
            f"{cmd_target_domain}/ledger_as_of/{watermark.isoformat()}"
        )
        audit_ids_lo: list[str] = []
        try:
            aid_lo = write_g14_audit_access_record(
                conn,
                binding_digest=env,
                run_id=run_id,
                correlation_id=correlation_id,
                verified_caller_principal_id=consumer_triple["principal_id"],
                declared_caller_id=consumer_pid,
                target_asset_key=lo_asset_key,
                auth_decision=(
                    AuthorizationDecisionKind.ALLOWED
                    if rb_status == "VERIFIED"
                    else AuthorizationDecisionKind.DENIED
                ),
                deny_reason_code=(
                    None if rb_status == "VERIFIED"
                    else (diags_lo[0].code if diags_lo else "LEDGER_ONLY_BLOCKED")
                ),
            )
            audit_ids_lo.append(aid_lo)
        except Exception as exc:  # noqa: BLE001 -- G14 fail-closed
            try:
                conn.rollback()
            except Exception:  # noqa: BLE001
                pass
            rb_status = "FAILED"
            diags_lo.append(_diag(
                "G14_AUDIT_WRITE_FAILED",
                f"G14 AuditAccessRecord insert failed: "
                f"{type(exc).__name__}: {exc}",
                field="audit_access_record",
            ))

        v_at = max(verified_at, watermark)
        rb_id, rec_digest, reused = _persist_or_reuse_pcr(
            conn,
            binding_digest=env,
            readback_kind="LEDGER_ONLY_READBACK",
            target_domain=cmd_target_domain,
            receipt_ref=receipt_id,
            publication_set_ref=pub_set_ref,
            production_result_set_ref=None,
            consumer_triple=consumer_triple,
            snapshot_refs=(),
            verified_ledger_as_of=watermark,
            verified_ledger_event_refs=pub_event_refs,
            reduction_preview_digest=preview_digest,
            readback_status=rb_status,
            diagnostics=tuple(diags_lo),
            verified_at=v_at,
        )
        return (PostCommitDomainOutcome(
            readback_id=rb_id,
            readback_kind="LEDGER_ONLY_READBACK",
            target_domain=cmd_target_domain,
            readback_status=rb_status,
            snapshot_refs=(),
            verified_ledger_as_of=watermark,
            verified_ledger_event_refs=pub_event_refs,
            reduction_preview_digest=preview_digest,
            record_digest=rec_digest,
            audit_ids=tuple(audit_ids_lo),
            adapter_results=(),
            diagnostics=tuple(diags_lo),
            reused=reused,
        ),)
    finally:
        conn.close()


def verify_production_result_set_post_commit_readback(
    dbname: str,
    *,
    consumer_pid: str,
    env_kind: str,
    production_result_set_id: str,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    correlation_id: str,
    run_scope: str | None = None,
    calendar_port=None,
    verified_at: datetime | None = None,
) -> tuple[PostCommitDomainOutcome, ...]:
    """AC-06 / SS7.10 non-command production result-set post-commit
    readback (e.g., T-1 derived/initialized ``PRIOR_ROLE_T_MINUS_1`` or
    ``ACTIVE_POOL_T_MINUS_1`` snapshots via ``production_result_set_ref``,
    with ``receipt_ref=None`` and ``publication_set_ref=None``)."""
    if not _is_aware(cutoff_at):
        raise ValueError("cutoff_at must be a timezone-aware datetime")
    if (consumer_pid not in KIND_OF_PID
            or KIND_OF_PID[consumer_pid] != "M12_CONSUMER_READER"):
        raise PostCommitReadbackAuthError(
            f"post-commit readback requires M12_CONSUMER_READER, got "
            f"{consumer_pid!r}"
        )

    verified_at = verified_at or _now()
    cal_port = calendar_port or build_m01_calendar_port()

    conn = identity.role_connection(dbname, consumer_pid)
    try:
        binding = derive_session_binding(conn, env_kind, run_scope)
        env = binding.binding_digest

        with conn.cursor() as cur:
            cur.execute("SELECT session_user")
            session_role = cur.fetchone()[0]
            cur.execute(
                "SELECT principal_id, principal_kind, "
                "identity_registration_id "
                "FROM cmd_core.trusted_identity_registration "
                "WHERE db_role_name = %s "
                "AND environment_binding_digest = %s LIMIT 1",
                (session_role, env),
            )
            reg = cur.fetchone()
            if reg is None:
                raise PostCommitReadbackAuthError("session not registered")
            cur.execute(
                "SELECT cmd_sec.verify_current_principal("
                "%s, %s, %s, %s, ARRAY['M12_CONSUMER_READER'])",
                (env, reg[0], reg[1], reg[2]),
            )
            if not bool(cur.fetchone()[0]):
                raise PostCommitReadbackAuthError("principal verification failed")
            consumer_triple = {
                "principal_id": reg[0],
                "principal_kind": reg[1],
                "verified_identity_ref": reg[2],
            }

            cur.execute(
                "SELECT result_set_id, produced_snapshot_refs, ledger_as_of "
                "FROM cmd_core.snapshot_production_result_set_ledger "
                "WHERE environment_binding_digest = %s "
                "AND result_set_id = %s",
                (env, production_result_set_id),
            )
            rs_row = cur.fetchone()
            if rs_row is None:
                raise ValueError(
                    f"snapshot_production_result_set_ledger "
                    f"{production_result_set_id!r} not found"
                )
            prod_snap_refs = tuple(
                (str(x[0]), str(x[1])) if isinstance(x, (list, tuple))
                else (str(x["domain"]), str(x["snapshot_version"]))
                for x in (rs_row[1] or ())
            )
            rs_ledger_as_of = rs_row[2]

        if not prod_snap_refs:
            raise ValueError(
                f"production result set {production_result_set_id!r} has "
                "empty produced_snapshot_refs"
            )

        gate_by_domain: dict[str, FormalReadGateResult] = {}
        for dom, ver in prod_snap_refs:
            triple_check, dom_ok, _ = measure_m12_consumer_session(
                conn, env, dom
            )
            if triple_check is None or not dom_ok:
                raise PostCommitReadbackAuthError(
                    f"M12_CONSUMER_READER lacks domain allocation for {dom!r}"
                )
            gate_by_domain[dom] = read_formal_snapshot_g01_g14(
                dbname,
                caller_pid=consumer_pid,
                env_kind=env_kind,
                snapshot_domain=dom,
                snapshot_version=ver,
                trade_date=trade_date,
                cutoff_at=cutoff_at,
                run_id=run_id,
                correlation_id=correlation_id,
                run_scope=run_scope,
                calendar_port=cal_port,
            )

        outcomes: list[PostCommitDomainOutcome] = []
        for dom, ver in prod_snap_refs:
            gate = gate_by_domain[dom]
            diags = list(gate.diagnostics)
            audit_ids = [gate.audit_id] if gate.audit_id else []
            adapters: tuple[ConsumerAdapterVerification, ...] = ()

            if gate.read_status == "FAILED":
                rb_status = "FAILED"
                wm = rs_ledger_as_of
            elif gate.read_status == "BLOCKED":
                rb_status = "BLOCKED"
                wm = (gate.raw_row["ledger_as_of"]
                      if gate.raw_row else rs_ledger_as_of)
            else:
                wm = gate.raw_row["ledger_as_of"]
                adapters, extra_aids = verify_domain_consumer_adapters(
                    dbname,
                    consumer_pid=consumer_pid,
                    env_kind=env_kind,
                    run_scope=run_scope,
                    primary_gate=gate,
                    trade_date=trade_date,
                    cutoff_at=cutoff_at,
                    run_id=run_id,
                    correlation_id=correlation_id,
                    calendar_port=cal_port,
                    companion_gates=gate_by_domain,
                )
                audit_ids.extend(extra_aids)
                for ar in adapters:
                    diags.extend(ar.diagnostics)
                if any(a.status == "FAILED" for a in adapters):
                    rb_status = "FAILED"
                elif any(a.status == "BLOCKED" for a in adapters):
                    rb_status = "BLOCKED"
                else:
                    rb_status = "VERIFIED"

            v_at = max(verified_at, wm)
            rb_id, rec_digest, reused = _persist_or_reuse_pcr(
                conn,
                binding_digest=env,
                readback_kind="SNAPSHOT_READBACK",
                target_domain=dom,
                receipt_ref=None,
                publication_set_ref=None,
                production_result_set_ref=production_result_set_id,
                consumer_triple=consumer_triple,
                snapshot_refs=((dom, ver),),
                verified_ledger_as_of=wm,
                verified_ledger_event_refs=(),
                reduction_preview_digest=None,
                readback_status=rb_status,
                diagnostics=tuple(diags),
                verified_at=v_at,
            )
            outcomes.append(PostCommitDomainOutcome(
                readback_id=rb_id,
                readback_kind="SNAPSHOT_READBACK",
                target_domain=dom,
                readback_status=rb_status,
                snapshot_refs=((dom, ver),),
                verified_ledger_as_of=wm,
                verified_ledger_event_refs=(),
                reduction_preview_digest=None,
                record_digest=rec_digest,
                audit_ids=tuple(audit_ids),
                adapter_results=adapters,
                diagnostics=tuple(diags),
                reused=reused,
            ))
        return tuple(outcomes)
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Downstream consumption blocking gate (SS7.10: BLOCKED/FAILED readback
# blocks consumption of affected scope without touching committed history)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConsumptionGateVerdict:
    status: str  # ALLOWED or BLOCKED
    reason_code: str | None
    readback_id: str | None
    readback_status: str | None


def check_post_commit_consumption_gate(
    dbname: str,
    *,
    consumer_pid: str,
    env_kind: str,
    target_domain: str,
    publication_set_ref: str | None = None,
    production_result_set_ref: str | None = None,
    run_scope: str | None = None,
) -> ConsumptionGateVerdict:
    """Verify whether downstream consumption of ``(result_set, target_domain)``
    is permitted by its persisted ``PostCommitReadbackRecord`` (SS7.10).

    Only ``readback_status == 'VERIFIED'`` returns ``ALLOWED``; missing,
    ``BLOCKED``, or ``FAILED`` readback records fail closed as ``BLOCKED``.
    """
    if (publication_set_ref is None) == (production_result_set_ref is None):
        raise ValueError(
            "exactly one of publication_set_ref or production_result_set_ref "
            "must be provided"
        )
    conn = identity.role_connection(dbname, consumer_pid)
    try:
        binding = derive_session_binding(conn, env_kind, run_scope)
        env = binding.binding_digest
        with conn.cursor() as cur:
            if publication_set_ref is not None:
                cur.execute(
                    "SELECT readback_id, readback_status "
                    "FROM cmd_core.post_commit_readback_record "
                    "WHERE environment_binding_digest = %s "
                    "AND publication_set_ref = %s "
                    "AND target_domain = %s",
                    (env, publication_set_ref, target_domain),
                )
            else:
                cur.execute(
                    "SELECT readback_id, readback_status "
                    "FROM cmd_core.post_commit_readback_record "
                    "WHERE environment_binding_digest = %s "
                    "AND production_result_set_ref = %s "
                    "AND target_domain = %s",
                    (env, production_result_set_ref, target_domain),
                )
            rows = cur.fetchall()
    finally:
        conn.close()
    if not rows:
        return ConsumptionGateVerdict(
            "BLOCKED", "POST_COMMIT_READBACK_MISSING", None, None
        )
    if len(rows) > 1:
        return ConsumptionGateVerdict(
            "BLOCKED", "POST_COMMIT_READBACK_DUPLICATE_CONFLICT",
            rows[0][0], rows[0][1],
        )
    rb_id, rb_status = rows[0]
    if rb_status == "VERIFIED":
        return ConsumptionGateVerdict("ALLOWED", None, rb_id, rb_status)
    return ConsumptionGateVerdict(
        "BLOCKED", f"POST_COMMIT_READBACK_{rb_status}", rb_id, rb_status
    )
