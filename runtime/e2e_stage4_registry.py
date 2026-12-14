"""AlphaPilot 阶段4唯一登记模块（包 A，规格 §3.1）。

依据：派单 #15 7685077666（Tony 裁定 plan 字面与受限消费 A）、Mira
批复 7685895145、补批 7686058926、合同形状确认 7686719373、接口规格
stage4-interface-confirmation-20261214.md §3.1-§3.3。

本模块只含常量与由 contracts/stdlib 静态构造的冻结 DTO 常量：不
import engines、不读环境变量、不接受请求自报、无函数、无样本计数
判据。bytes 限长已由 Mira #15 7688397123 按真实 final_html_bytes
实测确认并入本表（B4-14 工程硬限，非 Owner 冻结业务阈值）。
predicate/recipe/policy/template
digest 均由规范文本/前镜像实算后写死，测试独立重算全等。
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any, Mapping

from core.contracts.m05 import ArtifactStatus, PublishEligibility, SaveStatus
from core.contracts.m12 import (
    AssetCategory,
    CallerKind,
    ExecutionMode,
    SnapshotDomain,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m13 import (
    ApprovedSlotCriticalityEntry,
    ApprovedSlotCriticalityPolicy,
    ApprovedTemplateDescriptor,
    AssetDeliveryMode,
    AudienceView,
    DisclosureItem,
    DisclosureTier,
    M13VerifiedCallerPrincipal,
    ReportType,
    SlotCriticality,
    TemplateApprovalStatus,
)
from core.contracts.m14 import (
    ApprovedA12ParamWhitelistPolicy,
    ApprovedRecipeDescriptor,
    ApprovedRecipeNodeSpec,
    CapabilityVersionSpec,
    DeclaredNodeRole,
    M14DiagnosticCode,
    M14ScopeTag,
    M14VerifiedCallerPrincipal,
    NodeScopeCardinality,
    RecipeApprovalStatus,
    RecipeKind,
    SubjectUniverseCompletenessProofKind,
    SubjectUniverseFieldCompletenessSpec,
    SubjectUniverseSourceKind,
    SubjectUniverseSourceSpec,
)

# ---------------------------------------------------------------- 固定字面

PLAN_ID = "DEFAULT_POST_MARKET"          # Tony 2026-12-13 裁定，不得改字面
PLAN_VERSION = "v0.1"
RECIPE_KIND = RecipeKind.DEFAULT_POST_MARKET_RECIPE
SCOPE_TAG = M14ScopeTag.DEFAULT_POST_MARKET_RECIPE
READ_SEMANTICS = "CURRENT_READ"
EXECUTION_MODE = ExecutionMode.PRODUCTION_LOCAL
POLICY_VERSION = "INTERNAL_PREVIEW_POLICY-v0.1"
TEMPLATE_ID = "TPL_PMR_INTERNAL_PREVIEW_HTML"
TEMPLATE_VERSION = "v0.1"
TEMPLATE_SCHEMA_VERSION = "M13-SCHEMA-v0.1"
REDACTION_POLICY_VERSION = "internal-preview-redact-v0.1"
CW_SUBJECT_REF = "market:ap_r26_post_market_result_set"
CW_TARGET_SCOPE_KEY = "MARKET_WIDE"
CW_RULE_VERSION = "M14-v0.1"             # 工程登记值，不是冻结字面（B4-14）
CW_CONTRACT_VERSION = "M14-v0.1"
CW_DIGEST_SCHEMA_VERSION = "M14-DIGEST-v1"
CW_ARTIFACT_KIND = "AP_R26_POST_MARKET_RESULT_SET"
AP_R26_ARTIFACT_KIND = CW_ARTIFACT_KIND
WR_ARTIFACT_KIND = "M13_REPORT_DRAFT"
WR_CONTRACT_VERSION = "M13-v0.1"
WR_RULE_VERSION = "M13-v0.1"
WR_DIGEST_SCHEMA_VERSION = "M13-DIGEST-v1"
WR_MAX_FINAL_HTML_BYTES = 16_777_216  # 16 MiB；Mira 7688397123 确认的工程硬限
ROOT_SLOT_ID = "M14_AP_R26_ROOT"
RS05_CONSUMER_NODE_ID = "M14_RS05_REGISTRY_LIVE_ANCHOR"
RS05_SLOT_ID = RS05_CONSUMER_NODE_ID
RS05_SNAPSHOT_VERSION = "rs05-registry-live-20261203-dblive001-internal-v1"
QUALITY_SLOT_ID = "M13_DATA_QUALITY_AND_LIMITS"
FILTER_RATIONALE_REFS = ("AP-R25a:DEFAULT_POST_MARKET_RECIPE:v0.1",)
LIVE_RE_EVAL_M06_M07_ENABLED = False     # 明文登记无接线（B4-09）
UNKNOWN_UPSTREAM_DIAGNOSTIC_CODE = "STAGE4_UNKNOWN_UPSTREAM_DIAGNOSTIC"

# attestation 两法 purpose（规格 §3.3；channel 诚实使用 READ_PINNED）
ATTESTATION_ISSUE_PURPOSE = "M14_SUBJECT_UNIVERSE_ATTESTATION_ISSUE"
ATTESTATION_VERIFY_PURPOSE = "M14_SUBJECT_UNIVERSE_ATTESTATION_VERIFY"

# ------------------------------------------------- M05 全集封闭谓词（B4-08）

PREDICATE_ID = "AP-M05-CANDIDATE-UNIVERSE-COMPLETE"
PREDICATE_VERSION = "v0.1"
M05_UNIVERSE_FIELD_PATH = "$.candidates[].representative_root_id"
PREDICATE_CANONICAL_TEXT = (
    "AP-M05-CANDIDATE-UNIVERSE-COMPLETE v0.1\n"
    "source: UPSTREAM_FIXED_ARTIFACT node=M05_FIXED_CANDIDATES "
    "producer=M05 target_scope_key=MARKET_WIDE "
    "artifact_kind=FIXED_CANDIDATE_SET\n"
    "path: $.candidates[].representative_root_id\n"
    "exact FixedCandidateSet payload; six-item binding (source node, "
    "producer, target scope key, artifact kind, pinned version ref, "
    "content digest) exact; descriptor and payload digest exact; "
    "trade date, cutoff and read semantics bound; path expansion has "
    "no truncation signal, no duplicate and no empty root id; "
    "candidates equal the path expansion exactly; downstream dispatch "
    "eligibility only ELIGIBLE_FOR_EVALUATION or SKIPPED_LIVE_EXISTING; "
    "the eligible and skipped partitions are disjoint and their union "
    "is the whole universe; identity classification and eligibility are "
    "mutually consistent. Any other disposition, duplicate root, empty "
    "root, truncation signal or digest mismatch fails closed with no "
    "subset expansion.\n")
PREDICATE_DIGEST = "ad106841ef537d07ca815a8496ab6ea21dcdfae956e17b19bc0e661b02f32613"

M05_CANDIDATE_UNIVERSE_SOURCE = SubjectUniverseSourceSpec(
    source_kind=SubjectUniverseSourceKind.UPSTREAM_FIXED_ARTIFACT,
    source_node_id="M05_FIXED_CANDIDATES",
    source_producer_module="M05",
    source_target_scope_key="MARKET_WIDE",
    source_rs05_domain=None,
    source_artifact_kind="FIXED_CANDIDATE_SET",
    subject_id_field_path=M05_UNIVERSE_FIELD_PATH,
    field_completeness_proof=SubjectUniverseFieldCompletenessSpec(
        proof_kind=SubjectUniverseCompletenessProofKind
        .CLOSED_COMPLETENESS_PREDICATE,
        predicate_id=PREDICATE_ID,
        predicate_version=PREDICATE_VERSION,
        predicate_digest=PREDICATE_DIGEST))

# ---------------------------------------------------------- 核心节点与 recipe

CAPABILITY_VERSIONS = (
    CapabilityVersionSpec("M02", "M02-v0.3", "M02-v0.3"),
    CapabilityVersionSpec("M05", "M05-v0.1.2", "M05-v0.1"),
    CapabilityVersionSpec("M06", "M06-v0.1", "M06-RULES-v0.1"),
    CapabilityVersionSpec("M07", "M07-v0.1", "M07-RULES-v0.1"),
    CapabilityVersionSpec("M08", "M08-v0.1.1", "M08-v0.1"),
)
CAPABILITY_VERSION_BY_MODULE: Mapping[str, CapabilityVersionSpec] = \
    MappingProxyType({c.module_id: c for c in CAPABILITY_VERSIONS})

# node_id 与 slot_id 同字面，entry_kind 用 artifact_kind；track_id 是工程
# 登记字面，不宣称合同冻结。五节点全 REQUIRED_IN_RECIPE、全启用、
# requires_verified_live_mainlines=False、不声明涉案 RS-05 域。
CORE_NODES = (
    ApprovedRecipeNodeSpec(
        node_id="M02_MARKET_ENVIRONMENT", slot_id="M02_MARKET_ENVIRONMENT",
        track_id="TRACK_1_MARKET", producer_module="M02",
        entry_kind="MARKET_ENVIRONMENT_COMPOSITE",
        artifact_kind="MARKET_ENVIRONMENT_COMPOSITE",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        scope_cardinality=NodeScopeCardinality.MARKET_WIDE,
        requires_verified_live_mainlines=False, enabled_by_recipe=True,
        implicated_rs05_domains=(), subject_universe_source=None),
    ApprovedRecipeNodeSpec(
        node_id="M05_FIXED_CANDIDATES", slot_id="M05_FIXED_CANDIDATES",
        track_id="TRACK_3_THEME", producer_module="M05",
        entry_kind="FIXED_CANDIDATE_SET",
        artifact_kind="FIXED_CANDIDATE_SET",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        scope_cardinality=NodeScopeCardinality.MARKET_WIDE,
        requires_verified_live_mainlines=False, enabled_by_recipe=True,
        implicated_rs05_domains=(), subject_universe_source=None),
    ApprovedRecipeNodeSpec(
        node_id="M06_INDUSTRY_LOGIC", slot_id="M06_INDUSTRY_LOGIC",
        track_id="TRACK_3_THEME", producer_module="M06",
        entry_kind="INDUSTRY_LOGIC_EVALUATION",
        artifact_kind="INDUSTRY_LOGIC_EVALUATION",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        scope_cardinality=NodeScopeCardinality.PER_SUBJECT_OBJECT,
        requires_verified_live_mainlines=False, enabled_by_recipe=True,
        implicated_rs05_domains=(),
        subject_universe_source=M05_CANDIDATE_UNIVERSE_SOURCE),
    ApprovedRecipeNodeSpec(
        node_id="M07_MARKET_RECOGNITION", slot_id="M07_MARKET_RECOGNITION",
        track_id="TRACK_3_THEME", producer_module="M07",
        entry_kind="MARKET_RECOGNITION_RESULT",
        artifact_kind="MARKET_RECOGNITION_RESULT",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        scope_cardinality=NodeScopeCardinality.PER_SUBJECT_OBJECT,
        requires_verified_live_mainlines=False, enabled_by_recipe=True,
        implicated_rs05_domains=(),
        subject_universe_source=M05_CANDIDATE_UNIVERSE_SOURCE),
    ApprovedRecipeNodeSpec(
        node_id="M08_MAINLINE_ADJUDICATION",
        slot_id="M08_MAINLINE_ADJUDICATION",
        track_id="TRACK_3_THEME", producer_module="M08",
        entry_kind="MAINLINE_ESTABLISHMENT_ADJUDICATION",
        artifact_kind="MAINLINE_ESTABLISHMENT_ADJUDICATION",
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        scope_cardinality=NodeScopeCardinality.MARKET_WIDE,
        requires_verified_live_mainlines=False, enabled_by_recipe=True,
        implicated_rs05_domains=(), subject_universe_source=None),
)
CORE_NODE_IDS = tuple(node.node_id for node in CORE_NODES)
CORE_SLOT_IDS = tuple(node.slot_id for node in CORE_NODES)

RECIPE = ApprovedRecipeDescriptor(
    plan_id=PLAN_ID, plan_version=PLAN_VERSION, recipe_kind=RECIPE_KIND,
    scope_tag=SCOPE_TAG, approval_status=RecipeApprovalStatus.APPROVED,
    slot_criticality_list_approved=True,
    declared_capability_versions=CAPABILITY_VERSIONS,
    declared_nodes=CORE_NODES,
    live_re_eval_m06_m07_enabled=LIVE_RE_EVAL_M06_M07_ENABLED,
    a12_whitelist_policy=ApprovedA12ParamWhitelistPolicy(),
    a12_baseline_plan_id=None, a12_baseline_plan_version=None)

# 由同一核心节点表静态构造：五槽两面均 REQUIRED_CORE；根、硬锚、
# optional、龙虎榜都不是 recipe 槽，不进 slot policy。
SLOT_POLICY = ApprovedSlotCriticalityPolicy(
    policy_version=POLICY_VERSION, is_frozen=True,
    entries=tuple(ApprovedSlotCriticalityEntry(
        slot_id=node.slot_id, producer_module=node.producer_module,
        artifact_kind=node.artifact_kind,
        scope_cardinality=node.scope_cardinality.value,
        criticality_when_has_live=SlotCriticality.REQUIRED_CORE,
        criticality_when_verified_zero_live=SlotCriticality.REQUIRED_CORE)
        for node in CORE_NODES))

# ------------------------------------------------------------ 人话与 tier 表

# 码到人话封闭表：覆盖 M14DiagnosticCode 全集（含阶段4七码），报告与
# gaps 的 reason_text 只取本表，不自造原因（规格包 B/D）。
DIAGNOSTIC_REASON_TEXT: Mapping[M14DiagnosticCode, str] = MappingProxyType({
    M14DiagnosticCode.M14_INVALID_REQUEST_OR_CONTEXT: "请求或执行上下文不合法，装配已拒绝。",
    M14DiagnosticCode.M14_INVALID_CUTOFF: "截止时间不合法，装配已拒绝。",
    M14DiagnosticCode.M14_INVALID_READ_SEMANTICS: "读取语义不合法，本阶段只认 CURRENT_READ。",
    M14DiagnosticCode.M14_IMPLICIT_LATEST_OR_TMP_FORBIDDEN: "禁止隐式最新版或临时输入，必须显式固定引用。",
    M14DiagnosticCode.M14_FORBIDDEN_SCHEDULE_OR_BACKFILL_GATE: "时刻门控或文件回填不在本阶段，装配已拒绝。",
    M14DiagnosticCode.M14_DEFERRED_STRATEGY_OR_PHASE1B_FORBIDDEN: "延期策略或后续阶段能力不在本阶段，装配已拒绝。",
    M14DiagnosticCode.M14_CORE_RULE_OVERRIDE_FORBIDDEN: "禁止覆写核心规则，装配已拒绝。",
    M14DiagnosticCode.M14_PERMISSION_DENIED: "主体权限不足，装配已拒绝。",
    M14DiagnosticCode.M14_READONLY_MODE_WRITE_DENIED: "只读模式禁止写入。",
    M14DiagnosticCode.M14_FORMAL_CMD_BOUNDARY_VIOLATION: "正式命令边界被触碰，装配已拒绝。",
    M14DiagnosticCode.M14_DELEGATION_UNAUTHORIZED: "委派新执行未获授权，本阶段零委派。",
    M14DiagnosticCode.M14_CROSS_PRINCIPAL_EDGE_REPLAY_DENIED: "跨主体重放交接边已拒绝。",
    M14DiagnosticCode.M14_RECIPE_UNAPPROVED_OR_UNKNOWN: "方案未批准或未登记，装配已拒绝。",
    M14DiagnosticCode.M14_SCOPE_TAG_RECIPE_MISMATCH: "作用域标签与方案类别不匹配。",
    M14DiagnosticCode.M14_CW_ISOLATION_OR_BOUNDARY_VIOLATION: "结果集隔离或写入边界不合法。",
    M14DiagnosticCode.M14_INVALID_A12_PARAM_SPEC: "参数对比规格不合法，本阶段不做参数对比。",
    M14DiagnosticCode.M14_A12_BASELINE_READ_FAILED: "参数对比基准读取失败，本阶段不做参数对比。",
    M14DiagnosticCode.M14_A12_BASELINE_UNSAVED_OR_INVALID: "参数对比基准未保存或不合法，本阶段不做参数对比。",
    M14DiagnosticCode.M14_A12_SHARED_REUSE_OR_VERSION_MISMATCH: "参数对比共享引用或版本不一致，本阶段不做参数对比。",
    M14DiagnosticCode.M14_RS05_ANCHOR_READ_FAILED: "内部锚快照读取失败，状态如实阻断。",
    M14DiagnosticCode.M14_RS05_ANCHOR_BLOCKED_OR_INVALID_SHAPE: "内部锚快照阻断或形状不合法。",
    M14DiagnosticCode.M14_RS05_LIVE_FILTER_SCOPE_VIOLATION: "内部锚全市场范围被缩小过滤，已拒绝。",
    M14DiagnosticCode.M14_VERIFIED_ZERO_LIVE_SKIP: "已核验无在位主线，相关节点按规则跳过。",
    M14DiagnosticCode.M14_OPTIONAL_NODE_NOT_ENABLED: "可选节点本阶段未启用。",
    M14DiagnosticCode.M14_LIVE_SNAPSHOT_UNKNOWN_UNINVOKED: "在位快照未知，相关节点未调用。",
    M14DiagnosticCode.M14_UPSTREAM_DEPENDENCY_FAILED: "上游依赖失败，本节点未执行。",
    M14DiagnosticCode.M14_UPSTREAM_DEPENDENCY_BLOCKED: "上游依赖阻断，本节点未执行。",
    M14DiagnosticCode.M14_NODE_CAP_VIOLATION_BLOCKED: "节点状态越过封顶规则，已阻断并审计留痕。",
    M14DiagnosticCode.M14_NODE_UNSAVED_NOT_PUBLISHED: "节点产物未保存，不作正向消费。",
    M14DiagnosticCode.M14_NODE_EXECUTION_FAILED_UNSAVED: "节点执行失败且未保存。",
    M14DiagnosticCode.M14_NODE_RW_SAVE_FAILED: "节点产物保存失败。",
    M14DiagnosticCode.M14_REUSED_PINNED_READ_FAILED: "固定引用读取失败，整集阻断且不保存结果集。",
    M14DiagnosticCode.M14_REUSED_PINNED_REJECTED: "固定引用绑定或来源核验被拒，整集阻断且不保存结果集。",
    M14DiagnosticCode.M14_SLOT_SCOPE_UNIQUENESS_VIOLATION: "槽位与范围唯一性被破坏，整集阻断。",
    M14DiagnosticCode.M14_MANIFEST_COMPLETENESS_OR_UNIQUENESS_VIOLATION: "清单完整性或唯一性不成立，整集阻断。",
    M14DiagnosticCode.M14_SUBJECT_UNIVERSE_SOURCE_INCOMPLETE_OR_INVALID: "对象全集来源不完整或未通过封闭谓词，整集阻断。",
    M14DiagnosticCode.M14_SLOT_CRITICALITY_LIST_UNAPPROVED: "槽位清单未批准，装配已拒绝。",
    M14DiagnosticCode.M14_DIGEST_CANONICALIZATION_FAILED: "摘要规范化失败，未保存结果集。",
    M14DiagnosticCode.M12_DIGEST_VERIFIER_UNFROZEN: "摘要核验器未注册或未冻结，保存已拒绝。",
    M14DiagnosticCode.M12_VERSION_CONFLICT: "同自然键版本冲突，保存已拒绝。",
    M14DiagnosticCode.M12_DIGEST_PAYLOAD_MISMATCH: "载荷与摘要不一致，保存已拒绝。",
    M14DiagnosticCode.M14_CW_SAVE_FAILED: "结果集保存失败。",
    M14DiagnosticCode.M14_M13_HANDOFF_GATED_OPEN_M14_01: "报告交接仍受硬门控制，未宣称可交接。",
    M14DiagnosticCode.M14_SKIPPED_LIVE_EXISTING_AUTHORITATIVE: "已在位，按候选集权威处置跳过本轮判定，无本轮产物引用。",
    M14DiagnosticCode.M14_REUSED_PINNED_BLOCKED_AUDIT: "已保存固定产物为阻断状态，只作审计与内部受限披露，不作正向结论。",
    M14DiagnosticCode.M14_REUSED_PINNED_UNKNOWN_OR_NE: "已保存固定产物为未知或不可评价，原状态披露，不补零、不猜填。",
    M14DiagnosticCode.M14_REUSED_PINNED_VALID: "已保存固定产物绑定核验通过并复用。",
    M14DiagnosticCode.M14_RESTRICTED_PINNED_DISCLOSURE: "内部预览受限披露引用，不进核心槽、不改变业务结论，限制原样披露。",
    M14DiagnosticCode.M14_OPTIONAL_MODULE_NOT_SUPPLIED: "可选模块本阶段未供应，不伪造槽位或结论。",
    M14DiagnosticCode.M14_NO_SUPPLY_PORT_DISCLOSURE: "无供应口，本阶段如实披露缺失，不伪造槽位或数据。",
})

# tier 表：默认正文关键；未启用/未供应/无供应口/复用有效为附录一般。
# 受限、跳过、阻断、未知或不可评价恒正文关键，绝不降为内部隐藏。
DIAGNOSTIC_DISCLOSURE_TIER: Mapping[M14DiagnosticCode, DisclosureTier] = \
    MappingProxyType({
        **{code: DisclosureTier.T1_BODY_CRITICAL
           for code in M14DiagnosticCode},
        M14DiagnosticCode.M14_OPTIONAL_NODE_NOT_ENABLED:
            DisclosureTier.T2_APPENDIX_GENERAL,
        M14DiagnosticCode.M14_OPTIONAL_MODULE_NOT_SUPPLIED:
            DisclosureTier.T2_APPENDIX_GENERAL,
        M14DiagnosticCode.M14_NO_SUPPLY_PORT_DISCLOSURE:
            DisclosureTier.T2_APPENDIX_GENERAL,
        M14DiagnosticCode.M14_REUSED_PINNED_VALID:
            DisclosureTier.T2_APPENDIX_GENERAL,
    })

# -------------------------------------------------------------- 固定披露

# 模板 required_disclosure_anchors 恰为本表码元组；M13 每份内部预览
# 必须逐条出（可另附 source refs，不得删改码/tier/原因）。
FIXED_DISCLOSURES = (
    DisclosureItem(
        "CURRENT_READ_BOUNDARY", DisclosureTier.T1_BODY_CRITICAL,
        QUALITY_SLOT_ID, "读取语义",
        "CURRENT_READ：按当前库内固定引用读取，不宣称当时可见或 PIT。"),
    DisclosureItem(
        "INTERNAL_PREVIEW_WITHHELD", DisclosureTier.T1_BODY_CRITICAL,
        QUALITY_SLOT_ID, "报告性质",
        "仅内部预览，报告恒 WITHHELD；零批准、零发布、零客户面。"),
    DisclosureItem(
        "RS05_INTERNAL_ANCHOR_NOT_FORMAL_HISTORY",
        DisclosureTier.T1_BODY_CRITICAL, RS05_SLOT_ID, "内部锚",
        "内部验收锚，源 DB-LIVE-001，非 AlphaPilot 正式历史。"),
    DisclosureItem(
        "FORMAL_S_LEG_NOT_ENABLED", DisclosureTier.T1_BODY_CRITICAL,
        QUALITY_SLOT_ID, "正式 S 腿",
        "正式 S 腿未启用，相关状态原样披露，不产生正式结论。"),
    DisclosureItem(
        "STALE_CHECK_UNKNOWN", DisclosureTier.T1_BODY_CRITICAL,
        QUALITY_SLOT_ID, "过时检查",
        "过时检查未知（STALE_CHECK_UNKNOWN），不自裁新鲜。"),
    DisclosureItem(
        "DRAGON_TIGER_NO_SUPPLY_PORT", DisclosureTier.T2_APPENDIX_GENERAL,
        QUALITY_SLOT_ID, "龙虎榜",
        "龙虎榜无供应口，本阶段披露缺失，不伪造槽位或数据。"),
    DisclosureItem(
        "OPTIONAL_MODULES_NOT_SUPPLIED", DisclosureTier.T2_APPENDIX_GENERAL,
        QUALITY_SLOT_ID, "可选模块",
        "可选模块本阶段未供应，逐项缺口见结果集披露，不伪造结论。"),
    DisclosureItem(
        "CROSS_LAYER_SYNTHESIS_NOT_PRODUCED",
        DisclosureTier.T2_APPENDIX_GENERAL, QUALITY_SLOT_ID, "跨层综合",
        "无综合结论真源，本报告不出跨层综合结论。"),
    DisclosureItem(
        "STAGE2_STAGE3_HANDOVER_EDGES_AS_RECORDED",
        DisclosureTier.T2_APPENDIX_GENERAL, QUALITY_SLOT_ID, "上游交接边",
        "阶段2/3 产物内交接边记录原样披露，不追认未签发边。"),
)
FIXED_DISCLOSURE_CODES = tuple(item.disclosure_code
                               for item in FIXED_DISCLOSURES)

TEMPLATE = ApprovedTemplateDescriptor(
    template_id=TEMPLATE_ID, template_version=TEMPLATE_VERSION,
    schema_version=TEMPLATE_SCHEMA_VERSION,
    approval_status=TemplateApprovalStatus.APPROVED,
    supported_report_type=ReportType.POST_MARKET_REVIEW,
    supported_audience_view=AudienceView.INTERNAL_PREVIEW,
    required_disclosure_anchors=FIXED_DISCLOSURE_CODES,
    client_redaction_policy_version=REDACTION_POLICY_VERSION,
    asset_delivery_mode=AssetDeliveryMode.INLINE_ONLY)

# ------------------------------------------- optional / 龙虎榜 / 硬锚期望

# (module_id, disclosure node_id, target_scope_key)；不进 recipe。
OPTIONAL_MODULE_DISCLOSURES = (
    ("M03", "DISCLOSURE_M03_NOT_SUPPLIED", "MARKET_WIDE"),
    ("M09", "DISCLOSURE_M09_NOT_SUPPLIED", "MARKET_WIDE"),
    ("M10", "DISCLOSURE_M10_NOT_SUPPLIED", "MARKET_WIDE"),
    ("M11", "DISCLOSURE_M11_NOT_SUPPLIED", "MARKET_WIDE"),
)
DRAGON_TIGER_DISCLOSURE_NODE_ID = "DISCLOSURE_DRAGON_TIGER_NO_SUPPLY_PORT"
DRAGON_TIGER_DISCLOSURE_TARGET = "MARKET_WIDE"

HARD_ANCHOR_NODE_ID = "DISCLOSURE_M02_EQUITY_ANCHOR"
HARD_ANCHOR_SLOT_ID = "M02_EQUITY_ANCHOR_000001_SZ"
HARD_ANCHOR_STOCK_ID = "000001.SZ"
HARD_ANCHOR_DISCLOSURE_ID = HARD_ANCHOR_NODE_ID
# 绑定期望（规格 §3.4 窄谓词面）；数值只读已保存资产，登记不写样本值。
HARD_ANCHOR_EXPECTATIONS: Mapping[str, Any] = MappingProxyType({
    "node_id": HARD_ANCHOR_NODE_ID,
    "slot_id": HARD_ANCHOR_SLOT_ID,
    "stock_id": HARD_ANCHOR_STOCK_ID,
    "producer_module": "M02",
    "artifact_kind": "EQUITY_DAILY_ANCHOR_SNAPSHOT",
    "subject_ref": "equity:000001.SZ",
    "target_scope_key": HARD_ANCHOR_STOCK_ID,
    "scope_version": None,
    "contract_version": "M02-v0.3",
    "rule_version": "M02-EQUITY-ANCHOR-v0.1",
    "digest_schema_version": "M02-EQUITY-ANCHOR-DIGEST-v1",
    "asset_category": AssetCategory.CORE_AUTHORITATIVE,
    "artifact_status": ArtifactStatus.PARTIAL,
    "publish_eligibility": PublishEligibility.WITHHELD,
    "save_status": SaveStatus.SAVED,
    "audience_view": AudienceView.INTERNAL_PREVIEW,
})

# -------------------------------------------------------------------- 主体

# allowed_plan_ids 三面全等（M14 的 M12 主体、外层 M14 主体、M13 的 M12
# 主体；M13 调用主体 DTO 无此字段）。coexisting/historical/AP-R50 凡
# DTO 有该字段者全 False 明文写出，不为放行边置旗（B4-04）。
M14_M12_PRINCIPAL = VerifiedCallerPrincipal(
    principal_id="M14", caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
    execution_mode_bound=EXECUTION_MODE,
    allowed_write_ports=frozenset({WritePortKind.CW}),
    allowed_producer_modules=frozenset({"M14"}),
    allowed_artifact_kinds_by_module=MappingProxyType(
        {"M14": frozenset({CW_ARTIFACT_KIND})}),
    allowed_read_asset_categories=frozenset({
        AssetCategory.CORE_AUTHORITATIVE,
        AssetCategory.APPLICATION_WORKSHOP}),
    allowed_plan_ids=frozenset({PLAN_ID}),
    allowed_formal_history_domains=frozenset(
        {SnapshotDomain.REGISTRY_LIVE_IDENTITY}),
    allowed_historical_e1_series=False,
    allowed_coexisting_ne_withheld_observe=False,
    on_demand_ap_r50_authorized=False)

M14_PRINCIPAL = M14VerifiedCallerPrincipal(
    m12_principal=M14_M12_PRINCIPAL,
    allowed_recipe_kinds=frozenset({RECIPE_KIND}),
    allowed_plan_ids=frozenset({PLAN_ID}),
    delegation_policy_frozen=False,
    delegation_policy_version=None,
    delegation_authorized_modules=frozenset(),
    open_m14_01_alignment_frozen=False)  # 不以主体自报替代引擎硬门

M13_M12_PRINCIPAL = VerifiedCallerPrincipal(
    principal_id="M13", caller_kind=CallerKind.REPORT_GENERATOR,
    execution_mode_bound=EXECUTION_MODE,
    allowed_write_ports=frozenset({WritePortKind.WR}),
    allowed_producer_modules=frozenset({"M13"}),
    allowed_artifact_kinds_by_module=MappingProxyType(
        {"M13": frozenset({WR_ARTIFACT_KIND})}),
    allowed_read_asset_categories=frozenset({
        AssetCategory.CORE_AUTHORITATIVE,
        AssetCategory.APPLICATION_WORKSHOP, AssetCategory.REPORT}),
    allowed_plan_ids=frozenset({PLAN_ID}),
    allowed_formal_history_domains=frozenset(
        {SnapshotDomain.REGISTRY_LIVE_IDENTITY}),
    allowed_historical_e1_series=False,
    allowed_coexisting_ne_withheld_observe=False,
    on_demand_ap_r50_authorized=False)

M13_PRINCIPAL = M13VerifiedCallerPrincipal(
    principal_id="M13",
    open_m13_04_policy_frozen=True,
    open_m13_04_policy_version=POLICY_VERSION,
    can_generate_client_facing=False,
    can_read_client_facing=False,
    internal_preview_access_granted=True,
    edit_scopes=(),
    approval_authorized=False,
    publish_authorized=False)

# ---------------------------------------------- digest 前镜像与实算常量
# 前镜像为登记 DTO 全字段普通形（stage4_identity 同法重算，测试逐项
# 全等）；digest 为其规范 JSON UTF-8 SHA-256 实算值。
RECIPE_PREIMAGE: Mapping[str, Any] = MappingProxyType(
{'a12_baseline_plan_id': None,
 'a12_baseline_plan_version': None,
 'a12_whitelist_policy': {'allowed_params': [],
                          'is_frozen': False,
                          'policy_version': None},
 'approval_status': 'APPROVED',
 'declared_capability_versions': [{'contract_version': 'M02-v0.3',
                                   'module_id': 'M02',
                                   'rule_version': 'M02-v0.3'},
                                  {'contract_version': 'M05-v0.1.2',
                                   'module_id': 'M05',
                                   'rule_version': 'M05-v0.1'},
                                  {'contract_version': 'M06-v0.1',
                                   'module_id': 'M06',
                                   'rule_version': 'M06-RULES-v0.1'},
                                  {'contract_version': 'M07-v0.1',
                                   'module_id': 'M07',
                                   'rule_version': 'M07-RULES-v0.1'},
                                  {'contract_version': 'M08-v0.1.1',
                                   'module_id': 'M08',
                                   'rule_version': 'M08-v0.1'}],
 'declared_nodes': [{'artifact_kind': 'MARKET_ENVIRONMENT_COMPOSITE',
                     'declared_role': 'REQUIRED_IN_RECIPE',
                     'enabled_by_recipe': True,
                     'entry_kind': 'MARKET_ENVIRONMENT_COMPOSITE',
                     'implicated_rs05_domains': [],
                     'node_id': 'M02_MARKET_ENVIRONMENT',
                     'producer_module': 'M02',
                     'requires_verified_live_mainlines': False,
                     'scope_cardinality': 'MARKET_WIDE',
                     'slot_id': 'M02_MARKET_ENVIRONMENT',
                     'subject_universe_source': None,
                     'track_id': 'TRACK_1_MARKET'},
                    {'artifact_kind': 'FIXED_CANDIDATE_SET',
                     'declared_role': 'REQUIRED_IN_RECIPE',
                     'enabled_by_recipe': True,
                     'entry_kind': 'FIXED_CANDIDATE_SET',
                     'implicated_rs05_domains': [],
                     'node_id': 'M05_FIXED_CANDIDATES',
                     'producer_module': 'M05',
                     'requires_verified_live_mainlines': False,
                     'scope_cardinality': 'MARKET_WIDE',
                     'slot_id': 'M05_FIXED_CANDIDATES',
                     'subject_universe_source': None,
                     'track_id': 'TRACK_3_THEME'},
                    {'artifact_kind': 'INDUSTRY_LOGIC_EVALUATION',
                     'declared_role': 'REQUIRED_IN_RECIPE',
                     'enabled_by_recipe': True,
                     'entry_kind': 'INDUSTRY_LOGIC_EVALUATION',
                     'implicated_rs05_domains': [],
                     'node_id': 'M06_INDUSTRY_LOGIC',
                     'producer_module': 'M06',
                     'requires_verified_live_mainlines': False,
                     'scope_cardinality': 'PER_SUBJECT_OBJECT',
                     'slot_id': 'M06_INDUSTRY_LOGIC',
                     'subject_universe_source': {'field_completeness_proof': {'attestation_expected_value': None,
                                                                              'attestation_field_path': None,
                                                                              'attestation_target_path_binding': None,
                                                                              'predicate_digest': 'ad106841ef537d07ca815a8496ab6ea21dcdfae956e17b19bc0e661b02f32613',
                                                                              'predicate_id': 'AP-M05-CANDIDATE-UNIVERSE-COMPLETE',
                                                                              'predicate_version': 'v0.1',
                                                                              'proof_kind': 'CLOSED_COMPLETENESS_PREDICATE'},
                                                 'source_artifact_kind': 'FIXED_CANDIDATE_SET',
                                                 'source_kind': 'UPSTREAM_FIXED_ARTIFACT',
                                                 'source_node_id': 'M05_FIXED_CANDIDATES',
                                                 'source_producer_module': 'M05',
                                                 'source_rs05_domain': None,
                                                 'source_target_scope_key': 'MARKET_WIDE',
                                                 'subject_id_field_path': '$.candidates[].representative_root_id'},
                     'track_id': 'TRACK_3_THEME'},
                    {'artifact_kind': 'MARKET_RECOGNITION_RESULT',
                     'declared_role': 'REQUIRED_IN_RECIPE',
                     'enabled_by_recipe': True,
                     'entry_kind': 'MARKET_RECOGNITION_RESULT',
                     'implicated_rs05_domains': [],
                     'node_id': 'M07_MARKET_RECOGNITION',
                     'producer_module': 'M07',
                     'requires_verified_live_mainlines': False,
                     'scope_cardinality': 'PER_SUBJECT_OBJECT',
                     'slot_id': 'M07_MARKET_RECOGNITION',
                     'subject_universe_source': {'field_completeness_proof': {'attestation_expected_value': None,
                                                                              'attestation_field_path': None,
                                                                              'attestation_target_path_binding': None,
                                                                              'predicate_digest': 'ad106841ef537d07ca815a8496ab6ea21dcdfae956e17b19bc0e661b02f32613',
                                                                              'predicate_id': 'AP-M05-CANDIDATE-UNIVERSE-COMPLETE',
                                                                              'predicate_version': 'v0.1',
                                                                              'proof_kind': 'CLOSED_COMPLETENESS_PREDICATE'},
                                                 'source_artifact_kind': 'FIXED_CANDIDATE_SET',
                                                 'source_kind': 'UPSTREAM_FIXED_ARTIFACT',
                                                 'source_node_id': 'M05_FIXED_CANDIDATES',
                                                 'source_producer_module': 'M05',
                                                 'source_rs05_domain': None,
                                                 'source_target_scope_key': 'MARKET_WIDE',
                                                 'subject_id_field_path': '$.candidates[].representative_root_id'},
                     'track_id': 'TRACK_3_THEME'},
                    {'artifact_kind': 'MAINLINE_ESTABLISHMENT_ADJUDICATION',
                     'declared_role': 'REQUIRED_IN_RECIPE',
                     'enabled_by_recipe': True,
                     'entry_kind': 'MAINLINE_ESTABLISHMENT_ADJUDICATION',
                     'implicated_rs05_domains': [],
                     'node_id': 'M08_MAINLINE_ADJUDICATION',
                     'producer_module': 'M08',
                     'requires_verified_live_mainlines': False,
                     'scope_cardinality': 'MARKET_WIDE',
                     'slot_id': 'M08_MAINLINE_ADJUDICATION',
                     'subject_universe_source': None,
                     'track_id': 'TRACK_3_THEME'}],
 'live_re_eval_m06_m07_enabled': False,
 'plan_id': 'DEFAULT_POST_MARKET',
 'plan_version': 'v0.1',
 'recipe_kind': 'DEFAULT_POST_MARKET_RECIPE',
 'scope_tag': 'DEFAULT_POST_MARKET_RECIPE',
 'slot_criticality_list_approved': True})
RECIPE_DIGEST = "3bf9eb4a1032c1aa3dfce8b6f13816513b9553c351cbfa8c63eac62a3312dc28"

SLOT_POLICY_PREIMAGE: Mapping[str, Any] = MappingProxyType(
{'entries': [{'artifact_kind': 'MARKET_ENVIRONMENT_COMPOSITE',
              'criticality_when_has_live': 'REQUIRED_CORE',
              'criticality_when_verified_zero_live': 'REQUIRED_CORE',
              'producer_module': 'M02',
              'scope_cardinality': 'MARKET_WIDE',
              'slot_id': 'M02_MARKET_ENVIRONMENT'},
             {'artifact_kind': 'FIXED_CANDIDATE_SET',
              'criticality_when_has_live': 'REQUIRED_CORE',
              'criticality_when_verified_zero_live': 'REQUIRED_CORE',
              'producer_module': 'M05',
              'scope_cardinality': 'MARKET_WIDE',
              'slot_id': 'M05_FIXED_CANDIDATES'},
             {'artifact_kind': 'INDUSTRY_LOGIC_EVALUATION',
              'criticality_when_has_live': 'REQUIRED_CORE',
              'criticality_when_verified_zero_live': 'REQUIRED_CORE',
              'producer_module': 'M06',
              'scope_cardinality': 'PER_SUBJECT_OBJECT',
              'slot_id': 'M06_INDUSTRY_LOGIC'},
             {'artifact_kind': 'MARKET_RECOGNITION_RESULT',
              'criticality_when_has_live': 'REQUIRED_CORE',
              'criticality_when_verified_zero_live': 'REQUIRED_CORE',
              'producer_module': 'M07',
              'scope_cardinality': 'PER_SUBJECT_OBJECT',
              'slot_id': 'M07_MARKET_RECOGNITION'},
             {'artifact_kind': 'MAINLINE_ESTABLISHMENT_ADJUDICATION',
              'criticality_when_has_live': 'REQUIRED_CORE',
              'criticality_when_verified_zero_live': 'REQUIRED_CORE',
              'producer_module': 'M08',
              'scope_cardinality': 'MARKET_WIDE',
              'slot_id': 'M08_MAINLINE_ADJUDICATION'}],
 'is_frozen': True,
 'policy_version': 'INTERNAL_PREVIEW_POLICY-v0.1'})
SLOT_POLICY_DIGEST = "10a885a493d6e1f6e6ffeb8ad1fdfd5fe673c37633233b44d97d55cd64e46188"

TEMPLATE_PREIMAGE: Mapping[str, Any] = MappingProxyType(
{'approval_status': 'APPROVED',
 'asset_delivery_mode': 'INLINE_ONLY',
 'client_redaction_policy_version': 'internal-preview-redact-v0.1',
 'required_disclosure_anchors': ['CURRENT_READ_BOUNDARY',
                                 'INTERNAL_PREVIEW_WITHHELD',
                                 'RS05_INTERNAL_ANCHOR_NOT_FORMAL_HISTORY',
                                 'FORMAL_S_LEG_NOT_ENABLED',
                                 'STALE_CHECK_UNKNOWN',
                                 'DRAGON_TIGER_NO_SUPPLY_PORT',
                                 'OPTIONAL_MODULES_NOT_SUPPLIED',
                                 'CROSS_LAYER_SYNTHESIS_NOT_PRODUCED',
                                 'STAGE2_STAGE3_HANDOVER_EDGES_AS_RECORDED'],
 'schema_version': 'M13-SCHEMA-v0.1',
 'supported_audience_view': 'INTERNAL_PREVIEW',
 'supported_report_type': 'POST_MARKET_REVIEW',
 'template_id': 'TPL_PMR_INTERNAL_PREVIEW_HTML',
 'template_version': 'v0.1'})
TEMPLATE_DIGEST = "0b0704225b7ecf2ce3ef5df17231f3244543e3329960250fd2df6a833471afa2"

POLICY_DIGEST = SLOT_POLICY_DIGEST
POLICY_PREIMAGE = SLOT_POLICY_PREIMAGE
