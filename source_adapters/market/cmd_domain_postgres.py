"""CMD slice-3 batch-2 store: verification functions (C)-(F), the
identity/proposal-domain ledgers and their RLS, on the 5434 drill
cluster.

Scope (frozen design v0.1.8 SS4.4.2, frozen contract v0.1):

* thirteen ``cmd_core`` ledgers -- proposal_registration,
  manual_proposal_ledger, queue_version_registration,
  queue_version_event_ledger, command_group_ledger,
  command_draft_ledger, command_attempt_ledger,
  command_attempt_result_event_ledger, failed_attempt_audit_ledger,
  owner_approval_ledger, analyst_review_ledger,
  owner_decision_event_ledger, snapshot_production_attempt_ledger --
  with the design's uniqueness guards (qve blocked-terminal partial
  unique index, care terminal partial unique index, faa partial
  unique index, ca group-attempt coupling CHECK + partial unique
  index, ode (env, command_id, decision_kind) uniqueness);
* verification functions (C) verify_current_principal_domain_read,
  (D) verify_group_exists, (E)
  verify_command_blocked_terminal_release and (F)
  verify_qve_event_link, embedded verbatim from SS4.4.2 (function
  bodies, owners, REVOKE/GRANT lists unchanged);
* the SS4.4.2 item-1 SELECT policies 1.3-1.14 verbatim, the item-2
  proposal_registration source-shape CHECK + INSERT/SELECT policies
  verbatim, the item-4 qve_insert_policy verbatim, the item-6
  care_insert_policy verbatim, and TPL-INS-SINGLE / TPL-INS-ROLE /
  TPL-INS-PROD-KIND template instantiations for the remaining
  ledgers per the SS4.4.2 item-8 closure matrix;
* SS8.6 table privileges for the thirteen ledgers and the
  cmd_rls_func_owner SELECT grants on the twelve new owner-read
  tables (the owner then holds exactly the design's 14 tables).

Deferred by scope split (registered as S3-REG-08): the item-4
qtae/crel/grel insert policies and their dependency tables
(queue_judgment_record, catchup_plan_ledger, queue theme/catchup/
group-reconciliation ledgers), the item-3 domain tables and item-5
audit/run-authorization tables -- batches 3 and 5.

Everything runs against real login roles and real RLS; no doubles.
Formal verdicts stay NOT_RUN; UB-09/UB-18/UB-15 stay BLOCKED.
"""

from __future__ import annotations

from datetime import datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    ExactProposalKey,
    digest_of,
)
from source_adapters.market import cmd_identity_postgres as identity

__all__ = [
    "DOMAIN_TABLES",
    "deploy_domain",
    "DomainFixtures",
]

# Group role per principal kind, from the batch-1 trust root.
GROUP_OF_KIND = {kind: group for kind, group, _ in identity.PRINCIPALS}

DOMAIN_TABLES = (
    "proposal_registration",
    "manual_proposal_ledger",
    "queue_version_registration",
    "queue_version_event_ledger",
    "command_group_ledger",
    "command_draft_ledger",
    "command_attempt_ledger",
    "command_attempt_result_event_ledger",
    "failed_attempt_audit_ledger",
    "owner_approval_ledger",
    "analyst_review_ledger",
    "owner_decision_event_ledger",
    "snapshot_production_attempt_ledger",
)

# The twelve tables the SS4.4.2 owner-read list adds in this batch
# (trusted_identity_registration / identity_revocation_event were
# granted in batch 1; the owner then holds exactly the design's 14
# tables).  snapshot_production_attempt_ledger is NOT in the list:
# its item-1.12 SELECT policy carries no owner first branch.
OWNER_READ_TABLES = tuple(
    t for t in DOMAIN_TABLES
    if t != "snapshot_production_attempt_ledger")

_DDL = (
    """
    CREATE TABLE IF NOT EXISTS cmd_core.proposal_registration (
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
                 - 'proposal_id' - 'pinned_version_ref') = '{}'::jsonb),
        CONSTRAINT proposal_registration_source_shape CHECK (
  (proposal_source_kind = 'SYSTEM'
     AND producer_module IN ('M08','M09','M10','M11')
     AND pinned_version_ref IS NOT NULL AND btrim(pinned_version_ref) <> '')
  OR
  (proposal_source_kind = 'ANALYST_R2_PROMOTION'
     AND proposal_kind = 'R2_FADE_CANDIDATE_PROMOTION'
     AND producer_module = 'M09'
     AND pinned_version_ref IS NOT NULL AND btrim(pinned_version_ref) <> '')
  OR
  (proposal_source_kind IN ('MANUAL','OP_OPINION')
     AND producer_module IS NULL
     AND pinned_version_ref IS NULL)
        )
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.manual_proposal_ledger (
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
    CREATE TABLE IF NOT EXISTS cmd_core.queue_version_registration (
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
        UNIQUE (environment_binding_digest, proposal_ref,
                proposal_version, queue_generation)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.queue_version_event_ledger (
        seq bigint GENERATED ALWAYS AS IDENTITY,
        event_id text PRIMARY KEY,
        queue_version_id text NOT NULL,
        environment_binding_digest text NOT NULL,
        theme_id text,
        event_kind text NOT NULL,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        held_diagnostics jsonb NOT NULL DEFAULT '[]'::jsonb,
        held_reason text,
        held_from_state text,
        linked_record_kind text,
        linked_record_ref text,
        prior_queue_version_id text,
        requeue_reason text,
        occurred_at timestamptz NOT NULL,
        event_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.command_group_ledger (
        command_group_id text PRIMARY KEY,
        environment_binding_digest text NOT NULL,
        group_proposal_ref text NOT NULL,
        group_proposal_digest text NOT NULL,
        member_command_ids text[] NOT NULL,
        execution_order text[] NOT NULL,
        member_item_digests text[] NOT NULL,
        builder_principal_id text NOT NULL,
        builder_principal_kind text NOT NULL,
        builder_verified_identity_ref text NOT NULL,
        group_digest text NOT NULL,
        created_at timestamptz NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.command_draft_ledger (
        command_id text PRIMARY KEY,
        command_group_id text,
        command_kind text NOT NULL,
        target_domain text NOT NULL,
        target_identity_key text NOT NULL,
        queue_version_id text NOT NULL,
        proposal_ref text NOT NULL,
        proposal_version int NOT NULL,
        proposal_digest text NOT NULL,
        group_proposal_ref text,
        member_order int,
        member_proposal_ref text,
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
    CREATE TABLE IF NOT EXISTS cmd_core.command_attempt_ledger (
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
        attempt_digest text NOT NULL,
        CONSTRAINT command_attempt_group_coupling CHECK (
            (group_attempt_id IS NULL) = (command_group_id IS NULL))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.command_attempt_result_event_ledger (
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
        environment_binding_digest text NOT NULL,
        finished_at timestamptz NOT NULL,
        result_digest text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.failed_attempt_audit_ledger (
        failed_audit_id text PRIMARY KEY,
        attempt_id text,
        command_id text,
        attempt_kind text NOT NULL,
        failure_class text NOT NULL,
        failure_code text NOT NULL,
        failure_outcome text NOT NULL,
        failure_detail_ref text NOT NULL,
        request_ref text NOT NULL,
        production_manifest_ref text,
        rollback_confirmed boolean NOT NULL,
        principal_id text,
        principal_kind text,
        principal_verified_identity_ref text,
        environment_binding_digest text,
        observed_at timestamptz NOT NULL,
        audit_digest text NOT NULL,
        CONSTRAINT faa_principal_all_or_none CHECK (
            (principal_id IS NULL) = (principal_kind IS NULL)
            AND (principal_id IS NULL)
                = (principal_verified_identity_ref IS NULL))
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.owner_approval_ledger (
        approval_id text PRIMARY KEY,
        command_id text NOT NULL,
        command_group_id text,
        approval_decision text NOT NULL,
        approval_purpose_kind text NOT NULL,
        command_digest text NOT NULL,
        approved_command_item_id text NOT NULL,
        group_proposal_ref text,
        group_digest text,
        member_command_ids text[],
        companion_expectations jsonb,
        expected_parent_versions jsonb,
        readback_matrix jsonb,
        review_matrix jsonb,
        reviewer_principal_id text,
        reviewer_principal_kind text,
        review_ref text,
        review_digest text,
        review_mode text NOT NULL,
        direct_ruling_basis_refs jsonb NOT NULL,
        direct_ruling_declaration text,
        business_effective_date date,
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
    CREATE TABLE IF NOT EXISTS cmd_core.analyst_review_ledger (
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
        UNIQUE (environment_binding_digest, proposal_ref,
                proposal_version, review_digest)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS cmd_core.owner_decision_event_ledger (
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
    CREATE TABLE IF NOT EXISTS cmd_core.snapshot_production_attempt_ledger (
        production_attempt_id text PRIMARY KEY,
        manifest_ref text NOT NULL,
        manifest_digest text NOT NULL,
        production_kind text NOT NULL,
        snapshot_domain text NOT NULL,
        snapshot_version text NOT NULL,
        environment_binding_digest text NOT NULL,
        actor_principal_id text NOT NULL,
        actor_principal_kind text NOT NULL,
        actor_verified_identity_ref text NOT NULL,
        attempted_at timestamptz NOT NULL,
        production_digest text NOT NULL
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS
        uq_command_attempt_group_member
        ON cmd_core.command_attempt_ledger (group_attempt_id, command_id)
        WHERE group_attempt_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS
        uq_care_terminal_attempt
        ON cmd_core.command_attempt_result_event_ledger (attempt_id)
        WHERE result_status IN ('SUCCEEDED', 'BLOCKED', 'FAILED')
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS
        uq_faa_attempt_failure_class
        ON cmd_core.failed_attempt_audit_ledger
            (attempt_id, failure_class)
        WHERE attempt_id IS NOT NULL
    """,
)

# SS4.4.2 item 4: the qve blocked-terminal partial unique index
# (verbatim statement, created after the table exists).
_QVE_INDEX_SQL = """CREATE UNIQUE INDEX IF NOT EXISTS uq_qve_command_blocked_terminal
  ON cmd_core.queue_version_event_ledger (environment_binding_digest, queue_version_id)
  WHERE event_kind = 'COMMAND_BLOCKED_TERMINAL';
CREATE UNIQUE INDEX IF NOT EXISTS uq_qve_valid_review
  ON cmd_core.queue_version_event_ledger (environment_binding_digest, queue_version_id)
  WHERE event_kind IN ('ANALYST_CONFIRMED', 'ANALYST_REJECTED');
CREATE UNIQUE INDEX IF NOT EXISTS uq_proposal_env_exact_key
  ON cmd_core.proposal_registration (environment_binding_digest, exact_proposal_key);

-- QueueVersionEventLedger 唯一 FOR INSERT 策略：全部 13 类 event_kind 显式互斥分形，零 <> 旁路，且全部跨表核验已隔离入窄权限 SECURITY DEFINER 函数（零直接 EXISTS 跨表子查询，B1 / 定点17 / 定点23）"""

# Verification functions (C)-(F), verbatim from SS4.4.2 including
# owner assignment and the REVOKE/GRANT lists.
_FUNCTIONS_SQL = (
    """CREATE OR REPLACE FUNCTION cmd_sec.verify_current_principal_domain_read(
  p_target_env_digest text,
  p_snapshot_domain text,
  p_bypass_kinds text[]
) RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
  SELECT EXISTS (
    SELECT 1
    FROM cmd_core.trusted_identity_registration tir
    WHERE tir.db_role_name = session_user
      AND tir.environment_binding_digest = p_target_env_digest
      AND NOT EXISTS (
        SELECT 1
        FROM cmd_core.identity_revocation_event rev
        WHERE rev.identity_registration_ref = tir.identity_registration_id
      )
      AND (
        tir.principal_kind = ANY(p_bypass_kinds)
        OR p_snapshot_domain = ANY(tir.allowed_formal_history_domains)
      )
  );
$$;
ALTER FUNCTION cmd_sec.verify_current_principal_domain_read(text, text, text[]) OWNER TO cmd_rls_func_owner;
REVOKE ALL ON FUNCTION cmd_sec.verify_current_principal_domain_read(text, text, text[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cmd_sec.verify_current_principal_domain_read(text, text, text[])
  TO role_cmd_draft_builder, role_analyst_reviewer, role_owner_approver, role_cmd_executor,
     role_cmd_audit_reader, role_cmd_version_reader, role_cmd_run_authorizer, role_cmd_init_authorizer,
     role_m12_consumer_reader, role_rw_observation_producer;""",
    """CREATE OR REPLACE FUNCTION cmd_sec.verify_group_exists(
  p_env_digest text,
  p_command_group_id text,
  p_expected_group_digest text
) RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
  SELECT EXISTS (
    SELECT 1
    FROM cmd_core.command_group_ledger cg
    WHERE cg.environment_binding_digest = p_env_digest
      AND cg.command_group_id = p_command_group_id
      AND cg.group_digest = p_expected_group_digest
  );
$$;
ALTER FUNCTION cmd_sec.verify_group_exists(text, text, text) OWNER TO cmd_rls_func_owner;
REVOKE ALL ON FUNCTION cmd_sec.verify_group_exists(text, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cmd_sec.verify_group_exists(text, text, text)
  TO role_cmd_executor, role_cmd_failure_auditor;""",
    """CREATE OR REPLACE FUNCTION cmd_sec.verify_command_blocked_terminal_release(
  p_env_digest text,
  p_queue_version_id text,
  p_linked_record_kind text,
  p_linked_record_ref text
) RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
  SELECT cmd_sec.verify_current_principal_role(p_env_digest, ARRAY['CMD_FAILURE_AUDITOR'])
    AND p_linked_record_ref IS NOT NULL
    AND p_linked_record_kind IN ('SINGLE_ATTEMPT_RESULT_EVENT', 'GROUP_ATTEMPT')
    -- 1. 按确定性事件序派生最新队列态必须精确为 OWNER_APPROVED / OWNER_APPROVED_DIRECT，且无任何既有终局事件
    AND NOT EXISTS (
      SELECT 1
      FROM cmd_core.queue_version_event_ledger qve_term
      WHERE qve_term.queue_version_id = p_queue_version_id
        AND qve_term.environment_binding_digest = p_env_digest
        AND qve_term.event_kind IN (
          'COMMAND_APPLIED', 'WITHDRAWN', 'COMMAND_BLOCKED_TERMINAL',
          'MARKED_NOT_SELECTED', 'OWNER_NOT_APPROVED', 'ANALYST_REJECTED'
        )
    )
    AND EXISTS (
      SELECT 1
      FROM (
        SELECT qve.event_kind, qve.linked_record_ref
        FROM cmd_core.queue_version_event_ledger qve
        WHERE qve.queue_version_id = p_queue_version_id
          AND qve.environment_binding_digest = p_env_digest
        ORDER BY qve.occurred_at DESC, qve.event_id DESC
        LIMIT 1
      ) latest_qve
      JOIN cmd_core.owner_approval_ledger oa
        ON oa.approval_id = latest_qve.linked_record_ref
       AND oa.environment_binding_digest = p_env_digest
       AND oa.approval_decision = 'APPROVED'
       AND (
         (latest_qve.event_kind = 'OWNER_APPROVED' AND oa.review_mode = 'ANALYST_REVIEWED')
         OR
         (latest_qve.event_kind = 'OWNER_APPROVED_DIRECT' AND oa.review_mode = 'OWNER_DIRECT_RULING')
       )
      WHERE latest_qve.event_kind IN ('OWNER_APPROVED', 'OWNER_APPROVED_DIRECT')
        AND (
          -- 分支 (a)：单命令终局（linked_record_ref 指向 attempt_result_event_id）
          (p_linked_record_kind = 'SINGLE_ATTEMPT_RESULT_EVENT'
           AND oa.command_group_id IS NULL
           AND EXISTS (
             SELECT 1
             FROM cmd_core.command_attempt_result_event_ledger care
             JOIN cmd_core.failed_attempt_audit_ledger faa
               ON faa.failed_audit_id = care.failure_audit_ref
              AND faa.attempt_id = care.attempt_id
              AND faa.environment_binding_digest = care.environment_binding_digest
             JOIN cmd_core.command_draft_ledger cd
               ON cd.command_id = care.command_id
              AND cd.environment_binding_digest = care.environment_binding_digest
             WHERE care.attempt_result_event_id = p_linked_record_ref
               AND care.environment_binding_digest = p_env_digest
               AND care.result_status = 'BLOCKED'
               AND care.attempt_termination_kind = 'DETERMINISTIC_REJECTION'
               AND faa.attempt_kind = 'COMMAND_ATTEMPT'
               AND faa.failure_outcome = 'BLOCKED'
               AND faa.rollback_confirmed IS TRUE
               AND cd.command_group_id IS NULL
               AND cd.queue_version_id = p_queue_version_id
               AND oa.command_id = cd.command_id
               AND oa.command_digest = cd.draft_digest
           ))
          OR
          -- 分支 (b)：命令组终局（linked_record_ref 指向 group_attempt_id，核全组成员均已 BLOCKED/DETERMINISTIC_REJECTION + 回滚审计）
          (p_linked_record_kind = 'GROUP_ATTEMPT'
           AND oa.command_group_id IS NOT NULL
           AND EXISTS (
             SELECT 1
             FROM cmd_core.command_group_ledger cg
             WHERE cg.environment_binding_digest = p_env_digest
               AND cg.command_group_id = oa.command_group_id
               AND cg.group_digest = oa.group_digest
               AND NOT EXISTS (
                 SELECT 1
                 FROM unnest(cg.member_command_ids) AS m_cmd_id
                 WHERE NOT EXISTS (
                   SELECT 1
                   FROM cmd_core.command_draft_ledger cd
                   JOIN cmd_core.owner_approval_ledger oa_m
                     ON oa_m.command_id = cd.command_id
                    AND oa_m.command_digest = cd.draft_digest
                    AND oa_m.command_group_id = cg.command_group_id
                    AND oa_m.group_digest = cg.group_digest
                    AND oa_m.environment_binding_digest = p_env_digest
                    AND oa_m.approval_decision = 'APPROVED'
                   JOIN cmd_core.command_attempt_ledger att
                     ON att.command_id = cd.command_id
                    AND att.group_attempt_id = p_linked_record_ref
                    AND att.command_group_id = cg.command_group_id
                    AND att.environment_binding_digest = p_env_digest
                   JOIN cmd_core.command_attempt_result_event_ledger care
                     ON care.attempt_id = att.attempt_id
                    AND care.command_id = cd.command_id
                    AND care.environment_binding_digest = p_env_digest
                    AND care.result_status = 'BLOCKED'
                    AND care.attempt_termination_kind = 'DETERMINISTIC_REJECTION'
                   JOIN cmd_core.failed_attempt_audit_ledger faa
                     ON faa.failed_audit_id = care.failure_audit_ref
                    AND faa.attempt_id = care.attempt_id
                    AND faa.environment_binding_digest = p_env_digest
                    AND faa.attempt_kind = 'COMMAND_ATTEMPT'
                    AND faa.failure_outcome = 'BLOCKED'
                    AND faa.rollback_confirmed IS TRUE
                   WHERE cd.command_id = m_cmd_id
                     AND cd.command_group_id = cg.command_group_id
                     AND cd.queue_version_id = p_queue_version_id
                     AND cd.environment_binding_digest = p_env_digest
                 )
               )
           ))
        )
    );
$$;
ALTER FUNCTION cmd_sec.verify_command_blocked_terminal_release(text, text, text, text) OWNER TO cmd_rls_func_owner;
REVOKE ALL ON FUNCTION cmd_sec.verify_command_blocked_terminal_release(text, text, text, text) FROM PUBLIC;
-- 对齐 qve_insert_policy 全部 6 类写主体 EXECUTE 授权以防 PG 计划期函数权拒绝；函数体另由 verify_current_principal_role(p_env_digest, ARRAY['CMD_FAILURE_AUDITOR']) 在内部强门限仅 CMD_FAILURE_AUDITOR 返回 TRUE（B1）
GRANT EXECUTE ON FUNCTION cmd_sec.verify_command_blocked_terminal_release(text, text, text, text)
  TO role_cmd_draft_builder, role_analyst_reviewer, role_manual_proposer,
     role_owner_approver, role_cmd_executor, role_cmd_failure_auditor;""",
    """CREATE OR REPLACE FUNCTION cmd_sec.verify_qve_event_link(
  p_env_digest text,
  p_event_kind text,
  p_queue_version_id text,
  p_actor_principal_id text,
  p_actor_principal_kind text,
  p_linked_record_kind text,
  p_linked_record_ref text
) RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog
AS $$
  SELECT
    -- 定点17：恒阻断探针命令（REVOKE_MAINLINE / DELIST_MAINLINE）在审核确认、批准、否决、生效四入口 RLS 均恒拒
    (p_event_kind NOT IN ('ANALYST_CONFIRMED', 'OWNER_APPROVED', 'OWNER_APPROVED_DIRECT', 'OWNER_NOT_APPROVED', 'COMMAND_APPLIED')
     OR NOT EXISTS (
       SELECT 1
       FROM cmd_core.queue_version_registration qvr_p
       JOIN cmd_core.proposal_registration pr_p
         ON pr_p.registration_id = qvr_p.proposal_ref
        AND pr_p.environment_binding_digest = qvr_p.environment_binding_digest
       WHERE qvr_p.queue_version_id = p_queue_version_id
         AND qvr_p.environment_binding_digest = p_env_digest
         AND pr_p.proposal_kind IN ('REVOKE_MAINLINE', 'DELIST_MAINLINE')
     ))
    AND (
      (p_event_kind = 'ANALYST_CONFIRMED'
        AND p_actor_principal_kind = 'ANALYST_REVIEWER'
        AND EXISTS (
          SELECT 1 FROM cmd_core.analyst_review_ledger ar
          WHERE ar.review_id = p_linked_record_ref
            AND ar.environment_binding_digest = p_env_digest
            AND ar.review_decision = 'CONFIRMED'
        ))
      OR
      (p_event_kind = 'ANALYST_REJECTED'
        AND p_actor_principal_kind = 'ANALYST_REVIEWER'
        AND EXISTS (
          SELECT 1 FROM cmd_core.analyst_review_ledger ar
          WHERE ar.review_id = p_linked_record_ref
            AND ar.environment_binding_digest = p_env_digest
            AND ar.review_decision = 'REJECTED'
        ))
      OR
      (p_event_kind = 'OWNER_APPROVED'
        AND p_actor_principal_kind = 'OWNER_APPROVER'
        AND EXISTS (
          SELECT 1 FROM cmd_core.owner_approval_ledger oa
          WHERE oa.approval_id = p_linked_record_ref
            AND oa.environment_binding_digest = p_env_digest
            AND oa.approval_decision = 'APPROVED'
            AND oa.review_mode = 'ANALYST_REVIEWED'
        ))
      OR
      (p_event_kind = 'OWNER_APPROVED_DIRECT'
        AND p_actor_principal_kind = 'OWNER_APPROVER'
        AND EXISTS (
          SELECT 1 FROM cmd_core.owner_approval_ledger oa
          WHERE oa.approval_id = p_linked_record_ref
            AND oa.environment_binding_digest = p_env_digest
            AND oa.approval_decision = 'APPROVED'
            AND oa.review_mode = 'OWNER_DIRECT_RULING'
        ))
      OR
      (p_event_kind = 'OWNER_NOT_APPROVED'
        AND p_actor_principal_kind = 'OWNER_APPROVER'
        AND EXISTS (
          SELECT 1 FROM cmd_core.owner_approval_ledger oa
          WHERE oa.approval_id = p_linked_record_ref
            AND oa.environment_binding_digest = p_env_digest
            AND oa.approval_decision = 'NOT_APPROVED'
        ))
      OR
      -- 定点23（UB-16）：Tony 确认 R2 升退潮候选队列载体（不落 CommandLedger / FormalFadeConfirmationEvent）
      (p_event_kind = 'OWNER_CONFIRMED_R2_FADE_CANDIDATE'
        AND p_actor_principal_kind = 'OWNER_APPROVER'
        AND p_linked_record_kind = 'OWNER_DECISION_EVENT'
        AND EXISTS (
          SELECT 1
          FROM cmd_core.owner_decision_event_ledger ode
          JOIN cmd_core.queue_version_registration qvr
            ON qvr.queue_version_id = p_queue_version_id
           AND qvr.environment_binding_digest = p_env_digest
          JOIN cmd_core.proposal_registration pr
            ON pr.registration_id = qvr.proposal_ref
           AND pr.environment_binding_digest = qvr.environment_binding_digest
          WHERE ode.decision_event_id = p_linked_record_ref
            AND ode.environment_binding_digest = p_env_digest
            AND ode.decision_kind = 'CONFIRM_R2_FADE_CANDIDATE'
            AND ode.command_id = p_queue_version_id
            AND ode.approval_ref = pr.registration_id
            AND pr.proposal_source_kind = 'ANALYST_R2_PROMOTION'
            AND pr.proposal_kind = 'R2_FADE_CANDIDATE_PROMOTION'
            AND pr.producer_module = 'M09'
        ))
      OR
      (p_event_kind = 'WITHDRAWN'
        AND (
          (p_actor_principal_kind = 'MANUAL_PROPOSER'
            AND EXISTS (
              SELECT 1
              FROM cmd_core.queue_version_registration qvr
              JOIN cmd_core.proposal_registration pr
                ON pr.registration_id = qvr.proposal_ref
               AND pr.environment_binding_digest = qvr.environment_binding_digest
              JOIN cmd_core.manual_proposal_ledger mp
                ON mp.manual_proposal_id = pr.proposal_id
               AND mp.environment_binding_digest = pr.environment_binding_digest
              WHERE qvr.queue_version_id = p_queue_version_id
                AND qvr.environment_binding_digest = p_env_digest
                AND mp.proposer_principal_id = p_actor_principal_id
            ))
          OR
          (p_actor_principal_kind = 'ANALYST_REVIEWER'
            AND p_linked_record_ref IS NOT NULL)
          OR
          (p_actor_principal_kind = 'OWNER_APPROVER'
            AND EXISTS (
              SELECT 1 FROM cmd_core.owner_decision_event_ledger ode
              WHERE ode.decision_event_id = p_linked_record_ref
                AND ode.environment_binding_digest = p_env_digest
                AND ode.decision_kind = 'WITHDRAW_BEFORE_EXECUTION'
            ))
        ))
      OR
      (p_event_kind = 'COMMAND_APPLIED'
        AND p_actor_principal_kind = 'CMD_EXECUTOR'
        AND p_linked_record_ref IS NOT NULL)
    );
$$;
ALTER FUNCTION cmd_sec.verify_qve_event_link(text, text, text, text, text, text, text) OWNER TO cmd_rls_func_owner;
REVOKE ALL ON FUNCTION cmd_sec.verify_qve_event_link(text, text, text, text, text, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cmd_sec.verify_qve_event_link(text, text, text, text, text, text, text)
  TO role_cmd_draft_builder, role_analyst_reviewer, role_manual_proposer,
     role_owner_approver, role_cmd_executor, role_cmd_failure_auditor;""",
)

# SELECT policies 1.3-1.14 and the item-2 / item-4 / item-6 INSERT
# policies, verbatim from SS4.4.2.
_POLICIES_SQL = (
    """CREATE POLICY care_select_policy ON cmd_core.command_attempt_result_event_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       command_attempt_result_event_ledger.environment_binding_digest,
       ARRAY['CMD_EXECUTOR','CMD_AUDIT_READER','CMD_FAILURE_AUDITOR']
     )
);""",
    """CREATE POLICY faa_select_policy ON cmd_core.failed_attempt_audit_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       failed_attempt_audit_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','CMD_EXECUTOR','CMD_FAILURE_AUDITOR',
             'CMD_AUDIT_READER','CMD_STOP_CONTROLLER']
     )
  OR (failed_attempt_audit_ledger.attempt_kind = 'PRODUCTION_ATTEMPT'
      AND cmd_sec.verify_current_principal(
            failed_attempt_audit_ledger.environment_binding_digest,
            failed_attempt_audit_ledger.principal_id,
            failed_attempt_audit_ledger.principal_kind,
            failed_attempt_audit_ledger.principal_verified_identity_ref,
            ARRAY['RW_OBSERVATION_PRODUCER']
          ))
);""",
    """CREATE POLICY cd_select_policy ON cmd_core.command_draft_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       command_draft_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','ANALYST_REVIEWER','OWNER_APPROVER',
             'CMD_EXECUTOR','CMD_AUDIT_READER']
     )
);""",
    """CREATE POLICY qve_select_policy ON cmd_core.queue_version_event_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       queue_version_event_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','ANALYST_REVIEWER','OWNER_APPROVER',
             'CMD_EXECUTOR','CMD_FAILURE_AUDITOR','CMD_AUDIT_READER']
     )
  OR (cmd_sec.verify_current_principal_role(
        queue_version_event_ledger.environment_binding_digest,
        ARRAY['MANUAL_PROPOSER']
      )
      AND EXISTS (
        SELECT 1
        FROM cmd_core.queue_version_registration qvr
        JOIN cmd_core.proposal_registration pr
          ON pr.registration_id = qvr.proposal_ref
         AND pr.environment_binding_digest = qvr.environment_binding_digest
        JOIN cmd_core.manual_proposal_ledger mp
          ON mp.manual_proposal_id = pr.proposal_id
         AND mp.environment_binding_digest = pr.environment_binding_digest
        WHERE qvr.queue_version_id = queue_version_event_ledger.queue_version_id
          AND qvr.environment_binding_digest = queue_version_event_ledger.environment_binding_digest
          AND cmd_sec.verify_current_principal(
                mp.environment_binding_digest,
                mp.proposer_principal_id,
                mp.proposer_principal_kind,
                mp.proposer_verified_identity_ref,
                ARRAY['MANUAL_PROPOSER']
              )
      ))
);""",
    """CREATE POLICY qvr_select_policy ON cmd_core.queue_version_registration FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       queue_version_registration.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','ANALYST_REVIEWER','OWNER_APPROVER',
             'CMD_EXECUTOR','CMD_AUDIT_READER']
     )
  OR (cmd_sec.verify_current_principal_role(
        queue_version_registration.environment_binding_digest,
        ARRAY['MANUAL_PROPOSER']
      )
      AND EXISTS (
        SELECT 1
        FROM cmd_core.proposal_registration pr
        JOIN cmd_core.manual_proposal_ledger mp
          ON mp.manual_proposal_id = pr.proposal_id
         AND mp.environment_binding_digest = pr.environment_binding_digest
        WHERE pr.registration_id = queue_version_registration.proposal_ref
          AND pr.environment_binding_digest = queue_version_registration.environment_binding_digest
          AND cmd_sec.verify_current_principal(
                mp.environment_binding_digest,
                mp.proposer_principal_id,
                mp.proposer_principal_kind,
                mp.proposer_verified_identity_ref,
                ARRAY['MANUAL_PROPOSER']
              )
      ))
);""",
    """CREATE POLICY mp_select_policy ON cmd_core.manual_proposal_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       manual_proposal_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','ANALYST_REVIEWER','OWNER_APPROVER',
             'CMD_EXECUTOR','CMD_AUDIT_READER']
     )
  OR cmd_sec.verify_current_principal(
       manual_proposal_ledger.environment_binding_digest,
       manual_proposal_ledger.proposer_principal_id,
       manual_proposal_ledger.proposer_principal_kind,
       manual_proposal_ledger.proposer_verified_identity_ref,
       ARRAY['MANUAL_PROPOSER']
     )
);""",
    """CREATE POLICY oa_select_policy ON cmd_core.owner_approval_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       owner_approval_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','OWNER_APPROVER','CMD_EXECUTOR','CMD_AUDIT_READER']
     )
);""",
    """CREATE POLICY cg_select_policy ON cmd_core.command_group_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       command_group_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','ANALYST_REVIEWER','OWNER_APPROVER',
             'CMD_EXECUTOR','CMD_AUDIT_READER']
     )
);""",
    """CREATE POLICY ca_select_policy ON cmd_core.command_attempt_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       command_attempt_ledger.environment_binding_digest,
       ARRAY['CMD_EXECUTOR','CMD_AUDIT_READER','CMD_FAILURE_AUDITOR']
     )
);""",
    """CREATE POLICY spa_select_policy ON cmd_core.snapshot_production_attempt_ledger FOR SELECT USING (
  cmd_sec.verify_current_principal_role(
    snapshot_production_attempt_ledger.environment_binding_digest,
    ARRAY['CMD_EXECUTOR','CMD_RUN_AUTHORIZER','CMD_INITIALIZATION_AUTHORIZER',
          'CMD_FAILURE_AUDITOR','CMD_AUDIT_READER']
  )
  OR (snapshot_production_attempt_ledger.production_kind = 'RW_OBSERVATION'
      AND cmd_sec.verify_current_principal(
            snapshot_production_attempt_ledger.environment_binding_digest,
            snapshot_production_attempt_ledger.actor_principal_id,
            snapshot_production_attempt_ledger.actor_principal_kind,
            snapshot_production_attempt_ledger.actor_verified_identity_ref,
            ARRAY['RW_OBSERVATION_PRODUCER']
          ))
);""",
    """CREATE POLICY ar_select_policy ON cmd_core.analyst_review_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       analyst_review_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','ANALYST_REVIEWER','OWNER_APPROVER','CMD_EXECUTOR','CMD_AUDIT_READER']
     )
);""",
    """CREATE POLICY ode_select_policy ON cmd_core.owner_decision_event_ledger FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       owner_decision_event_ledger.environment_binding_digest,
       ARRAY['CMD_DRAFT_BUILDER','OWNER_APPROVER','CMD_EXECUTOR','CMD_AUDIT_READER']
     )
);""",
    """CREATE POLICY proposal_registration_insert_policy
  ON cmd_core.proposal_registration
  FOR INSERT
  WITH CHECK (
    (proposal_registration.proposal_source_kind = 'SYSTEM'
      AND cmd_sec.verify_current_principal(
            proposal_registration.environment_binding_digest,
            proposal_registration.producer_principal_id,
            proposal_registration.producer_principal_kind,
            proposal_registration.producer_verified_identity_ref,
            ARRAY['SYSTEM_PROPOSAL_PRODUCER']
          ))
    OR
    (proposal_registration.proposal_source_kind = 'MANUAL'
      AND cmd_sec.verify_current_principal(
            proposal_registration.environment_binding_digest,
            proposal_registration.producer_principal_id,
            proposal_registration.producer_principal_kind,
            proposal_registration.producer_verified_identity_ref,
            ARRAY['MANUAL_PROPOSER']
          ))
    OR
    (proposal_registration.proposal_source_kind = 'ANALYST_R2_PROMOTION'
      AND proposal_registration.proposal_kind = 'R2_FADE_CANDIDATE_PROMOTION'
      AND cmd_sec.verify_current_principal(
            proposal_registration.environment_binding_digest,
            proposal_registration.producer_principal_id,
            proposal_registration.producer_principal_kind,
            proposal_registration.producer_verified_identity_ref,
            ARRAY['ANALYST_REVIEWER']
          ))
    OR
    (proposal_registration.proposal_source_kind = 'OP_OPINION'
      AND cmd_sec.verify_current_principal(
            proposal_registration.environment_binding_digest,
            proposal_registration.producer_principal_id,
            proposal_registration.producer_principal_kind,
            proposal_registration.producer_verified_identity_ref,
            ARRAY['AI_OP']
          ))
  );""",
    """CREATE POLICY proposal_registration_select_policy
  ON cmd_core.proposal_registration
  FOR SELECT
  USING (
    current_user = 'cmd_rls_func_owner'
    OR cmd_sec.verify_current_principal_role(
      proposal_registration.environment_binding_digest,
      ARRAY['CMD_DRAFT_BUILDER','ANALYST_REVIEWER','OWNER_APPROVER','CMD_EXECUTOR','CMD_AUDIT_READER']
    )
    OR cmd_sec.verify_current_principal(
         proposal_registration.environment_binding_digest,
         proposal_registration.producer_principal_id,
         proposal_registration.producer_principal_kind,
         proposal_registration.producer_verified_identity_ref,
         ARRAY['SYSTEM_PROPOSAL_PRODUCER','MANUAL_PROPOSER','AI_OP','ANALYST_REVIEWER']
       )
  );""",
    """CREATE POLICY qve_insert_policy
  ON cmd_core.queue_version_event_ledger
  FOR INSERT
  WITH CHECK (
    (queue_version_event_ledger.event_kind = 'ENQUEUED_PENDING'
      AND queue_version_event_ledger.held_reason IS NULL
      AND queue_version_event_ledger.held_from_state IS NULL
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['CMD_DRAFT_BUILDER']
          ))
    OR
    (queue_version_event_ledger.event_kind = 'ENQUEUED_HELD'
      AND queue_version_event_ledger.held_reason IS NOT NULL
      AND queue_version_event_ledger.held_from_state = 'PENDING_REVIEW'
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['CMD_DRAFT_BUILDER']
          ))
    OR
    (queue_version_event_ledger.event_kind = 'HELD_RELEASED_TO_PRIOR_STATE'
      AND queue_version_event_ledger.held_from_state = 'PENDING_REVIEW'
      AND queue_version_event_ledger.linked_record_ref IS NOT NULL
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['ANALYST_REVIEWER']
          ))
    OR
    (queue_version_event_ledger.event_kind = 'MARKED_NOT_SELECTED'
      AND queue_version_event_ledger.linked_record_ref IS NOT NULL
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['ANALYST_REVIEWER']
          ))
    OR
    (queue_version_event_ledger.event_kind IN (
        'ANALYST_CONFIRMED', 'ANALYST_REJECTED'
      )
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['ANALYST_REVIEWER']
          )
      AND cmd_sec.verify_qve_event_link(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.event_kind,
            queue_version_event_ledger.queue_version_id,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.linked_record_kind,
            queue_version_event_ledger.linked_record_ref
          ))
    OR
    (queue_version_event_ledger.event_kind IN (
        'OWNER_APPROVED', 'OWNER_APPROVED_DIRECT', 'OWNER_NOT_APPROVED', 'OWNER_CONFIRMED_R2_FADE_CANDIDATE'
      )
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['OWNER_APPROVER']
          )
      AND cmd_sec.verify_qve_event_link(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.event_kind,
            queue_version_event_ledger.queue_version_id,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.linked_record_kind,
            queue_version_event_ledger.linked_record_ref
          ))
    OR
    (queue_version_event_ledger.event_kind = 'WITHDRAWN'
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['MANUAL_PROPOSER', 'ANALYST_REVIEWER', 'OWNER_APPROVER']
          )
      AND cmd_sec.verify_qve_event_link(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.event_kind,
            queue_version_event_ledger.queue_version_id,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.linked_record_kind,
            queue_version_event_ledger.linked_record_ref
          ))
    OR
    (queue_version_event_ledger.event_kind = 'COMMAND_APPLIED'
      AND queue_version_event_ledger.linked_record_ref IS NOT NULL
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['CMD_EXECUTOR']
          )
      AND cmd_sec.verify_qve_event_link(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.event_kind,
            queue_version_event_ledger.queue_version_id,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.linked_record_kind,
            queue_version_event_ledger.linked_record_ref
          ))
    OR
    (queue_version_event_ledger.event_kind = 'COMMAND_BLOCKED_TERMINAL'
      AND cmd_sec.verify_current_principal(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.actor_principal_id,
            queue_version_event_ledger.actor_principal_kind,
            queue_version_event_ledger.actor_verified_identity_ref,
            ARRAY['CMD_FAILURE_AUDITOR']
          )
      AND cmd_sec.verify_command_blocked_terminal_release(
            queue_version_event_ledger.environment_binding_digest,
            queue_version_event_ledger.queue_version_id,
            queue_version_event_ledger.linked_record_kind,
            queue_version_event_ledger.linked_record_ref
          ))
  );""",
    """CREATE POLICY care_insert_policy
  ON cmd_core.command_attempt_result_event_ledger
  FOR INSERT
  WITH CHECK (
    (cmd_sec.verify_current_principal(
       command_attempt_result_event_ledger.environment_binding_digest,
       command_attempt_result_event_ledger.recorded_by_principal_id,
       command_attempt_result_event_ledger.recorded_by_principal_kind,
       command_attempt_result_event_ledger.recorded_by_verified_identity_ref,
       ARRAY['CMD_EXECUTOR']
     )
     AND command_attempt_result_event_ledger.result_status IN ('SUCCEEDED', 'COMMIT_UNKNOWN')
     AND command_attempt_result_event_ledger.recorded_by_principal_id = command_attempt_result_event_ledger.executor_principal_id
     AND command_attempt_result_event_ledger.recorded_by_principal_kind = command_attempt_result_event_ledger.executor_principal_kind
     AND command_attempt_result_event_ledger.recorded_by_verified_identity_ref = command_attempt_result_event_ledger.executor_verified_identity_ref
     AND (
       (command_attempt_result_event_ledger.result_status = 'SUCCEEDED'
         AND command_attempt_result_event_ledger.attempt_termination_kind = 'NORMAL_COMPLETION'
         AND command_attempt_result_event_ledger.receipt_ref IS NOT NULL
         AND command_attempt_result_event_ledger.failure_audit_ref IS NULL)
       OR
       (command_attempt_result_event_ledger.result_status = 'COMMIT_UNKNOWN'
         AND command_attempt_result_event_ledger.attempt_termination_kind IS NULL
         AND command_attempt_result_event_ledger.receipt_ref IS NULL
         AND command_attempt_result_event_ledger.failure_audit_ref IS NULL)
     ))
    OR
    (cmd_sec.verify_current_principal(
       command_attempt_result_event_ledger.environment_binding_digest,
       command_attempt_result_event_ledger.recorded_by_principal_id,
       command_attempt_result_event_ledger.recorded_by_principal_kind,
       command_attempt_result_event_ledger.recorded_by_verified_identity_ref,
       ARRAY['CMD_FAILURE_AUDITOR']
     )
     AND command_attempt_result_event_ledger.result_status IN ('BLOCKED', 'FAILED')
     AND command_attempt_result_event_ledger.receipt_ref IS NULL
     AND command_attempt_result_event_ledger.failure_audit_ref IS NOT NULL
     AND EXISTS (
       SELECT 1 FROM cmd_core.command_attempt_ledger att
       WHERE att.attempt_id = command_attempt_result_event_ledger.attempt_id
         AND att.command_id = command_attempt_result_event_ledger.command_id
         AND att.execution_idempotency_key = command_attempt_result_event_ledger.execution_idempotency_key
         AND att.environment_binding_digest = command_attempt_result_event_ledger.environment_binding_digest
         AND att.executor_principal_id = command_attempt_result_event_ledger.executor_principal_id
         AND att.executor_principal_kind = command_attempt_result_event_ledger.executor_principal_kind
         AND att.executor_verified_identity_ref = command_attempt_result_event_ledger.executor_verified_identity_ref
     )
     AND EXISTS (
       SELECT 1 FROM cmd_core.failed_attempt_audit_ledger faa
       WHERE faa.failed_audit_id = command_attempt_result_event_ledger.failure_audit_ref
         AND faa.attempt_id = command_attempt_result_event_ledger.attempt_id
         AND faa.attempt_kind = 'COMMAND_ATTEMPT'
         AND faa.environment_binding_digest = command_attempt_result_event_ledger.environment_binding_digest
         AND faa.rollback_confirmed IS TRUE
         AND (
           (command_attempt_result_event_ledger.result_status = 'BLOCKED'
             AND faa.failure_outcome = 'BLOCKED'
             AND command_attempt_result_event_ledger.attempt_termination_kind IN ('DETERMINISTIC_REJECTION', 'WITHDRAWN_BEFORE_COMMIT', 'CONSISTENCY_VIOLATION'))
           OR
           (command_attempt_result_event_ledger.result_status = 'FAILED'
             AND faa.failure_outcome = 'FAILED'
             AND command_attempt_result_event_ledger.attempt_termination_kind = 'TECHNICAL_FAILURE')
         )
     ))
  );""",
)

# TPL-INS-SINGLE instantiations per the SS4.4.2 item-8 closure
# matrix (single-writer ledgers whose row carries the writer's
# principal triple), TPL-INS-ROLE for faa (TPL-INS-ROLE per matrix
# row 40: ARRAY['CMD_FAILURE_AUDITOR']) and TPL-INS-PROD-KIND for
# snapshot_production_attempt_ledger.
_TEMPLATE_POLICIES_SQL = (
    """
    CREATE POLICY manual_proposal_ledger_insert_policy
      ON cmd_core.manual_proposal_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal(
        manual_proposal_ledger.environment_binding_digest,
        manual_proposal_ledger.proposer_principal_id,
        manual_proposal_ledger.proposer_principal_kind,
        manual_proposal_ledger.proposer_verified_identity_ref,
        ARRAY['MANUAL_PROPOSER']
      )
    )
    """,
    """
    CREATE POLICY queue_version_registration_insert_policy
      ON cmd_core.queue_version_registration FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal_role(
        queue_version_registration.environment_binding_digest,
        ARRAY['CMD_DRAFT_BUILDER']
      )
    )
    """,
    """
    CREATE POLICY command_draft_ledger_insert_policy
      ON cmd_core.command_draft_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal(
        command_draft_ledger.environment_binding_digest,
        command_draft_ledger.submitter_principal_id,
        command_draft_ledger.submitter_principal_kind,
        command_draft_ledger.submitter_verified_identity_ref,
        ARRAY['CMD_DRAFT_BUILDER']
      )
    )
    """,
    """
    CREATE POLICY command_group_ledger_insert_policy
      ON cmd_core.command_group_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal(
        command_group_ledger.environment_binding_digest,
        command_group_ledger.builder_principal_id,
        command_group_ledger.builder_principal_kind,
        command_group_ledger.builder_verified_identity_ref,
        ARRAY['CMD_DRAFT_BUILDER']
      )
    )
    """,
    """
    CREATE POLICY owner_approval_ledger_insert_policy
      ON cmd_core.owner_approval_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal(
        owner_approval_ledger.environment_binding_digest,
        owner_approval_ledger.owner_principal_id,
        owner_approval_ledger.owner_principal_kind,
        owner_approval_ledger.owner_verified_identity_ref,
        ARRAY['OWNER_APPROVER']
      )
    )
    """,
    """
    CREATE POLICY analyst_review_ledger_insert_policy
      ON cmd_core.analyst_review_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal(
        analyst_review_ledger.environment_binding_digest,
        analyst_review_ledger.reviewer_principal_id,
        analyst_review_ledger.reviewer_principal_kind,
        analyst_review_ledger.reviewer_verified_identity_ref,
        ARRAY['ANALYST_REVIEWER']
      )
    )
    """,
    """
    CREATE POLICY owner_decision_event_ledger_insert_policy
      ON cmd_core.owner_decision_event_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal(
        owner_decision_event_ledger.environment_binding_digest,
        owner_decision_event_ledger.owner_principal_id,
        owner_decision_event_ledger.owner_principal_kind,
        owner_decision_event_ledger.owner_verified_identity_ref,
        ARRAY['OWNER_APPROVER']
      )
    )
    """,
    """
    CREATE POLICY command_attempt_ledger_insert_policy
      ON cmd_core.command_attempt_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal(
        command_attempt_ledger.environment_binding_digest,
        command_attempt_ledger.executor_principal_id,
        command_attempt_ledger.executor_principal_kind,
        command_attempt_ledger.executor_verified_identity_ref,
        ARRAY['CMD_EXECUTOR']
      )
    )
    """,
    """
    CREATE POLICY failed_attempt_audit_ledger_insert_policy
      ON cmd_core.failed_attempt_audit_ledger FOR INSERT WITH CHECK (
      cmd_sec.verify_current_principal_role(
        failed_attempt_audit_ledger.environment_binding_digest,
        ARRAY['CMD_FAILURE_AUDITOR']
      )
    )
    """,
    """
    CREATE POLICY snapshot_production_attempt_ledger_insert_policy
      ON cmd_core.snapshot_production_attempt_ledger
      FOR INSERT WITH CHECK (
      (snapshot_production_attempt_ledger.production_kind
         IN ('DERIVATION', 'INITIALIZATION')
       AND cmd_sec.verify_current_principal(
             snapshot_production_attempt_ledger
               .environment_binding_digest,
             snapshot_production_attempt_ledger.actor_principal_id,
             snapshot_production_attempt_ledger.actor_principal_kind,
             snapshot_production_attempt_ledger
               .actor_verified_identity_ref,
             ARRAY['CMD_EXECUTOR']
           ))
      OR
      (snapshot_production_attempt_ledger.production_kind
         = 'RW_OBSERVATION'
       AND cmd_sec.verify_current_principal(
             snapshot_production_attempt_ledger
               .environment_binding_digest,
             snapshot_production_attempt_ledger.actor_principal_id,
             snapshot_production_attempt_ledger.actor_principal_kind,
             snapshot_production_attempt_ledger
               .actor_verified_identity_ref,
             ARRAY['RW_OBSERVATION_PRODUCER']
           ))
    )
    """,
)

_POLICY_NAMES = (
    "care_select_policy", "faa_select_policy", "cd_select_policy",
    "qve_select_policy", "qvr_select_policy", "mp_select_policy",
    "oa_select_policy", "cg_select_policy", "ca_select_policy",
    "spa_select_policy", "ar_select_policy", "ode_select_policy",
    "proposal_registration_insert_policy",
    "proposal_registration_select_policy",
    "qve_insert_policy", "care_insert_policy",
    "manual_proposal_ledger_insert_policy",
    "queue_version_registration_insert_policy",
    "command_draft_ledger_insert_policy",
    "command_group_ledger_insert_policy",
    "owner_approval_ledger_insert_policy",
    "analyst_review_ledger_insert_policy",
    "owner_decision_event_ledger_insert_policy",
    "command_attempt_ledger_insert_policy",
    "failed_attempt_audit_ledger_insert_policy",
    "snapshot_production_attempt_ledger_insert_policy",
)

_POLICY_TABLE = {
    "care_select_policy": "command_attempt_result_event_ledger",
    "care_insert_policy": "command_attempt_result_event_ledger",
    "faa_select_policy": "failed_attempt_audit_ledger",
    "failed_attempt_audit_ledger_insert_policy":
        "failed_attempt_audit_ledger",
    "cd_select_policy": "command_draft_ledger",
    "command_draft_ledger_insert_policy": "command_draft_ledger",
    "qve_select_policy": "queue_version_event_ledger",
    "qve_insert_policy": "queue_version_event_ledger",
    "qvr_select_policy": "queue_version_registration",
    "queue_version_registration_insert_policy":
        "queue_version_registration",
    "mp_select_policy": "manual_proposal_ledger",
    "manual_proposal_ledger_insert_policy": "manual_proposal_ledger",
    "oa_select_policy": "owner_approval_ledger",
    "owner_approval_ledger_insert_policy": "owner_approval_ledger",
    "cg_select_policy": "command_group_ledger",
    "command_group_ledger_insert_policy": "command_group_ledger",
    "ca_select_policy": "command_attempt_ledger",
    "command_attempt_ledger_insert_policy": "command_attempt_ledger",
    "spa_select_policy": "snapshot_production_attempt_ledger",
    "snapshot_production_attempt_ledger_insert_policy":
        "snapshot_production_attempt_ledger",
    "ar_select_policy": "analyst_review_ledger",
    "analyst_review_ledger_insert_policy": "analyst_review_ledger",
    "ode_select_policy": "owner_decision_event_ledger",
    "owner_decision_event_ledger_insert_policy":
        "owner_decision_event_ledger",
    "proposal_registration_insert_policy": "proposal_registration",
    "proposal_registration_select_policy": "proposal_registration",
}

# SS8.6 table privileges for the thirteen ledgers: (table, SELECT
# groups, INSERT groups).  Privileges are granted to group roles;
# row visibility is then decided by the RLS policies above.
_GRANTS = (
    ("proposal_registration",
     ("SYSTEM_PROPOSAL_PRODUCER", "MANUAL_PROPOSER", "AI_OP",
      "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
      "CMD_EXECUTOR", "CMD_AUDIT_READER"),
     ("SYSTEM_PROPOSAL_PRODUCER", "MANUAL_PROPOSER",
      "ANALYST_REVIEWER", "AI_OP")),
    ("manual_proposal_ledger",
     ("MANUAL_PROPOSER", "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER",
      "OWNER_APPROVER", "CMD_EXECUTOR", "CMD_AUDIT_READER"),
     ("MANUAL_PROPOSER",)),
    ("queue_version_registration",
     ("MANUAL_PROPOSER", "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER",
      "OWNER_APPROVER", "CMD_EXECUTOR", "CMD_AUDIT_READER"),
     ("CMD_DRAFT_BUILDER",)),
    ("queue_version_event_ledger",
     ("MANUAL_PROPOSER", "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER",
      "OWNER_APPROVER", "CMD_EXECUTOR", "CMD_FAILURE_AUDITOR",
      "CMD_AUDIT_READER"),
     ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "MANUAL_PROPOSER",
      "OWNER_APPROVER", "CMD_EXECUTOR", "CMD_FAILURE_AUDITOR")),
    ("command_group_ledger",
     ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
      "CMD_EXECUTOR", "CMD_AUDIT_READER"),
     ("CMD_DRAFT_BUILDER",)),
    ("command_draft_ledger",
     ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
      "CMD_EXECUTOR", "CMD_AUDIT_READER"),
     ("CMD_DRAFT_BUILDER",)),
    ("command_attempt_ledger",
     ("CMD_EXECUTOR", "CMD_AUDIT_READER", "CMD_FAILURE_AUDITOR"),
     ("CMD_EXECUTOR",)),
    ("command_attempt_result_event_ledger",
     ("CMD_EXECUTOR", "CMD_AUDIT_READER", "CMD_FAILURE_AUDITOR"),
     ("CMD_EXECUTOR", "CMD_FAILURE_AUDITOR")),
    ("failed_attempt_audit_ledger",
     ("CMD_DRAFT_BUILDER", "CMD_EXECUTOR", "RW_OBSERVATION_PRODUCER",
      "CMD_FAILURE_AUDITOR", "CMD_AUDIT_READER",
      "CMD_STOP_CONTROLLER"),
     ("CMD_FAILURE_AUDITOR",)),
    ("owner_approval_ledger",
     ("CMD_DRAFT_BUILDER", "OWNER_APPROVER", "CMD_EXECUTOR",
      "CMD_AUDIT_READER"),
     ("OWNER_APPROVER",)),
    ("analyst_review_ledger",
     ("CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
      "CMD_EXECUTOR", "CMD_AUDIT_READER"),
     ("ANALYST_REVIEWER",)),
    ("owner_decision_event_ledger",
     ("CMD_DRAFT_BUILDER", "OWNER_APPROVER", "CMD_EXECUTOR",
      "CMD_AUDIT_READER"),
     ("OWNER_APPROVER",)),
    ("snapshot_production_attempt_ledger",
     ("CMD_EXECUTOR", "RW_OBSERVATION_PRODUCER",
      "CMD_RUN_AUTHORIZER", "CMD_INITIALIZATION_AUTHORIZER",
      "CMD_FAILURE_AUDITOR", "CMD_AUDIT_READER"),
     ("CMD_EXECUTOR", "RW_OBSERVATION_PRODUCER")),
)


def _grants_sql() -> list:
    statements = []
    all_groups = sorted({g for _, g, _ in identity.PRINCIPALS})
    for table in DOMAIN_TABLES:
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
    owner_tables = ", ".join(
        f"cmd_core.{t}" for t in OWNER_READ_TABLES)
    statements.append(
        f"GRANT SELECT ON TABLE {owner_tables} TO cmd_rls_func_owner")
    return statements


def deploy_domain(dbname: str, env_tag: str = "iso") -> dict:
    """Idempotently deploy the batch-2 ledgers, functions (C)-(F),
    policies and grants into a whitelist target database (iso:
    alphapilot_cmd_iso_*; formal: exactly alphapilot_m12) whose
    batch-1 identity trust root is already deployed."""
    identity.check_deploy_target(dbname, env_tag)
    conn = identity.admin_connection(dbname)
    try:
        with conn.cursor() as cur:
            for statement in _DDL:
                cur.execute(statement)
            cur.execute(_QVE_INDEX_SQL)
            for table in DOMAIN_TABLES:
                cur.execute(
                    f"ALTER TABLE cmd_core.{table} "
                    f"OWNER TO cmd_table_owner")
                cur.execute(
                    f"ALTER TABLE cmd_core.{table} "
                    f"ENABLE ROW LEVEL SECURITY")
                cur.execute(
                    f"ALTER TABLE cmd_core.{table} "
                    f"FORCE ROW LEVEL SECURITY")
            for statement in _FUNCTIONS_SQL:
                cur.execute(statement)
            for name in _POLICY_NAMES:
                cur.execute(
                    f"DROP POLICY IF EXISTS {name} "
                    f"ON cmd_core.{_POLICY_TABLE[name]}")
            for statement in _POLICIES_SQL + _TEMPLATE_POLICIES_SQL:
                cur.execute(statement)
            for statement in _grants_sql():
                cur.execute(statement)
            cur.execute(identity.IMMUTABLE_FUNCTION_SQL)
            for statement in identity.immutable_trigger_statements(
                    DOMAIN_TABLES):
                cur.execute(statement)
        conn.commit()
    finally:
        conn.close()
    return {
        "tables": len(DOMAIN_TABLES),
        "functions": len(_FUNCTIONS_SQL),
        "policies": len(_POLICY_NAMES),
    }


# ---------------------------------------------------------------------------
# Live fixtures (probe support)
#
# Every fixture row is inserted through its design writer's own
# RLS-checked login session -- never through the admin connection.
# The admin connection is used only to test row existence for
# idempotent re-runs.  Fixture identifier and digest values for
# objects without a SS7.4.1 registered key set (proposal_digest,
# manual-proposal payload_digest, qve event_digest, spa
# production_digest) are sha256 values over a fixed label string;
# they are registered as S3-REG-09.  Objects with a registered key
# set carry digests recomputed through core.contracts.cmd.digest_of.
# ---------------------------------------------------------------------------

import hashlib
import json

from psycopg2.extras import Json


def _fixture_digest(label: str) -> str:
    return hashlib.sha256(label.encode("utf-8")).hexdigest()


_FIXTURE_EPOCH = datetime(2026, 12, 22, 0, 0, 0,
                          tzinfo=timezone.utc)
_fixture_tick = [0]


def _now() -> datetime:
    """Deterministic fixture clock: registered digests embed these
    timestamps, so re-runs must recompute the identical values
    (batch-1 readback discipline).  Each call advances one second
    from the fixed fixture epoch."""
    _fixture_tick[0] += 1
    from datetime import timedelta

    return _FIXTURE_EPOCH + timedelta(seconds=_fixture_tick[0])


def _jsonable(value):
    """JSON-safe copy of a digest field dict for jsonb storage
    (tuples become arrays, dates become ISO strings)."""
    if isinstance(value, dict):
        return {k: _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (datetime,)):
        return value.astimezone(timezone.utc).isoformat()
    if hasattr(value, "isoformat") and not isinstance(value, str):
        return value.isoformat()
    return value


class DomainFixtures:
    """The batch-2 live fixture chains (single command + group)."""

    AI_OP = "ai_op_01"
    SPP = "system_proposal_producer_01"
    MP = "manual_proposer_01"
    CDB = "cmd_draft_builder_01"
    AR = "analyst_reviewer_01"
    OA = "owner_approver_01"
    CE = "cmd_executor_01"
    CFA = "cmd_failure_auditor_01"
    RWOP = "rw_observation_producer_01"

    KIND_OF = {pid: kind for kind, _g, pid in identity.PRINCIPALS}

    def __init__(self, dbname: str, binding):
        self.dbname = dbname
        self.binding = binding
        self.env = binding.binding_digest
        self.ids = {}

    # -- plumbing ------------------------------------------------------

    def _ref(self, principal_id: str) -> str:
        return identity.registration_id_for(principal_id)

    def _triple(self, principal_id: str):
        return (principal_id, self.KIND_OF[principal_id],
                self._ref(principal_id))

    def _exists(self, table: str, key_col: str, key: str) -> bool:
        conn = identity.admin_connection(self.dbname)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT count(*) FROM cmd_core.{table} "
                    f"WHERE {key_col} = %s", (key,))
                return int(cur.fetchone()[0]) > 0
        finally:
            conn.close()

    def _insert_as(self, principal_id: str, sql: str, params) -> None:
        conn = identity.role_connection(self.dbname, principal_id)
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
            conn.commit()
        finally:
            conn.close()

    def _insert_if_absent(self, principal_id: str, table: str,
                          key_col: str, key: str, sql: str,
                          params) -> None:
        if not self._exists(table, key_col, key):
            self._insert_as(principal_id, sql, params)

    # -- proposal registrations ----------------------------------------

    def _register_proposal(self, writer, registration_id, proposal_id,
                           proposal_kind, source_kind, proposal_digest,
                           producer_module, pinned_ref, target_key,
                           original_trade_date=None):
        pid, kind, ref = self._triple(writer)
        registered_at = _now()
        exact_key = {
            "producer_module_or_source":
                producer_module if producer_module else kind,
            "proposal_id": proposal_id,
            "pinned_version_ref":
                pinned_ref if pinned_ref else f"pin:{proposal_id}",
        }
        exact_key_dto = ExactProposalKey(
            producer_module_or_source=exact_key[
                "producer_module_or_source"],
            proposal_id=exact_key["proposal_id"],
            pinned_version_ref=exact_key["pinned_version_ref"])
        fields = {
            "environment_binding": self.env,
            "exact_proposal_key": exact_key_dto,
            "original_trade_date": original_trade_date,
            "pinned_version_ref": pinned_ref,
            "producer_module": producer_module,
            "producer_principal_id": pid,
            "producer_principal_kind": kind,
            "producer_verified_identity_ref": ref,
            "proposal_digest": proposal_digest,
            "proposal_id": proposal_id,
            "proposal_kind": proposal_kind,
            "proposal_source_kind": source_kind,
            "proposal_version": 1,
            "registered_at": registered_at,
            "registration_id": registration_id,
            "target_identity_key": target_key,
        }
        digest = digest_of("ProposalRegistration", fields)
        self._insert_if_absent(
            writer, "proposal_registration", "registration_id",
            registration_id,
            """
            INSERT INTO cmd_core.proposal_registration (
                registration_id, environment_binding_digest,
                exact_proposal_key, proposal_id, proposal_kind,
                proposal_source_kind, proposal_version,
                proposal_digest, pinned_version_ref, producer_module,
                producer_principal_id, producer_principal_kind,
                producer_verified_identity_ref, original_trade_date,
                target_identity_key, registered_at,
                registration_digest)
            VALUES (%s, %s, %s, %s, %s, %s, 1, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s)
            """,
            (registration_id, self.env, Json(exact_key), proposal_id,
             proposal_kind, source_kind, proposal_digest, pinned_ref,
             producer_module, pid, kind, ref, original_trade_date,
             target_key, registered_at, digest))
        return {"registration_id": registration_id,
                "proposal_digest": proposal_digest,
                "registration_digest": digest}

    # -- builders --------------------------------------------------------

    def build(self) -> dict:
        env = self.env
        ids = self.ids

        # Manual proposal (MANUAL_PROPOSER's own ledger row).
        mp_payload = {"fixture": "cmd-slice3-batch2",
                      "note": "manual proposal for the batch-2 chain"}
        mp_digest = _fixture_digest("mp-payload:mp-iso-0001")
        pid, kind, ref = self._triple(self.MP)
        self._insert_if_absent(
            self.MP, "manual_proposal_ledger", "manual_proposal_id",
            "mp-iso-0001",
            """
            INSERT INTO cmd_core.manual_proposal_ledger (
                manual_proposal_id, environment_binding_digest,
                command_kind, proposer_principal_id,
                proposer_principal_kind,
                proposer_verified_identity_ref, physical_subject_ref,
                payload, payload_digest, evidence_refs, created_at)
            VALUES (%s, %s, 'ANNOTATE_MAINLINE', %s, %s, %s,
                    'subject:mainline:iso-demo', %s, %s, '[]'::jsonb,
                    %s)
            """,
            ("mp-iso-0001", env, pid, kind, ref, Json(mp_payload),
             mp_digest, _now()))
        ids["manual_proposal_id"] = "mp-iso-0001"

        # Second manual proposal: the CBT chain needs its own
        # proposal registration (queue_version_registration is
        # unique on (environment_binding_digest, proposal_ref)).
        mp2_digest = _fixture_digest("mp-payload:mp-iso-0002")
        self._insert_if_absent(
            self.MP, "manual_proposal_ledger", "manual_proposal_id",
            "mp-iso-0002",
            """
            INSERT INTO cmd_core.manual_proposal_ledger (
                manual_proposal_id, environment_binding_digest,
                command_kind, proposer_principal_id,
                proposer_principal_kind,
                proposer_verified_identity_ref, physical_subject_ref,
                payload, payload_digest, evidence_refs, created_at)
            VALUES (%s, %s, 'ANNOTATE_MAINLINE', %s, %s, %s,
                    'subject:mainline:iso-demo', %s, %s, '[]'::jsonb,
                    %s)
            """,
            ("mp-iso-0002", env, pid, kind, ref, Json(mp_payload),
             mp2_digest, _now()))

        # DB26a: AI_OP registers its own OP_OPINION proposal.
        op_digest = _fixture_digest("proposal:opinion-iso-0001:v1")
        pr_op = self._register_proposal(
            self.AI_OP, "pr-iso-op-0001", "opinion-iso-0001",
            "OPINION_ANNOTATION", "OP_OPINION", op_digest,
            None, None, "mainline:iso-demo")
        ids["pr_op"] = pr_op

        # MANUAL registration pointing at the manual proposal row.
        mp_pr_digest = _fixture_digest("proposal:mp-iso-0001:v1")
        pr_mp = self._register_proposal(
            self.MP, "pr-iso-mp-0001", "mp-iso-0001",
            "ANNOTATE_MAINLINE", "MANUAL", mp_pr_digest,
            None, None, "mainline:iso-demo")
        ids["pr_mp"] = pr_mp

        mp2_pr_digest = _fixture_digest("proposal:mp-iso-0002:v1")
        pr_mp2 = self._register_proposal(
            self.MP, "pr-iso-mp-0002", "mp-iso-0002",
            "ANNOTATE_MAINLINE", "MANUAL", mp2_pr_digest,
            None, None, "mainline:iso-demo")
        ids["pr_mp2"] = pr_mp2

        # SYSTEM registration (producer module M08).
        sys_digest = _fixture_digest("proposal:sys-iso-0001:v1")
        pr_sys = self._register_proposal(
            self.SPP, "pr-iso-sys-0001", "sys-iso-0001",
            "ESTABLISH_MAINLINE", "SYSTEM", sys_digest,
            "M08", "m08-pin-v1", "mainline:iso-demo")
        ids["pr_sys"] = pr_sys

        # ANALYST_R2_PROMOTION registration (UB-16 carrier).
        r2_digest = _fixture_digest("proposal:r2-iso-0001:v1")
        pr_r2 = self._register_proposal(
            self.AR, "pr-iso-r2-0001", "r2-iso-0001",
            "R2_FADE_CANDIDATE_PROMOTION", "ANALYST_R2_PROMOTION",
            r2_digest, "M09", "r2-study-v1", "mainline:iso-demo")
        ids["pr_r2"] = pr_r2

        # Queue version registrations (CMD_DRAFT_BUILDER).
        for qv_id, pr, label in (
                ("qv-iso-op-0001", pr_op, "op"),
                ("qv-iso-mp-0001", pr_mp, "mp"),
                ("qv-iso-grp-0001", pr_sys, "grp"),
                ("qv-iso-cbt-0001", pr_mp2, "cbt"),
                ("qv-iso-r2-0001", pr_r2, "r2")):
            pid, kind, ref = self._triple(self.CDB)
            self._insert_if_absent(
                self.CDB, "queue_version_registration",
                "queue_version_id", qv_id,
                """
                INSERT INTO cmd_core.queue_version_registration (
                    queue_version_id, theme_id,
                    environment_binding_digest, proposal_ref,
                    proposal_version, proposal_digest,
                    queue_generation, registered_at)
                VALUES (%s, NULL, %s, %s, 1, %s, 1, %s)
                """,
                (qv_id, env, pr["registration_id"],
                 pr["proposal_digest"], _now()))
            ids[f"qv_{label}"] = qv_id

        # Analyst review CONFIRMED over the OP_OPINION proposal.
        pid, kind, ref = self._triple(self.AR)
        reviewed_at = _now()
        ar_fields = {
            "proposal_digest": op_digest,
            "proposal_ref": "pr-iso-op-0001",
            "proposal_version": 1,
            "review_decision": "CONFIRMED",
            "review_evidence_refs": ("evidence:batch2:ar-0001",),
            "review_id": "ar-iso-0001",
            "reviewed_at": reviewed_at,
            "reviewer_principal_id": pid,
            "reviewer_principal_kind": kind,
            "reviewer_verified_identity_ref": ref,
        }
        ar_digest = digest_of("AnalystReviewRecord", ar_fields)
        self._insert_if_absent(
            self.AR, "analyst_review_ledger", "review_id",
            "ar-iso-0001",
            """
            INSERT INTO cmd_core.analyst_review_ledger (
                review_id, environment_binding_digest, proposal_ref,
                proposal_version, proposal_digest, review_decision,
                review_evidence_refs, reviewer_principal_id,
                reviewer_principal_kind,
                reviewer_verified_identity_ref, reviewed_at,
                review_digest)
            VALUES (%s, %s, 'pr-iso-op-0001', 1, %s, 'CONFIRMED',
                    %s, %s, %s, %s, %s, %s)
            """,
            ("ar-iso-0001", env, op_digest,
             Json(["evidence:batch2:ar-0001"]), pid, kind, ref,
             reviewed_at, ar_digest))
        ids["ar_review"] = {"review_id": "ar-iso-0001",
                            "review_digest": ar_digest}

        return ids

    # -- drafts / approvals / group --------------------------------------

    def _draft_payload(self, command_id, command_kind, proposal_ref,
                       proposal_digest, queue_version_id,
                       command_group_id=None, group_proposal_ref=None,
                       member_order=None, member_proposal_ref=None,
                       review_ref=None):
        return {
            "affected_domains": ("REGISTRY_LIVE_IDENTITY",),
            "business_effective_date": _now().date(),
            "command_group_id": command_group_id,
            "command_kind": command_kind,
            "companion_expectations": (),
            "environment_binding": self.env,
            "expected_effect_keys": (),
            "expected_effect_specs": (),
            "expected_parent_versions": (),
            "group_proposal_ref": group_proposal_ref,
            "in_group_dependency_refs": (),
            "known_prior_command_refs": (),
            "member_order": member_order,
            "member_proposal_ref": member_proposal_ref,
            "parent_ledger_as_of": "2026-12-22T00:00:00Z",
            "prior_applied_dependency_refs": (),
            "proposal_digest": proposal_digest,
            "proposal_ref": proposal_ref,
            "proposal_version": 1,
            "queue_version_id": queue_version_id,
            "readback_matrix": (),
            "reason_ref": None,
            "review_matrix": (),
            "review_ref": review_ref,
            "target_domain": "REGISTRY_LIVE_IDENTITY",
            "target_identity_key": "mainline:iso-demo",
            "typed_payload": (),
        }

    def _insert_draft(self, command_id, command_kind, proposal_ref,
                      proposal_digest, queue_version_id,
                      command_group_id=None, group_proposal_ref=None,
                      member_order=None, member_proposal_ref=None,
                      review_ref=None):
        payload = self._draft_payload(
            command_id, command_kind, proposal_ref, proposal_digest,
            queue_version_id, command_group_id, group_proposal_ref,
            member_order, member_proposal_ref, review_ref)
        draft_digest = digest_of("CMD-COMMAND-DIGEST-v1", payload)
        pid, kind, ref = self._triple(self.CDB)
        self._insert_if_absent(
            self.CDB, "command_draft_ledger", "command_id", command_id,
            """
            INSERT INTO cmd_core.command_draft_ledger (
                command_id, command_group_id, command_kind,
                target_domain, target_identity_key, queue_version_id,
                proposal_ref, proposal_version, proposal_digest,
                group_proposal_ref, member_order, member_proposal_ref,
                environment_binding_digest,
                submission_idempotency_key, submitter_principal_id,
                submitter_principal_kind,
                submitter_verified_identity_ref, payload,
                command_digest, draft_digest, created_at)
            VALUES (%s, %s, %s, 'REGISTRY_LIVE_IDENTITY',
                    'mainline:iso-demo', %s, %s, 1, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (command_id, command_group_id, command_kind,
             queue_version_id, proposal_ref, proposal_digest,
             group_proposal_ref, member_order, member_proposal_ref,
             self.env, f"submit:{command_id}", pid, kind, ref,
             Json(_jsonable(payload)), draft_digest, draft_digest, _now()))
        return draft_digest

    def _insert_approval(self, approval_id, command_id, command_digest,
                         command_group_id=None, group_digest=None,
                         member_command_ids=None,
                         group_proposal_ref=None,
                         review_ref=None, review_digest=None,
                         review_mode="ANALYST_REVIEWED"):
        pid, kind, ref = self._triple(self.OA)
        ar_pid, ar_kind, _ar_ref = self._triple(self.AR)
        approved_at = _now()
        fields = {
            "approval_decision": "APPROVED",
            "approval_id": approval_id,
            "approval_purpose_kind": "EXECUTION_APPROVAL",
            "approved_at": approved_at,
            "approved_command_item_id": command_id,
            "business_effective_date": approved_at.date(),
            "command_digest": command_digest,
            "command_group_id": command_group_id,
            "command_id": command_id,
            "companion_expectations": (),
            "direct_ruling_basis_refs": (),
            "direct_ruling_declaration": None,
            "environment_binding": self.env,
            "expected_parent_versions": (),
            "group_digest": group_digest,
            "member_command_ids": (
                tuple(member_command_ids)
                if member_command_ids is not None else None),
            "owner_principal_id": pid,
            "owner_principal_kind": kind,
            "owner_verified_identity_ref": ref,
            "readback_matrix": (),
            "review_digest": review_digest,
            "review_matrix": (),
            "review_mode": review_mode,
            "review_ref": review_ref,
            "reviewer_principal_id": ar_pid,
            "reviewer_principal_kind": ar_kind,
        }
        approval_digest = digest_of("OwnerApprovalRecord", fields)
        self._insert_if_absent(
            self.OA, "owner_approval_ledger", "approval_id",
            approval_id,
            """
            INSERT INTO cmd_core.owner_approval_ledger (
                approval_id, command_id, command_group_id,
                approval_decision, approval_purpose_kind,
                command_digest, approved_command_item_id,
                group_proposal_ref, group_digest, member_command_ids,
                companion_expectations, expected_parent_versions,
                readback_matrix, review_matrix,
                reviewer_principal_id, reviewer_principal_kind,
                review_ref, review_digest, review_mode,
                direct_ruling_basis_refs,
                direct_ruling_declaration, business_effective_date,
                owner_principal_id, owner_principal_kind,
                owner_verified_identity_ref,
                environment_binding_digest, approved_at,
                approval_digest)
            VALUES (%s, %s, %s, 'APPROVED', 'EXECUTION_APPROVAL',
                    %s, %s, %s, %s, %s, '[]'::jsonb, '[]'::jsonb,
                    '[]'::jsonb, '[]'::jsonb, %s, %s, %s, %s, %s,
                    '[]'::jsonb, NULL, %s, %s, %s, %s, %s, %s, %s)
            """,
            (approval_id, command_id, command_group_id,
             command_digest, command_id, group_proposal_ref,
             group_digest,
             member_command_ids,
             ar_pid, ar_kind, review_ref, review_digest, review_mode,
             approved_at.date(), pid, kind, ref, self.env,
             approved_at, approval_digest))
        return approval_digest

    def build_drafts_and_approvals(self) -> dict:
        ids = self.ids
        op_digest = _fixture_digest("proposal:opinion-iso-0001:v1")
        sys_digest = _fixture_digest("proposal:sys-iso-0001:v1")

        d_single = self._insert_draft(
            "cmd-iso-0001", "ANNOTATE_MAINLINE", "pr-iso-op-0001",
            op_digest, "qv-iso-op-0001", review_ref="ar-iso-0001")
        ids["draft_single_digest"] = d_single
        self._insert_approval(
            "oa-iso-0001", "cmd-iso-0001", d_single,
            review_ref="ar-iso-0001",
            review_digest=ids["ar_review"]["review_digest"])
        ids["approval_single"] = "oa-iso-0001"

        # Dedicated chain for the COMMAND_BLOCKED_TERMINAL probe
        # step: its terminal event must not disturb the (E) single
        # branch's queue version on probe re-runs.
        mp2_pr_digest = _fixture_digest("proposal:mp-iso-0002:v1")
        d_cbt = self._insert_draft(
            "cmd-iso-0002", "ANNOTATE_MAINLINE", "pr-iso-mp-0002",
            mp2_pr_digest, "qv-iso-cbt-0001")
        ids["draft_cbt_digest"] = d_cbt
        self._insert_approval("oa-iso-0002", "cmd-iso-0002", d_cbt)
        ids["approval_cbt"] = "oa-iso-0002"

        d1 = self._insert_draft(
            "cmd-iso-1001", "ESTABLISH_MAINLINE", "pr-iso-sys-0001",
            sys_digest, "qv-iso-grp-0001",
            command_group_id="grp-iso-0001",
            group_proposal_ref="gpr-iso-0001", member_order=1,
            member_proposal_ref="sys-iso-0001")
        d2 = self._insert_draft(
            "cmd-iso-1002", "ESTABLISH_MAINLINE", "pr-iso-sys-0001",
            sys_digest, "qv-iso-grp-0001",
            command_group_id="grp-iso-0001",
            group_proposal_ref="gpr-iso-0001", member_order=2,
            member_proposal_ref="sys-iso-0001")
        ids["draft_group_digests"] = [d1, d2]

        pid, kind, ref = self._triple(self.CDB)
        created_at = _now()
        group_fields = {
            "builder_principal_id": pid,
            "builder_principal_kind": kind,
            "builder_verified_identity_ref": ref,
            "command_group_id": "grp-iso-0001",
            "created_at": created_at,
            "environment_binding": self.env,
            "execution_order": ("cmd-iso-1001", "cmd-iso-1002"),
            "expected_parent_versions": (),
            "group_proposal_digest":
                _fixture_digest("group-proposal:gpr-iso-0001"),
            "group_proposal_ref": "gpr-iso-0001",
            "member_command_ids": ("cmd-iso-1001", "cmd-iso-1002"),
            "member_item_digests": (d1, d2),
        }
        group_digest = digest_of("CommandGroup", group_fields)
        self._insert_if_absent(
            self.CDB, "command_group_ledger", "command_group_id",
            "grp-iso-0001",
            """
            INSERT INTO cmd_core.command_group_ledger (
                command_group_id, environment_binding_digest,
                group_proposal_ref, group_proposal_digest,
                member_command_ids, execution_order,
                member_item_digests, builder_principal_id,
                builder_principal_kind,
                builder_verified_identity_ref, group_digest,
                created_at)
            VALUES (%s, %s, 'gpr-iso-0001', %s, %s, %s, %s, %s, %s,
                    %s, %s, %s)
            """,
            ("grp-iso-0001", self.env,
             _fixture_digest("group-proposal:gpr-iso-0001"),
             ["cmd-iso-1001", "cmd-iso-1002"],
             ["cmd-iso-1001", "cmd-iso-1002"], [d1, d2],
             pid, kind, ref, group_digest, created_at))
        ids["group_digest"] = group_digest

        self._insert_approval(
            "oa-iso-grp-0001", "grp-iso-0001", d1,
            command_group_id="grp-iso-0001", group_digest=group_digest,
            member_command_ids=["cmd-iso-1001", "cmd-iso-1002"],
            group_proposal_ref="gpr-iso-0001")
        self._insert_approval(
            "oa-iso-grp-1001", "cmd-iso-1001", d1,
            command_group_id="grp-iso-0001", group_digest=group_digest,
            member_command_ids=["cmd-iso-1001", "cmd-iso-1002"],
            group_proposal_ref="gpr-iso-0001")
        self._insert_approval(
            "oa-iso-grp-1002", "cmd-iso-1002", d2,
            command_group_id="grp-iso-0001", group_digest=group_digest,
            member_command_ids=["cmd-iso-1001", "cmd-iso-1002"],
            group_proposal_ref="gpr-iso-0001")
        ids["approval_group"] = "oa-iso-grp-0001"
        return ids

    # -- attempts / audits / result events --------------------------------

    def _insert_attempt(self, attempt_id, command_id, command_digest,
                        group_attempt_id=None, command_group_id=None):
        pid, kind, ref = self._triple(self.CE)
        started_at = _now()
        fields = {
            "attempt_id": attempt_id,
            "attempt_started_at": started_at,
            "command_digest": command_digest,
            "command_group_id": command_group_id,
            "command_id": command_id,
            "environment_binding": self.env,
            "execution_idempotency_key": f"idem:{attempt_id}",
            "executor_principal_id": pid,
            "executor_principal_kind": kind,
            "executor_verified_identity_ref": ref,
            "group_attempt_id": group_attempt_id,
        }
        attempt_digest = digest_of("CommandAttempt", fields)
        self._insert_if_absent(
            self.CE, "command_attempt_ledger", "attempt_id",
            attempt_id,
            """
            INSERT INTO cmd_core.command_attempt_ledger (
                attempt_id, group_attempt_id, command_group_id,
                command_id, execution_idempotency_key, command_digest,
                executor_principal_id, executor_principal_kind,
                executor_verified_identity_ref,
                environment_binding_digest, attempt_started_at,
                attempt_digest)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (attempt_id, group_attempt_id, command_group_id,
             command_id, f"idem:{attempt_id}", command_digest,
             pid, kind, ref, self.env, started_at, attempt_digest))
        return attempt_digest

    def _insert_failure_audit(self, failed_audit_id, attempt_id,
                              command_id):
        pid, kind, ref = self._triple(self.CFA)
        observed_at = _now()
        fields = {
            "attempt_id": attempt_id,
            "attempt_kind": "COMMAND_ATTEMPT",
            "command_id": command_id,
            "environment_binding": self.env,
            "failed_audit_id": failed_audit_id,
            "failure_class": "EXECUTION_FAILURE",
            "failure_code": "DETERMINISTIC_REJECTION",
            "failure_detail_ref": f"fixture:rejection:{failed_audit_id}",
            "failure_outcome": "BLOCKED",
            "observed_at": observed_at,
            "principal_id": pid,
            "principal_kind": kind,
            "principal_verified_identity_ref": ref,
            "production_manifest_ref": None,
            "request_ref": f"req:rejection:{failed_audit_id}",
            "rollback_confirmed": True,
        }
        audit_digest = digest_of("FailedAttemptAuditRecord", fields)
        self._insert_if_absent(
            self.CFA, "failed_attempt_audit_ledger", "failed_audit_id",
            failed_audit_id,
            """
            INSERT INTO cmd_core.failed_attempt_audit_ledger (
                failed_audit_id, attempt_id, command_id, attempt_kind,
                failure_class, failure_code, failure_outcome,
                failure_detail_ref, request_ref,
                production_manifest_ref, rollback_confirmed,
                principal_id, principal_kind,
                principal_verified_identity_ref,
                environment_binding_digest, observed_at, audit_digest)
            VALUES (%s, %s, %s, 'COMMAND_ATTEMPT',
                    'EXECUTION_FAILURE', 'DETERMINISTIC_REJECTION',
                    'BLOCKED', %s, %s, NULL, TRUE, %s, %s, %s, %s,
                    %s, %s)
            """,
            (failed_audit_id, attempt_id, command_id,
             f"fixture:rejection:{failed_audit_id}",
             f"req:rejection:{failed_audit_id}", pid, kind, ref,
             self.env, observed_at, audit_digest))
        return audit_digest

    def _insert_blocked_result(self, event_id, attempt_id, command_id,
                               idem_key, failed_audit_id,
                               group_attempt_id=None,
                               command_group_id=None):
        e_pid, e_kind, e_ref = self._triple(self.CE)
        r_pid, r_kind, r_ref = self._triple(self.CFA)
        finished_at = _now()
        fields = {
            "attempt_id": attempt_id,
            "attempt_result_event_id": event_id,
            "attempt_termination_kind": "DETERMINISTIC_REJECTION",
            "command_group_id": command_group_id,
            "command_id": command_id,
            "execution_idempotency_key": idem_key,
            "executor_principal_id": e_pid,
            "executor_principal_kind": e_kind,
            "executor_verified_identity_ref": e_ref,
            "failure_audit_ref": failed_audit_id,
            "finished_at": finished_at,
            "group_attempt_id": group_attempt_id,
            "receipt_ref": None,
            "recorded_by_principal_id": r_pid,
            "recorded_by_principal_kind": r_kind,
            "recorded_by_verified_identity_ref": r_ref,
            "result_status": "BLOCKED",
        }
        result_digest = digest_of("CommandAttemptResultEvent", fields)
        self._insert_if_absent(
            self.CFA, "command_attempt_result_event_ledger",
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
            VALUES (%s, %s, %s, %s, %s, %s, 'BLOCKED',
                    'DETERMINISTIC_REJECTION', %s, NULL, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s)
            """,
            (event_id, attempt_id, group_attempt_id, command_group_id,
             command_id, idem_key, failed_audit_id, e_pid, e_kind,
             e_ref, r_pid, r_kind, r_ref, self.env, finished_at,
             result_digest))
        return result_digest

    def build_attempts(self) -> dict:
        ids = self.ids
        d_single = ids["draft_single_digest"]
        self._insert_attempt("att-iso-0001", "cmd-iso-0001", d_single)
        self._insert_failure_audit("faa-iso-0001", "att-iso-0001",
                                   "cmd-iso-0001")
        self._insert_blocked_result(
            "care-iso-0001", "att-iso-0001", "cmd-iso-0001",
            "idem:att-iso-0001", "faa-iso-0001")
        d_cbt = ids["draft_cbt_digest"]
        self._insert_attempt("att-iso-0002", "cmd-iso-0002", d_cbt)
        self._insert_failure_audit("faa-iso-0002", "att-iso-0002",
                                   "cmd-iso-0002")
        self._insert_blocked_result(
            "care-iso-0002", "att-iso-0002", "cmd-iso-0002",
            "idem:att-iso-0002", "faa-iso-0002")
        d1, d2 = ids["draft_group_digests"]
        self._insert_attempt("att-iso-1001", "cmd-iso-1001", d1,
                             group_attempt_id="gatt-iso-0001",
                             command_group_id="grp-iso-0001")
        self._insert_attempt("att-iso-1002", "cmd-iso-1002", d2,
                             group_attempt_id="gatt-iso-0001",
                             command_group_id="grp-iso-0001")
        self._insert_failure_audit("faa-iso-1001", "att-iso-1001",
                                   "cmd-iso-1001")
        self._insert_failure_audit("faa-iso-1002", "att-iso-1002",
                                   "cmd-iso-1002")
        self._insert_blocked_result(
            "care-iso-1001", "att-iso-1001", "cmd-iso-1001",
            "idem:att-iso-1001", "faa-iso-1001",
            group_attempt_id="gatt-iso-0001",
            command_group_id="grp-iso-0001")
        self._insert_blocked_result(
            "care-iso-1002", "att-iso-1002", "cmd-iso-1002",
            "idem:att-iso-1002", "faa-iso-1002",
            group_attempt_id="gatt-iso-0001",
            command_group_id="grp-iso-0001")
        return ids

    # -- queue events / decision events / production attempts --------------

    def insert_qve(self, writer, event_id, queue_version_id, event_kind,
                   occurred_at, linked_kind=None, linked_ref=None,
                   held_reason=None, held_from_state=None):
        pid, kind, ref = self._triple(writer)
        self._insert_if_absent(
            writer, "queue_version_event_ledger", "event_id", event_id,
            """
            INSERT INTO cmd_core.queue_version_event_ledger (
                event_id, queue_version_id,
                environment_binding_digest, theme_id, event_kind,
                actor_principal_id, actor_principal_kind,
                actor_verified_identity_ref, held_reason,
                held_from_state, linked_record_kind, linked_record_ref,
                occurred_at, event_digest)
            VALUES (%s, %s, %s, NULL, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s)
            """,
            (event_id, queue_version_id, self.env, event_kind, pid,
             kind, ref, held_reason, held_from_state, linked_kind,
             linked_ref, occurred_at,
             _fixture_digest(f"qve:{event_id}")))

    def build_r2_decision(self) -> dict:
        pid, kind, ref = self._triple(self.OA)
        decided_at = _now()
        r2_digest = _fixture_digest("proposal:r2-iso-0001:v1")
        fields = {
            "approval_ref": "pr-iso-r2-0001",
            "command_digest": r2_digest,
            "command_id": "qv-iso-r2-0001",
            "decided_at": decided_at,
            "decision_event_id": "ode-iso-r2-0001",
            "decision_kind": "CONFIRM_R2_FADE_CANDIDATE",
            "environment_binding": self.env,
            "owner_principal_id": pid,
            "owner_principal_kind": kind,
            "owner_verified_identity_ref": ref,
            "reason_ref": None,
        }
        decision_digest = digest_of("OwnerDecisionEvent", fields)
        self._insert_if_absent(
            self.OA, "owner_decision_event_ledger",
            "decision_event_id", "ode-iso-r2-0001",
            """
            INSERT INTO cmd_core.owner_decision_event_ledger (
                decision_event_id, approval_ref, command_id,
                command_digest, decision_kind, owner_principal_id,
                owner_principal_kind, owner_verified_identity_ref,
                environment_binding_digest, reason_ref, decided_at,
                decision_digest)
            VALUES (%s, 'pr-iso-r2-0001', 'qv-iso-r2-0001', %s,
                    'CONFIRM_R2_FADE_CANDIDATE', %s, %s, %s, %s, NULL,
                    %s, %s)
            """,
            ("ode-iso-r2-0001", r2_digest, pid, kind, ref, self.env,
             decided_at, decision_digest))
        self.ids["ode_r2"] = "ode-iso-r2-0001"
        return self.ids

    def build_spa(self) -> dict:
        pid, kind, ref = self._triple(self.CE)
        manifest_ref = "run-manifest:spa-iso-0001"
        manifest_digest = _fixture_digest("spa-manifest:spa-iso-0001")
        self._insert_if_absent(
            self.CE, "snapshot_production_attempt_ledger",
            "production_attempt_id", "spa-iso-0001",
            """
            INSERT INTO cmd_core.snapshot_production_attempt_ledger (
                production_attempt_id, manifest_ref, manifest_digest,
                production_kind, snapshot_domain,
                snapshot_version, environment_binding_digest,
                actor_principal_id, actor_principal_kind,
                actor_verified_identity_ref, attempted_at,
                production_digest)
            VALUES (%s, %s, %s, 'DERIVATION',
                    'REGISTRY_LIVE_IDENTITY', 'iso-v1', %s, %s, %s, %s, %s,
                    %s)
            """,
            ("spa-iso-0001", manifest_ref, manifest_digest, self.env,
             pid, kind, ref, _now(),
             _fixture_digest("spa:spa-iso-0001")))
        self.ids["spa_single"] = "spa-iso-0001"
        self.ids["spa_single_manifest_ref"] = manifest_ref
        self.ids["spa_single_manifest_digest"] = manifest_digest
        return self.ids
