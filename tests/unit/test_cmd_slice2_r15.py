"""CMD slice-2 round-13 residual fix batch 2 (Mira #15 comment
7880460070, NOT PASS on head 93067ba7): five residual items, each
pinned by a counter-example that is red on 93067ba7 and green
after the fix.

Item 2 / R1  the SAME_DAY initialization section enumerates the
    full SS2.2.4 universe (Live mainlines x two role slots from
    the registry baseline, union the baseline tenure keys), not
    only the baseline records' key set; the PRIOR initialization
    section fails closed when prev_trade_date is None, exactly
    like the command leg; a VERIFIED baseline attestation must
    bind a verifiable enumeration source ref, the enumerated
    ObjectKey set and a content digest over that set -- a bare
    status string certifies nothing.
Item 3 / R2  the persisted envelope field set is exact (asserted
    end-to-end in the probe); the digest key set stays the
    frozen 28.
Item 4 / R3  the coverage validator closes the ObjectKey shape
    (closed field set, per-domain component arity, string
    non-blank components -- a list component is a contract
    refusal, never a bare TypeError), refuses blank /
    whitespace-padded refs, evidence and reason codes, and
    requires an UNKNOWN item's evidence_refs to be exactly the
    empty list; the validator also guards historical tenures
    against the section date.
Item 5 / R4  _tenure_ended_by is conjunctive (the applied stamp
    AND the business valid_to must both say the end took
    effect); the SAME_DAY tenure split anchors on the producing
    transaction's applied date, so a backdated end applied today
    is historical, not a NOT_YET_EFFECTIVE mis-kill; a role
    change event without an applied stamp fails closed instead
    of comparing business dates instead; the PRIOR
    section checks the UB-12 applied gates (a tenure whose
    origin was applied on/after T never enters the T-1 section)
    and files records as T-1 point-in-time bodies (valid_to and
    end stamps reset), so the section and the validator agree.

Batch 3 addendum (Mira #15 comment 7881476248): the
future-business-date case in SameDayAnchorTest is now BLOCKED
form (TM-03; both legs of the end test anchor on the applied
day and section_valid_date is no longer a second anchor), and
the PriorAppliedGateTest fixtures carry both UB-12 applied
ends plus tenure_versions -- a stamp-less tenure is UB-13
UNKNOWN, and a tenure changed on T enters the T-1 section
only as its T-1 version body.

Pure value inputs only (no doubles at any layer); the producer /
envelope / savepoint legs live in runtime/cmd_slice2_probe.py.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    canonical_encode,
    sha256_hex,
)
from engines.cmd_engine.write_set import (
    Slice2Blocked,
    _build_snapshot_coverage,
    _initialization_section,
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
              domain="FORMAL_FADE_CMD", **kwargs):
    return _validate_snapshot_coverage(
        domain, enumeration=enumeration, items=items,
        records=records, historical_records=historical,
        same_day_role_changes=changes, coverage_status=status,
        is_verified_legal_empty=legal_empty, **kwargs)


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
        "mainline_id": mid, "identity_cycle_id": cycle,
        "role_type": role,
        # Round-13 fix batch 7 (R2-01 item 2): completed to
        # the SS2.9 full body form (stock_id / effective_from)
        # -- the write-side closed key set now refuses partial
        # bodies at _validate_snapshot_coverage.
        "stock_id": f"stk-{rid}",
        "valid_from": valid_from, "valid_to": valid_to,
        "effective_from": valid_from,
        "revoked_or_replaced_trade_date": None,
        "revoked_cmd_applied_at": revoked_at,
        "ended_trade_date": None, "ended_cmd_applied_at": ended_at,
    }


def _base_state():
    return {
        "registry": {}, "scopes": {}, "fades": {}, "exits": {},
        "annotations": {}, "tenures": {}, "tenure_versions": [],
        "change_events": [], "change_applied_at": {},
        "pool_segments": {}, "pool_exits": {}, "event_ids": [],
        "registry_versions": [], "record_applied": {},
    }


class ObjectKeyShapeTest(unittest.TestCase):
    """Item 4 / R3: ObjectKey is a closed shape (SS2.1 / SS2.2.0);
    extra fields, wrong per-domain arity and non-string or blank
    components are refused as contract errors."""

    def _valid(self):
        return _fade_coverage([FADE, EXIT_CONFIRMED],
                              [("ml-1", "cyc-1")])

    def test_item_object_key_extra_field_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken_key = dict(items[0]["object_key"], extra="x")
        broken = [dict(items[0], object_key=broken_key)]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_enumeration_object_key_extra_field_refused(self):
        enumeration, items, _s, _e = self._valid()
        entry = dict(enumeration["enumerated_object_keys"][0],
                     extra="x")
        broken = dict(enumeration, enumerated_object_keys=[entry])
        with self.assertRaises(CmdContractError):
            _validate(broken, items, [FADE, EXIT_CONFIRMED])

    def test_wrong_component_arity_refused(self):
        # FORMAL_FADE_CMD keys carry exactly two components
        # (SS2.2.0); a one-component key is malformed even when
        # the enumeration and the item agree on it.
        enumeration, items, status, legal_empty = _fade_coverage(
            [], [("ml-1",)])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty)

    def test_bad_component_values_refused(self):
        for bad in (None, " ", 7):
            enumeration, items, status, legal_empty = \
                _fade_coverage([], [(bad, "cyc-1")])
            with self.assertRaises(
                    CmdContractError,
                    msg=f"component {bad!r} must be refused"):
                _validate(enumeration, items, [], status=status,
                          legal_empty=legal_empty)

    def test_list_component_refused_not_bare_type_error(self):
        # A list component must surface as a contract refusal;
        # on the baseline it escapes as a bare TypeError from
        # the canonical sort / set machinery.
        key = {"domain": "FORMAL_FADE_CMD",
               "components": [["nested"], "cyc-1"]}
        enumeration = {
            "enumeration_status": "VERIFIED",
            "enumeration_source_ref": ENUM_REF,
            "enumeration_source_digest": "a" * 64,
            "enumerated_object_keys": [key],
            "enumeration_is_empty": False,
        }
        item = {
            "object_key": key,
            "coverage_state": "VERIFIED_ABSENT",
            "source_snapshot_ref": VERSION,
            "source_digest": "b" * 64,
            "evidence_refs": [VERSION],
            "reason_code": None,
            "observed_at": AS_OF,
        }
        with self.assertRaises(CmdContractError):
            _validate(enumeration, [item], [], status="VERIFIED",
                      legal_empty=True)


class BlankStringRefusalTest(unittest.TestCase):
    """Item 4 / R3: whitespace-only or whitespace-padded values
    are not fixed references, evidence or reason codes."""

    def _valid(self):
        return _fade_coverage([FADE, EXIT_CONFIRMED],
                              [("ml-1", "cyc-1")])

    def test_blank_item_source_ref_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0], source_snapshot_ref=" ")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_padded_latest_enumeration_ref_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = dict(enumeration,
                      enumeration_source_ref=" latest ")
        with self.assertRaises(CmdContractError):
            _validate(broken, items, [FADE, EXIT_CONFIRMED])

    def test_blank_evidence_element_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0],
                       evidence_refs=[" ", VERSION])]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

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

    def test_unknown_blank_reason_code_refused(self):
        enumeration, items = self._unknown_pair()
        broken = [dict(items[0], reason_code=" ")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [], status="UNKNOWN",
                      legal_empty=None,
                      diagnostics=({"code": " ",
                                    "message": "x", "field": None,
                                    "key": ("ml-1", "cyc-1")},))

    def test_unknown_evidence_refs_must_be_exact_empty_list(self):
        enumeration, items = self._unknown_pair()
        diagnostic = {"code": "ENUMERATION_UNVERIFIED",
                      "message": "x", "field": None,
                      "key": ("ml-1", "cyc-1")}
        for bad in (None, ""):
            broken = [dict(items[0], evidence_refs=bad)]
            with self.assertRaises(
                    CmdContractError,
                    msg=f"evidence_refs {bad!r} must be refused"):
                _validate(enumeration, broken, [], status="UNKNOWN",
                          legal_empty=None,
                          diagnostics=(diagnostic,))


class HistoricalGuardTest(unittest.TestCase):
    """Item 4 / R3 + item 5 / R4: the validator itself guards
    historical tenures against the section date -- a tenure
    whose business valid_to is still in the future at the
    section date is not historical, however old its applied end
    stamp is."""

    def _coverage(self, historical):
        return _build_snapshot_coverage(
            "PRIOR_ROLE_T_MINUS_1",
            universe_keys=[("ml-1", "cyc-1", "FORMAL_LEADER")],
            records=[], historical_records=historical,
            snapshot_version="PRIOR_ROLE_T_MINUS_1:v2",
            ledger_as_of_iso=AS_OF, enumeration_verified=True,
            enumeration_source_ref=(
                "snapshot-reduction:PRIOR_ROLE_T_MINUS_1:"
                "2026-12-18T01:25:00+00:00"))

    def test_future_valid_to_historical_refused(self):
        future = _tenure(
            "rr-future", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-20",
            revoked_at="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = self._coverage(
            [future])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[future],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_genuinely_ended_historical_passes(self):
        ended = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_at="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = self._coverage(
            [ended])
        _validate(enumeration, items, [], status=status,
                  legal_empty=legal_empty, historical=[ended],
                  domain="PRIOR_ROLE_T_MINUS_1",
                  section_date="2026-12-17")


class InitializationUniverseTest(unittest.TestCase):
    """Item 2 / R1: the initialization sections enumerate the
    SS2.2.4 full sets."""

    def test_same_day_init_universe_is_live_slots_union(self):
        # Mira's hand-run: two Live mainlines x two slots = four
        # slots must be enumerated; the baseline carries a
        # single tenure, whose key set alone enumerated one.
        registry = [
            _registry_body("ml-a", "cyc-a", "2026-12-01", None,
                           True),
            _registry_body("ml-b", "cyc-b", "2026-12-01", None,
                           True),
        ]
        tenure = _tenure("rr-a", "ml-a", "cyc-a", "FORMAL_LEADER",
                         "2026-12-05", None)
        section = _initialization_section(
            "SAME_DAY_ROLE_AS_OF_T", [tenure],
            registry_records=registry,
            business_date="2026-12-18")
        self.assertEqual(
            set(section["universe_keys"]),
            {("ml-a", "cyc-a", "FORMAL_LEADER"),
             ("ml-a", "cyc-a", "FORMAL_ZHONGJUN"),
             ("ml-b", "cyc-b", "FORMAL_LEADER"),
             ("ml-b", "cyc-b", "FORMAL_ZHONGJUN")})
        # RE-JUDGED by round-13 residual fix batch 4
        # (7882421478 item 1): the baseline tenure no longer
        # enters records on the initialization leg -- it is
        # a UB-13 object, its slot UNKNOWN with the frozen
        # reason code.  The universe assertion above stands.
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(
            section["unknown_reasons"],
            {("ml-a", "cyc-a", "FORMAL_LEADER"):
             "BASELINE_CMD_TIME_UNAVAILABLE"})

    def test_prior_init_without_prev_date_fails_closed(self):
        tenure = _tenure("rr-a", "ml-a", "cyc-a", "FORMAL_LEADER",
                         "2026-12-05", None)
        with self.assertRaises(Slice2Blocked):
            _initialization_section(
                "PRIOR_ROLE_T_MINUS_1", [],
                registry_records=[
                    _registry_body("ml-a", "cyc-a", "2026-12-01",
                                   None, True)],
                shared_role_records=[tenure],
                prev_trade_date=None,
                business_date="2026-12-18")


class AttestationBindingTest(unittest.TestCase):
    """Item 2 / R1: a VERIFIED baseline attestation binds its
    source ref, its enumerated key set and a content digest
    over that set; the bare status string certifies nothing."""

    def _helper(self):
        from engines.cmd_engine.write_set import (
            _require_attested_coverage)
        return _require_attested_coverage

    def _well_formed(self):
        keys = [("ml-1", "cyc-1"), ("ml-2", "cyc-9")]
        digest = sha256_hex(canonical_encode(tuple(keys)))
        return {"coverage_enumeration": {
            "enumeration_status": "VERIFIED",
            "enumeration_source_ref":
                "init-manifest-1:FORMAL_FADE_CMD",
            "enumeration_source_digest": digest,
            "enumerated_object_keys": [
                {"domain": "FORMAL_FADE_CMD",
                 "components": list(k)} for k in keys],
            "enumeration_is_empty": False}}

    def test_bare_status_string_refused(self):
        require = self._helper()
        with self.assertRaises(CmdContractError):
            require("FORMAL_FADE_CMD",
                    {"coverage_enumeration": {
                        "enumeration_status": "VERIFIED"}})

    def test_well_formed_attestation_accepted(self):
        require = self._helper()
        enumeration = require("FORMAL_FADE_CMD",
                              self._well_formed())
        self.assertEqual(enumeration["enumeration_status"],
                         "VERIFIED")
        self.assertEqual(
            enumeration["enumeration_source_ref"],
            "init-manifest-1:FORMAL_FADE_CMD")

    def test_digest_not_bound_to_keys_refused(self):
        require = self._helper()
        coverage = self._well_formed()
        coverage["coverage_enumeration"][
            "enumeration_source_digest"] = "a" * 64
        with self.assertRaises(CmdContractError):
            require("FORMAL_FADE_CMD", coverage)

    def test_implicit_source_ref_refused(self):
        require = self._helper()
        coverage = self._well_formed()
        coverage["coverage_enumeration"][
            "enumeration_source_ref"] = "latest"
        with self.assertRaises(CmdContractError):
            require("FORMAL_FADE_CMD", coverage)

    def test_malformed_attested_key_refused(self):
        require = self._helper()
        coverage = self._well_formed()
        coverage["coverage_enumeration"][
            "enumerated_object_keys"] = [
                {"domain": "FORMAL_FADE_CMD",
                 "components": ["ml-1"]}]
        with self.assertRaises(CmdContractError):
            require("FORMAL_FADE_CMD", coverage)

    def test_unknown_attestation_with_source_refused(self):
        require = self._helper()
        with self.assertRaises(CmdContractError):
            require("FORMAL_FADE_CMD",
                    {"coverage_enumeration": {
                        "enumeration_status": "UNKNOWN",
                        "enumeration_source_ref":
                            "init-manifest-1:FORMAL_FADE_CMD",
                        "enumeration_source_digest": None,
                        "enumerated_object_keys": [],
                        "enumeration_is_empty": True}})


class PriorAppliedGateTest(unittest.TestCase):
    """Item 5 / R4: UB-12 applied gates and the T-1
    point-in-time body in the command-path PRIOR section."""

    def _state_with_ml2(self):
        state = _base_state()
        body = _registry_body("ml-2", "cyc-1", "2026-12-01", None,
                              True)
        state["registry_versions"] = [body]
        state["registry"] = {"ml-2": body}
        return state

    def test_tenure_applied_today_never_enters_prior(self):
        # A tenure appointed by a backdated command APPLIED
        # today (origin applied stamp = T) did not exist at
        # T-1, whatever its business valid_from says; the
        # business-window-only reconstruction files it as a T-1
        # record.
        state = self._state_with_ml2()
        backdated = _tenure(
            "rr-backdated", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None)
        state["tenures"] = {"rr-backdated": backdated}
        stamp = datetime(2026, 12, 18, 2, 0,
                         tzinfo=timezone.utc)
        state["record_applied"] = {
            ("ROLE_TENURE", "rr-backdated"): (stamp, stamp)}
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])

    def test_replaced_today_old_segment_is_t_minus_1_body(self):
        # The old segment was replaced by a command applied
        # today; at T-1 it was the active tenure.  The section
        # files it in records as the T-1 point-in-time body
        # (valid_to / end stamps reset), which is the only
        # shape the SS2.2.3 validator accepts in records.
        state = self._state_with_ml2()
        old = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_at="2026-12-18T02:00:00+00:00")
        state["tenures"] = {"rr-old": old}
        # Batch 3 (supplementary group 1): the UB-12 gates
        # read both applied ends -- the origin (the
        # appointment, applied 2026-12-10) precedes T and the
        # last change (the replacement) was applied on T
        # itself, so the section carries the T-1 VERSION body
        # from tenure_versions rather than the current body
        # reset in place; a stamp-less tenure would be UB-13
        # UNKNOWN and never reach records at all.
        creation = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None)
        state["tenure_versions"] = [creation, old]
        state["record_applied"] = {
            ("ROLE_TENURE", "rr-old"): (
                datetime(2026, 12, 10, 2, 0,
                         tzinfo=timezone.utc),
                datetime(2026, 12, 18, 2, 0,
                         tzinfo=timezone.utc))}
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(len(section["records"]), 1)
        body = section["records"][0]
        self.assertEqual(body["role_record_id"], "rr-old")
        self.assertIsNone(body["valid_to"])
        self.assertIsNone(body["revoked_cmd_applied_at"])
        # ... and the produced coverage validates end to end.
        enumeration, items, status, legal_empty = \
            _build_snapshot_coverage(
                "PRIOR_ROLE_T_MINUS_1",
                universe_keys=section["universe_keys"],
                records=section["records"],
                historical_records=section["historical_records"],
                snapshot_version="PRIOR_ROLE_T_MINUS_1:v2",
                ledger_as_of_iso=AS_OF, enumeration_verified=True,
                enumeration_source_ref=(
                    "snapshot-reduction:PRIOR_ROLE_T_MINUS_1:"
                    "2026-12-18T01:25:00+00:00"))
        _validate(enumeration, items, section["records"],
                  status=status, legal_empty=legal_empty,
                  historical=section["historical_records"],
                  domain="PRIOR_ROLE_T_MINUS_1",
                  section_date="2026-12-17")

    def test_future_valid_to_tenure_is_active_at_t_minus_1(self):
        # Revoked applied before T-1 but with its business end
        # still in the future at T-1: the conjunctive end test
        # keeps it out of historical_records (the stamp alone
        # no longer decides).
        state = self._state_with_ml2()
        future = _tenure(
            "rr-future", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-20",
            revoked_at="2026-12-16T02:00:00+00:00")
        state["tenures"] = {"rr-future": future}
        # Batch 3 (supplementary group 1): both applied ends
        # precede T, so the current body IS the T-1 body;
        # without the stamps the slot would be UB-13 UNKNOWN.
        state["tenure_versions"] = [future]
        state["record_applied"] = {
            ("ROLE_TENURE", "rr-future"): (
                datetime(2026, 12, 10, 2, 0,
                         tzinfo=timezone.utc),
                datetime(2026, 12, 16, 2, 0,
                         tzinfo=timezone.utc))}
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-future"])
        self.assertIsNone(section["records"][0]["valid_to"])


class SameDayAnchorTest(unittest.TestCase):
    """Item 5 / R4 + ruling (a): the SAME_DAY tenure split
    anchors on the producing transaction's applied date, and a
    change event without an applied stamp fails closed."""

    def test_backdated_end_applied_today_is_historical(self):
        # Business date 2026-12-17, applied 2026-12-18: the
        # tenure's end (valid_to = business date, applied
        # stamp = today) HAS taken effect in the envelope this
        # transaction produces; anchoring the split on the
        # business date mis-kills it as NOT_YET_EFFECTIVE.
        state = _base_state()
        state["registry"] = {"ml-1": _registry_body(
            "ml-1", "cyc-1", "2026-12-01", None, True)}
        ended = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_at="2026-12-18T02:00:00+00:00")
        state["tenures"] = {"rr-ended": ended}
        section = _section_for_domain(
            state, "SAME_DAY_ROLE_AS_OF_T", "2026-12-17",
            as_of_date="2026-12-18")
        self.assertEqual(
            [b["role_record_id"]
             for b in section["historical_records"]],
            ["rr-ended"])
        self.assertEqual(section["records"], [])

    def test_future_business_end_applied_today_is_blocked(self):
        # Batch 3, corrected ruling (Mira #15 comment
        # 7881476248): the split-anchor form this test used to
        # pin is WITHDRAWN.  A revocation whose business end
        # date is the producing command's own FUTURE business
        # date (2026-12-22) applied today (2026-12-20)
        # violates TM-03: the whole command is BLOCKED at the
        # write-set entry, and the section itself refuses the
        # future-dated tenure as NOT_YET_EFFECTIVE -- both
        # legs of the conjunctive end test anchor on the
        # applied day, so the tenure is neither an active
        # tenure nor an ended historical tenure in today's
        # envelope.  (The probe's REVOKE_ROLE business date
        # was re-timed to 2026-12-18, not later than its
        # applied day.)
        state = _base_state()
        state["registry"] = {"ml-1": _registry_body(
            "ml-1", "cyc-1", "2026-12-01", None, True)}
        ended = _tenure(
            "rr-future-end", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-22",
            revoked_at="2026-12-20T02:00:00+00:00")
        state["tenures"] = {"rr-future-end": ended}
        with self.assertRaises(Slice2Blocked):
            _section_for_domain(
                state, "SAME_DAY_ROLE_AS_OF_T", "2026-12-22",
                as_of_date="2026-12-20")

    def test_change_event_without_applied_stamp_fails_closed(self):
        state = _base_state()
        state["registry"] = {"ml-1": _registry_body(
            "ml-1", "cyc-1", "2026-12-01", None, True)}
        orphan = {
            "record_kind": "ROLE_CHANGE_EVENT",
            "role_change_event_id": "chg-orphan",
            "mainline_id": "ml-1", "identity_cycle_id": "cyc-1",
            "role_type": "FORMAL_LEADER",
            "business_effective_date": "2026-12-18"}
        state["change_events"] = [orphan]
        state["change_applied_at"] = {}
        with self.assertRaises(Slice2Blocked):
            _section_for_domain(
                state, "SAME_DAY_ROLE_AS_OF_T", "2026-12-18",
                as_of_date="2026-12-18")


class ContainsDerivationTest(unittest.TestCase):
    """Item 5 / ruling (a): SS2.4 rule 3 is derived from the
    envelope's own records' applied stamps (origin /
    last_change), never from any ledger event of the domain."""

    def _helper(self):
        from engines.cmd_engine.write_set import (
            _section_records_changed_on)
        return _section_records_changed_on

    def test_record_level_derivation(self):
        changed_on = self._helper()
        old = datetime(2026, 12, 17, 2, 0, tzinfo=timezone.utc)
        today = datetime(2026, 12, 18, 2, 0, tzinfo=timezone.utc)
        self.assertFalse(changed_on(
            {"record_applied_stamps": {("REGISTRY_RECORD", "ml-1",
                                        "cyc-1"): (old, old)}},
            "2026-12-18"))
        self.assertTrue(changed_on(
            {"record_applied_stamps": {("REGISTRY_RECORD", "ml-1",
                                        "cyc-1"): (old, today)}},
            "2026-12-18"))
        self.assertTrue(changed_on(
            {"record_applied_stamps": {("REGISTRY_RECORD", "ml-1",
                                        "cyc-1"): (today, today)}},
            "2026-12-18"))
        self.assertFalse(changed_on({}, "2026-12-18"))
        self.assertFalse(changed_on(
            {"record_applied_stamps": {}}, "2026-12-18"))


if __name__ == "__main__":
    unittest.main()
