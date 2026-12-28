"""CMD slice-3 isolated identity trust root (frozen design SS4.1-SS4.6,
SS9.2.1-SS9.2.4).

Batch 1 of CMD slice 3: the isolated-mode identity trust root that the
later batches (narrow permission verification functions / RLS, the
permission-matrix live checks, the audit chain, the A13 live assembly)
stand on.  Everything here follows the frozen design verbatim:

- the two identity tables of SS4.2 (TrustedIdentityRegistration,
  IdentityRevocationEvent) with their SS7.4.1 digest key sets;
- the SS4.4.2 physical form: schemas cmd_core / cmd_sec, table owner
  cmd_table_owner, function owner cmd_rls_func_owner (both NOLOGIN
  NOBYPASSRLS), ENABLE + FORCE row level security, the explicit
  tir_select_policy / ire_select_policy SQL of SS4.4.2 item 1.1/1.2,
  the TPL-INS-ROLE insert policy for the registration table, and
  verification functions (A) verify_current_principal and
  (B) verify_current_principal_role copied verbatim from SS4.4.2
  (functions (C)-(F) are batch 2);
- the SS4.4.2 item 3 bootstrap: the first CMD_IDENTITY_REGISTRAR
  registration row is seeded once by the deployment superuser outside
  RLS (the insert policy verifies against the very table being
  seeded), its registration_digest recomputed and checked at seed
  time; the superuser exits immediately afterwards and every later
  registration goes through the registrar's own RLS-checked session;
- one login role per principal_id (u_cmd_iso_<principal_id>), each a
  member of exactly one role_<kind> group role (SS4.4.2 item 2/3);
  SET ROLE / SET SESSION AUTHORIZATION are never used anywhere.

Isolation form (SS9.2.4: the isolated acceptance form may land in an
independent temporary database or an isolated schema): this batch
uses a dedicated isolated database on the 5434 drill cluster,
``alphapilot_cmd_iso_slice3`` for the delivered chain (test runs use
a HEAD-bound sibling database through the same code path).  The
formal database alphapilot_m12 is never written; its public counts
stay 0/0/0 and are re-verified after every run.

Principal-kind count, corrected in the batch-1 fix round (Mira
pre-review of receipt 7936063366, comment 7936421405): the SS4.3
enumeration itself lists exactly 17 values (design lines
2484-2500), the SS4.4.2 item 2 group-role list has exactly 17
groups, and neither the SS4.6 nor the SS13.2 isolated chain
carries an OP_OPINION principal -- OP_OPINION is a
proposal_source_kind (SS4.4.1) submitted by AI_OP, not a
principal_kind.  The first batch-1 delivery mistakenly registered
an 18th OP_OPINION principal; it has been deleted, and this
module now follows the 17-value enumeration verbatim.

One template instantiation gap, also registered: the closure matrix
(SS4.4.2 item 8) labels the IdentityRevocationEvent insert policy
TPL-INS-SINGLE, but that template binds an actor verified-identity
reference column (<p_ref_col>) and the SS4.2 revocation DTO carries
no such column (identity_registration_ref points at the *revoked*
registration, not the actor's).  The policy below therefore binds the
actor through verify_current_principal_role plus an explicit
same-principal / same-kind / revoked_at >= verified_at check against
the session user's own registration row -- strictly fail-closed
relative to the template, and flagged for a design ruling.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone

from core.contracts.cmd import (
    DOMAIN_ORDER,
    CmdContractError,
    EnvironmentBinding,
    digest_of,
)

# ---------------------------------------------------------------------------
# Pinned connection facts (5434 drill cluster only; never the formal DB
# for writes).
# ---------------------------------------------------------------------------

HOST = "127.0.0.1"
PORT = 5434
ADMIN_USER = "alphapilot"
ADMIN_DB = "alphapilot_m12"
ADMIN_PGPASSFILE = "/Users/admin/alphapilot-pg/credentials/pgpass"
ISO_PGPASSFILE = "/Users/admin/alphapilot-pg/credentials/pgpass-cmd-iso-slice3"
FORMAL_PGPASSFILE = (
    "/Users/admin/alphapilot-pg/credentials/pgpass-cmd-formal")
DELIVERY_DB = "alphapilot_cmd_iso_slice3"
FORMAL_DB = "alphapilot_m12"
# Deploy whitelist (narrow first order, Tony 2026-12-28): exactly two
# environment forms exist.  "iso" deploys only to alphapilot_cmd_iso_*
# isolated databases with u_cmd_iso_* login roles; "formal" deploys
# only to the formal database alphapilot_m12 with u_cmd_formal_* login
# roles and its own credential file.  No other combination is valid.
ENV_PGPASSFILES = {"iso": ISO_PGPASSFILE, "formal": FORMAL_PGPASSFILE}
ENV_ROLE_PREFIXES = {"iso": "u_cmd_iso_", "formal": "u_cmd_formal_"}
DELIVERY_RUN_SCOPE = "cmd-slice3-20261222"

PUBLIC_PREEXISTING = ("m12_assets", "m12_audit_records",
                      "m12_formal_history_snapshots")

_IDENT = re.compile(r"^[a-z][a-z0-9_]*$")

# ---------------------------------------------------------------------------
# SS4.3 principal_kind closed set (17 values, enumerated list
# verbatim; see the module docstring for the fix-round correction)
# and SS4.4.2 item 2 group roles (17 groups).  principal_id values
# are the slice-3 isolated
# chain's own registrations: one login role per principal_id, named
# u_cmd_iso_<principal_id> per the SS4.4.2 u_cmd_<env>_<principal_id>
# form with env tag "iso".
# ---------------------------------------------------------------------------

# (principal_kind, group_role, principal_id)
PRINCIPALS: tuple[tuple[str, str, str], ...] = (
    ("AI_OP", "role_ai_op", "ai_op_01"),
    ("SYSTEM_PROPOSAL_PRODUCER", "role_system_proposal_producer",
     "system_proposal_producer_01"),
    ("MANUAL_PROPOSER", "role_manual_proposer", "manual_proposer_01"),
    ("TEMP_ASSET_ASSEMBLER", "role_temp_asset_assembler",
     "temp_asset_assembler_01"),
    ("CMD_DRAFT_BUILDER", "role_cmd_draft_builder", "cmd_draft_builder_01"),
    ("ANALYST_REVIEWER", "role_analyst_reviewer", "analyst_reviewer_01"),
    ("OWNER_APPROVER", "role_owner_approver", "owner_approver_01"),
    ("CMD_EXECUTOR", "role_cmd_executor", "cmd_executor_01"),
    ("CMD_IDENTITY_REGISTRAR", "role_cmd_identity_registrar",
     "cmd_identity_registrar_01"),
    ("CMD_RUN_AUTHORIZER", "role_cmd_run_authorizer",
     "cmd_run_authorizer_01"),
    ("CMD_INITIALIZATION_AUTHORIZER", "role_cmd_init_authorizer",
     "cmd_initialization_authorizer_01"),
    ("CMD_VERSION_READER", "role_cmd_version_reader",
     "cmd_version_reader_01"),
    ("CMD_AUDIT_READER", "role_cmd_audit_reader", "cmd_audit_reader_01"),
    ("CMD_FAILURE_AUDITOR", "role_cmd_failure_auditor",
     "cmd_failure_auditor_01"),
    ("CMD_STOP_CONTROLLER", "role_cmd_stop_controller",
     "cmd_stop_controller_01"),
    ("M12_CONSUMER_READER", "role_m12_consumer_reader",
     "m12_consumer_reader_01"),
    ("RW_OBSERVATION_PRODUCER", "role_rw_observation_producer",
     "rw_observation_producer_01"),
)

REGISTRAR_KIND = "CMD_IDENTITY_REGISTRAR"

# Revocation fixture (CMD-DB26d shape): a second AI_OP instance whose
# registration exists only to be revoked as live evidence; the main
# 17-principal chain is never sacrificed.
FIXTURE_KIND = "AI_OP"
FIXTURE_GROUP_ROLE = "role_ai_op"
FIXTURE_PRINCIPAL_ID = "ai_op_revoked_fixture_01"

OWNER_ROLES = ("cmd_table_owner", "cmd_rls_func_owner")

# SS1.4.1 SnapshotDomain: the design closes eight literal values
# (DOMAIN_ORDER in core.contracts.cmd, in design order).  The frozen
# M12 code enum (core/contracts/m12.py) still carries only the
# first six; FORMAL_ANNOTATION and SAME_DAY_ROLE_AS_OF_T are the
# Tony-approved (2026-12-17) CMD engineering domains with no M12
# enum member yet -- the eight-vs-six difference is registered in
# S3-REG-05.  Domain allocations below are therefore plain literal
# strings, the same form the CMD ledgers store.
DESIGN_DOMAINS = tuple(DOMAIN_ORDER)
OBSERVATION_DOMAIN = "OBSERVATION_POOL_T_MINUS_1"


def _check_env_tag(env_tag: str) -> str:
    if env_tag not in ENV_PGPASSFILES:
        raise CmdContractError(
            f"env_tag must be one of {sorted(ENV_PGPASSFILES)}; "
            f"got {env_tag!r}")
    return env_tag


def login_role_for(principal_id: str, env_tag: str = "iso") -> str:
    return f"u_cmd_{_check_env_tag(env_tag)}_{principal_id}"


def registration_id_for(principal_id: str, env_tag: str = "iso") -> str:
    return f"tir-{_check_env_tag(env_tag)}-{principal_id.replace('_', '-')}"


def _allowed_domains_for(kind: str) -> tuple:
    """Formal-history domain allocations per kind, fixed dead for
    this chain in the batch-1 fix round (registrations are
    zero-mutable: a later allocation change goes through revocation
    plus a fresh registration, never an update):

    - M12_CONSUMER_READER: the full design set -- the seven formal
      domains plus the observation pool (SS13.2: the test M12
      reader carries the OBSERVATION allocation and covers the
      formal seven domains and the observation pool; SS4.6 item 9);
    - CMD_DRAFT_BUILDER: the observation domain only (SS8.6
      ObservationSnapshot row: a reader holding the observation
      domain allocation);
    - CMD_AUDIT_READER: the full design set (batch-1 registered
      choice: its SS4.3 row reads all formal history through the
      G14 gate; the value set is now the design eight -- see
      S3-REG-05 for the eight-vs-six registration);
    - every other kind: the empty tuple, fail-closed (SS4.3:
      per-domain allocations default to the empty set)."""
    if kind in ("M12_CONSUMER_READER", "CMD_AUDIT_READER"):
        return DESIGN_DOMAINS
    if kind == "CMD_DRAFT_BUILDER":
        return (OBSERVATION_DOMAIN,)
    return ()


# ---------------------------------------------------------------------------
# Connections.  psycopg2 is imported lazily, mirroring
# source_adapters/market/cmd_postgres.py.
# ---------------------------------------------------------------------------


def _connect(*, dbname: str, user: str, pgpassfile: str):
    import psycopg2  # type: ignore[import-not-found]

    if not os.path.exists(pgpassfile):
        raise CmdContractError(f"pgpass file missing: {pgpassfile}")
    previous = os.environ.get("PGPASSFILE")
    os.environ["PGPASSFILE"] = pgpassfile
    try:
        return psycopg2.connect(
            host=HOST, port=PORT, dbname=dbname, user=user,
            options="-c timezone=UTC")
    finally:
        if previous is None:
            os.environ.pop("PGPASSFILE", None)
        else:
            os.environ["PGPASSFILE"] = previous


def admin_connection(dbname: str = ADMIN_DB):
    """Deployment-superuser connection (the 5434 cluster's alphapilot
    role).  Used for DDL, role deployment and the one-time bootstrap
    seed only -- never for chain writes after bootstrap."""
    return _connect(dbname=dbname, user=ADMIN_USER,
                    pgpassfile=ADMIN_PGPASSFILE)


def role_connection(dbname: str, principal_id: str,
                    env_tag: str = "iso"):
    """A real login connection as one principal's own DB role."""
    check_deploy_target(dbname, env_tag)
    return _connect(dbname=dbname,
                    user=login_role_for(principal_id, env_tag),
                    pgpassfile=ENV_PGPASSFILES[env_tag])


# ---------------------------------------------------------------------------
# DDL (SS4.4.2 verbatim where the design prints SQL).
# ---------------------------------------------------------------------------

_DDL_ROLES_AND_SCHEMAS = """
CREATE SCHEMA IF NOT EXISTS cmd_core AUTHORIZATION cmd_table_owner;
CREATE SCHEMA IF NOT EXISTS cmd_sec AUTHORIZATION cmd_rls_func_owner;
GRANT USAGE ON SCHEMA cmd_core TO cmd_rls_func_owner;
"""

# SS8.6 / SS8.1.1 physical immutability: one shared trigger function
# (audit fix M-01).  Every cmd_core truth-source / ledger table except
# active_pool_segment_projection carries a BEFORE UPDATE OR DELETE OR
# TRUNCATE trigger raising insufficient_privilege (42501), so the
# append-only shape holds against the table owner and deployment /
# admin connections too, not only against business roles.
IMMUTABLE_FUNCTION_SQL = """
CREATE OR REPLACE FUNCTION cmd_sec.raise_immutable_violation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  RAISE EXCEPTION 'immutable cmd_core table: % on %',
    TG_OP, TG_TABLE_NAME
    USING ERRCODE = '42501';
END;
$$;
ALTER FUNCTION cmd_sec.raise_immutable_violation()
  OWNER TO cmd_rls_func_owner;
REVOKE ALL ON FUNCTION cmd_sec.raise_immutable_violation()
  FROM PUBLIC;
"""

IDENTITY_TABLES = (
    "trusted_identity_registration",
    "identity_revocation_event",
)


def immutable_trigger_statements(tables) -> list:
    """DROP + CREATE the shared immutability trigger per table."""
    statements = []
    for table in tables:
        statements.append(
            f"DROP TRIGGER IF EXISTS {table}_immutable_guard "
            f"ON cmd_core.{table}")
        statements.append(
            f"CREATE TRIGGER {table}_immutable_guard "
            f"BEFORE UPDATE OR DELETE OR TRUNCATE "
            f"ON cmd_core.{table} "
            f"FOR EACH STATEMENT EXECUTE FUNCTION "
            f"cmd_sec.raise_immutable_violation()")
    return statements


_DDL_TABLES = """
CREATE TABLE IF NOT EXISTS cmd_core.trusted_identity_registration (
    identity_registration_id text PRIMARY KEY,
    principal_id text NOT NULL,
    principal_kind text NOT NULL,
    db_role_name text NOT NULL,
    allowed_formal_history_domains text[] NOT NULL,
    credential_binding_ref text NOT NULL,
    identity_provider_ref text NOT NULL,
    verified_at timestamptz NOT NULL,
    environment_scope jsonb NOT NULL,
    environment_binding_digest text NOT NULL,
    registration_digest text NOT NULL,
    UNIQUE (environment_binding_digest, principal_id),
    UNIQUE (environment_binding_digest, db_role_name),
    CHECK (registration_digest ~ '^[0-9a-f]{64}$'),
    CHECK (environment_binding_digest ~ '^[0-9a-f]{64}$')
);
ALTER TABLE cmd_core.trusted_identity_registration OWNER TO cmd_table_owner;

CREATE TABLE IF NOT EXISTS cmd_core.identity_revocation_event (
    revocation_event_id text PRIMARY KEY,
    identity_registration_ref text NOT NULL UNIQUE
        REFERENCES cmd_core.trusted_identity_registration
            (identity_registration_id),
    revoked_by_principal_id text NOT NULL,
    revoked_by_principal_kind text NOT NULL,
    revoked_at timestamptz NOT NULL,
    reason_ref text NOT NULL,
    environment_binding_digest text NOT NULL,
    revocation_digest text NOT NULL,
    UNIQUE (environment_binding_digest, revocation_event_id),
    CHECK (revoked_by_principal_kind = 'CMD_IDENTITY_REGISTRAR'),
    CHECK (revocation_digest ~ '^[0-9a-f]{64}$'),
    CHECK (environment_binding_digest ~ '^[0-9a-f]{64}$')
);
ALTER TABLE cmd_core.identity_revocation_event OWNER TO cmd_table_owner;
"""

# SS4.4.2 (A) and (B), copied verbatim (the design's function bodies,
# owners and EXECUTE grants; (B) additionally carries the design's own
# isolated-only extra grant to role_temp_asset_assembler).
_DDL_FUNCTIONS = """
CREATE OR REPLACE FUNCTION cmd_sec.verify_current_principal(
  p_target_env_digest text,
  p_expected_principal_id text,
  p_expected_principal_kind text,
  p_expected_identity_ref text,
  p_allowed_kinds text[]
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
      AND tir.principal_id = p_expected_principal_id
      AND tir.principal_kind = p_expected_principal_kind
      AND tir.identity_registration_id = p_expected_identity_ref
      AND tir.principal_kind = ANY(p_allowed_kinds)
      AND NOT EXISTS (
        SELECT 1
        FROM cmd_core.identity_revocation_event rev
        WHERE rev.identity_registration_ref = tir.identity_registration_id
      )
  );
$$;
ALTER FUNCTION cmd_sec.verify_current_principal(text, text, text, text, text[])
  OWNER TO cmd_rls_func_owner;
REVOKE ALL ON FUNCTION cmd_sec.verify_current_principal(text, text, text, text, text[])
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cmd_sec.verify_current_principal(text, text, text, text, text[])
  TO role_ai_op, role_system_proposal_producer, role_manual_proposer,
     role_cmd_draft_builder, role_analyst_reviewer, role_owner_approver,
     role_cmd_executor, role_cmd_identity_registrar, role_cmd_audit_reader,
     role_cmd_version_reader, role_cmd_failure_auditor,
     role_cmd_stop_controller, role_cmd_run_authorizer,
     role_cmd_init_authorizer, role_m12_consumer_reader,
     role_rw_observation_producer;

CREATE OR REPLACE FUNCTION cmd_sec.verify_current_principal_role(
  p_target_env_digest text,
  p_allowed_kinds text[]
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
      AND tir.principal_kind = ANY(p_allowed_kinds)
      AND NOT EXISTS (
        SELECT 1
        FROM cmd_core.identity_revocation_event rev
        WHERE rev.identity_registration_ref = tir.identity_registration_id
      )
  );
$$;
ALTER FUNCTION cmd_sec.verify_current_principal_role(text, text[])
  OWNER TO cmd_rls_func_owner;
REVOKE ALL ON FUNCTION cmd_sec.verify_current_principal_role(text, text[])
  FROM PUBLIC;
GRANT EXECUTE ON FUNCTION cmd_sec.verify_current_principal_role(text, text[])
  TO role_ai_op, role_system_proposal_producer, role_manual_proposer,
     role_cmd_draft_builder, role_analyst_reviewer, role_owner_approver,
     role_cmd_executor, role_cmd_identity_registrar,
     role_cmd_failure_auditor, role_cmd_audit_reader,
     role_cmd_version_reader, role_cmd_stop_controller,
     role_cmd_run_authorizer, role_cmd_init_authorizer,
     role_m12_consumer_reader, role_rw_observation_producer;
GRANT EXECUTE ON FUNCTION cmd_sec.verify_current_principal_role(text, text[])
  TO role_temp_asset_assembler;
"""

# SS4.4.2 item 1.1 / 1.2 explicit SELECT policies (verbatim) plus the
# two INSERT policies.  The registration table's insert policy is
# TPL-INS-ROLE verbatim.  The revocation table's insert policy is the
# registered fail-closed instantiation described in the module
# docstring (the design's TPL-INS-SINGLE has no bindable actor
# reference column on this DTO).
_DDL_POLICIES = """
ALTER TABLE cmd_core.trusted_identity_registration
  ENABLE ROW LEVEL SECURITY;
ALTER TABLE cmd_core.trusted_identity_registration
  FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tir_select_policy
  ON cmd_core.trusted_identity_registration;
CREATE POLICY tir_select_policy ON cmd_core.trusted_identity_registration
  FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       trusted_identity_registration.environment_binding_digest,
       ARRAY['CMD_IDENTITY_REGISTRAR','SYSTEM_PROPOSAL_PRODUCER',
             'MANUAL_PROPOSER','CMD_DRAFT_BUILDER','ANALYST_REVIEWER',
             'OWNER_APPROVER','CMD_EXECUTOR','CMD_RUN_AUTHORIZER',
             'CMD_INITIALIZATION_AUTHORIZER','CMD_VERSION_READER',
             'CMD_AUDIT_READER','CMD_FAILURE_AUDITOR','CMD_STOP_CONTROLLER',
             'M12_CONSUMER_READER','RW_OBSERVATION_PRODUCER']
     )
);
DROP POLICY IF EXISTS trusted_identity_registration_insert_policy
  ON cmd_core.trusted_identity_registration;
CREATE POLICY trusted_identity_registration_insert_policy
  ON cmd_core.trusted_identity_registration FOR INSERT WITH CHECK (
  cmd_sec.verify_current_principal_role(
    environment_binding_digest, ARRAY['CMD_IDENTITY_REGISTRAR'])
);

ALTER TABLE cmd_core.identity_revocation_event
  ENABLE ROW LEVEL SECURITY;
ALTER TABLE cmd_core.identity_revocation_event
  FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ire_select_policy
  ON cmd_core.identity_revocation_event;
CREATE POLICY ire_select_policy ON cmd_core.identity_revocation_event
  FOR SELECT USING (
  current_user = 'cmd_rls_func_owner'
  OR cmd_sec.verify_current_principal_role(
       identity_revocation_event.environment_binding_digest,
       ARRAY['CMD_IDENTITY_REGISTRAR','SYSTEM_PROPOSAL_PRODUCER',
             'MANUAL_PROPOSER','CMD_DRAFT_BUILDER','ANALYST_REVIEWER',
             'OWNER_APPROVER','CMD_EXECUTOR','CMD_RUN_AUTHORIZER',
             'CMD_INITIALIZATION_AUTHORIZER','CMD_VERSION_READER',
             'CMD_AUDIT_READER','CMD_FAILURE_AUDITOR','CMD_STOP_CONTROLLER',
             'M12_CONSUMER_READER','RW_OBSERVATION_PRODUCER']
     )
);
DROP POLICY IF EXISTS identity_revocation_event_insert_policy
  ON cmd_core.identity_revocation_event;
CREATE POLICY identity_revocation_event_insert_policy
  ON cmd_core.identity_revocation_event FOR INSERT WITH CHECK (
  cmd_sec.verify_current_principal_role(
    environment_binding_digest, ARRAY['CMD_IDENTITY_REGISTRAR'])
  AND revoked_by_principal_kind = 'CMD_IDENTITY_REGISTRAR'
  AND EXISTS (
    SELECT 1
    FROM cmd_core.trusted_identity_registration actor
    WHERE actor.environment_binding_digest
            = identity_revocation_event.environment_binding_digest
      AND actor.db_role_name = session_user
      AND actor.principal_kind = 'CMD_IDENTITY_REGISTRAR'
      AND actor.principal_id
            = identity_revocation_event.revoked_by_principal_id
  )
  AND EXISTS (
    SELECT 1
    FROM cmd_core.trusted_identity_registration target
    WHERE target.identity_registration_id
            = identity_revocation_event.identity_registration_ref
      AND target.environment_binding_digest
            = identity_revocation_event.environment_binding_digest
      AND identity_revocation_event.revoked_at >= target.verified_at
  )
);
"""


# SS8.6 identity-table rows (design lines 5350-5351): the writer of
# both identity tables is CMD_IDENTITY_REGISTRAR only, and the
# reader set is exactly the 15 kinds below; AI_OP holds zero
# privilege on both tables.  Schema USAGE follows the SS4.4.2
# item 0 list: cmd_core + cmd_sec to the 16 formal group roles,
# cmd_sec only to role_temp_asset_assembler (isolated form; zero
# cmd_core).  The REVOKE lines make a re-deploy converge: the
# first batch-1 delivery granted SELECT, INSERT on both tables to
# every group role, and a bare GRANT would leave that excess in
# place on an existing database.
READER_GROUP_ROLES = (
    "role_cmd_identity_registrar",
    "role_system_proposal_producer",
    "role_manual_proposer",
    "role_cmd_draft_builder",
    "role_analyst_reviewer",
    "role_owner_approver",
    "role_cmd_executor",
    "role_cmd_run_authorizer",
    "role_cmd_init_authorizer",
    "role_cmd_version_reader",
    "role_cmd_audit_reader",
    "role_cmd_failure_auditor",
    "role_cmd_stop_controller",
    "role_m12_consumer_reader",
    "role_rw_observation_producer",
)
FORMAL_GROUP_ROLES = tuple(
    g for _, g, _ in PRINCIPALS if g != "role_temp_asset_assembler")


def _grants_sql() -> str:
    all_groups = ", ".join(sorted({g for _, g, _ in PRINCIPALS}))
    formal = ", ".join(sorted(FORMAL_GROUP_ROLES))
    readers = ", ".join(sorted(READER_GROUP_ROLES))
    return f"""
REVOKE ALL ON SCHEMA cmd_core, cmd_sec FROM PUBLIC;
REVOKE SELECT, INSERT, UPDATE, DELETE
  ON cmd_core.trusted_identity_registration FROM {all_groups};
REVOKE SELECT, INSERT, UPDATE, DELETE
  ON cmd_core.identity_revocation_event FROM {all_groups};
REVOKE USAGE ON SCHEMA cmd_core FROM role_temp_asset_assembler;
GRANT SELECT ON cmd_core.trusted_identity_registration
  TO cmd_rls_func_owner;
GRANT SELECT ON cmd_core.identity_revocation_event
  TO cmd_rls_func_owner;
GRANT USAGE ON SCHEMA cmd_core, cmd_sec TO {formal};
GRANT USAGE ON SCHEMA cmd_sec TO role_temp_asset_assembler;
GRANT SELECT ON cmd_core.trusted_identity_registration
  TO {readers};
GRANT SELECT ON cmd_core.identity_revocation_event
  TO {readers};
GRANT INSERT ON cmd_core.trusted_identity_registration
  TO role_cmd_identity_registrar;
GRANT INSERT ON cmd_core.identity_revocation_event
  TO role_cmd_identity_registrar;
"""


# ---------------------------------------------------------------------------
# Deployment (idempotent; admin connection).
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DeployResult:
    dbname: str
    created_database: bool
    created_roles: tuple
    binding: EnvironmentBinding


def check_deploy_target(dbname: str, env_tag: str = "iso") -> str:
    """Whitelist hard gate: iso -> alphapilot_cmd_iso_* only;
    formal -> exactly the formal database alphapilot_m12."""
    _check_env_tag(env_tag)
    if env_tag == "formal":
        if dbname != FORMAL_DB:
            raise CmdContractError(
                f"formal deploy only targets {FORMAL_DB!r}; "
                f"got {dbname!r}")
        return dbname
    if not _IDENT.match(dbname) or not dbname.startswith("alphapilot_cmd_iso_"):
        raise CmdContractError(
            f"slice-3 identity store only deploys to an "
            f"alphapilot_cmd_iso_* isolated database; got {dbname!r}")
    return dbname


def validate_environment_binding_inputs(
        *, env_tag: str, dbname: str, role_prefix: str,
        credential_file: str, run_scope: str | None) -> None:
    """Cross-check the complete deploy/binding tuple, fail closed.

    The environment label is not authoritative on its own.  Database,
    login-role namespace, credential file and run-scope shape must all
    describe the same environment before a binding may be derived.
    """
    env_tag = _check_env_tag(env_tag)
    check_deploy_target(dbname, env_tag)
    expected_prefix = ENV_ROLE_PREFIXES[env_tag]
    if role_prefix != expected_prefix:
        raise CmdContractError(
            f"{env_tag} role prefix must be {expected_prefix!r}; "
            f"got {role_prefix!r}")
    expected_credential = ENV_PGPASSFILES[env_tag]
    if credential_file != expected_credential:
        raise CmdContractError(
            f"{env_tag} credential file must be "
            f"{expected_credential!r}; got {credential_file!r}")
    if env_tag == "formal":
        if run_scope is not None:
            raise CmdContractError("formal binding requires run_scope=None")
    elif not isinstance(run_scope, str) or not run_scope.strip():
        raise CmdContractError("iso binding requires a nonblank run_scope")


def _check_dbname(dbname: str) -> str:
    return check_deploy_target(dbname, "iso")


def _ensure_pgpass(passwords: dict, pgpassfile: str = ISO_PGPASSFILE,
                   env_tag: str = "iso") -> None:
    """Write (once) the chain pgpass file.  If the file
    already exists it is authoritative: roles are never silently
    re-passworded."""
    if os.path.exists(pgpassfile):
        return
    lines = []
    for principal_id in sorted(passwords):
        lines.append(
            f"{HOST}:{PORT}:*:{login_role_for(principal_id, env_tag)}:"
            f"{passwords[principal_id]}")
    fd = os.open(pgpassfile, os.O_WRONLY | os.O_CREAT | os.O_EXCL,
                 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _read_pgpass_passwords(pgpassfile: str = ISO_PGPASSFILE) -> dict:
    passwords = {}
    with open(pgpassfile, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            parts = line.split(":")
            if len(parts) != 5:
                raise CmdContractError(
                    f"malformed pgpass line in {pgpassfile}")
            passwords[parts[3]] = parts[4]
    return passwords


def deploy(dbname: str, env_tag: str = "iso") -> DeployResult:
    """Create (idempotently) the target database (iso only), all
    roles, the two identity tables, verification functions (A)/(B),
    policies and grants.  env_tag selects the whitelist form: "iso"
    (alphapilot_cmd_iso_* + u_cmd_iso_*) or "formal" (exactly
    alphapilot_m12 + u_cmd_formal_* + formal credential file; the
    revocation fixture role and the PUBLIC connect revoke are
    isolated-chain-only and are skipped).  Returns the
    EnvironmentBinding derived from the real connection facts of the
    database (SS9.2.1)."""
    check_deploy_target(dbname, env_tag)
    pgpassfile = ENV_PGPASSFILES[env_tag]
    created_roles: list = []

    conn = admin_connection(ADMIN_DB)
    conn.autocommit = True
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s",
                        (dbname,))
            created_database = cur.fetchone() is None
            if created_database:
                cur.execute(f'CREATE DATABASE "{dbname}"')
            cur.execute("SELECT rolname FROM pg_roles")
            existing = {row[0] for row in cur.fetchall()}
            wanted_groups = {g for _, g, _ in PRINCIPALS}
            for role in sorted(set(OWNER_ROLES) | wanted_groups):
                if role not in existing:
                    cur.execute(
                        f'CREATE ROLE "{role}" NOLOGIN NOBYPASSRLS '
                        f"NOSUPERUSER NOCREATEDB NOCREATEROLE")
                    created_roles.append(role)
            # Login roles need passwords; generate once and persist
            # them in the isolated pgpass file before creating roles
            # on a fresh deploy.  On re-deploys the pgpass file is
            # authoritative.
            login_ids = [pid for _, _, pid in PRINCIPALS]
            if env_tag == "iso":
                login_ids.append(FIXTURE_PRINCIPAL_ID)
            passwords_by_role = {}
            if os.path.exists(pgpassfile):
                passwords_by_role = _read_pgpass_passwords(pgpassfile)
            fresh_passwords = {}
            for principal_id in login_ids:
                role = login_role_for(principal_id, env_tag)
                if role in passwords_by_role:
                    continue
                if role in existing:
                    raise CmdContractError(
                        f"login role {role} exists but has no entry "
                        f"in {pgpassfile}; refusing to reset its "
                        f"password silently")
                fresh_passwords[principal_id] = secrets.token_urlsafe(24)
            if fresh_passwords:
                if os.path.exists(pgpassfile):
                    raise CmdContractError(
                        "new login roles need passwords but the "
                        f"pgpass file {pgpassfile} "
                        "already exists; refusing to rewrite a "
                        "credential file")
                _ensure_pgpass(fresh_passwords, pgpassfile, env_tag)
                passwords_by_role = _read_pgpass_passwords(pgpassfile)
            for kind, group_role, principal_id in PRINCIPALS:
                role = login_role_for(principal_id, env_tag)
                if role not in existing:
                    cur.execute(
                        f'CREATE ROLE "{role}" LOGIN NOBYPASSRLS '
                        f"NOSUPERUSER NOCREATEDB NOCREATEROLE "
                        f"PASSWORD %s",
                        (passwords_by_role[role],))
                    created_roles.append(role)
                cur.execute(
                    f'GRANT "{group_role}" TO "{role}"')
            fixture_role = login_role_for(FIXTURE_PRINCIPAL_ID, env_tag)
            if env_tag == "iso" and fixture_role not in existing:
                cur.execute(
                    f'CREATE ROLE "{fixture_role}" LOGIN NOBYPASSRLS '
                    f"NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %s",
                    (passwords_by_role[fixture_role],))
                created_roles.append(fixture_role)
            if env_tag == "iso":
                cur.execute(
                    f'GRANT "{FIXTURE_GROUP_ROLE}" TO "{fixture_role}"')
                cur.execute(
                    f'REVOKE CONNECT ON DATABASE "{dbname}" FROM PUBLIC')
            cur.execute(
                f'GRANT CONNECT ON DATABASE "{dbname}" TO '
                + ", ".join(sorted(wanted_groups)))
    finally:
        conn.close()

    conn = admin_connection(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(_DDL_ROLES_AND_SCHEMAS)
            cur.execute(_DDL_TABLES)
            cur.execute(_DDL_FUNCTIONS)
            cur.execute(_DDL_POLICIES)
            cur.execute(_grants_sql())
            cur.execute(IMMUTABLE_FUNCTION_SQL)
            for statement in immutable_trigger_statements(
                    IDENTITY_TABLES):
                cur.execute(statement)
        conn.commit()
        binding = derive_binding(
            conn, env_tag=env_tag,
            run_scope=None if env_tag == "formal" else DELIVERY_RUN_SCOPE,
            role_prefix=ENV_ROLE_PREFIXES[env_tag],
            credential_file=ENV_PGPASSFILES[env_tag])
    finally:
        conn.close()
    return DeployResult(dbname=dbname, created_database=created_database,
                        created_roles=tuple(created_roles), binding=binding)


def derive_binding(conn, *, run_scope: str | None, env_tag: str,
                   role_prefix: str,
                   credential_file: str) -> EnvironmentBinding:
    """SS9.2.1 derivation from the real connection: system identifier
    and database OID from the live cluster, schema identity from the
    cmd_core namespace OID."""
    with conn.cursor() as cur:
        cur.execute("SELECT system_identifier FROM pg_control_system()")
        system_identifier = int(cur.fetchone()[0])
        cur.execute(
            "SELECT oid FROM pg_database WHERE datname = current_database()")
        database_oid = int(cur.fetchone()[0])
        cur.execute("SELECT current_database()")
        dbname = str(cur.fetchone()[0])
        cur.execute("SELECT oid FROM pg_namespace WHERE nspname = 'cmd_core'")
        row = cur.fetchone()
        if row is None:
            raise CmdContractError("cmd_core schema missing; deploy first")
        namespace_oid = int(row[0])
    validate_environment_binding_inputs(
        env_tag=env_tag, dbname=dbname, role_prefix=role_prefix,
        credential_file=credential_file, run_scope=run_scope)
    if env_tag == "formal":
        return EnvironmentBinding.derive(
            system_identifier, database_oid, namespace_oid, "cmd_core",
            "FORMAL", None)
    return EnvironmentBinding.derive(
        system_identifier, database_oid, namespace_oid, "cmd_core",
        "ISOLATED", run_scope)


# ---------------------------------------------------------------------------
# Registration rows: build, digest, insert, read back.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Registration:
    identity_registration_id: str
    principal_id: str
    principal_kind: str
    db_role_name: str
    allowed_formal_history_domains: tuple
    credential_binding_ref: str
    identity_provider_ref: str
    verified_at: datetime
    environment_scope: EnvironmentBinding
    registration_digest: str

    def digest_fields(self) -> dict:
        return {
            "allowed_formal_history_domains":
                tuple(self.allowed_formal_history_domains),
            "credential_binding_ref": self.credential_binding_ref,
            "db_role_name": self.db_role_name,
            "environment_scope": self.environment_scope,
            "identity_provider_ref": self.identity_provider_ref,
            "identity_registration_id": self.identity_registration_id,
            "principal_id": self.principal_id,
            "principal_kind": self.principal_kind,
            "verified_at": self.verified_at,
        }

    def recompute_digest(self) -> str:
        return digest_of("TrustedIdentityRegistration",
                         self.digest_fields())


def build_registration(binding: EnvironmentBinding, kind: str,
                       principal_id: str,
                       verified_at: datetime,
                       env_tag: str = "iso") -> Registration:
    _validate_binding_environment(binding, env_tag)
    if verified_at.tzinfo is None or verified_at.utcoffset() is None:
        raise CmdContractError("verified_at must be timezone-aware")
    registration = Registration(
        identity_registration_id=registration_id_for(principal_id, env_tag),
        principal_id=principal_id,
        principal_kind=kind,
        db_role_name=login_role_for(principal_id, env_tag),
        allowed_formal_history_domains=_allowed_domains_for(kind),
        credential_binding_ref=f"cred:{env_tag}:{principal_id}",
        identity_provider_ref=f"idp:alphapilot-cmd-{env_tag}",
        verified_at=verified_at.astimezone(timezone.utc),
        environment_scope=binding,
        registration_digest="")
    return Registration(
        **{**registration.__dict__,
           "registration_digest": registration.recompute_digest()})


def _validate_binding_environment(binding: EnvironmentBinding,
                                  env_tag: str) -> None:
    """Cross-check a registration binding against its selected environment."""
    env_tag = _check_env_tag(env_tag)
    if not isinstance(binding, EnvironmentBinding):
        raise CmdContractError("registration requires EnvironmentBinding")
    expected_kind = "FORMAL" if env_tag == "formal" else "ISOLATED"
    if binding.environment_kind != expected_kind:
        raise CmdContractError(
            f"{env_tag} registration requires {expected_kind} binding; "
            f"got {binding.environment_kind!r}")
    if env_tag == "formal" and binding.run_scope is not None:
        raise CmdContractError("formal registration requires run_scope=None")
    if env_tag == "iso" and (not isinstance(binding.run_scope, str)
                              or not binding.run_scope.strip()):
        raise CmdContractError(
            "iso registration requires a nonblank binding run_scope")


def _insert_registration(cur, registration: Registration) -> None:
    cur.execute(
        """
        INSERT INTO cmd_core.trusted_identity_registration (
            identity_registration_id, principal_id, principal_kind,
            db_role_name, allowed_formal_history_domains,
            credential_binding_ref, identity_provider_ref, verified_at,
            environment_scope, environment_binding_digest,
            registration_digest)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (registration.identity_registration_id,
         registration.principal_id,
         registration.principal_kind,
         registration.db_role_name,
         list(registration.allowed_formal_history_domains),
         registration.credential_binding_ref,
         registration.identity_provider_ref,
         registration.verified_at,
         json.dumps(registration.environment_scope.as_fields()),
         registration.environment_scope.binding_digest,
         registration.registration_digest))


def _row_to_registration(row) -> Registration:
    (registration_id, principal_id, principal_kind, db_role_name,
     domains_json, credential_ref, provider_ref, verified_at,
     scope_json, env_digest, stored_digest) = row
    scope_fields = scope_json if isinstance(scope_json, dict) \
        else json.loads(scope_json)
    binding = EnvironmentBinding(
        database_identity=scope_fields["database_identity"],
        schema_identity=scope_fields["schema_identity"],
        environment_kind=scope_fields["environment_kind"],
        run_scope=scope_fields["run_scope"],
        binding_digest=env_digest)
    return Registration(
        identity_registration_id=registration_id,
        principal_id=principal_id,
        principal_kind=principal_kind,
        db_role_name=db_role_name,
        allowed_formal_history_domains=tuple(domains_json),
        credential_binding_ref=credential_ref,
        identity_provider_ref=provider_ref,
        verified_at=verified_at.astimezone(timezone.utc),
        environment_scope=binding,
        registration_digest=stored_digest)


_SELECT_REGISTRATION = """
SELECT identity_registration_id, principal_id, principal_kind,
       db_role_name, allowed_formal_history_domains,
       credential_binding_ref, identity_provider_ref, verified_at,
       environment_scope, environment_binding_digest,
       registration_digest
FROM cmd_core.trusted_identity_registration
"""


def read_registration_as(cur, principal_id: str):
    cur.execute(_SELECT_REGISTRATION + " WHERE principal_id = %s",
                (principal_id,))
    row = cur.fetchone()
    if row is None:
        return None
    return _row_to_registration(row)


# ---------------------------------------------------------------------------
# Bootstrap (SS4.4.2 item 3) and the registrar's own RLS-checked chain.
# ---------------------------------------------------------------------------


def _verify_existing_bootstrap_registrar(
        existing: Registration, binding: EnvironmentBinding,
        env_tag: str, registrar_pid: str) -> None:
    """Verify an existing registrar bootstrap row matches the requested
    environment and binding; raise CmdContractError on mismatch instead
    of reusing."""
    env_tag = _check_env_tag(env_tag)
    _validate_binding_environment(binding, env_tag)
    if existing.recompute_digest() != existing.registration_digest:
        raise CmdContractError(
            "bootstrap registrar row digest mismatch on re-verification")
    _validate_binding_environment(existing.environment_scope, env_tag)
    if existing.environment_scope != binding:
        raise CmdContractError(
            "bootstrap registrar existing row binding mismatch: "
            f"existing={existing.environment_scope.binding_digest!r}, "
            f"requested={binding.binding_digest!r}")
    expected = build_registration(
        binding, REGISTRAR_KIND, registrar_pid,
        existing.verified_at, env_tag=env_tag)
    if existing != expected:
        raise CmdContractError(
            "bootstrap registrar existing row does not match requested "
            f"{env_tag} registrar identity")


def bootstrap_registrar(dbname: str, binding: EnvironmentBinding,
                        verified_at: datetime,
                        env_tag: str = "iso") -> Registration:
    """One-time deployment-superuser seed of the first
    CMD_IDENTITY_REGISTRAR registration, outside RLS, with the
    registration_digest recomputed and checked before insert.  If
    the registrar row already exists, verify its digest, environment
    and binding against the request instead of re-seeding; any
    mismatch is a hard error.  Any other pre-existing row is a hard
    error."""
    check_deploy_target(dbname, env_tag)
    _validate_binding_environment(binding, env_tag)
    registrar_pid = next(
        pid for kind, _, pid in PRINCIPALS if kind == REGISTRAR_KIND)
    conn = admin_connection(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.trusted_identity_registration")
            total = int(cur.fetchone()[0])
            existing = read_registration_as(cur, registrar_pid)
            if existing is not None:
                _verify_existing_bootstrap_registrar(
                    existing, binding, env_tag, registrar_pid)
                return existing
            if total != 0:
                raise CmdContractError(
                    "identity table non-empty but registrar seed "
                    "missing; refusing to seed into a partial chain")
            seed = build_registration(binding, REGISTRAR_KIND,
                                      registrar_pid, verified_at,
                                      env_tag=env_tag)
            if seed.recompute_digest() != seed.registration_digest:
                raise CmdContractError("seed digest self-check failed")
            _insert_registration(cur, seed)
        conn.commit()
        return seed
    finally:
        conn.close()


class RegistrarSession:
    """The registrar principal's own connection: every write goes
    through the RLS policies as session_user
    u_cmd_iso_cmd_identity_registrar_01."""

    def __init__(self, dbname: str, env_tag: str = "iso"):
        self.dbname = dbname
        self.env_tag = _check_env_tag(env_tag)
        self.principal_id = next(
            pid for kind, _, pid in PRINCIPALS if kind == REGISTRAR_KIND)
        self.conn = role_connection(dbname, self.principal_id,
                                    env_tag=env_tag)

    def close(self):
        self.conn.close()

    def register(self, binding: EnvironmentBinding, kind: str,
                 principal_id: str, verified_at: datetime
                 ) -> Registration:
        _validate_binding_environment(binding, self.env_tag)
        registration = build_registration(binding, kind, principal_id,
                                          verified_at,
                                          env_tag=self.env_tag)
        with self.conn.cursor() as cur:
            _insert_registration(cur, registration)
        self.conn.commit()
        return registration

    def read(self, principal_id: str):
        with self.conn.cursor() as cur:
            return read_registration_as(cur, principal_id)

    def count_registrations(self) -> int:
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.trusted_identity_registration")
            return int(cur.fetchone()[0])

    def revoke(self, binding: EnvironmentBinding,
               target: Registration, revoked_at: datetime,
               reason_ref: str, revocation_id: str = None) -> dict:
        _validate_binding_environment(binding, self.env_tag)
        if not isinstance(target, Registration):
            raise CmdContractError("revoke target must be Registration")
        _validate_binding_environment(target.environment_scope, self.env_tag)
        if target.environment_scope.binding_digest != binding.binding_digest:
            raise CmdContractError(
                "revoke target environment_binding_digest does not match "
                "binding")
        if revocation_id is None:
            revocation_id = (
                f"ire-{self.env_tag}-"
                + target.principal_id.replace("_", "-"))
        fields = {
            "identity_registration_ref":
                target.identity_registration_id,
            "reason_ref": reason_ref,
            "revocation_event_id": revocation_id,
            "revoked_at": revoked_at.astimezone(timezone.utc),
            "revoked_by_principal_id": self.principal_id,
            "revoked_by_principal_kind": REGISTRAR_KIND,
        }
        digest = digest_of("IdentityRevocationEvent", fields)
        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cmd_core.identity_revocation_event (
                    revocation_event_id, identity_registration_ref,
                    revoked_by_principal_id, revoked_by_principal_kind,
                    revoked_at, reason_ref, environment_binding_digest,
                    revocation_digest)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (revocation_id, target.identity_registration_id,
                 self.principal_id, REGISTRAR_KIND,
                 fields["revoked_at"], reason_ref,
                 binding.binding_digest, digest))
        self.conn.commit()
        return {**fields, "revocation_digest": digest,
                "environment_binding_digest": binding.binding_digest}


def public_counts() -> dict:
    """The alphapilot_m12 public 0/0/0 evidence (read-only).

    Audit fix M-02: the fourth item is no longer scoped to the two
    identity tables only -- it now verifies the whole public table
    set (no table beyond the three pre-existing ones) and that no
    cmd_* schema exists in the formal database at all."""
    conn = admin_connection(ADMIN_DB)
    try:
        with conn.cursor() as cur:
            counts = {}
            for name in PUBLIC_PREEXISTING:
                cur.execute(f'SELECT count(*) FROM public."{name}"')
                counts[name] = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname = "
                "'public' AND tablename IN ('trusted_identity_"
                "registration', 'identity_revocation_event')")
            counts["identity_tables_in_public"] = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname = "
                "'public' AND tablename <> ALL(%s)",
                (list(PUBLIC_PREEXISTING),))
            counts["extra_tables_in_public"] = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM pg_namespace WHERE nspname "
                "IN ('cmd_core', 'cmd_sec', 'cmd_iso')")
            counts["cmd_schemas_in_formal"] = int(cur.fetchone()[0])
        return counts
    finally:
        conn.close()
