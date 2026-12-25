"""CMD slice-2 round-13 Codex round-2 fix batch 7: real-database
regressions for the service-level items (Mira #15 comment
7885386117, corrected merged dispatch).

Environment gate ``ALPHAPILOT_CMD_SLICE2_PROBE=1`` (the same gate
as the slice-2 probe): every test runs the real CmdChainService
against a fresh isolated schema on 5434 / alphapilot_m12, public
untouched, no doubles at any layer.  The harness mirrors the
probe's own construction (identity chain, custodian-seeded
source / fixed assets, registrar-formula attestation).

Covered:

* R2-01 item 3 -- the T-1 watermark guard at the real
  registration entrance: a manifest watermark whose UTC+8 local
  date is the trade date itself, or later, refuses the whole
  initialization transaction with the batch-7 code
  T_MINUS_1_LEDGER_AS_OF_NOT_BEFORE_TRADE_DATE (SELF-CHOSEN:
  the design states the rule, not a literal code) and persists
  nothing; the day-before watermark registers cleanly.  On the
  baseline head bc392e67 the guard did not exist (the watermark
  was the assembly clock), so both refusals are red there.
* R2-02 -- baseline carrying + seeding: a registration whose
  SAME_DAY / FORMAL_FADE_CMD / FORMAL_ANNOTATION baselines
  carry real records retains those records in the produced
  initialization snapshots (no commands involved), and against
  the seeded state a duplicate APPOINT / CONFIRM_FADE /
  ANNOTATE finalises BLOCKED while an EXIT_LIVE citing the
  baseline fade APPLIES -- and its FORMAL_FADE_CMD envelope
  carries the combined attestation+ledger enumeration source
  (R2-01 item 4).  On bc392e67 the fade / annotation kinds had
  no carrier at all and the reducer seeded none of the three
  domains, so the whole class is red there.
* R2-04 (registration leg) -- a baseline Scope whose bound
  digest does not match the fixed asset behind its ref is
  refused at registration; on bc392e67 no such verification
  existed.
* R2-04 (command leg) -- an ESTABLISH whose Scope source
  asset is absent from fixed-asset storage finalises BLOCKED
  with a SCOPE_SOURCE_ASSET code; on bc392e67 the planner
  never consulted an asset port.
"""

from __future__ import annotations

import os
import unittest
from datetime import date, datetime, timedelta, timezone

from core.contracts.cmd import (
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

ML = "cmd-test-ml-r20"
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
        schema = f"cmd_iso_r20_{tag}_{os.getpid()}"
        self.store = CmdLedgerStore(schema=schema)
        if self.store.schema_exists():
            raise RuntimeError(f"schema {schema} already exists")
        self.public_before = _public_snapshot(self.store)
        assert self.public_before["cmd_tables_in_public"] == 0
        self.store.create_schema_and_tables()
        self.binding = self.store.derive_environment_binding(
            "ISOLATED", f"r20-{tag}-{os.getpid()}")
        self.calendar_port = build_m01_calendar_port()
        create_isolated_source_asset_storage(self.store)
        seed_isolated_source_asset(self.store, "asset-hist-r20", ())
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
            "credential_binding_ref": "cred-registrar-r20",
            "db_role_name": "role_registrar-r20",
            "environment_scope": scope,
            "identity_provider_ref": "isolated-probe-idp",
            "identity_registration_id": "idir-seed-registrar-r20",
            "principal_id": "registrar-r20",
            "principal_kind": "CMD_IDENTITY_REGISTRAR",
            "verified_at": datetime(2026, 12, 18, tzinfo=timezone.utc),
        }
        seed_row = dict(seed_fields)
        seed_row["allowed_formal_history_domains"] = []
        seed_row["registration_digest"] = digest_of(
            "TrustedIdentityRegistration", seed_fields)
        self.store.insert_row("trusted_identity_registration", seed_row)
        registrar = {
            "principal_id": "registrar-r20",
            "principal_kind": "CMD_IDENTITY_REGISTRAR",
            "identity_registration_id": "idir-seed-registrar-r20"}

        def ident(pid, kind):
            return self.svc.register_identity(
                principal_id=pid, principal_kind=kind,
                environment_scope=scope, db_role_name=f"role_{pid}",
                credential_binding_ref=f"cred-{pid}",
                identity_provider_ref="isolated-probe-idp",
                registrar=registrar)

        self.producer = ident("producer-r20", "SYSTEM_PROPOSAL_PRODUCER")
        self.manual = ident("manual-r20", "MANUAL_PROPOSER")
        self.builder = ident("builder-r20", "CMD_DRAFT_BUILDER")
        self.analyst = ident("analyst-r20", "ANALYST_REVIEWER")
        self.approver = ident("approver-r20", "OWNER_APPROVER")
        self.executor = ident("executor-r20", "CMD_EXECUTOR")
        self.auditor = ident("auditor-r20", "CMD_FAILURE_AUDITOR")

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
                        f"r20-init-enumeration:{domain}:"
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
            "canonical_subject_key": "root-r20-1",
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
            "member_root_ids": ["root-r20-1", "root-r20-2"],
            "member_stock_ids": ["000777.SZ", "000778.SZ"],
            "scope_members_verified": True,
            "member_overrides": [],
            "source_asset_ref": "asset-scope-r20",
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
            "role_record_id": "tenure-r20-base",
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
            "fade_event_id": "fade-r20-base",
            "mainline_id": ML,
            "identity_cycle_id": CYCLE,
            "business_effective_date": "2026-12-16",
            "candidate_asset_ref": "asset-fade-r20-base",
            "candidate_version_ref": "v1",
            "candidate_digest": "c" * 64,
            "candidate_live_snapshot_version": "snap-r20-base",
            "candidate_scope_version": SCOPE_V,
            "evidence_refs": ["ev-r20-base"],
        }
        annotation = {
            "record_kind": "MAINLINE_ANNOTATION",
            "annotation_id": "ann-r20-base",
            "mainline_id": ML,
            "identity_cycle_id": CYCLE,
            "annotation_kind": "OBSERVATION",
            "business_effective_date": "2026-12-16",
            "evidence_refs": ["ev-r20-base"],
            "proposal_ref": "prop-r20-base",
            "proposal_digest": "d" * 64,
        }
        hist_digest = source_asset_content_digest("asset-hist-r20", ())
        specs = {
            "REGISTRY_LIVE_IDENTITY": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [live],
                "source_asset_refs": ("asset-hist-r20",),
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
                "source_asset_refs": ("asset-scope-r20",),
                "source_digests": ("0" * 64,),
                "source_fact_bodies": [_mk_fact(
                    "LIVE_SCOPE", (ML,), SCOPE_V, scope_rec)],
                "baseline_coverage": _COVERAGE,
            },
            "PRIOR_ROLE_T_MINUS_1": {
                "kind": "DERIVED_SHARED_BASELINE", "records": [],
                "source_asset_refs": ("asset-role-r20",),
                "source_digests": (
                    sha256_hex(b"asset-role-r20"),),
                "baseline_coverage": _COVERAGE,
                "shared_role_baseline_ref": None,
            },
            "SAME_DAY_ROLE_AS_OF_T": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [tenure],
                "source_asset_refs": ("asset-role-r20",),
                "source_digests": (
                    sha256_hex(b"asset-role-r20"),),
                "source_fact_bodies": [_mk_fact(
                    "SAME_DAY_ROLE_AS_OF_T",
                    (ML, CYCLE, "FORMAL_LEADER"),
                    "tenure-r20-base", tenure)],
                "baseline_coverage": _COVERAGE,
            },
            "ACTIVE_POOL_T_MINUS_1": {
                "kind": "VERIFIED_LEGAL_EMPTY", "records": [],
                "source_asset_refs": ("asset-pool-r20",),
                "source_digests": (
                    sha256_hex(b"asset-pool-r20"),),
                "baseline_coverage": _COVERAGE,
            },
            "FORMAL_FADE_CMD": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [fade],
                "source_asset_refs": ("asset-fade-r20",),
                "source_digests": (
                    sha256_hex(b"asset-fade-r20"),),
                "source_fact_bodies": [_mk_fact(
                    "FORMAL_FADE_CMD", (ML, CYCLE),
                    "fade-r20-base", fade)],
                "baseline_coverage": _COVERAGE,
            },
            "FORMAL_ANNOTATION": {
                "kind": "CONSTRUCTED_RECORDS",
                "records": [annotation],
                "source_asset_refs": ("asset-annot-r20",),
                "source_digests": (
                    sha256_hex(b"asset-annot-r20"),),
                "source_fact_bodies": [_mk_fact(
                    "FORMAL_ANNOTATION", (ML, CYCLE),
                    "ann-r20-base", annotation)],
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
            actor=self.builder, run_scope=f"r20-{os.getpid()}",
            trade_date=TRADE_DATE, ledger_as_of=ledger_as_of,
            initialization_manifest_id="init-manifest-r20",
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

    def _signed_fields(self, fields):
        fields["expected_effect_specs"] = spec_signature(
            fields["command_kind"], fields["typed_payload"],
            business_effective_date=fields[
                "business_effective_date"],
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
        self.svc.register_draft(
            draft_fields=self._signed_fields(draft),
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
            payload={"note": f"r20-{pid}"},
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
class T1WatermarkGuardDbTest(unittest.TestCase):

    def test_watermark_on_trade_date_refused_nothing_persisted(self):
        env = _Env("t1same")
        with self.assertRaises(Exception) as caught:
            env.register(ledger_as_of=datetime(
                2026, 12, 17, 0, 30, tzinfo=UTC8))
        self.assertIn(T1_CODE, str(caught.exception))
        self.assertEqual(
            env.store.fetch_rows("formal_history_snapshot", {}), [])
        self.assertEqual(
            env.store.fetch_rows("snapshot_version_registry", {}),
            [])

    def test_watermark_after_trade_date_refused(self):
        env = _Env("t1after")
        with self.assertRaises(Exception) as caught:
            env.register(ledger_as_of=datetime(
                2026, 12, 18, 10, 0, tzinfo=UTC8))
        self.assertIn(T1_CODE, str(caught.exception))
        self.assertEqual(
            env.store.fetch_rows("formal_history_snapshot", {}), [])

    def test_clean_watermark_registers(self):
        env = _Env("t1clean")
        baselines = env.register()
        self.assertEqual(len(baselines), 7)


@unittest.skipUnless(
    os.environ.get("ALPHAPILOT_CMD_SLICE2_PROBE") == "1",
    "ALPHAPILOT_CMD_SLICE2_PROBE=1 required")
class BaselineSeedingDbTest(unittest.TestCase):

    def test_baseline_segments_retained_without_commands(self):
        env = _Env("retain")
        env.register()
        fade_env = env.envelope("FORMAL_FADE_CMD")
        self.assertIn(
            "fade-r20-base",
            [r["fade_event_id"] for r in fade_env["records"]])
        ann_env = env.envelope("FORMAL_ANNOTATION")
        self.assertIn(
            "ann-r20-base",
            [r["annotation_id"] for r in ann_env["records"]])
        role_env = env.envelope("SAME_DAY_ROLE_AS_OF_T")
        # The baseline tenure carries no CMD applied stamp, so
        # the initialization section retains it in the UB-13
        # form -- a visible UNKNOWN coverage slot carrying the
        # frozen BASELINE_CMD_TIME_UNAVAILABLE code -- never
        # silently dropped, never fabricated VERIFIED.
        tenure_items = [
            item for item in role_env["coverage_items"]
            if item["object_key"]["components"] == [
                ML, CYCLE, "FORMAL_LEADER"]]
        self.assertEqual(len(tenure_items), 1, role_env)
        self.assertEqual(
            tenure_items[0]["coverage_state"], "UNKNOWN")
        self.assertEqual(
            tenure_items[0]["reason_code"],
            "BASELINE_CMD_TIME_UNAVAILABLE")

    def test_baseline_scope_asset_mismatch_refused(self):
        env = _Env("scopeasset")
        with self.assertRaises(Exception) as caught:
            env.register(specs=env.specs(scope_digest="a" * 64))
        self.assertIn("SS2.6.2", str(caught.exception))
        self.assertIn("diverges", str(caught.exception))


@unittest.skipUnless(
    os.environ.get("ALPHAPILOT_CMD_SLICE2_PROBE") == "1",
    "ALPHAPILOT_CMD_SLICE2_PROBE=1 required")
class BaselineCommandRegressionDbTest(unittest.TestCase):

    def test_duplicates_blocked_and_baseline_fade_supports_exit(
            self):
        env = _Env("cmdreg")
        env.register()

        out = env.chain(
            command_id="cmd-r20-appoint-dup",
            command_kind="APPOINT_ROLE",
            proposal_kwargs=env.system_proposal(
                "prop-r20-appoint-dup", "FIRST_TIME_LEADER_CANDIDATE",
                "M10", "2"),
            enqueue_kwargs={
                "proposal_version": 1, "proposal_digest": "2" * 64,
                "subject_key_parts": {
                    "mainline_id": ML, "identity_cycle_id": CYCLE,
                    "role_type": "FORMAL_LEADER",
                    "previous_tenure_id": None}},
            typed_payload=(
                ("mainline_id", ML),
                ("role_type", "FORMAL_LEADER"),
                ("new_stock_id", "000777.SZ"),
                ("trading_calendar_ref", "trade_calendar:SSE"),
                ("evidence_refs", ("ev-r20-appoint-dup",))))
        self.assertEqual(out["state"], "BLOCKED", out)

        registry_version, _td = env._latest_version(
            "REGISTRY_LIVE_IDENTITY")
        fade_asset = {
            "asset_ref": "asset-fade-r20-new",
            "version_ref": "r1-v1",
            "entry_kind": "E3_FADE_R1",
            "mainline_id": ML,
            "live_snapshot_version": registry_version,
            "scope_version": SCOPE_V,
            "direct_candidate_eligible": True,
            "required_next_step":
                "HANDOVER_R1_CANDIDATE_TO_AP_R11B",
            "formal_fade_confirmed": False,
            "live_exit_applied": False}
        env._seed_fixed_asset(fade_asset)
        from engines.cmd_engine.write_set import (
            fade_candidate_content_digest)
        out = env.chain(
            command_id="cmd-r20-fade-dup",
            command_kind="CONFIRM_FADE",
            proposal_kwargs=env.system_proposal(
                "prop-r20-fade-dup", "E3_FADE_R1", "M09", "4"),
            enqueue_kwargs={
                "proposal_version": 1, "proposal_digest": "4" * 64,
                "subject_key_parts": {
                    "mainline_id": ML, "identity_cycle_id": CYCLE}},
            typed_payload=(
                ("fade_source_kind", "FORMAL"),
                ("mainline_id", ML),
                ("candidate_asset_ref", "asset-fade-r20-new"),
                ("candidate_version_ref", "r1-v1"),
                ("candidate_digest",
                 fade_candidate_content_digest(fade_asset)),
                ("candidate_live_snapshot_version",
                 registry_version),
                ("candidate_scope_version", SCOPE_V),
                ("evidence_refs", ("ev-r20-fade-dup",))))
        self.assertEqual(out["state"], "BLOCKED", out)

        kwargs, mp = env.manual_proposal(
            "ANNOTATE_MAINLINE", "prop-r20-annotate-dup", "8", ML)
        out = env.chain(
            command_id="cmd-r20-annotate-dup",
            command_kind="ANNOTATE_MAINLINE",
            proposal_kwargs=kwargs,
            enqueue_kwargs={
                "proposal_version": 1, "proposal_digest": "8" * 64,
                "subject_key_parts": {
                    "mainline_id": ML, "identity_cycle_id": CYCLE,
                    "annotation_kind": "OBSERVATION"}},
            typed_payload=(
                ("mainline_id", ML),
                ("annotation_kind", "OBSERVATION"),
                ("proposal_ref", mp["manual_proposal_id"]),
                ("proposal_digest", "8" * 64),
                ("evidence_refs", ("ev-r20-annotate-dup",))))
        self.assertEqual(out["state"], "BLOCKED", out)

        kwargs, _mp = env.manual_proposal(
            "EXIT_LIVE", "prop-r20-exitlive", "6", ML)
        out = env.chain(
            command_id="cmd-r20-exitlive",
            command_kind="EXIT_LIVE",
            proposal_kwargs=kwargs,
            enqueue_kwargs={
                "proposal_version": 1, "proposal_digest": "6" * 64,
                "subject_key_parts": {
                    "mainline_id": ML, "identity_cycle_id": CYCLE}},
            typed_payload=(
                ("mainline_id", ML),
                ("exit_basis_kind", "CONFIRMED_FORMAL_FADE"),
                ("related_fade_event_ref", "fade-r20-base"),
                ("active_pool_segment_ids", ()),
                ("evidence_refs", ("ev-r20-exitlive",))))
        self.assertEqual(out["state"], "APPLIED", out)

    def test_combined_enumeration_verified_after_growth(self):
        from engines.cmd_engine.write_set import (
            scope_asset_content_digest)
        # R2-01 item 4: an ESTABLISH grows the REGISTRY universe
        # past the attested baseline set; the growth is exactly
        # the object this command's own ledger events touched,
        # so the command-leg envelope's enumeration source is
        # the combined attestation+ledger reference and the
        # coverage stays VERIFIED.  On bc392e67 any such growth
        # degraded the envelope to UNKNOWN.
        env = _Env("combined")
        env.register()
        content = {
            "asset_ref": "asset-scope-r20-b",
            "version_ref": "v1",
            "member_root_ids": ["root-b1"],
            "member_stock_ids": ["000901.SZ"],
            "root_member_mapping_ref": "asset-scope-r20-b:mapping",
            "source_as_of": "2026-12-18T00:00:00+00:00",
            "source_cutoff_at": "2026-12-18T23:59:59+00:00",
        }
        env._seed_fixed_asset(content)
        out = env.chain(
            command_id="cmd-r20-establish-b",
            command_kind="ESTABLISH_MAINLINE",
            proposal_kwargs=env.system_proposal(
                "prop-r20-establish-b", "PROPOSE_NEW_MAINLINE",
                "M08", "1",
                identity_classification="FIRST_TIME",
                recommendation_action="PROPOSE_NEW_MAINLINE",
                target_identity_key="cmd-test-ml-r20-b"),
            enqueue_kwargs={
                "proposal_version": 1, "proposal_digest": "1" * 64,
                "root_identity_refs": ("root-b1",)},
            typed_payload=(
                ("root_identity_refs", ("root-b1",)),
                ("member_root_ids", ("root-b1",)),
                ("member_stock_ids", ("000901.SZ",)),
                ("mainline_id", "cmd-test-ml-r20-b"),
                ("canonical_subject_key", "root-b1"),
                ("source_asset_ref", "asset-scope-r20-b"),
                ("source_version_ref", "v1"),
                ("source_digest",
                 scope_asset_content_digest(content)),
                ("source_as_of", "2026-12-18T00:00:00+00:00"),
                ("source_cutoff_at", "2026-12-18T23:59:59+00:00"),
                ("root_member_mapping_ref",
                 "asset-scope-r20-b:mapping"),
                ("evidence_refs", ("ev-r20-establish-b",))),
            target_identity_key="cmd-test-ml-r20-b")
        self.assertEqual(out["state"], "APPLIED", out)
        reg_env = env.envelope("REGISTRY_LIVE_IDENTITY")
        self.assertEqual(
            reg_env["coverage_status"], "VERIFIED", reg_env)
        self.assertIn(
            "+ledger@",
            reg_env["coverage_enumeration"][
                "enumeration_source_ref"])

    def test_establish_scope_asset_missing_blocked(self):
        from engines.cmd_engine.write_set import (
            scope_asset_content_digest)
        env = _Env("estmissing")
        env.register()
        content = {
            "asset_ref": "asset-scope-r20-missing",
            "version_ref": "v1",
            "member_root_ids": ["root-m1"],
            "member_stock_ids": ["000901.SZ"],
            "root_member_mapping_ref":
                "asset-scope-r20-missing:mapping",
            "source_as_of": "2026-12-18T00:00:00+00:00",
            "source_cutoff_at": "2026-12-18T23:59:59+00:00",
        }
        # The digest is honestly computed over the stated
        # content -- but the asset itself is never seeded, so
        # the in-lock read through the formal port finds
        # nothing and the command must finalise BLOCKED.
        out = env.chain(
            command_id="cmd-r20-establish-missing",
            command_kind="ESTABLISH_MAINLINE",
            proposal_kwargs=env.system_proposal(
                "prop-r20-establish-missing", "PROPOSE_NEW_MAINLINE",
                "M08", "1",
                identity_classification="FIRST_TIME",
                recommendation_action="PROPOSE_NEW_MAINLINE",
                target_identity_key="cmd-test-ml-r20-b"),
            enqueue_kwargs={
                "proposal_version": 1, "proposal_digest": "1" * 64,
                "root_identity_refs": ("root-m1",)},
            typed_payload=(
                ("root_identity_refs", ("root-m1",)),
                ("member_root_ids", ("root-m1",)),
                ("member_stock_ids", ("000901.SZ",)),
                ("mainline_id", "cmd-test-ml-r20-b"),
                ("canonical_subject_key", "root-m1"),
                ("source_asset_ref", "asset-scope-r20-missing"),
                ("source_version_ref", "v1"),
                ("source_digest",
                 scope_asset_content_digest(content)),
                ("source_as_of", "2026-12-18T00:00:00+00:00"),
                ("source_cutoff_at", "2026-12-18T23:59:59+00:00"),
                ("root_member_mapping_ref",
                 "asset-scope-r20-missing:mapping"),
                ("evidence_refs", ("ev-r20-establish-missing",))),
            target_identity_key="cmd-test-ml-r20-b")
        self.assertEqual(out["state"], "BLOCKED", out)
        self.assertIn("SCOPE_SOURCE_ASSET", out["failure_code"])


@unittest.skipUnless(
    os.environ.get("ALPHAPILOT_CMD_SLICE2_PROBE") == "1",
    "ALPHAPILOT_CMD_SLICE2_PROBE=1 required")
class RhReg02BaselineValidFromDbTest(unittest.TestCase):
    """RH-REG-02 Option B (Tony 2026-12-25) real-DB write/read parity:
    single-watermark initialization enforces valid_from <= local_date_utc8(
    ledger_as_of) across baseline records carrying valid_from, using the
    existing Slice2Blocked(SNAPSHOT_COVERAGE_VALIDATION_FAILED) refusal
    with full transaction rollback; original issuance dates <= watermark
    pass both write and G10 read validation."""

    def test_baseline_scope_valid_from_after_watermark_blocked_zero_rows(
            self):
        from engines.cmd_engine.write_set import Slice2Blocked
        env = _Env("rhreg02s")
        specs = env.specs()
        scope_rec = specs["LIVE_SCOPE"]["records"][0]
        scope_rec["valid_from"] = TRADE_DATE  # 2026-12-17 > 2026-12-16
        specs["LIVE_SCOPE"]["source_fact_bodies"] = [
            _mk_fact("LIVE_SCOPE", (ML,), SCOPE_V, scope_rec)]
        with self.assertRaises(Slice2Blocked) as caught:
            env.register(specs=specs)
        self.assertEqual(
            caught.exception.failure_code,
            "SNAPSHOT_COVERAGE_VALIDATION_FAILED")
        self.assertEqual(
            env.store.fetch_rows("initialization_baseline", {}), [])
        self.assertEqual(
            env.store.fetch_rows("formal_history_snapshot", {}), [])
        self.assertEqual(
            env.store.fetch_rows("snapshot_version_registry", {}), [])

    def test_baseline_registry_and_role_valid_from_after_watermark_blocked(
            self):
        from engines.cmd_engine.write_set import Slice2Blocked
        # REGISTRY_RECORD valid_from > watermark date
        env_reg = _Env("rhreg02r")
        specs_reg = env_reg.specs()
        live = specs_reg["REGISTRY_LIVE_IDENTITY"]["records"][0]
        live["valid_from"] = TRADE_DATE
        specs_reg["REGISTRY_LIVE_IDENTITY"]["source_fact_bodies"] = [
            _mk_fact("REGISTRY_LIVE_IDENTITY", (ML,), ML, live)]
        with self.assertRaises(Slice2Blocked) as caught_reg:
            env_reg.register(specs=specs_reg)
        self.assertEqual(
            caught_reg.exception.failure_code,
            "SNAPSHOT_COVERAGE_VALIDATION_FAILED")
        self.assertEqual(
            env_reg.store.fetch_rows("initialization_baseline", {}), [])
        self.assertEqual(
            env_reg.store.fetch_rows("formal_history_snapshot", {}), [])

        # ROLE_TENURE valid_from > watermark date (even though UB-13
        # strips baseline tenures from snapshot records)
        env_role = _Env("rhreg02t")
        specs_role = env_role.specs()
        tenure = specs_role["SAME_DAY_ROLE_AS_OF_T"]["records"][0]
        tenure["valid_from"] = TRADE_DATE
        tenure["effective_from"] = TRADE_DATE
        specs_role["SAME_DAY_ROLE_AS_OF_T"]["source_fact_bodies"] = [
            _mk_fact("SAME_DAY_ROLE_AS_OF_T",
                     (ML, CYCLE, "FORMAL_LEADER"),
                     "tenure-r20-base", tenure)]
        with self.assertRaises(Slice2Blocked) as caught_role:
            env_role.register(specs=specs_role)
        self.assertEqual(
            caught_role.exception.failure_code,
            "SNAPSHOT_COVERAGE_VALIDATION_FAILED")
        self.assertEqual(
            env_role.store.fetch_rows("initialization_baseline", {}), [])
        self.assertEqual(
            env_role.store.fetch_rows("formal_history_snapshot", {}), [])

    def test_baseline_scope_original_date_le_watermark_write_and_g10_pass(
            self):
        from source_adapters.market.cmd_ac06_readback_postgres import (
            validate_g10_snapshot_records)
        # Strict earlier original issuance date (< watermark 2026-12-16)
        env = _Env("rhreg02ok")
        specs = env.specs()
        scope_rec = specs["LIVE_SCOPE"]["records"][0]
        scope_rec["valid_from"] = "2026-12-15"
        specs["LIVE_SCOPE"]["source_fact_bodies"] = [
            _mk_fact("LIVE_SCOPE", (ML,), SCOPE_V, scope_rec)]
        baselines = env.register(specs=specs)
        self.assertEqual(len(baselines), 7)
        for dom in ("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"):
            snap = env.envelope(dom)
            err = validate_g10_snapshot_records(
                dom,
                records=tuple(snap["records"]),
                historical_records=tuple(snap["historical_records"]),
                same_day_role_changes=tuple(
                    snap["same_day_role_changes"]),
                ledger_as_of=T1_WATERMARK,
                cutoff_at=T1_WATERMARK,
                req_cutoff_at=datetime(
                    2026, 12, 17, 15, 30, 0, tzinfo=UTC8),
                trade_date=date(2026, 12, 17),
            )
            self.assertIsNone(err, (dom, err))
        self.assertEqual(
            env.envelope("LIVE_SCOPE")["records"][0]["valid_from"],
            "2026-12-15")


if __name__ == "__main__":
    unittest.main()
