"""CMD slice-2 round-13 residual fix batch 4 (Mira #15 comments
7882421478 + 7882515475, NOT PASS on head df627a95): the
initialization-leg UB-13 ruling, the frozen reason code, the
validator bare-exception closures, the in-presence end-shape
validation, the three adjacency items, the registrar pre-check
closure, the diagnostics-element and placeholder-reason-code
closures, and the four registered observations -- each pinned
by a counter-example that is red on df627a95 and green after
the fix (assertion-only pins for the two self-chosen malformed
codes are marked as such).

7882421478 item 1  UB-13 reaches the INITIALIZATION legs: a
    baseline tenure carries no CMD applied stamps by
    construction, so on both role initialization sections its
    slot is UNKNOWN with the frozen reason code and the tenure
    enters NEITHER records NOR historical_records.  (The
    batch-3 form filed initialization baseline tenures into
    records / historical under a narrowed reading; Mira's
    ruling withdraws that reading -- design SS2.9.5 (g) admits
    no initialization exception.)
7882421478 item 2  the no-stamp reason code is the FROZEN
    literal BASELINE_CMD_TIME_UNAVAILABLE (design L340 /
    L5630, contract L196 / L208), never the self-chosen
    ROLE_TENURE_CMD_TIME_MISSING.  The two malformed-shape
    codes ROLE_TENURE_END_DATE_MALFORMED /
    ROLE_TENURE_END_STAMP_MALFORMED are SELF-CHOSEN (marked
    as such below) and are pinned by failure-code value.
7882421478 item 4 + 7882515475 item 2  the coverage validator
    refuses, as contract errors and never as bare exceptions:
    a non-string domain, a diagnostics entry that is not a
    record with a string code (number / None / string / no
    code / code None / unhashable code), a record body whose
    object key carries an unhashable component, and a role
    record body without valid_to.
7882421478 item 6 + 7882515475 item 4  end-field shapes are
    validated IN PRESENCE: a tenure whose valid_to is None
    still has its end dates and end stamps shape-checked (a
    naive future revocation stamp and a malformed ended date
    refuse), and a historical body's two business end dates
    (revoked_or_replaced_trade_date / ended_trade_date) must
    round-trip as strict ISO dates.
7882421478 item 7  the three adjacency items: a mixed slot
    (one stamped tenure, one stamp-less) is UNKNOWN as a
    whole -- the stamped body never legitimises the slot; a
    malformed record_applied stamp refuses instead of
    silently skipping the UB-12 gate; a rolled-back T-1
    version whose object key does not match the current
    body's key refuses instead of silently reading as absent.
7882515475 item 1  the registrar's coverage pre-check refuses
    non-record coverage / enumeration shapes as contract
    errors, never as bare AttributeError (the check lives in
    the pure helper _baseline_enumeration_status).
7882515475 item 3  an UNKNOWN item's reason_code must be a
    code-shaped identifier: the implicit token "latest", the
    placeholder "code" and the garbage "!!!" refuse even with
    a same-code Diagnostic present.
Observations  an UNKNOWN attestation missing the
    enumeration_source_ref / enumeration_source_digest FIELDS
    refuses (absence is not None); a baseline_coverage record
    carrying fields outside the frozen SS2.2.3 SnapshotCoverage
    four-field set refuses; a role tenure body whose valid_from
    is not a strict ISO date refuses at the coverage validator
    and at baseline body-value validation.
7882421478 item 3  the registry document carries the
    retrievable hard-gate lines for the record-head fields
    (origin_cmd_applied_at / last_change_cmd_applied_at) and
    for is_cmd_effective; the lines are pinned here so they
    cannot silently disappear.

Pure value inputs only (no doubles at any layer); the
store-level TM-03 pin lives in runtime/cmd_slice2_probe.py.
"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone
from pathlib import Path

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
    _validate_baseline_body_values,
    _validate_snapshot_coverage,
)

AS_OF = "2026-12-18T01:25:00+00:00"
FROZEN_CODE = "BASELINE_CMD_TIME_UNAVAILABLE"
# SELF-CHOSEN codes (no frozen literal exists for these two
# malformed shapes; the names are this implementation's own,
# stated here per 7882421478 item 2):
SELF_DATE_CODE = "ROLE_TENURE_END_DATE_MALFORMED"
SELF_STAMP_CODE = "ROLE_TENURE_END_STAMP_MALFORMED"
# SELF-CHOSEN codes for the batch-4 adjacency closures:
SELF_APPLIED_STAMP_CODE = "RECORD_APPLIED_STAMP_MALFORMED"
SELF_VERSION_KEY_CODE = "PRIOR_TENURE_VERSION_KEY_MISMATCH"


def _cmd_hdr(record_source, origin_at, last_at=None):
    last_at = origin_at if last_at is None else last_at
    return UnifiedFormalRecordHeader.for_cmd(
        origin_command_id="cmd-r17-1",
        origin_approval_ref="app-r17-1",
        origin_cmd_applied_at=origin_at,
        last_change_command_id="cmd-r17-2",
        last_change_approval_ref="app-r17-2",
        last_change_cmd_applied_at=last_at,
        record_source=record_source,
    ).to_json_dict()


def _base_hdr(record_source):
    return UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref="asset-r17",
        baseline_source_digest="a" * 64,
        initialization_manifest_ref="init-r17",
        record_source=record_source,
    ).to_json_dict()


def _registry_body(mid, cycle, valid_from, valid_to, is_live):
    return {
        "record_kind": "REGISTRY_RECORD", "mainline_id": mid,
        "identity_cycle_id": cycle, "valid_from": valid_from,
        "valid_to": valid_to, "is_live": is_live,
        **_base_hdr("CMD_IDENTITY"),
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


def _prior_state():
    state = _base_state()
    body = _registry_body("ml-2", "cyc-1", "2026-12-01", None, True)
    state["registry_versions"] = [body]
    state["registry"] = {"ml-2": body}
    return state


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


KEY = ("ml-2", "cyc-1", "FORMAL_LEADER")


class InitLegUb13Test(unittest.TestCase):
    """7882421478 item 1: baseline tenures on the
    initialization legs are UB-13 objects -- slot UNKNOWN,
    neither list carries them."""

    def test_prior_init_active_baseline_tenure_is_unknown(self):
        registry = [_registry_body(
            "ml-2", "cyc-1", "2026-12-01", None, True)]
        tenure = _tenure("rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
                         "2026-12-05", None)
        section = _initialization_section(
            "PRIOR_ROLE_T_MINUS_1", [],
            registry_records=registry,
            shared_role_records=[tenure],
            prev_trade_date="2026-12-17",
            business_date="2026-12-18")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(section["unknown_reasons"],
                         {KEY: FROZEN_CODE})

    def test_prior_init_ended_baseline_tenure_is_unknown(self):
        registry = [_registry_body(
            "ml-2", "cyc-1", "2026-12-01", None, True)]
        tenure = _tenure(
            "rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16",
            revoked_stamp="2026-12-16T02:00:00+00:00",
            revoked_date="2026-12-16")
        section = _initialization_section(
            "PRIOR_ROLE_T_MINUS_1", [],
            registry_records=registry,
            shared_role_records=[tenure],
            prev_trade_date="2026-12-17",
            business_date="2026-12-18")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(section["unknown_reasons"],
                         {KEY: FROZEN_CODE})

    def test_same_day_init_baseline_tenure_is_unknown(self):
        registry = [_registry_body(
            "ml-2", "cyc-1", "2026-12-01", None, True)]
        tenure = _tenure("rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
                         "2026-12-05", None)
        section = _initialization_section(
            "SAME_DAY_ROLE_AS_OF_T", [tenure],
            registry_records=registry,
            business_date="2026-12-18")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(section["unknown_reasons"],
                         {KEY: FROZEN_CODE})


class FrozenReasonCodeTest(unittest.TestCase):
    """7882421478 item 2: the frozen literal, and the two
    SELF-CHOSEN malformed codes pinned by value."""

    def test_command_prior_no_stamp_code_is_frozen(self):
        body = _tenure("rr-baseline", "ml-2", "cyc-1",
                       "FORMAL_LEADER", "2026-12-05", None,
                       baseline=True)
        state = _prior_state()
        state["tenures"] = {"rr-baseline": body}
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        self.assertEqual(section["unknown_reasons"],
                         {KEY: FROZEN_CODE})

    def test_malformed_end_codes_carry_their_values(self):
        # Assertion-only pins (green before this batch too):
        # the two malformed codes are SELF-CHOSEN -- no frozen
        # literal exists -- and their failure_code values are
        # pinned here so a silent rename cannot pass.
        body = _tenure(
            "rr-naive", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-25T02:00:00")
        state = _prior_state()
        state["tenures"] = {"rr-naive": body}
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(
                state, "SAME_DAY_ROLE_AS_OF_T", "2026-12-17",
                as_of_date="2026-12-20")
        self.assertEqual(caught.exception.failure_code,
                         SELF_STAMP_CODE)
        bad = _tenure(
            "rr-bad-date", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-16x",
            revoked_stamp="2026-12-16T02:00:00+00:00")
        enumeration, items, status, legal_empty = _role_coverage(
            "PRIOR_ROLE_T_MINUS_1", [KEY], [], historical=[bad])
        with self.assertRaises(Slice2Blocked) as caught:
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty, historical=[bad],
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")
        self.assertEqual(caught.exception.failure_code,
                         SELF_DATE_CODE)


class ValidatorBareExceptionTest(unittest.TestCase):
    """7882421478 item 4 + 7882515475 item 2: bare exceptions
    and silent diagnostics acceptance close as refusals."""

    def _prior_records_coverage(self, records, historical=()):
        return _role_coverage(
            "PRIOR_ROLE_T_MINUS_1", [KEY], records,
            historical=historical)

    def test_unhashable_domain_refused_not_type_error(self):
        enumeration, items, status, legal_empty = \
            self._prior_records_coverage([])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [], status=status,
                      legal_empty=legal_empty,
                      domain=["PRIOR_ROLE_T_MINUS_1"])

    def test_diagnostics_non_record_entries_refused(self):
        enumeration, items, status, legal_empty = \
            self._prior_records_coverage([])
        for entry in (5, None, "CODE", {}, {"code": None},
                      {"code": ["UNHASHABLE"]}):
            with self.subTest(entry=repr(entry)):
                with self.assertRaises(CmdContractError):
                    _validate(
                        enumeration, items, [], status=status,
                        legal_empty=legal_empty,
                        domain="PRIOR_ROLE_T_MINUS_1",
                        diagnostics=[entry])

    def test_unhashable_record_key_component_refused(self):
        body = _tenure("rr-x", ["ml-2"], "cyc-1", "FORMAL_LEADER",
                       "2026-12-05", None)
        enumeration = {
            "enumeration_status": "VERIFIED",
            "enumeration_source_ref":
                "snapshot-reduction:PRIOR_ROLE_T_MINUS_1:"
                "2026-12-18T01:25:00+00:00",
            "enumeration_source_digest": "a" * 64,
            "enumerated_object_keys": [{
                "domain": "PRIOR_ROLE_T_MINUS_1",
                "components": ["ml-2", "cyc-1", "FORMAL_LEADER"]}],
            "enumeration_is_empty": False}
        items = [{
            "object_key": {
                "domain": "PRIOR_ROLE_T_MINUS_1",
                "components": ["ml-2", "cyc-1", "FORMAL_LEADER"]},
            "coverage_state": "VERIFIED_PRESENT",
            "source_snapshot_ref": "snapshot:prior:1",
            "source_digest": "b" * 64,
            "evidence_refs": ["evidence:prior:1"],
            "reason_code": None,
            "observed_at": AS_OF}]
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [body], status="VERIFIED",
                      legal_empty=False,
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_role_body_without_valid_to_refused(self):
        body = _tenure("rr-x", "ml-2", "cyc-1", "FORMAL_LEADER",
                       "2026-12-05", None)
        del body["valid_to"]
        enumeration, items, status, legal_empty = \
            self._prior_records_coverage([body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [body], status=status,
                      legal_empty=legal_empty,
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")


class ReasonCodeShapeTest(unittest.TestCase):
    """7882515475 item 3: placeholder / implicit / garbage
    reason codes refuse even with a same-code Diagnostic."""

    def _unknown_envelope(self, code):
        enumeration = {
            "enumeration_status": "UNKNOWN",
            "enumeration_source_ref": None,
            "enumeration_source_digest": None,
            "enumerated_object_keys": [{
                "domain": "PRIOR_ROLE_T_MINUS_1",
                "components": ["ml-2", "cyc-1", "FORMAL_LEADER"]}],
            "enumeration_is_empty": False}
        items = [{
            "object_key": {
                "domain": "PRIOR_ROLE_T_MINUS_1",
                "components": ["ml-2", "cyc-1", "FORMAL_LEADER"]},
            "coverage_state": "UNKNOWN",
            "source_snapshot_ref": None,
            "source_digest": None,
            "evidence_refs": [],
            "reason_code": code,
            "observed_at": None}]
        diagnostics = [{
            "code": code, "message": "placeholder",
            "field": None, "key": KEY}]
        return enumeration, items, diagnostics

    def test_placeholder_reason_codes_refused(self):
        for code in ("latest", "code", "!!!"):
            with self.subTest(code=code):
                enumeration, items, diagnostics = \
                    self._unknown_envelope(code)
                with self.assertRaises(CmdContractError):
                    _validate(
                        enumeration, items, [], status="UNKNOWN",
                        legal_empty=None,
                        domain="PRIOR_ROLE_T_MINUS_1",
                        diagnostics=diagnostics)

    def test_frozen_reason_code_accepted(self):
        enumeration, items, diagnostics = self._unknown_envelope(
            FROZEN_CODE)
        _validate(enumeration, items, [], status="UNKNOWN",
                  legal_empty=None, domain="PRIOR_ROLE_T_MINUS_1",
                  diagnostics=diagnostics)


class PresentEndShapeTest(unittest.TestCase):
    """7882421478 item 6 + 7882515475 item 4: end shapes are
    validated in presence, on both business end dates too."""

    def _same_day_state(self, body):
        state = _prior_state()
        state["tenures"] = {body["role_record_id"]: body}
        return state

    def test_active_tenure_naive_revoked_stamp_refused(self):
        body = _tenure(
            "rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            revoked_stamp="2027-01-05T02:00:00")
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(
                self._same_day_state(body),
                "SAME_DAY_ROLE_AS_OF_T", "2026-12-18",
                as_of_date="2026-12-18")
        self.assertEqual(caught.exception.failure_code,
                         SELF_STAMP_CODE)

    def test_active_tenure_malformed_ended_date_refused(self):
        body = _tenure(
            "rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None, ended_date="2026-13-40")
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(
                self._same_day_state(body),
                "SAME_DAY_ROLE_AS_OF_T", "2026-12-18",
                as_of_date="2026-12-18")
        self.assertEqual(caught.exception.failure_code,
                         SELF_DATE_CODE)

    def test_validator_active_tenure_naive_stamp_refused(self):
        body = _tenure(
            "rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            revoked_stamp="2027-01-05T02:00:00")
        enumeration, items, status, legal_empty = _role_coverage(
            "PRIOR_ROLE_T_MINUS_1", [KEY], [body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [body], status=status,
                      legal_empty=legal_empty,
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_historical_business_end_dates_must_round_trip(self):
        for field, value in (
                ("revoked_or_replaced_trade_date", "not-a-date"),
                ("ended_trade_date", "2026-02-30")):
            with self.subTest(field=field):
                body = _tenure(
                    "rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
                    "2026-12-05", "2026-12-16",
                    revoked_stamp="2026-12-16T02:00:00+00:00",
                    revoked_date="2026-12-16")
                body[field] = value
                enumeration, items, status, legal_empty = \
                    _role_coverage(
                        "PRIOR_ROLE_T_MINUS_1", [KEY], [],
                        historical=[body])
                with self.assertRaises(CmdContractError):
                    _validate(
                        enumeration, items, [], status=status,
                        legal_empty=legal_empty, historical=[body],
                        domain="PRIOR_ROLE_T_MINUS_1",
                        section_date="2026-12-17")


class AdjacencyTest(unittest.TestCase):
    """7882421478 item 7: the three adjacency closures."""

    def test_mixed_slot_is_unknown_as_a_whole(self):
        nostamp = _tenure("rr-nostamp", "ml-2", "cyc-1",
                          "FORMAL_LEADER", "2026-12-05", None,
                          baseline=True)
        stamped = _tenure("rr-stamped", "ml-2", "cyc-1",
                          "FORMAL_LEADER", "2026-12-05", None,
                          origin_at=_stamp(2026, 12, 10),
                          last_at=_stamp(2026, 12, 10))
        state = _prior_state()
        state["tenures"] = {"rr-nostamp": nostamp,
                            "rr-stamped": stamped}
        section = _section_for_domain(
            state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
            prev_trade_date="2026-12-17")
        self.assertEqual(section["records"], [])
        self.assertEqual(section["historical_records"], [])
        self.assertEqual(section["unknown_reasons"],
                         {KEY: FROZEN_CODE})

    def test_malformed_applied_stamp_refuses(self):
        body = _tenure("rr-badstamp", "ml-2", "cyc-1",
                       "FORMAL_LEADER", "2026-12-05", None,
                       origin_at=_stamp(2026, 12, 10),
                       last_at=_stamp(2026, 12, 10))
        body["origin_cmd_applied_at"] = "garbage-stamp"
        state = _prior_state()
        state["tenures"] = {"rr-badstamp": body}
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(
                state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
                prev_trade_date="2026-12-17")
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_malformed_registry_origin_stamp_refuses(self):
        state = _prior_state()
        reg = {**state["registry"]["ml-2"], **_cmd_hdr(
            "CMD_IDENTITY", _stamp(2026, 12, 10), _stamp(2026, 12, 10))}
        reg["origin_cmd_applied_at"] = "garbage-stamp"
        state["registry_versions"] = [reg]
        state["registry"] = {"ml-2": reg}
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(
                state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
                prev_trade_date="2026-12-17")
        self.assertEqual(caught.exception.failure_code,
                         SELF_APPLIED_STAMP_CODE)

    def test_version_key_mismatch_refuses_not_absent(self):
        ended = _tenure(
            "rr-old", "ml-2", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", "2026-12-17",
            revoked_stamp="2026-12-18T02:00:00+00:00",
            revoked_date="2026-12-18",
            origin_at=_stamp(2026, 12, 10),
            last_at=_stamp(2026, 12, 18))
        alien = _tenure(
            "rr-old", "ml-9", "cyc-1", "FORMAL_LEADER",
            "2026-12-05", None,
            revoked_stamp="2026-12-15T02:00:00+00:00",
            origin_at=_stamp(2026, 12, 10),
            last_at=_stamp(2026, 12, 15))
        state = _prior_state()
        state["tenures"] = {"rr-old": ended}
        state["tenure_versions"] = [alien]
        with self.assertRaises(Slice2Blocked) as caught:
            _section_for_domain(
                state, "PRIOR_ROLE_T_MINUS_1", "2026-12-18",
                prev_trade_date="2026-12-17")
        self.assertEqual(caught.exception.failure_code,
                         SELF_VERSION_KEY_CODE)


class RegistrarPrecheckTest(unittest.TestCase):
    """7882515475 item 1: the registrar pre-check is a
    contract refusal, never a bare AttributeError."""

    def test_non_record_coverage_shapes_refuse(self):
        from engines.cmd_engine.write_set import (
            _baseline_enumeration_status)
        for spec in (
                {"baseline_coverage": "garbage"},
                {"baseline_coverage": 5},
                {"baseline_coverage":
                    {"coverage_enumeration": "garbage"}},
                {"baseline_coverage":
                    {"coverage_enumeration": None}},
                {}):
            with self.subTest(spec=repr(spec)):
                with self.assertRaises(CmdContractError):
                    _baseline_enumeration_status(
                        spec, "FORMAL_FADE_CMD")

    def test_well_formed_precheck_returns_status(self):
        from engines.cmd_engine.write_set import (
            _baseline_enumeration_status)
        spec = {"baseline_coverage": {"coverage_enumeration": {
            "enumeration_status": "UNKNOWN"}}}
        self.assertEqual(
            _baseline_enumeration_status(spec, "FORMAL_FADE_CMD"),
            "UNKNOWN")


class AttestationObservationTest(unittest.TestCase):
    """Registered observations O1 / O2, closed by fix."""

    def _unknown_coverage(self):
        return {"coverage_enumeration": {
            "enumeration_status": "UNKNOWN",
            "enumeration_source_ref": None,
            "enumeration_source_digest": None,
            "enumerated_object_keys": [],
            "enumeration_is_empty": True}}

    def test_unknown_attestation_missing_ref_field_refused(self):
        coverage = self._unknown_coverage()
        del coverage["coverage_enumeration"][
            "enumeration_source_ref"]
        with self.assertRaises(CmdContractError):
            _require_attested_coverage(
                "FORMAL_FADE_CMD", coverage)

    def test_unknown_attestation_missing_digest_field_refused(self):
        coverage = self._unknown_coverage()
        del coverage["coverage_enumeration"][
            "enumeration_source_digest"]
        with self.assertRaises(CmdContractError):
            _require_attested_coverage(
                "FORMAL_FADE_CMD", coverage)

    def test_coverage_extra_top_level_field_refused(self):
        keys = [("ml-1", "cyc-1")]
        digest = sha256_hex(canonical_encode(tuple(keys)))
        coverage = {"coverage_enumeration": {
            "enumeration_status": "VERIFIED",
            "enumeration_source_ref":
                "init-manifest-1:FORMAL_FADE_CMD",
            "enumeration_source_digest": digest,
            "enumerated_object_keys": [
                {"domain": "FORMAL_FADE_CMD",
                 "components": list(k)} for k in keys],
            "enumeration_is_empty": False},
            "bogus_extra_field": 1}
        with self.assertRaises(CmdContractError):
            _require_attested_coverage(
                "FORMAL_FADE_CMD", coverage)


class ValidFromShapeTest(unittest.TestCase):
    """Registered observation O4, closed by fix for role
    tenure bodies: valid_from must be a strict ISO date."""

    def test_validator_malformed_tenure_valid_from_refused(self):
        body = _tenure("rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
                       "2026-13-40", None)
        enumeration, items, status, legal_empty = _role_coverage(
            "PRIOR_ROLE_T_MINUS_1", [KEY], [body])
        with self.assertRaises(CmdContractError):
            _validate(enumeration, items, [body], status=status,
                      legal_empty=legal_empty,
                      domain="PRIOR_ROLE_T_MINUS_1",
                      section_date="2026-12-17")

    def test_baseline_tenure_valid_from_must_be_iso(self):
        body = _tenure("rr-a", "ml-2", "cyc-1", "FORMAL_LEADER",
                       "not-a-date", None)
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                "SAME_DAY_ROLE_AS_OF_T", "ROLE_TENURE", body)


class HardGateRegistryDocTest(unittest.TestCase):
    """7882421478 item 3: the hard-gate lines exist in the
    registry document and stay retrievable."""

    def test_hard_gate_lines_present(self):
        doc = (
            Path(__file__).resolve().parents[2]
            / "docs" / "cmd-slice2-section13-3-registry.md"
        ).read_text(encoding="utf-8")
        lines = doc.splitlines()
        self.assertTrue(any(
            "origin_cmd_applied_at" in line and "硬门" in line
            for line in lines),
            "record-head hard-gate line missing")
        self.assertTrue(any(
            "is_cmd_effective" in line and "硬门" in line
            for line in lines),
            "is_cmd_effective hard-gate line missing")


if __name__ == "__main__":
    unittest.main()
