"""CMD slice-3 batch-1 live probe: isolated identity trust root.

Deploys the SS4.4.2 physical identity trust root into an isolated
database on the 5434 drill cluster (delivery database
``alphapilot_cmd_iso_slice3``; the integration test passes a fresh
HEAD-bound database through the same code path), bootstraps the
registrar per SS4.4.2 item 3, registers the full SS4.6 isolated
principal chain through the registrar's own RLS-checked session, and
then runs the batch-1 live evidence steps:

  roles and attributes, bootstrap digest, full-chain readback with
  digest recomputation, single-group membership, AI_OP zero
  visibility, reader visibility, the SS8.6 / SS4.4.2 grant matrix
  with AI_OP and TEMP table-privilege negatives plus the SS13.2 /
  SS8.6 domain allocations, non-registrar insert denial,
  UPDATE/DELETE denial, SET ROLE denial, foreign-environment digest
  rejection, backdated revocation denial, revocation + digest
  readback, revoked-principal rejection, duplicate revocation
  denial, and the alphapilot_m12 public 0/0/0 recheck.

Merged delivery B (batches 5+6) closes the probe: the SS4.4.2
item-6 spre_insert_policy live branches (producer SUCCEEDED /
COMMIT_UNKNOWN, RW-producer SUCCEEDED, failure-auditor BLOCKED,
five pinned negatives), the G14 behaviour leg (CMD-R11 ALLOWED /
DENIED audit rows landing through the consumer's own session,
CMD-R12b executor direct-write refusal, CMD-R12a's deterministic
REVOKE INSERT fail-closed fixture), the CMD-A10 database-layer
negative (unallocated version reader sees zero registry rows),
and the A13 assembly (all 17 isolated principals logging in as
themselves, SET ROLE refusal, session impersonation refusal).

Every step runs against the real database with real login roles --
no doubles anywhere in the chain.  Formal verdicts stay NOT_RUN;
this probe is isolated live evidence only.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.contracts.cmd import EnvironmentBinding, digest_of  # noqa: E402
from source_adapters.market import cmd_identity_postgres as identity  # noqa: E402

EXPECTED_PROBE_STEPS = 149

REGISTRAR_PID = next(pid for kind, _, pid in identity.PRINCIPALS
                     if kind == identity.REGISTRAR_KIND)


def _expect_sqlstate(fn, label: str, sqlstate: str) -> str:
    """Run fn, requiring failure with exactly the given SQLSTATE.

    Batch-2 fix round (Mira review comment 7938994408): the
    predecessor helper accepted ANY exception, so a negative step
    could report green without the mechanism under test ever
    being reached -- the DB26b forge died in JSON parsing
    (SQLSTATE 22P02) before the RLS policy judged it.  Every
    negative step now pins the SQLSTATE of the mechanism it
    verifies; a failure with the wrong code raises AssertionError
    and fails the whole probe run instead of passing silently.
    """
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - evidence step
        code = getattr(exc, "pgcode", None) or getattr(
            exc, "sqlstate", None)
        if code != sqlstate:
            raise AssertionError(
                f"{label}: expected SQLSTATE {sqlstate}, got "
                f"{type(exc).__name__} (SQLSTATE {code}): {exc}")
        return (f"{label}: {type(exc).__name__} "
                f"(SQLSTATE {code}): {exc}").strip()
    raise AssertionError(f"{label}: expected an error, none raised")


def _verify_as(dbname: str, principal_id: str, *args) -> bool:
    conn = identity.role_connection(dbname, principal_id)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cmd_sec.verify_current_principal("
                "%s, %s, %s, %s, %s)", args)
            return bool(cur.fetchone()[0])
    finally:
        conn.close()


def _verify_role_as(dbname: str, principal_id: str, env_digest: str,
                    kinds) -> bool:
    conn = identity.role_connection(dbname, principal_id)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT cmd_sec.verify_current_principal_role(%s, %s)",
                (env_digest, list(kinds)))
            return bool(cur.fetchone()[0])
    finally:
        conn.close()


def _count_as(dbname: str, principal_id: str, table: str) -> int:
    conn = identity.role_connection(dbname, principal_id)
    try:
        with conn.cursor() as cur:
            cur.execute(f"SELECT count(*) FROM cmd_core.{table}")
            return int(cur.fetchone()[0])
    finally:
        conn.close()


def run_probe(dbname: str = identity.DELIVERY_DB,
              run_scope: str = identity.DELIVERY_RUN_SCOPE) -> dict:
    from runtime.formal_db_invariants import (
        FORMAL_DB_BASELINE_20261228,
        read_formal_db_state,
    )
    formal_before = read_formal_db_state()
    counts_before = identity.public_counts()
    steps: list = []

    def step(name: str, ok: bool, detail: str) -> None:
        steps.append({"step": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise AssertionError(f"probe step failed: {name}: {detail}")

    now = datetime.now(timezone.utc)

    # -- deploy + binding ------------------------------------------------
    deployed = identity.deploy(dbname)
    if run_scope == identity.DELIVERY_RUN_SCOPE:
        binding = deployed.binding
    else:
        # Non-delivery run scopes (integration tests) derive their
        # own binding; their databases are fresh, so the chain is
        # built against this binding from an empty table.
        admin = _admin(dbname)
        try:
            binding = identity.derive_binding(
                admin, run_scope=run_scope, env_tag="iso",
                role_prefix=identity.ENV_ROLE_PREFIXES["iso"],
                credential_file=identity.ENV_PGPASSFILES["iso"])
        finally:
            admin.close()

    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_roles WHERE rolname = ANY(%s)",
                ([r for r in identity.OWNER_ROLES],))
            owners = int(cur.fetchone()[0])
            groups = {g for _, g, _ in identity.PRINCIPALS}
            cur.execute(
                "SELECT count(*) FROM pg_roles WHERE rolname = ANY(%s)",
                (sorted(groups),))
            group_count = int(cur.fetchone()[0])
            login_ids = [pid for _, _, pid in identity.PRINCIPALS]
            login_ids.append(identity.FIXTURE_PRINCIPAL_ID)
            cur.execute(
                "SELECT rolname, rolcanlogin, rolbypassrls, rolsuper "
                "FROM pg_roles WHERE rolname = ANY(%s)",
                ([identity.login_role_for(p) for p in login_ids],))
            login_rows = cur.fetchall()
    finally:
        conn.close()
    step("roles_present",
         owners == 2 and group_count == len(groups)
         and len(login_rows) == len(login_ids)
         and all(r[1] and not r[2] and not r[3] for r in login_rows),
         f"owners={owners} groups={group_count}/{len(groups)} "
         f"logins={len(login_rows)}/{len(login_ids)} "
         f"all LOGIN NOBYPASSRLS NOSUPERUSER")

    # -- bootstrap --------------------------------------------------------
    seed = identity.bootstrap_registrar(dbname, binding, now)
    step("bootstrap_seed_digest_verified",
         seed.recompute_digest() == seed.registration_digest
         and seed.principal_kind == identity.REGISTRAR_KIND,
         f"registrar={seed.principal_id} "
         f"digest={seed.registration_digest[:12]}... recomputed equal")

    # -- register the full chain through the registrar's own session -----
    session = identity.RegistrarSession(dbname)
    try:
        for kind, _group, principal_id in identity.PRINCIPALS:
            if principal_id == REGISTRAR_PID:
                continue
            if session.read(principal_id) is None:
                session.register(binding, kind, principal_id, now)
        if session.read(identity.FIXTURE_PRINCIPAL_ID) is None:
            session.register(binding, identity.FIXTURE_KIND,
                             identity.FIXTURE_PRINCIPAL_ID, now)
        total = session.count_registrations()

        readback_ok = True
        for _kind, _group, principal_id in identity.PRINCIPALS:
            row = session.read(principal_id)
            if row is None or row.recompute_digest() \
                    != row.registration_digest:
                readback_ok = False
        fixture = session.read(identity.FIXTURE_PRINCIPAL_ID)
        if fixture is None or fixture.recompute_digest() \
                != fixture.registration_digest:
            readback_ok = False
    finally:
        session.close()
    expected_rows = len(identity.PRINCIPALS) + 1
    step("chain_registered", total == expected_rows,
         f"registrations={total}/{expected_rows} "
         f"({len(identity.PRINCIPALS)} principals + 1 revocation "
         f"fixture)")
    step("readback_digest_recompute_all", readback_ok,
         "every stored registration_digest equals the SS7.4.1 "
         "recomputation from the stored row")

    # -- single-group membership ------------------------------------------
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            membership_ok = True
            detail_parts = []
            for kind, group_role, principal_id in identity.PRINCIPALS:
                cur.execute(
                    "SELECT g.rolname FROM pg_auth_members m "
                    "JOIN pg_roles g ON g.oid = m.roleid "
                    "JOIN pg_roles u ON u.oid = m.member "
                    "WHERE u.rolname = %s",
                    (identity.login_role_for(principal_id),))
                member_of = [r[0] for r in cur.fetchall()]
                if member_of != [group_role]:
                    membership_ok = False
                    detail_parts.append(
                        f"{principal_id}: {member_of}")
            cur.execute(
                "SELECT g.rolname FROM pg_auth_members m "
                "JOIN pg_roles g ON g.oid = m.roleid "
                "JOIN pg_roles u ON u.oid = m.member "
                "WHERE u.rolname = %s",
                (identity.login_role_for(identity.FIXTURE_PRINCIPAL_ID),))
            fixture_groups = [r[0] for r in cur.fetchall()]
            if fixture_groups != [identity.FIXTURE_GROUP_ROLE]:
                membership_ok = False
                detail_parts.append(f"fixture: {fixture_groups}")
    finally:
        conn.close()
    step("single_group_membership", membership_ok,
         "each login role is a member of exactly its one SS4.4.2 "
         "group role" if membership_ok else "; ".join(detail_parts))

    # -- visibility ---------------------------------------------------------
    # SS8.6: AI_OP holds zero privilege on both identity tables; the
    # audit fix (M-04) pins the denial to SQLSTATE 42501 per table
    # instead of accepting any exception as evidence.
    def _ai_op_read(table):
        _count_as(dbname, "ai_op_01", table)

    ai_op_detail_tir = _expect_sqlstate(
        lambda: _ai_op_read("trusted_identity_registration"),
        "AI_OP tir read", "42501")
    ai_op_detail_ire = _expect_sqlstate(
        lambda: _ai_op_read("identity_revocation_event"),
        "AI_OP ire read", "42501")
    step("ai_op_zero_visibility", True,
         f"AI_OP SELECT on both identity tables refused with "
         f"42501 ({ai_op_detail_tir}; {ai_op_detail_ire}) "
         f"(SS8.6: AI_OP has zero identity-table access)")

    reader_rows = _count_as(dbname, "cmd_audit_reader_01",
                            "trusted_identity_registration")
    step("reader_can_read", reader_rows == expected_rows,
         f"CMD_AUDIT_READER sees {reader_rows}/{expected_rows} "
         f"registration rows through tir_select_policy")

    # -- grant matrix (SS8.6 / SS4.4.2) + domain allocations --------------
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            def _tp(role, table, priv):
                cur.execute(
                    "SELECT has_table_privilege(%s, %s, %s)",
                    (role, f"cmd_core.{table}", priv))
                return bool(cur.fetchone()[0])

            def _sp(role, schema):
                cur.execute(
                    "SELECT has_schema_privilege(%s, %s, 'USAGE')",
                    (role, schema))
                return bool(cur.fetchone()[0])

            negatives = []
            for table in ("trusted_identity_registration",
                          "identity_revocation_event"):
                for role in ("role_ai_op",
                             "role_temp_asset_assembler"):
                    for priv in ("SELECT", "INSERT"):
                        if _tp(role, table, priv):
                            negatives.append(
                                f"{role} holds {priv} on {table}")
                for role in identity.READER_GROUP_ROLES:
                    if not _tp(role, table, "SELECT"):
                        negatives.append(
                            f"{role} missing SELECT on {table}")
                for _kind, group, _pid in identity.PRINCIPALS:
                    want = group == "role_cmd_identity_registrar"
                    if _tp(group, table, "INSERT") != want:
                        negatives.append(
                            f"{group} INSERT on {table} "
                            f"!= registrar-only")
            if _sp("role_temp_asset_assembler", "cmd_core"):
                negatives.append("temp holds cmd_core USAGE")
            if not _sp("role_temp_asset_assembler", "cmd_sec"):
                negatives.append("temp missing cmd_sec USAGE")
            for group in identity.FORMAL_GROUP_ROLES:
                if not _sp(group, "cmd_core") \
                        or not _sp(group, "cmd_sec"):
                    negatives.append(f"{group} missing schema USAGE")
            if _sp("public", "cmd_core") or _sp("public", "cmd_sec"):
                negatives.append("PUBLIC retains schema USAGE")
            cur.execute(
                "SELECT count(*) FROM pg_roles WHERE rolname IN "
                "('role_op_opinion', 'u_cmd_iso_op_opinion_01')")
            if int(cur.fetchone()[0]) != 0:
                negatives.append("out-of-set OP_OPINION roles remain")
    finally:
        conn.close()

    session = identity.RegistrarSession(dbname)
    try:
        alloc = {}
        for pid in ("m12_consumer_reader_01", "cmd_audit_reader_01",
                    "cmd_draft_builder_01", "cmd_version_reader_01"):
            row = session.read(pid)
            alloc[pid] = None if row is None else tuple(
                row.allowed_formal_history_domains)
    finally:
        session.close()
    alloc_ok = (
        alloc["m12_consumer_reader_01"] == identity.DESIGN_DOMAINS
        and alloc["cmd_audit_reader_01"] == identity.DESIGN_DOMAINS
        and alloc["cmd_draft_builder_01"]
        == (identity.OBSERVATION_DOMAIN,)
        and alloc["cmd_version_reader_01"] == ())
    step("grant_matrix_and_allocations", not negatives and alloc_ok,
         "SS8.6 grant matrix holds (15 reader groups SELECT, "
         "registrar-only INSERT, AI_OP/TEMP zero table privilege, "
         "TEMP cmd_sec-only USAGE, PUBLIC revoked, OP_OPINION "
         "roles absent) and SS13.2/SS8.6 allocations hold (M12 and "
         "AUDIT_READER eight domains, DRAFT_BUILDER observation "
         "only, VERSION_READER empty)"
         if not negatives and alloc_ok else
         f"negatives={negatives} allocations={alloc}")

    # -- write denials ------------------------------------------------------
    before = _count_as(dbname, "cmd_audit_reader_01",
                       "trusted_identity_registration")

    def _bad_insert():
        conn = identity.role_connection(dbname, "cmd_executor_01")
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO cmd_core.trusted_identity_"
                    "registration (identity_registration_id, "
                    "principal_id, principal_kind, db_role_name, "
                    "allowed_formal_history_domains, "
                    "credential_binding_ref, identity_provider_ref, "
                    "verified_at, environment_scope, "
                    "environment_binding_digest, registration_digest) "
                    "VALUES ('tir-iso-forged-01', 'forged_01', "
                    "'CMD_EXECUTOR', 'u_cmd_iso_cmd_executor_01', "
                    "'{}', 'cred:x', 'idp:x', now(), '{}', %s, %s)",
                    (binding.binding_digest, "0" * 64))
            conn.commit()
        finally:
            conn.close()

    insert_detail = _expect_sqlstate(_bad_insert, "executor insert", "42501")
    after = _count_as(dbname, "cmd_audit_reader_01",
                      "trusted_identity_registration")
    step("non_registrar_insert_denied", after == before,
         f"{insert_detail}; rows unchanged {before}->{after}")

    def _bad_update():
        conn = identity.role_connection(dbname, REGISTRAR_PID)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE cmd_core.trusted_identity_registration "
                    "SET credential_binding_ref = 'cred:tampered' "
                    "WHERE principal_id = 'ai_op_01'")
            conn.commit()
        finally:
            conn.close()

    def _bad_delete():
        conn = identity.role_connection(dbname, REGISTRAR_PID)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM cmd_core.identity_revocation_event")
            conn.commit()
        finally:
            conn.close()

    update_detail = _expect_sqlstate(_bad_update, "registrar update", "42501")
    delete_detail = _expect_sqlstate(_bad_delete, "registrar delete", "42501")
    step("update_delete_denied", True,
         f"SS4.2 zero-mutable-fields enforced: {update_detail}; "
         f"{delete_detail}")

    def _bad_set_role():
        conn = identity.role_connection(dbname, "ai_op_01")
        try:
            with conn.cursor() as cur:
                cur.execute("SET ROLE role_cmd_executor")
            conn.commit()
        finally:
            conn.close()

    set_role_detail = _expect_sqlstate(_bad_set_role, "set role", "42501")
    step("set_role_denied", True,
         f"SS4.4.2 ban on SET ROLE holds mechanically: "
         f"{set_role_detail}")

    # -- foreign environment digest rejected --------------------------------
    formal_binding = EnvironmentBinding.derive(
        1, 1, 1, "cmd_core", "FORMAL", None)
    wrong_env_role = _verify_role_as(
        dbname, "cmd_executor_01", formal_binding.binding_digest,
        ["CMD_EXECUTOR"])
    wrong_env_full = _verify_as(
        dbname, "cmd_executor_01",
        formal_binding.binding_digest, "cmd_executor_01",
        "CMD_EXECUTOR", identity.registration_id_for("cmd_executor_01"),
        ["CMD_EXECUTOR"])
    right_env_full = _verify_as(
        dbname, "cmd_executor_01",
        binding.binding_digest, "cmd_executor_01", "CMD_EXECUTOR",
        identity.registration_id_for("cmd_executor_01"),
        ["CMD_EXECUTOR"])
    step("foreign_env_digest_rejected",
         (not wrong_env_role) and (not wrong_env_full)
         and right_env_full,
         "isolated principals verify only against the isolated "
         "database's own binding digest; a FORMAL-shaped digest is "
         "rejected by both verification functions")

    # -- revocation sequence --------------------------------------------------
    session = identity.RegistrarSession(dbname)
    try:
        fixture = session.read(identity.FIXTURE_PRINCIPAL_ID)
        with session.conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM cmd_core.identity_revocation_event "
                "WHERE identity_registration_ref = %s",
                (fixture.identity_registration_id,))
            existing_revocations = int(cur.fetchone()[0])

        backdated_detail = "already revoked in an earlier run; " \
            "backdated retry covered by duplicate check below"
        backdated_ok = True
        revocation = None
        if existing_revocations == 0:
            def _backdated():
                session.revoke(
                    binding, fixture,
                    fixture.verified_at - timedelta(seconds=60),
                    "revocation-fixture:backdated-negative")
            backdated_detail = _expect_sqlstate(_backdated, "backdated revocation", "42501")
            session.conn.rollback()
            revocation = session.revoke(
                binding, fixture, datetime.now(timezone.utc),
                "revocation-fixture:cmd-db26d-negative-case")
        else:
            # Re-run form (audit fix M-04): the backdated negative
            # was executed and refused on the first run; a re-run
            # asserts the landed state (exactly one revocation row)
            # as an idempotency confirmation, not as first-run
            # denial evidence.
            backdated_ok = existing_revocations == 1
            backdated_detail = (
                "re-run idempotency confirmation: revocation rows "
                f"for the fixture = {existing_revocations}/1; the "
                "first-run backdated denial evidence stands from "
                "the initial run")
        step("revocation_backdated_denied", backdated_ok,
             backdated_detail)

        if revocation is not None:
            recomputed = digest_of(
                "IdentityRevocationEvent",
                {k: revocation[k] for k in (
                    "identity_registration_ref", "reason_ref",
                    "revocation_event_id", "revoked_at",
                    "revoked_by_principal_id",
                    "revoked_by_principal_kind")})
            digest_ok = recomputed == revocation["revocation_digest"]
        else:
            with session.conn.cursor() as cur:
                cur.execute(
                    "SELECT revocation_event_id, "
                    "identity_registration_ref, "
                    "revoked_by_principal_id, "
                    "revoked_by_principal_kind, revoked_at, reason_ref, "
                    "revocation_digest FROM cmd_core."
                    "identity_revocation_event WHERE "
                    "identity_registration_ref = %s",
                    (fixture.identity_registration_id,))
                row = cur.fetchone()
            recomputed = digest_of("IdentityRevocationEvent", {
                "identity_registration_ref": row[1],
                "reason_ref": row[5],
                "revocation_event_id": row[0],
                "revoked_at": row[4].astimezone(timezone.utc),
                "revoked_by_principal_id": row[2],
                "revoked_by_principal_kind": row[3]})
            digest_ok = recomputed == row[6]
        step("revocation_applied_digest_verified", digest_ok,
             "revocation row stored; revocation_digest recomputes "
             "equal from the stored row (SS7.4.1)")

        def _duplicate():
            session.revoke(
                binding, fixture, datetime.now(timezone.utc),
                "revocation-fixture:duplicate-negative",
                revocation_id="ire-iso-ai-op-revoked-fixture-01-dup")
        duplicate_detail = _expect_sqlstate(_duplicate, "duplicate revocation", "23505")
        session.conn.rollback()
        with session.conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM cmd_core.identity_revocation_event "
                "WHERE identity_registration_ref = %s",
                (fixture.identity_registration_id,))
            final_revocations = int(cur.fetchone()[0])
        step("duplicate_revocation_denied", final_revocations == 1,
             f"{duplicate_detail}; revocation rows for fixture stay 1 "
             f"(SS4.2: at most one revocation per registration)")
    finally:
        session.close()

    revoked_role_check = _verify_role_as(
        dbname, identity.FIXTURE_PRINCIPAL_ID, binding.binding_digest,
        ["AI_OP"])
    revoked_full_check = _verify_as(
        dbname, identity.FIXTURE_PRINCIPAL_ID,
        binding.binding_digest, identity.FIXTURE_PRINCIPAL_ID,
        "AI_OP",
        identity.registration_id_for(identity.FIXTURE_PRINCIPAL_ID),
        ["AI_OP"])
    live_role_check = _verify_role_as(
        dbname, "ai_op_01", binding.binding_digest, ["AI_OP"])
    step("revoked_principal_rejected",
         (not revoked_role_check) and (not revoked_full_check)
         and live_role_check,
         "after revocation the fixture principal fails both "
         "verification functions while the live AI_OP principal "
         "still verifies")

    # -- batch 2: domain ledgers, functions (C)-(F), DB26 ----------------
    from core.contracts.cmd import ExactProposalKey
    from source_adapters.market import cmd_domain_postgres as domain

    deployed_domain = domain.deploy_domain(dbname)
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_policies "
                "WHERE schemaname = 'cmd_core' "
                "AND tablename = ANY(%s)",
                (list(domain.DOMAIN_TABLES),))
            pol_count = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "JOIN pg_roles r ON r.oid = p.proowner "
                "WHERE n.nspname = 'cmd_sec' AND r.rolname = "
                "'cmd_rls_func_owner' AND p.proname = ANY(%s)",
                (["verify_current_principal_domain_read",
                  "verify_group_exists",
                  "verify_command_blocked_terminal_release",
                  "verify_qve_event_link"],))
            fn_count = int(cur.fetchone()[0])
    finally:
        conn.close()
    step("domain_deploy_counts",
         deployed_domain["tables"] == 13 and pol_count == 26
         and fn_count == 4,
         f"tables={deployed_domain['tables']} policies={pol_count}/26 "
         f"functions(C)-(F) owned by cmd_rls_func_owner={fn_count}/4")

    fx = domain.DomainFixtures(dbname, binding)
    fx.build()
    fx.build_drafts_and_approvals()
    fx.build_attempts()
    fx.build_r2_decision()
    fx.build_spa()
    qve_base = datetime.now(timezone.utc)

    def _qve(writer, event_id, qv, kind_, offset, linked_kind=None,
             linked_ref=None):
        fx.insert_qve(writer, event_id, qv, kind_,
                      qve_base + timedelta(seconds=offset),
                      linked_kind=linked_kind, linked_ref=linked_ref)

    _qve(fx.CDB, "qve-iso-op-enq", "qv-iso-op-0001",
         "ENQUEUED_PENDING", 0)
    _qve(fx.AR, "qve-iso-op-ac", "qv-iso-op-0001",
         "ANALYST_CONFIRMED", 60, linked_kind="ANALYST_REVIEW",
         linked_ref="ar-iso-0001")
    _qve(fx.OA, "qve-iso-op-oa", "qv-iso-op-0001",
         "OWNER_APPROVED", 120, linked_kind="OWNER_APPROVAL",
         linked_ref="oa-iso-0001")
    _qve(fx.CDB, "qve-iso-grp-enq", "qv-iso-grp-0001",
         "ENQUEUED_PENDING", 0)
    _qve(fx.OA, "qve-iso-grp-oa", "qv-iso-grp-0001",
         "OWNER_APPROVED", 120, linked_kind="OWNER_APPROVAL",
         linked_ref="oa-iso-grp-0001")
    _qve(fx.CDB, "qve-iso-cbt-enq", "qv-iso-cbt-0001",
         "ENQUEUED_PENDING", 0)
    _qve(fx.OA, "qve-iso-cbt-oa", "qv-iso-cbt-0001",
         "OWNER_APPROVED", 120, linked_kind="OWNER_APPROVAL",
         linked_ref="oa-iso-0002")

    def _admin_count(table, where="", params=()):
        conn = _admin(dbname)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT count(*) FROM cmd_core.{table} {where}",
                    params)
                return int(cur.fetchone()[0])
        finally:
            conn.close()

    def _call_as(principal_id, sql, params):
        conn = identity.role_connection(dbname, principal_id)
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchone()[0]
        finally:
            conn.close()

    # DB26a: AI_OP's OP_OPINION registration landed through its own
    # session; its stored digest recomputes; AI_OP sees only its own
    # proposal row.
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT registration_id, environment_binding_digest, "
                "exact_proposal_key, proposal_id, proposal_kind, "
                "proposal_source_kind, proposal_version, "
                "proposal_digest, pinned_version_ref, producer_module, "
                "producer_principal_id, producer_principal_kind, "
                "producer_verified_identity_ref, original_trade_date, "
                "target_identity_key, registered_at, "
                "registration_digest FROM cmd_core."
                "proposal_registration WHERE registration_id = "
                "'pr-iso-op-0001'")
            prow = cur.fetchone()
    finally:
        conn.close()
    recomputed = digest_of("ProposalRegistration", {
        "environment_binding": prow[1],
        "exact_proposal_key": ExactProposalKey(**prow[2]),
        "original_trade_date": prow[13],
        "pinned_version_ref": prow[8],
        "producer_module": prow[9],
        "producer_principal_id": prow[10],
        "producer_principal_kind": prow[11],
        "producer_verified_identity_ref": prow[12],
        "proposal_digest": prow[7],
        "proposal_id": prow[3],
        "proposal_kind": prow[4],
        "proposal_source_kind": prow[5],
        "proposal_version": prow[6],
        "registered_at": prow[15].astimezone(timezone.utc),
        "registration_id": prow[0],
        "target_identity_key": prow[14],
    })
    ai_op_pr = _count_as(dbname, "ai_op_01", "proposal_registration")
    step("db26a_op_opinion_registered",
         prow is not None and recomputed == prow[16] and ai_op_pr == 1,
         "DB26a: AI_OP (independent isolated login role, zero "
         "identity-table SELECT) registered OP_OPINION through "
         "verify_current_principal; stored registration_digest "
         "recomputes equal; AI_OP sees exactly its own 1 proposal "
         f"row (saw {ai_op_pr})")

    # DB26b: impersonation and SET ROLE both fail closed, zero rows
    # land.
    def _db26b_forge():
        conn = identity.role_connection(dbname, "ai_op_01")
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO cmd_core.proposal_registration ("
                    "registration_id, environment_binding_digest, "
                    "exact_proposal_key, proposal_id, proposal_kind, "
                    "proposal_source_kind, proposal_version, "
                    "proposal_digest, producer_principal_id, "
                    "producer_principal_kind, "
                    "producer_verified_identity_ref, registered_at, "
                    "registration_digest) VALUES ("
                    "'pr-iso-forged-0001', %s, "
                    "'{\"producer_module_or_source\": \"MANUAL_PROPOSER\""
                    ", \"proposal_id\": \"mp-iso-0001\", "
                    "\"pinned_version_ref\": \"pin:mp-iso-0001\"}'"
                    "::jsonb, 'mp-iso-0001', 'ANNOTATE_MAINLINE', "
                    "'MANUAL', 1, %s, 'manual_proposer_01', "
                    "'MANUAL_PROPOSER', %s, now(), %s)",
                    (binding.binding_digest, "0" * 64,
                     identity.registration_id_for("manual_proposer_01"),
                     "0" * 64))
            conn.commit()
        finally:
            conn.close()

    def _db26b_set_role():
        conn = identity.role_connection(dbname, "ai_op_01")
        try:
            with conn.cursor() as cur:
                cur.execute("SET ROLE role_cmd_executor")
            conn.commit()
        finally:
            conn.close()

    forge_detail = _expect_sqlstate(_db26b_forge, "db26b forge", "42501")
    set_role_detail2 = _expect_sqlstate(_db26b_set_role, "db26b set role", "42501")
    pr_total = _count_as(dbname, "cmd_audit_reader_01",
                         "proposal_registration")
    step("db26b_impersonation_blocked",
         pr_total == 5,
         f"DB26b: {forge_detail}; {set_role_detail2}; proposal "
         f"rows unchanged at {pr_total}/5 (zero landing)")

    # Function (C): domain read gate.
    c_m12_ok = _call_as(
        "m12_consumer_reader_01",
        "SELECT cmd_sec.verify_current_principal_domain_read("
        "%s, 'REGISTRY_LIVE_IDENTITY', ARRAY[]::text[])",
        (binding.binding_digest,))
    c_m12_bad = _call_as(
        "m12_consumer_reader_01",
        "SELECT cmd_sec.verify_current_principal_domain_read("
        "%s, 'NO_SUCH_DOMAIN', ARRAY[]::text[])",
        (binding.binding_digest,))
    c_cdb_obs = _call_as(
        "cmd_draft_builder_01",
        "SELECT cmd_sec.verify_current_principal_domain_read("
        "%s, 'OBSERVATION_POOL_T_MINUS_1', ARRAY[]::text[])",
        (binding.binding_digest,))
    c_cdb_bad = _call_as(
        "cmd_draft_builder_01",
        "SELECT cmd_sec.verify_current_principal_domain_read("
        "%s, 'REGISTRY_LIVE_IDENTITY', ARRAY[]::text[])",
        (binding.binding_digest,))
    step("function_c_domain_read",
         bool(c_m12_ok) and not c_m12_bad and bool(c_cdb_obs)
         and not c_cdb_bad,
         "function (C): M12 reader passes its allocated domain and "
         "fails an unallocated one; DRAFT_BUILDER passes only the "
         "observation domain (SS4.6-9/SS13.2 allocations)")

    # Function (D): group existence + digest binding.
    d_ok = _call_as(
        "cmd_executor_01",
        "SELECT cmd_sec.verify_group_exists(%s, 'grp-iso-0001', %s)",
        (binding.binding_digest, fx.ids["group_digest"]))
    d_bad = _call_as(
        "cmd_executor_01",
        "SELECT cmd_sec.verify_group_exists(%s, 'grp-iso-0001', %s)",
        (binding.binding_digest, "0" * 64))

    def _d_denied():
        _call_as(
            "cmd_draft_builder_01",
            "SELECT cmd_sec.verify_group_exists(%s, 'grp-iso-0001', "
            "%s)", (binding.binding_digest, fx.ids["group_digest"]))

    d_denied_detail = _expect_sqlstate(_d_denied, "function (D) grant", "42501")
    step("function_d_group_exists",
         bool(d_ok) and not d_bad,
         f"function (D): executor verifies the group digest binding "
         f"and rejects a wrong digest; DRAFT_BUILDER holds no "
         f"EXECUTE ({d_denied_detail})")

    # Function (E), single-command branch.
    e_single = _call_as(
        "cmd_failure_auditor_01",
        "SELECT cmd_sec.verify_command_blocked_terminal_release("
        "%s, 'qv-iso-op-0001', 'SINGLE_ATTEMPT_RESULT_EVENT', "
        "'care-iso-0001')", (binding.binding_digest,))
    e_single_bad = _call_as(
        "cmd_failure_auditor_01",
        "SELECT cmd_sec.verify_command_blocked_terminal_release("
        "%s, 'qv-iso-op-0001', 'SINGLE_ATTEMPT_RESULT_EVENT', "
        "'care-iso-9999')", (binding.binding_digest,))
    e_single_exec = _call_as(
        "cmd_executor_01",
        "SELECT cmd_sec.verify_command_blocked_terminal_release("
        "%s, 'qv-iso-op-0001', 'SINGLE_ATTEMPT_RESULT_EVENT', "
        "'care-iso-0001')", (binding.binding_digest,))
    step("function_e_single_release",
         bool(e_single) and not e_single_bad and not e_single_exec,
         "function (E) single branch: auditor verifies the blocked "
         "terminal release chain (OWNER_APPROVED latest state, "
         "BLOCKED/DETERMINISTIC_REJECTION result, rollback audit, "
         "draft digest binding); wrong ref and non-auditor callers "
         "fail closed")

    # COMMAND_BLOCKED_TERMINAL lands once; a second one is refused.
    _qve(fx.CFA, "qve-iso-cbt-cbt", "qv-iso-cbt-0001",
         "COMMAND_BLOCKED_TERMINAL", 180,
         linked_kind="SINGLE_ATTEMPT_RESULT_EVENT",
         linked_ref="care-iso-0002")

    def _second_cbt():
        conn = identity.role_connection(dbname, fx.CFA)
        try:
            with conn.cursor() as cur:
                pid, kind, ref = fx._triple(fx.CFA)
                cur.execute(
                    "INSERT INTO cmd_core.queue_version_event_ledger "
                    "(event_id, queue_version_id, "
                    "environment_binding_digest, event_kind, "
                    "actor_principal_id, actor_principal_kind, "
                    "actor_verified_identity_ref, linked_record_kind, "
                    "linked_record_ref, occurred_at, event_digest) "
                    "VALUES ('qve-iso-cbt-cbt2', 'qv-iso-cbt-0001', "
                    "%s, 'COMMAND_BLOCKED_TERMINAL', %s, %s, %s, "
                    "'SINGLE_ATTEMPT_RESULT_EVENT', 'care-iso-0002', "
                    "%s, %s)",
                    (binding.binding_digest, pid, kind, ref,
                     qve_base + timedelta(seconds=240), "0" * 64))
            conn.commit()
        finally:
            conn.close()

    cbt2_detail = _expect_sqlstate(_second_cbt, "second CBT", "42501")
    cbt_count = _admin_count(
        "queue_version_event_ledger",
        "WHERE queue_version_id = 'qv-iso-cbt-0001' "
        "AND event_kind = 'COMMAND_BLOCKED_TERMINAL'")
    step("qve_blocked_terminal_unique",
         cbt_count == 1,
         f"COMMAND_BLOCKED_TERMINAL landed once through the "
         f"qve_insert_policy (E)-gated fractal; second insert "
         f"refused ({cbt2_detail}); terminal rows stay {cbt_count}/1")

    # Function (E), group branch.
    e_group = _call_as(
        "cmd_failure_auditor_01",
        "SELECT cmd_sec.verify_command_blocked_terminal_release("
        "%s, 'qv-iso-grp-0001', 'GROUP_ATTEMPT', 'gatt-iso-0001')",
        (binding.binding_digest,))
    e_group_bad = _call_as(
        "cmd_failure_auditor_01",
        "SELECT cmd_sec.verify_command_blocked_terminal_release("
        "%s, 'qv-iso-grp-0001', 'SINGLE_ATTEMPT_RESULT_EVENT', "
        "'gatt-iso-0001')", (binding.binding_digest,))
    step("function_e_group_release",
         bool(e_group) and not e_group_bad,
         "function (E) group branch: every group member carries an "
         "APPROVED member approval, a group attempt and a BLOCKED / "
         "DETERMINISTIC_REJECTION result with rollback audit; the "
         "single-attempt kind against a group attempt fails")

    # Function (F): UB-16 R2 confirmation carrier.
    _qve(fx.OA, "qve-iso-r2-conf", "qv-iso-r2-0001",
         "OWNER_CONFIRMED_R2_FADE_CANDIDATE", 60,
         linked_kind="OWNER_DECISION_EVENT",
         linked_ref="ode-iso-r2-0001")

    def _r2_forged():
        conn = identity.role_connection(dbname, fx.OA)
        try:
            with conn.cursor() as cur:
                pid, kind, ref = fx._triple(fx.OA)
                cur.execute(
                    "INSERT INTO cmd_core.queue_version_event_ledger "
                    "(event_id, queue_version_id, "
                    "environment_binding_digest, event_kind, "
                    "actor_principal_id, actor_principal_kind, "
                    "actor_verified_identity_ref, linked_record_kind, "
                    "linked_record_ref, occurred_at, event_digest) "
                    "VALUES ('qve-iso-r2-forged', 'qv-iso-r2-0001', "
                    "%s, 'OWNER_CONFIRMED_R2_FADE_CANDIDATE', %s, %s, "
                    "%s, 'OWNER_DECISION_EVENT', 'ode-iso-9999', %s, "
                    "%s)",
                    (binding.binding_digest, pid, kind, ref,
                     qve_base + timedelta(seconds=120), "0" * 64))
            conn.commit()
        finally:
            conn.close()

    r2_forge_detail = _expect_sqlstate(_r2_forged, "forged R2 event", "42501")
    step("function_f_r2_carrier",
         True,
         "function (F): OWNER_CONFIRMED_R2_FADE_CANDIDATE landed "
         "through verify_qve_event_link (decision event + "
         "ANALYST_R2_PROMOTION/M09 binding); a forged decision ref "
         f"is refused ({r2_forge_detail})")

    # Function (F): manual-proposal withdrawal fractal.
    _qve(fx.MP, "qve-iso-mp-wd", "qv-iso-mp-0001", "WITHDRAWN", 60,
         linked_ref="reason:fixture-withdraw-manual")

    def _wd_foreign():
        conn = identity.role_connection(dbname, fx.MP)
        try:
            with conn.cursor() as cur:
                pid, kind, ref = fx._triple(fx.MP)
                cur.execute(
                    "INSERT INTO cmd_core.queue_version_event_ledger "
                    "(event_id, queue_version_id, "
                    "environment_binding_digest, event_kind, "
                    "actor_principal_id, actor_principal_kind, "
                    "actor_verified_identity_ref, linked_record_ref, "
                    "occurred_at, event_digest) VALUES ("
                    "'qve-iso-op-wd-foreign', 'qv-iso-op-0001', %s, "
                    "'WITHDRAWN', %s, %s, %s, "
                    "'reason:fixture-withdraw-foreign', %s, %s)",
                    (binding.binding_digest, pid, kind, ref,
                     qve_base + timedelta(seconds=300), "0" * 64))
            conn.commit()
        finally:
            conn.close()

    wd_detail = _expect_sqlstate(_wd_foreign, "foreign withdrawal", "42501")
    step("function_f_withdrawn_manual",
         True,
         "function (F): MANUAL_PROPOSER withdrew its own queue "
         "version through the self fractal; withdrawing another "
         f"principal's queue version is refused ({wd_detail})")

    # care_insert_policy guards.
    def _care_executor_blocked():
        conn = identity.role_connection(dbname, fx.CE)
        try:
            with conn.cursor() as cur:
                e_pid, e_kind, e_ref = fx._triple(fx.CE)
                cur.execute(
                    "INSERT INTO cmd_core."
                    "command_attempt_result_event_ledger ("
                    "attempt_result_event_id, attempt_id, command_id, "
                    "execution_idempotency_key, result_status, "
                    "attempt_termination_kind, failure_audit_ref, "
                    "executor_principal_id, executor_principal_kind, "
                    "executor_verified_identity_ref, "
                    "recorded_by_principal_id, "
                    "recorded_by_principal_kind, "
                    "recorded_by_verified_identity_ref, "
                    "environment_binding_digest, finished_at, "
                    "result_digest) VALUES ('care-iso-bad1', "
                    "'att-iso-0001', 'cmd-iso-0001', "
                    "'idem:att-iso-0001', 'BLOCKED', "
                    "'DETERMINISTIC_REJECTION', 'faa-iso-0001', %s, "
                    "%s, %s, %s, %s, %s, %s, now(), %s)",
                    (e_pid, e_kind, e_ref, e_pid, e_kind, e_ref,
                     binding.binding_digest, "0" * 64))
            conn.commit()
        finally:
            conn.close()

    def _care_cross_attempt():
        conn = identity.role_connection(dbname, fx.CFA)
        try:
            with conn.cursor() as cur:
                e_pid, e_kind, e_ref = fx._triple(fx.CE)
                r_pid, r_kind, r_ref = fx._triple(fx.CFA)
                cur.execute(
                    "INSERT INTO cmd_core."
                    "command_attempt_result_event_ledger ("
                    "attempt_result_event_id, attempt_id, command_id, "
                    "execution_idempotency_key, result_status, "
                    "attempt_termination_kind, failure_audit_ref, "
                    "executor_principal_id, executor_principal_kind, "
                    "executor_verified_identity_ref, "
                    "recorded_by_principal_id, "
                    "recorded_by_principal_kind, "
                    "recorded_by_verified_identity_ref, "
                    "environment_binding_digest, finished_at, "
                    "result_digest) VALUES ('care-iso-bad2', "
                    "'att-iso-0001', 'cmd-iso-0001', "
                    "'idem:att-iso-0001', 'BLOCKED', "
                    "'DETERMINISTIC_REJECTION', 'faa-iso-1001', %s, "
                    "%s, %s, %s, %s, %s, %s, now(), %s)",
                    (e_pid, e_kind, e_ref, r_pid, r_kind, r_ref,
                     binding.binding_digest, "0" * 64))
            conn.commit()
        finally:
            conn.close()

    care_bad1 = _expect_sqlstate(_care_executor_blocked, "executor BLOCKED care", "42501")
    care_bad2 = _expect_sqlstate(_care_cross_attempt, "cross-attempt care", "42501")
    # Scoped to the batch-2 fixture rows: merged delivery A adds
    # its own auditor-terminal rows later in the run.
    care_total = _admin_count(
        "command_attempt_result_event_ledger",
        "WHERE attempt_result_event_id LIKE 'care-iso-%%'")
    step("care_insert_guards",
         care_total == 4,
         f"care_insert_policy: executor writing BLOCKED refused "
         f"({care_bad1}); auditor binding a foreign attempt's "
         f"failure audit refused ({care_bad2}); result rows stay "
         f"{care_total}/4")

    # spa production-kind fractals.
    def _spa_rwop_derivation():
        conn = identity.role_connection(dbname, fx.RWOP)
        try:
            with conn.cursor() as cur:
                pid, kind, ref = fx._triple(fx.RWOP)
                cur.execute(
                    "INSERT INTO cmd_core."
                    "snapshot_production_attempt_ledger ("
                    "production_attempt_id, manifest_ref, "
                    "manifest_digest, production_kind, "
                    "snapshot_domain, snapshot_version, "
                    "environment_binding_digest, actor_principal_id, "
                    "actor_principal_kind, "
                    "actor_verified_identity_ref, attempted_at, "
                    "production_digest) VALUES ('spa-iso-bad1', "
                    "'run-manifest:spa-iso-bad1', %s, 'DERIVATION', "
                    "'REGISTRY_LIVE_IDENTITY', 'iso-v1', %s, %s, %s, "
                    "%s, now(), %s)",
                    (domain._fixture_digest("spa-manifest:bad1"),
                     binding.binding_digest, pid, kind, ref,
                     "0" * 64))
            conn.commit()
        finally:
            conn.close()

    spa_bad_detail = _expect_sqlstate(_spa_rwop_derivation, "RWOP DERIVATION spa", "42501")
    pid, kind, ref = fx._triple(fx.RWOP)
    rw_manifest_ref = "rw-manifest:spa-iso-rw-0001"
    rw_manifest_digest = domain._fixture_digest(
        "spa-manifest:spa-iso-rw-0001")
    fx._insert_if_absent(
        fx.RWOP, "snapshot_production_attempt_ledger",
        "production_attempt_id", "spa-iso-rw-0001",
        """
        INSERT INTO cmd_core.snapshot_production_attempt_ledger (
            production_attempt_id, manifest_ref, manifest_digest,
            production_kind, snapshot_domain,
            snapshot_version, environment_binding_digest,
            actor_principal_id, actor_principal_kind,
            actor_verified_identity_ref, attempted_at,
            production_digest)
        VALUES (%s, %s, %s, 'RW_OBSERVATION',
                'OBSERVATION_POOL_T_MINUS_1', 'iso-v1', %s, %s, %s,
                %s, now(), %s)
        """,
        ("spa-iso-rw-0001", rw_manifest_ref, rw_manifest_digest,
         binding.binding_digest, pid, kind, ref, "0" * 64))
    # Scoped to the batch-2 fixture rows: merged delivery B adds
    # its own spa-b-* attempts later in the run.
    spa_total = _admin_count(
        "snapshot_production_attempt_ledger",
        "WHERE production_attempt_id LIKE 'spa-iso-%%'")
    step("spa_prod_kind_fractals",
         spa_total == 2,
         f"TPL-INS-PROD-KIND: RW_OBSERVATION_PRODUCER writing a "
         f"DERIVATION attempt refused ({spa_bad_detail}); its own "
         f"RW_OBSERVATION attempt landed; spa rows {spa_total}/2")

    # Visibility matrix spot checks.
    def _cfa_read_drafts():
        _count_as(dbname, "cmd_failure_auditor_01",
                  "command_draft_ledger")

    cfa_draft_detail = _expect_sqlstate(_cfa_read_drafts, "auditor draft read", "42501")
    mp_qvr = _count_as(dbname, "manual_proposer_01",
                       "queue_version_registration")
    car_qve = _count_as(dbname, "cmd_audit_reader_01",
                        "queue_version_event_ledger")
    # Fixture chain counts (admin readback).
    chain_counts = {
        t: _admin_count(t) for t in (
            "manual_proposal_ledger", "proposal_registration",
            "queue_version_registration", "analyst_review_ledger",
            "command_draft_ledger", "command_group_ledger",
            "owner_approval_ledger", "command_attempt_ledger",
            "failed_attempt_audit_ledger",
            "command_attempt_result_event_ledger",
            "owner_decision_event_ledger",
            "snapshot_production_attempt_ledger",
            "queue_version_event_ledger")}
    # Merged deliveries A and B add their own attempt /
    # decision-event / production-attempt fixture rows later in
    # the run; the batch-2 chain counts stay scoped to the
    # batch-2 fixture ids so probe reruns remain idempotent.
    chain_counts["command_attempt_ledger"] = _admin_count(
        "command_attempt_ledger", "WHERE attempt_id LIKE 'att-iso-%%'")
    chain_counts["failed_attempt_audit_ledger"] = _admin_count(
        "failed_attempt_audit_ledger",
        "WHERE failed_audit_id LIKE 'faa-iso-%%'")
    chain_counts["command_attempt_result_event_ledger"] =         _admin_count(
            "command_attempt_result_event_ledger",
            "WHERE attempt_result_event_id LIKE 'care-iso-%%'")
    chain_counts["owner_decision_event_ledger"] = _admin_count(
        "owner_decision_event_ledger",
        "WHERE decision_event_id LIKE 'ode-iso-%%'")
    chain_counts["snapshot_production_attempt_ledger"] = \
        _admin_count(
            "snapshot_production_attempt_ledger",
            "WHERE production_attempt_id LIKE 'spa-iso-%%'")
    expected_chain = {
        "manual_proposal_ledger": 2, "proposal_registration": 5,
        "queue_version_registration": 5, "analyst_review_ledger": 1,
        "command_draft_ledger": 4, "command_group_ledger": 1,
        "owner_approval_ledger": 5, "command_attempt_ledger": 4,
        "failed_attempt_audit_ledger": 4,
        "command_attempt_result_event_ledger": 4,
        "owner_decision_event_ledger": 1,
        "snapshot_production_attempt_ledger": 2,
        "queue_version_event_ledger": 10}
    step("domain_chain_counts", chain_counts == expected_chain,
         f"fixture chain landed through writer sessions: "
         f"{chain_counts}")

    step("domain_visibility_matrix",
         mp_qvr == 2 and car_qve == 10,
         f"CMD_FAILURE_AUDITOR holds zero direct read on drafts "
         f"({cfa_draft_detail}); MANUAL_PROPOSER sees only its own "
         f"queue versions ({mp_qvr}/2); AUDIT_READER sees all "
         f"{car_qve}/10 queue events")


    # -- merged delivery A (batches 3+4): SS8.6 matrix tables, the
    # PERM-01a..48a / PERM-RLS-01..03 and ENV-01..18 live rows, and
    # the SS8.1-8.5 audit chain, all against the real isolated DB.
    from psycopg2.extras import Json as _Json

    from source_adapters.market import cmd_matrix_postgres as matrix

    deployed_matrix = matrix.deploy_matrix(dbname)
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM pg_policies "
                "WHERE schemaname = 'cmd_core' "
                "AND tablename = ANY(%s)",
                (list(matrix.MATRIX_TABLES),))
            matrix_core_policies = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM pg_policies "
                "WHERE schemaname = 'cmd_iso'")
            matrix_iso_policies = int(cur.fetchone()[0])
    finally:
        conn.close()
    step("matrix_deploy_counts",
         deployed_matrix["tables"] == 33
         and deployed_matrix["policies"] == 66
         and matrix_core_policies == 64
         and matrix_iso_policies == 2,
         f"merged-A+B deploy: tables={deployed_matrix['tables']}/33 "
         f"policies={deployed_matrix['policies']}/66 "
         f"(cmd_core {matrix_core_policies}/64 on the 32 matrix "
         f"tables, cmd_iso {matrix_iso_policies}/2); "
         f"spre_insert_policy (SS4.4.2 item 6) joined with merged "
         f"delivery B (S3-REG-08)")

    mfx = matrix.MatrixFixtures(dbname, binding)
    mfx.build()
    mfx.build_command_pair()
    mfx.build_snapshots_and_events()
    mfx.build_audit_chain()
    CDB, AR, OA = mfx.CDB, mfx.AR, mfx.OA
    CE, CFA, CSC = mfx.CE, mfx.CFA, mfx.CSC
    CRA, CIA, CVR = mfx.CRA, mfx.CIA, mfx.CVR
    CAR, M12, RWOP = mfx.CAR, mfx.M12, mfx.RWOP
    SPP, MP, AI_OP, TEMP = mfx.SPP, mfx.MP, mfx.AI_OP, mfx.TEMP
    REGISTRAR = seed.principal_id
    env = binding.binding_digest
    _now_dt = datetime.now(timezone.utc)

    def _triple(pid, prefix):
        return {
            f"{prefix}_principal_id": pid,
            f"{prefix}_principal_kind": matrix.KIND_OF_PID[pid],
            f"{prefix}_verified_identity_ref":
                identity.registration_id_for(pid),
        }

    def _faa_triple(pid):
        return {
            "principal_id": pid,
            "principal_kind": matrix.KIND_OF_PID[pid],
            "principal_verified_identity_ref":
                identity.registration_id_for(pid),
        }

    def _count_where_as(pid, table, where, params):
        conn = identity.role_connection(dbname, pid)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT count(*) FROM cmd_core.{table} "
                    f"WHERE {where}", params)
                return int(cur.fetchone()[0])
        finally:
            conn.close()

    def _neg(name, pid, table, row, key_col):
        detail = _expect_sqlstate(
            lambda: mfx.insert_row(pid, table, row), name, "42501")
        landed = _admin_count(
            table, f"WHERE {key_col} = %s", (row[key_col],))
        step(name, landed == 0,
             f"{detail}; zero rows landed in {table}")

    def _mrow(table, **mutations):
        row = mfx.row_for(table)
        row.update(mutations)
        return row

    # FORMAL-environment binding digest over the same cluster /
    # database / schema identity: the ENV rows present it and every
    # verify function must refuse it for this ISOLATED chain.
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT system_identifier FROM pg_control_system()")
            _sysid = int(cur.fetchone()[0])
            cur.execute(
                "SELECT oid FROM pg_database "
                "WHERE datname = current_database()")
            _dboid = int(cur.fetchone()[0])
            cur.execute(
                "SELECT oid FROM pg_namespace "
                "WHERE nspname = 'cmd_core'")
            _nsoid = int(cur.fetchone()[0])
    finally:
        conn.close()
    formal_env = EnvironmentBinding.derive(
        _sysid, _dboid, _nsoid, "cmd_core", "FORMAL",
        None).binding_digest

    _Z = "0" * 64
    TIR_ROW = {
        "identity_registration_id": "perm-01a",
        "principal_id": "perm_fake_01",
        "principal_kind": "CMD_EXECUTOR",
        "db_role_name": "u_cmd_iso_perm_fake_01",
        "allowed_formal_history_domains": [],
        "credential_binding_ref": "cred:iso:perm",
        "identity_provider_ref": "idp:alphapilot-cmd-iso",
        "verified_at": _now_dt,
        "environment_scope": _Json({}),
        "environment_binding_digest": env,
        "registration_digest": _Z,
    }
    IRE_ROW = {
        "revocation_event_id": "perm-02a",
        "identity_registration_ref":
            identity.registration_id_for(REGISTRAR),
        "revoked_by_principal_id": "perm_fake_01",
        "revoked_by_principal_kind": "CMD_IDENTITY_REGISTRAR",
        "revoked_at": _now_dt,
        "reason_ref": "reason:perm:02a",
        "environment_binding_digest": env,
        "revocation_digest": _Z,
    }

    def _prop_row(rid, source_kind, producer_pid):
        # Single-variable negatives (audit fix m-02): each row
        # carries a source-shape-legal pinned_version_ref /
        # producer_module pair for its own source_kind, so the only
        # violated gate is the one under test (RLS / env binding).
        if source_kind == "SYSTEM":
            pinned, module = "v1", "M08"
        elif source_kind in ("MANUAL", "OP_OPINION"):
            pinned, module = None, None
        else:
            pinned, module = "v1", None
        return {
            "registration_id": rid,
            "environment_binding_digest": env,
            "exact_proposal_key": _Json({
                "producer_module_or_source":
                    matrix.KIND_OF_PID[producer_pid],
                "proposal_id": rid,
                "pinned_version_ref": "v1"}),
            "proposal_id": rid,
            "proposal_kind": "MAINLINE_PROPOSAL",
            "proposal_source_kind": source_kind,
            "proposal_version": 1,
            "proposal_digest": _Z,
            "pinned_version_ref": pinned,
            "producer_module": module,
            **_triple(producer_pid, "producer"),
            "original_trade_date": None,
            "target_identity_key": None,
            "resolved_command_kind": None,
            "source_blocked_reason": None,
            "registered_at": _now_dt,
            "registration_digest": _Z,
        }

    MP_LEDGER_ROW = {
        "manual_proposal_id": "perm-04a",
        "environment_binding_digest": env,
        "command_kind": "ESTABLISH_MAINLINE",
        **_triple(CDB, "proposer"),
        "physical_subject_ref": "subject:perm:04a",
        "payload": _Json({}),
        "payload_digest": _Z,
        "evidence_refs": _Json([]),
        "created_at": _now_dt,
    }
    QVR_ROW = {
        "queue_version_id": "perm-06a",
        "theme_id": None,
        "environment_binding_digest": env,
        "proposal_ref": "prop-iso-sys-0001",
        "proposal_version": 1,
        "proposal_digest": _Z,
        "queue_generation": 1,
        "registered_at": _now_dt,
    }
    REVIEW_ROW = {
        "review_id": "perm-10",
        "environment_binding_digest": env,
        "proposal_ref": "prop-iso-sys-0001",
        "proposal_version": 1,
        "proposal_digest": _Z,
        "review_decision": "CONFIRMED",
        "review_evidence_refs": _Json([]),
        **_triple(AR, "reviewer"),
        "reviewed_at": _now_dt,
        "review_digest": _Z,
    }
    DRAFT_ROW = {
        "command_id": "perm-11a",
        "command_group_id": None,
        "command_kind": "ESTABLISH_MAINLINE",
        "target_domain": "REGISTRY_LIVE_IDENTITY",
        "target_identity_key": "mainline:perm",
        "queue_version_id": "qv-iso-op-0001",
        "proposal_ref": "prop-iso-sys-0001",
        "proposal_version": 1,
        "proposal_digest": _Z,
        "group_proposal_ref": None,
        "member_order": None,
        "member_proposal_ref": None,
        "environment_binding_digest": env,
        "submission_idempotency_key": "submit:perm-11a",
        **_triple(CE, "submitter"),
        "payload": _Json({}),
        "command_digest": _Z,
        "draft_digest": _Z,
        "created_at": _now_dt,
    }
    GROUP_ROW = {
        "command_group_id": "perm-12",
        "environment_binding_digest": env,
        "group_proposal_ref": "gp-mx-0001",
        "group_proposal_digest": _Z,
        "member_command_ids": [],
        "execution_order": [],
        "member_item_digests": [],
        **_triple(CE, "builder"),
        "group_digest": _Z,
        "created_at": _now_dt,
    }
    OA_ROW = {
        "approval_id": "perm-13",
        "command_id": "cmd-mx-audit-0001",
        "command_group_id": None,
        "approval_decision": "APPROVED",
        "approval_purpose_kind": "INITIAL_APPROVAL",
        "command_digest": _Z,
        "approved_command_item_id": "item:perm:13",
        "group_proposal_ref": None,
        "group_digest": None,
        "member_command_ids": None,
        "companion_expectations": _Json([]),
        "expected_parent_versions": _Json([]),
        "readback_matrix": _Json([]),
        "review_matrix": _Json([]),
        "reviewer_principal_id": None,
        "reviewer_principal_kind": None,
        "review_ref": None,
        "review_digest": None,
        "review_mode": "ANALYST_REVIEWED",
        "direct_ruling_basis_refs": _Json([]),
        "direct_ruling_declaration": None,
        "business_effective_date": _now_dt.date(),
        **_triple(OA, "owner"),
        "environment_binding_digest": env,
        "approved_at": _now_dt,
        "approval_digest": _Z,
    }
    ODE_ROW = {
        "decision_event_id": "perm-14",
        "approval_ref": "oa-iso-0001",
        "command_id": "cmd-mx-audit-0001",
        "command_digest": _Z,
        "decision_kind": "WITHDRAW_BEFORE_EXECUTION",
        **_triple(OA, "owner"),
        "environment_binding_digest": env,
        "reason_ref": "reason:perm:14",
        "decided_at": _now_dt,
        "decision_digest": _Z,
    }
    ATT_ROW = {
        "attempt_id": "perm-21",
        "group_attempt_id": None,
        "command_group_id": None,
        "command_id": "cmd-mx-audit-0001",
        "execution_idempotency_key": "idem:perm-21",
        "command_digest": _Z,
        **_triple(CE, "executor"),
        "environment_binding_digest": env,
        "attempt_started_at": _now_dt,
        "attempt_digest": _Z,
    }

    def _care_row(eid, attempt_id, command_id, idem, recorded_pid,
                  result_status, termination, faa_ref, receipt_ref):
        return {
            "attempt_result_event_id": eid,
            "attempt_id": attempt_id,
            "group_attempt_id": None,
            "command_group_id": None,
            "command_id": command_id,
            "execution_idempotency_key": idem,
            "result_status": result_status,
            "attempt_termination_kind": termination,
            "failure_audit_ref": faa_ref,
            "receipt_ref": receipt_ref,
            **_triple(CE, "executor"),
            **_triple(recorded_pid, "recorded_by"),
            "environment_binding_digest": env,
            "finished_at": _now_dt,
            "result_digest": _Z,
        }

    def _spa_row(aid, kind, actor_pid):
        return {
            "production_attempt_id": aid,
            "manifest_ref": f"run-manifest:{aid}",
            "manifest_digest": _Z,
            "production_kind": kind,
            "snapshot_domain": "REGISTRY_LIVE_IDENTITY",
            "snapshot_version": "iso-v1",
            "environment_binding_digest": env,
            **_triple(actor_pid, "actor"),
            "attempted_at": _now_dt,
            "production_digest": _Z,
        }

    def _spre_row(eid, actor_pid, result_status):
        return {
            "production_result_event_id": eid,
            "environment_binding_digest": env,
            "production_attempt_id": "spa-iso-rw-0001",
            "production_kind": "DERIVATION",
            "manifest_digest": _Z,
            "result_status": result_status,
            "result_set_ref": None,
            "failure_audit_ref": None,
            **_triple(actor_pid, "actor"),
            **_triple(actor_pid, "recorded_by"),
            "finished_at": _now_dt,
            "result_digest": _Z,
        }

    FAA_ROW_38A = {
        "failed_audit_id": "perm-38a",
        "attempt_id": "att-iso-0001",
        "command_id": "cmd-iso-0001",
        "attempt_kind": "COMMAND_ATTEMPT",
        "failure_class": "EXECUTION_FAILURE",
        "failure_code": "PERM_NEGATIVE",
        "failure_outcome": "BLOCKED",
        "failure_detail_ref": "detail:perm:38a",
        "request_ref": "req:perm:38a",
        "production_manifest_ref": None,
        "rollback_confirmed": True,
        **_faa_triple(CE),
        "environment_binding_digest": env,
        "observed_at": _now_dt,
        "audit_digest": _Z,
    }
    STOP_ROW = {
        "stop_event_id": "perm-39",
        "environment_binding_digest": env,
        **_triple(CE, "controller"),
        "stop_scope": "ENVIRONMENT_WRITE_PATH",
        "target_domain": None,
        "stop_reason": "PERM_NEGATIVE",
        "failed_audit_ref": None,
        "stopped_at": _now_dt,
        "stop_digest": _Z,
    }
    SREL_ROW = {
        "release_event_id": "perm-40",
        "environment_binding_digest": env,
        "stop_event_ref": "stop-mx-0001",
        **_triple(CE, "controller"),
        "release_reason_ref": "reason:perm:40",
        "released_at": _now_dt,
        "release_digest": _Z,
    }
    GREL_ROW = {
        "reconciliation_event_id": "perm-48a",
        "environment_binding_digest": env,
        "command_group_id": "grp-iso-0001",
        "group_digest": _Z,
        "reconciliation_round_no": 9,
        "round_step_seq": 1,
        "reconciliation_event_kind": "RECONCILIATION_STARTED",
        "checked_member_command_ids": _Json([]),
        "applied_member_command_ids": _Json([]),
        "non_applied_member_command_ids": _Json([]),
        "stop_event_ref": None,
        **_triple(CDB, "actor"),
        "occurred_at": _now_dt,
        "event_digest": _Z,
    }

    # PERM insert negatives (grant-level or RLS-level, all 42501
    # with zero landed rows).  SELECT/UPDATE negatives and the two
    # queue-event rows follow after this table.
    _PERM_NEG = (
        ("perm_01a", CE, "trusted_identity_registration", TIR_ROW,
         "identity_registration_id"),
        ("perm_02a", CE, "identity_revocation_event", IRE_ROW,
         "revocation_event_id"),
        ("perm_03a", AI_OP, "proposal_registration",
         _prop_row("perm-03a", "SYSTEM", AI_OP), "registration_id"),
        ("perm_03b", MP, "proposal_registration",
         _prop_row("perm-03b", "MANUAL", SPP), "registration_id"),
        ("perm_04a", CDB, "manual_proposal_ledger", MP_LEDGER_ROW,
         "manual_proposal_id"),
        ("perm_05", CE, "queue_theme_registration",
         _mrow("queue_theme_registration", theme_id="perm-05"),
         "theme_id"),
        ("perm_06a", CE, "queue_version_registration", QVR_ROW,
         "queue_version_id"),
        ("perm_07", CDB, "queue_theme_assignment_event_ledger",
         _mrow("queue_theme_assignment_event_ledger",
               assignment_event_id="perm-07"), "assignment_event_id"),
        ("perm_09", CDB, "queue_judgment_record",
         _mrow("queue_judgment_record",
               judgment_record_id="perm-09"), "judgment_record_id"),
        ("perm_10", CE, "analyst_review_ledger", REVIEW_ROW,
         "review_id"),
        ("perm_11a", CE, "command_draft_ledger", DRAFT_ROW,
         "command_id"),
        ("perm_12", CE, "command_group_ledger", GROUP_ROW,
         "command_group_id"),
        ("perm_13", CDB, "owner_approval_ledger", OA_ROW,
         "approval_id"),
        ("perm_14", CE, "owner_decision_event_ledger", ODE_ROW,
         "decision_event_id"),
        ("perm_15", CE, "run_authorization_registration",
         _mrow("run_authorization_registration",
               authorization_id="perm-15"), "authorization_id"),
        ("perm_16", CRA, "run_manifest_ledger",
         _mrow("run_manifest_ledger", run_manifest_id="perm-16"),
         "run_manifest_id"),
        ("perm_17", CE, "initialization_authorization_registration",
         _mrow("initialization_authorization_registration",
               authorization_id="perm-17"), "authorization_id"),
        ("perm_18", CIA, "initialization_manifest_ledger",
         _mrow("initialization_manifest_ledger",
               initialization_id="perm-18"), "initialization_id"),
        ("perm_19", CE, "catchup_plan_ledger",
         _mrow("catchup_plan_ledger", catchup_plan_id="perm-19"),
         "catchup_plan_id"),
        ("perm_20", AR, "catchup_registration_event_ledger",
         _mrow("catchup_registration_event_ledger",
               catchup_event_id="perm-20"), "catchup_event_id"),
        ("perm_21", CDB, "command_attempt_ledger", ATT_ROW,
         "attempt_id"),
        ("perm_22a", CE, "command_attempt_result_event_ledger",
         _care_row("perm-22a", "att-iso-0001", "cmd-iso-0001",
                   "idem:att-iso-0001", CE, "BLOCKED",
                   "DETERMINISTIC_REJECTION", "faa-iso-0001", None),
         "attempt_result_event_id"),
        ("perm_22b", CFA, "command_attempt_result_event_ledger",
         _care_row("perm-22b", "att-iso-0001", "cmd-iso-0001",
                   "idem:att-iso-0001", CFA, "SUCCEEDED",
                   "NORMAL_COMPLETION", None, "receipt:perm:22b"),
         "attempt_result_event_id"),
        ("perm_23a", RWOP, "snapshot_production_attempt_ledger",
         _spa_row("perm-23a", "DERIVATION", RWOP),
         "production_attempt_id"),
        ("perm_23b", CE, "snapshot_production_attempt_ledger",
         _spa_row("perm-23b", "RW_OBSERVATION", CE),
         "production_attempt_id"),
        ("perm_24a", RWOP, "snapshot_production_result_event_ledger",
         _spre_row("perm-24a", RWOP, "SUCCEEDED"),
         "production_result_event_id"),
        ("perm_24b", CFA, "snapshot_production_result_event_ledger",
         _spre_row("perm-24b", CFA, "SUCCEEDED"),
         "production_result_event_id"),
        ("perm_25a", CDB, "snapshot_production_registration",
         _mrow("snapshot_production_registration",
               production_registration_id="perm-25a"),
         "production_registration_id"),
        ("perm_26", CDB, "snapshot_production_result_set_ledger",
         _mrow("snapshot_production_result_set_ledger",
               result_set_id="perm-26"), "result_set_id"),
        ("perm_27", RWOP, "snapshot_production_audit_ledger",
         _mrow("snapshot_production_audit_ledger",
               production_audit_id="perm-27",
               **_triple(RWOP, "actor")), "production_audit_id"),
        ("perm_28a", CDB, "command_ledger",
         _mrow("command_ledger", command_id="perm-28a",
               execution_idempotency_key="f" * 64), "command_id"),
        ("perm_29a", CDB, "domain_event_ledger",
         _mrow("domain_event_ledger", domain_event_id="perm-29a"),
         "domain_event_id"),
        ("perm_30a", CDB, "active_pool_segment_projection",
         _mrow("active_pool_segment_projection",
               active_segment_id="perm-30a"), "active_segment_id"),
        ("perm_31a", M12, "formal_history_snapshot",
         _mrow("formal_history_snapshot",
               snapshot_version="v-perm-31a"), "snapshot_version"),
        ("perm_32a", CVR, "snapshot_version_registry",
         _mrow("snapshot_version_registry",
               registry_entry_id="perm-32a"), "registry_entry_id"),
        ("perm_33", CDB, "publication_set_ledger",
         _mrow("publication_set_ledger",
               publication_set_id="perm-33"), "publication_set_id"),
        ("perm_34", CDB, "cmd_manifest",
         _mrow("cmd_manifest", manifest_id="perm-34"), "manifest_id"),
        ("perm_35", CDB, "intermediate_state_registration",
         _mrow("intermediate_state_registration",
               intermediate_state_id="perm-35"),
         "intermediate_state_id"),
        ("perm_36", CDB, "intermediate_state_release_event",
         _mrow("intermediate_state_release_event",
               release_event_id="perm-36"), "release_event_id"),
        ("perm_37", CDB, "command_audit_ledger",
         _mrow("command_audit_ledger", audit_id="perm-37",
               command_id="perm-37-cmd"), "audit_id"),
        ("perm_38a", CE, "failed_attempt_audit_ledger", FAA_ROW_38A,
         "failed_audit_id"),
        ("perm_39", CE, "stop_registry", STOP_ROW, "stop_event_id"),
        ("perm_40", CE, "stop_release_event", SREL_ROW,
         "release_event_id"),
        ("perm_41", CDB, "applied_command_receipt",
         _mrow("applied_command_receipt", receipt_id="perm-41"),
         "receipt_id"),
        ("perm_42", CE, "post_commit_readback_record",
         _mrow("post_commit_readback_record", readback_id="perm-42",
               production_result_set_ref="sprs-mx-perm42"),
         "readback_id"),
        ("perm_43", RWOP, "rw_observation_manifest_ledger",
         _mrow("rw_observation_manifest_ledger",
               rw_manifest_id="perm-43"), "rw_manifest_id"),
        ("perm_44a", CE, "observation_snapshot",
         _mrow("observation_snapshot",
               snapshot_version="v-perm-44a"), "snapshot_version"),
        ("perm_44b", RWOP, "formal_history_snapshot",
         _mrow("formal_history_snapshot",
               snapshot_version="v-perm-44b"), "snapshot_version"),
        ("perm_45a", CE, "audit_access_record",
         _mrow("audit_access_record", audit_id="perm-45a"),
         "audit_id"),
        ("perm_46b", TEMP, "queue_theme_registration",
         _mrow("queue_theme_registration", theme_id="perm-46b"),
         "theme_id"),
        ("perm_47a", AR, "group_proposal_registration",
         _mrow("group_proposal_registration",
               group_proposal_id="perm-47a"), "group_proposal_id"),
        ("perm_48a", CDB, "group_reconciliation_event_ledger",
         GREL_ROW, "reconciliation_event_id"),
        ("perm_rls_02", CE, "queue_theme_assignment_event_ledger",
         _mrow("queue_theme_assignment_event_ledger",
               assignment_event_id="perm-rls-02"),
         "assignment_event_id"),
        ("perm_rls_03", CDB, "catchup_registration_event_ledger",
         _mrow("catchup_registration_event_ledger",
               catchup_event_id="perm-rls-03",
               event_kind="WITHDRAWN",
               reason_code="CATCHUP_WITHDRAWN_BY_OWNER"),
         "catchup_event_id"),
    )
    for _name, _pid, _table, _row, _key in _PERM_NEG:
        _neg(_name, _pid, _table, _row, _key)

    # PERM-38b layer honesty (audit fix M-04, S3-REG-26): the
    # design's PERM-38b targets the FailedAttemptAuditLedger
    # controlled interface (an executor reporting another principal's
    # attempt failure) -- a service-layer surface whose body lands
    # in slice 4.  The DB-layer substitute formerly run under this
    # name (a BLOCKED row against
    # command_attempt_result_event_ledger, duplicating perm_22a) is
    # withdrawn: it is not PERM-38b evidence.  This step asserts only
    # that no such substitute row exists.
    perm38b_substitute = _admin_count(
        "command_attempt_result_event_ledger",
        "WHERE attempt_result_event_id = 'perm-38b'")
    step("perm_38b",
         perm38b_substitute == 0,
         "PERM-38b layer note (S3-REG-26): the controlled-interface "
         "body is service-layer (slice 4); the former DB-layer "
         "substitute row against "
         "command_attempt_result_event_ledger is withdrawn and no "
         f"longer counted as PERM-38b evidence (substitute rows "
         f"{perm38b_substitute}/0)")

    # PERM read/update negatives and the two queue-event rows.
    def _neg_select(name, pid, table):
        detail = _expect_sqlstate(
            lambda: _count_as(dbname, pid, table), name, "42501")
        step(name, True, f"{detail}; zero direct read on {table}")

    _neg_select("perm_01b", AI_OP, "trusted_identity_registration")
    _neg_select("perm_02b", AI_OP, "identity_revocation_event")
    _neg_select("perm_04b", AI_OP, "manual_proposal_ledger")
    _neg_select("perm_11b", AI_OP, "command_draft_ledger")
    _neg_select("perm_25b", RWOP, "snapshot_production_registration")
    _neg_select("perm_30b", RWOP, "active_pool_segment_projection")
    _neg_select("perm_45b", CDB, "audit_access_record")

    def _neg_update(name, pid, sql, params):
        def _do():
            conn = identity.role_connection(dbname, pid)
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                conn.commit()
            finally:
                conn.close()
        detail = _expect_sqlstate(_do, name, "42501")
        step(name, True, f"{detail}; update refused")

    _neg_update(
        "perm_06b", CDB,
        "UPDATE cmd_core.queue_version_registration "
        "SET queue_generation = 99 WHERE queue_version_id = %s",
        ("qv-iso-op-0001",))
    _neg_update(
        "perm_28b", CE,
        "UPDATE cmd_core.command_ledger SET command_kind = %s "
        "WHERE command_id = %s",
        ("PERM_TAMPER", "cmd-mx-audit-0001"))
    _neg_update(
        "perm_45c", M12,
        "UPDATE cmd_core.audit_access_record "
        "SET auth_decision = %s WHERE audit_id = %s",
        ("PERM_TAMPER", "aar-mx-0001"))

    def _qve_neg(name, writer, event_id, event_kind, **kw):
        detail = _expect_sqlstate(
            lambda: fx.insert_qve(writer, event_id, "qv-iso-op-0001",
                                  event_kind, _now_dt, **kw),
            name, "42501")
        landed = _admin_count(
            "queue_version_event_ledger",
            "WHERE event_id = %s", (event_id,))
        step(name, landed == 0,
             f"{detail}; zero rows landed in "
             f"queue_version_event_ledger")

    _qve_neg("perm_08", CFA, "perm-08", "COMMAND_APPLIED")
    _qve_neg("perm_rls_01", CDB, "perm-rls-01", "OWNER_APPROVED",
             linked_kind="OWNER_APPROVAL", linked_ref="oa-iso-0001")

    # Domain-visibility rows (SS13.12.2 29b/31b/32b).  PERM-29b/31b
    # carry a literal precondition that does not exist on this
    # chain (M12_CONSUMER_READER holds the full eight-domain
    # allocation, S3-REG-05), so the equivalent same-mechanism form
    # runs against CMD_DRAFT_BUILDER (allocation exactly
    # {OBSERVATION_POOL_T_MINUS_1}); PERM-32b is literal
    # (CMD_VERSION_READER allocation is empty).  S3-REG-13.
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT allowed_formal_history_domains "
                "FROM cmd_core.trusted_identity_registration "
                "WHERE principal_id = %s", (M12,))
            m12_domains = list(cur.fetchone()[0])
    finally:
        conn.close()
    anno_admin = _admin_count(
        "domain_event_ledger",
        "WHERE snapshot_domain = 'FORMAL_ANNOTATION'")
    anno_cdb = _count_where_as(
        CDB, "domain_event_ledger",
        "snapshot_domain = 'FORMAL_ANNOTATION'", ())
    step("perm_29b",
         anno_admin == 1 and anno_cdb == 0
         and "FORMAL_ANNOTATION" in m12_domains
         and "LIVE_SCOPE" in m12_domains,
         f"PERM-29b equivalent form (S3-REG-13): the design's "
         f"literal precondition is absent - M12's registered "
         f"allocation contains FORMAL_ANNOTATION and LIVE_SCOPE "
         f"({sorted(m12_domains)}); CMD_DRAFT_BUILDER (allocation "
         f"exactly the observation domain) sees 0/{anno_admin} "
         f"FORMAL_ANNOTATION domain events")
    live_admin = _admin_count(
        "formal_history_snapshot",
        "WHERE snapshot_domain = 'LIVE_SCOPE'")
    live_cdb = _count_where_as(
        CDB, "formal_history_snapshot",
        "snapshot_domain = 'LIVE_SCOPE'", ())
    step("perm_31b",
         live_admin >= 1 and live_cdb == 0,
         f"PERM-31b equivalent form (S3-REG-13): CMD_DRAFT_BUILDER "
         f"sees 0/{live_admin} LIVE_SCOPE formal-history snapshots "
         f"through TPL-SEL-DOMAIN")
    svr_admin = _admin_count(
        "snapshot_version_registry",
        "WHERE snapshot_domain = 'LIVE_SCOPE'")
    svr_cvr = _count_where_as(
        CVR, "snapshot_version_registry",
        "snapshot_domain = 'LIVE_SCOPE'", ())
    step("perm_32b",
         svr_admin == 1 and svr_cvr == 0,
         f"PERM-32b literal: CMD_VERSION_READER (empty allocation) "
         f"sees 0/{svr_admin} LIVE_SCOPE version-registry rows")

    def _neg_select_iso(name, pid):
        def _do():
            conn = identity.role_connection(dbname, pid)
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT count(*) FROM "
                        "cmd_iso.temp_asset_fixture")
                    cur.fetchone()
            finally:
                conn.close()
        detail = _expect_sqlstate(_do, name, "42501")
        step(name, True,
             f"{detail}; zero access to cmd_iso.temp_asset_fixture")

    _neg_select_iso("perm_46a", CE)

    # -- SS8.6 grant reconciliation over every matrix table --------
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name, grantee, privilege_type "
                "FROM information_schema.role_table_grants "
                "WHERE table_schema = 'cmd_core' "
                "AND grantee LIKE 'role\\_%'")
            actual_grants = {
                (r[0], r[1], r[2]) for r in cur.fetchall()}
    finally:
        conn.close()
    expected_grants = set()
    for _table, _readers, _writers in matrix._GRANTS:
        for _kind in _readers:
            expected_grants.add(
                (_table, matrix.GROUP_OF_KIND[_kind], "SELECT"))
        for _kind in _writers:
            expected_grants.add(
                (_table, matrix.GROUP_OF_KIND[_kind], "INSERT"))
    expected_grants.add(
        ("active_pool_segment_projection",
         matrix.GROUP_OF_KIND["CMD_EXECUTOR"], "UPDATE"))
    expected_grants.add(
        ("active_pool_segment_projection",
         matrix.GROUP_OF_KIND["CMD_EXECUTOR"], "DELETE"))
    matrix_tables = set(matrix.MATRIX_TABLES)
    actual_matrix = {
        g for g in actual_grants if g[0] in matrix_tables}
    step("matrix_grants_reconciled",
         actual_matrix == expected_grants,
         f"SS8.6 reconciliation over 32 matrix tables x 17 group "
         f"roles: {len(actual_matrix)} grants present, "
         f"{len(expected_grants)} expected, symmetric difference "
         f"{sorted(actual_matrix ^ expected_grants)[:6]}; "
         f"UPDATE/DELETE exist only on "
         f"active_pool_segment_projection for CMD_EXECUTOR; "
         f"TRUNCATE nowhere")

    # SS8.6.2 hard isolation.
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            def _priv(role, obj, priv):
                cur.execute(
                    "SELECT has_table_privilege(%s, %s, %s)",
                    (role, obj, priv))
                return bool(cur.fetchone()[0])

            ai_op = matrix.GROUP_OF_KIND["AI_OP"]
            cfa_g = matrix.GROUP_OF_KIND["CMD_FAILURE_AUDITOR"]
            temp_g = matrix.GROUP_OF_KIND["TEMP_ASSET_ASSEMBLER"]
            iso_checks = {
                "ai_op_no_tir": not _priv(
                    ai_op, "cmd_core.trusted_identity_registration",
                    "SELECT"),
                "ai_op_no_ire": not _priv(
                    ai_op, "cmd_core.identity_revocation_event",
                    "SELECT"),
                "ai_op_no_approval": not _priv(
                    ai_op, "cmd_core.owner_approval_ledger", "SELECT"),
                "ai_op_no_decision": not _priv(
                    ai_op, "cmd_core.owner_decision_event_ledger",
                    "SELECT"),
                "ai_op_no_review": not _priv(
                    ai_op, "cmd_core.analyst_review_ledger", "SELECT"),
                "ai_op_no_formal_history": not _priv(
                    ai_op, "cmd_core.formal_history_snapshot",
                    "SELECT"),
                "cfa_no_draft": not _priv(
                    cfa_g, "cmd_core.command_draft_ledger", "SELECT"),
                "cfa_no_group": not _priv(
                    cfa_g, "cmd_core.command_group_ledger", "SELECT"),
                "cfa_no_approval": not _priv(
                    cfa_g, "cmd_core.owner_approval_ledger", "SELECT"),
                "analyst_no_approval_insert": not _priv(
                    matrix.GROUP_OF_KIND["ANALYST_REVIEWER"],
                    "cmd_core.owner_approval_ledger", "INSERT"),
                "builder_no_approval_insert": not _priv(
                    matrix.GROUP_OF_KIND["CMD_DRAFT_BUILDER"],
                    "cmd_core.owner_approval_ledger", "INSERT"),
            }
            cur.execute(
                "SELECT has_schema_privilege(%s, 'cmd_core', "
                "'USAGE')", (temp_g,))
            iso_checks["temp_no_cmd_core_usage"] = not bool(
                cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM "
                "information_schema.role_table_grants "
                "WHERE table_schema = 'cmd_core' AND grantee = %s",
                (temp_g,))
            iso_checks["temp_zero_cmd_core_grants"] = (
                int(cur.fetchone()[0]) == 0)
    finally:
        conn.close()
    step("section_862_hard_isolation",
         all(iso_checks.values()),
         f"SS8.6.2 hard isolation: {iso_checks}")

    # -- ENV rows (SS13.12.3): every writer presents the FORMAL
    # binding digest; each verify function refuses it and zero rows
    # land.  Read forms call the verify functions directly.
    def _env_neg(name, pid, table, row, key_col):
        row = dict(row)
        row["environment_binding_digest"] = formal_env
        _neg(name, pid, table, row, key_col)

    _env_neg("env_01", AI_OP, "proposal_registration",
             _prop_row("env-01", "OP_OPINION", AI_OP),
             "registration_id")
    _env_neg("env_02", SPP, "proposal_registration",
             _prop_row("env-02", "SYSTEM", SPP), "registration_id")
    _env_neg("env_03", MP, "proposal_registration",
             _prop_row("env-03", "MANUAL", MP), "registration_id")
    _draft_env = dict(DRAFT_ROW)
    _draft_env.update(command_id="env-04a",
                      submission_idempotency_key="submit:env-04a",
                      **_triple(CDB, "submitter"))
    _env_neg("env_04a", CDB, "command_draft_ledger", _draft_env,
             "command_id")
    _env_neg("env_04b", CDB, "run_manifest_ledger",
             _mrow("run_manifest_ledger", run_manifest_id="env-04b"),
             "run_manifest_id")
    _rev_env = dict(REVIEW_ROW)
    _rev_env["review_id"] = "env-05"
    _env_neg("env_05", AR, "analyst_review_ledger", _rev_env,
             "review_id")
    _oa_env = dict(OA_ROW)
    _oa_env["approval_id"] = "env-06"
    _env_neg("env_06", OA, "owner_approval_ledger", _oa_env,
             "approval_id")
    _att_env = dict(ATT_ROW)
    _att_env.update(attempt_id="env-07",
                    execution_idempotency_key="idem:env-07")
    _env_neg("env_07", CE, "command_attempt_ledger", _att_env,
             "attempt_id")
    _tir_env = dict(TIR_ROW)
    _tir_env.update(identity_registration_id="env-08",
                    principal_id="env_fake_01",
                    db_role_name="u_cmd_iso_env_fake_01")
    _env_neg("env_08", REGISTRAR, "trusted_identity_registration",
             _tir_env, "identity_registration_id")
    _env_neg("env_11", CFA, "failed_attempt_audit_ledger",
             dict(FAA_ROW_38A, failed_audit_id="env-11",
                  **_faa_triple(CFA)), "failed_audit_id")
    _stop_env = dict(STOP_ROW)
    _stop_env.update(stop_event_id="env-12", **_triple(CSC,
                                                       "controller"))
    _env_neg("env_12", CSC, "stop_registry", _stop_env,
             "stop_event_id")
    _env_neg("env_13", CRA, "run_authorization_registration",
             _mrow("run_authorization_registration",
                   authorization_id="env-13"), "authorization_id")
    _env_neg("env_14", CIA,
             "initialization_authorization_registration",
             _mrow("initialization_authorization_registration",
                   authorization_id="env-14"), "authorization_id")
    _env_neg("env_15b", M12, "post_commit_readback_record",
             _mrow("post_commit_readback_record", readback_id="env-15b",
                   production_result_set_ref="sprs-mx-env15b"),
             "readback_id")
    _env_neg("env_16", RWOP, "observation_snapshot",
             _mrow("observation_snapshot",
                   snapshot_version="v-mx-obs-env16"),
             "snapshot_version")

    car_formal = _verify_role_as(
        dbname, CAR, formal_env, ["CMD_AUDIT_READER"])
    car_iso = _verify_role_as(
        dbname, CAR, env, ["CMD_AUDIT_READER"])
    step("env_09", car_formal is False and car_iso is True,
         f"ENV-09: CMD_AUDIT_READER verify under the FORMAL digest "
         f"is {car_formal} (ISOLATED {car_iso}); zero formal reads "
         f"are possible through the verify gate")
    cvr_formal = _verify_role_as(
        dbname, CVR, formal_env, ["CMD_VERSION_READER"])
    cvr_iso = _verify_role_as(
        dbname, CVR, env, ["CMD_VERSION_READER"])
    step("env_10", cvr_formal is False and cvr_iso is True,
         f"ENV-10: CMD_VERSION_READER verify under the FORMAL "
         f"digest is {cvr_formal} (ISOLATED {cvr_iso})")

    def _domain_read_as(pid, target_env, domain):
        conn = identity.role_connection(dbname, pid)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT "
                    "cmd_sec.verify_current_principal_domain_read"
                    "(%s, %s, %s)",
                    (target_env, domain,
                     ["CMD_EXECUTOR", "CMD_AUDIT_READER"]))
                return bool(cur.fetchone()[0])
        finally:
            conn.close()

    step("env_15a",
         _domain_read_as(M12, formal_env, "LIVE_SCOPE") is False
         and _domain_read_as(M12, env, "LIVE_SCOPE") is True,
         "ENV-15a: M12 domain read under the FORMAL digest is "
         "refused at the environment conjunct before the domain "
         "allocation is consulted; ISOLATED passes")

    def _temp_core(name, sql):
        def _do():
            conn = identity.role_connection(dbname, TEMP)
            try:
                with conn.cursor() as cur:
                    cur.execute(sql)
                    cur.fetchall()
            finally:
                conn.close()
        detail = _expect_sqlstate(_do, name, "42501")
        step(name, True, f"{detail}; TEMP_ASSET_ASSEMBLER has no "
                         f"path into cmd_core")

    _temp_core("env_17a",
               "INSERT INTO cmd_core.queue_theme_registration "
               "(theme_id) VALUES ('env-17a')")
    _temp_core("env_17b",
               "SELECT count(*) FROM cmd_core.command_ledger")

    formal_rows_seen = _count_where_as(
        M12, "formal_history_snapshot",
        "environment_binding_digest = %s", (formal_env,))
    iso_live_seen = _count_where_as(
        M12, "formal_history_snapshot",
        "snapshot_domain = 'LIVE_SCOPE'", ())
    step("env_18",
         formal_rows_seen == 0 and iso_live_seen == 1
         and _domain_read_as(M12, formal_env, "LIVE_SCOPE")
         is False,
         f"ENV-18 (DB-layer form, S3-REG-17): zero formal-"
         f"environment rows are visible to M12 "
         f"({formal_rows_seen}); its ISOLATED LIVE_SCOPE row is "
         f"visible ({iso_live_seen}/1) and the domain-read verify "
         f"refuses the FORMAL digest outright; the ST5/G03 engine "
         f"read gate itself is engine-layer and lands in slice 4 "
         f"(not in merged delivery B)")

    # -- audit chain (batch 4) --------------------------------------
    import hashlib as _hashlib

    def _fixture_hex(label):
        return _hashlib.sha256(
            ("cmd-slice3-fixture:" + label).encode("utf-8")
        ).hexdigest()

    pair_cmd = _admin_count(
        "command_ledger", "WHERE command_id = %s",
        ("cmd-mx-audit-0001",))
    pair_audit = _admin_count(
        "command_audit_ledger", "WHERE command_id = %s",
        ("cmd-mx-audit-0001",))
    step("audit_same_transaction_pair",
         pair_cmd == 1 and pair_audit == 1,
         f"SS8.1: CommandLedger row and its CommandAuditLedger row "
         f"for cmd-mx-audit-0001 landed through one CMD_EXECUTOR "
         f"transaction ({pair_cmd}/{pair_audit}); no commit "
         f"receipt can exist without its audit row")

    neg_pair = mfx.build_audit_pair_rollback_negative()
    step("audit_pair_rollback_negative",
         neg_pair["error_code"] == "42501"
         and neg_pair["residue"] == 0,
         f"CMD-DB04 negative (audit fix M-04): with INSERT on "
         f"command_audit_ledger deterministically revoked from "
         f"role_cmd_executor, the same-transaction command + audit "
         f"write failed closed ({neg_pair['error_code']}) and the "
         f"whole transaction rolled back -- command_ledger residue "
         f"for cmd-mx-audit-neg-0001 is {neg_pair['residue']}/0; "
         f"the grant was restored inside the fixture call")

    def _orphans_as(pid):
        conn = identity.role_connection(dbname, pid)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT cl.command_id FROM "
                    "cmd_core.command_ledger cl "
                    "LEFT JOIN cmd_core.command_audit_ledger ca "
                    "ON ca.command_id = cl.command_id "
                    "WHERE ca.command_id IS NULL "
                    "ORDER BY cl.command_id")
                return [r[0] for r in cur.fetchall()]
        finally:
            conn.close()

    def _guard_blocked():
        conn = _admin(dbname)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT EXISTS (SELECT 1 FROM "
                    "cmd_core.stop_registry s WHERE "
                    "s.environment_binding_digest = %s AND NOT "
                    "EXISTS (SELECT 1 FROM "
                    "cmd_core.stop_release_event r WHERE "
                    "r.stop_event_ref = s.stop_event_id))",
                    (env,))
                return bool(cur.fetchone()[0])
        finally:
            conn.close()

    orphans = _orphans_as(CAR)
    stop_row = {
        "stop_event_id": "stop-mx-0001",
        "environment_binding_digest": env,
        **_triple(CSC, "controller"),
        "stop_scope": "ENVIRONMENT_WRITE_PATH",
        "target_domain": None,
        "stop_reason": "MISSING_COMMAND_AUDIT",
        "failed_audit_ref": None,
        "stopped_at": _now_dt,
        "stop_digest": _fixture_hex("stop:mx:0001"),
    }
    if _admin_count("stop_registry",
                    "WHERE stop_event_id = 'stop-mx-0001'") == 0:
        mfx.insert_row(CSC, "stop_registry", stop_row)
    guard_after_stop = _guard_blocked()
    release_pre = _admin_count(
        "stop_release_event",
        "WHERE stop_event_ref = 'stop-mx-0001'") > 0
    if release_pre:
        # Re-run form (audit fix M-04): the stop was already
        # released by an earlier run, so the guard is open by
        # design; this is an idempotency confirmation of the landed
        # stop + release pair, not first-run blocking evidence.
        audit_missing_ok = (
            orphans == ["cmd-mx-orphan-0001"] and not guard_after_stop)
        audit_missing_detail = (
            "re-run idempotency confirmation: the orphan sweep "
            f"still finds exactly {orphans}; the stop from the "
            "first run is already released, so the admission guard "
            "is open (blocked=False) -- first-run blocking evidence "
            "stands from the initial run")
    else:
        audit_missing_ok = (
            orphans == ["cmd-mx-orphan-0001"] and guard_after_stop)
        audit_missing_detail = (
            "SS8.3: the missing-audit sweep (run as "
            "CMD_AUDIT_READER through its read grants) finds "
            f"exactly the orphan command {orphans}; "
            "CMD_STOP_CONTROLLER registered the "
            "ENVIRONMENT_WRITE_PATH stop and the admission guard "
            "predicate (SS4.5 step 5 / SS3.9.3, S3-REG-16) blocks "
            "while the stop is unreleased: blocked=True, no "
            "release present yet")
    step("audit_missing_detected_stop_guard",
         audit_missing_ok, audit_missing_detail)

    release_row = {
        "release_event_id": "srel-mx-0001",
        "environment_binding_digest": env,
        "stop_event_ref": "stop-mx-0001",
        **_triple(CSC, "controller"),
        "release_reason_ref": "reason:mx:orphan-reconciled",
        "released_at": _now_dt,
        "release_digest": _fixture_hex("srel:mx:0001"),
    }
    if _admin_count("stop_release_event",
                    "WHERE release_event_id = 'srel-mx-0001'") == 0:
        mfx.insert_row(CSC, "stop_release_event", release_row)
    guard_after_release = _guard_blocked()

    def _second_release():
        row = dict(release_row)
        row["release_event_id"] = "srel-mx-0002"
        mfx.insert_row(CSC, "stop_release_event", row)

    dup_detail = _expect_sqlstate(
        _second_release, "second stop release", "23505")
    step("audit_stop_release_clears_guard",
         not guard_after_release,
         f"SS8.3/SS8.4: the StopReleaseEvent cleared the guard "
         f"({guard_after_release}); a second release for the same "
         f"stop is refused ({dup_detail})")

    def _stop_bad(name, scope, domain):
        row = dict(stop_row)
        row.update(stop_event_id=name, stop_scope=scope,
                   target_domain=domain)
        return _expect_sqlstate(
            lambda: mfx.insert_row(CSC, "stop_registry", row),
            name, "23514")

    bad1 = _stop_bad("perm-stop-bad-1", "DOMAIN_WRITE_PATH", None)
    bad2 = _stop_bad("perm-stop-bad-2", "ENVIRONMENT_WRITE_PATH",
                     "LIVE_SCOPE")
    step("audit_stop_scope_shape",
         _admin_count("stop_registry",
                      "WHERE stop_event_id LIKE 'perm-stop-bad-%%'")
         == 0,
         f"SS8.4 target-domain discipline is a DDL CHECK: "
         f"DOMAIN_WRITE_PATH without a domain refused ({bad1}); "
         f"ENVIRONMENT_WRITE_PATH carrying a domain refused "
         f"({bad2}); zero rows landed")

    faa_adm = {
        "failed_audit_id": "faa-mx-adm-0001",
        "attempt_id": None,
        "command_id": None,
        "attempt_kind": "NONE",
        "failure_class": "ADMISSION_REJECTION",
        "failure_code": "CALLER_NOT_AUTHORIZED",
        "failure_outcome": "BLOCKED",
        "failure_detail_ref": "detail:mx:admission",
        "request_ref": "req:mx:admission-0001",
        "production_manifest_ref": None,
        "rollback_confirmed": True,
        **_faa_triple(AI_OP),
        "environment_binding_digest": env,
        "observed_at": _now_dt,
        "audit_digest": _fixture_hex("faa:mx:adm"),
    }
    if _admin_count("failed_attempt_audit_ledger",
                    "WHERE failed_audit_id = 'faa-mx-adm-0001'") == 0:
        mfx.insert_row(CFA, "failed_attempt_audit_ledger", faa_adm)
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT DISTINCT failure_class FROM "
                "cmd_core.failed_attempt_audit_ledger")
            faa_classes = {r[0] for r in cur.fetchall()}
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.failed_attempt_audit_ledger WHERE "
                "failure_code IN ('OWNER_NOT_APPROVED', "
                "'WITHDRAWN')")
            owner_dressed = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.owner_decision_event_ledger WHERE "
                "decision_kind = 'WITHDRAW_BEFORE_EXECUTION' "
                "AND command_id = 'cmd-mx-wd-0001'")
            wd_in_ode = int(cur.fetchone()[0])
    finally:
        conn.close()
    step("audit_failure_entries_separated",
         faa_classes == {"ADMISSION_REJECTION", "EXECUTION_FAILURE"}
         and owner_dressed == 0 and wd_in_ode == 1,
         f"SS8.2 entry separation: the auditor's independent "
         f"transaction landed an ADMISSION_REJECTION row "
         f"(classes now {sorted(faa_classes)}); owner outcomes "
         f"never enter the failure ledger dressed as failures "
         f"({owner_dressed}); the withdrawal lives in "
         f"OwnerDecisionEventLedger ({wd_in_ode}/1)")

    # SS8.2 unauthenticated admission rejection (audit fix M-03):
    # an ADMISSION_REJECTION for a caller that never authenticated
    # lands with all three principal columns NULL -- no principal is
    # forged -- under the all-or-none CHECK.
    faa_unauth = {
        "failed_audit_id": "faa-mx-unauth-0001",
        "attempt_id": None,
        "command_id": None,
        "attempt_kind": "NONE",
        "failure_class": "ADMISSION_REJECTION",
        "failure_code": "CALLER_UNAUTHENTICATED",
        "failure_outcome": "BLOCKED",
        "failure_detail_ref": "detail:mx:unauthenticated",
        "request_ref": "req:mx:unauthenticated-0001",
        "production_manifest_ref": None,
        "rollback_confirmed": True,
        "principal_id": None,
        "principal_kind": None,
        "principal_verified_identity_ref": None,
        "environment_binding_digest": env,
        "observed_at": _now_dt,
        "audit_digest": _fixture_hex("faa:mx:unauth"),
    }
    if _admin_count("failed_attempt_audit_ledger",
                    "WHERE failed_audit_id = 'faa-mx-unauth-0001'") == 0:
        mfx.insert_row(CFA, "failed_attempt_audit_ledger", faa_unauth)
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT principal_id, principal_kind, "
                "principal_verified_identity_ref FROM "
                "cmd_core.failed_attempt_audit_ledger WHERE "
                "failed_audit_id = 'faa-mx-unauth-0001'")
            unauth_row = cur.fetchone()
    finally:
        conn.close()
    step("faa_unauthenticated_admission_lands",
         unauth_row is not None
         and all(v is None for v in unauth_row),
         f"SS8.2 (audit fix M-03): the unauthenticated "
         f"ADMISSION_REJECTION row faa-mx-unauth-0001 landed "
         f"through the failure auditor's own session with "
         f"principal_id / principal_kind / "
         f"principal_verified_identity_ref all NULL "
         f"({unauth_row}); no principal was forged")

    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.failed_attempt_audit_ledger WHERE "
                "failure_class NOT IN ('ADMISSION_REJECTION', "
                "'EXECUTION_FAILURE') OR failure_outcome NOT IN "
                "('BLOCKED', 'FAILED')")
            bad_semantics = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.command_attempt_result_event_ledger "
                "WHERE result_status NOT IN ('SUCCEEDED', "
                "'BLOCKED', 'FAILED', 'COMMIT_UNKNOWN')")
            bad_care = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM "
                "cmd_core.failed_attempt_audit_ledger WHERE "
                "failure_code = 'NOT_EVALUABLE' OR "
                "failure_outcome = 'NOT_EVALUABLE'")
            not_eval = int(cur.fetchone()[0])
    finally:
        conn.close()
    step("audit_failure_semantics_closed_set",
         bad_semantics == 0 and bad_care == 0 and not_eval == 0,
         f"SS8.5: every failure-audit row sits inside the closed "
         f"failure_class/failure_outcome sets (violations "
         f"{bad_semantics}); every attempt-result row sits "
         f"inside the closed result_status set (violations "
         f"{bad_care}); NOT_EVALUABLE appears nowhere as a "
         f"failure disposition ({not_eval}) - it stays a "
         f"read-only judgment value")

    def _faa_fractal(fid, attempt_id, command_id, code, request_ref):
        fields = {
            "attempt_id": attempt_id,
            "attempt_kind": "COMMAND_ATTEMPT",
            "command_id": command_id,
            "environment_binding": env,
            "failed_audit_id": fid,
            "failure_class": "EXECUTION_FAILURE",
            "failure_code": code,
            "failure_detail_ref": f"fixture:fractal:{fid}",
            "failure_outcome": "BLOCKED",
            "observed_at": _now_dt,
            "principal_id": CFA,
            "principal_kind": "CMD_FAILURE_AUDITOR",
            "principal_verified_identity_ref":
                identity.registration_id_for(CFA),
            "production_manifest_ref": None,
            "request_ref": request_ref,
            "rollback_confirmed": True,
        }
        row = {
            "failed_audit_id": fid,
            "attempt_id": attempt_id,
            "command_id": command_id,
            "attempt_kind": "COMMAND_ATTEMPT",
            "failure_class": "EXECUTION_FAILURE",
            "failure_code": code,
            "failure_outcome": "BLOCKED",
            "failure_detail_ref": f"fixture:fractal:{fid}",
            "request_ref": request_ref,
            "production_manifest_ref": None,
            "rollback_confirmed": True,
            **_faa_triple(CFA),
            "environment_binding_digest": env,
            "observed_at": _now_dt,
            "audit_digest": digest_of("FailedAttemptAuditRecord",
                                      fields),
        }
        if _admin_count(
                "failed_attempt_audit_ledger",
                "WHERE failed_audit_id = %s", (fid,)) == 0:
            mfx.insert_row(CFA, "failed_attempt_audit_ledger", row)

    def _care_terminal(eid, attempt_id, command_id, idem, faa_ref,
                       termination):
        row = _care_row(eid, attempt_id, command_id, idem, CFA,
                        "BLOCKED", termination, faa_ref, None)
        row["result_digest"] = _fixture_hex(f"care:{eid}")
        if _admin_count(
                "command_attempt_result_event_ledger",
                "WHERE attempt_result_event_id = %s", (eid,)) == 0:
            mfx.insert_row(
                CFA, "command_attempt_result_event_ledger", row)

    def _attempt_idem(attempt_id):
        conn = _admin(dbname)
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT execution_idempotency_key FROM "
                    "cmd_core.command_attempt_ledger "
                    "WHERE attempt_id = %s", (attempt_id,))
                return cur.fetchone()[0]
        finally:
            conn.close()

    _faa_fractal("faa-mx-rev-0001", "att-mx-rev-0001",
                 "cmd-mx-rev-0001", "IDENTITY_REVOKED_IN_LOCK",
                 "req:mx:rev-0001")
    _care_terminal("care-mx-rev-0001", "att-mx-rev-0001",
                   "cmd-mx-rev-0001", _attempt_idem("att-mx-rev-0001"),
                   "faa-mx-rev-0001", "DETERMINISTIC_REJECTION")
    rev_rows = (
        _admin_count("failed_attempt_audit_ledger",
                     "WHERE failed_audit_id = 'faa-mx-rev-0001'"),
        _admin_count("command_attempt_result_event_ledger",
                     "WHERE attempt_result_event_id = "
                     "'care-mx-rev-0001'"),
        _admin_count("identity_revocation_event"))
    step("audit_exception_revoked_in_lock",
         rev_rows == (1, 1, rev_rows[2]) and rev_rows[2] >= 1,
         f"SS8.2 controlled exception 1 (DB-layer form, "
         f"S3-REG-19): the attempt whose executor identity was "
         f"revoked inside the lock (revocation events present: "
         f"{rev_rows[2]}) closes with the auditor-measured "
         f"principal triple on both rows - failure audit "
         f"{rev_rows[0]}/1 (IDENTITY_REVOKED_IN_LOCK) and the "
         f"BLOCKED / DETERMINISTIC_REJECTION terminal "
         f"{rev_rows[1]}/1 written by CMD_FAILURE_AUDITOR alone")

    _faa_fractal("faa-mx-wd-0001", "att-mx-wd-0001",
                 "cmd-mx-wd-0001",
                 "WITHDRAWN_BEFORE_COMMIT_RECONCILED",
                 "req:mx:wd-0001")
    _care_terminal("care-mx-wd-0001", "att-mx-wd-0001",
                   "cmd-mx-wd-0001", _attempt_idem("att-mx-wd-0001"),
                   "faa-mx-wd-0001", "WITHDRAWN_BEFORE_COMMIT")
    cbt_total = _admin_count(
        "queue_version_event_ledger",
        "WHERE event_kind = 'COMMAND_BLOCKED_TERMINAL'")
    wd_rows = (
        _admin_count("failed_attempt_audit_ledger",
                     "WHERE failed_audit_id = 'faa-mx-wd-0001'"),
        _admin_count("command_attempt_result_event_ledger",
                     "WHERE attempt_result_event_id = "
                     "'care-mx-wd-0001'"))
    step("audit_exception_withdrawn_reconciled",
         wd_rows == (1, 1) and cbt_total == 1,
         f"SS8.2 controlled exception 2: the withdrawn-before-"
         f"commit attempt reconciles through the auditor "
         f"({wd_rows[0]}/1 failure audit "
         f"WITHDRAWN_BEFORE_COMMIT_RECONCILED, {wd_rows[1]}/1 "
         f"BLOCKED / WITHDRAWN_BEFORE_COMMIT terminal) and no "
         f"COMMAND_BLOCKED_TERMINAL queue event is written for "
         f"it (chain total stays {cbt_total}/1 from the batch-2 "
         f"command-blocked chain)")

    _none_fields = {
        "attempt_id": None,
        "attempt_kind": "NONE",
        "command_id": "cmd-mx-noatt-0001",
        "environment_binding": env,
        "failed_audit_id": "faa-mx-none-0001",
        "failure_class": "EXECUTION_FAILURE",
        "failure_code": "GROUP_PARTIAL_RECONCILE_NO_ATTEMPT",
        "failure_detail_ref": "fixture:fractal:faa-mx-none-0001",
        "failure_outcome": "BLOCKED",
        "observed_at": _now_dt,
        "principal_id": CFA,
        "principal_kind": "CMD_FAILURE_AUDITOR",
        "principal_verified_identity_ref":
            identity.registration_id_for(CFA),
        "production_manifest_ref": None,
        "request_ref": "req:mx:noatt-0001",
        "rollback_confirmed": True,
    }
    _none_row = {
        "failed_audit_id": "faa-mx-none-0001",
        "attempt_id": None,
        "command_id": "cmd-mx-noatt-0001",
        "attempt_kind": "NONE",
        "failure_class": "EXECUTION_FAILURE",
        "failure_code": "GROUP_PARTIAL_RECONCILE_NO_ATTEMPT",
        "failure_outcome": "BLOCKED",
        "failure_detail_ref": "fixture:fractal:faa-mx-none-0001",
        "request_ref": "req:mx:noatt-0001",
        "production_manifest_ref": None,
        "rollback_confirmed": True,
        **_faa_triple(CFA),
        "environment_binding_digest": env,
        "observed_at": _now_dt,
        "audit_digest": digest_of("FailedAttemptAuditRecord",
                                  _none_fields),
    }
    if _admin_count("failed_attempt_audit_ledger",
                    "WHERE failed_audit_id = 'faa-mx-none-0001'") == 0:
        mfx.insert_row(CFA, "failed_attempt_audit_ledger", _none_row)

    def _none_dup():
        row = dict(_none_row)
        row["failed_audit_id"] = "faa-mx-none-0002"
        mfx.insert_row(CFA, "failed_attempt_audit_ledger", row)

    none_dup_detail = _expect_sqlstate(
        _none_dup, "duplicate no-attempt fractal", "23505")
    none_landed = _admin_count(
        "failed_attempt_audit_ledger",
        "WHERE command_id = 'cmd-mx-noatt-0001'")
    step("audit_exception_no_attempt_fractal",
         none_landed == 1,
         f"SS8.2 controlled exception 3 plus the SS8.2 no-attempt "
         f"binding: the NONE fractal (attempt_id NULL, group "
         f"member command with provably no attempt) landed "
         f"exactly once ({none_landed}/1); the same "
         f"(environment, command, failure_code, request_ref) "
         f"four-tuple is refused on the partial unique index "
         f"uq_faa_no_attempt_fractal ({none_dup_detail}, "
         f"S3-REG-15)")

    # -- merged delivery B (batches 5+6): SS4.4.2 item 6
    # spre_insert_policy live branches, the G14 behaviour leg
    # (CMD-R11 / R12a / R12b), the CMD-A10 database-layer
    # negative, and the A13 full-chain assembly.  Every row is
    # written through its design writer's own login session;
    # negatives pin SQLSTATE 42501 and assert zero landing.
    def _admin_value(sql, params=()):
        conn = _admin(dbname)
        try:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
                return row[0] if row else None
        finally:
            conn.close()

    # spre_insert_policy is deployed, with its three branches.
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT with_check FROM pg_policies "
                "WHERE schemaname = 'cmd_core' "
                "AND tablename = "
                "'snapshot_production_result_event_ledger' "
                "AND policyname = 'spre_insert_policy'")
            spre_policy_rows = cur.fetchall()
            cur.execute(
                "SELECT count(*) FROM pg_policies "
                "WHERE schemaname = 'cmd_core' "
                "AND tablename = "
                "'snapshot_production_result_event_ledger'")
            spre_policy_total = int(cur.fetchone()[0])
    finally:
        conn.close()
    spre_check = spre_policy_rows[0][0] if spre_policy_rows else ""
    step("spre_insert_policy_deployed",
         len(spre_policy_rows) == 1 and spre_policy_total == 2
         and "CMD_EXECUTOR" in spre_check
         and "RW_OBSERVATION_PRODUCER" in spre_check
         and "CMD_FAILURE_AUDITOR" in spre_check
         and "COMMIT_UNKNOWN" in spre_check
         and "PRODUCTION_ATTEMPT" in spre_check,
         f"SS4.4.2 item 6 spre_insert_policy deployed verbatim "
         f"next to the TPL-SEL-SELF-OR-ROLE select policy "
         f"({spre_policy_total}/2 policies on the spre table); "
         f"the WITH CHECK carries the executor and RW-producer "
         f"branches (SUCCEEDED / COMMIT_UNKNOWN) and the "
         f"failure-auditor branch over spa + faa "
         f"(PRODUCTION_ATTEMPT)")

    # Production attempts the spre branches bind (writer sessions).
    _M1 = matrix._fixture_digest("b:spa-ce-0001")
    _M2 = matrix._fixture_digest("b:spa-ce-0002")

    def _spa_b_sql(aid, manifest):
        pid, kind, ref = (CE, matrix.KIND_OF_PID[CE],
                          identity.registration_id_for(CE))
        return (
            "INSERT INTO cmd_core."
            "snapshot_production_attempt_ledger ("
            "production_attempt_id, manifest_ref, manifest_digest, "
            "production_kind, "
            "snapshot_domain, snapshot_version, "
            "environment_binding_digest, actor_principal_id, "
            "actor_principal_kind, actor_verified_identity_ref, "
            "attempted_at, production_digest) VALUES (%s, "
            "%s, %s, 'DERIVATION', "
            "'REGISTRY_LIVE_IDENTITY', 'iso-v1', %s, %s, %s, %s, "
            "now(), %s)",
            (aid, f"run-manifest:{aid}", manifest, env, pid, kind,
             ref, _Z))

    for _aid, _manifest in (("spa-b-ce-0001", _M1),
                            ("spa-b-ce-0002", _M2)):
        _sql, _params = _spa_b_sql(_aid, _manifest)
        fx._insert_if_absent(
            CE, "snapshot_production_attempt_ledger",
            "production_attempt_id", _aid, _sql, _params)

    def _spre_b_row(eid, attempt_id, kind, manifest, status,
                    result_set_ref, failure_ref, actor_pid,
                    recorded_pid):
        return {
            "production_result_event_id": eid,
            "environment_binding_digest": env,
            "production_attempt_id": attempt_id,
            "production_kind": kind,
            "manifest_digest": manifest,
            "result_status": status,
            "result_set_ref": result_set_ref,
            "failure_audit_ref": failure_ref,
            **_triple(actor_pid, "actor"),
            **_triple(recorded_pid, "recorded_by"),
            "finished_at": _now_dt,
            "result_digest": _Z,
        }

    # The RW attempt's own manifest digest, written by the fixture
    # itself at insert time (SS6.8.1; audit fix B-01 -- no readback
    # of a backfilled value).
    rw_manifest = domain._fixture_digest("spa-manifest:spa-iso-rw-0001")
    mfx._put(CE, "snapshot_production_result_event_ledger",
             "production_result_event_id",
             _spre_b_row("spre-b-0001", "spa-b-ce-0001",
                         "DERIVATION", _M1, "SUCCEEDED",
                         "sprs-b-0001", None, CE, CE))
    mfx._put(CE, "snapshot_production_result_event_ledger",
             "production_result_event_id",
             _spre_b_row("spre-b-0003", "spa-b-ce-0001",
                         "DERIVATION", _M1, "COMMIT_UNKNOWN",
                         None, None, CE, CE))
    mfx._put(RWOP, "snapshot_production_result_event_ledger",
             "production_result_event_id",
             _spre_b_row("spre-b-0002", "spa-iso-rw-0001",
                         "RW_OBSERVATION", rw_manifest,
                         "SUCCEEDED", "sprs-b-0002", None,
                         RWOP, RWOP))
    spre_producer_landed = _admin_count(
        "snapshot_production_result_event_ledger",
        "WHERE production_result_event_id IN "
        "('spre-b-0001', 'spre-b-0002', 'spre-b-0003')")
    step("spre_producer_branches_land",
         spre_producer_landed == 3,
         f"spre producer branches live: CMD_EXECUTOR SUCCEEDED "
         f"and COMMIT_UNKNOWN over its DERIVATION attempt and "
         f"RW_OBSERVATION_PRODUCER SUCCEEDED over its "
         f"RW_OBSERVATION attempt landed through their own "
         f"sessions ({spre_producer_landed}/3)")

    # The auditor branch: a PRODUCTION_ATTEMPT failure audit by
    # CMD_FAILURE_AUDITOR, then its BLOCKED result event binding
    # the executor's attempt (actor = executor, recorded_by =
    # auditor).
    mfx._put(CFA, "failed_attempt_audit_ledger", "failed_audit_id", {
        "failed_audit_id": "faa-b-0001",
        "attempt_id": "spa-b-ce-0002",
        "command_id": "cmd-iso-0001",
        "attempt_kind": "PRODUCTION_ATTEMPT",
        "failure_class": "EXECUTION_FAILURE",
        "failure_code": "PRODUCTION_RESULT_REJECTED",
        "failure_outcome": "BLOCKED",
        "failure_detail_ref": "detail:b:spre-auditor",
        "request_ref": "req:b:spre-auditor",
        "production_manifest_ref": None,
        "rollback_confirmed": True,
        **_faa_triple(CFA),
        "environment_binding_digest": env,
        "observed_at": _now_dt,
        "audit_digest": _Z,
    })
    mfx._put(CFA, "snapshot_production_result_event_ledger",
             "production_result_event_id",
             _spre_b_row("spre-b-0004", "spa-b-ce-0002",
                         "DERIVATION", _M2, "BLOCKED",
                         None, "faa-b-0001", CE, CFA))
    spre_auditor_landed = _admin_count(
        "snapshot_production_result_event_ledger",
        "WHERE production_result_event_id = 'spre-b-0004'")
    step("spre_auditor_branch_lands",
         spre_auditor_landed == 1,
         f"spre auditor branch live: CMD_FAILURE_AUDITOR landed "
         f"the BLOCKED result event for the executor's "
         f"DERIVATION attempt, bound to its PRODUCTION_ATTEMPT "
         f"failure audit faa-b-0001 (rollback confirmed, "
         f"manifest and actor triples matching the attempt)")

    def _spre_neg(eid, writer, row):
        detail = _expect_sqlstate(
            lambda: mfx.insert_row(
                writer,
                "snapshot_production_result_event_ledger", row),
            eid, "42501")
        landed = _admin_count(
            "snapshot_production_result_event_ledger",
            "WHERE production_result_event_id = %s", (eid,))
        return detail, landed

    spre_neg_results = [
        _spre_neg("spre-b-neg-1", CE, _spre_b_row(
            "spre-b-neg-1", "spa-b-ce-0002", "DERIVATION", _M2,
            "BLOCKED", None, "faa-b-0001", CE, CE)),
        _spre_neg("spre-b-neg-2", CFA, _spre_b_row(
            "spre-b-neg-2", "spa-b-ce-0001", "DERIVATION", _M1,
            "SUCCEEDED", "sprs-b-neg-2", None, CFA, CFA)),
        _spre_neg("spre-b-neg-3", RWOP, _spre_b_row(
            "spre-b-neg-3", "spa-b-ce-0001", "DERIVATION", _M1,
            "SUCCEEDED", "sprs-b-neg-3", None, RWOP, RWOP)),
        _spre_neg("spre-b-neg-4", CE, _spre_b_row(
            "spre-b-neg-4", "spa-b-ce-0001", "DERIVATION", _M1,
            "SUCCEEDED", "sprs-b-neg-4", "faa-b-0001", CE, CE)),
        _spre_neg("spre-b-neg-5", CFA, _spre_b_row(
            "spre-b-neg-5", "spa-b-ce-0001", "DERIVATION", _M1,
            "BLOCKED", None, "faa-b-0001", CE, CFA)),
    ]
    step("spre_negative_branches_blocked",
         all(landed == 0 for _, landed in spre_neg_results),
         f"spre negative branches all refused at 42501 with "
         f"zero landing: executor writing BLOCKED "
         f"({spre_neg_results[0][0]}); auditor writing "
         f"SUCCEEDED ({spre_neg_results[1][0]}); RW producer "
         f"writing a DERIVATION result "
         f"({spre_neg_results[2][0]}); SUCCEEDED carrying a "
         f"failure-audit ref ({spre_neg_results[3][0]}); "
         f"auditor BLOCKED bound to another attempt's failure "
         f"audit ({spre_neg_results[4][0]})")

    # G14 behaviour leg (SS8.1.1 / SS9.11 G14): the consumer
    # reader's own session writes the read-gate audit rows.
    def _aar_b_row(aid, verified, declared, decision, deny, run):
        return {
            "audit_id": aid,
            "environment_binding_digest": env,
            "occurred_at": _now_dt,
            "run_id": run,
            "correlation_id": f"corr-{run}",
            "verified_caller_principal_id": verified,
            "declared_caller_id": declared,
            "declared_producer_module": None,
            "execution_mode": "READ_ONLY",
            "operation_channel": "M12_READ_GATE",
            "target_asset_key": "LIVE_SCOPE/v-mx-live-0001",
            "auth_decision": decision,
            "deny_reason_code": deny,
        }

    mfx._put(M12, "audit_access_record", "audit_id",
             _aar_b_row("aar-b-0001", M12, M12, "ALLOWED", None,
                        "run-b-0001"))
    mfx._put(M12, "audit_access_record", "audit_id",
             _aar_b_row("aar-b-0002", None, "unregistered-caller-b",
                        "DENIED", "CALLER_NOT_REGISTERED",
                        "run-b-0002"))
    aar_landed = _admin_count(
        "audit_access_record",
        "WHERE audit_id IN ('aar-b-0001', 'aar-b-0002')")
    aar_seen_by_auditor = _count_where_as(
        CAR, "audit_access_record", "audit_id LIKE %s",
        ("aar-b-%",))
    step("g14_r11_allowed_denied_land",
         aar_landed == 2 and aar_seen_by_auditor >= 2,
         f"CMD-R11 / G14 live: M12_CONSUMER_READER wrote the "
         f"ALLOWED audit row for its own verified session and "
         f"the DENIED row for an unauthenticated caller "
         f"(verified caller NULL, declared caller kept "
         f"verbatim) through audit_access_record_insert_policy "
         f"({aar_landed}/2 landed); CMD_AUDIT_READER reads "
         f"them back ({aar_seen_by_auditor} visible)")

    r12b_detail = _expect_sqlstate(
        lambda: mfx.insert_row(
            CE, "audit_access_record",
            _aar_b_row("aar-b-neg-1", CE, CE, "ALLOWED", None,
                       "run-b-neg-1")),
        "CMD_EXECUTOR direct AuditAccessRecord write", "42501")
    r12b_landed = _admin_count(
        "audit_access_record", "WHERE audit_id = %s",
        ("aar-b-neg-1",))
    step("g14_r12b_executor_direct_write_blocked",
         r12b_landed == 0,
         f"CMD-R12b live: a non-consumer principal "
         f"(CMD_EXECUTOR) writing AuditAccessRecord directly "
         f"is refused by the SS8.6 privilege matrix "
         f"({r12b_detail}); zero rows landed -- bypass writes "
         f"are refused by the database and, per the SS8.1.1 "
         f"scope note, do not enter this table")

    # CMD-R12a: the design's own deterministic fixture -- the
    # consumer group's INSERT privilege on audit_access_record
    # is revoked, the G14 write then fails with a real
    # insufficient_privilege, and the read is fail-closed (no
    # audit row, no success).  The grant is restored inside
    # the step and the restore is proven by a landing write.
    m12_group = matrix.GROUP_OF_KIND["M12_CONSUMER_READER"]
    r12a_before = _admin_count(
        "audit_access_record", "WHERE audit_id = %s",
        ("aar-b-0003",))
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"REVOKE INSERT ON cmd_core.audit_access_record "
                f"FROM {m12_group}")
        conn.commit()
        try:
            r12a_detail = _expect_sqlstate(
                lambda: mfx.insert_row(
                    M12, "audit_access_record",
                    _aar_b_row("aar-b-0003", M12, M12, "ALLOWED",
                               None, "run-b-0003")),
                "G14 write with INSERT revoked", "42501")
        finally:
            with conn.cursor() as cur:
                cur.execute(
                    f"GRANT INSERT ON cmd_core.audit_access_record "
                    f"TO {m12_group}")
            conn.commit()
    finally:
        conn.close()
    r12a_during = _admin_count(
        "audit_access_record", "WHERE audit_id = %s",
        ("aar-b-0003",))
    mfx._put(M12, "audit_access_record", "audit_id",
             _aar_b_row("aar-b-0003", M12, M12, "ALLOWED", None,
                        "run-b-0003"))
    r12a_after = _admin_count(
        "audit_access_record", "WHERE audit_id = %s",
        ("aar-b-0003",))
    step("g14_r12a_revoke_insert_fail_closed",
         r12a_during == r12a_before and r12a_after == 1,
         f"CMD-R12a live: with INSERT on audit_access_record "
         f"revoked from the consumer group (the SS13 "
         f"deterministic fixture), the G14 write fails with a "
         f"real database refusal ({r12a_detail}) and the "
         f"revoked attempt lands nothing (row count unchanged "
         f"at {r12a_during}) -- the read is fail-closed, never "
         f"returned unaudited; the grant is restored inside "
         f"the step and the same write then lands "
         f"({r12a_after}/1)")

    # CMD-A10, database layer: the version reader holds no
    # domain allocation, so its version-list query over a
    # populated registry returns zero rows (BLOCKED shape).
    # The state-machine / controlled-entry body of CMD-A10
    # belongs to slice 4 (registered as S3-REG-23); the DB
    # mechanism coincides with PERM-32b, the acceptance row is
    # assembled here on its own evidence.
    a10_admin = _admin_count(
        "snapshot_version_registry",
        "WHERE snapshot_domain = %s", ("LIVE_SCOPE",))
    a10_reader = _count_where_as(
        CVR, "snapshot_version_registry",
        "snapshot_domain = %s", ("LIVE_SCOPE",))
    step("cmd_a10_version_reader_blocked",
         a10_admin >= 1 and a10_reader == 0,
         f"CMD-A10 database-layer negative: "
         f"CMD_VERSION_READER, holding no allocation for the "
         f"target domain, queries the version registry and "
         f"sees {a10_reader}/{a10_admin} LIVE_SCOPE rows "
         f"(TPL-SEL-DOMAIN via verify function (C)); the "
         f"state-machine body of the row stays with slice 4 "
         f"(S3-REG-23)")

    # A13 assembly: every isolated principal logs in as itself
    # and verifies against its own registration.
    login_failures = []
    for _kind, _group, _pid in identity.PRINCIPALS:
        conn = identity.role_connection(dbname, _pid)
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT session_user")
                _session_user = cur.fetchone()[0]
        finally:
            conn.close()
        if _session_user != identity.login_role_for(_pid):
            login_failures.append(
                f"{_pid}: session_user {_session_user}")
        if not _verify_role_as(dbname, _pid, env, [_kind]):
            login_failures.append(f"{_pid}: role verify false")
    step("a13_full_chain_login_verify",
         not login_failures
         and len(identity.PRINCIPALS) == 17,
         f"A13 assembly: all {len(identity.PRINCIPALS)} "
         f"isolated principals connect through their own "
         f"login roles (session_user = u_cmd_iso_<principal>) "
         f"and verify against their own registrations via "
         f"function (B); failures: {login_failures}")

    def _set_role(pid, target_group):
        conn = identity.role_connection(dbname, pid)
        try:
            with conn.cursor() as cur:
                cur.execute(f"SET ROLE {target_group}")
            conn.commit()
        finally:
            conn.close()

    sr_detail_1 = _expect_sqlstate(
        lambda: _set_role(CE, "role_cmd_failure_auditor"),
        "executor SET ROLE auditor group", "42501")
    sr_detail_2 = _expect_sqlstate(
        lambda: _set_role(CDB, "role_cmd_executor"),
        "draft builder SET ROLE executor group", "42501")
    imp_detail = _expect_sqlstate(
        lambda: mfx.insert_row(
            M12, "audit_access_record",
            _aar_b_row("aar-b-neg-2", CE, CE, "ALLOWED", None,
                       "run-b-neg-2")),
        "consumer session naming the executor as its verified "
        "caller", "42501")
    imp_landed = _admin_count(
        "audit_access_record", "WHERE audit_id = %s",
        ("aar-b-neg-2",))
    step("a13_set_role_impersonation_blocked",
         imp_landed == 0,
         f"A13 assembly negatives: SET ROLE into a foreign "
         f"group is refused for the executor ({sr_detail_1}) "
         f"and for the draft builder ({sr_detail_2}); a "
         f"consumer session naming another principal as its "
         f"verified caller is refused by the G14 insert "
         f"policy, whose verified-caller binding is derived "
         f"from session_user ({imp_detail}); zero rows "
         f"landed.  Proposal-side impersonation is covered "
         f"by DB26b above")

    # SS8.6 physical immutability (audit fix M-01): every cmd_core
    # table except active_pool_segment_projection and the cmd_iso
    # fixture table carries the shared BEFORE UPDATE OR DELETE OR
    # TRUNCATE trigger; owner-side UPDATE / DELETE / TRUNCATE
    # attempts are refused by the trigger itself (42501).
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT count(DISTINCT event_object_table) FROM "
                "information_schema.triggers WHERE "
                "trigger_schema = 'cmd_core' AND trigger_name LIKE "
                "'%\\_immutable\\_guard' ESCAPE '\\'")
            trigger_tables = int(cur.fetchone()[0])
            cur.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname "
                "IN ('cmd_core', 'cmd_iso')")
            total_tables = int(cur.fetchone()[0])
    finally:
        conn.close()

    def _immutable_attempt(sql):
        conn = _admin(dbname)
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
            conn.commit()
        finally:
            conn.close()

    imm_upd = _expect_sqlstate(
        lambda: _immutable_attempt(
            "UPDATE cmd_core.trusted_identity_registration "
            "SET credential_binding_ref = 'tamper' WHERE "
            "principal_id = 'ai_op_01'"),
        "owner-side UPDATE tir", "42501")
    imm_del = _expect_sqlstate(
        lambda: _immutable_attempt(
            "DELETE FROM cmd_core.command_audit_ledger WHERE "
            "audit_id = 'ca-mx-0001'"),
        "owner-side DELETE command_audit_ledger", "42501")
    imm_trc = _expect_sqlstate(
        lambda: _immutable_attempt(
            "TRUNCATE cmd_core.stop_registry"),
        "owner-side TRUNCATE stop_registry", "42501")
    step("immutable_triggers_deployed",
         trigger_tables == total_tables - 2,
         f"SS8.6 / SS8.1.1 (audit fix M-01): physical immutability "
         f"triggers cover {trigger_tables}/{total_tables - 2} "
         f"immutable tables (all cmd_core tables except "
         f"active_pool_segment_projection, plus exclusion of the "
         f"cmd_iso fixture table); admin-connection UPDATE "
         f"({imm_upd}), DELETE ({imm_del}) and TRUNCATE "
         f"({imm_trc}) are all refused by the trigger with 42501")

    # The function owner reads exactly the design's 14 tables.
    conn = _admin(dbname)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name FROM (VALUES "
                "('trusted_identity_registration'), "
                "('identity_revocation_event'), "
                "('proposal_registration'), "
                "('manual_proposal_ledger'), "
                "('queue_version_registration'), "
                "('queue_version_event_ledger'), "
                "('command_group_ledger'), ('command_draft_ledger'), "
                "('command_attempt_ledger'), "
                "('command_attempt_result_event_ledger'), "
                "('failed_attempt_audit_ledger'), "
                "('owner_approval_ledger'), "
                "('analyst_review_ledger'), "
                "('owner_decision_event_ledger')) "
                "AS v(table_name) WHERE has_table_privilege("
                "'cmd_rls_func_owner', 'cmd_core.' || table_name, "
                "'SELECT')")
            owner_tables = sorted(r[0] for r in cur.fetchall())
            cur.execute(
                "SELECT table_name FROM "
                "information_schema.role_table_grants WHERE "
                "grantee = 'cmd_rls_func_owner' AND privilege_type "
                "= 'SELECT' AND table_schema = 'cmd_core'")
            owner_grants_all = sorted(
                r[0] for r in cur.fetchall())
    finally:
        conn.close()
    _OWNER_14 = sorted([
        "trusted_identity_registration",
        "identity_revocation_event",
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
    ])
    step("owner_reads_exactly_14",
         owner_tables == _OWNER_14
         and owner_grants_all == _OWNER_14,
         f"SS4.4.2 (audit fix B-02): cmd_rls_func_owner holds "
         f"SELECT on exactly the design's 14 tables "
         f"({len(owner_grants_all)}/14 by grant catalog, "
         f"{len(owner_tables)}/14 by privilege check); the six "
         f"extra tables of the earlier delivery are revoked and "
         f"no other cmd_core table is readable by the owner")

    # Terminal formal-database check, sampled live at the end of
    # the run (aligned to the 2026-12-28 narrow first-order formal
    # baseline: 47 cmd_core tables / 94 policies / 17 login roles /
    # 6 seed snapshots, 0 assets, 0 audits, 2 formal schemas
    # (cmd_core + cmd_sec), 3 PR #32 public audit tables, zero
    # mutation before->after).
    counts = identity.public_counts()
    formal_after = read_formal_db_state()
    baseline = FORMAL_DB_BASELINE_20261228
    step("public_counts_zero",
         counts == counts_before
         and counts["m12_assets"] == baseline.public_m12_assets
         and counts["m12_audit_records"] == baseline.public_m12_audit_records
         and counts["m12_formal_history_snapshots"]
         == baseline.public_m12_formal_history_snapshots
         and counts["identity_tables_in_public"] == 0
         and counts["extra_tables_in_public"] == 3
         and counts["cmd_schemas_in_formal"] == 2
         and formal_after == formal_before
         and formal_after["cmd_core_tables"] == baseline.cmd_core_tables
         and formal_after["cmd_core_policies"] == baseline.cmd_core_policies
         and formal_after["formal_login_roles"] == baseline.formal_login_roles,
         f"alphapilot_m12 sampled live at the terminal step against "
         f"baseline {baseline.baseline_tag}: "
         f"m12_assets={counts['m12_assets']} "
         f"m12_audit_records={counts['m12_audit_records']} "
         f"m12_formal_history_snapshots="
         f"{counts['m12_formal_history_snapshots']} "
         f"identity_tables_in_public="
         f"{counts['identity_tables_in_public']} "
         f"extra_tables_in_public="
         f"{counts['extra_tables_in_public']} "
         f"cmd_schemas_in_formal={counts['cmd_schemas_in_formal']} "
         f"cmd_core_tables={formal_after['cmd_core_tables']} "
         f"cmd_core_policies={formal_after['cmd_core_policies']} "
         f"formal_login_roles={formal_after['formal_login_roles']} "
         f"before_eq_after={formal_after == formal_before}")

    assert len(steps) == EXPECTED_PROBE_STEPS, (
        f"probe produced {len(steps)} steps, "
        f"expected {EXPECTED_PROBE_STEPS}")
    return {
        "ok": True,
        "dbname": dbname,
        "run_scope": run_scope,
        "binding_digest": binding.binding_digest,
        "registrations": expected_rows,
        "steps": steps,
        "public": counts,
    }


def _admin(dbname: str):
    return identity.admin_connection(dbname)


if __name__ == "__main__":
    import json

    dbname = sys.argv[1] if len(sys.argv) > 1 else identity.DELIVERY_DB
    scope = sys.argv[2] if len(sys.argv) > 2 \
        else identity.DELIVERY_RUN_SCOPE
    result = run_probe(dbname, scope)
    print(json.dumps(result, indent=2, ensure_ascii=False,
                     default=str))
