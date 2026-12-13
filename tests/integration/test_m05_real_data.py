"""SELECT-only M05 real-data tests after stage-1 snapshot injection.

The real hotspot and root paths run; history remains the explicit
unavailable port in this module, so candidates must fail closed BLOCKED
rather than being called FIRST_TIME.  The M12 anchor positive path belongs
to the stage-1 assembly/acceptance, not this read-only 5432 test.
"""

from datetime import date, datetime, timedelta, timezone
import json
import os
import unittest

from core.contracts.m05 import (
    READ_SEMANTICS_PHASE1A, ArtifactStatus, CandidateDiscoveryRequest,
    HotspotBatchReadResult, IdentityClassification, M05PureInputBundle,
    PublishEligibility, RawHotspotRecord, SaveStatus,
)
from engines.support_engine.rs05_internal_anchor import ANCHOR_SNAPSHOT_VERSION
from engines.theme_engine.m05_hotspot_discovery import (
    compute_content_digest, evaluate_candidate_discovery_from_inputs,
    run_m05_candidate_discovery,
)
from source_adapters.jyhf.m05_m01_bridge import (
    M01PostgresM05HotspotBridge, M04ToM05RootMapBridge,
    M12HistoryIdentityUnavailablePort,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter, psycopg2_connection_factory
from tests.integration.stage1_directory import absent_numeric_key, load_directory_snapshots

RUN_REAL = os.environ.get("M05_REAL_DB") == "1"
DB_DSN = os.environ.get("M05_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432")
PURPOSE = "M05_HOTSPOT_DISCOVERY"
DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 23, 59, 59, tzinfo=timezone(timedelta(hours=8)))


@unittest.skipUnless(RUN_REAL, "set M05_REAL_DB=1 for SELECT-only real DB acceptance")
class M05RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m01 = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN), allowed_all_purposes={PURPOSE})
        cls.catalog, cls.taxonomy, cls.view = load_directory_snapshots(cls.m01, PURPOSE)
        cls.roots = tuple(r.subject_key for r in cls.catalog.rows)
        cls.root_bridge = M04ToM05RootMapBridge(
            catalog_snapshot=cls.catalog, taxonomy_snapshot=cls.taxonomy, cutoff_at=CUTOFF)
        cls.actual = {}

    @classmethod
    def tearDownClass(cls):
        print("M05_REAL_ACTUAL=" + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str))

    def _run(self, run_id):
        return run_m05_candidate_discovery(
            CandidateDiscoveryRequest(
                trade_date=DAY, cutoff_at=CUTOFF, run_id=run_id, purpose=PURPOSE,
                directory_view=self.view, m12_snapshot_version=ANCHOR_SNAPSHOT_VERSION),
            m01_hotspot_port=M01PostgresM05HotspotBridge(self.m01),
            m04_root_map_port=self.root_bridge,
            m12_history_port=M12HistoryIdentityUnavailablePort(),
            verified_l1_catalog_roots=self.roots)

    def test_t_m05_01_real_hotspots_roots_history_blocked(self):
        hotspots = self.m01.read_official_hotspots(
            trade_date=DAY, batch_id=None, purpose=PURPOSE)
        self.assertEqual(ArtifactStatus.COMPLETE, hotspots.status, hotspots.diagnostics)
        self.assertIsNotNone(hotspots.credential)
        out = self._run("m05-real-t01")
        candidate = out.candidate_set
        self.assertIsNotNone(candidate)
        self.assertEqual(READ_SEMANTICS_PHASE1A, candidate.read_semantics)
        self.assertEqual(hotspots.batch_id, candidate.hotspot_batch_id)
        self.assertTrue(candidate.candidates)
        self.assertTrue(all(c.identity_classification is IdentityClassification.BLOCKED
                            for c in candidate.candidates))
        self.assertEqual(ArtifactStatus.BLOCKED, candidate.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, candidate.publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
        mapped = sum(len(c.aggregation_evidence.raw_hotspot_refs) for c in candidate.candidates)
        self.assertEqual(len(hotspots.records), mapped + len(candidate.unmapped_hotspots))
        self.assertIn("M05_IDENTITY_SOURCE_UNAVAILABLE",
                      {d.code for d in candidate.diagnostics})
        self.assertEqual(candidate.content_digest, compute_content_digest(candidate))
        self.actual["t_m05_01"] = {
            "batch_id": hotspots.batch_id, "hotspots": len(hotspots.records),
            "candidates": len(candidate.candidates), "mapped_refs": mapped,
            "unmapped": len(candidate.unmapped_hotspots)}

    def test_t_m05_02_absent_key_unknown_and_bound_view(self):
        absent = absent_numeric_key(self.catalog, self.taxonomy)
        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE, batch_id="real-directory-absent-key",
            source="snapshot_agg",
            records=(RawHotspotRecord(absent, "snapshot_agg",
                                      "real-directory-absent-key", DAY),))
        for view in (self.view, None):
            entries = self.root_bridge.resolve_deterministic_roots(
                subject_keys=(absent,), directory_view=view, purpose=PURPOSE)
            self.assertEqual(ArtifactStatus.UNKNOWN, entries[0].status)
            out = evaluate_candidate_discovery_from_inputs(
                CandidateDiscoveryRequest(
                    trade_date=DAY, cutoff_at=CUTOFF, run_id="m05-real-t02",
                    purpose=PURPOSE, hotspot_batch_id=batch.batch_id,
                    directory_view=view),
                M05PureInputBundle(
                    hotspot_batch_result=batch, m04_entries=entries,
                    verified_l1_catalog_roots=self.roots))
            self.assertEqual(ArtifactStatus.UNKNOWN, out.candidate_set.artifact_status)
            self.assertEqual((), out.candidate_set.candidates)
            self.assertEqual(1, len(out.candidate_set.unmapped_hotspots))
            self.assertNotIn("M04_DIRECTORY_VIEW_AMBIGUOUS",
                             {d.code for d in out.candidate_set.diagnostics})

    def test_t_m05_03_deterministic_rerun(self):
        a, b = self._run("m05-real-rerun-a"), self._run("m05-real-rerun-b")
        self.assertEqual(a.candidate_set.content_digest, b.candidate_set.content_digest)
        self.assertEqual(a.candidate_set.candidate_set_version,
                         b.candidate_set.candidate_set_version)
        self.assertEqual(a.candidate_set.content_digest,
                         compute_content_digest(a.candidate_set))
        self.actual["t_m05_03"] = {"digest": a.candidate_set.content_digest}


if __name__ == "__main__":
    unittest.main()
