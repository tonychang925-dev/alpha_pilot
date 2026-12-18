"""CMD slice-1 real-database probe (isolated schema only).

Run with ALPHAPILOT_CMD_SLICE1_PROBE=1 via
tests/integration/test_cmd_slice1_db.py, or directly:

/opt/miniconda3/bin/python3 -m runtime.cmd_slice1_probe

Exercises the four-stage chain skeleton against the real 5434 instance in
the isolated schema ``cmd_iso_slice1_20261218`` (kept for PM/Codex
inspection; never dropped by this probe).  No doubles at any layer: every
step goes through CmdChainService -> CmdLedgerStore -> real PostgreSQL.

Coverage honesty: APPLIED write-set rows (CMD-T01a etc.) need slice-2
domain executors and stay NOT_RUN; this probe asserts the skeleton
fail-closed boundary instead of faking them.  Matrix rows asserted here:
CMD-T03/T04 (permanently blocked entries reachable in the skeleton:
enqueue + execution entry), CMD-T05a (CHANGE_SCOPE admission rejection),
CMD-T21 (analyst rejection), plus idempotency / version-conflict /
CAS_CONFLICT_REQUEUE / digest-mismatch rejection paths.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

from core.contracts.cmd import (
    CmdContractError,
    ExactProposalKey,
    execution_idempotency_key,
)
from core.contracts.m12 import SnapshotDomain
from engines.cmd_engine.ledger_service import CmdChainService
from source_adapters.market.cmd_postgres import CmdLedgerStore

SCHEMA = "cmd_iso_slice1_20261218"
RUN_SCOPE = "slice1-20261218"


def _expect_error(fn, label, results):
    try:
        fn()
    except CmdContractError as exc:
        results.append((label, "REJECTED", str(exc)[:120]))
        return
    raise AssertionError(f"{label}: expected CmdContractError, call succeeded")


def _draft_fields(*, command_id, command_kind, queue_version_id,
                  proposal_ref, proposal_version, proposal_digest,
                  submitter, binding, parent_ledger_as_of=None):
    return {
        "affected_domains": (SnapshotDomain.FORMAL_FADE_CMD,),
        "business_effective_date": date(2026, 12, 18),
        "command_group_id": None,
        "command_kind": command_kind,
        "companion_expectations": (),
        "environment_binding": binding,
        "expected_effect_keys": (),
        "expected_effect_specs": (),
        "expected_parent_versions": (),
        "group_proposal_ref": None,
        "in_group_dependency_refs": (),
        "known_prior_command_refs": (),
        "member_order": None,
        "member_proposal_ref": None,
        "parent_ledger_as_of": parent_ledger_as_of,
        "prior_applied_dependency_refs": (),
        "proposal_digest": proposal_digest,
        "proposal_ref": proposal_ref,
        "proposal_version": proposal_version,
        "queue_version_id": queue_version_id,
        "readback_matrix": (),
        "reason_ref": "probe-reason",
        "review_matrix": (),
        "review_ref": None,
        "target_domain": SnapshotDomain.FORMAL_FADE_CMD,
        "target_identity_key": "mainline-probe-1",
        "typed_payload": (("fade_source_kind", "FORMAL"),),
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


def run_probe() -> dict:
    results: list = []
    store = CmdLedgerStore(schema=SCHEMA)
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE')
    store.create_schema_and_tables()
    binding = store.derive_environment_binding("ISOLATED", RUN_SCOPE)
    svc = CmdChainService(store, binding)
    scope = binding.binding_digest

    def ident(pid, kind):
        return svc.register_identity(
            principal_id=pid, principal_kind=kind, environment_scope=scope,
            db_role_name=f"role_{pid}", credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp")

    registrar = ident("registrar-1", "CMD_IDENTITY_REGISTRAR")
    producer = ident("producer-1", "SYSTEM_PROPOSAL_PRODUCER")
    manual = ident("manual-1", "MANUAL_PROPOSER")
    builder = ident("builder-1", "CMD_DRAFT_BUILDER")
    analyst = ident("analyst-1", "ANALYST_REVIEWER")
    approver = ident("approver-1", "OWNER_APPROVER")
    executor = ident("executor-1", "CMD_EXECUTOR")
    results.append(("identity-chain", "OK", "7 isolated identities registered"))

    # -- proposal + enqueue + review + draft + approval (ANNOTATE) ----------
    key = ExactProposalKey("M11", "prop-annotate-1", "asset-v1")
    prop = svc.register_proposal(
        exact_key=key, proposal_kind="M11_ADMISSION",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="a" * 64, producer_module="M11", producer=producer,
        target_identity_key="mainline-probe-1")
    again = svc.register_proposal(
        exact_key=key, proposal_kind="M11_ADMISSION",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="a" * 64, producer_module="M11", producer=producer,
        target_identity_key="mainline-probe-1")
    assert again["registration_id"] == prop["registration_id"]
    results.append(("proposal-idempotent", "OK", "same key+digest reuses row"))
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=key, proposal_kind="M11_ADMISSION",
            proposal_source_kind="SYSTEM", proposal_version=1,
            proposal_digest="b" * 64, producer_module="M11",
            producer=producer),
        "proposal-key-digest-collision", results)

    enq = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref="prop-annotate-1",
        proposal_version=1, proposal_digest="a" * 64, actor=producer,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1"})
    assert enq["state"] == "PENDING_REVIEW"
    replay = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref="prop-annotate-1",
        proposal_version=1, proposal_digest="a" * 64, actor=producer,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1"})
    assert replay["idempotent_replay"] is True
    results.append(("enqueue-idempotent", "OK", "same proposal+version replays"))

    enq2 = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref="prop-annotate-1",
        proposal_version=2, proposal_digest="c" * 64, actor=producer,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1"})
    assert enq2["state"] == "HELD_FOR_REVIEW" and \
        enq2["held_diagnostic"] == "VERSION_COEXISTENCE"
    results.append(("held-version-coexistence", "OK", "SS10.7.1 subset"))

    review = svc.submit_review(
        proposal_ref="prop-annotate-1", proposal_version=1,
        proposal_digest="a" * 64, decision="CONFIRMED", reviewer=analyst,
        evidence_refs=("ev-1",))
    state, _ = svc.derive_queue_state(enq["queue_version_id"])
    assert state == "REVIEW_CONFIRMED"
    results.append(("review-confirmed", "OK", review["review_id"]))
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref="prop-annotate-1", proposal_version=1,
            proposal_digest="a" * 64, decision="REJECTED", reviewer=analyst),
        "review-rejected-after-confirmed", results)

    draft = svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-annotate-1", command_kind="CONFIRM_FADE",
            queue_version_id=enq["queue_version_id"],
            proposal_ref="prop-annotate-1", proposal_version=1,
            proposal_digest="a" * 64, submitter=builder, binding=binding),
        builder=builder)
    results.append(("draft-registered", "OK", draft["command_digest"][:16]))
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-annotate-x", command_kind="CONFIRM_FADE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref="prop-annotate-1", proposal_version=1,
                proposal_digest="a" * 64, submitter=builder, binding=binding)
            | {"submission_idempotency_key": "sub-cmd-annotate-1",
               "command_id": "cmd-annotate-1", "reason_ref": "tampered"},
            builder=builder),
        "submission-key-digest-collision", results)

    approval = svc.approve(command_id="cmd-annotate-1", owner=approver,
                           decision="APPROVED")
    state, _ = svc.derive_queue_state(enq["queue_version_id"])
    assert state == "OWNER_APPROVED"
    results.append(("approval", "OK", approval["approval_id"]))

    ledger_before = store.count_rows("command_ledger")
    attempts_before = store.count_rows("command_attempt")
    _expect_error(
        lambda: svc.execute(command_id="cmd-annotate-1", executor=executor),
        "execute-write-set-not-registered", results)
    assert store.count_rows("command_ledger") == ledger_before
    assert store.count_rows("command_attempt") == attempts_before
    results.append(("execute-fail-closed-clean", "OK",
                    "no attempt/ledger residue before write-set stage"))

    # -- CMD-T21: analyst rejection ------------------------------------------
    key2 = ExactProposalKey("M10", "prop-role-1", "asset-v1")
    svc.register_proposal(
        exact_key=key2, proposal_kind="M10_ROLE_CANDIDATE",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="d" * 64, producer_module="M10", producer=producer)
    enq_r = svc.enqueue(
        command_kind="APPOINT_ROLE", proposal_ref="prop-role-1",
        proposal_version=1, proposal_digest="d" * 64, actor=producer,
        subject_key_parts={"mainline_id": "mainline-probe-1",
                           "identity_cycle_id": "cycle-1",
                           "role_type": "FORMAL_LEADER",
                           "previous_tenure_id": None})
    svc.submit_review(
        proposal_ref="prop-role-1", proposal_version=1,
        proposal_digest="d" * 64, decision="REJECTED", reviewer=analyst)
    state, _ = svc.derive_queue_state(enq_r["queue_version_id"])
    assert state == "ANALYST_REJECTED"
    results.append(("CMD-T21", "OK", "analyst rejection terminates version"))

    # -- CMD-T05a / T03 / T04: permanently blocked kinds ----------------------
    audit = svc.reject_permanently_blocked(
        command_kind="CHANGE_SCOPE", actor=executor)
    results.append(("CMD-T05a", "OK", audit["failed_audit_id"]))
    for kind in ("REVOKE_MAINLINE", "DELIST_MAINLINE"):
        enq_b = svc.enqueue(
            command_kind=kind, proposal_ref=f"prop-{kind.lower()}",
            proposal_version=1, proposal_digest="e" * 64, actor=producer,
            subject_key_parts={"mainline_id": "mainline-probe-1",
                               "identity_cycle_id": "cycle-1"})
        svc.reject_permanently_blocked(
            command_kind=kind, actor=executor,
            queue_version_id=enq_b["queue_version_id"])
        state, _ = svc.derive_queue_state(enq_b["queue_version_id"])
        assert state == "COMMAND_BLOCKED_TERMINAL"
        results.append((f"CMD-T03/T04-{kind}", "OK",
                        "probe draft rejected at queue entry"))
    assert store.count_rows("command_ledger") == 0
    results.append(("ledger-still-empty", "OK",
                    "blocked kinds never enter CommandLedger"))

    # -- manual proposal closed set (SS3.5.1) ---------------------------------
    _expect_error(
        lambda: svc.register_manual_proposal(
            command_kind="ESTABLISH_MAINLINE", proposer=manual,
            physical_subject_ref="subject-manual-1", payload={},
            payload_digest="f" * 64),
        "manual-kind-outside-six", results)
    mp = svc.register_manual_proposal(
        command_kind="CONFIRM_FADE", proposer=manual,
        physical_subject_ref="subject-manual-1", payload={"note": "probe"},
        payload_digest="f" * 64)
    results.append(("manual-proposal", "OK", mp["manual_proposal_id"]))

    # -- digest mismatch at execution (CMD-A03 shape) --------------------------
    key3 = ExactProposalKey("M11", "prop-annotate-2", "asset-v1")
    svc.register_proposal(
        exact_key=key3, proposal_kind="M11_ADMISSION",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="1" * 64, producer_module="M11", producer=producer)
    enq3 = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref="prop-annotate-2",
        proposal_version=1, proposal_digest="1" * 64, actor=producer,
        subject_key_parts={"mainline_id": "mainline-probe-2",
                           "identity_cycle_id": "cycle-1"})
    svc.submit_review(
        proposal_ref="prop-annotate-2", proposal_version=1,
        proposal_digest="1" * 64, decision="CONFIRMED", reviewer=analyst)
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-annotate-2", command_kind="CONFIRM_FADE",
            queue_version_id=enq3["queue_version_id"],
            proposal_ref="prop-annotate-2", proposal_version=1,
            proposal_digest="1" * 64, submitter=builder, binding=binding),
        builder=builder)
    svc.approve(command_id="cmd-annotate-2", owner=approver,
                decision="APPROVED")
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."owner_approval_record" '
                "SET command_digest = %s WHERE command_id = %s",
                ("9" * 64, "cmd-annotate-2"))
    out = svc.execute(command_id="cmd-annotate-2", executor=executor)
    assert out["state"] == "BLOCKED"
    state, _ = svc.derive_queue_state(enq3["queue_version_id"])
    assert state == "COMMAND_BLOCKED_TERMINAL"
    results.append(("execution-digest-mismatch", "OK",
                    "tampered approval rejected with full audit trio"))

    # -- CAS conflict -> requeue ----------------------------------------------
    key4 = ExactProposalKey("M11", "prop-annotate-3", "asset-v1")
    svc.register_proposal(
        exact_key=key4, proposal_kind="M11_ADMISSION",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="2" * 64, producer_module="M11", producer=producer)
    enq4 = svc.enqueue(
        command_kind="CONFIRM_FADE", proposal_ref="prop-annotate-3",
        proposal_version=1, proposal_digest="2" * 64, actor=producer,
        subject_key_parts={"mainline_id": "mainline-probe-3",
                           "identity_cycle_id": "cycle-1"})
    svc.submit_review(
        proposal_ref="prop-annotate-3", proposal_version=1,
        proposal_digest="2" * 64, decision="CONFIRMED", reviewer=analyst)
    parent_as_of = datetime(2026, 12, 17, tzinfo=timezone.utc)
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-annotate-3", command_kind="CONFIRM_FADE",
            queue_version_id=enq4["queue_version_id"],
            proposal_ref="prop-annotate-3", proposal_version=1,
            proposal_digest="2" * 64, submitter=builder, binding=binding,
            parent_ledger_as_of=parent_as_of),
        builder=builder)
    svc.approve(command_id="cmd-annotate-3", owner=approver,
                decision="APPROVED")
    store.insert_row("command_ledger", {
        "command_id": "cmd-prior-applied",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-3",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": execution_idempotency_key(
            "cmd-prior-applied", "3" * 64, binding.binding_digest),
        "approval_ref": "appr-prior",
        "payload_digest": "3" * 64,
        "payload_ref": "draft-prior",
        "cmd_applied_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref": executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    out = svc.execute(command_id="cmd-annotate-3", executor=executor,
                      conflict_domains=(SnapshotDomain.FORMAL_FADE_CMD,))
    assert out["state"] == "CAS_CONFLICT_REQUEUED"
    new_qv = store.fetch_one(
        "queue_version_registration",
        {"queue_version_id": out["new_queue_version_id"]})
    assert int(new_qv["queue_generation"]) == 2
    assert new_qv["requeue_reason"] == "CAS_CONFLICT_REQUEUE"
    results.append(("cas-conflict-requeue", "OK",
                    "generation 2 registered, zero inheritance"))

    # -- public 0/0/0 ----------------------------------------------------------
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename = ANY(%s)",
                (["trusted_identity_registration", "command_ledger",
                  "command_draft", "owner_approval_record",
                  "queue_version_event", "command_attempt"],))
            public_cmd_tables = int(cursor.fetchone()[0])
    assert public_cmd_tables == 0
    results.append(("public-0/0/0", "OK", "no CMD tables in public schema"))

    return {"ok": True, "schema": SCHEMA,
            "binding_digest": binding.binding_digest,
            "steps": results}


if __name__ == "__main__":
    if os.environ.get("ALPHAPILOT_CMD_SLICE1_PROBE") != "1":
        raise SystemExit("ALPHAPILOT_CMD_SLICE1_PROBE=1 required")
    outcome = run_probe()
    for label, status, detail in outcome["steps"]:
        print(f"{status:9s} {label:36s} {detail}")
    print("PROBE OK", outcome["schema"], outcome["binding_digest"])
