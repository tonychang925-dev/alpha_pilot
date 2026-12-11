"""Real-database SELECT-only integration acceptance tests for M05 Contract v0.1.2 (T-M05-01 .. T-M05-03).

Strictly uses 2026-12-03 anchor day via PostgresM01Adapter (read-only) wrapped
by M01PostgresM05HotspotBridge and M04ToM05RootMapBridge.
Zero direct SQL, zero subject_rank_daily bypass, zero read_jyhf_raw substitution,
zero DB writes, 2026-12-04 strictly forbidden.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import unittest

from core.contracts.m05 import (
    READ_SEMANTICS_PHASE1A,
    ArtifactStatus,
    CandidateDiscoveryRequest,
    HotspotBatchReadResult,
    M05PureInputBundle,
    PublishEligibility,
    RawHotspotRecord,
    SaveStatus,
)
from engines.theme_engine.m05_hotspot_discovery import (
    compute_content_digest,
    evaluate_candidate_discovery_from_inputs,
    run_m05_candidate_discovery,
)
from source_adapters.jyhf.m04_m01_bridge import M01PostgresM04Bridge
from source_adapters.jyhf.m05_m01_bridge import (
    M01PostgresM05HotspotBridge,
    M04ToM05RootMapBridge,
    M12HistoryIdentityUnavailablePort,
)
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)

RUN_REAL = os.environ.get("M05_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M05_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
PURPOSE = "M05_HOTSPOT_DISCOVERY"
DAY = date(2026, 12, 3)
TZ_SHANGHAI = timezone(timedelta(hours=8))
CUTOFF_EOD = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
JYHF_VIEW = ("jyhf", "", "20260331164916")
REAL_SUBJECT_KEYS: tuple[str, ...] = ("13", "10", "133")


@unittest.skipUnless(
    RUN_REAL, "set M05_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M05RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        m01_pg = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE},
        )
        cls.m01_hotspot_bridge = M01PostgresM05HotspotBridge(m01_pg)
        cls.m04_m01_bridge = M01PostgresM04Bridge(m01_pg)
        cls.m04_root_bridge = M04ToM05RootMapBridge(
            cls.m04_m01_bridge, cutoff_at=CUTOFF_EOD
        )
        cls.m12_history_port = M12HistoryIdentityUnavailablePort()
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        print(
            "M05_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    def test_t_m05_01_official_hotspot_port_blocked_fail_closed_real_db(self) -> None:
        req = CandidateDiscoveryRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="m05-real-t01",
            purpose=PURPOSE,
            directory_view=JYHF_VIEW,
        )
        out = run_m05_candidate_discovery(
            req,
            m01_hotspot_port=self.m01_hotspot_bridge,
            m04_root_map_port=self.m04_root_bridge,
            m12_history_port=self.m12_history_port,
        )
        self.assertIsNotNone(out.candidate_set)
        assert out.candidate_set is not None
        self.assertEqual(READ_SEMANTICS_PHASE1A, out.candidate_set.read_semantics)
        self.assertEqual(ArtifactStatus.BLOCKED, out.candidate_set.artifact_status)
        self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
        self.assertEqual(
            PublishEligibility.WITHHELD, out.candidate_set.publish_eligibility
        )
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
        self.assertEqual((), out.candidate_set.candidates)
        self.assertEqual((), out.candidate_set.unmapped_hotspots)
        self.assertIn(
            "M05_HOTSPOT_PORT_BLOCKED",
            {d.code for d in out.candidate_set.diagnostics},
        )
        self.assertEqual(
            out.candidate_set.content_digest,
            compute_content_digest(out.candidate_set),
        )

        self.actual["t_m05_01"] = {
            "artifact_status": out.candidate_set.artifact_status.value,
            "job_status": out.job_status.value,
            "publish_eligibility": out.candidate_set.publish_eligibility.value,
            "save_status": out.save_status.value,
            "diagnostic_codes": sorted({d.code for d in out.candidate_set.diagnostics}),
            "content_digest": out.candidate_set.content_digest,
        }

    def test_t_m05_02_m04_zero_l1_entity_fail_closed_unknown_real_db(self) -> None:
        # Query real read-only jyhf_subject_node_staging via M04 RC-01(M) bridge (level=1 count=0)
        real_m04_entries_explicit = self.m04_root_bridge.resolve_deterministic_roots(
            subject_keys=REAL_SUBJECT_KEYS,
            directory_view=JYHF_VIEW,
            purpose=PURPOSE,
        )
        self.assertEqual(len(REAL_SUBJECT_KEYS), len(real_m04_entries_explicit))
        self.assertTrue(
            all(
                e.status is ArtifactStatus.UNKNOWN and e.verified_l1_root_id is None
                for e in real_m04_entries_explicit
            )
        )

        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id="real-db-t02-batch-20261203",
            source="official_hotspot_rank",
            records=tuple(
                RawHotspotRecord(
                    raw_subject_key=k,
                    source="official_hotspot_rank",
                    batch_id="real-db-t02-batch-20261203",
                    trade_date=DAY,
                )
                for k in REAL_SUBJECT_KEYS
            ),
        )
        req_explicit = CandidateDiscoveryRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="m05-real-t02-explicit",
            purpose=PURPOSE,
            hotspot_batch_id="real-db-t02-batch-20261203",
            directory_view=JYHF_VIEW,
        )
        out_explicit = evaluate_candidate_discovery_from_inputs(
            req_explicit,
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=real_m04_entries_explicit,
            ),
        )
        assert out_explicit.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.UNKNOWN, out_explicit.candidate_set.artifact_status
        )
        self.assertEqual(
            PublishEligibility.WITHHELD, out_explicit.candidate_set.publish_eligibility
        )
        self.assertEqual((), out_explicit.candidate_set.candidates)
        self.assertEqual(
            len(REAL_SUBJECT_KEYS), len(out_explicit.candidate_set.unmapped_hotspots)
        )
        self.assertTrue(
            all(
                u.status is ArtifactStatus.UNKNOWN
                and u.reason_code == "M05_UNMAPPED_HOTSPOT"
                and u.verified_l1_root_id is None
                and u.root_mapping_path == ()
                for u in out_explicit.candidate_set.unmapped_hotspots
            )
        )

        # Unspecified directory_view (dual-source ambiguity in real DB) also fail-closed UNKNOWN
        real_m04_entries_ambig = self.m04_root_bridge.resolve_deterministic_roots(
            subject_keys=REAL_SUBJECT_KEYS,
            directory_view=None,
            purpose=PURPOSE,
        )
        req_ambig = CandidateDiscoveryRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="m05-real-t02-ambig",
            purpose=PURPOSE,
            hotspot_batch_id="real-db-t02-batch-20261203",
            directory_view=None,
        )
        out_ambig = evaluate_candidate_discovery_from_inputs(
            req_ambig,
            M05PureInputBundle(
                hotspot_batch_result=batch,
                m04_entries=real_m04_entries_ambig,
            ),
        )
        assert out_ambig.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.UNKNOWN, out_ambig.candidate_set.artifact_status
        )
        self.assertEqual((), out_ambig.candidate_set.candidates)
        self.assertIn(
            "M04_DIRECTORY_VIEW_AMBIGUOUS",
            {d.code for d in out_ambig.candidate_set.diagnostics},
        )

        self.actual["t_m05_02"] = {
            "explicit_status": out_explicit.candidate_set.artifact_status.value,
            "explicit_unmapped_count": len(out_explicit.candidate_set.unmapped_hotspots),
            "explicit_digest": out_explicit.candidate_set.content_digest,
            "ambig_status": out_ambig.candidate_set.artifact_status.value,
            "ambig_digest": out_ambig.candidate_set.content_digest,
        }

    def test_t_m05_03_deterministic_rerun_digest_consistency_real_db(self) -> None:
        # Path 1: End-to-end blocked real-DB rerun with different run_ids
        req_a = CandidateDiscoveryRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="m05-real-rerun-a",
            purpose=PURPOSE,
            directory_view=JYHF_VIEW,
        )
        req_b = CandidateDiscoveryRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="m05-real-rerun-b",
            purpose=PURPOSE,
            directory_view=JYHF_VIEW,
        )
        out_a = run_m05_candidate_discovery(
            req_a,
            m01_hotspot_port=self.m01_hotspot_bridge,
            m04_root_map_port=self.m04_root_bridge,
            m12_history_port=self.m12_history_port,
        )
        out_b = run_m05_candidate_discovery(
            req_b,
            m01_hotspot_port=self.m01_hotspot_bridge,
            m04_root_map_port=self.m04_root_bridge,
            m12_history_port=self.m12_history_port,
        )
        assert out_a.candidate_set is not None and out_b.candidate_set is not None
        self.assertEqual(
            out_a.candidate_set.content_digest, out_b.candidate_set.content_digest
        )
        self.assertEqual(
            out_a.candidate_set.content_digest,
            compute_content_digest(out_a.candidate_set),
        )
        self.assertEqual(
            out_b.candidate_set.content_digest,
            compute_content_digest(out_b.candidate_set),
        )

        # Path 2: Real M04 RC-01(M) UNKNOWN snapshot rerun with different run_ids
        m04_entries = self.m04_root_bridge.resolve_deterministic_roots(
            subject_keys=REAL_SUBJECT_KEYS,
            directory_view=JYHF_VIEW,
            purpose=PURPOSE,
        )
        batch = HotspotBatchReadResult(
            status=ArtifactStatus.COMPLETE,
            batch_id="real-db-t03-batch-20261203",
            source="official_hotspot_rank",
            records=tuple(
                RawHotspotRecord(
                    raw_subject_key=k,
                    source="official_hotspot_rank",
                    batch_id="real-db-t03-batch-20261203",
                    trade_date=DAY,
                )
                for k in REAL_SUBJECT_KEYS
            ),
        )
        u_a = evaluate_candidate_discovery_from_inputs(
            CandidateDiscoveryRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_EOD,
                run_id="m05-real-u-rerun-1",
                purpose=PURPOSE,
                hotspot_batch_id="real-db-t03-batch-20261203",
                directory_view=JYHF_VIEW,
            ),
            M05PureInputBundle(hotspot_batch_result=batch, m04_entries=m04_entries),
        )
        u_b = evaluate_candidate_discovery_from_inputs(
            CandidateDiscoveryRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_EOD,
                run_id="m05-real-u-rerun-2",
                purpose=PURPOSE,
                hotspot_batch_id="real-db-t03-batch-20261203",
                directory_view=JYHF_VIEW,
            ),
            M05PureInputBundle(hotspot_batch_result=batch, m04_entries=m04_entries),
        )
        assert u_a.candidate_set is not None and u_b.candidate_set is not None
        self.assertEqual(
            u_a.candidate_set.content_digest, u_b.candidate_set.content_digest
        )
        self.assertEqual(
            u_a.candidate_set.content_digest,
            compute_content_digest(u_a.candidate_set),
        )

        self.actual["t_m05_03"] = {
            "blocked_rerun_digest": out_a.candidate_set.content_digest,
            "unknown_rerun_digest": u_a.candidate_set.content_digest,
        }


if __name__ == "__main__":
    unittest.main()
