"""AlphaPilot Phase 1A M12 协作骨架引擎（C1-C6，Contract v0.1）。

依据 contract.md §2.4/§3.2/§3.3/§4/§5.2/附表 A（138 态）与实现架构简报。
纯逻辑（守卫 / 状态分类器 / 聚合）与 M12Service 同居一文件；服务层真正
调用纯分类器，不维护第二套逻辑。存储经注入的 repository（鸭子协议，见
架构简报），本文件零 SQL、零 mock/fallback/静默默认值。

未定项处置（原文未给唯一定义处，fail-closed 并在此登记，报告同步）：
1. 阶段内多项违约只报首命中码（顺序即本文件守卫顺序）；原始 SQL 检测只拒
   SQL 结构（SELECT..FROM/INSERT INTO/UPDATE..SET/DELETE FROM/DROP·ALTER·
   CREATE·TRUNCATE 表对象/UNION SELECT/分号后关键字/SQL 注释），单个
   select/update/order 等合法标识放行（Contract L476/L821）。
2. 正式台账标记集 = contains_formal_state_mutation_intent，或 artifact_kind
   以 ``CMD_`` 开头或含 ``FORMAL_LEDGER``/``FORMAL_STATE``。
3. pinned_version_ref = ``m12:{category}:{producer}:{kind}:{natural}``，各段
   urllib quote(safe="")，无歧义且由幂等键确定。
4. publish_eligibility 行字段 = 保存时 digest_publish_eligibility；PA3
   （NOT_PUBLISHED）只在纯分类器层可达。必备权威字段 = 资产行封闭清单
   REQUIRED_ASSET_ROW_FIELDS，加 payload 上实际存在的权威布尔字段非 None。
5. RI 重叠优先序：不存在 > 可判定的类别/方案不匹配（零泄露）> 缺字段。
   ST 重叠：不存在/错配 > 种子未授权 > 缺字段/污染 > 覆盖未知。ST5 回显
   错配用 M12_RS05_SNAPSHOT_NOT_FOUND（§3.3 无 ECHO_MISMATCH 码）。非法来源
   /未生效记录整截面 ST5（不剔除后照常返回）。合法空 = coverage VERIFIED
   且过滤后为空。REGISTRY/LIVE_SCOPE/FORMAL_FADE_CMD 无固定 basis 值，只核
   非空与请求期望（若给）。
6. E1 识别 = 行权威 producer M09 且 artifact_kind 含 E1_SINGLE_CYCLE
   （三审 H1，载荷缺失/篡改不改适用域）；窗口逐
   自然日（交易日历未定），COMPLETE 每日一条切片；FAILED/BLOCKED/UNKNOWN/
   NOT_EVALUABLE 或 WITHHELD/NOT_PUBLISHED = GAP_SAVED_NON_EFFECTIVE_AUDIT
   （设计 D277），COMPLETE/PARTIAL 可发布 = ELIGIBLE_VALID_E1；
   daily_strength_label/risk_observation_confirmed 恒 None（OPEN）。SI4 覆盖
   不可证无存储标记，服务层不可达（纯分类器覆盖），SM2 多版 UNKNOWN 可达。
7. PA 重叠：PA1/PA2/PA3（原文未写「无违约」）先于 PA4 优先守卫。H3/H7/H9
   无对应规范码，reason_codes=()（诊断说明）；H1 透传存储码，H2 透传读口
   原码+ECHO 码，H5 恰单元素未发布码。consumption_cap_reasons=reason_codes。
   RE1/RE2 且状态缺失时 PA 占位 PA4（RE 已短路裁定）。
8. 可选期望 None = 不校验；expected_trade_date 精确相等；downstream cutoff
   = context.cutoff_at；member_root_ids 有序相等；causal 字段从 payload 同名
   属性取，consumed_rc08a_pinned_version_ref 缺名时映射 M09 E1
   evidence_layer.m10_pre_pinned_version_ref（存量无同名字段）。
9. EO4 错配码集 = {绑定/因果, 类别/方案, 回显/保存}。EO5-PROPAGATE 打
   FAILED caps 时 whole_node_required_verdict 保持必选归约值；ER5xEO3 caps
   恒 None/None（PARTIAL 封顶归消费方）。
10. 每次公开读写/交接/聚合恰落一条不可变审计（设计 L265/L382、Contract
    L38/L771-784）：可用结果 ALLOWED+deny_reason_code=None，拒识/失败
    DENIED+首个规范码（无规范码的纯状态拒识为 None）。审计落库失败
    fail-closed：不返回成功/可信投影/可信边，记录留 failed_audit_records；
    save 已写库时回执 SAVE_FAILED 且诊断明示资产已存在、不得当未写。
    projection/edge 登记各有界（默认上限 1024 条、TTL 3600 秒，构造参数
    只许调小），真实单调时钟过期与 FIFO 淘汰后一律不可信。前置拒识边
    审计成功时照常签发登记（bound_principal_id 可为 None，聚合时必被拒）。
    摘要核验注册表冻结且服务不接受注入（仅 M03/M05/M08/M09/M10）；
    R-a3 种子无构造开关、OPEN-M12-02 关闭前恒 ST4。
11. 摘要核验归属：只核 payload 实际存在的字段（异名表：M03 analysis_date/
    composite_status/provenance.read_semantics 等），枚举比 .value；无规范
    派生的 subject_ref/natural key 不自造口径（M05/M08 自然键、M09/M10
    study_version 含于自然键、entry_kind 与 artifact_kind 一致时核）。
    evidence_refs 可为空清单，非空时逐条核必备字段。预算门阈值保留；
    BUDGET_ALERT 只是运维诊断类型（BUDGET_ALERT_DIAGNOSTIC_CODE），与
    §3.3 规范错误码分离，永不进 error_code/deny_reason_code；STOP/故障
    = 存储故障码。
12. HS2 时 K_ver/R_int/S_truth/S_int 不可知，服务层传占位态进纯分类器
    （故障优先，输出与占位无关）；损坏记录读口归 RI4/ST6，序列归 HS2。
13. has_internal_scope_conflict 无默认：classify_pa 必传，None/非 exact
    bool/True 均 PA4（PA1/2/3 优先序不变）；带该权威字段的载荷及 M07
    载荷缺失/None/非 bool 一律阻断。Contract L1101 把它定为 M07 S4 类
    冲突、L866 清单含多类适用域字段，冻结的 M03/M05/M09/M10 载荷根本
    无此字段，故无此权威字段的非 M07 载荷按不适用处理，不冒充缺失回填
    亦不把 PA8 正例全数打成 PA4（冲突点见交付回执，待裁是否改合同）。
14. T07/T10/T13/T14（复审第 2 轮）：正式记录与隔离候选 is_confirmed 必
    exact bool（正式另须 True）；M09 E1 固定读必查嵌套
    evidence_layer.m10_pre_pinned_version_ref 非空；正式记录
    cmd_applied_at 必 aware（datetime 或带时区 ISO 字符串）、不晚于截面/
    上下文 cutoff，T-1 域另须本地日期早于 trade_date；池域按
    QualificationKey 四元键去重（全等重复去重、同键异内容阻断、缺键
    阻断）；合法空只认持久化 is_verified_legal_empty=True，空而
    False/缺失 = ST3（先验角色即 IDENTITY_UNKNOWN），非空而 True 冲突
    阻断、缺失阻断；过滤后为空不升 ST2。
15. 三审（2026-12-11，Mira #15 7619439899）：E1 行适用域以行权威定，
    载荷 entry_kind 须一致、嵌套与顶层同名权威引用各自同查（非互斥）；
    cmd_applied_at 先归一化 UTC+8 业务时区再取日期，cutoff 仍 aware
    瞬时比较；非空截面合法空冲突/缺失先于 coverage UNKNOWN，空而
    False/缺失 ST3、True 且覆盖合法才 ST2；``--`` 只在 SQL 上下文判
    注释（Mira 裁定撤销上轮 x--comment 反例，纯标识 ABC--DEF /
    600001.SH--v2 / m05--revision-1 放行）。3 项合同冲突只登记不修
    不伪造：ST1 过滤后为空信封（COMPLETE/False/空记录与信封全绑定
    ``legal_empty == (records 为空)`` 不一致）、T15f 期望错配先落可信
    登记 PERMISSION_DENIED 而非合同 BINDING 码、has_internal_scope_
    conflict 适用域（见 13）。
16. 阶段4（DEV-M14-01 / B4-08，Mira 批复 #15 7685895145、补批
    7686058926、接口规格 §3.3/包 C）：现 repository 的
    ``get_asset_by_ref`` 是单 SELECT 隐式事务（单语句原子行快照），
    不是 REPEATABLE READ 只读事务，本文件不冒充。腿一由同一
    M12Service 以 READ_PINNED 真读 M05 并全核 descriptor/digest 后
    签发进程内 attestation；腿二不改 repository 接口，而以数据库
    BEFORE UPDATE/DELETE/TRUNCATE 不可变触发器（m12_postgres
    ensure_schema）+ 腿一复核 + CW 保存前（verifier 通过后、insert
    前）经同一 repository 重读 manifest 的 M05 行并核
    ref/digest/SAVED 全等替代。诚实边界：保存前重读与 insert 是两个
    连接/事务，不宣称同事务；不可变触发器使已保存 M05 行不能被
    UPDATE/DELETE/TRUNCATE 改写，重读核的是行仍在且摘要未变，
    owner 级 DDL（DROP）不在触发器可达面。若 Mira 不认此读法，唯一
    替代是另批 repository 只读事务方法。CW 路由合取 M14 五硬门；
    WR verifier 合取 AP_R26 硬门，Mira #15 7688397123 确认登记表
    16 MiB 工程硬限后只注册 M13 草稿生产路由；批准/发布 kind 恒不
    注册。Protocol 8 法
    中 minimal 只认 REPORT_DRAFT，余七法 fail-closed 且零写库；
    stale 端口不注入，恒由 M13 披露 STALE_CHECK_UNKNOWN。
"""

from __future__ import annotations

import hashlib
import itertools
import re
import time
import uuid
from collections import OrderedDict
from collections.abc import Mapping as _Mapping
from dataclasses import dataclass, fields as _dataclass_fields, is_dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from urllib.parse import quote

from core.contracts.m01 import Diagnostic
from core.contracts.m02 import EquityDailyAnchorSnapshot, MarketEnvironmentComposite
from core.contracts.m05 import FixedCandidateSet
from core.contracts.m06 import IndustryLogicEvaluationResult
from core.contracts.m07 import MarketRecognitionResult
from core.contracts.m08 import MainlineAdjudicationBatchResult
from core.contracts.m13 import (
    SNAPSHOT_ORDER_PROJECTION_PROVIDER_M12,
    ApprovalState,
    ApprovedSnapshotSavePayload,
    AssetDeliveryMode,
    AudienceView,
    DimensionSnapshotOrderProjection,
    DisclosureItem,
    DisclosureTier,
    EmbeddedChartEntry,
    GenerationMode,
    MinimalTargetAuthMetadata,
    ObjectHistoryQueryProjection,
    PinnedRefDigestAnchor,
    PublishAuthorizationSavePayload,
    PublishState,
    ReportDocumentModel,
    ReportDraftSavePayload,
    ReportGateStatus,
    ReportSectionBlock,
    ReportType,
    T3SuppressionEntry,
    WrCommitGuardReceipt,
    WrRecordNamespace,
)
from core.contracts.m14 import (
    AssemblyEdgeClass,
    AssemblyNodeExecutionRecord,
    AssemblySafetyGuardrails,
    AuditOnlyPinnedRefEntry,
    DeclaredNodeRole,
    ExplicitGapDisclosureEntry,
    FormalHistoryAnchorBundle,
    FullMarketLiveAnchorProjection,
    LiveAnchorVerdict,
    M14DiagnosticCode,
    NodeAssemblyDisposition,
    PinnedModuleRefEntry,
    PostMarketReviewResultSet,
    SemanticHandoverEdgeProjection,
    SubjectUniverseSourceSpec,
)
from core.contracts.m12 import (
    ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND,
    FORBIDDEN_FORMAL_RECORD_SOURCES,
    FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    ON_DEMAND_AP_R50_CALLER_KINDS,
    POOL_BASELINE_BASIS_T_MINUS_1,
    PRIOR_ANCHOR_BASIS_T_MINUS_1,
    READONLY_EXECUTION_MODES,
    SEED_PROVENANCE_R_A3_20261204,
    ArtifactSaveRequest,
    ArtifactStatus,
    AssetCategory,
    AssetDescriptor,
    AuditAccessRecord,
    AuthorityClass,
    AuthorizationDecisionKind,
    CallerKind,
    DependencyHandoverVerdict,
    ExecutionContext,
    FormalHistorySnapshotEnvelope,
    FormalHistorySnapshotRequest,
    HandoverBindingExpectation,
    HandoverEdgeKind,
    HandoverEdgeRecord,
    HistoricalE1DaySlice,
    HistoricalE1SeriesEnvelope,
    HistoricalE1SeriesReadRequest,
    HistoryDayRecordClass,
    HistorySeriesSelectMode,
    OperationChannel,
    OptionalEdgeFailPolicy,
    PayloadIntegrityCheckResult,
    PinnedAssetReadRequest,
    PinnedAssetReadResult,
    PinnedHandoverVerifyRequest,
    PublishEligibility,
    Rs05HandoverKind,
    Rs05HandoverVerifyRequest,
    Rs05SeriesExpectation,
    Rs05SnapshotExpectation,
    SaveHandoverReceipt,
    SaveStatus,
    SnapshotDomain,
    SnapshotEmptyKind,
    SubjectUniverseAttestation,
    VerifiedSubjectUniverse,
    WholeNodeAggregationRequest,
    WholeNodeAggregationResult,
    WritePortKind,
    M12_ASSET_CLASS_OR_PLAN_MISMATCH,
    M12_ASSET_NOT_FOUND,
    M12_BYPASS_M01_FORBIDDEN,
    M12_DIGEST_PAYLOAD_MISMATCH,
    M12_DIGEST_VERIFIER_UNFROZEN,
    M12_E1_SERIES_EXPLICIT_REF_INVALID,
    M12_E1_SERIES_SAME_DAY_MULTI_VERSION_CONFLICT,
    M12_FORMAL_CMD_BOUNDARY_VIOLATION,
    M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,
    M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP,
    M12_HANDOVER_ECHO_OR_SAVE_INVALID,
    M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,
    M12_IMPLICIT_LATEST_FORBIDDEN,
    M12_INVALID_CUTOFF,
    M12_INVALID_EXECUTION_CONTEXT,
    M12_INVALID_READ_SEMANTICS,
    M12_METADATA_PAYLOAD_MISMATCH,
    M12_MISSING_REQUIRED_AUTH_META,
    M12_ON_DEMAND_PORT_CLOSED,
    M12_PERMISSION_DENIED,
    M12_RAW_SQL_FORBIDDEN,
    M12_READONLY_MODE_WRITE_DENIED,
    M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
    M12_RS05_COVERAGE_UNKNOWN,
    M12_RS05_SNAPSHOT_NOT_FOUND,
    M12_SEED_UNVERIFIED_OR_UNAPPROVED,
    M12_STORE_IO_OR_TX_FAILED,
    M12_VERSION_CONFLICT,
)
from core.contracts.rs05_seed import Stage5bSeedProof
from engines.support_engine.rs05_internal_anchor import (
    ANCHOR_DOMAIN, ANCHOR_SNAPSHOT_VERSION, validate_internal_anchor_row,
)
from engines.support_engine.rs05_stage5b_seed import (
    APPROVED_DIGESTS as _SEED_APPROVED_DIGESTS,
    AUTHORIZED_DOMAINS_BY_PRINCIPAL as _SEED_DOMAINS_BY_PRINCIPAL,
    ISOLATED_SCHEMA as _SEED_ISOLATED_SCHEMA,
    PACKAGE_ID as _SEED_PACKAGE_ID,
    REQUEST_CUTOFF_AT as _SEED_REQUEST_CUTOFF_AT,
    SEED_DOMAIN_ORDER as _SEED_DOMAIN_ORDER,
    SEED_SPECS as _SEED_SPECS,
    TARGET_DATE as _SEED_TARGET_DATE,
    SeedSnapshot as _SeedSnapshot,
    audit_evidence_from_package_audit as _seed_audit_evidence,
    seed_spec_for as _seed_spec_for,
    validate_seed_package as _validate_seed_package,
    validate_seed_row as _validate_seed_row,
)


def _seed_repository_target_allowed(schema: Any, dbname: Any) -> bool:
    """Closed seed schema/database pairs; unknown identity is denied."""
    if schema == "public":
        return dbname == "alphapilot_m12"
    return bool(
        schema == _SEED_ISOLATED_SCHEMA
        and isinstance(dbname, str)
        and re.fullmatch(r"alphapilot_cmd_iso_[a-z0-9_]*", dbname))


# 阶段4 §3.3：M12 与 M14 必须 import 同一 evaluate 函数对象（探针以
# ``is`` 证明）；subject_universe 不 import M12/M14 引擎，无环。
from engines.support_engine.stage4_identity import (
    report_version_from_payload,
    result_set_version_from_payload,
    validate_plain_any,
)
from engines.support_engine.subject_universe import evaluate_m05_candidate_universe

# ---------------------------------------------------------------------------
# Repository 接口（架构简报；postgres 侧 import 本节）
# ---------------------------------------------------------------------------


class M12StoreError(Exception):
    """底层存储 I/O / 事务故障（HS2）。"""


class M12CorruptedRecord(Exception):
    """持久化记录损坏 / 反序列化异常（RI4 / ST6 / 序列 HS2）。"""


@dataclass(frozen=True)
class BudgetCheck:
    status: str  # "OK" | "ALERT" | "STOP"
    disk_avail_bytes: int
    db_bytes: int
    message: str


# repository 鸭子协议：
#   check_budget() -> BudgetCheck
#   insert_asset(row: dict) -> tuple[bool, dict]
#   get_asset_by_ref(pinned_version_ref: str) -> dict | None
#   list_assets(*, producer_module, date_from, date_to) -> tuple[dict, ...]
#   get_snapshot(*, snapshot_domain, snapshot_version) -> dict | None
#   append_audit(record: AuditAccessRecord) -> None

REQUIRED_ASSET_ROW_FIELDS = (
    "asset_category", "authority_class", "write_port", "producer_module",
    "artifact_kind", "natural_version_key", "pinned_version_ref",
    "subject_ref", "target_scope_key", "trade_date", "cutoff_at", "read_semantics",
    "contract_version", "rule_version", "digest_schema_version",
    "content_digest", "artifact_status", "digest_publish_eligibility",
    "publish_eligibility", "save_status", "persisted_at", "payload",
)
T_MINUS_1_DOMAINS = frozenset({
    SnapshotDomain.PRIOR_ROLE_T_MINUS_1,
    SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
    SnapshotDomain.OBSERVATION_POOL_T_MINUS_1,
})
EXPECTED_BASIS_BY_DOMAIN = {
    SnapshotDomain.PRIOR_ROLE_T_MINUS_1: PRIOR_ANCHOR_BASIS_T_MINUS_1,
    SnapshotDomain.ACTIVE_POOL_T_MINUS_1: POOL_BASELINE_BASIS_T_MINUS_1,
    SnapshotDomain.OBSERVATION_POOL_T_MINUS_1: POOL_BASELINE_BASIS_T_MINUS_1,
}
# 运维诊断类型，非 Contract §3.3 规范错误码（不得进 error_code/审计拒绝码）
BUDGET_ALERT_DIAGNOSTIC_CODE = "BUDGET_ALERT"
REGISTRY_MAX_ENTRIES = 1024
REGISTRY_TTL_SECONDS = 3600.0
_SQL_KEYWORD = r"(?:select|insert|update|delete|drop|alter|create|truncate|grant|union)"
_SQL_PATTERN = re.compile(
    r"\bselect\b.+\bfrom\b"
    r"|\binsert\s+into\b"
    r"|\bupdate\s+\S+\s+set\b"
    r"|\bdelete\s+from\b"
    r"|\b(?:drop|alter|create|truncate)\s+(?:table|database|schema|index|view)\b"
    r"|\bgrant\b.+\bon\b"
    r"|\bunion\s+(?:all\s+)?select\b"
    r"|;\s*" + _SQL_KEYWORD + r"\b"
    # -- 只在 SQL 上下文判注释 (Mira 三审裁定: 纯标识 ABC--DEF /
    # 600001.SH--v2 / m05--revision-1 / x--comment 放行): 行首、空白
    # 分隔、关键字/运算符/引号表达式后
    r"|(?m:^\s*--)"
    r"|\s--"
    r"|--\s"
    r"|\b(?:or|and|not|where|having|like|in|is|null|select|from|union|"
    r"insert|update|delete|drop|alter|create|truncate|grant)\b[^\n]*--"
    r"|(?:=|<>|!=|>=|<=|<|>|\(|,|;|'|\")\s*\S*--"
    r"|/\*.*\*/",
    re.IGNORECASE | re.DOTALL,
)
TRADE_DATE_TZ = timezone(timedelta(hours=8))  # 交易日业务时区 UTC+8


def _diag(code: str, message: str, field: str | None = None) -> Diagnostic:
    return Diagnostic(code=code, message=message, field=field)


def is_aware(value: Any) -> bool:
    return (
        isinstance(value, datetime)
        and value.tzinfo is not None
        and value.utcoffset() is not None
    )


def is_blank(value: Any) -> bool:
    return not isinstance(value, str) or not value.strip()


def is_implicit_ref(value: Any) -> bool:
    return is_blank(value) or value.strip().lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS


def contains_raw_sql(value: Any) -> bool:
    return isinstance(value, str) and _SQL_PATTERN.search(value) is not None


def _value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


# ---------------------------------------------------------------------------
# C1 REQUEST_GUARD / C2 AUTH_GUARD（纯函数）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GuardFailure:
    code: str
    message: str
    field: str | None = None
    audit: bool = False

    @property
    def diagnostic(self) -> Diagnostic:
        return _diag(self.code, self.message, self.field)


def _fail(code, message, field=None, audit=False) -> GuardFailure:
    return GuardFailure(code, message, field, audit)


def request_guard_common(
    context: ExecutionContext,
    channel: OperationChannel,
    expected: frozenset[OperationChannel],
) -> GuardFailure | None:
    if channel not in expected:
        return _fail(M12_INVALID_EXECUTION_CONTEXT,
                     f"operation_channel {channel!r} 与入口不匹配", "operation_channel")
    for name in ("run_id", "correlation_id", "purpose"):
        if is_blank(getattr(context, name)):
            return _fail(M12_INVALID_EXECUTION_CONTEXT, f"context.{name} 空/空白", name)
    if not is_aware(context.cutoff_at):
        return _fail(M12_INVALID_CUTOFF, "context.cutoff_at naive", "cutoff_at")
    if context.read_semantics != "CURRENT_READ":
        return _fail(M12_INVALID_READ_SEMANTICS,
                     f"read_semantics={context.read_semantics!r} != CURRENT_READ",
                     "read_semantics")
    return None


def _check_refs(pairs) -> GuardFailure | None:
    for name, value in pairs:
        if value is not None and is_implicit_ref(value):
            return _fail(M12_IMPLICIT_LATEST_FORBIDDEN,
                         f"{name} 为空/隐式版本通配", name)
    return None


def _check_sql(pairs) -> GuardFailure | None:
    for name, value in pairs:
        if contains_raw_sql(value):
            return _fail(M12_RAW_SQL_FORBIDDEN, f"{name} 含原始 SQL 企图", name, audit=True)
    return None


def auth_guard_principal(context: ExecutionContext) -> GuardFailure | None:
    """可信主体存在 + 反冒充 + principal 合法性不变量（全入口）。"""
    p = context.verified_caller_principal
    if p is None or is_blank(p.principal_id):
        return _fail(M12_PERMISSION_DENIED, "缺 verified_caller_principal",
                     "verified_caller_principal", audit=True)
    if (context.caller_id != p.principal_id or context.caller_kind != p.caller_kind
            or context.execution_mode != p.execution_mode_bound):
        return _fail(M12_PERMISSION_DENIED, "自声明身份与可信主体不符（冒充）",
                     "caller_id", audit=True)
    upper = ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND[p.caller_kind]
    if not frozenset(p.allowed_write_ports) <= upper:
        return _fail(M12_PERMISSION_DENIED, "allowed_write_ports 越出 caller_kind 上限",
                     "allowed_write_ports", audit=True)
    if p.execution_mode_bound in READONLY_EXECUTION_MODES and p.allowed_write_ports:
        return _fail(M12_PERMISSION_DENIED, "只读模式主体携带非空写口",
                     "allowed_write_ports", audit=True)
    return None


def ap_r50_guard(context: ExecutionContext, is_on_demand: bool = False,
                 *, read_port: bool = True) -> GuardFailure | None:
    """AP-R50 不可降级：自填 False 不降级 AI/TEMP；核心旁路先于按需关闭。"""
    p = context.verified_caller_principal
    assert p is not None
    if read_port and p.caller_kind is CallerKind.CORE_PRODUCER and is_on_demand is True:
        return _fail(M12_BYPASS_M01_FORBIDDEN, "核心模块借 AP-R50 绕过 M01",
                     "is_on_demand_external_or_ai_query", audit=True)
    effective = (p.caller_kind in ON_DEMAND_AP_R50_CALLER_KINDS) or (
        read_port and bool(is_on_demand))
    if effective and p.on_demand_ap_r50_authorized is False:
        return _fail(M12_ON_DEMAND_PORT_CLOSED, "AP-R50 按需查询未授权",
                     "on_demand_ap_r50_authorized", audit=True)
    return None


def make_audit_record(context: ExecutionContext, channel: OperationChannel,
                      target_asset_key: str, failure: GuardFailure | None = None,
                      declared_producer_module: str | None = None, *,
                      auth_decision: AuthorizationDecisionKind | None = None,
                      deny_reason_code: str | None = None) -> AuditAccessRecord:
    """Contract L771-784：成功 ALLOWED+None；拒识/失败 DENIED+规范码（可无码）。"""
    if failure is not None:
        auth_decision, deny_reason_code = AuthorizationDecisionKind.DENIED, failure.code
    if auth_decision is None:
        raise ValueError("审计记录必须显式给出 failure 或 auth_decision，零默认")
    if auth_decision is AuthorizationDecisionKind.ALLOWED:
        deny_reason_code = None
    p = context.verified_caller_principal
    return AuditAccessRecord(
        audit_id=f"m12-audit-{uuid.uuid4().hex}",
        occurred_at=datetime.now(timezone.utc),
        run_id=context.run_id, correlation_id=context.correlation_id,
        verified_caller_principal_id=p.principal_id if p is not None else None,
        declared_caller_id=context.caller_id,
        declared_producer_module=declared_producer_module,
        execution_mode=context.execution_mode, operation_channel=channel,
        target_asset_key=str(target_asset_key),
        auth_decision=auth_decision,
        deny_reason_code=deny_reason_code,
    )


_SAVE_CHANNELS = frozenset({OperationChannel.RW_SAVE, OperationChannel.CW_SAVE,
                            OperationChannel.WR_SAVE, OperationChannel.OP_SAVE})
_SAVE_BINDING = {
    OperationChannel.RW_SAVE: (WritePortKind.RW, AssetCategory.CORE_AUTHORITATIVE,
                               AuthorityClass.CORE_AUTHORITATIVE_RESEARCH),
    OperationChannel.CW_SAVE: (WritePortKind.CW, AssetCategory.APPLICATION_WORKSHOP,
                               AuthorityClass.WORKSHOP_APPLICATION_STUDY),
    OperationChannel.WR_SAVE: (WritePortKind.WR, AssetCategory.REPORT,
                               AuthorityClass.REPORT_DOCUMENT),
    OperationChannel.OP_SAVE: (WritePortKind.OP, AssetCategory.CONTROLLED_OPINION,
                               AuthorityClass.CONTROLLED_OPINION_NOTE),
}
FORMAL_LEDGER_MARKERS = ("FORMAL_LEDGER", "FORMAL_STATE")


def save_request_guard(req: ArtifactSaveRequest) -> GuardFailure | None:
    failure = request_guard_common(req.context, req.operation_channel, _SAVE_CHANNELS)
    if failure:
        return failure
    if not is_aware(req.cutoff_at):
        return _fail(M12_INVALID_CUTOFF, "request.cutoff_at naive", "cutoff_at")
    if req.read_semantics != "CURRENT_READ":
        return _fail(M12_INVALID_READ_SEMANTICS, "写请求 read_semantics 非 CURRENT_READ",
                     "read_semantics")
    for ref in req.evidence_refs:
        for name in ("cutoff_at", "event_time", "visible_or_imported_at"):
            value = getattr(ref, name)
            if value is not None and not is_aware(value):
                return _fail(M12_INVALID_CUTOFF, f"evidence_refs.{name} naive", name)
    for name in ("producer_module", "artifact_kind", "subject_ref", "target_scope_key",
                 "contract_version", "rule_version", "digest_schema_version",
                 "content_digest"):
        if is_blank(getattr(req, name)):
            return _fail(M12_INVALID_EXECUTION_CONTEXT, f"{name} 空/空白", name)
    pairs = [("natural_version_key", req.natural_version_key),
             ("parent_version_ref", req.parent_version_ref)]
    pairs += [("upstream_pinned_refs", v) for v in req.upstream_pinned_refs]
    pairs += [("referenced_pinned_versions", v) for v in req.referenced_pinned_versions]
    return _check_refs(pairs)


def save_auth_guard(req: ArtifactSaveRequest) -> GuardFailure | None:
    failure = auth_guard_principal(req.context)
    if failure:
        return failure
    p = req.context.verified_caller_principal
    assert p is not None
    if req.context.execution_mode in READONLY_EXECUTION_MODES:
        return _fail(M12_READONLY_MODE_WRITE_DENIED, "只读/文件验证模式零正式写权",
                     "execution_mode", audit=True)
    kind = req.artifact_kind
    if (req.contains_formal_state_mutation_intent or kind.startswith("CMD_")
            or any(m in kind for m in FORMAL_LEDGER_MARKERS)):
        return _fail(M12_FORMAL_CMD_BOUNDARY_VIOLATION, "企图经 M12 直写正式状态",
                     "artifact_kind", audit=True)
    if (req.target_write_port, req.asset_category, req.authority_class) != \
            _SAVE_BINDING[req.operation_channel]:
        return _fail(M12_PERMISSION_DENIED, "通道/写口/类别/权威强绑定不符",
                     "target_write_port", audit=True)
    if req.operation_channel is OperationChannel.RW_SAVE:
        if req.plan_id is not None or req.plan_version is not None:
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "RW plan_id/plan_version 恒 None",
                         "plan_id", audit=True)
    elif req.operation_channel is OperationChannel.CW_SAVE:
        if is_blank(req.plan_id) or is_blank(req.plan_version):
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "CW 缺 plan_id/plan_version",
                         "plan_id", audit=True)
        if req.plan_id not in p.allowed_plan_ids:
            return _fail(M12_PERMISSION_DENIED, "plan_id 不在 allowed_plan_ids",
                         "plan_id", audit=True)
        if req.plan_id != req.context.plan_id or req.plan_version != req.context.plan_version:
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "CW 方案与 context 不一致",
                         "plan_id", audit=True)
    elif req.operation_channel is OperationChannel.WR_SAVE:
        if is_blank(req.report_type) or is_blank(req.template_version):
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "WR 缺 report_type/template_version",
                         "report_type", audit=True)
        if not req.referenced_pinned_versions:
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "WR referenced_pinned_versions 空",
                         "referenced_pinned_versions", audit=True)
        for v in req.referenced_pinned_versions:
            u = v.strip().upper()
            if u == "TMP" or u.startswith(("TMP:", "TMP/", "TMP_")):
                return _fail(M12_PERMISSION_DENIED, "WR 引用未固化 TMP",
                             "referenced_pinned_versions", audit=True)
    if req.target_write_port not in p.allowed_write_ports:
        return _fail(M12_PERMISSION_DENIED, "target_write_port 未获配给",
                     "target_write_port", audit=True)
    if req.producer_module not in p.allowed_producer_modules:
        return _fail(M12_PERMISSION_DENIED, "producer_module 不在白名单（冒充）",
                     "producer_module", audit=True)
    kinds = p.allowed_artifact_kinds_by_module.get(req.producer_module, frozenset())
    if req.artifact_kind not in kinds:
        return _fail(M12_PERMISSION_DENIED, "artifact_kind 不在模块白名单",
                     "artifact_kind", audit=True)
    return None


def _category_plan_guard(context, category, plan_id, plan_version) -> GuardFailure | None:
    p = context.verified_caller_principal
    assert p is not None
    if category not in p.allowed_read_asset_categories:
        return _fail(M12_PERMISSION_DENIED, "资产类别无读权限",
                     "expected_asset_category", audit=True)
    if category is AssetCategory.APPLICATION_WORKSHOP:
        if is_blank(plan_id) or is_blank(plan_version):
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "CW 缺期望方案版本",
                         "expected_plan_id", audit=True)
        if plan_id not in p.allowed_plan_ids:
            return _fail(M12_PERMISSION_DENIED, "expected_plan_id 跨方案越权",
                         "expected_plan_id", audit=True)
    elif plan_id is not None or plan_version is not None:
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "非 CW 携带期望方案版本",
                     "expected_plan_id", audit=True)
    return None


def read_pinned_request_guard(req: PinnedAssetReadRequest) -> GuardFailure | None:
    return (request_guard_common(req.context, req.operation_channel,
                                 frozenset({OperationChannel.READ_PINNED}))
            or _check_refs([("pinned_version_ref", req.pinned_version_ref)])
            or _check_sql([("pinned_version_ref", req.pinned_version_ref),
                           ("expected_producer_module", req.expected_producer_module),
                           ("expected_artifact_kind", req.expected_artifact_kind)]))


def read_pinned_auth_guard(req: PinnedAssetReadRequest) -> GuardFailure | None:
    return (auth_guard_principal(req.context)
            or ap_r50_guard(req.context, req.is_on_demand_external_or_ai_query)
            or _category_plan_guard(req.context, req.expected_asset_category,
                                    req.expected_plan_id, req.expected_plan_version))


def snapshot_request_guard(req: FormalHistorySnapshotRequest) -> GuardFailure | None:
    failure = (request_guard_common(req.context, req.operation_channel,
                                    frozenset({OperationChannel.READ_RS05_SNAPSHOT}))
               or _check_refs([("snapshot_version", req.snapshot_version)]))
    if failure:
        return failure
    for name in ("mainline_id_filter", "root_id_filter", "domain_filter",
                 "expected_as_of_basis"):
        value = getattr(req, name)
        if value is not None and is_blank(value):
            return _fail(M12_INVALID_EXECUTION_CONTEXT, f"{name} 空白", name)
    expected = EXPECTED_BASIS_BY_DOMAIN.get(req.snapshot_domain)
    if (expected is not None and req.expected_as_of_basis is not None
            and req.expected_as_of_basis != expected):
        return _fail(M12_INVALID_EXECUTION_CONTEXT,
                     "expected_as_of_basis 与域固定基线不符", "expected_as_of_basis")
    return _check_sql([("snapshot_version", req.snapshot_version),
                       ("mainline_id_filter", req.mainline_id_filter),
                       ("root_id_filter", req.root_id_filter),
                       ("domain_filter", req.domain_filter)])


def snapshot_auth_guard(req: FormalHistorySnapshotRequest) -> GuardFailure | None:
    failure = (auth_guard_principal(req.context)
               or ap_r50_guard(req.context, req.is_on_demand_external_or_ai_query))
    if failure:
        return failure
    p = req.context.verified_caller_principal
    assert p is not None
    if req.snapshot_domain not in p.allowed_formal_history_domains:
        return _fail(M12_PERMISSION_DENIED, "snapshot_domain 无读权限",
                     "snapshot_domain", audit=True)
    return None


def _series_list_guard(refs, start: date, end: date) -> GuardFailure | None:
    seen: set[date] = set()
    for d, ref in refs:
        if d in seen or not (start <= d <= end):
            return _fail(M12_E1_SERIES_EXPLICIT_REF_INVALID,
                         "显式清单重复/越界日期", "pinned_e1_refs_by_date")
        seen.add(d)
        if is_implicit_ref(ref):
            return _fail(M12_IMPLICIT_LATEST_FORBIDDEN, "显式清单 ref 空/隐式",
                         "pinned_e1_refs_by_date")
    return None


def series_request_guard(req: HistoricalE1SeriesReadRequest) -> GuardFailure | None:
    failure = request_guard_common(req.context, req.operation_channel,
                                   frozenset({OperationChannel.READ_RS05_SERIES}))
    if failure:
        return failure
    if is_blank(req.mainline_id):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "mainline_id 空/空白", "mainline_id")
    if not (req.window_start_date <= req.window_end_date <= req.context.trade_date):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "窗口非法 start<=end<=trade_date",
                     "window_start_date")
    if req.pinned_e1_refs_by_date is not None:
        if len(req.pinned_e1_refs_by_date) == 0:
            return _fail(M12_E1_SERIES_EXPLICIT_REF_INVALID,
                         "空元组清单 fail-closed，绝不退化 SM2", "pinned_e1_refs_by_date")
        failure = _series_list_guard(req.pinned_e1_refs_by_date,
                                     req.window_start_date, req.window_end_date)
        if failure:
            return failure
    pairs = [("mainline_id", req.mainline_id)]
    pairs += [("pinned_e1_refs_by_date", r) for _, r in (req.pinned_e1_refs_by_date or ())]
    return _check_sql(pairs)


def series_auth_guard(req: HistoricalE1SeriesReadRequest) -> GuardFailure | None:
    failure = (auth_guard_principal(req.context)
               or ap_r50_guard(req.context, req.is_on_demand_external_or_ai_query))
    if failure:
        return failure
    p = req.context.verified_caller_principal
    assert p is not None
    if p.allowed_historical_e1_series is not True:
        return _fail(M12_PERMISSION_DENIED, "无历史 E1 序列读权限",
                     "allowed_historical_e1_series", audit=True)
    return None


def _edge_policy_guard(edge_kind, policy) -> GuardFailure | None:
    if edge_kind is HandoverEdgeKind.REQUIRED and policy is not None:
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "REQUIRED 边 policy 恒 None",
                     "opt_fail_policy")
    if edge_kind is HandoverEdgeKind.OPTIONAL and policy is None:
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "OPTIONAL 边缺 policy", "opt_fail_policy")
    return None


def pinned_handover_request_guard(req: PinnedHandoverVerifyRequest) -> GuardFailure | None:
    failure = request_guard_common(req.context, req.operation_channel,
                                   frozenset({OperationChannel.VERIFY_HANDOVER}))
    if failure:
        return failure
    if is_blank(req.consumer_node_id):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "consumer_node_id 空白", "consumer_node_id")
    return (_check_refs([("requested_pinned_version_ref", req.requested_pinned_version_ref)]
                        + [("causal_expectations", c.expected_pinned_ref)
                           for c in req.binding.causal_expectations])
            or _check_sql([("requested_pinned_version_ref", req.requested_pinned_version_ref),
                           ("consumer_node_id", req.consumer_node_id)]))


def pinned_handover_auth_guard(req: PinnedHandoverVerifyRequest) -> GuardFailure | None:
    failure = (auth_guard_principal(req.context)
               or ap_r50_guard(req.context, read_port=False)
               or _category_plan_guard(req.context, req.binding.expected_asset_category,
                                       req.binding.expected_plan_id,
                                       req.binding.expected_plan_version))
    if failure:
        return failure
    p = req.context.verified_caller_principal
    assert p is not None
    if (req.binding.consumer_allows_coexisting_ne_withheld_observe is True
            and p.allowed_coexisting_ne_withheld_observe is False):
        return _fail(M12_PERMISSION_DENIED, "H8 请求自填 True 而主体未获配给",
                     "consumer_allows_coexisting_ne_withheld_observe", audit=True)
    return _edge_policy_guard(req.edge_kind, req.opt_fail_policy)


def rs05_handover_request_guard(req: Rs05HandoverVerifyRequest) -> GuardFailure | None:
    failure = request_guard_common(req.context, req.operation_channel,
                                   frozenset({OperationChannel.VERIFY_HANDOVER}))
    if failure:
        return failure
    if is_blank(req.consumer_node_id):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "consumer_node_id 空白", "consumer_node_id")
    if req.rs05_kind is Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT:
        if (req.snapshot_expectation is None
                or not isinstance(req.snapshot_envelope, FormalHistorySnapshotEnvelope)
                or req.series_expectation is not None or req.series_envelope is not None):
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "截面判别式混填/缺失", "rs05_kind")
        return _check_refs([("requested_snapshot_version",
                             req.snapshot_expectation.requested_snapshot_version)])
    if (req.series_expectation is None
            or not isinstance(req.series_envelope, HistoricalE1SeriesEnvelope)
            or req.snapshot_expectation is not None or req.snapshot_envelope is not None):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "序列判别式混填/缺失", "rs05_kind")
    e = req.series_expectation
    if is_blank(e.expected_mainline_id):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "expected_mainline_id 空白",
                     "expected_mainline_id")
    if not (e.expected_window_start_date <= e.expected_window_end_date
            <= req.context.trade_date):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "期望窗口非法", "expected_window_start_date")
    if e.expected_select_mode is HistorySeriesSelectMode.EXPLICIT_PINNED_MAP:
        if not e.expected_pinned_e1_refs_by_date:
            return _fail(M12_E1_SERIES_EXPLICIT_REF_INVALID, "SM1 期望清单空",
                         "expected_pinned_e1_refs_by_date")
        return _series_list_guard(e.expected_pinned_e1_refs_by_date,
                                  e.expected_window_start_date, e.expected_window_end_date)
    if e.expected_pinned_e1_refs_by_date is not None:
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "SM2 期望清单恒 None",
                     "expected_pinned_e1_refs_by_date")
    return None


def rs05_handover_auth_guard(req: Rs05HandoverVerifyRequest) -> GuardFailure | None:
    failure = auth_guard_principal(req.context) or ap_r50_guard(req.context, read_port=False)
    if failure:
        return failure
    p = req.context.verified_caller_principal
    assert p is not None
    if req.rs05_kind is Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT:
        assert req.snapshot_expectation is not None
        if req.snapshot_expectation.snapshot_domain not in p.allowed_formal_history_domains:
            return _fail(M12_PERMISSION_DENIED, "截面域无交接权限", "snapshot_domain",
                         audit=True)
    elif p.allowed_historical_e1_series is not True:
        return _fail(M12_PERMISSION_DENIED, "无历史 E1 序列交接权限",
                     "allowed_historical_e1_series", audit=True)
    return _edge_policy_guard(req.edge_kind, req.opt_fail_policy)


def aggregation_request_guard(req: WholeNodeAggregationRequest) -> GuardFailure | None:
    failure = request_guard_common(req.context, req.operation_channel,
                                   frozenset({OperationChannel.AGGREGATE_WHOLE_NODE}))
    if failure:
        return failure
    if is_blank(req.consumer_node_id):
        return _fail(M12_INVALID_EXECUTION_CONTEXT, "consumer_node_id 空白", "consumer_node_id")
    for e in req.whole_node_prerequisite_edges:
        if e.edge_kind is not HandoverEdgeKind.REQUIRED or e.opt_fail_policy is not None:
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "必选边混入 OPTIONAL/policy",
                         "whole_node_prerequisite_edges")
    for e in req.optional_edges:
        if e.edge_kind is not HandoverEdgeKind.OPTIONAL or e.opt_fail_policy is None:
            return _fail(M12_INVALID_EXECUTION_CONTEXT, "可选边混入 REQUIRED/缺 policy",
                         "optional_edges")
    return None


# ---------------------------------------------------------------------------
# PAYLOAD_INTEGRITY：摘要核验注册表（只默认注册 §5.1 已冻结 M03/M05/M08/M09/M10）
# ---------------------------------------------------------------------------


def evidence_refs_integrity(req: ArtifactSaveRequest) -> PayloadIntegrityCheckResult | None:
    required = ("evidence_id", "source_system", "source_original_id", "source_quality",
                "adapter_or_rule_version", "license_and_retention_class")
    for ref in req.evidence_refs:
        bad = [n for n in required if is_blank(getattr(ref, n))]
        if not is_aware(ref.cutoff_at):
            bad.append("cutoff_at")
        if is_blank(ref.snapshot_or_stable_ref) and is_blank(ref.verification_limit_note):
            bad.append("verification_limit_note")
        if bad:
            return PayloadIntegrityCheckResult(
                False, None, M12_METADATA_PAYLOAD_MISMATCH,
                (_diag(M12_METADATA_PAYLOAD_MISMATCH,
                       f"evidence_ref 必备字段缺失 {bad}", "evidence_refs"),))
    return None


class DigestVerifierRegistry:
    """按 (producer_module, digest_schema_version[, artifact_kind]) 分派。"""

    def __init__(self) -> None:
        self._verifiers: dict[tuple[str, str, str | None], Any] = {}
        self._frozen = False

    @property
    def frozen(self) -> bool:
        return self._frozen

    def _register(self, producer_module: str, digest_schema_version: str, verifier: Any,
                  artifact_kind: str | None = None) -> None:
        # 私有且仅建表期可用：冻结后不可注册/覆盖，同路由亦不可覆盖
        if self._frozen:
            raise RuntimeError("摘要核验注册表已冻结，禁止注册/覆盖（OPEN-M12-05）")
        route = (producer_module, digest_schema_version, artifact_kind)
        if route in self._verifiers:
            raise RuntimeError(f"摘要核验路由已注册，禁止覆盖: {route}")
        self._verifiers[route] = verifier

    def _freeze(self) -> "DigestVerifierRegistry":
        self._frozen = True
        return self

    def registered_routes(self) -> tuple[tuple[str, str, str | None], ...]:
        return tuple(sorted(self._verifiers, key=lambda k: (k[0], k[1], k[2] or "")))

    def verify(self, request: ArtifactSaveRequest) -> PayloadIntegrityCheckResult:
        if request.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
            return PayloadIntegrityCheckResult(
                False, None, M12_METADATA_PAYLOAD_MISMATCH,
                (_diag(M12_METADATA_PAYLOAD_MISMATCH,
                       "保存前 digest_publish_eligibility=NOT_PUBLISHED",
                       "digest_publish_eligibility"),))
        bad_evidence = evidence_refs_integrity(request)
        if bad_evidence is not None:
            return bad_evidence
        verifier = (self._verifiers.get((request.producer_module,
                                          request.digest_schema_version,
                                          request.artifact_kind))
                    or self._verifiers.get((request.producer_module,
                                            request.digest_schema_version, None)))
        if verifier is None:
            return PayloadIntegrityCheckResult(
                False, None, M12_DIGEST_VERIFIER_UNFROZEN,
                (_diag(M12_DIGEST_VERIFIER_UNFROZEN,
                       f"{request.producer_module}/{request.digest_schema_version} "
                       "核验器未冻结注册（OPEN-M12-05）", "digest_schema_version"),))
        return verifier.verify_payload_and_metadata(request=request)


class _FrozenModuleVerifier:
    """真实 compute_content_digest + 精确类型 + 归属字段核对（枚举比 .value）。"""

    def __init__(self, module: str, types: tuple[type, ...],
                 compute: Callable[[Any], str]) -> None:
        self._module, self._types, self._compute = module, types, compute

    def verify_payload_and_metadata(self, *, request: ArtifactSaveRequest
                                    ) -> PayloadIntegrityCheckResult:
        payload = request.payload_envelope
        if type(payload) not in self._types:
            return self._bad(M12_METADATA_PAYLOAD_MISMATCH,
                             f"payload 精确类型 {type(payload).__name__} 非 {self._module} 产物",
                             "payload_envelope")
        problems = self._attribution(request, payload)
        if problems:
            return PayloadIntegrityCheckResult(
                False, None, M12_METADATA_PAYLOAD_MISMATCH,
                tuple(_diag(M12_METADATA_PAYLOAD_MISMATCH, m, f) for f, m in problems))
        try:
            verified = self._compute(payload)
        except (TypeError, ValueError, AttributeError) as exc:
            return self._bad(M12_DIGEST_PAYLOAD_MISMATCH,
                             f"源模块摘要重算失败: {exc}", "content_digest")
        if verified != request.content_digest:
            return PayloadIntegrityCheckResult(
                False, None, M12_DIGEST_PAYLOAD_MISMATCH,
                (_diag(M12_DIGEST_PAYLOAD_MISMATCH,
                       f"重算摘要 {verified} != 声称 {request.content_digest}",
                       "content_digest"),))
        if self._module == "M05":
            # M-01: independently recompute B-2 with the source module's
            # single derivation function (same frozen-verifier pattern as
            # compute_content_digest above); echo agreement between payload
            # and request is not evidence of content derivation.
            from engines.theme_engine.m05_hotspot_discovery import (
                derive_content_candidate_set_version)
            try:
                derived = derive_content_candidate_set_version(payload)
            except (TypeError, ValueError, AttributeError) as exc:
                return self._bad(M12_METADATA_PAYLOAD_MISMATCH,
                                 f"M05 B-2 版本重算失败: {exc}",
                                 "candidate_set_version")
            problems = [
                (field, f"{field}: {actual!r} != B-2 content-derived {derived!r}")
                for field, actual in (
                    ("candidate_set_version", payload.candidate_set_version),
                    ("natural_version_key", request.natural_version_key),
                ) if actual != derived
            ]
            if problems:
                return PayloadIntegrityCheckResult(
                    False, None, M12_METADATA_PAYLOAD_MISMATCH,
                    tuple(_diag(M12_METADATA_PAYLOAD_MISMATCH, m, f)
                          for f, m in problems))
        return PayloadIntegrityCheckResult(True, verified)

    @staticmethod
    def _bad(code, message, field) -> PayloadIntegrityCheckResult:
        return PayloadIntegrityCheckResult(False, None, code, (_diag(code, message, field),))

    def _attribution(self, req: ArtifactSaveRequest, p: Any) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []

        def check(field, actual, expected):
            if actual != expected:
                out.append((field, f"{field}: payload={actual!r} != request={expected!r}"))

        if req.producer_module != self._module:
            out.append(("producer_module", "producer_module 与核验器模块不符"))
        if req.asset_category is not AssetCategory.CORE_AUTHORITATIVE:
            out.append(("asset_category", "核心模块产物类别非 CORE_AUTHORITATIVE"))
        if req.authority_class is not AuthorityClass.CORE_AUTHORITATIVE_RESEARCH:
            out.append(("authority_class", "权威性质非 CORE_AUTHORITATIVE_RESEARCH"))
        check("trade_date", getattr(p, "trade_date", getattr(p, "analysis_date", None)),
              req.trade_date)
        cutoff = getattr(p, "cutoff_at", None)
        if not is_aware(cutoff) or cutoff != req.cutoff_at:
            out.append(("cutoff_at", "payload cutoff_at 与请求时点不符/naive"))
        semantics = getattr(p, "read_semantics", None)
        if semantics is None and hasattr(p, "provenance"):
            semantics = getattr(p.provenance, "read_semantics", None)
        check("read_semantics", semantics, req.read_semantics)
        status = getattr(p, "artifact_status", getattr(p, "composite_status", None))
        check("artifact_status", _value(status), req.artifact_status.value)
        check("digest_publish_eligibility", _value(p.digest_publish_eligibility),
              req.digest_publish_eligibility.value)
        check("content_digest", p.content_digest, req.content_digest)
        if hasattr(p, "digest_schema_version"):
            check("digest_schema_version", p.digest_schema_version, req.digest_schema_version)
        if hasattr(p, "rule_version"):
            check("rule_version", p.rule_version, req.rule_version)
        if hasattr(p, "contract_version"):
            check("contract_version", p.contract_version, req.contract_version)
        if req.parameter_version is not None and hasattr(p, "parameter_version"):
            check("parameter_version", p.parameter_version, req.parameter_version)
        if req.scope_version is not None and getattr(p, "scope_version", None) is not None:
            check("scope_version", p.scope_version, req.scope_version)
        if req.plan_id is not None or req.plan_version is not None:
            out.append(("plan_id", "核心产物 plan 恒 None"))
        # 模块异名归属（notes-upstream）
        if self._module == "M05":
            from core.contracts.m05 import CONTRACT_VERSION_M05, DIGEST_SCHEMA_VERSION, M05_ARTIFACT_KIND
            # G7/G8 stage-1 M05-only attribution; exact fields, no getattr defaults.
            check("artifact_kind", M05_ARTIFACT_KIND, req.artifact_kind)
            check("natural_version_key", p.candidate_set_version, req.natural_version_key)
            check("subject_ref", "market:m05_fixed_candidate_set", req.subject_ref)
            check("target_scope_key", "MARKET_WIDE", req.target_scope_key)
            check("contract_version", CONTRACT_VERSION_M05, req.contract_version)
            check("digest_schema_version", DIGEST_SCHEMA_VERSION, req.digest_schema_version)
            if p.directory_view is None:
                out.append(("directory_view", "M05 dual-snapshot directory_view is required"))
            if is_blank(p.hotspot_batch_id):
                out.append(("hotspot_batch_id", "M05 credentialed hotspot_batch_id is required"))
            if not req.upstream_pinned_refs:
                out.append(("upstream_pinned_refs", "M05 fixed upstream/anchor refs are required"))
            if req.scope_version is not None:
                out.append(("scope_version", "M05 stage-1 scope is target_scope_key, not scope_version"))
        elif self._module in ("M09", "M10"):
            if p.study_version not in req.natural_version_key:
                out.append(("natural_version_key", "study_version 不在自然键内"))
            entry = _value(p.entry_kind)
            if entry not in req.artifact_kind and req.artifact_kind not in (entry,):
                out.append(("artifact_kind", f"entry_kind={entry} 与 artifact_kind 不一致"))
        return out



def _stage2_check(out: list[tuple[str, str]], field: str, actual: Any,
                  expected: Any) -> None:
    if actual != expected:
        out.append((field, f"{field}: {actual!r} != {expected!r}"))


def _rw_common_problems(req: ArtifactSaveRequest, module: str) -> list[tuple[str, str]]:
    """阶段2 RW 共同门；业务归属仍由各模块专属清单核对。"""
    out: list[tuple[str, str]] = []
    _stage2_check(out, "producer_module", req.producer_module, module)
    _stage2_check(out, "operation_channel", req.operation_channel,
                  OperationChannel.RW_SAVE)
    _stage2_check(out, "target_write_port", req.target_write_port, WritePortKind.RW)
    _stage2_check(out, "asset_category", req.asset_category,
                  AssetCategory.CORE_AUTHORITATIVE)
    _stage2_check(out, "authority_class", req.authority_class,
                  AuthorityClass.CORE_AUTHORITATIVE_RESEARCH)
    _stage2_check(out, "read_semantics", req.read_semantics, "CURRENT_READ")
    _stage2_check(out, "context.trade_date", req.context.trade_date, req.trade_date)
    _stage2_check(out, "context.cutoff_at", req.context.cutoff_at, req.cutoff_at)
    _stage2_check(out, "context.read_semantics", req.context.read_semantics,
                  "CURRENT_READ")
    if not is_aware(req.cutoff_at):
        out.append(("cutoff_at", "cutoff_at 必须 timezone-aware"))
    if is_blank(req.target_scope_key):
        out.append(("target_scope_key", "target_scope_key 不得为空"))
    if req.plan_id is not None or req.plan_version is not None \
            or req.context.plan_id is not None \
            or req.context.plan_version is not None:
        out.append(("plan_id", "RW 核心产物 plan 恒 None"))
    if (req.scope_tag, req.filter_rationale_refs, req.pool_change_refs,
            req.report_type, req.template_version,
            req.referenced_pinned_versions, req.approval_state, req.stale_flag,
            req.human_confirmation_refs) != (None, (), (), None, None, (), None,
                                             None, ()):
        out.append(("extensions", "RW 请求不得携带 CW/WR 扩展字段"))
    if req.contains_formal_state_mutation_intent is not False:
        out.append(("contains_formal_state_mutation_intent",
                    "contains_formal_state_mutation_intent 必须 False"))
    if req.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
        out.append(("digest_publish_eligibility",
                    "保存前 digest_publish_eligibility 不得 NOT_PUBLISHED"))
    if not req.evidence_refs:
        out.append(("evidence_refs", "evidence_refs 不得为空"))
    evidence_ids = [e.evidence_id for e in req.evidence_refs]
    if len(evidence_ids) != len(set(evidence_ids)):
        out.append(("evidence_refs", "evidence_id 不得重复"))
    for e in req.evidence_refs:
        if e.cutoff_at != req.cutoff_at or not is_aware(e.cutoff_at):
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} cutoff_at 与请求不符/naive"))
        if e.event_time is not None and not is_aware(e.event_time):
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} event_time naive"))
        if e.visible_or_imported_at is not None \
                and not is_aware(e.visible_or_imported_at):
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} visible_or_imported_at naive"))
    if len(req.upstream_pinned_refs) != len(set(req.upstream_pinned_refs)):
        out.append(("upstream_pinned_refs", "upstream_pinned_refs 不得重复"))
    return out


class _Stage2Verifier:
    """精确类型 + 真实摘要重算 + RW 共同门 + 模块专属归属。

    摘要先重算，专属归属收到重算值；自然键不得拿请求或 payload 自报摘要
    自证。注册只走精确 kind 路由，不设 kind=None 兜底。
    """

    def __init__(self, module: str, payload_type: type,
                 compute: Callable[[Any], str],
                 attribution: Callable[[ArtifactSaveRequest, Any, str],
                                       list[tuple[str, str]]]) -> None:
        self._module = module
        self._payload_type = payload_type
        self._compute = compute
        self._attribution = attribution

    def verify_payload_and_metadata(self, *, request: ArtifactSaveRequest
                                    ) -> PayloadIntegrityCheckResult:
        payload = request.payload_envelope
        if type(payload) is not self._payload_type:
            return PayloadIntegrityCheckResult(
                False, None, M12_METADATA_PAYLOAD_MISMATCH,
                (_diag(M12_METADATA_PAYLOAD_MISMATCH,
                       f"payload 精确类型 {type(payload).__name__} 非 "
                       f"{self._payload_type.__name__}", "payload_envelope"),))
        try:
            verified = self._compute(payload)
        except (TypeError, ValueError, AttributeError, KeyError) as exc:
            return PayloadIntegrityCheckResult(
                False, None, M12_DIGEST_PAYLOAD_MISMATCH,
                (_diag(M12_DIGEST_PAYLOAD_MISMATCH,
                       f"源模块摘要重算失败: {type(exc).__name__}: {exc}",
                       "content_digest"),))
        if verified != request.content_digest or verified != payload.content_digest:
            return PayloadIntegrityCheckResult(
                False, verified, M12_DIGEST_PAYLOAD_MISMATCH,
                (_diag(M12_DIGEST_PAYLOAD_MISMATCH,
                       "重算摘要与请求或 payload content_digest 不符",
                       "content_digest"),))
        try:
            problems = _rw_common_problems(request, self._module)
            problems += self._attribution(request, payload, verified)
        except (TypeError, ValueError, AttributeError, KeyError) as exc:
            return PayloadIntegrityCheckResult(
                False, verified, M12_METADATA_PAYLOAD_MISMATCH,
                (_diag(M12_METADATA_PAYLOAD_MISMATCH,
                       f"归属派生失败: {type(exc).__name__}: {exc}",
                       "payload_envelope"),))
        if problems:
            return PayloadIntegrityCheckResult(
                False, verified, M12_METADATA_PAYLOAD_MISMATCH,
                tuple(_diag(M12_METADATA_PAYLOAD_MISMATCH, m, f)
                      for f, m in problems))
        return PayloadIntegrityCheckResult(True, verified)


def _m02_attribution_problems(req: ArtifactSaveRequest, p: Any,
                              verified: str) -> list[tuple[str, str]]:
    # 证据与披露直接复用装配面唯一派生函数。懒 import 是层级纪律：
    # runtime 适配面不进本文件顶层，且已核它不回 import 本模块。
    from core.contracts.m02 import PHASE1A_STANDARD_DEFERRED_GAPS
    from runtime.e2e_stage2_m02m04 import (
        M02_CONTRACT_VERSION, M02_DIGEST_SCHEMA, M02_INDEX_IDS, M02_KIND,
        M02_SUBJECT_REF, m02_evidence_refs, m02_limitations,
    )

    out: list[tuple[str, str]] = []
    _stage2_check(out, "artifact_kind", req.artifact_kind, M02_KIND)
    _stage2_check(out, "subject_ref", req.subject_ref, M02_SUBJECT_REF)
    _stage2_check(out, "target_scope_key", req.target_scope_key, "MARKET_WIDE")
    _stage2_check(out, "contract_version", req.contract_version,
                  M02_CONTRACT_VERSION)
    _stage2_check(out, "rule_version", req.rule_version, M02_CONTRACT_VERSION)
    _stage2_check(out, "payload.rule_version", p.rule_version,
                  M02_CONTRACT_VERSION)
    _stage2_check(out, "digest_schema_version", req.digest_schema_version,
                  M02_DIGEST_SCHEMA)
    _stage2_check(out, "trade_date", req.trade_date, p.trade_date)
    _stage2_check(out, "cutoff_at", req.cutoff_at, p.cutoff_at)
    if not is_aware(p.cutoff_at):
        out.append(("cutoff_at", "payload cutoff_at 必须 timezone-aware"))
    _stage2_check(out, "artifact_status", req.artifact_status.value,
                  p.composite_status.value)
    _stage2_check(out, "digest_publish_eligibility",
                  req.digest_publish_eligibility.value,
                  p.digest_publish_eligibility.value)
    _stage2_check(out, "payload.publish_eligibility",
                  p.publish_eligibility.value,
                  p.digest_publish_eligibility.value)
    _stage2_check(out, "natural_version_key", req.natural_version_key,
                  f"m02-{p.trade_date:%Y%m%d}-{verified}")
    _stage2_check(out, "upstream_pinned_refs", tuple(req.upstream_pinned_refs), ())
    _stage2_check(out, "handover_edges", tuple(req.handover_edges), ())
    _stage2_check(out, "scope_version", req.scope_version, None)
    _stage2_check(out, "parameter_version", req.parameter_version, None)
    _stage2_check(out, "parent_version_ref", req.parent_version_ref, None)
    if p.provenance.strict_pit is not False:
        out.append(("provenance.strict_pit",
                    "阶段2 CURRENT_READ 要求 strict_pit=False"))
    capabilities = tuple(s.capability_id for s in p.provenance.input_sources)
    _stage2_check(out, "provenance.input_sources", frozenset(capabilities),
                  frozenset({"M02.CALENDAR", "M02.E01.BASE",
                             "M02.E02.BREADTH", "M02.E05.BIG_LOSS",
                             "M02.E08.TUSHARE_FLOW"}))
    if len(capabilities) != 5:
        out.append(("provenance.input_sources", "M02 provenance 必须恰五源"))
    if any(s.read_semantics != "CURRENT_READ"
           for s in p.provenance.input_sources):
        out.append(("provenance.input_sources",
                    "M02 五源 read_semantics 必须 CURRENT_READ"))
    _stage2_check(
        out, "provenance.input_qualities", tuple(p.provenance.input_qualities),
        (("M02.E01.BASE", p.e01.input_quality),
         ("M02.E02.BREADTH", p.e02.input_quality),
         ("M02.E05.BIG_LOSS", p.e05.input_quality),
         ("M02.E08.TUSHARE_FLOW", p.e08.input_quality)))
    index_ids = frozenset(f.index_id for f in p.e01.f01_fields)
    # E01 整腿 BLOCKED/FAILED 时引擎如实给空 fields；该受限产物仍须能
    # 原状态落库。除此一形外，七指集合精确，不缩集、不补指。
    if not (not p.e01.f01_fields
            and p.e01.status.value in ("BLOCKED", "FAILED")):
        _stage2_check(out, "e01.f01_fields", index_ids, frozenset(M02_INDEX_IDS))
    _stage2_check(out, "deferred_gaps", tuple(p.deferred_gaps),
                  PHASE1A_STANDARD_DEFERRED_GAPS)
    if p.provenance.scope_evidence_authority is not None \
            or p.provenance.scope_evidence_version is not None \
            or p.provenance.scope_complete is not False \
            or p.e02.scope_complete is not False \
            or p.e05.scope_complete is not False \
            or p.e08.scope_complete is not False:
        out.append(("provenance.scope_complete",
                    "阶段2 market_scope=None：范围证据须为空且 scope_complete=False"))
    _stage2_check(out, "evidence_refs", tuple(req.evidence_refs),
                  m02_evidence_refs(p))
    for item in m02_limitations(p):
        if item not in req.limitations_and_open_disclosures:
            out.append(("limitations_and_open_disclosures", f"缺披露 {item!r}"))
    return out


def _m02_equity_anchor_attribution_problems(req: ArtifactSaveRequest, p: Any,
                                            verified: str) -> list[tuple[str, str]]:
    from core.contracts.m02 import (
        M02_EQUITY_ANCHOR_ARTIFACT_KIND,
        M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION,
        M02_EQUITY_ANCHOR_RULE_VERSION,
    )
    from engines.market_state_engine.m02_equity_anchor import (
        derive_equity_anchor_natural_version_key,
    )
    from runtime.e2e_stage2_m02m04 import (
        M02_CONTRACT_VERSION, equity_anchor_evidence_refs,
        equity_anchor_limitations,
    )

    out: list[tuple[str, str]] = []
    _stage2_check(out, "artifact_kind", req.artifact_kind,
                  M02_EQUITY_ANCHOR_ARTIFACT_KIND)
    _stage2_check(out, "payload.artifact_kind", p.artifact_kind,
                  M02_EQUITY_ANCHOR_ARTIFACT_KIND)
    _stage2_check(out, "subject_ref", req.subject_ref, f"equity:{p.stock_id}")
    _stage2_check(out, "target_scope_key", req.target_scope_key, p.stock_id)
    _stage2_check(out, "contract_version", req.contract_version,
                  M02_CONTRACT_VERSION)
    _stage2_check(out, "payload.contract_version", p.contract_version,
                  M02_CONTRACT_VERSION)
    _stage2_check(out, "rule_version", req.rule_version,
                  M02_EQUITY_ANCHOR_RULE_VERSION)
    _stage2_check(out, "payload.rule_version", p.rule_version,
                  M02_EQUITY_ANCHOR_RULE_VERSION)
    _stage2_check(out, "digest_schema_version", req.digest_schema_version,
                  M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION)
    _stage2_check(out, "payload.digest_schema_version", p.digest_schema_version,
                  M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION)
    _stage2_check(out, "trade_date", req.trade_date, p.trade_date)
    _stage2_check(out, "cutoff_at", req.cutoff_at, p.cutoff_at)
    if not is_aware(p.cutoff_at):
        out.append(("cutoff_at", "payload cutoff_at 必须 timezone-aware"))
    _stage2_check(out, "payload.read_semantics", p.read_semantics, "CURRENT_READ")
    _stage2_check(out, "artifact_status", req.artifact_status.value,
                  p.artifact_status.value)
    _stage2_check(out, "digest_publish_eligibility",
                  req.digest_publish_eligibility.value, "WITHHELD")
    _stage2_check(out, "payload.digest_publish_eligibility",
                  p.digest_publish_eligibility.value, "WITHHELD")
    _stage2_check(out, "payload.publish_eligibility",
                  p.publish_eligibility.value, "WITHHELD")
    _stage2_check(out, "natural_version_key", req.natural_version_key,
                  derive_equity_anchor_natural_version_key(
                      p, verified_digest=verified))
    _stage2_check(out, "upstream_pinned_refs", tuple(req.upstream_pinned_refs), ())
    _stage2_check(out, "handover_edges", tuple(req.handover_edges), ())
    _stage2_check(out, "scope_version", req.scope_version, None)
    _stage2_check(out, "parameter_version", req.parameter_version, None)
    _stage2_check(out, "parent_version_ref", req.parent_version_ref, None)
    _stage2_check(out, "evidence_refs", tuple(req.evidence_refs),
                  equity_anchor_evidence_refs(p))
    for item in equity_anchor_limitations(p):
        if item not in req.limitations_and_open_disclosures:
            out.append(("limitations_and_open_disclosures", f"缺披露 {item!r}"))
    return out


def _m04_attribution_problems(req: ArtifactSaveRequest, p: Any,
                              verified: str) -> list[tuple[str, str]]:
    from core.contracts.m04 import (
        CANONICAL_ARTIFACT_ORDER, CONTRACT_VERSION_FROZEN,
        DIGEST_SCHEMA_VERSION, M04_ARTIFACT_SUBJECT_REFS, M04_RULE_VERSION,
        JiuyanEventEvidenceArtifact, JiuyanIndustryLogicEvidenceArtifact,
        JyhfEventEvidenceArtifact,
    )
    from engines.theme_engine.m04_root_evidence import (
        derive_digest_publish_eligibility,
        derive_m04_limitations_and_disclosures,
        derive_m04_natural_version_key, derive_m04_parameter_version,
        derive_scope_version,
    )
    from runtime.e2e_stage2_m02m04 import M04_TARGET_SCOPE_KEY

    out: list[tuple[str, str]] = []
    if p.artifact_kind not in CANONICAL_ARTIFACT_ORDER:
        out.append(("artifact_kind", f"未知 M04 kind {p.artifact_kind!r}"))
        return out
    _stage2_check(out, "artifact_kind", req.artifact_kind, p.artifact_kind)
    _stage2_check(out, "subject_ref", req.subject_ref,
                  M04_ARTIFACT_SUBJECT_REFS[p.artifact_kind])
    _stage2_check(out, "target_scope_key", req.target_scope_key,
                  M04_TARGET_SCOPE_KEY)
    _stage2_check(out, "contract_version", req.contract_version,
                  CONTRACT_VERSION_FROZEN)
    _stage2_check(out, "payload.contract_version", p.contract_version,
                  CONTRACT_VERSION_FROZEN)
    _stage2_check(out, "rule_version", req.rule_version, M04_RULE_VERSION)
    _stage2_check(out, "digest_schema_version", req.digest_schema_version,
                  DIGEST_SCHEMA_VERSION)
    _stage2_check(out, "payload.digest_schema_version", p.digest_schema_version,
                  DIGEST_SCHEMA_VERSION)
    _stage2_check(out, "trade_date", req.trade_date, p.trade_date)
    _stage2_check(out, "cutoff_at", req.cutoff_at, p.cutoff_at)
    if not is_aware(p.cutoff_at):
        out.append(("cutoff_at", "payload cutoff_at 必须 timezone-aware"))
    _stage2_check(out, "payload.read_semantics", p.read_semantics, "CURRENT_READ")
    _stage2_check(out, "artifact_status", req.artifact_status.value,
                  p.artifact_status.value)
    _stage2_check(out, "digest_publish_eligibility",
                  req.digest_publish_eligibility.value,
                  p.digest_publish_eligibility.value)
    _stage2_check(out, "payload.digest_publish_eligibility",
                  p.digest_publish_eligibility.value,
                  derive_digest_publish_eligibility(p.artifact_status).value)
    _stage2_check(out, "payload.publish_eligibility",
                  p.publish_eligibility.value,
                  p.digest_publish_eligibility.value)
    if p.directory_view is None:
        out.append(("directory_view", "阶段2 M04 必须绑定双快照 directory_view"))
    _stage2_check(out, "scope_version", req.scope_version,
                  derive_scope_version(p.directory_view))
    # payload 摘要已先与重算值核等，故引擎自然键派生不采信未核自报值。
    _stage2_check(out, "natural_version_key", req.natural_version_key,
                  derive_m04_natural_version_key(p))
    _stage2_check(out, "parameter_version", req.parameter_version,
                  derive_m04_parameter_version(p))
    _stage2_check(out, "upstream_pinned_refs", tuple(req.upstream_pinned_refs), ())
    _stage2_check(out, "handover_edges", tuple(req.handover_edges), ())
    _stage2_check(out, "limitations_and_open_disclosures",
                  tuple(req.limitations_and_open_disclosures),
                  derive_m04_limitations_and_disclosures(p))
    limited = {"BLOCKED", "FAILED", "UNKNOWN", "NOT_EVALUABLE", "PARTIAL"}
    for e in req.evidence_refs:
        if (e.source_quality in limited
                or e.license_and_retention_class == "UNAVAILABLE_SOURCE_AUDIT_NOTE") \
                and is_blank(e.verification_limit_note):
            out.append(("evidence_refs",
                        f"受限 EvidenceRef {e.evidence_id!r} 缺 verification_limit_note"))
    if p.artifact_status.value in ("BLOCKED", "FAILED") and not p.diagnostics:
        out.append(("diagnostics", "BLOCKED/FAILED M04 产物诊断不得为空"))
    if isinstance(p, JyhfEventEvidenceArtifact) \
            and p.artifact_status.value == "BLOCKED" and p.records:
        out.append(("records", "BLOCKED JYHF 产物不得携带事件记录"))
    if isinstance(p, (JiuyanEventEvidenceArtifact,
                      JiuyanIndustryLogicEvidenceArtifact)):
        confirmed = (p.confirmed_queue
                     if isinstance(p, JiuyanEventEvidenceArtifact)
                     else p.confirmed_dataset)
        candidate = (p.candidate_queue
                     if isinstance(p, JiuyanEventEvidenceArtifact)
                     else p.candidate_dataset)
        authority = p.producer_authority
        kind = authority.authority_kind.value
        if kind == "RESEARCH_AGENT":
            if is_blank(authority.authority_id) \
                    or is_blank(authority.authority_version):
                out.append(("producer_authority",
                            "RESEARCH_AGENT authority_id/version 不得为空"))
            if confirmed:
                out.append(("confirmed_queue", "研究腿 confirmed 恒空"))
            records = (*confirmed, *candidate, *p.rejected_diagnostics)
            if any(r.attribution_state.value == "ATTRIBUTED" for r in records):
                out.append(("attribution_state", "研究腿硬拒 ATTRIBUTED"))
            if any(r.producer_authority != authority for r in records):
                out.append(("producer_authority",
                            "研究记录权威与产物权威不符"))
        elif kind == "NOT_ENABLED":
            if confirmed or candidate:
                out.append(("producer_authority",
                            "NOT_ENABLED 不得携带 confirmed/candidate 记录"))
        else:
            out.append(("producer_authority",
                        f"阶段2未启用正式 S 腿权威 {kind!r}"))
    return out


def _m06_formal_attribution_problems(req: ArtifactSaveRequest, p: Any,
                                     verified: str) -> list[tuple[str, str]]:
    from runtime.e2e_stage2_m06 import m06_formal_attribution_problems

    out = list(m06_formal_attribution_problems(req, p))
    _stage2_check(out, "payload.artifact_kind", p.artifact_kind,
                  "INDUSTRY_LOGIC_EVALUATION")
    _stage2_check(out, "payload.read_semantics", p.read_semantics, "CURRENT_READ")
    _stage2_check(out, "payload.digest_schema_version", p.digest_schema_version,
                  req.digest_schema_version)
    _stage2_check(out, "payload.publish_eligibility",
                  p.publish_eligibility.value,
                  p.digest_publish_eligibility.value)
    if not is_aware(p.cutoff_at):
        out.append(("cutoff_at", "payload cutoff_at 必须 timezone-aware"))
    authority = p.s_leg_producer_authority
    if authority.authority_kind.value != "NOT_ENABLED":
        _stage2_check(
            out, "parameter_version", req.parameter_version,
            f"{authority.authority_kind.value}:{authority.authority_id}:"
            f"{authority.authority_version}:"
            f"{authority.owner_authorization_record_ref}")
    if p.scope_ref.scope_source_type.value == "M05_CANDIDATE" \
            and is_blank(p.scope_ref.m05_pinned_version_ref):
        out.append(("scope_ref", "M05_CANDIDATE 缺 m05_pinned_version_ref"))
    return out


def _m06_research_attribution_problems(req: ArtifactSaveRequest, p: Any,
                                       verified: str) -> list[tuple[str, str]]:
    from runtime.e2e_stage2_m06 import m06_research_attribution_problems

    out = list(m06_research_attribution_problems(req, p))
    _stage2_check(out, "payload.artifact_kind", p.artifact_kind,
                  "INDUSTRY_LOGIC_RESEARCH_EVALUATION")
    _stage2_check(out, "payload.contract_version", p.contract_version,
                  req.contract_version)
    _stage2_check(out, "payload.read_semantics", p.read_semantics, "CURRENT_READ")
    _stage2_check(out, "payload.digest_schema_version", p.digest_schema_version,
                  req.digest_schema_version)
    _stage2_check(out, "payload.digest_publish_eligibility",
                  p.digest_publish_eligibility.value, "WITHHELD")
    _stage2_check(out, "payload.publish_eligibility",
                  p.publish_eligibility.value, "WITHHELD")
    _stage2_check(out, "parameter_version", req.parameter_version,
                  f"RESEARCH_AGENT:{p.judge_id}:{p.judge_rule_version}")
    _stage2_check(out, "parent_version_ref", req.parent_version_ref, None)
    if not is_aware(p.cutoff_at):
        out.append(("cutoff_at", "payload cutoff_at 必须 timezone-aware"))
    if is_blank(p.scope_ref.m05_pinned_version_ref):
        out.append(("scope_ref", "研究产物缺 m05_pinned_version_ref"))
    return out


def _m08_attribution_problems(req: ArtifactSaveRequest, p: Any,
                              verified: str) -> list[tuple[str, str]]:
    """Stage-3 M08 closed attribution (approval 7673494118 items 2 and 4).

    The complete actual input set cannot be re-derived from the batch alone
    (a batch-level BLOCKED payload carries no bindings), so this verifier
    closes the shape it can prove -- exact literals, sorted/deduplicated
    upstream with the M05 ref present, one aligned pinned-evidence record
    per upstream ref, empty handover edges with the stage-3 disclosure,
    and the fixed limitations -- while the adapter binding and the run
    report prove completeness. Business state is never a save gate here:
    BLOCKED/NOT_EVALUABLE/FAILED/WITHHELD batches keep their original
    artifact status and publish eligibility.
    """
    from core.contracts.m08 import (
        CONTRACT_VERSION_M08, DIGEST_SCHEMA_VERSION, M08_ARTIFACT_KIND,
        M08_STAGE3_REQUIRED_LIMITATIONS, M08_SUBJECT_REF, RULE_VERSION_DEFAULT,
    )

    out: list[tuple[str, str]] = []
    _stage2_check(out, "artifact_kind", req.artifact_kind, M08_ARTIFACT_KIND)
    _stage2_check(out, "subject_ref", req.subject_ref, M08_SUBJECT_REF)
    _stage2_check(out, "target_scope_key", req.target_scope_key, "MARKET_WIDE")
    _stage2_check(out, "contract_version", req.contract_version,
                  CONTRACT_VERSION_M08)
    _stage2_check(out, "rule_version", req.rule_version, RULE_VERSION_DEFAULT)
    _stage2_check(out, "payload.rule_version", p.rule_version,
                  RULE_VERSION_DEFAULT)
    _stage2_check(out, "digest_schema_version", req.digest_schema_version,
                  DIGEST_SCHEMA_VERSION)
    _stage2_check(out, "payload.digest_schema_version", p.digest_schema_version,
                  DIGEST_SCHEMA_VERSION)
    _stage2_check(out, "trade_date", req.trade_date, p.trade_date)
    _stage2_check(out, "cutoff_at", req.cutoff_at, p.cutoff_at)
    if not is_aware(p.cutoff_at):
        out.append(("cutoff_at", "payload cutoff_at 必须 timezone-aware"))
    _stage2_check(out, "payload.read_semantics", p.read_semantics, "CURRENT_READ")
    _stage2_check(out, "artifact_status", req.artifact_status.value,
                  p.artifact_status.value)
    _stage2_check(out, "digest_publish_eligibility",
                  req.digest_publish_eligibility.value,
                  p.digest_publish_eligibility.value)
    _stage2_check(out, "payload.publish_eligibility",
                  p.publish_eligibility.value,
                  p.digest_publish_eligibility.value)
    _stage2_check(out, "natural_version_key", req.natural_version_key,
                  p.adjudication_version)
    # scope_version is the batch M05 candidate-set version, staying None
    # when the batch has none; it is never re-parsed from a ref string.
    _stage2_check(out, "scope_version", req.scope_version,
                  p.m05_candidate_set_version)
    _stage2_check(out, "parent_version_ref", req.parent_version_ref, None)
    # parameter_version is not persisted on the asset row/descriptor; this
    # verifier (with the adapter) is the only place that can constrain it.
    _stage2_check(out, "parameter_version", req.parameter_version, None)
    # The save surface would silently drop edges, so stage 3 forbids them
    # outright and requires the explicit not-issued disclosure below.
    _stage2_check(out, "handover_edges", tuple(req.handover_edges), ())

    upstream = tuple(req.upstream_pinned_refs)
    if is_implicit_ref(p.m05_pinned_version_ref):
        out.append(("m05_pinned_version_ref",
                    "payload m05_pinned_version_ref 为空/隐式版本通配"))
    if any(is_implicit_ref(ref) for ref in upstream):
        out.append(("upstream_pinned_refs",
                    "upstream_pinned_refs 含空/隐式版本通配"))
    elif upstream != tuple(sorted(set(upstream))):
        out.append(("upstream_pinned_refs",
                    "upstream_pinned_refs 必须确定性排序去重"))
    if p.m05_pinned_version_ref not in upstream:
        out.append(("upstream_pinned_refs",
                    "m05_pinned_version_ref 不在上游清单"))

    limitations = tuple(req.limitations_and_open_disclosures)
    if any(is_blank(item) for item in limitations) \
            or limitations != tuple(sorted(set(limitations))):
        out.append(("limitations_and_open_disclosures",
                    "limitations 必须非空字面确定性排序去重"))
    for item in M08_STAGE3_REQUIRED_LIMITATIONS:
        if item not in limitations:
            out.append(("limitations_and_open_disclosures", f"缺披露 {item!r}"))

    evidence = tuple(req.evidence_refs)
    evidence_refs = [e.source_original_id for e in evidence]
    if len(evidence_refs) != len(upstream) \
            or set(evidence_refs) != set(upstream):
        out.append(("evidence_refs",
                    "evidence 必须与 upstream_pinned_refs 逐件对齐"))
    artifact_statuses = {status.value for status in ArtifactStatus}
    for e in evidence:
        ref = e.source_original_id
        modules = [m for m in ("m05", "m06", "m07")
                   if e.evidence_id == f"m08-ev:{m}:{ref}"
                   and e.source_system == f"M12_PINNED_{m.upper()}"]
        if len(modules) != 1:
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} 证据标识/源系统与 "
                        "m08-ev:{m05|m06|m07}:<pinned_ref> 形状不符"))
        elif (ref == p.m05_pinned_version_ref) != (modules[0] == "m05"):
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} 模块归属与 M05 ref 不符"))
        if e.snapshot_or_stable_ref != ref:
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} snapshot_or_stable_ref "
                        "必须等于 pinned ref"))
        if not isinstance(e.content_hash, str) \
                or re.fullmatch(r"[0-9a-f]{64}", e.content_hash) is None:
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} content_hash 必须为 "
                        "绑定期望摘要（64 位小写十六进制）"))
        if e.source_quality not in artifact_statuses:
            out.append(("evidence_refs",
                        f"EvidenceRef {e.evidence_id!r} source_quality 必须为 "
                        "已核 artifact_status 字面"))
        _stage2_check(out, "evidence_refs.adapter_or_rule_version",
                      e.adapter_or_rule_version, RULE_VERSION_DEFAULT)
        _stage2_check(out, "evidence_refs.license_and_retention_class",
                      e.license_and_retention_class, "INTERNAL_CORE_RESEARCH")
    return out


# ---------------------------------------------------------------------------
# 阶段4包 C：conflict 共享纯函数 + CW/WR 专属 verifier（规格 §3.4/包 C）
# ---------------------------------------------------------------------------
#
# verifier 无 repository 句柄，不宣称已复核库内上游；库内复核由
# M14/M13 保存前真读、M12Service CW 保存前 M05 重读与适配层回读承担。
# 登记字面只懒 import runtime.e2e_stage4_registry（唯一登记模块），
# 本文件不复制一份字面作第二真源。M14/M13 引擎亦懒 import：M14 顶层
# import 本文件的 classify_pa，顶层反向 import 会成环。

_SHA256_TEXT = re.compile(r"\A[0-9a-f]{64}\Z")
# 交接边状态性码（规格包 D）：其余 echo/class/plan/binding/causal/
# permission/store 码全是绑定/来源拒，带此类码的边恒不进 CW/WR。
_HANDOVER_STATE_REASON_CODES = frozenset({
    M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,
    M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP,
})


def authoritative_internal_scope_conflict(
        payload: Any, *, producer_module: str) -> bool | None:
    """conflict 权威口径（规格 §3.4，M12 交接边与 M13 谓词共用）。

    ``MarketRecognitionResult`` 只认声明字段 exact bool；producer 为
    M07 但载荷不是该 exact 类型回 None。登记类型表内冻结 DTO 无
    conflict 通道，按类型表回 False（producer 须与类型相符）。其余
    在 contracts 声明该字段的 exact dataclass 只认 exact bool。未知
    类型、dict、子类、None/非 bool 一律 None；禁止 getattr 默认 False。
    类型表外模块（如 M03/M04/M09/M10/M11）交接边因此落 PA4，须经
    批准规格扩表后才可达，不在此静默放宽。
    """
    if producer_module == "M07":
        if type(payload) is not MarketRecognitionResult:
            return None
        value = payload.has_internal_scope_conflict
        return value if type(value) is bool else None
    no_channel = {
        IndustryLogicEvaluationResult: "M06",
        MainlineAdjudicationBatchResult: "M08",
        PostMarketReviewResultSet: "M14",
        MarketEnvironmentComposite: "M02",
        EquityDailyAnchorSnapshot: "M02",
        FixedCandidateSet: "M05",
    }
    expected = no_channel.get(type(payload))
    if expected is not None:
        return False if producer_module == expected else None
    cls = type(payload)
    if is_dataclass(cls) and cls.__module__.startswith("core.contracts.") \
            and "has_internal_scope_conflict" in {
                f.name for f in _dataclass_fields(cls)}:
        value = payload.has_internal_scope_conflict
        return value if type(value) is bool else None
    return None


def _s4_exact_tuple(value: Any, kind: type) -> bool:
    return type(value) is tuple and all(type(item) is kind for item in value)


def _s4_sha(value: Any) -> bool:
    return type(value) is str and _SHA256_TEXT.match(value) is not None


def _s4_context_problems(out, req, *, principal, trade_date, cutoff_at,
                         plan_id, plan_version) -> None:
    ctx = req.context
    _stage2_check(out, "context.verified_caller_principal",
                  ctx.verified_caller_principal, principal)
    _stage2_check(out, "context.caller_id", ctx.caller_id,
                  principal.principal_id)
    _stage2_check(out, "context.caller_kind", ctx.caller_kind,
                  principal.caller_kind)
    _stage2_check(out, "context.execution_mode", ctx.execution_mode,
                  principal.execution_mode_bound)
    _stage2_check(out, "context.trade_date", ctx.trade_date, trade_date)
    _stage2_check(out, "context.cutoff_at", ctx.cutoff_at, cutoff_at)
    _stage2_check(out, "context.read_semantics", ctx.read_semantics,
                  "CURRENT_READ")
    _stage2_check(out, "context.plan_id", ctx.plan_id, plan_id)
    _stage2_check(out, "context.plan_version", ctx.plan_version, plan_version)
    if is_blank(ctx.run_id) or is_blank(ctx.correlation_id) \
            or is_blank(ctx.purpose):
        out.append(("context", "run_id/correlation_id/purpose 不得为空"))


def _s4_true_edge_problems(out, edge, *, principal_id, correlation_id,
                           field: str) -> None:
    if edge.bound_principal_id != principal_id \
            or edge.bound_correlation_id != correlation_id \
            or is_blank(edge.edge_id) \
            or is_blank(edge.issued_by_coordinator_id) \
            or type(edge.coexisting_ne_present) is not bool \
            or not _s4_exact_tuple(edge.reason_codes, str):
        out.append((field, f"真边主体/correlation/标识/NE 形不符 "
                           f"{edge.bound_consumer_node_id!r} "
                           f"{edge.requested_ref!r}"))


def _m14_result_set_problems(req: ArtifactSaveRequest,
                             p: PostMarketReviewResultSet
                             ) -> list[tuple[str, str]]:
    """CW 专属归属全清单（硬门与摘要重算在 verifier 本人合取）。"""
    from runtime import e2e_stage4_registry as R

    out: list[tuple[str, str]] = []
    check = lambda f, a, e: _stage2_check(out, f, a, e)  # noqa: E731
    check("producer_module", req.producer_module, "M14")
    check("operation_channel", req.operation_channel, OperationChannel.CW_SAVE)
    check("target_write_port", req.target_write_port, WritePortKind.CW)
    check("asset_category", req.asset_category, AssetCategory.APPLICATION_WORKSHOP)
    check("authority_class", req.authority_class,
          AuthorityClass.WORKSHOP_APPLICATION_STUDY)
    check("artifact_kind", req.artifact_kind, R.CW_ARTIFACT_KIND)
    check("subject_ref", req.subject_ref, R.CW_SUBJECT_REF)
    check("target_scope_key", req.target_scope_key, R.CW_TARGET_SCOPE_KEY)
    check("contract_version", req.contract_version, R.CW_CONTRACT_VERSION)
    check("rule_version", req.rule_version, R.CW_RULE_VERSION)
    check("digest_schema_version", req.digest_schema_version,
          R.CW_DIGEST_SCHEMA_VERSION)
    check("trade_date", req.trade_date, p.trade_date)
    check("cutoff_at", req.cutoff_at, p.cutoff_at)
    check("read_semantics", req.read_semantics, "CURRENT_READ")
    check("artifact_status", req.artifact_status, p.assembly_status)
    check("digest_publish_eligibility", req.digest_publish_eligibility,
          p.digest_publish_eligibility)
    # A12-REG-01（OPEN-M14-03 冻结 2026-12-28）：CW 校验器双封闭形。
    # DEFAULT 形与 stage4 原核逐字不变，仅 recipe_parameters 另许
    # A12 基准声明形 {recipe_digest, requested_return_unit=RATIO}；
    # A12 形（recipe_kind=A12_PARAM_COMPARE）独立核 plan/scope/绑定/
    # 白名单参数，共享 manifest/pinned/audit/gaps/锚/证据全核不变。
    from core.contracts.m14 import M14ScopeTag as _ScopeTag
    from core.contracts.m14 import RecipeKind as _RecipeKind
    is_a12 = p.recipe_kind is _RecipeKind.A12_PARAM_COMPARE
    params = dict(p.recipe_parameters) \
        if isinstance(p.recipe_parameters, _Mapping) else {}
    is_a12_baseline = (not is_a12
                       and params.get("requested_return_unit") == "RATIO")
    if is_a12:
        check("plan_id", req.plan_id, p.plan_id)
        check("plan_version", req.plan_version, p.plan_version)
        check("scope_tag", req.scope_tag,
              _ScopeTag.A12_PARAM_COMPARE_EXPERIMENT.value)
        check("filter_rationale_refs", req.filter_rationale_refs,
              p.filter_rationale_refs)
        if is_blank(p.plan_id) or is_blank(p.plan_version) \
                or p.plan_id == R.PLAN_ID:
            out.append(("plan_id", "A12 实验 plan 必须非空且异于基准 plan"))
    else:
        # plan 三方：请求、context、payload 全等登记 plan（Tony 裁定字面）。
        check("plan_id", (req.plan_id, p.plan_id), (R.PLAN_ID, R.PLAN_ID))
        check("plan_version", (req.plan_version, p.plan_version),
              (R.PLAN_VERSION, R.PLAN_VERSION))
        check("scope_tag", req.scope_tag, R.SCOPE_TAG.value)
        check("filter_rationale_refs", req.filter_rationale_refs,
              R.FILTER_RATIONALE_REFS)
    check("scope_version", req.scope_version, None)
    check("parent_version_ref", req.parent_version_ref, None)
    check("parameter_version", req.parameter_version, None)
    check("pool_change_refs", req.pool_change_refs, ())
    check("contains_formal_state_mutation_intent",
          req.contains_formal_state_mutation_intent, False)
    if (req.report_type, req.template_version, req.referenced_pinned_versions,
            req.approval_state, req.stale_flag, req.human_confirmation_refs) \
            != (None, None, (), None, None, ()):
        out.append(("extensions", "CW 请求 WR 扩展必须恒空"))
    if type(p.trade_date) is not date or not is_aware(p.cutoff_at):
        out.append(("cutoff_at", "payload trade_date/cutoff_at 形不符"))
    if is_a12 or is_a12_baseline:
        # A12/基准形主体：不认登记主体逐字相等，改核封闭配给面——
        # M14 工坊主体、CW 写口、M14 生产者与 CW kind、双类读权、
        # allowed_plan_ids 覆盖 payload plan（A12 另覆盖基准 plan）。
        ctx = req.context
        pr = ctx.verified_caller_principal
        binding0 = p.a12_comparison_binding
        need_plans = {p.plan_id} | (
            {binding0.baseline_plan_id} if is_a12 and binding0 else set())
        if pr is None or pr.principal_id != "M14" \
                or pr.caller_kind is not CallerKind.APP_WORKSHOP_RUNNER \
                or pr.execution_mode_bound is not ctx.execution_mode \
                or set(pr.allowed_write_ports) != {WritePortKind.CW} \
                or set(pr.allowed_producer_modules) != {"M14"} \
                or dict(pr.allowed_artifact_kinds_by_module) != {
                    "M14": frozenset({R.CW_ARTIFACT_KIND})} \
                or not {AssetCategory.CORE_AUTHORITATIVE,
                        AssetCategory.APPLICATION_WORKSHOP} \
                <= set(pr.allowed_read_asset_categories) \
                or not need_plans <= set(pr.allowed_plan_ids):
            out.append(("context.verified_caller_principal",
                        "A12/基准形主体配给面不符封闭集"))
        check("context.caller_id", ctx.caller_id, "M14")
        check("context.trade_date", ctx.trade_date, p.trade_date)
        check("context.cutoff_at", ctx.cutoff_at, p.cutoff_at)
        check("context.read_semantics", ctx.read_semantics, "CURRENT_READ")
        check("context.plan_id", ctx.plan_id, p.plan_id)
        check("context.plan_version", ctx.plan_version, p.plan_version)
        if is_blank(ctx.run_id) or is_blank(ctx.correlation_id) \
                or is_blank(ctx.purpose):
            out.append(("context", "run_id/correlation_id/purpose 不得为空"))
    else:
        _s4_context_problems(out, req, principal=R.M14_M12_PRINCIPAL,
                             trade_date=p.trade_date, cutoff_at=p.cutoff_at,
                             plan_id=R.PLAN_ID, plan_version=R.PLAN_VERSION)
    check("payload.asset_category", p.asset_category,
          AssetCategory.APPLICATION_WORKSHOP)
    check("payload.authority_class", p.authority_class,
          AuthorityClass.WORKSHOP_APPLICATION_STUDY)
    check("read_semantics", p.read_semantics, "CURRENT_READ")
    if is_a12:
        check("payload.scope_tag", p.scope_tag,
              _ScopeTag.A12_PARAM_COMPARE_EXPERIMENT)
    else:
        check("recipe_kind", p.recipe_kind, R.RECIPE_KIND)
        check("payload.scope_tag", p.scope_tag, R.SCOPE_TAG)
    check("parent_result_set_version_ref", p.parent_result_set_version_ref, None)
    check("capability_versions", p.capability_versions, R.CAPABILITY_VERSIONS)
    if not is_a12:
        check("payload.filter_rationale_refs", p.filter_rationale_refs,
              R.FILTER_RATIONALE_REFS)
    check("payload.digest_schema_version", p.digest_schema_version,
          R.CW_DIGEST_SCHEMA_VERSION)
    if is_a12:
        b = p.a12_comparison_binding
        if b is None \
                or b.single_varied_param_name != "requested_return_unit" \
                or {b.baseline_param_value, b.experiment_param_value} \
                != {"RATIO", "PCT"} \
                or b.experiment_param_value \
                != params.get("requested_return_unit") \
                or b.baseline_plan_id != R.PLAN_ID \
                or b.baseline_plan_version != R.PLAN_VERSION \
                or b.experiment_plan_id != p.plan_id \
                or b.experiment_plan_version != p.plan_version \
                or is_implicit_ref(b.baseline_pinned_result_set_ref) \
                or not _s4_sha(b.baseline_verified_saved_digest) \
                or not all((b.shared_capability_versions_verified,
                            b.shared_pinned_refs_exact_match_verified,
                            b.zero_new_rw_execution_verified,
                            b.core_and_baseline_unmutated_verified)):
            out.append(("a12_comparison_binding",
                        "A12 绑定记录不符 OPEN-M14-03 封闭形"))
    else:
        check("a12_comparison_binding", p.a12_comparison_binding, None)
    if p.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
        out.append(("digest_publish_eligibility",
                    "保存前资格不得 NOT_PUBLISHED"))
    if type(p.has_coexisting_not_evaluable) is not bool:
        out.append(("has_coexisting_not_evaluable", "必须 exact bool"))
    g = p.safety_guardrails
    if type(g) is not AssemblySafetyGuardrails or any(
            getattr(g, f.name) is not False for f in _dataclass_fields(g)) \
            or len(_dataclass_fields(g)) != 5:
        out.append(("safety_guardrails", "guardrails 五旗必须全 exact False"))
    for problem in validate_plain_any(p.recipe_parameters,
                                      field_name="recipe_parameters"):
        out.append(("recipe_parameters", problem))
    if not isinstance(p.recipe_parameters, _Mapping):
        out.append(("recipe_parameters", "必须 Mapping"))
    elif is_a12:
        if params != {"recipe_digest": R.RECIPE_DIGEST,
                      "requested_return_unit":
                      params.get("requested_return_unit")} \
                or params.get("requested_return_unit") not in ("RATIO", "PCT"):
            out.append(("recipe_parameters",
                        "A12 只许 recipe_digest + requested_return_unit"
                        "枚举 {RATIO,PCT}"))
    elif dict(p.recipe_parameters) not in (
            {"recipe_digest": R.RECIPE_DIGEST},
            {"recipe_digest": R.RECIPE_DIGEST,
             "requested_return_unit": "RATIO"}):
        out.append(("recipe_parameters",
                    "本阶段只许 recipe_digest 一键（A12 基准另许 "
                    "requested_return_unit=RATIO 声明形）"))
    if not _s4_exact_tuple(req.limitations_and_open_disclosures, str):
        out.append(("limitations_and_open_disclosures", "必须 tuple[str]"))
    # 自然键由 payload 本身重算（audit 硬锚在前镜像内，7686719373 第 6 项）。
    try:
        derived = result_set_version_from_payload(p)
    except (TypeError, ValueError, AttributeError, KeyError) as exc:
        out.append(("result_set_version", f"自然键重算失败: {exc}"))
        derived = None
    check("natural_version_key", req.natural_version_key, p.result_set_version)
    if derived is not None:
        check("result_set_version", p.result_set_version, derived)

    anchors = p.formal_history_anchors
    if type(anchors) is not FormalHistoryAnchorBundle \
            or type(anchors.full_market_live_anchor) \
            is not FullMarketLiveAnchorProjection \
            or anchors.implicated_rs05_anchors != ():
        out.append(("formal_history_anchors",
                    "只认全市场主锚一束、涉案锚恒空"))
        return out
    a = anchors.full_market_live_anchor
    from engines.support_engine.stage4_identity import (
        rs05_snapshot_version_for_date,
    )
    expected_rs05_version = rs05_snapshot_version_for_date(p.trade_date)
    rs05_key = f"rs05:{SnapshotDomain.REGISTRY_LIVE_IDENTITY.value}:" \
               f"{expected_rs05_version}"
    check("snapshot_domain", a.snapshot_domain,
          SnapshotDomain.REGISTRY_LIVE_IDENTITY)
    check("filter_scope", a.filter_scope, "FULL_MARKET_UNFILTERED")
    check("requested_snapshot_version", a.requested_snapshot_version,
          expected_rs05_version)
    check("expected_trade_date", a.expected_trade_date, p.trade_date)
    check("anchor.cutoff_at", a.cutoff_at, p.cutoff_at)
    check("anchor.read_semantics", a.read_semantics, "CURRENT_READ")
    if not _s4_exact_tuple(a.verified_live_mainline_ids, str) \
            or tuple(sorted(set(a.verified_live_mainline_ids))) \
            != a.verified_live_mainline_ids:
        out.append(("verified_live_mainline_ids", "必须升序去重 tuple[str]"))
    anchor_shapes = {
        ArtifactStatus.COMPLETE: (LiveAnchorVerdict.VERIFIED_HAS_LIVE,
                                  LiveAnchorVerdict.VERIFIED_ZERO_LIVE),
        ArtifactStatus.UNKNOWN: (LiveAnchorVerdict.LIVE_SNAPSHOT_UNKNOWN,),
        ArtifactStatus.BLOCKED: (LiveAnchorVerdict.ANCHOR_BLOCKED,),
        ArtifactStatus.FAILED: (LiveAnchorVerdict.ANCHOR_FAILED,),
    }
    if a.live_anchor_verdict not in anchor_shapes.get(a.read_status, ()):
        out.append(("live_anchor_verdict", "read_status 与 verdict 不自洽"))
    if a.read_status is ArtifactStatus.COMPLETE:
        if a.echoed_snapshot_version != expected_rs05_version \
                or a.echoed_trade_date != p.trade_date \
                or a.version_and_date_binding_verified is not True \
                or type(a.is_verified_legal_empty) is not bool \
                or (a.live_anchor_verdict is LiveAnchorVerdict.VERIFIED_HAS_LIVE) \
                != bool(a.verified_live_mainline_ids):
            out.append(("formal_history_anchors", "COMPLETE 主锚绑定不自洽"))
    elif a.verified_live_mainline_ids or a.is_verified_legal_empty is not None:
        out.append(("formal_history_anchors", "非 COMPLETE 主锚残携 Live/合法空"))

    records = p.result_set_manifest
    if not _s4_exact_tuple(records, AssemblyNodeExecutionRecord) \
            or not _s4_exact_tuple(p.pinned_module_refs, PinnedModuleRefEntry) \
            or not _s4_exact_tuple(p.audit_only_pinned_refs,
                                   AuditOnlyPinnedRefEntry) \
            or not _s4_exact_tuple(p.explicit_gaps_and_disclosures,
                                   ExplicitGapDisclosureEntry) \
            or not _s4_exact_tuple(p.handover_edges,
                                   SemanticHandoverEdgeProjection) \
            or not _s4_exact_tuple(req.handover_edges, HandoverEdgeRecord):
        out.append(("result_set_manifest", "manifest/pinned/audit/gaps/边集合形不符"))
        return out
    if records != tuple(sorted(records,
                               key=lambda r: (r.node_id, r.target_scope_key))):
        out.append(("result_set_manifest", "必须按 (node_id,target) 升序"))
    keys = [(r.node_id, r.target_scope_key) for r in records]
    slot_keys = [(r.slot_id, r.target_scope_key) for r in records]
    if len(set(keys)) != len(keys) or len(set(slot_keys)) != len(slot_keys):
        out.append(("result_set_manifest", "双唯一键被破坏"))
    specs = {n.node_id: n for n in R.CORE_NODES}
    if {r.node_id for r in records} != set(specs):
        out.append(("result_set_manifest", "节点集必须恰为登记五核心节点"))
    for node_id, node in specs.items():
        targets = [r.target_scope_key for r in records if r.node_id == node_id]
        if node.scope_cardinality.value == "MARKET_WIDE" \
                and targets != ["MARKET_WIDE"]:
            out.append(("result_set_manifest",
                        f"{node_id} 必须恰一条 MARKET_WIDE"))
    per_subject = {n: {r.target_scope_key for r in records if r.node_id == n}
                   for n in ("M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION")}
    if not per_subject["M06_INDUSTRY_LOGIC"] \
            or per_subject["M06_INDUSTRY_LOGIC"] \
            != per_subject["M07_MARKET_RECOGNITION"] \
            or "MARKET_WIDE" in per_subject["M06_INDUSTRY_LOGIC"] \
            or "SUBJECTS_ALL" in per_subject["M06_INDUSTRY_LOGIC"]:
        out.append(("result_set_manifest",
                    "M06/M07 全集必须非空同集（U 不静默缩小、无哨兵）"))
    skipped = {n: {r.target_scope_key for r in records if r.node_id == n
                   and r.node_assembly_disposition
                   is NodeAssemblyDisposition.SKIPPED_LIVE_EXISTING_AUTHORITATIVE}
               for n in per_subject}
    if skipped["M06_INDUSTRY_LOGIC"] != skipped["M07_MARKET_RECOGNITION"]:
        out.append(("result_set_manifest", "M06/M07 skipped 分区必须同集"))

    ND, DC = NodeAssemblyDisposition, M14DiagnosticCode
    reused_shapes = {
        ND.NODE_REUSED_PINNED_VALID: (
            (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL), True,
            DC.M14_REUSED_PINNED_VALID),
        ND.NODE_REUSED_PINNED_UNKNOWN_OR_NE: (
            (ArtifactStatus.UNKNOWN, ArtifactStatus.NOT_EVALUABLE), True,
            DC.M14_REUSED_PINNED_UNKNOWN_OR_NE),
        ND.NODE_REUSED_PINNED_BLOCKED_AUDIT: (
            (ArtifactStatus.BLOCKED,), False, DC.M14_REUSED_PINNED_BLOCKED_AUDIT),
        ND.NODE_REUSED_PINNED_FAILED_AUDIT: (
            (ArtifactStatus.FAILED,), False,
            DC.M14_UPSTREAM_DEPENDENCY_FAILED),
    }
    saved: dict[tuple[str, str], AssemblyNodeExecutionRecord] = {}
    for r in records:
        node = specs.get(r.node_id)
        if node is None:
            continue
        capability = R.CAPABILITY_VERSION_BY_MODULE[node.producer_module]
        if (r.slot_id, r.track_id, r.producer_module, r.entry_kind,
                r.declared_role, r.capability_contract_version,
                r.capability_rule_version) != (
                node.slot_id, node.track_id, node.producer_module,
                node.entry_kind, DeclaredNodeRole.REQUIRED_IN_RECIPE,
                capability.contract_version, capability.rule_version) \
                or is_blank(r.target_scope_key) \
                or not _s4_exact_tuple(r.diagnostic_codes, M14DiagnosticCode) \
                or not _s4_exact_tuple(r.diagnostics, Diagnostic) \
                or not _s4_exact_tuple(r.semantic_handover_edge_refs, str):
            out.append(("result_set_manifest",
                        f"记录与登记节点不符 {r.node_id}/{r.target_scope_key}"))
            continue
        if r.node_assembly_disposition \
                is ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE:
            if r.node_id not in per_subject \
                    or r.node_status is not ArtifactStatus.NOT_EVALUABLE \
                    or r.forward_consumable is not False \
                    or r.rw_save_status is not SaveStatus.NOT_ATTEMPTED \
                    or (r.pinned_version_ref, r.upstream_artifact_status,
                        r.upstream_publish_eligibility,
                        r.upstream_has_coexisting_not_evaluable,
                        r.upstream_content_digest) != (None,) * 5 \
                    or r.semantic_handover_edge_refs != () \
                    or r.diagnostic_codes \
                    != (DC.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,):
                out.append(("result_set_manifest",
                            f"skipped 形不符 {r.node_id}/{r.target_scope_key}"))
            continue
        from engines.support_engine.stage4_identity import LEGACY_RS05_TRADE_DATE
        if (r.node_assembly_disposition is ND.NODE_UNSAVED_NOT_PUBLISHED
                and r.node_id == "M06_INDUSTRY_LOGIC"
                and p.trade_date != LEGACY_RS05_TRADE_DATE):
            if (r.node_status is not ArtifactStatus.BLOCKED
                    or r.forward_consumable is not False
                    or r.rw_save_status is not SaveStatus.NOT_ATTEMPTED
                    or (r.pinned_version_ref, r.upstream_artifact_status,
                        r.upstream_publish_eligibility,
                        r.upstream_has_coexisting_not_evaluable,
                        r.upstream_content_digest) != (None,) * 5
                    or r.semantic_handover_edge_refs != ()
                    or r.diagnostic_codes != (DC.M14_NODE_UNSAVED_NOT_PUBLISHED,)):
                out.append(("result_set_manifest",
                            f"unsaved N5 形不符 {r.node_id}/{r.target_scope_key}"))
            continue
        shape = reused_shapes.get(r.node_assembly_disposition)
        if shape is None:
            out.append(("result_set_manifest",
                        f"本阶段只认 reused/skipped 处置 {r.node_id}/"
                        f"{r.target_scope_key} {r.node_assembly_disposition}"))
            continue
        statuses, forward, code = shape
        if r.upstream_artifact_status not in statuses \
                or r.node_status is not r.upstream_artifact_status \
                or r.forward_consumable is not forward \
                or r.rw_save_status is not SaveStatus.SAVED \
                or is_implicit_ref(r.pinned_version_ref) \
                or not _s4_sha(r.upstream_content_digest) \
                or r.upstream_publish_eligibility in (
                    None, PublishEligibility.NOT_PUBLISHED) \
                or not (r.upstream_has_coexisting_not_evaluable is None
                        or type(r.upstream_has_coexisting_not_evaluable) is bool) \
                or (code is not None and r.diagnostic_codes != (code,)) \
                or (code is None and not r.diagnostic_codes):
            out.append(("result_set_manifest",
                        f"reused 形不符 {r.node_id}/{r.target_scope_key}"))
            continue
        saved[(r.node_id, r.target_scope_key)] = r
    refs = [r.pinned_version_ref for r in saved.values()]
    if len(set(refs)) != len(refs):
        out.append(("result_set_manifest", "已保存核心 ref 不得重复"))

    pinned = {(e.node_id, e.target_scope_key): e for e in p.pinned_module_refs}
    if len(pinned) != len(p.pinned_module_refs) or set(pinned) != {
            k for k, r in saved.items() if r.forward_consumable}:
        out.append(("pinned_module_refs", "必须恰为 forward 记录闭合集"))
    for key, e in pinned.items():
        r = saved.get(key)
        if r is None or (e.slot_id, e.producer_module, e.artifact_kind,
                         e.pinned_version_ref, e.content_digest,
                         e.capability_contract_version,
                         e.capability_rule_version, e.upstream_artifact_status,
                         e.upstream_publish_eligibility,
                         e.upstream_has_coexisting_not_evaluable) != (
                r.slot_id, r.producer_module, specs[r.node_id].artifact_kind,
                r.pinned_version_ref, r.upstream_content_digest,
                r.capability_contract_version, r.capability_rule_version,
                r.upstream_artifact_status, r.upstream_publish_eligibility,
                r.upstream_has_coexisting_not_evaluable) \
                or not (e.scope_version is None or type(e.scope_version) is str):
            out.append(("pinned_module_refs", f"pinned 与 manifest 不符 {key}"))
    hard = [e for e in p.audit_only_pinned_refs
            if e.declared_role is DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY]
    core_audit = {(e.node_id, e.target_scope_key): e
                  for e in p.audit_only_pinned_refs if e not in hard}
    if len(core_audit) + len(hard) != len(p.audit_only_pinned_refs) \
            or set(core_audit) != {k for k, r in saved.items()
                                   if not r.forward_consumable}:
        out.append(("audit_only_pinned_refs", "核心 audit 必须恰为非 forward 已保存集"))
    for key, e in core_audit.items():
        r = saved.get(key)
        if r is None or (e.slot_id, e.producer_module, e.artifact_kind,
                         e.declared_role, e.node_assembly_disposition,
                         e.pinned_version_ref, e.content_digest) != (
                r.slot_id, r.producer_module, specs[r.node_id].artifact_kind,
                r.declared_role, r.node_assembly_disposition,
                r.pinned_version_ref, r.upstream_content_digest):
            out.append(("audit_only_pinned_refs", f"audit 与 manifest 不符 {key}"))
    if len(hard) != 1:
        out.append(("audit_only_pinned_refs", "硬锚受限 audit 必须恰一条"))
        return out
    h = hard[0]
    exp = R.HARD_ANCHOR_EXPECTATIONS
    if (h.slot_id, h.node_id, h.target_scope_key, h.producer_module,
            h.artifact_kind, h.node_assembly_disposition) != (
            R.HARD_ANCHOR_SLOT_ID, R.HARD_ANCHOR_NODE_ID,
            exp["target_scope_key"], exp["producer_module"],
            exp["artifact_kind"], ND.RESTRICTED_PINNED_DISCLOSURE_AUDIT) \
            or is_implicit_ref(h.pinned_version_ref) \
            or not _s4_sha(h.content_digest) \
            or h.node_id in specs or h.pinned_version_ref in refs:
        out.append(("audit_only_pinned_refs",
                    "硬锚须为登记 000001.SZ audit 且不在 manifest/核心 ref"))
    if {e.pinned_version_ref for e in p.pinned_module_refs} & {
            e.pinned_version_ref for e in p.audit_only_pinned_refs}:
        out.append(("audit_only_pinned_refs", "pinned/audit ref 必须不交"))

    gap_keys = [(g.gap_code, g.node_id, g.target_scope_key)
                for g in p.explicit_gaps_and_disclosures]
    if len(set(gap_keys)) != len(gap_keys):
        out.append(("explicit_gaps_and_disclosures", "gap 键不得重复"))
    for g in p.explicit_gaps_and_disclosures:
        if g.reason_text != R.DIAGNOSTIC_REASON_TEXT.get(g.gap_code) \
                or not _s4_exact_tuple(g.affected_downstream_nodes, str) \
                or tuple(sorted(set(g.affected_downstream_nodes))) \
                != g.affected_downstream_nodes:
            out.append(("explicit_gaps_and_disclosures",
                        f"gap 人话/影响面不符登记 {g.gap_code} {g.node_id}"))
    required_gaps = {
        (DC.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE, r.node_id,
         r.target_scope_key) for r in records
        if r.node_assembly_disposition is ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE}
    required_gaps |= {(r.diagnostic_codes[0], r.node_id, r.target_scope_key)
                      for r in saved.values() if r.diagnostic_codes and r.diagnostic_codes[0] in (
                          DC.M14_REUSED_PINNED_BLOCKED_AUDIT,
                          DC.M14_REUSED_PINNED_UNKNOWN_OR_NE,
                          DC.M14_UPSTREAM_DEPENDENCY_FAILED)}
    required_gaps.add((DC.M14_RESTRICTED_PINNED_DISCLOSURE,
                       R.HARD_ANCHOR_NODE_ID, R.HARD_ANCHOR_STOCK_ID))
    required_gaps |= {(DC.M14_OPTIONAL_MODULE_NOT_SUPPLIED, node, target)
                      for _, node, target in R.OPTIONAL_MODULE_DISCLOSURES}
    required_gaps.add((DC.M14_NO_SUPPLY_PORT_DISCLOSURE,
                       R.DRAGON_TIGER_DISCLOSURE_NODE_ID,
                       R.DRAGON_TIGER_DISCLOSURE_TARGET))
    if not required_gaps <= set(gap_keys) or any(
            g.gap_code is DC.M14_REUSED_PINNED_VALID
            for g in p.explicit_gaps_and_disclosures):
        out.append(("explicit_gaps_and_disclosures",
                    "skipped/R5/R6/硬锚/optional/龙虎榜缺口不闭合或 R7 入 gaps"))

    # 语义边与本次真边逐条对应（包 B：不落行不豁免，恒空冒充已核边恒拒）。
    expected_edges = {(R.RS05_CONSUMER_NODE_ID, rs05_key): None}
    expected_edges.update({(r.node_id, r.pinned_version_ref): r
                           for r in saved.values()})
    expected_edges[(R.HARD_ANCHOR_NODE_ID, h.pinned_version_ref)] = h
    semantic = {(e.consumer_node_id, e.upstream_ref_or_rs05_key): e
                for e in p.handover_edges}
    if len(semantic) != len(p.handover_edges) \
            or set(semantic) != set(expected_edges):
        out.append(("handover_edges", "语义边必须恰为 RS-05+已保存核心+硬锚"))
    true_edges: dict[tuple[str, str], HandoverEdgeRecord] = {}
    for e in req.handover_edges:
        key = (e.bound_consumer_node_id,
               f"rs05:{e.artifact_kind}:{e.requested_ref}"
               if e.source_channel == "RS05_SNAPSHOT" else e.requested_ref)
        if key in true_edges:
            out.append(("handover_edges", f"真边重复 {key}"))
        true_edges[key] = e
    if set(true_edges) != set(expected_edges) and not (
            (is_a12 or is_a12_baseline) and not true_edges):
        # A12-REG-03：A12 实验/基准形共享边为继承语义边，真边恒空
        # （不冒充本次重核）；stage4 DEFAULT 原形真边全集不变。
        out.append(("handover_edges", "真边必须恰为 RS-05+已保存核心+硬锚"))
    for key, e in semantic.items():
        t = true_edges.get(key)
        if type(e.edge_class) is not AssemblyEdgeClass \
                or type(e.coexisting_ne_present) is not bool \
                or not _s4_exact_tuple(e.semantic_reason_codes, str) \
                or tuple(sorted(set(e.semantic_reason_codes))) \
                != e.semantic_reason_codes \
                or (key[0] == R.HARD_ANCHOR_NODE_ID
                    and e.edge_class is not AssemblyEdgeClass.DOMAIN_LOCAL):
            out.append(("handover_edges", f"语义边形不符 {key}"))
        if t is None:
            continue
        _s4_true_edge_problems(out, t, principal_id="M14",
                               correlation_id=req.context.correlation_id,
                               field="handover_edges")
        if (e.verdict, e.coexisting_ne_present, e.semantic_reason_codes) != (
                t.verdict.value, t.coexisting_ne_present,
                tuple(sorted(set(t.reason_codes)))):
            out.append(("handover_edges", f"语义/真边 verdict/NE/reason 不符 {key}"))
        target = expected_edges.get(key)
        if key[1] == rs05_key:
            if t.source_channel != "RS05_SNAPSHOT" or t.producer_module != "M12_RS05" \
                    or (t.asset_category, t.authority_class,
                        t.upstream_content_digest) != (None, None, None) \
                    or t.echoed_ref != (expected_rs05_version
                                        if a.read_status is ArtifactStatus.COMPLETE
                                        else t.echoed_ref) \
                    or t.read_status is not a.read_status:
                out.append(("handover_edges", "RS-05 真边不符主锚"))
        elif target is not None:
            digest = (target.upstream_content_digest
                      if isinstance(target, AssemblyNodeExecutionRecord)
                      else target.content_digest)
            if t.source_channel != "PINNED_ASSET" \
                    or t.echoed_ref != t.requested_ref \
                    or t.upstream_content_digest != digest \
                    or t.read_status is not ArtifactStatus.COMPLETE \
                    or not set(t.reason_codes) <= _HANDOVER_STATE_REASON_CODES:
                out.append(("handover_edges",
                            f"pinned 真边绑定/来源拒或摘要不符 {key}"))

    from engines.support_engine.m14_assembly import (
        anchor_axis, classify_assembly, core_axis, opt_axis)

    cell = classify_assembly(anchor_axis(a.live_anchor_verdict, ()),
                             core_axis(records, guards_ok=True),
                             opt_axis(records))
    check("assembly_status",
          (p.assembly_status, p.has_coexisting_not_evaluable,
           p.digest_publish_eligibility),
          (cell.assembly_status, cell.has_coexisting_not_evaluable,
           cell.digest_publish_eligibility))
    expected_upstream = {*refs, h.pinned_version_ref, rs05_key}
    if is_a12 and p.a12_comparison_binding is not None:
        expected_upstream.add(
            p.a12_comparison_binding.baseline_pinned_result_set_ref)
    check("upstream_pinned_refs", req.upstream_pinned_refs,
          tuple(sorted(expected_upstream)))
    evidence = {e.evidence_id: e for e in req.evidence_refs}
    asset_evidence = {r.pinned_version_ref: (r.upstream_content_digest,
                                             r.upstream_artifact_status.value)
                      for r in saved.values()}
    asset_evidence[h.pinned_version_ref] = (h.content_digest,
                                            ArtifactStatus.PARTIAL.value)
    if len(evidence) != len(req.evidence_refs) \
            or set(evidence) != {f"stage4:{ref}" for ref in asset_evidence} \
            | {f"stage4:{rs05_key}"}:
        out.append(("evidence_refs", "evidence 必须恰为已保存资产+RS-05 闭合集"))
    for ref, (digest, quality) in asset_evidence.items():
        e = evidence.get(f"stage4:{ref}")
        if e is None or (e.source_system, e.source_original_id, e.source_quality,
                         e.adapter_or_rule_version,
                         e.license_and_retention_class,
                         e.snapshot_or_stable_ref, e.content_hash) != (
                "M12_PINNED_ASSET", ref, quality, "E2E-STAGE4-v0.1",
                "INTERNAL_PINNED_ASSET", ref, digest) \
                or not is_aware(e.cutoff_at) or e.cutoff_at > req.cutoff_at \
                or any(v is not None for v in (
                    e.input_batch_or_revision, e.event_time,
                    e.visible_or_imported_at, e.unit_and_basis,
                    e.verification_limit_note)):
            out.append(("evidence_refs", f"资产 evidence 不符 {ref}"))
    e = evidence.get(f"stage4:{rs05_key}")
    if e is None or (e.source_system, e.source_original_id,
                     e.snapshot_or_stable_ref, e.content_hash) != (
            "M12_RS05", rs05_key, rs05_key, None) \
            or is_blank(e.verification_limit_note) \
            or not is_aware(e.cutoff_at) or e.cutoff_at > req.cutoff_at:
        out.append(("evidence_refs", "RS-05 evidence 须明示 envelope 无 content digest"))
    return out


class _M14ResultSetVerifier:
    """CW 精确路由 verifier：五硬门合取 + 真摘要 + 专属归属。

    硬门任一 False 即拒（``M12_DIGEST_VERIFIER_UNFROZEN``），防止直调
    M12 save 绕过 M14；其余面仍全核并入诊断，对齐期纯探针可核，
    不 monkeypatch 常量、不冒充正式正向。
    """

    def verify_payload_and_metadata(
            self, *, request: ArtifactSaveRequest
    ) -> PayloadIntegrityCheckResult:
        from engines.support_engine import m14_assembly as M14

        p = request.payload_envelope
        if type(p) is not PostMarketReviewResultSet:
            return PayloadIntegrityCheckResult(
                False, None, M12_METADATA_PAYLOAD_MISMATCH,
                (_diag(M12_METADATA_PAYLOAD_MISMATCH,
                       f"payload 精确类型 {type(p).__name__} 非 "
                       "PostMarketReviewResultSet", "payload_envelope"),))
        gates = tuple(name for name in (
            "M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN",
            "CLOSED_PREDICATE_REGISTRY_GOVERNANCE_FROZEN",
            "OPEN_M14_01_ALIGNMENT_FROZEN",
            "OPEN_M14_02_SLOT_LIST_FROZEN",
            "OPEN_M14_05_DIGEST_REGISTERED_M12",
        ) if getattr(M14, name) is not True)
        try:
            verified = M14.compute_result_set_digest(p)
        except (TypeError, ValueError, AttributeError, KeyError) as exc:
            return PayloadIntegrityCheckResult(
                False, None,
                M12_DIGEST_VERIFIER_UNFROZEN if gates
                else M12_DIGEST_PAYLOAD_MISMATCH,
                tuple(_diag(M12_DIGEST_VERIFIER_UNFROZEN,
                            f"M14 硬门未冻结: {name}", name) for name in gates)
                + (_diag(M12_DIGEST_PAYLOAD_MISMATCH,
                         f"M14 摘要重算失败: {exc}", "content_digest"),))
        try:
            problems = _m14_result_set_problems(request, p)
        except (TypeError, ValueError, AttributeError, KeyError) as exc:
            problems = [("payload_envelope", f"归属派生失败: {exc}")]
        if verified != request.content_digest or verified != p.content_digest:
            problems.append(("content_digest", "重算摘要与请求/payload 不符"))
        diagnostics = tuple(
            _diag(M12_DIGEST_VERIFIER_UNFROZEN, f"M14 硬门未冻结: {name}", name)
            for name in gates) + tuple(
            _diag(M12_DIGEST_PAYLOAD_MISMATCH
                  if f == "content_digest" else M12_METADATA_PAYLOAD_MISMATCH,
                  m, f) for f, m in problems)
        if diagnostics:
            return PayloadIntegrityCheckResult(
                False, verified,
                M12_DIGEST_VERIFIER_UNFROZEN if gates
                else M12_DIGEST_PAYLOAD_MISMATCH
                if any(f == "content_digest" for f, _ in problems)
                else M12_METADATA_PAYLOAD_MISMATCH, diagnostics)
        return PayloadIntegrityCheckResult(True, verified)


def _m13_draft_problems(req: ArtifactSaveRequest, p: ReportDraftSavePayload,
                        *, max_html_bytes: int) -> list[tuple[str, str]]:
    """WR 首期专属归属：只认内部预览/WITHHELD/PARTIAL_WITH_DISCLOSURE。"""
    from engines.support_engine import m13_report as M13
    from runtime import e2e_stage4_registry as R

    out: list[tuple[str, str]] = []
    check = lambda f, a, e: _stage2_check(out, f, a, e)  # noqa: E731
    check("producer_module", req.producer_module, "M13")
    check("operation_channel", req.operation_channel, OperationChannel.WR_SAVE)
    check("target_write_port", req.target_write_port, WritePortKind.WR)
    check("asset_category", req.asset_category, AssetCategory.REPORT)
    check("authority_class", req.authority_class, AuthorityClass.REPORT_DOCUMENT)
    check("artifact_kind", req.artifact_kind, R.WR_ARTIFACT_KIND)
    check("subject_ref", req.subject_ref, "MARKET_WIDE")
    check("target_scope_key", req.target_scope_key, "MARKET_WIDE")
    check("contract_version", req.contract_version, R.WR_CONTRACT_VERSION)
    check("rule_version", req.rule_version, R.WR_RULE_VERSION)
    check("digest_schema_version", req.digest_schema_version,
          R.WR_DIGEST_SCHEMA_VERSION)
    check("trade_date", req.trade_date, p.trade_date)
    check("cutoff_at", req.cutoff_at, p.cutoff_at)
    check("read_semantics", (req.read_semantics, p.read_semantics),
          ("CURRENT_READ", "CURRENT_READ"))
    check("artifact_status", req.artifact_status, ArtifactStatus.PARTIAL)
    check("digest_publish_eligibility", req.digest_publish_eligibility,
          PublishEligibility.WITHHELD)
    check("evidence_refs", req.evidence_refs, ())
    check("plan_id", (req.plan_id, req.plan_version, req.scope_tag),
          (None, None, None))
    check("scope_version", (req.scope_version, req.parameter_version,
                            req.parent_version_ref), (None, None, None))
    check("filter_rationale_refs",
          (req.filter_rationale_refs, req.pool_change_refs,
           req.human_confirmation_refs, req.stale_flag), ((), (), (), None))
    check("report_type", req.report_type, ReportType.POST_MARKET_REVIEW.value)
    check("template_version", req.template_version, R.TEMPLATE_VERSION)
    check("approval_state", req.approval_state, ApprovalState.NOT_APPROVED.value)
    check("contains_formal_state_mutation_intent",
          req.contains_formal_state_mutation_intent, False)
    _s4_context_problems(out, req, principal=R.M13_M12_PRINCIPAL,
                         trade_date=p.trade_date, cutoff_at=p.cutoff_at,
                         plan_id=R.PLAN_ID, plan_version=R.PLAN_VERSION)
    check("wr_record_namespace", p.wr_record_namespace,
          WrRecordNamespace.REPORT_DRAFT)
    check("payload.report_type", p.report_type, ReportType.POST_MARKET_REVIEW)
    check("audience_view", p.audience_view, AudienceView.INTERNAL_PREVIEW)
    check("report_gate_status", p.report_gate_status,
          ReportGateStatus.PARTIAL_WITH_DISCLOSURE)
    check("payload.approval_state", p.approval_state, ApprovalState.NOT_APPROVED)
    check("publish_state", p.publish_state, PublishState.NOT_PUBLISHED)
    check("parent_report_version_ref", p.parent_report_version_ref, None)
    check("viewing_surface_preview_banner_required",
          p.viewing_surface_preview_banner_required, True)
    check("asset_delivery_mode", p.asset_delivery_mode,
          AssetDeliveryMode.INLINE_ONLY)
    check("all_visible_content_inline_verified",
          p.all_visible_content_inline_verified, True)
    check("generation_mode", p.generation_mode,
          GenerationMode.DETERMINISTIC_TEMPLATE)
    check("generator_model_id", (p.generator_model_id, p.prompt_version,
                                 p.edit_audit_payload), (None, None, None))
    check("template_id", (p.template_id, p.template_version, p.schema_version),
          (R.TEMPLATE_ID, R.TEMPLATE_VERSION, R.TEMPLATE_SCHEMA_VERSION))
    if type(p.trade_date) is not date or not is_aware(p.cutoff_at) \
            or is_implicit_ref(p.ap_r26_execution_ref):
        out.append(("ap_r26_execution_ref", "日期/cutoff/根引用形不符"))
    if type(p.final_html_bytes) is not bytes or not p.final_html_bytes:
        out.append(("final_html_bytes", "必须非空 exact bytes"))
    else:
        if len(p.final_html_bytes) > max_html_bytes:
            out.append(("final_html_bytes",
                        f"HTML {len(p.final_html_bytes)} 超已确认限长 "
                        f"{max_html_bytes}"))
        check("html_integrity_hash", p.html_integrity_hash,
              hashlib.sha256(p.final_html_bytes).hexdigest())
    if not _s4_exact_tuple(p.embedded_chart_manifest, EmbeddedChartEntry) \
            or not _s4_exact_tuple(p.t3_suppression_manifest, T3SuppressionEntry) \
            or not _s4_exact_tuple(req.limitations_and_open_disclosures, str):
        out.append(("embedded_chart_manifest", "图表/抑制/限制集合形不符"))

    model = p.projected_document_model
    if type(model) is not ReportDocumentModel:
        out.append(("projected_document_model", "必须 exact ReportDocumentModel"))
        return out
    check("projected_document_model",
          (model.report_type, model.audience_view, model.trade_date,
           model.cutoff_at, model.read_semantics, model.generation_mode,
           model.generator_model_id, model.prompt_version),
          (p.report_type, p.audience_view, p.trade_date, p.cutoff_at,
           p.read_semantics, p.generation_mode, None, None))
    check("t3_suppression_manifest", p.t3_suppression_manifest,
          model.t3_suppression_manifest)
    blocks = (*model.sections, *model.internal_only_audit_sections) \
        if _s4_exact_tuple(model.sections, ReportSectionBlock) \
        and _s4_exact_tuple(model.internal_only_audit_sections,
                            ReportSectionBlock) else ()
    if not blocks or not _s4_exact_tuple(model.deferred_and_open_disclosures,
                                         DisclosureItem):
        out.append(("projected_document_model", "区块/披露集合形不符或为空"))
        return out
    for block in blocks:
        for problem in validate_plain_any(
                block.structured_payload,
                field_name=f"structured_payload[{block.slot_id}]"):
            out.append(("structured_payload", problem))
    quality = [b for b in blocks if b.slot_id == R.QUALITY_SLOT_ID]
    if len(quality) != 1:
        out.append(("structured_payload", "质量区块必须恰一"))
    else:
        q = quality[0].structured_payload
        if not isinstance(q, _Mapping):
            out.append(("structured_payload", "质量区块 payload 必须 Mapping"))
        else:
            check("template_digest", q.get("template_digest"), R.TEMPLATE_DIGEST)
            check("policy_version", q.get("policy_version"), R.POLICY_VERSION)
            check("recipe_digest", q.get("recipe_digest"), R.RECIPE_DIGEST)
            if "policy_digest" in q:
                check("policy_digest", q.get("policy_digest"), R.POLICY_DIGEST)
    codes = lambda tier: tuple(sorted({  # noqa: E731
        d.disclosure_code for d in model.deferred_and_open_disclosures
        if d.tier is tier}))
    check("t1_disclosure_codes", p.t1_disclosure_codes,
          codes(DisclosureTier.T1_BODY_CRITICAL))
    check("t2_disclosure_codes", p.t2_disclosure_codes,
          codes(DisclosureTier.T2_APPENDIX_GENERAL))
    if not set(R.FIXED_DISCLOSURE_CODES) <= {
            d.disclosure_code for d in model.deferred_and_open_disclosures}:
        out.append(("deferred_and_open_disclosures", "登记固定披露不闭合"))
    try:
        check("projected_document_model_digest",
              p.projected_document_model_digest, M13.compute_pm_digest(model))
        check("full_document_model_digest", p.full_document_model_digest,
              M13.compute_full_model_digest(model))
    except (TypeError, ValueError, AttributeError, KeyError) as exc:
        out.append(("projected_document_model_digest", f"双 model 摘要重算失败: {exc}"))

    anchors = p.referenced_pinned_version_digests
    if not _s4_exact_tuple(anchors, PinnedRefDigestAnchor) \
            or not _s4_exact_tuple(req.handover_edges, HandoverEdgeRecord):
        out.append(("referenced_pinned_version_digests", "anchors/真边集合形不符"))
        return out
    by_key = {(a.slot_id, a.target_scope_key): a for a in anchors}
    if len(by_key) != len(anchors) \
            or len({a.pinned_version_ref for a in anchors}) != len(anchors) \
            or any(is_implicit_ref(a.pinned_version_ref)
                   or not _s4_sha(a.content_digest) for a in anchors):
        out.append(("referenced_pinned_version_digests",
                    "anchor 键/ref 必须唯一且摘要为 SHA-256"))
    root = by_key.get((R.ROOT_SLOT_ID, "MARKET_WIDE"))
    hard = by_key.get((R.HARD_ANCHOR_SLOT_ID, R.HARD_ANCHOR_STOCK_ID))
    if root is None or root.pinned_version_ref != p.ap_r26_execution_ref:
        out.append(("referenced_pinned_version_digests", "根 anchor 必须恰一且等于 AP-R26 ref"))
        return out
    if hard is None:
        out.append(("referenced_pinned_version_digests", "硬锚 anchor 必须恰一"))
    core = {slot: {a.target_scope_key for a in anchors if a.slot_id == slot}
            for slot in R.CORE_SLOT_IDS}
    if {a.slot_id for a in anchors} != {*R.CORE_SLOT_IDS, R.ROOT_SLOT_ID,
                                        R.HARD_ANCHOR_SLOT_ID} \
            or any(core[n.slot_id] != {"MARKET_WIDE"} for n in R.CORE_NODES
                   if n.scope_cardinality.value == "MARKET_WIDE") \
            or not core["M06_INDUSTRY_LOGIC"] \
            or core["M06_INDUSTRY_LOGIC"] != core["M07_MARKET_RECOGNITION"]:
        out.append(("referenced_pinned_version_digests",
                    "anchors 必须为根+五核心槽（M06/M07 已保存同集）+硬锚"))
    referenced = tuple(sorted({a.pinned_version_ref for a in anchors}))
    check("referenced_pinned_versions", p.referenced_pinned_versions, referenced)
    check("request.referenced_pinned_versions",
          req.referenced_pinned_versions, referenced)
    check("upstream_pinned_refs", req.upstream_pinned_refs, referenced)
    try:
        derived = report_version_from_payload(
            p, template_digest=R.TEMPLATE_DIGEST,
            policy_version=R.POLICY_VERSION, ap_r26_digest=root.content_digest)
    except (TypeError, ValueError, AttributeError, KeyError) as exc:
        out.append(("report_version", f"自然键重算失败: {exc}"))
        derived = None
    if derived is not None:
        check("report_version", p.report_version, derived)
    check("natural_version_key", req.natural_version_key, ":".join((
        p.wr_record_namespace.value, p.report_type.value,
        p.audience_view.value, p.trade_date.isoformat(), p.report_version)))

    pinned_edges = [e for e in req.handover_edges
                    if e.source_channel == "PINNED_ASSET"]
    rs05_edges = [e for e in req.handover_edges
                  if e.source_channel == "RS05_SNAPSHOT"]
    if len(pinned_edges) + len(rs05_edges) != len(req.handover_edges) \
            or len(rs05_edges) != 1:
        out.append(("handover_edges", "真边必须为 anchors pinned 边+恰一 RS-05 边"))
    by_ref = {a.pinned_version_ref: a for a in anchors}
    if {e.requested_ref for e in pinned_edges} != set(by_ref) \
            or len(pinned_edges) != len(by_ref):
        out.append(("handover_edges", "pinned 真边 ref 必须与 anchors 逐条对应"))
    for e in req.handover_edges:
        _s4_true_edge_problems(out, e, principal_id="M13",
                               correlation_id=req.context.correlation_id,
                               field="handover_edges")
        if e.bound_consumer_node_id != "M13":
            out.append(("handover_edges", "M13 真边 consumer 必须为 M13"))
    for e in pinned_edges:
        a = by_ref.get(e.requested_ref)
        if a is None or e.echoed_ref != e.requested_ref \
                or e.upstream_content_digest != a.content_digest \
                or e.read_status is not ArtifactStatus.COMPLETE \
                or not set(e.reason_codes) <= _HANDOVER_STATE_REASON_CODES:
            out.append(("handover_edges",
                        f"pinned 真边绑定/来源拒或摘要不符 {e.requested_ref}"))
    if len(rs05_edges) == 1:
        from engines.support_engine.stage4_identity import (
            rs05_snapshot_version_for_date,
        )
        expected_rs05_version = rs05_snapshot_version_for_date(p.trade_date)
        e = rs05_edges[0]
        if e.producer_module != "M12_RS05" \
                or e.artifact_kind != SnapshotDomain.REGISTRY_LIVE_IDENTITY.value \
                or e.requested_ref != expected_rs05_version \
                or e.echoed_ref != expected_rs05_version \
                or (e.asset_category, e.authority_class,
                    e.upstream_content_digest) != (None, None, None) \
                or e.read_status is not ArtifactStatus.COMPLETE \
                or e.reason_codes != ():
            out.append(("handover_edges", "RS-05 真边不符登记固定版本"))
    return out


class _M13DraftVerifier:
    """WR 草稿 verifier（规格包 C）。

    生产路由以登记表唯一真源 ``WR_MAX_FINAL_HTML_BYTES`` 构造
    （Mira #15 7688397123 确认 16 MiB 工程硬限，非 Owner 冻结业务
    阈值）；超限 fail-closed，不截断、不压缩绕过、不临时抬限。
    合取 ``AP_R26_PAYLOAD_SHAPE_FROZEN``，False 即拒；批准/发布
    kind 无路由、无 kind=None 兜底。codec 本身不冻限长。
    """

    def __init__(self, *, max_html_bytes: int) -> None:
        if type(max_html_bytes) is not int or max_html_bytes <= 0:
            raise ValueError("max_html_bytes 必须为正 exact int（已确认限长）")
        self._max_html_bytes = max_html_bytes

    def verify_payload_and_metadata(
            self, *, request: ArtifactSaveRequest
    ) -> PayloadIntegrityCheckResult:
        from engines.support_engine import m13_report as M13

        p = request.payload_envelope
        if type(p) is not ReportDraftSavePayload:
            return PayloadIntegrityCheckResult(
                False, None, M12_METADATA_PAYLOAD_MISMATCH,
                (_diag(M12_METADATA_PAYLOAD_MISMATCH,
                       f"payload 精确类型 {type(p).__name__} 非 "
                       "ReportDraftSavePayload", "payload_envelope"),))
        gates = () if M13.AP_R26_PAYLOAD_SHAPE_FROZEN is True \
            else ("AP_R26_PAYLOAD_SHAPE_FROZEN",)
        try:
            verified = M13.compute_content_digest(p)
        except (TypeError, ValueError, AttributeError, KeyError) as exc:
            return PayloadIntegrityCheckResult(
                False, None,
                M12_DIGEST_VERIFIER_UNFROZEN if gates
                else M12_DIGEST_PAYLOAD_MISMATCH,
                tuple(_diag(M12_DIGEST_VERIFIER_UNFROZEN,
                            f"M13 硬门未冻结: {name}", name) for name in gates)
                + (_diag(M12_DIGEST_PAYLOAD_MISMATCH,
                         f"M13 摘要重算失败: {exc}", "content_digest"),))
        try:
            problems = _m13_draft_problems(
                request, p, max_html_bytes=self._max_html_bytes)
        except (TypeError, ValueError, AttributeError, KeyError) as exc:
            problems = [("payload_envelope", f"归属派生失败: {exc}")]
        if verified != request.content_digest \
                or verified != p.report_content_digest:
            problems.append(("content_digest", "重算摘要与请求/payload 不符"))
        diagnostics = tuple(
            _diag(M12_DIGEST_VERIFIER_UNFROZEN, f"M13 硬门未冻结: {name}", name)
            for name in gates) + tuple(
            _diag(M12_DIGEST_PAYLOAD_MISMATCH
                  if f == "content_digest" else M12_METADATA_PAYLOAD_MISMATCH,
                  m, f) for f, m in problems)
        if diagnostics:
            return PayloadIntegrityCheckResult(
                False, verified,
                M12_DIGEST_VERIFIER_UNFROZEN if gates
                else M12_DIGEST_PAYLOAD_MISMATCH
                if any(f == "content_digest" for f, _ in problems)
                else M12_METADATA_PAYLOAD_MISMATCH, diagnostics)
        return PayloadIntegrityCheckResult(True, verified)



def _m03_stage5a_attribution_problems(req: ArtifactSaveRequest, p: Any,
                                       verified: str) -> list[tuple[str, str]]:
    """Stage-5a M03 v2: exact sample literals plus the M03 closed list.

    The module list (runtime.e2e_stage5a_m03.m03_attribution_problems)
    checks kind/subject/scope/natural key from the recomputed digest,
    contract/parameter/digest versions, SSE-or-index identity, status,
    empty edges/upstream, scope_version, WITHHELD AUDIT_RECORD_ONLY and
    exact evidence/limitations.  The approved sample date and cutoff are
    checked against the closed sample set {2026-12-03, 2026-12-07}
    so the v2 route cannot carry another day.
    """
    from runtime.e2e_stage5a_m03 import M03_SAMPLES, m03_attribution_problems
    out = list(m03_attribution_problems(req, p, verified))
    # Stage 5b: closed sample set {2026-12-03, 2026-12-07} only; the
    # module list already pins per-sample cutoff/purpose/evidence.
    spec = M03_SAMPLES.get(req.trade_date)
    if spec is None:
        out.append(("trade_date",
                    f"{req.trade_date!r} outside closed M03 sample set "
                    f"{sorted(d.isoformat() for d in M03_SAMPLES)}"))
    else:
        _stage2_check(out, "cutoff_at", req.cutoff_at, spec.cutoff_at)
    return out


def _m11_stage5a_attribution_problems(req: ArtifactSaveRequest, p: Any,
                                       verified: str) -> list[tuple[str, str]]:
    """Stage-5a M11 E2 closed attribution (runtime close-out list)."""
    from runtime.e2e_stage5a_closeout import m11_attribution_problems
    return list(m11_attribution_problems(req, p, verified))


def _stage5b_attribution(module: str, kind: str):
    def problems(req, p, verified):
        from runtime.e2e_stage5b_adapters import stage5b_attribution_problems
        return stage5b_attribution_problems(req, p, verified, module=module, kind=kind)
    return problems


def default_digest_verifiers() -> DigestVerifierRegistry:
    """注册已冻结 M03/M05/M08/M09/M10、阶段2精确 kind 与阶段4 CW 路由。

    阶段4只注册精确 CW 路由与 ``("M13","M13-DIGEST-v1",
    "M13_REPORT_DRAFT")``（WR verifier 以登记表 16 MiB 工程硬限
    构造，Mira #15 7688397123）；批准/发布 kind 恒不注册。

    阶段2只注册 M02 复合/个股硬锚、M04 五 kind、M06 正式/研究、M07 的精确
    ``(module, schema, kind)``，不设 kind=None 兜底。runtime 归属函数在
    核验时懒 import，避免 support engine 顶层反向依赖装配面。
    """
    from core.contracts.m03 import M03ObjectResult
    from core.contracts.m05 import FixedCandidateSet
    from core.contracts.m08 import MainlineAdjudicationBatchResult
    from core.contracts.m09 import (CrossMainlineComparisonResult, FadeR1StructuralResult,
                                    FadeR2SentimentResult, MainlinePersistenceResult,
                                    SingleMainlineCycleResult)
    from core.contracts.m10 import PostCycleRoleStudyResult, PreCycleRoleFactsResult
    from engines.decision_engine.m08_mainline_adjudication import (
        compute_content_digest as m08_digest)
    from engines.market_state_engine.m03_kline_pattern import (
        compute_content_digest as m03_digest)
    from engines.theme_engine.m05_hotspot_discovery import (
        compute_content_digest as m05_digest)
    from engines.theme_engine.m09_mainline_cycle import compute_content_digest as m09_digest
    from engines.theme_engine.m10_role_research import compute_content_digest as m10_digest
    from core.contracts.m02 import (
        M02_EQUITY_ANCHOR_ARTIFACT_KIND,
        M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION,
        EquityDailyAnchorSnapshot, MarketEnvironmentComposite,
    )
    from core.contracts.m04 import (
        CANONICAL_ARTIFACT_ORDER as M04_KINDS,
        DIGEST_SCHEMA_VERSION as M04_DIGEST_SCHEMA,
        JiuyanEventEvidenceArtifact, JiuyanIndustryLogicEvidenceArtifact,
        JyhfEventEvidenceArtifact, OfficialRootFundingScope,
        SubjectMembershipCoverageManifest,
    )
    from core.contracts.m06 import (
        DIGEST_SCHEMA_VERSION as M06_DIGEST_SCHEMA, M06_ARTIFACT_KIND,
        M06_RESEARCH_ARTIFACT_KIND, M06_RESEARCH_DIGEST_SCHEMA_VERSION,
        IndustryLogicEvaluationResult, IndustryLogicResearchEvaluation,
    )
    from core.contracts.m07 import ARTIFACT_KIND_M07
    from core.contracts.m07 import DIGEST_SCHEMA_VERSION as M07_DIGEST_SCHEMA
    from engines.market_state_engine.m02_equity_anchor import (
        compute_equity_anchor_content_digest)
    from engines.market_state_engine.m02_market_env import (
        compute_content_digest as m02_digest)
    from engines.theme_engine.m04_root_evidence import (
        compute_content_digest as m04_digest)
    from engines.theme_engine.m06_industry_logic import (
        compute_content_digest as m06_digest)
    from engines.theme_engine.m06_research import compute_research_content_digest
    from engines.theme_engine.m07_market_recognition import M07DigestVerifier
    from runtime.e2e_stage2_m02m04 import M02_DIGEST_SCHEMA, M02_KIND

    registry = DigestVerifierRegistry()
    # Stage 5a (Mira #15 7694938599): v1 kind is made exact and its
    # verifier/attribution surface is frozen unchanged; the closed
    # stage-5a attribution lives only on the v2 route.  M05/M09/M10
    # routes are untouched this package.
    registry._register("M03", "M03-DIGEST-v1",
                      _FrozenModuleVerifier("M03", (M03ObjectResult,), m03_digest),
                      artifact_kind="M03_OBJECT_RESULT")
    from core.contracts.m03 import M03ObjectResultV2
    from core.contracts.m11 import IndependentTwoBoardObservationResult
    from engines.market_state_engine.m03_stage5a import (
        compute_content_digest_v2 as m03_digest_v2)
    from engines.theme_engine.m11_strong_stock import (
        compute_content_digest as m11_digest)
    registry._register(
        "M03", "M03-DIGEST-v2",
        _Stage2Verifier("M03", M03ObjectResultV2, m03_digest_v2,
                        _m03_stage5a_attribution_problems),
        artifact_kind="M03_OBJECT_RESULT")
    registry._register(
        "M11", "M11-DIGEST-v1",
        _Stage2Verifier("M11", IndependentTwoBoardObservationResult,
                        m11_digest, _m11_stage5a_attribution_problems),
        artifact_kind="INDEPENDENT_TWO_BOARD_OBSERVATION")
    registry._register("M05", "M05-DIGEST-v2",  # minimal stage-1 sync
                      _FrozenModuleVerifier("M05", (FixedCandidateSet,), m05_digest))
    # Stage 3: exact-kind route only (the former kind=None M08 route is
    # removed, not kept as a fallback), RW common gate plus the closed
    # M08 attribution above.
    from core.contracts.m08 import M08_ARTIFACT_KIND
    registry._register(
        "M08", "M08-DIGEST-v1",
        _Stage2Verifier("M08", MainlineAdjudicationBatchResult, m08_digest,
                        _m08_attribution_problems),
        artifact_kind=M08_ARTIFACT_KIND)
    # Stage 5b: kind=None M09/M10 routes removed, not kept as fallback.
    # Only the six run entries register; M09 E2/E5, M10 E2 stay
    # unregistered (NOT_RUN), M11 E2 keeps its stage-5a exact route.
    from core.contracts.m11 import MainlinePoolAdmissionResult, PoolLifecycleStudyResult
    for _module, _schema, _kind, _type, _digest in (
            ("M09", "M09-DIGEST-v1", "E1_SINGLE_CYCLE", SingleMainlineCycleResult, m09_digest),
            ("M09", "M09-DIGEST-v1", "E3_FADE_R1", FadeR1StructuralResult, m09_digest),
            ("M09", "M09-DIGEST-v1", "E4_FADE_R2", FadeR2SentimentResult, m09_digest),
            ("M10", "M10-DIGEST-v1", "E1_PRE_CYCLE_ROLE_FACTS", PreCycleRoleFactsResult, m10_digest),
            ("M11", "M11-DIGEST-v1", "E1_MAINLINE_POOL_ADMISSION", MainlinePoolAdmissionResult, m11_digest),
            ("M11", "M11-DIGEST-v1", "E3_POOL_LIFECYCLE_STUDY", PoolLifecycleStudyResult, m11_digest)):
        registry._register(_module, _schema,
                           _Stage2Verifier(_module, _type, _digest,
                                           _stage5b_attribution(_module, _kind)),
                           artifact_kind=_kind)
    registry._register(
        "M02", M02_DIGEST_SCHEMA,
        _Stage2Verifier("M02", MarketEnvironmentComposite, m02_digest,
                        _m02_attribution_problems),
        artifact_kind=M02_KIND)
    registry._register(
        "M02", M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION,
        _Stage2Verifier("M02", EquityDailyAnchorSnapshot,
                        compute_equity_anchor_content_digest,
                        _m02_equity_anchor_attribution_problems),
        artifact_kind=M02_EQUITY_ANCHOR_ARTIFACT_KIND)
    m04_types = {
        "SUBJECT_MEMBERSHIP_COVERAGE_MANIFEST": SubjectMembershipCoverageManifest,
        "OFFICIAL_ROOT_FUNDING_SCOPE": OfficialRootFundingScope,
        "JYHF_EVENT_EVIDENCE": JyhfEventEvidenceArtifact,
        "JIUYAN_EVENT_EVIDENCE": JiuyanEventEvidenceArtifact,
        "JIUYAN_INDUSTRY_LOGIC_EVIDENCE": JiuyanIndustryLogicEvidenceArtifact,
    }
    if tuple(m04_types) != M04_KINDS:
        raise RuntimeError("M04 精确注册表与 CANONICAL_ARTIFACT_ORDER 不符")
    for kind, payload_type in m04_types.items():
        registry._register(
            "M04", M04_DIGEST_SCHEMA,
            _Stage2Verifier("M04", payload_type, m04_digest,
                            _m04_attribution_problems),
            artifact_kind=kind)
    registry._register(
        "M06", M06_DIGEST_SCHEMA,
        _Stage2Verifier("M06", IndustryLogicEvaluationResult, m06_digest,
                        _m06_formal_attribution_problems),
        artifact_kind=M06_ARTIFACT_KIND)
    registry._register(
        "M06", M06_RESEARCH_DIGEST_SCHEMA_VERSION,
        _Stage2Verifier("M06", IndustryLogicResearchEvaluation,
                        compute_research_content_digest,
                        _m06_research_attribution_problems),
        artifact_kind=M06_RESEARCH_ARTIFACT_KIND)
    # M07 引擎 verifier 的 route_key 字段序为 (module, kind, schema)；
    # M12 registry 固定为 (module, schema, kind)，此处显式按 registry 序注册。
    registry._register("M07", M07_DIGEST_SCHEMA, M07DigestVerifier(),
                       artifact_kind=ARTIFACT_KIND_M07)
    from runtime.e2e_stage4_registry import (
        CW_ARTIFACT_KIND, CW_DIGEST_SCHEMA_VERSION, WR_ARTIFACT_KIND,
        WR_DIGEST_SCHEMA_VERSION, WR_MAX_FINAL_HTML_BYTES)
    registry._register("M14", CW_DIGEST_SCHEMA_VERSION,
                       _M14ResultSetVerifier(), artifact_kind=CW_ARTIFACT_KIND)
    registry._register(
        "M13", WR_DIGEST_SCHEMA_VERSION,
        _M13DraftVerifier(max_html_bytes=WR_MAX_FINAL_HTML_BYTES),
        artifact_kind=WR_ARTIFACT_KIND)
    return registry._freeze()


# ---------------------------------------------------------------------------
# 纯分类器：保存 15 态
# ---------------------------------------------------------------------------


def classify_save_precondition(attempted: bool, request_ok: bool | None = None,
                               auth_ok: bool | None = None,
                               integrity_ok: bool | None = None) -> str:
    if not attempted:
        return "SA0"
    if request_ok is False:
        return "SA1"
    if auth_ok is False:
        return "SA2"
    if integrity_ok is False:
        return "SA1"
    return "SA3"


def not_attempted_outer(artifact_status: ArtifactStatus,
                        digest_publish_eligibility: PublishEligibility
                        ) -> tuple[SaveHandoverReceipt, PublishEligibility, ArtifactStatus]:
    """SA0 外层：WITHHELD 保持，其余 NOT_PUBLISHED；job=artifact_status。"""
    pub = (PublishEligibility.WITHHELD
           if digest_publish_eligibility is PublishEligibility.WITHHELD
           else PublishEligibility.NOT_PUBLISHED)
    return (SaveHandoverReceipt(SaveStatus.NOT_ATTEMPTED, None, None),
            pub, artifact_status)


def classify_receipt(receipt: SaveHandoverReceipt | None, verified_digest: str) -> str:
    """RC1: SAVED/ref/digest plus F-04 aware-UTC persisted_at; RC2 complement."""
    if (receipt is not None and receipt.save_status is SaveStatus.SAVED
            and not is_blank(receipt.pinned_version_ref)
            and receipt.echoed_content_digest == verified_digest
            and not is_blank(receipt.echoed_content_digest)
            and is_aware(receipt.persisted_at)
            and receipt.persisted_at.utcoffset() == timedelta(0)):
        return "RC1"
    return "RC2"


def apply_save_receipt_outer(receipt: SaveHandoverReceipt | None, verified_digest: str,
                             artifact_status: ArtifactStatus,
                             digest_publish_eligibility: PublishEligibility,
                             error_code: str = M12_STORE_IO_OR_TX_FAILED
                             ) -> tuple[SaveHandoverReceipt, PublishEligibility, ArtifactStatus]:
    if classify_receipt(receipt, verified_digest) == "RC1":
        assert receipt is not None
        return receipt, digest_publish_eligibility, artifact_status
    diagnostics = list(receipt.diagnostics) if receipt is not None else []
    if receipt is not None and receipt.echoed_content_digest is not None:
        diagnostics.append(_diag(error_code,
                                 f"原始错配摘要 {receipt.echoed_content_digest}（取证）",
                                 "echoed_content_digest"))
    normalized = SaveHandoverReceipt(
        SaveStatus.SAVE_FAILED, None, None, False,
        (receipt.error_code if receipt is not None and receipt.error_code else error_code),
        tuple(diagnostics))
    return normalized, PublishEligibility.NOT_PUBLISHED, ArtifactStatus.FAILED


def classify_save_store(h_store: str, k_ver: str, r_check: str, *,
                        pinned_ref: str | None = None, verified_digest: str = "",
                        diagnostics: tuple[Diagnostic, ...] = (),
                        persisted_at: datetime | None = None) -> SaveHandoverReceipt:
    """S-B 12 格：HS2 全故障；KV3 冲突优先于回执；RC2 拒认且摘要恒 None。"""
    if h_store == "HS2":
        return SaveHandoverReceipt(SaveStatus.SAVE_FAILED, None, None, False,
                                    M12_STORE_IO_OR_TX_FAILED, diagnostics)
    if k_ver == "KV3":
        return SaveHandoverReceipt(SaveStatus.SAVE_FAILED, None, None, False,
                                    M12_VERSION_CONFLICT, diagnostics)
    if r_check == "RC2":
        return SaveHandoverReceipt(SaveStatus.SAVE_FAILED, None, None, False,
                                    M12_STORE_IO_OR_TX_FAILED, diagnostics)
    return SaveHandoverReceipt(SaveStatus.SAVED, pinned_ref, verified_digest,
                                k_ver == "KV2", None, diagnostics,
                                persisted_at=persisted_at)


def allocate_pinned_version_ref(asset_category: str, producer_module: str,
                                artifact_kind: str, natural_version_key: str) -> str:
    parts = [quote(str(x), safe="") for x in
             (asset_category, producer_module, artifact_kind, natural_version_key)]
    return "m12:" + ":".join(parts)


# ---------------------------------------------------------------------------
# 纯分类器：固定读 10 态
# ---------------------------------------------------------------------------


def _missing_row_fields(row: dict) -> list[str]:
    missing = [f for f in REQUIRED_ASSET_ROW_FIELDS if row.get(f) is None]
    if row.get("cutoff_at") is not None and not is_aware(row["cutoff_at"]):
        missing.append("cutoff_at(naive)")
    if row.get("persisted_at") is not None and not is_aware(row["persisted_at"]):
        missing.append("persisted_at(naive)")
    if row.get("target_scope_key") is not None and is_blank(row["target_scope_key"]):
        missing.append("target_scope_key(blank)")
    payload = row.get("payload")
    if payload is not None and hasattr(payload, "has_internal_scope_conflict") \
            and type(getattr(payload, "has_internal_scope_conflict")) is not bool:
        missing.append("has_internal_scope_conflict")
    if row.get("producer_module") == "M07" and (
            payload is None or not hasattr(payload, "has_internal_scope_conflict")):
        missing.append("has_internal_scope_conflict")
    if payload is not None and hasattr(payload, "has_coexisting_not_evaluable") \
            and getattr(payload, "has_coexisting_not_evaluable") is None:
        missing.append("has_coexisting_not_evaluable")
    # T07: 适用载荷的 RC-08a 权威引用零默认。M09 E1 无顶层同名字段,
    # 权威引用在嵌套 evidence_layer.m10_pre_pinned_version_ref, 普通
    # 固定读口即查、缺失/None/空白阻断; 带顶层字段的载荷同查。
    if _is_e1_row(row):
        # 行权威定适用域后, 载荷 entry_kind 须一致 (缺失/篡改即阻断)
        if _value(getattr(payload, "entry_kind", None)) != "E1_SINGLE_CYCLE":
            missing.append("entry_kind")
        layer = getattr(payload, "evidence_layer", None)
        if is_blank(getattr(layer, "m10_pre_pinned_version_ref", None)):
            missing.append("consumed_rc08a_pinned_version_ref")
    # 顶层同名字段若存在也同查, 不与嵌套检查互斥
    for field_name in ("consumed_rc08a_pinned_version_ref",
                       "m10_pre_pinned_version_ref"):
        if payload is not None and hasattr(payload, field_name) \
                and is_blank(getattr(payload, field_name)) \
                and field_name not in missing:
            missing.append(field_name)
    return missing


def determine_pinned_r_int(req: PinnedAssetReadRequest, row: dict | None
                           ) -> tuple[str, str | None, tuple[Diagnostic, ...]]:
    if row is None:
        return "RI2", M12_ASSET_NOT_FOUND, (_diag(
            M12_ASSET_NOT_FOUND, "pinned_version_ref 不存在，零退化 latest",
            "pinned_version_ref"),)
    expected = {
        "asset_category": req.expected_asset_category.value,
        "authority_class": req.expected_authority_class.value,
        "producer_module": req.expected_producer_module,
        "artifact_kind": req.expected_artifact_kind,
        "plan_id": req.expected_plan_id, "plan_version": req.expected_plan_version,
        "pinned_version_ref": req.pinned_version_ref,
    }
    mismatched = [k for k, v in expected.items()
                  if row.get(k) is not None and row.get(k) != v]
    if req.expected_asset_category is AssetCategory.APPLICATION_WORKSHOP:
        mismatched += [k for k in ("plan_id", "plan_version")
                       if row.get(k) is None and k not in mismatched]
        # CW 方案缺失无法精确匹配，按不匹配拒识（零跨类别泄露）
        if row.get("asset_category") != req.expected_asset_category.value:
            mismatched = mismatched or ["asset_category"]
    if mismatched:
        return "RI2", M12_ASSET_CLASS_OR_PLAN_MISMATCH, (_diag(
            M12_ASSET_CLASS_OR_PLAN_MISMATCH, f"类别/方案/归属不匹配 {mismatched}"),)
    missing = _missing_row_fields(row)
    if missing:
        return "RI3", M12_MISSING_REQUIRED_AUTH_META, tuple(
            _diag(M12_MISSING_REQUIRED_AUTH_META, f"缺必备权威字段 {f}", f) for f in missing)
    return "RI1", None, ()


def _descriptor_from_row(row: dict) -> AssetDescriptor:
    return AssetDescriptor(
        asset_category=AssetCategory(row["asset_category"]),
        authority_class=AuthorityClass(row["authority_class"]),
        write_port=WritePortKind(row["write_port"]),
        producer_module=row["producer_module"], artifact_kind=row["artifact_kind"],
        natural_version_key=row["natural_version_key"],
        pinned_version_ref=row["pinned_version_ref"], subject_ref=row["subject_ref"],
        trade_date=row["trade_date"], cutoff_at=row["cutoff_at"],
        read_semantics=row["read_semantics"], contract_version=row["contract_version"],
        rule_version=row["rule_version"], digest_schema_version=row["digest_schema_version"],
        content_digest=row["content_digest"],
        artifact_status=ArtifactStatus(row["artifact_status"]),
        digest_publish_eligibility=PublishEligibility(row["digest_publish_eligibility"]),
        persisted_at=row["persisted_at"], scope_version=row.get("scope_version"),
        parent_version_ref=row.get("parent_version_ref"), plan_id=row.get("plan_id"),
        plan_version=row.get("plan_version"), scope_tag=row.get("scope_tag"),
        upstream_pinned_refs=tuple(row.get("upstream_pinned_refs") or ()),
        evidence_refs=tuple(row.get("evidence_refs") or ()),
        limitations_and_open_disclosures=tuple(
            row.get("limitations_and_open_disclosures") or ()),
        target_scope_key=row["target_scope_key"],
    )


def project_pinned_read(req: PinnedAssetReadRequest, h_store: str, r_int: str,
                        row: dict | None = None, code: str | None = None,
                        diagnostics: tuple[Diagnostic, ...] = ()) -> PinnedAssetReadResult:
    if h_store == "HS2" or r_int == "RI4":
        diags = diagnostics or (_diag(M12_STORE_IO_OR_TX_FAILED, "存储故障/记录损坏"),)
        return PinnedAssetReadResult(ArtifactStatus.FAILED, None, None, None, None,
                                     None, None, diags)
    if r_int in ("RI2", "RI3"):
        diags = diagnostics or (_diag(code or M12_ASSET_NOT_FOUND, r_int),)
        return PinnedAssetReadResult(ArtifactStatus.BLOCKED, None, None, None, None,
                                     None, None, diags)
    assert row is not None
    return PinnedAssetReadResult(
        ArtifactStatus.COMPLETE, SaveStatus(row["save_status"]), row["pinned_version_ref"],
        PublishEligibility(row["publish_eligibility"]),
        ArtifactStatus(row["artifact_status"]), _descriptor_from_row(row),
        row["payload"], diagnostics)


# ---------------------------------------------------------------------------
# 纯分类器：截面 14 态
# ---------------------------------------------------------------------------


def _aware_moment(value: Any) -> datetime | None:
    """aware datetime 原样; 带时区 ISO 字符串 (JSONB 记录形状) 解析; 余 None。"""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    return value if is_aware(value) else None


POOL_DOMAINS = frozenset({SnapshotDomain.ACTIVE_POOL_T_MINUS_1,
                          SnapshotDomain.OBSERVATION_POOL_T_MINUS_1})
QUALIFICATION_KEY_FIELDS = ("stock_id", "domain_type", "domain_id", "path_id")


def determine_snapshot_truth(req: FormalHistorySnapshotRequest, row: dict | None
                             ) -> tuple[str, str | None, tuple, tuple[Diagnostic, ...]]:
    def st5(code, message):
        return "ST5", code, (), (_diag(code, message),)

    if row is None:
        return st5(M12_RS05_SNAPSHOT_NOT_FOUND, "snapshot_version 不存在")
    if (row.get("snapshot_version") != req.snapshot_version
            or row.get("snapshot_domain") != req.snapshot_domain.value
            or row.get("trade_date") != req.trade_date):
        return st5(M12_RS05_SNAPSHOT_NOT_FOUND, "版本/域/日期回显错配")
    from engines.support_engine.stage4_identity import (
        is_registered_rs05_snapshot_version,
    )
    if (row.get("snapshot_domain") == ANCHOR_DOMAIN
            and is_registered_rs05_snapshot_version(
                row.get("snapshot_version"), req.trade_date)):
        # Closed section 6.5.1 branch (legacy 12-03 + registered daily pinned
        # internal anchor).  Identity命中后只走这里；违例整批 ST5/零透传，绝不
        # 回落 CMD 分支让伪造 CMD 形绕过。
        if req.expected_as_of_basis is not None and row.get("snapshot_as_of_basis") != req.expected_as_of_basis:
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT, "internal anchor basis expectation mismatch")
        if row.get("snapshot_version") == ANCHOR_SNAPSHOT_VERSION:
            violation = validate_internal_anchor_row(row)
        else:
            expected_cutoff = datetime(
                req.trade_date.year, req.trade_date.month, req.trade_date.day,
                23, 59, 59, tzinfo=timezone(timedelta(hours=8)))
            violation = validate_internal_anchor_row(
                row,
                expected_trade_date=req.trade_date,
                expected_cutoff_at=expected_cutoff,
                expected_snapshot_version=row.get("snapshot_version"),
            )
        if violation is not None:
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
                       f"RS05 internal anchor closed predicate violation: {violation}")
        filtered = tuple(row["records"])
        for field, wanted in (("mainline_id", req.mainline_id_filter),
                              ("root_id", req.root_id_filter), ("domain", req.domain_filter)):
            if wanted is not None:
                filtered = tuple(r for r in filtered if r.get(field) == wanted)
        return "ST1", None, filtered, ()
    if row.get("seed_provenance") == SEED_PROVENANCE_R_A3_20261204:  # OPEN-M12-02 关闭前恒阻断，无开关
        return ("ST4", M12_SEED_UNVERIFIED_OR_UNAPPROVED, (),
                (_diag(M12_SEED_UNVERIFIED_OR_UNAPPROVED, "R-a3 种子未核证/未授权"),))
    basis = row.get("snapshot_as_of_basis")
    if is_blank(basis) or row.get("coverage_status") not in ("VERIFIED", "UNKNOWN"):
        return st5(M12_MISSING_REQUIRED_AUTH_META, "缺 snapshot_as_of_basis/coverage_status")
    if row.get("cutoff_at") is not None and not is_aware(row["cutoff_at"]):
        return st5(M12_MISSING_REQUIRED_AUTH_META, "cutoff_at naive")
    fixed = EXPECTED_BASIS_BY_DOMAIN.get(req.snapshot_domain)
    if (fixed is not None and basis != fixed) or (
            req.expected_as_of_basis is not None and basis != req.expected_as_of_basis):
        return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT, "as_of_basis 与域/期望不符")
    if req.snapshot_domain in T_MINUS_1_DOMAINS:
        contains = row.get("contains_same_day_t_cmd_changes")
        if type(contains) is not bool:
            return st5(M12_MISSING_REQUIRED_AUTH_META,
                       "contains_same_day_t_cmd_changes 缺失/非 bool")
        if contains is True:
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT, "T 日 CMD 污染 T-1 截面")
    records = tuple(row.get("records") or ())
    # T07: 隔离候选 is_confirmed 同样零默认 (缺失/None/非 bool 阻断)
    for candidate in tuple(row.get("isolated_unconfirmed_candidates") or ()):
        if not isinstance(candidate, dict) \
                or type(candidate.get("is_confirmed")) is not bool:
            return st5(M12_MISSING_REQUIRED_AUTH_META,
                       "isolated_unconfirmed_candidates 缺 is_confirmed")
    leaders: dict[Any, int] = {}
    for record in records:
        if not isinstance(record, dict) or record.get("record_source") is None \
                or record.get("is_cmd_effective") is None:
            return st5(M12_MISSING_REQUIRED_AUTH_META,
                       "正式记录缺 record_source/is_cmd_effective")
        if type(record.get("is_confirmed")) is not bool:
            return st5(M12_MISSING_REQUIRED_AUTH_META, "正式记录缺 is_confirmed")
        if record["record_source"] in FORBIDDEN_FORMAL_RECORD_SOURCES:
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
                       f"非法来源 {record['record_source']} 冒充正式记录")
        if record["is_cmd_effective"] is not True or record["is_confirmed"] is not True:
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT, "未 CMD 生效记录冒充正式状态")
        # T10: is_cmd_effective=True 不豁免 cmd_applied_at 时点核验
        applied = _aware_moment(record.get("cmd_applied_at"))
        if applied is None:
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
                       "cmd_applied_at 缺失/None/naive/不可解析, 不得判正式生效")
        bounds = [b for b in (row.get("cutoff_at"), req.context.cutoff_at)
                  if is_aware(b)]
        if any(applied > b for b in bounds) or (
                req.snapshot_domain in T_MINUS_1_DOMAINS
                and applied.astimezone(TRADE_DATE_TZ).date() >= req.trade_date):
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
                       "cmd_applied_at 时点不合截面边界")
        if record.get("role_kind") == "FORMAL_LEADER":
            key = record.get("mainline_id")
            leaders[key] = leaders.get(key, 0) + 1
            if leaders[key] >= 2:
                return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
                           "AP-R13 同主线 >=2 正式龙头")
    if req.snapshot_domain in POOL_DOMAINS and records:
        # T14: QualificationKey 复合键去重唯一
        seen: dict[tuple, dict] = {}
        unique = []
        for record in records:
            key = tuple(record.get(f) for f in QUALIFICATION_KEY_FIELDS)
            if any(is_blank(v) for v in key):
                return st5(M12_MISSING_REQUIRED_AUTH_META,
                           f"池记录缺 QualificationKey 字段 {QUALIFICATION_KEY_FIELDS}")
            if key in seen:
                if seen[key] != record:
                    return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
                               f"QualificationKey {key} 重复冲突")
                continue  # 全等重复去重
            seen[key] = record
            unique.append(record)
        records = tuple(unique)
    # T13/ST2 (三审 H3): 合法空只认持久化权威字段; 非空冲突/缺失先于
    # coverage UNKNOWN, 不被提前返回遮蔽
    legal_empty = row.get("is_verified_legal_empty")
    if records:
        if legal_empty is True:
            return st5(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT,
                       "非空截面 is_verified_legal_empty=True 冲突")
        if type(legal_empty) is not bool:
            return st5(M12_MISSING_REQUIRED_AUTH_META,
                       "缺 is_verified_legal_empty/非 bool")
        if row["coverage_status"] == "UNKNOWN":
            return ("ST3", M12_RS05_COVERAGE_UNKNOWN, (),
                    (_diag(M12_RS05_COVERAGE_UNKNOWN, "版本存在且合法，覆盖不可证"),))
    else:
        if legal_empty is not True:
            note = ("IDENTITY_UNKNOWN: 先验身份不可证"
                    if req.snapshot_domain is SnapshotDomain.PRIOR_ROLE_T_MINUS_1
                    else "空截面未经核验合法空")
            return ("ST3", M12_RS05_COVERAGE_UNKNOWN, (),
                    (_diag(M12_RS05_COVERAGE_UNKNOWN,
                           f"{note} (is_verified_legal_empty={legal_empty!r})"),))
        if row["coverage_status"] == "UNKNOWN":
            return ("ST3", M12_RS05_COVERAGE_UNKNOWN, (),
                    (_diag(M12_RS05_COVERAGE_UNKNOWN,
                           "合法空 True 但覆盖不可证, 不升 ST2"),))
        return "ST2", None, (), ()
    filtered = records
    for field, wanted in (("mainline_id", req.mainline_id_filter),
                          ("root_id", req.root_id_filter), ("domain", req.domain_filter)):
        if wanted is not None:
            filtered = tuple(r for r in filtered if r.get(field) == wanted)
    return "ST1", None, filtered, ()


def _determine_snapshot_truth_configured(
        req: FormalHistorySnapshotRequest, row: dict | None,
        schema: Any, seed_package_audit: Any = None, dbname: Any = None
        ) -> tuple[str, str | None, tuple, tuple[Diagnostic, ...]]:
    """Snapshot truth with the stage-5a legal-empty narrow branch.

    ``determine_snapshot_truth`` keeps its frozen (req, row) signature;
    schema binding must come from service configuration (Mira #15
    7694194962 item 7), never from an in-row self-report, so the service
    passes its repository schema here.  Identity hit on the authorised
    legal-empty domain+version takes only this branch: every approved
    key exact (runtime.e2e_stage5a_m11.validate_legal_empty_row),
    isolated schema only, principal M11 only, no filters, no snapshot
    digest literal (the approved row carries none).  Any violation --
    including the same literals in public or any other schema -- is
    ST5 with zero carry-over, never a fall-through to the CMD branch.
    """
    from runtime.e2e_stage5a_m11 import (
        LEGAL_EMPTY_DOMAIN, LEGAL_EMPTY_VERSION, validate_legal_empty_row)
    if (row is not None
            and row.get("snapshot_domain") == LEGAL_EMPTY_DOMAIN
            and row.get("snapshot_version") == LEGAL_EMPTY_VERSION
            and req.snapshot_domain.value == LEGAL_EMPTY_DOMAIN
            and req.snapshot_version == LEGAL_EMPTY_VERSION):
        def st5(message):
            return ("ST5", M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT, (),
                    (_diag(M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT, message),))
        if row.get("trade_date") != req.trade_date:
            return st5("stage5a legal-empty trade_date echo mismatch")
        if (req.mainline_id_filter, req.root_id_filter,
                req.domain_filter) != (None, None, None):
            return st5("stage5a legal-empty branch accepts no filters")
        if (req.expected_as_of_basis is not None
                and row.get("snapshot_as_of_basis") != req.expected_as_of_basis):
            return st5("stage5a legal-empty basis expectation mismatch")
        if row.get("content_digest") is not None:
            return st5("stage5a legal-empty row carries an unapproved digest")
        principal = req.context.verified_caller_principal
        violation = validate_legal_empty_row(
            row, schema=schema if isinstance(schema, str) else "",
            principal_id=principal.principal_id if principal else "")
        if violation is not None:
            return st5("stage5a legal-empty closed predicate violation: "
                       f"{violation}")
        return "ST2", None, (), ()
    seed_spec = _seed_spec_for(req.snapshot_domain.value, req.snapshot_version)
    if seed_spec is not None:
        # Stage-5b closed seed branch (#15 7723231357/7723304990; D3/D9
        # candidate shape in rs05_stage5b_seed, not claimed approved).
        # A domain+version identity hit takes only this branch: missing
        # row, echo/date/cutoff/filter/basis/schema/principal/audit/
        # digest/record-shape violations are all ST5 with zero
        # carry-over, never a fall-through to the CMD branch and never
        # a schema-prefix relaxation.  Rows outside the set that carry
        # seed provenance still reach the generic classifier's ST4.
        def seed_st5(message, code=M12_RS05_BOUNDARY_POLLUTION_OR_CONFLICT):
            return ("ST5", code, (), (_diag(code, message),))
        if row is None:
            return seed_st5("stage5b seed snapshot does not exist",
                            M12_RS05_SNAPSHOT_NOT_FOUND)
        if (row.get("snapshot_domain") != seed_spec.domain
                or row.get("snapshot_version") != seed_spec.version
                or row.get("trade_date") != req.trade_date
                or req.trade_date != _SEED_TARGET_DATE
                or req.context.trade_date != _SEED_TARGET_DATE
                or req.context.cutoff_at != _SEED_REQUEST_CUTOFF_AT):
            return seed_st5("stage5b seed echo/target-date/request-cutoff mismatch")
        if (req.mainline_id_filter, req.root_id_filter,
                req.domain_filter) != (None, None, None):
            return seed_st5("stage5b seed branch accepts no filters")
        if (req.expected_as_of_basis is not None
                and req.expected_as_of_basis != seed_spec.basis):
            return seed_st5("stage5b seed basis expectation mismatch")
        if not _seed_repository_target_allowed(schema, dbname):
            return seed_st5("stage5b seed literals outside the formal "
                            "schema/database environment")
        evidence, violation = _seed_audit_evidence(
            seed_package_audit, seed_spec.domain)
        if violation is not None:
            return seed_st5(f"stage5b seed {violation}")
        if (seed_package_audit["domains"][seed_spec.domain]["content_digest"]
                != row.get("content_digest")):
            return seed_st5("stage5b seed row digest != package audit digest")
        principal = req.context.verified_caller_principal
        violation = _validate_seed_row(
            row, evidence, schema=schema,
            principal_id=principal.principal_id if principal else "")
        if violation is not None:
            return seed_st5(f"stage5b seed closed predicate violation: {violation}")
        if seed_spec.domain == "FORMAL_FADE_CMD":
            # Exact UNKNOWN, empty but never legal-empty.
            return ("ST3", M12_RS05_COVERAGE_UNKNOWN, (),
                    (_diag(M12_RS05_COVERAGE_UNKNOWN,
                           "stage5b formal fade coverage UNKNOWN; "
                           "no CMD evidence, not legal-empty"),))
        return "ST1", None, tuple(row["records"]), ()
    return determine_snapshot_truth(req, row)


def project_snapshot(req: FormalHistorySnapshotRequest, h_store: str, s_truth: str,
                     row: dict | None = None, records: tuple = (),
                     code: str | None = None,
                     diagnostics: tuple[Diagnostic, ...] = ()
                     ) -> FormalHistorySnapshotEnvelope:
    base = dict(snapshot_domain=req.snapshot_domain, trade_date=req.trade_date,
                read_semantics="CURRENT_READ")
    if h_store == "HS2" or s_truth == "ST6":
        return FormalHistorySnapshotEnvelope(
            ArtifactStatus.FAILED, echoed_snapshot_version=None, cutoff_at=None,
            snapshot_as_of_basis=None, contains_same_day_t_cmd_changes=None,
            is_verified_legal_empty=None,
            diagnostics=diagnostics or (_diag(M12_STORE_IO_OR_TX_FAILED, "存储故障/损坏"),),
            **base)
    if s_truth in ("ST4", "ST5"):
        return FormalHistorySnapshotEnvelope(
            ArtifactStatus.BLOCKED, echoed_snapshot_version=None, cutoff_at=None,
            snapshot_as_of_basis=None, contains_same_day_t_cmd_changes=None,
            is_verified_legal_empty=None,
            diagnostics=diagnostics or (_diag(code or M12_RS05_SNAPSHOT_NOT_FOUND, s_truth),),
            **base)
    assert row is not None
    common = dict(echoed_snapshot_version=row["snapshot_version"],
                  cutoff_at=row.get("cutoff_at"),
                  snapshot_as_of_basis=row.get("snapshot_as_of_basis"),
                  contains_same_day_t_cmd_changes=row.get("contains_same_day_t_cmd_changes"),
                  seed_provenance=row.get("seed_provenance"),
                  diagnostics=diagnostics,
                  coverage_items=tuple(row.get("coverage_items") or ()),
                  **base)
    if s_truth == "ST3":
        return FormalHistorySnapshotEnvelope(ArtifactStatus.UNKNOWN,
                                             is_verified_legal_empty=None, **common)
    if s_truth == "ST_PARTIAL":
        return FormalHistorySnapshotEnvelope(
            ArtifactStatus.PARTIAL, is_verified_legal_empty=None,
            records=tuple(records), empty_kind=None,
            isolated_unconfirmed_candidates=tuple(row.get("isolated_unconfirmed_candidates") or ()),
            candidate_channel_status=row.get("candidate_channel_status"), **common)
    empty_kind = (SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY if s_truth == "ST2"
                  else SnapshotEmptyKind.NON_EMPTY if records
                  else SnapshotEmptyKind.FILTERED_EMPTY_NOT_LEGAL_EMPTY)
    return FormalHistorySnapshotEnvelope(
        ArtifactStatus.COMPLETE, is_verified_legal_empty=(s_truth == "ST2"),
        records=tuple(records), empty_kind=empty_kind,
        isolated_unconfirmed_candidates=tuple(row.get("isolated_unconfirmed_candidates") or ()),
        candidate_channel_status=row.get("candidate_channel_status"), **common)


# ---------------------------------------------------------------------------
# 纯分类器：E1 序列 18 态
# ---------------------------------------------------------------------------


def classify_e1_record(artifact_status: str, publish_eligibility: str) -> HistoryDayRecordClass:
    if (artifact_status in ("COMPLETE", "PARTIAL")
            and publish_eligibility in ("PUBLISHABLE", "PUBLISHABLE_WITH_LIMITS")):
        return HistoryDayRecordClass.ELIGIBLE_VALID_E1
    return HistoryDayRecordClass.GAP_SAVED_NON_EFFECTIVE_AUDIT


def e1_slice_from_row(row: dict, mainline_id: str) -> HistoricalE1DaySlice:
    return HistoricalE1DaySlice(
        trade_date=row["trade_date"],
        record_class=classify_e1_record(row["artifact_status"], row["publish_eligibility"]),
        mainline_id=mainline_id, read_semantics=row["read_semantics"],
        pinned_version_ref=row["pinned_version_ref"],
        save_status=SaveStatus(row["save_status"]),
        artifact_status=ArtifactStatus(row["artifact_status"]),
        publish_eligibility=PublishEligibility(row["publish_eligibility"]),
        cutoff_at=row["cutoff_at"])


def gap_slice(d: date) -> HistoricalE1DaySlice:
    return HistoricalE1DaySlice(d, HistoryDayRecordClass.GAP_NO_RECORD,
                                None, None, None, None, None, None, None)


def project_e1_series(req: HistoricalE1SeriesReadRequest, h_store: str, mode: str,
                      s_int: str, slices: tuple = (), conflict_dates: tuple = (),
                      code: str | None = None,
                      diagnostics: tuple[Diagnostic, ...] = ()) -> HistoricalE1SeriesEnvelope:
    select = (HistorySeriesSelectMode.EXPLICIT_PINNED_MAP if mode == "SM1"
              else HistorySeriesSelectMode.EFFECTIVE_VERSION_RULE)
    base = dict(select_mode=select, mainline_id=req.mainline_id,
                window_start_date=req.window_start_date, window_end_date=req.window_end_date,
                read_semantics="CURRENT_READ")
    if h_store == "HS2":
        return HistoricalE1SeriesEnvelope(
            ArtifactStatus.FAILED, diagnostics=diagnostics or
            (_diag(M12_STORE_IO_OR_TX_FAILED, "存储故障（与历史 FAILED 审计物理分离）"),), **base)
    if s_int == "SI1":
        return HistoricalE1SeriesEnvelope(ArtifactStatus.COMPLETE, slices=tuple(slices),
                                          diagnostics=diagnostics, **base)
    if s_int == "SI2" and mode == "SM2":
        return HistoricalE1SeriesEnvelope(
            ArtifactStatus.UNKNOWN, slices=tuple(slices), effective_version_conflict=True,
            effective_version_conflict_dates=tuple(conflict_dates),
            diagnostics=diagnostics or (_diag(
                M12_E1_SERIES_SAME_DAY_MULTI_VERSION_CONFLICT, "同日多版，OPEN-M12-06 未冻结"),),
            **base)
    if s_int == "SI4":
        return HistoricalE1SeriesEnvelope(
            ArtifactStatus.UNKNOWN, slices=tuple(slices),
            diagnostics=diagnostics or (_diag(M12_RS05_COVERAGE_UNKNOWN, "窗口覆盖不可证"),),
            **base)
    return HistoricalE1SeriesEnvelope(
        ArtifactStatus.BLOCKED,
        diagnostics=diagnostics or (_diag(code or M12_E1_SERIES_EXPLICIT_REF_INVALID, s_int),),
        **base)


def _e1_mainline(row: dict) -> str | None:
    payload = row.get("payload")
    mainline = getattr(payload, "mainline_id", None)
    if mainline:
        return mainline
    subject = row.get("subject_ref") or ""
    return subject.split(":", 1)[1] if subject.startswith("mainline:") else subject or None


def _is_e1_row(row: dict) -> bool:
    # 三审 H1: 适用域只认行权威, 载荷 entry_kind 缺失/篡改不得绕过
    kind = row.get("artifact_kind")
    return (row.get("producer_module") == "M09"
            and isinstance(kind, str) and "E1_SINGLE_CYCLE" in kind)


# ---------------------------------------------------------------------------
# 纯分类器：PA 24 格+守卫、48 格交接、RS05 8 格、聚合 25 格
# ---------------------------------------------------------------------------

_PA4_ILLEGAL = {
    ("COMPLETE", "WITHHELD"), ("PARTIAL", "WITHHELD"), ("PARTIAL", "PUBLISHABLE"),
    ("UNKNOWN", "PUBLISHABLE"), ("NOT_EVALUABLE", "PUBLISHABLE"),
    ("NOT_EVALUABLE", "PUBLISHABLE_WITH_LIMITS"),
}


def classify_pa(artifact_status: ArtifactStatus, publish: PublishEligibility, *,
                has_internal_scope_conflict: Any,
                require_ne_flag: bool = False,
                upstream_has_coexisting_not_evaluable: Any = None) -> str:
    s, p = artifact_status.value, publish.value
    if s == "FAILED":
        return "PA1"
    if s == "BLOCKED":
        return "PA2"
    if p == "NOT_PUBLISHED":
        return "PA3"
    if ((s, p) in _PA4_ILLEGAL or type(has_internal_scope_conflict) is not bool
            or has_internal_scope_conflict is True
            or (require_ne_flag and type(upstream_has_coexisting_not_evaluable) is not bool)
            or ((s, p) == ("UNKNOWN", "PUBLISHABLE_WITH_LIMITS")
                and upstream_has_coexisting_not_evaluable is True)):
        return "PA4"
    if (s, p) == ("NOT_EVALUABLE", "WITHHELD"):
        return "PA5"
    if (s, p) == ("UNKNOWN", "PUBLISHABLE_WITH_LIMITS"):
        return "PA6"
    if (s, p) == ("UNKNOWN", "WITHHELD"):
        return "PA7"
    return "PA8"  # COMPLETE x {PUB, PWL} / PARTIAL x PWL（余格已穷尽）


def classify_r_echo(result: PinnedAssetReadResult, requested_ref: str) -> str:
    if result.read_status is ArtifactStatus.FAILED:
        return "RE1"
    if (result.read_status is ArtifactStatus.COMPLETE and result.payload_view is not None
            and result.save_status is SaveStatus.SAVED
            and not is_blank(result.pinned_version_ref)
            and result.pinned_version_ref == requested_ref):
        return "RE3"
    return "RE2"


def _causal_value(payload: Any, field_name: str) -> Any:
    if hasattr(payload, field_name):
        return getattr(payload, field_name)
    if field_name == "consumed_rc08a_pinned_version_ref":
        layer = getattr(payload, "evidence_layer", None)
        return getattr(layer, "m10_pre_pinned_version_ref", None)
    return None


def check_pinned_binding(result: PinnedAssetReadResult, binding: HandoverBindingExpectation,
                         context: ExecutionContext
                         ) -> tuple[str, tuple[str, ...], tuple[Diagnostic, ...]]:
    d = result.descriptor
    if d is None:
        return "BB2", (M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,), (
            _diag(M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH, "无 descriptor 可绑定"),)
    class_bad, bind_bad = [], []
    for name, actual, wanted in (
            ("asset_category", d.asset_category, binding.expected_asset_category),
            ("authority_class", d.authority_class, binding.expected_authority_class),
            ("producer_module", d.producer_module, binding.expected_producer_module),
            ("artifact_kind", d.artifact_kind, binding.expected_artifact_kind),
            ("plan_id", d.plan_id, binding.expected_plan_id),
            ("plan_version", d.plan_version, binding.expected_plan_version)):
        if actual != wanted:
            class_bad.append(name)
    if d.read_semantics != "CURRENT_READ":
        bind_bad.append("read_semantics")
    if binding.expected_trade_date is not None and d.trade_date != binding.expected_trade_date:
        bind_bad.append("trade_date")
    if binding.expected_subject_ref is not None and d.subject_ref != binding.expected_subject_ref:
        bind_bad.append("subject_ref")
    if binding.expected_scope_version is not None and d.scope_version != binding.expected_scope_version:
        bind_bad.append("scope_version")
    if not is_aware(d.cutoff_at) or d.cutoff_at > context.cutoff_at:
        bind_bad.append("cutoff_at")
    payload = result.payload_view
    if binding.expected_member_root_ids is not None:
        actual = getattr(payload, "member_root_ids", None)
        if actual is None or tuple(actual) != tuple(binding.expected_member_root_ids):
            bind_bad.append("member_root_ids")
    if binding.expected_entry_kind is not None and \
            _value(getattr(payload, "entry_kind", None)) != binding.expected_entry_kind:
        bind_bad.append("entry_kind")
    for causal in binding.causal_expectations:
        if _causal_value(payload, causal.field_name) != causal.expected_pinned_ref:
            bind_bad.append(causal.field_name)
    codes, diags = [], []
    if class_bad:
        codes.append(M12_ASSET_CLASS_OR_PLAN_MISMATCH)
        diags.append(_diag(codes[-1], f"类别/方案错配 {class_bad}"))
    if bind_bad:
        codes.append(M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH)
        diags.append(_diag(codes[-1], f"绑定/因果错配 {bind_bad}"))
    return ("BB2" if codes else "BB1"), tuple(codes), tuple(diags)


def adjudicate_pinned_handover(r_echo: str, b_bind: str, p_art: str, *,
                               upstream_has_coexisting_not_evaluable: Any = None,
                               principal_allows_ne_observe: bool = False,
                               consumer_allows_ne_observe: bool = False,
                               read_reason_codes: tuple[str, ...] = (),
                               binding_reason_codes: tuple[str, ...] = ()
                               ) -> tuple[DependencyHandoverVerdict, tuple[str, ...], bool]:
    V = DependencyHandoverVerdict
    if r_echo == "RE1":
        return V.HANDOVER_PROPAGATE_FAILED, read_reason_codes or (M12_STORE_IO_OR_TX_FAILED,), False
    if r_echo == "RE2":
        codes = list(dict.fromkeys([*read_reason_codes, M12_HANDOVER_ECHO_OR_SAVE_INVALID]))
        return V.HANDOVER_REJECT_BLOCKED, tuple(codes), False
    if p_art == "PA1":  # H3 上游 FAILED 优先于绑定错配
        return V.HANDOVER_PROPAGATE_FAILED, (), False
    if b_bind == "BB2":
        return (V.HANDOVER_REJECT_BLOCKED,
                binding_reason_codes or (M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,), False)
    if p_art in ("PA2", "PA3", "PA4"):
        return V.HANDOVER_REJECT_BLOCKED, (M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,), False
    if p_art == "PA5":
        return V.HANDOVER_PASS_NOT_EVALUABLE, (M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP,), True
    if p_art == "PA6":
        return V.HANDOVER_ALLOW_OBSERVE_UNKNOWN, (), False
    if p_art == "PA7":  # H8 三条件（无冲突已由 PA7 保证）
        if (type(upstream_has_coexisting_not_evaluable) is bool
                and upstream_has_coexisting_not_evaluable is True
                and principal_allows_ne_observe is True
                and consumer_allows_ne_observe is True):
            return (V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP,
                    (M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP,), True)
        return V.HANDOVER_REJECT_BLOCKED, (M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,), False
    return V.HANDOVER_ALLOW_DEFINITIVE, (), False


def check_snapshot_envelope(env: FormalHistorySnapshotEnvelope, e: Rs05SnapshotExpectation,
                            context: ExecutionContext) -> str:
    ok = (env.snapshot_domain is e.snapshot_domain
          and env.read_semantics == "CURRENT_READ"
          and not is_blank(env.echoed_snapshot_version)
          and env.echoed_snapshot_version == e.requested_snapshot_version
          and env.trade_date == e.expected_trade_date
          and (env.cutoff_at is None or (is_aware(env.cutoff_at)
                                         and env.cutoff_at <= context.cutoff_at))
          and (e.expected_as_of_basis is None
               or env.snapshot_as_of_basis == e.expected_as_of_basis)
          and (e.snapshot_domain not in T_MINUS_1_DOMAINS
               or (type(env.contains_same_day_t_cmd_changes) is bool
                   and env.contains_same_day_t_cmd_changes is False)))
    if ok and env.read_status is ArtifactStatus.COMPLETE:
        ok = (type(env.is_verified_legal_empty) is bool
              and env.empty_kind in tuple(SnapshotEmptyKind)
              and (env.empty_kind is not SnapshotEmptyKind.NON_EMPTY or bool(env.records))
              and (env.empty_kind is not SnapshotEmptyKind.VERIFIED_LEGAL_EMPTY
                   or (not env.records and env.is_verified_legal_empty is True))
              and (env.empty_kind is not SnapshotEmptyKind.FILTERED_EMPTY_NOT_LEGAL_EMPTY
                   or (not env.records and env.is_verified_legal_empty is False))
              and (e.expected_mainline_id is None or all(
                  isinstance(r, dict) and r.get("mainline_id") == e.expected_mainline_id
                  for r in env.records))
              and (e.expected_root_id_filter is None or all(
                  isinstance(r, dict) and r.get("root_id") == e.expected_root_id_filter
                  for r in env.records))
              and (e.expected_domain_filter is None or all(
                  isinstance(r, dict) and r.get("domain") == e.expected_domain_filter
                  for r in env.records)))
    if ok and env.read_status is ArtifactStatus.PARTIAL:
        ok = (env.is_verified_legal_empty is None
              and env.empty_kind is None
              and (e.expected_mainline_id is None or all(
                  isinstance(r, dict) and r.get("mainline_id") == e.expected_mainline_id
                  for r in env.records))
              and (e.expected_root_id_filter is None or all(
                  isinstance(r, dict) and r.get("root_id") == e.expected_root_id_filter
                  for r in env.records))
              and (e.expected_domain_filter is None or all(
                  isinstance(r, dict) and r.get("domain") == e.expected_domain_filter
                  for r in env.records)))
    if ok and env.read_status is ArtifactStatus.UNKNOWN:
        ok = env.records == () and env.is_verified_legal_empty is None
    return "BE1" if ok else "BE2"


def check_series_envelope(env: HistoricalE1SeriesEnvelope, e: Rs05SeriesExpectation,
                          context: ExecutionContext) -> str:
    if not (env.read_semantics == "CURRENT_READ" and env.select_mode is e.expected_select_mode
            and env.mainline_id == e.expected_mainline_id
            and env.window_start_date == e.expected_window_start_date
            and env.window_end_date == e.expected_window_end_date):
        return "BE2"
    dates = [s.trade_date for s in env.slices]
    if len(dates) != len(set(dates)) or any(
            not (e.expected_window_start_date <= d <= e.expected_window_end_date) for d in dates):
        return "BE2"
    expected = dict(e.expected_pinned_e1_refs_by_date or ())
    for s in env.slices:
        if s.record_class is not HistoryDayRecordClass.GAP_NO_RECORD:
            if not (s.mainline_id == e.expected_mainline_id
                    and s.read_semantics == "CURRENT_READ"
                    and s.save_status is SaveStatus.SAVED and is_aware(s.cutoff_at)
                    and (s.trade_date != context.trade_date or s.cutoff_at <= context.cutoff_at)):
                return "BE2"
        if expected:  # SM1：已返回请求日必非 GAP 且 ref 精确，未请求日仅 GAP
            if s.trade_date in expected:
                if (s.record_class is HistoryDayRecordClass.GAP_NO_RECORD
                        or s.pinned_version_ref != expected[s.trade_date]):
                    return "BE2"
            elif s.record_class is not HistoryDayRecordClass.GAP_NO_RECORD:
                return "BE2"
    conflict = env.effective_version_conflict_dates
    if env.read_status is ArtifactStatus.COMPLETE:
        if env.effective_version_conflict is not False or conflict != ():
            return "BE2"
        if expected and not set(expected) <= set(dates):
            return "BE2"
    elif env.read_status is ArtifactStatus.UNKNOWN:
        if type(env.effective_version_conflict) is not bool:
            return "BE2"
        consistent = ((env.effective_version_conflict and bool(conflict)
                       and len(conflict) == len(set(conflict)) and all(
                           e.expected_window_start_date <= d <= e.expected_window_end_date
                           for d in conflict))
                      or (not env.effective_version_conflict and conflict == ()))
        if not consistent:
            return "BE2"
    return "BE1"


def adjudicate_rs05_handover(read_status: ArtifactStatus, b_env: str,
                             envelope_reason_codes: tuple[str, ...] = ()
                             ) -> tuple[DependencyHandoverVerdict, tuple[str, ...]]:
    V = DependencyHandoverVerdict
    if read_status is ArtifactStatus.FAILED:
        return V.HANDOVER_PROPAGATE_FAILED, envelope_reason_codes or (M12_STORE_IO_OR_TX_FAILED,)
    if read_status is ArtifactStatus.BLOCKED:
        return V.HANDOVER_REJECT_BLOCKED, envelope_reason_codes
    if b_env == "BE2":
        return V.HANDOVER_REJECT_BLOCKED, (M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,)
    if read_status is ArtifactStatus.UNKNOWN:
        return V.HANDOVER_ALLOW_OBSERVE_UNKNOWN, envelope_reason_codes
    return V.HANDOVER_ALLOW_DEFINITIVE, ()


_ER_BY_VERDICT = {
    DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED: "ER1",
    DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED: "ER2",
    DependencyHandoverVerdict.HANDOVER_ALLOW_OBSERVE_UNKNOWN: "ER3",
    DependencyHandoverVerdict.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP: "ER3",
    DependencyHandoverVerdict.HANDOVER_PASS_NOT_EVALUABLE: "ER4",
    DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE: "ER5",
}
_EO4_MISMATCH_CODES = frozenset({M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,
                                 M12_ASSET_CLASS_OR_PLAN_MISMATCH,
                                 M12_HANDOVER_ECHO_OR_SAVE_INVALID})


def classify_optional_edge(edge: HandoverEdgeRecord) -> tuple[str, str]:
    V = DependencyHandoverVerdict
    if edge.verdict is V.HANDOVER_ALLOW_DEFINITIVE:
        return "EO1", "OPT_ALLOW_DEFINITIVE"
    if edge.verdict is V.HANDOVER_PROPAGATE_FAILED:
        return "EO5", ("OPT_PROPAGATE_READ_FAIL"
                       if edge.opt_fail_policy is OptionalEdgeFailPolicy.PROPAGATE_READ_FAIL
                       else "OPT_ISOLATED_READ_FAILED")
    if edge.verdict in (V.HANDOVER_ALLOW_OBSERVE_UNKNOWN,
                        V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP,
                        V.HANDOVER_PASS_NOT_EVALUABLE):
        return "EO3", {V.HANDOVER_ALLOW_OBSERVE_UNKNOWN: "OPT_UNKNOWN",
                       V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP: "OPT_UNKNOWN_WITH_NE_CAP",
                       V.HANDOVER_PASS_NOT_EVALUABLE: "OPT_NOT_EVALUABLE"}[edge.verdict]
    codes = set(edge.reason_codes)
    eo2a = M12_ASSET_NOT_FOUND in codes and codes <= {
        M12_ASSET_NOT_FOUND, M12_HANDOVER_ECHO_OR_SAVE_INVALID}
    eo2b = (edge.reason_codes == (M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,)
            and edge.upstream_artifact_status in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL,
                                                  ArtifactStatus.UNKNOWN,
                                                  ArtifactStatus.NOT_EVALUABLE)
            and edge.upstream_publish_eligibility is PublishEligibility.NOT_PUBLISHED)
    if eo2a or eo2b:
        return "EO2", "NOT_PROVIDED_OR_UNPUBLISHED"
    return "EO4", ("REF_REJECTED_BINDING_MISMATCH" if codes & _EO4_MISMATCH_CODES
                   else "OPT_BLOCKED_ISOLATED")


def aggregate_edges(consumer_node_id: str, required: tuple[HandoverEdgeRecord, ...],
                    optional: tuple[HandoverEdgeRecord, ...]) -> WholeNodeAggregationResult:
    """25 格：ER 全序归约 + NE 合取 + EO 多边归约（EO5 PROPAGATE 严格优先）。"""
    V = DependencyHandoverVerdict
    er = min((_ER_BY_VERDICT[e.verdict] for e in required), default="ER5")
    ne = any(e.verdict in (V.HANDOVER_PASS_NOT_EVALUABLE,
                           V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP)
             or e.coexisting_ne_present or e.upstream_has_coexisting_not_evaluable is True
             for e in required)
    verdict, caps = {
        "ER1": (V.HANDOVER_PROPAGATE_FAILED, (ArtifactStatus.FAILED, PublishEligibility.WITHHELD)),
        "ER2": (V.HANDOVER_REJECT_BLOCKED, (ArtifactStatus.BLOCKED, PublishEligibility.WITHHELD)),
        "ER3": ((V.HANDOVER_ALLOW_OBSERVE_UNKNOWN_WITH_NE_CAP if ne
                 else V.HANDOVER_ALLOW_OBSERVE_UNKNOWN),
                (ArtifactStatus.UNKNOWN, PublishEligibility.WITHHELD if ne
                 else PublishEligibility.PUBLISHABLE_WITH_LIMITS)),
        "ER4": (V.HANDOVER_PASS_NOT_EVALUABLE,
                (ArtifactStatus.NOT_EVALUABLE, PublishEligibility.WITHHELD)),
        "ER5": (V.HANDOVER_ALLOW_DEFINITIVE, (None, None)),
    }[er]
    classified = [(e, *classify_optional_edge(e)) for e in optional]
    eo = max((c[1] for c in classified), default="EO1")
    if eo == "EO5" and any(c[1] == "EO5" and c[0].opt_fail_policy
                           is OptionalEdgeFailPolicy.PROPAGATE_READ_FAIL for c in classified):
        caps = (ArtifactStatus.FAILED, PublishEligibility.WITHHELD)
    diagnostics = ((_diag(M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP,
                          "必选边原子 NE 合取封顶 WITHHELD"),)
                   if er == "ER3" and ne else ())
    return WholeNodeAggregationResult(
        consumer_node_id=consumer_node_id, whole_node_required_verdict=verdict,
        aggregated_has_coexisting_not_evaluable=ne,
        recommended_node_status_cap=caps[0], recommended_publish_cap=caps[1],
        prerequisite_edge_records=tuple(required), optional_edge_records=tuple(optional),
        optional_slot_outcomes=tuple((e.artifact_kind, outcome) for e, _, outcome in classified),
        diagnostics=diagnostics)


# ---------------------------------------------------------------------------
# M12Service
# ---------------------------------------------------------------------------


def _evidence_meta(ref) -> dict:
    return {name: (v.astimezone(timezone.utc).isoformat() if isinstance(v, datetime) else v)
            for name, v in vars(ref).items()}


def _idempotency_meta(req: ArtifactSaveRequest, verified: str) -> dict:
    return {
        "asset_category": req.asset_category.value, "authority_class": req.authority_class.value,
        "write_port": req.target_write_port.value, "producer_module": req.producer_module,
        "artifact_kind": req.artifact_kind, "natural_version_key": req.natural_version_key,
        "subject_ref": req.subject_ref, "target_scope_key": req.target_scope_key,
        "trade_date": req.trade_date.isoformat(),
        "cutoff_at": req.cutoff_at.astimezone(timezone.utc).isoformat(),
        "read_semantics": req.read_semantics, "contract_version": req.contract_version,
        "rule_version": req.rule_version, "digest_schema_version": req.digest_schema_version,
        "content_digest": verified, "artifact_status": req.artifact_status.value,
        "digest_publish_eligibility": req.digest_publish_eligibility.value,
        "scope_version": req.scope_version, "parent_version_ref": req.parent_version_ref,
        "parameter_version": req.parameter_version, "plan_id": req.plan_id,
        "plan_version": req.plan_version, "scope_tag": req.scope_tag,
        "upstream_pinned_refs": list(req.upstream_pinned_refs),
        "evidence_refs": [_evidence_meta(r) for r in req.evidence_refs],
        "limitations_and_open_disclosures": list(req.limitations_and_open_disclosures),
        "filter_rationale_refs": list(req.filter_rationale_refs),
        "pool_change_refs": list(req.pool_change_refs), "report_type": req.report_type,
        "template_version": req.template_version,
        "referenced_pinned_versions": list(req.referenced_pinned_versions),
        "approval_state": req.approval_state, "stale_flag": req.stale_flag,
        "human_confirmation_refs": list(req.human_confirmation_refs),
    }


class M12Service:
    def __init__(self, repository, *,
                 read_port_id: str = "m12-read-port-1",
                 coordinator_id: str = "m12-coordinator-1",
                 registry_max_entries: int = REGISTRY_MAX_ENTRIES,
                 registry_ttl_seconds: float = REGISTRY_TTL_SECONDS) -> None:
        # 摘要核验器/种子授权均不接受注入；登记容量与 TTL 只许调小（不可放宽）
        if type(registry_max_entries) is not int or not 1 <= registry_max_entries <= REGISTRY_MAX_ENTRIES:
            raise ValueError(f"registry_max_entries 须为 1..{REGISTRY_MAX_ENTRIES} 的 int")
        if type(registry_ttl_seconds) not in (int, float) or not 0 < registry_ttl_seconds <= REGISTRY_TTL_SECONDS:
            raise ValueError(f"registry_ttl_seconds 须为 (0, {REGISTRY_TTL_SECONDS}]")
        self._repo = repository
        self._verifiers = default_digest_verifiers()
        self._read_port_id, self._coordinator_id = read_port_id, coordinator_id
        self._registry_max_entries = registry_max_entries
        self._registry_ttl_seconds = float(registry_ttl_seconds)
        self._projections: OrderedDict[str, tuple] = OrderedDict()
        self._seed_proofs: OrderedDict[str, tuple] = OrderedDict()
        self._edges: OrderedDict[str, tuple] = OrderedDict()
        self._subject_universe_attestations: OrderedDict[str, tuple] = \
            OrderedDict()
        self._counter = itertools.count(1)
        self._audit_records: list[AuditAccessRecord] = []
        self._failed_audit_records: list[AuditAccessRecord] = []

    @property
    def read_port_id(self) -> str:
        return self._read_port_id

    @property
    def coordinator_id(self) -> str:
        return self._coordinator_id

    @property
    def audit_records(self) -> tuple[AuditAccessRecord, ...]:
        return tuple(self._audit_records)

    @property
    def failed_audit_records(self) -> tuple[AuditAccessRecord, ...]:
        """审计落库失败时进程内保留的原记录（操作已 fail-closed）。"""
        return tuple(self._failed_audit_records)

    # -- 内部：审计 / 登记 -------------------------------------------------
    def _audit(self, context, channel, target, decision, code=None,
               producer=None) -> Diagnostic | None:
        record = make_audit_record(context, channel, target, None, producer,
                                   auth_decision=decision, deny_reason_code=code)
        try:
            self._repo.append_audit(record)
        except Exception as exc:
            self._failed_audit_records.append(record)
            return _diag(M12_STORE_IO_OR_TX_FAILED,
                         f"审计落库失败 fail-closed（记录留 failed_audit_records，"
                         f"audit_id={record.audit_id}）: {exc}", "audit")
        self._audit_records.append(record)
        return None

    @staticmethod
    def _normative_code(codes=(), diagnostics=()) -> str | None:
        for code in (*codes, *(d.code for d in diagnostics)):
            if code and code != BUDGET_ALERT_DIAGNOSTIC_CODE:
                return code
        return None

    def _prune(self, registry: OrderedDict) -> None:
        now = time.monotonic()
        for key in [k for k, (issued_at, _) in registry.items()
                    if now - issued_at >= self._registry_ttl_seconds]:
            del registry[key]
        while len(registry) >= self._registry_max_entries:
            registry.popitem(last=False)

    def _live(self, registry: OrderedDict, key: str):
        entry = registry.get(key)
        if entry is None:
            return None
        issued_at, value = entry
        if time.monotonic() - issued_at >= self._registry_ttl_seconds:
            del registry[key]
            return None
        return value

    def _register_projection(self, result, context, channel, params):
        self._prune(self._projections)
        pid = f"{self._read_port_id}:proj-{next(self._counter)}"
        issued = replace(result, projection_id=pid, issued_by_read_port_id=self._read_port_id)
        p = context.verified_caller_principal
        self._projections[pid] = (time.monotonic(),
                                  (issued, p.principal_id, context.correlation_id, channel, params))
        return issued

    def _projection_identity_params(self, projection, context, channel):
        """T15f first half: registration/tamper/principal/correlation/channel.

        Returns bound params only for a genuinely trusted projection.  A
        params mismatch is deliberately not permission denial here; callers
        adjudicate it as binding BE2/BB2 after identity and auth pass.
        """
        entry = self._live(self._projections, projection.projection_id or "")
        if entry is None:
            return None
        original, principal_id, correlation_id, bound_channel, bound_params = entry
        p = context.verified_caller_principal
        if not (projection == original
                and projection.issued_by_read_port_id == self._read_port_id
                and principal_id == (p.principal_id if p else None)
                and correlation_id == context.correlation_id
                and bound_channel is channel):
            return None
        return bound_params

    def _trusted_projection(self, projection, context, channel, params) -> bool:
        return self._projection_identity_params(projection, context, channel) == params

    def _issue_edge(self, edge: HandoverEdgeRecord) -> HandoverEdgeRecord:
        self._prune(self._edges)
        self._edges[edge.edge_id] = (time.monotonic(), edge)
        return edge

    def _audited_edge(self, edge, context, target) -> HandoverEdgeRecord:
        """交接审计成功才登记为可信边；失败返未登记的 fail-closed 边。"""
        bad = edge.verdict in (DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
                               DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED)
        diag = self._audit(
            context, OperationChannel.VERIFY_HANDOVER, target,
            AuthorizationDecisionKind.DENIED if bad else AuthorizationDecisionKind.ALLOWED,
            self._normative_code(edge.reason_codes, edge.diagnostics) if bad else None)
        if diag is None:
            return self._issue_edge(edge)
        codes = tuple(dict.fromkeys((*edge.reason_codes, M12_STORE_IO_OR_TX_FAILED)))
        return replace(
            edge, coexisting_ne_present=False, consumption_cap_reasons=codes,
            verdict=(edge.verdict if edge.verdict
                     is DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED
                     else DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED),
            reason_codes=codes, diagnostics=(*edge.diagnostics, diag))

    def _audited_projection(self, result, context, channel, target, params, strip):
        """读审计成功才登记可信投影；失败时可用结果降 FAILED 且剥净载荷。"""
        usable = result.read_status in (ArtifactStatus.COMPLETE, ArtifactStatus.UNKNOWN)
        diag = self._audit(
            context, channel, target,
            AuthorizationDecisionKind.ALLOWED if usable
            else AuthorizationDecisionKind.DENIED,
            None if usable else self._normative_code((), result.diagnostics))
        if diag is None:
            return self._register_projection(result, context, channel, params)
        if usable:
            return strip((*result.diagnostics, diag))
        return replace(result, diagnostics=(*result.diagnostics, diag),
                       projection_id=None, issued_by_read_port_id=None)

    def _guard_audit(self, context, channel, target, failure) -> tuple[Diagnostic, ...]:
        diag = self._audit(context, channel, target,
                           AuthorizationDecisionKind.DENIED, failure.code)
        return (failure.diagnostic,) if diag is None else (failure.diagnostic, diag)

    def _new_edge_id(self) -> str:
        return f"{self._coordinator_id}:edge-{next(self._counter)}"

    # -- 保存 --------------------------------------------------------------
    def save_artifact(self, request: ArtifactSaveRequest) -> SaveHandoverReceipt:
        def finish(receipt: SaveHandoverReceipt,
                   written_ref: str | None = None) -> SaveHandoverReceipt:
            saved = receipt.save_status is SaveStatus.SAVED
            diag = self._audit(
                request.context, request.operation_channel, request.natural_version_key,
                AuthorizationDecisionKind.ALLOWED if saved
                else AuthorizationDecisionKind.DENIED,
                None if saved else self._normative_code(
                    (receipt.error_code,), receipt.diagnostics),
                request.producer_module)
            if diag is None:
                return receipt
            if not saved:
                return replace(receipt, diagnostics=(*receipt.diagnostics, diag))
            # 已写库/幂等确认后审计失败：回执失败，但绝不假装没写
            return SaveHandoverReceipt(
                SaveStatus.SAVE_FAILED, None, None, False, M12_STORE_IO_OR_TX_FAILED,
                (*receipt.diagnostics, diag, _diag(
                    M12_STORE_IO_OR_TX_FAILED,
                    f"资产已由存储确认存在（pinned_version_ref={written_ref}，"
                    "新插入或同键幂等既有版），仅审计落库失败；不得当未写，"
                    "同键重试应走幂等", "audit")))

        def denied(failure: GuardFailure) -> SaveHandoverReceipt:
            return finish(SaveHandoverReceipt(SaveStatus.SAVE_FAILED, None, None, False,
                                              failure.code, (failure.diagnostic,)))

        failure = save_request_guard(request)
        if failure:
            assert classify_save_precondition(True, request_ok=False) == "SA1"
            return denied(failure)
        failure = save_auth_guard(request)
        if failure:
            assert classify_save_precondition(True, True, False) == "SA2"
            return denied(failure)
        integrity = self._verifiers.verify(request)
        if not integrity.is_valid or integrity.verified_digest is None:
            assert classify_save_precondition(True, True, True, False) == "SA1"
            return finish(SaveHandoverReceipt(SaveStatus.SAVE_FAILED, None, None, False,
                                              integrity.error_code, integrity.diagnostics))
        assert classify_save_precondition(True, True, True, True) == "SA3"
        if (request.producer_module, request.digest_schema_version,
                request.artifact_kind) == (
                "M14", "M14-DIGEST-v1", "AP_R26_POST_MARKET_RESULT_SET"):
            diag = self._cw_m05_save_recheck(request)
            if diag is not None:
                return finish(SaveHandoverReceipt(
                    SaveStatus.SAVE_FAILED, None, None, False, diag.code,
                    (diag,)))
        verified = integrity.verified_digest
        diagnostics: tuple[Diagnostic, ...] = ()
        try:
            budget = self._repo.check_budget()
        except Exception as exc:
            return finish(classify_save_store("HS2", "KV1", "RC2", diagnostics=(
                _diag(M12_STORE_IO_OR_TX_FAILED, f"预算门检查故障 fail-closed: {exc}"),)))
        if budget.status == "STOP":
            return finish(classify_save_store("HS2", "KV1", "RC2", diagnostics=(
                _diag(M12_STORE_IO_OR_TX_FAILED,
                      f"预算门 STOP 停写: disk_avail={budget.disk_avail_bytes} "
                      f"db={budget.db_bytes} {budget.message}"),)))
        if budget.status == "ALERT":
            diagnostics = (_diag(BUDGET_ALERT_DIAGNOSTIC_CODE,
                                 "[运维诊断，非 §3.3 规范错误码] 预算门 ALERT: "
                                 f"disk_avail={budget.disk_avail_bytes} "
                                 f"db={budget.db_bytes} {budget.message}"),)
        meta = _idempotency_meta(request, verified)
        row = {
            "asset_category": request.asset_category.value,
            "authority_class": request.authority_class.value,
            "write_port": request.target_write_port.value,
            "producer_module": request.producer_module,
            "artifact_kind": request.artifact_kind,
            "natural_version_key": request.natural_version_key,
            "pinned_version_ref": allocate_pinned_version_ref(
                request.asset_category.value, request.producer_module,
                request.artifact_kind, request.natural_version_key),
            "subject_ref": request.subject_ref,
            "target_scope_key": request.target_scope_key, "trade_date": request.trade_date,
            "cutoff_at": request.cutoff_at, "read_semantics": request.read_semantics,
            "contract_version": request.contract_version,
            "rule_version": request.rule_version,
            "digest_schema_version": request.digest_schema_version,
            "content_digest": verified, "artifact_status": request.artifact_status.value,
            "digest_publish_eligibility": request.digest_publish_eligibility.value,
            "publish_eligibility": request.digest_publish_eligibility.value,
            "save_status": SaveStatus.SAVED.value,
            "persisted_at": datetime.now(timezone.utc),
            "scope_version": request.scope_version,
            "parent_version_ref": request.parent_version_ref,
            "plan_id": request.plan_id, "plan_version": request.plan_version,
            "scope_tag": request.scope_tag,
            "upstream_pinned_refs": tuple(request.upstream_pinned_refs),
            "evidence_refs": tuple(request.evidence_refs),
            "limitations_and_open_disclosures": tuple(request.limitations_and_open_disclosures),
            "payload": request.payload_envelope, "idempotency_meta": meta,
        }
        try:
            inserted, authoritative = self._repo.insert_asset(row)
        except (M12StoreError, M12CorruptedRecord) as exc:
            return finish(classify_save_store("HS2", "KV1", "RC2", diagnostics=(
                *diagnostics, _diag(M12_STORE_IO_OR_TX_FAILED, f"存储故障: {exc}"))))
        if inserted:
            k_ver = "KV1"
        elif (authoritative.get("content_digest") == verified
              and authoritative.get("idempotency_meta") == meta):
            k_ver = "KV2"
        else:
            k_ver = "KV3"
            diagnostics = (*diagnostics, _diag(
                M12_VERSION_CONFLICT, "同幂等键异摘要或归属/证据/上游引用冲突，旧版零改动"))
        stored_persisted = authoritative.get("persisted_at")
        persisted_at = (stored_persisted.astimezone(timezone.utc)
                        if is_aware(stored_persisted) else None)
        candidate = SaveHandoverReceipt(
            SaveStatus.SAVED if k_ver != "KV3" else SaveStatus.SAVE_FAILED,
            authoritative.get("pinned_version_ref"), authoritative.get("content_digest"),
            k_ver == "KV2", persisted_at=persisted_at)
        receipt = classify_save_store(
            "HS1", k_ver, classify_receipt(candidate, verified),
            pinned_ref=authoritative.get("pinned_version_ref"),
            verified_digest=verified, diagnostics=diagnostics,
            persisted_at=persisted_at)
        # 回执三条件自检（成功态必 RC1，否则标准化失败、摘要恒 None）
        if receipt.save_status is SaveStatus.SAVED and classify_receipt(receipt, verified) != "RC1":
            receipt, _, _ = apply_save_receipt_outer(
                receipt, verified, request.artifact_status, request.digest_publish_eligibility)
        return finish(receipt, authoritative.get("pinned_version_ref"))

    # -- 三读口 ------------------------------------------------------------
    def read_pinned_asset(self, request: PinnedAssetReadRequest) -> PinnedAssetReadResult:
        failure = read_pinned_request_guard(request) or read_pinned_auth_guard(request)
        if failure:
            return PinnedAssetReadResult(
                ArtifactStatus.BLOCKED, None, None, None, None, None, None,
                self._guard_audit(request.context, OperationChannel.READ_PINNED,
                                  request.pinned_version_ref, failure))
        try:
            row = self._repo.get_asset_by_ref(request.pinned_version_ref)
            r_int, code, diags = determine_pinned_r_int(request, row)
            result = project_pinned_read(request, "HS1", r_int, row, code, diags)
        except M12CorruptedRecord as exc:
            result = project_pinned_read(request, "HS1", "RI4", diagnostics=(
                _diag(M12_STORE_IO_OR_TX_FAILED, f"记录损坏: {exc}"),))
        except M12StoreError as exc:
            result = project_pinned_read(request, "HS2", "RI1", diagnostics=(
                _diag(M12_STORE_IO_OR_TX_FAILED, f"存储故障: {exc}"),))
        params = (request.pinned_version_ref, request.expected_asset_category,
                  request.expected_authority_class, request.expected_producer_module,
                  request.expected_artifact_kind, request.expected_plan_id,
                  request.expected_plan_version)
        return self._audited_projection(
            result, request.context, OperationChannel.READ_PINNED,
            request.pinned_version_ref, params,
            lambda diags: PinnedAssetReadResult(
                ArtifactStatus.FAILED, None, None, None, None, None, None, diags))

    def read_formal_history_snapshot(self, request: FormalHistorySnapshotRequest
                                     ) -> FormalHistorySnapshotEnvelope:
        failure = snapshot_request_guard(request) or snapshot_auth_guard(request)
        if failure:
            return FormalHistorySnapshotEnvelope(
                ArtifactStatus.BLOCKED, request.snapshot_domain, None, request.trade_date,
                None, "CURRENT_READ", None, None, None,
                diagnostics=self._guard_audit(
                    request.context, OperationChannel.READ_RS05_SNAPSHOT,
                    request.snapshot_version, failure))
        try:
            row = self._repo.get_snapshot(snapshot_domain=request.snapshot_domain.value,
                                          snapshot_version=request.snapshot_version)
            schema = getattr(self._repo, "schema", None)
            dbname = getattr(self._repo, "dbname", None)
            seed_audit = None
            if (_seed_repository_target_allowed(schema, dbname)
                    and _seed_spec_for(request.snapshot_domain.value,
                                       request.snapshot_version) is not None):
                seed_audit = self._repo.get_stage5b_seed_package_audit(
                    package_id=_SEED_PACKAGE_ID)
            truth, code, records, diags = _determine_snapshot_truth_configured(
                request, row, schema, seed_audit, dbname)
            result = project_snapshot(request, "HS1", truth, row, records, code, diags)
        except M12CorruptedRecord as exc:
            result = project_snapshot(request, "HS1", "ST6", diagnostics=(
                _diag(M12_STORE_IO_OR_TX_FAILED, f"记录损坏: {exc}"),))
        except M12StoreError as exc:
            result = project_snapshot(request, "HS2", "ST1", diagnostics=(
                _diag(M12_STORE_IO_OR_TX_FAILED, f"存储故障: {exc}"),))
        params = (request.snapshot_domain, request.snapshot_version, request.trade_date,
                  request.expected_as_of_basis, request.mainline_id_filter,
                  request.root_id_filter, request.domain_filter)
        return self._audited_projection(
            result, request.context, OperationChannel.READ_RS05_SNAPSHOT,
            request.snapshot_version, params,
            lambda diags: FormalHistorySnapshotEnvelope(
                ArtifactStatus.FAILED, request.snapshot_domain, None, request.trade_date,
                None, "CURRENT_READ", None, None, None, diagnostics=diags))

    def issue_stage5b_seed_proof(self, context: ExecutionContext,
                                 projections) -> Stage5bSeedProof | None:
        """Issue one registry-bound stage-5b seed proof, or None.

        The caller must already have read exactly its authorized seed
        domains through this service's public snapshot port.  This
        method then re-reads all six rows plus the whole-package audit
        internally and re-validates the closed package (unauthorized
        records are never returned; only domain/version/digest bind
        the proof).  Audit success precedes registration.  In-process
        registry trust level only -- not a cryptographic boundary.
        Every mismatch, missing row or store failure is None; consumers
        turn None into their contract BLOCKED shape.
        """
        principal = context.verified_caller_principal
        schema = getattr(self._repo, "schema", None)
        dbname = getattr(self._repo, "dbname", None)
        if (principal is None
                or not _seed_repository_target_allowed(schema, dbname)
                or context.trade_date != _SEED_TARGET_DATE
                or context.cutoff_at != _SEED_REQUEST_CUTOFF_AT
                or context.read_semantics != "CURRENT_READ"
                or principal.principal_id not in _SEED_DOMAINS_BY_PRINCIPAL):
            return None
        authorized = _SEED_DOMAINS_BY_PRINCIPAL[principal.principal_id]
        by_domain = {}
        for projection in projections:
            domain = getattr(projection.snapshot_domain, "value", None)
            if domain in by_domain or domain not in authorized:
                return None
            by_domain[domain] = projection
        if set(by_domain) != set(authorized):
            return None
        for domain in authorized:
            spec, projection = _SEED_SPECS[domain], by_domain[domain]
            params = self._projection_identity_params(
                projection, context, OperationChannel.READ_RS05_SNAPSHOT)
            if (params is None or len(params) != 7
                    or params[0].value != domain or params[1] != spec.version
                    or params[2] != _SEED_TARGET_DATE
                    or params[3] not in (None, spec.basis)
                    or params[4:] != (None, None, None)
                    or projection.echoed_snapshot_version != spec.version
                    or projection.read_status is not (
                        ArtifactStatus.UNKNOWN if domain == "FORMAL_FADE_CMD"
                        else ArtifactStatus.COMPLETE)):
                return None
        try:
            audit = self._repo.get_stage5b_seed_package_audit(
                package_id=_SEED_PACKAGE_ID)
            package = {}
            for domain in _SEED_DOMAIN_ORDER:
                evidence, violation = _seed_audit_evidence(audit, domain)
                row = self._repo.get_snapshot(
                    snapshot_domain=domain,
                    snapshot_version=_SEED_SPECS[domain].version)
                if violation is not None or row is None or (
                        audit["domains"][domain]["content_digest"]
                        != row.get("content_digest")):
                    return None
                package[domain] = _SeedSnapshot(row, evidence)
        except (M12StoreError, M12CorruptedRecord):
            return None
        if _validate_seed_package(package, schema=schema) is not None:
            return None
        if self._audit(context, OperationChannel.READ_RS05_SNAPSHOT,
                       _SEED_PACKAGE_ID,
                       AuthorizationDecisionKind.ALLOWED) is not None:
            return None
        self._prune(self._seed_proofs)
        proof = Stage5bSeedProof(
            proof_id=f"{self._read_port_id}:seed-proof-{next(self._counter)}",
            package_id=_SEED_PACKAGE_ID, schema=schema,
            principal_id=principal.principal_id,
            correlation_id=context.correlation_id,
            target_trade_date=_SEED_TARGET_DATE,
            request_cutoff_at=_SEED_REQUEST_CUTOFF_AT,
            snapshot_identities=tuple(
                (d, _SEED_SPECS[d].version, package[d].row["content_digest"])
                for d in _SEED_DOMAIN_ORDER),
            authorized_domains=authorized,
            projection_ids=tuple((d, by_domain[d].projection_id)
                                 for d in authorized),
            issued_by_read_port_id=self._read_port_id)
        self._seed_proofs[proof.proof_id] = (time.monotonic(), proof)
        return proof

    def verify_stage5b_seed_proof(self, proof: Stage5bSeedProof, *,
                                  principal_id: str, correlation_id: str,
                                  target_trade_date: date) -> bool:
        """Registry equality plus exact context; replay is False."""
        if not isinstance(proof, Stage5bSeedProof):
            return False
        registered = self._live(self._seed_proofs, proof.proof_id or "")
        return bool(
            registered == proof
            and proof.package_id == _SEED_PACKAGE_ID
            and proof.schema == getattr(self._repo, "schema", None)
            and _seed_repository_target_allowed(
                proof.schema, getattr(self._repo, "dbname", None))
            and proof.principal_id == principal_id
            and proof.correlation_id == correlation_id
            and proof.target_trade_date == target_trade_date == _SEED_TARGET_DATE
            and proof.request_cutoff_at == _SEED_REQUEST_CUTOFF_AT
            and proof.issued_by_read_port_id == self._read_port_id
            and proof.authorized_domains
            == _SEED_DOMAINS_BY_PRINCIPAL.get(principal_id)
            and proof.snapshot_identities == tuple(
                (d, _SEED_SPECS[d].version, _SEED_APPROVED_DIGESTS.get(d))
                for d in _SEED_DOMAIN_ORDER))

    def read_historical_e1_series(self, request: HistoricalE1SeriesReadRequest
                                  ) -> HistoricalE1SeriesEnvelope:
        mode = "SM1" if request.pinned_e1_refs_by_date is not None else "SM2"
        failure = series_request_guard(request) or series_auth_guard(request)
        if failure:
            return HistoricalE1SeriesEnvelope(
                ArtifactStatus.BLOCKED,
                HistorySeriesSelectMode.EXPLICIT_PINNED_MAP if mode == "SM1"
                else HistorySeriesSelectMode.EFFECTIVE_VERSION_RULE,
                request.mainline_id, request.window_start_date, request.window_end_date,
                "CURRENT_READ", diagnostics=self._guard_audit(
                    request.context, OperationChannel.READ_RS05_SERIES,
                    request.mainline_id, failure))
        try:
            result = self._series_sm1(request) if mode == "SM1" else self._series_sm2(request)
        except (M12StoreError, M12CorruptedRecord) as exc:
            result = project_e1_series(request, "HS2", mode, "SI1", diagnostics=(
                _diag(M12_STORE_IO_OR_TX_FAILED, f"存储故障/损坏: {exc}"),))
        params = (request.mainline_id, request.window_start_date, request.window_end_date,
                  result.select_mode, request.pinned_e1_refs_by_date)
        return self._audited_projection(
            result, request.context, OperationChannel.READ_RS05_SERIES,
            request.mainline_id, params,
            lambda diags: HistoricalE1SeriesEnvelope(
                ArtifactStatus.FAILED, result.select_mode, request.mainline_id,
                request.window_start_date, request.window_end_date, "CURRENT_READ",
                diagnostics=diags))

    @staticmethod
    def _window_days(req) -> list[date]:
        days, d = [], req.window_start_date
        while d <= req.window_end_date:
            days.append(d)
            d += timedelta(days=1)
        return days

    def _series_sm1(self, req: HistoricalE1SeriesReadRequest) -> HistoricalE1SeriesEnvelope:
        assert req.pinned_e1_refs_by_date is not None
        listed = self._repo.list_assets(producer_module="M09",
                                        date_from=req.window_start_date,
                                        date_to=req.window_end_date)
        by_ref: dict[str, int] = {}
        for row in listed:
            by_ref[row.get("pinned_version_ref")] = by_ref.get(row.get("pinned_version_ref"), 0) + 1
        slices: dict[date, HistoricalE1DaySlice] = {}
        for d, ref in req.pinned_e1_refs_by_date:
            if by_ref.get(ref, 0) > 1:
                return project_e1_series(req, "HS1", "SM1", "SI2", diagnostics=(
                    _diag(M12_E1_SERIES_EXPLICIT_REF_INVALID, f"{d} 存储同日重复记录"),))
            row = self._repo.get_asset_by_ref(ref)
            if row is None or not _is_e1_row(row) or row.get("trade_date") != d \
                    or _e1_mainline(row) != req.mainline_id \
                    or row.get("read_semantics") != "CURRENT_READ" \
                    or row.get("save_status") != SaveStatus.SAVED.value \
                    or row.get("pinned_version_ref") != ref:
                return project_e1_series(req, "HS1", "SM1", "SI3", diagnostics=(
                    _diag(M12_E1_SERIES_EXPLICIT_REF_INVALID,
                          f"{d} {ref} 不存在/未保存/归属错配，绝不降格 GAP"),))
            missing = _missing_row_fields(row)
            if missing:
                return project_e1_series(req, "HS1", "SM1", "SI3",
                                         code=M12_MISSING_REQUIRED_AUTH_META, diagnostics=tuple(
                                             _diag(M12_MISSING_REQUIRED_AUTH_META,
                                                   f"缺必备权威字段 {f}", f) for f in missing))
            slices[d] = e1_slice_from_row(row, req.mainline_id)
        return project_e1_series(req, "HS1", "SM1", "SI1",
                                 slices=tuple(slices.get(d) or gap_slice(d)
                                              for d in self._window_days(req)))

    def _series_sm2(self, req: HistoricalE1SeriesReadRequest) -> HistoricalE1SeriesEnvelope:
        rows = [r for r in self._repo.list_assets(producer_module="M09",
                                                  date_from=req.window_start_date,
                                                  date_to=req.window_end_date)
                if _is_e1_row(r) and _e1_mainline(r) == req.mainline_id]
        by_day: dict[date, list[dict]] = {}
        for row in rows:
            if row.get("trade_date") is None or not (
                    req.window_start_date <= row["trade_date"] <= req.window_end_date) \
                    or row.get("save_status") != SaveStatus.SAVED.value \
                    or row.get("read_semantics") != "CURRENT_READ":
                return project_e1_series(req, "HS1", "SM2", "SI3", diagnostics=(
                    _diag(M12_E1_SERIES_EXPLICIT_REF_INVALID, "未保存/越界/口径违约记录"),))
            missing = _missing_row_fields(row)
            if missing:
                return project_e1_series(req, "HS1", "SM2", "SI3",
                                         code=M12_MISSING_REQUIRED_AUTH_META, diagnostics=tuple(
                                             _diag(M12_MISSING_REQUIRED_AUTH_META,
                                                   f"缺必备权威字段 {f}", f) for f in missing))
            by_day.setdefault(row["trade_date"], []).append(row)
        conflicts = tuple(sorted(d for d, rs in by_day.items() if len(rs) >= 2))
        slices = tuple(
            e1_slice_from_row(by_day[d][0], req.mainline_id) if len(by_day.get(d, ())) == 1
            else gap_slice(d)
            for d in self._window_days(req) if d not in conflicts)
        if conflicts:
            return project_e1_series(req, "HS1", "SM2", "SI2", slices=slices,
                                     conflict_dates=conflicts)
        return project_e1_series(req, "HS1", "SM2", "SI1", slices=slices)

    # -- 两交接 ------------------------------------------------------------
    def _rejected_edge(self, context, consumer, edge_kind, policy, channel, category,
                       authority, producer, kind, requested, failure, target
                       ) -> HandoverEdgeRecord:
        p = context.verified_caller_principal
        return self._audited_edge(HandoverEdgeRecord(
            edge_id=self._new_edge_id(), issued_by_coordinator_id=self._coordinator_id,
            bound_consumer_node_id=consumer,
            bound_principal_id=p.principal_id if p is not None else None,
            bound_correlation_id=context.correlation_id, edge_kind=edge_kind,
            opt_fail_policy=policy, source_channel=channel, asset_category=category,
            authority_class=authority, producer_module=producer, artifact_kind=kind,
            requested_ref=requested, echoed_ref=None, upstream_content_digest=None,
            read_status=ArtifactStatus.BLOCKED, upstream_artifact_status=None,
            upstream_publish_eligibility=None, upstream_has_coexisting_not_evaluable=None,
            coexisting_ne_present=False, consumption_cap_reasons=(failure.code,),
            verdict=DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
            reason_codes=(failure.code,), diagnostics=(failure.diagnostic,)),
            context, target)

    def verify_pinned_handover_edge(self, request: PinnedHandoverVerifyRequest
                                    ) -> HandoverEdgeRecord:
        b = request.binding
        failure = pinned_handover_request_guard(request) or pinned_handover_auth_guard(request)
        params = (request.requested_pinned_version_ref, b.expected_asset_category,
                  b.expected_authority_class, b.expected_producer_module,
                  b.expected_artifact_kind, b.expected_plan_id, b.expected_plan_version)
        bound_params = None
        if failure is None:
            bound_params = self._projection_identity_params(
                request.read_result, request.context, OperationChannel.READ_PINNED)
            if bound_params is None:
                failure = _fail(M12_PERMISSION_DENIED,
                                "投影未命中可信登记/篡改/主体不符", "read_result", audit=True)
        if failure:
            return self._rejected_edge(
                request.context, request.consumer_node_id, request.edge_kind,
                request.opt_fail_policy, "PINNED_ASSET", b.expected_asset_category,
                b.expected_authority_class, b.expected_producer_module,
                b.expected_artifact_kind, request.requested_pinned_version_ref, failure,
                request.requested_pinned_version_ref)
        result = request.read_result
        p = request.context.verified_caller_principal
        assert p is not None
        payload = result.payload_view
        ne_raw = getattr(payload, "has_coexisting_not_evaluable", None)
        r_echo = classify_r_echo(result, request.requested_pinned_version_ref)
        b_bind, binding_codes, binding_diags = check_pinned_binding(result, b, request.context)
        if bound_params != params:
            b_bind = "BB2"
            binding_codes = tuple(dict.fromkeys((*binding_codes, M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH)))
            binding_diags = (*binding_diags, _diag(M12_HANDOVER_BINDING_OR_CAUSAL_MISMATCH,
                                                    "T15f trusted projection params binding mismatch"))
        # 阶段4 §3.4：与 M13 谓词共用类型表纯函数（未知/dict/子类
        # None -> PA4；禁止 getattr 默认 False）。
        conflict = authoritative_internal_scope_conflict(
            payload,
            producer_module=(result.descriptor.producer_module
                             if result.descriptor is not None
                             else b.expected_producer_module))
        p_art = (classify_pa(result.artifact_status, result.publish_eligibility,
                             has_internal_scope_conflict=conflict,
                             require_ne_flag=b.require_authoritative_coexisting_ne_flag,
                             upstream_has_coexisting_not_evaluable=ne_raw)
                 if result.artifact_status is not None
                 and result.publish_eligibility is not None else "PA4")
        verdict, codes, ne_present = adjudicate_pinned_handover(
            r_echo, b_bind, p_art, upstream_has_coexisting_not_evaluable=ne_raw,
            principal_allows_ne_observe=p.allowed_coexisting_ne_withheld_observe,
            consumer_allows_ne_observe=b.consumer_allows_coexisting_ne_withheld_observe,
            read_reason_codes=tuple(dict.fromkeys(d.code for d in result.diagnostics)),
            binding_reason_codes=binding_codes)
        d = result.descriptor
        return self._audited_edge(HandoverEdgeRecord(
            edge_id=self._new_edge_id(), issued_by_coordinator_id=self._coordinator_id,
            bound_consumer_node_id=request.consumer_node_id, bound_principal_id=p.principal_id,
            bound_correlation_id=request.context.correlation_id, edge_kind=request.edge_kind,
            opt_fail_policy=request.opt_fail_policy, source_channel="PINNED_ASSET",
            asset_category=d.asset_category if d else b.expected_asset_category,
            authority_class=d.authority_class if d else b.expected_authority_class,
            producer_module=d.producer_module if d else b.expected_producer_module,
            artifact_kind=d.artifact_kind if d else b.expected_artifact_kind,
            requested_ref=request.requested_pinned_version_ref,
            echoed_ref=result.pinned_version_ref,
            upstream_content_digest=d.content_digest if d else None,
            read_status=result.read_status, upstream_artifact_status=result.artifact_status,
            upstream_publish_eligibility=result.publish_eligibility,
            upstream_has_coexisting_not_evaluable=ne_raw if type(ne_raw) is bool else None,
            coexisting_ne_present=ne_present, consumption_cap_reasons=codes,
            verdict=verdict, reason_codes=codes,
            diagnostics=(*result.diagnostics, *binding_diags)),
            request.context, request.requested_pinned_version_ref)

    def verify_rs05_handover_edge(self, request: Rs05HandoverVerifyRequest) -> HandoverEdgeRecord:
        snapshot = request.rs05_kind is Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT
        kind = (request.snapshot_expectation.snapshot_domain.value
                if snapshot and request.snapshot_expectation else "HISTORICAL_E1_SERIES")
        requested = (request.snapshot_expectation.requested_snapshot_version
                     if snapshot and request.snapshot_expectation else None)
        failure = rs05_handover_request_guard(request) or rs05_handover_auth_guard(request)
        env = request.snapshot_envelope if snapshot else request.series_envelope
        bound_params = params = None
        if failure is None:
            if snapshot:
                e = request.snapshot_expectation
                assert e is not None
                params, channel = (e.snapshot_domain, e.requested_snapshot_version,
                                   e.expected_trade_date, e.expected_as_of_basis,
                                   e.expected_mainline_id, e.expected_root_id_filter,
                                   e.expected_domain_filter), OperationChannel.READ_RS05_SNAPSHOT
            else:
                e = request.series_expectation
                assert e is not None
                params, channel = (e.expected_mainline_id, e.expected_window_start_date,
                                   e.expected_window_end_date, e.expected_select_mode,
                                   e.expected_pinned_e1_refs_by_date), \
                    OperationChannel.READ_RS05_SERIES
            bound_params = (None if env is None else
                            self._projection_identity_params(env, request.context, channel))
            if bound_params is None:
                failure = _fail(M12_PERMISSION_DENIED, "信封未命中可信登记/篡改/主体不符",
                                "envelope", audit=True)
        if failure:
            return self._rejected_edge(
                request.context, request.consumer_node_id, request.edge_kind,
                request.opt_fail_policy, "RS05_SNAPSHOT" if snapshot else "RS05_SERIES",
                None, None, "M12_RS05", kind, requested, failure, requested or kind)
        assert env is not None
        b_env = (check_snapshot_envelope(env, request.snapshot_expectation, request.context)
                 if snapshot else
                 check_series_envelope(env, request.series_expectation, request.context))
        if bound_params != params:
            b_env = "BE2"  # T15f: identity/auth passed, binding mismatch is reachable
        verdict, codes = adjudicate_rs05_handover(
            env.read_status, b_env, tuple(dict.fromkeys(d.code for d in env.diagnostics)))
        p = request.context.verified_caller_principal
        assert p is not None
        return self._audited_edge(HandoverEdgeRecord(
            edge_id=self._new_edge_id(), issued_by_coordinator_id=self._coordinator_id,
            bound_consumer_node_id=request.consumer_node_id, bound_principal_id=p.principal_id,
            bound_correlation_id=request.context.correlation_id, edge_kind=request.edge_kind,
            opt_fail_policy=request.opt_fail_policy,
            source_channel="RS05_SNAPSHOT" if snapshot else "RS05_SERIES",
            asset_category=None, authority_class=None, producer_module="M12_RS05",
            artifact_kind=kind, requested_ref=requested,
            echoed_ref=getattr(env, "echoed_snapshot_version", None),
            upstream_content_digest=None, read_status=env.read_status,
            upstream_artifact_status=None, upstream_publish_eligibility=None,
            upstream_has_coexisting_not_evaluable=None, coexisting_ne_present=False,
            consumption_cap_reasons=codes, verdict=verdict, reason_codes=codes,
            diagnostics=env.diagnostics), request.context, requested or kind)

    # -- 聚合 --------------------------------------------------------------
    def aggregate_whole_node_edges(self, request: WholeNodeAggregationRequest
                                   ) -> WholeNodeAggregationResult:
        failure = aggregation_request_guard(request) or auth_guard_principal(request.context)
        p = request.context.verified_caller_principal
        if failure is None:
            assert p is not None
            for edge in (*request.whole_node_prerequisite_edges, *request.optional_edges):
                if (self._live(self._edges, edge.edge_id) != edge
                        or edge.issued_by_coordinator_id != self._coordinator_id
                        or edge.bound_consumer_node_id != request.consumer_node_id
                        or edge.bound_principal_id != p.principal_id
                        or edge.bound_correlation_id != request.context.correlation_id):
                    failure = _fail(M12_PERMISSION_DENIED,
                                    "边非本协调器签发/篡改/来源绑定不符", "edges", audit=True)
                    break
        def blocked(diagnostics):
            return WholeNodeAggregationResult(
                consumer_node_id=request.consumer_node_id,
                whole_node_required_verdict=DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
                aggregated_has_coexisting_not_evaluable=False,
                recommended_node_status_cap=ArtifactStatus.BLOCKED,
                recommended_publish_cap=PublishEligibility.WITHHELD,
                prerequisite_edge_records=(), optional_edge_records=(),
                optional_slot_outcomes=(), diagnostics=diagnostics)
        if failure:
            return blocked(self._guard_audit(
                request.context, OperationChannel.AGGREGATE_WHOLE_NODE,
                request.consumer_node_id, failure))
        result = aggregate_edges(request.consumer_node_id,
                                 request.whole_node_prerequisite_edges,
                                 request.optional_edges)
        bad = result.whole_node_required_verdict in (
            DependencyHandoverVerdict.HANDOVER_REJECT_BLOCKED,
            DependencyHandoverVerdict.HANDOVER_PROPAGATE_FAILED)
        edge_codes = tuple(code for edge in (*result.prerequisite_edge_records,
                                             *result.optional_edge_records)
                           for code in edge.reason_codes)
        diag = self._audit(
            request.context, OperationChannel.AGGREGATE_WHOLE_NODE,
            request.consumer_node_id,
            AuthorizationDecisionKind.DENIED if bad else AuthorizationDecisionKind.ALLOWED,
            self._normative_code(edge_codes, result.diagnostics) if bad else None)
        if diag is not None:
            return blocked((*result.diagnostics, diag))
        return result

    # -- 阶段4 DEV-M14-01 attestation（规格 §3.3） -------------------------
    def _attestation_guard(self, context, *, purpose, source):
        from runtime import e2e_stage4_registry as R

        failure = (request_guard_common(
                       context, OperationChannel.READ_PINNED,
                       frozenset({OperationChannel.READ_PINNED}))
                   or auth_guard_principal(context)
                   or ap_r50_guard(context, False))
        if failure is not None:
            return failure
        if context.purpose != purpose \
                or context.verified_caller_principal != R.M14_M12_PRINCIPAL \
                or (context.plan_id, context.plan_version) \
                != (R.PLAN_ID, R.PLAN_VERSION):
            return _fail(M12_PERMISSION_DENIED,
                         "attestation purpose/主体/plan 与登记不符",
                         "purpose", audit=True)
        if type(source) is not SubjectUniverseSourceSpec \
                or source != R.M05_CANDIDATE_UNIVERSE_SOURCE:
            return _fail(M12_METADATA_PAYLOAD_MISMATCH,
                         "source 不是登记 M06/M07 共用 M05 全集 source",
                         "source", audit=True)
        return None

    def issue_subject_universe_attestation(
            self, *, context: ExecutionContext, pinned_version_ref: str,
            expected_content_digest: str, source: SubjectUniverseSourceSpec,
    ) -> SubjectUniverseAttestation | None:
        """同一实例 READ_PINNED 真读 M05 后签发（腿一，头注 16 诚实边界）。

        M14 不得把自己已读 payload 喂入；本法只收 ref/期望摘要/登记
        source。channel 诚实使用 READ_PINNED（无专用枚举），purpose
        固定 ``M14_SUBJECT_UNIVERSE_ATTESTATION_ISSUE``。内层真读与本法
        各落一条审计。任一绑定/谓词不成立回 None，零子集、零占位。
        """
        from runtime import e2e_stage4_registry as R

        def denied(code):
            self._audit(context, OperationChannel.READ_PINNED,
                        pinned_version_ref, AuthorizationDecisionKind.DENIED,
                        code, "M05")
            return None

        failure = self._attestation_guard(
            context, purpose=R.ATTESTATION_ISSUE_PURPOSE, source=source) \
            or _check_refs([("pinned_version_ref", pinned_version_ref)]) \
            or _check_sql([("pinned_version_ref", pinned_version_ref)])
        if failure is not None or not _s4_sha(expected_content_digest):
            return denied(failure.code if failure
                          else M12_METADATA_PAYLOAD_MISMATCH)
        result = self.read_pinned_asset(PinnedAssetReadRequest(
            context, OperationChannel.READ_PINNED, pinned_version_ref,
            AssetCategory.CORE_AUTHORITATIVE,
            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, "M05",
            source.source_artifact_kind, None, None, False))
        d = result.descriptor
        if result.read_status is not ArtifactStatus.COMPLETE \
                or result.save_status is not SaveStatus.SAVED \
                or result.pinned_version_ref != pinned_version_ref \
                or d is None or d.pinned_version_ref != pinned_version_ref \
                or d.content_digest != expected_content_digest \
                or type(result.payload_view) is not FixedCandidateSet:
            return denied(self._normative_code((), result.diagnostics)
                          or M12_METADATA_PAYLOAD_MISMATCH)
        evaluation = evaluate_m05_candidate_universe(
            payload=result.payload_view, descriptor=d, source=source,
            trade_date=context.trade_date, cutoff_at=context.cutoff_at,
            read_semantics=context.read_semantics)
        if evaluation is None:
            return denied(M12_METADATA_PAYLOAD_MISMATCH)
        proof = source.field_completeness_proof
        attestation = SubjectUniverseAttestation(
            attestation_id=f"m12-subject-universe-{uuid.uuid4().hex}",
            principal_id=context.verified_caller_principal.principal_id,
            correlation_id=context.correlation_id,
            pinned_version_ref=pinned_version_ref,
            content_digest=expected_content_digest,
            predicate_id=proof.predicate_id,
            predicate_version=proof.predicate_version,
            predicate_digest=proof.predicate_digest,
            subject_id_field_path=source.subject_id_field_path,
            universe_digest=evaluation.universe_digest,
            partition_digest=evaluation.partition_digest)
        if self._audit(context, OperationChannel.READ_PINNED,
                       pinned_version_ref, AuthorizationDecisionKind.ALLOWED,
                       None, "M05") is not None:
            return None   # 审计落库失败 fail-closed，不登记、不签发
        self._prune(self._subject_universe_attestations)
        self._subject_universe_attestations[attestation.attestation_id] = (
            time.monotonic(), (attestation, evaluation))
        return attestation

    def verify_subject_universe_attestation(
            self, *, context: ExecutionContext,
            attestation: SubjectUniverseAttestation,
            source: SubjectUniverseSourceSpec,
    ) -> VerifiedSubjectUniverse | None:
        """只认同一实例登记（不重读库冒充同一签发）。

        伪造 DTO、换实例、过期/淘汰、换主体/correlation/path/predicate
        全回 None 并落审计；登记容量与 TTL 沿 1024/3600 秒上限，
        构造参数只许调小。purpose 固定
        ``M14_SUBJECT_UNIVERSE_ATTESTATION_VERIFY``。
        """
        from runtime import e2e_stage4_registry as R

        target = (attestation.pinned_version_ref
                  if type(attestation) is SubjectUniverseAttestation
                  else "subject-universe-attestation")

        def denied(code=M12_PERMISSION_DENIED):
            self._audit(context, OperationChannel.READ_PINNED, target,
                        AuthorizationDecisionKind.DENIED, code, "M05")
            return None

        failure = self._attestation_guard(
            context, purpose=R.ATTESTATION_VERIFY_PURPOSE, source=source)
        if failure is not None:
            return denied(failure.code)
        if type(attestation) is not SubjectUniverseAttestation:
            return denied()
        entry = self._live(self._subject_universe_attestations,
                           attestation.attestation_id or "")
        proof = source.field_completeness_proof
        if entry is None:
            return denied()
        registered, evaluation = entry
        if registered != attestation \
                or attestation.principal_id \
                != context.verified_caller_principal.principal_id \
                or attestation.correlation_id != context.correlation_id \
                or (attestation.predicate_id, attestation.predicate_version,
                    attestation.predicate_digest,
                    attestation.subject_id_field_path) != (
                    proof.predicate_id, proof.predicate_version,
                    proof.predicate_digest, source.subject_id_field_path) \
                or (attestation.universe_digest,
                    attestation.partition_digest) != (
                    evaluation.universe_digest, evaluation.partition_digest):
            return denied()
        if self._audit(context, OperationChannel.READ_PINNED, target,
                       AuthorizationDecisionKind.ALLOWED, None,
                       "M05") is not None:
            return None
        return VerifiedSubjectUniverse(
            attestation=registered, universe_ids=evaluation.universe_ids,
            eligible_ids=evaluation.eligible_ids,
            skipped_live_existing_ids=evaluation.skipped_live_existing_ids)

    def _cw_m05_save_recheck(self, request: ArtifactSaveRequest
                             ) -> Diagnostic | None:
        """腿二保存前重读（头注 16）：verifier 后、insert 前核 M05 行。

        只对已通过专属 verifier 的 CW 调用；重读与 insert 是两个事务，
        不宣称同事务，改写面由不可变触发器封。行缺失/摘要或保存态
        变化一律拒存，零占位。
        """
        p = request.payload_envelope
        record = next((r for r in p.result_set_manifest
                       if r.node_id == "M05_FIXED_CANDIDATES"), None)
        if record is None or record.pinned_version_ref is None:
            return _diag(M12_METADATA_PAYLOAD_MISMATCH,
                         "CW manifest 无 M05 已保存记录", "result_set_manifest")
        try:
            row = self._repo.get_asset_by_ref(record.pinned_version_ref)
        except (M12StoreError, M12CorruptedRecord) as exc:
            return _diag(M12_STORE_IO_OR_TX_FAILED,
                         f"CW 保存前 M05 重读故障: {exc}", "result_set_manifest")
        if row is None or (row.get("pinned_version_ref"),
                           row.get("content_digest"), row.get("save_status"),
                           row.get("producer_module"), row.get("artifact_kind"),
                           row.get("asset_category")) != (
                record.pinned_version_ref, record.upstream_content_digest,
                SaveStatus.SAVED.value, "M05", "FIXED_CANDIDATE_SET",
                AssetCategory.CORE_AUTHORITATIVE.value):
            return _diag(M12_METADATA_PAYLOAD_MISMATCH,
                         "CW 保存前 M05 ref/digest/SAVED 复核不符",
                         "result_set_manifest")
        return None

    # -- 阶段4 M13M12WrCommitGuardPort 8 法（规格包 C / B4-15） -------------
    def verify_approval_commit_guard_capable(self) -> bool:
        """批准后置且 kind 未注册：恒 False，不造假能力。"""
        return False

    def verify_publish_commit_guard_capable(self) -> bool:
        """发布后置且 kind 未注册：恒 False，不造假能力。"""
        return False

    def read_minimal_target_auth_metadata(
            self, *, m12_context: ExecutionContext,
            target_namespace: WrRecordNamespace, target_pinned_ref: str,
    ) -> MinimalTargetAuthMetadata | None:
        """首期只认 REPORT_DRAFT 的 minimal 投影（正文/HTML/引用不回）。

        逐格：不存在回 None（M13 R2）；repository 技术故障/损坏回
        FAILED 且余字段 None（R2）；守卫/类别/kind/namespace/
        descriptor/payload 不符回 BLOCKED 且余字段 None（非 COMPLETE，
        R3）；成功才回 COMPLETE 与 minimal 字段。每次落审计，审计
        失败 fail-closed 回 FAILED。stale 不在此法内自裁。
        """
        def meta(status):
            return MinimalTargetAuthMetadata(
                status, None, None, None, None, None, None, None, None,
                None, None, None, None, None, None)

        def finish(result, decision, code=None):
            if self._audit(m12_context, OperationChannel.READ_PINNED,
                           target_pinned_ref, decision, code,
                           "M13") is not None:
                return meta(ArtifactStatus.FAILED)
            return result

        failure = (request_guard_common(
                       m12_context, OperationChannel.READ_PINNED,
                       frozenset({OperationChannel.READ_PINNED}))
                   or _check_refs([("target_pinned_ref", target_pinned_ref)])
                   or _check_sql([("target_pinned_ref", target_pinned_ref)])
                   or auth_guard_principal(m12_context)
                   or ap_r50_guard(m12_context, False))
        p = m12_context.verified_caller_principal
        if failure is None and (
                target_namespace is not WrRecordNamespace.REPORT_DRAFT
                or p is None or p.principal_id != "M13"
                or p.caller_kind is not CallerKind.REPORT_GENERATOR
                or AssetCategory.REPORT not in p.allowed_read_asset_categories):
            failure = _fail(M12_PERMISSION_DENIED,
                            "minimal 只认 REPORT_DRAFT 与 M13 REPORT 读权限",
                            "target_namespace", audit=True)
        if failure is not None:
            return finish(meta(ArtifactStatus.BLOCKED),
                          AuthorizationDecisionKind.DENIED, failure.code)
        try:
            row = self._repo.get_asset_by_ref(target_pinned_ref)
        except (M12StoreError, M12CorruptedRecord):
            return finish(meta(ArtifactStatus.FAILED),
                          AuthorizationDecisionKind.DENIED,
                          M12_STORE_IO_OR_TX_FAILED)
        if row is None:
            return finish(None, AuthorizationDecisionKind.DENIED,
                          M12_ASSET_NOT_FOUND)
        from engines.support_engine.m13_report import compute_content_digest
        from runtime import e2e_stage4_registry as R

        payload = row.get("payload")
        try:
            d = _descriptor_from_row(row)
            digest = (compute_content_digest(payload)
                      if type(payload) is ReportDraftSavePayload else None)
        except (TypeError, ValueError, AttributeError, KeyError):
            d, digest = None, None
        ok = d is not None and not _missing_row_fields(row) \
            and type(payload) is ReportDraftSavePayload \
            and (d.asset_category, d.authority_class, d.write_port,
                 d.producer_module, d.artifact_kind, d.pinned_version_ref,
                 d.subject_ref, d.target_scope_key, d.contract_version,
                 d.rule_version, d.digest_schema_version, d.plan_id,
                 d.plan_version, d.scope_tag, d.scope_version) == (
                AssetCategory.REPORT, AuthorityClass.REPORT_DOCUMENT,
                WritePortKind.WR, "M13", R.WR_ARTIFACT_KIND,
                target_pinned_ref, "MARKET_WIDE", "MARKET_WIDE",
                R.WR_CONTRACT_VERSION, R.WR_RULE_VERSION,
                R.WR_DIGEST_SCHEMA_VERSION, None, None, None, None) \
            and row.get("save_status") == SaveStatus.SAVED.value \
            and row.get("publish_eligibility") \
            == d.digest_publish_eligibility.value \
            and payload.wr_record_namespace is WrRecordNamespace.REPORT_DRAFT \
            and (d.trade_date, d.cutoff_at, d.read_semantics,
                 d.content_digest, d.parent_version_ref) == (
                payload.trade_date, payload.cutoff_at, "CURRENT_READ",
                payload.report_content_digest,
                payload.parent_report_version_ref) \
            and payload.read_semantics == "CURRENT_READ" \
            and digest == d.content_digest \
            and d.natural_version_key == ":".join((
                payload.wr_record_namespace.value, payload.report_type.value,
                payload.audience_view.value, payload.trade_date.isoformat(),
                payload.report_version)) \
            and d.pinned_version_ref == allocate_pinned_version_ref(
                d.asset_category.value, d.producer_module, d.artifact_kind,
                d.natural_version_key) \
            and payload.report_gate_status in (
                ReportGateStatus.GENERATED,
                ReportGateStatus.PARTIAL_WITH_DISCLOSURE) \
            and d.artifact_status is (
                ArtifactStatus.COMPLETE
                if payload.report_gate_status is ReportGateStatus.GENERATED
                else ArtifactStatus.PARTIAL) \
            and payload.approval_state is ApprovalState.NOT_APPROVED \
            and payload.publish_state is PublishState.NOT_PUBLISHED \
            and (d.digest_publish_eligibility is PublishEligibility.WITHHELD
                 if payload.audience_view is AudienceView.INTERNAL_PREVIEW
                 else d.digest_publish_eligibility in (
                     PublishEligibility.PUBLISHABLE,
                     PublishEligibility.PUBLISHABLE_WITH_LIMITS))
        if not ok:
            return finish(meta(ArtifactStatus.BLOCKED),
                          AuthorizationDecisionKind.DENIED,
                          M12_METADATA_PAYLOAD_MISMATCH)
        return finish(MinimalTargetAuthMetadata(
            read_status=ArtifactStatus.COMPLETE,
            pinned_version_ref=d.pinned_version_ref,
            wr_record_namespace=WrRecordNamespace.REPORT_DRAFT,
            asset_category=d.asset_category, authority_class=d.authority_class,
            producer_module="M13", save_status=SaveStatus.SAVED,
            authoritative_read_eligibility=d.digest_publish_eligibility,
            report_type=payload.report_type,
            audience_view=payload.audience_view, trade_date=payload.trade_date,
            read_semantics="CURRENT_READ",
            report_gate_status=payload.report_gate_status,
            approval_state=payload.approval_state,
            publish_state=payload.publish_state),
            AuthorizationDecisionKind.ALLOWED)

    @staticmethod
    def _wr_guard_diagnostic(what: str) -> Diagnostic:
        return _diag(M12_DIGEST_VERIFIER_UNFROZEN,
                     f"{what} 后置未冻结：批准/发布 kind 未注册，"
                     "fail-closed，零写库、不伪造合法空或成功")

    def query_draft_approval_history(
            self, *, m12_context: ExecutionContext,
            source_draft_pinned_ref: str,
    ) -> ObjectHistoryQueryProjection:
        return ObjectHistoryQueryProjection(
            ArtifactStatus.BLOCKED, source_draft_pinned_ref,
            WrRecordNamespace.APPROVAL_SNAPSHOT, False, None, (),
            (self._wr_guard_diagnostic("批准历史"),))

    def query_snapshot_publish_history(
            self, *, m12_context: ExecutionContext,
            approved_snapshot_pinned_ref: str,
    ) -> ObjectHistoryQueryProjection:
        return ObjectHistoryQueryProjection(
            ArtifactStatus.BLOCKED, approved_snapshot_pinned_ref,
            WrRecordNamespace.PUBLISH_AUTHORIZATION, False, None, (),
            (self._wr_guard_diagnostic("发布历史"),))

    def save_approval_snapshot_atomic(
            self, *, m12_context: ExecutionContext,
            source_draft_pinned_ref: str,
            payload: ApprovedSnapshotSavePayload, content_digest: str,
    ) -> WrCommitGuardReceipt:
        return WrCommitGuardReceipt(SaveHandoverReceipt(
            SaveStatus.SAVE_FAILED, None, None, False,
            M12_DIGEST_VERIFIER_UNFROZEN,
            (self._wr_guard_diagnostic("批准 atomic"),), None),
            None, None, False, None)

    def save_publish_authorization_atomic(
            self, *, m12_context: ExecutionContext,
            approved_snapshot_pinned_ref: str,
            dimension_key: tuple[ReportType, AudienceView, date],
            payload: PublishAuthorizationSavePayload, content_digest: str,
    ) -> WrCommitGuardReceipt:
        return WrCommitGuardReceipt(SaveHandoverReceipt(
            SaveStatus.SAVE_FAILED, None, None, False,
            M12_DIGEST_VERIFIER_UNFROZEN,
            (self._wr_guard_diagnostic("发布 atomic"),), None),
            None, None, False, None)

    def list_dimension_approved_snapshots_order(
            self, *, m12_context: ExecutionContext, report_type: ReportType,
            audience_view: AudienceView, trade_date: date,
    ) -> DimensionSnapshotOrderProjection:
        return DimensionSnapshotOrderProjection(
            report_type, audience_view, trade_date,
            SNAPSHOT_ORDER_PROJECTION_PROVIDER_M12, False, False, None, (),
            (self._wr_guard_diagnostic("维度固化序"),))
