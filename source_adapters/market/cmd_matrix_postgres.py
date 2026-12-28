"""CMD slice-3 merged-delivery-A store: the remaining SS8.6 matrix
tables, their SS4.4.2 policies and SS8.6 grants, on the 5434 drill
cluster (isolated database alphapilot_cmd_iso_slice3).

Scope (frozen design v0.1.8, frozen contract v0.1; merged delivery A
= original batches 3 + 4 per Mira dispatch 7939201590 / acceptance
7939267535):

* the 32 cmd_core tables batches 1-2 did not build -- every
  remaining formal table of the SS8.6 48-row matrix -- with
  ENABLE + FORCE ROW LEVEL SECURITY, the SS4.4.2 item-8 closure
  matrix's INSERT/SELECT policies (item-3 TPL-SEL-DOMAIN instances,
  item-4 qtae/crel explicit SQL, item-5 grel/audit-access/run-
  authorization explicit SQL, item-7 templates instantiated per
  table), and the SS8.6 table privileges row by row;
* the 48th matrix object, IsolatedTempAssetTables, as
  cmd_iso.temp_asset_fixture under TPL-ISOLATED-ONLY (physical name
  is this chain's choice, registered as S3-REG-18);
* the SS8.2 no-attempt fractal unique binding
  (environment_binding_digest, command_id, failure_code,
  request_ref) WHERE attempt_id IS NULL -- absent from the batch-2
  faa indexes, added here (registered as S3-REG-15);
* merged delivery B (original batch 5+6) adds SS4.4.2 item 6's
  spre_insert_policy verbatim to this module's explicit-policy
  list (in merged delivery A the table itself, its
  TPL-SEL-SELF-OR-ROLE SELECT policy and its SS8.6 grants landed
  here and every INSERT failed closed at RLS, per S3-REG-08);
  delivery B also adds the spa manifest_digest physical column
  the policy's auditor branch references (S3-REG-21).

Physical-form notes (same precedents as batches 1-2): DTO
``environment_binding`` objects land as the
``environment_binding_digest`` column every SS4.4.2 policy
references (S3-REG-10 precedent); tuple fields land as jsonb;
``CatchupPlanLedger`` has no actor triple in its SS2.12.1 DTO, so
its closure-matrix TPL-INS-SINGLE is instantiated in the
TPL-INS-ROLE shape (registered as S3-REG-12, S3-REG-02 precedent).

Everything runs against real login roles and real RLS; no doubles.
Formal verdicts stay NOT_RUN; UB-09/UB-18/UB-15 stay BLOCKED.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from psycopg2.extras import Json

from source_adapters.market import cmd_identity_postgres as identity

__all__ = [
    "MATRIX_TABLES",
    "ISO_FIXTURE_TABLE",
    "deploy_matrix",
    "MatrixFixtures",
]

GROUP_OF_KIND = {kind: group for kind, group, _ in identity.PRINCIPALS}
KIND_OF_PID = {pid: kind for kind, _, pid in identity.PRINCIPALS}
PID_OF_KIND = {kind: pid for kind, _, pid in identity.PRINCIPALS}

# The 32 cmd_core tables of this delivery, in SS8.6 matrix order.
MATRIX_TABLES = (
    "group_proposal_registration",
    "queue_theme_registration",
    "queue_judgment_record",
    "queue_theme_assignment_event_ledger",
    "catchup_plan_ledger",
    "catchup_registration_event_ledger",
    "group_reconciliation_event_ledger",
    "run_authorization_registration",
    "run_manifest_ledger",
    "initialization_authorization_registration",
    "initialization_manifest_ledger",
    "snapshot_production_result_event_ledger",
    "snapshot_production_registration",
    "snapshot_production_result_set_ledger",
    "snapshot_production_audit_ledger",
    "command_ledger",
    "domain_event_ledger",
    "active_pool_segment_projection",
    "formal_history_snapshot",
    "snapshot_version_registry",
    "publication_set_ledger",
    "cmd_manifest",
    "intermediate_state_registration",
    "intermediate_state_release_event",
    "command_audit_ledger",
    "stop_registry",
    "stop_release_event",
    "applied_command_receipt",
    "post_commit_readback_record",
    "rw_observation_manifest_ledger",
    "observation_snapshot",
    "audit_access_record",
)

ISO_FIXTURE_TABLE = "temp_asset_fixture"

# Audit fix B-02: cmd_rls_func_owner reads exactly the SS4.4.2
# 14 tables and nothing else.  An earlier delivery additionally
# granted it SELECT on the six tables below (whose landed SELECT
# policies carry the current_user = 'cmd_rls_func_owner' template
# first branch); no cmd_sec function reads them and SS4.4.2 forbids
# SELECT beyond the 14, so deploy now explicitly revokes them.
OWNER_READ_REVOKE_TABLES = (
    "formal_history_snapshot",
    "snapshot_version_registry",
    "domain_event_ledger",
    "observation_snapshot",
    "audit_access_record",
    "run_authorization_registration",
)


def _fixture_digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


_FIXTURE_EPOCH = datetime(2026, 12, 22, 0, 0, 0, tzinfo=timezone.utc)
_fixture_tick = [0]


def _now() -> datetime:
    _fixture_tick[0] += 1
    return _FIXTURE_EPOCH + timedelta(seconds=_fixture_tick[0])


# ---------------------------------------------------------------------------
# DDL.  Column sets follow each DTO chapter (see the registry doc for
# the per-table section map); tuple fields are jsonb, digests text.
# ---------------------------------------------------------------------------

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS cmd_core.group_proposal_registration (
        group_proposal_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        group_proposal_version int NOT NULL,
        member_proposals jsonb NOT NULL,
        member_subject_keys jsonb NOT NULL,
        original_effect_target_ref text,
        builder_principal_id text NOT NULL,
        builder_principal_kind text NOT NULL,
        builder_verified_identity_ref text NOT NULL,
        created_at timestamptz NOT NULL,
        group_proposal_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.queue_theme_registration (
        theme_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        review_subject_key jsonb NOT NULL,
        action_class text NOT NULL,
        created_from_proposal_ref text,
        created_from_proposal_digest text,
        root_identity_refs jsonb NOT NULL,
        identity_cycle_id text,
        segment_discriminator_ref text,
        group_member_subject_keys jsonb NOT NULL,
        judgment_record_ref text,
        created_at timestamptz NOT NULL,
        theme_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.queue_judgment_record (
        judgment_record_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        analyst_principal_id text NOT NULL,
        analyst_principal_kind text NOT NULL,
        analyst_verified_identity_ref text NOT NULL,
        conflicting_theme_ref text,
        evidence_refs jsonb NOT NULL,
        judged_at timestamptz NOT NULL,
        judgment_outcome text NOT NULL,
        not_selected_queue_version_ids jsonb NOT NULL,
        selected_queue_version_id text,
        source_proposal_ref text,
        judgment_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.queue_theme_assignment_event_ledger (
        assignment_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        queue_version_id text NOT NULL,
        target_theme_id text NOT NULL,
        judgment_record_ref text NOT NULL,
        analyst_principal_id text NOT NULL,
        analyst_principal_kind text NOT NULL,
        analyst_verified_identity_ref text NOT NULL,
        assigned_at timestamptz NOT NULL,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.catchup_plan_ledger (
        catchup_plan_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        case_domain text NOT NULL,
        case_kind text NOT NULL,
        target_domains jsonb NOT NULL,
        target_object_keys jsonb NOT NULL,
        source_snapshot_refs jsonb NOT NULL,
        typed_command_draft_refs jsonb NOT NULL,
        reason_ref text NOT NULL,
        plan_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.catchup_registration_event_ledger (
        catchup_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        catchup_plan_id text NOT NULL,
        plan_digest text NOT NULL,
        event_kind text NOT NULL,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        reason_code text NOT NULL,
        occurred_at timestamptz NOT NULL,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.group_reconciliation_event_ledger (
        reconciliation_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_group_id text NOT NULL,
        group_digest text NOT NULL,
        reconciliation_round_no int NOT NULL,
        round_step_seq int NOT NULL,
        reconciliation_event_kind text NOT NULL,
        checked_member_command_ids jsonb NOT NULL,
        applied_member_command_ids jsonb NOT NULL,
        non_applied_member_command_ids jsonb NOT NULL,
        stop_event_ref text,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        occurred_at timestamptz NOT NULL,
        event_digest text NOT NULL,
        UNIQUE (environment_binding_digest, command_group_id,
                reconciliation_round_no, round_step_seq),
        CONSTRAINT grel_round_step_shape CHECK (
            (reconciliation_event_kind = 'RECONCILIATION_STARTED'
             AND round_step_seq = 1)
            OR (reconciliation_event_kind <> 'RECONCILIATION_STARTED'
                AND round_step_seq = 2))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.run_authorization_registration (
        authorization_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        authorization_kind text NOT NULL,
        authorizer_principal_id text NOT NULL,
        authorizer_principal_kind text NOT NULL,
        authorizer_verified_identity_ref text NOT NULL,
        run_manifest_id text,
        domain_set jsonb NOT NULL,
        manifest_digest text NOT NULL,
        rw_e2_binding_digest text,
        joint_consumption_binding_digest text,
        authorized_at timestamptz NOT NULL,
        authorization_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.run_manifest_ledger (
        run_manifest_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        trade_date date NOT NULL,
        cutoff_at timestamptz NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        domain_set jsonb NOT NULL,
        domain_expectations jsonb NOT NULL,
        trading_calendar_ref text NOT NULL,
        builder_principal_id text NOT NULL,
        builder_principal_kind text NOT NULL,
        builder_verified_identity_ref text NOT NULL,
        created_at timestamptz NOT NULL,
        manifest_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS
        cmd_core.initialization_authorization_registration (
        authorization_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        authorizer_principal_id text NOT NULL,
        authorizer_principal_kind text NOT NULL,
        authorizer_verified_identity_ref text NOT NULL,
        initialization_manifest_id text,
        domain_set jsonb NOT NULL,
        manifest_digest text NOT NULL,
        authorized_at timestamptz NOT NULL,
        authorization_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.initialization_manifest_ledger (
        initialization_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        domain_set jsonb NOT NULL,
        trade_date date NOT NULL,
        cutoff_at timestamptz NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        trading_calendar_ref text NOT NULL,
        domain_expectations jsonb NOT NULL,
        builder_principal_id text NOT NULL,
        builder_principal_kind text NOT NULL,
        builder_verified_identity_ref text NOT NULL,
        created_at timestamptz NOT NULL,
        manifest_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS
        cmd_core.snapshot_production_result_event_ledger (
        production_result_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        production_attempt_id text NOT NULL,
        production_kind text NOT NULL,
        manifest_digest text NOT NULL,
        result_status text NOT NULL,
        result_set_ref text,
        failure_audit_ref text,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        recorded_by_principal_id text NOT NULL,
        recorded_by_principal_kind text NOT NULL,
        recorded_by_verified_identity_ref text NOT NULL,
        finished_at timestamptz NOT NULL,
        result_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.snapshot_production_registration (
        production_registration_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        production_manifest_kind text NOT NULL,
        run_manifest_ref text,
        initialization_manifest_ref text,
        result_set_ref text,
        authorization_ref text,
        manifest_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        revision int NOT NULL,
        origin_kind text NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        assembled_at timestamptz NOT NULL,
        content_digest text NOT NULL,
        companion_refs jsonb NOT NULL,
        registration_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS
        cmd_core.snapshot_production_result_set_ledger (
        result_set_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        production_kind text NOT NULL,
        manifest_ref text,
        manifest_digest text NOT NULL,
        authorization_ref text,
        produced_snapshot_refs jsonb NOT NULL,
        production_registration_refs jsonb NOT NULL,
        companion_bindings jsonb NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        assembled_at timestamptz NOT NULL,
        in_tx_readback_checklist_digest text NOT NULL,
        result_set_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.snapshot_production_audit_ledger (
        production_audit_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        production_kind text NOT NULL,
        manifest_ref text,
        manifest_digest text NOT NULL,
        authorization_ref text,
        result_set_ref text,
        produced_snapshot_refs jsonb NOT NULL,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        assembled_at timestamptz NOT NULL,
        in_tx_readback_checklist_digest text NOT NULL,
        audit_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.command_ledger (
        command_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_group_id text,
        group_execution_order int NOT NULL,
        command_kind text NOT NULL,
        target_domain text NOT NULL,
        ledger_write_domains jsonb NOT NULL,
        produced_snapshot_domains jsonb NOT NULL,
        carried_companion_domains jsonb NOT NULL,
        affected_domains jsonb NOT NULL,
        conflict_domains jsonb NOT NULL,
        target_identity_key jsonb NOT NULL,
        payload_ref text NOT NULL,
        payload_digest text NOT NULL,
        approval_ref text NOT NULL,
        execution_idempotency_key text NOT NULL UNIQUE,
        cmd_applied_at timestamptz NOT NULL,
        effect_object_refs jsonb NOT NULL,
        expected_effect_specs jsonb NOT NULL,
        expected_effect_keys jsonb NOT NULL,
        approved_effect_snapshot jsonb NOT NULL,
        approved_effect_snapshot_digest text NOT NULL,
        establish_key_bindings jsonb NOT NULL,
        companion_bindings jsonb NOT NULL,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        command_ledger_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.domain_event_ledger (
        domain_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_id text NOT NULL,
        command_group_id text,
        group_execution_order int NOT NULL,
        snapshot_domain text NOT NULL,
        object_key jsonb NOT NULL,
        event_kind text NOT NULL,
        event_mutation_kind text NOT NULL,
        event_body jsonb NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.active_pool_segment_projection (
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        qualification_key jsonb NOT NULL,
        active_segment_id text NOT NULL,
        identity_cycle_id text,
        last_command_id text,
        last_maintenance_ref text,
        maintenance_kind text,
        updated_at timestamptz NOT NULL,
        PRIMARY KEY (environment_binding_digest, active_segment_id),
        UNIQUE (environment_binding_digest, qualification_key)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.formal_history_snapshot (
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        trade_date date NOT NULL,
        cutoff_at timestamptz NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        snapshot_as_of_basis text NOT NULL,
        read_semantics text NOT NULL,
        contains_same_day_t_cmd_changes boolean NOT NULL,
        coverage_status text NOT NULL,
        coverage_enumeration jsonb NOT NULL,
        coverage_items jsonb NOT NULL,
        is_verified_legal_empty boolean,
        origin_kind text NOT NULL,
        parent_snapshot_refs jsonb NOT NULL,
        companion_snapshot_refs jsonb NOT NULL,
        command_refs jsonb NOT NULL,
        authorization_refs jsonb NOT NULL,
        run_manifest_ref text,
        seed_provenance jsonb NOT NULL,
        records jsonb NOT NULL,
        historical_records jsonb NOT NULL,
        same_day_role_changes jsonb NOT NULL,
        same_day_role_cmd_change_refs jsonb NOT NULL,
        isolated_unconfirmed_candidates jsonb NOT NULL,
        candidate_channel_status jsonb NOT NULL,
        diagnostics jsonb NOT NULL,
        content_digest text NOT NULL,
        digest_schema_version text NOT NULL,
        read_status text NOT NULL,
        PRIMARY KEY (environment_binding_digest, snapshot_domain,
                     snapshot_version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.snapshot_version_registry (
        registry_entry_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        trade_date date NOT NULL,
        snapshot_as_of_basis text NOT NULL,
        revision int NOT NULL,
        snapshot_version text NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        assembled_at timestamptz NOT NULL,
        coverage_status text NOT NULL,
        is_verified_legal_empty boolean,
        content_digest text NOT NULL,
        companion_refs jsonb NOT NULL,
        origin_kind text NOT NULL,
        authorization_ref text
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.publication_set_ledger (
        publication_set_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_group_id text,
        command_ids jsonb NOT NULL,
        produced_snapshot_refs jsonb NOT NULL,
        ledger_event_refs jsonb NOT NULL,
        companion_bindings jsonb NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        publication_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.cmd_manifest (
        manifest_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_ids jsonb NOT NULL,
        command_group_id text,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        origin_kind text NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        cutoff_at timestamptz NOT NULL,
        snapshot_as_of_basis text NOT NULL,
        coverage_enumeration_ref text,
        coverage_items_digest text,
        command_refs jsonb NOT NULL,
        approval_refs jsonb NOT NULL,
        companion_refs jsonb NOT NULL,
        run_manifest_ref text,
        snapshot_content_digest text NOT NULL,
        manifest_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.intermediate_state_registration (
        intermediate_state_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        state_kind text NOT NULL,
        mainline_id text,
        identity_cycle_id text,
        origin_command_ref text,
        origin_correction_command_ref text,
        lineage_root_command_ref text,
        related_event_refs jsonb NOT NULL,
        affected_consumer_scopes jsonb NOT NULL,
        release_condition jsonb NOT NULL,
        created_at timestamptz NOT NULL,
        registration_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.intermediate_state_release_event (
        release_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        intermediate_state_ref text NOT NULL,
        release_command_ref text,
        release_condition_met boolean NOT NULL,
        released_at timestamptz NOT NULL,
        release_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.command_audit_ledger (
        audit_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_id text NOT NULL UNIQUE,
        command_group_id text,
        executor_principal_id text NOT NULL,
        executor_principal_kind text NOT NULL,
        executor_verified_identity_ref text NOT NULL,
        command_kind text NOT NULL,
        target_domain text NOT NULL,
        target_identity_key jsonb NOT NULL,
        command_digest text NOT NULL,
        proposal_ref text NOT NULL,
        proposal_version text NOT NULL,
        proposal_digest text NOT NULL,
        review_mode text NOT NULL,
        review_ref text,
        owner_principal_id text NOT NULL,
        owner_principal_kind text NOT NULL,
        owner_verified_identity_ref text NOT NULL,
        approval_ref text NOT NULL,
        approved_at timestamptz NOT NULL,
        business_effective_date date NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        reason_ref text NOT NULL,
        known_prior_command_refs jsonb NOT NULL,
        prior_applied_dependency_refs jsonb NOT NULL,
        before_snapshot_refs jsonb NOT NULL,
        after_snapshot_refs jsonb NOT NULL,
        publication_set_ref text NOT NULL,
        in_tx_readback_checklist_digest text NOT NULL,
        corrected_command_ref text,
        audit_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.stop_registry (
        stop_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        controller_principal_id text NOT NULL,
        controller_principal_kind text NOT NULL,
        controller_verified_identity_ref text NOT NULL,
        stop_scope text NOT NULL,
        target_domain text,
        stop_reason text NOT NULL,
        failed_audit_ref text,
        stopped_at timestamptz NOT NULL,
        stop_digest text NOT NULL,
        CONSTRAINT stop_registry_scope_shape CHECK (
            (stop_scope = 'DOMAIN_WRITE_PATH'
             AND target_domain IS NOT NULL)
            OR (stop_scope = 'ENVIRONMENT_WRITE_PATH'
                AND target_domain IS NULL))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.stop_release_event (
        release_event_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        stop_event_ref text NOT NULL UNIQUE,
        controller_principal_id text NOT NULL,
        controller_principal_kind text NOT NULL,
        controller_verified_identity_ref text NOT NULL,
        release_reason_ref text NOT NULL,
        released_at timestamptz NOT NULL,
        release_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.applied_command_receipt (
        receipt_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        command_id text NOT NULL,
        command_group_id text,
        execution_idempotency_key text NOT NULL,
        approval_ref text NOT NULL,
        command_digest text NOT NULL,
        cmd_applied_at timestamptz NOT NULL,
        publication_set_ref text,
        after_snapshot_refs jsonb NOT NULL,
        establish_key_bindings jsonb NOT NULL,
        in_tx_readback_checklist_digest text NOT NULL,
        approved_effect_snapshot_digest text NOT NULL,
        receipt_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.post_commit_readback_record (
        readback_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        readback_kind text NOT NULL,
        target_domain text NOT NULL,
        receipt_ref text,
        publication_set_ref text,
        production_result_set_ref text,
        consumer_principal_id text NOT NULL,
        consumer_principal_kind text NOT NULL,
        consumer_verified_identity_ref text NOT NULL,
        snapshot_refs jsonb NOT NULL,
        verified_ledger_as_of timestamptz NOT NULL,
        verified_ledger_event_refs jsonb NOT NULL,
        reduction_preview_digest text,
        readback_status text NOT NULL,
        diagnostics jsonb NOT NULL,
        verified_at timestamptz NOT NULL,
        record_digest text NOT NULL,
        UNIQUE (environment_binding_digest, production_result_set_ref,
                target_domain)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.rw_observation_manifest_ledger (
        rw_manifest_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        trade_date date NOT NULL,
        source_e2_trade_date date NOT NULL,
        source_e2_result_ref text,
        source_e2_result_digest text,
        parent_observation_snapshot_ref text,
        trading_calendar_ref text NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        authorization_ref text,
        authorization_digest text,
        builder_principal_id text NOT NULL,
        builder_principal_kind text NOT NULL,
        builder_verified_identity_ref text NOT NULL,
        created_at timestamptz NOT NULL,
        manifest_digest text NOT NULL,
        UNIQUE (environment_binding_digest, authorization_ref)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.observation_snapshot (
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        trade_date date NOT NULL,
        source_e2_trade_date date NOT NULL,
        ledger_as_of timestamptz NOT NULL,
        produced_at timestamptz NOT NULL,
        cutoff_at timestamptz NOT NULL,
        snapshot_as_of_basis text NOT NULL,
        contains_same_day_t_cmd_changes boolean NOT NULL,
        read_status text NOT NULL,
        rw_manifest_ref text,
        authorization_ref text,
        source_e2_result_ref text,
        source_e2_result_digest text,
        parent_observation_snapshot_ref text,
        trading_calendar_ref text NOT NULL,
        producer_principal_id text NOT NULL,
        producer_principal_kind text NOT NULL,
        producer_verified_identity_ref text NOT NULL,
        coverage_enumeration jsonb NOT NULL,
        coverage_items jsonb NOT NULL,
        coverage_status text NOT NULL,
        is_verified_legal_empty boolean NOT NULL,
        records jsonb NOT NULL,
        record_source jsonb NOT NULL,
        diagnostics jsonb NOT NULL,
        content_digest text NOT NULL,
        PRIMARY KEY (environment_binding_digest, snapshot_domain,
                     snapshot_version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.audit_access_record (
        audit_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        occurred_at timestamptz NOT NULL,
        run_id text NOT NULL,
        correlation_id text NOT NULL,
        verified_caller_principal_id text,
        declared_caller_id text NOT NULL,
        declared_producer_module text,
        execution_mode text NOT NULL,
        operation_channel text NOT NULL,
        target_asset_key text NOT NULL,
        auth_decision text NOT NULL,
        deny_reason_code text,
        UNIQUE (environment_binding_digest, audit_id)
    )
    """,
)

_ISO_DDL = (
    """
    CREATE SCHEMA IF NOT EXISTS cmd_iso
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_iso.temp_asset_fixture (
        fixture_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        snapshot_domain text NOT NULL,
        payload jsonb NOT NULL,
        fixture_digest text NOT NULL
    )
    """,
)

# SS8.2 no-attempt fractal unique binding (S3-REG-15).
_FAA_FRACTAL_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_faa_no_attempt_fractal
  ON cmd_core.failed_attempt_audit_ledger
     (environment_binding_digest, command_id, failure_code, request_ref)
  WHERE attempt_id IS NULL AND command_id IS NOT NULL
"""

# Audit fix B-01: the former _SPA_MANIFEST_SQL backfill (UPDATE spa
# SET manifest_digest = command_digest) is removed and the
# S3-REG-21 backfill doctrine is abolished.  SS6.8 gives
# snapshot_production_attempt_ledger zero command_id / zero UPDATE:
# the batch-2 DDL now carries manifest_ref / manifest_digest as
# NOT NULL physical columns and every fixture writes its own
# manifest values at insert time.  The spre terminal partial unique
# index (SS5.2 / SS6.8.2) is created here, after the table exists.
_SPRE_TERMINAL_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_spre_terminal_attempt
  ON cmd_core.snapshot_production_result_event_ledger
      (production_attempt_id)
  WHERE result_status IN ('SUCCEEDED', 'BLOCKED', 'FAILED')
"""

# SS7.10 / AC-06 (slice-4 segment 3): one PostCommitReadbackRecord per
# (environment, publication_set_ref, target_domain) on the command path
# (production_result_set_ref is NULL on the command path, so the table
# UNIQUE on production_result_set_ref alone does not guard command
# duplicates).  Also align reduction_preview_digest (NULL required for
# SNAPSHOT_READBACK, non-NULL required for LEDGER_ONLY_READBACK) and
# is_verified_legal_empty (NULL for non-COMPLETE) on already-deployed
# isolated databases with zero UPDATE / zero mutation of immutable rows.
_PCR_COMMAND_DOMAIN_INDEX_SQL = """
CREATE UNIQUE INDEX IF NOT EXISTS uq_pcr_env_pubset_domain
  ON cmd_core.post_commit_readback_record
      (environment_binding_digest, publication_set_ref, target_domain)
  WHERE publication_set_ref IS NOT NULL
"""

_SLICE4_SEG3_NULLABILITY_SQL = (
    """
    ALTER TABLE cmd_core.post_commit_readback_record
      ALTER COLUMN reduction_preview_digest DROP NOT NULL
    """,
    """
    ALTER TABLE cmd_core.formal_history_snapshot
      ALTER COLUMN is_verified_legal_empty DROP NOT NULL
    """,
    """
    ALTER TABLE cmd_core.snapshot_version_registry
      ALTER COLUMN is_verified_legal_empty DROP NOT NULL
    """,
)


# ---------------------------------------------------------------------------
# Policies.  Explicit SS4.4.2 SQL is embedded verbatim (item 4
# qtae/crel, item 5 grel/audit-access/run-authorization, item 3
# formal_history_snapshot instance); the rest are item-7 template
# instantiations per the item-8 closure matrix.
# ---------------------------------------------------------------------------


def _tpl_ins_single(table, id_col, kind_col, ref_col, actor):
    return f"""
CREATE POLICY {table}_insert_policy ON cmd_core.{table}
  FOR INSERT WITH CHECK (
  cmd_sec.verify_current_principal(
    {table}.environment_binding_digest,
    {table}.{id_col},
    {table}.{kind_col},
    {table}.{ref_col},
    ARRAY['{actor}']
  )
)"""


def _tpl_ins_role(table, actors):
    arr = ", ".join(f"'{a}'" for a in actors)
    return f"""
CREATE POLICY {table}_insert_policy ON cmd_core.{table}
  FOR INSERT WITH CHECK (
  cmd_sec.verify_current_principal_role(
    {table}.environment_binding_digest,
    ARRAY[{arr}]
  )
)"""


def _tpl_ins_prod_kind(table):
    return f"""
CREATE POLICY {table}_insert_policy ON cmd_core.{table}
  FOR INSERT WITH CHECK (
  ({table}.production_kind IN ('DERIVATION', 'INITIALIZATION')
    AND cmd_sec.verify_current_principal(
          {table}.environment_binding_digest, {table}.actor_principal_id,
          {table}.actor_principal_kind, {table}.actor_verified_identity_ref,
          ARRAY['CMD_EXECUTOR']
        ))
  OR
  ({table}.production_kind = 'RW_OBSERVATION'
    AND cmd_sec.verify_current_principal(
          {table}.environment_binding_digest, {table}.actor_principal_id,
          {table}.actor_principal_kind, {table}.actor_verified_identity_ref,
          ARRAY['RW_OBSERVATION_PRODUCER']
        ))
)"""


def _tpl_sel_role(table, readers):
    arr = ", ".join(f"'{r}'" for r in readers)
    return f"""
CREATE POLICY {table}_select_policy ON cmd_core.{table}
  FOR SELECT USING (
  cmd_sec.verify_current_principal_role(
    {table}.environment_binding_digest,
    ARRAY[{arr}]
  )
)"""


def _tpl_sel_self_or_role(table, full_readers):
    arr = ", ".join(f"'{r}'" for r in full_readers)
    return f"""
CREATE POLICY {table}_select_policy ON cmd_core.{table}
  FOR SELECT USING (
  cmd_sec.verify_current_principal_role(
    {table}.environment_binding_digest,
    ARRAY[{arr}]
  )
  OR ({table}.production_kind = 'RW_OBSERVATION'
      AND cmd_sec.verify_current_principal(
            {table}.environment_binding_digest, {table}.actor_principal_id,
            {table}.actor_principal_kind, {table}.actor_verified_identity_ref,
            ARRAY['RW_OBSERVATION_PRODUCER']
          ))
)"""


def _tpl_sel_domain(table, bypass_kinds):
    arr = ", ".join(f"'{b}'" for b in bypass_kinds)
    return f"""
CREATE POLICY {table}_select_policy
  ON cmd_core.{table}
  FOR SELECT
  USING (
    current_user = 'cmd_rls_func_owner'
    OR cmd_sec.verify_current_principal_domain_read(
         {table}.environment_binding_digest,
         {table}.snapshot_domain,
         ARRAY[{arr}]
       )
  )"""


def _tpl_all_role(table, actor):
    return f"""
CREATE POLICY {table}_write_policy ON cmd_core.{table} FOR ALL
  USING (
    cmd_sec.verify_current_principal_role(
      {table}.environment_binding_digest,
      ARRAY['{actor}']
    )
  )
  WITH CHECK (
    cmd_sec.verify_current_principal_role(
      {table}.environment_binding_digest,
      ARRAY['{actor}']
    )
  )"""


_FIVE_READERS = (
    "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
    "CMD_EXECUTOR", "CMD_AUDIT_READER")

_EXPLICIT_POLICIES_SQL = (
    # SS4.4.2 item 4: qtae_insert_policy (verbatim).
    """
CREATE POLICY qtae_insert_policy
  ON cmd_core.queue_theme_assignment_event_ledger
  FOR INSERT
  WITH CHECK (
    cmd_sec.verify_current_principal(
      queue_theme_assignment_event_ledger.environment_binding_digest,
      queue_theme_assignment_event_ledger.analyst_principal_id,
      queue_theme_assignment_event_ledger.analyst_principal_kind,
      queue_theme_assignment_event_ledger.analyst_verified_identity_ref,
      ARRAY['ANALYST_REVIEWER']
    )
    AND EXISTS (
      SELECT 1 FROM cmd_core.queue_judgment_record qjr
      WHERE qjr.judgment_record_id = queue_theme_assignment_event_ledger.judgment_record_ref
        AND qjr.environment_binding_digest = queue_theme_assignment_event_ledger.environment_binding_digest
    )
  )""",
    # SS4.4.2 item 4: crel_insert_policy (verbatim).
    """
CREATE POLICY crel_insert_policy
  ON cmd_core.catchup_registration_event_ledger
  FOR INSERT
  WITH CHECK (
    EXISTS (
      SELECT 1 FROM cmd_core.catchup_plan_ledger cp
      WHERE cp.catchup_plan_id = catchup_registration_event_ledger.catchup_plan_id
        AND cp.environment_binding_digest = catchup_registration_event_ledger.environment_binding_digest
    )
    AND (
      (catchup_registration_event_ledger.event_kind = 'REGISTERED'
        AND catchup_registration_event_ledger.reason_code = 'CATCHUP_REGISTERED_SHAPE_ONLY'
        AND cmd_sec.verify_current_principal(
              catchup_registration_event_ledger.environment_binding_digest,
              catchup_registration_event_ledger.actor_principal_id,
              catchup_registration_event_ledger.actor_principal_kind,
              catchup_registration_event_ledger.actor_verified_identity_ref,
              ARRAY['CMD_DRAFT_BUILDER']
            ))
      OR
      (catchup_registration_event_ledger.event_kind = 'BLOCKED'
        AND catchup_registration_event_ledger.reason_code IN (
          'CATCHUP_PER_CASE_RULE_UNKNOWN_BLOCKED', 'CATCHUP_EXECUTION_FORBIDDEN_IN_PHASE1A'
        )
        AND cmd_sec.verify_current_principal(
              catchup_registration_event_ledger.environment_binding_digest,
              catchup_registration_event_ledger.actor_principal_id,
              catchup_registration_event_ledger.actor_principal_kind,
              catchup_registration_event_ledger.actor_verified_identity_ref,
              ARRAY['CMD_EXECUTOR']
            ))
      OR
      (catchup_registration_event_ledger.event_kind = 'WITHDRAWN'
        AND catchup_registration_event_ledger.reason_code = 'CATCHUP_WITHDRAWN_BY_OWNER'
        AND cmd_sec.verify_current_principal(
              catchup_registration_event_ledger.environment_binding_digest,
              catchup_registration_event_ledger.actor_principal_id,
              catchup_registration_event_ledger.actor_principal_kind,
              catchup_registration_event_ledger.actor_verified_identity_ref,
              ARRAY['OWNER_APPROVER']
            ))
    )
  )""",
    # SS4.4.2 item 5 (SS3.13.1 carrier): group_reconciliation_insert_policy
    # and group_reconciliation_select_policy (verbatim).
    """
CREATE POLICY group_reconciliation_insert_policy
  ON cmd_core.group_reconciliation_event_ledger
  FOR INSERT
  WITH CHECK (
    cmd_sec.verify_group_exists(
      group_reconciliation_event_ledger.environment_binding_digest,
      group_reconciliation_event_ledger.command_group_id,
      group_reconciliation_event_ledger.group_digest
    )
    AND (
      (group_reconciliation_event_ledger.reconciliation_event_kind IN ('RECONCILIATION_STARTED', 'RECONCILIATION_CONFIRMED_ALL_APPLIED')
        AND cmd_sec.verify_current_principal(
              group_reconciliation_event_ledger.environment_binding_digest,
              group_reconciliation_event_ledger.actor_principal_id,
              group_reconciliation_event_ledger.actor_principal_kind,
              group_reconciliation_event_ledger.actor_verified_identity_ref,
              ARRAY['CMD_EXECUTOR']
            ))
      OR
      (group_reconciliation_event_ledger.reconciliation_event_kind IN (
          'RECONCILIATION_STARTED',
          'RECONCILIATION_CONFIRMED_NONE_APPLIED',
          'RECONCILIATION_CONFIRMED_PARTIAL_CONFLICT'
        )
        AND cmd_sec.verify_current_principal(
              group_reconciliation_event_ledger.environment_binding_digest,
              group_reconciliation_event_ledger.actor_principal_id,
              group_reconciliation_event_ledger.actor_principal_kind,
              group_reconciliation_event_ledger.actor_verified_identity_ref,
              ARRAY['CMD_FAILURE_AUDITOR']
            ))
    )
  )""",
    """
CREATE POLICY group_reconciliation_select_policy
  ON cmd_core.group_reconciliation_event_ledger
  FOR SELECT
  USING (
    cmd_sec.verify_current_principal_role(
      group_reconciliation_event_ledger.environment_binding_digest,
      ARRAY['CMD_EXECUTOR','CMD_FAILURE_AUDITOR','OWNER_APPROVER','CMD_AUDIT_READER','CMD_STOP_CONTROLLER']
    )
  )""",
    # SS4.4.2 item 5: audit_access_record_insert_policy (verbatim).
    """
CREATE POLICY audit_access_record_insert_policy
  ON cmd_core.audit_access_record
  FOR INSERT
  WITH CHECK (
    cmd_sec.verify_current_principal_role(
      audit_access_record.environment_binding_digest,
      ARRAY['M12_CONSUMER_READER']
    )
    AND (
      audit_access_record.verified_caller_principal_id IS NULL
      OR cmd_sec.verify_current_principal(
           audit_access_record.environment_binding_digest,
           audit_access_record.verified_caller_principal_id,
           'M12_CONSUMER_READER',
           (SELECT tir.identity_registration_id
              FROM cmd_core.trusted_identity_registration tir
             WHERE tir.db_role_name = session_user
               AND tir.environment_binding_digest = audit_access_record.environment_binding_digest
             LIMIT 1),
           ARRAY['M12_CONSUMER_READER']
         )
    )
  )""",
    # SS4.4.2 item 5: audit_access_record_select_policy (verbatim).
    """
CREATE POLICY audit_access_record_select_policy
  ON cmd_core.audit_access_record
  FOR SELECT
  USING (
    current_user = 'cmd_rls_func_owner'
    OR cmd_sec.verify_current_principal_role(
         audit_access_record.environment_binding_digest,
         ARRAY['CMD_AUDIT_READER', 'OWNER_APPROVER']
       )
  )""",
    # SS4.4.2 item 5: run_authorization_registration_select_policy
    # (verbatim).
    """
CREATE POLICY run_authorization_registration_select_policy
  ON cmd_core.run_authorization_registration
  FOR SELECT
  USING (
    current_user = 'cmd_rls_func_owner'
    OR cmd_sec.verify_current_principal_role(
         run_authorization_registration.environment_binding_digest,
         ARRAY['CMD_DRAFT_BUILDER', 'CMD_RUN_AUTHORIZER', 'CMD_EXECUTOR', 'CMD_AUDIT_READER']
       )
    OR (run_authorization_registration.authorization_kind = 'RW_OBSERVATION_AUTHORIZATION'
        AND cmd_sec.verify_current_principal_role(
              run_authorization_registration.environment_binding_digest,
              ARRAY['RW_OBSERVATION_PRODUCER']
            ))
    OR (run_authorization_registration.authorization_kind = 'JOINT_CONSUMPTION_TEMPORAL_AUTHORIZATION'
        AND cmd_sec.verify_current_principal_role(
              run_authorization_registration.environment_binding_digest,
              ARRAY['M12_CONSUMER_READER']
            ))
  )""",
    # SS4.4.2 item 6: spre_insert_policy (verbatim; merged
    # delivery B, S3-REG-08).  The auditor branch's EXISTS over
    # snapshot_production_attempt_ledger references its
    # manifest_digest column, a NOT NULL physical column of the
    # SS6.8.1 table shape (audit fix B-01).
    """
CREATE POLICY spre_insert_policy
  ON cmd_core.snapshot_production_result_event_ledger
  FOR INSERT
  WITH CHECK (
    (((snapshot_production_result_event_ledger.production_kind IN ('DERIVATION', 'INITIALIZATION')
       AND cmd_sec.verify_current_principal(
             snapshot_production_result_event_ledger.environment_binding_digest,
             snapshot_production_result_event_ledger.recorded_by_principal_id,
             snapshot_production_result_event_ledger.recorded_by_principal_kind,
             snapshot_production_result_event_ledger.recorded_by_verified_identity_ref,
             ARRAY['CMD_EXECUTOR']
           ))
      OR
      (snapshot_production_result_event_ledger.production_kind = 'RW_OBSERVATION'
       AND cmd_sec.verify_current_principal(
             snapshot_production_result_event_ledger.environment_binding_digest,
             snapshot_production_result_event_ledger.recorded_by_principal_id,
             snapshot_production_result_event_ledger.recorded_by_principal_kind,
             snapshot_production_result_event_ledger.recorded_by_verified_identity_ref,
             ARRAY['RW_OBSERVATION_PRODUCER']
           )))
     AND snapshot_production_result_event_ledger.result_status IN ('SUCCEEDED', 'COMMIT_UNKNOWN')
     AND snapshot_production_result_event_ledger.recorded_by_principal_id = snapshot_production_result_event_ledger.actor_principal_id
     AND snapshot_production_result_event_ledger.recorded_by_principal_kind = snapshot_production_result_event_ledger.actor_principal_kind
     AND snapshot_production_result_event_ledger.recorded_by_verified_identity_ref = snapshot_production_result_event_ledger.actor_verified_identity_ref
     AND (
       (snapshot_production_result_event_ledger.result_status = 'SUCCEEDED'
         AND snapshot_production_result_event_ledger.result_set_ref IS NOT NULL
         AND snapshot_production_result_event_ledger.failure_audit_ref IS NULL)
       OR
       (snapshot_production_result_event_ledger.result_status = 'COMMIT_UNKNOWN'
         AND snapshot_production_result_event_ledger.result_set_ref IS NULL
         AND snapshot_production_result_event_ledger.failure_audit_ref IS NULL)
     ))
    OR
    (cmd_sec.verify_current_principal(
       snapshot_production_result_event_ledger.environment_binding_digest,
       snapshot_production_result_event_ledger.recorded_by_principal_id,
       snapshot_production_result_event_ledger.recorded_by_principal_kind,
       snapshot_production_result_event_ledger.recorded_by_verified_identity_ref,
       ARRAY['CMD_FAILURE_AUDITOR']
     )
     AND snapshot_production_result_event_ledger.result_status IN ('BLOCKED', 'FAILED')
     AND snapshot_production_result_event_ledger.result_set_ref IS NULL
     AND snapshot_production_result_event_ledger.failure_audit_ref IS NOT NULL
     AND EXISTS (
       SELECT 1 FROM cmd_core.snapshot_production_attempt_ledger satt
       WHERE satt.production_attempt_id = snapshot_production_result_event_ledger.production_attempt_id
         AND satt.production_kind = snapshot_production_result_event_ledger.production_kind
         AND satt.manifest_digest = snapshot_production_result_event_ledger.manifest_digest
         AND satt.environment_binding_digest = snapshot_production_result_event_ledger.environment_binding_digest
         AND satt.actor_principal_id = snapshot_production_result_event_ledger.actor_principal_id
         AND satt.actor_principal_kind = snapshot_production_result_event_ledger.actor_principal_kind
         AND satt.actor_verified_identity_ref = snapshot_production_result_event_ledger.actor_verified_identity_ref
     )
     AND EXISTS (
       SELECT 1 FROM cmd_core.failed_attempt_audit_ledger faa
       WHERE faa.failed_audit_id = snapshot_production_result_event_ledger.failure_audit_ref
         AND faa.attempt_id = snapshot_production_result_event_ledger.production_attempt_id
         AND faa.attempt_kind = 'PRODUCTION_ATTEMPT'
         AND faa.environment_binding_digest = snapshot_production_result_event_ledger.environment_binding_digest
         AND faa.rollback_confirmed IS TRUE
         AND faa.failure_outcome = snapshot_production_result_event_ledger.result_status
     ))
  )""",
)

_TEMPLATE_POLICIES_SQL = (
    _tpl_ins_single("group_proposal_registration",
                    "builder_principal_id", "builder_principal_kind",
                    "builder_verified_identity_ref", "CMD_DRAFT_BUILDER"),
    _tpl_sel_role("group_proposal_registration", _FIVE_READERS),
    _tpl_ins_role("queue_theme_registration",
                  ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER")),
    _tpl_sel_role("queue_theme_registration", _FIVE_READERS),
    _tpl_ins_single("queue_judgment_record",
                    "analyst_principal_id", "analyst_principal_kind",
                    "analyst_verified_identity_ref", "ANALYST_REVIEWER"),
    _tpl_sel_role("queue_judgment_record", _FIVE_READERS),
    _tpl_sel_role("queue_theme_assignment_event_ledger", _FIVE_READERS),
    # CatchupPlanLedger: TPL-INS-SINGLE has no actor column to bind
    # on the SS2.12.1 DTO; TPL-INS-ROLE shape (S3-REG-12).
    _tpl_ins_role("catchup_plan_ledger", ("CMD_DRAFT_BUILDER",)),
    _tpl_sel_role("catchup_plan_ledger", _FIVE_READERS),
    _tpl_sel_role("catchup_registration_event_ledger", _FIVE_READERS),
    _tpl_ins_single("run_authorization_registration",
                    "authorizer_principal_id", "authorizer_principal_kind",
                    "authorizer_verified_identity_ref",
                    "CMD_RUN_AUTHORIZER"),
    _tpl_ins_single("run_manifest_ledger",
                    "builder_principal_id", "builder_principal_kind",
                    "builder_verified_identity_ref", "CMD_DRAFT_BUILDER"),
    _tpl_sel_role("run_manifest_ledger",
                  ("CMD_DRAFT_BUILDER", "CMD_RUN_AUTHORIZER",
                   "CMD_EXECUTOR", "M12_CONSUMER_READER",
                   "CMD_AUDIT_READER")),
    _tpl_ins_single("initialization_authorization_registration",
                    "authorizer_principal_id", "authorizer_principal_kind",
                    "authorizer_verified_identity_ref",
                    "CMD_INITIALIZATION_AUTHORIZER"),
    _tpl_sel_role("initialization_authorization_registration",
                  ("CMD_DRAFT_BUILDER", "CMD_INITIALIZATION_AUTHORIZER",
                   "CMD_EXECUTOR", "CMD_AUDIT_READER")),
    _tpl_ins_single("initialization_manifest_ledger",
                    "builder_principal_id", "builder_principal_kind",
                    "builder_verified_identity_ref", "CMD_DRAFT_BUILDER"),
    _tpl_sel_role("initialization_manifest_ledger",
                  ("CMD_DRAFT_BUILDER", "CMD_INITIALIZATION_AUTHORIZER",
                   "CMD_EXECUTOR", "M12_CONSUMER_READER",
                   "CMD_AUDIT_READER")),
    # snapshot_production_result_event_ledger: the SELECT policy
    # lands here; spre_insert_policy (SS4.4.2 item 6 verbatim)
    # joins _EXPLICIT_POLICIES_SQL with merged delivery B
    # (S3-REG-08).
    _tpl_sel_self_or_role(
        "snapshot_production_result_event_ledger",
        ("CMD_EXECUTOR", "CMD_RUN_AUTHORIZER",
         "CMD_INITIALIZATION_AUTHORIZER", "CMD_FAILURE_AUDITOR",
         "CMD_AUDIT_READER")),
    _tpl_ins_role("snapshot_production_registration", ("CMD_EXECUTOR",)),
    _tpl_sel_role("snapshot_production_registration",
                  ("CMD_DRAFT_BUILDER", "CMD_EXECUTOR",
                   "CMD_RUN_AUTHORIZER", "CMD_INITIALIZATION_AUTHORIZER",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_role("snapshot_production_result_set_ledger",
                  ("CMD_EXECUTOR",)),
    _tpl_sel_role("snapshot_production_result_set_ledger",
                  ("CMD_DRAFT_BUILDER", "CMD_EXECUTOR",
                   "CMD_RUN_AUTHORIZER", "CMD_INITIALIZATION_AUTHORIZER",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_prod_kind("snapshot_production_audit_ledger"),
    _tpl_sel_self_or_role(
        "snapshot_production_audit_ledger",
        ("CMD_EXECUTOR", "CMD_RUN_AUTHORIZER",
         "CMD_INITIALIZATION_AUTHORIZER", "M12_CONSUMER_READER",
         "CMD_AUDIT_READER")),
    _tpl_ins_single("command_ledger",
                    "executor_principal_id", "executor_principal_kind",
                    "executor_verified_identity_ref", "CMD_EXECUTOR"),
    _tpl_sel_role("command_ledger",
                  ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER",
                   "OWNER_APPROVER", "CMD_RUN_AUTHORIZER",
                   "CMD_INITIALIZATION_AUTHORIZER", "CMD_EXECUTOR",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_role("domain_event_ledger", ("CMD_EXECUTOR",)),
    _tpl_sel_domain("domain_event_ledger",
                    ("CMD_EXECUTOR", "CMD_AUDIT_READER")),
    _tpl_all_role("active_pool_segment_projection", "CMD_EXECUTOR"),
    _tpl_sel_role("active_pool_segment_projection",
                  ("CMD_DRAFT_BUILDER", "CMD_EXECUTOR",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_role("formal_history_snapshot", ("CMD_EXECUTOR",)),
    _tpl_sel_domain("formal_history_snapshot",
                    ("CMD_EXECUTOR", "CMD_AUDIT_READER")),
    _tpl_ins_role("snapshot_version_registry", ("CMD_EXECUTOR",)),
    _tpl_sel_domain("snapshot_version_registry",
                    ("CMD_EXECUTOR", "CMD_AUDIT_READER")),
    _tpl_ins_role("publication_set_ledger", ("CMD_EXECUTOR",)),
    _tpl_sel_role("publication_set_ledger",
                  ("CMD_DRAFT_BUILDER", "CMD_EXECUTOR",
                   "M12_CONSUMER_READER", "OWNER_APPROVER",
                   "CMD_AUDIT_READER")),
    _tpl_ins_role("cmd_manifest", ("CMD_EXECUTOR",)),
    _tpl_sel_role("cmd_manifest",
                  ("CMD_DRAFT_BUILDER", "CMD_RUN_AUTHORIZER",
                   "CMD_INITIALIZATION_AUTHORIZER", "CMD_EXECUTOR",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_role("intermediate_state_registration", ("CMD_EXECUTOR",)),
    _tpl_sel_role("intermediate_state_registration",
                  ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER",
                   "OWNER_APPROVER", "CMD_EXECUTOR",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_role("intermediate_state_release_event", ("CMD_EXECUTOR",)),
    _tpl_sel_role("intermediate_state_release_event",
                  ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER",
                   "OWNER_APPROVER", "CMD_EXECUTOR",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_single("command_audit_ledger",
                    "executor_principal_id", "executor_principal_kind",
                    "executor_verified_identity_ref", "CMD_EXECUTOR"),
    _tpl_sel_role("command_audit_ledger",
                  ("CMD_EXECUTOR", "OWNER_APPROVER",
                   "M12_CONSUMER_READER", "CMD_AUDIT_READER")),
    _tpl_ins_single("stop_registry",
                    "controller_principal_id", "controller_principal_kind",
                    "controller_verified_identity_ref",
                    "CMD_STOP_CONTROLLER"),
    _tpl_sel_role("stop_registry",
                  ("CMD_DRAFT_BUILDER", "CMD_RUN_AUTHORIZER",
                   "CMD_INITIALIZATION_AUTHORIZER", "CMD_EXECUTOR",
                   "RW_OBSERVATION_PRODUCER", "CMD_STOP_CONTROLLER",
                   "CMD_AUDIT_READER", "M12_CONSUMER_READER")),
    _tpl_ins_single("stop_release_event",
                    "controller_principal_id", "controller_principal_kind",
                    "controller_verified_identity_ref",
                    "CMD_STOP_CONTROLLER"),
    _tpl_sel_role("stop_release_event",
                  ("CMD_DRAFT_BUILDER", "CMD_RUN_AUTHORIZER",
                   "CMD_INITIALIZATION_AUTHORIZER", "CMD_EXECUTOR",
                   "RW_OBSERVATION_PRODUCER", "CMD_STOP_CONTROLLER",
                   "CMD_AUDIT_READER", "M12_CONSUMER_READER")),
    _tpl_ins_role("applied_command_receipt", ("CMD_EXECUTOR",)),
    _tpl_sel_role("applied_command_receipt",
                  ("CMD_DRAFT_BUILDER", "CMD_EXECUTOR", "OWNER_APPROVER",
                   "CMD_AUDIT_READER", "M12_CONSUMER_READER")),
    _tpl_ins_role("post_commit_readback_record",
                  ("M12_CONSUMER_READER",)),
    _tpl_sel_role("post_commit_readback_record",
                  ("CMD_DRAFT_BUILDER", "CMD_RUN_AUTHORIZER",
                   "CMD_INITIALIZATION_AUTHORIZER", "CMD_EXECUTOR",
                   "OWNER_APPROVER", "CMD_AUDIT_READER",
                   "M12_CONSUMER_READER")),
    _tpl_ins_single("rw_observation_manifest_ledger",
                    "builder_principal_id", "builder_principal_kind",
                    "builder_verified_identity_ref", "CMD_DRAFT_BUILDER"),
    _tpl_sel_role("rw_observation_manifest_ledger",
                  ("CMD_DRAFT_BUILDER", "RW_OBSERVATION_PRODUCER",
                   "CMD_EXECUTOR", "M12_CONSUMER_READER",
                   "CMD_AUDIT_READER")),
    _tpl_ins_role("observation_snapshot", ("RW_OBSERVATION_PRODUCER",)),
    _tpl_sel_domain("observation_snapshot",
                    ("RW_OBSERVATION_PRODUCER", "CMD_RUN_AUTHORIZER",
                     "CMD_EXECUTOR", "CMD_AUDIT_READER")),
)

_ISO_POLICIES_SQL = (
    # TPL-ISOLATED-ONLY (SS4.4.2 item 7), verbatim shape.
    """
CREATE POLICY isolated_temp_asset_insert_policy ON cmd_iso.temp_asset_fixture FOR INSERT WITH CHECK (
  cmd_sec.verify_current_principal_role(temp_asset_fixture.environment_binding_digest, ARRAY['TEMP_ASSET_ASSEMBLER'])
)""",
    """
CREATE POLICY isolated_temp_asset_select_policy ON cmd_iso.temp_asset_fixture FOR SELECT USING (
  cmd_sec.verify_current_principal_role(
    temp_asset_fixture.environment_binding_digest,
    ARRAY['TEMP_ASSET_ASSEMBLER','M12_CONSUMER_READER','CMD_AUDIT_READER']
  )
)""",
)


def _policy_names_and_tables():
    names = {}
    import re as _re
    for sql in _EXPLICIT_POLICIES_SQL + _TEMPLATE_POLICIES_SQL:
        m = _re.search(r"CREATE POLICY (\w+)\s+ON cmd_core\.(\w+)", sql)
        names[m.group(1)] = m.group(2)
    return names


_POLICY_TABLE = _policy_names_and_tables()
_POLICY_NAMES = tuple(_POLICY_TABLE)
_ISO_POLICY_TABLE = {
    "isolated_temp_asset_insert_policy": ISO_FIXTURE_TABLE,
    "isolated_temp_asset_select_policy": ISO_FIXTURE_TABLE,
}


# ---------------------------------------------------------------------------
# SS8.6 grants: (table, SELECT kinds, INSERT kinds) row by row.
# UPDATE/DELETE/TRUNCATE stay revoked from every group on every
# table except ActivePoolSegmentProjection, where CMD_EXECUTOR
# alone receives INSERT/UPDATE/DELETE (SS8.6 sole exception,
# SS5.0.3 controlled in-lock maintenance).
# ---------------------------------------------------------------------------

_CDB = "CMD_DRAFT_BUILDER"
_AR = "ANALYST_REVIEWER"
_OA = "OWNER_APPROVER"
_CE = "CMD_EXECUTOR"
_CAR = "CMD_AUDIT_READER"
_CRA = "CMD_RUN_AUTHORIZER"
_CIA = "CMD_INITIALIZATION_AUTHORIZER"
_CFA = "CMD_FAILURE_AUDITOR"
_CSC = "CMD_STOP_CONTROLLER"
_CVR = "CMD_VERSION_READER"
_M12 = "M12_CONSUMER_READER"
_RWOP = "RW_OBSERVATION_PRODUCER"
_TEMP = "TEMP_ASSET_ASSEMBLER"
_FIVE = (_CDB, _AR, _OA, _CE, _CAR)

_GRANTS = (
    ("group_proposal_registration", _FIVE, (_CDB,)),
    ("queue_theme_registration", _FIVE, (_CDB, _AR)),
    ("queue_judgment_record", _FIVE, (_AR,)),
    ("queue_theme_assignment_event_ledger", _FIVE, (_AR,)),
    ("catchup_plan_ledger", _FIVE, (_CDB,)),
    ("catchup_registration_event_ledger", _FIVE, (_CDB, _CE, _OA)),
    ("group_reconciliation_event_ledger",
     (_CE, _CFA, _OA, _CAR, _CSC), (_CE, _CFA)),
    ("run_authorization_registration",
     (_CDB, _CRA, _CE, _RWOP, _M12, _CAR), (_CRA,)),
    ("run_manifest_ledger", (_CDB, _CRA, _CE, _M12, _CAR), (_CDB,)),
    ("initialization_authorization_registration",
     (_CDB, _CIA, _CE, _CAR), (_CIA,)),
    ("initialization_manifest_ledger",
     (_CDB, _CIA, _CE, _M12, _CAR), (_CDB,)),
    ("snapshot_production_result_event_ledger",
     (_CE, _RWOP, _CRA, _CIA, _CFA, _CAR), (_CE, _RWOP, _CFA)),
    ("snapshot_production_registration",
     (_CDB, _CE, _CRA, _CIA, _M12, _CAR), (_CE,)),
    ("snapshot_production_result_set_ledger",
     (_CDB, _CE, _CRA, _CIA, _M12, _CAR), (_CE,)),
    ("snapshot_production_audit_ledger",
     (_CE, _RWOP, _CRA, _CIA, _M12, _CAR), (_CE, _RWOP)),
    ("command_ledger",
     (_CDB, _AR, _OA, _CRA, _CIA, _CE, _M12, _CAR), (_CE,)),
    ("domain_event_ledger", (_CDB, _AR, _OA, _CE, _M12, _CAR), (_CE,)),
    ("active_pool_segment_projection",
     (_CDB, _CE, _M12, _CAR), (_CE,)),
    ("formal_history_snapshot",
     (_CDB, _AR, _OA, _CRA, _CIA, _CE, _M12, _CAR), (_CE,)),
    ("snapshot_version_registry",
     (_CDB, _AR, _OA, _CRA, _CIA, _CE, _CVR, _M12, _CAR), (_CE,)),
    ("publication_set_ledger", (_CDB, _CE, _M12, _OA, _CAR), (_CE,)),
    ("cmd_manifest", (_CDB, _CRA, _CIA, _CE, _M12, _CAR), (_CE,)),
    ("intermediate_state_registration",
     (_CDB, _AR, _OA, _CE, _M12, _CAR), (_CE,)),
    ("intermediate_state_release_event",
     (_CDB, _AR, _OA, _CE, _M12, _CAR), (_CE,)),
    ("command_audit_ledger", (_CE, _OA, _M12, _CAR), (_CE,)),
    ("stop_registry",
     (_CDB, _CRA, _CIA, _CE, _RWOP, _CSC, _CAR, _M12), (_CSC,)),
    ("stop_release_event",
     (_CDB, _CRA, _CIA, _CE, _RWOP, _CSC, _CAR, _M12), (_CSC,)),
    ("applied_command_receipt",
     (_CDB, _CE, _OA, _CAR, _M12), (_CE,)),
    ("post_commit_readback_record",
     (_CDB, _CRA, _CIA, _CE, _OA, _CAR, _M12), (_M12,)),
    ("rw_observation_manifest_ledger",
     (_CDB, _RWOP, _CE, _M12, _CAR), (_CDB,)),
    ("observation_snapshot",
     (_RWOP, _CRA, _CDB, _M12, _CE, _CAR), (_RWOP,)),
    ("audit_access_record", (_CAR, _OA), (_M12,)),
)

_ISO_GRANTS_READERS = (_TEMP, _M12, _CAR)


def _grants_sql(env_tag: str = "iso") -> list:
    statements = []
    all_groups = sorted({g for _, g, _ in identity.PRINCIPALS})
    for table in MATRIX_TABLES:
        statements.append(
            f"REVOKE ALL ON TABLE cmd_core.{table} "
            f"FROM {', '.join(all_groups)}, PUBLIC")
    for table, readers, writers in _GRANTS:
        reader_roles = ", ".join(GROUP_OF_KIND[k] for k in readers)
        writer_roles = ", ".join(GROUP_OF_KIND[k] for k in writers)
        statements.append(
            f"GRANT SELECT ON TABLE cmd_core.{table} TO {reader_roles}")
        statements.append(
            f"GRANT INSERT ON TABLE cmd_core.{table} TO {writer_roles}")
    statements.append(
        "GRANT UPDATE, DELETE ON TABLE "
        "cmd_core.active_pool_segment_projection "
        f"TO {GROUP_OF_KIND[_CE]}")
    revoke_tables = ", ".join(
        f"cmd_core.{t}" for t in OWNER_READ_REVOKE_TABLES)
    statements.append(
        f"REVOKE SELECT ON TABLE {revoke_tables} "
        f"FROM cmd_rls_func_owner")
    # TPL-ISOLATED-ONLY schema and table grants (isolated DB only).
    if env_tag == "iso":
        iso_groups = ", ".join(
            GROUP_OF_KIND[k] for k in _ISO_GRANTS_READERS)
        statements.append("REVOKE ALL ON SCHEMA cmd_iso FROM PUBLIC")
        statements.append(
            f"GRANT USAGE ON SCHEMA cmd_iso TO {iso_groups}")
        statements.append(
            f"REVOKE ALL ON TABLE cmd_iso.{ISO_FIXTURE_TABLE} "
            f"FROM {', '.join(all_groups)}, PUBLIC")
        statements.append(
            f"GRANT SELECT ON TABLE cmd_iso.{ISO_FIXTURE_TABLE} "
            f"TO {iso_groups}")
        statements.append(
            f"GRANT INSERT ON TABLE cmd_iso.{ISO_FIXTURE_TABLE} "
            f"TO {GROUP_OF_KIND[_TEMP]}")
    return statements


def iso_policy_drop_sql(env_tag: str) -> tuple[str, ...]:
    """Return fixture policy cleanup only for the isolated form."""
    identity._check_env_tag(env_tag)
    if env_tag != "iso":
        return ()
    return tuple(
        f"DROP POLICY IF EXISTS {name} ON cmd_iso.{ISO_FIXTURE_TABLE}"
        for name in _ISO_POLICY_TABLE)


def deploy_matrix(dbname: str, env_tag: str = "iso") -> dict:
    """Idempotently deploy the merged-A tables, policies and grants
    into a whitelist target database (iso: alphapilot_cmd_iso_*;
    formal: exactly alphapilot_m12) whose batch-1 identity trust
    root and batch-2 domain store are already deployed.  The
    cmd_iso temp-asset fixture is isolated-only and is skipped on
    the formal form."""
    identity.check_deploy_target(dbname, env_tag)
    conn = identity.admin_connection(dbname)
    try:
        with conn.cursor() as cur:
            if env_tag == "iso":
                for statement in _ISO_DDL:
                    cur.execute(statement)
            for statement in _DDL:
                cur.execute(statement)
            cur.execute(_FAA_FRACTAL_INDEX_SQL)
            cur.execute(_SPRE_TERMINAL_INDEX_SQL)
            cur.execute(_PCR_COMMAND_DOMAIN_INDEX_SQL)
            for statement in _SLICE4_SEG3_NULLABILITY_SQL:
                cur.execute(statement)
            for table in MATRIX_TABLES:
                cur.execute(
                    f"ALTER TABLE cmd_core.{table} "
                    f"OWNER TO cmd_table_owner")
                cur.execute(
                    f"ALTER TABLE cmd_core.{table} "
                    f"ENABLE ROW LEVEL SECURITY")
                cur.execute(
                    f"ALTER TABLE cmd_core.{table} "
                    f"FORCE ROW LEVEL SECURITY")
            if env_tag == "iso":
                cur.execute(
                    f"ALTER TABLE cmd_iso.{ISO_FIXTURE_TABLE} "
                    f"OWNER TO cmd_table_owner")
                cur.execute(
                    f"ALTER TABLE cmd_iso.{ISO_FIXTURE_TABLE} "
                    f"ENABLE ROW LEVEL SECURITY")
                cur.execute(
                    f"ALTER TABLE cmd_iso.{ISO_FIXTURE_TABLE} "
                    f"FORCE ROW LEVEL SECURITY")
            for name, table in _POLICY_TABLE.items():
                cur.execute(
                    f"DROP POLICY IF EXISTS {name} ON cmd_core.{table}")
            for statement in iso_policy_drop_sql(env_tag):
                cur.execute(statement)
            for statement in _EXPLICIT_POLICIES_SQL \
                    + _TEMPLATE_POLICIES_SQL:
                cur.execute(statement)
            if env_tag == "iso":
                for statement in _ISO_POLICIES_SQL:
                    cur.execute(statement)
            for statement in _grants_sql(env_tag):
                cur.execute(statement)
            cur.execute(identity.IMMUTABLE_FUNCTION_SQL)
            for statement in identity.immutable_trigger_statements(
                    [t for t in MATRIX_TABLES
                     if t != "active_pool_segment_projection"]):
                cur.execute(statement)
        conn.commit()
    finally:
        conn.close()
    return {
        "tables": len(MATRIX_TABLES) + (1 if env_tag == "iso" else 0),
        "policies": len(_POLICY_NAMES)
        + (len(_ISO_POLICY_TABLE) if env_tag == "iso" else 0),
    }


# ---------------------------------------------------------------------------
# Live fixtures (probe support).  Every fixture row is inserted
# through its design writer's own RLS-checked login session -- never
# through the admin connection.  The admin connection is used only
# to test row existence for idempotent re-runs.  Fixture digests for
# objects without a SS7.4.1 registered key set are sha256 values
# over a fixed label string (S3-REG-09 precedent).
# ---------------------------------------------------------------------------


class MatrixFixtures:
    """The merged-A live fixture chain over the matrix tables."""

    SPP = "system_proposal_producer_01"
    MP = "manual_proposer_01"
    AI_OP = "ai_op_01"
    CDB = "cmd_draft_builder_01"
    AR = "analyst_reviewer_01"
    OA = "owner_approver_01"
    CE = "cmd_executor_01"
    CRA = "cmd_run_authorizer_01"
    CIA = "cmd_initialization_authorizer_01"
    CVR = "cmd_version_reader_01"
    CAR = "cmd_audit_reader_01"
    CFA = "cmd_failure_auditor_01"
    CSC = "cmd_stop_controller_01"
    M12 = "m12_consumer_reader_01"
    RWOP = "rw_observation_producer_01"
    TEMP = "temp_asset_assembler_01"

    KIND_OF = KIND_OF_PID

    def __init__(self, dbname: str, binding, env_tag: str = "iso"):
        # Fixtures are executable evidence for the isolated chain only.
        # Reject the complete object before it can open an admin or role
        # connection; a formal database must never reach fixture/revoke
        # paths even if a caller supplies a forged binding object.
        if env_tag != "iso":
            raise identity.CmdContractError(
                "matrix fixtures are isolated-only; formal is forbidden")
        identity.check_deploy_target(dbname, env_tag)
        if (binding.environment_kind != "ISOLATED"
                or not isinstance(binding.run_scope, str)
                or not binding.run_scope.strip()):
            raise identity.CmdContractError(
                "matrix fixtures require an isolated binding with run_scope")
        self.dbname = dbname
        self.env_tag = env_tag
        self.binding = binding
        self.env = binding.binding_digest
        self.rows: dict = {}

    # -- plumbing ------------------------------------------------------

    def _ref(self, principal_id: str) -> str:
        return identity.registration_id_for(principal_id, self.env_tag)

    def _triple(self, principal_id: str, prefix: str) -> dict:
        return {
            f"{prefix}_principal_id": principal_id,
            f"{prefix}_principal_kind": self.KIND_OF[principal_id],
            f"{prefix}_verified_identity_ref": self._ref(principal_id),
        }

    def _exists(self, schema: str, table: str, key_col: str,
                key: str) -> bool:
        conn = identity.admin_connection(self.dbname)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT count(*) FROM {schema}.{table} "
                    f"WHERE {key_col} = %s", (key,))
                return int(cur.fetchone()[0]) > 0
        finally:
            conn.close()

    def insert_row(self, principal_id: str, table: str, row: dict,
                   schema: str = "cmd_core") -> None:
        cols = ", ".join(row)
        marks = ", ".join(["%s"] * len(row))
        conn = identity.role_connection(
            self.dbname, principal_id, env_tag=self.env_tag)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"INSERT INTO {schema}.{table} ({cols}) "
                    f"VALUES ({marks})",
                    tuple(row.values()))
            conn.commit()
        finally:
            conn.close()

    def _put(self, principal_id: str, table: str, key_col: str,
             row: dict, schema: str = "cmd_core") -> None:
        self.rows.setdefault(table, row)
        if not self._exists(schema, table, key_col, row[key_col]):
            self.insert_row(principal_id, table, row, schema=schema)

    def row_for(self, table: str) -> dict:
        """The canonical fixture row dict for a table (probe
        negatives deepcopy and mutate it)."""
        return dict(self.rows[table])

    # -- the chain -------------------------------------------------------

    def build(self) -> dict:
        env = self.env
        today = _FIXTURE_EPOCH.date()

        self._put(self.AR, "queue_judgment_record", "judgment_record_id", {
            "judgment_record_id": "qjr-mx-0001",
            "environment_binding_digest": env,
            **self._triple(self.AR, "analyst"),
            "conflicting_theme_ref": None,
            "evidence_refs": Json(["evidence:mx:qjr-0001"]),
            "judged_at": _now(),
            "judgment_outcome": "SAME_THEME",
            "not_selected_queue_version_ids": Json([]),
            "selected_queue_version_id": "qv-iso-op-0001",
            "source_proposal_ref": "prop-iso-sys-0001",
            "judgment_digest": _fixture_digest("mx:qjr-0001"),
        })
        self._put(self.CDB, "queue_theme_registration", "theme_id", {
            "theme_id": "theme-mx-0001",
            "environment_binding_digest": env,
            "review_subject_key": Json(
                {"subject_kind": "MAINLINE", "mainline_ref": "ml-mx-0001"}),
            "action_class": "NEW_THEME",
            "created_from_proposal_ref": "prop-iso-sys-0001",
            "created_from_proposal_digest": _fixture_digest("mx:prop-sys"),
            "root_identity_refs": Json([]),
            "identity_cycle_id": None,
            "segment_discriminator_ref": None,
            "group_member_subject_keys": Json([]),
            "judgment_record_ref": "qjr-mx-0001",
            "created_at": _now(),
            "theme_digest": _fixture_digest("mx:theme-0001"),
        })
        self._put(self.AR, "queue_theme_assignment_event_ledger",
                  "assignment_event_id", {
            "assignment_event_id": "qtae-mx-0001",
            "environment_binding_digest": env,
            "queue_version_id": "qv-iso-op-0001",
            "target_theme_id": "theme-mx-0001",
            "judgment_record_ref": "qjr-mx-0001",
            **self._triple(self.AR, "analyst"),
            "assigned_at": _now(),
            "event_digest": _fixture_digest("mx:qtae-0001"),
        })
        self._put(self.CDB, "catchup_plan_ledger", "catchup_plan_id", {
            "catchup_plan_id": "cup-mx-0001",
            "environment_binding_digest": env,
            "case_domain": "HISTORICAL_CASE",
            "case_kind": "REGISTRY_IDENTITY",
            "target_domains": Json(["REGISTRY_LIVE_IDENTITY"]),
            "target_object_keys": Json([]),
            "source_snapshot_refs": Json([]),
            "typed_command_draft_refs": Json([]),
            "reason_ref": "reason:mx:cup-0001",
            "plan_digest": _fixture_digest("mx:cup-0001"),
        })
        self._put(self.CDB, "catchup_registration_event_ledger",
                  "catchup_event_id", {
            "catchup_event_id": "crel-mx-0001",
            "environment_binding_digest": env,
            "catchup_plan_id": "cup-mx-0001",
            "plan_digest": _fixture_digest("mx:cup-0001"),
            "event_kind": "REGISTERED",
            "actor_principal_id": self.CDB,
            "actor_principal_kind": self.KIND_OF[self.CDB],
            "actor_verified_identity_ref": self._ref(self.CDB),
            "reason_code": "CATCHUP_REGISTERED_SHAPE_ONLY",
            "occurred_at": _now(),
            "event_digest": _fixture_digest("mx:crel-0001"),
        })
        self._put(self.CDB, "run_manifest_ledger", "run_manifest_id", {
            "run_manifest_id": "rm-mx-0001",
            "environment_binding_digest": env,
            "trade_date": today,
            "cutoff_at": _now(),
            "ledger_as_of": _now(),
            "domain_set": Json(["REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"]),
            "domain_expectations": Json([]),
            "trading_calendar_ref": "calendar:mx:fixed",
            **self._triple(self.CDB, "builder"),
            "created_at": _now(),
            "manifest_digest": _fixture_digest("mx:rm-0001"),
        })
        self._put(self.CRA, "run_authorization_registration",
                  "authorization_id", {
            "authorization_id": "ra-mx-0001",
            "environment_binding_digest": env,
            "authorization_kind": "CMD_RUN_DERIVATION",
            **self._triple(self.CRA, "authorizer"),
            "run_manifest_id": "rm-mx-0001",
            "domain_set": Json(["REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"]),
            "manifest_digest": _fixture_digest("mx:rm-0001"),
            "rw_e2_binding_digest": None,
            "joint_consumption_binding_digest": None,
            "authorized_at": _now(),
            "authorization_digest": _fixture_digest("mx:ra-0001"),
        })
        self._put(self.CDB, "initialization_manifest_ledger",
                  "initialization_id", {
            "initialization_id": "im-mx-0001",
            "environment_binding_digest": env,
            "domain_set": Json(["REGISTRY_LIVE_IDENTITY"]),
            "trade_date": today,
            "cutoff_at": _now(),
            "ledger_as_of": _now(),
            "trading_calendar_ref": "calendar:mx:fixed",
            "domain_expectations": Json([]),
            **self._triple(self.CDB, "builder"),
            "created_at": _now(),
            "manifest_digest": _fixture_digest("mx:im-0001"),
        })
        self._put(self.CIA, "initialization_authorization_registration",
                  "authorization_id", {
            "authorization_id": "ia-mx-0001",
            "environment_binding_digest": env,
            **self._triple(self.CIA, "authorizer"),
            "initialization_manifest_id": "im-mx-0001",
            "domain_set": Json(["REGISTRY_LIVE_IDENTITY"]),
            "manifest_digest": _fixture_digest("mx:im-0001"),
            "authorized_at": _now(),
            "authorization_digest": _fixture_digest("mx:ia-0001"),
        })
        self._put(self.CDB, "group_proposal_registration",
                  "group_proposal_id", {
            "group_proposal_id": "gp-mx-0001",
            "environment_binding_digest": env,
            "group_proposal_version": 1,
            "member_proposals": Json([]),
            "member_subject_keys": Json([]),
            "original_effect_target_ref": None,
            **self._triple(self.CDB, "builder"),
            "created_at": _now(),
            "group_proposal_digest": _fixture_digest("mx:gp-0001"),
        })
        return self.rows

    # -- command + audit pair / orphan (SS8.1 / SS8.3) -------------------

    def _command_row(self, command_id: str, idem_label: str) -> dict:
        return {
            "command_id": command_id,
            "environment_binding_digest": self.env,
            "command_group_id": None,
            "group_execution_order": 0,
            "command_kind": "ESTABLISH_MAINLINE",
            "target_domain": "REGISTRY_LIVE_IDENTITY",
            "ledger_write_domains": Json(["REGISTRY_LIVE_IDENTITY"]),
            "produced_snapshot_domains": Json(["REGISTRY_LIVE_IDENTITY"]),
            "carried_companion_domains": Json([]),
            "affected_domains": Json(["REGISTRY_LIVE_IDENTITY"]),
            "conflict_domains": Json(["REGISTRY_LIVE_IDENTITY"]),
            "target_identity_key": Json(
                {"domain": "REGISTRY_LIVE_IDENTITY",
                 "parts": ["ml-mx-0001"]}),
            "payload_ref": f"payload:mx:{command_id}",
            "payload_digest": _fixture_digest(f"mx:payload:{command_id}"),
            "approval_ref": "oa-iso-0001",
            "execution_idempotency_key": _fixture_digest(idem_label),
            "cmd_applied_at": _now(),
            "effect_object_refs": Json([]),
            "expected_effect_specs": Json([]),
            "expected_effect_keys": Json([]),
            "approved_effect_snapshot": Json([]),
            "approved_effect_snapshot_digest":
                _fixture_digest(f"mx:effsnap:{command_id}"),
            "establish_key_bindings": Json([]),
            "companion_bindings": Json([]),
            **self._triple(self.CE, "executor"),
            "command_ledger_digest":
                _fixture_digest(f"mx:cmdledger:{command_id}"),
        }

    def build_command_pair(self) -> dict:
        """One command with its same-transaction audit row (SS8.1)
        and one command deliberately left without an audit row --
        the SS8.3 missing-audit condition the probe then detects,
        stops and releases.  The pair is written in ONE transaction
        on the executor's own connection."""
        pair = self._command_row("cmd-mx-audit-0001", "mx:idem:audit")
        orphan = self._command_row("cmd-mx-orphan-0001", "mx:idem:orphan")
        self.rows.setdefault("command_ledger", pair)
        audit = {
            "audit_id": "ca-mx-0001",
            "environment_binding_digest": self.env,
            "command_id": "cmd-mx-audit-0001",
            "command_group_id": None,
            **self._triple(self.CE, "executor"),
            "command_kind": "ESTABLISH_MAINLINE",
            "target_domain": "REGISTRY_LIVE_IDENTITY",
            "target_identity_key": Json(
                {"domain": "REGISTRY_LIVE_IDENTITY",
                 "parts": ["ml-mx-0001"]}),
            "command_digest": _fixture_digest("mx:cmd:audit"),
            "proposal_ref": "prop-iso-sys-0001",
            "proposal_version": "1",
            "proposal_digest": _fixture_digest("mx:prop-sys"),
            "review_mode": "ANALYST_REVIEWED",
            "review_ref": "ar-iso-0001",
            **self._triple(self.OA, "owner"),
            "approval_ref": "oa-iso-0001",
            "approved_at": _now(),
            "business_effective_date": _FIXTURE_EPOCH.date(),
            "cmd_applied_at": _now(),
            "reason_ref": "reason:mx:audit-0001",
            "known_prior_command_refs": Json([]),
            "prior_applied_dependency_refs": Json([]),
            "before_snapshot_refs": Json([]),
            "after_snapshot_refs": Json([]),
            "publication_set_ref": "ps-mx-0001",
            "in_tx_readback_checklist_digest":
                _fixture_digest("mx:readback:audit"),
            "corrected_command_ref": None,
            "audit_digest": _fixture_digest("mx:ca-0001"),
        }
        self.rows.setdefault("command_audit_ledger", audit)
        conn = identity.role_connection(
            self.dbname, self.CE, env_tag=self.env_tag)
        try:
            with conn.cursor() as cur:
                for table, row in (("command_ledger", pair),
                                   ("command_audit_ledger", audit),
                                   ("command_ledger", orphan)):
                    key_col = ("command_id" if table == "command_ledger"
                               else "audit_id")
                    cur.execute(
                        f"SELECT count(*) FROM cmd_core.{table} "
                        f"WHERE {key_col} = %s", (row[key_col],))
                    if int(cur.fetchone()[0]) == 0:
                        cols = ", ".join(row)
                        marks = ", ".join(["%s"] * len(row))
                        cur.execute(
                            f"INSERT INTO cmd_core.{table} ({cols}) "
                            f"VALUES ({marks})", tuple(row.values()))
            conn.commit()
        finally:
            conn.close()
        return self.rows

    # -- snapshots, events, receipts --------------------------------------

    def build_audit_pair_rollback_negative(self) -> dict:
        """CMD-DB04 negative (audit fix M-04): with the executor's
        INSERT privilege on command_audit_ledger temporarily revoked
        (deterministic fixture, restored in the same call), the
        same-transaction command + audit write must roll back as a
        whole and leave zero command_ledger residue.  The revoke and
        the restore run on the admin connection; the write attempt
        runs on the executor's own login session."""
        import psycopg2

        neg = self._command_row("cmd-mx-audit-neg-0001",
                                "mx:idem:audit-neg")
        audit = dict(self.rows["command_audit_ledger"])
        audit["audit_id"] = "ca-mx-neg-0001"
        audit["command_id"] = "cmd-mx-audit-neg-0001"
        admin = identity.admin_connection(self.dbname)
        try:
            with admin.cursor() as cur:
                cur.execute(
                    "REVOKE INSERT ON TABLE "
                    "cmd_core.command_audit_ledger "
                    "FROM role_cmd_executor")
            admin.commit()
        finally:
            admin.close()
        error_code = None
        try:
            conn = identity.role_connection(
                self.dbname, self.CE, env_tag=self.env_tag)
            try:
                with conn.cursor() as cur:
                    for table, row in (
                            ("command_ledger", neg),
                            ("command_audit_ledger", audit)):
                        key_col = ("command_id" if table
                                   == "command_ledger" else "audit_id")
                        cur.execute(
                            f"SELECT count(*) FROM cmd_core.{table} "
                            f"WHERE {key_col} = %s", (row[key_col],))
                        if int(cur.fetchone()[0]) == 0:
                            cols = ", ".join(row)
                            marks = ", ".join(["%s"] * len(row))
                            cur.execute(
                                f"INSERT INTO cmd_core.{table} "
                                f"({cols}) VALUES ({marks})",
                                tuple(row.values()))
                conn.commit()
            except psycopg2.Error as exc:
                error_code = exc.pgcode
                conn.rollback()
            finally:
                conn.close()
        finally:
            admin = identity.admin_connection(self.dbname)
            try:
                with admin.cursor() as cur:
                    cur.execute(
                        "GRANT INSERT ON TABLE "
                        "cmd_core.command_audit_ledger "
                        "TO role_cmd_executor")
                admin.commit()
            finally:
                admin.close()
        residue = 0
        admin = identity.admin_connection(self.dbname)
        try:
            with admin.cursor() as cur:
                cur.execute(
                    "SELECT count(*) FROM cmd_core.command_ledger "
                    "WHERE command_id = 'cmd-mx-audit-neg-0001'")
                residue = int(cur.fetchone()[0])
        finally:
            admin.close()
        return {"error_code": error_code, "residue": residue}

    def build_snapshots_and_events(self) -> dict:
        env = self.env
        today = _FIXTURE_EPOCH.date()

        def snapshot_row(domain, version, basis):
            return {
                "environment_binding_digest": env,
                "snapshot_domain": domain,
                "snapshot_version": version,
                "trade_date": today,
                "cutoff_at": _now(),
                "ledger_as_of": _now(),
                "snapshot_as_of_basis": basis,
                "read_semantics": "FORMAL_HISTORY",
                "contains_same_day_t_cmd_changes": False,
                "coverage_status": "COMPLETE",
                "coverage_enumeration": Json([]),
                "coverage_items": Json([]),
                "is_verified_legal_empty": True,
                "origin_kind": "CMD_DERIVATION",
                "parent_snapshot_refs": Json([]),
                "companion_snapshot_refs": Json([]),
                "command_refs": Json(["cmd-mx-audit-0001"]),
                "authorization_refs": Json(["ra-mx-0001"]),
                "run_manifest_ref": "rm-mx-0001",
                "seed_provenance": Json([]),
                "records": Json([]),
                "historical_records": Json([]),
                "same_day_role_changes": Json([]),
                "same_day_role_cmd_change_refs": Json([]),
                "isolated_unconfirmed_candidates": Json([]),
                "candidate_channel_status": Json([]),
                "diagnostics": Json([]),
                "content_digest": _fixture_digest(f"mx:fhs:{version}"),
                "digest_schema_version": "CMD-CANONICAL-ENCODING-v1",
                "read_status": "VERIFIED",
            }

        for domain, version, basis in (
                ("LIVE_SCOPE", "v-mx-live-0001", "LIVE_SCOPE_LEDGER_AS_OF"),
                ("FORMAL_ANNOTATION", "v-mx-anno-0001",
                 "FORMAL_ANNOTATION_LEDGER_AS_OF")):
            row = snapshot_row(domain, version, basis)
            self.rows.setdefault("formal_history_snapshot", row)
            if not self._exists("cmd_core", "formal_history_snapshot",
                                "snapshot_version", version):
                self.insert_row(self.CE, "formal_history_snapshot", row)

        self._put(self.CE, "snapshot_version_registry",
                  "registry_entry_id", {
            "registry_entry_id": "svr-mx-0001",
            "environment_binding_digest": env,
            "snapshot_domain": "LIVE_SCOPE",
            "trade_date": today,
            "snapshot_as_of_basis": "LIVE_SCOPE_LEDGER_AS_OF",
            "revision": 1,
            "snapshot_version": "v-mx-live-0001",
            "ledger_as_of": _now(),
            "assembled_at": _now(),
            "coverage_status": "COMPLETE",
            "is_verified_legal_empty": True,
            "content_digest": _fixture_digest("mx:svr-0001"),
            "companion_refs": Json([]),
            "origin_kind": "CMD_DERIVATION",
            "authorization_ref": "ra-mx-0001",
        })
        self._put(self.CE, "domain_event_ledger", "domain_event_id", {
            "domain_event_id": "de-mx-0001",
            "environment_binding_digest": env,
            "command_id": "cmd-mx-audit-0001",
            "command_group_id": None,
            "group_execution_order": 0,
            "snapshot_domain": "LIVE_SCOPE",
            "object_key": Json({"domain": "LIVE_SCOPE",
                                "parts": ["ml-mx-0001"]}),
            "event_kind": "REGISTRY_RECORD",
            "event_mutation_kind": "CREATED",
            "event_body": Json({}),
            "cmd_applied_at": _now(),
            **self._triple(self.CE, "executor"),
            "event_digest": _fixture_digest("mx:de-0001"),
        })
        self._put(self.CE, "domain_event_ledger", "domain_event_id", {
            "domain_event_id": "de-mx-anno-0001",
            "environment_binding_digest": env,
            "command_id": "cmd-mx-audit-0001",
            "command_group_id": None,
            "group_execution_order": 0,
            "snapshot_domain": "FORMAL_ANNOTATION",
            "object_key": Json({"domain": "FORMAL_ANNOTATION",
                                "parts": ["ml-mx-0001"]}),
            "event_kind": "ANNOTATION_RECORD",
            "event_mutation_kind": "CREATED",
            "event_body": Json({}),
            "cmd_applied_at": _now(),
            **self._triple(self.CE, "executor"),
            "event_digest": _fixture_digest("mx:de-anno-0001"),
        })
        obs = {
            "environment_binding_digest": env,
            "snapshot_domain": "OBSERVATION_POOL_T_MINUS_1",
            "snapshot_version": "v-mx-obs-0001",
            "trade_date": today,
            "source_e2_trade_date": today,
            "ledger_as_of": _now(),
            "produced_at": _now(),
            "cutoff_at": _now(),
            "snapshot_as_of_basis": "T_MINUS_1_POOL_BASELINE",
            "contains_same_day_t_cmd_changes": False,
            "read_status": "VERIFIED",
            "rw_manifest_ref": "rwm-mx-0001",
            "authorization_ref": None,
            "source_e2_result_ref": None,
            "source_e2_result_digest": None,
            "parent_observation_snapshot_ref": None,
            "trading_calendar_ref": "calendar:mx:fixed",
            **self._triple(self.RWOP, "producer"),
            "coverage_enumeration": Json([]),
            "coverage_items": Json([]),
            "coverage_status": "COMPLETE",
            "is_verified_legal_empty": True,
            "records": Json([]),
            "record_source": Json({}),
            "diagnostics": Json([]),
            "content_digest": _fixture_digest("mx:obs-0001"),
        }
        self.rows.setdefault("observation_snapshot", obs)
        if not self._exists("cmd_core", "observation_snapshot",
                            "snapshot_version", "v-mx-obs-0001"):
            self.insert_row(self.RWOP, "observation_snapshot", obs)

        self._put(self.CE, "active_pool_segment_projection",
                  "active_segment_id", {
            "environment_binding_digest": env,
            "snapshot_domain": "ACTIVE_POOL_T_MINUS_1",
            "qualification_key": Json(
                {"mainline_id": "ml-mx-0001",
                 "identity_cycle_id": "cycle-mx-0001",
                 "segment_kind": "MAINLINE"}),
            "active_segment_id": "seg-mx-0001",
            "identity_cycle_id": "cycle-mx-0001",
            "last_command_id": "cmd-mx-audit-0001",
            "last_maintenance_ref": "maint:mx:seg-0001",
            "maintenance_kind": "COMMAND_APPLIED",
            "updated_at": _now(),
        })
        self._put(self.CE, "publication_set_ledger", "publication_set_id", {
            "publication_set_id": "ps-mx-0001",
            "environment_binding_digest": env,
            "command_group_id": None,
            "command_ids": Json(["cmd-mx-audit-0001"]),
            "produced_snapshot_refs": Json([]),
            "ledger_event_refs": Json(["de-mx-0001"]),
            "companion_bindings": Json([]),
            "cmd_applied_at": _now(),
            "publication_digest": _fixture_digest("mx:ps-0001"),
        })
        self._put(self.CE, "cmd_manifest", "manifest_id", {
            "manifest_id": "mf-mx-0001",
            "environment_binding_digest": env,
            "command_ids": Json(["cmd-mx-audit-0001"]),
            "command_group_id": None,
            "snapshot_domain": "REGISTRY_LIVE_IDENTITY",
            "snapshot_version": "v-mx-live-0001",
            "origin_kind": "CMD_DERIVATION",
            "ledger_as_of": _now(),
            "cutoff_at": _now(),
            "snapshot_as_of_basis": "REGISTRY_LEDGER_AS_OF",
            "coverage_enumeration_ref": None,
            "coverage_items_digest": None,
            "command_refs": Json(["cmd-mx-audit-0001"]),
            "approval_refs": Json(["oa-iso-0001"]),
            "companion_refs": Json([]),
            "run_manifest_ref": "rm-mx-0001",
            "snapshot_content_digest": _fixture_digest("mx:mf-content"),
            "manifest_digest": _fixture_digest("mx:mf-0001"),
        })
        self._put(self.CE, "intermediate_state_registration",
                  "intermediate_state_id", {
            "intermediate_state_id": "is-mx-0001",
            "environment_binding_digest": env,
            "state_kind": "FADE_CONFIRMED_NOT_EXITED",
            "mainline_id": "ml-mx-0001",
            "identity_cycle_id": "cycle-mx-0001",
            "origin_command_ref": "cmd-mx-audit-0001",
            "origin_correction_command_ref": None,
            "lineage_root_command_ref": "cmd-mx-audit-0001",
            "related_event_refs": Json([]),
            "affected_consumer_scopes": Json([]),
            "release_condition": Json({"kind": "MANUAL_REVIEW"}),
            "created_at": _now(),
            "registration_digest": _fixture_digest("mx:is-0001"),
        })
        self._put(self.CE, "intermediate_state_release_event",
                  "release_event_id", {
            "release_event_id": "isr-mx-0001",
            "environment_binding_digest": env,
            "intermediate_state_ref": "is-mx-0001",
            "release_command_ref": None,
            "release_condition_met": True,
            "released_at": _now(),
            "release_digest": _fixture_digest("mx:isr-0001"),
        })
        self._put(self.CE, "applied_command_receipt", "receipt_id", {
            "receipt_id": "acr-mx-0001",
            "environment_binding_digest": env,
            "command_id": "cmd-mx-audit-0001",
            "command_group_id": None,
            "execution_idempotency_key": _fixture_digest("mx:idem:audit"),
            "approval_ref": "oa-iso-0001",
            "command_digest": _fixture_digest("mx:cmd:audit"),
            "cmd_applied_at": _now(),
            "publication_set_ref": "ps-mx-0001",
            "after_snapshot_refs": Json([]),
            "establish_key_bindings": Json([]),
            "in_tx_readback_checklist_digest":
                _fixture_digest("mx:readback:audit"),
            "approved_effect_snapshot_digest":
                _fixture_digest("mx:effsnap:cmd-mx-audit-0001"),
            "receipt_digest": _fixture_digest("mx:acr-0001"),
        })
        self._put(self.CDB, "rw_observation_manifest_ledger",
                  "rw_manifest_id", {
            "rw_manifest_id": "rwm-mx-0001",
            "environment_binding_digest": env,
            "trade_date": today,
            "source_e2_trade_date": today,
            "source_e2_result_ref": None,
            "source_e2_result_digest": None,
            "parent_observation_snapshot_ref": None,
            "trading_calendar_ref": "calendar:mx:fixed",
            "ledger_as_of": _now(),
            "authorization_ref": None,
            "authorization_digest": None,
            **self._triple(self.CDB, "builder"),
            "created_at": _now(),
            "manifest_digest": _fixture_digest("mx:rwm-0001"),
        })
        self._put(self.CE, "snapshot_production_result_set_ledger",
                  "result_set_id", {
            "result_set_id": "sprs-mx-0001",
            "environment_binding_digest": env,
            "production_kind": "DERIVATION",
            "manifest_ref": "rm-mx-0001",
            "manifest_digest": _fixture_digest("mx:rm-0001"),
            "authorization_ref": "ra-mx-0001",
            "produced_snapshot_refs": Json([]),
            "production_registration_refs": Json(["spreg-mx-0001"]),
            "companion_bindings": Json([]),
            "ledger_as_of": _now(),
            "assembled_at": _now(),
            "in_tx_readback_checklist_digest":
                _fixture_digest("mx:readback:sprs"),
            "result_set_digest": _fixture_digest("mx:sprs-0001"),
        })
        self._put(self.CE, "snapshot_production_registration",
                  "production_registration_id", {
            "production_registration_id": "spreg-mx-0001",
            "environment_binding_digest": env,
            "production_manifest_kind": "CMD_RUN_DERIVATION",
            "run_manifest_ref": "rm-mx-0001",
            "initialization_manifest_ref": None,
            "result_set_ref": "sprs-mx-0001",
            "authorization_ref": "ra-mx-0001",
            "manifest_digest": _fixture_digest("mx:rm-0001"),
            "snapshot_domain": "LIVE_SCOPE",
            "snapshot_version": "v-mx-live-0001",
            "revision": 1,
            "origin_kind": "CMD_DERIVATION",
            "ledger_as_of": _now(),
            "assembled_at": _now(),
            "content_digest": _fixture_digest("mx:fhs:v-mx-live-0001"),
            "companion_refs": Json([]),
            "registration_digest": _fixture_digest("mx:spreg-0001"),
        })
        self._put(self.CE, "snapshot_production_audit_ledger",
                  "production_audit_id", {
            "production_audit_id": "spaa-mx-0001",
            "environment_binding_digest": env,
            "production_kind": "DERIVATION",
            "manifest_ref": "rm-mx-0001",
            "manifest_digest": _fixture_digest("mx:rm-0001"),
            "authorization_ref": "ra-mx-0001",
            "result_set_ref": "sprs-mx-0001",
            "produced_snapshot_refs": Json([]),
            **self._triple(self.CE, "actor"),
            "ledger_as_of": _now(),
            "assembled_at": _now(),
            "in_tx_readback_checklist_digest":
                _fixture_digest("mx:readback:sprs"),
            "audit_digest": _fixture_digest("mx:spaa-0001"),
        })
        self._put(self.M12, "post_commit_readback_record", "readback_id", {
            "readback_id": "pcr-mx-0001",
            "environment_binding_digest": env,
            "readback_kind": "SNAPSHOT_READBACK",
            "target_domain": "LIVE_SCOPE",
            "receipt_ref": "acr-mx-0001",
            "publication_set_ref": "ps-mx-0001",
            "production_result_set_ref": "sprs-mx-0001",
            **self._triple(self.M12, "consumer"),
            "snapshot_refs": Json([]),
            "verified_ledger_as_of": _now(),
            "verified_ledger_event_refs": Json(["de-mx-0001"]),
            "reduction_preview_digest": _fixture_digest("mx:pcr-preview"),
            "readback_status": "VERIFIED",
            "diagnostics": Json([]),
            "verified_at": _now(),
            "record_digest": _fixture_digest("mx:pcr-0001"),
        })
        self._put(self.M12, "audit_access_record", "audit_id", {
            "audit_id": "aar-mx-0001",
            "environment_binding_digest": env,
            "occurred_at": _now(),
            "run_id": "run-mx-0001",
            "correlation_id": "corr-mx-0001",
            "verified_caller_principal_id": self.M12,
            "declared_caller_id": self.M12,
            "declared_producer_module": None,
            "execution_mode": "READ_ONLY",
            "operation_channel": "M12_READ_GATE",
            "target_asset_key": "LIVE_SCOPE/v-mx-live-0001",
            "auth_decision": "ALLOWED",
            "deny_reason_code": None,
        })
        self._put(self.TEMP, ISO_FIXTURE_TABLE, "fixture_id", {
            "fixture_id": "taf-mx-0001",
            "environment_binding_digest": env,
            "snapshot_domain": "LIVE_SCOPE",
            "payload": Json({"fixture": "isolated-temp-asset"}),
            "fixture_digest": _fixture_digest("mx:taf-0001"),
        }, schema="cmd_iso")
        return self.rows

    # -- audit-chain attempts and decisions (SS8.2 fractals) ---------------

    def build_audit_chain(self) -> dict:
        """Fresh attempts for the SS8.2 controlled-exception
        fractals, plus the WITHDRAW_BEFORE_EXECUTION decision the
        withdrawn fractal's evidence chain binds."""
        env = self.env
        for attempt_id, command_id in (
                ("att-mx-rev-0001", "cmd-mx-rev-0001"),
                ("att-mx-wd-0001", "cmd-mx-wd-0001")):
            row = {
                "attempt_id": attempt_id,
                "group_attempt_id": None,
                "command_group_id": None,
                "command_id": command_id,
                "execution_idempotency_key":
                    _fixture_digest(f"mx:idem:{command_id}"),
                "command_digest":
                    _fixture_digest(f"mx:cmd:{command_id}"),
                **self._triple(self.CE, "executor"),
                "environment_binding_digest": env,
                "attempt_started_at": _now(),
                "attempt_digest": _fixture_digest(f"mx:att:{attempt_id}"),
            }
            self.rows.setdefault(f"attempt:{attempt_id}", row)
            if not self._exists("cmd_core", "command_attempt_ledger",
                                "attempt_id", attempt_id):
                self.insert_row(self.CE, "command_attempt_ledger", row)
        self._put(self.OA, "owner_decision_event_ledger",
                  "decision_event_id", {
            "decision_event_id": "ode-mx-wd-0001",
            "approval_ref": "oa-iso-0001",
            "command_id": "cmd-mx-wd-0001",
            "command_digest": _fixture_digest("mx:cmd:cmd-mx-wd-0001"),
            "decision_kind": "WITHDRAW_BEFORE_EXECUTION",
            **self._triple(self.OA, "owner"),
            "environment_binding_digest": env,
            "reason_ref": "reason:mx:wd-0001",
            "decided_at": _now(),
            "decision_digest": _fixture_digest("mx:ode-wd-0001"),
        })
        return self.rows
