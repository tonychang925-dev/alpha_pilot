"""M12 Contract v0.1 层 1 纯逻辑验收：附表 A 138 态逐格 + 金向量 + 守卫。

零替身：无 mock/stub/fake repository，只测纯函数、守卫、DTO、金向量，
真实 frozen dataclass 进真实函数（M05 摘要走源模块真实 compute_content_digest）。

需真库、归层 2（tests/integration/test_m12_real_db.py）者不在此测：
T01(a) 首次保存+重查、T02 幂等/冲突落库、T08(a) 并行分支、T08(g)(h)
聚合可信边登记、T11(b) 凭据边界、T12-T15 真库截面/序列读取、T17(a)
供应中断后已存资产可读、T19 CW 双方案持久化、T20(g)(h) 可信投影登记
正反例、T21 真 PG 并发唯一约束、T22 GV-01 四步落库、预算门实测、
审计落库。层 1 对应覆盖其纯分类器/守卫/回执面。

M5 审计修复登记（2026-12-11）：服务级正反例补在层 2 真库文件（含
T01-T22 逐条覆盖/不能测登记表，见其文件头）；本文件只补纯面回归
（H1 注册表冻结、H2 种子恒阻断、H4、M1 SQL 结构、M2 预算码分离、
L1 139 类白名单）。H4 冲突注记：Contract L866 把
has_internal_scope_conflict 列入必备权威字段、L1101 定为 M07 S4 类
冲突，而冻结 M03/M05/M09/M10 载荷无此字段；现行实现按「带字段或
M07 缺失/None/非 bool 阻断，无字段非 M07 按不适用显式 False」，
本测试按现行实现断言并在此注记冲突，待裁是否改合同——不冒充合同
原文已一致。
"""

from __future__ import annotations

import inspect
import itertools
import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from core.contracts.m01 import Diagnostic
from tests.unit.snapshot_fixtures import snapshot_view
from core.contracts.m05 import (
    DIGEST_SCHEMA_VERSION as M05_SCHEMA,
    READ_SEMANTICS_PHASE1A,
    RULE_VERSION_DEFAULT as M05_RULE,
    AggregationEvidence,
    AppliedInclusionRecord,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    RawHotspotRef,
    UnmappedHotspotRecord,
)
from core.contracts.m12 import (
    ArtifactSaveRequest,
    ArtifactStatus,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    CausalVersionExpectation,
    DependencyHandoverVerdict,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    FormalHistorySnapshotEnvelope,
    FormalHistorySnapshotRequest,
    HandoverBindingExpectation,
    HandoverEdgeKind,
    HandoverEdgeRecord,
    HistoricalE1SeriesEnvelope,
    HistoricalE1SeriesReadRequest,
    HistoryDayRecordClass,
    HistorySeriesSelectMode,
    OperationChannel,
    OptionalEdgeFailPolicy,
    PinnedAssetReadRequest,
    PinnedAssetReadResult,
    PinnedHandoverVerifyRequest,
    PublishEligibility,
    Rs05SeriesExpectation,
    Rs05SnapshotExpectation,
    SaveHandoverReceipt,
    SaveStatus,
    SnapshotDomain,
    VerifiedCallerPrincipal,
    WholeNodeAggregationRequest,
    WritePortKind,
)
from engines.support_engine.m12_collaboration import (
    adjudicate_pinned_handover,
    adjudicate_rs05_handover,
    aggregate_edges,
    aggregation_request_guard,
    allocate_pinned_version_ref,
    apply_save_receipt_outer,
    check_pinned_binding,
    check_series_envelope,
    check_snapshot_envelope,
    classify_e1_record,
    classify_optional_edge,
    classify_pa,
    classify_receipt,
    classify_save_precondition,
    classify_save_store,
    default_digest_verifiers,
    determine_pinned_r_int,
    determine_snapshot_truth,
    gap_slice,
    not_attempted_outer,
    pinned_handover_auth_guard,
    project_e1_series,
    project_pinned_read,
    project_snapshot,
    read_pinned_auth_guard,
    read_pinned_request_guard,
    save_auth_guard,
    save_request_guard,
    series_auth_guard,
    series_request_guard,
    snapshot_auth_guard,
    snapshot_request_guard,
)
from engines.theme_engine.m05_hotspot_discovery import (
    canonical_digest_preimage as m05_preimage,
    compute_content_digest as m05_digest,
)

TZ = timezone(timedelta(hours=8))
DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 16, 0, tzinfo=TZ)
CMD_AT = "2026-12-02T16:00:00+08:00"  # T-1 CMD 生效时点 (JSONB 记录形状)
D_ORIG = "232c46e824282cafd502c51252d4f7fcfe9ca9b9df5d64efd165f47475a6fa3b"
D_MOD = "6389b63a8543f2e069e262a10063f179726b705fe5150e4311a1c8de2188159f"
D_M03 = "4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399"
V = DependencyHandoverVerdict
S, P = ArtifactStatus, PublishEligibility


def golden_m05():
    """照 tests/unit/test_m05_contract.py GV 构造抄（M12-GV-01 原件）。"""
    batch, source = "hot-20261203-01", "official_hotspot_rank"
    cand_1 = CandidateCluster(
        representative_root_id="1", member_root_ids=("1", "2"),
        aggregation_evidence=AggregationEvidence(
            raw_hotspot_refs=(RawHotspotRef("1", source, batch, "1", ("1",), (("1",),)),
                              RawHotspotRef("2", source, batch, "2", ("2",), (("2",),))),
            inclusion_rules_applied=(AppliedInclusionRecord("INC-001", "2", "1"),),
            analyst_merge_ref=None),
        identity_classification=IdentityClassification.FIRST_TIME, resolved_mainline_id=None,
        downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        member_identity_diagnostics=())
    cand_129 = CandidateCluster(
        representative_root_id="129", member_root_ids=("129",),
        aggregation_evidence=AggregationEvidence(
            raw_hotspot_refs=(RawHotspotRef("129", source, batch, "129", ("129",), (("129",),)),),
            inclusion_rules_applied=(), analyst_merge_ref=None),
        identity_classification=IdentityClassification.LIVE_EXISTING,
        resolved_mainline_id="ML-2026-001",
        downstream_dispatch_eligibility=DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
        member_identity_diagnostics=())
    return FixedCandidateSet(
        trade_date=DAY, cutoff_at=CUTOFF, run_id="run-1", rule_version=M05_RULE,
        candidate_set_version="m05-20261203-v1-70c297a6ab943dd8", parent_candidate_set_version=None,
        hotspot_batch_id=batch, directory_view=snapshot_view(),
        read_semantics=READ_SEMANTICS_PHASE1A, artifact_status=S.PARTIAL,
        digest_publish_eligibility=P.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=P.PUBLISHABLE_WITH_LIMITS, candidates=(cand_1, cand_129),
        unmapped_hotspots=(UnmappedHotspotRecord(
            raw_subject_key="999999", source=source, batch_id=batch, status=S.UNKNOWN,
            reason_code="M05_UNMAPPED_HOTSPOT", verified_l1_root_id=None, root_mapping_path=()),),
        content_digest=D_ORIG,
        diagnostics=(Diagnostic(code="M05_UNMAPPED_HOTSPOT", field="raw_subject_key",
                                key=("999999",), message="m04 returned UNKNOWN"),),
        digest_schema_version=M05_SCHEMA)


def principal(**over):
    base = dict(
        principal_id="M05", caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({"M05"}),
        allowed_artifact_kinds_by_module={"M05": frozenset({"FIXED_CANDIDATE_SET"})},
        allowed_read_asset_categories=frozenset(AssetCategory),
        allowed_plan_ids=frozenset({"P1"}),
        allowed_formal_history_domains=frozenset(SnapshotDomain),
        allowed_historical_e1_series=True)
    return VerifiedCallerPrincipal(**{**base, **over})


def context(p=None, **over):
    p = principal() if p is None else p
    base = dict(run_id="run-1", correlation_id="corr-1", verified_caller_principal=p,
                caller_id=p.principal_id if p else "M05",
                caller_kind=p.caller_kind if p else CallerKind.CORE_PRODUCER,
                execution_mode=p.execution_mode_bound if p else ExecutionMode.PRODUCTION_LOCAL,
                trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
                purpose="M12_TEST")
    return ExecutionContext(**{**base, **over})


def save_request(payload=None, ctx=None, **over):
    payload = golden_m05() if payload is None else payload
    base = dict(
        context=ctx or context(), operation_channel=OperationChannel.RW_SAVE,
        target_write_port=WritePortKind.RW, asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, producer_module="M05",
        artifact_kind="FIXED_CANDIDATE_SET", natural_version_key="m05-20261203-v1-70c297a6ab943dd8",
        subject_ref="market:m05_fixed_candidate_set", target_scope_key="MARKET_WIDE", trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
        contract_version="M05-v0.1.2", rule_version=M05_RULE, digest_schema_version=M05_SCHEMA,
        content_digest=payload.content_digest, artifact_status=S.PARTIAL,
        digest_publish_eligibility=P.PUBLISHABLE_WITH_LIMITS, payload_envelope=payload,
        evidence_refs=(EvidenceRef(
            evidence_id="ev-1", source_system="JYHF_OFFICIAL", source_original_id="hot-1",
            cutoff_at=CUTOFF, source_quality="OK", adapter_or_rule_version="a1",
            license_and_retention_class="INTERNAL", snapshot_or_stable_ref="snap-ev-1"),), upstream_pinned_refs=("rs05:REGISTRY_LIVE_IDENTITY:rs05-registry-live-20261203-dblive001-internal-v1",))
    return ArtifactSaveRequest(**{**base, **over})


REF = allocate_pinned_version_ref("CORE_AUTHORITATIVE", "M05", "FIXED_CANDIDATE_SET",
                                  "m05-20261203-v1-70c297a6ab943dd8")


def asset_row(**over):
    row = dict(asset_category="CORE_AUTHORITATIVE", authority_class="CORE_AUTHORITATIVE_RESEARCH",
               write_port="RW", producer_module="M05", artifact_kind="FIXED_CANDIDATE_SET",
               natural_version_key="m05-20261203-v1-70c297a6ab943dd8", pinned_version_ref=REF,
               subject_ref="market:m05_fixed_candidate_set", target_scope_key="MARKET_WIDE", trade_date=DAY, cutoff_at=CUTOFF,
               read_semantics="CURRENT_READ", contract_version="M05-v0.1.2",
               rule_version=M05_RULE, digest_schema_version=M05_SCHEMA, content_digest=D_ORIG,
               artifact_status="PARTIAL", digest_publish_eligibility="PUBLISHABLE_WITH_LIMITS",
               publish_eligibility="PUBLISHABLE_WITH_LIMITS", save_status="SAVED",
               persisted_at=CUTOFF, scope_version=None, parent_version_ref=None, plan_id=None,
               plan_version=None, scope_tag=None, upstream_pinned_refs=(), evidence_refs=(),
               limitations_and_open_disclosures=(), payload=golden_m05(), idempotency_meta={})
    return {**row, **over}


def read_request(ctx=None, **over):
    base = dict(context=ctx or context(), operation_channel=OperationChannel.READ_PINNED,
                pinned_version_ref=REF, expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
                expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                expected_producer_module="M05", expected_artifact_kind="FIXED_CANDIDATE_SET")
    return PinnedAssetReadRequest(**{**base, **over})


def snapshot_request(ctx=None, **over):
    base = dict(context=ctx or context(), operation_channel=OperationChannel.READ_RS05_SNAPSHOT,
                snapshot_domain=SnapshotDomain.PRIOR_ROLE_T_MINUS_1,
                snapshot_version="snap-20261203-v1", trade_date=DAY,
                expected_as_of_basis="T_MINUS_1_PRIOR_ANCHOR")
    return FormalHistorySnapshotRequest(**{**base, **over})


def snapshot_row(**over):
    row = dict(snapshot_domain="PRIOR_ROLE_T_MINUS_1", snapshot_version="snap-20261203-v1",
               trade_date=DAY, cutoff_at=CUTOFF, snapshot_as_of_basis="T_MINUS_1_PRIOR_ANCHOR",
               contains_same_day_t_cmd_changes=False, coverage_status="VERIFIED",
               is_verified_legal_empty=False, seed_provenance=None,
               records=({"record_source": "CMD_ROLE", "is_cmd_effective": True, "is_confirmed": True,
                         "cmd_applied_at": CMD_AT,
                         "mainline_id": "ML-1", "stock_id": "A", "role_kind": "FORMAL_LEADER"},),
               isolated_unconfirmed_candidates=(), candidate_channel_status=None)
    return {**row, **over}


def series_request(ctx=None, **over):
    base = dict(context=ctx or context(), operation_channel=OperationChannel.READ_RS05_SERIES,
                mainline_id="ML-1", window_start_date=date(2026, 12, 1), window_end_date=DAY,
                pinned_e1_refs_by_date=((DAY, "m12:e1-ref"),))
    return HistoricalE1SeriesReadRequest(**{**base, **over})


def edge(verdict, *, kind=HandoverEdgeKind.REQUIRED, policy=None, codes=(),
         artifact="KIND_X", upstream_status=None, upstream_pub=None, ne=None,
         ne_present=False):
    return HandoverEdgeRecord(
        edge_id=f"e-{artifact}-{verdict.value}-{kind.value}", issued_by_coordinator_id="c1",
        bound_consumer_node_id="NODE", bound_principal_id="M05", bound_correlation_id="corr-1",
        edge_kind=kind, opt_fail_policy=policy, source_channel="PINNED_ASSET",
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, producer_module="M05",
        artifact_kind=artifact, requested_ref=REF, echoed_ref=REF,
        upstream_content_digest=D_ORIG, read_status=S.COMPLETE,
        upstream_artifact_status=upstream_status, upstream_publish_eligibility=upstream_pub,
        upstream_has_coexisting_not_evaluable=ne, coexisting_ne_present=ne_present,
        consumption_cap_reasons=codes, verdict=verdict, reason_codes=codes)


class Test138States(unittest.TestCase):
    def test_save_15(self):
        count = 0
        self.assertEqual("SA0", classify_save_precondition(False)); count += 1
        receipt, pub, job = not_attempted_outer(S.PARTIAL, P.PUBLISHABLE_WITH_LIMITS)
        self.assertEqual((SaveStatus.NOT_ATTEMPTED, None, P.NOT_PUBLISHED, S.PARTIAL),
                         (receipt.save_status, receipt.pinned_version_ref, pub, job))
        self.assertEqual(P.WITHHELD, not_attempted_outer(S.UNKNOWN, P.WITHHELD)[1])
        self.assertEqual("SA1", classify_save_precondition(True, request_ok=False))
        self.assertEqual("SA1", classify_save_precondition(True, True, True, False)); count += 1
        self.assertEqual("SA2", classify_save_precondition(True, True, False)); count += 1
        for h, k, r in itertools.product(("HS1", "HS2"), ("KV1", "KV2", "KV3"), ("RC1", "RC2")):
            with self.subTest(h=h, k=k, r=r):
                got = classify_save_store(h, k, r, pinned_ref=REF, verified_digest=D_ORIG)
                count += 1
                if h == "HS1" and k in ("KV1", "KV2") and r == "RC1":
                    self.assertEqual((SaveStatus.SAVED, REF, D_ORIG, k == "KV2"),
                                     (got.save_status, got.pinned_version_ref,
                                      got.echoed_content_digest, got.idempotent_reused))
                else:
                    self.assertEqual((SaveStatus.SAVE_FAILED, None, None, False),
                                     (got.save_status, got.pinned_version_ref,
                                      got.echoed_content_digest, got.idempotent_reused))
                    self.assertEqual("M12_VERSION_CONFLICT" if h == "HS1" and k == "KV3"
                                     else "M12_STORE_IO_OR_TX_FAILED", got.error_code)
        self.assertEqual(15, count)

    def test_pinned_read_10(self):
        count = 0
        self.assertIsNotNone(read_pinned_request_guard(read_request(pinned_version_ref="latest")))
        count += 1
        no_perm = principal(allowed_read_asset_categories=frozenset())
        self.assertEqual("M12_PERMISSION_DENIED",
                         read_pinned_auth_guard(read_request(context(no_perm))).code); count += 1
        req, row = read_request(), asset_row()
        for h, ri in itertools.product(("HS1", "HS2"), ("RI1", "RI2", "RI3", "RI4")):
            with self.subTest(h=h, ri=ri):
                got = project_pinned_read(req, h, ri, row,
                                          "M12_ASSET_NOT_FOUND" if ri == "RI2" else None)
                count += 1
                if h == "HS2" or ri == "RI4":
                    self.assertEqual(S.FAILED, got.read_status); self.assertIsNone(got.payload_view)
                elif ri == "RI1":
                    self.assertEqual((S.COMPLETE, SaveStatus.SAVED, REF),
                                     (got.read_status, got.save_status, got.pinned_version_ref))
                    self.assertIsNotNone(got.descriptor); self.assertIsNotNone(got.payload_view)
                else:
                    self.assertEqual(S.BLOCKED, got.read_status); self.assertIsNone(got.payload_view)
        self.assertEqual(10, count)

    def test_snapshot_14(self):
        count = 0
        self.assertIsNotNone(snapshot_request_guard(snapshot_request(snapshot_version="*")))
        count += 1
        no_perm = principal(allowed_formal_history_domains=frozenset())
        self.assertIsNotNone(snapshot_auth_guard(snapshot_request(context(no_perm)))); count += 1
        req, row = snapshot_request(), snapshot_row()
        for h, st in itertools.product(("HS1", "HS2"),
                                       ("ST1", "ST2", "ST3", "ST4", "ST5", "ST6")):
            with self.subTest(h=h, st=st):
                got = project_snapshot(req, h, st, row, row["records"] if st == "ST1" else ())
                count += 1
                if h == "HS2" or st == "ST6":
                    self.assertEqual(S.FAILED, got.read_status)
                elif st in ("ST1", "ST2"):
                    self.assertEqual(S.COMPLETE, got.read_status)
                    self.assertEqual(st == "ST2", got.is_verified_legal_empty)
                    self.assertEqual("snap-20261203-v1", got.echoed_snapshot_version)
                elif st == "ST3":
                    self.assertEqual(S.UNKNOWN, got.read_status)
                    self.assertIsNone(got.is_verified_legal_empty); self.assertEqual((), got.records)
                else:
                    self.assertEqual(S.BLOCKED, got.read_status); self.assertEqual((), got.records)
                if got.read_status is not S.COMPLETE:
                    self.assertIsNone(got.is_verified_legal_empty)
        self.assertEqual(14, count)

    def test_series_18(self):
        count = 0
        self.assertEqual("M12_E1_SERIES_EXPLICIT_REF_INVALID",
                         series_request_guard(series_request(pinned_e1_refs_by_date=())).code)
        count += 1
        no_perm = principal(allowed_historical_e1_series=False)
        self.assertIsNotNone(series_auth_guard(series_request(context(no_perm)))); count += 1
        req = series_request()
        for h, mode, si in itertools.product(("HS1", "HS2"), ("SM1", "SM2"),
                                             ("SI1", "SI2", "SI3", "SI4")):
            with self.subTest(h=h, mode=mode, si=si):
                got = project_e1_series(req, h, mode, si, slices=(gap_slice(DAY),),
                                        conflict_dates=(DAY,))
                count += 1
                if h == "HS2":
                    self.assertEqual(S.FAILED, got.read_status)
                elif si == "SI1":
                    self.assertEqual(S.COMPLETE, got.read_status)
                elif si == "SI4" or (si == "SI2" and mode == "SM2"):
                    self.assertEqual(S.UNKNOWN, got.read_status)
                    self.assertEqual(si == "SI2", got.effective_version_conflict)
                    self.assertEqual((DAY,) if si == "SI2" else (),
                                     got.effective_version_conflict_dates)
                else:
                    self.assertEqual(S.BLOCKED, got.read_status); self.assertEqual((), got.slices)
        self.assertEqual(18, count)

    def test_pa_24_and_handover_48(self):
        expected_pa = {}
        for p in P:
            expected_pa[(S.FAILED, p)] = "PA1"; expected_pa[(S.BLOCKED, p)] = "PA2"
        for s in (S.NOT_EVALUABLE, S.UNKNOWN, S.PARTIAL, S.COMPLETE):
            expected_pa[(s, P.NOT_PUBLISHED)] = "PA3"
        expected_pa.update({
            (S.COMPLETE, P.WITHHELD): "PA4", (S.PARTIAL, P.WITHHELD): "PA4",
            (S.PARTIAL, P.PUBLISHABLE): "PA4", (S.UNKNOWN, P.PUBLISHABLE): "PA4",
            (S.NOT_EVALUABLE, P.PUBLISHABLE): "PA4",
            (S.NOT_EVALUABLE, P.PUBLISHABLE_WITH_LIMITS): "PA4",
            (S.NOT_EVALUABLE, P.WITHHELD): "PA5",
            (S.UNKNOWN, P.PUBLISHABLE_WITH_LIMITS): "PA6", (S.UNKNOWN, P.WITHHELD): "PA7",
            (S.COMPLETE, P.PUBLISHABLE): "PA8", (S.COMPLETE, P.PUBLISHABLE_WITH_LIMITS): "PA8",
            (S.PARTIAL, P.PUBLISHABLE_WITH_LIMITS): "PA8"})
        self.assertEqual(24, len(expected_pa))
        for (s, p), pa in expected_pa.items():
            with self.subTest(s=s, p=p):
                self.assertEqual(pa, classify_pa(s, p, has_internal_scope_conflict=False))
        count = 0
        for re_, bb, pa in itertools.product(("RE1", "RE2", "RE3"), ("BB1", "BB2"),
                                             tuple(f"PA{i}" for i in range(1, 9))):
            with self.subTest(re=re_, bb=bb, pa=pa):
                verdict, codes, ne = adjudicate_pinned_handover(re_, bb, pa)
                count += 1
                if re_ == "RE1" or (re_ == "RE3" and pa == "PA1"):
                    want = V.HANDOVER_PROPAGATE_FAILED
                elif re_ == "RE2" or bb == "BB2" or pa in ("PA2", "PA3", "PA4", "PA7"):
                    want = V.HANDOVER_REJECT_BLOCKED
                elif pa == "PA5":
                    want = V.HANDOVER_PASS_NOT_EVALUABLE
                elif pa == "PA6":
                    want = V.HANDOVER_ALLOW_OBSERVE_UNKNOWN
                else:
                    want = V.HANDOVER_ALLOW_DEFINITIVE
                self.assertEqual(want, verdict)
                self.assertEqual(re_ == "RE3" and bb == "BB1" and pa == "PA5", ne)
                if re_ == "RE3" and bb == "BB1" and pa == "PA3":
                    self.assertEqual(("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",), codes)
        self.assertEqual(48, count)

    def test_rs05_8(self):
        count = 0
        want = {(S.FAILED, "BE1"): V.HANDOVER_PROPAGATE_FAILED,
                (S.FAILED, "BE2"): V.HANDOVER_PROPAGATE_FAILED,
                (S.BLOCKED, "BE1"): V.HANDOVER_REJECT_BLOCKED,
                (S.BLOCKED, "BE2"): V.HANDOVER_REJECT_BLOCKED,
                (S.UNKNOWN, "BE2"): V.HANDOVER_REJECT_BLOCKED,
                (S.UNKNOWN, "BE1"): V.HANDOVER_ALLOW_OBSERVE_UNKNOWN,
                (S.COMPLETE, "BE2"): V.HANDOVER_REJECT_BLOCKED,
                (S.COMPLETE, "BE1"): V.HANDOVER_ALLOW_DEFINITIVE}
        for (status, be), verdict in want.items():
            with self.subTest(status=status, be=be):
                self.assertEqual(verdict, adjudicate_rs05_handover(status, be)[0]); count += 1
        self.assertEqual(8, count)

    def test_aggregate_25(self):
        opt = HandoverEdgeKind.OPTIONAL
        required = {
            "ER1": edge(V.HANDOVER_PROPAGATE_FAILED), "ER2": edge(V.HANDOVER_REJECT_BLOCKED),
            "ER3": edge(V.HANDOVER_ALLOW_OBSERVE_UNKNOWN),
            "ER4": edge(V.HANDOVER_PASS_NOT_EVALUABLE, ne_present=True),
            "ER5": edge(V.HANDOVER_ALLOW_DEFINITIVE)}
        optional = {
            "EO1": edge(V.HANDOVER_ALLOW_DEFINITIVE, kind=opt,
                        policy=OptionalEdgeFailPolicy.ISOLATE_NON_CORE_FIELD, artifact="O1"),
            "EO2": edge(V.HANDOVER_REJECT_BLOCKED, kind=opt,
                        policy=OptionalEdgeFailPolicy.ISOLATE_NON_CORE_FIELD, artifact="O2",
                        codes=("M12_ASSET_NOT_FOUND", "M12_HANDOVER_ECHO_OR_SAVE_INVALID")),
            "EO3": edge(V.HANDOVER_ALLOW_OBSERVE_UNKNOWN, kind=opt,
                        policy=OptionalEdgeFailPolicy.ISOLATE_NON_CORE_FIELD, artifact="O3"),
            "EO4": edge(V.HANDOVER_REJECT_BLOCKED, kind=opt,
                        policy=OptionalEdgeFailPolicy.ISOLATE_NON_CORE_FIELD, artifact="O4",
                        codes=("M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH",)),
            "EO5": edge(V.HANDOVER_PROPAGATE_FAILED, kind=opt,
                        policy=OptionalEdgeFailPolicy.PROPAGATE_READ_FAIL, artifact="O5")}
        base_caps = {"ER1": (S.FAILED, P.WITHHELD), "ER2": (S.BLOCKED, P.WITHHELD),
                     "ER3": (S.UNKNOWN, P.PUBLISHABLE_WITH_LIMITS),
                     "ER4": (S.NOT_EVALUABLE, P.WITHHELD), "ER5": (None, None)}
        count = 0
        for er, eo in itertools.product(required, optional):
            with self.subTest(er=er, eo=eo):
                got = aggregate_edges("NODE", (required[er],), (optional[eo],))
                count += 1
                self.assertEqual((S.FAILED, P.WITHHELD) if eo == "EO5" else base_caps[er],
                                 (got.recommended_node_status_cap, got.recommended_publish_cap))
                self.assertEqual(1, len(got.optional_slot_outcomes))
                # EO5 ISOLATE 不降级（同格另一 policy）
                if eo == "EO5":
                    iso = replace(optional[eo],
                                  opt_fail_policy=OptionalEdgeFailPolicy.ISOLATE_NON_CORE_FIELD)
                    got_iso = aggregate_edges("NODE", (required[er],), (iso,))
                    self.assertEqual(base_caps[er], (got_iso.recommended_node_status_cap,
                                                     got_iso.recommended_publish_cap))
                    self.assertEqual("OPT_ISOLATED_READ_FAILED",
                                     got_iso.optional_slot_outcomes[0][1])
        self.assertEqual(25, count)

    def test_total_138(self):
        self.assertEqual(138, 15 + 10 + 14 + 18 + 48 + 8 + 25)


class TestGoldenVectors(unittest.TestCase):
    def test_gv01(self):
        payload = golden_m05()
        self.assertEqual(2923, len(m05_preimage(payload)))
        self.assertEqual(D_ORIG, m05_digest(payload))
        registry = default_digest_verifiers()
        ok = registry.verify(save_request(payload))
        self.assertTrue(ok.is_valid); self.assertEqual(D_ORIG, ok.verified_digest)
        cand = replace(payload.candidates[1], resolved_mainline_id="ML-2026-999")
        tampered = replace(payload, candidates=(payload.candidates[0], cand))
        self.assertEqual(D_MOD, m05_digest(tampered))
        # 修改载荷沿用旧摘要：SA1 拒识，绝不误判幂等
        bad = registry.verify(save_request(tampered))
        self.assertFalse(bad.is_valid)
        self.assertEqual("M12_DIGEST_PAYLOAD_MISMATCH", bad.error_code)
        # M-01: 载荷-摘要自洽但版本非 B-2 内容派生，M12 独立复算拒识
        # （旧口径放行到落库 KV3；KV3 层 2 改由同键异上游引用覆盖）
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", registry.verify(
            save_request(replace(tampered, content_digest=D_MOD))).error_code)
        arbitrary = replace(payload, candidate_set_version="arbitrary-r1")
        arbitrary = replace(arbitrary, content_digest=m05_digest(arbitrary))
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", registry.verify(
            save_request(arbitrary, natural_version_key="arbitrary-r1")).error_code)
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", registry.verify(
            save_request(payload, natural_version_key="arbitrary-r1")).error_code)
        # 归属错配 / 未冻结 / NOT_PUBLISHED / 精确类型
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH",
                         registry.verify(save_request(payload, rule_version="X")).error_code)
        self.assertEqual("M12_DIGEST_VERIFIER_UNFROZEN", registry.verify(save_request(
            payload, producer_module="M02", digest_schema_version="M02-DIGEST-v2")).error_code)
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", registry.verify(save_request(
            payload, digest_publish_eligibility=P.NOT_PUBLISHED)).error_code)
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH",
                         registry.verify(save_request(payload, payload_envelope={"x": 1})).error_code)
        self.assertEqual({
            ("M03", "M03-DIGEST-v1", "M03_OBJECT_RESULT"),
            ("M03", "M03-DIGEST-v2", "M03_OBJECT_RESULT"),
            ("M11", "M11-DIGEST-v1", "INDEPENDENT_TWO_BOARD_OBSERVATION"),
            ("M05", "M05-DIGEST-v2", None),
            ("M08", "M08-DIGEST-v1", "MAINLINE_ESTABLISHMENT_ADJUDICATION"),
            ("M09", "M09-DIGEST-v1", "E1_SINGLE_CYCLE"),
            ("M09", "M09-DIGEST-v1", "E3_FADE_R1"),
            ("M09", "M09-DIGEST-v1", "E4_FADE_R2"),
            ("M10", "M10-DIGEST-v1", "E1_PRE_CYCLE_ROLE_FACTS"),
            ("M11", "M11-DIGEST-v1", "E1_MAINLINE_POOL_ADMISSION"),
            ("M11", "M11-DIGEST-v1", "E3_POOL_LIFECYCLE_STUDY"),
            ("M02", "M02-DIGEST-v2", "MARKET_ENVIRONMENT_COMPOSITE"),
            ("M02", "M02-EQUITY-ANCHOR-DIGEST-v1", "EQUITY_DAILY_ANCHOR_SNAPSHOT"),
            ("M04", "M04-DIGEST-v2", "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST"),
            ("M04", "M04-DIGEST-v2", "OFFICIAL_ROOT_FUNDING_SCOPE"),
            ("M04", "M04-DIGEST-v2", "JYHF_EVENT_EVIDENCE"),
            ("M04", "M04-DIGEST-v2", "JIUYAN_EVENT_EVIDENCE"),
            ("M04", "M04-DIGEST-v2", "JIUYAN_INDUSTRY_LOGIC_EVIDENCE"),
            ("M06", "M06-DIGEST-v1", "INDUSTRY_LOGIC_EVALUATION"),
            ("M06", "M06-RESEARCH-DIGEST-v1", "INDUSTRY_LOGIC_RESEARCH_EVALUATION"),
            ("M07", "M07-DIGEST-v2", "MARKET_RECOGNITION_RESULT"),
            ("M14", "M14-DIGEST-v1", "AP_R26_POST_MARKET_RESULT_SET"),
            ("M13", "M13-DIGEST-v1", "M13_REPORT_DRAFT"),
        }, set(registry.registered_routes()))  # 阶段5a加M03 v2与M11精确路由、M03 v1精确kind；批准/发布未注册

    def test_gv02_receipt_complement(self):
        self.assertEqual(64, len(D_M03))
        good = SaveHandoverReceipt(SaveStatus.SAVED, REF, D_M03, persisted_at=CUTOFF.astimezone(timezone.utc))
        self.assertEqual("RC1", classify_receipt(good, D_M03))
        bad_receipts = [None, SaveHandoverReceipt(SaveStatus.SAVE_FAILED, None, None),
                        SaveHandoverReceipt(SaveStatus.NOT_ATTEMPTED, None, None),
                        SaveHandoverReceipt(SaveStatus.SAVED, "   ", D_M03),
                        SaveHandoverReceipt(SaveStatus.SAVED, REF, "0" * 64),
                        SaveHandoverReceipt(SaveStatus.SAVED, REF, None),
                        SaveHandoverReceipt(SaveStatus.SAVED, None, D_M03)]
        for bad in bad_receipts:
            with self.subTest(bad=bad):
                self.assertEqual("RC2", classify_receipt(bad, D_M03))
                normalized, pub, job = apply_save_receipt_outer(
                    bad, D_M03, S.COMPLETE, P.PUBLISHABLE)
                self.assertEqual((SaveStatus.SAVE_FAILED, None, None, P.NOT_PUBLISHED, S.FAILED),
                                 (normalized.save_status, normalized.pinned_version_ref,
                                  normalized.echoed_content_digest, pub, job))
        # 原始错配摘要仅留 diagnostics 取证
        normalized, _, _ = apply_save_receipt_outer(bad_receipts[4], D_M03, S.COMPLETE, P.PUBLISHABLE)
        self.assertIn("0" * 64, normalized.diagnostics[-1].message)


class TestGuardsAndCases(unittest.TestCase):
    def test_request_guards(self):
        for ref in ("", "   ", "latest", "LATEST", " current ", "*", "HEAD"):
            self.assertEqual("M12_IMPLICIT_LATEST_FORBIDDEN",
                             read_pinned_request_guard(read_request(pinned_version_ref=ref)).code)
        naive = context(cutoff_at=datetime(2026, 12, 3, 16, 0))
        self.assertEqual("M12_INVALID_CUTOFF", read_pinned_request_guard(read_request(naive)).code)
        for semantics in ("STRICT_PIT", "PIT_VERIFIED", ""):
            self.assertEqual("M12_INVALID_READ_SEMANTICS", read_pinned_request_guard(
                read_request(context(read_semantics=semantics))).code)
        self.assertEqual("M12_RAW_SQL_FORBIDDEN", read_pinned_request_guard(
            read_request(pinned_version_ref="SELECT * FROM assets")).code)
        self.assertEqual("M12_INVALID_EXECUTION_CONTEXT", series_request_guard(
            series_request(window_end_date=date(2026, 12, 4))).code)
        dup = ((DAY, "r1"), (DAY, "r2"))
        self.assertEqual("M12_E1_SERIES_EXPLICIT_REF_INVALID",
                         series_request_guard(series_request(pinned_e1_refs_by_date=dup)).code)
        self.assertIsNone(series_request_guard(series_request(pinned_e1_refs_by_date=None)))
        self.assertIsNone(save_request_guard(save_request()))

    def test_auth_matrix_and_impersonation(self):
        self.assertIsNone(save_auth_guard(save_request()))
        m14 = principal(principal_id="M14", caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
                        allowed_write_ports=frozenset({WritePortKind.CW}),
                        allowed_producer_modules=frozenset({"M14"}),
                        allowed_artifact_kinds_by_module={"M14": frozenset({"PLAN"})})
        self.assertEqual("M12_PERMISSION_DENIED",
                         save_auth_guard(save_request(ctx=context(m14))).code)  # M14 写 RW
        # 自声明冒充：真实 M14 自填 CORE/M05
        fake_ctx = context(m14, caller_id="M05", caller_kind=CallerKind.CORE_PRODUCER)
        self.assertEqual("M12_PERMISSION_DENIED", save_auth_guard(save_request(ctx=fake_ctx)).code)
        for kind in (CallerKind.TEMP_EXPLORER, CallerKind.AUTHORIZED_READER):
            bad = principal(caller_kind=kind)  # 非法配给 {RW}
            self.assertEqual("M12_PERMISSION_DENIED",
                             save_auth_guard(save_request(ctx=context(bad))).code)
        readonly = principal(execution_mode_bound=ExecutionMode.READONLY_REPLAY,
                             allowed_write_ports=frozenset())
        self.assertEqual("M12_READONLY_MODE_WRITE_DENIED",
                         save_auth_guard(save_request(ctx=context(readonly))).code)
        readonly_bad = principal(execution_mode_bound=ExecutionMode.A04_FILE_VERIFICATION)
        self.assertEqual("M12_PERMISSION_DENIED",
                         save_auth_guard(save_request(ctx=context(readonly_bad))).code)
        missing = context(verified_caller_principal=None)
        self.assertEqual("M12_PERMISSION_DENIED", save_auth_guard(save_request(ctx=missing)).code)
        self.assertEqual("M12_FORMAL_CMD_BOUNDARY_VIOLATION", save_auth_guard(
            save_request(contains_formal_state_mutation_intent=True)).code)
        self.assertEqual("M12_PERMISSION_DENIED",
                         save_auth_guard(save_request(artifact_kind="OTHER")).code)
        # CW 跨方案读
        cw = read_request(expected_asset_category=AssetCategory.APPLICATION_WORKSHOP,
                          expected_authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
                          expected_plan_id="P2", expected_plan_version="v1")
        self.assertEqual("M12_PERMISSION_DENIED", read_pinned_auth_guard(cw).code)
        non_cw_plan = read_request(expected_plan_id="P1", expected_plan_version="v1")
        self.assertEqual("M12_INVALID_EXECUTION_CONTEXT", read_pinned_auth_guard(non_cw_plan).code)

    def test_ap_r50_non_downgradable(self):
        for kind, ports in ((CallerKind.AI_OPINION_AGENT, frozenset({WritePortKind.OP})),
                            (CallerKind.TEMP_EXPLORER, frozenset())):
            p = principal(principal_id="AI1", caller_kind=kind, allowed_write_ports=ports)
            for guard, req in ((read_pinned_auth_guard, read_request(context(p))),
                               (snapshot_auth_guard, snapshot_request(context(p))),
                               (series_auth_guard, series_request(context(p)))):
                self.assertEqual("M12_ON_DEMAND_PORT_CLOSED", guard(req).code)  # 自填 False 不降级
            authorized = replace(p, on_demand_ap_r50_authorized=True)
            self.assertIsNone(read_pinned_auth_guard(read_request(context(authorized))))
        self.assertEqual("M12_BYPASS_M01_FORBIDDEN", read_pinned_auth_guard(
            read_request(is_on_demand_external_or_ai_query=True)).code)
        reader = principal(principal_id="R1", caller_kind=CallerKind.AUTHORIZED_READER,
                           allowed_write_ports=frozenset())
        self.assertEqual("M12_ON_DEMAND_PORT_CLOSED", read_pinned_auth_guard(read_request(
            context(reader), is_on_demand_external_or_ai_query=True)).code)

    def test_pinned_truth_and_snapshot_truth(self):
        req = read_request()
        self.assertEqual("RI1", determine_pinned_r_int(req, asset_row())[0])
        self.assertEqual(("RI2", "M12_ASSET_NOT_FOUND"), determine_pinned_r_int(req, None)[:2])
        cw_row = asset_row(asset_category="APPLICATION_WORKSHOP")
        self.assertEqual("M12_ASSET_CLASS_OR_PLAN_MISMATCH",
                         determine_pinned_r_int(req, cw_row)[1])
        for field in ("save_status", "publish_eligibility", "content_digest", "cutoff_at"):
            ri, code, diags = determine_pinned_r_int(req, asset_row(**{field: None}))
            self.assertEqual(("RI3", "M12_MISSING_REQUIRED_AUTH_META"), (ri, code))
            self.assertTrue(any(field in (d.field or "") for d in diags))
        sreq = snapshot_request()
        self.assertEqual("ST1", determine_snapshot_truth(sreq, snapshot_row())[0])
        self.assertEqual("ST2", determine_snapshot_truth(sreq, snapshot_row(
            records=(), is_verified_legal_empty=True))[0])
        self.assertEqual("ST3", determine_snapshot_truth(
            sreq, snapshot_row(coverage_status="UNKNOWN"))[0])
        self.assertEqual(("ST4", "M12_SEED_UNVERIFIED_OR_UNAPPROVED"),
                         determine_snapshot_truth(sreq, snapshot_row(
                             seed_provenance="R_A3_20261204_FROZEN_SEED"))[:2])
        # H2：种子授权开关已删，同一行再判恒 ST4（无任何入参可放行）
        self.assertEqual("ST4", determine_snapshot_truth(
            sreq, snapshot_row(seed_provenance="R_A3_20261204_FROZEN_SEED"))[0])
        self.assertEqual("ST5", determine_snapshot_truth(sreq, None)[0])
        leader = snapshot_row()["records"][0]
        cases = [snapshot_row(contains_same_day_t_cmd_changes=True),
                 snapshot_row(contains_same_day_t_cmd_changes=None),
                 snapshot_row(records=(leader, {**leader, "stock_id": "B"})),
                 snapshot_row(records=({**leader, "record_source": "LEGACY_CSV"},)),
                 snapshot_row(records=({**leader, "is_cmd_effective": False},)),
                 snapshot_row(snapshot_as_of_basis="OTHER")]
        for row in cases:
            self.assertEqual("ST5", determine_snapshot_truth(sreq, row)[0])
        filtered = determine_snapshot_truth(
            snapshot_request(mainline_id_filter="ML-OTHER"), snapshot_row())
        # H4: 过滤后为空不升 ST2 (持久化 False), 仍 ST1 空过滤集
        self.assertEqual(("ST1", ()), (filtered[0], filtered[2]))

    def test_evidence_and_e1_class(self):
        registry = default_digest_verifiers()
        ref = save_request().evidence_refs[0]
        no_note = replace(ref, snapshot_or_stable_ref=None)
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH",
                         registry.verify(save_request(evidence_refs=(no_note,))).error_code)
        noted = replace(no_note, verification_limit_note="许可限制，哈希仅字节校验",
                        content_hash="ab" * 32)
        self.assertTrue(registry.verify(save_request(evidence_refs=(noted,))).is_valid)
        self.assertEqual(HistoryDayRecordClass.ELIGIBLE_VALID_E1,
                         classify_e1_record("PARTIAL", "PUBLISHABLE_WITH_LIMITS"))
        for status, pub in (("FAILED", "WITHHELD"), ("UNKNOWN", "PUBLISHABLE_WITH_LIMITS"),
                            ("NOT_EVALUABLE", "WITHHELD"), ("COMPLETE", "WITHHELD")):
            self.assertEqual(HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT,
                             classify_e1_record(status, pub))

    def test_pa_guards_h8_and_binding(self):
        self.assertEqual("PA4", classify_pa(S.COMPLETE, P.PUBLISHABLE,
                                            has_internal_scope_conflict=True))
        self.assertEqual("PA4", classify_pa(S.UNKNOWN, P.PUBLISHABLE_WITH_LIMITS,
                                            has_internal_scope_conflict=False,
                                            upstream_has_coexisting_not_evaluable=True))
        self.assertEqual("PA4", classify_pa(S.COMPLETE, P.PUBLISHABLE, require_ne_flag=True,
                                            has_internal_scope_conflict=False,
                                            upstream_has_coexisting_not_evaluable=None))
        self.assertEqual("PA4", classify_pa(S.COMPLETE, P.PUBLISHABLE, require_ne_flag=True,
                                            has_internal_scope_conflict=False,
                                            upstream_has_coexisting_not_evaluable=1))
        self.assertEqual("PA6", classify_pa(S.UNKNOWN, P.PUBLISHABLE_WITH_LIMITS,
                                            has_internal_scope_conflict=False,
                                            require_ne_flag=True,
                                            upstream_has_coexisting_not_evaluable=False))
        allowed = adjudicate_pinned_handover(
            "RE3", "BB1", "PA7", upstream_has_coexisting_not_evaluable=True,
            principal_allows_ne_observe=True, consumer_allows_ne_observe=True)
        self.assertEqual((V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP, True),
                         (allowed[0], allowed[2]))
        for kwargs in (dict(upstream_has_coexisting_not_evaluable=False,
                            principal_allows_ne_observe=True, consumer_allows_ne_observe=True),
                       dict(upstream_has_coexisting_not_evaluable=None,
                            principal_allows_ne_observe=True, consumer_allows_ne_observe=True),
                       dict(upstream_has_coexisting_not_evaluable=True,
                            principal_allows_ne_observe=True, consumer_allows_ne_observe=False)):
            self.assertEqual(V.HANDOVER_REJECT_BLOCKED,
                             adjudicate_pinned_handover("RE3", "BB1", "PA7", **kwargs)[0])
        # H8 请求自填反例（AUTH_GUARD）
        binding = HandoverBindingExpectation(
            AssetCategory.CORE_AUTHORITATIVE, AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            "M05", "FIXED_CANDIDATE_SET", consumer_allows_coexisting_ne_withheld_observe=True)
        blocked = PinnedAssetReadResult(S.BLOCKED, None, None, None, None, None, None)
        req = PinnedHandoverVerifyRequest(context(), OperationChannel.VERIFY_HANDOVER, "NODE",
                                          HandoverEdgeKind.REQUIRED, None, REF, blocked, binding)
        self.assertEqual("M12_PERMISSION_DENIED", pinned_handover_auth_guard(req).code)
        # 绑定：scope/日期/cutoff 偏序/因果缺失
        result = project_pinned_read(read_request(), "HS1", "RI1", asset_row())
        plain = replace(binding, consumer_allows_coexisting_ne_withheld_observe=False)
        self.assertEqual("BB1", check_pinned_binding(result, plain, context())[0])
        for bad in (replace(plain, expected_scope_version="s2"),
                    replace(plain, expected_trade_date=date(2026, 12, 2)),
                    replace(plain, expected_member_root_ids=("1",)),
                    replace(plain, causal_expectations=(
                        CausalVersionExpectation("consumed_rc08a_pinned_version_ref", "V2"),))):
            self.assertEqual("BB2", check_pinned_binding(result, bad, context())[0])
        early = context(cutoff_at=CUTOFF - timedelta(hours=1))
        self.assertEqual("BB2", check_pinned_binding(result, plain, early)[0])

    def test_envelope_binding(self):
        env = FormalHistorySnapshotEnvelope(
            S.COMPLETE, SnapshotDomain.PRIOR_ROLE_T_MINUS_1, "snap-20261203-v1", DAY, CUTOFF,
            "CURRENT_READ", "T_MINUS_1_PRIOR_ANCHOR", False, True)
        exp = Rs05SnapshotExpectation(SnapshotDomain.PRIOR_ROLE_T_MINUS_1, "snap-20261203-v1",
                                      DAY, "T_MINUS_1_PRIOR_ANCHOR")
        self.assertEqual("BE1", check_snapshot_envelope(env, exp, context()))
        self.assertEqual("BE2", check_snapshot_envelope(
            replace(env, contains_same_day_t_cmd_changes=True), exp, context()))
        unknown = replace(env, read_status=S.UNKNOWN, is_verified_legal_empty=None, empty_kind=None)
        self.assertEqual("BE1", check_snapshot_envelope(unknown, exp, context()))
        # 序列 UNKNOWN 合法部分切片 vs 请求日降格 GAP / 冲突不一致
        from engines.support_engine.m12_collaboration import e1_slice_from_row
        row = asset_row(producer_module="M09", pinned_version_ref="m12:e1-ref",
                        artifact_status="COMPLETE", publish_eligibility="PUBLISHABLE")
        good_slice = e1_slice_from_row(row, "ML-1")
        sexp = Rs05SeriesExpectation("ML-1", date(2026, 12, 1), DAY,
                                     HistorySeriesSelectMode.EXPLICIT_PINNED_MAP,
                                     ((DAY, "m12:e1-ref"),))
        senv = HistoricalE1SeriesEnvelope(
            S.UNKNOWN, HistorySeriesSelectMode.EXPLICIT_PINNED_MAP, "ML-1",
            date(2026, 12, 1), DAY, "CURRENT_READ", slices=(good_slice,))
        self.assertEqual("BE1", check_series_envelope(senv, sexp, context()))
        self.assertEqual("BE2", check_series_envelope(
            replace(senv, slices=(gap_slice(DAY),)), sexp, context()))
        self.assertEqual("BE2", check_series_envelope(
            replace(senv, effective_version_conflict=True), sexp, context()))
        self.assertEqual("BE2", check_series_envelope(
            replace(senv, effective_version_conflict_dates=(DAY,)), sexp, context()))
        self.assertEqual("BE2", check_series_envelope(
            replace(senv, slices=(replace(good_slice, pinned_version_ref="ref-B"),)),
            sexp, context()))

    def test_aggregation_details(self):
        opt = HandoverEdgeKind.OPTIONAL
        iso = OptionalEdgeFailPolicy.ISOLATE_NON_CORE_FIELD
        # EO2-b PA3 / EO4 PA2 并存归 EO4，槽位原序保留
        pa3 = edge(V.HANDOVER_REJECT_BLOCKED, kind=opt, policy=iso, artifact="A",
                   codes=("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",),
                   upstream_status=S.COMPLETE, upstream_pub=P.NOT_PUBLISHED)
        pa2 = edge(V.HANDOVER_REJECT_BLOCKED, kind=opt, policy=iso, artifact="B",
                   codes=("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",),
                   upstream_status=S.BLOCKED, upstream_pub=P.WITHHELD)
        self.assertEqual(("EO2", "NOT_PROVIDED_OR_UNPUBLISHED"), classify_optional_edge(pa3))
        self.assertEqual(("EO4", "OPT_BLOCKED_ISOLATED"), classify_optional_edge(pa2))
        got = aggregate_edges("NODE", (edge(V.HANDOVER_ALLOW_DEFINITIVE),), (pa3, pa2))
        self.assertEqual((("A", "NOT_PROVIDED_OR_UNPUBLISHED"), ("B", "OPT_BLOCKED_ISOLATED")),
                         got.optional_slot_outcomes)
        self.assertEqual((None, None),
                         (got.recommended_node_status_cap, got.recommended_publish_cap))
        # U4+U5 原子 NE 合取封顶
        mixed = aggregate_edges("NODE", (edge(V.HANDOVER_ALLOW_OBSERVE_UNKNOWN, artifact="H7"),
                                         edge(V.HANDOVER_PASS_NOT_EVALUABLE, artifact="H6",
                                              ne_present=True)), ())
        self.assertEqual(V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP,
                         mixed.whole_node_required_verdict)
        self.assertTrue(mixed.aggregated_has_coexisting_not_evaluable)
        self.assertEqual((S.UNKNOWN, P.WITHHELD),
                         (mixed.recommended_node_status_cap, mixed.recommended_publish_cap))
        # 空必选 ER5 / 空可选 EO1；聚合前置非法形状
        self.assertEqual(V.HANDOVER_ALLOW_DEFINITIVE,
                         aggregate_edges("NODE", (), ()).whole_node_required_verdict)
        bad = WholeNodeAggregationRequest(context(), OperationChannel.READ_PINNED, "NODE", ())
        self.assertIsNotNone(aggregation_request_guard(bad))
        mixed_kind = WholeNodeAggregationRequest(
            context(), OperationChannel.AGGREGATE_WHOLE_NODE, "NODE",
            (edge(V.HANDOVER_ALLOW_DEFINITIVE, kind=opt, policy=iso),))
        self.assertIsNotNone(aggregation_request_guard(mixed_kind))


class TestAuditFixPureRegression(unittest.TestCase):
    """H1/H2/H4/M1/M2/L1 纯面回归（服务级真库回归在层 2）。"""

    def test_h1_registry_frozen_and_service_rejects_injection(self):
        from engines.support_engine.m12_collaboration import M12Service

        registry = default_digest_verifiers()
        self.assertTrue(registry.frozen)
        self.assertFalse(hasattr(registry, "register"))  # 公开注册口不存在
        with self.assertRaises(RuntimeError):  # 私有口冻结后亦拒（新路由与覆盖同拒）
            registry._register("M02", "M02-DIGEST-v2", object())
        with self.assertRaises(RuntimeError):
            registry._register("M05", "M05-DIGEST-v2", object())
        self.assertEqual({"M02", "M03", "M04", "M05", "M06", "M07", "M08", "M09", "M10", "M11", "M13", "M14"},
                         {m for m, _, _ in registry.registered_routes()})
        params = inspect.signature(M12Service.__init__).parameters
        self.assertEqual({"self", "repository", "read_port_id", "coordinator_id",
                          "registry_max_entries", "registry_ttl_seconds"}, set(params))
        # H2：服务与截面真相函数均无种子授权入参
        self.assertNotIn("seed_authorized", params)
        self.assertEqual(["req", "row"],
                         list(inspect.signature(determine_snapshot_truth).parameters))

    def test_h4_conflict_required_exact_bool(self):
        with self.assertRaises(TypeError):  # 必填、无默认
            classify_pa(S.COMPLETE, P.PUBLISHABLE)
        for bad in (None, 1, 0, "False", True):
            with self.subTest(conflict=bad):
                self.assertEqual("PA4", classify_pa(
                    S.COMPLETE, P.PUBLISHABLE, has_internal_scope_conflict=bad))
        self.assertEqual("PA8", classify_pa(
            S.COMPLETE, P.PUBLISHABLE, has_internal_scope_conflict=False))
        # PA1/PA2/PA3 优先序不因冲突标志改变（生产文件头 7/13）
        self.assertEqual("PA1", classify_pa(S.FAILED, P.WITHHELD,
                                            has_internal_scope_conflict=None))
        self.assertEqual("PA3", classify_pa(S.COMPLETE, P.NOT_PUBLISHED,
                                            has_internal_scope_conflict=None))
        # M07 行载荷无该字段 -> RI3 精确字段；无字段非 M07（M05）不适用 -> RI1
        # （Contract L866/L1101 冲突注记见文件头，按现行实现）
        req = read_request(expected_producer_module="M07")
        ri, code, diags = determine_pinned_r_int(req, asset_row(producer_module="M07"))
        self.assertEqual(("RI3", "M12_MISSING_REQUIRED_AUTH_META"), (ri, code))
        self.assertIn("has_internal_scope_conflict", [d.field for d in diags])
        self.assertEqual("RI1", determine_pinned_r_int(read_request(), asset_row())[0])
        # 带该权威字段的真实 DTO（M08 的 M07MarketResultView）为 None/非 bool -> RI3
        from core.contracts.m08 import (EffectiveMarketState, M07MarketResultView,
                                        ScopeCoverageState)
        from core.contracts.m12 import SaveStatus as _SS
        for bad in (None, 1):
            view = M07MarketResultView(
                pinned_version_ref=REF, save_status=_SS.SAVED,
                publish_eligibility=P.PUBLISHABLE, artifact_status=S.COMPLETE,
                trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
                scope_source_kind="M05_CANDIDATE", scope_version="m05-20261203-v1",
                representative_root_id="1", member_root_ids=("1",),
                scope_coverage_state=ScopeCoverageState.FULL_COVERED,
                effective_market_state=EffectiveMarketState.STRONG,
                has_internal_scope_conflict=bad)
            with self.subTest(view_conflict=bad):
                ri, _, diags = determine_pinned_r_int(read_request(),
                                                      asset_row(payload=view))
                self.assertEqual("RI3", ri)
                self.assertIn("has_internal_scope_conflict", [d.field for d in diags])

    def test_m1_raw_sql_structure_only(self):
        from engines.support_engine.m12_collaboration import contains_raw_sql

        # 三审 M1 Mira 裁定: x--comment 与 ABC--DEF 同为纯标识, 上轮该例
        # 要求撤销; -- 只在 SQL 上下文判注释
        for ok in ("select", "update-20261203", "order", "m12:select:order",
                   "created-v1", "union", "delete", "drop", "ABC--DEF",
                   "600001.SH--v2", "m05--revision-1", "x--comment",
                   allocate_pinned_version_ref("CORE_AUTHORITATIVE", "M05",
                                               "FIXED_CANDIDATE_SET",
                                               "m05--revision-1")):
            with self.subTest(ok=ok):
                self.assertFalse(contains_raw_sql(ok))
                self.assertIsNone(read_pinned_request_guard(
                    read_request(pinned_version_ref=ok)))
        for bad in ("SELECT * FROM assets", "INSERT INTO t VALUES (1)",
                    "UPDATE t SET x=1", "DELETE FROM t", "DROP TABLE t",
                    "ALTER TABLE t ADD c int", "CREATE TABLE t (x int)",
                    "TRUNCATE TABLE t", "x UNION SELECT y", "x; DROP TABLE t",
                    "ref -- comment", "x OR 1=1--", "ref /*x*/ y", "GRANT SELECT ON t TO u",
                    "-- comment", "x --comment", "1=1--", "'--", "x\n-- tail",
                    "ref-- comment"):
            with self.subTest(bad=bad):
                self.assertTrue(contains_raw_sql(bad))
                self.assertEqual("M12_RAW_SQL_FORBIDDEN", read_pinned_request_guard(
                    read_request(pinned_version_ref=bad)).code)

    def test_m2_budget_alert_not_normative_code(self):
        from core.contracts.m12 import M12_ERROR_CODES
        from engines.support_engine.m12_collaboration import (
            BUDGET_ALERT_DIAGNOSTIC_CODE)

        self.assertEqual("BUDGET_ALERT", BUDGET_ALERT_DIAGNOSTIC_CODE)
        self.assertNotIn(BUDGET_ALERT_DIAGNOSTIC_CODE, M12_ERROR_CODES)

    def test_l1_typed_json_139_class_whitelist(self):
        from core.contracts.m12 import CallerKind as _CK
        from engines.support_engine.m12_collaboration import M12CorruptedRecord
        from source_adapters.market.m12_postgres import (
            FROZEN_TYPED_JSON_CLASSES, decode_typed_json, encode_typed_json)

        self.assertEqual(340, len(FROZEN_TYPED_JSON_CLASSES))  # 313 + stage5b M11 E1 13 + E3 14
        payload = golden_m05()  # 白名单内真实载荷全等往返
        self.assertEqual(payload, decode_typed_json(encode_typed_json(payload)))
        with self.assertRaises(TypeError):  # 白名单外枚举（同模块亦拒，无前缀放行）
            encode_typed_json(_CK.CORE_PRODUCER)
        with self.assertRaises(TypeError):  # 白名单外 dataclass（请求 DTO 本身）
            encode_typed_json(read_request())
        for forged in (
                {"__m12_type__": "dataclass", "module": "core.contracts.m05",
                 "qualname": "Evil", "fields": {}},
                {"__m12_type__": "enum", "module": "core.contracts.m12",
                 "qualname": "CallerKind", "value": "CORE_PRODUCER"},
                {"__m12_type__": "dataclass", "module": "os",
                 "qualname": "system", "fields": {}}):
            with self.subTest(forged=forged["qualname"]):
                with self.assertRaises(M12CorruptedRecord):
                    decode_typed_json(forged)

    def test_r2_t07_t10_t13_t14_snapshot_gates(self):
        sreq, leader = snapshot_request(), snapshot_row()["records"][0]
        def truth(row, req=sreq):
            return determine_snapshot_truth(req, row)
        # H1 is_confirmed 缺失/None: 正式与隔离候选均阻断; 正例 ST1
        self.assertEqual("ST1", truth(snapshot_row(isolated_unconfirmed_candidates=(
            {"stock_id": "N", "is_confirmed": False},)))[0])
        for bad in ({k: v for k, v in leader.items() if k != "is_confirmed"},
                    {**leader, "is_confirmed": None}):
            st, code, _, _ = truth(snapshot_row(records=(bad,)))
            self.assertEqual(("ST5", "M12_MISSING_REQUIRED_AUTH_META"), (st, code))
        for cand in ({"stock_id": "N"}, {"stock_id": "N", "is_confirmed": None}):
            st, code, _, _ = truth(snapshot_row(
                isolated_unconfirmed_candidates=(cand,)))
            self.assertEqual(("ST5", "M12_MISSING_REQUIRED_AUTH_META"), (st, code))
        # H2 cmd_applied_at None/naive/同日 T/晚于 cutoff 均不判生效
        for bad_at in (None, "2026-12-02T16:00:00", "2026-12-03T09:00:00+08:00",
                       "2026-12-04T16:00:00+08:00", "not-a-time"):
            st, code, recs, _ = truth(snapshot_row(
                records=({**leader, "cmd_applied_at": bad_at},)))
            self.assertEqual(("ST5", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT", ()),
                             (st, code, recs), bad_at)
        # H4 合法空只认持久化 True
        self.assertEqual("ST2", truth(snapshot_row(
            records=(), is_verified_legal_empty=True))[0])
        for bad in (False, None):
            st, code, _, diags = truth(snapshot_row(
                records=(), is_verified_legal_empty=bad))
            self.assertEqual(("ST3", "M12_RS05_COVERAGE_UNKNOWN"), (st, code))
            self.assertIn("IDENTITY_UNKNOWN", diags[0].message)
        self.assertEqual("ST5", truth(snapshot_row(is_verified_legal_empty=True))[0])
        self.assertEqual("ST5", truth(snapshot_row(is_verified_legal_empty=None))[0])
        # H3 池复合键: 同股异路径并存 / 全等去重 / 同键异内容阻断 / 缺键阻断
        pool_req = snapshot_request(
            snapshot_domain=SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
            expected_as_of_basis="T_MINUS_1_POOL_BASELINE")
        base = {"record_source": "CMD_POOL", "is_cmd_effective": True,
                "is_confirmed": True, "cmd_applied_at": CMD_AT,
                "stock_id": "A", "domain_type": "MAINLINE",
                "domain_id": "ML-1", "path_id": "STRONG", "mainline_id": "ML-1"}
        def pool_row(records):
            return snapshot_row(snapshot_domain="ACTIVE_POOL_T_MINUS_1",
                                snapshot_as_of_basis="T_MINUS_1_POOL_BASELINE",
                                records=tuple(records))
        st, _, recs, _ = truth(pool_row(
            [base, {**base, "path_id": "TWO_BOARD"}, dict(base)]), pool_req)
        self.assertEqual(("ST1", 2), (st, len(recs)))
        st, code, recs, _ = truth(pool_row(
            [base, {**base, "admitted_trade_date": "2026-12-01"}]), pool_req)
        self.assertEqual(("ST5", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT", ()),
                         (st, code, recs))
        st, code, _, _ = truth(pool_row(
            [{k: v for k, v in base.items() if k != "path_id"}]), pool_req)
        self.assertEqual(("ST5", "M12_MISSING_REQUIRED_AUTH_META"), (st, code))


    def test_r3_h1_h2_h3_row_authority_tz_coverage(self):
        # H1 行权威: M09+E1 行载荷无 entry_kind (真实 M05 载荷) 不得绕过
        for kind in ("E1_SINGLE_CYCLE", "M09_E1_SINGLE_CYCLE_V1"):
            req = read_request(expected_producer_module="M09",
                               expected_artifact_kind=kind)
            ri, code, diags = determine_pinned_r_int(
                req, asset_row(producer_module="M09", artifact_kind=kind))
            self.assertEqual(("RI3", "M12_MISSING_REQUIRED_AUTH_META"), (ri, code))
            self.assertTrue({"entry_kind", "consumed_rc08a_pinned_version_ref"}
                            <= {d.field for d in diags})
        # 适用域外正例: M09 非 E1 行不套 E1 检查
        req = read_request(expected_producer_module="M09",
                           expected_artifact_kind="E2_CROSS_COMPARISON")
        self.assertEqual("RI1", determine_pinned_r_int(
            req, asset_row(producer_module="M09",
                           artifact_kind="E2_CROSS_COMPARISON"))[0])
        # 篡改 entry_kind / 顶层同名引用空白 (真实 M09SingleCycleView) 均 RI3,
        # 顶层与嵌套非互斥
        from core.contracts.m10 import M09SingleCycleView
        def view(entry="E1_SINGLE_CYCLE", consumed="m12:rc08a-v1"):
            return M09SingleCycleView(
                pinned_version_ref=REF, save_status=SaveStatus.SAVED,
                publish_eligibility=P.PUBLISHABLE, artifact_status=S.COMPLETE,
                entry_kind=entry, mainline_id="ML-1", scope_version="s1",
                trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
                consumed_rc08a_pinned_version_ref=consumed,
                has_coexisting_not_evaluable=False)
        req = read_request(expected_producer_module="M09",
                           expected_artifact_kind="E1_SINGLE_CYCLE")
        for payload, field in ((view(entry="E2_CROSS_COMPARISON"), "entry_kind"),
                               (view(consumed=None),
                                "consumed_rc08a_pinned_version_ref"),
                               (view(consumed="  "),
                                "consumed_rc08a_pinned_version_ref")):
            ri, code, diags = determine_pinned_r_int(req, asset_row(
                producer_module="M09", artifact_kind="E1_SINGLE_CYCLE",
                payload=payload))
            self.assertEqual(("RI3", "M12_MISSING_REQUIRED_AUTH_META"), (ri, code))
            self.assertIn(field, [d.field for d in diags])
        # H2 UTC+8 归一: 反例同一瞬时三种表示全 ST5, T-1 瞬时三种表示全 ST1
        leader = snapshot_row()["records"][0]
        def truth(row):
            return determine_snapshot_truth(snapshot_request(), row)
        for at in ("2026-12-02T23:30:00-05:00", "2026-12-03T12:30:00+08:00",
                   "2026-12-03T04:30:00+00:00"):
            st, code, recs, _ = truth(snapshot_row(
                records=({**leader, "cmd_applied_at": at},)))
            self.assertEqual(("ST5", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT", ()),
                             (st, code, recs), at)
        for at in ("2026-12-02T16:00:00+08:00", "2026-12-02T08:00:00+00:00",
                   "2026-12-02T03:00:00-05:00", "2026-12-03T00:30:00+14:00"):
            self.assertEqual("ST1", truth(snapshot_row(
                records=({**leader, "cmd_applied_at": at},)))[0], at)
        # H3 coverage UNKNOWN 不遮蔽非空冲突/缺失; 空截面分态
        st, code, _, _ = truth(snapshot_row(coverage_status="UNKNOWN",
                                            is_verified_legal_empty=True))
        self.assertEqual(("ST5", "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT"), (st, code))
        for bad in (None, 1, "yes"):
            st, code, _, _ = truth(snapshot_row(coverage_status="UNKNOWN",
                                                is_verified_legal_empty=bad))
            self.assertEqual(("ST5", "M12_MISSING_REQUIRED_AUTH_META"), (st, code), bad)
        self.assertEqual("ST3", truth(snapshot_row(coverage_status="UNKNOWN"))[0])
        for bad in (False, None):
            self.assertEqual("ST3", truth(snapshot_row(
                records=(), coverage_status="UNKNOWN",
                is_verified_legal_empty=bad))[0])
        self.assertEqual("ST3", truth(snapshot_row(
            records=(), coverage_status="UNKNOWN",
            is_verified_legal_empty=True))[0])  # True 但覆盖不可证不升 ST2
        self.assertEqual("ST2", truth(snapshot_row(
            records=(), is_verified_legal_empty=True))[0])



class TestStage4PackageC(unittest.TestCase):
    """阶段4包 C 纯面：真实 DTO/函数/摘要，零替身、零 DB。

    attestation 真签发/换实例/过期、minimal 逐格与 CW 保存前 M05
    重读须真实 PostgreSQL，归包 E 临时真库探针；本文件不以替身
    repository 冒充。硬门全 False 时 verifier 只回硬门诊断即证明
    其余面无问题，不 monkeypatch 常量、不宣称正式正向。
    """

    def _cw(self):
        import hashlib

        from core.contracts.m12 import HandoverEdgeKind
        from core.contracts.m14 import (
            AssemblyEdgeClass, AssemblyNodeExecutionRecord,
            AssemblySafetyGuardrails, AuditOnlyPinnedRefEntry,
            DeclaredNodeRole, ExplicitGapDisclosureEntry,
            FormalHistoryAnchorBundle, FullMarketLiveAnchorProjection,
            LiveAnchorVerdict, M14DiagnosticCode as DC,
            NodeAssemblyDisposition as ND, PinnedModuleRefEntry,
            PostMarketReviewResultSet, SemanticHandoverEdgeProjection)
        from engines.support_engine.m14_assembly import compute_result_set_digest
        from engines.support_engine.stage4_identity import (
            result_set_version_from_payload)
        from runtime import e2e_stage4_registry as R

        digest = lambda ref: hashlib.sha256(ref.encode()).hexdigest()  # noqa: E731
        specs = {n.node_id: n for n in R.CORE_NODES}
        shapes = {
            "M02_MARKET_ENVIRONMENT": (S.COMPLETE, P.PUBLISHABLE,
                                       ND.NODE_REUSED_PINNED_VALID, True,
                                       DC.M14_REUSED_PINNED_VALID),
            "M05_FIXED_CANDIDATES": (S.PARTIAL, P.PUBLISHABLE_WITH_LIMITS,
                                     ND.NODE_REUSED_PINNED_VALID, True,
                                     DC.M14_REUSED_PINNED_VALID),
            "M06_INDUSTRY_LOGIC": (S.NOT_EVALUABLE, P.WITHHELD,
                                   ND.NODE_REUSED_PINNED_UNKNOWN_OR_NE, True,
                                   DC.M14_REUSED_PINNED_UNKNOWN_OR_NE),
            "M07_MARKET_RECOGNITION": (S.UNKNOWN, P.WITHHELD,
                                       ND.NODE_REUSED_PINNED_UNKNOWN_OR_NE, True,
                                       DC.M14_REUSED_PINNED_UNKNOWN_OR_NE),
            "M08_MAINLINE_ADJUDICATION": (S.BLOCKED, P.WITHHELD,
                                          ND.NODE_REUSED_PINNED_BLOCKED_AUDIT,
                                          False, DC.M14_REUSED_PINNED_BLOCKED_AUDIT),
        }
        records = []
        for node_id, node in specs.items():
            cap = R.CAPABILITY_VERSION_BY_MODULE[node.producer_module]
            targets = ("1", "129") if node_id in (
                "M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION") else ("MARKET_WIDE",)
            for target in targets:
                common = (node.node_id, node.slot_id, node.track_id,
                          node.producer_module, node.entry_kind, target,
                          DeclaredNodeRole.REQUIRED_IN_RECIPE)
                if target == "129":
                    records.append(AssemblyNodeExecutionRecord(
                        *common, S.NOT_EVALUABLE,
                        ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE, False,
                        SaveStatus.NOT_ATTEMPTED, None, None, None, None, None,
                        cap.contract_version, cap.rule_version, (),
                        (DC.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,), ()))
                    continue
                status, eligibility, disposition, forward, code = shapes[node_id]
                ref = f"m12:CORE_AUTHORITATIVE:{node.producer_module}:" \
                      f"{node.artifact_kind}:stage4-{target}"
                records.append(AssemblyNodeExecutionRecord(
                    *common, status, disposition, forward, SaveStatus.SAVED,
                    ref, status, eligibility, False, digest(ref),
                    cap.contract_version, cap.rule_version,
                    (f"{node_id}:WHOLE_NODE_PREREQUISITE:{ref}",),
                    (code,), ()))
        records = tuple(sorted(records, key=lambda r: (r.node_id,
                                                       r.target_scope_key)))
        saved = [r for r in records if r.pinned_version_ref]
        pinned = tuple(PinnedModuleRefEntry(
            r.slot_id, r.node_id, r.target_scope_key, r.producer_module,
            specs[r.node_id].artifact_kind, r.pinned_version_ref,
            r.upstream_content_digest, None, r.capability_contract_version,
            r.capability_rule_version, r.upstream_artifact_status,
            r.upstream_publish_eligibility,
            r.upstream_has_coexisting_not_evaluable)
            for r in saved if r.forward_consumable)
        hard_ref = ("m12:CORE_AUTHORITATIVE:M02:EQUITY_DAILY_ANCHOR_SNAPSHOT:"
                    "stage4-hard")
        audit = tuple(AuditOnlyPinnedRefEntry(
            r.slot_id, r.node_id, r.target_scope_key, r.producer_module,
            specs[r.node_id].artifact_kind, r.declared_role,
            r.node_assembly_disposition, r.pinned_version_ref,
            r.upstream_content_digest)
            for r in saved if not r.forward_consumable) + (
            AuditOnlyPinnedRefEntry(
                R.HARD_ANCHOR_SLOT_ID, R.HARD_ANCHOR_NODE_ID,
                R.HARD_ANCHOR_STOCK_ID, "M02", "EQUITY_DAILY_ANCHOR_SNAPSHOT",
                DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY,
                ND.RESTRICTED_PINNED_DISCLOSURE_AUDIT, hard_ref,
                digest(hard_ref)),)
        gap_keys = {(r.diagnostic_codes[0], r.node_id, r.target_scope_key)
                    for r in records if r.diagnostic_codes[0] in (
                        DC.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,
                        DC.M14_REUSED_PINNED_BLOCKED_AUDIT,
                        DC.M14_REUSED_PINNED_UNKNOWN_OR_NE)}
        gap_keys.add((DC.M14_RESTRICTED_PINNED_DISCLOSURE,
                      R.HARD_ANCHOR_NODE_ID, R.HARD_ANCHOR_STOCK_ID))
        gap_keys |= {(DC.M14_OPTIONAL_MODULE_NOT_SUPPLIED, n, t)
                     for _, n, t in R.OPTIONAL_MODULE_DISCLOSURES}
        gap_keys.add((DC.M14_NO_SUPPLY_PORT_DISCLOSURE,
                      R.DRAGON_TIGER_DISCLOSURE_NODE_ID, "MARKET_WIDE"))
        gaps = tuple(ExplicitGapDisclosureEntry(
            code, node, target, R.DIAGNOSTIC_REASON_TEXT[code], ())
            for code, node, target in sorted(
                gap_keys, key=lambda x: (x[0].value, x[1], x[2])))
        unpublished = ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",)
        cap_code = ("M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP",)
        verdicts = {
            "M06_INDUSTRY_LOGIC": (V.HANDOVER_PASS_NOT_EVALUABLE, True, cap_code),
            "M07_MARKET_RECOGNITION": (V.HANDOVER_REJECT_BLOCKED, False, unpublished),
            "M08_MAINLINE_ADJUDICATION": (V.HANDOVER_REJECT_BLOCKED, False, unpublished),
        }
        semantic, true_edges = [], []

        def edge(consumer, ref, verdict, ne, codes, *, digest_value,
                 channel="PINNED_ASSET", producer="M05", kind="K",
                 category=AssetCategory.CORE_AUTHORITATIVE,
                 authority=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH):
            return HandoverEdgeRecord(
                f"edge-{len(true_edges)}", "m12-coordinator-1", consumer,
                "M14", "corr-stage4", HandoverEdgeKind.REQUIRED, None,
                channel, category, authority, producer, kind, ref, ref,
                digest_value, S.COMPLETE, None, None, None, ne, codes,
                verdict, codes, ())

        rs05_key = f"rs05:REGISTRY_LIVE_IDENTITY:{R.RS05_SNAPSHOT_VERSION}"
        semantic.append(SemanticHandoverEdgeProjection(
            R.RS05_CONSUMER_NODE_ID, AssemblyEdgeClass.DOMAIN_LOCAL, rs05_key,
            V.HANDOVER_ALLOW_DEFINITIVE.value, False, ()))
        true_edges.append(edge(
            R.RS05_CONSUMER_NODE_ID, R.RS05_SNAPSHOT_VERSION,
            V.HANDOVER_ALLOW_DEFINITIVE, False, (), digest_value=None,
            channel="RS05_SNAPSHOT", producer="M12_RS05",
            kind="REGISTRY_LIVE_IDENTITY", category=None, authority=None))
        for r in saved:
            verdict, ne, codes = verdicts.get(
                r.node_id, (V.HANDOVER_ALLOW_DEFINITIVE, False, ()))
            semantic.append(SemanticHandoverEdgeProjection(
                r.node_id, AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE,
                r.pinned_version_ref, verdict.value, ne, codes))
            true_edges.append(edge(
                r.node_id, r.pinned_version_ref, verdict, ne, codes,
                digest_value=r.upstream_content_digest,
                producer=r.producer_module,
                kind=specs[r.node_id].artifact_kind))
        semantic.append(SemanticHandoverEdgeProjection(
            R.HARD_ANCHOR_NODE_ID, AssemblyEdgeClass.DOMAIN_LOCAL, hard_ref,
            V.HANDOVER_REJECT_BLOCKED.value, False, unpublished))
        true_edges.append(edge(
            R.HARD_ANCHOR_NODE_ID, hard_ref, V.HANDOVER_REJECT_BLOCKED,
            False, unpublished, digest_value=digest(hard_ref), producer="M02",
            kind="EQUITY_DAILY_ANCHOR_SNAPSHOT"))
        payload = PostMarketReviewResultSet(
            DAY, CUTOFF, "CURRENT_READ", AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY, R.PLAN_ID,
            R.PLAN_VERSION, R.RECIPE_KIND, R.SCOPE_TAG, "placeholder", None,
            R.CAPABILITY_VERSIONS, {"recipe_digest": R.RECIPE_DIGEST},
            R.FILTER_RATIONALE_REFS,
            FormalHistoryAnchorBundle(FullMarketLiveAnchorProjection(
                SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                "FULL_MARKET_UNFILTERED", R.RS05_SNAPSHOT_VERSION,
                R.RS05_SNAPSHOT_VERSION, DAY, DAY, None, None, CUTOFF,
                "CURRENT_READ", S.COMPLETE, False, ("ML-1",), True,
                LiveAnchorVerdict.VERIFIED_HAS_LIVE, ()), ()),
            records, pinned, audit, gaps, tuple(semantic), S.BLOCKED, False,
            P.WITHHELD, R.CW_DIGEST_SCHEMA_VERSION, "", None,
            AssemblySafetyGuardrails())
        payload = replace(payload,
                          result_set_version=result_set_version_from_payload(payload))
        payload = replace(payload, content_digest=compute_result_set_digest(payload))
        evidence = tuple(EvidenceRef(
            evidence_id=f"stage4:{ref}", source_system="M12_PINNED_ASSET",
            source_original_id=ref, cutoff_at=CUTOFF, source_quality=quality,
            adapter_or_rule_version="E2E-STAGE4-v0.1",
            license_and_retention_class="INTERNAL_PINNED_ASSET",
            snapshot_or_stable_ref=ref, content_hash=digest(ref))
            for ref, quality in [
                *[(r.pinned_version_ref, r.upstream_artifact_status.value)
                  for r in saved], (hard_ref, "PARTIAL")]) + (EvidenceRef(
            evidence_id=f"stage4:{rs05_key}", source_system="M12_RS05",
            source_original_id=rs05_key, cutoff_at=CUTOFF,
            source_quality="COMPLETE", adapter_or_rule_version="E2E-STAGE4-v0.1",
            license_and_retention_class="INTERNAL_PINNED_ASSET",
            snapshot_or_stable_ref=rs05_key,
            verification_limit_note="envelope 未暴露 content digest"),)
        ctx = ExecutionContext(
            "run-stage4", "corr-stage4", R.M14_M12_PRINCIPAL, "M14",
            R.M14_M12_PRINCIPAL.caller_kind, R.EXECUTION_MODE, DAY, CUTOFF,
            "CURRENT_READ", "M14 stage4", R.PLAN_ID, R.PLAN_VERSION)
        return ArtifactSaveRequest(
            ctx, OperationChannel.CW_SAVE, WritePortKind.CW,
            AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
            R.CW_ARTIFACT_KIND, payload.result_set_version, R.CW_SUBJECT_REF,
            DAY, CUTOFF, "CURRENT_READ", R.CW_CONTRACT_VERSION,
            R.CW_RULE_VERSION, R.CW_DIGEST_SCHEMA_VERSION,
            payload.content_digest, S.BLOCKED, P.WITHHELD, payload, evidence,
            tuple(sorted({*[r.pinned_version_ref for r in saved], hard_ref,
                          rs05_key})), tuple(true_edges),
            plan_id=R.PLAN_ID, plan_version=R.PLAN_VERSION,
            scope_tag=R.SCOPE_TAG.value,
            filter_rationale_refs=R.FILTER_RATIONALE_REFS,
            target_scope_key="MARKET_WIDE")

    def _wr(self):
        import hashlib

        from core.contracts.m12 import HandoverEdgeKind
        from core.contracts.m13 import (
            ApprovalState, AssetDeliveryMode, AudienceView, DisclosureTier,
            EpistemicLayer, GenerationMode, PinnedRefDigestAnchor,
            PublishState, ReportDocumentModel, ReportDraftSavePayload,
            ReportGateStatus, ReportSectionBlock, ReportType, SectionDomain,
            StatementCategory, WrRecordNamespace)
        from engines.support_engine.m13_report import (
            compute_content_digest, compute_full_model_digest,
            compute_pm_digest)
        from engines.support_engine.stage4_identity import derive_report_version
        from runtime import e2e_stage4_registry as R

        digest = lambda ref: hashlib.sha256(ref.encode()).hexdigest()  # noqa: E731
        anchor_specs = [(R.ROOT_SLOT_ID, "MARKET_WIDE", "m12:cw:root"),
                        (R.HARD_ANCHOR_SLOT_ID, R.HARD_ANCHOR_STOCK_ID,
                         "m12:core:hard")]
        anchor_specs += [(n.slot_id,
                          "1" if n.scope_cardinality.value == "PER_SUBJECT_OBJECT"
                          else "MARKET_WIDE", f"m12:core:{n.slot_id}")
                         for n in R.CORE_NODES]
        anchors = tuple(PinnedRefDigestAnchor(slot, target, ref, digest(ref))
                        for slot, target, ref in anchor_specs)
        model = ReportDocumentModel(
            ReportType.POST_MARKET_REVIEW, AudienceView.INTERNAL_PREVIEW,
            DAY, CUTOFF, "CURRENT_READ", (ReportSectionBlock(
                SectionDomain.DATA_QUALITY_AND_LIMITS, R.QUALITY_SLOT_ID,
                EpistemicLayer.SYNTHESIS_AND_DISCLOSURE,
                StatementCategory.UNKNOWN_MISSING_CONFLICT_OR_LIMIT,
                DisclosureTier.T1_BODY_CRITICAL, ("m12:cw:root",), None,
                {"template_digest": R.TEMPLATE_DIGEST,
                 "policy_version": R.POLICY_VERSION,
                 "policy_digest": R.POLICY_DIGEST,
                 "recipe_digest": R.RECIPE_DIGEST,
                 "stale_status": "STALE_CHECK_UNKNOWN"}),),
            (), (), GenerationMode.DETERMINISTIC_TEMPLATE, None, None,
            R.FIXED_DISCLOSURES)
        html = b"<!doctype html><html><body>stage4</body></html>"
        version = derive_report_version(
            ap_r26_ref="m12:cw:root", ap_r26_digest=digest("m12:cw:root"),
            template_id=R.TEMPLATE_ID, template_version=R.TEMPLATE_VERSION,
            schema_version=R.TEMPLATE_SCHEMA_VERSION,
            template_digest=R.TEMPLATE_DIGEST, policy_version=R.POLICY_VERSION,
            audience_view=AudienceView.INTERNAL_PREVIEW, trade_date=DAY,
            cutoff_at=CUTOFF, anchors=anchors)
        codes = lambda tier: tuple(sorted({  # noqa: E731
            d.disclosure_code for d in R.FIXED_DISCLOSURES if d.tier is tier}))
        payload = ReportDraftSavePayload(
            WrRecordNamespace.REPORT_DRAFT, ReportType.POST_MARKET_REVIEW,
            AudienceView.INTERNAL_PREVIEW, DAY, CUTOFF, "CURRENT_READ",
            version, None, ReportGateStatus.PARTIAL_WITH_DISCLOSURE,
            ApprovalState.NOT_APPROVED, PublishState.NOT_PUBLISHED, True, "",
            compute_pm_digest(model), compute_full_model_digest(model), model,
            html, AssetDeliveryMode.INLINE_ONLY, True, (),
            hashlib.sha256(html).hexdigest(), R.TEMPLATE_ID,
            R.TEMPLATE_VERSION, R.TEMPLATE_SCHEMA_VERSION, "m12:cw:root",
            tuple(sorted(a.pinned_version_ref for a in anchors)), anchors,
            codes(DisclosureTier.T1_BODY_CRITICAL),
            codes(DisclosureTier.T2_APPENDIX_GENERAL), (),
            GenerationMode.DETERMINISTIC_TEMPLATE)
        payload = replace(payload,
                          report_content_digest=compute_content_digest(payload))
        unpublished = ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",)
        edges = []
        for a in anchors:
            edges.append(HandoverEdgeRecord(
                f"wr-edge-{len(edges)}", "m12-coordinator-1", "M13", "M13",
                "corr-stage4", HandoverEdgeKind.REQUIRED, None,
                "PINNED_ASSET", AssetCategory.CORE_AUTHORITATIVE,
                AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, "M14", "K",
                a.pinned_version_ref, a.pinned_version_ref, a.content_digest,
                S.COMPLETE, None, None, None, False, unpublished,
                V.HANDOVER_REJECT_BLOCKED, unpublished, ()))
        edges.append(HandoverEdgeRecord(
            "wr-edge-rs05", "m12-coordinator-1", "M13", "M13", "corr-stage4",
            HandoverEdgeKind.REQUIRED, None, "RS05_SNAPSHOT", None, None,
            "M12_RS05", "REGISTRY_LIVE_IDENTITY", R.RS05_SNAPSHOT_VERSION,
            R.RS05_SNAPSHOT_VERSION, None, S.COMPLETE, None, None, None,
            False, (), V.HANDOVER_ALLOW_DEFINITIVE, (), ()))
        ctx = ExecutionContext(
            "run-stage4", "corr-stage4", R.M13_M12_PRINCIPAL, "M13",
            R.M13_M12_PRINCIPAL.caller_kind, R.EXECUTION_MODE, DAY, CUTOFF,
            "CURRENT_READ", "M13 generate", R.PLAN_ID, R.PLAN_VERSION)
        natural = ":".join(("REPORT_DRAFT", "POST_MARKET_REVIEW",
                            "INTERNAL_PREVIEW", DAY.isoformat(), version))
        return ArtifactSaveRequest(
            ctx, OperationChannel.WR_SAVE, WritePortKind.WR,
            AssetCategory.REPORT, AuthorityClass.REPORT_DOCUMENT, "M13",
            R.WR_ARTIFACT_KIND, natural, "MARKET_WIDE", DAY, CUTOFF,
            "CURRENT_READ", R.WR_CONTRACT_VERSION, R.WR_RULE_VERSION,
            R.WR_DIGEST_SCHEMA_VERSION, payload.report_content_digest,
            S.PARTIAL, P.WITHHELD, payload, (),
            payload.referenced_pinned_versions, tuple(edges),
            report_type="POST_MARKET_REVIEW",
            template_version=R.TEMPLATE_VERSION,
            referenced_pinned_versions=payload.referenced_pinned_versions,
            approval_state="NOT_APPROVED", target_scope_key="MARKET_WIDE")

    def test_cw_exact_route_gates_and_strict_faces(self):
        from engines.support_engine.m12_collaboration import (
            _m14_result_set_problems)

        req = self._cw()
        result = default_digest_verifiers().verify(req)
        self.assertTrue(result.is_valid)   # B4-01 预审后五门已翻
        self.assertIsNone(result.error_code)
        self.assertEqual((), result.diagnostics)
        self.assertEqual([], _m14_result_set_problems(req, req.payload_envelope))
        for bad in (replace(req, plan_id="OTHER"),
                    replace(req, upstream_pinned_refs=()),
                    replace(req, handover_edges=()),
                    replace(req, evidence_refs=()),
                    replace(req, natural_version_key="v1"),
                    replace(req, stale_flag=False),
                    replace(req, context=replace(req.context, plan_id=None))):
            with self.subTest(field=bad):
                self.assertTrue(_m14_result_set_problems(
                    bad, bad.payload_envelope))
        p = req.payload_envelope
        for bad_payload in (
                replace(p, recipe_parameters={
                    "recipe_digest": p.recipe_parameters["recipe_digest"],
                    "dto": golden_m05()}),
                replace(p, audit_only_pinned_refs=p.audit_only_pinned_refs[:-1]),
                replace(p, handover_edges=()),
                replace(p, explicit_gaps_and_disclosures=()),
                replace(p, safety_guardrails=replace(
                    p.safety_guardrails, formal_cmd_triggered=True))):
            self.assertTrue(_m14_result_set_problems(req, bad_payload))
        self.assertFalse(default_digest_verifiers().verify(
            replace(req, payload_envelope={})).is_valid)

    def test_wr_registered_route_hard_limit_boundary(self):
        import hashlib

        from engines.support_engine.m12_collaboration import (
            _M13DraftVerifier, _m13_draft_problems)
        from engines.support_engine.m13_report import compute_content_digest
        from runtime import e2e_stage4_registry as R

        req = self._wr()
        size = len(req.payload_envelope.final_html_bytes)
        result = _M13DraftVerifier(max_html_bytes=size).verify_payload_and_metadata(
            request=req)
        self.assertTrue(result.is_valid)
        self.assertIsNone(result.error_code)
        self.assertEqual((), result.diagnostics)
        self.assertEqual([], _m13_draft_problems(
            req, req.payload_envelope, max_html_bytes=size))
        self.assertTrue(_m13_draft_problems(
            req, req.payload_envelope, max_html_bytes=size - 1))
        for bad in (replace(req, plan_id="DEFAULT_POST_MARKET"),
                    replace(req, handover_edges=()),
                    replace(req, evidence_refs=save_request().evidence_refs),
                    replace(req, natural_version_key="v1")):
            self.assertTrue(_m13_draft_problems(
                bad, bad.payload_envelope, max_html_bytes=size))
        p = req.payload_envelope
        self.assertTrue(_m13_draft_problems(
            req, replace(p, final_html_bytes=bytearray(p.final_html_bytes)),
            max_html_bytes=size))
        with self.assertRaises(ValueError):
            _M13DraftVerifier(max_html_bytes=True)
        registry = default_digest_verifiers()
        self.assertEqual([("M13", "M13-DIGEST-v1", "M13_REPORT_DRAFT")],
                         [r for r in registry.registered_routes()
                          if r[0] == "M13"])
        self.assertTrue(registry.verify(req).is_valid)
        # Mira 7688397123 边界：真实 DTO/摘要，等限不拒、超 1 字节必拒。
        self.assertEqual(16_777_216, R.WR_MAX_FINAL_HTML_BYTES)
        for length, valid in ((R.WR_MAX_FINAL_HTML_BYTES, True),
                              (R.WR_MAX_FINAL_HTML_BYTES + 1, False)):
            html = b"x" * length
            payload = replace(
                p, final_html_bytes=html,
                html_integrity_hash=hashlib.sha256(html).hexdigest())
            payload = replace(
                payload, report_content_digest=compute_content_digest(payload))
            got = registry.verify(replace(
                req, payload_envelope=payload,
                content_digest=payload.report_content_digest))
            self.assertEqual(valid, got.is_valid, length)
            if not valid:
                self.assertIn("final_html_bytes",
                              {d.field for d in got.diagnostics})
        for kind in ("M13_APPROVAL_SNAPSHOT", "M13_PUBLISH_AUTHORIZATION"):
            self.assertEqual("M12_DIGEST_VERIFIER_UNFROZEN",
                             registry.verify(
                                 replace(req, artifact_kind=kind)).error_code)

    def test_conflict_attestation_identity_and_protocol(self):
        from core.contracts.m13 import (
            AudienceView, M13M12WrCommitGuardPort, ReportType,
            WrRecordNamespace)
        from engines.support_engine import m12_collaboration as M12
        from engines.support_engine import subject_universe
        from source_adapters.market.m12_postgres import PostgresM12Repository

        conflict = M12.authoritative_internal_scope_conflict
        self.assertIs(False, conflict(golden_m05(), producer_module="M05"))
        self.assertIsNone(conflict(golden_m05(), producer_module="M07"))
        self.assertIsNone(conflict({}, producer_module="M05"))

        class Sub(FixedCandidateSet):
            pass

        self.assertIsNone(conflict(Sub(**vars(golden_m05())),
                                   producer_module="M05"))
        self.assertIs(M12.evaluate_m05_candidate_universe,
                      subject_universe.evaluate_m05_candidate_universe)
        for name in ("issue_subject_universe_attestation",
                     "verify_subject_universe_attestation"):
            self.assertTrue(callable(getattr(M12.M12Service, name)))
        self.assertEqual(
            ["self", "repository", "read_port_id", "coordinator_id",
             "registry_max_entries", "registry_ttl_seconds"],
            list(inspect.signature(M12.M12Service.__init__).parameters))
        protocol = [n for n in vars(M13M12WrCommitGuardPort)
                    if not n.startswith("_")]
        self.assertEqual(8, len(protocol), protocol)
        for name in protocol:
            self.assertEqual(
                list(inspect.signature(
                    getattr(M13M12WrCommitGuardPort, name)).parameters),
                list(inspect.signature(
                    getattr(M12.M12Service, name)).parameters), name)
        # 真实 repository 对象；余七法零 DB 调用/零写库，故不连库。
        service = M12.M12Service(PostgresM12Repository(
            schema="e2e_stage4_unit_no_db"))
        ctx = self._wr().context
        self.assertIs(False, service.verify_approval_commit_guard_capable())
        self.assertIs(False, service.verify_publish_commit_guard_capable())
        history = service.query_draft_approval_history(
            m12_context=ctx, source_draft_pinned_ref="m12:draft")
        self.assertEqual((S.BLOCKED, "m12:draft",
                          WrRecordNamespace.APPROVAL_SNAPSHOT, False, None, ()),
                         (history.read_status, history.queried_target_ref,
                          history.queried_namespace,
                          history.complete_history_verified,
                          history.is_verified_empty_history, history.records))
        self.assertEqual(WrRecordNamespace.PUBLISH_AUTHORIZATION,
                         service.query_snapshot_publish_history(
                             m12_context=ctx,
                             approved_snapshot_pinned_ref="m12:snap"
                         ).queried_namespace)
        for receipt in (
                service.save_approval_snapshot_atomic(
                    m12_context=ctx, source_draft_pinned_ref="m12:draft",
                    payload=None, content_digest="0" * 64),
                service.save_publish_authorization_atomic(
                    m12_context=ctx, approved_snapshot_pinned_ref="m12:snap",
                    dimension_key=(ReportType.POST_MARKET_REVIEW,
                                   AudienceView.INTERNAL_PREVIEW, DAY),
                    payload=None, content_digest="0" * 64)):
            self.assertEqual((SaveStatus.SAVE_FAILED, None, None, False,
                              "M12_DIGEST_VERIFIER_UNFROZEN", None, None,
                              False, None),
                             (receipt.save_receipt.save_status,
                              receipt.save_receipt.pinned_version_ref,
                              receipt.save_receipt.echoed_content_digest,
                              receipt.save_receipt.idempotent_reused,
                              receipt.save_receipt.error_code,
                              receipt.wr_persisted_at, receipt.wr_commit_seq,
                              receipt.commit_guard_verified,
                              receipt.conflict_kind))
        order = service.list_dimension_approved_snapshots_order(
            m12_context=ctx, report_type=ReportType.POST_MARKET_REVIEW,
            audience_view=AudienceView.INTERNAL_PREVIEW, trade_date=DAY)
        self.assertEqual(("M12_WR_SNAPSHOT_ORDER_PROJECTION", False, False,
                          None, ()),
                         (order.source_projection_provider,
                          order.order_verifiable,
                          order.complete_dimension_set_verified,
                          order.latest_snapshot_pinned_ref, order.entries))
        self.assertFalse(hasattr(service, "check_stale_projection"))


if __name__ == "__main__":
    unittest.main()
