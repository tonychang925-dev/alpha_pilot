"""AlphaPilot Phase 1A CMD contracts -- slice 1 (command ledger skeleton).

依据 (frozen sources, verified 2026-12-18 by Julia):
- AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1, alpha-pilot-knowledge main 5ef924b0,
  7918 lines, SHA-256 fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d
  (sections cited inline as "design SSx.y").
- AP-PHASE1A-CMD-CONTRACT-v0.1, alpha-pilot-knowledge main 906332aa,
  501 lines, SHA-256 9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005.

Slice 1 scope (issue #15 dispatch 7831921703): command ledger and the
four-stage chain skeleton (proposal / review / approval / effect),
idempotency and version-conflict rejection.  Domain object write sets and
snapshot production belong to slice 2; RLS / A13 to slice 3; acceptance
binding (A04/A11/A12) to slice 4.  Nothing in this module invents business
rules: every closed set below is copied from the frozen design text.

No SQL, no fallback, no mock behavior.  Missing or out-of-set input raises
CmdContractError (the write-side BLOCKED surface); nothing is defaulted.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m09 import M09EntryKind, R1NextStepAuthority
from core.contracts.m10 import (
    CandidateChannelStatus,
    FormalRoleType,
    PriorAnchorAggregateState,
    PriorRoleAnchorState,
    RoleCandidateProposalKind,
)
from core.contracts.m11 import (
    AdmissionDisposition,
    FormalFadeRecordState,
    FormalRolePresenceState,
    HistoricalObservationStatus,
    LifecycleRecommendation,
    ObservationDisposition,
    QualificationDomainType,
)
from core.contracts.m12 import (
    AuthorizationDecisionKind,
    ExecutionMode,
    OperationChannel,
    SnapshotDomain,
    SnapshotEmptyKind,
)
from core.contracts.m14 import ImplicatedAnchorVerdict, LiveAnchorVerdict

CMD_DESIGN_VERSION = "CMD-DETAILED-DESIGN-v0.1@5ef924b0"
CMD_CONTRACT_VERSION = "CMD-CONTRACT-v0.1@906332aa"


class CmdContractError(ValueError):
    """Closed-set / canonical-encoding rejection (write-side BLOCKED)."""


# ---------------------------------------------------------------------------
# SS7.4.1 CMD-CANONICAL-ENCODING-v1 (byte-exact)
#
# Every value encodes as: tag (1 ASCII byte) || byte_len (uint64 big-endian)
# || payload.  float is forbidden anywhere in a formal DTO or digest.
# ---------------------------------------------------------------------------

_TAG_NONE = b"N"
_TAG_BOOL = b"B"
_TAG_INT = b"I"
_TAG_STR = b"S"
_TAG_ENUM = b"E"
_TAG_DATE = b"D"
_TAG_DATETIME = b"T"
_TAG_DECIMAL = b"M"
_TAG_TUPLE = b"A"
_TAG_OBJECT = b"O"

# The 24 frozen Python Enum types allowed the E tag (design SS7.4.1 item 1,
# identical to SS1.4.2 table 1.4.2-A).  Every other CMD closed-set string
# field encodes with the S tag.
_E_TAG_ENUM_TYPES = (
    SnapshotDomain,
    SnapshotEmptyKind,
    OperationChannel,
    ExecutionMode,
    AuthorizationDecisionKind,
    ArtifactStatus,
    PublishEligibility,
    FormalRoleType,
    PriorRoleAnchorState,
    PriorAnchorAggregateState,
    CandidateChannelStatus,
    RoleCandidateProposalKind,
    QualificationDomainType,
    AdmissionDisposition,
    LifecycleRecommendation,
    FormalRolePresenceState,
    FormalFadeRecordState,
    ObservationDisposition,
    HistoricalObservationStatus,
    LiveAnchorVerdict,
    ImplicatedAnchorVerdict,
    M09EntryKind,
    R1NextStepAuthority,
    SaveStatus,
)
_E_TAG_ENUM_TYPE_NAMES = frozenset(t.__name__ for t in _E_TAG_ENUM_TYPES)


def _frame(tag: bytes, payload: bytes) -> bytes:
    return tag + len(payload).to_bytes(8, "big") + payload


def _encode_str(value: str) -> bytes:
    if type(value) is not str:
        raise CmdContractError(f"S tag requires str, got {type(value).__name__}")
    return _frame(_TAG_STR, value.encode("utf-8"))


def _decimal_payload(value: Decimal) -> bytes:
    if not value.is_finite():
        raise CmdContractError("Decimal NaN/Infinity forbidden in canonical encoding")
    if value == 0:
        return b"0"
    text = format(value.normalize(), "f")
    if text in ("-0", "-0.0"):
        return b"0"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    if text.startswith("-0") and Decimal(text) == 0:
        return b"0"
    return text.encode("ascii")


def canonical_encode(value: Any) -> bytes:
    """Encode one value per CMD-CANONICAL-ENCODING-v1 (design SS7.4.1)."""
    if value is None:
        return _frame(_TAG_NONE, b"")
    if type(value) is bool:
        return _frame(_TAG_BOOL, b"\x01" if value else b"\x00")
    if type(value) is int:
        if value == 0:
            payload = b"0"
        else:
            payload = str(value).encode("ascii")
        return _frame(_TAG_INT, payload)
    if type(value) is str:
        return _encode_str(value)
    if isinstance(value, Enum):
        type_name = type(value).__name__
        if type_name not in _E_TAG_ENUM_TYPE_NAMES or type(value) not in _E_TAG_ENUM_TYPES:
            raise CmdContractError(
                f"Enum type {type_name} is not in the frozen E-tag list (SS7.4.1)"
            )
        literal = value.value
        if type(literal) is not str:
            raise CmdContractError(f"E-tag Enum {type_name} literal must be str")
        return _frame(_TAG_ENUM, _encode_str(type_name) + _encode_str(literal))
    if type(value) is datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise CmdContractError("naive datetime rejected by canonical encoding")
        utc = value.astimezone(timezone.utc)
        payload = utc.strftime("%Y-%m-%dT%H:%M:%S.%f").encode("ascii") + b"Z"
        if len(payload) != 27:
            raise CmdContractError("datetime payload must be exactly 27 bytes")
        return _frame(_TAG_DATETIME, payload)
    if type(value) is date:
        return _frame(_TAG_DATE, value.isoformat().encode("ascii"))
    if isinstance(value, Decimal):
        return _frame(_TAG_DECIMAL, _decimal_payload(value))
    if isinstance(value, tuple):
        return _frame(_TAG_TUPLE, b"".join(canonical_encode(v) for v in value))
    canonical_keys = getattr(value, "_canonical_keys", None)
    if canonical_keys is not None and hasattr(value, "as_fields"):
        return encode_object(type(value).__name__, value.as_fields(),
                             canonical_keys)
    raise CmdContractError(
        f"type {type(value).__name__} has no canonical encoding; "
        "float and open containers are forbidden (SS7.4.1)"
    )


def encode_object(object_type_name: str, fields: Mapping[str, Any],
                  included_keys: tuple[str, ...]) -> bytes:
    """Encode a closed-key object (O tag, design SS7.4.1).

    The field key set must equal ``included_keys`` exactly: a missing key or
    an extra key is a rejection, never a default.
    """
    keys = tuple(fields.keys())
    if set(keys) != set(included_keys) or len(keys) != len(included_keys):
        raise CmdContractError(
            f"{object_type_name}: key set mismatch; missing="
            f"{sorted(set(included_keys) - set(keys))} extra="
            f"{sorted(set(keys) - set(included_keys))}"
        )
    ordered = sorted(included_keys, key=lambda k: k.encode("utf-8"))
    payload = _encode_str(object_type_name)
    for key in ordered:
        payload += _encode_str(key)
        payload += canonical_encode(fields[key])
    return _frame(_TAG_OBJECT, payload)


def object_digest(object_type_name: str, fields: Mapping[str, Any],
                  included_keys: tuple[str, ...]) -> str:
    """SHA-256 hex of the canonical object encoding."""
    return hashlib.sha256(encode_object(object_type_name, fields, included_keys)).hexdigest()


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


def require_sha256_hex(value: Any, field_name: str) -> str:
    if type(value) is not str or not _SHA256_HEX.match(value):
        raise CmdContractError(f"{field_name} must be a 64-char lowercase hex digest")
    return value


# ---------------------------------------------------------------------------
# SS7.4.1 digest key sets (included / excluded) for the slice-1 objects.
# Copied verbatim from the SS7.4.1 true list; included + excluded == the
# object's full field table for each object.
# ---------------------------------------------------------------------------

DIGEST_KEY_SETS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "CMD-COMMAND-DIGEST-v1": (
        (
            "affected_domains", "business_effective_date", "command_group_id",
            "command_kind", "companion_expectations", "environment_binding",
            "expected_effect_keys", "expected_effect_specs",
            "expected_parent_versions", "group_proposal_ref",
            "in_group_dependency_refs", "known_prior_command_refs",
            "member_order", "member_proposal_ref", "parent_ledger_as_of",
            "prior_applied_dependency_refs", "proposal_digest", "proposal_ref",
            "proposal_version", "queue_version_id", "readback_matrix",
            "reason_ref", "review_matrix", "review_ref", "target_domain",
            "target_identity_key", "typed_payload",
        ),
        (
            "command_id", "submission_idempotency_key", "submitter_principal_id",
            "submitter_principal_kind", "submitter_verified_identity_ref",
            "catchup_locked", "catchup_plan_ref", "created_at", "draft_digest",
        ),
    ),
    "CommandGroup": (
        (
            "builder_principal_id", "builder_principal_kind",
            "builder_verified_identity_ref", "command_group_id", "created_at",
            "environment_binding", "execution_order", "expected_parent_versions",
            "group_proposal_digest", "group_proposal_ref", "member_command_ids",
            "member_item_digests",
        ),
        ("group_digest",),
    ),
    "OwnerApprovalRecord": (
        (
            "approval_decision", "approval_id", "approval_purpose_kind",
            "approved_at", "approved_command_item_id", "business_effective_date",
            "command_digest", "command_group_id", "command_id",
            "companion_expectations", "direct_ruling_basis_refs",
            "direct_ruling_declaration", "environment_binding",
            "expected_parent_versions", "group_digest", "member_command_ids",
            "owner_principal_id", "owner_principal_kind",
            "owner_verified_identity_ref", "readback_matrix", "review_digest",
            "review_matrix", "review_mode", "review_ref",
            "reviewer_principal_id", "reviewer_principal_kind",
        ),
        ("approval_digest",),
    ),
    "OwnerDecisionEvent": (
        (
            "approval_ref", "command_digest", "command_id", "decided_at",
            "decision_event_id", "decision_kind", "environment_binding",
            "owner_principal_id", "owner_principal_kind",
            "owner_verified_identity_ref", "reason_ref",
        ),
        ("decision_digest",),
    ),
    "AnalystReviewRecord": (
        (
            "proposal_digest", "proposal_ref", "proposal_version",
            "review_decision", "review_evidence_refs", "review_id",
            "reviewed_at", "reviewer_principal_id", "reviewer_principal_kind",
            "reviewer_verified_identity_ref",
        ),
        ("review_digest",),
    ),
    "ProposalRegistration": (
        (
            "environment_binding", "exact_proposal_key", "original_trade_date",
            "pinned_version_ref", "producer_module", "producer_principal_id",
            "producer_principal_kind", "producer_verified_identity_ref",
            "proposal_digest", "proposal_id", "proposal_kind",
            "proposal_source_kind", "proposal_version", "registered_at",
            "registration_id", "target_identity_key",
        ),
        ("registration_digest",),
    ),
    "TrustedIdentityRegistration": (
        (
            "allowed_formal_history_domains", "credential_binding_ref",
            "db_role_name", "environment_scope", "identity_provider_ref",
            "identity_registration_id", "principal_id", "principal_kind",
            "verified_at",
        ),
        ("registration_digest",),
    ),
    # SS7.4.1 true list (slice-3 batch 1): the revocation event and
    # the environment binding carry their own registered digests;
    # slice 1 registered only TrustedIdentityRegistration above.
    "IdentityRevocationEvent": (
        (
            "identity_registration_ref", "reason_ref",
            "revocation_event_id", "revoked_at",
            "revoked_by_principal_id", "revoked_by_principal_kind",
        ),
        ("revocation_digest",),
    ),
    "EnvironmentBinding": (
        (
            "database_identity", "environment_kind", "run_scope",
            "schema_identity",
        ),
        ("binding_digest",),
    ),
    "CommandLedger": (
        (
            "affected_domains", "approval_ref", "approved_effect_snapshot",
            "approved_effect_snapshot_digest", "carried_companion_domains",
            "cmd_applied_at", "command_group_id", "command_id", "command_kind",
            "companion_bindings", "conflict_domains", "effect_object_refs",
            "environment_binding", "establish_key_bindings",
            "execution_idempotency_key", "executor_principal_id",
            "executor_principal_kind", "executor_verified_identity_ref",
            "expected_effect_keys", "expected_effect_specs",
            "group_execution_order", "ledger_write_domains", "payload_digest",
            "payload_ref", "produced_snapshot_domains", "target_domain",
            "target_identity_key",
        ),
        ("command_ledger_digest",),
    ),
    "DomainEventLedger": (
        (
            "cmd_applied_at", "command_group_id", "command_id",
            "domain_event_id", "environment_binding", "event_body", "event_kind",
            "event_mutation_kind", "executor_principal_id",
            "executor_principal_kind", "executor_verified_identity_ref",
            "group_execution_order", "object_key", "snapshot_domain",
        ),
        ("event_digest",),
    ),
    "AppliedCommandReceipt": (
        (
            "after_snapshot_refs", "approval_ref",
            "approved_effect_snapshot_digest", "cmd_applied_at",
            "command_digest", "command_group_id", "command_id",
            "environment_binding", "establish_key_bindings",
            "execution_idempotency_key", "in_tx_readback_checklist_digest",
            "publication_set_ref", "receipt_id",
        ),
        ("receipt_digest",),
    ),
    "PublicationSet": (
        (
            "cmd_applied_at", "command_group_id", "command_ids",
            "companion_bindings", "environment_binding", "ledger_event_refs",
            "produced_snapshot_refs", "publication_set_id",
        ),
        ("publication_digest",),
    ),
    "FailedAttemptAuditRecord": (
        (
            "attempt_id", "attempt_kind", "command_id", "environment_binding",
            "failed_audit_id", "failure_class", "failure_code",
            "failure_detail_ref", "failure_outcome", "observed_at",
            "principal_id", "principal_kind", "principal_verified_identity_ref",
            "production_manifest_ref", "request_ref", "rollback_confirmed",
        ),
        ("audit_digest",),
    ),
    # SS3.4 / SS7.4.1 true list (round-2 item 23): the attempt and its
    # result event carry their own registered digests; round 1 computed
    # ad-hoc digests under non-frozen field names instead.
    "CommandAttempt": (
        (
            "attempt_id", "attempt_started_at", "command_digest",
            "command_group_id", "command_id", "environment_binding",
            "execution_idempotency_key", "executor_principal_id",
            "executor_principal_kind", "executor_verified_identity_ref",
            "group_attempt_id",
        ),
        ("attempt_digest",),
    ),
    "CommandAttemptResultEvent": (
        (
            "attempt_id", "attempt_result_event_id",
            "attempt_termination_kind", "command_group_id", "command_id",
            "execution_idempotency_key", "executor_principal_id",
            "executor_principal_kind", "executor_verified_identity_ref",
            "failure_audit_ref", "finished_at", "group_attempt_id",
            "receipt_ref", "recorded_by_principal_id",
            "recorded_by_principal_kind",
            "recorded_by_verified_identity_ref", "result_status",
        ),
        ("result_digest",),
    ),
    # SS7.4.1 true list (slice-4 segment 3: AC-06 post-commit readback
    # and G08 three-way canonical snapshot digest recomputation).
    "PersistedFormalHistorySnapshot": (
        (
            "authorization_refs", "candidate_channel_status",
            "command_refs", "companion_snapshot_refs",
            "contains_same_day_t_cmd_changes", "coverage_enumeration",
            "coverage_items", "coverage_status", "cutoff_at",
            "diagnostics", "digest_schema_version",
            "environment_binding", "historical_records",
            "is_verified_legal_empty", "isolated_unconfirmed_candidates",
            "ledger_as_of", "origin_kind", "parent_snapshot_refs",
            "read_semantics", "records", "run_manifest_ref",
            "same_day_role_changes", "same_day_role_cmd_change_refs",
            "seed_provenance", "snapshot_as_of_basis",
            "snapshot_domain", "snapshot_version", "trade_date",
        ),
        ("content_digest",),
    ),
    "PostCommitReadbackRecord": (
        (
            "consumer_principal_id", "consumer_principal_kind",
            "consumer_verified_identity_ref", "diagnostics",
            "environment_binding", "production_result_set_ref",
            "publication_set_ref", "readback_id", "readback_kind",
            "readback_status", "receipt_ref",
            "reduction_preview_digest", "snapshot_refs",
            "target_domain", "verified_at", "verified_ledger_as_of",
            "verified_ledger_event_refs",
        ),
        ("record_digest",),
    ),
}


def digest_of(object_type_name: str, fields: Mapping[str, Any]) -> str:
    """Digest a registered slice-1 object by its SS7.4.1 key set."""
    try:
        included, _excluded = DIGEST_KEY_SETS[object_type_name]
    except KeyError:
        raise CmdContractError(f"no digest key set registered for {object_type_name}")
    return object_digest(object_type_name, fields, included)


# ---------------------------------------------------------------------------
# Closed sets (design SS1.4.2 / SS3.1 / SS5.4 / SS10.x).  All CMD closed-set
# string fields encode with the S tag (SS7.4.1); these are plain str
# constants validated at the boundaries, not E-tag Enums.
# ---------------------------------------------------------------------------


def _closed(value: Any, allowed: frozenset, field_name: str) -> str:
    if type(value) is not str or value not in allowed:
        raise CmdContractError(f"{field_name}={value!r} outside closed set {sorted(allowed)}")
    return value


COMMAND_KINDS = frozenset({
    "ESTABLISH_MAINLINE", "RESTART_MAINLINE", "CHANGE_SCOPE",
    "APPOINT_ROLE", "REPLACE_ROLE", "REVOKE_ROLE", "NORMAL_END_ROLE",
    "CONFIRM_FADE", "EXIT_LIVE", "ADMIT_POOL_QUALIFICATION",
    "EXIT_POOL_QUALIFICATION", "ANNOTATE_MAINLINE",
    "CORRECT_FORMAL_HISTORY", "REVOKE_MAINLINE", "DELIST_MAINLINE",
})

# SS5.4 permanently blocked commands (V01b / UB-09): never enter
# CommandLedger, never produce snapshots.
PERMANENTLY_BLOCKED_KINDS = frozenset({
    "CHANGE_SCOPE", "REVOKE_MAINLINE", "DELIST_MAINLINE",
})

# SS3.5 / SS4.4.1 proposal_source_kind closed set: exactly the four
# frozen values (round-2 item 1).  Round 1 carried DERIVATION, which is
# not a frozen source kind at all; OP_OPINION and ANALYST_R2_PROMOTION
# were missing.
PROPOSAL_SOURCE_KINDS = frozenset({
    "SYSTEM", "MANUAL", "OP_OPINION", "ANALYST_R2_PROMOTION",
})

# SS3.5 closed proposal-source mapping (upstream proposal_kind literal ->
# command_kind), copied verbatim from the SS3.5 table and the SS10.7.1
# mechanical mapping list.  MANUAL proposals do not appear here: their
# proposal_kind IS the command-kind literal and must lie in
# MANUAL_PROPOSAL_KINDS (SS3.5 closed licence, exactly six kinds).
PROPOSAL_SOURCE_MAP = {
    "PROPOSE_NEW_MAINLINE": "ESTABLISH_MAINLINE",
    "PROPOSE_HISTORICAL_RESTART": "RESTART_MAINLINE",
    "E3_FADE_R1": "CONFIRM_FADE",
    "FIRST_TIME_LEADER_CANDIDATE": "APPOINT_ROLE",
    "ZHONGJUN_CANDIDATE_PROPOSAL": "APPOINT_ROLE",
    "LEADER_REPLACEMENT_PROPOSAL": "REPLACE_ROLE",
    "ROLE_REVOCATION_REVIEW_PROPOSAL": "REVOKE_ROLE",
    "ADMISSION_PROPOSED": "ADMIT_POOL_QUALIFICATION",
    "EXIT_RECOMMENDED_MA10_BREAK": "EXIT_POOL_QUALIFICATION",
    "EXIT_RECOMMENDED_FORMAL_FADE": "EXIT_POOL_QUALIFICATION",
    "EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE": "EXIT_POOL_QUALIFICATION",
}

# Proposal kinds whose command path is permanently blocked even though the
# SS3.5 mapping exists (UB-04 zhongjun cardinality undecided).
SOURCE_BLOCKED_PROPOSAL_KINDS = frozenset({"ZHONGJUN_CANDIDATE_PROPOSAL"})

# SS3.5: POSITION_CHALLENGER_CANDIDATE is research evidence only and must
# never be registered as a command proposal (submission is BLOCKED).
NEVER_PROPOSAL_KINDS = frozenset({"POSITION_CHALLENGER_CANDIDATE"})

# SS3.5.1 manual proposal allowed command kinds (exactly six, verbatim).
MANUAL_PROPOSAL_KINDS = frozenset({
    "REVOKE_MAINLINE", "DELIST_MAINLINE", "EXIT_LIVE",
    "ANNOTATE_MAINLINE", "NORMAL_END_ROLE", "CORRECT_FORMAL_HISTORY",
})

# SS4.3 principal kinds (exactly seventeen values, verbatim).
PRINCIPAL_KINDS = frozenset({
    "AI_OP", "SYSTEM_PROPOSAL_PRODUCER", "MANUAL_PROPOSER",
    "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
    "CMD_EXECUTOR", "CMD_IDENTITY_REGISTRAR", "CMD_AUDIT_READER",
    "CMD_VERSION_READER", "CMD_FAILURE_AUDITOR", "CMD_STOP_CONTROLLER",
    "CMD_RUN_AUTHORIZER", "CMD_INITIALIZATION_AUTHORIZER",
    "M12_CONSUMER_READER", "RW_OBSERVATION_PRODUCER",
    "TEMP_ASSET_ASSEMBLER",
})

REVIEW_DECISIONS = frozenset({"CONFIRMED", "REJECTED"})
APPROVAL_DECISIONS = frozenset({"APPROVED", "NOT_APPROVED"})

# SS10.3 / M10 FormalRoleType: the role_type component of the four role
# commands closes at exactly these two values.  FORMAL_ZHONGJUN is in
# the set but every zhongjun role command is UNKNOWN / BLOCKED until
# UB-04 is decided (round-2 item 3): the closed-set check and the
# zhongjun block both live at the mechanical subject-key entry.
ROLE_TYPES = frozenset({"FORMAL_LEADER", "FORMAL_ZHONGJUN"})

# SS3.3 approval_purpose_kind closed set (verbatim).
APPROVAL_PURPOSE_KINDS = frozenset({
    "NORMAL_COMMAND_EXECUTION", "CORRECTION_REGISTRATION_ERROR",
    "EXPLICIT_NEW_BUSINESS_RULING_RESERVED",
})

# SS3.3 / SS3.7 review_mode closed set (declared only on the approval
# record, never pre-marked on the draft).
REVIEW_MODES = frozenset({"ANALYST_REVIEWED", "OWNER_DIRECT_RULING"})

# SS3.3.1 OwnerDecisionEvent.decision_kind closed set (verbatim).  Owner
# approval / rejection live on OwnerApprovalRecord only and never appear
# here.
DECISION_KINDS = frozenset({
    "WITHDRAW_BEFORE_EXECUTION", "CONFIRM_R2_FADE_CANDIDATE",
})

# SS10.7 derived queue states: exactly the eleven frozen values.
# Round-2 ruling (issue #15 comment 7835315400): the frozen text's 11/13
# sets (incl. R2_CANDIDATE_CONFIRMED_AWAITING_R1) govern; the round-1
# pre-review's 10/12 count was the PM side's error.  Completing the set
# does NOT unlock the R2 path: the R2 entry stays fail-closed in this
# slice (definition completed, entry not opened).
QUEUE_DERIVED_STATES = frozenset({
    "PENDING_REVIEW", "REVIEW_CONFIRMED", "ANALYST_REJECTED",
    "OWNER_APPROVED", "OWNER_NOT_APPROVED", "WITHDRAWN", "APPLIED",
    "COMMAND_BLOCKED", "HELD_FOR_REVIEW", "NOT_SELECTED",
    "R2_CANDIDATE_CONFIRMED_AWAITING_R1",
})

# SS10.7.1 HELD primary diagnostics, priority order fixed by the design:
# ROOT_CONFLICT > APPROVED_OR_APPLIED_COEXISTENCE >
# REJECTED_REAPPEARANCE > VERSION_COEXISTENCE.
HELD_DIAGNOSTIC_PRIORITY = (
    "ROOT_CONFLICT",
    "APPROVED_OR_APPLIED_COEXISTENCE",
    "REJECTED_REAPPEARANCE",
    "VERSION_COEXISTENCE",
)
HELD_DIAGNOSTICS = frozenset(HELD_DIAGNOSTIC_PRIORITY)

# SS10.6 QueueVersionEvent.event_kind closed set: exactly the thirteen
# frozen values (incl. OWNER_CONFIRMED_R2_FADE_CANDIDATE; see the ruling
# note on QUEUE_DERIVED_STATES above).
QUEUE_EVENT_KINDS = frozenset({
    "ENQUEUED_PENDING", "ENQUEUED_HELD", "HELD_RELEASED_TO_PRIOR_STATE",
    "MARKED_NOT_SELECTED", "ANALYST_CONFIRMED", "ANALYST_REJECTED",
    "OWNER_APPROVED", "OWNER_APPROVED_DIRECT", "OWNER_NOT_APPROVED",
    "WITHDRAWN", "COMMAND_APPLIED", "COMMAND_BLOCKED_TERMINAL",
    "OWNER_CONFIRMED_R2_FADE_CANDIDATE",
})

# Queue event kinds after which a queue version is terminal (SS10.7).
# OWNER_CONFIRMED_R2_FADE_CANDIDATE is terminal for its generation per
# SS10.7.1: the derived state awaits the separate R1 promotion path.
TERMINAL_QUEUE_EVENTS = frozenset({
    "ANALYST_REJECTED", "OWNER_NOT_APPROVED", "WITHDRAWN",
    "COMMAND_APPLIED", "COMMAND_BLOCKED_TERMINAL", "MARKED_NOT_SELECTED",
    "OWNER_CONFIRMED_R2_FADE_CANDIDATE",
})

# SS3.4 CommandAttemptResultEvent.result_status closed set (verbatim);
# with no result event the attempt derives APPLYING.
ATTEMPT_RESULT_STATUSES = frozenset({
    "SUCCEEDED", "BLOCKED", "FAILED", "COMMIT_UNKNOWN",
})
ATTEMPT_DERIVED_STATES = ATTEMPT_RESULT_STATUSES | {"APPLYING"}
ATTEMPT_TERMINAL_STATUSES = frozenset({"SUCCEEDED", "BLOCKED", "FAILED"})

# SS3.4 attempt_termination_kind closed set (verbatim; None only for
# COMMIT_UNKNOWN).
ATTEMPT_TERMINATION_KINDS = frozenset({
    "NORMAL_COMPLETION", "DETERMINISTIC_REJECTION", "TECHNICAL_FAILURE",
    "WITHDRAWN_BEFORE_COMMIT", "CONSISTENCY_VIOLATION",
})

# SS8.2 FailedAttemptAuditRecord sets (verbatim): failure_class is exactly
# two values; attempt_kind exactly three.
FAILURE_CLASSES = frozenset({"ADMISSION_REJECTION", "EXECUTION_FAILURE"})
AUDIT_ATTEMPT_KINDS = frozenset({"COMMAND_ATTEMPT", "PRODUCTION_ATTEMPT", "NONE"})
FAILURE_OUTCOMES = frozenset({"BLOCKED", "FAILED"})

# SS3.9 command persistent states (six) plus the SS2.11.2 compensation
# projection value.
COMMAND_PERSISTENT_STATES = frozenset({
    "DRAFT", "OWNER_APPROVED", "NOT_APPROVED", "WITHDRAWN", "APPLIED",
    "BLOCKED",
})

# PM ruling registered on issue #15 (pre-review 7834003580, self-report
# item 2 hard gate): until the slice-2 Root grid (SS10.4 full table) is
# landed, ESTABLISH_MAINLINE / RESTART_MAINLINE must not be approved or
# executed.  The ledger service enforces this constant at both entries.
SLICE2_ROOT_GRID_LANDED = True
ESTABLISH_RESTART_GATE = "BLOCKED_UNTIL_SLICE2_ROOT_GRID"

ENVIRONMENT_KINDS = frozenset({"FORMAL", "ISOLATED"})


def primary_held_diagnostic(diagnostics) -> str | None:
    """Highest-priority HELD diagnostic per SS10.7.1 fixed priority."""
    present = set(diagnostics)
    unknown = present - HELD_DIAGNOSTICS
    if unknown:
        raise CmdContractError(f"unknown HELD diagnostics: {sorted(unknown)}")
    for code in HELD_DIAGNOSTIC_PRIORITY:
        if code in present:
            return code
    return None


# ---------------------------------------------------------------------------
# EnvironmentBinding (design SS9.2.1).  database_identity / schema_identity
# are derived from a real connection (pg_control_system().system_identifier,
# pg_database.oid, pg_namespace.oid); the literal join format
# "<number>:<name-or-oid>" is a slice-1 implementation choice -- the design
# fixes the derivation sources but not the literal string format; flagged in
# the slice-1 delivery report for PM confirmation.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EnvironmentBinding:
    database_identity: str
    schema_identity: str
    environment_kind: str
    run_scope: str | None
    binding_digest: str

    _canonical_keys = ("database_identity", "schema_identity",
                       "environment_kind", "run_scope")

    @staticmethod
    def derive(system_identifier: int, database_oid: int,
               namespace_oid: int, schema_name: str,
               environment_kind: str, run_scope: str | None) -> "EnvironmentBinding":
        # Input validation (issue #15 ruling, self-report item 4a): the
        # "<number>:<name-or-oid>" splice format is accepted as-is; the
        # numeric parts must be real non-negative ints from the live
        # connection, never bools or strings.  Slice 3 reuses this same
        # derivation unchanged.
        for name, value in (("system_identifier", system_identifier),
                            ("database_oid", database_oid),
                            ("namespace_oid", namespace_oid)):
            if type(value) is not int or value < 0:
                raise CmdContractError(
                    f"{name} must be a non-negative int, got {value!r}")
        if type(schema_name) is not str or not schema_name:
            raise CmdContractError("schema_name must be a non-empty str")
        _closed(environment_kind, ENVIRONMENT_KINDS, "environment_kind")
        if environment_kind == "ISOLATED" and not run_scope:
            raise CmdContractError("ISOLATED binding requires run_scope")
        if environment_kind == "FORMAL" and run_scope is not None:
            raise CmdContractError("FORMAL binding requires run_scope=None")
        database_identity = f"{system_identifier}:{database_oid}"
        schema_identity = f"{namespace_oid}:{schema_name}"
        fields = {
            "database_identity": database_identity,
            "schema_identity": schema_identity,
            "environment_kind": environment_kind,
            "run_scope": run_scope,
        }
        digest = object_digest(
            "EnvironmentBinding", fields,
            ("database_identity", "schema_identity", "environment_kind", "run_scope"),
        )
        return EnvironmentBinding(
            database_identity=database_identity,
            schema_identity=schema_identity,
            environment_kind=environment_kind,
            run_scope=run_scope,
            binding_digest=digest,
        )

    def as_fields(self) -> dict:
        return {
            "database_identity": self.database_identity,
            "schema_identity": self.schema_identity,
            "environment_kind": self.environment_kind,
            "run_scope": self.run_scope,
        }


# ---------------------------------------------------------------------------
# ObjectKey skeleton (design SS2.1 / SS3.1.2).  Per-domain key part
# composition is aligned per domain in slice 2; the skeleton carries
# (domain, parts) and encodes as a closed O-tag object.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ObjectKey:
    domain: SnapshotDomain
    parts: tuple

    _canonical_keys = ("domain", "parts")

    def as_fields(self) -> dict:
        return {"domain": self.domain, "parts": tuple(self.parts)}

    def digest(self) -> str:
        return object_digest("ObjectKey", self.as_fields(), ("domain", "parts"))


# ---------------------------------------------------------------------------
# SS10.2 ExactProposalKey and SS10.3 ReviewSubjectKey.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ExactProposalKey:
    producer_module_or_source: str
    proposal_id: str
    pinned_version_ref: str

    # SS7.4.1 canonical encoding (slice-3 batch 2): the key is a
    # closed O-tag object over its three SS10.2 components, mirroring
    # ObjectKey's registered pattern above; without these members
    # digest_of("ProposalRegistration", ...) cannot encode the key
    # at all.
    _canonical_keys = ("producer_module_or_source", "proposal_id",
                       "pinned_version_ref")

    def as_fields(self) -> dict:
        return {
            "producer_module_or_source": self.producer_module_or_source,
            "proposal_id": self.proposal_id,
            "pinned_version_ref": self.pinned_version_ref,
        }

    def __post_init__(self):
        # Round-4 group 9 (PM ruling, issue #15 comment 7837133347):
        # AI_OP joins the producer component closed set.  The frozen
        # Contract permission table row 1 licences the AI operator to
        # submit OP_OPINION registrations to ProposalRegistration, so
        # the opinion registration port exists and its key component
        # is AI_OP; round 3's refusal-by-missing-key cancelled a
        # frozen port and is reversed.  An OP_OPINION registration
        # still resolves to no command kind and has no enqueue path.
        _closed(self.producer_module_or_source,
                frozenset({"M08", "M09", "M10", "M11", "MANUAL_PROPOSER",
                           "AI_OP"}),
                "producer_module_or_source")
        # Round-5 group 9 (issue #15 comment 7838017353): every
        # component is a STRICT non-empty str.  Rounds 1-4 tested
        # truthiness only, so an int proposal_id (truthy) or an int
        # pinned_version_ref passed construction and could collide
        # with a genuine string component at replay.
        for _field in ("producer_module_or_source", "proposal_id",
                       "pinned_version_ref"):
            _value = getattr(self, _field)
            if type(_value) is not str or not _value:
                raise CmdContractError(
                    f"ExactProposalKey {_field} must be a non-empty "
                    f"str, got {_value!r}")
        if self.pinned_version_ref == "latest":
            raise CmdContractError("pinned_version_ref must not be 'latest'")


def review_subject_key(command_kind: str, **parts) -> tuple:
    """SS10.3 per-kind subject key.  Never contains a trade date.

    Only the components named in the SS10.3 table for the kind are read;
    a missing required component is a rejection, not a default.
    """
    _closed(command_kind, COMMAND_KINDS, "command_kind")

    def need(name):
        if name not in parts or parts[name] is None and name not in (
            "previous_tenure_id", "previous_qualification_segment_id",
            "previous_correction_ref",
        ):
            raise CmdContractError(f"ReviewSubjectKey[{command_kind}] missing {name}")
        return parts.get(name)

    def need_role_type():
        role = need("role_type")
        value = role.value if hasattr(role, "value") else role
        if value not in ROLE_TYPES:
            raise CmdContractError(
                f"role_type={value!r} outside closed set "
                f"{sorted(ROLE_TYPES)} (SS10.3)")
        if value == "FORMAL_ZHONGJUN":
            raise CmdContractError(
                "FORMAL_ZHONGJUN role commands are UNKNOWN / BLOCKED "
                "until UB-04 is decided (SS3.5); fail-closed at the "
                "subject-key entry (round-2 item 3)")
        # Round-7 supplement item 5 (issue #15 comment 7840250862):
        # the component is NORMALISED to its string value before it
        # enters the key.  Rounds 1-6 returned the caller's object
        # verbatim, so an enum member encoded under the E tag and
        # the equal string under the S tag, and one logical subject
        # split into two digests / two themes around the HELD gate.
        return value

    if command_kind == "ESTABLISH_MAINLINE":
        roots = tuple(sorted(set(need("canonical_member_root_ids"))))
        return (roots, command_kind)
    if command_kind == "RESTART_MAINLINE":
        return (need("mainline_id"), need("previous_identity_cycle_id"),
                need("previous_exit_event_id"), command_kind)
    if command_kind in ("REVOKE_MAINLINE", "DELIST_MAINLINE",
                        "CONFIRM_FADE", "EXIT_LIVE"):
        return (need("mainline_id"), need("identity_cycle_id"), command_kind)
    if command_kind == "CHANGE_SCOPE":
        return (need("mainline_id"), need("identity_cycle_id"),
                need("expected_parent_scope_version"), command_kind)
    if command_kind == "ANNOTATE_MAINLINE":
        return (need("mainline_id"), need("identity_cycle_id"),
                need("annotation_kind"), command_kind)
    if command_kind == "APPOINT_ROLE":
        return (need("mainline_id"), need("identity_cycle_id"),
                need_role_type(), parts.get("previous_tenure_id"),
                command_kind)
    if command_kind in ("REPLACE_ROLE", "REVOKE_ROLE", "NORMAL_END_ROLE"):
        return (need("mainline_id"), need("identity_cycle_id"),
                need_role_type(), need("target_tenure_id"), command_kind)
    if command_kind == "ADMIT_POOL_QUALIFICATION":
        return (need("qualification_key"),
                parts.get("previous_qualification_segment_id"), command_kind)
    if command_kind == "EXIT_POOL_QUALIFICATION":
        return (need("qualification_key"),
                need("target_qualification_segment_id"), command_kind)
    if command_kind == "CORRECT_FORMAL_HISTORY":
        if "original_effect_target_ref" in parts:
            # Round-7 supplement item 5 (issue #15 comment
            # 7840250862): group elements are NORMALISED to tuples
            # before they enter the key -- a bare string element
            # and the equal one-element tuple used to mint two
            # different keys for one logical group.  A list element
            # is refused here as a contract error (rounds 1-6 let
            # set() raise a bare TypeError on the unhashable list),
            # and the sort key tolerates None components inside a
            # member key (str / None in one position used to raise
            # a bare TypeError from sorted()).
            def _norm_member(element):
                if type(element) is str:
                    return (element,)
                if isinstance(element, tuple):
                    return tuple(element)
                raise CmdContractError(
                    "group_member_subject_keys elements must be "
                    "subject keys (str or key tuple), got "
                    f"{type(element).__name__} (SS10.3, round-7 "
                    "supplement item 5)")
            members = tuple(sorted(
                {_norm_member(e)
                 for e in need("group_member_subject_keys")},
                key=lambda t: tuple(
                    (c is None, "" if c is None else c) for c in t)))
            return (need("original_effect_target_ref"), members,
                    command_kind)
        return (need("target_object_kind"), need("target_object_key"),
                need("original_record_ref"), need("correction_kind"),
                parts.get("previous_correction_ref"), command_kind)
    raise CmdContractError(f"no ReviewSubjectKey shape for {command_kind}")


def subject_key_digest(key: tuple) -> str:
    """SHA-256 over the canonical encoding of a subject key tuple."""
    return sha256_hex(canonical_encode(tuple(key)))


# ---------------------------------------------------------------------------
# SS3.5 proposal-source resolution.  Pure function of the registered
# proposal facts; every unlisted combination is a rejection, never a
# default.  Returns (command_kind, source_blocked_reason_or_None).
# ---------------------------------------------------------------------------


def resolve_proposal_source(*, proposal_kind: str, proposal_source_kind: str,
                            producer_module: str,
                            identity_classification: str | None = None,
                            recommendation_action: str | None = None,
                            qualification_domain: str | None = None
                            ) -> tuple[str, str | None]:
    """Resolve a proposal registration to its unique SS3.5 command kind."""
    _closed(proposal_source_kind, PROPOSAL_SOURCE_KINDS, "proposal_source_kind")
    if proposal_kind in NEVER_PROPOSAL_KINDS:
        raise CmdContractError(
            f"{proposal_kind} is research evidence only and must never be "
            "registered as a command proposal (SS3.5)")
    if proposal_kind == "CHANGE_SCOPE":
        raise CmdContractError(
            "CHANGE_SCOPE has no authorised proposal source (UB-09); "
            "proposal / enqueue / draft paths are all closed (SS3.5)")
    if proposal_source_kind == "MANUAL":
        if producer_module != "MANUAL_PROPOSER":
            raise CmdContractError(
                "MANUAL proposals require producer_module=MANUAL_PROPOSER")
        if proposal_kind not in MANUAL_PROPOSAL_KINDS:
            raise CmdContractError(
                f"MANUAL_PROPOSAL does not allow {proposal_kind}; the "
                f"closed licence is {sorted(MANUAL_PROPOSAL_KINDS)} (SS3.5)")
        return proposal_kind, None
    if proposal_source_kind == "OP_OPINION":
        # SS3.5 / SS4.4.1: an OP_OPINION registration records an AI_OP
        # opinion only.  It never resolves to a command kind (resolved
        # stays None) and the enqueue entry refuses it explicitly
        # (round-2 item 1).
        if producer_module != "AI_OP":
            raise CmdContractError(
                "OP_OPINION proposals require producer_module=AI_OP "
                "(SS3.5)")
        if proposal_kind != "OP_OPINION":
            raise CmdContractError(
                "OP_OPINION source requires proposal_kind=OP_OPINION "
                "(SS3.5)")
        return None, (
            "OP_OPINION registers an opinion only; it never resolves "
            "to a command and has no enqueue path (SS3.5)")
    if proposal_source_kind == "ANALYST_R2_PROMOTION":
        # SS3.5 / UB-16: the R2 promotion registration entry is defined
        # by the frozen set but stays fail-closed in this slice; the
        # definition is completed, the entry is not unlocked (round-2
        # items 1 and 6).
        raise CmdContractError(
            "ANALYST_R2_PROMOTION registration entry is fail-closed in "
            "slice 1 (SS3.5 / UB-16); definition completed, not unlocked")
    # SYSTEM sources: upstream literal mapping with per-module binding.
    if proposal_kind not in PROPOSAL_SOURCE_MAP:
        raise CmdContractError(
            f"no SS3.5 SYSTEM source mapping for proposal_kind="
            f"{proposal_kind!r}")
    command_kind = PROPOSAL_SOURCE_MAP[proposal_kind]
    if command_kind in ("ESTABLISH_MAINLINE", "RESTART_MAINLINE"):
        if producer_module != "M08":
            raise CmdContractError(
                f"{proposal_kind} requires producer_module=M08 (SS3.5)")
        if proposal_kind == "PROPOSE_NEW_MAINLINE":
            if identity_classification != "FIRST_TIME" or \
                    recommendation_action != "PROPOSE_NEW_MAINLINE":
                raise CmdContractError(
                    "ESTABLISH_MAINLINE requires M08 ReviewQueueProposal "
                    "identity_classification=FIRST_TIME and "
                    "recommendation_action=PROPOSE_NEW_MAINLINE (SS3.5)")
        else:
            if identity_classification != "HISTORICAL_RESTART" or \
                    recommendation_action != "PROPOSE_HISTORICAL_RESTART":
                raise CmdContractError(
                    "RESTART_MAINLINE requires M08 ReviewQueueProposal "
                    "identity_classification=HISTORICAL_RESTART and "
                    "recommendation_action=PROPOSE_HISTORICAL_RESTART "
                    "(SS3.5)")
    elif command_kind == "CONFIRM_FADE":
        if producer_module != "M09":
            raise CmdContractError(
                "CONFIRM_FADE is M09 R1 only (FadeR1StructuralResult); "
                "R2 material reaching CONFIRM_FADE directly is BLOCKED "
                "(SS3.5 / UB-16)")
    elif command_kind in ("APPOINT_ROLE", "REPLACE_ROLE", "REVOKE_ROLE"):
        if producer_module != "M10":
            raise CmdContractError(
                f"{proposal_kind} requires producer_module=M10 (SS3.5)")
    elif command_kind == "ADMIT_POOL_QUALIFICATION":
        if producer_module != "M11":
            raise CmdContractError(
                "ADMIT_POOL_QUALIFICATION requires producer_module=M11 "
                "(SS3.5)")
        if qualification_domain == "INDEPENDENT_TWO_BOARD":
            raise CmdContractError(
                "INDEPENDENT_TWO_BOARD admission entry stays BLOCKED "
                "until the UB-15 appendix design is approved (SS3.5)")
        if qualification_domain != "MAINLINE":
            raise CmdContractError(
                "ADMIT_POOL_QUALIFICATION requires qualification_domain="
                "MAINLINE in slice 1 (SS3.5)")
    elif command_kind == "EXIT_POOL_QUALIFICATION":
        if producer_module != "M11":
            raise CmdContractError(
                "EXIT_POOL_QUALIFICATION requires producer_module=M11 "
                "(SS3.5)")
        if qualification_domain == "INDEPENDENT_TWO_BOARD":
            # Round-2 item 2: the UB-15 block is symmetric -- the exit
            # side is blocked exactly like the admission side (the
            # SS3.5 EXIT_POOL_QUALIFICATION row marks the independent
            # two-board qualification NOT_COVERED while the UB-15
            # entry is closed).
            raise CmdContractError(
                "INDEPENDENT_TWO_BOARD exit entry stays BLOCKED until "
                "the UB-15 appendix design is approved (SS3.5)")
        if qualification_domain != "MAINLINE":
            # Round-3 item 2: the exit side carries the same dual
            # check as admission -- round 2 blocked only the self-
            # reported INDEPENDENT_TWO_BOARD value, so a None or
            # garbage qualification_domain walked the exit path
            # through enqueue to execution.  Any value other than
            # MAINLINE is refused, exactly as on the admission side.
            raise CmdContractError(
                "EXIT_POOL_QUALIFICATION requires qualification_domain="
                "MAINLINE in slice 1 (SS3.5)")
    blocked = None
    if proposal_kind in SOURCE_BLOCKED_PROPOSAL_KINDS:
        blocked = "UB-04 zhongjun cardinality undecided; APPOINT_ROLE via " \
                  "ZHONGJUN_CANDIDATE_PROPOSAL stays BLOCKED (SS3.5)"
    return command_kind, blocked


# ---------------------------------------------------------------------------
# SS5.4 three-column derivation (full fifteen-kind table, verbatim from
# the SS5.4 matrix; CORRECT_FORMAL_HISTORY resolves through its
# per-object table).  Domain write *content* is slice 2; the domain sets
# themselves are frozen here and mechanically derivable at draft time.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Section54Shape:
    target_domain: str
    affected_domains: tuple
    ledger_write_domains: tuple
    produced_snapshot_domains: tuple
    carried_companion_domains: tuple


# SS1.4.1 SnapshotDomain closes eight literal values; the frozen M12
# enum in code carries the first six, and FORMAL_ANNOTATION /
# SAME_DAY_ROLE_AS_OF_T are Tony-approved (2026-12-17) CMD engineering
# domains that have no M12 enum member yet.  The SS5.4 / SS5.3 domain
# sets below are therefore expressed as literal strings (the same values
# the ledgers store), and every comparison normalises enum members to
# their .value first.
DOMAIN_ORDER = (
    "REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1",
    "ACTIVE_POOL_T_MINUS_1", "FORMAL_FADE_CMD",
    "OBSERVATION_POOL_T_MINUS_1", "FORMAL_ANNOTATION",
    "SAME_DAY_ROLE_AS_OF_T",
)


def _domain_value(value) -> str:
    return value.value if hasattr(value, "value") else value


class _D:
    REGISTRY_LIVE_IDENTITY = "REGISTRY_LIVE_IDENTITY"
    LIVE_SCOPE = "LIVE_SCOPE"
    PRIOR_ROLE_T_MINUS_1 = "PRIOR_ROLE_T_MINUS_1"
    ACTIVE_POOL_T_MINUS_1 = "ACTIVE_POOL_T_MINUS_1"
    FORMAL_FADE_CMD = "FORMAL_FADE_CMD"
    OBSERVATION_POOL_T_MINUS_1 = "OBSERVATION_POOL_T_MINUS_1"
    FORMAL_ANNOTATION = "FORMAL_ANNOTATION"
    SAME_DAY_ROLE_AS_OF_T = "SAME_DAY_ROLE_AS_OF_T"


_SECTION54_ROWS: dict[str, tuple] = {
    # kind: (target, ledger, produced, carried)
    "ESTABLISH_MAINLINE": (
        _D.REGISTRY_LIVE_IDENTITY,
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE), ()),
    "RESTART_MAINLINE": (
        _D.REGISTRY_LIVE_IDENTITY,
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE), ()),
    "REVOKE_MAINLINE": (_D.REGISTRY_LIVE_IDENTITY, (), (), ()),
    "DELIST_MAINLINE": (_D.REGISTRY_LIVE_IDENTITY, (), (), ()),
    "CHANGE_SCOPE": (_D.LIVE_SCOPE, (), (), ()),
    "CONFIRM_FADE": (
        _D.FORMAL_FADE_CMD, (_D.FORMAL_FADE_CMD,), (_D.FORMAL_FADE_CMD,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    # SS5.4 EXIT_LIVE row (round-2 item 32): round 1 omitted this row,
    # so derive_section54_row("EXIT_LIVE") raised a bare KeyError.  The
    # UB-14 variant (non-fade exit while the parent watermark holds an
    # active pool segment) adds ACTIVE_POOL_T_MINUS_1 to the ledger set
    # only; produced stays as here.
    "EXIT_LIVE": (
        _D.REGISTRY_LIVE_IDENTITY,
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
        ()),
    "ANNOTATE_MAINLINE": (
        _D.FORMAL_ANNOTATION, (_D.FORMAL_ANNOTATION,),
        (_D.FORMAL_ANNOTATION,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "APPOINT_ROLE": (
        _D.SAME_DAY_ROLE_AS_OF_T, (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "REPLACE_ROLE": (
        _D.SAME_DAY_ROLE_AS_OF_T, (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "REVOKE_ROLE": (
        _D.SAME_DAY_ROLE_AS_OF_T, (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "NORMAL_END_ROLE": (
        _D.SAME_DAY_ROLE_AS_OF_T, (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "ADMIT_POOL_QUALIFICATION": (
        _D.ACTIVE_POOL_T_MINUS_1, (_D.ACTIVE_POOL_T_MINUS_1,), (),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "EXIT_POOL_QUALIFICATION": (
        _D.ACTIVE_POOL_T_MINUS_1, (_D.ACTIVE_POOL_T_MINUS_1,), (),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
}

# SS5.4 CORRECT_FORMAL_HISTORY per-object table:
# object_kind -> (target, ledger, produced, carried).  Rows whose ledger
# set depends on the touched-field set (REGISTRY_RECORD / SCOPE_RECORD)
# take the conservative full-coupling row unless the caller states the
# narrow field set explicitly.
_CORRECT_ROWS: dict[str, tuple] = {
    "FADE_CONFIRMATION_EVENT": (
        _D.FORMAL_FADE_CMD, (_D.FORMAL_FADE_CMD,), (_D.FORMAL_FADE_CMD,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "LIVE_EXIT_EVENT": (
        _D.FORMAL_FADE_CMD,
        (_D.FORMAL_FADE_CMD, _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE),
        (_D.FORMAL_FADE_CMD, _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE), ()),
    "MAINLINE_ANNOTATION": (
        _D.FORMAL_ANNOTATION, (_D.FORMAL_ANNOTATION,),
        (_D.FORMAL_ANNOTATION,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "ROLE_TENURE": (
        _D.SAME_DAY_ROLE_AS_OF_T, (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "ROLE_CHANGE_EVENT": (
        _D.SAME_DAY_ROLE_AS_OF_T, (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.SAME_DAY_ROLE_AS_OF_T,),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "POOL_QUALIFICATION_RECORD": (
        _D.ACTIVE_POOL_T_MINUS_1, (_D.ACTIVE_POOL_T_MINUS_1,), (),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
    "POOL_EXIT_EVENT": (
        _D.ACTIVE_POOL_T_MINUS_1, (_D.ACTIVE_POOL_T_MINUS_1,), (),
        (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE)),
}


def _sorted_domains(domains) -> tuple:
    order = {d: i for i, d in enumerate(DOMAIN_ORDER)}
    values = {_domain_value(d) for d in domains}
    unknown = values - set(DOMAIN_ORDER)
    if unknown:
        raise CmdContractError(
            f"domains outside the SS1.4.1 eight-value set: {sorted(unknown)}")
    return tuple(sorted(values, key=lambda d: order[d]))


def derive_section54(command_kind: str, target_domain) -> Section54Shape:
    """Permanently blocked kinds only (the original slice-1 surface)."""
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    if command_kind in PERMANENTLY_BLOCKED_KINDS:
        target, ledger, produced, carried = _SECTION54_ROWS[command_kind]
        if _domain_value(target_domain) != target:
            raise CmdContractError(
                f"SS5.4 fixes target_domain={target} for "
                f"{command_kind}, got {_domain_value(target_domain)}")
        return Section54Shape(target, (target,), ledger, produced, carried)
    raise CmdContractError(
        f"derive_section54 covers permanently blocked kinds only; use "
        f"derive_section54_row for {command_kind}"
    )


def derive_section54_row(command_kind: str, *,
                         exit_live_non_fade_with_active_pool: bool = False,
                         exit_pool_fade_reason: bool = False,
                         correct_object_kind: str | None = None,
                         correct_narrow_fields: bool = False
                         ) -> Section54Shape:
    """Full SS5.4 row for any of the fifteen kinds (mechanical, frozen)."""
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    if command_kind == "CORRECT_FORMAL_HISTORY":
        if correct_object_kind is None:
            raise CmdContractError(
                "CORRECT_FORMAL_HISTORY SS5.4 row requires the corrected "
                "object_kind (SS5.4 per-object table); fail-closed")
        if correct_object_kind == "REGISTRY_RECORD":
            if correct_narrow_fields:
                row = (_D.REGISTRY_LIVE_IDENTITY, (_D.REGISTRY_LIVE_IDENTITY,),
                       (_D.REGISTRY_LIVE_IDENTITY,), (_D.LIVE_SCOPE,))
            else:
                row = (_D.REGISTRY_LIVE_IDENTITY,
                       (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE),
                       (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE), ())
        elif correct_object_kind == "SCOPE_RECORD":
            if correct_narrow_fields:
                row = (_D.LIVE_SCOPE, (_D.LIVE_SCOPE,), (_D.LIVE_SCOPE,),
                       (_D.REGISTRY_LIVE_IDENTITY,))
            else:
                row = (_D.LIVE_SCOPE,
                       (_D.LIVE_SCOPE, _D.REGISTRY_LIVE_IDENTITY),
                       (_D.LIVE_SCOPE, _D.REGISTRY_LIVE_IDENTITY), ())
        elif correct_object_kind == "INTERMEDIATE_STATE_REGISTRATION":
            raise CmdContractError(
                "INTERMEDIATE_STATE_REGISTRATION corrections ride the "
                "group's main correction member and have no standalone "
                "SS5.4 row (SS5.4); fail-closed in slice 1")
        elif correct_object_kind in _CORRECT_ROWS:
            row = _CORRECT_ROWS[correct_object_kind]
        else:
            raise CmdContractError(
                f"no SS5.4 per-object row for {correct_object_kind!r}")
        target, ledger, produced, carried = row
        return Section54Shape(
            target, _sorted_domains(ledger + produced + carried),
            ledger, produced, carried)
    if command_kind not in _SECTION54_ROWS:
        raise CmdContractError(
            f"no SS5.4 row for {command_kind} (round-2 item 32: a "
            "missing row is a contract rejection, never a bare KeyError)")
    target, ledger, produced, carried = _SECTION54_ROWS[command_kind]
    if command_kind == "EXIT_LIVE" and exit_live_non_fade_with_active_pool:
        ledger = (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE,
                  _D.FORMAL_FADE_CMD, _D.ACTIVE_POOL_T_MINUS_1)
    if command_kind == "EXIT_POOL_QUALIFICATION" and exit_pool_fade_reason:
        carried = (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE,
                   _D.FORMAL_FADE_CMD)
    affected = _sorted_domains(ledger + produced + carried)
    if command_kind in PERMANENTLY_BLOCKED_KINDS:
        affected = (target,)
    return Section54Shape(target, affected, ledger, produced, carried)


# SS5.3 cas_guard_domains per kind (SS2.11.1 authority table, verbatim):
# conflict_domains = ledger_write_domains U produced_snapshot_domains U
# cas_guard_domains.  CORRECT_FORMAL_HISTORY guards depend on the
# corrected object's slice and are payload-derived in slice 2; asking
# here without an object kind fails closed.
_CAS_GUARD_ROWS: dict[str, tuple] = {
    "ESTABLISH_MAINLINE": (),
    "RESTART_MAINLINE": (),
    "REVOKE_MAINLINE": (),
    "DELIST_MAINLINE": (),
    "CHANGE_SCOPE": (),
    "CONFIRM_FADE": (_D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE),
    "EXIT_LIVE": (_D.ACTIVE_POOL_T_MINUS_1,),
    "ANNOTATE_MAINLINE": (
        _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
    "APPOINT_ROLE": (
        _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
    "REPLACE_ROLE": (
        _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
    "REVOKE_ROLE": (
        _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
    "NORMAL_END_ROLE": (
        _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
    "ADMIT_POOL_QUALIFICATION": (
        _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
    "EXIT_POOL_QUALIFICATION": (
        _D.REGISTRY_LIVE_IDENTITY, _D.LIVE_SCOPE, _D.FORMAL_FADE_CMD),
}


def derive_cas_guard_domains(command_kind: str) -> tuple:
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    if command_kind == "CORRECT_FORMAL_HISTORY":
        raise CmdContractError(
            "cas_guard_domains(CORRECT_FORMAL_HISTORY) is payload-derived "
            "from the SS2.11.1 slice table (slice 2); fail-closed in "
            "slice 1 (SS5.3)")
    return _CAS_GUARD_ROWS[command_kind]


def derive_conflict_domains(command_kind: str, affected_domains) -> tuple:
    """SS5.3 conflict set, mechanically derived from the draft itself.

    conflict_domains = affected_domains (the draft's frozen SS5.4 union
    of ledger / produced / carried) U cas_guard_domains(kind).  There is
    no caller-supplied guard set anywhere: omitting the derivation input
    (an empty affected set) fails closed.
    """
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    affected = tuple(affected_domains or ())
    if not affected:
        raise CmdContractError(
            "conflict-domain derivation requires the draft's frozen "
            "affected_domains; an empty derivation input fails closed "
            "(SS5.3)")
    guards = derive_cas_guard_domains(command_kind)
    return _sorted_domains(affected + guards)


# ---------------------------------------------------------------------------
# SS3.1.2 ReviewMatrixEntry typed shape (round-2 item 4).  Round 1
# checked probe matrix entries as free 2-tuples; the frozen shape is the
# 4-tuple (domain, consumer, TypedReadbackContext,
# TypedExpectedSemantics) with the SS3.1.2 field tables, discriminant
# pairings and per-domain fixed as-of literals enforced mechanically.
# ---------------------------------------------------------------------------

REVIEW_MATRIX_CONSUMERS = frozenset({"M09", "M10", "M11", "M13", "M14"})
_READBACK_VERSION_KINDS = frozenset({
    "PRODUCED_IN_TRANSACTION", "CARRIED_EXPLICIT_VERSION"})
_READBACK_TRADE_DATE_KINDS = frozenset({
    "APPLIED_LOCAL_DATE", "MANIFEST_TRADE_DATE", "EXPLICIT_DATE"})
_READBACK_CUTOFF_RELATIONS = frozenset({
    "EQ_LEDGER_AS_OF", "GE_LEDGER_AS_OF"})
EXPECTED_READ_STATUSES = frozenset({
    "COMPLETE", "PARTIAL", "UNKNOWN", "BLOCKED"})
EXPECTED_ENUMERATION_STATUSES = frozenset({"VERIFIED", "UNKNOWN"})
_MATRIX_DOMAIN_FILTERS = frozenset({"MAINLINE", "INDEPENDENT_TWO_BOARD"})

# SS1.4.1 / SS1.4.2-B: expected_as_of_basis is a per-domain fixed literal.
SNAPSHOT_AS_OF_BASIS_BY_DOMAIN = {
    "PRIOR_ROLE_T_MINUS_1": "T_MINUS_1_PRIOR_ANCHOR",
    "ACTIVE_POOL_T_MINUS_1": "T_MINUS_1_POOL_BASELINE",
    "OBSERVATION_POOL_T_MINUS_1": "T_MINUS_1_POOL_BASELINE",
    "SAME_DAY_ROLE_AS_OF_T": "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T",
    "REGISTRY_LIVE_IDENTITY": "REGISTRY_LEDGER_AS_OF",
    "LIVE_SCOPE": "LIVE_SCOPE_LEDGER_AS_OF",
    "FORMAL_FADE_CMD": "FORMAL_FADE_LEDGER_AS_OF",
    "FORMAL_ANNOTATION": "FORMAL_ANNOTATION_LEDGER_AS_OF",
}


def validate_review_matrix_entry(entry) -> tuple:
    """Validate one SS3.1.2 ReviewMatrixEntry; return it normalized.

    entry = (domain, consumer, request_context, expected_semantics);
    request_context is the 10-field TypedReadbackContext tuple and
    expected_semantics the 6-field TypedExpectedSemantics tuple, both in
    SS3.1.2 table order.  Any shape, closed-set, pairing or
    fixed-literal violation raises CmdContractError.
    """
    if not isinstance(entry, (tuple, list)) or len(entry) != 4:
        raise CmdContractError(
            "ReviewMatrixEntry must be the SS3.1.2 4-tuple (domain, "
            "consumer, request_context, expected_semantics)")
    domain_raw, consumer, context, semantics = entry
    domain = _domain_value(domain_raw)
    if domain not in SNAPSHOT_AS_OF_BASIS_BY_DOMAIN:
        raise CmdContractError(
            f"ReviewMatrixEntry domain {domain!r} is not a snapshot domain")
    _closed(consumer, REVIEW_MATRIX_CONSUMERS, "ReviewMatrixEntry consumer")
    if not isinstance(context, (tuple, list)) or len(context) != 10:
        raise CmdContractError(
            "TypedReadbackContext must be the SS3.1.2 10-field tuple")
    (ctx_domain, version_kind, carried_version, trade_date_kind,
     explicit_date, as_of_basis, cutoff_relation, mainline_filter,
     root_filter, domain_filter) = context
    if _domain_value(ctx_domain) != domain:
        raise CmdContractError(
            "TypedReadbackContext.snapshot_domain must equal the entry "
            "domain (SS3.1.2)")
    _closed(version_kind, _READBACK_VERSION_KINDS, "expected_version_kind")
    _closed(trade_date_kind, _READBACK_TRADE_DATE_KINDS,
            "expected_trade_date_kind")
    _closed(cutoff_relation, _READBACK_CUTOFF_RELATIONS, "cutoff_relation")
    if version_kind == "PRODUCED_IN_TRANSACTION":
        if carried_version is not None:
            raise CmdContractError(
                "PRODUCED_IN_TRANSACTION forbids carried_snapshot_version "
                "(SS3.1.2)")
        if trade_date_kind not in ("APPLIED_LOCAL_DATE",
                                   "MANIFEST_TRADE_DATE"):
            raise CmdContractError(
                "the command path pairs PRODUCED_IN_TRANSACTION with "
                "APPLIED_LOCAL_DATE / MANIFEST_TRADE_DATE (SS3.1.2)")
        if explicit_date is not None:
            raise CmdContractError(
                "explicit_trade_date must be None unless the trade-date "
                "kind is EXPLICIT_DATE (SS3.1.2)")
    else:  # CARRIED_EXPLICIT_VERSION
        if type(carried_version) is not str or not carried_version \
                or carried_version == "latest":
            raise CmdContractError(
                "CARRIED_EXPLICIT_VERSION requires an explicit "
                "carried_snapshot_version, never 'latest' (SS3.1.2)")
        if trade_date_kind != "EXPLICIT_DATE" \
                or type(explicit_date) is not date:
            raise CmdContractError(
                "CARRIED_EXPLICIT_VERSION pairs with EXPLICIT_DATE and "
                "a concrete explicit_trade_date (SS3.1.2)")
    if as_of_basis != SNAPSHOT_AS_OF_BASIS_BY_DOMAIN[domain]:
        raise CmdContractError(
            f"expected_as_of_basis for {domain} is fixed to "
            f"{SNAPSHOT_AS_OF_BASIS_BY_DOMAIN[domain]!r} (SS1.4.1)")
    for name, value in (("mainline_id_filter", mainline_filter),
                        ("root_id_filter", root_filter)):
        if value is not None and (type(value) is not str or not value):
            raise CmdContractError(
                f"{name} must be None or a non-empty str (SS3.1.2)")
    if domain_filter is not None:
        _closed(domain_filter, _MATRIX_DOMAIN_FILTERS, "domain_filter")
    if not isinstance(semantics, (tuple, list)) or len(semantics) != 6:
        raise CmdContractError(
            "TypedExpectedSemantics must be the SS3.1.2 6-field tuple")
    (read_status, enumeration_status, present_keys, absent_keys,
     unknown_keys, legal_empty) = semantics
    _closed(read_status, EXPECTED_READ_STATUSES, "expected_read_status")
    _closed(enumeration_status, EXPECTED_ENUMERATION_STATUSES,
            "expected_enumeration_status")
    key_sets = []
    for name, keys in (("expected_present_object_keys", present_keys),
                       ("expected_absent_object_keys", absent_keys),
                       ("expected_unknown_object_keys", unknown_keys)):
        if not isinstance(keys, (tuple, list)):
            raise CmdContractError(
                f"{name} must be a tuple of object keys (SS3.1.2)")
        key_sets.append({canonical_encode(k) for k in keys})
    if key_sets[0] & key_sets[1] or key_sets[0] & key_sets[2] \
            or key_sets[1] & key_sets[2]:
        raise CmdContractError(
            "expected present / absent / unknown object key sets must "
            "be pairwise disjoint (SS2.2.3)")
    if legal_empty is not None and type(legal_empty) is not bool:
        raise CmdContractError(
            "expected_is_verified_legal_empty must be bool or None "
            "(SS3.1.2)")
    if read_status != "COMPLETE" and legal_empty is not None:
        raise CmdContractError(
            "expected_is_verified_legal_empty must be None unless "
            "expected_read_status is COMPLETE (SS3.1.2)")
    return (domain, consumer, tuple(context),
            (read_status, enumeration_status, tuple(present_keys),
             tuple(absent_keys), tuple(unknown_keys), legal_empty))


# ---------------------------------------------------------------------------
# SS3.13 execution idempotency key and SS5.3 CAS predicate (pure parts).
# ---------------------------------------------------------------------------


def execution_idempotency_key(approval_id: str,
                              approved_command_item_id: str) -> str:
    """SS3.13 execution idempotency key, exact frozen equation:

    SHA-256(CMD-CANONICAL-ENCODING-v1((approval_id,
    approved_command_item_id))).  One key per approved command item
    (group members each derive their own).  No other material enters.
    """
    if type(approval_id) is not str or not approval_id:
        raise CmdContractError("approval_id must be a non-empty str")
    if type(approved_command_item_id) is not str or \
            not approved_command_item_id:
        raise CmdContractError(
            "approved_command_item_id must be a non-empty str")
    return sha256_hex(canonical_encode(
        (approval_id, approved_command_item_id)))


def environment_lock_key(binding_digest: str) -> int:
    """SS5.5 environment single-lock key, exact frozen equation:

    int64 big-endian of SHA-256(CMD-CANONICAL-ENCODING-v1(
    ("CMD_ENV_LOCK_v1", binding_digest)))[0:8], read as a signed int64
    for pg_advisory_xact_lock.
    """
    require_sha256_hex(binding_digest, "binding_digest")
    digest = hashlib.sha256(canonical_encode(
        ("CMD_ENV_LOCK_v1", binding_digest))).digest()
    return int.from_bytes(digest[:8], "big", signed=True)


def has_newer_conflicting_command(ledger_rows, *, conflict_domains,
                                  parent_ledger_as_of) -> bool:
    """SS5.3 HasNewerConflictingCommand, exact per design SS2.11.1 item 9 /
    SS5.3: exists a CommandLedger row in the same environment whose
    conflict_domains intersect the target's conflict_domains and whose
    cmd_applied_at is strictly after the target's parent_ledger_as_of.

    Rows are mappings with keys conflict_domains / cmd_applied_at.
    IsWatermarkDrift is evaluated by the caller (it needs the live
    watermark, a slice-2 domain reduction); IsCasConflict is the OR of
    the two, and 'CAS_CONFLICT' is the only failure_code it may produce.
    """
    guards = set(conflict_domains)
    for row in ledger_rows:
        if row["cmd_applied_at"] <= parent_ledger_as_of:
            continue
        if guards.intersection(row["conflict_domains"]):
            return True
    return False


# ---------------------------------------------------------------------------
# Slice 2 (issue #15 dispatch 7859533600): four-domain write-set pure
# functions.  Every table below is copied from the frozen design:
# SS2.11.1 SpecDerivation table (design lines 1114-1154), SS10.4 Root
# three-way grid (lines 6205-6253), Contract AC-06 / SS7.10 dual-shape
# post-commit readback (Contract line 389).  No business rule is
# invented here: kinds the design keeps BLOCKED stay BLOCKED, and any
# payload shape outside the frozen rows raises CmdContractError.
# ---------------------------------------------------------------------------

# SS2.11.1 SpecDerivation: command_kind -> tuple of
# (object_kind, domain, lock_derived_keys).  spec_ordinal is the
# position in the tuple.  EXIT_LIVE carries the conditional pool-exit
# items separately (design SS2.11.1: the UB-14 non-fade form adds one
# POOL_EXIT_EVENT per active MAINLINE segment in P_active).
_SPEC_DERIVATION_ROWS: dict[str, tuple] = {
    # SS2.11.1 mapping table: the ordered ExpectedEffectSpec item
    # skeletons per command kind.  EXIT_LIVE is payload-dependent
    # and handled by the derivation itself.
    "ESTABLISH_MAINLINE": (
        ("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY"),
        ("SCOPE_RECORD", "LIVE_SCOPE")),
    "RESTART_MAINLINE": (
        ("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY"),
        ("SCOPE_RECORD", "LIVE_SCOPE")),
    "CONFIRM_FADE": (
        ("FADE_CONFIRMATION_EVENT", "FORMAL_FADE_CMD"),
        ("INTERMEDIATE_STATE_REGISTRATION", "FORMAL_FADE_CMD")),
    "EXIT_LIVE": (
        ("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY"),
        ("SCOPE_RECORD", "LIVE_SCOPE"),
        ("LIVE_EXIT_EVENT", "FORMAL_FADE_CMD")),
    "ANNOTATE_MAINLINE": (
        ("MAINLINE_ANNOTATION", "FORMAL_ANNOTATION"),),
    "APPOINT_ROLE": (
        ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T"),
        ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T")),
    "REPLACE_ROLE": (
        ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T"),
        ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T"),
        ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T")),
    "REVOKE_ROLE": (
        ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T"),
        ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T")),
    "NORMAL_END_ROLE": (
        ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T"),
        ("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T")),
    "ADMIT_POOL_QUALIFICATION": (
        ("POOL_QUALIFICATION_RECORD", "ACTIVE_POOL_T_MINUS_1"),),
    "EXIT_POOL_QUALIFICATION": (
        ("POOL_EXIT_EVENT", "ACTIVE_POOL_T_MINUS_1"),),
    "REVOKE_MAINLINE": (),
    "DELIST_MAINLINE": (),
    "CHANGE_SCOPE": (),
    "CORRECT_FORMAL_HISTORY": (),
}

# permanently blocked kinds and CORRECT_FORMAL_HISTORY (whose executor
# ownership is registered as pending a ruling in the slice-2 receipt)
# are absent on purpose.
SLICE2_EXECUTABLE_KINDS = frozenset(
    kind for kind, rows in _SPEC_DERIVATION_ROWS.items() if rows)

ROLE_COMMAND_KINDS = frozenset({
    "APPOINT_ROLE", "REPLACE_ROLE", "REVOKE_ROLE", "NORMAL_END_ROLE"})
POOL_COMMAND_KINDS = frozenset({
    "ADMIT_POOL_QUALIFICATION", "EXIT_POOL_QUALIFICATION"})
EFFECT_OBJECT_KINDS = frozenset({
    "REGISTRY_RECORD", "SCOPE_RECORD", "ROLE_TENURE",
    "ROLE_CHANGE_EVENT", "FADE_CONFIRMATION_EVENT",
    "INTERMEDIATE_STATE_REGISTRATION", "LIVE_EXIT_EVENT",
    "POOL_QUALIFICATION_RECORD", "POOL_EXIT_EVENT",
    "MAINLINE_ANNOTATION"})

_INTERMEDIATE_LOCK_KEYS = (
    "intermediate_state_id", "related_event_refs", "created_at",
    "origin_command_ref", "origin_correction_command_ref",
    "registration_digest")

# SS2.11.1 LockDerivedKeys name -> the typed_body field it fills.
# The design names the ESTABLISH allocation ``allocated_mainline_id``
# and the REPLACE new segment ``new_role_record_id``; the persisted
# bodies carry those values in ``mainline_id`` / ``role_record_id``.
LOCK_DERIVED_FIELD_ALIASES = {
    "allocated_mainline_id": "mainline_id",
    "new_role_record_id": "role_record_id",
}


def _payload_mapping(typed_payload) -> dict:
    """Normalise a draft typed_payload (tuple of pairs, list of pairs
    or mapping) to a plain dict; any other shape fails closed.

    SS2.1 hard rule: command payloads are strictly forbidden from
    self-filling UnifiedFormalRecordHeader fields (the 14 closed header
    keys or a nested ``record_header`` key).  Any attempt raises
    CmdContractError (write-side BLOCKED).
    """
    if isinstance(typed_payload, Mapping):
        out = dict(typed_payload)
    elif isinstance(typed_payload, (tuple, list)):
        out = {}
        for item in typed_payload:
            if not isinstance(item, (tuple, list)) or len(item) != 2:
                raise CmdContractError(
                    "typed_payload entries must be (key, value) pairs "
                    "(SS3.1)")
            key, value = item
            if type(key) is not str or not key:
                raise CmdContractError(
                    "typed_payload keys must be non-empty strings (SS3.1)")
            if key in out:
                raise CmdContractError(
                    f"typed_payload key {key!r} is duplicated (SS3.1)")
            out[key] = value
    else:
        raise CmdContractError(
            "typed_payload must be a mapping or a tuple of (key, value) "
            "pairs (SS3.1)")
    assert_payload_forbids_record_header(out)
    return out


def _spec_norm(value):
    """Canonical form inside a spec typed_body: mappings become
    sorted key/value tuples, sequences become tuples, datetimes and
    dates their ISO strings -- the same normalisation the persisted
    event bodies pass through before digesting, so a draft-stage
    body and its EFFECTIVE_FORM compare field-for-field."""
    if isinstance(value, dict):
        return tuple(sorted(
            (k, _spec_norm(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple)):
        return tuple(_spec_norm(v) for v in value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _body_digest(body: dict) -> str:
    return sha256_hex(canonical_encode(tuple(sorted(
        (k, _spec_norm(v)) for k, v in body.items()))))


def _ctx_value(ctx: dict, name: str, command_kind: str):
    value = ctx.get(name)
    if value is None:
        raise CmdContractError(
            f"SS2.11.1 derivation for {command_kind} requires "
            f"derivation_context[{name!r}] sourced from registered "
            "records; a missing context value fails closed, never "
            "defaults")
    return value


# SS2.13.1 deterministic affected-consumer-scope map per state kind
# (mirrors engines.cmd_engine.write_set._INTERMEDIATE_SCOPES; the
# spec body and the planner body must agree field-for-field).
_INTERMEDIATE_SCOPES = {
    "FADE_CONFIRMED_NOT_EXITED": (
        "REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1",
        "SAME_DAY_ROLE_AS_OF_T", "ACTIVE_POOL_T_MINUS_1"),
    "LIVE_EXITED_POOL_PENDING": ("ACTIVE_POOL_T_MINUS_1",),
    "SCOPE_CHANGED_ROLE_POOL_PENDING": (
        "LIVE_SCOPE", "PRIOR_ROLE_T_MINUS_1", "SAME_DAY_ROLE_AS_OF_T",
        "ACTIVE_POOL_T_MINUS_1"),
}


def _intermediate_scopes(state_kind, mainline_id, cycle_id):
    return tuple(
        {"domain": domain, "mainline_id": mainline_id,
         "identity_cycle_id": cycle_id}
        for domain in _INTERMEDIATE_SCOPES[state_kind])


def _restart_identity_status(ctx):
    """SS2.5.2: a RESTART registry body keeps the target's existing
    identity_status, sourced from the current registry body in the
    derivation context (never invented at draft time)."""
    body = ctx.get("current_registry_body") or {}
    return body.get("identity_status")


def _derive_items(command_kind: str, payload: dict, *, bed,
                  calendar_prev, ctx: dict) -> list:
    """Build the SS2.11.1 ExpectedEffectSpec items in design shape.

    Returns a list of dicts {object_kind, domain, expected_key,
    expected_object_id, typed_body (dict), lock_derived_keys}.
    ``expected_key`` is the design ObjectKey -- EstablishTargetKey
    for the ESTABLISH pair, the SS2.2.0 component tuple elsewhere --
    and every typed_body is the FULL draft-stage field set of the
    persisted event body, with lock-derived fields at their design
    placeholders (None / ()).  Values that only registered records
    can supply (current cycle, current registry / scope bodies, the
    active tenure, pool segment keys, the draft's own proposal
    binding) come from ``ctx``; a missing one fails closed.
    """
    mid = payload.get("mainline_id")
    items: list[dict] = []

    def add(object_kind, domain, expected_key, expected_object_id,
            body, lock_keys):
        items.append({
            "object_kind": object_kind, "domain": domain,
            "expected_key": expected_key,
            "expected_object_id": expected_object_id,
            "typed_body": body,
            "lock_derived_keys": tuple(lock_keys)})

    def refs(name):
        value = payload.get(name) or ()
        return tuple(value)

    if command_kind == "ESTABLISH_MAINLINE":
        roots = refs("member_root_ids")
        ref = _ctx_value(ctx, "proposal_ref", command_kind)
        version = _ctx_value(ctx, "proposal_version", command_kind)
        add("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY",
            ("ESTABLISH_TARGET", "REGISTRY_LIVE_IDENTITY", roots,
             ref, version), None,
            {"record_kind": "REGISTRY_RECORD", "mainline_id": None,
             "canonical_subject_key":
                 payload.get("canonical_subject_key"),
             "identity_cycle_id": None, "is_live": True,
             "identity_status": None, "current_scope_version": None,
             "valid_from": bed, "valid_to": None},
            ("allocated_mainline_id", "identity_cycle_id",
             "current_scope_version"))
        add("SCOPE_RECORD", "LIVE_SCOPE",
            ("ESTABLISH_TARGET", "LIVE_SCOPE", roots, ref, version),
            None,
            {"record_kind": "SCOPE_RECORD", "mainline_id": None,
             "identity_cycle_id": None, "scope_version": None,
             "member_root_ids": roots,
             "member_stock_ids": refs("member_stock_ids"),
             "scope_members_verified": True, "member_overrides": (),
             "source_asset_ref": payload.get("source_asset_ref"),
             "source_version_ref":
                 payload.get("source_version_ref"),
             "source_digest": payload.get("source_digest"),
             "source_as_of": payload.get("source_as_of"),
             "source_cutoff_at": payload.get("source_cutoff_at"),
             "root_member_mapping_ref":
                 payload.get("root_member_mapping_ref"),
             "valid_from": bed, "valid_to": None},
            ("allocated_mainline_id", "identity_cycle_id",
             "scope_version"))
    elif command_kind == "RESTART_MAINLINE":
        roots = refs("member_root_ids")
        add("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY",
            ("REGISTRY_LIVE_IDENTITY", (mid,)), None,
            {"record_kind": "REGISTRY_RECORD", "mainline_id": mid,
             "canonical_subject_key":
                 payload.get("canonical_subject_key"),
             "identity_cycle_id": None, "is_live": True,
             "identity_status": _restart_identity_status(ctx),
             "current_scope_version": None,
             "valid_from": bed, "valid_to": None},
            ("identity_cycle_id", "current_scope_version"))
        add("SCOPE_RECORD", "LIVE_SCOPE",
            ("LIVE_SCOPE", (mid,)), None,
            {"record_kind": "SCOPE_RECORD", "mainline_id": mid,
             "identity_cycle_id": None, "scope_version": None,
             "member_root_ids": roots,
             "member_stock_ids": refs("member_stock_ids"),
             "scope_members_verified": True, "member_overrides": (),
             "source_asset_ref": payload.get("source_asset_ref"),
             "source_version_ref":
                 payload.get("source_version_ref"),
             "source_digest": payload.get("source_digest"),
             "source_as_of": payload.get("source_as_of"),
             "source_cutoff_at": payload.get("source_cutoff_at"),
             "root_member_mapping_ref":
                 payload.get("root_member_mapping_ref"),
             "valid_from": bed, "valid_to": None},
            ("identity_cycle_id", "scope_version"))
    elif command_kind == "CONFIRM_FADE":
        cycle = _ctx_value(ctx, "identity_cycle_id", command_kind)
        key = ("FORMAL_FADE_CMD", (mid, cycle))
        add("FADE_CONFIRMATION_EVENT", "FORMAL_FADE_CMD", key, None,
            {"record_kind": "FADE_CONFIRMATION_EVENT",
             "fade_event_id": None, "mainline_id": mid,
             "identity_cycle_id": cycle,
             "business_effective_date": bed,
             "candidate_asset_ref": payload.get("candidate_asset_ref"),
             "candidate_version_ref":
                 payload.get("candidate_version_ref"),
             "candidate_digest": payload.get("candidate_digest"),
             "candidate_live_snapshot_version":
                 payload.get("candidate_live_snapshot_version"),
             "candidate_scope_version":
                 payload.get("candidate_scope_version"),
             "evidence_refs": refs("evidence_refs")},
            ("fade_event_id",))
        add("INTERMEDIATE_STATE_REGISTRATION", "FORMAL_FADE_CMD",
            key, None,
            {"record_kind": "INTERMEDIATE_STATE_REGISTRATION",
             "intermediate_state_id": None,
             "state_kind": "FADE_CONFIRMED_NOT_EXITED",
             "mainline_id": mid, "identity_cycle_id": cycle,
             "environment_binding": _ctx_value(
                 ctx, "environment_binding", command_kind),
             "affected_consumer_scopes": _intermediate_scopes(
                 "FADE_CONFIRMED_NOT_EXITED", mid, cycle),
             "lineage_root_command_ref": _ctx_value(
                 ctx, "command_id", command_kind),
             "origin_command_ref": None,
             "origin_correction_command_ref": None,
             "related_event_refs": (),
             "release_condition": "EXIT_LIVE_APPLIED",
             "created_at": None, "registration_digest": None},
            _INTERMEDIATE_LOCK_KEYS)
    elif command_kind == "EXIT_LIVE":
        cycle = _ctx_value(ctx, "identity_cycle_id", command_kind)
        registry_body = dict(_ctx_value(
            ctx, "current_registry_body", command_kind))
        # SS2.5.1 / SS2.6.1 exit value rules (fix round 5 item
        # 1.2, derivation side of the two-place change): the
        # exited Registry body keeps valid_from, gains valid_to
        # = the exit business date and current_scope_version
        # None; the companion Scope body gains the same valid_to.
        registry_body["is_live"] = False
        registry_body["valid_to"] = bed
        registry_body["current_scope_version"] = None
        scope_body = dict(_ctx_value(
            ctx, "current_scope_body", command_kind))
        scope_body["valid_to"] = bed
        add("REGISTRY_RECORD", "REGISTRY_LIVE_IDENTITY",
            ("REGISTRY_LIVE_IDENTITY", (mid,)), mid, registry_body, ())
        add("SCOPE_RECORD", "LIVE_SCOPE",
            ("LIVE_SCOPE", (mid,)), scope_body.get("scope_version"),
            scope_body, ())
        basis = payload.get("exit_basis_kind")
        add("LIVE_EXIT_EVENT", "FORMAL_FADE_CMD",
            ("FORMAL_FADE_CMD", (mid, cycle)), None,
            {"record_kind": "LIVE_EXIT_EVENT",
             "live_exit_event_id": None, "mainline_id": mid,
             "identity_cycle_id": cycle,
             "business_effective_date": bed,
             "exit_basis_kind": basis,
             "related_fade_event_ref":
                 payload.get("related_fade_event_ref"),
             "evidence_refs": refs("evidence_refs")},
            ("live_exit_event_id",))
        # Fix round 9 (C leg; choice stated: CmdContractError
        # at the derivation entrance, never a silent skip or
        # filter): the typed active_pool_segment_ids is read
        # ONCE here under a container + element guard, before
        # either basis leg consumes it -- a non-list container
        # (an int is not iterable, a bare string would unpack
        # into characters, a mapping would iterate its keys)
        # and a non-string element (unhashable at the
        # segment_keys.get fetch below, garbage driving the
        # fade leg's intermediate registration) both fail
        # closed.  The round-8 shape tuple()-converted the
        # raw value, so all of those escaped or mis-derived.
        _raw_segment_ids = payload.get("active_pool_segment_ids")
        if _raw_segment_ids is None:
            segment_ids = ()
        elif isinstance(_raw_segment_ids, (list, tuple)) and \
                all(type(s) is str for s in _raw_segment_ids):
            segment_ids = tuple(_raw_segment_ids)
        else:
            raise CmdContractError(
                "SS2.11.1 derivation for EXIT_LIVE: "
                "active_pool_segment_ids must be a list of "
                "segment id strings; fail-closed")
        if basis == "CONFIRMED_FORMAL_FADE" and segment_ids:
            add("INTERMEDIATE_STATE_REGISTRATION",
                "REGISTRY_LIVE_IDENTITY",
                ("REGISTRY_LIVE_IDENTITY", (mid, cycle)), None,
                {"record_kind": "INTERMEDIATE_STATE_REGISTRATION",
                 "intermediate_state_id": None,
                 "state_kind": "LIVE_EXITED_POOL_PENDING",
                 "mainline_id": mid, "identity_cycle_id": cycle,
                 "environment_binding": _ctx_value(
                     ctx, "environment_binding", command_kind),
                 "affected_consumer_scopes": _intermediate_scopes(
                     "LIVE_EXITED_POOL_PENDING", mid, cycle),
                 "lineage_root_command_ref": _ctx_value(
                     ctx, "command_id", command_kind),
                 "origin_command_ref": None,
                 "origin_correction_command_ref": None,
                 "related_event_refs": (),
                 "release_condition": "POOL_QUALIFICATIONS_RESOLVED",
                 "created_at": None, "registration_digest": None},
                _INTERMEDIATE_LOCK_KEYS)
        elif basis == "OWNER_APPROVED_NON_FADE":
            segment_keys = _ctx_value(
                ctx, "pool_segment_keys", command_kind)
            if not isinstance(segment_keys, Mapping):
                raise CmdContractError(
                    "SS2.11.1 derivation for EXIT_LIVE: "
                    "derivation_context['pool_segment_keys'] "
                    "must be a mapping of segment id to "
                    "qualification key; fail-closed")
            for segment_id in segment_ids:
                seg_key = segment_keys.get(segment_id)
                if seg_key is None:
                    raise CmdContractError(
                        f"SS2.11.1 derivation for EXIT_LIVE: pool "
                        f"segment {segment_id} has no registered "
                        "qualification key in derivation_context; "
                        "fail-closed")
                seg_key = tuple(seg_key)
                add("POOL_EXIT_EVENT", "ACTIVE_POOL_T_MINUS_1",
                    ("ACTIVE_POOL_T_MINUS_1", seg_key), None,
                    {"record_kind": "POOL_EXIT_EVENT",
                     "pool_exit_event_id": None,
                     "qualification_segment_id": segment_id,
                     "qualification_key": {
                         "stock_id": seg_key[0],
                         "domain_type": seg_key[1],
                         "domain_id": seg_key[2],
                         "path_id": seg_key[3]},
                     "exit_trade_date": bed,
                     "exit_reason":
                         "EXIT_MAINLINE_NON_FADE_LIVE_EXIT",
                     "related_fade_event_ref": None,
                     "related_live_exit_event_ref": None,
                     "correction_ref": None},
                    ("pool_exit_event_id",
                     "related_live_exit_event_ref"))
    elif command_kind == "ANNOTATE_MAINLINE":
        cycle = _ctx_value(ctx, "identity_cycle_id", command_kind)
        add("MAINLINE_ANNOTATION", "FORMAL_ANNOTATION",
            ("FORMAL_ANNOTATION", (mid, cycle)), None,
            {"record_kind": "MAINLINE_ANNOTATION",
             "annotation_id": None, "mainline_id": mid,
             "identity_cycle_id": cycle,
             "annotation_kind": payload.get("annotation_kind"),
             "business_effective_date": bed,
             "evidence_refs": refs("evidence_refs"),
             "proposal_ref": payload.get("proposal_ref"),
             "proposal_digest": payload.get("proposal_digest")},
            ("annotation_id",))
    elif command_kind in ("APPOINT_ROLE", "REPLACE_ROLE",
                          "REVOKE_ROLE", "NORMAL_END_ROLE"):
        cycle = _ctx_value(ctx, "identity_cycle_id", command_kind)
        role_type = payload.get("role_type")
        key = ("SAME_DAY_ROLE_AS_OF_T", (mid, cycle, role_type))

        def tenure_body(record_id, stock_id, valid_from, valid_to,
                        *, revoked_date=None, revoked_at=None,
                        ended_date=None, ended_at=None):
            return {
                "record_kind": "ROLE_TENURE",
                "role_record_id": record_id, "mainline_id": mid,
                "identity_cycle_id": cycle, "role_type": role_type,
                "stock_id": stock_id, "valid_from": valid_from,
                "valid_to": valid_to, "effective_from": valid_from,
                "revoked_or_replaced_trade_date": revoked_date,
                "revoked_cmd_applied_at": revoked_at,
                "ended_trade_date": ended_date,
                "ended_cmd_applied_at": ended_at}

        def change_body(change_kind, old_stock, new_stock, old_id,
                        new_id, valid_from, valid_to, *,
                        lock_keys, revoked_date=None, revoked_at=None,
                        ended_date=None, ended_at=None):
            return ({
                "record_kind": "ROLE_CHANGE_EVENT",
                "role_change_event_id": None,
                "change_kind": change_kind, "mainline_id": mid,
                "identity_cycle_id": cycle, "role_type": role_type,
                "old_stock_id": old_stock,
                "new_stock_id": new_stock,
                "old_role_record_id": old_id,
                "new_role_record_id": new_id,
                "business_effective_date": bed,
                "valid_from": valid_from, "valid_to": valid_to,
                "revoked_or_replaced_trade_date": revoked_date,
                "revoked_cmd_applied_at": revoked_at,
                "ended_trade_date": ended_date,
                "ended_cmd_applied_at": ended_at,
                "evidence_refs": refs("evidence_refs")}, lock_keys)

        if command_kind == "APPOINT_ROLE":
            add("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", key, None,
                tenure_body(None, payload.get("new_stock_id"), bed,
                            None),
                ("role_record_id",))
            body, lock = change_body(
                "APPOINT", None, payload.get("new_stock_id"), None,
                None, bed, None,
                lock_keys=("role_change_event_id",
                           "new_role_record_id"))
            add("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T", key,
                None, body, lock)
        elif command_kind == "REPLACE_ROLE":
            active = _ctx_value(ctx, "active_tenure_body",
                                command_kind)
            if calendar_prev is None:
                raise CmdContractError(
                    "SS2.11.1 derivation for REPLACE_ROLE requires "
                    "the pinned calendar prev_trading_day; missing "
                    "it fails closed")
            old_body = dict(active)
            old_body["valid_to"] = calendar_prev
            old_body["revoked_or_replaced_trade_date"] = bed
            old_body["revoked_cmd_applied_at"] = None
            add("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", key,
                active.get("role_record_id"), old_body,
                ("revoked_cmd_applied_at",))
            add("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", key, None,
                tenure_body(None, payload.get("new_stock_id"), bed,
                            None),
                ("new_role_record_id",))
            body, lock = change_body(
                "REPLACE", active.get("stock_id"),
                payload.get("new_stock_id"),
                active.get("role_record_id"), None, bed,
                calendar_prev,
                lock_keys=("role_change_event_id",
                           "new_role_record_id",
                           "revoked_cmd_applied_at"),
                revoked_date=bed)
            add("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T", key,
                None, body, lock)
        else:
            active = _ctx_value(ctx, "active_tenure_body",
                                command_kind)
            ended_body = dict(active)
            ended_body["valid_to"] = bed
            if command_kind == "REVOKE_ROLE":
                ended_body["revoked_or_replaced_trade_date"] = bed
                ended_body["revoked_cmd_applied_at"] = None
                tenure_lock = ("revoked_cmd_applied_at",)
                body, lock = change_body(
                    "REVOKE", active.get("stock_id"), None,
                    active.get("role_record_id"), None, None, bed,
                    lock_keys=("role_change_event_id",
                               "revoked_cmd_applied_at"),
                    revoked_date=bed)
            else:
                ended_body["ended_trade_date"] = bed
                ended_body["ended_cmd_applied_at"] = None
                tenure_lock = ("ended_cmd_applied_at",)
                body, lock = change_body(
                    "NORMAL_END", active.get("stock_id"), None,
                    active.get("role_record_id"), None, None, bed,
                    lock_keys=("role_change_event_id",
                               "ended_cmd_applied_at"),
                    ended_date=bed)
            add("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", key,
                active.get("role_record_id"), ended_body, tenure_lock)
            add("ROLE_CHANGE_EVENT", "SAME_DAY_ROLE_AS_OF_T", key,
                None, body, lock)
    elif command_kind == "ADMIT_POOL_QUALIFICATION":
        seg_key = (payload.get("stock_id"),
                   payload.get("domain_type"),
                   payload.get("domain_id"), payload.get("path_id"))
        add("POOL_QUALIFICATION_RECORD", "ACTIVE_POOL_T_MINUS_1",
            ("ACTIVE_POOL_T_MINUS_1", seg_key), None,
            {"record_kind": "POOL_QUALIFICATION_RECORD",
             "qualification_segment_id": None,
             "previous_qualification_segment_id":
                 ctx.get("previous_qualification_segment_id"),
             "qualification_key": {
                 "stock_id": seg_key[0], "domain_type": seg_key[1],
                 "domain_id": seg_key[2], "path_id": seg_key[3]},
             "entry_trade_date": bed, "admitted_trade_date": bed,
             "origin_attribution": payload.get("origin_attribution"),
             "related_observation_ref": None,
             "scope_version_ref": payload.get("scope_version_ref"),
             "identity_cycle_id": payload.get("identity_cycle_id"),
             "registry_identity_ref":
                 payload.get("registry_identity_ref"),
             "is_effective": True},
            ("qualification_segment_id",))
    elif command_kind == "EXIT_POOL_QUALIFICATION":
        seg_key = (payload.get("stock_id"),
                   payload.get("domain_type"),
                   payload.get("domain_id"), payload.get("path_id"))
        add("POOL_EXIT_EVENT", "ACTIVE_POOL_T_MINUS_1",
            ("ACTIVE_POOL_T_MINUS_1", seg_key),
            None,
            {"record_kind": "POOL_EXIT_EVENT",
             "pool_exit_event_id": None,
             "qualification_segment_id":
                 payload.get("target_qualification_segment_id"),
             "qualification_key": {
                 "stock_id": seg_key[0], "domain_type": seg_key[1],
                 "domain_id": seg_key[2], "path_id": seg_key[3]},
             "exit_trade_date": bed,
             "exit_reason": payload.get("exit_reason"),
             "related_fade_event_ref":
                 payload.get("related_fade_event_ref"),
             "related_live_exit_event_ref": None,
             "correction_ref": None},
            ("pool_exit_event_id",))
    elif command_kind in _SPEC_DERIVATION_ROWS:
        pass  # permanently blocked kinds derive the empty set
    else:
        raise CmdContractError(
            f"no SS2.11.1 SpecDerivation for {command_kind}")
    return items


def _assign_spec_ordinals(items: list) -> list:
    """SS2.11.1 spec_ordinal: 0-based WITHIN each (object_kind,
    domain, expected_key) group -- never a global derivation index.
    The REPLACE_ROLE tenure pair is fixed by the design (the old
    segment, expected_object_id set, is 0; the new segment is 1);
    any other same-key group is ordered by body_digest ascending."""
    groups: dict = {}
    for item in items:
        group_key = (item["object_kind"], item["domain"],
                     canonical_encode(_spec_norm(
                         item["expected_key"])))
        groups.setdefault(group_key, []).append(item)
    for group in groups.values():
        if len(group) == 1:
            group[0]["spec_ordinal"] = 0
            continue
        if all(i["object_kind"] == "ROLE_TENURE" for i in group) \
                and sum(1 for i in group
                        if i["expected_object_id"] is not None) == 1:
            for item in group:
                item["spec_ordinal"] = \
                    0 if item["expected_object_id"] is not None else 1
            continue
        ordered = sorted(
            group, key=lambda i: _body_digest(i["typed_body"]))
        for ordinal, item in enumerate(ordered):
            item["spec_ordinal"] = ordinal
    return items


def derive_spec_derivation(command_kind: str, typed_payload=(), *,
                           business_effective_date=None,
                           calendar_prev=None,
                           derivation_context=None) -> tuple:
    """SS2.11.1 SpecDerivation in dict form (design-shaped keys and
    full draft-stage typed bodies; see derive_expected_effect_specs
    for the binding tuple form)."""
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    payload = _payload_mapping(typed_payload)
    bed = business_effective_date
    if hasattr(bed, "isoformat"):
        bed = bed.isoformat()
    if bed is None:
        bed = payload.get("business_effective_date")
    items = _assign_spec_ordinals(_derive_items(
        command_kind, payload, bed=bed, calendar_prev=calendar_prev,
        ctx=dict(derivation_context or {})))
    out = []
    for item in items:
        entry = {
            "object_kind": item["object_kind"],
            "domain": item["domain"],
            "spec_ordinal": item["spec_ordinal"],
            "expected_key": item["expected_key"],
            "expected_object_id": item["expected_object_id"],
            "typed_body": item["typed_body"],
            "body_digest": _body_digest(item["typed_body"]),
            "lock_derived_keys": item["lock_derived_keys"],
        }
        if item["object_kind"] == "POOL_EXIT_EVENT":
            entry["segment_id"] = \
                item["typed_body"].get("qualification_segment_id")
        out.append(entry)
    out.sort(key=lambda e: (
        _SPEC_KIND_ORDER.get(e["object_kind"], 99),
        e["spec_ordinal"]))
    return tuple(out)


_SPEC_KIND_ORDER = {
    "REGISTRY_RECORD": 0, "SCOPE_RECORD": 1, "LIVE_EXIT_EVENT": 2,
    "FADE_CONFIRMATION_EVENT": 2, "MAINLINE_ANNOTATION": 2,
    "ROLE_TENURE": 2, "POOL_QUALIFICATION_RECORD": 2,
    "POOL_EXIT_EVENT": 3, "ROLE_CHANGE_EVENT": 4,
    "INTERMEDIATE_STATE_REGISTRATION": 5,
}


def spec_object_kinds(command_kind: str, typed_payload=(), *,
                      derivation_context=None) -> tuple:
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    payload = _payload_mapping(typed_payload)
    if not payload:
        return tuple(kind for kind, _ in
                     _SPEC_DERIVATION_ROWS[command_kind])
    specs = derive_spec_derivation(
        command_kind, payload, derivation_context=derivation_context)
    return tuple(s["object_kind"] for s in specs)


def normalize_effect_specs(specs) -> tuple:
    """Validate and canonicalise a carried ExpectedEffectSpec set.

    Each spec must be the full SS2.11.1 8-tuple ``(object_kind,
    domain, spec_ordinal, expected_key, expected_object_id,
    typed_body, body_digest, lock_derived_keys)``; the
    signature-only triple of the first slice-2 draft is rejected,
    never upgraded silently.  ``body_digest`` must recompute from
    the carried typed_body.
    """
    if specs is None:
        return ()
    out = []
    for spec in specs:
        if not isinstance(spec, (tuple, list)) or len(spec) != 8:
            raise CmdContractError(
                "expected_effect_specs entries must be full "
                "SS2.11.1 ExpectedEffectSpec 8-tuples (object_kind, "
                "domain, spec_ordinal, expected_key, "
                "expected_object_id, typed_body, body_digest, "
                "lock_derived_keys); signature-only triples are "
                "rejected")
        (object_kind, domain, ordinal, expected_key, object_id,
         typed_body, body_digest, lock_keys) = spec
        _closed(object_kind, EFFECT_OBJECT_KINDS, "object_kind")
        domain = _domain_value(domain)
        if type(ordinal) is not int or ordinal < 0:
            raise CmdContractError(
                "spec_ordinal must be a non-negative int (SS2.11.1)")
        body_tuple = tuple(sorted(
            (k, _spec_norm(v)) for k, v in _payload_mapping(
                typed_body).items()))
        if body_digest != sha256_hex(canonical_encode(body_tuple)):
            raise CmdContractError(
                "spec body_digest does not recompute from its "
                "typed_body (SS2.11.1)")
        out.append((object_kind, domain, ordinal,
                    _spec_norm(expected_key), object_id, body_tuple,
                    body_digest, tuple(lock_keys)))
    return tuple(out)


def derive_expected_effect_specs(command_kind: str, typed_payload=(),
                                 *, business_effective_date=None,
                                 calendar_prev=None,
                                 derivation_context=None) -> tuple:
    """The full SS2.11.1 ExpectedEffectSpec set for a command kind
    and typed_payload: 8-tuples ``(object_kind, domain,
    spec_ordinal, expected_key, expected_object_id, typed_body,
    body_digest, lock_derived_keys)``.

    Design shape (fix round 2, pre-review group 2): ``expected_key``
    is the SS2.2.0 ObjectKey -- an EstablishTargetKey five-tuple for
    the ESTABLISH pair, the domain component tuple elsewhere (role
    and exit keys carry the identity cycle, pool exits carry the
    four-part qualification key); ``spec_ordinal`` is 0-based
    within each (object_kind, domain, expected_key) group;
    ``typed_body`` is the full draft-stage field set of the
    persisted body with lock-derived fields at their design
    placeholders.  ``derivation_context`` carries the values only
    registered records can supply; derivation fails closed without
    them.
    """
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    payload = _payload_mapping(typed_payload)
    bed = business_effective_date
    if hasattr(bed, "isoformat"):
        bed = bed.isoformat()
    if bed is None:
        bed = payload.get("business_effective_date")
    items = _assign_spec_ordinals(_derive_items(
        command_kind, payload, bed=bed, calendar_prev=calendar_prev,
        ctx=dict(derivation_context or {})))
    specs = []
    for item in items:
        body_tuple = tuple(sorted(
            (k, _spec_norm(v))
            for k, v in item["typed_body"].items()))
        specs.append((
            item["object_kind"], item["domain"],
            item["spec_ordinal"], _spec_norm(item["expected_key"]),
            item["expected_object_id"], body_tuple,
            sha256_hex(canonical_encode(body_tuple)),
            item["lock_derived_keys"]))
    specs.sort(key=lambda s: (
        _SPEC_KIND_ORDER.get(s[0], 99), s[2],
        canonical_encode(s[3])))
    return tuple(specs)


def classify_root_overlap(*, queue_root_refs, baseline_root_refs=None,
                          live_root_sets=(), historical_sets=(),
                          approved_pending_sets=()) -> dict:
    """SS10.4 Root grid, full-cell classification (slice-2 fix round,
    issue #15 comment 7860223810 item 1).

    The candidate Root set is classified against EVERY leg of the
    grid, with the frozen synthesis priority UB-17 > UB-18 > same-set
    restart (SS10.4 / R18-06):

    - any intersection with a Live identity's Root set, or with an
      approved-but-not-yet-executed ESTABLISH/RESTART command's Root
      set, is HELD_UB17 (dual-Live is forbidden, UB-17 as ruled);
    - any non-same-set intersection with ANY historical non-Live
      identity's Root set is HELD_UB18 -- even when the candidate
      also equals another historical set exactly;
    - exact equality with a historical set (and no UB-17 / UB-18
      hit) is RESTART_SAME_SET;
    - no intersection at all is NEW;
    - a missing baseline historical source (baseline_root_refs None
      and no historical / live sets supplied) fails closed
      UNKNOWN_BLOCKED.

    ``baseline_root_refs`` remains accepted for the single historical
    set shape; it is folded into ``historical_sets``.
    """
    queue_set = frozenset(queue_root_refs or ())
    if any(type(r) is not str or not r for r in queue_set):
        raise CmdContractError(
            "Root refs must be non-empty strings (SS10.4)")

    def _set_of(refs, what):
        out = frozenset(refs or ())
        if any(type(r) is not str or not r for r in out):
            raise CmdContractError(
                f"{what} Root refs must be non-empty strings (SS10.4)")
        return out

    hist_sets = [_set_of(s, "historical") for s in historical_sets]
    if baseline_root_refs is not None:
        hist_sets.append(_set_of(baseline_root_refs, "baseline"))
    live_sets = [_set_of(s, "live") for s in live_root_sets]
    pending_sets = [_set_of(s, "approved-pending")
                    for s in approved_pending_sets]
    if baseline_root_refs is None and not hist_sets and \
            not live_sets and not pending_sets:
        return {"status": "UNKNOWN_BLOCKED",
                "diagnostic": "UB-18:BASELINE_HISTORICAL_ROOT_SET_MISSING",
                "queue_root_refs": tuple(sorted(queue_set)),
                "baseline_root_refs": None,
                "overlap_root_refs": ()}
    for live_set in live_sets:
        overlap = queue_set & live_set
        if overlap:
            return {"status": "HELD_UB17",
                    "diagnostic": "UB-17:LIVE_ROOT_OVERLAP",
                    "queue_root_refs": tuple(sorted(queue_set)),
                    "baseline_root_refs": None,
                    "overlap_root_refs": tuple(sorted(overlap))}
    for pending_set in pending_sets:
        overlap = queue_set & pending_set
        if overlap:
            return {"status": "HELD_UB17",
                    "diagnostic":
                        "UB-17:APPROVED_PENDING_ROOT_OVERLAP",
                    "queue_root_refs": tuple(sorted(queue_set)),
                    "baseline_root_refs": None,
                    "overlap_root_refs": tuple(sorted(overlap))}
    same_set = False
    for hist_set in hist_sets:
        overlap = queue_set & hist_set
        if not overlap:
            continue
        if queue_set == hist_set:
            same_set = True
            continue
        return {"status": "HELD_UB18",
                "diagnostic":
                    "UB-18:HISTORICAL_ROOT_OVERLAP_NON_SAME_SET",
                "queue_root_refs": tuple(sorted(queue_set)),
                "baseline_root_refs": tuple(sorted(hist_set)),
                "overlap_root_refs": tuple(sorted(overlap))}
    if same_set:
        return {"status": "RESTART_SAME_SET",
                "diagnostic": "SS10.4:SAME_SET_RESTART",
                "queue_root_refs": tuple(sorted(queue_set)),
                "baseline_root_refs": None,
                "overlap_root_refs": tuple(sorted(queue_set))}
    return {"status": "NEW", "diagnostic": None,
            "queue_root_refs": tuple(sorted(queue_set)),
            "baseline_root_refs": None,
            "overlap_root_refs": ()}


def root_grid_union(*, queue_root_refs, ledger_scope_root_refs,
                    baseline_root_refs) -> tuple:
    """SS10.4 three-way union: queue Roots, ledger-reduced Scope Roots
    and baseline historical Roots.  A missing baseline (None) fails
    closed instead of silently shrinking the grid."""
    if baseline_root_refs is None:
        raise CmdContractError(
            "the Root three-way grid requires the baseline historical "
            "Root set; a missing baseline fails closed UNKNOWN/BLOCKED "
            "(SS10.4 baseline-missing gate)")
    union = set(queue_root_refs or ()) | set(ledger_scope_root_refs or ()) \
        | set(baseline_root_refs)
    if any(type(r) is not str or not r for r in union):
        raise CmdContractError("Root refs must be non-empty strings (SS10.4)")
    return tuple(sorted(union))


def derive_readback_shape(command_kind: str, produced_snapshot_domains
                          ) -> str:
    """Contract AC-06 / design SS7.10: the post-commit readback shape.

    Commands that produced snapshot domains in the transaction take
    SNAPSHOT_READBACK; pure ledger commands (the two pool kinds, whose
    SS5.4 produced set is ()) take LEDGER_ONLY_READBACK.
    """
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    produced = {_domain_value(d) for d in (produced_snapshot_domains or ())}
    if produced:
        return "SNAPSHOT_READBACK"
    if command_kind in POOL_COMMAND_KINDS:
        return "LEDGER_ONLY_READBACK"
    raise CmdContractError(
        f"{command_kind} produced no snapshot domains and is not a "
        "pure ledger command; no AC-06 readback shape exists "
        "(fail-closed)")


def build_readback_record(*, command_id: str, command_kind: str,
                          produced_snapshot_domains, snapshot_digests,
                          recomputed_digests, ledger_event_refs,
                          reduction_preview_digest: str | None,
                          cmd_applied_at, registry_digests=None,
                          snapshot_refs=(), result_set_ref=None,
                          snapshot_domain=None,
                          envelope_field_digests=None,
                          production_digests=None,
                          companion_bindings_verified=None) -> dict:
    """Assemble one PostCommitReadbackRecord body (AC-06 dual shape).

    SNAPSHOT_READBACK verifies per-domain (SS7.5 three-way, slice-2
    fix round item 6): the digest recomputed from the persisted
    envelope, the envelope's own content_digest and the
    SnapshotVersionRegistry content_digest must all three agree --
    when ``registry_digests`` is supplied the registry leg is part
    of the verdict, never skipped.  SS7.10: SNAPSHOT records are
    per-domain (``snapshot_domain`` names the one domain this
    record certifies).  LEDGER_ONLY_READBACK binds the receipt
    watermark: the verified ledger event refs and the reduction
    preview digest must both be present (the caller re-derives both
    from the persisted ledger / PublicationSet, never from memory).
    Any mismatch is reported as BLOCKED in the record itself --
    never silently VERIFIED.
    """
    shape = derive_readback_shape(command_kind, produced_snapshot_domains)
    record = {
        "command_id": command_id,
        "command_kind": command_kind,
        "readback_kind": shape,
        "cmd_applied_at": cmd_applied_at,
        "verified_ledger_event_refs": tuple(ledger_event_refs or ()),
        "reduction_preview_digest": reduction_preview_digest,
        "snapshot_domains": tuple(sorted(
            {_domain_value(d) for d in (produced_snapshot_domains or ())},
            key=lambda d: DOMAIN_ORDER.index(d))),
        "snapshot_domain": _domain_value(snapshot_domain)
        if snapshot_domain is not None else None,
        "snapshot_refs": tuple(
            (_domain_value(d), v) for d, v in (snapshot_refs or ())),
        "result_set_ref": result_set_ref,
        "registry_digests": dict(registry_digests or {}),
        "envelope_field_digests": dict(envelope_field_digests or {}),
        "production_digests": dict(production_digests or {}),
        "companion_bindings_verified": dict(
            companion_bindings_verified or {}),
    }
    if shape == "SNAPSHOT_READBACK":
        check_domains = (record["snapshot_domain"],) \
            if record["snapshot_domain"] is not None \
            else record["snapshot_domains"]

        def _domain_mismatch(d):
            if snapshot_digests.get(d) is None or \
                    snapshot_digests.get(d) != recomputed_digests.get(d):
                return True
            if registry_digests is not None and \
                    registry_digests.get(d) != snapshot_digests.get(d):
                return True
            # Fix round 2 group 4: the envelope's OWN content_digest
            # field, the SnapshotProductionRegistration leg and the
            # companion bindings are part of the verdict whenever
            # the caller supplies them -- a missing or divergent
            # leg is a mismatch, never a skipped check.
            if envelope_field_digests is not None and \
                    envelope_field_digests.get(d) != \
                    snapshot_digests.get(d):
                return True
            if production_digests is not None and \
                    production_digests.get(d) != \
                    snapshot_digests.get(d):
                return True
            if companion_bindings_verified is not None and \
                    companion_bindings_verified.get(d) is not True:
                return True
            return False

        mismatched = tuple(sorted(
            d for d in check_domains if _domain_mismatch(d)))
        record["mismatched_domains"] = mismatched
        record["readback_status"] = "BLOCKED" if mismatched else "VERIFIED"
    else:
        ok = bool(record["verified_ledger_event_refs"]) and \
            type(reduction_preview_digest) is str and \
            len(reduction_preview_digest) == 64
        record["mismatched_domains"] = ()
        record["readback_status"] = "VERIFIED" if ok else "BLOCKED"
    # S2-02 (slice-2 fix round 13 item 3): this record is a
    # PRODUCED output leg of the writing command, not a formal
    # verification verdict; without a consumer identity it must
    # never be confusable with one.  The formal verdict stays
    # NOT_RUN until the slice-3/4 read gate exists.
    record["leg_marker"] = "PRODUCED_OUTPUT_LEG"
    record["formal_verification_status"] = "NOT_RUN"
    record["readback_digest"] = sha256_hex(canonical_encode((
        record["command_id"], record["command_kind"],
        record["readback_kind"], record["readback_status"],
        record["snapshot_domains"], record["snapshot_domain"],
        record["snapshot_refs"], record["result_set_ref"],
        record["mismatched_domains"],
        record["verified_ledger_event_refs"],
        record["reduction_preview_digest"],
        record["cmd_applied_at"])))
    return record


# ---------------------------------------------------------------------------
# SS2.1 UnifiedFormalRecordHeader (14-field closed key set, strict two-way
# provenance fractal: CMD vs INITIALIZATION_BASELINE), SS2.1.1 record_source
# eight-value per-domain/kind unique binding & 16-value forbidden set, and
# SS2.11.1 TypedFormalObject (DRAFT_FORM vs EFFECTIVE_FORM).
#
# Authority: frozen AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1 (v0.1.8, SHA-256
# fb0f4404...) SS2.1, SS2.1.1, SS2.5-SS2.10, SS2.11.1, SS9.11 G10; frozen
# AP-PHASE1A-CMD-CONTRACT-v0.1 (SHA-256 9292d75c...) G10.
# ---------------------------------------------------------------------------

_UTC8 = timezone(timedelta(hours=8))

RECORD_PROVENANCE_KINDS = frozenset({"CMD", "INITIALIZATION_BASELINE"})

# SS2.1 exact 14-field closed key set.  Missing keys and None are strictly
# distinct; extra keys are always rejected (write-side BLOCKED, G10 ST5).
RECORD_HEADER_FIELDS: tuple[str, ...] = (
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
RECORD_HEADER_FIELD_SET = frozenset(RECORD_HEADER_FIELDS)
FORBIDDEN_PAYLOAD_HEADER_KEYS = (
    RECORD_HEADER_FIELD_SET | frozenset({"record_header"})
)

# SS2.1.1 closed eight-value allowed set for CMD formal records/events.
FORMAL_RECORD_SOURCES = frozenset({
    "CMD_IDENTITY",
    "CMD_SCOPE",
    "CMD_ROLE",
    "CMD_ROLE_CHANGE",
    "CMD_POOL",
    "CMD_FADE_CONFIRMATION",
    "CMD_LIVE_EXIT",
    "CMD_FORMAL_ANNOTATION",
})

# SS2.1.1 exact one-to-one binding per formal record/event kind.
RECORD_SOURCE_BY_OBJECT_KIND: dict[str, str] = {
    "REGISTRY_RECORD": "CMD_IDENTITY",
    "SCOPE_RECORD": "CMD_SCOPE",
    "ROLE_TENURE": "CMD_ROLE",
    "ROLE_CHANGE_EVENT": "CMD_ROLE_CHANGE",
    "POOL_QUALIFICATION_RECORD": "CMD_POOL",
    "POOL_EXIT_EVENT": "CMD_POOL",
    "FADE_CONFIRMATION_EVENT": "CMD_FADE_CONFIRMATION",
    "LIVE_EXIT_EVENT": "CMD_LIVE_EXIT",
    "MAINLINE_ANNOTATION": "CMD_FORMAL_ANNOTATION",
}

# SS2.11.1 INTERMEDIATE_STATE_REGISTRATION reuses its triggering domain's
# record_source without expanding the SS2.1.1 eight-value set.
INTERMEDIATE_STATE_RECORD_SOURCE_BY_STATE_KIND: dict[str, str] = {
    "FADE_CONFIRMED_NOT_EXITED": "CMD_FADE_CONFIRMATION",
    "LIVE_EXITED_POOL_PENDING": "CMD_LIVE_EXIT",
    "SCOPE_CHANGED_ROLE_POOL_PENDING": "CMD_SCOPE",
}

# SS2.1.1 per-domain allowed record_source set (CMD seven formal domains).
ALLOWED_RECORD_SOURCES_BY_DOMAIN: dict[str, frozenset[str]] = {
    "REGISTRY_LIVE_IDENTITY": frozenset({"CMD_IDENTITY"}),
    "LIVE_SCOPE": frozenset({"CMD_SCOPE"}),
    "PRIOR_ROLE_T_MINUS_1": frozenset({"CMD_ROLE"}),
    "SAME_DAY_ROLE_AS_OF_T": frozenset({"CMD_ROLE", "CMD_ROLE_CHANGE"}),
    "ACTIVE_POOL_T_MINUS_1": frozenset({"CMD_POOL"}),
    "FORMAL_FADE_CMD": frozenset({"CMD_FADE_CONFIRMATION", "CMD_LIVE_EXIT"}),
    "FORMAL_ANNOTATION": frozenset({"CMD_FORMAL_ANNOTATION"}),
}

# SS2.1.1 M12 forbidden set (11 literals, verbatim incl. TMP_MEMORY).
M12_FORBIDDEN_RECORD_SOURCES = frozenset({
    "LEGACY_CSV",
    "OLD_REPORT",
    "UNCONFIRMED_DRAFT",
    "UNCONFIRMED_NOMINATED",
    "M10_UNCONFIRMED_CANDIDATE",
    "M09_FADE_CANDIDATE",
    "M09_R1",
    "M09_R2",
    "CW_OPINION",
    "AI_OPINION",
    "TMP_MEMORY",
})

# SS2.1.1 M10 additional forbidden literals (5 literals, verbatim).
M10_ADDITIONAL_FORBIDDEN_RECORD_SOURCES = frozenset({
    "CSV",
    "LEGACY_REPORT",
    "NOMINATED",
    "M4E_SCORE",
    "JIUYAN_RAW35",
})

# Full 16-value forbidden set; no aliases, no auto-conversion.
FORBIDDEN_CMD_RECORD_SOURCES = (
    M12_FORBIDDEN_RECORD_SOURCES | M10_ADDITIONAL_FORBIDDEN_RECORD_SOURCES
)

# SS2.5-SS2.10 / SS2.11.1 / SS2.13.1 closed business key sets (excluding
# the 14-field UnifiedFormalRecordHeader) for all ten EFFECT_OBJECT_KINDS.
FORMAL_OBJECT_BODY_KEYS: dict[str, frozenset[str]] = {
    "REGISTRY_RECORD": frozenset({
        "mainline_id", "canonical_subject_key",
        "identity_cycle_id", "identity_status", "is_live",
        "valid_from", "valid_to", "current_scope_version",
    }),
    "SCOPE_RECORD": frozenset({
        "mainline_id", "identity_cycle_id", "scope_version",
        "member_root_ids", "member_stock_ids",
        "scope_members_verified", "member_overrides",
        "source_asset_ref", "source_version_ref",
        "source_digest", "source_as_of", "source_cutoff_at",
        "root_member_mapping_ref", "valid_from", "valid_to",
    }),
    "FADE_CONFIRMATION_EVENT": frozenset({
        "fade_event_id", "mainline_id", "identity_cycle_id",
        "business_effective_date", "candidate_asset_ref",
        "candidate_version_ref", "candidate_digest",
        "candidate_live_snapshot_version",
        "candidate_scope_version", "evidence_refs",
    }),
    "LIVE_EXIT_EVENT": frozenset({
        "live_exit_event_id", "mainline_id",
        "identity_cycle_id", "business_effective_date",
        "exit_basis_kind", "related_fade_event_ref",
        "evidence_refs",
    }),
    "MAINLINE_ANNOTATION": frozenset({
        "annotation_id", "mainline_id", "identity_cycle_id",
        "annotation_kind", "business_effective_date",
        "evidence_refs", "proposal_ref", "proposal_digest",
    }),
    "ROLE_TENURE": frozenset({
        "role_record_id", "mainline_id", "identity_cycle_id",
        "role_type", "stock_id", "valid_from", "valid_to",
        "effective_from", "revoked_or_replaced_trade_date",
        "revoked_cmd_applied_at", "ended_trade_date",
        "ended_cmd_applied_at",
    }),
    "ROLE_CHANGE_EVENT": frozenset({
        "role_change_event_id", "change_kind", "mainline_id",
        "identity_cycle_id", "role_type", "old_stock_id",
        "new_stock_id", "old_role_record_id",
        "new_role_record_id", "business_effective_date",
        "valid_from", "valid_to",
        "revoked_or_replaced_trade_date",
        "revoked_cmd_applied_at", "ended_trade_date",
        "ended_cmd_applied_at", "evidence_refs",
    }),
    "POOL_QUALIFICATION_RECORD": frozenset({
        "qualification_segment_id",
        "previous_qualification_segment_id", "qualification_key",
        "entry_trade_date", "admitted_trade_date",
        "origin_attribution", "related_observation_ref",
        "scope_version_ref", "identity_cycle_id",
        "registry_identity_ref", "is_effective",
    }),
    "POOL_EXIT_EVENT": frozenset({
        "pool_exit_event_id", "qualification_segment_id",
        "qualification_key", "exit_trade_date", "exit_reason",
        "related_fade_event_ref", "related_live_exit_event_ref",
        "correction_ref",
    }),
    "INTERMEDIATE_STATE_REGISTRATION": frozenset({
        "intermediate_state_id", "state_kind", "mainline_id",
        "identity_cycle_id", "environment_binding",
        "affected_consumer_scopes", "lineage_root_command_ref",
        "origin_command_ref", "origin_correction_command_ref",
        "related_event_refs", "release_condition", "created_at",
        "registration_digest",
    }),
}

# The 9 concrete record/event kinds across the six formal record domains
# that carry the 14-field UnifiedFormalRecordHeader inline in persisted
# formal records / snapshots (SS2.5-SS2.10).
HEADER_CARRYING_OBJECT_KINDS = frozenset(RECORD_SOURCE_BY_OBJECT_KIND.keys())

LIFECYCLE_FORMS = frozenset({"DRAFT_FORM", "EFFECTIVE_FORM"})

# SS2.11.1 allowed domain per TypedFormalObject.object_kind.
OBJECT_KIND_ALLOWED_DOMAINS: dict[str, frozenset[str]] = {
    "REGISTRY_RECORD": frozenset({"REGISTRY_LIVE_IDENTITY"}),
    "SCOPE_RECORD": frozenset({"LIVE_SCOPE"}),
    "FADE_CONFIRMATION_EVENT": frozenset({"FORMAL_FADE_CMD"}),
    "LIVE_EXIT_EVENT": frozenset({"FORMAL_FADE_CMD"}),
    "MAINLINE_ANNOTATION": frozenset({"FORMAL_ANNOTATION"}),
    "ROLE_TENURE": frozenset({"SAME_DAY_ROLE_AS_OF_T"}),
    "ROLE_CHANGE_EVENT": frozenset({"SAME_DAY_ROLE_AS_OF_T"}),
    "POOL_QUALIFICATION_RECORD": frozenset({"ACTIVE_POOL_T_MINUS_1"}),
    "POOL_EXIT_EVENT": frozenset({"ACTIVE_POOL_T_MINUS_1"}),
    "INTERMEDIATE_STATE_REGISTRATION": frozenset({
        "FORMAL_FADE_CMD", "REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE",
    }),
}

INTERMEDIATE_STATE_DOMAIN_BY_STATE_KIND: dict[str, str] = {
    "FADE_CONFIRMED_NOT_EXITED": "FORMAL_FADE_CMD",
    "LIVE_EXITED_POOL_PENDING": "REGISTRY_LIVE_IDENTITY",
    "SCOPE_CHANGED_ROLE_POOL_PENDING": "LIVE_SCOPE",
}

# SS2.11.1 required non-null primary identifier field in EFFECTIVE_FORM.
_EFFECTIVE_REQUIRED_ID_FIELD: dict[str, str] = {
    "REGISTRY_RECORD": "mainline_id",
    "SCOPE_RECORD": "scope_version",
    "FADE_CONFIRMATION_EVENT": "fade_event_id",
    "LIVE_EXIT_EVENT": "live_exit_event_id",
    "MAINLINE_ANNOTATION": "annotation_id",
    "ROLE_TENURE": "role_record_id",
    "ROLE_CHANGE_EVENT": "role_change_event_id",
    "POOL_QUALIFICATION_RECORD": "qualification_segment_id",
    "POOL_EXIT_EVENT": "pool_exit_event_id",
    "INTERMEDIATE_STATE_REGISTRATION": "intermediate_state_id",
}


def _require_nonblank_str(value: Any, field_name: str) -> str:
    if type(value) is not str or not value.strip():
        raise CmdContractError(
            f"SS2.1:{field_name} must be a non-empty non-blank str, "
            f"got {value!r}")
    return value


def _require_aware_datetime(value: Any, field_name: str) -> datetime:
    if type(value) is not datetime or value.tzinfo is None or \
            value.utcoffset() is None:
        raise CmdContractError(
            f"SS2.1:{field_name} must be a timezone-aware datetime, "
            f"got {value!r}")
    return value


def _parse_aware_datetime_value(value: Any, field_name: str) -> datetime:
    if type(value) is datetime:
        return _require_aware_datetime(value, field_name)
    if type(value) is str and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            raise CmdContractError(
                f"SS2.1:{field_name} is not a valid ISO-8601 datetime: "
                f"{value!r}") from None
        return _require_aware_datetime(parsed, field_name)
    raise CmdContractError(
        f"SS2.1:{field_name} must be a timezone-aware datetime or ISO "
        f"string, got {value!r}")


def validate_record_source(record_source: Any, *,
                           object_kind: str | None = None,
                           domain: str | SnapshotDomain | None = None,
                           state_kind: str | None = None) -> str:
    """SS2.1.1 strict record_source validation (no aliases, no conversion).

    Checks, in order:
    1. Exact ``str`` type (no strip / case folding / alias mapping).
    2. Explicit rejection of the 16-value forbidden set (M12 11 incl.
       TMP_MEMORY + M10 5 additional).
    3. Membership in the eight-value closed allowed set.
    4. Exact per-object-kind binding (and state_kind for intermediate
       states) and per-domain binding when supplied.
    """
    if type(record_source) is not str:
        raise CmdContractError(
            f"SS2.1.1:record_source must be a str, got "
            f"{type(record_source).__name__}")
    if record_source in FORBIDDEN_CMD_RECORD_SOURCES:
        raise CmdContractError(
            f"SS2.1.1:record_source={record_source!r} is in the explicit "
            "forbidden set (M12/M10); zero aliases, zero auto-conversion")
    if record_source not in FORMAL_RECORD_SOURCES:
        raise CmdContractError(
            f"SS2.1.1:record_source={record_source!r} outside the closed "
            f"eight-value allowed set {sorted(FORMAL_RECORD_SOURCES)}")
    if object_kind is not None:
        if object_kind == "INTERMEDIATE_STATE_REGISTRATION":
            if state_kind is not None:
                expected_is = INTERMEDIATE_STATE_RECORD_SOURCE_BY_STATE_KIND.get(
                    state_kind)
                if expected_is is None:
                    raise CmdContractError(
                        f"SS2.11.1:unknown intermediate state_kind "
                        f"{state_kind!r}")
                if record_source != expected_is:
                    raise CmdContractError(
                        f"SS2.11.1:INTERMEDIATE_STATE_REGISTRATION("
                        f"{state_kind}) requires record_source="
                        f"{expected_is!r}, got {record_source!r}")
            elif record_source not in frozenset(
                    INTERMEDIATE_STATE_RECORD_SOURCE_BY_STATE_KIND.values()):
                raise CmdContractError(
                    f"SS2.11.1:INTERMEDIATE_STATE_REGISTRATION cannot "
                    f"carry record_source={record_source!r}")
        else:
            expected = RECORD_SOURCE_BY_OBJECT_KIND.get(object_kind)
            if expected is None:
                raise CmdContractError(
                    f"SS2.1.1:unknown object_kind {object_kind!r}")
            if record_source != expected:
                raise CmdContractError(
                    f"SS2.1.1:{object_kind} uniquely binds record_source="
                    f"{expected!r}, got {record_source!r}")
    if domain is not None:
        dom_str = _domain_value(domain)
        if object_kind == "INTERMEDIATE_STATE_REGISTRATION":
            if state_kind is not None:
                exp_dom = INTERMEDIATE_STATE_DOMAIN_BY_STATE_KIND.get(
                    state_kind)
                if dom_str != exp_dom:
                    raise CmdContractError(
                        f"SS2.11.1:INTERMEDIATE_STATE_REGISTRATION("
                        f"{state_kind}) requires domain={exp_dom!r}, got "
                        f"{dom_str!r}")
            elif dom_str not in OBJECT_KIND_ALLOWED_DOMAINS[
                    "INTERMEDIATE_STATE_REGISTRATION"]:
                raise CmdContractError(
                    f"SS2.11.1:INTERMEDIATE_STATE_REGISTRATION cannot use "
                    f"domain={dom_str!r}")
        else:
            allowed_dom = ALLOWED_RECORD_SOURCES_BY_DOMAIN.get(dom_str)
            if allowed_dom is None:
                raise CmdContractError(
                    f"SS2.1.1:domain {dom_str!r} is not one of the seven CMD "
                    "formal domains")
            if record_source not in allowed_dom:
                raise CmdContractError(
                    f"SS2.1.1:domain {dom_str} allows record_source in "
                    f"{sorted(allowed_dom)}, got {record_source!r}")
    return record_source


def assert_payload_forbids_record_header(payload: Any,
                                         *, _path: str = "typed_payload"
                                         ) -> None:
    """SS2.1 hard rule: command payloads must NEVER self-fill any of the
    14 UnifiedFormalRecordHeader fields or a ``record_header`` key.

    Recursively inspects mappings and pair-sequences / containers inside
    ``typed_payload``; any hit raises CmdContractError (write-side BLOCKED).
    """
    if isinstance(payload, Mapping):
        for key, value in payload.items():
            if type(key) is str and key in FORBIDDEN_PAYLOAD_HEADER_KEYS:
                raise CmdContractError(
                    f"SS2.1:command payload must not self-fill record "
                    f"header field {key!r} at {_path}; the CMD write port "
                    "generates UnifiedFormalRecordHeader exclusively")
            assert_payload_forbids_record_header(
                value, _path=f"{_path}.{key}")
    elif isinstance(payload, (tuple, list)):
        for idx, item in enumerate(payload):
            if (isinstance(item, (tuple, list)) and len(item) == 2
                    and type(item[0]) is str
                    and item[0] in FORBIDDEN_PAYLOAD_HEADER_KEYS):
                raise CmdContractError(
                    f"SS2.1:command payload must not self-fill record "
                    f"header field {item[0]!r} at {_path}[{idx}]; the "
                    "CMD write port generates UnifiedFormalRecordHeader "
                    "exclusively")
            if isinstance(item, (Mapping, tuple, list)):
                assert_payload_forbids_record_header(
                    item, _path=f"{_path}[{idx}]")


@dataclass(frozen=True)
class UnifiedFormalRecordHeader:
    """SS2.1 14-field closed-key formal record header.

    Strict two-way fractal discriminated by ``record_provenance_kind``:
    * ``CMD``: origin triple + last_change triple + ``cmd_applied_at ==
      last_change_cmd_applied_at`` all non-null (aware datetimes,
      ``origin_cmd_applied_at <= last_change_cmd_applied_at``), baseline
      triple all ``None``, ``is_cmd_effective is True``,
      ``is_confirmed is True``.
    * ``INITIALIZATION_BASELINE``: all seven CMD fields ``None``,
      baseline triple all non-null (64-hex lowercase digest),
      ``is_cmd_effective is None``, ``is_confirmed is True``.
    """

    record_provenance_kind: str
    origin_command_id: str | None
    origin_approval_ref: str | None
    origin_cmd_applied_at: datetime | None
    last_change_command_id: str | None
    last_change_approval_ref: str | None
    last_change_cmd_applied_at: datetime | None
    cmd_applied_at: datetime | None
    baseline_source_ref: str | None
    baseline_source_digest: str | None
    initialization_manifest_ref: str | None
    record_source: str
    is_cmd_effective: bool | None
    is_confirmed: bool

    _canonical_keys = RECORD_HEADER_FIELDS

    def __post_init__(self) -> None:
        _closed(self.record_provenance_kind, RECORD_PROVENANCE_KINDS,
                "record_provenance_kind")
        validate_record_source(self.record_source)
        if type(self.is_confirmed) is not bool or self.is_confirmed is not True:
            raise CmdContractError(
                "SS2.1:is_confirmed must be exact bool True, got "
                f"{self.is_confirmed!r}")
        if self.record_provenance_kind == "CMD":
            _require_nonblank_str(self.origin_command_id, "origin_command_id")
            _require_nonblank_str(
                self.origin_approval_ref, "origin_approval_ref")
            origin_at = _require_aware_datetime(
                self.origin_cmd_applied_at, "origin_cmd_applied_at")
            _require_nonblank_str(
                self.last_change_command_id, "last_change_command_id")
            _require_nonblank_str(
                self.last_change_approval_ref, "last_change_approval_ref")
            last_at = _require_aware_datetime(
                self.last_change_cmd_applied_at, "last_change_cmd_applied_at")
            compat_at = _require_aware_datetime(
                self.cmd_applied_at, "cmd_applied_at")
            if origin_at > last_at:
                raise CmdContractError(
                    "SS2.1:CMD header requires origin_cmd_applied_at <= "
                    "last_change_cmd_applied_at")
            if compat_at != last_at:
                raise CmdContractError(
                    "SS2.1:CMD header requires exact equality "
                    "cmd_applied_at == last_change_cmd_applied_at")
            for bfield in ("baseline_source_ref", "baseline_source_digest",
                           "initialization_manifest_ref"):
                if getattr(self, bfield) is not None:
                    raise CmdContractError(
                        f"SS2.1:CMD fractal requires {bfield} is None, "
                        f"got {getattr(self, bfield)!r}")
            if type(self.is_cmd_effective) is not bool or \
                    self.is_cmd_effective is not True:
                raise CmdContractError(
                    "SS2.1:CMD fractal requires is_cmd_effective is exact "
                    f"bool True, got {self.is_cmd_effective!r}")
        else:
            # INITIALIZATION_BASELINE fractal
            for cfield in ("origin_command_id", "origin_approval_ref",
                           "origin_cmd_applied_at", "last_change_command_id",
                           "last_change_approval_ref",
                           "last_change_cmd_applied_at", "cmd_applied_at"):
                if getattr(self, cfield) is not None:
                    raise CmdContractError(
                        f"SS2.1:INITIALIZATION_BASELINE fractal requires "
                        f"{cfield} is None, got {getattr(self, cfield)!r}")
            _require_nonblank_str(
                self.baseline_source_ref, "baseline_source_ref")
            require_sha256_hex(
                self.baseline_source_digest, "baseline_source_digest")
            _require_nonblank_str(
                self.initialization_manifest_ref,
                "initialization_manifest_ref")
            if self.is_cmd_effective is not None:
                raise CmdContractError(
                    "SS2.1:INITIALIZATION_BASELINE fractal requires "
                    f"is_cmd_effective is None, got "
                    f"{self.is_cmd_effective!r}")

    def as_fields(self) -> dict[str, Any]:
        return {k: getattr(self, k) for k in RECORD_HEADER_FIELDS}

    def to_json_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for k in RECORD_HEADER_FIELDS:
            v = getattr(self, k)
            out[k] = v.isoformat() if type(v) is datetime else v
        return out

    def validate_temporal_chain(
        self, *,
        ledger_as_of: datetime,
        cutoff_at: datetime,
        req_cutoff_at: datetime | None = None,
        domain: str | SnapshotDomain | None = None,
        trade_date: date | None = None,
        valid_from: date | None = None,
    ) -> None:
        """SS2.1 / SS9.11 G10 temporal chain validation."""
        la = _require_aware_datetime(ledger_as_of, "ledger_as_of")
        ca = _require_aware_datetime(cutoff_at, "cutoff_at")
        if la > ca:
            raise CmdContractError(
                "SS9.11 G10:ledger_as_of must be <= cutoff_at")
        if req_cutoff_at is not None:
            rca = _require_aware_datetime(req_cutoff_at, "req_cutoff_at")
            if ca > rca:
                raise CmdContractError(
                    "SS9.11 G10:cutoff_at must be <= req.context.cutoff_at")
        dom_str = _domain_value(domain) if domain is not None else None
        if self.record_provenance_kind == "CMD":
            assert self.origin_cmd_applied_at is not None
            assert self.last_change_cmd_applied_at is not None
            assert self.cmd_applied_at is not None
            if not (self.origin_cmd_applied_at
                    <= self.last_change_cmd_applied_at
                    == self.cmd_applied_at <= la <= ca):
                raise CmdContractError(
                    "SS9.11 G10:CMD temporal chain violated: "
                    "origin_cmd_applied_at <= last_change_cmd_applied_at "
                    "== cmd_applied_at <= ledger_as_of <= cutoff_at")
            if dom_str in ("PRIOR_ROLE_T_MINUS_1", "ACTIVE_POOL_T_MINUS_1") \
                    and trade_date is not None:
                origin_d = self.origin_cmd_applied_at.astimezone(_UTC8).date()
                last_d = self.last_change_cmd_applied_at.astimezone(
                    _UTC8).date()
                if origin_d >= trade_date:
                    raise CmdContractError(
                        "SS9.11 G10:T-1 domain origin_cmd_applied_at UTC+8 "
                        f"date {origin_d} must be < trade_date {trade_date}")
                if last_d >= trade_date:
                    raise CmdContractError(
                        "SS9.11 G10:T-1 domain last_change_cmd_applied_at "
                        f"UTC+8 date {last_d} must be < trade_date "
                        f"{trade_date}")
        else:
            if valid_from is not None:
                la_date = la.astimezone(_UTC8).date()
                if valid_from > la_date:
                    raise CmdContractError(
                        "SS9.11 G10:INITIALIZATION_BASELINE valid_from "
                        f"{valid_from} must be <= local_date_utc8("
                        f"ledger_as_of) {la_date}")

    @classmethod
    def for_cmd(
        cls, *,
        origin_command_id: str,
        origin_approval_ref: str,
        origin_cmd_applied_at: datetime,
        last_change_command_id: str,
        last_change_approval_ref: str,
        last_change_cmd_applied_at: datetime,
        record_source: str,
        cmd_applied_at: datetime | None = None,
        is_cmd_effective: bool = True,
        is_confirmed: bool = True,
        object_kind: str | None = None,
        domain: str | SnapshotDomain | None = None,
        state_kind: str | None = None,
    ) -> "UnifiedFormalRecordHeader":
        validate_record_source(
            record_source, object_kind=object_kind, domain=domain,
            state_kind=state_kind)
        compat = (last_change_cmd_applied_at
                  if cmd_applied_at is None else cmd_applied_at)
        return cls(
            record_provenance_kind="CMD",
            origin_command_id=origin_command_id,
            origin_approval_ref=origin_approval_ref,
            origin_cmd_applied_at=origin_cmd_applied_at,
            last_change_command_id=last_change_command_id,
            last_change_approval_ref=last_change_approval_ref,
            last_change_cmd_applied_at=last_change_cmd_applied_at,
            cmd_applied_at=compat,
            baseline_source_ref=None,
            baseline_source_digest=None,
            initialization_manifest_ref=None,
            record_source=record_source,
            is_cmd_effective=is_cmd_effective,
            is_confirmed=is_confirmed,
        )

    @classmethod
    def for_baseline(
        cls, *,
        baseline_source_ref: str,
        baseline_source_digest: str,
        initialization_manifest_ref: str,
        record_source: str,
        is_cmd_effective: None = None,
        is_confirmed: bool = True,
        object_kind: str | None = None,
        domain: str | SnapshotDomain | None = None,
        state_kind: str | None = None,
    ) -> "UnifiedFormalRecordHeader":
        validate_record_source(
            record_source, object_kind=object_kind, domain=domain,
            state_kind=state_kind)
        return cls(
            record_provenance_kind="INITIALIZATION_BASELINE",
            origin_command_id=None,
            origin_approval_ref=None,
            origin_cmd_applied_at=None,
            last_change_command_id=None,
            last_change_approval_ref=None,
            last_change_cmd_applied_at=None,
            cmd_applied_at=None,
            baseline_source_ref=baseline_source_ref,
            baseline_source_digest=baseline_source_digest,
            initialization_manifest_ref=initialization_manifest_ref,
            record_source=record_source,
            is_cmd_effective=is_cmd_effective,
            is_confirmed=is_confirmed,
        )

    @classmethod
    def from_mapping(
        cls, mapping: Mapping[str, Any], *,
        object_kind: str | None = None,
        domain: str | SnapshotDomain | None = None,
        state_kind: str | None = None,
    ) -> "UnifiedFormalRecordHeader":
        if not isinstance(mapping, Mapping):
            raise CmdContractError(
                "SS2.1:record header must be a mapping with the exact "
                "14-field closed key set")
        keys = set(mapping.keys())
        if keys != RECORD_HEADER_FIELD_SET:
            raise CmdContractError(
                "SS2.1:UnifiedFormalRecordHeader closed 14-field key set "
                f"mismatch; missing="
                f"{sorted(RECORD_HEADER_FIELD_SET - keys)} extra="
                f"{sorted(keys - RECORD_HEADER_FIELD_SET, key=repr)}")
        validate_record_source(
            mapping["record_source"], object_kind=object_kind,
            domain=domain, state_kind=state_kind)
        prov = mapping["record_provenance_kind"]
        _closed(prov, RECORD_PROVENANCE_KINDS, "record_provenance_kind")

        def _dt_or_none(field_name: str) -> datetime | None:
            raw = mapping[field_name]
            if raw is None:
                return None
            return _parse_aware_datetime_value(raw, field_name)

        return cls(
            record_provenance_kind=prov,
            origin_command_id=mapping["origin_command_id"],
            origin_approval_ref=mapping["origin_approval_ref"],
            origin_cmd_applied_at=_dt_or_none("origin_cmd_applied_at"),
            last_change_command_id=mapping["last_change_command_id"],
            last_change_approval_ref=mapping["last_change_approval_ref"],
            last_change_cmd_applied_at=_dt_or_none(
                "last_change_cmd_applied_at"),
            cmd_applied_at=_dt_or_none("cmd_applied_at"),
            baseline_source_ref=mapping["baseline_source_ref"],
            baseline_source_digest=mapping["baseline_source_digest"],
            initialization_manifest_ref=mapping["initialization_manifest_ref"],
            record_source=mapping["record_source"],
            is_cmd_effective=mapping["is_cmd_effective"],
            is_confirmed=mapping["is_confirmed"],
        )


def strip_record_header(record: Mapping[str, Any]) -> dict[str, Any]:
    """Return a shallow dict copy of ``record`` without the 14 SS2.1 header
    fields (SS2.11.1 ``BodyOf`` projection)."""
    return {
        k: v for k, v in record.items()
        if k not in RECORD_HEADER_FIELD_SET
    }


def extract_record_header(
    record: Mapping[str, Any], *,
    object_kind: str | None = None,
    domain: str | SnapshotDomain | None = None,
    state_kind: str | None = None,
) -> UnifiedFormalRecordHeader:
    """Extract and strictly validate the 14-field UnifiedFormalRecordHeader
    embedded on a formal record mapping."""
    if not isinstance(record, Mapping):
        raise CmdContractError("SS2.1:formal record must be a mapping")
    missing = RECORD_HEADER_FIELD_SET - set(record.keys())
    if missing:
        raise CmdContractError(
            "SS2.1:formal record missing required UnifiedFormalRecordHeader "
            f"fields: {sorted(missing)}")
    header_map = {k: record[k] for k in RECORD_HEADER_FIELDS}
    return UnifiedFormalRecordHeader.from_mapping(
        header_map, object_kind=object_kind, domain=domain,
        state_kind=state_kind)


@dataclass(frozen=True)
class TypedFormalObject:
    """SS2.11.1 TypedFormalObject discriminated union with strict
    ``lifecycle_form`` fractal:

    * ``DRAFT_FORM``: ``record_header`` MUST be ``None`` (correction/command
      draft payloads may never carry a record header).
    * ``EFFECTIVE_FORM``: ``record_header`` MUST be a valid non-null
      ``UnifiedFormalRecordHeader`` whose ``record_source`` matches
      ``object_kind`` (or ``state_kind`` for intermediate states), and the
      object's primary identifier in ``typed_body`` MUST be non-null.
    """

    object_kind: str
    lifecycle_form: str
    domain: str | SnapshotDomain
    object_key: ObjectKey
    typed_body: tuple[tuple[str, Any], ...]
    record_header: UnifiedFormalRecordHeader | None

    _canonical_keys = (
        "object_kind", "lifecycle_form", "domain", "object_key",
        "typed_body", "record_header",
    )

    def __post_init__(self) -> None:
        _closed(self.object_kind, EFFECT_OBJECT_KINDS, "object_kind")
        _closed(self.lifecycle_form, LIFECYCLE_FORMS, "lifecycle_form")
        dom_str = _domain_value(self.domain)
        allowed_domains = OBJECT_KIND_ALLOWED_DOMAINS[self.object_kind]
        if dom_str not in allowed_domains:
            raise CmdContractError(
                f"SS2.11.1:{self.object_kind} allows domain in "
                f"{sorted(allowed_domains)}, got {dom_str!r}")
        if not isinstance(self.object_key, ObjectKey):
            raise CmdContractError(
                "SS2.11.1:object_key must be an ObjectKey instance")
        if _domain_value(self.object_key.domain) != dom_str:
            raise CmdContractError(
                f"SS2.11.1:object_key.domain "
                f"{_domain_value(self.object_key.domain)!r} != domain "
                f"{dom_str!r}")
        # Normalise typed_body as closed key set (business keys ONLY,
        # never carrying any of the 14 UnifiedFormalRecordHeader keys).
        if isinstance(self.typed_body, Mapping):
            body_dict = dict(self.typed_body)
        elif isinstance(self.typed_body, tuple):
            body_dict = {}
            for item in self.typed_body:
                if not isinstance(item, tuple) or len(item) != 2 or \
                        type(item[0]) is not str:
                    raise CmdContractError(
                        "SS2.11.1:typed_body must be a tuple of "
                        "(field_name, value) pairs")
                if item[0] in body_dict:
                    raise CmdContractError(
                        f"SS2.11.1:duplicate typed_body key {item[0]!r}")
                body_dict[item[0]] = item[1]
        else:
            raise CmdContractError(
                "SS2.11.1:typed_body must be a tuple of (key, value) pairs "
                "or mapping")
        leaked_hdr = set(body_dict.keys()) & FORBIDDEN_PAYLOAD_HEADER_KEYS
        if leaked_hdr:
            raise CmdContractError(
                "SS2.11.1:typed_body must contain business fields only, "
                f"never record header fields {sorted(leaked_hdr)}")
        expected_keys = FORMAL_OBJECT_BODY_KEYS[self.object_kind]
        if set(body_dict.keys()) != expected_keys:
            raise CmdContractError(
                f"SS2.11.1:{self.object_kind} typed_body closed key set "
                f"mismatch; missing="
                f"{sorted(expected_keys - set(body_dict.keys()))} extra="
                f"{sorted(set(body_dict.keys()) - expected_keys, key=repr)}")
        state_kind = None
        if self.object_kind == "INTERMEDIATE_STATE_REGISTRATION":
            state_kind = body_dict.get("state_kind")
            expected_is_dom = INTERMEDIATE_STATE_DOMAIN_BY_STATE_KIND.get(
                state_kind)
            if expected_is_dom is None:
                raise CmdContractError(
                    f"SS2.11.1:invalid intermediate state_kind "
                    f"{state_kind!r}")
            if dom_str != expected_is_dom:
                raise CmdContractError(
                    f"SS2.11.1:INTERMEDIATE_STATE_REGISTRATION({state_kind}) "
                    f"requires domain={expected_is_dom!r}, got {dom_str!r}")
        if self.lifecycle_form == "DRAFT_FORM":
            if self.record_header is not None:
                raise CmdContractError(
                    "SS2.11.1:TypedFormalObject(DRAFT_FORM) MUST carry "
                    "record_header=None")
        else:
            # EFFECTIVE_FORM
            if not isinstance(self.record_header, UnifiedFormalRecordHeader):
                raise CmdContractError(
                    "SS2.11.1:TypedFormalObject(EFFECTIVE_FORM) requires a "
                    "non-null UnifiedFormalRecordHeader")
            validate_record_source(
                self.record_header.record_source,
                object_kind=self.object_kind,
                domain=dom_str,
                state_kind=state_kind,
            )
            id_field = _EFFECTIVE_REQUIRED_ID_FIELD[self.object_kind]
            id_val = body_dict.get(id_field)
            if type(id_val) is not str or not id_val.strip():
                raise CmdContractError(
                    f"SS2.11.1:TypedFormalObject(EFFECTIVE_FORM) "
                    f"{self.object_kind} requires non-blank {id_field}, "
                    f"got {id_val!r}")
        # Store deterministic canonical tuple form on frozen dataclass.
        norm_body = tuple(sorted(
            body_dict.items(), key=lambda kv: kv[0].encode("utf-8")))
        object.__setattr__(self, "typed_body", norm_body)

    def body_dict(self) -> dict[str, Any]:
        return dict(self.typed_body)

    def as_fields(self) -> dict[str, Any]:
        return {
            "object_kind": self.object_kind,
            "lifecycle_form": self.lifecycle_form,
            "domain": self.domain,
            "object_key": self.object_key,
            "typed_body": self.typed_body,
            "record_header": self.record_header,
        }

    def to_effective_record(self, *, include_record_kind: bool = True
                            ) -> dict[str, Any]:
        """Project an EFFECTIVE_FORM object to its flat persisted record dict
        (business fields + 14-field UnifiedFormalRecordHeader)."""
        if self.lifecycle_form != "EFFECTIVE_FORM" or \
                self.record_header is None:
            raise CmdContractError(
                "SS2.11.1:only EFFECTIVE_FORM TypedFormalObject can project "
                "to a persisted effective record")
        out = dict(self.typed_body)
        if include_record_kind:
            out["record_kind"] = self.object_kind
        if self.object_kind in HEADER_CARRYING_OBJECT_KINDS:
            out.update(self.record_header.to_json_dict())
        return out

    @classmethod
    def from_effective_record(
        cls, record: Mapping[str, Any], *,
        object_kind: str,
        domain: str | SnapshotDomain,
        object_key: ObjectKey,
    ) -> "TypedFormalObject":
        """Reconstruct an EFFECTIVE_FORM TypedFormalObject from a flat
        persisted record dict carrying the 14-field header."""
        header = extract_record_header(
            record, object_kind=object_kind, domain=domain)
        body = strip_record_header(record)
        body.pop("record_kind", None)
        return cls(
            object_kind=object_kind,
            lifecycle_form="EFFECTIVE_FORM",
            domain=domain,
            object_key=object_key,
            typed_body=tuple(sorted(
                body.items(), key=lambda kv: kv[0].encode("utf-8"))),
            record_header=header,
        )


# ---------------------------------------------------------------------------
# SS2.1 / Contract SS4.5 / Appendix B.1.1 UB-13 Consumption Propagation
#
# Trigger closed set:
#   CMD_TIME_REQUIRED_KINDS = {
#       ROLE_TENURE, POOL_QUALIFICATION_RECORD,
#       FADE_CONFIRMATION_EVENT, LIVE_EXIT_EVENT,
#   }
# Trigger predicate:
#   * ROLE_TENURE / POOL_QUALIFICATION_RECORD:
#       record_provenance_kind == "INITIALIZATION_BASELINE"
#       AND origin_cmd_applied_at is None
#   * FADE_CONFIRMATION_EVENT:
#       record_provenance_kind == "INITIALIZATION_BASELINE"
#       AND fade_confirmation_cmd_applied_at is None (or header CMD time None)
#   * LIVE_EXIT_EVENT:
#       record_provenance_kind == "INITIALIZATION_BASELINE"
#       AND live_exit_cmd_applied_at is None (or header CMD time None)
#
# Three-domain propagation equation (SS2.1 item 2 (a)-(c)):
#   (a) Rewrite coverage_items[k] -> UNKNOWN (reason_code =
#       "BASELINE_CMD_TIME_UNAVAILABLE") and append Diagnostic to both
#       read envelope and consumer DTO diagnostics.
#   (b) Per-domain projection:
#       - Role domains (M10/M11): slot -> IDENTITY_UNKNOWN; baseline records
#         never enter prior_formal_leaders / prior_formal_zhongjuns /
#         active_formal_roles.
#       - Pool domain (M11): qualification_key -> UNKNOWN; baseline records
#         never enter active_records.
#       - Fade domain (M11): latest cycle -> UNKNOWN and fade_state =
#         FADE_STATUS_UNKNOWN (never VERIFIED_ABSENT / LIVE_EXISTING).
#   (c) Recompute read_status from rewritten coverage_items:
#       - Remaining verified slot/item >= 1 -> PARTIAL (is_verified_legal_empty=None)
#       - Zero remaining verified slots/items -> UNKNOWN (records/entries=())
#       - K_ub13 empty and all coverage verified -> COMPLETE.
# ---------------------------------------------------------------------------

CMD_TIME_REQUIRED_KINDS: frozenset[str] = frozenset({
    "ROLE_TENURE",
    "POOL_QUALIFICATION_RECORD",
    "FADE_CONFIRMATION_EVENT",
    "LIVE_EXIT_EVENT",
})

UB13_BASELINE_REASON_CODE = "BASELINE_CMD_TIME_UNAVAILABLE"

UB13_PROPAGATION_DOMAINS: frozenset[str] = frozenset({
    "PRIOR_ROLE_T_MINUS_1",
    "SAME_DAY_ROLE_AS_OF_T",
    "ACTIVE_POOL_T_MINUS_1",
    "FORMAL_FADE_CMD",
})

COVERAGE_STATES: frozenset[str] = frozenset({
    "VERIFIED_PRESENT",
    "VERIFIED_ABSENT",
    "UNKNOWN",
})


@dataclass(frozen=True)
class CoverageItem:
    """SS2.2.1 per-object coverage verification item (closed 7-field shape)."""

    object_key: ObjectKey
    coverage_state: str
    source_snapshot_ref: str | None = None
    source_digest: str | None = None
    evidence_refs: tuple[str, ...] = ()
    reason_code: str | None = None
    observed_at: datetime | None = None

    _canonical_keys = (
        "object_key",
        "coverage_state",
        "source_snapshot_ref",
        "source_digest",
        "evidence_refs",
        "reason_code",
        "observed_at",
    )

    def __post_init__(self) -> None:
        if not isinstance(self.object_key, ObjectKey):
            raise CmdContractError(
                f"SS2.2.1:CoverageItem.object_key must be ObjectKey, "
                f"got {type(self.object_key).__name__}"
            )
        if self.coverage_state not in COVERAGE_STATES:
            raise CmdContractError(
                f"SS2.2.1:CoverageItem.coverage_state={self.coverage_state!r} "
                f"outside closed set {sorted(COVERAGE_STATES)}"
            )
        if not isinstance(self.evidence_refs, tuple) or any(
            type(x) is not str or not x.strip() for x in self.evidence_refs
        ):
            raise CmdContractError(
                "SS2.2.1:CoverageItem.evidence_refs must be a tuple of "
                "non-blank strings"
            )
        if self.observed_at is not None:
            _require_aware_datetime(self.observed_at, "observed_at")
        if self.coverage_state in ("VERIFIED_PRESENT", "VERIFIED_ABSENT"):
            if type(self.source_snapshot_ref) is not str or not self.source_snapshot_ref.strip():
                raise CmdContractError(
                    f"SS2.2.1:{self.coverage_state} requires non-blank "
                    "source_snapshot_ref"
                )
            if self.source_snapshot_ref.strip().lower() in {
                "latest", "current", "newest", "head", "default", "*",
            }:
                raise CmdContractError(
                    "SS2.2.1:source_snapshot_ref forbids implicit tokens"
                )
            require_sha256_hex(self.source_digest, "source_digest")
            if len(self.evidence_refs) < 1:
                raise CmdContractError(
                    f"SS2.2.1:{self.coverage_state} requires non-empty "
                    "evidence_refs"
                )
            if self.observed_at is None:
                raise CmdContractError(
                    f"SS2.2.1:{self.coverage_state} requires observed_at"
                )
        else:
            # UNKNOWN: must carry non-blank reason_code; never fabricate source
            if type(self.reason_code) is not str or not self.reason_code.strip():
                raise CmdContractError(
                    "SS2.2.1:UNKNOWN CoverageItem requires non-blank "
                    "reason_code"
                )
            if (
                self.source_snapshot_ref is not None
                or self.source_digest is not None
                or len(self.evidence_refs) > 0
            ):
                raise CmdContractError(
                    "SS2.2.1:UNKNOWN CoverageItem must not fabricate "
                    "source_snapshot_ref/source_digest/evidence_refs"
                )

    def to_json_dict(self) -> dict[str, Any]:
        dom = _domain_value(self.object_key.domain)
        return {
            "object_key": {
                "domain": dom,
                "components": list(self.object_key.parts),
            },
            "coverage_state": self.coverage_state,
            "source_snapshot_ref": self.source_snapshot_ref,
            "source_digest": self.source_digest,
            "evidence_refs": list(self.evidence_refs),
            "reason_code": self.reason_code,
            "observed_at": (
                self.observed_at.isoformat()
                if self.observed_at is not None
                else None
            ),
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, Any]) -> "CoverageItem":
        if isinstance(raw, cls):
            return raw
        if not isinstance(raw, Mapping):
            raise CmdContractError(
                f"SS2.2.1:CoverageItem expected mapping, got "
                f"{type(raw).__name__}"
            )
        okey_raw = raw.get("object_key")
        if isinstance(okey_raw, ObjectKey):
            okey = okey_raw
        elif isinstance(okey_raw, Mapping):
            dom_raw = okey_raw.get("domain")
            comps = okey_raw.get("components")
            if comps is None:
                comps = okey_raw.get("parts")
            if type(dom_raw) is not str or not dom_raw.strip() or not isinstance(
                comps, (list, tuple)
            ):
                raise CmdContractError(
                    f"SS2.2.1:malformed CoverageItem.object_key {okey_raw!r}"
                )
            okey = ObjectKey(dom_raw, tuple(str(c) for c in comps))
        else:
            raise CmdContractError(
                f"SS2.2.1:malformed CoverageItem.object_key {okey_raw!r}"
            )
        obs_raw = raw.get("observed_at")
        obs_dt = (
            None
            if obs_raw is None
            else _parse_aware_datetime_value(obs_raw, "observed_at")
        )
        ev_raw = raw.get("evidence_refs") or ()
        return cls(
            object_key=okey,
            coverage_state=str(raw.get("coverage_state")),
            source_snapshot_ref=raw.get("source_snapshot_ref"),
            source_digest=raw.get("source_digest"),
            evidence_refs=tuple(ev_raw),
            reason_code=raw.get("reason_code"),
            observed_at=obs_dt,
        )


def detect_formal_object_kind(
    record: Mapping[str, Any], *, domain: str | None = None
) -> str | None:
    """Identify the SS2.5-SS2.10 formal record/event kind of a mapping."""
    explicit = record.get("record_kind")
    if type(explicit) is str and explicit in FORMAL_OBJECT_BODY_KEYS:
        return explicit
    if "role_record_id" in record:
        return "ROLE_TENURE"
    if "role_change_event_id" in record:
        return "ROLE_CHANGE_EVENT"
    if "qualification_segment_id" in record and "pool_exit_event_id" not in record:
        return "POOL_QUALIFICATION_RECORD"
    if "pool_exit_event_id" in record:
        return "POOL_EXIT_EVENT"
    if "fade_event_id" in record:
        return "FADE_CONFIRMATION_EVENT"
    if "live_exit_event_id" in record:
        return "LIVE_EXIT_EVENT"
    if "annotation_id" in record:
        return "MAINLINE_ANNOTATION"
    if "scope_version" in record and "member_stock_ids" in record:
        return "SCOPE_RECORD"
    if "canonical_subject_key" in record and "mainline_id" in record:
        return "REGISTRY_RECORD"
    if domain == "PRIOR_ROLE_T_MINUS_1":
        return "ROLE_TENURE"
    if domain == "ACTIVE_POOL_T_MINUS_1":
        return "POOL_QUALIFICATION_RECORD"
    return None


def extract_record_object_key_parts(
    domain: str, record: Mapping[str, Any]
) -> tuple[str, ...]:
    """Extract SS2.2.0 canonical ObjectKey components for a formal record."""
    dom = _domain_value(domain)
    if dom in ("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"):
        return (str(record["mainline_id"]),)
    if dom in ("PRIOR_ROLE_T_MINUS_1", "SAME_DAY_ROLE_AS_OF_T"):
        return (
            str(record["mainline_id"]),
            str(record["identity_cycle_id"]),
            str(record["role_type"]),
        )
    if dom in ("ACTIVE_POOL_T_MINUS_1", "OBSERVATION_POOL_T_MINUS_1"):
        qkey = record.get("qualification_key")
        if isinstance(qkey, Mapping):
            return (
                str(qkey["stock_id"]),
                str(qkey["domain_type"]),
                str(qkey["domain_id"]),
                str(qkey["path_id"]),
            )
        if isinstance(qkey, (list, tuple)) and len(qkey) == 4:
            return tuple(str(x) for x in qkey)
        raise CmdContractError(
            f"SS2.2.0:malformed pool qualification_key {qkey!r}"
        )
    if dom in ("FORMAL_FADE_CMD", "FORMAL_ANNOTATION"):
        return (str(record["mainline_id"]), str(record["identity_cycle_id"]))
    raise CmdContractError(f"SS2.2.0:unsupported snapshot domain {dom!r}")


def is_ub13_baseline_record(
    record: Mapping[str, Any],
    *,
    object_kind: str | None = None,
    domain: str | None = None,
) -> bool:
    """SS2.1 / Contract SS4.5 UB-13 trigger predicate.

    Closed trigger set:
      CmdTimeRequiredKinds = {
          ROLE_TENURE, POOL_QUALIFICATION_RECORD,
          FADE_CONFIRMATION_EVENT, LIVE_EXIT_EVENT,
      }
    Predicate:
      * ROLE_TENURE / POOL_QUALIFICATION_RECORD:
          record_provenance_kind == "INITIALIZATION_BASELINE"
          AND origin_cmd_applied_at is None
      * FADE_CONFIRMATION_EVENT:
          record_provenance_kind == "INITIALIZATION_BASELINE"
          AND fade_confirmation_cmd_applied_at is None (or header CMD time None)
      * LIVE_EXIT_EVENT:
          record_provenance_kind == "INITIALIZATION_BASELINE"
          AND live_exit_cmd_applied_at is None (or header CMD time None)

    Non-time-required kinds (REGISTRY_RECORD, SCOPE_RECORD, MAINLINE_ANNOTATION)
    always return False so baseline LiveScopeEntryView projects normally.
    CMD records with missing timestamps also return False (they remain hard
    structural violations, never masked as UB-13 UNKNOWN).
    """
    if not isinstance(record, Mapping):
        return False
    kind = object_kind or detect_formal_object_kind(record, domain=domain)
    if kind not in CMD_TIME_REQUIRED_KINDS:
        return False
    if record.get("record_provenance_kind") != "INITIALIZATION_BASELINE":
        return False
    if kind in ("ROLE_TENURE", "POOL_QUALIFICATION_RECORD"):
        return record.get("origin_cmd_applied_at") is None
    if kind == "FADE_CONFIRMATION_EVENT":
        if "fade_confirmation_cmd_applied_at" in record:
            return record["fade_confirmation_cmd_applied_at"] is None
        return (
            record.get("origin_cmd_applied_at") is None
            and record.get("cmd_applied_at") is None
        )
    if kind == "LIVE_EXIT_EVENT":
        if "live_exit_cmd_applied_at" in record:
            return record["live_exit_cmd_applied_at"] is None
        return (
            record.get("origin_cmd_applied_at") is None
            and record.get("cmd_applied_at") is None
        )
    return False


def recompute_ub13_read_status(
    coverage_items: tuple[CoverageItem, ...],
    *,
    enumeration_status: str = "VERIFIED",
) -> tuple[ArtifactStatus, str, bool | None, SnapshotEmptyKind | None]:
    """SS2.1 (c) & SS9.12.1 deterministic read_status recomputation.

    Returns ``(read_status, coverage_status, is_verified_legal_empty, empty_kind)``.
    """
    if enumeration_status not in ("VERIFIED", "UNKNOWN"):
        raise CmdContractError(
            f"SS2.2.2:invalid enumeration_status {enumeration_status!r}"
        )
    verified_present = 0
    verified_absent = 0
    unknown_count = 0
    for item in coverage_items:
        if item.coverage_state == "VERIFIED_PRESENT":
            verified_present += 1
        elif item.coverage_state == "VERIFIED_ABSENT":
            verified_absent += 1
        elif item.coverage_state == "UNKNOWN":
            unknown_count += 1
        else:
            raise CmdContractError(
                f"SS2.2.1:invalid coverage_state {item.coverage_state!r}"
            )
    verified_total = verified_present + verified_absent
    if enumeration_status == "VERIFIED" and unknown_count == 0:
        legal_empty = verified_present == 0
        empty_kind = (
            SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY
            if legal_empty
            else SnapshotEmptyKind.NON_EMPTY
        )
        return ArtifactStatus.COMPLETE, "VERIFIED", legal_empty, empty_kind
    if verified_total > 0:
        return ArtifactStatus.PARTIAL, "UNKNOWN", None, None
    return ArtifactStatus.UNKNOWN, "UNKNOWN", None, None


@dataclass(frozen=True)
class Ub13PropagationResult:
    """Output of the SS2.1 three-domain UB-13 propagation equation."""

    snapshot_domain: str
    read_status: ArtifactStatus
    coverage_status: str
    is_verified_legal_empty: bool | None
    empty_kind: SnapshotEmptyKind | None
    records: tuple[Any, ...]
    historical_records: tuple[Any, ...]
    coverage_items: tuple[CoverageItem, ...]
    ub13_keys: frozenset[tuple[str, ...]]
    diagnostics: tuple[Diagnostic, ...]


def apply_ub13_propagation(
    snapshot_domain: str | SnapshotDomain,
    *,
    records: tuple[Any, ...] = (),
    historical_records: tuple[Any, ...] = (),
    coverage_items: tuple[Any, ...] = (),
    enumeration_status: str = "VERIFIED",
    diagnostics: tuple[Diagnostic, ...] = (),
) -> Ub13PropagationResult:
    """Apply the SS2.1 UB-13 three-domain propagation equation (a)-(c).

    * For domains outside ``UB13_PROPAGATION_DOMAINS`` (e.g.
      ``REGISTRY_LIVE_IDENTITY``, ``LIVE_SCOPE``, ``FORMAL_ANNOTATION``),
      no record triggers UB-13; verified baseline records project normally.
    * For role / pool / fade domains:
      (a) Rewrites every ``k in K_ub13`` in ``coverage_items`` to
          ``UNKNOWN`` with ``reason_code="BASELINE_CMD_TIME_UNAVAILABLE"``
          and appends ``Diagnostic(code="BASELINE_CMD_TIME_UNAVAILABLE", ...)``.
      (b) Excludes every UB-13 baseline record (and any record sharing a key
          in ``K_ub13``) from ``records`` and ``historical_records`` so no
          baseline record enters active role/pool sets and fade projects to
          ``FADE_STATUS_UNKNOWN`` (never ``VERIFIED_ABSENT`` / ``LIVE_EXISTING``).
      (c) Recomputes ``read_status`` via ``recompute_ub13_read_status``:
          ``PARTIAL`` if >=1 verified slot/item remains, ``UNKNOWN`` with
          empty ``records``/``historical_records`` if zero verified remain,
          and ``COMPLETE`` only when ``K_ub13`` is empty and coverage is
          fully verified.
    """
    dom = _domain_value(snapshot_domain)
    parsed_items: list[CoverageItem] = [
        CoverageItem.from_mapping(ci) for ci in coverage_items
    ]
    out_diags: list[Diagnostic] = list(diagnostics)

    if dom not in UB13_PROPAGATION_DOMAINS:
        read_status, cov_status, legal_empty, empty_kind = (
            recompute_ub13_read_status(
                tuple(parsed_items), enumeration_status=enumeration_status
            )
        )
        out_records = tuple(records) if read_status is not ArtifactStatus.UNKNOWN else ()
        out_hist = (
            tuple(historical_records)
            if read_status is not ArtifactStatus.UNKNOWN
            else ()
        )
        if read_status is ArtifactStatus.COMPLETE:
            legal_empty = len(out_records) == 0
            empty_kind = (
                SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY
                if legal_empty
                else SnapshotEmptyKind.NON_EMPTY
            )
        return Ub13PropagationResult(
            snapshot_domain=dom,
            read_status=read_status,
            coverage_status=cov_status,
            is_verified_legal_empty=legal_empty,
            empty_kind=empty_kind,
            records=out_records,
            historical_records=out_hist,
            coverage_items=tuple(parsed_items),
            ub13_keys=frozenset(),
            diagnostics=tuple(out_diags),
        )

    ub13_keys: set[tuple[str, ...]] = set()
    for rec in (*records, *historical_records):
        if is_ub13_baseline_record(rec, domain=dom):
            ub13_keys.add(extract_record_object_key_parts(dom, rec))
    for ci in parsed_items:
        if (
            ci.coverage_state == "UNKNOWN"
            and ci.reason_code == UB13_BASELINE_REASON_CODE
        ):
            ub13_keys.add(tuple(str(p) for p in ci.object_key.parts))

    # (a) Rewrite coverage_items for all k in K_ub13
    rewritten_items: list[CoverageItem] = []
    seen_keys: set[tuple[str, ...]] = set()
    for ci in parsed_items:
        parts = tuple(str(p) for p in ci.object_key.parts)
        seen_keys.add(parts)
        if parts in ub13_keys:
            rewritten_items.append(
                CoverageItem(
                    object_key=ci.object_key,
                    coverage_state="UNKNOWN",
                    source_snapshot_ref=None,
                    source_digest=None,
                    evidence_refs=(),
                    reason_code=UB13_BASELINE_REASON_CODE,
                    observed_at=None,
                )
            )
        else:
            rewritten_items.append(ci)

    for missing_k in sorted(ub13_keys - seen_keys):
        rewritten_items.append(
            CoverageItem(
                object_key=ObjectKey(dom, missing_k),
                coverage_state="UNKNOWN",
                source_snapshot_ref=None,
                source_digest=None,
                evidence_refs=(),
                reason_code=UB13_BASELINE_REASON_CODE,
                observed_at=None,
            )
        )
    rewritten_items.sort(
        key=lambda item: canonical_encode(tuple(item.object_key.parts))
    )
    final_items = tuple(rewritten_items)

    # Append Diagnostic(code="BASELINE_CMD_TIME_UNAVAILABLE", ...) per k
    existing_ub13_diag_keys = {
        tuple(d.key)
        for d in out_diags
        if d.code == UB13_BASELINE_REASON_CODE
    }
    for k in sorted(ub13_keys):
        dkey = (dom, *k)
        if dkey not in existing_ub13_diag_keys and k not in existing_ub13_diag_keys:
            out_diags.append(
                Diagnostic(
                    code=UB13_BASELINE_REASON_CODE,
                    field="coverage_items",
                    key=dkey,
                    message=(
                        f"UB-13: INITIALIZATION_BASELINE record in {dom} for "
                        f"subject_ref={k!r} has no CMD applied timestamp; "
                        "coverage rewritten to UNKNOWN (never VERIFIED_ABSENT)."
                    ),
                )
            )
            existing_ub13_diag_keys.add(dkey)

    # (b) Strip baseline/UB-13 records from records and historical_records
    kept_records = tuple(
        rec
        for rec in records
        if not is_ub13_baseline_record(rec, domain=dom)
        and extract_record_object_key_parts(dom, rec) not in ub13_keys
    )
    kept_hist = tuple(
        rec
        for rec in historical_records
        if not is_ub13_baseline_record(rec, domain=dom)
        and extract_record_object_key_parts(dom, rec) not in ub13_keys
    )

    # (c) Recompute read_status from rewritten coverage_items
    read_status, cov_status, legal_empty, empty_kind = (
        recompute_ub13_read_status(
            final_items, enumeration_status=enumeration_status
        )
    )
    if read_status is ArtifactStatus.UNKNOWN:
        kept_records = ()
        kept_hist = ()
        legal_empty = None
        empty_kind = None
    elif read_status is ArtifactStatus.PARTIAL:
        legal_empty = None
        empty_kind = None
    else:
        legal_empty = len(kept_records) == 0
        empty_kind = (
            SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY
            if legal_empty
            else SnapshotEmptyKind.NON_EMPTY
        )

    return Ub13PropagationResult(
        snapshot_domain=dom,
        read_status=read_status,
        coverage_status=cov_status,
        is_verified_legal_empty=legal_empty,
        empty_kind=empty_kind,
        records=kept_records,
        historical_records=kept_hist,
        coverage_items=final_items,
        ub13_keys=frozenset(ub13_keys),
        diagnostics=tuple(out_diags),
    )
