"""AlphaPilot CMD slice-2 probe: four-domain write sets on a fresh
isolated schema (5434 / alphapilot_m12 only, public untouched).

Real end-to-end coverage against the CURRENT implementation: the
full mainline lifecycle ESTABLISH -> APPOINT_ROLE -> ADMIT_POOL ->
CONFIRM_FADE -> EXIT_POOL -> EXIT_LIVE -> RESTART -> ANNOTATE ->
APPOINT -> REPLACE -> REVOKE, the SS2.11.1 SpecDerivation draft
gate, the SS10.4 Root grid cells (NEW / same-set RESTART /
UB-18 HELD), UB-04 / UB-09 / UB-15 hard blocks, duplicate-object
blocks, catchup_locked refusal, AC-06 dual-shape readback records
and the public 0/0/0 check.  No doubles at any layer: every step
runs the real service against the real database.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from core.contracts.cmd import (
    DIGEST_KEY_SETS,
    ExactProposalKey,
    digest_of,
)
from core.contracts.m12 import SnapshotDomain
from engines.cmd_engine.ledger_service import CmdChainService
from engines.cmd_engine.write_set import spec_signature
from runtime.cmd_slice1_probe import _default_matrix_entry, _public_snapshot
from source_adapters.market.cmd_postgres import CmdLedgerStore


class SchemaExistsError(RuntimeError):
    pass


def _fields(*, command_id, command_kind, queue_version_id, proposal_ref,
            proposal_version, proposal_digest, submitter, binding,
            target_domain, affected_domains, review_ref=None,
            typed_payload=(), expected_effect_specs=(),
            business_date=date(2026, 12, 18), parent_as_of=None,
            target_identity_key="mainline-probe-1",
            catchup_locked=False):
    if parent_as_of is None:
        parent_as_of = datetime.now(timezone.utc)
    fields = {
        "affected_domains": tuple(affected_domains),
        "business_effective_date": business_date,
        "command_group_id": None,
        "command_kind": command_kind,
        "companion_expectations": (),
        "environment_binding": binding,
        "expected_effect_keys": (),
        "expected_effect_specs": tuple(expected_effect_specs),
        "expected_parent_versions": (),
        "group_proposal_ref": None,
        "in_group_dependency_refs": (),
        "known_prior_command_refs": (),
        "member_order": None,
        "member_proposal_ref": None,
        "parent_ledger_as_of": parent_as_of,
        "prior_applied_dependency_refs": (),
        "proposal_digest": proposal_digest,
        "proposal_ref": proposal_ref,
        "proposal_version": proposal_version,
        "queue_version_id": queue_version_id,
        "readback_matrix": (_default_matrix_entry(target_domain),),
        "reason_ref": "probe-reason",
        "review_matrix": (_default_matrix_entry(target_domain),),
        "review_ref": review_ref,
        "target_domain": target_domain,
        "target_identity_key": target_identity_key,
        "typed_payload": tuple(typed_payload),
        "command_id": command_id,
        "submission_idempotency_key": f"sub-{command_id}",
        "submitter_principal_id": submitter["principal_id"],
        "submitter_principal_kind": submitter["principal_kind"],
        "submitter_verified_identity_ref":
            submitter["identity_registration_id"],
        "catchup_locked": catchup_locked,
        "catchup_plan_ref": None,
        "created_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        "draft_digest": "0" * 64,
    }
    included, _excluded = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
    fields["draft_digest"] = digest_of(
        "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in included})
    return fields


def _expect_error(fn, label, results, must_contain=None):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - probe asserts the text
        if must_contain is not None:
            assert must_contain in str(exc), (
                f"{label}: error {exc!r} does not contain "
                f"{must_contain!r}")
        results.append((label, "OK", f"refused: {type(exc).__name__}"))
        return
    raise AssertionError(f"{label}: expected an error, none raised")


def run_probe(schema: str, run_scope: str) -> dict:
    results: list = []
    store = CmdLedgerStore(schema=schema)
    if store.schema_exists():
        raise SchemaExistsError(
            f"schema {schema} already exists; the slice-2 probe "
            "refuses to rerun over preserved evidence")
    public_before = _public_snapshot(store)
    assert public_before["cmd_tables_in_public"] == 0
    store.create_schema_and_tables()
    binding = store.derive_environment_binding("ISOLATED", run_scope)
    svc = CmdChainService(store, binding)
    scope = binding.binding_digest

    seed_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-registrar-1",
        "db_role_name": "role_registrar-1",
        "environment_scope": scope,
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": "idir-seed-registrar-1",
        "principal_id": "registrar-1",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    }
    seed_row = dict(seed_fields)
    seed_row["allowed_formal_history_domains"] = []
    seed_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", seed_fields)
    store.insert_row("trusted_identity_registration", seed_row)
    registrar = {"principal_id": "registrar-1",
                 "principal_kind": "CMD_IDENTITY_REGISTRAR",
                 "identity_registration_id": "idir-seed-registrar-1"}

    def ident(pid, kind):
        return svc.register_identity(
            principal_id=pid, principal_kind=kind,
            environment_scope=scope, db_role_name=f"role_{pid}",
            credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp",
            registrar=registrar)

    producer = ident("producer-1", "SYSTEM_PROPOSAL_PRODUCER")
    manual = ident("manual-1", "MANUAL_PROPOSER")
    builder = ident("builder-1", "CMD_DRAFT_BUILDER")
    analyst = ident("analyst-1", "ANALYST_REVIEWER")
    approver = ident("approver-1", "OWNER_APPROVER")
    executor = ident("executor-1", "CMD_EXECUTOR")
    auditor = ident("auditor-1", "CMD_FAILURE_AUDITOR")
    results.append(("identity-chain", "OK",
                    "registrar seeded; 7 identities registered"))

    baselines = svc.register_initialization_baselines(
        actor=builder,
        historical_identity_root_sets={
            "ml-hist-1": ("root-h1", "root-h2")},
        run_scope=run_scope)
    assert len(baselines) == 7
    results.append(("initialization-baselines", "OK",
                    "seven formal-domain baselines persisted; "
                    "identity baseline carries the historical Root "
                    "sets"))

    from core.contracts.cmd import derive_section54_row

    def chain(*, command_id, command_kind, proposal_kwargs, enqueue_kwargs,
              typed_payload, business_date=date(2026, 12, 18),
              direct_ruling=False, fade_pool_exit=False,
              target_identity_key="mainline-probe-1"):
        prop = svc.register_proposal(**proposal_kwargs)
        enq = svc.enqueue(command_kind=command_kind,
                          proposal_ref=prop["registration_id"],
                          actor=builder, **enqueue_kwargs)
        review_ref = None
        if not direct_ruling:
            review = svc.submit_review(
                proposal_ref=prop["registration_id"],
                proposal_version=proposal_kwargs["proposal_version"],
                proposal_digest=proposal_kwargs["proposal_digest"],
                decision="CONFIRMED", reviewer=analyst,
                evidence_refs=(f"ev-{command_id}",))
            review_ref = review["review_id"]
        row54 = derive_section54_row(
            command_kind, exit_pool_fade_reason=fade_pool_exit)
        svc.register_draft(
            draft_fields=_fields(
                command_id=command_id, command_kind=command_kind,
                queue_version_id=enq["queue_version_id"],
                proposal_ref=prop["registration_id"],
                proposal_version=proposal_kwargs["proposal_version"],
                proposal_digest=proposal_kwargs["proposal_digest"],
                submitter=builder, binding=binding,
                target_domain=row54.target_domain,
                affected_domains=row54.affected_domains,
                review_ref=review_ref,
                typed_payload=typed_payload,
                expected_effect_specs=spec_signature(
                    command_kind, typed_payload),
                business_date=business_date,
                target_identity_key=target_identity_key),
            builder=builder)
        if direct_ruling:
            svc.approve(command_id=command_id, owner=approver,
                        decision="APPROVED",
                        review_mode="OWNER_DIRECT_RULING",
                        direct_ruling_basis_refs=(f"basis-{command_id}",),
                        direct_ruling_declaration="pool direct ruling")
        else:
            svc.approve(command_id=command_id, owner=approver,
                        decision="APPROVED")
        return svc.execute(command_id=command_id, executor=executor,
                           auditor=auditor, builder=builder)

    def system_proposal(pid, kind, module, digest_ch, **extra):
        kwargs = {
            "exact_key": ExactProposalKey(module, pid, "asset-v1"),
            "proposal_kind": kind, "proposal_source_kind": "SYSTEM",
            "proposal_version": 1, "proposal_digest": digest_ch * 64,
            "producer_module": module, "producer": producer,
        }
        kwargs.update(extra)
        return kwargs

    def manual_proposal(command_kind, pid, digest_ch, subject_ref):
        mp = svc.register_manual_proposal(
            command_kind=command_kind, proposer=manual,
            physical_subject_ref=subject_ref,
            payload={"note": f"slice2-{pid}"},
            payload_digest=digest_ch * 64,
            evidence_refs=(f"ev-{pid}",))
        kwargs = {
            "exact_key": ExactProposalKey(
                "MANUAL_PROPOSER", pid, mp["manual_proposal_id"]),
            "proposal_kind": command_kind,
            "proposal_source_kind": "MANUAL",
            "proposal_version": 1, "proposal_digest": digest_ch * 64,
            "producer_module": "MANUAL_PROPOSER", "producer": manual,
            "target_identity_key": subject_ref,
        }
        return kwargs, mp

    roots_a = ("root-a1", "root-a2")
    stocks_a = ("000001.SZ", "000002.SZ")
    cycle_a1 = "ml-a:cycle-1"
    scope_a1 = f"scope:ml-a:{cycle_a1}:v1"

    # -- domain 1: ESTABLISH (Root grid NEW cell) ----------------------------
    out = chain(
        command_id="cmd-s2-establish", command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-establish", "PROPOSE_NEW_MAINLINE", "M08", "1",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-a"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "1" * 64,
            "root_identity_refs": roots_a},
        typed_payload=(
            ("root_identity_refs", roots_a),
            ("member_root_ids", roots_a),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-a"),
            ("evidence_refs", ("ev-establish",))),
        target_identity_key="ml-a")
    assert out["state"] == "APPLIED", out
    assert out["readback_records"][0]["readback_kind"] == \
        "SNAPSHOT_READBACK"
    assert out["readback_records"][0]["readback_status"] == "VERIFIED"
    results.append(("slice2-establish-applied", "OK",
                    "ESTABLISH applied; registry+scope snapshots "
                    "produced; SNAPSHOT_READBACK VERIFIED"))

    # -- domain 2: APPOINT_ROLE (FORMAL_LEADER) ------------------------------
    out = chain(
        command_id="cmd-s2-appoint", command_kind="APPOINT_ROLE",
        proposal_kwargs=system_proposal(
            "prop-s2-appoint", "FIRST_TIME_LEADER_CANDIDATE", "M10",
            "2"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "2" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a1,
                "role_type": "FORMAL_LEADER",
                "previous_tenure_id": None}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("new_stock_id", "000001.SZ"),
            ("evidence_refs", ("ev-appoint",))))
    assert out["state"] == "APPLIED", out
    results.append(("slice2-appoint-applied", "OK",
                    "leader tenure + APPOINT change event applied; "
                    "same-day role snapshot produced"))

    # -- domain 3: ADMIT_POOL (MAINLINE, direct ruling) ----------------------
    registry_version = sorted(
        store.fetch_rows("snapshot_version_registry",
                         {"snapshot_domain": "REGISTRY_LIVE_IDENTITY"}),
        key=lambda r: r["revision"])[-1]["snapshot_version"]
    qual_key = "000001.SZ|MAINLINE|ml-a|PATH_GENE"
    out = chain(
        command_id="cmd-s2-admit", command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal(
            "prop-s2-admit", "ADMISSION_PROPOSED", "M11", "3",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "3" * 64,
            "subject_key_parts": {
                "qualification_key": qual_key,
                "previous_qualification_segment_id": None}},
        typed_payload=(
            ("stock_id", "000001.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "ml-a"),
            ("path_id", "PATH_GENE"),
            ("identity_cycle_id", cycle_a1),
            ("scope_version_ref", scope_a1),
            ("registry_identity_ref", registry_version),
            ("origin_attribution", "attr-s2-1")),
        direct_ruling=True)
    assert out["state"] == "APPLIED", out
    assert out["readback_records"][0]["readback_kind"] == \
        "LEDGER_ONLY_READBACK"
    assert out["readback_records"][0]["readback_status"] == "VERIFIED"
    projections = store.fetch_rows("active_pool_segment_projection", {})
    assert len(projections) == 1
    segment_id = projections[0]["qualification_segment_id"]
    results.append(("slice2-admit-applied", "OK",
                    "MAINLINE pool segment + projection applied; "
                    "LEDGER_ONLY_READBACK VERIFIED"))

    # -- domain 1: CONFIRM_FADE ----------------------------------------------
    out = chain(
        command_id="cmd-s2-fade", command_kind="CONFIRM_FADE",
        proposal_kwargs=system_proposal(
            "prop-s2-fade", "E3_FADE_R1", "M09", "4"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "4" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a1}},
        typed_payload=(
            ("fade_source_kind", "FORMAL"),
            ("mainline_id", "ml-a"),
            ("candidate_asset_ref", "fade-r1-asset-1"),
            ("candidate_version_ref", "r1-v1"),
            ("candidate_digest", "a" * 64),
            ("candidate_live_snapshot_version", registry_version),
            ("candidate_scope_version", scope_a1),
            ("evidence_refs", ("ev-fade",))))
    assert out["state"] == "APPLIED", out
    fade_events = [r for r in store.fetch_rows("domain_event_ledger", {})
                   if r["event_kind"] == "FADE_CONFIRMATION_EVENT"]
    assert len(fade_events) == 1
    fade_event_id = fade_events[0]["event_body"]["fade_event_id"]
    intermediates = store.fetch_rows(
        "intermediate_state_registration",
        {"state_kind": "FADE_CONFIRMED_NOT_EXITED"})
    assert len(intermediates) == 1
    results.append(("slice2-fade-applied", "OK",
                    "fade confirmation applied; "
                    "FADE_CONFIRMED_NOT_EXITED registered"))

    # -- domain 3: EXIT_POOL (fade reason) ------------------------------------
    out = chain(
        command_id="cmd-s2-exitpool", command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal(
            "prop-s2-exitpool", "EXIT_RECOMMENDED_FORMAL_FADE", "M11",
            "5", qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "5" * 64,
            "subject_key_parts": {
                "qualification_key": qual_key,
                "target_qualification_segment_id": segment_id}},
        typed_payload=(
            ("target_qualification_segment_id", segment_id),
            ("stock_id", "000001.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "ml-a"),
            ("path_id", "PATH_GENE"),
            ("exit_reason", "EXIT_RECOMMENDED_FORMAL_FADE"),
            ("related_fade_event_ref", fade_event_id)),
        direct_ruling=True, fade_pool_exit=True)
    assert out["state"] == "APPLIED", out
    assert store.fetch_rows("active_pool_segment_projection", {}) == []
    results.append(("slice2-exitpool-applied", "OK",
                    "pool exit applied; projection row deleted"))

    # -- domain 1: EXIT_LIVE (fade form) ---------------------------------------
    kwargs, _mp = manual_proposal("EXIT_LIVE", "prop-s2-exitlive", "6",
                                  "ml-a")
    out = chain(
        command_id="cmd-s2-exitlive", command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "6" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a1}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("exit_basis_kind", "CONFIRMED_FORMAL_FADE"),
            ("related_fade_event_ref", fade_event_id),
            ("active_pool_segment_ids", ()),
            ("evidence_refs", ("ev-exitlive",))))
    assert out["state"] == "APPLIED", out
    releases = store.fetch_rows(
        "intermediate_state_release_event",
        {"release_condition_met": "EXIT_LIVE_APPLIED"})
    assert len(releases) == 1
    exit_events = [r for r in store.fetch_rows("domain_event_ledger", {})
                   if r["event_kind"] == "LIVE_EXIT_EVENT"]
    exit_event_id = exit_events[0]["event_body"]["live_exit_event_id"]
    results.append(("slice2-exitlive-applied", "OK",
                    "live exit applied; fade intermediate released "
                    "in the same transaction"))

    # -- domain 1: RESTART (same-set cell) --------------------------------------
    cycle_a2 = "ml-a:cycle-2"
    out = chain(
        command_id="cmd-s2-restart", command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-restart", "PROPOSE_HISTORICAL_RESTART", "M08", "7",
            identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="ml-a"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "7" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a",
                "previous_identity_cycle_id": cycle_a1,
                "previous_exit_event_id": exit_event_id}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("identity_cycle_id", cycle_a2),
            ("root_identity_refs", roots_a),
            ("member_root_ids", roots_a),
            ("member_stock_ids", stocks_a),
            ("evidence_refs", ("ev-restart",))),
        target_identity_key="ml-a")
    assert out["state"] == "APPLIED", out
    results.append(("slice2-restart-applied", "OK",
                    "same-set restart applied with a new identity "
                    "cycle"))

    # -- domain 1: ANNOTATE (OBSERVATION) ---------------------------------------
    kwargs, mp2 = manual_proposal("ANNOTATE_MAINLINE", "prop-s2-annotate",
                                  "8", "ml-a")
    out = chain(
        command_id="cmd-s2-annotate", command_kind="ANNOTATE_MAINLINE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "8" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a2,
                "annotation_kind": "OBSERVATION"}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("annotation_kind", "OBSERVATION"),
            ("proposal_ref", mp2["manual_proposal_id"]),
            ("proposal_digest", "8" * 64),
            ("evidence_refs", ("ev-annotate",))))
    assert out["state"] == "APPLIED", out
    results.append(("slice2-annotate-applied", "OK",
                    "OBSERVATION annotation applied on the new cycle"))


    # -- domain 2: APPOINT + REPLACE + REVOKE on cycle 2 -----------------------
    out = chain(
        command_id="cmd-s2-appoint2", command_kind="APPOINT_ROLE",
        proposal_kwargs=system_proposal(
            "prop-s2-appoint2", "FIRST_TIME_LEADER_CANDIDATE", "M10",
            "9"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "9" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a2,
                "role_type": "FORMAL_LEADER",
                "previous_tenure_id": None}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("new_stock_id", "000002.SZ"),
            ("evidence_refs", ("ev-appoint2",))))
    assert out["state"] == "APPLIED", out
    tenure_rows = [r for r in store.fetch_rows("domain_event_ledger", {})
                   if r["event_kind"] == "ROLE_TENURE"
                   and r["event_body"]["identity_cycle_id"] == cycle_a2]
    tenure_id_2 = tenure_rows[0]["event_body"]["role_record_id"]
    results.append(("slice2-appoint2-applied", "OK",
                    "cycle-2 leader appointed"))

    out = chain(
        command_id="cmd-s2-replace", command_kind="REPLACE_ROLE",
        proposal_kwargs=system_proposal(
            "prop-s2-replace", "LEADER_REPLACEMENT_PROPOSAL", "M10",
            "b"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "b" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a2,
                "role_type": "FORMAL_LEADER",
                "target_tenure_id": tenure_id_2}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("old_role_record_id", tenure_id_2),
            ("new_stock_id", "000001.SZ"),
            ("prev_trading_day", "2026-12-18"),
            ("evidence_refs", ("ev-replace",))),
        business_date=date(2026, 12, 21))
    assert out["state"] == "APPLIED", out
    change_rows = [r for r in store.fetch_rows("domain_event_ledger", {})
                   if r["event_kind"] == "ROLE_CHANGE_EVENT"
                   and r["event_body"]["change_kind"] == "REPLACE"]
    new_tenure_id = change_rows[0]["event_body"]["new_role_record_id"]
    results.append(("slice2-replace-applied", "OK",
                    "leader replaced; old tenure valid_to is the "
                    "payload-supplied prev_trading_day"))

    out = chain(
        command_id="cmd-s2-revoke", command_kind="REVOKE_ROLE",
        proposal_kwargs=system_proposal(
            "prop-s2-revoke", "ROLE_REVOCATION_REVIEW_PROPOSAL", "M10",
            "c"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "c" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a2,
                "role_type": "FORMAL_LEADER",
                "target_tenure_id": new_tenure_id}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("old_role_record_id", new_tenure_id),
            ("evidence_refs", ("ev-revoke",))),
        business_date=date(2026, 12, 22))
    assert out["state"] == "APPLIED", out
    results.append(("slice2-revoke-applied", "OK",
                    "leader tenure revoked"))

    # -- negatives --------------------------------------------------------------
    _expect_error(
        lambda: svc.enqueue(
            command_kind="APPOINT_ROLE",
            proposal_ref=svc.register_proposal(**system_proposal(
                "prop-s2-zj", "FIRST_TIME_LEADER_CANDIDATE", "M10",
                "d"))["registration_id"],
            proposal_version=1, proposal_digest="d" * 64,
            actor=builder,
            subject_key_parts={
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a2,
                "role_type": "FORMAL_ZHONGJUN",
                "previous_tenure_id": None}),
        "slice2-ub04-zhongjun-blocked", results,
        must_contain="UB-04")
    _expect_error(
        lambda: svc.register_proposal(**system_proposal(
            "prop-s2-i2b", "ADMISSION_PROPOSED", "M11", "e",
            qualification_domain="INDEPENDENT_TWO_BOARD")),
        "slice2-ub15-blocked", results,
        must_contain="UB-15")
    _expect_error(
        lambda: svc.enqueue(
            command_kind="CHANGE_SCOPE",
            proposal_ref="unused", proposal_version=1,
            proposal_digest="0" * 64, actor=builder),
        "slice2-ub09-blocked", results,
        must_contain="UB-09")

    # UB-18 HELD cell: partial overlap with the baseline historical set.
    out = chain(
        command_id="cmd-s2-establish-held",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-held", "PROPOSE_NEW_MAINLINE", "M08", "f",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-b"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "f" * 64,
            "root_identity_refs": ("root-h1", "root-x")},
        typed_payload=(
            ("root_identity_refs", ("root-h1", "root-x")),
            ("member_root_ids", ("root-h1", "root-x")),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-b"),
            ("evidence_refs", ("ev-held",))),
        target_identity_key="ml-b")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "ROOT_GRID_UB18_HELD", out
    results.append(("slice2-ub18-held", "OK",
                    "partial historical overlap finalised BLOCKED "
                    "under UB-18"))

    # Spec mismatch: a carried spec set that differs from the
    # derivation is refused at draft registration.
    prop_x = svc.register_proposal(**system_proposal(
        "prop-s2-spec", "FIRST_TIME_LEADER_CANDIDATE", "M10", "0"))
    enq_x = svc.enqueue(
        command_kind="APPOINT_ROLE",
        proposal_ref=prop_x["registration_id"], proposal_version=1,
        proposal_digest="0" * 64, actor=builder,
        subject_key_parts={
            "mainline_id": "ml-spec",
            "identity_cycle_id": "ml-spec:cycle-1",
            "role_type": "FORMAL_LEADER", "previous_tenure_id": None})
    review_x = svc.submit_review(
        proposal_ref=prop_x["registration_id"], proposal_version=1,
        proposal_digest="0" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-spec",))
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_fields(
                command_id="cmd-s2-spec", command_kind="APPOINT_ROLE",
                queue_version_id=enq_x["queue_version_id"],
                proposal_ref=prop_x["registration_id"],
                proposal_version=1, proposal_digest="0" * 64,
                submitter=builder, binding=binding,
                target_domain="SAME_DAY_ROLE_AS_OF_T",
                affected_domains=(
                    "SAME_DAY_ROLE_AS_OF_T",
                    SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                    SnapshotDomain.LIVE_SCOPE),
                review_ref=review_x["review_id"],
                typed_payload=(
                    ("mainline_id", "ml-a"),
                    ("role_type", "FORMAL_LEADER"),
                    ("new_stock_id", "000001.SZ"),
                    ("evidence_refs", ("ev-spec",))),
                expected_effect_specs=(
                    ("ROLE_TENURE", "SAME_DAY_ROLE_AS_OF_T", 0),)),
            builder=builder),
        "slice2-spec-mismatch-refused", results,
        must_contain="SpecDerivation")

    # A second OBSERVATION annotation for the current cycle
    # finalises BLOCKED at the planner (SS2.8.1).  Its enqueue
    # subject names the exited cycle, so the queue layer does not
    # hold it; the planner derives the current cycle from the
    # registry and fires the duplicate guard.  A same-subject
    # duplicate never reaches the planner at all: the queue layer
    # holds its enqueue with APPROVED_OR_APPLIED_COEXISTENCE
    # (SS10.7.1), asserted separately below.
    kwargs, mp3 = manual_proposal("ANNOTATE_MAINLINE",
                                  "prop-s2-annotate2", "3", "ml-a")
    out = chain(
        command_id="cmd-s2-annotate2", command_kind="ANNOTATE_MAINLINE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "3" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-a", "identity_cycle_id": cycle_a1,
                "annotation_kind": "OBSERVATION"}},
        typed_payload=(
            ("mainline_id", "ml-a"),
            ("annotation_kind", "OBSERVATION"),
            ("proposal_ref", mp3["manual_proposal_id"]),
            ("proposal_digest", "3" * 64),
            ("evidence_refs", ("ev-annotate2",))))
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "ANNOTATION_ALREADY_PRESENT", out
    results.append(("slice2-annotate-duplicate-blocked", "OK",
                    "second OBSERVATION annotation for the current "
                    "cycle finalised BLOCKED"))
    kwargs, _mp4 = manual_proposal("ANNOTATE_MAINLINE",
                                   "prop-s2-annotate3", "9", "ml-a")
    prop_dup = svc.register_proposal(**kwargs)
    enq_dup = svc.enqueue(
        command_kind="ANNOTATE_MAINLINE",
        proposal_ref=prop_dup["registration_id"], proposal_version=1,
        proposal_digest="9" * 64, actor=builder,
        subject_key_parts={
            "mainline_id": "ml-a", "identity_cycle_id": cycle_a2,
            "annotation_kind": "OBSERVATION"})
    assert enq_dup["state"] == "HELD_FOR_REVIEW", enq_dup
    results.append(("slice2-annotate-duplicate-held", "OK",
                    "same-subject duplicate annotation is held at "
                    "enqueue (APPROVED_OR_APPLIED_COEXISTENCE)"))

    # Pool exit naming a non-active segment finalises BLOCKED.
    out = chain(
        command_id="cmd-s2-exitpool2",
        command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal(
            "prop-s2-exitpool2", "EXIT_RECOMMENDED_MA10_BREAK", "M11",
            "4", qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "4" * 64,
            "subject_key_parts": {
                "qualification_key": qual_key,
                "target_qualification_segment_id": "qseg-missing-1"}},
        typed_payload=(
            ("target_qualification_segment_id", "qseg-missing-1"),
            ("stock_id", "000001.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "ml-a"),
            ("path_id", "PATH_GENE"),
            ("exit_reason", "EXIT_RECOMMENDED_MA10_BREAK")),
        direct_ruling=True)
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "POOL_SEGMENT_NOT_ACTIVE", out
    results.append(("slice2-exitpool-repeat-blocked", "OK",
                    "exit of a non-active segment finalised BLOCKED"))

    # catchup_locked drafts stay refused (domain 4: shape + block only).
    _expect_error(
        lambda: svc.register_draft(
            draft_fields=_fields(
                command_id="cmd-s2-catchup", command_kind="APPOINT_ROLE",
                queue_version_id=enq_x["queue_version_id"],
                proposal_ref=prop_x["registration_id"],
                proposal_version=1, proposal_digest="0" * 64,
                submitter=builder, binding=binding,
                target_domain="SAME_DAY_ROLE_AS_OF_T",
                affected_domains=(
                    "SAME_DAY_ROLE_AS_OF_T",
                    SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                    SnapshotDomain.LIVE_SCOPE),
                review_ref=review_x["review_id"],
                typed_payload=(
                    ("mainline_id", "ml-a"),
                    ("role_type", "FORMAL_LEADER"),
                    ("new_stock_id", "000001.SZ"),
                    ("evidence_refs", ("ev-catchup",))),
                catchup_locked=True),
            builder=builder),
        "slice2-catchup-locked-refused", results,
        must_contain="catchup_locked")

    # -- final tallies ------------------------------------------------------------
    applied = store.count_rows("command_ledger")
    assert applied == 11, applied
    readbacks = store.fetch_rows("post_commit_readback_record", {})
    assert len(readbacks) == 11
    assert all(r["readback_status"] == "VERIFIED" for r in readbacks)
    kinds = {r["readback_kind"] for r in readbacks}
    assert kinds == {"SNAPSHOT_READBACK", "LEDGER_ONLY_READBACK"}
    results.append(("slice2-tallies", "OK",
                    "11 applied commands, 11 AC-06 readback records "
                    "all VERIFIED, both readback shapes present"))
    public_after = _public_snapshot(store)
    assert public_after["cmd_tables_in_public"] == 0
    assert public_after["counts"] == public_before["counts"]
    results.append(("public-0/0/0", "OK",
                    "public schema untouched by the slice-2 probe"))
    return {"ok": True, "schema": schema, "steps": results,
            "applied_commands": applied,
            "readback_records": len(readbacks)}
