"""CMD slice-2 pure-contract tests (no database, no doubles).

Covers the SS2.11.1 SpecDerivation table, the SS10.4 Root
three-way grid classification, the Root grid union gate and the
Contract AC-06 dual-shape readback record builder.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    build_readback_record,
    classify_root_overlap,
    derive_readback_shape,
    derive_spec_derivation,
    root_grid_union,
    spec_object_kinds,
)
from engines.cmd_engine.write_set import spec_signature


class SpecDerivationTest(unittest.TestCase):
    def test_establish_two_items(self):
        self.assertEqual(
            spec_object_kinds("ESTABLISH_MAINLINE"),
            ("REGISTRY_RECORD", "SCOPE_RECORD"))

    def test_confirm_fade_two_items_with_intermediate(self):
        self.assertEqual(
            spec_object_kinds("CONFIRM_FADE"),
            ("FADE_CONFIRMATION_EVENT",
             "INTERMEDIATE_STATE_REGISTRATION"))

    def test_replace_role_three_items(self):
        kinds = spec_object_kinds("REPLACE_ROLE")
        self.assertEqual(
            kinds, ("ROLE_TENURE", "ROLE_TENURE", "ROLE_CHANGE_EVENT"))

    def test_exit_live_fade_form_has_no_pool_items(self):
        kinds = spec_object_kinds(
            "EXIT_LIVE",
            (("exit_basis_kind", "CONFIRMED_FORMAL_FADE"),
             ("active_pool_segment_ids", ("seg-1",))))
        self.assertEqual(
            kinds,
            ("LIVE_EXIT_EVENT", "REGISTRY_RECORD", "SCOPE_RECORD"))

    def test_exit_live_non_fade_appends_pool_items(self):
        specs = derive_spec_derivation(
            "EXIT_LIVE",
            (("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
             ("active_pool_segment_ids", ("seg-1", "seg-2"))))
        self.assertEqual(
            [s["object_kind"] for s in specs],
            ["LIVE_EXIT_EVENT", "REGISTRY_RECORD", "SCOPE_RECORD",
             "POOL_EXIT_EVENT", "POOL_EXIT_EVENT"])
        self.assertEqual(specs[-1]["segment_id"], "seg-2")

    def test_exit_live_fade_form_ignores_pool_segments_in_specs(self):
        specs = derive_spec_derivation(
            "EXIT_LIVE",
            (("exit_basis_kind", "CONFIRMED_FORMAL_FADE"),
             ("active_pool_segment_ids", ("seg-1",))))
        self.assertNotIn(
            "POOL_EXIT_EVENT", [s["object_kind"] for s in specs])

    def test_blocked_kinds_derive_empty(self):
        for kind in ("REVOKE_MAINLINE", "DELIST_MAINLINE",
                     "CHANGE_SCOPE", "CORRECT_FORMAL_HISTORY"):
            self.assertEqual(derive_spec_derivation(kind), ())

    def test_signature_ordinals(self):
        sig = spec_signature("APPOINT_ROLE", ())
        self.assertEqual(
            sig, (("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", 0),
                  ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T", 1)))

    def test_pool_kinds_single_item(self):
        self.assertEqual(
            spec_object_kinds("ADMIT_POOL_QUALIFICATION"),
            ("POOL_QUALIFICATION_RECORD",))
        self.assertEqual(
            spec_object_kinds("EXIT_POOL_QUALIFICATION"),
            ("POOL_EXIT_EVENT",))


class RootGridTest(unittest.TestCase):
    def test_missing_baseline_unknown_blocked(self):
        verdict = classify_root_overlap(
            queue_root_refs=("r1",), baseline_root_refs=None)
        self.assertEqual(verdict["status"], "UNKNOWN_BLOCKED")

    def test_disjoint_is_new(self):
        verdict = classify_root_overlap(
            queue_root_refs=("r3",), baseline_root_refs=("r1", "r2"))
        self.assertEqual(verdict["status"], "NEW")

    def test_same_set_is_restart(self):
        verdict = classify_root_overlap(
            queue_root_refs=("r2", "r1"),
            baseline_root_refs=("r1", "r2"))
        self.assertEqual(verdict["status"], "RESTART_SAME_SET")

    def test_partial_overlap_held_ub18(self):
        verdict = classify_root_overlap(
            queue_root_refs=("r1", "r9"),
            baseline_root_refs=("r1", "r2"))
        self.assertEqual(verdict["status"], "HELD_UB18")
        self.assertIn("UB-18", verdict["diagnostic"])

    def test_union_requires_baseline(self):
        with self.assertRaises(CmdContractError):
            root_grid_union(queue_root_refs=("a",),
                            ledger_scope_root_refs=(),
                            baseline_root_refs=None)

    def test_union_three_way(self):
        self.assertEqual(
            root_grid_union(queue_root_refs=("b",),
                            ledger_scope_root_refs=("a",),
                            baseline_root_refs=("c",)),
            ("a", "b", "c"))


class ReadbackShapeTest(unittest.TestCase):
    def test_snapshot_shape_for_produced_domains(self):
        self.assertEqual(
            derive_readback_shape("CONFIRM_FADE", ("FORMAL_FADE_CMD",)),
            "SNAPSHOT_READBACK")

    def test_ledger_only_shape_for_pool(self):
        self.assertEqual(
            derive_readback_shape("ADMIT_POOL_QUALIFICATION", ()),
            "LEDGER_ONLY_READBACK")

    def test_no_shape_fails_closed(self):
        with self.assertRaises(CmdContractError):
            derive_readback_shape("CONFIRM_FADE", ())

    def test_snapshot_record_verified_on_digest_match(self):
        record = build_readback_record(
            command_id="cmd-1", command_kind="CONFIRM_FADE",
            produced_snapshot_domains=("FORMAL_FADE_CMD",),
            snapshot_digests={"FORMAL_FADE_CMD": "a" * 64},
            recomputed_digests={"FORMAL_FADE_CMD": "a" * 64},
            ledger_event_refs=("dev-1",),
            reduction_preview_digest="b" * 64,
            cmd_applied_at=datetime(2026, 12, 19,
                                    tzinfo=timezone.utc))
        self.assertEqual(record["readback_status"], "VERIFIED")

    def test_snapshot_record_blocked_on_digest_mismatch(self):
        record = build_readback_record(
            command_id="cmd-1", command_kind="CONFIRM_FADE",
            produced_snapshot_domains=("FORMAL_FADE_CMD",),
            snapshot_digests={"FORMAL_FADE_CMD": "a" * 64},
            recomputed_digests={"FORMAL_FADE_CMD": "c" * 64},
            ledger_event_refs=("dev-1",),
            reduction_preview_digest="b" * 64,
            cmd_applied_at=datetime(2026, 12, 19,
                                    tzinfo=timezone.utc))
        self.assertEqual(record["readback_status"], "BLOCKED")
        self.assertEqual(record["mismatched_domains"],
                         ("FORMAL_FADE_CMD",))

    def test_ledger_only_record_requires_refs_and_digest(self):
        record = build_readback_record(
            command_id="cmd-2", command_kind="EXIT_POOL_QUALIFICATION",
            produced_snapshot_domains=(),
            snapshot_digests={}, recomputed_digests={},
            ledger_event_refs=(),
            reduction_preview_digest=None,
            cmd_applied_at=datetime(2026, 12, 19,
                                    tzinfo=timezone.utc))
        self.assertEqual(record["readback_status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main()
