"""AlphaPilot Phase 1A M12 public contracts (Contract v0.1).

依据: contract.md (1194 行, SHA-256 4b7ecb5631ccc9cfae6110dff66275aea4045fa51a83dbd96fe711a7fce36501)
§2.1 / §2.2 / §2.3 / §2.5 / §3.1 的 python 代码块逐字段落地, 及 §3.3
规范错误/诊断码表全部错误码。代码块顺序与合同原文一致; 跨节前向引用
(如 ArtifactSaveRequest -> HandoverEdgeRecord, PinnedHandoverVerifyRequest
-> PinnedAssetReadResult, §2.5 Protocol 返回 §3.1 DTO) 由合同 §2.1 代码块
首行的 `from __future__ import annotations` 解析, 未改动任何字段。

Immutable DTOs, closed enums and Protocol boundaries only.
No SQL, no fallback, no mock behavior.
"""

# --- §2.1 统一状态与领域枚举封闭集 (contract.md L56-L211) ---

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from typing import Any, Mapping, Protocol

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,      # 统一六态全序: FAILED(6) > BLOCKED(5) > UNKNOWN(4) > NOT_EVALUABLE(3) > PARTIAL(2) > COMPLETE(1)
    PublishEligibility,  # PUBLISHABLE / PUBLISHABLE_WITH_LIMITS / WITHHELD / NOT_PUBLISHED
    SaveStatus,          # SAVED / SAVE_FAILED / NOT_ATTEMPTED
)

CONTRACT_VERSION_M12 = "M12-v0.1"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset({
    "latest", "current", "newest", "head", "default", "*",
})
PRIOR_ANCHOR_BASIS_T_MINUS_1 = "T_MINUS_1_PRIOR_ANCHOR"
POOL_BASELINE_BASIS_T_MINUS_1 = "T_MINUS_1_POOL_BASELINE"
# 登记 M11 Contract 草案 E3 扩展口径（非 M10 / E1 可用；最终核对归 OPEN-M12-05）
LIFECYCLE_ROLE_BASIS_AS_OF_T_DRAFT = "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T"
SEED_PROVENANCE_R_A3_20261204 = "R_A3_20261204_FROZEN_SEED"

FORBIDDEN_FORMAL_RECORD_SOURCES: frozenset[str] = frozenset({
    "LEGACY_CSV",
    "OLD_REPORT",
    "UNCONFIRMED_DRAFT",
    "UNCONFIRMED_NOMINATED",
    "M10_UNCONFIRMED_CANDIDATE",
    "M09_FADE_CANDIDATE",
    "M09_R1",
    "M09_R2",
    "CW_OPINION",
    "AI_OPINION",
    "TMP_MEMORY",
})


class OperationChannel(str, Enum):
    RW_SAVE = "RW_SAVE"
    CW_SAVE = "CW_SAVE"
    WR_SAVE = "WR_SAVE"
    OP_SAVE = "OP_SAVE"
    READ_PINNED = "READ_PINNED"
    READ_RS05_SNAPSHOT = "READ_RS05_SNAPSHOT"
    READ_RS05_SERIES = "READ_RS05_SERIES"
    VERIFY_HANDOVER = "VERIFY_HANDOVER"
    AGGREGATE_WHOLE_NODE = "AGGREGATE_WHOLE_NODE"


class WritePortKind(str, Enum):
    RW = "RW"  # 核心权威研究资产（含 M11 E2 独立二连板观察资格第 (2) 层）
    CW = "CW"  # 应用研究与工作坊方案资产（M14 默认盘后 / Layer C）
    WR = "WR"  # 通用报告资产（M13）
    OP = "OP"  # 受控 AI 意见留痕（按需；绝不直连 RW）


class AssetCategory(str, Enum):
    CORE_AUTHORITATIVE = "CORE_AUTHORITATIVE"
    APPLICATION_WORKSHOP = "APPLICATION_WORKSHOP"
    REPORT = "REPORT"
    CONTROLLED_OPINION = "CONTROLLED_OPINION"


class AuthorityClass(str, Enum):
    """资产权威性质封闭集：读/交接必须精确匹配，严禁同名 CW / WR / OP 产物冒充核心权威资产"""
    CORE_AUTHORITATIVE_RESEARCH = "CORE_AUTHORITATIVE_RESEARCH"
    WORKSHOP_APPLICATION_STUDY = "WORKSHOP_APPLICATION_STUDY"
    REPORT_DOCUMENT = "REPORT_DOCUMENT"
    CONTROLLED_OPINION_NOTE = "CONTROLLED_OPINION_NOTE"


class ExecutionMode(str, Enum):
    PRODUCTION_LOCAL = "PRODUCTION_LOCAL"
    WORKSHOP_EXPERIMENT = "WORKSHOP_EXPERIMENT"
    READONLY_REPLAY = "READONLY_REPLAY"          # 正式写权永久清零（AP-R53a）
    A04_FILE_VERIFICATION = "A04_FILE_VERIFICATION"  # 正式写权永久清零（DA-05 / A04）


class CallerKind(str, Enum):
    CORE_PRODUCER = "CORE_PRODUCER"              # M02–M11 核心生产者
    APP_WORKSHOP_RUNNER = "APP_WORKSHOP_RUNNER"  # M14 默认盘后装配与 Layer C 方案
    REPORT_GENERATOR = "REPORT_GENERATOR"        # M13 通用报告生成
    AI_OPINION_AGENT = "AI_OPINION_AGENT"        # 获准 AI 助理意见路径
    AUTHORIZED_READER = "AUTHORIZED_READER"      # 获准内部只读查询方
    TEMP_EXPLORER = "TEMP_EXPLORER"              # 临时研究（TMP，零落盘写权）


class SnapshotEmptyKind(str, Enum):
    """F-06/G9 registered literals: filtered empty is never legal empty."""
    NON_EMPTY = "NON_EMPTY"
    VERIFIED_LEGAL_EMPTY = "VERIFIED_LEGAL_EMPTY"
    FILTERED_EMPTY_NOT_LEGAL_EMPTY = "FILTERED_EMPTY_NOT_LEGAL_EMPTY"


class SnapshotDomain(str, Enum):
    REGISTRY_LIVE_IDENTITY = "REGISTRY_LIVE_IDENTITY"
    LIVE_SCOPE = "LIVE_SCOPE"
    PRIOR_ROLE_T_MINUS_1 = "PRIOR_ROLE_T_MINUS_1"
    ACTIVE_POOL_T_MINUS_1 = "ACTIVE_POOL_T_MINUS_1"
    OBSERVATION_POOL_T_MINUS_1 = "OBSERVATION_POOL_T_MINUS_1"
    FORMAL_FADE_CMD = "FORMAL_FADE_CMD"


class HandoverEdgeKind(str, Enum):
    REQUIRED = "REQUIRED"
    OPTIONAL = "OPTIONAL"


class OptionalEdgeFailPolicy(str, Enum):
    """可选依赖边显式读故障策略（仅 edge_kind == OPTIONAL 时适用）"""
    PROPAGATE_READ_FAIL = "PROPAGATE_READ_FAIL"      # 如 M09 E1 显式调用可选读口异常向上传播 FAILED
    ISOLATE_NON_CORE_FIELD = "ISOLATE_NON_CORE_FIELD"  # 如 M02 NON_CORE_GATE 明细留 FAILED 不升格综合 FAILED


class DependencyHandoverVerdict(str, Enum):
    """跨模块单条依赖边交接裁定六态封闭集"""
    HANDOVER_ALLOW_DEFINITIVE = "HANDOVER_ALLOW_DEFINITIVE"
    HANDOVER_ALLOW_OBSERVE_UNKNOWN = "HANDOVER_ALLOW_OBSERVE_UNKNOWN"
    HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP = "HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP"
    HANDOVER_PASS_NOT_EVALUABLE = "HANDOVER_PASS_NOT_EVALUABLE"
    HANDOVER_REJECT_BLOCKED = "HANDOVER_REJECT_BLOCKED"
    HANDOVER_PROPAGATE_FAILED = "HANDOVER_PROPAGATE_FAILED"


class AuthorizationDecisionKind(str, Enum):
    ALLOWED = "ALLOWED"
    DENIED = "DENIED"


class HistorySeriesSelectMode(str, Enum):
    EXPLICIT_PINNED_MAP = "EXPLICIT_PINNED_MAP"
    EFFECTIVE_VERSION_RULE = "EFFECTIVE_VERSION_RULE"


class Rs05HandoverKind(str, Enum):
    """RS-05 单边交接判别式分类（截面与历史 E1 序列严格二选一，严禁混填）"""
    FORMAL_HISTORY_SNAPSHOT = "FORMAL_HISTORY_SNAPSHOT"
    HISTORICAL_E1_SERIES = "HISTORICAL_E1_SERIES"


class HistoryDayRecordClass(str, Enum):
    """对齐已冻结 M09 Contract v0.1.1 E5 历史切片分类"""
    ELIGIBLE_VALID_E1 = "ELIGIBLE_VALID_E1"
    GAP_NO_RECORD = "GAP_NO_RECORD"
    GAP_SAVED_NON_EFFECTIVE_AUDIT = "GAP_SAVED_NON_EFFECTIVE_AUDIT"


class FormalFadeStatus(str, Enum):
    LIVE_EXISTING = "LIVE_EXISTING"
    EXITED_FORMAL_FADE = "EXITED_FORMAL_FADE"
    INVALID_UNCONFIRMED = "INVALID_UNCONFIRMED"
    FADE_STATUS_UNKNOWN = "FADE_STATUS_UNKNOWN"


class RoleAnchorPresenceState(str, Enum):
    FORMAL_ANCHOR_PRESENT = "FORMAL_ANCHOR_PRESENT"
    LEGALLY_NO_FORMAL_ANCHOR = "LEGALLY_NO_FORMAL_ANCHOR"
    IDENTITY_UNKNOWN = "IDENTITY_UNKNOWN"


# --- §2.2 可信执行上下文绑定与反冒充输入 DTO (contract.md L217-L289) ---

@dataclass(frozen=True)
class VerifiedCallerPrincipal:
    """由受控调用入口 / 可信执行环境核验绑定的真实调用主体（不可由请求载荷自填）"""
    principal_id: str                                        # 非空非空白真实主体标识（如 "M05" / "M14" / "M13" / "AI_OP_01"）
    caller_kind: CallerKind
    execution_mode_bound: ExecutionMode                      # 受控入口绑定的真实运行模式
    allowed_write_ports: frozenset[WritePortKind]            # 允许调用的写口集合；受 caller_kind 上限与只读模式空集不变量硬约束
    allowed_producer_modules: frozenset[str]                 # 允许归属的生产者模块集合（如 CORE_PRODUCER 仅含自身模块）
    allowed_artifact_kinds_by_module: Mapping[str, frozenset[str]]  # 每个获准生产者模块的白名单 artifact_kind
    allowed_read_asset_categories: frozenset[AssetCategory]  # 允许读取的资产类别集合
    allowed_plan_ids: frozenset[str] = frozenset()           # CW 写入/消费获准方案集合（核心模块可为空集）
    allowed_formal_history_domains: frozenset[SnapshotDomain] = frozenset()  # 允许读取/交接的 RS-05 正式历史截面域集合（默认空集 fail-closed）
    allowed_historical_e1_series: bool = False               # 是否允许读取/交接 RS-05 历史固定 E1 序列（默认 False fail-closed）
    allowed_coexisting_ne_withheld_observe: bool = False     # 是否获准承接 PA7(H8) 并存 NE 受限观察（仅由可信入口按消费方冻结合同配给，默认 False）
    on_demand_ap_r50_authorized: bool = False                # AP-R50 外部/AI 按需查询开关，未获显式授权恒 False


# principal 合法性不变量（主体类别与运行模式 → allowed_write_ports 硬上限，AUTH_GUARD 强制校验、违背 fail-closed）
ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND: Mapping[CallerKind, frozenset[WritePortKind]] = {
    CallerKind.CORE_PRODUCER: frozenset({WritePortKind.RW}),
    CallerKind.APP_WORKSHOP_RUNNER: frozenset({WritePortKind.CW}),
    CallerKind.REPORT_GENERATOR: frozenset({WritePortKind.WR}),
    CallerKind.AI_OPINION_AGENT: frozenset({WritePortKind.OP}),
    CallerKind.AUTHORIZED_READER: frozenset(),
    CallerKind.TEMP_EXPLORER: frozenset(),
}
READONLY_EXECUTION_MODES: frozenset[ExecutionMode] = frozenset({
    ExecutionMode.READONLY_REPLAY,
    ExecutionMode.A04_FILE_VERIFICATION,
})
# AP-R50 不可降级触发主体类别集合：覆盖全部三读口与两交接入口（verify_pinned_handover_edge / verify_rs05_handover_edge），命中本集合且 on_demand_ap_r50_authorized=False 恒触发 AP-R50 门控，读口请求自填 is_on_demand_external_or_ai_query=False 不得降级
ON_DEMAND_AP_R50_CALLER_KINDS: frozenset[CallerKind] = frozenset({
    CallerKind.AI_OPINION_AGENT,
    CallerKind.TEMP_EXPLORER,
})


@dataclass(frozen=True)
class ExecutionContext:
    """单次调用链不可变执行上下文（run_id 与 correlation_id 绝不进入任何领域产物 content_digest 前镜像）"""
    run_id: str                                              # 非空非空白单步运行标识
    correlation_id: str                                      # 非空非空白跨步骤全局关联标识
    verified_caller_principal: VerifiedCallerPrincipal | None  # 缺失即拒识 PERMISSION_DENIED，绝不默认匿名放行
    caller_id: str                                           # 必须精确等于 verified_caller_principal.principal_id
    caller_kind: CallerKind                                  # 必须精确等于 verified_caller_principal.caller_kind
    execution_mode: ExecutionMode                            # 必须精确等于 verified_caller_principal.execution_mode_bound
    trade_date: date
    cutoff_at: datetime                                      # 必须 timezone-aware (cutoff_at.tzinfo is not None and cutoff_at.utcoffset() is not None)
    read_semantics: str                                      # Phase 1A 唯一合法值 "CURRENT_READ"；严禁 "STRICT_PIT" / "PIT_VERIFIED"
    purpose: str                                             # 非空非空白合法用途标识
    plan_id: str | None = None                               # CW 应用资产写入/消费必填；独立核心模块调用为 None
    plan_version: str | None = None                          # CW 应用资产写入/消费必填；独立核心模块调用为 None


@dataclass(frozen=True)
class EvidenceRef:
    """RS-03 最小证据引用记录（AP-R49 / DA-05）"""
    evidence_id: str                                         # 非空非空白唯一证据引用 ID
    source_system: str                                       # 如 "M01_ATA_READONLY" / "TUSHARE" / "JYHF_OFFICIAL"
    source_original_id: str                                  # 源系统原始记录/对象/批次标识
    cutoff_at: datetime                                      # 必须 timezone-aware
    source_quality: str                                      # 如 "OK" / "PARTIAL" / "UNKNOWN" / "SOURCE_RETIRED"
    adapter_or_rule_version: str                             # 非空非空白适配器或规则版本
    license_and_retention_class: str                         # 非空非空白来源许可与留存分类
    input_batch_or_revision: str | None = None
    event_time: datetime | None = None                       # 非 None 时必须 timezone-aware
    visible_or_imported_at: datetime | None = None           # 非 None 时必须 timezone-aware
    unit_and_basis: str | None = None
    snapshot_or_stable_ref: str | None = None
    content_hash: str | None = None                          # 仅证明字节一致，绝不冒充业务正确性或完整可复现
    verification_limit_note: str | None = None               # 无法合法保留原始快照时必填复核受限说明，禁以空伪装完整


# --- §2.3 写、读与交接输入 DTO 及强约束 (contract.md L293-L464) ---

@dataclass(frozen=True)
class ArtifactSaveRequest:
    """RS-01 / RS-02 / RS-03 / RS-04 统一单向只增资产保存请求"""
    context: ExecutionContext
    operation_channel: OperationChannel                      # 必须属于 {RW_SAVE, CW_SAVE, WR_SAVE, OP_SAVE} 且与 target_write_port 一一对应
    target_write_port: WritePortKind                         # RW / CW / WR / OP
    asset_category: AssetCategory                            # 严格绑定: RW↔CORE_AUTHORITATIVE, CW↔APPLICATION_WORKSHOP, WR↔REPORT, OP↔CONTROLLED_OPINION
    authority_class: AuthorityClass                          # 严格绑定对应资产类别的权威性质
    producer_module: str                                     # 非空非空白，必须属于 verified_caller_principal.allowed_producer_modules
    artifact_kind: str                                       # 非空非空白，必须属于白名单 allowed_artifact_kinds_by_module[producer_module]
    natural_version_key: str                                 # 非空非空白，禁隐式通配值；构成 IdempotencyKey 末位
    subject_ref: str                                         # AP 对象或范围标识（mainline_id / stock_id / index_id / root_id / market）
    trade_date: date
    cutoff_at: datetime                                      # 必须 timezone-aware
    read_semantics: str                                      # 必须精确为 "CURRENT_READ"
    contract_version: str                                    # 源模块合同版本
    rule_version: str                                        # 源模块规则版本
    digest_schema_version: str                               # 源模块已冻结摘要规范版本（如 M03-DIGEST-v1 / M05-DIGEST-v1 / M08-DIGEST-v1 / M09-DIGEST-v1 / M10-DIGEST-v1）
    content_digest: str                                      # 非空非空白（已冻结规范为 64 位小写 SHA-256）；须经 C5 按源模块规范核验与 payload_envelope 一致
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility           # 保存前不可变发布资格（绝不允许为 NOT_PUBLISHED）
    payload_envelope: Any                                    # 源模块不可变领域成果对象，严禁含企图直写正式台账的 CMD 变更载荷
    evidence_refs: tuple[EvidenceRef, ...]                   # RS-03 证据引用清单；无法合法留存完整证据时须含显式 verification_limit_note
    upstream_pinned_refs: tuple[str, ...] = ()               # 依赖的上游固定版本与 RS-05 快照版本清单（每项禁空/禁 latest）
    handover_edges: tuple[HandoverEdgeRecord, ...] = ()      # 本次生产消费的显式交接边记录
    scope_version: str | None = None
    parent_version_ref: str | None = None                    # 同日合法修订/分析师合并派生父版本引用
    parameter_version: str | None = None
    limitations_and_open_disclosures: tuple[str, ...] = ()
    # 资产类别扩展追溯元数据（AP-R58 / AP-R29）
    plan_id: str | None = None                               # CW 必填，必须与 context.plan_id 一致；RW 恒 None
    plan_version: str | None = None                          # CW 必填，必须与 context.plan_version 一致；RW 恒 None
    scope_tag: str | None = None                             # CW 隔离标签（如默认盘后 vs 个人试跑）
    filter_rationale_refs: tuple[str, ...] = ()              # CW 应用筛选理由引用（AP-R58）
    pool_change_refs: tuple[str, ...] = ()                   # CW 自定义池变化引用（绝不指正式池）
    report_type: str | None = None                           # WR 必填（AP-R29）
    template_version: str | None = None                      # WR 必填
    referenced_pinned_versions: tuple[str, ...] = ()         # WR 必填非空固定版本清单（禁 TMP / 禁 latest）
    approval_state: str | None = None                        # WR 审核状态
    stale_flag: bool | None = None                           # WR 过时标记（触发协议待 OPEN-M12-06 冻结）
    human_confirmation_refs: tuple[str, ...] = ()            # 仅引用留痕，绝不等于 CMD 正式生效
    # G5 shape registered stage 1: dataclass default only preserves old
    # construction sites; M12 save_request_guard makes it mandatory
    # non-empty for every actual save, and the isolated table is NOT NULL.
    target_scope_key: str | None = None
    contains_formal_state_mutation_intent: bool = False      # 仅声明标记不可免检；任何正式状态直写企图均由 C2 独立检出拒识 FORMAL_CMD_BOUNDARY_VIOLATION


@dataclass(frozen=True)
class PinnedAssetReadRequest:
    """RS-05 显式固定版本研究成果只读请求（反隐式 latest + 资产类别/方案版本/权威性质精确匹配）"""
    context: ExecutionContext
    operation_channel: OperationChannel                      # 必须精确为 OperationChannel.READ_PINNED
    pinned_version_ref: str                                  # 必填非空非空白，严禁 "latest" 及等价通配值
    expected_asset_category: AssetCategory                   # 必须属于 verified_caller_principal.allowed_read_asset_categories
    expected_authority_class: AuthorityClass                 # 必须与资产真实 authority_class 精确相等
    expected_producer_module: str                            # 必须与资产真实 producer_module 精确相等
    expected_artifact_kind: str                              # 必须与资产真实 artifact_kind 精确相等
    expected_plan_id: str | None = None                      # 当 expected_asset_category == APPLICATION_WORKSHOP 时必填、必须属于 verified_caller_principal.allowed_plan_ids 并精确匹配；非 CW 时恒 None
    expected_plan_version: str | None = None                 # 当 expected_asset_category == APPLICATION_WORKSHOP 时必填并精确匹配；非 CW 时恒 None
    is_on_demand_external_or_ai_query: bool = False          # 与 principal.caller_kind ∈ ON_DEMAND_AP_R50_CALLER_KINDS 构成不可降级或逻辑触发 AP-R50 门控（自填 False 不得降级）


@dataclass(frozen=True)
class FormalHistorySnapshotRequest:
    """RS-05 CURRENT_READ 正式历史截面只读请求（五类正式历史截面）"""
    context: ExecutionContext
    operation_channel: OperationChannel                      # 必须精确为 OperationChannel.READ_RS05_SNAPSHOT
    snapshot_domain: SnapshotDomain                          # 必须属于 verified_caller_principal.allowed_formal_history_domains
    snapshot_version: str                                    # 必填非空非空白固定快照版本号，严禁 "latest" 及等价通配值
    trade_date: date
    expected_as_of_basis: str | None = None                  # PRIOR_ROLE_T_MINUS_1 必为 "T_MINUS_1_PRIOR_ANCHOR"；ACTIVE/OBSERVATION_POOL 必为 "T_MINUS_1_POOL_BASELINE"
    mainline_id_filter: str | None = None
    root_id_filter: str | None = None
    domain_filter: str | None = None                         # 如池截面筛选 MAINLINE / INDEPENDENT_TWO_BOARD / None
    is_on_demand_external_or_ai_query: bool = False          # 与 principal.caller_kind ∈ ON_DEMAND_AP_R50_CALLER_KINDS 构成不可降级或逻辑触发 AP-R50 门控（自填 False 不得降级）


@dataclass(frozen=True)
class HistoricalE1SeriesReadRequest:
    """RS-05 历史固定 E1 日级序列只读请求（服务 M09 E5 / RC-11）"""
    context: ExecutionContext
    operation_channel: OperationChannel                      # 必须精确为 OperationChannel.READ_RS05_SERIES
    mainline_id: str                                         # 非空非空白
    window_start_date: date
    window_end_date: date                                    # 必须满足 window_start_date <= window_end_date <= context.trade_date
    pinned_e1_refs_by_date: tuple[tuple[date, str], ...] | None  # 非空(len>=1)进入 SM1 显式清单模式（每项日期无重复、在窗口内、ref 禁空/禁 latest）；None 进入 SM2 生效版本规则模式；空元组 () 禁止且于 QSA1 fail-closed 返 BLOCKED (M12_E1_SERIES_EXPLICIT_REF_INVALID)
    is_on_demand_external_or_ai_query: bool = False          # 与 principal.caller_kind ∈ ON_DEMAND_AP_R50_CALLER_KINDS 构成不可降级或逻辑触发 AP-R50 门控（自填 False 不得降级）


@dataclass(frozen=True)
class CausalVersionExpectation:
    """跨模块因果版本链精确核验期望（如 M10 E2 校验 M09 E1.consumed_rc08a_pinned_version_ref == rc08a_ref）"""
    field_name: str                                          # 上游产物中持久化记录的实际消费版本字段名
    expected_pinned_ref: str                                 # 期望精确相等的非空固定引用（禁空/禁 latest）


@dataclass(frozen=True)
class HandoverBindingExpectation:
    """单条依赖交接边的范围、对象、资产类别、口径、时点与因果链绑定约束"""
    expected_asset_category: AssetCategory                   # 必须属于 verified_caller_principal.allowed_read_asset_categories
    expected_authority_class: AuthorityClass
    expected_producer_module: str
    expected_artifact_kind: str
    expected_plan_id: str | None = None                      # 消费 CW 时必填且必须属于 verified_caller_principal.allowed_plan_ids；非 CW 时恒 None
    expected_plan_version: str | None = None                 # 消费 CW 时必填；非 CW 时恒 None
    expected_trade_date: date | None = None                  # 当日消费时精确相等；历史序列消费时须 d <= context.trade_date
    expected_subject_ref: str | None = None
    expected_scope_version: str | None = None
    expected_member_root_ids: tuple[str, ...] | None = None
    expected_entry_kind: str | None = None
    causal_expectations: tuple[CausalVersionExpectation, ...] = ()
    require_authoritative_coexisting_ne_flag: bool = False   # True 时上游缺失或非 exact bool 的 has_coexisting_not_evaluable 立即 PA4 BLOCKED
    consumer_allows_coexisting_ne_withheld_observe: bool = False  # 仅作单边消费声明，绝不作为放行授权依据；放行 H8 必须以可信入口配给的 verified_caller_principal.allowed_coexisting_ne_withheld_observe is True 为准，请求自填 True 而主体未获配给恒拒识 HANDOVER_REJECT_BLOCKED + M12_PERMISSION_DENIED + AuditAccessRecord


@dataclass(frozen=True)
class PinnedHandoverVerifyRequest:
    """固定版本成果单边交接校验请求"""
    context: ExecutionContext
    operation_channel: OperationChannel                      # 必须精确为 OperationChannel.VERIFY_HANDOVER
    consumer_node_id: str                                    # 非空非空白，用于签发 HandoverEdgeRecord 的目标消费节点绑定
    edge_kind: HandoverEdgeKind
    opt_fail_policy: OptionalEdgeFailPolicy | None           # edge_kind == OPTIONAL 时必填；REQUIRED 时恒 None
    requested_pinned_version_ref: str                        # 必填非空、禁 latest
    read_result: PinnedAssetReadResult                       # 必须来自同进程可信 M12PinnedAssetReadPort 签发并命中可信投影登记表、逐字段与原件精确相等且绑定一致
    binding: HandoverBindingExpectation


@dataclass(frozen=True)
class Rs05SnapshotExpectation:
    """RS-05 正式历史截面单边交接期望（仅 rs05_kind == FORMAL_HISTORY_SNAPSHOT 时填写）"""
    snapshot_domain: SnapshotDomain                          # 必须属于 verified_caller_principal.allowed_formal_history_domains
    requested_snapshot_version: str                          # 必填非空非空白，严禁 "latest" 及等价通配值
    expected_trade_date: date
    expected_as_of_basis: str | None = None                  # PRIOR_ROLE_T_MINUS_1 必为 "T_MINUS_1_PRIOR_ANCHOR"；ACTIVE/OBSERVATION_POOL 必为 "T_MINUS_1_POOL_BASELINE"
    expected_mainline_id: str | None = None                  # 与读口请求 mainline_id_filter 精确一致
    expected_root_id_filter: str | None = None               # 与读口请求 root_id_filter 精确一致（防止带过滤条件的合法空截面冒充全量合法空）
    expected_domain_filter: str | None = None                # 与读口请求 domain_filter 精确一致（防止分域过滤截面跨过滤重放）


@dataclass(frozen=True)
class Rs05SeriesExpectation:
    """RS-05 历史固定 E1 序列单边交接期望（仅 rs05_kind == HISTORICAL_E1_SERIES 时填写）"""
    expected_mainline_id: str                                # 必填非空非空白
    expected_window_start_date: date
    expected_window_end_date: date                           # 必须满足 expected_window_start_date <= expected_window_end_date <= context.trade_date
    expected_select_mode: HistorySeriesSelectMode            # EXPLICIT_PINNED_MAP 或 EFFECTIVE_VERSION_RULE
    expected_pinned_e1_refs_by_date: tuple[tuple[date, str], ...] | None = None  # SM1 必填非空(len>=1，无重复/越界日期，ref 禁空/禁 latest)；SM2 恒 None


@dataclass(frozen=True)
class Rs05HandoverVerifyRequest:
    """RS-05 正式历史截面/序列单边独立适配交接校验请求（避免把合法 RS-05 UNKNOWN 误归固定成果 RE2 → BLOCKED；截面与序列期望/信封判别式严格互斥，混填拒识）"""
    context: ExecutionContext
    operation_channel: OperationChannel                      # 必须精确为 OperationChannel.VERIFY_HANDOVER
    consumer_node_id: str                                    # 非空非空白，用于签发 HandoverEdgeRecord 的目标消费节点绑定
    edge_kind: HandoverEdgeKind
    opt_fail_policy: OptionalEdgeFailPolicy | None           # edge_kind == OPTIONAL 时必填；REQUIRED 时恒 None
    rs05_kind: Rs05HandoverKind                              # 判别式：FORMAL_HISTORY_SNAPSHOT 或 HISTORICAL_E1_SERIES
    snapshot_expectation: Rs05SnapshotExpectation | None = None  # 仅 FORMAL_HISTORY_SNAPSHOT 必填；HISTORICAL_E1_SERIES 恒 None
    snapshot_envelope: FormalHistorySnapshotEnvelope | None = None  # 仅 FORMAL_HISTORY_SNAPSHOT 必填（必须来自同进程可信 M12FormalHistoryReadPort 登记原件且绑定一致）；HISTORICAL_E1_SERIES 恒 None
    series_expectation: Rs05SeriesExpectation | None = None      # 仅 HISTORICAL_E1_SERIES 必填；FORMAL_HISTORY_SNAPSHOT 恒 None
    series_envelope: HistoricalE1SeriesEnvelope | None = None    # 仅 HISTORICAL_E1_SERIES 必填（必须来自同进程可信 M12FormalHistoryReadPort 登记原件且绑定一致）；FORMAL_HISTORY_SNAPSHOT 恒 None


@dataclass(frozen=True)
class WholeNodeAggregationRequest:
    """轻量数据流整节点前置多边隔离聚合请求（严格限定于消费方确认的整节点前置必选边 + 可选边，绝不覆盖冻结消费方局部规则非否决）"""
    context: ExecutionContext
    operation_channel: OperationChannel                      # 必须精确为 OperationChannel.AGGREGATE_WHOLE_NODE
    consumer_node_id: str
    whole_node_prerequisite_edges: tuple[HandoverEdgeRecord, ...]  # 仅放整节点前置必选边（须经同进程协调器签发与来源绑定核验）
    optional_edges: tuple[HandoverEdgeRecord, ...] = ()      # 可选边（须经同进程协调器签发与来源绑定核验）


# --- §2.5 M12 公开端口协议（`Protocol`） (contract.md L517-L597) ---

class M12DigestVerifierProtocol(Protocol):
    """按源模块已冻结摘要规范核验实际不可变 payload_envelope 与声称 content_digest 及外部归属元数据一致；
    M12 不自创统一领域摘要算法，仅按 (producer_module, artifact_kind, digest_schema_version) 分派已冻结核验器"""

    def verify_payload_and_metadata(
        self,
        *,
        request: ArtifactSaveRequest,
    ) -> PayloadIntegrityCheckResult: ...


class M12AssetWritePort(Protocol):
    """单向只增不可变资产写端口（RS-01 / RS-02 / RS-03 / RS-04）：
    严禁提供 delete / update / overwrite / revoke_version 方法；
    并发同 IdempotencyKey 写入由存储层原子唯一约束保障（无全局锁）"""

    def save_artifact(
        self,
        request: ArtifactSaveRequest,
    ) -> SaveHandoverReceipt: ...


class M12PinnedAssetReadPort(Protocol):
    """显式固定版本成果只读端口（RS-05 固定成果面）：
    严禁提供 get_latest_* 或按日期静默取最新版方法；零默认字段回填；
    持唯一 read_port_id，通过前置守卫（QPA3）签发的投影须写入同进程可信投影登记表（不引入外部 Token/鉴权平台）"""

    @property
    def read_port_id(self) -> str: ...

    def read_pinned_asset(
        self,
        request: PinnedAssetReadRequest,
    ) -> PinnedAssetReadResult: ...


class M12FormalHistoryReadPort(Protocol):
    """RS-05 CURRENT_READ 正式历史截面与历史固定 E1 序列只读端口：
    严禁提供 get_latest_* 方法；严格区分合法空 COMPLETE(ST2)、未知 UNKNOWN(ST3)、阻断 BLOCKED(ST4/ST5) 与读故障 FAILED；
    持唯一 read_port_id，通过前置守卫（QHA3 / QSA3）签发的投影须写入同进程可信投影登记表（不引入外部 Token/鉴权平台）"""

    @property
    def read_port_id(self) -> str: ...

    def read_formal_history_snapshot(
        self,
        request: FormalHistorySnapshotRequest,
    ) -> FormalHistorySnapshotEnvelope: ...

    def read_historical_e1_series(
        self,
        request: HistoricalE1SeriesReadRequest,
    ) -> HistoricalE1SeriesEnvelope: ...


class M12HandoverCoordinatorPort(Protocol):
    """通用依赖交接与轻量整节点聚合端口：
    仅传递可信边状态、原子 NE 原因与诊断，不替代冻结消费方领域局部规则非否决，不调度业务流程；
    每个同进程协调器实例持唯一 coordinator_id、绑定同进程可信读口投影登记表及本实例已签发边登记表（不引入外部 Token/鉴权系统）：
    verify_pinned_handover_edge 与 verify_rs05_handover_edge 强制执行 AP-R50 等价检查并仅接受命中同进程可信投影登记、逐字段与原件精确相等且绑定一致的投影；
    aggregate_whole_node_edges 仅接受由本实例签发且 (consumer_node_id, principal_id, correlation_id) 精确匹配的不可变 HandoverEdgeRecord"""

    @property
    def coordinator_id(self) -> str: ...

    def verify_pinned_handover_edge(
        self,
        request: PinnedHandoverVerifyRequest,
    ) -> HandoverEdgeRecord: ...

    def verify_rs05_handover_edge(
        self,
        request: Rs05HandoverVerifyRequest,
    ) -> HandoverEdgeRecord: ...

    def aggregate_whole_node_edges(
        self,
        request: WholeNodeAggregationRequest,
    ) -> WholeNodeAggregationResult: ...


# --- §3.1 不可变输出 DTO 定义 (contract.md L605-L785) ---

@dataclass(frozen=True)
class PayloadIntegrityCheckResult:
    is_valid: bool
    verified_digest: str | None
    error_code: str | None = None                            # M12_DIGEST_PAYLOAD_MISMATCH / M12_METADATA_PAYLOAD_MISMATCH / M12_DIGEST_VERIFIER_UNFROZEN
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class AssetDescriptor:
    """不可变持久化资产官方描述符（随资产永久只读，绝不原地修改）"""
    asset_category: AssetCategory
    authority_class: AuthorityClass
    write_port: WritePortKind
    producer_module: str
    artifact_kind: str
    natural_version_key: str
    pinned_version_ref: str                                  # 保存成功后由 M12 分配的全局唯一非空固定版本引用
    subject_ref: str
    trade_date: date
    cutoff_at: datetime                                      # aware datetime
    read_semantics: str                                      # 恒 "CURRENT_READ"
    contract_version: str
    rule_version: str
    digest_schema_version: str
    content_digest: str                                      # 经源模块规范核验的不可变内容摘要
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    persisted_at: datetime                                   # aware datetime（不进入领域摘要）
    scope_version: str | None = None
    parent_version_ref: str | None = None
    plan_id: str | None = None
    plan_version: str | None = None
    scope_tag: str | None = None
    upstream_pinned_refs: tuple[str, ...] = ()
    evidence_refs: tuple[EvidenceRef, ...] = ()
    limitations_and_open_disclosures: tuple[str, ...] = ()
    target_scope_key: str = field(kw_only=True)  # G5: required, guard/read reject blank


@dataclass(frozen=True)
class SaveHandoverReceipt:
    """统一资产保存回执（与 M03/M05/M08/M09/M10 冻结回执及 M11 草案回执字段 100% 同构兼容）"""
    save_status: SaveStatus                                  # SAVED / SAVE_FAILED / NOT_ATTEMPTED
    pinned_version_ref: str | None                           # 仅 SAVED 时非空非空白；SAVE_FAILED / NOT_ATTEMPTED 恒 None
    echoed_content_digest: str | None                        # 仅 SAVED 时非空且逐字节等于 verified_digest；失败态恒 None
    idempotent_reused: bool = False                          # 同 IdempotencyKey 且经核验同 payload/摘要/归属复用既有版本时为 True
    error_code: str | None = None                            # 失败时必填规范错误码（适配上游端口时映射为源模块约定冲突码）
    diagnostics: tuple[Diagnostic, ...] = ()
    persisted_at: datetime | None = None  # F-04: aware UTC on SAVED; original row value on reuse


@dataclass(frozen=True)
class PinnedAssetReadResult:
    """显式固定版本成果只读投影（read_status 封闭于 {COMPLETE, BLOCKED, FAILED}）"""
    read_status: ArtifactStatus                              # 仅允许 COMPLETE / BLOCKED / FAILED
    save_status: SaveStatus | None                           # COMPLETE 时恒为 SaveStatus.SAVED；BLOCKED/FAILED 时如实为 None 或原值，绝不默认填 SAVED
    pinned_version_ref: str | None                           # COMPLETE 时原样回显持久化权威 pinned_version_ref
    publish_eligibility: PublishEligibility | None           # 绝不默认回填
    artifact_status: ArtifactStatus | None                   # 绝不默认回填
    descriptor: AssetDescriptor | None
    payload_view: Any | None                                 # 仅 read_status == COMPLETE 时非 None
    diagnostics: tuple[Diagnostic, ...] = ()
    projection_id: str | None = None                         # 经同进程可信读口通过前置守卫（QPA3）签发并登记的非空唯一投影标识；前置拒识态（QPA1/QPA2）恒 None
    issued_by_read_port_id: str | None = None                # 签发该投影的同进程可信读口实例标识；前置拒识态恒 None


@dataclass(frozen=True)
class FormalHistorySnapshotEnvelope:
    """RS-05 正式历史截面只读投影（read_status 封闭于 {COMPLETE, PARTIAL (IF-09), BLOCKED, UNKNOWN, FAILED}）"""
    read_status: ArtifactStatus                              # 允许 COMPLETE / PARTIAL (IF-09) / BLOCKED / UNKNOWN / FAILED
    snapshot_domain: SnapshotDomain
    echoed_snapshot_version: str | None                      # COMPLETE / PARTIAL / ST3 UNKNOWN 时原样回显持久化权威快照版本号
    trade_date: date | None
    cutoff_at: datetime | None                               # 非 None 时必 aware
    read_semantics: str                                      # 恒 "CURRENT_READ"
    snapshot_as_of_basis: str | None                         # 必填权威时点基线，缺失即 BLOCKED，绝不默认回填
    contains_same_day_t_cmd_changes: bool | None             # T-1 基线必填精确 bool (False)，缺失或 True 即 BLOCKED，绝不默认填 False
    is_verified_legal_empty: bool | None                     # 仅 COMPLETE 区分 ST1(False) vs ST2(True)；PARTIAL/非 COMPLETE 恒 None
    seed_provenance: str | None = None                       # 仅经核证授权 12-04 种子基线标注 "R_A3_20261204_FROZEN_SEED"
    records: tuple[Any, ...] = ()                            # COMPLETE/PARTIAL 可含已核证记录；UNKNOWN/BLOCKED/FAILED 恒为 ()
    isolated_unconfirmed_candidates: tuple[Any, ...] = ()    # PRIOR_ROLE_T_MINUS_1 通道 B 物理隔离未确认候选
    candidate_channel_status: str | None = None              # COMPLETE / PARTIAL / UNKNOWN（独立于通道 A）
    diagnostics: tuple[Diagnostic, ...] = ()
    projection_id: str | None = None                         # 经同进程可信读口通过前置守卫（QHA3）签发并登记的非空唯一投影标识；前置拒识态（QHA1/QHA2）恒 None
    issued_by_read_port_id: str | None = None                # 签发该投影的同进程可信读口实例标识；前置拒识态恒 None
    empty_kind: SnapshotEmptyKind | None = None              # F-06: COMPLETE only; PARTIAL and non-COMPLETE None
    coverage_items: tuple[Any, ...] = ()                     # IF-09 minimal UB-13 carrier: per-object coverage items

    def __post_init__(self) -> None:
        if self.read_status is ArtifactStatus.PARTIAL and self.is_verified_legal_empty is not None:
            raise ValueError("IF-09: PARTIAL envelope must carry is_verified_legal_empty=None")
        derived = None
        if self.read_status is ArtifactStatus.COMPLETE and type(self.is_verified_legal_empty) is bool:
            if self.records:
                derived = SnapshotEmptyKind.NON_EMPTY if self.is_verified_legal_empty is False else None
            elif self.is_verified_legal_empty is True:
                derived = SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY
            else:
                derived = SnapshotEmptyKind.FILTERED_EMPTY_NOT_LEGAL_EMPTY
        if self.empty_kind is None:
            object.__setattr__(self, "empty_kind", derived)
        elif self.empty_kind is not derived:
            raise ValueError("empty_kind inconsistent with read_status/records/is_verified_legal_empty")


@dataclass(frozen=True)
class HistoricalE1DaySlice:
    """RS-05 历史固定 E1 单交易日切片（与已冻结 M09 Contract v0.1.1 逐字段对齐）"""
    trade_date: date
    record_class: HistoryDayRecordClass                      # ELIGIBLE_VALID_E1 / GAP_NO_RECORD / GAP_SAVED_NON_EFFECTIVE_AUDIT
    mainline_id: str | None                                  # 非 GAP_NO_RECORD 时必须精确等于 request.mainline_id
    read_semantics: str | None                               # 非 GAP_NO_RECORD 时必须精确等于 "CURRENT_READ"
    pinned_version_ref: str | None                           # SM1 已返回显式请求日切片必非 GAP_NO_RECORD 且精确等于请求绑定版本（COMPLETE/UNKNOWN 均禁请求日降格 GAP_NO_RECORD）
    save_status: SaveStatus | None                           # 非 GAP_NO_RECORD 时必须为 SaveStatus.SAVED
    artifact_status: ArtifactStatus | None
    publish_eligibility: PublishEligibility | None
    cutoff_at: datetime | None                               # 非 GAP_NO_RECORD 时必 aware；d == request.trade_date 须 UTC <= request.cutoff_at
    daily_strength_label: str | None = None                  # OPEN-M09-08 冻结前恒 None
    risk_observation_confirmed: bool | None = None
    effective_version_conflict: bool = False                 # SM2 同日 >= 2 版且 OPEN-M12-06 未冻结时置 True


@dataclass(frozen=True)
class HistoricalE1SeriesEnvelope:
    """RS-05 历史固定 E1 序列读口投影（read_status 封闭于 {COMPLETE, BLOCKED, UNKNOWN, FAILED}）"""
    read_status: ArtifactStatus                              # 仅允许 COMPLETE / BLOCKED / UNKNOWN / FAILED
    select_mode: HistorySeriesSelectMode                     # pinned_e1_refs_by_date is not None（含 QSA1 拒识空元组）时填 EXPLICIT_PINNED_MAP；None 时填 EFFECTIVE_VERSION_RULE
    mainline_id: str | None
    window_start_date: date | None
    window_end_date: date | None
    read_semantics: str                                      # 恒 "CURRENT_READ"
    slices: tuple[HistoricalE1DaySlice, ...] = ()            # UNKNOWN 时允许为空或合法部分切片（未返回请求日可缺席，不强制为 ()）；若存在切片须满足窗口/无重日、非 GAP_NO_RECORD 结构一致，且 SM1 下已返回请求日切片必非 GAP_NO_RECORD 并精确匹配期望引用、未请求日仅允许合法 GAP_NO_RECORD
    effective_version_conflict: bool = False                 # 与 effective_version_conflict_dates 双向自洽：True ⇔ 清单非空无重且全在窗口内，False ⇔ 清单为 ()
    effective_version_conflict_dates: tuple[date, ...] = ()  # 保留全部冲突交易日供读口 UNKNOWN 短路与诊断留痕（对齐 F04 / OPEN-M12-06；无冲突时恒 ()）
    diagnostics: tuple[Diagnostic, ...] = ()
    projection_id: str | None = None                         # 经同进程可信读口通过前置守卫（QSA3）签发并登记的非空唯一投影标识；前置拒识态（QSA1/QSA2）恒 None
    issued_by_read_port_id: str | None = None                # 签发该投影的同进程可信读口实例标识；前置拒识态恒 None


@dataclass(frozen=True)
class HandoverEdgeRecord:
    """不可变跨模块依赖交接边记录（仅由同进程 M12HandoverCoordinatorPort 签发并绑定来源，原样保留原子 NE 原因与实际消费资格诊断，落实 F02 / F03）"""
    edge_id: str                                             # 由同进程 M12HandoverCoordinatorPort 签发的非空唯一边标识
    issued_by_coordinator_id: str                            # 签发该边的同进程 M12 协调器实例标识
    bound_consumer_node_id: str                              # 绑定的目标消费节点标识（与聚合 consumer_node_id 精确一致）
    bound_principal_id: str | None                           # 绑定的可信主体 ID（前置无主体拒识时为 None；聚合核验必非空且精确匹配）
    bound_correlation_id: str                                # 绑定的跨步骤关联标识（与聚合 context.correlation_id 精确一致）
    edge_kind: HandoverEdgeKind
    opt_fail_policy: OptionalEdgeFailPolicy | None
    source_channel: str                                      # "PINNED_ASSET" | "RS05_SNAPSHOT" | "RS05_SERIES"
    asset_category: AssetCategory | None                     # RS-05 正式历史截面/序列时为 None
    authority_class: AuthorityClass | None
    producer_module: str                                     # 固定成果填源模块；RS-05 填 "M12_RS05"
    artifact_kind: str                                       # 固定成果填 artifact_kind；RS-05 填 SnapshotDomain 或 "HISTORICAL_E1_SERIES"
    requested_ref: str | None
    echoed_ref: str | None
    upstream_content_digest: str | None
    read_status: ArtifactStatus
    upstream_artifact_status: ArtifactStatus | None
    upstream_publish_eligibility: PublishEligibility | None
    upstream_has_coexisting_not_evaluable: bool | None       # 权威原始布尔投影（绝不凭 WITHHELD 猜测填充）
    coexisting_ne_present: bool                              # 原子 NE 存在标记：PA5(H6) 或已核权威 True 的 PA7(H8) 为 True，其余 False
    consumption_cap_reasons: tuple[str, ...]                 # 保留导致受限观察/WITHHELD 封顶/拒识的原子原因码
    verdict: DependencyHandoverVerdict
    reason_codes: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class WholeNodeAggregationResult:
    """整节点前置必选边 × 可选边隔离聚合结果（严禁用于覆盖冻结消费方领域局部规则非否决）；
    前置守卫（REQUEST_GUARD / AUTH_GUARD）非法或越权短路时的确定性字段取值见附表 A.3.2"""
    consumer_node_id: str
    whole_node_required_verdict: DependencyHandoverVerdict   # 主裁定全序归并结果（前置非法短路恒 HANDOVER_REJECT_BLOCKED；ER3 且 aggregated_has_coexisting_not_evaluable is True 时唯一为 HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP，为 False 时唯一为 HANDOVER_ALLOW_OBSERVE_UNKNOWN）
    aggregated_has_coexisting_not_evaluable: bool            # 必选边原子 NE 合取封顶标记（前置非法短路恒 False）
    recommended_node_status_cap: ArtifactStatus | None       # FAILED / BLOCKED / UNKNOWN / NOT_EVALUABLE / None(放行核心计算)（前置非法短路恒 BLOCKED）
    recommended_publish_cap: PublishEligibility | None       # WITHHELD / PUBLISHABLE_WITH_LIMITS / None(放行核心计算)（前置非法短路恒 WITHHELD）
    prerequisite_edge_records: tuple[HandoverEdgeRecord, ...]  # 前置非法短路恒 ()
    optional_edge_records: tuple[HandoverEdgeRecord, ...]      # 前置非法短路恒 ()
    optional_slot_outcomes: tuple[tuple[str, str], ...]        # (artifact_kind, 隔离/传播处置码)，按 optional_edges 原序逐边保留；前置非法短路恒 ()
    diagnostics: tuple[Diagnostic, ...] = ()                   # 前置非法短路必填非空规范错误诊断


@dataclass(frozen=True)
class AuditAccessRecord:
    """RS-04 不可抵赖访问与越权审计记录（单向只增留痕）"""
    audit_id: str
    occurred_at: datetime                                    # aware datetime
    run_id: str
    correlation_id: str
    verified_caller_principal_id: str | None                 # 受控入口绑定的真实主体（缺失绑定时为 None）
    declared_caller_id: str                                  # 请求载荷自声明主体（用于冒充取证对照）
    declared_producer_module: str | None                     # 写请求自声明生产者（用于冒充取证对照）
    execution_mode: ExecutionMode
    operation_channel: OperationChannel
    target_asset_key: str
    auth_decision: AuthorizationDecisionKind
    deny_reason_code: str | None = None


@dataclass(frozen=True)
class Rs05InternalAnchorAuditRecord:
    """Stage-1 B-5 independent immutable anchor audit (not AuditAccessRecord)."""
    snapshot_domain: str
    snapshot_version: str
    content_digest: str
    digest_schema_version: str
    authorization_ref: str
    source_attestation_id: str
    source_member_set_sha256: str
    mainlines_input_sha256: str
    mainlines_strong_input_sha256: str
    produced_at: datetime
    loader_version: str
    record_count: int
    live_count: int


# --- 阶段4 DEV-M14-01 subject universe attestation（规格 §3.3，
# Mira #15 7686719373 确认合同形状）---

@dataclass(frozen=True)
class SubjectUniverseAttestation:
    """M12Service 同一实例签发的对象全集完整性凭证（进程内登记为准）。

    本 DTO 本身不是证明：verify 必须命中同一 M12Service 实例登记并逐
    字段全等，伪造 DTO、换实例、过期、换主体/correlation/path 全拒。
    """
    attestation_id: str
    principal_id: str
    correlation_id: str
    pinned_version_ref: str
    content_digest: str
    predicate_id: str
    predicate_version: str
    predicate_digest: str
    subject_id_field_path: str
    universe_digest: str
    partition_digest: str


@dataclass(frozen=True)
class VerifiedSubjectUniverse:
    """attestation 复核通过后回的完整全集与分区（原序由谓词求值定）。"""
    attestation: SubjectUniverseAttestation
    universe_ids: tuple[str, ...]
    eligible_ids: tuple[str, ...]
    skipped_live_existing_ids: tuple[str, ...]


# --- §3.3 规范错误与诊断码表 (contract.md L813-L844) ---

M12_INVALID_EXECUTION_CONTEXT = "M12_INVALID_EXECUTION_CONTEXT"
M12_INVALID_CUTOFF = "M12_INVALID_CUTOFF"
M12_INVALID_READ_SEMANTICS = "M12_INVALID_READ_SEMANTICS"
M12_IMPLICIT_LATEST_FORBIDDEN = "M12_IMPLICIT_LATEST_FORBIDDEN"
M12_RAW_SQL_FORBIDDEN = "M12_RAW_SQL_FORBIDDEN"
M12_PERMISSION_DENIED = "M12_PERMISSION_DENIED"
M12_READONLY_MODE_WRITE_DENIED = "M12_READONLY_MODE_WRITE_DENIED"
M12_FORMAL_CMD_BOUNDARY_VIOLATION = "M12_FORMAL_CMD_BOUNDARY_VIOLATION"
M12_ON_DEMAND_PORT_CLOSED = "M12_ON_DEMAND_PORT_CLOSED"
M12_BYPASS_M01_FORBIDDEN = "M12_BYPASS_M01_FORBIDDEN"
M12_DIGEST_PAYLOAD_MISMATCH = "M12_DIGEST_PAYLOAD_MISMATCH"
M12_METADATA_PAYLOAD_MISMATCH = "M12_METADATA_PAYLOAD_MISMATCH"
M12_DIGEST_VERIFIER_UNFROZEN = "M12_DIGEST_VERIFIER_UNFROZEN"
M12_VERSION_CONFLICT = "M12_VERSION_CONFLICT"
M12_STORE_IO_OR_TX_FAILED = "M12_STORE_IO_OR_TX_FAILED"
M12_ASSET_NOT_FOUND = "M12_ASSET_NOT_FOUND"
M12_ASSET_CLASS_OR_PLAN_MISMATCH = "M12_ASSET_CLASS_OR_PLAN_MISMATCH"
M12_MISSING_REQUIRED_AUTH_META = "M12_MISSING_REQUIRED_AUTH_META"
M12_SEED_UNVERIFIED_OR_UNAPPROVED = "M12_SEED_UNVERIFIED_OR_UNAPPROVED"
M12_RS05_SNAPSHOT_NOT_FOUND = "M12_RS05_SNAPSHOT_NOT_FOUND"
M12_RS05_COVERAGE_UNKNOWN = "M12_RS05_COVERAGE_UNKNOWN"
M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT = "M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT"
M12_E1_SERIES_EXPLICIT_REF_INVALID = "M12_E1_SERIES_EXPLICIT_REF_INVALID"
M12_E1_SERIES_SAME_DAY_MULTI_VERSION_CONFLICT = "M12_E1_SERIES_SAME_DAY_MULTI_VERSION_CONFLICT"
M12_HANDOVER_ECHO_OR_SAVE_INVALID = "M12_HANDOVER_ECHO_OR_SAVE_INVALID"
M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH = "M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH"
M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY = "M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY"
M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP = "M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP"

M12_ERROR_CODES: frozenset[str] = frozenset({
    M12_INVALID_EXECUTION_CONTEXT,
    M12_INVALID_CUTOFF,
    M12_INVALID_READ_SEMANTICS,
    M12_IMPLICIT_LATEST_FORBIDDEN,
    M12_RAW_SQL_FORBIDDEN,
    M12_PERMISSION_DENIED,
    M12_READONLY_MODE_WRITE_DENIED,
    M12_FORMAL_CMD_BOUNDARY_VIOLATION,
    M12_ON_DEMAND_PORT_CLOSED,
    M12_BYPASS_M01_FORBIDDEN,
    M12_DIGEST_PAYLOAD_MISMATCH,
    M12_METADATA_PAYLOAD_MISMATCH,
    M12_DIGEST_VERIFIER_UNFROZEN,
    M12_VERSION_CONFLICT,
    M12_STORE_IO_OR_TX_FAILED,
    M12_ASSET_NOT_FOUND,
    M12_ASSET_CLASS_OR_PLAN_MISMATCH,
    M12_MISSING_REQUIRED_AUTH_META,
    M12_SEED_UNVERIFIED_OR_UNAPPROVED,
    M12_RS05_SNAPSHOT_NOT_FOUND,
    M12_RS05_COVERAGE_UNKNOWN,
    M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
    M12_E1_SERIES_EXPLICIT_REF_INVALID,
    M12_E1_SERIES_SAME_DAY_MULTI_VERSION_CONFLICT,
    M12_HANDOVER_ECHO_OR_SAVE_INVALID,
    M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,
    M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,
    M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP,
})
