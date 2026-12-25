"""Frozen M11 Contract v0.1.2 public contracts.

Immutable DTOs and Protocol boundaries only. No SQL or fallback behavior.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from enum import Enum
from typing import Any, Protocol

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    ArtifactStatus,      # 统一六态全序: FAILED(6) > BLOCKED(5) > UNKNOWN(4) > NOT_EVALUABLE(3) > PARTIAL(2) > COMPLETE(1)
    PublishEligibility,  # PUBLISHABLE / PUBLISHABLE_WITH_LIMITS / WITHHELD / NOT_PUBLISHED
    SaveStatus,          # SAVED / SAVE_FAILED / NOT_ATTEMPTED
)

DIGEST_SCHEMA_VERSION = "M11-DIGEST-v1"
RULE_VERSION_DEFAULT = "M11-v0.1.2"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
SSE_AUTHORIZED_EXCHANGE = "SSE"
F10_SOURCE_RETIRED_STATUS = "SOURCE_RETIRED"
DEPENDENCY_NONE = "NONE"

INDEPENDENT_TWO_BOARD_DOMAIN_ID = "INDEPENDENT_TWO_BOARD"
INDEPENDENT_TWO_BOARD_PATH_ID = "PATH_INDEPENDENT_TWO_BOARD"
PATH_ID_GENE = "PATH_GENE"
PATH_ID_STRONG_TREND = "PATH_STRONG_TREND"
PATH_ID_ZHONGJUN = "PATH_ZHONGJUN"
POOL_SNAPSHOT_BASIS_T_MINUS_1 = "T_MINUS_1_POOL_BASELINE"
ROLE_SNAPSHOT_BASIS_T_MINUS_1 = "T_MINUS_1_PRIOR_ANCHOR"
ROLE_SNAPSHOT_BASIS_LIFECYCLE_AS_OF_T = "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T"  # 仅 E3 生命周期角色当前生效截面可用；绝不用于 E1 或重开 M10 先验锚
UNATTRIBUTED_THEME_REF = "UNATTRIBUTED_OR_UNKNOWN"
H14_REFERENCE_MEAN_10D = 100

# Contract v0.1.2 §3.3 normative diagnostic-code table.  Keeping the closed
# set beside the DTO vocabulary makes drift executable instead of documentary.
M11_CONTRACT_DIAGNOSTIC_CODES = frozenset({
    "M11_ALREADY_IN_OBSERVATION_POOL", "M11_ALREADY_IN_POOL_SKIPPED",
    "M11_AP_R7_NOT_LIVE_OR_BLOCKED", "M11_CALENDAR_EXCHANGE_BLOCKED",
    "M11_CALENDAR_READ_FAILED", "M11_CALENDAR_UNKNOWN",
    "M11_CUTOFF_ORDER_VIOLATION", "M11_EMPTY_ACTIVE_POOL",
    "M11_EMPTY_UNIVERSE", "M11_EMPTY_VERIFIED_SCOPE",
    "M11_F10_SOURCE_RETIRED", "M11_FORBIDDEN_INPUT_DETECTED",
    "M11_FORMAL_FADE_EXIT_TRIGGERED", "M11_FORMAL_FADE_SOURCE_FORBIDDEN_OR_BLOCKED",
    "M11_INTERNAL_ENGINE_FAILED", "M11_INVALID_CUTOFF",
    "M11_INVALID_REQUEST_CONTEXT", "M11_INVARIANT_VIOLATION",
    "M11_LIFECYCLE_RULE_TBD", "M11_LIVE_OR_SCOPE_UNKNOWN",
    "M11_M01_DF07_BLOCKED", "M11_M01_ECHO_MISMATCH_BLOCKED",
    "M11_M01_FACT_CONTRADICTION_BLOCKED", "M11_M01_FACT_READ_FAILED",
    "M11_M01_ROWS_MISSING_UNKNOWN", "M11_M03_NON_SSE_BLOCKED",
    "M11_M03_READ_FAILED", "M11_M03_TECH_COMPONENT_CONTRADICTION_BLOCKED",
    "M11_M03_TECH_COMPONENT_NOT_EVALUABLE", "M11_M03_UNPINNED_OR_MISMATCH",
    "M11_M09_E1_NOT_EVALUABLE", "M11_M09_E1_READ_FAILED",
    "M11_M09_E1_UNKNOWN_R_C7_REJECTED", "M11_M09_E1_UNPINNED_OR_MISMATCH",
    "M11_M12_SAVE_FAILED", "M11_MA10_EXIT_TRIGGERED",
    "M11_MA10_WINDOW_INSUFFICIENT", "M11_MARKET_CLOSED",
    "M11_PINNED_VERSION_MISMATCH", "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION",
    "M11_POOL_SNAPSHOT_UNKNOWN", "M11_REVIEW_BOARD_EFFECT_UNKNOWN",
    "M11_REVIEW_CHANNEL_GATE_UNKNOWN", "M11_REVIEW_CHANNEL_LINE_BROKEN_PENDING",
    "M11_REVIEW_FOLLOWER_AUDIT", "M11_REVIEW_HARD2_EXCLUSION_UNKNOWN",
    "M11_REVIEW_MA150_EXEMPTED_BY_BOARDS", "M11_REVIEW_MA150_EXEMPTED_BY_IDENTITY",
    "M11_REVIEW_MA150_GATE_UNKNOWN", "M11_ROLE_IDENTITY_UNKNOWN_HOLD",
    "M11_ROLE_SNAPSHOT_CONFLICT_OR_BLOCKED", "M11_ROLE_SNAPSHOT_UNKNOWN",
    "M11_RS05_SNAPSHOT_READ_FAILED", "M11_SIGNAL3_OBSERVED",
    "M11_STRONG_V17_CONTRACT_GATE_PENDING", "M11_STRONG_V17_GATE_VIOLATION",
    "M11_STUDY_VERSION_CONFLICT", "M11_ZERO_LIVE_DAY",
})

# OPEN-M11-01 原件与 ch3_base 不可变锚定常量（同 commit 7abb0da958b1698d1e6ecf3af5e5f4e3c6ee200c）
STRONG_V17_REPO = "ai-theme-knowledge"
STRONG_V17_BRANCH = "feat/ch1-m01-u05-script"
STRONG_V17_COMMIT_SHA = "7abb0da958b1698d1e6ecf3af5e5f4e3c6ee200c"
STRONG_V17_FILE_PATH = "project-control/pan-hou-fu-pan/scripts/ch3_m02_u01/ch3_m02_u01_strong.py"
STRONG_V17_BLOB_SHA = "0b1eba1ad9b2da0226cde356b987ce67a3af9d22"
STRONG_V17_SHA256 = "b4f8e7ebf6c6e830f36a67b6f74b15eeba3ed32c1f00ce3b9287969477a8f35a"
STRONG_V17_RULE_VERSION = "ch3-strong-v1.7-cgate-20261203"
STRONG_V17_GATE_REF = f"{STRONG_V17_RULE_VERSION}@{STRONG_V17_SHA256}"

CH3_BASE_FILE_PATH = "project-control/pan-hou-fu-pan/scripts/ch3_base/ch3_base.py"
CH3_BASE_BLOB_SHA = "a703f306fbc5546ad6a0470c4876248da2a4d7ab"
CH3_BASE_SHA256 = "18ec1ec1872280faf74550d153dea595f2c4416d35d5e302e5d179c540ccf852"
CH3_BASE_REF = f"{CH3_BASE_FILE_PATH}@{CH3_BASE_BLOB_SHA}"

PLATFORM_SUPPORT_FILE_PATH = "project-control/pan-hou-fu-pan/scripts/ch3_base/platform_support.py"
PLATFORM_SUPPORT_BLOB_SHA = "a3c440621dcc8e75f8e89af07394b59c0c8b782c"
PLATFORM_SUPPORT_SHA256 = "d03440e256e065e483471f8ed89808d4157b62520c4b39cfc37ea1b01c642770"
PLATFORM_SUPPORT_REF = f"{PLATFORM_SUPPORT_FILE_PATH}@{PLATFORM_SUPPORT_BLOB_SHA}"

# 已裁定固定口径常量（与原件 strong v1.7 一致）
GENE_LU_WINDOW_OPEN_DAYS = 6                # Rule A 近 6 开市日含 T（Tony 2026-12-01 裁定 supersede 7 日）
SIGNAL3_LU_WINDOW_OPEN_DAYS = 7             # 信号③ 自有 7 开市日窗口（严禁与 Rule A 6 日混用）
BOARD_EFFECT_MIN_LU_COUNT = 2               # 板块效应：成员 B1 涨停 >= 2
BOARD_EFFECT_MIN_STRONG_COUNT = 3           # 板块效应：成员强势（涨停或涨幅 >= 7%）>= 3
BOARD_EFFECT_STRONG_PCT_THRESHOLD = "0.07"
STAGE2_MA30W_MIN_WEEKS = 34                 # 30 周线向上最低周数（<34 -> UNKNOWN）
RULE_D_TREND_SCORE_MIN = "70"               # Rule D 第 5 项趋势分 >= 70（五选二）
RULE_D_MIN_TRUE_COUNT = 2
GENE_MIN_PASS_COUNT = 3                     # 基因路线 {A,B,C,D} TRUE 计数下限

# [P] 试运行参数常量（R7：维持试行待后续终裁；冻结本 Contract 不等于终裁）
TRIAL_MA150_GATE_WINDOW = 20                # [P] MA150 近 20 交易日变化窗口
TRIAL_MA150_GATE_TOL = "-0.005"             # [P] MA150 变化 < -0.5% 硬剔除
TRIAL_POSITION_RANK_FLOOR = 20              # [P] 基因路线身位地板：线内成交额名次 <= 20
TRIAL_STRONG_TREND_AMOUNT_RANK_TOP = 3      # [P] 强趋势路线主线树内成交额名次 <= 3
TRIAL_STRONG_TREND_MA5_DAYS = 3             # [P] 强趋势路线连续收盘站上 MA5 交易日数
TRIAL_SUPPORT_LOW_WINDOW = 20               # [P] hard2 支撑失守与缩量回踩支撑前 20 日最低价窗口
TRIAL_NEW_HIGH_WINDOW = 60                  # 强势 7 条第 6 条：60 日新高窗口
TRIAL_NEW_HIGH_RECENT = 20                  # [P] 强势 7 条第 6 条：近 20 日内出现 60 日新高
TRIAL_RULE2_EVIDENCE_WINDOW = 10            # [P] 强势 7 条第 2 条只记证据窗口
TRIAL_RULE7_EVIDENCE_WINDOW = 10            # [P] 强势 7 条第 7 条只记证据窗口
TRIAL_CHANNEL_BASING_MIN_DAYS = 5           # [P] 下降通道破线筑底最短观察期


class M11EntryKind(str, Enum):
    E1_MAINLINE_POOL_ADMISSION = "E1_MAINLINE_POOL_ADMISSION"
    E2_INDEPENDENT_TWO_BOARD_OBSERVATION = "E2_INDEPENDENT_TWO_BOARD_OBSERVATION"
    E3_POOL_LIFECYCLE_STUDY = "E3_POOL_LIFECYCLE_STUDY"


class QualificationDomainType(str, Enum):
    MAINLINE = "MAINLINE"
    INDEPENDENT_TWO_BOARD = "INDEPENDENT_TWO_BOARD"


class SecurityBoard(str, Enum):
    MAIN = "MAIN"
    CHINEXT_300 = "CHINEXT_300"
    STAR_688 = "STAR_688"
    BSE = "BSE"


class StrongV17GateStatus(str, Enum):
    CONTRACT_AUDIT_PENDING = "CONTRACT_AUDIT_PENDING"  # OPEN-M11-01 定点核查 PASS 并经 Owner 正式冻结前唯一允许运行态
    FROZEN_VERIFIED = "FROZEN_VERIFIED"                # 仅定点核查 PASS 且经 Owner 正式冻结后方可启用


class TriStateEval(str, Enum):
    """原件三值逻辑在 AlphaPilot 五态框架下的显式投影（零默认填充）"""
    TRUE = "TRUE"
    FALSE = "FALSE"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"


class ChannelStateKind(str, Enum):
    """下降通道三档双突破口径（锚定 ch3_base.channel_state）"""
    IN_CHANNEL = "IN_CHANNEL"
    LINE_BROKEN_PENDING = "LINE_BROKEN_PENDING"
    BROKEN_BASING = "BROKEN_BASING"
    CONFIRMED_OUT = "CONFIRMED_OUT"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"


class SignalOnlyKind(str, Enum):
    """信号③ 只读观察信号封闭集（永不入池）"""
    MULTI_LIMIT_UP_IN_7D = "MULTI_LIMIT_UP_IN_7D"


class HardGateOutcome(str, Enum):
    """硬门单门结果封闭集（E2 类别/价格门仅取 PASS/REJECT/UNKNOWN/BLOCKED；NOT_EVALUABLE 仅用于 E1 依赖 M03 未供应分量的硬门）"""
    PASS = "PASS"
    REJECT = "REJECT"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"


class HardGateReasonCode(str, Enum):
    CATEGORY_GATE_ST = "CATEGORY_GATE_ST"
    CATEGORY_GATE_688 = "CATEGORY_GATE_688"
    CATEGORY_GATE_BSE = "CATEGORY_GATE_BSE"
    PRICE_GATE_LT5 = "PRICE_GATE_LT5"
    CATEGORY_ATTR_UNKNOWN = "CATEGORY_ATTR_UNKNOWN"
    PRICE_CLOSE_UNKNOWN = "PRICE_CLOSE_UNKNOWN"
    CATEGORY_SOURCE_BLOCKED = "CATEGORY_SOURCE_BLOCKED"
    PRICE_SOURCE_BLOCKED = "PRICE_SOURCE_BLOCKED"
    HARD_GATE_NO_BOARD_EFFECT = "HARD_GATE_NO_BOARD_EFFECT"
    HARD_GATE_BOARD_EFFECT_UNKNOWN = "HARD_GATE_BOARD_EFFECT_UNKNOWN"
    HARD_GATE_BOARD_EFFECT_BLOCKED = "HARD_GATE_BOARD_EFFECT_BLOCKED"
    HARD_GATE_HARD2_SUPPORT_BREAK = "HARD_GATE_HARD2_SUPPORT_BREAK"
    HARD_GATE_HARD2_UNKNOWN = "HARD_GATE_HARD2_UNKNOWN"
    HARD_GATE_MA150_DOWNTREND = "HARD_GATE_MA150_DOWNTREND"
    HARD_GATE_MA150_UNKNOWN = "HARD_GATE_MA150_UNKNOWN"
    HARD_GATE_DESCENDING_CHANNEL = "HARD_GATE_DESCENDING_CHANNEL"
    HARD_GATE_CHANNEL_UNKNOWN = "HARD_GATE_CHANNEL_UNKNOWN"
    HARD_GATE_TECH_SOURCE_BLOCKED = "HARD_GATE_TECH_SOURCE_BLOCKED"
    HARD_GATE_TECH_NOT_EVALUABLE = "HARD_GATE_TECH_NOT_EVALUABLE"


class MainlineRoutePathKind(str, Enum):
    """E1 正式主线池三条命名准入路线封闭集（与 strong v1.7 三路线精确 1-to-1 对齐，互不借门、互不否决）：
    - 兼容/迁移处置：v0.1.1 草案占位枚举值 STRONG_V17_OTHER_ROUTE 因未曾冻结、零生产代码/持久化数据依赖，自 v0.1.2 正式退役移除并由命名路线 STRONG_TREND_ROUTE 替代；任何遗留草案载荷传入 STRONG_V17_OTHER_ROUTE 或未登记 path_id 一律在阶段 A0 确定性拒识 BLOCKED（M11_INVALID_REQUEST_CONTEXT），零静默别名或回退映射；未来如新增第四路线须走正式 Contract 升版。"""
    SPECULATIVE_GENE_ROUTE = "SPECULATIVE_GENE_ROUTE"              # PATH_GENE：游资/连板涨停基因路线（Rule A/B/C/D + C 必要条件 + 身位地板）
    STRONG_TREND_ROUTE = "STRONG_TREND_ROUTE"                      # PATH_STRONG_TREND：强趋势路线（C8：连续3日站上MA5 + 树内成交额名次<=3 + 强势7条1/5/6 + 30周线向上）
    INSTITUTIONAL_ZHONGJUN_ROUTE = "INSTITUTIONAL_ZHONGJUN_ROUTE"  # PATH_ZHONGJUN：机构趋势/中军身份路线（免普通评分门/无涨停基因，须过 alive ∧ board_effect ∧ not_faded ∧ has_zhongjun_identity）


class AdmissionDisposition(str, Enum):
    """E1 单资格项准入研究处置封闭集（与附表 A.2 B1b 13 态严格一一对应）"""
    ALREADY_IN_POOL_SKIPPED = "ALREADY_IN_POOL_SKIPPED"
    ADMISSION_PROPOSED = "ADMISSION_PROPOSED"
    EXCLUDED_BY_HARD_GATE = "EXCLUDED_BY_HARD_GATE"
    NOT_ELIGIBLE = "NOT_ELIGIBLE"
    REJECTED_UPSTREAM_UNKNOWN = "REJECTED_UPSTREAM_UNKNOWN"
    GATE_EVIDENCE_UNKNOWN = "GATE_EVIDENCE_UNKNOWN"
    ROUTE_EVIDENCE_UNKNOWN = "ROUTE_EVIDENCE_UNKNOWN"
    NOT_EVALUABLE_RULE_PENDING = "NOT_EVALUABLE_RULE_PENDING"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class TwoBoardFactStatus(str, Enum):
    """E2 第 (1) 层当日真实二连板涨停事实 5 态封闭集"""
    TWO_BOARD_FACT_MET = "TWO_BOARD_FACT_MET"
    FACT_NOT_MET = "FACT_NOT_MET"
    FACT_UNKNOWN = "FACT_UNKNOWN"
    FACT_BLOCKED = "FACT_BLOCKED"
    FACT_FAILED = "FACT_FAILED"


class HistoricalObservationStatus(str, Enum):
    """E2 T−1 历史有效独立二连板观察资格 3 态封闭集（与当日涨停事实及新资格处置分列保留）"""
    IN_OBSERVATION_POOL = "IN_OBSERVATION_POOL"
    NOT_IN_OBSERVATION_POOL = "NOT_IN_OBSERVATION_POOL"
    HISTORY_READ_FAILED = "HISTORY_READ_FAILED"


class ObservationDisposition(str, Enum):
    """E2 第 (2) 层当日新资格处置封闭集（与附表 A.3 B2 26 态严格一一对应）"""
    ALREADY_IN_OBSERVATION_POOL = "ALREADY_IN_OBSERVATION_POOL"
    OBSERVATION_QUALIFIED = "OBSERVATION_QUALIFIED"
    EXCLUDED_BY_GATE = "EXCLUDED_BY_GATE"
    GATE_EVIDENCE_UNKNOWN = "GATE_EVIDENCE_UNKNOWN"
    GATE_BLOCKED = "GATE_BLOCKED"
    GATE_FAILED = "GATE_FAILED"
    NOT_APPLICABLE_FACT_NOT_MET = "NOT_APPLICABLE_FACT_NOT_MET"
    FACT_UNKNOWN = "FACT_UNKNOWN"
    FACT_BLOCKED = "FACT_BLOCKED"
    FAILED = "FAILED"


class Ma10RuleEvalStatus(str, Enum):
    """E3 R_ma10（R-c5 全池适用）5 态封闭集"""
    TRIGGERED_TRUE = "TRIGGERED_TRUE"
    NOT_TRIGGERED_FALSE = "NOT_TRIGGERED_FALSE"
    NOT_EVALUABLE_WIN_LT10 = "NOT_EVALUABLE_WIN_LT10"  # 必须保留 ma10_break = None 与 reason = WINDOW_INSUFFICIENT
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"


class FormalFadeRuleEvalStatus(str, Enum):
    """E3 R_fade（AP-R19c / AP-R17c）5 态封闭集"""
    NOT_APPLICABLE_INDEP_2B = "NOT_APPLICABLE_INDEP_2B"  # 独立二连板域恒本态，formal_fade_value 恒 "NOT_APPLICABLE" 绝不写 False
    TRIGGERED_FORMAL_FADE = "TRIGGERED_FORMAL_FADE"
    NOT_TRIGGERED_LIVE = "NOT_TRIGGERED_LIVE"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"


class FormalFadeDisclosureValue(str, Enum):
    """E3 正式退潮显式披露值（杜绝将独立域 NOT_APPLICABLE 写成 False）"""
    TRUE = "TRUE"
    FALSE = "FALSE"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"


class Obs10dRuleEvalStatus(str, Enum):
    """E3 R_obs10（AP-R20 / H-13）6 态封闭集（5 正常求值态 + 充分退出短路态）"""
    EXEMPT_FORMAL_ROLE = "EXEMPT_FORMAL_ROLE"
    EVALUATED_FROZEN = "EVALUATED_FROZEN"
    NOT_EVALUABLE_TBD = "NOT_EVALUABLE_TBD"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT = "NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT"


class GeneralLifecycleRuleEvalStatus(str, Enum):
    """E3 R_other（AP-R19a 组合留池/走弱/再次走强/退出）5 态封闭集（4 正常求值态 + 充分退出短路态）"""
    EVALUATED_FROZEN = "EVALUATED_FROZEN"
    NOT_EVALUABLE_TBD = "NOT_EVALUABLE_TBD"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT = "NOT_APPLICABLE_SUPERSEDED_BY_SUFFICIENT_EXIT"


class LifecycleRecommendation(str, Enum):
    """E3 综合生命周期研究建议封闭集"""
    EXIT_RECOMMENDED_MA10_BREAK = "EXIT_RECOMMENDED_MA10_BREAK"
    EXIT_RECOMMENDED_FORMAL_FADE = "EXIT_RECOMMENDED_FORMAL_FADE"
    EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE = "EXIT_RECOMMENDED_MA10_AND_FORMAL_FADE"
    KEEP = "KEEP"
    WEAKEN_OBSERVE = "WEAKEN_OBSERVE"
    RESTRENGTHEN_OBSERVE = "RESTRENGTHEN_OBSERVE"
    EXIT_REVIEW_10D_EXPIRED = "EXIT_REVIEW_10D_EXPIRED"
    EXIT_REVIEW_OTHER = "EXIT_REVIEW_OTHER"
    NOT_EVALUABLE_LIFECYCLE_RULE_TBD = "NOT_EVALUABLE_LIFECYCLE_RULE_TBD"
    UNKNOWN_HOLD_OBSERVE = "UNKNOWN_HOLD_OBSERVE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class FormalFadeRecordState(str, Enum):
    """M12 RS-05 正式退潮/Live 退出 CMD 截面单主线状态（仅认 AP-R11b 正式确认且 Live 退出由 CMD 生效的记录）"""
    LIVE_EXISTING = "LIVE_EXISTING"
    EXITED_FORMAL_FADE = "EXITED_FORMAL_FADE"
    INVALID_UNCONFIRMED = "INVALID_UNCONFIRMED"      # 非法未确认主线 ID 或伪造记录 → E3-P2a 拒识 BLOCKED
    FADE_STATUS_UNKNOWN = "FADE_STATUS_UNKNOWN"      # 正式退潮记录缺失/不可证实 → R_fade = UNKNOWN
    FADE_SOURCE_BLOCKED = "FADE_SOURCE_BLOCKED"      # 规则级正式退潮源权限/能力阻断 → R_fade = BLOCKED


class FormalRolePresenceState(str, Enum):
    """M12 RS-05 单主线正式龙头/中军角色锚存在状态（严禁把 IDENTITY_UNKNOWN 当无角色普通股）"""
    PRESENT = "PRESENT"
    LEGALLY_NO_ROLE = "LEGALLY_NO_ROLE"
    IDENTITY_UNKNOWN = "IDENTITY_UNKNOWN"


class M03MetricFieldStatus(str, Enum):
    """对齐 M03 Contract v0.1.6 FieldStatus（用于字段级消费 rc5_below_ma10）"""
    VALID = "VALID"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class M03BindingChannel(str, Enum):
    """M11 消费 M03 的双通道显式绑定类型（OPEN-M11-07；严格区分已保存研究成果与合法规则级权限阻断，严禁伪造 SAVED）"""
    PINNED_SAVED_RESULT = "PINNED_SAVED_RESULT"                        # 已保存 M03 研究成果（须 save_status==SAVED、VALID_RESEARCH 且 pinned_version_ref 精确回显）
    SOURCE_PERMISSION_BLOCK_AUDIT = "SOURCE_PERMISSION_BLOCK_AUDIT"    # 非 SSE 个股合法规则级权限阻断审计/权威能力状态引用（对齐冻结 M03 v0.1.6 L48/L255/L427：WITHHELD 跳过交接、save_status==NOT_ATTEMPTED、无 pinned_version_ref）


class M11StageId(str, Enum):
    """外部可观察阶段诊断键（仅作输出状态披露，不约束内部实现）"""
    REQUEST_GUARD = "REQUEST_GUARD"
    ADMISSION_AND_BINDING = "ADMISSION_AND_BINDING"
    MAINLINE_ADMISSION_ENGINE = "MAINLINE_ADMISSION_ENGINE"
    TWO_BOARD_OBSERVATION_ENGINE = "TWO_BOARD_OBSERVATION_ENGINE"
    LIFECYCLE_STUDY_ENGINE = "LIFECYCLE_STUDY_ENGINE"
    INVARIANT_AND_HANDOVER = "INVARIANT_AND_HANDOVER"
@dataclass(frozen=True)
class QualificationKey:
    """M11 全部资格与生命周期研究的唯一不可变复合键（AP-R17b / AP-R17c）"""
    stock_id: str                           # 带市场后缀标准代码（如 "600001.SH" / "000001.SZ" / "830799.BJ"）
    domain_type: QualificationDomainType    # MAINLINE | INDEPENDENT_TWO_BOARD
    domain_id: str                          # MAINLINE → mainline_id；INDEPENDENT_TWO_BOARD → "INDEPENDENT_TWO_BOARD"
    path_id: str                            # 如 "PATH_GENE" / "PATH_STRONG_TREND" / "PATH_ZHONGJUN" / "PATH_INDEPENDENT_TWO_BOARD"


@dataclass(frozen=True)
class M03StockBinding:
    """单股 M03 显式双通道绑定（二选一互斥：PINNED_SAVED_RESULT 仅填 m03_pinned_version_ref；SOURCE_PERMISSION_BLOCK_AUDIT 仅填 m03_permission_block_audit_ref）"""
    stock_id: str
    binding_channel: M03BindingChannel = M03BindingChannel.PINNED_SAVED_RESULT
    m03_pinned_version_ref: str | None = None
    m03_permission_block_audit_ref: str | None = None


@dataclass(frozen=True)
class CalendarDayView:
    read_status: ArtifactStatus             # COMPLETE / BLOCKED / UNKNOWN / FAILED
    exchange: str                           # Phase 1A 仅 "SSE" 授权；非 SSE 须返回 BLOCKED
    trade_date: date
    is_open: bool | None
    prev_trade_date: date | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M01StockAdmissionFactView:
    """M01 单只个股 T 日硬剔除门、涨停/连板与独立资金只读投影（CURRENT_READ；逐事实权威状态优先守卫：FAILED 立即传播，UNKNOWN 严禁消费非空旧值，COMPLETE 须值有效且内部一致否则拒识 BLOCKED，严禁统一 pct_chg 代理真实涨跌停）"""
    stock_id: str
    m01_fact_status: ArtifactStatus         # COMPLETE / PARTIAL / BLOCKED / UNKNOWN / FAILED
    security_attr_status: ArtifactStatus    # COMPLETE / BLOCKED / UNKNOWN / FAILED（仅 COMPLETE 允许消费 board/is_st；UNKNOWN 严禁使用旧值；FAILED 优先传播）
    board: SecurityBoard | None             # 基于 T 日有效属性；COMPLETE 时须非 None 合法 SecurityBoard，缺失恒 None，绝不按代码猜测
    is_st: bool | None                      # 基于 T 日有效历史名称段；COMPLETE 时须精确 bool，缺失恒 None，绝不把未知当非 ST
    halt_status: str | None                 # 独立停复牌权威来源未定位前按 OPEN-M11-04 标 UNKNOWN/None
    price_daily_status: ArtifactStatus      # COMPLETE / BLOCKED / UNKNOWN / FAILED（仅 COMPLETE 允许消费收盘价；UNKNOWN 严禁使用旧值；FAILED 优先传播）
    unadjusted_close_price: str | None      # 入池日未复权收盘价（定点十进制字符串 CNY/share，COMPLETE 时须有限且 > 0），严禁用复权价替代
    df07_limit_status: ArtifactStatus       # 首日实态 BLOCKED；仅 COMPLETE 且 (is_limit_up_t, is_limit_up_t_minus_1, streak_days) 完整自洽允许消费；UNKNOWN 严禁使用旧值；FAILED 优先传播；绝不以统一 pct_chg 代理
    is_limit_up_t: bool | None = None
    is_limit_up_t_minus_1: bool | None = None
    streak_days: int | None = None          # 连续涨停板数（断板重计，非涨停为 0，未知为 None；COMPLETE 时须精确 int >= 0 且与相邻两日涨停布尔一致）
    daily_amount_yuan: str | None = None    # T 日成交额（定点十进制字符串 CNY；仅 E1 主线树内成交额名次排序消费，缺失恒 None）
    pre_close_price: str | None = None      # T 日原始昨收（定点十进制字符串 CNY；用于板块效应涨幅 >=7% 与 DF-07 核验，缺失恒 None）
    lu_count_6d: int | None = None          # 近 6 开市日（含 T）B1 真实涨停次数（Rule A 专用，严禁与 7 日窗口混用；缺失 None 须按 UNKNOWN 处置，严禁当 0）
    lu_window_6d_has_unknown: bool | None = None  # 近 6 开市日窗口内是否存在任一日 DF-07 UNKNOWN（用于 Rule A 区间语义；缺失 None 须按 UNKNOWN 处置，严禁当 False）
    lu_count_7d: int | None = None          # 近 7 开市日（含 T）B1 真实涨停次数（信号③ multi_limit_up_in_7d 独立窗口；仅 df07_limit_status==COMPLETE 且非 None 合法 0..7 整数可消费，缺失 None 绝不当 0；与 6 日窗口共享跨窗一致性守卫：lu_window_6d_has_unknown==False 且两计数均已知合法整数时强制 lu_count_7d ∈ {lu_count_6d, lu_count_6d+1}，越界拒识 BLOCKED；六日有未知时保留区间语义仅查下界与 0..7 上界）
    broken_board_status: TriStateEval | None = None  # R-906 D5 炸板事实（原始价 high >= B1 涨停价 且 close < 涨停价；新股/缺失为 UNKNOWN）
    board_and_st_regime_ref: str | None = None
    tushare_large_net_yuan: str | None = None  # R-c8 独立参考，绝不顶替 F10
    f10_source_status: str = F10_SOURCE_RETIRED_STATUS  # Phase 1A 恒 "SOURCE_RETIRED"，绝不判 FAILED
    daily_evidence_ref: str | None = None
    attr_evidence_ref: str | None = None
    df07_evidence_refs: tuple[str, ...] = ()
    original_theme_attribution_ref: str | None = None  # 仅真实归属与确认时间引用，绝不用虚拟 Root 覆盖
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M01StockBatchReadResult:
    """M01 批量个股事实读口回执（核心回显守卫：trade_date / read_semantics 错配、请求外或重复 stock_id 拒识 BLOCKED，缺行 UNKNOWN，故障 FAILED）"""
    read_status: ArtifactStatus             # COMPLETE / PARTIAL / BLOCKED / UNKNOWN / FAILED
    trade_date: date | None
    read_semantics: str
    market_df07_available: bool | None      # 必填标志（无默认值）；E2 中 False 触发全市场 DF-07 前置 BLOCKED
    stock_facts: tuple[M01StockAdmissionFactView, ...] = ()  # 仅允许请求股集内去重合法 stock_id（升序）
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class LiveScopeEntryView:
    mainline_id: str
    is_live_existing: bool
    scope_version: str | None
    member_stock_ids: tuple[str, ...] = ()  # 升序去重合法带市场后缀 stock_id（含上游经 Scope CMD 生效的个股成员追加；M11 不设私有 member_overrides 输入）
    scope_members_verified: bool | None = None  # 必填权威核验标志（区分合法 0 成员空 Scope 与成员解析不可证 UNKNOWN）


@dataclass(frozen=True)
class PinnedLiveSnapshotReadResult:
    """M12 RS-05 显式固定版本 Live/Scope 截面（仅 E1 消费；绝不提供 latest）"""
    read_status: ArtifactStatus             # COMPLETE / PARTIAL (IF-03) / BLOCKED / UNKNOWN / FAILED
    live_snapshot_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    live_entries: tuple[LiveScopeEntryView, ...] = ()  # read_status==UNKNOWN 时空列表属不可证实，绝不当合法空或非 Live
    diagnostics: tuple[Diagnostic, ...] = ()
    coverage_items: tuple[Any, ...] = ()


@dataclass(frozen=True)
class ActivePoolQualificationRecordView:
    """M12 RS-05 T−1 活跃在池资格单条记录投影（支持正式主线池与独立二连板观察池；任一非法/未生效行整截面拒识 A2 BLOCKED，绝不静默过滤为未在池或放行 E3）"""
    qualification_key: QualificationKey
    admitted_trade_date: date               # T−1 基线中必须严格 < request.trade_date
    cmd_applied_at: datetime | None         # 必须为非空 aware datetime 且 UTC <= pool_snapshot.cutoff_at <= request.cutoff_at（MAINLINE 为 CMD 生效时间；INDEPENDENT_TWO_BOARD 为 RW 持久化记录时间）
    is_effective: bool | None               # 必填权威生效标志（无默认值）；必须精确为 True，None 或 False 整截面拒识 A2 BLOCKED
    origin_attribution: str                 # 必须非空非空白
    record_source: str                      # 必须非空且严禁 "LEGACY_CSV" / "OLD_REPORT" / "UNCONFIRMED_DRAFT" / "M10_UNCONFIRMED_CANDIDATE" / "CW_OPINION" / "AI_OPINION"


@dataclass(frozen=True)
class PinnedPoolSnapshotReadResult:
    """M12 RS-05 显式固定版本 T−1 活跃池截面（严格与 T 日同日 CMD 变更物理隔离；绝不提供 latest；信封级时点基线/同日标志校验严格先于 UNKNOWN 分流判 A2 BLOCKED；read_status==BLOCKED 无论是否携带旧行一律 A2 BLOCKED，read_status==UNKNOWN 携带非空旧行或非法基线/标志亦 A2 BLOCKED）"""
    read_status: ArtifactStatus             # COMPLETE / PARTIAL (IF-03) / BLOCKED / UNKNOWN / FAILED
    pool_snapshot_version: str | None
    trade_date: date | None                 # 面向交易日 T 的 T−1 基线快照
    cutoff_at: datetime | None
    read_semantics: str
    snapshot_as_of_basis: str | None        # 信封级必填（先于 UNKNOWN 分流校验）：必须精确为 "T_MINUS_1_POOL_BASELINE"，否则 A2 BLOCKED
    contains_same_day_t_cmd_changes: bool | None  # 信封级必填隔离标志（无默认值，先于 UNKNOWN 分流校验）：必须精确为 False，None 或 True 均 A2 BLOCKED
    active_records: tuple[ActivePoolQualificationRecordView, ...] = ()  # 按 QualificationKey 升序，重复键/域不符/非法行即 A2 BLOCKED；非 COMPLETE/PARTIAL 态须为空元组
    rolling_10d_observed_pool_size: int | None = None  # 可选 H-14 诊断统计（仅参考，绝不截断）
    diagnostics: tuple[Diagnostic, ...] = ()
    coverage_items: tuple[Any, ...] = ()


@dataclass(frozen=True)
class FormalRoleRecordView:
    """M12 RS-05 生效正式龙头/中军记录（含撤销/替换生效日，支撑 AP-R20 计时起点）"""
    role_record_id: str                     # 必须非空非空白
    mainline_id: str                        # 必须与所属 MainlineRoleSnapshotEntry.mainline_id 精确一致
    stock_id: str                           # 必须非空合法带市场后缀代码
    role_type: str                          # 必须为 "FORMAL_LEADER" | "FORMAL_ZHONGJUN"
    effective_from: date                    # T_MINUS_1_PRIOR_ANCHOR 须 < request.trade_date；LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T 须 <= request.trade_date
    cmd_applied_at: datetime | None         # 必须为非空 aware datetime 且 UTC <= role_snapshot.cutoff_at <= request.cutoff_at
    is_cmd_effective: bool | None           # 必填（无默认值）；必须精确为 True，None 或 False 即 A2 BLOCKED
    revoked_or_replaced_trade_date: date | None = None   # active_formal_roles 中恒 None；revoked_formal_roles 中必填且 effective_from <= revoked_or_replaced_trade_date <= request.trade_date（T_MINUS_1_PRIOR_ANCHOR 下严格 < request.trade_date）
    revoked_cmd_applied_at: datetime | None = None       # active_formal_roles 中恒 None；revoked_formal_roles 中必填 aware datetime 且 UTC 满足 cmd_applied_at <= revoked_cmd_applied_at <= role_snapshot.cutoff_at <= request.cutoff_at
    record_source: str = ""                 # 必须非空且严禁 "LEGACY_CSV" / "OLD_REPORT" / "UNCONFIRMED_DRAFT" / "M10_UNCONFIRMED_CANDIDATE" / "CW_OPINION" / "AI_OPINION"


@dataclass(frozen=True)
class MainlineRoleSnapshotEntry:
    mainline_id: str
    role_presence_state: FormalRolePresenceState | None = None  # 既有单态兼容位；IF-04 逐槽位形态使用 leader_presence_state / zhongjun_presence_state
    active_formal_roles: tuple[FormalRoleRecordView, ...] = ()   # 同主线有效正式龙头 <= 1，>= 2 违背 AP-R13 拒识 A2 BLOCKED；PRESENT 却无合法生效记录严禁当普通股，直接 A2 BLOCKED
    revoked_formal_roles: tuple[FormalRoleRecordView, ...] = ()  # 已由 CMD 生效撤销/替换的历史角色（用于自生效日起算；不要求 active_formal_roles 非空）
    leader_presence_state: FormalRolePresenceState | None = None    # IF-04 龙头逐槽位状态（PRESENT / LEGALLY_NO_ROLE / IDENTITY_UNKNOWN）
    zhongjun_presence_state: FormalRolePresenceState | None = None  # IF-04 中军逐槽位状态（PRESENT / LEGALLY_NO_ROLE / IDENTITY_UNKNOWN）

    def __post_init__(self) -> None:
        if (self.leader_presence_state is None) != (
            self.zhongjun_presence_state is None
        ):
            raise ValueError(
                "IF-04: leader_presence_state and zhongjun_presence_state "
                "must both be set or both None"
            )
        if (
            self.leader_presence_state is None
            and self.role_presence_state is None
        ):
            raise ValueError(
                "MainlineRoleSnapshotEntry requires either per-slot "
                "(leader_presence_state, zhongjun_presence_state) or "
                "role_presence_state"
            )


@dataclass(frozen=True)
class PinnedRoleSnapshotReadResult:
    """M12 RS-05 显式固定版本生效正式角色截面（E1 / E3 消费；绝不以 M10 未生效候选冒充，不引入 PIT，不重开 M10 T−1 先验锚；信封级时点基线/同日标志/refs 形状校验严格先于 UNKNOWN 与 E3 规则源级空表 BLOCKED/UNKNOWN 分流判 A2 BLOCKED）：
    - E1 仅接受 snapshot_as_of_basis == "T_MINUS_1_PRIOR_ANCHOR" 且 contains_same_day_t_cmd_changes is False、same_day_role_cmd_change_refs == ()（即使 read_status==UNKNOWN 空表，非法基线/标志/refs 仍先判 A2 BLOCKED）；
    - E3 支持区分两种明确时点口径（按 OPEN-M11-05/06 登记）：(a) "T_MINUS_1_PRIOR_ANCHOR"（仅反映 T−1 锚，不反映 T 日同日角色 CMD 撤销）；(b) "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T"（仅限 E3 生命周期当前生效角色事实，须显式绑定 same_day_role_cmd_change_refs 与 aware UTC cutoff_at，绝不污染 T−1 池基线或 E1 / M10 先验锚）"""
    read_status: ArtifactStatus             # COMPLETE / PARTIAL (IF-03) / BLOCKED / UNKNOWN / FAILED（非 COMPLETE/PARTIAL 态 entries 须为 ()、contains_same_day_t_cmd_changes 须为 False 且 same_day_role_cmd_change_refs 须为 ()，违背一律先判 A2 BLOCKED）
    role_snapshot_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    snapshot_as_of_basis: str | None        # 信封级先于 UNKNOWN 分流校验：E1 恒 "T_MINUS_1_PRIOR_ANCHOR"；E3 仅允许 "T_MINUS_1_PRIOR_ANCHOR" 或 "LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T"
    contains_same_day_t_cmd_changes: bool | None  # 信封级必填精确 bool（无默认值，先于 UNKNOWN 分流校验）：T_MINUS_1_PRIOR_ANCHOR 及所有非 COMPLETE/PARTIAL 空表恒 False；LIFECYCLE_ROLE_EFFECTIVE_AS_OF_T 恒等于 (len(same_day_role_cmd_change_refs) > 0)
    same_day_role_cmd_change_refs: tuple[str, ...] = ()  # 严格升序去重非空非空白字符串元组（禁 "latest"）；恒满足精确身份等式 same_day_role_cmd_change_refs == tuple(sorted({r.role_record_id for e in entries for r in e.revoked_formal_roles if r.revoked_or_replaced_trade_date == request.trade_date}))，无关引用绝不得满足非空条件；其余情形恒 ()
    entries: tuple[MainlineRoleSnapshotEntry, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    coverage_items: tuple[Any, ...] = ()


@dataclass(frozen=True)
class MainlineFormalFadeRecordView:
    """M12 RS-05 单主线正式退潮与 Live 退出 CMD 生效记录（仅 E3 MAINLINE 域消费；严禁 M09 R1/R2 候选或 CW/AI 意见冒充）"""
    mainline_id: str
    fade_state: FormalFadeRecordState       # LIVE_EXISTING / EXITED_FORMAL_FADE / INVALID_UNCONFIRMED / FADE_STATUS_UNKNOWN / FADE_SOURCE_BLOCKED
    formal_fade_record_ref: str | None = None
    ap_r11b_confirmed: bool | None = None   # EXITED_FORMAL_FADE 时须精确为 True；LIVE_EXISTING 时不得为 True
    live_exit_cmd_applied: bool | None = None  # EXITED_FORMAL_FADE 时须精确为 True；LIVE_EXISTING 时不得为 True
    cmd_applied_at: datetime | None = None  # EXITED_FORMAL_FADE 时须为非空 aware datetime 且 UTC <= formal_fade_snapshot.cutoff_at <= request.cutoff_at
    record_source: str = ""                 # 严禁 "M09_FADE_CANDIDATE" / "M09_R1" / "M09_R2" / "CW_OPINION" / "AI_OPINION" / "LEGACY_CSV" / "OLD_REPORT" / "UNCONFIRMED_DRAFT"；FADE_STATUS_UNKNOWN 允许 "" 不伪造 CMD 来源


@dataclass(frozen=True)
class PinnedFormalFadeSnapshotReadResult:
    """M12 RS-05 显式固定版本正式退潮与 Live 退出生效截面（仅 E3 消费；绝不提供 latest；非 COMPLETE/PARTIAL 态 entries 须为 ()，携带旧行一律 A2 BLOCKED）"""
    read_status: ArtifactStatus             # COMPLETE / PARTIAL (IF-03/IF-06) / BLOCKED / UNKNOWN / FAILED
    formal_fade_snapshot_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str
    entries: tuple[MainlineFormalFadeRecordView, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    coverage_items: tuple[Any, ...] = ()


@dataclass(frozen=True)
class M09SingleCycleView:
    """M12 已保存固定版本 M09 单线 E1 (RC-09a) 只读投影（仅 E1 消费；对齐 M09 Contract v0.1.1）"""
    pinned_version_ref: str | None          # 必须精确回显等于请求 m09_e1_pinned_version_ref
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    entry_kind: str                         # 必须精确为 "E1_SINGLE_CYCLE"；拒收 E2 / E3 / E4 / E5
    mainline_id: str
    scope_version: str | None
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    has_coexisting_not_evaluable: bool | None  # 必填权威标志（无默认值）；校验必须满足 type(x) is bool，否则一律 UM3 BLOCKED
    cycle_summary_ref: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM09E1ReadResult:
    read_status: ArtifactStatus             # COMPLETE / BLOCKED / FAILED
    result: M09SingleCycleView | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M03E1TechnicalComponentsView:
    """M03 为 E1 供应的只读技术分量投影（全部经 M03 通道 1 固定版本只读消费，严禁 M11 绕过 M03 自算或反推阈值；全部 status/value 对消费前强制先经 §3.2.3a 统一权威状态与有效值守卫：FAILED 最高优先传播，仅 VALID 且值非空合法才可消费，UNKNOWN/NOT_EVALUABLE 严禁消费非空旧值，VALID 携 None/非法值或非法状态拒识 BLOCKED；Phase 1A M03 v0.1.6 未供应/延期项默认 NOT_EVALUABLE）"""
    ma5_3d_above_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    ma5_3d_above_value: bool | None = None                # 连续 3 日 [P] 前复权收盘 > 当日 MA5（仅 VALID 且精确 bool 可消费）
    ma5_10_20_bull_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    ma5_10_20_bull_value: bool | None = None              # MA5 > MA10 > MA20（前复权；仅 VALID 且精确 bool 可消费）
    ma150_20d_down_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    ma150_20d_down_value: bool | None = None              # MA150 近 20 日变化 < -0.5% [P]（前复权；仅 VALID 且精确 bool 可消费）
    hard2_support_break_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    hard2_support_break_value: bool | None = None         # 近 3 日复权收盘严格递减 ∧ 量严格递增 ∧ T 复权收盘 < 前 20 日最低价 [P]（仅 VALID 且精确 bool 可消费）
    channel_state_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    channel_state_value: ChannelStateKind | None = None   # 锚定 ch3_base.channel_state 双突破三档（仅 VALID 时须属于 {IN_CHANNEL, LINE_BROKEN_PENDING, BROKEN_BASING, CONFIRMED_OUT}；VALID 携 None 或 {UNKNOWN, NOT_EVALUABLE, BLOCKED} 属状态-值矛盾拒识 BLOCKED）
    volume_pattern_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    volume_pattern_label: str | None = None               # 锚定 ch3_base.volume_pattern（仅 VALID 时须属于 {"放量上涨","放量下跌","温和放量","极度缩量","缩量","平量"}；VALID 携 None/空白/域外值拒识 BLOCKED）
    pullback_status_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    pullback_status_label: str | None = None              # 锚定 ch3_base.pullback_status（前复权 + 前 20 日支撑 [P]；仅 VALID 时须属于 {"缩量回踩","缩量下跌","放量下跌","缩量上涨","正常"}，VALID 携 None/空白/域外值拒识 BLOCKED）
    high_volume_unbroken_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    high_volume_unbroken_value: bool | None = None        # 锚定 ch3_base.high_volume_unbroken（仅 VALID 且精确 bool 可消费）
    breakout_status_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    breakout_status_label: str | None = None              # 锚定 ch3_base.breakout_status（仅 VALID 时须属于 {"放量突破","缩量突破","接近突破","未突破"}，VALID 携 None/空白/域外值拒识 BLOCKED）
    position_label_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    position_label_value: str | None = None               # 锚定 ch3_base.position_label（仅 VALID 时须属于 {"突破前高","接近前高"}；原件 dist <= -0.02 返回 None 须由 M03 表达为 position_label_status=UNKNOWN 且 value=None，若 VALID 携 None 或域外标签属状态-值矛盾拒识 BLOCKED）
    trend_score_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    trend_score_value: str | None = None                  # 锚定 ch3_base.trend_score 有限定点十进制字符串（Rule D >= 70；仅 VALID 时须非空有限 Decimal 字符串，VALID 携 None/空白/非有限值拒识 BLOCKED）
    new_high_60d_in_20d_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    new_high_60d_in_20d_value: bool | None = None         # 强势 7 条第 6 条：近 20 日 [P] 内出现 60 日复权收盘新高（仅 VALID 且精确 bool 可消费）
    ma30w_rising_status: M03MetricFieldStatus = M03MetricFieldStatus.NOT_EVALUABLE
    ma30w_rising_value: bool | None = None                # 30 周线向上（周数 < 34 -> UNKNOWN；Phase 1A M03 RC-03.5 OUT_OF_PHASE1A -> NOT_EVALUABLE；仅 VALID 且精确 bool 可消费）
    strong_seven_r2_evidence: TriStateEval | None = None  # 强势 7 条第 2 条（近 10 日 [P] 阳涨日均量 > 跌日均量；只记证据不进判定）
    strong_seven_r7_evidence: TriStateEval | None = None  # 强势 7 条第 7 条（近 10 日 [P] 收盘 >= MA20；只记证据不进判定）
    structure_evidence_ref: str | None = None             # 锚定 ch3_base.structure_evidence 只读证据引用（三绝/VCP/RS 只出事实不入资格门）


@dataclass(frozen=True)
class M03StockTechnicalView:
    """M12 已保存固定版本 M03 个股技术形态只读投影（通道 1 PINNED_SAVED_RESULT 专用；对齐 M03 Contract v0.1.6；仅承载已保存且 result_usage=="VALID_RESEARCH" 的 SSE 个股成果，严禁非 SSE 走通道 1 或以伪造 SAVED 承载非 SSE 阻断）"""
    pinned_version_ref: str | None          # 必须精确回显等于请求 m03_pinned_version_ref
    save_status: SaveStatus                 # 通道 1 必须精确为 SaveStatus.SAVED
    publish_eligibility: PublishEligibility # 通道 1 必须属于 {PUBLISHABLE, PUBLISHABLE_WITH_LIMITS}
    composite_status: ArtifactStatus        # 仅在外层 read_status==COMPLETE 且 result 非 None 守卫通过后检查：FAILED → FAILED；合法消费须属于 {COMPLETE, PARTIAL}；其余 → E3-P2a BLOCKED
    stock_id: str                           # 必须匹配目标 stock_id 且为 SSE 个股（以 ".SH" 结尾，严禁非 ".SH" 走通道 1）
    exchange: str                           # 通道 1 必须精确为 "SSE" 且与 stock_id 市场后缀一致（SSE↔.SH）；不一致或非 SSE 走通道 1 一律 E3-P2a BLOCKED
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    rc03_1_status: ArtifactStatus
    rc03_2_status: ArtifactStatus
    rc5_below_ma10_status: M03MetricFieldStatus  # 字段级状态：VALID / NOT_EVALUABLE / UNKNOWN / BLOCKED / FAILED（仅在外层 COMPLETE+非空视图守卫通过后检查，FAILED → FAILED）
    rc5_below_ma10_value: bool | None            # 仅 VALID 时允许精确 bool；WINDOW_INSUFFICIENT / UNKNOWN / BLOCKED 必须 None
    rc5_below_ma10_reason: str | None = None     # 如 "WINDOW_INSUFFICIENT"
    result_usage: str = "VALID_RESEARCH"         # 通道 1 必须精确为 "VALID_RESEARCH"（拒绝 AUDIT_RECORD_ONLY）
    deferred_rc03_3_4_status: ArtifactStatus = ArtifactStatus.NOT_EVALUABLE  # Phase 1A 恒 NOT_EVALUABLE
    e1_technical_components: M03E1TechnicalComponentsView | None = None      # 仅 E1 按需消费并强制先经 §3.2.3a 统一权威状态与有效值守卫；为 None 时所有扩展分量按 NOT_EVALUABLE 处置（E3 不消费此槽位）
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM03ReadResult:
    """M03 通道 1 读口回执：异常/None/外层 read_status==FAILED → FAILED；仅外层 read_status==COMPLETE 且 result is not None 进入字段核验（含内部 composite_status/rc5_below_ma10_status==FAILED 传播 FAILED）；其余一切（含 BLOCKED/UNKNOWN/PARTIAL/NOT_EVALUABLE 即使携带合法或内部 FAILED 视图，均不读取内部字段；或 COMPLETE 且 result is None）→ E3-P2a BLOCKED（E1 为 RR_BLOCKED）"""
    read_status: ArtifactStatus             # 仅 COMPLETE（且 result 非 None）进入字段核验（含内部 FAILED 传播）；外层 FAILED → FAILED；其余一切不读内部字段直接 E3-P2a BLOCKED
    result: M03StockTechnicalView | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M03PermissionBlockAuditView:
    """M03 非 SSE 合法规则级权限阻断可核验诊断投影（通道 2 SOURCE_PERMISSION_BLOCK_AUDIT 专用；按 OPEN-M11-07 定义，严格对齐冻结 M03 v0.1.6 L48/L255/L427，不修改 M03、不伪造 SAVED）"""
    audit_ref: str | None                   # 必须精确回显等于请求 m03_permission_block_audit_ref
    stock_id: str                           # 必须匹配目标 stock_id 且非 SSE（如 .SZ / .BJ，严禁 .SH 冒充）
    exchange: str                           # 必须 != "SSE" 且与 stock_id 市场后缀一致（SZSE↔.SZ / BSE↔.BJ）
    trade_date: date
    cutoff_at: datetime                     # 必须 aware 且 UTC <= request.cutoff_at
    read_semantics: str                     # 必须精确为 "CURRENT_READ"
    m03_composite_status: ArtifactStatus    # 必须精确为 ArtifactStatus.BLOCKED
    m03_publish_eligibility: PublishEligibility  # 必须精确为 PublishEligibility.WITHHELD
    m03_result_usage: str                   # 必须精确为 "AUDIT_RECORD_ONLY"
    m03_save_status: SaveStatus             # 必须精确为 SaveStatus.NOT_ATTEMPTED（真实承接 M03 L255 跳过交接，绝不伪造 SAVED）
    m03_pinned_version_ref: str | None      # 必须精确为 None（未保存至研究产物库）
    m03_block_reason_code: str              # 必须精确为 "BLOCKED_SOURCE_PERMISSION"
    m03_contract_version: str               # 权威能力状态/审计溯源版本（如 "M03-v0.1.6"）
    m03_content_digest: str | None = None   # 若来源为 M03ObjectResult 则附原摘要；若来源为 M03FrameworkAuditRecord 可为 None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM03PermissionBlockAuditReadResult:
    """M03 通道 2 权限阻断审计读口回执：异常/None/read_status==FAILED → FAILED；仅 read_status==COMPLETE 且 audit_view is not None 进入字段核验；其余一切（含 BLOCKED/UNKNOWN/PARTIAL/NOT_EVALUABLE 携带完整合法视图，或 COMPLETE 且 audit_view is None）→ E3-P2a BLOCKED（绝不消费审计视图封顶 PARTIAL）"""
    read_status: ArtifactStatus             # 仅 COMPLETE（且 audit_view 非 None）进入字段核验；FAILED → FAILED；其余一切 → E3-P2a BLOCKED
    audit_view: M03PermissionBlockAuditView | None
    diagnostics: tuple[Diagnostic, ...] = ()


class M11M01FactReadPort(Protocol):
    """读口 1：M01 只读基础事实端口（CURRENT_READ；严禁以统一 pct_chg 代理真实涨跌停、严禁填默认值）"""

    def read_calendar(
        self,
        *,
        exchange: str,
        trade_date: date,
        purpose: str,
    ) -> CalendarDayView: ...

    def read_stock_admission_facts(
        self,
        *,
        trade_date: date,
        stock_ids: tuple[str, ...],         # 去重升序显式请求股集
        purpose: str,
    ) -> M01StockBatchReadResult: ...


class M11M12FormalHistoryReadPort(Protocol):
    """读口 2：M12 RS-05 显式固定版本正式历史截面端口（严禁提供隐式 latest）"""

    def read_pinned_live_snapshot(
        self,
        *,
        live_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedLiveSnapshotReadResult: ...

    def read_pinned_pool_snapshot(
        self,
        *,
        pool_snapshot_version: str,
        domain_filter: QualificationDomainType | None,  # E1: MAINLINE; E2: INDEPENDENT_TWO_BOARD; E3: None(全活跃池)
        trade_date: date,
        purpose: str,
    ) -> PinnedPoolSnapshotReadResult: ...

    def read_pinned_role_snapshot(
        self,
        *,
        role_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedRoleSnapshotReadResult: ...

    def read_pinned_formal_fade_snapshot(
        self,
        *,
        formal_fade_snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> PinnedFormalFadeSnapshotReadResult: ...


class M11M12UpstreamArtifactReadPort(Protocol):
    """读口 3：M12 上游固定研究成果只读端口（严禁提供隐式 latest；须精确回显 pinned_version_ref）"""

    def read_pinned_m09_e1_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM09E1ReadResult: ...

    def read_pinned_m03_stock_result(
        self,
        *,
        pinned_version_ref: str,
        stock_id: str,
        purpose: str,
    ) -> PinnedM03ReadResult: ...

    def read_pinned_m03_permission_block_audit(
        self,
        *,
        audit_ref: str,
        stock_id: str,
        purpose: str,
    ) -> PinnedM03PermissionBlockAuditReadResult: ...
@dataclass(frozen=True)
class ComponentStatusRecord:
    component: M11StageId
    status: ArtifactStatus
    reason_code: str | None = None


@dataclass(frozen=True)
class HardGateAudit:
    """类别门（ST / 688 / 北交所）+ 价格门（入池日未复权收盘 < 5 元）逐项审计"""
    category_gate_outcome: HardGateOutcome
    price_gate_outcome: HardGateOutcome
    overall_outcome: HardGateOutcome        # Kleene 三值合并结果
    board: SecurityBoard | None
    is_st: bool | None
    close_price: str | None                 # 规范定点十进制字符串 CNY/share 或 None
    m01_evidence_refs: tuple[str, ...] = () # 升序去重
    reason_codes: tuple[str, ...] = ()      # 升序去重


# ---- 入口 E1：正式主线池多路径准入研究 DTO ----

@dataclass(frozen=True)
class E1ExtendedHardGatesAudit:
    """E1 专属四项硬剔除门逐项审计（与 HardGateAudit 类别/价格门同级执行 6 门 Kleene 合并；六门归并向项级 has_coexisting_not_evaluable 同时承接外层 NOT_EVALUABLE 门及任一门内部并存 NE 标志[如 G_ma150 中 ma150_down=NOT_EVALUABLE 伴 exempt∈{EXEMPT_UNKNOWN, EXEMPT_BLOCKED}]；E2 独立二连板观察域绝不套用）"""
    no_board_effect_outcome: HardGateOutcome
    hard2_support_break_outcome: HardGateOutcome
    ma150_trend_outcome: HardGateOutcome
    ma150_exempted_by_identity: bool
    ma150_exempted_by_boards: bool
    descending_channel_outcome: HardGateOutcome
    channel_state: ChannelStateKind
    combined_six_gate_outcome: HardGateOutcome   # 六门（类别×价格×本四门）统一 Kleene 合并终态
    reason_codes: tuple[str, ...] = ()           # 升序去重


@dataclass(frozen=True)
class SignalOnlyRecord:
    """信号③ 只读观察信号槽位（仅在 FROZEN_VERIFIED、target_path_ids 覆盖全部三条命名路线、三条路线均已实际完成路线评估[各自得到 NOT_ELIGIBLE / ROUTE_EVIDENCE_UNKNOWN / NOT_EVALUABLE_RULE_PENDING 之一的处置；ALREADY_IN_POOL_SKIPPED、硬门短路跳过、CONTRACT_AUDIT_PENDING 或任一路线 FAILED / BLOCKED 属未完成实际评估，不产出]且均未获 ADMISSION_PROPOSED、近 7 开市日 B1 真实涨停 >= 2 实证、且由 DF-07 真实事实已证当日非二连板 two_board_today == FALSE 时成立；target_path_ids 为真子集时不得推定未评估路线未通过、不得为生成信号偷跑未请求路线，恒不产出；two_board_today 为 UNKNOWN 时严禁当作 FALSE；恒 signal_only=True，绝不入池）"""
    stock_id: str
    mainline_id: str
    signal_kind: SignalOnlyKind                  # 恒 SignalOnlyKind.MULTI_LIMIT_UP_IN_7D
    limit_ups_in_7d: int                         # >= 2（独立 7 日窗口，须 df07_limit_status==COMPLETE 且非 None 合法 0..7 整数，严禁与 Rule A 6 日窗口混用）
    signal_only: bool = True                     # 硬不变式：恒 True
    eligible_for_ap_r6_submission: bool = False  # 硬不变式：恒 False


@dataclass(frozen=True)
class RouteEvaluationAudit:
    path_kind: MainlineRoutePathKind
    route_outcome: ArtifactStatus           # COMPLETE / PARTIAL / NOT_EVALUABLE / UNKNOWN / BLOCKED / FAILED
    c_volume_price_health_status: ArtifactStatus | None  # 仅基因路线必选（必要条件）；强趋势/机构中军路线可为 None
    m09_e1_pinned_version_ref: str
    m03_pinned_version_ref: str | None      # 仅通道 1 已保存 M03 研究成果非空；与 m03_permission_block_audit_ref 互斥
    tushare_large_net_yuan: str | None
    m03_permission_block_audit_ref: str | None = None  # 仅通道 2 非 SSE 权限阻断审计非空；绝不与 m03_pinned_version_ref 同时非空
    f10_source_status: str = F10_SOURCE_RETIRED_STATUS
    open_gate_codes: tuple[str, ...] = ()   # 如 ("OPEN-M11-01:PENDING_TARGETED_VERIFICATION",)
    gene_rule_a_status: TriStateEval | None = None
    gene_rule_b_status: TriStateEval | None = None
    gene_rule_c_status: TriStateEval | None = None
    gene_rule_d_status: TriStateEval | None = None
    gene_position_floor_status: TriStateEval | None = None
    gene_pass_count_known_true: int | None = None
    strong_trend_ma5_3d_status: TriStateEval | None = None
    strong_trend_amount_rank_top3_status: TriStateEval | None = None
    strong_trend_seven_156_status: TriStateEval | None = None
    strong_trend_ma30w_rising_status: TriStateEval | None = None
    zhongjun_alive_status: TriStateEval | None = None
    zhongjun_board_effect_status: TriStateEval | None = None
    zhongjun_not_faded_status: TriStateEval | None = None
    zhongjun_identity_status: TriStateEval | None = None
    review_flags: tuple[str, ...] = ()      # 升序去重（对应 §3.3 M11_REVIEW_* 诊断码）


@dataclass(frozen=True)
class MainlinePoolAdmissionItem:
    qualification_key: QualificationKey     # domain_type 恒 MAINLINE
    admission_disposition: AdmissionDisposition
    item_status: ArtifactStatus
    has_coexisting_not_evaluable: bool      # 同时承接外层 NOT_EVALUABLE 门/子项与任一门内部并存 NE 标志（如 G_ma150 升格 UNKNOWN[NE=True]）并传递至 B4
    hard_gate_audit: HardGateAudit | None   # ALREADY_IN_POOL_SKIPPED 时为 None
    route_evaluation_audit: RouteEvaluationAudit | None
    extended_hard_gates_audit: E1ExtendedHardGatesAudit | None = None  # FROZEN_VERIFIED 后非在池项必非空；ALREADY_IN_POOL_SKIPPED 或 CONTRACT_AUDIT_PENDING 态为 None
    primary_mainline_id: str | None = None  # 单主线 E1 内默认等于 qualification_key.domain_id；仅作归属辅助，绝不清除其他主线 QualificationKey
    primary_mainline_rank_key: tuple[bool, bool, int, str] | None = None  # (limit_gene!=TRUE, board_effect!=TRUE, amount_rank_or_1000000, mainline_id) 确定性多主线归属排序键
    review_flags: tuple[str, ...] = ()      # 升序去重（汇总硬门与路线产生的待审标记码）
    requires_ap_r6_authorization: bool = True      # 硬不变式：恒 True（正式池准入永久须经 AP-R6 授权）
    eligible_for_ap_r6_submission: bool = False    # 仅 ADMISSION_PROPOSED 时为 True（不等于已入正式池）
    reason_codes: tuple[str, ...] = ()             # 升序去重


@dataclass(frozen=True)
class E1SummaryCounts:
    """互斥主计数恒满足：already_in_pool + proposed_eligible + excluded_by_hard_gate + not_eligible + unknown + not_evaluable + blocked + failed == qualification_item_count"""
    scope_member_count: int
    qualification_item_count: int
    already_in_pool_count: int
    proposed_eligible_count: int
    excluded_by_hard_gate_count: int
    not_eligible_count: int
    unknown_count: int
    not_evaluable_count: int
    blocked_count: int
    failed_count: int


@dataclass(frozen=True)
class PoolSizeDiagnostic:
    """H-14 观察池规模诊断参考：严禁作硬上限截断结果"""
    reference_mean_10d: int = H14_REFERENCE_MEAN_10D
    rolling_10d_observed_count: int | None = None
    is_hard_cap: bool = False               # 硬不变式：恒 False
    truncation_applied: bool = False        # 硬不变式：恒 False


@dataclass(frozen=True)
class MainlinePoolAdmissionRequest:
    trade_date: date
    cutoff_at: datetime                     # 必须 timezone-aware 且 utcoffset() is not None
    run_id: str
    purpose: str
    target_mainline_id: str
    live_snapshot_version: str
    pool_snapshot_version: str
    role_snapshot_version: str
    m09_e1_pinned_version_ref: str
    target_path_ids: tuple[str, ...]        # 非空去重获准路径 ID 集合，仅限 {"PATH_GENE", "PATH_STRONG_TREND", "PATH_ZHONGJUN"} 子集；不设私有 member_overrides 字段（member_overrides 唯一走上游 Scope CMD）
    m03_stock_bindings: tuple[M03StockBinding, ...] = ()
    exchange: str = SSE_AUTHORIZED_EXCHANGE
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    strong_v17_gate_status: StrongV17GateStatus = StrongV17GateStatus.CONTRACT_AUDIT_PENDING
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M11EntryKind = M11EntryKind.E1_MAINLINE_POOL_ADMISSION


@dataclass(frozen=True)
class MainlinePoolAdmissionResult:
    """入口 E1 不可变研究产物（38 字段：3 排除字段 run_id / publish_eligibility / content_digest；35 顶级摘要前镜像键）"""
    entry_kind: M11EntryKind                # 恒 E1_MAINLINE_POOL_ADMISSION
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str                             # 显式排除于摘要前镜像
    rule_version: str
    read_semantics: str                     # Phase 1A 恒 "CURRENT_READ"
    mainline_id: str
    live_snapshot_version: str
    scope_version: str | None
    pool_snapshot_version: str
    role_snapshot_version: str
    m09_e1_pinned_version_ref: str
    m03_pinned_version_refs: tuple[str, ...]  # 升序去重（仅通道 1 已保存 M03 引用）
    m03_permission_block_audit_refs: tuple[str, ...]  # 升序去重（仅通道 2 非 SSE 权限阻断审计引用）
    strong_v17_gate_status: StrongV17GateStatus
    strong_v17_gate_ref: str                # 恒 STRONG_V17_GATE_REF
    ch3_base_ref: str                       # 恒 CH3_BASE_REF
    platform_support_ref: str               # 恒 PLATFORM_SUPPORT_REF
    admission_items: tuple[MainlinePoolAdmissionItem, ...]  # 按 (stock_id, path_id) 升序
    signal_only_records: tuple[SignalOnlyRecord, ...]       # 信号③ 只读观察列表（仅在 FROZEN_VERIFIED、target_path_ids 覆盖三路线全集、三条路线均已实际完成路线评估[各自得 NOT_ELIGIBLE / ROUTE_EVIDENCE_UNKNOWN / NOT_EVALUABLE_RULE_PENDING 之一；ALREADY_IN_POOL_SKIPPED、硬门短路跳过、CONTRACT_AUDIT_PENDING 或任一路线 FAILED / BLOCKED 属未完成实际评估，不产出]且均未获 ADMISSION_PROPOSED、已证 two_board_today==FALSE 与 lu_count_7d>=2 时产出；target_path_ids 为子集时不得推定未通过或偷跑未请求路线，恒 ()），按 (stock_id, mainline_id) 升序，恒不入池
    summary_counts: E1SummaryCounts
    pool_size_diagnostic: PoolSizeDiagnostic
    formal_pool_mutated: bool               # 硬不变式：恒 False
    formal_cmd_triggered: bool              # 硬不变式：恒 False
    revokes_formal_role: bool               # 硬不变式：恒 False
    trading_advice_generated: bool          # 硬不变式：恒 False
    truncation_applied: bool                # 硬不变式：恒 False
    s_leg_invoked: bool                     # 硬不变式：恒 False
    artifact_status: ArtifactStatus
    has_coexisting_not_evaluable: bool
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility # 显式排除于摘要前镜像
    component_statuses: tuple[ComponentStatusRecord, ...]
    open_rule_disclosures: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str                     # 显式排除于摘要前镜像
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---- 入口 E2：独立二连板观察资格研究 DTO（零 Live / M09 / M10 / M03 依赖）----

@dataclass(frozen=True)
class TwoBoardFactLayer:
    fact_status: TwoBoardFactStatus
    streak_days: int | None
    board_and_st_regime_ref: str | None
    df07_evidence_refs: tuple[str, ...] = ()  # 升序去重


@dataclass(frozen=True)
class ObservationQualificationLayer:
    observation_disposition: ObservationDisposition
    hard_gate_audit: HardGateAudit | None   # 仅未在观察池且 TWO_BOARD_FACT_MET 进入门检时非空
    original_theme_attribution_ref: str     # 真实题材归属引用或 "UNATTRIBUTED_OR_UNKNOWN"，绝不用虚拟 Root 覆盖
    c_gate_applied: bool = False            # 硬不变式：OPEN-M11-03 裁定前恒 False
    reason_codes: tuple[str, ...] = ()      # 升序去重


@dataclass(frozen=True)
class FormalPoolBoundaryDeclaration:
    formal_mainline_pool_written: bool = False          # 硬不变式：恒 False
    requires_e1_and_ap_r6_for_formal_pool: bool = True  # 硬不变式：恒 True


@dataclass(frozen=True)
class IndependentTwoBoardObservationItem:
    """三层三态且将当日涨停事实、历史有效观察资格与当日新资格处置三者分列保留"""
    qualification_key: QualificationKey     # 恒 (stock_id, INDEPENDENT_TWO_BOARD, "INDEPENDENT_TWO_BOARD", "PATH_INDEPENDENT_TWO_BOARD")
    two_board_fact_layer: TwoBoardFactLayer
    historical_observation_status: HistoricalObservationStatus  # 无论当日是否涨停均原样保留，绝不撤销
    observation_qualification_layer: ObservationQualificationLayer
    formal_pool_boundary: FormalPoolBoundaryDeclaration
    item_status: ArtifactStatus
    has_coexisting_not_evaluable: bool = False


@dataclass(frozen=True)
class E2SummaryCounts:
    """
    严格互斥等式：
      newly_qualified + already_in_observation_pool + excluded_by_gate + gate_evidence_unknown
      + fact_not_met + fact_unknown + blocked_count + failed_count == universe_stock_count
    触发交集等式：
      triggered_two_board_count == newly_qualified + already_in_observation_pool + excluded_by_gate
      + gate_evidence_unknown + gate_blocked_count + gate_failed_count
    正交基线披露：
      historical_in_observation_pool_count 独立披露 T−1 历史在池基线数，绝不混入 triggered 与 already_in_observation_pool_count
    """
    universe_stock_count: int
    triggered_two_board_count: int
    newly_qualified_count: int
    already_in_observation_pool_count: int
    excluded_by_gate_count: int
    gate_evidence_unknown_count: int
    gate_blocked_count: int
    gate_failed_count: int
    fact_not_met_count: int
    fact_unknown_count: int
    historical_in_observation_pool_count: int
    blocked_count: int                      # fact_blocked + gate_blocked
    failed_count: int                       # fact_or_history_failed + gate_failed


@dataclass(frozen=True)
class IndependentTwoBoardObservationRequest:
    """E2 请求：物理不包含任何 Live / Scope / M09 / M10 / M03 绑定字段"""
    trade_date: date
    cutoff_at: datetime                     # 必须 timezone-aware 且 utcoffset() is not None
    run_id: str
    purpose: str
    observation_pool_snapshot_version: str
    universe_scope_ref: str
    universe_stock_ids: tuple[str, ...]     # 显式空集 () → A3 NOT_EVALUABLE；非空须升序去重合法 stock_id
    exchange: str = SSE_AUTHORIZED_EXCHANGE
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M11EntryKind = M11EntryKind.E2_INDEPENDENT_TWO_BOARD_OBSERVATION


@dataclass(frozen=True)
class IndependentTwoBoardObservationResult:
    """入口 E2 不可变研究产物（31 字段：3 排除字段；28 顶级摘要前镜像键）"""
    entry_kind: M11EntryKind                # 恒 E2_INDEPENDENT_TWO_BOARD_OBSERVATION
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str                             # 显式排除于摘要前镜像
    rule_version: str
    read_semantics: str                     # Phase 1A 恒 "CURRENT_READ"
    observation_pool_snapshot_version: str
    universe_scope_ref: str
    live_mainline_dependency: str           # 硬不变式：恒 "NONE"
    m09_cycle_dependency: str               # 硬不变式：恒 "NONE"
    m10_role_dependency: str                # 硬不变式：恒 "NONE"
    formal_mainline_pool_written: bool      # 硬不变式：恒 False
    grants_mainline_or_leader_identity: bool  # 硬不变式：恒 False
    observation_items: tuple[IndependentTwoBoardObservationItem, ...]  # 按 stock_id 升序
    summary_counts: E2SummaryCounts
    formal_pool_mutated: bool               # 硬不变式：恒 False
    formal_cmd_triggered: bool              # 硬不变式：恒 False
    revokes_formal_role: bool               # 硬不变式：恒 False
    trading_advice_generated: bool          # 硬不变式：恒 False
    truncation_applied: bool                # 硬不变式：恒 False
    s_leg_invoked: bool                     # 硬不变式：恒 False
    artifact_status: ArtifactStatus
    has_coexisting_not_evaluable: bool
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility # 显式排除于摘要前镜像
    component_statuses: tuple[ComponentStatusRecord, ...]
    open_rule_disclosures: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str                     # 显式排除于摘要前镜像
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---- 入口 E3：在池股生命周期研究 DTO（零入池门回调、零 M09 依赖）----

@dataclass(frozen=True)
class Ma10RuleEvaluation:
    """R-c5 MA10 单日复权收盘跌破评估（全池适用、龙头/中军不豁免；WIN_LT10 必保留 ma10_break=None；通道 2 权限阻断恒 m03_pinned_version_ref=None 且 m03_permission_block_audit_ref 非空）"""
    status: Ma10RuleEvalStatus
    ma10_break: bool | None                 # 仅 VALID(True/False) 时允许精确 bool；WIN_LT10 / UNKNOWN / BLOCKED 恒 None
    m03_pinned_version_ref: str | None      # 仅通道 1 已保存 M03 引用非空；通道 2 恒 None（与 m03_permission_block_audit_ref 互斥）
    m03_permission_block_audit_ref: str | None = None  # 仅通道 2 非 SSE 权限阻断审计引用非空；通道 1 恒 None
    m03_non_sse_blocked: bool = False
    reason_code: str | None = None          # WIN_LT10 恒 "WINDOW_INSUFFICIENT"；通道 2 非 SSE 阻断恒 "BLOCKED_SOURCE_PERMISSION"


@dataclass(frozen=True)
class FormalFadeRuleEvaluation:
    """AP-R19c / AP-R17c 正式退潮评估（独立二连板域恒 NOT_APPLICABLE_INDEP_2B 且 formal_fade_value="NOT_APPLICABLE"）"""
    status: FormalFadeRuleEvalStatus
    formal_fade_value: FormalFadeDisclosureValue
    formal_fade_record_ref: str | None = None
    cmd_applied_at: datetime | None = None
    fade_scope_isolated_to_domain_id: bool = True  # 硬不变式：恒 True
    reason_code: str | None = None


@dataclass(frozen=True)
class Obs10dRuleEvaluation:
    """AP-R20 / H-13 10 交易日观察期评估（同主线正式龙头/中军豁免；撤销自 CMD 生效日起算；身份 UNKNOWN 禁擅自计时）"""
    status: Obs10dRuleEvalStatus
    formal_role_exempt: bool = False
    timer_start_trade_date: date | None = None
    reason_code: str | None = None


@dataclass(frozen=True)
class GeneralLifecycleRuleEvaluation:
    """AP-R19a 非 MA10 留池/走弱/再次走强/组合退出评估（零已撤销旧评分门）"""
    status: GeneralLifecycleRuleEvalStatus
    reason_code: str | None = None


@dataclass(frozen=True)
class LifecycleRuleEvaluations:
    ma10_rule_eval: Ma10RuleEvaluation
    formal_fade_rule_eval: FormalFadeRuleEvaluation
    observation_10d_rule_eval: Obs10dRuleEvaluation
    general_lifecycle_rule_eval: GeneralLifecycleRuleEvaluation


@dataclass(frozen=True)
class PoolLifecycleItem:
    """单条在池资格生命周期项：
    - 进入可信键 B3a/B3b 规则求值的项必须构造完整 rule_evaluations（非 None）；
    - 在前置短路 E3_ITEM_READ_FAIL（FAILED）或 E3-P2a E3_ITEM_TRUST_MISMATCH（BLOCKED）拒识的项严禁伪造已执行规则，必须置 rule_evaluations = None 并于 reason_codes / diagnostics 完整披露拒识/故障诊断"""
    qualification_key: QualificationKey
    admitted_trade_date: date
    origin_attribution: str
    rule_evaluations: LifecycleRuleEvaluations | None  # 仅 E3_ITEM_READ_FAIL / E3_ITEM_TRUST_MISMATCH 前置拒识项为 None；其余全部非 None
    lifecycle_recommendation: LifecycleRecommendation
    item_status: ArtifactStatus
    has_coexisting_not_evaluable: bool      # 任一原子规则为 NOT_EVALUABLE 即 True 并传递至 B4（rule_evaluations is None 时恒 False）
    requires_ap_r6_authorization: bool      # MAINLINE 域恒 True；INDEPENDENT_TWO_BOARD 域按 OPEN-M11-05 标 False + 备注
    exit_write_authority_note: str          # "AP_R6_FORMAL_POOL_CMD_REQUIRED" | "OPEN_M11_05_INDEP_2B_EXIT_AUTHORITY_PENDING"
    revokes_formal_role: bool = False       # 硬不变式：恒 False（AP-R19a(c) / AP-R16(a)）
    clears_other_domain_or_path_qualifications: bool = False  # 硬不变式：恒 False（AP-R17c）
    reason_codes: tuple[str, ...] = ()      # 升序去重


@dataclass(frozen=True)
class E3DomainSummaryCounts:
    """
    分域统计（MAINLINE 与 INDEPENDENT_TWO_BOARD 严格分列）：
    1. 互斥主计数总和恒等于 active_in_pool_input_count（绝不双计项总数）：
       keep + weaken_or_restrengthen + exit_recommended_ma10 + exit_recommended_formal_fade
       + exit_recommended_both + exit_review_10d_or_other + unknown + not_evaluable + blocked + failed
       == active_in_pool_input_count
    2. 正交并存受限披露计数（绝不计入 active_in_pool_input_count 求和）：
       triggered_with_coexisting_unknown / triggered_with_coexisting_blocked / triggered_with_coexisting_not_evaluable
    """
    active_in_pool_input_count: int
    keep_count: int
    weaken_or_restrengthen_count: int
    exit_recommended_ma10_count: int
    exit_recommended_formal_fade_count: int
    exit_recommended_both_count: int
    exit_review_10d_or_other_count: int
    unknown_count: int
    not_evaluable_count: int
    blocked_count: int
    failed_count: int
    triggered_with_coexisting_unknown_count: int
    triggered_with_coexisting_blocked_count: int
    triggered_with_coexisting_not_evaluable_count: int


@dataclass(frozen=True)
class PoolLifecycleStudyRequest:
    """E3 请求：零 M09 绑定、零入池门调用参数"""
    trade_date: date
    cutoff_at: datetime                     # 必须 timezone-aware 且 utcoffset() is not None
    run_id: str
    purpose: str
    pool_snapshot_version: str
    role_snapshot_version: str
    formal_fade_snapshot_version: str
    m03_stock_bindings: tuple[M03StockBinding, ...]
    exchange: str = SSE_AUTHORIZED_EXCHANGE
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = RULE_VERSION_DEFAULT
    study_version: str | None = None
    persist_to_m12: bool = True
    entry_kind: M11EntryKind = M11EntryKind.E3_POOL_LIFECYCLE_STUDY


@dataclass(frozen=True)
class PoolLifecycleStudyResult:
    """入口 E3 不可变研究产物（31 字段：3 排除字段；28 顶级摘要前镜像键）"""
    entry_kind: M11EntryKind                # 恒 E3_POOL_LIFECYCLE_STUDY
    study_version: str
    trade_date: date
    cutoff_at: datetime
    run_id: str                             # 显式排除于摘要前镜像
    rule_version: str
    read_semantics: str                     # Phase 1A 恒 "CURRENT_READ"
    pool_snapshot_version: str
    role_snapshot_version: str
    formal_fade_snapshot_version: str
    m03_pinned_version_refs: tuple[str, ...]  # 升序去重（仅通道 1 已保存 M03 引用）
    m03_permission_block_audit_refs: tuple[str, ...]  # 升序去重（仅通道 2 非 SSE 权限阻断审计引用）
    admission_gate_reinvoked: bool          # 硬不变式：恒 False
    lifecycle_items: tuple[PoolLifecycleItem, ...]  # 按 QualificationKey 升序
    mainline_summary_counts: E3DomainSummaryCounts
    independent_two_board_summary_counts: E3DomainSummaryCounts
    formal_pool_mutated: bool               # 硬不变式：恒 False
    formal_cmd_triggered: bool              # 硬不变式：恒 False
    revokes_formal_role: bool               # 硬不变式：恒 False
    trading_advice_generated: bool          # 硬不变式：恒 False
    truncation_applied: bool                # 硬不变式：恒 False
    s_leg_invoked: bool                     # 硬不变式：恒 False
    artifact_status: ArtifactStatus
    has_coexisting_not_evaluable: bool
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility # 显式排除于摘要前镜像
    component_statuses: tuple[ComponentStatusRecord, ...]
    open_rule_disclosures: tuple[str, ...]
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str                     # 显式排除于摘要前镜像
    digest_schema_version: str = DIGEST_SCHEMA_VERSION


# ---- M12 单向只增核心研究写端口（RW）、三入口运行回执与公开服务协议 ----

@dataclass(frozen=True)
class M11HandoverReceipt:
    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    error_code: str | None = None


class M11M12HandoverPort(Protocol):
    """单向只增核心研究写端口（RW）：严禁覆写历史版本、严禁写入正式主线池台账或调用 AP-R6 CMD；
    同 (entry_kind, study_version) 且同 content_digest 允许幂等返回既有固定引用，不同 content_digest 必须返回 SAVE_FAILED + error_code="M11_STUDY_VERSION_CONFLICT" """

    def save_mainline_pool_admission(
        self,
        result: MainlinePoolAdmissionResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M11HandoverReceipt: ...

    def save_two_board_observation(
        self,
        result: IndependentTwoBoardObservationResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M11HandoverReceipt: ...

    def save_pool_lifecycle_study(
        self,
        result: PoolLifecycleStudyResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> M11HandoverReceipt: ...


@dataclass(frozen=True)
class M11MainlineAdmissionRunOutput:
    artifact: MainlinePoolAdmissionResult | None      # 前置故障 FAILED 或前置拒识 BLOCKED 无可信产物时恒 None
    job_status: ArtifactStatus
    save_status: SaveStatus                           # artifact is None 时恒 NOT_ATTEMPTED
    publish_eligibility: PublishEligibility           # artifact is None 时恒 WITHHELD
    pinned_version_ref: str | None                    # artifact is None 时恒 None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M11TwoBoardObservationRunOutput:
    artifact: IndependentTwoBoardObservationResult | None
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M11PoolLifecycleRunOutput:
    artifact: PoolLifecycleStudyResult | None
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


class M11StrongStockService(Protocol):
    """M11 三个独立公开能力入口协议（独立调用、独立验收、独立保存）"""

    def run_mainline_pool_admission(
        self,
        request: MainlinePoolAdmissionRequest,
    ) -> M11MainlineAdmissionRunOutput: ...

    def run_independent_two_board_observation(
        self,
        request: IndependentTwoBoardObservationRequest,
    ) -> M11TwoBoardObservationRunOutput: ...

    def run_pool_lifecycle_study(
        self,
        request: PoolLifecycleStudyRequest,
    ) -> M11PoolLifecycleRunOutput: ...
