"""CMD slice-2 round-13 Codex round-2 fix batch 7 (Mira #15
comment 7885386117, corrected merged dispatch superseding
7885252987): pure-value closures for the batch-7 items whose
production entrances are value-level validators / builders.

Covered here (no doubles at any layer -- production functions
over hand-built design-shaped values, the r14-r19 pattern):

* R2-03 -- baseline date strictness at the registration value
  entrance (_validate_baseline_body_values): Registry
  valid_from and non-Live valid_to are strict ISO calendar
  dates with valid_from <= valid_to; Scope valid_from is a
  strict ISO date AND must equal the approved business date.
  On the baseline head bc392e67 the Registry / Scope
  valid_from guards were non-blank-only, so the malformed
  shapes below rode lexicographic comparisons -- red there.
* R2-02 carrying -- the three newly carried baseline kinds
  (FADE_CONFIRMATION_EVENT / LIVE_EXIT_EVENT /
  MAINLINE_ANNOTATION) validate their planner-shaped bodies at
  the same entrance; on bc392e67 the kinds had no carrier at
  all (empty kind sets), so every case here is red there by
  construction (the entrance had no branch for them).
* R2-01 item 2 -- the write-side coverage validator now
  refuses section records whose body key set is not exactly
  the SS2.3.4 closed set (missing field / extra field), where
  bc392e67 checked only record_kind and the object-key fields.
  The envelope is produced by the production builder
  (_build_snapshot_coverage) so the clean shape is the real
  one, never a hand-rolled approximation.
* R2-04 -- the fixed-asset content digests are deterministic,
  member-order insensitive (Scope) and sensitive to every
  bound field, so an in-lock recomputation detects any asset
  drift; the digest functions themselves are new in batch 7
  (absent on bc392e67).

Service-level regressions (T-1 watermark guard, enumeration
combination, baseline seeding against live commands, planner
asset verification) live in
tests/integration/test_cmd_slice2_r20_db.py.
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
    _validate_baseline_body_values,
    _validate_snapshot_coverage,
)

# The two fixed-asset digest functions are imported locally
# inside FixedAssetDigestTest: they are new in batch 7, and a
# module-level import would turn this whole file into a
# collection error on the baseline head instead of letting the
# date / key-set cases below fail one by one on their own
# assertions (the baseline-red discipline of batches 5-6).

DOMAIN_REGISTRY = "REGISTRY_LIVE_IDENTITY"
DOMAIN_SCOPE = "LIVE_SCOPE"
DOMAIN_FADE = "FORMAL_FADE_CMD"
DOMAIN_ANNOTATION = "FORMAL_ANNOTATION"


def _registry(**over):
    body = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-1",
        "identity_cycle_id": "ml-1:cycle-1",
        "canonical_subject_key": "root-1",
        "identity_status": "confirmed",
        "is_live": True,
        "current_scope_version": "scope:ml-1:v1",
        "valid_from": "2026-12-17",
        "valid_to": None,
    }
    body.update(over)
    return body


def _scope(**over):
    body = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": "ml-1",
        "identity_cycle_id": "ml-1:cycle-1",
        "scope_version": "scope:ml-1:v1",
        "member_root_ids": ["root-1"],
        "member_stock_ids": ["000001.SZ"],
        "scope_members_verified": True,
        "member_overrides": [],
        "source_asset_ref": "asset-1",
        "source_version_ref": "v1",
        "source_digest": "a" * 64,
        "source_as_of": "2026-12-17T00:00:00+00:00",
        "source_cutoff_at": "2026-12-17T23:59:59+00:00",
        "root_member_mapping_ref": "asset-1:mapping",
        "valid_from": "2026-12-17",
        "valid_to": None,
    }
    body.update(over)
    return body


class BaselineDateStrictTest(unittest.TestCase):
    """R2-03: malformed / fake / reversed baseline dates are
    refused at the registration value entrance; the clean
    shapes are not false-refused."""

    def test_registry_valid_from_not_a_date_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_REGISTRY, "REGISTRY_RECORD",
                _registry(valid_from="not-a-date"))

    def test_registry_valid_from_fake_calendar_day_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_REGISTRY, "REGISTRY_RECORD",
                _registry(valid_from="2026-02-30"))

    def test_registry_non_live_valid_to_not_a_date_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_REGISTRY, "REGISTRY_RECORD",
                _registry(is_live=False,
                          current_scope_version=None,
                          valid_to="not-a-date"))

    def test_registry_valid_from_after_valid_to_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_REGISTRY, "REGISTRY_RECORD",
                _registry(is_live=False,
                          current_scope_version=None,
                          valid_from="2026-12-21",
                          valid_to="2026-12-20"))

    def test_registry_clean_shapes_pass(self):
        _validate_baseline_body_values(
            DOMAIN_REGISTRY, "REGISTRY_RECORD", _registry())
        _validate_baseline_body_values(
            DOMAIN_REGISTRY, "REGISTRY_RECORD",
            _registry(is_live=False, current_scope_version=None,
                      valid_from="2026-12-01",
                      valid_to="2026-12-20"))

    def test_scope_valid_from_not_a_date_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_SCOPE, "SCOPE_RECORD",
                _scope(valid_from="not-a-date"),
                business_date="2026-12-17")

    def test_scope_valid_from_business_date_mismatch_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_SCOPE, "SCOPE_RECORD", _scope(),
                business_date="2026-12-18")

    def test_scope_clean_shape_passes(self):
        _validate_baseline_body_values(
            DOMAIN_SCOPE, "SCOPE_RECORD", _scope(),
            business_date="2026-12-17")


def _fade(**over):
    body = {
        "record_kind": "FADE_CONFIRMATION_EVENT",
        "fade_event_id": "fade-1",
        "mainline_id": "ml-1",
        "identity_cycle_id": "ml-1:cycle-1",
        "business_effective_date": "2026-12-18",
        "candidate_asset_ref": "asset-fade-1",
        "candidate_version_ref": "v1",
        "candidate_digest": "a" * 64,
        "candidate_live_snapshot_version": "snap-1",
        "candidate_scope_version": "scope:ml-1:v1",
        "evidence_refs": ["ev-1"],
    }
    body.update(over)
    return body


def _exit(**over):
    body = {
        "record_kind": "LIVE_EXIT_EVENT",
        "live_exit_event_id": "exit-1",
        "mainline_id": "ml-1",
        "identity_cycle_id": "ml-1:cycle-1",
        "business_effective_date": "2026-12-18",
        "exit_basis_kind": "CONFIRMED_FORMAL_FADE",
        "related_fade_event_ref": "fade-1",
        "evidence_refs": ["ev-1"],
    }
    body.update(over)
    return body


def _annotation(**over):
    body = {
        "record_kind": "MAINLINE_ANNOTATION",
        "annotation_id": "ann-1",
        "mainline_id": "ml-1",
        "identity_cycle_id": "ml-1:cycle-1",
        "annotation_kind": "OBSERVATION",
        "business_effective_date": "2026-12-18",
        "evidence_refs": ["ev-1"],
        "proposal_ref": "prop-1",
        "proposal_digest": "b" * 64,
    }
    body.update(over)
    return body


class BaselineCarriedKindsTest(unittest.TestCase):
    """R2-02 carrying: the fade / exit / annotation baseline
    bodies are value-validated in their planner shape."""

    def test_fade_clean_passes(self):
        _validate_baseline_body_values(
            DOMAIN_FADE, "FADE_CONFIRMATION_EVENT", _fade())

    def test_fade_candidate_digest_not_hex_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_FADE, "FADE_CONFIRMATION_EVENT",
                _fade(candidate_digest="zz"))

    def test_fade_candidate_version_latest_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_FADE, "FADE_CONFIRMATION_EVENT",
                _fade(candidate_version_ref="latest"))

    def test_fade_business_date_not_a_date_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_FADE, "FADE_CONFIRMATION_EVENT",
                _fade(business_effective_date="not-a-date"))

    def test_fade_evidence_refs_non_list_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_FADE, "FADE_CONFIRMATION_EVENT",
                _fade(evidence_refs="ev-1"))

    def test_exit_clean_passes(self):
        _validate_baseline_body_values(
            DOMAIN_FADE, "LIVE_EXIT_EVENT", _exit())

    def test_exit_basis_outside_closed_set_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_FADE, "LIVE_EXIT_EVENT",
                _exit(exit_basis_kind="WHATEVER"))

    def test_annotation_clean_passes(self):
        _validate_baseline_body_values(
            DOMAIN_ANNOTATION, "MAINLINE_ANNOTATION",
            _annotation())

    def test_annotation_kind_not_observation_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_ANNOTATION, "MAINLINE_ANNOTATION",
                _annotation(annotation_kind="RULING"))

    def test_annotation_proposal_digest_not_hex_refused(self):
        with self.assertRaises(CmdContractError):
            _validate_baseline_body_values(
                DOMAIN_ANNOTATION, "MAINLINE_ANNOTATION",
                _annotation(proposal_digest="x"))


class SectionClosedKeySetTest(unittest.TestCase):
    """R2-01 item 2: the write-side coverage validator refuses
    a section record whose body key set differs from the
    SS2.3.4 closed set in either direction."""

    def _envelope(self, records):
        enumeration, items, status, is_empty = \
            _build_snapshot_coverage(
                DOMAIN_REGISTRY,
                universe_keys=[("ml-1",)],
                records=records,
                historical_records=[],
                snapshot_version="snap-r20",
                ledger_as_of_iso="2026-12-18T00:00:00+00:00",
                enumeration_verified=True,
                enumeration_source_ref="src-r20")
        return enumeration, items, status, is_empty

    def _validate(self, records):
        enumeration, items, status, is_empty = self._envelope(
            records)
        _validate_snapshot_coverage(
            DOMAIN_REGISTRY, enumeration=enumeration, items=items,
            records=records, historical_records=[],
            same_day_role_changes=[], coverage_status=status,
            is_verified_legal_empty=is_empty)

    def test_clean_record_passes(self):
        hdr = UnifiedFormalRecordHeader.for_baseline(
            baseline_source_ref="asset-r20",
            baseline_source_digest="a" * 64,
            initialization_manifest_ref="init-r20",
            record_source="CMD_IDENTITY",
        ).to_json_dict()
        self._validate([{**_registry(), **hdr}])

    def test_missing_field_refused(self):
        body = _registry()
        del body["valid_to"]
        with self.assertRaises(Slice2Blocked):
            self._validate([body])

    def test_extra_field_refused(self):
        with self.assertRaises(Slice2Blocked):
            self._validate([_registry(bogus_field=1)])


class FixedAssetDigestTest(unittest.TestCase):
    """R2-04: the fixed-asset content digests bind every
    verified field; a recomputation over drifted content
    cannot collide with the bound digest."""

    def setUp(self):
        from engines.cmd_engine.write_set import (
            fade_candidate_content_digest,
            scope_asset_content_digest,
        )
        self._scope_digest = scope_asset_content_digest
        self._fade_digest = fade_candidate_content_digest

    def _scope_asset(self, **over):
        asset = {
            "asset_ref": "asset-1",
            "version_ref": "v1",
            "member_root_ids": ["r1", "r2"],
            "member_stock_ids": ["s1"],
            "root_member_mapping_ref": "asset-1:mapping",
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
        }
        asset.update(over)
        return asset

    def test_scope_digest_deterministic(self):
        self.assertEqual(
            self._scope_digest(self._scope_asset()),
            self._scope_digest(self._scope_asset()))

    def test_scope_digest_member_order_insensitive(self):
        self.assertEqual(
            self._scope_digest(self._scope_asset()),
            self._scope_digest(
                self._scope_asset(member_root_ids=["r2", "r1"])))

    def test_scope_digest_member_set_sensitive(self):
        self.assertNotEqual(
            self._scope_digest(self._scope_asset()),
            self._scope_digest(
                self._scope_asset(member_stock_ids=["s2"])))

    def test_scope_digest_mapping_sensitive(self):
        self.assertNotEqual(
            self._scope_digest(self._scope_asset()),
            self._scope_digest(
                self._scope_asset(
                    root_member_mapping_ref="asset-1:other")))

    def _fade_asset(self, **over):
        asset = {
            "asset_ref": "asset-fade-1",
            "version_ref": "v1",
            "entry_kind": "E3_FADE_R1",
            "mainline_id": "ml-1",
            "live_snapshot_version": "snap-1",
            "scope_version": "scope:ml-1:v1",
            "direct_candidate_eligible": True,
            "required_next_step":
                "HANDOVER_R1_CANDIDATE_TO_AP_R11B",
            "formal_fade_confirmed": False,
            "live_exit_applied": False,
        }
        asset.update(over)
        return asset

    def test_fade_digest_deterministic(self):
        self.assertEqual(
            self._fade_digest(self._fade_asset()),
            self._fade_digest(self._fade_asset()))

    def test_fade_digest_guard_sensitive(self):
        self.assertNotEqual(
            self._fade_digest(self._fade_asset()),
            self._fade_digest(
                self._fade_asset(formal_fade_confirmed=True)))

    def test_fade_digest_entry_kind_sensitive(self):
        self.assertNotEqual(
            self._fade_digest(self._fade_asset()),
            self._fade_digest(
                self._fade_asset(entry_kind="E3_FADE_R2")))


if __name__ == "__main__":
    unittest.main()
