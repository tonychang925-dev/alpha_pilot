"""Pure-function unit acceptance tests for M07 Contract v0.1 (U-M07-01 .. U-M07-16).

Strictly zero mocks, zero stubs, zero fake port doubles:
all tests pass pure immutable typed dataclasses into deterministic M07 pure functions,
and verify HMAC-SHA256 workshop credentials with the real HmacWorkshopCredentialVerifier.
"""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import date, datetime, timedelta, timezone, tzinfo
import hashlib
import itertools
import json
from decimal import Decimal
import unittest

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from tests.unit.snapshot_fixtures import snapshot_view
from core.contracts.m05 import (
    AggregationEvidence,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    RawHotspotRef,
)
from core.contracts.m07 import (
    ARTIFACT_KIND_M07,
    BELIEF_PROXY_USAGE_MODE,
    CONTRACT_VERSION_DRAFT,
    CONTRACT_VERSION_FROZEN,
    DIGEST_SCHEMA_VERSION,
    LOCAL_REP_ISOLATION_LABEL,
    M07_OPEN_ITEMS,
    M07_PARAMETER_VERSION_B2,
    M07_PARAMETER_VERSION_UNFROZEN,
    M07_PRODUCER_MODULE,
    M07_RULE_VERSION,
    READ_SEMANTICS_PHASE1A,
    THETA_COV_LO_HI_SENTINEL,
    THETA_COV_STRUCTURAL_BASELINE,
    VERIFIABLE_SCOPE_CONFLICT_EVIDENCE_CODES,
    WORKSHOP_REQUIRED_PERMISSION,
    ArtifactStatus,
    B2Grade,
    AssetCategory,
    BeliefProxyReferenceView,
    CalendarRow,
    CallerKind,
    CoreEvidenceConsistency,
    CoreEvidenceReadiness,
    CredibilityDiagnostics,
    EffectiveMarketState,
    EquityBasicRow,
    EquityDailyRow,
    ExecutionContext,
    ExecutionMode,
    FieldStatus,
    K4CapitalParticipationEvidence,
    LiveExistingScopeSnapshotView,
    LiveScopeReadStatus,
    LocalRepresentativeDiagnostics,
    M01LimitUpEchelonFactView,
    M01RangeFlowFactView,
    M07HandoverReceipt,
    M07PureInputBundle,
    MarketRecognitionRunRequest,
    MoneyFlowRow,
    PinnedM03ResultView,
    PinnedM04OfficialScopeView,
    PinnedM05CandidateSetView,
    ProducerAuthorityKind,
    ProducerAuthorityRef,
    PublishEligibility,
    ReturnInterval,
    ReturnUnit,
    RootResolutionEntry,
    RootResolutionStatus,
    SaveStatus,
    ScopeCoverageState,
    ScopeGranularity,
    ScopeSourceKind,
    SemanticEvaluationSlot,
    SnapshotDomain,
    TargetScopeRef,
    VerifiedCallerPrincipal,
    VerifiedWorkshopCredentialClaims,
    WorkshopCredentialVerificationResult,
    WorkshopCredentialVerifyStatus,
    WritePortKind,
)
from engines.theme_engine.m07_market_recognition import (
    HmacWorkshopCredentialVerifier,
    M07DigestVerifier,
    M07_DIGEST_VERIFIER_ROUTE_KEY,
    adjudicate_stage_b_cell,
    apply_handover_receipt,
    build_m12_artifact_save_request,
    canonical_digest_preimage,
    compute_content_digest,
    compute_workshop_scope_content_digest,
    derive_m07_natural_version_key,
    evaluate_market_recognition_from_inputs,
    map_core_dimension_partial_to_readiness,
    max_artifact_status,
    project_to_m08_market_result_view,
    validate_m12_context_for_m07,
)
from source_adapters.market.m01_postgres import (
    Df07LimitFactRow,
    Df07LimitFactsSnapshot,
    JiuyanBatchRow,
    JiuyanGroup,
    JiuyanMember,
    ThsHotReasonSnapshot,
)

TZ_SHANGHAI = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
CUTOFF_SH = datetime(2026, 12, 3, 16, 15, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_UTC = datetime(2026, 12, 3, 8, 15, 0, tzinfo=timezone.utc)
PURPOSE = "M07_MARKET_RECOGNITION"
M05_PINNED_REF = "m12:CORE_AUTHORITATIVE:M05:FIXED_CANDIDATE_SET:m05-20261203-v1-contract"
M04_PINNED_REF = "m12:CORE_AUTHORITATIVE:M04:OFFICIAL_ROOT_FUNDING_SCOPE:m04-20261203-contract"

GV1_WS_DIGEST = "78798fd4de835f883087a8ad7799babaf2386a276f707feed21dc6b5938e3ce3"
GV1_STUDY_VERSION = "m07-20261203-1ef798b44fa5a263"
# V1 历史金向量：只登记旧形状，绝不冒充 M07-DIGEST-v2 当前形状。
GV1_V1_BYTES = 5992
GV1_V1_SHA256 = "4663b3f0de7ff347107eeb2b5812d0fd065b54622fdc0bd41849844acf7c0121"
GV2_V1_STUDY_VERSION = "m07-20261203-de5bb5d0519a003a"
GV2_V1_BYTES = 5544
GV2_V1_SHA256 = "9b5eb4bc85c146f7fa476f7c998df076f62c1dd37f5aa4bc3503b01fa7eac293"
# 当前 v2：先在测试里核 29 键/B2/theta/schema 形状，再 pin 字节与摘要。
GV1_BYTES = 6051
GV1_SHA256 = "3d688a3b6b4bf10a8fe230314b0589a63c55e441a80d7c6ed40da6380922a8ce"
# H-01 前 GV2（B2 有产出但 DF-07/THS 内容身份未进自然键）：只登记旧形状。
GV2_PRE_H01_STUDY_VERSION = "m07-20261203-8e8c23cafc8adc26"
GV2_PRE_H01_BYTES = 8055
GV2_PRE_H01_SHA256 = "da7fdf03409048ef793231ad0d87ede7174284a913a17e51c4b8c3b6a8ec179a"
# H-01 后 GV2：upstream 增 m01:df07/m01:ths 两条内容绑定（前像 +173 字节=
# 两 ref 84+83+引号逗号 6），study_version 随自然键种子变；GV1 无 B2 逐字节不变。
GV2_STUDY_VERSION = "m07-20261203-207787a9fd833bd1"
GV2_BYTES = 8228
GV2_SHA256 = "03678ce79ce614878a8956ab174b146bb65f41ba883e56b6e9abb179e69e57fc"


class _NullOffsetTz(tzinfo):
    def utcoffset(self, dt):
        return None

    def dst(self, dt):
        return None

    def tzname(self, dt):
        return "NULL_OFFSET"


def _cal_open(exchange: str = "SSE", d: date = DAY) -> ReadResult[CalendarRow]:
    return ReadResult(
        rows=(
            CalendarRow(
                exchange=exchange,
                trade_date=d,
                is_open=True,
                prev_trade_date=date(2026, 12, 2),
                next_trade_date=None,
                loaded_at=CUTOFF_SH,
            ),
        ),
        quality="OK",
        source="trade_calendar",
        scope=Scope.ids(exchange),
        requested_keys=(exchange,),
        returned_keys=(exchange,),
    )


def _eq_row(
    stock_id: str,
    pct_chg: str,
    amount_yuan: str,
    *,
    close: str = "10.00",
    volume_shou: str = "100000",
    d: date = DAY,
) -> EquityDailyRow:
    return EquityDailyRow(
        stock_id=stock_id,
        trade_date=d,
        name=None,
        open=Decimal(close),
        high=Decimal(close),
        low=Decimal(close),
        close=Decimal(close),
        pre_close=Decimal(close),
        pct_chg=Decimal(pct_chg),
        volume_shou=Decimal(volume_shou),
        amount_yuan=Decimal(amount_yuan),
        source="stock_daily",
        created_at=None,
        updated_at=None,
    )


def _eb_row(
    stock_id: str,
    tr: str,
    tr_f: str,
    vr: str | None,
    *,
    d: date = DAY,
) -> EquityBasicRow:
    return EquityBasicRow(
        stock_id=stock_id,
        trade_date=d,
        turnover_rate_pct=Decimal(tr),
        turnover_rate_f_pct=Decimal(tr_f),
        volume_ratio=Decimal(vr) if vr is not None else None,
        float_share_raw=None,
        source="stock_daily_basic",
        created_at=None,
        updated_at=None,
    )


def _mf_row(
    stock_id: str,
    buy_elg: str,
    buy_lg: str,
    sell_elg: str,
    sell_lg: str,
    *,
    d: date = DAY,
) -> MoneyFlowRow:
    return MoneyFlowRow(
        stock_id=stock_id,
        trade_date=d,
        buy_elg_yuan=Decimal(buy_elg),
        buy_lg_yuan=Decimal(buy_lg),
        sell_elg_yuan=Decimal(sell_elg),
        sell_lg_yuan=Decimal(sell_lg),
        available_at=None,
        collected_at=None,
        created_at=None,
        source="stock_moneyflow_tushare",
        source_endpoint="moneyflow",
        source_version="v1",
        semantic_type="TUSHARE_LARGE_ORDER",
        source_quality="OK",
        not_owner_identity=False,
    )


def _make_m07_principal(
    *,
    principal_id: str = M07_PRODUCER_MODULE,
    caller_kind: CallerKind = CallerKind.CORE_PRODUCER,
    execution_mode: ExecutionMode = ExecutionMode.PRODUCTION_LOCAL,
    allowed_write_ports: frozenset[WritePortKind] = frozenset({WritePortKind.RW}),
) -> VerifiedCallerPrincipal:
    return VerifiedCallerPrincipal(
        principal_id=principal_id,
        caller_kind=caller_kind,
        execution_mode_bound=execution_mode,
        allowed_write_ports=allowed_write_ports,
        allowed_producer_modules=frozenset({M07_PRODUCER_MODULE}),
        allowed_artifact_kinds_by_module={
            M07_PRODUCER_MODULE: frozenset({ARTIFACT_KIND_M07})
        },
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_formal_history_domains=frozenset({SnapshotDomain.LIVE_SCOPE}),
    )


def _make_m12_context(
    request: MarketRecognitionRunRequest,
    *,
    principal: VerifiedCallerPrincipal | None = None,
    correlation_id: str = "corr-m07-test-001",
) -> ExecutionContext:
    p = principal if principal is not None else _make_m07_principal()
    return ExecutionContext(
        run_id=request.run_id,
        correlation_id=correlation_id,
        verified_caller_principal=p,
        caller_id=p.principal_id,
        caller_kind=p.caller_kind,
        execution_mode=p.execution_mode_bound,
        trade_date=request.trade_date,
        cutoff_at=request.cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A,
        purpose=request.purpose,
    )


def _make_valid_ws_claims(
    req: MarketRecognitionRunRequest,
    *,
    principal_id: str = "ws-analyst-01",
    issued_at: datetime | None = None,
    not_before: datetime | None = None,
    expires_at: datetime | None = None,
    revoked: bool = False,
    permissions: frozenset[str] = frozenset({WORKSHOP_REQUIRED_PERMISSION}),
    scope_digest_override: str | None = None,
) -> VerifiedWorkshopCredentialClaims:
    tsr = req.target_scope_ref
    digest = (
        scope_digest_override
        if scope_digest_override is not None
        else compute_workshop_scope_content_digest(
            trade_date=req.trade_date, target_scope_ref=tsr
        )
    )
    return VerifiedWorkshopCredentialClaims(
        credential_id="ws-cred-20261203-01",
        issuer_id="owner-workshop-authority",
        authorized_principal_id=principal_id,
        bound_scope_id=tsr.scope_id,
        bound_scope_version=tsr.scope_version,
        bound_trade_date=req.trade_date,
        bound_scope_granularity=tsr.scope_granularity,
        bound_scope_content_digest=digest,
        issued_at=issued_at or datetime(2026, 12, 3, 15, 0, 0, tzinfo=TZ_SHANGHAI),
        not_before=not_before or datetime(2026, 12, 3, 15, 30, 0, tzinfo=TZ_SHANGHAI),
        expires_at=expires_at or datetime(2026, 12, 3, 18, 0, 0, tzinfo=TZ_SHANGHAI),
        revoked=revoked,
        allowed_permissions=permissions,
    )


def _gv1_request_and_bundle(
    *,
    run_id: str = "m07-gv1-run-01",
    cutoff_at: datetime = CUTOFF_SH,
    return_unit: ReturnUnit = ReturnUnit.RATIO,
    multi_day_window: int | None = None,
    persist_to_m12: bool = False,
) -> tuple[MarketRecognitionRunRequest, M07PureInputBundle]:
    stocks = ("600000.SH", "600519.SH", "601318.SH")
    tsr = TargetScopeRef(
        scope_source_kind=ScopeSourceKind.WORKSHOP_EXPLICIT,
        scope_id="ws-basket-sse-demo",
        scope_version="ws-20261203-v1",
        scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
        representative_root_id=None,
        member_root_ids=(),
        scope_source_credential="signed-ws-token-gv1",
        explicit_stock_ids=stocks,
    )
    req = MarketRecognitionRunRequest(
        trade_date=DAY,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose=PURPOSE,
        target_scope_ref=tsr,
        calendar_exchange="SSE",
        m03_benchmark_pinned_ref="m12:m03:20261203:idx_1_000001:v1",
        requested_return_unit=return_unit,
        requested_return_interval=ReturnInterval.K1_ADJACENT_TRADING_DAY,
        requested_multi_day_window=multi_day_window,
        persist_to_m12=persist_to_m12,
    )
    claims = _make_valid_ws_claims(req)
    bundle = M07PureInputBundle(
        verified_caller_principal_id="ws-analyst-01",
        workshop_credential_result=WorkshopCredentialVerificationResult(
            status=WorkshopCredentialVerifyStatus.VALID,
            claims=claims,
        ),
        calendar_result=_cal_open("SSE", DAY),
        equity_daily_result=ReadResult(
            rows=(
                _eq_row("600000.SH", "2.50", "500000000"),
                _eq_row("600519.SH", "1.00", "1000000000"),
                _eq_row("601318.SH", "-0.50", "500000000"),
            ),
            quality="OK",
            source="stock_daily",
            scope=Scope.ids(*stocks),
            requested_keys=stocks,
            returned_keys=stocks,
        ),
        equity_basic_result=ReadResult(
            rows=(
                _eb_row("600000.SH", "0.80", "1.60", "1.20"),
                _eb_row("600519.SH", "0.40", "0.90", None),
                _eb_row("601318.SH", "0.60", "1.10", "0.90"),
            ),
            quality="PARTIAL",
            source="stock_daily_basic",
            scope=Scope.ids(*stocks),
            requested_keys=stocks,
            returned_keys=stocks,
        ),
        moneyflow_result=ReadResult(
            rows=(
                _mf_row("600000.SH", "80000000", "40000000", "50000000", "30000000"),
                _mf_row("600519.SH", "120000000", "80000000", "90000000", "50000000"),
                _mf_row("601318.SH", "30000000", "20000000", "40000000", "30000000"),
            ),
            quality="OK",
            source="stock_moneyflow_tushare",
            scope=Scope.ids(*stocks),
            requested_keys=stocks,
            returned_keys=stocks,
        ),
        limit_up_fact_view=M01LimitUpEchelonFactView(status=ArtifactStatus.BLOCKED),
        range_flow_fact_view=M01RangeFlowFactView(
            traded_amount_status=FieldStatus.BLOCKED,
            rank_status=FieldStatus.BLOCKED,
        ),
        m03_benchmark_view=PinnedM03ResultView(
            read_status=ArtifactStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m03:20261203:idx_1_000001:v1",
            analysis_date=DAY,
            cutoff_at=CUTOFF_SH,
            read_semantics=READ_SEMANTICS_PHASE1A,
            object_id="1:000001",
            object_type="MARKET_INDEX",
            exchange="SSE",
            composite_status=ArtifactStatus.PARTIAL,
            index_period_return_status=FieldStatus.VALID,
            index_period_return_value=Decimal("0.0025"),
        ),
    )
    return req, bundle


def _make_m05_candidate_set_view(
    *,
    pinned_ref: str = M05_PINNED_REF,
    version: str = "m05-20261203-v1",
    trade_date: date = DAY,
    cutoff_at: datetime = CUTOFF_SH,
    publish_eligibility: PublishEligibility = PublishEligibility.PUBLISHABLE_WITH_LIMITS,
    save_status: SaveStatus | None = SaveStatus.SAVED,
    read_status: ArtifactStatus = ArtifactStatus.COMPLETE,
    candidates: tuple[CandidateCluster, ...] | None = None,
) -> PinnedM05CandidateSetView:
    cands = (
        candidates
        if candidates is not None
        else (
            CandidateCluster(
                representative_root_id="1",
                member_root_ids=("1", "2"),
                aggregation_evidence=AggregationEvidence(
                    raw_hotspot_refs=(
                        RawHotspotRef(
                            raw_subject_key="1",
                            source="official_hotspot_rank",
                            batch_id="b1",
                            verified_l1_root_id="1",
                            root_mapping_path=("1",),
                            mapping_paths=(("1",),),
                        ),
                    )
                ),
                identity_classification=IdentityClassification.FIRST_TIME,
                resolved_mainline_id=None,
                downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
            ),
        )
    )
    cs = FixedCandidateSet(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id="m05-run-01",
        rule_version="M05-v0.1",
        candidate_set_version=version,
        parent_candidate_set_version=None,
        hotspot_batch_id="b1",
        directory_view=snapshot_view(),
        read_semantics=READ_SEMANTICS_PHASE1A,
        artifact_status=ArtifactStatus.PARTIAL,
        digest_publish_eligibility=(
            publish_eligibility
            if publish_eligibility is not PublishEligibility.NOT_PUBLISHED
            else PublishEligibility.PUBLISHABLE_WITH_LIMITS
        ),
        publish_eligibility=publish_eligibility,
        candidates=cands,
        unmapped_hotspots=(),
        content_digest="a" * 64,
    )
    return PinnedM05CandidateSetView(
        read_status=read_status,
        save_status=save_status,
        pinned_version_ref=pinned_ref,
        candidate_set=cs,
    )


def _fixture_hash(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def _m04_view(label, root_map, *, artifact_status=ArtifactStatus.PARTIAL, cutoff_at=CUTOFF_SH):
    """阶段2形状的真实 DTO：pinned ref/digest/双快照/根名齐备，摘要随案例内容变。"""
    return PinnedM04OfficialScopeView(
        read_status=ArtifactStatus.COMPLETE,
        save_status=SaveStatus.SAVED,
        pinned_version_ref=M04_PINNED_REF,
        trade_date=DAY,
        cutoff_at=cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A,
        artifact_kind="OFFICIAL_ROOT_FUNDING_SCOPE",
        artifact_status=artifact_status,
        verified_root_stock_map=tuple(root_map),
        content_digest=_fixture_hash([label, root_map]),
        directory_view=snapshot_view(),
        root_name_map=tuple((root_id, f"根{root_id}") for root_id, _ in root_map),
    )


def _b2_supply(label, statuses, jiuyan=(("根1", "600000.SH"),)):
    """真实 DTO 的 DF-07/韭研/同花顺供应；哈希由案例内容派生，防 B2 缓存撞键。

    这是旧合同套件的确定性夹具迁移，不冒充真库或真 M12 正向证明。
    """
    rows = tuple(
        Df07LimitFactRow(
            stock_id=sid, code6=sid[:6], trade_date=DAY, status=statuses[sid],
            is_st=False, board="MAIN", has_bar=True, close=Decimal("10"),
            pre_close=Decimal("10"), list_date=date(2020, 1, 1),
            new_listing=False, reason_codes=(),
        )
        for sid in sorted(statuses)
    )
    batch_id = f"m07-contract-{label}"
    source_sha = _fixture_hash(["jiuyan", label, jiuyan])
    field_names = tuple(dict.fromkeys(name for name, _ in jiuyan))
    groups = tuple(
        JiuyanGroup(i, None, name, sum(1 for n, _ in jiuyan if n == name), None, {})
        for i, name in enumerate(field_names)
    )
    members = tuple(
        JiuyanMember(field_names.index(name), i, sid[:6], sid[:6], sid[-2:], "夹具股", "夹具归因", {})
        for i, (name, sid) in enumerate(jiuyan)
    )
    batch = JiuyanBatchRow(
        batch_id, DAY, f"{label}.json", source_sha, CUTOFF_SH,
        len(groups), len(members), "committed", groups, members,
    )
    request_kwargs = {
        "contract_version": CONTRACT_VERSION_FROZEN,
        "parameter_version": M07_PARAMETER_VERSION_B2,
        "jiuyan_batch_id": batch_id,
        "jiuyan_source_sha256": source_sha,
    }
    bundle_kwargs = {
        "df07_snapshot": Df07LimitFactsSnapshot(
            "COMPLETE", DAY, rows, _fixture_hash(["df07", label, statuses]),
            "SSE_ONLY_UNPROVEN_FOR_SZSE_BSE", (),
        ),
        "ths_snapshot": ThsHotReasonSnapshot(
            "COMPLETE", DAY, (), _fixture_hash(["ths", label]), ()
        ),
        "jiuyan_batch_result": ReadResult(
            rows=(batch,), quality="OK", source="jiuyan_batch", scope=Scope.ids(batch_id)
        ),
    }
    return request_kwargs, bundle_kwargs


def _gv2_request_and_bundle(
    *,
    run_id: str = "m07-gv2-run-01",
    cutoff_at: datetime = CUTOFF_SH,
) -> tuple[MarketRecognitionRunRequest, M07PureInputBundle]:
    tsr = TargetScopeRef(
        scope_source_kind=ScopeSourceKind.M05_CANDIDATE,
        scope_id="m05-cand:1",
        scope_version="m05-20261203-v1",
        scope_granularity=ScopeGranularity.AGGREGATE_CONCEPT,
        representative_root_id="1",
        member_root_ids=("1", "2"),
        m05_pinned_version_ref=M05_PINNED_REF,
    )
    b2_request, b2_bundle = _b2_supply(
        "gv2", {"600000.SH": "LIMIT_UP", "600519.SH": "NORMAL"}
    )
    req = MarketRecognitionRunRequest(
        trade_date=DAY,
        cutoff_at=cutoff_at,
        run_id=run_id,
        purpose=PURPOSE,
        target_scope_ref=tsr,
        calendar_exchange="SSE",
        m04_official_scope_pinned_ref=M04_PINNED_REF,
        persist_to_m12=False,
        **b2_request,
    )
    rep_stocks = ("600000.SH", "600519.SH")
    bundle = M07PureInputBundle(
        m05_candidate_set_view=_make_m05_candidate_set_view(),
        m04_official_scope_view=_m04_view("gv2", (("1", rep_stocks),)),
        calendar_result=_cal_open("SSE", DAY),
        local_rep_equity_daily_result=ReadResult(
            rows=(
                _eq_row("600000.SH", "2.50", "500000000"),
                _eq_row("600519.SH", "1.00", "1000000000"),
            ),
            quality="OK",
            source="stock_daily",
            scope=Scope.ids(*rep_stocks),
        ),
        local_rep_moneyflow_result=ReadResult(
            rows=(
                _mf_row("600000.SH", "50000000", "20000000", "30000000", "20000000"),
                _mf_row("600519.SH", "45000000", "10000000", "25000000", "15000000"),
            ),
            quality="OK",
            source="stock_moneyflow_tushare",
            scope=Scope.ids(*rep_stocks),
        ),
        **b2_bundle,
    )
    return req, bundle


class M07ContractPureFunctionTests(unittest.TestCase):
    def test_open_items_and_dto_invariants_preserved(self) -> None:
        ids = [item_id for item_id, _ in M07_OPEN_ITEMS]
        self.assertEqual(
            [f"OPEN-M07-0{i}" for i in range(1, 10)],
            ids,
        )
        self.assertEqual(Decimal("1"), THETA_COV_STRUCTURAL_BASELINE)
        with self.assertRaises(ValueError):
            K4CapitalParticipationEvidence(
                status=ArtifactStatus.COMPLETE,
                tushare_large_net_sum_yuan="1",
                tushare_inflow_stock_ratio="1",
                tushare_net_to_amount_ratio="0.1",
                known_capital_count=1,
                capital_missing_count=0,
                capital_coverage_ratio="1",
                f10_status=FieldStatus.VALID,
                f10_net_yuan=None,
            )
        with self.assertRaises(ValueError):
            BeliefProxyReferenceView(
                upward_breadth_ref="k3",
                trading_activity_ref="k5",
                capital_participation_ref="k4",
                core_stock_performance_ref="k6",
                persistence_ref="k7",
                usage_mode="FORMAL_SCORE",
            )
        with self.assertRaises(ValueError):
            LocalRepresentativeDiagnostics(
                representative_root_id="1",
                unresolved_non_rep_root_ids=("2",),
                local_dedup_stock_count=1,
                local_adv_ratio="1",
                local_tushare_large_net_sum_yuan="1",
                diagnostic_refs=("ref",),
                not_used_as_concept_grade=False,
            )

    def test_u_m07_01_three_source_scope_admission_independence(self) -> None:
        stocks = ("600000.SH", "600519.SH")
        # (a1) M05_CANDIDATE FIRST_TIME
        cand_ft = CandidateCluster(
            representative_root_id="1",
            member_root_ids=("1",),
            aggregation_evidence=AggregationEvidence(raw_hotspot_refs=()),
            identity_classification=IdentityClassification.FIRST_TIME,
            resolved_mainline_id=None,
            downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        )
        # (a2) M05_CANDIDATE HISTORICAL_RESTART
        cand_hr = CandidateCluster(
            representative_root_id="2",
            member_root_ids=("2",),
            aggregation_evidence=AggregationEvidence(raw_hotspot_refs=()),
            identity_classification=IdentityClassification.HISTORICAL_RESTART,
            resolved_mainline_id="ML-HIST-001",
            downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        )
        m05_view = _make_m05_candidate_set_view(candidates=(cand_ft, cand_hr))
        m04_view = _m04_view(
            "u01", (("1", stocks), ("2", stocks)), artifact_status=ArtifactStatus.COMPLETE
        )
        b2_request, b2_bundle = _b2_supply(
            "u01", {"600000.SH": "LIMIT_UP", "600519.SH": "NORMAL"}
        )
        for root_id in ("1", "2"):
            req = MarketRecognitionRunRequest(
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                run_id=f"u01-m05-{root_id}",
                purpose=PURPOSE,
                target_scope_ref=TargetScopeRef(
                    scope_source_kind=ScopeSourceKind.M05_CANDIDATE,
                    scope_id=f"m05-cand:{root_id}",
                    scope_version="m05-20261203-v1",
                    scope_granularity=ScopeGranularity.SINGLE_ROOT,
                    representative_root_id=root_id,
                    member_root_ids=(root_id,),
                    m05_pinned_version_ref=M05_PINNED_REF,
                ),
                m04_official_scope_pinned_ref=M04_PINNED_REF,
                persist_to_m12=False,
                **b2_request,
            )
            out = evaluate_market_recognition_from_inputs(
                req,
                M07PureInputBundle(
                    m05_candidate_set_view=m05_view,
                    m04_official_scope_view=m04_view,
                    calendar_result=_cal_open(),
                    equity_daily_result=ReadResult(
                        rows=(
                            _eq_row("600000.SH", "2.0", "100000000"),
                            _eq_row("600519.SH", "1.0", "200000000"),
                        ),
                        quality="OK",
                        source="stock_daily",
                        scope=Scope.ids(*stocks),
                    ),
                    equity_basic_result=ReadResult(
                        rows=(
                            _eb_row("600000.SH", "0.5", "1.0", "1.1"),
                            _eb_row("600519.SH", "0.4", "0.8", "0.9"),
                        ),
                        quality="OK",
                        source="stock_daily_basic",
                        scope=Scope.ids(*stocks),
                    ),
                    moneyflow_result=ReadResult(
                        rows=(
                            _mf_row("600000.SH", "20", "10", "10", "5"),
                            _mf_row("600519.SH", "30", "15", "10", "5"),
                        ),
                        quality="OK",
                        source="stock_moneyflow_tushare",
                        scope=Scope.ids(*stocks),
                    ),
                    **b2_bundle,
                ),
            )
            assert out.result is not None
            self.assertEqual(ScopeCoverageState.FULL_COVERED, out.result.scope_coverage_state)
            # 阶段2：M05 单根由真 B2 双情形定档；K 腿受限故 PARTIAL，不再冒充 NOT_EVALUABLE。
            self.assertEqual(ArtifactStatus.PARTIAL, out.result.artifact_status)
            self.assertEqual(EffectiveMarketState.STRONG, out.result.effective_market_state)
            assert out.result.b2_market_grade is not None
            self.assertFalse(out.result.b2_market_grade.local_only)
            self.assertEqual(THETA_COV_LO_HI_SENTINEL, out.result.resolved_scope.theta_cov_applied)
            self.assertTrue(out.result.credibility_diagnostics.thresholds_frozen)
            self.assertEqual(ArtifactStatus.COMPLETE, out.result.evidence_bundle.k3_breadth.status)

        # (b) M12_LIVE_EXISTING direct entry (zero M05 dependency)
        req_live = MarketRecognitionRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="u01-live",
            purpose=PURPOSE,
            target_scope_ref=TargetScopeRef(
                scope_source_kind=ScopeSourceKind.M12_LIVE_EXISTING,
                scope_id="ml-001",
                scope_version="scope-ml001-v1",
                scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                mainline_id="ML-2026-001",
                live_snapshot_version="m12:live:20261203:v1",
            ),
            persist_to_m12=False,
        )
        out_live = evaluate_market_recognition_from_inputs(
            req_live,
            M07PureInputBundle(
                live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                    read_status=LiveScopeReadStatus.COMPLETE,
                    echoed_snapshot_version="m12:live:20261203:v1",
                    trade_date=DAY,
                    cutoff_at=CUTOFF_SH,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    mainline_id="ML-2026-001",
                    scope_version="scope-ml001-v1",
                    scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                    representative_root_id=None,
                    member_root_ids=(),
                    pinned_member_stock_ids=stocks,
                    is_verified_legal_empty=False,
                ),
                calendar_result=_cal_open(),
                equity_daily_result=ReadResult(
                    rows=(
                        _eq_row("600000.SH", "2.0", "100000000"),
                        _eq_row("600519.SH", "1.0", "200000000"),
                    ),
                    quality="OK",
                    source="stock_daily",
                    scope=Scope.ids(*stocks),
                ),
                equity_basic_result=ReadResult(rows=(), quality="OK", source="stock_daily_basic", scope=Scope.ids(*stocks)),
                moneyflow_result=ReadResult(rows=(), quality="OK", source="stock_moneyflow_tushare", scope=Scope.ids(*stocks)),
            ),
        )
        assert out_live.result is not None
        self.assertEqual(ScopeCoverageState.FULL_COVERED, out_live.result.scope_coverage_state)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_live.result.artifact_status)

        # (c) WORKSHOP_EXPLICIT via real HmacWorkshopCredentialVerifier (zero M05/M06/RC-02)
        req_ws, bundle_ws = _gv1_request_and_bundle()
        out_ws = evaluate_market_recognition_from_inputs(req_ws, bundle_ws)
        assert out_ws.result is not None
        self.assertEqual(ScopeCoverageState.FULL_COVERED, out_ws.result.scope_coverage_state)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_ws.result.artifact_status)

    def test_u_m07_02_precondition_rejections_forbidden_inputs_and_m05_gates(self) -> None:
        base_req, base_bundle = _gv1_request_and_bundle()

        # (a) Forbidden inputs: M06 logic, RC-02 industry gate, M08 verdict, Jiuyan raw[35]
        for marker in ("m06_logic_conclusion", "rc-02_industry_gate", "m08_adjudication", "jiuyan_raw[35]"):
            out = evaluate_market_recognition_from_inputs(
                base_req, replace(base_bundle, forbidden_input_markers=(marker,))
            )
            assert out.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.result.artifact_status)
            self.assertEqual(EffectiveMarketState.UNKNOWN, out.result.effective_market_state)
            self.assertEqual(PublishEligibility.WITHHELD, out.result.digest_publish_eligibility)
            self.assertIsNone(out.result.scope_coverage_state)
            self.assertIsNone(out.result.has_internal_scope_conflict)
            self.assertIn("M07_FORBIDDEN_INPUT_DETECTED", {d.code for d in out.result.diagnostics})

        # (b) M05_CANDIDATE传入 LIVE_EXISTING 或 BLOCKED 候选
        req_m05, bundle_m05 = _gv2_request_and_bundle()
        for bad_cand in (
            CandidateCluster(
                representative_root_id="1",
                member_root_ids=("1", "2"),
                aggregation_evidence=AggregationEvidence(raw_hotspot_refs=()),
                identity_classification=IdentityClassification.LIVE_EXISTING,
                resolved_mainline_id="ML-001",
                downstream_dispatch_eligibility=DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
            ),
            CandidateCluster(
                representative_root_id="1",
                member_root_ids=("1", "2"),
                aggregation_evidence=AggregationEvidence(raw_hotspot_refs=()),
                identity_classification=IdentityClassification.BLOCKED,
                resolved_mainline_id=None,
                downstream_dispatch_eligibility=DownstreamDispatchEligibility.STOPPED_BLOCKED,
            ),
        ):
            out = evaluate_market_recognition_from_inputs(
                req_m05,
                replace(
                    bundle_m05,
                    m05_candidate_set_view=_make_m05_candidate_set_view(candidates=(bad_cand,)),
                ),
            )
            assert out.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.result.artifact_status)
            self.assertIn("M07_M05_CANDIDATE_ADMISSION_DENIED", {d.code for d in out.result.diagnostics})

        # (c) M05 set-level denials: NOT_ATTEMPTED, SAVE_FAILED, ref mismatch, version mismatch, date mismatch, WITHHELD, NOT_PUBLISHED
        bad_set_views = [
            _make_m05_candidate_set_view(save_status=SaveStatus.NOT_ATTEMPTED),
            _make_m05_candidate_set_view(save_status=SaveStatus.SAVE_FAILED),
            _make_m05_candidate_set_view(pinned_ref="m12:m05:OTHER"),
            _make_m05_candidate_set_view(version="m05-20261203-v99"),
            _make_m05_candidate_set_view(trade_date=date(2026, 12, 2)),
            _make_m05_candidate_set_view(publish_eligibility=PublishEligibility.WITHHELD),
            _make_m05_candidate_set_view(publish_eligibility=PublishEligibility.NOT_PUBLISHED),
            _make_m05_candidate_set_view(cutoff_at=CUTOFF_SH + timedelta(minutes=5)),
        ]
        for bv in bad_set_views:
            out = evaluate_market_recognition_from_inputs(
                req_m05, replace(bundle_m05, m05_candidate_set_view=bv)
            )
            assert out.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.result.artifact_status)
            self.assertIsNone(out.result.scope_coverage_state)
            self.assertIsNone(out.result.has_internal_scope_conflict)
            self.assertIn("M07_M05_SET_ADMISSION_DENIED", {d.code for d in out.result.diagnostics})

        # (d) naive cutoff_at, null-offset tz, STRICT_PIT, implicit latest
        out_naive = evaluate_market_recognition_from_inputs(
            replace(base_req, cutoff_at=datetime(2026, 12, 3, 16, 15, 0)), base_bundle
        )
        assert out_naive.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_naive.result.artifact_status)
        self.assertIn("M07_INVALID_CUTOFF", {d.code for d in out_naive.result.diagnostics})

        out_null_tz = evaluate_market_recognition_from_inputs(
            replace(base_req, cutoff_at=datetime(2026, 12, 3, 16, 15, 0, tzinfo=_NullOffsetTz())),
            base_bundle,
        )
        assert out_null_tz.result is not None
        self.assertIn("M07_INVALID_CUTOFF", {d.code for d in out_null_tz.result.diagnostics})

        out_pit = evaluate_market_recognition_from_inputs(
            replace(base_req, read_semantics="STRICT_PIT"), base_bundle
        )
        assert out_pit.result is not None
        self.assertIn("M07_INVALID_READ_SEMANTICS", {d.code for d in out_pit.result.diagnostics})

        out_latest = evaluate_market_recognition_from_inputs(
            replace(
                base_req,
                target_scope_ref=replace(base_req.target_scope_ref, scope_version="latest"),
            ),
            base_bundle,
        )
        assert out_latest.result is not None
        self.assertIn("M07_IMPLICIT_LATEST_FORBIDDEN", {d.code for d in out_latest.result.diagnostics})

        # (e) Layer-1 SubjectMembershipCoverageManifest masquerading as Layer-2 OfficialRootFundingScope
        out_manifest = evaluate_market_recognition_from_inputs(
            req_m05,
            replace(
                bundle_m05,
                m04_official_scope_view=replace(
                    bundle_m05.m04_official_scope_view,  # type: ignore[arg-type]
                    artifact_kind="SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST",
                ),
            ),
        )
        assert out_manifest.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_manifest.result.artifact_status)
        self.assertIn("M07_FORBIDDEN_M04_MANIFEST_AS_ROOT", {d.code for d in out_manifest.result.diagnostics})

    def test_u_m07_03_anti_local_representative_impersonation(self) -> None:
        req, bundle = _gv2_request_and_bundle()
        out = evaluate_market_recognition_from_inputs(req, bundle)
        assert out.result is not None
        res = out.result
        self.assertEqual(ScopeCoverageState.LOCAL_REP_ONLY, res.scope_coverage_state)
        self.assertIs(res.has_internal_scope_conflict, False)
        self.assertEqual(EffectiveMarketState.UNKNOWN, res.effective_market_state)
        self.assertEqual(ArtifactStatus.UNKNOWN, res.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, res.digest_publish_eligibility)
        assert res.resolved_scope is not None
        self.assertEqual((), res.resolved_scope.deduplicated_stock_ids)
        assert res.evidence_bundle is not None
        self.assertEqual(ArtifactStatus.UNKNOWN, res.evidence_bundle.k1_limit_up_echelon.status)
        self.assertEqual(ArtifactStatus.UNKNOWN, res.evidence_bundle.k3_breadth.status)
        self.assertIsNone(res.evidence_bundle.k3_breadth.adv_ratio)
        self.assertIsNone(res.evidence_bundle.k4_capital_participation.tushare_large_net_sum_yuan)
        self.assertEqual(FieldStatus.SOURCE_RETIRED, res.evidence_bundle.k4_capital_participation.f10_status)
        assert res.local_representative_diagnostics is not None
        lrd = res.local_representative_diagnostics
        self.assertEqual(LOCAL_REP_ISOLATION_LABEL, lrd.isolation_label)
        self.assertIs(lrd.not_used_as_concept_grade, True)
        self.assertEqual("1", lrd.local_adv_ratio)
        self.assertEqual("35000000", lrd.local_tushare_large_net_sum_yuan)
        self.assertEqual(("2",), lrd.unresolved_non_rep_root_ids)
        assert res.b2_market_grade is not None
        self.assertTrue(res.b2_market_grade.local_only)
        self.assertEqual(B2Grade.LARGE_BOARD_EFFECT, res.b2_market_grade.raw.grade)
        self.assertEqual(THETA_COV_LO_HI_SENTINEL, res.resolved_scope.theta_cov_applied)

    def test_u_m07_04_cross_root_dedup_union_and_insufficient_coverage(self) -> None:
        # (a) Shared stock 600000.SH across roots {"1", "2"} -> 3 unique stocks (never summed to 4)
        req, bundle = _gv2_request_and_bundle()
        s_all = ("600000.SH", "600519.SH", "601318.SH")
        m04_both = _m04_view(
            "u04",
            (("1", ("600000.SH", "600519.SH")), ("2", ("600000.SH", "601318.SH"))),
            artifact_status=ArtifactStatus.COMPLETE,
        )
        full_request, full_bundle = _b2_supply(
            "u04-full",
            {"600000.SH": "LIMIT_UP", "600519.SH": "NORMAL", "601318.SH": "NORMAL"},
        )
        out_full = evaluate_market_recognition_from_inputs(
            replace(req, **full_request),
            replace(
                bundle,
                m04_official_scope_view=m04_both,
                equity_daily_result=ReadResult(
                    rows=(
                        _eq_row("600000.SH", "2.0", "500000000"),
                        _eq_row("600519.SH", "1.0", "1000000000"),
                        _eq_row("601318.SH", "-1.0", "500000000"),
                    ),
                    quality="OK",
                    source="stock_daily",
                    scope=Scope.ids(*s_all),
                ),
                equity_basic_result=ReadResult(rows=(), quality="OK", source="stock_daily_basic", scope=Scope.ids(*s_all)),
                moneyflow_result=ReadResult(
                    rows=(
                        _mf_row("600000.SH", "10", "5", "5", "0"),
                        _mf_row("600519.SH", "20", "0", "0", "0"),
                        _mf_row("601318.SH", "5", "0", "15", "0"),
                    ),
                    quality="OK",
                    source="stock_moneyflow_tushare",
                    scope=Scope.ids(*s_all),
                ),
                **full_bundle,
            ),
        )
        assert out_full.result is not None
        assert out_full.result.resolved_scope is not None
        assert out_full.result.evidence_bundle is not None
        self.assertEqual(ScopeCoverageState.FULL_COVERED, out_full.result.scope_coverage_state)
        self.assertEqual(3, out_full.result.resolved_scope.total_dedup_stock_count)
        self.assertEqual(3, out_full.result.evidence_bundle.k3_breadth.total_count)
        self.assertEqual("20", out_full.result.evidence_bundle.k4_capital_participation.tushare_large_net_sum_yuan)
        assert out_full.result.b2_market_grade is not None
        self.assertTrue(out_full.result.b2_market_grade.local_only)
        self.assertEqual(EffectiveMarketState.UNKNOWN, out_full.result.effective_market_state)
        self.assertIn("SCOPE_NOT_VERIFIED", {d.code for d in out_full.result.diagnostics})

        # (b) 阶段2：日线 2/3 只作证据；INSUFFICIENT 必须由 B2 双情形不可定造成。
        insuff_request, insuff_bundle = _b2_supply(
            "u04-insufficient",
            {"600000.SH": "NORMAL", "600519.SH": "UNKNOWN", "601318.SH": "NORMAL"},
            jiuyan=(("根1", "600519.SH"),),
        )
        out_insuff = evaluate_market_recognition_from_inputs(
            replace(req, **insuff_request),
            replace(
                bundle,
                m04_official_scope_view=m04_both,
                equity_daily_result=ReadResult(
                    rows=(
                        _eq_row("600000.SH", "2.0", "500000000"),
                        _eq_row("600519.SH", "1.0", "1000000000"),
                    ),
                    quality="PARTIAL",
                    source="stock_daily",
                    scope=Scope.ids(*s_all),
                ),
                equity_basic_result=ReadResult(rows=(), quality="PARTIAL", source="stock_daily_basic", scope=Scope.ids(*s_all)),
                moneyflow_result=ReadResult(rows=(), quality="PARTIAL", source="stock_moneyflow_tushare", scope=Scope.ids(*s_all)),
                **insuff_bundle,
            ),
        )
        assert out_insuff.result is not None
        assert out_insuff.result.resolved_scope is not None
        self.assertEqual(ScopeCoverageState.INSUFFICIENT_COVERAGE, out_insuff.result.scope_coverage_state)
        self.assertIs(out_insuff.result.has_internal_scope_conflict, False)
        self.assertEqual(EffectiveMarketState.UNKNOWN, out_insuff.result.effective_market_state)
        self.assertEqual(ArtifactStatus.UNKNOWN, out_insuff.result.artifact_status)
        self.assertEqual("0.66666667", out_insuff.result.resolved_scope.member_coverage_ratio)
        assert out_insuff.result.b2_market_grade is not None
        self.assertEqual(B2Grade.UNKNOWN, out_insuff.result.b2_market_grade.raw.grade)

    def test_u_m07_05_s4a_unresolved_vs_s4b_verifiable_conflict_separation(self) -> None:
        # S4a(a): M04 L1=0 UNKNOWN
        req_m05, bundle_m05 = _gv2_request_and_bundle()
        out_s4a_m04 = evaluate_market_recognition_from_inputs(
            req_m05,
            replace(
                bundle_m05,
                m04_official_scope_view=replace(
                    bundle_m05.m04_official_scope_view,  # type: ignore[arg-type]
                    artifact_status=ArtifactStatus.UNKNOWN,
                    verified_root_stock_map=(),
                ),
            ),
        )
        assert out_s4a_m04.result is not None
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, out_s4a_m04.result.scope_coverage_state)
        self.assertIs(out_s4a_m04.result.has_internal_scope_conflict, False)
        self.assertEqual((), out_s4a_m04.result.credibility_diagnostics.conflict_evidence_codes)

        # S4a(b): 3-root aggregate with rep + 1 non-rep resolved, 1 non-rep unresolved
        cand3 = CandidateCluster(
            representative_root_id="1",
            member_root_ids=("1", "2", "3"),
            aggregation_evidence=AggregationEvidence(raw_hotspot_refs=()),
            identity_classification=IdentityClassification.FIRST_TIME,
            resolved_mainline_id=None,
            downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        )
        req3 = replace(
            req_m05,
            target_scope_ref=replace(req_m05.target_scope_ref, member_root_ids=("1", "2", "3")),
        )
        out_s4a_partial = evaluate_market_recognition_from_inputs(
            req3,
            replace(
                bundle_m05,
                m05_candidate_set_view=_make_m05_candidate_set_view(candidates=(cand3,)),
                m04_official_scope_view=replace(
                    bundle_m05.m04_official_scope_view,  # type: ignore[arg-type]
                    verified_root_stock_map=(("1", ("600000.SH",)), ("2", ("600519.SH",))),
                ),
            ),
        )
        assert out_s4a_partial.result is not None
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, out_s4a_partial.result.scope_coverage_state)
        self.assertIs(out_s4a_partial.result.has_internal_scope_conflict, False)
        self.assertEqual((), out_s4a_partial.result.credibility_diagnostics.conflict_evidence_codes)

        # S4a(c): M12 LIVE_SCOPE UNKNOWN (ST3)
        req_live = MarketRecognitionRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="u05-live-unk",
            purpose=PURPOSE,
            target_scope_ref=TargetScopeRef(
                scope_source_kind=ScopeSourceKind.M12_LIVE_EXISTING,
                scope_id="ml-unk",
                scope_version="scope-v1",
                scope_granularity=ScopeGranularity.SINGLE_ROOT,
                representative_root_id="1",
                member_root_ids=("1",),
                mainline_id="ML-UNK",
                live_snapshot_version="m12:live:20261203:unk",
            ),
            persist_to_m12=False,
        )
        out_s4a_live = evaluate_market_recognition_from_inputs(
            req_live,
            M07PureInputBundle(
                live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                    read_status=LiveScopeReadStatus.UNKNOWN,
                    echoed_snapshot_version="m12:live:20261203:unk",
                    trade_date=DAY,
                    cutoff_at=CUTOFF_SH,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    mainline_id="ML-UNK",
                    scope_version=None,
                    scope_granularity=None,
                    representative_root_id=None,
                    is_verified_legal_empty=None,
                )
            ),
        )
        assert out_s4a_live.result is not None
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, out_s4a_live.result.scope_coverage_state)
        self.assertIs(out_s4a_live.result.has_internal_scope_conflict, False)
        self.assertIn("M07_LIVE_SCOPE_COVERAGE_UNKNOWN", {d.code for d in out_s4a_live.result.diagnostics})

        # S4a(d): Calendar UNKNOWN (0 rows, no key conflict)
        req_ws, bundle_ws = _gv1_request_and_bundle()
        out_s4a_cal = evaluate_market_recognition_from_inputs(
            req_ws,
            replace(
                bundle_ws,
                calendar_result=ReadResult(
                    rows=(), quality="UNKNOWN", source="trade_calendar", scope=Scope.ids("SSE")
                ),
            ),
        )
        assert out_s4a_cal.result is not None
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, out_s4a_cal.result.scope_coverage_state)
        self.assertIs(out_s4a_cal.result.has_internal_scope_conflict, False)
        self.assertIn("M07_CALENDAR_UNVERIFIED", {d.code for d in out_s4a_cal.result.diagnostics})

        # S4b(e): Duplicate daily key conflict
        out_s4b_dup = evaluate_market_recognition_from_inputs(
            req_ws,
            replace(
                bundle_ws,
                equity_daily_result=ReadResult(
                    rows=(
                        _eq_row("600000.SH", "2.50", "500000000"),
                        _eq_row("600000.SH", "3.00", "600000000"),
                        _eq_row("600519.SH", "1.00", "1000000000"),
                        _eq_row("601318.SH", "-0.50", "500000000"),
                    ),
                    quality="UNKNOWN",
                    source="stock_daily",
                    scope=Scope.ids("600000.SH", "600519.SH", "601318.SH"),
                ),
            ),
        )
        assert out_s4b_dup.result is not None
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, out_s4b_dup.result.scope_coverage_state)
        self.assertIs(out_s4b_dup.result.has_internal_scope_conflict, True)
        self.assertEqual(("M07_CONFLICT_DUPLICATE_KEY",), out_s4b_dup.result.credibility_diagnostics.conflict_evidence_codes)

        # S4b(f): RootResolutionStatus.CONFLICTED
        out_s4b_root = evaluate_market_recognition_from_inputs(
            req_m05,
            replace(
                bundle_m05,
                m04_official_scope_view=replace(
                    bundle_m05.m04_official_scope_view,  # type: ignore[arg-type]
                    conflicted_root_ids=("2",),
                ),
            ),
        )
        assert out_s4b_root.result is not None
        self.assertIs(out_s4b_root.result.has_internal_scope_conflict, True)
        self.assertEqual(("M07_CONFLICT_MEMBER_RELATION",), out_s4b_root.result.credibility_diagnostics.conflict_evidence_codes)

        # S4b(g): Calendar duplicate key conflict
        cal_row = _cal_open().rows[0]
        out_s4b_cal = evaluate_market_recognition_from_inputs(
            req_ws,
            replace(
                bundle_ws,
                calendar_result=ReadResult(
                    rows=(cal_row, cal_row),
                    quality="UNKNOWN",
                    source="trade_calendar",
                    scope=Scope.ids("SSE"),
                ),
            ),
        )
        assert out_s4b_cal.result is not None
        self.assertIs(out_s4b_cal.result.has_internal_scope_conflict, True)
        self.assertEqual(("M07_CONFLICT_CALENDAR_KEY",), out_s4b_cal.result.credibility_diagnostics.conflict_evidence_codes)
        self.assertTrue(
            set(out_s4b_cal.result.credibility_diagnostics.conflict_evidence_codes).issubset(
                VERIFIABLE_SCOPE_CONFLICT_EVIDENCE_CODES
            )
        )

    def test_u_m07_06_m01_reality_k1_to_k7_isolation_and_dual_turnover(self) -> None:
        req, bundle = _gv1_request_and_bundle()
        out = evaluate_market_recognition_from_inputs(req, bundle)
        assert out.result is not None and out.result.evidence_bundle is not None
        ev = out.result.evidence_bundle

        self.assertEqual(ArtifactStatus.BLOCKED, ev.k1_limit_up_echelon.status)
        self.assertIsNone(ev.k1_limit_up_echelon.limit_up_count)
        self.assertEqual(ArtifactStatus.COMPLETE, ev.k3_breadth.status)
        self.assertEqual("0.66666667", ev.k3_breadth.adv_ratio)
        self.assertEqual(ArtifactStatus.COMPLETE, ev.k4_capital_participation.status)
        self.assertEqual("80000000", ev.k4_capital_participation.tushare_large_net_sum_yuan)
        self.assertEqual("0.04", ev.k4_capital_participation.tushare_net_to_amount_ratio)
        self.assertEqual(FieldStatus.SOURCE_RETIRED, ev.k4_capital_participation.f10_status)
        self.assertIsNone(ev.k4_capital_participation.f10_net_yuan)
        self.assertEqual(ArtifactStatus.PARTIAL, ev.k5_trading_activity.status)
        self.assertEqual(FieldStatus.BLOCKED, ev.k5_trading_activity.flow_traded_amount_status)
        self.assertIsNone(ev.k5_trading_activity.flow_traded_amount_yuan)
        self.assertEqual("0.6", ev.k5_trading_activity.turnover_rate_pct_mean)
        self.assertEqual("1.2", ev.k5_trading_activity.turnover_rate_f_pct_mean)
        self.assertEqual(2, ev.k5_trading_activity.volume_ratio_valid_count)
        self.assertEqual(1, ev.k5_trading_activity.volume_ratio_missing_count)
        self.assertEqual("1.05", ev.k5_trading_activity.volume_ratio_mean)

    def test_u_m07_07_k6_unit_alignment_k1_pairing_multi_day_and_m03_guards(self) -> None:
        # (a) RATIO vs PCT unit alignment
        req_r, bundle_r = _gv1_request_and_bundle(return_unit=ReturnUnit.RATIO)
        out_r = evaluate_market_recognition_from_inputs(req_r, bundle_r)
        assert out_r.result is not None and out_r.result.evidence_bundle is not None
        k6_r = out_r.result.evidence_bundle.k6_relative_performance
        self.assertEqual(ReturnUnit.RATIO, k6_r.return_unit)
        self.assertEqual("0.01", k6_r.scope_return_mean)
        self.assertEqual("0.0025", k6_r.benchmark_return)
        self.assertEqual("0.0075", k6_r.excess_return_mean)

        req_p, bundle_p = _gv1_request_and_bundle(return_unit=ReturnUnit.PCT)
        out_p = evaluate_market_recognition_from_inputs(req_p, bundle_p)
        assert out_p.result is not None and out_p.result.evidence_bundle is not None
        k6_p = out_p.result.evidence_bundle.k6_relative_performance
        self.assertEqual(ReturnUnit.PCT, k6_p.return_unit)
        self.assertEqual("1", k6_p.scope_return_mean)
        self.assertEqual("0.25", k6_p.benchmark_return)
        self.assertEqual("0.75", k6_p.excess_return_mean)

        # (b) requested_multi_day_window=5 still NOT_EVALUABLE / None
        req_md, bundle_md = _gv1_request_and_bundle(multi_day_window=5)
        out_md = evaluate_market_recognition_from_inputs(req_md, bundle_md)
        assert out_md.result is not None and out_md.result.evidence_bundle is not None
        self.assertEqual(
            FieldStatus.NOT_EVALUABLE,
            out_md.result.evidence_bundle.k6_relative_performance.multi_day_excess_status,
        )
        self.assertIsNone(
            out_md.result.evidence_bundle.k6_relative_performance.multi_day_excess_return
        )
        self.assertIn(
            "M07_MULTI_DAY_WINDOW_UNAPPROVED",
            out_md.result.evidence_bundle.k6_relative_performance.reason_codes,
        )

        # (c) Non-SSE equity M03 BLOCKED_SOURCE_PERMISSION -> only core_stocks_m03_status=BLOCKED
        req_nsse = replace(
            req_r,
            m03_equity_pinned_refs=(("600000.SH", "m12:m03:eq:600000:v1"),),
        )
        out_nsse = evaluate_market_recognition_from_inputs(
            req_nsse,
            replace(
                bundle_r,
                m03_equity_views=(
                    (
                        "600000.SH",
                        PinnedM03ResultView(
                            read_status=ArtifactStatus.COMPLETE,
                            save_status=SaveStatus.SAVED,
                            pinned_version_ref="m12:m03:eq:600000:v1",
                            analysis_date=DAY,
                            cutoff_at=CUTOFF_SH,
                            read_semantics=READ_SEMANTICS_PHASE1A,
                            object_id="600000.SH",
                            object_type="EQUITY",
                            exchange="SZSE",
                            composite_status=ArtifactStatus.BLOCKED,
                            rs_metric_status=FieldStatus.BLOCKED,
                        ),
                    ),
                ),
            ),
        )
        assert out_nsse.result is not None and out_nsse.result.evidence_bundle is not None
        self.assertEqual(
            FieldStatus.BLOCKED,
            out_nsse.result.evidence_bundle.k6_relative_performance.core_stocks_m03_status,
        )
        self.assertEqual(
            ArtifactStatus.COMPLETE, out_nsse.result.evidence_bundle.k3_breadth.status
        )

        # (d) M03 benchmark date T-1 or cutoff_at > request.cutoff_at -> rejected M07_M03_INPUT_BINDING_MISMATCH
        for bad_bench in (
            replace(bundle_r.m03_benchmark_view, analysis_date=date(2026, 12, 2)),  # type: ignore[arg-type]
            replace(bundle_r.m03_benchmark_view, cutoff_at=CUTOFF_SH + timedelta(minutes=1)),  # type: ignore[arg-type]
        ):
            out_bad = evaluate_market_recognition_from_inputs(
                req_r, replace(bundle_r, m03_benchmark_view=bad_bench)
            )
            assert out_bad.result is not None and out_bad.result.evidence_bundle is not None
            self.assertIsNone(
                out_bad.result.evidence_bundle.k6_relative_performance.excess_return_mean
            )
            self.assertIn(
                "M07_M03_INPUT_BINDING_MISMATCH",
                out_bad.result.evidence_bundle.k6_relative_performance.reason_codes,
            )

    def test_u_m07_08_unfrozen_thresholds_core_missing_core_partial_and_conflict(self) -> None:
        # (a) Unfrozen thresholds -> E5 -> NOT_EVALUABLE / UNKNOWN
        e_unfrozen = map_core_dimension_partial_to_readiness(thresholds_frozen=False)
        self.assertEqual(CoreEvidenceReadiness.CORE_NOT_EVALUABLE, e_unfrozen)
        _, ms, st, pub = adjudicate_stage_b_cell(
            scope_coverage_state=ScopeCoverageState.FULL_COVERED,
            evidence_readiness=e_unfrozen,
            consistency=CoreEvidenceConsistency.CONSISTENT,
            has_internal_scope_conflict=False,
        )
        self.assertEqual((EffectiveMarketState.UNKNOWN, ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD), (ms, st, pub))

        # (b) Core missing/unknown -> E4 -> UNKNOWN / UNKNOWN
        e_unk = map_core_dimension_partial_to_readiness(
            thresholds_frozen=True, core_required_missing_or_unknown=True
        )
        self.assertEqual(CoreEvidenceReadiness.CORE_UNKNOWN, e_unk)
        _, ms_b, st_b, _ = adjudicate_stage_b_cell(
            scope_coverage_state=ScopeCoverageState.FULL_COVERED,
            evidence_readiness=e_unk,
            consistency=CoreEvidenceConsistency.CONSISTENT,
            has_internal_scope_conflict=False,
        )
        self.assertEqual((EffectiveMarketState.UNKNOWN, ArtifactStatus.UNKNOWN), (ms_b, st_b))

        # (c) Core conflict C2 -> UNKNOWN / UNKNOWN (never MEDIUM)
        _, ms_c, st_c, _ = adjudicate_stage_b_cell(
            scope_coverage_state=ScopeCoverageState.FULL_COVERED,
            evidence_readiness=CoreEvidenceReadiness.CORE_VALID_FULL,
            consistency=CoreEvidenceConsistency.CONFLICT,
            has_internal_scope_conflict=False,
        )
        self.assertEqual((EffectiveMarketState.UNKNOWN, ArtifactStatus.UNKNOWN), (ms_c, st_c))

        # (d) Core PARTIAL due to missing required fact -> E4 (NEVER E1/E2) -> UNKNOWN / UNKNOWN
        e_partial_missing = map_core_dimension_partial_to_readiness(
            thresholds_frozen=True, core_partial_due_to_missing_required_fact=True
        )
        self.assertEqual(CoreEvidenceReadiness.CORE_UNKNOWN, e_partial_missing)
        _, ms_d, st_d, _ = adjudicate_stage_b_cell(
            scope_coverage_state=ScopeCoverageState.FULL_COVERED,
            evidence_readiness=e_partial_missing,
            consistency=CoreEvidenceConsistency.CONSISTENT,
            has_internal_scope_conflict=False,
        )
        self.assertEqual((EffectiveMarketState.UNKNOWN, ArtifactStatus.UNKNOWN), (ms_d, st_d))

    def test_u_m07_09_40_cell_quotient_and_50_refined_state_exhaustive_proof(self) -> None:
        # Traverse 40-cell quotient space S(4) x E(5) x C(2)
        status_counts_40: dict[ArtifactStatus, int] = {s: 0 for s in ArtifactStatus}
        priority_counts_40: dict[str, int] = {}
        positive_40 = 0
        unknown_40 = 0

        for s, e, c in itertools.product(
            ScopeCoverageState, CoreEvidenceReadiness, CoreEvidenceConsistency
        ):
            prio, ms, art_st, pub = adjudicate_stage_b_cell(
                scope_coverage_state=s,
                evidence_readiness=e,
                consistency=c,
                has_internal_scope_conflict=False,
                positive_grade=EffectiveMarketState.STRONG,
            )
            status_counts_40[art_st] += 1
            priority_counts_40[prio] = priority_counts_40.get(prio, 0) + 1
            if ms is EffectiveMarketState.UNKNOWN:
                unknown_40 += 1
                self.assertEqual(PublishEligibility.WITHHELD, pub)
            else:
                positive_40 += 1
                # Also verify MEDIUM and WEAK exclusive grading on positive cells
                for grade in (
                    EffectiveMarketState.STRONG,
                    EffectiveMarketState.MEDIUM,
                    EffectiveMarketState.WEAK,
                ):
                    _, ms_g, art_g, _ = adjudicate_stage_b_cell(
                        scope_coverage_state=s,
                        evidence_readiness=e,
                        consistency=c,
                        has_internal_scope_conflict=False,
                        positive_grade=grade,
                    )
                    self.assertEqual(grade, ms_g)
                    self.assertEqual(art_st, art_g)

        self.assertEqual(1, status_counts_40[ArtifactStatus.COMPLETE])
        self.assertEqual(1, status_counts_40[ArtifactStatus.PARTIAL])
        self.assertEqual(1, status_counts_40[ArtifactStatus.NOT_EVALUABLE])
        self.assertEqual(8, status_counts_40[ArtifactStatus.BLOCKED])
        self.assertEqual(29, status_counts_40[ArtifactStatus.UNKNOWN])
        self.assertEqual(0, status_counts_40[ArtifactStatus.FAILED])
        self.assertEqual(2, positive_40)
        self.assertEqual(38, unknown_40)
        self.assertEqual(
            {"P1(b)": 8, "P3": 24, "P4": 5, "P5": 1, "P6": 2},
            priority_counts_40,
        )

        # Traverse 50 refined states (S1, S2, S3, S4a, S4b) x E(5) x C(2)
        refined_scopes = (
            (ScopeCoverageState.FULL_COVERED, False),
            (ScopeCoverageState.LOCAL_REP_ONLY, False),
            (ScopeCoverageState.INSUFFICIENT_COVERAGE, False),
            (ScopeCoverageState.UNRESOLVED_OR_CONFLICT, False),  # S4a
            (ScopeCoverageState.UNRESOLVED_OR_CONFLICT, True),   # S4b
        )
        status_counts_50: dict[ArtifactStatus, int] = {s: 0 for s in ArtifactStatus}
        conflict_true_50 = 0
        conflict_false_50 = 0
        for (s, is_conf), e, c in itertools.product(
            refined_scopes, CoreEvidenceReadiness, CoreEvidenceConsistency
        ):
            prio, ms, art_st, pub = adjudicate_stage_b_cell(
                scope_coverage_state=s,
                evidence_readiness=e,
                consistency=c,
                has_internal_scope_conflict=is_conf,
                positive_grade=EffectiveMarketState.MEDIUM,
            )
            status_counts_50[art_st] += 1
            if is_conf:
                conflict_true_50 += 1
            else:
                conflict_false_50 += 1
            # Verify S4a and S4b project identically onto S4 quotient
            if s is ScopeCoverageState.UNRESOLVED_OR_CONFLICT:
                prio_other, ms_other, art_other, pub_other = adjudicate_stage_b_cell(
                    scope_coverage_state=s,
                    evidence_readiness=e,
                    consistency=c,
                    has_internal_scope_conflict=not is_conf,
                    positive_grade=EffectiveMarketState.MEDIUM,
                )
                self.assertEqual((prio, ms, art_st, pub), (prio_other, ms_other, art_other, pub_other))

        self.assertEqual(1, status_counts_50[ArtifactStatus.COMPLETE])
        self.assertEqual(1, status_counts_50[ArtifactStatus.PARTIAL])
        self.assertEqual(1, status_counts_50[ArtifactStatus.NOT_EVALUABLE])
        self.assertEqual(10, status_counts_50[ArtifactStatus.BLOCKED])
        self.assertEqual(37, status_counts_50[ArtifactStatus.UNKNOWN])
        self.assertEqual(40, conflict_false_50)
        self.assertEqual(10, conflict_true_50)

    def test_u_m07_10_upstream_failed_market_closed_empty_scope_and_non_sse(self) -> None:
        req, bundle = _gv1_request_and_bundle()
        # (a) Stage A1a: calendar read exception -> result is None, job_status == FAILED
        out_a1a = evaluate_market_recognition_from_inputs(
            req, replace(bundle, calendar_read_exception="db timeout")
        )
        self.assertIsNone(out_a1a.result)
        self.assertEqual(ArtifactStatus.FAILED, out_a1a.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_a1a.publish_eligibility)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_a1a.save_status)

        # (b) Stage A1b: moneyflow FAILED after scope resolved -> immutable FAILED result preserving K3
        out_a1b = evaluate_market_recognition_from_inputs(
            req, replace(bundle, moneyflow_read_exception="mf read error")
        )
        assert out_a1b.result is not None and out_a1b.result.evidence_bundle is not None
        self.assertEqual(ArtifactStatus.FAILED, out_a1b.result.artifact_status)
        self.assertEqual(EffectiveMarketState.UNKNOWN, out_a1b.result.effective_market_state)
        self.assertEqual(ArtifactStatus.FAILED, out_a1b.job_status)
        self.assertEqual(ArtifactStatus.COMPLETE, out_a1b.result.evidence_bundle.k3_breadth.status)

        # (c1) Market closed (is_open=False) -> A3 NOT_EVALUABLE
        closed_cal = ReadResult(
            rows=(
                CalendarRow(
                    exchange="SSE",
                    trade_date=DAY,
                    is_open=False,
                    prev_trade_date=date(2026, 12, 2),
                    next_trade_date=None,
                    loaded_at=CUTOFF_SH,
                ),
            ),
            quality="OK",
            source="trade_calendar",
            scope=Scope.ids("SSE"),
        )
        out_closed = evaluate_market_recognition_from_inputs(
            req, replace(bundle, calendar_result=closed_cal)
        )
        assert out_closed.result is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_closed.result.artifact_status)
        self.assertIn("M07_MARKET_CLOSED", {d.code for d in out_closed.result.diagnostics})

        # (c2) Verified legal empty basket -> A3 NOT_EVALUABLE
        req_empty = replace(
            req,
            target_scope_ref=replace(req.target_scope_ref, explicit_stock_ids=()),
        )
        out_empty = evaluate_market_recognition_from_inputs(
            req_empty,
            replace(
                bundle,
                workshop_credential_result=WorkshopCredentialVerificationResult(
                    status=WorkshopCredentialVerifyStatus.VALID,
                    claims=_make_valid_ws_claims(req_empty),
                ),
            ),
        )
        assert out_empty.result is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_empty.result.artifact_status)
        self.assertIn("M07_EMPTY_VERIFIED_SCOPE", {d.code for d in out_empty.result.diagnostics})

        # (d) SZSE calendar BLOCKED -> A2 BLOCKED M07_CALENDAR_PERMISSION_BLOCKED
        req_szse = replace(req, calendar_exchange="SZSE")
        out_szse = evaluate_market_recognition_from_inputs(
            req_szse,
            replace(
                bundle,
                calendar_result=ReadResult(
                    rows=(),
                    quality="BLOCKED",
                    source="trade_calendar",
                    scope=Scope.ids("SZSE"),
                    diagnostics=(
                        Diagnostic(code="BLOCKED_SOURCE_PERMISSION", message="only SSE"),
                    ),
                ),
            ),
        )
        assert out_szse.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_szse.result.artifact_status)
        self.assertIn("M07_CALENDAR_PERMISSION_BLOCKED", {d.code for d in out_szse.result.diagnostics})

    def test_u_m07_11_belief_proxy_compliance_and_s_leg_orthogonality(self) -> None:
        req, bundle = _gv1_request_and_bundle()
        base_out = evaluate_market_recognition_from_inputs(req, bundle)
        assert base_out.result is not None and base_out.result.evidence_bundle is not None
        bp = base_out.result.evidence_bundle.belief_proxy_reference_view
        self.assertEqual(BELIEF_PROXY_USAGE_MODE, bp.usage_mode)
        self.assertIs(bp.formal_belief_metric_frozen, False)
        bp_field_names = {f.name for f in fields(BeliefProxyReferenceView)}
        self.assertNotIn("belief_score", bp_field_names)
        self.assertEqual(
            ProducerAuthorityKind.NOT_ENABLED,
            base_out.result.semantic_evaluation_slot.producer_authority.authority_kind,
        )
        self.assertEqual(
            ArtifactStatus.NOT_EVALUABLE,
            base_out.result.semantic_evaluation_slot.semantic_status,
        )

        # Inject all 6 S-leg statuses -> M-leg state, artifact_status, digest_publish_eligibility 100% invariant
        for s_status in ArtifactStatus:
            slot = SemanticEvaluationSlot(
                producer_authority=ProducerAuthorityRef(
                    authority_kind=ProducerAuthorityKind.NOT_ENABLED,
                    authority_id=None,
                    authority_version=None,
                ),
                semantic_status=s_status,
            )
            out_s = evaluate_market_recognition_from_inputs(
                req, replace(bundle, semantic_evaluation_slot=slot)
            )
            assert out_s.result is not None
            self.assertEqual(
                base_out.result.effective_market_state, out_s.result.effective_market_state
            )
            self.assertEqual(
                base_out.result.artifact_status, out_s.result.artifact_status
            )
            self.assertEqual(
                base_out.result.digest_publish_eligibility,
                out_s.result.digest_publish_eligibility,
            )

    def test_u_m07_12_m12_handover_9_cells_and_complement_failure_propagation(self) -> None:
        req, bundle = _gv1_request_and_bundle()
        base_out = evaluate_market_recognition_from_inputs(req, bundle)
        assert base_out.result is not None
        # Construct simulated positive-grade result (PUBLISHABLE & PUBLISHABLE_WITH_LIMITS) for H0/H1/H2 verification
        cred_frozen = replace(base_out.result.credibility_diagnostics, thresholds_frozen=True)
        pos_complete = replace(
            base_out.result,
            effective_market_state=EffectiveMarketState.STRONG,
            artifact_status=ArtifactStatus.COMPLETE,
            digest_publish_eligibility=PublishEligibility.PUBLISHABLE,
            publish_eligibility=PublishEligibility.PUBLISHABLE,
            credibility_diagnostics=cred_frozen,
        )
        pos_complete = replace(pos_complete, content_digest=compute_content_digest(pos_complete))

        # (a) H0 NOT_REQUESTED on PUBLISHABLE -> outer NOT_PUBLISHED, payload content/digest intact
        h0 = apply_handover_receipt(result=pos_complete, attempted=False)
        assert h0.result is not None
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, h0.save_status)
        self.assertIsNone(h0.pinned_version_ref)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, h0.publish_eligibility)
        self.assertEqual(ArtifactStatus.COMPLETE, h0.job_status)
        self.assertEqual(EffectiveMarketState.STRONG, h0.result.effective_market_state)
        self.assertEqual(pos_complete.content_digest, compute_content_digest(h0.result))

        # (b) H2 complete complement failure branches (zero mutation of payload or digest)
        ctx = _make_m12_context(req)
        ctx_ok, ctx_diags = validate_m12_context_for_m07(ctx, req)
        self.assertTrue(ctx_ok)
        self.assertEqual((), ctx_diags)

        # Invalid context (wrong caller)
        bad_ctx_ok, bad_ctx_diags = validate_m12_context_for_m07(
            replace(ctx, caller_id="M06"), req
        )
        self.assertFalse(bad_ctx_ok)
        h2_cases = [
            apply_handover_receipt(result=pos_complete, attempted=True, context_diagnostics=bad_ctx_diags),
            apply_handover_receipt(result=pos_complete, attempted=True, exception_message="disk full"),
            apply_handover_receipt(result=pos_complete, attempted=True, receipt=None),
            apply_handover_receipt(
                result=pos_complete,
                attempted=True,
                receipt=M07HandoverReceipt(
                    save_status=SaveStatus.SAVE_FAILED,
                    pinned_version_ref=None,
                    echoed_content_digest=None,
                    error_code="M12_VERSION_CONFLICT",
                ),
            ),
            apply_handover_receipt(
                result=pos_complete,
                attempted=True,
                receipt=M07HandoverReceipt(
                    save_status=SaveStatus.SAVE_FAILED,
                    pinned_version_ref=None,
                    echoed_content_digest=None,
                    error_code="M12_DIGEST_VERIFIER_UNFROZEN",
                ),
            ),
            apply_handover_receipt(
                result=pos_complete,
                attempted=True,
                receipt=M07HandoverReceipt(
                    save_status=SaveStatus.NOT_ATTEMPTED,
                    pinned_version_ref=None,
                    echoed_content_digest=None,
                ),
            ),
            apply_handover_receipt(
                result=pos_complete,
                attempted=True,
                receipt=M07HandoverReceipt(
                    save_status=SaveStatus.SAVED,
                    pinned_version_ref="   ",
                    echoed_content_digest=pos_complete.content_digest,
                ),
            ),
            apply_handover_receipt(
                result=pos_complete,
                attempted=True,
                receipt=M07HandoverReceipt(
                    save_status=SaveStatus.SAVED,
                    pinned_version_ref="m12:m07:v1",
                    echoed_content_digest="0" * 64,
                ),
            ),
        ]
        for h2 in h2_cases:
            assert h2.result is not None
            self.assertEqual(SaveStatus.SAVE_FAILED, h2.save_status)
            self.assertIsNone(h2.pinned_version_ref)
            self.assertEqual(PublishEligibility.NOT_PUBLISHED, h2.publish_eligibility)
            self.assertEqual(ArtifactStatus.FAILED, h2.job_status)
            self.assertEqual(EffectiveMarketState.STRONG, h2.result.effective_market_state)
            self.assertEqual(pos_complete.content_digest, h2.result.content_digest)
            self.assertEqual(pos_complete.content_digest, compute_content_digest(h2.result))

        # Check M12_VERSION_CONFLICT mapped to M07_STUDY_VERSION_CONFLICT
        self.assertIn("M07_STUDY_VERSION_CONFLICT", {d.code for d in h2_cases[3].handover_diagnostics})

        # (c) H1 SAVED_OK (including idempotent_reused=True)
        h1 = apply_handover_receipt(
            result=pos_complete,
            attempted=True,
            receipt=M07HandoverReceipt(
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12:m07:20261203:v1",
                echoed_content_digest=pos_complete.content_digest,
                idempotent_reused=True,
            ),
        )
        self.assertEqual(SaveStatus.SAVED, h1.save_status)
        self.assertEqual("m12:m07:20261203:v1", h1.pinned_version_ref)
        self.assertEqual(PublishEligibility.PUBLISHABLE, h1.publish_eligibility)
        self.assertEqual(ArtifactStatus.COMPLETE, h1.job_status)

        # Verify M07DigestVerifier routing key, unfrozen gate, and frozen verification
        save_req = build_m12_artifact_save_request(
            result=pos_complete, m12_context=ctx, request=req
        )
        self.assertEqual(("M07", "MARKET_RECOGNITION_RESULT", "M07-DIGEST-v2"), M07_DIGEST_VERIFIER_ROUTE_KEY)
        with self.assertRaises(TypeError):
            M07DigestVerifier(frozen=True)  # 裸 frozen 开关已删，注册即真核验
        # 手构 workshop 正向不得冒充阶段2 M05/B2 资产。
        self.assertFalse(M07DigestVerifier().verify_payload_and_metadata(request=save_req).is_valid)
        req2, bundle2 = _gv2_request_and_bundle()
        result2 = evaluate_market_recognition_from_inputs(req2, bundle2).result
        assert result2 is not None
        save2 = build_m12_artifact_save_request(
            result=result2, m12_context=_make_m12_context(req2), request=req2
        )
        verdict = M07DigestVerifier().verify_payload_and_metadata(request=save2)
        self.assertTrue(verdict.is_valid, verdict.diagnostics)
        self.assertEqual(result2.content_digest, verdict.verified_digest)
        for tampered in (
            replace(save2, contract_version=CONTRACT_VERSION_DRAFT),
            replace(save2, target_scope_key="2"),
            replace(save2, content_digest="0" * 64),
        ):
            self.assertFalse(M07DigestVerifier().verify_payload_and_metadata(request=tampered).is_valid)

    def test_u_m07_13_golden_vectors_gv1_and_gv2_byte_exact_and_rerun_invariance(self) -> None:
        # GV-1 exact byte length, study_version, WS digest, and SHA-256
        req1, bundle1 = _gv1_request_and_bundle(run_id="gv1-run-a", cutoff_at=CUTOFF_SH)
        ws_dig = compute_workshop_scope_content_digest(
            trade_date=req1.trade_date, target_scope_ref=req1.target_scope_ref
        )
        self.assertEqual(GV1_WS_DIGEST, ws_dig)
        out1 = evaluate_market_recognition_from_inputs(req1, bundle1)
        assert out1.result is not None
        pre1 = canonical_digest_preimage(out1.result)
        shape1 = json.loads(pre1)
        self.assertEqual(29, len(shape1))
        self.assertIn("b2_market_grade", shape1)
        self.assertIsNone(shape1["b2_market_grade"])  # workshop 不接 B2，显式 None
        self.assertEqual("M07-DIGEST-v2", out1.result.digest_schema_version)
        self.assertEqual(THETA_COV_LO_HI_SENTINEL, out1.result.resolved_scope.theta_cov_applied)
        self.assertNotEqual(GV1_V1_SHA256, out1.result.content_digest)
        self.assertEqual(GV1_STUDY_VERSION, out1.result.study_version)
        self.assertEqual(GV1_BYTES, len(pre1))
        self.assertEqual(GV1_SHA256, out1.result.content_digest)
        self.assertEqual(GV1_SHA256, compute_content_digest(out1.result))

        # Rerun with UTC cutoff_at, different run_id, and overwritten publish_eligibility=NOT_PUBLISHED
        req1_utc, bundle1_utc = _gv1_request_and_bundle(run_id="gv1-run-b-utc", cutoff_at=CUTOFF_UTC)
        out1_utc = evaluate_market_recognition_from_inputs(req1_utc, bundle1_utc)
        assert out1_utc.result is not None
        self.assertEqual(GV1_STUDY_VERSION, out1_utc.result.study_version)
        self.assertEqual(GV1_SHA256, out1_utc.result.content_digest)
        overwritten = replace(out1_utc.result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        self.assertEqual(GV1_SHA256, compute_content_digest(overwritten))

        # GV-2 exact byte length, study_version, and SHA-256
        req2, bundle2 = _gv2_request_and_bundle(run_id="gv2-run-a", cutoff_at=CUTOFF_SH)
        out2 = evaluate_market_recognition_from_inputs(req2, bundle2)
        assert out2.result is not None
        pre2 = canonical_digest_preimage(out2.result)
        shape2 = json.loads(pre2)
        self.assertEqual(29, len(shape2))
        self.assertTrue(shape2["b2_market_grade"]["local_only"])
        self.assertEqual("M07-DIGEST-v2", out2.result.digest_schema_version)
        self.assertEqual(THETA_COV_LO_HI_SENTINEL, out2.result.resolved_scope.theta_cov_applied)
        self.assertNotEqual(GV2_V1_SHA256, out2.result.content_digest)
        self.assertNotEqual(GV2_V1_STUDY_VERSION, out2.result.study_version)
        self.assertNotEqual(GV2_PRE_H01_STUDY_VERSION, out2.result.study_version)
        self.assertNotEqual(GV2_PRE_H01_SHA256, out2.result.content_digest)
        self.assertEqual(GV2_STUDY_VERSION, out2.result.study_version)
        self.assertEqual(GV2_BYTES, len(pre2))
        self.assertEqual(GV2_SHA256, out2.result.content_digest)
        self.assertEqual(GV2_SHA256, compute_content_digest(out2.result))

        # Rerun GV-2 in UTC with different run_id
        req2_utc, bundle2_utc = _gv2_request_and_bundle(run_id="gv2-run-b-utc", cutoff_at=CUTOFF_UTC)
        out2_utc = evaluate_market_recognition_from_inputs(req2_utc, bundle2_utc)
        assert out2_utc.result is not None
        self.assertEqual(GV2_STUDY_VERSION, out2_utc.result.study_version)
        self.assertEqual(GV2_SHA256, out2_utc.result.content_digest)

    def test_u_m07_14_m08_market_result_view_19_field_projection(self) -> None:
        # Verify exact 19 fields on M07MarketResultView
        from core.contracts.m07 import M07MarketResultView

        self.assertEqual(19, len(fields(M07MarketResultView)))

        # GV-1 (S1, NOT_EVALUABLE, WITHHELD, conflict=False)
        out1 = evaluate_market_recognition_from_inputs(*_gv1_request_and_bundle())
        assert out1.result is not None
        v1 = project_to_m08_market_result_view(
            out1.result, save_status=SaveStatus.SAVED, pinned_version_ref="m12:m07:gv1"
        )
        self.assertEqual(ScopeCoverageState.FULL_COVERED, v1.scope_coverage_state)
        self.assertIs(v1.has_internal_scope_conflict, False)
        self.assertEqual(PublishEligibility.WITHHELD, v1.publish_eligibility)

        # GV-2 (S2, UNKNOWN, WITHHELD, conflict=False, local refs populated)
        out2 = evaluate_market_recognition_from_inputs(*_gv2_request_and_bundle())
        assert out2.result is not None
        v2 = project_to_m08_market_result_view(
            out2.result, save_status=SaveStatus.SAVED, pinned_version_ref="m12:m07:gv2"
        )
        self.assertEqual(ScopeCoverageState.LOCAL_REP_ONLY, v2.scope_coverage_state)
        self.assertIs(v2.has_internal_scope_conflict, False)
        self.assertEqual((f"{GV2_STUDY_VERSION}:local_rep:1",), v2.local_representative_diagnostic_refs)

        # S4a (UNRESOLVED_OR_CONFLICT, conflict=False)
        req_m05, bundle_m05 = _gv2_request_and_bundle()
        out_s4a = evaluate_market_recognition_from_inputs(
            req_m05,
            replace(
                bundle_m05,
                m04_official_scope_view=replace(
                    bundle_m05.m04_official_scope_view,  # type: ignore[arg-type]
                    artifact_status=ArtifactStatus.UNKNOWN,
                    verified_root_stock_map=(),
                ),
            ),
        )
        assert out_s4a.result is not None
        v_s4a = project_to_m08_market_result_view(
            out_s4a.result, save_status=SaveStatus.SAVED, pinned_version_ref="m12:m07:s4a"
        )
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, v_s4a.scope_coverage_state)
        self.assertIs(v_s4a.has_internal_scope_conflict, False)

        # S4b (UNRESOLVED_OR_CONFLICT, conflict=True)
        out_s4b = evaluate_market_recognition_from_inputs(
            req_m05,
            replace(
                bundle_m05,
                m04_official_scope_view=replace(
                    bundle_m05.m04_official_scope_view,  # type: ignore[arg-type]
                    conflicted_root_ids=("2",),
                ),
            ),
        )
        assert out_s4b.result is not None
        v_s4b = project_to_m08_market_result_view(
            out_s4b.result, save_status=SaveStatus.SAVED, pinned_version_ref="m12:m07:s4b"
        )
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, v_s4b.scope_coverage_state)
        self.assertIs(v_s4b.has_internal_scope_conflict, True)

        # Stage A2 (conflict=None, never defaulted to False!)
        out_a2 = evaluate_market_recognition_from_inputs(
            replace(req_m05, read_semantics="STRICT_PIT"), bundle_m05
        )
        assert out_a2.result is not None
        v_a2 = project_to_m08_market_result_view(
            out_a2.result, save_status=SaveStatus.NOT_ATTEMPTED, pinned_version_ref=None
        )
        self.assertIsNone(v_a2.scope_coverage_state)
        self.assertIsNone(v_a2.has_internal_scope_conflict)

    def test_u_m07_15_workshop_credential_full_negative_matrix_and_f04_time_order(self) -> None:
        req, bundle = _gv1_request_and_bundle()
        secret = b"owner-secret-key-m07-test"
        verifier = HmacWorkshopCredentialVerifier(
            issuer_secrets={"owner-workshop-authority": secret}
        )

        # (a) Self-filled arbitrary non-empty string "authorized" rejected by real HMAC verifier
        ver_self = verifier.verify_workshop_scope_credential(
            credential_token="authorized",
            expected_principal_id="ws-analyst-01",
            expected_scope_id=req.target_scope_ref.scope_id,
            expected_scope_version=req.target_scope_ref.scope_version,
            expected_trade_date=req.trade_date,
            expected_scope_granularity=req.target_scope_ref.scope_granularity,
            expected_scope_content_digest=GV1_WS_DIGEST,
            evaluation_cutoff_at=req.cutoff_at,
        )
        out_a = evaluate_market_recognition_from_inputs(
            replace(
                req,
                target_scope_ref=replace(req.target_scope_ref, scope_source_credential="authorized"),
            ),
            replace(bundle, workshop_credential_result=ver_self),
        )
        assert out_a.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_a.result.artifact_status)
        self.assertIn("M07_WORKSHOP_CREDENTIAL_INVALID", {d.code for d in out_a.result.diagnostics})

        # (b) Untrusted issuer
        out_b = evaluate_market_recognition_from_inputs(
            req,
            replace(
                bundle,
                workshop_credential_result=WorkshopCredentialVerificationResult(
                    status=WorkshopCredentialVerifyStatus.UNTRUSTED_ISSUER
                ),
            ),
        )
        assert out_b.result is not None
        self.assertIn("M07_WORKSHOP_CREDENTIAL_INVALID", {d.code for d in out_b.result.diagnostics})

        # (c) Expired / not-yet-valid with valid time order issued_at <= not_before <= expires_at & issued_at <= cutoff_at
        claims_not_yet = _make_valid_ws_claims(
            req,
            issued_at=CUTOFF_SH - timedelta(hours=1),
            not_before=CUTOFF_SH + timedelta(minutes=10),
            expires_at=CUTOFF_SH + timedelta(hours=1),
        )
        claims_expired = _make_valid_ws_claims(
            req,
            issued_at=CUTOFF_SH - timedelta(hours=2),
            not_before=CUTOFF_SH - timedelta(hours=1),
            expires_at=CUTOFF_SH - timedelta(minutes=1),
        )
        for c_exp in (claims_not_yet, claims_expired):
            out_c = evaluate_market_recognition_from_inputs(
                req,
                replace(
                    bundle,
                    workshop_credential_result=WorkshopCredentialVerificationResult(
                        status=WorkshopCredentialVerifyStatus.VALID,
                        claims=c_exp,
                    ),
                ),
            )
            assert out_c.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_c.result.artifact_status)
            self.assertIn("M07_WORKSHOP_CREDENTIAL_EXPIRED", {d.code for d in out_c.result.diagnostics})

        # (d) Revoked
        out_d = evaluate_market_recognition_from_inputs(
            req,
            replace(
                bundle,
                workshop_credential_result=WorkshopCredentialVerificationResult(
                    status=WorkshopCredentialVerifyStatus.VALID,
                    claims=_make_valid_ws_claims(req, revoked=True),
                ),
            ),
        )
        assert out_d.result is not None
        self.assertIn("M07_WORKSHOP_CREDENTIAL_REVOKED", {d.code for d in out_d.result.diagnostics})

        # (e) Binding mismatch (tampered scope content digest or principal)
        for bad_claims in (
            _make_valid_ws_claims(req, principal_id="other-principal"),
            _make_valid_ws_claims(req, scope_digest_override="f" * 64),
        ):
            out_e = evaluate_market_recognition_from_inputs(
                req,
                replace(
                    bundle,
                    workshop_credential_result=WorkshopCredentialVerificationResult(
                        status=WorkshopCredentialVerifyStatus.VALID,
                        claims=bad_claims,
                    ),
                ),
            )
            assert out_e.result is not None
            self.assertIn(
                "M07_WORKSHOP_CREDENTIAL_BINDING_MISMATCH",
                {d.code for d in out_e.result.diagnostics},
            )

        # (f) Permission denied (missing required permission or carrying formal write/CMD permission)
        for bad_perms in (
            frozenset({"OTHER.PERM"}),
            frozenset({WORKSHOP_REQUIRED_PERMISSION, "M12.CMD.REGISTRY_WRITE"}),
        ):
            out_f = evaluate_market_recognition_from_inputs(
                req,
                replace(
                    bundle,
                    workshop_credential_result=WorkshopCredentialVerificationResult(
                        status=WorkshopCredentialVerifyStatus.VALID,
                        claims=_make_valid_ws_claims(req, permissions=bad_perms),
                    ),
                ),
            )
            assert out_f.result is not None
            self.assertIn(
                "M07_WORKSHOP_CREDENTIAL_PERMISSION_DENIED",
                {d.code for d in out_f.result.diagnostics},
            )

        # (g) Verifier unavailable / missing principal / exception (including on legal empty basket -> A2 BLOCKED, NOT A3!)
        req_empty = replace(
            req,
            target_scope_ref=replace(req.target_scope_ref, explicit_stock_ids=()),
        )
        for bad_bundle in (
            replace(bundle, workshop_verifier_available=False),
            replace(bundle, verified_caller_principal_id=None),
            replace(bundle, workshop_credential_exception="kms timeout"),
            replace(
                bundle,
                workshop_credential_result=WorkshopCredentialVerificationResult(
                    status=WorkshopCredentialVerifyStatus.VERIFIER_UNAVAILABLE
                ),
            ),
        ):
            out_g = evaluate_market_recognition_from_inputs(req_empty, bad_bundle)
            assert out_g.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_g.result.artifact_status)
            self.assertIsNone(out_g.result.scope_coverage_state)
            self.assertIn(
                "M07_WORKSHOP_CREDENTIAL_VERIFIER_UNAVAILABLE",
                {d.code for d in out_g.result.diagnostics},
            )

        # (h) F-04 Time-order violations: (h1) future issued_at > cutoff_at even when nbf <= cutoff <= exp;
        #     (h2) issued_at > not_before; (h3) not_before > expires_at or naive timestamp
        f04_claims = [
            # h1: future issuance issued_at > cutoff_at while nbf <= cutoff_at <= expires_at
            _make_valid_ws_claims(
                req,
                issued_at=CUTOFF_SH + timedelta(minutes=5),
                not_before=CUTOFF_SH - timedelta(minutes=5),
                expires_at=CUTOFF_SH + timedelta(hours=1),
            ),
            # h2: not_before < issued_at <= cutoff_at <= expires_at
            _make_valid_ws_claims(
                req,
                issued_at=CUTOFF_SH - timedelta(minutes=5),
                not_before=CUTOFF_SH - timedelta(minutes=10),
                expires_at=CUTOFF_SH + timedelta(hours=1),
            ),
            # h3a: not_before > expires_at
            _make_valid_ws_claims(
                req,
                issued_at=CUTOFF_SH - timedelta(hours=2),
                not_before=CUTOFF_SH + timedelta(hours=2),
                expires_at=CUTOFF_SH + timedelta(hours=1),
            ),
            # h3b: naive issued_at
            _make_valid_ws_claims(
                req,
                issued_at=datetime(2026, 12, 3, 15, 0, 0),
                not_before=CUTOFF_SH - timedelta(minutes=10),
                expires_at=CUTOFF_SH + timedelta(hours=1),
            ),
        ]
        for fc in f04_claims:
            out_h = evaluate_market_recognition_from_inputs(
                req,
                replace(
                    bundle,
                    workshop_credential_result=WorkshopCredentialVerificationResult(
                        status=WorkshopCredentialVerifyStatus.VALID,
                        claims=fc,
                    ),
                ),
            )
            assert out_h.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_h.result.artifact_status)
            self.assertIsNone(out_h.result.scope_coverage_state)
            self.assertIsNone(out_h.result.has_internal_scope_conflict)
            self.assertIn(
                "M07_WORKSHOP_CREDENTIAL_TIME_ORDER_INVALID",
                {d.code for d in out_h.result.diagnostics},
            )

    def test_u_m07_16_live_existing_read_status_6_states_and_complete_guard(self) -> None:
        req_live = MarketRecognitionRunRequest(
            trade_date=DAY,
            cutoff_at=CUTOFF_SH,
            run_id="u16-live",
            purpose=PURPOSE,
            target_scope_ref=TargetScopeRef(
                scope_source_kind=ScopeSourceKind.M12_LIVE_EXISTING,
                scope_id="ml-001",
                scope_version="scope-v1",
                scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                mainline_id="ML-001",
                live_snapshot_version="m12:live:20261203:v1",
            ),
            persist_to_m12=False,
        )

        # (a) FAILED or exception -> A1a FAILED (result is None)
        out_a1 = evaluate_market_recognition_from_inputs(
            req_live, M07PureInputBundle(live_scope_read_exception="m12 down")
        )
        self.assertIsNone(out_a1.result)
        self.assertEqual(ArtifactStatus.FAILED, out_a1.job_status)

        out_a2 = evaluate_market_recognition_from_inputs(
            req_live,
            M07PureInputBundle(
                live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                    read_status=LiveScopeReadStatus.FAILED,
                    echoed_snapshot_version=None,
                    trade_date=DAY,
                    cutoff_at=None,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    mainline_id="ML-001",
                    scope_version=None,
                    scope_granularity=None,
                    representative_root_id=None,
                )
            ),
        )
        self.assertIsNone(out_a2.result)
        self.assertEqual(ArtifactStatus.FAILED, out_a2.job_status)

        # (b) BLOCKED -> A2 BLOCKED M07_LIVE_SCOPE_ADMISSION_DENIED
        out_b = evaluate_market_recognition_from_inputs(
            req_live,
            M07PureInputBundle(
                live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                    read_status=LiveScopeReadStatus.BLOCKED,
                    echoed_snapshot_version=None,
                    trade_date=DAY,
                    cutoff_at=None,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    mainline_id="ML-001",
                    scope_version=None,
                    scope_granularity=None,
                    representative_root_id=None,
                )
            ),
        )
        assert out_b.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_b.result.artifact_status)
        self.assertIn("M07_LIVE_SCOPE_ADMISSION_DENIED", {d.code for d in out_b.result.diagnostics})

        # (c)(d) Out-of-range PARTIAL / NOT_EVALUABLE / arbitrary string with pre-filled stocks -> A2 BLOCKED M07_LIVE_SCOPE_ILLEGAL_READ_STATUS
        for illegal_status in (ArtifactStatus.PARTIAL, ArtifactStatus.NOT_EVALUABLE, "PARTIAL", "BOGUS"):
            out_cd = evaluate_market_recognition_from_inputs(
                req_live,
                M07PureInputBundle(
                    live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                        read_status=illegal_status,  # type: ignore[arg-type]
                        echoed_snapshot_version="m12:live:20261203:v1",
                        trade_date=DAY,
                        cutoff_at=CUTOFF_SH,
                        read_semantics=READ_SEMANTICS_PHASE1A,
                        mainline_id="ML-001",
                        scope_version="scope-v1",
                        scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                        representative_root_id=None,
                        pinned_member_stock_ids=("600000.SH",),
                        is_verified_legal_empty=False,
                    )
                ),
            )
            assert out_cd.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_cd.result.artifact_status)
            self.assertIsNone(out_cd.result.scope_coverage_state)
            self.assertIn(
                "M07_LIVE_SCOPE_ILLEGAL_READ_STATUS",
                {d.code for d in out_cd.result.diagnostics},
            )

        # (e) UNKNOWN -> Stage B S4a (has_internal_scope_conflict=False)
        out_e = evaluate_market_recognition_from_inputs(
            req_live,
            M07PureInputBundle(
                live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                    read_status=LiveScopeReadStatus.UNKNOWN,
                    echoed_snapshot_version="m12:live:20261203:v1",
                    trade_date=DAY,
                    cutoff_at=CUTOFF_SH,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    mainline_id="ML-001",
                    scope_version=None,
                    scope_granularity=None,
                    representative_root_id=None,
                    is_verified_legal_empty=None,
                )
            ),
        )
        assert out_e.result is not None
        self.assertEqual(ScopeCoverageState.UNRESOLVED_OR_CONFLICT, out_e.result.scope_coverage_state)
        self.assertIs(out_e.result.has_internal_scope_conflict, False)
        self.assertIn("M07_LIVE_SCOPE_COVERAGE_UNKNOWN", {d.code for d in out_e.result.diagnostics})

        # (f) COMPLETE + is_verified_legal_empty=True -> A3 NOT_EVALUABLE
        out_f = evaluate_market_recognition_from_inputs(
            req_live,
            M07PureInputBundle(
                live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                    read_status=LiveScopeReadStatus.COMPLETE,
                    echoed_snapshot_version="m12:live:20261203:v1",
                    trade_date=DAY,
                    cutoff_at=CUTOFF_SH,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    mainline_id="ML-001",
                    scope_version="scope-v1",
                    scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                    representative_root_id=None,
                    pinned_member_stock_ids=None,
                    is_verified_legal_empty=True,
                )
            ),
        )
        assert out_f.result is not None
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_f.result.artifact_status)
        self.assertIn("M07_EMPTY_VERIFIED_SCOPE", {d.code for d in out_f.result.diagnostics})

        # (g) COMPLETE + is_verified_legal_empty=None OR contradictory True with members -> A2 BLOCKED
        for bad_snap in (
            LiveExistingScopeSnapshotView(
                read_status=LiveScopeReadStatus.COMPLETE,
                echoed_snapshot_version="m12:live:20261203:v1",
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                read_semantics=READ_SEMANTICS_PHASE1A,
                mainline_id="ML-001",
                scope_version="scope-v1",
                scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                representative_root_id=None,
                pinned_member_stock_ids=("600000.SH",),
                is_verified_legal_empty=None,
            ),
            LiveExistingScopeSnapshotView(
                read_status=LiveScopeReadStatus.COMPLETE,
                echoed_snapshot_version="m12:live:20261203:v1",
                trade_date=DAY,
                cutoff_at=CUTOFF_SH,
                read_semantics=READ_SEMANTICS_PHASE1A,
                mainline_id="ML-001",
                scope_version="scope-v1",
                scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                representative_root_id=None,
                pinned_member_stock_ids=("600000.SH",),
                is_verified_legal_empty=True,
            ),
        ):
            out_g = evaluate_market_recognition_from_inputs(
                req_live, M07PureInputBundle(live_scope_snapshot_view=bad_snap)
            )
            assert out_g.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_g.result.artifact_status)
            self.assertIn("M07_LIVE_SCOPE_ADMISSION_DENIED", {d.code for d in out_g.result.diagnostics})

        # (h) COMPLETE + is_verified_legal_empty=False full binding -> passes into calendar & Stage B
        out_h = evaluate_market_recognition_from_inputs(
            req_live,
            M07PureInputBundle(
                live_scope_snapshot_view=LiveExistingScopeSnapshotView(
                    read_status=LiveScopeReadStatus.COMPLETE,
                    echoed_snapshot_version="m12:live:20261203:v1",
                    trade_date=DAY,
                    cutoff_at=CUTOFF_SH,
                    read_semantics=READ_SEMANTICS_PHASE1A,
                    mainline_id="ML-001",
                    scope_version="scope-v1",
                    scope_granularity=ScopeGranularity.EXPLICIT_STOCK_BASKET,
                    representative_root_id=None,
                    pinned_member_stock_ids=("600000.SH",),
                    is_verified_legal_empty=False,
                ),
                calendar_result=_cal_open(),
                equity_daily_result=ReadResult(
                    rows=(_eq_row("600000.SH", "1.50", "100000000"),),
                    quality="OK",
                    source="stock_daily",
                    scope=Scope.ids("600000.SH"),
                ),
                equity_basic_result=ReadResult(rows=(), quality="OK", source="stock_daily_basic", scope=Scope.ids("600000.SH")),
                moneyflow_result=ReadResult(rows=(), quality="OK", source="stock_moneyflow_tushare", scope=Scope.ids("600000.SH")),
            ),
        )
        assert out_h.result is not None
        self.assertEqual(ScopeCoverageState.FULL_COVERED, out_h.result.scope_coverage_state)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_h.result.artifact_status)


if __name__ == "__main__":
    unittest.main()
