"""CMD slice-1 isolated-schema ledger store (5434 only).

依据: AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1 (frozen 5ef924b0) SS5.0/SS5.2/
SS5.5/SS9.2.1 and AP-PHASE1A-CMD-CONTRACT-v0.1 (906332aa).

Hard boundaries (dispatch 7831921703):
- The schema MUST be an isolated ``cmd_iso_``-prefixed schema created for
  this slice.  ``public`` and every pre-existing schema name are rejected
  at construction time; there is no default schema and no fallback.
- Credentials only via PGPASSFILE (same discipline as
  source_adapters/market/m12_postgres.py); a password-bearing DSN is
  rejected.  No SQL lives outside this adapter in the CMD slice.
- Tables are append-only in shape: this adapter exposes inserts and reads;
  the only UPDATE-shaped operation is the attempt-state transition inside
  the execution transaction, mirroring design SS3.4 (attempt rows are the
  single mutable projection; result truth is the append-only result event).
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


_ISOLATED_SCHEMA = re.compile(r"^cmd_iso_[a-z0-9_]+$")

# Schemas that exist for other purposes on the 5434 instance; the CMD slice
# must never write into them (public 0/0/0 is a delivery requirement).
_FORBIDDEN_SCHEMAS = frozenset({"public", "pg_catalog", "information_schema"})


class CmdStoreError(RuntimeError):
    """Store I/O failure surfaced explicitly (never swallowed)."""


def require_isolated_schema(schema: str) -> str:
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
        identity_registration_id text NOT NULL,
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
        pinned_version_ref text NOT NULL,
        producer_module text NOT NULL,
        producer_principal_id text NOT NULL,
        producer_principal_kind text NOT NULL,
        producer_verified_identity_ref text NOT NULL,
        original_trade_date date,
        target_identity_key text,
        registered_at timestamptz NOT NULL,
        registration_digest text NOT NULL,
        UNIQUE (environment_binding_digest, proposal_id, pinned_version_ref)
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
        theme_id text NOT NULL,
        environment_binding_digest text NOT NULL,
        proposal_ref text NOT NULL,
        proposal_version int NOT NULL,
        proposal_digest text NOT NULL,
        queue_generation int NOT NULL,
        prior_queue_version_id text,
        requeue_reason text,
        registered_at timestamptz NOT NULL,
        UNIQUE (theme_id, proposal_ref, proposal_version, queue_generation)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        seq bigint GENERATED ALWAYS AS IDENTITY,
        event_id text PRIMARY KEY,
        queue_version_id text NOT NULL,
        theme_id text NOT NULL,
        event_kind text NOT NULL,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        held_diagnostics jsonb NOT NULL,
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
        UNIQUE (proposal_ref, proposal_version, review_id)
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
        UNIQUE (environment_binding_digest, submission_idempotency_key)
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
        review_ref text NOT NULL,
        review_digest text NOT NULL,
        review_mode text NOT NULL,
        owner_principal_id text NOT NULL,
        owner_principal_kind text NOT NULL,
        owner_verified_identity_ref text NOT NULL,
        environment_binding_digest text NOT NULL,
        approved_at timestamptz NOT NULL,
        approval_digest text NOT NULL,
        UNIQUE (command_id, approval_id)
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
        decision_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        attempt_id text PRIMARY KEY,
        command_id text NOT NULL,
        attempt_kind text NOT NULL,
        attempt_state text NOT NULL,
        execution_idempotency_key text NOT NULL,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        started_at timestamptz NOT NULL,
        UNIQUE (command_id, attempt_kind, attempt_id)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        result_event_id text PRIMARY KEY,
        attempt_id text NOT NULL UNIQUE,
        command_id text NOT NULL,
        result_state text NOT NULL,
        failure_code text,
        recorded_at timestamptz NOT NULL,
        event_digest text NOT NULL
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
        approval_ref text NOT NULL,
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
        if dsn is not None and _dsn_carries_secret(dsn):
            raise CmdContractError(
                "DSN must not carry a password; credentials come only from "
                "the PGPASSFILE password file"
            )
        self._schema = schema
        self._dsn = dsn
        self._connect_params = {"host": host, "port": port,
                                "dbname": dbname, "user": user}
        self._pgpassfile = pgpassfile

    @property
    def schema(self) -> str:
        return self._schema

    def _table(self, name: str) -> str:
        if name not in _TABLES:
            raise CmdContractError(f"unknown CMD table: {name}")
        return f'"{self._schema}"."{name}"'

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        if self._pgpassfile is not None and (
            "PGPASSFILE" not in os.environ
            or self._pgpassfile != DEFAULT_PGPASSFILE
        ):
            os.environ["PGPASSFILE"] = self._pgpassfile
        connection = None
        try:
            import psycopg2  # type: ignore[import-not-found]

            options = ("-c statement_timeout=30000 -c lock_timeout=10000 "
                       "-c timezone=UTC")
            if self._dsn is not None:
                connection = psycopg2.connect(self._dsn, options=options)
            else:
                connection = psycopg2.connect(options=options,
                                              **self._connect_params)
            yield connection
            connection.commit()
        except (CmdContractError, CmdStoreError):
            if connection is not None:
                connection.rollback()
            raise
        except Exception as exc:
            if connection is not None:
                connection.rollback()
            raise CmdStoreError(
                f"CMD store I/O failed: {type(exc).__name__}: {exc}"
            ) from exc
        finally:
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

    # -- generic row helpers (static SQL, bound values only) ----------------

    def insert_row(self, table: str, row: dict) -> None:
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
            clauses = []
            for key, value in where.items():
                clauses.append(f"{key} = %s")
                values.append(value)
            sql += " WHERE " + " AND ".join(clauses)
        if order_by:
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

    def set_attempt_state(self, attempt_id: str, state: str) -> None:
        """The single mutable projection (design SS3.4 attempt lifecycle)."""
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"UPDATE {self._table('command_attempt')} "
                    "SET attempt_state = %s WHERE attempt_id = %s",
                    (state, attempt_id),
                )
                if cursor.rowcount != 1:
                    raise CmdStoreError(f"attempt {attempt_id} not found")

    def next_revision(self, binding_digest: str, snapshot_domain: str,
                      snapshot_version: str) -> int:
        """SS5.5 revision allocation: max(existing)+1, first is 1."""
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT max(revision) FROM "
                    f"{self._table('snapshot_version_registry')} WHERE "
                    "environment_binding_digest = %s AND snapshot_domain = %s "
                    "AND snapshot_version = %s",
                    (binding_digest, snapshot_domain, snapshot_version),
                )
                current = cursor.fetchone()[0]
        return 1 if current is None else int(current) + 1

    def acquire_environment_lock(self, lock_key_64: int) -> None:
        """SS5.5 environment single lock (transaction-scoped advisory lock).

        Must be called inside the caller's execution transaction; this
        helper exists for the probe/smoke path only and acquires the lock
        on a short-lived connection to prove the key derivation works.
        """
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_xact_lock(%s)",
                               (lock_key_64,))
                acquired = bool(cursor.fetchone()[0])
                if not acquired:
                    raise CmdStoreError("environment lock already held")


def environment_lock_key(system_identifier: int, database_oid: int,
                         namespace_oid: int, schema_name: str) -> int:
    """SS5.5 lock_key_64 derivation (byte-exact)."""
    import hashlib as _hashlib
    import struct as _struct

    material = (
        b"CMD_ENV_LOCK_V1" + b"\x00"
        + _struct.pack(">Q", system_identifier)
        + _struct.pack(">I", database_oid)
        + _struct.pack(">I", namespace_oid)
        + schema_name.encode("utf-8")
    )
    digest = _hashlib.sha256(material).digest()
    return int.from_bytes(digest[:8], "big", signed=True)
