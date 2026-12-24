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

    _EXIT_CTX = {
        "environment_binding": "binding-test-exit",
        "command_id": "cmd-test-exit",
        "identity_cycle_id": "ml-a:cycle-1",
        "current_registry_body": {
            "record_kind": "REGISTRY_RECORD", "mainline_id": "ml-a",
            "canonical_subject_key": "root-a1",
            "identity_cycle_id": "ml-a:cycle-1", "is_live": True,
            "identity_status": None,
            "current_scope_version": "scope:ml-a:ml-a:cycle-1:v1",
            "valid_from": "2026-12-17", "valid_to": None},
        "current_scope_body": {
            "record_kind": "SCOPE_RECORD", "mainline_id": "ml-a",
            "identity_cycle_id": "ml-a:cycle-1",
            "scope_version": "scope:ml-a:ml-a:cycle-1:v1",
            "member_root_ids": ("root-a1",),
            "member_stock_ids": ("000001.SZ",),
            "scope_members_verified": True, "member_overrides": (),
            "source_asset_ref": "asset-scope-a",
            "source_version_ref": "v1",
            "source_digest": "a" * 64,
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
            "root_member_mapping_ref": "asset-scope-a:mapping",
            "valid_from": "2026-12-17", "valid_to": None},
        "pool_segment_keys": {
            "seg-1": ("000001.SZ", "MAINLINE", "ml-a", "PATH_GENE"),
            "seg-2": ("000002.SZ", "MAINLINE", "ml-a", "PATH_GENE")},
    }

    def test_exit_live_fade_form_spec_order_and_fourth_item(self):
        # SS2.11.1 (fix round item 2): the derivation order is
        # REGISTRY_RECORD, SCOPE_RECORD, LIVE_EXIT_EVENT, and the
        # fade form with P_active non-empty carries a fourth item,
        # the INTERMEDIATE_STATE_REGISTRATION of
        # LIVE_EXITED_POOL_PENDING on REGISTRY_LIVE_IDENTITY.
        specs = derive_spec_derivation(
            "EXIT_LIVE",
            (("exit_basis_kind", "CONFIRMED_FORMAL_FADE"),
             ("active_pool_segment_ids", ("seg-1",)),
             ("mainline_id", "ml-a"),
             ("identity_cycle_id", "ml-a:cycle-1")),
            derivation_context=self._EXIT_CTX)
        self.assertEqual(
            [s["object_kind"] for s in specs],
            ["REGISTRY_RECORD", "SCOPE_RECORD", "LIVE_EXIT_EVENT",
             "INTERMEDIATE_STATE_REGISTRATION"])
        self.assertEqual(specs[3]["domain"], "REGISTRY_LIVE_IDENTITY")
        self.assertIn("intermediate_state_id",
                      specs[3]["lock_derived_keys"])
        # Fix round 3 item 2: the intermediate spec body carries
        # the full planner field set (design lines 1121-1122
        # draft columns), not the former 8-field subset.
        body3 = dict(specs[3]["typed_body"])
        self.assertEqual(body3["environment_binding"],
                         "binding-test-exit")
        self.assertEqual(body3["lineage_root_command_ref"],
                         "cmd-test-exit")
        self.assertEqual(
            body3["affected_consumer_scopes"],
            ({"domain": "ACTIVE_POOL_T_MINUS_1",
              "mainline_id": "ml-a",
              "identity_cycle_id": "ml-a:cycle-1"},))
        self.assertIsNone(body3["created_at"])
        self.assertIsNone(body3["origin_correction_command_ref"])
        self.assertIsNone(body3["registration_digest"])
        # Fix round 2 group 2: the exit event key carries the
        # identity cycle (SS2.2.0 ObjectKey shape).
        self.assertEqual(
            specs[2]["expected_key"],
            ("FORMAL_FADE_CMD", ("ml-a", "ml-a:cycle-1")))

    def test_exit_live_fade_form_without_pool_has_three_items(self):
        kinds = spec_object_kinds(
            "EXIT_LIVE",
            (("exit_basis_kind", "CONFIRMED_FORMAL_FADE"),
             ("active_pool_segment_ids", ())),
            derivation_context=self._EXIT_CTX)
        self.assertEqual(
            kinds,
            ("REGISTRY_RECORD", "SCOPE_RECORD", "LIVE_EXIT_EVENT"))

    def test_exit_live_non_fade_appends_pool_items(self):
        specs = derive_spec_derivation(
            "EXIT_LIVE",
            (("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
             ("active_pool_segment_ids", ("seg-1", "seg-2"))),
            derivation_context=self._EXIT_CTX)
        self.assertEqual(
            [s["object_kind"] for s in specs],
            ["REGISTRY_RECORD", "SCOPE_RECORD", "LIVE_EXIT_EVENT",
             "POOL_EXIT_EVENT", "POOL_EXIT_EVENT"])
        self.assertEqual(specs[-1]["segment_id"], "seg-2")
        # Fix round 2 group 2: pool exit keys are the four-part
        # qualification keys, never bare segment ids.
        self.assertEqual(
            specs[-1]["expected_key"],
            ("ACTIVE_POOL_T_MINUS_1",
             ("000002.SZ", "MAINLINE", "ml-a", "PATH_GENE")))

    def test_blocked_kinds_derive_empty(self):
        for kind in ("REVOKE_MAINLINE", "DELIST_MAINLINE",
                     "CHANGE_SCOPE", "CORRECT_FORMAL_HISTORY"):
            self.assertEqual(derive_spec_derivation(kind), ())

    def test_signature_full_binding_shape(self):
        # SS2.11.1 (fix round item 3): the signature is the full
        # ExpectedEffectSpec -- (object_kind, domain, spec_ordinal,
        # expected_key, expected_object_id, typed_body, body_digest,
        # lock_derived_keys) -- never a bare (kind, domain, ordinal)
        # triple.  Fix round 2 group 2: the role expected_key is
        # the SS2.2.0 ObjectKey (mainline_id, identity_cycle_id,
        # role_type) -- the cycle comes from the record-sourced
        # derivation context, and derivation without it fails
        # closed.
        from core.contracts.cmd import canonical_encode, sha256_hex
        sig = spec_signature(
            "APPOINT_ROLE",
            (("mainline_id", "ml-a"), ("role_type", "FORMAL_LEADER"),
             ("new_stock_id", "000001.SZ"),
             ("evidence_refs", ("ev-1",))),
            business_effective_date="2026-12-18",
            derivation_context={
                "identity_cycle_id": "ml-a:cycle-1",
                "command_id": "cmd-unit-1"})
        self.assertEqual(len(sig), 2)
        for spec in sig:
            self.assertEqual(len(spec), 8)
            self.assertEqual(
                spec[6], sha256_hex(canonical_encode(spec[5])))
        self.assertEqual(sig[0][0], "ROLE_TENURE")
        self.assertEqual(sig[0][1], "SAME_DAY_ROLE_AS_OF_T")
        self.assertEqual(sig[0][2], 0)
        self.assertEqual(sig[0][3],
                         ("SAME_DAY_ROLE_AS_OF_T",
                          ("ml-a", "ml-a:cycle-1", "FORMAL_LEADER")))
        self.assertEqual(sig[1][0], "ROLE_CHANGE_EVENT")
        self.assertIn("role_record_id", sig[0][7])
        with self.assertRaises(CmdContractError):
            spec_signature(
                "APPOINT_ROLE",
                (("mainline_id", "ml-a"),
                 ("role_type", "FORMAL_LEADER"),
                 ("new_stock_id", "000001.SZ"),
                 ("evidence_refs", ("ev-1",))),
                business_effective_date="2026-12-18")

    def test_establish_signature_uses_establish_target_key(self):
        # Fix round 2 group 2: the ESTABLISH pair's expected_key
        # is the SS3.1 EstablishTargetKey five-tuple, not a bare
        # ObjectKey.
        sig = spec_signature(
            "ESTABLISH_MAINLINE",
            (("root_identity_refs", ("r1",)),
             ("member_root_ids", ("r1",)),
             ("member_stock_ids", ("000001.SZ",)),
             ("mainline_id", "ml-a"),
             ("evidence_refs", ("ev-1",))),
            business_effective_date="2026-12-18",
            derivation_context={
                "proposal_ref": "prop-1", "proposal_version": 1,
                "command_id": "cmd-unit-2"})
        self.assertEqual(
            sig[0][3],
            ("ESTABLISH_TARGET", "REGISTRY_LIVE_IDENTITY",
             ("r1",), "prop-1", 1))
        self.assertEqual(
            sig[1][3],
            ("ESTABLISH_TARGET", "LIVE_SCOPE", ("r1",), "prop-1", 1))

    def test_signature_rejects_signature_only_triples(self):
        from core.contracts.cmd import normalize_effect_specs
        with self.assertRaises(CmdContractError):
            normalize_effect_specs(
                (("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", 0),))

    def test_pool_kinds_single_item(self):
        self.assertEqual(
            spec_object_kinds("ADMIT_POOL_QUALIFICATION"),
            ("POOL_QUALIFICATION_RECORD",))
        self.assertEqual(
            spec_object_kinds("EXIT_POOL_QUALIFICATION"),
            ("POOL_EXIT_EVENT",))


class SelectionAndSpecNormalisationTest(unittest.TestCase):
    """Fix round 5 residuals R1 / R2 / R3 as pure-function
    tests (no database, no doubles): the current-body
    selection, the Live Scope pairing and the registrar spec
    normalisation are pure functions over record dicts."""

    @staticmethod
    def _registry(cycle, *, is_live, status="confirmed"):
        return {
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": "ml-t",
            "canonical_subject_key": "root-t1",
            "identity_cycle_id": cycle,
            "identity_status": status,
            "is_live": is_live,
            "valid_from": "2026-12-16",
            "valid_to": None if is_live else "2026-12-17",
            "current_scope_version": (
                f"scope:ml-t:{cycle}:v1" if is_live else None)}

    def test_ghost_plus_old_confirmed_fails_closed(self):
        # R1 / UB-06 resurrection shape: [cycle-2 ghost,
        # cycle-1 confirmed] must NOT select the old confirmed
        # body -- any non-bool is_live fails the selection.
        from engines.cmd_engine.write_set import (
            Slice2Blocked, _select_current_registry_record)
        ghost = self._registry("ml-t:cycle-2", is_live=False)
        ghost["is_live"] = None
        old = self._registry("ml-t:cycle-1", is_live=False)
        with self.assertRaises(Slice2Blocked):
            _select_current_registry_record(
                [ghost, old], mainline_id="ml-t")
        ghost["is_live"] = "yes"
        with self.assertRaises(Slice2Blocked):
            _select_current_registry_record(
                [ghost, old], mainline_id="ml-t")

    def test_live_without_scope_fails_closed(self):
        # R2: a selected Live body with no Scope records at all
        # fails closed; exactly one paired Scope returns it; a
        # non-Live body with no Scope records pairs with None.
        from engines.cmd_engine.write_set import (
            Slice2Blocked, _paired_scope_record)
        live = self._registry("ml-t:cycle-1", is_live=True)
        with self.assertRaises(Slice2Blocked):
            _paired_scope_record(live, [], mainline_id="ml-t")
        scope = {
            "record_kind": "SCOPE_RECORD", "mainline_id": "ml-t",
            "identity_cycle_id": "ml-t:cycle-1",
            "scope_version": "scope:ml-t:ml-t:cycle-1:v1"}
        self.assertIs(
            _paired_scope_record(live, [scope], mainline_id="ml-t"),
            scope)
        with self.assertRaises(Slice2Blocked):
            _paired_scope_record(
                live, [scope, dict(scope)], mainline_id="ml-t")
        dead = self._registry("ml-t:cycle-1", is_live=False)
        self.assertIsNone(
            _paired_scope_record(dead, [], mainline_id="ml-t"))

    def test_same_cycle_live_and_non_live_fails_closed(self):
        # R1: one cycle listed both Live and exited is a
        # duplicate, never a Live win; two Live cycles likewise.
        from engines.cmd_engine.write_set import (
            Slice2Blocked, _select_current_registry_record)
        live = self._registry("ml-t:cycle-1", is_live=True)
        dead = self._registry("ml-t:cycle-1", is_live=False)
        with self.assertRaises(Slice2Blocked):
            _select_current_registry_record(
                [live, dead], mainline_id="ml-t")
        live2 = self._registry("ml-t:cycle-2", is_live=True)
        with self.assertRaises(Slice2Blocked):
            _select_current_registry_record(
                [live, live2], mainline_id="ml-t")

    def test_tied_or_underivable_ordinal_fails_closed(self):
        # R1: tied newness (cycle-1 vs cycle-01), an underivable
        # ordinal, a Unicode-digit tail and a foreign-prefix
        # cycle id all fail closed / derive no ordinal.
        from engines.cmd_engine.write_set import (
            Slice2Blocked, _cycle_ordinal,
            _select_current_registry_record)
        first = self._registry("ml-t:cycle-1", is_live=False)
        tied = self._registry("ml-t:cycle-01", is_live=False)
        with self.assertRaises(Slice2Blocked):
            _select_current_registry_record(
                [first, tied], mainline_id="ml-t")
        alien = self._registry("ml-t:cycle-x", is_live=False)
        with self.assertRaises(Slice2Blocked):
            _select_current_registry_record(
                [first, alien], mainline_id="ml-t")
        self.assertIsNone(_cycle_ordinal(
            "ml-t:cycle-\u00b2", mainline_id="ml-t"))
        self.assertIsNone(_cycle_ordinal(
            "other:cycle-3", mainline_id="ml-t"))
        self.assertEqual(_cycle_ordinal(
            "ml-t:cycle-3", mainline_id="ml-t"), 3)
        # The newest non-Live cycle still wins when derivable.
        newer = self._registry("ml-t:cycle-2", is_live=False)
        self.assertIs(
            _select_current_registry_record(
                [newer, first], mainline_id="ml-t"), newer)

    def test_generator_records_materialise_once(self):
        # R3: a generator spec is materialised once by the
        # normaliser and the materialised list is what the shape
        # validation sees -- duplicate keys inside a generator
        # are caught, and the type faults (non-dict record,
        # string refs, unhashable key, None Tenure key) raise
        # CmdContractError, never bare TypeError / AttributeError.
        from engines.cmd_engine.write_set import (
            _normalize_domain_specs, _validate_baseline_record_shapes)
        record = self._registry("ml-t:cycle-1", is_live=True)

        def _gen():
            yield record
            yield dict(record)
        specs = _normalize_domain_specs({
            "REGISTRY_LIVE_IDENTITY": {
                "kind": "CONSTRUCTED_RECORDS", "records": _gen(),
                "source_asset_refs": ("asset-1",),
                "source_digests": ("a" * 64,)}})
        materialised = specs["REGISTRY_LIVE_IDENTITY"]["records"]
        self.assertEqual(len(materialised), 2)
        with self.assertRaises(CmdContractError):
            _validate_baseline_record_shapes(
                "REGISTRY_LIVE_IDENTITY",
                specs["REGISTRY_LIVE_IDENTITY"])
        with self.assertRaises(CmdContractError):
            _normalize_domain_specs({
                "REGISTRY_LIVE_IDENTITY": {
                    "records": ["not-a-dict"]}})
        with self.assertRaises(CmdContractError):
            _normalize_domain_specs({
                "REGISTRY_LIVE_IDENTITY": {
                    "records": [], "source_asset_refs": "asset-1"}})
        unhashable = dict(record)
        unhashable["mainline_id"] = ["ml-t"]
        with self.assertRaises(CmdContractError):
            _validate_baseline_record_shapes(
                "REGISTRY_LIVE_IDENTITY",
                {"records": [unhashable]})
        tenure = {
            "record_kind": "ROLE_TENURE", "role_record_id": None,
            "mainline_id": "ml-t",
            "identity_cycle_id": "ml-t:cycle-1",
            "role_type": "FORMAL_LEADER", "stock_id": "000001.SZ",
            "valid_from": "2026-12-18", "valid_to": None,
            "effective_from": "2026-12-18",
            "revoked_or_replaced_trade_date": None,
            "revoked_cmd_applied_at": None,
            "ended_trade_date": None, "ended_cmd_applied_at": None}
        with self.assertRaises(CmdContractError):
            _validate_baseline_record_shapes(
                "SAME_DAY_ROLE_AS_OF_T", {"records": [tenure]})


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

    def test_live_overlap_held_ub17(self):
        verdict = classify_root_overlap(
            queue_root_refs=("r1", "r2"),
            baseline_root_refs=("r1", "r2"),
            live_root_sets=(("r1",),))
        self.assertEqual(verdict["status"], "HELD_UB17")
        self.assertIn("UB-17", verdict["diagnostic"])

    def test_ub17_outranks_same_set(self):
        # SS10.4 composition order UB-17 > UB-18 > same-set: even an
        # exact same-set match against one historical cycle is HELD
        # when any Live Scope shares a Root.
        verdict = classify_root_overlap(
            queue_root_refs=("r1", "r2"),
            baseline_root_refs=("r1", "r2"),
            live_root_sets=(("r2",),),
            historical_sets=(("r1", "r2"),))
        self.assertEqual(verdict["status"], "HELD_UB17")

    def test_ub18_outranks_same_set(self):
        verdict = classify_root_overlap(
            queue_root_refs=("r1", "r2"),
            historical_sets=(("r1", "r2"), ("r2", "r3")))
        self.assertEqual(verdict["status"], "HELD_UB18")

    def test_same_set_via_historical_entries(self):
        verdict = classify_root_overlap(
            queue_root_refs=("r2", "r1"),
            historical_sets=(("r1", "r2"),))
        self.assertEqual(verdict["status"], "RESTART_SAME_SET")

    def test_approved_pending_overlap_held_ub17(self):
        # An approved-but-not-yet-executed ESTABLISH holding r6 is a
        # Live-side claim: overlap is HELD_UB17, not UB-18.
        verdict = classify_root_overlap(
            queue_root_refs=("r5", "r6"),
            baseline_root_refs=("r1",),
            approved_pending_sets=(("r6", "r7"),))
        self.assertEqual(verdict["status"], "HELD_UB17")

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

    def test_snapshot_three_way_with_registry_leg(self):
        # SS7.5 (fix round item 6): recomputed == envelope ==
        # registry is required once registry_digests are supplied.
        base = dict(
            command_id="cmd-1", command_kind="CONFIRM_FADE",
            produced_snapshot_domains=("FORMAL_FADE_CMD",),
            snapshot_digests={"FORMAL_FADE_CMD": "a" * 64},
            recomputed_digests={"FORMAL_FADE_CMD": "a" * 64},
            ledger_event_refs=("dev-1",),
            reduction_preview_digest="b" * 64,
            cmd_applied_at=datetime(2026, 12, 19,
                                    tzinfo=timezone.utc))
        record = build_readback_record(
            **base, registry_digests={"FORMAL_FADE_CMD": "a" * 64})
        self.assertEqual(record["readback_status"], "VERIFIED")
        record = build_readback_record(
            **base, registry_digests={"FORMAL_FADE_CMD": "c" * 64})
        self.assertEqual(record["readback_status"], "BLOCKED")
        self.assertEqual(record["mismatched_domains"],
                         ("FORMAL_FADE_CMD",))
        record = build_readback_record(**base, registry_digests={})
        self.assertEqual(record["readback_status"], "BLOCKED")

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
from datetime import tzinfo

from engines.cmd_engine.write_set import (
    Slice2Blocked,
    _aware_moment,
    _baseline_moment,
    _scope_source_fields,
    _segment_key_string,
    _validate_baseline_record_shapes,
    _validate_registry_baseline_attested,
    source_asset_content_digest,
)


class _NoneOffsetTz(tzinfo):
    """A tzinfo whose utcoffset() returns None: attached, yet
    not aware under the PEP 495 rule (fix round 6 item 6)."""

    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NONE-OFFSET"


def _pool_record(segment_id, stock_id="000001.SZ",
                 is_effective=True):
    return {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": segment_id,
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": stock_id, "domain_type": "MAINLINE",
            "domain_id": "ml-x", "path_id": "PATH_GENE"},
        "entry_trade_date": "2026-12-17",
        "admitted_trade_date": "2026-12-17",
        "origin_attribution": "attr-fix6",
        "related_observation_ref": None,
        "scope_version_ref": "scope:ml-x:ml-x:cycle-1:v1",
        "identity_cycle_id": "ml-x:cycle-1",
        "registry_identity_ref": "REGISTRY_LIVE_IDENTITY:v0-b",
        "is_effective": is_effective}


class FixRound6ResidualTest(unittest.TestCase):
    """Mira #15 comment 7864663496 (fix round 6): the pure legs
    of items 1, 5, 6, 7 and 8.  The store-bound legs (items 2,
    3, 4 end-to-end) are proven by the slice-2 DB probe."""

    # -- item 6: aware means utcoffset() is not None -------------

    def test_aware_moment_rejects_none_offset_tzinfo(self):
        moment = datetime(2026, 12, 17, 9, 0,
                          tzinfo=_NoneOffsetTz())
        with self.assertRaises(Slice2Blocked):
            _aware_moment(moment, "source_as_of")
        aware = datetime(2026, 12, 17, 9, 0,
                         tzinfo=timezone.utc)
        self.assertIs(_aware_moment(aware, "source_as_of"),
                      aware)
        with self.assertRaises(Slice2Blocked):
            _aware_moment(datetime(2026, 12, 17, 9, 0),
                          "source_as_of")

    def test_baseline_moment_rejects_none_offset_tzinfo(self):
        moment = datetime(2026, 12, 17, 9, 0,
                          tzinfo=_NoneOffsetTz())
        with self.assertRaises(CmdContractError):
            _baseline_moment(moment, "LIVE_SCOPE",
                             "source_as_of")
        aware = datetime(2026, 12, 17, 9, 0,
                         tzinfo=timezone.utc)
        self.assertIs(
            _baseline_moment(aware, "LIVE_SCOPE",
                             "source_as_of"), aware)

    # -- item 5: payload source refs must be non-blank -----------

    def _scope_typed(self, **overrides):
        typed = {
            "source_asset_ref": "asset-x",
            "source_version_ref": "v1",
            "source_digest": "a" * 64,
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
            "root_member_mapping_ref": "asset-x:mapping"}
        typed.update(overrides)
        return typed

    def test_scope_source_fields_accept_fixed_refs(self):
        fields = _scope_source_fields(self._scope_typed())
        self.assertEqual(fields["source_asset_ref"], "asset-x")

    def test_scope_source_fields_reject_blank_refs(self):
        for field in ("source_asset_ref", "source_version_ref",
                      "root_member_mapping_ref"):
            with self.assertRaises(Slice2Blocked) as caught:
                _scope_source_fields(
                    self._scope_typed(**{field: " "}))
            self.assertIn("non-blank", str(caught.exception))

    # -- item 7a: the projection key string is injective ---------

    def test_segment_key_fields_reject_separator(self):
        # Item 7 (separator-ban leg of the review's either/or):
        # a QualificationKey field carrying "|" is refused at
        # the one key reader, so "|".join stays injective over
        # the admitted domain.
        body_bad = {"qualification_key": {
            "stock_id": "x|MAINLINE", "domain_type": "MAINLINE",
            "domain_id": "ml", "path_id": "PATH_GENE"}}
        with self.assertRaises(CmdContractError):
            _segment_key_string(body_bad)
        body_a = {"qualification_key": {
            "stock_id": "000001.SZ", "domain_type": "MAINLINE",
            "domain_id": "ml", "path_id": "PATH_GENE"}}
        body_b = {"qualification_key": {
            "stock_id": "000002.SZ", "domain_type": "MAINLINE",
            "domain_id": "ml", "path_id": "PATH_GENE"}}
        self.assertNotEqual(_segment_key_string(body_a),
                            _segment_key_string(body_b))
        self.assertEqual(
            _segment_key_string(body_a),
            "000001.SZ|MAINLINE|ml|PATH_GENE")

    # -- items 7b / 8: baseline pool shape guards -----------------

    def test_baseline_pool_duplicate_qkey_refused(self):
        spec = {"records": [_pool_record("qseg-1"),
                            _pool_record("qseg-2")]}
        with self.assertRaises(CmdContractError) as caught:
            _validate_baseline_record_shapes(
                "ACTIVE_POOL_T_MINUS_1", spec,
                business_date="2026-12-18")
        self.assertIn("same qualification_key",
                      str(caught.exception))

    def test_baseline_pool_distinct_qkeys_pass(self):
        spec = {"records": [
            _pool_record("qseg-1"),
            _pool_record("qseg-2", stock_id="000002.SZ")]}
        # Pure validator: returning without raising is the pass.
        _validate_baseline_record_shapes(
            "ACTIVE_POOL_T_MINUS_1", spec,
            business_date="2026-12-18")

    def test_baseline_pool_not_effective_refused(self):
        spec = {"records": [
            _pool_record("qseg-1", is_effective=False)]}
        with self.assertRaises(CmdContractError) as caught:
            _validate_baseline_record_shapes(
                "ACTIVE_POOL_T_MINUS_1", spec,
                business_date="2026-12-18")
        self.assertIn("is_effective", str(caught.exception))

    # -- item 1: canonical membership, five-point checks 1 / 3 ---

    def _registry_spec(self, records, entries, identities,
                       enum_keys):
        digest = source_asset_content_digest(
            "asset-h", identities)
        return {
            "kind": "HAND_BUILT",
            "records": records,
            "historical_entries": entries,
            "source_asset_refs": ("asset-h",),
            "source_digests": (digest,),
            "source_enum_keys": enum_keys}, digest

    def test_backing_canonical_must_be_attested_member(self):
        identities = ({
            "mainline_id": "ml-h",
            "identity_cycle_id": "ml-h:cycle-1",
            "identity_status": "confirmed",
            "canonical_member_root_ids": ("root-a", "root-b")},)
        entry = {
            "mainline_id": "ml-h",
            "identity_cycle_id": "ml-h:cycle-1",
            "canonical_member_root_ids": ("root-a", "root-b"),
            "identity_status": "confirmed",
            "source_ref": "asset-h"}

        def backing(canonical):
            return {
                "record_kind": "REGISTRY_RECORD",
                "mainline_id": "ml-h",
                "canonical_subject_key": canonical,
                "identity_cycle_id": "ml-h:cycle-1",
                "is_live": False,
                "identity_status": "confirmed",
                "current_scope_version": None,
                "valid_from": "2026-12-01",
                "valid_to": "2026-12-10"}

        # Fix round 13 item 4 (S2-03): the resolved enumeration
        # reaches the pure validation layer as a plain value --
        # no injected port, no stand-in binding, no store.
        attested = {("ml-h", "ml-h:cycle-1"): ("asset-h",
                                               identities[0])}
        spec, digest = self._registry_spec(
            [backing("root-z")], [dict(entry, source_digest=None)],
            identities, [("ml-h", "ml-h:cycle-1")])
        spec["historical_entries"][0]["source_digest"] = digest
        with self.assertRaises(CmdContractError) as caught:
            _validate_registry_baseline_attested(
                spec=spec,
                scope_spec={"kind": "HAND_BUILT", "records": []},
                entries=spec["historical_entries"],
                attested=attested)
        self.assertIn("not a member of the attested",
                      str(caught.exception))
        spec["records"] = [backing("root-a")]
        _validate_registry_baseline_attested(
            spec=spec,
            scope_spec={"kind": "HAND_BUILT", "records": []},
            entries=spec["historical_entries"],
            attested=attested)

    def test_live_canonical_must_be_scope_member(self):
        scope_version = "scope:ml-l:ml-l:cycle-1:v1"
        scope_record = {
            "record_kind": "SCOPE_RECORD",
            "mainline_id": "ml-l",
            "identity_cycle_id": "ml-l:cycle-1",
            "scope_version": scope_version,
            "member_root_ids": ["root-a"],
            "member_stock_ids": ["000111.SZ"],
            "scope_members_verified": True,
            "member_overrides": [],
            "source_asset_ref": "asset-s",
            "source_version_ref": "v1",
            "source_digest": "b" * 64,
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
            "root_member_mapping_ref": "asset-s:mapping",
            "valid_from": "2026-12-17",
            "valid_to": None}

        def live(canonical):
            return {
                "record_kind": "REGISTRY_RECORD",
                "mainline_id": "ml-l",
                "canonical_subject_key": canonical,
                "identity_cycle_id": "ml-l:cycle-1",
                "is_live": True,
                "identity_status": "confirmed",
                "current_scope_version": scope_version,
                "valid_from": "2026-12-17",
                "valid_to": None}

        digest = source_asset_content_digest("asset-h0", ())
        scope_spec = {"kind": "HAND_BUILT",
                      "records": [scope_record]}
        spec = {
            "kind": "HAND_BUILT",
            "records": [live("root-z")],
            "historical_entries": [],
            "source_asset_refs": ("asset-h0",),
            "source_digests": (digest,),
            "source_enum_keys": [],
            "baseline_coverage": {
                "coverage_enumeration": {
                    "enumeration_status": "VERIFIED"}}}
        # Fix round 13 item 4 (S2-03): pure-value leg -- the
        # empty resolved enumeration is the plain value {}.
        with self.assertRaises(CmdContractError) as caught:
            _validate_registry_baseline_attested(
                spec=spec, scope_spec=scope_spec, entries=[],
                attested={})
        self.assertIn("not a member of its paired Scope",
                      str(caught.exception))
        spec["records"] = [live("root-a")]
        _validate_registry_baseline_attested(
            spec=spec, scope_spec=scope_spec, entries=[],
            attested={})


from engines.cmd_engine.write_set import (
    _plan_registry_scope,
    _segment_key,
)


class FixRound7ResidualTest(unittest.TestCase):
    """Mira #15 comment 7865403430 (fix round 7): the pure legs
    of residual groups 1, 3 and 4.  The store-bound legs
    (derivation-context guards, the same-day previous tie
    end-to-end, the ADMIT planning-stage separator ban) are
    proven by the slice-2 DB probe."""

    # -- group 3: _segment_key never raises a bare exception ---

    def test_segment_key_missing_key_is_contract_error(self):
        with self.assertRaises(CmdContractError):
            _segment_key({})

    def test_segment_key_non_dict_key_is_contract_error(self):
        with self.assertRaises(CmdContractError):
            _segment_key({"qualification_key": "000001.SZ"})
        with self.assertRaises(CmdContractError):
            _segment_key({"qualification_key": ["000001.SZ"]})

    def test_segment_key_missing_field_is_contract_error(self):
        with self.assertRaises(CmdContractError):
            _segment_key({"qualification_key": {
                "stock_id": "000001.SZ"}})

    def test_segment_key_non_dict_body_is_contract_error(self):
        with self.assertRaises(CmdContractError):
            _segment_key(["qualification_key"])

    def test_segment_key_string_missing_key_is_contract_error(self):
        with self.assertRaises(CmdContractError):
            _segment_key_string({})

    # -- group 1: the shared previous-segment tie rule ---------

    def _seg(self, entry, stock_id="000001.SZ"):
        return {"qualification_key": {
                    "stock_id": stock_id,
                    "domain_type": "MAINLINE",
                    "domain_id": "ml-x", "path_id": "PATH_GENE"},
                "entry_trade_date": entry}

    def test_previous_tie_goes_to_last_inserted(self):
        from engines.cmd_engine.write_set import (
            _previous_exited_segment)
        segments = {"qseg-base": self._seg("2026-12-18"),
                    "qseg-ledger": self._seg("2026-12-18")}
        key = ("000001.SZ", "MAINLINE", "ml-x", "PATH_GENE")
        self.assertEqual(
            _previous_exited_segment(
                segments, key, {"qseg-base", "qseg-ledger"}),
            "qseg-ledger")

    def test_previous_greatest_entry_wins_regardless_of_order(self):
        from engines.cmd_engine.write_set import (
            _previous_exited_segment)
        segments = {"qseg-new": self._seg("2026-12-18"),
                    "qseg-old": self._seg("2026-12-17")}
        key = ("000001.SZ", "MAINLINE", "ml-x", "PATH_GENE")
        self.assertEqual(
            _previous_exited_segment(
                segments, key, {"qseg-new", "qseg-old"}),
            "qseg-new")

    def test_previous_skips_active_and_other_keys(self):
        from engines.cmd_engine.write_set import (
            _previous_exited_segment)
        segments = {
            "qseg-active": self._seg("2026-12-18"),
            "qseg-other": self._seg("2026-12-18",
                                     stock_id="000002.SZ"),
            "qseg-hit": self._seg("2026-12-17")}
        key = ("000001.SZ", "MAINLINE", "ml-x", "PATH_GENE")
        self.assertEqual(
            _previous_exited_segment(
                segments, key, {"qseg-other", "qseg-hit"}),
            "qseg-hit")
        self.assertIsNone(_previous_exited_segment(
            segments, key, set()))

    # -- group 4: ESTABLISH / RESTART member separator ban -----

    def _registry_typed(self, **overrides):
        typed = {
            "member_root_ids": ("root-a",),
            "member_stock_ids": ("000111.SZ",),
            "canonical_subject_key": "root-a",
            "source_asset_ref": "asset-x",
            "source_version_ref": "v1",
            "source_digest": "a" * 64,
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
            "root_member_mapping_ref": "asset-x:mapping"}
        typed.update(overrides)
        return typed

    def test_registry_scope_rejects_separator_in_members(self):
        with self.assertRaises(Slice2Blocked):
            _plan_registry_scope(
                state=None, typed=self._registry_typed(
                    member_stock_ids=("x|MAINLINE",)),
                business_date="2026-12-18", mainline_id="ml-x",
                cycle_id="ml-x:cycle-1", scope_version="sv1")
        with self.assertRaises(Slice2Blocked):
            _plan_registry_scope(
                state=None, typed=self._registry_typed(
                    member_root_ids=("root|a",)),
                business_date="2026-12-18", mainline_id="ml-x",
                cycle_id="ml-x:cycle-1", scope_version="sv1")

    def test_registry_scope_clean_members_pass(self):
        registry_body, scope_body = _plan_registry_scope(
            state=None, typed=self._registry_typed(),
            business_date="2026-12-18", mainline_id="ml-x",
            cycle_id="ml-x:cycle-1", scope_version="sv1")
        self.assertEqual(scope_body["member_stock_ids"],
                         ["000111.SZ"])
        self.assertEqual(
            registry_body["canonical_subject_key"], "root-a")


class FixRound8ResidualTest(unittest.TestCase):
    """Mira #15 comment 7865995779 (fix round 8): the pure legs
    of residual groups 1 and 2 -- the shared record-set reader
    and the reduction key guards.  The store-bound legs
    (both-entrance acceptance / refusal on persisted payloads,
    the reduction seeding guards on persisted bodies, the
    EXIT_LIVE unhashable segment id) are proven by the slice-2
    DB probe."""

    # -- group 1: the shared record-set reader ----------------

    def test_record_set_accepts_dict_and_list_pairs(self):
        from engines.cmd_engine.write_set import _record_set
        self.assertEqual(_record_set({"a": 1}, "x"), {"a": 1})
        self.assertEqual(
            _record_set([["a", 1], ["b", 2]], "x"),
            {"a": 1, "b": 2})
        self.assertEqual(_record_set([], "x"), {})

    def test_record_set_rejects_non_record_scalars(self):
        from engines.cmd_engine.write_set import _record_set
        for bad in (None, "garbage", 5, True, 1.5):
            with self.assertRaises(CmdContractError):
                _record_set(bad, "x")

    def test_record_set_rejects_malformed_pairs(self):
        from engines.cmd_engine.write_set import _record_set
        for bad in (["ab"], [["a"]], [["a", 1, 2]], [[1, 2]],
                    ["a", "b"]):
            with self.assertRaises(CmdContractError):
                _record_set(bad, "x")

    def test_baseline_records_reader(self):
        from engines.cmd_engine.write_set import _baseline_records
        self.assertEqual(_baseline_records({}, "x"), [])
        self.assertEqual(
            _baseline_records({"baseline_records": None}, "x"), [])
        self.assertEqual(
            _baseline_records(
                {"baseline_records": [{"a": 1}]}, "x"), [{"a": 1}])
        for bad in (5, "abc", {"a": 1}):
            with self.assertRaises(CmdContractError):
                _baseline_records({"baseline_records": bad}, "x")
        with self.assertRaises(CmdContractError):
            _baseline_records(
                {"baseline_records": ["garbage-record"]}, "x")

    # -- group 2: the reduction key guards --------------------

    def test_require_reduce_key_str(self):
        from engines.cmd_engine.write_set import (
            _require_reduce_key_str)
        _require_reduce_key_str(
            {"mainline_id": "ml-x"}, "mainline_id",
            "REGISTRY_RECORD")
        for bad in ({}, {"mainline_id": None},
                    {"mainline_id": ["ml-x"]},
                    {"mainline_id": {"x": 1}}):
            with self.assertRaises(CmdContractError):
                _require_reduce_key_str(
                    bad, "mainline_id", "REGISTRY_RECORD")

    def test_require_baseline_identity_record(self):
        from engines.cmd_engine.write_set import (
            _require_baseline_identity_record)
        record = {"mainline_id": "ml-x",
                  "identity_cycle_id": "ml-x:cycle-1",
                  "scope_version": "sv1"}
        _require_baseline_identity_record(record, "registry")
        _require_baseline_identity_record(record, "scopes")
        with self.assertRaises(CmdContractError):
            _require_baseline_identity_record(
                {"identity_cycle_id": "c"}, "registry")
        with self.assertRaises(CmdContractError):
            _require_baseline_identity_record(
                {"mainline_id": "ml-x",
                 "identity_cycle_id": "c"}, "scopes")


class FixRound9ResidualTest(unittest.TestCase):
    """Mira #15 comment 7866501824 (fix round 9): the three
    residual groups of the eighth pre-review -- inner-member
    guards of the shared record-set readers (A8-1), the
    derivation baseline Registry guard (R-B1), and the
    remaining active_pool_segment_ids reads (C leg).  The
    store-bound legs (coverage status on a persisted payload,
    the derivation entrance on a persisted baseline, the
    derivation-context container guard) are proven by the
    slice-2 DB probe."""

    # -- group 1: inner-member guards -------------------------

    def test_record_set_rejects_duplicate_keys(self):
        from engines.cmd_engine.write_set import _record_set
        with self.assertRaises(CmdContractError):
            _record_set([["a", 1], ["a", 2]], "x")
        # The wipe shape: a good baseline_records pair silently
        # overwritten by a later empty pair must fail closed,
        # exactly as _payload_mapping refuses duplicate keys.
        with self.assertRaises(CmdContractError):
            _record_set(
                [["baseline_records", [{"a": 1}]],
                 ["baseline_records", []]], "x")
        # Distinct keys still normalise.
        self.assertEqual(
            _record_set([["a", 1], ["b", 2]], "x"),
            {"a": 1, "b": 2})

    def _historical(self, sets):
        from engines.cmd_engine.write_set import _historical_entries
        return _historical_entries(
            {"baseline_payload":
             {"historical_identity_root_sets": sets}})

    def test_historical_entries_rejects_scalar_and_string_sets(self):
        for bad in (5, "ab", 1.5, True):
            with self.assertRaises(CmdContractError):
                self._historical(bad)

    def test_historical_entries_dict_form_root_guards(self):
        # roots=5 bare TypeError and roots="ab" silently split
        # into ('a', 'b') on the old shape; both fail closed
        # now, as do non-string elements and non-string
        # mainline keys.
        for bad in ({"ml-t": 5}, {"ml-t": "ab"},
                    {"ml-t": ["root-a", 5]},
                    {"ml-t": [["root-a"]]},
                    {5: ["root-a"]}):
            with self.assertRaises(CmdContractError):
                self._historical(bad)
        entries = self._historical({"ml-t": ["root-a", "root-b"]})
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["mainline_id"], "ml-t")
        self.assertEqual(
            entries[0]["canonical_member_root_ids"],
            ("root-a", "root-b"))

    def test_historical_entries_list_form_guards(self):
        good = {"mainline_id": "ml-t",
                "identity_cycle_id": "ml-t:cycle-1",
                "identity_status": "confirmed",
                "canonical_member_root_ids": ["root-a"],
                "source_ref": None, "source_digest": None}
        entries = self._historical([good])
        self.assertEqual(
            entries[0]["canonical_member_root_ids"], ("root-a",))
        missing = dict(good)
        del missing["canonical_member_root_ids"]
        with self.assertRaises(CmdContractError):
            self._historical([missing])
        no_mid = dict(good)
        del no_mid["mainline_id"]
        with self.assertRaises(CmdContractError):
            self._historical([no_mid])
        no_cycle = dict(good)
        del no_cycle["identity_cycle_id"]
        with self.assertRaises(CmdContractError):
            self._historical([no_cycle])
        for bad_entry in (5, "ab", ["mainline_id", "ml-t"]):
            with self.assertRaises(CmdContractError):
                self._historical([bad_entry])
        for bad_roots in (5, "ab", ["root-a", None]):
            bad = dict(good)
            bad["canonical_member_root_ids"] = bad_roots
            with self.assertRaises(CmdContractError):
                self._historical([bad])

    # -- group 2: derivation baseline Registry guard ----------

    def _registry_record(self, cycle="ml-t:cycle-1", **over):
        record = {
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": "ml-t",
            "canonical_subject_key": "root-t1",
            "identity_cycle_id": cycle,
            "identity_status": "confirmed",
            "is_live": True,
            "valid_from": "2026-12-16",
            "valid_to": None,
            "current_scope_version": "scope:ml-t:ml-t:cycle-1:v1"}
        record.update(over)
        return record

    def test_select_current_registry_record_rejects_mistyped_cycle(self):
        from engines.cmd_engine.write_set import (
            _select_current_registry_record)
        good = self._registry_record()
        self.assertIs(
            _select_current_registry_record(
                [good], mainline_id="ml-t"), good)
        missing = self._registry_record()
        del missing["identity_cycle_id"]
        bad_records = [
            missing,
            self._registry_record(cycle=["ml-t:cycle-1"]),
            self._registry_record(cycle={"x": 1}),
            self._registry_record(cycle=None),
            self._registry_record(cycle=5),
            self._registry_record(cycle=True),
            "garbage-record",
        ]
        for bad in bad_records:
            with self.assertRaises(CmdContractError):
                _select_current_registry_record(
                    [bad], mainline_id="ml-t")

    # -- group 3: active_pool_segment_ids remaining reads -----

    def test_derivation_exit_live_segment_id_guards(self):
        ctx = SpecDerivationTest._EXIT_CTX

        def derive(basis, ids):
            return derive_spec_derivation(
                "EXIT_LIVE",
                (("exit_basis_kind", basis),
                 ("active_pool_segment_ids", ids),
                 ("mainline_id", "ml-a"),
                 ("identity_cycle_id", "ml-a:cycle-1")),
                derivation_context=ctx)

        # Unhashable / non-string elements fail closed on both
        # basis legs (fix-round-9 choice: CmdContractError at
        # the derivation entrance, never a silent skip): no
        # bare TypeError at the segment_keys fetch on the
        # non-fade leg, no garbage-driven
        # INTERMEDIATE_STATE_REGISTRATION on the fade leg.
        for bad_ids in ((["seg-1"],), ({"seg-1": 1},), (123,),
                        (None,)):
            for basis in ("CONFIRMED_FORMAL_FADE",
                          "OWNER_APPROVED_NON_FADE"):
                with self.assertRaises(CmdContractError):
                    derive(basis, bad_ids)
        # Malformed containers fail closed: an int is not
        # iterable, a bare string would unpack into characters,
        # a mapping would iterate its keys.
        for bad_container in (5, "seg-1", {"seg-1": 1}):
            with self.assertRaises(CmdContractError):
                derive("CONFIRMED_FORMAL_FADE", bad_container)
        # A well-formed shape still derives the fade
        # intermediate registration.
        kinds = [s["object_kind"] for s in derive(
            "CONFIRMED_FORMAL_FADE", ("seg-1",))]
        self.assertIn("INTERMEDIATE_STATE_REGISTRATION", kinds)

    def test_planner_exit_live_segment_id_element_guard(self):
        from engines.cmd_engine.write_set import (
            Slice2Blocked, _plan_exit_live)
        state = {
            "registry": {"ml-a": {
                "record_kind": "REGISTRY_RECORD",
                "mainline_id": "ml-a",
                "identity_cycle_id": "ml-a:cycle-1",
                "is_live": True,
                "current_scope_version":
                    "scope:ml-a:ml-a:cycle-1:v1",
                "valid_from": "2026-12-17", "valid_to": None}},
            "scopes": {"ml-a": {
                "record_kind": "SCOPE_RECORD",
                "mainline_id": "ml-a",
                "identity_cycle_id": "ml-a:cycle-1",
                "scope_version": "scope:ml-a:ml-a:cycle-1:v1",
                "valid_from": "2026-12-17", "valid_to": None}},
            "fades": {}, "pool_segments": {}, "pool_exits": {}}

        def plan(ids):
            typed = {"mainline_id": "ml-a",
                     "exit_basis_kind": "OWNER_APPROVED_NON_FADE",
                     "active_pool_segment_ids": ids}
            return _plan_exit_live(
                {"typed": typed, "state": state,
                 "business_date": "2026-12-18"})

        # Unhashable / non-string elements are a malformed
        # payload (Slice2Blocked), never a bare TypeError from
        # set(declared).
        for bad_ids in ((["seg-1"],), ({"seg-1": 1},), (123,)):
            with self.assertRaises(Slice2Blocked) as caught:
                plan(bad_ids)
            self.assertEqual(
                caught.exception.failure_code,
                "PAYLOAD_FIELD_MALFORMED")
        # A well-formed but unknown id is a set mismatch, not a
        # malformed payload: the element guard must not
        # over-block string elements.
        with self.assertRaises(Slice2Blocked) as caught:
            plan(("seg-absent",))
        self.assertEqual(
            caught.exception.failure_code,
            "ACTIVE_POOL_SET_MISMATCH")


class FixRound10ResidualTest(unittest.TestCase):
    """Mira #15 comment 7867196537 (fix round 10): the three
    residual items of the ninth pre-review -- the historical
    entry cycle TYPE guard (list form), the Root-set
    non-empty guard, and the Scope identity-key guard inside
    the pairing body itself.  The store-bound derivation
    legs are proven by the slice-2 DB probe."""

    # -- item 1: historical entry cycle type guard -----------

    def _historical(self, sets):
        from engines.cmd_engine.write_set import _historical_entries
        return _historical_entries(
            {"baseline_payload":
             {"historical_identity_root_sets": sets}})

    def _good_entry(self, **over):
        entry = {"mainline_id": "ml-t",
                 "identity_cycle_id": "ml-t:cycle-1",
                 "identity_status": "confirmed",
                 "canonical_member_root_ids": ["root-a"],
                 "source_ref": None, "source_digest": None}
        entry.update(over)
        return entry

    def test_historical_list_entry_cycle_must_be_str(self):
        # Round 9 checked only the PRESENCE of identity_cycle_id
        # on a list-form entry, so None / 5 / True / list / dict
        # passed silently and could never match the RESTART
        # divergence guard's cycle equality -- a void entry's
        # divergence / void check against the confirmed record
        # was skipped whole.  The cycle must be a str, exactly
        # the Registry dual-str discipline.
        entries = self._historical([self._good_entry()])
        self.assertEqual(
            entries[0]["identity_cycle_id"], "ml-t:cycle-1")
        for bad_cycle in (None, 5, True, ["ml-t:cycle-1"],
                          {"cycle": 1}):
            with self.assertRaises(CmdContractError):
                self._historical(
                    [self._good_entry(
                        identity_cycle_id=bad_cycle)])

    # -- item 2: Root set non-empty guard --------------------

    def test_root_id_tuple_rejects_empty(self):
        from engines.cmd_engine.write_set import _root_id_tuple
        for empty in ([], ()):
            with self.assertRaises(CmdContractError):
                _root_id_tuple(empty, "a historical Root set")
        self.assertEqual(
            _root_id_tuple(["root-a"], "a historical Root set"),
            ("root-a",))

    def test_historical_entries_reject_empty_root_sets(self):
        # Both entry forms normalise through the one reader,
        # so an empty Root set fails closed in both: an empty
        # historical entry must never flip the UB-18 blocked
        # verdict (no historical source -> UNKNOWN_BLOCKED)
        # into a creatable NEW.
        with self.assertRaises(CmdContractError):
            self._historical({"ml-t": []})
        with self.assertRaises(CmdContractError):
            self._historical(
                [self._good_entry(canonical_member_root_ids=[])])
        entries = self._historical({"ml-t": ["root-a"]})
        self.assertEqual(
            entries[0]["canonical_member_root_ids"], ("root-a",))

    # -- item 3: pairing-body Scope identity guard -----------

    def _registry_body(self, **over):
        body = {
            "record_kind": "REGISTRY_RECORD", "mainline_id": "ml-t",
            "identity_cycle_id": "ml-t:cycle-1",
            "identity_status": "confirmed",
            "is_live": True,
            "current_scope_version": "scope:ml-t:ml-t:cycle-1:v1"}
        body.update(over)
        return body

    def _scope_record(self, cycle="ml-t:cycle-1",
                      version="scope:ml-t:ml-t:cycle-1:v1", **over):
        record = {
            "record_kind": "SCOPE_RECORD", "mainline_id": "ml-t",
            "identity_cycle_id": cycle, "scope_version": version}
        record.update(over)
        return record

    def _assert_plain_contract_error(self, fn):
        try:
            fn()
        except CmdContractError as exc:
            self.assertIs(type(exc), CmdContractError)
            return
        self.fail("expected a plain CmdContractError")

    def test_paired_scope_rejects_garbage_scope_records(self):
        # The pairing read only compared the Scope identity
        # keys for equality, so a garbage Scope record beside
        # a good one (cycle a list / missing, scope_version a
        # list) was silently ignored at the derivation
        # entrance while the reduction entrance refused the
        # same input outright.  The guard now lives in the
        # pairing body itself: every Scope record is
        # dict-checked and read through the same baseline
        # identity record guard as the reduction seeding.
        from engines.cmd_engine.write_set import _paired_scope_record
        live = self._registry_body()
        good = self._scope_record()
        missing = self._scope_record()
        del missing["identity_cycle_id"]
        garbage = [
            self._scope_record(cycle=["ml-t:cycle-1"]),
            self._scope_record(cycle={"cycle": 1}),
            self._scope_record(cycle=None),
            self._scope_record(version=["v1"]),
            self._scope_record(version=5),
            missing,
            "garbage-record",
            5,
        ]
        for bad in garbage:
            self._assert_plain_contract_error(
                lambda bad=bad: _paired_scope_record(
                    live, [good, bad], mainline_id="ml-t"))
            self._assert_plain_contract_error(
                lambda bad=bad: _paired_scope_record(
                    live, [bad], mainline_id="ml-t"))

    def test_paired_scope_legal_superseded_control(self):
        from engines.cmd_engine.write_set import (
            Slice2Blocked, _paired_scope_record)
        live = self._registry_body()
        current = self._scope_record()
        superseded = self._scope_record(
            cycle="ml-t:cycle-0",
            version="scope:ml-t:ml-t:cycle-0:v1")
        # A well-formed superseded Scope record passes the
        # guard untouched and never seeds as the current
        # Scope: the current record pairs exactly.
        self.assertIs(
            _paired_scope_record(
                live, [superseded, current], mainline_id="ml-t"),
            current)
        # A non-Live body with no Scope records pairs with
        # None; with only a superseded record present the
        # pre-existing pairing rule still fails closed with
        # Slice2Blocked -- the guard changes nothing for
        # well-formed records.
        dead = self._registry_body(is_live=False)
        self.assertIsNone(
            _paired_scope_record(dead, [], mainline_id="ml-t"))
        with self.assertRaises(Slice2Blocked):
            _paired_scope_record(
                dead, [superseded], mainline_id="ml-t")

    def test_paired_scope_rejects_non_dict_registry_body(self):
        from engines.cmd_engine.write_set import _paired_scope_record
        self._assert_plain_contract_error(
            lambda: _paired_scope_record(
                "garbage-body", [self._scope_record()],
                mainline_id="ml-t"))


class FixRound12ResidualTest(unittest.TestCase):
    """Mira #15 7868773414 (round 12): the enqueue conflict scan
    reads a PERSISTED theme Root set
    (queue_theme_registration.root_identity_refs).  The shape
    guard allows a legal EMPTY set (a non-ESTABLISH enqueue
    registers its theme with no Roots) and refuses only a value
    that is not a list / tuple of id strings at all -- a bare
    string (would unpack into one-letter roots) or a non-string
    element -- with a plain CmdContractError.  The non-empty
    _root_id_tuple must NOT be reused here.

    Fix round 13 correction (Mira #15 7869624138): None is NOT
    a legal persisted shape either -- the round-12 version of
    this guard special-cased None to the empty set, which let
    a JSON-null persisted Root set dissolve ROOT_CONFLICT
    exactly like the string tamper.  None has no legal
    persisted form (the sole production writer always writes
    list(...); a legal empty set persists as []), so None is
    refused by the same shape check, in its own split test
    below -- never folded into the empty-set allowance."""

    def _guard(self):
        from engines.cmd_engine.ledger_service import (
            _persisted_theme_root_set)
        return _persisted_theme_root_set

    def test_persisted_theme_roots_allow_empty(self):
        guard = self._guard()
        self.assertEqual(guard([]), ())
        self.assertEqual(guard(()), ())

    def test_persisted_theme_roots_reject_none(self):
        guard = self._guard()
        with self.assertRaises(CmdContractError) as caught:
            guard(None)
        self.assertIs(type(caught.exception), CmdContractError)

    def test_persisted_theme_roots_pass_legal_sets(self):
        guard = self._guard()
        self.assertEqual(guard(["root-a", "root-b"]),
                         ("root-a", "root-b"))
        self.assertEqual(guard(("root-a",)), ("root-a",))

    def test_persisted_theme_roots_reject_string(self):
        guard = self._guard()
        with self.assertRaises(CmdContractError) as caught:
            guard("root-a")
        self.assertIs(type(caught.exception), CmdContractError)

    def test_persisted_theme_roots_reject_non_string_elements(self):
        guard = self._guard()
        for bad in (["root-a", 5], ["root-a", None], [b"root-a"]):
            with self.assertRaises(CmdContractError) as caught:
                guard(bad)
            self.assertIs(type(caught.exception), CmdContractError)

    def test_persisted_theme_roots_reject_scalars(self):
        guard = self._guard()
        for bad in (123, 4.5, {"root-a": 1}, True):
            with self.assertRaises(CmdContractError) as caught:
                guard(bad)
            self.assertIs(type(caught.exception), CmdContractError)
