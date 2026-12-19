"""CMD slice-1 real-database probe (isolated schema only).

Run with ALPHAPILOT_CMD_SLICE1_PROBE=1 via
tests/integration/test_cmd_slice1_db.py, or directly:

/opt/miniconda3/bin/python3 -m runtime.cmd_slice1_probe

Exercises the four-stage chain skeleton against the real 5434 instance in
the isolated schema ``cmd_iso_slice1_r34_20261219`` (round-11 repair run;
r33 is the round-11 second attempt's record -- every step
passed, but its legacy scratch still carried the fixed
r33_legacykey name that run created and preserved, and the
round-11 Major-2 fresh-schema integration run then collided
with that preserved scratch; the scratch name now derives
from the run's own schema -- and
r32 is the round-11 first attempt's record -- every main-schema
step through the round-11 dependency steps passed and it
stopped at the legacy-scratch step, whose scratch name still
pointed at the preserved r30 scratch -- and r30 is the round-10 repair run;
r29 is the round-10 first attempt's record -- it reached the
r10a step, where the class leg's refusal audit collided with
the planted refusal-shaped row under the (attempt_id,
failure_class) unique index; the refusal write now resolves
that occupancy and still raises the contract refusal -- and
r27 and r28 are set aside as records whose artifacts contain
only the round-9 step set (r27 stopped before the legacy
step; r28 completed but likewise holds no round-10
artifacts) -- and r26 is the round-9 repair run, and r23
is the round-8 third attempt's record -- it reached
the replanted r8g step, which re-registered executor-2 and
received the redacted replay row (identity ref None); the
step now reuses the executor2 actor registered earlier in
the probe -- and r22 is the round-8 second attempt's record -- it reached
the r8g step, whose first plant (a second registration row
for the same executor principal) broke the entry _verify
fetch_one uniqueness; the step was replanted with a
different legitimate executor -- and r21 is the round-8
first attempt's record -- it reached the
round-6 supplement FAILED-evidence step, whose expected audit
detail named the evidence-principal leg; the round-8 item-4
binding leg (evidence principal trio == recorded_by trio)
refuses that plant first, and the step now asserts the binding
leg -- and r20 is the round-7 repair run, and r19 is the round-7 first attempt's
record -- it reached the
legacy-schema supplement-2 step, where the planted non-dict
exact_proposal_key was passed to the store unencoded and
PostgreSQL rejected it as invalid JSON; every main-schema step
before that point had passed -- and r18 is the round-6 repair
run, and
the r1/r2 schemas are preserved untouched as earlier delivery evidence,
r3 remains as the aborted first repair attempt's record, r4 as a
complete run whose two review rejections fired at the evidence gate
rather than the labelled gate, r5 as the round-2 repair run, r6 as
the round-3 repair run, r7 as the round-4 first attempt's record
(it crashed at the first approval digest because stored matrix
entries read back as JSON lists, the gap the round-4 _retuple fix
closes), r8 as the second attempt's record (it reached the pool
direct-ruling execution step, where the missing-parent disposition
was then settled as admission-audit-plus-error instead of a terminal
finalisation), and r9 as the round-4 repair run, and r10 as the
round-5 first attempts' record (two aborted attempts before the
first step completed: a DDL format-string defect and a seed-row
shape defect, both fixed in the code; its tables stand created and
empty), and r11 as the third attempt's record (it reached the
identity replay gates, where one step's expected message substring
named the wrong gate's text), and r12 as the fourth attempt's
record (it reached the MANUAL / reuse registration paths, where
the round-5 in-transaction marker exceptions were re-wrapped by
the store's connection layer; the markers now subclass
CmdContractError so they pass through), and r13 as the fifth
attempt's record (it reached the draft digest gate, where one
step's expected substring named the idempotency gate instead of
the digest gate that actually fires), and r14 as the sixth
attempt's record (it reached the CMD-T03/T04 probe-kind gates,
where the approve steps' expected substring named the queue-state
gate instead of the permanently-blocked approval entry), and r15
as the seventh attempt's record (it reached the pool direct-ruling
execution, whose step still expected the round-4 missing-parent
refusal; with a real parent the command is finalised CAS_CONFLICT
by the planted prior-applied row, and the withdrawal flow moved to
its own chain), and r16 as the round-5 repair run proper (delivered
at f230ba68; Mira's round-5 review, comment 7839082217, returned
NOT PASS with nine required fixes).  Round 6 (comment 7839082217):
the SS3.13 step-3 scan is completed on the command_id axis and for
NOT_APPROVED-with-objects; the closure paths re-verify receipt,
attempt-termination-kind and withdrawal-event identity; refs and
proposal_version are strictly typed at every entry; the exact-key
CHECK carries key-existence legs; subject parts are type-checked
on the set review_subject_key actually reads; themeless replay
compares the subject; and queue_version_registration carries
subject_key_digest end to end; the r17 schema is the round-6 run
of those nine fixes alone.  Round 6 supplement (comment
7839640833) adds four more in the same round: replay returns are
redacted, terminal attempts are executor-identity- and
digest-verified before replay (FAILED evidence principals
likewise), withdrawal events are also scanned on the command_id
axis, and the submit_review three checks precede the unaudited
exits with structured malformed determination.  Round 7
(issue #15 comments 7840228757 / 7840250862): the step-3 scan
reads attempt_termination_kind and covers the NOT_APPROVED +
withdrawal pair; the APPLIED / withdrawn closures and the
decisive recheck re-verify withdrawals on both axes, terminal
kinds, terminal-attempt identity / binding / pairing and FAILED
evidence in-lock; step 3 also scans the approval_ref axis;
identity checks are scope- and role-pinned; the MANUAL
consumption scan shape-checks stored keys (evidenced against a
legacy-shaped scratch schema (named after the run's own
schema, cmd_iso_slice1_r34_20261219_legacykey for this run),
whose exact-key CHECK is dropped by the step itself to stand in
for an old-schema store; the scratch schema is left in place as
evidence); roots shape precedes the empty-Root check; parts
keys are all strings; scalar parts are non-empty and group
elements are str / tuple only; subject components are
normalised (role_type / group elements); and the probe adds
the withdrawn-residue closure replay, the planted CHANGE_SCOPE
submit_review refusal, the themeless empty-Root REPLAY branch
and BLOCKED replay redaction steps.  Round 8
(issue #15 comment 7857299069): the approval_ref axis is rescanned
in the five fallback legs (APPLIED lock / conflict exit, withdrawn
lock / conflict exit, decisive recheck); the attempt set at those
legs is fetched on the command_id and execution-key axes and
bound to the command (command_id / key / environment / digest);
the withdrawn conflict exit verifies FAILED evidence in full;
FAILED evidence verification also checks attempt_kind /
failure_outcome and binds failed_audit_id to the terminal's
failure_audit_ref and the evidence principal trio to the
terminal's recorded_by trio; BLOCKED / FAILED terminals bind
failure_audit_ref to a real evidence row; SUCCEEDED terminals
bind recorded_by to the executor's full trio and receipt_ref to
a real receipt row; and the probe adds the round-8 negative steps
below (evidence digest forged with a legitimate principal,
foreign-scope registration, different-kind executor, foreign
result pointer with a recomputed digest, different-kind
recorded_by, pairing violation, executor identity-ref mismatch,
ghost receipt, key-axis and command-axis attempt plants, and
evidence attempt_kind / failure_outcome plants).  The in-lock /
conflict-exit plant forms of items 1-3 are race-only and cannot
be reached deterministically by a static plant (the step-2 /
step-3 pre-scans refuse the same plants first); they are
code-verified and disclosed as such in the delivery receipt,
not probe-stepped.  Round 5
(issue #15
comment 7838017353): the registrar row is SEEDED by this probe's
setup -- the deployment-DDL analogue -- because register_identity
no longer bootstraps an empty scope; a missing parent_ledger_as_of
now finalises terminally (PARENT_LEDGER_AS_OF_MISSING) instead of
the r8/r9 admission disposition; and every negative step asserts its
rejection message substring (group 12).
The probe NEVER drops or recreates an existing schema: if the schema
already exists it refuses to run, so a completed run's evidence stays
intact for PM / Codex inspection (pre-review M7).  No doubles at any
layer: every step goes through CmdChainService -> CmdLedgerStore ->
real PostgreSQL.

Coverage honesty (updated to slice-2 behaviour, issue #15 fix
round item 10): the slice-2 domain executors now exist, so this
probe's expectations follow slice-2 behaviour -- a CONFIRM_FADE
against a non-Live mainline finalises as an audited BLOCKED
(MAINLINE_NOT_LIVE) instead of the slice-1 no-executor refusal,
and the ESTABLISH approval gate is the SS10.4 Root grid
(fail-closed in this probe's environment, which carries no
initialization baseline).  APPLIED write-set rows themselves are
exercised by the slice-2 probe.  Matrix rows asserted here:
CMD-T03/T04 (REVOKE_MAINLINE / DELIST_MAINLINE probe drafts refused at
review-confirm, approve APPROVED, approve NOT_APPROVED and execute --
the four frozen entries -- with no approval record ever written),
CMD-T05a (CHANGE_SCOPE admission rejection; proposal / enqueue / draft
paths all closed), CMD-T21 (analyst rejection), plus the SS3.13
decision order (foreign-digest refusal, terminal short-circuit,
APPLYING-residue reconciliation block), digest-mismatch deterministic
rejection, CAS_CONFLICT_REQUEUE with draft-derived guard domains, the
pool direct-ruling path, the ESTABLISH Root-grid approval gate, and the
public-schema 0/0/0 + pre-existing-table row-count check over all 22
CMD table names.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone

from core.contracts.cmd import (
    DIGEST_KEY_SETS,
    SNAPSHOT_AS_OF_BASIS_BY_DOMAIN,
    CmdContractError,
    ExactProposalKey,
    digest_of,
    execution_idempotency_key,
    review_subject_key,
    subject_key_digest,
)
from core.contracts.m12 import SnapshotDomain
from engines.cmd_engine.ledger_service import CmdChainService
from source_adapters.market.cmd_postgres import CmdLedgerStore

SCHEMA = "cmd_iso_slice1_r34_20261219"
RUN_SCOPE = "slice1-r34-20261219"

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


def _expect_error(fn, label, results, must_contain=None):
    """Round-4 group 12: an expected rejection must also carry the
    expected message substring -- asserting only the exception type
    let a rejection at the WRONG gate satisfy a step in earlier
    rounds (the r4 run's two mislabelled rejections)."""
    try:
        fn()
    except CmdContractError as exc:
        if must_contain is not None:
            assert must_contain in str(exc), (
                f"{label}: rejection message {str(exc)[:160]!r} does "
                f"not contain {must_contain!r}; the rejection fired "
                "at the wrong gate")
        results.append((label, "REJECTED", str(exc)[:120]))
        return
    raise AssertionError(f"{label}: expected CmdContractError, call succeeded")


def _default_matrix_entry(target_domain):
    """One valid SS3.1.2 ReviewMatrixEntry for an ordinary draft
    (round-4 group 3): the domain's fixed as-of basis, the
    command-path readback context, UNKNOWN expectations.  Ordinary
    probe drafts carry this real shape; the round-3 probe defaulted
    both matrices to () and the service let them register and
    approve, which the round-4 review proved as a live gap."""
    dv = target_domain.value if hasattr(target_domain, "value") \
        else target_domain
    return (
        dv,
        "M11",
        (dv, "PRODUCED_IN_TRANSACTION", None, "APPLIED_LOCAL_DATE",
         None, SNAPSHOT_AS_OF_BASIS_BY_DOMAIN[dv], "EQ_LEDGER_AS_OF",
         None, None, None),
        ("UNKNOWN", "UNKNOWN", (), (), (), None),
    )


def _draft_fields(*, command_id, command_kind, queue_version_id,
                  proposal_ref, proposal_version, proposal_digest,
                  submitter, binding, target_domain, affected_domains,
                  review_ref=None, review_matrix=None,
                  readback_matrix=None,
                  companion_expectations=(), expected_effect_specs=(),
                  expected_effect_keys=(),
                  parent_ledger_as_of=datetime(2026, 12, 17,
                                                tzinfo=timezone.utc),
                  known_prior_command_refs=(),
                  prior_applied_dependency_refs=(),
                  typed_payload=(("fade_source_kind", "FORMAL"),)):
    # Round-4 group 3: an omitted matrix means "the default valid
    # entry for the target domain"; an explicitly passed matrix
    # (including ()) is carried verbatim so negative steps can
    # exercise the service's matrix gate.
    if review_matrix is None:
        review_matrix = (_default_matrix_entry(target_domain),)
    if readback_matrix is None:
        readback_matrix = (_default_matrix_entry(target_domain),)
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
        "prior_applied_dependency_refs":
            tuple(prior_applied_dependency_refs),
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
                parent_as_of=datetime(2026, 12, 17,
                                       tzinfo=timezone.utc),
                known_prior_command_refs=(),
                prior_applied_dependency_refs=()):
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
            parent_ledger_as_of=parent_as_of,
            known_prior_command_refs=known_prior_command_refs,
            prior_applied_dependency_refs=prior_applied_dependency_refs),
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
    """Read-only verification of a completed run's preserved schema.

    Round-11 Major 2 (Codex audit round 1): this is an AUXILIARY
    preserved-evidence check only.  It reads the preserved delivery
    schema (module SCHEMA) and never runs the current four-stage
    implementation, so it must never serve as the integration
    test's success criterion -- the integration test runs the
    probe for real on a fresh HEAD-bound schema instead."""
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


def run_probe(schema: str | None = None,
              run_scope: str | None = None) -> dict:
    # Round-11 Major 2 (Codex audit round 1): a caller may bind the
    # run to a FRESH schema / run scope (the integration test passes
    # a HEAD-bound name per run, so its evidence always comes from
    # the current code).  The module defaults remain the preserved
    # delivery schema, which the default call still refuses to
    # rerun over.  The overrides swap the module globals for the
    # duration of the run because the step bodies and the planted
    # raw-SQL updates read them throughout; the run is
    # single-threaded test tooling and the globals are restored on
    # exit, success or failure alike.
    if schema is None and run_scope is None:
        return _run_probe_impl()
    global SCHEMA, RUN_SCOPE
    _saved = (SCHEMA, RUN_SCOPE)
    if schema is not None:
        SCHEMA = schema
    if run_scope is not None:
        RUN_SCOPE = run_scope
    try:
        return _run_probe_impl()
    finally:
        SCHEMA, RUN_SCOPE = _saved


def _run_probe_impl() -> dict:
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
        # Every registration is performed BY the verified (seeded)
        # registrar; the registrar row itself is seeded by the probe
        # setup below, never registered through the service.
        kwargs = {}
        if registrar_holder:
            kwargs["registrar"] = registrar_holder[0]
        row = svc.register_identity(
            principal_id=pid, principal_kind=kind, environment_scope=scope,
            db_role_name=f"role_{pid}", credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp", **kwargs)
        return row

    # -- round-5 ruling 1: no runtime bootstrap; the registrar is SEEDED ---
    # SS4.4.2's only legal bootstrap is the one-time deployment
    # superuser seeding the first CMD_IDENTITY_REGISTRAR row from
    # deployment DDL.  The probe setup plays that deployment role:
    # it inserts the seed row directly (with the frozen
    # TrustedIdentityRegistration digest computed over the seed
    # fields), and register_identity on the still-empty registry is
    # asserted refused first.
    _expect_error(
        lambda: svc.register_identity(
            principal_id="registrar-1",
            principal_kind="CMD_IDENTITY_REGISTRAR",
            environment_scope=scope, db_role_name="role_registrar-1",
            credential_binding_ref="cred-registrar-1",
            identity_provider_ref="isolated-probe-idp"),
        "identity-bootstrap-refused", results,
        must_contain="cannot bootstrap")
    _seed_registered_at = datetime(2026, 12, 18, tzinfo=timezone.utc)
    _seed_id = "idir-seed-registrar-1"
    _seed_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-registrar-1",
        "db_role_name": "role_registrar-1",
        "environment_scope": scope,
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": _seed_id,
        "principal_id": "registrar-1",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "verified_at": _seed_registered_at,
    }
    _seed_row = dict(_seed_fields)
    _seed_row["allowed_formal_history_domains"] = []
    _seed_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", _seed_fields)
    store.insert_row("trusted_identity_registration", _seed_row)
    registrar = {"principal_id": "registrar-1",
                 "principal_kind": "CMD_IDENTITY_REGISTRAR",
                 "identity_registration_id": _seed_id}
    registrar_holder.append(registrar)
    results.append(("identity-registrar-seeded", "OK",
                    "empty-scope register_identity refused; the "
                    "first registrar row is the probe setup's seed "
                    "insert (SS4.4.2 deployment analogue)"))

    producer = ident("producer-1", "SYSTEM_PROPOSAL_PRODUCER")
    manual = ident("manual-1", "MANUAL_PROPOSER")
    builder = ident("builder-1", "CMD_DRAFT_BUILDER")
    analyst = ident("analyst-1", "ANALYST_REVIEWER")
    approver = ident("approver-1", "OWNER_APPROVER")
    executor = ident("executor-1", "CMD_EXECUTOR")
    auditor = ident("auditor-1", "CMD_FAILURE_AUDITOR")
    results.append(("identity-chain", "OK",
                    "registrar seeded by setup; 7 isolated identities "
                    "registered by the seeded registrar"))

    # -- round-3 item 26: identity replay gate + revocation single-use -----
    _expect_error(
        lambda: svc.register_identity(
            principal_id="producer-1",
            principal_kind="SYSTEM_PROPOSAL_PRODUCER",
            environment_scope=scope, db_role_name="role_producer-1",
            credential_binding_ref="cred-producer-1",
            identity_provider_ref="isolated-probe-idp"),
        "identity-replay-without-registrar", results,
        must_contain="requires a verified CMD_IDENTITY_REGISTRAR")
    _expect_error(
        lambda: svc.register_identity(
            principal_id="producer-1",
            principal_kind="SYSTEM_PROPOSAL_PRODUCER",
            environment_scope=scope, db_role_name="role_producer-1",
            credential_binding_ref="cred-producer-1",
            identity_provider_ref="isolated-probe-idp",
            registrar=manual),
        "identity-replay-by-stranger", results,
        must_contain="may be replayed only by the "
                     "CMD_IDENTITY_REGISTRAR")
    replayed = svc.register_identity(
        principal_id="producer-1",
        principal_kind="SYSTEM_PROPOSAL_PRODUCER",
        environment_scope=scope, db_role_name="role_producer-1",
        credential_binding_ref="cred-producer-1",
        identity_provider_ref="isolated-probe-idp",
        registrar=registrar)
    # Round-4 group 1: a replay never returns the row's
    # identity_registration_id (round 3 returned it in full).
    assert replayed["identity_registration_id"] is None
    assert replayed["idempotent_replay"] is True
    assert replayed["principal_id"] == "producer-1"
    self_replayed = svc.register_identity(
        principal_id="producer-1",
        principal_kind="SYSTEM_PROPOSAL_PRODUCER",
        environment_scope=scope, db_role_name="role_producer-1",
        credential_binding_ref="cred-producer-1",
        identity_provider_ref="isolated-probe-idp",
        registrar=producer)
    assert self_replayed["identity_registration_id"] is None
    assert self_replayed["idempotent_replay"] is True
    # Round-4 group 1 supplement (comment 7837369544): the registrar
    # replaying the OWNER_APPROVER row must NOT receive its
    # identity_registration_id -- _verify demands exactly that id
    # from every actor, so returning it would hand the registrar a
    # working OWNER impersonation credential.
    owner_replayed = svc.register_identity(
        principal_id="approver-1",
        principal_kind="OWNER_APPROVER",
        environment_scope=scope, db_role_name="role_approver-1",
        credential_binding_ref="cred-approver-1",
        identity_provider_ref="isolated-probe-idp",
        registrar=registrar)
    assert owner_replayed["identity_registration_id"] is None
    assert owner_replayed["principal_id"] == "approver-1"
    # Round-4 group 1: a caller-chosen environment scope is refused
    # outright, and a non-dict registrar is a contract error (not a
    # bare AttributeError).
    _expect_error(
        lambda: svc.register_identity(
            principal_id="producer-1",
            principal_kind="SYSTEM_PROPOSAL_PRODUCER",
            environment_scope="caller-chosen-scope",
            db_role_name="role_producer-1",
            credential_binding_ref="cred-producer-1",
            identity_provider_ref="isolated-probe-idp",
            registrar=registrar),
        "identity-scope-not-binding-digest", results,
        must_contain="binding_digest")
    _expect_error(
        lambda: svc.register_identity(
            principal_id="producer-1",
            principal_kind="SYSTEM_PROPOSAL_PRODUCER",
            environment_scope=scope, db_role_name="role_producer-1",
            credential_binding_ref="cred-producer-1",
            identity_provider_ref="isolated-probe-idp",
            registrar="registrar-1"),
        "identity-registrar-wrong-type", results,
        must_contain="registrar must be")
    throwaway = ident("temp-1", "CMD_AUDIT_READER")
    svc.revoke_identity(
        identity_registration_id=throwaway["identity_registration_id"],
        revoker=registrar)
    _expect_error(
        lambda: svc.revoke_identity(
            identity_registration_id=throwaway["identity_registration_id"],
            revoker=registrar),
        "identity-revoke-twice", results,
        must_contain="already revoked")
    _expect_error(
        lambda: svc._verify_identity_row(
            principal_id="temp-1", principal_kind="CMD_AUDIT_READER",
            environment_scope=scope),
        "identity-revoked-unverifiable", results,
        must_contain="identity revoked")
    # Round-4 group 1 supplement (comment 7837369544): replaying a
    # REVOKED row is refused even for the registrar.
    _expect_error(
        lambda: svc.register_identity(
            principal_id="temp-1", principal_kind="CMD_AUDIT_READER",
            environment_scope=scope, db_role_name="role_temp-1",
            credential_binding_ref="cred-temp-1",
            identity_provider_ref="isolated-probe-idp",
            registrar=registrar),
        "identity-replay-of-revoked-row", results,
        must_contain="revoked")
    results.append(("identity-replay-and-revocation-gates", "OK",
                    "replay gated to registrar / own principal and "
                    "returned redacted (no identity_registration_id); "
                    "caller-chosen scope and non-dict registrar "
                    "refused; revocation single-use under lock + "
                    "UNIQUE"))

    # -- M1: SS3.5 source-map hard checks at the registration entry ---------
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("MANUAL_PROPOSER", "prop-bad-manual",
                                       "asset-v1"),
            proposal_kind="CONFIRM_FADE", proposal_source_kind="MANUAL",
            proposal_version=1, proposal_digest="a" * 64,
            producer_module="MANUAL_PROPOSER", producer=manual),
        "manual-confirm-fade-forbidden", results,
        must_contain="MANUAL_PROPOSAL does not allow")
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M10", "prop-challenger", "asset-v1"),
            proposal_kind="POSITION_CHALLENGER_CANDIDATE",
            proposal_source_kind="SYSTEM", proposal_version=1,
            proposal_digest="a" * 64, producer_module="M10",
            producer=producer),
        "challenger-never-a-proposal", results,
        must_contain="research evidence only")
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M09", "prop-wrong-module",
                                       "asset-v1"),
            proposal_kind="PROPOSE_NEW_MAINLINE",
            proposal_source_kind="SYSTEM", proposal_version=1,
            proposal_digest="a" * 64, producer_module="M09",
            producer=producer, identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE"),
        "m08-mapping-module-bound", results,
        must_contain="requires producer_module=M08")
    _expect_error(
        lambda: svc.register_manual_proposal(
            command_kind="CONFIRM_FADE", proposer=manual,
            physical_subject_ref="subject-manual-1", payload={},
            payload_digest="f" * 64, evidence_refs=("ev-manual-0",)),
        "manual-proposal-confirm-fade", results,
        must_contain="MANUAL_PROPOSAL does not allow")
    _expect_error(
        lambda: svc.register_manual_proposal(
            command_kind="APPOINT_ROLE", proposer=manual,
            physical_subject_ref="subject-manual-1", payload={},
            payload_digest="f" * 64, evidence_refs=("ev-manual-0",)),
        "manual-proposal-appoint-role", results,
        must_contain="MANUAL_PROPOSAL does not allow")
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
        "exact-key-producer-component-forged", results,
        must_contain="SS10.2 fixed producer component")
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M09", "prop-manual-fake",
                                       "asset-v1"),
            proposal_kind="ANNOTATE_MAINLINE",
            proposal_source_kind="MANUAL",
            proposal_version=1, proposal_digest="f" * 64,
            producer_module="MANUAL_PROPOSER", producer=manual),
        "manual-exact-key-component-forged", results,
        must_contain="SS10.2 fixed producer component")
    # Round-4 group 9 (PM ruling 7837133347): the OP_OPINION
    # registration port is RESTORED -- AI_OP is in the exact-key
    # component closed set, the opinion registers with resolved
    # command kind None, and enqueue refuses it.  Round 3 refused
    # the registration itself; that step is replaced.
    op_prop = svc.register_proposal(
        exact_key=ExactProposalKey("AI_OP", "prop-op-1", "asset-v1"),
        proposal_kind="OP_OPINION", proposal_source_kind="OP_OPINION",
        proposal_version=1, proposal_digest="a" * 64,
        producer_module="AI_OP", producer=op)
    assert op_prop["resolved_command_kind"] is None
    results.append(("op-opinion-registration-restored", "OK",
                    "AI_OP exact key registers an opinion; resolved "
                    "command kind stays None (SS3.5 / Contract "
                    "permission table row 1)"))
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=op_prop["registration_id"], proposal_version=1,
            proposal_digest="a" * 64, actor=builder,
            subject_key_parts={"mainline_id": "mainline-probe-1",
                               "identity_cycle_id": "cycle-1"}),
        "op-opinion-enqueue-refused", results,
        must_contain="opinion only")
    # Round-4 group 11: an out-of-set source kind is refused AFTER
    # the caller is verified, and the refusal audit names the
    # verified principal.
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M09", "prop-derivation",
                                       "asset-v1"),
            proposal_kind="E3_FADE_R1",
            proposal_source_kind="DERIVATION",
            proposal_version=1, proposal_digest="a" * 64,
            producer_module="M09", producer=producer),
        "out-of-set-source-kind-audited", results,
        must_contain="outside the frozen set")
    deriv_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "source-kind-outside-set:DERIVATION"
        in r["failure_detail_ref"]]
    assert deriv_audits, "out-of-set source-kind audit row missing"
    assert deriv_audits[0]["principal_id"] == "producer-1"
    results.append(("s1-out-of-set-source-kind-audit", "OK",
                    "DERIVATION refused with an ADMISSION_REJECTION "
                    "audit naming the verified producer"))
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
                    "cross-check and out-of-set source kind) refusals "
                    "all leave ADMISSION_REJECTION audit rows"))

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
        "proposal-key-digest-collision", results,
        must_contain="reused with different registered facts")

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
        "enqueue-resolved-kind-mismatch", results,
        must_contain="SS3.5 resolves proposal")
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
        "draft-resolved-kind-mismatch", results,
        must_contain="SS3.5 resolves this proposal")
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
        "review-after-confirmed", results,
        must_contain="PENDING_REVIEW, got REVIEW_CONFIRMED")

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
    # Round-5 ruling 2: parent=None is refused at draft registration
    # (SS3.1 fixes parent_ledger_as_of non-nullable).
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-parent-none", command_kind="CONFIRM_FADE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version=1,
                proposal_digest="a" * 64, submitter=builder,
                binding=binding,
                target_domain=SnapshotDomain.FORMAL_FADE_CMD,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  SnapshotDomain.LIVE_SCOPE,
                                  SnapshotDomain.FORMAL_FADE_CMD),
                review_ref=review["review_id"],
                parent_ledger_as_of=None),
            builder=builder),
        "register-draft-parent-none", results,
        must_contain="must not be None")
    assert store.fetch_rows(
        "command_draft", {"command_id": "cmd-parent-none"}) == []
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
        "submission-key-digest-collision", results,
        must_contain="draft_digest does not equal the computed")

    _expect_error(
        lambda: svc.approve(
            command_id="cmd-fade-1",
            owner={"principal_id": "approver-1",
                   "principal_kind": "OWNER_APPROVER",
                   "identity_registration_id": "idir-forged"},
            decision="APPROVED"),
        "identity-forgery-rejected", results,
        must_contain="does not match the registered identity")
    approval = svc.approve(command_id="cmd-fade-1", owner=approver,
                           decision="APPROVED")
    state, _ = svc.derive_queue_state(enq["queue_version_id"])
    assert state == "OWNER_APPROVED"
    results.append(("approval", "OK", approval["approval_id"]))

    # Slice-2 behaviour (fix round item 10): the slice-1 expectation
    # "execute raises: no domain executor registered" is retired.
    # CONFIRM_FADE now has a domain executor, and the write set
    # binds W_lock to the draft's frozen ExpectedEffectSpec set
    # (SS2.11.1); a slice-1-shaped draft carries no frozen specs,
    # so execution finalises as an audited BLOCKED
    # (SPEC_DERIVATION_MISSING) -- a returned terminal outcome with
    # exactly one audited attempt and no CommandLedger row.  The
    # check runs on a mirror command (cmd-fade-2, own subject) so
    # cmd-fade-1 stays unexecuted for the SS3.13 residue sections
    # below, whose planted APPLIED/APPLYING scenarios require it.
    prop_f2 = svc.register_proposal(
        exact_key=ExactProposalKey("M09", "prop-fade-9", "asset-v9"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=1, proposal_digest="9" * 64,
        producer_module="M09", producer=producer,
        target_identity_key="mainline-probe-9")
    enq_f2 = svc.enqueue(
        command_kind="CONFIRM_FADE",
        proposal_ref=prop_f2["registration_id"], proposal_version=1,
        proposal_digest="9" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-9",
                           "identity_cycle_id": "cycle-1"})
    assert enq_f2["state"] == "PENDING_REVIEW"
    review_f2 = svc.submit_review(
        proposal_ref=prop_f2["registration_id"], proposal_version=1,
        proposal_digest="9" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-fade-9",))
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-fade-9", command_kind="CONFIRM_FADE",
            queue_version_id=enq_f2["queue_version_id"],
            proposal_ref=prop_f2["registration_id"], proposal_version=1,
            proposal_digest="9" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review_f2["review_id"],
            parent_ledger_as_of=datetime(2026, 12, 17,
                                         tzinfo=timezone.utc)),
        builder=builder)
    svc.approve(command_id="cmd-fade-9", owner=approver,
                decision="APPROVED")
    ledger_before = store.count_rows("command_ledger")
    attempts_before = store.count_rows("command_attempt")
    out = svc.execute(command_id="cmd-fade-9", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "SPEC_DERIVATION_MISSING", out
    results.append(("execute-fade-slice2-blocked", "OK",
                    "CONFIRM_FADE with no frozen ExpectedEffectSpec "
                    "finalised BLOCKED SPEC_DERIVATION_MISSING by "
                    "the slice-2 write-set binding (slice-1 "
                    "no-executor expectation retired, fix round "
                    "item 10)"))
    assert store.count_rows("command_ledger") == ledger_before
    assert store.count_rows("command_attempt") == attempts_before + 1
    results.append(("execute-fail-closed-clean", "OK",
                    "no ledger residue; the BLOCKED outcome carries "
                    "exactly one audited attempt"))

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
        "applying-residue-blocks-new-attempt", results,
        must_contain="APPLYING attempt residue")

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
    consumed_manual_ids = {}
    for kind in ("REVOKE_MAINLINE", "DELIST_MAINLINE"):
        # Round-4 group 9: the MANUAL registration references and
        # consumes THIS manual proposal -- its id is the exact key's
        # pinned_version_ref and its physical subject is the
        # registration's target identity key.
        mp_b = svc.register_manual_proposal(
            command_kind=kind, proposer=manual,
            physical_subject_ref="mainline-probe-1",
            payload={"note": "probe"}, payload_digest="e" * 64,
            evidence_refs=("ev-manual-probe",))
        consumed_manual_ids[kind] = mp_b["manual_proposal_id"]
        prop_b = svc.register_proposal(
            exact_key=ExactProposalKey(
                "MANUAL_PROPOSER", f"prop-{kind.lower()}",
                mp_b["manual_proposal_id"]),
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
            f"probe-review-confirm-{kind}", results,
            must_contain="review-confirm entry is permanently BLOCKED")
        _expect_error(
            lambda: svc.approve(command_id=cmd_b, owner=approver,
                                decision="APPROVED"),
            f"probe-approve-{kind}", results,
            must_contain="approval entry")
        _expect_error(
            lambda: svc.approve(command_id=cmd_b, owner=approver,
                                decision="NOT_APPROVED"),
            f"probe-not-approve-{kind}", results,
            must_contain="approval entry")
        _expect_error(
            lambda: svc.execute(command_id=cmd_b, executor=executor,
                                auditor=auditor, builder=builder),
            f"probe-execute-{kind}", results,
            must_contain="execution entry is permanently BLOCKED")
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

    # -- round-4 group 9/11: MANUAL consumption + binding audits -------------
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey(
                "MANUAL_PROPOSER", "prop-revoke-second-consumer",
                consumed_manual_ids["REVOKE_MAINLINE"]),
            proposal_kind="REVOKE_MAINLINE",
            proposal_source_kind="MANUAL",
            proposal_version=1, proposal_digest="e" * 64,
            producer_module="MANUAL_PROPOSER", producer=manual,
            target_identity_key="mainline-probe-1"),
        "manual-proposal-double-consumption", results,
        must_contain="already consumed")
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey(
                "MANUAL_PROPOSER", "prop-manual-missing",
                "mprop-does-not-exist"),
            proposal_kind="ANNOTATE_MAINLINE",
            proposal_source_kind="MANUAL",
            proposal_version=1, proposal_digest="f" * 64,
            producer_module="MANUAL_PROPOSER", producer=manual,
            target_identity_key="subject-manual-1"),
        "manual-binding-missing-audited", results,
        must_contain="manual_proposal_id not found")
    binding_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "manual-binding" in r["failure_detail_ref"]]
    assert len(binding_audits) >= 2, binding_audits
    results.append(("manual-consumption-and-binding-audits", "OK",
                    "one ManualProposal is consumed by exactly one "
                    "registration; a missing binding is refused with "
                    "an ADMISSION_REJECTION audit"))

    # -- round-3 item 4: probe matrix enumeration + context pinned ----------
    mp_b2 = svc.register_manual_proposal(
        command_kind="REVOKE_MAINLINE", proposer=manual,
        physical_subject_ref="mainline-probe-7",
        payload={"note": "probe-r3"}, payload_digest="7" * 64,
        evidence_refs=("ev-manual-r3",))
    prop_b2 = svc.register_proposal(
        exact_key=ExactProposalKey("MANUAL_PROPOSER",
                                   "prop-revoke-matrix",
                                   mp_b2["manual_proposal_id"]),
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
            label, results,
            must_contain="probe draft review_matrix entry")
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

    # -- round-5 group 5: a foreign attempt under the key is refused --------
    # An attempt planted under cmd-fade-1's execution key but naming
    # a DIFFERENT command_id passes the digest leg (its digest is
    # the draft's) and must be refused by the step-2 attempt
    # identity check with a FOREIGN_OBJECT_REFUSAL audit.
    _fa_started = datetime(2026, 12, 18, tzinfo=timezone.utc)
    store.insert_row("command_attempt", {
        "attempt_id": "att-foreign-1",
        "group_attempt_id": None,
        "command_group_id": None,
        "command_id": "cmd-foreign-1",
        "execution_idempotency_key": key_f1,
        "command_digest": draft["command_digest"],
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "attempt_started_at": _fa_started,
        "attempt_digest": digest_of("CommandAttempt", {
            "attempt_id": "att-foreign-1",
            "attempt_started_at": _fa_started,
            "command_digest": draft["command_digest"],
            "command_group_id": None,
            "command_id": "cmd-foreign-1",
            "environment_binding": binding,
            "execution_idempotency_key": key_f1,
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
        "foreign-attempt-refused", results,
        must_contain="attempt registered under this execution key "
                     "belongs to a different command")
    fa_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-1",
         "failure_code": "FOREIGN_OBJECT_REFUSAL"})
        if "command_attempt" in r["failure_detail_ref"]]
    assert fa_audits, "foreign-attempt refusal audit row missing"
    results.append(("foreign-attempt-audited", "OK",
                    "an attempt under the key naming a different "
                    "command is refused at SS3.13 step 2 with a "
                    "FOREIGN_OBJECT_REFUSAL audit (round-5 group 5)"))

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
        "change-scope-enqueue-closed", results,
        must_contain="CHANGE_SCOPE has no enqueue path")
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
        "change-scope-draft-closed", results,
        must_contain="CHANGE_SCOPE has no draft-registration path")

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
        "execution-digest-mismatch", results,
        must_contain="different or missing command digest")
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
        # Round-4 group 5: command_digest is NOT NULL in fresh
        # schemas; the plant carries an explicit (foreign) digest.
        "command_digest": "0" * 64,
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
        # Round-4 group 5: the column is NOT NULL in fresh schemas,
        # so the "missing digest" plant of round 3 is physically
        # impossible now; the plant carries a WRONG (non-matching)
        # digest instead, which reaches the same step-2
        # FOREIGN_DIGEST_REFUSAL through the mismatch leg.  The
        # service's missing-digest check stays as defence in depth
        # for preserved older schemas.
        "command_digest": "0" * 64,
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
        "foreign-ledger-wrong-digest-refused", results,
        must_contain="foreign-digest")
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."command_ledger" '
                "SET command_digest = %s WHERE command_id = %s",
                (draft_f4["command_digest"], "cmd-foreign-planted"))
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-4", executor=executor,
                            auditor=auditor, builder=builder),
        "foreign-object-identity-refused", results,
        must_contain="identity fields")
    foreign_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-4",
         "failure_class": "ADMISSION_REJECTION"})
    foreign_codes = {r["failure_code"] for r in foreign_audits}
    assert "FOREIGN_DIGEST_REFUSAL" in foreign_codes, foreign_codes
    assert "FOREIGN_OBJECT_REFUSAL" in foreign_codes, foreign_codes
    results.append(("foreign-object-refusal-audits", "OK",
                    "foreign ledger digest mismatch refused at step "
                    "2; foreign ledger + receipt with matching "
                    "digests refused on identity fields; APPLIED is "
                    "never replayed for them"))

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
        # Round-8 item 5: the ghost receipt_ref ("rcpt-ghost") is
        # now refused at terminal verification itself (receipt_ref
        # must resolve to a real receipt row) BEFORE the
        # SUCCEEDED-without-ledger consistency scan runs; the
        # scan's own case is probed separately in the round-8
        # section (real receipt, no ledger).
        assert "result-event-receipt-binding-mismatch" in str(exc), exc
    else:
        raise AssertionError(
            "item 16: BLOCKED replay masked a SUCCEEDED attempt with "
            "a ghost receipt")
    results.append(("blocked-replay-no-longer-masks-inconsistency", "OK",
                    "full consistency scan precedes terminal replay: "
                    "a SUCCEEDED attempt with a ghost receipt_ref "
                    "surfaces (round-8 item 5 receipt binding) "
                    "despite an earlier BLOCKED attempt"))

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

    # -- round-4 group 6: string parent refused at draft registration -------
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-string-parent", command_kind="CONFIRM_FADE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version=1,
                proposal_digest="a" * 64, submitter=builder,
                binding=binding,
                target_domain=SnapshotDomain.FORMAL_FADE_CMD,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  SnapshotDomain.LIVE_SCOPE,
                                  SnapshotDomain.FORMAL_FADE_CMD),
                review_ref=review["review_id"],
                parent_ledger_as_of="not-a-timestamp"),
            builder=builder),
        "draft-string-parent-refused", results,
        must_contain="parent_ledger_as_of must be")
    assert store.fetch_rows(
        "command_draft", {"command_id": "cmd-string-parent"}) == []
    results.append(("draft-parent-type-gate", "OK",
                    "a string parent_ledger_as_of is refused at "
                    "draft registration with a CmdContractError"))

    # -- round-3 item 18: invalid parent_ledger_as_of finalised -------------
    # Round-4 group 6: registration now refuses a string parent, so
    # the execute-side backstop is exercised through a directly
    # planted payload value (the store is append-only for the
    # service; the probe's raw UPDATE is the same tamper technique
    # as the digest plants above).
    enq_f7, draft_f7, approval_f7 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-7",
        command_id="cmd-fade-7", mainline_id="mainline-probe-8",
        digest="f" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."command_draft" '
                "SET payload = jsonb_set(payload, "
                "'{parent_ledger_as_of}', '\"not-a-timestamp\"') "
                "WHERE command_id = %s", ("cmd-fade-7",))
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

    # -- round-4 group 6: known-prior violation finalised ---------------------
    enq_f8, draft_f8, approval_f8 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-8",
        command_id="cmd-fade-8", mainline_id="mainline-probe-10",
        digest="9" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc),
        known_prior_command_refs=("cmd-ghost-prior",))
    out = svc.execute(command_id="cmd-fade-8", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "KNOWN_PRIOR_VIOLATION"
    kp_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-8",
         "failure_code": "KNOWN_PRIOR_VIOLATION"})
    assert kp_audits, "known-prior violation audit row missing"
    state, _ = svc.derive_queue_state(enq_f8["queue_version_id"])
    assert state == "COMMAND_BLOCKED"
    results.append(("known-prior-violation-finalised", "OK",
                    "a missing known-prior ledger row receives the "
                    "audited KNOWN_PRIOR_VIOLATION finalisation, not "
                    "a bare in-transaction error"))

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
    # Round-5: with a real parent_ledger_as_of the direct-ruling
    # command now reaches the CAS stage (round 4 stopped at the
    # missing-parent admission refusal).  Its SS5.3 guard set
    # includes FORMAL_FADE_CMD, so the planted cmd-prior-applied
    # ledger row (applied 2026-12-18, after the 2026-12-17 parent)
    # finalises it as CAS_CONFLICT -- a returned terminal outcome,
    # not an exception.
    out = svc.execute(command_id="cmd-admit-1", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "CAS_CONFLICT"
    state, _ = svc.derive_queue_state(enq5["queue_version_id"])
    assert state == "COMMAND_BLOCKED"
    results.append(("direct-ruling-execute-cas-conflict", "OK",
                    "the direct-ruling command reaches the CAS stage "
                    "and is finalised CAS_CONFLICT by the planted "
                    "prior-applied row (ADMIT guard set includes "
                    "FORMAL_FADE_CMD)"))

    # -- SS3.10 withdrawal on a fresh direct-ruling chain ---------------------
    key5c = ExactProposalKey("M11", "prop-admit-3", "asset-v1")
    prop5c = svc.register_proposal(
        exact_key=key5c, proposal_kind="ADMISSION_PROPOSED",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="7" * 64, producer_module="M11", producer=producer,
        qualification_domain="MAINLINE")
    enq5c = svc.enqueue(
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_ref=prop5c["registration_id"], proposal_version=1,
        proposal_digest="7" * 64, actor=builder,
        subject_key_parts={"qualification_key": "qual-probe-3",
                           "previous_qualification_segment_id": None})
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-admit-3",
            command_kind="ADMIT_POOL_QUALIFICATION",
            queue_version_id=enq5c["queue_version_id"],
            proposal_ref=prop5c["registration_id"], proposal_version=1,
            proposal_digest="7" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            affected_domains=(SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                              SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE)),
        builder=builder)
    svc.approve(
        command_id="cmd-admit-3", owner=approver, decision="APPROVED",
        review_mode="OWNER_DIRECT_RULING",
        direct_ruling_basis_refs=("basis-admit-3",),
        direct_ruling_declaration="pool major matter direct ruling")
    event = svc.withdraw_approval(command_id="cmd-admit-3", owner=approver,
                                  reason_ref="probe-withdraw")
    assert event["decision_kind"] == "WITHDRAW_BEFORE_EXECUTION"
    state, _ = svc.derive_queue_state(enq5c["queue_version_id"])
    assert state == "WITHDRAWN"
    out = svc.execute(command_id="cmd-admit-3", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "WITHDRAWN"
    results.append(("withdrawal-terminal-short-circuit", "OK",
                    "SS3.10 lock-checked withdrawal; execute returns the "
                    "original terminal state"))

    # -- round-5 ruling 2: missing parent finalised terminally ----------------
    # Registration now refuses parent=None at the entry, so the
    # execute-side backstop is exercised through a directly planted
    # payload value (the same tamper technique as the cmd-fade-7
    # string-parent plant).  The disposition is the audited terminal
    # trio under PARENT_LEDGER_AS_OF_MISSING -- NOT the round-4
    # ADMISSION_REJECTION: the command ends COMMAND_BLOCKED.
    key5b = ExactProposalKey("M11", "prop-admit-2", "asset-v1")
    prop5b = svc.register_proposal(
        exact_key=key5b, proposal_kind="ADMISSION_PROPOSED",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="6" * 64, producer_module="M11", producer=producer,
        qualification_domain="MAINLINE")
    enq5b = svc.enqueue(
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_ref=prop5b["registration_id"], proposal_version=1,
        proposal_digest="6" * 64, actor=builder,
        subject_key_parts={"qualification_key": "qual-probe-2",
                           "previous_qualification_segment_id": None})
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-admit-2",
            command_kind="ADMIT_POOL_QUALIFICATION",
            queue_version_id=enq5b["queue_version_id"],
            proposal_ref=prop5b["registration_id"], proposal_version=1,
            proposal_digest="6" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            affected_domains=(SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                              SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE)),
        builder=builder)
    svc.approve(
        command_id="cmd-admit-2", owner=approver, decision="APPROVED",
        review_mode="OWNER_DIRECT_RULING",
        direct_ruling_basis_refs=("basis-admit-2",),
        direct_ruling_declaration="pool major matter direct ruling")
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."command_draft" '
                "SET payload = jsonb_set(payload, "
                "'{parent_ledger_as_of}', 'null') "
                "WHERE command_id = %s", ("cmd-admit-2",))
    out = svc.execute(command_id="cmd-admit-2", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "PARENT_LEDGER_AS_OF_MISSING"
    mp_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-admit-2",
         "failure_code": "PARENT_LEDGER_AS_OF_MISSING"})
    assert mp_audits, "missing-parent finalisation audit row missing"
    assert mp_audits[0]["failure_class"] == "EXECUTION_FAILURE", \
        mp_audits
    state, _ = svc.derive_queue_state(enq5b["queue_version_id"])
    assert state == "COMMAND_BLOCKED"
    results.append(("missing-parent-terminal-finalisation", "OK",
                    "a planted missing parent_ledger_as_of receives "
                    "the audited terminal trio (attempt + "
                    "EXECUTION_FAILURE audit + BLOCKED + "
                    "COMMAND_BLOCKED_TERMINAL) under "
                    "PARENT_LEDGER_AS_OF_MISSING (round-5 ruling 2)"))

    # -- round-4 group 12: strict-type and form negative steps ----------------
    _expect_error(
        lambda: svc.register_manual_proposal(
            command_kind="ANNOTATE_MAINLINE", proposer=manual,
            physical_subject_ref="subject-manual-1", payload={},
            payload_digest="f" * 64, evidence_refs=()),
        "evidence-refs-empty", results,
        must_contain="evidence_refs must be non-empty")
    _expect_error(
        lambda: svc.register_manual_proposal(
            command_kind="ANNOTATE_MAINLINE", proposer=manual,
            physical_subject_ref="subject-manual-1", payload={},
            payload_digest="f" * 64, evidence_refs="ev-x"),
        "evidence-refs-string", results,
        must_contain="evidence_refs must be a tuple/list")
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-group-plan-ref",
                command_kind="CONFIRM_FADE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version=1,
                proposal_digest="a" * 64, submitter=builder,
                binding=binding,
                target_domain=SnapshotDomain.FORMAL_FADE_CMD,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  SnapshotDomain.LIVE_SCOPE,
                                  SnapshotDomain.FORMAL_FADE_CMD),
                review_ref=review["review_id"])
            | {"catchup_plan_ref": "plan-x"},
            builder=builder),
        "draft-group-plan-ref", results,
        must_contain="group-shaped drafts")
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-empty-matrix",
                command_kind="CONFIRM_FADE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version=1,
                proposal_digest="a" * 64, submitter=builder,
                binding=binding,
                target_domain=SnapshotDomain.FORMAL_FADE_CMD,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  SnapshotDomain.LIVE_SCOPE,
                                  SnapshotDomain.FORMAL_FADE_CMD),
                review_ref=review["review_id"], review_matrix=()),
            builder=builder),
        "draft-empty-matrix-refused", results,
        must_contain="at least one")
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M11", "prop-exit-nodomain",
                                       "asset-v1"),
            proposal_kind="EXIT_RECOMMENDED_MA10_BREAK",
            proposal_source_kind="SYSTEM", proposal_version=1,
            proposal_digest="a" * 64, producer_module="M11",
            producer=producer),
        "exit-domain-omitted-refused", results,
        must_contain="MAINLINE")
    os.environ["PGHOSTADDR"] = "192.0.2.1"
    try:
        _expect_error(
            lambda: CmdLedgerStore(schema=SCHEMA),
            "pghostaddr-env-refused", results,
            must_contain="PGHOSTADDR")
    finally:
        del os.environ["PGHOSTADDR"]
    results.append(("round4-strict-type-negatives", "OK",
                    "empty / string evidence_refs, group-shaped "
                    "catchup_plan_ref, empty ordinary-draft matrix, "
                    "EXIT without qualification_domain and a "
                    "PGHOSTADDR-bearing environment are all refused "
                    "at their named gates"))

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
        "establish-approval-root-grid-gate", results,
        must_contain="Root guard")
    results.append(("establish-gate", "OK",
                    "ESTABLISH approval refused by the SS10.4 "
                    "Root-grid approval guard: this probe environment "
                    "has no initialization baseline, so the verdict "
                    "is UNKNOWN_BLOCKED and fails closed (slice-2 "
                    "behaviour, fix round item 10)"))

    # -- round-4 group 10: Root-conflict generation is idempotent -------------
    prop_ra = svc.register_proposal(
        exact_key=ExactProposalKey("M08", "prop-root-a", "asset-v1"),
        proposal_kind="PROPOSE_NEW_MAINLINE",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="6" * 64, producer_module="M08",
        producer=producer, identity_classification="FIRST_TIME",
        recommendation_action="PROPOSE_NEW_MAINLINE",
        target_identity_key="mainline-root-a")
    enq_ra = svc.enqueue(
        command_kind="ESTABLISH_MAINLINE",
        proposal_ref=prop_ra["registration_id"], proposal_version=1,
        proposal_digest="6" * 64, actor=builder,
        root_identity_refs=("root-shared",))
    assert enq_ra["state"] == "PENDING_REVIEW"
    prop_rb = svc.register_proposal(
        exact_key=ExactProposalKey("M08", "prop-root-b", "asset-v1"),
        proposal_kind="PROPOSE_NEW_MAINLINE",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="7" * 64, producer_module="M08",
        producer=producer, identity_classification="FIRST_TIME",
        recommendation_action="PROPOSE_NEW_MAINLINE",
        target_identity_key="mainline-root-b")
    enq_rb = svc.enqueue(
        command_kind="ESTABLISH_MAINLINE",
        proposal_ref=prop_rb["registration_id"], proposal_version=1,
        proposal_digest="7" * 64, actor=builder,
        root_identity_refs=("root-shared", "root-b"))
    assert enq_rb["state"] == "HELD_FOR_REVIEW"
    assert enq_rb["held_diagnostic"] == "ROOT_CONFLICT"
    assert enq_rb["theme_id"] is None
    enq_rb2 = svc.enqueue(
        command_kind="ESTABLISH_MAINLINE",
        proposal_ref=prop_rb["registration_id"], proposal_version=1,
        proposal_digest="7" * 64, actor=builder,
        root_identity_refs=("root-shared", "root-b"))
    assert enq_rb2["idempotent_replay"] is True
    assert enq_rb2["queue_version_id"] == enq_rb["queue_version_id"]
    rb_rows = store.fetch_rows(
        "queue_version_registration",
        {"proposal_ref": prop_rb["registration_id"]})
    assert len(rb_rows) == 1, rb_rows
    results.append(("root-conflict-idempotent", "OK",
                    "a Root-conflict enqueue lands one themeless "
                    "HELD generation; re-enqueue replays it instead "
                    "of inserting a second generation"))

    # -- round-6 group 11: submit_review three checks proven ----------------
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref=op_prop["registration_id"], proposal_version=1,
            proposal_digest="a" * 64, decision="CONFIRMED",
            reviewer=analyst, evidence_refs=("ev-op",)),
        "submit-review-op-opinion-refused", results,
        must_contain="opinion only")
    op_review_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:OP_OPINION" in r["failure_detail_ref"]]
    assert op_review_audits, "submit_review OP audit row missing"
    zhong_prop = svc.register_proposal(
        exact_key=ExactProposalKey("M10", "prop-zhongjun-1", "asset-v1"),
        proposal_kind="ZHONGJUN_CANDIDATE_PROPOSAL",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="8" * 64, producer_module="M10",
        producer=producer)
    assert zhong_prop["source_blocked_reason"]
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref=zhong_prop["registration_id"],
            proposal_version=1, proposal_digest="8" * 64,
            decision="CONFIRMED", reviewer=analyst,
            evidence_refs=("ev-zj",)),
        "submit-review-source-blocked-refused", results,
        must_contain="source-blocked")
    _expect_error(
        lambda: svc.enqueue(
            command_kind="APPOINT_ROLE",
            proposal_ref=zhong_prop["registration_id"],
            proposal_version=1, proposal_digest="8" * 64, actor=builder,
            subject_key_parts={"mainline_id": "mainline-probe-1",
                               "identity_cycle_id": "cycle-1",
                               "role_type": "FORMAL_LEADER",
                               "previous_tenure_id": None}),
        "enqueue-source-blocked-refused", results,
        must_contain="source-blocked")
    sb_review_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:source-blocked" in r["failure_detail_ref"]]
    assert sb_review_audits, "submit_review source-blocked audit missing"
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref=pref, proposal_version="1",
            proposal_digest="a" * 64, decision="CONFIRMED",
            reviewer=analyst, evidence_refs=("ev-t",)),
        "submit-review-version-string-refused", results,
        must_contain="proposal_version must be an int")
    sv_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:proposal-version-type"
        in r["failure_detail_ref"]]
    assert sv_audits, "submit_review version-type audit row missing"
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref=pref, proposal_version=1,
            proposal_digest="a" * 64, decision="CONFIRMED",
            reviewer=analyst, evidence_refs="ev-x"),
        "submit-review-evidence-string-refused", results,
        must_contain="tuple/list")
    results.append(("submit-review-three-checks", "OK",
                    "OP_OPINION and source-blocked proposals are "
                    "refused at submit_review with audits (the "
                    "CHANGE_SCOPE leg is unreachable by "
                    "construction: no registration path resolves to "
                    "CHANGE_SCOPE); version-type and evidence-shape "
                    "negatives are refused at the same entry"))

    # -- round-6 group 5: proposal_version strict int at every entry --------
    _expect_error(
        lambda: svc.register_proposal(
            exact_key=ExactProposalKey("M09", "prop-version-string",
                                       "asset-v1"),
            proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
            proposal_version="1", proposal_digest="a" * 64,
            producer_module="M09", producer=producer),
        "register-version-string-refused", results,
        must_contain="proposal_version must be an int")
    rv_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "register_proposal:proposal-version-type"
        in r["failure_detail_ref"]]
    assert rv_audits, "register version-type audit row missing"
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE", proposal_ref=pref,
            proposal_version="1", proposal_digest="a" * 64,
            actor=builder,
            subject_key_parts={"mainline_id": "mainline-probe-1",
                               "identity_cycle_id": "cycle-1"}),
        "enqueue-version-string-refused", results,
        must_contain="proposal_version must be an int")
    ev_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "enqueue:proposal-version-type" in r["failure_detail_ref"]]
    assert ev_audits, "enqueue version-type audit row missing"
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_draft_fields(
                command_id="cmd-version-string",
                command_kind="CONFIRM_FADE",
                queue_version_id=enq["queue_version_id"],
                proposal_ref=pref, proposal_version="1",
                proposal_digest="a" * 64, submitter=builder,
                binding=binding,
                target_domain=SnapshotDomain.FORMAL_FADE_CMD,
                affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  SnapshotDomain.LIVE_SCOPE,
                                  SnapshotDomain.FORMAL_FADE_CMD),
                review_ref=review["review_id"]),
            builder=builder),
        "draft-version-string-refused", results,
        must_contain="proposal_version must be an int")
    dv_audits = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "register_draft:proposal-version-type"
        in r["failure_detail_ref"]]
    assert dv_audits, "register_draft version-type audit row missing"
    results.append(("proposal-version-strict-int", "OK",
                    "a string proposal_version is refused at "
                    "register_proposal, enqueue, submit_review and "
                    "register_draft, each with an ADMISSION_REJECTION "
                    "audit (round-6 group 5)"))

    # -- round-6 group 6/8: approve types basis refs at the entry -----------
    _expect_error(
        lambda: svc.approve(
            command_id="cmd-establish-1", owner=approver,
            decision="APPROVED", direct_ruling_basis_refs="basis-x"),
        "approve-basis-refs-string-refused", results,
        must_contain="direct_ruling_basis_refs must be a tuple/list")
    results.append(("approve-refs-typed-at-entry", "OK",
                    "a bare-string direct_ruling_basis_refs is "
                    "refused at the approve entry (both modes), not "
                    "split into characters on the direct branch"))

    # -- round-6 group 10: subject parts checked on the read set ------------
    part_prop = svc.register_proposal(
        exact_key=ExactProposalKey("M09", "prop-parts-1", "asset-v1"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=1, proposal_digest="b" * 64,
        producer_module="M09", producer=producer)
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64, actor=builder,
            subject_key_parts={"mainline_id": 123,
                               "identity_cycle_id": "cycle-parts"}),
        "enqueue-int-mainline-refused", results,
        must_contain="mainline_id")
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64, actor=builder,
            subject_key_parts={"mainline_id": ["mainline-x"],
                               "identity_cycle_id": "cycle-parts"}),
        "enqueue-unhashable-mainline-refused", results,
        must_contain="mainline_id")
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64, actor=builder,
            subject_key_parts=["mainline_id"]),
        "enqueue-parts-list-refused", results,
        must_contain="subject_key_parts must be a dict")
    results.append(("subject-parts-actual-set", "OK",
                    "int and unhashable mainline_id parts and a "
                    "non-dict parts container are refused at "
                    "enqueue; the checked set is the set "
                    "review_subject_key actually reads"))

    # -- round-6 group 10: themeless replay compares the subject ------------
    _expect_error(
        lambda: svc.enqueue(
            command_kind="ESTABLISH_MAINLINE",
            proposal_ref=prop_rb["registration_id"], proposal_version=1,
            proposal_digest="7" * 64, actor=builder,
            root_identity_refs=("root-shared", "root-other")),
        "themeless-replay-subject-mismatch", results,
        must_contain="subject does not match")
    enq_rb3 = svc.enqueue(
        command_kind="ESTABLISH_MAINLINE",
        proposal_ref=prop_rb["registration_id"], proposal_version=1,
        proposal_digest="7" * 64, actor=builder,
        root_identity_refs=("root-shared", "root-b"))
    assert enq_rb3["idempotent_replay"] is True
    assert enq_rb3["queue_version_id"] == enq_rb["queue_version_id"]
    _expect_error(
        lambda: svc.enqueue(
            command_kind="ESTABLISH_MAINLINE",
            proposal_ref=prop6["registration_id"], proposal_version=1,
            proposal_digest="6" * 64, actor=builder,
            root_identity_refs=()),
        "establish-empty-roots-refused", results,
        must_contain="requires a non-empty root_identity_refs")
    results.append(("themeless-replay-subject-checked", "OK",
                    "a themeless replay under a different subject "
                    "is refused; the original subject still replays "
                    "the one conflict generation"))

    # -- round-6 group 9: exact-key CHECK existence legs ---------------------
    _bad_key_row = {
        "registration_id": "reg-bad-key-0",
        "environment_binding_digest": binding.binding_digest,
        "exact_proposal_key": {},
        "proposal_id": "prop-bad-key",
        "proposal_kind": "E3_FADE_R1",
        "proposal_source_kind": "SYSTEM",
        "proposal_version": 1,
        "proposal_digest": "a" * 64,
        "pinned_version_ref": "asset-v1",
        "producer_module": "M09",
        "producer_principal_id": producer["principal_id"],
        "producer_principal_kind": "SYSTEM_PROPOSAL_PRODUCER",
        "producer_verified_identity_ref":
            producer["identity_registration_id"],
        "original_trade_date": None,
        "target_identity_key": None,
        "resolved_command_kind": "CONFIRM_FADE",
        "source_blocked_reason": None,
        "registered_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "registration_digest": "0" * 64}
    for _idx, _bad_key in enumerate(
            ({}, {"proposal_id": "prop-bad-key"})):
        _row = dict(_bad_key_row, exact_proposal_key=_bad_key,
                    registration_id=f"reg-bad-key-{_idx}")
        try:
            store.insert_row("proposal_registration", _row)
        except Exception as exc:
            assert "proposal_registration_exact_key_shape" in str(exc), exc
        else:
            raise AssertionError(
                f"exact_proposal_key {_bad_key!r} passed the CHECK")
    assert store.fetch_rows(
        "proposal_registration", {"proposal_id": "prop-bad-key"}) == []
    results.append(("exact-key-check-existence-legs", "OK",
                    "the fresh-schema CHECK refuses {} and "
                    "single-key exact_proposal_key rows (missing "
                    "keys make jsonb_typeof NULL; existence legs "
                    "close it)"))

    # -- round-6 group 6: NOT_APPROVED carrying APPLIED objects --------------
    prop_na = svc.register_proposal(
        exact_key=ExactProposalKey("M09", "prop-fade-na", "asset-v1"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=1, proposal_digest="c" * 64,
        producer_module="M09", producer=producer)
    enq_na = svc.enqueue(
        command_kind="CONFIRM_FADE",
        proposal_ref=prop_na["registration_id"], proposal_version=1,
        proposal_digest="c" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-na",
                           "identity_cycle_id": "cycle-na"})
    review_na = svc.submit_review(
        proposal_ref=prop_na["registration_id"], proposal_version=1,
        proposal_digest="c" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-na",))
    draft_na = svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-fade-na", command_kind="CONFIRM_FADE",
            queue_version_id=enq_na["queue_version_id"],
            proposal_ref=prop_na["registration_id"], proposal_version=1,
            proposal_digest="c" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review_na["review_id"]),
        builder=builder)
    approval_na = svc.approve(command_id="cmd-fade-na", owner=approver,
                              decision="NOT_APPROVED")
    key_na = execution_idempotency_key(approval_na["approval_id"],
                                       "cmd-fade-na")
    store.insert_row("command_ledger", {
        "command_id": "cmd-fade-na",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-na",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": key_na,
        "command_digest": draft_na["command_digest"],
        "approval_ref": approval_na["approval_id"],
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-fade-na",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    store.insert_row("applied_command_receipt", {
        "receipt_id": "rcpt-fade-na",
        "command_id": "cmd-fade-na",
        "command_group_id": None,
        "approval_ref": approval_na["approval_id"],
        "command_digest": draft_na["command_digest"],
        "execution_idempotency_key": key_na,
        "publication_set_ref": "pubset-fade-na",
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "row_payload": {},
        "receipt_digest": "5" * 64,
    })
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-na", executor=executor,
                            auditor=auditor, builder=builder),
        "not-approved-with-applied-objects", results,
        must_contain="NOT_APPROVED command carries APPLIED objects")
    results.append(("not-approved-applied-scan", "OK",
                    "a NOT_APPROVED command with a planted APPLIED "
                    "pair and NO attempt rows is refused by the "
                    "step-3 scan instead of replaying APPLIED"))

    # -- round-6 group 6: BLOCKED replay must not mask a second terminal -----
    enq_mk, draft_mk, approval_mk = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-mk",
        command_id="cmd-fade-mk", mainline_id="mainline-probe-mk",
        digest="1" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    key_mk = execution_idempotency_key(approval_mk["approval_id"],
                                       "cmd-fade-mk")
    _mk_started = datetime(2026, 12, 18, tzinfo=timezone.utc)
    store.insert_row("command_attempt", {
        "attempt_id": "att-mk-blocked",
        "group_attempt_id": None,
        "command_group_id": None,
        "command_id": "cmd-fade-mk",
        "execution_idempotency_key": key_mk,
        "command_digest": draft_mk["command_digest"],
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "attempt_started_at": _mk_started,
        "attempt_digest": digest_of("CommandAttempt", {
            "attempt_id": "att-mk-blocked",
            "attempt_started_at": _mk_started,
            "command_digest": draft_mk["command_digest"],
            "command_group_id": None,
            "command_id": "cmd-fade-mk",
            "environment_binding": binding,
            "execution_idempotency_key": key_mk,
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": "CMD_EXECUTOR",
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "group_attempt_id": None,
        }),
    })
    mk_audit = svc._failed_audit(
        command_id="cmd-fade-mk", attempt_id="att-mk-blocked",
        attempt_kind="COMMAND_ATTEMPT",
        failure_class="EXECUTION_FAILURE",
        failure_code="CAS_CONFLICT", failure_outcome="BLOCKED",
        failure_detail_ref="SS5.3:probe-dual-terminal",
        principal=auditor, rollback_confirmed=True)
    _mk_fields = {
        "attempt_id": "att-mk-blocked",
        "attempt_result_event_id": "arev-mk-blocked",
        "attempt_termination_kind": "DETERMINISTIC_REJECTION",
        "command_group_id": None,
        "command_id": "cmd-fade-mk",
        "execution_idempotency_key": key_mk,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "failure_audit_ref": mk_audit["failed_audit_id"],
        "finished_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "group_attempt_id": None,
        "receipt_ref": None,
        "recorded_by_principal_id": auditor["principal_id"],
        "recorded_by_principal_kind": auditor["principal_kind"],
        "recorded_by_verified_identity_ref":
            auditor["identity_registration_id"],
        "result_status": "BLOCKED",
    }
    _mk_row = dict(_mk_fields)
    _mk_row["result_digest"] = digest_of(
        "CommandAttemptResultEvent", _mk_fields)
    store.insert_row("command_attempt_result_event", _mk_row)
    store.insert_row("command_ledger", {
        "command_id": "cmd-fade-mk",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-mk",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": "key-mk-foreign",
        "command_digest": draft_mk["command_digest"],
        "approval_ref": approval_mk["approval_id"],
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-fade-mk",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-mk", executor=executor,
                            auditor=auditor, builder=builder),
        "blocked-replay-dual-terminal-masked", results,
        must_contain="different execution key")
    results.append(("dual-terminal-command-axis-scan", "OK",
                    "a ledger row under this command_id carrying a "
                    "different execution key surfaces in the step-3 "
                    "scan instead of being masked by the BLOCKED "
                    "replay"))

    # -- round-6 group 6: withdrawn replay must not mask a second terminal ---
    prop_wd = svc.register_proposal(
        exact_key=ExactProposalKey("M11", "prop-admit-wd", "asset-v1"),
        proposal_kind="ADMISSION_PROPOSED",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="2" * 64, producer_module="M11",
        producer=producer, qualification_domain="MAINLINE")
    enq_wd = svc.enqueue(
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_ref=prop_wd["registration_id"], proposal_version=1,
        proposal_digest="2" * 64, actor=builder,
        subject_key_parts={"qualification_key": "qual-probe-wd",
                           "previous_qualification_segment_id": None})
    draft_wd = svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-admit-wd",
            command_kind="ADMIT_POOL_QUALIFICATION",
            queue_version_id=enq_wd["queue_version_id"],
            proposal_ref=prop_wd["registration_id"], proposal_version=1,
            proposal_digest="2" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            affected_domains=(SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                              SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE)),
        builder=builder)
    svc.approve(
        command_id="cmd-admit-wd", owner=approver, decision="APPROVED",
        review_mode="OWNER_DIRECT_RULING",
        direct_ruling_basis_refs=("basis-admit-wd",),
        direct_ruling_declaration="pool major matter direct ruling")
    svc.withdraw_approval(command_id="cmd-admit-wd", owner=approver,
                          reason_ref="probe-withdraw-wd")
    store.insert_row("command_ledger", {
        "command_id": "cmd-admit-wd",
        "command_group_id": None,
        "command_kind": "ADMIT_POOL_QUALIFICATION",
        "target_domain": "ACTIVE_POOL_T_MINUS_1",
        "target_identity_key": "qual-probe-wd",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": "key-wd-foreign",
        "command_digest": draft_wd["command_digest"],
        "approval_ref": "appr-foreign-wd",
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-admit-wd",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    _expect_error(
        lambda: svc.execute(command_id="cmd-admit-wd", executor=executor,
                            auditor=auditor, builder=builder),
        "withdrawn-replay-dual-terminal-masked", results,
        must_contain="different execution key")
    results.append(("withdrawn-dual-terminal-scan", "OK",
                    "a withdrawn command whose command_id carries a "
                    "foreign-key ledger row is refused by the "
                    "step-3 scan instead of replaying WITHDRAWN"))

    # -- round-6 group 6/8: malformed refs shapes at the CAS stage -----------
    enq_pa, draft_pa, approval_pa = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-pa",
        command_id="cmd-fade-pa", mainline_id="mainline-probe-pa",
        digest="d" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."command_draft" '
                "SET payload = jsonb_set(payload, "
                "'{prior_applied_dependency_refs}', "
                "'\"not-a-list\"') "
                "WHERE command_id = %s", ("cmd-fade-pa",))
    out = svc.execute(command_id="cmd-fade-pa", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "KNOWN_PRIOR_VIOLATION"
    pa_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-pa",
         "failure_code": "KNOWN_PRIOR_VIOLATION"})
    assert pa_audits and \
        "prior-applied" in pa_audits[0]["failure_detail_ref"], pa_audits
    results.append(("prior-applied-shape-finalised", "OK",
                    "a planted string prior_applied_dependency_refs "
                    "receives the audited KNOWN_PRIOR_VIOLATION "
                    "finalisation at the CAS stage"))
    enq_kp2, draft_kp2, approval_kp2 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-kp2",
        command_id="cmd-fade-kp2", mainline_id="mainline-probe-kp2",
        digest="e" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE "{SCHEMA}"."command_draft" '
                "SET payload = jsonb_set(payload, "
                "'{known_prior_command_refs}', '\"not-a-list\"') "
                "WHERE command_id = %s", ("cmd-fade-kp2",))
    out = svc.execute(command_id="cmd-fade-kp2", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "KNOWN_PRIOR_VIOLATION"
    kp2_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-kp2",
         "failure_code": "KNOWN_PRIOR_VIOLATION"})
    assert kp2_audits and \
        "known-prior:malformed-refs-shape" in \
        kp2_audits[0]["failure_detail_ref"], kp2_audits
    results.append(("known-prior-shape-finalised", "OK",
                    "a planted string known_prior_command_refs "
                    "receives the audited KNOWN_PRIOR_VIOLATION "
                    "finalisation at the CAS stage"))

    # -- round-11 Major 1: prior-applied dependencies RESOLVED ----------------
    # SS3.1 line 1690: before execution, any prior_applied_dependency
    # ref not APPLIED is BLOCKED.  Rounds 5-10 only shape-checked
    # the refs; the CAS stage now resolves each referenced command
    # (ledger row + applied receipt, this environment) and finalises
    # an unmet dependency as DEPENDENCY_NOT_APPLIED.
    enq_d1, draft_d1, approval_d1 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-d1",
        command_id="cmd-fade-d1", mainline_id="mainline-probe-d1",
        digest="1" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc),
        prior_applied_dependency_refs=("cmd-ghost-dependency",))
    out = svc.execute(command_id="cmd-fade-d1", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "DEPENDENCY_NOT_APPLIED"
    dep_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-d1",
         "failure_code": "DEPENDENCY_NOT_APPLIED"})
    assert dep_audits and \
        "missing-ledger-row" in dep_audits[0]["failure_detail_ref"] and \
        "cmd-ghost-dependency" in dep_audits[0]["failure_detail_ref"], \
        dep_audits
    assert store.fetch_rows(
        "applied_command_receipt",
        {"command_id": "cmd-fade-d1"}) == []
    state, _ = svc.derive_queue_state(enq_d1["queue_version_id"])
    assert state == "COMMAND_BLOCKED"
    results.append(("r11a-dependency-missing-finalised", "OK",
                    "a dependency naming no ledger row receives the "
                    "audited DEPENDENCY_NOT_APPLIED finalisation "
                    "(SS3.1 line 1690), not the bare no-executor "
                    "refusal or a misclassified CAS_CONFLICT"))
    # The dependency exists as a command but closed BLOCKED
    # (cmd-fade-8, finalised above): not APPLIED, same gate.
    enq_d2, draft_d2, approval_d2 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-d2",
        command_id="cmd-fade-d2", mainline_id="mainline-probe-d2",
        digest="2" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc),
        prior_applied_dependency_refs=("cmd-fade-8",))
    out = svc.execute(command_id="cmd-fade-d2", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "DEPENDENCY_NOT_APPLIED"
    dep_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-d2",
         "failure_code": "DEPENDENCY_NOT_APPLIED"})
    assert dep_audits and \
        "missing-ledger-row" in dep_audits[0]["failure_detail_ref"] and \
        "cmd-fade-8" in dep_audits[0]["failure_detail_ref"], dep_audits
    state, _ = svc.derive_queue_state(enq_d2["queue_version_id"])
    assert state == "COMMAND_BLOCKED"
    results.append(("r11b-dependency-other-terminal-finalised", "OK",
                    "a dependency that closed BLOCKED is not APPLIED "
                    "and finalises its dependent as "
                    "DEPENDENCY_NOT_APPLIED"))
    # The dependency is registered and approved but never executed
    # (non-terminal): not APPLIED, same gate.
    enq_dp, draft_dp, approval_dp = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer,
        prop_id="prop-dep-pending", command_id="cmd-dep-pending",
        mainline_id="mainline-probe-dp", digest="3" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    enq_d3, draft_d3, approval_d3 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-d3",
        command_id="cmd-fade-d3", mainline_id="mainline-probe-d3",
        digest="4" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc),
        prior_applied_dependency_refs=("cmd-dep-pending",))
    out = svc.execute(command_id="cmd-fade-d3", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "DEPENDENCY_NOT_APPLIED"
    dep_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-d3",
         "failure_code": "DEPENDENCY_NOT_APPLIED"})
    assert dep_audits and \
        "missing-ledger-row" in dep_audits[0]["failure_detail_ref"] and \
        "cmd-dep-pending" in dep_audits[0]["failure_detail_ref"], \
        dep_audits
    results.append(("r11c-dependency-not-yet-applied-finalised", "OK",
                    "an approved-but-never-executed dependency is "
                    "not APPLIED and finalises its dependent as "
                    "DEPENDENCY_NOT_APPLIED"))
    # Planted ledger row WITHOUT its applied receipt: the pair is
    # incomplete, so the dependency is not APPLIED.
    store.insert_row("command_ledger", {
        "command_id": "cmd-dep-noreceipt",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-d4",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": execution_idempotency_key(
            "approval-dep-noreceipt", "cmd-dep-noreceipt"),
        "command_digest": "6" * 64,
        "approval_ref": "approval-dep-noreceipt",
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-dep-noreceipt",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    enq_d4, draft_d4, approval_d4 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-d4",
        command_id="cmd-fade-d4", mainline_id="mainline-probe-d4",
        digest="7" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc),
        prior_applied_dependency_refs=("cmd-dep-noreceipt",))
    out = svc.execute(command_id="cmd-fade-d4", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "DEPENDENCY_NOT_APPLIED"
    dep_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-d4",
         "failure_code": "DEPENDENCY_NOT_APPLIED"})
    assert dep_audits and \
        "missing-applied-receipt" in \
        dep_audits[0]["failure_detail_ref"], dep_audits
    results.append(("r11d-dependency-missing-receipt-finalised", "OK",
                    "a ledger row without its applied receipt is "
                    "not APPLIED and finalises its dependent as "
                    "DEPENDENCY_NOT_APPLIED"))
    # Planted ledger row under a FOREIGN environment binding: not
    # this environment's APPLIED command.
    store.insert_row("command_ledger", {
        "command_id": "cmd-dep-foreign",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-d5",
        "environment_binding_digest": "f" * 64,
        "execution_idempotency_key": execution_idempotency_key(
            "approval-dep-foreign", "cmd-dep-foreign"),
        "command_digest": "6" * 64,
        "approval_ref": "approval-dep-foreign",
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-dep-foreign",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    enq_d5, draft_d5, approval_d5 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-d5",
        command_id="cmd-fade-d5", mainline_id="mainline-probe-d5",
        digest="8" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc),
        prior_applied_dependency_refs=("cmd-dep-foreign",))
    out = svc.execute(command_id="cmd-fade-d5", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["failure_code"] == "DEPENDENCY_NOT_APPLIED"
    dep_audits = store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-d5",
         "failure_code": "DEPENDENCY_NOT_APPLIED"})
    assert dep_audits and \
        "foreign-environment" in dep_audits[0]["failure_detail_ref"], \
        dep_audits
    results.append(("r11e-dependency-foreign-environment-finalised",
                    "OK",
                    "a foreign-environment ledger row is not this "
                    "environment's APPLIED command and finalises "
                    "its dependent as DEPENDENCY_NOT_APPLIED"))
    # Positive: a fully APPLIED dependency (ledger row + applied
    # receipt, this environment) passes the gate untouched -- the
    # dependent proceeds to the CAS-stage / slice-2 executor
    # outcomes (CAS_CONFLICT finalisation or the executor's own
    # audited BLOCKED, e.g. SPEC_DERIVATION_MISSING for a
    # spec-less slice-1 draft) and earns NO dependency audit.
    _key_da = execution_idempotency_key(
        "approval-dep-applied", "cmd-dep-applied")
    store.insert_row("command_ledger", {
        "command_id": "cmd-dep-applied",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-d6",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": _key_da,
        "command_digest": "6" * 64,
        "approval_ref": "approval-dep-applied",
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-dep-applied",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    store.insert_row("applied_command_receipt", {
        "receipt_id": "rcpt-dep-applied",
        "command_id": "cmd-dep-applied",
        "command_group_id": None,
        "approval_ref": "approval-dep-applied",
        "command_digest": "6" * 64,
        "execution_idempotency_key": _key_da,
        "publication_set_ref": "pubset-dep-applied",
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "row_payload": {},
        "receipt_digest": "5" * 64,
    })
    enq_d6, draft_d6, approval_d6 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-d6",
        command_id="cmd-fade-d6", mainline_id="mainline-probe-d6",
        digest="9" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc),
        prior_applied_dependency_refs=("cmd-dep-applied",))
    try:
        out = svc.execute(command_id="cmd-fade-d6", executor=executor,
                          auditor=auditor, builder=builder)
        assert out.get("failure_code") != "DEPENDENCY_NOT_APPLIED", out
        _dep_outcome = out.get("failure_code") or out["state"]
    except CmdContractError as exc:
        raise AssertionError(
            f"slice-2 execute must finalise, not raise: {exc}")
    assert store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-d6",
         "failure_code": "DEPENDENCY_NOT_APPLIED"}) == []
    results.append(("r11f-dependency-applied-passes-gate", "OK",
                    "a fully APPLIED dependency passes the SS3.1 "
                    "gate untouched (dependent reached the "
                    f"pre-existing outcome: {_dep_outcome}) and "
                    "earns no DEPENDENCY_NOT_APPLIED audit"))

    # -- round-6 supplement item 1: replay returns are redacted --------------
    prop_nr = svc.register_proposal(
        exact_key=ExactProposalKey("M09", "prop-fade-nr", "asset-v1"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=1, proposal_digest="3" * 64,
        producer_module="M09", producer=producer)
    enq_nr = svc.enqueue(
        command_kind="CONFIRM_FADE",
        proposal_ref=prop_nr["registration_id"], proposal_version=1,
        proposal_digest="3" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-nr",
                           "identity_cycle_id": "cycle-nr"})
    review_nr = svc.submit_review(
        proposal_ref=prop_nr["registration_id"], proposal_version=1,
        proposal_digest="3" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-nr",))
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-fade-nr", command_kind="CONFIRM_FADE",
            queue_version_id=enq_nr["queue_version_id"],
            proposal_ref=prop_nr["registration_id"], proposal_version=1,
            proposal_digest="3" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review_nr["review_id"]),
        builder=builder)
    svc.approve(command_id="cmd-fade-nr", owner=approver,
                decision="NOT_APPROVED")
    out = svc.execute(command_id="cmd-fade-nr", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "NOT_APPROVED"
    assert out["approval"]["owner_verified_identity_ref"] is None
    assert out["approval"]["owner_principal_id"] == \
        approver["principal_id"]
    stored_na = store.fetch_one(
        "owner_approval_record", {"command_id": "cmd-fade-nr"})
    assert stored_na["owner_verified_identity_ref"] == \
        approver["identity_registration_id"]
    results.append(("replay-redaction-not-approved", "OK",
                    "the NOT_APPROVED replay returns the approval "
                    "row with owner_verified_identity_ref=None; the "
                    "stored row keeps the real ref"))
    prop_wr = svc.register_proposal(
        exact_key=ExactProposalKey("M11", "prop-admit-wr", "asset-v1"),
        proposal_kind="ADMISSION_PROPOSED",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="4" * 64, producer_module="M11",
        producer=producer, qualification_domain="MAINLINE")
    enq_wr = svc.enqueue(
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_ref=prop_wr["registration_id"], proposal_version=1,
        proposal_digest="4" * 64, actor=builder,
        subject_key_parts={"qualification_key": "qual-probe-wr",
                           "previous_qualification_segment_id": None})
    svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-admit-wr",
            command_kind="ADMIT_POOL_QUALIFICATION",
            queue_version_id=enq_wr["queue_version_id"],
            proposal_ref=prop_wr["registration_id"], proposal_version=1,
            proposal_digest="4" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            affected_domains=(SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                              SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE)),
        builder=builder)
    svc.approve(
        command_id="cmd-admit-wr", owner=approver, decision="APPROVED",
        review_mode="OWNER_DIRECT_RULING",
        direct_ruling_basis_refs=("basis-admit-wr",),
        direct_ruling_declaration="pool major matter direct ruling")
    svc.withdraw_approval(command_id="cmd-admit-wr", owner=approver,
                          reason_ref="probe-withdraw-wr")
    out = svc.execute(command_id="cmd-admit-wr", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "WITHDRAWN"
    assert out["decision_event"]["owner_verified_identity_ref"] is None
    results.append(("replay-redaction-withdrawn", "OK",
                    "the WITHDRAWN replay returns the decision "
                    "event with owner_verified_identity_ref=None"))
    enq_ar, draft_ar, approval_ar = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-ar",
        command_id="cmd-fade-ar", mainline_id="mainline-probe-ar",
        digest="5" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    key_ar = execution_idempotency_key(approval_ar["approval_id"],
                                       "cmd-fade-ar")
    store.insert_row("command_ledger", {
        "command_id": "cmd-fade-ar",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-ar",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": key_ar,
        "command_digest": draft_ar["command_digest"],
        "approval_ref": approval_ar["approval_id"],
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-fade-ar",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    store.insert_row("applied_command_receipt", {
        "receipt_id": "rcpt-fade-ar",
        "command_id": "cmd-fade-ar",
        "command_group_id": None,
        "approval_ref": approval_ar["approval_id"],
        "command_digest": draft_ar["command_digest"],
        "execution_idempotency_key": key_ar,
        "publication_set_ref": "pubset-fade-ar",
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "row_payload": {},
        "receipt_digest": "5" * 64,
    })
    out = svc.execute(command_id="cmd-fade-ar", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "APPLIED"
    assert out["ledger"]["executor_verified_identity_ref"] is None
    stored_ar = store.fetch_one(
        "command_ledger", {"command_id": "cmd-fade-ar"})
    assert stored_ar["executor_verified_identity_ref"] == \
        executor["identity_registration_id"]
    results.append(("replay-redaction-applied", "OK",
                    "the APPLIED replay returns the ledger row "
                    "with executor_verified_identity_ref=None; the "
                    "stored row keeps the real ref"))

    # -- round-6 supplement item 2: forged terminal attempt refused ----------
    enq_fg, draft_fg, approval_fg = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-fg",
        command_id="cmd-fade-fg", mainline_id="mainline-probe-fg",
        digest="6" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    key_fg = execution_idempotency_key(approval_fg["approval_id"],
                                       "cmd-fade-fg")
    _fg_started = datetime(2026, 12, 18, tzinfo=timezone.utc)
    store.insert_row("command_attempt", {
        "attempt_id": "att-fg-blocked",
        "group_attempt_id": None,
        "command_group_id": None,
        "command_id": "cmd-fade-fg",
        "execution_idempotency_key": key_fg,
        "command_digest": draft_fg["command_digest"],
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            auditor["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "attempt_started_at": _fg_started,
        "attempt_digest": "0" * 64,
    })
    fg_audit = svc._failed_audit(
        command_id="cmd-fade-fg", attempt_id="att-fg-blocked",
        attempt_kind="COMMAND_ATTEMPT",
        failure_class="EXECUTION_FAILURE",
        failure_code="CAS_CONFLICT", failure_outcome="BLOCKED",
        failure_detail_ref="SS5.3:probe-forged-attempt",
        principal=auditor, rollback_confirmed=True)
    _fg_fields = {
        "attempt_id": "att-fg-blocked",
        "attempt_result_event_id": "arev-fg-blocked",
        "attempt_termination_kind": "DETERMINISTIC_REJECTION",
        "command_group_id": None,
        "command_id": "cmd-fade-fg",
        "execution_idempotency_key": key_fg,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            auditor["identity_registration_id"],
        "failure_audit_ref": fg_audit["failed_audit_id"],
        "finished_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "group_attempt_id": None,
        "receipt_ref": None,
        "recorded_by_principal_id": auditor["principal_id"],
        "recorded_by_principal_kind": auditor["principal_kind"],
        "recorded_by_verified_identity_ref":
            auditor["identity_registration_id"],
        "result_status": "BLOCKED",
    }
    _fg_row = dict(_fg_fields)
    _fg_row["result_digest"] = "0" * 64
    store.insert_row("command_attempt_result_event", _fg_row)
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-fg", executor=executor,
                            auditor=auditor, builder=builder),
        "forged-terminal-attempt-refused", results,
        must_contain="does not verify")
    fg_foreign = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-fg",
         "failure_code": "FOREIGN_OBJECT_REFUSAL"})
        if "step3-attempt-identity" in r["failure_detail_ref"]]
    assert fg_foreign, "forged-attempt FOREIGN audit row missing"
    results.append(("terminal-attempt-identity-verified", "OK",
                    "a planted BLOCKED attempt naming the executor "
                    "but carrying the auditor's identity ref and "
                    "unrecomputed digests is refused with a "
                    "FOREIGN_OBJECT_REFUSAL audit, not replayed"))

    # -- round-6 supplement item 2b: FAILED evidence principal verified ------
    enq_fe, draft_fe, approval_fe = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-fe",
        command_id="cmd-fade-fe", mainline_id="mainline-probe-fe",
        digest="7" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    key_fe = execution_idempotency_key(approval_fe["approval_id"],
                                       "cmd-fade-fe")
    _fe_started = datetime(2026, 12, 18, tzinfo=timezone.utc)
    store.insert_row("command_attempt", {
        "attempt_id": "att-fe-failed",
        "group_attempt_id": None,
        "command_group_id": None,
        "command_id": "cmd-fade-fe",
        "execution_idempotency_key": key_fe,
        "command_digest": draft_fe["command_digest"],
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "attempt_started_at": _fe_started,
        "attempt_digest": digest_of("CommandAttempt", {
            "attempt_id": "att-fe-failed",
            "attempt_started_at": _fe_started,
            "command_digest": draft_fe["command_digest"],
            "command_group_id": None,
            "command_id": "cmd-fade-fe",
            "environment_binding": binding,
            "execution_idempotency_key": key_fe,
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": "CMD_EXECUTOR",
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "group_attempt_id": None,
        }),
    })
    store.insert_row("failed_attempt_audit_record", {
        "failed_audit_id": "faudit-fe-forged",
        "attempt_id": "att-fe-failed",
        "command_id": "cmd-fade-fe",
        "attempt_kind": "COMMAND_ATTEMPT",
        "failure_class": "EXECUTION_FAILURE",
        "failure_code": "TECHNICAL_FAILURE",
        "failure_outcome": "FAILED",
        "failure_detail_ref": "SS7.3:probe-forged-evidence",
        "request_ref": None,
        "production_manifest_ref": None,
        "rollback_confirmed": True,
        "principal_id": auditor["principal_id"],
        "principal_kind": auditor["principal_kind"],
        "principal_verified_identity_ref":
            executor["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "observed_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "audit_digest": "0" * 64,
    })
    _fe_fields = {
        "attempt_id": "att-fe-failed",
        "attempt_result_event_id": "arev-fe-failed",
        "attempt_termination_kind": "TECHNICAL_FAILURE",
        "command_group_id": None,
        "command_id": "cmd-fade-fe",
        "execution_idempotency_key": key_fe,
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "failure_audit_ref": "faudit-fe-forged",
        "finished_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "group_attempt_id": None,
        "receipt_ref": None,
        "recorded_by_principal_id": auditor["principal_id"],
        "recorded_by_principal_kind": auditor["principal_kind"],
        "recorded_by_verified_identity_ref":
            auditor["identity_registration_id"],
        "result_status": "FAILED",
    }
    _fe_row = dict(_fe_fields)
    _fe_row["result_digest"] = digest_of(
        "CommandAttemptResultEvent", _fe_fields)
    store.insert_row("command_attempt_result_event", _fe_row)
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-fe", executor=executor,
                            auditor=auditor, builder=builder),
        "failed-evidence-principal-refused", results,
        must_contain="does not verify")
    fe_foreign = [r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"command_id": "cmd-fade-fe",
         "failure_code": "FOREIGN_OBJECT_REFUSAL"})
        if "result-event-failure-audit-binding-mismatch"
        in r["failure_detail_ref"]]
    assert fe_foreign, "FAILED-evidence FOREIGN audit row missing"
    results.append(("failed-evidence-principal-verified", "OK",
                    "a FAILED attempt whose rollback evidence "
                    "names the auditor but carries the executor's "
                    "identity ref is refused with a "
                    "FOREIGN_OBJECT_REFUSAL audit (round-8 item "
                    "4: the evidence principal trio must equal "
                    "the terminal's recorded_by trio, so the "
                    "binding leg fires before the evidence "
                    "principal leg that rounds 1-7 asserted)"))

    # -- round-6 supplement item 3: invisible withdrawal refused -------------
    enq_iw, draft_iw, approval_iw = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-iw",
        command_id="cmd-fade-iw", mainline_id="mainline-probe-iw",
        digest="8" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    _iw_fields = {
        "approval_ref": "appr-foreign-iw",
        "command_digest": draft_iw["command_digest"],
        "command_id": "cmd-fade-iw",
        "decided_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "decision_event_id": "dec-planted-iw",
        "decision_kind": "WITHDRAW_BEFORE_EXECUTION",
        "environment_binding": binding,
        "owner_principal_id": approver["principal_id"],
        "owner_principal_kind": approver["principal_kind"],
        "owner_verified_identity_ref":
            approver["identity_registration_id"],
        "reason_ref": "planted-invisible-withdrawal",
    }
    _iw_row = {
        "decision_event_id": "dec-planted-iw",
        "approval_ref": "appr-foreign-iw",
        "command_id": "cmd-fade-iw",
        "command_digest": draft_iw["command_digest"],
        "decision_kind": "WITHDRAW_BEFORE_EXECUTION",
        "owner_principal_id": approver["principal_id"],
        "owner_principal_kind": approver["principal_kind"],
        "owner_verified_identity_ref":
            approver["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "reason_ref": "planted-invisible-withdrawal",
        "decided_at": _iw_fields["decided_at"],
        "decision_digest": digest_of("OwnerDecisionEvent", _iw_fields),
    }
    store.insert_row("owner_decision_event", _iw_row)
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-iw", executor=executor,
                            auditor=auditor, builder=builder),
        "invisible-withdrawal-refused", results,
        must_contain="different approval_ref")
    results.append(("withdrawal-command-axis-scan", "OK",
                    "a withdrawal event planted under this "
                    "command_id with a foreign approval_ref is "
                    "caught by the command_id-axis scan; execute "
                    "cannot walk past it into the CAS stage"))

    # -- round-6 supplement item 4: three checks precede unaudited exits -----
    _sb_before = len([r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:source-blocked" in r["failure_detail_ref"]])
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref=zhong_prop["registration_id"],
            proposal_version=1, proposal_digest="9" * 64,
            decision="CONFIRMED", reviewer=analyst,
            evidence_refs=("ev-zj2",)),
        "submit-review-blocked-before-digest", results,
        must_contain="source-blocked")
    _sb_after = len([r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:source-blocked" in r["failure_detail_ref"]])
    assert _sb_after == _sb_before + 1, \
        "source-blocked audit not written ahead of the digest exit"
    _op_before = len([r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:OP_OPINION" in r["failure_detail_ref"]])
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref=op_prop["registration_id"], proposal_version=1,
            proposal_digest="9" * 64, decision="CONFIRMED",
            reviewer=analyst, evidence_refs=("ev-op2",)),
        "submit-review-opinion-before-digest", results,
        must_contain="opinion only")
    _op_after = len([r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:OP_OPINION" in r["failure_detail_ref"]])
    assert _op_after == _op_before + 1, \
        "OP_OPINION audit not written ahead of the digest exit"
    results.append(("submit-review-three-checks-first", "OK",
                    "source-blocked and OP_OPINION reviews with a "
                    "WRONG digest are still refused by the three "
                    "checks WITH audits; the unaudited digest exit "
                    "no longer fires first"))

    # -- round-7 item 1: withdrawn residue closure replays WITHDRAWN ---------
    prop_wc = svc.register_proposal(
        exact_key=ExactProposalKey("M11", "prop-admit-wc", "asset-v1"),
        proposal_kind="ADMISSION_PROPOSED",
        proposal_source_kind="SYSTEM", proposal_version=1,
        proposal_digest="a" * 64, producer_module="M11",
        producer=producer, qualification_domain="MAINLINE")
    enq_wc = svc.enqueue(
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_ref=prop_wc["registration_id"], proposal_version=1,
        proposal_digest="a" * 64, actor=builder,
        subject_key_parts={"qualification_key": "qual-probe-wc",
                           "previous_qualification_segment_id": None})
    draft_wc = svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-admit-wc",
            command_kind="ADMIT_POOL_QUALIFICATION",
            queue_version_id=enq_wc["queue_version_id"],
            proposal_ref=prop_wc["registration_id"], proposal_version=1,
            proposal_digest="a" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            affected_domains=(SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                              SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE)),
        builder=builder)
    approval_wc = svc.approve(
        command_id="cmd-admit-wc", owner=approver, decision="APPROVED",
        review_mode="OWNER_DIRECT_RULING",
        direct_ruling_basis_refs=("basis-admit-wc",),
        direct_ruling_declaration="pool major matter direct ruling")
    svc.withdraw_approval(command_id="cmd-admit-wc", owner=approver,
                          reason_ref="probe-withdraw-wc")
    key_wc = execution_idempotency_key(approval_wc["approval_id"],
                                       "cmd-admit-wc")
    _wc_started = datetime(2026, 12, 18, tzinfo=timezone.utc)
    store.insert_row("command_attempt", {
        "attempt_id": "att-wc-applying",
        "group_attempt_id": None,
        "command_group_id": None,
        "command_id": "cmd-admit-wc",
        "execution_idempotency_key": key_wc,
        "command_digest": draft_wc["command_digest"],
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "environment_binding_digest": binding.binding_digest,
        "attempt_started_at": _wc_started,
        "attempt_digest": digest_of("CommandAttempt", {
            "attempt_id": "att-wc-applying",
            "attempt_started_at": _wc_started,
            "command_digest": draft_wc["command_digest"],
            "command_group_id": None,
            "command_id": "cmd-admit-wc",
            "environment_binding": binding,
            "execution_idempotency_key": key_wc,
            "executor_principal_id": executor["principal_id"],
            "executor_principal_kind": "CMD_EXECUTOR",
            "executor_verified_identity_ref":
                executor["identity_registration_id"],
            "group_attempt_id": None,
        }),
    })
    out = svc.execute(command_id="cmd-admit-wc", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "WITHDRAWN"
    _wc_terminal = store.fetch_rows(
        "command_attempt_result_event",
        {"attempt_id": "att-wc-applying"})
    assert len(_wc_terminal) == 1 and \
        _wc_terminal[0]["attempt_termination_kind"] == \
        "WITHDRAWN_BEFORE_COMMIT", _wc_terminal
    out = svc.execute(command_id="cmd-admit-wc", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "WITHDRAWN"
    assert out["idempotent_replay"] is True
    results.append(("withdrawn-residue-closure-replay", "OK",
                    "the withdrawn residue closure writes the "
                    "WITHDRAWN_BEFORE_COMMIT terminal and a second "
                    "execute REPLAYS WITHDRAWN (round-7 item 1: "
                    "the step-3 scan reads "
                    "attempt_termination_kind, not the "
                    "non-existent termination_kind)"))

    # -- round-7 item 1: NOT_APPROVED + WITHDRAWN pair is refused ------------
    prop_nw = svc.register_proposal(
        exact_key=ExactProposalKey("M09", "prop-fade-nw", "asset-v1"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=1, proposal_digest="b" * 64,
        producer_module="M09", producer=producer)
    enq_nw = svc.enqueue(
        command_kind="CONFIRM_FADE",
        proposal_ref=prop_nw["registration_id"], proposal_version=1,
        proposal_digest="b" * 64, actor=builder,
        subject_key_parts={"mainline_id": "mainline-probe-nw",
                           "identity_cycle_id": "cycle-nw"})
    review_nw = svc.submit_review(
        proposal_ref=prop_nw["registration_id"], proposal_version=1,
        proposal_digest="b" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-nw",))
    draft_nw = svc.register_draft(
        draft_fields=_draft_fields(
            command_id="cmd-fade-nw", command_kind="CONFIRM_FADE",
            queue_version_id=enq_nw["queue_version_id"],
            proposal_ref=prop_nw["registration_id"], proposal_version=1,
            proposal_digest="b" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.FORMAL_FADE_CMD,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE,
                              SnapshotDomain.FORMAL_FADE_CMD),
            review_ref=review_nw["review_id"]),
        builder=builder)
    approval_nw = svc.approve(command_id="cmd-fade-nw", owner=approver,
                              decision="NOT_APPROVED")
    svc._decision_event(
        approval_ref=approval_nw["approval_id"],
        command_id="cmd-fade-nw",
        command_digest=draft_nw["command_digest"],
        decision_kind="WITHDRAW_BEFORE_EXECUTION", owner=approver,
        reason_ref="probe-planted-nw")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-nw", executor=executor,
                            auditor=auditor, builder=builder),
        "not-approved-withdrawn-masked", results,
        must_contain="NOT_APPROVED command carries a WITHDRAW")
    results.append(("not-approved-withdrawn-scan", "OK",
                    "a NOT_APPROVED command carrying only a "
                    "withdrawal event (no attempts) is refused by "
                    "the step-3 scan instead of replaying "
                    "WITHDRAWN"))

    # -- round-7 supplement item 1: approval_ref-axis scan --------------------
    enq_b1, draft_b1, approval_b1 = _fade_chain(
        svc, binding=binding, builder=builder, analyst=analyst,
        approver=approver, producer=producer, prop_id="prop-fade-b1",
        command_id="cmd-fade-b1", mainline_id="mainline-probe-b1",
        digest="c" * 64,
        parent_as_of=datetime(2026, 12, 17, tzinfo=timezone.utc))
    store.insert_row("command_ledger", {
        "command_id": "cmd-foreign-b1",
        "command_group_id": None,
        "command_kind": "CONFIRM_FADE",
        "target_domain": "FORMAL_FADE_CMD",
        "target_identity_key": "mainline-probe-b1",
        "environment_binding_digest": binding.binding_digest,
        "execution_idempotency_key": "key-foreign-b1",
        "command_digest": draft_b1["command_digest"],
        "approval_ref": approval_b1["approval_id"],
        "conflict_domains": ["FORMAL_FADE_CMD"],
        "payload_digest": "3" * 64,
        "payload_ref": "draft-foreign-b1",
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "executor_principal_id": executor["principal_id"],
        "executor_principal_kind": "CMD_EXECUTOR",
        "executor_verified_identity_ref":
            executor["identity_registration_id"],
        "row_payload": {"conflict_domains": ["FORMAL_FADE_CMD"]},
        "command_ledger_digest": "4" * 64,
    })
    store.insert_row("applied_command_receipt", {
        "receipt_id": "rcpt-foreign-b1",
        "command_id": "cmd-foreign-b1",
        "command_group_id": None,
        "approval_ref": approval_b1["approval_id"],
        "command_digest": draft_b1["command_digest"],
        "execution_idempotency_key": "key-foreign-b1",
        "publication_set_ref": "pubset-foreign-b1",
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": datetime(2026, 12, 16, tzinfo=timezone.utc),
        "row_payload": {},
        "receipt_digest": "5" * 64,
    })
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-b1", executor=executor,
                            auditor=auditor, builder=builder),
        "approval-axis-invisible-applied", results,
        must_contain="approval_ref")
    results.append(("approval-axis-scan", "OK",
                    "an APPLIED pair planted under this approval "
                    "with a foreign command_id / execution key is "
                    "caught by the approval_ref-axis scan in "
                    "step 3"))

    # -- round-7 supplement item 3: roots shape precedes the empty check -----
    _expect_error(
        lambda: svc.enqueue(
            command_kind="ESTABLISH_MAINLINE",
            proposal_ref=prop6["registration_id"], proposal_version=1,
            proposal_digest="6" * 64, actor=builder,
            root_identity_refs=123),
        "establish-roots-int-refused", results,
        must_contain="tuple/list of non-empty")
    results.append(("roots-shape-before-empty-check", "OK",
                    "root_identity_refs=123 is refused by the "
                    "strict shape check, not by a bare TypeError "
                    "from tuple() at the ESTABLISH empty check"))

    # -- round-7 supplement item 4: parts keys must all be strings ------------
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64,
            actor=builder,
            subject_key_parts={123: "x",
                               "mainline_id": "mainline-parts",
                               "identity_cycle_id": "cycle-parts"}),
        "enqueue-parts-int-key-refused", results,
        must_contain="keys must all be strings")
    results.append(("parts-keys-all-strings", "OK",
                    "a subject_key_parts dict carrying an int key "
                    "is refused at enqueue instead of escaping as "
                    "a bare TypeError at the subject-key splat"))

    # -- round-7 item 6/7: subject-part negatives on the new rules ------------
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64,
            actor=builder,
            subject_key_parts={
                "group_member_subject_keys": [["key-a"]]}),
        "enqueue-group-list-element-refused", results,
        must_contain="str or key tuple")
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64,
            actor=builder,
            subject_key_parts={"group_member_subject_keys": [()]}),
        "enqueue-group-empty-tuple-refused", results,
        must_contain="non-empty")
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64,
            actor=builder,
            subject_key_parts={"role_type": 123}),
        "enqueue-role-type-non-str-refused", results,
        must_contain="role_type")
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=part_prop["registration_id"],
            proposal_version=1, proposal_digest="b" * 64,
            actor=builder,
            subject_key_parts={"mainline_id": ""}),
        "enqueue-scalar-empty-refused", results,
        must_contain="non-empty str")
    results.append(("subject-parts-round7-negatives", "OK",
                    "group list elements, empty group tuples, a "
                    "non-str role_type and an empty scalar part "
                    "are all refused at enqueue"))

    # -- round-7 item 7: themeless empty-Root REPLAY branch -------------------
    prop_te = svc.register_proposal(
        exact_key=ExactProposalKey("M09", "prop-fade-te", "asset-v1"),
        proposal_kind="E3_FADE_R1", proposal_source_kind="SYSTEM",
        proposal_version=1, proposal_digest="d" * 64,
        producer_module="M09", producer=producer)
    _te_key = review_subject_key(
        "CONFIRM_FADE", mainline_id="mainline-te",
        identity_cycle_id="cycle-te")
    store.insert_row("queue_version_registration", {
        "queue_version_id": "qver-te-themeless",
        "theme_id": None,
        "environment_binding_digest": binding.binding_digest,
        "proposal_ref": prop_te["registration_id"],
        "proposal_version": 1,
        "proposal_digest": "d" * 64,
        "subject_key_digest": subject_key_digest(_te_key),
        "queue_generation": 1,
        "prior_queue_version_id": None,
        "requeue_reason": None,
        "registered_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    })
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CONFIRM_FADE",
            proposal_ref=prop_te["registration_id"],
            proposal_version=1, proposal_digest="d" * 64,
            actor=builder,
            subject_key_parts={"mainline_id": "mainline-te",
                               "identity_cycle_id": "cycle-te"}),
        "themeless-empty-root-replay-branch", results,
        must_contain="empty Root set cannot replay")
    results.append(("themeless-empty-root-replay", "OK",
                    "a themeless generation whose digest and "
                    "subject match is still refused on the REPLAY "
                    "branch when the call carries an empty Root "
                    "set (the round-6 step only hit the ESTABLISH "
                    "front gate)"))

    # -- round-7 item 7: planted CHANGE_SCOPE registration at submit_review ---
    _cs_before = len([r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:CHANGE_SCOPE" in r["failure_detail_ref"]])
    store.insert_row("proposal_registration", {
        "registration_id": "reg-cs-planted",
        "environment_binding_digest": binding.binding_digest,
        "exact_proposal_key": {
            "producer_module_or_source": "M09",
            "proposal_id": "prop-cs-planted",
            "pinned_version_ref": "asset-v1"},
        "proposal_id": "prop-cs-planted",
        "proposal_kind": "E3_FADE_R1",
        "proposal_source_kind": "SYSTEM",
        "proposal_version": 1,
        "proposal_digest": "9" * 64,
        "pinned_version_ref": "asset-v1",
        "producer_module": "M09",
        "producer_principal_id": producer["principal_id"],
        "producer_principal_kind": "SYSTEM_PROPOSAL_PRODUCER",
        "producer_verified_identity_ref":
            producer["identity_registration_id"],
        "original_trade_date": None,
        "target_identity_key": None,
        "resolved_command_kind": "CHANGE_SCOPE",
        "source_blocked_reason": None,
        "registered_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "registration_digest": "0" * 64})
    _expect_error(
        lambda: svc.submit_review(
            proposal_ref="reg-cs-planted", proposal_version=1,
            proposal_digest="9" * 64, decision="CONFIRMED",
            reviewer=analyst, evidence_refs=("ev-cs",)),
        "submit-review-change-scope-planted", results,
        must_contain="CHANGE_SCOPE")
    _cs_after = len([r for r in store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "submit_review:CHANGE_SCOPE" in r["failure_detail_ref"]])
    assert _cs_after == _cs_before + 1, \
        "planted CHANGE_SCOPE submit_review audit not written"
    results.append(("submit-review-change-scope-planted", "OK",
                    "a proposal row planted with "
                    "resolved_command_kind=CHANGE_SCOPE (the "
                    "registration path cannot mint one) is refused "
                    "at submit_review by the third check, WITH "
                    "the ADMISSION_REJECTION audit"))

    # -- round-7 item 7: BLOCKED replay returns are redacted ------------------
    out = svc.execute(command_id="cmd-fade-3", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED"
    assert out["idempotent_replay"] is True
    assert out["result"]["executor_verified_identity_ref"] is None
    assert out["result"]["recorded_by_verified_identity_ref"] is None
    _stored_blocked = store.fetch_rows(
        "command_attempt_result_event", {"command_id": "cmd-fade-3"})
    assert _stored_blocked and \
        _stored_blocked[0]["executor_verified_identity_ref"] == \
        executor["identity_registration_id"]
    results.append(("replay-redaction-blocked", "OK",
                    "the BLOCKED replay returns the terminal row "
                    "with every *_verified_identity_ref=None; the "
                    "stored row keeps the real refs"))


    # -- round-8 negatives (issue #15 comment 7857299069) ---------------------
    # Items 4/5 terminal and evidence bindings, item 3's evidence
    # field checks, and the deterministically reachable plant forms
    # of items 1/2 (the step-2 / step-3 pre-scans refuse them; the
    # in-lock / conflict-exit forms are race-only -- code-verified
    # and disclosed in the delivery receipt, not stepped here).
    def _r8_attempt(attempt_id, command_id, key, cmd_digest, trio):
        _started = datetime(2026, 12, 18, tzinfo=timezone.utc)
        store.insert_row("command_attempt", {
            "attempt_id": attempt_id, "group_attempt_id": None,
            "command_group_id": None, "command_id": command_id,
            "execution_idempotency_key": key,
            "command_digest": cmd_digest,
            "executor_principal_id": trio["principal_id"],
            "executor_principal_kind": trio["principal_kind"],
            "executor_verified_identity_ref":
                trio["identity_registration_id"],
            "environment_binding_digest": binding.binding_digest,
            "attempt_started_at": _started,
            "attempt_digest": digest_of("CommandAttempt", {
                "attempt_id": attempt_id,
                "attempt_started_at": _started,
                "command_digest": cmd_digest,
                "command_group_id": None, "command_id": command_id,
                "environment_binding": binding,
                "execution_idempotency_key": key,
                "executor_principal_id": trio["principal_id"],
                "executor_principal_kind": trio["principal_kind"],
                "executor_verified_identity_ref":
                    trio["identity_registration_id"],
                "group_attempt_id": None}),
        })

    def _r8_result(attempt_id, event_id, command_id, key, status,
                   termination, recorded, receipt_ref=None,
                   failure_audit_ref=None, executor_trio=None):
        _xt = executor_trio or executor
        _fields = {
            "attempt_id": attempt_id,
            "attempt_result_event_id": event_id,
            "attempt_termination_kind": termination,
            "command_group_id": None, "command_id": command_id,
            "execution_idempotency_key": key,
            "executor_principal_id": _xt["principal_id"],
            "executor_principal_kind": _xt["principal_kind"],
            "executor_verified_identity_ref":
                _xt["identity_registration_id"],
            "failure_audit_ref": failure_audit_ref,
            "finished_at": datetime(2026, 12, 18,
                                    tzinfo=timezone.utc),
            "group_attempt_id": None, "receipt_ref": receipt_ref,
            "recorded_by_principal_id": recorded["principal_id"],
            "recorded_by_principal_kind": recorded["principal_kind"],
            "recorded_by_verified_identity_ref":
                recorded["identity_registration_id"],
            "result_status": status,
        }
        _row = dict(_fields)
        _row["result_digest"] = digest_of(
            "CommandAttemptResultEvent", _fields)
        store.insert_row("command_attempt_result_event", _row)

    def _r8_evidence(audit_id, attempt_id, command_id, trio, *,
                     attempt_kind="COMMAND_ATTEMPT",
                     failure_class="EXECUTION_FAILURE",
                     failure_outcome="FAILED", forged_digest=False,
                     rollback_confirmed=True):
        _observed = datetime(2026, 12, 18, tzinfo=timezone.utc)
        _fields = {
            "attempt_id": attempt_id, "attempt_kind": attempt_kind,
            "command_id": command_id, "environment_binding": binding,
            "failed_audit_id": audit_id,
            "failure_class": failure_class,
            "failure_code": "TECHNICAL_FAILURE",
            "failure_detail_ref": "SS7.3:probe-r8",
            "failure_outcome": failure_outcome,
            "observed_at": _observed,
            "principal_id": trio["principal_id"],
            "principal_kind": trio["principal_kind"],
            "principal_verified_identity_ref":
                trio["identity_registration_id"],
            "production_manifest_ref": None, "request_ref": None,
            "rollback_confirmed": rollback_confirmed,
        }
        store.insert_row("failed_attempt_audit_record", {
            "failed_audit_id": audit_id, "attempt_id": attempt_id,
            "command_id": command_id, "attempt_kind": attempt_kind,
            "failure_class": failure_class,
            "failure_code": "TECHNICAL_FAILURE",
            "failure_outcome": failure_outcome,
            "failure_detail_ref": "SS7.3:probe-r8",
            "request_ref": None, "production_manifest_ref": None,
            "rollback_confirmed": rollback_confirmed,
            "principal_id": trio["principal_id"],
            "principal_kind": trio["principal_kind"],
            "principal_verified_identity_ref":
                trio["identity_registration_id"],
            "environment_binding_digest": binding.binding_digest,
            "observed_at": _observed,
            "audit_digest": "0" * 64 if forged_digest else
                digest_of("FailedAttemptAuditRecord", _fields),
        })

    def _r8_foreign_detail(command_id, needle):
        _rows = [r for r in store.fetch_rows(
            "failed_attempt_audit_record",
            {"command_id": command_id,
             "failure_code": "FOREIGN_OBJECT_REFUSAL"})
            if needle in r["failure_detail_ref"]]
        assert _rows, (command_id, needle)

    def _r8_chain(tag, digest):
        return _fade_chain(
            svc, binding=binding, builder=builder, analyst=analyst,
            approver=approver, producer=producer,
            prop_id=f"prop-fade-{tag}",
            command_id=f"cmd-fade-{tag}",
            mainline_id=f"mainline-probe-{tag}", digest=digest,
            parent_as_of=datetime(2026, 12, 17,
                                  tzinfo=timezone.utc))

    # r8a: evidence principal legitimate, audit_digest forged.
    _e, _d, _a = _r8_chain("r8a", "a1" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8a")
    _r8_attempt("att-r8a", "cmd-fade-r8a", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r8a", "att-r8a", "cmd-fade-r8a", auditor,
                 forged_digest=True)
    _r8_result("att-r8a", "arev-r8a", "cmd-fade-r8a", _k, "FAILED",
               "TECHNICAL_FAILURE", auditor,
               failure_audit_ref="faudit-r8a")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8a",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-evidence-digest-forged", results,
        must_contain="failed-evidence-digest-mismatch")
    _r8_foreign_detail("cmd-fade-r8a",
                       "failed-evidence-digest-mismatch")
    results.append(("r8-evidence-digest-forged", "OK",
                    "a FAILED evidence row with a legitimate "
                    "auditor principal but a forged audit_digest "
                    "is refused on the digest leg (round-8 "
                    "item 4)"))

    # r8b: evidence / recorded_by registration in a foreign scope.
    _e, _d, _a = _r8_chain("r8b", "b2" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8b")
    _fb_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-r8b",
        "db_role_name": "role_auditor-r8b",
        "environment_scope": "foreign-scope-r8b",
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": "idir-r8b-foreign",
        "principal_id": auditor["principal_id"],
        "principal_kind": auditor["principal_kind"],
        "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    }
    _fb_row = dict(_fb_fields)
    _fb_row["allowed_formal_history_domains"] = []
    _fb_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", _fb_fields)
    store.insert_row("trusted_identity_registration", _fb_row)
    _fb_trio = {"principal_id": auditor["principal_id"],
                "principal_kind": auditor["principal_kind"],
                "identity_registration_id": "idir-r8b-foreign"}
    _r8_attempt("att-r8b", "cmd-fade-r8b", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r8b", "att-r8b", "cmd-fade-r8b", _fb_trio)
    _r8_result("att-r8b", "arev-r8b", "cmd-fade-r8b", _k, "FAILED",
               "TECHNICAL_FAILURE", _fb_trio,
               failure_audit_ref="faudit-r8b")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8b",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-foreign-scope-registration", results,
        must_contain="does not verify")
    _r8_foreign_detail("cmd-fade-r8b",
                       "identity-registration-scope-mismatch")
    results.append(("r8-foreign-scope-registration", "OK",
                    "a terminal recorded_by whose registration "
                    "row carries a foreign environment scope is "
                    "refused on the scope leg (round-8 item 6)"))

    # r8c: attempt executor of a different kind.
    _e, _d, _a = _r8_chain("r8c", "c3" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8c")
    _r8_attempt("att-r8c", "cmd-fade-r8c", _k, _d["command_digest"],
                auditor)
    _audit_r8c = svc._failed_audit(
        command_id="cmd-fade-r8c", attempt_id="att-r8c",
        attempt_kind="COMMAND_ATTEMPT",
        failure_class="EXECUTION_FAILURE",
        failure_code="CAS_CONFLICT", failure_outcome="BLOCKED",
        failure_detail_ref="SS5.3:probe-r8c", principal=auditor,
        rollback_confirmed=True)
    _r8_result("att-r8c", "arev-r8c", "cmd-fade-r8c", _k, "BLOCKED",
               "DETERMINISTIC_REJECTION", auditor,
               failure_audit_ref=_audit_r8c["failed_audit_id"],
               executor_trio=auditor)
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8c",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-executor-different-kind", results,
        must_contain="does not verify")
    _r8_foreign_detail("cmd-fade-r8c",
                       "identity-registration-role-mismatch")
    results.append(("r8-executor-different-kind", "OK",
                    "an attempt whose executor slot is filled by "
                    "the failure auditor is refused on the "
                    "role-pinned executor leg (round-8 item 6)"))

    # r8d: result event points at a foreign command, digest
    # recomputed over its own fields.
    _e, _d, _a = _r8_chain("r8d", "d4" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8d")
    _r8_attempt("att-r8d", "cmd-fade-r8d", _k, _d["command_digest"],
                executor)
    _audit_r8d = svc._failed_audit(
        command_id="cmd-fade-r8d", attempt_id="att-r8d",
        attempt_kind="COMMAND_ATTEMPT",
        failure_class="EXECUTION_FAILURE",
        failure_code="CAS_CONFLICT", failure_outcome="BLOCKED",
        failure_detail_ref="SS5.3:probe-r8d", principal=auditor,
        rollback_confirmed=True)
    _r8_result("att-r8d", "arev-r8d", "cmd-foreign-r8d", _k,
               "BLOCKED", "DETERMINISTIC_REJECTION", auditor,
               failure_audit_ref=_audit_r8d["failed_audit_id"])
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8d",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-result-foreign-pointer", results,
        must_contain="does not verify")
    _r8_foreign_detail("cmd-fade-r8d",
                       "result-event-attempt-binding-mismatch")
    results.append(("r8-result-foreign-pointer", "OK",
                    "a result event naming a foreign command_id "
                    "with a self-consistently recomputed digest "
                    "is refused on the attempt-binding leg "
                    "(round-8 item 6)"))

    # r8e: SUCCEEDED recorded_by of a different kind.
    _e, _d, _a = _r8_chain("r8e", "e5" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8e")
    _r8_attempt("att-r8e", "cmd-fade-r8e", _k, _d["command_digest"],
                executor)
    _r8_result("att-r8e", "arev-r8e", "cmd-fade-r8e", _k,
               "SUCCEEDED", "NORMAL_COMPLETION", auditor,
               receipt_ref="rcpt-r8e-unreached")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8e",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-recorded-by-different-kind", results,
        must_contain="does not verify")
    _r8_foreign_detail("cmd-fade-r8e", "result-event-recorded-by")
    results.append(("r8-recorded-by-different-kind", "OK",
                    "a SUCCEEDED terminal recorded by the "
                    "failure auditor is refused on the recorded_by "
                    "role leg (round-8 item 6)"))

    # r8f: pairing violation (BLOCKED with a FAILED termination).
    _e, _d, _a = _r8_chain("r8f", "f6" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8f")
    _r8_attempt("att-r8f", "cmd-fade-r8f", _k, _d["command_digest"],
                executor)
    _audit_r8f = svc._failed_audit(
        command_id="cmd-fade-r8f", attempt_id="att-r8f",
        attempt_kind="COMMAND_ATTEMPT",
        failure_class="EXECUTION_FAILURE",
        failure_code="CAS_CONFLICT", failure_outcome="BLOCKED",
        failure_detail_ref="SS5.3:probe-r8f", principal=auditor,
        rollback_confirmed=True)
    _r8_result("att-r8f", "arev-r8f", "cmd-fade-r8f", _k, "BLOCKED",
               "TECHNICAL_FAILURE", auditor,
               failure_audit_ref=_audit_r8f["failed_audit_id"])
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8f",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-pairing-violation", results,
        must_contain="does not verify")
    _r8_foreign_detail("cmd-fade-r8f",
                       "result-event-pairing-mismatch")
    results.append(("r8-pairing-violation", "OK",
                    "a BLOCKED terminal carrying "
                    "TECHNICAL_FAILURE is refused on the SS3.4 "
                    "pairing leg (round-8 item 6)"))

    # r8g: recorded_by is a DIFFERENT legitimate executor (item
    # 5 full-trio binding).  The identity-ref-only variant (same
    # principal and kind, different registration ref) is not
    # deterministically plantable: a registration row is unique
    # per (principal, kind, scope), so a second row for the same
    # principal breaks the entry _verify fetch_one before the
    # terminal leg can run -- that sub-case is code-verified and
    # disclosed in the delivery receipt.
    _e, _d, _a = _r8_chain("r8g", "a7" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8g")
    _executor2 = executor2  # registered earlier in run_probe;
    # a fresh ident() call would return the redacted replay row
    _r8_attempt("att-r8g", "cmd-fade-r8g", _k, _d["command_digest"],
                executor)
    _r8_result("att-r8g", "arev-r8g", "cmd-fade-r8g", _k,
               "SUCCEEDED", "NORMAL_COMPLETION", _executor2,
               receipt_ref="rcpt-r8g-unreached")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8g",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-recorded-by-other-executor", results,
        must_contain="does not verify")
    _r8_foreign_detail(
        "cmd-fade-r8g", "result-event-recorded-by-not-own-executor")
    results.append(("r8-recorded-by-other-executor", "OK",
                    "a SUCCEEDED terminal recorded by a different "
                    "(fully legitimate) executor is refused on "
                    "the recorded_by binding (round-8 item 5)"))

    # r8h: key-axis attempt plant naming a foreign command.
    _e, _d, _a = _r8_chain("r8h", "b8" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8h")
    _r8_attempt("att-r8h", "cmd-foreign-r8h", _k,
                _d["command_digest"], executor)
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8h",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-key-axis-foreign-attempt", results,
        must_contain="different command")
    _r8_foreign_detail("cmd-fade-r8h",
                       "step2-foreign-object:command_attempt")
    results.append(("r8-key-axis-foreign-attempt", "OK",
                    "an attempt planted under this execution key "
                    "naming a foreign command is refused at "
                    "step 2 (round-8 item 2 plant form)"))

    # r8i: command-axis attempt plant with a foreign key.
    _e, _d, _a = _r8_chain("r8i", "c9" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8i")
    _r8_attempt("att-r8i", "cmd-fade-r8i", "key-foreign-r8i",
                _d["command_digest"], executor)
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8i",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-command-axis-foreign-key-attempt", results,
        must_contain="different execution key")
    _r8_foreign_detail("cmd-fade-r8i",
                       "step2-attempt-key-mismatch")
    results.append(("r8-command-axis-foreign-key-attempt", "OK",
                    "an attempt planted under this command_id "
                    "carrying a foreign execution key is refused "
                    "at step 2 (round-8 item 2 plant form)"))

    # r8j: evidence attempt_kind plant.
    _e, _d, _a = _r8_chain("r8j", "d0" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8j")
    _r8_attempt("att-r8j", "cmd-fade-r8j", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r8j", "att-r8j", "cmd-fade-r8j", auditor,
                 attempt_kind="PRODUCTION_ATTEMPT")
    _r8_result("att-r8j", "arev-r8j", "cmd-fade-r8j", _k, "FAILED",
               "TECHNICAL_FAILURE", auditor,
               failure_audit_ref="faudit-r8j")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8j",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-evidence-attempt-kind", results,
        must_contain="failed-evidence-attempt-kind-mismatch")
    _r8_foreign_detail("cmd-fade-r8j",
                       "failed-evidence-attempt-kind-mismatch")
    results.append(("r8-evidence-attempt-kind", "OK",
                    "a FAILED evidence row written for a "
                    "production attempt subject is refused on the "
                    "attempt_kind leg (round-8 item 4)"))

    # r8k: evidence failure_outcome plant.
    _e, _d, _a = _r8_chain("r8k", "e1" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8k")
    _r8_attempt("att-r8k", "cmd-fade-r8k", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r8k", "att-r8k", "cmd-fade-r8k", auditor,
                 failure_outcome="BLOCKED")
    _r8_result("att-r8k", "arev-r8k", "cmd-fade-r8k", _k, "FAILED",
               "TECHNICAL_FAILURE", auditor,
               failure_audit_ref="faudit-r8k")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8k",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-evidence-failure-outcome", results,
        must_contain="failed-evidence-failure-outcome-mismatch")
    _r8_foreign_detail("cmd-fade-r8k",
                       "failed-evidence-failure-outcome-mismatch")
    results.append(("r8-evidence-failure-outcome", "OK",
                    "a FAILED attempt whose evidence was "
                    "finalised under the BLOCKED outcome is "
                    "refused on the failure_outcome leg "
                    "(round-8 item 4)"))

    # r8l: SUCCEEDED with a REAL receipt but no ledger row still
    # hits the consistency scan (the ghost-receipt case is refused
    # earlier, at terminal verification -- see cmd-fade-5).
    _e, _d, _a = _r8_chain("r8l", "f2" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r8l")
    store.insert_row("applied_command_receipt", {
        "receipt_id": "rcpt-r8l", "command_id": "cmd-fade-r8l",
        "command_group_id": None,
        "approval_ref": _a["approval_id"],
        "command_digest": _d["command_digest"],
        "execution_idempotency_key": _k,
        "publication_set_ref": "pubset-r8l",
        "environment_binding_digest": binding.binding_digest,
        "cmd_applied_at": datetime(2026, 12, 16,
                                   tzinfo=timezone.utc),
        "row_payload": {}, "receipt_digest": "5" * 64,
    })
    _r8_attempt("att-r8l", "cmd-fade-r8l", _k, _d["command_digest"],
                executor)
    _r8_result("att-r8l", "arev-r8l", "cmd-fade-r8l", _k,
               "SUCCEEDED", "NORMAL_COMPLETION", executor,
               receipt_ref="rcpt-r8l")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r8l",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r8-succeeded-real-receipt-no-ledger", results,
        must_contain="SUCCEEDED but no CommandLedger")
    results.append(("r8-succeeded-real-receipt-no-ledger", "OK",
                    "a SUCCEEDED terminal bound to a real receipt "
                    "row but with no CommandLedger row is refused "
                    "by the consistency scan (round-8 item 5 "
                    "companion case)"))

    # -- round-9 item 2: BLOCKED binding-leg kind/outcome/digest --
    # The audit rows below are fully bound to their BLOCKED
    # terminals (attempt / command / environment / principal trio
    # all match); each is defective in exactly one of the three
    # fields the round-9 binding leg pins.
    # r9a: bound audit row written for a non-attempt subject.
    _e, _d, _a = _r8_chain("r9a", "a2" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r9a")
    _r8_attempt("att-r9a", "cmd-fade-r9a", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r9a", "att-r9a", "cmd-fade-r9a", auditor,
                 attempt_kind="NONE", failure_outcome="BLOCKED")
    _r8_result("att-r9a", "arev-r9a", "cmd-fade-r9a", _k, "BLOCKED",
               "DETERMINISTIC_REJECTION", auditor,
               failure_audit_ref="faudit-r9a")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r9a",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r9-blocked-audit-kind", results,
        must_contain="result-event-failure-audit-kind-mismatch")
    _r8_foreign_detail("cmd-fade-r9a",
                       "result-event-failure-audit-kind-mismatch")
    results.append(("r9-blocked-audit-kind", "OK",
                    "a BLOCKED terminal bound to a fully bound "
                    "audit row written for a non-attempt subject "
                    "(attempt_kind NONE) is refused on the kind "
                    "leg (round-9 item 2)"))

    # r9b: bound audit row finalised under the FAILED outcome.
    _e, _d, _a = _r8_chain("r9b", "b3" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r9b")
    _r8_attempt("att-r9b", "cmd-fade-r9b", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r9b", "att-r9b", "cmd-fade-r9b", auditor,
                 failure_outcome="FAILED")
    _r8_result("att-r9b", "arev-r9b", "cmd-fade-r9b", _k, "BLOCKED",
               "DETERMINISTIC_REJECTION", auditor,
               failure_audit_ref="faudit-r9b")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r9b",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r9-blocked-audit-outcome", results,
        must_contain="result-event-failure-audit-outcome-mismatch")
    _r8_foreign_detail("cmd-fade-r9b",
                       "result-event-failure-audit-outcome-mismatch")
    results.append(("r9-blocked-audit-outcome", "OK",
                    "a BLOCKED terminal bound to a fully bound "
                    "audit row finalised under the FAILED outcome "
                    "is refused on the outcome "
                    "leg (round-9 item 2)"))

    # r9c: bound audit row with a forged audit_digest.
    _e, _d, _a = _r8_chain("r9c", "c4" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r9c")
    _r8_attempt("att-r9c", "cmd-fade-r9c", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r9c", "att-r9c", "cmd-fade-r9c", auditor,
                 failure_outcome="BLOCKED", forged_digest=True)
    _r8_result("att-r9c", "arev-r9c", "cmd-fade-r9c", _k, "BLOCKED",
               "DETERMINISTIC_REJECTION", auditor,
               failure_audit_ref="faudit-r9c")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r9c",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r9-blocked-audit-digest", results,
        must_contain="result-event-failure-audit-digest-mismatch")
    _r8_foreign_detail("cmd-fade-r9c",
                       "result-event-failure-audit-digest-mismatch")
    results.append(("r9-blocked-audit-digest", "OK",
                    "a BLOCKED terminal bound to a fully bound "
                    "audit row with a forged audit_digest is "
                    "refused on the digest leg (round-9 item 2)"))

    # -- round-10 item 1: BLOCKED binding-leg class/rollback pins --
    # The audit rows below are fully bound to their BLOCKED
    # terminals and digest-self-consistent; each is defective in
    # exactly one of the two fields the round-10 binding leg pins.
    # r10a: bound audit row is an admission-rejection audit -- the
    # FOREIGN_OBJECT_REFUSAL shape this service itself writes
    # (COMMAND_ATTEMPT + ADMISSION_REJECTION + BLOCKED + full
    # binding + self-consistent digest).
    _e, _d, _a = _r8_chain("r10a", "d5" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r10a")
    _r8_attempt("att-r10a", "cmd-fade-r10a", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r10a", "att-r10a", "cmd-fade-r10a", auditor,
                 failure_class="ADMISSION_REJECTION",
                 failure_outcome="BLOCKED")
    _r8_result("att-r10a", "arev-r10a", "cmd-fade-r10a", _k, "BLOCKED",
               "DETERMINISTIC_REJECTION", auditor,
               failure_audit_ref="faudit-r10a")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r10a",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r10-blocked-audit-class", results,
        must_contain="result-event-failure-audit-class-mismatch")
    # Occupancy assertion (this step's form of the foreign-
    # object audit assertion): the refusal's own audit write
    # cannot land -- the planted refusal-shaped row occupies the
    # (attempt_id, ADMISSION_REJECTION) unique slot -- so assert
    # the slot holds exactly the planted row and nothing else;
    # the refusal itself is proven by the contract error above.
    _r10a_occupying = store.fetch_rows(
        "failed_attempt_audit_record",
        {"attempt_id": "att-r10a",
         "failure_class": "ADMISSION_REJECTION"})
    assert [r["failed_audit_id"] for r in _r10a_occupying] == \
        ["faudit-r10a"], _r10a_occupying
    results.append(("r10-blocked-audit-class", "OK",
                    "a BLOCKED terminal bound to a fully bound, "
                    "digest-self-consistent admission-rejection "
                    "audit row (failure_class ADMISSION_REJECTION) "
                    "is refused on the class leg; the refusal "
                    "audit's own write is slot-occupied by the "
                    "planted row, asserted by occupancy "
                    "(round-10 item 1)"))

    # r10b: bound audit row leaves its rollback unconfirmed.
    _e, _d, _a = _r8_chain("r10b", "e6" * 32)
    _k = execution_idempotency_key(_a["approval_id"], "cmd-fade-r10b")
    _r8_attempt("att-r10b", "cmd-fade-r10b", _k, _d["command_digest"],
                executor)
    _r8_evidence("faudit-r10b", "att-r10b", "cmd-fade-r10b", auditor,
                 failure_outcome="BLOCKED", rollback_confirmed=False)
    _r8_result("att-r10b", "arev-r10b", "cmd-fade-r10b", _k, "BLOCKED",
               "DETERMINISTIC_REJECTION", auditor,
               failure_audit_ref="faudit-r10b")
    _expect_error(
        lambda: svc.execute(command_id="cmd-fade-r10b",
                            executor=executor, auditor=auditor,
                            builder=builder),
        "r10-blocked-audit-rollback", results,
        must_contain="result-event-failure-audit-rollback-mismatch")
    _r8_foreign_detail("cmd-fade-r10b",
                       "result-event-failure-audit-rollback-mismatch")
    results.append(("r10-blocked-audit-rollback", "OK",
                    "a BLOCKED terminal bound to a fully bound, "
                    "digest-self-consistent audit row with "
                    "rollback_confirmed False is refused on the "
                    "rollback leg (round-10 item 1)"))

    # -- round-7 supplement item 2: MANUAL scan malformed stored key ---------
    # The fresh-schema CHECK makes a non-dict exact_proposal_key
    # unplantable in THIS schema, so the negative runs against a
    # legacy-shaped scratch schema whose exact-key CHECK the step
    # drops itself (the old-schema store stand-in).  The scratch
    # schema is left in place as evidence.
    # Round-11 Major 2 companion: the scratch name DERIVES from
    # this run's own schema (it was a fixed r-series literal
    # through round 10), so a fresh-schema run -- the integration
    # test's HEAD-bound run above all -- never collides with an
    # earlier run's preserved scratch, and the non-existence
    # assertion below keeps its no-evidence-destruction meaning
    # per run.
    legacy_schema = f"{SCHEMA}_legacykey"
    legacy_store = CmdLedgerStore(schema=legacy_schema)
    assert not legacy_store.schema_exists()
    legacy_store.create_schema_and_tables()
    with legacy_store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'ALTER TABLE "{legacy_schema}".'
                '"proposal_registration" DROP CONSTRAINT '
                "proposal_registration_exact_key_shape")
    legacy_binding = legacy_store.derive_environment_binding(
        "ISOLATED", f"{RUN_SCOPE}-legacykey")
    legacy_svc = CmdChainService(legacy_store, legacy_binding)
    legacy_scope = legacy_binding.binding_digest
    _lseed_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-registrar-legacy",
        "db_role_name": "role_registrar-legacy",
        "environment_scope": legacy_scope,
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": "idir-seed-registrar-legacy",
        "principal_id": "registrar-legacy",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    }
    _lseed_row = dict(_lseed_fields)
    _lseed_row["allowed_formal_history_domains"] = []
    _lseed_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", _lseed_fields)
    legacy_store.insert_row("trusted_identity_registration",
                            _lseed_row)
    legacy_registrar = {
        "principal_id": "registrar-legacy",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "identity_registration_id": "idir-seed-registrar-legacy"}
    legacy_manual = legacy_svc.register_identity(
        principal_id="manual-legacy", principal_kind="MANUAL_PROPOSER",
        environment_scope=legacy_scope,
        db_role_name="role_manual-legacy",
        credential_binding_ref="cred-manual-legacy",
        identity_provider_ref="isolated-probe-idp",
        registrar=legacy_registrar)
    legacy_mp = legacy_svc.register_manual_proposal(
        command_kind="ANNOTATE_MAINLINE", proposer=legacy_manual,
        physical_subject_ref="subject-legacy-1", payload={},
        payload_digest="f" * 64, evidence_refs=("ev-legacy",))
    legacy_store.insert_row("proposal_registration", {
        "registration_id": "reg-legacy-malformed",
        "environment_binding_digest": legacy_scope,
        # The store JSON-encodes only dict / list values; the
        # planted JSON string scalar is passed pre-encoded so the
        # jsonb column stores a string, not an object.
        "exact_proposal_key": '"not-a-dict"',
        "proposal_id": "prop-legacy-other",
        "proposal_kind": "ANNOTATE_MAINLINE",
        "proposal_source_kind": "MANUAL",
        "proposal_version": 1,
        "proposal_digest": "e" * 64,
        "pinned_version_ref": None,
        "producer_module": None,
        "producer_principal_id": legacy_manual["principal_id"],
        "producer_principal_kind": "MANUAL_PROPOSER",
        "producer_verified_identity_ref":
            legacy_manual["identity_registration_id"],
        "original_trade_date": None,
        "target_identity_key": "subject-legacy-1",
        "resolved_command_kind": "ANNOTATE_MAINLINE",
        "source_blocked_reason": None,
        "registered_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "registration_digest": "0" * 64})
    _expect_error(
        lambda: legacy_svc.register_proposal(
            exact_key=ExactProposalKey(
                "MANUAL_PROPOSER", "prop-legacy-manual",
                legacy_mp["manual_proposal_id"]),
            proposal_kind="ANNOTATE_MAINLINE",
            proposal_source_kind="MANUAL", proposal_version=1,
            proposal_digest="f" * 64,
            producer_module="MANUAL_PROPOSER", producer=legacy_manual,
            target_identity_key="subject-legacy-1"),
        "manual-scan-malformed-stored-key", results,
        must_contain="malformed")
    _lm_audits = [r for r in legacy_store.fetch_rows(
        "failed_attempt_audit_record",
        {"failure_code": "PROPOSAL_SOURCE_REJECTED"})
        if "stored-key-malformed" in r["failure_detail_ref"]]
    assert len(_lm_audits) == 1, _lm_audits
    results.append(("manual-scan-malformed-key-audited", "OK",
                    "a MANUAL registration whose stored "
                    "exact_proposal_key is a non-dict (legacy "
                    "schema) is refused by the consumption scan "
                    "as _MalformedStoredKeyError WITH the "
                    "ADMISSION_REJECTION audit, not a bare "
                    "AttributeError"))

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
            "legacy_schema": legacy_schema,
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
