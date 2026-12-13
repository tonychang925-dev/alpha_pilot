"""Real-database SELECT-only integration acceptance tests for M07 Contract v0.1 (T-M07-01 .. T-M07-04).

Strictly uses 2026-12-03 anchor day (and 2026-12-06 closed SSE Sunday for T-M07-03)
via PostgresM01Adapter (read-only) wrapped by M01PostgresM07Bridge, real M04
OfficialRootFundingScope source supply (SELECT-only; true M12 pinned proof is
in the temporary-schema probes, never a hand-built SAVED projection),
and real cryptographic HmacWorkshopCredentialVerifier.
Zero direct SQL, zero mocks/stubs/fakes, zero DB writes, 2026-12-04 strictly forbidden.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import os
import unittest

from core.contracts.m01 import Scope
from core.contracts.m07 import (
    READ_SEMANTICS_PHASE1A,
    WORKSHOP_REQUIRED_PERMISSION,
    ArtifactStatus,
    EffectiveMarketState,
    FieldStatus,
    M07PureInputBundle,
    MarketRecognitionRunRequest,
    PublishEligibility,
    ReturnInterval,
    ReturnUnit,
    SaveStatus,
    ScopeCoverageState,
    ScopeGranularity,
    ScopeSourceKind,
    TargetScopeRef,
    VerifiedWorkshopCredentialClaims,
    WorkshopCredentialVerificationResult,
    WorkshopCredentialVerifyStatus,
)
from engines.market_state_engine.m01_facts import compute_breadth, tushare_large_net
from engines.theme_engine.m07_market_recognition import (
    HmacWorkshopCredentialVerifier,
    compute_content_digest,
    compute_workshop_scope_content_digest,
    evaluate_market_recognition_from_inputs,
    quantize_and_format_decimal,
    run_m07_market_recognition,
)
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter,
    psycopg2_connection_factory,
)
from core.contracts.m04 import CONTRACT_VERSION_FROZEN as M04_CONTRACT_FROZEN
from core.contracts.m04 import M04EvidenceRunRequest
from engines.theme_engine.m04_root_evidence import run_m04_evidence
from source_adapters.jyhf.m04_m01_bridge import M01PostgresM04Bridge
from source_adapters.market.m07_m01_bridge import (
    M01PostgresM07Bridge,
    M12ReadUnavailableM07Port,
)
from tests.integration.stage1_directory import load_directory_snapshots

RUN_REAL = os.environ.get("M07_REAL_DB") == "1"
DB_DSN = os.environ.get(
    "M07_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432"
)
PURPOSE = "M07_MARKET_RECOGNITION"
DAY_ANCHOR = date(2026, 12, 3)
DAY_CLOSED = date(2026, 12, 6)  # Sunday (SSE closed)
TZ_SHANGHAI = timezone(timedelta(hours=8))
CUTOFF_SH = datetime(2026, 12, 3, 16, 15, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_UTC = datetime(2026, 12, 3, 8, 15, 0, tzinfo=timezone.utc)
CUTOFF_CLOSED_SH = datetime(2026, 12, 6, 16, 15, 0, tzinfo=TZ_SHANGHAI)
SSE_BASKET: tuple[str, ...] = ("600000.SH", "600519.SH", "601318.SH")
WS_ISSUER_ID = "owner-workshop-authority"
WS_ISSUER_SECRET = b"alphapilot-m07-real-db-test-hmac-key"
WS_PRINCIPAL_ID = "ws-researcher-01"


def _issue_signed_ws_request(
    *,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    scope_id: str,
    scope_version: str,
    scope_granularity: ScopeGranularity,
    explicit_stock_ids: tuple[str, ...] | None = None,
    representative_root_id: str | None = None,
    member_root_ids: tuple[str, ...] = (),
    calendar_exchange: str = "SSE",
    m04_official_scope_pinned_ref: str | None = None,
) -> tuple[MarketRecognitionRunRequest, VerifiedWorkshopCredentialClaims]:
    draft_tsr = TargetScopeRef(
        scope_source_kind=ScopeSourceKind.WORKSHOP_EXPLICIT,
        scope_id=scope_id,
        scope_version=scope_version,
        scope_granularity=scope_granularity,
        representative_root_id=representative_root_id,
        member_root_ids=member_root_ids,
        scope_source_credential=None,
        explicit_stock_ids=explicit_stock_ids,
    )
    scope_digest = compute_workshop_scope_content_digest(
        trade_date=trade_date, target_scope_ref=draft_tsr
    )
    claims = VerifiedWorkshopCredentialClaims(
        credential_id=f"ws-cred-{scope_id}-{trade_date:%Y%m%d}",
        issuer_id=WS_ISSUER_ID,
        authorized_principal_id=WS_PRINCIPAL_ID,
        bound_scope_id=scope_id,
        bound_scope_version=scope_version,
        bound_trade_date=trade_date,
        bound_scope_granularity=scope_granularity,
        bound_scope_content_digest=scope_digest,
        issued_at=cutoff_at - timedelta(hours=1),
        not_before=cutoff_at - timedelta(minutes=30),
        expires_at=cutoff_at + timedelta(hours=2),
        revoked=False,
        allowed_permissions=frozenset({WORKSHOP_REQUIRED_PERMISSION}),
    )
    token = HmacWorkshopCredentialVerifier.issue_token(
        claims=claims, secret=WS_ISSUER_SECRET
    )
    tsr = TargetScopeRef(
        scope_source_kind=ScopeSourceKind.WORKSHOP_EXPLICIT,
        scope_id=scope_id,
        scope_version=scope_version,
        scope_granularity=scope_granularity,
        representative_root_id=representative_root_id,
        member_root_ids=member_root_ids,
        scope_source_credential=token,
        explicit_stock_ids=explicit_stock_ids,
    )
    req = MarketRecognitionRunRequest(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose=PURPOSE,
        target_scope_ref=tsr,
        calendar_exchange=calendar_exchange,
        m04_official_scope_pinned_ref=m04_official_scope_pinned_ref,
        requested_return_unit=ReturnUnit.RATIO,
        requested_return_interval=ReturnInterval.K1_ADJACENT_TRADING_DAY,
        persist_to_m12=False,
    )
    return req, claims


@unittest.skipUnless(
    RUN_REAL, "set M07_REAL_DB=1 for SELECT-only real DB acceptance"
)
class M07RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.m01_pg = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE, "M04_EVIDENCE_ORG"},
        )
        cls.m01_bridge = M01PostgresM07Bridge(cls.m01_pg)
        cls.catalog, cls.taxonomy, cls.view = load_directory_snapshots(cls.m01_pg, "M04_EVIDENCE_ORG")
        cls.m12_unavail = M12ReadUnavailableM07Port()
        cls.ws_verifier = HmacWorkshopCredentialVerifier(
            issuer_secrets={WS_ISSUER_ID: WS_ISSUER_SECRET}
        )
        cls.actual: dict[str, object] = {}

    @classmethod
    def tearDownClass(cls) -> None:
        print(
            "M07_REAL_ACTUAL="
            + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True, default=str)
        )

    def test_t_m07_01_workshop_explicit_real_db_a_class_and_bc_f10_isolation(self) -> None:
        req, _ = _issue_signed_ws_request(
            trade_date=DAY_ANCHOR,
            cutoff_at=CUTOFF_SH,
            run_id="m07-real-t01",
            scope_id="ws-real-sse-basket",
            scope_version="ws-real-20261203-v1",
            scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
            explicit_stock_ids=SSE_BASKET,
        )
        out = run_m07_market_recognition(
            req,
            m01_port=self.m01_bridge,
            m12_read_port=self.m12_unavail,
            workshop_verifier=self.ws_verifier,
            verified_caller_principal_id=WS_PRINCIPAL_ID,
        )
        self.assertIsNotNone(out.result)
        assert out.result is not None and out.result.evidence_bundle is not None
        res = out.result
        ev = res.evidence_bundle

        # OPEN-M07-01 unfrozen -> S1 x E5 x C1 -> NOT_EVALUABLE / UNKNOWN / WITHHELD
        self.assertEqual(READ_SEMANTICS_PHASE1A, res.read_semantics)
        self.assertIs(res.credibility_diagnostics.strict_pit_claimed, False)
        self.assertEqual(ScopeCoverageState.FULL_COVERED, res.scope_coverage_state)
        self.assertIs(res.has_internal_scope_conflict, False)
        self.assertEqual(EffectiveMarketState.UNKNOWN, res.effective_market_state)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, res.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, res.digest_publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)

        # Direct M01 cross-check for K3 breadth and K4 Tushare large net
        direct_eq = self.m01_pg.read_equity_daily(
            start_date=DAY_ANCHOR,
            end_date=DAY_ANCHOR,
            scope=Scope.ids(*SSE_BASKET),
            purpose=PURPOSE,
        )
        direct_bf = compute_breadth(
            tuple((r.stock_id, r.pct_chg) for r in direct_eq.rows),
            legal_scope_members=SSE_BASKET,
            scope_complete=True,
        )
        self.assertEqual(ArtifactStatus.COMPLETE, ev.k3_breadth.status)
        self.assertEqual(direct_bf.advance_count, ev.k3_breadth.adv_count)
        self.assertEqual(direct_bf.decline_count, ev.k3_breadth.dec_count)
        self.assertEqual(direct_bf.flat_count, ev.k3_breadth.flat_count)
        assert direct_bf.advance_ratio is not None
        self.assertEqual(
            quantize_and_format_decimal(direct_bf.advance_ratio),
            ev.k3_breadth.adv_ratio,
        )

        direct_mf = self.m01_pg.read_moneyflow(
            start_date=DAY_ANCHOR,
            end_date=DAY_ANCHOR,
            scope=Scope.ids(*SSE_BASKET),
            purpose=PURPOSE,
        )
        direct_nets = [
            tushare_large_net(
                r.buy_elg_yuan, r.buy_lg_yuan, r.sell_elg_yuan, r.sell_lg_yuan
            ).value
            for r in direct_mf.rows
        ]
        assert all(v is not None for v in direct_nets)
        direct_net_sum = sum(v for v in direct_nets if v is not None)
        self.assertEqual(ArtifactStatus.COMPLETE, ev.k4_capital_participation.status)
        self.assertEqual(
            quantize_and_format_decimal(direct_net_sum),
            ev.k4_capital_participation.tushare_large_net_sum_yuan,
        )
        self.assertEqual(
            FieldStatus.SOURCE_RETIRED, ev.k4_capital_participation.f10_status
        )
        self.assertIsNone(ev.k4_capital_participation.f10_net_yuan)

        # K1 and M01 B-class range flow/rank strictly BLOCKED
        self.assertEqual(ArtifactStatus.BLOCKED, ev.k1_limit_up_echelon.status)
        self.assertIsNone(ev.k1_limit_up_echelon.limit_up_count)
        self.assertEqual(
            FieldStatus.BLOCKED, ev.k5_trading_activity.flow_traded_amount_status
        )
        self.assertIsNone(ev.k5_trading_activity.flow_traded_amount_yuan)
        self.assertEqual(
            FieldStatus.BLOCKED, ev.k5_trading_activity.cross_section_rank_status
        )
        self.assertIsNone(ev.k5_trading_activity.cross_section_rank_value)
        # Dual turnover separated & non-None on 2026-12-03
        self.assertIsNotNone(ev.k5_trading_activity.turnover_rate_pct_mean)
        self.assertIsNotNone(ev.k5_trading_activity.turnover_rate_f_pct_mean)
        self.assertNotEqual(
            ev.k5_trading_activity.turnover_rate_pct_mean,
            ev.k5_trading_activity.turnover_rate_f_pct_mean,
        )
        self.assertEqual(res.content_digest, compute_content_digest(res))

        self.actual["t_m07_01"] = {
            "artifact_status": res.artifact_status.value,
            "content_digest": res.content_digest,
            "effective_market_state": res.effective_market_state.value,
            "k1_status": ev.k1_limit_up_echelon.status.value,
            "k3_adv_ratio": ev.k3_breadth.adv_ratio,
            "k4_tushare_net_sum": ev.k4_capital_participation.tushare_large_net_sum_yuan,
            "k5_turnover_mean": ev.k5_trading_activity.turnover_rate_pct_mean,
            "k5_turnover_f_mean": ev.k5_trading_activity.turnover_rate_f_pct_mean,
            "scope_coverage_state": res.scope_coverage_state.value,
            "study_version": res.study_version,
        }

    def test_t_m07_02_real_stage2_supply_without_fake_m12_projection(self) -> None:
        """SELECT-only 真供应锚：韭研发现+M04 双快照+DF-07+同花顺。

        已删的自报 SAVED 投影不恢复；真 M12 pinned/保存证明只在临时
        schema 探针与阶段2真跑，本测试不手构 pinned ref 或 SAVED view。
        """
        found = self.m01_pg.discover_jiuyan_committed_batch(
            trade_date=DAY_ANCHOR, purpose="M04_EVIDENCE_ORG")
        self.assertEqual("OK", found.quality, found.diagnostics)
        self.assertEqual(1, len(found.rows))
        header = found.rows[0]
        output = run_m04_evidence(
            M04EvidenceRunRequest(
                trade_date=DAY_ANCHOR, cutoff_at=CUTOFF_SH,
                run_id="m07-real-t02-m04", purpose="M04_EVIDENCE_ORG",
                jiuyan_batch_id=header.batch_id, directory_view=self.view,
                strict_pit=False, contract_version=M04_CONTRACT_FROZEN),
            m01=M01PostgresM04Bridge(self.m01_pg),
            catalog_snapshot=self.catalog, taxonomy_snapshot=self.taxonomy)
        funding = output.official_root_funding_scope
        assert funding is not None
        self.assertEqual("OFFICIAL_ROOT_FUNDING_SCOPE", funding.artifact_kind)
        self.assertEqual(M04_CONTRACT_FROZEN, funding.contract_version)
        self.assertEqual(self.view, funding.directory_view)
        self.assertGreater(len(funding.verified_root_scopes), 0)
        self.assertTrue(all(r.pinned_version_ref is None
                            for r in output.handover_results))
        df07 = self.m01_pg.read_df07_limit_facts(trade_date=DAY_ANCHOR, purpose=PURPOSE)
        self.assertEqual("COMPLETE", df07.status, df07.diagnostics)
        by_code6 = {r.code6: r.stock_id for r in df07.rows}
        self.assertEqual(len(df07.rows), len(by_code6))  # code6 唯一
        members = {sid for root in funding.verified_root_scopes
                   for sid in root.deduplicated_stock_ids}
        self.assertTrue(members)
        self.assertTrue(all(len(sid) == 6 for sid in members))
        self.assertEqual(set(), members - set(by_code6))
        targets = tuple(sorted(r.code6 for r in df07.rows
                               if r.status in ("LIMIT_UP", "UNKNOWN")
                               and r.is_st is not True))
        ths = self.m01_pg.read_ths_hot_reasons(
            trade_date=DAY_ANCHOR, stock_codes=targets, purpose=PURPOSE)
        self.assertEqual("COMPLETE", ths.status, ths.diagnostics)
        self.actual["t_m07_02"] = {
            "m04_status": funding.artifact_status.value,
            "verified_roots": len(funding.verified_root_scopes),
            "members": len(members),
            "m04_digest": funding.content_digest,
            "m04_diagnostic_codes": sorted({d.code for d in funding.diagnostics}),
            "jiuyan_batch_id": header.batch_id,
            "jiuyan_source_sha256": header.source_sha256,
            "df07_rows": len(df07.rows), "df07_hash": df07.content_hash,
            "ths_rows": len(ths.rows), "ths_hash": ths.content_hash,
            "m12_pinned_proof": "NOT_RUN_SELECT_ONLY",
        }

    def test_t_m07_03_non_sse_calendar_blocked_and_closed_market_day_real_db(
        self,
    ) -> None:
        # 1. SZSE on 2026-12-03 -> BLOCKED (M07_CALENDAR_PERMISSION_BLOCKED)
        req_szse, _ = _issue_signed_ws_request(
            trade_date=DAY_ANCHOR,
            cutoff_at=CUTOFF_SH,
            run_id="m07-real-t03-szse",
            scope_id="ws-real-sse-basket",
            scope_version="ws-real-20261203-v1",
            scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
            explicit_stock_ids=SSE_BASKET,
            calendar_exchange="SZSE",
        )
        out_szse = run_m07_market_recognition(
            req_szse,
            m01_port=self.m01_bridge,
            m12_read_port=self.m12_unavail,
            workshop_verifier=self.ws_verifier,
            verified_caller_principal_id=WS_PRINCIPAL_ID,
        )
        assert out_szse.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_szse.result.artifact_status)
        self.assertEqual(
            EffectiveMarketState.UNKNOWN, out_szse.result.effective_market_state
        )
        self.assertIsNone(out_szse.result.scope_coverage_state)
        self.assertIsNone(out_szse.result.has_internal_scope_conflict)
        self.assertIn(
            "M07_CALENDAR_PERMISSION_BLOCKED",
            {d.code for d in out_szse.result.diagnostics},
        )

        # 2. Closed Sunday 2026-12-06 (SSE) -> NOT_EVALUABLE (M07_MARKET_CLOSED)
        req_closed, _ = _issue_signed_ws_request(
            trade_date=DAY_CLOSED,
            cutoff_at=CUTOFF_CLOSED_SH,
            run_id="m07-real-t03-closed",
            scope_id="ws-real-sse-basket",
            scope_version="ws-real-20261206-v1",
            scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
            explicit_stock_ids=SSE_BASKET,
            calendar_exchange="SSE",
        )
        out_closed = run_m07_market_recognition(
            req_closed,
            m01_port=self.m01_bridge,
            m12_read_port=self.m12_unavail,
            workshop_verifier=self.ws_verifier,
            verified_caller_principal_id=WS_PRINCIPAL_ID,
        )
        assert out_closed.result is not None
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE, out_closed.result.artifact_status
        )
        self.assertEqual(
            EffectiveMarketState.UNKNOWN, out_closed.result.effective_market_state
        )
        self.assertIsNone(out_closed.result.scope_coverage_state)
        self.assertIn(
            "M07_MARKET_CLOSED", {d.code for d in out_closed.result.diagnostics}
        )

        self.actual["t_m07_03"] = {
            "closed_status": out_closed.result.artifact_status.value,
            "szse_status": out_szse.result.artifact_status.value,
        }

    def test_t_m07_04_deterministic_rerun_across_run_id_and_timezone_real_db(
        self,
    ) -> None:
        req_sh, _ = _issue_signed_ws_request(
            trade_date=DAY_ANCHOR,
            cutoff_at=CUTOFF_SH,
            run_id="m07-real-t04-shanghai",
            scope_id="ws-real-sse-basket",
            scope_version="ws-real-20261203-v1",
            scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
            explicit_stock_ids=SSE_BASKET,
        )
        req_utc, _ = _issue_signed_ws_request(
            trade_date=DAY_ANCHOR,
            cutoff_at=CUTOFF_UTC,
            run_id="m07-real-t04-utc",
            scope_id="ws-real-sse-basket",
            scope_version="ws-real-20261203-v1",
            scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
            explicit_stock_ids=SSE_BASKET,
        )
        out_sh = run_m07_market_recognition(
            req_sh,
            m01_port=self.m01_bridge,
            m12_read_port=self.m12_unavail,
            workshop_verifier=self.ws_verifier,
            verified_caller_principal_id=WS_PRINCIPAL_ID,
        )
        out_utc = run_m07_market_recognition(
            req_utc,
            m01_port=self.m01_bridge,
            m12_read_port=self.m12_unavail,
            workshop_verifier=self.ws_verifier,
            verified_caller_principal_id=WS_PRINCIPAL_ID,
        )
        assert out_sh.result is not None and out_utc.result is not None
        self.assertEqual(out_sh.result.study_version, out_utc.result.study_version)
        self.assertEqual(out_sh.result.content_digest, out_utc.result.content_digest)
        self.assertEqual(
            out_sh.result.content_digest, compute_content_digest(out_sh.result)
        )
        self.assertEqual(
            out_utc.result.content_digest, compute_content_digest(out_utc.result)
        )

        self.actual["t_m07_04"] = {
            "content_digest": out_sh.result.content_digest,
            "study_version": out_sh.result.study_version,
        }


if __name__ == "__main__":
    unittest.main()
