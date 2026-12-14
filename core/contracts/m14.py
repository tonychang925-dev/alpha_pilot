"""AlphaPilot Phase 1A M14 盘后复盘装配合同 DTO（Contract v0.1，WS-01）。

逐字抽取自 04-Contracts/AP-PHASE1A-M14-CONTRACT-v0.1.md（1414 行，
SHA-256 0fc2efc1659b66db646e3830626309aeeb79ecb5a7ff6822d8c5e1bf28e19569）
§2.1/§2.2/§2.3/§3.1/§2.5 的 python 代码块（§3.1 置于 §2.5 前，仅因
§2.5 Protocol 引用 §3.1 类型；内容未改）。文件头字面自标 DRAFT/
NOT_FROZEN「不授权代码开发」，派单（Mira #15 评论 7637995926）明言
字面残留、以 Tony 冻结合并为准；争议登记不自裁，同 M12/M13 先例。
本文件只有合同枚举/DTO/Protocol，零业务逻辑、零 SQL、零 fallback。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from types import MappingProxyType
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
    VerifiedCallerPrincipal,
    WritePortKind,
)

CONTRACT_VERSION_M14 = "M14-v0.1"
DIGEST_SCHEMA_VERSION_M14 = "M14-DIGEST-v1"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
PRODUCER_MODULE_M14 = "M14"

# 与 M13 Contract v0.1 §5.2 (M13-GV-01) 及 OPEN-M13-10 / OPEN-M14-01 对齐的唯一 CW artifact_kind 常量
M14_CW_ARTIFACT_KIND_AP_R26 = "AP_R26_POST_MARKET_RESULT_SET"
FULL_MARKET_UNFILTERED_SCOPE = "FULL_MARKET_UNFILTERED"
MARKET_WIDE_SCOPE_KEY = "MARKET_WIDE"
LIVE_MAINLINES_ALL_SENTINEL_SCOPE_KEY = "LIVE_MAINLINES_ALL"
SUBJECTS_ALL_SENTINEL_SCOPE_KEY = "SUBJECTS_ALL"

# 反隐式 latest 通配词封闭集（与 M12 / M13 100% 一致）
FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset({
    "latest", "current", "newest", "head", "default", "*",
})

# 首期永久禁入的延期策略、Phase 1B 应用与历史运营门控标识
FORBIDDEN_PHASE1A_RECIPE_OR_GATE_TOKENS: frozenset[str] = frozenset({
    "PRE_MARKET_BRIEFING",
    "REALTIME_INTELLIGENCE",
    "INSTANT_RESEARCH",
    "AP_R44_WEAK_TO_STRONG",
    "AP_R45_ONE_TO_TWO",
    "AP_R46_POOL_COMPARISON",
    "PMR_00_LEGACY_COMPAT",
    "SCHEDULE_GATE_1815",
    "SCHEDULE_GATE_1845",
    "SCHEDULE_GATE_2100",
    "FILE_BACKFILL_PREREQUISITE",
})


class RecipeKind(str, Enum):
    """Phase 1A 获准研究方案类别封闭两态"""
    DEFAULT_POST_MARKET_RECIPE = "DEFAULT_POST_MARKET_RECIPE"
    A12_PARAM_COMPARE = "A12_PARAM_COMPARE"


class M14ScopeTag(str, Enum):
    """M12 CW 隔离作用域标签封闭两态（与 RecipeKind 强制双射绑定；对齐 M13 Contract v0.1 §2.4）"""
    DEFAULT_POST_MARKET_RECIPE = "DEFAULT_POST_MARKET_RECIPE"
    A12_PARAM_COMPARE_EXPERIMENT = "A12_PARAM_COMPARE_EXPERIMENT"


# RecipeKind ↔ M14ScopeTag 强制双射映射表（违背即 MA3 拒识 BLOCKED）
RECIPE_KIND_TO_SCOPE_TAG: Mapping[RecipeKind, M14ScopeTag] = {
    RecipeKind.DEFAULT_POST_MARKET_RECIPE: M14ScopeTag.DEFAULT_POST_MARKET_RECIPE,
    RecipeKind.A12_PARAM_COMPARE: M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT,
}


class RecipeApprovalStatus(str, Enum):
    APPROVED = "APPROVED"
    UNAPPROVED = "UNAPPROVED"
    RETIRED = "RETIRED"


class DeclaredNodeRole(str, Enum):
    """声明角色封闭四态（阶段4最小增补，Mira #15 7686719373 明文确认）。

    REQUIRED_IN_RECIPE 与 CRITICALITY_UNDECIDED_OPEN 写死归 N_core；仅
    OPTIONAL_IN_RECIPE 归 N_opt。RESTRICTED_DISCLOSURE_ONLY 只许 CW audit
    披露引用（AuditOnlyPinnedRefEntry），永不进 ApprovedRecipeNodeSpec、
    recipe、manifest（AssemblyNodeExecutionRecord）或 slot policy，不计入
    N_core/N_opt；本模块构造面拒识 recipe 节点、recipe 与 manifest 误用。
    slot policy DTO 无角色字段，其槽集拒识由登记同源构造与 M13/verifier
    按登记核心槽集承担（后续包落点，合同层不可达）。
    """
    REQUIRED_IN_RECIPE = "REQUIRED_IN_RECIPE"
    OPTIONAL_IN_RECIPE = "OPTIONAL_IN_RECIPE"
    CRITICALITY_UNDECIDED_OPEN = "CRITICALITY_UNDECIDED_OPEN"
    RESTRICTED_DISCLOSURE_ONLY = "RESTRICTED_DISCLOSURE_ONLY"


class NodeScopeCardinality(str, Enum):
    """预期适用节点对象展开基数约束（定义对象集合来源、展开规则、唯一键与双向核对；与 M13 Contract §2.3 对齐）"""
    MARKET_WIDE = "MARKET_WIDE"
    PER_LIVE_MAINLINE = "PER_LIVE_MAINLINE"
    PER_SUBJECT_OBJECT = "PER_SUBJECT_OBJECT"


class SubjectUniverseSourceKind(str, Enum):
    """PER_SUBJECT_OBJECT 节点对象全集的权威固定来源封闭两态（严禁来自 TMP / latest 或运行时自由拼装）"""
    UPSTREAM_FIXED_ARTIFACT = "UPSTREAM_FIXED_ARTIFACT"
    IMPLICATED_RS05_SNAPSHOT = "IMPLICATED_RS05_SNAPSHOT"


class SubjectUniverseCompletenessProofKind(str, Enum):
    """UPSTREAM_FIXED_ARTIFACT 处于 PARTIAL 态时证明目标对象字段全集完整的独立证明类型封闭两态（零自由文本）"""
    FIELD_COMPLETENESS_ATTESTATION = "FIELD_COMPLETENESS_ATTESTATION"  # 上游固定产物内显式绑定目标 subject_id_field_path 的独立字段级完整性凭证
    CLOSED_COMPLETENESS_PREDICATE = "CLOSED_COMPLETENESS_PREDICATE"    # 已注册版本化确定性封闭谓词（按 64 位小写 SHA-256 摘要锚定）


class A12ParamValueType(str, Enum):
    """A12 封闭可执行参数值类型集合（严格类型匹配，零隐式强转；严禁以二进制 float 表达精确数值边界）"""
    BOOL = "BOOL"
    INT = "INT"
    DECIMAL = "DECIMAL"
    STR = "STR"
    DATE = "DATE"
    DATETIME_UTC = "DATETIME_UTC"
    VERSIONED_SCHEMA_OBJECT = "VERSIONED_SCHEMA_OBJECT"


class A12DomainKind(str, Enum):
    """A12 封闭可执行值域表达种类四态（取代自由文本描述；未知/冲突/不完整一律 fail-closed）"""
    ENUM_SET = "ENUM_SET"
    NUMERIC_RANGE = "NUMERIC_RANGE"
    BOOL_DOMAIN = "BOOL_DOMAIN"
    VERSIONED_SCHEMA = "VERSIONED_SCHEMA"


class A12BoundInclusivity(str, Enum):
    """NUMERIC_RANGE 上下界开闭封闭两态（显式必填，禁止缺省省略）"""
    INCLUSIVE = "INCLUSIVE"
    EXCLUSIVE = "EXCLUSIVE"


class AssemblyEdgeClass(str, Enum):
    """三类依赖边严格分类封闭集"""
    WHOLE_NODE_PREREQUISITE = "WHOLE_NODE_PREREQUISITE"
    DOMAIN_LOCAL = "DOMAIN_LOCAL"
    OPTIONAL = "OPTIONAL"


class LiveAnchorVerdict(str, Enum):
    """全市场无缩小过滤 RS-05(REGISTRY_LIVE_IDENTITY) 主锚五态封闭裁定"""
    VERIFIED_HAS_LIVE = "VERIFIED_HAS_LIVE"
    VERIFIED_ZERO_LIVE = "VERIFIED_ZERO_LIVE"
    LIVE_SNAPSHOT_UNKNOWN = "LIVE_SNAPSHOT_UNKNOWN"
    ANCHOR_BLOCKED = "ANCHOR_BLOCKED"
    ANCHOR_FAILED = "ANCHOR_FAILED"


class ImplicatedAnchorVerdict(str, Enum):
    """其余真正涉案 RS-05 快照锚四态封闭裁定"""
    ANCHOR_COMPLETE = "ANCHOR_COMPLETE"
    ANCHOR_UNKNOWN = "ANCHOR_UNKNOWN"
    ANCHOR_BLOCKED = "ANCHOR_BLOCKED"
    ANCHOR_FAILED = "ANCHOR_FAILED"


class NodeAssemblyDisposition(str, Enum):
    """单节点装配处置 21 态封闭集（原 19 态 + 阶段4两态，Mira #15 7686719373）（与冻结设计 §3.2 及附表 A.2 100% 同构，零表外自由字符串）"""
    # 前置适用跳过（2 态，最高优先 S1 > S2）
    SKIPPED_VERIFIED_ZERO_LIVE = "SKIPPED_VERIFIED_ZERO_LIVE"
    SKIPPED_OPTIONAL_NOT_ENABLED = "SKIPPED_OPTIONAL_NOT_ENABLED"
    # 调用前依赖短路与未知 Live 入口前置依赖诊断（3 态，零调用、零 RW）
    UPSTREAM_DEPENDENCY_FAILED = "UPSTREAM_DEPENDENCY_FAILED"
    UPSTREAM_DEPENDENCY_BLOCKED = "UPSTREAM_DEPENDENCY_BLOCKED"
    UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED = "UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED"
    # 新执行路径及调用后封顶守卫（8 态）
    NODE_EXECUTED_VALID_SAVED = "NODE_EXECUTED_VALID_SAVED"
    NODE_EXECUTED_UNKNOWN_OR_NE_SAVED = "NODE_EXECUTED_UNKNOWN_OR_NE_SAVED"
    NODE_EXECUTED_CAP_VIOLATION_BLOCKED = "NODE_EXECUTED_CAP_VIOLATION_BLOCKED"
    NODE_EXECUTED_BLOCKED_SAVED = "NODE_EXECUTED_BLOCKED_SAVED"
    NODE_EXECUTED_FAILED_SAVED_AUDIT = "NODE_EXECUTED_FAILED_SAVED_AUDIT"
    NODE_UNSAVED_NOT_PUBLISHED = "NODE_UNSAVED_NOT_PUBLISHED"
    NODE_EXECUTION_FAILED_UNSAVED = "NODE_EXECUTION_FAILED_UNSAVED"
    NODE_RW_SAVE_FAILED = "NODE_RW_SAVE_FAILED"
    # 显式复用既有固定版本路径（6 态，零新写 RW、绝不回退重算）
    NODE_REUSED_PINNED_VALID = "NODE_REUSED_PINNED_VALID"
    NODE_REUSED_PINNED_UNKNOWN_OR_NE = "NODE_REUSED_PINNED_UNKNOWN_OR_NE"
    NODE_REUSED_PINNED_BLOCKED_AUDIT = "NODE_REUSED_PINNED_BLOCKED_AUDIT"
    NODE_REUSED_PINNED_FAILED_AUDIT = "NODE_REUSED_PINNED_FAILED_AUDIT"
    NODE_REUSED_PINNED_REJECTED = "NODE_REUSED_PINNED_REJECTED"
    NODE_REUSED_PINNED_READ_FAILED = "NODE_REUSED_PINNED_READ_FAILED"
    # 阶段4（Mira #15 7686719373）：前者仅 attestation 已证明的
    # SKIPPED_LIVE_EXISTING 分区（manifest 内、无 ref）；后者仅硬锚
    # CW audit entry（永不进 manifest）。其他无 ref 核心记录仍阻断，
    # 该校验在 M14 引擎 validate_manifest（后续包）。
    SKIPPED_LIVE_EXISTING_AUTHORITATIVE = "SKIPPED_LIVE_EXISTING_AUTHORITATIVE"
    RESTRICTED_PINNED_DISCLOSURE_AUDIT = "RESTRICTED_PINNED_DISCLOSURE_AUDIT"


class M14DiagnosticCode(str, Enum):
    """M14 规范错误、阻断、隔离与审计诊断码全量封闭集（与 §3.3 原因码表严格 1:1 映射）"""
    # MA1: 请求、上下文、口径、反 latest 与首期禁入载荷
    M14_INVALID_REQUEST_OR_CONTEXT = "M14_INVALID_REQUEST_OR_CONTEXT"
    M14_INVALID_CUTOFF = "M14_INVALID_CUTOFF"
    M14_INVALID_READ_SEMANTICS = "M14_INVALID_READ_SEMANTICS"
    M14_IMPLICIT_LATEST_OR_TMP_FORBIDDEN = "M14_IMPLICIT_LATEST_OR_TMP_FORBIDDEN"
    M14_FORBIDDEN_SCHEDULE_OR_BACKFILL_GATE = "M14_FORBIDDEN_SCHEDULE_OR_BACKFILL_GATE"
    M14_DEFERRED_STRATEGY_OR_PHASE1B_FORBIDDEN = "M14_DEFERRED_STRATEGY_OR_PHASE1B_FORBIDDEN"
    M14_CORE_RULE_OVERRIDE_FORBIDDEN = "M14_CORE_RULE_OVERRIDE_FORBIDDEN"
    # MA2 / A13 / 委派权限守卫
    M14_PERMISSION_DENIED = "M14_PERMISSION_DENIED"
    M14_READONLY_MODE_WRITE_DENIED = "M14_READONLY_MODE_WRITE_DENIED"
    M14_FORMAL_CMD_BOUNDARY_VIOLATION = "M14_FORMAL_CMD_BOUNDARY_VIOLATION"
    M14_DELEGATION_UNAUTHORIZED = "M14_DELEGATION_UNAUTHORIZED"
    M14_CROSS_PRINCIPAL_EDGE_REPLAY_DENIED = "M14_CROSS_PRINCIPAL_EDGE_REPLAY_DENIED"
    # MA3 / A12 方案与单参数对比守卫
    M14_RECIPE_UNAPPROVED_OR_UNKNOWN = "M14_RECIPE_UNAPPROVED_OR_UNKNOWN"
    M14_SCOPE_TAG_RECIPE_MISMATCH = "M14_SCOPE_TAG_RECIPE_MISMATCH"
    M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION = "M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION"
    M14_INVALID_A12_PARAM_SPEC = "M14_INVALID_A12_PARAM_SPEC"
    M14_A12_BASELINE_READ_FAILED = "M14_A12_BASELINE_READ_FAILED"
    M14_A12_BASELINE_UNSAVED_OR_INVALID = "M14_A12_BASELINE_UNSAVED_OR_INVALID"
    M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH = "M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH"
    # RS-05 正式历史锚定与跳过/未知 Live 诊断
    M14_RS05_ANCHOR_READ_FAILED = "M14_RS05_ANCHOR_READ_FAILED"
    M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE = "M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE"
    M14_RS05_LIVE_FILTER_SCOPE_VIOLATION = "M14_RS05_LIVE_FILTER_SCOPE_VIOLATION"
    M14_VERIFIED_ZERO_LIVE_SKIP = "M14_VERIFIED_ZERO_LIVE_SKIP"
    M14_OPTIONAL_NODE_NOT_ENABLED = "M14_OPTIONAL_NODE_NOT_ENABLED"
    M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED = "M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED"
    # 单节点执行、封顶守卫、复用与清单完整性
    M14_UPSTREAM_DEPENDENCY_FAILED = "M14_UPSTREAM_DEPENDENCY_FAILED"
    M14_UPSTREAM_DEPENDENCY_BLOCKED = "M14_UPSTREAM_DEPENDENCY_BLOCKED"
    M14_NODE_CAP_VIOLATION_BLOCKED = "M14_NODE_CAP_VIOLATION_BLOCKED"
    M14_NODE_UNSAVED_NOT_PUBLISHED = "M14_NODE_UNSAVED_NOT_PUBLISHED"
    M14_NODE_EXECUTION_FAILED_UNSAVED = "M14_NODE_EXECUTION_FAILED_UNSAVED"
    M14_NODE_RW_SAVE_FAILED = "M14_NODE_RW_SAVE_FAILED"
    M14_REUSED_PINNED_READ_FAILED = "M14_REUSED_PINNED_READ_FAILED"
    M14_REUSED_PINNED_REJECTED = "M14_REUSED_PINNED_REJECTED"
    M14_SLOT_SCOPE_UNIQUENESS_VIOLATION = "M14_SLOT_SCOPE_UNIQUENESS_VIOLATION"  # 方案清单或 result_set_manifest 违背 (slot_id, target_scope_key) 唯一性（含不同 node_id 碰撞同 slot 同 scope）
    M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION = "M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION"  # (node_id, target_scope_key) 重复、三种 scope_cardinality 双向覆盖缺/多/重、空集或 FAILED/BLOCKED/UNKNOWN 源分支违背唯一哨兵/零具体对象/节点状态/零正向消费断言、缺必需节点或 |N_core|==0
    M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID = "M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID"  # PER_SUBJECT_OBJECT 上游固定产物 PARTIAL 且无通过核验的独立字段级完整性证明、源产物六项逐项绑定错配、或 subject_id_field_path 语法/解析 fail-closed（缺失/null/类型错/重复规范化 ID/截断/无法证明完整）
    M14_SLOT_CRITICALITY_LIST_UNAPPROVED = "M14_SLOT_CRITICALITY_LIST_UNAPPROVED"
    # M14-DIGEST-v1 与 M12 CW 持久化交接
    M14_DIGEST_CANONICALIZATION_FAILED = "M14_DIGEST_CANONICALIZATION_FAILED"
    M12_DIGEST_VERIFIER_UNFROZEN = "M12_DIGEST_VERIFIER_UNFROZEN"
    M12_VERSION_CONFLICT = "M12_VERSION_CONFLICT"
    M12_DIGEST_PAYLOAD_MISMATCH = "M12_DIGEST_PAYLOAD_MISMATCH"
    M14_CW_SAVE_FAILED = "M14_CW_SAVE_FAILED"
    M14_M13_HANDOFF_GATED_OPEN_M14_01 = "M14_M13_HANDOFF_GATED_OPEN_M14_01"
    # 阶段4七码（Mira #15 7686719373）：reused 三码对应 R5/R6/R7，
    # R7（M14_REUSED_PINNED_VALID）只进 record diagnostic、不进 gaps。
    M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE = "M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE"
    M14_REUSED_PINNED_BLOCKED_AUDIT = "M14_REUSED_PINNED_BLOCKED_AUDIT"
    M14_REUSED_PINNED_UNKNOWN_OR_NE = "M14_REUSED_PINNED_UNKNOWN_OR_NE"
    M14_REUSED_PINNED_VALID = "M14_REUSED_PINNED_VALID"
    M14_RESTRICTED_PINNED_DISCLOSURE = "M14_RESTRICTED_PINNED_DISCLOSURE"
    M14_OPTIONAL_MODULE_NOT_SUPPLIED = "M14_OPTIONAL_MODULE_NOT_SUPPLIED"
    M14_NO_SUPPLY_PORT_DISCLOSURE = "M14_NO_SUPPLY_PORT_DISCLOSURE"


@dataclass(frozen=True)
class M14VerifiedCallerPrincipal:
    """由受控调用入口绑定的 M14 装配执行主体（严禁从请求载荷自填或覆写）"""
    m12_principal: VerifiedCallerPrincipal                   # 必须满足 caller_kind==APP_WORKSHOP_RUNNER, allowed_write_ports <= {CW}, allowed_producer_modules=={"M14"}
    allowed_recipe_kinds: frozenset[RecipeKind] = frozenset()  # 允许执行的方案类别封闭子集（默认空集 fail-closed）
    allowed_plan_ids: frozenset[str] = frozenset()           # 必须与 m12_principal.allowed_plan_ids 一致，默认空集 fail-closed
    delegation_policy_frozen: bool = False                   # OPEN-M14-04 经 Owner 冻结前恒 False；未冻结禁委派新执行写 RW
    delegation_policy_version: str | None = None             # delegation_policy_frozen==True 时必填非空非空白版本
    delegation_authorized_modules: frozenset[str] = frozenset()  # 允许按受控委派触发的核心能力模块白名单；未冻结恒 frozenset()
    open_m14_01_alignment_frozen: bool = False               # OPEN-M14-01 / OPEN-M13-10 经 Owner 冻结闭合前恒 False（控制 m13_handoff_ready）


@dataclass(frozen=True)
class CapabilityVersionSpec:
    """单个被装配能力模块的预期合同版本与规则版本绑定"""
    module_id: str                                           # 如 "M02" / "M03" / "M05" / "M09" / "M10" / "M11"
    contract_version: str                                    # 非空非空白
    rule_version: str                                        # 非空非空白


@dataclass(frozen=True)
class SubjectUniverseFieldCompletenessSpec:
    """UPSTREAM_FIXED_ARTIFACT 处于 PARTIAL 态时证明目标 subject_id_field_path 字段全集完整的独立凭证/封闭谓词规格（未声明、冲突、未注册或核验失败一律 fail-closed）"""
    proof_kind: SubjectUniverseCompletenessProofKind
    # 仅 FIELD_COMPLETENESS_ATTESTATION 必填（CLOSED_COMPLETENESS_PREDICATE 时恒 None）
    attestation_field_path: str | None = None                # 遵循 §2.4.1 纯点分确定性标量路径语法（禁含 []）
    attestation_expected_value: Any = None                   # 仅允许 exact bool True 或非空非空白精确 str 常量（严禁 None 或模糊匹配）
    attestation_target_path_binding: str | None = None       # 必须逐字符等于对应 SubjectUniverseSourceSpec.subject_id_field_path（防跨字段张冠李戴）
    # 仅 CLOSED_COMPLETENESS_PREDICATE 必填（FIELD_COMPLETENESS_ATTESTATION 时恒 None）
    predicate_id: str | None = None                          # 非空非空白，禁 latest
    predicate_version: str | None = None                     # 非空非空白，禁 latest
    predicate_digest: str | None = None                      # 64 位小写 SHA-256（锚定已注册确定性封闭谓词定义）


@dataclass(frozen=True)
class SubjectUniverseSourceSpec:
    """PER_SUBJECT_OBJECT 节点对象全集的静态固定来源声明（F-02：用于上游产物六项绑定、完整性准入、确定性路径解析与双向核对）"""
    source_kind: SubjectUniverseSourceKind                   # UPSTREAM_FIXED_ARTIFACT 或 IMPLICATED_RS05_SNAPSHOT
    source_node_id: str | None = None                        # UPSTREAM_FIXED_ARTIFACT 时必填（指向本方案内上游固定成果节点，禁自引用/成环）；IMPLICATED_RS05_SNAPSHOT 时恒 None
    source_producer_module: str | None = None                # UPSTREAM_FIXED_ARTIFACT 时必填（非空非空白，须精确等于 source_node_id 声明的 producer_module）；IMPLICATED_RS05_SNAPSHOT 时恒 None
    source_target_scope_key: str | None = None               # UPSTREAM_FIXED_ARTIFACT 时必填（非空非空白、禁通配/latest，精确绑定源产物范围键如 "MARKET_WIDE"）；IMPLICATED_RS05_SNAPSHOT 时恒 None
    source_rs05_domain: SnapshotDomain | None = None         # IMPLICATED_RS05_SNAPSHOT 时必填（且须列于 implicated_rs05_domains）；UPSTREAM_FIXED_ARTIFACT 时恒 None
    source_artifact_kind: str = ""                           # 预期上游固定成果/快照类型标识（非空非空白；UPSTREAM_FIXED_ARTIFACT 时须精确等于 source_node_id 声明的 artifact_kind）
    subject_id_field_path: str = ""                          # 遵循 §2.4.1 确定性 EBNF 路径语法的对象 ID 全集提取路径（非空非空白；提取期严禁静默去重）
    field_completeness_proof: SubjectUniverseFieldCompletenessSpec | None = None  # 可选；仅 UPSTREAM_FIXED_ARTIFACT 处于 PARTIAL 态准入时必需且须通过独立核验；IMPLICATED_RS05_SNAPSHOT 时恒 None


@dataclass(frozen=True)
class ApprovedRecipeNodeSpec:
    """静态获准方案中的单个预期装配节点声明（供两层唯一性、三种 scope_cardinality 全集双向核对及与 M13 槽位对齐核验）"""
    node_id: str                                             # 全局唯一非空节点标识（如 "M02_MARKET_ENV" / "M05_CANDIDATE" / "M09_E1"）
    slot_id: str                                             # 非空非空白，对齐 M13 Contract ApprovedSlotCriticalityEntry.slot_id；展开后 (slot_id, target_scope_key) 强制全局唯一
    track_id: str                                            # 五条真实依赖支路标识（TRACK_1_MARKET ~ TRACK_5_POOL）
    producer_module: str                                     # 所属唯一生产者模块（"M02" ~ "M11"）
    entry_kind: str                                          # 公开入口标识（如 "M09_E1_SINGLE_MAINLINE_CYCLE" / "M11_E2_INDEPENDENT_TWO_BOARD"）
    artifact_kind: str                                       # 对齐 M12 / M13 预期 artifact_kind
    declared_role: DeclaredNodeRole                          # REQUIRED_IN_RECIPE / OPTIONAL_IN_RECIPE / CRITICALITY_UNDECIDED_OPEN
    scope_cardinality: NodeScopeCardinality                  # MARKET_WIDE / PER_LIVE_MAINLINE / PER_SUBJECT_OBJECT（按 §2.4.1 展开与双向核对）
    requires_verified_live_mainlines: bool                   # True 表示 0 Live 日恒命中 S1、LIVE_SNAPSHOT_UNKNOWN 命中入口级无调用守卫
    enabled_by_recipe: bool = True                           # 仅 OPTIONAL_IN_RECIPE 可为 False（未启用标 SKIPPED_OPTIONAL_NOT_ENABLED 归 NO1 中性）
    implicated_rs05_domains: tuple[SnapshotDomain, ...] = () # 该节点真实依赖的 RS-05 域（如 M11-E2 必含 OBSERVATION_POOL_T_MINUS_1）
    subject_universe_source: SubjectUniverseSourceSpec | None = None  # 仅 PER_SUBJECT_OBJECT 必填；MARKET_WIDE / PER_LIVE_MAINLINE 恒 None

    def __post_init__(self) -> None:
        if self.declared_role is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY:
            raise ValueError(
                "RESTRICTED_DISCLOSURE_ONLY is CW audit only and must "
                "never appear in ApprovedRecipeNodeSpec/recipe")


@dataclass(frozen=True)
class A12NumericRangeConstraint:
    """A12 数值上下界封闭可执行约束（仅用于 INT / DECIMAL；严禁 float / NaN / Inf；min/max 与开闭显式必填且不得构成空集或冲突）"""
    min_value: int | Decimal                                 # 必填下界（INT 必为 exact int[非 bool]；DECIMAL 必为有限 Decimal）
    max_value: int | Decimal                                 # 必填上界（同 value_type；必满足 min_value <= max_value，任一端 EXCLUSIVE 必严格 min_value < max_value，INT 双 EXCLUSIVE 必 max_value - min_value >= 2）
    min_inclusive: A12BoundInclusivity                       # 显式必填 INCLUSIVE / EXCLUSIVE（禁默认省略）
    max_inclusive: A12BoundInclusivity                       # 显式必填 INCLUSIVE / EXCLUSIVE（禁默认省略）
    step: int | Decimal | None = None                        # 可选正向步进（非 None 时必须 > 0 且类型与 value_type 一致，校验 (val - min_value) % step == 0）


@dataclass(frozen=True)
class A12VersionedSchemaConstraint:
    """A12 版本化可执行 Schema 约束（无已注册确定性校验器、版本未知或摘要缺失一律 fail-closed）"""
    schema_id: str                                           # 非空非空白，禁 latest
    schema_version: str                                      # 非空非空白，禁 latest
    schema_digest: str                                       # 64 位小写 SHA-256（锚定冻结 Schema 规范）


@dataclass(frozen=True)
class A12ExecutableValueDomainSpec:
    """A12 封闭可执行参数取值域规格（取代自由文本描述；不定义具体业务参数，任意字段缺失/未知/类型冲突/空集/不可判定一律 fail-closed）"""
    domain_kind: A12DomainKind                               # ENUM_SET / NUMERIC_RANGE / BOOL_DOMAIN / VERSIONED_SCHEMA
    value_type: A12ParamValueType                            # 封闭强类型声明（严格匹配，零隐式强转）
    unit: str | None = None                                  # 计量单位封闭标识（无量纲恒 None；非 None 时非空非空白且仅允许同单位精确匹配，禁止未声明隐式换算）
    allowed_enum_values: tuple[Any, ...] = ()                # 仅 ENUM_SET 必填非空；每项必须严格符合 value_type 且规范化后互异
    numeric_range: A12NumericRangeConstraint | None = None   # 仅 NUMERIC_RANGE 必填（且 value_type ∈ {INT, DECIMAL}）；其余恒 None
    allowed_bool_values: tuple[bool, ...] = ()               # 仅 BOOL_DOMAIN 必填非空子集（且 value_type == BOOL，元素必为 exact bool 且去重）；其余恒 ()
    versioned_schema: A12VersionedSchemaConstraint | None = None  # 仅 VERSIONED_SCHEMA 必填（且 value_type == VERSIONED_SCHEMA_OBJECT）；其余恒 None


@dataclass(frozen=True)
class ApprovedA12ParamRule:
    """单条获准 A12 应用层参数白名单条目（OPEN-M14-03 冻结后由 Owner 批准填入，严禁自创具体业务参数或阈值）"""
    param_name: str                                          # 非空非空白应用层筛选/组合参数名（白名单内全局唯一）
    value_domain: A12ExecutableValueDomainSpec               # 封闭可执行取值域规格（零自由文本描述）
    mutates_layer_b_core_rule: bool = False                  # 恒必须为 False（任何企图改动 Layer B 核心规则者一律拒识）


@dataclass(frozen=True)
class ApprovedA12ParamWhitelistPolicy:
    """OPEN-M14-03 获准 A12 单参数对比白名单策略（未冻结前 is_frozen=False，全部 A12 实验变更 fail-closed 拒识）"""
    policy_version: str | None = None
    is_frozen: bool = False                                  # OPEN-M14-03 经 Owner 冻结前恒 False
    allowed_params: tuple[ApprovedA12ParamRule, ...] = ()    # 冻结前恒 ()


@dataclass(frozen=True)
class ApprovedRecipeDescriptor:
    """静态获准研究方案描述符（只读策略引用，零默认方案回退）"""
    plan_id: str                                             # 非空非空白
    plan_version: str                                        # 非空非空白
    recipe_kind: RecipeKind                                  # DEFAULT_POST_MARKET_RECIPE 或 A12_PARAM_COMPARE
    scope_tag: M14ScopeTag                                   # 必须满足 scope_tag == RECIPE_KIND_TO_SCOPE_TAG[recipe_kind]
    approval_status: RecipeApprovalStatus                    # 仅 APPROVED 放行
    slot_criticality_list_approved: bool                     # OPEN-M14-02 获准槽位清单是否已获 Owner 冻结（False 必入 NC2 禁认 COMPLETE）
    declared_capability_versions: tuple[CapabilityVersionSpec, ...]  # 按 module_id 唯一
    declared_nodes: tuple[ApprovedRecipeNodeSpec, ...]       # 静态声明节点清单（node_id 全局唯一非空；方案清单层强制禁止静态可证 (slot_id, target_scope_key) 碰撞，运行期展开与 manifest 层双重强制 (node_id, target_scope_key) 与 (slot_id, target_scope_key) 唯一）
    live_re_eval_m06_m07_enabled: bool = False               # 在位主线 M06/M07 重评显式开关，OPEN-M14-02 未批前默认 False
    a12_whitelist_policy: ApprovedA12ParamWhitelistPolicy = ApprovedA12ParamWhitelistPolicy()
    a12_baseline_plan_id: str | None = None                  # 仅 A12_PARAM_COMPARE 必填；DEFAULT 时恒 None
    a12_baseline_plan_version: str | None = None             # 仅 A12_PARAM_COMPARE 必填；DEFAULT 时恒 None

    def __post_init__(self) -> None:
        # 节点构造面已拒识；此处再核，防绕过构造的节点对象进入 recipe。
        # 畸形集合（None/非元组）留引擎 MA3 以 BLOCKED 处置，合同不抛
        # TypeError 冒充校验。
        if not isinstance(self.declared_nodes, (tuple, list)):
            return
        for node in self.declared_nodes:
            if getattr(node, "declared_role", None) is \
                    DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY:
                raise ValueError(
                    "RESTRICTED_DISCLOSURE_ONLY must never appear in a recipe")


@dataclass(frozen=True)
class ExplicitInputBatchBinding:
    """运行期显式外部输入批次凭证（透传供 Layer B 经 M01 公开读口消费，绝不隐式 latest 或文件回填）"""
    batch_key: str                                           # 如 "jiuyan_batch_id" / "official_hotspot_batch_id" / "directory_view_triple"
    batch_value: str                                         # 非空非空白显式批次值，禁 latest


@dataclass(frozen=True)
class ExplicitReusedPinnedRefBinding:
    """显式复用既有 M12 固定成果的节点绑定条目（A12 全部共享能力节点必经本路径，零新写 RW）"""
    node_id: str                                             # 非空非空白
    target_scope_key: str                                    # 非空非空白对象/主线/全市场范围键
    pinned_version_ref: str                                  # 非空非空白，严禁 latest / 通配符


@dataclass(frozen=True)
class ExplicitRestrictedDisclosureRefBinding:
    """请求面显式受限披露固定引用绑定（阶段4，Mira #15 7686719373）。

    只在请求面：不进结果集 typed-JSON 闭包、不塞 reused_pinned_refs、
    不进核心槽。本阶段 M14 只认恰一条登记硬锚绑定；空、多条、其他
    disclosure 全 BLOCKED 且零 CW（引擎面，后续包）。
    """
    disclosure_id: str                                       # 登记披露标识（如硬锚 node_id），非空非空白
    target_scope_key: str                                    # 非空非空白对象范围键
    pinned_version_ref: str                                  # 非空非空白，严禁 latest / 通配符


@dataclass(frozen=True)
class PostMarketAssemblyRequest:
    """M14 对外唯一统一盘后复盘装配请求（覆盖 DEFAULT_POST_MARKET_RECIPE 与 A12_PARAM_COMPARE）"""
    run_id: str                                              # 非空非空白单次执行标识（不进入 M14-DIGEST-v1）
    correlation_id: str                                      # 非空非空白全局关联标识（不进入 M14-DIGEST-v1）
    verified_caller_principal: M14VerifiedCallerPrincipal | None  # 受控入口绑定；缺失即 MA2 拒识 M14_PERMISSION_DENIED
    declared_caller_id: str                                  # 必须精确等于 verified_caller_principal.m12_principal.principal_id
    execution_mode: ExecutionMode                            # 必须精确等于 m12_principal.execution_mode_bound；贯穿全部委派绝不升级
    trade_date: date
    cutoff_at: datetime                                      # 必须 timezone-aware (tzinfo is not None and utcoffset() is not None)
    read_semantics: str                                      # Phase 1A 唯一合法值 "CURRENT_READ"；拒收 STRICT_PIT / PIT_VERIFIED
    purpose: str                                             # 非空非空白合法用途标识
    plan_id: str                                             # 非空非空白，须匹配获准方案
    plan_version: str                                        # 非空非空白，须匹配获准方案
    result_set_version: str                                  # 调用方显式分配版本号，禁空/禁 latest/禁冒号分隔冲突
    rs05_snapshot_versions: tuple[tuple[SnapshotDomain, str], ...]  # 必含 REGISTRY_LIVE_IDENTITY 及各适用涉案域，每项禁空/禁 latest、域无重复
    explicit_input_batches: tuple[ExplicitInputBatchBinding, ...] = ()
    reused_pinned_refs: tuple[ExplicitReusedPinnedRefBinding, ...] = ()  # (node_id, target_scope_key) 唯一，每项禁 latest
    recipe_parameters: Mapping[str, Any] = MappingProxyType({})  # 应用层参数（严禁覆写 Layer B 核心规则/阈值；MA1 入口立即递归校验并深拷贝冻结为不可变规范化参数快照，后续 MA3/差异比较/绑定/结果集/摘要仅消费该单一快照）
    filter_rationale_refs: tuple[str, ...] = ()              # AP-R58 应用筛选/方案理由引用（每项非空非空白）
    parent_result_set_version_ref: str | None = None         # 同日合法重跑可选链接父版（非 None 时禁空/禁 latest）
    baseline_pinned_result_set_ref: str | None = None        # A12_PARAM_COMPARE 必填显式非空非 latest 固定引用；DEFAULT 时恒 None
    a12_declared_varied_param_name: str | None = None        # 仅 A12_PARAM_COMPARE 必填显式声明的唯一待变更白名单参数名（须在 recipe_parameters 中且命中已冻结白名单）；DEFAULT 时恒 None
    persist_to_cw: bool = True                               # True 时经 M12 CW 单向只增固定保存；False 时 WA0(NOT_ATTEMPTED)
    requested_forbidden_gates_or_strategies: tuple[str, ...] = ()  # 仅显式声明字段不可免检；任何夹带时刻门控/文件回填/延期策略/Phase 1B 一律 MA1 拒识
    restricted_disclosure_refs: tuple[ExplicitRestrictedDisclosureRefBinding, ...] = ()  # 阶段4请求面受限披露绑定；只认恰一条登记硬锚（引擎核），不进结果集闭包


@dataclass(frozen=True)
class FullMarketLiveAnchorProjection:
    """全市场无缩小过滤 RS-05(REGISTRY_LIVE_IDENTITY) 固定锚定投影（直接对接 M13 Contract v0.1 §2.4 0 Live 四分判定与多主线基数核验）"""
    snapshot_domain: SnapshotDomain                          # 恒 SnapshotDomain.REGISTRY_LIVE_IDENTITY
    filter_scope: str                                        # 恒 "FULL_MARKET_UNFILTERED"（正面声明无 mainline/root/domain 缩小过滤）
    requested_snapshot_version: str                          # 非空非空白、禁 latest
    echoed_snapshot_version: str | None                      # COMPLETE / UNKNOWN 合法时精确等于 requested_snapshot_version
    expected_trade_date: date
    echoed_trade_date: date | None
    expected_as_of_basis: str | None
    echoed_as_of_basis: str | None
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    read_status: ArtifactStatus                              # COMPLETE / UNKNOWN / BLOCKED / FAILED
    is_verified_legal_empty: bool | None                     # B-4: COMPLETE 时精确 bool 且核 len(records)==0（截面空，非 Live 空）；UNKNOWN 时恒 None
    verified_live_mainline_ids: tuple[str, ...]              # 按字典序升序去重；仅 VERIFIED_HAS_LIVE 非空，VERIFIED_ZERO_LIVE / UNKNOWN / BLOCKED / FAILED 恒 ()
    version_and_date_binding_verified: bool                  # 仅正面核验全部回显/基线/过滤/自洽通过时为 True
    live_anchor_verdict: LiveAnchorVerdict                   # VERIFIED_HAS_LIVE / VERIFIED_ZERO_LIVE / LIVE_SNAPSHOT_UNKNOWN / ANCHOR_BLOCKED / ANCHOR_FAILED
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def verified_live_count(self) -> int | None:
        """B-4 Live count listed separately from snapshot legal-empty."""
        return len(self.verified_live_mainline_ids) if self.read_status is ArtifactStatus.COMPLETE else None


@dataclass(frozen=True)
class ImplicatedRs05AnchorProjection:
    """其余真正涉案的 RS-05 正式历史快照锚投影（0 Live 日不包含未读取的无关 Live 专属锚）"""
    snapshot_domain: SnapshotDomain
    requested_snapshot_version: str
    echoed_snapshot_version: str | None
    expected_trade_date: date
    echoed_trade_date: date | None
    expected_as_of_basis: str | None
    echoed_as_of_basis: str | None
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    read_status: ArtifactStatus
    is_verified_legal_empty: bool | None
    version_and_date_binding_verified: bool
    anchor_verdict: ImplicatedAnchorVerdict                  # ANCHOR_COMPLETE / ANCHOR_UNKNOWN / ANCHOR_BLOCKED / ANCHOR_FAILED
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class FormalHistoryAnchorBundle:
    """单次装配的正式历史锚定集合（随 AP-R26 永久固化留痕）"""
    full_market_live_anchor: FullMarketLiveAnchorProjection
    implicated_rs05_anchors: tuple[ImplicatedRs05AnchorProjection, ...] = ()


@dataclass(frozen=True)
class SemanticHandoverEdgeProjection:
    """纳入 M14-DIGEST-v1 的稳定语义化交接边投影（物理排除临时 edge_id / projection_id / principal_id）"""
    consumer_node_id: str
    edge_class: AssemblyEdgeClass                            # WHOLE_NODE_PREREQUISITE / DOMAIN_LOCAL / OPTIONAL
    upstream_ref_or_rs05_key: str                            # 固定版本引用或 "rs05:{domain}:{version}"
    verdict: str                                             # DependencyHandoverVerdict.value 或领域内局部边语义裁定
    coexisting_ne_present: bool
    semantic_reason_codes: tuple[str, ...] = ()              # 字典序升序去重规范码


@dataclass(frozen=True)
class AssemblyNodeExecutionRecord:
    """每个预期适用节点（及逐主线/逐对象子项）的唯一不可变装配记录（写入 result_set_manifest；强制 (node_id, target_scope_key) 与 (slot_id, target_scope_key) 双重全局唯一）"""
    node_id: str
    slot_id: str
    track_id: str
    producer_module: str
    entry_kind: str
    target_scope_key: str                                    # 如 "MARKET_WIDE" / "ML-2026-001" / "600519.SH" / "LIVE_MAINLINES_ALL"
    declared_role: DeclaredNodeRole                          # REQUIRED_IN_RECIPE / OPTIONAL_IN_RECIPE / CRITICALITY_UNDECIDED_OPEN
    node_status: ArtifactStatus                              # 六态全序唯一值
    node_assembly_disposition: NodeAssemblyDisposition       # 封闭 21 态唯一值
    forward_consumable: bool                                 # 仅守顶通过且无 (slot_id, target_scope_key) 碰撞或基数越界的 VALID_SAVED / UNKNOWN_OR_NE_SAVED / REUSED_PINNED_VALID / REUSED_PINNED_UNKNOWN_OR_NE 为 True；越顶/冲突/审计/未保存/跳过/短路恒 False
    rw_save_status: SaveStatus                               # SAVED / SAVE_FAILED / NOT_ATTEMPTED
    pinned_version_ref: str | None                           # 仅 RW1 SAVED（含越顶与审计留存）或 REUSED_PINNED 已证 SAVED 且非 REJECTED/READ_FAILED 时非空；其余恒 None
    upstream_artifact_status: ArtifactStatus | None
    upstream_publish_eligibility: PublishEligibility | None
    upstream_has_coexisting_not_evaluable: bool | None       # UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED 时恒 False
    upstream_content_digest: str | None                      # 64 位小写 SHA-256 或 None
    capability_contract_version: str | None
    capability_rule_version: str | None
    semantic_handover_edge_refs: tuple[str, ...] = ()        # 稳定语义边键（排除临时 edge_id）
    diagnostic_codes: tuple[M14DiagnosticCode, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        # manifest 合同可达面拒识：受限披露永不进 manifest，故结构性
        # 不计 N_core/N_opt（两轴只数 manifest 记录）。skipped 分区与
        # 其他无 ref 核心记录的完整性校验在引擎 validate_manifest。
        if self.declared_role is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY:
            raise ValueError(
                "RESTRICTED_DISCLOSURE_ONLY must never appear in the manifest")
        if self.node_assembly_disposition is \
                NodeAssemblyDisposition.RESTRICTED_PINNED_DISCLOSURE_AUDIT:
            raise ValueError(
                "RESTRICTED_PINNED_DISCLOSURE_AUDIT is CW audit only, "
                "never a manifest record")


@dataclass(frozen=True)
class PinnedModuleRefEntry:
    """AP-R26 可正向消费固定成果索引条目（严格仅纳入 forward_consumable == True 节点；直接对接 M13 Contract §2.4 ref + digest + 对象范围三项绑定）"""
    slot_id: str                                             # 对接 M13 slot_id
    node_id: str
    target_scope_key: str                                    # (slot_id, target_scope_key) 与 (node_id, target_scope_key) 均全局唯一
    producer_module: str
    artifact_kind: str
    pinned_version_ref: str                                  # 非空非空白、禁 latest
    content_digest: str                                      # 64 位小写 SHA-256，对齐 M13 expected_content_digest
    scope_version: str | None
    capability_contract_version: str
    capability_rule_version: str
    upstream_artifact_status: ArtifactStatus
    upstream_publish_eligibility: PublishEligibility
    upstream_has_coexisting_not_evaluable: bool | None


@dataclass(frozen=True)
class AuditOnlyPinnedRefEntry:
    """不可正向消费的已保存审计引用索引条目（物理隔离 NODE_EXECUTED_CAP_VIOLATION_BLOCKED、已保存 FAILED/BLOCKED 审计以及因 (slot_id, target_scope_key) 碰撞/基数越界剥离正向消费权的已保存记录，绝不混入 pinned_module_refs）"""
    slot_id: str
    node_id: str
    target_scope_key: str
    producer_module: str
    artifact_kind: str
    declared_role: DeclaredNodeRole
    node_assembly_disposition: NodeAssemblyDisposition       # CAP_VIOLATION_BLOCKED / FAILED_SAVED_AUDIT / BLOCKED_SAVED / REUSED_PINNED_FAILED_AUDIT / REUSED_PINNED_BLOCKED_AUDIT，或因槽位/基数冲突剥离正向交付权的已保存记录
    pinned_version_ref: str                                  # 如实保留真实已保存固定引用（绝不伪称未保存）
    content_digest: str                                      # 64 位小写 SHA-256

    def __post_init__(self) -> None:
        # 受限披露角色与处置严格配对：任一单独出现即误用（7686719373：
        # RESTRICTED_PINNED_DISCLOSURE_AUDIT 仅硬锚 audit entry）。
        restricted_role = (
            self.declared_role is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY)
        restricted_disposition = (
            self.node_assembly_disposition
            is NodeAssemblyDisposition.RESTRICTED_PINNED_DISCLOSURE_AUDIT)
        if restricted_role != restricted_disposition:
            raise ValueError(
                "RESTRICTED_DISCLOSURE_ONLY and "
                "RESTRICTED_PINNED_DISCLOSURE_AUDIT must appear together "
                "on a CW audit entry, or not at all")


@dataclass(frozen=True)
class ExplicitGapDisclosureEntry:
    """结构化缺口、跳过、封顶违约与局部失败影响面披露条目"""
    gap_code: M14DiagnosticCode
    node_id: str
    target_scope_key: str
    reason_text: str
    affected_downstream_nodes: tuple[str, ...] = ()          # 字典序升序去重


@dataclass(frozen=True)
class ParameterComparisonBindingRecord:
    """A12 单参数对比不可变绑定记录（仅 A12_PARAM_COMPARE 填充，随实验结果集经 CW 留痕）"""
    baseline_plan_id: str
    baseline_plan_version: str
    baseline_pinned_result_set_ref: str                      # 经正面核验的合法默认盘后 CW SAVED 固定引用
    baseline_verified_saved_digest: str                      # 64 位小写 SHA-256
    experiment_plan_id: str
    experiment_plan_version: str
    single_varied_param_name: str
    baseline_param_value: Any                                # 取自 PB1 基准不可变规范化参数快照，满足 §4.6 规范化规则
    experiment_param_value: Any                              # 取自 MA1 同一份不可变规范化参数快照，满足 §4.6 规范化规则且规范值 != baseline_param_value
    shared_capability_versions_verified: bool = True         # 恒 True
    shared_pinned_refs_exact_match_verified: bool = True     # 恒 True（全部共享节点与基准 pinned_module_refs 逐项相等）
    zero_new_rw_execution_verified: bool = True              # 恒 True（全部共享节点 100% 走 REUSED_PINNED，零新写 RW）
    core_and_baseline_unmutated_verified: bool = True        # 恒 True


@dataclass(frozen=True)
class AssemblySafetyGuardrails:
    """M14 对外安全护栏常量不变量（纳入 M14-DIGEST-v1，全部恒为 False）"""
    formal_state_mutated: bool = False
    formal_cmd_triggered: bool = False
    rw_write_attempted: bool = False
    m13_auto_triggered: bool = False
    business_calculation_performed: bool = False


@dataclass(frozen=True)
class PostMarketReviewResultSet:
    """AP-R26 T 日不可变盘后复盘业务结果集（写入 M12 CW 的权威业务载体；确定性业务字段 100% 纳入 M14-DIGEST-v1）"""
    trade_date: date
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    asset_category: AssetCategory                            # 恒 AssetCategory.APPLICATION_WORKSHOP
    authority_class: AuthorityClass                          # 恒 AuthorityClass.WORKSHOP_APPLICATION_STUDY（对齐 M12 Contract v0.1 & M13 Contract v0.1）
    plan_id: str
    plan_version: str
    recipe_kind: RecipeKind                                  # DEFAULT_POST_MARKET_RECIPE 或 A12_PARAM_COMPARE
    scope_tag: M14ScopeTag                                   # 与 recipe_kind 强制双射绑定
    result_set_version: str                                  # 调用方显式分配，禁空/禁 latest
    parent_result_set_version_ref: str | None
    capability_versions: tuple[CapabilityVersionSpec, ...]   # 按 module_id 升序唯一
    recipe_parameters: Mapping[str, Any]                     # MA1 递归校验并深拷贝冻结的不可变规范化参数快照（MappingProxyType + 嵌套 MappingProxyType/tuple，与 MA3/差异比较/绑定/摘要同快照）
    filter_rationale_refs: tuple[str, ...]                   # AP-R58
    formal_history_anchors: FormalHistoryAnchorBundle        # 必含全市场无过滤 Live 锚及本次涉案锚
    result_set_manifest: tuple[AssemblyNodeExecutionRecord, ...]  # 按 (node_id, target_scope_key) 升序，强制 (node_id, target_scope_key) 与 (slot_id, target_scope_key) 双重全局唯一
    pinned_module_refs: tuple[PinnedModuleRefEntry, ...]     # 仅限 forward_consumable == True 节点，供 M13 交叉核验及 A12 共享比对；零包含冲突/越界/越顶节点
    audit_only_pinned_refs: tuple[AuditOnlyPinnedRefEntry, ...]  # 物理隔离越顶拦截、冲突剥离与已保存 FAILED/BLOCKED 审计引用
    explicit_gaps_and_disclosures: tuple[ExplicitGapDisclosureEntry, ...]
    handover_edges: tuple[SemanticHandoverEdgeProjection, ...]  # 稳定语义化交接边投影（排除临时 ID）
    assembly_status: ArtifactStatus                          # 六态全序唯一值
    has_coexisting_not_evaluable: bool                       # 对齐 M12 PA5 / PA6 / PA7 / PA8 权威标志
    digest_publish_eligibility: PublishEligibility           # 保存前资格，严禁 NOT_PUBLISHED
    digest_schema_version: str                               # 恒 "M14-DIGEST-v1"
    content_digest: str                                      # 64 位小写 SHA-256（覆盖上述全部 26 键前镜像）
    a12_comparison_binding: ParameterComparisonBindingRecord | None = None
    safety_guardrails: AssemblySafetyGuardrails = AssemblySafetyGuardrails()


@dataclass(frozen=True)
class AssemblyExecutionMetadata:
    """单次装配执行与持久化元数据（物理隔离于 M14-DIGEST-v1 前镜像之外）"""
    run_id: str
    correlation_id: str
    verified_caller_principal_id: str | None
    execution_mode: ExecutionMode
    started_at: datetime                                     # aware datetime
    finished_at: datetime                                    # aware datetime
    node_timings_ms: tuple[tuple[str, str, int], ...] = ()   # (node_id, target_scope_key, duration_ms)
    transient_edge_and_projection_ids: tuple[str, ...] = ()  # 仅运行取证，绝不入摘要
    cw_save_status: SaveStatus = SaveStatus.NOT_ATTEMPTED    # SAVED / SAVE_FAILED / NOT_ATTEMPTED
    pinned_result_set_ref: str | None = None                 # 仅 SAVED 非空，其余恒 None
    echoed_content_digest: str | None = None                 # 仅 SAVED 精确等于 content_digest；NOT_ATTEMPTED 与标准化 SAVE_FAILED 恒 None
    idempotent_reused: bool = False
    publish_eligibility: PublishEligibility = PublishEligibility.NOT_PUBLISHED  # 外层交付资格
    job_status: ArtifactStatus = ArtifactStatus.BLOCKED      # SAVED/NOT_ATTEMPTED 取 assembly_status；SAVE_FAILED 强置 FAILED
    cw_receipt: SaveHandoverReceipt | None = None
    save_diagnostics: tuple[Diagnostic, ...] = ()            # 回执错配原始摘要等仅留存于此取证


@dataclass(frozen=True)
class ResultSetDeliveryRef:
    """返回给外部调用方的不可变轻量交付句柄（严格区分本地 CW 可读与 M13 实际交接准入；绝不自动触发 M13）"""
    pinned_result_set_ref: str | None                        # 仅 cw_save_status == SAVED 非空
    asset_category: AssetCategory                            # 恒 APPLICATION_WORKSHOP
    authority_class: AuthorityClass                          # 恒 WORKSHOP_APPLICATION_STUDY
    producer_module: str                                     # 恒 "M14"
    artifact_kind: str                                       # 恒 "AP_R26_POST_MARKET_RESULT_SET"
    plan_id: str
    plan_version: str
    recipe_kind: RecipeKind
    scope_tag: M14ScopeTag
    trade_date: date
    result_set_version: str
    content_digest: str | None                               # 前置 MA1–MA3 未构建结果集时为 None
    assembly_status: ArtifactStatus
    cw_save_status: SaveStatus
    publish_eligibility: PublishEligibility
    cw_saved_readable: bool                                  # True 当且仅当 cw_save_status == SAVED
    m13_handoff_ready: bool                                  # True 当且仅当 cw_save_status==SAVED ∧ publish_eligibility ∈ {PUBLISHABLE, PUBLISHABLE_WITH_LIMITS} ∧ recipe_kind==DEFAULT_POST_MARKET_RECIPE ∧ open_m14_01_alignment_frozen==True
    m13_auto_triggered: bool = False                         # 恒 False


@dataclass(frozen=True)
class PostMarketAssemblyResponse:
    """M14.assemble_post_market_review 统一不可变返回信封"""
    assembly_status: ArtifactStatus                          # 结果集业务装配状态域（前置短路亦落 BLOCKED）
    cw_save_status: SaveStatus                               # CW 持久化状态域（SAVED / SAVE_FAILED / NOT_ATTEMPTED）
    publish_eligibility: PublishEligibility                  # 外层交付资格域
    job_status: ArtifactStatus                               # 外层作业状态域（SAVE_FAILED 强置 FAILED）
    delivery_ref: ResultSetDeliveryRef
    result_set: PostMarketReviewResultSet | None             # MA1–MA3 前置短路未进入装配时为 None；进入 M-B 装配后非 None
    execution_metadata: AssemblyExecutionMetadata
    error_codes: tuple[M14DiagnosticCode, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class DelegatedCapabilityInvocationRequest:
    """M14 向受控委派边界发出的单节点能力调用契约（物理委派协议由 OPEN-M14-04 联合 M12 Contract 冻结）"""
    node_id: str
    slot_id: str
    producer_module: str
    entry_kind: str
    target_scope_key: str
    correlation_id: str
    parent_execution_mode: ExecutionMode                     # 贯穿传递绝不升级；READONLY_REPLAY / A04_FILE_VERIFICATION 禁止进入新 RW 执行
    trade_date: date
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    expected_contract_version: str
    expected_rule_version: str
    upstream_pinned_refs: tuple[str, ...]
    rs05_snapshot_versions: tuple[tuple[SnapshotDomain, str], ...]
    explicit_input_batches: tuple[ExplicitInputBatchBinding, ...] = ()
    domain_local_diagnostics: tuple[Diagnostic, ...] = ()    # 仅限领域内局部边（如 M09-E4 路径 B M02 诊断、M11-E3 非 SSE 通道 2 审计）


@dataclass(frozen=True)
class DelegatedCapabilityInvocationOutcome:
    """被委派核心模块以自身 CORE_PRODUCER 主体独立执行并自行写 M12 RW 后返回的不可变结果摘要"""
    invoked: bool                                            # 前置短路/未授权委派恒 False（零调用、零 RW）
    invocation_failed: bool                                  # 调用抛异常或领域技术故障为 True
    producer_artifact_status: ArtifactStatus | None
    producer_digest_publish_eligibility: PublishEligibility | None
    producer_has_coexisting_not_evaluable: bool | None
    producer_content_digest: str | None
    capability_contract_version: str | None
    capability_rule_version: str | None
    scope_version: str | None
    rw_save_receipt: SaveHandoverReceipt | None              # 生产者自身 RW 回执；未发起保存为 None
    verified_consumer_handover_edges: tuple[HandoverEdgeRecord, ...] = ()  # 必须在消费者真实 CORE_PRODUCER 主体下由 M12 协调器签发
    diagnostics: tuple[Diagnostic, ...] = ()


class M14DelegatedCapabilityPort(Protocol):
    """M14 受控委派核心能力执行边界协议（OPEN-M14-04 冻结前默认未授权 fail-closed，零调用、零 RW）"""

    def is_delegation_authorized(
        self,
        *,
        principal: M14VerifiedCallerPrincipal,
        producer_module: str,
        execution_mode: ExecutionMode,
    ) -> bool: ...

    def invoke_core_capability(
        self,
        *,
        principal: M14VerifiedCallerPrincipal,
        invocation: DelegatedCapabilityInvocationRequest,
    ) -> DelegatedCapabilityInvocationOutcome: ...


class M14DigestVerifierPort(Protocol):
    """M14-DIGEST-v1 确定性摘要计算与核验协议（经 OPEN-M14-05 随本 Contract 冻结注册至 M12 M12DigestVerifierProtocol）"""

    def compute_result_set_digest(
        self,
        result_set: PostMarketReviewResultSet,
    ) -> str: ...

    def verify_result_set_digest(
        self,
        *,
        payload_envelope: PostMarketReviewResultSet,
        declared_digest: str,
    ) -> bool: ...


class M14WorkshopAssemblyServicePort(Protocol):
    """M14 盘后复盘装配对外唯一公开服务协议（覆盖 DEFAULT_POST_MARKET_RECIPE 与 A12_PARAM_COMPARE；绝不自动触发 M13）"""

    def assemble_post_market_review(
        self,
        *,
        request: PostMarketAssemblyRequest,
        approved_recipe: ApprovedRecipeDescriptor,
    ) -> PostMarketAssemblyResponse: ...
