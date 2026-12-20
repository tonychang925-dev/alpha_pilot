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
- Preserved-schema disposition (round-4 group 5, wording corrected
  in the slice-2 fix round, issue #15 comment 7860223810 item 9):
  the DDL below is applied with CREATE TABLE / INDEX IF NOT EXISTS
  plus ALTER TABLE ... ADD COLUMN IF NOT EXISTS for the columns the
  fix round added (SnapshotVersionRegistry.content_digest /
  trade_date / snapshot_as_of_basis / companion_refs,
  PostCommitReadbackRecord.result_set_ref,
  ActivePoolSegmentProjection.qualification_key /
  last_maintenance_ref), so create_schema_and_tables CONVERGES both
  fresh and already-existing isolated schemas -- it does not shape
  only fresh schemas.  The round-4 hardening
  (command_ledger.command_digest and
  owner_approval_record.approved_command_item_id NOT NULL, the
  whole-JSONB exact-key unique index and its shape CHECK) still
  lands only where the CREATE TABLE leg first runs.  The service
  layer keeps its NULL / mismatch checks regardless, as defence in
  depth over any schema.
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


PINNED_PORT = 5434
PINNED_DBNAME = "alphapilot_m12"
PINNED_USER = "alphapilot"
_PINNED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
# Round-4 group 7: libpq resolves the textual host through DNS /
# PGHOSTADDR when no explicit hostaddr is given, and PGSERVICE can
# substitute a whole service definition; the connect call therefore
# carries an explicit numeric hostaddr per pinned host and an empty
# service name, and construction refuses a process environment that
# already carries either bypass variable.
_PINNED_HOSTADDR = {"127.0.0.1": "127.0.0.1", "localhost": "127.0.0.1",
                    "::1": "::1"}
# Round-5 group 7 (issue #15 comment 7838017353): PGPASSWORD joins
# the bypass set -- with pgpassfile=None round 4 left the process
# environment's PGPASSFILE / PGPASSWORD in play, and libpq consults
# PGPASSWORD BEFORE any passfile, so an environment credential could
# silently override the pinned file.  PGSERVICEFILE is rechecked at
# connect time (below) alongside these.
_PG_BYPASS_ENV_VARS = ("PGHOSTADDR", "PGSERVICE", "PGPASSWORD")
_PG_CONNECT_RECHECK_VARS = ("PGHOSTADDR", "PGSERVICE",
                            "PGSERVICEFILE", "PGPASSWORD")


def _validate_connection_target(*, host: str, port: int,
                                dbname: str) -> None:
    """Pin the connection target (pre-review M7): 5434 + alphapilot_m12.

    Round-4 group 7: host / port are TYPE-checked before any value
    comparison (round 3 compared int(port), so a float or a numeric
    string slipped through the pin); the DSN parameter and its parser
    are deleted outright -- DSN input stays disabled, there is no
    dead code path left to revive.
    """
    if type(host) is not str:
        raise CmdContractError(
            f"CMD store host must be a str, got {type(host).__name__}")
    if type(port) is not int:
        raise CmdContractError(
            f"CMD store port must be an int, got {type(port).__name__}")
    if type(dbname) is not str:
        raise CmdContractError(
            f"CMD store dbname must be a str, got "
            f"{type(dbname).__name__}")
    if port != PINNED_PORT:
        raise CmdContractError(
            f"CMD store is pinned to port {PINNED_PORT}, got {port}")
    if dbname != PINNED_DBNAME:
        raise CmdContractError(
            f"CMD store is pinned to database {PINNED_DBNAME}, got "
            f"{dbname!r}")
    if host not in _PINNED_HOSTS:
        raise CmdContractError(
            f"CMD store is pinned to a local host, got {host!r}")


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
        registration_digest text NOT NULL,
        CONSTRAINT proposal_registration_exact_key_shape CHECK (
            jsonb_typeof(exact_proposal_key) = 'object'
            AND jsonb_typeof(
                exact_proposal_key->'producer_module_or_source')
                = 'string'
            AND jsonb_typeof(exact_proposal_key->'proposal_id')
                = 'string'
            AND jsonb_typeof(exact_proposal_key->'pinned_version_ref')
                = 'string'
            AND exact_proposal_key ? 'producer_module_or_source'
            AND exact_proposal_key ? 'proposal_id'
            AND exact_proposal_key ? 'pinned_version_ref'
            AND (exact_proposal_key->>'producer_module_or_source') <> ''
            AND (exact_proposal_key->>'proposal_id') <> ''
            AND (exact_proposal_key->>'pinned_version_ref') <> ''
            AND (exact_proposal_key - 'producer_module_or_source'
                 - 'proposal_id' - 'pinned_version_ref') = '{{}}'::jsonb)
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
        subject_key_digest text,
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
        approved_command_item_id text NOT NULL,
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
        command_digest text NOT NULL,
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
        content_digest text,
        trade_date date,
        snapshot_as_of_basis text,
        companion_refs jsonb,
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
    """
    CREATE TABLE IF NOT EXISTS {t} (
        projection_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        qualification_segment_id text NOT NULL UNIQUE,
        qualification_key text,
        stock_id text NOT NULL,
        domain_type text NOT NULL,
        domain_id text NOT NULL,
        path_id text NOT NULL,
        identity_cycle_id text,
        scope_version_ref text,
        entry_trade_date date NOT NULL,
        segment_payload jsonb NOT NULL,
        last_maintenance_ref jsonb,
        projected_at timestamptz NOT NULL,
        projection_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        intermediate_state_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        state_kind text NOT NULL,
        mainline_id text NOT NULL,
        identity_cycle_id text NOT NULL,
        origin_command_ref text NOT NULL,
        origin_correction_command_ref text,
        lineage_root_command_ref text NOT NULL,
        related_event_refs jsonb NOT NULL,
        affected_consumer_scopes jsonb NOT NULL,
        release_condition text NOT NULL,
        created_at timestamptz NOT NULL,
        registration_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        release_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        intermediate_state_ref text NOT NULL UNIQUE,
        release_command_ref text NOT NULL,
        release_condition_met text NOT NULL,
        released_at timestamptz NOT NULL,
        release_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        audit_id text PRIMARY KEY,
        command_id text NOT NULL,
        environment_binding_digest text NOT NULL,
        audit_kind text NOT NULL,
        audit_payload jsonb NOT NULL,
        audited_at timestamptz NOT NULL,
        audit_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        manifest_id text PRIMARY KEY,
        command_id text NOT NULL,
        environment_binding_digest text NOT NULL,
        manifest_payload jsonb NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        manifest_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        baseline_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        baseline_kind text NOT NULL,
        baseline_payload jsonb NOT NULL,
        snapshot_version text NOT NULL,
        created_at timestamptz NOT NULL,
        baseline_digest text NOT NULL,
        UNIQUE (environment_binding_digest, snapshot_domain, snapshot_version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        production_id text PRIMARY KEY,
        command_id text NOT NULL,
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        production_kind text NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        production_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS {t} (
        readback_id text PRIMARY KEY,
        command_id text NOT NULL,
        environment_binding_digest text NOT NULL,
        readback_kind text NOT NULL,
        snapshot_domain text,
        result_set_ref text,
        readback_status text NOT NULL,
        verified_ledger_event_refs jsonb NOT NULL,
        reduction_preview_digest text,
        cmd_applied_at timestamptz NOT NULL,
        readback_payload jsonb NOT NULL,
        readback_digest text NOT NULL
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
    "active_pool_segment_projection", "intermediate_state_registration",
    "intermediate_state_release_event", "command_audit_ledger",
    "cmd_manifest", "initialization_baseline",
    "snapshot_production_registration", "post_commit_readback_record",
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
        "subject_key_digest",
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
        "snapshot_version", "revision", "content_digest", "trade_date",
        "snapshot_as_of_basis", "companion_refs",
        "registration_digest"}),
    "formal_history_snapshot": frozenset({
        "environment_binding_digest", "snapshot_domain",
        "snapshot_version", "content_digest", "snapshot"}),
    "active_pool_segment_projection": frozenset({
        "projection_id", "environment_binding_digest",
        "qualification_segment_id", "qualification_key", "stock_id",
        "domain_type",
        "domain_id", "path_id", "identity_cycle_id", "scope_version_ref",
        "entry_trade_date", "segment_payload", "last_maintenance_ref",
        "projected_at",
        "projection_digest"}),
    "intermediate_state_registration": frozenset({
        "intermediate_state_id", "environment_binding_digest",
        "state_kind", "mainline_id", "identity_cycle_id",
        "origin_command_ref", "origin_correction_command_ref",
        "lineage_root_command_ref", "related_event_refs",
        "affected_consumer_scopes", "release_condition", "created_at",
        "registration_digest"}),
    "intermediate_state_release_event": frozenset({
        "release_event_id", "environment_binding_digest",
        "intermediate_state_ref", "release_command_ref",
        "release_condition_met", "released_at", "release_digest"}),
    "command_audit_ledger": frozenset({
        "audit_id", "command_id", "environment_binding_digest",
        "audit_kind", "audit_payload", "audited_at", "audit_digest"}),
    "cmd_manifest": frozenset({
        "manifest_id", "command_id", "environment_binding_digest",
        "manifest_payload", "cmd_applied_at", "manifest_digest"}),
    "initialization_baseline": frozenset({
        "baseline_id", "environment_binding_digest", "snapshot_domain",
        "baseline_kind", "baseline_payload", "snapshot_version",
        "created_at", "baseline_digest"}),
    "snapshot_production_registration": frozenset({
        "production_id", "command_id", "environment_binding_digest",
        "snapshot_domain", "snapshot_version", "production_kind",
        "cmd_applied_at", "production_digest"}),
    "post_commit_readback_record": frozenset({
        "readback_id", "command_id", "environment_binding_digest",
        "readback_kind", "snapshot_domain", "result_set_ref",
        "readback_status",
        "verified_ledger_event_refs", "reduction_preview_digest",
        "cmd_applied_at", "readback_payload", "readback_digest"}),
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
        _validate_connection_target(host=host, port=port, dbname=dbname)
        # Round-4 group 7: the user is pinned and the pgpassfile is a
        # whitelist of exactly the deployment default (or None).
        # Round 3 left the user free-form, and its _open_connection
        # env logic was inverted: a caller-supplied non-default file
        # silently OVERWROTE the process PGPASSFILE while a preset
        # environment value silently overrode the pinned default.
        if type(user) is not str or user != PINNED_USER:
            raise CmdContractError(
                f"CMD store user is pinned to {PINNED_USER!r}, got "
                f"{user!r}")
        if pgpassfile is not None and pgpassfile != DEFAULT_PGPASSFILE:
            raise CmdContractError(
                "CMD store pgpassfile is pinned to the deployment "
                f"default {DEFAULT_PGPASSFILE} (or None); got "
                f"{pgpassfile!r}")
        for var in _PG_BYPASS_ENV_VARS:
            if os.environ.get(var):
                raise CmdContractError(
                    f"{var} is set in the process environment; libpq "
                    "would let it reroute the pinned connection "
                    "target, so construction is refused until it is "
                    "unset (round-4 group 7)")
        # Round-5 group 7: a PGPASSFILE already present in the
        # process environment must name EXACTLY the pinned file this
        # store will use.  Round 4 silently overwrote it when a file
        # was pinned and silently honoured it when pgpassfile=None,
        # so an environment-supplied credential file could supply
        # the password behind the pin's back.
        _env_passfile = os.environ.get("PGPASSFILE")
        if _env_passfile and _env_passfile != pgpassfile:
            raise CmdContractError(
                "PGPASSFILE is set in the process environment to a "
                "file other than the pinned passfile for this "
                f"store ({_env_passfile!r} != {pgpassfile!r}); "
                "construction is refused until it is unset "
                "(round-5 group 7)")
        self._schema = schema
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
        # Round-5 group 7: the environment is RE-CHECKED at connect
        # time, not only at construction -- a bypass variable
        # injected between construction and connect (or a
        # PGSERVICEFILE appearing meanwhile) must not reach libpq.
        for var in _PG_CONNECT_RECHECK_VARS:
            if os.environ.get(var):
                raise CmdStoreError(
                    f"{var} is set in the process environment at "
                    "connect time; the CMD store refuses to open a "
                    "connection libpq could reroute or credential "
                    "from the environment (round-5 group 7)")
        if self._pgpassfile is not None:
            # Round-4 group 7: the pinned file always wins; the
            # round-3 condition let a preset environment value (or a
            # caller file) silently take precedence.
            os.environ["PGPASSFILE"] = self._pgpassfile
            passfile = self._pgpassfile
        else:
            # Round-5 group 7: pgpassfile=None means NO password
            # file at all.  Round 4 left libpq's own default
            # (~/.pgpass, or an environment PGPASSFILE) in play;
            # the connect now pins the passfile parameter to
            # /dev/null, a file that can never yield a credential,
            # and clears the environment leg for this process.
            os.environ["PGPASSFILE"] = "/dev/null"
            passfile = "/dev/null"
        import psycopg2  # type: ignore[import-not-found]

        options = ("-c statement_timeout=30000 -c lock_timeout=10000 "
                   "-c timezone=UTC")
        # Round-4 group 7: explicit numeric hostaddr for the pinned
        # host (no DNS / PGHOSTADDR resolution leg).  The service
        # leg takes the requirement's other branch: libpq rejects an
        # explicitly empty service name ("definition of service ''
        # not found"), so instead of passing service="" the store
        # passes NO service parameter at all and construction
        # refuses a process environment carrying PGSERVICE (above),
        # leaving libpq no service definition to substitute.
        # Round-5 group 7: the passfile is ALSO pinned explicitly in
        # the connect parameters, so the parameter -- not the
        # environment -- decides which file libpq reads.
        params = dict(self._connect_params)
        params["hostaddr"] = _PINNED_HOSTADDR[self._connect_params["host"]]
        params["passfile"] = passfile
        return psycopg2.connect(options=options, **params)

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
                # Round-4 group 9: the uniqueness is over the FULL
                # exact_proposal_key JSONB value.  The round-2/3
                # expression index extracted the three components
                # separately; a stored key MISSING a component made
                # that component's expression NULL, and a unique
                # index never conflicts on NULL, so a malformed key
                # silently escaped uniqueness.  Whole-value equality
                # has no NULL leg, and the table's
                # proposal_registration_exact_key_shape CHECK rejects
                # a key whose three components are not all non-empty
                # strings at write time.  (Schemas created by earlier
                # rounds keep their original index as preserved
                # evidence; CREATE TABLE / INDEX IF NOT EXISTS only
                # shapes fresh schemas.)
                preg = self._table("proposal_registration")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"proposal_registration_exact_key_idx ON {preg} "
                    f"(environment_binding_digest, exact_proposal_key)")
                # Round-5 group 9: a MANUAL registration consumes
                # exactly one ManualProposal; the physical backstop
                # is a partial unique index over the pinned
                # manual_proposal_id for MANUAL rows (the service
                # performs the consumption check inside the SS5.5
                # environment-lock transaction; this index is the
                # database-side guarantee behind it).
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"proposal_registration_manual_pinned_idx "
                    f"ON {preg} (environment_binding_digest, "
                    f"(exact_proposal_key->>'pinned_version_ref')) "
                    f"WHERE proposal_source_kind = 'MANUAL'")
                far = self._table("failed_attempt_audit_record")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"failed_audit_attempt_class_idx ON {far} "
                    f"(attempt_id, failure_class) "
                    f"WHERE attempt_id IS NOT NULL")
                # Slice-2 fix round items 6 / 9 / 14 (SS5.2): the
                # added columns converge onto existing isolated
                # schemas too (ALTER ... IF NOT EXISTS), and the
                # SS5.2 business uniqueness keys land as unique
                # indexes.
                svr = self._table("snapshot_version_registry")
                for column, ddl_type in (
                        ("content_digest", "text"),
                        ("trade_date", "date"),
                        ("snapshot_as_of_basis", "text"),
                        ("companion_refs", "jsonb")):
                    cursor.execute(
                        f"ALTER TABLE {svr} ADD COLUMN IF NOT EXISTS "
                        f"{column} {ddl_type}")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"snapshot_version_registry_env_domain_date_basis_rev_idx "
                    f"ON {svr} (environment_binding_digest, "
                    f"snapshot_domain, trade_date, "
                    f"snapshot_as_of_basis, revision)")
                pcr = self._table("post_commit_readback_record")
                cursor.execute(
                    f"ALTER TABLE {pcr} ADD COLUMN IF NOT EXISTS "
                    f"result_set_ref text")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"post_commit_readback_env_resultset_domain_idx "
                    f"ON {pcr} (environment_binding_digest, "
                    f"result_set_ref, snapshot_domain)")
                mfst = self._table("cmd_manifest")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"cmd_manifest_env_command_idx ON {mfst} "
                    f"(environment_binding_digest, command_id)")
                spr = self._table("snapshot_production_registration")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"snapshot_production_initialization_idx "
                    f"ON {spr} (environment_binding_digest, "
                    f"snapshot_domain) "
                    f"WHERE production_kind = 'INITIALIZATION'")
                isr = self._table("intermediate_state_registration")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"intermediate_state_env_kind_cycle_origin_idx "
                    f"ON {isr} (environment_binding_digest, "
                    f"state_kind, mainline_id, identity_cycle_id, "
                    f"origin_command_ref)")
                proj = self._table("active_pool_segment_projection")
                cursor.execute(
                    f"ALTER TABLE {proj} ADD COLUMN IF NOT EXISTS "
                    f"qualification_key text")
                cursor.execute(
                    f"ALTER TABLE {proj} ADD COLUMN IF NOT EXISTS "
                    f"last_maintenance_ref jsonb")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"active_pool_projection_env_qkey_idx ON {proj} "
                    f"(environment_binding_digest, qualification_key)")
                # Fix round 2 group 5: NULL-bypass closure.  The
                # plain unique indexes above treat NULLs as
                # distinct (PostgreSQL semantics), so rows whose
                # key columns are NULL -- LEDGER_ONLY / FAILED
                # readback records (snapshot_domain always None),
                # registry rows without trade_date / basis,
                # projections without qualification_key -- could
                # be inserted twice.  PG 14 has no NULLS NOT
                # DISTINCT, so the closure is a COALESCE-expression
                # unique index per table: NULL maps to a sentinel
                # outside every legal value set, and a second
                # insert violates the index.  The plain indexes
                # stay (they remain the non-NULL enforcement and
                # the historical shape of existing schemas).
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"post_commit_readback_env_resultset_domain_nnd_idx "
                    f"ON {pcr} (environment_binding_digest, "
                    f"result_set_ref, "
                    f"COALESCE(snapshot_domain, '__LEDGER_ONLY__'))")
                # Fix round 3 item 7: the index above still
                # leaves result_set_ref itself NULL-distinct, so
                # two readback rows with result_set_ref NULL in
                # one environment could both be inserted.  Close
                # the leg with a COALESCE on result_set_ref under
                # a NEW index name -- redefining the existing
                # name would be silently skipped by
                # IF NOT EXISTS on already-created schemas.
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"post_commit_readback_env_resultset2_domain_nnd_idx "
                    f"ON {pcr} (environment_binding_digest, "
                    f"COALESCE(result_set_ref, '__NO_RESULT_SET__'), "
                    f"COALESCE(snapshot_domain, '__LEDGER_ONLY__'))")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"snapshot_version_registry_env_domain_date_basis_rev_nnd_idx "
                    f"ON {svr} (environment_binding_digest, "
                    f"snapshot_domain, "
                    f"COALESCE(trade_date, DATE '0001-01-01'), "
                    f"COALESCE(snapshot_as_of_basis, '__NO_BASIS__'), "
                    f"revision)")
                cursor.execute(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS "
                    f"active_pool_projection_env_qkey_nnd_idx "
                    f"ON {proj} (environment_binding_digest, "
                    f"COALESCE(qualification_key, '__NO_KEY__'))")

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
                if value is None:
                    # Round-4 group 10: a None filter means IS NULL.
                    # Round 3 always emitted "= %s" with a None
                    # parameter, which never matches any row, so
                    # sibling diagnostics for themeless (theme_id
                    # NULL) queue versions silently saw no siblings.
                    clauses.append(f"{key} IS NULL")
                else:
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


# ---------------------------------------------------------------------------
# SS2.9.3 / SS6.1 fixed-calendar port (slice-2 fix round item 4):
# backed by the REAL M01 PostgresM01Adapter.read_calendar over the
# 5432 trade_calendar (the design's pinned source "trade_calendar:
# SSE").  The port returns (is_open, prev_trade_date_iso) for one
# date, or None when the calendar cannot answer (missing row,
# blocked read, conflicting source) -- callers fail closed on None.
# ---------------------------------------------------------------------------

CMD_CALENDAR_PURPOSE = "CMD_FIXED_CALENDAR"
CMD_CALENDAR_SOURCE_DSN = "dbname=stock_data_test host=127.0.0.1 port=5432"


def build_m01_calendar_port(*, purpose: str = CMD_CALENDAR_PURPOSE,
                            source_dsn: str = CMD_CALENDAR_SOURCE_DSN):
    from datetime import date as _date

    from source_adapters.market.m01_postgres import (
        PostgresM01Adapter,
        psycopg2_connection_factory,
    )
    adapter = PostgresM01Adapter(
        psycopg2_connection_factory(source_dsn),
        allowed_all_purposes={purpose})

    def _port(trade_date_iso: str):
        day = _date.fromisoformat(str(trade_date_iso))
        result = adapter.read_calendar(
            exchange="SSE", start_date=day, end_date=day,
            purpose=purpose)
        rows = [r for r in result.rows if r.trade_date == day]
        if len(rows) != 1:
            return None
        row = rows[0]
        return (bool(row.is_open),
                row.prev_trade_date.isoformat()
                if row.prev_trade_date is not None else None)

    return _port


# ---------------------------------------------------------------------------
# Slice-2 fix round 13 item 4 (S2-03): the historical source asset
# lives in REAL isolated source storage -- a table inside the same
# isolated schema -- and is read back through the formal read-only
# adapter built below.  The round-3 construction resolved the asset
# from in-memory dicts through injected closures, i.e. test
# doubles, which AP-CMD-S2-03 struck down: baseline /
# historical-Root evidence must cross a real source adapter.  The
# storage table is deliberately NOT part of the CMD ledger table
# set (_TABLES): it is the spec-external custodian's store, not
# ledger state.  The formal authoritative source for historical
# assets is NOT decided; this adapter's remit is exactly the
# isolated source storage created here, and nothing beyond it is
# claimed.
# ---------------------------------------------------------------------------

SOURCE_ASSET_TABLE = "isolated_source_asset"


def _source_asset_table(store) -> str:
    return f'"{store.schema}"."{SOURCE_ASSET_TABLE}"'


def create_isolated_source_asset_storage(store) -> None:
    """Create the isolated source-asset storage table (idempotent).

    One row per asset: the asset ref plus its attested
    historical-identity enumeration as a JSONB array of
    {mainline_id, identity_cycle_id, identity_status,
    canonical_member_root_ids} objects.  An asset whose
    enumeration is empty is stored as a row with an empty array --
    existence and emptiness stay distinguishable, exactly as the
    enumeration port contract requires (None only for an asset
    that was never stored).
    """
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE TABLE IF NOT EXISTS "
                f"{_source_asset_table(store)} ("
                "asset_ref text PRIMARY KEY, "
                "identities jsonb NOT NULL)")


def seed_isolated_source_asset(store, asset_ref, identities) -> None:
    """Store one source asset's attested enumeration.

    This is the custodian-side write into isolated source storage;
    the read adapter below never writes.  A duplicate ref fails on
    the primary key -- reseeding over an existing asset is an
    error, never a silent overwrite.
    """
    payload = [{
        "mainline_id": ident["mainline_id"],
        "identity_cycle_id": ident["identity_cycle_id"],
        "identity_status": ident.get("identity_status"),
        "canonical_member_root_ids": list(
            ident.get("canonical_member_root_ids") or ()),
    } for ident in identities]
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {_source_asset_table(store)} "
                "(asset_ref, identities) VALUES (%s, %s)",
                (asset_ref, json.dumps(payload, sort_keys=True)))


def build_isolated_source_asset_port(store):
    """Formal read-only source-asset enumeration port over the
    isolated source storage created by
    ``create_isolated_source_asset_storage``.

    Resolves (asset_ref, bound_digest) to the stored asset's
    attested enumeration, or None when the ref was never stored.
    The digest argument is the caller's bound value; recomputation
    against it is the registrar's job (SS2.14 five-point check 1),
    exactly as with every other enumeration port.  Read-only: this
    adapter issues SELECTs only.
    """
    def _port(asset_ref, bound_digest):
        with store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT identities FROM "
                    f"{_source_asset_table(store)} "
                    "WHERE asset_ref = %s", (asset_ref,))
                row = cursor.fetchone()
        if row is None:
            return None
        identities = tuple(
            {"mainline_id": ident["mainline_id"],
             "identity_cycle_id": ident["identity_cycle_id"],
             "identity_status": ident.get("identity_status"),
             "canonical_member_root_ids": tuple(
                 ident.get("canonical_member_root_ids") or ())}
            for ident in row[0])
        return {"historical_identities": identities}

    return _port


# ---------------------------------------------------------------------------
# Fixed-asset storage for the command-period asset verification
# (SS2.6.2 / SS2.7.1; Codex round-2 R2-04, round-13 fix batch
# 7).  This is a NEW asset-read contract, deliberately separate
# from the enumeration port above: the enumeration port answers
# "which historical identities does this ref enumerate", while
# the planners need "the fixed content of asset (ref, version)"
# -- a Scope source asset (member sets, mapping ref, as-of /
# cutoff) or an M09 fade candidate (entry kind and the six
# handover guards).  The storage table is again NOT part of the
# CMD ledger table set: it is the custodian's store.  The formal
# authoritative asset source is NOT decided; this adapter's
# remit is exactly the isolated fixed-asset storage created
# here.
# ---------------------------------------------------------------------------

FIXED_ASSET_TABLE = "isolated_fixed_asset"


def _fixed_asset_table(store) -> str:
    return f'"{store.schema}"."{FIXED_ASSET_TABLE}"'


def create_isolated_fixed_asset_storage(store) -> None:
    """Create the isolated fixed-asset storage table
    (idempotent).  One row per (asset_ref, version_ref): the
    asset's fixed content as a JSONB object.  The primary key
    makes a duplicate (ref, version) row impossible -- a second
    custodian write for the same fixed version fails, never
    silently overwrites."""
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"CREATE TABLE IF NOT EXISTS "
                f"{_fixed_asset_table(store)} ("
                "asset_ref text NOT NULL, "
                "version_ref text NOT NULL, "
                "content jsonb NOT NULL, "
                "PRIMARY KEY (asset_ref, version_ref))")


def seed_isolated_fixed_asset(store, asset_ref, version_ref,
                              content) -> None:
    """Store one fixed asset version's content (custodian-side
    write; the read adapter below never writes).  A duplicate
    (asset_ref, version_ref) fails on the primary key."""
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f"INSERT INTO {_fixed_asset_table(store)} "
                "(asset_ref, version_ref, content) "
                "VALUES (%s, %s, %s)",
                (asset_ref, version_ref,
                 json.dumps(content, sort_keys=True)))


def build_isolated_fixed_asset_port(store):
    """Formal read-only fixed-asset port over the isolated
    fixed-asset storage: resolves (asset_ref, version_ref) to
    the stored content dict, or None when that fixed version
    was never stored.  Content recomputation (the digest and
    field-by-field binding checks) is the consuming planner's
    job, exactly as with the enumeration port.  Read-only:
    SELECTs only."""
    def _port(asset_ref, version_ref):
        with store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT content FROM "
                    f"{_fixed_asset_table(store)} "
                    "WHERE asset_ref = %s AND version_ref = %s",
                    (asset_ref, version_ref))
                row = cursor.fetchone()
        if row is None:
            return None
        return row[0]

    return _port
