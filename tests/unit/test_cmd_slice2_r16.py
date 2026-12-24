"""CMD slice-2 round-13 residual fix batch 3 (Mira #15 comments
7881341400 + 7881476248, NOT PASS on head ee0673d6): the
corrected dual-anchor ruling, the four items of 7881341400 and
the four supplementary groups of 7881476248, each pinned by a
counter-example that is red on ee0673d6 and green after the fix.

Ruling (corrected, 7881476248; the max(anchor, business_date)
form of 7881341400 is WITHDRAWN): the SAME_DAY tenure split
anchors BOTH legs of the conjunctive end test on the section
trade_date (= the producing transaction's applied local date);
section_valid_date is abolished as a second anchor and is
恒等于 the anchor.  A future business date
(business_effective_date after the applied local date) is a
TM-03 violation: the entry guard in the write set BLOCKS the
whole command (the end-to-end probe pin claimed here in
batch 3 did not exist then -- batch 4 adds the probe step
slice2-fix17-tm03-future-business-date-blocked), the section
refuses the future-dated end as NOT_YET_EFFECTIVE, and the
validator anchors its historical guard on section_date alone.
An already-ended tenure still never mis-kills the later
backdated command that produced the envelope (Mira's shape:
business 2026-12-17, applied 2026-12-20, valid_to 2026-12-18
is historical in that envelope).

7881341400 item 1  the COMMAND production leg validates the
    baseline coverage attestation exactly like the
    INITIALIZATION leg (bound source ref / key set / content
    digest) and carries the attested ref into the envelope;
    the bare status string certifies nothing on either leg.
    (Store-level: pinned end-to-end by the probe step
    slice2-fix16-command-attestation-bound; the pure
    attestation validator is extended under group 3 below.)
7881341400 item 2 + supplementary group 4  the coverage
    validator closes its containers and its shape discipline:
    enumerated_object_keys / items / records /
    historical_records / same_day_role_changes / diagnostics
    of a non-list type are contract refusals, never bare
    TypeErrors; whitespace-padded refs, evidence entries,
    reason codes and ObjectKey components are refused; an
    evidence list holding only "latest" is refused; an
    unknown domain is refused before any closed-set lookup;
    mixed-type field names cannot crash the extra-field sort;
    record bodies are dict + key guarded; valid_to /
    section_date / section_valid_date are strict ISO dates
    (round-trip equality) and a non-empty end stamp must be
    an aware ISO timestamp -- malformed shapes refuse, a
    malformed revoked stamp never masks the ended leg, and
    historical_records without any guard date refuse instead
    of skipping the guard.
7881341400 item 3  the PRIOR T-1 point-in-time body resets
    ALL the end fields (valid_to,
    revoked_or_replaced_trade_date, revoked_cmd_applied_at,
    ended_trade_date, ended_cmd_applied_at) on both the
    command-path and the initialization sections.  The r15
    helper hardcoded the two business end dates to None,
    which masked the leak; these tests use real REPLACE /
    END shapes whose end dates are set.
7881341400 item 4 + supplementary group 1  the PRIOR UB-12
    applied gates check BOTH ends, anchored on T (the
    section's business date), not on T-1: a registry cycle
    whose origin was applied on/after T never enters the T-1
    universe; a tenure whose origin was applied before T
    (weekend applied included: prev Friday, origin Saturday,
    T Monday) is a T-1 object; a tenure whose LAST CHANGE
    was applied on/after T enters only as its T-1 version
    body from tenure_versions -- the current body never
    enters raw, and without an earlier version the section
    fails closed; the historical classification reads the
    same rolled-back body; a baseline tenure with no ledger
    applied stamps is never VERIFIED_PRESENT -- its slot is
    UNKNOWN (UB-13).
Supplementary group 3  the baseline attestation shape is
    closed: the UNKNOWN branch validates the enumerated keys
    (ObjectKey shape + canonical strictly ascending order)
    and the exact-bool enumeration_is_empty equality instead
    of returning after the ref/digest check; a VERIFIED
    attestation must carry enumeration_is_empty; the
    enumeration field set is the closed five fields.

Pure value inputs only (no doubles at any layer); the
store-level legs (7881341400 item 1, and -- from batch 4 --
the TM-03 entry guard, probe step
slice2-fix17-tm03-future-business-date-blocked) live in
runtime/cmd_slice2_probe.py.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    UnifiedFormalRecordHeader,
    canonical_encode,
    sha256_hex,
)
from engines.cmd_engine.write_set import (
    Slice2Blocked,
    _build_snapshot_coverage,
    _initialization_section,
    _require_attested_coverage,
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


def _role_coverage(domain, universe, records, historical=()):
    return _build_snapshot_coverage(
        domain, universe_keys=universe, records=records,
        historical_records=historical,
        snapshot_version=f"{domain}:v2",
        ledger_as_of_iso=AS_OF, enumeration_verified=True,
        enumeration_source_ref=(
            f"snapshot-reduction:{domain}:2026-12-18T01:25:00+00:00"))


def _validate(enumeration, items, records, status="VERIFIED",
              legal_empty=False, historical=(), changes=(),
              domain="FORMAL_FADE_CMD", **kwargs):
    return _validate_snapshot_coverage(
        domain, enumeration=enumeration, items=items,
        records=records, historical_records=historical,
        same_day_role_changes=changes, coverage_status=status,
        is_verified_legal_empty=legal_empty, **kwargs)


def _cmd_hdr(record_source, origin_at, last_at=None):
    last_at = origin_at if last_at is None else last_at
    return UnifiedFormalRecordHeader.for_cmd(
        origin_command_id="cmd-r16-1",
        origin_approval_ref="app-r16-1",
        origin_cmd_applied_at=origin_at,
        last_change_command_id="cmd-r16-2",
        last_change_approval_ref="app-r16-2",
        last_change_cmd_applied_at=last_at,
        record_source=record_source,
    ).to_json_dict()


def _base_hdr(record_source):
    return UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref="asset-r16",
        baseline_source_digest="a" * 64,
        initialization_manifest_ref="init-r16",
        record_source=record_source,
    ).to_json_dict()


def _registry_body(mid, cycle, valid_from, valid_to, is_live,
                   *, origin_at=None, last_at=None):
    hdr = (_cmd_hdr("CMD_IDENTITY", origin_at, last_at)
           if origin_at is not None else _base_hdr("CMD_IDENTITY"))
    return {
        "record_kind": "REGISTRY_RECORD", "mainline_id": mid,
        "identity_cycle_id": cycle, "valid_from": valid_from,
        "valid_to": valid_to, "is_live": is_live,
        **hdr,
    }


def _tenure(rid, mid, cycle, role, valid_from, valid_to,
            revoked_stamp=None, ended_stamp=None,
            revoked_date=None, ended_date=None,
            origin_at=None, last_at=None, baseline=False):
    if baseline:
        hdr = _base_hdr("CMD_ROLE")
    else:
        _o = origin_at or datetime(2026, 12, 10, 2, 0, tzinfo=timezone.utc)
        _l = last_at or _o
        hdr = _cmd_hdr("CMD_ROLE", _o, _l)
    return {
        "record_kind": "ROLE_TENURE", "role_record_id": rid,
        "mainline_id": mid, "identity_cycle_id": cycle,
        "role_type": role,
        "stock_id": f"stk-{rid}",
        "valid_from": valid_from, "valid_to": valid_to,
        "effective_from": valid_from,
        "revoked_or_replaced_trade_date": revoked_date,
        "revoked_cmd_applied_at": revoked_stamp,
        "ended_trade_date": ended_date,
        "ended_cmd_applied_at": ended_stamp,
        **hdr,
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


class SameAnchorRulingTest(unittest.TestCase):
    """Corrected ruling (7881476248): both legs of the
    conjunctive end test anchor on the section trade_date;
    a future business date never enters the envelope."""

    def _state(self, body):
        state = _base_state()
        state["registry"] = {"ml-1": _registry_body(
            "ml-1", "cyc-1", "2026-12-01", None, True)}
        state["tenures"] = {body["role_record_id"]: body}
        return state

    def test_mid_window_end_is_historical(self):
        # Mira's hand-run shape: business 2026-12-17, applied
        # anchor 2026-12-20, valid_to 2026-12-18 between them,
        # end stamp applied 2026-12-20.  The tenure HAS ended
        # by the applied day; anchoring the valid leg on the
        # business date mis-kills the whole command BLOCKED.
        body = _tenure(
            "rr-mid", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-18",
            revoked_stamp="2026-12-20T02:00:00+00:00")
        section = _section_for_domain(
            self._state(body), "SAME_DAY_ROLE_AS_OF_T",
            "2026-12-17", as_of_date="2026-12-20")
        self.assertEqual(
            [b["role_record_id"]
             for b in section["historical_records"]], ["rr-mid"])
        self.assertEqual(section["records"], [])
        # section_valid_date is abolished as a second anchor:
        # it is the anchor itself, never the business date.
        self.assertEqual(section["section_date"], "2026-12-20")
        self.assertEqual(section["section_valid_date"],
                         "2026-12-20")

    def test_future_business_end_is_blocked(self):
        # The withdrawn max() form admitted exactly this
        # shape: a revocation whose business end date is the
        # producing command's own FUTURE business date
        # (2026-12-22) applied today (2026-12-20) was filed
        # historical in today's envelope.  TM-03: a future
        # business date is BLOCKED, never historical.
        body = _tenure(
            "rr-future-end", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-22",
            revoked_stamp="2026-12-20T02:00:00+00:00")
        with self.assertRaises(Slice2Blocked):
            _section_for_domain(
                self._state(body), "SAME_DAY_ROLE_AS_OF_T",
                "2026-12-22", as_of_date="2026-12-20")

    def test_backdated_end_still_historical(self):
        # Control: a backdated end (business 2026-12-17,
        # applied 2026-12-18) is historical in the envelope
        # its application produces, on both heads.
        body = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-18T02:00:00+00:00")
        section = _section_for_domain(
            self._state(body), "SAME_DAY_ROLE_AS_OF_T",
            "2026-12-17", as_of_date="2026-12-18")
        self.assertEqual(
            [b["role_record_id"]
             for b in section["historical_records"]],
            ["rr-ended"])
        self.assertEqual(section["records"], [])

    def _prior_coverage(self, historical):
        return _role_coverage(
            "PRIOR_ROLE_T_MINUS_1",
            [("ml-1", "cyc-1", "FORMAL_LEADER")], [],
            historical=historical)

    def test_validator_anchors_valid_leg_on_section_date(self):
        # A stale split anchor (section_valid_date 2026-12-22)
        # must not legitimise an end whose business date
        # (2026-12-21) is after the section date (2026-12-20):
        # the validator reads the valid leg against
        # section_date alone.
        body = _tenure(
            "rr-late", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-21",
            revoked_stamp="2026-12-20T02:00:00+00:00")
        enumeration, items, status, legal_empty = \
            self._prior_coverage([body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[body],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-20",
                      section_valid_date="2026-12-22")


class ValidatorContainerClosureTest(unittest.TestCase):
    """7881341400 item 2 + supplementary group 4: non-list
    containers, unknown domains, mixed-type field names and
    non-record bodies are contract refusals, never bare
    TypeError / KeyError escapes."""

    def _valid(self):
        return _fade_coverage([FADE, EXIT_CONFIRMED],
                              [("ml-1", "cyc-1")])

    def test_enumerated_object_keys_scalar_refused(self):
        enumeration, items, _s, _e = self._valid()
        for bad in (5, None):
            broken = dict(enumeration,
                          enumerated_object_keys=bad)
            with self.assertRaises(
                    Slice2Blocked,
                    msg=f"enumerated_object_keys={bad!r}"):
                _validate(broken, items, [FADE, EXIT_CONFIRMED])

    def test_items_scalar_refused(self):
        enumeration, _items, _s, _e = self._valid()
        for bad in (5, None):
            with self.assertRaises(
                    Slice2Blocked, msg=f"items={bad!r}"):
                _validate(enumeration, bad, [FADE, EXIT_CONFIRMED])

    def test_records_scalar_refused(self):
        enumeration, items, _s, _e = self._valid()
        with self.assertRaises(Slice2Blocked):
            _validate(enumeration, items, 5)

    def test_diagnostics_scalar_refused(self):
        enumeration, items, _s, _e = self._valid()
        with self.assertRaises(Slice2Blocked):
            _validate(enumeration, items, [FADE, EXIT_CONFIRMED],
                      diagnostics=5)

    def test_historical_records_scalar_refused(self):
        body = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_stamp="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = _role_coverage(
            "PRIOR_ROLE_T_MINUS_1",
            [("ml-1", "cyc-1", "FORMAL_LEADER")], [],
            historical=[body])
        with self.assertRaises(Slice2Blocked):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=5,
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_same_day_role_changes_scalar_refused(self):
        active = _tenure(
            "rr-live", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None)
        enumeration, items, status, legal_empty = _role_coverage(
            "SAME_DAY_ROLE_AS_OF_T",
            [("ml-1", "cyc-1", "FORMAL_LEADER")], [active])
        with self.assertRaises(Slice2Blocked):
            _validate(enumeration, items, [active], status=status,
                      legal_empty=legal_empty, changes=5,
                      domain="SAME_DAY_ROLE_AS_OF_T",
                      section_date="2026-12-18")

    def test_unknown_domain_refused(self):
        enumeration, items, _s, _e = self._valid()
        with self.assertRaises(Slice2Blocked):
            _validate(enumeration, items, [FADE, EXIT_CONFIRMED],
                      domain="NOPE_DOMAIN")

    def test_mixed_type_extra_fields_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = dict(enumeration)
        broken[1] = "x"
        broken["zzz"] = 1
        with self.assertRaises(Slice2Blocked):
            _validate(broken, items, [FADE, EXIT_CONFIRMED])

    def test_historical_body_not_a_record_refused(self):
        body = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_stamp="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = _role_coverage(
            "PRIOR_ROLE_T_MINUS_1",
            [("ml-1", "cyc-1", "FORMAL_LEADER")], [],
            historical=[body])
        with self.assertRaises(Slice2Blocked):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[5],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_historical_body_missing_valid_to_refused(self):
        body = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_stamp="2026-12-16T02:00:00+00:00")
        broken = {k: v for k, v in body.items()
                  if k != "valid_to"}
        enumeration, items, status, legal_empty = _role_coverage(
            "PRIOR_ROLE_T_MINUS_1",
            [("ml-1", "cyc-1", "FORMAL_LEADER")], [],
            historical=[broken])
        with self.assertRaises(Slice2Blocked):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[broken],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")


class PaddedValueRefusalTest(unittest.TestCase):
    """7881341400 item 2 (second half): whitespace-padded
    values are not fixed references, evidence, reason codes
    or components, and an evidence list holding only the
    implicit token "latest" is implicit."""

    def _valid(self):
        return _fade_coverage([FADE, EXIT_CONFIRMED],
                              [("ml-1", "cyc-1")])

    def test_padded_item_source_ref_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0],
                       source_snapshot_ref=f" {VERSION} ")]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_padded_enumeration_ref_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = dict(enumeration,
                      enumeration_source_ref=f" {ENUM_REF} ")
        with self.assertRaises(CmdContractError):
            _validate(broken, items, [FADE, EXIT_CONFIRMED])

    def test_padded_evidence_entry_refused(self):
        enumeration, items, _s, _e = self._valid()
        broken = [dict(items[0], evidence_refs=[
            " fade-1 ", VERSION, "lexit-1"])]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [FADE, EXIT_CONFIRMED])

    def test_latest_only_evidence_refused(self):
        enumeration, items, status, legal_empty = _fade_coverage(
            [], [("ml-9", "cyc-9")])
        broken = [dict(items[0], evidence_refs=["latest"])]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [], status=status,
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

    def test_padded_reason_code_refused(self):
        enumeration, items = self._unknown_pair()
        padded = " ENUMERATION_UNVERIFIED "
        broken = [dict(items[0], reason_code=padded)]
        diagnostic = {"code": padded, "message": "x",
                      "field": None, "key": ("ml-1", "cyc-1")}
        with self.assertRaises(CmdContractError):
            _validate(enumeration, broken, [], status="UNKNOWN",
                      legal_empty=None, diagnostics=(diagnostic,))

    def test_padded_component_refused(self):
        key = {"domain": "FORMAL_FADE_CMD",
               "components": [" ml-1", "cyc-1"]}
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


class AttestationShapeClosureTest(unittest.TestCase):
    """Supplementary group 3: the baseline attestation shape
    is closed on BOTH branches -- the UNKNOWN branch validates
    keys and the is_empty equality instead of returning after
    the ref/digest check, VERIFIED requires is_empty, the
    field set is the closed five, and a padded ref is not a
    fixed reference."""

    def _keys(self, keys):
        return [{"domain": "FORMAL_FADE_CMD",
                 "components": list(k)} for k in keys]

    def _unknown(self, keys, is_empty):
        return {"coverage_enumeration": {
            "enumeration_status": "UNKNOWN",
            "enumeration_source_ref": None,
            "enumeration_source_digest": None,
            "enumerated_object_keys": self._keys(keys),
            "enumeration_is_empty": is_empty}}

    def _verified(self, keys, **overrides):
        enumeration = {
            "enumeration_status": "VERIFIED",
            "enumeration_source_ref":
                "init-manifest-1:FORMAL_FADE_CMD",
            "enumeration_source_digest": sha256_hex(
                canonical_encode(tuple(keys))),
            "enumerated_object_keys": self._keys(keys),
            "enumeration_is_empty": len(keys) == 0,
        }
        enumeration.update(overrides)
        return {"coverage_enumeration": enumeration}

    def test_unknown_garbage_keys_refused(self):
        for bad in ("junk", [{"domain": "FORMAL_FADE_CMD",
                              "components": ["ml-1"]}]):
            coverage = self._unknown([], True)
            coverage["coverage_enumeration"][
                "enumerated_object_keys"] = bad
            coverage["coverage_enumeration"][
                "enumeration_is_empty"] = bad == []
            with self.assertRaises(
                    CmdContractError, msg=f"keys={bad!r}"):
                _require_attested_coverage(
                    "FORMAL_FADE_CMD", coverage)

    def test_unknown_keys_not_ascending_refused(self):
        coverage = self._unknown(
            [("ml-2", "cyc-9"), ("ml-1", "cyc-1")], False)
        with self.assertRaises(CmdContractError):
            _require_attested_coverage("FORMAL_FADE_CMD", coverage)

    def test_unknown_is_empty_non_bool_refused(self):
        coverage = self._unknown([], "false")
        with self.assertRaises(CmdContractError):
            _require_attested_coverage("FORMAL_FADE_CMD", coverage)

    def test_unknown_is_empty_contradiction_refused(self):
        coverage = self._unknown([], False)
        with self.assertRaises(CmdContractError):
            _require_attested_coverage("FORMAL_FADE_CMD", coverage)

    def test_verified_missing_is_empty_refused(self):
        coverage = self._verified([("ml-1", "cyc-1")])
        del coverage["coverage_enumeration"][
            "enumeration_is_empty"]
        with self.assertRaises(CmdContractError):
            _require_attested_coverage("FORMAL_FADE_CMD", coverage)

    def test_extra_enumeration_field_refused(self):
        for coverage in (
                self._verified([("ml-1", "cyc-1")],
                               attestation_note="trust me"),
                self._unknown([], True)):
            coverage["coverage_enumeration"][
                "attestation_note"] = "trust me"
            with self.assertRaises(CmdContractError):
                _require_attested_coverage(
                    "FORMAL_FADE_CMD", coverage)

    def test_padded_attestation_ref_refused(self):
        coverage = self._verified(
            [("ml-1", "cyc-1")],
            enumeration_source_ref=" init-manifest-1:FORMAL_FADE_CMD ")
        with self.assertRaises(CmdContractError):
            _require_attested_coverage("FORMAL_FADE_CMD", coverage)

    def test_well_formed_attestations_pass(self):
        # Controls: the closed shape refuses nothing honest.
        _require_attested_coverage(
            "FORMAL_FADE_CMD", self._unknown([], True))
        _require_attested_coverage(
            "FORMAL_FADE_CMD",
            self._unknown([("ml-1", "cyc-1")], False))
        _require_attested_coverage(
            "FORMAL_FADE_CMD",
            self._verified([("ml-1", "cyc-1")]))


class PriorBodyResetTest(unittest.TestCase):
    """7881341400 item 3: the T-1 point-in-time body resets
    the business end dates too -- real REPLACE / END shapes,
    whose end dates the r15 helper hardcoded to None."""

    def _state_with_ml2(self, body):
        state = _base_state()
        registry = _registry_body("ml-2", "cyc-1", "2026-12-01",
                                  None, True)
        state["registry_versions"] = [registry]
        state["registry"] = {"ml-2": registry}
        stamped = {**body, **_cmd_hdr(
            "CMD_ROLE", _stamp(2026, 12, 10), _stamp(2026, 12, 16))}
        state["tenures"] = {stamped["role_record_id"]: stamped}
        state["tenure_versions"] = [stamped]
        return state

    def _assert_fully_reset(self, body):
        self.assertIsNone(body["valid_to"])
        self.assertIsNone(body["revoked_or_replaced_trade_date"])
        self.assertIsNone(body["revoked_cmd_applied_at"])
        self.assertIsNone(body["ended_trade_date"])
        self.assertIsNone(body["ended_cmd_applied_at"])

    def test_command_path_replace_shape_dates_reset(self):
        # Real REPLACE shape: the old segment was replaced
        # effective T (business end date = T, applied stamp =
        # T); at T-1 it was still the active tenure, and the
        # M11 active shape carries both end dates as None.
        old = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-18T02:00:00+00:00",
            revoked_date="2026-12-18")
        section = _section_for_domain(
            self._state_with_ml2(old), "PRIOR_ROLE_T_MINUS_1",
            "2026-12-18", prev_trade_date="2026-12-17")
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(len(section["records"]), 1)
        self._assert_fully_reset(section["records"][0])
        # ... and the produced coverage validates end to end.
        enumeration, items, status, legal_empty = _role_coverage(
            "PRIOR_ROLE_T_MINUS_1", section["universe_keys"],
            section["records"],
            historical=section["historical_records"])
        _validate(enumeration, items, section["records"],
                  status=status, legal_empty=legal_empty,
                  historical=section["historical_records"],
                  domain="PRIOR_ROLE_T_MINUS_1",
                  section_date="2026-12-17")

    def test_command_path_end_shape_dates_reset(self):
        # Real END shape: a normal end effective T carries
        # ended_trade_date = T; the T-1 body must not keep it.
        old = _tenure(
            "rr-ended", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            ended_stamp="2026-12-18T02:00:00+00:00",
            ended_date="2026-12-18")
        section = _section_for_domain(
            self._state_with_ml2(old), "PRIOR_ROLE_T_MINUS_1",
            "2026-12-18", prev_trade_date="2026-12-17")
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(len(section["records"]), 1)
        self._assert_fully_reset(section["records"][0])

    def test_initialization_path_replace_shape_is_ub13(self):
        # RE-JUDGED by round-13 residual fix batch 4
        # (7882421478 item 1): this test originally asserted
        # the initialization leg files the REPLACE-shaped
        # baseline tenure into records with the five end
        # fields reset.  That was the narrowed reading Mira
        # withdrew -- a baseline tenure carries no CMD
        # applied stamps, so on the initialization leg its
        # slot is UNKNOWN and it enters NEITHER records NOR
        # historical_records; the reset shape remains a
        # command-path-only pin (the two tests above).
        registry = [_registry_body("ml-2", "cyc-1", "2026-12-01",
                                   None, True)]
        old = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-18T02:00:00+00:00",
            revoked_date="2026-12-18")
        section = _initialization_section(
            "PRIOR_ROLE_T_MINUS_1", [],
            registry_records=registry, shared_role_records=[old],
            prev_trade_date="2026-12-17",
            business_date="2026-12-18")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(
            section["unknown_reasons"],
            {("ml-2", "cyc-1", "FORMAL_LEADER"):
             "BASELINE_CMD_TIME_UNAVAILABLE"})


class PriorAppliedGateBothEndsTest(unittest.TestCase):
    """7881341400 item 4 + supplementary group 1: the UB-12
    gates read origin AND last_change, both anchored on T;
    slots obey the same origin gate; a no-stamp baseline
    tenure is UNKNOWN (UB-13), never VERIFIED_PRESENT."""

    def _state(self, registry_mid="ml-2", *, reg_origin=None, reg_last=None):
        state = _base_state()
        registry = _registry_body(
            registry_mid, "cyc-1", "2026-12-01", None, True,
            origin_at=reg_origin, last_at=reg_last)
        state["registry_versions"] = [registry]
        state["registry"] = {registry_mid: registry}
        return state

    def test_slot_origin_applied_on_t_excluded(self):
        state = self._state(
            "ml-4", reg_origin=_stamp(2026, 12, 21),
            reg_last=_stamp(2026, 12, 21))
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-21",
            prev_trade_date="2026-12-18")
        self.assertEqual(section["universe_keys"], [])

    def test_slot_origin_weekend_applied_included(self):
        # Control: origin applied Saturday, T Monday -- the
        # cycle existed before T and its slot is enumerated.
        state = self._state(
            "ml-4", reg_origin=_stamp(2026, 12, 19),
            reg_last=_stamp(2026, 12, 19))
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-21",
            prev_trade_date="2026-12-18")
        self.assertEqual(
            set(section["universe_keys"]),
            {("ml-4", "cyc-1", "FORMAL_LEADER"),
             ("ml-4", "cyc-1", "FORMAL_ZHONGJUN")})

    def test_tenure_origin_weekend_applied_enters_records(self):
        state = self._state("ml-3")
        body = _tenure(
            "rr-weekend", "ml-3", "cyc-1", "FORMAL_LEADER",
            "2026-12-16", None,
            origin_at=_stamp(2026, 12, 19),
            last_at=_stamp(2026, 12, 19))
        state["tenures"] = {"rr-weekend": body}
        state["tenure_versions"] = [body]
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-21",
            prev_trade_date="2026-12-18")
        self.assertEqual(
            [b["role_record_id"] for b in section["records"]],
            ["rr-weekend"])
        self.assertEqual(section["historical_records"], [])

    def test_last_change_on_t_rolls_back_to_t_minus_1_version(self):
        creation = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            origin_at=_stamp(2026, 12, 10),
            last_at=_stamp(2026, 12, 10))
        ended = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-18T02:00:00+00:00",
            revoked_date="2026-12-18",
            origin_at=_stamp(2026, 12, 10),
            last_at=_stamp(2026, 12, 18))
        state = self._state()
        state["tenures"] = {"rr-old": ended}
        state["tenure_versions"] = [creation, ended]
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(len(section["records"]), 1)
        body = section["records"][0]
        self.assertIsNone(body["valid_to"])
        self.assertIsNone(body["revoked_or_replaced_trade_date"])
        self.assertIsNone(body["revoked_cmd_applied_at"])

    def test_last_change_on_t_without_earlier_version_fails_closed(self):
        ended = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-18T02:00:00+00:00",
            revoked_date="2026-12-18",
            origin_at=_stamp(2026, 12, 10),
            last_at=_stamp(2026, 12, 18))
        state = self._state()
        state["tenures"] = {"rr-old": ended}
        state["tenure_versions"] = [ended]
        with self.assertRaises(Slice2Blocked):
            _section_for_domain(
                state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
                prev_trade_date="2026-12-17")

    def test_no_stamp_tenure_slot_is_unknown(self):
        # UB-13: an INITIALIZATION_BASELINE tenure carries no CMD
        # applied time (origin_cmd_applied_at=None,
        # is_cmd_effective=None); its slot is UNKNOWN.
        body = _tenure(
            "rr-baseline", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None, baseline=True)
        state = self._state()
        state["tenures"] = {"rr-baseline": body}
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(
            section["unknown_reasons"],
            {("ml-2", "cyc-1", "FORMAL_LEADER"):
             "BASELINE_CMD_TIME_UNAVAILABLE"})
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
                    "2026-12-18T01:25:00+00:00"),
                unknown_reasons=section["unknown_reasons"])
        by_key = {tuple(i["object_key"]["components"]): i
                  for i in items}
        self.assertEqual(
            by_key[("ml-2", "cyc-1", "FORMAL_LEADER")][
                "coverage_state"], "UNKNOWN")
        self.assertEqual(status, "UNKNOWN")


class HistoricalMalformedTest(unittest.TestCase):
    """Supplementary group 4: malformed dates and stamps
    refuse -- they never fall back to a lexicographic or
    valid_to-only reading, and a malformed revoked stamp
    never masks the ended leg."""

    def _state(self, body):
        state = _base_state()
        state["registry"] = {"ml-1": _registry_body(
            "ml-1", "cyc-1", "2026-12-01", None, True)}
        state["tenures"] = {body["role_record_id"]: body}
        return state

    def test_naive_future_stamp_refused_in_section(self):
        # A naive stamp is unparseable as an aware moment;
        # the pre-fix form ignored it and filed the tenure
        # historical on the valid_to leg alone -- a future
        # end written naive walked straight through.
        body = _tenure(
            "rr-naive", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-25T02:00:00")
        with self.assertRaises(Slice2Blocked):
            _section_for_domain(
                self._state(body), "SAME_DAY_ROLE_AS_OF_T",
                "2026-12-17", as_of_date="2026-12-20")

    def test_malformed_revoked_stamp_never_masks_ended(self):
        body = _tenure(
            "rr-masked", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_stamp=5,
            ended_stamp="2026-12-16T02:00:00+00:00")
        with self.assertRaises(Slice2Blocked):
            _section_for_domain(
                self._state(body), "SAME_DAY_ROLE_AS_OF_T",
                "2026-12-17", as_of_date="2026-12-20")

    def _prior_coverage(self, historical):
        return _role_coverage(
            "PRIOR_ROLE_T_MINUS_1",
            [("ml-1", "cyc-1", "FORMAL_LEADER")], [],
            historical=historical)

    def test_malformed_valid_to_refused_by_validator(self):
        body = _tenure(
            "rr-bad-date", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16x",
            revoked_stamp="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = \
            self._prior_coverage([body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[body],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_int_valid_to_refused_by_validator(self):
        body = _tenure(
            "rr-int-date", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", 5,
            revoked_stamp="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = \
            self._prior_coverage([body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[body],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_malformed_section_date_refused(self):
        body = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_stamp="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = \
            self._prior_coverage([body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[body],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-13-01")

    def test_malformed_section_valid_date_refused(self):
        body = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-19",
            revoked_stamp="2026-12-18T02:00:00+00:00")
        enumeration, items, status, legal_empty = \
            self._prior_coverage([body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[body],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-20",
                      section_valid_date="2026-12-2x")

    def test_historical_without_guard_date_refused(self):
        body = _tenure(
            "rr-ended", "ml-1", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_stamp="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = \
            self._prior_coverage([body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[body],
                      domain="PRIOR_ROLE_T_MINUS_1")


if __name__ == "__main__":
    unittest.main()
