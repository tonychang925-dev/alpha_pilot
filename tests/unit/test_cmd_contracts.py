"""CMD slice-1 contract unit tests (pure functions, real code paths).

依据: AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1 (frozen 5ef924b0) SS5.3/SS5.4/
SS7.4.1/SS9.2.1/SS10.2/SS10.3/SS10.7.1.  No doubles: these tests call the
real canonical encoder and key derivations directly.
"""

from __future__ import annotations

import unittest
from datetime import date, datetime, timezone
from decimal import Decimal

from core.contracts.cmd import (
    DIGEST_KEY_SETS,
    CmdContractError,
    EnvironmentBinding,
    ExactProposalKey,
    canonical_encode,
    derive_section54,
    digest_of,
    execution_idempotency_key,
    has_newer_conflicting_command,
    object_digest,
    primary_held_diagnostic,
    review_subject_key,
)
from core.contracts.m12 import SnapshotDomain


class CanonicalEncodingTest(unittest.TestCase):
    def test_none_bool_int_str_frames(self):
        self.assertEqual(b"N" + (0).to_bytes(8, "big"), canonical_encode(None))
        self.assertEqual(b"B" + (1).to_bytes(8, "big") + b"\x01",
                         canonical_encode(True))
        self.assertEqual(b"I" + (3).to_bytes(8, "big") + b"-42",
                         canonical_encode(-42))
        self.assertEqual(b"S" + (3).to_bytes(8, "big") + "题".encode("utf-8"),
                         canonical_encode("题"))

    def test_bool_is_not_int(self):
        self.assertNotEqual(canonical_encode(True), canonical_encode(1))

    def test_decimal_normalization(self):
        self.assertEqual(canonical_encode(Decimal("1.2300")),
                         canonical_encode(Decimal("1.23")))
        self.assertEqual(canonical_encode(Decimal("-0.00")),
                         canonical_encode(Decimal("0")))
        self.assertEqual(canonical_encode(Decimal("100")),
                         b"M" + (3).to_bytes(8, "big") + b"100")
        with self.assertRaises(CmdContractError):
            canonical_encode(Decimal("NaN"))

    def test_float_forbidden(self):
        with self.assertRaises(CmdContractError):
            canonical_encode(1.5)

    def test_naive_datetime_rejected(self):
        with self.assertRaises(CmdContractError):
            canonical_encode(datetime(2026, 12, 18, 10, 0, 0))
        aware = canonical_encode(
            datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc))
        self.assertEqual(1 + 8 + 27, len(aware))

    def test_date_frame(self):
        encoded = canonical_encode(date(2026, 12, 18))
        self.assertEqual(b"D" + (10).to_bytes(8, "big") + b"2026-12-18",
                         encoded)

    def test_enum_e_tag_only_for_frozen_types(self):
        encoded = canonical_encode(SnapshotDomain.FORMAL_FADE_CMD)
        self.assertTrue(encoded.startswith(b"E"))
        from enum import Enum

        class LocalEnum(str, Enum):
            X = "X"

        with self.assertRaises(CmdContractError):
            canonical_encode(LocalEnum.X)

    def test_object_closed_key_set(self):
        with self.assertRaises(CmdContractError):
            object_digest("Obj", {"a": 1}, ("a", "b"))
        with self.assertRaises(CmdContractError):
            object_digest("Obj", {"a": 1, "b": 2, "c": 3}, ("a", "b"))
        digest = object_digest("Obj", {"b": 2, "a": 1}, ("a", "b"))
        self.assertEqual(64, len(digest))


class DigestKeySetsTest(unittest.TestCase):
    def test_counts_match_design_true_list(self):
        expected = {
            "CMD-COMMAND-DIGEST-v1": (27, 9),
            "CommandGroup": (12, 1),
            "OwnerApprovalRecord": (26, 1),
            "OwnerDecisionEvent": (11, 1),
            "AnalystReviewRecord": (10, 1),
            "ProposalRegistration": (16, 1),
            "TrustedIdentityRegistration": (9, 1),
            "CommandLedger": (27, 1),
            "DomainEventLedger": (14, 1),
            "AppliedCommandReceipt": (13, 1),
            "PublicationSet": (8, 1),
            "FailedAttemptAuditRecord": (16, 1),
        }
        for name, (inc, exc) in expected.items():
            included, excluded = DIGEST_KEY_SETS[name]
            self.assertEqual(inc, len(included), name)
            self.assertEqual(exc, len(excluded), name)
            self.assertFalse(set(included) & set(excluded), name)

    def test_digest_of_unknown_object_rejected(self):
        with self.assertRaises(CmdContractError):
            digest_of("NoSuchObject", {})


class SubjectKeyTest(unittest.TestCase):
    def test_establish_key_uses_sorted_root_set(self):
        key = review_subject_key(
            "ESTABLISH_MAINLINE", canonical_member_root_ids=("R2", "R1", "R2"))
        self.assertEqual((("R1", "R2"), "ESTABLISH_MAINLINE"), key)

    def test_keys_never_contain_trade_date(self):
        key = review_subject_key(
            "CONFIRM_FADE", mainline_id="m1", identity_cycle_id="c1")
        self.assertEqual(("m1", "c1", "CONFIRM_FADE"), key)

    def test_missing_component_rejected(self):
        with self.assertRaises(CmdContractError):
            review_subject_key("EXIT_LIVE", mainline_id="m1")

    def test_appoint_role_first_tenure_none(self):
        key = review_subject_key(
            "APPOINT_ROLE", mainline_id="m1", identity_cycle_id="c1",
            role_type="FORMAL_LEADER", previous_tenure_id=None)
        self.assertEqual(("m1", "c1", "FORMAL_LEADER", None, "APPOINT_ROLE"),
                         key)


class Section54Test(unittest.TestCase):
    def test_permanently_blocked_fixed_shape(self):
        for kind in ("CHANGE_SCOPE", "REVOKE_MAINLINE", "DELIST_MAINLINE"):
            shape = derive_section54(kind, SnapshotDomain.LIVE_SCOPE)
            self.assertEqual((SnapshotDomain.LIVE_SCOPE,),
                             shape.affected_domains)
            self.assertEqual((), shape.ledger_write_domains)
            self.assertEqual((), shape.produced_snapshot_domains)

    def test_other_kinds_not_covered_by_skeleton(self):
        with self.assertRaises(CmdContractError):
            derive_section54("ANNOTATE_MAINLINE",
                             SnapshotDomain.FORMAL_FADE_CMD)


class CasPredicateTest(unittest.TestCase):
    def test_conflict_requires_intersection_and_newer(self):
        rows = [{
            "conflict_domains": ["FORMAL_FADE_CMD"],
            "cmd_applied_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        }]
        parent = datetime(2026, 12, 17, tzinfo=timezone.utc)
        self.assertTrue(has_newer_conflicting_command(
            rows, conflict_domains=("FORMAL_FADE_CMD",),
            parent_ledger_as_of=parent))
        self.assertFalse(has_newer_conflicting_command(
            rows, conflict_domains=("LIVE_SCOPE",),
            parent_ledger_as_of=parent))
        self.assertFalse(has_newer_conflicting_command(
            rows, conflict_domains=("FORMAL_FADE_CMD",),
            parent_ledger_as_of=datetime(2026, 12, 19,
                                          tzinfo=timezone.utc)))


class HeldPriorityTest(unittest.TestCase):
    def test_priority_order(self):
        self.assertEqual(
            "ROOT_CONFLICT",
            primary_held_diagnostic(["VERSION_COEXISTENCE", "ROOT_CONFLICT"]))
        self.assertEqual(
            "REJECTED_REAPPEARANCE",
            primary_held_diagnostic(
                ["VERSION_COEXISTENCE", "REJECTED_REAPPEARANCE"]))
        self.assertIsNone(primary_held_diagnostic([]))
        with self.assertRaises(CmdContractError):
            primary_held_diagnostic(["SOMETHING_ELSE"])


class ExactKeyAndBindingTest(unittest.TestCase):
    def test_latest_rejected(self):
        with self.assertRaises(CmdContractError):
            ExactProposalKey("M08", "p1", "latest")

    def test_formal_binding_rejects_run_scope(self):
        with self.assertRaises(CmdContractError):
            EnvironmentBinding.derive(1, 2, 3, "public", "FORMAL", "scope")

    def test_binding_digest_stable(self):
        a = EnvironmentBinding.derive(11, 22, 33, "cmd_iso_x", "ISOLATED", "s1")
        b = EnvironmentBinding.derive(11, 22, 33, "cmd_iso_x", "ISOLATED", "s1")
        self.assertEqual(a.binding_digest, b.binding_digest)
        self.assertEqual("11:22", a.database_identity)
        self.assertEqual("33:cmd_iso_x", a.schema_identity)

    def test_idempotency_key_stable_and_bound(self):
        k1 = execution_idempotency_key("cmd-1", "a" * 64, "b" * 64)
        k2 = execution_idempotency_key("cmd-1", "a" * 64, "b" * 64)
        k3 = execution_idempotency_key("cmd-1", "a" * 64, "c" * 64)
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k3)


if __name__ == "__main__":
    unittest.main()
