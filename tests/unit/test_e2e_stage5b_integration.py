import unittest

from engines.support_engine.m12_collaboration import default_digest_verifiers
from runtime.e2e_stage5b_adapters import LIMITATIONS, permission_audit_ref, seed_evidence_refs
from runtime.e2e_stage5b_reconcile import ReconcileBlocked, filter_strong, validate_filtered_strong


class Stage5bIntegrationTest(unittest.TestCase):
    def test_six_exact_routes_no_none_fallback(self):
        routes = default_digest_verifiers().registered_routes()
        self.assertNotIn(("M09", "M09-DIGEST-v1", None), routes)
        self.assertNotIn(("M10", "M10-DIGEST-v1", None), routes)
        for route in (("M09", "M09-DIGEST-v1", "E1_SINGLE_CYCLE"),
                      ("M09", "M09-DIGEST-v1", "E3_FADE_R1"),
                      ("M09", "M09-DIGEST-v1", "E4_FADE_R2"),
                      ("M10", "M10-DIGEST-v1", "E1_PRE_CYCLE_ROLE_FACTS"),
                      ("M11", "M11-DIGEST-v1", "E1_MAINLINE_POOL_ADMISSION"),
                      ("M11", "M11-DIGEST-v1", "E3_POOL_LIFECYCLE_STUDY")):
            self.assertIn(route, routes)

    def test_strong_filter_primary_and_scope_retention(self):
        records = [
            {"stock_code": "688059", "per_mainline": {}, "primary_mainline": None,
             "base_rule_status": "NO_BAR_DATA"},
            {"stock_code": "000021", "primary_mainline": "ml_9013944_recap",
             "per_mainline": {"ml_9013944_recap": {}, "ml_存储芯片_202605": {}}},
            {"stock_code": "000001", "primary_mainline": "ml_9013944_recap",
             "per_mainline": {"ml_9013944_recap": {}}}]
        kept, excluded = filter_strong(
            records, scope_by_bare={"688059": ["ml_9014636_202605"]})
        self.assertEqual(["688059", "000021"], [r["stock_code"] for r in kept])
        self.assertIsNone(kept[1]["primary_mainline"])
        self.assertIn("PRIMARY_REDERIVATION_NOT_AUTHORIZED", kept[1]["attribution_codes"])
        self.assertEqual(1, len(excluded))
        with self.assertRaises(ReconcileBlocked):
            validate_filtered_strong([{**kept[1], "primary_mainline": "ml_存储芯片_202605"}])

    def test_deterministic_audit_and_disclosures(self):
        self.assertEqual(permission_audit_ref("000001.SZ"), permission_audit_ref("000001.SZ"))
        self.assertEqual(6, len(seed_evidence_refs()))
        self.assertIn("OPEN_M11_01_PENDING_NO_ADMISSION_JUDGEMENT", LIMITATIONS)


if __name__ == "__main__":
    unittest.main()
