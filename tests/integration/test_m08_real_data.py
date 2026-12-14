"""Real-database SELECT-only integration acceptance tests for M08 Contract v0.1.1 (T-M08-01 .. T-M08-03).

Strictly uses 2026-12-03 anchor day (2026-12-04 strictly forbidden) via the real baseline
M01 -> M04 -> M05 path (PostgresM01Adapter SELECT-only, M01PostgresM05HotspotBridge,
M04ToM05RootMapBridge, M12HistoryIdentityUnavailablePort, run_m05_candidate_discovery)
fed to M08 through the sanctioned M08PureInputBundle shape.

Stage 3 deleted the old fail-closed bridge: the real M12 pinned read/write
adapters live in runtime.e2e_stage3_m08 and are exercised against real
PostgreSQL by the stage-3 integration probes, not by this 5432 SELECT-only
file.  Here the real baseline M05 output is genuinely NOT_ATTEMPTED (never
saved to M12), so these tests honestly exercise the BLOCKED /
zero-fabrication / deterministic-rerun / zero-side-effect paths without
fabricating M06/M07 results or SAVED receipts.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import inspect
import json
import os
import unittest

from core.contracts.m05 import (
    ArtifactStatus,
    CandidateDiscoveryRequest,
    HotspotBatchReadResult,
    M05PureInputBundle,
    PublishEligibility,
    RawHotspotRecord,
    SaveStatus,
)
from core.contracts.m08 import (
    READ_SEMANTICS_PHASE1A,
    M08PureInputBundle,
    M12AdjudicationHandoverPort,
    MainlineAdjudicationRequest,
    PinnedM05ReadResult,
)
import core.contracts.m08 as m08_contracts_mod
import engines.decision_engine.m08_mainline_adjudication as m08_engine_mod
from engines.decision_engine.m08_mainline_adjudication import (
    compute_content_digest,
    evaluate_mainline_adjudication_from_inputs,
    verify_m08_digest,
)
from engines.theme_engine.m05_hotspot_discovery import (
    evaluate_candidate_discovery_from_inputs,
    run_m05_candidate_discovery,
)
import runtime.e2e_stage3_m08 as m08_adapter_mod
from engines.support_engine.rs05_internal_anchor import ANCHOR_SNAPSHOT_VERSION
from tests.integration.stage1_directory import absent_numeric_key, load_directory_snapshots
from source_adapters.jyhf.m05_m01_bridge import (
    M01PostgresM05HotspotBridge,
    M04ToM05RootMapBridge,
    M12HistoryIdentityUnavailablePort,
)
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)


RUN_REAL = os.environ.get("M08_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M08_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
M05_PURPOSE = "M05_HOTSPOT_DISCOVERY"
M08_PURPOSE = "M08_MAINLINE_ADJUDICATION"
DAY = date(2026, 12, 3)  # Strict 2026-12-03 anchor; 2026-12-04 forbidden
TZ_SHANGHAI = timezone(timedelta(hours=8))
CUTOFF_M05 = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_M08_SH = datetime(2026, 12, 3, 16, 30, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_M08_UTC = datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc)
M05_PIN_REF = "m12:m05:20261203:real-baseline"  # requested ref; never saved


def _pure_bundle(real_m05_output=None) -> M08PureInputBundle:
    """Real, unsaved M05 output as an honest BLOCKED pinned read.

    No SAVED status, pinned ref or diagnostic is fabricated: diagnostics are
    exactly the real handover + candidate-set diagnostics, and a missing
    output stays a missing read result.
    """
    if real_m05_output is None:
        return M08PureInputBundle()
    diagnostics = list(real_m05_output.handover_diagnostics)
    if real_m05_output.candidate_set is not None:
        diagnostics.extend(real_m05_output.candidate_set.diagnostics)
    failed = real_m05_output.job_status is ArtifactStatus.FAILED or (
        real_m05_output.candidate_set is not None
        and real_m05_output.candidate_set.artifact_status is ArtifactStatus.FAILED)
    return M08PureInputBundle(m05_read_result=PinnedM05ReadResult(
        read_status=ArtifactStatus.FAILED if failed else ArtifactStatus.BLOCKED,
        save_status=real_m05_output.save_status,
        pinned_version_ref=real_m05_output.pinned_version_ref,
        candidate_set=real_m05_output.candidate_set,
        diagnostics=tuple(diagnostics)))


@unittest.skipUnless(
    RUN_REAL, "set M08_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M08RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        m01_pg = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={M05_PURPOSE},
        )
        m01_hotspot_bridge = M01PostgresM05HotspotBridge(m01_pg)
        catalog, taxonomy, view = load_directory_snapshots(m01_pg, M05_PURPOSE)
        roots = tuple(r.subject_key for r in catalog.rows)
        absent = absent_numeric_key(catalog, taxonomy)
        m04_root_bridge = M04ToM05RootMapBridge(
            catalog_snapshot=catalog, taxonomy_snapshot=taxonomy, cutoff_at=CUTOFF_M05)
        m12_history_port = M12HistoryIdentityUnavailablePort()

        # Run the real baseline M05 pipeline against read-only PostgreSQL (2026-12-03 anchor)
        cls.real_m05_output = run_m05_candidate_discovery(
            CandidateDiscoveryRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_M05,
                run_id="m05-real-baseline-for-m08",
                purpose=M05_PURPOSE,
                directory_view=view, m12_snapshot_version=ANCHOR_SNAPSHOT_VERSION,
            ),
            m01_hotspot_port=m01_hotspot_bridge,
            m04_root_map_port=m04_root_bridge,
            m12_history_port=m12_history_port,
            verified_l1_catalog_roots=roots,
        )
        # A numeric key absent from both real snapshots -> explicit UNKNOWN/WITHHELD
        real_m04_entries = m04_root_bridge.resolve_deterministic_roots(
            subject_keys=(absent,),
            directory_view=view,
            purpose=M05_PURPOSE,
        )
        cls.real_m05_unknown_output = evaluate_candidate_discovery_from_inputs(
            CandidateDiscoveryRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_M05,
                run_id="m05-real-unknown-for-m08",
                purpose=M05_PURPOSE,
                hotspot_batch_id="real-db-m08-batch-20261203",
                directory_view=view,
            ),
            M05PureInputBundle(
                hotspot_batch_result=HotspotBatchReadResult(
                    status=ArtifactStatus.COMPLETE,
                    batch_id="real-db-m08-batch-20261203",
                    source="official_hotspot_rank",
                    records=tuple(
                        RawHotspotRecord(
                            raw_subject_key=k,
                            source="official_hotspot_rank",
                            batch_id="real-db-m08-batch-20261203",
                            trade_date=DAY,
                        )
                        for k in (absent,)
                    ),
                ),
                m04_entries=real_m04_entries,
                verified_l1_catalog_roots=roots,
            ),
        )
        cls.real_bundle = _pure_bundle(cls.real_m05_output)
        cls.unknown_bundle = _pure_bundle(cls.real_m05_unknown_output)
        cls.missing_bundle = _pure_bundle()
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        print(
            "M08_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    # ------------------------------------------------------------------
    # T-M08-01: Real Phase 1A upstream supply fail-closed BLOCKED
    # ------------------------------------------------------------------
    def test_t_m08_01_real_upstream_fail_closed_blocked(self) -> None:
        # Confirm real baseline M05 output is genuinely BLOCKED / WITHHELD / NOT_ATTEMPTED
        self.assertIsNotNone(self.real_m05_output.candidate_set)
        assert self.real_m05_output.candidate_set is not None
        self.assertEqual(ArtifactStatus.BLOCKED, self.real_m05_output.candidate_set.artifact_status)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, self.real_m05_output.save_status)

        # Path A: M08 consumes the real, unsaved M05 baseline output (BLOCKED read)
        req_a = MainlineAdjudicationRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_M08_SH,
            run_id="m08-real-t01-a",
            purpose=M08_PURPOSE,
            m05_pinned_version_ref=M05_PIN_REF,
            persist_to_m12=False,
        )
        out_a = evaluate_mainline_adjudication_from_inputs(
            req_a,
            self.real_bundle,
        )
        assert out_a.batch_result is not None
        batch_a = out_a.batch_result
        self.assertEqual(READ_SEMANTICS_PHASE1A, batch_a.read_semantics)
        self.assertEqual(ArtifactStatus.BLOCKED, batch_a.artifact_status)
        self.assertEqual(ArtifactStatus.BLOCKED, out_a.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, batch_a.digest_publish_eligibility)
        self.assertEqual(PublishEligibility.WITHHELD, out_a.publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_a.save_status)
        self.assertEqual((), batch_a.decisions)
        self.assertEqual((), batch_a.daily_row_projections)
        self.assertEqual((), batch_a.review_queue_proposals)
        diag_codes_a = {d.code for d in batch_a.diagnostics}
        self.assertIn("M08_M05_BATCH_BLOCKED", diag_codes_a)
        self.assertIn("M05_IDENTITY_SOURCE_UNAVAILABLE", diag_codes_a)
        self.assertTrue(verify_m08_digest(batch_a))

        # Path B: Missing M05 read result stays missing (no fabricated payload)
        out_b = evaluate_mainline_adjudication_from_inputs(
            MainlineAdjudicationRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_M08_SH,
                run_id="m08-real-t01-b",
                purpose=M08_PURPOSE,
                m05_pinned_version_ref=M05_PIN_REF,
                persist_to_m12=False,
            ),
            self.missing_bundle,
        )
        assert out_b.batch_result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_b.batch_result.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_b.publish_eligibility)
        self.assertEqual((), out_b.batch_result.decisions)
        self.assertEqual((), out_b.batch_result.review_queue_proposals)
        self.assertTrue(verify_m08_digest(out_b.batch_result))

        # M06/M07 true pinned reads are covered by the stage-3 real-PG probes;
        # this SELECT-only file fabricates no M06/M07 payload.

        # Path C: Real-directory absent-key UNKNOWN M05 output fed into M08 -> also fail-closed BLOCKED
        assert self.real_m05_unknown_output.candidate_set is not None
        self.assertEqual(
            ArtifactStatus.UNKNOWN,
            self.real_m05_unknown_output.candidate_set.artifact_status,
        )
        out_c = evaluate_mainline_adjudication_from_inputs(
            MainlineAdjudicationRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_M08_SH,
                run_id="m08-real-t01-c",
                purpose=M08_PURPOSE,
                m05_pinned_version_ref=M05_PIN_REF,
                persist_to_m12=False,
            ),
            self.unknown_bundle,
        )
        assert out_c.batch_result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_c.batch_result.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_c.publish_eligibility)
        self.assertEqual((), out_c.batch_result.decisions)
        self.assertEqual((), out_c.batch_result.review_queue_proposals)
        self.assertIn("M05_UNMAPPED_HOTSPOT", {d.code for d in out_c.batch_result.diagnostics})
        self.assertTrue(verify_m08_digest(out_c.batch_result))

        self.actual["t_m08_01"] = {
            "m05_real_status": self.real_m05_output.candidate_set.artifact_status.value,
            "m05_real_unknown_status": self.real_m05_unknown_output.candidate_set.artifact_status.value,
            "m08_status": batch_a.artifact_status.value,
            "m08_publish": out_a.publish_eligibility.value,
            "m08_diag_codes": sorted(diag_codes_a),
            "m08_digest": batch_a.content_digest,
            "m08_unknown_path_digest": out_c.batch_result.content_digest,
        }

    # ------------------------------------------------------------------
    # T-M08-02: Deterministic rerun across run_id & equivalent +08:00 / UTC cutoffs
    # ------------------------------------------------------------------
    def test_t_m08_02_deterministic_rerun_same_real_snapshot(self) -> None:
        out_sh = evaluate_mainline_adjudication_from_inputs(
            MainlineAdjudicationRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_M08_SH,
                run_id="m08-real-rerun-sh",
                purpose=M08_PURPOSE,
                m05_pinned_version_ref=M05_PIN_REF,
                persist_to_m12=False,
            ),
            self.real_bundle,
        )
        out_utc = evaluate_mainline_adjudication_from_inputs(
            MainlineAdjudicationRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_M08_UTC,
                run_id="m08-real-rerun-utc",
                purpose=M08_PURPOSE,
                m05_pinned_version_ref=M05_PIN_REF,
                persist_to_m12=False,
            ),
            self.real_bundle,
        )
        assert out_sh.batch_result is not None and out_utc.batch_result is not None
        self.assertEqual(
            out_sh.batch_result.adjudication_version,
            out_utc.batch_result.adjudication_version,
        )
        self.assertEqual(
            out_sh.batch_result.content_digest,
            out_utc.batch_result.content_digest,
        )
        self.assertEqual(
            out_sh.batch_result.content_digest,
            compute_content_digest(out_sh.batch_result),
        )
        self.assertEqual(
            out_utc.batch_result.content_digest,
            compute_content_digest(out_utc.batch_result),
        )

        self.actual["t_m08_02"] = {
            "adjudication_version": out_sh.batch_result.adjudication_version,
            "digest_sh": out_sh.batch_result.content_digest,
            "digest_utc": out_utc.batch_result.content_digest,
        }

    # ------------------------------------------------------------------
    # T-M08-03: Zero formal ledger write side effects & fail-closed handover propagation
    # ------------------------------------------------------------------
    def test_t_m08_03_zero_formal_ledger_write_side_effects(self) -> None:
        out_persist = evaluate_mainline_adjudication_from_inputs(
            MainlineAdjudicationRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_M08_SH,
                run_id="m08-real-t03",
                purpose=M08_PURPOSE,
                m05_pinned_version_ref=M05_PIN_REF,
                persist_to_m12=True,
            ),
            self.real_bundle,
        )
        assert out_persist.batch_result is not None
        batch = out_persist.batch_result
        # Persistence requested with no handover receipt propagates SAVE_FAILED / NOT_PUBLISHED / job_status=FAILED
        # without tampering with computed artifact_status, digest_publish_eligibility, or content_digest
        self.assertEqual(SaveStatus.SAVE_FAILED, out_persist.save_status)
        self.assertIsNone(out_persist.pinned_version_ref)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_persist.publish_eligibility)
        self.assertEqual(ArtifactStatus.FAILED, out_persist.job_status)
        self.assertEqual(ArtifactStatus.BLOCKED, batch.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, batch.digest_publish_eligibility)
        self.assertEqual((), batch.review_queue_proposals)
        self.assertTrue(verify_m08_digest(batch))
        self.assertIn(
            "M08_M12_SAVE_FAILED",
            {d.code for d in out_persist.handover_diagnostics},
        )

        # Verify M08 modules contain zero direct DB/SQL drivers and handover port is append-only
        for mod in (m08_contracts_mod, m08_engine_mod, m08_adapter_mod):
            src = inspect.getsource(mod)
            self.assertNotIn("psycopg2", src)
            self.assertNotIn("sqlalchemy", src)
            self.assertNotIn("redis", src)
        handover_methods = [
            name
            for name in dir(M12AdjudicationHandoverPort)
            if not name.startswith("_")
        ]
        self.assertEqual(["save_adjudication_batch"], handover_methods)

        self.actual["t_m08_03"] = {
            "save_status": out_persist.save_status.value,
            "publish_eligibility": out_persist.publish_eligibility.value,
            "job_status": out_persist.job_status.value,
            "artifact_status_preserved": batch.artifact_status.value,
            "content_digest_verified": verify_m08_digest(batch),
            "handover_port_methods": handover_methods,
        }


if __name__ == "__main__":
    unittest.main()
