"""Real-database SELECT-only integration acceptance tests for M09 Contract v0.1.1 (T-M09-01 .. T-M09-03).

Strictly uses 2026-12-03 anchor day (2026-12-04 strictly forbidden) via
PostgresM01Adapter (SELECT-only read-only transactions) wrapped by
M01PostgresM09FactBridge and M12M09UnprovisionedAssetReadPort.

Zero direct SQL, zero DB writes, zero mocks/stubs/fakes, zero fabricated
M06/M07/M08/M10/M12 upstream artifacts.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import unittest

from core.contracts.m02 import MarketEnvironmentRequest
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m09 import (
    DEPENDENCY_NONE,
    F10_RETIRED_STATUS,
    M09_AP_R7_NOT_LIVE_OR_BLOCKED,
    M09_CALENDAR_EXCHANGE_BLOCKED,
    M09_M01_DF07_BLOCKED,
    M09_MARKET_CLOSED,
    READ_SEMANTICS_PHASE1A,
    CrossMainlineComparisonRequest,
    CrossMainlineComparisonResult,
    FadeR1StructuralRequest,
    FadeR1StructuralResult,
    FadeR2SentimentRequest,
    FadeR2SentimentResult,
    LiveAdmissionStatus,
    MainlinePersistenceRequest,
    MainlinePersistenceResult,
    SingleMainlineCycleRequest,
    SingleMainlineCycleResult,
)
from engines.market_state_engine.m02_market_env import run_market_environment
from engines.theme_engine.m09_mainline_cycle import (
    compute_content_digest,
    run_cross_mainline_comparison,
    run_fade_r1_structural,
    run_fade_r2_sentiment,
    run_mainline_persistence,
    run_single_mainline_cycle,
    verify_m09_digest,
)
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)
from source_adapters.market.m09_m01_bridge import (
    M01PostgresM09FactBridge,
    M12M09UnprovisionedAssetReadPort,
    project_m02_composite_to_m09_view,
)


RUN_REAL = os.environ.get("M09_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M09_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
PURPOSE = "M09_MAINLINE_CYCLE"
DAY = date(2026, 12, 3)
CLOSED_DAY = date(2026, 11, 29)  # Sunday
WIN_START = date(2026, 11, 27)
TZ_SH = timezone(timedelta(hours=8))
CUTOFF_SH = datetime(2026, 12, 3, 16, 30, 0, tzinfo=TZ_SH)
CUTOFF_UTC = datetime(2026, 12, 3, 8, 30, 0, tzinfo=timezone.utc)
REAL_STOCK_SAMPLE: tuple[str, ...] = ("000001.SZ", "600519.SH", "601318.SH")


@unittest.skipUnless(
    RUN_REAL, "set M09_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M09RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.m01_pg = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE},
        )
        cls.fact_bridge = M01PostgresM09FactBridge(cls.m01_pg)
        # Real M02 run on 2026-12-03 (unsaved since M12 is unmerged)
        m02_out = run_market_environment(
            MarketEnvironmentRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                index_ids=("1:000001",),
                strict_pit=False,
                purpose=PURPOSE,
                run_id="m09-real-m02-ref",
            ),
            m01=cls.m01_pg,
            m12=None,
            allow_current_read=True,
        )
        assert m02_out.composite is not None
        cls.m02_real_view = project_m02_composite_to_m09_view(
            m02_out.composite,
            pinned_version_ref=None,
            save_status=SaveStatus.NOT_ATTEMPTED,
            publish_eligibility=PublishEligibility.NOT_PUBLISHED,
        )
        cls.asset_port = M12M09UnprovisionedAssetReadPort()
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        print(
            "M09_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    def test_t_m09_01_phase1a_real_supply_and_fail_closed_all_5_entries(self) -> None:
        # 1. Real SSE calendar on 2026-12-03 & closed day 2026-11-29 & non-SSE BLOCKED
        cal_open = self.fact_bridge.read_calendar(
            exchange="SSE",
            trade_date=DAY,
            window_start_date=WIN_START,
            purpose=PURPOSE,
        )
        self.assertEqual(ArtifactStatus.COMPLETE, cal_open.read_status)
        self.assertIs(True, cal_open.is_open)
        self.assertEqual(READ_SEMANTICS_PHASE1A, cal_open.read_semantics)
        self.assertIn(DAY, cal_open.open_trading_dates_window)
        self.assertNotIn(CLOSED_DAY, cal_open.open_trading_dates_window)

        cal_szse = self.fact_bridge.read_calendar(
            exchange="SZSE",
            trade_date=DAY,
            window_start_date=None,
            purpose=PURPOSE,
        )
        self.assertEqual(ArtifactStatus.BLOCKED, cal_szse.read_status)
        self.assertIn(M09_CALENDAR_EXCHANGE_BLOCKED, {d.code for d in cal_szse.diagnostics})

        # 2. Real M01 A-class facts on 2026-12-03 (breadth, -5%, Tushare, F10 SOURCE_RETIRED, DF-07 BLOCKED)
        facts = self.fact_bridge.read_mainline_facts(
            trade_date=DAY,
            mainline_id="ML-REAL-SAMPLE",
            scope_version="scope-real-sample",
            dedup_member_stock_ids=REAL_STOCK_SAMPLE,
            purpose=PURPOSE,
        )
        self.assertEqual(READ_SEMANTICS_PHASE1A, facts.read_semantics)
        self.assertEqual(len(REAL_STOCK_SAMPLE), facts.member_count)
        self.assertIn(facts.breadth_status, (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL))
        self.assertIsNotNone(facts.adv_count)
        self.assertIsNotNone(facts.dec_count)
        self.assertIsNotNone(facts.big_loss_count)
        self.assertEqual(F10_RETIRED_STATUS, facts.f10_source_status)
        self.assertEqual(ArtifactStatus.BLOCKED, facts.df07_limit_status)
        self.assertIsNone(facts.limit_up_count)
        self.assertIsNone(facts.limit_down_count)
        self.assertIsNone(facts.known_limit_denom)
        self.assertIsNone(facts.big_loss_threshold_basis_id)
        self.assertIn(M09_M01_DF07_BLOCKED, {d.code for d in facts.diagnostics})

        # Real M02 projection honestly reports NOT_ATTEMPTED (M12 unmerged)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, self.m02_real_view.save_status)
        self.assertEqual(5576, self.m02_real_view.market_big_loss_known_denom)
        self.assertEqual(117, self.m02_real_view.market_big_loss_count)

        # 3. All 5 public entrypoints fail-closed BLOCKED on 2026-12-03 while M12 RS-05 is unprovisioned
        e1_out = run_single_mainline_cycle(
            SingleMainlineCycleRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="m09-real-t01-e1",
                purpose=PURPOSE,
                exchange="SSE",
                mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                m02_pinned_version_ref=None,
                m03_pinned_version_ref=None,
                m10_pre_pinned_version_ref=None,
                persist_to_m12=False,
            ),
            fact_port=self.fact_bridge,
            asset_port=self.asset_port,
        )
        e2_out = run_cross_mainline_comparison(
            CrossMainlineComparisonRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="m09-real-t01-e2",
                purpose=PURPOSE,
                exchange="SSE",
                live_snapshot_version="m12:live:20261203:v1",
                pinned_e1_version_refs=(),
                persist_to_m12=False,
            ),
            fact_port=self.fact_bridge,
            asset_port=self.asset_port,
        )
        e3_out = run_fade_r1_structural(
            FadeR1StructuralRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="m09-real-t01-e3",
                purpose=PURPOSE,
                exchange="SSE",
                mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                m03_pinned_version_ref=None,
                persist_to_m12=False,
            ),
            fact_port=self.fact_bridge,
            asset_port=self.asset_port,
        )
        e4_out = run_fade_r2_sentiment(
            FadeR2SentimentRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="m09-real-t01-e4",
                purpose=PURPOSE,
                exchange="SSE",
                mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                m02_pinned_version_ref=None,
                persist_to_m12=False,
            ),
            fact_port=self.fact_bridge,
            asset_port=self.asset_port,
        )
        e5_out = run_mainline_persistence(
            MainlinePersistenceRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id="m09-real-t01-e5",
                purpose=PURPOSE,
                exchange="SSE",
                mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                window_start_date=WIN_START,
                persist_to_m12=False,
            ),
            fact_port=self.fact_bridge,
            asset_port=self.asset_port,
        )

        for name, out in (
            ("E1", e1_out),
            ("E2", e2_out),
            ("E3", e3_out),
            ("E4", e4_out),
            ("E5", e5_out),
        ):
            with self.subTest(entry=name):
                assert out.artifact is not None
                self.assertEqual(ArtifactStatus.BLOCKED, out.artifact.artifact_status)
                self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
                self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
                self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
                self.assertEqual(READ_SEMANTICS_PHASE1A, out.artifact.read_semantics)
                self.assertFalse(out.artifact.formal_fade_confirmed)
                self.assertFalse(out.artifact.live_exit_applied)
                self.assertIn(
                    M09_AP_R7_NOT_LIVE_OR_BLOCKED,
                    {d.code for d in out.artifact.diagnostics},
                )
                self.assertTrue(verify_m09_digest(out.artifact))

        # 4. Real closed market day (2026-11-29 Sunday) short-circuits to NOT_EVALUABLE (M09_MARKET_CLOSED)
        closed_cut = datetime(2026, 11, 29, 16, 30, 0, tzinfo=TZ_SH)
        e1_closed = run_single_mainline_cycle(
            SingleMainlineCycleRequest(
                trade_date=CLOSED_DAY,
                cutoff_at=closed_cut,
                run_id="m09-real-t01-closed",
                purpose=PURPOSE,
                exchange="SSE",
                mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261129:v1",
                m02_pinned_version_ref=None,
                m03_pinned_version_ref=None,
                m10_pre_pinned_version_ref=None,
                persist_to_m12=False,
            ),
            fact_port=self.fact_bridge,
            asset_port=self.asset_port,
        )
        assert e1_closed.artifact is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, e1_closed.artifact.artifact_status)
        self.assertEqual(
            LiveAdmissionStatus.NOT_EVALUABLE_MARKET_CLOSED,
            e1_closed.artifact.live_admission_status,
        )
        self.assertIn(M09_MARKET_CLOSED, {d.code for d in e1_closed.artifact.diagnostics})

        self.actual["t_m09_01"] = {
            "calendar_open_days_window": [d.isoformat() for d in cal_open.open_trading_dates_window],
            "m01_sample_breadth": {
                "adv": facts.adv_count,
                "dec": facts.dec_count,
                "flat": facts.flat_count,
                "big_loss": facts.big_loss_count,
                "tushare_large_net_yuan": facts.tushare_large_net_yuan,
                "f10_source_status": facts.f10_source_status,
                "df07_limit_status": facts.df07_limit_status.value,
            },
            "m02_real_e05": {
                "known_denom": self.m02_real_view.market_big_loss_known_denom,
                "big_loss_count": self.m02_real_view.market_big_loss_count,
                "save_status": self.m02_real_view.save_status.value,
            },
            "entries_2026_12_03": {
                "E1": e1_out.artifact.artifact_status.value,
                "E2": e2_out.artifact.artifact_status.value,
                "E3": e3_out.artifact.artifact_status.value,
                "E4": e4_out.artifact.artifact_status.value,
                "E5": e5_out.artifact.artifact_status.value,
            },
            "closed_day_status": e1_closed.artifact.artifact_status.value,
        }

    def test_t_m09_02_deterministic_rerun_across_timezones_and_run_ids(self) -> None:
        # Real M01 facts deterministic across repeated reads
        f1 = self.fact_bridge.read_mainline_facts(
            trade_date=DAY,
            mainline_id="ML-2026-001",
            scope_version="scope-v1",
            dedup_member_stock_ids=REAL_STOCK_SAMPLE,
            purpose=PURPOSE,
        )
        f2 = self.fact_bridge.read_mainline_facts(
            trade_date=DAY,
            mainline_id="ML-2026-001",
            scope_version="scope-v1",
            dedup_member_stock_ids=REAL_STOCK_SAMPLE,
            purpose=PURPOSE,
        )
        self.assertEqual(f1, f2)

        # All 5 entrypoints run twice with +08:00 vs UTC and different run_ids -> identical digest & study_version
        pairs = [
            (
                "E1",
                run_single_mainline_cycle(
                    SingleMainlineCycleRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="rerun-a",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        m02_pinned_version_ref=None, m03_pinned_version_ref=None,
                        m10_pre_pinned_version_ref=None, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
                run_single_mainline_cycle(
                    SingleMainlineCycleRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_UTC, run_id="rerun-b",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        m02_pinned_version_ref=None, m03_pinned_version_ref=None,
                        m10_pre_pinned_version_ref=None, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
            ),
            (
                "E2",
                run_cross_mainline_comparison(
                    CrossMainlineComparisonRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="rerun-a",
                        purpose=PURPOSE, exchange="SSE",
                        live_snapshot_version="m12:live:20261203:v1",
                        pinned_e1_version_refs=(), persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
                run_cross_mainline_comparison(
                    CrossMainlineComparisonRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_UTC, run_id="rerun-b",
                        purpose=PURPOSE, exchange="SSE",
                        live_snapshot_version="m12:live:20261203:v1",
                        pinned_e1_version_refs=(), persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
            ),
            (
                "E3",
                run_fade_r1_structural(
                    FadeR1StructuralRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="rerun-a",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        m03_pinned_version_ref=None, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
                run_fade_r1_structural(
                    FadeR1StructuralRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_UTC, run_id="rerun-b",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        m03_pinned_version_ref=None, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
            ),
            (
                "E4",
                run_fade_r2_sentiment(
                    FadeR2SentimentRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="rerun-a",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        m02_pinned_version_ref=None, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
                run_fade_r2_sentiment(
                    FadeR2SentimentRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_UTC, run_id="rerun-b",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        m02_pinned_version_ref=None, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
            ),
            (
                "E5",
                run_mainline_persistence(
                    MainlinePersistenceRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="rerun-a",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        window_start_date=WIN_START, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
                run_mainline_persistence(
                    MainlinePersistenceRequest(
                        trade_date=DAY, cutoff_at=CUTOFF_UTC, run_id="rerun-b",
                        purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                        live_snapshot_version="m12:live:20261203:v1",
                        window_start_date=WIN_START, persist_to_m12=False,
                    ),
                    fact_port=self.fact_bridge, asset_port=self.asset_port,
                ),
            ),
        ]

        digests: dict[str, str] = {}
        for name, out_sh, out_utc in pairs:
            with self.subTest(entry=name):
                assert out_sh.artifact is not None and out_utc.artifact is not None
                self.assertEqual(out_sh.artifact.study_version, out_utc.artifact.study_version)
                self.assertEqual(out_sh.artifact.content_digest, out_utc.artifact.content_digest)
                self.assertEqual(
                    out_sh.artifact.content_digest, compute_content_digest(out_sh.artifact)
                )
                self.assertEqual(READ_SEMANTICS_PHASE1A, out_sh.artifact.read_semantics)
                digests[name] = out_sh.artifact.content_digest
        self.actual["t_m09_02_digests"] = digests

    def test_t_m09_03_five_entries_physical_independence_and_zero_write_side_effects(self) -> None:
        # Execute in reverse order independently; confirm zero cross-entry chaining & zero formal write flags
        out_e5 = run_mainline_persistence(
            MainlinePersistenceRequest(
                trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="ind-e5",
                purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                window_start_date=WIN_START, persist_to_m12=False,
            ),
            fact_port=self.fact_bridge, asset_port=self.asset_port,
        )
        out_e4 = run_fade_r2_sentiment(
            FadeR2SentimentRequest(
                trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="ind-e4",
                purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                persist_to_m12=False,
            ),
            fact_port=self.fact_bridge, asset_port=self.asset_port,
        )
        out_e3 = run_fade_r1_structural(
            FadeR1StructuralRequest(
                trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="ind-e3",
                purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                m03_pinned_version_ref=None, persist_to_m12=False,
            ),
            fact_port=self.fact_bridge, asset_port=self.asset_port,
        )
        out_e2 = run_cross_mainline_comparison(
            CrossMainlineComparisonRequest(
                trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="ind-e2",
                purpose=PURPOSE, exchange="SSE",
                live_snapshot_version="m12:live:20261203:v1",
                pinned_e1_version_refs=(), persist_to_m12=False,
            ),
            fact_port=self.fact_bridge, asset_port=self.asset_port,
        )
        out_e1 = run_single_mainline_cycle(
            SingleMainlineCycleRequest(
                trade_date=DAY, cutoff_at=CUTOFF_SH, run_id="ind-e1",
                purpose=PURPOSE, exchange="SSE", mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
                m02_pinned_version_ref=None, m03_pinned_version_ref=None,
                m10_pre_pinned_version_ref=None, persist_to_m12=False,
            ),
            fact_port=self.fact_bridge, asset_port=self.asset_port,
        )

        assert isinstance(out_e1.artifact, SingleMainlineCycleResult)
        assert isinstance(out_e2.artifact, CrossMainlineComparisonResult)
        assert isinstance(out_e3.artifact, FadeR1StructuralResult)
        assert isinstance(out_e4.artifact, FadeR2SentimentResult)
        assert isinstance(out_e5.artifact, MainlinePersistenceResult)

        self.assertFalse(out_e2.artifact.backwrite_to_single_line)
        self.assertEqual(DEPENDENCY_NONE, out_e3.artifact.r2_dependency)
        self.assertEqual(DEPENDENCY_NONE, out_e3.artifact.cycle_risk_gate_dependency)
        self.assertEqual(DEPENDENCY_NONE, out_e4.artifact.r1_dependency)
        self.assertEqual(DEPENDENCY_NONE, out_e4.artifact.cycle_risk_gate_dependency)
        self.assertFalse(out_e5.artifact.backwrite_to_cycle_or_fade)
        self.assertFalse(out_e5.artifact.triggers_live_or_fade)
        for out in (out_e1, out_e2, out_e3, out_e4, out_e5):
            assert out.artifact is not None
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
            self.assertFalse(out.artifact.formal_fade_confirmed)
            self.assertFalse(out.artifact.live_exit_applied)

        self.actual["t_m09_03"] = {"all_five_independent_zero_writes": True}


if __name__ == "__main__":
    unittest.main()
