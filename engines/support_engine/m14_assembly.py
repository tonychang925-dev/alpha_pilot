"""AlphaPilot Phase 1A M14 盘后复盘装配引擎（Contract v0.1，WS-01）。

依据 AP-PHASE1A-M14-CONTRACT-v0.1.md §1-§7+附表 A（166 真实可达终态
= A.1 99 + A.2 39 + A.3 15 + A.4 13，另 92 don't-care）与详细设计
v0.1 C1-C6。纯分类器/摘要/路径解析/清单核验与 M14WorkshopAssemblyService
同居一文件，服务层调用同一套纯逻辑、无测试旁路。只装配、不计算、
不改正式状态、零调用 M13、CURRENT_READ；零 SQL、零 fallback/mock/
默认值填充、零隐式 latest。

结构性硬门（常量 False，无构造器/载荷/环境/注册表注入开关；DTO 内
同名布尔字段即使被填 True 也只与常量合取，绝不解锁，同 M13 B1 先例）：
- DEV-M14-01（F-02 r3，Tony 带入开发修正）：FIELD_COMPLETENESS_
  ATTESTATION 与 CLOSED_COMPLETENESS_PREDICATE 缺可信签发主体/源
  Schema 授权/谓词注册治理——同载荷自报 complete=True 或仅已注册+
  digest 匹配绝不能准入对象全集 U。两条证明路径恒 fail-closed，
  NC2 零调用零正向；§2.4.1 六项源绑定/路径解析/重复与截断拒绝/
  哨兵断言全部保留（顺序：结构/绑定/路径校验先行留痕，准入恒拒）。
- OPEN-M14-01：m13_handoff_ready 恒 False，不宣称 M13 可消费（M13
  AP_R26_PAYLOAD_SHAPE_FROZEN=False 与 OPEN-M13-10 仍在，本文件不改
  M13、不发明其未冻结载荷形状/投影字段）。
- OPEN-M14-02：槽位清单未冻结，无 NC1 时恒 NC2，COMPLETE 不可达。
- OPEN-M14-03：A12 白名单未冻结，A12 恒止于 MA3/AC3，零基准读取；
  封闭值域纯校验保留供冻结后与反例机械核验（版本化 Schema 校验器
  未注册恒不可判定）。
- OPEN-M14-04：委派策略未冻结，新执行恒 N2b 零调用零 RW，委派端口
  即使注入也绝不调用；零跨主体边重放（本文件不签发交接边）。
- OPEN-M14-05：M14-DIGEST-v1 未注册 M12，CW 写恒 WA1 SAVE_FAILED
  （M12_DIGEST_VERIFIER_UNFROZEN），不调用写口造回执、不放宽 WITHHELD。
- OPEN-M14-06：多版本生效规则未定，只认显式 result_set_version，
  不覆写、不取 latest。OPEN-M14-07：上游未就绪局部隔离 fail-closed。

合同未定/冲突选择（原文未给唯一定义处，fail-closed 并在此登记）：
1. 文件头争议：设计与 Contract 均自标 DRAFT/NOT_FROZEN「不授权代码
   开发」，派单（Mira #15 7637995926）明言字面残留、以 Tony 冻结
   合并为准；按派单实现，争议登记不自裁。
2. 文件落点合同未明文：照 M12/M13 先例 core/contracts/m14.py +
   engines/support_engine/m14_assembly.py。服务构造面未定：M12 读/
   历史/写口与委派口构造注入，缺失不造假实现（历史口缺失=锚读故障
   FAILED，固定读口缺失=R1 FAILED，写口受 OPEN-05 硬门不调用）。
3. 冻结 M12 AssetDescriptor 无 target_scope_key（scope_tag 是 CW 隔离
   标签不等价）：复用绑定谓词合取结构性常量
   M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN=False（无注入开关），服务层
   恒 RB2 并返回完整 NodeCell（即使载体自带同名字段亦不放行、不崩溃），
   不冒充、不改 M12；故服务层 REUSED 正向不可达，纯分类器保留 R4-R7.
4. RS-05 截面 records 载体形状未冻结：Live 主线 id 只认记录的
   mainline_id 字段（Mapping 键或 DTO 属性，缺/重/非法即 ANCHOR_
   BLOCKED）；PER_SUBJECT 的 IMPLICATED_RS05_SNAPSHOT 路径对
   {"records": records} 载体解析。涉案域适用性：LIVE_SCOPE 仅
   VERIFIED_HAS_LIVE 读取，其余声明域恒读（先验角色兼供 M11-E3，
   不因 0 Live 省略）。expected_as_of_basis 按 M12 合同注释配给。
5. 合法空对象全集（非 S1/S2）合同明言不擅增 19 态表外枚举、未指定
   disposition：硬锁 NOT_EVALUABLE 哨兵断言，disposition 暂记
   UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED 并在此登记待裁（OPEN-02
   下整集恒 NC2，不影响终态）。
6. 核心规则覆写无冻结参数登记表：MA1 只检禁入 token/时刻字面与
   A12 mutates_layer_b_core_rule 显式标记，不自创核心参数清单。
   A12 unit 无值侧单位字段：只核 unit 非空非空白（同单位声明）。
7. 节点依赖图（谁依赖谁）合同 DTO 无边声明字段：服务层 D_in 只由
   涉案 RS-05 锚与 Live 守卫归约，跨节点交接须 OPEN-04 消费者主体
   协议冻结后才可做；未冻结前新执行恒 N2b，不发明依赖边/交接边
   （handover_edges 如实为空）。阶段内多项违约只报首命中码。
8. CW 写口：OPEN-05 未注册前不发起真实 CW_SAVE（零正式库副作用
   优先，终态 WA1 与 A.3 一致）；真库测试另以真实 M12 写口实证
   UNFROZEN 拒识。只读模式 persist=True 在 MA2 拦截，WA2 仅分类器。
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
from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    AssetCategory, AuthorityClass, CallerKind, ExecutionContext, ExecutionMode,
    FormalHistorySnapshotRequest, OperationChannel, PinnedAssetReadRequest,
    SaveHandoverReceipt, SnapshotDomain, WritePortKind,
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
    ApprovedA12ParamWhitelistPolicy, CapabilityVersionSpec,
    ExplicitInputBatchBinding, ExplicitReusedPinnedRefBinding,
    SubjectUniverseFieldCompletenessSpec,
)
from engines.support_engine.m12_collaboration import classify_pa

DC = M14DiagnosticCode
AS = ArtifactStatus
PE = PublishEligibility
ND = NodeAssemblyDisposition

# --- 结构性硬门（解冻只能 Owner 冻结后改代码常量） ---
FIELD_COMPLETENESS_TRUSTED_AUTHORITY_FROZEN = False   # DEV-M14-01 通道 B-①
CLOSED_PREDICATE_REGISTRY_GOVERNANCE_FROZEN = False   # DEV-M14-01 通道 B-②
OPEN_M14_01_ALIGNMENT_FROZEN = False
OPEN_M14_02_SLOT_LIST_FROZEN = False
OPEN_M14_03_A12_WHITELIST_FROZEN = False
OPEN_M14_04_DELEGATION_POLICY_FROZEN = False
OPEN_M14_05_DIGEST_REGISTERED_M12 = False
OPEN_M14_06_MULTI_VERSION_RULE_FROZEN = False
A12_SCHEMA_VALIDATOR_REGISTRY_FROZEN = False
M12_DESCRIPTOR_TARGET_SCOPE_KEY_FROZEN = False  # F2：冻结 M12 无此字段，复用绑定恒 RB2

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


def is_blank(v: Any) -> bool:
    return not isinstance(v, str) or not v.strip()


def is_implicit_ref(v: Any) -> bool:
    return is_blank(v) or v.strip().lower() in FORBIDDEN_IMPLICIT_VERSION_TOKENS \
        or v.strip().upper().startswith("TMP")


def is_aware(v: Any) -> bool:
    return isinstance(v, datetime) and v.tzinfo is not None and v.utcoffset() is not None


def is_sha256(v: Any) -> bool:
    return isinstance(v, str) and bool(_SHA256.match(v))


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


# ================= §2.4.1 路径 / 对象全集准入 =================

def parse_subject_path(path: Any) -> tuple[str, ...] | None:
    """EBNF：$ segment+，至少一个 []；回段序列（[] 字面）或 None。"""
    if not isinstance(path, str) or not path.startswith("$") or len(path) < 3:
        return None
    rest, segs = path[1:], []
    while rest:
        if rest.startswith("[]"):
            segs.append("[]"); rest = rest[2:]
        elif rest.startswith("."):
            m = re.match(r"\.([A-Za-z_][A-Za-z0-9_]*)", rest)
            if not m:
                return None
            segs.append(m.group(1)); rest = rest[m.end():]
        else:
            return None
    return tuple(segs) if "[]" in segs else None


def parse_attestation_path(path: Any) -> tuple[str, ...] | None:
    if not isinstance(path, str) or not path.startswith("$."):
        return None
    parts = path[2:].split(".")
    return tuple(parts) if parts and all(_FIELD_KEY.match(p) for p in parts) else None


_SIGNAL_NAMES = frozenset({"truncated", "has_more", "is_subset",
                           "next_page_token", "total_count"})
_MAPPING_TYPES = frozenset({dict, OrderedDict, MappingProxyType})
_SCALAR_TYPES = frozenset({type(None), bool, int, float, str, bytes, Decimal,
                           date, datetime, time, UUID})
_NT_INTERNALS = frozenset({"_fields", "_field_defaults", "_make", "_replace",
                           "_asdict"})


def _dto_class_clean(cls: type, field_names: frozenset) -> bool:
    """冻结 DTO 类面：信号属性/字段外数据属性（含 ClassVar/额外 slot）/
    动态属性钩子一律不洁；只许字段、dunder、NamedTuple 内部与方法。"""
    for klass in cls.__mro__:
        if klass in (object, tuple):
            continue
        for name, attr in vars(klass).items():
            if name in ("__getattr__", "__getattribute__"):
                return False
            if name in field_names or name in _NT_INTERNALS \
                    or (name.startswith("__") and name.endswith("__")):
                continue
            if name in _SIGNAL_NAMES:
                return False
            if type(attr) not in (FunctionType, classmethod, staticmethod,
                                  property):
                return False
    return True


def _instance_dict(node: Any) -> dict | None:
    try:
        d = object.__getattribute__(node, "__dict__")
    except AttributeError:
        return None
    return d if type(d) is dict else {"\x00": 1}   # 非 dict 即不洁


def _dto_fields(node: Any) -> dict[str, Any] | None:
    """干净冻结具名 DTO 字段表（frozen dataclass 或 NamedTuple），其余 None：
    字段外实例附加属性、类级信号/数据属性、缺字段均不认（H1 白名单）。"""
    if is_dataclass(node) and not isinstance(node, type) \
            and node.__dataclass_params__.frozen:
        names = tuple(f.name for f in _dc_fields(node))
        d = _instance_dict(node) or {}
        if len(set(names)) != len(names) or not set(d) <= set(names) \
                or not _dto_class_clean(type(node), frozenset(names)):
            return None
        out = {}
        for name in names:   # 只读实例 dict/slot 本身，不取类默认值冒充
            if name in d:
                out[name] = d[name]
                continue
            slot = next((vars(k)[name] for k in type(node).__mro__
                         if type(vars(k).get(name)) is MemberDescriptorType), None)
            if slot is None:
                return None
            try:
                out[name] = slot.__get__(node)
            except AttributeError:
                return None
        return out
    if isinstance(node, tuple) and type(node) is not tuple:
        names = vars(type(node)).get("_fields") or next(
            (vars(k)["_fields"] for k in type(node).__mro__[1:]
             if "_fields" in vars(k)), None)
        if type(names) is tuple and len(names) == len(node) \
                and all(type(n) is str for n in names) \
                and len(set(names)) == len(names) \
                and not (_instance_dict(node) or {}) \
                and _dto_class_clean(type(node), frozenset(names)):
            return dict(zip(names, node))
    return None


def _field(node: Any, key: str) -> tuple[bool, Any]:
    if type(node) in _MAPPING_TYPES:
        return (key in node, node.get(key))
    try:
        dto = _dto_fields(node)
    except Exception:
        return (False, None)   # 畸形 DTO 面无法证明，拒识
    return (key in dto, dto.get(key)) if dto is not None else (False, None)


def _named_violation(f: dict, seen: frozenset, depth: int) -> bool:
    """具名层五类信号 exact 规则（F1 不变）+ 值递归白名单。"""
    if any(k in f and f[k] is not False
           for k in ("truncated", "has_more", "is_subset")):
        return True
    if "next_page_token" in f and f["next_page_token"] is not None:
        return True
    if "total_count" in f:
        total = f["total_count"]
        arrays = [v for k, v in f.items() if k != "total_count"
                  and type(v) in (list, tuple)]
        if type(total) is not int or len(arrays) != 1 or len(arrays[0]) != total:
            return True
    return any(_scan(v, seen, depth + 1) for v in f.values())


def _scan(node: Any, seen: frozenset, depth: int) -> bool:
    if depth > 100 or id(node) in seen:   # 过深/循环无法证明完整，拒识
        return True
    t = type(node)
    if t in _SCALAR_TYPES:   # exact 标量；子类（含附加属性）不在白名单
        return t in (datetime, time) and node.tzinfo is not None \
            and type(node.tzinfo) not in (timezone, ZoneInfo)
    seen = seen | {id(node)}
    if isinstance(node, Enum):
        d = _instance_dict(node) or {}
        return d.get("_name_") in _SIGNAL_NAMES or "_value_" not in d \
            or not set(d) <= {"_value_", "_name_", "__objclass__", "_sort_order_"} \
            or any(n in _SIGNAL_NAMES for k in t.__mro__ for n in vars(k)) \
            or _scan(d["_value_"], seen, depth + 1)
    if t in _MAPPING_TYPES:   # exact dict/OrderedDict/MappingProxyType
        if _instance_dict(node) or any(type(k) is not str for k in node):
            return True   # 附加属性/非 str 键（含信号 tuple 键）
        return _named_violation(dict(node), seen, depth)
    if t in (list, tuple):   # exact；信号名二元组不论载体一律拒识
        if len(node) == 2 and type(node[0]) is str and node[0] in _SIGNAL_NAMES:
            return True
        return any(_scan(v, seen, depth + 1) for v in node)
    if t is frozenset:   # 元素递归核验；set 不在白名单
        return any(_scan(v, seen, depth + 1) for v in node)
    dto = _dto_fields(node)
    if dto is not None:
        return _named_violation(dto, seen, depth)
    return True   # 未知结构（set/非冻结/自定义/未知容器/子类）即拒


def _truncation_signal(node: Any) -> bool:
    """§2.4.1(1)(3) 载荷完整性（F1+H1）：规范类型白名单递归扫描，
    截断/子集/分页未尽信号或完整性无法证明（未知结构/循环/异常）
    一律 True=fail-closed，不只补字面反例。"""
    try:
        return _scan(node, frozenset(), 0)
    except Exception:   # 扫描本身异常=无法证明完整，拒识不放行
        return True

def extract_subject_ids(payload: Any, path: str) -> tuple[str, ...] | None:
    """确定性解析全量 fail-closed：缺失/null/类型错/重复/截断恒 None。"""
    segs = parse_subject_path(path)
    if segs is None or payload is None or _truncation_signal(payload):
        return None
    nodes = [payload]
    for seg in segs:
        nxt = []
        for n in nodes:
            if seg == "[]":
                if type(n) not in (list, tuple):
                    return None
                nxt.extend(n)
            else:
                ok, v = _field(n, seg)
                if not ok or v is None:
                    return None
                nxt.append(v)
        nodes = nxt
    reserved = {SUBJECTS_ALL_SENTINEL_SCOPE_KEY, LIVE_MAINLINES_ALL_SENTINEL_SCOPE_KEY,
                MARKET_WIDE_SCOPE_KEY} | set(FORBIDDEN_IMPLICIT_VERSION_TOKENS)
    out = []
    for v in nodes:
        if type(v) is not str or not v.strip() or v in reserved \
                or any(ord(c) < 0x20 or ord(c) == 0x7F for c in v) \
                or v != unicodedata.normalize("NFC", v.strip()):
            return None
        out.append(v)
    if len(set(out)) != len(out):   # 重复规范化 ID 严禁静默去重
        return None
    present, legal = _field(payload, "is_verified_legal_empty")
    if present and (type(legal) is not bool or legal != (len(out) == 0)):
        return None   # 顶层合法空集标志须 exact bool 且双向一致（F1）
    return tuple(sorted(out))


def proof_structure_ok(spec: SubjectUniverseSourceSpec) -> bool:
    p = spec.field_completeness_proof
    if p is None:
        return True
    if p.proof_kind is SubjectUniverseCompletenessProofKind.FIELD_COMPLETENESS_ATTESTATION:
        return parse_attestation_path(p.attestation_field_path) is not None \
            and (p.attestation_expected_value is True
                 or (isinstance(p.attestation_expected_value, str)
                     and bool(p.attestation_expected_value.strip()))) \
            and p.attestation_target_path_binding == spec.subject_id_field_path \
            and p.predicate_id is None and p.predicate_version is None \
            and p.predicate_digest is None
    return not is_implicit_ref(p.predicate_id) \
        and not is_implicit_ref(p.predicate_version) \
        and is_sha256(p.predicate_digest) \
        and p.attestation_field_path is None \
        and p.attestation_expected_value is None \
        and p.attestation_target_path_binding is None


@dataclass(frozen=True)
class SubjectUniverseSourceFacts:
    """运行期实际源产物事实（六项绑定+载荷；RS-05 用 anchor 字段）。"""
    artifact_status: ArtifactStatus | None = None
    payload: Any = None
    node_id: str | None = None
    producer_module: str | None = None
    artifact_kind: str | None = None
    target_scope_key: str | None = None
    pinned_version_ref: str | None = None
    content_digest: str | None = None
    expected_pinned_version_ref: str | None = None
    expected_content_digest: str | None = None
    forward_consumable: bool = False
    snapshot_domain: SnapshotDomain | None = None
    echoed_snapshot_version: str | None = None
    requested_snapshot_version: str | None = None
    version_and_date_binding_verified: bool = False
    anchor_verdict: str | None = None   # ANCHOR_COMPLETE/UNKNOWN/BLOCKED/FAILED


@dataclass(frozen=True)
class SubjectUniverseOutcome:
    branch: str          # NONEMPTY / EMPTY / FAILED / BLOCKED / UNKNOWN
    universe: tuple[str, ...] = ()
    nc2_violation: bool = False


def _six_binding_ok(spec: SubjectUniverseSourceSpec, f: SubjectUniverseSourceFacts,
                    source_node: ApprovedRecipeNodeSpec | None) -> bool:
    return f.node_id == spec.source_node_id \
        and f.producer_module == spec.source_producer_module \
        and (source_node is None or f.producer_module == source_node.producer_module) \
        and f.artifact_kind == spec.source_artifact_kind \
        and (source_node is None or f.artifact_kind == source_node.artifact_kind) \
        and f.target_scope_key == spec.source_target_scope_key \
        and not is_implicit_ref(f.pinned_version_ref) \
        and f.pinned_version_ref == f.expected_pinned_version_ref \
        and is_sha256(f.content_digest) \
        and f.content_digest == f.expected_content_digest


def admit_subject_universe(spec: SubjectUniverseSourceSpec,
                           facts: SubjectUniverseSourceFacts,
                           source_node: ApprovedRecipeNodeSpec | None = None
                           ) -> SubjectUniverseOutcome:
    """§2.4.1(1)-(4) + DEV-M14-01：通道 B 两证明恒拒，校验保留。"""
    blocked = SubjectUniverseOutcome("BLOCKED", (), True)
    if spec.source_kind is SubjectUniverseSourceKind.IMPLICATED_RS05_SNAPSHOT:
        if facts.anchor_verdict == "ANCHOR_FAILED":
            return SubjectUniverseOutcome("FAILED")
        if facts.anchor_verdict == "ANCHOR_UNKNOWN":
            return SubjectUniverseOutcome("UNKNOWN")
        if facts.anchor_verdict != "ANCHOR_COMPLETE" \
                or facts.snapshot_domain is not spec.source_rs05_domain \
                or facts.artifact_kind != spec.source_artifact_kind \
                or facts.echoed_snapshot_version != facts.requested_snapshot_version \
                or is_implicit_ref(facts.requested_snapshot_version) \
                or facts.version_and_date_binding_verified is not True \
                or facts.artifact_status is not AS.COMPLETE:
            return blocked
        ids = extract_subject_ids(facts.payload, spec.subject_id_field_path)
        if ids is None:
            return blocked
        return SubjectUniverseOutcome("NONEMPTY" if ids else "EMPTY", ids)
    st = facts.artifact_status
    if st is AS.FAILED:
        return SubjectUniverseOutcome("FAILED")
    if st is AS.UNKNOWN:
        return SubjectUniverseOutcome("UNKNOWN")
    # 六项绑定/证明结构/路径先行校验（留痕口径），准入再判
    binding = _six_binding_ok(spec, facts, source_node)
    ids = extract_subject_ids(facts.payload, spec.subject_id_field_path) \
        if binding and proof_structure_ok(spec) else None
    if st is not AS.COMPLETE or not facts.forward_consumable or not binding \
            or ids is None:
        # PARTIAL 无证明/自报 True/已注册+digest 匹配全在此恒拒（DEV-M14-01：
        # 两可信权威常量 False，通道 B 不存在放行分支）
        return blocked
    return SubjectUniverseOutcome("NONEMPTY" if ids else "EMPTY", ids)


def validate_manifest(specs: tuple[ApprovedRecipeNodeSpec, ...],
                      records: tuple[AssemblyNodeExecutionRecord, ...], *,
                      live_verdict: LiveAnchorVerdict,
                      live_ids: tuple[str, ...],
                      universes: Mapping[str, SubjectUniverseOutcome],
                      pinned_refs: tuple[PinnedModuleRefEntry, ...] = ()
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
    return tuple(dict.fromkeys(codes))


def split_refs(records: tuple[AssemblyNodeExecutionRecord, ...],
               specs: Mapping[str, ApprovedRecipeNodeSpec],
               scope_versions: Mapping[tuple[str, str], str | None] | None = None
               ) -> tuple[tuple[PinnedModuleRefEntry, ...],
                          tuple[AuditOnlyPinnedRefEntry, ...]]:
    """pinned 仅 forward_consumable；已保存非正向仅入 audit。"""
    scope_versions = scope_versions or {}
    pinned, audit = [], []
    for r in records:
        if r.pinned_version_ref is None or not is_sha256(r.upstream_content_digest):
            continue
        kind = specs[r.node_id].artifact_kind
        if r.forward_consumable and r.upstream_artifact_status is not None \
                and r.upstream_publish_eligibility is not None \
                and r.capability_contract_version and r.capability_rule_version:
            pinned.append(PinnedModuleRefEntry(
                r.slot_id, r.node_id, r.target_scope_key, r.producer_module, kind,
                r.pinned_version_ref, r.upstream_content_digest,
                scope_versions.get((r.node_id, r.target_scope_key)),
                r.capability_contract_version, r.capability_rule_version,
                r.upstream_artifact_status, r.upstream_publish_eligibility,
                r.upstream_has_coexisting_not_evaluable))
        elif not r.forward_consumable:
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
                 formal_history_port: Any = None, write_port: Any = None,
                 delegated_port: Any = None) -> None:
        self._pinned, self._history = pinned_read_port, formal_history_port
        self._write, self._delegated = write_port, delegated_port  # 硬门下不调用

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
                *(r.pinned_version_ref for r in req.reused_pinned_refs)]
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
            # OPEN-M14-03 结构性硬门：白名单 DTO 即使自标 frozen 亦 AC3
            return DC.M14_INVALID_A12_PARAM_SPEC
        if recipe.a12_baseline_plan_id is not None \
                or recipe.a12_baseline_plan_version is not None:
            return DC.M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION
        return None

    # -- 响应组装 --
    def _response(self, req, recipe, started, *, status, save, outer, job,
                  result_set=None, codes=(), pinned_ref=None, echoed=None,
                  save_diags=()):
        meta = AssemblyExecutionMetadata(
            req.run_id, req.correlation_id,
            req.verified_caller_principal.m12_principal.principal_id
            if req.verified_caller_principal else None,
            req.execution_mode, started, datetime.now(timezone.utc),
            cw_save_status=save, pinned_result_set_ref=pinned_ref,
            echoed_content_digest=echoed, publish_eligibility=outer,
            job_status=job, save_diagnostics=tuple(save_diags))
        delivery = ResultSetDeliveryRef(
            pinned_ref, AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY, "M14",
            M14_CW_ARTIFACT_KIND_AP_R26, req.plan_id, req.plan_version,
            recipe.recipe_kind, recipe.scope_tag, req.trade_date,
            req.result_set_version,
            result_set.content_digest if result_set else None,
            status, save, outer, save is SaveStatus.SAVED,
            False)   # OPEN-M14-01：m13_handoff_ready 恒 False
        return PostMarketAssemblyResponse(
            status, save, outer, job, delivery, result_set, meta,
            tuple(dict.fromkeys(codes)),
            tuple(_diag(c, c.value) for c in dict.fromkeys(codes)))

    def _context(self, req):
        m = req.verified_caller_principal.m12_principal
        return ExecutionContext(req.run_id, req.correlation_id, m, m.principal_id,
                                m.caller_kind, req.execution_mode, req.trade_date,
                                req.cutoff_at, READ_SEMANTICS_PHASE1A, req.purpose,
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

    def _reused_cell(self, req, node, scope, ref):
        """A.2-b 服务层：RR3/RR2/RB2（M12 无 target_scope_key 恒 RB2）。"""
        if self._pinned is None:
            return classify_reused("RR3"), DC.M14_REUSED_PINNED_READ_FAILED, None
        try:
            r = self._pinned.read_pinned_asset(PinnedAssetReadRequest(
                self._context(req), OperationChannel.READ_PINNED, ref,
                AssetCategory.CORE_AUTHORITATIVE,
                AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                node.producer_module, node.artifact_kind))
        except Exception:
            r = None
        if r is None or r.read_status is AS.FAILED:
            return classify_reused("RR3"), DC.M14_REUSED_PINNED_READ_FAILED, None
        d = r.descriptor
        if r.read_status is not AS.COMPLETE or r.payload_view is None \
                or r.save_status is not SaveStatus.SAVED or d is None \
                or r.pinned_version_ref != ref or not r.projection_id \
                or r.publish_eligibility in (None, PE.NOT_PUBLISHED):
            return classify_reused("RR2"), DC.M14_REUSED_PINNED_REJECTED, None
        bound = reused_binding_ok(
            producer_module=d.producer_module, artifact_kind=d.artifact_kind,
            target_scope_key=getattr(d, "target_scope_key", None),
            trade_date=d.trade_date, artifact_status=d.artifact_status,
            digest_publish_eligibility=d.digest_publish_eligibility,
            node=node, scope=scope, expected_trade_date=req.trade_date)
        # F2：bound 结构性恒 False；即使未来常量翻转而正向未实现，
        # 亦 fail-closed 恒 RB2 完整 NodeCell，绝不回 None 使调用方崩溃
        _ = bound
        return classify_reused("RR1", r_bind="RB2"), \
            DC.M14_REUSED_PINNED_REJECTED, None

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
        versions = dict(req.rs05_snapshot_versions)
        live_env = self._read_snapshot(req, SnapshotDomain.REGISTRY_LIVE_IDENTITY,
                                       versions[SnapshotDomain.REGISTRY_LIVE_IDENTITY])
        live = project_live_anchor(live_env,
                                   versions[SnapshotDomain.REGISTRY_LIVE_IDENTITY], req)
        domains = sorted({d for n in recipe.declared_nodes
                          for d in n.implicated_rs05_domains
                          if d is not SnapshotDomain.REGISTRY_LIVE_IDENTITY
                          and (d is not SnapshotDomain.LIVE_SCOPE
                               or live.live_anchor_verdict
                               is LiveAnchorVerdict.VERIFIED_HAS_LIVE)},
                         key=lambda d: d.value)
        envs, anchors = {}, []
        for d in domains:
            envs[d] = self._read_snapshot(req, d, versions[d])
            anchors.append(project_implicated_anchor(envs[d], d, versions[d], req))
        anchor_by = {a.snapshot_domain: a for a in anchors}
        vers = {c.module_id: c for c in recipe.declared_capability_versions}
        reused = {(r.node_id, r.target_scope_key): r.pinned_version_ref
                  for r in req.reused_pinned_refs}
        records: list[AssemblyNodeExecutionRecord] = []
        universes: dict[str, SubjectUniverseOutcome] = {}
        codes: list[DC] = [d.code and DC(d.code) for a in [live, *anchors]
                           for d in a.diagnostics]

        def record(node, scope, cell_status, disp, code=None, *, ne=None):
            c = vers[node.producer_module]
            r = AssemblyNodeExecutionRecord(
                node.node_id, node.slot_id, node.track_id, node.producer_module,
                node.entry_kind, scope, node.declared_role, cell_status, disp,
                False, SaveStatus.NOT_ATTEMPTED, None, None, None, ne, None,
                c.contract_version, c.rule_version,
                diagnostic_codes=(code,) if code else (),
                diagnostics=(_diag(code, node.node_id),) if code else ())
            records.append(r)
            if code:
                codes.append(code)
            return r

        def run_node(node, scope):
            ref = reused.get((node.node_id, scope))
            if ref is not None:
                cell, code, _ = self._reused_cell(req, node, scope, ref)
                return record(node, scope, cell.node_status, cell.disposition, code)
            verdicts = [anchor_by[d].anchor_verdict for d in node.implicated_rs05_domains
                        if d in anchor_by]
            if node.requires_verified_live_mainlines:
                if live.live_anchor_verdict is LiveAnchorVerdict.ANCHOR_FAILED:
                    verdicts.append(ImplicatedAnchorVerdict.ANCHOR_FAILED)
                elif live.live_anchor_verdict is LiveAnchorVerdict.ANCHOR_BLOCKED:
                    verdicts.append(ImplicatedAnchorVerdict.ANCHOR_BLOCKED)
            d_in = "D4" if ImplicatedAnchorVerdict.ANCHOR_FAILED in verdicts else \
                "D3" if ImplicatedAnchorVerdict.ANCHOR_BLOCKED in verdicts else \
                "D2" if ImplicatedAnchorVerdict.ANCHOR_UNKNOWN in verdicts else "D1"
            unk = node.requires_verified_live_mainlines and \
                live.live_anchor_verdict is LiveAnchorVerdict.LIVE_SNAPSHOT_UNKNOWN
            cell = classify_new_execution_pre(d_in, g_unk_live=unk, g_adm_ok=False)
            code = {"N1": DC.M14_UPSTREAM_DEPENDENCY_FAILED,
                    "N2a": DC.M14_UPSTREAM_DEPENDENCY_BLOCKED,
                    "N_UNK": DC.M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED,
                    "N2b": DC.M14_READONLY_MODE_WRITE_DENIED
                    if req.execution_mode in READONLY_MODES
                    else DC.M14_DELEGATION_UNAUTHORIZED}[cell.cell]
            return record(node, scope, cell.node_status, cell.disposition, code,
                          ne=False if cell.cell == "N_UNK" else None)

        for node in recipe.declared_nodes:
            skip = classify_skip(
                zero_live_inapplicable=node.requires_verified_live_mainlines and
                live.live_anchor_verdict is LiveAnchorVerdict.VERIFIED_ZERO_LIVE,
                optional_not_enabled=node.declared_role
                is DeclaredNodeRole.OPTIONAL_IN_RECIPE and not node.enabled_by_recipe)
            if node.scope_cardinality is NodeScopeCardinality.PER_SUBJECT_OBJECT:
                s = node.subject_universe_source
                if s.source_kind is SubjectUniverseSourceKind.IMPLICATED_RS05_SNAPSHOT:
                    a = anchor_by.get(s.source_rs05_domain)
                    facts = SubjectUniverseSourceFacts(
                        artifact_status=a.read_status if a else None,
                        payload={"records": tuple(envs[s.source_rs05_domain].records)}
                        if a and envs.get(s.source_rs05_domain) else None,
                        artifact_kind=s.source_artifact_kind if a else None,
                        snapshot_domain=s.source_rs05_domain,
                        echoed_snapshot_version=a.echoed_snapshot_version if a else None,
                        requested_snapshot_version=versions.get(s.source_rs05_domain),
                        version_and_date_binding_verified=
                        bool(a and a.version_and_date_binding_verified),
                        anchor_verdict=a.anchor_verdict.value if a else "ANCHOR_BLOCKED")
                else:
                    src = next((r for r in records if r.node_id == s.source_node_id
                                and r.target_scope_key == s.source_target_scope_key),
                               None)
                    facts = SubjectUniverseSourceFacts(
                        artifact_status=src.node_status if src else AS.BLOCKED,
                        node_id=s.source_node_id)
                outcome = admit_subject_universe(
                    s, facts, next((n for n in recipe.declared_nodes
                                    if n.node_id == s.source_node_id), None))
                universes[node.node_id] = outcome
                if skip is not None:
                    # S1/S2 最高优先；清单核验对跳过节点仍按哨兵状态断言，
                    # 故全集分支登记为对应哨兵态
                    universes[node.node_id] = SubjectUniverseOutcome("EMPTY")
                    record(node, SUBJECTS_ALL_SENTINEL_SCOPE_KEY, skip.node_status,
                           skip.disposition,
                           DC.M14_VERIFIED_ZERO_LIVE_SKIP if skip.cell == "S1"
                           else DC.M14_OPTIONAL_NODE_NOT_ENABLED)
                elif outcome.branch == "NONEMPTY":
                    for scope in outcome.universe:
                        run_node(node, scope)
                else:
                    st, disp, code = {
                        "EMPTY": (AS.NOT_EVALUABLE,
                                  ND.UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED, None),
                        "FAILED": (AS.FAILED, ND.UPSTREAM_DEPENDENCY_FAILED,
                                   DC.M14_UPSTREAM_DEPENDENCY_FAILED),
                        "BLOCKED": (AS.BLOCKED, ND.UPSTREAM_DEPENDENCY_BLOCKED,
                                    DC.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID),
                        "UNKNOWN": (AS.UNKNOWN,
                                    ND.UPSTREAM_DEPENDENCY_UNKNOWN_UNINVOKED,
                                    DC.M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED),
                    }[outcome.branch]
                    record(node, SUBJECTS_ALL_SENTINEL_SCOPE_KEY, st, disp, code,
                           ne=False if outcome.branch == "UNKNOWN" else None)
                continue
            scopes = [MARKET_WIDE_SCOPE_KEY] \
                if node.scope_cardinality is NodeScopeCardinality.MARKET_WIDE else \
                list(live.verified_live_mainline_ids) \
                if live.live_anchor_verdict is LiveAnchorVerdict.VERIFIED_HAS_LIVE \
                else [LIVE_MAINLINES_ALL_SENTINEL_SCOPE_KEY]
            for scope in scopes:
                if skip is not None:
                    record(node, scope, skip.node_status, skip.disposition,
                           DC.M14_VERIFIED_ZERO_LIVE_SKIP if skip.cell == "S1"
                           else DC.M14_OPTIONAL_NODE_NOT_ENABLED)
                else:
                    run_node(node, scope)
        records_t = tuple(sorted(records, key=lambda r: (r.node_id, r.target_scope_key)))
        violations = validate_manifest(recipe.declared_nodes, records_t,
                                       live_verdict=live.live_anchor_verdict,
                                       live_ids=live.verified_live_mainline_ids,
                                       universes=universes)
        codes.extend(violations)
        if not OPEN_M14_02_SLOT_LIST_FROZEN:
            codes.append(DC.M14_SLOT_CRITICALITY_LIST_UNAPPROVED)
        guards_ok = not violations and OPEN_M14_02_SLOT_LIST_FROZEN \
            and recipe.slot_criticality_list_approved is True \
            and not any(n.declared_role is DeclaredNodeRole.CRITICALITY_UNDECIDED_OPEN
                        for n in recipe.declared_nodes)
        cell = classify_assembly(
            anchor_axis(live.live_anchor_verdict,
                        tuple(a.anchor_verdict for a in anchors)),
            core_axis(records_t, guards_ok=bool(guards_ok)), opt_axis(records_t))
        pinned, audit = split_refs(records_t, {n.node_id: n
                                               for n in recipe.declared_nodes})
        gaps = tuple(ExplicitGapDisclosureEntry(c, r.node_id, r.target_scope_key,
                                                c.value)
                     for r in records_t for c in r.diagnostic_codes)
        rs = PostMarketReviewResultSet(
            req.trade_date, req.cutoff_at, READ_SEMANTICS_PHASE1A,
            AssetCategory.APPLICATION_WORKSHOP,
            AuthorityClass.WORKSHOP_APPLICATION_STUDY, req.plan_id, req.plan_version,
            recipe.recipe_kind, recipe.scope_tag, req.result_set_version,
            req.parent_result_set_version_ref,
            tuple(sorted(recipe.declared_capability_versions,
                         key=lambda c: c.module_id)),
            canonical, tuple(sorted(set(req.filter_rationale_refs))),
            FormalHistoryAnchorBundle(live, tuple(anchors)), records_t, pinned,
            audit, gaps, (), cell.assembly_status,
            cell.has_coexisting_not_evaluable, cell.digest_publish_eligibility,
            DIGEST_SCHEMA_VERSION_M14, "", None, AssemblySafetyGuardrails())
        rs = replace(rs, content_digest=compute_result_set_digest(rs))
        if not req.persist_to_cw:
            cw = classify_cw("WA0", assembly_status=cell.assembly_status,
                             digest_eligibility=cell.digest_publish_eligibility,
                             recipe_kind=recipe.recipe_kind)
            return self._response(req, recipe, started, status=cell.assembly_status,
                                  save=cw.cw_save_status, outer=cw.publish_eligibility,
                                  job=cw.job_status, result_set=rs, codes=codes)
        # OPEN-M14-05：M14-DIGEST-v1 未注册 M12，CW 写恒 WA1（不调用写口）
        cw = classify_cw("WA1", assembly_status=cell.assembly_status,
                         digest_eligibility=cell.digest_publish_eligibility,
                         recipe_kind=recipe.recipe_kind)
        codes.append(DC.M12_DIGEST_VERIFIER_UNFROZEN)
        return self._response(
            req, recipe, started, status=cell.assembly_status,
            save=cw.cw_save_status, outer=cw.publish_eligibility, job=cw.job_status,
            result_set=rs, codes=codes,
            save_diags=(_diag(DC.M12_DIGEST_VERIFIER_UNFROZEN,
                              "M14-DIGEST-v1 未注册 M12（OPEN-M14-05）"),))
