"""Real-database SELECT-only integration acceptance tests for M06 Contract v0.1 (T-M06-01 .. T-M06-03).

Strictly uses 2026-12-03 anchor day via PostgresM01Adapter (read-only) -> M01PostgresM04Bridge
-> run_m04_evidence -> M06PinnedAssetReadBridge -> evaluate_industry_logic.
Zero direct SQL in M06, zero market fields, zero DB writes, 2026-12-04 strictly forbidden.

阶段2处置：本文件是历史隔离的引擎回归。内存 bridge 与手填历史引用是
测试替身，只迁移、不作真 M12 pinned/SAVED 正向证明；真证明只在临时
schema 探针与阶段2真跑。正向装配不可达此 bridge。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
import unittest

from core.contracts.m04 import (
    ArtifactStatus as M04ArtifactStatus,
    M04EvidenceRunRequest,
)
from core.contracts.m05 import (
    ArtifactStatus,
    PublishEligibility,
    SaveStatus,
)
from core.contracts.m06 import (
    FORBIDDEN_MARKET_OR_RAW_KEYS,
    READ_SEMANTICS_PHASE1A,
    DailyM04PinnedRefs,
    EvaluationWindow,
    IndustryLogicEvalRequest,
    LegalResearchScopeRef,
    LiveMainlineScopeRecord,
    M04EvidenceTrack,
    ScopeSourceType,
    SlegAuthorityKind,
)
from engines.theme_engine.m04_root_evidence import run_m04_evidence
from engines.theme_engine.m06_industry_logic import (
    build_digest_preimage,
    compute_content_digest,
    evaluate_industry_logic,
)
from source_adapters.jyhf.m04_m01_bridge import M01PostgresM04Bridge
from source_adapters.jyhf.m06_upstream_bridge import M06PinnedAssetReadBridge
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)
from tests.integration.stage1_directory import load_directory_snapshots

RUN_REAL = os.environ.get("M06_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M06_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
PURPOSE_M04 = "M04_THEME_ROOT_EVIDENCE"
PURPOSE_M06 = "M06_INDUSTRY_LOGIC_EVAL"
DAY = date(2026, 12, 3)
TZ_SHANGHAI = timezone(timedelta(hours=8))
TZ_UTC = timezone.utc
CUTOFF_SH = datetime(2026, 12, 3, 16, 15, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_UTC = datetime(2026, 12, 3, 8, 15, 0, tzinfo=TZ_UTC)
CUTOFF_M04 = datetime(2026, 12, 3, 16, 0, 0, tzinfo=TZ_SHANGHAI)
JIUYAN_BATCH_1203 = "6f63c016-f755-4e2a-a1bc-fdd51ac43c28"
REF_JYHF = "historical-memory-bridge:m04:jyhf-ev:20261203"
REF_JIUYAN_EV = "historical-memory-bridge:m04:jiuyan-ev:20261203"
REF_JIUYAN_LOGIC = "historical-memory-bridge:m04:jiuyan-logic:20261203"


def _collect_all_json_keys(obj: object) -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(str(k).lower())
            keys.update(_collect_all_json_keys(v))
    elif isinstance(obj, list):
        for item in obj:
            keys.update(_collect_all_json_keys(item))
    return keys


@unittest.skipUnless(
    RUN_REAL, "set M06_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M06RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        m01_pg = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE_M04, PURPOSE_M06},
        )
        cls.m04_bridge = M01PostgresM04Bridge(m01_pg)
        cls.catalog, cls.taxonomy, cls.view = load_directory_snapshots(m01_pg, PURPOSE_M04)
        # Execute real M04 on 2026-12-03 anchor day to produce real Phase 1A day-1 3-track outputs
        m04_req = M04EvidenceRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_M04,
            run_id="m06-real-setup-m04",
            purpose=PURPOSE_M04,
            jiuyan_batch_id=JIUYAN_BATCH_1203,
            directory_view=cls.view,
            strict_pit=False,
        )
        cls.m04_out = run_m04_evidence(m04_req, m01=cls.m04_bridge, catalog_snapshot=cls.catalog, taxonomy_snapshot=cls.taxonomy)
        assert cls.m04_out.jyhf_event_evidence is not None
        assert cls.m04_out.jiuyan_event_evidence is not None
        assert cls.m04_out.jiuyan_industry_logic_evidence is not None

        cls.pinned_m04 = {
            (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, DAY, REF_JYHF): cls.m04_out.jyhf_event_evidence,
            (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, DAY, REF_JIUYAN_EV): cls.m04_out.jiuyan_event_evidence,
            (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, DAY, REF_JIUYAN_LOGIC): cls.m04_out.jiuyan_industry_logic_evidence,
        }
        cls.live_scopes = {
            ("ML-REAL-20261203", "rs05-real-20261203-v1", DAY): (
                CUTOFF_M04,
                LiveMainlineScopeRecord(
                    mainline_id="ML-REAL-20261203",
                    scope_version="scope-real-20261203-v1",
                    representative_root_id="13",
                    member_root_ids=("10", "13", "133"),
                    l1_verification_refs=("rs05-real-20261203-v1#ML-REAL-20261203",),
                ),
            )
        }
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        print(
            "M06_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    def _make_live_request(
        self,
        *,
        run_id: str,
        cutoff_at: datetime = CUTOFF_SH,
    ) -> IndustryLogicEvalRequest:
        return IndustryLogicEvalRequest(
            trade_date=DAY,
            cutoff_at=cutoff_at,
            evaluation_window=EvaluationWindow(
                start_date=DAY,
                end_date=DAY,
                trading_dates=(DAY,),
            ),
            scope_ref=LegalResearchScopeRef(
                scope_source_type=ScopeSourceType.M12_LIVE_MAINLINE,
                scope_version="scope-real-20261203-v1",
                representative_root_id="13",
                member_root_ids=("10", "13", "133"),
                mainline_id="ML-REAL-20261203",
                m12_live_snapshot_version="rs05-real-20261203-v1",
                l1_verification_refs=("rs05-real-20261203-v1#ML-REAL-20261203",),
            ),
            m04_pinned_refs_by_date=(
                DailyM04PinnedRefs(
                    trade_date=DAY,
                    jyhf_event_ref=REF_JYHF,
                    jiuyan_event_ref=REF_JIUYAN_EV,
                    jiuyan_industry_logic_ref=REF_JIUYAN_LOGIC,
                ),
            ),
            run_id=run_id,
            purpose=PURPOSE_M06,
            read_semantics=READ_SEMANTICS_PHASE1A,
            strict_pit=False,
            persist_to_m12=False,
        )

    def test_t_m06_01_phase1a_day1_real_upstream_fail_closed(self) -> None:
        # Confirm real DB M04 day-1 baseline: P1=BLOCKED, P2=NOT_EVALUABLE, P3=NOT_EVALUABLE
        assert self.m04_out.jyhf_event_evidence is not None
        assert self.m04_out.jiuyan_event_evidence is not None
        assert self.m04_out.jiuyan_industry_logic_evidence is not None
        self.assertEqual(M04ArtifactStatus.BLOCKED, self.m04_out.jyhf_event_evidence.artifact_status)
        self.assertEqual(M04ArtifactStatus.NOT_EVALUABLE, self.m04_out.jiuyan_event_evidence.artifact_status)
        self.assertEqual(M04ArtifactStatus.NOT_EVALUABLE, self.m04_out.jiuyan_industry_logic_evidence.artifact_status)

        bridge = M06PinnedAssetReadBridge(
            pinned_m04_tracks=self.pinned_m04,
            live_mainline_scopes=self.live_scopes,
            m04_m01_port_for_rc01=self.m04_bridge,
            rc01_directory_view=self.view,
        )
        req = self._make_live_request(run_id="m06-real-t01")
        out = evaluate_industry_logic(req, upstream_port=bridge)

        self.assertIsNotNone(out.result)
        assert out.result is not None
        self.assertEqual(READ_SEMANTICS_PHASE1A, out.result.read_semantics)
        self.assertEqual(ArtifactStatus.COMPLETE, out.result.stage_statuses.admission_status)
        self.assertEqual(ArtifactStatus.BLOCKED, out.result.stage_statuses.evidence_timeline_status)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out.result.stage_statuses.s_leg_status)
        self.assertEqual(ArtifactStatus.BLOCKED, out.result.artifact_status)
        self.assertEqual(ArtifactStatus.BLOCKED, out.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)
        self.assertEqual(
            SlegAuthorityKind.NOT_ENABLED, out.result.s_leg_producer_authority.authority_kind
        )
        self.assertIsNone(out.result.logic_state)
        self.assertIsNone(out.result.logic_level)
        self.assertIsNone(out.result.line_classification)
        self.assertIsNone(out.result.logic_type)
        self.assertIn("M06_M04_ALL_TRACKS_BLOCKED", {d.code for d in out.result.diagnostics})
        self.assertEqual(out.result.content_digest, compute_content_digest(out.result))

        # 历史 workshop RC-01 在阶段2仍 fail-closed，必须 BLOCKED
        ws_req = IndustryLogicEvalRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            evaluation_window=EvaluationWindow(start_date=DAY, end_date=DAY, trading_dates=(DAY,)),
            scope_ref=LegalResearchScopeRef(
                scope_source_type=ScopeSourceType.WORKSHOP_SPECIFIED,
                scope_version="ws-real-20261203-v1",
                representative_root_id="13",
                member_root_ids=("10", "13", "133"),
                l1_verification_refs=("rc01:real:20261203",),
                workshop_authorization_ref="ws-auth:real:20261203",
            ),
            m04_pinned_refs_by_date=(
                DailyM04PinnedRefs(DAY, REF_JYHF, REF_JIUYAN_EV, REF_JIUYAN_LOGIC),
            ),
            run_id="m06-real-t01-ws",
            purpose=PURPOSE_M06,
            persist_to_m12=False,
        )
        out_ws = evaluate_industry_logic(ws_req, upstream_port=bridge)
        assert out_ws.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_ws.result.artifact_status)
        self.assertTrue({"M06_L1_VERIFICATION_INVALID", "M06_L1_VERIFICATION_STAGE2_PENDING"} & {d.code for d in out_ws.result.diagnostics})

        self.actual["t_m06_01"] = {
            "artifact_status": out.result.artifact_status.value,
            "evidence_timeline_status": out.result.stage_statuses.evidence_timeline_status.value,
            "s_leg_status": out.result.stage_statuses.s_leg_status.value,
            "publish_eligibility": out.publish_eligibility.value,
            "diagnostic_codes": sorted({d.code for d in out.result.diagnostics}),
            "ws_rc01_status": out_ws.result.artifact_status.value,
            "evaluation_version": out.result.evaluation_version,
            "content_digest": out.result.content_digest,
        }

    def test_t_m06_02_deterministic_rerun_digest_consistency(self) -> None:
        bridge = M06PinnedAssetReadBridge(
            pinned_m04_tracks=self.pinned_m04,
            live_mainline_scopes=self.live_scopes,
        )
        req_sh = self._make_live_request(run_id="m06-real-rerun-sh", cutoff_at=CUTOFF_SH)
        req_utc = self._make_live_request(run_id="m06-real-rerun-utc", cutoff_at=CUTOFF_UTC)

        out_sh = evaluate_industry_logic(req_sh, upstream_port=bridge)
        out_utc = evaluate_industry_logic(req_utc, upstream_port=bridge)

        assert out_sh.result is not None and out_utc.result is not None
        self.assertEqual(out_sh.result.evaluation_version, out_utc.result.evaluation_version)
        self.assertEqual(out_sh.result.content_digest, out_utc.result.content_digest)
        self.assertEqual(out_sh.result.content_digest, compute_content_digest(out_sh.result))
        self.assertEqual(out_utc.result.content_digest, compute_content_digest(out_utc.result))

        self.actual["t_m06_02"] = {
            "evaluation_version": out_sh.result.evaluation_version,
            "content_digest": out_sh.result.content_digest,
            "rerun_exact_match": out_sh.result.content_digest == out_utc.result.content_digest,
        }

    def test_t_m06_03_zero_market_fields_and_zero_ledger_write_side_effects(self) -> None:
        bridge = M06PinnedAssetReadBridge(
            pinned_m04_tracks=self.pinned_m04,
            live_mainline_scopes=self.live_scopes,
        )
        # Verify bridge structurally exposes zero get_latest_* methods
        self.assertFalse(any(attr.startswith("get_latest") for attr in dir(bridge)))

        req = self._make_live_request(run_id="m06-real-t03")
        out = evaluate_industry_logic(req, upstream_port=bridge)
        assert out.result is not None

        # Audit port calls: strictly M12 live scope + M04 pinned tracks, zero M05 / market / CMD calls
        called_methods = {name for name, _ in bridge.call_log}
        self.assertEqual({"read_live_mainline_scope", "read_pinned_m04_track"}, called_methods)
        self.assertNotIn("read_pinned_m05_candidate_set", called_methods)

        # Audit full 31-key preimage for zero forbidden market/raw keys
        preimage = build_digest_preimage(out.result)
        all_keys = _collect_all_json_keys(preimage)
        overlap = all_keys.intersection(FORBIDDEN_MARKET_OR_RAW_KEYS)
        self.assertEqual(set(), overlap)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)

        self.actual["t_m06_03"] = {
            "called_methods": sorted(called_methods),
            "call_count": len(bridge.call_log),
            "market_key_overlap": sorted(overlap),
            "save_status": out.save_status.value,
        }


if __name__ == "__main__":
    unittest.main()
