"""CMD slice-2 round-13 item 2 (S2-01) + item 3 (S2-02) tests.

S2-01 (Codex audit round 1, Blocker): the produced snapshot
envelope must carry the frozen SS2.2 coverage structure --
CoverageItem seven fields, CoverageEnumeration five fields,
coverage_status derivation, the records / historical_records /
same_day_role_changes split, one coverage item per enumerated
object key built from the SS2.2.4 full universe (ABSENT objects
enumerated, never reverse-derived from the records present), and
a write-side structural validator with the G09/G10 guard
discipline.  Pure value inputs only (no doubles at any layer);
the end-to-end legs live in runtime/cmd_slice2_probe.py.

S2-02 (this-slice small fix): post-commit readback records are
PRODUCED output legs, not formal verification -- they must carry
an explicit leg marker and formal_verification_status NOT_RUN.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    UnifiedFormalRecordHeader,
    build_readback_record,
)
from engines.cmd_engine.write_set import (
    _build_snapshot_coverage,
    _record_object_key,
    _section_for_domain,
    _validate_snapshot_coverage,
)

VERSION = "FORMAL_FADE_CMD:v3"
AS_OF = "2026-12-18T01:25:00+00:00"
ENUM_REF = "snapshot-reduction:FORMAL_FADE_CMD:2026-12-18T01:25:00+00:00"

_CMD_TS = datetime(2026, 12, 18, 1, 20, tzinfo=timezone.utc)


def _cmd_hdr(record_source: str, ts: datetime = _CMD_TS) -> dict:
    return UnifiedFormalRecordHeader.for_cmd(
        origin_command_id="cmd-s201-1",
        origin_approval_ref="app-s201-1",
        origin_cmd_applied_at=ts,
        last_change_command_id="cmd-s201-1",
        last_change_approval_ref="app-s201-1",
        last_change_cmd_applied_at=ts,
        record_source=record_source,
    ).to_json_dict()


FADE = {
    "record_kind": "FADE_CONFIRMATION_EVENT",
    "fade_event_id": "fade-1",
    "mainline_id": "ml-1",
    "identity_cycle_id": "cyc-1",
    "business_effective_date": "2026-12-18",
    "candidate_asset_ref": "fade-r1-asset-1",
    "candidate_version_ref": "r1-v1",
    "candidate_digest": "a" * 64,
    "candidate_live_snapshot_version":
        "REGISTRY_LIVE_IDENTITY:v1",
    "candidate_scope_version": "scope:ml-1:cyc-1:v1",
    "evidence_refs": ["ev-fade"],
    **_cmd_hdr("CMD_FADE_CONFIRMATION"),
}
EXIT_CONFIRMED = {
    "record_kind": "LIVE_EXIT_EVENT",
    "live_exit_event_id": "lexit-1",
    "mainline_id": "ml-1",
    "identity_cycle_id": "cyc-1",
    "business_effective_date": "2026-12-18",
    "exit_basis_kind": "CONFIRMED_FORMAL_FADE",
    "related_fade_event_ref": "fade-1",
    "evidence_refs": ["ev-exit"],
    **_cmd_hdr("CMD_LIVE_EXIT"),
}


def _fade_coverage(records, universe):
    return _build_snapshot_coverage(
        "FORMAL_FADE_CMD", universe_keys=universe, records=records,
        historical_records=(), snapshot_version=VERSION,
        ledger_as_of_iso=AS_OF, enumeration_verified=True,
        enumeration_source_ref=ENUM_REF)


class CoverageBuildTest(unittest.TestCase):
    def test_fade_and_exit_share_one_coverage_item(self):
        # SS2.2.3: a fade confirmation and its exit are ONE
        # coverage object (mainline_id, identity_cycle_id); the
        # round-12 envelope emitted two items with the same key.
        enumeration, items, status, legal_empty = _fade_coverage(
            [FADE, EXIT_CONFIRMED], [("ml-1", "cyc-1")])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["coverage_state"], "VERIFIED_PRESENT")
        self.assertEqual(
            list(items[0]["object_key"]["components"]),
            ["ml-1", "cyc-1"])
        self.assertEqual(items[0]["object_key"]["domain"],
                         "FORMAL_FADE_CMD")
        self.assertEqual(status, "VERIFIED")
        self.assertIs(legal_empty, False)
        self.assertEqual(
            [list(k["components"])
             for k in enumeration["enumerated_object_keys"]],
            [["ml-1", "cyc-1"]])

    def test_item_and_enumeration_field_sets_are_frozen(self):
        enumeration, items, _s, _e = _fade_coverage(
            [FADE], [("ml-1", "cyc-1")])
        self.assertEqual(
            set(items[0]),
            {"object_key", "coverage_state", "source_snapshot_ref",
             "source_digest", "evidence_refs", "reason_code",
             "observed_at"})
        self.assertEqual(
            set(enumeration),
            {"enumeration_status", "enumeration_source_ref",
             "enumeration_source_digest", "enumerated_object_keys",
             "enumeration_is_empty"})
        item = items[0]
        self.assertEqual(item["source_snapshot_ref"], VERSION)
        self.assertEqual(len(item["source_digest"]), 64)
        self.assertTrue(item["evidence_refs"])
        self.assertIsNone(item["reason_code"])
        self.assertEqual(item["observed_at"], AS_OF)
        self.assertEqual(enumeration["enumeration_status"], "VERIFIED")
        self.assertEqual(enumeration["enumeration_source_ref"],
                         ENUM_REF)
        self.assertEqual(len(enumeration["enumeration_source_digest"]),
                         64)
        self.assertIs(enumeration["enumeration_is_empty"], False)

    def test_absent_objects_are_enumerated(self):
        # SS2.2.4: the FORMAL_FADE_CMD universe is every cycle;
        # a cycle with no fade/exit event is VERIFIED_ABSENT and
        # must appear in the enumeration and the items -- the
        # round-12 envelope never enumerated it at all.
        enumeration, items, status, legal_empty = _fade_coverage(
            [FADE], [("ml-1", "cyc-1"), ("ml-2", "cyc-9")])
        self.assertEqual(len(items), 2)
        absent = [i for i in items
                  if i["coverage_state"] == "VERIFIED_ABSENT"]
        self.assertEqual(len(absent), 1)
        self.assertEqual(
            list(absent[0]["object_key"]["components"]),
            ["ml-2", "cyc-9"])
        self.assertTrue(absent[0]["evidence_refs"])
        self.assertEqual(len(absent[0]["source_digest"]), 64)
        self.assertEqual(status, "VERIFIED")
        self.assertIs(legal_empty, False)

    def test_all_absent_is_verified_legal_empty(self):
        _en, items, status, legal_empty = _fade_coverage(
            [], [("ml-2", "cyc-9")])
        self.assertTrue(
            all(i["coverage_state"] == "VERIFIED_ABSENT"
                for i in items))
        self.assertEqual(status, "VERIFIED")
        self.assertIs(legal_empty, True)

    def test_unverified_enumeration_never_yields_verified(self):
        enumeration, items, status, legal_empty = \
            _build_snapshot_coverage(
                "FORMAL_FADE_CMD", universe_keys=(), records=[],
                historical_records=(), snapshot_version=VERSION,
                ledger_as_of_iso=AS_OF, enumeration_verified=False,
                enumeration_source_ref=None)
        self.assertEqual(enumeration["enumeration_status"], "UNKNOWN")
        self.assertEqual(items, [])
        self.assertEqual(status, "UNKNOWN")
        self.assertIsNone(legal_empty)


class CoverageValidatorTest(unittest.TestCase):
    def _valid(self):
        enumeration, items, status, legal_empty = _fade_coverage(
            [FADE, EXIT_CONFIRMED], [("ml-1", "cyc-1")])
        return enumeration, items, status, legal_empty

    def _validate(self, enumeration, items, records,
                  status="VERIFIED", legal_empty=False,
                  historical=(), changes=()):
        return _validate_snapshot_coverage(
            "FORMAL_FADE_CMD", enumeration=enumeration, items=items,
            records=records, historical_records=historical,
            same_day_role_changes=changes, coverage_status=status,
            is_verified_legal_empty=legal_empty)

    def test_valid_envelope_passes(self):
        enumeration, items, status, legal_empty = self._valid()
        self._validate(enumeration, items, [FADE, EXIT_CONFIRMED],
                       status=status, legal_empty=legal_empty)

    def test_duplicate_item_key_refused(self):
        enumeration, items, _s, _e = self._valid()
        with self.assertRaises(CmdContractError):
            self._validate(enumeration, items + items,
                           [FADE, EXIT_CONFIRMED])

    def test_item_missing_field_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0])]
        del broken[0]["source_digest"]
        with self.assertRaises(CmdContractError):
            self._validate(enumeration, broken,
                           [FADE, EXIT_CONFIRMED])

    def test_verified_item_without_evidence_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0], evidence_refs=())]
        with self.assertRaises(CmdContractError):
            self._validate(enumeration, broken,
                           [FADE, EXIT_CONFIRMED])

    def test_confirmed_exit_without_fade_refused(self):
        # SS2.2.3 closed combination: a CONFIRMED_FORMAL_FADE
        # exit may not stand alone for its cycle.
        enumeration, items, _s, _e = _fade_coverage(
            [EXIT_CONFIRMED], [("ml-1", "cyc-1")])
        with self.assertRaises(CmdContractError):
            self._validate(enumeration, items, [EXIT_CONFIRMED])

    def test_historical_records_refused_outside_role_domains(self):
        enumeration, items, _s, _e = self._valid()
        tenure = {
            "record_kind": "ROLE_TENURE", "role_record_id": "rr-1",
            "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
            "role_type": "FORMAL_LEADER",
            "valid_to": "2026-12-17"}
        with self.assertRaises(CmdContractError):
            self._validate(enumeration, items,
                           [FADE, EXIT_CONFIRMED],
                           historical=[tenure])

    def test_item_key_set_must_match_enumeration(self):
        enumeration, items, _s, _e = self._valid()
        wider = dict(enumeration)
        wider["enumerated_object_keys"] = list(
            enumeration["enumerated_object_keys"]) + [
                {"domain": "FORMAL_FADE_CMD",
                 "components": ["ml-9", "cyc-9"]}]
        with self.assertRaises(CmdContractError):
            self._validate(wider, items, [FADE, EXIT_CONFIRMED])


class SectionReductionTest(unittest.TestCase):
    def _state(self):
        return {
            "registry": {"ml-1": {
                "record_kind": "REGISTRY_RECORD",
                "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
                "is_live": True}},
            "scopes": {},
            "fades": {("ml-1", "cyc-1"): dict(FADE)},
            "exits": {("ml-1", "cyc-1"): dict(EXIT_CONFIRMED)},
            "annotations": {},
            "tenures": {
                "rr-active": {
                    "record_kind": "ROLE_TENURE",
                    "role_record_id": "rr-active",
                    "mainline_id": "ml-1",
                    "identity_cycle_id": "cyc-1",
                    "role_type": "FORMAL_LEADER", "valid_to": None,
                    **_cmd_hdr(
                        "CMD_ROLE",
                        datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc)),
                },
                "rr-ended": {
                    "record_kind": "ROLE_TENURE",
                    "role_record_id": "rr-ended",
                    "mainline_id": "ml-1",
                    "identity_cycle_id": "cyc-1",
                    "role_type": "FORMAL_LEADER",
                    "valid_to": "2026-12-17",
                    **_cmd_hdr(
                        "CMD_ROLE",
                        datetime(2026, 12, 17, 2, 0, tzinfo=timezone.utc)),
                }},
            "tenure_versions": [],
            "change_events": [{
                "record_kind": "ROLE_CHANGE_EVENT",
                "role_change_event_id": "chg-1",
                "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
                "role_type": "FORMAL_LEADER",
                "business_effective_date": "2026-12-18",
                **_cmd_hdr(
                    "CMD_ROLE_CHANGE",
                    datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc)),
            }],
            "pool_segments": {}, "pool_exits": {}, "event_ids": [],
        }

    def test_same_day_role_records_are_active_tenures_only(self):
        # SS2.2.3: SAME_DAY records are the active FormalRoleTenure
        # set; ended tenures go to historical_records and the
        # CMD_ROLE_CHANGE event goes to same_day_role_changes --
        # the round-12 reduction put the change event itself into
        # records (wrong record type).
        section = _section_for_domain(
            self._state(), "SAME_DAY_ROLE_AS_OF_T", "2026-12-18")
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-active"])
        self.assertEqual(
            [b["role_record_id"]
             for b in section["historical_records"]],
            ["rr-ended"])
        self.assertEqual(
            [b["role_change_event_id"]
             for b in section["same_day_role_changes"]],
            ["chg-1"])
        self.assertIn(("ml-1", "cyc-1", "FORMAL_LEADER"),
                      section["universe_keys"])
        self.assertIn(("ml-1", "cyc-1", "FORMAL_ZHONGJUN"),
                      section["universe_keys"])

    def test_fade_section_universe_covers_all_cycles(self):
        section = _section_for_domain(
            self._state(), "FORMAL_FADE_CMD", "2026-12-18")
        self.assertEqual(section["universe_keys"],
                         [("ml-1", "cyc-1")])
        self.assertEqual(
            sorted(b["record_kind"] for b in section["records"]),
            ["FADE_CONFIRMATION_EVENT", "LIVE_EXIT_EVENT"])
        self.assertEqual(
            _record_object_key(section["records"][0]),
            ("ml-1", "cyc-1"))


class ReadbackLegMarkerTest(unittest.TestCase):
    def test_readback_record_carries_output_leg_marker(self):
        # S2-02: a post-commit readback record is a produced
        # output leg; without a consumer identity it must never
        # be confusable with a formal verification verdict.
        record = build_readback_record(
            command_id="cmd-1", command_kind="CONFIRM_FADE",
            produced_snapshot_domains=("FORMAL_FADE_CMD",),
            snapshot_digests={"FORMAL_FADE_CMD": "a" * 64},
            recomputed_digests={"FORMAL_FADE_CMD": "a" * 64},
            ledger_event_refs=("dev-1",),
            reduction_preview_digest="b" * 64,
            cmd_applied_at=datetime(2026, 12, 19,
                                    tzinfo=timezone.utc))
        self.assertEqual(record["leg_marker"], "PRODUCED_OUTPUT_LEG")
        self.assertEqual(record["formal_verification_status"],
                         "NOT_RUN")


if __name__ == "__main__":
    unittest.main()
