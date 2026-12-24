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

from datetime import date, datetime, timedelta, timezone

from core.contracts.cmd import (
    CmdContractError,
    DIGEST_KEY_SETS,
    ExactProposalKey,
    canonical_encode,
    digest_of,
    _spec_norm,
)
from core.contracts.m12 import SnapshotDomain
from engines.cmd_engine.ledger_service import CmdChainService
from engines.cmd_engine.write_set import (
    SNAPSHOT_AS_OF_BASIS,
    fade_candidate_content_digest,
    scope_asset_content_digest,
    source_asset_content_digest,
    spec_signature,
)
from runtime.cmd_slice1_probe import _default_matrix_entry, _public_snapshot
from source_adapters.market.cmd_postgres import (
    CmdLedgerStore,
    build_isolated_fixed_asset_port,
    build_isolated_source_asset_port,
    build_m01_calendar_port,
    create_isolated_fixed_asset_storage,
    create_isolated_source_asset_storage,
    seed_isolated_fixed_asset,
    seed_isolated_source_asset,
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
    # Fix round 3 item 4: the historical source asset is a real
    # spec-external custodian in this isolated construction.  The
    # port resolves a bound (ref, digest) to the asset's attested
    # historical-identity enumeration; the registrar binds
    # H_source_enum and every entry's roots / status to it, and
    # the digest the spec binds is the CONTENT digest of that
    # enumeration (source_asset_content_digest), never a
    # self-declared value.
    # Fix round 13 item 4 (S2-03): the asset itself now lives
    # in real isolated source storage (a table inside this
    # schema) and reaches the service through the formal
    # read-only adapter build_isolated_source_asset_port.  The
    # round-3..12 construction resolved it from in-memory dicts
    # through injected closures -- test doubles, struck down by
    # AP-CMD-S2-03; they are gone at every site below.
    hist_ref = "asset-hist-1"
    _HIST_IDENTITIES = (
        {"mainline_id": "ml-hist-1",
         "identity_cycle_id": "ml-hist-1:cycle-1",
         "identity_status": "confirmed",
         "canonical_member_root_ids": ("root-h1", "root-h2")},
        {"mainline_id": "ml-void-1",
         "identity_cycle_id": "ml-void-1:cycle-1",
         "identity_status": "void_duplicate",
         "canonical_member_root_ids": ("root-v1",)},
    )
    create_isolated_source_asset_storage(store)
    seed_isolated_source_asset(store, hist_ref, _HIST_IDENTITIES)
    _source_asset_port = build_isolated_source_asset_port(store)
    create_isolated_fixed_asset_storage(store)
    _fixed_asset_port = build_isolated_fixed_asset_port(store)

    # SS2.3.1 / TM-09a (round-13 fix batch 7): the approved
    # manifest watermark for the two T-1 domains -- its UTC+8
    # local date (2026-12-16) is strictly before every probe
    # registration trade_date (2026-12-17).
    _T1_LEDGER_AS_OF = datetime(
        2026, 12, 16, 23, 59, 59,
        tzinfo=timezone(timedelta(hours=8)))

    svc = CmdChainService(store, binding, calendar_port=calendar_port,
                          source_asset_port=_source_asset_port,
                          fixed_asset_port=_fixed_asset_port)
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

    _COVERAGE = {"coverage_enumeration": {
        "enumeration_status": "VERIFIED"}}

    def _empty_spec(kind="VERIFIED_LEGAL_EMPTY", ref="asset-empty-1"):
        return {"kind": kind, "records": [],
                "source_asset_refs": (ref,),
                "source_digests": (_asset_digest(ref),),
                "baseline_coverage": _COVERAGE}

    def _attest_specs(specs, trade_date):
        # Round-13 residual fix batch 2, R1: a VERIFIED baseline
        # attestation must bind its enumeration source ref, the
        # enumerated ObjectKey set and a content digest over
        # that set -- the bare _COVERAGE status string certifies
        # nothing and the registrar now refuses it.  The probe,
        # as the caller, attests per domain the SS2.2.4 universe
        # it enumerates from its own baseline records, computed
        # through the production section reduction over the same
        # inputs the registrar will use.
        from core.contracts.cmd import canonical_encode
        from engines.cmd_engine.write_set import (
            _canonical_key_order, _initialization_section)
        prev_trade_date = calendar_port(trade_date)[1]
        registry_records = list(
            specs["REGISTRY_LIVE_IDENTITY"].get("records") or [])
        shared_role_records = list(
            specs["SAME_DAY_ROLE_AS_OF_T"].get("records") or [])
        for domain, spec in specs.items():
            coverage = spec.get("baseline_coverage") or {}
            enumeration = coverage.get(
                "coverage_enumeration") or {}
            if enumeration.get("enumeration_status") != "VERIFIED":
                continue
            section = _initialization_section(
                domain, list(spec.get("records") or []),
                registry_records=registry_records,
                shared_role_records=shared_role_records,
                prev_trade_date=prev_trade_date,
                business_date=trade_date)
            keys = sorted(
                {tuple(k) for k in section["universe_keys"]},
                key=_canonical_key_order)
            spec["baseline_coverage"] = {
                "coverage_enumeration": {
                    "enumeration_status": "VERIFIED",
                    "enumeration_source_ref": (
                        f"probe-init-enumeration:{domain}:"
                        f"{trade_date}"),
                    "enumeration_source_digest": sha256_hex(
                        canonical_encode(tuple(keys))),
                    "enumerated_object_keys": [
                        {"domain": domain,
                         "components": list(k)} for k in keys],
                    "enumeration_is_empty": len(keys) == 0}}
        return specs

    def _seed_fixed_asset(store, content):
        # Custodian-side seeding of one fixed asset version
        # into the caller's isolated fixed-asset storage
        # (round-13 fix batch 7): an identical re-seed is a
        # no-op, a conflicting one is a probe bug and raises.
        create_isolated_fixed_asset_storage(store)
        port = build_isolated_fixed_asset_port(store)
        existing = port(content["asset_ref"],
                        content["version_ref"])
        if existing is None:
            seed_isolated_fixed_asset(
                store, content["asset_ref"],
                content["version_ref"], content)
        elif existing != content:
            raise AssertionError(
                f"fixed asset {content['asset_ref']!r}@"
                f"{content['version_ref']!r} already stored "
                "with different content")

    def _bind_baseline_scope_assets(store, specs):
        # Round-13 fix batch 7: bind every constructed
        # baseline Scope record of one spec set to a real
        # fixed asset in the caller's isolated storage -- the
        # record's source_digest becomes the production
        # scope_asset_content_digest over the asset content
        # built from the record itself, and the asset is
        # seeded custodian-side, so the registrar's
        # registration-time verification resolves it through
        # the formal read-only port.
        for record in specs["LIVE_SCOPE"].get("records") or []:
            if record.get("record_kind") != "SCOPE_RECORD":
                continue
            content = {
                "asset_ref": record["source_asset_ref"],
                "version_ref": record["source_version_ref"],
                "member_root_ids": list(
                    record["member_root_ids"]),
                "member_stock_ids": list(
                    record["member_stock_ids"]),
                "root_member_mapping_ref":
                    record["root_member_mapping_ref"],
                "source_as_of": record["source_as_of"],
                "source_cutoff_at": record["source_cutoff_at"],
            }
            record["source_digest"] = \
                scope_asset_content_digest(content)
            _seed_fixed_asset(store, content)
        # The spec's Scope SourceFactBody digests were
        # computed over the records BEFORE this binding (the
        # fact typed_body is the same record object, its
        # body_digest a build-time value): recompute them over
        # the bound records with the registrar's own formula.
        for fact in specs["LIVE_SCOPE"].get(
                "source_fact_bodies") or []:
            if fact.get("object_kind") != "SCOPE_RECORD":
                continue
            fact["body_digest"] = sha256_hex(canonical_encode(
                tuple(sorted(
                    (k, _spec_norm(v))
                    for k, v in fact["typed_body"].items()))))
        return specs


    hist_digest = source_asset_content_digest(
        hist_ref, _HIST_IDENTITIES)
    # Fix round 5 item 1: baseline Registry records carry the
    # design SS2.5.1 eight-field shape -- canonical_subject_key
    # backfilled from each identity's representative Root,
    # valid_from = the legacy original's issuance date, valid_to
    # = the exit date for non-Live records (None for the Live
    # one), current_scope_version None for non-Live records;
    # member_root_ids / business_effective_date no longer exist
    # on a Registry body.
    _registry_records = [{
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-hist-1",
        "canonical_subject_key": "root-h1",
        "identity_cycle_id": "ml-hist-1:cycle-1",
        "is_live": False,
        "identity_status": "confirmed",
        "valid_from": "2026-12-16",
        "valid_to": "2026-12-17",
        "current_scope_version": None,
    }, {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-base-live",
        "canonical_subject_key": "root-bl1",
        "identity_cycle_id": "ml-base-live:cycle-1",
        "is_live": True,
        "identity_status": "confirmed",
        "valid_from": "2026-12-17",
        "valid_to": None,
        "current_scope_version":
            "scope:ml-base-live:ml-base-live:cycle-1:v1",
    }, {
        # Fix round 2 group 1: a baseline void_duplicate identity
        # -- RESTART against it must finalise BLOCKED (UB-06).
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-void-1",
        "canonical_subject_key": "root-v1",
        "identity_cycle_id": "ml-void-1:cycle-1",
        "is_live": False,
        "identity_status": "void_duplicate",
        "valid_from": "2026-12-16",
        "valid_to": "2026-12-17",
        "current_scope_version": None,
    }]
    domain_specs = {
        "REGISTRY_LIVE_IDENTITY": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": _registry_records,
            "source_asset_refs": (hist_ref,),
            "source_digests": (hist_digest,),
            "historical_entries": [{
                "mainline_id": "ml-hist-1",
                "identity_cycle_id": "ml-hist-1:cycle-1",
                "identity_status": "confirmed",
                "canonical_member_root_ids": ["root-h1", "root-h2"],
                "source_ref": hist_ref,
                "source_digest": hist_digest,
            }, {
                "mainline_id": "ml-void-1",
                "identity_cycle_id": "ml-void-1:cycle-1",
                "identity_status": "void_duplicate",
                "canonical_member_root_ids": ["root-v1"],
                "source_ref": hist_ref,
                "source_digest": hist_digest,
            }],
            "source_enum_keys": [
                ("ml-hist-1", "ml-hist-1:cycle-1"),
                ("ml-void-1", "ml-void-1:cycle-1")],
            # SS2.14 SourceFactBody pairing (fix round 2 group 3):
            # one fact body per constructed record, digest
            # recomputed from the record body itself.
            "source_fact_bodies": [{
                "object_kind": r["record_kind"],
                "domain": "REGISTRY_LIVE_IDENTITY",
                "object_key": (r["mainline_id"],),
                "object_id": r["mainline_id"],
                "typed_body": r,
                "body_digest": sha256_hex(canonical_encode(tuple(
                    sorted((k, _spec_norm(v))
                           for k, v in r.items())))),
            } for r in _registry_records],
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
                "member_stock_ids": ["600001.SH", "600002.SH"],
                "scope_members_verified": True,
                "member_overrides": [],
                "source_asset_ref": "asset-scope-1",
                "source_version_ref": "v1",
                "source_digest": _asset_digest("asset-scope-1"),
                "source_as_of": "2026-12-17T00:00:00+00:00",
                "source_cutoff_at": "2026-12-17T23:59:59+00:00",
                "root_member_mapping_ref": "asset-scope-1:mapping",
                "valid_from": "2026-12-17",
                "valid_to": None,
            }],
            "source_asset_refs": ("asset-scope-1",),
            "source_digests": (_asset_digest("asset-scope-1"),),
            "baseline_coverage": _COVERAGE,
        },
        "PRIOR_ROLE_T_MINUS_1": {
            "kind": "DERIVED_SHARED_BASELINE", "records": [],
            "source_asset_refs": ("asset-role-1",),
            "source_digests": (_asset_digest("asset-role-1"),),
            "baseline_coverage": _COVERAGE,
            # bound below to the SAME_DAY baseline_id of this batch
            "shared_role_baseline_ref": None,
        },
        "SAME_DAY_ROLE_AS_OF_T": {
            "kind": "CONSTRUCTED_RECORDS", "records": [],
            "source_asset_refs": ("asset-role-1",),
            "source_digests": (_asset_digest("asset-role-1"),),
            "baseline_coverage": _COVERAGE,
        },
        "ACTIVE_POOL_T_MINUS_1": _empty_spec(ref="asset-pool-1"),
        "FORMAL_FADE_CMD": _empty_spec(ref="asset-fade-1"),
        "FORMAL_ANNOTATION": _empty_spec(ref="asset-annot-1"),
    }
    # Fix round 3 item 5 (probe positive repair): the
    # LIVE_SCOPE spec carries its SourceFactBody pairing like
    # REGISTRY -- one fact per constructed record, digest
    # recomputed from the record body itself.
    domain_specs["LIVE_SCOPE"]["source_fact_bodies"] = [{
        "object_kind": r["record_kind"],
        "domain": "LIVE_SCOPE",
        "object_key": (r["mainline_id"],),
        "object_id": r["scope_version"],
        "typed_body": r,
        "body_digest": sha256_hex(canonical_encode(tuple(
            sorted((k, _spec_norm(v))
                   for k, v in r.items())))),
    } for r in domain_specs["LIVE_SCOPE"]["records"]]
    # The PRIOR shared ref must equal the SAME_DAY baseline_id,
    # which is minted inside the registration; the registrar
    # requires the caller to declare the binding intent and itself
    # binds the created id -- the probe therefore passes the
    # SAME_DAY spec's own placeholder and the registrar's equality
    # check runs against the created id (see registrar: the spec
    # value is replaced by the created baseline_id when None is
    # declared as "bind-to-batch").
    _bind_baseline_scope_assets(store, domain_specs)
    _attest_specs(domain_specs, "2026-12-17")
    baselines = svc.register_initialization_baselines(
        actor=builder, run_scope=run_scope,
        trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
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

    def _signed_fields(fields, calendar_prev=None):
        # SS2.11.1 (fix round 2 group 2): the spec signature is
        # derived with the service's own record-sourced derivation
        # context, then the draft digest is recomputed over the
        # final field set.
        fields["expected_effect_specs"] = spec_signature(
            fields["command_kind"], fields["typed_payload"],
            business_effective_date=fields[
                "business_effective_date"],
            calendar_prev=calendar_prev,
            derivation_context=svc._derivation_context(fields))
        _inc, _exc = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        fields["draft_digest"] = digest_of(
            "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in _inc})
        return fields

    # Fix round 5 item 1: ESTABLISH / RESTART payloads carry
    # canonical_subject_key plus the six SS2.6.1 source fields
    # flat (the review-side draft builder's fixed input asset).
    # The probe's chain helpers supply the standard fixed-asset
    # values when a step does not state them, exactly as the
    # draft builder would; a step may always state its own
    # values (the guard negatives do).
    _SCOPE_SOURCE_DEFAULTS = (
        ("source_asset_ref", "asset-scope-cmd-1"),
        ("source_as_of", "2026-12-18T00:00:00+00:00"),
        ("source_cutoff_at", "2026-12-18T23:59:59+00:00"),
        ("root_member_mapping_ref", "asset-scope-cmd-1:mapping"),
    )

    def _with_scope_defaults(command_kind, typed_payload,
                             store=None):
        if command_kind not in ("ESTABLISH_MAINLINE",
                                "RESTART_MAINLINE"):
            return typed_payload
        have = {k for k, _v in typed_payload}
        fields = dict(typed_payload)
        roots = fields.get("member_root_ids") or ()
        extra = []
        if "canonical_subject_key" not in have and roots:
            extra.append(("canonical_subject_key", roots[0]))
        for field, value in _SCOPE_SOURCE_DEFAULTS:
            if field not in have:
                extra.append((field, value))
                fields[field] = value
        # Codex round-2 R2-04 (round-13 fix batch 7): the
        # defaulted source version / digest are no longer
        # fixture constants ("v1" / "cd"*32 -- a fake digest
        # the old shape-only guard accepted).  The version is
        # a fixed token derived from the asset content and
        # the digest is the production
        # scope_asset_content_digest over the asset the
        # defaults describe; the asset itself is seeded into
        # the caller's isolated fixed-asset storage so the
        # in-lock planner verification resolves it through
        # the formal read-only port.  A step that states its
        # own version / digest keeps them (the guard
        # negatives do).
        if "source_version_ref" not in have or \
                "source_digest" not in have:
            content = {
                "asset_ref": fields["source_asset_ref"],
                "version_ref": fields.get("source_version_ref"),
                "member_root_ids": list(
                    fields.get("member_root_ids") or ()),
                "member_stock_ids": list(
                    fields.get("member_stock_ids") or ()),
                "root_member_mapping_ref":
                    fields["root_member_mapping_ref"],
                "source_as_of": fields["source_as_of"],
                "source_cutoff_at": fields["source_cutoff_at"],
            }
            if "source_version_ref" not in have:
                content["version_ref"] = "v-" + sha256_hex(
                    canonical_encode((
                        content["asset_ref"],
                        tuple(content["member_root_ids"]),
                        tuple(content["member_stock_ids"]),
                        content["root_member_mapping_ref"],
                        content["source_as_of"],
                        content["source_cutoff_at"])))[:12]
                extra.append(
                    ("source_version_ref", content["version_ref"]))
            if "source_digest" not in have:
                extra.append((
                    "source_digest",
                    scope_asset_content_digest(content)))
            if store is not None:
                _seed_fixed_asset(store, content)
        return tuple(typed_payload) + tuple(extra)

    def chain(*, command_id, command_kind, proposal_kwargs, enqueue_kwargs,
              typed_payload, business_date=date(2026, 12, 18),
              direct_ruling=False, fade_pool_exit=False,
              non_fade_pool=False,
              target_identity_key="mainline-probe-1"):
        typed_payload = _with_scope_defaults(
            command_kind, typed_payload, store=store)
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
        _draft = _fields(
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
            companion_expectations=expectations,
            business_date=business_date,
            target_identity_key=target_identity_key)
        svc.register_draft(
            draft_fields=_signed_fields(_draft, calendar_prev),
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
    cycle_a1 = "cmd-test-ml-a:cycle-1"
    scope_a1 = f"scope:cmd-test-ml-a:{cycle_a1}:v1"

    # -- domain 1: ESTABLISH (Root grid NEW cell) ----------------------------
    out = chain(
        command_id="cmd-s2-establish", command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-establish", "PROPOSE_NEW_MAINLINE", "M08", "1",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-ml-a"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "1" * 64,
            "root_identity_refs": roots_a},
        typed_payload=(
            ("root_identity_refs", roots_a),
            ("member_root_ids", roots_a),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "cmd-test-ml-a"),
            ("evidence_refs", ("ev-establish",))),
        target_identity_key="cmd-test-ml-a")
    assert out["state"] == "APPLIED", out
    assert out["readback_records"][0]["readback_kind"] == \
        "SNAPSHOT_READBACK"
    assert out["readback_records"][0]["readback_status"] == "VERIFIED"
    results.append(("slice2-establish-applied", "OK",
                    "ESTABLISH applied; registry+scope snapshots "
                    "produced; SNAPSHOT_READBACK VERIFIED"))
    # Fix round 5 item 1 guard negative: an ESTABLISH whose
    # canonical_subject_key is not a member of its Root set
    # finalises BLOCKED at the SS3.1.3 membership guard.
    out = chain(
        command_id="cmd-s5-badkey", command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s5-badkey", "PROPOSE_NEW_MAINLINE", "M08", "5",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-ml-badkey"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "5" * 64,
            "root_identity_refs": ("root-k1", "root-k2")},
        typed_payload=(
            ("root_identity_refs", ("root-k1", "root-k2")),
            ("member_root_ids", ("root-k1", "root-k2")),
            ("member_stock_ids", ("000001.SZ", "000002.SZ")),
            ("mainline_id", "cmd-test-ml-badkey"),
            ("canonical_subject_key", "root-not-a-member"),
            ("evidence_refs", ("ev-badkey",))),
        target_identity_key="cmd-test-ml-badkey")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "CANONICAL_SUBJECT_KEY_NOT_IN_ROOTS", out
    results.append(("slice2-fix5-canonical-key-guard", "OK",
                    "ESTABLISH with canonical_subject_key "
                    "outside member_root_ids finalised BLOCKED "
                    "(SS3.1.3 membership guard)"))

    # -- domain 2: APPOINT_ROLE (FORMAL_LEADER) ------------------------------
    out = chain(
        command_id="cmd-s2-appoint", command_kind="APPOINT_ROLE",
        proposal_kwargs=system_proposal(
            "prop-s2-appoint", "FIRST_TIME_LEADER_CANDIDATE", "M10",
            "2"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "2" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a1,
                "role_type": "FORMAL_LEADER",
                "previous_tenure_id": None}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("new_stock_id", "000001.SZ"),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-appoint",))))
    assert out["state"] == "APPLIED", out
    results.append(("slice2-appoint-applied", "OK",
                    "leader tenure + APPOINT change event applied; "
                    "same-day role snapshot produced"))

    # -- round-13 residual fix batch 2, item 1: a Slice2Blocked
    # raised AFTER the write set's writes (here the companion
    # refs leg, via a carried version that does not exist) must
    # leave NO trace of the write set in the committed state:
    # the caller's BLOCKED terminal trio commits alone, with
    # exactly one attempt row -- its own.
    _pre15 = {
        _t: len(store.fetch_rows(_t, {}))
        for _t in ("domain_event_ledger",
                   "formal_history_snapshot",
                   "snapshot_version_registry",
                   "snapshot_production_registration",
                   "intermediate_state_registration",
                   "publication_set", "command_ledger")}
    _exp15, _row54_15 = _expectations("APPOINT_ROLE", False, False)
    _bogus15 = tuple(
        (_e[0], _e[1], _e[2], _e[3], _e[4], _e[5],
         "REGISTRY_LIVE_IDENTITY:v999", _e[7], _e[8])
        if _e[3] == "CARRIED_VERSION"
        and _e[0] == "REGISTRY_LIVE_IDENTITY" else _e
        for _e in _exp15)
    assert _bogus15 != _exp15
    _prop15 = svc.register_proposal(**system_proposal(
        "prop-s15-bogus-carried", "FIRST_TIME_LEADER_CANDIDATE",
        "M10", "7"))
    _enq15 = svc.enqueue(
        command_kind="APPOINT_ROLE",
        proposal_ref=_prop15["registration_id"], actor=builder,
        proposal_version=1, proposal_digest="7" * 64,
        subject_key_parts={
            "mainline_id": "ml-base-live",
            "identity_cycle_id": "ml-base-live:cycle-1",
            "role_type": "FORMAL_LEADER",
            "previous_tenure_id": None})
    _review15 = svc.submit_review(
        proposal_ref=_prop15["registration_id"],
        proposal_version=1, proposal_digest="7" * 64,
        decision="CONFIRMED", reviewer=analyst,
        evidence_refs=("ev-s15-bogus",))
    _draft15 = _fields(
        command_id="cmd-s15-bogus-carried",
        command_kind="APPOINT_ROLE",
        queue_version_id=_enq15["queue_version_id"],
        proposal_ref=_prop15["registration_id"],
        proposal_version=1, proposal_digest="7" * 64,
        submitter=builder, binding=binding,
        target_domain=_row54_15.target_domain,
        affected_domains=_row54_15.affected_domains,
        review_ref=_review15["review_id"],
        typed_payload=(
            ("mainline_id", "ml-base-live"),
            ("role_type", "FORMAL_LEADER"),
            ("new_stock_id", "600001.SH"),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-s15-bogus",))),
        companion_expectations=_bogus15,
        business_date=date(2026, 12, 18))
    svc.register_draft(
        draft_fields=_signed_fields(_draft15), builder=builder)
    svc.approve(command_id="cmd-s15-bogus-carried", owner=approver,
                decision="APPROVED")
    out = svc.execute(command_id="cmd-s15-bogus-carried",
                      executor=executor, auditor=auditor,
                      builder=builder)
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "COMPANION_CARRIED_VERSION_MISSING", out
    for _t, _n in _pre15.items():
        assert len(store.fetch_rows(_t, {})) == _n, (
            _t, _n, len(store.fetch_rows(_t, {})))
    assert not [
        r for r in store.fetch_rows("command_ledger", {})
        if r["command_id"] == "cmd-s15-bogus-carried"]
    _attempts15 = [
        r for r in store.fetch_rows("command_attempt", {})
        if r["command_id"] == "cmd-s15-bogus-carried"]
    assert len(_attempts15) == 1, _attempts15
    results.append((
        "slice2-fix15-blocked-write-set-rolled-back", "OK",
        "APPOINT_ROLE with a nonexistent carried companion "
        "version finalised BLOCKED and the half-finished write "
        "set was rolled back to the savepoint: zero new domain "
        "events, snapshots, registrations, intermediates, "
        "publication sets or command-ledger rows, and exactly "
        "one attempt row -- the caller's BLOCKED finalisation "
        "trio commits alone (fix batch 2 item 1)"))

    # -- domain 3: ADMIT_POOL (MAINLINE, direct ruling) ----------------------
    registry_version = sorted(
        store.fetch_rows("snapshot_version_registry",
                         {"snapshot_domain": "REGISTRY_LIVE_IDENTITY"}),
        key=lambda r: r["revision"])[-1]["snapshot_version"]
    qual_key = "000001.SZ|MAINLINE|cmd-test-ml-a|PATH_GENE"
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
            ("domain_id", "cmd-test-ml-a"),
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
    # Round-13 fix batch 7: the M09 candidate is a real fixed
    # asset in isolated storage (custodian-seeded here), its
    # handover guards all in the confirmable position, and the
    # payload digest is the production
    # fade_candidate_content_digest over that content -- the
    # old "a"*64 fixture digest is gone.
    _fade_asset_1 = {
        "asset_ref": "fade-r1-asset-1", "version_ref": "r1-v1",
        "entry_kind": "E3_FADE_R1",
        "mainline_id": "cmd-test-ml-a",
        "live_snapshot_version": registry_version,
        "scope_version": scope_a1,
        "direct_candidate_eligible": True,
        "required_next_step": "HANDOVER_R1_CANDIDATE_TO_AP_R11B",
        "formal_fade_confirmed": False,
        "live_exit_applied": False}
    _seed_fixed_asset(store, _fade_asset_1)
    out = chain(
        command_id="cmd-s2-fade", command_kind="CONFIRM_FADE",
        proposal_kwargs=system_proposal(
            "prop-s2-fade", "E3_FADE_R1", "M09", "4"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "4" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a1}},
        typed_payload=(
            ("fade_source_kind", "FORMAL"),
            ("mainline_id", "cmd-test-ml-a"),
            ("candidate_asset_ref", "fade-r1-asset-1"),
            ("candidate_version_ref", "r1-v1"),
            ("candidate_digest",
             fade_candidate_content_digest(_fade_asset_1)),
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
            ("domain_id", "cmd-test-ml-a"),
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
                                  "cmd-test-ml-a")
    out = chain(
        command_id="cmd-s2-exitlive", command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "6" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a1}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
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

    # Fix round 2 group 1: RESTART while the LIVE_EXITED_POOL_
    # PENDING of cmd-test-ml-a is still unreleased finalises BLOCKED
    # (Contract L88); the compliant restart below only becomes
    # possible after EXIT_POOL resolves the pending segments.
    out = chain(
        command_id="cmd-s2-restart-pending",
        command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-restart-pending", "PROPOSE_HISTORICAL_RESTART",
            "M08", "5", identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="cmd-test-ml-a"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "5" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a",
                "previous_identity_cycle_id": cycle_a1,
                "previous_exit_event_id": exit_event_id}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
            ("identity_cycle_id", "cmd-test-ml-a:cycle-2"),
            ("root_identity_refs", roots_a),
            ("member_root_ids", roots_a),
            ("member_stock_ids", stocks_a),
            ("evidence_refs", ("ev-restart-pending",))),
        target_identity_key="cmd-test-ml-a")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "RESTART_LIVE_EXITED_POOL_PENDING", out
    results.append(("slice2-restart-live-exited-pending-blocked",
                    "OK",
                    "RESTART finalised BLOCKED while an unreleased "
                    "LIVE_EXITED_POOL_PENDING exists for the "
                    "target (Contract L88)"))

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
            ("domain_id", "cmd-test-ml-a"),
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
    cycle_a2 = "cmd-test-ml-a:cycle-2"
    out = chain(
        command_id="cmd-s2-restart", command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-restart", "PROPOSE_HISTORICAL_RESTART", "M08", "7",
            identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="cmd-test-ml-a"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "7" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a",
                "previous_identity_cycle_id": cycle_a1,
                "previous_exit_event_id": exit_event_id}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
            ("identity_cycle_id", cycle_a2),
            ("root_identity_refs", roots_a),
            ("member_root_ids", roots_a),
            ("member_stock_ids", stocks_a),
            ("evidence_refs", ("ev-restart",))),
        target_identity_key="cmd-test-ml-a")
    assert out["state"] == "APPLIED", out
    results.append(("slice2-restart-applied", "OK",
                    "same-set restart applied with a new identity "
                    "cycle"))

    # -- domain 1: ANNOTATE (OBSERVATION) ---------------------------------------
    kwargs, mp2 = manual_proposal("ANNOTATE_MAINLINE", "prop-s2-annotate",
                                  "8", "cmd-test-ml-a")
    out = chain(
        command_id="cmd-s2-annotate", command_kind="ANNOTATE_MAINLINE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "8" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a2,
                "annotation_kind": "OBSERVATION"}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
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
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a2,
                "role_type": "FORMAL_LEADER",
                "previous_tenure_id": None}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("new_stock_id", "000002.SZ"),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-appoint2",))),
        business_date=date(2026, 12, 17))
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
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a2,
                "role_type": "FORMAL_LEADER",
                "target_tenure_id": tenure_id_2}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("old_role_record_id", tenure_id_2),
            ("new_stock_id", "000001.SZ"),
            ("prev_trading_day", "2026-12-17"),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-replace",))),
        business_date=date(2026, 12, 18))
    assert out["state"] == "APPLIED", out
    change_rows = [r for r in store.fetch_rows("domain_event_ledger", {})
                   if r["event_kind"] == "ROLE_CHANGE_EVENT"
                   and r["event_body"]["change_kind"] == "REPLACE"]
    new_tenure_id = change_rows[0]["event_body"]["new_role_record_id"]
    results.append(("slice2-replace-applied", "OK",
                    "leader replaced; old tenure valid_to is the "
                    "M01-calendar-verified prev_trading_day "
                    "2026-12-17 (payload self-report checked against "
                    "trade_calendar:SSE, fix round item 4); the "
                    "command business date was re-timed from "
                    "2026-12-21 to 2026-12-18 so it is not later "
                    "than the applied day (TM-03, fix batch 3)"))

    out = chain(
        command_id="cmd-s2-revoke", command_kind="REVOKE_ROLE",
        proposal_kwargs=system_proposal(
            "prop-s2-revoke", "ROLE_REVOCATION_REVIEW_PROPOSAL", "M10",
            "c"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "c" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a2,
                "role_type": "FORMAL_LEADER",
                "target_tenure_id": new_tenure_id}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
            ("role_type", "FORMAL_LEADER"),
            ("old_role_record_id", new_tenure_id),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-revoke",))),
        business_date=date(2026, 12, 18))
    assert out["state"] == "APPLIED", out
    results.append(("slice2-revoke-applied", "OK",
                    "leader tenure revoked (business date "
                    "re-timed from 2026-12-22 to 2026-12-18 so "
                    "it is not later than the applied day -- "
                    "TM-03, fix batch 3)"))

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
        business_date=date(2026, 12, 18),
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
        business_date=date(2026, 12, 18),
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
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a2,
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

    # Fix round 2 group 1: the BLOCKED finalisation above RELEASED
    # the first command's Root placeholder (SS10.4 / C5.5).  A
    # second ESTABLISH carrying the SAME Root set must therefore
    # pass the approval gate (no HELD_UB17 from the released
    # placeholder) and finalise BLOCKED under its own UB-18
    # verdict.  Without the release, approve() would raise
    # HELD_UB17 inside this chain and the probe would fail here.
    out = chain(
        command_id="cmd-s2-establish-held2",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-held2", "PROPOSE_NEW_MAINLINE", "M08", "6",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-b"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "6" * 64,
            "root_identity_refs": ("root-h1", "root-x")},
        typed_payload=(
            ("root_identity_refs", ("root-h1", "root-x")),
            ("member_root_ids", ("root-h1", "root-x")),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-b"),
            ("evidence_refs", ("ev-held2",))),
        target_identity_key="ml-b")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "ROOT_GRID_UB18_HELD", out
    results.append(("slice2-rootgrid-blocked-releases", "OK",
                    "the first BLOCKED command released its Root "
                    "placeholder; the same-set successor passed "
                    "approval and finalised BLOCKED under its own "
                    "UB-18 verdict (SS10.4 / C5.5)"))

    # Fix round 2 group 1: RESTART of the baseline void_duplicate
    # identity finalises BLOCKED (Contract L88 / UB-06).
    out = chain(
        command_id="cmd-s2-restart-void",
        command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-restart-void", "PROPOSE_HISTORICAL_RESTART",
            "M08", "7", identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="ml-void-1"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "7" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-void-1",
                "previous_identity_cycle_id": "ml-void-1:cycle-1",
                "previous_exit_event_id": "baseline:ml-void-1"}},
        typed_payload=(
            ("mainline_id", "ml-void-1"),
            ("identity_cycle_id", "ml-void-1:cycle-2"),
            ("root_identity_refs", ("root-v1",)),
            ("member_root_ids", ("root-v1",)),
            ("member_stock_ids", ("000001.SZ",)),
            ("evidence_refs", ("ev-restart-void",))),
        target_identity_key="ml-void-1")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "RESTART_VOID_DUPLICATE", out
    results.append(("slice2-restart-void-duplicate-blocked", "OK",
                    "RESTART of a void_duplicate identity "
                    "finalised BLOCKED (Contract L88 / UB-06)"))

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
                    ("mainline_id", "cmd-test-ml-a"),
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
                                  "prop-s2-annotate2", "3", "cmd-test-ml-a")
    out = chain(
        command_id="cmd-s2-annotate2", command_kind="ANNOTATE_MAINLINE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "3" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a1,
                "annotation_kind": "OBSERVATION"}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-a"),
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
                                   "prop-s2-annotate3", "9", "cmd-test-ml-a")
    prop_dup = svc.register_proposal(**kwargs)
    enq_dup = svc.enqueue(
        command_kind="ANNOTATE_MAINLINE",
        proposal_ref=prop_dup["registration_id"], proposal_version=1,
        proposal_digest="9" * 64, actor=builder,
        subject_key_parts={
            "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a2,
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
            ("domain_id", "cmd-test-ml-a"),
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
                    ("mainline_id", "cmd-test-ml-a"),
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
        draft_fields=_signed_fields(_fields(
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
            companion_expectations=_expectations(
                "ESTABLISH_MAINLINE", False, False)[0],
            target_identity_key="ml-b2")),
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
            "mainline_id": "cmd-test-ml-a", "identity_cycle_id": cycle_a2,
            "role_type": "FORMAL_LEADER",
            "previous_tenure_id": new_tenure_id})
    review_g = svc.submit_review(
        proposal_ref=prop_g["registration_id"], proposal_version=1,
        proposal_digest="3" * 64, decision="CONFIRMED",
        reviewer=analyst, evidence_refs=("ev-group",))
    _g_payload = (
        ("mainline_id", "cmd-test-ml-a"),
        ("role_type", "FORMAL_LEADER"),
        ("new_stock_id", "000001.SZ"),
        ("trading_calendar_ref", "trade_calendar:SSE"),
        ("evidence_refs", ("ev-group",)))
    svc.register_draft(
        draft_fields=_signed_fields(_fields(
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
            companion_expectations=_expectations(
                "APPOINT_ROLE", False, False)[0],
            business_date=date(2026, 12, 18))),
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
            ledger_as_of=_T1_LEDGER_AS_OF,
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
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-formal",
            domain_specs=domain_specs),
        "slice2-baselines-formal-refused", results,
        must_contain="formal-environment initialization is BLOCKED")

    # Fix round 2 group 3 negatives, each on its own fresh
    # environment binding: (a) records under a non-constructed
    # kind are refused; (b) a missing baseline_coverage is
    # refused, never defaulted to VERIFIED; (c) historical entry
    # Roots that diverge from the source-verified backing record
    # are refused.
    import copy as _copy

    def _neg_svc(tag):
        neg_binding = store.derive_environment_binding(
            "ISOLATED", f"{run_scope}-{tag}")
        neg_svc = CmdChainService(
            store, neg_binding, calendar_port=calendar_port,
            source_asset_port=_source_asset_port,
            fixed_asset_port=_fixed_asset_port)
        neg_scope = neg_binding.binding_digest
        neg_seed = {
            "allowed_formal_history_domains": (),
            "credential_binding_ref": f"cred-registrar-{tag}",
            "db_role_name": f"role_registrar-{tag}",
            "environment_scope": neg_scope,
            "identity_provider_ref": "isolated-probe-idp",
            "identity_registration_id": f"idir-seed-registrar-{tag}",
            "principal_id": f"registrar-{tag}",
            "principal_kind": "CMD_IDENTITY_REGISTRAR",
            "verified_at": datetime(2026, 12, 18,
                                     tzinfo=timezone.utc),
        }
        neg_row = dict(neg_seed)
        neg_row["allowed_formal_history_domains"] = []
        neg_row["registration_digest"] = digest_of(
            "TrustedIdentityRegistration", neg_seed)
        store.insert_row("trusted_identity_registration", neg_row)
        neg_builder = neg_svc.register_identity(
            principal_id="builder-1",
            principal_kind="CMD_DRAFT_BUILDER",
            environment_scope=neg_scope,
            db_role_name="role_builder-1",
            credential_binding_ref="cred-builder-1",
            identity_provider_ref="isolated-probe-idp",
            registrar={
                "principal_id": f"registrar-{tag}",
                "principal_kind": "CMD_IDENTITY_REGISTRAR",
                "identity_registration_id":
                    f"idir-seed-registrar-{tag}"})
        return neg_svc, neg_builder

    specs_a = _copy.deepcopy(domain_specs)
    specs_a["ACTIVE_POOL_T_MINUS_1"]["records"] = [{
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg-planted"}]
    _neg_a, _neg_builder_a = _neg_svc("neg-kind")
    _expect_error(
        lambda: _neg_a.register_initialization_baselines(
            actor=_neg_builder_a, run_scope=f"{run_scope}-neg-kind",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-kind",
            domain_specs=specs_a),
        "slice2-baselines-kind-records-refused", results,
        must_contain="baseline_records must be () for kind")
    specs_b = _copy.deepcopy(domain_specs)
    del specs_b["FORMAL_FADE_CMD"]["baseline_coverage"]
    _neg_b, _neg_builder_b = _neg_svc("neg-cov")
    _expect_error(
        lambda: _neg_b.register_initialization_baselines(
            actor=_neg_builder_b, run_scope=f"{run_scope}-neg-cov",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-cov",
            domain_specs=specs_b),
        "slice2-baselines-coverage-missing-refused", results,
        must_contain="never defaulted to")
    specs_c = _copy.deepcopy(domain_specs)
    specs_c["REGISTRY_LIVE_IDENTITY"]["historical_entries"][0][
        "canonical_member_root_ids"] = ["root-h1", "root-h9"]
    _neg_c, _neg_builder_c = _neg_svc("neg-roots")
    _expect_error(
        lambda: _neg_c.register_initialization_baselines(
            actor=_neg_builder_c, run_scope=f"{run_scope}-neg-roots",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-roots",
            domain_specs=specs_c),
        "slice2-baselines-roots-unverified-refused", results,
        must_contain="canonical_member_root_ids do not equal the")

    # Fix round 3 registration negatives (items 3 / 4 / 5),
    # each on its own fresh environment binding via _neg_svc.
    def _mk_fact(domain, object_key, object_id, record):
        return {
            "object_kind": record["record_kind"],
            "domain": domain,
            "object_key": tuple(object_key),
            "object_id": object_id,
            "typed_body": record,
            "body_digest": sha256_hex(canonical_encode(tuple(
                sorted((k, _spec_norm(v))
                       for k, v in record.items())))),
        }

    # (item 4) omission: the caller deletes one historical
    # identity from the records, the entries AND the reported
    # set in lockstep; the bound source asset still enumerates
    # it, so the bijection must now fire.
    specs_d = _copy.deepcopy(domain_specs)
    _reg_d = specs_d["REGISTRY_LIVE_IDENTITY"]
    _reg_d["records"] = [
        r for r in _reg_d["records"]
        if r["mainline_id"] != "ml-void-1"]
    _reg_d["historical_entries"] = [
        e for e in _reg_d["historical_entries"]
        if e["mainline_id"] != "ml-void-1"]
    # the caller's reported set stays COMPLETE (it still names
    # the omitted identity), so the refusal must come from the
    # bijection itself, not the reported-set comparison
    _reg_d["source_fact_bodies"] = [
        f for f in _reg_d["source_fact_bodies"]
        if f["object_id"] != "ml-void-1"]
    _neg_d, _neg_builder_d = _neg_svc("neg-omit")
    _expect_error(
        lambda: _neg_d.register_initialization_baselines(
            actor=_neg_builder_d, run_scope=f"{run_scope}-neg-omit",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-omit",
            domain_specs=specs_d),
        "slice2-baselines-source-omission-refused", results,
        must_contain="bijection")
    # (item 4) consistent tamper: entry roots and backing
    # record roots altered to the SAME wrong set; only the
    # source asset's attestation can catch it.
    specs_e = _copy.deepcopy(domain_specs)
    _reg_e = specs_e["REGISTRY_LIVE_IDENTITY"]
    _reg_e["historical_entries"][0][
        "canonical_member_root_ids"] = ["root-h1", "root-h9"]
    # Fix round 5 item 1.3: a Registry record no longer carries
    # roots to tamper with; the caller's consistent tamper now
    # rewrites the record's canonical_subject_key and rebuilds
    # its SourceFactBody -- everything the caller controls --
    # and only the source asset's attestation can still catch
    # the entry's wrong roots.
    _reg_e["records"][0]["canonical_subject_key"] = "root-h9"
    _reg_e["source_fact_bodies"][0] = _mk_fact(
        "REGISTRY_LIVE_IDENTITY", ("ml-hist-1",), "ml-hist-1",
        _reg_e["records"][0])
    _neg_e, _neg_builder_e = _neg_svc("neg-tamper")
    _expect_error(
        lambda: _neg_e.register_initialization_baselines(
            actor=_neg_builder_e,
            run_scope=f"{run_scope}-neg-tamper",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-tamper",
            domain_specs=specs_e),
        "slice2-baselines-consistent-tamper-refused", results,
        must_contain="do not equal the source-asset attested roots")
    # (item 3) entry void_duplicate + backing record confirmed:
    # refused at registration on the status pairing, before the
    # pair can slip a UB-06-barred identity past RESTART.
    specs_j = _copy.deepcopy(domain_specs)
    specs_j["REGISTRY_LIVE_IDENTITY"]["historical_entries"][0][
        "identity_status"] = "void_duplicate"
    _neg_j, _neg_builder_j = _neg_svc("neg-status")
    _expect_error(
        lambda: _neg_j.register_initialization_baselines(
            actor=_neg_builder_j,
            run_scope=f"{run_scope}-neg-status",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-status",
            domain_specs=specs_j),
        "slice2-baselines-status-divergence-refused", results,
        must_contain="identity_status does not equal the "
                     "identity_status of its backing baseline "
                     "record")
    # (item 5) DERIVED_SHARED_BASELINE claimed by a non-PRIOR
    # domain.
    specs_f = _copy.deepcopy(domain_specs)
    specs_f["FORMAL_FADE_CMD"]["kind"] = "DERIVED_SHARED_BASELINE"
    _neg_f, _neg_builder_f = _neg_svc("neg-derived")
    _expect_error(
        lambda: _neg_f.register_initialization_baselines(
            actor=_neg_builder_f,
            run_scope=f"{run_scope}-neg-derived",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-derived",
            domain_specs=specs_f),
        "slice2-baselines-derived-misuse-refused", results,
        must_contain="DERIVED_SHARED_BASELINE is reserved")
    # (item 5) UNKNOWN_INITIAL attesting its own coverage
    # VERIFIED.
    specs_g = _copy.deepcopy(domain_specs)
    specs_g["FORMAL_ANNOTATION"]["kind"] = "UNKNOWN_INITIAL"
    _neg_g, _neg_builder_g = _neg_svc("neg-unknown")
    _expect_error(
        lambda: _neg_g.register_initialization_baselines(
            actor=_neg_builder_g,
            run_scope=f"{run_scope}-neg-unknown",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-unknown",
            domain_specs=specs_g),
        "slice2-baselines-unknown-verified-refused", results,
        must_contain="may not attest coverage VERIFIED")
    # (item 5) LIVE_SCOPE SourceFactBody pairing dropped: the
    # per-domain pairing now runs for every domain, not only
    # REGISTRY.
    specs_h = _copy.deepcopy(domain_specs)
    specs_h["LIVE_SCOPE"]["source_fact_bodies"] = []
    _neg_h, _neg_builder_h = _neg_svc("neg-scopefacts")
    _expect_error(
        lambda: _neg_h.register_initialization_baselines(
            actor=_neg_builder_h,
            run_scope=f"{run_scope}-neg-scopefacts",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-scopefacts",
            domain_specs=specs_h),
        "slice2-baselines-scope-facts-refused", results,
        must_contain="LIVE_SCOPE source_fact_bodies must pair 1:1")
    # (item 5) multi-cycle fact folding: two non-Live records
    # of ONE mainline in different cycles share a fact key; a
    # duplicated cycle-0 fact must not attest the cycle-1
    # record -- body-exact multiset pairing refuses.
    _hist_c0 = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-hist-1",
        "canonical_subject_key": "root-h0",
        "identity_cycle_id": "ml-hist-1:cycle-0",
        "is_live": False,
        "identity_status": "confirmed",
        "valid_from": "2026-12-15",
        "valid_to": "2026-12-16",
        "current_scope_version": None,
    }
    _HIST_I_IDENTITIES = (
        {"mainline_id": "ml-hist-1",
         "identity_cycle_id": "ml-hist-1:cycle-1",
         "identity_status": "confirmed",
         "canonical_member_root_ids": ("root-h1", "root-h2")},
        {"mainline_id": "ml-hist-1",
         "identity_cycle_id": "ml-hist-1:cycle-0",
         "identity_status": "confirmed",
         "canonical_member_root_ids": ("root-h0",)},
    )
    seed_isolated_source_asset(
        store, "asset-hist-i", _HIST_I_IDENTITIES)
    _hist_i_digest = source_asset_content_digest(
        "asset-hist-i", _HIST_I_IDENTITIES)
    specs_i = _copy.deepcopy(domain_specs)
    _reg_i = specs_i["REGISTRY_LIVE_IDENTITY"]
    _reg_i["source_asset_refs"] = ("asset-hist-i",)
    _reg_i["source_digests"] = (_hist_i_digest,)
    _reg_i["records"] = [
        _registry_records[0], _hist_c0, _registry_records[1]]
    _reg_i["historical_entries"] = [{
        "mainline_id": "ml-hist-1",
        "identity_cycle_id": "ml-hist-1:cycle-1",
        "identity_status": "confirmed",
        "canonical_member_root_ids": ["root-h1", "root-h2"],
        "source_ref": "asset-hist-i",
        "source_digest": _hist_i_digest,
    }, {
        "mainline_id": "ml-hist-1",
        "identity_cycle_id": "ml-hist-1:cycle-0",
        "identity_status": "confirmed",
        "canonical_member_root_ids": ["root-h0"],
        "source_ref": "asset-hist-i",
        "source_digest": _hist_i_digest,
    }]
    _reg_i["source_enum_keys"] = [
        ("ml-hist-1", "ml-hist-1:cycle-1"),
        ("ml-hist-1", "ml-hist-1:cycle-0")]
    _reg_i["source_fact_bodies"] = [
        _mk_fact("REGISTRY_LIVE_IDENTITY", ("ml-hist-1",),
                 "ml-hist-1", _hist_c0),
        _mk_fact("REGISTRY_LIVE_IDENTITY", ("ml-hist-1",),
                 "ml-hist-1", _hist_c0),
        _mk_fact("REGISTRY_LIVE_IDENTITY", ("ml-base-live",),
                 "ml-base-live", _registry_records[1]),
    ]
    _neg_i, _neg_builder_i = _neg_svc("neg-folding")
    _expect_error(
        lambda: _neg_i.register_initialization_baselines(
            actor=_neg_builder_i,
            run_scope=f"{run_scope}-neg-folding",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-folding",
            domain_specs=specs_i),
        "slice2-baselines-fact-folding-refused", results,
        must_contain="REGISTRY_LIVE_IDENTITY source_fact_bodies "
                     "must pair 1:1")

    # Fix round 4 item 2 registration shape negatives, each on
    # its own fresh environment binding via _neg_svc: the
    # round-3 folding maps let every one of these record sets
    # register silently.
    # (a) two Live records of ONE mainline: records_by_key /
    # the reduction bucket folded them to one and the UB-17
    # Root-set check never saw the second Live identity.
    specs_k = _copy.deepcopy(domain_specs)
    _reg_k = specs_k["REGISTRY_LIVE_IDENTITY"]["records"]
    _live_k = next(r for r in _reg_k
                   if r.get("is_live") is True)
    _extra_k = _copy.deepcopy(_live_k)
    _extra_k["identity_cycle_id"] = (
        f"{_live_k['mainline_id']}:cycle-9")
    _extra_k["current_scope_version"] = (
        f"scope:{_live_k['mainline_id']}:"
        f"{_live_k['mainline_id']}:cycle-9:v1")
    _reg_k.append(_extra_k)
    _neg_k, _neg_builder_k = _neg_svc("neg-doublelive")
    _expect_error(
        lambda: _neg_k.register_initialization_baselines(
            actor=_neg_builder_k,
            run_scope=f"{run_scope}-neg-doublelive",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-doublelive",
            domain_specs=specs_k),
        "slice2-fix4-baselines-double-live-refused", results,
        must_contain="more than one Live record")
    # (b) is_live=None ghost record: pairs with no entry, yet
    # the old reduction still seeded it as the current body.
    specs_l = _copy.deepcopy(domain_specs)
    specs_l["REGISTRY_LIVE_IDENTITY"]["records"][0][
        "is_live"] = None
    _neg_l, _neg_builder_l = _neg_svc("neg-ghost")
    _expect_error(
        lambda: _neg_l.register_initialization_baselines(
            actor=_neg_builder_l,
            run_scope=f"{run_scope}-neg-ghost",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-ghost",
            domain_specs=specs_l),
        "slice2-fix4-baselines-ghost-record-refused", results,
        must_contain="is_live must be a bool")
    # (c) duplicate REGISTRY record key (same mainline+cycle
    # twice): the later copy overwrote the earlier in every
    # keyed structure.
    specs_m = _copy.deepcopy(domain_specs)
    specs_m["REGISTRY_LIVE_IDENTITY"]["records"].append(
        _copy.deepcopy(
            specs_m["REGISTRY_LIVE_IDENTITY"]["records"][0]))
    _neg_m, _neg_builder_m = _neg_svc("neg-dupreg")
    _expect_error(
        lambda: _neg_m.register_initialization_baselines(
            actor=_neg_builder_m,
            run_scope=f"{run_scope}-neg-dupreg",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-dupreg",
            domain_specs=specs_m),
        "slice2-fix4-baselines-duplicate-registry-key-refused",
        results, must_contain="duplicate record key")
    # (d) duplicate POOL record key (same segment_id twice).
    specs_n = _copy.deepcopy(domain_specs)
    # Fix round 5: the planted pair carries the full design
    # pool shape, so the refusal under test is the duplicate
    # record key itself, not the closed key set.
    _pool_dup = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg-dup",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "000001.SZ", "domain_type": "MAINLINE",
            "domain_id": "ml-base-live", "path_id": "PATH_GENE"},
        "entry_trade_date": "2026-12-16",
        "admitted_trade_date": "2026-12-16",
        "origin_attribution": "attr",
        "related_observation_ref": None,
        "scope_version_ref":
            "scope:ml-base-live:ml-base-live:cycle-1:v1",
        "identity_cycle_id": "ml-base-live:cycle-1",
        "registry_identity_ref": "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    specs_n["ACTIVE_POOL_T_MINUS_1"] = {
        "kind": "CONSTRUCTED_RECORDS",
        "records": [_pool_dup, dict(_pool_dup)],
        "source_asset_refs": ("asset-pool-1",),
        "source_digests": (_asset_digest("asset-pool-1"),),
        "baseline_coverage": _COVERAGE,
    }
    _neg_n, _neg_builder_n = _neg_svc("neg-duppool")
    _expect_error(
        lambda: _neg_n.register_initialization_baselines(
            actor=_neg_builder_n,
            run_scope=f"{run_scope}-neg-duppool",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-duppool",
            domain_specs=specs_n),
        "slice2-fix4-baselines-duplicate-pool-key-refused",
        results, must_contain="duplicate record key")
    # (e) record_kind in the wrong domain: a REGISTRY_RECORD
    # inside the LIVE_SCOPE baseline.
    specs_o = _copy.deepcopy(domain_specs)
    specs_o["LIVE_SCOPE"]["records"].append({
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-hist-1",
        "identity_cycle_id": "ml-hist-1:cycle-1",
        "is_live": False,
    })
    _neg_o, _neg_builder_o = _neg_svc("neg-kindomain")
    _expect_error(
        lambda: _neg_o.register_initialization_baselines(
            actor=_neg_builder_o,
            run_scope=f"{run_scope}-neg-kindomain",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-kindomain",
            domain_specs=specs_o),
        "slice2-fix4-baselines-kind-domain-mismatch-refused",
        results, must_contain="does not belong to this domain")
    # (f) duplicate source_asset_refs: the ref/digest pairing
    # must be a bijection.
    specs_p = _copy.deepcopy(domain_specs)
    specs_p["FORMAL_FADE_CMD"]["source_asset_refs"] = (
        "asset-fade-1", "asset-fade-1")
    specs_p["FORMAL_FADE_CMD"]["source_digests"] = (
        _asset_digest("asset-fade-1"),
        _asset_digest("asset-fade-1"))
    _neg_p, _neg_builder_p = _neg_svc("neg-duprefs")
    _expect_error(
        lambda: _neg_p.register_initialization_baselines(
            actor=_neg_builder_p,
            run_scope=f"{run_scope}-neg-duprefs",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-duprefs",
            domain_specs=specs_p),
        "slice2-fix4-baselines-duplicate-source-refs-refused",
        results, must_contain="source_asset_refs carry duplicates")

    # Fix round 5 item 1.5 / R3 registration negatives: the
    # per-kind closed key sets, the Scope source-field guards,
    # the QualificationKey internal closed set and the one-shot
    # spec normalisation, each on its own fresh environment.
    # (a) a legacy-shape Registry record (member_root_ids +
    # business_effective_date, no canonical_subject_key /
    # valid_from / valid_to) is refused on the closed key set.
    specs_r = _copy.deepcopy(domain_specs)
    specs_r["REGISTRY_LIVE_IDENTITY"]["records"][0] = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-hist-1",
        "identity_cycle_id": "ml-hist-1:cycle-1",
        "is_live": False,
        "identity_status": "confirmed",
        "current_scope_version":
            "scope:ml-hist-1:ml-hist-1:cycle-1:v1",
        "member_root_ids": ["root-h1", "root-h2"],
        "business_effective_date": "2026-12-17",
    }
    _neg_r, _neg_builder_r = _neg_svc("neg-oldshape")
    _expect_error(
        lambda: _neg_r.register_initialization_baselines(
            actor=_neg_builder_r,
            run_scope=f"{run_scope}-neg-oldshape",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-oldshape",
            domain_specs=specs_r),
        "slice2-fix5-baselines-legacy-registry-shape-refused",
        results, must_contain="does not equal the design "
                              "closed set")
    # (b) a Scope record missing one source field is refused
    # on the same closed set.
    specs_s = _copy.deepcopy(domain_specs)
    del specs_s["LIVE_SCOPE"]["records"][0]["source_digest"]
    _neg_s, _neg_builder_s = _neg_svc("neg-scopefield")
    _expect_error(
        lambda: _neg_s.register_initialization_baselines(
            actor=_neg_builder_s,
            run_scope=f"{run_scope}-neg-scopefield",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-scopefield",
            domain_specs=specs_s),
        "slice2-fix5-baselines-scope-source-field-refused",
        results, must_contain="does not equal the design "
                              "closed set")
    # (c) a Scope record whose source_version_ref is the
    # implicit token 'latest' is refused field by field.
    specs_t = _copy.deepcopy(domain_specs)
    specs_t["LIVE_SCOPE"]["records"][0][
        "source_version_ref"] = "latest"
    _neg_t, _neg_builder_t = _neg_svc("neg-latest")
    _expect_error(
        lambda: _neg_t.register_initialization_baselines(
            actor=_neg_builder_t,
            run_scope=f"{run_scope}-neg-latest",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-latest",
            domain_specs=specs_t),
        "slice2-fix5-baselines-scope-latest-refused", results,
        must_contain="'latest' is forbidden")
    # (d) a flat-shape pool record (the four key fields spread
    # over the body) is refused on the closed set.
    _pool_flat = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg-flat",
        "previous_qualification_segment_id": None,
        "stock_id": "000001.SZ", "domain_type": "MAINLINE",
        "domain_id": "ml-base-live", "path_id": "PATH_GENE",
        "entry_trade_date": "2026-12-17",
        "admitted_trade_date": "2026-12-17",
        "origin_attribution": "attr",
        "related_observation_ref": None,
        "scope_version_ref":
            "scope:ml-base-live:ml-base-live:cycle-1:v1",
        "identity_cycle_id": "ml-base-live:cycle-1",
        "registry_identity_ref": "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    specs_u = _copy.deepcopy(domain_specs)
    specs_u["ACTIVE_POOL_T_MINUS_1"] = {
        "kind": "CONSTRUCTED_RECORDS", "records": [_pool_flat],
        "source_asset_refs": ("asset-pool-1",),
        "source_digests": (_asset_digest("asset-pool-1"),),
        "baseline_coverage": _COVERAGE,
    }
    _neg_u, _neg_builder_u = _neg_svc("neg-poolflat")
    _expect_error(
        lambda: _neg_u.register_initialization_baselines(
            actor=_neg_builder_u,
            run_scope=f"{run_scope}-neg-poolflat",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-poolflat",
            domain_specs=specs_u),
        "slice2-fix5-baselines-pool-flat-shape-refused",
        results, must_contain="does not equal the design "
                              "closed set")
    # (e) a qualification_key carrying a fifth field is refused
    # on the internal four-field closed set.
    _pool_key5 = dict(_pool_flat)
    del _pool_key5["stock_id"], _pool_key5["domain_type"]
    del _pool_key5["domain_id"], _pool_key5["path_id"]
    _pool_key5["qualification_segment_id"] = "qseg-key5"
    _pool_key5["qualification_key"] = {
        "stock_id": "000001.SZ", "domain_type": "MAINLINE",
        "domain_id": "ml-base-live", "path_id": "PATH_GENE",
        "surplus_field": "x"}
    specs_v = _copy.deepcopy(domain_specs)
    specs_v["ACTIVE_POOL_T_MINUS_1"] = {
        "kind": "CONSTRUCTED_RECORDS", "records": [_pool_key5],
        "source_asset_refs": ("asset-pool-1",),
        "source_digests": (_asset_digest("asset-pool-1"),),
        "baseline_coverage": _COVERAGE,
    }
    _neg_v, _neg_builder_v = _neg_svc("neg-poolkey5")
    _expect_error(
        lambda: _neg_v.register_initialization_baselines(
            actor=_neg_builder_v,
            run_scope=f"{run_scope}-neg-poolkey5",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-poolkey5",
            domain_specs=specs_v),
        "slice2-fix5-baselines-pool-key-closed-set-refused",
        results, must_contain="exactly the four fields")
    # (f) R3 positive: REGISTRY records supplied as a generator
    # are materialised once and the persisted baseline carries
    # exactly the validated records (the round-4 shape validated
    # the generator's contents and persisted the exhausted
    # empty set).
    specs_q = _copy.deepcopy(domain_specs)
    specs_q["REGISTRY_LIVE_IDENTITY"]["records"] = (
        r for r in specs_q["REGISTRY_LIVE_IDENTITY"]["records"])
    _neg_q, _neg_builder_q = _neg_svc("neg-gen")
    _rows_q = _neg_q.register_initialization_baselines(
        actor=_neg_builder_q, run_scope=f"{run_scope}-neg-gen",
        trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
        initialization_manifest_id="init-manifest-neg-gen",
        domain_specs=specs_q)
    _reg_row_q = next(
        r for r in _rows_q
        if r["snapshot_domain"] == "REGISTRY_LIVE_IDENTITY")
    assert len(_reg_row_q["baseline_payload"][
        "baseline_records"]) == 3, _reg_row_q
    results.append(("slice2-fix5-baselines-generator-materialised",
                    "OK", "generator-supplied REGISTRY records "
                    "materialised once; the persisted baseline "
                    "carries the validated 3 records"))

    # Fix round 6 registration negatives (items 1 / 7 / 8):
    # the canonical-membership legs of five-point checks 1
    # and 3, the duplicate-QualificationKey refusal and the
    # is_effective registration requirement, each on its own
    # fresh environment via _neg_svc.
    # (a) backing record canonical root-z against the attested
    # roots (root-h1, root-h2): refused at five-point check 1.
    specs_w = _copy.deepcopy(domain_specs)
    _reg_w = specs_w["REGISTRY_LIVE_IDENTITY"]
    assert _reg_w["records"][0]["mainline_id"] == "ml-hist-1"
    _reg_w["records"][0]["canonical_subject_key"] = "root-z"
    _reg_w["source_fact_bodies"][0] = _mk_fact(
        "REGISTRY_LIVE_IDENTITY", ("ml-hist-1",), "ml-hist-1",
        _reg_w["records"][0])
    _neg_w, _neg_builder_w = _neg_svc("neg-backingcanon")
    _expect_error(
        lambda: _neg_w.register_initialization_baselines(
            actor=_neg_builder_w,
            run_scope=f"{run_scope}-neg-backingcanon",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-backingcanon",
            domain_specs=specs_w),
        "slice2-fix6-baselines-backing-canonical-refused",
        results, must_contain="not a member of the attested")
    # (b) Live record canonical root-z against its paired
    # Scope roots (root-bl1, root-bl2): refused at check 3.
    specs_y = _copy.deepcopy(domain_specs)
    _reg_y = specs_y["REGISTRY_LIVE_IDENTITY"]
    assert _reg_y["records"][1]["mainline_id"] == "ml-base-live"
    assert _reg_y["records"][1]["is_live"] is True
    _reg_y["records"][1]["canonical_subject_key"] = "root-z"
    _reg_y["source_fact_bodies"][1] = _mk_fact(
        "REGISTRY_LIVE_IDENTITY", ("ml-base-live",),
        "ml-base-live", _reg_y["records"][1])
    _neg_y, _neg_builder_y = _neg_svc("neg-livecanon")
    _expect_error(
        lambda: _neg_y.register_initialization_baselines(
            actor=_neg_builder_y,
            run_scope=f"{run_scope}-neg-livecanon",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-livecanon",
            domain_specs=specs_y),
        "slice2-fix6-baselines-live-canonical-refused",
        results, must_contain="not a member of its paired Scope")
    # (c) two baseline pool records carrying the same
    # QualificationKey under different segment ids: refused
    # at the shape check (item 7).
    _pool_q6a = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg6-dup-a",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "000001.SZ", "domain_type": "MAINLINE",
            "domain_id": "ml-base-live", "path_id": "PATH_GENE"},
        "entry_trade_date": "2026-12-16",
        "admitted_trade_date": "2026-12-16",
        "origin_attribution": "attr",
        "related_observation_ref": None,
        "scope_version_ref":
            "scope:ml-base-live:ml-base-live:cycle-1:v1",
        "identity_cycle_id": "ml-base-live:cycle-1",
        "registry_identity_ref": "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    _pool_q6b = dict(
        _pool_q6a, qualification_segment_id="qseg6-dup-b")
    specs_z = _copy.deepcopy(domain_specs)
    specs_z["ACTIVE_POOL_T_MINUS_1"] = {
        "kind": "CONSTRUCTED_RECORDS",
        "records": [_pool_q6a, _pool_q6b],
        "source_asset_refs": ("asset-pool-1",),
        "source_digests": (_asset_digest("asset-pool-1"),),
        "baseline_coverage": _COVERAGE,
    }
    _neg_z, _neg_builder_z = _neg_svc("neg-dupqkey")
    _expect_error(
        lambda: _neg_z.register_initialization_baselines(
            actor=_neg_builder_z,
            run_scope=f"{run_scope}-neg-dupqkey",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-dupqkey",
            domain_specs=specs_z),
        "slice2-fix6-baselines-duplicate-qkey-refused",
        results, must_contain="same qualification_key")
    # (d) a baseline pool record with is_effective False:
    # refused at registration (item 8; the registrar-side
    # choice of the review's either/or).
    _pool_q6c = dict(
        _pool_q6a, qualification_segment_id="qseg6-off",
        is_effective=False)
    specs_z2 = _copy.deepcopy(domain_specs)
    specs_z2["ACTIVE_POOL_T_MINUS_1"] = {
        "kind": "CONSTRUCTED_RECORDS",
        "records": [_pool_q6c],
        "source_asset_refs": ("asset-pool-1",),
        "source_digests": (_asset_digest("asset-pool-1"),),
        "baseline_coverage": _COVERAGE,
    }
    _neg_z2, _neg_builder_z2 = _neg_svc("neg-noteffective")
    _expect_error(
        lambda: _neg_z2.register_initialization_baselines(
            actor=_neg_builder_z2,
            run_scope=f"{run_scope}-neg-noteffective",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-noteffective",
            domain_specs=specs_z2),
        "slice2-fix6-baselines-pool-not-effective-refused",
        results, must_contain="is_effective")

    # Fix round 4 item 3: the three source-port fail-closed
    # legs have production code (round 3 item 4) but no probe
    # regression steps; each leg now has one, so a later
    # refactor cannot silently remove the gate.
    # Fix round 13 item 4 (S2-03): the two broken-port legs
    # below run the SAME formal read-only adapter over real
    # isolated source storage in two auxiliary schemas -- one
    # where the bound asset was never stored (unresolvable) and
    # one where it was stored with a different enumeration
    # (digest mismatch).  The round-4 lambda ports were test
    # doubles and are gone.
    store_np = CmdLedgerStore(schema=f"{schema}np")
    if store_np.schema_exists():
        raise SchemaExistsError(
            f"schema {schema}np already exists; the slice-2 "
            "probe refuses to rerun over preserved evidence")
    store_np.create_schema_and_tables()
    create_isolated_source_asset_storage(store_np)
    _port_unresolvable = build_isolated_source_asset_port(store_np)
    store_dm = CmdLedgerStore(schema=f"{schema}dm")
    if store_dm.schema_exists():
        raise SchemaExistsError(
            f"schema {schema}dm already exists; the slice-2 "
            "probe refuses to rerun over preserved evidence")
    store_dm.create_schema_and_tables()
    create_isolated_source_asset_storage(store_dm)
    seed_isolated_source_asset(store_dm, hist_ref, (
        {"mainline_id": "ml-other-1",
         "identity_cycle_id": "ml-other-1:cycle-1",
         "identity_status": "confirmed",
         "canonical_member_root_ids": ("root-o1",)},))
    _port_digest_mismatch = build_isolated_source_asset_port(
        store_dm)

    def _neg_svc_port(tag, port):
        neg_binding = store.derive_environment_binding(
            "ISOLATED", f"{run_scope}-{tag}")
        if port == "absent":
            neg_svc = CmdChainService(
                store, neg_binding, calendar_port=calendar_port,
                fixed_asset_port=_fixed_asset_port)
        else:
            neg_svc = CmdChainService(
                store, neg_binding, calendar_port=calendar_port,
                source_asset_port=port,
                fixed_asset_port=_fixed_asset_port)
        neg_scope = neg_binding.binding_digest
        neg_seed = {
            "allowed_formal_history_domains": (),
            "credential_binding_ref": f"cred-registrar-{tag}",
            "db_role_name": f"role_registrar-{tag}",
            "environment_scope": neg_scope,
            "identity_provider_ref": "isolated-probe-idp",
            "identity_registration_id": f"idir-seed-registrar-{tag}",
            "principal_id": f"registrar-{tag}",
            "principal_kind": "CMD_IDENTITY_REGISTRAR",
            "verified_at": datetime(2026, 12, 18,
                                     tzinfo=timezone.utc),
        }
        neg_row = dict(neg_seed)
        neg_row["allowed_formal_history_domains"] = []
        neg_row["registration_digest"] = digest_of(
            "TrustedIdentityRegistration", neg_seed)
        store.insert_row("trusted_identity_registration", neg_row)
        neg_builder = neg_svc.register_identity(
            principal_id="builder-1",
            principal_kind="CMD_DRAFT_BUILDER",
            environment_scope=neg_scope,
            db_role_name="role_builder-1",
            credential_binding_ref="cred-builder-1",
            identity_provider_ref="isolated-probe-idp",
            registrar={
                "principal_id": f"registrar-{tag}",
                "principal_kind": "CMD_IDENTITY_REGISTRAR",
                "identity_registration_id":
                    f"idir-seed-registrar-{tag}"})
        return neg_svc, neg_builder, neg_binding

    # (a) no port bound to the service at all.
    _neg_q, _neg_builder_q, _binding_q = _neg_svc_port(
        "neg-noport", "absent")
    _expect_error(
        lambda: _neg_q.register_initialization_baselines(
            actor=_neg_builder_q,
            run_scope=f"{run_scope}-neg-noport",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id="init-manifest-neg-noport",
            domain_specs=_copy.deepcopy(domain_specs)),
        "slice2-fix4-baselines-no-port-refused", results,
        must_contain="no source-asset enumeration port is bound")
    assert store.fetch_rows(
        "initialization_baseline",
        {"environment_binding_digest":
         _binding_q.binding_digest}) == []
    # (b) the port cannot resolve the bound asset.
    _neg_r, _neg_builder_r, _binding_r = _neg_svc_port(
        "neg-unresolvable", _port_unresolvable)
    _expect_error(
        lambda: _neg_r.register_initialization_baselines(
            actor=_neg_builder_r,
            run_scope=f"{run_scope}-neg-unresolvable",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id=
            "init-manifest-neg-unresolvable",
            domain_specs=_copy.deepcopy(domain_specs)),
        "slice2-fix4-baselines-port-unresolvable-refused",
        results,
        must_contain="cannot be resolved through the "
                     "enumeration port")
    assert store.fetch_rows(
        "initialization_baseline",
        {"environment_binding_digest":
         _binding_r.binding_digest}) == []
    # (c) the resolved asset's content does not recompute to
    # the bound digest (empty enumeration vs the real one).
    _neg_s, _neg_builder_s, _binding_s = _neg_svc_port(
        "neg-portdigest", _port_digest_mismatch)
    _expect_error(
        lambda: _neg_s.register_initialization_baselines(
            actor=_neg_builder_s,
            run_scope=f"{run_scope}-neg-portdigest",
            trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
            initialization_manifest_id=
            "init-manifest-neg-portdigest",
            domain_specs=_copy.deepcopy(domain_specs)),
        "slice2-fix4-baselines-port-digest-mismatch-refused",
        results,
        must_contain="does not recompute to the bound "
                     "source_digest")
    assert store.fetch_rows(
        "initialization_baseline",
        {"environment_binding_digest":
         _binding_s.binding_digest}) == []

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

    # -- round-13 residual fix batch 4 (7882421478 item 5),
    # post-tally, placed BEFORE the batch-3 attestation step
    # below (that step tampers the stored baseline attestation
    # and must stay last among producing steps): the TM-03
    # entry guard, pinned end to end.  A command whose
    # business_effective_date lies after the transaction's
    # applied local date is a TM-03 violation and finalises
    # BLOCKED at the write-set entry with
    # FUTURE_BUSINESS_EFFECTIVE_DATE, before any derivation,
    # reduction or planning runs.  The batch-3 registry text
    # claimed this pin existed; it did not -- deleting the
    # entry guard turns THIS step red (verified by mutation
    # during batch 4).  A BLOCKED command writes no ledger /
    # publication / readback rows, so the tallies above are
    # unaffected.
    out = chain(
        command_id="cmd-s2-fix17-future-date",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-fix17", "PROPOSE_NEW_MAINLINE", "M08", "f",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-f17"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "f" * 64,
            "root_identity_refs": ("root-f17",)},
        typed_payload=(
            ("root_identity_refs", ("root-f17",)),
            ("member_root_ids", ("root-f17",)),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-f17"),
            ("evidence_refs", ("ev-fix17",))),
        business_date=date(2027, 6, 1),
        target_identity_key="ml-f17")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "FUTURE_BUSINESS_EFFECTIVE_DATE", out
    results.append((
        "slice2-fix17-tm03-future-business-date-blocked", "OK",
        "an ESTABLISH command with business_effective_date "
        "2027-06-01, after the applied local date, finalises "
        "BLOCKED with FUTURE_BUSINESS_EFFECTIVE_DATE at the "
        "TM-03 write-set entry guard (7882421478 item 5)"))

    # -- round-13 residual fix batch 3 (7881341400 item 1),
    # post-tally: this step runs BEFORE the group-5 NULL-guard
    # plant below (a registry row v998-nnd with no envelope),
    # after which the chain() expectations helper can no
    # longer read the registry; a BLOCKED command writes no
    # command_ledger / publication / readback rows, so the
    # tallies above are unaffected:
    # the COMMAND production leg validates the baseline
    # coverage attestation exactly like the INITIALIZATION
    # leg.  Tamper the REGISTRY baseline's stored attestation
    # down to the bare status string (a raw UPDATE on this
    # probe's own isolated schema, disclosed here): the
    # baseline still REPORTS VERIFIED, so the pre-fix command
    # leg -- which read only the bare status string and
    # minted its own envelope source ref -- APPLIES the
    # command, while the fixed leg refuses the unbound
    # attestation and the command finalises BLOCKED.  Placed
    # last: nothing after this step produces on the main
    # environment.
    from psycopg2.extras import Json as _Json16
    _base16 = store.fetch_one(
        "initialization_baseline",
        {"environment_binding_digest": binding.binding_digest,
         "snapshot_domain": "REGISTRY_LIVE_IDENTITY"})
    assert _base16 is not None
    _payload16 = dict(_base16["baseline_payload"])
    _payload16["baseline_coverage"] = {
        "coverage_enumeration": {"enumeration_status": "VERIFIED"}}
    with store._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE {store._table("initialization_baseline")} '
                "SET baseline_payload = %s "
                "WHERE baseline_id = %s",
                (_Json16(_payload16), _base16["baseline_id"]))
    out = chain(
        command_id="cmd-s2-fix16-establish",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal(
            "prop-s2-fix16", "PROPOSE_NEW_MAINLINE", "M08", "f",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-f16"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "f" * 64,
            "root_identity_refs": ("root-f16",)},
        typed_payload=(
            ("root_identity_refs", ("root-f16",)),
            ("member_root_ids", ("root-f16",)),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-f16"),
            ("evidence_refs", ("ev-fix16",))),
        target_identity_key="ml-f16")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "BASELINE_COVERAGE_ATTESTATION_INVALID", out
    results.append((
        "slice2-fix16-command-attestation-bound", "OK",
        "a baseline attestation stripped to the bare VERIFIED "
        "status string (no bound ref / key set / digest) "
        "finalises the next COMMAND production BLOCKED with "
        "BASELINE_COVERAGE_ATTESTATION_INVALID: the command "
        "leg validates the attestation binding exactly like "
        "the initialization leg and carries the attested ref "
        "into the envelope (7881341400 item 1)"))


    # -- fix round 2 catch-red steps (post-tally; raw writes on
    # this probe's own isolated schema, disclosed here) -----------
    # Group 4: tamper one persisted event body; the readback
    # verification (the same _build_readback_records the post-
    # commit producer runs) must turn BLOCKED through the
    # full-reduction preview divergence -- for a LEDGER_ONLY
    # command and for a SNAPSHOT command alike.
    from engines.cmd_engine.write_set import _build_readback_records

    def _tamper_event_body(command_id, field, value):
        from psycopg2.extras import Json as _Json
        rows = store.fetch_rows(
            "domain_event_ledger", {"command_id": command_id})
        assert rows, command_id
        victim = rows[0]
        body = dict(victim["event_body"])
        body[field] = value
        with store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store._table("domain_event_ledger")} '
                    "SET event_body = %s "
                    "WHERE domain_event_id = %s",
                    (_Json(body), victim["domain_event_id"]))

    admit_receipt = store.fetch_one(
        "applied_command_receipt", {"command_id": "cmd-s2-admit"})
    _tamper_event_body("cmd-s2-admit", "origin_attribution",
                       "attr-TAMPERED")
    records = _build_readback_records(
        svc, outcome={"receipt_id": admit_receipt["receipt_id"]})
    assert records and all(
        r["readback_status"] == "BLOCKED" for r in records), records
    assert any("REDUCTION_PREVIEW_DIVERGENCE" in str(
        r.get("diagnostics")) for r in records), records
    est_receipt = store.fetch_one(
        "applied_command_receipt",
        {"command_id": "cmd-s2-establish"})
    _tamper_event_body("cmd-s2-establish", "member_root_ids",
                       ["root-a1", "root-TAMPERED"])
    records = _build_readback_records(
        svc, outcome={"receipt_id": est_receipt["receipt_id"]})
    assert records and all(
        r["readback_status"] == "BLOCKED" for r in records), records
    assert any("REDUCTION_PREVIEW_DIVERGENCE" in str(
        r.get("diagnostics")) for r in records), records
    results.append(("slice2-readback-event-tamper-blocked", "OK",
                    "event-body tamper turns both readback shapes "
                    "BLOCKED via the full-reduction preview "
                    "divergence against the receipt expectation "
                    "(AC-06)"))

    # Group 5: duplicate inserts through the NULL key columns are
    # refused by the COALESCE-expression unique indexes (PG 14 has
    # no NULLS NOT DISTINCT).
    from source_adapters.market.cmd_postgres import (
        CmdUniqueViolation)

    def _expect_unique_violation(table, row, label):
        try:
            store.insert_row(table, row)
        except CmdUniqueViolation:
            return
        raise AssertionError(
            f"{label}: duplicate insert was not refused")

    _now = datetime(2026, 12, 19, tzinfo=timezone.utc)
    readback_row = {
        "readback_id": "rbk-nnd-1", "command_id": "cmd-nnd",
        "environment_binding_digest": scope,
        "readback_kind": "LEDGER_ONLY_READBACK",
        "snapshot_domain": None, "result_set_ref": "pubset-nnd",
        "readback_status": "FAILED",
        "verified_ledger_event_refs": [],
        "reduction_preview_digest": None, "cmd_applied_at": _now,
        "readback_payload": {}, "readback_digest": "0" * 64}
    store.insert_row("post_commit_readback_record", readback_row)
    _expect_unique_violation(
        "post_commit_readback_record",
        {**readback_row, "readback_id": "rbk-nnd-2"},
        "readback NULL snapshot_domain duplicate")
    # Fix round 3 item 7: result_set_ref NULL was the missed
    # leg of the round-2 closure -- two rows with
    # result_set_ref NULL in one environment must also collide
    # (COALESCE sentinel under the new index name).
    null_ref_row = {**readback_row, "readback_id": "rbk-nnd-3",
                    "result_set_ref": None}
    store.insert_row("post_commit_readback_record", null_ref_row)
    _expect_unique_violation(
        "post_commit_readback_record",
        {**null_ref_row, "readback_id": "rbk-nnd-4"},
        "readback NULL result_set_ref duplicate")
    results.append(("slice2-readback-resultset-null-guard", "OK",
                    "duplicate inserts with result_set_ref NULL "
                    "are refused (COALESCE sentinel, new index "
                    "name)"))
    registry_row = {
        "environment_binding_digest": scope,
        "snapshot_domain": "REGISTRY_LIVE_IDENTITY",
        "snapshot_version": "REGISTRY_LIVE_IDENTITY:v998-nnd",
        "revision": 998, "content_digest": None,
        "trade_date": None, "snapshot_as_of_basis": None,
        "companion_refs": None, "registration_digest": "0" * 64}
    store.insert_row("snapshot_version_registry", registry_row)
    _expect_unique_violation(
        "snapshot_version_registry",
        {**registry_row,
         "snapshot_version": "REGISTRY_LIVE_IDENTITY:v999-nnd"},
        "registry NULL trade_date/basis duplicate")
    projection_row = {
        "projection_id": "proj-nnd-1",
        "environment_binding_digest": scope,
        "qualification_segment_id": "qseg-nnd-1",
        "qualification_key": None, "stock_id": "000001.SZ",
        "domain_type": "MAINLINE", "domain_id": "cmd-test-ml-a",
        "path_id": "PATH_GENE", "identity_cycle_id": None,
        "scope_version_ref": None,
        "entry_trade_date": date(2026, 12, 18),
        "segment_payload": {}, "last_maintenance_ref": None,
        "projected_at": _now, "projection_digest": "0" * 64}
    store.insert_row("active_pool_segment_projection",
                     projection_row)
    _expect_unique_violation(
        "active_pool_segment_projection",
        {**projection_row, "projection_id": "proj-nnd-2",
         "qualification_segment_id": "qseg-nnd-2"},
        "projection NULL qualification_key duplicate")
    results.append(("slice2-unique-index-null-guard", "OK",
                    "duplicate inserts through NULL key columns "
                    "are refused on readback / registry / "
                    "projection (COALESCE unique indexes)"))
    # -- fix round 3: item 2 evidence (main environment) -----
    # The persisted FADE_CONFIRMED_NOT_EXITED registration
    # carries the full design field set; the spec/planner
    # binding over the full planner body is what the APPLIED
    # fade command above already proved (the registration row's
    # environment_binding_digest column is the persisted form
    # of the body's environment_binding field).
    _fade_regs = store.fetch_rows(
        "intermediate_state_registration",
        {"state_kind": "FADE_CONFIRMED_NOT_EXITED"})
    assert len(_fade_regs) == 1, _fade_regs
    _reg_row = _fade_regs[0]
    _design_fields = {
        "intermediate_state_id", "environment_binding_digest",
        "state_kind", "mainline_id", "identity_cycle_id",
        "affected_consumer_scopes", "lineage_root_command_ref",
        "origin_command_ref", "origin_correction_command_ref",
        "related_event_refs", "release_condition", "created_at",
        "registration_digest"}
    assert _design_fields <= set(_reg_row), set(_reg_row)
    # Fix round 4 item 4: the round-3 version of this step
    # asserted only the field-NAME set above.  The assertion is
    # now value-by-value: the persisted registration ROW is
    # compared against the persisted INTERMEDIATE_STATE_
    # REGISTRATION ledger EVENT BODY of the same fade, field for
    # field, anchored to the independently known fade facts, and
    # the registration_digest must recompute from the row.
    def _body_of(row):
        body = row["event_body"]
        return dict(body) if isinstance(body, list) else body

    _reg_events = [
        r for r in store.fetch_rows("domain_event_ledger", {})
        if r["event_kind"] == "INTERMEDIATE_STATE_REGISTRATION"
        and _body_of(r).get("state_kind") ==
        "FADE_CONFIRMED_NOT_EXITED"]
    assert len(_reg_events) == 1, _reg_events
    _reg_body = _body_of(_reg_events[0])
    assert _reg_row["intermediate_state_id"] == \
        _reg_body["intermediate_state_id"]
    assert _reg_row["environment_binding_digest"] == \
        _reg_body["environment_binding"] == scope
    assert _reg_row["state_kind"] == _reg_body["state_kind"]
    assert _reg_row["mainline_id"] == \
        _reg_body["mainline_id"] == "cmd-test-ml-a"
    assert _reg_row["identity_cycle_id"] == \
        _reg_body["identity_cycle_id"] == cycle_a1
    assert _reg_row["affected_consumer_scopes"] == \
        _reg_body["affected_consumer_scopes"]
    assert [s["domain"] for s in
            _reg_row["affected_consumer_scopes"]] == [
                "REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE",
                "PRIOR_ROLE_T_MINUS_1", "SAME_DAY_ROLE_AS_OF_T",
                "ACTIVE_POOL_T_MINUS_1"]
    assert _reg_row["lineage_root_command_ref"] == \
        _reg_body["lineage_root_command_ref"] == "cmd-s2-fade"
    assert _reg_row["origin_command_ref"] == \
        _reg_body["origin_command_ref"] == "cmd-s2-fade"
    assert _reg_row["origin_correction_command_ref"] is None
    assert _reg_body["origin_correction_command_ref"] is None
    _fade_body = _body_of([
        r for r in store.fetch_rows("domain_event_ledger", {})
        if r["event_kind"] == "FADE_CONFIRMATION_EVENT"][0])
    assert _reg_row["related_event_refs"] == \
        _reg_body["related_event_refs"] == \
        [_fade_body["fade_event_id"]]
    assert _reg_row["release_condition"] == \
        _reg_body["release_condition"] == "EXIT_LIVE_APPLIED"
    assert _reg_row["created_at"] == datetime.fromisoformat(
        _reg_body["created_at"])
    assert _reg_row["registration_digest"] == \
        _reg_body["registration_digest"]
    from engines.cmd_engine.write_set import _tuplify as _tup4
    _reg_recomputed = sha256_hex(canonical_encode(_tup4({
        k: _reg_row[k] for k in (
            "intermediate_state_id",
            "environment_binding_digest", "state_kind",
            "mainline_id", "identity_cycle_id",
            "affected_consumer_scopes",
            "lineage_root_command_ref", "origin_command_ref",
            "origin_correction_command_ref",
            "related_event_refs", "release_condition",
            "created_at")})))
    assert _reg_recomputed == _reg_row["registration_digest"], \
        (_reg_recomputed, _reg_row["registration_digest"])
    results.append(("slice2-intermediate-full-fields", "OK",
                    "persisted intermediate registration row "
                    "matches its ledger event body value-by-value "
                    "on all 13 planner fields (ids, binding, "
                    "consumer scopes, lineage / origin refs, "
                    "related fade event, release condition, "
                    "created_at, digest), anchored to the known "
                    "fade facts; registration_digest recomputes "
                    "from the row itself"))

    # =====================================================================
    # Fix round 3 dedicated environment (own schema): items 1,
    # 3, 5e end-to-end and the item 6 tamper legs.  Everything
    # below runs against store3 / svc3 only; the main
    # environment's tallies above are untouched.
    # =====================================================================
    store3 = CmdLedgerStore(schema=f"{schema}3")
    if store3.schema_exists():
        raise SchemaExistsError(
            f"schema {schema}3 already exists; the slice-2 "
            "probe refuses to rerun over preserved evidence")
    store3.create_schema_and_tables()
    binding3 = store3.derive_environment_binding(
        "ISOLATED", f"{run_scope}-fix3")
    _HIST3_IDENTITIES = _HIST_IDENTITIES + (
        {"mainline_id": "ml-z",
         "identity_cycle_id": "ml-z:cycle-1",
         "identity_status": "confirmed",
         "canonical_member_root_ids": ("root-z1",)},)
    create_isolated_source_asset_storage(store3)
    seed_isolated_source_asset(store3, hist_ref, _HIST_IDENTITIES)
    seed_isolated_source_asset(
        store3, "asset-hist-i", _HIST_I_IDENTITIES)
    seed_isolated_source_asset(
        store3, "asset-hist-3", _HIST3_IDENTITIES)
    _source_asset_port3 = build_isolated_source_asset_port(store3)

    create_isolated_fixed_asset_storage(store3)
    svc3 = CmdChainService(
        store3, binding3, calendar_port=calendar_port,
        source_asset_port=_source_asset_port3,
        fixed_asset_port=build_isolated_fixed_asset_port(store3))
    scope3 = binding3.binding_digest
    _hist3_digest = source_asset_content_digest(
        "asset-hist-3", _HIST3_IDENTITIES)
    seed3_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-registrar-3",
        "db_role_name": "role_registrar-3",
        "environment_scope": scope3,
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": "idir-seed-registrar-3",
        "principal_id": "registrar-3",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    }
    seed3_row = dict(seed3_fields)
    seed3_row["allowed_formal_history_domains"] = []
    seed3_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", seed3_fields)
    store3.insert_row("trusted_identity_registration", seed3_row)
    registrar3 = {"principal_id": "registrar-3",
                  "principal_kind": "CMD_IDENTITY_REGISTRAR",
                  "identity_registration_id": "idir-seed-registrar-3"}

    def ident3(pid, kind):
        return svc3.register_identity(
            principal_id=pid, principal_kind=kind,
            environment_scope=scope3, db_role_name=f"role_{pid}",
            credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp",
            registrar=registrar3)

    producer3 = ident3("producer-3", "SYSTEM_PROPOSAL_PRODUCER")
    manual3 = ident3("manual-3", "MANUAL_PROPOSER")
    builder3 = ident3("builder-3", "CMD_DRAFT_BUILDER")
    analyst3 = ident3("analyst-3", "ANALYST_REVIEWER")
    approver3 = ident3("approver-3", "OWNER_APPROVER")
    executor3 = ident3("executor-3", "CMD_EXECUTOR")
    auditor3 = ident3("auditor-3", "CMD_FAILURE_AUDITOR")

    specs3 = _copy.deepcopy(domain_specs)
    _z_live = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-z",
        "canonical_subject_key": "root-z1",
        "identity_cycle_id": "ml-z:cycle-2",
        "is_live": True,
        "identity_status": "confirmed",
        "valid_from": "2026-12-17",
        "valid_to": None,
        "current_scope_version": "scope:ml-z:ml-z:cycle-2:v1",
    }
    _z_hist = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "ml-z",
        "canonical_subject_key": "root-z1",
        "identity_cycle_id": "ml-z:cycle-1",
        "is_live": False,
        "identity_status": "confirmed",
        "valid_from": "2026-12-15",
        "valid_to": "2026-12-16",
        "current_scope_version": None,
    }
    _reg3 = specs3["REGISTRY_LIVE_IDENTITY"]
    # Item 5e trap: the Live record is listed BEFORE the
    # non-Live record of the same mainline; list-order seeding
    # would reduce ml-z to its exited cycle.
    _reg3["records"] = [_z_live, _z_hist] + _reg3["records"]
    _reg3["source_asset_refs"] = ("asset-hist-3",)
    _reg3["source_digests"] = (_hist3_digest,)
    for _e in _reg3["historical_entries"]:
        _e["source_ref"] = "asset-hist-3"
        _e["source_digest"] = _hist3_digest
    _reg3["historical_entries"].append({
        "mainline_id": "ml-z",
        "identity_cycle_id": "ml-z:cycle-1",
        "identity_status": "confirmed",
        "canonical_member_root_ids": ["root-z1"],
        "source_ref": "asset-hist-3",
        "source_digest": _hist3_digest,
    })
    _reg3["source_enum_keys"] = [
        ("ml-hist-1", "ml-hist-1:cycle-1"),
        ("ml-void-1", "ml-void-1:cycle-1"),
        ("ml-z", "ml-z:cycle-1")]
    _reg3["source_fact_bodies"] = [
        _mk_fact("REGISTRY_LIVE_IDENTITY", (r["mainline_id"],),
                 r["mainline_id"], r)
        for r in _reg3["records"]]
    _z_scope = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": "ml-z",
        "identity_cycle_id": "ml-z:cycle-2",
        "scope_version": "scope:ml-z:ml-z:cycle-2:v1",
        "member_root_ids": ["root-z1"],
        "member_stock_ids": ["000111.SZ", "600999.SH"],
        "scope_members_verified": True,
        "member_overrides": [],
        "source_asset_ref": "asset-scope-3",
        "source_version_ref": "v1",
        "source_digest": _asset_digest("asset-scope-3"),
        "source_as_of": "2026-12-17T00:00:00+00:00",
        "source_cutoff_at": "2026-12-17T23:59:59+00:00",
        "root_member_mapping_ref": "asset-scope-3:mapping",
        "valid_from": "2026-12-17",
        "valid_to": None,
    }
    specs3["LIVE_SCOPE"]["records"] = (
        specs3["LIVE_SCOPE"]["records"] + [_z_scope])
    specs3["LIVE_SCOPE"]["source_fact_bodies"] = [
        _mk_fact("LIVE_SCOPE", (r["mainline_id"],),
                 r["scope_version"], r)
        for r in specs3["LIVE_SCOPE"]["records"]]
    # Item 1 trap: segment_id order (aaa < zzz) and stock-key
    # order (000111 < 600999) disagree.
    _seg_aaa = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg3-aaa",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "600999.SH", "domain_type": "MAINLINE",
            "domain_id": "ml-z", "path_id": "PATH_GENE"},
        "entry_trade_date": "2026-12-16",
        "admitted_trade_date": "2026-12-16",
        "origin_attribution": "attr-fix3-aaa",
        "related_observation_ref": None,
        "scope_version_ref": "scope:ml-z:ml-z:cycle-2:v1",
        "identity_cycle_id": "ml-z:cycle-2",
        "registry_identity_ref":
            "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    _seg_zzz = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg3-zzz",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "000111.SZ", "domain_type": "MAINLINE",
            "domain_id": "ml-z", "path_id": "PATH_GENE"},
        "entry_trade_date": "2026-12-16",
        "admitted_trade_date": "2026-12-16",
        "origin_attribution": "attr-fix3-zzz",
        "related_observation_ref": None,
        "scope_version_ref": "scope:ml-z:ml-z:cycle-2:v1",
        "identity_cycle_id": "ml-z:cycle-2",
        "registry_identity_ref":
            "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    specs3["ACTIVE_POOL_T_MINUS_1"] = {
        "kind": "CONSTRUCTED_RECORDS",
        "records": [_seg_aaa, _seg_zzz],
        "source_asset_refs": ("asset-pool-3",),
        "source_digests": (_asset_digest("asset-pool-3"),),
        "baseline_coverage": _COVERAGE,
        "source_fact_bodies": [
            _mk_fact("ACTIVE_POOL_T_MINUS_1",
                     (r["qualification_key"]["stock_id"],
                      r["qualification_key"]["domain_type"],
                      r["qualification_key"]["domain_id"],
                      r["qualification_key"]["path_id"]),
                     r["qualification_segment_id"], r)
            for r in (_seg_aaa, _seg_zzz)],
    }
    _bind_baseline_scope_assets(store3, specs3)
    _attest_specs(specs3, "2026-12-17")
    baselines3 = svc3.register_initialization_baselines(
        actor=builder3, run_scope=f"{run_scope}-fix3",
        trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
        initialization_manifest_id="init-manifest-fix3",
        domain_specs=specs3)
    assert len(baselines3) == 7
    results.append(("slice2-fix3-baselines", "OK",
                    "dedicated fix3 environment initialized "
                    "(ml-z Live-first baseline, two pool "
                    "segments with reversed orders)"))

    def _latest_version3(domain):
        rows = store3.fetch_rows(
            "snapshot_version_registry", {"snapshot_domain": domain})
        if not rows:
            return None, None
        row = sorted(rows, key=lambda r: r["revision"])[-1]
        env_row = store3.fetch_one(
            "formal_history_snapshot",
            {"snapshot_domain": domain,
             "snapshot_version": row["snapshot_version"]})
        return row["snapshot_version"], env_row["snapshot"][
            "trade_date"]

    def _expectations3(command_kind, fade_pool_exit, non_fade_pool):
        row54 = derive_section54_row(
            command_kind, exit_pool_fade_reason=fade_pool_exit,
            exit_live_non_fade_with_active_pool=non_fade_pool)
        expectations = []
        for domain in row54.produced_snapshot_domains:
            parent, _td = _latest_version3(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "PRODUCED_IN_TRANSACTION", "APPLIED_LOCAL_DATE",
                None, None, parent, "SAME_LEDGER_AS_OF"))
        for domain in row54.carried_companion_domains:
            version, trade_date = _latest_version3(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "CARRIED_VERSION", "EXPLICIT_DATE",
                trade_date, version, None,
                "CARRIED_PRIOR_WATERMARK"))
        return tuple(expectations), row54

    def _signed_fields3(fields):
        fields["expected_effect_specs"] = spec_signature(
            fields["command_kind"], fields["typed_payload"],
            business_effective_date=fields[
                "business_effective_date"],
            derivation_context=svc3._derivation_context(fields))
        _inc, _exc = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        fields["draft_digest"] = digest_of(
            "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in _inc})
        return fields

    def chain3(*, command_id, command_kind, proposal_kwargs,
               enqueue_kwargs, typed_payload,
               business_date=date(2026, 12, 18),
               direct_ruling=False, fade_pool_exit=False,
               non_fade_pool=False,
               target_identity_key="mainline-probe-1"):
        typed_payload = _with_scope_defaults(
            command_kind, typed_payload, store=store3)
        prop = svc3.register_proposal(**proposal_kwargs)
        enq = svc3.enqueue(
            command_kind=command_kind,
            proposal_ref=prop["registration_id"], actor=builder3,
            **enqueue_kwargs)
        review_ref = None
        if not direct_ruling:
            review = svc3.submit_review(
                proposal_ref=prop["registration_id"],
                proposal_version=proposal_kwargs["proposal_version"],
                proposal_digest=proposal_kwargs["proposal_digest"],
                decision="CONFIRMED", reviewer=analyst3,
                evidence_refs=(f"ev-{command_id}",))
            review_ref = review["review_id"]
        expectations, row54 = _expectations3(
            command_kind, fade_pool_exit, non_fade_pool)
        _draft = _fields(
            command_id=command_id, command_kind=command_kind,
            queue_version_id=enq["queue_version_id"],
            proposal_ref=prop["registration_id"],
            proposal_version=proposal_kwargs["proposal_version"],
            proposal_digest=proposal_kwargs["proposal_digest"],
            submitter=builder3, binding=binding3,
            target_domain=row54.target_domain,
            affected_domains=row54.affected_domains,
            review_ref=review_ref,
            typed_payload=typed_payload,
            companion_expectations=expectations,
            business_date=business_date,
            target_identity_key=target_identity_key)
        svc3.register_draft(
            draft_fields=_signed_fields3(_draft), builder=builder3)
        if direct_ruling:
            svc3.approve(
                command_id=command_id, owner=approver3,
                decision="APPROVED",
                review_mode="OWNER_DIRECT_RULING",
                direct_ruling_basis_refs=(f"basis-{command_id}",),
                direct_ruling_declaration="pool direct ruling")
        else:
            svc3.approve(command_id=command_id, owner=approver3,
                         decision="APPROVED")
        return svc3.execute(command_id=command_id,
                            executor=executor3, auditor=auditor3,
                            builder=builder3)

    def system_proposal3(pid, kind, module, digest_ch, **extra):
        kwargs = {
            "exact_key": ExactProposalKey(module, pid, "asset-v1"),
            "proposal_kind": kind, "proposal_source_kind": "SYSTEM",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": module, "producer": producer3,
        }
        kwargs.update(extra)
        return kwargs

    def manual_proposal3(command_kind, pid, digest_ch, subject_ref):
        mp = svc3.register_manual_proposal(
            command_kind=command_kind, proposer=manual3,
            physical_subject_ref=subject_ref,
            payload={"note": f"slice2-{pid}"},
            payload_digest=digest_ch * 64,
            evidence_refs=(f"ev-{pid}",))
        kwargs = {
            "exact_key": ExactProposalKey(
                "MANUAL_PROPOSER", pid, mp["manual_proposal_id"]),
            "proposal_kind": command_kind,
            "proposal_source_kind": "MANUAL",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": "MANUAL_PROPOSER",
            "producer": manual3,
            "target_identity_key": subject_ref,
        }
        return kwargs, mp

    # -- items 1 + 5e: multi-segment non-fade EXIT_LIVE -------
    kwargs, _mp = manual_proposal3(
        "EXIT_LIVE", "prop-f3-exitlive-z", "a", "ml-z")
    out = chain3(
        command_id="cmd-f3-exitlive-z", command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "a" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-z",
                "identity_cycle_id": "ml-z:cycle-2"}},
        typed_payload=(
            ("mainline_id", "ml-z"),
            ("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
            ("active_pool_segment_ids",
             ("qseg3-aaa", "qseg3-zzz")),
            ("evidence_refs", ("ev-f3-exitlive-z",))),
        non_fade_pool=True,
        target_identity_key="ml-z")
    assert out["state"] == "APPLIED", out
    _z_exits = [r for r in store3.fetch_rows(
        "domain_event_ledger", {})
        if r["event_kind"] == "POOL_EXIT_EVENT"]
    assert len(_z_exits) == 2, _z_exits
    assert store3.fetch_rows(
        "active_pool_segment_projection", {}) == []
    _z_exit_event_id = [r for r in store3.fetch_rows(
        "domain_event_ledger", {})
        if r["event_kind"] == "LIVE_EXIT_EVENT"][0]["event_body"][
            "live_exit_event_id"]
    results.append(("slice2-fix3-exitlive-multisegment", "OK",
                    "multi-segment non-fade EXIT_LIVE applied "
                    "with segment_id order reversed vs "
                    "stock-key order (key-paired binding), on a "
                    "baseline whose Live record precedes its "
                    "non-Live record (Live-last seeding)"))

    # -- item 3 negative: RESTART of a None-status identity
    # outside the cmd-test- namespace ---------------------------
    out = chain3(
        command_id="cmd-f3-establish-plain",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal3(
            "prop-f3-establish-plain", "PROPOSE_NEW_MAINLINE",
            "M08", "b", identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="ml-plain"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "b" * 64,
            "root_identity_refs": ("root-p1",)},
        typed_payload=(
            ("root_identity_refs", ("root-p1",)),
            ("member_root_ids", ("root-p1",)),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "ml-plain"),
            ("evidence_refs", ("ev-f3-establish-plain",))),
        target_identity_key="ml-plain")
    assert out["state"] == "APPLIED", out
    kwargs, _mp = manual_proposal3(
        "EXIT_LIVE", "prop-f3-exitlive-plain", "c", "ml-plain")
    out = chain3(
        command_id="cmd-f3-exitlive-plain",
        command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "c" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-plain",
                "identity_cycle_id": "ml-plain:cycle-1"}},
        typed_payload=(
            ("mainline_id", "ml-plain"),
            ("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
            ("active_pool_segment_ids", ()),
            ("evidence_refs", ("ev-f3-exitlive-plain",))),
        target_identity_key="ml-plain")
    assert out["state"] == "APPLIED", out
    _plain_exit_id = [r for r in store3.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f3-exitlive-plain"
        and r["event_kind"] == "LIVE_EXIT_EVENT"][0]["event_body"][
            "live_exit_event_id"]
    out = chain3(
        command_id="cmd-f3-restart-plain",
        command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal3(
            "prop-f3-restart-plain",
            "PROPOSE_HISTORICAL_RESTART", "M08", "d",
            identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="ml-plain"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "d" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-plain",
                "previous_identity_cycle_id": "ml-plain:cycle-1",
                "previous_exit_event_id": _plain_exit_id}},
        typed_payload=(
            ("mainline_id", "ml-plain"),
            ("identity_cycle_id", "ml-plain:cycle-2"),
            ("root_identity_refs", ("root-p1",)),
            ("member_root_ids", ("root-p1",)),
            ("member_stock_ids", stocks_a),
            ("evidence_refs", ("ev-f3-restart-plain",))),
        target_identity_key="ml-plain")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "RESTART_IDENTITY_NOT_CONFIRMED", out
    results.append(("slice2-fix3-restart-not-confirmed-blocked",
                    "OK",
                    "RESTART of a None-status non-cmd-test "
                    "identity finalised BLOCKED "
                    "(SS2.5.2 confirmed / cmd-test-None gate)"))

    # -- item 3 positive: RESTART of the confirmed ml-z keeps
    # identity_status confirmed --------------------------------
    out = chain3(
        command_id="cmd-f3-restart-z",
        command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal3(
            "prop-f3-restart-z", "PROPOSE_HISTORICAL_RESTART",
            "M08", "e",
            identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="ml-z"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "e" * 64,
            "subject_key_parts": {
                "mainline_id": "ml-z",
                "previous_identity_cycle_id": "ml-z:cycle-2",
                "previous_exit_event_id": _z_exit_event_id}},
        typed_payload=(
            ("mainline_id", "ml-z"),
            ("identity_cycle_id", "ml-z:cycle-3"),
            ("root_identity_refs", ("root-z1",)),
            ("member_root_ids", ("root-z1",)),
            ("member_stock_ids", ("000111.SZ", "600999.SH")),
            ("evidence_refs", ("ev-f3-restart-z",))),
        target_identity_key="ml-z")
    assert out["state"] == "APPLIED", out
    _z_restart_body = [r for r in store3.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f3-restart-z"
        and r["event_kind"] == "REGISTRY_RECORD"][0]["event_body"]
    assert _z_restart_body["identity_status"] == "confirmed", \
        _z_restart_body
    assert _z_restart_body["identity_cycle_id"] == "ml-z:cycle-3"
    results.append(("slice2-fix3-restart-confirmed-preserved",
                    "OK",
                    "RESTART of a confirmed baseline identity "
                    "applied; the new cycle's REGISTRY record "
                    "keeps identity_status confirmed (never "
                    "reset to None)"))

    # -- item 3 cmd-test exception: full lifecycle, status
    # stays None -------------------------------------------------
    out = chain3(
        command_id="cmd-f3-establish-t1",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal3(
            "prop-f3-establish-t1", "PROPOSE_NEW_MAINLINE",
            "M08", "f", identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-fix3-1"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "f" * 64,
            "root_identity_refs": ("root-t1",)},
        typed_payload=(
            ("root_identity_refs", ("root-t1",)),
            ("member_root_ids", ("root-t1",)),
            ("member_stock_ids", stocks_a),
            ("mainline_id", "cmd-test-fix3-1"),
            ("evidence_refs", ("ev-f3-establish-t1",))),
        target_identity_key="cmd-test-fix3-1")
    assert out["state"] == "APPLIED", out
    kwargs, _mp = manual_proposal3(
        "EXIT_LIVE", "prop-f3-exitlive-t1", "0", "cmd-test-fix3-1")
    out = chain3(
        command_id="cmd-f3-exitlive-t1", command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "0" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-fix3-1",
                "identity_cycle_id": "cmd-test-fix3-1:cycle-1"}},
        typed_payload=(
            ("mainline_id", "cmd-test-fix3-1"),
            ("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
            ("active_pool_segment_ids", ()),
            ("evidence_refs", ("ev-f3-exitlive-t1",))),
        target_identity_key="cmd-test-fix3-1")
    assert out["state"] == "APPLIED", out
    _t_exit_id = [r for r in store3.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f3-exitlive-t1"
        and r["event_kind"] == "LIVE_EXIT_EVENT"][0]["event_body"][
            "live_exit_event_id"]
    out = chain3(
        command_id="cmd-f3-restart-t1",
        command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal3(
            "prop-f3-restart-t1", "PROPOSE_HISTORICAL_RESTART",
            "M08", "1",
            identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="cmd-test-fix3-1"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "1" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-fix3-1",
                "previous_identity_cycle_id":
                    "cmd-test-fix3-1:cycle-1",
                "previous_exit_event_id": _t_exit_id}},
        typed_payload=(
            ("mainline_id", "cmd-test-fix3-1"),
            ("identity_cycle_id", "cmd-test-fix3-1:cycle-2"),
            ("root_identity_refs", ("root-t1",)),
            ("member_root_ids", ("root-t1",)),
            ("member_stock_ids", stocks_a),
            ("evidence_refs", ("ev-f3-restart-t1",))),
        target_identity_key="cmd-test-fix3-1")
    assert out["state"] == "APPLIED", out
    _t_body = [r for r in store3.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f3-restart-t1"
        and r["event_kind"] == "REGISTRY_RECORD"][0]["event_body"]
    assert _t_body["identity_status"] is None, _t_body
    results.append(("slice2-fix3-cmdtest-restart", "OK",
                    "isolated cmd-test- identity completed "
                    "ESTABLISH -> EXIT_LIVE -> RESTART in the "
                    "same ISOLATED environment; identity_status "
                    "stays None (no forged confirmed)"))

    # -- item 6: payload / envelope tampers (each isolated) ---
    from engines.cmd_engine.write_set import (
        _build_readback_records as _brr3)
    from psycopg2.extras import Json as _Json3
    _t_receipt = store3.fetch_one(
        "applied_command_receipt",
        {"command_id": "cmd-f3-restart-t1"})
    _records = _brr3(svc3, outcome={
        "receipt_id": _t_receipt["receipt_id"]})
    assert _records and all(
        r["readback_status"] == "VERIFIED"
        for r in _records), _records
    # (a) baseline payload tamper: rewrite a record inside
    # baseline_payload; the baseline_digest column is left
    # untouched.
    _base_row = store3.fetch_one(
        "initialization_baseline",
        {"snapshot_domain": "REGISTRY_LIVE_IDENTITY"})
    _orig_payload = _base_row["baseline_payload"]
    _payload = dict(_orig_payload)
    _tampered_records = [dict(r) for r in _payload[
        "baseline_records"]]
    _tampered_records[0] = {
        **_tampered_records[0],
        "member_root_ids": ["root-TAMPERED"]}
    _payload["baseline_records"] = _tampered_records
    with store3._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE {store3._table("initialization_baseline")} '
                "SET baseline_payload = %s WHERE baseline_id = %s",
                (_Json3(_payload), _base_row["baseline_id"]))
    _records = _brr3(svc3, outcome={
        "receipt_id": _t_receipt["receipt_id"]})
    assert _records and all(
        r["readback_status"] == "BLOCKED"
        for r in _records), _records
    assert any("REDUCTION_PREVIEW_DIVERGENCE" in str(
        r.get("diagnostics")) for r in _records), _records
    results.append(("slice2-fix3-baseline-tamper-blocked", "OK",
                    "baseline_payload tamper (digest column "
                    "untouched) turns readback BLOCKED via the "
                    "rebound reduction preview"))
    with store3._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE {store3._table("initialization_baseline")} '
                "SET baseline_payload = %s WHERE baseline_id = %s",
                (_Json3(_orig_payload), _base_row["baseline_id"]))
    # (b) envelope tamper: rewrite origin_kind inside one
    # persisted snapshot envelope; the content_digest column
    # is left untouched.
    _z_receipt = store3.fetch_one(
        "applied_command_receipt",
        {"command_id": "cmd-f3-exitlive-z"})
    _records = _brr3(svc3, outcome={
        "receipt_id": _z_receipt["receipt_id"]})
    assert _records and all(
        r["readback_status"] == "VERIFIED"
        for r in _records), _records
    _env_row = store3.fetch_one(
        "formal_history_snapshot",
        {"snapshot_domain": "REGISTRY_LIVE_IDENTITY",
         "snapshot_version": "REGISTRY_LIVE_IDENTITY:v1"})
    _envelope = dict(_env_row["snapshot"])
    _envelope["origin_kind"] = "TAMPERED"
    with store3._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE {store3._table("formal_history_snapshot")} '
                "SET snapshot = %s WHERE snapshot_domain = %s "
                "AND snapshot_version = %s",
                (_Json3(_envelope), "REGISTRY_LIVE_IDENTITY",
                 "REGISTRY_LIVE_IDENTITY:v1"))
    _records = _brr3(svc3, outcome={
        "receipt_id": _z_receipt["receipt_id"]})
    assert _records and all(
        r["readback_status"] == "BLOCKED"
        for r in _records), _records
    assert any("REDUCTION_PREVIEW_DIVERGENCE" in str(
        r.get("diagnostics")) for r in _records), _records
    results.append(("slice2-fix3-envelope-tamper-blocked", "OK",
                    "snapshot envelope tamper (content_digest "
                    "column untouched) turns readback BLOCKED "
                    "via the rebound reduction preview"))

    # =====================================================================
    # Fix round 4 dedicated environment (own schema): item 1
    # end-to-end.  Four mainlines carry TWO non-Live baseline
    # cycles each, listed in crossed orders; the current body
    # must be the NEWEST cycle by rule, never by list order:
    #   ml-mc-a  [cycle-2 void,      cycle-1 confirmed]
    #   ml-mc-b  [cycle-1 confirmed, cycle-2 void]
    #   ml-mc-c  [cycle-2 confirmed, cycle-1 confirmed]
    #   ml-mc-d  [cycle-1 confirmed, cycle-2 confirmed]
    # A RESTART of a/b must finalise BLOCKED (UB-06: the newest
    # cycle is void_duplicate); a RESTART of c/d must APPLY off
    # the newest (confirmed) cycle in both list orders.
    # =====================================================================
    store4 = CmdLedgerStore(schema=f"{schema}4")
    if store4.schema_exists():
        raise SchemaExistsError(
            f"schema {schema}4 already exists; the slice-2 "
            "probe refuses to rerun over preserved evidence")
    store4.create_schema_and_tables()
    binding4 = store4.derive_environment_binding(
        "ISOLATED", f"{run_scope}-fix4")
    _MC = {
        "ml-mc-a": ("void_duplicate", ("root-a1",)),
        "ml-mc-b": ("void_duplicate", ("root-b1",)),
        "ml-mc-c": ("confirmed", ("root-c1",)),
        "ml-mc-d": ("confirmed", ("root-d1",)),
    }
    _MC_ORDER = {
        "ml-mc-a": (2, 1), "ml-mc-b": (1, 2),
        "ml-mc-c": (2, 1), "ml-mc-d": (1, 2),
    }
    _MC_MAINLINES = ("ml-mc-a", "ml-mc-b", "ml-mc-c", "ml-mc-d")
    _HIST4_IDENTITIES = tuple(
        {"mainline_id": ml,
         "identity_cycle_id": f"{ml}:cycle-{n}",
         "identity_status": (
             _MC[ml][0] if n == 2 else "confirmed"),
         "canonical_member_root_ids": _MC[ml][1]}
        for ml in _MC_MAINLINES for n in (1, 2))
    create_isolated_source_asset_storage(store4)
    seed_isolated_source_asset(
        store4, "asset-hist-4", _HIST4_IDENTITIES)
    _source_asset_port4 = build_isolated_source_asset_port(store4)

    create_isolated_fixed_asset_storage(store4)
    svc4 = CmdChainService(
        store4, binding4, calendar_port=calendar_port,
        source_asset_port=_source_asset_port4,
        fixed_asset_port=build_isolated_fixed_asset_port(store4))
    scope4 = binding4.binding_digest
    _hist4_digest = source_asset_content_digest(
        "asset-hist-4", _HIST4_IDENTITIES)
    seed4_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-registrar-4",
        "db_role_name": "role_registrar-4",
        "environment_scope": scope4,
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": "idir-seed-registrar-4",
        "principal_id": "registrar-4",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    }
    seed4_row = dict(seed4_fields)
    seed4_row["allowed_formal_history_domains"] = []
    seed4_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", seed4_fields)
    store4.insert_row("trusted_identity_registration", seed4_row)
    registrar4 = {"principal_id": "registrar-4",
                  "principal_kind": "CMD_IDENTITY_REGISTRAR",
                  "identity_registration_id": "idir-seed-registrar-4"}

    def ident4(pid, kind):
        return svc4.register_identity(
            principal_id=pid, principal_kind=kind,
            environment_scope=scope4, db_role_name=f"role_{pid}",
            credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp",
            registrar=registrar4)

    producer4 = ident4("producer-4", "SYSTEM_PROPOSAL_PRODUCER")
    builder4 = ident4("builder-4", "CMD_DRAFT_BUILDER")
    analyst4 = ident4("analyst-4", "ANALYST_REVIEWER")
    approver4 = ident4("approver-4", "OWNER_APPROVER")
    executor4 = ident4("executor-4", "CMD_EXECUTOR")
    auditor4 = ident4("auditor-4", "CMD_FAILURE_AUDITOR")

    def _mc_record(ml, n):
        # Fix round 5 item 1: SS2.5.1 eight-field shape, as in
        # the main baseline fixtures.
        return {
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": ml,
            "canonical_subject_key": _MC[ml][1][0],
            "identity_cycle_id": f"{ml}:cycle-{n}",
            "is_live": False,
            "identity_status": (
                _MC[ml][0] if n == 2 else "confirmed"),
            "valid_from": (
                "2026-12-16" if n == 2 else "2026-12-15"),
            "valid_to": (
                "2026-12-17" if n == 2 else "2026-12-16"),
            "current_scope_version": None,
        }

    _records4 = [
        _mc_record(ml, n)
        for ml in _MC_MAINLINES for n in _MC_ORDER[ml]]
    _entries4 = [{
        "mainline_id": ident["mainline_id"],
        "identity_cycle_id": ident["identity_cycle_id"],
        "identity_status": ident["identity_status"],
        "canonical_member_root_ids":
            list(ident["canonical_member_root_ids"]),
        "source_ref": "asset-hist-4",
        "source_digest": _hist4_digest,
    } for ident in _HIST4_IDENTITIES]
    specs4 = {
        "REGISTRY_LIVE_IDENTITY": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": _records4,
            "source_asset_refs": ("asset-hist-4",),
            "source_digests": (_hist4_digest,),
            "historical_entries": _entries4,
            "source_enum_keys": [
                (ident["mainline_id"],
                 ident["identity_cycle_id"])
                for ident in _HIST4_IDENTITIES],
            "source_fact_bodies": [
                _mk_fact("REGISTRY_LIVE_IDENTITY",
                         (r["mainline_id"],), r["mainline_id"], r)
                for r in _records4],
            "baseline_coverage": _COVERAGE,
        },
        "LIVE_SCOPE": _empty_spec(ref="asset-scope-4"),
        "PRIOR_ROLE_T_MINUS_1": _copy.deepcopy(
            domain_specs["PRIOR_ROLE_T_MINUS_1"]),
        "SAME_DAY_ROLE_AS_OF_T": _copy.deepcopy(
            domain_specs["SAME_DAY_ROLE_AS_OF_T"]),
        "ACTIVE_POOL_T_MINUS_1": _empty_spec(ref="asset-pool-4"),
        "FORMAL_FADE_CMD": _empty_spec(ref="asset-fade-4"),
        "FORMAL_ANNOTATION": _empty_spec(ref="asset-annot-4"),
    }
    _bind_baseline_scope_assets(store4, specs4)
    _attest_specs(specs4, "2026-12-17")
    baselines4 = svc4.register_initialization_baselines(
        actor=builder4, run_scope=f"{run_scope}-fix4",
        trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
        initialization_manifest_id="init-manifest-fix4",
        domain_specs=specs4)
    assert len(baselines4) == 7
    results.append(("slice2-fix4-baselines", "OK",
                    "dedicated fix4 environment initialized "
                    "(four two-cycle mainlines, crossed record "
                    "list orders)"))

    def _latest_version4(domain):
        rows = store4.fetch_rows(
            "snapshot_version_registry", {"snapshot_domain": domain})
        if not rows:
            return None, None
        row = sorted(rows, key=lambda r: r["revision"])[-1]
        env_row = store4.fetch_one(
            "formal_history_snapshot",
            {"snapshot_domain": domain,
             "snapshot_version": row["snapshot_version"]})
        return row["snapshot_version"], env_row["snapshot"][
            "trade_date"]

    def _expectations4(command_kind, fade_pool_exit, non_fade_pool):
        row54 = derive_section54_row(
            command_kind, exit_pool_fade_reason=fade_pool_exit,
            exit_live_non_fade_with_active_pool=non_fade_pool)
        expectations = []
        for domain in row54.produced_snapshot_domains:
            parent, _td = _latest_version4(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "PRODUCED_IN_TRANSACTION", "APPLIED_LOCAL_DATE",
                None, None, parent, "SAME_LEDGER_AS_OF"))
        for domain in row54.carried_companion_domains:
            version, trade_date = _latest_version4(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "CARRIED_VERSION", "EXPLICIT_DATE",
                trade_date, version, None,
                "CARRIED_PRIOR_WATERMARK"))
        return tuple(expectations), row54

    def _signed_fields4(fields):
        fields["expected_effect_specs"] = spec_signature(
            fields["command_kind"], fields["typed_payload"],
            business_effective_date=fields[
                "business_effective_date"],
            derivation_context=svc4._derivation_context(fields))
        _inc, _exc = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        fields["draft_digest"] = digest_of(
            "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in _inc})
        return fields

    def chain4(*, command_id, command_kind, proposal_kwargs,
               enqueue_kwargs, typed_payload,
               business_date=date(2026, 12, 18),
               target_identity_key="mainline-probe-1"):
        typed_payload = _with_scope_defaults(
            command_kind, typed_payload, store=store4)
        prop = svc4.register_proposal(**proposal_kwargs)
        enq = svc4.enqueue(
            command_kind=command_kind,
            proposal_ref=prop["registration_id"], actor=builder4,
            **enqueue_kwargs)
        review = svc4.submit_review(
            proposal_ref=prop["registration_id"],
            proposal_version=proposal_kwargs["proposal_version"],
            proposal_digest=proposal_kwargs["proposal_digest"],
            decision="CONFIRMED", reviewer=analyst4,
            evidence_refs=(f"ev-{command_id}",))
        expectations, row54 = _expectations4(command_kind, False,
                                             False)
        _draft = _fields(
            command_id=command_id, command_kind=command_kind,
            queue_version_id=enq["queue_version_id"],
            proposal_ref=prop["registration_id"],
            proposal_version=proposal_kwargs["proposal_version"],
            proposal_digest=proposal_kwargs["proposal_digest"],
            submitter=builder4, binding=binding4,
            target_domain=row54.target_domain,
            affected_domains=row54.affected_domains,
            review_ref=review["review_id"],
            typed_payload=typed_payload,
            companion_expectations=expectations,
            business_date=business_date,
            target_identity_key=target_identity_key)
        svc4.register_draft(
            draft_fields=_signed_fields4(_draft), builder=builder4)
        svc4.approve(command_id=command_id, owner=approver4,
                     decision="APPROVED")
        return svc4.execute(command_id=command_id,
                            executor=executor4, auditor=auditor4,
                            builder=builder4)

    def system_proposal4(pid, kind, module, digest_ch, **extra):
        kwargs = {
            "exact_key": ExactProposalKey(module, pid, "asset-v1"),
            "proposal_kind": kind, "proposal_source_kind": "SYSTEM",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": module, "producer": producer4,
        }
        kwargs.update(extra)
        return kwargs

    def _restart4(ml, tag, digest_ch):
        roots = _MC[ml][1]
        return chain4(
            command_id=f"cmd-f4-restart-{tag}",
            command_kind="RESTART_MAINLINE",
            proposal_kwargs=system_proposal4(
                f"prop-f4-restart-{tag}",
                "PROPOSE_HISTORICAL_RESTART", "M08", digest_ch,
                identity_classification="HISTORICAL_RESTART",
                recommendation_action="PROPOSE_HISTORICAL_RESTART",
                target_identity_key=ml),
            enqueue_kwargs={
                "proposal_version": 1,
                "proposal_digest": digest_ch * 64,
                "subject_key_parts": {
                    "mainline_id": ml,
                    "previous_identity_cycle_id": f"{ml}:cycle-2",
                    "previous_exit_event_id": f"baseline:{ml}"}},
            typed_payload=(
                ("mainline_id", ml),
                ("identity_cycle_id", f"{ml}:cycle-3"),
                ("root_identity_refs", roots),
                ("member_root_ids", roots),
                ("member_stock_ids", ("000001.SZ",)),
                ("evidence_refs", (f"ev-f4-restart-{tag}",))),
            target_identity_key=ml)

    # Mira's round-3 counterexample, verbatim shape: records
    # [cycle-2 void_duplicate (new), cycle-1 confirmed (old)],
    # entries / records / source attestation consistent per
    # cycle.  The old selection reduced to cycle-1 confirmed
    # and every gate passed; the void identity was resurrected.
    out = _restart4("ml-mc-a", "a", "a")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "RESTART_VOID_DUPLICATE", out
    results.append(("slice2-fix4-restart-void-newest-blocked",
                    "OK",
                    "RESTART finalised BLOCKED (UB-06) where "
                    "the newest cycle is void_duplicate and the "
                    "void record is listed FIRST (Mira's "
                    "counterexample order)"))
    out = _restart4("ml-mc-b", "b", "b")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "RESTART_VOID_DUPLICATE", out
    results.append((
        "slice2-fix4-restart-void-newest-reversed-blocked", "OK",
        "same verdict with the record list reversed (confirmed "
        "listed first): the block is order-independent"))
    out = _restart4("ml-mc-c", "c", "c")
    assert out["state"] == "APPLIED", out
    _c_body = _body_of([
        r for r in store4.fetch_rows("domain_event_ledger", {})
        if r["command_id"] == "cmd-f4-restart-c"
        and r["event_kind"] == "REGISTRY_RECORD"][0])
    assert _c_body["identity_cycle_id"] == "ml-mc-c:cycle-3"
    assert _c_body["identity_status"] == "confirmed"
    results.append(("slice2-fix4-restart-confirmed-newest-applied",
                    "OK",
                    "RESTART applied off the newest confirmed "
                    "cycle with the newest record listed FIRST; "
                    "the new cycle keeps identity_status "
                    "confirmed"))
    out = _restart4("ml-mc-d", "d", "d")
    assert out["state"] == "APPLIED", out
    _d_body = _body_of([
        r for r in store4.fetch_rows("domain_event_ledger", {})
        if r["command_id"] == "cmd-f4-restart-d"
        and r["event_kind"] == "REGISTRY_RECORD"][0])
    assert _d_body["identity_cycle_id"] == "ml-mc-d:cycle-3"
    assert _d_body["identity_status"] == "confirmed"
    results.append((
        "slice2-fix4-restart-confirmed-newest-reversed-applied",
        "OK",
        "same application with the record list reversed "
        "(oldest listed first): the positive path is "
        "order-independent too"))

    # =====================================================================
    # Fix round 6 dedicated environment (own schema): items 2,
    # 3, 4 and 5 end-to-end.
    #   cmd-test-ml-p: baseline Live identity whose BASELINE
    #     pool segment qseg6-base is exited and re-admitted
    #     under the same QualificationKey (item 3: the derived
    #     previous segment must be the baseline segment).
    #   cmd-test-ml-q: established, live-exited, then its exit
    #     Registry body is tampered to canonical None; the
    #     RESTART must fail closed (item 2).
    #   cmd-test-ml-r: ESTABLISH with a whitespace-only
    #     source_asset_ref finalises BLOCKED (item 5).
    #   Item 4 closes the section: two persisted-body tampers
    #     driven straight at svc6._derivation_context.
    # =====================================================================
    store6 = CmdLedgerStore(schema=f"{schema}6")
    if store6.schema_exists():
        raise SchemaExistsError(
            f"schema {schema}6 already exists; the slice-2 "
            "probe refuses to rerun over preserved evidence")
    store6.create_schema_and_tables()
    binding6 = store6.derive_environment_binding(
        "ISOLATED", f"{run_scope}-fix6")
    create_isolated_source_asset_storage(store6)
    seed_isolated_source_asset(store6, "asset-hist-6", ())
    _source_asset_port6 = build_isolated_source_asset_port(store6)

    create_isolated_fixed_asset_storage(store6)
    svc6 = CmdChainService(
        store6, binding6, calendar_port=calendar_port,
        source_asset_port=_source_asset_port6,
        fixed_asset_port=build_isolated_fixed_asset_port(store6))
    scope6 = binding6.binding_digest
    seed6_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-registrar-6",
        "db_role_name": "role_registrar-6",
        "environment_scope": scope6,
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": "idir-seed-registrar-6",
        "principal_id": "registrar-6",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    }
    seed6_row = dict(seed6_fields)
    seed6_row["allowed_formal_history_domains"] = []
    seed6_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", seed6_fields)
    store6.insert_row("trusted_identity_registration", seed6_row)
    registrar6 = {"principal_id": "registrar-6",
                  "principal_kind": "CMD_IDENTITY_REGISTRAR",
                  "identity_registration_id": "idir-seed-registrar-6"}

    def ident6(pid, kind):
        return svc6.register_identity(
            principal_id=pid, principal_kind=kind,
            environment_scope=scope6, db_role_name=f"role_{pid}",
            credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp",
            registrar=registrar6)

    producer6 = ident6("producer-6", "SYSTEM_PROPOSAL_PRODUCER")
    manual6 = ident6("manual-6", "MANUAL_PROPOSER")
    builder6 = ident6("builder-6", "CMD_DRAFT_BUILDER")
    analyst6 = ident6("analyst-6", "ANALYST_REVIEWER")
    approver6 = ident6("approver-6", "OWNER_APPROVER")
    executor6 = ident6("executor-6", "CMD_EXECUTOR")
    auditor6 = ident6("auditor-6", "CMD_FAILURE_AUDITOR")

    _p_scope_version = "scope:cmd-test-ml-p:cmd-test-ml-p:cycle-1:v1"
    _p_live = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "cmd-test-ml-p",
        "canonical_subject_key": "root-p1",
        "identity_cycle_id": "cmd-test-ml-p:cycle-1",
        "is_live": True,
        "identity_status": "confirmed",
        "current_scope_version": _p_scope_version,
        "valid_from": "2026-12-17",
        "valid_to": None,
    }
    _p_scope = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": "cmd-test-ml-p",
        "identity_cycle_id": "cmd-test-ml-p:cycle-1",
        "scope_version": _p_scope_version,
        "member_root_ids": ["root-p1"],
        "member_stock_ids": ["000111.SZ", "600999.SH"],
        "scope_members_verified": True,
        "member_overrides": [],
        "source_asset_ref": "asset-scope-6",
        "source_version_ref": "v1",
        "source_digest": _asset_digest("asset-scope-6"),
        "source_as_of": "2026-12-17T00:00:00+00:00",
        "source_cutoff_at": "2026-12-17T23:59:59+00:00",
        "root_member_mapping_ref": "asset-scope-6:mapping",
        "valid_from": "2026-12-17",
        "valid_to": None,
    }
    _qkey6 = {"stock_id": "000111.SZ", "domain_type": "MAINLINE",
              "domain_id": "cmd-test-ml-p", "path_id": "PATH_GENE"}
    _seg6_base = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg6-base",
        "previous_qualification_segment_id": None,
        "qualification_key": dict(_qkey6),
        "entry_trade_date": "2026-12-16",
        "admitted_trade_date": "2026-12-16",
        "origin_attribution": "attr-fix6-base",
        "related_observation_ref": None,
        "scope_version_ref": _p_scope_version,
        "identity_cycle_id": "cmd-test-ml-p:cycle-1",
        "registry_identity_ref": "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    specs6 = {
        "REGISTRY_LIVE_IDENTITY": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [_p_live],
            "source_asset_refs": ("asset-hist-6",),
            "source_digests": (source_asset_content_digest(
                "asset-hist-6", ()),),
            "historical_entries": [],
            "source_enum_keys": [],
            "source_fact_bodies": [_mk_fact(
                "REGISTRY_LIVE_IDENTITY", ("cmd-test-ml-p",),
                "cmd-test-ml-p", _p_live)],
            "baseline_coverage": _COVERAGE,
        },
        "LIVE_SCOPE": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [_p_scope],
            "source_asset_refs": ("asset-scope-6",),
            "source_digests": (_asset_digest("asset-scope-6"),),
            "source_fact_bodies": [_mk_fact(
                "LIVE_SCOPE", ("cmd-test-ml-p",),
                _p_scope_version, _p_scope)],
            "baseline_coverage": _COVERAGE,
        },
        "PRIOR_ROLE_T_MINUS_1": _copy.deepcopy(
            domain_specs["PRIOR_ROLE_T_MINUS_1"]),
        "SAME_DAY_ROLE_AS_OF_T": _copy.deepcopy(
            domain_specs["SAME_DAY_ROLE_AS_OF_T"]),
        "ACTIVE_POOL_T_MINUS_1": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [_seg6_base],
            "source_asset_refs": ("asset-pool-6",),
            "source_digests": (_asset_digest("asset-pool-6"),),
            "source_fact_bodies": [_mk_fact(
                "ACTIVE_POOL_T_MINUS_1",
                ("000111.SZ", "MAINLINE", "cmd-test-ml-p",
                 "PATH_GENE"),
                "qseg6-base", _seg6_base)],
            "baseline_coverage": _COVERAGE,
        },
        "FORMAL_FADE_CMD": _empty_spec(ref="asset-fade-6"),
        "FORMAL_ANNOTATION": _empty_spec(ref="asset-annot-6"),
    }
    _bind_baseline_scope_assets(store6, specs6)
    _attest_specs(specs6, "2026-12-17")
    baselines6 = svc6.register_initialization_baselines(
        actor=builder6, run_scope=f"{run_scope}-fix6",
        trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
        initialization_manifest_id="init-manifest-fix6",
        domain_specs=specs6)
    assert len(baselines6) == 7
    results.append(("slice2-fix6-baselines", "OK",
                    "dedicated fix6 environment initialized "
                    "(baseline Live identity cmd-test-ml-p with "
                    "one baseline pool segment qseg6-base)"))

    def _latest_version6(domain):
        rows = store6.fetch_rows(
            "snapshot_version_registry", {"snapshot_domain": domain})
        if not rows:
            return None, None
        row = sorted(rows, key=lambda r: r["revision"])[-1]
        env_row = store6.fetch_one(
            "formal_history_snapshot",
            {"snapshot_domain": domain,
             "snapshot_version": row["snapshot_version"]})
        return row["snapshot_version"], env_row["snapshot"][
            "trade_date"]

    def _expectations6(command_kind, fade_pool_exit, non_fade_pool):
        row54 = derive_section54_row(
            command_kind, exit_pool_fade_reason=fade_pool_exit,
            exit_live_non_fade_with_active_pool=non_fade_pool)
        expectations = []
        for domain in row54.produced_snapshot_domains:
            parent, _td = _latest_version6(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "PRODUCED_IN_TRANSACTION", "APPLIED_LOCAL_DATE",
                None, None, parent, "SAME_LEDGER_AS_OF"))
        for domain in row54.carried_companion_domains:
            version, trade_date = _latest_version6(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "CARRIED_VERSION", "EXPLICIT_DATE",
                trade_date, version, None,
                "CARRIED_PRIOR_WATERMARK"))
        return tuple(expectations), row54

    def _signed_fields6(fields):
        fields["expected_effect_specs"] = spec_signature(
            fields["command_kind"], fields["typed_payload"],
            business_effective_date=fields[
                "business_effective_date"],
            derivation_context=svc6._derivation_context(fields))
        _inc, _exc = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        fields["draft_digest"] = digest_of(
            "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in _inc})
        return fields

    def chain6(*, command_id, command_kind, proposal_kwargs,
               enqueue_kwargs, typed_payload,
               business_date=date(2026, 12, 18),
               direct_ruling=False, non_fade_pool=False,
               target_identity_key="mainline-probe-1"):
        typed_payload = _with_scope_defaults(
            command_kind, typed_payload, store=store6)
        prop = svc6.register_proposal(**proposal_kwargs)
        enq = svc6.enqueue(
            command_kind=command_kind,
            proposal_ref=prop["registration_id"], actor=builder6,
            **enqueue_kwargs)
        review_ref = None
        if not direct_ruling:
            review = svc6.submit_review(
                proposal_ref=prop["registration_id"],
                proposal_version=proposal_kwargs["proposal_version"],
                proposal_digest=proposal_kwargs["proposal_digest"],
                decision="CONFIRMED", reviewer=analyst6,
                evidence_refs=(f"ev-{command_id}",))
            review_ref = review["review_id"]
        expectations, row54 = _expectations6(
            command_kind, False, non_fade_pool)
        _draft = _fields(
            command_id=command_id, command_kind=command_kind,
            queue_version_id=enq["queue_version_id"],
            proposal_ref=prop["registration_id"],
            proposal_version=proposal_kwargs["proposal_version"],
            proposal_digest=proposal_kwargs["proposal_digest"],
            submitter=builder6, binding=binding6,
            target_domain=row54.target_domain,
            affected_domains=row54.affected_domains,
            review_ref=review_ref,
            typed_payload=typed_payload,
            companion_expectations=expectations,
            business_date=business_date,
            target_identity_key=target_identity_key)
        svc6.register_draft(
            draft_fields=_signed_fields6(_draft), builder=builder6)
        if direct_ruling:
            svc6.approve(
                command_id=command_id, owner=approver6,
                decision="APPROVED",
                review_mode="OWNER_DIRECT_RULING",
                direct_ruling_basis_refs=(f"basis-{command_id}",),
                direct_ruling_declaration="pool direct ruling")
        else:
            svc6.approve(command_id=command_id, owner=approver6,
                         decision="APPROVED")
        return svc6.execute(command_id=command_id,
                            executor=executor6, auditor=auditor6,
                            builder=builder6)

    def system_proposal6(pid, kind, module, digest_ch, **extra):
        kwargs = {
            "exact_key": ExactProposalKey(module, pid, "asset-v1"),
            "proposal_kind": kind, "proposal_source_kind": "SYSTEM",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": module, "producer": producer6,
        }
        kwargs.update(extra)
        return kwargs

    def manual_proposal6(command_kind, pid, digest_ch, subject_ref):
        mp = svc6.register_manual_proposal(
            command_kind=command_kind, proposer=manual6,
            physical_subject_ref=subject_ref,
            payload={"note": f"slice2-{pid}"},
            payload_digest=digest_ch * 64,
            evidence_refs=(f"ev-{pid}",))
        kwargs = {
            "exact_key": ExactProposalKey(
                "MANUAL_PROPOSER", pid, mp["manual_proposal_id"]),
            "proposal_kind": command_kind,
            "proposal_source_kind": "MANUAL",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": "MANUAL_PROPOSER",
            "producer": manual6,
            "target_identity_key": subject_ref,
        }
        return kwargs, mp

    def _tamper6(command_id, event_kind, field, value):
        from psycopg2.extras import Json as _Json6
        rows = [r for r in store6.fetch_rows(
            "domain_event_ledger", {"command_id": command_id})
            if r["event_kind"] == event_kind]
        assert len(rows) == 1, rows
        victim = rows[0]
        body = dict(_body_of(victim))
        body[field] = value
        with store6._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store6._table("domain_event_ledger")} '
                    "SET event_body = %s "
                    "WHERE domain_event_id = %s",
                    (_Json6(body), victim["domain_event_id"]))

    # -- item 3: exit the baseline segment, re-admit the key --
    _qkey6_str = "000111.SZ|MAINLINE|cmd-test-ml-p|PATH_GENE"
    out = chain6(
        command_id="cmd-f6-exit-base",
        command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal6(
            "prop-f6-exit-base", "EXIT_RECOMMENDED_MA10_BREAK",
            "M11", "6", qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "6" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey6_str,
                "target_qualification_segment_id": "qseg6-base"}},
        typed_payload=(
            ("target_qualification_segment_id", "qseg6-base"),
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-p"),
            ("path_id", "PATH_GENE"),
            ("exit_reason", "EXIT_RECOMMENDED_MA10_BREAK")),
        direct_ruling=True, target_identity_key="cmd-test-ml-p")
    assert out["state"] == "APPLIED", out
    _registry_version6 = _latest_version6(
        "REGISTRY_LIVE_IDENTITY")[0]
    out = chain6(
        command_id="cmd-f6-readmit",
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal6(
            "prop-f6-readmit", "ADMISSION_PROPOSED", "M11", "7",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "7" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey6_str,
                "previous_qualification_segment_id": "qseg6-base"}},
        typed_payload=(
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-p"),
            ("path_id", "PATH_GENE"),
            ("identity_cycle_id", "cmd-test-ml-p:cycle-1"),
            ("scope_version_ref", _p_scope_version),
            ("registry_identity_ref", _registry_version6),
            ("origin_attribution", "attr-fix6-readmit")),
        direct_ruling=True, target_identity_key="cmd-test-ml-p")
    assert out["state"] == "APPLIED", out
    _admit_rows6 = [r for r in store6.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f6-readmit"
        and r["event_kind"] == "POOL_QUALIFICATION_RECORD"]
    assert len(_admit_rows6) == 1, _admit_rows6
    _admit_body6 = _body_of(_admit_rows6[0])
    assert _admit_body6[
        "previous_qualification_segment_id"] == "qseg6-base", \
        _admit_body6
    results.append(("slice2-fix6-baseline-segment-readmit", "OK",
                    "EXIT_POOL of the baseline segment then "
                    "ADMIT under the same QualificationKey "
                    "applied; the new segment's derived "
                    "previous_qualification_segment_id is the "
                    "BASELINE segment qseg6-base (item 3)"))

    # -- item 5: ESTABLISH with a whitespace-only source ref --
    out = chain6(
        command_id="cmd-f6-establish-r",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal6(
            "prop-f6-establish-r", "PROPOSE_NEW_MAINLINE", "M08",
            "b", identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-ml-r"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "b" * 64,
            "root_identity_refs": ("root-r1",)},
        typed_payload=(
            ("root_identity_refs", ("root-r1",)),
            ("member_root_ids", ("root-r1",)),
            ("member_stock_ids", ("000111.SZ",)),
            ("mainline_id", "cmd-test-ml-r"),
            ("source_asset_ref", " "),
            ("evidence_refs", ("ev-f6-establish-r",))),
        target_identity_key="cmd-test-ml-r")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "PAYLOAD_FIELD_MALFORMED", out
    results.append(("slice2-fix6-blank-source-ref-blocked", "OK",
                    "ESTABLISH with source_asset_ref ' ' "
                    "finalised BLOCKED PAYLOAD_FIELD_MALFORMED "
                    "(item 5: payload refs are non-blank, "
                    "matching the baseline side)"))

    # -- item 2: RESTART off a canonical-less original ---------
    out = chain6(
        command_id="cmd-f6-establish-q",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal6(
            "prop-f6-establish-q", "PROPOSE_NEW_MAINLINE", "M08",
            "8", identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-ml-q"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "8" * 64,
            "root_identity_refs": ("root-q1",)},
        typed_payload=(
            ("root_identity_refs", ("root-q1",)),
            ("member_root_ids", ("root-q1",)),
            ("member_stock_ids", ("000111.SZ",)),
            ("mainline_id", "cmd-test-ml-q"),
            ("evidence_refs", ("ev-f6-establish-q",))),
        target_identity_key="cmd-test-ml-q")
    assert out["state"] == "APPLIED", out
    kwargs_q, _mp_q = manual_proposal6(
        "EXIT_LIVE", "prop-f6-exitlive-q", "9", "cmd-test-ml-q")
    out = chain6(
        command_id="cmd-f6-exitlive-q", command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs_q,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "9" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-q",
                "identity_cycle_id": "cmd-test-ml-q:cycle-1"}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-q"),
            ("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
            ("active_pool_segment_ids", ()),
            ("evidence_refs", ("ev-f6-exitlive-q",))),
        target_identity_key="cmd-test-ml-q")
    assert out["state"] == "APPLIED", out
    _exit_rows_q = [r for r in store6.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f6-exitlive-q"
        and r["event_kind"] == "REGISTRY_RECORD"]
    assert len(_exit_rows_q) == 1, _exit_rows_q
    _exit_event_q = _exit_rows_q[0]["domain_event_id"]
    _tamper6("cmd-f6-exitlive-q", "REGISTRY_RECORD",
             "canonical_subject_key", None)
    out = chain6(
        command_id="cmd-f6-restart-q",
        command_kind="RESTART_MAINLINE",
        proposal_kwargs=system_proposal6(
            "prop-f6-restart-q", "PROPOSE_HISTORICAL_RESTART",
            "M08", "a",
            identity_classification="HISTORICAL_RESTART",
            recommendation_action="PROPOSE_HISTORICAL_RESTART",
            target_identity_key="cmd-test-ml-q"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "a" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-q",
                "previous_identity_cycle_id":
                    "cmd-test-ml-q:cycle-1",
                "previous_exit_event_id": _exit_event_q}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-q"),
            ("identity_cycle_id", "cmd-test-ml-q:cycle-2"),
            ("root_identity_refs", ("root-q1",)),
            ("member_root_ids", ("root-q1",)),
            ("member_stock_ids", ("000111.SZ",)),
            ("evidence_refs", ("ev-f6-restart-q",))),
        target_identity_key="cmd-test-ml-q")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == \
        "CANONICAL_SUBJECT_KEY_ORIGINAL_MISSING", out
    results.append((
        "slice2-fix6-restart-original-canonical-missing", "OK",
        "RESTART whose original Registry body carries "
        "canonical_subject_key None finalised BLOCKED "
        "CANONICAL_SUBJECT_KEY_ORIGINAL_MISSING (item 2: no "
        "field-absence exemption)"))

    # -- item 4: derivation-context body discipline ------------
    _admit_fields6 = {
        "command_id": "cmd-f6-readmit",
        "command_kind": "ADMIT_POOL_QUALIFICATION",
        "proposal_ref": "prop-f6-readmit",
        "proposal_version": 1,
        "business_effective_date": "2026-12-18",
        "typed_payload": (
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-p"),
            ("path_id", "PATH_GENE")),
    }
    _tamper6("cmd-f6-readmit", "POOL_QUALIFICATION_RECORD",
             "qualification_key", {"stock_id": "000111.SZ"})
    _expect_error(
        lambda: svc6._derivation_context(_admit_fields6),
        "slice2-fix6-derivation-malformed-qkey-refused",
        results, must_contain="qualification_key")
    _tamper6("cmd-f6-exit-base", "POOL_EXIT_EVENT",
             "record_kind", "POOL_QUALIFICATION_RECORD")
    _expect_error(
        lambda: svc6._derivation_context(_admit_fields6),
        "slice2-fix6-derivation-event-kind-mismatch-refused",
        results, must_contain="event_kind")


    # =====================================================================
    # Fix round 7 dedicated environment (Mira #15 comment
    # 7865403430): the four residual groups of the sixth
    # pre-review.
    #   cmd-test-ml-t: baseline pool segment qseg7-base whose
    #     entry_trade_date 2026-12-16 is strictly before the
    #     initialization trade_date 2026-12-17 (SS2.10.2; the
    #     round-7 original entry 2026-12-18, equal to the
    #     admission date, was itself an illegal baseline once
    #     the batch-11 B3-01 guard landed).  Exiting it and
    #     churning the same QualificationKey twice on the
    #     admission day produces TWO ledger segments with the
    #     SAME entry date 2026-12-18; the re-admission's
    #     previous segment must be the LATER-INSERTED ledger
    #     segment under the one tie rule both the derivation
    #     context and the ADMIT planner read (group 1; legal
    #     construction ruled by Mira #15 comment 7901989902,
    #     batch 12).
    #   Separator negatives: an ADMIT naming a stock_id with
    #     "|" and an ESTABLISH whose member set carries "|"
    #     both finalise BLOCKED at planning (group 4).
    #   Derivation guards: persisted-body tampers (pool /
    #     exit / tenure ids of unhashable type, a pool entry
    #     of the wrong type, a non-dict event body, and three
    #     baseline-payload shapes) must each surface as
    #     CmdContractError, never a bare KeyError / TypeError /
    #     AttributeError (groups 2 and 3).  Every tamper is
    #     restored before the next step.
    # =====================================================================
    store7 = CmdLedgerStore(schema=f"{schema}7")
    if store7.schema_exists():
        raise SchemaExistsError(
            f"schema {schema}7 already exists; the slice-2 "
            "probe refuses to rerun over preserved evidence")
    store7.create_schema_and_tables()
    binding7 = store7.derive_environment_binding(
        "ISOLATED", f"{run_scope}-fix7")
    create_isolated_source_asset_storage(store7)
    seed_isolated_source_asset(store7, "asset-hist-7", ())
    _source_asset_port7 = build_isolated_source_asset_port(store7)

    create_isolated_fixed_asset_storage(store7)
    svc7 = CmdChainService(
        store7, binding7, calendar_port=calendar_port,
        source_asset_port=_source_asset_port7,
        fixed_asset_port=build_isolated_fixed_asset_port(store7))
    scope7 = binding7.binding_digest
    seed7_fields = {
        "allowed_formal_history_domains": (),
        "credential_binding_ref": "cred-registrar-7",
        "db_role_name": "role_registrar-7",
        "environment_scope": scope7,
        "identity_provider_ref": "isolated-probe-idp",
        "identity_registration_id": "idir-seed-registrar-7",
        "principal_id": "registrar-7",
        "principal_kind": "CMD_IDENTITY_REGISTRAR",
        "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
    }
    seed7_row = dict(seed7_fields)
    seed7_row["allowed_formal_history_domains"] = []
    seed7_row["registration_digest"] = digest_of(
        "TrustedIdentityRegistration", seed7_fields)
    store7.insert_row("trusted_identity_registration", seed7_row)
    registrar7 = {"principal_id": "registrar-7",
                  "principal_kind": "CMD_IDENTITY_REGISTRAR",
                  "identity_registration_id": "idir-seed-registrar-7"}

    def ident7(pid, kind):
        return svc7.register_identity(
            principal_id=pid, principal_kind=kind,
            environment_scope=scope7, db_role_name=f"role_{pid}",
            credential_binding_ref=f"cred-{pid}",
            identity_provider_ref="isolated-probe-idp",
            registrar=registrar7)

    producer7 = ident7("producer-7", "SYSTEM_PROPOSAL_PRODUCER")
    manual7 = ident7("manual-7", "MANUAL_PROPOSER")
    builder7 = ident7("builder-7", "CMD_DRAFT_BUILDER")
    analyst7 = ident7("analyst-7", "ANALYST_REVIEWER")
    approver7 = ident7("approver-7", "OWNER_APPROVER")
    executor7 = ident7("executor-7", "CMD_EXECUTOR")
    auditor7 = ident7("auditor-7", "CMD_FAILURE_AUDITOR")

    _t_scope_version = "scope:cmd-test-ml-t:cmd-test-ml-t:cycle-1:v1"
    _t_live = {
        "record_kind": "REGISTRY_RECORD",
        "mainline_id": "cmd-test-ml-t",
        "canonical_subject_key": "root-t1",
        "identity_cycle_id": "cmd-test-ml-t:cycle-1",
        "is_live": True,
        "identity_status": "confirmed",
        "current_scope_version": _t_scope_version,
        "valid_from": "2026-12-17",
        "valid_to": None,
    }
    _t_scope = {
        "record_kind": "SCOPE_RECORD",
        "mainline_id": "cmd-test-ml-t",
        "identity_cycle_id": "cmd-test-ml-t:cycle-1",
        "scope_version": _t_scope_version,
        "member_root_ids": ["root-t1"],
        "member_stock_ids": ["000111.SZ", "600999.SH"],
        "scope_members_verified": True,
        "member_overrides": [],
        "source_asset_ref": "asset-scope-7",
        "source_version_ref": "v1",
        "source_digest": _asset_digest("asset-scope-7"),
        "source_as_of": "2026-12-17T00:00:00+00:00",
        "source_cutoff_at": "2026-12-17T23:59:59+00:00",
        "root_member_mapping_ref": "asset-scope-7:mapping",
        "valid_from": "2026-12-17",
        "valid_to": None,
    }
    _qkey7 = {"stock_id": "000111.SZ", "domain_type": "MAINLINE",
              "domain_id": "cmd-test-ml-t", "path_id": "PATH_GENE"}
    _seg7_base = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "qseg7-base",
        "previous_qualification_segment_id": None,
        "qualification_key": dict(_qkey7),
        "entry_trade_date": "2026-12-16",
        "admitted_trade_date": "2026-12-16",
        "origin_attribution": "attr-fix7-base",
        "related_observation_ref": None,
        "scope_version_ref": _t_scope_version,
        "identity_cycle_id": "cmd-test-ml-t:cycle-1",
        "registry_identity_ref": "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    specs7 = {
        "REGISTRY_LIVE_IDENTITY": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [_t_live],
            "source_asset_refs": ("asset-hist-7",),
            "source_digests": (source_asset_content_digest(
                "asset-hist-7", ()),),
            "historical_entries": [],
            "source_enum_keys": [],
            "source_fact_bodies": [_mk_fact(
                "REGISTRY_LIVE_IDENTITY", ("cmd-test-ml-t",),
                "cmd-test-ml-t", _t_live)],
            "baseline_coverage": _COVERAGE,
        },
        "LIVE_SCOPE": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [_t_scope],
            "source_asset_refs": ("asset-scope-7",),
            "source_digests": (_asset_digest("asset-scope-7"),),
            "source_fact_bodies": [_mk_fact(
                "LIVE_SCOPE", ("cmd-test-ml-t",),
                _t_scope_version, _t_scope)],
            "baseline_coverage": _COVERAGE,
        },
        "PRIOR_ROLE_T_MINUS_1": _copy.deepcopy(
            domain_specs["PRIOR_ROLE_T_MINUS_1"]),
        "SAME_DAY_ROLE_AS_OF_T": _copy.deepcopy(
            domain_specs["SAME_DAY_ROLE_AS_OF_T"]),
        "ACTIVE_POOL_T_MINUS_1": {
            "kind": "CONSTRUCTED_RECORDS",
            "records": [_seg7_base],
            "source_asset_refs": ("asset-pool-7",),
            "source_digests": (_asset_digest("asset-pool-7"),),
            "source_fact_bodies": [_mk_fact(
                "ACTIVE_POOL_T_MINUS_1",
                ("000111.SZ", "MAINLINE", "cmd-test-ml-t",
                 "PATH_GENE"),
                "qseg7-base", _seg7_base)],
            "baseline_coverage": _COVERAGE,
        },
        "FORMAL_FADE_CMD": _empty_spec(ref="asset-fade-7"),
        "FORMAL_ANNOTATION": _empty_spec(ref="asset-annot-7"),
    }
    _bind_baseline_scope_assets(store7, specs7)
    _attest_specs(specs7, "2026-12-17")
    baselines7 = svc7.register_initialization_baselines(
        actor=builder7, run_scope=f"{run_scope}-fix7",
        trade_date="2026-12-17",
            ledger_as_of=_T1_LEDGER_AS_OF,
        initialization_manifest_id="init-manifest-fix7",
        domain_specs=specs7)
    assert len(baselines7) == 7
    results.append(("slice2-fix7-baselines", "OK",
                    "dedicated fix7 environment initialized "
                    "(baseline Live identity cmd-test-ml-t with "
                    "one baseline pool segment qseg7-base whose "
                    "entry date 2026-12-16 is strictly before "
                    "the initialization date 2026-12-17)"))

    def _latest_version7(domain):
        rows = store7.fetch_rows(
            "snapshot_version_registry", {"snapshot_domain": domain})
        if not rows:
            return None, None
        row = sorted(rows, key=lambda r: r["revision"])[-1]
        env_row = store7.fetch_one(
            "formal_history_snapshot",
            {"snapshot_domain": domain,
             "snapshot_version": row["snapshot_version"]})
        return row["snapshot_version"], env_row["snapshot"][
            "trade_date"]

    def _expectations7(command_kind, fade_pool_exit, non_fade_pool):
        row54 = derive_section54_row(
            command_kind, exit_pool_fade_reason=fade_pool_exit,
            exit_live_non_fade_with_active_pool=non_fade_pool)
        expectations = []
        for domain in row54.produced_snapshot_domains:
            parent, _td = _latest_version7(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "PRODUCED_IN_TRANSACTION", "APPLIED_LOCAL_DATE",
                None, None, parent, "SAME_LEDGER_AS_OF"))
        for domain in row54.carried_companion_domains:
            version, trade_date = _latest_version7(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "CARRIED_VERSION", "EXPLICIT_DATE",
                trade_date, version, None,
                "CARRIED_PRIOR_WATERMARK"))
        return tuple(expectations), row54

    def _signed_fields7(fields):
        fields["expected_effect_specs"] = spec_signature(
            fields["command_kind"], fields["typed_payload"],
            business_effective_date=fields[
                "business_effective_date"],
            derivation_context=svc7._derivation_context(fields))
        _inc, _exc = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        fields["draft_digest"] = digest_of(
            "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in _inc})
        return fields

    def chain7(*, command_id, command_kind, proposal_kwargs,
               enqueue_kwargs, typed_payload,
               business_date=date(2026, 12, 18),
               direct_ruling=False, non_fade_pool=False,
               target_identity_key="mainline-probe-1"):
        typed_payload = _with_scope_defaults(
            command_kind, typed_payload, store=store7)
        prop = svc7.register_proposal(**proposal_kwargs)
        enq = svc7.enqueue(
            command_kind=command_kind,
            proposal_ref=prop["registration_id"], actor=builder7,
            **enqueue_kwargs)
        review_ref = None
        if not direct_ruling:
            review = svc7.submit_review(
                proposal_ref=prop["registration_id"],
                proposal_version=proposal_kwargs["proposal_version"],
                proposal_digest=proposal_kwargs["proposal_digest"],
                decision="CONFIRMED", reviewer=analyst7,
                evidence_refs=(f"ev-{command_id}",))
            review_ref = review["review_id"]
        expectations, row54 = _expectations7(
            command_kind, False, non_fade_pool)
        _draft = _fields(
            command_id=command_id, command_kind=command_kind,
            queue_version_id=enq["queue_version_id"],
            proposal_ref=prop["registration_id"],
            proposal_version=proposal_kwargs["proposal_version"],
            proposal_digest=proposal_kwargs["proposal_digest"],
            submitter=builder7, binding=binding7,
            target_domain=row54.target_domain,
            affected_domains=row54.affected_domains,
            review_ref=review_ref,
            typed_payload=typed_payload,
            companion_expectations=expectations,
            business_date=business_date,
            target_identity_key=target_identity_key)
        svc7.register_draft(
            draft_fields=_signed_fields7(_draft), builder=builder7)
        if direct_ruling:
            svc7.approve(
                command_id=command_id, owner=approver7,
                decision="APPROVED",
                review_mode="OWNER_DIRECT_RULING",
                direct_ruling_basis_refs=(f"basis-{command_id}",),
                direct_ruling_declaration="pool direct ruling")
        else:
            svc7.approve(command_id=command_id, owner=approver7,
                         decision="APPROVED")
        return svc7.execute(command_id=command_id,
                            executor=executor7, auditor=auditor7,
                            builder=builder7)

    def system_proposal7(pid, kind, module, digest_ch, **extra):
        kwargs = {
            "exact_key": ExactProposalKey(module, pid, "asset-v1"),
            "proposal_kind": kind, "proposal_source_kind": "SYSTEM",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": module, "producer": producer7,
        }
        kwargs.update(extra)
        return kwargs

    def _tamper7(command_id, event_kind, field, value):
        """Rewrite one field of a persisted ledger body; returns
        the original body so the caller can restore it."""
        from psycopg2.extras import Json as _Json7
        rows = [r for r in store7.fetch_rows(
            "domain_event_ledger", {"command_id": command_id})
            if r["event_kind"] == event_kind]
        assert len(rows) == 1, rows
        victim = rows[0]
        original = _body_of(victim)
        body = dict(original)
        body[field] = value
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("domain_event_ledger")} '
                    "SET event_body = %s "
                    "WHERE domain_event_id = %s",
                    (_Json7(body), victim["domain_event_id"]))
        return victim["domain_event_id"], original

    def _restore7(event_id, original_body):
        from psycopg2.extras import Json as _Json7
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("domain_event_ledger")} '
                    "SET event_body = %s "
                    "WHERE domain_event_id = %s",
                    (_Json7(original_body), event_id))

    def _tamper_baseline7(mutator):
        """Mutate the persisted ACTIVE_POOL baseline payload;
        returns the original payload for restore."""
        from psycopg2.extras import Json as _Json7
        rows = store7.fetch_rows(
            "initialization_baseline",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"})
        assert len(rows) == 1, rows
        row = rows[0]
        payload = row["baseline_payload"]
        if isinstance(payload, list):
            payload = {k: v for k, v in payload}
        original = _copy.deepcopy(payload)
        mutator(payload)
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("initialization_baseline")} '
                    "SET baseline_payload = %s "
                    "WHERE baseline_id = %s",
                    (_Json7(payload), row["baseline_id"]))
        return row["baseline_id"], original

    def _restore_baseline7(baseline_id, original_payload):
        from psycopg2.extras import Json as _Json7
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("initialization_baseline")} '
                    "SET baseline_payload = %s "
                    "WHERE baseline_id = %s",
                    (_Json7(original_payload), baseline_id))

    def _expect_contract_error7(fn, label, detail):
        try:
            fn()
        except CmdContractError:
            results.append((label, "OK", detail))
            return
        except Exception as exc:  # noqa: BLE001 - bare-type audit
            raise AssertionError(
                f"{label}: bare {type(exc).__name__} escaped "
                f"instead of CmdContractError: {exc!r}")
        raise AssertionError(
            f"{label}: expected CmdContractError, none raised")

    _admit_fields7 = {
        "command_id": "cmd-f7-admit-2",
        "command_kind": "ADMIT_POOL_QUALIFICATION",
        "proposal_ref": "prop-f7-admit-2",
        "proposal_version": 1,
        "business_effective_date": "2026-12-18",
        "typed_payload": (
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE")),
    }

    # -- group 1: same-day churn tie on the previous segment ---
    _qkey7_str = "000111.SZ|MAINLINE|cmd-test-ml-t|PATH_GENE"
    out = chain7(
        command_id="cmd-f7-exit-base",
        command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal7(
            "prop-f7-exit-base", "EXIT_RECOMMENDED_MA10_BREAK",
            "M11", "1", qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "1" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey7_str,
                "target_qualification_segment_id": "qseg7-base"}},
        typed_payload=(
            ("target_qualification_segment_id", "qseg7-base"),
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE"),
            ("exit_reason", "EXIT_RECOMMENDED_MA10_BREAK")),
        direct_ruling=True, target_identity_key="cmd-test-ml-t")
    assert out["state"] == "APPLIED", out
    _registry_version7 = _latest_version7(
        "REGISTRY_LIVE_IDENTITY")[0]
    out = chain7(
        command_id="cmd-f7-admit-1",
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal7(
            "prop-f7-admit-1", "ADMISSION_PROPOSED", "M11", "2",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "2" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey7_str,
                "previous_qualification_segment_id": "qseg7-base"}},
        typed_payload=(
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE"),
            ("identity_cycle_id", "cmd-test-ml-t:cycle-1"),
            ("scope_version_ref", _t_scope_version),
            ("registry_identity_ref", _registry_version7),
            ("origin_attribution", "attr-fix7-admit-1")),
        direct_ruling=True, target_identity_key="cmd-test-ml-t")
    assert out["state"] == "APPLIED", out
    _admit1_rows7 = [r for r in store7.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f7-admit-1"
        and r["event_kind"] == "POOL_QUALIFICATION_RECORD"]
    assert len(_admit1_rows7) == 1, _admit1_rows7
    _seg7_ledger = _body_of(_admit1_rows7[0])[
        "qualification_segment_id"]
    out = chain7(
        command_id="cmd-f7-appoint",
        command_kind="APPOINT_ROLE",
        proposal_kwargs=system_proposal7(
            "prop-f7-appoint", "FIRST_TIME_LEADER_CANDIDATE",
            "M10", "3"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "3" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-t",
                "identity_cycle_id": "cmd-test-ml-t:cycle-1",
                "role_type": "FORMAL_LEADER",
                "previous_tenure_id": None}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-t"),
            ("role_type", "FORMAL_LEADER"),
            ("new_stock_id", "000111.SZ"),
            ("trading_calendar_ref", "trade_calendar:SSE"),
            ("evidence_refs", ("ev-f7-appoint",))),
        target_identity_key="cmd-test-ml-t")
    assert out["state"] == "APPLIED", out
    out = chain7(
        command_id="cmd-f7-exit-ledger",
        command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal7(
            "prop-f7-exit-ledger", "EXIT_RECOMMENDED_MA10_BREAK",
            "M11", "4", qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "4" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey7_str,
                "target_qualification_segment_id": _seg7_ledger}},
        typed_payload=(
            ("target_qualification_segment_id", _seg7_ledger),
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE"),
            ("exit_reason", "EXIT_RECOMMENDED_MA10_BREAK")),
        direct_ruling=True, target_identity_key="cmd-test-ml-t")
    assert out["state"] == "APPLIED", out
    # The baseline segment (entry 2026-12-16) and the first
    # ledger segment (admitted and exited on the command day,
    # entry 2026-12-18) are both exited under the key.  The
    # unified rule -- greatest entry date, last inserted wins
    # -- must name the LEDGER segment (greatest entry) in the
    # derivation context AND in the planned body alike.
    out = chain7(
        command_id="cmd-f7-admit-2",
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal7(
            "prop-f7-admit-2", "ADMISSION_PROPOSED", "M11", "5",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "5" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey7_str,
                "previous_qualification_segment_id": _seg7_ledger}},
        typed_payload=(
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE"),
            ("identity_cycle_id", "cmd-test-ml-t:cycle-1"),
            ("scope_version_ref", _t_scope_version),
            ("registry_identity_ref", _registry_version7),
            ("origin_attribution", "attr-fix7-admit-2")),
        direct_ruling=True, target_identity_key="cmd-test-ml-t")
    assert out["state"] == "APPLIED", out
    _admit2_rows7 = [r for r in store7.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f7-admit-2"
        and r["event_kind"] == "POOL_QUALIFICATION_RECORD"]
    assert len(_admit2_rows7) == 1, _admit2_rows7
    _admit2_body7 = _body_of(_admit2_rows7[0])
    assert _admit2_body7[
        "previous_qualification_segment_id"] == _seg7_ledger, \
        _admit2_body7
    _seg7_ledger2 = _admit2_body7["qualification_segment_id"]
    out = chain7(
        command_id="cmd-f7-exit-ledger-2",
        command_kind="EXIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal7(
            "prop-f7-exit-ledger-2",
            "EXIT_RECOMMENDED_MA10_BREAK", "M11", "8",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "8" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey7_str,
                "target_qualification_segment_id": _seg7_ledger2}},
        typed_payload=(
            ("target_qualification_segment_id", _seg7_ledger2),
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE"),
            ("exit_reason", "EXIT_RECOMMENDED_MA10_BREAK")),
        direct_ruling=True, target_identity_key="cmd-test-ml-t")
    assert out["state"] == "APPLIED", out
    # Both ledger segments now carry the key with the SAME
    # entry_trade_date 2026-12-18 (each admitted and exited on
    # the same command day); the baseline segment's entry
    # 2026-12-16 is strictly smaller.  The unified tie rule --
    # greatest entry date, last inserted wins -- must name
    # the SECOND ledger segment in the derivation context AND
    # in the planned body alike.
    out = chain7(
        command_id="cmd-f7-admit-3",
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal7(
            "prop-f7-admit-3", "ADMISSION_PROPOSED", "M11", "9",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "9" * 64,
            "subject_key_parts": {
                "qualification_key": _qkey7_str,
                "previous_qualification_segment_id":
                    _seg7_ledger2}},
        typed_payload=(
            ("stock_id", "000111.SZ"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE"),
            ("identity_cycle_id", "cmd-test-ml-t:cycle-1"),
            ("scope_version_ref", _t_scope_version),
            ("registry_identity_ref", _registry_version7),
            ("origin_attribution", "attr-fix7-admit-3")),
        direct_ruling=True, target_identity_key="cmd-test-ml-t")
    assert out["state"] == "APPLIED", out
    _admit3_rows7 = [r for r in store7.fetch_rows(
        "domain_event_ledger", {})
        if r["command_id"] == "cmd-f7-admit-3"
        and r["event_kind"] == "POOL_QUALIFICATION_RECORD"]
    assert len(_admit3_rows7) == 1, _admit3_rows7
    _admit3_body7 = _body_of(_admit3_rows7[0])
    assert _admit3_body7[
        "previous_qualification_segment_id"] == _seg7_ledger2, \
        _admit3_body7
    results.append(("slice2-fix7-previous-tie-readmit", "OK",
                    "same-day churn: two ledger segments exited "
                    "under one QualificationKey with equal entry "
                    "dates 2026-12-18 (the baseline segment's "
                    "entry 2026-12-16 is strictly smaller); the "
                    "re-admission applied and its previous "
                    "segment is the LATER-INSERTED ledger segment "
                    "under the unified tie rule (group 1, legal "
                    "construction per Mira 7901989902)"))

    # -- group 4: separator bans at planning --------------------
    out = chain7(
        command_id="cmd-f7-admit-sep",
        command_kind="ADMIT_POOL_QUALIFICATION",
        proposal_kwargs=system_proposal7(
            "prop-f7-admit-sep", "ADMISSION_PROPOSED", "M11", "6",
            qualification_domain="MAINLINE"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "6" * 64,
            "subject_key_parts": {
                "qualification_key":
                    "000111.SZ|MAINLINE|MAINLINE|cmd-test-ml-t"
                    "|PATH_GENE",
                "previous_qualification_segment_id": None}},
        typed_payload=(
            ("stock_id", "000111.SZ|MAINLINE"),
            ("domain_type", "MAINLINE"),
            ("domain_id", "cmd-test-ml-t"),
            ("path_id", "PATH_GENE"),
            ("identity_cycle_id", "cmd-test-ml-t:cycle-1"),
            ("scope_version_ref", _t_scope_version),
            ("registry_identity_ref", _registry_version7),
            ("origin_attribution", "attr-fix7-admit-sep")),
        direct_ruling=True, target_identity_key="cmd-test-ml-t")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "PAYLOAD_FIELD_MALFORMED", out
    results.append(("slice2-fix7-admit-separator-blocked", "OK",
                    "ADMIT naming stock_id '000111.SZ|MAINLINE' "
                    "finalised BLOCKED PAYLOAD_FIELD_MALFORMED at "
                    "planning, never an apply-time contract "
                    "error (group 4)"))
    out = chain7(
        command_id="cmd-f7-establish-u",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal7(
            "prop-f7-establish-u", "PROPOSE_NEW_MAINLINE", "M08",
            "7", identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-ml-u"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "7" * 64,
            "root_identity_refs": ("root-u1",)},
        typed_payload=(
            ("root_identity_refs", ("root-u1",)),
            ("member_root_ids", ("root-u1",)),
            ("member_stock_ids", ("x|MAINLINE",)),
            ("mainline_id", "cmd-test-ml-u"),
            ("evidence_refs", ("ev-f7-establish-u",))),
        target_identity_key="cmd-test-ml-u")
    assert out["state"] == "BLOCKED", out
    assert out["failure_code"] == "PAYLOAD_FIELD_MALFORMED", out
    results.append(("slice2-fix7-establish-separator-blocked",
                    "OK",
                    "ESTABLISH with member_stock_ids "
                    "('x|MAINLINE',) finalised BLOCKED "
                    "PAYLOAD_FIELD_MALFORMED at planning "
                    "(group 4, source entrance)"))

    # -- groups 2/3: derivation guards on persisted bodies ------
    _eid, _orig = _tamper7(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id", ["qseg-x"])
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-derivation-pool-segment-id-type",
        "pool body with a list qualification_segment_id is "
        "refused with CmdContractError (group 3)")
    _restore7(_eid, _orig)
    _eid, _orig = _tamper7(
        "cmd-f7-exit-ledger", "POOL_EXIT_EVENT",
        "qualification_segment_id", {"x": 1})
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-derivation-exit-segment-id-type",
        "pool exit body with a dict qualification_segment_id "
        "is refused with CmdContractError (group 3)")
    _restore7(_eid, _orig)
    _eid, _orig = _tamper7(
        "cmd-f7-appoint", "ROLE_TENURE",
        "role_record_id", ["role-x"])
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-derivation-tenure-id-type",
        "tenure body with a list role_record_id is refused "
        "with CmdContractError (group 3)")
    _restore7(_eid, _orig)
    _eid, _orig = _tamper7(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD",
        "entry_trade_date", 20261218)
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-derivation-pool-entry-type",
        "pool body with an int entry_trade_date is refused "
        "with CmdContractError, never a bare comparison "
        "TypeError (group 3)")
    _restore7(_eid, _orig)
    _eid, _orig = _tamper7(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD",
        "record_kind", "POOL_QUALIFICATION_RECORD")
    # Replace the whole event body with a non-dict JSON string.
    from psycopg2.extras import Json as _Json7b
    with store7._connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                f'UPDATE {store7._table("domain_event_ledger")} '
                "SET event_body = %s "
                "WHERE domain_event_id = %s",
                (_Json7b("garbage-body"), _eid))
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-derivation-event-body-non-dict",
        "a non-dict event body is refused with "
        "CmdContractError, never a bare AttributeError "
        "(group 3)")
    _restore7(_eid, _orig)

    def _drop_entry(payload):
        payload["baseline_records"][0].pop("entry_trade_date")

    _bid, _orig_payload = _tamper_baseline7(_drop_entry)
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-baseline-entry-missing",
        "baseline pool segment without entry_trade_date is "
        "refused with CmdContractError at the derivation "
        "entrance (group 2)")
    from engines.cmd_engine.write_set import _reduce as _reduce7
    _expect_contract_error7(
        lambda: _reduce7(store7, binding7.binding_digest),
        "slice2-fix7-baseline-entry-missing-reduce",
        "the same tampered baseline payload is refused with "
        "CmdContractError at the reduction entrance "
        "(group 2, all entrances)")
    _restore_baseline7(_bid, _orig_payload)

    def _list_segment_id(payload):
        payload["baseline_records"][0][
            "qualification_segment_id"] = ["qseg7-base"]

    _bid, _orig_payload = _tamper_baseline7(_list_segment_id)
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-baseline-segment-id-type",
        "baseline pool segment with a list "
        "qualification_segment_id is refused with "
        "CmdContractError, never a bare TypeError (group 2)")
    _restore_baseline7(_bid, _orig_payload)

    def _string_record(payload):
        payload["baseline_records"][0] = "garbage-record"

    _bid, _orig_payload = _tamper_baseline7(_string_record)
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix7-baseline-record-non-dict",
        "a non-dict baseline record is refused with "
        "CmdContractError, never a bare AttributeError "
        "(group 2)")
    _restore_baseline7(_bid, _orig_payload)

    # =====================================================================
    # Fix round 8 (Mira #15 comment 7865995779): the three
    # residual groups of the seventh pre-review.
    #   Group 1: ONE shared record-set reader (_record_set /
    #     _baseline_records) at both entrances -- a non-record
    #     baseline payload, a malformed list element and a
    #     non-iterable baseline_records member fail closed with
    #     CmdContractError at the derivation AND the reduction
    #     entrance, and a legitimate list-pairs payload / event
    #     body is accepted by BOTH.
    #   Group 2: the reduction's ledger seeding carries the
    #     derivation's type guards (tenure / pool / pool-exit
    #     ids, pool entry date and qualification_key at
    #     ingestion).
    #   Group 3: an EXIT_LIVE typed active_pool_segment_ids
    #     element that is not a string is skipped under the
    #     tenure-target discipline -- never a bare TypeError.
    # =====================================================================
    from engines.cmd_engine.write_set import _reduce as _reduce8
    from psycopg2.extras import Json as _Json8

    def _replace_baseline_payload8(new_payload):
        rows = store7.fetch_rows(
            "initialization_baseline",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"})
        assert len(rows) == 1, rows
        row = rows[0]
        original = row["baseline_payload"]
        if isinstance(original, list):
            original = {k: v for k, v in original}
        original = _copy.deepcopy(original)
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("initialization_baseline")} '
                    "SET baseline_payload = %s "
                    "WHERE baseline_id = %s",
                    (_Json8(new_payload), row["baseline_id"]))
        return row["baseline_id"], original

    def _baseline_payload_now8():
        rows = store7.fetch_rows(
            "initialization_baseline",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"})
        assert len(rows) == 1, rows
        payload = rows[0]["baseline_payload"]
        if isinstance(payload, list):
            payload = {k: v for k, v in payload}
        return payload

    def _replace_event_body8(command_id, event_kind, new_body):
        rows = [r for r in store7.fetch_rows(
            "domain_event_ledger", {"command_id": command_id})
            if r["event_kind"] == event_kind]
        assert len(rows) == 1, rows
        victim = rows[0]
        original = _body_of(victim)
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("domain_event_ledger")} '
                    "SET event_body = %s "
                    "WHERE domain_event_id = %s",
                    (_Json8(new_body), victim["domain_event_id"]))
        return victim["domain_event_id"], original

    # -- group 1: a non-record baseline payload, both entrances
    _bid, _orig_payload = _replace_baseline_payload8(
        "garbage-payload")
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix8-baseline-payload-non-record-derivation",
        "a string baseline payload is refused with "
        "CmdContractError at the derivation entrance (group 1)")
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-baseline-payload-non-record-reduce",
        "the same string baseline payload is refused with "
        "CmdContractError at the reduction entrance -- the "
        "round-7 shape read .get on the raw payload and let a "
        "bare AttributeError escape (group 1)")
    _restore_baseline7(_bid, _orig_payload)

    # -- group 1: a legitimate list-pairs payload, both entrances
    _pairs_payload = [
        [k, v] for k, v in _baseline_payload_now8().items()]
    _bid, _orig_payload = _replace_baseline_payload8(_pairs_payload)
    svc7._derivation_context(_admit_fields7)
    _state8 = _reduce8(store7, binding7.binding_digest)
    assert "qseg7-base" in _state8["pool_segments"], _state8.keys()
    results.append((
        "slice2-fix8-baseline-list-pairs-both-entrances", "OK",
        "a list-pairs baseline payload is normalised and "
        "accepted by BOTH entrances (the round-7 reduction "
        "crashed on the form the derivation accepted) (group 1)"))
    _restore_baseline7(_bid, _orig_payload)

    # -- group 1: a malformed list element, both entrances
    _bad_pairs = [
        [k, v] for k, v in _baseline_payload_now8().items()]
    _bad_pairs.append("ab")
    _bid, _orig_payload = _replace_baseline_payload8(_bad_pairs)
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix8-baseline-list-malformed-derivation",
        "a baseline payload list carrying a two-character "
        "string element is refused with CmdContractError at "
        "the derivation entrance -- the round-7 shape silently "
        "unpacked it into a one-letter key (group 1)")
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-baseline-list-malformed-reduce",
        "the same malformed list payload is refused with "
        "CmdContractError at the reduction entrance (group 1)")
    _restore_baseline7(_bid, _orig_payload)

    # -- group 1: baseline_records non-iterable, both entrances
    def _records_int(payload):
        payload["baseline_records"] = 5

    _bid, _orig_payload = _tamper_baseline7(_records_int)
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix8-baseline-records-non-iterable-derivation",
        "a baseline_records member of 5 is refused with "
        "CmdContractError at the derivation entrance -- the "
        "round-7 shape iterated it and escaped a bare "
        "TypeError (group 1)")
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-baseline-records-non-iterable-reduce",
        "the same non-iterable baseline_records member is "
        "refused with CmdContractError at the reduction "
        "entrance (group 1)")
    _restore_baseline7(_bid, _orig_payload)

    # -- group 1: event bodies -- malformed list, both entrances
    _pool_rows8 = [r for r in store7.fetch_rows(
        "domain_event_ledger", {"command_id": "cmd-f7-admit-1"})
        if r["event_kind"] == "POOL_QUALIFICATION_RECORD"]
    assert len(_pool_rows8) == 1, _pool_rows8
    _orig_body8 = _body_of(_pool_rows8[0])
    _bad_body8 = [[k, v] for k, v in _orig_body8.items()] + ["zz"]
    _eid, _orig = _replace_event_body8(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD", _bad_body8)
    _expect_contract_error7(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix8-event-body-malformed-list-derivation",
        "an event body list carrying a two-character string "
        "element is refused with CmdContractError at the "
        "derivation entrance -- the round-7 shape silently "
        "unpacked it into a one-letter key (group 1)")
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-event-body-malformed-list-reduce",
        "the same malformed list event body is refused with "
        "CmdContractError at the reduction entrance (group 1)")
    _restore7(_eid, _orig)

    # -- group 1: a legitimate list-pairs event body, both entrances
    _pairs_body8 = [[k, v] for k, v in _orig_body8.items()]
    _eid, _orig = _replace_event_body8(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD", _pairs_body8)
    svc7._derivation_context(_admit_fields7)
    _reduce8(store7, binding7.binding_digest)
    results.append((
        "slice2-fix8-event-body-list-pairs-both-entrances", "OK",
        "a list-pairs event body is normalised and accepted "
        "by BOTH entrances (group 1)"))
    _restore7(_eid, _orig)

    # -- group 2: the reduction seeding guards
    _eid, _orig = _tamper7(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD",
        "entry_trade_date", 20261218)
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-reduce-pool-entry-type",
        "a pool body with an int entry_trade_date is refused "
        "with CmdContractError at the reduction ingestion -- "
        "the round-7 reduction filed it unchecked and it only "
        "died later inside _previous_exited_segment (group 2)")
    _restore7(_eid, _orig)
    _eid, _orig = _tamper7(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD",
        "qualification_key", {"stock_id": "000111.SZ"})
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-reduce-pool-qkey-malformed",
        "a pool body whose qualification_key misses fields "
        "is refused with CmdContractError at the reduction "
        "ingestion, through the one key reader (group 2)")
    _restore7(_eid, _orig)
    _eid, _orig = _tamper7(
        "cmd-f7-appoint", "ROLE_TENURE",
        "role_record_id", ["role-x"])
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-reduce-tenure-id-type",
        "a tenure body with a list role_record_id is refused "
        "with CmdContractError at the reduction ingestion -- "
        "the round-7 shape filed it under an unhashable key "
        "and escaped a bare TypeError (group 2)")
    _restore7(_eid, _orig)
    _eid, _orig = _tamper7(
        "cmd-f7-exit-ledger", "POOL_EXIT_EVENT",
        "qualification_segment_id", {"x": 1})
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-reduce-exit-segment-id-type",
        "a pool exit body with a dict qualification_segment_id "
        "is refused with CmdContractError at the reduction "
        "ingestion, never a bare TypeError (group 2)")
    _restore7(_eid, _orig)
    _eid, _orig = _replace_event_body8(
        "cmd-f7-admit-1", "POOL_QUALIFICATION_RECORD",
        "garbage-body")
    _expect_contract_error7(
        lambda: _reduce8(store7, binding7.binding_digest),
        "slice2-fix8-reduce-event-body-non-dict",
        "a non-record event body is refused with "
        "CmdContractError at the reduction entrance, never a "
        "bare AttributeError (group 2)")
    _restore7(_eid, _orig)

    # -- group 3: EXIT_LIVE unhashable segment id element
    _exit_fields8 = {
        "command_id": "cmd-f8-exit-live",
        "command_kind": "EXIT_LIVE",
        "proposal_ref": "prop-f8-exit-live",
        "proposal_version": 1,
        "business_effective_date": "2026-12-18",
        "typed_payload": (
            ("mainline_id", "cmd-test-ml-t"),
            ("active_pool_segment_ids",
             (["qseg-x"], "qseg-absent"))),
    }
    _ctx8 = svc7._derivation_context(_exit_fields8)
    assert _ctx8["pool_segment_keys"] == {}, _ctx8
    results.append((
        "slice2-fix8-exit-live-unhashable-segment-id", "OK",
        "an EXIT_LIVE typed active_pool_segment_ids element "
        "that is not a string is skipped under the "
        "tenure-target discipline: no bare TypeError escapes "
        "and no projection key is derived for it (group 3)"))


    # =====================================================================
    # Fix round 9 (Mira #15 comment 7866501824): the three
    # residual groups of the eighth pre-review.
    #   Group 1 (A8-1): inner-member guards -- the coverage
    #     members of a persisted baseline payload fail closed
    #     (the duplicate-key and historical-entries legs are
    #     pure and covered by unit tests).
    #   Group 2 (R-B1): the derivation entrance reads the
    #     baseline Registry key-field guard -- a persisted
    #     Registry record whose identity_cycle_id is missing,
    #     unhashable or None fails closed with a plain
    #     CmdContractError at _derivation_context.
    #   Group 3 (C leg): the derivation-context container
    #     guard for active_pool_segment_ids (the derivation
    #     and planner element legs are pure and covered by
    #     unit tests).
    # =====================================================================
    from engines.cmd_engine.write_set import (
        _baseline_coverage_status as _coverage_status9)

    def _expect_plain_contract_error9(fn, label, detail):
        try:
            fn()
        except CmdContractError as exc:
            if type(exc) is not CmdContractError:
                raise AssertionError(
                    f"{label}: expected a plain CmdContractError, "
                    f"got {type(exc).__name__}: {exc!r}")
            results.append((label, "OK", detail))
            return
        except Exception as exc:  # noqa: BLE001 - bare-type audit
            raise AssertionError(
                f"{label}: bare {type(exc).__name__} escaped "
                f"instead of CmdContractError: {exc!r}")
        raise AssertionError(
            f"{label}: expected CmdContractError, none raised")

    # -- group 1: coverage inner members on a persisted payload
    _orig_cov9 = _baseline_payload_now8()
    _mut_cov9 = _copy.deepcopy(_orig_cov9)
    _mut_cov9["baseline_coverage"] = 5
    _replace_baseline_payload8(_mut_cov9)
    _expect_plain_contract_error9(
        lambda: _coverage_status9(
            store7, binding7.binding_digest,
            "ACTIVE_POOL_T_MINUS_1"),
        "slice2-fix9-coverage-scalar",
        "a persisted baseline_coverage of 5 is refused with "
        "CmdContractError, never a bare AttributeError (A8-1)")
    _replace_baseline_payload8(_orig_cov9)
    _mut_cov9 = _copy.deepcopy(_orig_cov9)
    _mut_cov9["baseline_coverage"] = {"coverage_enumeration": 5}
    _replace_baseline_payload8(_mut_cov9)
    _expect_plain_contract_error9(
        lambda: _coverage_status9(
            store7, binding7.binding_digest,
            "ACTIVE_POOL_T_MINUS_1"),
        "slice2-fix9-coverage-enumeration-scalar",
        "a persisted coverage_enumeration of 5 is refused "
        "with CmdContractError, never a bare AttributeError "
        "(A8-1)")
    _replace_baseline_payload8(_orig_cov9)

    # -- group 2: derivation entrance Registry guard ----------
    def _replace_registry_payload9(new_payload):
        rows = store7.fetch_rows(
            "initialization_baseline",
            {"snapshot_domain": "REGISTRY_LIVE_IDENTITY"})
        assert len(rows) == 1, rows
        row = rows[0]
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("initialization_baseline")} '
                    "SET baseline_payload = %s "
                    "WHERE baseline_id = %s",
                    (_Json8(new_payload), row["baseline_id"]))

    def _registry_payload_now9():
        rows = store7.fetch_rows(
            "initialization_baseline",
            {"snapshot_domain": "REGISTRY_LIVE_IDENTITY"})
        assert len(rows) == 1, rows
        payload = rows[0]["baseline_payload"]
        if isinstance(payload, list):
            payload = {k: v for k, v in payload}
        return payload

    def _tamper_registry9(mutator):
        current = _registry_payload_now9()
        mutated = _copy.deepcopy(current)
        hit = 0
        for record in mutated.get("baseline_records") or []:
            if isinstance(record, dict) and \
                    record.get("mainline_id") == "cmd-test-ml-t":
                mutator(record)
                hit += 1
        assert hit >= 1
        _replace_registry_payload9(mutated)
        return current

    def _drop_cycle9(record):
        record.pop("identity_cycle_id", None)

    _orig_reg9 = _tamper_registry9(_drop_cycle9)
    _expect_plain_contract_error9(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix9-registry-cycle-missing-derivation",
        "a persisted baseline Registry record without "
        "identity_cycle_id is refused with CmdContractError "
        "at the derivation entrance, never a bare KeyError "
        "(R-B1)")
    _replace_registry_payload9(_orig_reg9)

    def _list_cycle9(record):
        record["identity_cycle_id"] = ["cmd-test-ml-t:cycle-1"]

    _orig_reg9 = _tamper_registry9(_list_cycle9)
    _expect_plain_contract_error9(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix9-registry-cycle-unhashable-derivation",
        "a persisted baseline Registry record with a list "
        "identity_cycle_id is refused with CmdContractError "
        "at the derivation entrance, never a bare TypeError "
        "(R-B1)")
    _replace_registry_payload9(_orig_reg9)

    def _none_cycle9(record):
        record["identity_cycle_id"] = None

    _orig_reg9 = _tamper_registry9(_none_cycle9)
    _expect_plain_contract_error9(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix9-registry-cycle-none-derivation",
        "a persisted baseline Registry record with "
        "identity_cycle_id None is refused with a plain "
        "CmdContractError at the derivation entrance, never "
        "a silent wrong-type pass (R-B1)")
    _replace_registry_payload9(_orig_reg9)

    # -- group 3: derivation-context container guard ----------
    _exit_fields9 = {
        "command_id": "cmd-f9-exit-live",
        "command_kind": "EXIT_LIVE",
        "proposal_ref": "prop-f9-exit-live",
        "proposal_version": 1,
        "business_effective_date": "2026-12-18",
        "typed_payload": (
            ("mainline_id", "cmd-test-ml-t"),
            ("active_pool_segment_ids", 5)),
    }
    _expect_plain_contract_error9(
        lambda: svc7._derivation_context(_exit_fields9),
        "slice2-fix9-exit-live-container-int-derivation",
        "an EXIT_LIVE typed active_pool_segment_ids of 5 is "
        "refused with CmdContractError at the derivation "
        "context, never a bare TypeError (C leg)")
    _exit_fields9b = dict(_exit_fields9)
    _exit_fields9b["typed_payload"] = (
        ("mainline_id", "cmd-test-ml-t"),
        ("active_pool_segment_ids", "seg-1"))
    _expect_plain_contract_error9(
        lambda: svc7._derivation_context(_exit_fields9b),
        "slice2-fix9-exit-live-container-str-derivation",
        "an EXIT_LIVE typed active_pool_segment_ids bare "
        "string is refused with CmdContractError at the "
        "derivation context, never silently unpacked into "
        "one-character segment ids (C leg)")


    # =====================================================================
    # Slice-2 fix round 10 (Mira #15 comment 7867196537):
    #   Item 1: a persisted historical list-form entry whose
    #     identity_cycle_id is not a string (None / list) is
    #     refused with a plain CmdContractError at the Root
    #     grid entrance -- the round-9 shape checked presence
    #     only, so a mistyped cycle passed silently and could
    #     never match the RESTART divergence guard's cycle
    #     equality downstream.
    #   Item 2: a persisted historical entry with an EMPTY
    #     Root set is refused with a plain CmdContractError
    #     at the same entrance -- the round-9 shape normalised
    #     it to () and classified NEW, silently flipping the
    #     UB-18 UNKNOWN_BLOCKED of a missing historical
    #     source into a creatable identity.
    #   Item 3: a persisted garbage Scope record beside the
    #     good one (cycle a list, scope_version a list) is
    #     refused with a plain CmdContractError at the
    #     derivation entrance -- the pairing body itself now
    #     carries the Scope identity guard, so the derivation
    #     entrance reads the same discipline as the reduction
    #     seeding; a well-formed superseded Scope record
    #     beside the current one still derives (legal
    #     control).
    # =====================================================================
    from engines.cmd_engine.write_set import (
        evaluate_root_grid as _root_grid10)

    def _expect_plain_contract_error10(fn, label, detail):
        try:
            fn()
        except CmdContractError as exc:
            if type(exc) is not CmdContractError:
                raise AssertionError(
                    f"{label}: expected a plain CmdContractError, "
                    f"got {type(exc).__name__}: {exc!r}")
            results.append((label, "OK", detail))
            return
        except Exception as exc:  # noqa: BLE001 - bare-type audit
            raise AssertionError(
                f"{label}: bare {type(exc).__name__} escaped "
                f"instead of CmdContractError: {exc!r}")
        raise AssertionError(
            f"{label}: expected CmdContractError, none raised")

    def _domain_payload_now10(domain):
        rows = store7.fetch_rows(
            "initialization_baseline",
            {"snapshot_domain": domain})
        assert len(rows) == 1, rows
        payload = rows[0]["baseline_payload"]
        if isinstance(payload, list):
            payload = {k: v for k, v in payload}
        return payload

    def _replace_domain_payload10(domain, new_payload):
        rows = store7.fetch_rows(
            "initialization_baseline",
            {"snapshot_domain": domain})
        assert len(rows) == 1, rows
        row = rows[0]
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("initialization_baseline")} '
                    "SET baseline_payload = %s "
                    "WHERE baseline_id = %s",
                    (_Json8(new_payload), row["baseline_id"]))

    # -- items 1 + 2: historical entries on the persisted
    #    REGISTRY payload, read through the Root grid
    _orig_hist10 = _domain_payload_now10("REGISTRY_LIVE_IDENTITY")

    def _hist_entry10(**over):
        entry = {
            "mainline_id": "cmd-test-ml-t",
            "identity_cycle_id": "cmd-test-ml-t:cycle-0",
            "identity_status": "confirmed",
            "canonical_member_root_ids": ["root-t0"],
            "source_ref": None, "source_digest": None}
        entry.update(over)
        return entry

    def _tamper_hist10(entry):
        mutated = _copy.deepcopy(_orig_hist10)
        mutated["historical_identity_root_sets"] = [entry]
        _replace_domain_payload10(
            "REGISTRY_LIVE_IDENTITY", mutated)

    _tamper_hist10(_hist_entry10(identity_cycle_id=None))
    _expect_plain_contract_error10(
        lambda: _root_grid10(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-10",)),
        "slice2-fix10-historical-cycle-none-rootgrid",
        "a persisted historical entry with identity_cycle_id "
        "None is refused with a plain CmdContractError at "
        "the Root grid entrance, never silently passed "
        "(item 1)")
    _tamper_hist10(_hist_entry10(
        identity_cycle_id=["cmd-test-ml-t:cycle-0"]))
    _expect_plain_contract_error10(
        lambda: _root_grid10(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-10",)),
        "slice2-fix10-historical-cycle-list-rootgrid",
        "a persisted historical entry with a list "
        "identity_cycle_id is refused with a plain "
        "CmdContractError at the Root grid entrance, never "
        "silently passed (item 1)")
    _tamper_hist10(_hist_entry10(canonical_member_root_ids=[]))
    _expect_plain_contract_error10(
        lambda: _root_grid10(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-10",)),
        "slice2-fix10-historical-roots-empty-rootgrid",
        "a persisted historical entry with an empty Root "
        "set is refused with a plain CmdContractError at "
        "the Root grid entrance, never normalised to () and "
        "classified NEW over the UB-18 block (item 2)")
    _replace_domain_payload10(
        "REGISTRY_LIVE_IDENTITY", _orig_hist10)

    # -- item 3: garbage Scope records at the derivation
    #    entrance, plus the superseded legal control
    _orig_scope10 = _domain_payload_now10("LIVE_SCOPE")
    _scope_records10 = _orig_scope10.get("baseline_records")
    assert isinstance(_scope_records10, list) and \
        len(_scope_records10) == 1, _orig_scope10
    _good_scope10 = _scope_records10[0]

    def _append_scope10(extra):
        mutated = _copy.deepcopy(_orig_scope10)
        mutated["baseline_records"] = \
            _scope_records10 + [extra]
        _replace_domain_payload10("LIVE_SCOPE", mutated)

    _garbage10 = dict(_good_scope10)
    _garbage10["identity_cycle_id"] = ["cmd-test-ml-t:cycle-1"]
    _append_scope10(_garbage10)
    _expect_plain_contract_error10(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix10-scope-garbage-cycle-derivation",
        "a persisted garbage Scope record (identity_cycle_id "
        "a list) beside the good one is refused with a plain "
        "CmdContractError at the derivation entrance, never "
        "silently ignored by the pairing read (item 3)")
    _replace_domain_payload10("LIVE_SCOPE", _orig_scope10)
    _garbage10 = dict(_good_scope10)
    _garbage10["scope_version"] = ["v-list"]
    _append_scope10(_garbage10)
    _expect_plain_contract_error10(
        lambda: svc7._derivation_context(_admit_fields7),
        "slice2-fix10-scope-garbage-version-derivation",
        "a persisted garbage Scope record (scope_version a "
        "list) beside the good one is refused with a plain "
        "CmdContractError at the derivation entrance, never "
        "silently ignored by the pairing read (item 3)")
    _replace_domain_payload10("LIVE_SCOPE", _orig_scope10)
    _superseded10 = dict(_good_scope10)
    _superseded10["identity_cycle_id"] = str(
        _good_scope10["identity_cycle_id"]).replace(
            "cycle-1", "cycle-0")
    _superseded10["scope_version"] = str(
        _good_scope10["scope_version"]).replace(
            "cycle-1", "cycle-0")
    assert _superseded10["identity_cycle_id"] != \
        _good_scope10["identity_cycle_id"]
    _append_scope10(_superseded10)
    svc7._derivation_context(_admit_fields7)
    results.append((
        "slice2-fix10-scope-superseded-legal-derivation", "OK",
        "a well-formed superseded Scope record beside the "
        "current one passes the pairing guard untouched and "
        "the derivation still reads the current Scope "
        "(item 3 legal control)"))
    _replace_domain_payload10("LIVE_SCOPE", _orig_scope10)



    # =====================================================================
    # Slice-2 fix round 11 (Mira #15 comment 7867698384):
    #   The Root grid's remaining three legs now read through
    #   the one Root-set reader (_root_id_tuple), exactly as
    #   the historical-entry leg has since round 10:
    #     - the Live Scope leg and the historical (exited)
    #       Scope leg of evaluate_root_grid read a persisted
    #       Scope member_root_ids through _root_id_tuple --
    #       an empty set or a bare string fails closed with a
    #       plain CmdContractError, never a bare tuple() that
    #       normalises [] to () or unpacks a string into
    #       one-letter roots and classifies NEW over the
    #       UB-17 / UB-18 blocks;
    #     - the approved-pending leg no longer SKIPS a
    #       declared-but-empty Root set: a draft whose typed
    #       roots are present but empty (or a bare string)
    #       fails closed the same way; only a draft declaring
    #       no Root field at all stays out of the pending leg.
    #   The persisted LIVE_SCOPE seeding validates identity
    #   keys only, so a tampered member_root_ids reaches the
    #   grid legs -- the same threat model as the round-10
    #   LIVE_SCOPE cycle tamper.
    # =====================================================================
    from engines.cmd_engine.write_set import (
        evaluate_root_grid as _root_grid11)

    def _expect_plain_contract_error11(fn, label, detail):
        try:
            fn()
        except CmdContractError as exc:
            if type(exc) is not CmdContractError:
                raise AssertionError(
                    f"{label}: expected a plain CmdContractError, "
                    f"got {type(exc).__name__}: {exc!r}")
            results.append((label, "OK", detail))
            return
        except Exception as exc:  # noqa: BLE001 - bare-type audit
            raise AssertionError(
                f"{label}: bare {type(exc).__name__} escaped "
                f"instead of CmdContractError: {exc!r}")
        raise AssertionError(
            f"{label}: expected CmdContractError, none raised")

    # -- Live Scope leg: tamper the persisted baseline Scope
    _orig_scope11 = _domain_payload_now10("LIVE_SCOPE")

    def _tamper_live_scope11(roots):
        mutated = _copy.deepcopy(_orig_scope11)
        mutated["baseline_records"][0]["member_root_ids"] = roots
        _replace_domain_payload10("LIVE_SCOPE", mutated)

    _tamper_live_scope11([])
    _expect_plain_contract_error11(
        lambda: _root_grid11(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-11",)),
        "slice2-fix11-live-scope-roots-empty-rootgrid",
        "a persisted baseline Live Scope with an empty "
        "member_root_ids is refused with a plain "
        "CmdContractError at the Root grid Live leg, never "
        "normalised to () and classified NEW over the UB-17 "
        "block (round 11)")
    _replace_domain_payload10("LIVE_SCOPE", _orig_scope11)
    _tamper_live_scope11("root-t1")
    _expect_plain_contract_error11(
        lambda: _root_grid11(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-11",)),
        "slice2-fix11-live-scope-roots-string-rootgrid",
        "a persisted baseline Live Scope with a bare string "
        "member_root_ids is refused with a plain "
        "CmdContractError at the Root grid Live leg, never "
        "unpacked into one-letter roots and classified NEW "
        "over the UB-17 block (round 11)")
    _replace_domain_payload10("LIVE_SCOPE", _orig_scope11)
    _verdict11 = _root_grid11(
        store7, binding7.binding_digest, root_refs=("root-t1",))
    assert _verdict11["status"] == "HELD_UB17", _verdict11
    results.append((
        "slice2-fix11-live-scope-roots-legal-rootgrid", "OK",
        "the untampered baseline Live Scope still classifies "
        "a queue set equal to its Root set HELD_UB17 at the "
        "Root grid (round 11 legal control)"))

    # -- historical Scope leg: establish and exit a second
    #    identity, then tamper its persisted Scope body
    def _manual_proposal11(command_kind, pid, digest_ch,
                           subject_ref):
        mp = svc7.register_manual_proposal(
            command_kind=command_kind, proposer=manual7,
            physical_subject_ref=subject_ref,
            payload={"note": f"slice2-{pid}"},
            payload_digest=digest_ch * 64,
            evidence_refs=(f"ev-{pid}",))
        kwargs = {
            "exact_key": ExactProposalKey(
                "MANUAL_PROPOSER", pid,
                mp["manual_proposal_id"]),
            "proposal_kind": command_kind,
            "proposal_source_kind": "MANUAL",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": "MANUAL_PROPOSER",
            "producer": manual7,
            "target_identity_key": subject_ref,
        }
        return kwargs, mp

    out = chain7(
        command_id="cmd-f11-establish-h",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=system_proposal7(
            "prop-f11-establish-h", "PROPOSE_NEW_MAINLINE",
            "M08", "a", identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-ml-h11"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "a" * 64,
            "root_identity_refs": ("root-h11",)},
        typed_payload=(
            ("root_identity_refs", ("root-h11",)),
            ("member_root_ids", ("root-h11",)),
            ("member_stock_ids", ("000111.SZ",)),
            ("mainline_id", "cmd-test-ml-h11"),
            ("evidence_refs", ("ev-f11-establish-h",))),
        target_identity_key="cmd-test-ml-h11")
    assert out["state"] == "APPLIED", out
    results.append((
        "slice2-fix11-establish-h11", "OK",
        "second identity cmd-test-ml-h11 established with "
        "Root set (root-h11,) for the historical Scope leg "
        "(round 11)"))
    _kwargs11, _mp11 = _manual_proposal11(
        "EXIT_LIVE", "prop-f11-exitlive-h", "b",
        "cmd-test-ml-h11")
    out = chain7(
        command_id="cmd-f11-exitlive-h",
        command_kind="EXIT_LIVE",
        proposal_kwargs=_kwargs11,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "b" * 64,
            "subject_key_parts": {
                "mainline_id": "cmd-test-ml-h11",
                "identity_cycle_id": "cmd-test-ml-h11:cycle-1"}},
        typed_payload=(
            ("mainline_id", "cmd-test-ml-h11"),
            ("exit_basis_kind", "OWNER_APPROVED_NON_FADE"),
            ("active_pool_segment_ids", ()),
            ("evidence_refs", ("ev-f11-exitlive-h",))),
        target_identity_key="cmd-test-ml-h11")
    assert out["state"] == "APPLIED", out
    results.append((
        "slice2-fix11-exitlive-h11", "OK",
        "cmd-test-ml-h11 exited non-fade; its Scope body "
        "stays in the reduction as the historical Scope leg "
        "source (round 11)"))
    _verdict11 = _root_grid11(
        store7, binding7.binding_digest,
        root_refs=("root-h11",))
    assert _verdict11["status"] == "RESTART_SAME_SET", _verdict11
    results.append((
        "slice2-fix11-hist-scope-roots-legal-rootgrid", "OK",
        "a queue set equal to the exited identity's Scope "
        "Root set classifies RESTART_SAME_SET at the Root "
        "grid (round 11 legal control)"))
    _eid11, _orig11 = _tamper7(
        "cmd-f11-exitlive-h", "SCOPE_RECORD",
        "member_root_ids", [])
    _expect_plain_contract_error11(
        lambda: _root_grid11(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-11",)),
        "slice2-fix11-hist-scope-roots-empty-rootgrid",
        "a persisted exited Scope with an empty "
        "member_root_ids is refused with a plain "
        "CmdContractError at the Root grid historical leg, "
        "never normalised to () and classified NEW over "
        "the UB-18 block (round 11)")
    _restore7(_eid11, _orig11)
    _eid11, _orig11 = _tamper7(
        "cmd-f11-exitlive-h", "SCOPE_RECORD",
        "member_root_ids", "root-h11")
    _expect_plain_contract_error11(
        lambda: _root_grid11(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-11",)),
        "slice2-fix11-hist-scope-roots-string-rootgrid",
        "a persisted exited Scope with a bare string "
        "member_root_ids is refused with a plain "
        "CmdContractError at the Root grid historical leg, "
        "never unpacked into one-letter roots and "
        "classified NEW over the UB-18 block (round 11)")
    _restore7(_eid11, _orig11)

    # -- approved-pending leg: a persisted draft + approval
    #    whose declared roots are tampered after approval
    _draft_rows11 = store7.fetch_rows("command_draft", {})
    assert _draft_rows11
    _draft11 = _copy.deepcopy(_draft_rows11[0])
    _draft11["command_id"] = "cmd-f11-pending"
    _draft11["command_kind"] = "ESTABLISH_MAINLINE"
    _draft11["command_group_id"] = None
    _draft11["submission_idempotency_key"] = "idem-f11-pending"
    _payload11 = _draft11.get("payload")
    if isinstance(_payload11, list):
        _payload11 = {k: v for k, v in _payload11}
    _payload11 = dict(_payload11 or {})
    _payload11["typed_payload"] = {
        "root_identity_refs": ["root-p11"]}
    _draft11["payload"] = _payload11
    store7.insert_row("command_draft", _draft11)
    _appr_rows11 = store7.fetch_rows(
        "owner_approval_record", {})
    assert _appr_rows11
    _appr11 = _copy.deepcopy(_appr_rows11[0])
    _appr11["approval_id"] = "approval-f11-pending"
    _appr11["command_id"] = "cmd-f11-pending"
    _appr11["command_group_id"] = None
    _appr11["approval_decision"] = "APPROVED"
    store7.insert_row("owner_approval_record", _appr11)

    def _set_pending_roots11(roots):
        from psycopg2.extras import Json as _Json11
        rows = store7.fetch_rows(
            "command_draft", {"command_id": "cmd-f11-pending"})
        assert len(rows) == 1, rows
        payload = rows[0]["payload"]
        if isinstance(payload, list):
            payload = {k: v for k, v in payload}
        payload = dict(payload)
        payload["typed_payload"] = {
            "root_identity_refs": roots}
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("command_draft")} '
                    "SET payload = %s WHERE command_id = %s",
                    (_Json11(payload), "cmd-f11-pending"))

    _verdict11 = _root_grid11(
        store7, binding7.binding_digest,
        root_refs=("root-p11",))
    assert _verdict11["status"] == "HELD_UB17", _verdict11
    assert _verdict11["diagnostic"] == \
        "UB-17:APPROVED_PENDING_ROOT_OVERLAP", _verdict11
    results.append((
        "slice2-fix11-pending-roots-legal-rootgrid", "OK",
        "an approved-but-unexecuted draft declaring Root "
        "set (root-p11,) holds an equal queue set "
        "HELD_UB17 at the approved-pending leg (round 11 "
        "legal control)"))
    _set_pending_roots11([])
    _expect_plain_contract_error11(
        lambda: _root_grid11(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-11",)),
        "slice2-fix11-pending-roots-empty-rootgrid",
        "an approved draft declaring an EMPTY Root set is "
        "refused with a plain CmdContractError at the "
        "approved-pending leg, never skipped and classified "
        "NEW over the UB-17 block (round 11)")
    _set_pending_roots11("root-p11")
    _expect_plain_contract_error11(
        lambda: _root_grid11(
            store7, binding7.binding_digest,
            root_refs=("root-fresh-11",)),
        "slice2-fix11-pending-roots-string-rootgrid",
        "an approved draft declaring a bare string Root "
        "set is refused with a plain CmdContractError at "
        "the approved-pending leg, never unpacked into "
        "one-letter roots and classified NEW over the "
        "UB-17 block (round 11)")
    _set_pending_roots11(["root-p11"])

    # =====================================================================
    # Slice-2 fix round 12 (Mira #15 7868773414): the two
    # remaining persisted Root-set readers in ledger_service.
    #   1. The APPROVAL entry read the queue Root set off the
    #      persisted draft typed_payload through a truthiness
    #      chain + bare tuple() -- a tampered [] normalised to
    #      (), a bare string unpacked into one-letter roots, the
    #      grid classified NEW and the approval burned over the
    #      HELD_UB17 / UNKNOWN_BLOCKED refusal.  It now reads
    #      through _root_id_tuple, exactly like the
    #      approved-pending leg since round 11.
    #   2. The enqueue conflict scan read PERSISTED theme Root
    #      sets (queue_theme_registration.root_identity_refs)
    #      with no shape guard: a string tamper unpacked into
    #      characters, every intersection came back empty and
    #      ROOT_CONFLICT was silently erased.  The guard allows
    #      a legal EMPTY set (a non-ESTABLISH theme registers
    #      with no Roots) and refuses only strings / non-string
    #      elements.
    # =====================================================================
    def _expect_plain_contract_error12(fn, label, detail,
                                       must_contain=None):
        try:
            fn()
        except CmdContractError as exc:
            if type(exc) is not CmdContractError:
                raise AssertionError(
                    f"{label}: expected a plain CmdContractError, "
                    f"got {type(exc).__name__}: {exc!r}")
            if must_contain is not None and \
                    must_contain not in str(exc):
                raise AssertionError(
                    f"{label}: error does not contain "
                    f"{must_contain!r}: {exc!r}")
            results.append((label, "OK", detail))
            return
        except Exception as exc:  # noqa: BLE001 - bare-type audit
            raise AssertionError(
                f"{label}: bare {type(exc).__name__} escaped "
                f"instead of CmdContractError: {exc!r}")
        raise AssertionError(
            f"{label}: expected CmdContractError, none raised")

    # -- round-12 part 1: the approval entry (fifth leg) ------
    _prop12 = svc7.register_proposal(**system_proposal7(
        "prop-f12-approve", "PROPOSE_NEW_MAINLINE", "M08", "c",
        identity_classification="FIRST_TIME",
        recommendation_action="PROPOSE_NEW_MAINLINE",
        target_identity_key="ml-f12"))
    _enq12 = svc7.enqueue(
        command_kind="ESTABLISH_MAINLINE",
        proposal_ref=_prop12["registration_id"], proposal_version=1,
        proposal_digest="c" * 64, actor=builder7,
        root_identity_refs=("root-t1",))
    _review12 = svc7.submit_review(
        proposal_ref=_prop12["registration_id"], proposal_version=1,
        proposal_digest="c" * 64, decision="CONFIRMED",
        reviewer=analyst7, evidence_refs=("ev-f12-approve",))
    _exp12, _row54_12 = _expectations7(
        "ESTABLISH_MAINLINE", False, False)
    svc7.register_draft(
        draft_fields=_signed_fields7(_fields(
            command_id="cmd-f12-approve",
            command_kind="ESTABLISH_MAINLINE",
            queue_version_id=_enq12["queue_version_id"],
            proposal_ref=_prop12["registration_id"],
            proposal_version=1, proposal_digest="c" * 64,
            submitter=builder7, binding=binding7,
            target_domain=_row54_12.target_domain,
            affected_domains=_row54_12.affected_domains,
            review_ref=_review12["review_id"],
            typed_payload=_with_scope_defaults(
                "ESTABLISH_MAINLINE", (
                    ("root_identity_refs", ("root-t1",)),
                    ("member_root_ids", ("root-t1",)),
                    ("member_stock_ids", ("000111.SZ",)),
                    ("mainline_id", "ml-f12"),
                    ("evidence_refs", ("ev-f12-approve",))),
                store=store7),
            companion_expectations=_exp12,
            target_identity_key="ml-f12")),
        builder=builder7)
    _expect_plain_contract_error12(
        lambda: svc7.approve(command_id="cmd-f12-approve",
                             owner=approver7, decision="APPROVED"),
        "slice2-fix12-approve-legal-held",
        "an untampered ESTABLISH draft whose Root set meets "
        "the baseline Live Scope is refused at the approval "
        "entry with HELD_UB17 (round 12 legal control)",
        must_contain="HELD_UB17")
    assert store7.fetch_one(
        "owner_approval_record",
        {"command_id": "cmd-f12-approve"}) is None

    def _set_approve_typed12(typed):
        from psycopg2.extras import Json as _Json12
        rows = store7.fetch_rows(
            "command_draft", {"command_id": "cmd-f12-approve"})
        assert len(rows) == 1, rows
        payload = rows[0]["payload"]
        if isinstance(payload, list):
            payload = {k: v for k, v in payload}
        payload = dict(payload or {})
        if typed is None:
            payload.pop("typed_payload", None)
        else:
            payload["typed_payload"] = typed
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("command_draft")} '
                    "SET payload = %s WHERE command_id = %s",
                    (_Json12(payload), "cmd-f12-approve"))

    _set_approve_typed12({"root_identity_refs": []})
    _expect_plain_contract_error12(
        lambda: svc7.approve(command_id="cmd-f12-approve",
                             owner=approver7, decision="APPROVED"),
        "slice2-fix12-approve-roots-empty",
        "a persisted draft whose declared Root set was "
        "tampered to [] is refused with a plain "
        "CmdContractError at the approval entry, never "
        "normalised to () and approved over the HELD_UB17 "
        "refusal (round 12)",
        must_contain="approval-entry")
    assert store7.fetch_one(
        "owner_approval_record",
        {"command_id": "cmd-f12-approve"}) is None
    _set_approve_typed12({"root_identity_refs": "root-t1"})
    _expect_plain_contract_error12(
        lambda: svc7.approve(command_id="cmd-f12-approve",
                             owner=approver7, decision="APPROVED"),
        "slice2-fix12-approve-roots-string",
        "a persisted draft whose declared Root set was "
        "tampered to a bare string is refused with a plain "
        "CmdContractError at the approval entry, never "
        "unpacked into one-letter roots and approved over "
        "the HELD_UB17 refusal (round 12)",
        must_contain="approval-entry")
    assert store7.fetch_one(
        "owner_approval_record",
        {"command_id": "cmd-f12-approve"}) is None
    _set_approve_typed12({"mainline_id": "ml-f12"})
    _expect_plain_contract_error12(
        lambda: svc7.approve(command_id="cmd-f12-approve",
                             owner=approver7, decision="APPROVED"),
        "slice2-fix12-approve-roots-missing",
        "a persisted gated draft declaring NO Root field at "
        "all is refused with a plain CmdContractError at the "
        "approval entry -- a gated draft legally declares a "
        "non-empty Root set (round 12)",
        must_contain="approval-entry")
    assert store7.fetch_one(
        "owner_approval_record",
        {"command_id": "cmd-f12-approve"}) is None
    results.append((
        "slice2-fix12-approve-draft-unburned", "OK",
        "all three approval-entry tamper forms wrote no "
        "approval record; the draft stays DRAFT (round 12)"))

    # -- round-12 part 2: the enqueue conflict scan -----------
    def _enqueue12(pid, digest_ch, target, roots):
        prop = svc7.register_proposal(**system_proposal7(
            pid, "PROPOSE_NEW_MAINLINE", "M08", digest_ch,
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key=target))
        return svc7.enqueue(
            command_kind="ESTABLISH_MAINLINE",
            proposal_ref=prop["registration_id"],
            proposal_version=1, proposal_digest=digest_ch * 64,
            actor=builder7, root_identity_refs=roots), prop

    def _theme_row12(theme_id):
        rows = store7.fetch_rows(
            "queue_theme_registration", {"theme_id": theme_id})
        assert len(rows) == 1, rows
        return rows[0]

    def _tamper_theme_roots12(theme_id, value):
        from psycopg2.extras import Json as _Json12
        with store7._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f'UPDATE {store7._table("queue_theme_registration")} '
                    "SET root_identity_refs = %s "
                    "WHERE theme_id = %s",
                    (_Json12(value), theme_id))

    _enq_t1, _prop_t1 = _enqueue12(
        "prop-f12-t1", "d", "ml-f12-t1",
        ("root-f12a", "root-f12x"))
    _theme_t1 = _enq_t1["theme_id"]
    assert _theme_t1 is not None, _enq_t1
    _enq_conf, _prop_conf = _enqueue12(
        "prop-f12-t2", "e", "ml-f12-t2",
        ("root-f12a", "root-f12y"))
    assert _enq_conf["theme_id"] is None and \
        _enq_conf["state"] == "HELD_FOR_REVIEW", _enq_conf
    results.append((
        "slice2-fix12-enqueue-conflict-legal", "OK",
        "an untampered registered theme still holds a "
        "partially-overlapping enqueue ROOT_CONFLICT / "
        "HELD_FOR_REVIEW with theme_id None (round 12 legal "
        "control)"))
    # themeless replay leg (2228): replay the held proposal
    # while the conflicting theme's persisted roots are a
    # bare string -- the fresh-conflict re-check must hit the
    # shape guard, not an empty character intersection.
    _tamper_theme_roots12(_theme_t1, "root-f12a")
    _expect_plain_contract_error12(
        lambda: svc7.enqueue(
            command_kind="ESTABLISH_MAINLINE",
            proposal_ref=_prop_conf["registration_id"],
            proposal_version=1, proposal_digest="e" * 64,
            actor=builder7,
            root_identity_refs=("root-f12a", "root-f12y")),
        "slice2-fix12-enqueue-themeless-string-tamper",
        "a themeless replay whose conflicting theme carries "
        "a bare-string persisted Root set is refused with a "
        "plain CmdContractError from the conflict-scan shape "
        "guard, never an empty character intersection that "
        "dissolves the conflict (round 12)",
        must_contain="queue_theme_registration")
    _tamper_theme_roots12(_theme_t1, ["root-f12a", "root-f12x"])
    # fresh-theme intersection leg (2262)
    _tamper_theme_roots12(_theme_t1, "root-f12a")
    _expect_plain_contract_error12(
        lambda: _enqueue12(
            "prop-f12-t3", "f", "ml-f12-t3",
            ("root-f12a", "root-f12z")),
        "slice2-fix12-enqueue-intersect-string-tamper",
        "a fresh enqueue intersecting a theme whose "
        "persisted Root set was tampered to a bare string is "
        "refused with a plain CmdContractError from the "
        "conflict-scan shape guard, never classified "
        "conflict-free by a character intersection (round 12)",
        must_contain="queue_theme_registration")
    _tamper_theme_roots12(_theme_t1, ["root-f12a", "root-f12x"])
    # equal-set leg (2292): replay the theme's own proposal
    _tamper_theme_roots12(_theme_t1, "root-f12a")
    _expect_plain_contract_error12(
        lambda: svc7.enqueue(
            command_kind="ESTABLISH_MAINLINE",
            proposal_ref=_prop_t1["registration_id"],
            proposal_version=1, proposal_digest="d" * 64,
            actor=builder7,
            root_identity_refs=("root-f12a", "root-f12x")),
        "slice2-fix12-enqueue-equalset-string-tamper",
        "replaying a theme's own proposal while its "
        "persisted Root set is a bare string is refused by "
        "the conflict-scan shape guard itself, not by a "
        "character-set mismatch downstream (round 12)",
        must_contain="queue_theme_registration")
    _tamper_theme_roots12(_theme_t1, ["root-f12a", "root-f12x"])
    # theme-exists intersection leg (2332): a second theme
    # whose persisted Root set is first tampered to a LEGAL
    # intersecting list (the scan must find the conflict),
    # then to a bare string (the scan must hit the guard).
    _enq_t2, _prop_t2 = _enqueue12(
        "prop-f12-t4", "0", "ml-f12-t4", ("root-f12b",))
    _theme_t2 = _enq_t2["theme_id"]
    assert _theme_t2 is not None, _enq_t2
    _tamper_theme_roots12(_theme_t2, ["root-f12a"])
    _enq_t5, _prop_t5 = _enqueue12(
        "prop-f12-t5", "1", "ml-f12-t1",
        ("root-f12a", "root-f12x"))
    assert _enq_t5["theme_id"] == _theme_t1 and \
        _enq_t5["state"] == "HELD_FOR_REVIEW", _enq_t5
    results.append((
        "slice2-fix12-enqueue-exists-intersect-legal", "OK",
        "the theme-exists conflict scan finds a conflict "
        "against another theme whose persisted Root set was "
        "tampered to a legal intersecting list; the enqueue "
        "is held on the first theme (round 12 legal "
        "control)"))
    _tamper_theme_roots12(_theme_t2, "root-f12a")
    _expect_plain_contract_error12(
        lambda: _enqueue12(
            "prop-f12-t6", "2", "ml-f12-t1",
            ("root-f12a", "root-f12x")),
        "slice2-fix12-enqueue-exists-intersect-string-tamper",
        "the theme-exists conflict scan refuses a plain "
        "CmdContractError when ANOTHER theme's persisted "
        "Root set is a bare string, never an empty character "
        "intersection (round 12)",
        must_contain="queue_theme_registration")
    _tamper_theme_roots12(_theme_t2, ["root-f12b"])

    # legal empty-set theme: a persisted theme row whose
    # Root set is [] (the non-ESTABLISH registration shape)
    # must not disturb a later conflict scan.
    store7.insert_row("queue_theme_registration", {
        "theme_id": "theme-f12-empty",
        "environment_binding_digest": binding7.binding_digest,
        "subject_key_digest": "9" * 64,
        "subject_key": {"parts": ["ml-f12-empty"]},
        "root_identity_refs": [],
        "group_member_subject_keys": [],
        "registered_at": "2026-12-19T00:00:00+00:00"})
    _enq_fresh, _prop_fresh = _enqueue12(
        "prop-f12-t7", "3", "ml-f12-t7", ("root-fresh-12",))
    assert _enq_fresh["theme_id"] is not None, _enq_fresh
    results.append((
        "slice2-fix12-enqueue-empty-theme-legal", "OK",
        "a persisted theme with a legal EMPTY Root set does "
        "not disturb a later enqueue conflict scan; the "
        "fresh theme registers normally (round 12)"))

    # -- round-13 correction: a persisted Root set tampered
    # to JSON null (None) is NOT a legal empty set -- the
    # round-12 guard special-cased None to (), which let a
    # null persisted set dissolve ROOT_CONFLICT exactly
    # like the bare-string tamper (Mira #15 7869624138).
    # fresh-theme intersection leg (2285): a fresh enqueue
    # whose roots intersect theme t1's real roots must hit
    # the shape guard, never register conflict-free on an
    # empty null intersection.
    _tamper_theme_roots12(_theme_t1, None)
    assert _theme_row12(_theme_t1)["root_identity_refs"] is None
    _expect_plain_contract_error12(
        lambda: _enqueue12(
            "prop-f13-t8", "4", "ml-f13-t8",
            ("root-f12a", "root-f12z")),
        "slice2-fix13-enqueue-intersect-none-tamper",
        "a fresh enqueue intersecting a theme whose "
        "persisted Root set was tampered to JSON null is "
        "refused with a plain CmdContractError from the "
        "conflict-scan shape guard, never classified "
        "conflict-free by an empty null intersection "
        "(round 13 correction)",
        must_contain="queue_theme_registration")
    _tamper_theme_roots12(_theme_t1, ["root-f12a", "root-f12x"])
    # theme-exists intersection leg (2357): the scan over
    # OTHER themes must hit the guard on a null set too,
    # never advance as if the other theme held no Roots.
    _tamper_theme_roots12(_theme_t2, None)
    assert _theme_row12(_theme_t2)["root_identity_refs"] is None
    _expect_plain_contract_error12(
        lambda: _enqueue12(
            "prop-f13-t9", "5", "ml-f12-t1",
            ("root-f12a", "root-f12x")),
        "slice2-fix13-enqueue-exists-intersect-none-tamper",
        "the theme-exists conflict scan refuses a plain "
        "CmdContractError when ANOTHER theme's persisted "
        "Root set is JSON null, never an empty intersection "
        "that lets the enqueue advance (round 13 "
        "correction)",
        must_contain="queue_theme_registration")
    _tamper_theme_roots12(_theme_t2, ["root-f12b"])

    # -- round-13 item 2 (S2-01, Codex audit round 1 Blocker):
    # every envelope the lifecycle above persisted must carry
    # the frozen SS2.2 coverage structure.  On the pre-fix
    # implementation these steps fail: coverage items had two
    # fields, no coverage_status existed, no object universe
    # was ever enumerated, a fade and its exit produced two
    # items with the same key, and the SAME_DAY records were
    # the change events themselves.
    _s201_item_fields = {
        "object_key", "coverage_state", "source_snapshot_ref",
        "source_digest", "evidence_refs", "reason_code",
        "observed_at"}
    _s201_enum_fields = {
        "enumeration_status", "enumeration_source_ref",
        "enumeration_source_digest", "enumerated_object_keys",
        "enumeration_is_empty"}
    _s201_envelopes = [row["snapshot"] for row in
                       store.fetch_rows("formal_history_snapshot",
                                        {})]
    assert _s201_envelopes
    _s201_absent = 0
    for _env in _s201_envelopes:
        _enum = _env["coverage_enumeration"]
        assert set(_enum) == _s201_enum_fields, (
            _env["snapshot_domain"], sorted(_enum))
        _enum_keys = sorted(
            tuple(k["components"])
            for k in _enum["enumerated_object_keys"])
        _item_keys = sorted(
            tuple(i["object_key"]["components"])
            for i in _env["coverage_items"])
        assert _item_keys == _enum_keys, _env["snapshot_domain"]
        assert len(set(_item_keys)) == len(_item_keys), (
            _env["snapshot_domain"])
        for _item in _env["coverage_items"]:
            assert set(_item) == _s201_item_fields, (
                _env["snapshot_domain"], sorted(_item))
            assert _item["object_key"]["domain"] == \
                _env["snapshot_domain"]
            if _item["coverage_state"] == "VERIFIED_ABSENT":
                _s201_absent += 1
        assert _env["coverage_status"] in ("VERIFIED", "UNKNOWN")
        assert "historical_records" in _env
        assert "same_day_role_changes" in _env
        assert "same_day_role_cmd_change_refs" in _env
    results.append((
        "slice2-fix13-s201-envelope-coverage-shape", "OK",
        "every persisted envelope carries CoverageItem seven "
        "fields, CoverageEnumeration five fields, coverage_status "
        "and the records / historical_records / "
        "same_day_role_changes split; item keys correspond "
        "exactly to the enumerated universe, unique per envelope "
        "(round 13 item 2)"))
    assert _s201_absent >= 1, _s201_absent
    results.append((
        "slice2-fix13-s201-absent-enumerated", "OK",
        "objects with no coverage-decision record (cycles with "
        "no fade/exit event, unannotated live cycles, empty role "
        "slots) are enumerated as VERIFIED_ABSENT coverage items "
        "instead of never appearing (round 13 item 2)"))
    _s201_fade_envs = [e for e in _s201_envelopes
                       if e["snapshot_domain"] == "FORMAL_FADE_CMD"]
    _s201_fade = sorted(
        _s201_fade_envs,
        key=lambda e: int(
            e["snapshot_version"].rsplit(":v", 1)[1]))[-1]
    _s201_fade_items = _s201_fade["coverage_items"]
    _s201_present = [i for i in _s201_fade_items
                     if i["coverage_state"] == "VERIFIED_PRESENT"]
    assert _s201_present
    _s201_cycle1 = [i for i in _s201_fade_items
                    if list(i["object_key"]["components"])[0] ==
                    "mainline-probe-1"]
    assert len(_s201_cycle1) == len(
        {tuple(i["object_key"]["components"])
         for i in _s201_cycle1})
    results.append((
        "slice2-fix13-s201-fade-single-item-per-cycle", "OK",
        "the latest FORMAL_FADE_CMD envelope carries exactly "
        "one coverage item per (mainline_id, identity_cycle_id): "
        "a fade confirmation and its exit share one item, never "
        "two items with the same key (round 13 item 2)"))
    _s201_role_envs = [e for e in _s201_envelopes
                       if e["snapshot_domain"] ==
                       "SAME_DAY_ROLE_AS_OF_T"]
    assert _s201_role_envs
    for _env in _s201_role_envs:
        assert all(b["record_kind"] == "ROLE_TENURE"
                   for b in _env["records"]), (
            _env["snapshot_version"],
            [b["record_kind"] for b in _env["records"]])
        assert all(b["record_kind"] == "ROLE_CHANGE_EVENT"
                   for b in _env["same_day_role_changes"])
    _s201_role_changed = [e for e in _s201_role_envs
                          if e["same_day_role_changes"]]
    assert _s201_role_changed
    _s201_role = sorted(
        _s201_role_changed,
        key=lambda e: int(
            e["snapshot_version"].rsplit(":v", 1)[1]))[-1]
    assert _s201_role["contains_same_day_t_cmd_changes"] is True
    assert _s201_role["same_day_role_cmd_change_refs"] == sorted(
        b["role_change_event_id"]
        for b in _s201_role["same_day_role_changes"])
    results.append((
        "slice2-fix13-s201-role-envelope-separation", "OK",
        "SAME_DAY_ROLE_AS_OF_T envelopes carry active "
        "FormalRoleTenure records only; ended tenures sit in "
        "historical_records and CMD_ROLE_CHANGE events sit in "
        "same_day_role_changes with the derived refs / contains "
        "equalities (round 13 item 2)"))
    # -- round-13 residual R2: every persisted envelope carries
    # the full SS2.3.1 field set (the SS7.4.1 28 digest fields
    # plus content_digest), and the stored content_digest
    # recomputes exactly from those 28 fields on the persisted
    # (post-JSON-round-trip) form.
    from engines.cmd_engine.write_set import (
        _SNAPSHOT_DIGEST_KEYS, _envelope_digest)
    _r2_fields = set(_SNAPSHOT_DIGEST_KEYS) | {"content_digest"}
    for _env in _s201_envelopes:
        # Fix batch 2, R2: the persisted field set is EXACT --
        # the SS2.3.1 29 keys and nothing else; the storage-side
        # revision counter and the read projection's
        # active_intermediate_state_refs never enter the
        # persisted envelope, and environment_binding carries
        # its five fields including binding_digest.
        assert set(_env) == _r2_fields, (
            _env["snapshot_domain"],
            sorted(set(_env) ^ _r2_fields))
        assert set(_env["environment_binding"]) == {
            "database_identity", "schema_identity",
            "environment_kind", "run_scope", "binding_digest"}, (
            _env["snapshot_domain"],
            sorted(_env["environment_binding"]))
        assert _env["digest_schema_version"] == \
            "CMD-SNAPSHOT-DIGEST-v1"
        assert _env["environment_binding"]["database_identity"]
        assert _env["authorization_refs"], _env["snapshot_domain"]
        assert _envelope_digest(_env) == _env["content_digest"], (
            _env["snapshot_domain"], _env["snapshot_version"])
    results.append((
        "slice2-fix14-r2-envelope-fields-digest", "OK",
        "every persisted envelope carries EXACTLY the SS2.3.1 "
        "29 fields (28 SS7.4.1 digest fields + content_digest; "
        "no revision, no active_intermediate_state_refs), "
        "environment_binding carries five fields including "
        "binding_digest, and its content_digest recomputes from "
        "exactly the SS7.4.1 28 fields (round-13 residual R2, "
        "exactness completed by fix batch 2)"))
    # Fix batch 2: INITIALIZATION envelopes never contain
    # same-day CMD changes (their records are baseline-seeded;
    # the SS2.4 rule-3 record-level derivation reads no CMD
    # applied stamps for them).
    _r15_init_envs = [e for e in _s201_envelopes
                      if e["origin_kind"] == "INITIALIZATION"]
    assert _r15_init_envs
    for _env in _r15_init_envs:
        assert _env["contains_same_day_t_cmd_changes"] is False, (
            _env["snapshot_domain"], _env["snapshot_version"])
    results.append((
        "slice2-fix15-init-envelope-contains-false", "OK",
        "every INITIALIZATION envelope derives "
        "contains_same_day_t_cmd_changes False from its own "
        "records (no CMD applied stamps), never from a "
        "domain-wide ledger scan (fix batch 2, ruling (a))"))
    # -- round-13 item 3 (S2-02, this-slice small fix): the
    # persisted post-commit readback records are produced
    # output legs; every persisted payload must carry the
    # explicit leg marker and formal NOT_RUN, never a bare
    # VERIFIED that could be mistaken for a formal verdict.
    _s202_rows = [row for row in
                  store.fetch_rows("post_commit_readback_record",
                                   {})
                  if row["readback_payload"].get(
                      "readback_kind") is not None]
    assert _s202_rows
    for _row in _s202_rows:
        _payload = _row["readback_payload"]
        assert _payload.get("leg_marker") == \
            "PRODUCED_OUTPUT_LEG", _payload
        assert _payload.get("formal_verification_status") == \
            "NOT_RUN", _payload
    results.append((
        "slice2-fix13-s202-readback-leg-marker", "OK",
        "every persisted post-commit readback payload carries "
        "leg_marker PRODUCED_OUTPUT_LEG and "
        "formal_verification_status NOT_RUN; the formal verdict "
        "stays NOT_RUN until the slice-3/4 read gate exists "
        "(round 13 item 3)"))

    # -- round-13 item 4 (S2-03): the historical source assets
    # crossed real isolated source storage at every site.  Read
    # the storage tables back directly, check the seeded refs and
    # enumeration sizes, and check the formal read-only adapter
    # resolves exactly what was stored (content digest recompute
    # included).  The unresolvable leg's storage stays empty and
    # the digest-mismatch storage carries only its own asset.
    def _stored_assets(_store):
        with _store._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT asset_ref, identities FROM "
                    f'"{_store.schema}"."isolated_source_asset"')
                return {r[0]: r[1] for r in cursor.fetchall()}

    def _assert_stored(_store, _port, _expected):
        _rows = _stored_assets(_store)
        assert set(_rows) == set(_expected), (
            sorted(_rows), sorted(_expected))
        for _ref, _idents in _expected.items():
            assert len(_rows[_ref]) == len(_idents), _ref
            _resolved = _port(_ref, "0" * 64)
            assert _resolved is not None, _ref
            assert source_asset_content_digest(
                _ref, _resolved["historical_identities"]) == \
                source_asset_content_digest(_ref, _idents), _ref

    _assert_stored(store, _source_asset_port, {
        "asset-hist-1": _HIST_IDENTITIES,
        "asset-hist-i": _HIST_I_IDENTITIES})
    _assert_stored(store3, _source_asset_port3, {
        "asset-hist-1": _HIST_IDENTITIES,
        "asset-hist-i": _HIST_I_IDENTITIES,
        "asset-hist-3": _HIST3_IDENTITIES})
    _assert_stored(store4, _source_asset_port4, {
        "asset-hist-4": _HIST4_IDENTITIES})
    _assert_stored(store6, _source_asset_port6, {
        "asset-hist-6": ()})
    _assert_stored(store7, _source_asset_port7, {
        "asset-hist-7": ()})
    assert _stored_assets(store_np) == {}
    assert set(_stored_assets(store_dm)) == {"asset-hist-1"}
    assert _port_unresolvable("asset-hist-1", "0" * 64) is None
    results.append((
        "slice2-fix13-s203-source-assets-in-isolated-storage",
        "OK",
        "every historical source asset was seeded into real "
        "isolated source storage (per-schema table) and read "
        "back through the formal read-only adapter with content "
        "digests recomputing; no in-memory asset dict or closure "
        "port remains (round 13 item 4)"))

    return {"ok": True, "schema": schema, "steps": results,
            "applied_commands": applied,
            "readback_records": len(readbacks)}
