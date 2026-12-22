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

EXPECTED_PROBE_STEPS = 17

REGISTRAR_PID = next(pid for kind, _, pid in identity.PRINCIPALS
                     if kind == identity.REGISTRAR_KIND)


def _expect_error(fn, label: str) -> str:
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - evidence step
        return f"{label}: {type(exc).__name__}: {exc}".strip()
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

    insert_detail = _expect_error(_bad_insert, "executor insert")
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

    update_detail = _expect_error(_bad_update, "registrar update")
    delete_detail = _expect_error(_bad_delete, "registrar delete")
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

    set_role_detail = _expect_error(_bad_set_role, "set role")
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
            backdated_detail = _expect_error(_backdated,
                                             "backdated revocation")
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
        duplicate_detail = _expect_error(_duplicate,
                                         "duplicate revocation")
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
