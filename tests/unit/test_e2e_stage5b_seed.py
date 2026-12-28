"""Stage-5b seed pure predicates, routing and proof gate.

No test doubles anywhere: the shipped predicates, classifier, verifier
registry, loader gate and M12Service run as-is.  The repository object
is the real PostgreSQL repository class, constructed but never
connected (proof verification must refuse before any store access).
Real package rows and database behaviour live in the environment-gated
temporary-database probe, not in unit disguise.
"""

from __future__ import annotations

import copy
from datetime import date
import unittest

from core.contracts.m12 import (
    FormalHistorySnapshotRequest, OperationChannel, SnapshotDomain,
)
from core.contracts.rs05_seed import Stage5bSeedConsumption, Stage5bSeedProof
from engines.support_engine.m12_collaboration import (
    M12Service, _determine_snapshot_truth_configured,
)
from engines.support_engine.rs05_stage5b_seed import (
    APPROVED_DIGESTS, AUTHORIZED_DOMAINS_BY_PRINCIPAL, CONFIRMED_DIGEST_REF,
    ISOLATED_SCHEMA, LIVE_MAINLINE_IDS, PACKAGE_ID, REQUEST_CUTOFF_AT,
    SEED_DOMAIN_ORDER, SEED_PROVENANCE, SEED_SPECS, SNAPSHOT_CUTOFF_AT,
    TARGET_DATE, compute_seed_digest, role_sidecar_from_records,
    stage5b_seed_verifiers, validate_seed_row, validate_seed_row_shape,
)
from runtime.e2e_stage5b_seed import (
    M12_CONNECT_PARAMS, SeedBlocked, load_seed_package, seed_reader_context,
    seed_reader_principal,
)
from engines.theme_engine import m11_strong_stock
from runtime import e2e_stage5b, e2e_stage5b_supply
from runtime.e2e_stage5b_adapters import Stage5bBlocked
from source_adapters.market.m12_postgres import (
    STAGE1_SHAPE, STAGE5B_FORMAL_SCHEMA, PostgresM12Repository,
    stage5b_seed_audit_schema,
)

R2_SCHEMA = "e2e_20261207_stage5b_seed_internal_r2"
OLD_SCHEMA = "e2e_20261207_stage5b_seed_internal"

FADE = "FORMAL_FADE_CMD"
# Recon-C prototype digest for this exact registered fade shape; the
# shipped builder reproduced it from real sources.  Candidate only.
FADE_CANDIDATE_DIGEST = (
    "f9cef9eb89c11357e06c09e2e2b264837609b9f8fd854eb683026e5483cdeaf9")


def _fade():
    spec = SEED_SPECS[FADE]
    audit = {"status": "UNKNOWN", "live_mainline_ids": list(LIVE_MAINLINE_IDS),
             "formal_fade_record_refs": [],
             "note": "无正式退潮与 Live 退出 CMD 证据；空记录非合法空，M09 观察不入载荷"}
    row = {"snapshot_domain": FADE, "snapshot_version": spec.version,
           "trade_date": TARGET_DATE, "cutoff_at": SNAPSHOT_CUTOFF_AT,
           "snapshot_as_of_basis": spec.basis,
           "contains_same_day_t_cmd_changes": False,
           "coverage_status": "UNKNOWN", "is_verified_legal_empty": False,
           "seed_provenance": SEED_PROVENANCE, "records": [],
           "isolated_unconfirmed_candidates": [],
           "candidate_channel_status": None, "content_digest": ""}
    row["content_digest"] = compute_seed_digest(row, audit)
    return row, audit


def _request(module="M11", domain=SnapshotDomain.FORMAL_FADE_CMD,
             version=None, trade_date=TARGET_DATE, **filters):
    return FormalHistorySnapshotRequest(
        context=seed_reader_context(module, run_id="stage5b-unit",
                                    correlation_id="stage5b-unit"),
        operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
        snapshot_domain=domain,
        snapshot_version=version or SEED_SPECS[domain.value].version,
        trade_date=trade_date, **filters)


class Stage5bSeedTest(unittest.TestCase):
    def test_closed_specs_principals_and_confirmed_gate(self):
        self.assertEqual(6, len(SEED_DOMAIN_ORDER))
        self.assertEqual(6, len(APPROVED_DIGESTS))
        self.assertEqual("#15 7724143401", CONFIRMED_DIGEST_REF)
        self.assertEqual(("REGISTRY_LIVE_IDENTITY", "LIVE_SCOPE"),
                         AUTHORIZED_DOMAINS_BY_PRINCIPAL["M09"])
        self.assertEqual(6, len(AUTHORIZED_DOMAINS_BY_PRINCIPAL["M11"]))
        self.assertEqual("UNKNOWN",
                         SEED_SPECS["PRIOR_ROLE_T_MINUS_1"].candidate_channel_status)
        p = seed_reader_principal("M10")
        self.assertEqual(frozenset(), p.allowed_write_ports)
        self.assertEqual(3, len(p.allowed_formal_history_domains))
        with self.assertRaises(SeedBlocked):
            seed_reader_principal("M08")

    def test_verifier_routes_exact_and_frozen(self):
        registry = stage5b_seed_verifiers()
        routes = registry.registered_routes()
        self.assertEqual(6, len(routes))
        self.assertTrue(all(r[:2] == ("M12_RS05", "RS05-R-A3-SEED-DIGEST-v1")
                            and r[2] in SEED_SPECS for r in routes))
        with self.assertRaises(ValueError):
            registry.register(FADE)

    def test_fade_shape_digest_and_tampering(self):
        row, audit = _fade()
        self.assertEqual(FADE_CANDIDATE_DIGEST, row["content_digest"])
        self.assertIsNone(validate_seed_row_shape(
            row, audit, require_approved_digest=False))
        # Mira-confirmed digest set (#15 7724143401) accepts the exact shape.
        self.assertIsNone(validate_seed_row_shape(row, audit))
        for name, change in (
                ("legal_empty", {"is_verified_legal_empty": True}),
                ("verified", {"coverage_status": "VERIFIED"}),
                ("same_day_cmd", {"contains_same_day_t_cmd_changes": True}),
                ("records", {"records": [{"mainline_id": LIVE_MAINLINE_IDS[0]}]}),
                ("basis", {"snapshot_as_of_basis": "OTHER"})):
            with self.subTest(name=name):
                bad = {**copy.deepcopy(row), **change}
                bad["content_digest"] = compute_seed_digest(bad, audit)
                self.assertIsNotNone(validate_seed_row_shape(
                    bad, audit, require_approved_digest=False))
        stale = {**row, "coverage_status": "UNKNOWN",
                 "seed_provenance": SEED_PROVENANCE}
        bad_audit = {**audit, "formal_fade_record_refs": ["m09-candidate"]}
        self.assertIsNotNone(validate_seed_row_shape(
            stale, bad_audit, require_approved_digest=False))

    def test_production_predicate_schema_and_principal(self):
        row, audit = _fade()
        for schema in ("e2e_stage5b_seed_test_x", "", "e2e_20261203_internal"):
            with self.subTest(schema=schema):
                self.assertIn("schema", validate_seed_row(
                    row, audit, schema=schema, principal_id="M11"))
        self.assertIn("not authorized", validate_seed_row(
            row, audit, schema=ISOLATED_SCHEMA, principal_id="M09"))
        # Formal public schema is whitelist (narrow first order);
        # digest and principal gates still apply there.
        self.assertIsNone(validate_seed_row(
            row, audit, schema="public", principal_id="M11"))
        self.assertIn("not authorized", validate_seed_row(
            row, audit, schema="public", principal_id="M09"))

    def test_m12_route_seed_branch_and_outside_set(self):
        row, _ = _fade()
        # Same literals outside the isolated schema: ST5, zero records.
        truth, _, records, _ = _determine_snapshot_truth_configured(
            _request(), row, "e2e_stage5b_seed_test_x")
        self.assertEqual(("ST5", ()), (truth, records))
        # Isolated schema but no confirmed package audit: still ST5.
        self.assertEqual("ST5", _determine_snapshot_truth_configured(
            _request(), row, ISOLATED_SCHEMA)[0])
        # Missing row, filters, wrong target date.
        self.assertEqual("ST5", _determine_snapshot_truth_configured(
            _request(), None, ISOLATED_SCHEMA)[0])
        self.assertEqual("ST5", _determine_snapshot_truth_configured(
            _request(domain_filter="MAINLINE"), row, ISOLATED_SCHEMA)[0])
        self.assertEqual("ST5", _determine_snapshot_truth_configured(
            _request(trade_date=date(2026, 12, 8)), row, ISOLATED_SCHEMA)[0])
        # Domain+version crossed with another seed domain.
        self.assertEqual("ST5", _determine_snapshot_truth_configured(
            _request(version=SEED_SPECS["LIVE_SCOPE"].version),
            row, ISOLATED_SCHEMA)[0])
        # Existing seed row outside the closed set: generic ST4.
        outside = {**row, "snapshot_version": "rs05-unregistered-seed-v1"}
        truth, code, records, _ = _determine_snapshot_truth_configured(
            _request(version="rs05-unregistered-seed-v1"), outside, ISOLATED_SCHEMA)
        self.assertEqual(("ST4", "M12_SEED_UNVERIFIED_OR_UNAPPROVED", ()),
                         (truth, code, records))

    def test_formal_load_gate_refuses_before_store(self):
        with self.assertRaisesRegex(SeedBlocked, "confirmed_digest_ref must equal"):
            load_seed_package(
                {}, schema=ISOLATED_SCHEMA, formal=True,
                connect_params={**M12_CONNECT_PARAMS,
                                "dbname": "alphapilot_cmd_iso_seed_unit"})
        with self.assertRaises(SeedBlocked):
            load_seed_package({}, schema="public", formal=False)
        with self.assertRaises(SeedBlocked):
            load_seed_package({}, schema=ISOLATED_SCHEMA, formal=False)

    def test_proof_self_construction_and_replay_refused(self):
        service = M12Service(PostgresM12Repository(
            schema=ISOLATED_SCHEMA, shape=STAGE1_SHAPE))
        proof = Stage5bSeedProof(
            proof_id="self-made", package_id=PACKAGE_ID, schema=ISOLATED_SCHEMA,
            principal_id="M11", correlation_id="stage5b-unit",
            target_trade_date=TARGET_DATE, request_cutoff_at=REQUEST_CUTOFF_AT,
            snapshot_identities=tuple(
                (d, SEED_SPECS[d].version, "0" * 64) for d in SEED_DOMAIN_ORDER),
            authorized_domains=AUTHORIZED_DOMAINS_BY_PRINCIPAL["M11"],
            projection_ids=(), issued_by_read_port_id=service.read_port_id)
        self.assertFalse(service.verify_stage5b_seed_proof(
            proof, principal_id="M11", correlation_id="stage5b-unit",
            target_trade_date=TARGET_DATE))
        # No projections / unconfirmed package can never issue a proof.
        self.assertIsNone(service.issue_stage5b_seed_proof(
            seed_reader_context("M11", run_id="u", correlation_id="stage5b-unit"),
            ()))

    def test_r2_four_constants_and_old_schema_refused(self):
        # The four formal-schema literals move together to r2.
        self.assertEqual(
            (R2_SCHEMA,) * 4,
            (ISOLATED_SCHEMA, m11_strong_stock._SEED_SCHEMA,
             e2e_stage5b_supply.ISOLATED_SCHEMA, STAGE5B_FORMAL_SCHEMA))
        row, audit = _fade()
        # Same literals under the retained pre-r2 schema: ST5, no records,
        # and the production row predicate refuses the schema outright.
        truth, _, records, _ = _determine_snapshot_truth_configured(
            _request(), row, OLD_SCHEMA)
        self.assertEqual(("ST5", ()), (truth, records))
        self.assertIn("schema", validate_seed_row(
            row, audit, schema=OLD_SCHEMA, principal_id="M11"))
        self.assertFalse(stage5b_seed_audit_schema(OLD_SCHEMA))
        self.assertTrue(stage5b_seed_audit_schema(R2_SCHEMA))
        # Loader and formal double run refuse the old schema before any
        # store access (formal and temporary alike).
        with self.assertRaises(SeedBlocked):
            load_seed_package({}, schema=OLD_SCHEMA, formal=True)
        with self.assertRaises(SeedBlocked):
            load_seed_package({}, schema=OLD_SCHEMA, formal=False)
        with self.assertRaises(Stage5bBlocked):
            e2e_stage5b.run_double(schema=OLD_SCHEMA)

    def test_consumption_expected_correlation_required_nonblank(self):
        service = M12Service(PostgresM12Repository(
            schema=ISOLATED_SCHEMA, shape=STAGE1_SHAPE))
        proof = Stage5bSeedProof(
            proof_id="self-made", package_id=PACKAGE_ID, schema=ISOLATED_SCHEMA,
            principal_id="M11", correlation_id="stage5b-unit",
            target_trade_date=TARGET_DATE, request_cutoff_at=REQUEST_CUTOFF_AT,
            snapshot_identities=tuple(
                (d, SEED_SPECS[d].version, APPROVED_DIGESTS[d])
                for d in SEED_DOMAIN_ORDER),
            authorized_domains=AUTHORIZED_DOMAINS_BY_PRINCIPAL["M11"],
            projection_ids=(), issued_by_read_port_id=service.read_port_id)
        base = dict(proof=proof, role_sidecar=(),
                    verify_proof=service.verify_stage5b_seed_proof)
        # Missing: no default from the proof, construction refuses.
        with self.assertRaises(TypeError):
            Stage5bSeedConsumption(**base)
        for bad in ("", "  ", None, 7):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Stage5bSeedConsumption(**base, expected_correlation_id=bad)
        # A different current correlation is carried as supplied; the
        # genuine-proof engine regression lives in the real-DB probe
        # (N36_engine), never in a unit double.
        seed = Stage5bSeedConsumption(**base, expected_correlation_id="other-run")
        self.assertEqual("other-run", seed.expected_correlation_id)
        self.assertNotEqual(proof.correlation_id, seed.expected_correlation_id)

    def test_role_sidecar_second_leader_never_zhongjun(self):
        records = [{
            "mainline_id": "ml_9013933_202605",
            "role_presence_state": "TEMPORARY_PRESENT",
            "temporary_role_sidecar": [
                {"stock_id": "002261.SZ", "temporary_role_type": "TEMPORARY_LEADER"},
                {"stock_id": "000158.SZ",
                 "temporary_role_type": "TEMPORARY_SECOND_LEADER"}]}]
        entry = role_sidecar_from_records(records, content_digest="a" * 64)[0]
        self.assertEqual("002261.SZ", entry.temporary_leader_stock_id)
        self.assertEqual("000158.SZ", entry.temporary_second_leader_stock_id)


if __name__ == "__main__":
    unittest.main()
