"""CMD slice-2 round-13 residual fix batch 5 (Mira #15 comment
7883564378, NOT PASS on head e221ccd2, narrow residual 1 item):
a record_applied stamp TUPLE carrying a None element fails
open at every applied-gate entry -- (None, None) / (None,
stamp) / (stamp, None) tenures all entered the PRIOR records
as VERIFIED_PRESENT with an empty unknown set, bypassing
UB-13, because the batch-4 malformed-stamp guards explicitly
exempted None elements.  The closure (Mira's offered option
(b), BLOCKED with a code): a present stamp tuple whose
elements are not BOTH usable aware timestamps refuses with
RECORD_APPLIED_STAMP_MALFORMED at every consumption entry --
the PRIOR tenure leg, the PRIOR registry-origin slot gate
(an ABSENT registry tuple stays the baseline-legal no-stamp
case Mira carved out; only a present tuple is validated),
and the section stamp copy that feeds the SS2.4 rule-3
contains derivation for the REGISTRY / LIVE_SCOPE / FADE /
ANNOTATION sections.  A tuple of the wrong arity or a bare
non-tuple stamp value refuses through the same helper,
never as a bare TypeError.

The failure code RECORD_APPLIED_STAMP_MALFORMED is
SELF-CHOSEN (batch 4 item 7: no frozen literal covers a
malformed ledger applied stamp); it is pinned by value
below, as in r17.

Pure value inputs only (no doubles at any layer).
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.contracts.cmd import UnifiedFormalRecordHeader
from engines.cmd_engine.write_set import (
    Slice2Blocked,
    _require_applied_stamp_tuple,
    _section_for_domain,
)

FROZEN_CODE = "BASELINE_CMD_TIME_UNAVAILABLE"
# SELF-CHOSEN code (see module docstring).
SELF_APPLIED_STAMP_CODE = "RECORD_APPLIED_STAMP_MALFORMED"

BUSINESS = "2026-12-18"
PREV = "2026-12-17"


def _cmd_hdr_raw(record_source, origin_at, last_at):
    return {
        "record_provenance_kind": "CMD",
        "origin_command_id": "cmd-r18-1",
        "origin_approval_ref": "app-r18-1",
        "origin_cmd_applied_at": origin_at,
        "last_change_command_id": "cmd-r18-1",
        "last_change_approval_ref": "app-r18-1",
        "last_change_cmd_applied_at": last_at,
        "cmd_applied_at": last_at,
        "baseline_source_ref": None,
        "baseline_source_digest": None,
        "initialization_manifest_ref": None,
        "record_source": record_source,
        "is_cmd_effective": True,
        "is_confirmed": True,
    }


def _base_hdr(record_source):
    return UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref="asset-r18",
        baseline_source_digest="a" * 64,
        initialization_manifest_ref="init-r18",
        record_source=record_source,
    ).to_json_dict()


def _registry_body(mid, cycle, valid_from, valid_to, is_live, hdr=None):
    return {
        "record_kind": "REGISTRY_RECORD", "mainline_id": mid,
        "identity_cycle_id": cycle, "valid_from": valid_from,
        "valid_to": valid_to, "is_live": is_live,
        **(hdr if hdr is not None else _base_hdr("CMD_IDENTITY")),
    }


def _tenure(rid, mid, cycle, role, valid_from, valid_to, hdr=None):
    return {
        "record_kind": "ROLE_TENURE", "role_record_id": rid,
        "mainline_id": mid, "identity_cycle_id": cycle,
        "role_type": role,
        "valid_from": valid_from, "valid_to": valid_to,
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **(hdr if hdr is not None else _base_hdr("CMD_ROLE")),
    }


def _base_state():
    return {
        "registry": {}, "scopes": {}, "fades": {}, "exits": {},
        "annotations": {}, "tenures": {}, "tenure_versions": [],
        "change_events": [], "change_applied_at": {},
        "pool_segments": {}, "pool_exits": {}, "event_ids": [],
        "registry_versions": [], "record_applied": {},
    }


def _stamp(year, month, day):
    return datetime(year, month, day, 2, 0, tzinfo=timezone.utc)


def _prior_state():
    state = _base_state()
    body = _registry_body("ml-2", "cyc-1", "2026-12-01", None, True)
    state["registry_versions"] = [body]
    state["registry"] = {"ml-2": body}
    return state


KEY = ("ml-2", "cyc-1", "FORMAL_LEADER")
TENURE_ID = ("ROLE_TENURE", "rr-1")
REGISTRY_ID = ("REGISTRY_RECORD", "ml-2", "cyc-1")
GOOD_TUPLE = (_stamp(2026, 12, 10), _stamp(2026, 12, 10))


def _prior_with_tenure(stamps):
    if stamps is _ABSENT:
        hdr = _base_hdr("CMD_ROLE")
    else:
        hdr = _cmd_hdr_raw("CMD_ROLE", stamps[0], stamps[1])
    body = _tenure("rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
                   "2026-12-05", None, hdr=hdr)
    state = _prior_state()
    state["tenures"] = {"rr-1": body}
    return state


class _Absent:
    pass


_ABSENT = _Absent()


class PriorTenureNoneStampTupleTest(unittest.TestCase):
    """7883564378 residual item: the three None-element
    shapes refuse at the PRIOR tenure leg; the absent tuple
    keeps the UB-13 UNKNOWN reading and a well-formed tuple
    is never refused."""

    def _section(self, stamps):
        return _section_for_domain(
            _prior_with_tenure(stamps), "PRIOR_ROLE_T_MINUS_1",
            BUSINESS, prev_trade_date=PREV)

    def test_both_elements_none_refuse(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section((None, None))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_origin_none_refuses(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section((None, _stamp(2026, 12, 10)))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_last_change_none_refuses(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section((_stamp(2026, 12, 10), None))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_wrong_arity_tuple_refuses(self):
        with self.assertRaises(Slice2Blocked) as caught:
            _require_applied_stamp_tuple(
                TENURE_ID, (_stamp(2026, 12, 10),))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_bare_stamp_value_refuses_not_type_error(self):
        with self.assertRaises(Slice2Blocked) as caught:
            _require_applied_stamp_tuple(
                TENURE_ID, _stamp(2026, 12, 10))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_wellformed_tuple_still_enters_records(self):
        section = self._section(GOOD_TUPLE)
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-1"])
        self.assertEqual(section["unknown_reasons"], {})

    def test_absent_tuple_still_unknown_frozen_code(self):
        section = self._section(_ABSENT)
        self.assertEqual(section["records"], [])
        self.assertEqual(section["unknown_reasons"],
                         {KEY: FROZEN_CODE})


class PriorRegistryNoneStampTupleTest(unittest.TestCase):
    """The registry-origin slot gate validates a PRESENT
    tuple as a whole (both elements); an absent registry
    tuple stays the baseline-legal no-stamp case."""

    def _section(self, registry_stamps):
        body = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            hdr=_cmd_hdr_raw("CMD_ROLE", GOOD_TUPLE[0], GOOD_TUPLE[1]))
        reg_hdr = (_base_hdr("CMD_IDENTITY")
                   if registry_stamps is _ABSENT
                   else _cmd_hdr_raw(
                       "CMD_IDENTITY",
                       registry_stamps[0], registry_stamps[1]))
        reg = _registry_body(
            "ml-2", "cyc-1", "2026-12-01", None, True, hdr=reg_hdr)
        state = _base_state()
        state["registry_versions"] = [reg]
        state["registry"] = {"ml-2": reg}
        state["tenures"] = {"rr-1": body}
        return _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", BUSINESS,
            prev_trade_date=PREV)

    def test_registry_both_none_refuses(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section((None, None))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_registry_origin_none_refuses(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section((None, _stamp(2026, 12, 10)))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_registry_last_change_none_refuses(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section((_stamp(2026, 12, 10), None))
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_registry_absent_tuple_stays_baseline_legal(self):
        section = self._section(_ABSENT)
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-1"])

    def test_registry_wellformed_tuple_passes(self):
        section = self._section(GOOD_TUPLE)
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-1"])


class SectionStampsNoneTupleTest(unittest.TestCase):
    """The section stamp copy feeding the SS2.4 rule-3
    contains derivation refuses a None-element tuple
    instead of silently reading it as 'not changed'."""

    def test_registry_section_none_element_refuses(self):
        state = _base_state()
        body = _registry_body(
            "ml-2", "cyc-1", "2026-12-01", None, True,
            hdr=_cmd_hdr_raw("CMD_IDENTITY", None, _stamp(2026, 12, 18)))
        state["registry"] = {"ml-2": body}
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(
                state, "REGISTRY_LIVE_IDENTITY", BUSINESS)
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_fade_section_none_element_refuses(self):
        state = _base_state()
        fade = {
            "record_kind": "FADE_CONFIRMATION_EVENT",
            "fade_event_id": "fade-1", "mainline_id": "ml-2",
            "identity_cycle_id": "cyc-1",
            **_cmd_hdr_raw(
                "CMD_FADE_CONFIRMATION", _stamp(2026, 12, 18), None),
        }
        state["fades"] = {("ml-2", "cyc-1"): fade}
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(state, "FORMAL_FADE_CMD", BUSINESS)
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_section_wellformed_tuple_still_copied(self):
        state = _base_state()
        body = _registry_body(
            "ml-2", "cyc-1", "2026-12-01", None, True,
            hdr=_cmd_hdr_raw("CMD_IDENTITY", GOOD_TUPLE[0], GOOD_TUPLE[1]))
        state["registry"] = {"ml-2": body}
        section = _section_for_domain(
            state, "REGISTRY_LIVE_IDENTITY", BUSINESS)
        self.assertEqual(
            section["record_applied_stamps"],
            {REGISTRY_ID: GOOD_TUPLE})


if __name__ == "__main__":
    unittest.main()


class ObservationRegistryDocTest(unittest.TestCase):
    """7883564378 observations: the three registered
    observations are carried in the registry document's
    retrievable lines (registered, not silently dropped);
    the lines are pinned here so they cannot disappear."""

    def test_observations_registered_in_registry_doc(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "cmd-slice2-section13-3-registry.md"
               ).read_text(encoding="utf-8")
        self.assertIn("7883564378", doc)
        self.assertIn("观察 1（登记）", doc)
        self.assertIn("观察 2（登记）", doc)
        self.assertIn("观察 3（登记）", doc)
