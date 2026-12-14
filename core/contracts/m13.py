"""AlphaPilot Phase 1A M13 public contracts (Contract v0.1).

来源: AP-PHASE1A-M13-CONTRACT-v0.1.md (1981 行,
SHA-256 c947647aff9d6007241b819115ec312fc8b09088684a7a0ef2f5cc016ef4f2b5)
§2.1 / §2.2 / §2.3 / §2.5 / §3.1 的全部 python 代码块原文抽取; 上游设计
AP-PHASE1A-M13-DETAILED-DESIGN-v0.1.md (709 行,
SHA-256 64f1c807f8e6b694efc64047e6cc69d3ef3206d61e0c5a854cd90de6562d3e98)。

DRAFT 争议登记: Contract 文件头自标 `DRAFT / NOT_FROZEN` (初稿, 不授权代码
开发、不授权建库或编写模板代码、不授权发布报告、不授权修改任何已冻结文件),
与 Mira #15 comment 7620007522 派 Julia 实现 M13 (基线 main c4b58e61) 的
派单口径不一致; 本文件按派单抽取, 争议如实登记于此并在交付报告中呈报,
不由本文件自行裁定冻结状态。

抽取口径: 类/字段/枚举值/默认值/常量/import/docstring/注释与合同代码块
逐字一致, 代码块顺序与合同原文一致, 仅新增本文件头与节分隔注释。原文
§2.1 代码块首行即 `from __future__ import annotations`, 故 §2.3 前向引用
§3.1 的 EmbeddedChartEntry、§2.5 Protocol 引用 §3.1 输出 DTO 均无需
重排即可运行; 未改动任何字段, 未自造任何类。原文跨模块引用
(core.contracts.m01 Diagnostic; m05 ArtifactStatus/PublishEligibility/
SaveStatus; m12 十七个名字) 已逐一核实仓内真实存在, 无缺失名字。
AST 零差异由 verify_m13_ast.py 独立核验 (每类及全部顶层节点 dump 对比)。

Immutable DTOs, closed enums and Protocol boundaries only.
No SQL, no fallback, no mock behavior.
"""


# --- §2.1 统一状态与领域枚举封闭集 (Contract L59-L412) ---

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Mapping, Protocol

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,      # 统一六态全序: FAILED(6) > BLOCKED(5) > UNKNOWN(4) > NOT_EVALUABLE(3) > PARTIAL(2) > COMPLETE(1)
    PublishEligibility,  # PUBLISHABLE / PUBLISHABLE_WITH_LIMITS / WITHHELD / NOT_PUBLISHED
    SaveStatus,          # SAVED / SAVE_FAILED / NOT_ATTEMPTED
)
from core.contracts.m12 import (
    AssetCategory,
    AuthorityClass,
    CallerKind,
    DependencyHandoverVerdict,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    FormalHistorySnapshotEnvelope,
    HandoverEdgeRecord,
    M12AssetWritePort,
    M12FormalHistoryReadPort,
    M12HandoverCoordinatorPort,
    M12PinnedAssetReadPort,
    PinnedAssetReadResult,
    SaveHandoverReceipt,
    SnapshotDomain,
    WritePortKind,
)

CONTRACT_VERSION_M13 = "M13-v0.1"
DIGEST_SCHEMA_VERSION_M13 = "M13-DIGEST-v1"
HTML_INTEGRITY_HASH_ALG_M13 = "HTML-BYTE-SHA256-v1"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
STALE_PROJECTION_PROVIDER_M12 = "M12_STALE_PROJECTION"
SNAPSHOT_ORDER_PROJECTION_PROVIDER_M12 = "M12_WR_SNAPSHOT_ORDER_PROJECTION"

FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset({
    "latest", "current", "newest", "head", "default", "*",
})

# M13 经 M12 WR 写入时的三类互斥 artifact_kind（100% 对齐 M12 IdempotencyKey 四元组）
M13_WR_ARTIFACT_KIND_DRAFT = "M13_REPORT_DRAFT"
M13_WR_ARTIFACT_KIND_APPROVAL = "M13_APPROVAL_SNAPSHOT"
M13_WR_ARTIFACT_KIND_PUBLISH = "M13_PUBLISH_AUTHORIZATION"

# 首期禁入的盘前/延期策略/未裁龙虎榜标识（用于入口与装配守卫）
FORBIDDEN_PHASE1A_REPORT_TYPES: frozenset[str] = frozenset({
    "PRE_MARKET_BRIEFING",
    "AP_R44_WEAK_TO_STRONG",
    "AP_R45_ONE_TO_TWO",
    "AP_R46_POOL_COMPARISON",
    "SINGLE_MODULE_STANDALONE",  # OPEN-M13-09 裁定前禁止开放
})


class ReportType(str, Enum):
    """Phase 1A 唯一获准落地报告类型封闭集"""
    POST_MARKET_REVIEW = "POST_MARKET_REVIEW"


class AudienceView(str, Enum):
    """受众呈现视图封闭集"""
    CLIENT_FACING = "CLIENT_FACING"        # 面向客户正式视图（首批必需，执行 AP-R30 + R-a6 脱敏过滤）
    INTERNAL_PREVIEW = "INTERNAL_PREVIEW"  # 内部复核视图（仅限获准内部主体，永久禁止批准与对外发布）


class ReportGateStatus(str, Enum):
    """报告准入与生成状态域（对齐 M02 L7 语义；独立触发时严格四态，未触发为 N/A）"""
    NA = "N/A"
    GENERATED = "GENERATED"
    PARTIAL_WITH_DISCLOSURE = "PARTIAL_WITH_DISCLOSURE"
    BLOCKED_OR_INCOMPLETE = "BLOCKED_OR_INCOMPLETE"
    REPORT_FAILED = "REPORT_FAILED"


class ApprovalState(str, Enum):
    """批准快照正交持久化事实域（严禁硬编码七态状态机）"""
    NOT_APPROVED = "NOT_APPROVED"
    APPROVED_SNAPSHOT = "APPROVED_SNAPSHOT"


class PublishState(str, Enum):
    """发布授权正交持久化事实域（严禁硬编码七态状态机）"""
    NOT_PUBLISHED = "NOT_PUBLISHED"
    PUBLISHED = "PUBLISHED"


class StaleStatus(str, Enum):
    """过时状态域（唯一源自 M12 只读过时投影 M12_STALE_PROJECTION，M13 绝不自裁 FRESH）"""
    FRESH = "FRESH"
    STALE_UPSTREAM_SUPERSEDED = "STALE_UPSTREAM_SUPERSEDED"
    STALE_CHECK_UNKNOWN = "STALE_CHECK_UNKNOWN"


class SlotCriticality(str, Enum):
    """消费槽位核心属性（唯一由经 Owner 冻结的静态准入清单 OPEN-M13-01 判定，严禁请求/AP-R26 自声明）"""
    REQUIRED_CORE = "REQUIRED_CORE"
    NON_CORE_OPTIONAL = "NON_CORE_OPTIONAL"
    CRITICALITY_UNVERIFIED_OR_UNDECIDED = "CRITICALITY_UNVERIFIED_OR_UNDECIDED"


class ZeroLiveVerificationStatus(str, Enum):
    """C2 对 AP-R26 锚定 RS-05 全市场全量正式在位主线截面的互斥判定态"""
    VERIFIED_ZERO_LIVE = "VERIFIED_ZERO_LIVE"        # 全市场全量范围核验通过且 COMPLETE ∧ is_verified_legal_empty == True
    VERIFIED_HAS_LIVE = "VERIFIED_HAS_LIVE"          # 全市场全量范围核验通过且 COMPLETE ∧ is_verified_legal_empty == False
    LIVE_SNAPSHOT_UNKNOWN = "LIVE_SNAPSHOT_UNKNOWN"  # 全市场全量范围核验通过且 UNKNOWN ∧ is_verified_legal_empty is None
    REJECTED_INVALID = "REJECTED_INVALID"            # 其余非法形态/范围不可证/范围错配/缺锚/绑定错配
    READ_FAILED = "READ_FAILED"                      # 读口抛异常/空回执/read_status == FAILED


class ZeroLiveSourceKind(str, Enum):
    """C2 核验 0 Live 正式截面的合法来源封闭集（三值封闭，严禁表外自由字符串；非法值归入既有 R3 → BLOCKED_OR_INCOMPLETE）"""
    M12_RS05_LIVE_SNAPSHOT = "M12_RS05_LIVE_SNAPSHOT"
    AP_R26_FIXED_PROJECTION = "AP_R26_FIXED_PROJECTION"
    MISSING_ANCHOR = "MISSING_ANCHOR"


class SectionDomain(str, Enum):
    """AP-R28 盘后复盘报告六大内容域封闭集（六域封闭，严禁表外自由字符串；非法值归入既有 D3 → REPORT_FAILED / WA1 写前拦截）"""
    MARKET_OVERVIEW = "MARKET_OVERVIEW"
    MAINLINE_REVIEW = "MAINLINE_REVIEW"
    CYCLE_REVIEW = "CYCLE_REVIEW"
    LEADER_AND_POOL = "LEADER_AND_POOL"
    CROSS_LAYER_SYNTHESIS = "CROSS_LAYER_SYNTHESIS"
    DATA_QUALITY_AND_LIMITS = "DATA_QUALITY_AND_LIMITS"


class EpistemicLayer(str, Enum):
    """AP-R24 证据层与信念层物理分列枚举"""
    EVIDENCE_LAYER = "EVIDENCE_LAYER"
    BELIEF_LAYER = "BELIEF_LAYER"
    SYNTHESIS_AND_DISCLOSURE = "SYNTHESIS_AND_DISCLOSURE"


class StatementCategory(str, Enum):
    """AP-R28(a) 五类强制表述性质封闭集"""
    VERIFIED_FACT = "VERIFIED_FACT"
    FORMAL_DOMAIN_CONCLUSION = "FORMAL_DOMAIN_CONCLUSION"
    REPORT_SYNTHESIS_TEXT = "REPORT_SYNTHESIS_TEXT"
    UNCONFIRMED_SUGGESTION_OR_CANDIDATE = "UNCONFIRMED_SUGGESTION_OR_CANDIDATE"
    UNKNOWN_MISSING_CONFLICT_OR_LIMIT = "UNKNOWN_MISSING_CONFLICT_OR_LIMIT"


class DisclosureTier(str, Enum):
    """R-a6 方案 B 客户三级披露桶封闭集"""
    T1_BODY_CRITICAL = "T1_BODY_CRITICAL"
    T2_APPENDIX_GENERAL = "T2_APPENDIX_GENERAL"
    T3_INTERNAL_ONLY = "T3_INTERNAL_ONLY"


class TemplateApprovalStatus(str, Enum):
    APPROVED = "APPROVED"
    UNAPPROVED = "UNAPPROVED"
    RETIRED = "RETIRED"


class GenerationMode(str, Enum):
    """文字归纳模式（OPEN-M13-05 未获批启用 LLM 前仅允许 DETERMINISTIC_TEMPLATE）"""
    DETERMINISTIC_TEMPLATE = "DETERMINISTIC_TEMPLATE"
    CONTROLLED_LLM_SYNTHESIS = "CONTROLLED_LLM_SYNTHESIS"


class RenderedFormat(str, Enum):
    """AP-R30(a)(b) 客户端最终形态封闭集（禁止纯文本 Markdown 冒充正式产物）"""
    VISUAL_HTML = "VISUAL_HTML"


class AssetDeliveryMode(str, Enum):
    """Phase 1A 首期写死全内嵌图表模式（确保单一 html_integrity_hash 覆盖 100% 全部实际交付可见内容）"""
    INLINE_ONLY = "INLINE_ONLY"


class WrRecordNamespace(str, Enum):
    """M13 三类互斥 WR 持久化命名空间"""
    REPORT_DRAFT = "REPORT_DRAFT"
    APPROVAL_SNAPSHOT = "APPROVAL_SNAPSHOT"
    PUBLISH_AUTHORIZATION = "PUBLISH_AUTHORIZATION"


class M13OperationKind(str, Enum):
    GENERATE_REPORT = "GENERATE_REPORT"
    READ_REPORT_VIEW = "READ_REPORT_VIEW"
    EDIT_SYNTHESIS_TEXT = "EDIT_SYNTHESIS_TEXT"
    CREATE_UPSTREAM_CORRECTION_REFERRAL = "CREATE_UPSTREAM_CORRECTION_REFERRAL"
    APPROVE_SNAPSHOT = "APPROVE_SNAPSHOT"
    PUBLISH_AUTHORIZATION = "PUBLISH_AUTHORIZATION"
    CHECK_STALE_PROJECTION = "CHECK_STALE_PROJECTION"


class ReadViewOutcome(str, Enum):
    """M13.READ_REPORT_VIEW 只读查看响应封闭集（与附表 A.5 及 A.3b RP0 100% 同构）"""
    BLOCKED_OR_INCOMPLETE = "BLOCKED_OR_INCOMPLETE"
    REPORT_FAILED = "REPORT_FAILED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    BLOCKED_OR_FAILED_DIAGNOSTIC_ONLY = "BLOCKED_OR_FAILED_DIAGNOSTIC_ONLY"
    NOT_PUBLISHABLE_VIEW = "NOT_PUBLISHABLE_VIEW"
    APPROVED_NOT_PUBLISHED = "APPROVED_NOT_PUBLISHED"
    APPROVED_NOT_PUBLISHED_STALE = "APPROVED_NOT_PUBLISHED_STALE"
    APPROVED_NOT_PUBLISHED_STALE_UNKNOWN = "APPROVED_NOT_PUBLISHED_STALE_UNKNOWN"
    PUBLISHED = "PUBLISHED"
    PUBLISHED_STALE = "PUBLISHED_STALE"
    PUBLISHED_STALE_UNKNOWN = "PUBLISHED_STALE_UNKNOWN"


class ApprovalActionOutcome(str, Enum):
    """附表 A.3a C7B 批准请求输出封闭集"""
    APPROVED_SNAPSHOT_CREATED = "APPROVED_SNAPSHOT_CREATED"
    APPROVED_SNAPSHOT_IDEMPOTENT_REUSED = "APPROVED_SNAPSHOT_IDEMPOTENT_REUSED"
    APPROVAL_DENIED = "APPROVAL_DENIED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    APPROVAL_CONFLICT_ALREADY_APPROVED = "APPROVAL_CONFLICT_ALREADY_APPROVED"
    APPROVAL_BLOCKED_STALE = "APPROVAL_BLOCKED_STALE"
    APPROVAL_BLOCKED_STALE_UNKNOWN = "APPROVAL_BLOCKED_STALE_UNKNOWN"
    APPROVAL_COMMIT_GUARD_UNVERIFIABLE = "APPROVAL_COMMIT_GUARD_UNVERIFIABLE"
    SAVE_FAILED = "SAVE_FAILED"


class PublishActionOutcome(str, Enum):
    """附表 A.3b C7C 发布请求与只读展示输出封闭集"""
    # 只读展示态（RP0）
    BLOCKED_OR_FAILED_DIAGNOSTIC_ONLY = "BLOCKED_OR_FAILED_DIAGNOSTIC_ONLY"
    NOT_PUBLISHABLE_VIEW = "NOT_PUBLISHABLE_VIEW"
    APPROVED_NOT_PUBLISHED = "APPROVED_NOT_PUBLISHED"
    APPROVED_NOT_PUBLISHED_STALE = "APPROVED_NOT_PUBLISHED_STALE"
    APPROVED_NOT_PUBLISHED_STALE_UNKNOWN = "APPROVED_NOT_PUBLISHED_STALE_UNKNOWN"
    PUBLISHED = "PUBLISHED"
    PUBLISHED_STALE = "PUBLISHED_STALE"
    PUBLISHED_STALE_UNKNOWN = "PUBLISHED_STALE_UNKNOWN"
    # 显式发布请求响应态（RP1 / RP2 / RP3）
    PUBLISH_IDEMPOTENT_REUSED = "PUBLISH_IDEMPOTENT_REUSED"
    PUBLISH_DENIED = "PUBLISH_DENIED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    PUBLISH_CONFLICT_ALREADY_PUBLISHED = "PUBLISH_CONFLICT_ALREADY_PUBLISHED"
    PUBLISH_BLOCKED_STALE = "PUBLISH_BLOCKED_STALE"
    PUBLISH_BLOCKED_STALE_UNKNOWN = "PUBLISH_BLOCKED_STALE_UNKNOWN"
    PUBLISH_COMMIT_GUARD_UNVERIFIABLE = "PUBLISH_COMMIT_GUARD_UNVERIFIABLE"
    SAVE_FAILED = "SAVE_FAILED"


class EditActionOutcome(str, Enum):
    """C7A 人工文字编辑响应封闭集"""
    EDIT_DRAFT_CREATED = "EDIT_DRAFT_CREATED"
    EDIT_DRAFT_IDEMPOTENT_REUSED = "EDIT_DRAFT_IDEMPOTENT_REUSED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    IMMUTABLE_DOMAIN_FACT_EDIT_DENIED = "IMMUTABLE_DOMAIN_FACT_EDIT_DENIED"
    BLOCKED_OR_INCOMPLETE = "BLOCKED_OR_INCOMPLETE"
    REPORT_FAILED = "REPORT_FAILED"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    SAVE_FAILED = "SAVE_FAILED"


class ReferralActionOutcome(str, Enum):
    """M13.CREATE_UPSTREAM_CORRECTION_REFERRAL 只读纠偏转交响应封闭集"""
    REFERRAL_CREATED = "REFERRAL_CREATED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    BLOCKED_OR_INCOMPLETE = "BLOCKED_OR_INCOMPLETE"
    REPORT_FAILED = "REPORT_FAILED"


class StaleCheckActionOutcome(str, Enum):
    """M13.CHECK_STALE_PROJECTION 公开只读过时投影查询响应封闭集"""
    STALE_PROJECTION_RETURNED = "STALE_PROJECTION_RETURNED"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    BLOCKED_OR_INCOMPLETE = "BLOCKED_OR_INCOMPLETE"
    REPORT_FAILED = "REPORT_FAILED"


class SlotVerificationVerdict(str, Enum):
    """C2 逐槽位核验结论封闭集（严禁开放通配字符串）"""
    VERIFIED_OK = "VERIFIED_OK"
    NOT_PROVIDED_NON_CORE = "NOT_PROVIDED_NON_CORE"
    BLOCKED_MISSING_OR_UNSAVED_OR_BAD_SHAPE = "BLOCKED_MISSING_OR_UNSAVED_OR_BAD_SHAPE"
    BLOCKED_ECHO_OR_BINDING_OR_SCOPE_MISMATCH = "BLOCKED_ECHO_OR_BINDING_OR_SCOPE_MISMATCH"
    BLOCKED_CRITICALITY_UNVERIFIED_OR_UNDECIDED = "BLOCKED_CRITICALITY_UNVERIFIED_OR_UNDECIDED"
    BLOCKED_CORE_NOT_PROVIDED_OR_ABSENT = "BLOCKED_CORE_NOT_PROVIDED_OR_ABSENT"
    BLOCKED_ILLEGAL_WITHHELD = "BLOCKED_ILLEGAL_WITHHELD"
    BLOCKED_CORE_STATUS_OR_LEGAL_WITHHELD = "BLOCKED_CORE_STATUS_OR_LEGAL_WITHHELD"
    FAILED_READ_TECHNICAL = "FAILED_READ_TECHNICAL"
    FAILED_CORE_UPSTREAM = "FAILED_CORE_UPSTREAM"
    # 阶段4三态（Mira #15 7686719373）：均不得等同 VERIFIED_OK，在场时
    # gate 最高 PARTIAL_WITH_DISCLOSURE，报告恒 WITHHELD（引擎 gate 面）。
    RESTRICTED_INTERNAL_DISCLOSURE = "RESTRICTED_INTERNAL_DISCLOSURE"
    AUTHORITATIVE_SKIPPED_LIVE_EXISTING = "AUTHORITATIVE_SKIPPED_LIVE_EXISTING"
    RESTRICTED_HARD_ANCHOR_DISCLOSURE = "RESTRICTED_HARD_ANCHOR_DISCLOSURE"


class WrCommitConflictKind(str, Enum):
    """M13M12WrCommitGuardPort 原子生效点冲突分类封闭集"""
    VERSION_CONFLICT = "VERSION_CONFLICT"
    ALREADY_APPROVED = "ALREADY_APPROVED"
    ALREADY_PUBLISHED = "ALREADY_PUBLISHED"
    SUPERSEDED_BY_NEWER_APPROVAL = "SUPERSEDED_BY_NEWER_APPROVAL"


class SupersededAdvisoryCode(str, Enum):
    """历史已发布或未发布旧快照只读取代提示封闭集"""
    SUPERSEDED_BY_NEWER_SNAPSHOT = "SUPERSEDED_BY_NEWER_SNAPSHOT"
    SUPERSEDE_ORDER_UNVERIFIABLE = "SUPERSEDE_ORDER_UNVERIFIABLE"


class M13DiagnosticCode(str, Enum):
    """M13 规范错误、阻断、拒绝与只读取代提示码全量封闭集（与 §3.3 原因码表严格 1:1 映射，严禁表外自由字符串）"""
    # 入口、上下文、类型、反 latest/反 TMP 与权限门控
    M13_INVALID_REQUEST_OR_CONTEXT = "M13_INVALID_REQUEST_OR_CONTEXT"
    M13_INVALID_READ_SEMANTICS = "M13_INVALID_READ_SEMANTICS"
    M13_UNSUPPORTED_REPORT_TYPE = "M13_UNSUPPORTED_REPORT_TYPE"
    M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN = "M13_IMPLICIT_LATEST_OR_TMP_FORBIDDEN"
    PERMISSION_DENIED_INTERNAL_PREVIEW = "PERMISSION_DENIED_INTERNAL_PREVIEW"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    TEMPLATE_UNAPPROVED_OR_MISMATCH = "TEMPLATE_UNAPPROVED_OR_MISMATCH"
    # C2 读取核验与 C3 质量门
    M13_M12_READ_TECHNICAL_FAILED = "M13_M12_READ_TECHNICAL_FAILED"
    M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE = "M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE"
    M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH = "M13_ECHO_OR_BINDING_OR_SCOPE_MISMATCH"
    M13_CORE_SLOT_UPSTREAM_FAILED = "M13_CORE_SLOT_UPSTREAM_FAILED"
    M13_CRITICALITY_UNVERIFIED_OR_UNDECIDED = "M13_CRITICALITY_UNVERIFIED_OR_UNDECIDED"
    M13_CORE_SLOT_BLOCKED_OR_ABSENT_OR_ILLEGAL_WITHHELD = "M13_CORE_SLOT_BLOCKED_OR_ABSENT_OR_ILLEGAL_WITHHELD"
    # C4 / C5 渲染、全内嵌与脱敏/披露门控
    NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE = "NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE"
    CLIENT_REDACTION_LEAK_DETECTED = "CLIENT_REDACTION_LEAK_DETECTED"
    REQUIRED_DISCLOSURE_OMITTED = "REQUIRED_DISCLOSURE_OMITTED"
    # C7A 人工编辑与上游纠偏转交
    IMMUTABLE_DOMAIN_FACT_EDIT_DENIED = "IMMUTABLE_DOMAIN_FACT_EDIT_DENIED"
    EDIT_PERSISTENCE_ANCHOR_MISSING_OR_MISMATCH = "EDIT_PERSISTENCE_ANCHOR_MISSING_OR_MISMATCH"
    REDACTION_PROBE_REBUILD_FAILED = "REDACTION_PROBE_REBUILD_FAILED"
    REDACTION_PROBE_SOURCE_UNAVAILABLE = "REDACTION_PROBE_SOURCE_UNAVAILABLE"
    M13_REFERRAL_UPSTREAM_REF_NOT_ANCHORED = "M13_REFERRAL_UPSTREAM_REF_NOT_ANCHORED"
    # C7B 批准快照门控与自然键版本冲突
    GATE_BLOCKED_OR_FAILED = "GATE_BLOCKED_OR_FAILED"
    APPROVAL_DENIED_INTERNAL_PREVIEW = "APPROVAL_DENIED_INTERNAL_PREVIEW"
    INVALID_BINDING = "INVALID_BINDING"
    APPROVAL_CONFLICT_ALREADY_APPROVED = "APPROVAL_CONFLICT_ALREADY_APPROVED"
    APPROVAL_BLOCKED_STALE = "APPROVAL_BLOCKED_STALE"
    APPROVAL_BLOCKED_STALE_UNKNOWN = "APPROVAL_BLOCKED_STALE_UNKNOWN"
    APPROVAL_COMMIT_GUARD_UNVERIFIABLE = "APPROVAL_COMMIT_GUARD_UNVERIFIABLE"
    VERSION_CONFLICT = "VERSION_CONFLICT"
    # C7C 发布授权与只读取代提示
    INTERNAL_PREVIEW = "INTERNAL_PREVIEW"
    UNAPPROVED_DRAFT = "UNAPPROVED_DRAFT"
    SNAPSHOT_BINDING_MISMATCH = "SNAPSHOT_BINDING_MISMATCH"
    SNAPSHOT_SUPERSEDED_BY_NEWER_APPROVAL = "SNAPSHOT_SUPERSEDED_BY_NEWER_APPROVAL"
    SNAPSHOT_SUPERSEDE_ORDER_UNVERIFIABLE = "SNAPSHOT_SUPERSEDE_ORDER_UNVERIFIABLE"
    ALREADY_PUBLISHED_AND_SUPERSEDED = "ALREADY_PUBLISHED_AND_SUPERSEDED"
    PUBLISH_CONFLICT_ALREADY_PUBLISHED = "PUBLISH_CONFLICT_ALREADY_PUBLISHED"
    PUBLISH_BLOCKED_STALE = "PUBLISH_BLOCKED_STALE"
    PUBLISH_BLOCKED_STALE_UNKNOWN = "PUBLISH_BLOCKED_STALE_UNKNOWN"
    PUBLISH_COMMIT_GUARD_UNVERIFIABLE = "PUBLISH_COMMIT_GUARD_UNVERIFIABLE"
    SUPERSEDED_BY_NEWER_SNAPSHOT = "SUPERSEDED_BY_NEWER_SNAPSHOT"
    SUPERSEDE_ORDER_UNVERIFIABLE = "SUPERSEDE_ORDER_UNVERIFIABLE"
    # WR 持久化与 M12 写口守卫
    M12_READONLY_MODE_WRITE_DENIED = "M12_READONLY_MODE_WRITE_DENIED"
    M12_DIGEST_VERIFIER_UNFROZEN = "M12_DIGEST_VERIFIER_UNFROZEN"
    M13_WR_SAVE_FAILED = "M13_WR_SAVE_FAILED"


# --- §2.2 受控调用入口可信主体绑定与反冒充输入 DTO (Contract L420-L455) ---

@dataclass(frozen=True)
class ReportEditPermissionScope:
    """目标报告与目标受众视图的独立编辑及对应读取许可声明（仅由受控入口基于已冻结 OPEN-M13-04 策略注入）"""
    target_report_pinned_ref: str                            # 覆盖的具体已保存报告固定引用（禁空/禁通配符）
    target_audience_view: AudienceView                       # 必须精确匹配目标报告自然版本键中的 audience_view
    read_permitted: bool                                     # 必须为 True；仅有编辑许可而无对应读取许可一律拒识
    edit_permitted: bool                                     # 必须为 True；仅具生成/批准/发布权限绝不可替代编辑许可


@dataclass(frozen=True)
class M13VerifiedCallerPrincipal:
    """由现有受控调用入口绑定的外部/内部调用主体（不可由请求体自填或覆盖）"""
    principal_id: str                                        # 非空非空白真实主体标识
    open_m13_04_policy_frozen: bool = False                  # OPEN-M13-04 经 Owner 正式冻结前恒为 False（fail-closed 总闸）
    open_m13_04_policy_version: str | None = None            # 冻结后必填获准授权策略版本
    can_generate_client_facing: bool = False                 # 独立触发 CLIENT_FACING 草稿生成许可（禁止默认 True；必须由受控调用入口显式配给并在生成入口显式核验，False 即 fail-closed PERMISSION_DENIED 零副作用）
    can_read_client_facing: bool = False                     # 读取既有 CLIENT_FACING 报告/过时投影/纠偏许可（禁止默认 True；必须由受控调用入口显式配给并在读取入口显式核验，False 即 fail-closed PERMISSION_DENIED 零副作用）
    internal_preview_access_granted: bool = False            # INTERNAL_PREVIEW 生成/读取/编辑前置内部主体身份；OPEN-M13-04 未冻结恒 False
    edit_scopes: tuple[ReportEditPermissionScope, ...] = ()  # 独立人工编辑许可清单（覆盖目标报告与 audience_view 且含对应读取许可）；未冻结恒 ()
    approval_authorized: bool = False                        # C7B 独立批准快照许可；OPEN-M13-04 未冻结恒 False
    publish_authorized: bool = False                         # C7C 独立对外发布授权许可；OPEN-M13-04 未冻结恒 False


@dataclass(frozen=True)
class M13RequestContext:
    """M13 单次独立调用不可变执行上下文（run_id 与 correlation_id 绝不进入 M13-DIGEST-v1 前镜像）"""
    run_id: str                                              # 非空非空白单步运行标识
    correlation_id: str                                      # 非空非空白全局关联标识
    verified_caller_principal: M13VerifiedCallerPrincipal | None  # 缺失即拒识 PERMISSION_DENIED，绝不匿名放行
    declared_caller_id: str                                  # 必须精确等于 verified_caller_principal.principal_id
    trade_date: date
    cutoff_at: datetime                                      # 必须 timezone-aware (tzinfo is not None and utcoffset() is not None)
    read_semantics: str                                      # Phase 1A 唯一合法值 "CURRENT_READ"；拒收 STRICT_PIT / PIT_VERIFIED
    execution_mode: ExecutionMode                            # PRODUCTION_LOCAL / WORKSHOP_EXPERIMENT / READONLY_REPLAY / A04_FILE_VERIFICATION


# --- §2.3 五大操作入口与获准策略输入 DTO (Contract L459-L621) ---

@dataclass(frozen=True)
class ApprovedTemplateDescriptor:
    """静态获准图文模板描述符（C1 只读引用；无默认模板回退）"""
    template_id: str                                         # 非空非空白
    template_version: str                                    # 非空非空白
    schema_version: str                                      # 非空非空白
    approval_status: TemplateApprovalStatus                  # 仅 APPROVED 允许放行
    supported_report_type: ReportType                        # 首期仅 POST_MARKET_REVIEW
    supported_audience_view: AudienceView
    required_disclosure_anchors: tuple[str, ...]             # 必检 T1/T2 披露渲染锚点
    client_redaction_policy_version: str                     # 非空非空白客户脱敏规则版本
    asset_delivery_mode: AssetDeliveryMode = AssetDeliveryMode.INLINE_ONLY


@dataclass(frozen=True)
class ApprovedSlotCriticalityEntry:
    """经 Owner 批准冻结的静态槽位准入清单条目（OPEN-M13-01）
    槽位定级全函数写死如下：
    - VERIFIED_HAS_LIVE -> criticality_when_has_live
    - VERIFIED_ZERO_LIVE -> criticality_when_verified_zero_live
    - LIVE_SNAPSHOT_UNKNOWN -> 强制从严取 criticality_when_has_live（严禁启用 0 Live 豁免，并强制产生 T1 R-c7 披露使 A_src 最高为 A_PART）"""
    slot_id: str                                             # 如 M14_AP_R26_ROOT / M02_MARKET_ENV / M04_M / M04_S / M05 / ...
    producer_module: str
    artifact_kind: str
    scope_cardinality: str                                   # 适用对象基数约束："MARKET_WIDE" | "PER_LIVE_MAINLINE" | "PER_SUBJECT_OBJECT"（用于核验多主线/多对象唯一性、无重复、无缺席）
    criticality_when_has_live: SlotCriticality               # 仅允许 REQUIRED_CORE 或 NON_CORE_OPTIONAL
    criticality_when_verified_zero_live: SlotCriticality     # 仅允许 REQUIRED_CORE 或 NON_CORE_OPTIONAL（仅 VERIFIED_ZERO_LIVE 解锁）


@dataclass(frozen=True)
class ApprovedSlotCriticalityPolicy:
    """经 Owner 批准冻结的槽位核心/非核心静态清单（OPEN-M13-01 冻结前 is_frozen=False，C3 恒 fail-closed 阻断）"""
    policy_version: str | None
    is_frozen: bool = False                                  # OPEN-M13-01 冻结前恒 False；未冻结绝不按非核心放行
    entries: tuple[ApprovedSlotCriticalityEntry, ...] = ()


@dataclass(frozen=True)
class PinnedRefDigestAnchor:
    """逐引用不可变摘要锚（精准绑定 slot_id + target_scope_key + pinned_version_ref + content_digest；不含任何 T3 原载荷或探针，不重复保存上游数据）"""
    slot_id: str
    target_scope_key: str                                    # 对象/主线/全市场范围键（如 "MARKET_WIDE" / "ML-01" / "600519.SH"），非空非空白
    pinned_version_ref: str                                  # 禁空/禁 latest
    content_digest: str                                      # 64 位小写 SHA-256


@dataclass(frozen=True)
class ReportGenerationRequest:
    """M13.GENERATE_REPORT 独立报告生成请求"""
    context: M13RequestContext
    operation_kind: M13OperationKind                         # 必须为 M13OperationKind.GENERATE_REPORT
    report_type: str                                         # 首期仅接受 "POST_MARKET_REVIEW"（用 str 以便入口精确拒识盘前/延期/单模块等非法字符串）
    audience_view: AudienceView
    template_id: str                                         # 非空非空白
    template_version: str                                    # 非空非空白
    schema_version: str                                      # 非空非空白
    pinned_result_set_ref: str                               # 必填非空非空白、禁 latest/通配符，强制绑定 M14 AP-R26 固定结果集（OPEN-M13-09 未裁前禁省略）
    expected_plan_id: str                                    # 必填非空非空白（绑定 AP-R26 默认盘后方案）
    expected_plan_version: str                               # 必填非空非空白
    requested_report_version: str                            # 调用方显式分配的草案版本号，禁空/禁 latest（零自增猜号）
    explicit_pinned_refs: tuple[tuple[str, str], ...] | None = None  # 可选 (slot_id, pinned_version_ref) 不可变元组：仅作与 AP-R26 声明清单的交叉核验（每项禁空/禁 latest、slot_id 无重复），绝不可替代 pinned_result_set_ref
    generation_mode: GenerationMode = GenerationMode.DETERMINISTIC_TEMPLATE  # OPEN-M13-05 批准前仅允许 DETERMINISTIC_TEMPLATE
    persist_to_wr: bool = True                               # True 时有效 Draft 经 WR 固化；False 时仅本地试渲染（WA0: NOT_ATTEMPTED，永不可批准/发布）
    contains_tmp_or_legacy_input: bool = False               # 仅声明标记不可免检；任何 TMP/旧报告/非 SAVED 输入均由 C1/C2 独立拒识


@dataclass(frozen=True)
class ReportViewReadRequest:
    """M13.READ_REPORT_VIEW 既有报告/快照/发布记录只读查看请求"""
    context: M13RequestContext
    operation_kind: M13OperationKind                         # 必须为 M13OperationKind.READ_REPORT_VIEW
    target_namespace: WrRecordNamespace                      # REPORT_DRAFT / APPROVAL_SNAPSHOT / PUBLISH_AUTHORIZATION
    target_pinned_ref: str                                   # 必填显式固定引用，禁空/禁 latest
    expected_report_type: ReportType = ReportType.POST_MARKET_REVIEW
    expected_audience_view: AudienceView = AudienceView.CLIENT_FACING


@dataclass(frozen=True)
class SynthesisTextEditPatch:
    """C7A 人工文字编辑补丁（仅允许修改 statement_category == REPORT_SYNTHESIS_TEXT 槽位）"""
    target_slot_id: str                                      # 必须对应原投影模型中 statement_category == REPORT_SYNTHESIS_TEXT 的槽位
    replacement_text: str                                    # 非空修订文字
    edit_reason: str                                         # 非空非空白编辑说明


@dataclass(frozen=True)
class ReportSynthesisEditRequest:
    """M13.EDIT_SYNTHESIS_TEXT 独立人工文字编辑请求（C7A）"""
    context: M13RequestContext
    operation_kind: M13OperationKind                         # 必须为 M13OperationKind.EDIT_SYNTHESIS_TEXT
    source_draft_pinned_ref: str                             # 必填目标已保存 Draft 固定引用，禁空/禁 latest
    expected_audience_view: AudienceView                     # 必须与目标报告自然版本键及最小授权元数据一致
    new_report_version: str                                  # 调用方显式分配的全新版本号（禁复用原 report_version，禁空/禁 latest）
    patches: tuple[SynthesisTextEditPatch, ...]              # 必填非空补丁元组
    attempted_domain_fact_mutations: tuple[tuple[str, Any], ...] = ()  # 任何非空企图改动业务数值/枚举/汇总/披露分类/上游引用的载荷即硬拒识 IMMUTABLE_DOMAIN_FACT_EDIT_DENIED


@dataclass(frozen=True)
class UpstreamCorrectionReferralRequest:
    """C7A 上游事实/研究结论错误只读纠偏转交请求（转交对应上游域 AP-R6 正式治理，绝不修改报告或上游资产）"""
    context: M13RequestContext
    operation_kind: M13OperationKind                         # 必须为 M13OperationKind.CREATE_UPSTREAM_CORRECTION_REFERRAL
    report_pinned_version_ref: str                           # 必填已保存目标报告固定引用，非空非空白、禁 latest
    expected_audience_view: AudienceView                     # 必须与目标报告最小授权元数据及调用主体读取许可匹配
    target_module: str                                       # 非空非空白上游模块标识（如 "M02" / "M08" / "M09"）
    target_upstream_pinned_ref: str                          # 非空非空白、禁 latest；且必须命中目标报告 referenced_pinned_versions 锚定清单
    issue_description: str                                   # 非空非空白复核理由


@dataclass(frozen=True)
class ApprovedSnapshotRequest:
    """M13.APPROVE_SNAPSHOT 独立批准形成不可变快照请求（C7B）"""
    context: M13RequestContext
    operation_kind: M13OperationKind                         # 必须为 M13OperationKind.APPROVE_SNAPSHOT
    source_draft_pinned_ref: str                             # 必填已保存 CLIENT_FACING Draft 引用，禁空/禁 latest
    requested_approved_snapshot_version: str                 # 调用方显式分配，仅作唯一标识，不承担先后序语义，禁空/禁 latest
    expected_report_type: ReportType                         # 必须为 POST_MARKET_REVIEW
    expected_audience_view: AudienceView                     # 必须为 CLIENT_FACING（INTERNAL_PREVIEW 永久硬拒识）
    expected_trade_date: date
    expected_report_gate_status: ReportGateStatus            # 必须属于 {GENERATED, PARTIAL_WITH_DISCLOSURE}
    expected_template_id: str
    expected_template_version: str
    expected_schema_version: str
    expected_referenced_pinned_versions: tuple[str, ...]     # 非空且每项禁空/禁 latest，须与源 Draft 精确全等
    expected_asset_delivery_mode: AssetDeliveryMode          # 必须为 INLINE_ONLY
    expected_all_visible_content_inline_verified: bool       # 必须为 True
    expected_embedded_chart_manifest: tuple[EmbeddedChartEntry, ...]
    expected_html_integrity_hash: str                        # 必填 64 位小写 SHA-256，与源 Draft 最终全内嵌 HTML 字节精确全等
    reviewed_rendered_html_confirmed: bool                   # 必须为 True（AP-R30(b)：严禁仅凭纯文本草稿签发批准）


@dataclass(frozen=True)
class PublishAuthorizationRequest:
    """M13.PUBLISH_AUTHORIZATION 独立对外发布授权请求（C7C）"""
    context: M13RequestContext
    operation_kind: M13OperationKind                         # 必须为 M13OperationKind.PUBLISH_AUTHORIZATION
    approved_snapshot_pinned_ref: str                        # 必填已 WR 固化 CLIENT_FACING ApprovedSnapshotRecord 引用，禁空/禁 latest
    requested_publish_version: str                           # 调用方显式分配，禁空/禁 latest
    expected_report_type: ReportType                         # 必须为 POST_MARKET_REVIEW
    expected_audience_view: AudienceView                     # 必须为 CLIENT_FACING（INTERNAL_PREVIEW 永久硬拒识）
    expected_trade_date: date
    expected_report_gate_status: ReportGateStatus            # 必须属于 {GENERATED, PARTIAL_WITH_DISCLOSURE}
    expected_template_id: str
    expected_template_version: str
    expected_schema_version: str
    expected_referenced_pinned_versions: tuple[str, ...]
    expected_asset_delivery_mode: AssetDeliveryMode          # 必须为 INLINE_ONLY
    expected_all_visible_content_inline_verified: bool       # 必须为 True
    expected_embedded_chart_manifest: tuple[EmbeddedChartEntry, ...]
    expected_html_integrity_hash: str                        # 必填 64 位小写 SHA-256，与快照及实际交付最终全内嵌 HTML 字节精确全等
    actual_deliverable_html_bytes: bytes                     # 实际待交付客户端最终内容 HTML 字节（C7C 现场复核 SHA-256 与零非内嵌外部引用）


@dataclass(frozen=True)
class StaleProjectionCheckRequest:
    """M13.CHECK_STALE_PROJECTION 公开只读过时投影查询请求"""
    context: M13RequestContext
    operation_kind: M13OperationKind                         # 必须为 M13OperationKind.CHECK_STALE_PROJECTION
    target_namespace: WrRecordNamespace                      # 仅允许 REPORT_DRAFT 或 APPROVAL_SNAPSHOT
    target_report_or_snapshot_ref: str                       # 必填显式固定引用，非空非空白、禁 latest
    expected_audience_view: AudienceView                     # 必须与目标最小授权元数据一致并经主体读取许可核验


# --- §2.5 M13 公开端口协议与 M12 协作端口协议 (Contract L677-L791) ---

class M13M12StaleProjectionReadPort(Protocol):
    """M13 唯一合法的过时状态只读消费端口（绑定 M12_STALE_PROJECTION，联动 OPEN-M12-06 / OPEN-M13-02）：
    M13 绝不自裁 FRESH；当 OPEN-M12-06 未冻结、本端口未就绪或调用异常时，M13 恒定产出 STALE_CHECK_UNKNOWN"""

    def check_stale_projection(
        self,
        *,
        m12_context: ExecutionContext,
        target_report_or_snapshot_ref: str,
        referenced_pinned_versions: tuple[str, ...],
    ) -> StaleCheckProjection: ...


class M13M12WrCommitGuardPort(Protocol):
    """M13 对 M12 WR 生效点原子保证、固化序与完整历史查询的协作端口（对齐 M12 冻结合同，缺失扩展项登记于 OPEN-M13-10）：
    用于核验 (1) M12 WR 固化序 (wr_persisted_at, wr_commit_seq) 与维度完整快照集合；
    (2) 单 Draft 批准历史与单快照发布历史的完整集合与合法空证明；
    (3) 同 source_draft_pinned_ref 批准对象级唯一性原子/等价串行保证（接收保存前待存载荷 ApprovedSnapshotSavePayload，绝不要求保存前预填 M12 分配字段）；
    (4) 同 approved_snapshot_pinned_ref 发布对象级唯一性 ∧ 固化瞬间仍未取代的原子/等价串行保证（接收保存前待存载荷 PublishAuthorizationSavePayload）。
    前置能力探查不可核验（未调用写口）一律 fail-closed 返 *_COMMIT_GUARD_UNVERIFIABLE + NOT_ATTEMPTED；已调用写口发生异常或矛盾回执按 SAVE_FAILED 留痕"""

    def verify_approval_commit_guard_capable(self) -> bool: ...

    def verify_publish_commit_guard_capable(self) -> bool: ...

    def read_minimal_target_auth_metadata(
        self,
        *,
        m12_context: ExecutionContext,
        target_namespace: WrRecordNamespace,
        target_pinned_ref: str,
    ) -> MinimalTargetAuthMetadata | None: ...

    def query_draft_approval_history(
        self,
        *,
        m12_context: ExecutionContext,
        source_draft_pinned_ref: str,
    ) -> ObjectHistoryQueryProjection: ...

    def query_snapshot_publish_history(
        self,
        *,
        m12_context: ExecutionContext,
        approved_snapshot_pinned_ref: str,
    ) -> ObjectHistoryQueryProjection: ...

    def save_approval_snapshot_atomic(
        self,
        *,
        m12_context: ExecutionContext,
        source_draft_pinned_ref: str,
        payload: ApprovedSnapshotSavePayload,
        content_digest: str,
    ) -> WrCommitGuardReceipt: ...

    def save_publish_authorization_atomic(
        self,
        *,
        m12_context: ExecutionContext,
        approved_snapshot_pinned_ref: str,
        dimension_key: tuple[ReportType, AudienceView, date],
        payload: PublishAuthorizationSavePayload,
        content_digest: str,
    ) -> WrCommitGuardReceipt: ...

    def list_dimension_approved_snapshots_order(
        self,
        *,
        m12_context: ExecutionContext,
        report_type: ReportType,
        audience_view: AudienceView,
        trade_date: date,
    ) -> DimensionSnapshotOrderProjection: ...


class M13ReportServicePort(Protocol):
    """M13 通用报告生成对外唯一公开服务协议（五大独立入口 + 只读过时查询；严禁自动串联生成/批准/发布）"""

    def generate_report(
        self,
        request: ReportGenerationRequest,
    ) -> ReportGenerationResponse: ...

    def read_report_view(
        self,
        request: ReportViewReadRequest,
    ) -> ReportViewReadResponse: ...

    def edit_synthesis_text(
        self,
        request: ReportSynthesisEditRequest,
    ) -> ReportEditResponse: ...

    def create_upstream_correction_referral(
        self,
        request: UpstreamCorrectionReferralRequest,
    ) -> UpstreamCorrectionReferralResponse: ...

    def approve_snapshot(
        self,
        request: ApprovedSnapshotRequest,
    ) -> ApprovedSnapshotResponse: ...

    def authorize_publish(
        self,
        request: PublishAuthorizationRequest,
    ) -> PublishAuthorizationResponse: ...

    def check_stale_projection(
        self,
        request: StaleProjectionCheckRequest,
    ) -> StaleProjectionCheckResponse: ...


# --- §3.1 不可变输出 DTO 定义 (Contract L799-L1341) ---

@dataclass(frozen=True)
class SlotVerificationRecord:
    """C2 逐槽位固定版本可信拉取、AP-R26 三项绑定（ref + digest + 对象范围）与 M12 六态权威交接核验记录"""
    slot_id: str
    target_scope_key: str | None                             # 对应对象/主线/全市场范围键（如 "MARKET_WIDE" / "ML-01"），与 AP-R26 及 descriptor.subject_ref/scope 一致
    slot_criticality: SlotCriticality                        # 唯一由冻结 ApprovedSlotCriticalityPolicy 判定
    requested_ref: str | None                                # 合法非核心未提供时为 None
    echoed_ref: str | None
    ap_r26_expected_digest: str | None                       # AP-R26 pinned_module_refs 中钉死的 64 位小写 SHA-256，必须与 upstream_content_digest 精确全等
    asset_category: AssetCategory | None
    authority_class: AuthorityClass | None
    producer_module: str | None
    artifact_kind: str | None
    read_status: ArtifactStatus | None                       # 读口返回态；非核心未提供时为 None
    save_status: SaveStatus | None
    upstream_artifact_status: ArtifactStatus | None
    upstream_publish_eligibility: PublishEligibility | None
    upstream_content_digest: str | None
    handover_edge_verdict: DependencyHandoverVerdict | None  # 同进程 M12 协调器 verify_pinned_handover_edge 六态权威裁定（绝不以读成功或请求布尔替代）
    handover_illegal_withheld: bool                          # 任一槽位（含非核心）存在非法 WITHHELD 为 True，必入 C3 P2/A_BLK 阻断
    is_not_provided_in_ap_r26: bool
    verification_verdict: SlotVerificationVerdict            # 封闭枚举 SlotVerificationVerdict（严禁开放前缀通配）
    handover_reason_codes: tuple[str, ...] = ()              # 原样保留 M12 交接原因码（含来源/主体/非 WITHHELD 拒识码）
    handover_coexisting_ne_present: bool = False             # 原样透传 M12 HandoverEdgeRecord.coexisting_ne_present（H8 受限封顶）
    is_saved_failed_audit_only: bool = False                 # 仅获准非核心已保存 FAILED 审计记录为 True；严禁作为可计算结论消费，仅按批准披露边界留痕
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ZeroLiveSnapshotVerification:
    """C2 对 AP-R26 锚定 RS-05 全市场全量正式在位主线截面的核验结果"""
    status: ZeroLiveVerificationStatus
    anchored_snapshot_version: str | None
    echoed_snapshot_version: str | None
    snapshot_domain: SnapshotDomain | None                   # 合法时恒为 SnapshotDomain.REGISTRY_LIVE_IDENTITY
    full_market_unfiltered_scope_verified: bool              # 正面核验无 mainline/root/domain 缩小过滤或可信等价全量
    read_status: ArtifactStatus | None
    is_verified_legal_empty: bool | None                     # COMPLETE 时精确 bool；UNKNOWN 时恒 None
    source_kind: ZeroLiveSourceKind                          # 封闭枚举三值：M12_RS05_LIVE_SNAPSHOT / AP_R26_FIXED_PROJECTION / MISSING_ANCHOR（表外非法值校验失败归既有 R3 → BLOCKED_OR_INCOMPLETE [M13_PINNED_MISSING_OR_UNSAVED_OR_BAD_SHAPE]）
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class DisclosureItem:
    """结构化分级披露条目（R-a6 / R-c7）"""
    disclosure_code: str                                     # 如 CURRENT_READ_BOUNDARY / F10_SOURCE_RETIRED / M02_OUT_OF_PHASE1A_GATE / UNKNOWN_LOCATION_REASON
    tier: DisclosureTier                                     # T1_BODY_CRITICAL / T2_APPENDIX_GENERAL / T3_INTERNAL_ONLY
    source_slot_id: str
    location_label: str                                      # 明确标清模块/主线/维度位置（R-c7）
    reason_text: str                                         # 明确标清原因，禁将 UNKNOWN 转为 0 或“无信号”
    source_pinned_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class T3SuppressionEntry:
    """CLIENT_FACING 脱敏剥离抑制清单条目（严禁携带任何个体证券代码、名称、明细文本、裁决格或 EXT 11 项原文载荷）"""
    t3_category: str                                         # 如 STRONG_STOCK_FULL_LIST / POOL_INTERNAL_AUDIT / INTERNAL_DECISION_GRID / EXT_11_TABLE / DEFERRED_STRATEGY
    source_slot: str
    suppressed_count: int                                    # >= 0


@dataclass(frozen=True)
class ReportGateAndDisclosureDecision:
    """C3 报告准入质量门与三级披露不可变裁定单"""
    report_gate_status: ReportGateStatus                     # GENERATED / PARTIAL_WITH_DISCLOSURE / BLOCKED_OR_INCOMPLETE / REPORT_FAILED
    gate_reason_codes: tuple[M13DiagnosticCode, ...]         # 封闭枚举 M13DiagnosticCode（严禁表外自由字符串）
    t1_body_critical_disclosures: tuple[DisclosureItem, ...]
    t2_appendix_general_disclosures: tuple[DisclosureItem, ...]
    t3_suppression_manifest: tuple[T3SuppressionEntry, ...]  # CLIENT_FACING 仅含类别/槽位/计数，零个体载荷
    redaction_rules_applied: tuple[str, ...]


@dataclass(frozen=True)
class EmbeddedChartEntry:
    """首期全内嵌图表审计清单条目（INLINE_ONLY）"""
    chart_id: str
    inline_format: str                                       # 如 "INLINE_SVG" / "INLINE_STATIC_DATA"
    content_sha256: str                                      # 64 位小写 SHA-256


@dataclass(frozen=True)
class ReportSectionBlock:
    """ReportDocumentModel 不可变内容区块（每条强制三元标签与结构载荷硬不变式）：
    1. section_domain 严格封闭于 SectionDomain 六域枚举（表外非法值校验失败归入既有失败态：C4/C5 落 D3 → REPORT_FAILED [NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE]；WR 写前守卫落 WA1 → M13_WR_SAVE_FAILED）；
    2. 证据锚区块（epistemic_layer == EpistemicLayer.EVIDENCE_LAYER ∧ evidence_block_anchor is not None）的 structured_payload 必含键 "symbols"（值为 list[str] | tuple[str, ...]，允许空序列，每项必为非空非空白 str，严禁缺键 / None / 裸 str / 非字符串元素）；
    3. 文字归纳区块（statement_category == StatementCategory.REPORT_SYNTHESIS_TEXT）的 structured_payload 必含键 "text"（值为非空非空白 str，且同 ReportDocumentModel.sections 内 slot_id 唯一）；
    4. 上述必含键缺失、值类型非法或 structured_payload 含不可规范化类型时，一律 fail-closed 归入既有失败态：C4/C5 渲染与摘要期落 D3 → REPORT_FAILED (NON_INLINE_ASSET_OR_INTEGRITY_UNVERIFIABLE)；WR 写前守卫落 WA1 → SAVE_FAILED (M13_WR_SAVE_FAILED，其中 GENERATE_REPORT 同步返 NOT_PUBLISHED + REPORT_FAILED)；C7A 读取已持久化模型锚检出缺键/结构损坏落 BLOCKED_OR_INCOMPLETE (EDIT_PERSISTENCE_ANCHOR_MISSING_OR_MISMATCH)；零输出成品、零写 WR。"""
    section_domain: SectionDomain                            # 封闭枚举六大内容域：MARKET_OVERVIEW / MAINLINE_REVIEW / CYCLE_REVIEW / LEADER_AND_POOL / CROSS_LAYER_SYNTHESIS / DATA_QUALITY_AND_LIMITS
    slot_id: str
    epistemic_layer: EpistemicLayer
    statement_category: StatementCategory
    disclosure_tier: DisclosureTier                          # CLIENT_FACING 模型仅允许 T1_BODY_CRITICAL 或 T2_APPENDIX_GENERAL（零 T3）
    source_pinned_refs: tuple[str, ...]                      # 严禁无源陈述
    evidence_block_anchor: str | None                        # 合法证据层槽位唯一结构锚点（用于导出槽位绑定白名单）
    structured_payload: Mapping[str, Any]                    # 顶层及嵌套映射键必为 str 且满足 §4.6 确定性规范序列化规则；证据锚区块必含 "symbols"、REPORT_SYNTHESIS_TEXT 区块必含 "text"；CLIENT_FACING 严禁含任何 T3 个体载荷


@dataclass(frozen=True)
class ReportDocumentModel:
    """C4 步骤 0 AudienceProjection 投影后的不可变文档模型（经 projected_document_model_ref 独立持久化锚定；零 T3 原载荷与探针）"""
    report_type: ReportType
    audience_view: AudienceView
    trade_date: date
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    sections: tuple[ReportSectionBlock, ...]
    t3_suppression_manifest: tuple[T3SuppressionEntry, ...]
    internal_only_audit_sections: tuple[ReportSectionBlock, ...]  # CLIENT_FACING 恒为 ()；仅 INTERNAL_PREVIEW 填充
    generation_mode: GenerationMode
    generator_model_id: str | None = None                    # 仅 CONTROLLED_LLM_SYNTHESIS 时非空
    prompt_version: str | None = None                        # 仅 CONTROLLED_LLM_SYNTHESIS 时非空
    deferred_and_open_disclosures: tuple[DisclosureItem, ...] = ()  # 全量结构化分级披露清单（含 T1/T2 披露与延期/OPEN 披露；CLIENT_FACING 零 T3；与 C3 t1/t2_disclosures 同源）


@dataclass(frozen=True)
class RenderedReportArtifact:
    """C5 最终图文 HTML 渲染与第二道脱敏校验不可变产物"""
    rendered_format: RenderedFormat                          # 恒 VISUAL_HTML
    asset_delivery_mode: AssetDeliveryMode                   # 首期恒 INLINE_ONLY
    html_bytes: bytes                                        # 最终内容 HTML（含全部内嵌可见图表，不含查看面草稿横幅）
    embedded_chart_manifest: tuple[EmbeddedChartEntry, ...]
    all_visible_content_inline_verified: bool                # 必须为 True
    html_integrity_hash: str                                 # 64 位小写 SHA-256（覆盖 html_bytes 100% 全部实际交付可见内容）
    viewing_surface_preview_banner_required: bool            # 查看面标识：Draft 恒 True，不进入 html_bytes
    disclosure_completeness_passed: bool                     # 必须为 True
    client_redaction_passed: bool                            # 必须为 True
    redaction_audit_summary: tuple[str, ...] = ()


@dataclass(frozen=True)
class StaleCheckProjection:
    """唯一消费 M12 只读过时投影（M12_STALE_PROJECTION）生成的不可变投影（带完整目标与消费引用集合绑定校验）"""
    target_report_or_snapshot_ref: str                       # 必须精确等于本次查询目标引用（错配折算 STALE_CHECK_UNKNOWN）
    source_projection_provider: str                          # 恒 "M12_STALE_PROJECTION"
    checked_at: datetime                                     # 必须 timezone-aware datetime（naive 折算 STALE_CHECK_UNKNOWN）
    stale_status: StaleStatus                                # FRESH / STALE_UPSTREAM_SUPERSEDED / STALE_CHECK_UNKNOWN
    checked_referenced_pinned_versions: tuple[str, ...] = () # M12 原样回显本次核验的消费引用集合（归一化去重排序须与目标 anchored 集合全等，缺失/错配折算 STALE_CHECK_UNKNOWN）
    binding_verified_by_m12: bool = False                    # M12 可信目标与引用集合绑定正面声明（非 True 折算 STALE_CHECK_UNKNOWN）
    superseded_upstream_refs: tuple[str, ...] = ()           # FRESH 时必为空 ()；STALE_UPSTREAM_SUPERSEDED 时必非空且为 checked_referenced_pinned_versions 真子集/子集
    stale_rule_status: str = "OPEN_M12_06_UNFROZEN"          # OPEN-M12-06 未冻结或非 "FROZEN" 时绝不采信 FRESH，恒返 STALE_CHECK_UNKNOWN
    stale_rule_version: str | None = None                    # 仅当 stale_rule_status == "FROZEN" 时必填非空非空白规则版本
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class MinimalTargetAuthMetadata:
    """权限门通过前唯一允许读取的最小资格与授权元数据（严格不含 projected_document_model、final_html_bytes 或任何正文/引用载荷）"""
    read_status: ArtifactStatus                              # 仅 COMPLETE 放行；FAILED 归技术故障；其余非 COMPLETE 残携旧值一律拒识
    pinned_version_ref: str | None                           # COMPLETE 时必须与请求目标引用精确回显一致
    wr_record_namespace: WrRecordNamespace | None
    asset_category: AssetCategory | None                     # 合法报告资产恒 AssetCategory.REPORT
    authority_class: AuthorityClass | None                   # 合法报告资产恒 AuthorityClass.REPORT_DOCUMENT
    producer_module: str | None                              # 合法报告资产恒 "M13"
    save_status: SaveStatus | None                           # 合法已保存资产恒 SaveStatus.SAVED
    authoritative_read_eligibility: PublishEligibility | None  # M12 保存后权威读取资格：CLIENT_FACING ∈ {PUBLISHABLE, PUBLISHABLE_WITH_LIMITS}；INTERNAL_PREVIEW 精确等于 WITHHELD（严禁 NOT_PUBLISHED）
    report_type: ReportType | None
    audience_view: AudienceView | None
    trade_date: date | None
    read_semantics: str | None                               # 恒 "CURRENT_READ"
    report_gate_status: ReportGateStatus | None
    approval_state: ApprovalState | None = None
    publish_state: PublishState | None = None


@dataclass(frozen=True)
class ReportGateDiagnosticResult:
    """仅限 C1–C5 未进入 WR 落盘发生 BLOCKED_OR_INCOMPLETE 或 REPORT_FAILED 时直接返回调用方的诊断结果（绝不写入 WR，恒 NOT_ATTEMPTED；与已尝试保存失败信封物理分离）"""
    run_id: str
    correlation_id: str
    report_gate_status: ReportGateStatus                     # 仅 BLOCKED_OR_INCOMPLETE 或 REPORT_FAILED
    gate_reason_codes: tuple[M13DiagnosticCode, ...]         # 封闭枚举 M13DiagnosticCode（严禁表外自由字符串）
    draft_emitted: bool = False                              # 恒 False
    wr_save_status: SaveStatus = SaveStatus.NOT_ATTEMPTED    # 恒 NOT_ATTEMPTED（零 WR 写入）
    publish_eligibility: PublishEligibility = PublishEligibility.NOT_PUBLISHED  # 恒 NOT_PUBLISHED
    report_pinned_version_ref: str | None = None             # 恒 None
    html_integrity_hash: str | None = None                   # 恒 None
    diagnostics: tuple[Diagnostic, ...] = ()                 # 严禁夹带任何 T3 个体泄露载荷


@dataclass(frozen=True)
class ReportWrSaveFailureEnvelope:
    """C1–C5 通过并已发起 WR 写口调用后发生保存失败（WA1 / WA2 / W-B 补集）的专用失败信封（恒 wr_save_status == SAVE_FAILED，绝不与未尝试保存的 ReportGateDiagnosticResult 混用）"""
    run_id: str
    correlation_id: str
    wr_record_namespace: WrRecordNamespace
    attempted_version: str                                   # 本次尝试写入的显式版本号
    attempted_content_digest: str                            # 已核验的待存摘要（绝不篡改）
    wr_save_status: SaveStatus = SaveStatus.SAVE_FAILED      # 恒 SAVE_FAILED（如实保留已发起保存失败事实，绝不改写为 NOT_ATTEMPTED）
    wr_receipt: SaveHandoverReceipt | None = None            # 原样保留底层 M12 失败/矛盾回执（抛异常或 None 时为 None）
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ReportEditAuditPayload:
    """C7A 保存前待存编辑审计载荷（不含 M12 保存后分配的 new_draft_pinned_ref）"""
    edit_id: str
    source_draft_pinned_ref: str
    new_report_version: str
    audience_view: AudienceView
    editor_principal_id: str                                 # 经受控入口核验具备目标报告+受众独立编辑许可与对应读取许可
    edited_at: datetime                                      # aware datetime
    edited_synthesis_slots: tuple[str, ...]
    diff_summary: str
    domain_facts_unchanged_verified: bool = True             # 恒 True


@dataclass(frozen=True)
class ReportDraftSavePayload:
    """C6 / C7A 向 M12 WR（M13_REPORT_DRAFT）提交的保存前不可变待存载荷（同一不可变 WR 载体原子绑定完整投影模型 + 最终全内嵌 HTML 字节 + 双摘要锚；不含 M12 保存后分配的 report_pinned_version_ref / wr_save_status / persisted_at / 派生载体子引用）"""
    wr_record_namespace: WrRecordNamespace                   # 恒 REPORT_DRAFT
    report_type: ReportType                                  # POST_MARKET_REVIEW
    audience_view: AudienceView
    trade_date: date
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    report_version: str                                      # 调用方显式分配
    parent_report_version_ref: str | None                    # 首次生成 None；C7A 编辑指向父版本
    report_gate_status: ReportGateStatus                     # 仅 GENERATED 或 PARTIAL_WITH_DISCLOSURE
    approval_state: ApprovalState                            # 刚生成草稿恒 NOT_APPROVED
    publish_state: PublishState                              # 刚生成草稿恒 NOT_PUBLISHED
    viewing_surface_preview_banner_required: bool            # Draft 恒 True（不进入 final_html_bytes）
    report_content_digest: str                               # M13-DIGEST-v1 64 位小写 SHA-256（覆盖双模型摘要与 HTML 哈希）
    projected_document_model_digest: str                     # 专用 PM 投影规范摘要（模板 11 / 获批 LLM 13 / 内部 12 或 14 键）
    full_document_model_digest: str                          # 完整 ReportDocumentModel 规范摘要（覆盖全部 sections 结构载荷/标签/来源与全部披露位置原因）
    projected_document_model: ReportDocumentModel            # 经 C4 步骤 0 投影后的完整不可变模型（CLIENT_FACING 零 T3 原载荷与探针，不重复保存上游原始数据）
    final_html_bytes: bytes                                  # 最终全内嵌内容 HTML 字节（SHA-256 必等于 html_integrity_hash，零非内嵌外部引用，不含横幅）
    asset_delivery_mode: AssetDeliveryMode                   # 恒 INLINE_ONLY
    all_visible_content_inline_verified: bool                # 恒 True
    embedded_chart_manifest: tuple[EmbeddedChartEntry, ...]
    html_integrity_hash: str                                 # 64 位小写 SHA-256（== SHA-256(final_html_bytes)）
    template_id: str
    template_version: str
    schema_version: str
    ap_r26_execution_ref: str
    referenced_pinned_versions: tuple[str, ...]
    referenced_pinned_version_digests: tuple[PinnedRefDigestAnchor, ...]
    t1_disclosure_codes: tuple[str, ...]
    t2_disclosure_codes: tuple[str, ...]
    t3_suppression_manifest: tuple[T3SuppressionEntry, ...]
    generation_mode: GenerationMode
    generator_model_id: str | None = None
    prompt_version: str | None = None
    edit_audit_payload: ReportEditAuditPayload | None = None # 仅 C7A 编辑派生新 Draft 时非 None，随同一 WR 载体原子固化


@dataclass(frozen=True)
class ReportVersionRecord:
    """C6 经 M12 WR 持久化成功并验毕回执后形成的永久不可变草案权威记录（由 ReportDraftSavePayload + M12 权威分配字段组成）"""
    wr_record_namespace: WrRecordNamespace                   # 恒 REPORT_DRAFT
    report_pinned_version_ref: str                           # M12 WR 保存后分配的全局唯一非空固定引用
    report_type: ReportType                                  # POST_MARKET_REVIEW
    audience_view: AudienceView
    trade_date: date
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    report_version: str                                      # 显式调用方分配，构成自然键 (REPORT_DRAFT, report_type, audience_view, trade_date, report_version)
    parent_report_version_ref: str | None                    # 首次生成 None；C7A 编辑或重生成指向父版本
    report_gate_status: ReportGateStatus                     # 仅 GENERATED 或 PARTIAL_WITH_DISCLOSURE
    wr_save_status: SaveStatus                               # 恒 SaveStatus.SAVED
    approval_state: ApprovalState                            # 刚保存草案恒 NOT_APPROVED
    publish_state: PublishState                              # 刚保存草案恒 NOT_PUBLISHED
    viewing_surface_preview_banner_required: bool            # Draft 恒 True（查看面标识，不进入内容 HTML 字节）
    report_content_digest: str                               # M13-DIGEST-v1 64 位小写 SHA-256
    projected_document_model_ref: str                        # 绑定至同一不可变 WR 载体内的原受众投影模型固定句柄（如 "{report_pinned_version_ref}#projected_document_model"，零独立漂移、CLIENT_FACING 零 T3 原载荷与探针）
    projected_document_model_digest: str                     # 持久化的专用 PM 投影摘要（每次读取/编辑现场复核）
    full_document_model_digest: str                          # 持久化的完整 ReportDocumentModel 规范摘要（覆盖全部编辑稳定语义，防同 HTML 改模型数值/标签或替换模型引用）
    rendered_html_payload_ref: str                           # 绑定至同一不可变 WR 载体内的最终全内嵌 HTML 字节固定句柄（如 "{report_pinned_version_ref}#rendered_html"，支持独立恢复真实字节）
    asset_delivery_mode: AssetDeliveryMode                   # 恒 INLINE_ONLY
    all_visible_content_inline_verified: bool                # 恒 True
    embedded_chart_manifest: tuple[EmbeddedChartEntry, ...]
    html_integrity_hash: str                                 # 64 位小写 SHA-256（覆盖最终全内嵌内容 HTML 100% 可见内容）
    template_id: str
    template_version: str
    schema_version: str
    ap_r26_execution_ref: str                                # 强制绑定的 M14 AP-R26 固定结果集引用
    referenced_pinned_versions: tuple[str, ...]              # 永久锚定消费集合，绝不漂移 latest
    referenced_pinned_version_digests: tuple[PinnedRefDigestAnchor, ...]  # 逐引用摘要锚（含 target_scope_key；零 T3 原载荷与探针）
    t1_disclosure_codes: tuple[str, ...]
    t2_disclosure_codes: tuple[str, ...]
    t3_suppression_manifest: tuple[T3SuppressionEntry, ...]
    generation_mode: GenerationMode
    persisted_at: datetime                                   # M12 WR 保存后分配（不进入 M13-DIGEST-v1）
    generator_model_id: str | None = None
    prompt_version: str | None = None


@dataclass(frozen=True)
class ReportEditAuditRecord:
    """C7A 人工文字编辑不可变审计留痕（保存成功后绑定 M12 分配的 new_draft_pinned_ref）"""
    edit_id: str
    source_draft_pinned_ref: str
    new_draft_pinned_ref: str
    new_report_version: str
    audience_view: AudienceView
    editor_principal_id: str                                 # 经受控入口核验具备目标报告+受众独立编辑许可与对应读取许可
    edited_at: datetime                                      # aware datetime
    edited_synthesis_slots: tuple[str, ...]
    diff_summary: str
    domain_facts_unchanged_verified: bool = True             # 恒 True


@dataclass(frozen=True)
class UpstreamCorrectionReferral:
    """C7A 发现上游事实或研究结论错误时的只读纠偏转交单（转上游对应域 AP-R6 正式治理，绝不改报告掩盖上游错）"""
    referral_id: str
    report_pinned_version_ref: str
    target_module: str                                       # 经 M12 核验精确等于被锚定 target_upstream_pinned_ref 的真实 producer_module
    target_upstream_pinned_ref: str
    issue_description: str
    submitted_by: str
    submitted_at: datetime                                   # aware datetime


@dataclass(frozen=True)
class ApprovedSnapshotSavePayload:
    """C7B 向 M13M12WrCommitGuardPort.save_approval_snapshot_atomic 提交的保存前不可变待存载荷（不含 M12 保存后分配的 approved_snapshot_pinned_ref / wr_persisted_at / wr_commit_seq）"""
    wr_record_namespace: WrRecordNamespace                   # 恒 APPROVAL_SNAPSHOT
    approved_snapshot_version: str                           # 调用方显式分配（仅作唯一标识，无序语义）
    source_draft_pinned_ref: str                             # 单 Draft 至多对应 1 份 ApprovedSnapshotRecord
    report_type: ReportType                                  # 恒 POST_MARKET_REVIEW
    audience_view: AudienceView                              # 恒 CLIENT_FACING（INTERNAL_PREVIEW 永久禁批）
    trade_date: date
    report_gate_status: ReportGateStatus                     # 仅 GENERATED 或 PARTIAL_WITH_DISCLOSURE
    template_id: str
    template_version: str
    schema_version: str
    referenced_pinned_versions: tuple[str, ...]
    asset_delivery_mode: AssetDeliveryMode                   # 恒 INLINE_ONLY
    all_visible_content_inline_verified: bool                # 恒 True
    embedded_chart_manifest: tuple[EmbeddedChartEntry, ...]
    html_integrity_hash: str                                 # 与源 Draft 及实际交付全内嵌 HTML 字节 100% 恒等
    approved_html_bytes: bytes                               # 与源 Draft 逐字节恒等的不可变最终全内嵌 HTML 字节（原子随快照固定，支持独立只读恢复与 C7C 复核）
    approved_by: str                                         # 经受控入口核验的独立批准主体
    approved_at: datetime                                    # aware datetime（不入 M13-DIGEST-v1）
    stale_status_at_approval: StaleStatus                    # 新批准固化时恒为 StaleStatus.FRESH
    reviewed_rendered_html_confirmed: bool = True            # 恒 True
    approval_state: ApprovalState = ApprovalState.APPROVED_SNAPSHOT


@dataclass(frozen=True)
class ApprovedSnapshotRecord:
    """C7B 经可信 WR 生效点原子固化并验毕三条件+自洽门后形成的永久不可变批准快照权威记录"""
    wr_record_namespace: WrRecordNamespace                   # 恒 APPROVAL_SNAPSHOT
    approved_snapshot_pinned_ref: str                        # M12 WR 保存后分配
    approved_snapshot_version: str                           # 调用方显式分配（仅作唯一标识，无序语义）
    source_draft_pinned_ref: str                             # 单 Draft 至多对应 1 份 ApprovedSnapshotRecord
    report_type: ReportType                                  # 恒 POST_MARKET_REVIEW
    audience_view: AudienceView                              # 恒 CLIENT_FACING（INTERNAL_PREVIEW 永久禁批）
    trade_date: date
    report_gate_status: ReportGateStatus                     # 仅 GENERATED 或 PARTIAL_WITH_DISCLOSURE
    template_id: str
    template_version: str
    schema_version: str
    referenced_pinned_versions: tuple[str, ...]
    rendered_html_payload_ref: str                           # 绑定至同一不可变 WR 快照载体内的已批准最终 HTML 字节固定句柄（如 "{approved_snapshot_pinned_ref}#rendered_html"）
    asset_delivery_mode: AssetDeliveryMode                   # 恒 INLINE_ONLY
    all_visible_content_inline_verified: bool                # 恒 True
    embedded_chart_manifest: tuple[EmbeddedChartEntry, ...]
    html_integrity_hash: str                                 # 与源 Draft 及实际交付全内嵌 HTML 字节 100% 恒等
    approved_by: str                                         # 经受控入口核验的独立批准主体
    approved_at: datetime                                    # aware datetime
    wr_persisted_at: datetime                                # M12 WR 保存后分配的归一化 UTC 固化时间（唯一快照取代序主序）
    wr_commit_seq: int                                       # M12 WR 保存后分配的同维度单调固化序号（唯一快照取代序破平键；与版本号字符串及 mtime 无关）
    stale_status_at_approval: StaleStatus                    # 新批准固化时恒为 StaleStatus.FRESH
    reviewed_rendered_html_confirmed: bool = True            # 恒 True
    approval_state: ApprovalState = ApprovalState.APPROVED_SNAPSHOT


@dataclass(frozen=True)
class PublishAuthorizationSavePayload:
    """C7C 向 M13M12WrCommitGuardPort.save_publish_authorization_atomic 提交的保存前不可变待存载荷（不含 M12 保存后分配的 publish_id）"""
    wr_record_namespace: WrRecordNamespace                   # 恒 PUBLISH_AUTHORIZATION
    publish_version: str                                     # 调用方显式分配
    approved_snapshot_pinned_ref: str                        # 单快照至多发布 1 次
    report_type: ReportType                                  # 恒 POST_MARKET_REVIEW
    audience_view: AudienceView                              # 恒 CLIENT_FACING
    trade_date: date
    asset_delivery_mode: AssetDeliveryMode                   # 恒 INLINE_ONLY
    all_visible_content_inline_verified: bool                # 恒 True
    html_integrity_hash: str                                 # 发布现场复核与实际交付全内嵌 HTML 字节 100% 恒等
    published_by: str                                        # 经受控入口核验的独立发布主体
    published_at: datetime                                   # aware datetime（不入 M13-DIGEST-v1）
    publish_state: PublishState = PublishState.PUBLISHED
    stale_status_at_publish: StaleStatus = StaleStatus.FRESH


@dataclass(frozen=True)
class PublishAuthorizationRecord:
    """C7C 经可信 WR 一致生效点原子固化并验毕三条件+自洽门后形成的永久不可变发布授权权威记录"""
    wr_record_namespace: WrRecordNamespace                   # 恒 PUBLISH_AUTHORIZATION
    publish_id: str                                          # M12 WR 保存后分配
    publish_version: str                                     # 调用方显式分配
    approved_snapshot_pinned_ref: str                        # 单快照至多发布 1 次
    delivered_html_payload_ref: str                          # 锚定至已批准快照不可变最终 HTML 载体句柄（独立只读读取时须验 SHA-256 == html_integrity_hash）
    report_type: ReportType                                  # 恒 POST_MARKET_REVIEW
    audience_view: AudienceView                              # 恒 CLIENT_FACING
    trade_date: date
    asset_delivery_mode: AssetDeliveryMode                   # 恒 INLINE_ONLY
    all_visible_content_inline_verified: bool                # 恒 True
    html_integrity_hash: str                                 # 发布现场复核与实际交付全内嵌 HTML 字节 100% 恒等
    published_by: str                                        # 经受控入口核验的独立发布主体
    published_at: datetime                                   # aware datetime
    publish_state: PublishState = PublishState.PUBLISHED
    stale_status_at_publish: StaleStatus = StaleStatus.FRESH


@dataclass(frozen=True)
class WrCommitGuardReceipt:
    """M13M12WrCommitGuardPort 原子生效点保存回执（须同时通过基础三条件与生效点自洽门方可判 SAVED）"""
    save_receipt: SaveHandoverReceipt                        # 复用 M12 统一三条件回执
    wr_persisted_at: datetime | None = None                  # 批准/发布 SAVED 时须为非空 aware UTC
    wr_commit_seq: int | None = None                         # 批准 SAVED 时必填非空非 bool 整数（>= 0）；缺失即自洽门失败 → SAVE_FAILED
    commit_guard_verified: bool = False                      # 已调用写口却返回 False 时绝不倒推 NOT_ATTEMPTED / 零落盘，须按 SAVE_FAILED 留痕
    conflict_kind: WrCommitConflictKind | None = None        # 与 SAVED 并存即自洽门矛盾 → SAVE_FAILED；仅在 SAVE_FAILED ∧ commit_guard_verified==True ∧ pinned_version_ref is None 时映射冲突终态


@dataclass(frozen=True)
class ObjectHistoryQueryProjection:
    """单对象既有批准/发布历史完整性与合法空证明投影（防将读失败/空回执/不完整集合误判为 HA1/HP1 或 HA2/RP2）"""
    read_status: ArtifactStatus                              # 仅 COMPLETE 放行；FAILED 归技术故障；其余非 COMPLETE 残携记录一律拒识
    queried_target_ref: str                                  # 必须精确等于请求查询的 source_draft_pinned_ref 或 approved_snapshot_pinned_ref
    queried_namespace: WrRecordNamespace                     # APPROVAL_SNAPSHOT 或 PUBLISH_AUTHORIZATION
    complete_history_verified: bool                          # 必须为 True 正面证明返回无截断完整集合
    is_verified_empty_history: bool | None                   # COMPLETE ∧ complete_history_verified==True 时必为精确 bool 且与 len(records)==0 双向自洽
    records: tuple[ApprovedSnapshotRecord | PublishAuthorizationRecord, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class DimensionSnapshotOrderEntry:
    approved_snapshot_pinned_ref: str
    wr_persisted_at: datetime | None
    wr_commit_seq: int | None


@dataclass(frozen=True)
class DimensionSnapshotOrderProjection:
    """同 (report_type, audience_view, trade_date) 下所有已固化批准快照的 M12 WR 固化序投影（含维度回显与全集合完整性证明）"""
    report_type: ReportType                                  # 必须精确匹配查询维度 report_type
    audience_view: AudienceView                              # 必须精确匹配查询维度 audience_view
    trade_date: date                                         # 必须精确匹配查询维度 trade_date
    source_projection_provider: str                          # 恒 "M12_WR_SNAPSHOT_ORDER_PROJECTION"
    order_verifiable: bool                                   # False、维度错配、集合不完整、目标缺失、存在重复/平局或 latest 与最大值矛盾时，必 fail-closed 判序不可核验
    complete_dimension_set_verified: bool                    # 必须为 True 正面证明涵盖该维度全部已固化快照无漏列
    latest_snapshot_pinned_ref: str | None                   # 仅可核验且非空时有值，且必精确等于 entries 按 (wr_persisted_at_utc, wr_commit_seq) 唯一最大值
    entries: tuple[DimensionSnapshotOrderEntry, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ReportGenerationResponse:
    """M13.GENERATE_REPORT 统一对外返回信封（C1–C5 未保存诊断与 C6 已尝试 WR 保存失败信封物理互斥分离）"""
    report_gate_status: ReportGateStatus                     # GENERATED / PARTIAL_WITH_DISCLOSURE / BLOCKED_OR_INCOMPLETE / REPORT_FAILED
    wr_save_status: SaveStatus                               # SAVED / SAVE_FAILED / NOT_ATTEMPTED
    approval_state: ApprovalState                            # 生成入口恒 NOT_APPROVED
    publish_state: PublishState                              # 生成入口恒 NOT_PUBLISHED
    publish_eligibility: PublishEligibility                  # M13 受众对外交付资格域（严格区别于 M12 待存资格）：仅 CLIENT_FACING 且 WR SAVED 时按 gate 赋 PUBLISHABLE (GENERATED) / PUBLISHABLE_WITH_LIMITS (PARTIAL_WITH_DISCLOSURE)；INTERNAL_PREVIEW、未写 WR、阻断或失败恒 NOT_PUBLISHED
    draft_emitted: bool
    viewing_surface_preview_banner_required: bool            # 有效草稿恒 True；阻断/失败恒 False
    report_version_record: ReportVersionRecord | None        # 仅 WR SAVED 时非 None
    rendered_artifact: RenderedReportArtifact | None         # 仅 draft_emitted=True 时非 None
    wr_receipt: SaveHandoverReceipt | None                   # 发起 WR 保存时返回标准化回执；未发起为 None
    stale_projection: StaleCheckProjection | None            # WR 保存成功后挂载（唯一源自 M12_STALE_PROJECTION 并经完整绑定校验）
    diagnostic_result: ReportGateDiagnosticResult | None     # 仅 C1–C5 未发起 WR 的阻断/失败（wr_save_status == NOT_ATTEMPTED）时非 None；WR 保存失败时恒为 None
    wr_save_failure_envelope: ReportWrSaveFailureEnvelope | None = None  # 仅已发起 WR 保存却失败（wr_save_status == SAVE_FAILED）时非 None；未发起保存或保存成功时恒为 None
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ReportViewReadResponse:
    """M13.READ_REPORT_VIEW 统一只读查看返回信封（含经哈希复核的真实最终全内嵌 HTML 字节与可信模型载体恢复）"""
    display_outcome: ReadViewOutcome                         # 封闭枚举 ReadViewOutcome（含 BLOCKED_OR_INCOMPLETE / REPORT_FAILED / PERMISSION_DENIED 与 A.3b RP0 全 8 态，与附表 A.5 100% 一致）
    approval_state: ApprovalState | None
    publish_state: PublishState | None
    stale_projection: StaleCheckProjection | None
    viewing_surface_preview_banner_required: bool            # 未批准 Draft 恒 True；已批准快照 False
    superseded_advisory_code: SupersededAdvisoryCode | None = None  # 封闭枚举 SupersededAdvisoryCode（历史已发布/未发布旧快照只读取代提示）
    draft_record: ReportVersionRecord | None = None
    approved_snapshot: ApprovedSnapshotRecord | None = None
    publish_record: PublishAuthorizationRecord | None = None
    rendered_html_payload_ref: str | None = None             # 不可变 WR 渲染 HTML 载体句柄（无权或阻断/失败时恒 None）
    rendered_html_bytes: bytes | None = None                 # 仅授权合法读取且经现场 SHA-256 == html_integrity_hash 复核通过时返回真实最终全内嵌 HTML 字节（无权/阻断/失败恒 None）
    projected_document_model: ReportDocumentModel | None = None  # 仅授权合法读取 Draft 且经 full_document_model_digest 复核通过时返回完整不可变投影模型（无权/阻断/失败恒 None）
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ReportEditResponse:
    """M13.EDIT_SYNTHESIS_TEXT 统一对外返回信封"""
    outcome: EditActionOutcome
    wr_save_status: SaveStatus                               # EDIT_DRAFT_CREATED / REUSED 时 SAVED；写失败 SAVE_FAILED；前置/脱敏拒识 NOT_ATTEMPTED
    new_draft_record: ReportVersionRecord | None = None
    edit_audit_record: ReportEditAuditRecord | None = None
    wr_receipt: SaveHandoverReceipt | None = None
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class UpstreamCorrectionReferralResponse:
    """M13.CREATE_UPSTREAM_CORRECTION_REFERRAL 统一对外返回信封（纯只读纠偏转交，绝不修改报告或上游资产）"""
    outcome: ReferralActionOutcome
    referral: UpstreamCorrectionReferral | None = None       # 仅 REFERRAL_CREATED 时非 None
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ApprovedSnapshotResponse:
    """M13.APPROVE_SNAPSHOT 统一对外返回信封"""
    outcome: ApprovalActionOutcome
    wr_save_status: SaveStatus
    approved_snapshot: ApprovedSnapshotRecord | None = None
    idempotent_reused: bool = False
    stale_projection: StaleCheckProjection | None = None
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PublishAuthorizationResponse:
    """M13.PUBLISH_AUTHORIZATION 统一对外返回信封"""
    outcome: PublishActionOutcome
    wr_save_status: SaveStatus
    publish_record: PublishAuthorizationRecord | None = None
    idempotent_reused: bool = False
    stale_projection: StaleCheckProjection | None = None
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class StaleProjectionCheckResponse:
    """M13.CHECK_STALE_PROJECTION 统一对外返回信封（只读零写副作用）"""
    outcome: StaleCheckActionOutcome
    stale_projection: StaleCheckProjection | None = None     # 仅 STALE_PROJECTION_RETURNED 时非 None
    error_codes: tuple[M13DiagnosticCode, ...] = ()          # 封闭枚举 M13DiagnosticCode
    diagnostics: tuple[Diagnostic, ...] = ()
