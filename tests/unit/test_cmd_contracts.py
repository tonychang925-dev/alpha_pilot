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
    subject_key_digest,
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
            "CommandAttempt": (11, 1),
            "CommandAttemptResultEvent": (17, 1),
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

    def test_zhongjun_role_type_blocked_at_subject_key(self):
        # Round-2 item 3: role_type closed set enforced at the
        # mechanical entry; FORMAL_ZHONGJUN is in the set but blocked.
        with self.assertRaises(CmdContractError):
            review_subject_key(
                "APPOINT_ROLE", mainline_id="m1", identity_cycle_id="c1",
                role_type="FORMAL_ZHONGJUN", previous_tenure_id=None)
        with self.assertRaises(CmdContractError):
            review_subject_key(
                "REVOKE_ROLE", mainline_id="m1", identity_cycle_id="c1",
                role_type="SOMETHING_ELSE", target_tenure_id="t1")

    def test_role_type_enum_and_str_normalise_to_one_key(self):
        # Round-7 supplement item 5 (issue #15 comment 7840250862):
        # an enum role_type and the equal string must produce the
        # SAME subject key and digest (rounds 1-6 split them across
        # the E / S canonical tags).
        import enum

        class _Role(enum.Enum):
            FORMAL_LEADER = "FORMAL_LEADER"

        by_str = review_subject_key(
            "APPOINT_ROLE", mainline_id="m1", identity_cycle_id="c1",
            role_type="FORMAL_LEADER", previous_tenure_id=None)
        by_enum = review_subject_key(
            "APPOINT_ROLE", mainline_id="m1", identity_cycle_id="c1",
            role_type=_Role.FORMAL_LEADER, previous_tenure_id=None)
        self.assertEqual(by_str, by_enum)
        self.assertEqual("FORMAL_LEADER", by_enum[2])
        self.assertEqual(subject_key_digest(by_str),
                         subject_key_digest(by_enum))

    def test_group_elements_normalise_str_and_single_tuple(self):
        # Round-7 supplement item 5: a bare string group element
        # and the equal one-element tuple are one logical member.
        by_str = review_subject_key(
            "CORRECT_FORMAL_HISTORY", original_effect_target_ref="t1",
            group_member_subject_keys=["key-a", ("key-b", None)])
        by_tuple = review_subject_key(
            "CORRECT_FORMAL_HISTORY", original_effect_target_ref="t1",
            group_member_subject_keys=[("key-a",), ("key-b", None)])
        self.assertEqual(by_str, by_tuple)
        self.assertEqual(subject_key_digest(by_str),
                         subject_key_digest(by_tuple))

    def test_group_list_element_refused_not_bare_type_error(self):
        # Round-7 item 6 / supplement item 5: a list element is a
        # contract refusal, never a bare TypeError from set().
        with self.assertRaises(CmdContractError):
            review_subject_key(
                "CORRECT_FORMAL_HISTORY",
                original_effect_target_ref="t1",
                group_member_subject_keys=[["key-a"]])

    def test_group_sort_tolerates_none_components(self):
        # Round-7 supplement item 5: member keys holding None in a
        # position where a sibling holds a string sort
        # deterministically instead of raising TypeError.
        key = review_subject_key(
            "CORRECT_FORMAL_HISTORY", original_effect_target_ref="t1",
            group_member_subject_keys=[("b", None), ("a", "x"),
                                       ("a", None)])
        self.assertEqual(
            (("a", "x"), ("a", None), ("b", None)), key[1])


class Section54Test(unittest.TestCase):
    def test_permanently_blocked_fixed_shape(self):
        targets = {
            "CHANGE_SCOPE": "LIVE_SCOPE",
            "REVOKE_MAINLINE": "REGISTRY_LIVE_IDENTITY",
            "DELIST_MAINLINE": "REGISTRY_LIVE_IDENTITY",
        }
        for kind, target in targets.items():
            shape = derive_section54(kind, target)
            self.assertEqual((target,), shape.affected_domains)
            self.assertEqual((), shape.ledger_write_domains)
            self.assertEqual((), shape.produced_snapshot_domains)

    def test_blocked_target_mismatch_rejected(self):
        with self.assertRaises(CmdContractError):
            derive_section54("REVOKE_MAINLINE", "LIVE_SCOPE")

    def test_other_kinds_not_covered_by_narrow_surface(self):
        with self.assertRaises(CmdContractError):
            derive_section54("ANNOTATE_MAINLINE",
                             SnapshotDomain.FORMAL_FADE_CMD)

    def test_full_row_confirm_fade(self):
        from core.contracts.cmd import derive_section54_row
        row = derive_section54_row("CONFIRM_FADE")
        self.assertEqual("FORMAL_FADE_CMD", row.target_domain)
        self.assertEqual(("FORMAL_FADE_CMD",), row.ledger_write_domains)
        self.assertEqual(("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"),
                         row.carried_companion_domains)
        self.assertEqual(
            {"REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE", "FORMAL_FADE_CMD"},
            set(row.affected_domains))

    def test_full_row_correct_requires_object_kind(self):
        from core.contracts.cmd import derive_section54_row
        with self.assertRaises(CmdContractError):
            derive_section54_row("CORRECT_FORMAL_HISTORY")
        row = derive_section54_row(
            "CORRECT_FORMAL_HISTORY", correct_object_kind="LIVE_EXIT_EVENT")
        self.assertEqual("FORMAL_FADE_CMD", row.target_domain)
        self.assertEqual(3, len(row.ledger_write_domains))

    def test_full_row_exit_live(self):
        # Round-2 item 32: the EXIT_LIVE row exists (round 1 raised a
        # bare KeyError); the UB-14 variant widens the ledger set only.
        from core.contracts.cmd import derive_section54_row
        row = derive_section54_row("EXIT_LIVE")
        self.assertEqual("REGISTRY_LIVE_IDENTITY", row.target_domain)
        self.assertEqual(
            ("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE", "FORMAL_FADE_CMD"),
            row.ledger_write_domains)
        self.assertEqual(row.ledger_write_domains,
                         row.produced_snapshot_domains)
        self.assertEqual((), row.carried_companion_domains)
        wide = derive_section54_row(
            "EXIT_LIVE", exit_live_non_fade_with_active_pool=True)
        self.assertEqual(4, len(wide.ledger_write_domains))
        self.assertIn("ACTIVE_POOL_T_MINUS_1", wide.ledger_write_domains)
        self.assertEqual(3, len(wide.produced_snapshot_domains))


class ClosedSetsTest(unittest.TestCase):
    """Pre-review M5: every closed set asserted value-by-value against
    the frozen design text."""

    def test_principal_kinds_17(self):
        from core.contracts.cmd import PRINCIPAL_KINDS
        self.assertEqual({
            "AI_OP", "SYSTEM_PROPOSAL_PRODUCER", "MANUAL_PROPOSER",
            "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
            "CMD_EXECUTOR", "CMD_IDENTITY_REGISTRAR", "CMD_AUDIT_READER",
            "CMD_VERSION_READER", "CMD_FAILURE_AUDITOR",
            "CMD_STOP_CONTROLLER", "CMD_RUN_AUTHORIZER",
            "CMD_INITIALIZATION_AUTHORIZER", "M12_CONSUMER_READER",
            "RW_OBSERVATION_PRODUCER", "TEMP_ASSET_ASSEMBLER",
        }, set(PRINCIPAL_KINDS))

    def test_queue_derived_states_11(self):
        # Round-2 ruling (7835315400): the frozen 11 values govern;
        # the round-1 10-value count was the pre-review side's error.
        from core.contracts.cmd import QUEUE_DERIVED_STATES
        self.assertEqual({
            "PENDING_REVIEW", "REVIEW_CONFIRMED", "ANALYST_REJECTED",
            "OWNER_APPROVED", "OWNER_NOT_APPROVED", "WITHDRAWN", "APPLIED",
            "COMMAND_BLOCKED", "HELD_FOR_REVIEW", "NOT_SELECTED",
            "R2_CANDIDATE_CONFIRMED_AWAITING_R1",
        }, set(QUEUE_DERIVED_STATES))

    def test_queue_event_kinds_13(self):
        from core.contracts.cmd import QUEUE_EVENT_KINDS
        self.assertEqual({
            "ENQUEUED_PENDING", "ENQUEUED_HELD",
            "HELD_RELEASED_TO_PRIOR_STATE", "MARKED_NOT_SELECTED",
            "ANALYST_CONFIRMED", "ANALYST_REJECTED", "OWNER_APPROVED",
            "OWNER_APPROVED_DIRECT", "OWNER_NOT_APPROVED", "WITHDRAWN",
            "COMMAND_APPLIED", "COMMAND_BLOCKED_TERMINAL",
            "OWNER_CONFIRMED_R2_FADE_CANDIDATE",
        }, set(QUEUE_EVENT_KINDS))

    def test_proposal_source_kinds_four(self):
        # SS3.5 / SS4.4.1 frozen four; DERIVATION is not a source kind.
        from core.contracts.cmd import PROPOSAL_SOURCE_KINDS
        self.assertEqual({
            "SYSTEM", "MANUAL", "OP_OPINION", "ANALYST_R2_PROMOTION",
        }, set(PROPOSAL_SOURCE_KINDS))

    def test_attempt_sets(self):
        from core.contracts.cmd import (
            ATTEMPT_RESULT_STATUSES, ATTEMPT_TERMINATION_KINDS,
            AUDIT_ATTEMPT_KINDS, FAILURE_CLASSES,
        )
        self.assertEqual({"SUCCEEDED", "BLOCKED", "FAILED",
                          "COMMIT_UNKNOWN"}, set(ATTEMPT_RESULT_STATUSES))
        self.assertEqual({
            "NORMAL_COMPLETION", "DETERMINISTIC_REJECTION",
            "TECHNICAL_FAILURE", "WITHDRAWN_BEFORE_COMMIT",
            "CONSISTENCY_VIOLATION",
        }, set(ATTEMPT_TERMINATION_KINDS))
        self.assertEqual({"COMMAND_ATTEMPT", "PRODUCTION_ATTEMPT", "NONE"},
                         set(AUDIT_ATTEMPT_KINDS))
        self.assertEqual({"ADMISSION_REJECTION", "EXECUTION_FAILURE"},
                         set(FAILURE_CLASSES))

    def test_decision_and_approval_sets(self):
        from core.contracts.cmd import (
            APPROVAL_PURPOSE_KINDS, DECISION_KINDS, REVIEW_MODES,
        )
        self.assertEqual({"WITHDRAW_BEFORE_EXECUTION",
                          "CONFIRM_R2_FADE_CANDIDATE"}, set(DECISION_KINDS))
        self.assertEqual({
            "NORMAL_COMMAND_EXECUTION", "CORRECTION_REGISTRATION_ERROR",
            "EXPLICIT_NEW_BUSINESS_RULING_RESERVED",
        }, set(APPROVAL_PURPOSE_KINDS))
        self.assertEqual({"ANALYST_REVIEWED", "OWNER_DIRECT_RULING"},
                         set(REVIEW_MODES))

    def test_manual_six(self):
        from core.contracts.cmd import MANUAL_PROPOSAL_KINDS
        self.assertEqual({
            "REVOKE_MAINLINE", "DELIST_MAINLINE", "EXIT_LIVE",
            "ANNOTATE_MAINLINE", "NORMAL_END_ROLE",
            "CORRECT_FORMAL_HISTORY",
        }, set(MANUAL_PROPOSAL_KINDS))


class SourceMapTest(unittest.TestCase):
    def test_m09_r1_only_confirm_fade(self):
        from core.contracts.cmd import resolve_proposal_source
        kind, blocked = resolve_proposal_source(
            proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
            producer_module="M09")
        self.assertEqual("CONFIRM_FADE", kind)
        self.assertIsNone(blocked)
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
                producer_module="M08")

    def test_m08_discriminators(self):
        from core.contracts.cmd import resolve_proposal_source
        kind, _ = resolve_proposal_source(
            proposal_kind="PROPOSE_NEW_MAINLINE",
            proposal_source_kind="SYSTEM", producer_module="M08",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE")
        self.assertEqual("ESTABLISH_MAINLINE", kind)
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="PROPOSE_NEW_MAINLINE",
                proposal_source_kind="SYSTEM", producer_module="M08",
                identity_classification="HISTORICAL_RESTART",
                recommendation_action="PROPOSE_NEW_MAINLINE")

    def test_manual_licence(self):
        from core.contracts.cmd import resolve_proposal_source
        kind, _ = resolve_proposal_source(
            proposal_kind="EXIT_LIVE", proposal_source_kind="MANUAL",
            producer_module="MANUAL_PROPOSER")
        self.assertEqual("EXIT_LIVE", kind)
        for bad in ("CONFIRM_FADE", "APPOINT_ROLE", "ESTABLISH_MAINLINE",
                    "CHANGE_SCOPE"):
            with self.assertRaises(CmdContractError):
                resolve_proposal_source(
                    proposal_kind=bad, proposal_source_kind="MANUAL",
                    producer_module="MANUAL_PROPOSER")

    def test_challenger_and_change_scope_have_no_source(self):
        from core.contracts.cmd import resolve_proposal_source
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="POSITION_CHALLENGER_CANDIDATE",
                proposal_source_kind="SYSTEM", producer_module="M10")
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="CHANGE_SCOPE",
                proposal_source_kind="SYSTEM", producer_module="M08")

    def test_m11_exit_recommendations_closed(self):
        from core.contracts.cmd import resolve_proposal_source
        for literal in ("EXIT_RECOMMENDED_MA10_BREAK",
                        "EXIT_RECOMMENDED_FORMAL_FADE",
                        "EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE"):
            kind, _ = resolve_proposal_source(
                proposal_kind=literal, proposal_source_kind="SYSTEM",
                producer_module="M11", qualification_domain="MAINLINE")
            self.assertEqual("EXIT_POOL_QUALIFICATION", kind)
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="EXIT_REVIEW_OTHER",
                proposal_source_kind="SYSTEM", producer_module="M11",
                qualification_domain="MAINLINE")

    def test_pool_domain_dual_check_both_sides(self):
        # Round-3 item 2: ADMIT and EXIT share the same dual check --
        # qualification_domain must be exactly MAINLINE; None and
        # garbage values are refused on BOTH sides (round 2 refused
        # None/garbage only on the admission side and only the
        # self-reported INDEPENDENT_TWO_BOARD on the exit side).
        from core.contracts.cmd import resolve_proposal_source
        for bad_domain in (None, "GARBAGE", "MAINLINE_TYPO", ""):
            with self.assertRaises(CmdContractError):
                resolve_proposal_source(
                    proposal_kind="EXIT_RECOMMENDED_MA10_BREAK",
                    proposal_source_kind="SYSTEM", producer_module="M11",
                    qualification_domain=bad_domain)
            with self.assertRaises(CmdContractError):
                resolve_proposal_source(
                    proposal_kind="ADMISSION_PROPOSED",
                    proposal_source_kind="SYSTEM", producer_module="M11",
                    qualification_domain=bad_domain)
        kind, _ = resolve_proposal_source(
            proposal_kind="EXIT_RECOMMENDED_FORMAL_FADE",
            proposal_source_kind="SYSTEM", producer_module="M11",
            qualification_domain="MAINLINE")
        self.assertEqual("EXIT_POOL_QUALIFICATION", kind)

    def test_zhongjun_maps_but_blocked(self):
        from core.contracts.cmd import resolve_proposal_source
        kind, blocked = resolve_proposal_source(
            proposal_kind="ZHONGJUN_CANDIDATE_PROPOSAL",
            proposal_source_kind="SYSTEM", producer_module="M10")
        self.assertEqual("APPOINT_ROLE", kind)
        self.assertIsNotNone(blocked)

    def test_op_opinion_registers_opinion_only(self):
        from core.contracts.cmd import resolve_proposal_source
        kind, blocked = resolve_proposal_source(
            proposal_kind="OP_OPINION", proposal_source_kind="OP_OPINION",
            producer_module="AI_OP")
        self.assertIsNone(kind)
        self.assertIsNotNone(blocked)
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="OP_OPINION",
                proposal_source_kind="OP_OPINION", producer_module="M09")

    def test_analyst_r2_promotion_entry_fail_closed(self):
        from core.contracts.cmd import resolve_proposal_source
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="ANALYST_R2_PROMOTION",
                proposal_source_kind="ANALYST_R2_PROMOTION",
                producer_module="M09")

    def test_exit_pool_two_board_symmetrically_blocked(self):
        from core.contracts.cmd import resolve_proposal_source
        with self.assertRaises(CmdContractError):
            resolve_proposal_source(
                proposal_kind="EXIT_RECOMMENDED_MA10_BREAK",
                proposal_source_kind="SYSTEM", producer_module="M11",
                qualification_domain="INDEPENDENT_TWO_BOARD")


class ReviewMatrixEntryTest(unittest.TestCase):
    """Round-2 item 4: SS3.1.2 typed ReviewMatrixEntry validation."""

    _CTX = ("REGISTRY_LIVE_IDENTITY", "PRODUCED_IN_TRANSACTION", None,
            "APPLIED_LOCAL_DATE", None, "REGISTRY_LEDGER_AS_OF",
            "EQ_LEDGER_AS_OF", None, None, None)
    _SEM = ("BLOCKED", "UNKNOWN", (), (), (), None)

    def test_probe_shape_accepted(self):
        from core.contracts.cmd import validate_review_matrix_entry
        entry = validate_review_matrix_entry(
            ("REGISTRY_LIVE_IDENTITY", "M09", self._CTX, self._SEM))
        self.assertEqual("REGISTRY_LIVE_IDENTITY", entry[0])
        self.assertEqual("BLOCKED", entry[3][0])

    def test_free_two_tuple_rejected(self):
        from core.contracts.cmd import validate_review_matrix_entry
        with self.assertRaises(CmdContractError):
            validate_review_matrix_entry(
                ("REGISTRY_LIVE_IDENTITY", "BLOCKED"))

    def test_pairing_and_fixed_literal_enforced(self):
        from core.contracts.cmd import validate_review_matrix_entry
        bad_ctx = ("REGISTRY_LIVE_IDENTITY", "PRODUCED_IN_TRANSACTION",
                   "snap-v1", "APPLIED_LOCAL_DATE", None,
                   "REGISTRY_LEDGER_AS_OF", "EQ_LEDGER_AS_OF",
                   None, None, None)
        with self.assertRaises(CmdContractError):
            validate_review_matrix_entry(
                ("REGISTRY_LIVE_IDENTITY", "M09", bad_ctx, self._SEM))
        bad_basis = ("REGISTRY_LIVE_IDENTITY",
                     "PRODUCED_IN_TRANSACTION", None,
                     "APPLIED_LOCAL_DATE", None, "WRONG_BASIS",
                     "EQ_LEDGER_AS_OF", None, None, None)
        with self.assertRaises(CmdContractError):
            validate_review_matrix_entry(
                ("REGISTRY_LIVE_IDENTITY", "M09", bad_basis, self._SEM))
        bad_sem = ("BLOCKED", "UNKNOWN", (), (), (), True)
        with self.assertRaises(CmdContractError):
            validate_review_matrix_entry(
                ("REGISTRY_LIVE_IDENTITY", "M09", self._CTX, bad_sem))

    def test_carried_explicit_version_shape(self):
        from core.contracts.cmd import validate_review_matrix_entry
        ctx = ("LIVE_SCOPE", "CARRIED_EXPLICIT_VERSION", "snap-v7",
               "EXPLICIT_DATE", date(2026, 12, 17),
               "LIVE_SCOPE_LEDGER_AS_OF", "GE_LEDGER_AS_OF",
               None, None, None)
        sem = ("COMPLETE", "VERIFIED", (), (), (), True)
        entry = validate_review_matrix_entry(
            ("LIVE_SCOPE", "M11", ctx, sem))
        self.assertEqual("LIVE_SCOPE", entry[0])


class CasGuardTest(unittest.TestCase):
    def test_guard_rows(self):
        from core.contracts.cmd import (
            derive_cas_guard_domains, derive_conflict_domains,
        )
        self.assertEqual(("ACTIVE_POOL_T_MINUS_1",),
                         derive_cas_guard_domains("EXIT_LIVE"))
        self.assertEqual(
            ("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"),
            derive_cas_guard_domains("CONFIRM_FADE"))
        self.assertEqual((), derive_cas_guard_domains("ESTABLISH_MAINLINE"))
        with self.assertRaises(CmdContractError):
            derive_cas_guard_domains("CORRECT_FORMAL_HISTORY")
        with self.assertRaises(CmdContractError):
            derive_conflict_domains("CONFIRM_FADE", ())
        conflict = derive_conflict_domains(
            "CONFIRM_FADE", (SnapshotDomain.FORMAL_FADE_CMD,))
        self.assertEqual(
            {"FORMAL_FADE_CMD", "REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"},
            set(conflict))


class EnvLockKeyTest(unittest.TestCase):
    def test_frozen_equation(self):
        import hashlib
        from core.contracts.cmd import canonical_encode, environment_lock_key
        digest = "a" * 64
        expected = int.from_bytes(
            hashlib.sha256(canonical_encode(
                ("CMD_ENV_LOCK_v1", digest))).digest()[:8],
            "big", signed=True)
        self.assertEqual(expected, environment_lock_key(digest))
        self.assertNotEqual(environment_lock_key("a" * 64),
                            environment_lock_key("b" * 64))
        with self.assertRaises(CmdContractError):
            environment_lock_key("not-a-digest")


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
        # SS3.13 frozen equation: SHA-256(canonical((approval_id,
        # approved_command_item_id))) -- nothing else enters.
        import hashlib
        from core.contracts.cmd import canonical_encode
        k1 = execution_idempotency_key("appr-1", "cmd-1")
        k2 = execution_idempotency_key("appr-1", "cmd-1")
        k3 = execution_idempotency_key("appr-2", "cmd-1")
        k4 = execution_idempotency_key("appr-1", "cmd-2")
        self.assertEqual(k1, k2)
        self.assertNotEqual(k1, k3)
        self.assertNotEqual(k1, k4)
        self.assertEqual(
            hashlib.sha256(canonical_encode(("appr-1", "cmd-1"))).hexdigest(),
            k1)
        with self.assertRaises(CmdContractError):
            execution_idempotency_key("", "cmd-1")


class AiOpExactKeyTest(unittest.TestCase):
    def test_ai_op_component_in_closed_set(self):
        # Round-4 group 9 (PM ruling 7837133347): AI_OP is a legal
        # ExactProposalKey producer component (the OP_OPINION
        # registration port); a garbage component is still refused.
        key = ExactProposalKey("AI_OP", "prop-op", "asset-v1")
        self.assertEqual("AI_OP", key.producer_module_or_source)
        with self.assertRaises(CmdContractError):
            ExactProposalKey("AI_OP_TYPO", "prop-op", "asset-v1")

    def test_components_strict_non_empty_str(self):
        # Round-5 group 9 (comment 7838017353): every component is a
        # strict non-empty str -- an int proposal_id or a float
        # pinned_version_ref passed construction in rounds 1-4.
        with self.assertRaises(CmdContractError):
            ExactProposalKey("M09", 123, "asset-v1")
        with self.assertRaises(CmdContractError):
            ExactProposalKey("M09", "prop-x", 1.9)
        with self.assertRaises(CmdContractError):
            ExactProposalKey("M09", "prop-x", "")
        with self.assertRaises(CmdContractError):
            ExactProposalKey(123, "prop-x", "asset-v1")


class StoreConstructorGuardTest(unittest.TestCase):
    """Round-4 group 7: constructor-time connection pinning.  The
    store never connects at construction, so these are pure
    real-code-path checks (no doubles)."""

    def _construct(self, **kwargs):
        from source_adapters.market.cmd_postgres import CmdLedgerStore
        kwargs.setdefault("schema", "cmd_iso_unit_guard")
        return CmdLedgerStore(**kwargs)

    def test_valid_construction(self):
        self.assertEqual("cmd_iso_unit_guard",
                         self._construct().schema)

    def test_port_type_checked(self):
        with self.assertRaises(CmdContractError):
            self._construct(port=5434.0)
        with self.assertRaises(CmdContractError):
            self._construct(port="5434")
        with self.assertRaises(CmdContractError):
            self._construct(port=True)

    def test_host_and_dbname_type_checked(self):
        with self.assertRaises(CmdContractError):
            self._construct(host=123)
        with self.assertRaises(CmdContractError):
            self._construct(dbname=123)

    def test_user_pinned(self):
        with self.assertRaises(CmdContractError):
            self._construct(user="postgres")

    def test_pgpassfile_whitelist(self):
        with self.assertRaises(CmdContractError):
            self._construct(pgpassfile="/tmp/other-pgpass")
        self._construct(pgpassfile=None)

    def test_pg_bypass_env_refused(self):
        import os
        for var in ("PGHOSTADDR", "PGSERVICE"):
            os.environ[var] = "bypass"
            try:
                with self.assertRaises(CmdContractError):
                    self._construct()
            finally:
                del os.environ[var]

    def test_pgpassword_env_refused(self):
        # Round-5 group 7: PGPASSWORD joins the bypass set -- libpq
        # consults it before any passfile.
        import os
        os.environ["PGPASSWORD"] = "bypass"
        try:
            with self.assertRaises(CmdContractError):
                self._construct()
            with self.assertRaises(CmdContractError):
                self._construct(pgpassfile=None)
        finally:
            del os.environ["PGPASSWORD"]

    def test_pgpassfile_env_mismatch_refused(self):
        # Round-5 group 7: an environment PGPASSFILE naming a file
        # other than the pinned one refuses construction; naming
        # exactly the pinned file is accepted.
        import os
        from source_adapters.market.cmd_postgres import (
            DEFAULT_PGPASSFILE)
        os.environ["PGPASSFILE"] = "/tmp/env-pgpass"
        try:
            with self.assertRaises(CmdContractError):
                self._construct()
            with self.assertRaises(CmdContractError):
                self._construct(pgpassfile=None)
        finally:
            del os.environ["PGPASSFILE"]
        os.environ["PGPASSFILE"] = DEFAULT_PGPASSFILE
        try:
            self._construct()
        finally:
            del os.environ["PGPASSFILE"]


class ResultEventPairingTest(unittest.TestCase):
    """Round-4 group 4: the three SS3.4 pairings round 3 missed.
    Pairing violations raise before any store write, so the service
    is exercised against a real (unconnected) store object."""

    def _service(self):
        from engines.cmd_engine.ledger_service import CmdChainService
        from source_adapters.market.cmd_postgres import CmdLedgerStore
        store = CmdLedgerStore(schema="cmd_iso_unit_guard")
        binding = EnvironmentBinding.derive(
            1, 2, 3, "cmd_iso_unit_guard", "ISOLATED", "unit")
        return CmdChainService(store, binding)

    def _attempt(self):
        return {
            "attempt_id": "att-unit", "command_group_id": None,
            "command_id": "cmd-unit",
            "execution_idempotency_key": "key-unit",
            "executor_principal_id": "executor-1",
            "executor_principal_kind": "CMD_EXECUTOR",
            "executor_verified_identity_ref": "idir-executor",
            "group_attempt_id": None,
        }

    def _auditor(self):
        return {"principal_id": "auditor-1",
                "principal_kind": "CMD_FAILURE_AUDITOR",
                "identity_registration_id": "idir-auditor"}

    def _executor(self):
        return {"principal_id": "executor-1",
                "principal_kind": "CMD_EXECUTOR",
                "identity_registration_id": "idir-executor"}

    def test_failed_requires_failure_audit_ref(self):
        with self.assertRaises(CmdContractError):
            self._service()._result_event(
                attempt=self._attempt(), result_status="FAILED",
                termination_kind="TECHNICAL_FAILURE",
                failure_audit_ref=None, recorded_by=self._auditor())

    def test_non_succeeded_requires_receipt_none(self):
        with self.assertRaises(CmdContractError):
            self._service()._result_event(
                attempt=self._attempt(), result_status="BLOCKED",
                termination_kind="DETERMINISTIC_REJECTION",
                failure_audit_ref="fa-1", receipt_ref="rcpt-1",
                recorded_by=self._auditor())

    def test_commit_unknown_requires_failure_audit_none(self):
        with self.assertRaises(CmdContractError):
            self._service()._result_event(
                attempt=self._attempt(), result_status="COMMIT_UNKNOWN",
                termination_kind=None, failure_audit_ref="fa-1",
                recorded_by=self._executor())




class Round6SchemaShapeTest(unittest.TestCase):
    """Round-6 groups 9/10 (comment 7839082217): the exact-key CHECK
    carries key-existence legs, and queue_version_registration
    carries subject_key_digest end to end (DDL + whitelist)."""

    def test_exact_key_check_has_existence_legs(self):
        from source_adapters.market.cmd_postgres import _DDL
        stmt = next(s for s in _DDL
                    if "proposal_registration_exact_key_shape" in s)
        for leg in ("exact_proposal_key ? "
                    "'producer_module_or_source'",
                    "exact_proposal_key ? 'proposal_id'",
                    "exact_proposal_key ? 'pinned_version_ref'"):
            self.assertIn(leg, stmt)

    def test_queue_version_subject_digest_column(self):
        from source_adapters.market.cmd_postgres import (
            _DDL, _TABLE_COLUMNS)
        stmt = next(s for s in _DDL
                    if "queue_version_id text PRIMARY KEY" in s)
        self.assertIn("subject_key_digest", stmt)
        self.assertIn("subject_key_digest",
                      _TABLE_COLUMNS["queue_version_registration"])



class Round6SupplementTest(unittest.TestCase):
    """Round-6 supplement (comment 7839640833): replay redaction is
    a pure copy transform; the malformed determination is a
    structured subclass, not a substring match."""

    def test_replay_row_redaction(self):
        from engines.cmd_engine.ledger_service import (
            _redacted_replay_row)
        row = {"command_id": "cmd-x",
               "owner_verified_identity_ref": "idir-owner",
               "executor_verified_identity_ref": "idir-exec",
               "approval_ref": "appr-1"}
        out = _redacted_replay_row(row)
        self.assertIsNone(out["owner_verified_identity_ref"])
        self.assertIsNone(out["executor_verified_identity_ref"])
        self.assertEqual("appr-1", out["approval_ref"])
        self.assertEqual("idir-owner",
                         row["owner_verified_identity_ref"])

    def test_malformed_error_is_structured(self):
        from engines.cmd_engine.ledger_service import (
            _MalformedStoredKeyError)
        self.assertTrue(issubclass(_MalformedStoredKeyError,
                                   CmdContractError))

if __name__ == "__main__":
    unittest.main()
