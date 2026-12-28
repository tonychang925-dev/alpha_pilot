"""PR #32 formal-entry hard gates; pure production paths, zero doubles."""

from __future__ import annotations

from datetime import datetime, timezone
import inspect
from pathlib import Path
import unittest

from core.contracts.cmd import CmdContractError, EnvironmentBinding
from engines.support_engine.m12_collaboration import (
    M12Service,
    _determine_snapshot_truth_configured,
    _seed_repository_target_allowed,
)
from engines.support_engine.rs05_stage5b_seed import (
    ISOLATED_SCHEMA,
    validate_seed_backup_readback,
)
from runtime import e2e_stage5b, e2e_stage5b_seed_probe
from runtime.e2e_stage5b_seed import (
    M12_CONNECT_PARAMS,
    SeedBlocked,
    validate_seed_target,
)
from source_adapters.market import cmd_identity_postgres as identity
from source_adapters.market import cmd_matrix_postgres as matrix
from source_adapters.market.m12_postgres import (
    PostgresM12Repository,
    stage1_add_column_migrations,
)


class FormalEntryHardGatesTest(unittest.TestCase):
    def test_illegal_environment_tag_is_rejected(self):
        with self.assertRaises(CmdContractError):
            identity.check_deploy_target("alphapilot_cmd_iso_gate", "prod")

    def test_principal_and_owner_role_closed_lists_are_exact(self):
        self.assertEqual(17, len(identity.PRINCIPALS))
        self.assertEqual(17, len({kind for kind, _, _ in identity.PRINCIPALS}))
        self.assertEqual(17, len({group for _, group, _ in identity.PRINCIPALS}))
        self.assertEqual(17, len({pid for _, _, pid in identity.PRINCIPALS}))
        self.assertEqual(
            ("cmd_table_owner", "cmd_rls_func_owner"), identity.OWNER_ROLES)
        principal_groups = {group for _, group, _ in identity.PRINCIPALS}
        self.assertTrue(principal_groups.isdisjoint(identity.OWNER_ROLES))
        self.assertEqual(19, len(principal_groups | set(identity.OWNER_ROLES)))

    def test_seed_backup_readback_requires_schema_package_and_audit(self):
        cases = (
            ("", {}, {}, "schema must be a whitelist seed schema"),
            ("public", {}, {}, "package must hold exactly the six domains"),
            ("public", {}, None, "seed package audit missing or wrong shape"),
        )
        for schema, package, audit, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(expected, validate_seed_backup_readback(
                    package, schema=schema, audit_record=audit))

    def test_matrix_iso_fixture_paths_are_absent_from_formal(self):
        self.assertEqual((), matrix.iso_policy_drop_sql("formal"))
        self.assertFalse(any("cmd_iso" in sql
                             for sql in matrix._grants_sql("formal")))
        self.assertTrue(matrix.iso_policy_drop_sql("iso"))
        self.assertTrue(any("cmd_iso" in sql
                            for sql in matrix._grants_sql("iso")))

    def test_matrix_fixtures_reject_formal_and_crossed_targets(self):
        formal = EnvironmentBinding.derive(
            1, 2, 3, "cmd_core", "FORMAL", None)
        isolated = EnvironmentBinding.derive(
            1, 2, 3, "cmd_core", "ISOLATED", "hard-gate")
        with self.assertRaises(CmdContractError):
            matrix.MatrixFixtures(identity.FORMAL_DB, formal,
                                  env_tag="formal")
        with self.assertRaises(CmdContractError):
            matrix.MatrixFixtures(identity.FORMAL_DB, isolated,
                                  env_tag="iso")
        with self.assertRaises(CmdContractError):
            matrix.MatrixFixtures("alphapilot_cmd_iso_gate", formal,
                                  env_tag="iso")

    def test_stage1_has_complete_explicit_idempotent_column_migrations(self):
        migrations = stage1_add_column_migrations("public")
        self.assertEqual(2, len(migrations))
        self.assertEqual(
            'ALTER TABLE "public"."m12_assets" ADD COLUMN IF NOT EXISTS '
            "target_scope_key text NOT NULL "
            "CHECK (btrim(target_scope_key) <> '')",
            migrations[0])
        self.assertEqual(
            'ALTER TABLE "public"."m12_formal_history_snapshots" '
            "ADD COLUMN IF NOT EXISTS content_digest text",
            migrations[1])

    def test_isolated_runners_reject_formal_db_before_connection(self):
        self.assertTrue(e2e_stage5b.STAGE5B_RUNNER_CONNECT_PARAMS[
            "dbname"].startswith("alphapilot_cmd_iso_"))
        self.assertTrue(e2e_stage5b_seed_probe.SEED_PROBE_CONNECT_PARAMS[
            "dbname"].startswith("alphapilot_cmd_iso_"))
        unreachable_formal = {**M12_CONNECT_PARAMS, "port": 0}
        with self.assertRaises(SeedBlocked):
            e2e_stage5b.run_double(connect_params=unreachable_formal)
        with self.assertRaises(SeedBlocked):
            e2e_stage5b_seed_probe.run_probe(
                connect_params=unreachable_formal)

    def test_seed_package_is_bound_to_database_environment(self):
        formal = dict(M12_CONNECT_PARAMS)
        isolated = {**formal, "dbname": "alphapilot_cmd_iso_seed_gate"}
        self.assertEqual("alphapilot_m12", validate_seed_target(
            schema="public", formal=True, connect_params=formal))
        self.assertEqual("alphapilot_cmd_iso_seed_gate", validate_seed_target(
            schema=ISOLATED_SCHEMA, formal=True, connect_params=isolated))
        self.assertEqual("alphapilot_cmd_iso_seed_gate", validate_seed_target(
            schema="e2e_stage5b_seed_test_1_1_a", formal=False,
            connect_params=isolated))
        for schema, approved, params in (
                ("public", True, isolated),
                (ISOLATED_SCHEMA, True, formal),
                ("e2e_stage5b_seed_test_1_1_a", False, formal)):
            with self.subTest(schema=schema, approved=approved), \
                    self.assertRaises(SeedBlocked):
                validate_seed_target(
                    schema=schema, formal=approved, connect_params=params)

    def test_environment_binding_tuple_rejects_every_cross(self):
        valid_iso = dict(
            env_tag="iso", dbname="alphapilot_cmd_iso_gate",
            role_prefix=identity.ENV_ROLE_PREFIXES["iso"],
            credential_file=identity.ENV_PGPASSFILES["iso"],
            run_scope="hard-gate")
        valid_formal = dict(
            env_tag="formal", dbname=identity.FORMAL_DB,
            role_prefix=identity.ENV_ROLE_PREFIXES["formal"],
            credential_file=identity.ENV_PGPASSFILES["formal"],
            run_scope=None)
        identity.validate_environment_binding_inputs(**valid_iso)
        identity.validate_environment_binding_inputs(**valid_formal)
        crossed = (
            {**valid_iso, "dbname": identity.FORMAL_DB},
            {**valid_formal, "dbname": "alphapilot_cmd_iso_gate"},
            {**valid_iso, "role_prefix": identity.ENV_ROLE_PREFIXES["formal"]},
            {**valid_iso,
             "credential_file": identity.ENV_PGPASSFILES["formal"]},
            {**valid_iso, "run_scope": None},
            {**valid_formal, "run_scope": "not-formal"},
        )
        for values in crossed:
            with self.subTest(values=values), self.assertRaises(CmdContractError):
                identity.validate_environment_binding_inputs(**values)

    def test_registration_entry_points_reject_crossed_bindings(self):
        now = datetime(2026, 12, 28, tzinfo=timezone.utc)
        formal = EnvironmentBinding.derive(
            1, 2, 3, "cmd_core", "FORMAL", None)
        isolated = EnvironmentBinding.derive(
            1, 2, 3, "cmd_core", "ISOLATED", "hard-gate")
        registrar_pid = next(
            pid for kind, _, pid in identity.PRINCIPALS
            if kind == identity.REGISTRAR_KIND)
        for binding, env_tag in ((formal, "iso"), (isolated, "formal")):
            with self.subTest(entry="build", env_tag=env_tag), \
                    self.assertRaises(CmdContractError):
                identity.build_registration(
                    binding, identity.REGISTRAR_KIND, registrar_pid, now,
                    env_tag=env_tag)
        registration = identity.build_registration(
            isolated, identity.REGISTRAR_KIND, registrar_pid, now)
        self.assertEqual("ISOLATED", registration.environment_scope.environment_kind)

        crossed_bootstraps = (
            (identity.FORMAL_DB, isolated, "formal"),
            ("alphapilot_cmd_iso_gate", formal, "iso"),
            (identity.FORMAL_DB, isolated, "iso"),
            ("alphapilot_cmd_iso_gate", formal, "formal"),
        )
        for dbname, binding, env_tag in crossed_bootstraps:
            with self.subTest(entry="bootstrap", dbname=dbname,
                              env_tag=env_tag), \
                    self.assertRaises(CmdContractError):
                identity.bootstrap_registrar(
                    dbname, binding, now, env_tag=env_tag)

        for env_tag, binding in (("formal", isolated), ("iso", formal)):
            session = object.__new__(identity.RegistrarSession)
            session.env_tag = env_tag
            with self.subTest(entry="session", env_tag=env_tag), \
                    self.assertRaises(CmdContractError):
                session.register(
                    binding, identity.REGISTRAR_KIND, registrar_pid, now)

    def test_repository_exposes_proven_database_name_and_dsn_fails_closed(self):
        self.assertEqual("alphapilot_m12", PostgresM12Repository(
            schema="public").dbname)
        self.assertEqual("alphapilot_cmd_iso_gate", PostgresM12Repository(
            "dbname=alphapilot_cmd_iso_gate host=127.0.0.1",
            schema=ISOLATED_SCHEMA).dbname)
        self.assertEqual("alphapilot_m12", PostgresM12Repository(
            "postgresql://alphapilot@127.0.0.1/alphapilot_m12",
            schema="public").dbname)
        for dsn in ("host=127.0.0.1", "postgresql://alphapilot@127.0.0.1"):
            with self.subTest(dsn=dsn), self.assertRaises(ValueError):
                PostgresM12Repository(dsn, schema="public")

    def test_collaboration_four_gates_bind_schema_and_database(self):
        self.assertTrue(_seed_repository_target_allowed(
            "public", "alphapilot_m12"))
        self.assertTrue(_seed_repository_target_allowed(
            ISOLATED_SCHEMA, "alphapilot_cmd_iso_gate"))
        for schema, dbname in (
                ("public", "alphapilot_cmd_iso_gate"),
                (ISOLATED_SCHEMA, "alphapilot_m12"),
                ("public", None),
                (ISOLATED_SCHEMA, None)):
            with self.subTest(schema=schema, dbname=dbname):
                self.assertFalse(
                    _seed_repository_target_allowed(schema, dbname))

        # The production classifier and all three service-level seed gates
        # must share the same closed pair predicate (four call sites total).
        sources = inspect.getsource(_determine_snapshot_truth_configured) + \
            inspect.getsource(M12Service)
        self.assertEqual(4, sources.count("_seed_repository_target_allowed("))

    def test_repository_ignores_python_bytecode(self):
        ignore = (Path(__file__).resolve().parents[2] / ".gitignore").read_text()
        self.assertIn("__pycache__/", ignore.splitlines())
        self.assertIn("*.py[cod]", ignore.splitlines())


if __name__ == "__main__":
    unittest.main()
