"""AlphaPilot Phase 1A M14 盘后复盘装配引擎（Contract v0.1，WS-01）。

依据 AP-PHASE1A-M14-CONTRACT-v0.1.md §1-§7+附表 A（166 真实可达终态
= A.1 99 + A.2 39 + A.3 15 + A.4 13，另 92 don't-care）与详细设计
v0.1 C1-C6。纯分类器/摘要/路径解析/清单核验与 M14WorkshopAssemblyService
同居一文件，服务层调用同一套纯逻辑、无测试旁路。只装配、不计算、
不改正式状态、零调用 M13、CURRENT_READ；零 SQL、零 fallback/mock/
默认值填充、零隐式 latest。

结构性硬门（无构造器/载荷/环境/注册表注入开关；DTO 内同名布尔
字段只与常量合取，绝不单独解锁）：
- 阶段4已批六门于 Mira #15 7687629041 预审 PASS 后单独翻开，依据
  集成合同 §8 D1 授权与派单闭合口径；这不表示 Owner 已冻结
  OPEN-M14-01。DEV-M14-01 只开封闭谓词通道 B-②，B-① 保持 False，
  同载荷自报 complete=True 仍不能准入对象全集 U。
- m13_handoff_ready 只按真实 CW 状态与资格派生，WITHHELD 恒 False。
- OPEN-M14-03 已由 Tony 2026-12-28 09:20 主聊明文冻结：白名单只放
  M07 requested_return_unit 枚举 {RATIO, PCT}，A12 正向路径见
  _assemble_a12（基准 PB1、单参差异、共享全集、零新 RW、隔离 CW、
  m13_handoff_ready 恒 False）。OPEN-M14-04/06 保持 False：新执行
  委派零调用、多版本只认显式 result_set_version。OPEN-M14-07 上游
  未就绪局部隔离 fail-closed。

合同未定/冲突选择（原文未给唯一定义处，fail-closed 并在此登记）：
1. 文件头争议：设计与 Contract 均自标 DRAFT/NOT_FROZEN「不授权代码
   开发」，派单（Mira #15 7637995926）明言字面残留、以 Tony 冻结
   合并为准；按派单实现，争议登记不自裁。
2. 文件落点合同未明文：照 M12/M13 先例 core/contracts/m14.py +
   engines/support_engine/m14_assembly.py。服务构造面未定：M12 读/
   历史/写口与委派口构造注入，缺失不造假实现（历史口缺失=锚读故障
   FAILED，固定读口缺失=R1 FAILED，写口缺失不造假回执）。
3. M12 AssetDescriptor 的 target_scope_key 已必填并进入复用全绑定；
   B4-01 预审后结构性常量已翻开，无注入开关，错配仍 fail-closed。
4. RS-05 截面 records 载体形状未冻结：Live 主线 id 只认记录的
   mainline_id 字段（Mapping 键或 DTO 属性，缺/重/非法即 ANCHOR_
   BLOCKED）；PER_SUBJECT 的 IMPLICATED_RS05_SNAPSHOT 路径对
   {"records": records} 载体解析。涉案域适用性：LIVE_SCOPE 仅
   VERIFIED_HAS_LIVE 读取，其余声明域恒读（先验角色兼供 M11-E3，
   不因 0 Live 省略）。expected_as_of_basis 按 M12 合同注释配给。
5. 合法空对象全集（非 S1/S2）合同明言不擅增 19 态表外枚举、未指定
   disposition：硬锁 NOT_EVALUABLE 哨兵断言，disposition 暂记
   UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED 并在此登记待裁（不自创终态）。
6. 核心规则覆写无冻结参数登记表：MA1 只检禁入 token/时刻字面与
   A12 mutates_layer_b_core_rule 显式标记，不自创核心参数清单。
   A12 unit 无值侧单位字段：只核 unit 非空非空白（同单位声明）。
7. 节点依赖图（谁依赖谁）合同 DTO 无边声明字段：服务层 D_in 只由
   涉案 RS-05 锚与 Live 守卫归约，跨节点交接须 OPEN-04 消费者主体
   协议冻结后才可做；未冻结前新执行恒 N2b，不发明依赖边/交接边
   （handover_edges 如实为空）。阶段内多项违约只报首命中码。
8. CW 写口：摘要 verifier 已注册且 B4-01 预审后翻门；只在全绑定、
   真边与保存前复核通过后真实保存。只读模式 persist=True 在 MA2
   拦截，WA2 仅分类器。
9. §2.4.1 total_count 合同只言「声明总条数与实际数组长度矛盾」，
   未定同层无数组/多数组时指哪一数组：fail-closed 一律拒识（无法
   证明唯一同层数组一致），不放行。truncated/has_more/is_subset
   字段或属性一旦出现只接受 exact False，next_page_token 只接受
   None，顶层 is_verified_legal_empty 一旦出现须 exact bool 且与
   提取 ID 空否双向一致；递归遍历 Mapping/list/tuple/冻结具名 DTO
   （frozen dataclass 或 NamedTuple），循环引用拒识。集合字段结构
   守卫按 DTO 声明 exact tuple+元素类型（list/str/None/错元素拒）。
10. H1（Codex 第1轮，Mira #15 7639708416）：§2.4.1 载荷完整性扫描
   改规范类型白名单、未知即拒——只认 exact str 键的 dict/OrderedDict/
   MappingProxyType、exact list/tuple、冻结 dataclass/NamedTuple、
   frozenset（元素递归）、exact 标量与无信号属性 Enum；set/非冻结/
   自定义/未知容器/非 str 键/子类/附加或类级信号属性/信号名二元组
   （不限 frozenset）/非标准 tzinfo/深度>100/循环一律 fail-closed。
   字段外类级数据属性（含 ClassVar）同拒，方法/property 除外。

阶段4包 B（派单 7685077666、批复 7685895145、补批 7686058926、
形状确认 7686719373、接口规格 §3/包 B）：M05 全集唯一真源移至
subject_universe；本文件落 reused 全绑定、同一 M12Service 的
attestation 消费、逐槽真边、1024 分节点聚合、skipped/硬锚 audit/
optional gaps、自然键复核与 CW 真实保存面。Mira 预审后五门已翻开；
正式入口仍在 MA1/MA2/MA3 后核常量，任一非 True 即 BLOCKED，
persist_to_cw=False 亦不绕门。腿一不宣称 REPEATABLE
READ：单 SELECT 原子行快照+不可变触发器+签发全核+保存前 M05
ref/digest 再核（本文件保存前重读 M05 只核 ref/digest/绑定，不重签边）。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, fields as _dc_fields, is_dataclass, replace
from datetime import date, datetime, time, timezone
from decimal import Decimal
from enum import Enum
from types import FunctionType, MappingProxyType, MemberDescriptorType
from typing import Any, Mapping
from uuid import UUID
from zoneinfo import ZoneInfo

from core.contracts.m01 import Diagnostic
from core.contracts.m02 import (
    CompositeStatus as _M02CompositeStatus,
    EquityDailyAnchorSnapshot, InputSourceProvenance,
    MarketEnvironmentComposite, ProvenanceRecord,
    PublishEligibility as _M02PE)
from core.contracts.m05 import (
    ArtifactStatus, FixedCandidateSet, PublishEligibility, SaveStatus,
)
from core.contracts.m06 import IndustryLogicEvaluationResult
from core.contracts.m07 import MarketRecognitionResult
from core.contracts.m08 import MainlineAdjudicationBatchResult
from core.contracts.m12 import (
    M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP,
    M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,
    ArtifactSaveRequest, AssetCategory, AssetDescriptor, AuthorityClass,
    CallerKind, DependencyHandoverVerdict, EvidenceRef, ExecutionContext,
    ExecutionMode, FormalHistorySnapshotEnvelope, FormalHistorySnapshotRequest,
    HandoverBindingExpectation, HandoverEdgeKind, HandoverEdgeRecord,
    OperationChannel, PinnedAssetReadRequest, PinnedAssetReadResult,
    PinnedHandoverVerifyRequest, Rs05HandoverKind, Rs05HandoverVerifyRequest,
    Rs05SnapshotExpectation, SaveHandoverReceipt, SnapshotDomain,
    SubjectUniverseAttestation, VerifiedSubjectUniverse,
    WholeNodeAggregationRequest, WholeNodeAggregationResult, WritePortKind,
)
from core.contracts.m14 import (
    CONTRACT_VERSION_M14, DIGEST_SCHEMA_VERSION_M14, FORBIDDEN_IMPLICIT_VERSION_TOKENS,
    FORBIDDEN_PHASE1A_RECIPE_OR_GATE_TOKENS, FULL_MARKET_UNFILTERED_SCOPE,
    LIVE_MAINLINES_ALL_SENTINEL_SCOPE_KEY, M14_CW_ARTIFACT_KIND_AP_R26,
    MARKET_WIDE_SCOPE_KEY, READ_SEMANTICS_PHASE1A, RECIPE_KIND_TO_SCOPE_TAG,
    SUBJECTS_ALL_SENTINEL_SCOPE_KEY, A12BoundInclusivity, A12DomainKind,
    A12ParamValueType, ApprovedRecipeDescriptor, ApprovedRecipeNodeSpec,
    AssemblyExecutionMetadata, AssemblyNodeExecutionRecord, AssemblySafetyGuardrails,
    AuditOnlyPinnedRefEntry, DeclaredNodeRole, ExplicitGapDisclosureEntry,
    FormalHistoryAnchorBundle, FullMarketLiveAnchorProjection,
    ImplicatedAnchorVerdict, ImplicatedRs05AnchorProjection, LiveAnchorVerdict,
    M14DiagnosticCode, M14ScopeTag, NodeAssemblyDisposition, NodeScopeCardinality,
    PinnedModuleRefEntry, PostMarketAssemblyRequest, PostMarketAssemblyResponse,
    PostMarketReviewResultSet, RecipeApprovalStatus, RecipeKind,
    ResultSetDeliveryRef, SubjectUniverseCompletenessProofKind,
    SubjectUniverseSourceKind, SubjectUniverseSourceSpec,
    A12ExecutableValueDomainSpec, ApprovedA12ParamRule,
    ApprovedA12ParamWhitelistPolicy, AssemblyEdgeClass, CapabilityVersionSpec,
    ExplicitInputBatchBinding, ExplicitRestrictedDisclosureRefBinding,
    ParameterComparisonBindingRecord,
    ExplicitReusedPinnedRefBinding, SemanticHandoverEdgeProjection,
    SubjectUniverseFieldCompletenessSpec,
)
from engines.decision_engine.m08_mainline_adjudication import (
    compute_content_digest as _m08_digest,
)
from engines.market_state_engine.m02_equity_anchor import (
    compute_equity_anchor_content_digest as _anchor_digest,
)
from engines.market_state_engine.m02_market_env import (
    compute_content_digest as _m02_digest,
)
from engines.support_engine.m12_collaboration import classify_pa
from engines.support_engine.stage4_identity import result_set_version_from_payload
# §2.4.1 路径/截断/全集纯逻辑唯一真源在 subject_universe（阶段4包 B）；
# 本模块不保留第二份实现，M12 attestation 与此处 import 同一函数对象。
from engines.support_engine.subject_universe import (
    M05UniverseEvaluation, SubjectUniverseOutcome, SubjectUniverseSourceFacts,
    _field, admit_subject_universe, evaluate_m05_candidate_universe,
    extract_subject_ids, is_aware, is_blank, is_implicit_ref, is_sha256,
    parse_attestation_path, parse_subject_path, proof_structure_ok,
)
from engines.theme_engine.m05_hotspot_discovery import (
    compute_content_digest as _m05_digest,
)
from engines.theme_engine.m06_industry_logic import (
    compute_content_digest as _m06_digest,
)
from engines.theme_engine.m07_market_recognition import (
    compute_content_digest as _m07_digest,
)
from runtime import e2e_stage4_registry as REG

DC = M14DiagnosticCode
AS = ArtifactStatus
PE = PublishEligibility
ND = NodeAssemblyDisposition

# --- 结构性硬门（阶段4翻门：Mira #15 7687629041 预审 PASS 后单独提交；
# 依据集成合同 §8 D1 授权与派单闭合口径，不表示 Owner 已冻结 OPEN-M14-01） ---
FIELD_COMPLETENESS_TRUSTED_AUTHORITY_FROZEN = False   # DEV-M14-01 通道 B-①
CLOSED_PREDICATE_REGISTRY_GOVERNANCE_FROZEN = True   # DEV-M14-01 通道 B-②
OPEN_M14_01_ALIGNMENT_FROZEN = True
OPEN_M14_02_SLOT_LIST_FROZEN = True
OPEN_M14_03_A12_WHITELIST_FROZEN = True   # Tony 2026-12-28 09:20 明文冻结
# OPEN-M14-03 获准白名单唯一真源：只放 M07 requested_return_unit
# 枚举 {RATIO, PCT}（ReturnUnit 封闭集）。请求 DTO 自标 frozen 或
# 扩充条目一律与本常量精确相等才放行，零自创参数、零核心覆写。
A12_APPROVED_PARAM_NAME = "requested_return_unit"
A12_APPROVED_WHITELIST_POLICY = ApprovedA12ParamWhitelistPolicy(
    policy_version="OPEN-M14-03-v1", is_frozen=True,
    allowed_params=(ApprovedA12ParamRule(
        A12_APPROVED_PARAM_NAME,
        A12ExecutableValueDomainSpec(
            domain_kind=A12DomainKind.ENUM_SET,
            value_type=A12ParamValueType.STR, unit=None,
            allowed_enum_values=("RATIO", "PCT"))),))
OPEN_M14_04_DELEGATION_POLICY_FROZEN = False
OPEN_M14_05_DIGEST_REGISTERED_M12 = True
OPEN_M14_06_MULTI_VERSION_RULE_FROZEN = False
A12_SCHEMA_VALIDATOR_REGISTRY_FROZEN = False
M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN = True  # descriptor 已必填，B4-01 预审后翻门

READONLY_MODES = frozenset({ExecutionMode.READONLY_REPLAY,
                            ExecutionMode.A04_FILE_VERIFICATION})
STATUS_ORDER = {AS.COMPLETE: 1, AS.PARTIAL: 2, AS.NOT_EVALUABLE: 3,
                AS.UNKNOWN: 4, AS.BLOCKED: 5, AS.FAILED: 6}
_SCHEDULE_LITERALS = frozenset({"18:15", "18:45", "21:00", "PMR-00"})
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_FIELD_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_AS_OF_BASIS = {SnapshotDomain.PRIOR_ROLE_T_MINUS_1: "T_MINUS_1_PRIOR_ANCHOR",
                SnapshotDomain.ACTIVE_POOL_T_MINUS_1: "T_MINUS_1_POOL_BASELINE",
                SnapshotDomain.OBSERVATION_POOL_T_MINUS_1: "T_MINUS_1_POOL_BASELINE"}


def _diag(code: DC, message: str, field: str | None = None) -> Diagnostic:
    return Diagnostic(code=code.value, message=message, field=field)


def _check_axis(value: str, allowed: tuple[str, ...], name: str) -> str:
    if value not in allowed:
        raise ValueError(f"{name} 非法轴值 {value!r}")
    return value


# ================= 附表 A 纯分类器 =================

FA_STATES = ("FA1", "FA2", "FA3", "FA4")
NC_STATES = tuple(f"NC{i}" for i in range(1, 9))
NO_STATES = ("NO1", "NO2", "NO3")


@dataclass(frozen=True)
class AssemblyCell:
    cell: str
    assembly_status: ArtifactStatus
    has_coexisting_not_evaluable: bool
    digest_publish_eligibility: PublishEligibility


def classify_precondition(ma1_ok: bool, ma2_ok: bool, ma3_ok: bool) -> str:
    """A.1 M-A：严格短路 MA1 > MA2 > MA3 > MA4。"""
    if not ma1_ok:
        return "MA1"
    if not ma2_ok:
        return "MA2"
    if not ma3_ok:
        return "MA3"
    return "MA4"


def classify_assembly(fa: str, nc: str, no: str) -> AssemblyCell:
    """A.1 M-B：4x8x3=96 格，格组 M1-M12 逐字按附表。"""
    _check_axis(fa, FA_STATES, "F_anchor")
    _check_axis(nc, NC_STATES, "N_core")
    _check_axis(no, NO_STATES, "N_opt")
    w, pwl = PE.WITHHELD, PE.PUBLISHABLE_WITH_LIMITS
    if fa == "FA4":
        return AssemblyCell("M1", AS.FAILED, False, w)
    if nc == "NC1":
        return AssemblyCell("M2", AS.FAILED, False, w)
    if fa == "FA3":
        return AssemblyCell("M3", AS.BLOCKED, False, w)
    if nc == "NC2":
        return AssemblyCell("M4", AS.BLOCKED, False, w)
    if fa == "FA2":
        if nc in ("NC3", "NC5", "NC6"):
            return AssemblyCell("M5", AS.UNKNOWN, True, w)
        return AssemblyCell("M6", AS.UNKNOWN, False, pwl)  # NC4/NC7/NC8
    if nc == "NC3":
        return AssemblyCell("M7", AS.UNKNOWN, True, w)
    if nc == "NC4":
        return AssemblyCell("M8", AS.UNKNOWN, False, pwl)
    if nc == "NC5":
        return AssemblyCell("M9", AS.NOT_EVALUABLE, True, w)
    if nc in ("NC6", "NC7"):
        return AssemblyCell("M10", AS.PARTIAL, False, pwl)
    if no in ("NO2", "NO3"):
        return AssemblyCell("M11", AS.PARTIAL, False, pwl)
    return AssemblyCell("M12", AS.COMPLETE, False, PE.PUBLISHABLE)


def anchor_axis(live: LiveAnchorVerdict,
                implicated: tuple[ImplicatedAnchorVerdict, ...]) -> str:
    """F_anchor 全序 FA4 > FA3 > FA2 > FA1（仅真正涉案锚）。"""
    if live is LiveAnchorVerdict.ANCHOR_FAILED or \
            ImplicatedAnchorVerdict.ANCHOR_FAILED in implicated:
        return "FA4"
    if live is LiveAnchorVerdict.ANCHOR_BLOCKED or \
            ImplicatedAnchorVerdict.ANCHOR_BLOCKED in implicated:
        return "FA3"
    if live is LiveAnchorVerdict.LIVE_SNAPSHOT_UNKNOWN or \
            ImplicatedAnchorVerdict.ANCHOR_UNKNOWN in implicated:
        return "FA2"
    return "FA1"


def core_axis(records: tuple[AssemblyNodeExecutionRecord, ...], *,
              guards_ok: bool) -> str:
    """N_core 8 态（REQUIRED+UNDECIDED；guards_ok 含全集/唯一/基数/
    源准入/OPEN-02，任一违约无 NC1 时落 NC2）。"""
    core = [r for r in records if r.declared_role is not DeclaredNodeRole.OPTIONAL_IN_RECIPE]
    st = [r.node_status for r in core]
    if AS.FAILED in st:
        return "NC1"
    if not core or not guards_ok or AS.BLOCKED in st:
        return "NC2"
    ne = AS.NOT_EVALUABLE in st or any(
        r.upstream_has_coexisting_not_evaluable is True for r in core)
    if AS.UNKNOWN in st:
        return "NC3" if ne else "NC4"
    if all(s is AS.NOT_EVALUABLE for s in st):
        return "NC5"
    if AS.NOT_EVALUABLE in st:
        return "NC6"
    if AS.PARTIAL in st:
        return "NC7"
    return "NC8"


def opt_axis(records: tuple[AssemblyNodeExecutionRecord, ...]) -> str:
    """N_opt 3 态（未启用 S2 与 0 Live S1 归 NO1 中性）。"""
    opt = [r for r in records if r.declared_role is DeclaredNodeRole.OPTIONAL_IN_RECIPE
           and r.node_assembly_disposition not in
           (ND.SKIPPED_OPTIONAL_NOT_ENABLED, ND.SKIPPED_VERIFIED_ZERO_LIVE)]
    if any(r.node_status is AS.FAILED for r in opt):
        return "NO3"
    if any(r.node_status is not AS.COMPLETE for r in opt):
        return "NO2"
    return "NO1"


def a12_anchor_versions_match(
        requested: tuple[tuple[SnapshotDomain, str], ...],
        anchors: FormalHistoryAnchorBundle) -> bool:
    """A12 may inherit only the exact RS-05 anchor set named by its request."""
    inherited = ((anchors.full_market_live_anchor.snapshot_domain,
                  anchors.full_market_live_anchor.requested_snapshot_version),
                 *((a.snapshot_domain, a.requested_snapshot_version)
                   for a in anchors.implicated_rs05_anchors))
    return len({domain for domain, _version in inherited}) == len(inherited) \
        and dict(requested) == dict(inherited)


def classify_a12_inherited_result(
        recipe: ApprovedRecipeDescriptor,
        anchors: FormalHistoryAnchorBundle,
        records: tuple[AssemblyNodeExecutionRecord, ...]) -> AssemblyCell:
    """Reclassify inherited A12 material under the experiment recipe guards."""
    guards_ok = recipe.slot_criticality_list_approved is True and not any(
        n.declared_role is DeclaredNodeRole.CRITICALITY_UNDECIDED_OPEN
        for n in recipe.declared_nodes)
    return classify_assembly(
        anchor_axis(
            anchors.full_market_live_anchor.live_anchor_verdict,
            tuple(a.anchor_verdict for a in anchors.implicated_rs05_anchors)),
        core_axis(records, guards_ok=guards_ok), opt_axis(records))


@dataclass(frozen=True)
class NodeCell:
    cell: str
    disposition: NodeAssemblyDisposition
    node_status: ArtifactStatus
    forward_consumable: bool


def classify_skip(*, zero_live_inapplicable: bool,
                  optional_not_enabled: bool) -> NodeCell | None:
    """A.2-0：S1 > S2 > 通行门（None）。"""
    if zero_live_inapplicable:
        return NodeCell("S1", ND.SKIPPED_VERIFIED_ZERO_LIVE, AS.NOT_EVALUABLE, False)
    if optional_not_enabled:
        return NodeCell("S2", ND.SKIPPED_OPTIONAL_NOT_ENABLED, AS.NOT_EVALUABLE, False)
    return None


def classify_new_execution_pre(d_in: str, *, g_unk_live: bool,
                               g_adm_ok: bool) -> NodeCell | None:
    """A.2-a1：N1 > N2a > N_UNK > N2b > 通行门（None）。"""
    _check_axis(d_in, ("D1", "D2", "D3", "D4"), "D_in")
    if d_in == "D4":
        return NodeCell("N1", ND.UPSTREAM_DEPENDENCY_FAILED, AS.FAILED, False)
    if d_in == "D3":
        return NodeCell("N2a", ND.UPSTREAM_DEPENDENCY_BLOCKED, AS.BLOCKED, False)
    if g_unk_live:
        return NodeCell("N_UNK", ND.UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED,
                        AS.UNKNOWN, False)
    if not g_adm_ok:
        return NodeCell("N2b", ND.UPSTREAM_DEPENDENCY_BLOCKED, AS.BLOCKED, False)
    return None


_X_STATUSES = {"X1": (AS.COMPLETE, AS.PARTIAL), "X2": (AS.UNKNOWN, AS.NOT_EVALUABLE),
               "X3": (AS.BLOCKED,), "X4": (AS.FAILED,)}


def classify_executed(d_exec: str, x_run: str, x_rw: str, *,
                      producer_status: ArtifactStatus,
                      cap: str | None = None) -> NodeCell:
    """A.2-a2/a3：已实际调用 22 终态 + D2 封顶 4 终态。"""
    _check_axis(d_exec, ("D1", "D2"), "D_exec")
    _check_axis(x_run, tuple(_X_STATUSES), "X_run")
    _check_axis(x_rw, ("RW0", "RW1", "RW2"), "X_rw")
    if producer_status not in _X_STATUSES[x_run]:
        raise ValueError(f"{x_run} 与 producer_status {producer_status} 不符")
    if x_rw == "RW2":
        return NodeCell("N3", ND.NODE_RW_SAVE_FAILED, AS.FAILED, False)
    if x_rw == "RW0":
        if x_run == "X4":
            return NodeCell("N4", ND.NODE_EXECUTION_FAILED_UNSAVED, AS.FAILED, False)
        return NodeCell("N5", ND.NODE_UNSAVED_NOT_PUBLISHED, AS.BLOCKED, False)
    if x_run == "X4":
        return NodeCell("N6", ND.NODE_EXECUTED_FAILED_SAVED_AUDIT, AS.FAILED, False)
    if x_run == "X3":
        return NodeCell("N7", ND.NODE_EXECUTED_BLOCKED_SAVED, AS.BLOCKED, False)
    base = "N8" if x_run == "X2" else "N9"
    disp = ND.NODE_EXECUTED_UNKNOWN_OR_NE_SAVED if x_run == "X2" \
        else ND.NODE_EXECUTED_VALID_SAVED
    if d_exec == "D1":
        return NodeCell(base + "a", disp, producer_status, True)
    _check_axis(cap or "", ("CAP_OK", "CAP_VIOLATED"), "C_cap")
    if cap == "CAP_VIOLATED":
        return NodeCell(base + "c", ND.NODE_EXECUTED_CAP_VIOLATION_BLOCKED,
                        AS.BLOCKED, False)
    return NodeCell(base + "b", disp, producer_status, True)


_RA_STATUSES = {"RA1": (AS.COMPLETE, AS.PARTIAL), "RA2": (AS.UNKNOWN, AS.NOT_EVALUABLE),
                "RA3": (AS.BLOCKED,), "RA4": (AS.FAILED,)}


def classify_reused(r_read: str, *, r_bind: str | None = None,
                    r_art: str | None = None,
                    artifact_status: ArtifactStatus | None = None) -> NodeCell:
    """A.2-b 三阶段 7 终态（未进入阶段维度不得求值）。"""
    _check_axis(r_read, ("RR1", "RR2", "RR3"), "R_read")
    if r_read == "RR3":
        return NodeCell("R1", ND.NODE_REUSED_PINNED_READ_FAILED, AS.FAILED, False)
    if r_read == "RR2":
        return NodeCell("R2", ND.NODE_REUSED_PINNED_REJECTED, AS.BLOCKED, False)
    _check_axis(r_bind or "", ("RB1", "RB2"), "R_bind")
    if r_bind == "RB2":
        return NodeCell("R3", ND.NODE_REUSED_PINNED_REJECTED, AS.BLOCKED, False)
    _check_axis(r_art or "", tuple(_RA_STATUSES), "R_art")
    if artifact_status not in _RA_STATUSES[r_art]:
        raise ValueError(f"{r_art} 与 artifact_status {artifact_status} 不符")
    return {"RA4": NodeCell("R4", ND.NODE_REUSED_PINNED_FAILED_AUDIT, AS.FAILED, False),
            "RA3": NodeCell("R5", ND.NODE_REUSED_PINNED_BLOCKED_AUDIT, AS.BLOCKED, False),
            "RA2": NodeCell("R6", ND.NODE_REUSED_PINNED_UNKNOWN_OR_NE,
                            artifact_status, True),
            "RA1": NodeCell("R7", ND.NODE_REUSED_PINNED_VALID,
                            artifact_status, True)}[r_art]


def reused_binding_ok(*, producer_module: Any, artifact_kind: Any,
                      target_scope_key: Any, trade_date: Any,
                      artifact_status: Any, digest_publish_eligibility: Any,
                      node: ApprovedRecipeNodeSpec, scope: str,
                      expected_trade_date: date) -> bool:
    """A.2-b2 复用绑定纯谓词（F2）：冻结 M12 AssetDescriptor 无
    target_scope_key，合取结构性常量 False——正向结构性不可达，载体
    自带同名字段/其余全对亦恒 False；无注入开关，不用 scope_tag 替代。"""
    return M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN \
        and producer_module == node.producer_module \
        and artifact_kind == node.artifact_kind \
        and target_scope_key == scope \
        and trade_date == expected_trade_date \
        and classify_pa(artifact_status, digest_publish_eligibility,
                        has_internal_scope_conflict=False) != "PA4"


def cap_violated(status: ArtifactStatus, eligibility: PublishEligibility, *,
                 cap_status: ArtifactStatus | None,
                 cap_eligibility: PublishEligibility | None) -> bool:
    """D2 推荐封顶：输出优于封顶（状态序更小/资格更宽）即越顶。"""
    if cap_status is not None and STATUS_ORDER[status] < STATUS_ORDER[cap_status]:
        return True
    rank = {PE.WITHHELD: 0, PE.PUBLISHABLE_WITH_LIMITS: 1, PE.PUBLISHABLE: 2,
            PE.NOT_PUBLISHED: -1}
    return cap_eligibility is not None and rank[eligibility] > rank[cap_eligibility]


@dataclass(frozen=True)
class CwCell:
    cell: str
    cw_save_status: SaveStatus
    publish_eligibility: PublishEligibility
    job_status: ArtifactStatus
    cw_saved_readable: bool
    m13_handoff_ready: bool
    idempotent_reused: bool = False


def classify_cw(stage: str, *, assembly_status: ArtifactStatus,
                digest_eligibility: PublishEligibility,
                recipe_kind: RecipeKind, h_store: str | None = None,
                k_ver: str | None = None, r_check: str | None = None) -> CwCell:
    """A.3 15 态。m13_handoff_ready 受 OPEN-01 结构性常量合取，恒 False。"""
    _check_axis(stage, ("WA0", "WA1", "WA2", "W-B"), "CW stage")
    if stage == "WA0":
        outer = PE.WITHHELD if digest_eligibility is PE.WITHHELD else PE.NOT_PUBLISHED
        return CwCell("WA0", SaveStatus.NOT_ATTEMPTED, outer, assembly_status,
                      False, False)
    if stage in ("WA1", "WA2"):
        return CwCell(stage, SaveStatus.SAVE_FAILED, PE.NOT_PUBLISHED,
                      AS.FAILED, False, False)
    _check_axis(h_store or "", ("HS1", "HS2"), "H_store")
    _check_axis(k_ver or "", ("KV1", "KV2", "KV3"), "K_ver")
    _check_axis(r_check or "", ("RC1", "RC2"), "R_check")
    cell = f"W-B:{h_store}x{k_ver}x{r_check}"
    if h_store == "HS1" and k_ver in ("KV1", "KV2") and r_check == "RC1":
        ready = bool(OPEN_M14_01_ALIGNMENT_FROZEN
                     and digest_eligibility in (PE.PUBLISHABLE,
                                                PE.PUBLISHABLE_WITH_LIMITS)
                     and recipe_kind is RecipeKind.DEFAULT_POST_MARKET_RECIPE)
        return CwCell(cell, SaveStatus.SAVED, digest_eligibility,
                      assembly_status, True, ready, k_ver == "KV2")
    return CwCell(cell, SaveStatus.SAVE_FAILED, PE.NOT_PUBLISHED, AS.FAILED,
                  False, False)


def classify_receipt(receipt: SaveHandoverReceipt | None, digest: str) -> str:
    """CW 三条件成功 RC1 / 完整补集 RC2。"""
    if receipt is not None and receipt.save_status is SaveStatus.SAVED \
            and not is_blank(receipt.pinned_version_ref) \
            and receipt.echoed_content_digest == digest:
        return "RC1"
    return "RC2"


def classify_a12_static(p_auth: str, p_iso: str, p_param: str) -> str:
    """A.4-a：AC1 > AC2 > AC3 > A4-GATE-B（零基准读取）。"""
    _check_axis(p_auth, ("PA1", "PA2"), "P_auth")
    _check_axis(p_iso, ("PI1", "PI2"), "P_iso")
    _check_axis(p_param, ("PP1", "PP2"), "P_param")
    if p_auth == "PA2":
        return "AC1"
    if p_iso == "PI2":
        return "AC2"
    return "AC3" if p_param == "PP2" else "A4-GATE-B"


def classify_a12_baseline(p_base: str) -> str:
    _check_axis(p_base, ("PB1", "PB2", "PB3"), "P_base")
    return {"PB3": "AC4a", "PB2": "AC4b", "PB1": "A4-GATE-C"}[p_base]


def classify_a12_post(p_diff: str, p_ver: str) -> str:
    _check_axis(p_diff, ("PD1", "PD2"), "P_diff")
    _check_axis(p_ver, ("PV1", "PV2"), "P_ver")
    if p_diff == "PD2":
        return "AC5a"
    return "AC5b" if p_ver == "PV2" else "AC6"


# ================= §4.6 规范化 / 不可变参数快照 / 摘要 =================

class M14DigestError(ValueError):
    """规范序列化硬校验失败（MA1/WA1，零 str() 兜底）。"""


def _utc(v: datetime) -> str:
    if not is_aware(v):
        raise M14DigestError("naive datetime")
    return v.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _decimal_str(v: Decimal) -> str:
    if v.is_nan() or v.is_infinite():
        raise M14DigestError("Decimal NaN/Inf")
    sign, digits, exp = v.as_tuple()
    if abs(exp) > 1000 or len(digits) > 1000:
        raise M14DigestError("Decimal 越界")
    if not any(digits):
        return "0"
    d = "".join(map(str, digits)).lstrip("0")
    if exp >= 0:
        out = d + "0" * exp
    elif len(d) > -exp:
        whole, frac = d[:exp], d[exp:].rstrip("0")
        out = whole + ("." + frac if frac else "")
    else:
        out = "0." + ("0" * (-exp - len(d)) + d).rstrip("0")
    return ("-" if sign == 1 else "") + out


def canonical_json(preimage: Any) -> bytes:
    return json.dumps(preimage, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def normalize_payload(v: Any, _seen: frozenset[int] = frozenset()) -> Any:
    """§4.6 递归规范化（独立于 decimal context）。"""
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
            raise M14DigestError("float NaN/Inf")
        return 0.0 if v == 0 else v
    if isinstance(v, (Mapping, list, tuple, set, frozenset)):
        if id(v) in _seen:
            raise M14DigestError("循环引用")
        seen = _seen | {id(v)}
        if isinstance(v, Mapping):
            if any(type(k) is not str for k in v):
                raise M14DigestError("映射键非 str")
            return {k: normalize_payload(x, seen) for k, x in v.items()}
        if isinstance(v, (list, tuple)):
            return [normalize_payload(x, seen) for x in v]
        items = {canonical_json(normalize_payload(x, seen)).decode("utf-8")
                 for x in v}
        return [json.loads(s) for s in sorted(items)]
    raise M14DigestError(f"不可规范化类型 {type(v).__name__}")


def _freeze(v: Any, seen: frozenset[int]) -> Any:
    if v is None or type(v) is bool or type(v) is int or isinstance(v, str):
        return v
    if isinstance(v, Enum):
        return _freeze(v.value, seen)
    if isinstance(v, datetime):
        if not is_aware(v):
            raise M14DigestError("naive datetime")
        return v.astimezone(timezone.utc)
    if isinstance(v, date):
        return v
    if isinstance(v, Decimal):
        return Decimal(_decimal_str(v))
    if isinstance(v, float):
        if not math.isfinite(v):
            raise M14DigestError("float NaN/Inf")
        return 0.0 if v == 0 else v
    if isinstance(v, (Mapping, list, tuple, set, frozenset)):
        if id(v) in seen:
            raise M14DigestError("循环引用")
        seen = seen | {id(v)}
        if isinstance(v, Mapping):
            if any(type(k) is not str for k in v):
                raise M14DigestError("映射键非 str")
            return MappingProxyType({k: _freeze(x, seen) for k, x in v.items()})
        if isinstance(v, (list, tuple)):
            return tuple(_freeze(x, seen) for x in v)
        frozen = {}
        for x in v:
            f = _freeze(x, seen)
            frozen[canonical_json(normalize_payload(f)).decode("utf-8")] = f
        return tuple(frozen[k] for k in sorted(frozen))
    raise M14DigestError(f"不可规范化类型 {type(v).__name__}")


def freeze_parameters(params: Mapping[str, Any]) -> Mapping[str, Any]:
    """MA1 一次性递归校验+深拷贝冻结（F-04 防 TOCTOU）。"""
    if not isinstance(params, Mapping):
        raise M14DigestError("recipe_parameters 非 Mapping")
    return _freeze(params, frozenset())


def _enum_or_none(v: Any) -> Any:
    return v.value if isinstance(v, Enum) else v


def _date_or_none(v: date | None) -> str | None:
    return v.isoformat() if v is not None else None


def result_set_preimage(rs: PostMarketReviewResultSet) -> dict[str, Any]:
    """§4.6 封闭 26 键前镜像（嵌套封闭键与稳定排序逐字按表）。"""
    a = rs.formal_history_anchors.full_market_live_anchor
    b = rs.a12_comparison_binding
    g = rs.safety_guardrails
    if rs.digest_publish_eligibility is PE.NOT_PUBLISHED:
        raise M14DigestError("digest_publish_eligibility 严禁 NOT_PUBLISHED")
    return {
        "a12_comparison_binding": None if b is None else {
            "baseline_param_value": normalize_payload(b.baseline_param_value),
            "baseline_pinned_result_set_ref": b.baseline_pinned_result_set_ref,
            "baseline_plan_id": b.baseline_plan_id,
            "baseline_plan_version": b.baseline_plan_version,
            "baseline_verified_saved_digest": b.baseline_verified_saved_digest,
            "core_and_baseline_unmutated_verified": b.core_and_baseline_unmutated_verified,
            "experiment_param_value": normalize_payload(b.experiment_param_value),
            "experiment_plan_id": b.experiment_plan_id,
            "experiment_plan_version": b.experiment_plan_version,
            "shared_capability_versions_verified": b.shared_capability_versions_verified,
            "shared_pinned_refs_exact_match_verified":
                b.shared_pinned_refs_exact_match_verified,
            "single_varied_param_name": b.single_varied_param_name,
            "zero_new_rw_execution_verified": b.zero_new_rw_execution_verified},
        "assembly_status": rs.assembly_status.value,
        "asset_category": rs.asset_category.value,
        "audit_only_pinned_refs": [{
            "artifact_kind": e.artifact_kind, "content_digest": e.content_digest,
            "declared_role": e.declared_role.value,
            "node_assembly_disposition": e.node_assembly_disposition.value,
            "node_id": e.node_id, "pinned_version_ref": e.pinned_version_ref,
            "producer_module": e.producer_module, "slot_id": e.slot_id,
            "target_scope_key": e.target_scope_key}
            for e in sorted(rs.audit_only_pinned_refs,
                            key=lambda e: (e.slot_id, e.node_id, e.target_scope_key,
                                           e.pinned_version_ref))],
        "authority_class": rs.authority_class.value,
        "capability_versions": {c.module_id: {"contract_version": c.contract_version,
                                              "rule_version": c.rule_version}
                                for c in sorted(rs.capability_versions,
                                                key=lambda c: c.module_id)},
        "cutoff_at": _utc(rs.cutoff_at),
        "digest_publish_eligibility": rs.digest_publish_eligibility.value,
        "digest_schema_version": rs.digest_schema_version,
        "explicit_gaps_and_disclosures": [{
            "affected_downstream_nodes": sorted(set(e.affected_downstream_nodes)),
            "gap_code": e.gap_code.value, "node_id": e.node_id,
            "reason_text": e.reason_text, "target_scope_key": e.target_scope_key}
            for e in sorted(rs.explicit_gaps_and_disclosures,
                            key=lambda e: (e.gap_code.value, e.node_id,
                                           e.target_scope_key))],
        "filter_rationale_refs": sorted(set(rs.filter_rationale_refs)),
        "formal_history_anchors": {
            "full_market_live_anchor": {
                "cutoff_at": _utc(a.cutoff_at), "echoed_as_of_basis": a.echoed_as_of_basis,
                "echoed_snapshot_version": a.echoed_snapshot_version,
                "echoed_trade_date": _date_or_none(a.echoed_trade_date),
                "expected_as_of_basis": a.expected_as_of_basis,
                "expected_trade_date": a.expected_trade_date.isoformat(),
                "filter_scope": a.filter_scope,
                "is_verified_legal_empty": a.is_verified_legal_empty,
                "live_anchor_verdict": a.live_anchor_verdict.value,
                "read_semantics": a.read_semantics, "read_status": a.read_status.value,
                "requested_snapshot_version": a.requested_snapshot_version,
                "snapshot_domain": a.snapshot_domain.value,
                "verified_live_mainline_ids": sorted(set(a.verified_live_mainline_ids)),
                "version_and_date_binding_verified": a.version_and_date_binding_verified},
            "implicated_rs05_anchors": [{
                "anchor_verdict": e.anchor_verdict.value, "cutoff_at": _utc(e.cutoff_at),
                "echoed_as_of_basis": e.echoed_as_of_basis,
                "echoed_snapshot_version": e.echoed_snapshot_version,
                "echoed_trade_date": _date_or_none(e.echoed_trade_date),
                "expected_as_of_basis": e.expected_as_of_basis,
                "expected_trade_date": e.expected_trade_date.isoformat(),
                "is_verified_legal_empty": e.is_verified_legal_empty,
                "read_semantics": e.read_semantics, "read_status": e.read_status.value,
                "requested_snapshot_version": e.requested_snapshot_version,
                "snapshot_domain": e.snapshot_domain.value,
                "version_and_date_binding_verified": e.version_and_date_binding_verified}
                for e in sorted(rs.formal_history_anchors.implicated_rs05_anchors,
                                key=lambda e: (e.snapshot_domain.value,
                                               e.requested_snapshot_version))]},
        "handover_edges": [{
            "coexisting_ne_present": e.coexisting_ne_present,
            "consumer_node_id": e.consumer_node_id, "edge_class": e.edge_class.value,
            "semantic_reason_codes": sorted(set(e.semantic_reason_codes)),
            "upstream_ref_or_rs05_key": e.upstream_ref_or_rs05_key,
            "verdict": e.verdict}
            for e in sorted(rs.handover_edges,
                            key=lambda e: (e.consumer_node_id, e.edge_class.value,
                                           e.upstream_ref_or_rs05_key, e.verdict))],
        "has_coexisting_not_evaluable": rs.has_coexisting_not_evaluable,
        "parent_result_set_version_ref": rs.parent_result_set_version_ref,
        "pinned_module_refs": [{
            "artifact_kind": e.artifact_kind,
            "capability_contract_version": e.capability_contract_version,
            "capability_rule_version": e.capability_rule_version,
            "content_digest": e.content_digest, "node_id": e.node_id,
            "pinned_version_ref": e.pinned_version_ref,
            "producer_module": e.producer_module, "scope_version": e.scope_version,
            "slot_id": e.slot_id, "target_scope_key": e.target_scope_key,
            "upstream_artifact_status": e.upstream_artifact_status.value,
            "upstream_has_coexisting_not_evaluable":
                e.upstream_has_coexisting_not_evaluable,
            "upstream_publish_eligibility": e.upstream_publish_eligibility.value}
            for e in sorted(rs.pinned_module_refs,
                            key=lambda e: (e.slot_id, e.node_id, e.target_scope_key,
                                           e.pinned_version_ref))],
        "plan_id": rs.plan_id, "plan_version": rs.plan_version,
        "read_semantics": rs.read_semantics, "recipe_kind": rs.recipe_kind.value,
        "recipe_parameters": normalize_payload(rs.recipe_parameters),
        "result_set_manifest": [{
            "capability_contract_version": r.capability_contract_version,
            "capability_rule_version": r.capability_rule_version,
            "declared_role": r.declared_role.value,
            "diagnostic_codes": sorted({c.value for c in r.diagnostic_codes}),
            "entry_kind": r.entry_kind, "forward_consumable": r.forward_consumable,
            "node_assembly_disposition": r.node_assembly_disposition.value,
            "node_id": r.node_id, "node_status": r.node_status.value,
            "pinned_version_ref": r.pinned_version_ref,
            "producer_module": r.producer_module, "rw_save_status": r.rw_save_status.value,
            "slot_id": r.slot_id, "target_scope_key": r.target_scope_key,
            "track_id": r.track_id,
            "upstream_artifact_status": _enum_or_none(r.upstream_artifact_status),
            "upstream_content_digest": r.upstream_content_digest,
            "upstream_has_coexisting_not_evaluable":
                r.upstream_has_coexisting_not_evaluable,
            "upstream_publish_eligibility": _enum_or_none(r.upstream_publish_eligibility)}
            for r in sorted(rs.result_set_manifest,
                            key=lambda r: (r.node_id, r.target_scope_key))],
        "result_set_version": rs.result_set_version,
        "safety_guardrails": {
            "business_calculation_performed": g.business_calculation_performed,
            "formal_cmd_triggered": g.formal_cmd_triggered,
            "formal_state_mutated": g.formal_state_mutated,
            "m13_auto_triggered": g.m13_auto_triggered,
            "rw_write_attempted": g.rw_write_attempted},
        "scope_tag": rs.scope_tag.value,
        "trade_date": rs.trade_date.isoformat(),
    }


def compute_result_set_digest(rs: PostMarketReviewResultSet) -> str:
    return hashlib.sha256(canonical_json(result_set_preimage(rs))).hexdigest()


class M14DigestVerifier:
    """M14.VERIFY_RESULT_SET_DIGEST 纯函数适配（注册 M12 归 OPEN-05）。"""

    def compute_result_set_digest(self, result_set: PostMarketReviewResultSet) -> str:
        return compute_result_set_digest(result_set)

    def verify_result_set_digest(self, *, payload_envelope: PostMarketReviewResultSet,
                                 declared_digest: str) -> bool:
        try:
            return is_sha256(declared_digest) and \
                compute_result_set_digest(payload_envelope) == declared_digest
        except (M14DigestError, TypeError, ValueError, AttributeError):
            return False


def validate_manifest(specs: tuple[ApprovedRecipeNodeSpec, ...],
                      records: tuple[AssemblyNodeExecutionRecord, ...], *,
                      live_verdict: LiveAnchorVerdict,
                      live_ids: tuple[str, ...],
                      universes: Mapping[str, SubjectUniverseOutcome],
                      pinned_refs: tuple[PinnedModuleRefEntry, ...] = (),
                      attested_universes: Mapping[
                          str, VerifiedSubjectUniverse] | None = None
                      ) -> tuple[M14DiagnosticCode, ...]:
    """§2.4.1 双唯一键+三种基数双向核对+哨兵精确断言；回违约码元组。"""
    codes: list[DC] = []
    man, slot = DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION, \
        DC.M14_SLOT_SCOPE_UNIQUENESS_VIOLATION
    keys = [(r.node_id, r.target_scope_key) for r in records]
    slots = [(r.slot_id, r.target_scope_key) for r in records]
    if len(set(keys)) != len(keys):
        codes.append(man)
    if len(set(slots)) != len(slots):
        codes.append(slot)
    if {r.node_id for r in records} - {s.node_id for s in specs}:
        codes.append(man)
    pinned_keys = {(e.node_id, e.target_scope_key) for e in pinned_refs}
    sentinel_status = {"EMPTY": AS.NOT_EVALUABLE, "FAILED": AS.FAILED,
                       "BLOCKED": AS.BLOCKED, "UNKNOWN": AS.UNKNOWN}
    for s in specs:
        mine = [r for r in records if r.node_id == s.node_id]
        scopes = [r.target_scope_key for r in mine]
        if s.scope_cardinality is NodeScopeCardinality.MARKET_WIDE:
            ok = scopes == [MARKET_WIDE_SCOPE_KEY]
        elif s.scope_cardinality is NodeScopeCardinality.PER_LIVE_MAINLINE:
            ok = sorted(scopes) == sorted(live_ids) and len(set(scopes)) == len(scopes) \
                if live_verdict is LiveAnchorVerdict.VERIFIED_HAS_LIVE \
                else scopes == [LIVE_MAINLINES_ALL_SENTINEL_SCOPE_KEY]
        else:
            u = universes.get(s.node_id)
            if u is None:
                ok = False
            elif u.branch == "NONEMPTY":
                ok = sorted(scopes) == sorted(u.universe) \
                    and len(set(scopes)) == len(scopes) \
                    and SUBJECTS_ALL_SENTINEL_SCOPE_KEY not in scopes
            else:
                r = mine[0] if len(mine) == 1 else None
                ok = r is not None and r.target_scope_key == SUBJECTS_ALL_SENTINEL_SCOPE_KEY \
                    and r.node_status is sentinel_status[u.branch] \
                    and r.rw_save_status is SaveStatus.NOT_ATTEMPTED \
                    and r.pinned_version_ref is None and r.forward_consumable is False \
                    and (r.node_id, r.target_scope_key) not in pinned_keys
                if u.nc2_violation:
                    codes.append(DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID)
        if not ok:
            codes.append(man)
        # 阶段4：attestation 已证明分区时，skipped 只认权威跳过精确形，
        # eligible 必须有已保存 ref/digest；其他无 ref 核心记录仍阻断。
        verified = (attested_universes or {}).get(s.node_id)
        if verified is not None:
            by_scope = {r.target_scope_key: r for r in mine}
            if tuple(sorted(by_scope)) != tuple(sorted(verified.universe_ids)) \
                    or set(verified.eligible_ids) & set(
                        verified.skipped_live_existing_ids) \
                    or tuple(sorted(verified.eligible_ids
                                    + verified.skipped_live_existing_ids)) \
                    != tuple(sorted(verified.universe_ids)):
                codes.append(man)
            for scope in verified.skipped_live_existing_ids:
                r = by_scope.get(scope)
                if r is None or r.node_assembly_disposition is not \
                        ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE \
                        or r.node_status is not AS.NOT_EVALUABLE \
                        or r.declared_role is not DeclaredNodeRole.REQUIRED_IN_RECIPE \
                        or r.forward_consumable is not False \
                        or r.rw_save_status is not SaveStatus.NOT_ATTEMPTED \
                        or any(x is not None for x in (
                            r.pinned_version_ref, r.upstream_artifact_status,
                            r.upstream_publish_eligibility,
                            r.upstream_has_coexisting_not_evaluable,
                            r.upstream_content_digest)) \
                        or r.semantic_handover_edge_refs \
                        or r.diagnostic_codes != (
                            DC.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,) \
                        or (r.node_id, scope) in pinned_keys:
                    codes.append(man)
            eligible_m06_all_unsaved = (
                s.node_id == "M06_INDUSTRY_LOGIC"
                and bool(verified.eligible_ids)
                and all(
                    (by_scope.get(sc) is not None
                     and by_scope[sc].node_assembly_disposition is ND.NODE_UNSAVED_NOT_PUBLISHED)
                    for sc in verified.eligible_ids
                )
            )
            for scope in verified.eligible_ids:
                r = by_scope.get(scope)
                if eligible_m06_all_unsaved:
                    if (r is None
                            or r.node_assembly_disposition is not ND.NODE_UNSAVED_NOT_PUBLISHED
                            or r.node_status is not AS.BLOCKED
                            or r.declared_role is not DeclaredNodeRole.REQUIRED_IN_RECIPE
                            or r.forward_consumable is not False
                            or r.rw_save_status is not SaveStatus.NOT_ATTEMPTED
                            or any(x is not None for x in (
                                r.pinned_version_ref, r.upstream_artifact_status,
                                r.upstream_publish_eligibility,
                                r.upstream_has_coexisting_not_evaluable,
                                r.upstream_content_digest))
                            or r.semantic_handover_edge_refs
                            or r.diagnostic_codes != (DC.M14_NODE_UNSAVED_NOT_PUBLISHED,)
                            or (r.node_id, scope) in pinned_keys):
                        codes.append(man)
                elif r is None or is_blank(r.pinned_version_ref) \
                        or not is_sha256(r.upstream_content_digest) \
                        or r.rw_save_status is not SaveStatus.SAVED \
                        or r.node_assembly_disposition is \
                        ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE:
                    codes.append(man)
    return tuple(dict.fromkeys(codes))


def split_refs(records: tuple[AssemblyNodeExecutionRecord, ...],
               specs: Mapping[str, ApprovedRecipeNodeSpec],
               scope_versions: Mapping[tuple[str, str], str | None] | None = None
               ) -> tuple[tuple[PinnedModuleRefEntry, ...],
                          tuple[AuditOnlyPinnedRefEntry, ...]]:
    """pinned 仅 forward_consumable；已保存非正向仅入 audit。

    B4-02 断言：forward 记录状态/资格/版本/ref/digest 齐全且
    scope_versions 键必须存在（值可为 None，防 None 回归）；audit
    入选必须 SAVED。缺一明示 ValueError，服务层整集 BLOCKED，
    不降级 not_provided、不静默丢记录。无 ref 记录（如权威 skipped）
    不进两索引。
    """
    scope_versions = {} if scope_versions is None else scope_versions
    pinned, audit = [], []
    for r in records:
        if r.pinned_version_ref is None:
            if r.forward_consumable:
                raise ValueError(f"forward {r.node_id}/{r.target_scope_key} 无 ref")
            continue
        if r.node_id not in specs or not is_sha256(r.upstream_content_digest):
            raise ValueError(f"{r.node_id}/{r.target_scope_key} 规格或摘要不齐")
        kind = specs[r.node_id].artifact_kind
        if r.forward_consumable:
            key = (r.node_id, r.target_scope_key)
            if key not in scope_versions \
                    or r.rw_save_status is not SaveStatus.SAVED \
                    or r.upstream_artifact_status is None \
                    or r.upstream_publish_eligibility is None \
                    or is_blank(r.capability_contract_version) \
                    or is_blank(r.capability_rule_version):
                raise ValueError(f"forward {key} 绑定不齐")
            pinned.append(PinnedModuleRefEntry(
                r.slot_id, r.node_id, r.target_scope_key, r.producer_module, kind,
                r.pinned_version_ref, r.upstream_content_digest,
                scope_versions[key],
                r.capability_contract_version, r.capability_rule_version,
                r.upstream_artifact_status, r.upstream_publish_eligibility,
                r.upstream_has_coexisting_not_evaluable))
        else:
            if r.rw_save_status is not SaveStatus.SAVED:
                raise ValueError(f"audit {r.node_id}/{r.target_scope_key} 未 SAVED")
            audit.append(AuditOnlyPinnedRefEntry(
                r.slot_id, r.node_id, r.target_scope_key, r.producer_module, kind,
                r.declared_role, r.node_assembly_disposition, r.pinned_version_ref,
                r.upstream_content_digest))
    return tuple(pinned), tuple(audit)

# ================= A12 封闭值域（F-03 纯校验） =================

def _a12_type_ok(vt: A12ParamValueType, v: Any) -> bool:
    return {A12ParamValueType.BOOL: type(v) is bool,
            A12ParamValueType.INT: type(v) is int,
            A12ParamValueType.DECIMAL: isinstance(v, Decimal)
            and not v.is_nan() and not v.is_infinite(),
            A12ParamValueType.STR: type(v) is str,
            A12ParamValueType.DATE: type(v) is date,
            A12ParamValueType.DATETIME_UTC: is_aware(v),
            A12ParamValueType.VERSIONED_SCHEMA_OBJECT: isinstance(v, Mapping)}[vt]


def a12_domain_ok(domain: Any) -> bool:
    d, vt = domain, domain.value_type
    if d.unit is not None and is_blank(d.unit):
        return False
    if d.domain_kind is A12DomainKind.ENUM_SET:
        if not d.allowed_enum_values or d.numeric_range is not None \
                or d.allowed_bool_values or d.versioned_schema is not None \
                or vt is A12ParamValueType.VERSIONED_SCHEMA_OBJECT:
            return False
        try:
            canon = [canonical_json(normalize_payload(v)) for v in d.allowed_enum_values]
        except M14DigestError:
            return False
        return all(_a12_type_ok(vt, v) for v in d.allowed_enum_values) \
            and len(set(canon)) == len(canon)
    if d.domain_kind is A12DomainKind.NUMERIC_RANGE:
        r = d.numeric_range
        if r is None or vt not in (A12ParamValueType.INT, A12ParamValueType.DECIMAL) \
                or d.allowed_enum_values or d.allowed_bool_values \
                or d.versioned_schema is not None:
            return False
        if not (_a12_type_ok(vt, r.min_value) and _a12_type_ok(vt, r.max_value)) \
                or not isinstance(r.min_inclusive, A12BoundInclusivity) \
                or not isinstance(r.max_inclusive, A12BoundInclusivity) \
                or r.min_value > r.max_value:
            return False
        excl = A12BoundInclusivity.EXCLUSIVE
        if (excl in (r.min_inclusive, r.max_inclusive) and r.min_value >= r.max_value) \
                or (vt is A12ParamValueType.INT and r.min_inclusive is excl
                    and r.max_inclusive is excl and r.max_value - r.min_value < 2):
            return False
        return r.step is None or (_a12_type_ok(vt, r.step) and r.step > 0)
    if d.domain_kind is A12DomainKind.BOOL_DOMAIN:
        return vt is A12ParamValueType.BOOL and bool(d.allowed_bool_values) \
            and all(type(v) is bool for v in d.allowed_bool_values) \
            and len(set(d.allowed_bool_values)) == len(d.allowed_bool_values) \
            and not d.allowed_enum_values and d.numeric_range is None \
            and d.versioned_schema is None
    s = d.versioned_schema   # VERSIONED_SCHEMA：校验器未注册恒不可判定
    return bool(A12_SCHEMA_VALIDATOR_REGISTRY_FROZEN and s is not None
                and vt is A12ParamValueType.VERSIONED_SCHEMA_OBJECT
                and not is_implicit_ref(s.schema_id)
                and not is_implicit_ref(s.schema_version) and is_sha256(s.schema_digest))


def a12_value_ok(domain: Any, v: Any) -> bool:
    if not a12_domain_ok(domain) or not _a12_type_ok(domain.value_type, v):
        return False
    if domain.domain_kind is A12DomainKind.ENUM_SET:
        return canonical_json(normalize_payload(v)) in \
            {canonical_json(normalize_payload(x)) for x in domain.allowed_enum_values}
    if domain.domain_kind is A12DomainKind.BOOL_DOMAIN:
        return v in domain.allowed_bool_values
    if domain.domain_kind is A12DomainKind.NUMERIC_RANGE:
        r, excl = domain.numeric_range, A12BoundInclusivity.EXCLUSIVE
        if v < r.min_value or v > r.max_value \
                or (r.min_inclusive is excl and v == r.min_value) \
                or (r.max_inclusive is excl and v == r.max_value):
            return False
        return r.step is None or (v - r.min_value) % r.step == 0
    return False   # VERSIONED_SCHEMA 未注册（a12_domain_ok 已恒 False）


def a12_diff_ok(canonical: Mapping[str, Any], baseline: Mapping[str, Any],
                declared: str) -> bool:
    """P_diff：同快照规范化逐键比对，差异严格 1 且等于声明项。"""
    try:
        a = {k: canonical_json(normalize_payload(v)) for k, v in canonical.items()}
        b = {k: canonical_json(normalize_payload(v))
             for k, v in freeze_parameters(baseline).items()}
    except M14DigestError:
        return False
    if declared not in a or declared not in b or a[declared] == b[declared]:
        return False
    return {k: v for k, v in a.items() if k != declared} == \
        {k: v for k, v in b.items() if k != declared}


# ================= RS-05 锚投影（正面形状+完整补集） =================

def _record_ids(records: Any, key: str) -> tuple[str, ...] | None:
    if not isinstance(records, (list, tuple)):
        return None
    ids = []
    for r in records:
        ok, v = _field(r, key)
        if not ok or type(v) is not str or not v.strip() \
                or v != unicodedata.normalize("NFC", v.strip()):
            return None
        ids.append(v)
    return tuple(sorted(ids)) if len(set(ids)) == len(ids) else None


def _envelope_binding(env: Any, domain: SnapshotDomain, version: str,
                      req: PostMarketAssemblyRequest) -> bool:
    return env is not None and env.snapshot_domain is domain \
        and env.echoed_snapshot_version == version \
        and env.trade_date == req.trade_date \
        and env.read_semantics == READ_SEMANTICS_PHASE1A \
        and is_aware(env.cutoff_at) and env.cutoff_at <= req.cutoff_at


def project_live_anchor(env: Any, version: str, req: PostMarketAssemblyRequest
                        ) -> FullMarketLiveAnchorProjection:
    def make(status, verdict, *, legal=None, ids=(), bound=False, code=None):
        return FullMarketLiveAnchorProjection(
            SnapshotDomain.REGISTRY_LIVE_IDENTITY, FULL_MARKET_UNFILTERED_SCOPE,
            version, getattr(env, "echoed_snapshot_version", None) if bound else None,
            req.trade_date, getattr(env, "trade_date", None) if bound else None,
            None, getattr(env, "snapshot_as_of_basis", None) if bound else None,
            req.cutoff_at, READ_SEMANTICS_PHASE1A, status, legal, ids, bound, verdict,
            (_diag(code, "RS-05 全市场主锚"),) if code else ())
    if env is None or env.read_status is AS.FAILED:
        return make(AS.FAILED, LiveAnchorVerdict.ANCHOR_FAILED,
                    code=DC.M14_RS05_ANCHOR_READ_FAILED)
    bound = _envelope_binding(env, SnapshotDomain.REGISTRY_LIVE_IDENTITY, version, req)
    if bound and env.read_status is AS.COMPLETE \
            and type(env.is_verified_legal_empty) is bool:
        records = env.records
        # B-4: every record must carry exact-bool is_live; only True is Live.
        # legal_empty keeps snapshot meaning len(records)==0, so records>0
        # with zero Live is VERIFIED_ZERO_LIVE rather than BLOCKED.
        live_records = None
        if isinstance(records, (list, tuple)) and all(
                _field(r, "is_live")[0] and type(_field(r, "is_live")[1]) is bool
                for r in records):
            live_records = tuple(r for r in records if _field(r, "is_live")[1] is True)
        ids = _record_ids(live_records, "mainline_id") if live_records is not None else None
        # Duplicate IDs anywhere in the section are also invalid shape.
        if _record_ids(records, "mainline_id") is None:
            ids = None
        if ids is not None and env.is_verified_legal_empty == (len(records) == 0):
            return make(AS.COMPLETE,
                        LiveAnchorVerdict.VERIFIED_ZERO_LIVE if not ids
                        else LiveAnchorVerdict.VERIFIED_HAS_LIVE,
                        legal=env.is_verified_legal_empty, ids=ids, bound=True)
    if bound and env.read_status is AS.UNKNOWN and tuple(env.records or ()) == () \
            and env.is_verified_legal_empty is None:
        return make(AS.UNKNOWN, LiveAnchorVerdict.LIVE_SNAPSHOT_UNKNOWN, bound=True)
    return make(AS.BLOCKED, LiveAnchorVerdict.ANCHOR_BLOCKED,
                code=DC.M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE)


def project_implicated_anchor(env: Any, domain: SnapshotDomain, version: str,
                              req: PostMarketAssemblyRequest
                              ) -> ImplicatedRs05AnchorProjection:
    basis = _AS_OF_BASIS.get(domain)

    def make(status, verdict, *, legal=None, bound=False, code=None):
        return ImplicatedRs05AnchorProjection(
            domain, version,
            getattr(env, "echoed_snapshot_version", None) if bound else None,
            req.trade_date, getattr(env, "trade_date", None) if bound else None,
            basis, getattr(env, "snapshot_as_of_basis", None) if bound else None,
            req.cutoff_at, READ_SEMANTICS_PHASE1A, status, legal, bound, verdict,
            (_diag(code, "RS-05 涉案锚"),) if code else ())
    if env is None or env.read_status is AS.FAILED:
        return make(AS.FAILED, ImplicatedAnchorVerdict.ANCHOR_FAILED,
                    code=DC.M14_RS05_ANCHOR_READ_FAILED)
    bound = _envelope_binding(env, domain, version, req) and \
        (basis is None or env.snapshot_as_of_basis == basis)
    if bound and env.read_status is AS.COMPLETE \
            and type(env.is_verified_legal_empty) is bool \
            and env.is_verified_legal_empty == (len(tuple(env.records or ())) == 0):
        return make(AS.COMPLETE, ImplicatedAnchorVerdict.ANCHOR_COMPLETE,
                    legal=env.is_verified_legal_empty, bound=True)
    if bound and env.read_status is AS.UNKNOWN and tuple(env.records or ()) == () \
            and env.is_verified_legal_empty is None:
        return make(AS.UNKNOWN, ImplicatedAnchorVerdict.ANCHOR_UNKNOWN, bound=True)
    return make(AS.BLOCKED, ImplicatedAnchorVerdict.ANCHOR_BLOCKED,
                code=DC.M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE)


# ================= 阶段4包 B：绑定 / 边 / 装配核心（纯函数） =================
# 本节不读库、不写库、不查硬门：对齐期可用真实 DTO/真哈希探针。
# 正式入口的硬门与读写时序在服务层；纯函数通过不宣称正式正向。

_STATE_EDGE_CODES = frozenset({
    M12_HANDOVER_UNPUBLISHED_OR_ILLEGAL_ELIGIBILITY,
    M12_HANDOVER_COEXISTING_NE_WITHHELD_CAP})
_PAYLOAD_SPECS = {
    "M02_MARKET_ENVIRONMENT": (MarketEnvironmentComposite, _m02_digest,
                               "M02-DIGEST-v2"),
    "M05_FIXED_CANDIDATES": (FixedCandidateSet, _m05_digest, "M05-DIGEST-v2"),
    "M06_INDUSTRY_LOGIC": (IndustryLogicEvaluationResult, _m06_digest,
                           "M06-DIGEST-v1"),
    "M07_MARKET_RECOGNITION": (MarketRecognitionResult, _m07_digest,
                               "M07-DIGEST-v2"),
    "M08_MAINLINE_ADJUDICATION": (MainlineAdjudicationBatchResult, _m08_digest,
                                  "M08-DIGEST-v1"),
}


def _payload_scope_version(payload: Any) -> str | None:
    if type(payload) is IndustryLogicEvaluationResult:
        return payload.scope_ref.scope_version
    if type(payload) is MarketRecognitionResult:
        return payload.scope_version
    if type(payload) is MainlineAdjudicationBatchResult:
        return payload.m05_candidate_set_version
    return None   # M02 复合 / M05 / 硬锚：冻结形 scope 恒 None


def _payload_facts(payload: Any,
                   descriptor_read_semantics: str) -> dict[str, Any] | None:
    """exact 已知类型的状态/版本/身份投影；未知或子类回 None。

    conflict 按 exact 类型表：仅 M07 有冻结通道且只认 exact bool，
    其余已知类型无通道回 False；禁 getattr 默认值。
    """
    t = type(payload)
    if t is MarketEnvironmentComposite:
        provenance = payload.provenance
        semantics = READ_SEMANTICS_PHASE1A if (
            descriptor_read_semantics == READ_SEMANTICS_PHASE1A
            and type(provenance) is ProvenanceRecord
            and provenance.strict_pit is False
            and type(provenance.input_sources) is tuple
            and len(provenance.input_sources) == 5
            and all(type(source) is InputSourceProvenance
                    and source.read_semantics == READ_SEMANTICS_PHASE1A
                    for source in provenance.input_sources)) else None
        raw_status = payload.composite_status
        if type(raw_status) is _M02CompositeStatus:
            try:
                status = AS(raw_status.value)
            except ValueError:
                status = None
        else:
            status = None
        return dict(status=status, contract=None,
                    rule=payload.rule_version, schema=None,
                    semantics=semantics,
                    identity=MARKET_WIDE_SCOPE_KEY, conflict=False)
    if t is FixedCandidateSet:
        return dict(status=payload.artifact_status, contract=None,
                    rule=payload.rule_version,
                    schema=payload.digest_schema_version,
                    semantics=payload.read_semantics,
                    identity=MARKET_WIDE_SCOPE_KEY, conflict=False)
    if t is IndustryLogicEvaluationResult:
        return dict(status=payload.artifact_status,
                    contract=payload.contract_version,
                    rule=payload.m_leg_rule_version,
                    schema=payload.digest_schema_version,
                    semantics=payload.read_semantics,
                    identity=payload.scope_ref.representative_root_id,
                    conflict=False)
    if t is MarketRecognitionResult:
        return dict(status=payload.artifact_status,
                    contract=payload.contract_version,
                    rule=payload.rule_version,
                    schema=payload.digest_schema_version,
                    semantics=payload.read_semantics,
                    identity=payload.representative_root_id,
                    conflict=payload.has_internal_scope_conflict)
    if t is MainlineAdjudicationBatchResult:
        return dict(status=payload.artifact_status, contract=None,
                    rule=payload.rule_version,
                    schema=payload.digest_schema_version,
                    semantics=payload.read_semantics,
                    identity=MARKET_WIDE_SCOPE_KEY, conflict=False)
    if t is EquityDailyAnchorSnapshot:
        return dict(status=payload.artifact_status,
                    contract=payload.contract_version,
                    rule=payload.rule_version,
                    schema=payload.digest_schema_version,
                    semantics=payload.read_semantics,
                    identity=payload.stock_id, conflict=False)
    return None


def _payload_eligibility(payload: Any) -> PE | None:
    """M02 自有发布资格枚举按值归一到 M12/M05 枚举；其余只认 exact PE。"""
    value = payload.digest_publish_eligibility
    if type(payload) in (MarketEnvironmentComposite, EquityDailyAnchorSnapshot):
        if type(value) is not _M02PE:
            return None
        try:
            return PE(value.value)
        except ValueError:
            return None
    return value if type(value) is PE else None


def _common_binding_problems(*, requested_ref: str,
                             result: PinnedAssetReadResult,
                             trade_date: date, cutoff_at: datetime,
                             read_semantics: str) -> list[str]:
    out: list[str] = []
    if type(result) is not PinnedAssetReadResult:
        return ["read_result_type"]
    d, payload = result.descriptor, result.payload_view
    if result.read_status is not AS.COMPLETE:
        out.append("read_status")
    if result.save_status is not SaveStatus.SAVED:
        out.append("save_status")
    if result.pinned_version_ref != requested_ref or is_implicit_ref(requested_ref):
        out.append("pinned_version_ref")
    if type(d) is not AssetDescriptor or payload is None:
        return out + ["descriptor_or_payload"]
    facts = _payload_facts(payload, d.read_semantics)
    if facts is None:
        return out + ["payload_type"]
    checks = {
        "asset_category": d.asset_category is AssetCategory.CORE_AUTHORITATIVE,
        "authority_class": d.authority_class
            is AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        "write_port": d.write_port is WritePortKind.RW,
        "descriptor_ref": d.pinned_version_ref == requested_ref,
        "subject_ref": not is_blank(d.subject_ref),
        "trade_date": d.trade_date == trade_date
            and payload.trade_date == trade_date,
        "cutoff_at": is_aware(d.cutoff_at) and is_aware(payload.cutoff_at)
            and d.cutoff_at == payload.cutoff_at and d.cutoff_at <= cutoff_at,
        "read_semantics": d.read_semantics == read_semantics
            and facts["semantics"] == read_semantics,
        "artifact_status": type(facts["status"]) is AS
            and d.artifact_status is facts["status"]
            and result.artifact_status is facts["status"],
        "publish_eligibility": _payload_eligibility(payload) is not None
            and d.digest_publish_eligibility is _payload_eligibility(payload)
            and result.publish_eligibility is _payload_eligibility(payload),
        "content_digest": is_sha256(d.content_digest)
            and payload.content_digest == d.content_digest,
        "plan": d.plan_id is None and d.plan_version is None
            and d.scope_tag is None,
        "scope_version": d.scope_version == _payload_scope_version(payload),
        "persisted_at": is_aware(d.persisted_at),
        "conflict": facts["conflict"] is False,
    }
    if facts["contract"] is not None and facts["contract"] != d.contract_version:
        checks["payload_contract_version"] = False
    if facts["rule"] != d.rule_version:
        checks["payload_rule_version"] = False
    if facts["schema"] is not None and facts["schema"] != d.digest_schema_version:
        checks["payload_digest_schema_version"] = False
    return out + [k for k, ok in checks.items() if not ok]


def reused_binding_problems(
        *, node: ApprovedRecipeNodeSpec, target_scope_key: str,
        requested_ref: str, result: PinnedAssetReadResult,
        capability: CapabilityVersionSpec, trade_date: date,
        cutoff_at: datetime, read_semantics: str) -> tuple[str, ...]:
    """reused 全绑定（规格包 B）；回问题字段元组，空才可核边。

    PA3/PA4（非法资格/冲突）是绑定问题；FAILED/BLOCKED/UNKNOWN/NE
    已保存状态不是，分别落 R4/R5/R6。subject 以 descriptor 为真源，
    本函数只核非空，服务层不把它再喂交接边冒充独立期望。
    """
    registered = {n.node_id: n for n in REG.CORE_NODES}.get(
        getattr(node, "node_id", None))
    if registered is None or node != registered:
        return ("node_not_registered",)
    if capability != REG.CAPABILITY_VERSION_BY_MODULE[node.producer_module]:
        return ("capability_not_registered",)
    out = _common_binding_problems(
        requested_ref=requested_ref, result=result, trade_date=trade_date,
        cutoff_at=cutoff_at, read_semantics=read_semantics)
    d, payload = result.descriptor, result.payload_view
    if type(d) is not AssetDescriptor or payload is None:
        return tuple(dict.fromkeys(out))
    kind, digest_fn, schema = _PAYLOAD_SPECS[node.node_id]
    if type(payload) is not kind:
        return tuple(dict.fromkeys([*out, "payload_type"]))
    facts = _payload_facts(payload, d.read_semantics)
    checks = {
        "producer_module": d.producer_module == node.producer_module,
        "artifact_kind": d.artifact_kind == node.artifact_kind,
        "target_scope_key": d.target_scope_key == target_scope_key
            and facts["identity"] == target_scope_key,
        "contract_version": d.contract_version == capability.contract_version,
        "rule_version": d.rule_version == capability.rule_version,
        "digest_schema_version": d.digest_schema_version == schema,
    }
    try:
        checks["payload_digest_recomputed"] = digest_fn(payload) == d.content_digest
    except Exception:
        checks["payload_digest_recomputed"] = False
    if type(facts["status"]) is AS and _payload_eligibility(payload) is not None:
        checks["pa_class"] = classify_pa(
            facts["status"], _payload_eligibility(payload),
            has_internal_scope_conflict=facts["conflict"]) not in ("PA3", "PA4")
    return tuple(dict.fromkeys([*out, *(k for k, ok in checks.items() if not ok)]))


def hard_anchor_binding_problems(
        *, requested_ref: str, result: PinnedAssetReadResult,
        trade_date: date, cutoff_at: datetime,
        read_semantics: str) -> tuple[str, ...]:
    """B4-05 窄例外绑定：仅登记硬锚一格，PA4 只在此作受限披露。"""
    out = _common_binding_problems(
        requested_ref=requested_ref, result=result, trade_date=trade_date,
        cutoff_at=cutoff_at, read_semantics=read_semantics)
    d, payload = result.descriptor, result.payload_view
    if type(d) is not AssetDescriptor or type(payload) is not EquityDailyAnchorSnapshot:
        return tuple(dict.fromkeys([*out, "payload_type"]))
    e = REG.HARD_ANCHOR_EXPECTATIONS
    checks = {
        "producer_module": d.producer_module == e["producer_module"],
        "artifact_kind": d.artifact_kind == e["artifact_kind"]
            and payload.artifact_kind == e["artifact_kind"],
        "stock_id": payload.stock_id == e["stock_id"],
        "subject_ref": d.subject_ref == e["subject_ref"],
        "target_scope_key": d.target_scope_key == e["target_scope_key"],
        "scope_version": d.scope_version is None,
        "contract_version": d.contract_version == e["contract_version"],
        "rule_version": d.rule_version == e["rule_version"],
        "digest_schema_version": d.digest_schema_version
            == e["digest_schema_version"],
        "artifact_status": d.artifact_status is e["artifact_status"],
        "publish_eligibility": d.digest_publish_eligibility
            is e["publish_eligibility"],
        "pa_class": classify_pa(d.artifact_status, d.digest_publish_eligibility,
                                has_internal_scope_conflict=False) == "PA4",
        "limitations": type(d.limitations_and_open_disclosures) is tuple
            and bool(d.limitations_and_open_disclosures)
            and all(type(x) is str and x
                    for x in d.limitations_and_open_disclosures),
    }
    try:
        checks["payload_digest_recomputed"] = _anchor_digest(payload) == d.content_digest
    except Exception:
        checks["payload_digest_recomputed"] = False
    return tuple(dict.fromkeys([*out, *(k for k, ok in checks.items() if not ok)]))


def handover_edge_problems(
        edge: HandoverEdgeRecord, *, consumer_node_id: str,
        upstream_ref: str, content_digest: str | None, principal_id: str,
        correlation_id: str) -> tuple[str, ...]:
    """真边来源/绑定核：状态性拒码可披露，绑定/来源/存储码恒问题。"""
    if type(edge) is not HandoverEdgeRecord:
        return ("edge_type",)
    checks = {
        "consumer": edge.bound_consumer_node_id == consumer_node_id,
        "principal": edge.bound_principal_id == principal_id,
        "correlation": edge.bound_correlation_id == correlation_id,
        "edge_kind": edge.edge_kind is HandoverEdgeKind.REQUIRED
            and edge.opt_fail_policy is None,
        "requested_ref": edge.requested_ref == upstream_ref,
        "echoed_ref": edge.echoed_ref == upstream_ref,
        "content_digest": edge.upstream_content_digest == content_digest,
        "edge_id": not is_blank(edge.edge_id)
            and not is_blank(edge.issued_by_coordinator_id),
        "reason_codes": type(edge.reason_codes) is tuple
            and set(edge.reason_codes) <= _STATE_EDGE_CODES,
        "cap_reasons": set(edge.consumption_cap_reasons) <= _STATE_EDGE_CODES,
    }
    return tuple(k for k, ok in checks.items() if not ok)


def semantic_edge_projection(
        edge: HandoverEdgeRecord, *, edge_class: AssemblyEdgeClass,
        upstream_ref_or_rs05_key: str) -> SemanticHandoverEdgeProjection:
    """临时 edge/projection ID 不入摘要；reason codes 排序去重。"""
    return SemanticHandoverEdgeProjection(
        edge.bound_consumer_node_id, edge_class, upstream_ref_or_rs05_key,
        edge.verdict.value, edge.coexisting_ne_present,
        tuple(sorted(set(edge.reason_codes))))


def whole_node_aggregation_problems(
        result: WholeNodeAggregationResult, *, consumer_node_id: str,
        edges: tuple[HandoverEdgeRecord, ...]) -> tuple[str, ...]:
    """聚合只证明边仍在同一 M12Service 登记且绑定全等。

    整节点 verdict 可为 HANDOVER_REJECT_BLOCKED（M07 PA7 状态性拒）；
    只要全部 prerequisite records 原样回来且无绑定/来源码，就不是
    装配失败。records 缺失、守卫失败或绑定/来源码在场才是问题。
    """
    if type(result) is not WholeNodeAggregationResult:
        return ("aggregation_type",)
    codes = {c for e in result.prerequisite_edge_records for c in e.reason_codes}
    checks = {
        "consumer": result.consumer_node_id == consumer_node_id,
        "prerequisite_records": result.prerequisite_edge_records == tuple(edges),
        "optional_records": result.optional_edge_records == (),
        "reason_codes": codes <= _STATE_EDGE_CODES,
    }
    return tuple(k for k, ok in checks.items() if not ok)


def verified_universe_problems(
        verified: VerifiedSubjectUniverse, *,
        attestation: SubjectUniverseAttestation, m05_ref: str,
        m05_digest: str, source: SubjectUniverseSourceSpec,
        principal_id: str, correlation_id: str,
        evaluation: M05UniverseEvaluation) -> tuple[str, ...]:
    """attestation 消费核：凭证逐字段、登记谓词、分区与本地谓词全等。

    本地 evaluation 只作一致性复核，不替代 M12 签发；签发/复核必须
    由同一 M12Service 实例完成（服务层构造合同保证）。
    """
    if type(verified) is not VerifiedSubjectUniverse \
            or type(attestation) is not SubjectUniverseAttestation:
        return ("attestation_type",)
    proof = source.field_completeness_proof
    a = verified.attestation
    checks = {
        "attestation_echo": a == attestation,
        "principal": a.principal_id == principal_id,
        "correlation": a.correlation_id == correlation_id,
        "pinned_version_ref": a.pinned_version_ref == m05_ref,
        "content_digest": a.content_digest == m05_digest,
        "predicate": proof is not None
            and (a.predicate_id, a.predicate_version, a.predicate_digest)
            == (proof.predicate_id, proof.predicate_version,
                proof.predicate_digest)
            and (a.predicate_id, a.predicate_version, a.predicate_digest)
            == (REG.PREDICATE_ID, REG.PREDICATE_VERSION, REG.PREDICATE_DIGEST),
        "path": a.subject_id_field_path == source.subject_id_field_path,
        "universe_digest": a.universe_digest == evaluation.universe_digest,
        "partition_digest": a.partition_digest == evaluation.partition_digest,
        "universe": verified.universe_ids == evaluation.universe_ids,
        "eligible": verified.eligible_ids == evaluation.eligible_ids,
        "skipped": verified.skipped_live_existing_ids
            == evaluation.skipped_live_existing_ids,
        "attestation_id": not is_blank(a.attestation_id),
    }
    return tuple(k for k, ok in checks.items() if not ok)


_REUSED_CODES = {
    "R4": DC.M14_UPSTREAM_DEPENDENCY_FAILED,
    "R5": DC.M14_REUSED_PINNED_BLOCKED_AUDIT,
    "R6": DC.M14_REUSED_PINNED_UNKNOWN_OR_NE,
    "R7": DC.M14_REUSED_PINNED_VALID}
_RA_BY_STATUS = {AS.FAILED: "RA4", AS.BLOCKED: "RA3", AS.UNKNOWN: "RA2",
                 AS.NOT_EVALUABLE: "RA2", AS.COMPLETE: "RA1", AS.PARTIAL: "RA1"}


def _record_diag(code: DC) -> Diagnostic:
    return _diag(code, REG.DIAGNOSTIC_REASON_TEXT[code])


def reused_record(node: ApprovedRecipeNodeSpec, target_scope_key: str,
                  descriptor: AssetDescriptor, edge: HandoverEdgeRecord,
                  capability: CapabilityVersionSpec
                  ) -> AssemblyNodeExecutionRecord:
    """已全绑定+真边核过的 reused 记录（R4/R5/R6/R7，逐类诊断码）。"""
    cell = classify_reused(
        "RR1", r_bind="RB1", r_art=_RA_BY_STATUS[descriptor.artifact_status],
        artifact_status=descriptor.artifact_status)
    code = _REUSED_CODES[cell.cell]
    semantic = (f"{node.node_id}:"
                f"{AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE.value}:"
                f"{descriptor.pinned_version_ref}")
    return AssemblyNodeExecutionRecord(
        node.node_id, node.slot_id, node.track_id, node.producer_module,
        node.entry_kind, target_scope_key, node.declared_role,
        cell.node_status, cell.disposition, cell.forward_consumable,
        SaveStatus.SAVED, descriptor.pinned_version_ref,
        descriptor.artifact_status, descriptor.digest_publish_eligibility,
        edge.upstream_has_coexisting_not_evaluable,
        descriptor.content_digest, capability.contract_version,
        capability.rule_version, semantic_handover_edge_refs=(semantic,),
        diagnostic_codes=(code,), diagnostics=(_record_diag(code),))


def skipped_record(node: ApprovedRecipeNodeSpec, target_scope_key: str,
                   capability: CapabilityVersionSpec
                   ) -> AssemblyNodeExecutionRecord:
    """attestation 已证明的 SKIPPED_LIVE_EXISTING 显式记录（无 ref）。"""
    code = DC.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE
    return AssemblyNodeExecutionRecord(
        node.node_id, node.slot_id, node.track_id, node.producer_module,
        node.entry_kind, target_scope_key, DeclaredNodeRole.REQUIRED_IN_RECIPE,
        AS.NOT_EVALUABLE, ND.SKIPPED_LIVE_EXISTING_AUTHORITATIVE, False,
        SaveStatus.NOT_ATTEMPTED, None, None, None, None, None,
        capability.contract_version, capability.rule_version,
        semantic_handover_edge_refs=(), diagnostic_codes=(code,),
        diagnostics=(_record_diag(code),))


def unsaved_blocked_record(node: ApprovedRecipeNodeSpec, target_scope_key: str,
                           capability: CapabilityVersionSpec
                           ) -> AssemblyNodeExecutionRecord:
    """合同附表 A.2-a2 Cell N5：核心节点阻断未保存（如 M06 F5）显式记录。"""
    code = DC.M14_NODE_UNSAVED_NOT_PUBLISHED
    return AssemblyNodeExecutionRecord(
        node.node_id, node.slot_id, node.track_id, node.producer_module,
        node.entry_kind, target_scope_key, DeclaredNodeRole.REQUIRED_IN_RECIPE,
        AS.BLOCKED, ND.NODE_UNSAVED_NOT_PUBLISHED, False,
        SaveStatus.NOT_ATTEMPTED, None, None, None, None, None,
        capability.contract_version, capability.rule_version,
        semantic_handover_edge_refs=(), diagnostic_codes=(code,),
        diagnostics=(_record_diag(code),))


def stage4_gaps(records: tuple[AssemblyNodeExecutionRecord, ...]
                ) -> tuple[ExplicitGapDisclosureEntry, ...]:
    """skipped/R4/R5/R6/N5 + 硬锚 + optional 四模块 + 龙虎榜（规格包 B）。

    R7 只进 record diagnostic、不进 gaps；reason_text 全取登记人话表。
    样本无 R4 时恰为规格清单；R4/N5 在场如实披露，不藏失败。
    """
    downstream = {"M05_FIXED_CANDIDATES": ("M06_INDUSTRY_LOGIC",
                                           "M07_MARKET_RECOGNITION",
                                           "M08_MAINLINE_ADJUDICATION"),
                  "M06_INDUSTRY_LOGIC": ("M08_MAINLINE_ADJUDICATION",),
                  "M07_MARKET_RECOGNITION": ("M08_MAINLINE_ADJUDICATION",)}
    gap_codes = {DC.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE,
                 DC.M14_REUSED_PINNED_BLOCKED_AUDIT,
                 DC.M14_REUSED_PINNED_UNKNOWN_OR_NE,
                 DC.M14_UPSTREAM_DEPENDENCY_FAILED,
                 DC.M14_NODE_UNSAVED_NOT_PUBLISHED}
    gaps = [ExplicitGapDisclosureEntry(
                code, r.node_id, r.target_scope_key,
                REG.DIAGNOSTIC_REASON_TEXT[code],
                tuple(sorted(set(downstream.get(r.node_id, ())))))
            for r in records for code in r.diagnostic_codes if code in gap_codes]
    gaps.append(ExplicitGapDisclosureEntry(
        DC.M14_RESTRICTED_PINNED_DISCLOSURE, REG.HARD_ANCHOR_NODE_ID,
        REG.HARD_ANCHOR_STOCK_ID,
        REG.DIAGNOSTIC_REASON_TEXT[DC.M14_RESTRICTED_PINNED_DISCLOSURE], ()))
    gaps += [ExplicitGapDisclosureEntry(
                 DC.M14_OPTIONAL_MODULE_NOT_SUPPLIED, node_id, target,
                 REG.DIAGNOSTIC_REASON_TEXT[
                     DC.M14_OPTIONAL_MODULE_NOT_SUPPLIED], ())
             for _m, node_id, target in REG.OPTIONAL_MODULE_DISCLOSURES]
    gaps.append(ExplicitGapDisclosureEntry(
        DC.M14_NO_SUPPLY_PORT_DISCLOSURE, REG.DRAGON_TIGER_DISCLOSURE_NODE_ID,
        REG.DRAGON_TIGER_DISCLOSURE_TARGET,
        REG.DIAGNOSTIC_REASON_TEXT[DC.M14_NO_SUPPLY_PORT_DISCLOSURE], ()))
    return tuple(sorted(gaps, key=lambda g: (g.node_id, g.target_scope_key,
                                              g.gap_code.value)))


def build_stage4_result_set(
        *, request: PostMarketAssemblyRequest,
        recipe: ApprovedRecipeDescriptor,
        live: FullMarketLiveAnchorProjection,
        records: tuple[AssemblyNodeExecutionRecord, ...],
        scope_versions: Mapping[tuple[str, str], str | None],
        hard_anchor_audit: AuditOnlyPinnedRefEntry,
        semantic_edges: tuple[SemanticHandoverEdgeProjection, ...],
        attested_universes: Mapping[str, VerifiedSubjectUniverse]
        ) -> PostMarketReviewResultSet:
    """装配核心纯函数：清单核验、拆分、gaps、状态、摘要、自然键复核。

    任一违约明示 ValueError（服务层整集 BLOCKED 且零 CW）；不查硬门、
    不读写库，纯探针通过不冒充正式正向。
    """
    req = request
    records_t = tuple(sorted(records, key=lambda r: (r.node_id,
                                                     r.target_scope_key)))
    universes = {node_id: SubjectUniverseOutcome(
                     "NONEMPTY" if v.universe_ids else "EMPTY", v.universe_ids)
                 for node_id, v in attested_universes.items()}
    violations = validate_manifest(
        recipe.declared_nodes, records_t, live_verdict=live.live_anchor_verdict,
        live_ids=live.verified_live_mainline_ids, universes=universes,
        attested_universes=attested_universes)
    if violations:
        raise ValueError(f"manifest 违约 {[c.value for c in violations]}")
    pinned, audit = split_refs(records_t, {n.node_id: n
                                           for n in recipe.declared_nodes},
                               scope_versions)
    if hard_anchor_audit.node_id in {r.node_id for r in records_t} \
            or hard_anchor_audit.pinned_version_ref in {
                e.pinned_version_ref for e in (*pinned, *audit)}:
        raise ValueError("硬锚不得进 manifest 或与核心引用重叠")
    audit = tuple(sorted((*audit, hard_anchor_audit),
                         key=lambda e: (e.node_id, e.target_scope_key)))
    pinned = tuple(sorted(pinned, key=lambda e: (e.node_id,
                                                 e.target_scope_key)))
    guards_ok = recipe.slot_criticality_list_approved is True and not any(
        n.declared_role is DeclaredNodeRole.CRITICALITY_UNDECIDED_OPEN
        for n in recipe.declared_nodes)
    cell = classify_assembly(anchor_axis(live.live_anchor_verdict, ()),
                             core_axis(records_t, guards_ok=guards_ok),
                             opt_axis(records_t))
    rs = PostMarketReviewResultSet(
        req.trade_date, req.cutoff_at, READ_SEMANTICS_PHASE1A,
        AssetCategory.APPLICATION_WORKSHOP,
        AuthorityClass.WORKSHOP_APPLICATION_STUDY, req.plan_id,
        req.plan_version, recipe.recipe_kind, recipe.scope_tag,
        req.result_set_version, req.parent_result_set_version_ref,
        tuple(sorted(recipe.declared_capability_versions,
                     key=lambda c: c.module_id)),
        freeze_parameters(req.recipe_parameters),
        tuple(req.filter_rationale_refs),
        FormalHistoryAnchorBundle(live, ()), records_t, pinned, audit,
        stage4_gaps(records_t),
        tuple(sorted(semantic_edges,
                     key=lambda e: (e.consumer_node_id, e.edge_class.value,
                                    e.upstream_ref_or_rs05_key))),
        cell.assembly_status, cell.has_coexisting_not_evaluable,
        cell.digest_publish_eligibility, DIGEST_SCHEMA_VERSION_M14, "", None,
        AssemblySafetyGuardrails())
    rs = replace(rs, content_digest=compute_result_set_digest(rs))
    if result_set_version_from_payload(rs) != req.result_set_version:
        raise ValueError("result_set_version 与载荷重算自然键不符")
    return rs


def build_cw_save_request(
        *, context: ExecutionContext, request: PostMarketAssemblyRequest,
        recipe: ApprovedRecipeDescriptor, result_set: PostMarketReviewResultSet,
        descriptors: tuple[AssetDescriptor, ...],
        hard_anchor_descriptor: AssetDescriptor,
        live_envelope: FormalHistorySnapshotEnvelope, rs05_version: str,
        edges: tuple[HandoverEdgeRecord, ...]) -> ArtifactSaveRequest:
    """CW 保存面逐字段（规格包 B）；确定性排序，禁时间戳/run_id 入 meta。"""
    rs, req = result_set, request
    rs05_key = f"rs05:{SnapshotDomain.REGISTRY_LIVE_IDENTITY.value}:{rs05_version}"
    evidence = [EvidenceRef(
                    evidence_id=f"stage4:{d.pinned_version_ref}",
                    source_system="M12_PINNED_ASSET",
                    source_original_id=d.pinned_version_ref,
                    cutoff_at=d.cutoff_at,
                    source_quality=d.artifact_status.value,
                    adapter_or_rule_version="E2E-STAGE4-v0.1",
                    license_and_retention_class="INTERNAL_PINNED_ASSET",
                    snapshot_or_stable_ref=d.pinned_version_ref,
                    content_hash=d.content_digest)
                for d in descriptors]
    evidence.append(EvidenceRef(
        evidence_id=f"stage4:{rs05_key}", source_system="M12_RS05",
        source_original_id=rs05_key, cutoff_at=live_envelope.cutoff_at,
        source_quality=live_envelope.read_status.value,
        adapter_or_rule_version="E2E-STAGE4-v0.1",
        license_and_retention_class="INTERNAL_PINNED_ASSET",
        snapshot_or_stable_ref=rs05_key, content_hash=None,
        verification_limit_note=(
            "RS-05 envelope 未暴露 content digest，evidence 不伪造哈希")))
    limitations = tuple(sorted({
        "CURRENT_READ_NOT_PIT", "FORMAL_S_LEG_NOT_ENABLED",
        "INTERNAL_ANCHOR_NOT_FORMAL_HISTORY", "INTERNAL_PREVIEW_WITHHELD",
        "RESTRICTED_HARD_ANCHOR_DISCLOSURE", "STALE_CHECK_UNKNOWN",
        *hard_anchor_descriptor.limitations_and_open_disclosures}))
    return ArtifactSaveRequest(
        context=context, operation_channel=OperationChannel.CW_SAVE,
        target_write_port=WritePortKind.CW,
        asset_category=AssetCategory.APPLICATION_WORKSHOP,
        authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
        producer_module="M14", artifact_kind=REG.CW_ARTIFACT_KIND,
        natural_version_key=rs.result_set_version,
        subject_ref=REG.CW_SUBJECT_REF, trade_date=req.trade_date,
        cutoff_at=req.cutoff_at, read_semantics=READ_SEMANTICS_PHASE1A,
        contract_version=REG.CW_CONTRACT_VERSION,
        rule_version=REG.CW_RULE_VERSION,
        digest_schema_version=REG.CW_DIGEST_SCHEMA_VERSION,
        content_digest=rs.content_digest, artifact_status=rs.assembly_status,
        digest_publish_eligibility=rs.digest_publish_eligibility,
        payload_envelope=rs,
        evidence_refs=tuple(sorted(evidence, key=lambda e: e.evidence_id)),
        upstream_pinned_refs=tuple(sorted(
            {*(d.pinned_version_ref for d in descriptors), rs05_key})),
        handover_edges=tuple(edges), scope_version=None,
        parent_version_ref=None, parameter_version=None,
        limitations_and_open_disclosures=limitations,
        plan_id=REG.PLAN_ID, plan_version=REG.PLAN_VERSION,
        scope_tag=recipe.scope_tag.value,
        filter_rationale_refs=tuple(req.filter_rationale_refs),
        pool_change_refs=(), report_type=None, template_version=None,
        referenced_pinned_versions=(), approval_state=None, stale_flag=None,
        human_confirmation_refs=(), target_scope_key=REG.CW_TARGET_SCOPE_KEY,
        contains_formal_state_mutation_intent=False)


# ================= 服务层 C1-C6 =================

def _recursive_strings(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, Mapping):
        return [s for k, x in v.items() for s in [k] + _recursive_strings(x)]
    if isinstance(v, (list, tuple, set, frozenset)):
        return [s for x in v for s in _recursive_strings(x)]
    return []


def _tuple_of(v: Any, kind: type) -> bool:
    return type(v) is tuple and all(type(x) is kind for x in v)


def _request_collections_ok(req) -> bool:
    """F3 MA1：请求集合字段 exact tuple+元素类型，畸形不抛异常。"""
    return type(req.rs05_snapshot_versions) is tuple \
        and all(type(e) is tuple and len(e) == 2
                and type(e[0]) is SnapshotDomain and type(e[1]) is str
                for e in req.rs05_snapshot_versions) \
        and _tuple_of(req.explicit_input_batches, ExplicitInputBatchBinding) \
        and _tuple_of(req.reused_pinned_refs, ExplicitReusedPinnedRefBinding) \
        and _tuple_of(req.restricted_disclosure_refs,
                      ExplicitRestrictedDisclosureRefBinding) \
        and _tuple_of(req.filter_rationale_refs, str) \
        and _tuple_of(req.requested_forbidden_gates_or_strategies, str)


def _declared_nodes_ok(recipe) -> bool:
    return _tuple_of(recipe.declared_nodes, ApprovedRecipeNodeSpec) \
        and all(_tuple_of(n.implicated_rs05_domains, SnapshotDomain)
                and (n.subject_universe_source is None
                     or (type(n.subject_universe_source) is SubjectUniverseSourceSpec
                         and (n.subject_universe_source.field_completeness_proof is None
                              or type(n.subject_universe_source.field_completeness_proof)
                              is SubjectUniverseFieldCompletenessSpec)))
                for n in recipe.declared_nodes)


def _recipe_collections_code(recipe) -> M14DiagnosticCode | None:
    """F3 MA3：方案/节点内集合字段结构守卫，回对应 BLOCKED 诊断码。"""
    if not _declared_nodes_ok(recipe) \
            or not _tuple_of(recipe.declared_capability_versions, CapabilityVersionSpec):
        return DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION
    pol = recipe.a12_whitelist_policy
    if type(pol) is not ApprovedA12ParamWhitelistPolicy \
            or not _tuple_of(pol.allowed_params, ApprovedA12ParamRule) \
            or any(type(r.value_domain) is not A12ExecutableValueDomainSpec
                   or type(r.value_domain.allowed_enum_values) is not tuple
                   or type(r.value_domain.allowed_bool_values) is not tuple
                   for r in pol.allowed_params):
        return DC.M14_INVALID_A12_PARAM_SPEC
    return None


class M14WorkshopAssemblyService:
    """M14.ASSEMBLE_* 唯一公开入口；绝不自动触发 M13。"""

    def __init__(self, *, pinned_read_port: Any = None,
                 formal_history_port: Any = None, handover_port: Any = None,
                 write_port: Any = None, delegated_port: Any = None) -> None:
        # 同实例合同（规格 §3.3）：四端口任一非 None 则全非 None 且两两
        # is 同一 M12Service 并具备 attestation 两法；委派本阶段恒 None。
        ports = (pinned_read_port, formal_history_port, handover_port,
                 write_port)
        if delegated_port is not None:
            raise ValueError("delegated_port 本阶段必须为 None（零委派）")
        if any(x is not None for x in ports):
            if any(x is None for x in ports) \
                    or not all(x is ports[0] for x in ports) \
                    or not callable(getattr(
                        ports[0], "issue_subject_universe_attestation", None)) \
                    or not callable(getattr(
                        ports[0], "verify_subject_universe_attestation", None)):
                raise ValueError(
                    "四端口必须全非 None、两两 is 同一 M12Service 实例"
                    "并具备 attestation 两法")
        self._pinned, self._history = pinned_read_port, formal_history_port
        self._handover, self._write = handover_port, write_port
        self._delegated = None

    # -- C1 前置守卫 --
    def _ma1(self, req, recipe):
        bad = DC.M14_INVALID_REQUEST_OR_CONTEXT
        for f in ("run_id", "correlation_id", "declared_caller_id", "purpose",
                  "plan_id", "plan_version", "result_set_version"):
            v = getattr(req, f)
            if is_blank(v) or ":" in v and f in ("plan_id", "plan_version",
                                                 "result_set_version") \
                    or any(c.isspace() for c in v) and f in (
                        "plan_id", "plan_version", "result_set_version"):
                return bad, None
        if not is_aware(req.cutoff_at) or type(req.trade_date) is not date:
            return DC.M14_INVALID_CUTOFF, None
        if req.read_semantics != READ_SEMANTICS_PHASE1A:
            return DC.M14_INVALID_READ_SEMANTICS, None
        if not _request_collections_ok(req):
            return bad, None
        versions = dict(req.rs05_snapshot_versions)
        if len(versions) != len(req.rs05_snapshot_versions) \
                or SnapshotDomain.REGISTRY_LIVE_IDENTITY not in versions:
            return bad, None
        # 方案集合畸形不在 MA1 崩溃：涉案域暂空，由 MA3 对应诊断码拒识
        implicated = {d for n in recipe.declared_nodes
                      for d in n.implicated_rs05_domains} \
            if _declared_nodes_ok(recipe) else set()
        refs = [req.result_set_version, *versions.values(),
                *(b.batch_value for b in req.explicit_input_batches),
                *(r.pinned_version_ref for r in req.reused_pinned_refs),
                *(r.pinned_version_ref
                  for r in req.restricted_disclosure_refs)]
        refs += [x for x in (req.parent_result_set_version_ref,
                             req.baseline_pinned_result_set_ref) if x is not None]
        if any(is_implicit_ref(x) for x in refs) or not implicated <= set(versions) \
                or any(is_blank(b.batch_key) for b in req.explicit_input_batches) \
                or any(is_blank(r.node_id) or is_blank(r.target_scope_key)
                       for r in req.reused_pinned_refs) \
                or len({(r.node_id, r.target_scope_key)
                        for r in req.reused_pinned_refs}) != len(req.reused_pinned_refs) \
                or any(is_blank(x) for x in req.filter_rationale_refs):
            return (DC.M14_IMPLICIT_LATEST_OR_TMP_FORBIDDEN
                    if any(is_implicit_ref(x) for x in refs) else bad), None
        if recipe.recipe_kind is RecipeKind.A12_PARAM_COMPARE:
            if is_implicit_ref(req.baseline_pinned_result_set_ref):
                return bad, None
        elif req.baseline_pinned_result_set_ref is not None \
                or req.a12_declared_varied_param_name is not None:
            return bad, None
        try:
            canonical = freeze_parameters(req.recipe_parameters)
        except M14DigestError:
            return DC.M14_DIGEST_CANONICALIZATION_FAILED, None
        tokens = set(req.requested_forbidden_gates_or_strategies) | \
            set(_recursive_strings(canonical))
        schedule = {t for t in FORBIDDEN_PHASE1A_RECIPE_OR_GATE_TOKENS
                    if t.startswith("SCHEDULE") or "BACKFILL" in t or "PMR" in t}
        if tokens & schedule or tokens & _SCHEDULE_LITERALS:
            return DC.M14_FORBIDDEN_SCHEDULE_OR_BACKFILL_GATE, None
        if tokens & (FORBIDDEN_PHASE1A_RECIPE_OR_GATE_TOKENS - schedule):
            return DC.M14_DEFERRED_STRATEGY_OR_PHASE1B_FORBIDDEN, None
        if "CORE_RULE_OVERRIDE" in tokens:
            return DC.M14_CORE_RULE_OVERRIDE_FORBIDDEN, None
        return None, canonical

    def _ma2(self, req, recipe):
        p = req.verified_caller_principal
        if p is None or p.m12_principal is None:
            return DC.M14_PERMISSION_DENIED
        m = p.m12_principal
        if any(type(x) is not frozenset for x in (
                p.allowed_recipe_kinds, p.allowed_plan_ids,
                p.delegation_authorized_modules, m.allowed_write_ports,
                m.allowed_producer_modules, m.allowed_plan_ids)) \
                or not isinstance(m.allowed_artifact_kinds_by_module, Mapping):
            return DC.M14_PERMISSION_DENIED
        if not set(m.allowed_write_ports) <= {WritePortKind.CW}:
            return DC.M14_PERMISSION_DENIED  # RW/WR/OP 越权；CMD 无写口枚举
        if req.declared_caller_id != m.principal_id \
                or m.caller_kind is not CallerKind.APP_WORKSHOP_RUNNER \
                or req.execution_mode is not m.execution_mode_bound \
                or set(m.allowed_producer_modules) != {"M14"} \
                or dict(m.allowed_artifact_kinds_by_module) != \
                {"M14": frozenset({M14_CW_ARTIFACT_KIND_AP_R26})} \
                or req.plan_id not in p.allowed_plan_ids \
                or req.plan_id not in m.allowed_plan_ids \
                or set(p.allowed_plan_ids) != set(m.allowed_plan_ids) \
                or recipe.recipe_kind not in p.allowed_recipe_kinds:
            return DC.M14_PERMISSION_DENIED
        if req.execution_mode in READONLY_MODES and (req.persist_to_cw
                                                     or m.allowed_write_ports):
            return DC.M14_READONLY_MODE_WRITE_DENIED
        return None

    def _ma3(self, req, recipe, canonical):
        if (req.plan_id, req.plan_version) != (recipe.plan_id, recipe.plan_version) \
                or recipe.approval_status is not RecipeApprovalStatus.APPROVED:
            return DC.M14_RECIPE_UNAPPROVED_OR_UNKNOWN
        if recipe.scope_tag is not RECIPE_KIND_TO_SCOPE_TAG.get(recipe.recipe_kind):
            return DC.M14_SCOPE_TAG_RECIPE_MISMATCH
        collections_code = _recipe_collections_code(recipe)
        if collections_code is not None:
            return collections_code
        nodes = recipe.declared_nodes
        vers = recipe.declared_capability_versions
        if not nodes or len({n.node_id for n in nodes}) != len(nodes) \
                or len({c.module_id for c in vers}) != len(vers) \
                or any(is_blank(c.module_id) or is_blank(c.contract_version)
                       or is_blank(c.rule_version) for c in vers) \
                or any(n.producer_module not in {c.module_id for c in vers}
                       for n in nodes) \
                or any(is_blank(n.node_id) or is_blank(n.slot_id) or is_blank(n.track_id)
                       or is_blank(n.producer_module) or is_blank(n.entry_kind)
                       or is_blank(n.artifact_kind) for n in nodes) \
                or any(n.enabled_by_recipe is False
                       and n.declared_role is not DeclaredNodeRole.OPTIONAL_IN_RECIPE
                       for n in nodes):
            return DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION
        by_slot: dict[str, list] = {}
        for n in nodes:
            by_slot.setdefault(n.slot_id, []).append(n)
        if any(len(v) > 1 for v in by_slot.values()):
            # 静态可证碰撞/未声明可区分对象源的跨节点共享 slot 一律拒
            return DC.M14_SLOT_SCOPE_UNIQUENESS_VIOLATION
        by_id = {n.node_id: n for n in nodes}
        for n in nodes:
            s = n.subject_universe_source
            if n.scope_cardinality is not NodeScopeCardinality.PER_SUBJECT_OBJECT:
                if s is not None:
                    return DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION
                continue
            if s is None or parse_subject_path(s.subject_id_field_path) is None \
                    or is_blank(s.source_artifact_kind) or not proof_structure_ok(s):
                return DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID
            if s.source_kind is SubjectUniverseSourceKind.UPSTREAM_FIXED_ARTIFACT:
                src = by_id.get(s.source_node_id or "")
                if src is None or src.node_id == n.node_id \
                        or s.source_producer_module != src.producer_module \
                        or s.source_artifact_kind != src.artifact_kind \
                        or is_implicit_ref(s.source_target_scope_key) \
                        or s.source_rs05_domain is not None \
                        or (src.scope_cardinality is NodeScopeCardinality.MARKET_WIDE
                            and s.source_target_scope_key != MARKET_WIDE_SCOPE_KEY):
                    return DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID
            elif s.source_rs05_domain not in n.implicated_rs05_domains \
                    or any(x is not None for x in (s.source_node_id,
                                                   s.source_producer_module,
                                                   s.source_target_scope_key,
                                                   s.field_completeness_proof)):
                return DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID
        # 源引用成环
        for n in nodes:
            seen, cur = set(), n
            while cur.subject_universe_source is not None \
                    and cur.subject_universe_source.source_node_id:
                if cur.node_id in seen:
                    return DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID
                seen.add(cur.node_id)
                cur = by_id[cur.subject_universe_source.source_node_id]
        if recipe.recipe_kind is RecipeKind.A12_PARAM_COMPARE:
            if is_blank(recipe.a12_baseline_plan_id) \
                    or is_blank(recipe.a12_baseline_plan_version) \
                    or (recipe.a12_baseline_plan_id, recipe.a12_baseline_plan_version) \
                    == (recipe.plan_id, recipe.plan_version):
                return DC.M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION
            # OPEN-M14-03 已冻结（Tony 2026-12-28）：PP 静态守卫零基准
            # 读取。白名单 DTO 须与获准常量精确相等（自标 frozen、扩充
            # 条目、改值域一律 AC3）；声明项须为唯一获准参数、存在于
            # MA1 不可变快照且目标值严格落入枚举域（零隐式强转）。
            # 非声明参数名只核字段名合法，其与基准全等由 PB1 后差异
            # 计数严格等于 1 机械保证，不在此自创核心参数清单。
            declared = req.a12_declared_varied_param_name
            if OPEN_M14_03_A12_WHITELIST_FROZEN is not True \
                    or recipe.a12_whitelist_policy \
                    != A12_APPROVED_WHITELIST_POLICY \
                    or declared != A12_APPROVED_PARAM_NAME \
                    or canonical is None or declared not in canonical \
                    or any(type(k) is not str or not _FIELD_KEY.match(k)
                           for k in canonical) \
                    or not a12_value_ok(
                        A12_APPROVED_WHITELIST_POLICY
                        .allowed_params[0].value_domain,
                        canonical[declared]):
                return DC.M14_INVALID_A12_PARAM_SPEC
            return None
        if recipe.a12_baseline_plan_id is not None \
                or recipe.a12_baseline_plan_version is not None:
            return DC.M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION
        return None

    # -- 响应组装 --
    def _response(self, req, recipe, started, *, status, save, outer, job,
                  result_set=None, codes=(), pinned_ref=None, echoed=None,
                  save_diags=(), receipt=None, idempotent_reused=False,
                  m13_handoff_ready=False):
        meta = AssemblyExecutionMetadata(
            req.run_id, req.correlation_id,
            req.verified_caller_principal.m12_principal.principal_id
            if req.verified_caller_principal else None,
            req.execution_mode, started, datetime.now(timezone.utc),
            cw_save_status=save, pinned_result_set_ref=pinned_ref,
            echoed_content_digest=echoed, publish_eligibility=outer,
            idempotent_reused=idempotent_reused,
            job_status=job, cw_receipt=receipt,
            save_diagnostics=tuple(save_diags))
        delivery = ResultSetDeliveryRef(
            pinned_ref, AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
            M14_CW_ARTIFACT_KIND_AP_R26, req.plan_id, req.plan_version,
            recipe.recipe_kind, recipe.scope_tag, req.trade_date,
            req.result_set_version,
            result_set.content_digest if result_set else None,
            status, save, outer, save is SaveStatus.SAVED,
            # WITHHELD 恒 False：调用方只传 classify_cw 已核值
            bool(m13_handoff_ready and outer is not PE.WITHHELD))
        return PostMarketAssemblyResponse(
            status, save, outer, job, delivery, result_set, meta,
            tuple(dict.fromkeys(codes)),
            tuple(_diag(c, c.value) for c in dict.fromkeys(codes)))

    def _context(self, req, purpose=None):
        m = req.verified_caller_principal.m12_principal
        return ExecutionContext(req.run_id, req.correlation_id, m, m.principal_id,
                                m.caller_kind, req.execution_mode, req.trade_date,
                                req.cutoff_at, READ_SEMANTICS_PHASE1A,
                                req.purpose if purpose is None else purpose,
                                req.plan_id, req.plan_version)

    def _read_snapshot(self, req, domain, version):
        if self._history is None:
            return None
        try:
            return self._history.read_formal_history_snapshot(
                FormalHistorySnapshotRequest(
                    self._context(req), OperationChannel.READ_RS05_SNAPSHOT,
                    domain, version, req.trade_date, _AS_OF_BASIS.get(domain),
                    None, None, None))
        except Exception:
            return None

    def _read_pinned(self, req, ref, producer, kind):
        try:
            return self._pinned.read_pinned_asset(PinnedAssetReadRequest(
                self._context(req), OperationChannel.READ_PINNED, ref,
                AssetCategory.CORE_AUTHORITATIVE,
                AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, producer, kind))
        except Exception:
            return None

    def _verify_edge(self, req, *, consumer, ref, result, producer, kind,
                     scope_version):
        """逐槽读后即核真边；subject 不自喂，scope 取载荷派生值。"""
        try:
            return self._handover.verify_pinned_handover_edge(
                PinnedHandoverVerifyRequest(
                    context=self._context(req),
                    operation_channel=OperationChannel.VERIFY_HANDOVER,
                    consumer_node_id=consumer,
                    edge_kind=HandoverEdgeKind.REQUIRED, opt_fail_policy=None,
                    requested_pinned_version_ref=ref, read_result=result,
                    binding=HandoverBindingExpectation(
                        expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
                        expected_authority_class=(
                            AuthorityClass.CORE_AUTHORITATIVE_RESEARCH),
                        expected_producer_module=producer,
                        expected_artifact_kind=kind, expected_plan_id=None,
                        expected_plan_version=None,
                        expected_trade_date=req.trade_date,
                        expected_subject_ref=None,
                        expected_scope_version=scope_version,
                        require_authoritative_coexisting_ne_flag=False,
                        consumer_allows_coexisting_ne_withheld_observe=False)))
        except Exception:
            return None

    @staticmethod
    def _stage4_request_code(req, recipe):
        """登记面封闭核（硬门后、读上游前）；不扩 recipe/槽位/受限口。"""
        from engines.support_engine.stage4_identity import (
            rs05_snapshot_version_for_date,
        )
        expected_rs05_version = rs05_snapshot_version_for_date(req.trade_date)
        anchor = req.restricted_disclosure_refs
        if recipe != REG.RECIPE \
                or req.rs05_snapshot_versions != (
                    (SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                     expected_rs05_version),) \
                or req.explicit_input_batches != () \
                or req.parent_result_set_version_ref is not None \
                or tuple(req.filter_rationale_refs) != REG.FILTER_RATIONALE_REFS \
                or dict(req.recipe_parameters) != {
                    "recipe_digest": REG.RECIPE_DIGEST} \
                or len(anchor) != 1 \
                or anchor[0].disclosure_id != REG.HARD_ANCHOR_DISCLOSURE_ID \
                or anchor[0].target_scope_key != REG.HARD_ANCHOR_STOCK_ID:
            return DC.M14_INVALID_REQUEST_OR_CONTEXT
        nodes = {n.node_id: n for n in REG.CORE_NODES}
        reused = {(r.node_id, r.target_scope_key): r.pinned_version_ref
                  for r in req.reused_pinned_refs}
        market = {(n, MARKET_WIDE_SCOPE_KEY) for n in (
            "M02_MARKET_ENVIRONMENT", "M05_FIXED_CANDIDATES",
            "M08_MAINLINE_ADJUDICATION")}
        if not market <= set(reused) \
                or any(node_id not in nodes for node_id, _t in reused) \
                or any(nodes[n].scope_cardinality
                       is NodeScopeCardinality.MARKET_WIDE
                       and t != MARKET_WIDE_SCOPE_KEY for n, t in reused) \
                or len({*reused.values(), anchor[0].pinned_version_ref}) \
                != len(reused) + 1:
            return DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION
        return None

    def _assemble_a12(self, req, recipe, canonical, started, blocked):
        """A12 单参数对比正向路径（合同附表 A.4 AC4a/AC4b/AC5a/AC5b/AC6）。

        MA1-MA3 已过（含 OPEN-M14-03 冻结白名单 PP 守卫）。此处依次：
        PB1 基准正面准入（M12 READ_PINNED 读默认盘后 CW SAVED 资产，
        descriptor 与载荷双面绑定、摘要重算全等）→ PD 单参差异严格
        等于 1 → PV 共享引用全集与能力版本精确匹配 → 实验结果集
        （共享 manifest/pinned 原样复用、零新 RW、绑定记录固化）→
        可选隔离 CW 保存（实验 plan/scope 键空间，m13 恒 False）。
        任一违约 fail-closed，核心 RW 与基准 CW 零污染。
        """
        declared = req.a12_declared_varied_param_name
        if self._pinned is None:
            return blocked((DC.M14_A12_BASELINE_READ_FAILED,),
                           status=AS.FAILED)
        try:
            result = self._pinned.read_pinned_asset(PinnedAssetReadRequest(
                self._context(req), OperationChannel.READ_PINNED,
                req.baseline_pinned_result_set_ref,
                AssetCategory.APPLICATION_WORKSHOP,
                AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
                M14_CW_ARTIFACT_KIND_AP_R26, recipe.a12_baseline_plan_id,
                recipe.a12_baseline_plan_version))
        except Exception:
            result = None
        if result is None or result.read_status is AS.FAILED:
            return blocked((DC.M14_A12_BASELINE_READ_FAILED,),
                           status=AS.FAILED)
        d, base = result.descriptor, result.payload_view
        if result.read_status is not AS.COMPLETE or d is None \
                or not isinstance(base, PostMarketReviewResultSet) \
                or d.pinned_version_ref \
                != req.baseline_pinned_result_set_ref \
                or d.producer_module != "M14" \
                or d.artifact_kind != M14_CW_ARTIFACT_KIND_AP_R26 \
                or d.asset_category is not AssetCategory.APPLICATION_WORKSHOP \
                or d.authority_class \
                is not AuthorityClass.WORKSHOP_APPLICATION_STUDY \
                or d.plan_id != recipe.a12_baseline_plan_id \
                or d.plan_version != recipe.a12_baseline_plan_version \
                or d.scope_tag \
                != M14ScopeTag.DEFAULT_POST_MARKET_RECIPE.value \
                or d.trade_date != req.trade_date \
                or base.plan_id != recipe.a12_baseline_plan_id \
                or base.plan_version != recipe.a12_baseline_plan_version \
                or base.recipe_kind \
                is not RecipeKind.DEFAULT_POST_MARKET_RECIPE \
                or base.scope_tag \
                is not M14ScopeTag.DEFAULT_POST_MARKET_RECIPE \
                or base.trade_date != req.trade_date \
                or base.cutoff_at != req.cutoff_at \
                or base.a12_comparison_binding is not None \
                or base.assembly_status is AS.FAILED \
                or compute_result_set_digest(base) != base.content_digest \
                or d.content_digest != base.content_digest:
            # 不存在/未保存/实验资产冒充/归属不符/摘要不符：PB2，
            # 绝不读旧内部、绝不进入差异与共享核验。
            return blocked((DC.M14_A12_BASELINE_UNSAVED_OR_INVALID,))
        if not a12_anchor_versions_match(
                req.rs05_snapshot_versions, base.formal_history_anchors):
            return blocked(
                (DC.M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH,))
        try:
            base_params = freeze_parameters(base.recipe_parameters)
        except M14DigestError:
            return blocked((DC.M14_INVALID_A12_PARAM_SPEC,))
        domain = A12_APPROVED_WHITELIST_POLICY.allowed_params[0].value_domain
        if declared not in base_params \
                or not a12_value_ok(domain, base_params[declared]) \
                or not a12_diff_ok(canonical, base_params, declared):
            return blocked((DC.M14_INVALID_A12_PARAM_SPEC,))
        shared = {(x.node_id, x.target_scope_key, x.pinned_version_ref)
                  for x in base.pinned_module_refs}
        reused = {(r.node_id, r.target_scope_key, r.pinned_version_ref)
                  for r in req.reused_pinned_refs}
        if reused != shared \
                or tuple(sorted(recipe.declared_capability_versions,
                                key=lambda c: c.module_id)) \
                != tuple(sorted(base.capability_versions,
                                key=lambda c: c.module_id)):
            return blocked(
                (DC.M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH,))
        binding = ParameterComparisonBindingRecord(
            recipe.a12_baseline_plan_id, recipe.a12_baseline_plan_version,
            req.baseline_pinned_result_set_ref, d.content_digest,
            req.plan_id, req.plan_version, declared,
            base_params[declared], canonical[declared],
            True, True, True, True)
        # manifest 原样继承基准处置形（VALID/UNKNOWN_OR_NE/BLOCKED_AUDIT
        # 均为 reused 真形），不改写状态冒充全 VALID。
        records = base.result_set_manifest
        cell = classify_a12_inherited_result(
            recipe, base.formal_history_anchors, records)
        rs = replace(
            base, plan_id=req.plan_id, plan_version=req.plan_version,
            recipe_kind=RecipeKind.A12_PARAM_COMPARE,
            scope_tag=M14ScopeTag.A12_PARAM_COMPARE_EXPERIMENT,
            result_set_version=req.result_set_version,
            parent_result_set_version_ref=None,
            recipe_parameters=canonical,
            filter_rationale_refs=tuple(req.filter_rationale_refs),
            result_set_manifest=records, a12_comparison_binding=binding,
            assembly_status=cell.assembly_status,
            has_coexisting_not_evaluable=cell.has_coexisting_not_evaluable,
            digest_publish_eligibility=cell.digest_publish_eligibility,
            content_digest="")
        rs = replace(rs, content_digest=compute_result_set_digest(rs))
        try:
            derived_version = result_set_version_from_payload(rs)
        except (TypeError, ValueError, AttributeError, KeyError):
            derived_version = None
        if derived_version != req.result_set_version:
            # 自然键由载荷派生（A12-REG-02），调用方版本不符即拒，
            # 与 stage4 build_stage4_result_set 同口径。
            return blocked(
                (DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION,))
        codes = tuple(dict.fromkeys(
            c for r in rs.result_set_manifest for c in r.diagnostic_codes))
        if not req.persist_to_cw:
            cw = classify_cw(
                "WA0", assembly_status=rs.assembly_status,
                digest_eligibility=rs.digest_publish_eligibility,
                recipe_kind=recipe.recipe_kind)
            return self._response(
                req, recipe, started, status=rs.assembly_status,
                save=cw.cw_save_status, outer=cw.publish_eligibility,
                job=cw.job_status, result_set=rs, codes=codes)
        save_req = ArtifactSaveRequest(
            context=self._context(req),
            operation_channel=OperationChannel.CW_SAVE,
            target_write_port=WritePortKind.CW,
            asset_category=AssetCategory.APPLICATION_WORKSHOP,
            authority_class=AuthorityClass.WORKSHOP_APPLICATION_STUDY,
            producer_module="M14",
            artifact_kind=M14_CW_ARTIFACT_KIND_AP_R26,
            natural_version_key=rs.result_set_version,
            subject_ref=d.subject_ref, trade_date=req.trade_date,
            cutoff_at=req.cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A,
            contract_version=d.contract_version,
            rule_version=d.rule_version,
            digest_schema_version=d.digest_schema_version,
            content_digest=rs.content_digest,
            artifact_status=rs.assembly_status,
            digest_publish_eligibility=rs.digest_publish_eligibility,
            payload_envelope=rs, evidence_refs=tuple(d.evidence_refs),
            upstream_pinned_refs=tuple(sorted(
                {*d.upstream_pinned_refs,
                 req.baseline_pinned_result_set_ref})),
            handover_edges=(), scope_version=None, parent_version_ref=None,
            parameter_version=None,
            limitations_and_open_disclosures=tuple(sorted({
                *d.limitations_and_open_disclosures,
                "A12_PARAM_COMPARE_EXPERIMENT",
                "OPEN_M14_03_WHITELIST_REQUESTED_RETURN_UNIT"})),
            plan_id=req.plan_id, plan_version=req.plan_version,
            scope_tag=recipe.scope_tag.value,
            filter_rationale_refs=tuple(req.filter_rationale_refs),
            pool_change_refs=(), report_type=None, template_version=None,
            referenced_pinned_versions=(), approval_state=None,
            stale_flag=None, human_confirmation_refs=(),
            target_scope_key=d.target_scope_key,
            contains_formal_state_mutation_intent=False)
        try:
            receipt = self._write.save_artifact(save_req)
        except Exception:
            receipt = None
        if receipt is None or receipt.save_status is not SaveStatus.SAVED \
                or is_blank(receipt.pinned_version_ref) \
                or receipt.echoed_content_digest != rs.content_digest \
                or not is_aware(receipt.persisted_at):
            error = getattr(receipt, "error_code", None)
            code = DC(error) if error in {c.value for c in DC} \
                else DC.M14_CW_SAVE_FAILED
            return self._response(
                req, recipe, started, status=rs.assembly_status,
                save=SaveStatus.SAVE_FAILED, outer=PE.NOT_PUBLISHED,
                job=AS.FAILED, result_set=rs, codes=(*codes, code),
                receipt=receipt,
                save_diags=tuple(getattr(receipt, "diagnostics", ()) or ()))
        cw = classify_cw(
            "W-B", assembly_status=rs.assembly_status,
            digest_eligibility=rs.digest_publish_eligibility,
            recipe_kind=recipe.recipe_kind, h_store="HS1",
            k_ver="KV2" if receipt.idempotent_reused else "KV1",
            r_check="RC1")
        return self._response(
            req, recipe, started, status=rs.assembly_status,
            save=SaveStatus.SAVED, outer=rs.digest_publish_eligibility,
            job=rs.assembly_status, result_set=rs, codes=codes,
            pinned_ref=receipt.pinned_version_ref,
            echoed=receipt.echoed_content_digest, receipt=receipt,
            idempotent_reused=bool(receipt.idempotent_reused),
            m13_handoff_ready=cw.m13_handoff_ready,
            save_diags=tuple(receipt.diagnostics))

    def assemble_post_market_review(self, *, request: PostMarketAssemblyRequest,
                                    approved_recipe: ApprovedRecipeDescriptor
                                    ) -> PostMarketAssemblyResponse:
        req, recipe, started = request, approved_recipe, datetime.now(timezone.utc)
        code, canonical = self._ma1(req, recipe)
        code = code or self._ma2(req, recipe)
        code = code or self._ma3(req, recipe, canonical)
        if code is not None:
            return self._response(req, recipe, started, status=AS.BLOCKED,
                                  save=SaveStatus.NOT_ATTEMPTED, outer=PE.WITHHELD,
                                  job=AS.BLOCKED, codes=(code,))

        def blocked(codes, status=AS.BLOCKED):
            return self._response(
                req, recipe, started, status=status,
                save=SaveStatus.NOT_ATTEMPTED, outer=PE.WITHHELD,
                job=status, codes=tuple(codes))

        # B4-01 硬门：MA 后任一 False 立即停，零读上游、零 CW；
        # persist_to_cw=False 不绕门。B-①/A12/委派/多版本恒保持 False。
        gates = (
            (M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN,
             DC.M14_REUSED_PINNED_REJECTED),
            (CLOSED_PREDICATE_REGISTRY_GOVERNANCE_FROZEN,
             DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID),
            (OPEN_M14_01_ALIGNMENT_FROZEN,
             DC.M14_M13_HANDOFF_GATED_OPEN_M14_01),
            (OPEN_M14_02_SLOT_LIST_FROZEN,
             DC.M14_SLOT_CRITICALITY_LIST_UNAPPROVED),
            (OPEN_M14_05_DIGEST_REGISTERED_M12,
             DC.M12_DIGEST_VERIFIER_UNFROZEN))
        if not all(ok is True for ok, _c in gates):
            return blocked(tuple(c for ok, c in gates if ok is not True))
        if recipe.recipe_kind is RecipeKind.A12_PARAM_COMPARE:
            return self._assemble_a12(req, recipe, canonical, started,
                                      blocked)
        if self._pinned is None:
            return blocked((DC.M14_REUSED_PINNED_READ_FAILED,))
        code = self._stage4_request_code(req, recipe)
        if code is not None:
            return blocked((code,))

        principal_id = req.verified_caller_principal.m12_principal.principal_id
        nodes = {n.node_id: n for n in REG.CORE_NODES}
        reused = {(r.node_id, r.target_scope_key): r.pinned_version_ref
                  for r in req.reused_pinned_refs}
        version = req.rs05_snapshot_versions[0][1]
        edges: list[HandoverEdgeRecord] = []
        semantic: list[SemanticHandoverEdgeProjection] = []
        records: list[AssemblyNodeExecutionRecord] = []
        assets: dict[tuple[str, str], tuple[AssetDescriptor, Any]] = {}
        scope_versions: dict[tuple[str, str], str | None] = {}

        # 1) RS-05：读后立即核边；固定内部锚未核验完成即整集阻断。
        env = self._read_snapshot(req, SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                  version)
        live = project_live_anchor(env, version, req)
        if env is None or env.read_status is not AS.COMPLETE \
                or live.live_anchor_verdict not in (
                    LiveAnchorVerdict.VERIFIED_HAS_LIVE,
                    LiveAnchorVerdict.VERIFIED_ZERO_LIVE):
            return blocked((DC.M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE,))
        try:
            rs05_edge = self._handover.verify_rs05_handover_edge(
                Rs05HandoverVerifyRequest(
                    context=self._context(req),
                    operation_channel=OperationChannel.VERIFY_HANDOVER,
                    consumer_node_id=REG.RS05_CONSUMER_NODE_ID,
                    edge_kind=HandoverEdgeKind.REQUIRED, opt_fail_policy=None,
                    rs05_kind=Rs05HandoverKind.FORMAL_HISTORY_SNAPSHOT,
                    snapshot_expectation=Rs05SnapshotExpectation(
                        SnapshotDomain.REGISTRY_LIVE_IDENTITY, version,
                        req.trade_date, None, None, None, None),
                    snapshot_envelope=env))
        except Exception:
            rs05_edge = None
        if rs05_edge is None or handover_edge_problems(
                rs05_edge, consumer_node_id=REG.RS05_CONSUMER_NODE_ID,
                upstream_ref=version, content_digest=None,
                principal_id=principal_id,
                correlation_id=req.correlation_id) \
                or rs05_edge.verdict is not (
                    DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE):
            return blocked((DC.M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE,))
        edges.append(rs05_edge)
        semantic.append(semantic_edge_projection(
            rs05_edge, edge_class=AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE,
            upstream_ref_or_rs05_key=(
                f"rs05:{SnapshotDomain.REGISTRY_LIVE_IDENTITY.value}:{version}")))

        def consume(node, target):
            """读→全绑定→即核边；任一意图失败回诊断码（整集零 CW）。"""
            ref = reused[(node.node_id, target)]
            result = self._read_pinned(req, ref, node.producer_module,
                                       node.artifact_kind)
            if result is None or result.read_status is AS.FAILED:
                return DC.M14_REUSED_PINNED_READ_FAILED
            capability = REG.CAPABILITY_VERSION_BY_MODULE[node.producer_module]
            if reused_binding_problems(
                    node=node, target_scope_key=target, requested_ref=ref,
                    result=result, capability=capability,
                    trade_date=req.trade_date, cutoff_at=req.cutoff_at,
                    read_semantics=READ_SEMANTICS_PHASE1A):
                return DC.M14_REUSED_PINNED_REJECTED
            d, payload = result.descriptor, result.payload_view
            edge = self._verify_edge(
                req, consumer=node.node_id, ref=ref, result=result,
                producer=node.producer_module, kind=node.artifact_kind,
                scope_version=_payload_scope_version(payload))
            if edge is None or handover_edge_problems(
                    edge, consumer_node_id=node.node_id, upstream_ref=ref,
                    content_digest=d.content_digest,
                    principal_id=principal_id,
                    correlation_id=req.correlation_id) \
                    or edge.upstream_artifact_status is not d.artifact_status \
                    or edge.upstream_publish_eligibility \
                    is not d.digest_publish_eligibility:
                return DC.M14_REUSED_PINNED_REJECTED
            edges.append(edge)
            semantic.append(semantic_edge_projection(
                edge, edge_class=AssemblyEdgeClass.WHOLE_NODE_PREREQUISITE,
                upstream_ref_or_rs05_key=ref))
            records.append(reused_record(node, target, d, edge, capability))
            assets[(node.node_id, target)] = (d, payload)
            scope_versions[(node.node_id, target)] = d.scope_version
            return None

        # 2) M02、M05 逐件读后即核边。
        for node_id in ("M02_MARKET_ENVIRONMENT", "M05_FIXED_CANDIDATES"):
            code = consume(nodes[node_id], MARKET_WIDE_SCOPE_KEY)
            if code is not None:
                return blocked((code,))
        m05_d, m05 = assets[("M05_FIXED_CANDIDATES", MARKET_WIDE_SCOPE_KEY)]
        source = REG.M05_CANDIDATE_UNIVERSE_SOURCE
        evaluation = evaluate_m05_candidate_universe(
            payload=m05, descriptor=m05_d, source=source,
            trade_date=req.trade_date, cutoff_at=req.cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A)
        if evaluation is None:
            return blocked((
                DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID,))

        # 3) 同一 M12Service 签发并复核 attestation（不喂自读载荷）。
        try:
            attestation = self._pinned.issue_subject_universe_attestation(
                context=self._context(req, REG.ATTESTATION_ISSUE_PURPOSE),
                pinned_version_ref=m05_d.pinned_version_ref,
                expected_content_digest=m05_d.content_digest, source=source)
            verified = None if attestation is None else \
                self._pinned.verify_subject_universe_attestation(
                    context=self._context(req, REG.ATTESTATION_VERIFY_PURPOSE),
                    attestation=attestation, source=source)
        except Exception:
            attestation, verified = None, None
        if attestation is None or verified is None or verified_universe_problems(
                verified, attestation=attestation,
                m05_ref=m05_d.pinned_version_ref,
                m05_digest=m05_d.content_digest, source=source,
                principal_id=principal_id, correlation_id=req.correlation_id,
                evaluation=evaluation):
            return blocked((
                DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID,))
        from engines.support_engine.stage4_identity import LEGACY_RS05_TRADE_DATE
        expected_full = {(n, MARKET_WIDE_SCOPE_KEY) for n in (
            "M02_MARKET_ENVIRONMENT", "M05_FIXED_CANDIDATES",
            "M08_MAINLINE_ADJUDICATION")} | {
            (n, t) for n in ("M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION")
            for t in verified.eligible_ids}
        expected_m06_unsaved = {(n, MARKET_WIDE_SCOPE_KEY) for n in (
            "M02_MARKET_ENVIRONMENT", "M05_FIXED_CANDIDATES",
            "M08_MAINLINE_ADJUDICATION")} | {
            ("M07_MARKET_RECOGNITION", t) for t in verified.eligible_ids}
        m06_all_unsaved = (
            req.trade_date != LEGACY_RS05_TRADE_DATE
            and set(reused) == expected_m06_unsaved
        )
        if set(reused) != expected_full and not m06_all_unsaved:
            return blocked((
                DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION,))

        # 4) M06 全集（eligible 逐槽读后即核边 + skipped；非 12-03 日全集
        #    F5 未保存则如实记 N5 NODE_UNSAVED_NOT_PUBLISHED），节点完成
        #    立即聚合；再 M07 同法。1024 登记下不许先全读后核边。
        for node_id in ("M06_INDUSTRY_LOGIC", "M07_MARKET_RECOGNITION"):
            node = nodes[node_id]
            capability = REG.CAPABILITY_VERSION_BY_MODULE[node.producer_module]
            if node_id == "M06_INDUSTRY_LOGIC" and m06_all_unsaved:
                records += [unsaved_blocked_record(node, t, capability)
                            for t in verified.eligible_ids]
                records += [skipped_record(node, t, capability)
                            for t in verified.skipped_live_existing_ids]
                continue
            before = len(edges)
            for target in verified.eligible_ids:
                code = consume(node, target)
                if code is not None:
                    return blocked((code,))
                if assets[(node_id, target)][0].scope_version \
                        != m05.candidate_set_version:
                    return blocked((DC.M14_REUSED_PINNED_REJECTED,))
            records += [skipped_record(node, t, capability)
                        for t in verified.skipped_live_existing_ids]
            node_edges = tuple(edges[before:])
            if not node_edges:
                return blocked((DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION,))
            try:
                aggregation = self._handover.aggregate_whole_node_edges(
                    WholeNodeAggregationRequest(
                        context=self._context(req),
                        operation_channel=OperationChannel.AGGREGATE_WHOLE_NODE,
                        consumer_node_id=node_id,
                        whole_node_prerequisite_edges=node_edges,
                        optional_edges=()))
            except Exception:
                aggregation = None
            if aggregation is None or whole_node_aggregation_problems(
                    aggregation, consumer_node_id=node_id, edges=node_edges):
                return blocked((DC.M14_REUSED_PINNED_REJECTED,))

        # 5) M08：绑定集闭合（旧版/研究/集外引用恒拒）。
        code = consume(nodes["M08_MAINLINE_ADJUDICATION"],
                       MARKET_WIDE_SCOPE_KEY)
        if code is not None:
            return blocked((code,))
        m08_d, m08 = assets[("M08_MAINLINE_ADJUDICATION",
                             MARKET_WIDE_SCOPE_KEY)]
        bound_refs = {d.pinned_version_ref for (n, _t), (d, _p) in assets.items()
                      if n in ("M05_FIXED_CANDIDATES", "M06_INDUSTRY_LOGIC",
                               "M07_MARKET_RECOGNITION")}
        if m08.m05_pinned_version_ref != m05_d.pinned_version_ref \
                or m08.m05_candidate_set_version != m05.candidate_set_version \
                or m08_d.scope_version != m05.candidate_set_version \
                or set(m08_d.upstream_pinned_refs) != bound_refs \
                or len(m08_d.upstream_pinned_refs) != len(bound_refs):
            return blocked((DC.M14_REUSED_PINNED_REJECTED,))

        # 6) 硬锚 audit：pinned 读后立即核边，不进 recipe/manifest。
        anchor_ref = req.restricted_disclosure_refs[0].pinned_version_ref
        anchor_result = self._read_pinned(
            req, anchor_ref, "M02",
            REG.HARD_ANCHOR_EXPECTATIONS["artifact_kind"])
        if anchor_result is None or anchor_result.read_status is AS.FAILED:
            return blocked((DC.M14_REUSED_PINNED_READ_FAILED,))
        if hard_anchor_binding_problems(
                requested_ref=anchor_ref, result=anchor_result,
                trade_date=req.trade_date, cutoff_at=req.cutoff_at,
                read_semantics=READ_SEMANTICS_PHASE1A):
            return blocked((DC.M14_REUSED_PINNED_REJECTED,))
        anchor_d = anchor_result.descriptor
        anchor_edge = self._verify_edge(
            req, consumer=REG.HARD_ANCHOR_NODE_ID, ref=anchor_ref,
            result=anchor_result, producer="M02",
            kind=REG.HARD_ANCHOR_EXPECTATIONS["artifact_kind"],
            scope_version=None)
        if anchor_edge is None or handover_edge_problems(
                anchor_edge, consumer_node_id=REG.HARD_ANCHOR_NODE_ID,
                upstream_ref=anchor_ref,
                content_digest=anchor_d.content_digest,
                principal_id=principal_id,
                correlation_id=req.correlation_id):
            return blocked((DC.M14_REUSED_PINNED_REJECTED,))
        edges.append(anchor_edge)
        semantic.append(semantic_edge_projection(
            anchor_edge, edge_class=AssemblyEdgeClass.DOMAIN_LOCAL,
            upstream_ref_or_rs05_key=anchor_ref))
        anchor_audit = AuditOnlyPinnedRefEntry(
            REG.HARD_ANCHOR_SLOT_ID, REG.HARD_ANCHOR_NODE_ID,
            REG.HARD_ANCHOR_STOCK_ID, "M02",
            REG.HARD_ANCHOR_EXPECTATIONS["artifact_kind"],
            DeclaredNodeRole.RESTRICTED_DISCLOSURE_ONLY,
            ND.RESTRICTED_PINNED_DISCLOSURE_AUDIT, anchor_ref,
            anchor_d.content_digest)

        # 7) 装配、摘要与自然键复核；保存前 M05 ref/digest 再核全等。
        try:
            rs = build_stage4_result_set(
                request=req, recipe=recipe, live=live,
                records=tuple(records), scope_versions=scope_versions,
                hard_anchor_audit=anchor_audit,
                semantic_edges=tuple(semantic),
                attested_universes={"M06_INDUSTRY_LOGIC": verified,
                                    "M07_MARKET_RECOGNITION": verified})
        except (ValueError, TypeError, KeyError):
            return blocked((
                DC.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION,))
        codes = tuple(dict.fromkeys(
            c for r in rs.result_set_manifest for c in r.diagnostic_codes))
        if not req.persist_to_cw:
            cw = classify_cw("WA0", assembly_status=rs.assembly_status,
                             digest_eligibility=rs.digest_publish_eligibility,
                             recipe_kind=recipe.recipe_kind)
            return self._response(
                req, recipe, started, status=rs.assembly_status,
                save=cw.cw_save_status, outer=cw.publish_eligibility,
                job=cw.job_status, result_set=rs, codes=codes)
        again = self._read_pinned(req, m05_d.pinned_version_ref, "M05",
                                  "FIXED_CANDIDATE_SET")
        if again is None or again.read_status is not AS.COMPLETE \
                or again.descriptor is None \
                or again.descriptor.pinned_version_ref \
                != m05_d.pinned_version_ref \
                or again.descriptor.content_digest != m05_d.content_digest:
            return blocked((
                DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID,))

        # 8) CW 真实保存；已发起保存失败才 SAVE_FAILED / job FAILED。
        descriptors = tuple(sorted(
            [*(d for d, _p in assets.values()), anchor_d],
            key=lambda d: d.pinned_version_ref))
        try:
            receipt = self._write.save_artifact(build_cw_save_request(
                context=self._context(req), request=req, recipe=recipe,
                result_set=rs, descriptors=descriptors,
                hard_anchor_descriptor=anchor_d, live_envelope=env,
                rs05_version=version, edges=tuple(edges)))
        except Exception:
            receipt = None
        if receipt is None or receipt.save_status is not SaveStatus.SAVED \
                or is_blank(receipt.pinned_version_ref) \
                or receipt.echoed_content_digest != rs.content_digest \
                or not is_aware(receipt.persisted_at):
            error = getattr(receipt, "error_code", None)
            code = DC(error) if error in {c.value for c in DC} \
                else DC.M14_CW_SAVE_FAILED
            return self._response(
                req, recipe, started, status=rs.assembly_status,
                save=SaveStatus.SAVE_FAILED, outer=PE.NOT_PUBLISHED,
                job=AS.FAILED, result_set=rs, codes=(*codes, code),
                receipt=receipt,
                save_diags=tuple(getattr(receipt, "diagnostics", ()) or ()))
        cw = classify_cw(
            "W-B", assembly_status=rs.assembly_status,
            digest_eligibility=rs.digest_publish_eligibility,
            recipe_kind=recipe.recipe_kind, h_store="HS1",
            k_ver="KV2" if receipt.idempotent_reused else "KV1",
            r_check="RC1")
        return self._response(
            req, recipe, started, status=rs.assembly_status,
            save=SaveStatus.SAVED, outer=rs.digest_publish_eligibility,
            job=rs.assembly_status, result_set=rs, codes=codes,
            pinned_ref=receipt.pinned_version_ref,
            echoed=receipt.echoed_content_digest, receipt=receipt,
            idempotent_reused=bool(receipt.idempotent_reused),
            m13_handoff_ready=cw.m13_handoff_ready,
            save_diags=tuple(receipt.diagnostics))
