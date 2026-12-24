"""CMD slice-2 round-13 pre-review residuals R1-R4 (Mira #15
comment 7879519989): the S2-01 coverage envelope passed items
1/3/4 but kept four residual defects, each pinned here by a
counter-example that is red on head b46a1371 and green after the
fix.

R1  enumeration must never be reverse-derived from the records
    present (SS2.2.2); an UNVERIFIED enumeration still enumerates
    the checked universe subset with per-item states (SS2.2.3
    C6), so a records-empty / historical-only legal shape is not
    refused.
R2  the persisted envelope must carry the full SS2.3.1 field set
    (asserted end-to-end in the probe; the digest key set is
    asserted here against the frozen 28-key list).
R3  the write-side coverage validator is a closed, format-strict
    guard: extra fields, implicit "latest" refs, non-hex digests,
    unparseable / naive / post-cutoff observed_at, unsorted or
    duplicated evidence, non-bool enumeration_is_empty, UNKNOWN
    items or enumerations carrying fabricated sources, key-set
    mismatch under UNKNOWN, and reason codes without a matching
    Diagnostic are all refused.
R4  universe calibres per SS2.2.4: PRIOR_ROLE reads the T-1
    companion (not the current Live set) and reconstructs T-1
    tenure activity; SAME_DAY changes are selected by their
    APPLIED date, not business_effective_date; the FADE universe
    covers every identity-ledger cycle including eventless
    historical cycles; a live mainline without a ScopeRecord is
    UNKNOWN, never legitimised VERIFIED_ABSENT; historical
    tenures must actually have ended by the section date.

Pure value inputs only (no doubles at any layer); the producer /
envelope legs live in runtime/cmd_slice2_probe.py.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    UnifiedFormalRecordHeader,
)
from engines.cmd_engine.write_set import (
    Slice2Blocked,
    _build_snapshot_coverage,
    _section_for_domain,
    _validate_snapshot_coverage,
)

VERSION = "FORMAL_FADE_CMD:v3"
AS_OF = "2026-12-18T01:25:00+00:00"
ENUM_REF = "snapshot-reduction:FORMAL_FADE_CMD:2026-12-18T01:25:00+00:00"

FADE = {
    "record_kind": "FADE_CONFIRMATION_EVENT",
    "fade_event_id": "fade-1",
    "mainline_id": "ml-1",
    "identity_cycle_id": "cyc-1",
}
EXIT_CONFIRMED = {
    "record_kind": "LIVE_EXIT_EVENT",
    "live_exit_event_id": "lexit-1",
    "mainline_id": "ml-1",
    "identity_cycle_id": "cyc-1",
    "exit_basis_kind": "CONFIRMED_FORMAL_FADE",
    "related_fade_event_ref": "fade-1",
}


def _fade_coverage(records, universe, verified=True):
    return _build_snapshot_coverage(
        "FORMAL_FADE_CMD", universe_keys=universe, records=records,
        historical_records=(), snapshot_version=VERSION,
        ledger_as_of_iso=AS_OF, enumeration_verified=verified,
        enumeration_source_ref=ENUM_REF if verified else None)


def _validate(enumeration, items, records, status="VERIFIED",
              legal_empty=False, historical=(), changes=(),
              **kwargs):
    return _validate_snapshot_coverage(
        "FORMAL_FADE_CMD", enumeration=enumeration, items=items,
        records=records, historical_records=historical,
        same_day_role_changes=changes, coverage_status=status,
        is_verified_legal_empty=legal_empty, **kwargs)


class EnumerationNotReverseDerivedTest(unittest.TestCase):
    """R1: SS2.2.2 forbids deriving VERIFIED from the records
    present; symmetrically, an UNVERIFIED enumeration must still
    enumerate the checked universe (SS2.2.3 C6) instead of
    dropping every item."""

    def test_unverified_enumeration_still_enumerates_universe(self):
        enumeration, items, status, legal_empty = _fade_coverage(
            [FADE], [("ml-1", "cyc-1"), ("ml-2", "cyc-9")],
            verified=False)
        self.assertEqual(enumeration["enumeration_status"],
                         "UNKNOWN")
        self.assertIsNone(enumeration["enumeration_source_ref"])
        self.assertIsNone(
            enumeration["enumeration_source_digest"])
        self.assertEqual(
            [list(k["components"])
             for k in enumeration["enumerated_object_keys"]],
            [["ml-1", "cyc-1"], ["ml-2", "cyc-9"]])
        self.assertIs(enumeration["enumeration_is_empty"], False)
        self.assertEqual(len(items), 2)
        states = {tuple(i["object_key"]["components"]):
                  i["coverage_state"] for i in items}
        self.assertEqual(states[("ml-1", "cyc-1")],
                         "VERIFIED_PRESENT")
        self.assertEqual(states[("ml-2", "cyc-9")],
                         "VERIFIED_ABSENT")
        self.assertEqual(status, "UNKNOWN")
        self.assertIsNone(legal_empty)

    def test_records_empty_historical_only_shape_not_refused(self):
        # SS2.2.3 C2/C6: a role slot whose tenures have all ended
        # (records empty, historical_records non-empty) is a
        # legal shape; with an UNVERIFIED enumeration it must
        # validate as UNKNOWN coverage, never be refused for
        # carrying uncovered historical records.
        ended = {
            "record_kind": "ROLE_TENURE", "role_record_id": "rr-old",
            "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
            "role_type": "FORMAL_LEADER",
            # Round-13 fix batch 7 (R2-01 item 2): completed
            # to the SS2.9 full body form -- the shape claim of
            # this test (records empty + historical non-empty
            # is legal) is unchanged; only the fixture body
            # now carries the full design field set the
            # write-side closed key set requires.
            "stock_id": "stk-rr-old",
            "valid_from": "2026-12-10", "valid_to": "2026-12-16",
            "effective_from": "2026-12-10",
            "revoked_or_replaced_trade_date": None,
            "revoked_cmd_applied_at": None,
            "ended_trade_date": None,
            "ended_cmd_applied_at": None,
            **UnifiedFormalRecordHeader.for_cmd(
                origin_command_id="cmd-r14-1",
                origin_approval_ref="app-r14-1",
                origin_cmd_applied_at=datetime(
                    2026, 12, 10, 2, 0, tzinfo=timezone.utc),
                last_change_command_id="cmd-r14-2",
                last_change_approval_ref="app-r14-2",
                last_change_cmd_applied_at=datetime(
                    2026, 12, 16, 2, 0, tzinfo=timezone.utc),
                record_source="CMD_ROLE",
            ).to_json_dict(),
        }
        enumeration, items, status, legal_empty = \
            _build_snapshot_coverage(
                "PRIOR_ROLE_T_MINUS_1",
                universe_keys=[("ml-1", "cyc-1", "FORMAL_LEADER")],
                records=[], historical_records=[ended],
                snapshot_version="PRIOR_ROLE_T_MINUS_1:v2",
                ledger_as_of_iso=AS_OF, enumeration_verified=False,
                enumeration_source_ref=None)
        self.assertEqual(status, "UNKNOWN")
        self.assertIsNone(legal_empty)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["coverage_state"],
                         "VERIFIED_ABSENT")
        # Batch 3 (Mira #15 comment 7881476248, supplementary
        # group 4): historical_records without any guard date
        # are now refused outright -- the guard may not be
        # skipped -- so the call carries the section date of
        # the T-1 frame the shape belongs to; the shape claim
        # itself (records empty + historical non-empty is
        # legal, UNKNOWN coverage) is unchanged.
        _validate_snapshot_coverage(
            "PRIOR_ROLE_T_MINUS_1", enumeration=enumeration,
            items=items, records=[],
            historical_records=[ended], same_day_role_changes=[],
            coverage_status=status,
            is_verified_legal_empty=legal_empty,
            section_date="2026-12-17")


class ValidatorHardeningTest(unittest.TestCase):
    """R3: every bypass Mira verified by hand must be refused."""

    def _valid(self):
        return _fade_coverage([FADE, EXIT_CONFIRMED],
                              [("ml-1", "cyc-1")])

    def test_extra_item_field_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0], unexpected="x")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_extra_enumeration_field_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = dict(enumeration, unexpected="x")
        with self.assertRaises(CmdContractError):
            _validate(broken, items, [FADE, EXIT_CONFIRMED])

    def test_item_latest_source_ref_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0], source_snapshot_ref="latest")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_enumeration_latest_source_ref_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = dict(enumeration, enumeration_source_ref="latest")
        with self.assertRaises(CmdContractError):
            _validate(broken, items, [FADE, EXIT_CONFIRMED])

    def test_non_hex_digest_refused(self):
        enumeration, items, _s, _e = self._valid()
        for bad in ("g" * 64, "A" * 64, "ab" * 10):
            broken = [dict(items[0], source_digest=bad)]
            with self.assertRaises(CmdContractError):
                _validate(enumeration, broken,
                          [FADE, EXIT_CONFIRMED])

    def test_garbage_observed_at_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0], observed_at="not-a-date")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_naive_observed_at_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0],
                       observed_at="2026-12-18T01:25:00")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_observed_at_after_cutoff_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0],
                       observed_at="2026-12-19T01:25:00+00:00")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED],
                      cutoff_at=AS_OF)

    def test_unsorted_or_duplicated_evidence_refused(self):
        enumeration, items, _s, _e = self._valid()
        for bad in (["b-ref", "a-ref"], ["a-ref", "a-ref"]):
            broken = [dict(items[0], evidence_refs=list(bad))]
            with self.assertRaises(CmdContractError):
                _validate(enumeration, broken,
                          [FADE, EXIT_CONFIRMED])

    def test_enumeration_is_empty_must_be_exact_bool(self):
        enumeration, items, _s, _e = self._valid()
        broken = dict(enumeration, enumeration_is_empty=0)
        with self.assertRaises(CmdContractError):
            _validate(broken, items, [FADE, EXIT_CONFIRMED])
        empty_enum, empty_items, status, legal_empty = \
            _fade_coverage([], [])
        broken = dict(empty_enum, enumeration_is_empty=1)
        with self.assertRaises(CmdContractError):
            _validate(broken, empty_items, [], status=status,
                      legal_empty=legal_empty)

    def _unknown_pair(self):
        enumeration = {
            "enumeration_status": "UNKNOWN",
            "enumeration_source_ref": None,
            "enumeration_source_digest": None,
            "enumerated_object_keys": [
                {"domain": "FORMAL_FADE_CMD",
                 "components": ["ml-1", "cyc-1"]}],
            "enumeration_is_empty": False,
        }
        item = {
            "object_key": {"domain": "FORMAL_FADE_CMD",
                           "components": ["ml-1", "cyc-1"]},
            "coverage_state": "UNKNOWN",
            "source_snapshot_ref": None,
            "source_digest": None,
            "evidence_refs": [],
            "reason_code": "ENUMERATION_UNVERIFIED",
            "observed_at": None,
        }
        return enumeration, [item]

    def test_unknown_item_with_fabricated_source_refused(self):
        enumeration, items = self._unknown_pair()
        for field, value in (
                ("source_snapshot_ref", VERSION),
                ("source_digest", "a" * 64),
                ("evidence_refs", ["evidence-1"])):
            broken = [dict(items[0], **{field: value})]
            with self.assertRaises(CmdContractError):
                _validate(enumeration, broken, [], status="UNKNOWN",
                          legal_empty=None)

    def test_unknown_enumeration_with_fabricated_source_refused(self):
        enumeration, items = self._unknown_pair()
        for field, value in (
                ("enumeration_source_ref", ENUM_REF),
                ("enumeration_source_digest", "a" * 64)):
            broken = dict(enumeration, **{field: value})
            with self.assertRaises(CmdContractError):
                _validate(broken, items, [], status="UNKNOWN",
                          legal_empty=None)

    def test_unknown_enumeration_key_mismatch_refused(self):
        enumeration, items = self._unknown_pair()
        broken = [dict(items[0], object_key={
            "domain": "FORMAL_FADE_CMD",
            "components": ["ml-9", "cyc-9"]})]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [], status="UNKNOWN",
                      legal_empty=None)

    def test_reason_code_without_diagnostic_refused(self):
        enumeration, items = self._unknown_pair()
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status="UNKNOWN",
                      legal_empty=None, diagnostics=())
        # ... and passes once the Diagnostic is supplied.
        diagnostic = {
            "code": "ENUMERATION_UNVERIFIED",
            "message": "enumeration could not be verified",
            "field": None, "key": ("ml-1", "cyc-1")}
        _validate(enumeration, items, [], status="UNKNOWN",
                  legal_empty=None, diagnostics=(diagnostic,))


def _registry_body(mid, cycle, valid_from, valid_to, is_live):
    return {
        "record_kind": "REGISTRY_RECORD", "mainline_id": mid,
        "identity_cycle_id": cycle, "valid_from": valid_from,
        "valid_to": valid_to, "is_live": is_live,
    }


def _tenure(rid, mid, cycle, role, valid_from, valid_to,
            revoked_at=None, ended_at=None):
    return {
        "record_kind": "ROLE_TENURE", "role_record_id": rid,
        "mainline_id": mid, "identity_cycle_id": cycle, "role_type": role,
        "valid_from": valid_from, "valid_to": valid_to,
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": revoked_at,
        "ended_trade_date": None, "ended_cmd_applied_at": ended_at,
    }


class SectionCalibreTest(unittest.TestCase):
    """R4: SS2.2.4 universe calibres."""

    def _base_state(self):
        return {
            "registry": {}, "scopes": {}, "fades": {}, "exits": {},
            "annotations": {}, "tenures": {}, "tenure_versions": [],
            "change_events": [], "change_applied_at": {},
            "pool_segments": {}, "pool_exits": {}, "event_ids": [],
            "registry_versions": [],
        }

    def test_same_day_changes_selected_by_applied_date(self):
        # SS2.9.5: same_day_role_changes collects the events
        # APPLIED in the producing cycle (UTC+8 local date of
        # the ledger applied stamp == the producing
        # transaction's applied day, which in same-day
        # production is the trade_date), including
        # backdated-business-date events; an event applied on a
        # later day is not in this section even when its
        # business date matches.
        state = self._base_state()
        state["registry"] = {"ml-1": _registry_body(
            "ml-1", "cyc-1", "2026-12-01", None, True)}
        backdated = {
            "record_kind": "ROLE_CHANGE_EVENT",
            "role_change_event_id": "chg-backdated",
            "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
            "role_type": "FORMAL_LEADER",
            "business_effective_date": "2026-12-17",
            **UnifiedFormalRecordHeader.for_cmd(
                origin_command_id="cmd-r14-b",
                origin_approval_ref="app-r14-b",
                origin_cmd_applied_at=datetime(
                    2026, 12, 18, 3, 0, tzinfo=timezone.utc),
                last_change_command_id="cmd-r14-b",
                last_change_approval_ref="app-r14-b",
                last_change_cmd_applied_at=datetime(
                    2026, 12, 18, 3, 0, tzinfo=timezone.utc),
                record_source="CMD_ROLE_CHANGE",
            ).to_json_dict(),
        }
        not_yet = {
            "record_kind": "ROLE_CHANGE_EVENT",
            "role_change_event_id": "chg-not-yet",
            "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
            "role_type": "FORMAL_LEADER",
            "business_effective_date": "2026-12-18",
            **UnifiedFormalRecordHeader.for_cmd(
                origin_command_id="cmd-r14-n",
                origin_approval_ref="app-r14-n",
                origin_cmd_applied_at=datetime(
                    2026, 12, 18, 17, 0, tzinfo=timezone.utc),
                last_change_command_id="cmd-r14-n",
                last_change_approval_ref="app-r14-n",
                last_change_cmd_applied_at=datetime(
                    2026, 12, 18, 17, 0, tzinfo=timezone.utc),
                record_source="CMD_ROLE_CHANGE",
            ).to_json_dict(),
        }
        state["change_events"] = [backdated, not_yet]
        section = _section_for_domain(
            state, "SAME_DAY_ROLE_AS_OF_T", "2026-12-18",
            as_of_date="2026-12-18")
        self.assertEqual(
            [b["role_change_event_id"]
             for b in section["same_day_role_changes"]],
            ["chg-backdated"])

    def test_prior_universe_and_records_use_t_minus_1_companion(self):
        # SS2.2.4: the PRIOR universe is the T-1 companion live
        # set x two slots.  ml-3 exited effective 2026-12-18, so
        # it was live at T-1 (2026-12-17) although it is not live
        # now; ml-1's cycle-2 only starts today, so neither ml-1
        # cycle was live at T-1 (cycle-1 exited effective
        # 2026-12-17).  A tenure replaced today (old segment
        # valid_to = T-1, replaced stamp today) was the active
        # T-1 tenure and belongs in PRIOR records.
        state = self._base_state()
        _reg_hdr = UnifiedFormalRecordHeader.for_baseline(
            baseline_source_ref="asset-reg-r14",
            baseline_source_digest="a" * 64,
            initialization_manifest_ref="init-r14",
            record_source="CMD_IDENTITY",
        ).to_json_dict()
        bodies = [
            {**_registry_body("ml-1", "cyc-1", "2026-12-01",
                              "2026-12-17", False), **_reg_hdr},
            {**_registry_body("ml-1", "cyc-2", "2026-12-18", None, True),
             **_reg_hdr},
            {**_registry_body("ml-2", "cyc-1", "2026-12-01", None, True),
             **_reg_hdr},
            {**_registry_body("ml-3", "cyc-1", "2026-12-01",
                              "2026-12-18", False), **_reg_hdr},
        ]
        state["registry_versions"] = bodies
        state["registry"] = {"ml-1": bodies[1], "ml-2": bodies[2]}
        _t10 = datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)
        _t16 = datetime(2026, 12, 16, 2, 0, tzinfo=timezone.utc)
        _t18 = datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc)
        replaced_old = {
            **_tenure(
                "rr-ml2-old", "ml-2", "cyc-1", "FORMAL_LEADER",
                "2026-12-05", "2026-12-17",
                revoked_at="2026-12-18T02:00:00+00:00"),
            **UnifiedFormalRecordHeader.for_cmd(
                origin_command_id="cmd-r14-a",
                origin_approval_ref="app-r14-a",
                origin_cmd_applied_at=_t10,
                last_change_command_id="cmd-r14-r",
                last_change_approval_ref="app-r14-r",
                last_change_cmd_applied_at=_t18,
                record_source="CMD_ROLE",
            ).to_json_dict(),
        }
        replaced_new = {
            **_tenure(
                "rr-ml2-new", "ml-2", "cyc-1", "FORMAL_LEADER",
                "2026-12-18", None),
            **UnifiedFormalRecordHeader.for_cmd(
                origin_command_id="cmd-r14-r",
                origin_approval_ref="app-r14-r",
                origin_cmd_applied_at=_t18,
                last_change_command_id="cmd-r14-r",
                last_change_approval_ref="app-r14-r",
                last_change_cmd_applied_at=_t18,
                record_source="CMD_ROLE",
            ).to_json_dict(),
        }
        ml3_active = {
            **_tenure(
                "rr-ml3", "ml-3", "cyc-1", "FORMAL_LEADER",
                "2026-12-05", None),
            **UnifiedFormalRecordHeader.for_cmd(
                origin_command_id="cmd-r14-3",
                origin_approval_ref="app-r14-3",
                origin_cmd_applied_at=_t10,
                last_change_command_id="cmd-r14-3b",
                last_change_approval_ref="app-r14-3b",
                last_change_cmd_applied_at=_t16,
                record_source="CMD_ROLE",
            ).to_json_dict(),
        }
        for body in (replaced_old, replaced_new, ml3_active):
            state["tenures"][body["role_record_id"]] = body
            state["tenure_versions"].append(body)
        creation_old = {
            **_tenure(
                "rr-ml2-old", "ml-2", "cyc-1", "FORMAL_LEADER",
                "2026-12-05", None),
            **UnifiedFormalRecordHeader.for_cmd(
                origin_command_id="cmd-r14-a",
                origin_approval_ref="app-r14-a",
                origin_cmd_applied_at=_t10,
                last_change_command_id="cmd-r14-a",
                last_change_approval_ref="app-r14-a",
                last_change_cmd_applied_at=_t10,
                record_source="CMD_ROLE",
            ).to_json_dict(),
        }
        state["tenure_versions"].insert(0, creation_old)
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        universe = set(section["universe_keys"])
        self.assertIn(("ml-3", "cyc-1", "FORMAL_LEADER"), universe)
        self.assertIn(("ml-3", "cyc-1", "FORMAL_ZHONGJUN"),
                      universe)
        self.assertIn(("ml-2", "cyc-1", "FORMAL_LEADER"), universe)
        self.assertNotIn(("ml-1", "cyc-1", "FORMAL_LEADER"),
                         universe)
        self.assertNotIn(("ml-1", "cyc-2", "FORMAL_LEADER"),
                         universe)
        record_ids = [b["role_record_id"]
                      for b in section["records"]]
        self.assertIn("rr-ml2-old", record_ids)
        self.assertIn("rr-ml3", record_ids)
        self.assertNotIn("rr-ml2-new", record_ids)
        self.assertEqual(section["historical_records"], [])

    def test_fade_universe_covers_eventless_historical_cycles(self):
        # SS2.2.4: the FADE universe is every (mainline, cycle)
        # in the identity ledger up to ledger_as_of; a historical
        # cycle with no fade/exit event is enumerated ABSENT.
        state = self._base_state()
        current = _registry_body("ml-9", "cyc-1", "2026-11-21",
                                 None, True)
        historical = _registry_body("ml-9", "cyc-0", "2026-11-01",
                                    "2026-11-20", False)
        state["registry"] = {"ml-9": current}
        state["registry_versions"] = [historical, current]
        section = _section_for_domain(
            state, "FORMAL_FADE_CMD", "2026-12-18")
        self.assertIn(("ml-9", "cyc-0"), section["universe_keys"])
        self.assertIn(("ml-9", "cyc-1"), section["universe_keys"])

    def test_live_scope_missing_record_is_unknown_not_absent(self):
        # SS2.6.1 R4-02: a live mainline without a ScopeRecord is
        # a coverage UNKNOWN, never a legitimised VERIFIED_ABSENT.
        state = self._base_state()
        state["registry"] = {"ml-x": _registry_body(
            "ml-x", "cyc-1", "2026-12-01", None, True)}
        section = _section_for_domain(
            state, "LIVE_SCOPE", "2026-12-18")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["unknown_reasons"],
                         {("ml-x",): "LIVE_SCOPE_RECORD_MISSING"})
        enumeration, items, status, legal_empty = \
            _build_snapshot_coverage(
                "LIVE_SCOPE",
                universe_keys=section["universe_keys"],
                records=[], historical_records=(),
                snapshot_version="LIVE_SCOPE:v1",
                ledger_as_of_iso=AS_OF, enumeration_verified=True,
                enumeration_source_ref=(
                    "snapshot-reduction:LIVE_SCOPE:"
                    "2026-12-18T01:25:00+00:00"),
                unknown_reasons=section["unknown_reasons"])
        self.assertEqual(items[0]["coverage_state"], "UNKNOWN")
        self.assertEqual(items[0]["reason_code"],
                         "LIVE_SCOPE_RECORD_MISSING")
        self.assertIsNone(items[0]["source_snapshot_ref"])
        self.assertEqual(status, "UNKNOWN")
        self.assertIsNone(legal_empty)

    def test_historical_tenure_must_have_ended_by_section_date(self):
        # SS2.2.3: historical_records carry tenures ENDED before
        # ledger_as_of; a tenure whose end is still in the future
        # at the section date is neither active nor historical --
        # the reduction fails closed instead of filing it as
        # history.
        state = self._base_state()
        state["registry"] = {"ml-1": _registry_body(
            "ml-1", "cyc-1", "2026-12-01", None, True)}
        future = _tenure("rr-future", "ml-1", "cyc-1",
                         "FORMAL_LEADER", "2026-12-10", "2027-01-05")
        state["tenures"] = {"rr-future": future}
        state["tenure_versions"] = [future]
        with self.assertRaises(Slice2Blocked):
            _section_for_domain(
                state, "SAME_DAY_ROLE_AS_OF_T", "2026-12-18")


if __name__ == "__main__":
    unittest.main()
