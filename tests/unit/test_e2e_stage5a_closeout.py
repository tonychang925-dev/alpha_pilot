"""Stage-5a shared registration: real registry, whitelist, classifier.

No test doubles anywhere: the frozen registry, the typed-JSON class set
and the legal-empty closed predicate are executed as shipped.
"""

from __future__ import annotations

import unittest

from core.contracts.m12 import (
    FormalHistorySnapshotRequest, OperationChannel, SnapshotDomain,
)
from engines.support_engine.m12_collaboration import (
    _determine_snapshot_truth_configured, default_digest_verifiers,
)
from runtime.e2e_stage5a_closeout import m11_context, m11_principal
from runtime.e2e_stage5a_m11 import (
    ISOLATED_SCHEMA, LEGAL_EMPTY_VERSION, TRADE_DATE, legal_empty_row,
)
from source_adapters.market.m12_postgres import FROZEN_TYPED_JSON_CLASSES

M03_NEW = {
    ("core.contracts.m03", name) for name in (
        "HighVolumeColumnEvidence", "M03ObjectResultV2",
        "RC031FactualMetricsV2", "RC031MaTrendSubResultV2",
        "RC032FactualMetricsV2", "RC032VolumePriceSubResultV2",
        "RelativeStrengthEvidence", "TrendTemplateEvidence")}
M11_NEW = {
    ("core.contracts.m11", name) for name in (
        "ComponentStatusRecord", "E2SummaryCounts",
        "FormalPoolBoundaryDeclaration", "HardGateAudit", "HardGateOutcome",
        "HistoricalObservationStatus", "IndependentTwoBoardObservationItem",
        "IndependentTwoBoardObservationResult", "M11EntryKind", "M11StageId",
        "ObservationDisposition", "ObservationQualificationLayer",
        "QualificationDomainType", "QualificationKey", "SecurityBoard",
        "TwoBoardFactLayer", "TwoBoardFactStatus")}


def _request():
    return FormalHistorySnapshotRequest(
        context=m11_context(run_id="stage5a-unit", correlation_id="stage5a-unit"),
        operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
        snapshot_domain=SnapshotDomain.OBSERVATION_POOL_T_MINUS_1,
        snapshot_version=LEGAL_EMPTY_VERSION, trade_date=TRADE_DATE,
        expected_as_of_basis="T_MINUS_1_POOL_BASELINE")


class Stage5aSharedRegistrationTest(unittest.TestCase):
    def test_routes_23_modules_12_exact(self):
        routes = default_digest_verifiers().registered_routes()
        self.assertEqual(23, len(routes))
        self.assertEqual(12, len({m for m, _, _ in routes}))
        self.assertIn(("M03", "M03-DIGEST-v1", "M03_OBJECT_RESULT"), routes)
        self.assertIn(("M03", "M03-DIGEST-v2", "M03_OBJECT_RESULT"), routes)
        self.assertIn(
            ("M11", "M11-DIGEST-v1", "INDEPENDENT_TWO_BOARD_OBSERVATION"), routes)
        self.assertNotIn(("M03", "M03-DIGEST-v1", None), routes)
        self.assertIn(("M05", "M05-DIGEST-v2", None), routes)
        # Stage 5b removed M09/M10 kind=None; six exact routes only.
        for gone in (("M09", "M09-DIGEST-v1", None), ("M10", "M10-DIGEST-v1", None)):
            self.assertNotIn(gone, routes)
        for exact in (("M09", "M09-DIGEST-v1", "E1_SINGLE_CYCLE"),
                      ("M09", "M09-DIGEST-v1", "E3_FADE_R1"),
                      ("M09", "M09-DIGEST-v1", "E4_FADE_R2"),
                      ("M10", "M10-DIGEST-v1", "E1_PRE_CYCLE_ROLE_FACTS"),
                      ("M11", "M11-DIGEST-v1", "E1_MAINLINE_POOL_ADMISSION"),
                      ("M11", "M11-DIGEST-v1", "E3_POOL_LIFECYCLE_STUDY")):
            self.assertIn(exact, routes)

    def test_whitelist_approved_exact_classes(self):
        self.assertEqual(340, len(FROZEN_TYPED_JSON_CLASSES))  # 313 + 5b M11 E1 13 + E3 14
        self.assertTrue(M03_NEW <= FROZEN_TYPED_JSON_CLASSES)
        self.assertTrue(M11_NEW <= FROZEN_TYPED_JSON_CLASSES)
        self.assertEqual(44, len({c for c in FROZEN_TYPED_JSON_CLASSES
                                  if c[0] == "core.contracts.m11"}))
        self.assertEqual(28, len({c for c in FROZEN_TYPED_JSON_CLASSES
                                  if c[0] == "core.contracts.m03"}))

    def test_legal_empty_narrow_branch(self):
        row = {**legal_empty_row(), "content_digest": None}
        self.assertEqual("ST2", _determine_snapshot_truth_configured(
            _request(), row, ISOLATED_SCHEMA)[0])
        for schema in ("public", "e2e_stage5a_test_x", None, ""):
            with self.subTest(schema=schema):
                self.assertEqual("ST5", _determine_snapshot_truth_configured(
                    _request(), row, schema)[0])
        for key, bad in (
                ("contains_same_day_t_cmd_changes", True),
                ("coverage_status", "UNKNOWN"),
                ("is_verified_legal_empty", False),
                ("seed_provenance", "R_A3_20261204_FROZEN_SEED"),
                ("records", [{"stock_id": "600000.SH"}]),
                ("snapshot_as_of_basis", "OTHER"),
                ("content_digest", "0" * 64)):
            with self.subTest(key=key):
                self.assertEqual("ST5", _determine_snapshot_truth_configured(
                    _request(), {**row, key: bad}, ISOLATED_SCHEMA)[0])
        missing = {k: v for k, v in row.items() if k != "coverage_status"}
        self.assertEqual("ST5", _determine_snapshot_truth_configured(
            _request(), missing, ISOLATED_SCHEMA)[0])

    def test_m11_principal_minimal(self):
        p = m11_principal()
        self.assertEqual("M11", p.principal_id)
        self.assertEqual(frozenset({SnapshotDomain.OBSERVATION_POOL_T_MINUS_1}),
                         p.allowed_formal_history_domains)
        self.assertEqual(frozenset(), p.allowed_plan_ids)
        self.assertFalse(p.on_demand_ap_r50_authorized)


if __name__ == "__main__":
    unittest.main()
