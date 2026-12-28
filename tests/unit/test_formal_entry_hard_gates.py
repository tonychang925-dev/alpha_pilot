"""PR #32 formal-entry hard gates; pure production paths, zero doubles."""

from __future__ import annotations

from pathlib import Path
import unittest

from core.contracts.cmd import CmdContractError, EnvironmentBinding
from engines.support_engine.rs05_stage5b_seed import ISOLATED_SCHEMA
from runtime.e2e_stage5b_seed import (
    M12_CONNECT_PARAMS,
    SeedBlocked,
    validate_seed_target,
)
from source_adapters.market import cmd_identity_postgres as identity
from source_adapters.market import cmd_matrix_postgres as matrix
from source_adapters.market.m12_postgres import stage1_add_column_migrations


class FormalEntryHardGatesTest(unittest.TestCase):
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

    def test_public_snapshot_has_explicit_idempotent_column_migration(self):
        migrations = stage1_add_column_migrations("public")
        self.assertEqual(1, len(migrations))
        self.assertIn('ALTER TABLE "public"."m12_formal_history_snapshots"',
                      migrations[0])
        self.assertIn("ADD COLUMN IF NOT EXISTS content_digest text",
                      migrations[0])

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

    def test_repository_ignores_python_bytecode(self):
        ignore = (Path(__file__).resolve().parents[2] / ".gitignore").read_text()
        self.assertIn("__pycache__/", ignore.splitlines())
        self.assertIn("*.py[cod]", ignore.splitlines())


if __name__ == "__main__":
    unittest.main()
