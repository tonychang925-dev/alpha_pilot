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
from engines.cmd_engine.write_set import (
    SNAPSHOT_AS_OF_BASIS,
    spec_signature,
)
from runtime.cmd_slice1_probe import _default_matrix_entry, _public_snapshot
from source_adapters.market.cmd_postgres import (
    CmdLedgerStore,
    build_m01_calendar_port,
)


class SchemaExistsError(RuntimeError):
    pass


def _fields(*, command_id, command_kind, queue_version_id, proposal_ref,
            proposal_version, proposal_digest, submitter, binding,
            target_domain, affected_domains, review_ref=None,
            typed_payload=(), expected_effect_specs=(),
            companion_expectations=(),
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
        "companion_expectations": tuple(companion_expectations),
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
    # SS2.9.3 fix round item 4: the service receives the real M01
    # read_calendar port (5432 trade_calendar); role commands and
    # the initialization trade_date verify against it.
    calendar_port = build_m01_calendar_port()
    svc = CmdChainService(store, binding, calendar_port=calendar_port)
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

    from core.contracts.cmd import sha256_hex

    def _asset_digest(ref):
        return sha256_hex(ref.encode("utf-8"))

    def _empty_spec(kind="VERIFIED_LEGAL_EMPTY", ref="asset-empty-1"):
        return {"kind": kind, "records": [],
                "source_asset_refs": (ref,),
                "source_digests": (_asset_digest(ref),)}

    hist_ref = "asset-hist-1"
    hist_digest = _asset_digest(hist_ref)
    domain_specs = {
        "REGISTRY_LIVE_IDENTITY": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [{
                "record_kind": "REGISTRY_RECORD",
                "mainline_id": "ml-hist-1",
                "identity_cycle_id": "ml-hist-1:cycle-1",
                "is_live": False,
                "identity_status": "confirmed",
                "current_scope_version":
                    "scope:ml-hist-1:ml-hist-1:cycle-1:v1",
                "member_root_ids": ["root-h1", "root-h2"],
                "business_effective_date": "2026-12-17",
            }, {
                "record_kind": "REGISTRY_RECORD",
                "mainline_id": "ml-base-live",
                "identity_cycle_id": "ml-base-live:cycle-1",
                "is_live": True,
                "identity_status": "confirmed",
                "current_scope_version":
                    "scope:ml-base-live:ml-base-live:cycle-1:v1",
                "member_root_ids": ["root-bl1", "root-bl2"],
                "business_effective_date": "2026-12-17",
            }],
            "source_asset_refs": (hist_ref,),
            "source_digests": (hist_digest,),
            "historical_entries": [{
                "mainline_id": "ml-hist-1",
                "identity_cycle_id": "ml-hist-1:cycle-1",
                "identity_status": "confirmed",
                "canonical_member_root_ids": ["root-h1", "root-h2"],
                "source_ref": hist_ref,
                "source_digest": hist_digest,
            }],
            "source_enum_keys": [("ml-hist-1", "ml-hist-1:cycle-1")],
            "baseline_coverage": {
                "coverage_enumeration": {
                    "enumeration_status": "VERIFIED"}},
        },
        "LIVE_SCOPE": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [{
                "record_kind": "SCOPE_RECORD",
                "mainline_id": "ml-base-live",
                "identity_cycle_id": "ml-base-live:cycle-1",
                "scope_version":
                    "scope:ml-base-live:ml-base-live:cycle-1:v1",
                "member_root_ids": ["root-bl1", "root-bl2"],
                "business_effective_date": "2026-12-17",
            }],
            "source_asset_refs": ("asset-scope-1",),
            "source_digests": (_asset_digest("asset-scope-1"),),
        },
        "PRIOR_ROLE_T_MINUS_1": {
            "kind": "DERIVED_SHARED_BASELINE", "records": [],
            "source_asset_refs": ("asset-role-1",),
            "source_digests": (_asset_digest("asset-role-1"),),
            # bound below to the SAME_DAY baseline_id of this batch
            "shared_role_baseline_ref": None,
        },
        "SAME_DAY_ROLE_AS_OF_T": {
            "kind": "CONSTRUCTED_RECORDS", "records": [],
            "source_asset_refs": ("asset-role-1",),
            "source_digests": (_asset_digest("asset-role-1"),),
        },
        "ACTIVE_POOL_T_MINUS_1": _empty_spec(ref="asset-pool-1"),
        "FORMAL_FADE_CMD": _empty_spec(ref="asset-fade-1"),
        "FORMAL_ANNOTATION": _empty_spec(ref="asset-annot-1"),
    }
    # The PRIOR shared ref must equal the SAME_DAY baseline_id,
    # which is minted inside the registration; the registrar
    # requires the caller to declare the binding intent and itself
    # binds the created id -- the probe therefore passes the
    # SAME_DAY spec's own placeholder and the registrar's equality
    # check runs against the created id (see registrar: the spec
    # value is replaced by the created baseline_id when None is
    # declared as "bind-to-batch").
    baselines = svc.register_initialization_baselines(
        actor=builder, run_scope=run_scope,
        trade_date="2026-12-17",
        initialization_manifest_id="init-manifest-slice2-probe",
        domain_specs=domain_specs)
    assert len(baselines) == 7
    results.append(("initialization-baselines", "OK",
                    "seven formal-domain baselines persisted; "
                    "identity baseline carries the SS2.14 "
                    "five-point-verified historical Root entries"))

    from core.contracts.cmd import derive_section54_row

    _ROLE_FOR_DOMAIN = {
        "REGISTRY_LIVE_IDENTITY": "T_DAY_IDENTITY",
        "LIVE_SCOPE": "T_DAY_SCOPE",
        "FORMAL_FADE_CMD": "T_DAY_FORMAL_FADE",
        "FORMAL_ANNOTATION": "T_DAY_FORMAL_ANNOTATION",
        "SAME_DAY_ROLE_AS_OF_T": "T_DAY_SAME_DAY_ROLE",
        "ACTIVE_POOL_T_MINUS_1": "T_MINUS_1_ACTIVE_POOL",
    }

    def _latest_version(domain):
        rows = store.fetch_rows(
            "snapshot_version_registry", {"snapshot_domain": domain})
        if not rows:
            return None, None
        row = sorted(rows, key=lambda r: r["revision"])[-1]
        env_row = store.fetch_one(
            "formal_history_snapshot",
            {"snapshot_domain": domain,
             "snapshot_version": row["snapshot_version"]})
        return row["snapshot_version"], env_row["snapshot"]["trade_date"]

    def _expectations(command_kind, fade_pool_exit, non_fade_pool):
        row54 = derive_section54_row(
            command_kind, exit_pool_fade_reason=fade_pool_exit,
            exit_live_non_fade_with_active_pool=non_fade_pool)
        expectations = []
        for domain in row54.produced_snapshot_domains:
            parent, _td = _latest_version(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "PRODUCED_IN_TRANSACTION", "APPLIED_LOCAL_DATE",
                None, None, parent, "SAME_LEDGER_AS_OF"))
        for domain in row54.carried_companion_domains:
            version, trade_date = _latest_version(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "CARRIED_VERSION", "EXPLICIT_DATE",
                trade_date, version, None, "CARRIED_PRIOR_WATERMARK"))
        return tuple(expectations), row54

    def chain(*, command_id, command_kind, proposal_kwargs, enqueue_kwargs,
              typed_payload, business_date=date(2026, 12, 18),
              direct_ruling=False, fade_pool_exit=False,
              non_fade_pool=False,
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
        expectations, row54 = _expectations(
            command_kind, fade_pool_exit, non_fade_pool)
        calendar_prev = None
        if command_kind == "REPLACE_ROLE":
            calendar_prev = calendar_port(
                business_date.isoformat())[1]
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
                    command_kind, typed_payload,
                    business_effective_date=business_date,
                    calendar_prev=calendar_prev),
                companion_expectations=expectations,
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
            ("trading_calendar_ref", "trade_calendar:SSE"),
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

    # -- domain 3: EXIT_POOL while FADE_CONFIRMED_NOT_EXITED (fix
    # round item 8, design line 505): per-stock exits are BLOCKED
    # until EXIT_LIVE disposes of the cycle. -------------------------
    out = chain(
        command_id="cmd-s2-exitpool-fadeblocked",
        command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal(
            "prop-s2-exitpool-fb", "EXIT_RECOMMENDED_FORMAL_FADE",
            "M11", "5", qualification_domain="MAINLINE"),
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
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "POOL_EXIT_WHILE_FADE_CONFIRMED_NOT_EXITED", out
    assert len(store.fetch_rows("active_pool_segment_projection",
                                {})) == 1
    results.append(("slice2-exitpool-fade-blocked", "OK",
                    "EXIT_POOL while FADE_CONFIRMED_NOT_EXITED "
                    "finalised BLOCKED (design line 505); segment "
                    "and projection untouched"))

    # -- domain 1: EXIT_LIVE (fade form, P_active non-empty) ---------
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
            ("active_pool_segment_ids", (segment_id,)),
            ("evidence_refs", ("ev-exitlive",))))
    assert out["state"] == "APPLIED", out
    releases = store.fetch_rows(
        "intermediate_state_release_event",
        {"release_condition_met": "EXIT_LIVE_APPLIED"})
    assert len(releases) == 1
    exit_events = [r for r in store.fetch_rows("domain_event_ledger", {})
                   if r["event_kind"] == "LIVE_EXIT_EVENT"]
    exit_event_id = exit_events[0]["event_body"]["live_exit_event_id"]
    pending_regs = store.fetch_rows(
        "intermediate_state_registration",
        {"state_kind": "LIVE_EXITED_POOL_PENDING"})
    assert len(pending_regs) == 1, pending_regs
    results.append(("slice2-exitlive-applied", "OK",
                    "live exit applied; fade intermediate released "
                    "and LIVE_EXITED_POOL_PENDING registered in the "
                    "same transaction (SS2.11.1 item 4)"))

    # -- domain 3: EXIT_POOL under LIVE_EXITED_POOL_PENDING ----------
    out = chain(
        command_id="cmd-s2-exitpool", command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal(
            "prop-s2-exitpool", "EXIT_RECOMMENDED_FORMAL_FADE", "M11",
            "7", qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "7" * 64,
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
    pending_releases = store.fetch_rows(
        "intermediate_state_release_event",
        {"release_condition_met": "POOL_QUALIFICATIONS_RESOLVED"})
    assert len(pending_releases) == 1, pending_releases
    results.append(("slice2-exitpool-applied", "OK",
                    "pool exit applied under LIVE_EXITED_POOL_"
                    "PENDING; projection row deleted (rowcount == "
                    "1) and the pending state released"))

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
            ("trading_calendar_ref", "trade_calendar:SSE"),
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
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-replace",))),
        business_date=date(2026, 12, 21))
    assert out["state"] == "APPLIED", out
    change_rows = [r for r in store.fetch_rows("domain_event_ledger", {})
                   if r["event_kind"] == "ROLE_CHANGE_EVENT"
                   and r["event_body"]["change_kind"] == "REPLACE"]
    new_tenure_id = change_rows[0]["event_body"]["new_role_record_id"]
    results.append(("slice2-replace-applied", "OK",
                    "leader replaced; old tenure valid_to is the "
                    "M01-calendar-verified prev_trading_day "
                    "2026-12-18 (payload self-report checked against "
                    "trade_calendar:SSE, fix round item 4)"))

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
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-revoke",))),
        business_date=date(2026, 12, 22))
    assert out["state"] == "APPLIED", out
    results.append(("slice2-revoke-applied", "OK",
                    "leader tenure revoked"))

    # -- domain 2: NORMAL_END_ROLE positive (fix round item 15).
    # Same-cycle reappointment after REVOKE is UB-11 BLOCKED by
    # design, so the positive case runs on a fresh mainline ml-d:
    # ESTABLISH -> APPOINT -> NORMAL_END. ---------------------------
    cycle_d1 = "ml-d:cycle-1"
    out = chain(
        command_id="cmd-s2-establish3",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-establish3", "PROPOSE_NEW_MAINLINE", "M08", "a",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-d"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "a" * 64,
            "root_identity_refs": ("root-d1",)},
        typed_payload=(
            ("root_identity_refs", ("root-d1",)),
            ("member_root_ids", ("root-d1",)),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-d"),
            ("evidence_refs", ("ev-establish3",))),
        target_identity_key="ml-d")
    assert out["state"] == "APPLIED", out
    results.append(("slice2-establish3-applied", "OK",
                    "third mainline established for the "
                    "NORMAL_END_ROLE positive case"))
    out = chain(
        command_id="cmd-s2-appoint4", command_kind="APPOINT_ROLE",
        proposal_kwargs=system_proposal(
            "prop-s2-appoint4", "FIRST_TIME_LEADER_CANDIDATE", "M10",
            "4"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "4" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-d", "identity_cycle_id": cycle_d1,
                "role_type": "FORMAL_LEADER",
                "previous_tenure_id": None}},
        typed_payload=(
            ("mainline_id", "ml-d"),
            ("role_type", "FORMAL_LEADER"),
            ("new_stock_id", "000002.SZ"),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-appoint4",))),
        business_date=date(2026, 12, 22),
        target_identity_key="ml-d")
    assert out["state"] == "APPLIED", out
    appoint4_changes = [r for r in store.fetch_rows(
        "domain_event_ledger", {})
        if r["event_kind"] == "ROLE_CHANGE_EVENT"
        and r["event_body"]["change_kind"] == "APPOINT"
        and r["event_body"]["identity_cycle_id"] == cycle_d1]
    tenure_id_3 = appoint4_changes[0]["event_body"][
        "new_role_record_id"]
    results.append(("slice2-appoint4-applied", "OK",
                    "ml-d leader appointed"))
    ne_kwargs, _mp_ne = manual_proposal(
        "NORMAL_END_ROLE", "prop-s2-normalend", "d", "ml-d")
    out = chain(
        command_id="cmd-s2-normalend", command_kind="NORMAL_END_ROLE",
        proposal_kwargs=ne_kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "d" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-d", "identity_cycle_id": cycle_d1,
                "role_type": "FORMAL_LEADER",
                "target_tenure_id": tenure_id_3}},
        typed_payload=(
            ("mainline_id", "ml-d"),
            ("role_type", "FORMAL_LEADER"),
            ("old_role_record_id", tenure_id_3),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-normalend",))),
        business_date=date(2026, 12, 23),
        target_identity_key="ml-d")
    assert out["state"] == "APPLIED", out
    results.append(("slice2-normalend-applied", "OK",
                    "NORMAL_END_ROLE positive case applied (fix "
                    "round item 15)"))

    # -- domain 1+3: EXIT_LIVE non-fade UB-14 positive (item 15) -----
    cycle_c1 = "ml-c:cycle-1"
    scope_c1 = f"scope:ml-c:{cycle_c1}:v1"
    out = chain(
        command_id="cmd-s2-establish2",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-establish2", "PROPOSE_NEW_MAINLINE", "M08", "e",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-c"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "e" * 64,
            "root_identity_refs": ("root-c1",)},
        typed_payload=(
            ("root_identity_refs", ("root-c1",)),
            ("member_root_ids", ("root-c1",)),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-c"),
            ("evidence_refs", ("ev-establish2",))),
        target_identity_key="ml-c")
    assert out["state"] == "APPLIED", out
    results.append(("slice2-establish2-applied", "OK",
                    "second mainline established for the UB-14 "
                    "non-fade exit case"))
    registry_version_c = _latest_version(
        "REGISTRY_LIVE_IDENTITY")[0]
    qual_key_c = "000001.SZ|MAINLINE|ml-c|PATH_GENE"
    out = chain(
        command_id="cmd-s2-admit2",
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal(
            "prop-s2-admit2", "ADMISSION_PROPOSED", "M11", "f",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "f" * 64,
            "subject_key_parts": {
                "qualification_key": qual_key_c,
                "previous_qualification_segment_id": None}},
        typed_payload=(
            ("stock_id", "000001.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "ml-c"),
            ("path_id", "PATH_GENE"),
            ("identity_cycle_id", cycle_c1),
            ("scope_version_ref", scope_c1),
            ("registry_identity_ref", registry_version_c),
            ("origin_attribution", "attr-s2-2")),
        direct_ruling=True)
    assert out["state"] == "APPLIED", out
    projections_c = store.fetch_rows(
        "active_pool_segment_projection", {})
    assert len(projections_c) == 1
    segment_id_c = projections_c[0]["qualification_segment_id"]
    assert projections_c[0]["qualification_key"] == qual_key_c
    results.append(("slice2-admit2-applied", "OK",
                    "ml-c pool segment admitted with "
                    "qualification_key projection"))
    kwargs, _mp5 = manual_proposal("EXIT_LIVE", "prop-s2-exitlive2",
                                   "1", "ml-c")
    out = chain(
        command_id="cmd-s2-exitlive2", command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "1" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-c", "identity_cycle_id": cycle_c1}},
        typed_payload=(
            ("mainline_id", "ml-c"),
            ("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
            ("active_pool_segment_ids", (segment_id_c,)),
            ("evidence_refs", ("ev-exitlive2",))),
        non_fade_pool=True,
        target_identity_key="ml-c")
    assert out["state"] == "APPLIED", out
    pool_exits_c = [r for r in store.fetch_rows("domain_event_ledger", {})
                    if r["event_kind"] == "POOL_EXIT_EVENT"
                    and r["event_body"][
                        "qualification_segment_id"] == segment_id_c]
    assert len(pool_exits_c) == 1, pool_exits_c
    assert pool_exits_c[0]["event_body"]["exit_reason"] == \
        "EXIT_MAINLINE_NON_FADE_LIVE_EXIT"
    assert pool_exits_c[0]["event_body"][
        "related_live_exit_event_ref"] is not None
    assert store.fetch_rows("active_pool_segment_projection", {}) == []
    assert [r for r in store.fetch_rows(
        "intermediate_state_registration",
        {"state_kind": "LIVE_EXITED_POOL_PENDING"})
        if r["mainline_id"] == "ml-c"] == []
    results.append(("slice2-exitlive-nonfade-applied", "OK",
                    "UB-14 non-fade EXIT_LIVE removed the pool "
                    "segment in the same transaction (pool exit "
                    "event + projection delete), with no "
                    "LIVE_EXITED_POOL_PENDING registration"))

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
        must_contain="SS2.11.1")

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

    # UB-17 approval-entry guard (fix round item 1): an ESTABLISH
    # whose Root set intersects a BASELINE Live identity's Scope
    # (ml-base-live, invisible to the queue theme registry) passes
    # enqueue and review, and is refused at APPROVE by the SS10.4
    # Root guard under the environment lock; the draft is not
    # burned and no dual-Live can form.
    prop_17 = svc.register_proposal(**system_proposal(
        "prop-s2-ub17", "PROPOSE_NEW_MAINLINE", "M08", "2",
        identity_classification="FIRST_TIME",
        recommendation_action="PROPOSE_NEW_MAINLINE",
        target_identity_key="ml-b2"))
    enq_17 = svc.enqueue(
        command_kind="ESTABLISH_MAINLINE",
        proposal_ref=prop_17["registration_id"], proposal_version=1,
        proposal_digest="2" * 64, actor=builder,
        root_identity_refs=("root-bl1", "root-z"))
    review_17 = svc.submit_review(
        proposal_ref=prop_17["registration_id"], proposal_version=1,
        proposal_digest="2" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-ub17",))
    svc.register_draft(
        draft_fields=_fields(
            command_id="cmd-s2-ub17", command_kind="ESTABLISH_MAINLINE",
            queue_version_id=enq_17["queue_version_id"],
            proposal_ref=prop_17["registration_id"], proposal_version=1,
            proposal_digest="2" * 64, submitter=builder, binding=binding,
            target_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
            affected_domains=(SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                              SnapshotDomain.LIVE_SCOPE),
            review_ref=review_17["review_id"],
            typed_payload=(
                ("root_identity_refs", ("root-bl1", "root-z")),
                ("member_root_ids", ("root-bl1", "root-z")),
                ("member_stock_ids", stocks_a),
                ("mainline_id", "ml-b2"),
                ("evidence_refs", ("ev-ub17",))),
            expected_effect_specs=spec_signature(
                "ESTABLISH_MAINLINE",
                (("root_identity_refs", ("root-bl1", "root-z")),
                 ("member_root_ids", ("root-bl1", "root-z")),
                 ("member_stock_ids", stocks_a),
                 ("mainline_id", "ml-b2"),
                 ("evidence_refs", ("ev-ub17",))),
                business_effective_date=date(2026, 12, 18)),
            companion_expectations=_expectations(
                "ESTABLISH_MAINLINE", False, False)[0],
            target_identity_key="ml-b2"),
        builder=builder)
    _expect_error(
        lambda: svc.approve(command_id="cmd-s2-ub17", owner=approver,
                            decision="APPROVED"),
        "slice2-ub17-approve-blocked", results,
        must_contain="HELD_UB17")
    assert store.fetch_one(
        "owner_approval_record",
        {"command_id": "cmd-s2-ub17"}) is None
    results.append(("slice2-ub17-draft-unburned", "OK",
                    "UB-17 approval refusal wrote no approval record; "
                    "the draft stays DRAFT"))

    # Group-shaped execution (fix round item 12): a fully approved
    # single draft whose stored row is planted with a
    # command_group_id is refused at execute through the audited
    # deterministic-rejection trio -- never APPLIED as a single
    # command with the group identity erased.  The plant is a raw
    # UPDATE on this probe's own isolated schema, disclosed here.
    prop_g = svc.register_proposal(**system_proposal(
        "prop-s2-group", "FIRST_TIME_LEADER_CANDIDATE", "M10", "3"))
    enq_g = svc.enqueue(
        command_kind="APPOINT_ROLE",
        proposal_ref=prop_g["registration_id"], proposal_version=1,
        proposal_digest="3" * 64, actor=builder,
        subject_key_parts={
            "mainline_id": "ml-a", "identity_cycle_id": cycle_a2,
            "role_type": "FORMAL_LEADER",
            "previous_tenure_id": new_tenure_id})
    review_g = svc.submit_review(
        proposal_ref=prop_g["registration_id"], proposal_version=1,
        proposal_digest="3" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-group",))
    _g_payload = (
        ("mainline_id", "ml-a"),
        ("role_type", "FORMAL_LEADER"),
        ("new_stock_id", "000001.SZ"),
        ("trading_calendar_ref", "trade_calendar:SSE"),
        ("evidence_refs", ("ev-group",)))
    svc.register_draft(
        draft_fields=_fields(
            command_id="cmd-s2-group", command_kind="APPOINT_ROLE",
            queue_version_id=enq_g["queue_version_id"],
            proposal_ref=prop_g["registration_id"], proposal_version=1,
            proposal_digest="3" * 64, submitter=builder, binding=binding,
            target_domain="SAME_DAY_ROLE_AS_OF_T",
            affected_domains=("SAME_DAY_ROLE_AS_OF_T",
                              "REGISTRY_LIVE_IDENTITY",
                              "LIVE_SCOPE"),
            review_ref=review_g["review_id"],
            typed_payload=_g_payload,
            expected_effect_specs=spec_signature(
                "APPOINT_ROLE", _g_payload,
                business_effective_date=date(2026, 12, 18)),
            companion_expectations=_expectations(
                "APPOINT_ROLE", False, False)[0],
            business_date=date(2026, 12, 18)),
        builder=builder)
    svc.approve(command_id="cmd-s2-group", owner=approver,
                decision="APPROVED")
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE {store._table("command_draft")} '
                "SET command_group_id = 'grp-planted-1' "
                "WHERE command_id = 'cmd-s2-group'")
    out = svc.execute(command_id="cmd-s2-group", executor=executor,
                      auditor=auditor, builder=builder)
    assert out["state"] == "BLOCKED", out
    assert out["audit"]["failure_code"] == \
        "GROUP_OR_CATCHUP_EXECUTION_FORBIDDEN", out
    assert store.fetch_one(
        "command_ledger", {"command_id": "cmd-s2-group"}) is None
    results.append(("slice2-group-execute-blocked", "OK",
                    "group-shaped draft refused at execute via the "
                    "audited trio; no CommandLedger row, group "
                    "identity not erased"))

    # Initialization guards (fix round item 5): duplicate
    # registration refused; FORMAL environment refused outright.
    _expect_error(
        lambda: svc.register_initialization_baselines(
            actor=builder, run_scope=run_scope,
            trade_date="2026-12-17",
            initialization_manifest_id="init-manifest-duplicate",
            domain_specs=domain_specs),
        "slice2-baselines-duplicate-refused", results,
        must_contain="already registered")
    formal_binding = store.derive_environment_binding("FORMAL", None)
    formal_svc = CmdChainService(
        store, formal_binding, calendar_port=calendar_port)
    _expect_error(
        lambda: formal_svc.register_initialization_baselines(
            actor=builder, run_scope="formal-probe",
            trade_date="2026-12-17",
            initialization_manifest_id="init-manifest-formal",
            domain_specs=domain_specs),
        "slice2-baselines-formal-refused", results,
        must_contain="formal-environment initialization is BLOCKED")

    # -- final tallies ------------------------------------------------------------
    applied = store.count_rows("command_ledger")
    assert applied == 17, applied
    readbacks = store.fetch_rows("post_commit_readback_record", {})
    pubsets = store.fetch_rows("publication_set", {})
    expected_readbacks = sum(
        len(p["row_payload"]["produced_snapshot_refs"]) or 1
        for p in pubsets)
    assert len(readbacks) == expected_readbacks, (
        len(readbacks), expected_readbacks)
    assert all(r["readback_status"] == "VERIFIED" for r in readbacks)
    assert all(r["result_set_ref"] for r in readbacks)
    kinds = {r["readback_kind"] for r in readbacks}
    assert kinds == {"SNAPSHOT_READBACK", "LEDGER_ONLY_READBACK"}
    snapshot_domains_covered = {
        r["snapshot_domain"] for r in readbacks
        if r["readback_kind"] == "SNAPSHOT_READBACK"}
    assert len(snapshot_domains_covered) >= 4
    results.append(("slice2-tallies", "OK",
                    "17 applied commands; AC-06 readback records "
                    "are per-domain (SS7.10), all VERIFIED, both "
                    "readback shapes present"))
    public_after = _public_snapshot(store)
    assert public_after["cmd_tables_in_public"] == 0
    assert public_after["counts"] == public_before["counts"]
    results.append(("public-0/0/0", "OK",
                    "public schema untouched by the slice-2 probe"))
    return {"ok": True, "schema": schema, "steps": results,
            "applied_commands": applied,
            "readback_records": len(readbacks)}
