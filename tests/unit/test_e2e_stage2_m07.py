"""阶段2 M07/B2 纯函数与引擎测试（零 mock/替身：真实 DTO 构造行+真哈希）。"""
from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import unittest

from core.contracts.m01 import ReadResult, Scope
from core.contracts.m05 import (
    AggregationEvidence, CandidateCluster, DownstreamDispatchEligibility,
    FixedCandidateSet, IdentityClassification, RawHotspotRef,
)
from core.contracts.m07 import *
from core.contracts.m07 import M07_PARAMETER_VERSION_B2, THETA_COV_LO_HI_SENTINEL
from engines.theme_engine.m07_b2 import (
    attribute_stock, b2_grade, competition_ranks, compute_b2_universe,
)
from engines.theme_engine.m07_market_recognition import (
    M07DigestVerifier, build_m12_artifact_save_request, canonical_digest_preimage,
    compute_content_digest, evaluate_market_recognition_from_inputs,
)
from runtime.e2e_stage2_m07 import make_m07_context
from source_adapters.market.m01_postgres import (
    Df07LimitFactRow, Df07LimitFactsSnapshot, JiuyanBatchRow, JiuyanGroup,
    JiuyanMember, ThsHotReasonRow, ThsHotReasonSnapshot,
)
from tests.unit.snapshot_fixtures import snapshot_view

DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 23, 59, 59, tzinfo=timezone(timedelta(hours=8)))
PURPOSE = "E2E_STAGE2_20261203_INTERNAL"
SHA = "7" * 64
M05_REF = "m12:CORE_AUTHORITATIVE:M05:FIXED_CANDIDATE_SET:m05-20261203-v1-x"
M04_REF = "m12:CORE_AUTHORITATIVE:M04:OFFICIAL_ROOT_FUNDING_SCOPE:m04-x"


def fact(sid, status="NORMAL", is_st=False):
    return Df07LimitFactRow(
        stock_id=sid, code6=sid[:6], trade_date=DAY, status=status, is_st=is_st,
        board="CHINEXT", has_bar=True, close=Decimal("10"), pre_close=Decimal("10"),
        list_date=date(2020, 1, 1), new_listing=False, reason_codes=())


def universe(root_members, rows, jiuyan=None, ths=(), names=None):
    return compute_b2_universe(
        root_members=root_members,
        root_names=names or {r: f"根{r}" for r in root_members},
        df07_rows=rows, jiuyan_field_names_by_code6=jiuyan or {}, ths_rows=ths,
        rank_universe_ref=f"{M04_REF}@{'a'*64}", df07_content_hash="b" * 64,
        ths_content_hash="c" * 64, jiuyan_batch_id="batch-1", jiuyan_source_sha256=SHA)


class B2PureTests(unittest.TestCase):
    def test_grade_boundaries(self):
        self.assertIs(b2_grade(15, 1000, 9), B2Grade.LARGE_BOARD_EFFECT)
        self.assertIs(b2_grade(3, 20, 9), B2Grade.LARGE_BOARD_EFFECT)  # 15% 等号,小n也LARGE
        self.assertIs(b2_grade(5, 100, 3), B2Grade.BOARD_EFFECT)
        self.assertIs(b2_grade(5, 100, 4), B2Grade.UNCLASSIFIED_N5_RANK_GT3)
        self.assertIs(b2_grade(4, 100, 1), B2Grade.SMALL_COHESION)
        self.assertIs(b2_grade(2, 100, 1), B2Grade.SMALL_COHESION)
        self.assertIs(b2_grade(1, 100, 1), B2Grade.SINGLE_STOCK)
        self.assertIs(b2_grade(0, 0, 1), B2Grade.NONE)

    def test_competition_ranks_ties(self):
        self.assertEqual(competition_ranks({"a": 5, "b": 5, "c": 3, "d": 0}),
                         {"a": 1, "b": 1, "c": 3, "d": 4})

    def test_attribution_five_classes_and_priority(self):
        roots = {"1": "PCB", "2": "机器人"}
        ths = (ThsHotReasonRow("300001", "机器人", ("机器人",), None),)
        # 别名 PCB板->PCB；韭研优先于同花顺
        self.assertEqual(attribute_stock(code6="300001", stock_roots=roots,
                                         jiuyan_field_names=("PCB板",), ths_rows=ths),
                         ("ATTRIBUTED", "1"))
        self.assertEqual(attribute_stock(code6="x", stock_roots=roots,
                                         jiuyan_field_names=("PCB", "机器人"), ths_rows=())[0],
                         "AMBIGUOUS_ROOT")
        self.assertEqual(attribute_stock(code6="x", stock_roots={}, jiuyan_field_names=(), ths_rows=())[0], "NO_ROOT")
        # 非题材桶不置 had_reason
        self.assertEqual(attribute_stock(code6="x", stock_roots=roots,
                                         jiuyan_field_names=("公告",), ths_rows=())[0],
                         "ATTRIB_MEMBERSHIP_ONLY")
        self.assertEqual(attribute_stock(code6="x", stock_roots=roots,
                                         jiuyan_field_names=("未映射",), ths_rows=())[0], "UNMAPPED_ALIAS")
        # THS tags 空但 raw 非占位 = 有理由
        self.assertEqual(attribute_stock(code6="x", stock_roots=roots, jiuyan_field_names=(),
                                         ths_rows=(ThsHotReasonRow("x", "真实原因", (), None),))[0],
                         "UNMAPPED_ALIAS")

    def test_lo_hi_q09_rank_none_and_st(self):
        # 4 根各 6 LU + 目标根 lo 5/hi 6：lo 排名4? 构造 Q09: 三根7,目标5
        members, rows = {}, []
        code = 300000
        def add(root, n, status):
            nonlocal code
            for _ in range(n):
                code += 1
                sid = f"{code}.SZ"
                members.setdefault(root, []).append(sid)
                rows.append(fact(sid, status))
        for r in ("1", "2", "3"):
            add(r, 7, "LIMIT_UP")
        add("4", 5, "LIMIT_UP")
        add("4", 1, "UNKNOWN")
        add("5", 1, "NORMAL")
        for i in range(80):  # 稀释 N，避免 5 只占比触 15% LARGE
            add(f"d{i}", 1, "LIMIT_UP")
        # ST 股剔除
        members["4"].append("301999.SZ"); rows.append(fact("301999.SZ", "LIMIT_UP", is_st=True))
        recs = universe({k: tuple(v) for k, v in members.items()}, rows)
        r = recs["4"]
        self.assertEqual((r.raw.n_lo, r.raw.unknown, r.st_excluded_count), (5, 1, 1))
        self.assertIs(r.raw.grade_lo, B2Grade.UNCLASSIFIED_N5_RANK_GT3)
        self.assertTrue(r.q09_pending)
        self.assertIn("M07_B2_Q09_PENDING", {d.code for d in r.diagnostics})
        self.assertEqual(recs["5"].raw.grade, B2Grade.NONE)

    def test_unknown_and_no_evidence_and_missing_member(self):
        rows = [fact("300001.SZ", "UNKNOWN"), fact("300002.SZ", "LIMIT_UP", is_st=True)]
        rows += [fact(f"3010{i:02d}.SZ", "LIMIT_UP") for i in range(20)]
        recs = universe({"1": ("300001.SZ",), "2": ("300002.SZ",),
                         "3": tuple(f"3010{i:02d}.SZ" for i in range(20))}, rows)
        self.assertIs(recs["1"].raw.grade, B2Grade.UNKNOWN)
        self.assertFalse(recs["2"].has_market_evidence)
        self.assertIs(recs["2"].market_state_raw, B2MarketStateRaw.UNKNOWN)
        with self.assertRaisesRegex(ValueError, "M07_B2_MEMBER_FACT_MISSING"):
            universe({"1": ("399999.SZ",)}, rows)

    def test_dedup_unknown_is_hi_minus_lo(self):
        rows = [fact("300001.SZ", "UNKNOWN"), fact("300002.SZ", "NORMAL")]
        recs = universe({"1": ("300001.SZ",), "2": ("300002.SZ",)}, rows,
                        jiuyan={"300001": ("根1",)})
        self.assertEqual((recs["1"].dedup.n_lo, recs["1"].dedup.unknown), (0, 1))


def _eq(sid):
    return EquityDailyRow(sid, DAY, None, Decimal(10), Decimal(10), Decimal(10), Decimal(10),
                          Decimal(10), Decimal("1.0"), Decimal(100000), Decimal(100000000),
                          "tushare", None, None)


def _engine_case(members_roots=("1",), jiuyan_ok=True):
    stocks1 = ("300001.SZ", "300002.SZ", "300003.SZ")
    stocks2 = ("300004.SZ",)
    root_map = (("1", stocks1), ("2", stocks2))
    all_stocks = stocks1 + stocks2
    cand = CandidateCluster(
        representative_root_id="1", member_root_ids=members_roots,
        aggregation_evidence=AggregationEvidence(raw_hotspot_refs=(RawHotspotRef(
            raw_subject_key="1", source="official_hotspot_rank", batch_id="b1",
            verified_l1_root_id="1", root_mapping_path=("1",), mapping_paths=(("1",),)),)),
        identity_classification=IdentityClassification.FIRST_TIME, resolved_mainline_id=None,
        downstream_dispatch_eligibility=DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION)
    cs = FixedCandidateSet(
        trade_date=DAY, cutoff_at=CUTOFF, run_id="m05-run", rule_version="M05-v0.1",
        candidate_set_version="m05-20261203-v1", parent_candidate_set_version=None,
        hotspot_batch_id="b1", directory_view=snapshot_view(), read_semantics="CURRENT_READ",
        artifact_status=ArtifactStatus.PARTIAL,
        digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        candidates=(cand,), unmapped_hotspots=(), content_digest="a" * 64)
    req = MarketRecognitionRunRequest(
        trade_date=DAY, cutoff_at=CUTOFF, run_id="run-1", purpose=PURPOSE,
        target_scope_ref=TargetScopeRef(
            ScopeSourceKind.M05_CANDIDATE, f"m05-candidate:1:{'-'.join(members_roots)}",
            "m05-20261203-v1",
            ScopeGranularity.SINGLE_ROOT if len(members_roots) == 1 else ScopeGranularity.AGGREGATE_CONCEPT,
            representative_root_id="1", member_root_ids=members_roots,
            m05_pinned_version_ref=M05_REF),
        m04_official_scope_pinned_ref=M04_REF, persist_to_m12=False, persist_withheld=True,
        contract_version=CONTRACT_VERSION_FROZEN, parameter_version=M07_PARAMETER_VERSION_B2,
        jiuyan_batch_id="batch-1" if jiuyan_ok else None,
        jiuyan_source_sha256=SHA if jiuyan_ok else None)
    batch = JiuyanBatchRow("batch-1", DAY, "f", SHA, CUTOFF, 1, 1, "committed",
                           (JiuyanGroup(0, None, "根1", 1, None, {}),),
                           (JiuyanMember(0, 0, "300001", "300001", "SZ", "x", "e", {}),))
    bundle = M07PureInputBundle(
        m05_candidate_set_view=PinnedM05CandidateSetView(
            ArtifactStatus.COMPLETE, SaveStatus.SAVED, M05_REF, cs),
        m04_official_scope_view=PinnedM04OfficialScopeView(
            read_status=ArtifactStatus.COMPLETE, save_status=SaveStatus.SAVED,
            pinned_version_ref=M04_REF, trade_date=DAY, cutoff_at=CUTOFF,
            read_semantics="CURRENT_READ", artifact_kind="OFFICIAL_ROOT_FUNDING_SCOPE",
            artifact_status=ArtifactStatus.PARTIAL, verified_root_stock_map=root_map,
            content_digest="a" * 64, directory_view=snapshot_view(),
            root_name_map=(("1", "根1"), ("2", "根2"))),
        calendar_result=ReadResult((CalendarRow("SSE", DAY, True, date(2026, 12, 2), None, CUTOFF),),
                                   "OK", "trade_calendar", Scope.ids("SSE")),
        equity_daily_result=ReadResult(tuple(_eq(s) for s in all_stocks), "OK", "d", Scope.ids(*all_stocks)),
        equity_basic_result=ReadResult((), "UNKNOWN", "b", Scope.ids(*all_stocks)),
        moneyflow_result=ReadResult((), "UNKNOWN", "m", Scope.ids(*all_stocks)),
        range_flow_fact_view=M01RangeFlowFactView(traded_amount_status=FieldStatus.BLOCKED,
                                                  rank_status=FieldStatus.BLOCKED),
        df07_snapshot=Df07LimitFactsSnapshot(
            "COMPLETE", DAY,
            (fact("300001.SZ", "LIMIT_UP"), fact("300002.SZ", "LIMIT_UP"),
             fact("300003.SZ"), fact("300004.SZ")),
            "b" * 64, "SSE_ONLY_UNPROVEN_FOR_SZSE_BSE", ()),
        ths_snapshot=ThsHotReasonSnapshot("COMPLETE", DAY, (), "c" * 64, ()),
        jiuyan_batch_result=ReadResult((batch,), "OK", "jiuyan", Scope.ids("batch-1")),
    )
    return req, bundle


class EngineStage2Tests(unittest.TestCase):
    def test_single_root_b2_positive_digest_v2_and_verifier(self):
        req, bundle = _engine_case()
        out = evaluate_market_recognition_from_inputs(req, bundle)
        r = out.result
        self.assertIsNotNone(r, out.handover_diagnostics)
        self.assertIsNotNone(r.b2_market_grade, r.diagnostics)
        self.assertIs(r.scope_coverage_state, ScopeCoverageState.FULL_COVERED)
        self.assertIs(r.effective_market_state, EffectiveMarketState.STRONG)
        self.assertIs(r.artifact_status, ArtifactStatus.PARTIAL)  # K 受限 E2
        self.assertEqual(r.resolved_scope.theta_cov_applied, THETA_COV_LO_HI_SENTINEL)
        self.assertTrue(r.credibility_diagnostics.thresholds_frozen)
        self.assertEqual(r.evidence_bundle.k1_limit_up_echelon.limit_up_count, 2)
        preimage = json.loads(canonical_digest_preimage(r))
        self.assertEqual(len(preimage), 29)
        self.assertIn("b2_market_grade", preimage)
        self.assertEqual(compute_content_digest(r), r.content_digest)
        ctx = make_m07_context(run_id="run-1", correlation_id="c1", trade_date=DAY, purpose=PURPOSE)
        save = build_m12_artifact_save_request(result=r, m12_context=ctx, request=req)
        self.assertEqual(save.target_scope_key, "1")
        self.assertTrue(all(e.snapshot_or_stable_ref for e in save.evidence_refs))
        verdict = M07DigestVerifier().verify_payload_and_metadata(request=save)
        self.assertTrue(verdict.is_valid, verdict.diagnostics)
        draft = replace(save, contract_version="M07-v0.1-DRAFT")
        self.assertFalse(M07DigestVerifier().verify_payload_and_metadata(request=draft).is_valid)
        tampered = replace(save, target_scope_key="2")
        self.assertFalse(M07DigestVerifier().verify_payload_and_metadata(request=tampered).is_valid)

    def test_multi_root_local_only_unknown(self):
        req, bundle = _engine_case(("1", "2"))
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        self.assertIs(r.effective_market_state, EffectiveMarketState.UNKNOWN)
        self.assertTrue(r.b2_market_grade.local_only)
        self.assertIn("SCOPE_NOT_VERIFIED", {d.code for d in r.diagnostics})

    def test_b2_blocked_without_jiuyan_binding(self):
        req, bundle = _engine_case(jiuyan_ok=False)
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        self.assertIsNone(r.b2_market_grade)
        self.assertIs(r.artifact_status, ArtifactStatus.BLOCKED)
        self.assertIs(r.scope_coverage_state, ScopeCoverageState.INSUFFICIENT_COVERAGE)
        self.assertIsNone(json.loads(canonical_digest_preimage(r))["b2_market_grade"])


class H01B2ContentIdentityTests(unittest.TestCase):
    """H-01（Codex 第1轮 High）：DF-07/THS 内容身份进自然键，集成合同 §11
    「哈希/快照变即新版本」。真实引擎+真实 DTO 行，零替身；反例只改哈希、
    事实行不变。"""

    def _run(self, df07_hash=None, ths_hash=None, members=("1",)):
        req, bundle = _engine_case(members)
        if df07_hash is not None:
            bundle = replace(bundle, df07_snapshot=replace(
                bundle.df07_snapshot, content_hash=df07_hash))
        if ths_hash is not None:
            bundle = replace(bundle, ths_snapshot=replace(
                bundle.ths_snapshot, content_hash=ths_hash))
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        self.assertIsNotNone(r.b2_market_grade, r.diagnostics)
        return req, r

    def test_df07_hash_only_change_new_study_version(self):
        _, base = self._run()
        _, changed = self._run(df07_hash="d" * 64)
        self.assertEqual(base.b2_market_grade.raw, changed.b2_market_grade.raw)
        self.assertEqual(base.b2_market_grade.dedup, changed.b2_market_grade.dedup)
        self.assertNotEqual(base.study_version, changed.study_version)
        self.assertNotEqual(base.content_digest, changed.content_digest)
        self.assertIn(f"m01:df07:2026-12-03:{'d' * 64}", changed.upstream_pinned_refs)
        self.assertIn(f"m01:ths:2026-12-03:{'c' * 64}", changed.upstream_pinned_refs)

    def test_ths_hash_only_change_new_study_version(self):
        _, base = self._run()
        _, changed = self._run(ths_hash="e" * 64)
        self.assertEqual(base.b2_market_grade.raw, changed.b2_market_grade.raw)
        self.assertNotEqual(base.study_version, changed.study_version)
        self.assertNotEqual(base.content_digest, changed.content_digest)
        self.assertIn(f"m01:ths:2026-12-03:{'e' * 64}", changed.upstream_pinned_refs)

    def test_same_input_idempotent_version_and_digest(self):
        _, a = self._run()
        _, b = self._run()
        self.assertEqual(a.study_version, b.study_version)
        self.assertEqual(a.content_digest, b.content_digest)
        self.assertEqual(a.upstream_pinned_refs, b.upstream_pinned_refs)

    def test_s2_local_rep_only_hash_change_new_version(self):
        # S2：多根只代表根解析（M04 图无根2），B2 局部产出同样绑定
        def run(df07_hash=None):
            req, bundle = _engine_case(("1", "2"))
            view = bundle.m04_official_scope_view
            bundle = replace(bundle, m04_official_scope_view=replace(
                view,
                verified_root_stock_map=(("1", ("300001.SZ", "300002.SZ", "300003.SZ")),),
                root_name_map=(("1", "根1"),)))
            if df07_hash is not None:
                bundle = replace(bundle, df07_snapshot=replace(
                    bundle.df07_snapshot, content_hash=df07_hash))
            return evaluate_market_recognition_from_inputs(req, bundle).result
        base, changed = run(), run("d" * 64)
        self.assertIs(base.scope_coverage_state, ScopeCoverageState.LOCAL_REP_ONLY)
        self.assertIsNotNone(base.b2_market_grade, base.diagnostics)
        self.assertNotEqual(base.study_version, changed.study_version)
        self.assertTrue(all(
            ref.startswith(changed.study_version)
            for ref in changed.local_representative_diagnostics.diagnostic_refs))

    def test_blocked_b2_no_fabricated_binding(self):
        # M-01 实际消费语义：韭研绑定缺失在读 DF-07 前受阻，K1 BLOCKED/
        # 无值，未实际消费 DF-07，故两源均不得伪造绑定（断言只增不删）。
        req, bundle = _engine_case(jiuyan_ok=False)
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        self.assertIsNone(r.b2_market_grade)
        k1 = r.evidence_bundle.k1_limit_up_echelon
        self.assertIs(k1.status, ArtifactStatus.BLOCKED)
        self.assertIsNone(k1.limit_up_count)
        self.assertFalse([x for x in r.upstream_pinned_refs
                          if x.startswith(("m01:df07:", "m01:ths:"))])

    def test_unresolved_no_b2_old_shape_and_verifier_passes(self):
        # 正式 36 件无 B2 UNRESOLVED 同形：原三条 upstream、无伪绑定，
        # verifier 绑定封闭只在 B2 非空时生效，不得误伤。
        req, bundle = _engine_case()
        view = bundle.m04_official_scope_view
        bundle = replace(bundle, m04_official_scope_view=replace(
            view, verified_root_stock_map=(("2", ("300004.SZ",)),),
            root_name_map=(("2", "根2"),)))
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        self.assertIsNone(r.b2_market_grade)
        self.assertIs(r.scope_coverage_state, ScopeCoverageState.UNRESOLVED_OR_CONFLICT)
        self.assertEqual(3, len(r.upstream_pinned_refs))
        self.assertFalse([x for x in r.upstream_pinned_refs
                          if x.startswith(("m01:df07:", "m01:ths:"))])
        ctx = make_m07_context(run_id="run-1", correlation_id="c1",
                               trade_date=DAY, purpose=PURPOSE)
        save = build_m12_artifact_save_request(result=r, m12_context=ctx, request=req)
        verdict = M07DigestVerifier().verify_payload_and_metadata(request=save)
        self.assertTrue(verdict.is_valid, verdict.diagnostics)

    def test_verifier_rejects_stripped_or_tampered_binding(self):
        req, r = self._run()
        ctx = make_m07_context(run_id="run-1", correlation_id="c1",
                               trade_date=DAY, purpose=PURPOSE)
        good = build_m12_artifact_save_request(result=r, m12_context=ctx, request=req)
        self.assertTrue(M07DigestVerifier().verify_payload_and_metadata(request=good).is_valid)
        for prefix in ("m01:df07:", "m01:ths:"):
            for mode in ("strip", "tamper", "extra"):
                refs = [x for x in r.upstream_pinned_refs if not x.startswith(prefix)]
                if mode == "tamper":
                    refs.append(prefix + "2026-12-03:" + "f" * 64)
                elif mode == "extra":
                    refs += [x for x in r.upstream_pinned_refs if x.startswith(prefix)]
                    refs.append(prefix + "2026-12-03:" + "f" * 64)
                # 摘要与 request/payload 全部一致重算：拒识只能来自绑定封闭本身
                bad_result = replace(r, upstream_pinned_refs=tuple(sorted(set(refs))))
                bad_result = replace(bad_result,
                                     content_digest=compute_content_digest(bad_result))
                save = build_m12_artifact_save_request(
                    result=bad_result, m12_context=ctx, request=req)
                verdict = M07DigestVerifier().verify_payload_and_metadata(request=save)
                self.assertFalse(verdict.is_valid, (prefix, mode))
                self.assertIn(prefix, verdict.diagnostics[0].message)


class M01K1OnlyDf07IdentityTests(unittest.TestCase):
    """M-01（Codex 第2轮唯一 Medium）：B2 为空但 K1 实际消费可信 DF-07
    时恰绑一条 DF-07 内容身份、THS 零条；verifier 封闭。真实引擎+真实
    DTO 行，零替身。"""

    DF07_REF = f"m01:df07:2026-12-03:{'b' * 64}"

    def _k1_only(self, mutate=None):
        req, bundle = _engine_case()
        bundle = replace(bundle, ths_snapshot=None)  # THS 未供应 -> B2 BLOCKED
        if mutate is not None:
            bundle = mutate(bundle)
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        return req, r

    def _assert_k1_only_bound(self, r, ref=None):
        self.assertIsNone(r.b2_market_grade, r.diagnostics)
        k1 = r.evidence_bundle.k1_limit_up_echelon
        self.assertIs(k1.status, ArtifactStatus.PARTIAL)
        self.assertIsNotNone(k1.limit_up_count)
        self.assertEqual([ref or self.DF07_REF],
                         [x for x in r.upstream_pinned_refs
                          if x.startswith("m01:df07:")])
        self.assertFalse([x for x in r.upstream_pinned_refs
                          if x.startswith("m01:ths:")])

    def test_ths_not_supplied_counterexample_new_version(self):
        # Mira 亲跑反例：基线 K1 2/3，只改一条 DF-07 事实行并同步改
        # content_hash 后 K1 1/3；修复前同键 m07-20261203-ab2c3e49f6da8395
        # 异摘要，修复后版本与摘要均变化且不再等于旧键。
        _, base = self._k1_only()
        def changed(bundle):
            rows = tuple(fact("300002.SZ") if x.stock_id == "300002.SZ" else x
                         for x in bundle.df07_snapshot.rows)
            return replace(bundle, df07_snapshot=replace(
                bundle.df07_snapshot, rows=rows, content_hash="d" * 64))
        _, other = self._k1_only(changed)
        self._assert_k1_only_bound(base)
        self._assert_k1_only_bound(other, f"m01:df07:2026-12-03:{'d' * 64}")
        self.assertEqual((2, 3), (base.evidence_bundle.k1_limit_up_echelon.limit_up_count,
                                  base.evidence_bundle.k1_limit_up_echelon.known_limit_denom))
        self.assertEqual((1, 3), (other.evidence_bundle.k1_limit_up_echelon.limit_up_count,
                                  other.evidence_bundle.k1_limit_up_echelon.known_limit_denom))
        self.assertNotEqual(base.study_version, other.study_version)
        self.assertNotEqual(base.content_digest, other.content_digest)
        self.assertNotIn("m07-20261203-ab2c3e49f6da8395",
                         (base.study_version, other.study_version))
        _, again = self._k1_only()
        self.assertEqual(base.study_version, again.study_version)
        self.assertEqual(base.content_digest, again.content_digest)

    def test_b2_unproduced_variants_all_bind_df07_only(self):
        # THS FAILED / THS BLOCKED / 韭研批次未供应：B2 均未产出而 K1 有值
        req, bundle = _engine_case()
        variants = {
            "ths_failed": replace(bundle, ths_snapshot=replace(
                bundle.ths_snapshot, status="FAILED")),
            "ths_blocked": replace(bundle, ths_snapshot=replace(
                bundle.ths_snapshot, status="BLOCKED")),
            "jiuyan_not_supplied": replace(bundle, jiuyan_batch_result=None),
        }
        for name, b in variants.items():
            with self.subTest(name=name):
                r = evaluate_market_recognition_from_inputs(req, b).result
                self._assert_k1_only_bound(r)

    def test_k1_unknown_and_local_rep_only_no_binding(self):
        # K1 UNKNOWN（known 分母零）：DF-07 可信但 K1 无值，不绑
        def all_unknown(bundle):
            rows = tuple(fact(x.stock_id, "UNKNOWN") for x in bundle.df07_snapshot.rows)
            return replace(bundle, df07_snapshot=replace(bundle.df07_snapshot, rows=rows))
        _, r = self._k1_only(all_unknown)
        self.assertIsNone(r.b2_market_grade)
        self.assertIs(r.evidence_bundle.k1_limit_up_echelon.status, ArtifactStatus.UNKNOWN)
        self.assertFalse([x for x in r.upstream_pinned_refs
                          if x.startswith(("m01:df07:", "m01:ths:"))])
        # LOCAL_REP_ONLY 不消费 K1（evidence 全 UNKNOWN）：无 B2 时不补绑
        req, bundle = _engine_case(("1", "2"))
        view = bundle.m04_official_scope_view
        bundle = replace(bundle, ths_snapshot=None, m04_official_scope_view=replace(
            view,
            verified_root_stock_map=(("1", ("300001.SZ", "300002.SZ", "300003.SZ")),),
            root_name_map=(("1", "根1"),)))
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        self.assertIs(r.scope_coverage_state, ScopeCoverageState.LOCAL_REP_ONLY)
        self.assertIsNone(r.b2_market_grade)
        self.assertIs(r.evidence_bundle.k1_limit_up_echelon.status, ArtifactStatus.UNKNOWN)
        self.assertFalse([x for x in r.upstream_pinned_refs
                          if x.startswith(("m01:df07:", "m01:ths:"))])

    def test_b2_produced_path_no_duplicate_df07(self):
        req, bundle = _engine_case()
        r = evaluate_market_recognition_from_inputs(req, bundle).result
        self.assertIsNotNone(r.b2_market_grade)
        self.assertEqual([self.DF07_REF], [x for x in r.upstream_pinned_refs
                                           if x.startswith("m01:df07:")])
        self.assertEqual([f"m01:ths:2026-12-03:{'c' * 64}"],
                         [x for x in r.upstream_pinned_refs
                          if x.startswith("m01:ths:")])

    def test_k1_only_evidence_ref_exact_and_verifier_passes(self):
        req, r = self._k1_only()
        ctx = make_m07_context(run_id="run-1", correlation_id="c1",
                               trade_date=DAY, purpose=PURPOSE)
        save = build_m12_artifact_save_request(result=r, m12_context=ctx, request=req)
        ev = [e for e in save.evidence_refs if e.source_system == "M01.DF07_LIMIT_FACTS"]
        self.assertEqual(1, len(ev))
        self.assertEqual(self.DF07_REF, ev[0].snapshot_or_stable_ref)
        self.assertEqual("b" * 64, ev[0].content_hash)
        verdict = M07DigestVerifier().verify_payload_and_metadata(request=save)
        self.assertTrue(verdict.is_valid, verdict.diagnostics)

    def test_verifier_rejects_k1_only_binding_tampering(self):
        req, r = self._k1_only()
        ctx = make_m07_context(run_id="run-1", correlation_id="c1",
                               trade_date=DAY, purpose=PURPOSE)
        good = build_m12_artifact_save_request(result=r, m12_context=ctx, request=req)
        self.assertTrue(M07DigestVerifier().verify_payload_and_metadata(request=good).is_valid)
        rest = [x for x in r.upstream_pinned_refs if not x.startswith("m01:df07:")]
        cases = {
            "strip": rest,
            "duplicate_same": [*r.upstream_pinned_refs, self.DF07_REF],
            "duplicate_other": [*r.upstream_pinned_refs,
                                f"m01:df07:2026-12-03:{'f' * 64}"],
            "malformed_hash": [*rest, "m01:df07:2026-12-03:xyz"],
            "malformed_upper": [*rest, f"m01:df07:2026-12-03:{'B' * 64}"],
            "wrong_date": [*rest, f"m01:df07:2026-12-02:{'b' * 64}"],
            "extra_ths": [*r.upstream_pinned_refs,
                          f"m01:ths:2026-12-03:{'c' * 64}"],
        }
        for name, refs in cases.items():
            with self.subTest(name=name):
                # 摘要与 request/payload 一致重算：拒识只能来自绑定封闭
                bad = replace(r, upstream_pinned_refs=tuple(refs))
                bad = replace(bad, content_digest=compute_content_digest(bad))
                save = build_m12_artifact_save_request(
                    result=bad, m12_context=ctx, request=req)
                verdict = M07DigestVerifier().verify_payload_and_metadata(request=save)
                self.assertFalse(verdict.is_valid, name)
        # EvidenceRef 不一致（upstream 合法、证据引用/哈希被改或剥离）
        for name, evs in {
            "ev_ref_tampered": tuple(
                replace(e, snapshot_or_stable_ref=f"m01:df07:2026-12-03:{'f' * 64}")
                if e.source_system == "M01.DF07_LIMIT_FACTS" else e
                for e in good.evidence_refs),
            "ev_hash_tampered": tuple(
                replace(e, content_hash="f" * 64)
                if e.source_system == "M01.DF07_LIMIT_FACTS" else e
                for e in good.evidence_refs),
            "ev_stripped": tuple(e for e in good.evidence_refs
                                 if e.source_system != "M01.DF07_LIMIT_FACTS"),
        }.items():
            with self.subTest(name=name):
                verdict = M07DigestVerifier().verify_payload_and_metadata(
                    request=replace(good, evidence_refs=evs))
                self.assertFalse(verdict.is_valid, name)


if __name__ == "__main__":
    unittest.main()
