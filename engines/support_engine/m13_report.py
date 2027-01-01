"""AlphaPilot Phase 1A M13 通用报告生成引擎（Contract v0.1，RS-06）。

依据 AP-PHASE1A-M13-CONTRACT-v0.1.md §1/§2.4/§3.2/§3.3/§4/§5.2/§7.2/
附表 A（核心 221 态 = A.1 62 + A.2 15 + A.3 138 + A.4 6，另 A.5 辅助
门控）与详细设计 v0.1 C1-C7。纯分类器 / 摘要 / 渲染 / 脱敏与
M13ReportService 同居一文件；服务层真正调用同一套纯逻辑，不维护第二套、
无测试专用旁路。唯一读写经同一 M12Service 实例的 pinned / RS-05 / 交接 / WR 写 /
WR 守卫五能力面，stale 端口恒 None；本文件零 SQL、零直连存储或
外部源、零重算重跑、零 latest、零 fallback/mock/默认值填充。首期仅
POST_MARKET_REVIEW 且强制绑定 M14 AP-R26。

OPEN 落点（全部 fail-closed 保留，不自裁关闭）：
- OPEN-M13-01：构造注入的 ApprovedSlotCriticalityPolicy 未冻结/缺槽位/
  字段非法 -> CRITICALITY_UNVERIFIED_OR_UNDECIDED -> A_BLK；本文件不含
  任何默认核心清单。
- OPEN-M13-02（联动 OPEN-M12-06）：过时唯一消费 M12_STALE_PROJECTION，
  规则未 FROZEN/端口缺失/绑定错配恒 STALE_CHECK_UNKNOWN，FRESH 不可达。
- OPEN-M13-03：非法唯一认 M12 PA4；一般槽位 A_BLK，唯一例外是登记
  000001.SZ 硬锚的 INTERNAL_PREVIEW 受限披露。已保存、全绑定、真边
  状态性拒的 BLOCKED/NE/UNKNOWN WITHHELD 只按裁定 A 受限准入，报告
  恒 WITHHELD、零批准/发布/客户面，无凭证或开关。
- OPEN-M13-04：open_m13_04_policy_frozen 非 True 时内部视图/编辑/合格
  对象批准发布全拒；不自创主体（含 Owner）。CLIENT_FACING 生成/读取只
  核显式 can_generate/can_read_client_facing。
- OPEN-M13-05：模板只认构造注入的静态获准清单（空清单即 GA2 全拒）；
  CONTROLLED_LLM_SYNTHESIS 生成入口恒拒（摘要条件键仍按 §4.6 实现，
  供冻结后与金向量重算）。渲染器是确定性结构渲染，不冒充获准视觉版式。
- OPEN-M13-06：信念数值分键检出即 D2；不填 0/-2，不造每日强弱标签。
- OPEN-M13-07：龙虎榜无供应口，只披露缺失，不伪造槽位数据。
- OPEN-M13-08：44 诊断码按合同草案封闭集使用，不扩码、不改边界。
- OPEN-M13-09：单模块/盘前/延期类型 GA1 硬拒，AP-R26 绑定必填。
- OPEN-M13-10：阶段4 AP-R26 dataclass、登记 kind、minimal 与 WR 草稿
  verifier 已对齐；B4-01 硬门已翻开，Mira #15 7688397123 确认
  16 MiB 工程硬限后只注册 M13 草稿路由，批准/发布仍不伪造正向。

合同未定/冲突选择（原文未给唯一定义处，fail-closed 并在此登记）：
1. 文件头争议：Contract 自标 DRAFT/NOT_FROZEN「不授权代码开发」，与
   Mira #15 7620007522 派单实现口径不一致；按派单实现，争议登记不自裁。
2. 阶段4构造面：pinned、RS-05、交接、WR 写、WR 守卫五端口要么全
   None，要么全非 None、两两同一对象且 exact M12Service；stale 必须
   None。内部预览只认登记模板、槽位政策、M13 主体与政策版本，M12
   主体 artifact kinds 精确为 {M13_REPORT_DRAFT}，零客户/批准/发布/
   编辑权限。缺失不造假实现。
3. B4-01 硬门：AP_R26_PAYLOAD_SHAPE_FROZEN 已于 Mira #15
   7687629041 预审 PASS 后单独翻开，依据集成合同 §8 D1 授权与派单
   闭合口径，不表示 Owner 已冻结 OPEN-M14-01；无构造器/载荷/运行
   环境注入开关。生成链先读根、核 exact PostMarketReviewResultSet、
   全绑定/闭合/真摘要/自然键/装配格、真根边与受限谓词，再进
   C2-C6。唯一载荷真源是 M14 dataclass 与逐槽 pinned DTO，旧 dict
   自报面已删除；descriptor target/scope（含 None）手工精确核。
   WR 只认登记表 16 MiB 工程硬限与唯一草稿路由。
4. RS-05 只认登记固定 snapshot version：M13 直读后立即核真边，
   records 每条 is_live 认 exact bool、只取 True，并与 M14 投影的
   ids/version/basis/date/cutoff/legal-empty 双核。records>0 且
   0 Live 是 VERIFIED_ZERO_LIVE，不冒充合法空或 has-live。
5. 交接状态码只许 M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY
   与 M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP；echo、class/plan、
   binding/causal、permission、store 码全是绑定/来源拒。conflict 与
   M12 共用 authoritative_internal_scope_conflict，PA 独立重算
   classify_pa；PA7 不置主体或 consumer coexisting 旗，边保持状态性
   拒。根 FAILED 归 REPORT_FAILED，其余未准入整集 BLOCKED。
6. A_src 只认已核 SlotVerificationRecord verdict、criticality、live
   与 independent content：FAILED 核心 A_FAIL；真缺席/非法/绑定错/
   criticality 未核 A_BLK；受限核心与权威 skipped 至少 A_PART；硬锚
   不进核心集合、只单独封顶 gate。独立内容只认已核 SAVED 且
   VERIFIED_OK 的 M02/M05 COMPLETE/PARTIAL，不信 CW 自报布尔。
7. 渲染版式未冻结（OPEN-M13-05）：确定性结构 HTML，区块按
   (section_domain, slot_id) 排序、披露锚点 data-disclosure-code、
   内嵌图表只认载荷 inline_charts=[{chart_id, inline_format, svg}]
   且 svg 零外部引用；无图表不伪造图表。模板
   required_disclosure_anchors 未被模型披露码覆盖归 D2。信念数值
   门（H3）= FORBIDDEN_BELIEF_SCORE_KEYS 精确键集保留，另加任一
   区块递归键名归一化含 belief/confidence/conviction/信念/置信
   且值为数值（非 bool）即 D2。
   第二道脱敏按渲染分段扫描：证据锚区块内仅豁免该槽位白名单代码，
   其余分段（含标题/披露/自由文字）零豁免；结构禁入标记见
   STRUCTURAL_T3_MARKERS。探针为空不等于跳过——结构检出恒执行。
8. WR 草案 persisted_at：M12 SaveHandoverReceipt 无此字段（与合同
   §3.2「M12 返回 aware UTC persisted_at」冲突），SAVED 后经
   READ_PINNED 回读 descriptor.persisted_at 并复核回显/摘要，
   回读失败按 SAVE_FAILED（已调用，不声称零写）。M13-DIGEST-v1
   路由缺失时 M12 写口自返 M12_DIGEST_VERIFIER_UNFROZEN，本文件只
   透传映射、不造注册回执。写口 error_code 映射：只读/未冻结/
   冲突/越权四类精确识别，其余 M13_WR_SAVE_FAILED。
9. 目标载体形状：M12 payload_view 须为对应保存前载荷
   （ReportDraftSavePayload/ApprovedSnapshotSavePayload/
   PublishAuthorizationSavePayload），保存后记录由载荷+descriptor
   组装；批准记录 wr_commit_seq 在 descriptor 无字段（OPEN-M13-10），
   只认固化序投影条目，缺失即序不可核验。历史记录精确重放以
   版本+主体+全量绑定字段+重算摘要相等判定（at 不入摘要）。
   最小元数据口缺失/异常：读/编辑/纠偏/过时 REPORT_FAILED，
   批准/发布 *_DENIED（授权前绝不改读正文）。编辑/纠偏回读 AP-R26
   根时草案载荷无 plan_id/version 字段，M12 CW 读口可能拒识并按
   探针源不可用/阻断 fail-closed（合同字段缺口，待 OPEN-M13-10）。
10. 阶段内多项违约只报首命中码（顺序即本文件守卫顺序）；诊断
    message 不夹带 T3 载荷。edit_id/referral_id 由内容摘要派生
    （确定性，非随机）；edited_at/approved_at 等墙钟不入摘要。
    只读模式写动作不调用写口、直接按 WA2 映射（合同称「已发起
    遭拒识」，本文件零正式库副作用优先，终态与 A.2 一致）。
    READ_REPORT_VIEW 目标为 Draft 时 RP0 展示 NOT_PUBLISHABLE_VIEW
    （SN2），为发布记录时按快照历史 HP2 展示；固化序/历史不可
    核验时未发布快照 NOT_PUBLISHABLE_VIEW+提示，已发布不降格。
"""

from __future__ import annotations

import hashlib
import html as _html
import json
import math
import re
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping

from core.contracts.m01 import Diagnostic
from core.contracts.m02 import EquityDailyAnchorSnapshot, MarketEnvironmentComposite
from core.contracts.m05 import (
    ArtifactStatus, DownstreamDispatchEligibility, FixedCandidateSet,
    PublishEligibility, SaveStatus,
)
from core.contracts.m06 import IndustryLogicEvaluationResult
from core.contracts.m07 import MarketRecognitionResult
from core.contracts.m08 import MainlineAdjudicationBatchResult
from core.contracts.m12 import (
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    DependencyHandoverVerdict,
    ExecutionContext,
    ExecutionMode,
    FormalHistorySnapshotEnvelope,
    FormalHistorySnapshotRequest,
    HandoverEdgeRecord,
    HandoverBindingExpectation,
    HandoverEdgeKind,
    M12AssetWritePort,
    M12FormalHistoryReadPort,
    M12HandoverCoordinatorPort,
    M12PinnedAssetReadPort,
    OperationChannel,
    OptionalEdgeFailPolicy,
    PinnedAssetReadRequest,
    PinnedAssetReadResult,
    PinnedHandoverVerifyRequest,
    Rs05HandoverKind,
    Rs05HandoverVerifyRequest,
    Rs05SnapshotExpectation,
    SaveHandoverReceipt,
    SnapshotDomain,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m13 import (
    CONTRACT_VERSION_M13,
    DIGEST_SCHEMA_VERSION_M13,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    M13_WR_ARTIFACT_KIND_APPROVAL,
    M13_WR_ARTIFACT_KIND_DRAFT,
    M13_WR_ARTIFACT_KIND_PUBLISH,
    READ_SEMANTICS_PHASE1A,
    SNAPSHOT_ORDER_PROJECTION_PROVIDER_M12,
    STALE_PROJECTION_PROVIDER_M12,
    ApprovalActionOutcome,
    ApprovalState,
    ApprovedSlotCriticalityEntry,
    ApprovedSlotCriticalityPolicy,
    ApprovedSnapshotRecord,
    ApprovedSnapshotRequest,
    ApprovedSnapshotResponse,
    ApprovedSnapshotSavePayload,
    ApprovedTemplateDescriptor,
    AssetDeliveryMode,
    AudienceView,
    DimensionSnapshotOrderProjection,
    DisclosureItem,
    DisclosureTier,
    EditActionOutcome,
    EmbeddedChartEntry,
    EpistemicLayer,
    GenerationMode,
    M13DiagnosticCode,
    M13M12StaleProjectionReadPort,
    M13M12WrCommitGuardPort,
    M13OperationKind,
    M13RequestContext,
    MinimalTargetAuthMetadata,
    ObjectHistoryQueryProjection,
    PinnedRefDigestAnchor,
    PublishActionOutcome,
    PublishAuthorizationRecord,
    PublishAuthorizationRequest,
    PublishAuthorizationResponse,
    PublishAuthorizationSavePayload,
    PublishState,
    ReadViewOutcome,
    ReferralActionOutcome,
    RenderedFormat,
    RenderedReportArtifact,
    ReportDocumentModel,
    ReportDraftSavePayload,
    ReportEditAuditPayload,
    ReportEditAuditRecord,
    ReportEditResponse,
    ReportGateAndDisclosureDecision,
    ReportGateDiagnosticResult,
    ReportGateStatus,
    ReportGenerationRequest,
    ReportGenerationResponse,
    ReportSectionBlock,
    ReportSynthesisEditRequest,
    ReportType,
    ReportVersionRecord,
    ReportViewReadRequest,
    ReportViewReadResponse,
    ReportWrSaveFailureEnvelope,
    SectionDomain,
    SlotCriticality,
    SlotVerificationRecord,
    SlotVerificationVerdict,
    StaleCheckActionOutcome,
    StaleCheckProjection,
    StaleProjectionCheckRequest,
    StaleProjectionCheckResponse,
    StaleStatus,
    StatementCategory,
    SupersededAdvisoryCode,
    T3SuppressionEntry,
    TemplateApprovalStatus,
    UpstreamCorrectionReferral,
    UpstreamCorrectionReferralRequest,
    UpstreamCorrectionReferralResponse,
    WrCommitConflictKind,
    WrRecordNamespace,
    ZeroLiveSnapshotVerification,
    ZeroLiveSourceKind,
    ZeroLiveVerificationStatus,
)

from core.contracts.m14 import (
    FULL_MARKET_UNFILTERED_SCOPE,
    AssemblyEdgeClass,
    AssemblyNodeExecutionRecord,
    AuditOnlyPinnedRefEntry,
    DeclaredNodeRole,
    ExplicitGapDisclosureEntry,
    FullMarketLiveAnchorProjection,
    LiveAnchorVerdict,
    M14DiagnosticCode,
    NodeAssemblyDisposition,
    PinnedModuleRefEntry,
    PostMarketReviewResultSet,
    SemanticHandoverEdgeProjection,
)
from engines.support_engine.m12_collaboration import (
    M12Service, authoritative_internal_scope_conflict, classify_pa,
)
from engines.support_engine.m13_stage4_content import (
    VerifiedSlotAsset, build_stage4_disclosures, build_stage4_sections,
)
from engines.support_engine.m14_assembly import (
    anchor_axis, classify_assembly, compute_result_set_digest, core_axis,
    opt_axis,
)
from engines.support_engine.stage4_identity import (
    derive_report_version, result_set_version_from_payload,
    rs05_snapshot_version_for_date, validate_plain_any,
)
from runtime import e2e_stage4_registry as registry

DC = M13DiagnosticCode
# B4-01：Mira #15 7687629041 预审 PASS 后单独提交翻门；依据集成合同
# §8 D1 授权与派单闭合口径，不表示 Owner 已冻结 OPEN-M14-01。
# 结构性硬门常量，无构造器/载荷/运行环境注入开关，绝不运行时置位。
AP_R26_PAYLOAD_SHAPE_FROZEN = True
READONLY_MODES = frozenset({ExecutionMode.READONLY_REPLAY,
                            ExecutionMode.A04_FILE_VERIFICATION})
VALID_GATES = frozenset({ReportGateStatus.GENERATED,
                         ReportGateStatus.PARTIAL_WITH_DISCLOSURE})
BLOCKED_GATES = frozenset({ReportGateStatus.BLOCKED_OR_INCOMPLETE,
                           ReportGateStatus.REPORT_FAILED})
NAMESPACE_KIND = {
    WrRecordNamespace.REPORT_DRAFT: M13_WR_ARTIFACT_KIND_DRAFT,
    WrRecordNamespace.APPROVAL_SNAPSHOT: M13_WR_ARTIFACT_KIND_APPROVAL,
    WrRecordNamespace.PUBLISH_AUTHORIZATION: M13_WR_ARTIFACT_KIND_PUBLISH,
}
SOURCE_REJECTION_REASON_CODES = frozenset({
    "M12_PERMISSION_DENIED", "M12_ON_DEMAND_PORT_CLOSED",
    "M12_ASSET_CLASS_OR_PLAN_MISMATCH", "M12_HANDOVER_ECHO_OR_SAVE_INVALID",
    "M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH", "M12_IMPLICIT_LATEST_FORBIDDEN",
    "M12_RAW_SQL_FORBIDDEN", "M12_BYPASS_M01_FORBIDDEN",
})
STRUCTURAL_T3_MARKERS = (
    "T3_INTERNAL_ONLY", "internal_only_audit_sections", "STRONG_STOCK_FULL_LIST",
    "POOL_INTERNAL_AUDIT", "INTERNAL_DECISION_GRID", "EXT_11_TABLE",
    "AP_R44_WEAK_TO_STRONG", "AP_R45_ONE_TO_TWO", "AP_R46_POOL_COMPARISON",
    "INTERNAL_ONLY_NON_APPROVABLE_NON_PUBLISHABLE",
)
FORBIDDEN_BELIEF_SCORE_KEYS = frozenset({
    "belief_score", "belief_index", "belief_total_score", "confidence_percent",
    "confidence_percentage", "conviction_score", "信念总分", "信念指数",
    "置信百分比",
})
_EXTERNAL_REF = re.compile(
    r"<\s*(?:script|link|img|iframe|embed|object|source|video|audio)\b"
    r"|\b(?:src|href|xlink:href)\s*=\s*[\"'](?!#|data:)"
    r"|url\s*\(\s*(?![\"']?data:)|@import\b|https?://|//[A-Za-z0-9.-]+/",
    re.IGNORECASE)
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_XMLNS = re.compile(r"\bxmlns(?::[A-Za-z0-9_-]+)?\s*=\s*(?:\"[^\"]*\"|'[^']*')",
                    re.IGNORECASE)


def _has_external_ref(text: str) -> bool:
    """外部可见资源检出；xmlns 命名空间标识符（如 GV 内嵌 SVG 的
    http://www.w3.org/2000/svg）不是取回资源的外部引用，先剔除再查。"""
    return _EXTERNAL_REF.search(_XMLNS.sub("", text)) is not None


def _diag(code: DC, message: str, field: str | None = None) -> Diagnostic:
    return Diagnostic(code=code.value, message=message, field=field)


def is_blank(v: Any) -> bool:
    return not isinstance(v, str) or not v.strip()


def is_implicit_ref(v: Any) -> bool:
    return (is_blank(v) or v.strip().lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS
            or v.strip().upper() == "TMP"
            or v.strip().upper().startswith(("TMP:", "TMP/", "TMP_")))


def is_aware(v: Any) -> bool:
    return isinstance(v, datetime) and v.tzinfo is not None and v.utcoffset() is not None


def is_sha256(v: Any) -> bool:
    return isinstance(v, str) and _SHA256.match(v) is not None


@dataclass(frozen=True)
class CellResult:
    """附表 A 单格裁定：格号 + 唯一终态 + 封闭诊断码（可无）。"""
    cell: str
    outcome: Any
    code: DC | None = None


def _check_axis(value: str, allowed: tuple[str, ...], name: str) -> str:
    if value not in allowed:
        raise ValueError(f"{name}={value!r} 不在封闭轴 {allowed}")
    return value


# ---------------------------------------------------------------------------
# 附表 A.1 生成 62 态：GA 前置 + R_read(4) × A_src(5) × D_rend(3)
# ---------------------------------------------------------------------------

R_READ_STATES = ("R1", "R2", "R3", "R4")
A_SRC_STATES = ("A_FAIL", "A_BLK", "A_ALL_NE", "A_PART", "A_FULL")
D_REND_STATES = ("D1", "D2", "D3")


def classify_generation_precondition(ga1_ok: bool, ga2_ok: bool) -> str:
    if ga1_ok is not True:
        return "GA1"
    if ga2_ok is not True:
        return "GA2"
    return "GA3"


def classify_read_state(*, technical_failed: bool, bad_shape: bool,
                        binding_mismatch: bool) -> str:
    """R2 > R3 > R4 > R1（技术故障先行，未知形状入补集）。"""
    if technical_failed:
        return "R2"
    if bad_shape:
        return "R3"
    if binding_mismatch:
        return "R4"
    return "R1"


def classify_render_state(*, d3_failed: bool, d2_omitted: bool) -> str:
    if d3_failed:
        return "D3"
    if d2_omitted:
        return "D2"
    return "D1"


def classify_generation(r_read: str, a_src: str, d_rend: str) -> CellResult:
    """G-B 60 格唯一映射（G1 15/G2 30/G3 3/G4 6/G5 2/G6 2/G7 1/G8 1）。"""
    _check_axis(r_read, R_READ_STATES, "R_read")
    _check_axis(a_src, A_SRC_STATES, "A_src")
    _check_axis(d_rend, D_REND_STATES, "D_rend")
    if r_read == "R2":
        return CellResult("G1", ReportGateStatus.REPORT_FAILED,
                          DC.M13_M12_READ_TECHNICAL_FAILED)
    if r_read in ("R3", "R4"):
        return CellResult("G2", ReportGateStatus.BLOCKED_OR_INCOMPLETE,
                          DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE if r_read == "R3"
                          else DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
    if a_src == "A_FAIL":
        return CellResult("G3", ReportGateStatus.REPORT_FAILED,
                          DC.M13_CORE_SLOT_UPSTREAM_FAILED)
    if a_src in ("A_BLK", "A_ALL_NE"):
        return CellResult("G4", ReportGateStatus.BLOCKED_OR_INCOMPLETE,
                          DC.M13_CORE_SLOT_BLOCKED_OR_ABSENT_OR_ILLEGAL_WITHHELD)
    if d_rend == "D3":
        return CellResult("G5", ReportGateStatus.REPORT_FAILED,
                          DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE)
    if d_rend == "D2":
        return CellResult("G6", ReportGateStatus.BLOCKED_OR_INCOMPLETE,
                          DC.REQUIRED_DISCLOSURE_OMITTED)
    if a_src == "A_PART":
        return CellResult("G7", ReportGateStatus.PARTIAL_WITH_DISCLOSURE)
    return CellResult("G8", ReportGateStatus.GENERATED)


def slot_criticality_for(entry: ApprovedSlotCriticalityEntry | None,
                         live: ZeroLiveVerificationStatus, *,
                         policy_frozen: bool) -> SlotCriticality:
    """OPEN-M13-01 定级全函数；UNKNOWN 强制按有 Live 从严。"""
    unverified = SlotCriticality.CRITICALITY_UNVERIFIED_OR_UNDECIDED
    if policy_frozen is not True or entry is None:
        return unverified
    allowed = (SlotCriticality.REQUIRED_CORE, SlotCriticality.NON_CORE_OPTIONAL)
    if (entry.criticality_when_has_live not in allowed
            or entry.criticality_when_verified_zero_live not in allowed
            or is_blank(entry.slot_id) or is_blank(entry.producer_module)
            or is_blank(entry.artifact_kind)
            or entry.scope_cardinality not in
            ("MARKET_WIDE", "PER_LIVE_MAINLINE", "PER_SUBJECT_OBJECT")):
        return unverified
    if live is ZeroLiveVerificationStatus.VERIFIED_ZERO_LIVE:
        return entry.criticality_when_verified_zero_live
    if live in (ZeroLiveVerificationStatus.VERIFIED_HAS_LIVE,
                ZeroLiveVerificationStatus.LIVE_SNAPSHOT_UNKNOWN):
        return entry.criticality_when_has_live
    return unverified


def is_illegal_withheld(status: ArtifactStatus | None,
                        eligibility: PublishEligibility | None,
                        reason_codes: tuple[str, ...] = ()) -> bool:
    """非法唯一认 M12 PA4（阶段4删 M13 第二口径；边码不作判据）。

    本签名无 payload，故 conflict 以 False 入 PA；槽位/根准入另独立核
    conflict exact False 并以真 conflict 重算 classify_pa。
    """
    del reason_codes
    return (status is not None and eligibility is PublishEligibility.WITHHELD
            and classify_pa(status, eligibility,
                            has_internal_scope_conflict=False) == "PA4")


def classify_source_state(records: tuple[SlotVerificationRecord, ...],
                          live: ZeroLiveVerificationStatus, *,
                          has_independent_effective_content: bool) -> str:
    """阶段4：只认已核 verdict/criticality/live/independent。

    不再以 WITHHELD、BLOCKED 或 HANDOVER_REJECT_BLOCKED 一刀切；受限与
    权威 skipped 不触发 A_BLK、至少 A_PART。硬锚记录不进核心集合，
    由 gate 封顶面单独合取（调用方不传硬锚入本函数）。
    """
    V = SlotVerificationVerdict
    core = [r for r in records
            if r.slot_criticality is SlotCriticality.REQUIRED_CORE]
    if any(r.verification_verdict in (V.FAILED_CORE_UPSTREAM,
                                      V.FAILED_READ_TECHNICAL) for r in core):
        return "A_FAIL"
    blocked = {V.BLOCKED_MISSING_OR_UNSAVED_OR_BAD_SHAPE,
               V.BLOCKED_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
               V.BLOCKED_CRITICALITY_UNVERIFIED_OR_UNDECIDED,
               V.BLOCKED_CORE_NOT_PROVIDED_OR_ABSENT,
               V.BLOCKED_ILLEGAL_WITHHELD,
               V.BLOCKED_CORE_STATUS_OR_LEGAL_WITHHELD,
               V.NOT_PROVIDED_NON_CORE, V.RESTRICTED_HARD_ANCHOR_DISCLOSURE}
    if (live in (ZeroLiveVerificationStatus.REJECTED_INVALID,
                 ZeroLiveVerificationStatus.READ_FAILED)
            or not core
            or any(r.slot_criticality
                   is SlotCriticality.CRITICALITY_UNVERIFIED_OR_UNDECIDED
                   for r in records)
            or any(r.verification_verdict in blocked for r in core)
            or any(r.verification_verdict in blocked - {V.NOT_PROVIDED_NON_CORE}
                   for r in records if r not in core)):
        return "A_BLK"
    if (not any(r.verification_verdict is V.VERIFIED_OK for r in core)
            and has_independent_effective_content is not True):
        return "A_ALL_NE"
    if live in (ZeroLiveVerificationStatus.VERIFIED_ZERO_LIVE,
                ZeroLiveVerificationStatus.LIVE_SNAPSHOT_UNKNOWN):
        return "A_PART"
    if any(r.verification_verdict is not V.VERIFIED_OK for r in records):
        return "A_PART"
    return "A_FULL"


def classify_zero_live(*, technical_failed: bool, shape_ok: bool, binding_ok: bool,
                       read_status: ArtifactStatus | None,
                       is_verified_legal_empty: Any,
                       record_count: int | None = None,
                       live_count: int | None = None) -> ZeroLiveVerificationStatus:
    """C2 严格四分 + 技术先行。给计数时 legal_empty 只认 records==0，
    records>0 且 0 Live 为 VERIFIED_ZERO_LIVE，绝不误判 has-live。"""
    if technical_failed:
        return ZeroLiveVerificationStatus.READ_FAILED
    legal_shape = ((read_status is ArtifactStatus.COMPLETE
                    and type(is_verified_legal_empty) is bool)
                   or (read_status is ArtifactStatus.UNKNOWN
                       and is_verified_legal_empty is None))
    if not (shape_ok and binding_ok and legal_shape):
        return ZeroLiveVerificationStatus.REJECTED_INVALID
    if read_status is ArtifactStatus.UNKNOWN:
        return ZeroLiveVerificationStatus.LIVE_SNAPSHOT_UNKNOWN
    if record_count is not None or live_count is not None:
        if (type(record_count) is not int or type(live_count) is not int
                or not 0 <= live_count <= record_count
                or is_verified_legal_empty != (record_count == 0)):
            return ZeroLiveVerificationStatus.REJECTED_INVALID
        return (ZeroLiveVerificationStatus.VERIFIED_ZERO_LIVE
                if live_count == 0
                else ZeroLiveVerificationStatus.VERIFIED_HAS_LIVE)
    return (ZeroLiveVerificationStatus.VERIFIED_ZERO_LIVE if is_verified_legal_empty
            else ZeroLiveVerificationStatus.VERIFIED_HAS_LIVE)


# ---------------------------------------------------------------------------
# 附表 A.2 WR 保存 15 态：WA0-WA2 + H_store(2) × K_ver(3) × R_check(2)
# ---------------------------------------------------------------------------

WR_ENTRIES = (M13OperationKind.GENERATE_REPORT, M13OperationKind.EDIT_SYNTHESIS_TEXT,
              M13OperationKind.APPROVE_SNAPSHOT, M13OperationKind.PUBLISH_AUTHORIZATION)


@dataclass(frozen=True)
class WrSaveOutcome:
    cell: str
    wr_save_status: SaveStatus
    outcome: str  # SAVED / SAVE_FAILED / NOT_ATTEMPTED / 入口封闭 outcome 名
    code: DC | None = None
    idempotent_reused: bool = False
    force_report_failed: bool = False  # 仅 GENERATE_REPORT 已调用失败


def classify_wr_precondition(*, attempted: bool, precondition_ok: bool,
                             auth_ok: bool) -> str:
    if attempted is not True:
        return "WA0"
    if precondition_ok is not True:
        return "WA1"
    if auth_ok is not True:
        return "WA2"
    return "WA3"


def classify_receipt(receipt: SaveHandoverReceipt | None, verified_digest: str, *,
                     guard: Any = None, namespace: WrRecordNamespace | None = None) -> str:
    """基础三条件 + 批准/发布生效点自洽门；RC2 为数学完整补集。"""
    if (receipt is None or receipt.save_status is not SaveStatus.SAVED
            or is_blank(receipt.pinned_version_ref)
            or is_blank(receipt.echoed_content_digest)
            or receipt.echoed_content_digest != verified_digest):
        return "RC2"
    if namespace in (WrRecordNamespace.APPROVAL_SNAPSHOT,
                     WrRecordNamespace.PUBLISH_AUTHORIZATION):
        if (guard is None or guard.commit_guard_verified is not True
                or guard.conflict_kind is not None):
            return "RC2"
        if namespace is WrRecordNamespace.APPROVAL_SNAPSHOT and (
                not is_aware(guard.wr_persisted_at)
                or type(guard.wr_commit_seq) is not int or guard.wr_commit_seq < 0):
            return "RC2"
        if guard.wr_persisted_at is not None and not is_aware(guard.wr_persisted_at):
            return "RC2"
    return "RC1"


def _wr_failed(entry: M13OperationKind, cell: str, code: DC,
               outcome: str = "SAVE_FAILED") -> WrSaveOutcome:
    return WrSaveOutcome(cell, SaveStatus.SAVE_FAILED, outcome, code,
                         force_report_failed=entry is M13OperationKind.GENERATE_REPORT)


def classify_wr_save(entry: M13OperationKind, wa: str, *, h_store: str | None = None,
                     k_ver: str | None = None, r_check: str | None = None,
                     failure_kind: str | None = None,
                     conflict_kind: WrCommitConflictKind | None = None) -> WrSaveOutcome:
    """A.2 全 15 态按入口精确映射。failure_kind: COMMIT_GUARD_UNVERIFIABLE /
    DIGEST_VERIFIER_UNFROZEN / READONLY / AUTH_GUARD / PRECONDITION。"""
    if entry not in WR_ENTRIES:
        raise ValueError(f"WR 入口 {entry!r} 不在封闭集")
    _check_axis(wa, ("WA0", "WA1", "WA2", "WA3"), "W-A")
    if wa == "WA0":
        return WrSaveOutcome("WA0", SaveStatus.NOT_ATTEMPTED, "NOT_ATTEMPTED")
    if wa == "WA1":
        if failure_kind == "COMMIT_GUARD_UNVERIFIABLE" and entry in (
                M13OperationKind.APPROVE_SNAPSHOT, M13OperationKind.PUBLISH_AUTHORIZATION):
            approve = entry is M13OperationKind.APPROVE_SNAPSHOT
            return WrSaveOutcome(
                "WA1", SaveStatus.NOT_ATTEMPTED,
                "APPROVAL_COMMIT_GUARD_UNVERIFIABLE" if approve
                else "PUBLISH_COMMIT_GUARD_UNVERIFIABLE",
                DC.APPROVAL_COMMIT_GUARD_UNVERIFIABLE if approve
                else DC.PUBLISH_COMMIT_GUARD_UNVERIFIABLE)
        return _wr_failed(entry, "WA1",
                          DC.M12_DIGEST_VERIFIER_UNFROZEN
                          if failure_kind == "DIGEST_VERIFIER_UNFROZEN"
                          else DC.M13_WR_SAVE_FAILED)
    if wa == "WA2":
        if failure_kind == "READONLY":
            return _wr_failed(entry, "WA2", DC.M12_READONLY_MODE_WRITE_DENIED)
        if entry is M13OperationKind.GENERATE_REPORT:
            return _wr_failed(entry, "WA2", DC.PERMISSION_DENIED)
        return _wr_failed(entry, "WA2", DC.PERMISSION_DENIED, "PERMISSION_DENIED")
    _check_axis(h_store or "", ("HS1", "HS2"), "H_store")
    _check_axis(k_ver or "", ("KV1", "KV2", "KV3"), "K_ver")
    _check_axis(r_check or "", ("RC1", "RC2"), "R_check")
    cell = f"{h_store}/{k_ver}/{r_check}"
    if h_store == "HS2":
        return _wr_failed(entry, cell, DC.M13_WR_SAVE_FAILED)
    if k_ver == "KV3":
        if conflict_kind is WrCommitConflictKind.ALREADY_APPROVED:
            return _wr_failed(entry, cell, DC.APPROVAL_CONFLICT_ALREADY_APPROVED,
                              "APPROVAL_CONFLICT_ALREADY_APPROVED")
        if conflict_kind is WrCommitConflictKind.ALREADY_PUBLISHED:
            return _wr_failed(entry, cell, DC.PUBLISH_CONFLICT_ALREADY_PUBLISHED,
                              "PUBLISH_CONFLICT_ALREADY_PUBLISHED")
        if conflict_kind is WrCommitConflictKind.SUPERSEDED_BY_NEWER_APPROVAL:
            return _wr_failed(entry, cell, DC.SNAPSHOT_SUPERSEDED_BY_NEWER_APPROVAL,
                              "PUBLISH_DENIED")
        if entry is M13OperationKind.EDIT_SYNTHESIS_TEXT:
            return _wr_failed(entry, cell, DC.VERSION_CONFLICT, "VERSION_CONFLICT")
        return _wr_failed(entry, cell, DC.VERSION_CONFLICT)
    if r_check == "RC2":
        return _wr_failed(entry, cell, DC.M13_WR_SAVE_FAILED)
    return WrSaveOutcome(cell, SaveStatus.SAVED, "SAVED",
                         idempotent_reused=k_ver == "KV2")


# ---------------------------------------------------------------------------
# 附表 A.3a 批准 54 格 / A.3b 发布 84 格
# ---------------------------------------------------------------------------

S_STALE_STATES = ("SS1", "SS2", "SS3")


def stale_axis(status: StaleStatus) -> str:
    if not isinstance(status, StaleStatus):
        raise ValueError(f"S_stale={status!r} 不在封闭轴")
    return {StaleStatus.FRESH: "SS1", StaleStatus.STALE_UPSTREAM_SUPERSEDED: "SS2",
            StaleStatus.STALE_CHECK_UNKNOWN: "SS3"}[status]


def classify_approval(d_elig: str, h_appr: str, s_stale: str, req_appr: str, *,
                      internal_preview: bool = False) -> CellResult:
    _check_axis(d_elig, ("DE1", "DE2", "DE3"), "D_elig")
    _check_axis(h_appr, ("HA1", "HA2", "HA3"), "H_appr")
    _check_axis(s_stale, S_STALE_STATES, "S_stale")
    _check_axis(req_appr, ("AA1", "AA2"), "Req_appr")
    O = ApprovalActionOutcome
    if d_elig == "DE3":
        return CellResult("AP1", O.APPROVAL_DENIED, DC.GATE_BLOCKED_OR_FAILED)
    if d_elig == "DE2":
        return CellResult("AP2", O.APPROVAL_DENIED,
                          DC.APPROVAL_DENIED_INTERNAL_PREVIEW if internal_preview
                          else DC.INVALID_BINDING)
    if req_appr == "AA2":
        return CellResult("AP3", O.PERMISSION_DENIED, DC.PERMISSION_DENIED)
    if h_appr == "HA2":
        return CellResult("AP4a", O.APPROVED_SNAPSHOT_IDEMPOTENT_REUSED)
    if h_appr == "HA3":
        return CellResult("AP4b", O.APPROVAL_CONFLICT_ALREADY_APPROVED,
                          DC.APPROVAL_CONFLICT_ALREADY_APPROVED)
    if s_stale == "SS2":
        return CellResult("AP5", O.APPROVAL_BLOCKED_STALE, DC.APPROVAL_BLOCKED_STALE)
    if s_stale == "SS3":
        return CellResult("AP6", O.APPROVAL_BLOCKED_STALE_UNKNOWN,
                          DC.APPROVAL_BLOCKED_STALE_UNKNOWN)
    return CellResult("AP7", O.APPROVED_SNAPSHOT_CREATED)


def classify_publish(s_snap: str, h_pub: str, req_pub: str, s_stale: str, *,
                     sn2_code: DC = DC.SNAPSHOT_BINDING_MISMATCH,
                     superseded: bool = True) -> CellResult:
    """84 格；(HP1, RP2) 语义矛盾组合物理剔除（ValueError）。superseded
    区分 SN1b 已取代 True / 序不可核验 False 的原因码。"""
    _check_axis(s_snap, ("SN1a", "SN1b", "SN2", "SN3"), "S_snap")
    _check_axis(h_pub, ("HP1", "HP2"), "H_pub")
    _check_axis(req_pub, ("RP0", "RP1", "RP2", "RP3"), "Req_pub")
    _check_axis(s_stale, S_STALE_STATES, "S_stale")
    if h_pub == "HP1" and req_pub == "RP2":
        raise ValueError("(HP1, RP2) 不在 HR_pub 合法联合轴")
    O = PublishActionOutcome
    if s_snap == "SN3":
        return (CellResult("PB1a", O.BLOCKED_OR_FAILED_DIAGNOSTIC_ONLY,
                           DC.GATE_BLOCKED_OR_FAILED) if req_pub == "RP0"
                else CellResult("PB1b", O.PUBLISH_DENIED, DC.GATE_BLOCKED_OR_FAILED))
    if s_snap == "SN2":
        return (CellResult("PB2a", O.NOT_PUBLISHABLE_VIEW, sn2_code) if req_pub == "RP0"
                else CellResult("PB2b", O.PUBLISH_DENIED, sn2_code))
    if s_snap == "SN1b" and h_pub == "HP1":
        if req_pub == "RP0":
            return CellResult("PB2c", O.NOT_PUBLISHABLE_VIEW,
                              DC.SUPERSEDED_BY_NEWER_SNAPSHOT if superseded
                              else DC.SUPERSEDE_ORDER_UNVERIFIABLE)
        return CellResult("PB2d", O.PUBLISH_DENIED,
                          DC.SNAPSHOT_SUPERSEDED_BY_NEWER_APPROVAL if superseded
                          else DC.SNAPSHOT_SUPERSEDE_ORDER_UNVERIFIABLE)
    if h_pub == "HP2":
        if req_pub == "RP0":
            cell, outcome = {"SS1": ("PB3", O.PUBLISHED),
                             "SS2": ("PB4", O.PUBLISHED_STALE),
                             "SS3": ("PB5", O.PUBLISHED_STALE_UNKNOWN)}[s_stale]
            code = None if s_snap == "SN1a" else (
                DC.SUPERSEDED_BY_NEWER_SNAPSHOT if superseded
                else DC.SUPERSEDE_ORDER_UNVERIFIABLE)
            return CellResult(cell, outcome, code)
        if req_pub == "RP3":
            return CellResult("PB6", O.PERMISSION_DENIED, DC.PERMISSION_DENIED)
        if req_pub == "RP2":
            return CellResult("PB7a", O.PUBLISH_IDEMPOTENT_REUSED)
        return (CellResult("PB7b", O.PUBLISH_CONFLICT_ALREADY_PUBLISHED,
                           DC.PUBLISH_CONFLICT_ALREADY_PUBLISHED) if s_snap == "SN1a"
                else CellResult("PB7c", O.PUBLISH_DENIED,
                                DC.ALREADY_PUBLISHED_AND_SUPERSEDED))
    if req_pub == "RP0":
        cell, outcome = {"SS1": ("PB8", O.APPROVED_NOT_PUBLISHED),
                         "SS2": ("PB9", O.APPROVED_NOT_PUBLISHED_STALE),
                         "SS3": ("PB10", O.APPROVED_NOT_PUBLISHED_STALE_UNKNOWN)}[s_stale]
        return CellResult(cell, outcome)
    if req_pub == "RP3":
        return CellResult("PB11", O.PERMISSION_DENIED, DC.PERMISSION_DENIED)
    if s_stale == "SS2":
        return CellResult("PB12", O.PUBLISH_BLOCKED_STALE, DC.PUBLISH_BLOCKED_STALE)
    if s_stale == "SS3":
        return CellResult("PB13", O.PUBLISH_BLOCKED_STALE_UNKNOWN,
                          DC.PUBLISH_BLOCKED_STALE_UNKNOWN)
    return CellResult("PB14", O.PUBLISHED)


# ---------------------------------------------------------------------------
# 附表 A.4 披露三桶 × 受众 6 格；A.5 辅助门控（首命中短路，None=放行续行）
# ---------------------------------------------------------------------------

def classify_disclosure(tier: DisclosureTier, audience: AudienceView) -> str:
    if not isinstance(tier, DisclosureTier) or not isinstance(audience, AudienceView):
        raise ValueError(f"A.4 轴外输入 tier={tier!r} audience={audience!r}")
    if tier is DisclosureTier.T1_BODY_CRITICAL:
        return "BODY_REQUIRED"
    if tier is DisclosureTier.T2_APPENDIX_GENERAL:
        return "APPENDIX_REQUIRED"
    return ("STRIP_AND_ZERO_LEAK_ASSERT" if audience is AudienceView.CLIENT_FACING
            else "INTERNAL_AUDIT_ONLY")


def classify_read_gate(*, context_ok: bool, permission_ok: bool,
                       technical_failed: bool, target_ok: bool) -> CellResult | None:
    if not context_ok:
        return CellResult("A5-READ-1", ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                          DC.M13_INVALID_REQUEST_OR_CONTEXT)
    if not permission_ok:
        return CellResult("A5-READ-2", ReadViewOutcome.PERMISSION_DENIED, DC.PERMISSION_DENIED)
    if technical_failed:
        return CellResult("A5-READ-3", ReadViewOutcome.REPORT_FAILED,
                          DC.M13_M12_READ_TECHNICAL_FAILED)
    if not target_ok:
        return CellResult("A5-READ-3", ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                          DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
    return None


def classify_stale_gate(*, context_ok: bool, permission_ok: bool,
                        technical_failed: bool, target_ok: bool) -> CellResult | None:
    r = classify_read_gate(context_ok=context_ok, permission_ok=permission_ok,
                           technical_failed=technical_failed, target_ok=target_ok)
    if r is None:
        return None
    return CellResult(r.cell.replace("READ", "STALE"),
                      StaleCheckActionOutcome(r.outcome.value), r.code)


def classify_referral_gate(*, context_ok: bool, permission_ok: bool,
                           technical_failed: bool, target_ok: bool,
                           anchored: bool, producer_ok: bool) -> CellResult | None:
    r = classify_read_gate(context_ok=context_ok, permission_ok=permission_ok,
                           technical_failed=technical_failed, target_ok=target_ok)
    if r is not None:
        return CellResult(r.cell.replace("READ", "REFERRAL"),
                          ReferralActionOutcome(r.outcome.value), r.code)
    if not anchored:
        return CellResult("A5-REFERRAL-3", ReferralActionOutcome.BLOCKED_OR_INCOMPLETE,
                          DC.M13_REFERRAL_UPSTREAM_REF_NOT_ANCHORED)
    if not producer_ok:
        return CellResult("A5-REFERRAL-3", ReferralActionOutcome.BLOCKED_OR_INCOMPLETE,
                          DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
    return None


def classify_edit_gate(*, context_ok: bool, permission_ok: bool, technical_failed: bool,
                       target_ok: bool, version_reused: bool, anchor_ok: bool,
                       facts_untouched: bool, probe_technical_failed: bool,
                       probe_source_ok: bool, d_rend: str) -> CellResult | None:
    O = EditActionOutcome
    if not context_ok:
        return CellResult("A5-EDIT-1", O.BLOCKED_OR_INCOMPLETE, DC.M13_INVALID_REQUEST_OR_CONTEXT)
    if not permission_ok:
        return CellResult("A5-EDIT-2", O.PERMISSION_DENIED, DC.PERMISSION_DENIED)
    if technical_failed:
        return CellResult("A5-EDIT-3", O.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
    if not target_ok:
        return CellResult("A5-EDIT-3", O.BLOCKED_OR_INCOMPLETE,
                          DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
    if version_reused:
        return CellResult("A5-EDIT-3", O.VERSION_CONFLICT, DC.VERSION_CONFLICT)
    if not anchor_ok:
        return CellResult("A5-EDIT-4", O.BLOCKED_OR_INCOMPLETE,
                          DC.EDIT_PERSISTENCE_ANCHOR_MISSING_OR_MISMATCH)
    if not facts_untouched:
        return CellResult("A5-EDIT-5", O.IMMUTABLE_DOMAIN_FACT_EDIT_DENIED,
                          DC.IMMUTABLE_DOMAIN_FACT_EDIT_DENIED)
    if probe_technical_failed:
        return CellResult("A5-EDIT-6", O.REPORT_FAILED, DC.REDACTION_PROBE_REBUILD_FAILED)
    if not probe_source_ok:
        return CellResult("A5-EDIT-6", O.BLOCKED_OR_INCOMPLETE,
                          DC.REDACTION_PROBE_SOURCE_UNAVAILABLE)
    _check_axis(d_rend, D_REND_STATES, "D_rend")
    if d_rend == "D3":
        return CellResult("A5-EDIT-7", O.REPORT_FAILED,
                          DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE)
    if d_rend == "D2":
        return CellResult("A5-EDIT-7", O.BLOCKED_OR_INCOMPLETE, DC.REQUIRED_DISCLOSURE_OMITTED)
    return None


# ---------------------------------------------------------------------------
# §4.6 M13-DIGEST-v1 / HTML-BYTE-SHA256-v1（金向量 GV-01..03 可重算）
# ---------------------------------------------------------------------------

class M13DigestError(ValueError):
    """规范序列化/模型硬校验失败（归 D3 或 WA1，零 str() 兜底）。"""


def _utc(v: datetime) -> str:
    if not is_aware(v):
        raise M13DigestError("naive datetime")
    return v.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _decimal_str(v: Decimal) -> str:
    if v.is_nan() or v.is_infinite():
        raise M13DigestError("Decimal NaN/Inf")
    sign, digits, exp = v.as_tuple()
    if abs(exp) > 1000 or len(digits) > 1000:
        raise M13DigestError("Decimal 越界")
    if not any(digits):
        return "0"
    d = "".join(map(str, digits)).lstrip("0")
    if exp >= 0:
        out = d + "0" * exp
    elif len(d) > -exp:
        whole, frac = d[:exp], d[exp:].rstrip("0")
        out = whole + ("." + frac if frac else "")
    else:
        frac = ("0" * (-exp - len(d)) + d).rstrip("0")
        out = "0." + frac
    return ("-" if sign == 1 else "") + out


def normalize_payload(v: Any, _seen: frozenset[int] = frozenset()) -> Any:
    """structured_payload 递归规范化（§4.6.3，独立于 decimal context）。"""
    if v is None or type(v) is bool or type(v) is int or isinstance(v, str):
        return v
    if isinstance(v, Enum):
        return normalize_payload(v.value, _seen)
    if isinstance(v, datetime):
        return _utc(v)
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return _decimal_str(v)
    if isinstance(v, float):
        if not math.isfinite(v):
            raise M13DigestError("float NaN/Inf")
        return 0.0 if v == 0 else v
    if isinstance(v, (Mapping, list, tuple, set, frozenset)):
        if id(v) in _seen:
            raise M13DigestError("循环引用")
        seen = _seen | {id(v)}
        if isinstance(v, Mapping):
            if any(type(k) is not str for k in v):
                raise M13DigestError("映射键非 str")
            return {k: normalize_payload(x, seen) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [normalize_payload(x, seen) for x in v]
        items = {json.dumps(normalize_payload(x, seen), sort_keys=True,
                            separators=(",", ":"), ensure_ascii=False, allow_nan=False)
                 for x in v}
        return [json.loads(s) for s in sorted(items)]
    raise M13DigestError(f"不可规范化类型 {type(v).__name__}")


def canonical_json(preimage: Any) -> bytes:
    return json.dumps(preimage, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest_of(preimage: Any) -> str:
    return hashlib.sha256(canonical_json(preimage)).hexdigest()


def html_integrity_hash(html_bytes: bytes) -> str:
    if not isinstance(html_bytes, (bytes, bytearray)):
        raise M13DigestError("html_bytes 非 bytes")
    return hashlib.sha256(bytes(html_bytes)).hexdigest()


def _validate_block(b: ReportSectionBlock, audience: AudienceView) -> None:
    if not isinstance(b.section_domain, SectionDomain) or is_blank(b.slot_id):
        raise M13DigestError("section_domain 越界或 slot_id 空")
    if (not b.source_pinned_refs
            or any(is_implicit_ref(r) for r in b.source_pinned_refs)):
        raise M13DigestError("无源陈述或隐式引用")
    if b.evidence_block_anchor is not None and is_blank(b.evidence_block_anchor):
        raise M13DigestError("evidence_block_anchor 空白")
    if not isinstance(b.structured_payload, Mapping):
        raise M13DigestError("structured_payload 非 Mapping")
    if (b.epistemic_layer is EpistemicLayer.EVIDENCE_LAYER
            and b.evidence_block_anchor is not None):
        symbols = b.structured_payload.get("symbols")
        if (not isinstance(symbols, (list, tuple))
                or any(is_blank(s) for s in symbols)):
            raise M13DigestError("证据锚区块 symbols 缺键/非法")
    if b.statement_category is StatementCategory.REPORT_SYNTHESIS_TEXT:
        if is_blank(b.structured_payload.get("text")):
            raise M13DigestError("归纳区块 text 缺键/非法")


def _block_json(b: ReportSectionBlock) -> dict[str, Any]:
    return {"disclosure_tier": b.disclosure_tier.value,
            "epistemic_layer": b.epistemic_layer.value,
            "evidence_block_anchor": b.evidence_block_anchor,
            "section_domain": b.section_domain.value, "slot_id": b.slot_id,
            "source_pinned_refs": sorted(set(b.source_pinned_refs)),
            "statement_category": b.statement_category.value,
            "structured_payload": normalize_payload(dict(b.structured_payload))}


def _blocks_json(blocks: tuple[ReportSectionBlock, ...],
                 audience: AudienceView) -> list[dict[str, Any]]:
    keys = [(b.section_domain.value, b.slot_id) for b in blocks]
    if len(set(keys)) != len(keys):
        raise M13DigestError("(section_domain, slot_id) 重复")
    for b in blocks:
        _validate_block(b, audience)
    return [_block_json(b) for b in sorted(blocks, key=lambda b: (b.section_domain.value,
                                                                   b.slot_id))]


def _manifest_json(entries: tuple[T3SuppressionEntry, ...]) -> list[dict[str, Any]]:
    for e in entries:
        if is_blank(e.t3_category) or is_blank(e.source_slot) \
                or type(e.suppressed_count) is not int or e.suppressed_count < 0:
            raise M13DigestError("t3_suppression_manifest 非法")
    return [{"source_slot": e.source_slot, "suppressed_count": e.suppressed_count,
             "t3_category": e.t3_category}
            for e in sorted(entries, key=lambda e: (e.source_slot, e.t3_category))]


def _model_conditional(model: ReportDocumentModel, preimage: dict[str, Any]) -> dict:
    if model.generation_mode is GenerationMode.CONTROLLED_LLM_SYNTHESIS:
        if is_blank(model.generator_model_id) or is_blank(model.prompt_version):
            raise M13DigestError("LLM 模式缺 generator_model_id/prompt_version")
        preimage["generator_model_id"] = model.generator_model_id
        preimage["prompt_version"] = model.prompt_version
    elif model.generator_model_id is not None or model.prompt_version is not None:
        raise M13DigestError("模板模式严禁 LLM 条件键")
    if model.audience_view is AudienceView.INTERNAL_PREVIEW:
        preimage["internal_only_audit_sections"] = _blocks_json(
            model.internal_only_audit_sections, model.audience_view)
    elif model.internal_only_audit_sections:
        raise M13DigestError("CLIENT_FACING 含内部审计区")
    return preimage


def _validate_model(model: ReportDocumentModel) -> None:
    if (model.report_type is not ReportType.POST_MARKET_REVIEW
            or model.read_semantics != READ_SEMANTICS_PHASE1A or not is_aware(model.cutoff_at)):
        raise M13DigestError("模型类型/口径/cutoff 非法")
    if model.audience_view is AudienceView.CLIENT_FACING and (
            any(b.disclosure_tier is DisclosureTier.T3_INTERNAL_ONLY for b in model.sections)
            or any(d.tier is DisclosureTier.T3_INTERNAL_ONLY
                   for d in model.deferred_and_open_disclosures)):
        raise M13DigestError("CLIENT_FACING 模型含 T3")


def projected_model_preimage(model: ReportDocumentModel) -> dict[str, Any]:
    """PM 基础 11 键 + 条件键（11/13/12/14）。"""
    _validate_model(model)
    _blocks_json(model.sections, model.audience_view)  # 全量硬校验
    evidence = [b for b in model.sections
                if b.epistemic_layer is EpistemicLayer.EVIDENCE_LAYER
                and b.evidence_block_anchor is not None]
    synthesis = [b for b in model.sections
                 if b.statement_category is StatementCategory.REPORT_SYNTHESIS_TEXT]
    if len({b.slot_id for b in synthesis}) != len(synthesis):
        raise M13DigestError("synthesis slot_id 重复")
    codes = lambda tier: sorted({d.disclosure_code
                                 for d in model.deferred_and_open_disclosures
                                 if d.tier is tier})
    return _model_conditional(model, {
        "audience_view": model.audience_view.value, "cutoff_at": _utc(model.cutoff_at),
        "evidence_layer_block": [
            {"anchor_id": b.evidence_block_anchor, "slot_id": b.slot_id,
             "symbols": sorted(set(b.structured_payload["symbols"]))}
            for b in sorted(evidence, key=lambda b: (b.slot_id, b.evidence_block_anchor))],
        "generation_mode": model.generation_mode.value,
        "read_semantics": model.read_semantics, "report_type": model.report_type.value,
        "synthesis_text_slots": {b.slot_id: b.structured_payload["text"] for b in synthesis},
        "t1_disclosures": codes(DisclosureTier.T1_BODY_CRITICAL),
        "t2_disclosures": codes(DisclosureTier.T2_APPENDIX_GENERAL),
        "t3_suppression_manifest": _manifest_json(model.t3_suppression_manifest),
        "trade_date": model.trade_date.isoformat()})


def full_model_preimage(model: ReportDocumentModel) -> dict[str, Any]:
    """FM 基础 9 键 + 同构条件键（9/11/10/12）。"""
    _validate_model(model)
    disclosures = model.deferred_and_open_disclosures
    keys = [(d.tier.value, d.disclosure_code, d.source_slot_id, d.location_label)
            for d in disclosures]
    if len(set(keys)) != len(keys) or any(
            is_blank(d.disclosure_code) or is_blank(d.source_slot_id)
            or is_blank(d.location_label) or is_blank(d.reason_text) for d in disclosures):
        raise M13DigestError("披露四元组重复或字段空")
    return _model_conditional(model, {
        "audience_view": model.audience_view.value, "cutoff_at": _utc(model.cutoff_at),
        "deferred_and_open_disclosures": [
            {"disclosure_code": d.disclosure_code, "location_label": d.location_label,
             "reason_text": d.reason_text,
             "source_pinned_refs": sorted(set(d.source_pinned_refs)),
             "source_slot_id": d.source_slot_id, "tier": d.tier.value}
            for d in sorted(disclosures, key=lambda d: (d.tier.value, d.disclosure_code,
                                                        d.source_slot_id, d.location_label))],
        "generation_mode": model.generation_mode.value,
        "read_semantics": model.read_semantics, "report_type": model.report_type.value,
        "sections": _blocks_json(model.sections, model.audience_view),
        "t3_suppression_manifest": _manifest_json(model.t3_suppression_manifest),
        "trade_date": model.trade_date.isoformat()})


def compute_pm_digest(model: ReportDocumentModel) -> str:
    return digest_of(projected_model_preimage(model))


def compute_full_model_digest(model: ReportDocumentModel) -> str:
    return digest_of(full_model_preimage(model))


def _charts_json(charts: tuple[EmbeddedChartEntry, ...]) -> list[dict[str, Any]]:
    if len({c.chart_id for c in charts}) != len(charts) or any(
            is_blank(c.chart_id) or is_blank(c.inline_format)
            or not is_sha256(c.content_sha256) for c in charts):
        raise M13DigestError("embedded_chart_manifest 非法")
    return [{"chart_id": c.chart_id, "content_sha256": c.content_sha256,
             "inline_format": c.inline_format}
            for c in sorted(charts, key=lambda c: c.chart_id)]


def draft_preimage(p: ReportDraftSavePayload) -> dict[str, Any]:
    """REPORT_DRAFT 24 必填键 + LLM 2 条件键（不含自身摘要/审计 at）。"""
    preimage: dict[str, Any] = {
        "all_visible_content_inline_verified": p.all_visible_content_inline_verified,
        "ap_r26_execution_ref": p.ap_r26_execution_ref,
        "asset_delivery_mode": p.asset_delivery_mode.value,
        "audience_view": p.audience_view.value, "cutoff_at": _utc(p.cutoff_at),
        "digest_schema_version": DIGEST_SCHEMA_VERSION_M13,
        "disclosure_decisions": {
            "t1_body_critical_codes": sorted(set(p.t1_disclosure_codes)),
            "t2_appendix_general_codes": sorted(set(p.t2_disclosure_codes)),
            "t3_suppression_manifest": _manifest_json(p.t3_suppression_manifest)},
        "embedded_chart_manifest": _charts_json(p.embedded_chart_manifest),
        "full_document_model_digest": p.full_document_model_digest,
        "generation_mode": p.generation_mode.value,
        "html_integrity_hash": p.html_integrity_hash,
        "parent_report_version_ref": p.parent_report_version_ref,
        "projected_document_model_digest": p.projected_document_model_digest,
        "read_semantics": p.read_semantics,
        "referenced_pinned_version_digests": [
            {"content_digest": a.content_digest, "pinned_version_ref": a.pinned_version_ref,
             "slot_id": a.slot_id, "target_scope_key": a.target_scope_key}
            for a in sorted(p.referenced_pinned_version_digests,
                            key=lambda a: (a.slot_id, a.target_scope_key,
                                           a.pinned_version_ref))],
        "referenced_pinned_versions": sorted(set(p.referenced_pinned_versions)),
        "report_gate_status": p.report_gate_status.value,
        "report_type": p.report_type.value, "report_version": p.report_version,
        "schema_version": p.schema_version, "template_id": p.template_id,
        "template_version": p.template_version, "trade_date": p.trade_date.isoformat(),
        "wr_record_namespace": p.wr_record_namespace.value}
    if p.generation_mode is GenerationMode.CONTROLLED_LLM_SYNTHESIS:
        if is_blank(p.generator_model_id) or is_blank(p.prompt_version):
            raise M13DigestError("LLM 模式缺条件键")
        preimage["generator_model_id"] = p.generator_model_id
        preimage["prompt_version"] = p.prompt_version
    return preimage


def approval_preimage(p: ApprovedSnapshotSavePayload) -> dict[str, Any]:
    return {
        "all_visible_content_inline_verified": p.all_visible_content_inline_verified,
        "approval_state": p.approval_state.value, "approved_by": p.approved_by,
        "approved_snapshot_version": p.approved_snapshot_version,
        "asset_delivery_mode": p.asset_delivery_mode.value,
        "audience_view": p.audience_view.value,
        "digest_schema_version": DIGEST_SCHEMA_VERSION_M13,
        "embedded_chart_manifest": _charts_json(p.embedded_chart_manifest),
        "html_integrity_hash": p.html_integrity_hash,
        "referenced_pinned_versions": sorted(set(p.referenced_pinned_versions)),
        "report_gate_status": p.report_gate_status.value,
        "report_type": p.report_type.value,
        "reviewed_rendered_html_confirmed": p.reviewed_rendered_html_confirmed,
        "schema_version": p.schema_version,
        "source_draft_pinned_ref": p.source_draft_pinned_ref,
        "stale_status_at_approval": p.stale_status_at_approval.value,
        "template_id": p.template_id, "template_version": p.template_version,
        "trade_date": p.trade_date.isoformat(),
        "wr_record_namespace": p.wr_record_namespace.value}


def publish_preimage(p: PublishAuthorizationSavePayload) -> dict[str, Any]:
    return {
        "all_visible_content_inline_verified": p.all_visible_content_inline_verified,
        "approved_snapshot_pinned_ref": p.approved_snapshot_pinned_ref,
        "asset_delivery_mode": p.asset_delivery_mode.value,
        "audience_view": p.audience_view.value,
        "digest_schema_version": DIGEST_SCHEMA_VERSION_M13,
        "html_integrity_hash": p.html_integrity_hash,
        "publish_state": p.publish_state.value, "publish_version": p.publish_version,
        "published_by": p.published_by, "report_type": p.report_type.value,
        "stale_status_at_publish": p.stale_status_at_publish.value,
        "trade_date": p.trade_date.isoformat(),
        "wr_record_namespace": p.wr_record_namespace.value}


def compute_content_digest(payload: Any) -> str:
    """三命名空间统一入口（M12 核验器注册后亦用此函数）。"""
    if isinstance(payload, ReportDraftSavePayload):
        return digest_of(draft_preimage(payload))
    if isinstance(payload, ApprovedSnapshotSavePayload):
        return digest_of(approval_preimage(payload))
    if isinstance(payload, PublishAuthorizationSavePayload):
        return digest_of(publish_preimage(payload))
    raise M13DigestError(f"非 M13 待存载荷 {type(payload).__name__}")


# ---------------------------------------------------------------------------
# C4 投影白名单 / C5 全内嵌渲染 + 第二道脱敏 / §4.5 过时与固化序核验
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class T3LeakProbes:
    """仅内存态全量探针（绝不落盘/入模/入摘要）。

    B3：两项均无默认空——调用方必须显式声明，显式空元组才算
    已声明全量为空；缺失/未声明绝不冒充空探针。"""
    symbol_probes: tuple[str, ...]
    marker_probes: tuple[str, ...]


T3_PROBE_KEYS = ("raw_t3_symbol_probes", "raw_t3_marker_probes")


def declared_t3_probes(payload: Any) -> T3LeakProbes | None:
    """B3 纯校验：载荷须为 Mapping 且两探针键齐全声明。

    每键须为 list/tuple 且元素全为非空字符串；显式空元组/空列表
    算已声明全量为空。键缺失、None、字符串或形状非法一律回 None
    （调用方 fail-closed），绝不默认空。"""
    if not isinstance(payload, Mapping) or any(k not in payload for k in T3_PROBE_KEYS):
        return None
    values = []
    for key in T3_PROBE_KEYS:
        v = payload[key]
        if not isinstance(v, (list, tuple)) or any(is_blank(x) for x in v):
            return None
        values.append(tuple(v))
    return T3LeakProbes(values[0], values[1])


@dataclass(frozen=True)
class RenderResult:
    d_rend: str
    code: DC | None
    artifact: RenderedReportArtifact | None
    message: str = ""


def evidence_allowlist(model: ReportDocumentModel) -> dict[tuple[str, str], frozenset[str]]:
    """C4 唯一导出：{(slot_id, anchor): symbols}，排除自由文字区。"""
    return {(b.slot_id, b.evidence_block_anchor):
            frozenset(b.structured_payload["symbols"])
            for b in model.sections
            if b.epistemic_layer is EpistemicLayer.EVIDENCE_LAYER
            and b.evidence_block_anchor is not None
            and b.statement_category is not StatementCategory.REPORT_SYNTHESIS_TEXT}


def project_audience(model: ReportDocumentModel) -> ReportDocumentModel:
    """C4 步骤 0：客户视图物理剥离 T3 区块/披露（抑制清单须已由 C3 给出，
    本函数只按实际剥离区块补计数条目，不带个体载荷）。"""
    if model.audience_view is AudienceView.INTERNAL_PREVIEW:
        return model
    kept = tuple(b for b in model.sections
                 if b.disclosure_tier is not DisclosureTier.T3_INTERNAL_ONLY)
    stripped = [b for b in model.sections
                if b.disclosure_tier is DisclosureTier.T3_INTERNAL_ONLY]
    manifest = list(model.t3_suppression_manifest)
    known = {(e.source_slot, e.t3_category) for e in manifest}
    for b in stripped:
        if (b.slot_id, "T3_SECTION") not in known:
            manifest.append(T3SuppressionEntry("T3_SECTION", b.slot_id, 1))
    return replace(model, sections=kept, internal_only_audit_sections=(),
                   t3_suppression_manifest=tuple(manifest),
                   deferred_and_open_disclosures=tuple(
                       d for d in model.deferred_and_open_disclosures
                       if d.tier is not DisclosureTier.T3_INTERNAL_ONLY))


_BELIEF_NUMERIC_TOKENS = ("belief", "confidence", "conviction", "信念", "置信")


def _belief_score_key(v: Any) -> bool:
    """H3：精确键集保留（不论值）；另递归查键名归一化（小写、去非
    字母数字）含 belief/confidence/conviction/信念/置信 且值为数值
    （int/float/Decimal，非 bool）——如 belief_confidence_percent=88。"""
    if isinstance(v, Mapping):
        for k, x in v.items():
            if k in FORBIDDEN_BELIEF_SCORE_KEYS:
                return True
            if isinstance(k, str) and isinstance(x, (int, float, Decimal)) \
                    and not isinstance(x, bool):
                normalized = "".join(c for c in k.lower() if c.isalnum())
                if any(t in normalized for t in _BELIEF_NUMERIC_TOKENS):
                    return True
            if _belief_score_key(x):
                return True
        return False
    if isinstance(v, (list, tuple)):
        return any(_belief_score_key(x) for x in v)
    return False


def _render_segments(model: ReportDocumentModel):
    """回 (分段清单[(证据键|None, html)], 图表清单)；图表非法抛 DigestError。"""
    esc = lambda s: _html.escape(str(s), quote=True)
    segments: list[tuple[tuple[str, str] | None, str]] = [
        (None, '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
               f"<title>盘后复盘报告 {model.trade_date.isoformat()}</title></head><body>")]
    charts: list[EmbeddedChartEntry] = []
    blocks = list(model.sections) + list(model.internal_only_audit_sections)
    for b in sorted(blocks, key=lambda b: (b.section_domain.value, b.slot_id)):
        payload = dict(b.structured_payload)
        inline = payload.pop("inline_charts", ())
        parts = [f'<section data-domain="{b.section_domain.value}" data-slot="{esc(b.slot_id)}"'
                 f' data-layer="{b.epistemic_layer.value}"'
                 f' data-category="{b.statement_category.value}"'
                 + (f' data-anchor="{esc(b.evidence_block_anchor)}"'
                    if b.evidence_block_anchor else "") + ">"]
        if b.statement_category is StatementCategory.REPORT_SYNTHESIS_TEXT:
            parts.append(f"<p>{esc(payload.pop('text'))}</p>")
        if payload:
            parts.append("<pre>" + esc(json.dumps(
                normalize_payload(payload), sort_keys=True, ensure_ascii=False,
                allow_nan=False)) + "</pre>")
        for chart in inline or ():
            if not isinstance(chart, Mapping) or is_blank(chart.get("chart_id")) \
                    or is_blank(chart.get("svg")):
                raise M13DigestError("inline_charts 形状非法")
            svg = chart["svg"]
            if _has_external_ref(svg) or "<svg" not in svg.lower():
                raise M13DigestError("图表非内嵌 SVG 或含外部引用")
            charts.append(EmbeddedChartEntry(
                chart["chart_id"], chart.get("inline_format") or "INLINE_SVG",
                hashlib.sha256(svg.encode("utf-8")).hexdigest()))
            parts.append(svg)
        parts.append("</section>")
        key = ((b.slot_id, b.evidence_block_anchor)
               if b.epistemic_layer is EpistemicLayer.EVIDENCE_LAYER
               and b.evidence_block_anchor is not None
               and b.statement_category is not StatementCategory.REPORT_SYNTHESIS_TEXT
               else None)
        segments.append((key, "".join(parts)))
    for tier, tag in ((DisclosureTier.T1_BODY_CRITICAL, "disclosures-t1"),
                      (DisclosureTier.T2_APPENDIX_GENERAL, "disclosures-t2")):
        items = [d for d in model.deferred_and_open_disclosures if d.tier is tier]
        segments.append((None, f'<section data-{tag}="1">' + "".join(
            f'<p data-disclosure-code="{esc(d.disclosure_code)}">'
            f"{esc(d.location_label)}：{esc(d.reason_text)}</p>"
            for d in sorted(items, key=lambda d: d.disclosure_code)) + "</section>"))
    segments.append((None, "</body></html>"))
    return segments, tuple(charts)


def render_report(model: ReportDocumentModel, template: ApprovedTemplateDescriptor,
                  probes: T3LeakProbes) -> RenderResult:
    """C5：D3（异常/非内嵌/泄露）> D2（披露遗漏/信念数值）> D1。"""
    try:
        _validate_model(model)
        _blocks_json(model.sections, model.audience_view)
        if model.internal_only_audit_sections:
            _blocks_json(model.internal_only_audit_sections, model.audience_view)
        segments, charts = _render_segments(model)
        _charts_json(charts)
    except (M13DigestError, TypeError, ValueError, KeyError) as exc:
        return RenderResult("D3", DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE, None, str(exc))
    body = "".join(s for _, s in segments)
    if _has_external_ref(body):
        return RenderResult("D3", DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE, None,
                            "非内嵌外部引用")
    if model.audience_view is AudienceView.CLIENT_FACING:
        allow = evidence_allowlist(model)
        markers = STRUCTURAL_T3_MARKERS + tuple(probes.marker_probes)
        for key, segment in segments:
            if any(m and m in segment for m in markers):
                return RenderResult("D3", DC.CLIENT_REDACTION_LEAK_DETECTED, None, "T3 标记")
            allowed = allow.get(key, frozenset()) if key else frozenset()
            if any(s and s in segment and s not in allowed for s in probes.symbol_probes):
                return RenderResult("D3", DC.CLIENT_REDACTION_LEAK_DETECTED, None,
                                    "探针代码越出证据槽位")
    codes = {d.disclosure_code for d in model.deferred_and_open_disclosures}
    if (not set(template.required_disclosure_anchors) <= codes
            or any(_belief_score_key(dict(b.structured_payload))
                   for b in model.sections + model.internal_only_audit_sections)):
        return RenderResult("D2", DC.REQUIRED_DISCLOSURE_OMITTED, None,
                            "必披露遗漏或信念数值违约")
    data = body.encode("utf-8")
    return RenderResult("D1", None, RenderedReportArtifact(
        RenderedFormat.VISUAL_HTML, AssetDeliveryMode.INLINE_ONLY, data, charts, True,
        html_integrity_hash(data), True, True, True,
        (f"redaction_policy={template.client_redaction_policy_version}",)))


def inline_html_ok(data: Any, expected_hash: str) -> bool:
    return (isinstance(data, (bytes, bytearray)) and bool(data)
            and html_integrity_hash(bytes(data)) == expected_hash
            and not _has_external_ref(bytes(data).decode("utf-8", "replace")))


SLOT_SCOPE_FIELDS = ("subject_ref", "target_scope_key", "scope_version")


def declared_slot_scope(entry: Any) -> tuple[str, str, str] | None:
    """B2 纯校验：已钉死子槽位 subject_ref/target_scope_key/
    scope_version 三项必填非空，缺一回 None（调用方归 R3）。"""
    if not isinstance(entry, Mapping) or any(is_blank(entry.get(k))
                                              for k in SLOT_SCOPE_FIELDS):
        return None
    return tuple(entry[k] for k in SLOT_SCOPE_FIELDS)  # type: ignore[return-value]


def slot_scope_binding_ok(declared: tuple[str, str, str] | None,
                          descriptor_scope: tuple[Any, Any, Any]) -> bool:
    """B2 纯校验：声明三项与 descriptor 三项精确全等才放行。

    descriptor 缺字段（如冻结 M12 无 target_scope_key，调用方传
    None）或任一错配恒 False（调用方归 R4）。"""
    return declared is not None and tuple(descriptor_scope) == declared


def target_digest_ok(descriptor_digest: Any, payload: Any) -> bool:
    """H2 纯校验：descriptor.content_digest 须等于载荷现场重算
    compute_content_digest（M13-DIGEST-v1 三命名空间统一）；失配或
    摘要异常恒 False（调用方归 R4）。"""
    try:
        return isinstance(descriptor_digest, str) \
            and descriptor_digest == compute_content_digest(payload)
    except (M13DigestError, TypeError, ValueError, AttributeError):
        return False


def publish_history_state(history: Any, target_ref: str) -> str | None:
    """H1 纯校验：发布历史投影 -> HP1/HP2/None（None=不可采信）。

    HP1 仅 COMPLETE+完整性+合法空证明三齐；HP2 仅 records 逐项
    均为 PublishAuthorizationRecord 且 approved_snapshot_pinned_ref
    与目标精确一致。目标/命名空间错配、证明不自洽、混入异型或
    异目标记录一律 None。"""
    if not isinstance(history, ObjectHistoryQueryProjection) \
            or history.read_status is not ArtifactStatus.COMPLETE \
            or history.queried_target_ref != target_ref \
            or history.queried_namespace is not WrRecordNamespace.PUBLISH_AUTHORIZATION \
            or history.complete_history_verified is not True \
            or type(history.is_verified_empty_history) is not bool \
            or history.is_verified_empty_history != (len(history.records) == 0):
        return None
    if any(not isinstance(r, PublishAuthorizationRecord)
           or r.approved_snapshot_pinned_ref != target_ref for r in history.records):
        return None
    return "HP1" if history.is_verified_empty_history else "HP2"


def publish_snapshot_binding_ok(publish: Any, snapshot: Any) -> bool:
    """H4 纯校验：发布载荷与读回批准快照的哈希/内嵌/受众/日期绑定。"""
    return (isinstance(publish, PublishAuthorizationSavePayload)
            and isinstance(snapshot, ApprovedSnapshotSavePayload)
            and snapshot.html_integrity_hash == publish.html_integrity_hash
            and inline_html_ok(snapshot.approved_html_bytes,
                               snapshot.html_integrity_hash)
            and snapshot.all_visible_content_inline_verified is True
            and publish.all_visible_content_inline_verified is True
            and snapshot.asset_delivery_mode is AssetDeliveryMode.INLINE_ONLY
            and publish.asset_delivery_mode is AssetDeliveryMode.INLINE_ONLY
            and (snapshot.report_type, snapshot.audience_view, snapshot.trade_date)
            == (publish.report_type, publish.audience_view, publish.trade_date))


def root_handover_outcome(verdict: DependencyHandoverVerdict):
    """M1 纯分流：回 (ReportGateStatus, DC) 或 None（放行）。

    HANDOVER_PROPAGATE_FAILED -> REPORT_FAILED/
    M13_CORE_SLOT_UPSTREAM_FAILED；HANDOVER_REJECT_BLOCKED 及余
    非放行裁定 -> R4 阻断。"""
    if verdict is DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED:
        return ReportGateStatus.REPORT_FAILED, DC.M13_CORE_SLOT_UPSTREAM_FAILED
    if verdict in (DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE,
                   DependencyHandoverVerdict.HANDOVER_ALLOW_OBSERVE_UNKNOWN,
                   DependencyHandoverVerdict.HANDOVER_PASS_NOT_EVALUABLE):
        return None
    return (ReportGateStatus.BLOCKED_OR_INCOMPLETE,
            DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)


def unknown_stale(target_ref: str, refs: tuple[str, ...], message: str) -> StaleCheckProjection:
    return StaleCheckProjection(
        target_ref, STALE_PROJECTION_PROVIDER_M12, datetime.now(timezone.utc),
        StaleStatus.STALE_CHECK_UNKNOWN, tuple(sorted(set(refs))), False, (),
        "OPEN_M12_06_UNFROZEN", None,
        (Diagnostic(code="STALE_CHECK_UNKNOWN", message=message),))


def verify_stale_projection(p: Any, target_ref: str,
                            refs: tuple[str, ...]) -> StaleCheckProjection:
    """§4.5 七项绑定核验；任一违背折算 UNKNOWN，绝不采信 FRESH。"""
    bad = lambda m: unknown_stale(target_ref, refs, m)
    if not isinstance(p, StaleCheckProjection):
        return bad("投影缺失/损坏")
    if (p.source_projection_provider != STALE_PROJECTION_PROVIDER_M12
            or p.binding_verified_by_m12 is not True
            or p.target_report_or_snapshot_ref != target_ref
            or sorted(set(p.checked_referenced_pinned_versions)) != sorted(set(refs))
            or any(is_implicit_ref(r) for r in p.checked_referenced_pinned_versions)
            or not is_aware(p.checked_at) or not isinstance(p.stale_status, StaleStatus)):
        return bad("目标/引用集合/形状绑定错配")
    if p.stale_status is StaleStatus.STALE_CHECK_UNKNOWN:
        return p
    if p.stale_rule_status != "FROZEN" or is_blank(p.stale_rule_version):
        return bad("OPEN-M12-06 未冻结")
    if p.stale_status is StaleStatus.FRESH and p.superseded_upstream_refs:
        return bad("FRESH 与取代列表矛盾")
    if p.stale_status is StaleStatus.STALE_UPSTREAM_SUPERSEDED and (
            not p.superseded_upstream_refs
            or not set(p.superseded_upstream_refs) <= set(refs)):
        return bad("STALE 与取代列表矛盾")
    return p


def verify_snapshot_order(p: Any, *, report_type: ReportType, audience: AudienceView,
                          trade_date: date, target_ref: str) -> str:
    """§4.5 六项核验；回 SN1a / SN1b_SUPERSEDED / SN1b_UNVERIFIABLE。"""
    unverifiable = "SN1b_UNVERIFIABLE"
    if not isinstance(p, DimensionSnapshotOrderProjection):
        return unverifiable
    if (p.source_projection_provider != SNAPSHOT_ORDER_PROJECTION_PROVIDER_M12
            or p.order_verifiable is not True
            or p.complete_dimension_set_verified is not True
            or (p.report_type, p.audience_view, p.trade_date)
            != (report_type, audience, trade_date) or not p.entries
            or target_ref not in {e.approved_snapshot_pinned_ref for e in p.entries}
            or len({e.approved_snapshot_pinned_ref for e in p.entries}) != len(p.entries)):
        return unverifiable
    keys = []
    for e in p.entries:
        if not is_aware(e.wr_persisted_at) or type(e.wr_commit_seq) is not int \
                or e.wr_commit_seq < 0:
            return unverifiable
        keys.append((e.wr_persisted_at.astimezone(timezone.utc), e.wr_commit_seq))
    if len(set(keys)) != len(keys):
        return unverifiable
    winner = p.entries[keys.index(max(keys))].approved_snapshot_pinned_ref
    if p.latest_snapshot_pinned_ref != winner:
        return unverifiable
    return "SN1a" if winner == target_ref else "SN1b_SUPERSEDED"


def gate_decision(status: ReportGateStatus, codes: tuple[DC, ...],
                  disclosures: tuple[DisclosureItem, ...],
                  manifest: tuple[T3SuppressionEntry, ...]) -> ReportGateAndDisclosureDecision:
    return ReportGateAndDisclosureDecision(
        status, codes,
        tuple(d for d in disclosures if d.tier is DisclosureTier.T1_BODY_CRITICAL),
        tuple(d for d in disclosures if d.tier is DisclosureTier.T2_APPENDIX_GENERAL),
        manifest, ("AUDIENCE_PROJECTION", "SLOT_SCOPED_ZERO_LEAK"))



# ---------------------------------------------------------------------------
# 阶段4 dataclass 对齐纯层（包 D）：登记表为唯一字面真源，M14 dataclass
# 为唯一载荷真源。Mira 预审后硬门已翻开；正式 C2-C6 只经服务入口，
# 不直调私有冒充入口；WR 唯一草稿路由已按登记表硬限注册。
# conflict 唯一认包 C 的 M12 authoritative_internal_scope_conflict，
# M12 交接边与本层受限谓词共用同一函数对象，不维护第二份类型表。
# ---------------------------------------------------------------------------

STATE_EDGE_REASON_CODES = frozenset({
    "M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",
    "M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP",
})
_CORE_TYPES = {
    "M02_MARKET_ENVIRONMENT": MarketEnvironmentComposite,
    "M05_FIXED_CANDIDATES": FixedCandidateSet,
    "M06_INDUSTRY_LOGIC": IndustryLogicEvaluationResult,
    "M07_MARKET_RECOGNITION": MarketRecognitionResult,
    "M08_MAINLINE_ADJUDICATION": MainlineAdjudicationBatchResult,
}
_NODE = {n.node_id: n for n in registry.CORE_NODES}


def _edge_source_rejected(edge: Any) -> bool:
    return (type(edge) is not HandoverEdgeRecord
            or bool(set(edge.reason_codes) - STATE_EDGE_REASON_CODES))


@dataclass(frozen=True)
class _RestrictedAdmission:
    admitted: bool
    pa_class: str | None
    reason_codes: tuple[str, ...]


def _admission_base(audience_view, read_result, edge, expected_type,
                    binding_verified):
    """回 (problems, descriptor, payload, pa)；PA 独立 classify_pa。"""
    problems: list[str] = []
    if audience_view is not AudienceView.INTERNAL_PREVIEW:
        problems.append("AUDIENCE_NOT_INTERNAL_PREVIEW")
    if binding_verified is not True:
        problems.append("BINDING_NOT_VERIFIED")
    if type(read_result) is not PinnedAssetReadResult:
        return problems + ["READ_RESULT_SHAPE"], None, None, None
    d, payload = read_result.descriptor, read_result.payload_view
    if read_result.read_status is not ArtifactStatus.COMPLETE:
        problems.append("READ_NOT_COMPLETE")
    if read_result.save_status is not SaveStatus.SAVED:
        problems.append("NOT_SAVED")
    if type(payload) is not expected_type or d is None:
        return problems + ["PAYLOAD_OR_DESCRIPTOR_SHAPE"], d, payload, None
    if (read_result.pinned_version_ref != d.pinned_version_ref
            or read_result.artifact_status is not d.artifact_status
            or read_result.publish_eligibility
            is not d.digest_publish_eligibility):
        problems.append("READ_ECHO_MISMATCH")
    if _edge_source_rejected(edge):
        problems.append("EDGE_BINDING_OR_SOURCE_REJECTED")
    elif (edge.requested_ref != d.pinned_version_ref
          or edge.echoed_ref != d.pinned_version_ref
          or edge.upstream_content_digest != d.content_digest
          or edge.edge_kind is not HandoverEdgeKind.REQUIRED
          or edge.upstream_artifact_status is not d.artifact_status
          or edge.upstream_publish_eligibility
          is not d.digest_publish_eligibility):
        problems.append("EDGE_ECHO_MISMATCH")
    conflict = authoritative_internal_scope_conflict(
        payload, producer_module=d.producer_module)
    if conflict is not False:
        problems.append("INTERNAL_SCOPE_CONFLICT_NOT_EXACT_FALSE")
    pa = classify_pa(
        d.artifact_status, d.digest_publish_eligibility,
        has_internal_scope_conflict=conflict,
        upstream_has_coexisting_not_evaluable=(
            payload.has_coexisting_not_evaluable
            if type(payload) is PostMarketReviewResultSet
            else edge.upstream_has_coexisting_not_evaluable
            if type(edge) is HandoverEdgeRecord else None))
    return problems, d, payload, pa


def restricted_internal_admission(
    *, audience_view: AudienceView, read_result: PinnedAssetReadResult,
    edge: HandoverEdgeRecord, expected_type: type,
    binding_verified: bool,
) -> _RestrictedAdmission:
    """裁定 A 单一封闭谓词（根与核心槽共用；无开关/凭证/自报）。

    PA7：登记 M13 主体 coexisting 旗恒 False、阶段4交接绑定
    consumer_allows 恒 False（见 _verify_edge），故三条件不能齐备，
    边必须保持状态性拒；不为放行边置旗。非法唯一认独立 PA4。
    """
    problems, d, _payload, pa = _admission_base(
        audience_view, read_result, edge, expected_type, binding_verified)
    if d is None or pa is None:
        return _RestrictedAdmission(False, pa, tuple(problems))
    if d.artifact_status not in (ArtifactStatus.BLOCKED,
                                 ArtifactStatus.NOT_EVALUABLE,
                                 ArtifactStatus.UNKNOWN):
        problems.append("STATUS_OUTSIDE_RESTRICTED_SET")
    if d.digest_publish_eligibility is not PublishEligibility.WITHHELD:
        problems.append("ELIGIBILITY_NOT_WITHHELD")
    if pa not in ("PA2", "PA5", "PA7"):
        problems.append(f"PA_NOT_RESTRICTED:{pa}")
    expected = {
        "PA2": (DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
                ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",)),
        "PA5": (DependencyHandoverVerdict.HANDOVER_PASS_NOT_EVALUABLE,
                ("M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP",)),
        "PA7": (DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
                ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",)),
    }.get(pa)
    if expected and type(edge) is HandoverEdgeRecord and (
            edge.verdict is not expected[0]
            or tuple(edge.reason_codes) != expected[1]):
        problems.append("EDGE_STATE_VERDICT_MISMATCH")
    if pa == "PA5" and type(edge) is HandoverEdgeRecord \
            and edge.coexisting_ne_present is not True:
        problems.append("PA5_COEXISTING_NE_MISSING")
    if pa == "PA7" and (
            registry.M13_M12_PRINCIPAL.allowed_coexisting_ne_withheld_observe
            is not False):
        problems.append("PA7_PRINCIPAL_FLAG_UNEXPECTEDLY_SET")
    return _RestrictedAdmission(not problems, pa, tuple(problems))


def restricted_hard_anchor_admission(
    *, audience_view: AudienceView, read_result: PinnedAssetReadResult,
    edge: HandoverEdgeRecord, audit_entry: AuditOnlyPinnedRefEntry,
    binding_verified: bool,
) -> _RestrictedAdmission:
    """B4-05 窄谓词：仅登记硬锚一格 PA4 受限披露，不放宽通用谓词。"""
    problems, d, payload, pa = _admission_base(
        audience_view, read_result, edge, EquityDailyAnchorSnapshot,
        binding_verified)
    e = registry.HARD_ANCHOR_EXPECTATIONS
    if d is None or pa is None or type(payload) is not EquityDailyAnchorSnapshot:
        return _RestrictedAdmission(False, pa, tuple(problems))
    checks = (
        (type(audit_entry) is AuditOnlyPinnedRefEntry
         and audit_entry.node_id == e["node_id"]
         and audit_entry.slot_id == e["slot_id"]
         and audit_entry.target_scope_key == e["target_scope_key"]
         and audit_entry.producer_module == e["producer_module"]
         and audit_entry.artifact_kind == e["artifact_kind"]
         and audit_entry.declared_role
         is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY
         and audit_entry.node_assembly_disposition
         is NodeAssemblyDisposition.RESTRICTED_PINNED_DISCLOSURE_AUDIT
         and audit_entry.pinned_version_ref == d.pinned_version_ref
         and audit_entry.content_digest == d.content_digest,
         "AUDIT_ENTRY_MISMATCH"),
        (d.producer_module == e["producer_module"]
         and d.artifact_kind == e["artifact_kind"]
         and d.subject_ref == e["subject_ref"]
         and d.target_scope_key == e["target_scope_key"]
         and d.scope_version is None
         and d.contract_version == e["contract_version"]
         and d.rule_version == e["rule_version"]
         and d.digest_schema_version == e["digest_schema_version"]
         and d.asset_category is e["asset_category"]
         and d.artifact_status is e["artifact_status"]
         and d.digest_publish_eligibility is e["publish_eligibility"],
         "HARD_ANCHOR_DESCRIPTOR_MISMATCH"),
        (payload.stock_id == e["stock_id"]
         and payload.artifact_kind == e["artifact_kind"]
         and payload.contract_version == e["contract_version"]
         and payload.rule_version == e["rule_version"]
         and payload.digest_schema_version == e["digest_schema_version"]
         and payload.content_digest == d.content_digest,
         "HARD_ANCHOR_PAYLOAD_MISMATCH"),
        (pa == "PA4", f"PA_NOT_HARD_ANCHOR_PA4:{pa}"),
        (type(edge) is HandoverEdgeRecord
         and edge.verdict is DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED
         and tuple(edge.reason_codes)
         == ("M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY",),
         "EDGE_STATE_VERDICT_MISMATCH"),
    )
    problems += [code for ok, code in checks if not ok]
    return _RestrictedAdmission(not problems, pa, tuple(problems))


def _check(problems: list[str], ok: Any, code: str) -> None:
    if ok is not True:
        problems.append(code)


def _read_face_problems(result, requested_ref):
    if type(result) is not PinnedAssetReadResult or result.descriptor is None:
        return ["READ_SHAPE"], None
    d, problems = result.descriptor, []
    _check(problems, result.read_status is ArtifactStatus.COMPLETE,
           "READ_NOT_COMPLETE")
    _check(problems, result.save_status is SaveStatus.SAVED, "NOT_SAVED")
    _check(problems, result.pinned_version_ref == requested_ref
           and d.pinned_version_ref == requested_ref, "REF_ECHO")
    _check(problems, result.artifact_status is d.artifact_status
           and result.publish_eligibility is d.digest_publish_eligibility,
           "STATUS_ECHO")
    _check(problems, is_sha256(d.content_digest), "DIGEST_SHAPE")
    _check(problems, d.read_semantics == registry.READ_SEMANTICS,
           "READ_SEMANTICS")
    _check(problems, not is_blank(d.subject_ref), "SUBJECT_BLANK")
    return problems, d


def _result_set_closure_problems(rs: PostMarketReviewResultSet) -> list[str]:
    p: list[str] = []
    records = rs.result_set_manifest
    _check(p, type(records) is tuple and all(
        type(r) is AssemblyNodeExecutionRecord for r in records), "MANIFEST_SHAPE")
    if p:
        return p
    keys = [(r.node_id, r.target_scope_key) for r in records]
    _check(p, len(set(keys)) == len(keys)
           and len({(r.slot_id, r.target_scope_key) for r in records})
           == len(records), "MANIFEST_UNIQUENESS")
    _check(p, {r.node_id for r in records} == set(registry.CORE_NODE_IDS),
           "MANIFEST_NODES")
    skipped_targets: dict[str, set[str]] = {}
    for r in records:
        node = _NODE.get(r.node_id)
        if node is None:
            continue
        cap = registry.CAPABILITY_VERSION_BY_MODULE[node.producer_module]
        _check(p, (r.slot_id, r.track_id, r.producer_module, r.entry_kind)
               == (node.slot_id, node.track_id, node.producer_module,
                   node.entry_kind)
               and r.declared_role is DeclaredNodeRole.REQUIRED_IN_RECIPE
               and (r.capability_contract_version, r.capability_rule_version)
               == (cap.contract_version, cap.rule_version),
               f"RECORD_REGISTRY:{r.node_id}")
        if r.node_assembly_disposition is \
                NodeAssemblyDisposition.SKIPPED_LIVE_EXISTING_AUTHORITATIVE:
            skipped_targets.setdefault(r.node_id, set()).add(r.target_scope_key)
            _check(p, r.node_id in ("M06_INDUSTRY_LOGIC",
                                    "M07_MARKET_RECOGNITION")
                   and r.node_status is ArtifactStatus.NOT_EVALUABLE
                   and r.forward_consumable is False
                   and r.rw_save_status is SaveStatus.NOT_ATTEMPTED
                   and r.pinned_version_ref is None
                   and r.upstream_artifact_status is None
                   and r.upstream_publish_eligibility is None
                   and r.upstream_has_coexisting_not_evaluable is None
                   and r.upstream_content_digest is None
                   and r.semantic_handover_edge_refs == ()
                   and r.diagnostic_codes == (
                       M14DiagnosticCode
                       .M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,),
                   f"SKIPPED_SHAPE:{r.node_id}")
        else:
            disp = {
                NodeAssemblyDisposition.NODE_REUSED_PINNED_FAILED_AUDIT: (
                    (ArtifactStatus.FAILED,), False,
                    M14DiagnosticCode.M14_UPSTREAM_DEPENDENCY_FAILED),
                NodeAssemblyDisposition.NODE_REUSED_PINNED_BLOCKED_AUDIT: (
                    (ArtifactStatus.BLOCKED,), False,
                    M14DiagnosticCode.M14_REUSED_PINNED_BLOCKED_AUDIT),
                NodeAssemblyDisposition.NODE_REUSED_PINNED_UNKNOWN_OR_NE: (
                    (ArtifactStatus.UNKNOWN,
                     ArtifactStatus.NOT_EVALUABLE), True,
                    M14DiagnosticCode.M14_REUSED_PINNED_UNKNOWN_OR_NE),
                NodeAssemblyDisposition.NODE_REUSED_PINNED_VALID: (
                    (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL), True,
                    M14DiagnosticCode.M14_REUSED_PINNED_VALID),
            }
            shape = disp.get(r.node_assembly_disposition)
            _check(p, shape is not None
                   and r.upstream_artifact_status in shape[0]
                   and r.forward_consumable is shape[1]
                   and r.diagnostic_codes == (shape[2],)
                   and r.rw_save_status is SaveStatus.SAVED
                   and not is_implicit_ref(r.pinned_version_ref)
                   and is_sha256(r.upstream_content_digest)
                   and r.upstream_publish_eligibility not in (
                       None, PublishEligibility.NOT_PUBLISHED)
                   and (r.upstream_has_coexisting_not_evaluable is None
                        or type(r.upstream_has_coexisting_not_evaluable)
                        is bool)
                   and r.semantic_handover_edge_refs == (
                       f"{r.node_id}:"
                       f"{AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE.value}:"
                       f"{r.pinned_version_ref}",)
                   and r.node_status is r.upstream_artifact_status,
                   f"SAVED_RECORD_SHAPE:{r.node_id}")
    for node in registry.CORE_NODES:
        mine = [r for r in records if r.node_id == node.node_id]
        if node.scope_cardinality.value == "MARKET_WIDE":
            _check(p, [r.target_scope_key for r in mine] == ["MARKET_WIDE"],
                   f"MARKET_WIDE_CARDINALITY:{node.node_id}")
        else:
            _check(p, bool(mine), f"PER_SUBJECT_EMPTY:{node.node_id}")
    targets = {n: {r.target_scope_key for r in records if r.node_id == n}
               for n in ("M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION")}
    _check(p, targets["M06_INDUSTRY_LOGIC"] == targets["M07_MARKET_RECOGNITION"],
           "M06_M07_UNIVERSE_MISMATCH")
    _check(p, skipped_targets.get("M06_INDUSTRY_LOGIC", set())
           == skipped_targets.get("M07_MARKET_RECOGNITION", set()),
           "SKIPPED_PARTITION_MISMATCH")
    by_key = {(r.node_id, r.target_scope_key): r for r in records}
    pinned = rs.pinned_module_refs
    _check(p, all(type(e) is PinnedModuleRefEntry for e in pinned)
           and {(e.node_id, e.target_scope_key) for e in pinned}
           == {k for k, r in by_key.items() if r.forward_consumable}
           and len(pinned) == len({(e.node_id, e.target_scope_key)
                                   for e in pinned}), "PINNED_CLOSURE")
    for e in pinned:
        r, node = by_key.get((e.node_id, e.target_scope_key)), _NODE.get(e.node_id)
        _check(p, r is not None and node is not None
               and (e.slot_id, e.producer_module, e.artifact_kind)
               == (node.slot_id, node.producer_module, node.artifact_kind)
               and e.pinned_version_ref == r.pinned_version_ref
               and e.content_digest == r.upstream_content_digest
               and e.capability_contract_version == r.capability_contract_version
               and e.capability_rule_version == r.capability_rule_version
               and e.upstream_artifact_status is r.upstream_artifact_status
               and e.upstream_publish_eligibility
               is r.upstream_publish_eligibility
               and e.upstream_has_coexisting_not_evaluable
               is r.upstream_has_coexisting_not_evaluable,
               f"PINNED_ENTRY:{e.node_id}")
    audit = rs.audit_only_pinned_refs
    hard = [e for e in audit if type(e) is AuditOnlyPinnedRefEntry
            and e.declared_role is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY]
    core_audit = [e for e in audit if e not in hard]
    _check(p, len(hard) == 1
           and hard[0].node_id == registry.HARD_ANCHOR_NODE_ID
           and hard[0].slot_id == registry.HARD_ANCHOR_SLOT_ID
           and hard[0].target_scope_key == registry.HARD_ANCHOR_STOCK_ID
           and hard[0].producer_module == "M02"
           and hard[0].artifact_kind == "EQUITY_DAILY_ANCHOR_SNAPSHOT"
           and hard[0].node_assembly_disposition
           is NodeAssemblyDisposition.RESTRICTED_PINNED_DISCLOSURE_AUDIT
           and not is_implicit_ref(hard[0].pinned_version_ref)
           and is_sha256(hard[0].content_digest), "HARD_ANCHOR_AUDIT")
    _check(p, {(e.node_id, e.target_scope_key) for e in core_audit}
           == {k for k, r in by_key.items()
               if not r.forward_consumable and r.pinned_version_ref}
           and len(audit) == len({(e.node_id, e.target_scope_key)
                                  for e in audit}), "AUDIT_CLOSURE")
    for e in core_audit:
        r, node = by_key.get((e.node_id, e.target_scope_key)), _NODE.get(e.node_id)
        _check(p, r is not None and node is not None
               and (e.slot_id, e.producer_module, e.artifact_kind)
               == (node.slot_id, node.producer_module, node.artifact_kind)
               and e.declared_role is r.declared_role
               and e.node_assembly_disposition is r.node_assembly_disposition
               and e.pinned_version_ref == r.pinned_version_ref
               and e.content_digest == r.upstream_content_digest,
               f"AUDIT_ENTRY:{e.node_id}")
    gaps = rs.explicit_gaps_and_disclosures
    gap_keys = {(g.gap_code, g.node_id, g.target_scope_key) for g in gaps}
    required = {(M14DiagnosticCode.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,
                 r.node_id, r.target_scope_key) for r in records
                if r.node_assembly_disposition is
                NodeAssemblyDisposition.SKIPPED_LIVE_EXISTING_AUTHORITATIVE}
    _gap_code = {
        NodeAssemblyDisposition.NODE_REUSED_PINNED_FAILED_AUDIT:
            M14DiagnosticCode.M14_UPSTREAM_DEPENDENCY_FAILED,
        NodeAssemblyDisposition.NODE_REUSED_PINNED_BLOCKED_AUDIT:
            M14DiagnosticCode.M14_REUSED_PINNED_BLOCKED_AUDIT,
        NodeAssemblyDisposition.NODE_REUSED_PINNED_UNKNOWN_OR_NE:
            M14DiagnosticCode.M14_REUSED_PINNED_UNKNOWN_OR_NE,
    }
    required |= {(_gap_code[r.node_assembly_disposition], r.node_id,
                  r.target_scope_key) for r in records
                 if r.node_assembly_disposition in _gap_code}
    required.add((M14DiagnosticCode.M14_RESTRICTED_PINNED_DISCLOSURE,
                  registry.HARD_ANCHOR_NODE_ID, registry.HARD_ANCHOR_STOCK_ID))
    required |= {(M14DiagnosticCode.M14_OPTIONAL_MODULE_NOT_SUPPLIED, n, t)
                 for _m, n, t in registry.OPTIONAL_MODULE_DISCLOSURES}
    required.add((M14DiagnosticCode.M14_NO_SUPPLY_PORT_DISCLOSURE,
                  registry.DRAGON_TIGER_DISCLOSURE_NODE_ID,
                  registry.DRAGON_TIGER_DISCLOSURE_TARGET))
    _check(p, required == gap_keys and len(gaps) == len(gap_keys)
           and all(type(g) is ExplicitGapDisclosureEntry
                   and g.reason_text
                   == registry.DIAGNOSTIC_REASON_TEXT.get(g.gap_code)
                   and g.gap_code
                   is not M14DiagnosticCode.M14_REUSED_PINNED_VALID
                   and type(g.affected_downstream_nodes) is tuple
                   and all(type(x) is str
                           for x in g.affected_downstream_nodes)
                   and tuple(sorted(set(g.affected_downstream_nodes)))
                   == g.affected_downstream_nodes
                   for g in gaps), "GAPS_CLOSURE")
    edges = rs.handover_edges
    saved = [r for r in records if r.pinned_version_ref]
    proj = rs.formal_history_anchors.full_market_live_anchor
    rs05_key = f"rs05:{proj.snapshot_domain.value}:{proj.requested_snapshot_version}"
    expected_edges = {(r.node_id, r.pinned_version_ref) for r in saved}
    expected_edges.add((registry.RS05_CONSUMER_NODE_ID, rs05_key))
    if hard:
        expected_edges.add((registry.HARD_ANCHOR_NODE_ID,
                            hard[0].pinned_version_ref))
    _check(p, all(type(e) is SemanticHandoverEdgeProjection for e in edges)
           and {(e.consumer_node_id, e.upstream_ref_or_rs05_key)
                for e in edges} == expected_edges
           and len(edges) == len(expected_edges)
           and all(e.edge_class is not AssemblyEdgeClass.OPTIONAL
                   and type(e.coexisting_ne_present) is bool
                   and not set(e.semantic_reason_codes)
                   - STATE_EDGE_REASON_CODES for e in edges)
           and all(e.edge_class is AssemblyEdgeClass.DOMAIN_LOCAL
                   for e in edges
                   if e.consumer_node_id == registry.HARD_ANCHOR_NODE_ID)
           and all(e.edge_class is AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE
                   for e in edges if e.consumer_node_id in _NODE),
           "SEMANTIC_EDGE_CLOSURE")
    return p


def root_binding_problems(
    *, read_result: PinnedAssetReadResult, requested_ref: str,
    trade_date: date, cutoff_at: datetime, expected_plan_id: str,
    expected_plan_version: str, ap_r26_artifact_kind: str,
) -> tuple[str, ...]:
    """根 payload↔descriptor 全绑定 + manifest/pinned/audit/gaps/边闭合。"""
    problems, d = _read_face_problems(read_result, requested_ref)
    rs = read_result.payload_view if d is not None else None
    if d is None or type(rs) is not PostMarketReviewResultSet:
        return tuple(problems + ["ROOT_EXACT_DATACLASS"])
    proj = rs.formal_history_anchors.full_market_live_anchor
    g = rs.safety_guardrails
    checks = (
        ((expected_plan_id, expected_plan_version, ap_r26_artifact_kind)
         == (registry.PLAN_ID, registry.PLAN_VERSION,
             registry.CW_ARTIFACT_KIND), "REGISTRY_PLAN_OR_KIND"),
        (d.asset_category is AssetCategory.APPLICATION_WORKSHOP
         and d.authority_class is AuthorityClass.WORKSHOP_APPLICATION_STUDY
         and d.write_port is WritePortKind.CW and d.producer_module == "M14"
         and d.artifact_kind == registry.CW_ARTIFACT_KIND
         and d.subject_ref == registry.CW_SUBJECT_REF
         and d.target_scope_key == registry.CW_TARGET_SCOPE_KEY
         and d.scope_version is None and d.parent_version_ref is None
         and d.contract_version == registry.CW_CONTRACT_VERSION
         and d.rule_version == registry.CW_RULE_VERSION
         and d.digest_schema_version == registry.CW_DIGEST_SCHEMA_VERSION
         and (d.plan_id, d.plan_version) == (registry.PLAN_ID,
                                             registry.PLAN_VERSION)
         and d.scope_tag == registry.SCOPE_TAG.value, "ROOT_DESCRIPTOR"),
        (rs.asset_category is d.asset_category
         and rs.authority_class is d.authority_class
         and (rs.plan_id, rs.plan_version) == (d.plan_id, d.plan_version)
         and rs.recipe_kind is registry.RECIPE_KIND
         and rs.scope_tag is registry.SCOPE_TAG
         and rs.parent_result_set_version_ref is None
         and rs.capability_versions == registry.CAPABILITY_VERSIONS
         and rs.filter_rationale_refs == registry.FILTER_RATIONALE_REFS
         and rs.assembly_status is d.artifact_status
         and rs.digest_publish_eligibility is d.digest_publish_eligibility
         and rs.digest_schema_version == d.digest_schema_version
         and rs.content_digest == d.content_digest
         and rs.result_set_version == d.natural_version_key
         and type(rs.has_coexisting_not_evaluable) is bool
         and rs.a12_comparison_binding is None, "ROOT_PAYLOAD_BINDING"),
        (rs.trade_date == trade_date == d.trade_date
         and is_aware(rs.cutoff_at) and rs.cutoff_at == d.cutoff_at
         and rs.cutoff_at <= cutoff_at
         and rs.read_semantics == registry.READ_SEMANTICS, "ROOT_MOMENT"),
        (all(v is False for v in (
            g.formal_state_mutated, g.formal_cmd_triggered,
            g.rw_write_attempted, g.m13_auto_triggered,
            g.business_calculation_performed)), "GUARDRAILS"),
        (not validate_plain_any(rs.recipe_parameters,
                                field_name="recipe_parameters")
         and dict(rs.recipe_parameters)
         == {"recipe_digest": registry.RECIPE_DIGEST}, "RECIPE_DIGEST"),
        (proj.snapshot_domain is SnapshotDomain.REGISTRY_LIVE_IDENTITY
         and proj.filter_scope == FULL_MARKET_UNFILTERED_SCOPE
         and proj.requested_snapshot_version
         == rs05_snapshot_version_for_date(trade_date)
         and proj.echoed_snapshot_version == proj.requested_snapshot_version
         and proj.expected_trade_date == trade_date
         and proj.echoed_trade_date == trade_date
         and proj.read_semantics == registry.READ_SEMANTICS
         and proj.read_status is ArtifactStatus.COMPLETE
         and type(proj.is_verified_legal_empty) is bool
         and proj.version_and_date_binding_verified is True
         and proj.live_anchor_verdict in (LiveAnchorVerdict.VERIFIED_HAS_LIVE,
                                          LiveAnchorVerdict.VERIFIED_ZERO_LIVE)
         and bool(proj.verified_live_mainline_ids)
         == (proj.live_anchor_verdict is LiveAnchorVerdict.VERIFIED_HAS_LIVE)
         and tuple(sorted(set(proj.verified_live_mainline_ids)))
         == proj.verified_live_mainline_ids
         and is_aware(proj.cutoff_at) and proj.cutoff_at == rs.cutoff_at
         and rs.formal_history_anchors.implicated_rs05_anchors == (),
         "RS05_PROJECTION"),
    )
    problems += [code for ok, code in checks if ok is not True]
    problems += _result_set_closure_problems(rs)
    try:
        _guards = registry.RECIPE.slot_criticality_list_approved is True \
            and not any(
                n.declared_role
                is DeclaredNodeRole.CRITICALITY_UNDECIDED_OPEN
                for n in registry.RECIPE.declared_nodes)
        _cell = classify_assembly(
            anchor_axis(proj.live_anchor_verdict, ()),
            core_axis(rs.result_set_manifest, guards_ok=_guards),
            opt_axis(rs.result_set_manifest))
        _check(problems, (rs.assembly_status,
                          rs.has_coexisting_not_evaluable,
                          rs.digest_publish_eligibility)
               == (_cell.assembly_status,
                   _cell.has_coexisting_not_evaluable,
                   _cell.digest_publish_eligibility),
               "ASSEMBLY_CELL_RECOMPUTE")
    except (TypeError, ValueError, KeyError, AttributeError):
        problems.append("ASSEMBLY_CELL_UNCOMPUTABLE")
    try:
        _check(problems, compute_result_set_digest(rs) == rs.content_digest,
               "ROOT_DIGEST_RECOMPUTE")
        _check(problems, result_set_version_from_payload(rs)
               == rs.result_set_version, "ROOT_NATURAL_KEY_RECOMPUTE")
    except (TypeError, ValueError, KeyError, AttributeError):
        problems.append("ROOT_DIGEST_OR_NATURAL_KEY_UNCOMPUTABLE")
    upstream = {r.pinned_version_ref for r in rs.result_set_manifest
                if r.pinned_version_ref}
    upstream |= {e.pinned_version_ref for e in rs.audit_only_pinned_refs
                 if e.declared_role
                 is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY}
    upstream.add(f"rs05:{proj.snapshot_domain.value}:"
                 f"{proj.requested_snapshot_version}")
    _check(problems, set(d.upstream_pinned_refs) == upstream
           and len(d.upstream_pinned_refs) == len(upstream),
           "ROOT_UPSTREAM_CLOSURE")
    return tuple(dict.fromkeys(problems))


def core_slot_binding_problems(
    *, record: AssemblyNodeExecutionRecord,
    read_result: PinnedAssetReadResult, trade_date: date,
    cutoff_at: datetime, pinned_entry: PinnedModuleRefEntry | None = None,
    audit_entry: AuditOnlyPinnedRefEntry | None = None,
    expected_scope_version: str | None = None,
    scope_version_known: bool = False,
) -> tuple[str, ...]:
    """核心槽全绑定；subject 只核 descriptor 非空，不喂边冒充独立期望。"""
    node = _NODE.get(record.node_id)
    problems, d = _read_face_problems(read_result,
                                      record.pinned_version_ref or "")
    if node is None or d is None:
        return tuple(problems + ["CORE_NODE_OR_DESCRIPTOR"])
    payload, cap = read_result.payload_view, \
        registry.CAPABILITY_VERSION_BY_MODULE[node.producer_module]
    _check(problems, type(payload) is _CORE_TYPES[node.node_id],
           "CORE_EXACT_TYPE")
    _check(problems, d.asset_category is AssetCategory.CORE_AUTHORITATIVE
           and d.authority_class is AuthorityClass.CORE_AUTHORITATIVE_RESEARCH
           and d.write_port is WritePortKind.RW
           and d.producer_module == node.producer_module
           and d.artifact_kind == node.artifact_kind
           and d.target_scope_key == record.target_scope_key
           and d.trade_date == trade_date and is_aware(d.cutoff_at)
           and d.cutoff_at <= cutoff_at
           and (d.contract_version, d.rule_version)
           == (cap.contract_version, cap.rule_version)
           and d.content_digest == record.upstream_content_digest
           and d.artifact_status is record.upstream_artifact_status
           and d.digest_publish_eligibility
           is record.upstream_publish_eligibility
           and d.plan_id is None and d.plan_version is None
           and d.scope_tag is None, "CORE_DESCRIPTOR")
    if node.node_id in ("M02_MARKET_ENVIRONMENT", "M05_FIXED_CANDIDATES"):
        _check(problems, d.scope_version is None, "SCOPE_VERSION_NONE")
    else:
        _check(problems, not is_blank(d.scope_version), "SCOPE_VERSION")
    if scope_version_known:
        _check(problems, d.scope_version == expected_scope_version,
               "SCOPE_VERSION_EXACT")
    if pinned_entry is not None:
        _check(problems, pinned_entry.scope_version == d.scope_version
               and pinned_entry.pinned_version_ref == d.pinned_version_ref
               and pinned_entry.content_digest == d.content_digest,
               "PINNED_SCOPE_OR_DIGEST")
    if audit_entry is not None:
        _check(problems, audit_entry.pinned_version_ref == d.pinned_version_ref
               and audit_entry.content_digest == d.content_digest,
               "AUDIT_REF_OR_DIGEST")
    if type(payload) is _CORE_TYPES[node.node_id]:
        status = (payload.composite_status.value
                  if type(payload) is MarketEnvironmentComposite
                  else payload.artifact_status.value)
        _check(problems, payload.trade_date == trade_date
               and payload.cutoff_at == d.cutoff_at
               and payload.content_digest == d.content_digest
               and status == d.artifact_status.value
               and payload.digest_publish_eligibility.value
               == d.digest_publish_eligibility.value, "CORE_PAYLOAD")
        if type(payload) is not MarketEnvironmentComposite:
            _check(problems, payload.read_semantics
                   == registry.READ_SEMANTICS, "PAYLOAD_READ_SEMANTICS")
        if type(payload) is IndustryLogicEvaluationResult:
            _check(problems, payload.scope_ref.representative_root_id
                   == d.target_scope_key
                   and payload.scope_ref.scope_version == d.scope_version
                   and payload.artifact_kind == d.artifact_kind,
                   "M06_SCOPE")
        if type(payload) is MarketRecognitionResult:
            _check(problems, payload.representative_root_id
                   == d.target_scope_key
                   and payload.scope_version == d.scope_version
                   and payload.artifact_kind == d.artifact_kind, "M07_SCOPE")
    return tuple(dict.fromkeys(problems))


def hard_anchor_binding_problems(
    *, audit_entry: AuditOnlyPinnedRefEntry,
    read_result: PinnedAssetReadResult, trade_date: date,
    cutoff_at: datetime,
) -> tuple[str, ...]:
    problems, d = _read_face_problems(read_result,
                                      audit_entry.pinned_version_ref)
    payload = read_result.payload_view if d is not None else None
    if d is None or type(payload) is not EquityDailyAnchorSnapshot:
        return tuple(problems + ["HARD_ANCHOR_EXACT_TYPE"])
    _check(problems, d.authority_class
           is AuthorityClass.CORE_AUTHORITATIVE_RESEARCH
           and d.write_port is WritePortKind.RW
           and d.trade_date == trade_date and is_aware(d.cutoff_at)
           and d.cutoff_at <= cutoff_at and d.plan_id is None
           and d.plan_version is None and d.scope_tag is None
           and d.content_digest == audit_entry.content_digest
           and payload.trade_date == trade_date
           and payload.cutoff_at == d.cutoff_at
           and payload.read_semantics == registry.READ_SEMANTICS
           and payload.artifact_status is d.artifact_status
           and payload.digest_publish_eligibility.value
           == d.digest_publish_eligibility.value, "HARD_ANCHOR_BINDING")
    return tuple(dict.fromkeys(problems))


def semantic_edge_matches(projection: SemanticHandoverEdgeProjection,
                          edge: HandoverEdgeRecord, *,
                          upstream_ref: str) -> bool:
    """consumer 不要求全等（M14 node_id 对 M13）；余逐面全等。"""
    return (type(projection) is SemanticHandoverEdgeProjection
            and type(edge) is HandoverEdgeRecord
            and projection.upstream_ref_or_rs05_key == upstream_ref
            and projection.edge_class is not AssemblyEdgeClass.OPTIONAL
            and edge.edge_kind is HandoverEdgeKind.REQUIRED
            and projection.verdict == edge.verdict.value
            and projection.coexisting_ne_present is edge.coexisting_ne_present
            and tuple(sorted(projection.semantic_reason_codes))
            == tuple(sorted(edge.reason_codes))
            and not _edge_source_rejected(edge))


def verify_rs05_dual(
    *, envelope: FormalHistorySnapshotEnvelope,
    projection: FullMarketLiveAnchorProjection, edge: HandoverEdgeRecord,
    trade_date: date, cutoff_at: datetime,
) -> tuple[ZeroLiveSnapshotVerification, tuple[str, ...], tuple[str, ...]]:
    """RS-05 直读↔M14 投影双核；33 records 不冒充 Live。"""
    problems: list[str] = []
    records = envelope.records if type(envelope) is \
        FormalHistorySnapshotEnvelope else ()
    live_ids: tuple[str, ...] = ()
    shape = type(envelope) is FormalHistorySnapshotEnvelope and all(
        isinstance(r, Mapping) and type(r.get("is_live")) is bool
        and not is_blank(r.get("mainline_id")) for r in records)
    if shape:
        ids = [r["mainline_id"] for r in records]
        shape = len(set(ids)) == len(ids)
        live_ids = tuple(sorted(r["mainline_id"] for r in records
                                if r["is_live"] is True))
    binding = bool(
        shape and envelope.snapshot_domain is projection.snapshot_domain
        and envelope.echoed_snapshot_version
        == projection.requested_snapshot_version
        == projection.echoed_snapshot_version
        and envelope.trade_date == trade_date == projection.echoed_trade_date
        and envelope.read_semantics == registry.READ_SEMANTICS
        and envelope.snapshot_as_of_basis == projection.echoed_as_of_basis
        and is_aware(envelope.cutoff_at) and envelope.cutoff_at <= cutoff_at
        and envelope.is_verified_legal_empty
        is projection.is_verified_legal_empty
        and live_ids == projection.verified_live_mainline_ids
        and type(edge) is HandoverEdgeRecord
        and edge.verdict is DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE
        and not _edge_source_rejected(edge))
    if not shape:
        problems.append("RS05_RECORD_SHAPE")
    if not binding:
        problems.append("RS05_DUAL_BINDING")
    status = classify_zero_live(
        technical_failed=False, shape_ok=bool(shape), binding_ok=binding,
        read_status=envelope.read_status,
        is_verified_legal_empty=envelope.is_verified_legal_empty,
        record_count=len(records), live_count=len(live_ids))
    expected = (ZeroLiveVerificationStatus.VERIFIED_HAS_LIVE
                if projection.live_anchor_verdict
                is LiveAnchorVerdict.VERIFIED_HAS_LIVE
                else ZeroLiveVerificationStatus.VERIFIED_ZERO_LIVE)
    if status is not expected:
        problems.append("RS05_VERDICT_MISMATCH")
    return (ZeroLiveSnapshotVerification(
        status, projection.requested_snapshot_version,
        envelope.echoed_snapshot_version, envelope.snapshot_domain, binding,
        envelope.read_status, envelope.is_verified_legal_empty,
        ZeroLiveSourceKind.M12_RS05_LIVE_SNAPSHOT), live_ids,
        tuple(problems))


def skipped_verifications(
    *, result_set: PostMarketReviewResultSet, m05_payload: FixedCandidateSet,
    criticality: SlotCriticality,
) -> tuple[tuple[SlotVerificationRecord, ...], tuple[str, ...]]:
    """重读 M05 核 eligibility 分区，不只信 CW 文本。"""
    if type(m05_payload) is not FixedCandidateSet:
        return (), ("M05_EXACT_TYPE",)
    candidates = m05_payload.candidates
    universe = [c.representative_root_id for c in candidates]
    eligible = {c.representative_root_id for c in candidates
                if c.downstream_dispatch_eligibility
                is DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION}
    skipped = {c.representative_root_id for c in candidates
               if c.downstream_dispatch_eligibility
               is DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING}
    problems: list[str] = []
    _check(problems, len(set(universe)) == len(universe)
           and eligible | skipped == set(universe)
           and not eligible & skipped
           and all(c.identity_classification.value == "LIVE_EXISTING"
                   for c in candidates
                   if c.representative_root_id in skipped),
           "M05_PARTITION")
    records = []
    for node_id in ("M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION"):
        mine = [r for r in result_set.result_set_manifest
                if r.node_id == node_id]
        _check(problems, {r.target_scope_key for r in mine} == set(universe)
               and {r.target_scope_key for r in mine if r.pinned_version_ref}
               == eligible, f"M05_UNIVERSE_CLOSURE:{node_id}")
        for target in sorted(skipped):
            records.append(SlotVerificationRecord(
                node_id, target, criticality, None, None, None, None, None,
                _NODE[node_id].producer_module, _NODE[node_id].artifact_kind,
                None, None, None, None, None, None, False, False,
                SlotVerificationVerdict.AUTHORITATIVE_SKIPPED_LIVE_EXISTING,
                diagnostics=(Diagnostic(
                    code="AUTHORITATIVE_SKIPPED_LIVE_EXISTING",
                    message="M05 重读 eligibility 已核"),)))
    return tuple(records), tuple(problems)


def has_independent_content(
    assets: tuple[VerifiedSlotAsset, ...]) -> bool:
    """只认已核 SAVED 的 M02/M05 COMPLETE/PARTIAL；硬锚不冒充。"""
    return any(a.slot_id in ("M02_MARKET_ENVIRONMENT", "M05_FIXED_CANDIDATES")
               and a.verification.save_status is SaveStatus.SAVED
               and a.descriptor.artifact_status in (ArtifactStatus.COMPLETE,
                                                    ArtifactStatus.PARTIAL)
               and a.verification.verification_verdict
               is SlotVerificationVerdict.VERIFIED_OK for a in assets)


def cap_stage4_gate(gate: ReportGateStatus, *,
                    restricted_present: bool) -> ReportGateStatus:
    if restricted_present and gate is ReportGateStatus.GENERATED:
        return ReportGateStatus.PARTIAL_WITH_DISCLOSURE
    return gate


# ---------------------------------------------------------------------------
# 服务层：守卫与 M12 端口协作（五能力面 + 只读过时查询，绝不自动串联）
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class _Failure:
    code: DC
    message: str
    field: str | None = None


def _context_failure(ctx: M13RequestContext, kind: M13OperationKind,
                     actual: M13OperationKind) -> _Failure | None:
    if actual is not kind or is_blank(ctx.run_id) or is_blank(ctx.correlation_id) \
            or is_blank(ctx.declared_caller_id) or not is_aware(ctx.cutoff_at) \
            or not isinstance(ctx.trade_date, date):
        return _Failure(DC.M13_INVALID_REQUEST_OR_CONTEXT, "上下文/入口非法")
    if ctx.read_semantics != READ_SEMANTICS_PHASE1A:
        return _Failure(DC.M13_INVALID_READ_SEMANTICS, "唯一 CURRENT_READ", "read_semantics")
    return None


def _principal(ctx: M13RequestContext):
    p = ctx.verified_caller_principal
    return p if p is not None and not is_blank(p.principal_id) \
        and ctx.declared_caller_id == p.principal_id else None


def _read_permission(ctx: M13RequestContext, audience: AudienceView) -> bool:
    p = _principal(ctx)
    if p is None:
        return False
    if audience is AudienceView.INTERNAL_PREVIEW:
        return p.open_m13_04_policy_frozen is True and p.internal_preview_access_granted is True
    return p.can_read_client_facing is True


class M13ReportService:
    """M13ReportServicePort 实现；全部依赖构造注入，缺失 fail-closed。"""

    def __init__(self, *, pinned_read_port: M12PinnedAssetReadPort | None = None,
                 formal_history_port: M12FormalHistoryReadPort | None = None,
                 handover_port: M12HandoverCoordinatorPort | None = None,
                 write_port: M12AssetWritePort | None = None,
                 stale_port: M13M12StaleProjectionReadPort | None = None,
                 commit_guard_port: M13M12WrCommitGuardPort | None = None,
                 m12_principal: VerifiedCallerPrincipal | None = None,
                 approved_templates: tuple[ApprovedTemplateDescriptor, ...] = (),
                 slot_policy: ApprovedSlotCriticalityPolicy | None = None,
                 ap_r26_artifact_kind: str | None = None) -> None:
        ports = (pinned_read_port, formal_history_port, handover_port,
                 write_port, commit_guard_port)
        if any(port is not None for port in ports) and (
                any(port is None for port in ports)
                or any(port is not ports[0] for port in ports)
                or type(ports[0]) is not M12Service):
            raise ValueError(
                "阶段4五端口必须全非 None 且为同一 M12Service 实例（is）")
        if stale_port is not None:
            raise ValueError("阶段4 stale 端口必须为 None，恒 STALE_CHECK_UNKNOWN")
        self._read, self._history = pinned_read_port, formal_history_port
        self._handover, self._write = handover_port, write_port
        self._stale, self._guard = stale_port, commit_guard_port
        self._m12_principal = m12_principal
        self._templates = tuple(approved_templates)
        self._policy = slot_policy or ApprovedSlotCriticalityPolicy(None, False, ())
        self._ap_r26_kind = ap_r26_artifact_kind

    # -- M12 上下文与可信读 ------------------------------------------------
    def _m12_context(self, ctx: M13RequestContext, purpose: str,
                     plan: tuple[str, str] | None = None) -> ExecutionContext | None:
        p = self._m12_principal
        if (p is None or p.caller_kind is not CallerKind.REPORT_GENERATOR
                or p.execution_mode_bound is not ctx.execution_mode
                or not frozenset(p.allowed_write_ports) <= frozenset({WritePortKind.WR})
                or frozenset(p.allowed_producer_modules) != frozenset({"M13"})
                or not frozenset(p.allowed_artifact_kinds_by_module.get(
                    "M13", ())) <= frozenset(NAMESPACE_KIND.values())
                or frozenset(p.allowed_artifact_kinds_by_module.get("M13", ()))
                != frozenset({M13_WR_ARTIFACT_KIND_DRAFT})
                or not {AssetCategory.CORE_AUTHORITATIVE, AssetCategory.APPLICATION_WORKSHOP,
                        AssetCategory.REPORT} <= frozenset(p.allowed_read_asset_categories)
                or SnapshotDomain.REGISTRY_LIVE_IDENTITY
                not in p.allowed_formal_history_domains):
            return None
        return ExecutionContext(ctx.run_id, ctx.correlation_id, p, p.principal_id,
                                CallerKind.REPORT_GENERATOR, ctx.execution_mode,
                                ctx.trade_date, ctx.cutoff_at, READ_SEMANTICS_PHASE1A,
                                purpose, plan[0] if plan else None,
                                plan[1] if plan else None)

    def _read_pinned(self, m12: ExecutionContext, ref: str, category: AssetCategory,
                     authority: AuthorityClass, producer: str, kind: str,
                     plan: tuple[str, str] | None = None):
        """回 (result, error_class)；error_class ∈ R2/R3/None（R4 由调用方核）。"""
        if self._read is None:
            return None, "R2"
        try:
            r = self._read.read_pinned_asset(PinnedAssetReadRequest(
                m12, OperationChannel.READ_PINNED, ref, category, authority, producer,
                kind, plan[0] if plan else None, plan[1] if plan else None, False))
        except Exception:
            return None, "R2"
        if r is None or not isinstance(getattr(r, "read_status", None), ArtifactStatus) \
                or r.read_status is ArtifactStatus.FAILED:
            return None, "R2"
        if (r.read_status is not ArtifactStatus.COMPLETE or r.descriptor is None
                or r.payload_view is None or r.save_status is not SaveStatus.SAVED
                or r.publish_eligibility in (None, PublishEligibility.NOT_PUBLISHED)):
            return r, "R3"
        return r, None

    def _verify_edge(self, m12, ref, result, category, authority, producer, kind,
                     *, required: bool, plan=None, subject=None, scope_version=None,
                     trade_date=None, consumer="M13"):
        if self._handover is None:
            return None
        try:
            edge = self._handover.verify_pinned_handover_edge(PinnedHandoverVerifyRequest(
                m12, OperationChannel.VERIFY_HANDOVER, consumer,
                HandoverEdgeKind.REQUIRED if required else HandoverEdgeKind.OPTIONAL,
                None if required else OptionalEdgeFailPolicy.PROPAGATE_READ_FAIL,
                ref, result, HandoverBindingExpectation(
                    category, authority, producer, kind,
                    plan[0] if plan else None, plan[1] if plan else None,
                    trade_date, subject, scope_version,
                    consumer_allows_coexisting_ne_withheld_observe=False)))
        except Exception:
            return None
        return edge if isinstance(getattr(edge, "verdict", None),
                                   DependencyHandoverVerdict) else None

    def _stale_for(self, ctx, target_ref: str, refs: tuple[str, ...]) -> StaleCheckProjection:
        m12 = self._m12_context(ctx, "M13 stale projection")
        if self._stale is None or m12 is None:
            return unknown_stale(target_ref, refs, "M12_STALE_PROJECTION 未就绪")
        try:
            p = self._stale.check_stale_projection(
                m12_context=m12, target_report_or_snapshot_ref=target_ref,
                referenced_pinned_versions=tuple(refs))
        except Exception:
            return unknown_stale(target_ref, refs, "过时投影异常")
        return verify_stale_projection(p, target_ref, tuple(refs))

    # -- GENERATE_REPORT ---------------------------------------------------
    def generate_report(self, request: ReportGenerationRequest) -> ReportGenerationResponse:
        ctx = request.context

        def diagnostic(status: ReportGateStatus, f: _Failure) -> ReportGenerationResponse:
            d = ReportGateDiagnosticResult(ctx.run_id, ctx.correlation_id, status, (f.code,),
                                           diagnostics=(_diag(f.code, f.message, f.field),))
            return ReportGenerationResponse(
                status, SaveStatus.NOT_ATTEMPTED, ApprovalState.NOT_APPROVED,
                PublishState.NOT_PUBLISHED, PublishEligibility.NOT_PUBLISHED, False, False,
                None, None, None, None, d, None, (f.code,), d.diagnostics)

        blocked = ReportGateStatus.BLOCKED_OR_INCOMPLETE
        f = _context_failure(ctx, M13OperationKind.GENERATE_REPORT, request.operation_kind)
        if f is None and request.report_type != ReportType.POST_MARKET_REVIEW.value:
            f = _Failure(DC.M13_UNSUPPORTED_REPORT_TYPE, "首期仅 POST_MARKET_REVIEW（OPEN-M13-09）")
        if f is None and (not isinstance(request.audience_view, AudienceView)
                          or is_blank(request.expected_plan_id)
                          or is_blank(request.expected_plan_version)
                          or is_blank(request.template_id) or is_blank(request.template_version)
                          or is_blank(request.schema_version)):
            f = _Failure(DC.M13_INVALID_REQUEST_OR_CONTEXT, "必填绑定缺失")
        refs = [request.pinned_result_set_ref, request.requested_report_version]
        if f is None and request.explicit_pinned_refs is not None:
            f = _Failure(DC.M13_INVALID_REQUEST_OR_CONTEXT,
                         "阶段4 explicit_pinned_refs 必须为 None")
        if f is None and (any(is_implicit_ref(r) for r in refs)
                          or request.contains_tmp_or_legacy_input is True):
            f = _Failure(DC.M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN, "隐式 latest/TMP")
        if f is None and request.generation_mode is not GenerationMode.DETERMINISTIC_TEMPLATE:
            f = _Failure(DC.TEMPLATE_UNAPPROVED_OR_MISMATCH, "OPEN-M13-05 LLM 未批准")
        if f is not None:
            return diagnostic(blocked, f)
        p = _principal(ctx)
        if request.audience_view is AudienceView.CLIENT_FACING:
            if p is None or p.can_generate_client_facing is not True:
                return diagnostic(blocked, _Failure(DC.PERMISSION_DENIED, "无客户生成许可"))
        elif p is None or p.open_m13_04_policy_frozen is not True \
                or p.internal_preview_access_granted is not True:
            return diagnostic(blocked, _Failure(DC.PERMISSION_DENIED_INTERNAL_PREVIEW,
                                                "OPEN-M13-04 未冻结或无内部许可"))
        template = next((t for t in self._templates
                         if (t.template_id, t.template_version, t.schema_version)
                         == (request.template_id, request.template_version,
                             request.schema_version)
                         and t.approval_status is TemplateApprovalStatus.APPROVED
                         and t.supported_report_type is ReportType.POST_MARKET_REVIEW
                         and t.supported_audience_view is request.audience_view
                         and t.asset_delivery_mode is AssetDeliveryMode.INLINE_ONLY
                         and not is_blank(t.client_redaction_policy_version)), None)
        if template is None:
            return diagnostic(blocked, _Failure(DC.TEMPLATE_UNAPPROVED_OR_MISMATCH,
                                                "GA2 获准模板守卫"))
        if request.audience_view is AudienceView.INTERNAL_PREVIEW and (
                template != registry.TEMPLATE
                or self._policy != registry.SLOT_POLICY
                or p != registry.M13_PRINCIPAL
                or self._m12_principal != registry.M13_M12_PRINCIPAL
                or (request.expected_plan_id, request.expected_plan_version)
                != (registry.PLAN_ID, registry.PLAN_VERSION)
                or self._ap_r26_kind != registry.CW_ARTIFACT_KIND):
            return diagnostic(blocked, _Failure(
                DC.TEMPLATE_UNAPPROVED_OR_MISMATCH,
                "阶段4模板/槽位政策/内部主体登记守卫"))
        plan = (request.expected_plan_id, request.expected_plan_version)
        m12 = self._m12_context(ctx, "M13 generate", plan)
        if m12 is None or is_blank(self._ap_r26_kind):
            return diagnostic(ReportGateStatus.REPORT_FAILED,
                              _Failure(DC.M13_M12_READ_TECHNICAL_FAILED,
                                       "M12 主体/AP-R26 kind 未就绪（OPEN-M13-10）"))
        root, err = self._read_pinned(
            m12, request.pinned_result_set_ref, AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14", self._ap_r26_kind, plan)
        if err == "R2":
            return diagnostic(ReportGateStatus.REPORT_FAILED,
                              _Failure(DC.M13_M12_READ_TECHNICAL_FAILED, "根读故障"))
        if err == "R3" or type(root.payload_view) is not PostMarketReviewResultSet:
            return diagnostic(blocked, _Failure(
                DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE,
                "根非可信读或非 exact M14 dataclass"))
        problems = root_binding_problems(
            read_result=root, requested_ref=request.pinned_result_set_ref,
            trade_date=ctx.trade_date, cutoff_at=ctx.cutoff_at,
            expected_plan_id=plan[0], expected_plan_version=plan[1],
            ap_r26_artifact_kind=self._ap_r26_kind)
        if problems:
            return diagnostic(blocked, _Failure(
                DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                f"根全绑定/闭合 {problems}"))
        edge = self._verify_edge(m12, request.pinned_result_set_ref, root,
                                 AssetCategory.APPLICATION_WORKSHOP,
                                 AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
                                 self._ap_r26_kind, required=True, plan=plan,
                                 trade_date=ctx.trade_date)
        if edge is None:
            return diagnostic(ReportGateStatus.REPORT_FAILED,
                              _Failure(DC.M13_M12_READ_TECHNICAL_FAILED, "根交接核验故障"))
        admission = restricted_internal_admission(
            audience_view=request.audience_view, read_result=root, edge=edge,
            expected_type=PostMarketReviewResultSet, binding_verified=True)
        if edge.verdict is DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED:
            return diagnostic(ReportGateStatus.REPORT_FAILED,
                              _Failure(DC.M13_CORE_SLOT_UPSTREAM_FAILED, "根上游失败"))
        if not admission.admitted and not (
                admission.pa_class in ("PA6", "PA8")
                and root_handover_outcome(edge.verdict) is None
                and not _edge_source_rejected(edge)):
            return diagnostic(blocked, _Failure(
                DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                f"根受限谓词/真边 {admission.pa_class} {admission.reason_codes}"))
        if not AP_R26_PAYLOAD_SHAPE_FROZEN:
            # B4-01 硬门：对齐实现已落，但 Mira 预审对齐证明前不翻门；
            # 正式 C2-C6、persist=False 试渲染与 WR 保存均不可达。
            return diagnostic(blocked, _Failure(
                DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE,
                "AP-R26 对齐证明未预审翻门（B4-01）"))
        return self._generate_c2_c6(request, template, m12, root, diagnostic,
                                    root_edge=edge,
                                    root_restricted=admission.admitted)

    def _generate_c2_c6(self, request, template, m12, root, diagnostic, *,
                        root_edge, root_restricted):
        """翻门后正式链；翻门前 generate_report 已结构性阻断，本法不可达。

        RS-05 重读后立即核边；核心逐槽读后即核真边（1024 投影上限下
        不先全读）；硬锚按 CW audit ref pinned 读；语义边逐条比对；
        gate 封顶；anchors/version 重算；渲染；persist=False 只在此
        硬门后试渲染回 bytes，正式保存传全部真边。
        """
        ctx, rs = request.context, root.payload_view
        blocked, failed = (ReportGateStatus.BLOCKED_OR_INCOMPLETE,
                           ReportGateStatus.REPORT_FAILED)
        def bad(code, message, status=blocked):
            return diagnostic(status, _Failure(code, message))
        proj = rs.formal_history_anchors.full_market_live_anchor
        try:
            envelope = self._history.read_formal_history_snapshot(
                FormalHistorySnapshotRequest(
                    m12, OperationChannel.READ_RS05_SNAPSHOT,
                    SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                    proj.requested_snapshot_version, ctx.trade_date))
            if envelope is None or envelope.read_status is ArtifactStatus.FAILED:
                return bad(DC.M13_M12_READ_TECHNICAL_FAILED, "RS-05 重读故障",
                           failed)
            rs05_edge = self._handover.verify_rs05_handover_edge(
                Rs05HandoverVerifyRequest(
                    m12, OperationChannel.VERIFY_HANDOVER, "M13",
                    HandoverEdgeKind.REQUIRED, None,
                    Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT,
                    Rs05SnapshotExpectation(
                        SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                        proj.requested_snapshot_version, ctx.trade_date),
                    envelope))
        except Exception:
            return bad(DC.M13_M12_READ_TECHNICAL_FAILED, "RS-05 重读/核边故障",
                       failed)
        live, _live_ids, problems = verify_rs05_dual(
            envelope=envelope, projection=proj, edge=rs05_edge,
            trade_date=ctx.trade_date, cutoff_at=ctx.cutoff_at)
        semantic = {(e.consumer_node_id, e.upstream_ref_or_rs05_key): e
                    for e in rs.handover_edges}
        rs05_key = (f"rs05:{proj.snapshot_domain.value}:"
                    f"{proj.requested_snapshot_version}")
        if problems or not semantic_edge_matches(
                semantic.get((registry.RS05_CONSUMER_NODE_ID, rs05_key)),
                rs05_edge, upstream_ref=rs05_key):
            return bad(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                       f"RS-05 双核/语义边 {problems}")
        entries = {e.slot_id: e for e in self._policy.entries}
        pinned = {(e.node_id, e.target_scope_key): e
                  for e in rs.pinned_module_refs}
        audit = {(e.node_id, e.target_scope_key): e
                 for e in rs.audit_only_pinned_refs}
        records: list[SlotVerificationRecord] = []
        assets: dict[str, list[VerifiedSlotAsset]] = {
            n.node_id: [] for n in registry.CORE_NODES}
        edges = [root_edge, rs05_edge]
        m05_scope = None
        for node in registry.CORE_NODES:
            mine = sorted((r for r in rs.result_set_manifest
                           if r.node_id == node.node_id
                           and r.pinned_version_ref),
                          key=lambda r: r.target_scope_key)
            crit = slot_criticality_for(entries.get(node.slot_id), live.status,
                                        policy_frozen=self._policy.is_frozen)
            for record in mine:
                ref = record.pinned_version_ref
                result, err = self._read_pinned(
                    m12, ref, AssetCategory.CORE_AUTHORITATIVE,
                    AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                    node.producer_module, node.artifact_kind)
                if err == "R2":
                    return bad(DC.M13_M12_READ_TECHNICAL_FAILED,
                               f"槽位 {node.node_id} 读故障", failed)
                if err:
                    return bad(DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE,
                               f"槽位 {node.node_id} 非可信读")
                entry = pinned.get((node.node_id, record.target_scope_key))
                edge = self._verify_edge(
                    m12, ref, result, AssetCategory.CORE_AUTHORITATIVE,
                    AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                    node.producer_module, node.artifact_kind, required=True,
                    scope_version=entry.scope_version if entry else None,
                    trade_date=ctx.trade_date)
                if edge is None:
                    return bad(DC.M13_M12_READ_TECHNICAL_FAILED,
                               f"槽位 {node.node_id} 核边故障", failed)
                edges.append(edge)
                known = node.node_id in ("M06_INDUSTRY_LOGIC",
                                         "M07_MARKET_RECOGNITION",
                                         "M08_MAINLINE_ADJUDICATION")
                problems = core_slot_binding_problems(
                    record=record, read_result=result,
                    trade_date=ctx.trade_date, cutoff_at=ctx.cutoff_at,
                    pinned_entry=entry,
                    audit_entry=audit.get((node.node_id,
                                           record.target_scope_key)),
                    expected_scope_version=m05_scope,
                    scope_version_known=known and m05_scope is not None)
                if problems or _edge_source_rejected(edge) or not \
                        semantic_edge_matches(
                            semantic.get((node.node_id, ref)), edge,
                            upstream_ref=ref):
                    return bad(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                               f"槽位 {node.node_id}/{record.target_scope_key} "
                               f"绑定/真边/语义 {problems}")
                d = result.descriptor
                admission = restricted_internal_admission(
                    audience_view=request.audience_view, read_result=result,
                    edge=edge, expected_type=_CORE_TYPES[node.node_id],
                    binding_verified=True)
                if d.artifact_status is ArtifactStatus.FAILED:
                    verdict = SlotVerificationVerdict.FAILED_CORE_UPSTREAM
                elif admission.admitted:
                    verdict = SlotVerificationVerdict.RESTRICTED_INTERNAL_DISCLOSURE
                elif admission.pa_class in ("PA6", "PA8") and edge.verdict in (
                        DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE,
                        DependencyHandoverVerdict.HANDOVER_ALLOW_OBSERVE_UNKNOWN):
                    verdict = SlotVerificationVerdict.VERIFIED_OK
                elif admission.pa_class == "PA4":
                    verdict = SlotVerificationVerdict.BLOCKED_ILLEGAL_WITHHELD
                else:
                    verdict = SlotVerificationVerdict.BLOCKED_CORE_STATUS_OR_LEGAL_WITHHELD
                verification = SlotVerificationRecord(
                    node.slot_id, record.target_scope_key, crit, ref,
                    result.pinned_version_ref, record.upstream_content_digest,
                    d.asset_category, d.authority_class, d.producer_module,
                    d.artifact_kind, result.read_status, result.save_status,
                    d.artifact_status, d.digest_publish_eligibility,
                    d.content_digest, edge.verdict,
                    admission.pa_class == "PA4", False, verdict,
                    tuple(edge.reason_codes), edge.coexisting_ne_present,
                    d.artifact_status is ArtifactStatus.FAILED,
                    tuple(edge.diagnostics))
                records.append(verification)
                if verdict in (SlotVerificationVerdict.VERIFIED_OK,
                               SlotVerificationVerdict.RESTRICTED_INTERNAL_DISCLOSURE):
                    assets[node.node_id].append(VerifiedSlotAsset(
                        node.node_id, node.slot_id, record.target_scope_key,
                        d, result.payload_view, record, verification))
                    if node.node_id == "M05_FIXED_CANDIDATES":
                        m05_scope = result.payload_view.candidate_set_version
        if not assets["M05_FIXED_CANDIDATES"]:
            return bad(DC.M13_CORE_SLOT_BLOCKED_OR_ABSENT_OR_ILLEGAL_WITHHELD,
                       "M05 不可消费")
        crit = slot_criticality_for(entries.get("M06_INDUSTRY_LOGIC"),
                                    live.status,
                                    policy_frozen=self._policy.is_frozen)
        skipped, problems = skipped_verifications(
            result_set=rs,
            m05_payload=assets["M05_FIXED_CANDIDATES"][0].payload,
            criticality=crit)
        if problems:
            return bad(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                       f"M05 skipped 重读 {problems}")
        records.extend(skipped)
        hard_entry = next(e for e in rs.audit_only_pinned_refs
                          if e.declared_role
                          is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY)
        hard, err = self._read_pinned(
            m12, hard_entry.pinned_version_ref,
            AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, "M02",
            "EQUITY_DAILY_ANCHOR_SNAPSHOT")
        if err:
            return bad(DC.M13_M12_READ_TECHNICAL_FAILED if err == "R2" else
                       DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE,
                       "硬锚 pinned 读", failed if err == "R2" else blocked)
        hard_edge = self._verify_edge(
            m12, hard_entry.pinned_version_ref, hard,
            AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, "M02",
            "EQUITY_DAILY_ANCHOR_SNAPSHOT", required=True,
            trade_date=ctx.trade_date)
        if hard_edge is None:
            return bad(DC.M13_M12_READ_TECHNICAL_FAILED, "硬锚核边故障", failed)
        edges.append(hard_edge)
        problems = hard_anchor_binding_problems(
            audit_entry=hard_entry, read_result=hard,
            trade_date=ctx.trade_date, cutoff_at=ctx.cutoff_at)
        admission = restricted_hard_anchor_admission(
            audience_view=request.audience_view, read_result=hard,
            edge=hard_edge, audit_entry=hard_entry,
            binding_verified=not problems)
        if problems or not admission.admitted or not semantic_edge_matches(
                semantic.get((registry.HARD_ANCHOR_NODE_ID,
                              hard_entry.pinned_version_ref)),
                hard_edge, upstream_ref=hard_entry.pinned_version_ref):
            return bad(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                       f"硬锚绑定/窄谓词/语义 {problems} {admission.reason_codes}")
        hd = hard.descriptor
        hard_record = SlotVerificationRecord(
            registry.HARD_ANCHOR_SLOT_ID, registry.HARD_ANCHOR_STOCK_ID,
            SlotCriticality.NON_CORE_OPTIONAL, hard_entry.pinned_version_ref,
            hard.pinned_version_ref, hard_entry.content_digest,
            hd.asset_category, hd.authority_class, hd.producer_module,
            hd.artifact_kind, hard.read_status, hard.save_status,
            hd.artifact_status, hd.digest_publish_eligibility,
            hd.content_digest, hard_edge.verdict, True, False,
            SlotVerificationVerdict.RESTRICTED_HARD_ANCHOR_DISCLOSURE,
            tuple(hard_edge.reason_codes), hard_edge.coexisting_ne_present,
            False, tuple(hard_edge.diagnostics))
        all_assets = tuple(a for node in registry.CORE_NODES
                           for a in assets[node.node_id])
        a_src = classify_source_state(
            tuple(records), live.status,
            has_independent_effective_content=has_independent_content(all_assets))
        if a_src in ("A_FAIL", "A_BLK", "A_ALL_NE"):
            cell = classify_generation("R1", a_src, "D1")
            return diagnostic(cell.outcome, _Failure(cell.code, f"C3 {a_src}"))
        if any(len(assets[n]) != len([r for r in rs.result_set_manifest
                                      if r.node_id == n
                                      and r.pinned_version_ref])
               for n in assets):
            return bad(DC.M13_CORE_SLOT_BLOCKED_OR_ABSENT_OR_ILLEGAL_WITHHELD,
                       "核心资产未全准入")
        verifications = tuple(records) + (hard_record,)
        try:
            sections = build_stage4_sections(
                result_set=rs, root_ref=request.pinned_result_set_ref,
                root_descriptor=root.descriptor,
                m02=assets["M02_MARKET_ENVIRONMENT"][0],
                hard_anchor_descriptor=hd, hard_anchor_payload=hard.payload_view,
                m05=assets["M05_FIXED_CANDIDATES"][0],
                m06=tuple(assets["M06_INDUSTRY_LOGIC"]),
                m07=tuple(assets["M07_MARKET_RECOGNITION"]),
                m08=assets["M08_MAINLINE_ADJUDICATION"][0],
                rs05_envelope=envelope, verifications=verifications)
            disclosures = build_stage4_disclosures(
                result_set=rs, root_ref=request.pinned_result_set_ref,
                verifications=verifications,
                descriptors=(root.descriptor,
                             *(a.descriptor for a in all_assets), hd))
        except (TypeError, ValueError, KeyError, AttributeError) as exc:
            return bad(DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE,
                       f"确定性区块/披露组装失败: {exc}", failed)
        anchors = tuple(sorted(
            (PinnedRefDigestAnchor(registry.ROOT_SLOT_ID, "MARKET_WIDE",
                                   request.pinned_result_set_ref,
                                   root.descriptor.content_digest),
             *(PinnedRefDigestAnchor(a.slot_id, a.target_scope_key,
                                     a.descriptor.pinned_version_ref,
                                     a.descriptor.content_digest)
               for a in all_assets),
             PinnedRefDigestAnchor(registry.HARD_ANCHOR_SLOT_ID,
                                   registry.HARD_ANCHOR_STOCK_ID,
                                   hd.pinned_version_ref, hd.content_digest)),
            key=lambda a: (a.slot_id, a.target_scope_key,
                           a.pinned_version_ref, a.content_digest)))
        version = derive_report_version(
            ap_r26_ref=request.pinned_result_set_ref,
            ap_r26_digest=root.descriptor.content_digest,
            template_id=template.template_id,
            template_version=template.template_version,
            schema_version=template.schema_version,
            template_digest=registry.TEMPLATE_DIGEST,
            policy_version=registry.POLICY_VERSION,
            audience_view=request.audience_view, trade_date=ctx.trade_date,
            cutoff_at=ctx.cutoff_at, anchors=anchors)
        if version != request.requested_report_version:
            return bad(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                       "requested_report_version 重算不符")
        model = ReportDocumentModel(
            ReportType.POST_MARKET_REVIEW, request.audience_view,
            ctx.trade_date, ctx.cutoff_at, READ_SEMANTICS_PHASE1A, sections,
            (), (), GenerationMode.DETERMINISTIC_TEMPLATE, None, None,
            disclosures)
        # 内部视图脱敏探针显式空 + 政策版本在质量区块；显式空不跳过渲染门。
        rendered = render_report(model, template, T3LeakProbes((), ()))
        cell = classify_generation("R1", a_src, rendered.d_rend)
        if rendered.artifact is None:
            return diagnostic(cell.outcome, _Failure(rendered.code or cell.code,
                                                     rendered.message))
        gate = cap_stage4_gate(cell.outcome, restricted_present=True)
        return self._finish_draft(request, template, m12, model,
                                  rendered.artifact, gate, anchors,
                                  diagnostic, edges=tuple(edges))

    def _draft_payload(self, *, model, artifact, gate, version, parent, template,
                       ap_r26_ref, anchors, audit=None) -> ReportDraftSavePayload:
        codes = lambda tier: tuple(sorted({d.disclosure_code
                                           for d in model.deferred_and_open_disclosures
                                           if d.tier is tier}))
        p = ReportDraftSavePayload(
            WrRecordNamespace.REPORT_DRAFT, model.report_type, model.audience_view,
            model.trade_date, model.cutoff_at, model.read_semantics, version, parent,
            gate, ApprovalState.NOT_APPROVED, PublishState.NOT_PUBLISHED, True,
            "0" * 64, compute_pm_digest(model), compute_full_model_digest(model), model,
            artifact.html_bytes, AssetDeliveryMode.INLINE_ONLY, True,
            artifact.embedded_chart_manifest, artifact.html_integrity_hash,
            template.template_id, template.template_version, template.schema_version,
            ap_r26_ref, tuple(sorted({a.pinned_version_ref for a in anchors})),
            tuple(anchors), codes(DisclosureTier.T1_BODY_CRITICAL),
            codes(DisclosureTier.T2_APPENDIX_GENERAL), model.t3_suppression_manifest,
            model.generation_mode, model.generator_model_id, model.prompt_version, audit)
        return replace(p, report_content_digest=compute_content_digest(p))

    @staticmethod
    def _receipt_failure_kind(receipt) -> tuple[str | None, DC | None]:
        code = getattr(receipt, "error_code", None) or ""
        if "DIGEST_VERIFIER_UNFROZEN" in code:
            return "DIGEST_VERIFIER_UNFROZEN", DC.M12_DIGEST_VERIFIER_UNFROZEN
        if "READONLY" in code:
            return "READONLY", DC.M12_READONLY_MODE_WRITE_DENIED
        if "VERSION_CONFLICT" in code or "CONFLICT" in code:
            return "CONFLICT", DC.VERSION_CONFLICT
        if "PERMISSION" in code or "AUTH" in code:
            return "AUTH_GUARD", DC.PERMISSION_DENIED
        return None, None

    def _save_draft(self, ctx, m12, p: ReportDraftSavePayload, entry, *, edges=()):
        """回 (WrSaveOutcome, receipt, ReportVersionRecord|None)。"""
        if ctx.execution_mode in READONLY_MODES:
            return classify_wr_save(entry, "WA2", failure_kind="READONLY"), None, None
        if self._write is None:
            return classify_wr_save(entry, "WA3", h_store="HS2", k_ver="KV1",
                                    r_check="RC2"), None, None
        eligibility = (PublishEligibility.WITHHELD
                       if p.audience_view is AudienceView.INTERNAL_PREVIEW
                       else PublishEligibility.PUBLISHABLE
                       if p.report_gate_status is ReportGateStatus.GENERATED
                       else PublishEligibility.PUBLISHABLE_WITH_LIMITS)
        natural = ":".join((p.wr_record_namespace.value, p.report_type.value,
                            p.audience_view.value, p.trade_date.isoformat(),
                            p.report_version))
        try:
            receipt = self._write.save_artifact(ArtifactSaveRequest(
                m12, OperationChannel.WR_SAVE, WritePortKind.WR, AssetCategory.REPORT,
                AuthorityClass.REPORT_DOCUMENT, "M13", M13_WR_ARTIFACT_KIND_DRAFT,
                natural, "MARKET_WIDE", p.trade_date, p.cutoff_at, p.read_semantics,
                CONTRACT_VERSION_M13, CONTRACT_VERSION_M13, DIGEST_SCHEMA_VERSION_M13,
                p.report_content_digest,
                ArtifactStatus.COMPLETE if p.report_gate_status is ReportGateStatus.GENERATED
                else ArtifactStatus.PARTIAL,
                eligibility, p, (), p.referenced_pinned_versions, tuple(edges),
                target_scope_key="MARKET_WIDE", parent_version_ref=p.parent_report_version_ref,
                report_type=p.report_type.value, template_version=p.template_version,
                referenced_pinned_versions=p.referenced_pinned_versions,
                approval_state=p.approval_state.value))
        except Exception:
            return classify_wr_save(entry, "WA3", h_store="HS2", k_ver="KV1",
                                    r_check="RC2"), None, None
        kind, _ = self._receipt_failure_kind(receipt)
        if kind == "CONFLICT":
            return classify_wr_save(entry, "WA3", h_store="HS1", k_ver="KV3",
                                    r_check="RC2"), receipt, None
        if kind in ("DIGEST_VERIFIER_UNFROZEN",):
            return classify_wr_save(entry, "WA1", failure_kind=kind), receipt, None
        if kind in ("READONLY", "AUTH_GUARD"):
            return classify_wr_save(entry, "WA2", failure_kind=kind), receipt, None
        r_check = classify_receipt(receipt, p.report_content_digest)
        outcome = classify_wr_save(
            entry, "WA3", h_store="HS1",
            k_ver="KV2" if getattr(receipt, "idempotent_reused", False) else "KV1",
            r_check=r_check)
        if outcome.wr_save_status is not SaveStatus.SAVED:
            return outcome, receipt, None
        back, err = self._read_pinned(m12, receipt.pinned_version_ref, AssetCategory.REPORT,
                                      AuthorityClass.REPORT_DOCUMENT, "M13",
                                      M13_WR_ARTIFACT_KIND_DRAFT)
        if err or back.descriptor.content_digest != p.report_content_digest \
                or not is_aware(back.descriptor.persisted_at):
            return classify_wr_save(entry, "WA3", h_store="HS1", k_ver="KV1",
                                    r_check="RC2"), receipt, None
        ref = receipt.pinned_version_ref
        record = ReportVersionRecord(
            p.wr_record_namespace, ref, p.report_type, p.audience_view, p.trade_date,
            p.cutoff_at, p.read_semantics, p.report_version, p.parent_report_version_ref,
            p.report_gate_status, SaveStatus.SAVED, p.approval_state, p.publish_state,
            True, p.report_content_digest, f"{ref}#projected_document_model",
            p.projected_document_model_digest, p.full_document_model_digest,
            f"{ref}#rendered_html", p.asset_delivery_mode, True,
            p.embedded_chart_manifest, p.html_integrity_hash, p.template_id,
            p.template_version, p.schema_version, p.ap_r26_execution_ref,
            p.referenced_pinned_versions, p.referenced_pinned_version_digests,
            p.t1_disclosure_codes, p.t2_disclosure_codes, p.t3_suppression_manifest,
            p.generation_mode, back.descriptor.persisted_at, p.generator_model_id,
            p.prompt_version)
        return outcome, receipt, record

    def _finish_draft(self, request, template, m12, model, artifact, gate, anchors,
                      diagnostic, *, edges=()):
        ctx = request.context
        try:
            p = self._draft_payload(model=model, artifact=artifact, gate=gate,
                                    version=request.requested_report_version, parent=None,
                                    template=template,
                                    ap_r26_ref=request.pinned_result_set_ref, anchors=anchors)
        except M13DigestError as exc:
            return diagnostic(ReportGateStatus.REPORT_FAILED,
                              _Failure(DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE, str(exc)))
        if request.persist_to_wr is not True:
            return ReportGenerationResponse(
                gate, SaveStatus.NOT_ATTEMPTED, ApprovalState.NOT_APPROVED,
                PublishState.NOT_PUBLISHED, PublishEligibility.NOT_PUBLISHED, True, True,
                None, artifact, None, None, None)
        outcome, receipt, record = self._save_draft(
            ctx, m12, p, M13OperationKind.GENERATE_REPORT, edges=edges)
        if record is None:
            envelope = ReportWrSaveFailureEnvelope(
                ctx.run_id, ctx.correlation_id, WrRecordNamespace.REPORT_DRAFT,
                p.report_version, p.report_content_digest, SaveStatus.SAVE_FAILED, receipt,
                (outcome.code,) if outcome.code else (),
                (_diag(outcome.code, f"WR {outcome.cell}"),) if outcome.code else ())
            return ReportGenerationResponse(
                ReportGateStatus.REPORT_FAILED, SaveStatus.SAVE_FAILED,
                ApprovalState.NOT_APPROVED, PublishState.NOT_PUBLISHED,
                PublishEligibility.NOT_PUBLISHED, False, False, None, None, receipt, None,
                None, envelope, envelope.error_codes, envelope.diagnostics)
        eligibility = (PublishEligibility.NOT_PUBLISHED
                       if p.audience_view is AudienceView.INTERNAL_PREVIEW
                       else PublishEligibility.PUBLISHABLE
                       if gate is ReportGateStatus.GENERATED
                       else PublishEligibility.PUBLISHABLE_WITH_LIMITS)
        return ReportGenerationResponse(
            gate, SaveStatus.SAVED, ApprovalState.NOT_APPROVED, PublishState.NOT_PUBLISHED,
            eligibility, True, True, record, artifact, receipt,
            self._stale_for(ctx, record.report_pinned_version_ref,
                            p.referenced_pinned_versions), None)

    # -- 统一可信目标读（§2.4 第 2 条） ------------------------------------
    def _minimal(self, m12, namespace, ref):
        if self._guard is None or m12 is None:
            return None, "R2"
        try:
            meta = self._guard.read_minimal_target_auth_metadata(
                m12_context=m12, target_namespace=namespace, target_pinned_ref=ref)
        except Exception:
            return None, "R2"
        if not isinstance(meta, MinimalTargetAuthMetadata) \
                or meta.read_status is ArtifactStatus.FAILED:
            return None, "R2"
        if (meta.read_status is not ArtifactStatus.COMPLETE
                or meta.pinned_version_ref != ref or meta.wr_record_namespace is not namespace
                or meta.asset_category is not AssetCategory.REPORT
                or meta.authority_class is not AuthorityClass.REPORT_DOCUMENT
                or meta.producer_module != "M13" or meta.save_status is not SaveStatus.SAVED
                or meta.report_type is not ReportType.POST_MARKET_REVIEW
                or not isinstance(meta.audience_view, AudienceView)
                or meta.read_semantics != READ_SEMANTICS_PHASE1A
                or meta.authoritative_read_eligibility in
                (None, PublishEligibility.NOT_PUBLISHED)):
            return meta, "R3"
        expected = (meta.authoritative_read_eligibility is PublishEligibility.WITHHELD
                    if meta.audience_view is AudienceView.INTERNAL_PREVIEW
                    else meta.authoritative_read_eligibility in
                    (PublishEligibility.PUBLISHABLE, PublishEligibility.PUBLISHABLE_WITH_LIMITS))
        return meta, None if expected else "R4"

    def _read_target(self, m12, namespace, ref, meta):
        result, err = self._read_pinned(m12, ref, AssetCategory.REPORT,
                                        AuthorityClass.REPORT_DOCUMENT, "M13",
                                        NAMESPACE_KIND[namespace])
        if err:
            return None, err
        types = {WrRecordNamespace.REPORT_DRAFT: ReportDraftSavePayload,
                 WrRecordNamespace.APPROVAL_SNAPSHOT: ApprovedSnapshotSavePayload,
                 WrRecordNamespace.PUBLISH_AUTHORIZATION: PublishAuthorizationSavePayload}
        d, p = result.descriptor, result.payload_view
        if (not isinstance(p, types[namespace]) or result.pinned_version_ref != ref
                or d.pinned_version_ref != ref or d.asset_category is not AssetCategory.REPORT
                or d.authority_class is not AuthorityClass.REPORT_DOCUMENT
                or d.producer_module != "M13" or d.artifact_kind != NAMESPACE_KIND[namespace]
                or d.read_semantics != READ_SEMANTICS_PHASE1A
                or p.audience_view is not meta.audience_view or p.trade_date != meta.trade_date
                or result.publish_eligibility is not meta.authoritative_read_eligibility):
            return None, "R4"
        if not target_digest_ok(d.content_digest, p):
            return None, "R4"  # H2：三命名空间统一摘要复核，失配/异常 R4
        return result, None

    @staticmethod
    def _draft_record(p: ReportDraftSavePayload, ref: str, persisted_at) -> ReportVersionRecord:
        return ReportVersionRecord(
            p.wr_record_namespace, ref, p.report_type, p.audience_view, p.trade_date,
            p.cutoff_at, p.read_semantics, p.report_version, p.parent_report_version_ref,
            p.report_gate_status, SaveStatus.SAVED, p.approval_state, p.publish_state, True,
            p.report_content_digest, f"{ref}#projected_document_model",
            p.projected_document_model_digest, p.full_document_model_digest,
            f"{ref}#rendered_html", p.asset_delivery_mode,
            p.all_visible_content_inline_verified, p.embedded_chart_manifest,
            p.html_integrity_hash, p.template_id, p.template_version, p.schema_version,
            p.ap_r26_execution_ref, p.referenced_pinned_versions,
            p.referenced_pinned_version_digests, p.t1_disclosure_codes,
            p.t2_disclosure_codes, p.t3_suppression_manifest, p.generation_mode,
            persisted_at, p.generator_model_id, p.prompt_version)

    @staticmethod
    def _draft_anchor_ok(p: ReportDraftSavePayload) -> bool:
        try:
            return (p.report_gate_status in VALID_GATES
                    and p.asset_delivery_mode is AssetDeliveryMode.INLINE_ONLY
                    and p.all_visible_content_inline_verified is True
                    and bool(p.referenced_pinned_version_digests)
                    and compute_pm_digest(p.projected_document_model)
                    == p.projected_document_model_digest
                    and compute_full_model_digest(p.projected_document_model)
                    == p.full_document_model_digest
                    and inline_html_ok(p.final_html_bytes, p.html_integrity_hash)
                    and compute_content_digest(p) == p.report_content_digest)
        except (M13DigestError, TypeError, ValueError, AttributeError):
            return False

    def _history(self, m12, namespace, ref, query):
        """回 (projection, err)；合法空须 COMPLETE+完整+空证明三齐。"""
        if self._guard is None:
            return None, "R2"
        try:
            h = query()
        except Exception:
            return None, "R2"
        if not isinstance(h, ObjectHistoryQueryProjection) \
                or h.read_status is ArtifactStatus.FAILED:
            return None, "R2"
        if (h.read_status is not ArtifactStatus.COMPLETE or h.queried_target_ref != ref
                or h.queried_namespace is not namespace
                or h.complete_history_verified is not True
                or type(h.is_verified_empty_history) is not bool
                or h.is_verified_empty_history != (len(h.records) == 0)):
            return None, "R3"
        return h, None

    def _order(self, ctx, m12, p, ref):
        if self._guard is None:
            return "SN1b_UNVERIFIABLE", None
        try:
            proj = self._guard.list_dimension_approved_snapshots_order(
                m12_context=m12, report_type=p.report_type, audience_view=p.audience_view,
                trade_date=p.trade_date)
        except Exception:
            return "SN1b_UNVERIFIABLE", None
        return verify_snapshot_order(proj, report_type=p.report_type,
                                     audience=p.audience_view, trade_date=p.trade_date,
                                     target_ref=ref), proj

    # -- READ_REPORT_VIEW --------------------------------------------------
    def read_report_view(self, request: ReportViewReadRequest) -> ReportViewReadResponse:
        ctx = request.context
        bad = lambda o, c: ReportViewReadResponse(o, None, None, None, True,
                                                  error_codes=(c,),
                                                  diagnostics=(_diag(c, o.value),))
        f = _context_failure(ctx, M13OperationKind.READ_REPORT_VIEW, request.operation_kind)
        if f or is_implicit_ref(request.target_pinned_ref) \
                or not isinstance(request.target_namespace, WrRecordNamespace):
            return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                       f.code if f else DC.M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN)
        if not _read_permission(ctx, request.expected_audience_view):
            return bad(ReadViewOutcome.PERMISSION_DENIED, DC.PERMISSION_DENIED)
        m12 = self._m12_context(ctx, "M13 read")
        meta, err = self._minimal(m12, request.target_namespace, request.target_pinned_ref)
        if meta is not None and meta.audience_view is AudienceView.INTERNAL_PREVIEW \
                and not _read_permission(ctx, AudienceView.INTERNAL_PREVIEW):
            return bad(ReadViewOutcome.PERMISSION_DENIED, DC.PERMISSION_DENIED)
        if err == "R2":
            return bad(ReadViewOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if err or meta.audience_view is not request.expected_audience_view:
            return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        result, err = self._read_target(m12, request.target_namespace,
                                        request.target_pinned_ref, meta)
        if err == "R2":
            return bad(ReadViewOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if err:
            return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
        p, ref = result.payload_view, request.target_pinned_ref
        if isinstance(p, ReportDraftSavePayload):
            if not self._draft_anchor_ok(p):
                return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                           DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
            stale = self._stale_for(ctx, ref, p.referenced_pinned_versions)
            cell = classify_publish("SN2", "HP1", "RP0", stale_axis(stale.stale_status),
                                    sn2_code=DC.UNAPPROVED_DRAFT)
            return ReportViewReadResponse(
                ReadViewOutcome(cell.outcome.value), ApprovalState.NOT_APPROVED,
                PublishState.NOT_PUBLISHED, stale, True,
                draft_record=self._draft_record(p, ref, result.descriptor.persisted_at),
                rendered_html_payload_ref=f"{ref}#rendered_html",
                rendered_html_bytes=p.final_html_bytes,
                projected_document_model=p.projected_document_model)
        if isinstance(p, PublishAuthorizationSavePayload):
            # H4：沿批准快照引用经最小元数据+统一目标读读回快照，
            # 核哈希/内嵌/受众/日期后才返回真实 HTML 字节与引用；
            # 读故障 REPORT_FAILED，缺失/错配 BLOCKED，绝不空交付。
            snap_ref = p.approved_snapshot_pinned_ref
            if is_implicit_ref(snap_ref):
                return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                           DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
            snap_meta, serr = self._minimal(
                m12, WrRecordNamespace.APPROVAL_SNAPSHOT, snap_ref)
            if serr == "R2":
                return bad(ReadViewOutcome.REPORT_FAILED,
                           DC.M13_M12_READ_TECHNICAL_FAILED)
            if serr:
                return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                           DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
            snap_result, serr = self._read_target(
                m12, WrRecordNamespace.APPROVAL_SNAPSHOT, snap_ref, snap_meta)
            if serr == "R2":
                return bad(ReadViewOutcome.REPORT_FAILED,
                           DC.M13_M12_READ_TECHNICAL_FAILED)
            if serr or not publish_snapshot_binding_ok(p, snap_result.payload_view):
                return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                           DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
            snap = snap_result.payload_view
            record = PublishAuthorizationRecord(
                p.wr_record_namespace, ref, p.publish_version,
                snap_ref, f"{snap_ref}#rendered_html", p.report_type,
                p.audience_view, p.trade_date, p.asset_delivery_mode,
                p.all_visible_content_inline_verified, p.html_integrity_hash,
                p.published_by, p.published_at, p.publish_state, p.stale_status_at_publish)
            stale = self._stale_for(ctx, snap_ref, (snap_ref,))
            cell = classify_publish("SN1b", "HP2", "RP0", stale_axis(stale.stale_status),
                                    superseded=False)
            return ReportViewReadResponse(
                ReadViewOutcome(cell.outcome.value), ApprovalState.APPROVED_SNAPSHOT,
                PublishState.PUBLISHED, stale, False,
                SupersededAdvisoryCode.SUPERSEDE_ORDER_UNVERIFIABLE, publish_record=record,
                rendered_html_payload_ref=f"{snap_ref}#rendered_html",
                rendered_html_bytes=snap.approved_html_bytes)
        if not inline_html_ok(p.approved_html_bytes, p.html_integrity_hash) \
                or p.all_visible_content_inline_verified is not True:
            return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE, DC.SNAPSHOT_BINDING_MISMATCH)
        history, herr = self._history(
            m12, WrRecordNamespace.PUBLISH_AUTHORIZATION, ref,
            lambda: self._guard.query_snapshot_publish_history(
                m12_context=m12, approved_snapshot_pinned_ref=ref))
        if herr == "R2":
            return bad(ReadViewOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if herr:
            return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        h_pub = publish_history_state(history, ref)
        if h_pub is None:
            return bad(ReadViewOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
        order, proj = self._order(ctx, m12, p, ref)
        stale = self._stale_for(ctx, ref, p.referenced_pinned_versions)
        cell = classify_publish(order[:4], h_pub, "RP0", stale_axis(stale.stale_status),
                                superseded=order == "SN1b_SUPERSEDED")
        entry = next((e for e in (proj.entries if proj else ())
                      if e.approved_snapshot_pinned_ref == ref), None)
        snapshot = None
        if entry is not None and is_aware(entry.wr_persisted_at) \
                and type(entry.wr_commit_seq) is int:
            snapshot = ApprovedSnapshotRecord(
                p.wr_record_namespace, ref, p.approved_snapshot_version,
                p.source_draft_pinned_ref, p.report_type, p.audience_view, p.trade_date,
                p.report_gate_status, p.template_id, p.template_version, p.schema_version,
                p.referenced_pinned_versions, f"{ref}#rendered_html", p.asset_delivery_mode,
                True, p.embedded_chart_manifest, p.html_integrity_hash, p.approved_by,
                p.approved_at, entry.wr_persisted_at, entry.wr_commit_seq,
                p.stale_status_at_approval, p.reviewed_rendered_html_confirmed,
                p.approval_state)
        advisory = None if order == "SN1a" else (
            SupersededAdvisoryCode.SUPERSEDED_BY_NEWER_SNAPSHOT
            if order == "SN1b_SUPERSEDED" else SupersededAdvisoryCode.SUPERSEDE_ORDER_UNVERIFIABLE)
        return ReportViewReadResponse(
            ReadViewOutcome(cell.outcome.value), ApprovalState.APPROVED_SNAPSHOT,
            PublishState.PUBLISHED if h_pub == "HP2" else PublishState.NOT_PUBLISHED,
            stale, False, advisory, approved_snapshot=snapshot,
            publish_record=history.records[0] if history.records else None,
            rendered_html_payload_ref=f"{ref}#rendered_html",
            rendered_html_bytes=p.approved_html_bytes)

    # -- EDIT_SYNTHESIS_TEXT / REFERRAL / CHECK_STALE ----------------------
    def edit_synthesis_text(self, request: ReportSynthesisEditRequest) -> ReportEditResponse:
        ctx = request.context
        bad = lambda o, c, s=SaveStatus.NOT_ATTEMPTED: ReportEditResponse(
            o, s, error_codes=(c,), diagnostics=(_diag(c, o.value),))
        f = _context_failure(ctx, M13OperationKind.EDIT_SYNTHESIS_TEXT, request.operation_kind)
        if f or is_implicit_ref(request.source_draft_pinned_ref) \
                or is_implicit_ref(request.new_report_version) or not request.patches \
                or any(is_blank(x.target_slot_id) or is_blank(x.replacement_text)
                       or is_blank(x.edit_reason) for x in request.patches):
            return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                       f.code if f else DC.M13_INVALID_REQUEST_OR_CONTEXT)
        p_caller = _principal(ctx)
        m12 = self._m12_context(ctx, "M13 edit")
        meta, err = (self._minimal(m12, WrRecordNamespace.REPORT_DRAFT,
                                   request.source_draft_pinned_ref)
                     if p_caller is not None else (None, None))
        scope_ok = p_caller is not None and any(
            s.target_report_pinned_ref == request.source_draft_pinned_ref
            and s.target_audience_view is request.expected_audience_view
            and s.read_permitted is True and s.edit_permitted is True
            for s in p_caller.edit_scopes)
        if (p_caller is None or p_caller.open_m13_04_policy_frozen is not True
                or not scope_ok
                or (meta is not None and meta.audience_view is not request.expected_audience_view)
                or (request.expected_audience_view is AudienceView.INTERNAL_PREVIEW
                    and p_caller.internal_preview_access_granted is not True)):
            return bad(EditActionOutcome.PERMISSION_DENIED, DC.PERMISSION_DENIED)
        if err == "R2":
            return bad(EditActionOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if err:
            return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        result, err = self._read_target(m12, WrRecordNamespace.REPORT_DRAFT,
                                        request.source_draft_pinned_ref, meta)
        if err == "R2":
            return bad(EditActionOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if err:
            return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
        source: ReportDraftSavePayload = result.payload_view
        if request.new_report_version == source.report_version:
            return bad(EditActionOutcome.VERSION_CONFLICT, DC.VERSION_CONFLICT)
        if not self._draft_anchor_ok(source):
            return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.EDIT_PERSISTENCE_ANCHOR_MISSING_OR_MISMATCH)
        model = source.projected_document_model
        synthesis = {b.slot_id: b for b in model.sections
                     if b.statement_category is StatementCategory.REPORT_SYNTHESIS_TEXT}
        if request.attempted_domain_fact_mutations or any(
                x.target_slot_id not in synthesis for x in request.patches) \
                or len({x.target_slot_id for x in request.patches}) != len(request.patches):
            return bad(EditActionOutcome.IMMUTABLE_DOMAIN_FACT_EDIT_DENIED,
                       DC.IMMUTABLE_DOMAIN_FACT_EDIT_DENIED)
        probes = T3LeakProbes((), ())  # 内部视图显式声明；客户视图下重建覆盖
        if source.audience_view is AudienceView.CLIENT_FACING:
            symbols, markers, root_declared = [], [], False
            for anchor in source.referenced_pinned_version_digests:
                category = (AssetCategory.APPLICATION_WORKSHOP
                            if anchor.pinned_version_ref == source.ap_r26_execution_ref
                            else AssetCategory.CORE_AUTHORITATIVE)
                authority = (AuthorityClass.WORKSHOP_APPLICATION_STUDY
                             if category is AssetCategory.APPLICATION_WORKSHOP
                             else AuthorityClass.CORE_AUTHORITATIVE_RESEARCH)
                entry = next((e for e in self._policy.entries
                              if e.slot_id == anchor.slot_id), None)
                producer = "M14" if category is AssetCategory.APPLICATION_WORKSHOP \
                    else entry.producer_module if entry else None
                kind = self._ap_r26_kind if producer == "M14" \
                    else entry.artifact_kind if entry else None
                if is_blank(producer) or is_blank(kind):
                    return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                               DC.REDACTION_PROBE_SOURCE_UNAVAILABLE)
                up, uerr = self._read_pinned(m12, anchor.pinned_version_ref, category,
                                             authority, producer, kind)
                if uerr == "R2":
                    return bad(EditActionOutcome.REPORT_FAILED,
                               DC.REDACTION_PROBE_REBUILD_FAILED)
                if uerr or up.descriptor.content_digest != anchor.content_digest \
                        or up.pinned_version_ref != anchor.pinned_version_ref:
                    return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                               DC.REDACTION_PROBE_SOURCE_UNAVAILABLE)
                is_root = category is AssetCategory.APPLICATION_WORKSHOP
                if is_root or (isinstance(up.payload_view, Mapping)
                               and any(k in up.payload_view for k in T3_PROBE_KEYS)):
                    # B3：根载荷两探针键必须齐全声明（显式空才算
                    # 全量为空）；子槽位声明了就必须形状合法。
                    declared = declared_t3_probes(up.payload_view)
                    if declared is None:
                        return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                                   DC.REDACTION_PROBE_SOURCE_UNAVAILABLE)
                    root_declared = root_declared or is_root
                    symbols += list(declared.symbol_probes)
                    markers += list(declared.marker_probes)
            if not root_declared:
                return bad(EditActionOutcome.BLOCKED_OR_INCOMPLETE,
                           DC.REDACTION_PROBE_SOURCE_UNAVAILABLE)
            probes = T3LeakProbes(tuple(symbols), tuple(markers))
        patches = {x.target_slot_id: x for x in request.patches}
        new_model = replace(model, sections=tuple(
            replace(b, structured_payload={**dict(b.structured_payload),
                                           "text": patches[b.slot_id].replacement_text})
            if b.slot_id in patches else b for b in model.sections))
        template = next((t for t in self._templates
                         if (t.template_id, t.template_version, t.schema_version)
                         == (source.template_id, source.template_version,
                             source.schema_version)), None)
        if template is None:
            return bad(EditActionOutcome.REPORT_FAILED,
                       DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE)
        rendered = render_report(new_model, template, probes)
        gate = classify_edit_gate(
            context_ok=True, permission_ok=True, technical_failed=False, target_ok=True,
            version_reused=False, anchor_ok=True, facts_untouched=True,
            probe_technical_failed=False, probe_source_ok=True, d_rend=rendered.d_rend)
        if gate is not None:
            return bad(gate.outcome, rendered.code or gate.code)
        edited_at = datetime.now(timezone.utc)
        edit_id = "m13-edit-" + digest_of(
            [request.source_draft_pinned_ref, request.new_report_version,
             p_caller.principal_id, sorted(patches)])[:32]
        audit = ReportEditAuditPayload(
            edit_id, request.source_draft_pinned_ref, request.new_report_version,
            source.audience_view, p_caller.principal_id, edited_at, tuple(sorted(patches)),
            "; ".join(patches[s].edit_reason for s in sorted(patches)), True)
        payload = self._draft_payload(
            model=new_model, artifact=rendered.artifact, gate=source.report_gate_status,
            version=request.new_report_version, parent=request.source_draft_pinned_ref,
            template=template, ap_r26_ref=source.ap_r26_execution_ref,
            anchors=source.referenced_pinned_version_digests, audit=audit)
        outcome, receipt, record = self._save_draft(
            ctx, m12, payload, M13OperationKind.EDIT_SYNTHESIS_TEXT)
        if record is None:
            return ReportEditResponse(
                EditActionOutcome(outcome.outcome), outcome.wr_save_status,
                wr_receipt=receipt, error_codes=(outcome.code,) if outcome.code else (),
                diagnostics=(_diag(outcome.code, outcome.cell),) if outcome.code else ())
        return ReportEditResponse(
            EditActionOutcome.EDIT_DRAFT_IDEMPOTENT_REUSED if outcome.idempotent_reused
            else EditActionOutcome.EDIT_DRAFT_CREATED, SaveStatus.SAVED, record,
            ReportEditAuditRecord(edit_id, request.source_draft_pinned_ref,
                                  record.report_pinned_version_ref,
                                  request.new_report_version, source.audience_view,
                                  p_caller.principal_id, edited_at,
                                  tuple(sorted(patches)), audit.diff_summary, True),
            receipt)

    def _aux_draft(self, ctx, ref, audience):
        """回 (state, m12, payload)；state ∈ OK/PERMISSION/R2/BAD。"""
        if not _read_permission(ctx, audience):
            return "PERMISSION", None, None
        m12 = self._m12_context(ctx, "M13 auxiliary")
        meta, err = self._minimal(m12, WrRecordNamespace.REPORT_DRAFT, ref)
        if meta is not None and meta.audience_view is AudienceView.INTERNAL_PREVIEW \
                and not _read_permission(ctx, AudienceView.INTERNAL_PREVIEW):
            return "PERMISSION", m12, None
        if err == "R2":
            return "R2", m12, None
        if err or meta.audience_view is not audience:
            return "BAD", m12, None
        result, err = self._read_target(m12, WrRecordNamespace.REPORT_DRAFT, ref, meta)
        return ("R2" if err == "R2" else "BAD" if err else "OK"), m12, \
            result.payload_view if result else None

    def create_upstream_correction_referral(
            self, request: UpstreamCorrectionReferralRequest
    ) -> UpstreamCorrectionReferralResponse:
        ctx = request.context
        bad = lambda o, c: UpstreamCorrectionReferralResponse(
            o, None, (c,), (_diag(c, o.value),))
        f = _context_failure(ctx, M13OperationKind.CREATE_UPSTREAM_CORRECTION_REFERRAL,
                             request.operation_kind)
        if f or is_implicit_ref(request.report_pinned_version_ref) \
                or is_implicit_ref(request.target_upstream_pinned_ref) \
                or is_blank(request.target_module) or is_blank(request.issue_description):
            return bad(ReferralActionOutcome.BLOCKED_OR_INCOMPLETE,
                       f.code if f else DC.M13_INVALID_REQUEST_OR_CONTEXT)
        state, m12, p = self._aux_draft(ctx, request.report_pinned_version_ref,
                                        request.expected_audience_view)
        if state != "OK":
            return bad({"PERMISSION": ReferralActionOutcome.PERMISSION_DENIED,
                        "R2": ReferralActionOutcome.REPORT_FAILED}.get(
                            state, ReferralActionOutcome.BLOCKED_OR_INCOMPLETE),
                       {"PERMISSION": DC.PERMISSION_DENIED,
                        "R2": DC.M13_M12_READ_TECHNICAL_FAILED}.get(
                            state, DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE))
        if request.target_upstream_pinned_ref not in p.referenced_pinned_versions:
            return bad(ReferralActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_REFERRAL_UPSTREAM_REF_NOT_ANCHORED)
        anchor = next((a for a in p.referenced_pinned_version_digests
                       if a.pinned_version_ref == request.target_upstream_pinned_ref), None)
        entry = next((e for e in self._policy.entries
                      if anchor and e.slot_id == anchor.slot_id), None)
        root_ref = request.target_upstream_pinned_ref == p.ap_r26_execution_ref
        producer = "M14" if root_ref else entry.producer_module if entry else None
        kind = self._ap_r26_kind if root_ref else entry.artifact_kind if entry else None
        if is_blank(producer) or is_blank(kind):
            return bad(ReferralActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        up, err = self._read_pinned(
            m12, request.target_upstream_pinned_ref,
            AssetCategory.APPLICATION_WORKSHOP if root_ref else AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY if root_ref
            else AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, producer, kind)
        if err == "R2":
            return bad(ReferralActionOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if err or up.pinned_version_ref != request.target_upstream_pinned_ref:
            return bad(ReferralActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        if up.descriptor.producer_module != request.target_module:
            return bad(ReferralActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
        referral_id = "m13-referral-" + digest_of(
            [request.report_pinned_version_ref, request.target_upstream_pinned_ref,
             request.target_module, request.issue_description])[:32]
        return UpstreamCorrectionReferralResponse(
            ReferralActionOutcome.REFERRAL_CREATED,
            UpstreamCorrectionReferral(referral_id, request.report_pinned_version_ref,
                                       request.target_module,
                                       request.target_upstream_pinned_ref,
                                       request.issue_description,
                                       _principal(ctx).principal_id,
                                       datetime.now(timezone.utc)))

    def check_stale_projection(self, request: StaleProjectionCheckRequest
                               ) -> StaleProjectionCheckResponse:
        ctx = request.context
        bad = lambda o, c: StaleProjectionCheckResponse(o, None, (c,), (_diag(c, o.value),))
        f = _context_failure(ctx, M13OperationKind.CHECK_STALE_PROJECTION,
                             request.operation_kind)
        if f or is_implicit_ref(request.target_report_or_snapshot_ref) \
                or request.target_namespace not in (WrRecordNamespace.REPORT_DRAFT,
                                                    WrRecordNamespace.APPROVAL_SNAPSHOT):
            return bad(StaleCheckActionOutcome.BLOCKED_OR_INCOMPLETE,
                       f.code if f else DC.M13_INVALID_REQUEST_OR_CONTEXT)
        if not _read_permission(ctx, request.expected_audience_view):
            return bad(StaleCheckActionOutcome.PERMISSION_DENIED, DC.PERMISSION_DENIED)
        m12 = self._m12_context(ctx, "M13 stale check")
        meta, err = self._minimal(m12, request.target_namespace,
                                  request.target_report_or_snapshot_ref)
        if meta is not None and meta.audience_view is AudienceView.INTERNAL_PREVIEW \
                and not _read_permission(ctx, AudienceView.INTERNAL_PREVIEW):
            return bad(StaleCheckActionOutcome.PERMISSION_DENIED, DC.PERMISSION_DENIED)
        if err == "R2":
            return bad(StaleCheckActionOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if err or meta.audience_view is not request.expected_audience_view:
            return bad(StaleCheckActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        result, err = self._read_target(m12, request.target_namespace,
                                        request.target_report_or_snapshot_ref, meta)
        if err == "R2":
            return bad(StaleCheckActionOutcome.REPORT_FAILED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if err:
            return bad(StaleCheckActionOutcome.BLOCKED_OR_INCOMPLETE,
                       DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH)
        return StaleProjectionCheckResponse(
            StaleCheckActionOutcome.STALE_PROJECTION_RETURNED,
            self._stale_for(ctx, request.target_report_or_snapshot_ref,
                            result.payload_view.referenced_pinned_versions))

    # -- APPROVE_SNAPSHOT / PUBLISH_AUTHORIZATION --------------------------
    def approve_snapshot(self, request: ApprovedSnapshotRequest) -> ApprovedSnapshotResponse:
        ctx = request.context
        O = ApprovalActionOutcome
        bad = lambda o, c, s=SaveStatus.NOT_ATTEMPTED: ApprovedSnapshotResponse(
            o, s, error_codes=(c,) if c else (),
            diagnostics=(_diag(c, o.value),) if c else ())
        f = _context_failure(ctx, M13OperationKind.APPROVE_SNAPSHOT, request.operation_kind)
        if f or is_implicit_ref(request.source_draft_pinned_ref) \
                or is_implicit_ref(request.requested_approved_snapshot_version) \
                or not is_sha256(request.expected_html_integrity_hash) \
                or not request.expected_referenced_pinned_versions \
                or any(is_implicit_ref(r) for r in request.expected_referenced_pinned_versions):
            return bad(O.APPROVAL_DENIED, f.code if f else DC.M13_INVALID_REQUEST_OR_CONTEXT)
        m12 = self._m12_context(ctx, "M13 approve")
        meta, err = self._minimal(m12, WrRecordNamespace.REPORT_DRAFT,
                                  request.source_draft_pinned_ref)
        if err == "R2":
            return bad(O.APPROVAL_DENIED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if meta is not None and meta.report_gate_status in BLOCKED_GATES:
            cell = classify_approval("DE3", "HA1", "SS3", "AA2")
            return bad(cell.outcome, cell.code)
        if meta is not None and meta.audience_view is AudienceView.INTERNAL_PREVIEW:
            cell = classify_approval("DE2", "HA1", "SS3", "AA2", internal_preview=True)
            return bad(cell.outcome, cell.code)
        if err:
            return bad(O.APPROVAL_DENIED, DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        result, err = self._read_target(m12, WrRecordNamespace.REPORT_DRAFT,
                                        request.source_draft_pinned_ref, meta)
        if err == "R2":
            return bad(O.APPROVAL_DENIED, DC.M13_M12_READ_TECHNICAL_FAILED)
        p = result.payload_view if result else None
        binding = (p is not None and self._draft_anchor_ok(p)
                   and request.expected_report_type is p.report_type
                   and request.expected_audience_view is AudienceView.CLIENT_FACING
                   and p.audience_view is AudienceView.CLIENT_FACING
                   and request.expected_trade_date == p.trade_date
                   and request.expected_report_gate_status is p.report_gate_status
                   and (request.expected_template_id, request.expected_template_version,
                        request.expected_schema_version)
                   == (p.template_id, p.template_version, p.schema_version)
                   and tuple(request.expected_referenced_pinned_versions)
                   == tuple(p.referenced_pinned_versions)
                   and request.expected_asset_delivery_mode is AssetDeliveryMode.INLINE_ONLY
                   and request.expected_all_visible_content_inline_verified is True
                   and tuple(request.expected_embedded_chart_manifest)
                   == tuple(p.embedded_chart_manifest)
                   and request.expected_html_integrity_hash == p.html_integrity_hash
                   and request.reviewed_rendered_html_confirmed is True)
        if not binding:
            cell = classify_approval("DE2", "HA1", "SS3", "AA2")
            return bad(cell.outcome, cell.code)
        caller = _principal(ctx)
        authorized = (caller is not None and caller.open_m13_04_policy_frozen is True
                      and caller.approval_authorized is True)
        if not authorized:
            cell = classify_approval("DE1", "HA1", "SS3", "AA2")
            return bad(cell.outcome, cell.code)
        history, err = self._history(
            m12, WrRecordNamespace.APPROVAL_SNAPSHOT, request.source_draft_pinned_ref,
            lambda: self._guard.query_draft_approval_history(
                m12_context=m12, source_draft_pinned_ref=request.source_draft_pinned_ref))
        if err:
            return bad(O.APPROVAL_DENIED, DC.M13_M12_READ_TECHNICAL_FAILED if err == "R2"
                       else DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        exact = [r for r in history.records if isinstance(r, ApprovedSnapshotRecord)
                 and r.approved_snapshot_version == request.requested_approved_snapshot_version
                 and r.approved_by == caller.principal_id
                 and r.source_draft_pinned_ref == request.source_draft_pinned_ref
                 and r.html_integrity_hash == p.html_integrity_hash
                 and tuple(r.referenced_pinned_versions) == tuple(p.referenced_pinned_versions)
                 and (r.template_id, r.template_version, r.schema_version)
                 == (p.template_id, p.template_version, p.schema_version)]
        h_appr = "HA1" if not history.records else \
            "HA2" if len(exact) == 1 and len(history.records) == 1 else "HA3"
        stale = self._stale_for(ctx, request.source_draft_pinned_ref,
                                p.referenced_pinned_versions) if h_appr == "HA1" else None
        cell = classify_approval("DE1", h_appr,
                                 stale_axis(stale.stale_status) if stale else "SS3", "AA1")
        if cell.cell == "AP4a":
            return ApprovedSnapshotResponse(cell.outcome, SaveStatus.SAVED, exact[0], True)
        if cell.cell != "AP7":
            return ApprovedSnapshotResponse(cell.outcome, SaveStatus.NOT_ATTEMPTED,
                                            stale_projection=stale,
                                            error_codes=(cell.code,) if cell.code else (),
                                            diagnostics=(_diag(cell.code, cell.cell),)
                                            if cell.code else ())
        if ctx.execution_mode in READONLY_MODES:
            o = classify_wr_save(M13OperationKind.APPROVE_SNAPSHOT, "WA2",
                                 failure_kind="READONLY")
            return bad(O.SAVE_FAILED, o.code, SaveStatus.SAVE_FAILED)
        try:
            capable = self._guard.verify_approval_commit_guard_capable() is True
        except Exception:
            capable = False
        if not capable:
            o = classify_wr_save(M13OperationKind.APPROVE_SNAPSHOT, "WA1",
                                 failure_kind="COMMIT_GUARD_UNVERIFIABLE")
            return bad(O.APPROVAL_COMMIT_GUARD_UNVERIFIABLE, o.code)
        payload = ApprovedSnapshotSavePayload(
            WrRecordNamespace.APPROVAL_SNAPSHOT,
            request.requested_approved_snapshot_version, request.source_draft_pinned_ref,
            p.report_type, p.audience_view, p.trade_date, p.report_gate_status,
            p.template_id, p.template_version, p.schema_version,
            p.referenced_pinned_versions, AssetDeliveryMode.INLINE_ONLY, True,
            p.embedded_chart_manifest, p.html_integrity_hash, p.final_html_bytes,
            caller.principal_id, datetime.now(timezone.utc), StaleStatus.FRESH, True,
            ApprovalState.APPROVED_SNAPSHOT)
        digest = compute_content_digest(payload)
        try:
            guard = self._guard.save_approval_snapshot_atomic(
                m12_context=m12, source_draft_pinned_ref=request.source_draft_pinned_ref,
                payload=payload, content_digest=digest)
        except Exception:
            return bad(O.SAVE_FAILED, DC.M13_WR_SAVE_FAILED, SaveStatus.SAVE_FAILED)
        return self._finish_atomic_approval(payload, guard, digest, stale, bad)

    def _finish_atomic_approval(self, payload, guard, digest, stale, bad):
        O, receipt = ApprovalActionOutcome, getattr(guard, "save_receipt", None)
        if getattr(guard, "conflict_kind", None) is not None:
            o = classify_wr_save(M13OperationKind.APPROVE_SNAPSHOT, "WA3", h_store="HS1",
                                 k_ver="KV3", r_check="RC2", conflict_kind=guard.conflict_kind)
            return bad(O(o.outcome) if o.outcome in O.__members__ else O.SAVE_FAILED,
                       o.code, SaveStatus.SAVE_FAILED)
        kind, code = self._receipt_failure_kind(receipt)
        if kind:
            return bad(O.PERMISSION_DENIED if kind == "AUTH_GUARD" else O.SAVE_FAILED,
                       code, SaveStatus.SAVE_FAILED)
        if classify_receipt(receipt, digest, guard=guard,
                            namespace=WrRecordNamespace.APPROVAL_SNAPSHOT) == "RC2":
            return bad(O.SAVE_FAILED, DC.M13_WR_SAVE_FAILED, SaveStatus.SAVE_FAILED)
        ref = receipt.pinned_version_ref
        record = ApprovedSnapshotRecord(
            payload.wr_record_namespace, ref, payload.approved_snapshot_version,
            payload.source_draft_pinned_ref, payload.report_type, payload.audience_view,
            payload.trade_date, payload.report_gate_status, payload.template_id,
            payload.template_version, payload.schema_version,
            payload.referenced_pinned_versions, f"{ref}#rendered_html",
            payload.asset_delivery_mode, True, payload.embedded_chart_manifest,
            payload.html_integrity_hash, payload.approved_by, payload.approved_at,
            guard.wr_persisted_at, guard.wr_commit_seq, payload.stale_status_at_approval,
            True, ApprovalState.APPROVED_SNAPSHOT)
        return ApprovedSnapshotResponse(O.APPROVED_SNAPSHOT_CREATED, SaveStatus.SAVED,
                                        record, receipt.idempotent_reused, stale)

    def authorize_publish(self, request: PublishAuthorizationRequest
                          ) -> PublishAuthorizationResponse:
        ctx = request.context
        O = PublishActionOutcome
        bad = lambda o, c, s=SaveStatus.NOT_ATTEMPTED: PublishAuthorizationResponse(
            o, s, error_codes=(c,) if c else (),
            diagnostics=(_diag(c, o.value),) if c else ())
        f = _context_failure(ctx, M13OperationKind.PUBLISH_AUTHORIZATION,
                             request.operation_kind)
        if f or is_implicit_ref(request.approved_snapshot_pinned_ref) \
                or is_implicit_ref(request.requested_publish_version) \
                or not is_sha256(request.expected_html_integrity_hash):
            return bad(O.PUBLISH_DENIED, f.code if f else DC.M13_INVALID_REQUEST_OR_CONTEXT)
        m12 = self._m12_context(ctx, "M13 publish")
        meta, err = self._minimal(m12, WrRecordNamespace.APPROVAL_SNAPSHOT,
                                  request.approved_snapshot_pinned_ref)
        if err == "R2":
            return bad(O.PUBLISH_DENIED, DC.M13_M12_READ_TECHNICAL_FAILED)
        if meta is not None and meta.report_gate_status in BLOCKED_GATES:
            cell = classify_publish("SN3", "HP1", "RP1", "SS3")
            return bad(cell.outcome, cell.code)
        if meta is not None and meta.audience_view is AudienceView.INTERNAL_PREVIEW:
            cell = classify_publish("SN2", "HP1", "RP1", "SS3", sn2_code=DC.INTERNAL_PREVIEW)
            return bad(cell.outcome, cell.code)
        if meta is not None and meta.wr_record_namespace is WrRecordNamespace.REPORT_DRAFT:
            cell = classify_publish("SN2", "HP1", "RP1", "SS3", sn2_code=DC.UNAPPROVED_DRAFT)
            return bad(cell.outcome, cell.code)
        if err:
            return bad(O.PUBLISH_DENIED, DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        result, err = self._read_target(m12, WrRecordNamespace.APPROVAL_SNAPSHOT,
                                        request.approved_snapshot_pinned_ref, meta)
        if err == "R2":
            return bad(O.PUBLISH_DENIED, DC.M13_M12_READ_TECHNICAL_FAILED)
        p = result.payload_view if result else None
        binding = (p is not None and p.report_gate_status in VALID_GATES
                   and p.audience_view is AudienceView.CLIENT_FACING
                   and request.expected_report_type is p.report_type
                   and request.expected_audience_view is AudienceView.CLIENT_FACING
                   and request.expected_trade_date == p.trade_date
                   and request.expected_report_gate_status is p.report_gate_status
                   and (request.expected_template_id, request.expected_template_version,
                        request.expected_schema_version)
                   == (p.template_id, p.template_version, p.schema_version)
                   and tuple(request.expected_referenced_pinned_versions)
                   == tuple(p.referenced_pinned_versions)
                   and request.expected_asset_delivery_mode is AssetDeliveryMode.INLINE_ONLY
                   and p.asset_delivery_mode is AssetDeliveryMode.INLINE_ONLY
                   and request.expected_all_visible_content_inline_verified is True
                   and p.all_visible_content_inline_verified is True
                   and tuple(request.expected_embedded_chart_manifest)
                   == tuple(p.embedded_chart_manifest)
                   and request.expected_html_integrity_hash == p.html_integrity_hash
                   and inline_html_ok(p.approved_html_bytes, p.html_integrity_hash)
                   and inline_html_ok(request.actual_deliverable_html_bytes,
                                      p.html_integrity_hash)
                   and bytes(request.actual_deliverable_html_bytes) == bytes(p.approved_html_bytes))
        if not binding:
            cell = classify_publish("SN2", "HP1", "RP1", "SS3")
            return bad(cell.outcome, cell.code)
        history, err = self._history(
            m12, WrRecordNamespace.PUBLISH_AUTHORIZATION,
            request.approved_snapshot_pinned_ref,
            lambda: self._guard.query_snapshot_publish_history(
                m12_context=m12,
                approved_snapshot_pinned_ref=request.approved_snapshot_pinned_ref))
        if err:
            return bad(O.PUBLISH_DENIED, DC.M13_M12_READ_TECHNICAL_FAILED if err == "R2"
                       else DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE)
        order, _ = self._order(ctx, m12, p, request.approved_snapshot_pinned_ref)
        h_pub = "HP2" if history.records else "HP1"
        caller = _principal(ctx)
        authorized = (caller is not None and caller.open_m13_04_policy_frozen is True
                      and caller.publish_authorized is True)
        exact = [r for r in history.records if isinstance(r, PublishAuthorizationRecord)
                 and r.publish_version == request.requested_publish_version
                 and caller is not None and r.published_by == caller.principal_id
                 and r.approved_snapshot_pinned_ref == request.approved_snapshot_pinned_ref
                 and r.html_integrity_hash == p.html_integrity_hash]
        req = "RP3" if not authorized else \
            "RP2" if h_pub == "HP2" and len(exact) == 1 and len(history.records) == 1 else "RP1"
        stale = self._stale_for(ctx, request.approved_snapshot_pinned_ref,
                                p.referenced_pinned_versions) \
            if (order, h_pub, req) == ("SN1a", "HP1", "RP1") else None
        cell = classify_publish(order[:4], h_pub, req,
                                stale_axis(stale.stale_status) if stale else "SS3",
                                superseded=order == "SN1b_SUPERSEDED")
        if cell.cell == "PB7a":
            return PublishAuthorizationResponse(cell.outcome, SaveStatus.SAVED, exact[0], True)
        if cell.cell != "PB14":
            return PublishAuthorizationResponse(
                cell.outcome, SaveStatus.NOT_ATTEMPTED, stale_projection=stale,
                error_codes=(cell.code,) if cell.code else (),
                diagnostics=(_diag(cell.code, cell.cell),) if cell.code else ())
        if ctx.execution_mode in READONLY_MODES:
            return bad(O.SAVE_FAILED, DC.M12_READONLY_MODE_WRITE_DENIED, SaveStatus.SAVE_FAILED)
        try:
            capable = self._guard.verify_publish_commit_guard_capable() is True
        except Exception:
            capable = False
        if not capable:
            return bad(O.PUBLISH_COMMIT_GUARD_UNVERIFIABLE,
                       DC.PUBLISH_COMMIT_GUARD_UNVERIFIABLE)
        payload = PublishAuthorizationSavePayload(
            WrRecordNamespace.PUBLISH_AUTHORIZATION, request.requested_publish_version,
            request.approved_snapshot_pinned_ref, p.report_type, p.audience_view,
            p.trade_date, AssetDeliveryMode.INLINE_ONLY, True, p.html_integrity_hash,
            caller.principal_id, datetime.now(timezone.utc), PublishState.PUBLISHED,
            StaleStatus.FRESH)
        digest = compute_content_digest(payload)
        try:
            guard = self._guard.save_publish_authorization_atomic(
                m12_context=m12,
                approved_snapshot_pinned_ref=request.approved_snapshot_pinned_ref,
                dimension_key=(p.report_type, p.audience_view, p.trade_date),
                payload=payload, content_digest=digest)
        except Exception:
            return bad(O.SAVE_FAILED, DC.M13_WR_SAVE_FAILED, SaveStatus.SAVE_FAILED)
        receipt = getattr(guard, "save_receipt", None)
        if getattr(guard, "conflict_kind", None) is not None:
            o = classify_wr_save(M13OperationKind.PUBLISH_AUTHORIZATION, "WA3", h_store="HS1",
                                 k_ver="KV3", r_check="RC2", conflict_kind=guard.conflict_kind)
            return bad(O(o.outcome) if o.outcome in O.__members__ else O.SAVE_FAILED,
                       o.code, SaveStatus.SAVE_FAILED)
        kind, code = self._receipt_failure_kind(receipt)
        if kind:
            return bad(O.PERMISSION_DENIED if kind == "AUTH_GUARD" else O.SAVE_FAILED,
                       code, SaveStatus.SAVE_FAILED)
        if classify_receipt(receipt, digest, guard=guard,
                            namespace=WrRecordNamespace.PUBLISH_AUTHORIZATION) == "RC2":
            return bad(O.SAVE_FAILED, DC.M13_WR_SAVE_FAILED, SaveStatus.SAVE_FAILED)
        ref = receipt.pinned_version_ref
        record = PublishAuthorizationRecord(
            payload.wr_record_namespace, ref, payload.publish_version,
            payload.approved_snapshot_pinned_ref, f"{ref}#delivered_html",
            payload.report_type, payload.audience_view, payload.trade_date,
            payload.asset_delivery_mode, True, payload.html_integrity_hash,
            payload.published_by, payload.published_at, PublishState.PUBLISHED,
            StaleStatus.FRESH)
        return PublishAuthorizationResponse(O.PUBLISHED, SaveStatus.SAVED, record,
                                            receipt.idempotent_reused, stale)
