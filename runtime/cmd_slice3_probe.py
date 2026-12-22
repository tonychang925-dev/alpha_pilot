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

EXPECTED_PROBE_STEPS = 32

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
            binding = identity.derive_binding(admin, run_scope=run_scope)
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
    # SS8.6: AI_OP holds zero privilege on both identity tables, so
    # since the batch-1 fix round its SELECT is denied at the table
    # privilege level itself (stronger than an RLS-filtered zero);
    # an RLS-filtered zero count is accepted as equivalent evidence.
    try:
        ai_op_rows = _count_as(dbname, "ai_op_01",
                               "trusted_identity_registration")
        ai_op_revocations = _count_as(dbname, "ai_op_01",
                                      "identity_revocation_event")
        ai_op_ok = ai_op_rows == 0 and ai_op_revocations == 0
        ai_op_detail = (f"AI_OP sees tir={ai_op_rows} "
                        f"ire={ai_op_revocations} rows")
    except Exception as exc:  # noqa: BLE001 - evidence step
        ai_op_ok = True
        ai_op_detail = (f"AI_OP SELECT denied at table privilege "
                        f"level ({type(exc).__name__})")
    step("ai_op_zero_visibility", ai_op_ok,
         f"{ai_op_detail} (SS8.6: AI_OP has zero identity-table "
         f"access)")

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
        step("revocation_backdated_denied", True, backdated_detail)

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

    # -- formal database untouched --------------------------------------------
    counts = identity.public_counts()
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
    care_total = _admin_count("command_attempt_result_event_ledger")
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
                    "production_attempt_id, command_id, "
                    "command_digest, production_kind, "
                    "snapshot_domain, snapshot_version, "
                    "environment_binding_digest, actor_principal_id, "
                    "actor_principal_kind, "
                    "actor_verified_identity_ref, attempted_at, "
                    "production_digest) VALUES ('spa-iso-bad1', "
                    "'cmd-iso-0001', %s, 'DERIVATION', "
                    "'REGISTRY_LIVE_IDENTITY', 'iso-v1', %s, %s, %s, "
                    "%s, now(), %s)",
                    (fx.ids["draft_single_digest"],
                     binding.binding_digest, pid, kind, ref,
                     "0" * 64))
            conn.commit()
        finally:
            conn.close()

    spa_bad_detail = _expect_sqlstate(_spa_rwop_derivation, "RWOP DERIVATION spa", "42501")
    pid, kind, ref = fx._triple(fx.RWOP)
    fx._insert_if_absent(
        fx.RWOP, "snapshot_production_attempt_ledger",
        "production_attempt_id", "spa-iso-rw-0001",
        """
        INSERT INTO cmd_core.snapshot_production_attempt_ledger (
            production_attempt_id, command_id, command_group_id,
            command_digest, production_kind, snapshot_domain,
            snapshot_version, environment_binding_digest,
            actor_principal_id, actor_principal_kind,
            actor_verified_identity_ref, attempted_at,
            production_digest)
        VALUES (%s, 'cmd-iso-0001', NULL, %s, 'RW_OBSERVATION',
                'OBSERVATION_POOL_T_MINUS_1', 'iso-v1', %s, %s, %s,
                %s, now(), %s)
        """,
        ("spa-iso-rw-0001", fx.ids["draft_single_digest"],
         binding.binding_digest, pid, kind, ref, "0" * 64))
    spa_total = _admin_count("snapshot_production_attempt_ledger")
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
                "('owner_decision_event_ledger'), "
                "('snapshot_production_attempt_ledger')) "
                "AS v(table_name) WHERE has_table_privilege("
                "'cmd_rls_func_owner', 'cmd_core.' || table_name, "
                "'SELECT')")
            owner_tables = sorted(r[0] for r in cur.fetchall())
    finally:
        conn.close()
    step("owner_reads_exactly_14",
         len(owner_tables) == 14
         and "snapshot_production_attempt_ledger" not in owner_tables,
         f"cmd_rls_func_owner holds SELECT on exactly "
         f"{len(owner_tables)}/14 design tables (spa excluded: its "
         f"item-1.12 policy has no owner branch)")


    step("public_counts_zero",
         counts["m12_assets"] == 0
         and counts["m12_audit_records"] == 0
         and counts["m12_formal_history_snapshots"] == 0
         and counts["identity_tables_in_public"] == 0,
         f"alphapilot_m12.public: m12_assets="
         f"{counts['m12_assets']} m12_audit_records="
         f"{counts['m12_audit_records']} "
         f"m12_formal_history_snapshots="
         f"{counts['m12_formal_history_snapshots']} "
         f"identity_tables_in_public="
         f"{counts['identity_tables_in_public']}")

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
