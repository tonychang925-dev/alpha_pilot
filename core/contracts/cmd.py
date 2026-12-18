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
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping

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

PROPOSAL_SOURCE_KINDS = frozenset({"SYSTEM", "MANUAL", "DERIVATION"})

# SS3.5 closed proposal-source mapping (proposal_kind -> command_kind).
PROPOSAL_SOURCE_MAP = {
    "M08_REVIEW_QUEUE": "ESTABLISH_MAINLINE",
    "M08_REVIEW_QUEUE_RESTART": "RESTART_MAINLINE",
    "M09_R1_EXIT_SIGNAL": "EXIT_LIVE",
    "M10_ROLE_CANDIDATE": "APPOINT_ROLE",
    "MANUAL_PROPOSAL": None,  # six kinds, see MANUAL_PROPOSAL_KINDS
    "M11_ADMISSION": "ADMIT_POOL_QUALIFICATION",
    "M11_EXIT": "EXIT_POOL_QUALIFICATION",
    "OP_CORRECTION": "CORRECT_FORMAL_HISTORY",
}

# SS3.5.1 manual proposal allowed command kinds (exactly six).
MANUAL_PROPOSAL_KINDS = frozenset({
    "APPOINT_ROLE", "REPLACE_ROLE", "REVOKE_ROLE", "NORMAL_END_ROLE",
    "CONFIRM_FADE", "ANNOTATE_MAINLINE",
})

PRINCIPAL_KINDS = frozenset({
    "SYSTEM_PROPOSAL_PRODUCER", "MANUAL_PROPOSER", "AI_OP",
    "CMD_DRAFT_BUILDER", "ANALYST_REVIEWER", "OWNER_APPROVER",
    "CMD_EXECUTOR", "CMD_IDENTITY_REGISTRAR", "CMD_RUN_AUTHORIZER",
    "CMD_INITIALIZATION_AUTHORIZER", "CMD_FAILURE_AUDITOR",
    "CMD_STOP_CONTROLLER", "M12_CONSUMER_READER", "RW_OBSERVATION_PRODUCER",
    "TEMP_ASSET_ASSEMBLER", "HUMAN_OWNER",
})

REVIEW_DECISIONS = frozenset({"CONFIRMED", "REJECTED"})
APPROVAL_DECISIONS = frozenset({"APPROVED", "NOT_APPROVED"})
DECISION_KINDS = frozenset({"APPROVED", "NOT_APPROVED", "WITHDRAWN"})

# SS10.7 derived queue states (eleven values).
QUEUE_DERIVED_STATES = frozenset({
    "PENDING_REVIEW", "REVIEW_CONFIRMED", "HELD_FOR_REVIEW", "ENQUEUED_HELD",
    "ENQUEUED_PENDING", "ANALYST_REJECTED", "OWNER_NOT_APPROVED",
    "WITHDRAWN", "OWNER_APPROVED", "COMMAND_APPLIED",
    "COMMAND_BLOCKED_TERMINAL",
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

# SS10.6.1 / SS10.6 queue event kinds (thirteen values).
QUEUE_EVENT_KINDS = frozenset({
    "ENQUEUED_PENDING", "ENQUEUED_HELD", "ANALYST_CONFIRMED",
    "ANALYST_REJECTED", "HELD_RELEASED_TO_PENDING",
    "HELD_RELEASED_TO_CONFIRMED", "SELECTION_NOT_SELECTED",
    "OWNER_APPROVED", "OWNER_NOT_APPROVED", "OWNER_WITHDRAWN",
    "COMMAND_APPLIED", "COMMAND_BLOCKED_TERMINAL", "CAS_CONFLICT_REQUEUE",
})

# SS3.9.1 command persistent states derived from (queue, draft, approval,
# attempt) -- the draft/approval/attempt projections are tracked by the
# ledger service; the queue projection states are QUEUE_DERIVED_STATES.
ATTEMPT_STATES = frozenset({
    "APPLYING", "COMMIT_UNKNOWN", "COMMITTED_APPLIED",
    "ROLLED_BACK_BLOCKED", "ROLLED_BACK_NO_ATTEMPT_RECORDED",
})
ATTEMPT_KINDS = frozenset({"EXECUTION", "PRODUCTION"})
FAILURE_OUTCOMES = frozenset({"BLOCKED", "FAILED"})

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

    def __post_init__(self):
        _closed(self.producer_module_or_source,
                frozenset({"M08", "M09", "M10", "M11", "MANUAL_PROPOSER"}),
                "producer_module_or_source")
        if not self.proposal_id or not self.pinned_version_ref:
            raise CmdContractError("ExactProposalKey fields must be non-empty")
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
                need("role_type"), parts.get("previous_tenure_id"), command_kind)
    if command_kind in ("REPLACE_ROLE", "REVOKE_ROLE", "NORMAL_END_ROLE"):
        return (need("mainline_id"), need("identity_cycle_id"),
                need("role_type"), need("target_tenure_id"), command_kind)
    if command_kind == "ADMIT_POOL_QUALIFICATION":
        return (need("qualification_key"),
                parts.get("previous_qualification_segment_id"), command_kind)
    if command_kind == "EXIT_POOL_QUALIFICATION":
        return (need("qualification_key"),
                need("target_qualification_segment_id"), command_kind)
    if command_kind == "CORRECT_FORMAL_HISTORY":
        if "original_effect_target_ref" in parts:
            return (need("original_effect_target_ref"),
                    tuple(sorted(set(need("group_member_subject_keys")))),
                    command_kind)
        return (need("target_object_kind"), need("target_object_key"),
                need("original_record_ref"), need("correction_kind"),
                parts.get("previous_correction_ref"), command_kind)
    raise CmdContractError(f"no ReviewSubjectKey shape for {command_kind}")


def subject_key_digest(key: tuple) -> str:
    """SHA-256 over the canonical encoding of a subject key tuple."""
    return sha256_hex(canonical_encode(tuple(key)))


# ---------------------------------------------------------------------------
# SS5.4 three-column derivation -- permanently blocked commands only.
# The remaining twelve kinds' write sets are domain-adapter material
# (slice 2); asking for them here is an explicit not-covered rejection,
# never an invented row.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Section54Shape:
    affected_domains: tuple
    ledger_write_domains: tuple
    produced_snapshot_domains: tuple


def derive_section54(command_kind: str, target_domain: SnapshotDomain) -> Section54Shape:
    _closed(command_kind, COMMAND_KINDS, "command_kind")
    if command_kind in PERMANENTLY_BLOCKED_KINDS:
        # CHANGE_SCOPE: no draft-registration fractal; REVOKE_MAINLINE /
        # DELIST_MAINLINE probe form and rejected-final form share the same
        # fixed shape (SS5.4): affected=(target_domain,), ledger=(),
        # produced=().
        return Section54Shape((target_domain,), (), ())
    raise CmdContractError(
        f"SS5.4 row for {command_kind} is domain-adapter material (slice 2), "
        "not registered in the slice-1 skeleton"
    )


# ---------------------------------------------------------------------------
# SS3.13 execution idempotency key and SS5.3 CAS predicate (pure parts).
# ---------------------------------------------------------------------------


def execution_idempotency_key(command_id: str, command_digest: str,
                              binding_digest: str) -> str:
    require_sha256_hex(command_digest, "command_digest")
    require_sha256_hex(binding_digest, "binding_digest")
    payload = (
        _encode_str("CMD_EXECUTION_IDEMPOTENCY_V1")
        + _encode_str(command_id)
        + _encode_str(command_digest)
        + _encode_str(binding_digest)
    )
    return sha256_hex(_frame(_TAG_TUPLE, payload))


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
