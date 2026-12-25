"""CMD UnifiedFormalRecordHeader hard-gate unit tests (frozen design SS2.1,
SS2.1.1, SS2.5-SS2.10, SS2.11.1, SS9.11 G10, UB-13 non-regression).

Zero test doubles: pure contract value objects, write-port helpers, and
the real G10 snapshot record validator.
"""

from __future__ import annotations

import hashlib
import unittest
from datetime import date, datetime, timedelta, timezone

from core.contracts.cmd import (
    ALLOWED_RECORD_SOURCES_BY_DOMAIN,
    CmdContractError,
    FORBIDDEN_CMD_RECORD_SOURCES,
    FORBIDDEN_PAYLOAD_HEADER_KEYS,
    FORMAL_OBJECT_BODY_KEYS,
    FORMAL_RECORD_SOURCES,
    HEADER_CARRYING_OBJECT_KINDS,
    INTERMEDIATE_STATE_DOMAIN_BY_STATE_KIND,
    INTERMEDIATE_STATE_RECORD_SOURCE_BY_STATE_KIND,
    M10_ADDITIONAL_FORBIDDEN_RECORD_SOURCES,
    M12_FORBIDDEN_RECORD_SOURCES,
    ObjectKey,
    RECORD_HEADER_FIELDS,
    RECORD_HEADER_FIELD_SET,
    RECORD_PROVENANCE_KINDS,
    RECORD_SOURCE_BY_OBJECT_KIND,
    TypedFormalObject,
    UnifiedFormalRecordHeader,
    assert_payload_forbids_record_header,
    canonical_encode,
    derive_expected_effect_specs,
    extract_record_header,
    strip_record_header,
    validate_record_source,
)
from core.contracts.m12 import SnapshotDomain
from engines.cmd_engine import write_set
from source_adapters.market.cmd_ac06_readback_postgres import (
    validate_g10_snapshot_records,
)

UTC8 = timezone(timedelta(hours=8))
SHA_A = hashlib.sha256(b"rh-unit-baseline-a").hexdigest()
SHA_B = hashlib.sha256(b"rh-unit-source-b").hexdigest()
T0 = datetime(2026, 12, 1, 15, 0, 0, tzinfo=UTC8)
T1 = datetime(2026, 12, 2, 10, 0, 0, tzinfo=UTC8)
T2 = datetime(2026, 12, 2, 15, 0, 0, tzinfo=UTC8)
T_DAY_10 = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC8)
T_DAY_CUT = datetime(2026, 12, 3, 15, 30, 0, tzinfo=UTC8)
TRADE_DATE = date(2026, 12, 3)


def _cmd_hdr(record_source: str, *, origin_at: datetime = T1,
             last_at: datetime | None = None,
             origin_cmd: str = "cmd-origin-01",
             last_cmd: str | None = None) -> UnifiedFormalRecordHeader:
    last_t = origin_at if last_at is None else last_at
    last_c = origin_cmd if last_cmd is None else last_cmd
    return UnifiedFormalRecordHeader.for_cmd(
        origin_command_id=origin_cmd,
        origin_approval_ref="oa-origin-01",
        origin_cmd_applied_at=origin_at,
        last_change_command_id=last_c,
        last_change_approval_ref="oa-last-01",
        last_change_cmd_applied_at=last_t,
        record_source=record_source,
    )


def _base_hdr(record_source: str) -> UnifiedFormalRecordHeader:
    return UnifiedFormalRecordHeader.for_baseline(
        baseline_source_ref="baseline:init:001",
        baseline_source_digest=SHA_A,
        initialization_manifest_ref="im:init:001",
        record_source=record_source,
    )


def _business_body(kind: str, *, valid_from: str = "2026-12-01") -> dict:
    if kind == "REGISTRY_RECORD":
        return {
            "mainline_id": "ml-rh-001",
            "canonical_subject_key": "subj:ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "identity_status": None,
            "is_live": True,
            "valid_from": valid_from,
            "valid_to": None,
            "current_scope_version": "scope-rh-v1",
        }
    if kind == "SCOPE_RECORD":
        return {
            "mainline_id": "ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "scope_version": "scope-rh-v1",
            "member_root_ids": ["root-rh-001"],
            "member_stock_ids": ["000001.SZ", "600519.SH"],
            "scope_members_verified": True,
            "member_overrides": [],
            "source_asset_ref": "asset:m08:rh-001",
            "source_version_ref": "ver:m08:rh-001",
            "source_digest": SHA_B,
            "source_as_of": T1.isoformat(),
            "source_cutoff_at": T2.isoformat(),
            "root_member_mapping_ref": "map:root:rh-001",
            "valid_from": valid_from,
            "valid_to": None,
        }
    if kind == "ROLE_TENURE":
        return {
            "role_record_id": "role-rh-001",
            "mainline_id": "ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "role_type": "FORMAL_LEADER",
            "stock_id": "600519.SH",
            "valid_from": valid_from,
            "valid_to": None,
            "effective_from": valid_from,
            "revoked_or_replaced_trade_date": None,
            "revoked_cmd_applied_at": None,
            "ended_trade_date": None,
            "ended_cmd_applied_at": None,
        }
    if kind == "ROLE_CHANGE_EVENT":
        return {
            "role_change_event_id": "rc-rh-001",
            "change_kind": "REVOKE_ROLE",
            "mainline_id": "ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "role_type": "FORMAL_LEADER",
            "old_stock_id": "600519.SH",
            "new_stock_id": None,
            "old_role_record_id": "role-rh-001",
            "new_role_record_id": None,
            "business_effective_date": "2026-12-03",
            "valid_from": valid_from,
            "valid_to": "2026-12-03",
            "revoked_or_replaced_trade_date": "2026-12-03",
            "revoked_cmd_applied_at": T_DAY_10.isoformat(),
            "ended_trade_date": None,
            "ended_cmd_applied_at": None,
            "evidence_refs": ["ev:role:001"],
        }
    if kind == "POOL_QUALIFICATION_RECORD":
        return {
            "qualification_segment_id": "seg-rh-001",
            "previous_qualification_segment_id": None,
            "qualification_key": {
                "stock_id": "600519.SH",
                "domain_type": "MAINLINE",
                "domain_id": "ml-rh-001",
                "path_id": "PATH_GENE",
            },
            "entry_trade_date": valid_from,
            "admitted_trade_date": valid_from,
            "origin_attribution": "m11:e1:rh-001",
            "related_observation_ref": None,
            "scope_version_ref": "scope-rh-v1",
            "identity_cycle_id": "cyc-rh-001",
            "registry_identity_ref": "ml-rh-001",
            "is_effective": True,
        }
    if kind == "POOL_EXIT_EVENT":
        return {
            "pool_exit_event_id": "pexit-rh-001",
            "qualification_segment_id": "seg-rh-001",
            "qualification_key": {
                "stock_id": "600519.SH",
                "domain_type": "MAINLINE",
                "domain_id": "ml-rh-001",
                "path_id": "PATH_GENE",
            },
            "exit_trade_date": "2026-12-02",
            "exit_reason": "EXIT_RECOMMENDED_MA10_BREAK",
            "related_fade_event_ref": None,
            "related_live_exit_event_ref": None,
            "correction_ref": None,
        }
    if kind == "FADE_CONFIRMATION_EVENT":
        return {
            "fade_event_id": "fade-rh-001",
            "mainline_id": "ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "business_effective_date": "2026-12-03",
            "candidate_asset_ref": "asset:m11:fade-001",
            "candidate_version_ref": "ver:m11:fade-001",
            "candidate_digest": SHA_B,
            "candidate_live_snapshot_version": "v-live-001",
            "candidate_scope_version": "scope-rh-v1",
            "evidence_refs": ["ev:fade:001"],
        }
    if kind == "LIVE_EXIT_EVENT":
        return {
            "live_exit_event_id": "exit-rh-001",
            "mainline_id": "ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "business_effective_date": "2026-12-03",
            "exit_basis_kind": "CONFIRMED_FORMAL_FADE",
            "related_fade_event_ref": "fade-rh-001",
            "evidence_refs": ["ev:exit:001"],
        }
    if kind == "MAINLINE_ANNOTATION":
        return {
            "annotation_id": "anno-rh-001",
            "mainline_id": "ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "annotation_kind": "OBSERVATION",
            "business_effective_date": "2026-12-03",
            "evidence_refs": ["ev:anno:001"],
            "proposal_ref": "pr:anno:001",
            "proposal_digest": SHA_B,
        }
    if kind == "INTERMEDIATE_STATE_REGISTRATION":
        return {
            "intermediate_state_id": "is-rh-001",
            "state_kind": "FADE_CONFIRMED_NOT_EXITED",
            "mainline_id": "ml-rh-001",
            "identity_cycle_id": "cyc-rh-001",
            "environment_binding": SHA_A,
            "affected_consumer_scopes": ("FORMAL_FADE_CMD",),
            "lineage_root_command_ref": "cmd-origin-01",
            "origin_command_ref": "cmd-origin-01",
            "origin_correction_command_ref": None,
            "related_event_refs": ("fade-rh-001",),
            "release_condition": "EXIT_LIVE_APPLIED",
            "created_at": T1,
            "registration_digest": SHA_B,
        }
    raise AssertionError(f"unexpected kind {kind}")


def _full_record(kind: str, header: UnifiedFormalRecordHeader, *,
                 valid_from: str = "2026-12-01",
                 include_record_kind: bool = True) -> dict:
    rec = dict(_business_body(kind, valid_from=valid_from))
    rec.update(header.to_json_dict())
    if include_record_kind:
        rec["record_kind"] = kind
    return rec


class UnifiedFormalRecordHeaderContractTest(unittest.TestCase):
    """Requirement 1: 14-field closed key set & dual-fractal invariants."""

    def test_exact_14_field_closed_key_set(self):
        expected = (
            "record_provenance_kind",
            "origin_command_id",
            "origin_approval_ref",
            "origin_cmd_applied_at",
            "last_change_command_id",
            "last_change_approval_ref",
            "last_change_cmd_applied_at",
            "cmd_applied_at",
            "baseline_source_ref",
            "baseline_source_digest",
            "initialization_manifest_ref",
            "record_source",
            "is_cmd_effective",
            "is_confirmed",
        )
        self.assertEqual(RECORD_HEADER_FIELDS, expected)
        self.assertEqual(len(RECORD_HEADER_FIELDS), 14)
        self.assertEqual(RECORD_HEADER_FIELD_SET, frozenset(expected))
        self.assertEqual(
            RECORD_PROVENANCE_KINDS,
            frozenset({"CMD", "INITIALIZATION_BASELINE"}),
        )

    def test_cmd_fractal_positive_and_canonical_encode(self):
        hdr = _cmd_hdr("CMD_IDENTITY", origin_at=T1, last_at=T2,
                       last_cmd="cmd-update-02")
        self.assertEqual(hdr.record_provenance_kind, "CMD")
        self.assertEqual(hdr.cmd_applied_at, T2)
        self.assertIs(hdr.is_cmd_effective, True)
        self.assertIs(hdr.is_confirmed, True)
        self.assertIsNone(hdr.baseline_source_ref)
        self.assertIsNone(hdr.baseline_source_digest)
        self.assertIsNone(hdr.initialization_manifest_ref)
        round_trip = UnifiedFormalRecordHeader.from_mapping(
            hdr.to_json_dict(), object_kind="REGISTRY_RECORD",
            domain="REGISTRY_LIVE_IDENTITY",
        )
        self.assertEqual(round_trip, hdr)
        self.assertEqual(canonical_encode(hdr), canonical_encode(round_trip))

    def test_baseline_fractal_positive_and_canonical_encode(self):
        hdr = _base_hdr("CMD_ROLE")
        self.assertEqual(hdr.record_provenance_kind, "INITIALIZATION_BASELINE")
        self.assertIsNone(hdr.origin_command_id)
        self.assertIsNone(hdr.origin_approval_ref)
        self.assertIsNone(hdr.origin_cmd_applied_at)
        self.assertIsNone(hdr.last_change_command_id)
        self.assertIsNone(hdr.last_change_approval_ref)
        self.assertIsNone(hdr.last_change_cmd_applied_at)
        self.assertIsNone(hdr.cmd_applied_at)
        self.assertIsNone(hdr.is_cmd_effective)
        self.assertIs(hdr.is_confirmed, True)
        round_trip = UnifiedFormalRecordHeader.from_mapping(
            hdr.to_json_dict(), object_kind="ROLE_TENURE",
            domain="PRIOR_ROLE_T_MINUS_1",
        )
        self.assertEqual(round_trip, hdr)
        self.assertEqual(canonical_encode(hdr), canonical_encode(round_trip))

    def test_closed_key_set_missing_and_extra_keys_rejected(self):
        base = _cmd_hdr("CMD_IDENTITY").to_json_dict()
        for key in RECORD_HEADER_FIELDS:
            dropped = dict(base)
            del dropped[key]
            with self.assertRaises(CmdContractError):
                UnifiedFormalRecordHeader.from_mapping(dropped)
        extra = dict(base)
        extra["rogue_header_field"] = "nope"
        with self.assertRaises(CmdContractError):
            UnifiedFormalRecordHeader.from_mapping(extra)

    def test_cmd_fractal_violations_rejected(self):
        base = _cmd_hdr("CMD_SCOPE", origin_at=T1, last_at=T2).as_fields()
        bad_cases = [
            {"origin_command_id": None},
            {"origin_command_id": "   "},
            {"origin_approval_ref": ""},
            {"origin_cmd_applied_at": None},
            {"origin_cmd_applied_at": datetime(2026, 12, 2, 10, 0)},
            {"last_change_command_id": None},
            {"last_change_approval_ref": None},
            {"last_change_cmd_applied_at": None},
            {"origin_cmd_applied_at": T2, "last_change_cmd_applied_at": T1,
             "cmd_applied_at": T1},
            {"cmd_applied_at": T1},
            {"cmd_applied_at": None},
            {"baseline_source_ref": "baseline:leak"},
            {"baseline_source_digest": SHA_A},
            {"initialization_manifest_ref": "im:leak"},
            {"is_cmd_effective": None},
            {"is_cmd_effective": False},
            {"is_cmd_effective": 1},
            {"is_cmd_effective": "true"},
            {"is_confirmed": False},
            {"is_confirmed": None},
            {"is_confirmed": 1},
            {"record_provenance_kind": "HYBRID"},
        ]
        for patch in bad_cases:
            with self.subTest(patch=patch):
                mutated = dict(base)
                mutated.update(patch)
                with self.assertRaises(CmdContractError):
                    UnifiedFormalRecordHeader(**mutated)

    def test_baseline_fractal_violations_rejected(self):
        base = _base_hdr("CMD_POOL").as_fields()
        bad_cases = [
            {"origin_command_id": "cmd-leak"},
            {"origin_approval_ref": "oa-leak"},
            {"origin_cmd_applied_at": T1},
            {"last_change_command_id": "cmd-leak"},
            {"last_change_approval_ref": "oa-leak"},
            {"last_change_cmd_applied_at": T1},
            {"cmd_applied_at": T1},
            {"baseline_source_ref": None},
            {"baseline_source_ref": "   "},
            {"baseline_source_digest": None},
            {"baseline_source_digest": "not-a-sha256"},
            {"baseline_source_digest": SHA_A.upper()},
            {"initialization_manifest_ref": None},
            {"initialization_manifest_ref": ""},
            {"is_cmd_effective": True},
            {"is_cmd_effective": False},
            {"is_cmd_effective": 0},
            {"is_confirmed": False},
            {"is_confirmed": None},
        ]
        for patch in bad_cases:
            with self.subTest(patch=patch):
                mutated = dict(base)
                mutated.update(patch)
                with self.assertRaises(CmdContractError):
                    UnifiedFormalRecordHeader(**mutated)

    def test_payload_forbids_self_filling_any_header_field(self):
        # Every single one of the 14 header fields + record_header forbidden,
        # both at top level and nested inside dicts/lists/pair tuples.
        self.assertEqual(
            FORBIDDEN_PAYLOAD_HEADER_KEYS,
            RECORD_HEADER_FIELD_SET | frozenset({"record_header"}),
        )
        for key in sorted(FORBIDDEN_PAYLOAD_HEADER_KEYS):
            with self.subTest(level="top", key=key):
                with self.assertRaises(CmdContractError):
                    assert_payload_forbids_record_header({
                        "mainline_id": "ml-01",
                        key: "forged",
                    })
            with self.subTest(level="nested_dict", key=key):
                with self.assertRaises(CmdContractError):
                    assert_payload_forbids_record_header({
                        "nested": {"inner": {key: True}},
                    })
            with self.subTest(level="pair_tuple", key=key):
                with self.assertRaises(CmdContractError):
                    assert_payload_forbids_record_header((
                        ("mainline_id", "ml-01"),
                        (key, "forged"),
                    ))
            with self.subTest(level="derive_specs", key=key):
                with self.assertRaises(CmdContractError):
                    derive_expected_effect_specs(
                        "ANNOTATE_MAINLINE",
                        {
                            "mainline_id": "ml-01",
                            "identity_cycle_id": "cyc-01",
                            "annotation_kind": "OBSERVATION",
                            "business_effective_date": "2026-12-03",
                            key: "forged",
                        },
                    )


class RecordSourceClosedSetTest(unittest.TestCase):
    """Requirement 2: SS2.1.1 8-value whitelist & 16-value forbidden set."""

    def test_whitelist_and_forbidden_set_exact_cardinalities(self):
        self.assertEqual(len(FORMAL_RECORD_SOURCES), 8)
        self.assertEqual(
            FORMAL_RECORD_SOURCES,
            frozenset({
                "CMD_IDENTITY",
                "CMD_SCOPE",
                "CMD_ROLE",
                "CMD_ROLE_CHANGE",
                "CMD_POOL",
                "CMD_FADE_CONFIRMATION",
                "CMD_LIVE_EXIT",
                "CMD_FORMAL_ANNOTATION",
            }),
        )
        self.assertEqual(len(M12_FORBIDDEN_RECORD_SOURCES), 11)
        self.assertIn("TMP_MEMORY", M12_FORBIDDEN_RECORD_SOURCES)
        self.assertEqual(len(M10_ADDITIONAL_FORBIDDEN_RECORD_SOURCES), 5)
        self.assertEqual(
            M10_ADDITIONAL_FORBIDDEN_RECORD_SOURCES,
            frozenset({
                "CSV", "LEGACY_REPORT", "NOMINATED",
                "M4E_SCORE", "JIUYAN_RAW35",
            }),
        )
        self.assertEqual(len(FORBIDDEN_CMD_RECORD_SOURCES), 16)
        self.assertEqual(
            FORMAL_RECORD_SOURCES & FORBIDDEN_CMD_RECORD_SOURCES,
            frozenset(),
        )

    def test_unique_per_object_kind_and_domain_binding(self):
        for kind, expected_src in RECORD_SOURCE_BY_OBJECT_KIND.items():
            self.assertEqual(
                validate_record_source(expected_src, object_kind=kind),
                expected_src,
            )
            for wrong_src in FORMAL_RECORD_SOURCES - {expected_src}:
                with self.subTest(kind=kind, wrong_src=wrong_src):
                    with self.assertRaises(CmdContractError):
                        validate_record_source(wrong_src, object_kind=kind)

        for dom, allowed in ALLOWED_RECORD_SOURCES_BY_DOMAIN.items():
            for ok_src in allowed:
                self.assertEqual(
                    validate_record_source(ok_src, domain=dom), ok_src
                )
            for wrong_src in FORMAL_RECORD_SOURCES - allowed:
                with self.subTest(domain=dom, wrong_src=wrong_src):
                    with self.assertRaises(CmdContractError):
                        validate_record_source(wrong_src, domain=dom)

    def test_all_16_forbidden_values_and_aliases_rejected(self):
        for forbidden in sorted(FORBIDDEN_CMD_RECORD_SOURCES):
            with self.subTest(forbidden=forbidden):
                with self.assertRaises(CmdContractError):
                    validate_record_source(forbidden)
        for alias in ("cmd_identity", " CMD_IDENTITY ", "IDENTITY",
                      "CMD_FADE", "CMD_EXIT", "CMD_ANNOTATION", "", None, 1):
            with self.subTest(alias=alias):
                with self.assertRaises(CmdContractError):
                    validate_record_source(alias)


class TypedFormalObjectLifecycleTest(unittest.TestCase):
    """Requirement 5: SS2.11.1 TypedFormalObject DRAFT_FORM vs EFFECTIVE_FORM."""

    def test_draft_form_requires_none_header(self):
        key = ObjectKey(SnapshotDomain.REGISTRY_LIVE_IDENTITY, ("ml-rh-001",))
        body = _business_body("REGISTRY_RECORD")
        draft = TypedFormalObject(
            object_kind="REGISTRY_RECORD",
            lifecycle_form="DRAFT_FORM",
            domain="REGISTRY_LIVE_IDENTITY",
            object_key=key,
            typed_body=body,
            record_header=None,
        )
        self.assertIsNone(draft.record_header)
        self.assertEqual(draft.body_dict(), body)
        self.assertTrue(len(canonical_encode(draft)) > 0)
        with self.assertRaises(CmdContractError):
            draft.to_effective_record()

        with self.assertRaises(CmdContractError):
            TypedFormalObject(
                object_kind="REGISTRY_RECORD",
                lifecycle_form="DRAFT_FORM",
                domain="REGISTRY_LIVE_IDENTITY",
                object_key=key,
                typed_body=body,
                record_header=_cmd_hdr("CMD_IDENTITY"),
            )

    def test_effective_form_round_trip_all_nine_header_carrying_kinds(self):
        domain_for = {
            "REGISTRY_RECORD": ("REGISTRY_LIVE_IDENTITY",
                                SnapshotDomain.REGISTRY_LIVE_IDENTITY),
            "SCOPE_RECORD": ("LIVE_SCOPE", SnapshotDomain.LIVE_SCOPE),
            "ROLE_TENURE": ("SAME_DAY_ROLE_AS_OF_T",
                            SnapshotDomain.PRIOR_ROLE_T_MINUS_1),
            "ROLE_CHANGE_EVENT": ("SAME_DAY_ROLE_AS_OF_T",
                                  SnapshotDomain.PRIOR_ROLE_T_MINUS_1),
            "POOL_QUALIFICATION_RECORD": (
                "ACTIVE_POOL_T_MINUS_1",
                SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            ),
            "POOL_EXIT_EVENT": (
                "ACTIVE_POOL_T_MINUS_1",
                SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            ),
            "FADE_CONFIRMATION_EVENT": (
                "FORMAL_FADE_CMD", SnapshotDomain.FORMAL_FADE_CMD,
            ),
            "LIVE_EXIT_EVENT": (
                "FORMAL_FADE_CMD", SnapshotDomain.FORMAL_FADE_CMD,
            ),
            "MAINLINE_ANNOTATION": (
                "FORMAL_ANNOTATION", SnapshotDomain.REGISTRY_LIVE_IDENTITY,
            ),
        }
        self.assertEqual(set(domain_for.keys()), HEADER_CARRYING_OBJECT_KINDS)
        for kind in sorted(HEADER_CARRYING_OBJECT_KINDS):
            dom_str, _ = domain_for[kind]
            key = ObjectKey(dom_str, ("ml-rh-001",))
            src = RECORD_SOURCE_BY_OBJECT_KIND[kind]
            for fractal_name, hdr in (("CMD", _cmd_hdr(src)),
                                      ("BASELINE", _base_hdr(src))):
                with self.subTest(kind=kind, fractal=fractal_name):
                    body = _business_body(kind)
                    tfo = TypedFormalObject(
                        object_kind=kind,
                        lifecycle_form="EFFECTIVE_FORM",
                        domain=dom_str,
                        object_key=key,
                        typed_body=body,
                        record_header=hdr,
                    )
                    flat = tfo.to_effective_record()
                    self.assertEqual(strip_record_header(flat),
                                     {**body, "record_kind": kind})
                    self.assertEqual(
                        extract_record_header(flat, object_kind=kind), hdr
                    )
                    rebuilt = TypedFormalObject.from_effective_record(
                        flat, object_kind=kind, domain=dom_str, object_key=key
                    )
                    self.assertEqual(rebuilt, tfo)

    def test_effective_form_negatives(self):
        key = ObjectKey(SnapshotDomain.LIVE_SCOPE, ("ml-rh-001",))
        body = _business_body("SCOPE_RECORD")
        # Missing header
        with self.assertRaises(CmdContractError):
            TypedFormalObject(
                object_kind="SCOPE_RECORD",
                lifecycle_form="EFFECTIVE_FORM",
                domain="LIVE_SCOPE",
                object_key=key,
                typed_body=body,
                record_header=None,
            )
        # Wrong record_source
        with self.assertRaises(CmdContractError):
            TypedFormalObject(
                object_kind="SCOPE_RECORD",
                lifecycle_form="EFFECTIVE_FORM",
                domain="LIVE_SCOPE",
                object_key=key,
                typed_body=body,
                record_header=_cmd_hdr("CMD_IDENTITY"),
            )
        # Blank primary id in EFFECTIVE_FORM
        bad_id = dict(body, scope_version="  ")
        with self.assertRaises(CmdContractError):
            TypedFormalObject(
                object_kind="SCOPE_RECORD",
                lifecycle_form="EFFECTIVE_FORM",
                domain="LIVE_SCOPE",
                object_key=key,
                typed_body=bad_id,
                record_header=_cmd_hdr("CMD_SCOPE"),
            )
        # Header field leaked inside typed_body
        leaked = dict(body, record_source="CMD_SCOPE")
        with self.assertRaises(CmdContractError):
            TypedFormalObject(
                object_kind="SCOPE_RECORD",
                lifecycle_form="EFFECTIVE_FORM",
                domain="LIVE_SCOPE",
                object_key=key,
                typed_body=leaked,
                record_header=_cmd_hdr("CMD_SCOPE"),
            )

    def test_intermediate_state_registration_state_kind_binding(self):
        for skind, exp_src in (
                INTERMEDIATE_STATE_RECORD_SOURCE_BY_STATE_KIND.items()):
            exp_dom = INTERMEDIATE_STATE_DOMAIN_BY_STATE_KIND[skind]
            body = dict(
                _business_body("INTERMEDIATE_STATE_REGISTRATION"),
                state_kind=skind,
                affected_consumer_scopes=(exp_dom,),
            )
            key = ObjectKey(exp_dom, ("is-rh-001",))
            tfo = TypedFormalObject(
                object_kind="INTERMEDIATE_STATE_REGISTRATION",
                lifecycle_form="EFFECTIVE_FORM",
                domain=exp_dom,
                object_key=key,
                typed_body=body,
                record_header=_cmd_hdr(exp_src),
            )
            self.assertEqual(tfo.record_header.record_source, exp_src)
            # Wrong record_source for this state_kind fails closed
            wrong_src = next(
                s for s in FORMAL_RECORD_SOURCES if s != exp_src
            )
            with self.assertRaises(CmdContractError):
                TypedFormalObject(
                    object_kind="INTERMEDIATE_STATE_REGISTRATION",
                    lifecycle_form="EFFECTIVE_FORM",
                    domain=exp_dom,
                    object_key=key,
                    typed_body=body,
                    record_header=_cmd_hdr(wrong_src),
                )


class G10ReadGateRecordHeaderValidationTest(unittest.TestCase):
    """Requirement 4: SS9.11 G10 closed keys, fractal header, record_source,
    and temporal chain validation (ST5 rejections)."""

    def test_all_seven_domains_pass_g10_cmd_and_baseline(self):
        cases = [
            ("REGISTRY_LIVE_IDENTITY", "REGISTRY_RECORD", "CMD_IDENTITY",
             T_DAY_10, T_DAY_CUT),
            ("LIVE_SCOPE", "SCOPE_RECORD", "CMD_SCOPE",
             T_DAY_10, T_DAY_CUT),
            ("PRIOR_ROLE_T_MINUS_1", "ROLE_TENURE", "CMD_ROLE", T2, T2),
            ("ACTIVE_POOL_T_MINUS_1", "POOL_QUALIFICATION_RECORD",
             "CMD_POOL", T2, T2),
            ("FORMAL_FADE_CMD", "FADE_CONFIRMATION_EVENT",
             "CMD_FADE_CONFIRMATION", T_DAY_10, T_DAY_CUT),
            ("FORMAL_FADE_CMD", "LIVE_EXIT_EVENT", "CMD_LIVE_EXIT",
             T_DAY_10, T_DAY_CUT),
            ("FORMAL_ANNOTATION", "MAINLINE_ANNOTATION",
             "CMD_FORMAL_ANNOTATION", T_DAY_10, T_DAY_CUT),
            ("SAME_DAY_ROLE_AS_OF_T", "ROLE_TENURE", "CMD_ROLE",
             T_DAY_10, T_DAY_CUT),
        ]
        for dom, kind, src, la, cut in cases:
            for fractal, hdr in (("CMD", _cmd_hdr(src, origin_at=T1,
                                                  last_at=T1)),
                                 ("BASELINE", _base_hdr(src))):
                with self.subTest(domain=dom, kind=kind, fractal=fractal):
                    rec = _full_record(kind, hdr, valid_from="2026-12-01")
                    err = validate_g10_snapshot_records(
                        dom,
                        records=(rec,),
                        historical_records=(),
                        same_day_role_changes=(),
                        ledger_as_of=la,
                        cutoff_at=cut,
                        req_cutoff_at=T_DAY_CUT,
                        trade_date=TRADE_DATE,
                    )
                    self.assertIsNone(err)

        # SAME_DAY_ROLE_AS_OF_T with historical_records + same_day_role_changes
        err = validate_g10_snapshot_records(
            "SAME_DAY_ROLE_AS_OF_T",
            records=(),
            historical_records=(
                _full_record("ROLE_TENURE", _cmd_hdr("CMD_ROLE", origin_at=T1,
                                                     last_at=T_DAY_10)),
            ),
            same_day_role_changes=(
                _full_record("ROLE_CHANGE_EVENT",
                             _cmd_hdr("CMD_ROLE_CHANGE", origin_at=T_DAY_10,
                                      last_at=T_DAY_10)),
            ),
            ledger_as_of=T_DAY_10,
            cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT,
            trade_date=TRADE_DATE,
        )
        self.assertIsNone(err)

    def test_g10_rejects_s01r_to_s19_bad_rows(self):
        # S01r: missing origin triple
        s01r = _full_record("REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY"))
        del s01r["origin_command_id"]
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(s01r,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_RECORD_HEADER_MISSING_KEYS")

        # S02r: missing last_change triple
        s02r = _full_record("REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY"))
        s02r["last_change_approval_ref"] = None
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(s02r,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_RECORD_HEADER_INVALID")

        # S03r: cmd_applied_at != last_change_cmd_applied_at
        s03r = _full_record(
            "REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY", origin_at=T1,
                                        last_at=T2)
        )
        s03r["cmd_applied_at"] = T1.isoformat()
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(s03r,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_RECORD_HEADER_INVALID")

        # S04r: origin/last_change > ledger_as_of
        s04r = _full_record(
            "REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY", origin_at=T_DAY_CUT,
                                        last_at=T_DAY_CUT)
        )
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(s04r,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_TEMPORAL_CHAIN_VIOLATION")

        # S05r/S06r: T-1 domain origin/last_change UTC+8 date >= trade_date
        for dom, kind, src in (
                ("PRIOR_ROLE_T_MINUS_1", "ROLE_TENURE", "CMD_ROLE"),
                ("ACTIVE_POOL_T_MINUS_1", "POOL_QUALIFICATION_RECORD",
                 "CMD_POOL")):
            t_leak = _full_record(
                kind, _cmd_hdr(src, origin_at=T1, last_at=T_DAY_10)
            )
            err = validate_g10_snapshot_records(
                dom, records=(t_leak,),
                historical_records=(), same_day_role_changes=(),
                ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
                req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
            )
            self.assertIsNotNone(err)
            self.assertEqual(err[0], "G10_TEMPORAL_CHAIN_VIOLATION")

        # S07r: non-exact bool on business field and header field
        s07r_biz = _full_record("REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY"))
        s07r_biz["is_live"] = "true"
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(s07r_biz,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_NON_EXACT_BOOL")

        s07r_hdr = _full_record("REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY"))
        s07r_hdr["is_cmd_effective"] = 1
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(s07r_hdr,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_RECORD_HEADER_INVALID")

        # S10r1 / S10r2: out-of-set & forbidden record_source
        for bad_src in ("UNKNOWN_SRC", "TMP_MEMORY", "JIUYAN_RAW35",
                        "M4E_SCORE", "CSV", "CMD_SCOPE"):
            bad = _full_record("REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY"))
            bad["record_source"] = bad_src
            err = validate_g10_snapshot_records(
                "REGISTRY_LIVE_IDENTITY", records=(bad,),
                historical_records=(), same_day_role_changes=(),
                ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
                req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
            )
            self.assertIsNotNone(err)
            self.assertEqual(err[0], "G10_RECORD_SOURCE_FORBIDDEN")

        # S17: FADE_CONFIRMATION_EVENT pretending to carry CMD_LIVE_EXIT
        s17 = _full_record(
            "FADE_CONFIRMATION_EVENT", _cmd_hdr("CMD_FADE_CONFIRMATION")
        )
        s17["record_source"] = "CMD_LIVE_EXIT"
        err = validate_g10_snapshot_records(
            "FORMAL_FADE_CMD", records=(s17,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_RECORD_SOURCE_FORBIDDEN")

        # S19: annotation record injected into REGISTRY_LIVE_IDENTITY
        s19 = _full_record(
            "MAINLINE_ANNOTATION", _cmd_hdr("CMD_FORMAL_ANNOTATION")
        )
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(s19,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_RECORD_KIND_MISMATCH")

        # Baseline valid_from > local_date_utc8(ledger_as_of) rejected
        bad_base = _full_record(
            "REGISTRY_RECORD", _base_hdr("CMD_IDENTITY"),
            valid_from="2026-12-03",
        )
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(bad_base,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T2, cutoff_at=T2,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_TEMPORAL_CHAIN_VIOLATION")

        # Extra non-closed business key rejected
        extra = _full_record("REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY"))
        extra["unexpected_field"] = 42
        err = validate_g10_snapshot_records(
            "REGISTRY_LIVE_IDENTITY", records=(extra,),
            historical_records=(), same_day_role_changes=(),
            ledger_as_of=T_DAY_10, cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT, trade_date=TRADE_DATE,
        )
        self.assertIsNotNone(err)
        self.assertEqual(err[0], "G10_CLOSED_KEY_SET_MISMATCH")


class WritePortAndUb13HeaderTest(unittest.TestCase):
    """Requirements 3 & 6: write-port closed-key/header enforcement & UB-13."""

    def test_write_port_snapshot_coverage_enforces_header(self):
        good_rec = _full_record(
            "REGISTRY_RECORD", _cmd_hdr("CMD_IDENTITY", origin_at=T1,
                                        last_at=T1),
        )
        key_rec = {"domain": "REGISTRY_LIVE_IDENTITY",
                   "components": ["ml-rh-001"]}
        enum = {
            "enumeration_status": "VERIFIED",
            "enumeration_source_ref": "enum:reg:rh-001",
            "enumeration_source_digest": write_set.sha256_hex(
                canonical_encode((("ml-rh-001",),))
            ),
            "enumerated_object_keys": [key_rec],
            "enumeration_is_empty": False,
        }
        item = {
            "object_key": key_rec,
            "coverage_state": "VERIFIED_PRESENT",
            "reason_code": None,
            "source_snapshot_ref": "v-reg-rh-001",
            "source_digest": SHA_A,
            "observed_at": T1.isoformat(),
            "evidence_refs": ["ev:reg:rh-001"],
        }
        write_set._validate_snapshot_coverage(
            "REGISTRY_LIVE_IDENTITY",
            enumeration=enum,
            items=[item],
            records=[good_rec],
            historical_records=[],
            same_day_role_changes=[],
            coverage_status="VERIFIED",
            is_verified_legal_empty=False,
            cutoff_at=T_DAY_CUT.isoformat(),
            trade_date=TRADE_DATE.isoformat(),
        )
        # Headless record refused
        headless = dict(_business_body("REGISTRY_RECORD"),
                        record_kind="REGISTRY_RECORD")
        with self.assertRaises(write_set.Slice2Blocked):
            write_set._validate_snapshot_coverage(
                "REGISTRY_LIVE_IDENTITY",
                enumeration=enum,
                items=[item],
                records=[headless],
                historical_records=[],
                same_day_role_changes=[],
                coverage_status="VERIFIED",
                is_verified_legal_empty=False,
                cutoff_at=T_DAY_CUT.isoformat(),
                trade_date=TRADE_DATE.isoformat(),
            )

    def test_ub13_baseline_and_ub12_is_cmd_effective_from_header(self):
        base_role = _full_record("ROLE_TENURE", _base_hdr("CMD_ROLE"))
        self.assertIsNone(
            write_set._extract_header_stamps(base_role, identity="role-rh-001")
        )
        self.assertFalse(
            write_set._section_records_changed_on(
                {"records": [base_role]}, "2026-12-03"
            )
        )

        cmd_role = _full_record(
            "ROLE_TENURE", _cmd_hdr("CMD_ROLE", origin_at=T1,
                                    last_at=T_DAY_10),
        )
        self.assertEqual(
            write_set._extract_header_stamps(cmd_role, identity="role-rh-001"),
            ("2026-12-02", "2026-12-03"),
        )
        self.assertTrue(
            write_set._section_records_changed_on(
                {"records": [cmd_role]}, "2026-12-03"
            )
        )

        # UB-12 item 5: CMD record carrying is_cmd_effective=False refused
        bad_eff = dict(cmd_role, is_cmd_effective=False)
        with self.assertRaises(write_set.Slice2Blocked) as ctx:
            write_set._extract_header_stamps(bad_eff, identity="role-rh-001")
        self.assertEqual(ctx.exception.failure_code,
                         "RECORD_HEADER_IS_CMD_EFFECTIVE_INVALID")


class RhReg02WriteReadParityTest(unittest.TestCase):
    """RH-REG-02 Option B (Tony 2026-12-25): write-side
    _validate_snapshot_coverage enforces INITIALIZATION_BASELINE
    valid_from <= local_date_utc8(ledger_as_of) across all baseline
    domains carrying valid_from, eliminating write-allow / read-block
    asymmetry against G10 validate_g10_snapshot_records."""

    def _validate_write(self, domain: str, rec: dict, *,
                        ledger_as_of: datetime,
                        trade_date: date = TRADE_DATE) -> None:
        key = write_set._record_object_key(rec)
        enum, items, status, is_empty = write_set._build_snapshot_coverage(
            domain,
            universe_keys=[key],
            records=[rec],
            historical_records=[],
            snapshot_version=f"v-rhreg02-{domain}",
            ledger_as_of_iso=ledger_as_of.isoformat(),
            enumeration_verified=True,
            enumeration_source_ref=f"enum:rhreg02:{domain}",
        )
        write_set._validate_snapshot_coverage(
            domain,
            enumeration=enum,
            items=items,
            records=[rec],
            historical_records=[],
            same_day_role_changes=[],
            coverage_status=status,
            is_verified_legal_empty=is_empty,
            cutoff_at=ledger_as_of.isoformat(),
            trade_date=trade_date.isoformat(),
        )

    def test_write_gate_blocks_baseline_valid_from_after_watermark_all_domains(
            self):
        # Watermark T2 = 2026-12-02 15:00+08:00 (UTC+8 date 2026-12-02);
        # valid_from = 2026-12-03 (> watermark date) must be BLOCKED on
        # both write-side and G10 read-side across every baseline domain
        # carrying valid_from.
        cases = (
            ("LIVE_SCOPE", "SCOPE_RECORD", "CMD_SCOPE"),
            ("REGISTRY_LIVE_IDENTITY", "REGISTRY_RECORD", "CMD_IDENTITY"),
            ("PRIOR_ROLE_T_MINUS_1", "ROLE_TENURE", "CMD_ROLE"),
            ("SAME_DAY_ROLE_AS_OF_T", "ROLE_TENURE", "CMD_ROLE"),
        )
        for dom, kind, src in cases:
            with self.subTest(domain=dom, kind=kind):
                bad_rec = _full_record(
                    kind, _base_hdr(src), valid_from="2026-12-03",
                )
                with self.assertRaises(write_set.Slice2Blocked) as ctx:
                    self._validate_write(dom, bad_rec, ledger_as_of=T2)
                self.assertEqual(
                    ctx.exception.failure_code,
                    "SNAPSHOT_COVERAGE_VALIDATION_FAILED",
                )
                self.assertIn("valid_from", str(ctx.exception))
                g10_err = validate_g10_snapshot_records(
                    dom,
                    records=(bad_rec,),
                    historical_records=(),
                    same_day_role_changes=(),
                    ledger_as_of=T2,
                    cutoff_at=T2,
                    req_cutoff_at=T_DAY_CUT,
                    trade_date=TRADE_DATE,
                )
                self.assertIsNotNone(g10_err)
                self.assertEqual(g10_err[0], "G10_TEMPORAL_CHAIN_VIOLATION")

    def test_write_gate_rejects_malformed_baseline_valid_from(self):
        bad_scope = _full_record(
            "SCOPE_RECORD", _base_hdr("CMD_SCOPE"), valid_from="not-a-date",
        )
        with self.assertRaises(write_set.Slice2Blocked) as ctx:
            self._validate_write("LIVE_SCOPE", bad_scope, ledger_as_of=T2)
        self.assertEqual(
            ctx.exception.failure_code,
            "SNAPSHOT_COVERAGE_VALIDATION_FAILED",
        )

    def test_baseline_original_date_le_watermark_write_and_read_both_pass(
            self):
        # Watermark T2 = 2026-12-02 15:00+08:00; both earlier original
        # issuance date (2026-12-01 < 2026-12-02) and boundary equality
        # (2026-12-02 == 2026-12-02) pass write + G10 read cleanly.
        for dom, kind, src in (
            ("LIVE_SCOPE", "SCOPE_RECORD", "CMD_SCOPE"),
            ("REGISTRY_LIVE_IDENTITY", "REGISTRY_RECORD", "CMD_IDENTITY"),
        ):
            for vf in ("2026-12-01", "2026-12-02"):
                with self.subTest(domain=dom, valid_from=vf):
                    rec = _full_record(kind, _base_hdr(src), valid_from=vf)
                    self._validate_write(dom, rec, ledger_as_of=T2)
                    self.assertIsNone(validate_g10_snapshot_records(
                        dom,
                        records=(rec,),
                        historical_records=(),
                        same_day_role_changes=(),
                        ledger_as_of=T2,
                        cutoff_at=T2,
                        req_cutoff_at=T_DAY_CUT,
                        trade_date=TRADE_DATE,
                    ))

        # CMD-provenance ScopeRecord on trade_date passes write + G10 read
        cmd_scope = _full_record(
            "SCOPE_RECORD",
            _cmd_hdr("CMD_SCOPE", origin_at=T_DAY_10, last_at=T_DAY_10),
            valid_from="2026-12-03",
        )
        self._validate_write("LIVE_SCOPE", cmd_scope, ledger_as_of=T_DAY_10)
        self.assertIsNone(validate_g10_snapshot_records(
            "LIVE_SCOPE",
            records=(cmd_scope,),
            historical_records=(),
            same_day_role_changes=(),
            ledger_as_of=T_DAY_10,
            cutoff_at=T_DAY_CUT,
            req_cutoff_at=T_DAY_CUT,
            trade_date=TRADE_DATE,
        ))

    def test_utc8_watermark_date_boundary_write_read_parity(self):
        # 2026-12-02T15:30:00+00:00 == 2026-12-02T23:30:00+08:00 (UTC+8 date 12-02)
        # 2026-12-02T16:30:00+00:00 == 2026-12-03T00:30:00+08:00 (UTC+8 date 12-03)
        utc_before_midnight = datetime(2026, 12, 2, 15, 30, 0,
                                       tzinfo=timezone.utc)
        utc_after_midnight = datetime(2026, 12, 2, 16, 30, 0,
                                      tzinfo=timezone.utc)
        scope_1203 = _full_record(
            "SCOPE_RECORD", _base_hdr("CMD_SCOPE"), valid_from="2026-12-03",
        )
        with self.assertRaises(write_set.Slice2Blocked) as ctx:
            self._validate_write(
                "LIVE_SCOPE", scope_1203, ledger_as_of=utc_before_midnight,
            )
        self.assertEqual(
            ctx.exception.failure_code,
            "SNAPSHOT_COVERAGE_VALIDATION_FAILED",
        )
        self.assertEqual(
            validate_g10_snapshot_records(
                "LIVE_SCOPE",
                records=(scope_1203,),
                historical_records=(),
                same_day_role_changes=(),
                ledger_as_of=utc_before_midnight,
                cutoff_at=utc_before_midnight,
                req_cutoff_at=T_DAY_CUT,
                trade_date=TRADE_DATE,
            )[0],
            "G10_TEMPORAL_CHAIN_VIOLATION",
        )
        # After UTC+8 midnight, local date is 2026-12-03 -> both pass
        self._validate_write(
            "LIVE_SCOPE", scope_1203, ledger_as_of=utc_after_midnight,
        )
        self.assertIsNone(validate_g10_snapshot_records(
            "LIVE_SCOPE",
            records=(scope_1203,),
            historical_records=(),
            same_day_role_changes=(),
            ledger_as_of=utc_after_midnight,
            cutoff_at=utc_after_midnight,
            req_cutoff_at=T_DAY_CUT,
            trade_date=TRADE_DATE,
        ))


if __name__ == "__main__":
    unittest.main()
