"""AlphaPilot 阶段3 M08 真 M12 读/写适配（C1 / C7-F12）。

核心边界（派单 7672618508、批复 7673494118 第 2-7 项）：

* 只按构造时绑定的显式 pinned refs + 期望 digest 经真实
  ``M12Service.read_pinned_asset`` 读取；不扫库、不挑 latest/current、
  不直连 5432/原始表、不使用内存替身或旧 fail-closed bridge。
* M06 25 字段、M07 19 字段按阻断登记 C 部更严口径确定性投影到
  ``core.contracts.m08`` 视图；行值、descriptor、payload digest/outer
  全交叉核等，枚举按 ``.value``，None 如实透传或拒识，
  ``has_internal_scope_conflict`` 缺失/非 exact bool 绝不默认 False。
  该字段的持久化损坏可能先被 M12 typed-JSON 解码/M07 DTO 不变式以
  FAILED 截下、根本到不了 RI3；按 Mira 预审裁定 7684013169，仅诊断
  精确点名该字段缺失/None/非 exact bool 的形状对齐为候选级 BLOCKED
  并保留原诊断，其他损坏/IO 仍 FAILED，不泛化吞错、不扩正常读口。
* 业务 BLOCKED/UNKNOWN/NOT_EVALUABLE 只要真 SAVED 且绑定完整，读状态
  仍为 COMPLETE 并交 M08 引擎准入裁定；适配层不改写状态、不重算
  effective market state、不放宽 C4。成功读零信息性诊断，载荷诊断
  原样保留在视图中。
* 写面把 ``MainlineAdjudicationBatchResult`` 原状态保存到真实 M12，
  字面、upstream、evidence、limitations 全按批复第 4 项；强制 pinned
  回读，``persisted_at`` 硬门不满足即 SAVE_FAILED。handover_edges
  首轮为空并明文披露，不宣称已核交接边。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m05 import (
    CONTRACT_VERSION_M05,
    DIGEST_SCHEMA_VERSION as M05_DIGEST_SCHEMA_VERSION,
    M05_ARTIFACT_KIND,
    ArtifactStatus,
    FixedCandidateSet,
    IdentityClassification,
    PublishEligibility,
    SaveStatus,
)
from core.contracts import m06 as m06_contracts
from core.contracts import m07 as m07_contracts
from core.contracts.m06 import (
    CONTRACT_VERSION_FROZEN as M06_CONTRACT_VERSION,
    DIGEST_SCHEMA_VERSION as M06_DIGEST_SCHEMA_VERSION,
    M06_ARTIFACT_KIND,
    CrossDayLogicTimeline,
    EvaluationWindow,
    IndustryLogicEvaluationResult,
    LegalResearchScopeRef,
    QualitativeBeliefOutput,
)
from core.contracts.m07 import (
    ARTIFACT_KIND_M07,
    CONTRACT_VERSION_FROZEN as M07_CONTRACT_VERSION,
    DIGEST_SCHEMA_VERSION as M07_DIGEST_SCHEMA_VERSION,
    CredibilityDiagnostics,
    LocalRepresentativeDiagnostics,
    MarketRecognitionResult,
)
from core.contracts.m08 import (
    CONTRACT_VERSION_M08,
    DIGEST_SCHEMA_VERSION as M08_DIGEST_SCHEMA_VERSION,
    M08_ARTIFACT_KIND,
    M08_PRODUCER_MODULE,
    READ_SEMANTICS_PHASE1A,
    RULE_VERSION_DEFAULT,
    AdjudicationHandoverReceipt,
    CandidateEvalBinding,
    CounterEvidenceSufficiency,
    EffectiveMarketState,
    LineClassification,
    LogicLevel,
    LogicState,
    M06LogicResultView,
    M07MarketResultView,
    MainlineAdjudicationBatchResult,
    PinnedM05ReadResult,
    PinnedM06ReadResult,
    PinnedM07ReadResult,
    ScopeCoverageState,
)
from core.contracts.m12 import (
    M12_MISSING_REQUIRED_AUTH_META,
    M12_STORE_IO_OR_TX_FAILED,
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    OperationChannel,
    PinnedAssetReadRequest,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from engines.decision_engine.m08_mainline_adjudication import (
    compute_content_digest as m08_digest,
    is_forbidden_implicit_version,
)
from engines.theme_engine.m05_hotspot_discovery import (
    compute_content_digest as m05_digest,
)
from engines.theme_engine.m06_industry_logic import (
    compute_content_digest as m06_digest,
)
from engines.theme_engine.m07_market_recognition import (
    compute_content_digest as m07_digest,
)

PURPOSE = "E2E_STAGE3_20261203_INTERNAL"
SCHEMA = "e2e_20261203_internal"
TRADE_DATE = date(2026, 12, 3)
# 全链同一 cutoff 字面；不要从运行时间派生，也不要换算后丢失 +08:00 形。
CUTOFF_AT = datetime(2026, 12, 3, 23, 59, 59,
                     tzinfo=timezone(timedelta(hours=8)))

M08_TARGET_SCOPE_KEY = "MARKET_WIDE"
M08_SUBJECT_REF = "market:m08_mainline_establishment_adjudication"
M05_SUBJECT_REF = "market:m05_fixed_candidate_set"

READ_MISMATCH_CODE = "STAGE3_M08_PINNED_READ_MISMATCH"
READ_FAILED_CODE = "STAGE3_M08_PINNED_READ_FAILED"
SAVE_BINDING_CODE = "STAGE3_M08_SAVE_BINDING_MISMATCH"
READBACK_MISMATCH_CODE = "STAGE3_M08_READBACK_MISMATCH"
SAVE_EXCEPTION_CODE = "STAGE3_M08_SAVE_EXCEPTION"
M12_VERSION_CONFLICT_CODE = "M12_VERSION_CONFLICT"

# Mira 预审裁定 7684013169 的窄形状：M12 读口对 M07 冲突字段损坏的
# 实际诊断字面（2026-12-14 临时库探针实测），逐字相等才对齐 BLOCKED。
# 缺失形是 typed-JSON 字段集不符（只缺该字段、零多余）；None/非 exact
# bool 形是 M07 DTO 不变式拒识。任何其他字段、其他消息、附加诊断或
# IO 故障都不命中，仍按 M12 原状态 FAILED 传播。
_M07_CONFLICT_CORRUPTION_MESSAGES = frozenset({
    "记录损坏: corrupted M12 typed JSON record: "
    "MarketRecognitionResult field set mismatch: "
    "missing=['has_internal_scope_conflict'] extra=[]",
    "记录损坏: corrupted M12 typed JSON record: "
    "MarketRecognitionResult rejected stored fields: ValueError: "
    "Stage B result must have exact bool has_internal_scope_conflict",
})
M08_VERSION_CONFLICT_CODE = "M08_ADJUDICATION_VERSION_CONFLICT"

# 批复第 4 项固定七项；保存时确定性排序去重，run/时间永不入字面。
M08_LIMITATIONS = tuple(sorted({
    "CURRENT_READ_NOT_PIT",
    "FORMAL_S_LEG_NOT_ENABLED",
    "HANDOVER_EDGES_NOT_ISSUED_STAGE3",
    "C4_CREDIBLE_UNKNOWN_PROTOCOL_STAGE3",
    "REVIEW_QUEUE_PROPOSAL_NOT_FORMAL_EFFECT",
    "STALE_MARKING_UNRULED",
    "RETENTION_UNRULED",
}))

_DIGEST_RE = re.compile(r"[0-9a-f]{64}\Z")
_MODULE_KIND = {
    "M05": M05_ARTIFACT_KIND,
    "M06": M06_ARTIFACT_KIND,
    "M07": ARTIFACT_KIND_M07,
}


def _non_blank(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _aware(value: object) -> bool:
    return (isinstance(value, datetime) and value.tzinfo is not None
            and value.utcoffset() is not None)


def _aware_utc(value: object) -> bool:
    return _aware(value) and value.utcoffset() == timedelta(0)  # type: ignore[union-attr]


def _diag(code: str, message: str, *, field: str | None = None,
          key: tuple[object, ...] | None = None) -> Diagnostic:
    return Diagnostic(code=code, message=message, field=field, key=key)


@dataclass(frozen=True)
class BoundPinnedAsset:
    """一件装配绑定资产：显式 ref + 读前已固定的期望 digest。"""

    pinned_version_ref: str
    expected_content_digest: str

    def __post_init__(self) -> None:
        if not _non_blank(self.pinned_version_ref) \
                or is_forbidden_implicit_version(self.pinned_version_ref):
            raise ValueError(
                f"pinned_version_ref 必须显式非空: {self.pinned_version_ref!r}")
        if not isinstance(self.expected_content_digest, str) \
                or _DIGEST_RE.fullmatch(self.expected_content_digest) is None:
            raise ValueError(
                "expected_content_digest 必须为 64 位小写十六进制: "
                f"{self.expected_content_digest!r}")


@dataclass(frozen=True)
class CandidateInputBinding:
    """逐代表根的 M06/M07 绑定；None 表示本次请求确实未供应该 ref。"""

    representative_root_id: str
    m06: BoundPinnedAsset | None = None
    m07: BoundPinnedAsset | None = None

    def __post_init__(self) -> None:
        if not _non_blank(self.representative_root_id):
            raise ValueError("representative_root_id 必须非空")
        for name, bound in (("m06", self.m06), ("m07", self.m07)):
            if bound is not None and type(bound) is not BoundPinnedAsset:
                raise ValueError(f"{name} 必须为 BoundPinnedAsset 或 None")


@dataclass(frozen=True)
class Stage3InputBindings:
    """一次运行的不可变输入清单。

    ``candidates`` 只应含本次 targets 对齐的 eligible 候选绑定（正式
    装配根负责与真读 M05 候选集严格核等）；LIVE_EXISTING 不伪造上游。
    """

    m05: BoundPinnedAsset
    candidates: tuple[CandidateInputBinding, ...] = ()

    def __post_init__(self) -> None:
        if type(self.m05) is not BoundPinnedAsset:
            raise ValueError("m05 必须为 BoundPinnedAsset")
        if type(self.candidates) is not tuple or any(
                type(c) is not CandidateInputBinding for c in self.candidates):
            raise ValueError("candidates 必须为 CandidateInputBinding tuple")
        reps = [c.representative_root_id for c in self.candidates]
        if len(reps) != len(set(reps)):
            raise ValueError(f"候选绑定代表根重复: {sorted(r for r in set(reps) if reps.count(r) > 1)}")
        refs = [self.m05.pinned_version_ref]
        for c in self.candidates:
            refs.extend(b.pinned_version_ref for b in (c.m06, c.m07) if b)
        if len(refs) != len(set(refs)):
            raise ValueError("绑定 pinned refs 全局重复")

    def candidate_eval_bindings(self) -> tuple[CandidateEvalBinding, ...]:
        return tuple(CandidateEvalBinding(
            representative_root_id=c.representative_root_id,
            m06_pinned_version_ref=c.m06.pinned_version_ref if c.m06 else None,
            m07_pinned_version_ref=c.m07.pinned_version_ref if c.m07 else None,
        ) for c in self.candidates)

    def bound_inputs(self) -> tuple[tuple[str, str | None, BoundPinnedAsset], ...]:
        """(module, rep, bound) 全集：M05 + bindings 非 None 的 M06/M07。"""
        out: list[tuple[str, str | None, BoundPinnedAsset]] = [
            ("M05", None, self.m05)]
        for c in self.candidates:
            if c.m06 is not None:
                out.append(("M06", c.representative_root_id, c.m06))
            if c.m07 is not None:
                out.append(("M07", c.representative_root_id, c.m07))
        return tuple(out)

    def upstream_pinned_refs(self) -> tuple[str, ...]:
        return tuple(sorted({b.pinned_version_ref
                             for _, _, b in self.bound_inputs()}))


def make_m08_context(*, run_id: str, correlation_id: str | None = None,
                     trade_date: date = TRADE_DATE,
                     cutoff_at: datetime = CUTOFF_AT,
                     purpose: str = PURPOSE) -> ExecutionContext:
    """M08 最小主体：只 RW、只自身 kind、只读 CORE_AUTHORITATIVE。

    读与写共用同一 context；不冒充 M05/M06/M07，plan/正式历史/E1/
    AP-R50/coexisting NE observe 权限全保持默认关闭。
    """
    if not _non_blank(run_id) or not _non_blank(purpose):
        raise ValueError("run_id/purpose 必须非空")
    if not _aware(cutoff_at):
        raise ValueError("cutoff_at 必须 timezone-aware")
    principal = VerifiedCallerPrincipal(
        principal_id=M08_PRODUCER_MODULE,
        caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode_bound=ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({WritePortKind.RW}),
        allowed_producer_modules=frozenset({M08_PRODUCER_MODULE}),
        allowed_artifact_kinds_by_module={
            M08_PRODUCER_MODULE: frozenset({M08_ARTIFACT_KIND})},
        allowed_read_asset_categories=frozenset(
            {AssetCategory.CORE_AUTHORITATIVE}))
    return ExecutionContext(
        run_id=run_id, correlation_id=correlation_id or run_id,
        verified_caller_principal=principal, caller_id=M08_PRODUCER_MODULE,
        caller_kind=CallerKind.CORE_PRODUCER,
        execution_mode=ExecutionMode.PRODUCTION_LOCAL,
        trade_date=trade_date, cutoff_at=cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A, purpose=purpose)


def _check_context(context: ExecutionContext) -> None:
    p = context.verified_caller_principal
    if p is None or p.principal_id != M08_PRODUCER_MODULE \
            or context.caller_id != M08_PRODUCER_MODULE:
        raise ValueError("M08 适配器只接受 principal_id=M08 的绑定 context")
    if context.read_semantics != READ_SEMANTICS_PHASE1A or not _aware(context.cutoff_at):
        raise ValueError("context 必须 CURRENT_READ 且 cutoff aware")


class _Problems:
    def __init__(self) -> None:
        self.items: list[str] = []

    def check(self, name: str, actual: Any, expected: Any) -> None:
        if actual != expected:
            self.items.append(f"{name}: {actual!r} != {expected!r}")

    def require(self, condition: bool, message: str) -> None:
        if not condition:
            self.items.append(message)

    def __bool__(self) -> bool:
        return bool(self.items)


def _str_tuple(value: Any, name: str, problems: _Problems) -> tuple[str, ...]:
    if type(value) is not tuple or any(type(v) is not str for v in value):
        problems.items.append(f"{name} 必须为 str tuple")
        return ()
    return value


def _diagnostic_tuple(value: Any, name: str,
                      problems: _Problems) -> tuple[Diagnostic, ...]:
    if type(value) is not tuple or any(type(v) is not Diagnostic for v in value):
        problems.items.append(f"{name} 必须为 Diagnostic tuple")
        return ()
    return value


def _convert_enum(value: Any, *, source_type: type[Enum],
                  target_type: type[Enum], name: str, problems: _Problems,
                  allow_none: bool) -> Any:
    if value is None:
        if not allow_none:
            problems.items.append(f"{name} 不得为 None")
        return None
    if type(value) is not source_type:
        problems.items.append(
            f"{name} 必须为 {source_type.__name__}，实得 {type(value).__name__}")
        return None
    try:
        return target_type(value.value)
    except ValueError:
        problems.items.append(f"{name} 未知枚举 value: {value.value!r}")
        return None


def _enum_literal(value: Any, *, source_type: type[Enum], name: str,
                  problems: _Problems) -> str:
    if type(value) is not source_type or not isinstance(value.value, str):
        problems.items.append(f"{name} 必须为 {source_type.__name__}")
        return ""
    return value.value


class M12M08ReadAdapter:
    """M08 ``M12AdjudicationAssetReadPort`` 真实现。

    每件绑定资产真读一次并缓存本实例内已核结果（装配预检与引擎消费
    同一次真读）；新运行/新探针必须新建适配器。绑定集外 ref（包括
    库中旧版 M07）直接 BLOCKED，绝不回源挑版。
    """

    def __init__(self, service: Any, *, context: ExecutionContext,
                 bindings: Stage3InputBindings) -> None:
        _check_context(context)
        self._service = service
        self._context = context
        self._bindings = bindings
        self._m06_by_ref = {c.m06.pinned_version_ref: c for c in bindings.candidates
                            if c.m06 is not None}
        self._m07_by_ref = {c.m07.pinned_version_ref: c for c in bindings.candidates
                            if c.m07 is not None}
        self._cache: dict[tuple[str, str], Any] = {}
        # 只登记 descriptor/payload/digest/归属全核过的资产；写面
        # evidence.source_quality 只许取这里的已核 artifact_status。
        self._verified_status: dict[str, ArtifactStatus] = {}
        self._verified_descriptors: dict[str, Any] = {}
        # 仅登记冲突字段窄形状 BLOCKED 的绑定 M07（ref -> M12 原诊断）。
        # 这不是已核 artifact_status：M12 对损坏行不暴露 descriptor/行
        # 状态，写面只能如实记已核读结论 BLOCKED，绝不冒充行状态。
        self._conflict_blocked: dict[str, tuple[Diagnostic, ...]] = {}

    @property
    def context(self) -> ExecutionContext:
        return self._context

    @property
    def bindings(self) -> Stage3InputBindings:
        return self._bindings

    @property
    def verified_artifact_statuses(self) -> Mapping[str, ArtifactStatus]:
        return dict(self._verified_status)

    @property
    def verified_descriptors(self) -> Mapping[str, Any]:
        return dict(self._verified_descriptors)

    @property
    def conflict_blocked_inputs(self) -> Mapping[str, tuple[Diagnostic, ...]]:
        return dict(self._conflict_blocked)

    @staticmethod
    def _m07_conflict_blocked_diagnostics(
            result: Any) -> tuple[Diagnostic, ...] | None:
        """冲突字段窄形状判定；不命中回 None，调用方保持原状态。

        只认单条诊断、零 descriptor/payload 的两类实测形状：typed-JSON
        解码/M07 DTO 截下的 FAILED 损坏形（消息逐字相等），以及行能
        解码时 M12 RI3 的缺必备权威字段 BLOCKED 形（字段与消息精确）。
        """
        diagnostics = tuple(result.diagnostics or ())
        if len(diagnostics) != 1 or result.descriptor is not None \
                or result.payload_view is not None:
            return None
        diag = diagnostics[0]
        if result.read_status is ArtifactStatus.FAILED \
                and diag.code == M12_STORE_IO_OR_TX_FAILED \
                and diag.message in _M07_CONFLICT_CORRUPTION_MESSAGES:
            return diagnostics
        if result.read_status is ArtifactStatus.BLOCKED \
                and diag.code == M12_MISSING_REQUIRED_AUTH_META \
                and diag.field == "has_internal_scope_conflict" \
                and diag.message == "缺必备权威字段 has_internal_scope_conflict":
            return diagnostics
        return None

    # -- 共同真读门 -----------------------------------------------------
    def _service_read(self, module: str, ref: str) -> tuple[Any, Diagnostic | None]:
        try:
            return self._service.read_pinned_asset(PinnedAssetReadRequest(
                context=self._context,
                operation_channel=OperationChannel.READ_PINNED,
                pinned_version_ref=ref,
                expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
                expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                expected_producer_module=module,
                expected_artifact_kind=_MODULE_KIND[module])), None
        except Exception as exc:  # 真读异常如实 FAILED，不吞、不造载荷
            return None, _diag(
                READ_FAILED_CODE,
                f"M12 read_pinned_asset 异常: {type(exc).__name__}: {exc}",
                field=module, key=(ref,))

    def _common(self, result: Any, *, module: str, bound: BoundPinnedAsset,
                payload_type: type, digest_fn: Any) -> _Problems:
        """行/descriptor/payload/期望 digest 全交叉；业务状态不在此裁定。"""
        problems = _Problems()
        ref = bound.pinned_version_ref
        d, p = result.descriptor, result.payload_view
        problems.check("read_status", result.read_status, ArtifactStatus.COMPLETE)
        problems.check("row.save_status", result.save_status, SaveStatus.SAVED)
        problems.check("row.pinned_version_ref", result.pinned_version_ref, ref)
        if d is None or type(p) is not payload_type:
            problems.items.append(
                f"descriptor/payload 精确类型不符: descriptor={d is not None} "
                f"payload={type(p).__name__}")
            return problems
        if result.diagnostics:
            problems.items.append("M12 COMPLETE 读带非空诊断，拒绝静默吞弃")
        problems.check("descriptor.asset_category", d.asset_category,
                       AssetCategory.CORE_AUTHORITATIVE)
        problems.check("descriptor.authority_class", d.authority_class,
                       AuthorityClass.CORE_AUTHORITATIVE_RESEARCH)
        problems.check("descriptor.write_port", d.write_port, WritePortKind.RW)
        problems.check("descriptor.producer_module", d.producer_module, module)
        problems.check("descriptor.artifact_kind", d.artifact_kind,
                       _MODULE_KIND[module])
        problems.check("descriptor.pinned_version_ref", d.pinned_version_ref, ref)
        problems.check("descriptor.trade_date", d.trade_date,
                       self._context.trade_date)
        problems.check("payload.trade_date", p.trade_date, self._context.trade_date)
        problems.require(type(p.trade_date) is date, "payload.trade_date 必须为 date")
        problems.require(_aware(d.cutoff_at), "descriptor.cutoff_at 必须 aware")
        problems.require(_aware(p.cutoff_at), "payload.cutoff_at 必须 aware")
        if _aware(d.cutoff_at) and _aware(p.cutoff_at):
            problems.check("cutoff_at descriptor/payload", d.cutoff_at, p.cutoff_at)
        problems.check("descriptor.read_semantics", d.read_semantics,
                       READ_SEMANTICS_PHASE1A)
        problems.check("payload.read_semantics", p.read_semantics,
                       READ_SEMANTICS_PHASE1A)
        # 状态三面全交叉：行值是视图真源，descriptor/payload 只作核对。
        problems.check("artifact_status row/descriptor", result.artifact_status,
                       d.artifact_status)
        problems.check("artifact_status row/payload", result.artifact_status,
                       p.artifact_status)
        problems.check("publish row/descriptor_digest", result.publish_eligibility,
                       d.digest_publish_eligibility)
        problems.check("publish row/payload_digest", result.publish_eligibility,
                       p.digest_publish_eligibility)
        problems.check("publish row/payload_outer", result.publish_eligibility,
                       p.publish_eligibility)
        problems.require(result.publish_eligibility is not PublishEligibility.NOT_PUBLISHED,
                         "已保存资产 publish 不得为 NOT_PUBLISHED")
        problems.check("descriptor.plan_id", d.plan_id, None)
        problems.check("descriptor.plan_version", d.plan_version, None)
        problems.check("descriptor.scope_tag", d.scope_tag, None)
        problems.require(_aware(d.persisted_at), "descriptor.persisted_at 必须 aware")
        problems.check("content_digest descriptor/expected", d.content_digest,
                       bound.expected_content_digest)
        problems.check("content_digest payload/expected", p.content_digest,
                       bound.expected_content_digest)
        try:
            recomputed = digest_fn(p)
        except Exception as exc:
            problems.items.append(
                f"源模块摘要重算异常: {type(exc).__name__}: {exc}")
        else:
            problems.check("content_digest recomputed/expected", recomputed,
                           bound.expected_content_digest)
        return problems

    def _blocked_diagnostics(self, result: Any, *, module: str, ref: str,
                             problems: _Problems) -> tuple[Diagnostic, ...]:
        original = tuple(result.diagnostics or ()) if result is not None else ()
        return (*original, _diag(READ_MISMATCH_CODE, "; ".join(problems.items),
                                 field=module, key=(ref,)))

    @staticmethod
    def _read_failure_status(result: Any) -> ArtifactStatus:
        return (ArtifactStatus.FAILED
                if result is not None and result.read_status is ArtifactStatus.FAILED
                else ArtifactStatus.BLOCKED)

    def _mark_verified(self, result: Any) -> None:
        self._verified_status[result.pinned_version_ref] = result.artifact_status
        self._verified_descriptors[result.pinned_version_ref] = result.descriptor

    def _purpose_problem(self, purpose: str) -> _Problems:
        problems = _Problems()
        problems.check("purpose", purpose, self._context.purpose)
        return problems

    # -- M05 ------------------------------------------------------------
    def read_pinned_m05_candidate_set(
            self, *, pinned_version_ref: str,
            purpose: str) -> PinnedM05ReadResult:
        bound = self._bindings.m05
        problems = self._purpose_problem(purpose)
        problems.check("bound m05 ref", pinned_version_ref, bound.pinned_version_ref)
        if problems:
            return PinnedM05ReadResult(
                ArtifactStatus.BLOCKED, SaveStatus.NOT_ATTEMPTED, None, None,
                (_diag(READ_MISMATCH_CODE, "; ".join(problems.items),
                       field="M05", key=(str(pinned_version_ref),)),))
        key = ("M05", bound.pinned_version_ref)
        if key in self._cache:
            return self._cache[key]
        result, failure = self._service_read("M05", bound.pinned_version_ref)
        if failure is not None:
            out = PinnedM05ReadResult(ArtifactStatus.FAILED,
                                      SaveStatus.NOT_ATTEMPTED, None, None,
                                      (failure,))
            self._cache[key] = out
            return out
        problems = self._common(result, module="M05", bound=bound,
                                payload_type=FixedCandidateSet,
                                digest_fn=m05_digest)
        d, p = result.descriptor, result.payload_view
        if d is not None and type(p) is FixedCandidateSet:
            problems.check("descriptor.contract_version", d.contract_version,
                           CONTRACT_VERSION_M05)
            problems.check("descriptor.rule_version", d.rule_version, p.rule_version)
            problems.check("descriptor.digest_schema_version",
                           d.digest_schema_version, M05_DIGEST_SCHEMA_VERSION)
            problems.check("payload.digest_schema_version",
                           p.digest_schema_version, M05_DIGEST_SCHEMA_VERSION)
            problems.check("descriptor.natural_version_key",
                           d.natural_version_key, p.candidate_set_version)
            problems.check("descriptor.target_scope_key", d.target_scope_key,
                           "MARKET_WIDE")
            problems.check("descriptor.subject_ref", d.subject_ref, M05_SUBJECT_REF)
            problems.check("descriptor.scope_version", d.scope_version, None)
            problems.check("descriptor.parent_version_ref", d.parent_version_ref,
                           p.parent_candidate_set_version)
            problems.require(_non_blank(p.candidate_set_version),
                             "candidate_set_version 必须非空")
            problems.require(type(p.candidates) is tuple,
                             "candidates 必须为 tuple")
            _diagnostic_tuple(p.diagnostics, "payload.diagnostics", problems)
        if problems:
            out = PinnedM05ReadResult(
                self._read_failure_status(result),
                result.save_status if isinstance(result.save_status, SaveStatus)
                else SaveStatus.NOT_ATTEMPTED,
                None, None,
                self._blocked_diagnostics(result, module="M05",
                                          ref=bound.pinned_version_ref,
                                          problems=problems))
        else:
            self._mark_verified(result)
            # 成功读零信息性诊断；M05 载荷诊断在 candidate_set 内原样。
            out = PinnedM05ReadResult(ArtifactStatus.COMPLETE, result.save_status,
                                      result.pinned_version_ref, p, ())
        self._cache[key] = out
        return out

    # -- M06：25 字段 ----------------------------------------------------
    def read_pinned_m06_logic_result(
            self, *, pinned_version_ref: str,
            purpose: str) -> PinnedM06ReadResult:
        candidate = self._m06_by_ref.get(pinned_version_ref)
        problems = self._purpose_problem(purpose)
        if candidate is None:
            problems.items.append("ref 不在绑定 M06 正式集（旧版/研究/集外一律拒识）")
        if problems:
            return PinnedM06ReadResult(
                ArtifactStatus.BLOCKED, None,
                (_diag(READ_MISMATCH_CODE, "; ".join(problems.items),
                       field="M06", key=(str(pinned_version_ref),)),))
        assert candidate is not None and candidate.m06 is not None
        bound, rep = candidate.m06, candidate.representative_root_id
        key = ("M06", bound.pinned_version_ref)
        if key in self._cache:
            return self._cache[key]
        result, failure = self._service_read("M06", bound.pinned_version_ref)
        if failure is not None:
            out = PinnedM06ReadResult(ArtifactStatus.FAILED, None, (failure,))
            self._cache[key] = out
            return out
        problems = self._common(result, module="M06", bound=bound,
                                payload_type=IndustryLogicEvaluationResult,
                                digest_fn=m06_digest)
        d, p = result.descriptor, result.payload_view
        view = None
        if d is not None and type(p) is IndustryLogicEvaluationResult:
            problems.check("payload.artifact_kind", p.artifact_kind,
                           M06_ARTIFACT_KIND)
            problems.check("descriptor.contract_version", d.contract_version,
                           M06_CONTRACT_VERSION)
            problems.check("payload.contract_version", p.contract_version,
                           M06_CONTRACT_VERSION)
            problems.check("descriptor.rule_version", d.rule_version,
                           p.m_leg_rule_version)
            problems.check("descriptor.digest_schema_version",
                           d.digest_schema_version, M06_DIGEST_SCHEMA_VERSION)
            problems.check("payload.digest_schema_version",
                           p.digest_schema_version, M06_DIGEST_SCHEMA_VERSION)
            problems.check("descriptor.natural_version_key",
                           d.natural_version_key, p.evaluation_version)
            problems.check("descriptor.target_scope_key", d.target_scope_key, rep)
            scope = p.scope_ref
            if type(scope) is not LegalResearchScopeRef:
                problems.items.append("scope_ref 精确类型不符")
            else:
                problems.check("descriptor.scope_version", d.scope_version,
                               scope.scope_version)
                problems.check("scope_ref.representative_root_id",
                               scope.representative_root_id, rep)
                problems.check("scope_ref.m05_pinned_version_ref",
                               scope.m05_pinned_version_ref,
                               self._bindings.m05.pinned_version_ref)
            if not problems:
                self._mark_verified(result)
            view = self._project_m06(result, problems)
        if problems or view is None:
            if not problems:
                problems.items.append("M06 投影失败")
            out = PinnedM06ReadResult(
                self._read_failure_status(result), None,
                self._blocked_diagnostics(result, module="M06",
                                          ref=bound.pinned_version_ref,
                                          problems=problems))
        else:
            out = PinnedM06ReadResult(ArtifactStatus.COMPLETE, view, ())
        self._cache[key] = out
        return out

    def _project_m06(self, result: Any,
                     problems: _Problems) -> M06LogicResultView | None:
        p = result.payload_view
        scope, window, belief = p.scope_ref, p.evaluation_window, p.qualitative_belief
        if type(scope) is not LegalResearchScopeRef:
            return None
        if type(window) is not EvaluationWindow or type(window.end_date) is not date:
            problems.items.append("evaluation_window.end_date 形状不符")
            return None
        if type(belief) is not QualitativeBeliefOutput:
            problems.items.append("qualitative_belief 精确类型不符")
            return None
        timeline_ref = None
        if p.timeline is not None:
            if type(p.timeline) is not CrossDayLogicTimeline \
                    or not _non_blank(p.timeline.timeline_ref):
                problems.items.append("timeline/timeline_ref 形状不符")
            else:
                timeline_ref = p.timeline.timeline_ref
        if scope.m05_identity_classification is not None and type(
                scope.m05_identity_classification) is not IdentityClassification:
            problems.items.append("m05_identity_classification 精确类型不符")
        for name, value in (("m05_candidate_set_version",
                             scope.m05_candidate_set_version),
                            ("mainline_id", scope.mainline_id),
                            ("logic_type", p.logic_type)):
            if value is not None and type(value) is not str:
                problems.items.append(f"{name} 必须为 str 或 None")
        view = M06LogicResultView(
            pinned_version_ref=result.pinned_version_ref,
            save_status=result.save_status,
            publish_eligibility=result.publish_eligibility,
            artifact_status=result.artifact_status,
            trade_date=p.trade_date,
            cutoff_at=p.cutoff_at,
            evaluation_window_end_date=window.end_date,
            read_semantics=p.read_semantics,
            scope_source_type=_enum_literal(
                scope.scope_source_type,
                source_type=m06_contracts.ScopeSourceType,
                name="scope_source_type", problems=problems),
            # None 原样交引擎绑定校验；不从 descriptor.scope_version 回填。
            m05_candidate_set_version=scope.m05_candidate_set_version,
            representative_root_id=scope.representative_root_id,
            member_root_ids=_str_tuple(scope.member_root_ids,
                                       "member_root_ids", problems),
            m05_identity_classification=scope.m05_identity_classification,
            mainline_id=scope.mainline_id,
            logic_state=_convert_enum(
                p.logic_state, source_type=m06_contracts.LogicState,
                target_type=LogicState, name="logic_state",
                problems=problems, allow_none=True),
            logic_level=_convert_enum(
                p.logic_level, source_type=m06_contracts.LogicLevel,
                target_type=LogicLevel, name="logic_level",
                problems=problems, allow_none=True),
            line_classification=_convert_enum(
                p.line_classification,
                source_type=m06_contracts.LineClassification,
                target_type=LineClassification, name="line_classification",
                problems=problems, allow_none=True),
            logic_type=p.logic_type,
            supporting_evidence_refs=_str_tuple(
                p.supporting_evidence_refs, "supporting_evidence_refs", problems),
            counter_evidence_refs=_str_tuple(
                p.counter_evidence_refs, "counter_evidence_refs", problems),
            counter_evidence_sufficiency=_convert_enum(
                p.counter_evidence_sufficiency,
                source_type=m06_contracts.CounterEvidenceSufficiency,
                target_type=CounterEvidenceSufficiency,
                name="counter_evidence_sufficiency", problems=problems,
                allow_none=True),
            timeline_ref=timeline_ref,
            belief_layer_qualitative_refs=_str_tuple(
                belief.belief_layer_qualitative_refs,
                "belief_layer_qualitative_refs", problems),
            # 不从 descriptor upstream 反推。
            m04_pinned_refs=_str_tuple(p.m04_pinned_refs, "m04_pinned_refs",
                                       problems),
            diagnostics=_diagnostic_tuple(p.diagnostics, "diagnostics", problems),
        )
        return None if problems else view

    # -- M07：19 字段 ----------------------------------------------------
    def read_pinned_m07_market_result(
            self, *, pinned_version_ref: str,
            purpose: str) -> PinnedM07ReadResult:
        candidate = self._m07_by_ref.get(pinned_version_ref)
        problems = self._purpose_problem(purpose)
        if candidate is None:
            problems.items.append("ref 不在绑定 M07 最终集（旧版/集外一律拒识）")
        if problems:
            return PinnedM07ReadResult(
                ArtifactStatus.BLOCKED, None,
                (_diag(READ_MISMATCH_CODE, "; ".join(problems.items),
                       field="M07", key=(str(pinned_version_ref),)),))
        assert candidate is not None and candidate.m07 is not None
        bound, rep = candidate.m07, candidate.representative_root_id
        key = ("M07", bound.pinned_version_ref)
        if key in self._cache:
            return self._cache[key]
        result, failure = self._service_read("M07", bound.pinned_version_ref)
        if failure is not None:
            out = PinnedM07ReadResult(ArtifactStatus.FAILED, None, (failure,))
            self._cache[key] = out
            return out
        # 冲突字段损坏窄对齐（Mira 7684013169）：typed-JSON/DTO 先截下
        # 的 FAILED 形与 RI3 形都只认精确诊断，保留 M12 原诊断、不造
        # payload、不默认 False；候选由引擎隔离为 ROW_12，健康候选与
        # 整批不误升 FAILED。其他损坏继续走 _common 原状态传播。
        conflict_blocked = self._m07_conflict_blocked_diagnostics(result)
        if conflict_blocked is not None:
            self._conflict_blocked[bound.pinned_version_ref] = conflict_blocked
            out = PinnedM07ReadResult(
                ArtifactStatus.BLOCKED, None, conflict_blocked)
            self._cache[key] = out
            return out
        problems = self._common(result, module="M07", bound=bound,
                                payload_type=MarketRecognitionResult,
                                digest_fn=m07_digest)
        d, p = result.descriptor, result.payload_view
        view = None
        if d is not None and type(p) is MarketRecognitionResult:
            problems.check("payload.artifact_kind", p.artifact_kind,
                           ARTIFACT_KIND_M07)
            problems.check("descriptor.contract_version", d.contract_version,
                           M07_CONTRACT_VERSION)
            problems.check("payload.contract_version", p.contract_version,
                           M07_CONTRACT_VERSION)
            problems.check("descriptor.rule_version", d.rule_version, p.rule_version)
            problems.check("descriptor.digest_schema_version",
                           d.digest_schema_version, M07_DIGEST_SCHEMA_VERSION)
            problems.check("payload.digest_schema_version",
                           p.digest_schema_version, M07_DIGEST_SCHEMA_VERSION)
            problems.check("descriptor.natural_version_key",
                           d.natural_version_key, p.study_version)
            problems.check("descriptor.target_scope_key", d.target_scope_key, rep)
            problems.check("descriptor.subject_ref", d.subject_ref, f"root:{rep}")
            problems.check("descriptor.scope_version", d.scope_version,
                           p.scope_version)
            problems.check("payload.representative_root_id",
                           p.representative_root_id, rep)
            if not problems:
                self._mark_verified(result)
            view = self._project_m07(result, problems)
        if problems or view is None:
            if not problems:
                problems.items.append("M07 投影失败")
            out = PinnedM07ReadResult(
                self._read_failure_status(result), None,
                self._blocked_diagnostics(result, module="M07",
                                          ref=bound.pinned_version_ref,
                                          problems=problems))
        else:
            out = PinnedM07ReadResult(ArtifactStatus.COMPLETE, view, ())
        self._cache[key] = out
        return out

    def _project_m07(self, result: Any,
                     problems: _Problems) -> M07MarketResultView | None:
        p = result.payload_view
        if not _non_blank(p.representative_root_id):
            problems.items.append("representative_root_id None/空白，不构造伪视图")
        if not _non_blank(p.scope_version):
            problems.items.append("scope_version 空白")
        if type(p.has_internal_scope_conflict) is not bool:
            problems.items.append(
                "has_internal_scope_conflict None/非 exact bool，绝不默认 False")
        credibility = p.credibility_diagnostics
        if type(credibility) is not CredibilityDiagnostics:
            problems.items.append("credibility_diagnostics 精确类型不符")
            return None
        local_refs: tuple[str, ...] = ()
        if p.local_representative_diagnostics is not None:
            if type(p.local_representative_diagnostics) \
                    is not LocalRepresentativeDiagnostics:
                problems.items.append("local_representative_diagnostics 精确类型不符")
            else:
                local_refs = _str_tuple(
                    p.local_representative_diagnostics.diagnostic_refs,
                    "local_representative_diagnostic_refs", problems)
        for name, value in (("evidence_bundle_ref", p.evidence_bundle_ref),
                            ("belief_proxy_reference_view_ref",
                             p.belief_proxy_reference_view_ref)):
            if value is not None and type(value) is not str:
                problems.items.append(f"{name} 必须为 str 或 None")
        coverage = _convert_enum(
            p.scope_coverage_state,
            source_type=m07_contracts.ScopeCoverageState,
            target_type=ScopeCoverageState, name="scope_coverage_state",
            problems=problems, allow_none=False)
        effective = _convert_enum(
            p.effective_market_state,
            source_type=m07_contracts.EffectiveMarketState,
            target_type=EffectiveMarketState, name="effective_market_state",
            problems=problems, allow_none=False)
        if problems:
            return None
        return M07MarketResultView(
            pinned_version_ref=result.pinned_version_ref,
            save_status=result.save_status,
            publish_eligibility=result.publish_eligibility,
            artifact_status=result.artifact_status,
            trade_date=p.trade_date,
            cutoff_at=p.cutoff_at,
            read_semantics=p.read_semantics,
            scope_source_kind=_enum_literal(
                p.scope_source_kind, source_type=m07_contracts.ScopeSourceKind,
                name="scope_source_kind", problems=problems),
            scope_version=p.scope_version,
            representative_root_id=p.representative_root_id,
            member_root_ids=_str_tuple(p.member_root_ids, "member_root_ids",
                                       problems),
            scope_coverage_state=coverage,
            # 只取载荷 effective；B2 局部档位/lo-hi/ratio 永不进视图重算。
            effective_market_state=effective,
            has_internal_scope_conflict=p.has_internal_scope_conflict,
            credibility_diagnostic_refs=_str_tuple(
                credibility.diagnostic_refs, "credibility_diagnostic_refs",
                problems),
            evidence_bundle_ref=p.evidence_bundle_ref,
            belief_proxy_reference_view_ref=p.belief_proxy_reference_view_ref,
            local_representative_diagnostic_refs=local_refs,
            diagnostics=_diagnostic_tuple(p.diagnostics, "diagnostics", problems),
        ) if not problems else None

    def verify_all_bound_inputs(self) -> tuple[Diagnostic, ...]:
        """补齐引擎短路未读的绑定输入核验；回全部失败诊断（不造状态）。"""
        failures: list[Diagnostic] = []
        m05 = self.read_pinned_m05_candidate_set(
            pinned_version_ref=self._bindings.m05.pinned_version_ref,
            purpose=self._context.purpose)
        if m05.read_status is not ArtifactStatus.COMPLETE:
            failures.extend(m05.diagnostics)
        for c in self._bindings.candidates:
            if c.m06 is not None:
                r6 = self.read_pinned_m06_logic_result(
                    pinned_version_ref=c.m06.pinned_version_ref,
                    purpose=self._context.purpose)
                if r6.read_status is not ArtifactStatus.COMPLETE:
                    failures.extend(r6.diagnostics)
            if c.m07 is not None:
                r7 = self.read_pinned_m07_market_result(
                    pinned_version_ref=c.m07.pinned_version_ref,
                    purpose=self._context.purpose)
                if r7.read_status is not ArtifactStatus.COMPLETE:
                    failures.extend(r7.diagnostics)
        return tuple(failures)


class M12M08SaveAdapter:
    """M08 ``M12AdjudicationHandoverPort`` 真实现：保存 + 强制回读。

    ``last_receipt`` 是真实 M12 ``SaveHandoverReceipt``（保存前绑定
    拒识时为 None），``last_readback`` 是真实 pinned 回读结果；
    ``last_m08_receipt`` 保留交还引擎的扩形回执。RunOutput 不扩形。
    """

    def __init__(self, service: Any, *, context: ExecutionContext,
                 bindings: Stage3InputBindings,
                 read_adapter: M12M08ReadAdapter) -> None:
        _check_context(context)
        if read_adapter.context != context or read_adapter.bindings != bindings:
            raise ValueError("读写适配器必须共用同一 context 与绑定清单")
        self._service = service
        self._context = context
        self._bindings = bindings
        self._reader = read_adapter
        self.last_receipt: Any = None
        self.last_readback: Any = None
        self.last_m08_receipt: AdjudicationHandoverReceipt | None = None
        self.last_save_request: ArtifactSaveRequest | None = None

    @property
    def context(self) -> ExecutionContext:
        return self._context

    @property
    def bindings(self) -> Stage3InputBindings:
        return self._bindings

    def _failure(self, error_code: str,
                 diagnostics: Sequence[Diagnostic]) -> AdjudicationHandoverReceipt:
        receipt = AdjudicationHandoverReceipt(
            save_status=SaveStatus.SAVE_FAILED, pinned_version_ref=None,
            echoed_content_digest=None, error_code=error_code,
            idempotent_reused=False, diagnostics=tuple(diagnostics),
            persisted_at=None)
        self.last_m08_receipt = receipt
        return receipt

    def _precheck(self, batch: MainlineAdjudicationBatchResult, *,
                  run_id: str, cutoff_at: datetime) -> _Problems:
        problems = _Problems()
        if type(batch) is not MainlineAdjudicationBatchResult:
            problems.items.append("batch 精确类型不符")
            return problems
        problems.check("run_id", run_id, self._context.run_id)
        problems.check("batch.run_id", batch.run_id, self._context.run_id)
        problems.require(_aware(cutoff_at), "cutoff_at 必须 aware")
        if _aware(cutoff_at):
            problems.check("cutoff_at", cutoff_at, self._context.cutoff_at)
        problems.require(_aware(batch.cutoff_at), "batch.cutoff_at 必须 aware")
        if _aware(batch.cutoff_at):
            problems.check("batch.cutoff_at", batch.cutoff_at,
                           self._context.cutoff_at)
        problems.check("batch.trade_date", batch.trade_date,
                       self._context.trade_date)
        problems.check("batch.read_semantics", batch.read_semantics,
                       READ_SEMANTICS_PHASE1A)
        problems.check("batch.rule_version", batch.rule_version,
                       RULE_VERSION_DEFAULT)
        problems.check("batch.digest_schema_version",
                       batch.digest_schema_version, M08_DIGEST_SCHEMA_VERSION)
        problems.check("batch.m05_pinned_version_ref",
                       batch.m05_pinned_version_ref,
                       self._bindings.m05.pinned_version_ref)
        problems.require(_non_blank(batch.adjudication_version)
                         and not is_forbidden_implicit_version(
                             batch.adjudication_version),
                         "adjudication_version 必须显式非空")
        problems.check("batch publish outer/digest", batch.publish_eligibility,
                       batch.digest_publish_eligibility)
        problems.require(
            batch.digest_publish_eligibility is not PublishEligibility.NOT_PUBLISHED,
            "digest_publish_eligibility 不得为 NOT_PUBLISHED")
        try:
            problems.check("batch content_digest recomputed", m08_digest(batch),
                           batch.content_digest)
        except Exception as exc:
            problems.items.append(f"M08 摘要重算异常: {type(exc).__name__}: {exc}")
        by_rep = {c.representative_root_id: c for c in self._bindings.candidates}
        for decision in batch.decisions:
            snap = decision.scope_snapshot
            rep = snap.representative_root_id if snap is not None else None
            bound = by_rep.get(rep) if rep is not None else None
            for name, actual, expected in (
                    ("m06", decision.m06_pinned_version_ref,
                     bound.m06.pinned_version_ref if bound and bound.m06 else None),
                    ("m07", decision.m07_pinned_version_ref,
                     bound.m07.pinned_version_ref if bound and bound.m07 else None)):
                if actual is not None and actual != expected:
                    problems.items.append(
                        f"decision {decision.decision_id} {name} ref 越出绑定集: "
                        f"{actual!r} != {expected!r}")
        return problems

    def _evidence_refs(self) -> tuple[EvidenceRef, ...]:
        statuses = self._reader.verified_artifact_statuses
        conflict_blocked = self._reader.conflict_blocked_inputs
        refs = []
        for module, _rep, bound in self._bindings.bound_inputs():
            ref = bound.pinned_version_ref
            if ref in statuses:
                source_quality = statuses[ref].value
            elif ref in conflict_blocked:
                # 窄形状损坏件无已核行 artifact_status 可取（M12 不暴露
                # descriptor）；只记已核读结论 BLOCKED，原诊断随批次
                # decision 落库，不冒充行状态、不编造正常状态。
                source_quality = ArtifactStatus.BLOCKED.value
            else:
                raise ValueError(f"绑定输入未核验，拒绝组装 evidence: {ref}")
            refs.append(EvidenceRef(
                evidence_id=f"m08-ev:{module.lower()}:{ref}",
                source_system=f"M12_PINNED_{module}",
                source_original_id=ref,
                cutoff_at=self._context.cutoff_at,
                source_quality=source_quality,
                adapter_or_rule_version=RULE_VERSION_DEFAULT,
                license_and_retention_class="INTERNAL_CORE_RESEARCH",
                snapshot_or_stable_ref=ref,
                content_hash=bound.expected_content_digest))
        return tuple(sorted(refs, key=lambda e: e.evidence_id))

    def build_save_request(
            self, batch: MainlineAdjudicationBatchResult) -> ArtifactSaveRequest:
        """批复第 4 项字面；调用前须已核全部绑定输入（保存路径保证）。"""
        return ArtifactSaveRequest(
            context=self._context,
            operation_channel=OperationChannel.RW_SAVE,
            target_write_port=WritePortKind.RW,
            asset_category=AssetCategory.CORE_AUTHORITATIVE,
            authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            producer_module=M08_PRODUCER_MODULE,
            artifact_kind=M08_ARTIFACT_KIND,
            natural_version_key=batch.adjudication_version,
            subject_ref=M08_SUBJECT_REF,
            target_scope_key=M08_TARGET_SCOPE_KEY,
            trade_date=batch.trade_date,
            cutoff_at=self._context.cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A,
            contract_version=CONTRACT_VERSION_M08,
            rule_version=batch.rule_version,
            digest_schema_version=M08_DIGEST_SCHEMA_VERSION,
            content_digest=batch.content_digest,
            # BLOCKED/WITHHELD/NOT_EVALUABLE/FAILED 原状态、原发布资格。
            artifact_status=batch.artifact_status,
            digest_publish_eligibility=batch.digest_publish_eligibility,
            payload_envelope=batch,
            evidence_refs=self._evidence_refs(),
            upstream_pinned_refs=self._bindings.upstream_pinned_refs(),
            handover_edges=(),
            scope_version=batch.m05_candidate_set_version,
            parent_version_ref=None,
            # parameter_version 不在 descriptor/保存行，只能靠
            # verifier/适配层约束（批复第 4 项，报告须明说）。
            parameter_version=None,
            limitations_and_open_disclosures=M08_LIMITATIONS,
            contains_formal_state_mutation_intent=False)

    def save_adjudication_batch(
            self, batch_result: MainlineAdjudicationBatchResult, *,
            run_id: str, cutoff_at: datetime) -> AdjudicationHandoverReceipt:
        self.last_receipt = None
        self.last_readback = None
        self.last_save_request = None
        problems = self._precheck(batch_result, run_id=run_id, cutoff_at=cutoff_at)
        if problems:
            return self._failure(SAVE_BINDING_CODE, (_diag(
                SAVE_BINDING_CODE, "; ".join(problems.items), field="m08_batch",
                key=(str(getattr(batch_result, "adjudication_version", None)),)),))
        # evidence.source_quality 只许已核状态：引擎短路未读件在此补真读；
        # 任一件不可核即 fail-closed，绝不给未核资产编造状态字面。唯一
        # 例外是冲突字段窄形状 BLOCKED 件（Mira 7684013169：批次 BLOCKED
        # 可保存），其 source_quality 只记已核读结论 BLOCKED。
        unverified = self._reader.verify_all_bound_inputs()
        statuses = self._reader.verified_artifact_statuses
        conflict_blocked = self._reader.conflict_blocked_inputs
        missing = [b.pinned_version_ref for _, _, b in self._bindings.bound_inputs()
                   if b.pinned_version_ref not in statuses
                   and b.pinned_version_ref not in conflict_blocked]
        if missing:
            return self._failure(SAVE_BINDING_CODE, (
                *unverified,
                _diag(SAVE_BINDING_CODE,
                      f"绑定输入未通过真读核验，拒绝编造 evidence 状态: {missing}",
                      field="evidence_refs",
                      key=(batch_result.adjudication_version,))))
        m05_descriptor = self._reader.verified_descriptors[
            self._bindings.m05.pinned_version_ref]
        if batch_result.m05_candidate_set_version is not None and \
                batch_result.m05_candidate_set_version \
                != m05_descriptor.natural_version_key:
            return self._failure(SAVE_BINDING_CODE, (_diag(
                SAVE_BINDING_CODE,
                "batch.m05_candidate_set_version 与已核 M05 自然键不符: "
                f"{batch_result.m05_candidate_set_version!r} != "
                f"{m05_descriptor.natural_version_key!r}",
                field="m05_candidate_set_version"),))

        request = self.build_save_request(batch_result)
        self.last_save_request = request
        try:
            receipt = self._service.save_artifact(request)
        except Exception as exc:
            return self._failure(SAVE_EXCEPTION_CODE, (_diag(
                SAVE_EXCEPTION_CODE,
                f"M12 save_artifact 异常: {type(exc).__name__}: {exc}",
                field="m12_handover", key=(batch_result.adjudication_version,)),))
        self.last_receipt = receipt
        if receipt.save_status is not SaveStatus.SAVED:
            error = (M08_VERSION_CONFLICT_CODE
                     if receipt.error_code == M12_VERSION_CONFLICT_CODE
                     else receipt.error_code or SAVE_EXCEPTION_CODE)
            # M12 原诊断原样保留；冲突只映射领域 error_code。
            return self._failure(error, tuple(receipt.diagnostics or ()))

        # persisted_at 硬门先于回读结论：SAVED 必须非 None、aware UTC。
        problems = _Problems()
        problems.require(_non_blank(receipt.pinned_version_ref),
                         "SAVED receipt pinned_version_ref 为空")
        problems.check("receipt.echoed_content_digest",
                       receipt.echoed_content_digest, batch_result.content_digest)
        problems.require(type(receipt.idempotent_reused) is bool,
                         "receipt.idempotent_reused 必须 exact bool")
        problems.require(_aware_utc(receipt.persisted_at),
                         f"receipt.persisted_at 必须非 None aware UTC: "
                         f"{receipt.persisted_at!r}")
        if problems:
            return self._failure(READBACK_MISMATCH_CODE, (
                *tuple(receipt.diagnostics or ()),
                _diag(READBACK_MISMATCH_CODE, "; ".join(problems.items),
                      field="persisted_at",
                      key=(batch_result.adjudication_version,))))

        try:
            readback = self._service.read_pinned_asset(PinnedAssetReadRequest(
                context=self._context,
                operation_channel=OperationChannel.READ_PINNED,
                pinned_version_ref=receipt.pinned_version_ref,
                expected_asset_category=AssetCategory.CORE_AUTHORITATIVE,
                expected_authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
                expected_producer_module=M08_PRODUCER_MODULE,
                expected_artifact_kind=M08_ARTIFACT_KIND))
        except Exception as exc:
            return self._failure(READBACK_MISMATCH_CODE, (
                *tuple(receipt.diagnostics or ()),
                _diag(READBACK_MISMATCH_CODE,
                      f"资产已由 M12 确认保存但回读异常，不得当未写: "
                      f"{type(exc).__name__}: {exc}",
                      field="pinned_version_ref",
                      key=(receipt.pinned_version_ref,))))
        self.last_readback = readback
        problems = self._check_readback(batch_result, request, receipt, readback)
        if problems:
            return self._failure(READBACK_MISMATCH_CODE, (
                *tuple(receipt.diagnostics or ()),
                *tuple(readback.diagnostics or ()),
                _diag(READBACK_MISMATCH_CODE,
                      "资产已由 M12 确认保存但回读不符，不得当未写: "
                      + "; ".join(problems.items),
                      field="pinned_version_ref",
                      key=(receipt.pinned_version_ref,))))
        out = AdjudicationHandoverReceipt(
            save_status=SaveStatus.SAVED,
            pinned_version_ref=receipt.pinned_version_ref,
            echoed_content_digest=receipt.echoed_content_digest,
            error_code=None,
            idempotent_reused=receipt.idempotent_reused,
            diagnostics=tuple(receipt.diagnostics or ()),
            persisted_at=receipt.persisted_at)
        self.last_m08_receipt = out
        return out

    def _check_readback(self, batch: MainlineAdjudicationBatchResult,
                        request: ArtifactSaveRequest, receipt: Any,
                        readback: Any) -> _Problems:
        problems = _Problems()
        d, p = readback.descriptor, readback.payload_view
        problems.check("readback.read_status", readback.read_status,
                       ArtifactStatus.COMPLETE)
        problems.check("readback.save_status", readback.save_status,
                       SaveStatus.SAVED)
        problems.check("readback.pinned_version_ref",
                       readback.pinned_version_ref, receipt.pinned_version_ref)
        problems.check("readback.artifact_status", readback.artifact_status,
                       batch.artifact_status)
        problems.check("readback.publish_eligibility",
                       readback.publish_eligibility,
                       batch.digest_publish_eligibility)
        if d is None or type(p) is not MainlineAdjudicationBatchResult:
            problems.items.append("回读 descriptor/payload 精确类型不符")
            return problems
        problems.require(_aware_utc(d.persisted_at),
                         f"descriptor.persisted_at 必须 aware UTC: {d.persisted_at!r}")
        problems.check("persisted_at descriptor/receipt", d.persisted_at,
                       receipt.persisted_at)
        for name, actual, expected in (
                ("asset_category", d.asset_category, request.asset_category),
                ("authority_class", d.authority_class, request.authority_class),
                ("write_port", d.write_port, request.target_write_port),
                ("producer_module", d.producer_module, request.producer_module),
                ("artifact_kind", d.artifact_kind, request.artifact_kind),
                ("natural_version_key", d.natural_version_key,
                 request.natural_version_key),
                ("pinned_version_ref", d.pinned_version_ref,
                 receipt.pinned_version_ref),
                ("subject_ref", d.subject_ref, request.subject_ref),
                ("target_scope_key", d.target_scope_key, request.target_scope_key),
                ("trade_date", d.trade_date, request.trade_date),
                ("cutoff_at", d.cutoff_at, request.cutoff_at),
                ("read_semantics", d.read_semantics, request.read_semantics),
                ("contract_version", d.contract_version, request.contract_version),
                ("rule_version", d.rule_version, request.rule_version),
                ("digest_schema_version", d.digest_schema_version,
                 request.digest_schema_version),
                ("content_digest", d.content_digest, batch.content_digest),
                ("artifact_status", d.artifact_status, batch.artifact_status),
                ("digest_publish_eligibility", d.digest_publish_eligibility,
                 batch.digest_publish_eligibility),
                ("scope_version", d.scope_version, request.scope_version),
                ("parent_version_ref", d.parent_version_ref, None),
                ("plan_id", d.plan_id, None),
                ("plan_version", d.plan_version, None),
                ("scope_tag", d.scope_tag, None),
                ("upstream_pinned_refs", tuple(d.upstream_pinned_refs),
                 request.upstream_pinned_refs),
                ("evidence_refs", tuple(d.evidence_refs), request.evidence_refs),
                ("limitations_and_open_disclosures",
                 tuple(d.limitations_and_open_disclosures),
                 request.limitations_and_open_disclosures)):
            problems.check(f"descriptor.{name}", actual, expected)
        problems.check("payload.content_digest", p.content_digest,
                       batch.content_digest)
        problems.check("payload artifact_status", p.artifact_status,
                       batch.artifact_status)
        problems.check("payload digest_publish", p.digest_publish_eligibility,
                       batch.digest_publish_eligibility)
        problems.check("payload outer publish", p.publish_eligibility,
                       batch.digest_publish_eligibility)
        try:
            problems.check("payload digest recomputed", m08_digest(p),
                           batch.content_digest)
        except Exception as exc:
            problems.items.append(f"回读摘要重算异常: {type(exc).__name__}: {exc}")
        if receipt.idempotent_reused:
            # 异 run_id 幂等：只许 payload.run_id 不同（首跑值），其余逐字段等。
            problems.require(
                replace(p, run_id=batch.run_id) == batch,
                "幂等回读除 payload.run_id 外必须逐字段相等")
        else:
            problems.require(p == batch, "首跑回读 payload 必须整 DTO 相等")
        return problems


__all__ = [
    "CUTOFF_AT", "M08_LIMITATIONS", "M08_SUBJECT_REF", "M08_TARGET_SCOPE_KEY",
    "PURPOSE", "SCHEMA", "TRADE_DATE", "BoundPinnedAsset",
    "CandidateInputBinding", "M12M08ReadAdapter", "M12M08SaveAdapter",
    "Stage3InputBindings", "make_m08_context",
]
