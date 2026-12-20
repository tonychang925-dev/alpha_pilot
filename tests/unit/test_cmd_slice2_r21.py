"""CMD slice-2 round-13 fix batch 8 -- unit counterexamples.

Covers, at pure-function level:
- item 3 (7886550728): Scope source-asset member fields of a
  malformed type (scalar int / bare string) fail with the
  SCOPE_SOURCE_ASSET_UNREADABLE code family at the digest and
  at both verification legs, never a bare TypeError and never
  a silently split string member set;
- item 2 of 7886681103: the six SS2.7.1 handover guards of
  _verify_fade_candidate_asset, item by item, plus the port
  absent / missing / raising conversions; the Scope leg's
  member / mapping / as-of mismatch codes and port raising
  conversion;
- item 1 evidence leg (7886550728): after an enumeration
  downgrade, a VERIFIED_ABSENT coverage item no longer cites
  the attested enumeration ref;
- Minor (7886681103): an unhashable record_kind and a
  non-string record key fail with CmdContractError, never a
  bare TypeError.

No stand-ins for the chain under test: every function called
here is the production function itself; the "port" arguments
are the functions' own declared dependency (a read port by
(ref, version)), exercised with fixed return values exactly
as the batch-7 unit tests exercised the digest layer.
"""

import unittest

from core.contracts.cmd import CmdContractError
from engines.cmd_engine.write_set import (
    Slice2Blocked, _build_snapshot_coverage,
    _validate_baseline_record_shapes,
    _verify_fade_candidate_asset, _verify_scope_source_asset,
    fade_candidate_content_digest, scope_asset_content_digest)

# _scope_asset_member_ids is new in batch 8 and is imported
# locally at its call site, so this file still collects on
# the baseline head and each case fails there on its own
# assertion (baseline-red discipline).

UTC8_ISO = "2026-12-16T23:59:59+08:00"


def _scope_asset(**overrides):
    asset = {
        "asset_ref": "asset:scope-r21",
        "version_ref": "v1",
        "member_root_ids": ["r1", "r2"],
        "member_stock_ids": ["s1"],
        "root_member_mapping_ref": "mapping:r21",
        "source_as_of": "2026-12-16T15:00:00+08:00",
        "source_cutoff_at": UTC8_ISO,
    }
    asset.update(overrides)
    return asset


def _scope_fields(asset, **overrides):
    fields = {
        "source_asset_ref": asset["asset_ref"],
        "source_version_ref": asset["version_ref"],
        "source_digest": scope_asset_content_digest(asset),
        "root_member_mapping_ref": asset[
            "root_member_mapping_ref"],
        "source_as_of": asset["source_as_of"],
        "source_cutoff_at": asset["source_cutoff_at"],
    }
    fields.update(overrides)
    return fields


def _fade_asset(**overrides):
    asset = {
        "asset_ref": "asset:fade-r21",
        "version_ref": "v1",
        "entry_kind": "E3_FADE_R1",
        "mainline_id": "ml-r21",
        "live_snapshot_version": "REGISTRY_LIVE_IDENTITY:v1",
        "scope_version": "scope:ml-r21:v1",
        "direct_candidate_eligible": True,
        "required_next_step": "HANDOVER_R1_CANDIDATE_TO_AP_R11B",
        "formal_fade_confirmed": False,
        "live_exit_applied": False,
    }
    asset.update(overrides)
    return asset


def _fade_ctx(asset):
    return {"fixed_asset_port": lambda ref, ver: asset}


def _fade_call(ctx, asset, **overrides):
    kwargs = {
        "candidate_asset_ref": "asset:fade-r21",
        "candidate_version_ref": "v1",
        "candidate_digest": fade_candidate_content_digest(asset),
        "mainline_id": "ml-r21",
        "live_snapshot_version": "REGISTRY_LIVE_IDENTITY:v1",
        "scope_version": "scope:ml-r21:v1",
    }
    kwargs.update(overrides)
    return _verify_fade_candidate_asset(ctx, **kwargs)


class ScopeMemberShapeTest(unittest.TestCase):
    """Item 3: member fields of a malformed type."""

    def test_digest_rejects_scalar_member_field(self):
        with self.assertRaises(CmdContractError) as caught:
            scope_asset_content_digest(
                _scope_asset(member_root_ids=123))
        self.assertIn("SCOPE_SOURCE_ASSET_UNREADABLE",
                      str(caught.exception))

    def test_digest_rejects_string_member_field(self):
        # "r1" must not be split into {'1', 'r'} and pass as
        # a two-member set.
        with self.assertRaises(CmdContractError) as caught:
            scope_asset_content_digest(
                _scope_asset(member_root_ids="r1"))
        self.assertIn("SCOPE_SOURCE_ASSET_UNREADABLE",
                      str(caught.exception))

    def test_digest_rejects_scalar_stock_field(self):
        with self.assertRaises(CmdContractError) as caught:
            scope_asset_content_digest(
                _scope_asset(member_stock_ids=42))
        self.assertIn("SCOPE_SOURCE_ASSET_UNREADABLE",
                      str(caught.exception))

    def test_member_ids_helper_accepts_absent_and_list(self):
        from engines.cmd_engine.write_set import (
            _scope_asset_member_ids)
        self.assertEqual(
            _scope_asset_member_ids({}, "member_root_ids"), ())
        self.assertEqual(
            _scope_asset_member_ids(
                {"member_root_ids": ["r2", "r1"]},
                "member_root_ids"),
            ("r1", "r2"))

    def test_command_leg_converts_member_malformation(self):
        asset = _scope_asset(member_root_ids=123)
        port = lambda ref, ver: asset  # noqa: E731
        with self.assertRaises(Slice2Blocked) as caught:
            _verify_scope_source_asset(
                port,
                source_fields=_scope_fields(
                    _scope_asset(), source_digest="0" * 64),
                roots=("r1", "r2"), stocks=("s1",))
        self.assertEqual(caught.exception.failure_code,
                         "SCOPE_SOURCE_ASSET_UNREADABLE")


class ScopeLegGuardsTest(unittest.TestCase):
    """7886681103 item 2, Scope leg: itemised negatives."""

    def _call(self, asset, fields=None, roots=("r1", "r2"),
              stocks=("s1",)):
        port = lambda ref, ver: asset  # noqa: E731
        return _verify_scope_source_asset(
            port,
            source_fields=fields or _scope_fields(asset),
            roots=roots, stocks=stocks)

    def test_clean_asset_passes(self):
        self._call(_scope_asset())

    def test_member_set_mismatch(self):
        asset = _scope_asset(member_root_ids=["r1", "r3"])
        with self.assertRaises(Slice2Blocked) as caught:
            self._call(asset)
        self.assertEqual(caught.exception.failure_code,
                         "SCOPE_SOURCE_ASSET_MEMBER_SET_MISMATCH")

    def test_mapping_mismatch(self):
        asset = _scope_asset()
        fields = _scope_fields(
            asset, root_member_mapping_ref="mapping:other")
        with self.assertRaises(Slice2Blocked) as caught:
            self._call(asset, fields=fields)
        self.assertEqual(caught.exception.failure_code,
                         "SCOPE_SOURCE_ASSET_MAPPING_MISMATCH")

    def test_asof_mismatch(self):
        asset = _scope_asset()
        fields = _scope_fields(
            asset, source_as_of="2026-12-15T15:00:00+08:00")
        with self.assertRaises(Slice2Blocked) as caught:
            self._call(asset, fields=fields)
        self.assertEqual(caught.exception.failure_code,
                         "SCOPE_SOURCE_ASSET_ASOF_MISMATCH")

    def test_port_absent_unverifiable(self):
        with self.assertRaises(Slice2Blocked) as caught:
            _verify_scope_source_asset(
                None, source_fields=_scope_fields(_scope_asset()),
                roots=("r1", "r2"), stocks=("s1",))
        self.assertEqual(caught.exception.failure_code,
                         "SCOPE_SOURCE_ASSET_UNVERIFIABLE")

    def test_port_missing_asset(self):
        port = lambda ref, ver: None  # noqa: E731
        with self.assertRaises(Slice2Blocked) as caught:
            _verify_scope_source_asset(
                port, source_fields=_scope_fields(_scope_asset()),
                roots=("r1", "r2"), stocks=("s1",))
        self.assertEqual(caught.exception.failure_code,
                         "SCOPE_SOURCE_ASSET_MISSING")

    def test_port_raising_converts_to_unreadable(self):
        def port(ref, ver):
            raise RuntimeError("store exploded")
        with self.assertRaises(Slice2Blocked) as caught:
            _verify_scope_source_asset(
                port, source_fields=_scope_fields(_scope_asset()),
                roots=("r1", "r2"), stocks=("s1",))
        self.assertEqual(caught.exception.failure_code,
                         "SCOPE_SOURCE_ASSET_UNREADABLE")


class FadeHandoverGuardsTest(unittest.TestCase):
    """7886681103 item 2: the six SS2.7.1 handover guards,
    item by item (deleting any one guard turns its test red),
    plus the port conversions."""

    def test_clean_candidate_passes(self):
        asset = _fade_asset()
        _fade_call(_fade_ctx(asset), asset)

    def test_guard1_entry_kind_not_r1(self):
        asset = _fade_asset(entry_kind="E3_FADE_R2")
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(_fade_ctx(asset), asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_CANDIDATE_ENTRY_KIND_NOT_R1")

    def test_guard2_not_directly_eligible(self):
        asset = _fade_asset(direct_candidate_eligible=False)
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(_fade_ctx(asset), asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_HANDOVER_GUARD_FAILED")
        self.assertIn("guard 2", caught.exception.detail_ref)

    def test_guard3_wrong_next_step(self):
        asset = _fade_asset(required_next_step="SOMETHING_ELSE")
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(_fade_ctx(asset), asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_HANDOVER_GUARD_FAILED")
        self.assertIn("guard 3", caught.exception.detail_ref)

    def test_guard4_fade_already_confirmed(self):
        asset = _fade_asset(formal_fade_confirmed=True)
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(_fade_ctx(asset), asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_HANDOVER_GUARD_FAILED")
        self.assertIn("guard 4", caught.exception.detail_ref)

    def test_guard4_exit_already_applied(self):
        asset = _fade_asset(live_exit_applied=True)
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(_fade_ctx(asset), asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_HANDOVER_GUARD_FAILED")
        self.assertIn("guard 4", caught.exception.detail_ref)

    def test_guard5_binding_mismatch(self):
        asset = _fade_asset(scope_version="scope:ml-r21:v2")
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(_fade_ctx(asset), asset)
        self.assertEqual(
            caught.exception.failure_code,
            "FADE_CANDIDATE_VERSION_BINDING_MISMATCH")

    def test_guard6_digest_mismatch(self):
        asset = _fade_asset()
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(_fade_ctx(asset), asset,
                       candidate_digest="0" * 64)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_CANDIDATE_DIGEST_MISMATCH")

    def test_port_absent_unverifiable(self):
        asset = _fade_asset()
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call({}, asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_CANDIDATE_ASSET_UNVERIFIABLE")

    def test_port_missing_asset(self):
        asset = _fade_asset()
        ctx = {"fixed_asset_port": lambda ref, ver: None}
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(ctx, asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_CANDIDATE_ASSET_MISSING")

    def test_port_raising_converts_to_unreadable(self):
        asset = _fade_asset()

        def port(ref, ver):
            raise RuntimeError("store exploded")
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call({"fixed_asset_port": port}, asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_CANDIDATE_ASSET_UNREADABLE")

    def test_asset_not_a_dict_unreadable(self):
        asset = _fade_asset()
        ctx = {"fixed_asset_port": lambda ref, ver: ["nope"]}
        with self.assertRaises(Slice2Blocked) as caught:
            _fade_call(ctx, asset)
        self.assertEqual(caught.exception.failure_code,
                         "FADE_CANDIDATE_ASSET_UNREADABLE")


class AbsentEvidenceAfterDowngradeTest(unittest.TestCase):
    """Item 1 evidence leg: an ABSENT item under a downgraded
    (UNKNOWN) enumeration must not cite the attested ref."""

    def _build(self, verified):
        return _build_snapshot_coverage(
            "FORMAL_FADE_CMD",
            universe_keys=[("ml-r21", "ml-r21:cycle-1")],
            records=[], historical_records=[],
            snapshot_version="FORMAL_FADE_CMD:v9",
            ledger_as_of_iso=UTC8_ISO,
            enumeration_verified=verified,
            enumeration_source_ref="attested:enum-ref-r21",
            unknown_reasons=None)

    def test_verified_enumeration_cites_attested_ref(self):
        enumeration, items, status, _ = self._build(True)
        self.assertEqual(enumeration["enumeration_status"],
                         "VERIFIED")
        self.assertEqual(items[0]["coverage_state"],
                         "VERIFIED_ABSENT")
        self.assertEqual(items[0]["evidence_refs"],
                         ["attested:enum-ref-r21"])

    def test_downgraded_enumeration_cites_section_version(self):
        enumeration, items, status, _ = self._build(False)
        self.assertEqual(enumeration["enumeration_status"],
                         "UNKNOWN")
        self.assertEqual(items[0]["coverage_state"],
                         "VERIFIED_ABSENT")
        self.assertEqual(items[0]["evidence_refs"],
                         ["FORMAL_FADE_CMD:v9"])
        self.assertNotIn("attested:enum-ref-r21",
                         items[0]["evidence_refs"])


class MalformedKindEntranceTest(unittest.TestCase):
    """7886681103 Minor: unhashable kind / non-string key."""

    def test_unhashable_record_kind_fails_coded(self):
        spec = {"records": [{"record_kind": ["ROLE_TENURE"]}]}
        with self.assertRaises(CmdContractError):
            _validate_baseline_record_shapes(
                "SAME_DAY_ROLE_AS_OF_T", spec,
                business_date="2026-12-17")

    def test_non_string_record_key_fails_coded(self):
        record = {"record_kind": "ROLE_TENURE", 7: "x"}
        spec = {"records": [record]}
        with self.assertRaises(CmdContractError):
            _validate_baseline_record_shapes(
                "SAME_DAY_ROLE_AS_OF_T", spec,
                business_date="2026-12-17")


if __name__ == "__main__":
    unittest.main()
