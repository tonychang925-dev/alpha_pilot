"""CMD slice-2 round-13 fix batch 8: real-database regressions
for Mira #15 comments 7886550728 (four residuals) and
7886681103 (four supplements + Minors).

Environment gate ``ALPHAPILOT_CMD_SLICE2_PROBE=1``: every test
runs the real CmdChainService against a fresh isolated schema
on 5434 / alphapilot_m12, public untouched, no doubles at any
layer.  The harness is the batch-7 harness (identity chain,
custodian-seeded source / fixed assets, registrar-formula
attestation).

Covered:

* item 1 (7886550728) -- after an ESTABLISH grows the identity
  universe, the SAME_DAY / FORMAL_ANNOTATION / FORMAL_FADE_CMD
  envelopes produced by later commands stay VERIFIED with the
  combined attestation+ledger enumeration source: SS2.2.4
  defines those universes over the identity ledger, and the
  batch-7 touched set read only the produced domain's own
  ledger, so the growth was unexplainable and every such
  envelope degraded to UNKNOWN (the batch-7 receipt's claim
  that uncovered growth was unreachable through the production
  entrance was wrong).  On b6f154fe all three envelopes are
  UNKNOWN, so the class is red there.
* item 2 -- a baseline carrying a LIVE_EXIT_EVENT while its
  Registry record still reads Live: a second EXIT_LIVE now
  finalises BLOCKED with LIVE_EXIT_ALREADY_PRESENT
  (SELF-CHOSEN, same shape as FADE_ALREADY_CONFIRMED /
  ANNOTATION_ALREADY_PRESENT); on b6f154fe it APPLIED and
  silently replaced the baseline exit.  Registration pairing:
  a ghost-cycle FADE / tenure record and a double-active
  tenure slot are refused at registration (SELF-CHOSEN codes).
* item 3 -- a baseline Scope whose fixed asset carries a
  scalar member_root_ids is refused at registration with the
  SCOPE_SOURCE_ASSET_UNREADABLE family; on b6f154fe the
  digest computation died as a bare TypeError.
* item 4 + supplement 3 -- the manifest watermark is required
  (INITIALIZATION_LEDGER_AS_OF_REQUIRED), must be an aware
  datetime (INITIALIZATION_LEDGER_AS_OF_MALFORMED), may not
  exceed the assembly clock (LEDGER_AS_OF_AFTER_ASSEMBLY_
  CLOCK), and is carried by ALL SEVEN initialization
  envelopes; on b6f154fe the five non-T-1 envelopes carried
  the assembly clock instead.  Codes SELF-CHOSEN.
* batch 9 (Mira pre-review 7897914853, the one remaining
  must-fix of batch 8) -- the registration pairing guard now
  covers ACTIVE_POOL_T_MINUS_1 baseline segments: a MAINLINE
  pool segment naming a ghost identity (domain_id /
  identity_cycle_id carried by no Registry baseline record
  and no historical entry), a registry_identity_ref that
  does not name the Registry baseline, or a scope_version_ref
  no Scope baseline record of that cycle carries is refused
  at registration with the SELF-CHOSEN codes
  BASELINE_POOL_IDENTITY_UNPAIRED /
  BASELINE_POOL_REGISTRY_REF_UNPAIRED /
  BASELINE_POOL_SCOPE_UNPAIRED and zero rows written; a
  fully paired segment registers.  On 2371db4 the ghost
  segment registered REGISTERED with a VERIFIED ACTIVE_POOL
  envelope, so the ghost cases are red there.
* batch 10 (Mira re-review 7898563782, the one remaining
  must-fix of batch 9) -- the registry leg of the pairing
  guard was shape-only: prefix-legal ghost refs
  (REGISTRY_LIVE_IDENTITY:cmd-test-ml-ghost and
  REGISTRY_LIVE_IDENTITY:v9-nonexistent) registered, and
  the paired fixture itself carried v0-baseline while the
  Registry snapshot version this initialization produces
  is v1.  Option 1 (true binding): the ref must equal the
  produced Registry snapshot version exactly (SS2.10.2);
  the fixture now carries the true paired value and both
  ghost suffix shapes are refused with
  BASELINE_POOL_REGISTRY_REF_UNPAIRED and zero rows.  On
  1b50d8f both ghost shapes register, so they are red
  there.
* supplement 1 -- the derivation context seeds the baseline
  role tenures, so a REPLACE_ROLE against the baseline leader
  finalises APPLIED; and a persisted baseline tenure whose
  role_record_id was tampered to a non-string fails the
  derivation / reduction closed instead of being silently
  skipped.  On b6f154fe the REPLACE was unreachable and the
  tampered record was silently dropped.
"""

from __future__ import annotations

import os
import unittest
from datetime import date, datetime, timedelta, timezone

from core.contracts.cmd import (
    CmdContractError,
    DIGEST_KEY_SETS,
    ExactProposalKey,
    canonical_encode,
    derive_section54_row,
    digest_of,
    sha256_hex,
    _spec_norm,
)
from engines.cmd_engine.ledger_service import CmdChainService
from engines.cmd_engine.write_set import (
    SNAPSHOT_AS_OF_BASIS,
    source_asset_content_digest,
    spec_signature,
)

# scope_asset_content_digest / fade_candidate_content_digest
# are new in batch 7 and imported locally at their call sites,
# so this file still collects on the baseline head and each
# case fails there on its own assertion (baseline-red
# discipline).
from runtime.cmd_slice1_probe import _public_snapshot
from runtime.cmd_slice2_probe import _fields
from source_adapters.market.cmd_postgres import (
    CmdLedgerStore,
    build_isolated_source_asset_port,
    build_m01_calendar_port,
    create_isolated_source_asset_storage,
    seed_isolated_source_asset,
)

# The fixed-asset storage trio (create / seed / port builder)
# is new in batch 7 and imported locally in _Env, so this file
# still collects on the baseline head and every case fails
# there individually (the batch-7 asset contract simply does
# not exist on bc392e67).

ML = "cmd-test-ml-r21"
CYCLE = f"{ML}:cycle-1"
SCOPE_V = f"scope:{ML}:{CYCLE}:v1"
TRADE_DATE = "2026-12-17"
UTC8 = timezone(timedelta(hours=8))
# Approved-manifest watermark for the T-1 domains: UTC+8 local
# date 2026-12-16, strictly before the trade date (SS2.3.1).
T1_WATERMARK = datetime(2026, 12, 16, 23, 59, 59, tzinfo=UTC8)
# RH-REG-02 Option B (Tony 2026-12-25): baseline original issuance /
# approved business date <= local_date_utc8(T1_WATERMARK).
BASELINE_ORIGIN_DATE = "2026-12-16"
T1_CODE = "T_MINUS_1_LEDGER_AS_OF_NOT_BEFORE_TRADE_DATE"

_ROLE_FOR_DOMAIN = {
    "REGISTRY_LIVE_IDENTITY": "T_DAY_IDENTITY",
    "LIVE_SCOPE": "T_DAY_SCOPE",
    "FORMAL_FADE_CMD": "T_DAY_FORMAL_FADE",
    "FORMAL_ANNOTATION": "T_DAY_FORMAL_ANNOTATION",
    "SAME_DAY_ROLE_AS_OF_T": "T_DAY_SAME_DAY_ROLE",
    "ACTIVE_POOL_T_MINUS_1": "T_MINUS_1_ACTIVE_POOL",
}

_COVERAGE = {"coverage_enumeration": {"enumeration_status": "VERIFIED"}}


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


class _Env:
    """One isolated schema + service + identity chain."""

    def __init__(self, tag):
        schema = f"cmd_iso_r21_{tag}_{os.getpid()}"
        self.store = CmdLedgerStore(schema=schema)
        if self.store.schema_exists():
            raise RuntimeError(f"schema {schema} already exists")
        self.public_before = _public_snapshot(self.store)
        assert self.public_before["cmd_tables_in_public"] == 0
        self.store.create_schema_and_tables()
        self.binding = self.store.derive_environment_binding(
            "ISOLATED", f"r21-{tag}-{os.getpid()}")
        self.calendar_port = build_m01_calendar_port()
        create_isolated_source_asset_storage(self.store)
        seed_isolated_source_asset(self.store, "asset-hist-r21", ())
        self.source_asset_port = build_isolated_source_asset_port(
            self.store)
        from source_adapters.market.cmd_postgres import (
            build_isolated_fixed_asset_port,
            create_isolated_fixed_asset_storage)
        create_isolated_fixed_asset_storage(self.store)
        self.fixed_asset_port = build_isolated_fixed_asset_port(
            self.store)
        self.svc = CmdChainService(
            self.store, self.binding,
            calendar_port=self.calendar_port,
            source_asset_port=self.source_asset_port,
            fixed_asset_port=self.fixed_asset_port)
        scope = self.binding.binding_digest
        self.scope = scope
        seed_fields = {
            "allowed_formal_history_domains": (),
            "credential_binding_ref": "cred-registrar-r21",
            "db_role_name": "role_registrar-r21",
            "environment_scope": scope,
            "identity_provider_ref": "isolated-probe-idp",
            "identity_registration_id": "idir-seed-registrar-r21",
            "principal_id": "registrar-r21",
            "principal_kind": "CMD_IDENTITY_REGISTRAR",
            "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        }
        seed_row = dict(seed_fields)
        seed_row["allowed_formal_history_domains"] = []
        seed_row["registration_digest"] = digest_of(
            "TrustedIdentityRegistration", seed_fields)
        self.store.insert_row("trusted_identity_registration", seed_row)
        registrar = {
            "principal_id": "registrar-r21",
            "principal_kind": "CMD_IDENTITY_REGISTRAR",
            "identity_registration_id": "idir-seed-registrar-r21"}

        def ident(pid, kind):
            return self.svc.register_identity(
                principal_id=pid, principal_kind=kind,
                environment_scope=scope, db_role_name=f"role_{pid}",
                credential_binding_ref=f"cred-{pid}",
                identity_provider_ref="isolated-probe-idp",
                registrar=registrar)

        self.producer = ident("producer-r21", "SYSTEM_PROPOSAL_PRODUCER")
        self.manual = ident("manual-r21", "MANUAL_PROPOSER")
        self.builder = ident("builder-r21", "CMD_DRAFT_BUILDER")
        self.analyst = ident("analyst-r21", "ANALYST_REVIEWER")
        self.approver = ident("approver-r21", "OWNER_APPROVER")
        self.executor = ident("executor-r21", "CMD_EXECUTOR")
        self.auditor = ident("auditor-r21", "CMD_FAILURE_AUDITOR")

    # -- spec construction (probe pattern) ----------------------

    def _seed_fixed_asset(self, content):
        from source_adapters.market.cmd_postgres import (
            seed_isolated_fixed_asset)
        port = self.fixed_asset_port
        existing = port(content["asset_ref"], content["version_ref"])
        if existing is None:
            seed_isolated_fixed_asset(
                self.store, content["asset_ref"],
                content["version_ref"], content)
        elif existing != content:
            raise AssertionError("fixed asset reseeded differently")

    def _bind_baseline_scope_assets(self, specs):
        from engines.cmd_engine.write_set import (
            scope_asset_content_digest)
        for record in specs["LIVE_SCOPE"].get("records") or []:
            if record.get("record_kind") != "SCOPE_RECORD":
                continue
            content = {
                "asset_ref": record["source_asset_ref"],
                "version_ref": record["source_version_ref"],
                "member_root_ids": list(record["member_root_ids"]),
                "member_stock_ids": list(
                    record["member_stock_ids"]),
                "root_member_mapping_ref":
                    record["root_member_mapping_ref"],
                "source_as_of": record["source_as_of"],
                "source_cutoff_at": record["source_cutoff_at"],
            }
            record["source_digest"] = scope_asset_content_digest(
                content)
            self._seed_fixed_asset(content)
        for fact in specs["LIVE_SCOPE"].get(
                "source_fact_bodies") or []:
            if fact.get("object_kind") != "SCOPE_RECORD":
                continue
            fact["body_digest"] = sha256_hex(canonical_encode(
                tuple(sorted(
                    (k, _spec_norm(v))
                    for k, v in fact["typed_body"].items()))))
        return specs

    def _attest_specs(self, specs):
        from engines.cmd_engine.write_set import (
            _canonical_key_order, _initialization_section)
        prev_trade_date = self.calendar_port(TRADE_DATE)[1]
        registry_records = list(
            specs["REGISTRY_LIVE_IDENTITY"].get("records") or [])
        shared_role_records = list(
            specs["SAME_DAY_ROLE_AS_OF_T"].get("records") or [])
        for domain, spec in specs.items():
            coverage = spec.get("baseline_coverage") or {}
            enumeration = coverage.get("coverage_enumeration") or {}
            if enumeration.get("enumeration_status") != "VERIFIED":
                continue
            section = _initialization_section(
                domain, list(spec.get("records") or []),
                registry_records=registry_records,
                shared_role_records=shared_role_records,
                prev_trade_date=prev_trade_date,
                business_date=TRADE_DATE)
            keys = sorted(
                {tuple(k) for k in section["universe_keys"]},
                key=_canonical_key_order)
            spec["baseline_coverage"] = {
                "coverage_enumeration": {
                    "enumeration_status": "VERIFIED",
                    "enumeration_source_ref": (
                        f"r21-init-enumeration:{domain}:"
                        f"{TRADE_DATE}"),
                    "enumeration_source_digest": sha256_hex(
                        canonical_encode(tuple(keys))),
                    "enumerated_object_keys": [
                        {"domain": domain, "components": list(k)}
                        for k in keys],
                    "enumeration_is_empty": len(keys) == 0}}
        return specs

    def specs(self, *, scope_digest=None):
        live = {
            "record_kind": "REGISTRY_RECORD",
            "mainline_id": ML,
            "canonical_subject_key": "root-r21-1",
            "identity_cycle_id": CYCLE,
            "is_live": True,
            "identity_status": "confirmed",
            "current_scope_version": SCOPE_V,
            "valid_from": BASELINE_ORIGIN_DATE,
            "valid_to": None,
        }
        scope_rec = {
            "record_kind": "SCOPE_RECORD",
            "mainline_id": ML,
            "identity_cycle_id": CYCLE,
            "scope_version": SCOPE_V,
            "member_root_ids": ["root-r21-1", "root-r21-2"],
            "member_stock_ids": ["000777.SZ", "000778.SZ"],
            "scope_members_verified": True,
            "member_overrides": [],
            "source_asset_ref": "asset-scope-r21",
            "source_version_ref": "v1",
            "source_digest": "0" * 64,
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
            "root_member_mapping_ref": "asset-scope-r20:mapping",
            "valid_from": BASELINE_ORIGIN_DATE,
            "valid_to": None,
        }
        tenure = {
            "record_kind": "ROLE_TENURE",
            "role_record_id": "tenure-r21-base",
            "mainline_id": ML,
            "identity_cycle_id": CYCLE,
            "role_type": "FORMAL_LEADER",
            "stock_id": "000777.SZ",
            "valid_from": "2026-12-10",
            "valid_to": None,
            "effective_from": "2026-12-10",
            "revoked_or_replaced_trade_date": None,
            "revoked_cmd_applied_at": None,
            "ended_trade_date": None,
            "ended_cmd_applied_at": None,
        }
        fade = {
            "record_kind": "FADE_CONFIRMATION_EVENT",
            "fade_event_id": "fade-r21-base",
            "mainline_id": ML,
            "identity_cycle_id": CYCLE,
            "business_effective_date": "2026-12-16",
            "candidate_asset_ref": "asset-fade-r21-base",
            "candidate_version_ref": "v1",
            "candidate_digest": "c" * 64,
            "candidate_live_snapshot_version": "snap-r21-base",
            "candidate_scope_version": SCOPE_V,
            "evidence_refs": ["ev-r21-base"],
        }
        annotation = {
            "record_kind": "MAINLINE_ANNOTATION",
            "annotation_id": "ann-r21-base",
            "mainline_id": ML,
            "identity_cycle_id": CYCLE,
            "annotation_kind": "OBSERVATION",
            "business_effective_date": "2026-12-16",
            "evidence_refs": ["ev-r21-base"],
            "proposal_ref": "prop-r21-base",
            "proposal_digest": "d" * 64,
        }
        hist_digest = source_asset_content_digest("asset-hist-r21", ())
        specs = {
            "REGISTRY_LIVE_IDENTITY": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [live],
                "source_asset_refs": ("asset-hist-r21",),
                "source_digests": (hist_digest,),
                "historical_entries": [],
                "source_enum_keys": [],
                "source_fact_bodies": [_mk_fact(
                    "REGISTRY_LIVE_IDENTITY", (ML,), ML, live)],
                "baseline_coverage": _COVERAGE,
            },
            "LIVE_SCOPE": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [scope_rec],
                "source_asset_refs": ("asset-scope-r21",),
                "source_digests": ("0" * 64,),
                "source_fact_bodies": [_mk_fact(
                    "LIVE_SCOPE", (ML,), SCOPE_V, scope_rec)],
                "baseline_coverage": _COVERAGE,
            },
            "PRIOR_ROLE_T_MINUS_1": {
                "kind": "DERIVED_SHARED_BASELINE", "records": [],
                "source_asset_refs": ("asset-role-r21",),
                "source_digests": (
                    sha256_hex(b"asset-role-r21"),),
                "baseline_coverage": _COVERAGE,
                "shared_role_baseline_ref": None,
            },
            "SAME_DAY_ROLE_AS_OF_T": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [tenure],
                "source_asset_refs": ("asset-role-r21",),
                "source_digests": (
                    sha256_hex(b"asset-role-r21"),),
                "source_fact_bodies": [_mk_fact(
                    "SAME_DAY_ROLE_AS_OF_T",
                    (ML, CYCLE, "FORMAL_LEADER"),
                    "tenure-r21-base", tenure)],
                "baseline_coverage": _COVERAGE,
            },
            "ACTIVE_POOL_T_MINUS_1": {
                "kind": "VERIFIED_LEGAL_EMPTY", "records": [],
                "source_asset_refs": ("asset-pool-r21",),
                "source_digests": (
                    sha256_hex(b"asset-pool-r21"),),
                "baseline_coverage": _COVERAGE,
            },
            "FORMAL_FADE_CMD": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [fade],
                "source_asset_refs": ("asset-fade-r21",),
                "source_digests": (
                    sha256_hex(b"asset-fade-r21"),),
                "source_fact_bodies": [_mk_fact(
                    "FORMAL_FADE_CMD", (ML, CYCLE),
                    "fade-r21-base", fade)],
                "baseline_coverage": _COVERAGE,
            },
            "FORMAL_ANNOTATION": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [annotation],
                "source_asset_refs": ("asset-annot-r21",),
                "source_digests": (
                    sha256_hex(b"asset-annot-r21"),),
                "source_fact_bodies": [_mk_fact(
                    "FORMAL_ANNOTATION", (ML, CYCLE),
                    "ann-r21-base", annotation)],
                "baseline_coverage": _COVERAGE,
            },
        }
        self._bind_baseline_scope_assets(specs)
        if scope_digest is not None:
            # Caller-consistent tamper: the record and its fact
            # body agree with each other; only the fixed asset
            # behind the ref disagrees (R2-04 registration leg).
            scope_rec["source_digest"] = scope_digest
            specs["LIVE_SCOPE"]["source_fact_bodies"] = [_mk_fact(
                "LIVE_SCOPE", (ML,), SCOPE_V, scope_rec)]
        self._attest_specs(specs)
        return specs

    def register(self, *, ledger_as_of=T1_WATERMARK, specs=None):
        return self.svc.register_initialization_baselines(
            actor=self.builder, run_scope=f"r21-{os.getpid()}",
            trade_date=TRADE_DATE, ledger_as_of=ledger_as_of,
            initialization_manifest_id="init-manifest-r21",
            domain_specs=specs if specs is not None else self.specs())

    # -- command chain (probe pattern) ---------------------------

    def _latest_version(self, domain):
        rows = self.store.fetch_rows(
            "snapshot_version_registry", {"snapshot_domain": domain})
        if not rows:
            return None, None
        row = sorted(rows, key=lambda r: r["revision"])[-1]
        env_row = self.store.fetch_one(
            "formal_history_snapshot",
            {"snapshot_domain": domain,
             "snapshot_version": row["snapshot_version"]})
        return row["snapshot_version"], env_row["snapshot"][
            "trade_date"]

    def _expectations(self, command_kind):
        row54 = derive_section54_row(command_kind)
        expectations = []
        for domain in row54.produced_snapshot_domains:
            parent, _td = self._latest_version(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "PRODUCED_IN_TRANSACTION", "APPLIED_LOCAL_DATE",
                None, None, parent, "SAME_LEDGER_AS_OF"))
        for domain in row54.carried_companion_domains:
            version, trade_date = self._latest_version(domain)
            expectations.append((
                domain, _ROLE_FOR_DOMAIN[domain],
                SNAPSHOT_AS_OF_BASIS[domain],
                "CARRIED_VERSION", "EXPLICIT_DATE",
                trade_date, version, None,
                "CARRIED_PRIOR_WATERMARK"))
        return tuple(expectations), row54

    def _signed_fields(self, fields, calendar_prev=None):
        fields["expected_effect_specs"] = spec_signature(
            fields["command_kind"], fields["typed_payload"],
            business_effective_date=fields[
                "business_effective_date"],
            calendar_prev=calendar_prev,
            derivation_context=self.svc._derivation_context(fields))
        inc, _exc = DIGEST_KEY_SETS["CMD-COMMAND-DIGEST-v1"]
        fields["draft_digest"] = digest_of(
            "CMD-COMMAND-DIGEST-v1", {k: fields[k] for k in inc})
        return fields

    def chain(self, *, command_id, command_kind, proposal_kwargs,
              enqueue_kwargs, typed_payload,
              business_date=date(2026, 12, 18),
              target_identity_key=ML):
        prop = self.svc.register_proposal(**proposal_kwargs)
        enq = self.svc.enqueue(
            command_kind=command_kind,
            proposal_ref=prop["registration_id"], actor=self.builder,
            **enqueue_kwargs)
        review = self.svc.submit_review(
            proposal_ref=prop["registration_id"],
            proposal_version=proposal_kwargs["proposal_version"],
            proposal_digest=proposal_kwargs["proposal_digest"],
            decision="CONFIRMED", reviewer=self.analyst,
            evidence_refs=(f"ev-{command_id}",))
        expectations, row54 = self._expectations(command_kind)
        draft = _fields(
            command_id=command_id, command_kind=command_kind,
            queue_version_id=enq["queue_version_id"],
            proposal_ref=prop["registration_id"],
            proposal_version=proposal_kwargs["proposal_version"],
            proposal_digest=proposal_kwargs["proposal_digest"],
            submitter=self.builder, binding=self.binding,
            target_domain=row54.target_domain,
            affected_domains=row54.affected_domains,
            review_ref=review["review_id"],
            typed_payload=typed_payload,
            companion_expectations=expectations,
            business_date=business_date,
            target_identity_key=target_identity_key)
        calendar_prev = None
        if command_kind == "REPLACE_ROLE":
            calendar_prev = self.calendar_port(
                business_date.isoformat())[1]
        self.svc.register_draft(
            draft_fields=self._signed_fields(
                draft, calendar_prev=calendar_prev),
            builder=self.builder)
        self.svc.approve(command_id=command_id, owner=self.approver,
                         decision="APPROVED")
        return self.svc.execute(command_id=command_id,
                                executor=self.executor,
                                auditor=self.auditor,
                                builder=self.builder)

    def system_proposal(self, pid, kind, module, digest_ch, **extra):
        kwargs = {
            "exact_key": ExactProposalKey(module, pid, "asset-v1"),
            "proposal_kind": kind, "proposal_source_kind": "SYSTEM",
            "proposal_version": 1,
            "proposal_digest": digest_ch * 64,
            "producer_module": module, "producer": self.producer,
        }
        kwargs.update(extra)
        return kwargs

    def manual_proposal(self, command_kind, pid, digest_ch,
                        subject_ref):
        mp = self.svc.register_manual_proposal(
            command_kind=command_kind, proposer=self.manual,
            physical_subject_ref=subject_ref,
            payload={"note": f"r21-{pid}"},
            payload_digest=digest_ch * 64,
            evidence_refs=(f"ev-{pid}",))
        kwargs = {
            "exact_key": ExactProposalKey(
                "MANUAL_PROPOSER", pid, mp["manual_proposal_id"]),
            "proposal_kind": command_kind,
            "proposal_source_kind": "MANUAL",
            "proposal_version": 1, "proposal_digest": digest_ch * 64,
            "producer_module": "MANUAL_PROPOSER",
            "producer": self.manual,
            "target_identity_key": subject_ref,
        }
        return kwargs, mp

    def envelope(self, domain):
        version, _td = self._latest_version(domain)
        row = self.store.fetch_one(
            "formal_history_snapshot",
            {"snapshot_domain": domain, "snapshot_version": version})
        return row["snapshot"]


@unittest.skipUnless(
    os.environ.get("ALPHAPILOT_CMD_SLICE2_PROBE") == "1",
    "ALPHAPILOT_CMD_SLICE2_PROBE=1 required")


def _establish_b(env):
    from engines.cmd_engine.write_set import (
        scope_asset_content_digest)
    content = {
        "asset_ref": "asset-scope-r21-b",
        "version_ref": "v1",
        "member_root_ids": ["root-b1"],
        "member_stock_ids": ["000901.SZ"],
        "root_member_mapping_ref": "asset-scope-r21-b:mapping",
        "source_as_of": "2026-12-18T00:00:00+00:00",
        "source_cutoff_at": "2026-12-18T23:59:59+00:00",
    }
    env._seed_fixed_asset(content)
    out = env.chain(
        command_id="cmd-r21-establish-b",
        command_kind="ESTABLISH_MAINLINE",
        proposal_kwargs=env.system_proposal(
            "prop-r21-establish-b", "PROPOSE_NEW_MAINLINE",
            "M08", "1",
            identity_classification="FIRST_TIME",
            recommendation_action="PROPOSE_NEW_MAINLINE",
            target_identity_key="cmd-test-ml-r21-b"),
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "1" * 64,
            "root_identity_refs": ("root-b1",)},
        typed_payload=(
            ("root_identity_refs", ("root-b1",)),
            ("member_root_ids", ("root-b1",)),
            ("member_stock_ids", ("000901.SZ",)),
            ("mainline_id", "cmd-test-ml-r21-b"),
            ("canonical_subject_key", "root-b1"),
            ("source_asset_ref", "asset-scope-r21-b"),
            ("source_version_ref", "v1"),
            ("source_digest",
             scope_asset_content_digest(content)),
            ("source_as_of", "2026-12-18T00:00:00+00:00"),
            ("source_cutoff_at", "2026-12-18T23:59:59+00:00"),
            ("root_member_mapping_ref",
             "asset-scope-r21-b:mapping"),
            ("evidence_refs", ("ev-r21-establish-b",))),
        target_identity_key="cmd-test-ml-r21-b")
    assert out["state"] == "APPLIED", out
    rows = [r for r in env.store.fetch_rows(
        "domain_event_ledger", {})
        if r["event_kind"] == "REGISTRY_RECORD"
        and r["event_body"]["mainline_id"] == "cmd-test-ml-r21-b"]
    return rows[0]["event_body"]["identity_cycle_id"]


def _exit_live(env, *, basis, related, cid_suffix):
    kwargs, _mp = env.manual_proposal(
        "EXIT_LIVE", f"prop-r21-exit-{cid_suffix}", "6", ML)
    typed = [
        ("mainline_id", ML),
        ("exit_basis_kind", basis),
        ("active_pool_segment_ids", ()),
        ("evidence_refs", (f"ev-r21-exit-{cid_suffix}",)),
    ]
    if related is not None:
        typed.insert(2, ("related_fade_event_ref", related))
    return env.chain(
        command_id=f"cmd-r21-exit-{cid_suffix}",
        command_kind="EXIT_LIVE",
        proposal_kwargs=kwargs,
        enqueue_kwargs={
            "proposal_version": 1, "proposal_digest": "6" * 64,
            "subject_key_parts": {
                "mainline_id": ML, "identity_cycle_id": CYCLE}},
        typed_payload=tuple(typed))


class CrossDomainCombinedProofDbTest(unittest.TestCase):

    def test_growth_explained_across_domains(self):
        env = _Env("xdom")
        env.register()
        cycle_b = _establish_b(env)

        # REPLACE the baseline leader of ML: proves the
        # derivation seeding (supplement 1) AND produces the
        # SAME_DAY envelope over the grown universe (item 1).
        out = env.chain(
            command_id="cmd-r21-replace",
            command_kind="REPLACE_ROLE",
            proposal_kwargs=env.system_proposal(
                "prop-r21-replace", "LEADER_REPLACEMENT_PROPOSAL",
                "M10", "b"),
            enqueue_kwargs={
                "proposal_version": 1,
                "proposal_digest": "b" * 64,
                "subject_key_parts": {
                    "mainline_id": ML, "identity_cycle_id": CYCLE,
                    "role_type": "FORMAL_LEADER",
                    "target_tenure_id": "tenure-r21-base"}},
            typed_payload=(
                ("mainline_id", ML),
                ("role_type", "FORMAL_LEADER"),
                ("old_role_record_id", "tenure-r21-base"),
                ("new_stock_id", "000778.SZ"),
                ("prev_trading_day", "2026-12-17"),
                ("trading_calendar_ref", "trade_calendar:SSE"),
                ("evidence_refs", ("ev-r21-replace",))))
        self.assertEqual(out["state"], "APPLIED", out)
        sd = env.envelope("SAME_DAY_ROLE_AS_OF_T")
        self.assertEqual(sd["coverage_status"], "VERIFIED", sd)
        self.assertIn(
            "+ledger@",
            sd["coverage_enumeration"]["enumeration_source_ref"])

        # ANNOTATE the new mainline: the FORMAL_ANNOTATION
        # envelope's universe is the companion live cycle set.
        kwargs, mp = env.manual_proposal(
            "ANNOTATE_MAINLINE", "prop-r21-annotate-b", "8",
            "cmd-test-ml-r21-b")
        out = env.chain(
            command_id="cmd-r21-annotate-b",
            command_kind="ANNOTATE_MAINLINE",
            proposal_kwargs=kwargs,
            enqueue_kwargs={
                "proposal_version": 1,
                "proposal_digest": "8" * 64,
                "subject_key_parts": {
                    "mainline_id": "cmd-test-ml-r21-b",
                    "identity_cycle_id": cycle_b,
                    "annotation_kind": "OBSERVATION"}},
            typed_payload=(
                ("mainline_id", "cmd-test-ml-r21-b"),
                ("annotation_kind", "OBSERVATION"),
                ("proposal_ref", mp["manual_proposal_id"]),
                ("proposal_digest", "8" * 64),
                ("evidence_refs", ("ev-r21-annotate-b",))),
            target_identity_key="cmd-test-ml-r21-b")
        self.assertEqual(out["state"], "APPLIED", out)
        ann = env.envelope("FORMAL_ANNOTATION")
        self.assertEqual(ann["coverage_status"], "VERIFIED", ann)
        self.assertIn(
            "+ledger@",
            ann["coverage_enumeration"][
                "enumeration_source_ref"])

        # EXIT_LIVE on ML citing the baseline fade: the
        # FORMAL_FADE_CMD envelope's universe is the identity
        # ledger's full cycle set.
        out = _exit_live(
            env, basis="CONFIRMED_FORMAL_FADE",
            related="fade-r21-base", cid_suffix="main")
        self.assertEqual(out["state"], "APPLIED", out)
        fade = env.envelope("FORMAL_FADE_CMD")
        self.assertEqual(
            fade["coverage_status"], "VERIFIED", fade)
        self.assertIn(
            "+ledger@",
            fade["coverage_enumeration"][
                "enumeration_source_ref"])


class BaselineExitDuplicateDbTest(unittest.TestCase):

    def test_exit_live_blocked_when_baseline_carries_exit(self):
        env = _Env("exitdup")
        specs = env.specs()
        exit_record = {
            "record_kind": "LIVE_EXIT_EVENT",
            "live_exit_event_id": "lexit-r21-base",
            "mainline_id": ML,
            "identity_cycle_id": CYCLE,
            "business_effective_date": "2026-12-16",
            "exit_basis_kind": "OWNER_APPROVED_NON_FADE",
            "related_fade_event_ref": None,
            "evidence_refs": ["ev-r21-baseline-exit"],
        }
        specs["FORMAL_FADE_CMD"]["records"] = [exit_record]
        specs["FORMAL_FADE_CMD"]["source_fact_bodies"] = [
            _mk_fact("FORMAL_FADE_CMD", (ML, CYCLE),
                     "lexit-r21-base", exit_record)]
        env.register(specs=specs)
        out = _exit_live(
            env, basis="OWNER_APPROVED_NON_FADE", related=None,
            cid_suffix="dup")
        self.assertEqual(out["state"], "BLOCKED", out)
        self.assertIn("LIVE_EXIT_ALREADY_PRESENT",
                      out["failure_code"])


class PairingGuardDbTest(unittest.TestCase):

    def test_double_active_tenure_slot_refused(self):
        env = _Env("pairdbl")
        specs = env.specs()
        tenure = specs["SAME_DAY_ROLE_AS_OF_T"]["records"][0]
        twin = dict(tenure, role_record_id="tenure-r21-twin")
        specs["SAME_DAY_ROLE_AS_OF_T"]["records"] = [
            tenure, twin]
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_TENURE_DOUBLE_ACTIVE",
                      str(caught.exception))

    def test_ghost_cycle_fade_record_refused(self):
        env = _Env("pairghostf")
        specs = env.specs()
        fade = dict(
            specs["FORMAL_FADE_CMD"]["records"][0],
            identity_cycle_id="cmd-test-ml-r21:cycle-ghost",
            fade_event_id="fade-r21-ghost")
        specs["FORMAL_FADE_CMD"]["records"] = [fade]
        specs["FORMAL_FADE_CMD"]["source_fact_bodies"] = [
            _mk_fact("FORMAL_FADE_CMD",
                     (ML, "cmd-test-ml-r21:cycle-ghost"),
                     "fade-r21-ghost", fade)]
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_RECORD_CYCLE_UNPAIRED",
                      str(caught.exception))

    def test_ghost_cycle_tenure_refused(self):
        env = _Env("pairghostt")
        specs = env.specs()
        tenure = dict(
            specs["SAME_DAY_ROLE_AS_OF_T"]["records"][0],
            identity_cycle_id="cmd-test-ml-r21:cycle-ghost")
        specs["SAME_DAY_ROLE_AS_OF_T"]["records"] = [tenure]
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_RECORD_CYCLE_UNPAIRED",
                      str(caught.exception))


class WatermarkDbTest(unittest.TestCase):

    def test_missing_and_malformed_watermark_refused(self):
        env = _Env("wm1")
        with self.assertRaises(CmdContractError) as caught:
            env.register(ledger_as_of=None)
        self.assertIn("INITIALIZATION_LEDGER_AS_OF_REQUIRED",
                      str(caught.exception))
        with self.assertRaises(CmdContractError) as caught:
            env.register(ledger_as_of="2026-12-16")
        self.assertIn("INITIALIZATION_LEDGER_AS_OF_MALFORMED",
                      str(caught.exception))
        self.assertEqual(
            env.store.count_rows("initialization_baseline"), 0)

    def test_future_watermark_refused(self):
        env = _Env("wm2")
        with self.assertRaises(CmdContractError) as caught:
            env.register(ledger_as_of=datetime(
                2027, 1, 5, tzinfo=timezone.utc))
        self.assertIn("LEDGER_AS_OF_AFTER_ASSEMBLY_CLOCK",
                      str(caught.exception))
        self.assertEqual(
            env.store.count_rows("initialization_baseline"), 0)

    def test_all_domains_carry_manifest_watermark(self):
        env = _Env("wm3")
        env.register()
        from engines.cmd_engine.write_set import (
            SEVEN_FORMAL_DOMAINS)
        for domain in SEVEN_FORMAL_DOMAINS:
            envelope = env.envelope(domain)
            self.assertEqual(
                envelope["ledger_as_of"],
                T1_WATERMARK.isoformat(), domain)


class DerivationAndReduceDbTest(unittest.TestCase):

    def test_baseline_leader_replace_applies(self):
        env = _Env("repl")
        env.register()
        out = env.chain(
            command_id="cmd-r21-replace-only",
            command_kind="REPLACE_ROLE",
            proposal_kwargs=env.system_proposal(
                "prop-r21-replace-only",
                "LEADER_REPLACEMENT_PROPOSAL", "M10", "b"),
            enqueue_kwargs={
                "proposal_version": 1,
                "proposal_digest": "b" * 64,
                "subject_key_parts": {
                    "mainline_id": ML, "identity_cycle_id": CYCLE,
                    "role_type": "FORMAL_LEADER",
                    "target_tenure_id": "tenure-r21-base"}},
            typed_payload=(
                ("mainline_id", ML),
                ("role_type", "FORMAL_LEADER"),
                ("old_role_record_id", "tenure-r21-base"),
                ("new_stock_id", "000778.SZ"),
                ("prev_trading_day", "2026-12-17"),
                ("trading_calendar_ref", "trade_calendar:SSE"),
                ("evidence_refs", ("ev-r21-replace-only",))))
        self.assertEqual(out["state"], "APPLIED", out)

    def test_tampered_baseline_tenure_fails_closed(self):
        from psycopg2.extras import Json as Jsonb
        env = _Env("tamper")
        env.register()
        rows = env.store.fetch_rows(
            "initialization_baseline",
            {"environment_binding_digest": env.scope,
             "snapshot_domain": "SAME_DAY_ROLE_AS_OF_T"})
        row = rows[0]
        payload = row["baseline_payload"]
        payload["baseline_records"][0]["role_record_id"] = 123
        with env.store._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"UPDATE {env.store._table('initialization_baseline')} "
                    "SET baseline_payload = %s "
                    "WHERE baseline_id = %s",
                    (Jsonb(payload), row["baseline_id"]))
            conn.commit()
        with self.assertRaises(Exception) as caught:
            env.chain(
                command_id="cmd-r21-appoint-after-tamper",
                command_kind="APPOINT_ROLE",
                proposal_kwargs=env.system_proposal(
                    "prop-r21-appoint-after-tamper",
                    "FIRST_TIME_LEADER_CANDIDATE", "M10", "2"),
                enqueue_kwargs={
                    "proposal_version": 1,
                    "proposal_digest": "2" * 64,
                    "subject_key_parts": {
                        "mainline_id": ML,
                        "identity_cycle_id": CYCLE,
                        "role_type": "FORMAL_LEADER",
                        "previous_tenure_id": None}},
                typed_payload=(
                    ("mainline_id", ML),
                    ("role_type", "FORMAL_LEADER"),
                    ("new_stock_id", "000777.SZ"),
                    ("trading_calendar_ref",
                     "trade_calendar:SSE"),
                    ("evidence_refs",
                     ("ev-r21-appoint-after-tamper",))))
        chain_text = []
        exc = caught.exception
        while exc is not None:
            chain_text.append(str(exc))
            exc = exc.__cause__ or exc.__context__
        self.assertIn("fails closed", " | ".join(chain_text))


class FixedAssetSeedingDbTest(unittest.TestCase):

    def test_duplicate_seeding_fails_and_first_content_stays(
            self):
        # 7886681103 item 2, duplicate-seeding leg: a fixed
        # asset version is immutable -- reseeding the same
        # (asset_ref, version_ref) with different content
        # fails on the storage primary key, and the read port
        # keeps returning the first content.
        env = _Env("dupseed")
        content = {
            "asset_ref": "asset-scope-r21-dup",
            "version_ref": "v1",
            "member_root_ids": ["root-d1"],
            "member_stock_ids": ["000901.SZ"],
            "root_member_mapping_ref":
                "asset-scope-r21-dup:mapping",
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
        }
        env._seed_fixed_asset(content)
        from source_adapters.market.cmd_postgres import (
            seed_isolated_fixed_asset)
        with self.assertRaises(Exception):
            seed_isolated_fixed_asset(
                env.store, "asset-scope-r21-dup", "v1",
                dict(content, member_root_ids=["root-other"]))
        self.assertEqual(
            env.fixed_asset_port("asset-scope-r21-dup", "v1"),
            content)


class ScopeAssetMalformedDbTest(unittest.TestCase):

    def test_baseline_scope_asset_scalar_members_refused(self):
        env = _Env("scopemal")
        content = {
            "asset_ref": "asset-scope-r21-mal",
            "version_ref": "v1",
            "member_root_ids": 123,
            "member_stock_ids": ["000777.SZ"],
            "root_member_mapping_ref":
                "asset-scope-r21-mal:mapping",
            "source_as_of": "2026-12-17T00:00:00+00:00",
            "source_cutoff_at": "2026-12-17T23:59:59+00:00",
        }
        env._seed_fixed_asset(content)
        specs = env.specs()
        record = specs["LIVE_SCOPE"]["records"][0]
        record["source_asset_ref"] = "asset-scope-r21-mal"
        record["source_version_ref"] = "v1"
        record["source_digest"] = "0" * 64
        record["root_member_mapping_ref"] = (
            "asset-scope-r21-mal:mapping")
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("SCOPE_SOURCE_ASSET_UNREADABLE",
                      str(caught.exception))


def _pool_record(**overrides):
    record = {
        "record_kind": "POOL_QUALIFICATION_RECORD",
        "qualification_segment_id": "poolseg-r21-base",
        "previous_qualification_segment_id": None,
        "qualification_key": {
            "stock_id": "000777.SZ", "domain_type": "MAINLINE",
            "domain_id": ML, "path_id": "PATH_GENE"},
        "entry_trade_date": "2026-12-16",
        "admitted_trade_date": "2026-12-16",
        "origin_attribution": "attr-r21-pool",
        "related_observation_ref": None,
        "scope_version_ref": SCOPE_V,
        "identity_cycle_id": CYCLE,
        "registry_identity_ref":
            "REGISTRY_LIVE_IDENTITY:v1",
        "is_effective": True,
    }
    record.update(overrides)
    return record


def _specs_with_pool(env, record):
    specs = env.specs()
    qkey = record["qualification_key"]
    specs["ACTIVE_POOL_T_MINUS_1"] = {
        "kind": "CONSTRUCTED_RECORDS",
        "records": [record],
        "source_asset_refs": ("asset-pool-r21",),
        "source_digests": (sha256_hex(b"asset-pool-r21"),),
        "source_fact_bodies": [_mk_fact(
            "ACTIVE_POOL_T_MINUS_1",
            (qkey["stock_id"], qkey["domain_type"],
             qkey["domain_id"], qkey["path_id"]),
            record["qualification_segment_id"], record)],
        "baseline_coverage": _COVERAGE,
    }
    env._attest_specs(specs)
    return specs


class PoolPairingGuardDbTest(unittest.TestCase):

    def test_paired_pool_segment_registers(self):
        env = _Env("poolpairok")
        specs = _specs_with_pool(env, _pool_record())
        env.register(specs=specs)
        rows = env.store.fetch_rows(
            "snapshot_version_registry",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"})
        self.assertEqual(len(rows), 1, rows)

    def test_ghost_pool_segment_refused_zero_rows(self):
        env = _Env("poolghost")
        ghost_key = {
            "stock_id": "000777.SZ", "domain_type": "MAINLINE",
            "domain_id": "cmd-test-ml-ghost",
            "path_id": "PATH_GENE"}
        record = _pool_record(
            qualification_segment_id="poolseg-b8a-ghost",
            qualification_key=ghost_key,
            identity_cycle_id="cmd-test-ml-ghost:cycle-1")
        specs = _specs_with_pool(env, record)
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_POOL_IDENTITY_UNPAIRED",
                      str(caught.exception))
        self.assertEqual(env.store.fetch_rows(
            "snapshot_version_registry",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"}), [])
        self.assertEqual(env.store.fetch_rows(
            "snapshot_production_registration",
            {"environment_binding_digest":
             env.binding.binding_digest}), [])

    def test_pool_registry_ref_unpaired_refused(self):
        env = _Env("poolrefghost")
        record = _pool_record(
            registry_identity_ref="cmd-test-ml-ghost")
        specs = _specs_with_pool(env, record)
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_POOL_REGISTRY_REF_UNPAIRED",
                      str(caught.exception))

    def test_pool_registry_ref_ghost_suffix_refused(self):
        env = _Env("poolrefghost2")
        record = _pool_record(
            registry_identity_ref=
            "REGISTRY_LIVE_IDENTITY:cmd-test-ml-ghost")
        specs = _specs_with_pool(env, record)
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_POOL_REGISTRY_REF_UNPAIRED",
                      str(caught.exception))
        self.assertEqual(env.store.fetch_rows(
            "snapshot_version_registry",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"}), [])
        self.assertEqual(env.store.fetch_rows(
            "snapshot_production_registration",
            {"environment_binding_digest":
             env.binding.binding_digest}), [])

    def test_pool_registry_ref_unknown_version_refused(self):
        env = _Env("poolrefghost3")
        record = _pool_record(
            registry_identity_ref=
            "REGISTRY_LIVE_IDENTITY:v9-nonexistent")
        specs = _specs_with_pool(env, record)
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_POOL_REGISTRY_REF_UNPAIRED",
                      str(caught.exception))
        self.assertEqual(env.store.fetch_rows(
            "snapshot_version_registry",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"}), [])
        self.assertEqual(env.store.fetch_rows(
            "snapshot_production_registration",
            {"environment_binding_digest":
             env.binding.binding_digest}), [])

    def test_pool_scope_ref_unpaired_refused(self):
        env = _Env("poolscopeghost")
        record = _pool_record(
            scope_version_ref=f"scope:{ML}:{CYCLE}:v9")
        specs = _specs_with_pool(env, record)
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn("BASELINE_POOL_SCOPE_UNPAIRED",
                      str(caught.exception))




class PoolBodyDateGuardDbTest(unittest.TestCase):
    """Batch 11 (Codex round-3 B3-01) real-database leg:
    each bad variant is refused at registration with its
    SELF-CHOSEN code and zero rows in the ACTIVE_POOL
    baseline registry / envelope / production-registration /
    projection tables, public untouched.  The pure-function
    leg lives in tests/unit/test_cmd_slice2_r21.py
    (PoolBodyDateGuardTest).  On 8ccff1c every variant below
    registers, so the class is red there."""

    def _refused(self, tag, record, code):
        env = _Env(tag)
        specs = _specs_with_pool(env, record)
        with self.assertRaises(CmdContractError) as caught:
            env.register(specs=specs)
        self.assertIn(code, str(caught.exception))
        self.assertEqual(env.store.fetch_rows(
            "snapshot_version_registry",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"}), [])
        self.assertEqual(env.store.fetch_rows(
            "formal_history_snapshot",
            {"snapshot_domain": "ACTIVE_POOL_T_MINUS_1"}), [])
        self.assertEqual(env.store.fetch_rows(
            "snapshot_production_registration",
            {"environment_binding_digest":
             env.binding.binding_digest}), [])
        self.assertEqual(env.store.fetch_rows(
            "active_pool_segment_projection",
            {"environment_binding_digest":
             env.binding.binding_digest}), [])
        self.assertEqual(
            env.public_before, _public_snapshot(env.store))

    def test_entry_equal_trade_date_refused(self):
        self._refused(
            "b11entryeq",
            _pool_record(entry_trade_date="2026-12-17",
                         admitted_trade_date="2026-12-17"),
            "BASELINE_POOL_ENTRY_DATE_NOT_BEFORE_TRADE_DATE")

    def test_entry_after_trade_date_refused(self):
        self._refused(
            "b11entrygt",
            _pool_record(entry_trade_date="2026-12-18",
                         admitted_trade_date="2026-12-18"),
            "BASELINE_POOL_ENTRY_DATE_NOT_BEFORE_TRADE_DATE")

    def test_entry_not_a_date_refused(self):
        self._refused(
            "b11entrybad",
            _pool_record(entry_trade_date="not-a-date"),
            "BASELINE_POOL_ENTRY_DATE_INVALID")

    def test_entry_none_refused(self):
        self._refused(
            "b11entrynone",
            _pool_record(entry_trade_date=None),
            "BASELINE_POOL_ENTRY_DATE_INVALID")

    def test_admitted_mismatch_refused(self):
        self._refused(
            "b11admmis",
            _pool_record(admitted_trade_date="2026-12-15"),
            "BASELINE_POOL_ADMITTED_DATE_MISMATCH")

    def test_admitted_none_refused(self):
        self._refused(
            "b11admnone",
            _pool_record(admitted_trade_date=None),
            "BASELINE_POOL_ADMITTED_DATE_INVALID")

    def test_origin_blank_refused(self):
        self._refused(
            "b11origin",
            _pool_record(origin_attribution=" "),
            "BASELINE_POOL_ORIGIN_ATTRIBUTION_BLANK")

    def test_segment_id_blank_refused(self):
        self._refused(
            "b11segid",
            _pool_record(qualification_segment_id=" "),
            "BASELINE_POOL_SEGMENT_ID_BLANK")

    def test_previous_int_refused(self):
        self._refused(
            "b11prevint",
            _pool_record(
                previous_qualification_segment_id=7),
            "BASELINE_POOL_PREVIOUS_SEGMENT_ID_INVALID")

    def test_mainline_related_non_none_refused(self):
        self._refused(
            "b11mlrel",
            _pool_record(related_observation_ref="obs-1"),
            "BASELINE_POOL_OBSERVATION_REF_FRACTAL")

    def test_itb_registry_ref_non_none_refused(self):
        itb_key = {
            "stock_id": "600020.SH",
            "domain_type": "INDEPENDENT_TWO_BOARD",
            "domain_id": "INDEPENDENT_TWO_BOARD",
            "path_id": "PATH_INDEPENDENT_TWO_BOARD"}
        self._refused(
            "b11itbreg",
            _pool_record(
                qualification_key=itb_key,
                related_observation_ref="obs-rw-1",
                scope_version_ref=None, identity_cycle_id=None,
                registry_identity_ref=
                "REGISTRY_LIVE_IDENTITY:v1"),
            "BASELINE_POOL_COMPANION_REF_FRACTAL")

    def test_itb_related_none_refused(self):
        itb_key = {
            "stock_id": "600020.SH",
            "domain_type": "INDEPENDENT_TWO_BOARD",
            "domain_id": "INDEPENDENT_TWO_BOARD",
            "path_id": "PATH_INDEPENDENT_TWO_BOARD"}
        self._refused(
            "b11itbrel",
            _pool_record(
                qualification_key=itb_key,
                related_observation_ref=None,
                scope_version_ref=None, identity_cycle_id=None,
                registry_identity_ref=None),
            "BASELINE_POOL_OBSERVATION_REF_FRACTAL")

if __name__ == "__main__":
    unittest.main()
