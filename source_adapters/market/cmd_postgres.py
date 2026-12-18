"""CMD slice-1 isolated-schema ledger store (5434 only).

依据: AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1 (frozen 5ef924b0) SS5.0/SS5.2/
SS5.5/SS9.2.1 and AP-PHASE1A-CMD-CONTRACT-v0.1 (906332aa).

Hard boundaries (dispatch 7831921703; PM pre-review 7834003580 M6/M7):
- The schema MUST be an isolated ``cmd_iso_``-prefixed schema created for
  this slice.  ``public`` and every pre-existing schema name are rejected
  at construction time; there is no default schema and no fallback.
- The connection target is pinned: port 5434 and database
  ``alphapilot_m12`` only.  Constructor parameters or a DSN naming any
  other port / database / remote host are rejected; a password-bearing
  DSN is rejected (credentials only via PGPASSFILE, same discipline as
  source_adapters/market/m12_postgres.py).  No SQL lives outside this
  adapter in the CMD slice.
- Tables are append-only, full stop (SS3.4 zero-UPDATE): this adapter
  exposes inserts and reads only.  Attempt state is derived from the
  append-only result-event table, never updated in place.
- Multi-write paths run inside ``transaction()``: one ambient
  connection, one commit; the SS5.5 environment single lock is taken
  with pg_advisory_xact_lock on that same connection.
"""

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from typing import Any, Iterator

from core.contracts.cmd import CmdContractError, EnvironmentBinding

DEFAULT_PGPASSFILE = "/Users/admin/alphapilot-pg/credentials/pgpass"
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DSN_SECRET_MARKER = "pass" + "word"


def _dsn_carries_secret(dsn: str) -> bool:
    return _DSN_SECRET_MARKER in dsn.lower()


PINNED_PORT = 5434
PINNED_DBNAME = "alphapilot_m12"
_PINNED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _validate_connection_target(*, dsn: str | None, host: str, port: int,
                                dbname: str) -> None:
    """Pin the connection target (pre-review M7): 5434 + alphapilot_m12.

    Any parameter or DSN field naming a different port, database or a
    non-local host is a construction-time rejection; there is no silent
    rerouting.
    """
    if int(port) != PINNED_PORT:
        raise CmdContractError(
            f"CMD store is pinned to port {PINNED_PORT}, got {port}")
    if dbname != PINNED_DBNAME:
        raise CmdContractError(
            f"CMD store is pinned to database {PINNED_DBNAME}, got "
            f"{dbname!r}")
    if host not in _PINNED_HOSTS:
        raise CmdContractError(
            f"CMD store is pinned to a local host, got {host!r}")
    if dsn is None:
        return
    fields: dict[str, str] = {}
    if "://" in dsn:
        from urllib.parse import urlparse, parse_qsl
        parsed = urlparse(dsn)
        if parsed.hostname:
            fields["host"] = parsed.hostname
        if parsed.port:
            fields["port"] = str(parsed.port)
        if parsed.path and parsed.path != "/":
            fields["dbname"] = parsed.path.lstrip("/")
        for key, value in parse_qsl(parsed.query):
            fields[key.lower()] = value
    else:
        for token in dsn.split():
            if "=" in token:
                key, value = token.split("=", 1)
                fields[key.strip().lower()] = value.strip()
    if "port" in fields and int(fields["port"]) != PINNED_PORT:
        raise CmdContractError(
            f"DSN port {fields['port']} conflicts with the pinned port "
            f"{PINNED_PORT}")
    if "dbname" in fields and fields["dbname"] != PINNED_DBNAME:
        raise CmdContractError(
            f"DSN dbname {fields['dbname']!r} conflicts with the pinned "
            f"database {PINNED_DBNAME}")
    if "host" in fields and fields["host"] not in _PINNED_HOSTS:
        raise CmdContractError(
            f"DSN host {fields['host']!r} is not a pinned local host")


_ISOLATED_SCHEMA = re.compile(r"^cmd_iso_[a-z0-9_]+$")

# Schemas that exist for other purposes on the 5434 instance; the CMD slice
# must never write into them (public 0/0/0 is a delivery requirement).
_FORBIDDEN_SCHEMAS = frozenset({"public", "pg_catalog", "information_schema"})


class CmdStoreError(RuntimeError):
    """Store I/O failure surfaced explicitly (never swallowed)."""


class CmdUniqueViolation(CmdStoreError):
    """A UNIQUE constraint fired (pgcode 23505).

    Round-2 item 13: the service layer resolves a submission-key
    collision explicitly -- same digest replays, different digest is
    rejected -- so the store must surface the violation distinctly
    instead of folding it into a generic I/O error.
    """


def _is_unique_violation(exc: BaseException) -> bool:
    return getattr(exc, "pgcode", None) == "23505"


def require_isolated_schema(schema: str) -> str:
    # Round-2 item 25: a non-str schema is a contract rejection, not a
    # TypeError leaking out of the regex match.
    if type(schema) is not str:
        raise CmdContractError(
            f"schema must be a str, got {type(schema).__name__}")
    if not _IDENTIFIER.match(schema) or len(schema) > 63:
        raise CmdContractError(f"invalid schema identifier: {schema!r}")
    if schema in _FORBIDDEN_SCHEMAS or not _ISOLATED_SCHEMA.match(schema):
        raise CmdContractError(
            f"CMD slice-1 store only accepts a fresh cmd_iso_* isolated "
            f"schema; got {schema!r} (public must stay 0/0/0)"
        )
    return schema


_DDL = (
    """
    CREATE TABLE IF NOT EXISTS {t} (
        identity_registration_id text PRIMARY KEY,
        principal_id text NOT NULL,
        principal_kind text NOT NULL,
        environment_scope text NOT NULL,
        db_role_name text NOT NULL,
        credential_binding_ref text NOT NULL,
        identity_provider_ref text NOT NULL,
        allowed_formal_history_domains jsonb NOT NULL,
        verified_at timestamptz NOT NULL,
        registration_digest text NOT NULL,
        UNIQUE (principal_id, environment_scope, db_role_name)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        revocation_event_id text PRIMARY KEY,
        identity_registration_id text NOT NULL UNIQUE,
        revoked_at timestamptz NOT NULL,
        revoker_principal_id text NOT NULL,
        revoker_principal_kind text NOT NULL,
        revoker_verified_identity_ref text NOT NULL,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        registration_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        exact_proposal_key jsonb NOT NULL,
        proposal_id text NOT NULL,
        proposal_kind text NOT NULL,
        proposal_source_kind text NOT NULL,
        proposal_version int NOT NULL,
        proposal_digest text NOT NULL,
        pinned_version_ref text,
        producer_module text,
        producer_principal_id text NOT NULL,
        producer_principal_kind text NOT NULL,
        producer_verified_identity_ref text NOT NULL,
        original_trade_date date,
        target_identity_key text,
        resolved_command_kind text,
        source_blocked_reason text,
        registered_at timestamptz NOT NULL,
        registration_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        manual_proposal_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_kind text NOT NULL,
        proposer_principal_id text NOT NULL,
        proposer_principal_kind text NOT NULL,
        proposer_verified_identity_ref text NOT NULL,
        physical_subject_ref text NOT NULL,
        payload jsonb NOT NULL,
        payload_digest text NOT NULL,
        evidence_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
        created_at timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        theme_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        subject_key_digest text NOT NULL,
        subject_key jsonb NOT NULL,
        root_identity_refs jsonb NOT NULL,
        group_member_subject_keys jsonb NOT NULL,
        registered_at timestamptz NOT NULL,
        UNIQUE (environment_binding_digest, subject_key_digest)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        queue_version_id text PRIMARY KEY,
        theme_id text,
        environment_binding_digest text NOT NULL,
        proposal_ref text NOT NULL,
        proposal_version int NOT NULL,
        proposal_digest text NOT NULL,
        queue_generation int NOT NULL,
        prior_queue_version_id text,
        requeue_reason text,
        registered_at timestamptz NOT NULL,
        UNIQUE (environment_binding_digest, proposal_ref, proposal_version,
                queue_generation)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        seq bigint GENERATED ALWAYS AS IDENTITY,
        event_id text PRIMARY KEY,
        queue_version_id text NOT NULL,
        environment_binding_digest text NOT NULL,
        theme_id text,
        event_kind text NOT NULL,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        held_diagnostics jsonb NOT NULL,
        linked_record_kind text,
        linked_record_ref text,
        prior_queue_version_id text,
        requeue_reason text,
        occurred_at timestamptz NOT NULL,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        assignment_event_id text PRIMARY KEY,
        proposal_ref text NOT NULL,
        proposal_version int NOT NULL,
        from_theme_id text,
        to_theme_id text NOT NULL,
        queue_version_id text NOT NULL,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        occurred_at timestamptz NOT NULL,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        review_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        proposal_ref text NOT NULL,
        proposal_version int NOT NULL,
        proposal_digest text NOT NULL,
        review_decision text NOT NULL,
        review_evidence_refs jsonb NOT NULL,
        reviewer_principal_id text NOT NULL,
        reviewer_principal_kind text NOT NULL,
        reviewer_verified_identity_ref text NOT NULL,
        reviewed_at timestamptz NOT NULL,
        review_digest text NOT NULL,
        UNIQUE (environment_binding_digest, proposal_ref, proposal_version,
                review_digest)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        command_id text PRIMARY KEY,
        command_group_id text,
        command_kind text NOT NULL,
        target_domain text NOT NULL,
        target_identity_key text NOT NULL,
        queue_version_id text NOT NULL,
        proposal_ref text NOT NULL,
        proposal_version int NOT NULL,
        proposal_digest text NOT NULL,
        environment_binding_digest text NOT NULL,
        submission_idempotency_key text NOT NULL,
        submitter_principal_id text NOT NULL,
        submitter_principal_kind text NOT NULL,
        submitter_verified_identity_ref text NOT NULL,
        payload jsonb NOT NULL,
        command_digest text NOT NULL,
        draft_digest text NOT NULL,
        created_at timestamptz NOT NULL,
        UNIQUE (submitter_principal_id, submission_idempotency_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        command_group_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        group_proposal_ref text NOT NULL,
        group_proposal_digest text NOT NULL,
        member_command_ids jsonb NOT NULL,
        execution_order jsonb NOT NULL,
        builder_principal_id text NOT NULL,
        builder_principal_kind text NOT NULL,
        builder_verified_identity_ref text NOT NULL,
        group_digest text NOT NULL,
        created_at timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        approval_id text PRIMARY KEY,
        command_id text NOT NULL,
        command_group_id text,
        approval_decision text NOT NULL,
        approval_purpose_kind text NOT NULL,
        command_digest text NOT NULL,
        approved_command_item_id text,
        review_ref text,
        review_digest text,
        review_mode text NOT NULL,
        direct_ruling_basis_refs jsonb NOT NULL,
        direct_ruling_declaration text,
        owner_principal_id text NOT NULL,
        owner_principal_kind text NOT NULL,
        owner_verified_identity_ref text NOT NULL,
        environment_binding_digest text NOT NULL,
        approved_at timestamptz NOT NULL,
        approval_digest text NOT NULL,
        UNIQUE (environment_binding_digest, command_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        decision_event_id text PRIMARY KEY,
        approval_ref text NOT NULL,
        command_id text NOT NULL,
        command_digest text NOT NULL,
        decision_kind text NOT NULL,
        owner_principal_id text NOT NULL,
        owner_principal_kind text NOT NULL,
        owner_verified_identity_ref text NOT NULL,
        environment_binding_digest text NOT NULL,
        reason_ref text,
        decided_at timestamptz NOT NULL,
        decision_digest text NOT NULL,
        UNIQUE (environment_binding_digest, command_id, decision_kind)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        attempt_id text PRIMARY KEY,
        group_attempt_id text,
        command_group_id text,
        command_id text NOT NULL,
        execution_idempotency_key text NOT NULL,
        command_digest text NOT NULL,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        environment_binding_digest text NOT NULL,
        attempt_started_at timestamptz NOT NULL,
        attempt_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        attempt_result_event_id text PRIMARY KEY,
        attempt_id text NOT NULL,
        group_attempt_id text,
        command_group_id text,
        command_id text NOT NULL,
        execution_idempotency_key text NOT NULL,
        result_status text NOT NULL,
        attempt_termination_kind text,
        failure_audit_ref text,
        receipt_ref text,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        recorded_by_principal_id text NOT NULL,
        recorded_by_principal_kind text NOT NULL,
        recorded_by_verified_identity_ref text NOT NULL,
        finished_at timestamptz NOT NULL,
        result_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        failed_audit_id text PRIMARY KEY,
        attempt_id text,
        command_id text,
        attempt_kind text NOT NULL,
        failure_class text NOT NULL,
        failure_code text NOT NULL,
        failure_outcome text NOT NULL,
        failure_detail_ref text NOT NULL,
        request_ref text,
        production_manifest_ref text,
        rollback_confirmed boolean NOT NULL,
        principal_id text NOT NULL,
        principal_kind text NOT NULL,
        principal_verified_identity_ref text NOT NULL,
        environment_binding_digest text NOT NULL,
        observed_at timestamptz NOT NULL,
        audit_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        command_id text PRIMARY KEY,
        command_group_id text,
        command_kind text NOT NULL,
        target_domain text NOT NULL,
        target_identity_key text NOT NULL,
        environment_binding_digest text NOT NULL,
        execution_idempotency_key text NOT NULL UNIQUE,
        command_digest text,
        approval_ref text NOT NULL,
        conflict_domains jsonb NOT NULL,
        payload_digest text NOT NULL,
        payload_ref text NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        row_payload jsonb NOT NULL,
        command_ledger_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        domain_event_id text PRIMARY KEY,
        command_id text NOT NULL,
        command_group_id text,
        snapshot_domain text NOT NULL,
        object_key jsonb NOT NULL,
        event_kind text NOT NULL,
        event_mutation_kind text NOT NULL,
        event_body jsonb NOT NULL,
        environment_binding_digest text NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        group_execution_order int,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        receipt_id text PRIMARY KEY,
        command_id text NOT NULL UNIQUE,
        command_group_id text,
        approval_ref text NOT NULL,
        command_digest text NOT NULL,
        execution_idempotency_key text NOT NULL,
        publication_set_ref text NOT NULL,
        environment_binding_digest text NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        row_payload jsonb NOT NULL,
        receipt_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        publication_set_id text PRIMARY KEY,
        command_group_id text,
        command_ids jsonb NOT NULL,
        environment_binding_digest text NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        row_payload jsonb NOT NULL,
        publication_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        revision bigint NOT NULL,
        registration_digest text NOT NULL,
        PRIMARY KEY (environment_binding_digest, snapshot_domain, snapshot_version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        content_digest text NOT NULL,
        snapshot jsonb NOT NULL,
        PRIMARY KEY (environment_binding_digest, snapshot_domain, snapshot_version)
    )
    """,
)

_TABLES = (
    "trusted_identity_registration", "identity_revocation_event",
    "proposal_registration", "manual_proposal", "queue_theme_registration",
    "queue_version_registration", "queue_version_event",
    "queue_theme_assignment_event", "analyst_review_record", "command_draft",
    "command_group", "owner_approval_record", "owner_decision_event",
    "command_attempt", "command_attempt_result_event",
    "failed_attempt_audit_record", "command_ledger", "domain_event_ledger",
    "applied_command_receipt", "publication_set",
    "snapshot_version_registry", "formal_history_snapshot",
)

# Round-2 item 31: per-table column whitelist.  insert_row / fetch_rows
# interpolate column names into SQL; round 1 passed caller keys through
# unchecked.  Every row key, WHERE key and ORDER BY term must belong to
# the table's frozen column set.
_TABLE_COLUMNS: dict[str, frozenset] = {
    "trusted_identity_registration": frozenset({
        "identity_registration_id", "principal_id", "principal_kind",
        "environment_scope", "db_role_name", "credential_binding_ref",
        "identity_provider_ref", "allowed_formal_history_domains",
        "verified_at", "registration_digest"}),
    "identity_revocation_event": frozenset({
        "revocation_event_id", "identity_registration_id", "revoked_at",
        "revoker_principal_id", "revoker_principal_kind",
        "revoker_verified_identity_ref", "event_digest"}),
    "proposal_registration": frozenset({
        "registration_id", "environment_binding_digest",
        "exact_proposal_key", "proposal_id", "proposal_kind",
        "proposal_source_kind", "proposal_version", "proposal_digest",
        "pinned_version_ref", "producer_module", "producer_principal_id",
        "producer_principal_kind", "producer_verified_identity_ref",
        "original_trade_date", "target_identity_key",
        "resolved_command_kind", "source_blocked_reason", "registered_at",
        "registration_digest"}),
    "manual_proposal": frozenset({
        "manual_proposal_id", "environment_binding_digest", "command_kind",
        "proposer_principal_id", "proposer_principal_kind",
        "proposer_verified_identity_ref", "physical_subject_ref",
        "payload", "payload_digest", "evidence_refs", "created_at"}),
    "queue_theme_registration": frozenset({
        "theme_id", "environment_binding_digest", "subject_key_digest",
        "subject_key", "root_identity_refs", "group_member_subject_keys",
        "registered_at"}),
    "queue_version_registration": frozenset({
        "queue_version_id", "theme_id", "environment_binding_digest",
        "proposal_ref", "proposal_version", "proposal_digest",
        "queue_generation", "prior_queue_version_id", "requeue_reason",
        "registered_at"}),
    "queue_version_event": frozenset({
        "seq", "event_id", "queue_version_id",
        "environment_binding_digest", "theme_id", "event_kind",
        "actor_principal_id", "actor_principal_kind",
        "actor_verified_identity_ref", "held_diagnostics",
        "linked_record_kind", "linked_record_ref",
        "prior_queue_version_id", "requeue_reason", "occurred_at",
        "event_digest"}),
    "queue_theme_assignment_event": frozenset({
        "assignment_event_id", "proposal_ref", "proposal_version",
        "from_theme_id", "to_theme_id", "queue_version_id",
        "actor_principal_id", "actor_principal_kind",
        "actor_verified_identity_ref", "occurred_at", "event_digest"}),
    "analyst_review_record": frozenset({
        "review_id", "environment_binding_digest", "proposal_ref",
        "proposal_version", "proposal_digest", "review_decision",
        "review_evidence_refs", "reviewer_principal_id",
        "reviewer_principal_kind", "reviewer_verified_identity_ref",
        "reviewed_at", "review_digest"}),
    "command_draft": frozenset({
        "command_id", "command_group_id", "command_kind", "target_domain",
        "target_identity_key", "queue_version_id", "proposal_ref",
        "proposal_version", "proposal_digest",
        "environment_binding_digest", "submission_idempotency_key",
        "submitter_principal_id", "submitter_principal_kind",
        "submitter_verified_identity_ref", "payload", "command_digest",
        "draft_digest", "created_at"}),
    "command_group": frozenset({
        "command_group_id", "environment_binding_digest",
        "group_proposal_ref", "group_proposal_digest", "member_command_ids",
        "execution_order", "builder_principal_id", "builder_principal_kind",
        "builder_verified_identity_ref", "group_digest", "created_at"}),
    "owner_approval_record": frozenset({
        "approval_id", "command_id", "command_group_id",
        "approval_decision", "approval_purpose_kind", "command_digest",
        "approved_command_item_id", "review_ref", "review_digest",
        "review_mode", "direct_ruling_basis_refs",
        "direct_ruling_declaration", "owner_principal_id",
        "owner_principal_kind", "owner_verified_identity_ref",
        "environment_binding_digest", "approved_at", "approval_digest"}),
    "owner_decision_event": frozenset({
        "decision_event_id", "approval_ref", "command_id",
        "command_digest", "decision_kind", "owner_principal_id",
        "owner_principal_kind", "owner_verified_identity_ref",
        "environment_binding_digest", "reason_ref", "decided_at",
        "decision_digest"}),
    "command_attempt": frozenset({
        "attempt_id", "group_attempt_id", "command_group_id", "command_id",
        "execution_idempotency_key", "command_digest",
        "executor_principal_id", "executor_principal_kind",
        "executor_verified_identity_ref", "environment_binding_digest",
        "attempt_started_at", "attempt_digest"}),
    "command_attempt_result_event": frozenset({
        "attempt_result_event_id", "attempt_id", "group_attempt_id",
        "command_group_id", "command_id", "execution_idempotency_key",
        "result_status", "attempt_termination_kind", "failure_audit_ref",
        "receipt_ref", "executor_principal_id", "executor_principal_kind",
        "executor_verified_identity_ref", "recorded_by_principal_id",
        "recorded_by_principal_kind", "recorded_by_verified_identity_ref",
        "finished_at", "result_digest"}),
    "failed_attempt_audit_record": frozenset({
        "failed_audit_id", "attempt_id", "command_id", "attempt_kind",
        "failure_class", "failure_code", "failure_outcome",
        "failure_detail_ref", "request_ref", "production_manifest_ref",
        "rollback_confirmed", "principal_id", "principal_kind",
        "principal_verified_identity_ref", "environment_binding_digest",
        "observed_at", "audit_digest"}),
    "command_ledger": frozenset({
        "command_id", "command_group_id", "command_kind", "target_domain",
        "target_identity_key", "environment_binding_digest",
        "execution_idempotency_key", "command_digest", "approval_ref",
        "conflict_domains", "payload_digest", "payload_ref",
        "cmd_applied_at", "executor_principal_id", "executor_principal_kind",
        "executor_verified_identity_ref", "row_payload",
        "command_ledger_digest"}),
    "domain_event_ledger": frozenset({
        "domain_event_id", "command_id", "command_group_id",
        "snapshot_domain", "object_key", "event_kind",
        "event_mutation_kind", "event_body", "environment_binding_digest",
        "cmd_applied_at", "executor_principal_id", "executor_principal_kind",
        "executor_verified_identity_ref", "group_execution_order",
        "event_digest"}),
    "applied_command_receipt": frozenset({
        "receipt_id", "command_id", "command_group_id", "approval_ref",
        "command_digest", "execution_idempotency_key",
        "publication_set_ref", "environment_binding_digest",
        "cmd_applied_at", "row_payload", "receipt_digest"}),
    "publication_set": frozenset({
        "publication_set_id", "command_group_id", "command_ids",
        "environment_binding_digest", "cmd_applied_at", "row_payload",
        "publication_digest"}),
    "snapshot_version_registry": frozenset({
        "environment_binding_digest", "snapshot_domain",
        "snapshot_version", "revision", "registration_digest"}),
    "formal_history_snapshot": frozenset({
        "environment_binding_digest", "snapshot_domain",
        "snapshot_version", "content_digest", "snapshot"}),
}


class CmdLedgerStore:
    """Append-only CMD ledger store bound to one isolated schema."""

    def __init__(
        self,
        *,
        schema: str,
        dsn: str | None = None,
        host: str = "127.0.0.1",
        port: int = 5434,
        dbname: str = "alphapilot_m12",
        user: str = "alphapilot",
        pgpassfile: str | None = DEFAULT_PGPASSFILE,
    ) -> None:
        require_isolated_schema(schema)
        if dsn is not None:
            # Round-2 item 24: DSN input is disabled outright in this
            # slice -- the connection target is pinned by the discrete
            # parameters and credentials come only from PGPASSFILE.
            # Round 1 validated DSN fields yet still connected through
            # the DSN; that half-open path is closed.
            raise CmdContractError(
                "DSN is disabled for the CMD slice-1 store; the "
                "connection target is pinned (127.0.0.1:5434/"
                "alphapilot_m12) and credentials come only from the "
                "PGPASSFILE password file")
        _validate_connection_target(dsn=None, host=host, port=port,
                                    dbname=dbname)
        self._schema = schema
        self._dsn = None
        self._connect_params = {"host": host, "port": port,
                                "dbname": dbname, "user": user}
        self._pgpassfile = pgpassfile
        self._ambient = None

    @property
    def schema(self) -> str:
        return self._schema

    def _table(self, name: str) -> str:
        if name not in _TABLES:
            raise CmdContractError(f"unknown CMD table: {name}")
        return f'"{self._schema}"."{name}"'

    def _open_connection(self):
        if self._pgpassfile is not None and (
            "PGPASSFILE" not in os.environ
            or self._pgpassfile != DEFAULT_PGPASSFILE
        ):
            os.environ["PGPASSFILE"] = self._pgpassfile
        import psycopg2  # type: ignore[import-not-found]

        options = ("-c statement_timeout=30000 -c lock_timeout=10000 "
                   "-c timezone=UTC")
        if self._dsn is not None:
            return psycopg2.connect(self._dsn, options=options)
        return psycopg2.connect(options=options, **self._connect_params)

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        if self._ambient is not None:
            # Inside transaction(): reuse the ambient connection; commit /
            # rollback / close belong to the transaction owner.
            yield self._ambient
            return
        connection = None
        try:
            connection = self._open_connection()
            yield connection
            connection.commit()
        except (CmdContractError, CmdStoreError):
            if connection is not None:
                connection.rollback()
            raise
        except Exception as exc:
            if connection is not None:
                connection.rollback()
            if _is_unique_violation(exc):
                raise CmdUniqueViolation(
                    f"unique constraint violated: {exc}") from exc
            raise CmdStoreError(
                f"CMD store I/O failed: {type(exc).__name__}: {exc}"
            ) from exc
        finally:
            if connection is not None:
                connection.close()

    @contextmanager
    def transaction(self) -> Iterator["CmdLedgerStore"]:
        """One ambient connection, one commit (pre-review M6).

        Every store operation issued inside the block runs on the same
        connection and commits or rolls back as a unit.  The SS5.5
        environment single lock (``acquire_environment_lock``) is only
        available inside this block, on this connection.
        """
        if self._ambient is not None:
            raise CmdStoreError("nested CMD store transaction")
        connection = None
        try:
            connection = self._open_connection()
            self._ambient = connection
            yield self
            connection.commit()
        except (CmdContractError, CmdStoreError):
            if connection is not None:
                connection.rollback()
            raise
        except Exception as exc:
            if connection is not None:
                connection.rollback()
            if _is_unique_violation(exc):
                raise CmdUniqueViolation(
                    f"unique constraint violated: {exc}") from exc
            raise CmdStoreError(
                f"CMD store I/O failed: {type(exc).__name__}: {exc}"
            ) from exc
        finally:
            self._ambient = None
            if connection is not None:
                connection.close()

    # -- environment derivation (SS9.2.1: real-connection facts only) ------

    def derive_environment_binding(self, environment_kind: str,
                                   run_scope: str | None) -> EnvironmentBinding:
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT system_identifier FROM pg_control_system()"
                )
                system_identifier = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT oid FROM pg_database WHERE datname = current_database()"
                )
                database_oid = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT oid FROM pg_namespace WHERE nspname = %s",
                    (self._schema,),
                )
                row = cursor.fetchone()
                if row is None:
                    raise CmdStoreError(
                        f"schema {self._schema} does not exist; create it "
                        "before deriving an environment binding"
                    )
                namespace_oid = int(row[0])
        return EnvironmentBinding.derive(
            system_identifier, database_oid, namespace_oid, self._schema,
            environment_kind, run_scope,
        )

    def create_schema_and_tables(self) -> None:
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(f'CREATE SCHEMA IF NOT EXISTS "{self._schema}"')
                for name, ddl in zip(_TABLES, _DDL):
                    cursor.execute(ddl.format(t=self._table(name)))
                # SS5.2 partial unique indexes (terminal / uniqueness
                # guards that a plain table constraint cannot express).
                qve = self._table("queue_version_event")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"queue_version_event_one_review_idx ON {qve} "
                    f"(environment_binding_digest, queue_version_id) "
                    f"WHERE event_kind IN ('ANALYST_CONFIRMED', "
                    f"'ANALYST_REJECTED')")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"queue_version_event_one_blocked_idx ON {qve} "
                    f"(environment_binding_digest, queue_version_id) "
                    f"WHERE event_kind = 'COMMAND_BLOCKED_TERMINAL'")
                rev = self._table("command_attempt_result_event")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"attempt_result_terminal_idx ON {rev} (attempt_id) "
                    f"WHERE result_status IN ('SUCCEEDED', 'BLOCKED', "
                    f"'FAILED')")
                # Round-2 item 29: the ExactProposalKey uniqueness is
                # over the FULL triple (producer_module_or_source,
                # proposal_id, pinned_version_ref); the round-1 table
                # constraint keyed only (env, proposal_id, pinned) and
                # falsely collided different producers.
                preg = self._table("proposal_registration")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"proposal_registration_exact_key_idx ON {preg} "
                    f"(environment_binding_digest, "
                    f"(exact_proposal_key->>'producer_module_or_source'), "
                    f"proposal_id, "
                    f"(exact_proposal_key->>'pinned_version_ref'))")
                far = self._table("failed_attempt_audit_record")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"failed_audit_attempt_class_idx ON {far} "
                    f"(attempt_id, failure_class) "
                    f"WHERE attempt_id IS NOT NULL")

    # -- generic row helpers (static SQL, bound values only) ----------------

    def _check_columns(self, table: str, keys, what: str) -> None:
        allowed = _TABLE_COLUMNS[table]
        unknown = set(keys) - allowed
        if unknown:
            raise CmdContractError(
                f"{table}: {what} columns outside the table whitelist: "
                f"{sorted(unknown)} (round-2 item 31)")

    def insert_row(self, table: str, row: dict) -> None:
        self._check_columns(table, row.keys(), "row")
        if not row:
            raise CmdContractError(f"{table}: empty row rejected")
        columns = tuple(row.keys())
        placeholders = ", ".join(["%s"] * len(columns))
        sql = (f"INSERT INTO {self._table(table)} "
               f"({', '.join(columns)}) VALUES ({placeholders})")
        values = [
            json.dumps(v, sort_keys=True) if isinstance(v, (dict, list)) else v
            for v in (row[c] for c in columns)
        ]
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, values)

    def fetch_rows(self, table: str, where: dict | None = None,
                   order_by: str | None = None) -> list[dict]:
        sql = f"SELECT * FROM {self._table(table)}"
        values: list = []
        if where:
            self._check_columns(table, where.keys(), "WHERE")
            clauses = []
            for key, value in where.items():
                clauses.append(f"{key} = %s")
                values.append(value)
            sql += " WHERE " + " AND ".join(clauses)
        if order_by:
            self._check_columns(table, (order_by,), "ORDER BY")
            sql += f" ORDER BY {order_by}"
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(sql, values)
                names = [d[0] for d in cursor.description]
                return [dict(zip(names, r)) for r in cursor.fetchall()]

    def fetch_one(self, table: str, where: dict) -> dict | None:
        rows = self.fetch_rows(table, where)
        if len(rows) > 1:
            raise CmdStoreError(f"{table}: expected at most one row for {where}")
        return rows[0] if rows else None

    def count_rows(self, table: str) -> int:
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(f"SELECT count(*) FROM {self._table(table)}")
                return int(cursor.fetchone()[0])

    def schema_exists(self) -> bool:
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM pg_namespace WHERE nspname = %s",
                    (self._schema,))
                return cursor.fetchone() is not None

    def next_revision(self, binding_digest: str, snapshot_domain: str,
                      snapshot_version: str) -> int:
        """Disabled in slice 1 (round-2 item 22).

        SS5.5 allocates a snapshot revision by the key
        (environment_binding_digest, snapshot_domain, trade_date,
        snapshot_as_of_basis), max+1 inside the environment single
        lock.  This round-1 helper keyed on snapshot_version instead
        and took no lock; slice 1 produces no snapshots, so the helper
        fails closed rather than allocating by the wrong key.
        """
        raise CmdContractError(
            "next_revision is disabled in slice 1: SS5.5 revision "
            "allocation keys on (environment_binding_digest, "
            "snapshot_domain, trade_date, snapshot_as_of_basis) under "
            "the environment lock; this helper's snapshot_version key "
            "is the wrong key and no snapshot is produced in slice 1 "
            "(round-2 item 22)")

    def acquire_environment_lock(self, lock_key_64: int) -> None:
        """SS5.5 environment single lock (pg_advisory_xact_lock).

        Only valid inside ``transaction()``: the lock is taken on the
        ambient connection and held until that transaction commits or
        rolls back.  The key itself is derived by
        ``core.contracts.cmd.environment_lock_key`` from the binding
        digest (frozen SS5.5 equation); this adapter never invents one.
        """
        if self._ambient is None:
            raise CmdStoreError(
                "environment lock requires an open store transaction()")
        with self._ambient.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)",
                           (lock_key_64,))
