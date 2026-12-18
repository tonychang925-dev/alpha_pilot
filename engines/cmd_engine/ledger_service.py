"""CMD slice-1 four-stage chain service (proposal / review / approval /
effect skeleton) over the isolated ledger store.

依据: AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1 (frozen 5ef924b0) SS3.1/SS3.3/
SS3.4/SS3.5/SS3.6/SS3.9/SS3.10/SS3.13/SS4.5/SS5.3/SS5.4/SS5.5/SS7.3/
SS8.2/SS10.x and AP-PHASE1A-CMD-CONTRACT-v0.1 (906332aa).

PM pre-review 7834003580 (M1-M8) repair pass, 2026-12-18:
- Every entry verifies the actor against TrustedIdentityRegistration
  first (a forged dict cannot impersonate a registered identity, M8).
- Proposal registration resolves the SS3.5 source map mechanically and
  rejects unlisted combinations; CHANGE_SCOPE has no proposal /
  enqueue / draft path at all (UB-09), and the REVOKE_MAINLINE /
  DELIST_MAINLINE probe drafts are refused at review-confirm, approve
  (both decisions) and execute -- the four frozen entries -- without
  ever writing an OwnerApprovalRecord (M1/M2).
- draft_digest IS the 27-key CMD-COMMAND-DIGEST-v1 command_digest
  (SS3.1.1); submission idempotency is keyed by
  (submitter_principal_id, submission_idempotency_key) (M3).
- Execution follows the SS4.5 / SS3.13 order: identity -> foreign-digest
  refusal -> terminal / APPLIED short-circuit -> COMMIT_UNKNOWN /
  APPLYING residue forces SS7.11 reconciliation (no new attempt) ->
  queue-state re-check on the new-write path only -> digest equality ->
  CAS predicate with guard domains mechanically derived from the draft
  (no caller-supplied guard set exists).  There is no domain-executor
  callback: slice 1 has no executor and the write-set stage fails
  closed before any attempt is registered (M4/M6).
- Deterministic rejections are finalised by CMD_FAILURE_AUDITOR in one
  transaction under the SS5.5 environment single lock: failure audit ->
  attempt result event -> COMMAND_BLOCKED_TERMINAL queue event (M6).
- ESTABLISH_MAINLINE / RESTART_MAINLINE approval and execution are
  hard-gated until the slice-2 Root grid lands (issue #15 ruling,
  self-report item 2).
- Group drafts are not constructible in slice 1 (SS3.2 assembly is a
  later slice): any group-shaped draft field fails closed at draft
  registration, so a half-built group can never reach approval (M8).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from core.contracts.cmd import (
    APPROVAL_DECISIONS,
    APPROVAL_PURPOSE_KINDS,
    AUDIT_ATTEMPT_KINDS,
    COMMAND_KINDS,
    DECISION_KINDS,
    ESTABLISH_RESTART_GATE,
    FAILURE_CLASSES,
    FAILURE_OUTCOMES,
    MANUAL_PROPOSAL_KINDS,
    PERMANENTLY_BLOCKED_KINDS,
    PRINCIPAL_KINDS,
    PROPOSAL_SOURCE_KINDS,
    QUEUE_EVENT_KINDS,
    REVIEW_DECISIONS,
    REVIEW_MODES,
    SLICE2_ROOT_GRID_LANDED,
    CmdContractError,
    EnvironmentBinding,
    ExactProposalKey,
    canonical_encode,
    derive_conflict_domains,
    derive_section54_row,
    digest_of,
    environment_lock_key,
    execution_idempotency_key,
    has_newer_conflicting_command,
    primary_held_diagnostic,
    require_sha256_hex,
    resolve_proposal_source,
    review_subject_key,
    sha256_hex,
    subject_key_digest,
    _closed,
    _domain_value,
)
from source_adapters.market.cmd_postgres import CmdLedgerStore

_POOL_KINDS = frozenset({
    "ADMIT_POOL_QUALIFICATION", "EXIT_POOL_QUALIFICATION",
})
_PROBE_KINDS = frozenset({"REVOKE_MAINLINE", "DELIST_MAINLINE"})
_GATED_KINDS = frozenset({"ESTABLISH_MAINLINE", "RESTART_MAINLINE"})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


class CmdChainService:
    def __init__(self, store: CmdLedgerStore, binding: EnvironmentBinding):
        self._store = store
        self._binding = binding

    # -- identity (SS4.2 / SS4.5 step 1) ------------------------------------

    def _verify(self, actor: dict, expected_kind: str) -> dict:
        """Verify an actor dict against the identity registry (M8).

        The dict must name a registered (principal_id, principal_kind)
        whose registration id matches the dict's claimed
        identity_registration_id exactly; anything else -- including a
        hand-built dict reusing a real principal_id -- is rejected
        before any state is read or written.
        """
        if not isinstance(actor, dict):
            raise CmdContractError("actor must be a registered identity row")
        principal_id = actor.get("principal_id")
        principal_kind = actor.get("principal_kind")
        claimed_ref = actor.get("identity_registration_id")
        if not principal_id or not principal_kind or not claimed_ref:
            raise CmdContractError(
                "actor is missing principal_id / principal_kind / "
                "identity_registration_id; unverified actors are rejected")
        row = self.verify_identity(
            principal_id=principal_id, principal_kind=principal_kind,
            environment_scope=self._binding.binding_digest)
        if row["identity_registration_id"] != claimed_ref:
            raise CmdContractError(
                "actor identity_registration_id does not match the "
                "registered identity; forged actor dict rejected (SS4.5)")
        if principal_kind != expected_kind:
            raise CmdContractError(
                f"entry requires {expected_kind}, got {principal_kind}")
        return row

    def register_identity(self, *, principal_id: str, principal_kind: str,
                          environment_scope: str, db_role_name: str,
                          credential_binding_ref: str,
                          identity_provider_ref: str,
                          allowed_formal_history_domains: tuple = ()) -> dict:
        _closed(principal_kind, PRINCIPAL_KINDS, "principal_kind")
        existing = self._store.fetch_one(
            "trusted_identity_registration",
            {"principal_id": principal_id,
             "environment_scope": environment_scope,
             "db_role_name": db_role_name},
        )
        if existing is not None:
            if existing["principal_kind"] != principal_kind:
                raise CmdContractError(
                    "identity registration key reused with a different kind")
            return existing
        fields = {
            "allowed_formal_history_domains": tuple(allowed_formal_history_domains),
            "credential_binding_ref": credential_binding_ref,
            "db_role_name": db_role_name,
            "environment_scope": environment_scope,
            "identity_provider_ref": identity_provider_ref,
            "identity_registration_id": _uid("idir"),
            "principal_id": principal_id,
            "principal_kind": principal_kind,
            "verified_at": _now(),
        }
        digest = digest_of("TrustedIdentityRegistration", fields)
        row = dict(fields)
        row["allowed_formal_history_domains"] = [
            d.value for d in allowed_formal_history_domains
        ]
        row["registration_digest"] = digest
        self._store.insert_row("trusted_identity_registration", row)
        return row

    def verify_identity(self, *, principal_id: str, principal_kind: str,
                        environment_scope: str) -> dict:
        _closed(principal_kind, PRINCIPAL_KINDS, "principal_kind")
        row = self._store.fetch_one(
            "trusted_identity_registration",
            {"principal_id": principal_id, "principal_kind": principal_kind,
             "environment_scope": environment_scope},
        )
        if row is None:
            raise CmdContractError(
                f"identity not registered: {principal_id}/{principal_kind}"
            )
        revoked = self._store.fetch_rows(
            "identity_revocation_event",
            {"identity_registration_id": row["identity_registration_id"]},
        )
        if revoked:
            raise CmdContractError(
                f"identity revoked: {row['identity_registration_id']}"
            )
        return row

    def revoke_identity(self, *, identity_registration_id: str,
                        revoker: dict) -> dict:
        revoker = self._verify(revoker, "CMD_IDENTITY_REGISTRAR")
        fields = {
            "revocation_event_id": _uid("irev"),
            "identity_registration_id": identity_registration_id,
            "revoked_at": _now(),
            "revoker_principal_id": revoker["principal_id"],
            "revoker_principal_kind": revoker["principal_kind"],
            "revoker_verified_identity_ref": revoker["identity_registration_id"],
        }
        fields["event_digest"] = sha256_hex(canonical_encode(
            tuple(sorted(fields.items()))))
        self._store.insert_row("identity_revocation_event", fields)
        return fields

    # -- stage 1: proposal registration (SS3.5 / SS4.4.1 / SS10.2) ----------

    def register_proposal(self, *, exact_key: ExactProposalKey,
                          proposal_kind: str, proposal_source_kind: str,
                          proposal_version: int, proposal_digest: str,
                          producer_module: str, producer: dict,
                          original_trade_date=None,
                          target_identity_key: str | None = None,
                          identity_classification: str | None = None,
                          recommendation_action: str | None = None,
                          qualification_domain: str | None = None) -> dict:
        _closed(proposal_source_kind, PROPOSAL_SOURCE_KINDS,
                "proposal_source_kind")
        expected_producer_kind = {
            "SYSTEM": "SYSTEM_PROPOSAL_PRODUCER",
            "MANUAL": "MANUAL_PROPOSER",
        }.get(proposal_source_kind)
        if expected_producer_kind is None:
            raise CmdContractError(
                "DERIVATION proposals are not a CMD command source in "
                "slice 1 (SS3.5); fail-closed")
        producer = self._verify(producer, expected_producer_kind)
        command_kind, blocked_reason = resolve_proposal_source(
            proposal_kind=proposal_kind,
            proposal_source_kind=proposal_source_kind,
            producer_module=producer_module,
            identity_classification=identity_classification,
            recommendation_action=recommendation_action,
            qualification_domain=qualification_domain)
        existing = self._store.fetch_one(
            "proposal_registration",
            {"environment_binding_digest": self._binding.binding_digest,
             "proposal_id": exact_key.proposal_id,
             "pinned_version_ref": exact_key.pinned_version_ref},
        )
        if existing is not None:
            if existing["proposal_digest"] != proposal_digest:
                raise CmdContractError(
                    "ExactProposalKey collision with different digest (SS10.2)"
                )
            return existing
        fields = {
            "environment_binding": self._binding,
            "exact_proposal_key": (
                exact_key.producer_module_or_source, exact_key.proposal_id,
                exact_key.pinned_version_ref,
            ),
            "original_trade_date": original_trade_date,
            "pinned_version_ref": exact_key.pinned_version_ref,
            "producer_module": producer_module,
            "producer_principal_id": producer["principal_id"],
            "producer_principal_kind": producer["principal_kind"],
            "producer_verified_identity_ref": producer["identity_registration_id"],
            "proposal_digest": proposal_digest,
            "proposal_id": exact_key.proposal_id,
            "proposal_kind": proposal_kind,
            "proposal_source_kind": proposal_source_kind,
            "proposal_version": proposal_version,
            "registered_at": _now(),
            "registration_id": _uid("preg"),
            "target_identity_key": target_identity_key,
        }
        digest = digest_of("ProposalRegistration", fields)
        row = {
            "registration_id": fields["registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "exact_proposal_key": {
                "producer_module_or_source": exact_key.producer_module_or_source,
                "proposal_id": exact_key.proposal_id,
                "pinned_version_ref": exact_key.pinned_version_ref,
            },
            "proposal_id": exact_key.proposal_id,
            "proposal_kind": proposal_kind,
            "proposal_source_kind": proposal_source_kind,
            "proposal_version": proposal_version,
            "proposal_digest": proposal_digest,
            "pinned_version_ref": exact_key.pinned_version_ref,
            "producer_module": producer_module,
            "producer_principal_id": producer["principal_id"],
            "producer_principal_kind": producer["principal_kind"],
            "producer_verified_identity_ref": producer["identity_registration_id"],
            "original_trade_date": original_trade_date,
            "target_identity_key": target_identity_key,
            "resolved_command_kind": command_kind,
            "source_blocked_reason": blocked_reason,
            "registered_at": fields["registered_at"],
            "registration_digest": digest,
        }
        self._store.insert_row("proposal_registration", row)
        return row

    def register_manual_proposal(self, *, command_kind: str, proposer: dict,
                                 physical_subject_ref: str,
                                 payload: dict, payload_digest: str) -> dict:
        proposer = self._verify(proposer, "MANUAL_PROPOSER")
        if command_kind not in MANUAL_PROPOSAL_KINDS:
            raise CmdContractError(
                f"MANUAL_PROPOSAL does not allow {command_kind} (SS3.5.1); "
                f"the closed licence is {sorted(MANUAL_PROPOSAL_KINDS)}"
            )
        require_sha256_hex(payload_digest, "payload_digest")
        row = {
            "manual_proposal_id": _uid("mprop"),
            "environment_binding_digest": self._binding.binding_digest,
            "command_kind": command_kind,
            "proposer_principal_id": proposer["principal_id"],
            "proposer_principal_kind": proposer["principal_kind"],
            "proposer_verified_identity_ref": proposer["identity_registration_id"],
            "physical_subject_ref": physical_subject_ref,
            "payload": payload,
            "payload_digest": payload_digest,
            "created_at": _now(),
        }
        self._store.insert_row("manual_proposal", row)
        return row

    def _proposal_for(self, proposal_ref: str) -> dict:
        proposal = self._store.fetch_one(
            "proposal_registration", {"registration_id": proposal_ref})
        if proposal is None:
            raise CmdContractError(f"unknown proposal {proposal_ref}")
        if proposal["environment_binding_digest"] != \
                self._binding.binding_digest:
            raise CmdContractError(
                "proposal belongs to a different environment binding")
        return proposal

    # -- stage 1b: enqueue (SS10.1 / SS10.3 / SS10.6 / SS10.7.1 subset) -----

    def _queue_event(self, *, queue_version_id: str, theme_id: str | None,
                     event_kind: str, actor: dict,
                     held_diagnostics: tuple = (),
                     linked_record_kind: str | None = None,
                     linked_record_ref: str | None = None,
                     prior_queue_version_id: str | None = None,
                     requeue_reason: str | None = None) -> dict:
        _closed(event_kind, QUEUE_EVENT_KINDS, "event_kind")
        fields = {
            "event_id": _uid("qev"),
            "environment_binding_digest": self._binding.binding_digest,
            "queue_version_id": queue_version_id,
            "theme_id": theme_id,
            "event_kind": event_kind,
            "actor_principal_id": actor["principal_id"],
            "actor_principal_kind": actor["principal_kind"],
            "actor_verified_identity_ref": actor["identity_registration_id"],
            "held_diagnostics": tuple(held_diagnostics),
            "linked_record_kind": linked_record_kind,
            "linked_record_ref": linked_record_ref,
            "prior_queue_version_id": prior_queue_version_id,
            "requeue_reason": requeue_reason,
            "occurred_at": _now(),
        }
        fields["event_digest"] = sha256_hex(canonical_encode(
            tuple(sorted((k, v) for k, v in fields.items()
                          if k != "event_digest"))))
        row = dict(fields)
        row["held_diagnostics"] = list(held_diagnostics)
        self._store.insert_row("queue_version_event", row)
        return fields

    def derive_queue_state(self, queue_version_id: str) -> tuple[str, str | None]:
        events = self._store.fetch_rows(
            "queue_version_event", {"queue_version_id": queue_version_id},
            order_by="seq",
        )
        if not events:
            raise CmdContractError(f"no queue events for {queue_version_id}")
        state = None
        held = None
        for event in events:
            kind = event["event_kind"]
            if kind == "ENQUEUED_PENDING":
                state, held = "PENDING_REVIEW", None
            elif kind == "ENQUEUED_HELD":
                state = "HELD_FOR_REVIEW"
                held = primary_held_diagnostic(event["held_diagnostics"])
            elif kind == "ANALYST_CONFIRMED":
                state, held = "REVIEW_CONFIRMED", None
            elif kind == "ANALYST_REJECTED":
                state, held = "ANALYST_REJECTED", None
            elif kind == "HELD_RELEASED_TO_PRIOR_STATE":
                # held_from_state is frozen to PENDING_REVIEW (SS10.7.1).
                state, held = "PENDING_REVIEW", None
            elif kind == "MARKED_NOT_SELECTED":
                state, held = "NOT_SELECTED", None
            elif kind in ("OWNER_APPROVED", "OWNER_APPROVED_DIRECT"):
                state, held = "OWNER_APPROVED", None
            elif kind == "OWNER_NOT_APPROVED":
                state, held = "OWNER_NOT_APPROVED", None
            elif kind == "WITHDRAWN":
                state, held = "WITHDRAWN", None
            elif kind == "COMMAND_APPLIED":
                state, held = "APPLIED", None
            elif kind == "COMMAND_BLOCKED_TERMINAL":
                state, held = "COMMAND_BLOCKED", None
            else:  # pragma: no cover - closed set guarded at write time
                raise CmdContractError(f"unknown queue event kind {kind}")
        return state, held

    def _bound_review_ref(self, queue_version_id: str) -> str | None:
        """The unique effective review_id for a queue version (SS3.6)."""
        events = self._store.fetch_rows(
            "queue_version_event",
            {"queue_version_id": queue_version_id,
             "event_kind": "ANALYST_CONFIRMED"})
        if not events:
            return None
        return events[-1]["linked_record_ref"]

    def _latest_queue_version(self, proposal_ref: str,
                              proposal_version: int) -> dict:
        rows = self._store.fetch_rows(
            "queue_version_registration",
            {"proposal_ref": proposal_ref,
             "proposal_version": proposal_version},
            order_by="queue_generation")
        if not rows:
            raise CmdContractError(
                f"no queue version for {proposal_ref} v{proposal_version}")
        return rows[-1]

    def enqueue(self, *, command_kind: str, proposal_ref: str,
                proposal_version: int, proposal_digest: str, actor: dict,
                root_identity_refs: tuple = (),
                subject_key_parts: dict | None = None) -> dict:
        actor = self._verify(actor, "CMD_DRAFT_BUILDER")
        _closed(command_kind, COMMAND_KINDS, "command_kind")
        if command_kind == "CHANGE_SCOPE":
            raise CmdContractError(
                "CHANGE_SCOPE has no enqueue path (UB-09, SS3.5); "
                "fail-closed")
        proposal = self._proposal_for(proposal_ref)
        if proposal["resolved_command_kind"] != command_kind:
            raise CmdContractError(
                f"SS3.5 resolves proposal {proposal_ref} to "
                f"{proposal['resolved_command_kind']}, not {command_kind}")
        if proposal["source_blocked_reason"]:
            raise CmdContractError(
                f"proposal {proposal_ref} is source-blocked: "
                f"{proposal['source_blocked_reason']}")
        if proposal["proposal_digest"] != proposal_digest or \
                int(proposal["proposal_version"]) != int(proposal_version):
            raise CmdContractError(
                "enqueue facts do not match the registered proposal")
        parts = dict(subject_key_parts or {})
        if command_kind == "ESTABLISH_MAINLINE":
            parts.setdefault("canonical_member_root_ids", root_identity_refs)
        key = review_subject_key(command_kind, **parts)
        key_digest = subject_key_digest(key)
        theme = self._store.fetch_one(
            "queue_theme_registration",
            {"environment_binding_digest": self._binding.binding_digest,
             "subject_key_digest": key_digest},
        )
        diagnostics: list[str] = []
        if theme is None:
            # Root intersection subset: another theme whose registered Root
            # set intersects this proposal's Root set (SS10.4 full grid is
            # slice 2; registered-theme intersection is the skeleton part).
            if root_identity_refs:
                others = self._store.fetch_rows(
                    "queue_theme_registration",
                    {"environment_binding_digest": self._binding.binding_digest},
                )
                mine = set(root_identity_refs)
                for other in others:
                    if mine.intersection(other["root_identity_refs"] or []):
                        diagnostics.append("ROOT_CONFLICT")
                        break
            theme_id = _uid("theme")
            self._store.insert_row("queue_theme_registration", {
                "theme_id": theme_id,
                "environment_binding_digest": self._binding.binding_digest,
                "subject_key_digest": key_digest,
                "subject_key": {"parts": [str(p) for p in key]},
                "root_identity_refs": list(root_identity_refs),
                "group_member_subject_keys": [],
                "registered_at": _now(),
            })
            theme = {"theme_id": theme_id}
        else:
            theme_id = theme["theme_id"]
            siblings = self._store.fetch_rows(
                "queue_version_registration", {"theme_id": theme_id})
            for sibling in siblings:
                if sibling["proposal_ref"] == proposal_ref and \
                        int(sibling["proposal_version"]) == int(proposal_version):
                    latest = self._latest_queue_version(
                        proposal_ref, proposal_version)
                    state, _ = self.derive_queue_state(
                        latest["queue_version_id"])
                    return {"queue_version_id": latest["queue_version_id"],
                            "theme_id": theme_id, "state": state,
                            "idempotent_replay": True}
                state, _ = self.derive_queue_state(sibling["queue_version_id"])
                if state in ("PENDING_REVIEW", "REVIEW_CONFIRMED",
                             "HELD_FOR_REVIEW"):
                    diagnostics.append("VERSION_COEXISTENCE")
                elif state in ("OWNER_APPROVED", "APPLIED"):
                    diagnostics.append("APPROVED_OR_APPLIED_COEXISTENCE")
                elif state == "ANALYST_REJECTED":
                    diagnostics.append("REJECTED_REAPPEARANCE")
        queue_version_id = _uid("qver")
        primary = primary_held_diagnostic(diagnostics)
        with self._store.transaction():
            self._store.insert_row("queue_version_registration", {
                "queue_version_id": queue_version_id,
                "theme_id": theme_id,
                "environment_binding_digest": self._binding.binding_digest,
                "proposal_ref": proposal_ref,
                "proposal_version": proposal_version,
                "proposal_digest": proposal_digest,
                "queue_generation": 1,
                "prior_queue_version_id": None,
                "requeue_reason": None,
                "registered_at": _now(),
            })
            if primary is not None:
                self._queue_event(
                    queue_version_id=queue_version_id, theme_id=theme_id,
                    event_kind="ENQUEUED_HELD", actor=actor,
                    held_diagnostics=tuple(diagnostics))
                state = "HELD_FOR_REVIEW"
            else:
                self._queue_event(
                    queue_version_id=queue_version_id, theme_id=theme_id,
                    event_kind="ENQUEUED_PENDING", actor=actor)
                state = "PENDING_REVIEW"
        return {"queue_version_id": queue_version_id, "theme_id": theme_id,
                "state": state, "held_diagnostic": primary,
                "idempotent_replay": False}

    # -- stage 2: analyst review (SS3.6 unique-effective rule) ---------------

    def submit_review(self, *, proposal_ref: str, proposal_version: int,
                      proposal_digest: str, decision: str, reviewer: dict,
                      evidence_refs: tuple = ()) -> dict:
        reviewer = self._verify(reviewer, "ANALYST_REVIEWER")
        _closed(decision, REVIEW_DECISIONS, "review_decision")
        proposal = self._proposal_for(proposal_ref)
        if proposal["proposal_digest"] != proposal_digest:
            raise CmdContractError("review digest does not match proposal")
        if proposal["producer_principal_id"] == reviewer["principal_id"]:
            raise CmdContractError(
                "proposer and reviewer must be different physical "
                "subjects (SS3.5.1 / SS3.6)")
        if proposal["resolved_command_kind"] in _PROBE_KINDS and \
                decision == "CONFIRMED":
            raise CmdContractError(
                f"{proposal['resolved_command_kind']} review-confirm "
                "entry is permanently BLOCKED (SS3.5 / SS10.7.1); the "
                "probe draft never reaches REVIEW_CONFIRMED and no "
                "approval is burned")
        qv = self._latest_queue_version(proposal_ref, proposal_version)
        state, _ = self.derive_queue_state(qv["queue_version_id"])
        if state != "PENDING_REVIEW":
            raise CmdContractError(
                f"review requires queue state PENDING_REVIEW, got {state} "
                "(SS10.7.1)")
        fields = {
            "proposal_digest": proposal_digest,
            "proposal_ref": proposal_ref,
            "proposal_version": proposal_version,
            "review_decision": decision,
            "review_evidence_refs": tuple(evidence_refs),
            "review_id": _uid("rev"),
            "reviewed_at": _now(),
            "reviewer_principal_id": reviewer["principal_id"],
            "reviewer_principal_kind": reviewer["principal_kind"],
            "reviewer_verified_identity_ref": reviewer["identity_registration_id"],
        }
        digest = digest_of("AnalystReviewRecord", fields)
        row = dict(fields)
        row["environment_binding_digest"] = self._binding.binding_digest
        row["review_evidence_refs"] = list(evidence_refs)
        row["review_digest"] = digest
        with self._store.transaction():
            self._store.insert_row("analyst_review_record", row)
            self._queue_event(
                queue_version_id=qv["queue_version_id"],
                theme_id=qv["theme_id"],
                event_kind="ANALYST_CONFIRMED" if decision == "CONFIRMED"
                else "ANALYST_REJECTED",
                actor=reviewer, linked_record_kind="ANALYST_REVIEW",
                linked_record_ref=fields["review_id"])
        return row

    # -- stage 3a: draft registration (SS3.1 / SS3.1.1) ----------------------

    def register_draft(self, *, draft_fields: dict, builder: dict) -> dict:
        builder = self._verify(builder, "CMD_DRAFT_BUILDER")
        from core.contracts.cmd import DIGEST_KEY_SETS
        included, excluded = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        full_keys = tuple(included) + tuple(excluded)
        if set(draft_fields.keys()) != set(full_keys):
            raise CmdContractError(
                "CommandDraft requires the full 36-field set (SS3.1); "
                f"missing={sorted(set(full_keys) - set(draft_fields))} "
                f"extra={sorted(set(draft_fields) - set(full_keys))}")
        if draft_fields["submitter_principal_id"] != builder["principal_id"] \
                or draft_fields["submitter_principal_kind"] != \
                "CMD_DRAFT_BUILDER" \
                or draft_fields["submitter_verified_identity_ref"] != \
                builder["identity_registration_id"]:
            raise CmdContractError(
                "draft submitter fields must equal the verified builder "
                "identity (SS3.1); self-declared submitters are rejected")
        command_kind = draft_fields["command_kind"]
        _closed(command_kind, COMMAND_KINDS, "command_kind")
        if command_kind == "CHANGE_SCOPE":
            raise CmdContractError(
                "CHANGE_SCOPE has no draft-registration path (UB-09, "
                "SS3.5 / SS5.4); only the pure payload shape check exists")
        if draft_fields["command_group_id"] is not None or \
                draft_fields["group_proposal_ref"] is not None or \
                draft_fields["member_order"] is not None or \
                draft_fields["member_proposal_ref"] is not None:
            raise CmdContractError(
                "group-shaped drafts are not constructible in slice 1 "
                "(SS3.2 group assembly is a later slice); fail-closed so "
                "no half-built group can reach approval")
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft_fields["queue_version_id"]})
        if qv is None:
            raise CmdContractError(
                f"unknown queue version {draft_fields['queue_version_id']}")
        if qv["proposal_ref"] != draft_fields["proposal_ref"] or \
                int(qv["proposal_version"]) != \
                int(draft_fields["proposal_version"]) or \
                qv["proposal_digest"] != draft_fields["proposal_digest"]:
            raise CmdContractError(
                "draft (proposal_ref, proposal_version, proposal_digest) "
                "does not exactly match its queue version (SS3.1)")
        proposal = self._proposal_for(draft_fields["proposal_ref"])
        if proposal["resolved_command_kind"] != command_kind:
            raise CmdContractError(
                f"SS3.5 resolves this proposal to "
                f"{proposal['resolved_command_kind']}, not {command_kind}")
        # SS5.4 mechanical affected-domain check: the draft may not
        # shrink the frozen row.
        row54 = self._section54_for_draft(draft_fields)
        if _domain_value(draft_fields["target_domain"]) != \
                row54.target_domain:
            raise CmdContractError(
                f"SS5.4 fixes target_domain={row54.target_domain} "
                f"for {command_kind}")
        draft_affected = {_domain_value(d)
                          for d in draft_fields["affected_domains"]}
        if draft_affected != set(row54.affected_domains):
            raise CmdContractError(
                f"draft affected_domains {sorted(draft_affected)} "
                f"!= SS5.4 derived {sorted(row54.affected_domains)}; "
                "drafts may not shrink the frozen row (SS5.4)")
        state, _ = self.derive_queue_state(qv["queue_version_id"])
        self._check_draft_form(draft_fields, proposal=proposal, state=state,
                               queue_version_id=qv["queue_version_id"])
        # SS3.1.1: draft_digest IS the 27-key command_digest.
        command_digest = digest_of(
            "CMD-COMMAND-DIGEST-v1",
            {k: draft_fields[k] for k in included})
        existing = self._store.fetch_one(
            "command_draft",
            {"submitter_principal_id": draft_fields["submitter_principal_id"],
             "submission_idempotency_key":
                 draft_fields["submission_idempotency_key"]},
        )
        if existing is not None:
            if existing["command_digest"] != command_digest:
                raise CmdContractError(
                    "submission idempotency key reused with a different "
                    "command digest (SS3.1 / SS3.13)")
            return existing
        row = {
            "command_id": draft_fields["command_id"],
            "command_group_id": draft_fields["command_group_id"],
            "command_kind": command_kind,
            "target_domain": draft_fields["target_domain"].value
            if hasattr(draft_fields["target_domain"], "value")
            else draft_fields["target_domain"],
            "target_identity_key": draft_fields["target_identity_key"],
            "queue_version_id": draft_fields["queue_version_id"],
            "proposal_ref": draft_fields["proposal_ref"],
            "proposal_version": draft_fields["proposal_version"],
            "proposal_digest": draft_fields["proposal_digest"],
            "environment_binding_digest": self._binding.binding_digest,
            "submission_idempotency_key":
                draft_fields["submission_idempotency_key"],
            "submitter_principal_id": draft_fields["submitter_principal_id"],
            "submitter_principal_kind": draft_fields["submitter_principal_kind"],
            "submitter_verified_identity_ref":
                draft_fields["submitter_verified_identity_ref"],
            "payload": _to_jsonable(draft_fields),
            "command_digest": command_digest,
            "draft_digest": command_digest,
            "created_at": _now(),
        }
        self._store.insert_row("command_draft", row)
        return row

    def _section54_for_draft(self, draft_fields: dict):
        command_kind = draft_fields["command_kind"]
        affected = {_domain_value(d)
                    for d in draft_fields["affected_domains"]}
        if command_kind == "EXIT_LIVE":
            return derive_section54_row(
                command_kind,
                exit_live_non_fade_with_active_pool=(
                    "ACTIVE_POOL_T_MINUS_1" in affected))
        if command_kind == "EXIT_POOL_QUALIFICATION":
            base = derive_section54_row(command_kind)
            if set(base.affected_domains) == affected:
                return base
            return derive_section54_row(
                command_kind, exit_pool_fade_reason=True)
        return derive_section54_row(command_kind)

    def _check_draft_form(self, draft_fields: dict, *, proposal: dict,
                          state: str, queue_version_id: str) -> None:
        """SS3.1 three draft forms; anything else fails closed."""
        command_kind = draft_fields["command_kind"]
        review_ref = draft_fields["review_ref"]
        if command_kind in _PROBE_KINDS:
            # Form 3: permanently blocked probe draft (SS3.1 fractal 3).
            if state != "PENDING_REVIEW":
                raise CmdContractError(
                    "probe draft requires queue state PENDING_REVIEW "
                    f"(SS3.1), got {state}")
            if proposal["proposal_source_kind"] != "MANUAL":
                raise CmdContractError(
                    "probe drafts require a MANUAL_PROPOSAL source (SS3.1)")
            if review_ref is not None:
                raise CmdContractError(
                    "probe draft review_ref must be None (SS3.1)")
            if tuple(draft_fields["companion_expectations"]) != () or \
                    tuple(draft_fields["expected_effect_specs"]) != () or \
                    tuple(draft_fields["expected_effect_keys"]) != ():
                raise CmdContractError(
                    "probe draft companion_expectations / "
                    "expected_effect_specs / expected_effect_keys must "
                    "all be () (SS3.1 / SS5.4)")
            target_value = _domain_value(draft_fields["target_domain"])
            for matrix_name in ("review_matrix", "readback_matrix"):
                matrix = tuple(draft_fields[matrix_name])
                if len(matrix) != 1:
                    raise CmdContractError(
                        f"probe draft {matrix_name} must carry exactly "
                        "one BLOCKED probe entry (SS3.1)")
                item = tuple(matrix[0])
                if not item or item[0] != target_value or \
                        item[-1] != "BLOCKED":
                    raise CmdContractError(
                        f"probe draft {matrix_name} entry must be the "
                        "single target-domain expected_read_status="
                        "BLOCKED probe item (SS3.1)")
            return
        if review_ref is None:
            # Form 2: pool major direct-ruling exception (SS3.1 fractal 2).
            if command_kind not in _POOL_KINDS:
                raise CmdContractError(
                    "a draft without review_ref is only legal for the "
                    "pool direct-ruling exception (SS3.1)")
            if state != "PENDING_REVIEW":
                raise CmdContractError(
                    "pool direct-ruling draft requires queue state "
                    f"PENDING_REVIEW (SS3.1), got {state}")
            if proposal["producer_module"] != "M11":
                raise CmdContractError(
                    "pool direct-ruling draft requires the fixed M11 "
                    "proposal (SS3.1)")
            return
        # Form 1: regular reviewed path.
        if state != "REVIEW_CONFIRMED":
            raise CmdContractError(
                f"regular draft requires queue state REVIEW_CONFIRMED "
                f"(SS3.1), got {state}")
        bound = self._bound_review_ref(queue_version_id)
        if bound is None or review_ref != bound:
            raise CmdContractError(
                "draft review_ref must exactly equal the queue version's "
                "unique bound ANALYST_CONFIRMED review_id (SS3.6)")

    # -- stage 3b: approval (SS3.3 / SS3.9 / SS10.7.1) ------------------------

    def approve(self, *, command_id: str, owner: dict, decision: str,
                approval_purpose_kind: str = "NORMAL_COMMAND_EXECUTION",
                review_mode: str | None = None,
                direct_ruling_basis_refs: tuple = (),
                direct_ruling_declaration: str | None = None,
                reason_ref: str | None = None) -> dict:
        owner = self._verify(owner, "OWNER_APPROVER")
        _closed(decision, APPROVAL_DECISIONS, "approval_decision")
        _closed(approval_purpose_kind, APPROVAL_PURPOSE_KINDS,
                "approval_purpose_kind")
        if review_mode is not None:
            _closed(review_mode, REVIEW_MODES, "review_mode")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        command_kind = draft["command_kind"]
        if command_kind in _PROBE_KINDS:
            raise CmdContractError(
                f"{command_kind} approval entry (APPROVED and "
                "NOT_APPROVED alike) is permanently BLOCKED (SS3.5 / "
                "SS10.7.1); no OwnerApprovalRecord is written and no "
                "approval is burned")
        if draft["command_group_id"] is not None:
            raise CmdContractError(
                "group commands cannot be approved from a single member "
                "draft in slice 1 (SS3.2 / SS3.8); fail-closed")
        if command_kind in _GATED_KINDS and decision == "APPROVED" and \
                not SLICE2_ROOT_GRID_LANDED:
            raise CmdContractError(
                f"{command_kind} approval is hard-gated: "
                f"{ESTABLISH_RESTART_GATE} (issue #15 ruling, self-report "
                "item 2)")
        existing = self._store.fetch_one(
            "owner_approval_record",
            {"environment_binding_digest": self._binding.binding_digest,
             "command_id": command_id})
        if existing is not None:
            withdrawn = self._store.fetch_rows(
                "owner_decision_event",
                {"approval_ref": existing["approval_id"],
                 "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
            if withdrawn:
                raise CmdContractError(
                    "approval already withdrawn; WITHDRAWN is terminal "
                    "(SS3.10)")
            if existing["approval_decision"] == decision:
                return existing
            raise CmdContractError(
                "an approval record already exists for this command "
                "(SS3.3: one approval record per (environment, "
                "command_id))")
        payload = draft["payload"]
        inferred_mode = "ANALYST_REVIEWED" if payload["review_ref"] \
            else "OWNER_DIRECT_RULING"
        if review_mode is not None and review_mode != inferred_mode:
            raise CmdContractError(
                f"review_mode={review_mode} contradicts the draft form "
                f"({inferred_mode}); review_mode is declared on the "
                "approval record only (SS3.3)")
        review_mode = inferred_mode
        proposal = self._proposal_for(draft["proposal_ref"])
        if owner["principal_id"] == proposal["producer_principal_id"]:
            raise CmdContractError(
                "owner and proposer must be different physical subjects "
                "(SS3.5.1)")
        state, _ = self.derive_queue_state(draft["queue_version_id"])
        review = None
        if review_mode == "ANALYST_REVIEWED":
            if state != "REVIEW_CONFIRMED":
                raise CmdContractError(
                    f"ANALYST_REVIEWED approval requires queue state "
                    f"REVIEW_CONFIRMED, got {state} (SS3.9 / SS10.7.1)")
            bound = self._bound_review_ref(draft["queue_version_id"])
            if bound is None or payload["review_ref"] != bound:
                raise CmdContractError(
                    "draft review_ref must exactly equal the unique "
                    "bound review_id (SS3.6)")
            review = self._store.fetch_one(
                "analyst_review_record", {"review_id": bound})
            if review is None or review["review_decision"] != "CONFIRMED":
                raise CmdContractError("no effective CONFIRMED review")
            if owner["principal_id"] == review["reviewer_principal_id"]:
                raise CmdContractError(
                    "owner and reviewer must be different physical "
                    "subjects (SS3.5.1)")
            event_kind = "OWNER_APPROVED" if decision == "APPROVED" \
                else "OWNER_NOT_APPROVED"
        else:
            if command_kind not in _POOL_KINDS:
                raise CmdContractError(
                    "OWNER_DIRECT_RULING is only legal for pool commands "
                    "(SS3.7 / SS10.7.1)")
            if state != "PENDING_REVIEW":
                raise CmdContractError(
                    f"OWNER_DIRECT_RULING requires queue state "
                    f"PENDING_REVIEW, got {state} (SS10.7.1)")
            if payload["review_ref"] is not None:
                raise CmdContractError(
                    "direct-ruling draft must carry review_ref=None")
            review_events = self._store.fetch_rows(
                "queue_version_event",
                {"queue_version_id": draft["queue_version_id"]})
            if any(e["event_kind"] in ("ANALYST_CONFIRMED",
                                       "ANALYST_REJECTED")
                   for e in review_events):
                raise CmdContractError(
                    "direct-ruling version must have no bound review "
                    "event (SS10.7.1)")
            if not direct_ruling_basis_refs or \
                    not direct_ruling_declaration:
                raise CmdContractError(
                    "direct ruling requires direct_ruling_basis_refs "
                    "and a direct_ruling_declaration (SS3.3)")
            event_kind = "OWNER_APPROVED_DIRECT" if decision == "APPROVED" \
                else "OWNER_NOT_APPROVED"
        from datetime import date as _date
        bed = payload["business_effective_date"]
        fields = {
            "approval_decision": decision,
            "approval_id": _uid("appr"),
            "approval_purpose_kind": approval_purpose_kind,
            "approved_at": _now(),
            "approved_command_item_id": command_id,
            "business_effective_date":
                _date.fromisoformat(bed) if isinstance(bed, str) else bed,
            "command_digest": draft["command_digest"],
            "command_group_id": draft["command_group_id"],
            "command_id": command_id,
            "companion_expectations": tuple(payload["companion_expectations"]),
            "direct_ruling_basis_refs": tuple(direct_ruling_basis_refs),
            "direct_ruling_declaration": direct_ruling_declaration,
            "environment_binding": self._binding,
            "expected_parent_versions": tuple(payload["expected_parent_versions"]),
            "group_digest": None,
            "member_command_ids": (),
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "readback_matrix": tuple(payload["readback_matrix"]),
            "review_digest": review["review_digest"] if review else None,
            "review_matrix": tuple(payload["review_matrix"]),
            "review_mode": review_mode,
            "review_ref": review["review_id"] if review else None,
            "reviewer_principal_id":
                review["reviewer_principal_id"] if review else None,
            "reviewer_principal_kind":
                review["reviewer_principal_kind"] if review else None,
        }
        digest = digest_of("OwnerApprovalRecord", fields)
        row = {
            "approval_id": fields["approval_id"],
            "command_id": command_id,
            "command_group_id": draft["command_group_id"],
            "approval_decision": decision,
            "approval_purpose_kind": approval_purpose_kind,
            "command_digest": draft["command_digest"],
            "review_ref": fields["review_ref"],
            "review_digest": fields["review_digest"],
            "review_mode": review_mode,
            "direct_ruling_basis_refs": list(direct_ruling_basis_refs),
            "direct_ruling_declaration": direct_ruling_declaration,
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "approved_at": fields["approved_at"],
            "approval_digest": digest,
        }
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        with self._store.transaction():
            self._store.insert_row("owner_approval_record", row)
            self._queue_event(
                queue_version_id=draft["queue_version_id"],
                theme_id=qv["theme_id"], event_kind=event_kind,
                actor=owner, linked_record_kind="OWNER_APPROVAL",
                linked_record_ref=row["approval_id"])
        return row

    def _decision_event(self, *, approval_ref: str, command_id: str,
                        command_digest: str, decision_kind: str,
                        owner: dict, reason_ref: str | None) -> dict:
        _closed(decision_kind, DECISION_KINDS, "decision_kind")
        fields = {
            "approval_ref": approval_ref,
            "command_digest": command_digest,
            "command_id": command_id,
            "decided_at": _now(),
            "decision_event_id": _uid("dec"),
            "decision_kind": decision_kind,
            "environment_binding": self._binding,
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "reason_ref": reason_ref,
        }
        digest = digest_of("OwnerDecisionEvent", fields)
        row = {
            "decision_event_id": fields["decision_event_id"],
            "approval_ref": approval_ref,
            "command_id": command_id,
            "command_digest": command_digest,
            "decision_kind": decision_kind,
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "reason_ref": reason_ref,
            "decided_at": fields["decided_at"],
            "decision_digest": digest,
        }
        self._store.insert_row("owner_decision_event", row)
        return row

    def withdraw_approval(self, *, command_id: str, owner: dict,
                          reason_ref: str | None = None) -> dict:
        """SS3.10 withdrawal: environment lock first, mechanical proof
        inside the lock, then decision event + WITHDRAWN queue event in
        the same transaction."""
        owner = self._verify(owner, "OWNER_APPROVER")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        approval = self._store.fetch_one(
            "owner_approval_record",
            {"environment_binding_digest": self._binding.binding_digest,
             "command_id": command_id,
             "approval_decision": "APPROVED"})
        if approval is None:
            raise CmdContractError("no APPROVED approval to withdraw")
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            state, _ = self.derive_queue_state(draft["queue_version_id"])
            if state != "OWNER_APPROVED":
                raise CmdContractError(
                    f"withdrawal requires persistent state OWNER_APPROVED, "
                    f"got queue state {state} (SS3.10)")
            attempts = self._store.fetch_rows(
                "command_attempt", {"command_id": command_id})
            for attempt in attempts:
                result = self._store.fetch_one(
                    "command_attempt_result_event",
                    {"attempt_id": attempt["attempt_id"]})
                if result is None or \
                        result["result_status"] == "COMMIT_UNKNOWN":
                    raise CmdContractError(
                        "unclosed COMMIT_UNKNOWN / APPLYING attempt "
                        "residue; withdrawal is forbidden until SS7.11 "
                        "reconciliation closes it (SS3.10)")
            if self._store.fetch_one(
                    "applied_command_receipt", {"command_id": command_id}):
                raise CmdContractError(
                    "an applied receipt exists; the command is APPLIED "
                    "and cannot be withdrawn (SS3.10)")
            if self._store.fetch_one(
                    "command_ledger", {"command_id": command_id}):
                raise CmdContractError(
                    "a committed CommandLedger row exists; the command "
                    "cannot be withdrawn (SS3.10)")
            event = self._decision_event(
                approval_ref=approval["approval_id"], command_id=command_id,
                command_digest=draft["command_digest"],
                decision_kind="WITHDRAW_BEFORE_EXECUTION", owner=owner,
                reason_ref=reason_ref)
            self._queue_event(
                queue_version_id=draft["queue_version_id"],
                theme_id=qv["theme_id"], event_kind="WITHDRAWN",
                actor=owner, linked_record_kind="OWNER_DECISION_EVENT",
                linked_record_ref=event["decision_event_id"])
        return event

    # -- stage 4: execution entry (SS3.13 / SS4.5 / SS7.3) --------------------

    def _failed_audit(self, *, command_id: str | None, attempt_id: str | None,
                      attempt_kind: str, failure_class: str,
                      failure_code: str, failure_outcome: str,
                      failure_detail_ref: str, principal: dict,
                      rollback_confirmed: bool) -> dict:
        _closed(attempt_kind, AUDIT_ATTEMPT_KINDS, "attempt_kind")
        _closed(failure_class, FAILURE_CLASSES, "failure_class")
        _closed(failure_outcome, FAILURE_OUTCOMES, "failure_outcome")
        fields = {
            "attempt_id": attempt_id,
            "attempt_kind": attempt_kind,
            "command_id": command_id,
            "environment_binding": self._binding,
            "failed_audit_id": _uid("faudit"),
            "failure_class": failure_class,
            "failure_code": failure_code,
            "failure_detail_ref": failure_detail_ref,
            "failure_outcome": failure_outcome,
            "observed_at": _now(),
            "principal_id": principal["principal_id"],
            "principal_kind": principal["principal_kind"],
            "principal_verified_identity_ref":
                principal["identity_registration_id"],
            "production_manifest_ref": None,
            "request_ref": None,
            "rollback_confirmed": rollback_confirmed,
        }
        digest = digest_of("FailedAttemptAuditRecord", fields)
        row = {
            "failed_audit_id": fields["failed_audit_id"],
            "attempt_id": attempt_id,
            "command_id": command_id,
            "attempt_kind": attempt_kind,
            "failure_class": failure_class,
            "failure_code": failure_code,
            "failure_outcome": failure_outcome,
            "failure_detail_ref": failure_detail_ref,
            "request_ref": None,
            "production_manifest_ref": None,
            "rollback_confirmed": rollback_confirmed,
            "principal_id": principal["principal_id"],
            "principal_kind": principal["principal_kind"],
            "principal_verified_identity_ref":
                principal["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "observed_at": fields["observed_at"],
            "audit_digest": digest,
        }
        self._store.insert_row("failed_attempt_audit_record", row)
        return row

    def reject_permanently_blocked(self, *, command_kind: str,
                                   actor: dict) -> dict:
        """Admission rejection for a permanently blocked kind with no
        draft path exercised (SS5.4 / SS8.2): an ADMISSION_REJECTION
        audit written by the failure auditor, nothing else.  CHANGE_SCOPE
        reaches this point only as a bare admission attempt; REVOKE /
        DELIST probe drafts are refused by their own four entries."""
        actor = self._verify(actor, "CMD_FAILURE_AUDITOR")
        if command_kind not in PERMANENTLY_BLOCKED_KINDS:
            raise CmdContractError(f"{command_kind} is not permanently blocked")
        return self._failed_audit(
            command_id=None, attempt_id=None, attempt_kind="NONE",
            failure_class="ADMISSION_REJECTION",
            failure_code="PERMANENTLY_BLOCKED_COMMAND",
            failure_outcome="BLOCKED",
            failure_detail_ref=f"SS5.4:{command_kind}",
            principal=actor, rollback_confirmed=True)

    def execute(self, *, command_id: str, executor: dict, auditor: dict,
                builder: dict) -> dict:
        """Execution entry, SS4.5 / SS3.13 order (five steps, verbatim).

        1 identity / environment; 2 foreign-digest refusal by execution
        key; 3 idempotent close-out (APPLIED receipt, terminal states,
        COMMIT_UNKNOWN / APPLYING / unproven FAILED -> SS7.11, never a
        new attempt); 4 queue-state re-check on the new-write path only;
        5 recoverable gates, then digest equality and the CAS predicate
        with draft-derived guard domains.  Slice 1 registers no domain
        executor: a command that passes every gate fails closed at the
        write-set stage BEFORE any attempt row exists.  Deterministic
        rejections (digest mismatch, CAS conflict) are finalised by the
        failure auditor under the environment lock.
        """
        executor = self._verify(executor, "CMD_EXECUTOR")
        auditor = self._verify(auditor, "CMD_FAILURE_AUDITOR")
        builder = self._verify(builder, "CMD_DRAFT_BUILDER")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        command_kind = draft["command_kind"]
        if command_kind in _PROBE_KINDS:
            self._failed_audit(
                command_id=command_id, attempt_id=None, attempt_kind="NONE",
                failure_class="ADMISSION_REJECTION",
                failure_code="PERMANENTLY_BLOCKED_COMMAND",
                failure_outcome="BLOCKED",
                failure_detail_ref=f"SS5.4:{command_kind}",
                principal=auditor, rollback_confirmed=True)
            raise CmdContractError(
                f"{command_kind} execution entry is permanently BLOCKED "
                "(SS3.5 / SS5.4); admission rejection audited, nothing "
                "else written")
        if command_kind in _GATED_KINDS and not SLICE2_ROOT_GRID_LANDED:
            raise CmdContractError(
                f"{command_kind} execution is hard-gated: "
                f"{ESTABLISH_RESTART_GATE} (issue #15 ruling)")
        approval = self._store.fetch_one(
            "owner_approval_record",
            {"environment_binding_digest": self._binding.binding_digest,
             "command_id": command_id})
        if approval is None:
            raise CmdContractError(
                "no approval record; execution admission rejected "
                "(SS4.5 step 1)")
        key = execution_idempotency_key(approval["approval_id"], command_id)
        # Step 2: foreign-digest refusal by execution key.
        registered = []
        ledger_row = self._store.fetch_one(
            "command_ledger", {"execution_idempotency_key": key})
        if ledger_row is not None:
            registered.append(("command_ledger", ledger_row))
        for attempt in self._store.fetch_rows(
                "command_attempt", {"execution_idempotency_key": key}):
            registered.append(("command_attempt", attempt))
        receipt = self._store.fetch_one(
            "applied_command_receipt",
            {"execution_idempotency_key": key})
        if receipt is not None:
            registered.append(("applied_command_receipt", receipt))
        for source, row in registered:
            row_digest = row.get("command_digest")
            if source == "applied_command_receipt":
                row_digest = row["command_digest"]
            if row_digest is not None and \
                    row_digest != draft["command_digest"]:
                self._failed_audit(
                    command_id=command_id, attempt_id=None,
                    attempt_kind="NONE",
                    failure_class="ADMISSION_REJECTION",
                    failure_code="FOREIGN_DIGEST_REFUSAL",
                    failure_outcome="BLOCKED",
                    failure_detail_ref="SS3.13:step2-foreign-digest",
                    principal=auditor, rollback_confirmed=True)
                raise CmdContractError(
                    "execution key already registered with a different "
                    "command digest; foreign-digest refusal, original "
                    "objects untouched (SS3.13 step 2)")
        # Step 3: idempotent close-out.
        if ledger_row is not None:
            return {"state": "APPLIED", "idempotent_replay": True,
                    "ledger": ledger_row, "receipt": receipt}
        withdrawn = self._store.fetch_rows(
            "owner_decision_event",
            {"approval_ref": approval["approval_id"],
             "decision_kind": "WITHDRAW_BEFORE_EXECUTION"})
        if withdrawn:
            return {"state": "WITHDRAWN", "idempotent_replay": True,
                    "decision_event": withdrawn[-1]}
        if approval["approval_decision"] == "NOT_APPROVED":
            return {"state": "NOT_APPROVED", "idempotent_replay": True,
                    "approval": approval}
        retry_allowed = False
        for attempt in self._store.fetch_rows(
                "command_attempt", {"command_id": command_id}):
            result = self._store.fetch_one(
                "command_attempt_result_event",
                {"attempt_id": attempt["attempt_id"]})
            if result is None:
                raise CmdContractError(
                    "an APPLYING attempt residue exists with no result "
                    "event; SS7.11 reconciliation is mandatory and no "
                    "new attempt may start (SS3.13 step 3)")
            status = result["result_status"]
            if status == "COMMIT_UNKNOWN":
                raise CmdContractError(
                    "an unclosed COMMIT_UNKNOWN attempt exists; SS7.11 "
                    "reconciliation is mandatory and no new attempt may "
                    "start (SS3.13 step 3)")
            if status == "BLOCKED":
                return {"state": "BLOCKED", "idempotent_replay": True,
                        "result": result}
            if status == "SUCCEEDED":
                raise CmdContractError(
                    "attempt SUCCEEDED but no CommandLedger row exists; "
                    "consistency violation, fail-closed (SS3.13)")
            if status == "FAILED":
                evidence = self._store.fetch_rows(
                    "failed_attempt_audit_record",
                    {"attempt_id": attempt["attempt_id"],
                     "failure_class": "EXECUTION_FAILURE",
                     "rollback_confirmed": True})
                if not evidence:
                    raise CmdContractError(
                        "FAILED attempt without rollback_confirmed=True "
                        "audit evidence; SS7.11 reconciliation is "
                        "mandatory (SS3.13 step 3)")
                retry_allowed = True
        # Step 4: queue-state re-check (new-write path only).
        state, _ = self.derive_queue_state(draft["queue_version_id"])
        if state != "OWNER_APPROVED":
            raise CmdContractError(
                f"execution requires queue state OWNER_APPROVED, got "
                f"{state} (SS4.5 step 4)")
        if approval["review_mode"] == "ANALYST_REVIEWED":
            bound = self._bound_review_ref(draft["queue_version_id"])
            if bound is None or approval["review_ref"] != bound or \
                    draft["payload"]["review_ref"] != bound:
                raise CmdContractError(
                    "review_ref does not exactly equal the unique bound "
                    "review_id (SS4.5 step 4 / SS3.6)")
        else:
            if approval["review_ref"] is not None or \
                    draft["payload"]["review_ref"] is not None:
                raise CmdContractError(
                    "OWNER_DIRECT_RULING execution requires review_ref "
                    "None on draft and approval (SS4.5 step 4)")
        # Step 5: digest equality, then CAS with draft-derived guards.
        if approval["command_digest"] != draft["command_digest"]:
            return self._deterministic_rejection(
                draft=draft, approval=approval, executor=executor,
                auditor=auditor, failure_code="DIGEST_MISMATCH",
                detail_ref="SS3.13:approval-digest-differs-from-draft")
        payload = draft["payload"]
        parent_as_of_raw = payload.get("parent_ledger_as_of")
        if parent_as_of_raw is None:
            raise CmdContractError(
                "draft parent_ledger_as_of is missing; CAS derivation "
                "input absent, fail-closed (SS5.3)")
        from datetime import datetime as _dt
        parent_as_of = _dt.fromisoformat(parent_as_of_raw) \
            if isinstance(parent_as_of_raw, str) else parent_as_of_raw
        for prior_ref in payload.get("known_prior_command_refs") or ():
            prior_row = self._store.fetch_one(
                "command_ledger", {"command_id": prior_ref})
            if prior_row is None:
                raise CmdContractError(
                    f"known prior command {prior_ref} has no "
                    "CommandLedger row; CAS input unverifiable, "
                    "fail-closed (SS5.3)")
            if prior_row["cmd_applied_at"] > parent_as_of:
                raise CmdContractError(
                    "parent_ledger_as_of precedes a known prior command "
                    "(SS5.3 tightened CAS)")
        affected = tuple(payload["affected_domains"])
        conflict_domains = derive_conflict_domains(command_kind, affected)
        ledger_rows = self._store.fetch_rows("command_ledger")
        shaped = [{
            "conflict_domains": list(r["conflict_domains"] or []),
            "cmd_applied_at": r["cmd_applied_at"],
        } for r in ledger_rows]
        if has_newer_conflicting_command(
                shaped, conflict_domains=conflict_domains,
                parent_ledger_as_of=parent_as_of):
            return self._cas_conflict_requeue(
                draft=draft, approval=approval, executor=executor,
                auditor=auditor, builder=builder)
        raise CmdContractError(
            "no domain executor registered for the write-set stage; "
            "APPLIED write sets are slice-2 material and are not faked "
            "by the skeleton (fail-closed before attempt registration)")

    def _register_attempt(self, *, draft: dict, approval: dict,
                          executor: dict) -> dict:
        key = execution_idempotency_key(approval["approval_id"],
                                        draft["command_id"])
        row = {
            "attempt_id": _uid("att"),
            "group_attempt_id": None,
            "command_group_id": draft["command_group_id"],
            "command_id": draft["command_id"],
            "execution_idempotency_key": key,
            "command_digest": draft["command_digest"],
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": executor["principal_kind"],
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "started_at": _now(),
        }
        self._store.insert_row("command_attempt", row)
        return row

    def _result_event(self, *, attempt: dict, result_status: str,
                      termination_kind: str | None,
                      failure_audit_ref: str | None,
                      recorded_by: dict) -> dict:
        _closed(result_status, {"SUCCEEDED", "BLOCKED", "FAILED",
                                "COMMIT_UNKNOWN"}, "result_status")
        fields = {
            "result_event_id": _uid("arev"),
            "attempt_id": attempt["attempt_id"],
            "group_attempt_id": attempt["group_attempt_id"],
            "command_group_id": attempt["command_group_id"],
            "command_id": attempt["command_id"],
            "execution_idempotency_key":
                attempt["execution_idempotency_key"],
            "result_status": result_status,
            "attempt_termination_kind": termination_kind,
            "failure_audit_ref": failure_audit_ref,
            "recorded_by_principal_id": recorded_by["principal_id"],
            "recorded_by_principal_kind": recorded_by["principal_kind"],
            "recorded_by_verified_identity_ref":
                recorded_by["identity_registration_id"],
            "finished_at": _now(),
        }
        fields["event_digest"] = sha256_hex(canonical_encode(
            tuple(sorted((k, v) for k, v in fields.items()
                          if k != "event_digest"))))
        self._store.insert_row("command_attempt_result_event", fields)
        return fields

    def _auditor_finalise_blocked(self, *, draft: dict, attempt: dict,
                                  auditor: dict, failure_code: str,
                                  detail_ref: str) -> dict:
        """SS7.3 step 4: the failure auditor, under the same environment
        lock, writes audit -> result event -> COMMAND_BLOCKED_TERMINAL
        in one transaction."""
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        with self._store.transaction():
            self._store.acquire_environment_lock(
                environment_lock_key(self._binding.binding_digest))
            audit = self._failed_audit(
                command_id=draft["command_id"],
                attempt_id=attempt["attempt_id"],
                attempt_kind="COMMAND_ATTEMPT",
                failure_class="EXECUTION_FAILURE",
                failure_code=failure_code, failure_outcome="BLOCKED",
                failure_detail_ref=detail_ref, principal=auditor,
                rollback_confirmed=True)
            result = self._result_event(
                attempt=attempt, result_status="BLOCKED",
                termination_kind="DETERMINISTIC_REJECTION",
                failure_audit_ref=audit["failed_audit_id"],
                recorded_by=auditor)
            self._queue_event(
                queue_version_id=draft["queue_version_id"],
                theme_id=qv["theme_id"],
                event_kind="COMMAND_BLOCKED_TERMINAL", actor=auditor,
                linked_record_kind="SINGLE_ATTEMPT_RESULT_EVENT",
                linked_record_ref=result["result_event_id"])
        return {"state": "BLOCKED", "result": result, "audit": audit}

    def _deterministic_rejection(self, *, draft: dict, approval: dict,
                                 executor: dict, auditor: dict,
                                 failure_code: str,
                                 detail_ref: str) -> dict:
        attempt = self._register_attempt(draft=draft, approval=approval,
                                         executor=executor)
        return self._auditor_finalise_blocked(
            draft=draft, attempt=attempt, auditor=auditor,
            failure_code=failure_code, detail_ref=detail_ref)

    def _cas_conflict_requeue(self, *, draft: dict, approval: dict,
                              executor: dict, auditor: dict,
                              builder: dict) -> dict:
        attempt = self._register_attempt(draft=draft, approval=approval,
                                         executor=executor)
        outcome = self._auditor_finalise_blocked(
            draft=draft, attempt=attempt, auditor=auditor,
            failure_code="CAS_CONFLICT",
            detail_ref="SS5.3:IsCasConflict")
        # SS10.6: only a CAS-conflict COMMAND_BLOCKED_TERMINAL ending
        # may open generation g+1, created by CMD_DRAFT_BUILDER, with
        # zero inheritance of review / draft / approval.
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        new_qv_id = _uid("qver")
        with self._store.transaction():
            self._store.insert_row("queue_version_registration", {
                "queue_version_id": new_qv_id,
                "theme_id": qv["theme_id"],
                "environment_binding_digest": self._binding.binding_digest,
                "proposal_ref": qv["proposal_ref"],
                "proposal_version": qv["proposal_version"],
                "proposal_digest": qv["proposal_digest"],
                "queue_generation": int(qv["queue_generation"]) + 1,
                "prior_queue_version_id": qv["queue_version_id"],
                "requeue_reason": "CAS_CONFLICT_REQUEUE",
                "registered_at": _now(),
            })
            self._queue_event(
                queue_version_id=new_qv_id, theme_id=qv["theme_id"],
                event_kind="ENQUEUED_PENDING", actor=builder,
                prior_queue_version_id=qv["queue_version_id"],
                requeue_reason="CAS_CONFLICT_REQUEUE")
        outcome["failure_code"] = "CAS_CONFLICT"
        outcome["new_queue_version_id"] = new_qv_id
        return outcome


def _to_jsonable(value):
    from datetime import date, datetime
    from decimal import Decimal
    from enum import Enum
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, EnvironmentBinding):
        return dict(value.as_fields(), binding_digest=value.binding_digest)
    if isinstance(value, dict):
        return {k: _to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [_to_jsonable(v) for v in value]
    return value
