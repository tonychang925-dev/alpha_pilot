"""M13 Contract v0.1 层 1 纯逻辑验收：核心 221 态逐格 + A.5 + GV-01..03。

零替身：无 mock/stub/fake/假端口/测试替身任何层。纯分类器、摘要、投影、
脱敏、渲染吃真实冻结 DTO 构造的确定性合同夹具（GV 为合同级合成向量，
不冒充真实市场数据；GV 原文含 D_M14_STUB / approved-llm-stub-v1 /
principal-*-stub 字面量，是合同合成标识、非代码替身）；服务级只测真实
M13ReportService 入口拒识，端口缺失恒 None，绝不造假上游回执、假可信
投影或获准模板冒充正向路径（纯渲染夹具模板如实标 UNAPPROVED，服务级
GA2 因此全拒）。真库拒识在 tests/integration/test_m13_real_db.py；
层 2（真实全链正向）NOT_RUN。

§6 T01..T20 覆盖/不能测登记（纯=本文件纯面，真=真库拒识件；不能测
如实列因，不冒充全覆盖）：
T01 纯 G7/G8 格+入口前置拒；不能正向：M14 AP-R26 无、OPEN-01/05、
  M13-DIGEST-v1 未注册（OPEN-10④），无 ATA 链可断。
T02 纯 R/A 轴+截面四分+省略/latest 入口拒，真：截面不存在拒；不能
  合法空/有 Live 正向：正式截面行+M14 锚无（OPEN-01/10②）。
T03 纯 A_BLK/OPEN-01 未冻结/TMP 入口拒，真：引用不存在；不能已保存
  核心各态：M14/上游真实产物链无。
T04 纯 R2/R3/R4，真：不存在 BLOCKED、latest 守卫；不能回显 ref_B/
  空回执服务级：真库按 ref 精确查，造之须替身，禁。
T05 纯绑定/来源分类；不能 AP-R26 清单正向：格式 OPEN-10①、M14 无。
T06 服务级全拒能测（无获准清单/未获准/停用/LLM 未批）；不能获准
  正向：OPEN-05，自造 APPROVED 模板=自创模板，禁。
T07 纯 D2 信念数值违约+GV 标签；不能真实 M06/M07 固定成果渲染：全链无。
T08 纯 A.4 六格+D2 遗漏+GV T1/T2 锚；服务正向同 T01 不能。
T09 纯+GV-01/02（分区白名单、自由区泄露、FM 篡改）；不能 READ 独立
  读同一 WR 载体：Draft 未能真落库（摘要未注册+typed-JSON 白名单）。
T10 服务级入口拒（盘前/延期/单模块字符串）；龙虎榜默认不纳入无槽位。
T11 纯 A_PART/披露分类；不能真实 M09 双轨固定成果：全链无。
T12 纯 D3+全内嵌核验（外链样本字符串）；不能真实获准模板渲染异常：
  OPEN-05。
T13 纯 A.2 15 态+回执补集（仅 None 补集，不造假 SAVED 回执），真：
  UNFROZEN/NOT_PUBLISHED 先拒/WR 守卫拒；不能首存/幂等/冲突正向：
  摘要注册+白名单无，INTERNAL 需 OPEN-04/10⑤。
T14 纯 A.3a/b+GV 篡改+commit guard 不可核验格；不能历史/固化序/
  原子/并发服务级：OPEN-10③ 四口全缺、OPEN-04/12-06。
T15 纯 A.5 编辑/纠偏分支+GV-02，服务级 OPEN-04 未裁 PERMISSION_DENIED；
  不能合法编辑：OPEN-04+Draft 落库+最小元数据口无。
T16 纯全格+服务级前置拒识（最小元数据口缺失先于对象资格判定，
  批准/发布 *_DENIED+NOT_ATTEMPTED，绝不先读正文）；不能「合法对象
  +未裁」服务级：合法 Draft/快照本身不可得，纯面 AP3/PB6/PB11 覆盖。
T17 纯投影绑定拒识（错目标/集合/naive/未冻结→UNKNOWN，不造假 FRESH
  正例）+latest/无权入口拒；不能合法 FRESH/STALE：M12_STALE_PROJECTION
  不存在（OPEN-02/12-06）。
T18 服务级 STRICT_PIT/naive 拒+纯 R2/A_FAIL 传播；不能读故障真触发
  到达读口：入口先卡模板/最小元数据门（真库件如实登记）。
T19 纯自洽门，真：UNFROZEN 写拒、截面不存在；不能已调用 atomic 异常/
  矛盾回执：无口，纯 A.2 格覆盖。
T20 层 1 全能测：GV-01..03 前镜像逐字节重算对合同原文哈希/字节
  （合成向量，不冒充真实样本）。

引擎小修登记（分工 D 拼装实跑时修，见 m13_report.py）：
(1) xmlns 命名空间标识符（如 GV 内嵌 SVG 的 w3.org URI）不再误判外部
    可见资源——修前 GV-01 H_v1 与内嵌 SVG 图表恒 D3/非内嵌；
(2) classify_disclosure / stale_axis 轴外输入改 ValueError（修前前者
    静默落 INTERNAL_AUDIT_ONLY、后者 KeyError）；
(3) 生成阻断/WR 保存失败响应的 viewing_surface_preview_banner_required
    改 False（DTO 明文：有效草稿恒 True、阻断/失败恒 False）。
"""

from __future__ import annotations

import hashlib
import inspect
import itertools
import unittest
from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext

from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    AssetCategory,
    AuthorityClass,
    DependencyHandoverVerdict,
    ExecutionMode,
)
from core.contracts.m13 import (
    ApprovalActionOutcome,
    ApprovalState,
    ApprovedSlotCriticalityEntry,
    ApprovedSnapshotRequest,
    ApprovedSnapshotSavePayload,
    ApprovedTemplateDescriptor,
    AssetDeliveryMode,
    AudienceView,
    DimensionSnapshotOrderEntry,
    DimensionSnapshotOrderProjection,
    DisclosureItem,
    DisclosureTier,
    EditActionOutcome,
    EmbeddedChartEntry,
    EpistemicLayer,
    GenerationMode,
    M13DiagnosticCode as DC,
    M13OperationKind,
    M13RequestContext,
    M13VerifiedCallerPrincipal,
    ObjectHistoryQueryProjection,
    PinnedRefDigestAnchor,
    PublishActionOutcome,
    PublishAuthorizationRecord,
    PublishAuthorizationRequest,
    PublishAuthorizationSavePayload,
    PublishState,
    ReadViewOutcome,
    ReferralActionOutcome,
    ReportDocumentModel,
    ReportDraftSavePayload,
    ReportGateStatus,
    ReportGenerationRequest,
    ReportSectionBlock,
    ReportSynthesisEditRequest,
    ReportType,
    ReportViewReadRequest,
    SectionDomain,
    SlotCriticality,
    SlotVerificationRecord,
    SlotVerificationVerdict,
    StaleCheckActionOutcome,
    StaleCheckProjection,
    StaleProjectionCheckRequest,
    StaleStatus,
    StatementCategory,
    SynthesisTextEditPatch,
    T3SuppressionEntry,
    TemplateApprovalStatus,
    UpstreamCorrectionReferralRequest,
    WrCommitConflictKind,
    WrRecordNamespace,
    ZeroLiveVerificationStatus,
)
from engines.support_engine.m13_report import (
    AP_R26_PAYLOAD_SHAPE_FROZEN,
    A_SRC_STATES,
    D_REND_STATES,
    M13DigestError,
    M13ReportService,
    R_READ_STATES,
    S_STALE_STATES,
    T3LeakProbes,
    approval_preimage,
    canonical_json,
    classify_approval,
    classify_disclosure,
    classify_edit_gate,
    classify_generation,
    classify_generation_precondition,
    classify_publish,
    classify_read_gate,
    classify_read_state,
    classify_receipt,
    classify_referral_gate,
    classify_render_state,
    classify_source_state,
    classify_stale_gate,
    classify_wr_precondition,
    classify_wr_save,
    classify_zero_live,
    compute_content_digest,
    compute_full_model_digest,
    compute_pm_digest,
    declared_slot_scope,
    declared_t3_probes,
    digest_of,
    draft_preimage,
    evidence_allowlist,
    full_model_preimage,
    html_integrity_hash,
    inline_html_ok,
    is_illegal_withheld,
    normalize_payload,
    project_audience,
    publish_history_state,
    publish_snapshot_binding_ok,
    projected_model_preimage,
    publish_preimage,
    render_report,
    root_handover_outcome,
    slot_criticality_for,
    slot_scope_binding_ok,
    stale_axis,
    target_digest_ok,
    verify_snapshot_order,
    verify_stale_projection,
)

DAY = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc)
ROOT = "cw:M14:AP_R26_POST_MARKET_RESULT_SET:2026-12-03:r26-v1"
M03_REF = "rw:M03:M03_OBJECT_RESULT:600519.SH:2026-12-03:v1"
M05_REF = "rw:M05:FIXED_CANDIDATE_SET:2026-12-03:m05-20261203-v1"
D_M05 = "826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9"
D_M05_TAMPERED = "aa243e1df77c707e47833f078bbdcd7e6b195143c59bc99fd9aaff2b35534368"
D_M03 = "4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399"
D_M14 = "8f076dacffe3b7d15f439d499b6027f52ecf5fe5516d38ec0a371f13626c1b9b"
SVG = ('<svg id="chart-market-breadth" xmlns="http://www.w3.org/2000/svg" '
       'width="120" height="40"><rect x="0" y="10" width="80" height="20"/></svg>')
H_V1 = '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>盘后复盘 2026-12-03</title></head><body><section data-slot="market_overview" data-layer="EVIDENCE"><h1>市场概览</h1><svg id="chart-market-breadth" xmlns="http://www.w3.org/2000/svg" width="120" height="40"><rect x="0" y="10" width="80" height="20"/></svg></section><section data-slot="leader_evidence" data-layer="EVIDENCE" data-evidence-anchor="EV-LEADER-01"><p>正式龙头证据引用：600519.SH</p></section><section data-slot="belief_layer" data-layer="BELIEF"><p data-tag="REFERENCE_DISPLAY_ONLY">市场认可五项代理仅参考展示</p></section><section data-slot="pool_summary" data-layer="EVIDENCE"><p>强势股池汇总：在池=5，新进=1，退出=0，ELIGIBLE=1；独立二连板观察=2</p></section><section data-slot="synthesis_text" data-category="REPORT_SYNTHESIS_TEXT"><p>当日市场结构平稳，主线与核心证据已按固定版本组织。</p></section><section data-slot="disclosure_t1" data-tier="T1_BODY_CRITICAL"><p>口径声明：CURRENT_READ；F10=SOURCE_RETIRED；M02首期延期项OUT_OF_PHASE1A_GATE。</p></section><section data-slot="disclosure_t2" data-tier="T2_APPENDIX_GENERAL"><p>附录局限：非SSE技术形态BLOCKED。</p></section></body></html>'
TEXT_V1 = "当日市场结构平稳，主线与核心证据已按固定版本组织。"
TEXT_V2 = "当日市场结构平稳，主线与核心证据已按固定版本组织，复核说明已补充。"


def block(domain, slot, layer, category, payload, *, tier=DisclosureTier.T1_BODY_CRITICAL,
          refs=(ROOT,), anchor=None):
    return ReportSectionBlock(domain, slot, layer, category, tier, refs, anchor, payload)


def gv_model(text=TEXT_V1):
    """合同 GV-01 ReportDocumentModel 原件（真实 DTO，合成向量）。"""
    E, B, S = (EpistemicLayer.EVIDENCE_LAYER, EpistemicLayer.BELIEF_LAYER,
               EpistemicLayer.SYNTHESIS_AND_DISCLOSURE)
    disclosures = (
        DisclosureItem("CURRENT_READ_BOUNDARY", DisclosureTier.T1_BODY_CRITICAL,
                       "M14_AP_R26_ROOT", "GLOBAL", "Phase1A唯一口径CURRENT_READ", (ROOT,)),
        DisclosureItem("F10_SOURCE_RETIRED", DisclosureTier.T1_BODY_CRITICAL,
                       "M02_MARKET_ENV", "MARKET_OVERVIEW", "F10退役不替代", (ROOT,)),
        DisclosureItem("M02_OUT_OF_PHASE1A_GATE", DisclosureTier.T1_BODY_CRITICAL,
                       "M02_MARKET_ENV", "MARKET_OVERVIEW", "M02首期延期项", (ROOT,)),
        DisclosureItem("M03_NON_SSE_BLOCKED", DisclosureTier.T2_APPENDIX_GENERAL,
                       "M03_TECH", "LEADER_AND_POOL", "非SSE技术形态BLOCKED", (M03_REF,)))
    sections = (
        block(SectionDomain.CROSS_LAYER_SYNTHESIS, "synthesis_text", S,
              StatementCategory.REPORT_SYNTHESIS_TEXT, {"text": text}),
        block(SectionDomain.LEADER_AND_POOL, "leader_evidence", E,
              StatementCategory.FORMAL_DOMAIN_CONCLUSION, {"symbols": ["600519.SH"]},
              refs=(M03_REF,), anchor="EV-LEADER-01"),
        block(SectionDomain.LEADER_AND_POOL, "pool_summary", E,
              StatementCategory.VERIFIED_FACT,
              {"eligible": 1, "entered": 1, "exited": 0, "in_pool": 5, "two_board_watch": 2}),
        block(SectionDomain.MAINLINE_REVIEW, "belief_layer", B,
              StatementCategory.UNCONFIRMED_SUGGESTION_OR_CANDIDATE,
              {"display_tag": "REFERENCE_DISPLAY_ONLY", "proxy_count": 5}, refs=(M05_REF,)))
    return ReportDocumentModel(
        ReportType.POST_MARKET_REVIEW, AudienceView.CLIENT_FACING, DAY, CUTOFF,
        "CURRENT_READ", sections,
        (T3SuppressionEntry("INTERNAL_DECISION_GRID", "M08_M10_DECISION_GRID", 2),
         T3SuppressionEntry("STRONG_STOCK_FULL_LIST", "M11_POOL", 5)),
        (), GenerationMode.DETERMINISTIC_TEMPLATE,
        deferred_and_open_disclosures=disclosures)


def gv_draft(model=None, html=H_V1, version="pmr-20261203-client-v1", parent=None):
    model = gv_model() if model is None else model
    return ReportDraftSavePayload(
        WrRecordNamespace.REPORT_DRAFT, ReportType.POST_MARKET_REVIEW,
        AudienceView.CLIENT_FACING, DAY, CUTOFF, "CURRENT_READ", version, parent,
        ReportGateStatus.PARTIAL_WITH_DISCLOSURE, ApprovalState.NOT_APPROVED,
        PublishState.NOT_PUBLISHED, True, "0" * 64,  # 自身摘要不入前镜像
        compute_pm_digest(model), compute_full_model_digest(model), model,
        html.encode("utf-8"), AssetDeliveryMode.INLINE_ONLY, True,
        (EmbeddedChartEntry("chart-market-breadth", "INLINE_SVG",
                            hashlib.sha256(SVG.encode()).hexdigest()),),
        html_integrity_hash(html.encode("utf-8")), "TPL_PMR_CLIENT_HTML", "1.0.0",
        "M13-SCHEMA-v0.1", ROOT, (ROOT, M03_REF, M05_REF),
        (PinnedRefDigestAnchor("M03_TECH", "600519.SH", M03_REF, D_M03),
         PinnedRefDigestAnchor("M05_CANDIDATE", "MARKET_WIDE", M05_REF, D_M05),
         PinnedRefDigestAnchor("M14_AP_R26_ROOT", "MARKET_WIDE", ROOT, D_M14)),
        ("CURRENT_READ_BOUNDARY", "F10_SOURCE_RETIRED", "M02_OUT_OF_PHASE1A_GATE"),
        ("M03_NON_SSE_BLOCKED",), model.t3_suppression_manifest,
        GenerationMode.DETERMINISTIC_TEMPLATE)


def template(**over):
    # 纯渲染夹具：如实 UNAPPROVED（OPEN-05 无获准清单，绝不自造获准模板）
    base = dict(template_id="TPL_PMR_CLIENT_HTML", template_version="1.0.0",
                schema_version="M13-SCHEMA-v0.1",
                approval_status=TemplateApprovalStatus.UNAPPROVED,
                supported_report_type=ReportType.POST_MARKET_REVIEW,
                supported_audience_view=AudienceView.CLIENT_FACING,
                required_disclosure_anchors=("CURRENT_READ_BOUNDARY", "F10_SOURCE_RETIRED",
                                             "M02_OUT_OF_PHASE1A_GATE", "M03_NON_SSE_BLOCKED"),
                client_redaction_policy_version="redact-v1")
    return ApprovedTemplateDescriptor(**{**base, **over})


class Test221States(unittest.TestCase):
    def test_a1_62(self):
        self.assertEqual("GA1", classify_generation_precondition(False, True))
        self.assertEqual("GA1", classify_generation_precondition(False, False))  # GA1>GA2
        self.assertEqual("GA2", classify_generation_precondition(True, False))
        self.assertEqual("GA3", classify_generation_precondition(True, True))  # 通过态不计终态
        cells = [classify_generation(r, a, d) for r in R_READ_STATES
                 for a in A_SRC_STATES for d in D_REND_STATES]
        self.assertEqual(60, len(cells))
        self.assertEqual({"G1": 15, "G2": 30, "G3": 3, "G4": 6, "G5": 2, "G6": 2,
                          "G7": 1, "G8": 1}, dict(Counter(c.cell for c in cells)))
        G = ReportGateStatus
        key = {("R2", "A_FULL", "D1"): ("G1", G.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED),
               ("R3", "A_FULL", "D1"): ("G2", G.BLOCKED_OR_INCOMPLETE,
                                        DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE),
               ("R4", "A_FAIL", "D3"): ("G2", G.BLOCKED_OR_INCOMPLETE,
                                        DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH),
               ("R1", "A_FAIL", "D1"): ("G3", G.REPORT_FAILED, DC.M13_CORE_SLOT_UPSTREAM_FAILED),
               ("R1", "A_ALL_NE", "D1"): ("G4", G.BLOCKED_OR_INCOMPLETE,
                                          DC.M13_CORE_SLOT_BLOCKED_OR_ABSENT_OR_ILLEGAL_WITHHELD),
               ("R1", "A_FULL", "D3"): ("G5", G.REPORT_FAILED,
                                        DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE),
               ("R1", "A_PART", "D2"): ("G6", G.BLOCKED_OR_INCOMPLETE,
                                        DC.REQUIRED_DISCLOSURE_OMITTED),
               ("R1", "A_PART", "D1"): ("G7", G.PARTIAL_WITH_DISCLOSURE, None),
               ("R1", "A_FULL", "D1"): ("G8", G.GENERATED, None)}
        for axes, want in key.items():
            c = classify_generation(*axes)
            self.assertEqual(want, (c.cell, c.outcome, c.code), axes)
        self.assertEqual("R2", classify_read_state(technical_failed=True, bad_shape=True,
                                                   binding_mismatch=True))
        self.assertEqual("R3", classify_read_state(technical_failed=False, bad_shape=True,
                                                   binding_mismatch=True))
        self.assertEqual("R4", classify_read_state(technical_failed=False, bad_shape=False,
                                                   binding_mismatch=True))
        self.assertEqual("R1", classify_read_state(technical_failed=False, bad_shape=False,
                                                   binding_mismatch=False))
        self.assertEqual("D3", classify_render_state(d3_failed=True, d2_omitted=True))
        self.assertEqual("D2", classify_render_state(d3_failed=False, d2_omitted=True))
        self.assertEqual("D1", classify_render_state(d3_failed=False, d2_omitted=False))

    def test_a2_15(self):
        self.assertEqual(["WA0", "WA1", "WA2", "WA3"],
                         [classify_wr_precondition(attempted=a, precondition_ok=b, auth_ok=c)
                          for a, b, c in ((False, 1, 1), (True, False, 1),
                                          (True, True, False), (True, True, True))])
        entries = (M13OperationKind.GENERATE_REPORT, M13OperationKind.EDIT_SYNTHESIS_TEXT,
                   M13OperationKind.APPROVE_SNAPSHOT, M13OperationKind.PUBLISH_AUTHORIZATION)
        for e in entries:  # 15 态 = WA0..2 + 12 格，逐入口终态精确
            count = 0
            o = classify_wr_save(e, "WA0"); count += 1
            self.assertEqual((SaveStatus.NOT_ATTEMPTED, "NOT_ATTEMPTED", False),
                             (o.wr_save_status, o.outcome, o.force_report_failed))
            o = classify_wr_save(e, "WA1", failure_kind="DIGEST_VERIFIER_UNFROZEN"); count += 1
            self.assertEqual((SaveStatus.SAVE_FAILED, DC.M12_DIGEST_VERIFIER_UNFROZEN),
                             (o.wr_save_status, o.code))
            o = classify_wr_save(e, "WA2", failure_kind="READONLY"); count += 1
            self.assertEqual((SaveStatus.SAVE_FAILED, DC.M12_READONLY_MODE_WRITE_DENIED),
                             (o.wr_save_status, o.code))
            for h, k, r in itertools.product(("HS1", "HS2"), ("KV1", "KV2", "KV3"),
                                             ("RC1", "RC2")):
                o = classify_wr_save(e, "WA3", h_store=h, k_ver=k, r_check=r); count += 1
                saved = h == "HS1" and k in ("KV1", "KV2") and r == "RC1"
                self.assertEqual(SaveStatus.SAVED if saved else SaveStatus.SAVE_FAILED,
                                 o.wr_save_status, (e, h, k, r))
                self.assertEqual(saved and k == "KV2", o.idempotent_reused)
                # 仅 GENERATE 已调用失败强制 REPORT_FAILED，批准/发布绝不
                self.assertEqual(not saved and e is M13OperationKind.GENERATE_REPORT,
                                 o.force_report_failed, (e, h, k, r))
            self.assertEqual(15, count)
        # WA1 commit guard 不可核验：未调用写口 NOT_ATTEMPTED
        for e, code in ((M13OperationKind.APPROVE_SNAPSHOT, DC.APPROVAL_COMMIT_GUARD_UNVERIFIABLE),
                        (M13OperationKind.PUBLISH_AUTHORIZATION, DC.PUBLISH_COMMIT_GUARD_UNVERIFIABLE)):
            o = classify_wr_save(e, "WA1", failure_kind="COMMIT_GUARD_UNVERIFIABLE")
            self.assertEqual((SaveStatus.NOT_ATTEMPTED, code), (o.wr_save_status, o.code))
        # WA2 AUTH_GUARD：非生成 PERMISSION_DENIED 且保留 SAVE_FAILED 事实
        o = classify_wr_save(M13OperationKind.APPROVE_SNAPSHOT, "WA2", failure_kind="AUTH_GUARD")
        self.assertEqual(("PERMISSION_DENIED", SaveStatus.SAVE_FAILED), (o.outcome, o.wr_save_status))
        # KV3 冲突分流
        cases = ((M13OperationKind.APPROVE_SNAPSHOT, WrCommitConflictKind.ALREADY_APPROVED,
                  "APPROVAL_CONFLICT_ALREADY_APPROVED"),
                 (M13OperationKind.PUBLISH_AUTHORIZATION, WrCommitConflictKind.ALREADY_PUBLISHED,
                  "PUBLISH_CONFLICT_ALREADY_PUBLISHED"),
                 (M13OperationKind.PUBLISH_AUTHORIZATION,
                  WrCommitConflictKind.SUPERSEDED_BY_NEWER_APPROVAL, "PUBLISH_DENIED"),
                 (M13OperationKind.EDIT_SYNTHESIS_TEXT, None, "VERSION_CONFLICT"))
        for e, kind, want in cases:
            o = classify_wr_save(e, "WA3", h_store="HS1", k_ver="KV3", r_check="RC2",
                                 conflict_kind=kind)
            self.assertEqual(want, o.outcome)
        self.assertEqual("RC2", classify_receipt(None, "0" * 64))  # 补集，不造假回执

    def test_a3a_54(self):
        cells = [classify_approval(d, h, s, q) for d in ("DE1", "DE2", "DE3")
                 for h in ("HA1", "HA2", "HA3") for s in S_STALE_STATES for q in ("AA1", "AA2")]
        self.assertEqual(54, len(cells))
        self.assertEqual({"AP1": 18, "AP2": 18, "AP3": 9, "AP4a": 3, "AP4b": 3,
                          "AP5": 1, "AP6": 1, "AP7": 1}, dict(Counter(c.cell for c in cells)))
        O = ApprovalActionOutcome
        self.assertEqual(O.APPROVAL_DENIED, classify_approval("DE3", "HA2", "SS1", "AA1").outcome)
        self.assertEqual(DC.APPROVAL_DENIED_INTERNAL_PREVIEW,
                         classify_approval("DE2", "HA1", "SS1", "AA1",
                                           internal_preview=True).code)
        self.assertEqual(DC.INVALID_BINDING, classify_approval("DE2", "HA1", "SS1", "AA1").code)
        # 权限门不豁免重放；重放不受 STALE 阻断；SS3 拦新批
        self.assertEqual(O.PERMISSION_DENIED, classify_approval("DE1", "HA2", "SS1", "AA2").outcome)
        self.assertEqual(O.APPROVED_SNAPSHOT_IDEMPOTENT_REUSED,
                         classify_approval("DE1", "HA2", "SS2", "AA1").outcome)
        self.assertEqual(O.APPROVAL_BLOCKED_STALE_UNKNOWN,
                         classify_approval("DE1", "HA1", "SS3", "AA1").outcome)
        self.assertEqual(O.APPROVED_SNAPSHOT_CREATED,
                         classify_approval("DE1", "HA1", "SS1", "AA1").outcome)

    def test_a3b_84(self):
        combos = ([("HP1", r) for r in ("RP0", "RP1", "RP3")]
                  + [("HP2", r) for r in ("RP0", "RP1", "RP2", "RP3")])
        cells = [classify_publish(sn, h, r, s) for sn in ("SN1a", "SN1b", "SN2", "SN3")
                 for h, r in combos for s in S_STALE_STATES]
        self.assertEqual(84, len(cells))  # 合同 84，非设计朴素 96
        self.assertEqual({"PB1a": 6, "PB1b": 15, "PB2a": 6, "PB2b": 15, "PB2c": 3,
                          "PB2d": 6, "PB3": 2, "PB4": 2, "PB5": 2, "PB6": 6, "PB7a": 6,
                          "PB7b": 3, "PB7c": 3, "PB8": 1, "PB9": 1, "PB10": 1,
                          "PB11": 3, "PB12": 1, "PB13": 1, "PB14": 1},
                         dict(Counter(c.cell for c in cells)))
        with self.assertRaises(ValueError):  # (HP1,RP2) 语义矛盾物理剔除
            classify_publish("SN1a", "HP1", "RP2", "SS1")
        O = PublishActionOutcome
        self.assertEqual(O.PUBLISH_IDEMPOTENT_REUSED,  # RP2 不受 STALE/取代阻断
                         classify_publish("SN1b", "HP2", "RP2", "SS2").outcome)
        self.assertEqual(O.PUBLISHED_STALE_UNKNOWN,
                         classify_publish("SN1b", "HP2", "RP0", "SS3").outcome)
        self.assertEqual(DC.SUPERSEDE_ORDER_UNVERIFIABLE,
                         classify_publish("SN1b", "HP2", "RP0", "SS3", superseded=False).code)
        self.assertEqual(DC.SNAPSHOT_SUPERSEDE_ORDER_UNVERIFIABLE,
                         classify_publish("SN1b", "HP1", "RP1", "SS1", superseded=False).code)
        self.assertEqual(O.PUBLISH_BLOCKED_STALE_UNKNOWN,
                         classify_publish("SN1a", "HP1", "RP1", "SS3").outcome)
        self.assertEqual(O.PUBLISHED, classify_publish("SN1a", "HP1", "RP1", "SS1").outcome)
        self.assertEqual(O.PERMISSION_DENIED, classify_publish("SN1a", "HP1", "RP3", "SS1").outcome)

    def test_a4_6_and_total_and_axis_out(self):
        got = {(t, a): classify_disclosure(t, a)
               for t in DisclosureTier for a in AudienceView}
        self.assertEqual(6, len(got))
        self.assertEqual("BODY_REQUIRED", got[(DisclosureTier.T1_BODY_CRITICAL,
                                                AudienceView.CLIENT_FACING)])
        self.assertEqual("APPENDIX_REQUIRED", got[(DisclosureTier.T2_APPENDIX_GENERAL,
                                                    AudienceView.INTERNAL_PREVIEW)])
        self.assertEqual("STRIP_AND_ZERO_LEAK_ASSERT",
                         got[(DisclosureTier.T3_INTERNAL_ONLY, AudienceView.CLIENT_FACING)])
        self.assertEqual("INTERNAL_AUDIT_ONLY",
                         got[(DisclosureTier.T3_INTERNAL_ONLY, AudienceView.INTERNAL_PREVIEW)])
        self.assertEqual(221, 62 + 15 + 54 + 84 + 6)
        bad = (lambda: classify_generation("R9", "A_FULL", "D1"),
               lambda: classify_generation("R1", "A_X", "D1"),
               lambda: classify_generation("R1", "A_FULL", "D9"),
               lambda: classify_wr_save(M13OperationKind.READ_REPORT_VIEW, "WA0"),
               lambda: classify_wr_save(M13OperationKind.GENERATE_REPORT, "WA9"),
               lambda: classify_wr_save(M13OperationKind.GENERATE_REPORT, "WA3",
                                        h_store="HS9", k_ver="KV1", r_check="RC1"),
               lambda: classify_approval("DE9", "HA1", "SS1", "AA1"),
               lambda: classify_approval("DE1", "HA1", "SS9", "AA1"),
               lambda: classify_publish("SN9", "HP1", "RP0", "SS1"),
               lambda: classify_publish("SN1a", "HP1", "RP9", "SS1"),
               lambda: classify_disclosure("T1_BODY_CRITICAL", AudienceView.CLIENT_FACING),
               lambda: classify_disclosure(DisclosureTier.T1_BODY_CRITICAL, "CLIENT_FACING"),
               lambda: stale_axis("FRESH"))
        for fn in bad:
            with self.assertRaises(ValueError):
                fn()

    def test_44_diagnostic_codes_closed(self):
        want = {
            "M13_INVALID_REQUEST_OR_CONTEXT", "M13_INVALID_READ_SEMANTICS",
            "M13_UNSUPPORTED_REPORT_TYPE", "M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN",
            "PERMISSION_DENIED_INTERNAL_PREVIEW", "PERMISSION_DENIED",
            "TEMPLATE_UNAPPROVED_OR_MISMATCH", "M13_M12_READ_TECHNICAL_FAILED",
            "M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE",
            "M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH", "M13_CORE_SLOT_UPSTREAM_FAILED",
            "M13_CRITICALITY_UNVERIFIED_OR_UNDECIDED",
            "M13_CORE_SLOT_BLOCKED_OR_ABSENT_OR_ILLEGAL_WITHHELD",
            "NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE", "CLIENT_REDACTION_LEAK_DETECTED",
            "REQUIRED_DISCLOSURE_OMITTED", "IMMUTABLE_DOMAIN_FACT_EDIT_DENIED",
            "EDIT_PERSISTENCE_ANCHOR_MISSING_OR_MISMATCH", "REDACTION_PROBE_REBUILD_FAILED",
            "REDACTION_PROBE_SOURCE_UNAVAILABLE", "M13_REFERRAL_UPSTREAM_REF_NOT_ANCHORED",
            "GATE_BLOCKED_OR_FAILED", "APPROVAL_DENIED_INTERNAL_PREVIEW", "INVALID_BINDING",
            "APPROVAL_CONFLICT_ALREADY_APPROVED", "APPROVAL_BLOCKED_STALE",
            "APPROVAL_BLOCKED_STALE_UNKNOWN", "APPROVAL_COMMIT_GUARD_UNVERIFIABLE",
            "VERSION_CONFLICT", "INTERNAL_PREVIEW", "UNAPPROVED_DRAFT",
            "SNAPSHOT_BINDING_MISMATCH", "SNAPSHOT_SUPERSEDED_BY_NEWER_APPROVAL",
            "SNAPSHOT_SUPERSEDE_ORDER_UNVERIFIABLE", "ALREADY_PUBLISHED_AND_SUPERSEDED",
            "PUBLISH_CONFLICT_ALREADY_PUBLISHED", "PUBLISH_BLOCKED_STALE",
            "PUBLISH_BLOCKED_STALE_UNKNOWN", "PUBLISH_COMMIT_GUARD_UNVERIFIABLE",
            "SUPERSEDED_BY_NEWER_SNAPSHOT", "SUPERSEDE_ORDER_UNVERIFIABLE",
            "M12_READONLY_MODE_WRITE_DENIED", "M12_DIGEST_VERIFIER_UNFROZEN",
            "M13_WR_SAVE_FAILED"}
        self.assertEqual(44, len(want))
        self.assertEqual(want, {c.value for c in DC})
        self.assertTrue(all(c.name == c.value for c in DC))

    def test_a5_gates(self):
        ok = dict(context_ok=True, permission_ok=True, technical_failed=False, target_ok=True)
        self.assertIsNone(classify_read_gate(**ok))
        for over, outcome in ((dict(context_ok=False), ReadViewOutcome.BLOCKED_OR_INCOMPLETE),
                              (dict(permission_ok=False), ReadViewOutcome.PERMISSION_DENIED),
                              (dict(technical_failed=True), ReadViewOutcome.REPORT_FAILED),
                              (dict(target_ok=False), ReadViewOutcome.BLOCKED_OR_INCOMPLETE)):
            self.assertEqual(outcome, classify_read_gate(**{**ok, **over}).outcome)
        # 首命中短路：上下文坏+无权仍上下文
        self.assertEqual(DC.M13_INVALID_REQUEST_OR_CONTEXT,
                         classify_read_gate(**{**ok, "context_ok": False,
                                               "permission_ok": False}).code)
        self.assertEqual(StaleCheckActionOutcome.PERMISSION_DENIED,
                         classify_stale_gate(**{**ok, "permission_ok": False}).outcome)
        self.assertIsNone(classify_referral_gate(**ok, anchored=True, producer_ok=True))
        self.assertEqual(DC.M13_REFERRAL_UPSTREAM_REF_NOT_ANCHORED,
                         classify_referral_gate(**ok, anchored=False, producer_ok=True).code)
        self.assertEqual(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                         classify_referral_gate(**ok, anchored=True, producer_ok=False).code)
        e = dict(ok, version_reused=False, anchor_ok=True, facts_untouched=True,
                 probe_technical_failed=False, probe_source_ok=True, d_rend="D1")
        self.assertIsNone(classify_edit_gate(**e))
        branches = ((dict(context_ok=False), EditActionOutcome.BLOCKED_OR_INCOMPLETE),
                    (dict(permission_ok=False), EditActionOutcome.PERMISSION_DENIED),
                    (dict(technical_failed=True), EditActionOutcome.REPORT_FAILED),
                    (dict(target_ok=False), EditActionOutcome.BLOCKED_OR_INCOMPLETE),
                    (dict(version_reused=True), EditActionOutcome.VERSION_CONFLICT),
                    (dict(anchor_ok=False), EditActionOutcome.BLOCKED_OR_INCOMPLETE),
                    (dict(facts_untouched=False),
                     EditActionOutcome.IMMUTABLE_DOMAIN_FACT_EDIT_DENIED),
                    (dict(probe_technical_failed=True), EditActionOutcome.REPORT_FAILED),
                    (dict(probe_source_ok=False), EditActionOutcome.BLOCKED_OR_INCOMPLETE),
                    (dict(d_rend="D3"), EditActionOutcome.REPORT_FAILED),
                    (dict(d_rend="D2"), EditActionOutcome.BLOCKED_OR_INCOMPLETE))
        for over, outcome in branches:
            self.assertEqual(outcome, classify_edit_gate(**{**e, **over}).outcome, over)
        self.assertEqual(DC.REDACTION_PROBE_SOURCE_UNAVAILABLE,
                         classify_edit_gate(**{**e, "probe_source_ok": False}).code)
        self.assertEqual(ReferralActionOutcome.REPORT_FAILED,
                         classify_referral_gate(**{**ok, "technical_failed": True},
                                                anchored=True, producer_ok=True).outcome)


def record(crit=SlotCriticality.REQUIRED_CORE, status=ArtifactStatus.COMPLETE,
           elig=PublishEligibility.PUBLISHABLE,
           verdict=DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE, **over):
    base = dict(slot_id="M02_MARKET_ENV", target_scope_key="MARKET_WIDE",
                slot_criticality=crit, requested_ref="rw:M02:X:v1", echoed_ref="rw:M02:X:v1",
                ap_r26_expected_digest="0" * 64, asset_category=AssetCategory.CORE_AUTHORITATIVE,
                authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                producer_module="M02", artifact_kind="X", read_status=ArtifactStatus.COMPLETE,
                save_status=SaveStatus.SAVED, upstream_artifact_status=status,
                upstream_publish_eligibility=elig, upstream_content_digest="0" * 64,
                handover_edge_verdict=verdict, handover_illegal_withheld=False,
                is_not_provided_in_ap_r26=False,
                verification_verdict=SlotVerificationVerdict.VERIFIED_OK)
    return SlotVerificationRecord(**{**base, **over})


class TestSourceAndLive(unittest.TestCase):
    def test_source_state_p1_p5(self):
        Z, V = ZeroLiveVerificationStatus, SlotVerificationVerdict
        f = lambda recs, live=Z.VERIFIED_HAS_LIVE, content=True: classify_source_state(
            recs, live, has_independent_effective_content=content)
        self.assertEqual("A_FAIL", f((record(
            status=ArtifactStatus.FAILED,
            verification_verdict=V.FAILED_CORE_UPSTREAM),),
            Z.REJECTED_INVALID))  # P1 先行
        self.assertEqual("A_BLK", f((record(SlotCriticality.CRITICALITY_UNVERIFIED_OR_UNDECIDED),)))
        self.assertEqual("A_BLK", f((record(), record(
            SlotCriticality.NON_CORE_OPTIONAL,
            verification_verdict=V.BLOCKED_ILLEGAL_WITHHELD))))
        self.assertEqual("A_BLK", f((record(
            requested_ref=None, is_not_provided_in_ap_r26=True,
            verification_verdict=V.BLOCKED_CORE_NOT_PROVIDED_OR_ABSENT),)))
        # 阶段4：受限 BLOCKED/UNKNOWN 与权威 skipped 不再一刀切 A_BLK。
        restricted = record(status=ArtifactStatus.BLOCKED,
                            elig=PublishEligibility.WITHHELD,
                            verdict=DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
                            verification_verdict=V.RESTRICTED_INTERNAL_DISCLOSURE)
        self.assertEqual("A_PART", f((record(), restricted)))
        self.assertEqual("A_ALL_NE", f((restricted,), content=False))
        skipped = record(requested_ref=None, upstream_artifact_status=None,
                         upstream_publish_eligibility=None,
                         handover_edge_verdict=None,
                         verification_verdict=V.AUTHORITATIVE_SKIPPED_LIVE_EXISTING)
        self.assertEqual("A_PART", f((record(), skipped)))
        self.assertEqual("A_BLK", f((record(SlotCriticality.NON_CORE_OPTIONAL),)))
        self.assertEqual("A_PART", f((record(),), Z.VERIFIED_ZERO_LIVE))
        self.assertEqual("A_PART", f((record(),), Z.LIVE_SNAPSHOT_UNKNOWN))
        self.assertEqual("A_PART", f((record(), record(
            SlotCriticality.NON_CORE_OPTIONAL, requested_ref=None,
            is_not_provided_in_ap_r26=True, upstream_artifact_status=None,
            upstream_publish_eligibility=None, handover_edge_verdict=None,
            verification_verdict=V.NOT_PROVIDED_NON_CORE))))
        self.assertEqual("A_FULL", f((record(),)))

    def test_criticality_and_zero_live_and_withheld(self):
        Z = ZeroLiveVerificationStatus
        entry = ApprovedSlotCriticalityEntry(
            "S1", "M02", "K", "MARKET_WIDE", SlotCriticality.REQUIRED_CORE,
            SlotCriticality.NON_CORE_OPTIONAL)
        u = SlotCriticality.CRITICALITY_UNVERIFIED_OR_UNDECIDED
        self.assertEqual(u, slot_criticality_for(entry, Z.VERIFIED_HAS_LIVE, policy_frozen=False))
        self.assertEqual(u, slot_criticality_for(None, Z.VERIFIED_HAS_LIVE, policy_frozen=True))
        self.assertEqual(SlotCriticality.REQUIRED_CORE,  # UNKNOWN 强制按有 Live 从严
                         slot_criticality_for(entry, Z.LIVE_SNAPSHOT_UNKNOWN, policy_frozen=True))
        self.assertEqual(SlotCriticality.NON_CORE_OPTIONAL,
                         slot_criticality_for(entry, Z.VERIFIED_ZERO_LIVE, policy_frozen=True))
        zl = lambda **kw: classify_zero_live(**{
            "technical_failed": False, "shape_ok": True, "binding_ok": True,
            "read_status": ArtifactStatus.COMPLETE, "is_verified_legal_empty": True, **kw})
        self.assertEqual(Z.VERIFIED_ZERO_LIVE, zl())
        self.assertEqual(Z.VERIFIED_HAS_LIVE, zl(is_verified_legal_empty=False))
        self.assertEqual(Z.LIVE_SNAPSHOT_UNKNOWN,
                         zl(read_status=ArtifactStatus.UNKNOWN, is_verified_legal_empty=None))
        self.assertEqual(Z.REJECTED_INVALID, zl(is_verified_legal_empty=None))
        self.assertEqual(Z.REJECTED_INVALID,
                         zl(read_status=ArtifactStatus.UNKNOWN, is_verified_legal_empty=True))
        self.assertEqual(Z.REJECTED_INVALID, zl(binding_ok=False))  # 局部空冒充全市场
        self.assertEqual(Z.READ_FAILED, zl(technical_failed=True))
        self.assertTrue(is_illegal_withheld(ArtifactStatus.COMPLETE, PublishEligibility.WITHHELD))
        self.assertFalse(is_illegal_withheld(ArtifactStatus.UNKNOWN, PublishEligibility.WITHHELD))

    def test_stale_and_order_rejection_only(self):
        refs = (ROOT, M03_REF)
        good_shape = StaleCheckProjection(
            "wr:target:v1", "M12_STALE_PROJECTION", CUTOFF, StaleStatus.FRESH,
            tuple(sorted(refs)), True, (), "OPEN_M12_06_UNFROZEN", None)
        # 未冻结 FRESH 绝不采信；错目标/集合/naive/缺失全折算 UNKNOWN
        for p in (good_shape, replace(good_shape, target_report_or_snapshot_ref="wr:other:v1"),
                  replace(good_shape, checked_referenced_pinned_versions=(ROOT,)),
                  replace(good_shape, checked_at=datetime(2026, 12, 3, 8, 0)),
                  replace(good_shape, binding_verified_by_m12=False), None, "损坏"):
            self.assertEqual(StaleStatus.STALE_CHECK_UNKNOWN,
                             verify_stale_projection(p, "wr:target:v1", refs).stale_status)
        kw = dict(report_type=ReportType.POST_MARKET_REVIEW,
                  audience=AudienceView.CLIENT_FACING, trade_date=DAY, target_ref="wr:s:v1")
        self.assertEqual("SN1b_UNVERIFIABLE", verify_snapshot_order(None, **kw))
        proj = DimensionSnapshotOrderProjection(
            ReportType.POST_MARKET_REVIEW, AudienceView.CLIENT_FACING, DAY,
            "M12_WR_SNAPSHOT_ORDER_PROJECTION", False, True, "wr:s:v1",
            (DimensionSnapshotOrderEntry("wr:s:v1", CUTOFF, 1),))
        self.assertEqual("SN1b_UNVERIFIABLE", verify_snapshot_order(proj, **kw))
        self.assertEqual("SN1b_UNVERIFIABLE", verify_snapshot_order(
            replace(proj, order_verifiable=True, complete_dimension_set_verified=False), **kw))
        self.assertEqual("SN1b_UNVERIFIABLE", verify_snapshot_order(  # latest 与最大值矛盾
            replace(proj, order_verifiable=True, latest_snapshot_pinned_ref="wr:s:v0"), **kw))


class TestGoldenVectors(unittest.TestCase):
    def _check(self, preimage, nbytes, sha, keys=None):
        data = canonical_json(preimage)
        self.assertEqual(nbytes, len(data))
        self.assertEqual(sha, hashlib.sha256(data).hexdigest())
        if keys is not None:
            self.assertEqual(keys, len(preimage))

    def test_gv01(self):
        self.assertEqual(139, len(SVG.encode()))
        self.assertEqual("e1b6f5c115fee2d4c64a016f08fcce562f6068d23d8e16d22a5423291c3e2344",
                         hashlib.sha256(SVG.encode()).hexdigest())
        self.assertEqual(1276, len(H_V1.encode()))
        self.assertEqual("341a55638201edfad42ab1b6314e28d1ef5e7016bf2ba222409dba3480bb6aa7",
                         html_integrity_hash(H_V1.encode()))
        self.assertTrue(inline_html_ok(H_V1.encode(), html_integrity_hash(H_V1.encode())))
        self.assertNotIn("PREVIEW", H_V1)
        m14 = {"artifact_kind": "AP_R26_POST_MARKET_RESULT_SET", "plan_id": "DEFAULT_POST_MARKET",
               "plan_version": "1.0.0", "producer_module": "M14",
               "read_semantics": "CURRENT_READ", "scope_tag": "DEFAULT_POST_MARKET_RECIPE",
               "trade_date": "2026-12-03"}
        self.assertEqual((227, D_M14), (len(canonical_json(m14)), digest_of(m14)))
        model = gv_model()
        self._check(projected_model_preimage(model), 783,
                    "deae60c463a381ee1865bdf96dc7a6e31334c188d68f545ab62344f8c678b5ed", 11)
        self._check(full_model_preimage(model), 2996,
                    "a0c12c2e3551c2f98798c2ec8d656480b8805d5ffc61a5e75ac4626b15064e0c", 9)
        draft = gv_draft(model)
        self._check(draft_preimage(draft), 2410,
                    "8cb466b090331bdc99afe0e8e26074166e8332b4284fde7ba7d7aee60d8b5c80", 24)
        self.assertEqual("8cb466b090331bdc99afe0e8e26074166e8332b4284fde7ba7d7aee60d8b5c80",
                         compute_content_digest(draft))  # 自身摘要/run 元数据隔离
        # 批准后 1 词篡改
        tampered = H_V1.replace("结构平稳", "结构强势")
        self.assertEqual(1276, len(tampered.encode()))
        self.assertEqual("6f478c7855c277c036d788fe88b8a4f3ca8b1fc17b9d55ca789f5f419f59a02b",
                         html_integrity_hash(tampered.encode()))
        self.assertFalse(inline_html_ok(tampered.encode(), html_integrity_hash(H_V1.encode())))
        # 同 HTML 篡改模型数值 / 表述标签（F02）
        secs = list(model.sections)
        secs[2] = replace(secs[2], structured_payload={**secs[2].structured_payload, "in_pool": 9})
        self._check(full_model_preimage(replace(model, sections=tuple(secs))), 2996,
                    "f541b0a64eda9e19d9ca544b9a2dbaf863aa4793676440df15fd29d6e51c3834")
        secs = list(model.sections)
        secs[3] = replace(secs[3], statement_category=StatementCategory.FORMAL_DOMAIN_CONCLUSION)
        self._check(full_model_preimage(replace(model, sections=tuple(secs))), 2985,
                    "e4c639fa52e2c79bd872e1938c51a9bfda468856570db7b62fb99455ddaa5ee6")
        self.assertNotEqual(D_M05, D_M05_TAMPERED)  # C7A 锚篡改反例锚值（服务级无口，见头）

    def test_gv02(self):
        h2 = H_V1.replace(TEXT_V1, TEXT_V2)
        self.assertEqual(1300, len(h2.encode()))
        self.assertEqual("49b52ab9499c7412469249fd50b02b37ebea2b48c56dbc564275eb94efbfdf59",
                         html_integrity_hash(h2.encode()))
        model = gv_model(TEXT_V2)
        self._check(projected_model_preimage(model), 807,
                    "180787bcea7e022d0b93586b45e1a94e09b650457a3b764792191e0ff2dc3609", 11)
        self._check(full_model_preimage(model), 3020,
                    "246e456ce8c059f34f81840c11b0fbe62b6f3e9f75a4e5c0f027571bc9303b44", 9)
        draft = gv_draft(model, h2, "pmr-20261203-client-v2",
                         "wr:M13:M13_REPORT_DRAFT:pmr-20261203-client-v1")
        self._check(draft_preimage(draft), 2454,
                    "d1fb795b0dd50cfaed88e0f6c86ea63b3dfc11b2a8103797f4645ead63fe1a43", 24)
        self.assertEqual({("leader_evidence", "EV-LEADER-01"): frozenset({"600519.SH"})},
                         evidence_allowlist(model))

    def test_gv03(self):
        llm = replace(gv_model(), generation_mode=GenerationMode.CONTROLLED_LLM_SYNTHESIS,
                      generator_model_id="approved-llm-stub-v1", prompt_version="pmr-prompt-v1.0")
        self._check(projected_model_preimage(llm), 864,
                    "7e8a0f2b874e267d1b2362aa97afd35a153095ff88b1f80da926e5a4d9b789d9", 13)
        big = Decimal("123456789012345678901234567890.12345000")
        for prec in (6, 28, 60):
            with localcontext() as ctx:
                ctx.prec = prec
                self.assertEqual("123456789012345678901234567890.12345", normalize_payload(big))
        self.assertEqual("0", normalize_payload(Decimal("-0.000")))
        self.assertEqual("1000", normalize_payload(Decimal("1E+3")))
        chart = (EmbeddedChartEntry("chart-market-breadth", "INLINE_SVG",
                                    hashlib.sha256(SVG.encode()).hexdigest()),)
        approval = ApprovedSnapshotSavePayload(
            WrRecordNamespace.APPROVAL_SNAPSHOT, "pmr-20261203-appr-v1",
            "wr:M13:M13_REPORT_DRAFT:pmr-20261203-client-v1", ReportType.POST_MARKET_REVIEW,
            AudienceView.CLIENT_FACING, DAY, ReportGateStatus.PARTIAL_WITH_DISCLOSURE,
            "TPL_PMR_CLIENT_HTML", "1.0.0", "M13-SCHEMA-v0.1", (ROOT, M03_REF, M05_REF),
            AssetDeliveryMode.INLINE_ONLY, True, chart, html_integrity_hash(H_V1.encode()),
            H_V1.encode(), "principal-approver-stub", CUTOFF, StaleStatus.FRESH)
        self._check(approval_preimage(approval), 1139,
                    "39d9188f4400e9cc8c5c0d3bf79c78c5cfec435db1202bbab269264a67be76ff", 20)
        self.assertEqual(compute_content_digest(approval),  # approved_at 不入摘要
                         compute_content_digest(replace(approval,
                                                        approved_at=CUTOFF + timedelta(days=1))))
        publish = PublishAuthorizationSavePayload(
            WrRecordNamespace.PUBLISH_AUTHORIZATION, "pmr-20261203-pub-v1",
            "wr:M13:M13_APPROVAL_SNAPSHOT:pmr-20261203-appr-v1",
            ReportType.POST_MARKET_REVIEW, AudienceView.CLIENT_FACING, DAY,
            AssetDeliveryMode.INLINE_ONLY, True, html_integrity_hash(H_V1.encode()),
            "principal-publisher-stub", CUTOFF)
        self._check(publish_preimage(publish), 575,
                    "50a773820df452db6d0a9ad51c8fb219f91ee5baf19528cb4c3ad7e687fa1f6b", 13)
        self.assertEqual(compute_content_digest(publish),
                         compute_content_digest(replace(publish,
                                                        published_at=CUTOFF + timedelta(days=2))))


class TestDigestAndRender(unittest.TestCase):
    def test_digest_counterexamples(self):
        cycle = []
        cycle.append(cycle)
        bad = (datetime(2026, 12, 3, 8, 0), float("nan"), float("inf"), Decimal("NaN"),
               Decimal("Infinity"), b"raw-bytes", cycle, {1: "非str键"}, object())
        for v in bad:
            with self.assertRaises(M13DigestError):
                normalize_payload(v)
        with self.assertRaises(ValueError):
            canonical_json({"x": float("nan")})
        with self.assertRaises(M13DigestError):
            html_integrity_hash("非bytes")
        with self.assertRaises(M13DigestError):
            compute_content_digest(gv_model())
        self.assertEqual(0.0, normalize_payload(-0.0))
        tz = timezone(timedelta(hours=8))
        self.assertEqual("2026-12-03T08:00:00.000000Z",
                         normalize_payload(datetime(2026, 12, 3, 16, 0, tzinfo=tz)))
        model = gv_model()
        for m in (replace(model, cutoff_at=datetime(2026, 12, 3, 8, 0)),
                  replace(model, read_semantics="STRICT_PIT"),
                  replace(model, generator_model_id="x"),  # 模板模式禁 LLM 条件键
                  replace(model, generation_mode=GenerationMode.CONTROLLED_LLM_SYNTHESIS),
                  replace(model, sections=model.sections + model.sections[:1]),
                  replace(model, sections=(replace(model.sections[1], structured_payload={}),)
                          + model.sections[2:]),
                  replace(model, sections=(replace(model.sections[0], structured_payload={}),)
                          + model.sections[1:]),
                  replace(model, sections=(replace(model.sections[0], source_pinned_refs=()),)
                          + model.sections[1:])):
            with self.assertRaises(M13DigestError):
                projected_model_preimage(m)

    def test_projection_redaction_render_determinism(self):
        model = gv_model()
        probes = T3LeakProbes(symbol_probes=("600519.SH", "000001.SZ"), marker_probes=())
        r1, r2 = render_report(model, template(), probes), render_report(model, template(), probes)
        self.assertEqual("D1", r1.d_rend, r1.message)  # 同码仅证据槽位合法豁免
        self.assertEqual(r1.artifact.html_bytes, r2.artifact.html_bytes)  # 确定性
        self.assertEqual(html_integrity_hash(r1.artifact.html_bytes),
                         r1.artifact.html_integrity_hash)
        self.assertTrue(inline_html_ok(r1.artifact.html_bytes, r1.artifact.html_integrity_hash))
        for leak in ("600519.SH", "000001.SZ"):  # 自由文字区零白名单
            r = render_report(gv_model(TEXT_V1 + leak), template(), probes)
            self.assertEqual(("D3", DC.CLIENT_REDACTION_LEAK_DETECTED), (r.d_rend, r.code))
            self.assertIsNone(r.artifact)
        # T3 物理剥离 + 抑制计数（零个体载荷）
        t3 = block(SectionDomain.LEADER_AND_POOL, "pool_internal", EpistemicLayer.EVIDENCE_LAYER,
                   StatementCategory.VERIFIED_FACT, {"symbols": ["000001.SZ"]},
                   tier=DisclosureTier.T3_INTERNAL_ONLY)
        dirty = replace(model, sections=model.sections + (t3,),
                        deferred_and_open_disclosures=model.deferred_and_open_disclosures + (
                            DisclosureItem("INTERNAL_X", DisclosureTier.T3_INTERNAL_ONLY,
                                           "M11_POOL", "POOL", "内部", (ROOT,)),))
        projected = project_audience(dirty)
        self.assertNotIn("pool_internal", {b.slot_id for b in projected.sections})
        self.assertTrue(all(d.tier is not DisclosureTier.T3_INTERNAL_ONLY
                            for d in projected.deferred_and_open_disclosures))
        self.assertIn(T3SuppressionEntry("T3_SECTION", "pool_internal", 1),
                      projected.t3_suppression_manifest)
        self.assertEqual("D1", render_report(projected, template(), probes).d_rend)
        self.assertEqual("D3", render_report(dirty, template(), probes).d_rend)  # 未投影含 T3
        # D2：必披露遗漏 / 信念数值分；D3：外链
        self.assertEqual("D2", render_report(
            model, template(required_disclosure_anchors=("缺失锚点",)), probes).d_rend)
        secs = list(model.sections)
        secs[3] = replace(secs[3], structured_payload={"belief_score": 88})
        self.assertEqual("D2", render_report(replace(model, sections=tuple(secs)),
                                             template(), probes).d_rend)
        self.assertEqual("D3", render_report(gv_model("见 https://x.example/a"),
                                             template(), probes).d_rend)
        self.assertFalse(inline_html_ok(b'<img src="a.png">',
                                        html_integrity_hash(b'<img src="a.png">')))
        # 内嵌 SVG 图表清单哈希绑定；外部图表 D3
        chart_block = block(SectionDomain.MARKET_OVERVIEW, "market_overview",
                            EpistemicLayer.EVIDENCE_LAYER, StatementCategory.VERIFIED_FACT,
                            {"inline_charts": [{"chart_id": "chart-market-breadth",
                                                "inline_format": "INLINE_SVG", "svg": SVG}]})
        r = render_report(replace(model, sections=model.sections + (chart_block,)),
                          template(), probes)
        self.assertEqual("D1", r.d_rend, r.message)
        self.assertEqual(hashlib.sha256(SVG.encode()).hexdigest(),
                         r.artifact.embedded_chart_manifest[0].content_sha256)
        bad_chart = replace(chart_block, structured_payload={"inline_charts": [
            {"chart_id": "c", "svg": '<svg><image href="https://x.example/a.png"/></svg>'}]})
        self.assertEqual("D3", render_report(replace(model, sections=model.sections + (bad_chart,)),
                                             template(), probes).d_rend)


def ctx(principal="client", **over):
    p = {"client": M13VerifiedCallerPrincipal("caller-1", can_generate_client_facing=True,
                                              can_read_client_facing=True),
         "none": None,
         "bare": M13VerifiedCallerPrincipal("caller-1")}[principal]
    base = dict(run_id="run-1", correlation_id="corr-1", verified_caller_principal=p,
                declared_caller_id="caller-1", trade_date=DAY, cutoff_at=CUTOFF,
                read_semantics="CURRENT_READ", execution_mode=ExecutionMode.PRODUCTION_LOCAL)
    return M13RequestContext(**{**base, **over})


def gen_request(c=None, **over):
    base = dict(context=c or ctx(), operation_kind=M13OperationKind.GENERATE_REPORT,
                report_type="POST_MARKET_REVIEW", audience_view=AudienceView.CLIENT_FACING,
                template_id="TPL_PMR_CLIENT_HTML", template_version="1.0.0",
                schema_version="M13-SCHEMA-v0.1", pinned_result_set_ref=ROOT,
                expected_plan_id="DEFAULT_POST_MARKET", expected_plan_version="1.0.0",
                requested_report_version="pmr-20261203-client-v1")
    return ReportGenerationRequest(**{**base, **over})


class TestServiceEntryRejection(unittest.TestCase):
    """端口全 None 的真实服务：只测入口拒识，零正向冒充。"""

    def test_generate_ga1_ga2(self):
        svc = M13ReportService()
        cases = ((gen_request(report_type="PRE_MARKET_BRIEF"), DC.M13_UNSUPPORTED_REPORT_TYPE),
                 (gen_request(report_type="SINGLE_MODULE_M02"), DC.M13_UNSUPPORTED_REPORT_TYPE),
                 (gen_request(pinned_result_set_ref="latest"),
                  DC.M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN),
                 (gen_request(pinned_result_set_ref="TMP:x"),
                  DC.M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN),
                 (gen_request(contains_tmp_or_legacy_input=True),
                  DC.M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN),
                 (gen_request(generation_mode=GenerationMode.CONTROLLED_LLM_SYNTHESIS),
                  DC.TEMPLATE_UNAPPROVED_OR_MISMATCH),
                 (gen_request(ctx("none")), DC.PERMISSION_DENIED),
                 (gen_request(ctx("bare")), DC.PERMISSION_DENIED),
                 (gen_request(audience_view=AudienceView.INTERNAL_PREVIEW),
                  DC.PERMISSION_DENIED_INTERNAL_PREVIEW),  # OPEN-04
                 (gen_request(ctx(read_semantics="STRICT_PIT")), DC.M13_INVALID_READ_SEMANTICS),
                 (gen_request(ctx(cutoff_at=datetime(2026, 12, 3, 8, 0))),
                  DC.M13_INVALID_REQUEST_OR_CONTEXT),
                 (gen_request(), DC.TEMPLATE_UNAPPROVED_OR_MISMATCH))  # GA2 空清单
        for req, code in cases:
            r = svc.generate_report(req)
            self.assertEqual(ReportGateStatus.BLOCKED_OR_INCOMPLETE, r.report_gate_status)
            self.assertEqual((SaveStatus.NOT_ATTEMPTED, False, False, (code,)),
                             (r.wr_save_status, r.draft_emitted,
                              r.viewing_surface_preview_banner_required, r.error_codes))
            self.assertIsNotNone(r.diagnostic_result)
            self.assertIsNone(r.wr_save_failure_envelope)
        for status in (TemplateApprovalStatus.UNAPPROVED, TemplateApprovalStatus.RETIRED):
            r = M13ReportService(approved_templates=(template(approval_status=status),)
                                 ).generate_report(gen_request())
            self.assertEqual((DC.TEMPLATE_UNAPPROVED_OR_MISMATCH,), r.error_codes)

    def test_auxiliary_and_approval_publish_fail_closed(self):
        svc = M13ReportService()  # 五端口全 None
        read = lambda c, **kw: svc.read_report_view(ReportViewReadRequest(
            c, M13OperationKind.READ_REPORT_VIEW, WrRecordNamespace.REPORT_DRAFT,
            kw.pop("ref", "wr:M13:M13_REPORT_DRAFT:v1"), **kw))
        self.assertEqual(ReadViewOutcome.BLOCKED_OR_INCOMPLETE, read(ctx(), ref="latest").display_outcome)
        self.assertEqual(ReadViewOutcome.PERMISSION_DENIED, read(ctx("bare")).display_outcome)
        self.assertEqual(ReadViewOutcome.PERMISSION_DENIED,
                         read(ctx(), expected_audience_view=AudienceView.INTERNAL_PREVIEW).display_outcome)
        r = read(ctx())  # 最小元数据口缺失：技术拒识，零正文
        self.assertEqual(ReadViewOutcome.REPORT_FAILED, r.display_outcome)
        self.assertIsNone(r.rendered_html_bytes)
        edit = svc.edit_synthesis_text(ReportSynthesisEditRequest(
            ctx(), M13OperationKind.EDIT_SYNTHESIS_TEXT, "wr:M13:M13_REPORT_DRAFT:v1",
            AudienceView.CLIENT_FACING, "v2",
            (SynthesisTextEditPatch("synthesis_text", TEXT_V2, "复核"),)))
        self.assertEqual((EditActionOutcome.PERMISSION_DENIED, SaveStatus.NOT_ATTEMPTED),
                         (edit.outcome, edit.wr_save_status))  # OPEN-04
        ref_req = lambda c: UpstreamCorrectionReferralRequest(
            c, M13OperationKind.CREATE_UPSTREAM_CORRECTION_REFERRAL,
            "wr:M13:M13_REPORT_DRAFT:v1", AudienceView.CLIENT_FACING, "M03", M03_REF, "复核")
        self.assertEqual(ReferralActionOutcome.PERMISSION_DENIED,
                         svc.create_upstream_correction_referral(ref_req(ctx("bare"))).outcome)
        self.assertEqual(ReferralActionOutcome.REPORT_FAILED,
                         svc.create_upstream_correction_referral(ref_req(ctx())).outcome)
        stale = lambda ns, c=None: svc.check_stale_projection(StaleProjectionCheckRequest(
            c or ctx(), M13OperationKind.CHECK_STALE_PROJECTION, ns,
            "wr:M13:M13_REPORT_DRAFT:v1", AudienceView.CLIENT_FACING))
        self.assertEqual(StaleCheckActionOutcome.BLOCKED_OR_INCOMPLETE,
                         stale(WrRecordNamespace.PUBLISH_AUTHORIZATION).outcome)
        self.assertEqual(StaleCheckActionOutcome.PERMISSION_DENIED,
                         stale(WrRecordNamespace.REPORT_DRAFT, ctx("bare")).outcome)
        self.assertEqual(StaleCheckActionOutcome.REPORT_FAILED,
                         stale(WrRecordNamespace.REPORT_DRAFT).outcome)
        common = dict(expected_report_type=ReportType.POST_MARKET_REVIEW,
                      expected_audience_view=AudienceView.CLIENT_FACING, expected_trade_date=DAY,
                      expected_report_gate_status=ReportGateStatus.PARTIAL_WITH_DISCLOSURE,
                      expected_template_id="TPL_PMR_CLIENT_HTML", expected_template_version="1.0.0",
                      expected_schema_version="M13-SCHEMA-v0.1",
                      expected_referenced_pinned_versions=(ROOT,),
                      expected_asset_delivery_mode=AssetDeliveryMode.INLINE_ONLY,
                      expected_all_visible_content_inline_verified=True,
                      expected_embedded_chart_manifest=(),
                      expected_html_integrity_hash=html_integrity_hash(H_V1.encode()))
        a = svc.approve_snapshot(ApprovedSnapshotRequest(
            ctx(), M13OperationKind.APPROVE_SNAPSHOT, "wr:M13:M13_REPORT_DRAFT:v1", "appr-v1",
            reviewed_rendered_html_confirmed=True, **common))
        self.assertEqual((ApprovalActionOutcome.APPROVAL_DENIED, SaveStatus.NOT_ATTEMPTED),
                         (a.outcome, a.wr_save_status))  # OPEN-10③ 口缺失先于正文
        p = svc.authorize_publish(PublishAuthorizationRequest(
            ctx(), M13OperationKind.PUBLISH_AUTHORIZATION, "wr:M13:M13_APPROVAL_SNAPSHOT:v1",
            "pub-v1", actual_deliverable_html_bytes=H_V1.encode(), **common))
        self.assertEqual((PublishActionOutcome.PUBLISH_DENIED, SaveStatus.NOT_ATTEMPTED),
                         (p.outcome, p.wr_save_status))


class TestAuditFixesB1B3H1H4M1(unittest.TestCase):
    """Codex 审计八项反例（纯面真实执行，零替身）。

    服务级不可达如实登记、不造假端口：B1 硬门到达点须真实 M14 根+
    交接放行（无），B3 生成侧检查在 B1 解冻后才可达，H1 history
    R2/R3 与 H4 读回须真实 WR 快照/发布记录+最小元数据口
    （OPEN-M13-10③ 缺），B2 服务级须真实 AP-R26 子槽位。上述校验
    逻辑均抽纯函数供服务与本件共用，无测试专用旁路；服务落点以
    源码顺序断言+纯函数反例覆盖，层 2 仍 NOT_RUN。"""

    def _approval(self):
        chart = (EmbeddedChartEntry("chart-market-breadth", "INLINE_SVG",
                                    hashlib.sha256(SVG.encode()).hexdigest()),)
        return ApprovedSnapshotSavePayload(
            WrRecordNamespace.APPROVAL_SNAPSHOT, "pmr-20261203-appr-v1",
            "wr:M13:M13_REPORT_DRAFT:pmr-20261203-client-v1", ReportType.POST_MARKET_REVIEW,
            AudienceView.CLIENT_FACING, DAY, ReportGateStatus.PARTIAL_WITH_DISCLOSURE,
            "TPL_PMR_CLIENT_HTML", "1.0.0", "M13-SCHEMA-v0.1", (ROOT, M03_REF, M05_REF),
            AssetDeliveryMode.INLINE_ONLY, True, chart, html_integrity_hash(H_V1.encode()),
            H_V1.encode(), "principal-approver-stub", CUTOFF, StaleStatus.FRESH)

    def _publish(self, snap="wr:M13:M13_APPROVAL_SNAPSHOT:pmr-20261203-appr-v1"):
        return PublishAuthorizationSavePayload(
            WrRecordNamespace.PUBLISH_AUTHORIZATION, "pmr-20261203-pub-v1", snap,
            ReportType.POST_MARKET_REVIEW, AudienceView.CLIENT_FACING, DAY,
            AssetDeliveryMode.INLINE_ONLY, True, html_integrity_hash(H_V1.encode()),
            "principal-publisher-stub", CUTOFF)

    def test_b1_hard_gate_constant_not_injectable(self):
        self.assertIs(True, AP_R26_PAYLOAD_SHAPE_FROZEN)
        params = set(inspect.signature(M13ReportService.__init__).parameters)
        self.assertFalse(any("frozen" in p or "shape" in p for p in params), params)
        import engines.support_engine.m13_report as m
        src = inspect.getsource(m)
        self.assertNotIn("getenv", src)
        self.assertNotIn("environ", src)
        gen = inspect.getsource(M13ReportService.generate_report)
        # 根交接核验后、解释自定载荷字段的 _generate_c2_c6 前阻断
        self.assertLess(gen.index("_verify_edge"), gen.index("AP_R26_PAYLOAD_SHAPE_FROZEN"))
        self.assertLess(gen.index("AP_R26_PAYLOAD_SHAPE_FROZEN"), gen.index("_generate_c2_c6("))
        self.assertEqual(1, src.count("AP_R26_PAYLOAD_SHAPE_FROZEN = True"))

    def test_b2_slot_scope_binding(self):
        e = {"subject_ref": "ML-01", "target_scope_key": "ML-01", "scope_version": "v1"}
        self.assertEqual(("ML-01", "ML-01", "v1"), declared_slot_scope(e))
        for bad in ({k: v for k, v in e.items() if k != "subject_ref"},
                    {**e, "scope_version": "  "}, {**e, "target_scope_key": None}, None):
            self.assertIsNone(declared_slot_scope(bad), bad)  # 缺失 -> 服务 R3
        d = declared_slot_scope(e)
        self.assertTrue(slot_scope_binding_ok(d, ("ML-01", "ML-01", "v1")))
        for wrong in (("ML-02", "ML-01", "v1"), ("ML-01", "MARKET_WIDE", "v1"),
                      ("ML-01", "ML-01", "v2"), ("ML-01", None, "v1")):
            self.assertFalse(slot_scope_binding_ok(d, wrong), wrong)  # 错配/缺字段 -> R4
        self.assertFalse(slot_scope_binding_ok(None, ("ML-01", "ML-01", "v1")))

    def test_b3_probes_must_be_declared(self):
        self.assertIs(inspect.Parameter.empty,
                      inspect.signature(render_report).parameters["probes"].default)
        with self.assertRaises(TypeError):
            render_report(gv_model(TEXT_V1 + "000001.SZ"), template())  # 未声明不得 D1
        with self.assertRaises(TypeError):
            T3LeakProbes()
        for bad in ({}, {"raw_t3_symbol_probes": ("000001.SZ",)},
                    {"raw_t3_symbol_probes": None, "raw_t3_marker_probes": ()},
                    {"raw_t3_symbol_probes": "000001.SZ", "raw_t3_marker_probes": ()},
                    {"raw_t3_symbol_probes": ("",), "raw_t3_marker_probes": ()}, None):
            self.assertIsNone(declared_t3_probes(bad), bad)
        empty = declared_t3_probes({"raw_t3_symbol_probes": (),
                                    "raw_t3_marker_probes": ()})
        self.assertEqual(T3LeakProbes((), ()), empty)  # 显式空才算已声明
        declared = declared_t3_probes({"raw_t3_symbol_probes": ("000001.SZ",),
                                       "raw_t3_marker_probes": ()})
        r = render_report(gv_model(TEXT_V1 + "000001.SZ"), template(), declared)
        self.assertEqual(("D3", DC.CLIENT_REDACTION_LEAK_DETECTED), (r.d_rend, r.code))

    def test_h1_publish_history_state(self):
        snap = "wr:M13:M13_APPROVAL_SNAPSHOT:pmr-20261203-appr-v1"
        rec = PublishAuthorizationRecord(
            WrRecordNamespace.PUBLISH_AUTHORIZATION, "wr:M13:pub-1", "pub-v1", snap,
            f"{snap}#rendered_html", ReportType.POST_MARKET_REVIEW,
            AudienceView.CLIENT_FACING, DAY, AssetDeliveryMode.INLINE_ONLY, True,
            html_integrity_hash(H_V1.encode()), "principal-publisher-stub", CUTOFF)
        def hist(records=(), empty=True, **over):
            base = dict(read_status=ArtifactStatus.COMPLETE, queried_target_ref=snap,
                        queried_namespace=WrRecordNamespace.PUBLISH_AUTHORIZATION,
                        complete_history_verified=True,
                        is_verified_empty_history=empty, records=records)
            return ObjectHistoryQueryProjection(**{**base, **over})
        self.assertEqual("HP1", publish_history_state(hist(), snap))
        self.assertEqual("HP2", publish_history_state(hist((rec,), False), snap))
        wrong = replace(rec, approved_snapshot_pinned_ref="wr:M13:other")
        for bad in (hist((wrong,), False), hist((gv_draft(),), False),
                    hist((rec, wrong), False), hist(empty=False),
                    hist((rec,), True), hist(complete_history_verified=False),
                    hist(read_status=ArtifactStatus.BLOCKED),
                    hist(queried_target_ref="wr:M13:other"), None):
            self.assertIsNone(publish_history_state(bad, snap), bad)

    def test_h2_target_digest_three_namespaces(self):
        for p in (gv_draft(), self._approval(), self._publish()):
            self.assertTrue(target_digest_ok(compute_content_digest(p), p), type(p))
            self.assertFalse(target_digest_ok("0" * 64, p), type(p))  # 失配 -> R4
            self.assertFalse(target_digest_ok(None, p))
        tampered = replace(self._publish(), publish_version="pub-v2")
        self.assertFalse(target_digest_ok(compute_content_digest(self._publish()), tampered))
        self.assertFalse(target_digest_ok("0" * 64,
                                          replace(self._publish(), trade_date="2026")))
        self.assertFalse(target_digest_ok("0" * 64, gv_model()))  # 摘要异常

    def test_h3_belief_numeric_semantic_gate(self):
        probes = T3LeakProbes(("600519.SH",), ())
        model = gv_model()
        def with_payload(i, payload):
            secs = list(model.sections)
            secs[i] = replace(secs[i], structured_payload=payload)
            return render_report(replace(model, sections=tuple(secs)), template(), probes)
        # 反例原文：信念区 belief_confidence_percent=88 不得 D1
        self.assertEqual("D2", with_payload(3, {"belief_confidence_percent": 88}).d_rend)
        # 任一区块（证据区池汇总）、嵌套、归一化、中文、Decimal
        self.assertEqual("D2", with_payload(2, {"x": [{"Belief-Confidence %": 1.5}]}).d_rend)
        self.assertEqual("D2", with_payload(2, {"置信度": Decimal("0.8")}).d_rend)
        self.assertEqual("D2", with_payload(2, {"conviction_level": 3}).d_rend)
        self.assertEqual("D2", with_payload(3, {"belief_score": "高"}).d_rend)  # 精确键集保留
        self.assertEqual("D1", with_payload(2, {"confidence_flag": True}).d_rend)  # bool 非数值
        self.assertEqual("D1", with_payload(2, {"belief_note": "定性"}).d_rend)

    def test_h4_publish_snapshot_binding_and_m1_root_handover(self):
        pub, snap = self._publish(), self._approval()
        self.assertTrue(publish_snapshot_binding_ok(pub, snap))
        for bad_snap in (replace(snap, html_integrity_hash="0" * 64),
                         replace(snap, approved_html_bytes=b"<html>tampered</html>"),
                         replace(snap, all_visible_content_inline_verified=False),
                         replace(snap, audience_view=AudienceView.INTERNAL_PREVIEW),
                         replace(snap, trade_date=date(2026, 12, 4)), gv_draft()):
            self.assertFalse(publish_snapshot_binding_ok(pub, bad_snap))
        V = DependencyHandoverVerdict
        self.assertEqual((ReportGateStatus.REPORT_FAILED, DC.M13_CORE_SLOT_UPSTREAM_FAILED),
                         root_handover_outcome(V.HANDOVER_PROPAGATE_FAILED))
        self.assertEqual((ReportGateStatus.BLOCKED_OR_INCOMPLETE,
                          DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH),
                         root_handover_outcome(V.HANDOVER_REJECT_BLOCKED))
        for ok in (V.HANDOVER_ALLOW_DEFINITIVE, V.HANDOVER_ALLOW_OBSERVE_UNKNOWN,
                   V.HANDOVER_PASS_NOT_EVALUABLE):
            self.assertIsNone(root_handover_outcome(ok))


# ---------------------------------------------------------------- 阶段4包D
# 纯谓词/绑定探针：真实冻结 DTO + 真摘要/自然键，零替身；不直调私有
# C2-C6，不翻硬门，不冒充正式入口。

def _stage4_result_set():
    import hashlib as _h
    from core.contracts.m12 import SnapshotDomain as _SD
    from core.contracts.m14 import (
        AssemblyEdgeClass, AssemblyNodeExecutionRecord,
        AssemblySafetyGuardrails, AuditOnlyPinnedRefEntry, DeclaredNodeRole,
        ExplicitGapDisclosureEntry, FormalHistoryAnchorBundle,
        FullMarketLiveAnchorProjection, LiveAnchorVerdict, M14DiagnosticCode,
        NodeAssemblyDisposition, PinnedModuleRefEntry,
        PostMarketReviewResultSet, SemanticHandoverEdgeProjection)
    from engines.support_engine.m14_assembly import compute_result_set_digest
    from engines.support_engine.stage4_identity import (
        result_set_version_from_payload)
    from runtime import e2e_stage4_registry as reg
    dig = lambda x: _h.sha256(x.encode()).hexdigest()
    # node -> (target,status,eligibility,disposition,forward,diag)
    saved = [
        ("M02_MARKET_ENVIRONMENT", "MARKET_WIDE", ArtifactStatus.PARTIAL,
         PublishEligibility.PUBLISHABLE_WITH_LIMITS,
         NodeAssemblyDisposition.NODE_REUSED_PINNED_VALID, True,
         M14DiagnosticCode.M14_REUSED_PINNED_VALID),
        ("M05_FIXED_CANDIDATES", "MARKET_WIDE", ArtifactStatus.PARTIAL,
         PublishEligibility.PUBLISHABLE_WITH_LIMITS,
         NodeAssemblyDisposition.NODE_REUSED_PINNED_VALID, True,
         M14DiagnosticCode.M14_REUSED_PINNED_VALID),
        ("M06_INDUSTRY_LOGIC", "root-a", ArtifactStatus.NOT_EVALUABLE,
         PublishEligibility.WITHHELD,
         NodeAssemblyDisposition.NODE_REUSED_PINNED_UNKNOWN_OR_NE, True,
         M14DiagnosticCode.M14_REUSED_PINNED_UNKNOWN_OR_NE),
        ("M07_MARKET_RECOGNITION", "root-a", ArtifactStatus.UNKNOWN,
         PublishEligibility.WITHHELD,
         NodeAssemblyDisposition.NODE_REUSED_PINNED_UNKNOWN_OR_NE, True,
         M14DiagnosticCode.M14_REUSED_PINNED_UNKNOWN_OR_NE),
        ("M08_MAINLINE_ADJUDICATION", "MARKET_WIDE", ArtifactStatus.BLOCKED,
         PublishEligibility.WITHHELD,
         NodeAssemblyDisposition.NODE_REUSED_PINNED_BLOCKED_AUDIT, False,
         M14DiagnosticCode.M14_REUSED_PINNED_BLOCKED_AUDIT),
    ]
    nodes = {n.node_id: n for n in reg.CORE_NODES}
    records, pinned, audit, gaps, edges = [], [], [], [], []
    verdicts = {"M02_MARKET_ENVIRONMENT": ("HANDOVER_ALLOW_DEFINITIVE", ()),
                "M05_FIXED_CANDIDATES": ("HANDOVER_ALLOW_DEFINITIVE", ()),
                "M06_INDUSTRY_LOGIC": ("HANDOVER_PASS_NOT_EVALUABLE",
                                       ("M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP",)),
                "M07_MARKET_RECOGNITION": ("HANDOVER_REJECT_BLOCKED",
                                           ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",)),
                "M08_MAINLINE_ADJUDICATION": ("HANDOVER_REJECT_BLOCKED",
                                              ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",))}
    for node_id, target, status, elig, disp, forward, diag in saved:
        n = nodes[node_id]
        cap = reg.CAPABILITY_VERSION_BY_MODULE[n.producer_module]
        ref = f"m12:CORE_AUTHORITATIVE:{n.producer_module}:{n.artifact_kind}:{target}"
        records.append(AssemblyNodeExecutionRecord(
            node_id, n.slot_id, n.track_id, n.producer_module, n.entry_kind,
            target, DeclaredNodeRole.REQUIRED_IN_RECIPE, status, disp, forward,
            SaveStatus.SAVED, ref, status, elig, False, dig(ref),
            cap.contract_version, cap.rule_version,
            semantic_handover_edge_refs=(
                f"{node_id}:"
                f"{AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE.value}:{ref}",),
            diagnostic_codes=(diag,)))
        if forward:
            pinned.append(PinnedModuleRefEntry(
                n.slot_id, node_id, target, n.producer_module, n.artifact_kind,
                ref, dig(ref),
                None if node_id.startswith(("M02", "M05")) else "m05-v1",
                cap.contract_version, cap.rule_version, status, elig, False))
        else:
            audit.append(AuditOnlyPinnedRefEntry(
                n.slot_id, node_id, target, n.producer_module, n.artifact_kind,
                DeclaredNodeRole.REQUIRED_IN_RECIPE, disp, ref, dig(ref)))
        if diag is not M14DiagnosticCode.M14_REUSED_PINNED_VALID:
            gaps.append(ExplicitGapDisclosureEntry(
                diag, node_id, target, reg.DIAGNOSTIC_REASON_TEXT[diag], ()))
        v, codes = verdicts[node_id]
        edges.append(SemanticHandoverEdgeProjection(
            node_id, AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE, ref, v,
            node_id == "M06_INDUSTRY_LOGIC", codes))
    for node_id in ("M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION"):
        n = nodes[node_id]
        cap = reg.CAPABILITY_VERSION_BY_MODULE[n.producer_module]
        code = M14DiagnosticCode.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE
        records.append(AssemblyNodeExecutionRecord(
            node_id, n.slot_id, n.track_id, n.producer_module, n.entry_kind,
            "root-skip", DeclaredNodeRole.REQUIRED_IN_RECIPE,
            ArtifactStatus.NOT_EVALUABLE,
            NodeAssemblyDisposition.SKIPPED_LIVE_EXISTING_AUTHORITATIVE,
            False, SaveStatus.NOT_ATTEMPTED, None, None, None, None, None,
            cap.contract_version, cap.rule_version, diagnostic_codes=(code,)))
        gaps.append(ExplicitGapDisclosureEntry(
            code, node_id, "root-skip", reg.DIAGNOSTIC_REASON_TEXT[code], ()))
    hard_ref = "m12:CORE_AUTHORITATIVE:M02:EQUITY_DAILY_ANCHOR_SNAPSHOT:000001.SZ"
    audit.append(AuditOnlyPinnedRefEntry(
        reg.HARD_ANCHOR_SLOT_ID, reg.HARD_ANCHOR_NODE_ID, "000001.SZ", "M02",
        "EQUITY_DAILY_ANCHOR_SNAPSHOT",
        DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY,
        NodeAssemblyDisposition.RESTRICTED_PINNED_DISCLOSURE_AUDIT,
        hard_ref, dig(hard_ref)))
    for code, node_id, target in (
            (M14DiagnosticCode.M14_RESTRICTED_PINNED_DISCLOSURE,
             reg.HARD_ANCHOR_NODE_ID, "000001.SZ"),
            *((M14DiagnosticCode.M14_OPTIONAL_MODULE_NOT_SUPPLIED, n, t)
              for _m, n, t in reg.OPTIONAL_MODULE_DISCLOSURES),
            (M14DiagnosticCode.M14_NO_SUPPLY_PORT_DISCLOSURE,
             reg.DRAGON_TIGER_DISCLOSURE_NODE_ID, "MARKET_WIDE")):
        gaps.append(ExplicitGapDisclosureEntry(
            code, node_id, target, reg.DIAGNOSTIC_REASON_TEXT[code], ()))
    edges.append(SemanticHandoverEdgeProjection(
        reg.HARD_ANCHOR_NODE_ID, AssemblyEdgeClass.DOMAIN_LOCAL, hard_ref,
        "HANDOVER_REJECT_BLOCKED", False,
        ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",)))
    proj = FullMarketLiveAnchorProjection(
        _SD.REGISTRY_LIVE_IDENTITY, "FULL_MARKET_UNFILTERED",
        reg.RS05_SNAPSHOT_VERSION, reg.RS05_SNAPSHOT_VERSION, DAY, DAY, None,
        "OWNER_ATTESTED_DB_LIVE_001_CURRENT_READ", CUTOFF, "CURRENT_READ",
        ArtifactStatus.COMPLETE, False, ("ml-1",), True,
        LiveAnchorVerdict.VERIFIED_HAS_LIVE)
    edges.append(SemanticHandoverEdgeProjection(
        reg.RS05_CONSUMER_NODE_ID, AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE,
        f"rs05:REGISTRY_LIVE_IDENTITY:{reg.RS05_SNAPSHOT_VERSION}",
        "HANDOVER_ALLOW_DEFINITIVE", False, ()))
    rs = PostMarketReviewResultSet(
        DAY, CUTOFF, "CURRENT_READ", AssetCategory.APPLICATION_WORKSHOP,
        AuthorityClass.WORKSHOP_APPLICATION_STUDY, reg.PLAN_ID,
        reg.PLAN_VERSION, reg.RECIPE_KIND, reg.SCOPE_TAG, "placeholder",
        None, reg.CAPABILITY_VERSIONS, {"recipe_digest": reg.RECIPE_DIGEST},
        reg.FILTER_RATIONALE_REFS, FormalHistoryAnchorBundle(proj, ()),
        tuple(records), tuple(pinned), tuple(audit), tuple(gaps), tuple(edges),
        ArtifactStatus.BLOCKED, False, PublishEligibility.WITHHELD,
        reg.CW_DIGEST_SCHEMA_VERSION, "0" * 64, None,
        AssemblySafetyGuardrails(False, False, False, False, False))
    rs = replace(rs, result_set_version=result_set_version_from_payload(rs))
    return replace(rs, content_digest=compute_result_set_digest(rs))


def _stage4_read(payload, *, status, elig, ref="m12:X:v1", producer="M14",
                 kind="AP_R26_POST_MARKET_RESULT_SET", target="MARKET_WIDE",
                 digest=None, **over):
    from core.contracts.m02 import EquityDailyAnchorSnapshot
    from core.contracts.m12 import (
        AssetDescriptor, PinnedAssetReadResult, WritePortKind)
    from core.contracts.m14 import PostMarketReviewResultSet
    from engines.market_state_engine.m02_equity_anchor import (
        derive_equity_anchor_natural_version_key)
    from runtime import e2e_stage4_registry as reg
    if type(payload) is PostMarketReviewResultSet:
        content_digest = digest if digest is not None else payload.content_digest
        natural_version_key = payload.result_set_version
        proj = payload.formal_history_anchors.full_market_live_anchor
        upstream_pinned_refs = tuple(sorted(
            {r.pinned_version_ref for r in payload.result_set_manifest
             if r.pinned_version_ref}
            | {e.pinned_version_ref for e in payload.audit_only_pinned_refs
               if e.declared_role.value == "RESTRICTED_DISCLOSURE_ONLY"}
            | {f"rs05:REGISTRY_LIVE_IDENTITY:{proj.requested_snapshot_version}"}))
    elif type(payload) is EquityDailyAnchorSnapshot:
        content_digest = digest if digest is not None else payload.content_digest
        natural_version_key = derive_equity_anchor_natural_version_key(
            payload, verified_digest=content_digest)
        upstream_pinned_refs = None
    else:
        raise TypeError(
            f"_stage4_read payload must be exact PostMarketReviewResultSet "
            f"or EquityDailyAnchorSnapshot, got {type(payload).__name__}")
    base = dict(
        asset_category=AssetCategory.APPLICATION_WORKSHOP,
        authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
        write_port=WritePortKind.CW, producer_module=producer,
        artifact_kind=kind,
        natural_version_key=natural_version_key,
        pinned_version_ref=ref, subject_ref=reg.CW_SUBJECT_REF,
        trade_date=DAY, cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
        contract_version=reg.CW_CONTRACT_VERSION,
        rule_version=reg.CW_RULE_VERSION,
        digest_schema_version=reg.CW_DIGEST_SCHEMA_VERSION,
        content_digest=content_digest,
        artifact_status=status, digest_publish_eligibility=elig,
        persisted_at=CUTOFF, plan_id=reg.PLAN_ID,
        plan_version=reg.PLAN_VERSION, scope_tag=reg.SCOPE_TAG.value,
        target_scope_key=target)
    if upstream_pinned_refs is not None:
        base["upstream_pinned_refs"] = upstream_pinned_refs
    d = AssetDescriptor(**{**base, **over})
    return PinnedAssetReadResult(
        ArtifactStatus.COMPLETE, SaveStatus.SAVED, ref, elig, status, d,
        payload)


def _stage4_edge(read, verdict, codes, *, ne=False, **over):
    from core.contracts.m12 import HandoverEdgeKind, HandoverEdgeRecord
    d = read.descriptor
    base = dict(
        edge_id="edge-1", issued_by_coordinator_id="m12-1",
        bound_consumer_node_id="M13", bound_principal_id="M13",
        bound_correlation_id="corr-1", edge_kind=HandoverEdgeKind.REQUIRED,
        opt_fail_policy=None, source_channel="PINNED_ASSET",
        asset_category=d.asset_category, authority_class=d.authority_class,
        producer_module=d.producer_module, artifact_kind=d.artifact_kind,
        requested_ref=d.pinned_version_ref, echoed_ref=d.pinned_version_ref,
        upstream_content_digest=d.content_digest,
        read_status=ArtifactStatus.COMPLETE,
        upstream_artifact_status=d.artifact_status,
        upstream_publish_eligibility=d.digest_publish_eligibility,
        upstream_has_coexisting_not_evaluable=False,
        coexisting_ne_present=ne, consumption_cap_reasons=codes,
        verdict=verdict, reason_codes=codes)
    return HandoverEdgeRecord(**{**base, **over})


class TestStage4PackageD(unittest.TestCase):
    def test_root_binding_true_digest_and_tamper(self):
        from engines.support_engine.m13_report import root_binding_problems
        from runtime import e2e_stage4_registry as reg
        rs = _stage4_result_set()
        read = _stage4_read(rs, status=ArtifactStatus.BLOCKED,
                            elig=PublishEligibility.WITHHELD)
        kw = dict(requested_ref="m12:X:v1", trade_date=DAY, cutoff_at=CUTOFF,
                  expected_plan_id=reg.PLAN_ID,
                  expected_plan_version=reg.PLAN_VERSION,
                  ap_r26_artifact_kind=reg.CW_ARTIFACT_KIND)
        self.assertEqual((), root_binding_problems(read_result=read, **kw))
        for bad in (replace(rs, content_digest="1" * 64),
                    replace(rs, safety_guardrails=replace(
                        rs.safety_guardrails, formal_cmd_triggered=True)),
                    replace(rs, handover_edges=rs.handover_edges[:-1]),
                    replace(rs, explicit_gaps_and_disclosures=
                            rs.explicit_gaps_and_disclosures[:-1])):
            r = _stage4_read(bad, status=ArtifactStatus.BLOCKED,
                             elig=PublishEligibility.WITHHELD,
                             digest=rs.content_digest)
            self.assertTrue(root_binding_problems(read_result=r, **kw))
        self.assertTrue(root_binding_problems(
            read_result=replace(read, payload_view={"dict": 1}), **kw))

    def test_restricted_predicate_pa_and_boundaries(self):
        from core.contracts.m14 import PostMarketReviewResultSet
        from engines.support_engine.m13_report import (
            restricted_internal_admission)
        rs = _stage4_result_set()
        read = _stage4_read(rs, status=ArtifactStatus.BLOCKED,
                            elig=PublishEligibility.WITHHELD)
        edge = _stage4_edge(
            read, DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
            ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",))
        f = lambda **kw: restricted_internal_admission(**{
            "audience_view": AudienceView.INTERNAL_PREVIEW,
            "read_result": read, "edge": edge,
            "expected_type": PostMarketReviewResultSet,
            "binding_verified": True, **kw})
        self.assertTrue(f().admitted)
        self.assertEqual("PA2", f().pa_class)
        self.assertFalse(f(audience_view=AudienceView.CLIENT_FACING).admitted)
        self.assertFalse(f(binding_verified=False).admitted)
        self.assertFalse(f(read_result=replace(
            read, save_status=SaveStatus.NOT_ATTEMPTED)).admitted)
        self.assertFalse(f(edge=replace(
            edge, reason_codes=("M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH",)
        )).admitted)  # 来源拒
        failed = _stage4_read(rs, status=ArtifactStatus.FAILED,
                              elig=PublishEligibility.WITHHELD)
        self.assertFalse(f(read_result=failed, edge=_stage4_edge(
            failed, DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED,
            ())).admitted)

    def test_zero_live_records_without_live_and_rs05_dual(self):
        from core.contracts.m12 import (
            FormalHistorySnapshotEnvelope, SnapshotDomain)
        from engines.support_engine.m13_report import verify_rs05_dual
        Z = ZeroLiveVerificationStatus
        self.assertEqual(Z.VERIFIED_ZERO_LIVE, classify_zero_live(
            technical_failed=False, shape_ok=True, binding_ok=True,
            read_status=ArtifactStatus.COMPLETE,
            is_verified_legal_empty=False, record_count=33, live_count=0))
        self.assertEqual(Z.REJECTED_INVALID, classify_zero_live(
            technical_failed=False, shape_ok=True, binding_ok=True,
            read_status=ArtifactStatus.COMPLETE,
            is_verified_legal_empty=True, record_count=33, live_count=0))
        rs = _stage4_result_set()
        proj = rs.formal_history_anchors.full_market_live_anchor
        env = FormalHistorySnapshotEnvelope(
            ArtifactStatus.COMPLETE, SnapshotDomain.REGISTRY_LIVE_IDENTITY,
            proj.requested_snapshot_version, DAY, CUTOFF, "CURRENT_READ",
            proj.echoed_as_of_basis, False, False,
            records=({"mainline_id": "ml-1", "is_live": True},
                     {"mainline_id": "ml-2", "is_live": False}))
        read = _stage4_read(rs, status=ArtifactStatus.BLOCKED,
                            elig=PublishEligibility.WITHHELD)
        edge = _stage4_edge(
            read, DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE, ())
        live, ids, problems = verify_rs05_dual(
            envelope=env, projection=proj, edge=edge, trade_date=DAY,
            cutoff_at=CUTOFF)
        self.assertEqual((Z.VERIFIED_HAS_LIVE, ("ml-1",), ()),
                         (live.status, ids, problems))
        bad = replace(env, records=({"mainline_id": "ml-1", "is_live": 1},))
        self.assertTrue(verify_rs05_dual(
            envelope=bad, projection=proj, edge=edge, trade_date=DAY,
            cutoff_at=CUTOFF)[2])

    def test_same_instance_stale_and_hard_gate(self):
        self.assertTrue(AP_R26_PAYLOAD_SHAPE_FROZEN)
        from engines.support_engine.m12_collaboration import M12Service
        from source_adapters.market.m12_postgres import PostgresM12Repository
        one = M12Service(PostgresM12Repository(schema="stage4_unit_no_connect"))
        two = M12Service(PostgresM12Repository(schema="stage4_unit_no_connect"))
        with self.assertRaises(ValueError):
            M13ReportService(pinned_read_port=one)
        with self.assertRaises(ValueError):
            M13ReportService(pinned_read_port=one, formal_history_port=two,
                             handover_port=one, write_port=one,
                             commit_guard_port=one)
        with self.assertRaises(ValueError):
            M13ReportService(stale_port=one)
        self.assertIsNotNone(M13ReportService(
            pinned_read_port=one, formal_history_port=one, handover_port=one,
            write_port=one, commit_guard_port=one))

    def test_gate_cap_and_semantic_edge(self):
        from engines.support_engine.m13_report import (
            cap_stage4_gate, semantic_edge_matches)
        self.assertEqual(ReportGateStatus.PARTIAL_WITH_DISCLOSURE,
                         cap_stage4_gate(ReportGateStatus.GENERATED,
                                         restricted_present=True))
        rs = _stage4_result_set()
        proj = next(e for e in rs.handover_edges
                    if e.consumer_node_id == "M08_MAINLINE_ADJUDICATION")
        read = _stage4_read(rs, status=ArtifactStatus.BLOCKED,
                            elig=PublishEligibility.WITHHELD,
                            ref=proj.upstream_ref_or_rs05_key)
        edge = _stage4_edge(
            read, DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
            proj.semantic_reason_codes)
        self.assertTrue(semantic_edge_matches(
            proj, edge, upstream_ref=proj.upstream_ref_or_rs05_key))
        self.assertFalse(semantic_edge_matches(
            replace(proj, verdict="HANDOVER_ALLOW_DEFINITIVE"), edge,
            upstream_ref=proj.upstream_ref_or_rs05_key))


    def test_hard_anchor_narrow_predicate(self):
        from core.contracts.m01 import Diagnostic
        from core.contracts.m02 import EquityDailyAnchorSnapshot
        from core.contracts.m02 import PublishEligibility as M02Eligibility
        from core.contracts.m12 import WritePortKind
        from engines.support_engine.m13_report import (
            restricted_hard_anchor_admission)
        from runtime import e2e_stage4_registry as reg
        rs = _stage4_result_set()
        entry = next(e for e in rs.audit_only_pinned_refs
                     if e.declared_role.value == "RESTRICTED_DISCLOSURE_ONLY")
        def make(stock="000001.SZ"):
            payload = EquityDailyAnchorSnapshot(
                "EQUITY_DAILY_ANCHOR_SNAPSHOT", DAY, CUTOFF, stock, None,
                Decimal("12.1800"), Decimal("12.2000"), Decimal("12.0200"),
                Decimal("12.1000"), Decimal("12.1100"), Decimal("-0.0826"),
                Decimal("966968.8400"), Decimal("1170803424.9000"),
                "m01", "stock_daily_snapshot", "PARTIAL", "CURRENT_READ",
                None, None, "M02-v0.3", "M02-EQUITY-ANCHOR-v0.1",
                ArtifactStatus.PARTIAL, M02Eligibility.WITHHELD,
                M02Eligibility.WITHHELD, (Diagnostic("UNKNOWN_NAME", "x"),), entry.content_digest,
                "M02-EQUITY-ANCHOR-DIGEST-v1")
            read = _stage4_read(
                payload, status=ArtifactStatus.PARTIAL,
                elig=PublishEligibility.WITHHELD,
                ref=entry.pinned_version_ref, producer="M02",
                kind="EQUITY_DAILY_ANCHOR_SNAPSHOT", target=stock,
                asset_category=AssetCategory.CORE_AUTHORITATIVE,
                authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                write_port=WritePortKind.RW, subject_ref=f"equity:{stock}",
                contract_version="M02-v0.3",
                rule_version="M02-EQUITY-ANCHOR-v0.1",
                digest_schema_version="M02-EQUITY-ANCHOR-DIGEST-v1",
                plan_id=None, plan_version=None, scope_tag=None)
            edge = _stage4_edge(
                read, DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
                ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",))
            return read, edge
        read, edge = make()
        f = lambda r=read, e=edge, **kw: restricted_hard_anchor_admission(**{
            "audience_view": AudienceView.INTERNAL_PREVIEW, "read_result": r,
            "edge": e, "audit_entry": entry, "binding_verified": True, **kw})
        self.assertTrue(f().admitted, f().reason_codes)
        self.assertEqual("PA4", f().pa_class)
        self.assertFalse(f(audience_view=AudienceView.CLIENT_FACING).admitted)
        other, other_edge = make("000002.SZ")
        self.assertFalse(f(other, other_edge).admitted)
        self.assertFalse(f(e=replace(
            edge, reason_codes=("M12_PERMISSION_DENIED",))).admitted)


    def test_conflict_exact_and_skipped_reread(self):
        from engines.support_engine.m12_collaboration import (
            authoritative_internal_scope_conflict as m12_conflict)
        from engines.support_engine.m13_report import (
            authoritative_internal_scope_conflict, skipped_verifications)
        self.assertIs(m12_conflict, authoritative_internal_scope_conflict)
        from tests.unit.test_stage4_content import _m05_asset, _m07_asset
        payload = _m07_asset(0).payload
        self.assertIs(False, authoritative_internal_scope_conflict(
            payload, producer_module="M07"))
        _u = _m07_asset(0, unknown=True).payload
        conflicted = replace(
            _u, has_internal_scope_conflict=True,
            credibility_diagnostics=replace(
                _u.credibility_diagnostics,
                conflict_evidence_codes=("M07_CONFLICT_MEMBER_RELATION",)))
        self.assertIs(True, authoritative_internal_scope_conflict(
            conflicted, producer_module="M07"))
        for bad in (None, 0):  # DTO 构造面已拒非 exact bool
            with self.assertRaises(ValueError):
                replace(payload, has_internal_scope_conflict=bad)
        self.assertIsNone(authoritative_internal_scope_conflict(
            {"has_internal_scope_conflict": False}, producer_module="M07"))
        # CW skipped 文本与重读 M05 分区不符即拒（合成 CW 只有 root-a）。
        records, problems = skipped_verifications(
            result_set=_stage4_result_set(),
            m05_payload=_m05_asset().payload,
            criticality=SlotCriticality.REQUIRED_CORE)
        self.assertTrue(problems)
        self.assertTrue(all(
            r.verification_verdict
            is SlotVerificationVerdict.AUTHORITATIVE_SKIPPED_LIVE_EXISTING
            for r in records))


if __name__ == "__main__":
    unittest.main()
