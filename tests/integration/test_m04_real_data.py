"""Real-database SELECT-only integration acceptance tests for M04 Contract v0.1 (T-M04-01 .. T-M04-04).

Strictly uses 2026-12-03 anchor day via PostgresM01Adapter (readonly=True) wrapped
by M01PostgresM04Bridge. Zero direct SQL, zero DB writes, 2026-12-04 strictly forbidden.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import unittest

from core.contracts.m04 import (
    ArtifactStatus,
    CoverageScope,
    DeterministicRootMapRequest,
    FieldStatus,
    M04EvidenceRunRequest,
    ProducerAuthorityKind,
    PublishEligibility,
    SaveStatus,
)
from engines.theme_engine.m04_root_evidence import (
    M04RootMapPortAdapter,
    compute_content_digest,
    resolve_deterministic_root_map,
    run_m04_evidence,
)
from source_adapters.jyhf.m04_m01_bridge import M01PostgresM04Bridge
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)
from tests.integration.stage1_directory import absent_numeric_key, load_directory_snapshots

RUN_REAL = os.environ.get("M04_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M04_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
PURPOSE = "M04_THEME_ROOT_EVIDENCE"
DAY = date(2026, 12, 3)
TZ_SHANGHAI = timezone(timedelta(hours=8))
CUTOFF_EOD = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
JIUYAN_BATCH_1203 = "6f63c016-f755-4e2a-a1bc-fdd51ac43c28"


@unittest.skipUnless(
    RUN_REAL, "set M04_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M04RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        m01_pg = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE},
        )
        cls.bridge = M01PostgresM04Bridge(m01_pg)
        cls.catalog, cls.taxonomy, cls.view = load_directory_snapshots(m01_pg, PURPOSE)
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        print(
            "M04_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    def test_t_m04_01_snapshot_root_map_real_db(self) -> None:
        roots = tuple(r.subject_key for r in self.catalog.rows[:3])
        absent = absent_numeric_key(self.catalog, self.taxonomy)
        req = DeterministicRootMapRequest(
            subject_keys=(*roots, absent), purpose=PURPOSE,
            cutoff_at=CUTOFF_EOD, directory_view=self.view, strict_pit=False)
        resp = resolve_deterministic_root_map(
            req, catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy)
        self.assertEqual("CURRENT_READ", resp.read_semantics)
        self.assertEqual(ArtifactStatus.PARTIAL, resp.status)
        self.assertEqual(self.view, resp.directory_view)
        for entry, root in zip(resp.entries[:3], roots):
            self.assertEqual(ArtifactStatus.COMPLETE, entry.status)
            self.assertEqual(root, entry.verified_l1_root_id)
            self.assertTrue(entry.root_mapping_path)
        self.assertEqual(ArtifactStatus.UNKNOWN, resp.entries[3].status)
        self.assertIsNone(resp.entries[3].verified_l1_root_id)
        self.assertEqual((), resp.entries[3].root_mapping_path)

        # Bound snapshots also define the view when the request omits it;
        # there is no old dual-source ambiguity path.
        unbound_view = resolve_deterministic_root_map(
            DeterministicRootMapRequest(roots, PURPOSE, CUTOFF_EOD, None, False),
            catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy)
        self.assertEqual((ArtifactStatus.COMPLETE, self.view),
                         (unbound_view.status, unbound_view.directory_view))
        m05_port = M04RootMapPortAdapter(
            catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy,
            cutoff_at=CUTOFF_EOD)
        entries = m05_port.resolve_deterministic_roots(
            subject_keys=roots, directory_view=self.view, purpose=PURPOSE)
        self.assertTrue(all(e.status is ArtifactStatus.COMPLETE for e in entries))
        self.actual["t_m04_01"] = {
            "catalog_rows": len(self.catalog.rows),
            "taxonomy_rows": len(self.taxonomy.rows),
            "sample_roots": list(roots), "absent_key": absent}

    def test_t_m04_02_two_layer_scope_reconciliation_real_db(self) -> None:
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="m04-real-t02",
            purpose=PURPOSE,
            jiuyan_batch_id=JIUYAN_BATCH_1203,
            directory_view=self.view,
            strict_pit=False,
        )
        out = run_m04_evidence(req, m01=self.bridge, catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy)
        man = out.membership_manifest
        fs = out.official_root_funding_scope
        assert man is not None and fs is not None

        self.assertEqual(ArtifactStatus.PARTIAL, man.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, man.publish_eligibility)
        # Dynamic staging table has >= 8778 keys (8778 on 12-07 snapshot, 8781 observed on 12-10);
        # 2026-12-03 anchor day returned_subject_count is fixed at 8341.
        self.assertGreaterEqual(man.requested_subject_count, 8778)
        self.assertEqual(8341, man.returned_subject_count)
        self.assertEqual(
            man.requested_subject_count - man.returned_subject_count,
            man.absent_within_requested_count,
        )
        self.assertEqual(FieldStatus.UNKNOWN, man.enumeration_completeness)
        self.assertEqual(CoverageScope.DIRECTORY_ENUMERABLE_ONLY, man.coverage_scope)
        self.assertEqual(FieldStatus.UNKNOWN, man.full_table_coverage_status)
        self.assertEqual(10802, len(man.memberships))

        # Stage-1 snapshots supply real verified roots.  The manifest is
        # PARTIAL, so the funding scope cannot honestly be COMPLETE.
        self.assertTrue(fs.verified_root_scopes)
        self.assertEqual(ArtifactStatus.PARTIAL, fs.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, fs.publish_eligibility)
        self.assertTrue({x.verified_l1_root_id for x in fs.verified_root_scopes}
                        <= {r.subject_key for r in self.catalog.rows})

        self.actual["t_m04_02"] = {
            "requested_subject_count": man.requested_subject_count,
            "returned_subject_count": man.returned_subject_count,
            "absent_within_requested_count": man.absent_within_requested_count,
            "coverage_ratio": man.directory_request_coverage_ratio,
            "membership_rows": len(man.memberships),
            "funding_scope_status": fs.artifact_status.value,
        }

    def test_t_m04_03_three_way_independent_baseline_real_db(self) -> None:
        req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="m04-real-t03",
            purpose=PURPOSE,
            jiuyan_batch_id=JIUYAN_BATCH_1203,
            directory_view=self.view,
            strict_pit=False,
        )
        out = run_m04_evidence(req, m01=self.bridge, catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy)
        assert out.jiuyan_prep is not None
        assert out.jyhf_event_evidence is not None
        assert out.jiuyan_event_evidence is not None
        assert out.jiuyan_industry_logic_evidence is not None

        self.assertEqual(ArtifactStatus.BLOCKED, out.jyhf_event_evidence.artifact_status)
        self.assertIn(
            "M04_JYHF_EVENT_PORT_UNAVAILABLE",
            {d.code for d in out.jyhf_event_evidence.diagnostics},
        )
        self.assertEqual(ArtifactStatus.PARTIAL, out.jiuyan_prep.status)
        self.assertEqual(15, out.jiuyan_prep.group_count)
        self.assertEqual(107, out.jiuyan_prep.member_count)
        self.assertEqual(
            FieldStatus.UNKNOWN, out.jiuyan_prep.timestamps.source_visible_at.status
        )
        self.assertIsNone(out.jiuyan_prep.timestamps.source_visible_at.value)
        self.assertEqual(
            FieldStatus.UNKNOWN, out.jiuyan_prep.timestamps.captured_at.status
        )
        self.assertIsNone(out.jiuyan_prep.timestamps.captured_at.value)
        self.assertEqual(
            FieldStatus.VALID, out.jiuyan_prep.timestamps.imported_at.status
        )
        self.assertIsNotNone(out.jiuyan_prep.timestamps.imported_at.value)

        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE, out.jiuyan_event_evidence.artifact_status
        )
        self.assertEqual(
            ProducerAuthorityKind.NOT_ENABLED,
            out.jiuyan_event_evidence.producer_authority.authority_kind,
        )
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE,
            out.jiuyan_industry_logic_evidence.artifact_status,
        )
        self.assertEqual(
            ProducerAuthorityKind.NOT_ENABLED,
            out.jiuyan_industry_logic_evidence.producer_authority.authority_kind,
        )
        self.assertFalse(
            out.jiuyan_industry_logic_evidence.candidate_eligible_for_formal_mainline
        )
        self.assertEqual(ArtifactStatus.COMPLETE, out.job_status)
        self.assertEqual(5, len(out.handover_results))
        self.assertTrue(
            all(hr.save_status is SaveStatus.NOT_ATTEMPTED for hr in out.handover_results)
        )

        self.actual["t_m04_03"] = {
            "p1_status": out.jyhf_event_evidence.artifact_status.value,
            "prep_status": out.jiuyan_prep.status.value,
            "prep_groups": out.jiuyan_prep.group_count,
            "prep_members": out.jiuyan_prep.member_count,
            "p2_status": out.jiuyan_event_evidence.artifact_status.value,
            "p3_status": out.jiuyan_industry_logic_evidence.artifact_status.value,
            "job_status": out.job_status.value,
        }

    def test_t_m04_04_deterministic_rerun_digest_consistency_real_db(self) -> None:
        req_a = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="run-a",
            purpose=PURPOSE,
            jiuyan_batch_id=JIUYAN_BATCH_1203,
            directory_view=self.view,
            strict_pit=False,
        )
        req_b = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_EOD,
            run_id="run-b",
            purpose=PURPOSE,
            jiuyan_batch_id=JIUYAN_BATCH_1203,
            directory_view=self.view,
            strict_pit=False,
        )
        out_a = run_m04_evidence(req_a, m01=self.bridge, catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy)
        out_b = run_m04_evidence(req_b, m01=self.bridge, catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy)

        pairs = (
            ("manifest", out_a.membership_manifest, out_b.membership_manifest),
            ("funding_scope", out_a.official_root_funding_scope, out_b.official_root_funding_scope),
            ("p1_jyhf", out_a.jyhf_event_evidence, out_b.jyhf_event_evidence),
            ("p2_jiuyan_event", out_a.jiuyan_event_evidence, out_b.jiuyan_event_evidence),
            ("p3_jiuyan_logic", out_a.jiuyan_industry_logic_evidence, out_b.jiuyan_industry_logic_evidence),
        )
        digests: dict[str, str] = {}
        for name, a_art, b_art in pairs:
            assert a_art is not None and b_art is not None
            self.assertEqual(a_art.content_digest, b_art.content_digest)
            self.assertEqual(a_art.content_digest, compute_content_digest(a_art))
            self.assertEqual(b_art.content_digest, compute_content_digest(b_art))
            digests[name] = a_art.content_digest

        self.actual["t_m04_04_digests"] = digests


if __name__ == "__main__":
    unittest.main()
