"""AlphaPilot Phase 1A M13 通用报告生成引擎（Contract v0.1，RS-06）。

依据 AP-PHASE1A-M13-CONTRACT-v0.1.md §1/§2.4/§3.2/§3.3/§4/§5.2/§7.2/
附表 A（核心 221 态 = A.1 62 + A.2 15 + A.3 138 + A.4 6，另 A.5 辅助
门控）与详细设计 v0.1 C1-C7。纯分类器 / 摘要 / 渲染 / 脱敏与
M13ReportService 同居一文件；服务层真正调用同一套纯逻辑，不维护第二套、
无测试专用旁路。唯一读写经注入的 M12 读口 / 交接协调器 / WR 写口 /
过时投影口 / WR 生效点守卫口（Protocol）；本文件零 SQL、零直连存储或
外部源、零重算重跑、零 latest、零 fallback/mock/默认值填充。首期仅
POST_MARKET_REVIEW 且强制绑定 M14 AP-R26。

OPEN 落点（全部 fail-closed 保留，不自裁关闭）：
- OPEN-M13-01：构造注入的 ApprovedSlotCriticalityPolicy 未冻结/缺槽位/
  字段非法 -> CRITICALITY_UNVERIFIED_OR_UNDECIDED -> A_BLK；本文件不含
  任何默认核心清单。
- OPEN-M13-02（联动 OPEN-M12-06）：过时唯一消费 M12_STALE_PROJECTION，
  规则未 FROZEN/端口缺失/绑定错配恒 STALE_CHECK_UNKNOWN，FRESH 不可达。
- OPEN-M13-03：非法 WITHHELD 任一槽位 A_BLK；核心合法 WITHHELD A_BLK
  （无受限消费凭证开关，H8 仅认 M12 交接裁定本身）。
- OPEN-M13-04：open_m13_04_policy_frozen 非 True 时内部视图/编辑/合格
  对象批准发布全拒；不自创主体（含 Owner）。CLIENT_FACING 生成/读取只
  核显式 can_generate/can_read_client_facing。
- OPEN-M13-05：模板只认构造注入的静态获准清单（空清单即 GA2 全拒）；
  CONTROLLED_LLM_SYNTHESIS 生成入口恒拒（摘要条件键仍按 §4.6 实现，
  供冻结后与金向量重算）。渲染器是确定性结构渲染，不冒充获准视觉版式。
- OPEN-M13-06：信念数值分键检出即 D2；不填 0/-2，不造每日强弱标签。
- OPEN-M13-07：不纳入龙虎榜槽位/章节（清单与模板均无默认）。
- OPEN-M13-08：44 诊断码按合同草案封闭集使用，不扩码、不改边界。
- OPEN-M13-09：单模块/盘前/延期类型 GA1 硬拒，AP-R26 绑定必填。
- OPEN-M13-10：AP-R26 artifact_kind、pinned_module_refs 字段格式、WR
  生效点/固化序/历史/最小元数据扩展、M13-DIGEST-v1 注册、内部视图
  WITHHELD 资格均未收口——见未定选择 3/4/8/9，未就绪即不可达。

合同未定/冲突选择（原文未给唯一定义处，fail-closed 并在此登记）：
1. 文件头争议：Contract 自标 DRAFT/NOT_FROZEN「不授权代码开发」，与
   Mira #15 7620007522 派单实现口径不一致；按派单实现，争议登记不自裁。
2. 服务构造面合同未定：M12 五端口、M12 VerifiedCallerPrincipal、静态
   获准模板清单、槽位清单、AP-R26 artifact_kind 均构造注入，缺失不
   造假实现——读端口/主体缺失按技术故障（生成 R2、辅助 REPORT_FAILED、
   批准发布 *_DENIED），模板/清单缺失按 GA2/A_BLK，过时口缺失折算
   STALE_CHECK_UNKNOWN，生效点口缺失按前置不可核验。M12 主体须与
   §2.2 绑定（REPORT_GENERATOR/仅 WR/M13 三 kind/三读类别/RS-05 域）
   及请求 execution_mode 一致，否则技术故障拒识；allowed_plan_ids
   §2.2 未列但 M12 CW 读口要求，须由受控入口配给，本文件不自授。
3. M14 AP-R26 载荷形状未冻结（OPEN-M13-10，B1 硬门）：
   AP_R26_PAYLOAD_SHAPE_FROZEN=False 为结构性常量，无构造器/载荷/
   运行环境注入开关；生成链在根绑定+交接核验后、解释
   pinned_module_refs/report_sections/探针/0 Live 固定投影前恒
   BLOCKED_OR_INCOMPLETE。解冻只能 Owner 冻结形状后改代码常量。
   下述形状仅登记解冻后的待核口径、未冻结前绝不被解释消费：
   pinned_module_refs（逐条 slot_id/target_scope_key/subject_ref/
   scope_version/pinned_version_ref 或 not_provided=True/
   expected_content_digest/producer_module/artifact_kind；已钉死
   槽位三项范围必填非空且与 descriptor 精确全等，B2）、
   live_snapshot、report_sections、disclosures、必填声明的
   raw_t3_symbol_probes/raw_t3_marker_probes（显式空元组才算全量
   为空，B3）等。注：冻结 M12 AssetDescriptor 无 target_scope_key
   字段（Contract L639 与 M12 形状冲突），比对以 getattr 缺失=None
   fail-closed，待 OPEN-M13-10 收口字段后才可全等。纯分类器/摘要/
   渲染保留；报告区块只透传上游已固化结构，不发明业务数值。
4. 0 Live 固定投影（AP_R26_FIXED_PROJECTION）范围证明字段未冻结：
   同受 B1 硬门阻断、未冻结前不解释；解冻后待核口径为显式
   full_market_unfiltered_scope_verified=True 且三过滤均
   None、身份/日期/口径/cutoff/版本齐全，缺一 R3/R4。M12 截面路径
   走 read_formal_history_snapshot + verify_rs05_handover_edge（三
   过滤 None），交接 REJECT 归 R4、PROPAGATE_FAILED 归 R2。
5. 交接拒识分流：HANDOVER_REJECT_BLOCKED 原因码命中来源/主体/类别/
   方案/回显/因果集（SOURCE_REJECTION_REASON_CODES）归 R4；其余按
   槽位状态入 C3（非法 WITHHELD 以 M12 码含 ILLEGAL 或状态×资格
   非法组合判定，见 is_illegal_withheld；S4 范围冲突认交接码含
   SCOPE_CONFLICT）。根 AP-R26 交接（M1）：
   HANDOVER_PROPAGATE_FAILED 归 REPORT_FAILED
   （M13_CORE_SLOT_UPSTREAM_FAILED，Contract L642 核心 FAILED
   P1 口径）；HANDOVER_REJECT_BLOCKED 及余非 ALLOW_DEFINITIVE/
   OBSERVE/NE 一律 R4 阻断。
6. A_src 细节：无核心槽位（清单为空/全非核心）A_BLK；VERIFIED_ZERO_
   LIVE 与 LIVE_SNAPSHOT_UNKNOWN 恒最高 A_PART；核心 UNKNOWN 未触
   WITHHELD 按 R-c7 入 A_PART；状态/裁定形状不可判 A_BLK。P3 的
   「无可独立交付主内容」由 AP-R26 显式布尔
   has_independent_effective_content 声明，缺失按 False 从严。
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
   未注册时 M12 写口自返 M12_DIGEST_VERIFIER_UNFROZEN，本文件只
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
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    DependencyHandoverVerdict,
    ExecutionContext,
    ExecutionMode,
    FormalHistorySnapshotRequest,
    HandoverBindingExpectation,
    HandoverEdgeKind,
    M12AssetWritePort,
    M12FormalHistoryReadPort,
    M12HandoverCoordinatorPort,
    M12PinnedAssetReadPort,
    OperationChannel,
    OptionalEdgeFailPolicy,
    PinnedAssetReadRequest,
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

DC = M13DiagnosticCode
# B1（OPEN-M13-10）：AP-R26 载荷形状/report_sections/探针/0 Live 固定
# 投影字段未冻结。结构性硬门常量，无构造器/载荷/运行环境注入开关；
# 只能 Owner 冻结形状后改本行代码解冻，绝不运行时置位。
AP_R26_PAYLOAD_SHAPE_FROZEN = False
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
    """WITHHELD 仅 UNKNOWN/BLOCKED 类合法（M12 C3）；M12 明示 ILLEGAL 优先。"""
    if any("ILLEGAL" in c and "WITHHELD" in c for c in reason_codes):
        return True
    return (eligibility is PublishEligibility.WITHHELD
            and status not in (ArtifactStatus.UNKNOWN, ArtifactStatus.BLOCKED))


def classify_source_state(records: tuple[SlotVerificationRecord, ...],
                          live: ZeroLiveVerificationStatus, *,
                          has_independent_effective_content: bool) -> str:
    """C3 P1-P5：A_FAIL > A_BLK > A_ALL_NE > A_PART > A_FULL。"""
    core = [r for r in records if r.slot_criticality is SlotCriticality.REQUIRED_CORE]
    if any(r.upstream_artifact_status is ArtifactStatus.FAILED
           or r.handover_edge_verdict is DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED
           or r.verification_verdict is SlotVerificationVerdict.FAILED_CORE_UPSTREAM
           for r in core):
        return "A_FAIL"
    if (live in (ZeroLiveVerificationStatus.REJECTED_INVALID,
                 ZeroLiveVerificationStatus.READ_FAILED)
            or not core
            or any(r.slot_criticality is SlotCriticality.CRITICALITY_UNVERIFIED_OR_UNDECIDED
                   or r.handover_illegal_withheld for r in records)):
        return "A_BLK"
    for r in core:
        if (r.is_not_provided_in_ap_r26 or r.requested_ref is None
                or r.upstream_artifact_status is ArtifactStatus.BLOCKED
                or r.upstream_publish_eligibility in
                (PublishEligibility.WITHHELD, PublishEligibility.NOT_PUBLISHED, None)
                or r.handover_edge_verdict is
                DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED
                or any("SCOPE_CONFLICT" in c for c in r.handover_reason_codes)
                or r.upstream_artifact_status is None
                or r.handover_edge_verdict is None):
            return "A_BLK"
    if (all(r.upstream_artifact_status is ArtifactStatus.NOT_EVALUABLE for r in core)
            and has_independent_effective_content is not True):
        return "A_ALL_NE"
    if live in (ZeroLiveVerificationStatus.VERIFIED_ZERO_LIVE,
                ZeroLiveVerificationStatus.LIVE_SNAPSHOT_UNKNOWN):
        return "A_PART"
    for r in records:
        if (r.is_not_provided_in_ap_r26 or r.is_saved_failed_audit_only
                or r.handover_coexisting_ne_present
                or r.upstream_artifact_status is not ArtifactStatus.COMPLETE
                or r.handover_edge_verdict is not
                DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE):
            return "A_PART"
    return "A_FULL"


def classify_zero_live(*, technical_failed: bool, shape_ok: bool, binding_ok: bool,
                       read_status: ArtifactStatus | None,
                       is_verified_legal_empty: Any) -> ZeroLiveVerificationStatus:
    """C2 严格四分 + 技术先行（范围/身份/日期/版本由调用方核入两布尔）。"""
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
                or p.allowed_artifact_kinds_by_module.get("M13") != frozenset(
                    NAMESPACE_KIND.values())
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
                     trade_date=None):
        if self._handover is None:
            return None
        try:
            edge = self._handover.verify_pinned_handover_edge(PinnedHandoverVerifyRequest(
                m12, OperationChannel.VERIFY_HANDOVER, "M13",
                HandoverEdgeKind.REQUIRED if required else HandoverEdgeKind.OPTIONAL,
                None if required else OptionalEdgeFailPolicy.PROPAGATE_READ_FAIL,
                ref, result, HandoverBindingExpectation(
                    category, authority, producer, kind,
                    plan[0] if plan else None, plan[1] if plan else None,
                    trade_date, subject, scope_version)))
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
        explicit = request.explicit_pinned_refs or ()
        if f is None and (any(is_implicit_ref(r) for r in refs)
                          or any(is_blank(s) or is_implicit_ref(r) for s, r in explicit)
                          or len({s for s, _ in explicit}) != len(explicit)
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
        if err == "R3" or not isinstance(root.payload_view, Mapping):
            return diagnostic(blocked, _Failure(
                DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE, "根非可信读/形状未冻结"))
        d = root.descriptor
        if (root.pinned_version_ref != request.pinned_result_set_ref
                or d.pinned_version_ref != request.pinned_result_set_ref
                or d.asset_category is not AssetCategory.APPLICATION_WORKSHOP
                or d.authority_class is not AuthorityClass.WORKSHOP_APPLICATION_STUDY
                or d.scope_tag != "DEFAULT_POST_MARKET_RECIPE" or d.producer_module != "M14"
                or d.artifact_kind != self._ap_r26_kind
                or (d.plan_id, d.plan_version) != plan or d.trade_date != ctx.trade_date
                or d.read_semantics != READ_SEMANTICS_PHASE1A or not is_aware(d.cutoff_at)
                or d.cutoff_at > ctx.cutoff_at or not is_sha256(d.content_digest)):
            return diagnostic(blocked, _Failure(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                                                "根全量绑定错配"))
        edge = self._verify_edge(m12, request.pinned_result_set_ref, root,
                                 AssetCategory.APPLICATION_WORKSHOP,
                                 AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
                                 self._ap_r26_kind, required=True, plan=plan,
                                 trade_date=ctx.trade_date)
        if edge is None:
            return diagnostic(ReportGateStatus.REPORT_FAILED,
                              _Failure(DC.M13_M12_READ_TECHNICAL_FAILED, "根交接核验故障"))
        outcome = root_handover_outcome(edge.verdict)
        if outcome is not None:
            return diagnostic(outcome[0], _Failure(outcome[1], "根交接被拒/上游失败"))
        if not AP_R26_PAYLOAD_SHAPE_FROZEN:
            # B1 硬门：根绑定+交接已核验，但 AP-R26 载荷形状/
            # report_sections/探针/0 Live 固定投影字段为实现自定、
            # OPEN-M13-10 未冻结——解释任一自定字段前结构性阻断。
            return diagnostic(blocked, _Failure(
                DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE,
                "AP-R26 载荷形状未冻结（OPEN-M13-10）"))
        return self._generate_c2_c6(request, template, m12, root, diagnostic)

    def _live_verification(self, ctx, m12, payload: Mapping):
        """回 (ZeroLiveSnapshotVerification, live_ids, error_class)。"""
        anchor = payload.get("live_snapshot")
        missing = ZeroLiveSnapshotVerification(
            ZeroLiveVerificationStatus.REJECTED_INVALID, None, None, None, False, None,
            None, ZeroLiveSourceKind.MISSING_ANCHOR)
        if not isinstance(anchor, Mapping):
            return missing, (), None  # 缺锚入 C3 A_BLK
        try:
            kind = ZeroLiveSourceKind(anchor.get("source_kind"))
        except (ValueError, TypeError):
            return missing, (), "R3"
        version = anchor.get("snapshot_version")
        if kind is ZeroLiveSourceKind.MISSING_ANCHOR:
            return missing, (), None
        if is_implicit_ref(version):
            return missing, (), "R3"
        if kind is ZeroLiveSourceKind.AP_R26_FIXED_PROJECTION:
            shape = anchor.get("full_market_unfiltered_scope_verified") is True
            binding = (shape and anchor.get("snapshot_domain")
                       == SnapshotDomain.REGISTRY_LIVE_IDENTITY.value
                       and all(anchor.get(k) is None for k in
                               ("mainline_id_filter", "root_id_filter", "domain_filter"))
                       and anchor.get("trade_date") == ctx.trade_date
                       and anchor.get("read_semantics") == READ_SEMANTICS_PHASE1A
                       and is_aware(anchor.get("cutoff_at"))
                       and anchor["cutoff_at"] <= ctx.cutoff_at
                       and anchor.get("echoed_snapshot_version") == version)
            status = anchor.get("read_status")
            legal = anchor.get("is_verified_legal_empty")
            result = classify_zero_live(technical_failed=False, shape_ok=shape,
                                        binding_ok=bool(binding), read_status=status,
                                        is_verified_legal_empty=legal)
            ids = tuple(anchor.get("live_mainline_ids") or ())
            err = None if result is not ZeroLiveVerificationStatus.REJECTED_INVALID \
                else ("R3" if not shape else "R4")
            return ZeroLiveSnapshotVerification(
                result, version, anchor.get("echoed_snapshot_version"),
                SnapshotDomain.REGISTRY_LIVE_IDENTITY, bool(binding), status, legal,
                kind), ids, err
        if self._history is None or self._handover is None:
            return missing, (), "R2"
        try:
            env = self._history.read_formal_history_snapshot(FormalHistorySnapshotRequest(
                m12, OperationChannel.READ_RS05_SNAPSHOT,
                SnapshotDomain.REGISTRY_LIVE_IDENTITY, version, ctx.trade_date))
            if env is None or env.read_status is ArtifactStatus.FAILED:
                return missing, (), "R2"
            edge = self._handover.verify_rs05_handover_edge(Rs05HandoverVerifyRequest(
                m12, OperationChannel.VERIFY_HANDOVER, "M13", HandoverEdgeKind.REQUIRED,
                None, Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT,
                Rs05SnapshotExpectation(SnapshotDomain.REGISTRY_LIVE_IDENTITY, version,
                                        ctx.trade_date), env))
        except Exception:
            return missing, (), "R2"
        if edge is None or edge.verdict is DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED:
            return missing, (), "R2"
        binding = (edge.verdict is not DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED
                   and env.snapshot_domain is SnapshotDomain.REGISTRY_LIVE_IDENTITY
                   and env.trade_date == ctx.trade_date
                   and env.read_semantics == READ_SEMANTICS_PHASE1A
                   and is_aware(env.cutoff_at) and env.cutoff_at <= ctx.cutoff_at
                   and env.echoed_snapshot_version == version)
        result = classify_zero_live(technical_failed=False, shape_ok=True,
                                    binding_ok=bool(binding), read_status=env.read_status,
                                    is_verified_legal_empty=env.is_verified_legal_empty)
        ids = tuple(r.get("mainline_id") if isinstance(r, Mapping)
                    else getattr(r, "mainline_id", None) for r in env.records)
        err = None if result is not ZeroLiveVerificationStatus.REJECTED_INVALID else "R4"
        return ZeroLiveSnapshotVerification(
            result, version, env.echoed_snapshot_version, env.snapshot_domain,
            bool(binding), env.read_status, env.is_verified_legal_empty, kind), \
            tuple(i for i in ids if i), err

    def _generate_c2_c6(self, request, template, m12, root, diagnostic):
        ctx, payload = request.context, root.payload_view
        blocked, failed = ReportGateStatus.BLOCKED_OR_INCOMPLETE, ReportGateStatus.REPORT_FAILED
        declared = payload.get("pinned_module_refs")
        if not isinstance(declared, (list, tuple)) or any(
                not isinstance(e, Mapping) or is_blank(e.get("slot_id"))
                or is_blank(e.get("target_scope_key")) for e in declared):
            return diagnostic(blocked, _Failure(
                DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE, "pinned_module_refs 未冻结形状"))
        keys = [(e["slot_id"], e["target_scope_key"]) for e in declared]
        explicit = dict(request.explicit_pinned_refs or ())
        if len(set(keys)) != len(keys) or any(
                ref not in {e.get("pinned_version_ref") for e in declared
                            if e["slot_id"] == slot} for slot, ref in explicit.items()):
            return diagnostic(blocked, _Failure(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                                                "清单重复或 explicit 冲突"))
        live, live_ids, live_err = self._live_verification(ctx, m12, payload)
        errors: dict[str, _Failure] = {}
        if live_err:
            errors[live_err] = _Failure(
                DC.M13_M12_READ_TECHNICAL_FAILED if live_err == "R2" else
                DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE if live_err == "R3"
                else DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH, "0 Live 截面核验")
        entries = {e.slot_id: e for e in self._policy.entries}
        if len(entries) != len(self._policy.entries):
            entries = {}
        records: list[SlotVerificationRecord] = []
        anchors = [PinnedRefDigestAnchor("M14_AP_R26_ROOT", "MARKET_WIDE",
                                         request.pinned_result_set_ref,
                                         root.descriptor.content_digest)]
        seen_slots = set()
        for e in declared:
            slot, scope = e["slot_id"], e["target_scope_key"]
            seen_slots.add(slot)
            entry = entries.get(slot)
            crit = slot_criticality_for(entry, live.status,
                                        policy_frozen=self._policy.is_frozen)
            base = dict(slot_id=slot, target_scope_key=scope, slot_criticality=crit)
            if entry is not None and entry.scope_cardinality == "MARKET_WIDE" \
                    and scope != "MARKET_WIDE":
                errors.setdefault("R4", _Failure(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                                                 "基数错配"))
            if entry is not None and entry.scope_cardinality == "PER_LIVE_MAINLINE" \
                    and live.status is ZeroLiveVerificationStatus.VERIFIED_HAS_LIVE \
                    and scope not in live_ids:
                errors.setdefault("R4", _Failure(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                                                 "非在位主线对象"))
            if e.get("not_provided") is True or e.get("pinned_version_ref") is None:
                records.append(SlotVerificationRecord(
                    **base, requested_ref=None, echoed_ref=None, ap_r26_expected_digest=None,
                    asset_category=None, authority_class=None, producer_module=None,
                    artifact_kind=None, read_status=None, save_status=None,
                    upstream_artifact_status=None, upstream_publish_eligibility=None,
                    upstream_content_digest=None, handover_edge_verdict=None,
                    handover_illegal_withheld=False, is_not_provided_in_ap_r26=True,
                    verification_verdict=SlotVerificationVerdict.NOT_PROVIDED_NON_CORE
                    if crit is SlotCriticality.NON_CORE_OPTIONAL
                    else SlotVerificationVerdict.BLOCKED_CORE_NOT_PROVIDED_OR_ABSENT))
                continue
            ref, producer = e.get("pinned_version_ref"), \
                (entry.producer_module if entry else e.get("producer_module"))
            kind = entry.artifact_kind if entry else e.get("artifact_kind")
            scope_declared = declared_slot_scope(e)
            if is_implicit_ref(ref) or is_blank(producer) or is_blank(kind) \
                    or scope_declared is None \
                    or not is_sha256(e.get("expected_content_digest")):
                errors.setdefault("R3", _Failure(
                    DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE, f"槽位 {slot} 声明非法"))
                continue
            result, err = self._read_pinned(
                m12, ref, AssetCategory.CORE_AUTHORITATIVE,
                AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, producer, kind)
            if err:
                errors.setdefault(err, _Failure(
                    DC.M13_M12_READ_TECHNICAL_FAILED if err == "R2"
                    else DC.M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE, f"槽位 {slot}"))
                continue
            d = result.descriptor
            if (result.pinned_version_ref != ref or d.pinned_version_ref != ref
                    or d.content_digest != e["expected_content_digest"]
                    or d.asset_category is not AssetCategory.CORE_AUTHORITATIVE
                    or d.authority_class is not AuthorityClass.CORE_AUTHORITATIVE_RESEARCH
                    or d.producer_module != producer or d.artifact_kind != kind
                    or d.trade_date != ctx.trade_date
                    or d.read_semantics != READ_SEMANTICS_PHASE1A
                    or not is_aware(d.cutoff_at) or d.cutoff_at > ctx.cutoff_at
                    or not slot_scope_binding_ok(
                        scope_declared,
                        (d.subject_ref, getattr(d, "target_scope_key", None),
                         d.scope_version))):
                errors.setdefault("R4", _Failure(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                                                 f"槽位 {slot} ref+digest+范围"))
                continue
            edge = self._verify_edge(
                m12, ref, result, AssetCategory.CORE_AUTHORITATIVE,
                AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, producer, kind,
                required=crit is not SlotCriticality.NON_CORE_OPTIONAL,
                subject=e["subject_ref"], scope_version=e["scope_version"],
                trade_date=ctx.trade_date)
            if edge is None:
                errors.setdefault("R2", _Failure(DC.M13_M12_READ_TECHNICAL_FAILED,
                                                 f"槽位 {slot} 交接故障"))
                continue
            if edge.verdict is DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED \
                    and set(edge.reason_codes) & SOURCE_REJECTION_REASON_CODES:
                errors.setdefault("R4", _Failure(DC.M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH,
                                                 f"槽位 {slot} 交接来源拒识"))
                continue
            status, elig = result.artifact_status or d.artifact_status, result.publish_eligibility
            illegal = is_illegal_withheld(status, elig, tuple(edge.reason_codes))
            audit_only = (crit is SlotCriticality.NON_CORE_OPTIONAL
                          and status is ArtifactStatus.FAILED)
            records.append(SlotVerificationRecord(
                **base, requested_ref=ref, echoed_ref=result.pinned_version_ref,
                ap_r26_expected_digest=e["expected_content_digest"],
                asset_category=d.asset_category, authority_class=d.authority_class,
                producer_module=d.producer_module, artifact_kind=d.artifact_kind,
                read_status=result.read_status, save_status=result.save_status,
                upstream_artifact_status=status, upstream_publish_eligibility=elig,
                upstream_content_digest=d.content_digest, handover_edge_verdict=edge.verdict,
                handover_illegal_withheld=illegal, is_not_provided_in_ap_r26=False,
                verification_verdict=SlotVerificationVerdict.VERIFIED_OK,
                handover_reason_codes=tuple(edge.reason_codes),
                handover_coexisting_ne_present=edge.coexisting_ne_present is True,
                is_saved_failed_audit_only=audit_only))
            anchors.append(PinnedRefDigestAnchor(slot, scope, ref, d.content_digest))
        for slot, entry in entries.items():
            declared_scopes = {s for sl, s in keys if sl == slot}
            absent = []
            if slot not in seen_slots:
                absent = ["MARKET_WIDE"]
            elif entry.scope_cardinality == "PER_LIVE_MAINLINE" \
                    and live.status is ZeroLiveVerificationStatus.VERIFIED_HAS_LIVE:
                absent = [i for i in live_ids if i not in declared_scopes]
            for scope in absent:
                crit = slot_criticality_for(entry, live.status,
                                            policy_frozen=self._policy.is_frozen)
                records.append(SlotVerificationRecord(
                    slot, scope, crit, None, None, None, None, None, None, None, None,
                    None, None, None, None, None, False, True,
                    SlotVerificationVerdict.BLOCKED_CORE_NOT_PROVIDED_OR_ABSENT))
        r_read = classify_read_state(technical_failed="R2" in errors, bad_shape="R3" in errors,
                                     binding_mismatch="R4" in errors)
        if r_read != "R1":
            cell = classify_generation(r_read, "A_FULL", "D1")
            return diagnostic(cell.outcome, errors[r_read])
        a_src = classify_source_state(
            tuple(records), live.status,
            has_independent_effective_content=payload.get(
                "has_independent_effective_content") is True)
        if a_src in ("A_FAIL", "A_BLK", "A_ALL_NE"):
            cell = classify_generation("R1", a_src, "D1")
            code = cell.code
            if a_src == "A_BLK" and any(
                    r.slot_criticality is SlotCriticality.CRITICALITY_UNVERIFIED_OR_UNDECIDED
                    for r in records):
                code = DC.M13_CRITICALITY_UNVERIFIED_OR_UNDECIDED
            return diagnostic(cell.outcome, _Failure(code, f"C3 {a_src}"))
        probes = declared_t3_probes(payload)
        if probes is None:
            # B3：探针两键缺失/未声明绝不默认空跳过脱敏（B1 硬门
            # 解冻后生效；显式空元组才算已声明全量为空）。
            return diagnostic(failed, _Failure(DC.CLIENT_REDACTION_LEAK_DETECTED,
                                               "raw T3 探针未声明"))
        sections, disclosures = payload.get("report_sections"), payload.get("disclosures")
        if not isinstance(sections, (list, tuple)) or not sections or any(
                not isinstance(b, ReportSectionBlock) for b in sections) \
                or not isinstance(disclosures, (list, tuple)) or any(
                    not isinstance(x, DisclosureItem) for x in disclosures):
            return diagnostic(failed, _Failure(DC.NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE,
                                               "上游固化区块缺失（OPEN-M13-10）"))
        disclosures = list(disclosures)
        live_code = {ZeroLiveVerificationStatus.VERIFIED_ZERO_LIVE: "VERIFIED_ZERO_LIVE",
                     ZeroLiveVerificationStatus.LIVE_SNAPSHOT_UNKNOWN:
                     "LIVE_SNAPSHOT_UNKNOWN"}.get(live.status)
        if live_code and live_code not in {x.disclosure_code for x in disclosures}:
            disclosures.append(DisclosureItem(
                live_code, DisclosureTier.T1_BODY_CRITICAL, "M12_RS05_LIVE_SNAPSHOT",
                "REGISTRY_LIVE_IDENTITY",
                "经核验全市场 0 条正式在位主线" if live_code == "VERIFIED_ZERO_LIVE"
                else "正式在位主线截面不可核验（R-c7）", (request.pinned_result_set_ref,)))
        model = project_audience(ReportDocumentModel(
            ReportType.POST_MARKET_REVIEW, request.audience_view, ctx.trade_date,
            ctx.cutoff_at, READ_SEMANTICS_PHASE1A, tuple(sections),
            tuple(payload.get("t3_suppression_manifest") or ()),
            tuple(payload.get("internal_only_audit_sections") or ()),
            GenerationMode.DETERMINISTIC_TEMPLATE, None, None, tuple(disclosures)))
        rendered = render_report(model, template, probes)
        cell = classify_generation("R1", a_src, rendered.d_rend)
        if rendered.artifact is None:
            return diagnostic(cell.outcome, _Failure(rendered.code or cell.code,
                                                     rendered.message))
        return self._finish_draft(request, template, m12, model, rendered.artifact,
                                  cell.outcome, tuple(anchors), diagnostic)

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

    def _save_draft(self, ctx, m12, p: ReportDraftSavePayload, entry):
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
                eligibility, p, (), p.referenced_pinned_versions, (),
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
                      diagnostic):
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
            ctx, m12, p, M13OperationKind.GENERATE_REPORT)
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
