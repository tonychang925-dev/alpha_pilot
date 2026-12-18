"""CMD slice-1 four-stage chain service (proposal / review / approval /
effect skeleton) over the isolated ledger store.

依据: AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1 (frozen 5ef924b0) SS3.3/SS3.4/
SS3.5/SS3.6/SS3.9/SS3.13/SS5.3/SS5.4/SS8.2/SS10.x and
AP-PHASE1A-CMD-CONTRACT-v0.1 (906332aa).

Scope discipline (see the slice-1 kickoff note on issue #15):
- This service implements the skeleton: identity verification, proposal
  registration with the closed source map, enqueue + subject-key dedup,
  HELD coexistence subset, analyst review uniqueness, draft registration
  with digest verification, approval with version-conflict rejection,
  and the execution-entry decision order up to deterministic rejections
  and the attempt lifecycle.
- A successful APPLIED write set needs a registered domain executor
  (slice 2).  Without one, execution fails closed before any domain
  write; nothing is faked.
- ESTABLISH/RESTART full Root-grid verification (SS10.4) needs the
  domain ledger and the initialization baseline (slice 2); enqueue here
  checks the registered-theme Root intersection subset only.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from core.contracts.cmd import (
    APPROVAL_DECISIONS,
    COMMAND_KINDS,
    MANUAL_PROPOSAL_KINDS,
    PERMANENTLY_BLOCKED_KINDS,
    PRINCIPAL_KINDS,
    PROPOSAL_SOURCE_KINDS,
    REVIEW_DECISIONS,
    CmdContractError,
    EnvironmentBinding,
    ExactProposalKey,
    digest_of,
    execution_idempotency_key,
    primary_held_diagnostic,
    review_subject_key,
    subject_key_digest,
    _closed,
)
from source_adapters.market.cmd_postgres import CmdLedgerStore

TERMINAL_QUEUE_EVENTS = frozenset({
    "ANALYST_REJECTED", "OWNER_NOT_APPROVED", "OWNER_WITHDRAWN",
    "COMMAND_APPLIED", "COMMAND_BLOCKED_TERMINAL",
})


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


class CmdChainService:
    def __init__(self, store: CmdLedgerStore, binding: EnvironmentBinding):
        self._store = store
        self._binding = binding

    # -- identity (SS4.2 / SS13.2 isolated minimum) -------------------------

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
        fields = {
            "revocation_event_id": _uid("irev"),
            "identity_registration_id": identity_registration_id,
            "revoked_at": _now(),
            "revoker_principal_id": revoker["principal_id"],
            "revoker_principal_kind": revoker["principal_kind"],
            "revoker_verified_identity_ref": revoker["identity_registration_id"],
        }
        from core.contracts.cmd import sha256_hex, canonical_encode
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
                          target_identity_key: str | None = None) -> dict:
        _closed(proposal_source_kind, PROPOSAL_SOURCE_KINDS,
                "proposal_source_kind")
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
            "registered_at": fields["registered_at"],
            "registration_digest": digest,
        }
        self._store.insert_row("proposal_registration", row)
        return row

    def register_manual_proposal(self, *, command_kind: str, proposer: dict,
                                 physical_subject_ref: str,
                                 payload: dict, payload_digest: str) -> dict:
        if command_kind not in MANUAL_PROPOSAL_KINDS:
            raise CmdContractError(
                f"MANUAL_PROPOSAL does not allow {command_kind} (SS3.5.1)"
            )
        if proposer["principal_kind"] != "MANUAL_PROPOSER":
            raise CmdContractError("manual proposal requires MANUAL_PROPOSER")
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

    # -- stage 1b: enqueue (SS10.1 / SS10.3 / SS10.6 / SS10.7.1 subset) -----

    def _queue_event(self, *, queue_version_id: str, theme_id: str,
                     event_kind: str, actor: dict,
                     held_diagnostics: tuple = ()) -> dict:
        from core.contracts.cmd import canonical_encode, sha256_hex
        fields = {
            "event_id": _uid("qev"),
            "queue_version_id": queue_version_id,
            "theme_id": theme_id,
            "event_kind": event_kind,
            "actor_principal_id": actor["principal_id"],
            "actor_principal_kind": actor["principal_kind"],
            "actor_verified_identity_ref": actor["identity_registration_id"],
            "held_diagnostics": tuple(held_diagnostics),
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
            elif kind in ("HELD_RELEASED_TO_PENDING",):
                state, held = "PENDING_REVIEW", None
            elif kind in ("HELD_RELEASED_TO_CONFIRMED",):
                state, held = "REVIEW_CONFIRMED", None
            elif kind == "SELECTION_NOT_SELECTED":
                state, held = "NOT_SELECTED", None
            elif kind == "OWNER_APPROVED":
                state, held = "OWNER_APPROVED", None
            elif kind == "OWNER_NOT_APPROVED":
                state, held = "OWNER_NOT_APPROVED", None
            elif kind == "OWNER_WITHDRAWN":
                state, held = "WITHDRAWN", None
            elif kind == "COMMAND_APPLIED":
                state, held = "COMMAND_APPLIED", None
            elif kind == "COMMAND_BLOCKED_TERMINAL":
                state, held = "COMMAND_BLOCKED_TERMINAL", None
            elif kind == "CAS_CONFLICT_REQUEUE":
                state, held = "PENDING_REVIEW", None
            else:  # pragma: no cover - closed set guarded at write time
                raise CmdContractError(f"unknown queue event kind {kind}")
        return state, held

    def enqueue(self, *, command_kind: str, proposal_ref: str,
                proposal_version: int, proposal_digest: str, actor: dict,
                root_identity_refs: tuple = (),
                subject_key_parts: dict | None = None) -> dict:
        _closed(command_kind, COMMAND_KINDS, "command_kind")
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
                        sibling["proposal_version"] == proposal_version:
                    return {"queue_version_id": sibling["queue_version_id"],
                            "theme_id": theme_id, "idempotent_replay": True}
                state, _ = self.derive_queue_state(sibling["queue_version_id"])
                if state in ("PENDING_REVIEW", "REVIEW_CONFIRMED",
                             "HELD_FOR_REVIEW"):
                    diagnostics.append("VERSION_COEXISTENCE")
                elif state == "OWNER_APPROVED":
                    diagnostics.append("APPROVED_OR_APPLIED_COEXISTENCE")
                elif state == "COMMAND_APPLIED":
                    diagnostics.append("APPROVED_OR_APPLIED_COEXISTENCE")
                elif state == "ANALYST_REJECTED":
                    diagnostics.append("REJECTED_REAPPEARANCE")
        queue_version_id = _uid("qver")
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
        primary = primary_held_diagnostic(diagnostics)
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

    def _queue_version_for(self, proposal_ref: str, proposal_version: int) -> dict:
        row = self._store.fetch_one(
            "queue_version_registration",
            {"proposal_ref": proposal_ref, "proposal_version": proposal_version},
        )
        if row is None:
            raise CmdContractError(
                f"no queue version for {proposal_ref} v{proposal_version}")
        return row

    def submit_review(self, *, proposal_ref: str, proposal_version: int,
                      proposal_digest: str, decision: str, reviewer: dict,
                      evidence_refs: tuple = ()) -> dict:
        _closed(decision, REVIEW_DECISIONS, "review_decision")
        if reviewer["principal_kind"] != "ANALYST_REVIEWER":
            raise CmdContractError("review requires ANALYST_REVIEWER")
        proposal = self._store.fetch_one(
            "proposal_registration", {"proposal_id": proposal_ref})
        if proposal is None:
            raise CmdContractError(f"unknown proposal {proposal_ref}")
        if proposal["proposal_digest"] != proposal_digest:
            raise CmdContractError("review digest does not match proposal")
        if proposal["proposal_source_kind"] == "MANUAL" and \
                proposal["producer_principal_id"] == reviewer["principal_id"]:
            raise CmdContractError(
                "manual proposal proposer and reviewer must be different "
                "physical subjects (SS3.5.1)")
        existing = self._store.fetch_rows(
            "analyst_review_record",
            {"proposal_ref": proposal_ref, "proposal_version": proposal_version},
            order_by="reviewed_at")
        effective = None
        for row in existing:
            if row["review_decision"] == "CONFIRMED":
                effective = row
        if effective is not None:
            if decision == "REJECTED":
                raise CmdContractError(
                    "an effective CONFIRMED review already exists; a later "
                    "REJECTED does not flip it (SS3.6)")
            if effective["review_digest"] and \
                    effective["proposal_digest"] == proposal_digest:
                return effective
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
        row["review_evidence_refs"] = list(evidence_refs)
        row["review_digest"] = digest
        self._store.insert_row("analyst_review_record", row)
        qv = self._queue_version_for(proposal_ref, proposal_version)
        self._queue_event(
            queue_version_id=qv["queue_version_id"], theme_id=qv["theme_id"],
            event_kind="ANALYST_CONFIRMED" if decision == "CONFIRMED"
            else "ANALYST_REJECTED",
            actor=reviewer)
        return row

    # -- stage 3a: draft registration (SS3.1 / SS3.1.1) ----------------------

    def register_draft(self, *, draft_fields: dict, builder: dict) -> dict:
        if builder["principal_kind"] != "CMD_DRAFT_BUILDER":
            raise CmdContractError("draft requires CMD_DRAFT_BUILDER")
        from core.contracts.cmd import DIGEST_KEY_SETS, object_digest
        included, excluded = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        full_keys = tuple(included) + tuple(excluded)
        if set(draft_fields.keys()) != set(full_keys):
            raise CmdContractError(
                "CommandDraft requires the full 36-field set (SS3.1); "
                f"missing={sorted(set(full_keys) - set(draft_fields))} "
                f"extra={sorted(set(draft_fields) - set(full_keys))}")
        command_digest = digest_of(
            "CMD-COMMAND-DIGEST-v1",
            {k: draft_fields[k] for k in included})
        # draft_digest itself is excluded from every SS7.4.1 digest object;
        # the design does not register a separate draft_digest object, so
        # the skeleton computes it over the full 36-field closed set and
        # flags the choice in the delivery report.
        draft_digest = object_digest("CommandDraft", draft_fields, full_keys)
        existing = self._store.fetch_one(
            "command_draft",
            {"environment_binding_digest": self._binding.binding_digest,
             "submission_idempotency_key":
                 draft_fields["submission_idempotency_key"]},
        )
        if existing is not None:
            if existing["command_digest"] != command_digest:
                raise CmdContractError(
                    "submission idempotency key reused with a different "
                    "command digest (SS3.13)")
            return existing
        row = {
            "command_id": draft_fields["command_id"],
            "command_group_id": draft_fields["command_group_id"],
            "command_kind": draft_fields["command_kind"],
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
            "draft_digest": draft_digest,
            "created_at": _now(),
        }
        self._store.insert_row("command_draft", row)
        return row

    # -- stage 3b: approval (SS3.3 / SS3.3.1 / SS3.9.1) -----------------------

    def approve(self, *, command_id: str, owner: dict, decision: str,
                approval_purpose_kind: str = "STANDARD",
                reason_ref: str | None = None) -> dict:
        _closed(decision, APPROVAL_DECISIONS, "approval_decision")
        if owner["principal_kind"] != "OWNER_APPROVER":
            raise CmdContractError("approval requires OWNER_APPROVER")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        state, _ = self.derive_queue_state(draft["queue_version_id"])
        existing = self._store.fetch_rows(
            "owner_approval_record", {"command_id": command_id})
        for row in existing:
            if row["approval_decision"] == "APPROVED" and \
                    row["command_digest"] == draft["command_digest"]:
                withdrawn = self._store.fetch_rows(
                    "owner_decision_event",
                    {"approval_ref": row["approval_id"],
                     "decision_kind": "WITHDRAWN"})
                if not withdrawn:
                    return row
        if decision == "APPROVED" and state != "REVIEW_CONFIRMED":
            raise CmdContractError(
                f"approval requires REVIEW_CONFIRMED, got {state}")
        review = self._store.fetch_one(
            "analyst_review_record",
            {"proposal_ref": draft["proposal_ref"],
             "proposal_version": draft["proposal_version"],
             "review_decision": "CONFIRMED"})
        if review is None:
            raise CmdContractError("no effective CONFIRMED review")
        payload = draft["payload"]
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
            "direct_ruling_basis_refs": (),
            "direct_ruling_declaration": None,
            "environment_binding": self._binding,
            "expected_parent_versions": tuple(payload["expected_parent_versions"]),
            "group_digest": None,
            "member_command_ids": (),
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "readback_matrix": tuple(payload["readback_matrix"]),
            "review_digest": review["review_digest"],
            "review_matrix": tuple(payload["review_matrix"]),
            "review_mode": "ANALYST_REVIEWED",
            "review_ref": review["review_id"],
            "reviewer_principal_id": review["reviewer_principal_id"],
            "reviewer_principal_kind": review["reviewer_principal_kind"],
        }
        digest = digest_of("OwnerApprovalRecord", fields)
        row = {
            "approval_id": fields["approval_id"],
            "command_id": command_id,
            "command_group_id": draft["command_group_id"],
            "approval_decision": decision,
            "approval_purpose_kind": approval_purpose_kind,
            "command_digest": draft["command_digest"],
            "review_ref": review["review_id"],
            "review_digest": review["review_digest"],
            "review_mode": "ANALYST_REVIEWED",
            "owner_principal_id": owner["principal_id"],
            "owner_principal_kind": owner["principal_kind"],
            "owner_verified_identity_ref": owner["identity_registration_id"],
            "environment_binding_digest": self._binding.binding_digest,
            "approved_at": fields["approved_at"],
            "approval_digest": digest,
        }
        self._store.insert_row("owner_approval_record", row)
        self._decision_event(approval_ref=row["approval_id"],
                             command_id=command_id,
                             command_digest=draft["command_digest"],
                             decision_kind=decision, owner=owner,
                             reason_ref=reason_ref)
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        self._queue_event(
            queue_version_id=draft["queue_version_id"],
            theme_id=qv["theme_id"],
            event_kind="OWNER_APPROVED" if decision == "APPROVED"
            else "OWNER_NOT_APPROVED",
            actor=owner)
        return row

    def _decision_event(self, *, approval_ref: str, command_id: str,
                        command_digest: str, decision_kind: str,
                        owner: dict, reason_ref: str | None) -> dict:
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
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        approvals = self._store.fetch_rows(
            "owner_approval_record",
            {"command_id": command_id, "approval_decision": "APPROVED"})
        if not approvals:
            raise CmdContractError("no APPROVED approval to withdraw")
        approval = approvals[-1]
        event = self._decision_event(
            approval_ref=approval["approval_id"], command_id=command_id,
            command_digest=draft["command_digest"],
            decision_kind="WITHDRAWN", owner=owner, reason_ref=reason_ref)
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        self._queue_event(
            queue_version_id=draft["queue_version_id"],
            theme_id=qv["theme_id"], event_kind="OWNER_WITHDRAWN",
            actor=owner)
        return event

    # -- stage 4: execution entry (SS3.13 decision order, skeleton) ----------

    def _failed_audit(self, *, command_id: str | None, attempt_id: str | None,
                      attempt_kind: str, failure_class: str,
                      failure_code: str, failure_outcome: str,
                      failure_detail_ref: str, principal: dict,
                      rollback_confirmed: bool) -> dict:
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

    def reject_permanently_blocked(self, *, command_kind: str, actor: dict,
                                   queue_version_id: str | None = None,
                                   command_id: str | None = None) -> dict:
        """SS5.4 / CMD-T03 / CMD-T04: the three permanently blocked kinds.

        CHANGE_SCOPE has no draft-registration fractal: admission audit
        only.  REVOKE_MAINLINE / DELIST_MAINLINE may register a probe
        draft; every entry rejects and the queue version terminates with
        COMMAND_BLOCKED_TERMINAL.  Nothing ever reaches CommandLedger.
        """
        if command_kind not in PERMANENTLY_BLOCKED_KINDS:
            raise CmdContractError(f"{command_kind} is not permanently blocked")
        audit = self._failed_audit(
            command_id=command_id, attempt_id=None, attempt_kind="NONE",
            failure_class="ADMISSION_REJECTION",
            failure_code="PERMANENTLY_BLOCKED_COMMAND",
            failure_outcome="BLOCKED",
            failure_detail_ref=f"SS5.4:{command_kind}",
            principal=actor, rollback_confirmed=True)
        if queue_version_id is not None:
            qv = self._store.fetch_one(
                "queue_version_registration",
                {"queue_version_id": queue_version_id})
            self._queue_event(
                queue_version_id=queue_version_id, theme_id=qv["theme_id"],
                event_kind="COMMAND_BLOCKED_TERMINAL", actor=actor)
        return audit

    def execute(self, *, command_id: str, executor: dict,
                domain_executor=None, conflict_domains: tuple = ()) -> dict:
        """Execution entry, SS3.13 order (skeleton-reachable rows).

        Order: permanently-blocked kinds -> idempotent replay -> queue
        state re-check -> approval digest equality -> CAS predicate ->
        write-set stage.  The write-set stage requires a registered
        domain executor (slice 2); without one the call fails closed
        BEFORE any attempt row is written, so no residue is left.
        """
        if executor["principal_kind"] != "CMD_EXECUTOR":
            raise CmdContractError("execution requires CMD_EXECUTOR")
        draft = self._store.fetch_one("command_draft",
                                      {"command_id": command_id})
        if draft is None:
            raise CmdContractError(f"unknown draft {command_id}")
        if draft["command_kind"] in PERMANENTLY_BLOCKED_KINDS:
            return {"state": "BLOCKED",
                    "audit": self.reject_permanently_blocked(
                        command_kind=draft["command_kind"], actor=executor,
                        queue_version_id=draft["queue_version_id"],
                        command_id=command_id)}
        key = execution_idempotency_key(
            command_id, draft["command_digest"], self._binding.binding_digest)
        applied = self._store.fetch_one(
            "command_ledger", {"execution_idempotency_key": key})
        if applied is not None:
            return {"state": "APPLIED", "idempotent_replay": True,
                    "ledger": applied}
        prior_attempt = self._store.fetch_one(
            "command_attempt",
            {"command_id": command_id, "attempt_kind": "EXECUTION"})
        if prior_attempt is not None:
            result = self._store.fetch_one(
                "command_attempt_result_event",
                {"attempt_id": prior_attempt["attempt_id"]})
            if result is not None:
                return {"state": result["result_state"],
                        "idempotent_replay": True, "result": result}
        state, _ = self.derive_queue_state(draft["queue_version_id"])
        if state != "OWNER_APPROVED":
            raise CmdContractError(
                f"execution requires OWNER_APPROVED queue state, got {state}")
        approvals = self._store.fetch_rows(
            "owner_approval_record",
            {"command_id": command_id, "approval_decision": "APPROVED"})
        if not approvals:
            raise CmdContractError("no APPROVED approval record")
        approval = approvals[-1]
        withdrawn = self._store.fetch_rows(
            "owner_decision_event",
            {"approval_ref": approval["approval_id"],
             "decision_kind": "WITHDRAWN"})
        if withdrawn:
            raise CmdContractError("approval withdrawn before execution")
        if approval["command_digest"] != draft["command_digest"]:
            return self._deterministic_rejection(
                draft=draft, executor=executor,
                failure_code="DIGEST_MISMATCH",
                detail_ref="SS3.13:approval-digest-differs-from-draft")
        payload = draft["payload"]
        parent_as_of = payload.get("parent_ledger_as_of")
        if conflict_domains and parent_as_of is not None:
            from core.contracts.cmd import has_newer_conflicting_command
            from datetime import datetime as _dt
            ledger_rows = self._store.fetch_rows("command_ledger")
            shaped = [{
                "conflict_domains": (r["row_payload"] or {}).get(
                    "conflict_domains") or [],
                "cmd_applied_at": r["cmd_applied_at"],
            } for r in ledger_rows]
            guard_values = tuple(
                d.value if hasattr(d, "value") else d
                for d in conflict_domains)
            if has_newer_conflicting_command(
                    shaped, conflict_domains=guard_values,
                    parent_ledger_as_of=_dt.fromisoformat(parent_as_of)
                    if isinstance(parent_as_of, str) else parent_as_of):
                return self._cas_conflict_requeue(
                    draft=draft, executor=executor)
        if domain_executor is None:
            raise CmdContractError(
                "no domain executor registered for the write-set stage; "
                "APPLIED write sets are slice-2 material and are not "
                "faked by the skeleton")
        return domain_executor(self._store, draft, self._binding, executor)

    def _register_attempt(self, *, draft: dict, executor: dict) -> dict:
        key = execution_idempotency_key(
            draft["command_id"], draft["command_digest"],
            self._binding.binding_digest)
        row = {
            "attempt_id": _uid("att"),
            "command_id": draft["command_id"],
            "attempt_kind": "EXECUTION",
            "attempt_state": "APPLYING",
            "execution_idempotency_key": key,
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": executor["principal_kind"],
            "executor_verified_identity_ref": executor["identity_registration_id"],
            "started_at": _now(),
        }
        self._store.insert_row("command_attempt", row)
        return row

    def _result_event(self, *, attempt_id: str, command_id: str,
                      result_state: str, failure_code: str | None) -> dict:
        from core.contracts.cmd import canonical_encode, sha256_hex
        fields = {
            "result_event_id": _uid("arev"),
            "attempt_id": attempt_id,
            "command_id": command_id,
            "result_state": result_state,
            "failure_code": failure_code,
            "recorded_at": _now(),
        }
        fields["event_digest"] = sha256_hex(canonical_encode(
            tuple(sorted((k, v) for k, v in fields.items()
                          if k != "event_digest"))))
        self._store.insert_row("command_attempt_result_event", fields)
        return fields

    def _deterministic_rejection(self, *, draft: dict, executor: dict,
                                 failure_code: str, detail_ref: str) -> dict:
        attempt = self._register_attempt(draft=draft, executor=executor)
        self._store.set_attempt_state(attempt["attempt_id"],
                                      "ROLLED_BACK_BLOCKED")
        result = self._result_event(
            attempt_id=attempt["attempt_id"], command_id=draft["command_id"],
            result_state="BLOCKED", failure_code=failure_code)
        audit = self._failed_audit(
            command_id=draft["command_id"], attempt_id=attempt["attempt_id"],
            attempt_kind="COMMAND_ATTEMPT",
            failure_class="EXECUTION_FAILURE", failure_code=failure_code,
            failure_outcome="BLOCKED", failure_detail_ref=detail_ref,
            principal=executor, rollback_confirmed=True)
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        self._queue_event(
            queue_version_id=draft["queue_version_id"],
            theme_id=qv["theme_id"],
            event_kind="COMMAND_BLOCKED_TERMINAL", actor=executor)
        return {"state": "BLOCKED", "result": result, "audit": audit}

    def _cas_conflict_requeue(self, *, draft: dict, executor: dict) -> dict:
        attempt = self._register_attempt(draft=draft, executor=executor)
        self._store.set_attempt_state(attempt["attempt_id"],
                                      "ROLLED_BACK_BLOCKED")
        result = self._result_event(
            attempt_id=attempt["attempt_id"], command_id=draft["command_id"],
            result_state="BLOCKED", failure_code="CAS_CONFLICT")
        audit = self._failed_audit(
            command_id=draft["command_id"], attempt_id=attempt["attempt_id"],
            attempt_kind="COMMAND_ATTEMPT",
            failure_class="EXECUTION_FAILURE", failure_code="CAS_CONFLICT",
            failure_outcome="BLOCKED", failure_detail_ref="SS5.3:IsCasConflict",
            principal=executor, rollback_confirmed=True)
        qv = self._store.fetch_one(
            "queue_version_registration",
            {"queue_version_id": draft["queue_version_id"]})
        self._queue_event(
            queue_version_id=draft["queue_version_id"],
            theme_id=qv["theme_id"], event_kind="COMMAND_BLOCKED_TERMINAL",
            actor=executor)
        new_qv_id = _uid("qver")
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
            event_kind="CAS_CONFLICT_REQUEUE", actor=executor)
        return {"state": "CAS_CONFLICT_REQUEUED", "result": result,
                "audit": audit, "new_queue_version_id": new_qv_id}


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
