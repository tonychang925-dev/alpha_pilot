"""CMD slice-1 real-database probe (isolated schema only).

Run with ALPHAPILOT_CMD_SLICE1_PROBE=1 via
tests/integration/test_cmd_slice1_db.py, or directly:

/opt/miniconda3/bin/python3 -m runtime.cmd_slice1_probe

Exercises the four-stage chain skeleton against the real 5434 instance in
the isolated schema ``cmd_iso_slice1_r6_20261218`` (round-3 repair run;
the r1/r2 schemas are preserved untouched as earlier delivery evidence,
r3 remains as the aborted first repair attempt's record, r4 as a
complete run whose two review rejections fired at the evidence gate
rather than the labelled gate, and r5 as the round-2 repair run).
The probe NEVER drops or recreates an existing schema: if the schema
already exists it refuses to run, so a completed run's evidence stays
intact for PM / Codex inspection (pre-review M7).  No doubles at any
layer: every step goes through CmdChainService -> CmdLedgerStore ->
real PostgreSQL.

Coverage honesty: APPLIED write-set rows (CMD-T01a etc.) need slice-2
domain executors and stay NOT_RUN; this probe asserts the skeleton
fail-closed boundary instead of faking them.  Matrix rows asserted here:
CMD-T03/T04 (REVOKE_MAINLINE / DELIST_MAINLINE probe drafts refused at
review-confirm, approve APPROVED, approve NOT_APPROVED and execute --
the four frozen entries -- with no approval record ever written),
CMD-T05a (CHANGE_SCOPE admission rejection; proposal / enqueue / draft
paths all closed), CMD-T21 (analyst rejection), plus the SS3.13
decision order (foreign-digest refusal, terminal short-circuit,
APPLYING-residue reconciliation block), digest-mismatch deterministic
rejection, CAS_CONFLICT_REQUEUE with draft-derived guard domains, the
pool direct-ruling path, the ESTABLISH approval hard gate, and the
public-schema 0/0/0 + pre-existing-table row-count check over all 22
CMD table names.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

from core.contracts.cmd import (
    DIGEST_KEY_SETS,
    CmdContractError,
    ExactProposalKey,
    digest_of,
    execution_idempotency_key,
)
from core.contracts.m12 import SnapshotDomain
from engines.cmd_engine.ledger_service import CmdChainService
from source_adapters.market.cmd_postgres import CmdLedgerStore

SCHEMA = "cmd_iso_slice1_r6_20261218"
RUN_SCOPE = "slice1-r6-20261218"

CMD_TABLES = (
    "trusted_identity_registration", "identity_revocation_event",
    "proposal_registration", "manual_proposal", "queue_theme_registration",
    "queue_version_registration", "queue_version_event",
    "queue_theme_assignment_event", "analyst_review_record", "command_draft",
    "command_group", "owner_approval_record", "owner_decision_event",
    "command_attempt", "command_attempt_result_event",
    "failed_attempt_audit_record", "command_ledger", "domain_event_ledger",
    "applied_command_receipt", "publication_set",
    "snapshot_version_registry", "formal_history_snapshot",
)
PUBLIC_PREEXISTING = ("m12_assets", "m12_audit_records",
                      "m12_formal_history_snapshots")


def _expect_error(fn, label, results):
    try:
        fn()
    except CmdContractError as exc:
        results.append((label, "REJECTED", str(exc)[:120]))
        return
    raise AssertionError(f"{label}: expected CmdContractError, call succeeded")


def _draft_fields(*, command_id, command_kind, queue_version_id,
                  proposal_ref, proposal_version, proposal_digest,
                  submitter, binding, target_domain, affected_domains,
                  review_ref=None, review_matrix=(), readback_matrix=(),
                  companion_expectations=(), expected_effect_specs=(),
                  expected_effect_keys=(), parent_ledger_as_of=None,
                  known_prior_command_refs=(),
                  typed_payload=(("fade_source_kind", "FORMAL"),)):
    fields = {
        "affected_domains": tuple(affected_domains),
        "business_effective_date": date(2026, 12, 18),
        "command_group_id": None,
        "command_kind": command_kind,
        "companion_expectations": tuple(companion_expectations),
        "environment_binding": binding,
        "expected_effect_keys": tuple(expected_effect_keys),
        "expected_effect_specs": tuple(expected_effect_specs),
        "expected_parent_versions": (),
        "group_proposal_ref": None,
        "in_group_dependency_refs": (),
        "known_prior_command_refs": tuple(known_prior_command_refs),
        "member_order": None,
        "member_proposal_ref": None,
        "parent_ledger_as_of": parent_ledger_as_of,
        "prior_applied_dependency_refs": (),
        "proposal_digest": proposal_digest,
        "proposal_ref": proposal_ref,
        "proposal_version": proposal_version,
        "queue_version_id": queue_version_id,
        "readback_matrix": tuple(readback_matrix),
        "reason_ref": "probe-reason",
        "review_matrix": tuple(review_matrix),
        "review_ref": review_ref,
        "target_domain": target_domain,
        "target_identity_key": "mainline-probe-1",
        "typed_payload": typed_payload,
        "command_id": command_id,
        "submission_idempotency_key": f"sub-{command_id}",
        "submitter_principal_id": submitter["principal_id"],
        "submitter_principal_kind": submitter["principal_kind"],
        "submitter_verified_identity_ref": submitter["identity_registration_id"],
        "catchup_locked": False,
        "catchup_plan_ref": None,
        "created_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "draft_digest": "0" * 64,
    }
    # Round-2 item 11: draft_digest must be the real computed
    # CMD-COMMAND-DIGEST-v1 value; the service rejects a placeholder.
    included, _excluded = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
    fields["draft_digest"] = digest_of(
        "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in included})
    return fields


# SS3.1.2 fixed probe entry for the permanently blocked kinds: one
# entry, target domain, command-path readback context, BLOCKED
# expectation with empty key sets (round-2 item 4 typed shape).
_PROBE_MATRIX_ENTRY = (
    "REGISTRY_LIVE_IDENTITY",
    "M09",
    ("REGISTRY_LIVE_IDENTITY", "PRODUCED_IN_TRANSACTION", None,
     "APPLIED_LOCAL_DATE", None, "REGISTRY_LEDGER_AS_OF",
     "EQ_LEDGER_AS_OF", None, None, None),
    ("BLOCKED", "UNKNOWN", (), (), (), None),
)


def _fade_chain(svc, *, binding, builder, analyst, approver, producer,
                prop_id, command_id, mainline_id, digest,
                parent_as_of=None):
    """One full CONFIRM_FADE chain (proposal -> enqueue -> review ->
    draft -> approval) on a fresh subject; round-3 evidence helper."""
    prop = svc.register_proposal(
        exact_key=ExactProposalKey("M09", prop_id, "asset-v1"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=1, proposal_digest=digest,
        producer_module="M09", producer=producer,
        target_identity_key=mainline_id)
    enq = svc.enqueue(
        command_kind="CONFIRM_FADE",
        proposal_ref=prop["registration_id"], proposal_version=1,
        proposal_digest=digest, actor=builder,
        subject_key_parts={"mainline_id": mainline_id,
                           "identity_cycle_id": "cycle-1"})
    review = svc.submit_review(
        proposal_ref=prop["registration_id"], proposal_version=1,
        proposal_digest=digest, decision="CONFIRMED", reviewer=analyst,
        evidence_refs=(f"ev-{prop_id}",))
    draft = svc.register_draft(
        draft_fields=_draft_fields(
            command_id=command_id, command_kind="CONFIRM_FADE",
            queue_version_id=enq["queue_version_id"],
            proposal_ref=prop["registration_id"], proposal_version=1,
            proposal_digest=digest, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review["review_id"],
            parent_ledger_as_of=parent_as_of),
        builder=builder)
    approval = svc.approve(command_id=command_id, owner=approver,
                           decision="APPROVED")
    return enq, draft, approval


def _public_snapshot(store) -> dict:
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename = ANY(%s)", (list(CMD_TABLES),))
            cmd_in_public = int(cursor.fetchone()[0])
            counts = {}
            for name in PUBLIC_PREEXISTING:
                cursor.execute(f'SELECT count(*) FROM public."{name}"')
                counts[name] = int(cursor.fetchone()[0])
    return {"cmd_tables_in_public": cmd_in_public, "counts": counts}


class SchemaExistsError(RuntimeError):
    """The probe schema already exists; rerunning would destroy the
    preserved delivery evidence (pre-review M7)."""


def verify_preserved_evidence() -> dict:
    """Read-only verification of a completed run's preserved schema."""
    store = CmdLedgerStore(schema=SCHEMA)
    counts = {name: store.count_rows(name) for name in CMD_TABLES}
    requeue = store.fetch_rows(
        "queue_version_registration", {"queue_generation": 2})
    assert requeue and \
        requeue[0]["requeue_reason"] == "CAS_CONFLICT_REQUEUE"
    public = _public_snapshot(store)
    assert public["cmd_tables_in_public"] == 0
    return {"ok": True, "schema": SCHEMA, "preserved": True,
            "table_counts": counts, "public": public}


def run_probe() -> dict:
    results: list = []
    store = CmdLedgerStore(schema=SCHEMA)
    if store.schema_exists():
        raise SchemaExistsError(
            f"schema {SCHEMA} already exists; the probe refuses to rerun "
            "over preserved delivery evidence (pre-review M7).  Use a "
            "new schema name for a fresh run.")
    public_before = _public_snapshot(store)
    assert public_before["cmd_tables_in_public"] == 0
    store.create_schema_and_tables()
    binding = store.derive_environment_binding("ISOLATED", RUN_SCOPE)
    svc = CmdChainService(store, binding)
    scope = binding.binding_digest

    registrar_holder: list = []

    def ident(pid, kind):
        # Round-2 item 26: the first registration is the registrar
        # bootstrap; every later registration is performed BY the
        # verified registrar.
        kwargs = {}
        if registrar_holder:
            kwargs["registrar"] = registrar_holder[0]
        row = svc.register_identity(
            principal_id=pid, principal_kind=kind, environment_scope=scope,
            db_role_name=f"role_{pid}", credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp", **kwargs)
        if kind == "CMD_IDENTITY_REGISTRAR" and not registrar_holder:
            registrar_holder.append(row)
        return row

    registrar = ident("registrar-1", "CMD_IDENTITY_REGISTRAR")
    producer = ident("producer-1", "SYSTEM_PROPOSAL_PRODUCER")
    manual = ident("manual-1", "MANUAL_PROPOSER")
    builder = ident("builder-1", "CMD_DRAFT_BUILDER")
    analyst = ident("analyst-1", "ANALYST_REVIEWER")
    approver = ident("approver-1", "OWNER_APPROVER")
    executor = ident("executor-1", "CMD_EXECUTOR")
    auditor = ident("auditor-1", "CMD_FAILURE_AUDITOR")
    results.append(("identity-chain", "OK",
                    "8 isolated identities registered"))

    # -- round-3 item 26: identity replay gate + revocation single-use -----
    _expect_error(
        lambda: svc.register_identity(
            principal_id="producer-1",
            principal_kind="SYSTEM_PROPOSAL_PRODUCER",
            environment_scope=scope, db_role_name="role_producer-1",
            credential_binding_ref="cred-producer-1",
            identity_provider_ref="isolated-probe-idp"),
        "identity-replay-without-registrar", results)
    _expect_error(
        lambda: svc.register_identity(
            principal_id="producer-1",
            principal_kind="SYSTEM_PROPOSAL_PRODUCER",
            environment_scope=scope, db_role_name="role_producer-1",
            credential_binding_ref="cred-producer-1",
            identity_provider_ref="isolated-probe-idp",
            registrar=manual),
        "identity-replay-by-stranger", results)
    replayed = svc.register_identity(
        principal_id="producer-1",
        principal_kind="SYSTEM_PROPOSAL_PRODUCER",
        environment_scope=scope, db_role_name="role_producer-1",
        credential_binding_ref="cred-producer-1",
        identity_provider_ref="isolated-probe-idp",
        registrar=registrar)
    assert replayed["identity_registration_id"] == \
        producer["identity_registration_id"]
    self_replayed = svc.register_identity(
        principal_id="producer-1",
        principal_kind="SYSTEM_PROPOSAL_PRODUCER",
        environment_scope=scope, db_role_name="role_producer-1",
        credential_binding_ref="cred-producer-1",
        identity_provider_ref="isolated-probe-idp",
        registrar=producer)
    assert self_replayed["identity_registration_id"] == \
        producer["identity_registration_id"]
    throwaway = ident("temp-1", "CMD_AUDIT_READER")
    svc.revoke_identity(
        identity_registration_id=throwaway["identity_registration_id"],
        revoker=registrar)
    _expect_error(
        lambda: svc.revoke_identity(
            identity_registration_id=throwaway["identity_registration_id"],
            revoker=registrar),
        "identity-revoke-twice", results)
    _expect_error(
        lambda: svc.verify_identity(
            principal_id="temp-1", principal_kind="CMD_AUDIT_READER",
            environment_scope=scope),
        "identity-revoked-unverifiable", results)
    results.append(("identity-replay-and-revocation-gates", "OK",
                    "replay gated to registrar / own principal; "
                    "revocation single-use under lock + UNIQUE"))

    # -- M1: SS3.5 source-map hard checks at the registration entry ---------
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("MANUAL_PROPOSER", "prop-bad-manual",
                                       "asset-v1"),
            proposal_kind="CONFIRM_FADE", proposal_source_kind="MANUAL",
            proposal_version=1, proposal_digest="a" * 64,
            producer_module="MANUAL_PROPOSER", producer=manual),
        "manual-confirm-fade-forbidden", results)
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M10", "prop-challenger", "asset-v1"),
            proposal_kind="POSITION_CHALLENGER_CANDIDATE",
            proposal_source_kind="SYSTEM", proposal_version=1,
            proposal_digest="a" * 64, producer_module="M10",
            producer=producer),
        "challenger-never-a-proposal", results)
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M09", "prop-wrong-module",
                                       "asset-v1"),
            proposal_kind="PROPOSE_NEW_MAINLINE",
            proposal_source_kind="SYSTEM", proposal_version=1,
            proposal_digest="a" * 64, producer_module="M09",
            producer=producer, identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE"),
        "m08-mapping-module-bound", results)
    _expect_error(
        lambda: svc.register_manual_proposal(
            command_kind="CONFIRM_FADE", proposer=manual,
            physical_subject_ref="subject-manual-1", payload={},
            payload_digest="f" * 64, evidence_refs=("ev-manual-0",)),
        "manual-proposal-confirm-fade", results)
    _expect_error(
        lambda: svc.register_manual_proposal(
            command_kind="APPOINT_ROLE", proposer=manual,
            physical_subject_ref="subject-manual-1", payload={},
            payload_digest="f" * 64, evidence_refs=("ev-manual-0",)),
        "manual-proposal-appoint-role", results)
    mp = svc.register_manual_proposal(
        command_kind="ANNOTATE_MAINLINE", proposer=manual,
        physical_subject_ref="subject-manual-1", payload={"note": "probe"},
        payload_digest="f" * 64, evidence_refs=("ev-manual-1",))
    results.append(("manual-proposal-legal-six", "OK",
                    mp["manual_proposal_id"]))

    # -- round-3 item 29 + S1: exact-key cross-check, OP shape, audits ------
    op = ident("op-1", "AI_OP")
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M08", "prop-fake-module",
                                       "asset-v1"),
            proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
            proposal_version=1, proposal_digest="a" * 64,
            producer_module="M09", producer=producer),
        "exact-key-producer-component-forged", results)
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M09", "prop-manual-fake",
                                       "asset-v1"),
            proposal_kind="ANNOTATE_MAINLINE",
            proposal_source_kind="MANUAL",
            proposal_version=1, proposal_digest="f" * 64,
            producer_module="MANUAL_PROPOSER", producer=manual),
        "manual-exact-key-component-forged", results)
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M11", "prop-op-1", "asset-v1"),
            proposal_kind="OP_OPINION", proposal_source_kind="OP_OPINION",
            proposal_version=1, proposal_digest="a" * 64,
            producer_module="AI_OP", producer=op),
        "op-opinion-no-exact-key", results)
    refusal_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_class": "ADMISSION_REJECTION",
         "failure_code": "PROPOSAL_SOURCE_REJECTED"})
    reg_details = [r["failure_detail_ref"] for r in refusal_audits]
    assert sum(1 for d in reg_details
               if "register_manual_proposal" in d) >= 2, reg_details
    assert sum(1 for d in reg_details
               if "register_proposal" in d) >= 6, reg_details
    results.append(("s1-registration-refusals-audited", "OK",
                    "manual-kind, register_proposal (incl. exact-key "
                    "cross-check) refusals all leave ADMISSION_REJECTION "
                    "audit rows"))

    # -- main chain: M09 R1 -> CONFIRM_FADE ----------------------------------
    key = ExactProposalKey("M09", "prop-fade-1", "asset-v1")
    prop = svc.register_proposal(
        exact_key=key, proposal_kind="E3_FADE_R1",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="a" * 64, producer_module="M09", producer=producer,
        target_identity_key="mainline-probe-1")
    assert prop["resolved_command_kind"] == "CONFIRM_FADE"
    pref = prop["registration_id"]
    again = svc.register_proposal(
        exact_key=key, proposal_kind="E3_FADE_R1",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="a" * 64, producer_module="M09", producer=producer,
        target_identity_key="mainline-probe-1")
    assert again["registration_id"] == pref
    results.append(("proposal-idempotent", "OK", "same key+digest reuses row"))
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=key, proposal_kind="E3_FADE_R1",
            proposal_source_kind="SYSTEM", proposal_version=1,
            proposal_digest="b" * 64, producer_module="M09",
            producer=producer),
        "proposal-key-digest-collision", results)

    enq = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref=pref,
        proposal_version=1, proposal_digest="a" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1"})
    assert enq["state"] == "PENDING_REVIEW"
    replay = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref=pref,
        proposal_version=1, proposal_digest="a" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1"})
    assert replay["idempotent_replay"] is True
    results.append(("enqueue-idempotent", "OK", "same proposal+version replays"))

    # -- round-3 S1: enqueue / draft resolved-kind mismatches are audited ---
    _expect_error(
        lambda: svc.enqueue(
            command_kind="APPOINT_ROLE", proposal_ref=pref,
            proposal_version=1, proposal_digest="a" * 64, actor=builder,
            subject_key_parts={"mainline_id": "mainline-probe-1",
                               "identity_cycle_id": "cycle-1",
                               "role_type": "FORMAL_LEADER",
                               "previous_tenure_id": None}),
        "enqueue-resolved-kind-mismatch", results)
    enq_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_class": "ADMISSION_REJECTION",
         "failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "enqueue:resolved-kind-mismatch" in r["failure_detail_ref"]]
    assert enq_audits, "enqueue mismatch audit row missing"
    results.append(("s1-enqueue-mismatch-audit", "OK",
                    "enqueue resolved-kind mismatch leaves an "
                    "ADMISSION_REJECTION audit row"))
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-mismatch-1", command_kind="APPOINT_ROLE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version=1,
                proposal_digest="a" * 64, submitter=builder,
                binding=binding,
                target_domain=SnapshotDomain.FORMAL_FADE_CMD,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  SnapshotDomain.LIVE_SCOPE,
                                  SnapshotDomain.FORMAL_FADE_CMD)),
            builder=builder),
        "draft-resolved-kind-mismatch", results)
    assert store.fetch_rows(
        "command_draft", {"command_id": "cmd-mismatch-1"}) == []
    draft_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_class": "ADMISSION_REJECTION",
         "failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "register_draft:resolved-kind-mismatch"
        in r["failure_detail_ref"]]
    assert draft_audits, "register_draft mismatch audit row missing"
    results.append(("s1-draft-mismatch-audit", "OK",
                    "register_draft resolved-kind mismatch leaves an "
                    "ADMISSION_REJECTION audit row and no draft row"))

    # A second registered version of the same subject coexists as HELD
    # while v1 is still PENDING_REVIEW (SS10.7.1 subset).
    prop2 = svc.register_proposal(
        exact_key=ExactProposalKey("M09", "prop-fade-1", "asset-v2"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=2, proposal_digest="c" * 64, producer_module="M09",
        producer=producer, target_identity_key="mainline-probe-1")
    enq2 = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref=prop2["registration_id"],
        proposal_version=2, proposal_digest="c" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1"})
    assert enq2["state"] == "HELD_FOR_REVIEW" and \
        enq2["held_diagnostic"] == "VERSION_COEXISTENCE"
    results.append(("held-version-coexistence", "OK", "SS10.7.1 subset"))

    review = svc.submit_review(
        proposal_ref=pref, proposal_version=1,
        proposal_digest="a" * 64, decision="CONFIRMED", reviewer=analyst,
        evidence_refs=("ev-1",))
    state, _ = svc.derive_queue_state(enq["queue_version_id"])
    assert state == "REVIEW_CONFIRMED"
    results.append(("review-confirmed", "OK", review["review_id"]))
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref=pref, proposal_version=1,
            proposal_digest="a" * 64, decision="REJECTED", reviewer=analyst,
            evidence_refs=("ev-late",)),
        "review-after-confirmed", results)

    draft = svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-fade-1", command_kind="CONFIRM_FADE",
            queue_version_id=enq["queue_version_id"],
            proposal_ref=pref, proposal_version=1,
            proposal_digest="a" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review["review_id"],
            parent_ledger_as_of=datetime(2026, 12, 17,
                                         tzinfo=timezone.utc)),
        builder=builder)
    assert draft["draft_digest"] == draft["command_digest"]
    results.append(("draft-registered", "OK",
                    "draft_digest == 27-key command_digest"))
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-fade-1", command_kind="CONFIRM_FADE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version=1,
                proposal_digest="a" * 64, submitter=builder, binding=binding,
                target_domain=SnapshotDomain.FORMAL_FADE_CMD,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  SnapshotDomain.LIVE_SCOPE,
                                  SnapshotDomain.FORMAL_FADE_CMD),
                review_ref=review["review_id"])
            | {"reason_ref": "tampered"},
            builder=builder),
        "submission-key-digest-collision", results)

    _expect_error(
        lambda: svc.approve(
            command_id="cmd-fade-1",
            owner={"principal_id": "approver-1",
                   "principal_kind": "OWNER_APPROVER",
                   "identity_registration_id": "idir-forged"},
            decision="APPROVED"),
        "identity-forgery-rejected", results)
    approval = svc.approve(command_id="cmd-fade-1", owner=approver,
                           decision="APPROVED")
    state, _ = svc.derive_queue_state(enq["queue_version_id"])
    assert state == "OWNER_APPROVED"
    results.append(("approval", "OK", approval["approval_id"]))

    ledger_before = store.count_rows("command_ledger")
    attempts_before = store.count_rows("command_attempt")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-1", executor=executor,
                            auditor=auditor, builder=builder),
        "execute-write-set-not-registered", results)
    assert store.count_rows("command_ledger") == ledger_before
    assert store.count_rows("command_attempt") == attempts_before
    results.append(("execute-fail-closed-clean", "OK",
                    "no attempt/ledger residue before write-set stage"))

    # SS3.13 step 3: an APPLYING residue forbids any new attempt.
    _residue_started = datetime(2026, 12, 18, tzinfo=timezone.utc)
    store.insert_row("command_attempt", {
        "attempt_id": "att-residue-1",
        "group_attempt_id": None,
        "command_group_id": None,
        "command_id": "cmd-fade-1",
        "execution_idempotency_key": execution_idempotency_key(
            approval["approval_id"], "cmd-fade-1"),
        "command_digest": draft["command_digest"],
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref": executor["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "attempt_started_at": _residue_started,
        "attempt_digest": digest_of("CommandAttempt", {
            "attempt_id": "att-residue-1",
            "attempt_started_at": _residue_started,
            "command_digest": draft["command_digest"],
            "command_group_id": None,
            "command_id": "cmd-fade-1",
            "environment_binding": binding,
            "execution_idempotency_key": execution_idempotency_key(
                approval["approval_id"], "cmd-fade-1"),
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": "CMD_EXECUTOR",
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "group_attempt_id": None,
        }),
    })
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-1", executor=executor,
                            auditor=auditor, builder=builder),
        "applying-residue-blocks-new-attempt", results)

    # -- CMD-T21: analyst rejection ------------------------------------------
    key_r = ExactProposalKey("M10", "prop-role-1", "asset-v1")
    prop_r = svc.register_proposal(
        exact_key=key_r, proposal_kind="FIRST_TIME_LEADER_CANDIDATE",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="d" * 64, producer_module="M10", producer=producer)
    assert prop_r["resolved_command_kind"] == "APPOINT_ROLE"
    enq_r = svc.enqueue(
        command_kind="APPOINT_ROLE", proposal_ref=prop_r["registration_id"],
        proposal_version=1, proposal_digest="d" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1",
                           "role_type": "FORMAL_LEADER",
                           "previous_tenure_id": None})
    svc.submit_review(
        proposal_ref=prop_r["registration_id"], proposal_version=1,
        proposal_digest="d" * 64, decision="REJECTED", reviewer=analyst,
        evidence_refs=("ev-t21",))
    state, _ = svc.derive_queue_state(enq_r["queue_version_id"])
    assert state == "ANALYST_REJECTED"
    results.append(("CMD-T21", "OK", "analyst rejection terminates version"))

    # -- CMD-T03 / T04: probe drafts, four entries refused --------------------
    for kind in ("REVOKE_MAINLINE", "DELIST_MAINLINE"):
        svc.register_manual_proposal(
            command_kind=kind, proposer=manual,
            physical_subject_ref="subject-manual-1",
            payload={"note": "probe"}, payload_digest="e" * 64,
            evidence_refs=("ev-manual-probe",))
        prop_b = svc.register_proposal(
            exact_key=ExactProposalKey("MANUAL_PROPOSER",
                                       f"prop-{kind.lower()}", "asset-v1"),
            proposal_kind=kind, proposal_source_kind="MANUAL",
            proposal_version=1, proposal_digest="e" * 64,
            producer_module="MANUAL_PROPOSER", producer=manual,
            target_identity_key="mainline-probe-1")
        enq_b = svc.enqueue(
            command_kind=kind, proposal_ref=prop_b["registration_id"],
            proposal_version=1, proposal_digest="e" * 64, actor=builder,
            subject_key_parts={"mainline_id": "mainline-probe-1",
                               "identity_cycle_id": "cycle-1"})
        assert enq_b["state"] == "PENDING_REVIEW"
        cmd_b = f"cmd-{kind.lower()}"
        svc.register_draft(
            draft_fields=_draft_fields(
                command_id=cmd_b, command_kind=kind,
                queue_version_id=enq_b["queue_version_id"],
                proposal_ref=prop_b["registration_id"], proposal_version=1,
                proposal_digest="e" * 64, submitter=builder,
                binding=binding,
                target_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,),
                review_matrix=(_PROBE_MATRIX_ENTRY,),
                readback_matrix=(_PROBE_MATRIX_ENTRY,)),
            builder=builder)
        _expect_error(
            lambda: svc.submit_review(
                proposal_ref=prop_b["registration_id"], proposal_version=1,
                proposal_digest="e" * 64, decision="CONFIRMED",
                reviewer=analyst, evidence_refs=("ev-probe",)),
            f"probe-review-confirm-{kind}", results)
        _expect_error(
            lambda: svc.approve(command_id=cmd_b, owner=approver,
                                decision="APPROVED"),
            f"probe-approve-{kind}", results)
        _expect_error(
            lambda: svc.approve(command_id=cmd_b, owner=approver,
                                decision="NOT_APPROVED"),
            f"probe-not-approve-{kind}", results)
        _expect_error(
            lambda: svc.execute(command_id=cmd_b, executor=executor,
                                auditor=auditor, builder=builder),
            f"probe-execute-{kind}", results)
        approvals_b = store.fetch_rows(
            "owner_approval_record", {"command_id": cmd_b})
        assert approvals_b == []
        state_b, _ = svc.derive_queue_state(enq_b["queue_version_id"])
        assert state_b == "PENDING_REVIEW"
        results.append((f"CMD-T03/T04-{kind}", "OK",
                        "probe draft registered; review-confirm / approve "
                        "/ not-approve / execute all refused, zero "
                        "approval records"))
    assert store.count_rows("command_ledger") == 0
    results.append(("ledger-still-empty", "OK",
                    "blocked kinds never enter CommandLedger"))

    # -- round-3 item 4: probe matrix enumeration + context pinned ----------
    svc.register_manual_proposal(
        command_kind="REVOKE_MAINLINE", proposer=manual,
        physical_subject_ref="subject-manual-1",
        payload={"note": "probe-r3"}, payload_digest="7" * 64,
        evidence_refs=("ev-manual-r3",))
    prop_b2 = svc.register_proposal(
        exact_key=ExactProposalKey("MANUAL_PROPOSER",
                                   "prop-revoke-matrix", "asset-v1"),
        proposal_kind="REVOKE_MAINLINE", proposal_source_kind="MANUAL",
        proposal_version=1, proposal_digest="7" * 64,
        producer_module="MANUAL_PROPOSER", producer=manual,
        target_identity_key="mainline-probe-7")
    enq_b2 = svc.enqueue(
        command_kind="REVOKE_MAINLINE",
        proposal_ref=prop_b2["registration_id"], proposal_version=1,
        proposal_digest="7" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-7",
                           "identity_cycle_id": "cycle-1"})
    assert enq_b2["state"] == "PENDING_REVIEW"
    _BAD_ENUM_ENTRY = (
        "REGISTRY_LIVE_IDENTITY", "M09",
        ("REGISTRY_LIVE_IDENTITY", "PRODUCED_IN_TRANSACTION", None,
         "APPLIED_LOCAL_DATE", None, "REGISTRY_LEDGER_AS_OF",
         "EQ_LEDGER_AS_OF", None, None, None),
        ("BLOCKED", "VERIFIED", (), (), (), None))
    _BAD_CTX_ENTRY = (
        "REGISTRY_LIVE_IDENTITY", "M09",
        ("REGISTRY_LIVE_IDENTITY", "CARRIED_EXPLICIT_VERSION", "snap-v1",
         "EXPLICIT_DATE", date(2026, 12, 18), "REGISTRY_LEDGER_AS_OF",
         "EQ_LEDGER_AS_OF", None, None, None),
        ("BLOCKED", "UNKNOWN", (), (), (), None))
    for label, bad_entry in (
            ("probe-matrix-enumeration-pinned", _BAD_ENUM_ENTRY),
            ("probe-matrix-context-pinned", _BAD_CTX_ENTRY)):
        _expect_error(
            lambda bad_entry=bad_entry, label=label: svc.register_draft(
                draft_fields=_draft_fields(
                    command_id=f"cmd-{label}",
                    command_kind="REVOKE_MAINLINE",
                    queue_version_id=enq_b2["queue_version_id"],
                    proposal_ref=prop_b2["registration_id"],
                    proposal_version=1, proposal_digest="7" * 64,
                    submitter=builder, binding=binding,
                    target_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                    affected_domains=(
                        SnapshotDomain.REGISTRY_LIVE_IDENTITY,),
                    review_matrix=(bad_entry,),
                    readback_matrix=(bad_entry,)),
                builder=builder),
            label, results)
        assert store.fetch_rows(
            "command_draft", {"command_id": f"cmd-{label}"}) == []
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-revoke-matrix", command_kind="REVOKE_MAINLINE",
            queue_version_id=enq_b2["queue_version_id"],
            proposal_ref=prop_b2["registration_id"], proposal_version=1,
            proposal_digest="7" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,),
            review_matrix=(_PROBE_MATRIX_ENTRY,),
            readback_matrix=(_PROBE_MATRIX_ENTRY,)),
        builder=builder)
    results.append(("probe-matrix-fixed-shape", "OK",
                    "enumeration VERIFIED and carried-version context "
                    "refused; the pinned fixed shape still registers"))

    # -- round-3 item 15: APPLIED residue closed by the ORIGINAL executor ---
    executor2 = ident("executor-2", "CMD_EXECUTOR")
    key_f1 = execution_idempotency_key(approval["approval_id"],
                                       "cmd-fade-1")
    store.insert_row("command_ledger", {
        "command_id": "cmd-fade-1",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-1",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": key_f1,
        "command_digest": draft["command_digest"],
        "approval_ref": approval["approval_id"],
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-fade-1",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    store.insert_row("applied_command_receipt", {
        "receipt_id": "rcpt-fade-1",
        "command_id": "cmd-fade-1",
        "command_group_id": None,
        "approval_ref": approval["approval_id"],
        "command_digest": draft["command_digest"],
        "execution_idempotency_key": key_f1,
        "publication_set_ref": "pubset-fade-1",
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "row_payload": {},
        "receipt_digest": "5" * 64,
    })
    out = svc.execute(command_id="cmd-fade-1", executor=executor2,
                      auditor=auditor, builder=builder)
    assert out["state"] == "APPLIED" and out["idempotent_replay"] is True
    residue_events = store.fetch_rows(
        "command_attempt_result_event", {"attempt_id": "att-residue-1"})
    assert len(residue_events) == 1
    assert residue_events[0]["result_status"] == "SUCCEEDED"
    assert residue_events[0]["recorded_by_principal_id"] == \
        executor["principal_id"]
    results.append(("applied-residue-closed-by-original-executor", "OK",
                    "APPLIED replay by a different executor closes the "
                    "APPLYING residue with a SUCCEEDED event recorded "
                    "by the attempt's original executor, under the "
                    "environment lock"))

    # -- CMD-T05a: CHANGE_SCOPE closed at every path --------------------------
    audit = svc.reject_permanently_blocked(
        command_kind="CHANGE_SCOPE", actor=auditor)
    results.append(("CMD-T05a", "OK", audit["failed_audit_id"]))
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CHANGE_SCOPE", proposal_ref=pref,
            proposal_version=1, proposal_digest="a" * 64, actor=builder,
            subject_key_parts={"mainline_id": "mainline-probe-1",
                               "identity_cycle_id": "cycle-1",
                               "expected_parent_scope_version": "scope-v1"}),
        "change-scope-enqueue-closed", results)
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-change-scope", command_kind="CHANGE_SCOPE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version=1,
                proposal_digest="a" * 64, submitter=builder,
                binding=binding, target_domain=SnapshotDomain.LIVE_SCOPE,
                affected_domains=(SnapshotDomain.LIVE_SCOPE,)),
            builder=builder),
        "change-scope-draft-closed", results)

    # -- digest mismatch at execution (deterministic rejection trio) ----------
    key3 = ExactProposalKey("M09", "prop-fade-2", "asset-v1")
    prop3 = svc.register_proposal(
        exact_key=key3, proposal_kind="E3_FADE_R1",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="1" * 64, producer_module="M09", producer=producer)
    enq3 = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref=prop3["registration_id"],
        proposal_version=1, proposal_digest="1" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-2",
                           "identity_cycle_id": "cycle-1"})
    review3 = svc.submit_review(
        proposal_ref=prop3["registration_id"], proposal_version=1,
        proposal_digest="1" * 64, decision="CONFIRMED", reviewer=analyst,
        evidence_refs=("ev-3",))
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-fade-2", command_kind="CONFIRM_FADE",
            queue_version_id=enq3["queue_version_id"],
            proposal_ref=prop3["registration_id"], proposal_version=1,
            proposal_digest="1" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review3["review_id"]),
        builder=builder)
    svc.approve(command_id="cmd-fade-2", owner=approver, decision="APPROVED")
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."owner_approval_record" '
                "SET command_digest = %s WHERE command_id = %s",
                ("9" * 64, "cmd-fade-2"))
    # Round-2 item 14: the tampered approval digest is caught by the
    # SS3.13 step-2 foreign-digest scan -- which now includes the
    # approval record and the decision events -- BEFORE any step-3
    # short-circuit or the step-5 equality gate.  The refusal writes an
    # ADMISSION_REJECTION audit and leaves the original objects
    # untouched (no attempt, no trio, queue state unchanged).
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-2", executor=executor,
                            auditor=auditor, builder=builder),
        "execution-digest-mismatch", results)
    refusals = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-2",
         "failure_class": "ADMISSION_REJECTION",
         "failure_code": "FOREIGN_DIGEST_REFUSAL"})
    assert refusals, "step-2 foreign-digest refusal audit missing"
    assert store.fetch_rows(
        "command_attempt", {"command_id": "cmd-fade-2"}) == []
    state, _ = svc.derive_queue_state(enq3["queue_version_id"])
    assert state == "OWNER_APPROVED"
    results.append(("execution-digest-mismatch", "OK",
                    "tampered approval digest refused at SS3.13 step 2 "
                    "(foreign-digest), original objects untouched"))

    # -- CAS conflict -> requeue (guard domains derived from the draft) -------
    key4 = ExactProposalKey("M09", "prop-fade-3", "asset-v1")
    prop4 = svc.register_proposal(
        exact_key=key4, proposal_kind="E3_FADE_R1",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="2" * 64, producer_module="M09", producer=producer)
    enq4 = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref=prop4["registration_id"],
        proposal_version=1, proposal_digest="2" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-3",
                           "identity_cycle_id": "cycle-1"})
    review4 = svc.submit_review(
        proposal_ref=prop4["registration_id"], proposal_version=1,
        proposal_digest="2" * 64, decision="CONFIRMED", reviewer=analyst,
        evidence_refs=("ev-4",))
    parent_as_of = datetime(2026, 12, 17, tzinfo=timezone.utc)
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-fade-3", command_kind="CONFIRM_FADE",
            queue_version_id=enq4["queue_version_id"],
            proposal_ref=prop4["registration_id"], proposal_version=1,
            proposal_digest="2" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review4["review_id"],
            parent_ledger_as_of=parent_as_of),
        builder=builder)
    svc.approve(command_id="cmd-fade-3", owner=approver, decision="APPROVED")
    store.insert_row("command_ledger", {
        "command_id": "cmd-prior-applied",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-3",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": execution_idempotency_key(
            "appr-prior", "cmd-prior-applied"),
        "approval_ref": "appr-prior",
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-prior",
        "cmd_applied_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref": executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    out = svc.execute(command_id="cmd-fade-3", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED" and out["failure_code"] == "CAS_CONFLICT"
    new_qv = store.fetch_one(
        "queue_version_registration",
        {"queue_version_id": out["new_queue_version_id"]})
    assert int(new_qv["queue_generation"]) == 2
    assert new_qv["prior_queue_version_id"] == enq4["queue_version_id"]
    assert new_qv["requeue_reason"] == "CAS_CONFLICT_REQUEUE"
    new_events = store.fetch_rows(
        "queue_version_event",
        {"queue_version_id": out["new_queue_version_id"]}, order_by="seq")
    assert new_events[0]["event_kind"] == "ENQUEUED_PENDING"
    assert new_events[0]["requeue_reason"] == "CAS_CONFLICT_REQUEUE"
    assert new_events[0]["prior_queue_version_id"] == enq4["queue_version_id"]
    state, _ = svc.derive_queue_state(enq4["queue_version_id"])
    assert state == "COMMAND_BLOCKED"
    results.append(("cas-conflict-requeue", "OK",
                    "generation 2 registered, zero inheritance"))

    # -- round-3 item 14: foreign ledger / receipt under this key -----------
    enq_f4, draft_f4, approval_f4 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-4",
        command_id="cmd-fade-4", mainline_id="mainline-probe-4",
        digest="8" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    key_f4 = execution_idempotency_key(approval_f4["approval_id"],
                                       "cmd-fade-4")
    store.insert_row("command_ledger", {
        "command_id": "cmd-foreign-planted",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-foreign",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": key_f4,
        "approval_ref": "appr-foreign",
        "conflict_domains": [],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-foreign",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": []},
        "command_ledger_digest": "4" * 64,
    })
    store.insert_row("applied_command_receipt", {
        "receipt_id": "rcpt-foreign",
        "command_id": "cmd-foreign-planted",
        "command_group_id": None,
        "approval_ref": "appr-foreign",
        "command_digest": draft_f4["command_digest"],
        "execution_idempotency_key": key_f4,
        "publication_set_ref": "pubset-foreign",
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "row_payload": {},
        "receipt_digest": "5" * 64,
    })
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-4", executor=executor,
                            auditor=auditor, builder=builder),
        "foreign-ledger-missing-digest-refused", results)
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."command_ledger" '
                "SET command_digest = %s WHERE command_id = %s",
                (draft_f4["command_digest"], "cmd-foreign-planted"))
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-4", executor=executor,
                            auditor=auditor, builder=builder),
        "foreign-object-identity-refused", results)
    foreign_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-4",
         "failure_class": "ADMISSION_REJECTION"})
    foreign_codes = {r["failure_code"] for r in foreign_audits}
    assert "FOREIGN_DIGEST_REFUSAL" in foreign_codes, foreign_codes
    assert "FOREIGN_OBJECT_REFUSAL" in foreign_codes, foreign_codes
    results.append(("foreign-object-refusal-audits", "OK",
                    "missing ledger digest refused; foreign ledger + "
                    "receipt with matching digests refused on identity "
                    "fields; APPLIED is never replayed for them"))

    # -- round-3 item 16: BLOCKED replay must not mask inconsistency --------
    enq_f5, draft_f5, approval_f5 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-5",
        command_id="cmd-fade-5", mainline_id="mainline-probe-5",
        digest="d" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    key_f5 = execution_idempotency_key(approval_f5["approval_id"],
                                       "cmd-fade-5")

    def _plant_attempt(attempt_id, started):
        store.insert_row("command_attempt", {
            "attempt_id": attempt_id,
            "group_attempt_id": None,
            "command_group_id": None,
            "command_id": "cmd-fade-5",
            "execution_idempotency_key": key_f5,
            "command_digest": draft_f5["command_digest"],
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": "CMD_EXECUTOR",
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "environment_binding_digest": binding.binding_digest,
            "attempt_started_at": started,
            "attempt_digest": digest_of("CommandAttempt", {
                "attempt_id": attempt_id,
                "attempt_started_at": started,
                "command_digest": draft_f5["command_digest"],
                "command_group_id": None,
                "command_id": "cmd-fade-5",
                "environment_binding": binding,
                "execution_idempotency_key": key_f5,
                "executor_principal_id": executor["principal_id"],
                "executor_principal_kind": "CMD_EXECUTOR",
                "executor_verified_identity_ref":
                    executor["identity_registration_id"],
                "group_attempt_id": None,
            }),
        })

    def _plant_result(attempt_id, event_id, status, termination,
                      recorded_by, receipt_ref=None,
                      failure_audit_ref=None):
        fields = {
            "attempt_id": attempt_id,
            "attempt_result_event_id": event_id,
            "attempt_termination_kind": termination,
            "command_group_id": None,
            "command_id": "cmd-fade-5",
            "execution_idempotency_key": key_f5,
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": "CMD_EXECUTOR",
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "failure_audit_ref": failure_audit_ref,
            "finished_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
            "group_attempt_id": None,
            "receipt_ref": receipt_ref,
            "recorded_by_principal_id": recorded_by["principal_id"],
            "recorded_by_principal_kind": recorded_by["principal_kind"],
            "recorded_by_verified_identity_ref":
                recorded_by["identity_registration_id"],
            "result_status": status,
        }
        row = dict(fields)
        row["result_digest"] = digest_of(
            "CommandAttemptResultEvent", fields)
        store.insert_row("command_attempt_result_event", row)

    _plant_attempt("att-mask-blocked",
                   datetime(2026, 12, 18, tzinfo=timezone.utc))
    mask_audit = svc._failed_audit(
        command_id="cmd-fade-5", attempt_id="att-mask-blocked",
        attempt_kind="COMMAND_ATTEMPT", failure_class="EXECUTION_FAILURE",
        failure_code="CAS_CONFLICT", failure_outcome="BLOCKED",
        failure_detail_ref="SS5.3:probe-mask", principal=auditor,
        rollback_confirmed=True)
    _plant_result("att-mask-blocked", "arev-mask-blocked", "BLOCKED",
                  "DETERMINISTIC_REJECTION", auditor,
                  failure_audit_ref=mask_audit["failed_audit_id"])
    _plant_attempt("att-mask-succeeded",
                   datetime(2026, 12, 18, tzinfo=timezone.utc))
    _plant_result("att-mask-succeeded", "arev-mask-succeeded",
                  "SUCCEEDED", "NORMAL_COMPLETION", executor,
                  receipt_ref="rcpt-ghost")
    try:
        svc.execute(command_id="cmd-fade-5", executor=executor,
                    auditor=auditor, builder=builder)
    except CmdContractError as exc:
        assert "SUCCEEDED but no CommandLedger" in str(exc), exc
    else:
        raise AssertionError(
            "item 16: BLOCKED replay masked a SUCCEEDED attempt with "
            "no ledger row")
    results.append(("blocked-replay-no-longer-masks-inconsistency", "OK",
                    "full consistency scan precedes terminal replay: "
                    "SUCCEEDED-without-ledger surfaces despite an "
                    "earlier BLOCKED attempt"))

    # -- round-3 S2: approved_command_item_id readback verified -------------
    enq_f6, draft_f6, approval_f6 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-6",
        command_id="cmd-fade-6", mainline_id="mainline-probe-6",
        digest="e" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."owner_approval_record" '
                "SET approved_command_item_id = %s "
                "WHERE command_id = %s",
                ("cmd-swapped", "cmd-fade-6"))
    try:
        svc.execute(command_id="cmd-fade-6", executor=executor,
                    auditor=auditor, builder=builder)
    except CmdContractError as exc:
        assert "approved_command_item_id" in str(exc), exc
    else:
        raise AssertionError(
            "S2: divergent approved_command_item_id readback was not "
            "refused")
    results.append(("approved-item-readback-verified", "OK",
                    "execution refuses a stored approved_command_item_id "
                    "that differs from command_id, before key derivation"))

    # -- round-3 item 18: invalid parent_ledger_as_of finalised -------------
    enq_f7, draft_f7, approval_f7 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-7",
        command_id="cmd-fade-7", mainline_id="mainline-probe-8",
        digest="f" * 64, parent_as_of="not-a-timestamp")
    out = svc.execute(command_id="cmd-fade-7", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "INVALID_PARENT_LEDGER_AS_OF"
    state, _ = svc.derive_queue_state(enq_f7["queue_version_id"])
    assert state == "COMMAND_BLOCKED"
    results.append(("invalid-parent-as-of-audited-finalisation", "OK",
                    "unparseable parent_ledger_as_of receives the "
                    "audited deterministic-rejection trio instead of a "
                    "bare ValueError"))

    # -- pool direct ruling + SS3.10 withdrawal --------------------------------
    key5 = ExactProposalKey("M11", "prop-admit-1", "asset-v1")
    prop5 = svc.register_proposal(
        exact_key=key5, proposal_kind="ADMISSION_PROPOSED",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="5" * 64, producer_module="M11", producer=producer,
        qualification_domain="MAINLINE")
    enq5 = svc.enqueue(
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_ref=prop5["registration_id"], proposal_version=1,
        proposal_digest="5" * 64, actor=builder,
        subject_key_parts={"qualification_key": "qual-probe-1",
                           "previous_qualification_segment_id": None})
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-admit-1",
            command_kind="ADMIT_POOL_QUALIFICATION",
            queue_version_id=enq5["queue_version_id"],
            proposal_ref=prop5["registration_id"], proposal_version=1,
            proposal_digest="5" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            affected_domains=(SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                              SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE)),
        builder=builder)
    approval5 = svc.approve(
        command_id="cmd-admit-1", owner=approver, decision="APPROVED",
        review_mode="OWNER_DIRECT_RULING",
        direct_ruling_basis_refs=("basis-admit-1",),
        direct_ruling_declaration="pool major matter direct ruling")
    assert approval5["review_mode"] == "OWNER_DIRECT_RULING"
    state, _ = svc.derive_queue_state(enq5["queue_version_id"])
    assert state == "OWNER_APPROVED"
    results.append(("pool-direct-ruling", "OK",
                    "OWNER_APPROVED_DIRECT without any review"))
    _expect_error(
        lambda: svc.execute(command_id="cmd-admit-1", executor=executor,
                            auditor=auditor, builder=builder),
        "direct-ruling-execute-fail-closed", results)
    event = svc.withdraw_approval(command_id="cmd-admit-1", owner=approver,
                                  reason_ref="probe-withdraw")
    assert event["decision_kind"] == "WITHDRAW_BEFORE_EXECUTION"
    state, _ = svc.derive_queue_state(enq5["queue_version_id"])
    assert state == "WITHDRAWN"
    out = svc.execute(command_id="cmd-admit-1", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "WITHDRAWN"
    results.append(("withdrawal-terminal-short-circuit", "OK",
                    "SS3.10 lock-checked withdrawal; execute returns the "
                    "original terminal state"))

    # -- ESTABLISH hard gate (issue #15 ruling, self-report item 2) ------------
    key6 = ExactProposalKey("M08", "prop-establish-1", "asset-v1")
    prop6 = svc.register_proposal(
        exact_key=key6, proposal_kind="PROPOSE_NEW_MAINLINE",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="6" * 64, producer_module="M08", producer=producer,
        identity_classification="FIRST_TIME",
        recommendation_action="PROPOSE_NEW_MAINLINE",
        target_identity_key="mainline-probe-9")
    enq6 = svc.enqueue(
        command_kind="ESTABLISH_MAINLINE",
        proposal_ref=prop6["registration_id"], proposal_version=1,
        proposal_digest="6" * 64, actor=builder,
        root_identity_refs=("root-probe-1",))
    review6 = svc.submit_review(
        proposal_ref=prop6["registration_id"], proposal_version=1,
        proposal_digest="6" * 64, decision="CONFIRMED", reviewer=analyst,
        evidence_refs=("ev-6",))
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-establish-1", command_kind="ESTABLISH_MAINLINE",
            queue_version_id=enq6["queue_version_id"],
            proposal_ref=prop6["registration_id"], proposal_version=1,
            proposal_digest="6" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE),
            review_ref=review6["review_id"]),
        builder=builder)
    _expect_error(
        lambda: svc.approve(command_id="cmd-establish-1", owner=approver,
                            decision="APPROVED"),
        "establish-approval-hard-gate", results)
    results.append(("establish-gate", "OK",
                    "ESTABLISH approval refused until slice-2 Root grid"))

    # -- public 0/0/0 + pre-existing tables untouched ---------------------------
    public_after = _public_snapshot(store)
    assert public_after["cmd_tables_in_public"] == 0
    assert public_after["counts"] == public_before["counts"], \
        (public_before, public_after)
    results.append(("public-0/0/0", "OK",
                    "all 22 CMD table names absent from public; "
                    "pre-existing public tables' row counts unchanged: "
                    f"{public_after['counts']}"))

    return {"ok": True, "schema": SCHEMA,
            "binding_digest": binding.binding_digest,
            "steps": results}


if __name__ == "__main__":
    if os.environ.get("ALPHAPILOT_CMD_SLICE1_PROBE") != "1":
        raise SystemExit("ALPHAPILOT_CMD_SLICE1_PROBE=1 required")
    try:
        outcome = run_probe()
    except SchemaExistsError as exc:
        raise SystemExit(str(exc))
    for label, status, detail in outcome["steps"]:
        print(f"{status:9s} {label:36s} {detail}")
    print("PROBE OK", outcome["schema"], outcome["binding_digest"])
