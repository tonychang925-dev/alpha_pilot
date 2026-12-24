"""CMD slice-2 round-13 residual fix batch 6 (Mira #15 comment
7884096217, NOT PASS on head 40e2cdbf, narrow residual 2 items):
two present-but-malformed stamp shapes still failed OPEN after
batch 5 closed the stamp-tuple hole.

Item 1 -- the SAME_DAY change selection read a change event's
ledger applied stamp through _local_date8 and silently dropped
the event when the stamp was PRESENT but unusable: only the
absent / None stamp failed closed
(SAME_DAY_CHANGE_APPLIED_STAMP_MISSING), while a garbage string,
a naive ISO string, a naive datetime object, an integer, a date
object, an empty string or a byte string quietly kept the event
out of same_day_role_changes with no code at all.  The closure:
a present-but-unusable stamp refuses with
SAME_DAY_CHANGE_APPLIED_STAMP_MALFORMED.  That code is
SELF-CHOSEN (Mira offered either the missing code or a declared
self-chosen malformed code; the missing code keeps its exact
meaning -- no stamp at all -- and the malformed code is pinned
by value below).

Item 2 -- the T-1 rollback walk (_t_minus_1_tenure_body) read
only the FIRST non-None end stamp of a candidate version: a
well-formed revoked stamp masked a garbage / naive ended stamp,
and a both-stamps-None version carried a garbage business end
date straight into the section, where the caller's five-field
reset erased the malformed fields.  The same bad body with
valid_to present was refused by the in-presence shape validator
-- asymmetric.  The closure: every candidate version is shape-
validated IN PRESENCE (both end stamps and both business end
dates, via the batch-4 validator _validate_tenure_end_shapes)
before the walk reads any stamp, so the refusal carries the
batch-4 codes ROLE_TENURE_END_STAMP_MALFORMED /
ROLE_TENURE_END_DATE_MALFORMED.  The double-None legal form (a
creation-state version, Mira ruling 7884096217) is untouched.

Pure value inputs only (no doubles at any layer).
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timezone

from core.contracts.cmd import UnifiedFormalRecordHeader
from engines.cmd_engine.write_set import (
    Slice2Blocked,
    _section_for_domain,
)

MISSING_CODE = "SAME_DAY_CHANGE_APPLIED_STAMP_MISSING"
# SELF-CHOSEN code (see module docstring).
SELF_MALFORMED_CODE = "SAME_DAY_CHANGE_APPLIED_STAMP_MALFORMED"
# Batch-4 SELF-CHOSEN codes, reused by the in-presence validator.
SELF_END_STAMP_CODE = "ROLE_TENURE_END_STAMP_MALFORMED"
SELF_END_DATE_CODE = "ROLE_TENURE_END_DATE_MALFORMED"

BUSINESS = "2026-12-18"
PREV = "2026-12-17"


def _base_hdr(record_source):
    return UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref="asset-r19",
        baseline_source_digest="a" * 64,
        initialization_manifest_ref="init-r19",
        record_source=record_source,
    ).to_json_dict()


def _cmd_hdr(record_source, origin_at, last_at=None):
    last_at = origin_at if last_at is None else last_at
    return UnifiedFormalRecordHeader.for_cmd(
        origin_command_id="cmd-r19-1",
        origin_approval_ref="app-r19-1",
        origin_cmd_applied_at=origin_at,
        last_change_command_id="cmd-r19-2",
        last_change_approval_ref="app-r19-2",
        last_change_cmd_applied_at=last_at,
        record_source=record_source,
    ).to_json_dict()


def _registry_body(mid, cycle, valid_from, valid_to, is_live):
    return {
        "record_kind": "REGISTRY_RECORD", "mainline_id": mid,
        "identity_cycle_id": cycle, "valid_from": valid_from,
        "valid_to": valid_to, "is_live": is_live,
        **_base_hdr("CMD_IDENTITY"),
    }


def _tenure(rid, mid, cycle, role, valid_from, valid_to, **ends):
    origin_at = ends.pop("origin_at", _stamp(2026, 12, 10))
    last_at = ends.pop("last_at", origin_at)
    body = {
        "record_kind": "ROLE_TENURE", "role_record_id": rid,
        "mainline_id": mid, "identity_cycle_id": cycle,
        "role_type": role,
        "valid_from": valid_from, "valid_to": valid_to,
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": None,
        "ended_trade_date": None,
        "ended_cmd_applied_at": None,
        **_cmd_hdr("CMD_ROLE", origin_at, last_at),
    }
    body.update(ends)
    return body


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


def _change_event(eid):
    return {
        "record_kind": "ROLE_CHANGE_EVENT",
        "role_change_event_id": eid,
        "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
        "role_type": "FORMAL_LEADER",
        "business_effective_date": "2026-12-18"}


def _same_day_state(stamp_marker):
    state = _base_state()
    state["registry"] = {"ml-1": _registry_body(
        "ml-1", "cyc-1", "2026-12-01", None, True)}
    ev = _change_event("chg-1")
    if stamp_marker is not _ABSENT:
        ev["last_change_cmd_applied_at"] = stamp_marker
        ev["cmd_applied_at"] = stamp_marker
    state["change_events"] = [ev]
    return state


class _Absent:
    pass


_ABSENT = _Absent()


class SameDayMalformedChangeStampTest(unittest.TestCase):
    """7884096217 residual item 1: a PRESENT but unusable
    change_applied_at refuses with the declared malformed code
    in all seven shapes; the absent / None stamp keeps the
    missing code, and usable stamps keep their exact prior
    readings (on-anchor included, other-day excluded)."""

    def _section(self, stamp_marker):
        return _section_for_domain(
            _same_day_state(stamp_marker), "SAME_DAY_ROLE_AS_OF_T",
            BUSINESS, as_of_date=BUSINESS)

    def _assert_malformed(self, stamp):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section(stamp)
        self.assertEqual(caught.exception.failure_code,
                         SELF_MALFORMED_CODE)

    def test_garbage_string_stamp_refused(self):
        self._assert_malformed("not-a-timestamp")

    def test_naive_iso_string_stamp_refused(self):
        self._assert_malformed("2026-12-18T09:30:00")

    def test_naive_datetime_object_stamp_refused(self):
        self._assert_malformed(datetime(2026, 12, 18, 9, 30))

    def test_integer_stamp_refused(self):
        self._assert_malformed(20261218)

    def test_date_object_stamp_refused(self):
        self._assert_malformed(date(2026, 12, 18))

    def test_empty_string_stamp_refused(self):
        self._assert_malformed("")

    def test_bytes_stamp_refused(self):
        self._assert_malformed(b"2026-12-18T09:30:00+08:00")

    def test_absent_stamp_still_missing_code(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section(_ABSENT)
        self.assertEqual(caught.exception.failure_code,
                         MISSING_CODE)

    def test_none_stamp_still_missing_code(self):
        with self.assertRaises(Slice2Blocked) as caught:
            self._section(None)
        self.assertEqual(caught.exception.failure_code,
                         MISSING_CODE)

    def test_aware_datetime_on_anchor_day_included(self):
        section = self._section(_stamp(2026, 12, 18))
        self.assertEqual(
            [b["role_change_event_id"]
             for b in section["same_day_role_changes"]],
            ["chg-1"])

    def test_aware_iso_string_on_anchor_day_included(self):
        section = self._section("2026-12-18T09:30:00+08:00")
        self.assertEqual(
            [b["role_change_event_id"]
             for b in section["same_day_role_changes"]],
            ["chg-1"])

    def test_aware_stamp_other_day_excluded_without_refusal(self):
        section = self._section(_stamp(2026, 12, 17))
        self.assertEqual(section["same_day_role_changes"], [])


class RollbackVersionFullShapeTest(unittest.TestCase):
    """7884096217 residual item 2: a candidate T-1 version is
    shape-validated IN PRESENCE before the walk reads its
    stamps -- a well-formed revoked stamp no longer masks a
    malformed ended stamp, and a both-stamps-None version no
    longer smuggles a malformed business end date past the
    five-field reset.  The double-None creation form and the
    both-stamps-well-formed form keep entering (Mira ruling:
    the double-None legal form is unaffected; the both-present
    priority reading is registered, not refused, this batch).
    """

    def _state(self, version):
        # Current body: an ended shape whose last change was
        # applied on T, so the PRIOR leg must roll back to the
        # version list.
        current = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_or_replaced_trade_date="2026-12-18",
            revoked_cmd_applied_at="2026-12-18T02:00:00+00:00",
            origin_at=_stamp(2026, 12, 10),
            last_at=_stamp(2026, 12, 18))
        state = _base_state()
        registry = _registry_body("ml-2", "cyc-1", "2026-12-01",
                                  None, True)
        state["registry_versions"] = [registry]
        state["registry"] = {"ml-2": registry}
        state["tenures"] = {"rr-1": current}
        state["tenure_versions"] = [version]
        return state

    def _section(self, version):
        return _section_for_domain(
            self._state(version), "PRIOR_ROLE_T_MINUS_1",
            BUSINESS, prev_trade_date=PREV)

    def test_revoked_good_ended_garbage_stamp_refused(self):
        version = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            revoked_or_replaced_trade_date="2026-12-15",
            revoked_cmd_applied_at="2026-12-15T02:00:00+00:00",
            ended_cmd_applied_at="garbage-stamp")
        with self.assertRaises(Slice2Blocked) as caught:
            self._section(version)
        self.assertEqual(caught.exception.failure_code,
                         SELF_END_STAMP_CODE)

    def test_revoked_good_ended_naive_stamp_refused(self):
        version = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            revoked_or_replaced_trade_date="2026-12-15",
            revoked_cmd_applied_at="2026-12-15T02:00:00+00:00",
            ended_cmd_applied_at="2026-12-15T02:00:00")
        with self.assertRaises(Slice2Blocked) as caught:
            self._section(version)
        self.assertEqual(caught.exception.failure_code,
                         SELF_END_STAMP_CODE)

    def test_both_stamps_none_ended_date_garbage_refused(self):
        version = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            ended_trade_date="not-a-date")
        with self.assertRaises(Slice2Blocked) as caught:
            self._section(version)
        self.assertEqual(caught.exception.failure_code,
                         SELF_END_DATE_CODE)

    def test_both_stamps_none_revoked_date_garbage_refused(self):
        version = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            revoked_or_replaced_trade_date="2026-13-40")
        with self.assertRaises(Slice2Blocked) as caught:
            self._section(version)
        self.assertEqual(caught.exception.failure_code,
                         SELF_END_DATE_CODE)

    def test_creation_version_double_none_still_rolls_back(self):
        # The double-None legal form (Mira ruling 7884096217):
        # a creation-state version still enters the T-1
        # records, reset to the open shape.
        version = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None)
        section = self._section(version)
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-1"])
        self.assertEqual(section["historical_records"], [])
        self.assertIsNone(section["records"][0]["valid_to"])

    def test_both_end_stamps_wellformed_still_rolls_back(self):
        # Both end stamps present and well-formed: the walk
        # reads the revoked stamp first (the priority reading
        # registered as a batch-6 observation, not refused).
        version = _tenure(
            "rr-1", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            revoked_or_replaced_trade_date="2026-12-15",
            revoked_cmd_applied_at="2026-12-15T02:00:00+00:00",
            ended_trade_date="2026-12-16",
            ended_cmd_applied_at="2026-12-16T02:00:00+00:00")
        section = self._section(version)
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-1"])
        self.assertEqual(section["historical_records"], [])


class Batch6RegistryDocTest(unittest.TestCase):
    """The batch-6 closures and registrations are pinned in
    the registry document (a deleted line turns this red)."""

    def test_batch6_lines_registered_in_registry_doc(self):
        from pathlib import Path
        doc = (Path(__file__).resolve().parents[2]
               / "docs" / "cmd-slice2-section13-3-registry.md")
        text = doc.read_text(encoding="utf-8")
        self.assertIn("第十三轮残留第六批（Mira 7884096217）", text)
        self.assertIn("SAME_DAY_CHANGE_APPLIED_STAMP_MALFORMED",
                      text)
        self.assertIn("裁认记录", text)
        # Batch-7 pin extension (Mira 7884429123 footnote 2): the
        # batch-6 observation headings 4-6, the corrected batch-5
        # red count (11, not 10) and observation 3's third
        # `continue` location are pinned as well -- a deleted or
        # reworded line turns this red.
        self.assertIn("观察 4（登记）", text)
        self.assertIn("观察 5（登记）", text)
        self.assertIn("观察 6（登记）", text)
        self.assertIn("11 红", text)
        self.assertIn("PRIOR 命令腿本体过滤", text)
        self.assertIn("为第三处", text)


if __name__ == "__main__":
    unittest.main()
