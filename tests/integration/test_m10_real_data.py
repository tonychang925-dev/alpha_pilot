"""Real-database SELECT-only integration acceptance tests for M10 Contract v0.1.1 (T-M10-01 .. T-M10-03).

Strictly uses 2026-12-03 anchor day and historical dates <= 2026-12-03 via
PostgresM01Adapter (read-only) wrapped by M01PostgresM10FactBridge, real M03
run_kline_analysis + project_m03_output_to_m10_view, and honest fail-closed
M12FormalHistoryUnavailablePort / M12UpstreamArtifactUnavailablePort while
M09 and M12 remain unmerged in baseline main.

Zero direct SQL, zero mocks/stubs/fakes, zero fabricated M12/M09 snapshots,
zero DB writes, 2026-12-04 strictly forbidden.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import unittest

from core.contracts.m03 import M03AnalysisRequest, M03TargetSpec, ObjectType
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m10 import (
    F10_SOURCE_RETIRED_STATUS,
    M10_AP_R7_NOT_LIVE_OR_BLOCKED,
    M10_CALENDAR_EXCHANGE_BLOCKED,
    M10_MARKET_CLOSED,
    READ_SEMANTICS_PHASE1A,
    M09CycleDependency,
    M10EntryKind,
    PostCycleRoleStudyRequest,
    PreCycleRoleFactsRequest,
)
from engines.market_state_engine.m03_kline_pattern import run_kline_analysis
from engines.theme_engine.m10_role_research import (
    check_m10_invariants,
    compute_content_digest,
    run_post_cycle_role_study,
    run_pre_cycle_role_facts,
)
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)
from source_adapters.market.m10_m01_bridge import (
    M01PostgresM10FactBridge,
    M12FormalHistoryUnavailablePort,
    M12UpstreamArtifactUnavailablePort,
    project_m03_output_to_m10_view,
)

RUN_REAL = os.environ.get("M10_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M10_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
PURPOSE = "M10_ROLE_RESEARCH"
DAY = date(2026, 12, 3)
CLOSED_DAY = date(2026, 11, 29)  # Confirmed Sunday strictly <= 2026-12-03
TZ_SHANGHAI = timezone(timedelta(hours=8))
CUTOFF_E1_TZ8 = datetime(2026, 12, 3, 16, 30, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_E1_UTC = datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc)
CUTOFF_E2_TZ8 = datetime(2026, 12, 3, 17, 0, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_E2_UTC = datetime(2026, 12, 3, 9, 0, 0, tzinfo=timezone.utc)
CUTOFF_CLOSED_TZ8 = datetime(2026, 11, 29, 16, 30, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_CLOSED_UTC = datetime(2026, 11, 29, 8, 30, 0, tzinfo=timezone.utc)
REAL_STOCKS: tuple[str, ...] = ("600519.SH", "000001.SZ")


@unittest.skipUnless(
    RUN_REAL, "set M10_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M10RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.m01_pg = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE},
        )
        cls.m01_bridge = M01PostgresM10FactBridge(cls.m01_pg)
        cls.m12_history_port = M12FormalHistoryUnavailablePort()
        cls.m12_artifact_port = M12UpstreamArtifactUnavailablePort()
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        print(
            "M10_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    def test_t_m10_01_day1_real_upstream_fail_closed_and_a_class_facts(self) -> None:
        # 1. Real M01 A-class calendar on 2026-12-03: SSE open, SZSE BLOCKED
        cal_sse = self.m01_bridge.read_calendar(exchange="SSE", trade_date=DAY, purpose=PURPOSE)
        self.assertEqual(ArtifactStatus.COMPLETE, cal_sse.read_status)
        self.assertTrue(cal_sse.is_open)
        self.assertEqual(date(2026, 12, 2), cal_sse.prev_trade_date)
        self.assertEqual(READ_SEMANTICS_PHASE1A, cal_sse.read_semantics)

        cal_szse = self.m01_bridge.read_calendar(exchange="SZSE", trade_date=DAY, purpose=PURPOSE)
        self.assertEqual(ArtifactStatus.BLOCKED, cal_szse.read_status)
        self.assertIsNone(cal_szse.is_open)

        # 2. Real M01 A-class stock facts on 2026-12-03 (.SH + .SZ):
        # real OHLC/amount/dual turnover/Tushare large net readable; volume_ratio None (never 0);
        # FLOW.F10.NET == SOURCE_RETIRED (never FAILED); DF-07 == BLOCKED (never pct_chg proxy)
        facts = self.m01_bridge.read_scope_stock_facts(
            trade_date=DAY, stock_ids=REAL_STOCKS, purpose=PURPOSE
        )
        self.assertEqual(DAY, facts.trade_date)
        self.assertEqual(READ_SEMANTICS_PHASE1A, facts.read_semantics)
        self.assertEqual(2, len(facts.stock_facts))
        by_id = {sf.stock_id: sf for sf in facts.stock_facts}
        for sid in REAL_STOCKS:
            sf = by_id[sid]
            self.assertIsNotNone(sf.close_price)
            self.assertIsNotNone(sf.pct_chg)
            self.assertIsNotNone(sf.amount_yuan)
            self.assertIsNotNone(sf.turnover_rate_pct)
            self.assertIsNotNone(sf.turnover_rate_f_pct)
            self.assertIsNotNone(sf.tushare_large_net_yuan)
            self.assertEqual(F10_SOURCE_RETIRED_STATUS, sf.f10_source_status)
            self.assertEqual(ArtifactStatus.BLOCKED, sf.df07_limit_status)
            self.assertIsNone(sf.is_limit_up)
            self.assertIsNone(sf.is_limit_down)
            self.assertIsNone(sf.streak_count)
            self.assertIsNone(sf.prior_round_peak_streak)

        # 3. Real M03 projection on 2026-12-03: 600519.SH (SSE PARTIAL) vs 000001.SZ (non-SSE BLOCKED)
        m03_batch = run_kline_analysis(
            M03AnalysisRequest(
                analysis_date=DAY,
                window_start=date(2026, 11, 20),
                cutoff_at=CUTOFF_E1_TZ8,
                targets=(
                    M03TargetSpec("600519.SH", ObjectType.EQUITY, "SSE"),
                    M03TargetSpec("000001.SZ", ObjectType.EQUITY, "SZSE"),
                ),
                purpose=PURPOSE,
                run_id="m10-real-t01-m03",
                strict_pit=False,
            ),
            m01=self.m01_pg,
            m12=None,
        )
        m03_proj = {
            r.object_id: project_m03_output_to_m10_view(
                r,
                pinned_version_ref=r.pinned_version_ref,
                save_status=r.save_status,
                context_trade_date=DAY,
                context_cutoff_at=CUTOFF_E1_TZ8,
            )
            for r in m03_batch.results
        }
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, m03_proj["600519.SH"].save_status)
        self.assertIsNone(m03_proj["600519.SH"].pinned_version_ref)
        self.assertEqual(ArtifactStatus.PARTIAL, m03_proj["600519.SH"].artifact_status)
        self.assertFalse(m03_proj["600519.SH"].blocked_source_permission)
        self.assertIsNotNone(m03_proj["600519.SH"].rc5_below_ma10)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, m03_proj["600519.SH"].deferred_rc03_3_4_status)

        self.assertEqual(SaveStatus.NOT_ATTEMPTED, m03_proj["000001.SZ"].save_status)
        self.assertIsNone(m03_proj["000001.SZ"].pinned_version_ref)
        self.assertEqual(ArtifactStatus.BLOCKED, m03_proj["000001.SZ"].artifact_status)
        self.assertTrue(m03_proj["000001.SZ"].blocked_source_permission)
        self.assertIsNone(m03_proj["000001.SZ"].rc5_below_ma10)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, m03_proj["000001.SZ"].deferred_rc03_3_4_status)

        # 4. E1 & E2 end-to-end on 2026-12-03 with real M01 + honest unprovisioned M12 -> fail-closed BLOCKED
        e1_out = run_pre_cycle_role_facts(
            PreCycleRoleFactsRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_E1_TZ8,
                run_id="m10-real-t01-e1",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                role_snapshot_version="m12:role-prior:20261203:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        self.assertIsNone(e1_out.artifact)
        self.assertEqual(ArtifactStatus.BLOCKED, e1_out.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, e1_out.publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, e1_out.save_status)
        self.assertIn(M10_AP_R7_NOT_LIVE_OR_BLOCKED, {d.code for d in e1_out.handover_diagnostics})

        e2_out = run_post_cycle_role_study(
            PostCycleRoleStudyRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_E2_TZ8,
                run_id="m10-real-t01-e2",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                rc08a_pinned_version_ref="m12:m10-e1:20261203:ML-2026-001:v1",
                m09_e1_pinned_version_ref="m12:m09-e1:20261203:ML-2026-001:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        self.assertIsNone(e2_out.artifact)
        self.assertEqual(ArtifactStatus.BLOCKED, e2_out.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, e2_out.publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, e2_out.save_status)
        self.assertIn(M10_AP_R7_NOT_LIVE_OR_BLOCKED, {d.code for d in e2_out.handover_diagnostics})

        self.actual["t_m10_01"] = {
            "cal_sse_open": cal_sse.is_open,
            "cal_szse_status": cal_szse.read_status.value,
            "m01_600519_close": by_id["600519.SH"].close_price,
            "m01_600519_df07": by_id["600519.SH"].df07_limit_status.value,
            "m01_600519_f10": by_id["600519.SH"].f10_source_status,
            "m01_000001_close": by_id["000001.SZ"].close_price,
            "m03_600519_status": m03_proj["600519.SH"].artifact_status.value,
            "m03_000001_non_sse_blocked": m03_proj["000001.SZ"].blocked_source_permission,
            "e1_job_status": e1_out.job_status.value,
            "e2_job_status": e2_out.job_status.value,
        }

    def test_t_m10_02_deterministic_rerun_real_db(self) -> None:
        # 1. Repeated real M01 A-class reads on 2026-12-03 are byte-identical
        f_a = self.m01_bridge.read_scope_stock_facts(trade_date=DAY, stock_ids=REAL_STOCKS, purpose=PURPOSE)
        f_b = self.m01_bridge.read_scope_stock_facts(trade_date=DAY, stock_ids=REAL_STOCKS, purpose=PURPOSE)
        self.assertEqual(f_a, f_b)

        # 2. Repeated E1 & E2 on real DB verified closed day (2026-11-29 <= 2026-12-03) with
        # different run_ids & equivalent +08:00 / UTC cutoffs -> identical content_digest & study_version
        e1_a = run_pre_cycle_role_facts(
            PreCycleRoleFactsRequest(
                trade_date=CLOSED_DAY,
                cutoff_at=CUTOFF_CLOSED_TZ8,
                run_id="m10-real-t02-e1-a",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261129:v1",
                role_snapshot_version="m12:role-prior:20261129:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        e1_b = run_pre_cycle_role_facts(
            PreCycleRoleFactsRequest(
                trade_date=CLOSED_DAY,
                cutoff_at=CUTOFF_CLOSED_UTC,
                run_id="m10-real-t02-e1-b",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261129:v1",
                role_snapshot_version="m12:role-prior:20261129:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        assert e1_a.artifact is not None and e1_b.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, e1_a.artifact.artifact_status)
        self.assertEqual(READ_SEMANTICS_PHASE1A, e1_a.artifact.read_semantics)
        self.assertEqual(e1_a.artifact.study_version, e1_b.artifact.study_version)
        self.assertEqual(e1_a.artifact.content_digest, e1_b.artifact.content_digest)
        self.assertEqual(e1_a.artifact.content_digest, compute_content_digest(e1_a.artifact))
        self.assertEqual((), check_m10_invariants(e1_a.artifact))
        self.assertIn(M10_MARKET_CLOSED, {d.code for d in e1_a.artifact.diagnostics})

        e2_a = run_post_cycle_role_study(
            PostCycleRoleStudyRequest(
                trade_date=CLOSED_DAY,
                cutoff_at=CUTOFF_CLOSED_TZ8,
                run_id="m10-real-t02-e2-a",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261129:v1",
                rc08a_pinned_version_ref="m12:m10-e1:20261129:ML-2026-001:v1",
                m09_e1_pinned_version_ref="m12:m09-e1:20261129:ML-2026-001:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        e2_b = run_post_cycle_role_study(
            PostCycleRoleStudyRequest(
                trade_date=CLOSED_DAY,
                cutoff_at=CUTOFF_CLOSED_UTC,
                run_id="m10-real-t02-e2-b",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261129:v1",
                rc08a_pinned_version_ref="m12:m10-e1:20261129:ML-2026-001:v1",
                m09_e1_pinned_version_ref="m12:m09-e1:20261129:ML-2026-001:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        assert e2_a.artifact is not None and e2_b.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, e2_a.artifact.artifact_status)
        self.assertEqual(READ_SEMANTICS_PHASE1A, e2_a.artifact.read_semantics)
        self.assertEqual(e2_a.artifact.study_version, e2_b.artifact.study_version)
        self.assertEqual(e2_a.artifact.content_digest, e2_b.artifact.content_digest)
        self.assertEqual(e2_a.artifact.content_digest, compute_content_digest(e2_a.artifact))
        self.assertEqual((), check_m10_invariants(e2_a.artifact))

        self.actual["t_m10_02"] = {
            "e1_closed_digest": e1_a.artifact.content_digest,
            "e2_closed_digest": e2_a.artifact.content_digest,
        }

    def test_t_m10_03_entrypoint_independence_and_zero_write_side_effects(self) -> None:
        # E1 independent execution on real DB closed day (zero M09/E2 dependency)
        e1 = run_pre_cycle_role_facts(
            PreCycleRoleFactsRequest(
                trade_date=CLOSED_DAY,
                cutoff_at=CUTOFF_CLOSED_TZ8,
                run_id="m10-real-t03-e1",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261129:v1",
                role_snapshot_version="m12:role-prior:20261129:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        assert e1.artifact is not None
        self.assertEqual(M10EntryKind.E1_PRE_CYCLE_ROLE_FACTS, e1.artifact.entry_kind)
        self.assertEqual(M09CycleDependency.NONE, e1.artifact.m09_cycle_dependency)
        self.assertFalse(e1.artifact.role_adjudication_performed)
        self.assertFalse(e1.artifact.is_formal_role_ruling)
        self.assertFalse(e1.artifact.formal_cmd_triggered)
        self.assertFalse(e1.artifact.trading_advice_generated)

        # E2 independent execution on real DB closed day (zero backwrite, zero S-leg, zero CMD)
        e2 = run_post_cycle_role_study(
            PostCycleRoleStudyRequest(
                trade_date=CLOSED_DAY,
                cutoff_at=CUTOFF_CLOSED_TZ8,
                run_id="m10-real-t03-e2",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261129:v1",
                rc08a_pinned_version_ref="m12:m10-e1:20261129:ML-2026-001:v1",
                m09_e1_pinned_version_ref="m12:m09-e1:20261129:ML-2026-001:v1",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        assert e2.artifact is not None
        self.assertEqual(M10EntryKind.E2_POST_CYCLE_ROLE_STUDY, e2.artifact.entry_kind)
        self.assertEqual(M09CycleDependency.PINNED_E1_READ_ONLY, e2.artifact.m09_cycle_dependency)
        self.assertFalse(e2.artifact.backwrite_to_m09)
        self.assertFalse(e2.artifact.s_leg_invoked)
        self.assertFalse(e2.artifact.is_formal_role_ruling)
        self.assertFalse(e2.artifact.formal_cmd_triggered)
        self.assertFalse(e2.artifact.trading_advice_generated)

        # Non-SSE exchange blocked cleanly on both E1 and E2
        e1_sz = run_pre_cycle_role_facts(
            PreCycleRoleFactsRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_E1_TZ8,
                run_id="m10-real-t03-sz",
                purpose=PURPOSE,
                target_mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                role_snapshot_version="m12:role-prior:20261203:v1",
                exchange="SZSE",
                persist_to_m12=False,
            ),
            m01_port=self.m01_bridge,
            m12_history_port=self.m12_history_port,
            m12_artifact_port=self.m12_artifact_port,
        )
        self.assertIsNone(e1_sz.artifact)
        self.assertEqual(ArtifactStatus.BLOCKED, e1_sz.job_status)
        self.assertIn(M10_CALENDAR_EXCHANGE_BLOCKED, {d.code for d in e1_sz.handover_diagnostics})

        self.actual["t_m10_03"] = {
            "e1_m09_dep": e1.artifact.m09_cycle_dependency.value,
            "e2_backwrite": e2.artifact.backwrite_to_m09,
            "e2_s_leg": e2.artifact.s_leg_invoked,
            "e1_szse_blocked": e1_sz.job_status.value,
        }


if __name__ == "__main__":
    unittest.main()
