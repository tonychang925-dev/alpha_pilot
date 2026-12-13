"""AlphaPilot 阶段2 M06 装配面：真 M12 pinned 读适配、10 日窗口、
768 eligible 正式 M 腿编排、正式/研究保存适配、draft 固定资产载入。

真源：派单 7665158017、13项批复 7666010396、spec-common、spec-m06。
决定（父代理定版）：contract_version 显式冻结常量 M06-v0.1、拒 DRAFT
（登记：引擎通用面仍容 DRAFT 金向量，阶段2正向路径与 verifier 归属
函数硬拒）；研究 DTO 按 spec-m06 建议工程定形，同 CORE 类别独立 kind；
无 draft 固定资产时研究产物如实缺席/阻断登记，不造判定、不造 UNKNOWN。

共同适配件 runtime/e2e_stage2_common.py 由并行子任务 A 生产；本文件按
spec-common §3.6/§5.2 骨架自带所需影子↔真实转换（make_m06_contexts /
verify_context_pair / _real_save_request / cross_boundary_diagnostic），
父代理整合时去重，接口形状以本文件函数签名为准。

零 mock/fallback：上游只认真 M12Service.read_pinned_asset 已核投影，
内存旧桥（source_adapters/jyhf/m06_upstream_bridge）正向不可达，本文件
不 import 它；缺失/绑定不符 fail-closed，不造 ref、不缩窗、不跳日。
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from core.contracts import m04 as shadow
from core.contracts import m12 as real
from core.contracts.m01 import Diagnostic, DirectorySnapshotView
from core.contracts.m04 import (
    M04_ARTIFACT_SUBJECT_REFS,
    JiuyanEventEvidenceArtifact,
    JiuyanIndustryLogicEvidenceArtifact,
    JyhfEventEvidenceArtifact,
)
from core.contracts.m04 import CONTRACT_VERSION_FROZEN as M04_CONTRACT_FROZEN
from core.contracts.m04 import DIGEST_SCHEMA_VERSION as M04_DIGEST_SCHEMA
from core.contracts.m05 import (
    CONTRACT_VERSION_M05,
    M05_ARTIFACT_KIND,
    ArtifactStatus,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    PublishEligibility,
    SaveStatus,
)
from core.contracts.m06 import (
    CONTRACT_VERSION_FROZEN,
    DIGEST_SCHEMA_VERSION,
    M06_ARTIFACT_KIND,
    M06_M_LEG_RULE_VERSION,
    M06_PRODUCER_MODULE,
    M06_RESEARCH_ARTIFACT_KIND,
    M06_RESEARCH_DIGEST_SCHEMA_VERSION,
    M06_RESEARCH_DRAFT_ENVELOPE_SCHEMA,
    READ_SEMANTICS_PHASE1A,
    CounterEvidenceSufficiency,
    DailyM04PinnedRefs,
    EvaluationWindow,
    EvidencePolarity,
    EvidencePolarityAssessment,
    IndustryLogicEvalRequest,
    IndustryLogicEvalRunOutput,
    IndustryLogicEvaluationResult,
    IndustryLogicResearchEvaluation,
    JiuyanSourceShaVerification,
    LegalResearchScopeRef,
    LineClassification,
    LiveMainlineScopeReadResult,
    LogicLevel,
    LogicState,
    M04EvidenceTrack,
    M06HandoverReceipt,
    PinnedM04TrackReadResult,
    PinnedM05CandidateReadResult,
    PinnedReadStatus,
    ResearchAuditRef,
    ResearchEvidenceRef,
    ScopeSourceType,
    SlegAuthorityKind,
    SlegSemanticDraft,
    WorkshopL1ProofReadResult,
)
from engines.theme_engine import m04_root_evidence as m04_engine
from engines.theme_engine import m05_hotspot_discovery as m05_engine
from engines.theme_engine.m06_industry_logic import (
    build_m12_artifact_save_request,
    compute_content_digest,
    derive_m06_subject_ref,
    derive_m06_upstream_pinned_refs,
    evaluate_industry_logic,
)
from engines.theme_engine.m06_research import (
    VerifiedTrack,
    assemble_research_evaluation,
    compute_evidence_ref_set_digest,
    compute_research_content_digest,
    derive_research_natural_version_key,
    project_research_catalogs,
    validate_research_draft,
)

ADAPTER_VERSION = "e2e-stage2-m06-v1"
M05_SUBJECT_REF = "market:m05_fixed_candidate_set"
HANDOVER_EDGES_LIMITATION = "HANDOVER_EDGES_NOT_ISSUED_STAGE2"
RESEARCH_LIMITATIONS = (
    HANDOVER_EDGES_LIMITATION,
    "RESEARCH_ISOLATED_NOT_FORMAL_CONFIRMED",
    "RESEARCH_NEVER_M08_FORMAL_CONSUMPTION",
    "OPEN-M04-06", "OPEN-M04-07", "GOLD_PENDING", "OPEN-M06-07",
    "DRAFT_FILE_PINNED_AND_DETERMINISTIC_VALIDATION_ONLY_NO_CRYPTOGRAPHIC_AUTHORIZATION",
)
WINDOW_TRADING_DAYS = 10
CALENDAR_LOOKBACK_DAYS = 90  # 工程可定项：确定性回望，不足 10 日整跑 BLOCKED
M06_KINDS = frozenset({M06_ARTIFACT_KIND, M06_RESEARCH_ARTIFACT_KIND})
UNKNOWN_UPSTREAM_CODE = "STAGE2_M06_UNKNOWN_UPSTREAM_DIAGNOSTIC"
_ADAPTER_CODES = frozenset({
    "M06_CONTRACT_VERSION_DRAFT_REJECTED_STAGE2", "M06_M12_SAVE_FAILED",
    "M06_PINNED_BINDING_INVALID_STAGE2", "M06_PINNED_NOT_PRELOADED_STAGE2",
    "M06_RESEARCH_DRAFT_ABSENT_STAGE2", "M06_RESEARCH_DRAFT_INVALID_STAGE2",
    "M06_RESEARCH_SAVE_FAILED_STAGE2", "M06_WINDOW_BLOCKED_STAGE2",
})
KNOWN_DIAGNOSTIC_CODES = frozenset(real.M12_ERROR_CODES | _ADAPTER_CODES)

_TRACK_TYPES = {
    M04EvidenceTrack.JYHF_EVENT_EVIDENCE: JyhfEventEvidenceArtifact,
    M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE: JiuyanEventEvidenceArtifact,
    M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE: JiuyanIndustryLogicEvidenceArtifact,
}


class Stage2M06Blocked(Exception):
    """装配前置 fail-closed（缺 ref/绑定不符/窗口不足），携带原诊断。"""

    def __init__(self, diagnostics: Sequence[Diagnostic]):
        self.diagnostics = tuple(diagnostics)
        super().__init__("; ".join(f"{d.code}: {d.message}" for d in self.diagnostics))


def _diag(code: str, message: str, *, field: str | None = None, key=None) -> Diagnostic:
    return Diagnostic(code=code, message=message, field=field, key=key)


def cross_boundary_diagnostic(diagnostic: Diagnostic) -> Diagnostic:
    """已知码原样；未知归封闭上游码并保留原码文字（spec-common §7.9）。"""
    if diagnostic.code in KNOWN_DIAGNOSTIC_CODES or diagnostic.code.startswith("M06_"):
        return diagnostic
    return Diagnostic(
        code=UNKNOWN_UPSTREAM_CODE,
        message=f"original_code={diagnostic.code}; {diagnostic.message}",
        field=diagnostic.field, key=diagnostic.key)


def _cross(diagnostics: Sequence[Diagnostic]) -> tuple[Diagnostic, ...]:
    return tuple(cross_boundary_diagnostic(d) for d in diagnostics)


# ---------------------------------------------------------------------------
# 双上下文（影子给引擎、真实给 M12Service；spec-common §2.1/§5.2）
# ---------------------------------------------------------------------------


def make_m06_contexts(
    *, run_id: str, correlation_id: str, trade_date: date,
    cutoff_at: datetime, purpose: str,
) -> tuple[shadow.ExecutionContext, real.ExecutionContext]:
    """同源造两份最小 principal context。唯一真源是本函数绑定参数。"""
    shadow_principal = shadow.VerifiedCallerPrincipal(
        principal_id=M06_PRODUCER_MODULE,
        caller_kind=shadow.CallerKind.CORE_PRODUCER,
        execution_mode_bound=shadow.ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({shadow.WritePortKind.RW}),
        allowed_producer_modules=frozenset({M06_PRODUCER_MODULE}),
        allowed_artifact_kinds_by_module={M06_PRODUCER_MODULE: M06_KINDS},
        allowed_read_asset_categories=frozenset({shadow.AssetCategory.CORE_AUTHORITATIVE}))
    real_principal = real.VerifiedCallerPrincipal(
        principal_id=M06_PRODUCER_MODULE,
        caller_kind=real.CallerKind.CORE_PRODUCER,
        execution_mode_bound=real.ExecutionMode.PRODUCTION_LOCAL,
        allowed_write_ports=frozenset({real.WritePortKind.RW}),
        allowed_producer_modules=frozenset({M06_PRODUCER_MODULE}),
        allowed_artifact_kinds_by_module={M06_PRODUCER_MODULE: M06_KINDS},
        allowed_read_asset_categories=frozenset({real.AssetCategory.CORE_AUTHORITATIVE}))
    common = dict(run_id=run_id, correlation_id=correlation_id,
                  trade_date=trade_date, cutoff_at=cutoff_at,
                  read_semantics=READ_SEMANTICS_PHASE1A, purpose=purpose)
    return (
        shadow.ExecutionContext(
            verified_caller_principal=shadow_principal,
            caller_id=M06_PRODUCER_MODULE,
            caller_kind=shadow.CallerKind.CORE_PRODUCER,
            execution_mode=shadow.ExecutionMode.PRODUCTION_LOCAL, **common),
        real.ExecutionContext(
            verified_caller_principal=real_principal,
            caller_id=M06_PRODUCER_MODULE,
            caller_kind=real.CallerKind.CORE_PRODUCER,
            execution_mode=real.ExecutionMode.PRODUCTION_LOCAL, **common),
    )


def verify_context_pair(
    shadow_context: shadow.ExecutionContext, real_context: real.ExecutionContext,
) -> tuple[Diagnostic, ...]:
    """逐字段核两份相等（枚举比 .value），不符返回诊断，禁鸭子直传。"""
    problems: list[str] = []
    sp, rp = shadow_context.verified_caller_principal, real_context.verified_caller_principal
    if sp is None or rp is None:
        return (_diag("M06_PINNED_BINDING_INVALID_STAGE2", "principal missing",
                      field="verified_caller_principal"),)
    pairs = [
        ("principal_id", sp.principal_id, rp.principal_id),
        ("caller_kind", sp.caller_kind.value, rp.caller_kind.value),
        ("execution_mode_bound", sp.execution_mode_bound.value, rp.execution_mode_bound.value),
        ("allowed_write_ports", {p.value for p in sp.allowed_write_ports},
         {p.value for p in rp.allowed_write_ports}),
        ("allowed_producer_modules", set(sp.allowed_producer_modules),
         set(rp.allowed_producer_modules)),
        ("allowed_artifact_kinds_by_module",
         {k: set(v) for k, v in sp.allowed_artifact_kinds_by_module.items()},
         {k: set(v) for k, v in rp.allowed_artifact_kinds_by_module.items()}),
        ("allowed_read_asset_categories", {c.value for c in sp.allowed_read_asset_categories},
         {c.value for c in rp.allowed_read_asset_categories}),
        ("allowed_plan_ids", set(sp.allowed_plan_ids), set(rp.allowed_plan_ids)),
        ("allowed_formal_history_domains",
         {d.value for d in sp.allowed_formal_history_domains},
         {d.value for d in rp.allowed_formal_history_domains}),
        ("allowed_historical_e1_series", sp.allowed_historical_e1_series,
         rp.allowed_historical_e1_series),
        ("allowed_coexisting_ne_withheld_observe", sp.allowed_coexisting_ne_withheld_observe,
         rp.allowed_coexisting_ne_withheld_observe),
        ("on_demand_ap_r50_authorized", sp.on_demand_ap_r50_authorized,
         rp.on_demand_ap_r50_authorized),
    ]
    for name in ("run_id", "correlation_id", "caller_id", "trade_date", "cutoff_at",
                 "read_semantics", "purpose", "plan_id", "plan_version"):
        pairs.append((name, getattr(shadow_context, name), getattr(real_context, name)))
    pairs.append(("context.caller_kind", shadow_context.caller_kind.value,
                  real_context.caller_kind.value))
    pairs.append(("context.execution_mode", shadow_context.execution_mode.value,
                  real_context.execution_mode.value))
    problems = [f"{n}: {a!r} != {b!r}" for n, a, b in pairs if a != b]
    if problems:
        return (_diag("M06_PINNED_BINDING_INVALID_STAGE2",
                      "shadow/real context mismatch: " + "; ".join(problems),
                      field="m12_context"),)
    return ()


def _real_evidence(e: shadow.EvidenceRef) -> real.EvidenceRef:
    return real.EvidenceRef(
        evidence_id=e.evidence_id, source_system=e.source_system,
        source_original_id=e.source_original_id, cutoff_at=e.cutoff_at,
        source_quality=e.source_quality,
        adapter_or_rule_version=e.adapter_or_rule_version,
        license_and_retention_class=e.license_and_retention_class,
        input_batch_or_revision=e.input_batch_or_revision, event_time=e.event_time,
        visible_or_imported_at=e.visible_or_imported_at, unit_and_basis=e.unit_and_basis,
        snapshot_or_stable_ref=e.snapshot_or_stable_ref, content_hash=e.content_hash,
        verification_limit_note=e.verification_limit_note)


def _real_save_request(
    shadow_request: shadow.ArtifactSaveRequest, *, context: real.ExecutionContext,
    target_scope_key: str, extra_limitations: Sequence[str] = (),
) -> real.ArtifactSaveRequest:
    """影子保存请求逐字段转真实类型（F-05）；通道/类别/扩展字段不符拒识。"""
    s = shadow_request
    if (s.operation_channel.value, s.target_write_port.value, s.asset_category.value,
            s.authority_class.value) != ("RW_SAVE", "RW", "CORE_AUTHORITATIVE",
                                         "CORE_AUTHORITATIVE_RESEARCH"):
        raise ValueError("shadow save request is not the RW/CORE triple")
    if s.handover_edges != ():
        raise ValueError("stage-2 handover_edges must be empty (real edges stage 4 D4)")
    if (s.plan_id is not None or s.plan_version is not None or s.scope_tag is not None
            or s.filter_rationale_refs or s.pool_change_refs or s.report_type is not None
            or s.template_version is not None or s.referenced_pinned_versions
            or s.approval_state is not None or s.stale_flag is not None
            or s.human_confirmation_refs or s.contains_formal_state_mutation_intent is not False):
        raise ValueError("shadow save request CW/WR extension fields must be default")
    return real.ArtifactSaveRequest(
        context=context, operation_channel=real.OperationChannel.RW_SAVE,
        target_write_port=real.WritePortKind.RW,
        asset_category=real.AssetCategory.CORE_AUTHORITATIVE,
        authority_class=real.AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        producer_module=s.producer_module, artifact_kind=s.artifact_kind,
        natural_version_key=s.natural_version_key, subject_ref=s.subject_ref,
        target_scope_key=target_scope_key, trade_date=s.trade_date,
        cutoff_at=s.cutoff_at, read_semantics=s.read_semantics,
        contract_version=s.contract_version, rule_version=s.rule_version,
        digest_schema_version=s.digest_schema_version, content_digest=s.content_digest,
        artifact_status=ArtifactStatus(s.artifact_status.value),
        digest_publish_eligibility=PublishEligibility(s.digest_publish_eligibility.value),
        payload_envelope=s.payload_envelope,
        evidence_refs=tuple(_real_evidence(e) for e in s.evidence_refs),
        upstream_pinned_refs=s.upstream_pinned_refs, handover_edges=(),
        scope_version=s.scope_version, parent_version_ref=s.parent_version_ref,
        parameter_version=s.parameter_version,
        limitations_and_open_disclosures=tuple(dict.fromkeys(
            (*s.limitations_and_open_disclosures, *extra_limitations))))


# ---------------------------------------------------------------------------
# 真 M12 pinned 读适配（B4）
# ---------------------------------------------------------------------------


class M12M06UpstreamAdapter:
    """M06UpstreamReadPort 真实现：每 ref 真读一次、核 descriptor/payload/
    重算摘要/SAVED 后绑定缓存；引擎只拿已核投影。BLOCKED 资产只要真
    SAVED 且绑定完整，投 read COMPLETE + artifact BLOCKED 进 216 态，
    不走 PA 裁定。Live/workshop 阶段2 fail-closed。"""

    def __init__(self, service: Any, *, real_context: real.ExecutionContext,
                 purpose: str, cutoff_at: datetime,
                 expected_directory_view: DirectorySnapshotView | None = None):
        self._service = service
        self._context = real_context
        self._purpose = purpose
        self._cutoff = cutoff_at
        self._expected_view = expected_directory_view
        self._m05: tuple[str, FixedCandidateSet, Any] | None = None
        self._tracks: dict[tuple[M04EvidenceTrack, date, str], tuple[Any, Any]] = {}

    # -- 内部真读与核验 -------------------------------------------------
    def _read(self, ref: str, producer: str, kind: str):
        return self._service.read_pinned_asset(real.PinnedAssetReadRequest(
            context=self._context, operation_channel=real.OperationChannel.READ_PINNED,
            pinned_version_ref=ref,
            expected_asset_category=real.AssetCategory.CORE_AUTHORITATIVE,
            expected_authority_class=real.AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            expected_producer_module=producer, expected_artifact_kind=kind))

    def _check_common(self, result, ref: str, producer: str, kind: str,
                      trade_date: date) -> list[Diagnostic]:
        d, p = result.descriptor, result.payload_view
        problems: list[str] = []
        if result.read_status is not ArtifactStatus.COMPLETE:
            problems.append(f"read_status={result.read_status}")
        if result.save_status is not SaveStatus.SAVED:
            problems.append(f"save_status={result.save_status} (row value, not payload)")
        if result.pinned_version_ref != ref:
            problems.append("pinned ref echo mismatch")
        if d is None or p is None:
            problems.append("descriptor/payload missing")
            return [_diag("M06_PINNED_BINDING_INVALID_STAGE2", "; ".join(problems),
                          field=kind, key=(ref,)), *_cross(result.diagnostics)]
        checks = [
            ("producer_module", d.producer_module, producer),
            ("artifact_kind", d.artifact_kind, kind),
            ("pinned_version_ref", d.pinned_version_ref, ref),
            ("trade_date", d.trade_date, trade_date),
            ("payload.trade_date", p.trade_date, trade_date),
            ("cutoff_at", d.cutoff_at, self._cutoff),
            ("payload.cutoff_at", p.cutoff_at, self._cutoff),
            ("read_semantics", d.read_semantics, READ_SEMANTICS_PHASE1A),
            ("payload.read_semantics", p.read_semantics, READ_SEMANTICS_PHASE1A),
            ("content_digest", d.content_digest, p.content_digest),
            ("artifact_status", d.artifact_status.value, p.artifact_status.value),
            ("digest_publish", d.digest_publish_eligibility.value,
             p.digest_publish_eligibility.value),
            ("asset_category", d.asset_category, real.AssetCategory.CORE_AUTHORITATIVE),
            ("authority_class", d.authority_class,
             real.AuthorityClass.CORE_AUTHORITATIVE_RESEARCH),
        ]
        problems += [f"{n}: {a!r} != {b!r}" for n, a, b in checks if a != b]
        if problems:
            return [_diag("M06_PINNED_BINDING_INVALID_STAGE2", "; ".join(problems),
                          field=kind, key=(ref,)), *_cross(result.diagnostics)]
        return []

    def preload_m05(self, pinned_version_ref: str) -> FixedCandidateSet:
        if self._m05 is not None:
            if self._m05[0] != pinned_version_ref:
                raise Stage2M06Blocked([_diag(
                    "M06_PINNED_BINDING_INVALID_STAGE2", "M05 ref already bound differently",
                    field="m05_pinned_version_ref", key=(pinned_version_ref,))])
            return self._m05[1]
        result = self._read(pinned_version_ref, "M05", M05_ARTIFACT_KIND)
        diags = self._check_common(result, pinned_version_ref, "M05",
                                   M05_ARTIFACT_KIND, self._context.trade_date)
        d, p = result.descriptor, result.payload_view
        if not diags:
            problems = []
            if type(p) is not FixedCandidateSet:
                problems.append(f"payload type {type(p).__name__}")
            else:
                if d.target_scope_key != "MARKET_WIDE" or d.subject_ref != M05_SUBJECT_REF:
                    problems.append("target/subject mismatch")
                if d.contract_version != CONTRACT_VERSION_M05:
                    problems.append(f"contract {d.contract_version!r}")
                if m05_engine.compute_content_digest(p) != p.content_digest:
                    problems.append("M05 digest recompute mismatch")
                if p.directory_view is None:
                    problems.append("M05 directory_view missing")
                elif self._expected_view is not None and p.directory_view != self._expected_view:
                    problems.append("directory_view != assembly-bound view; do not mix views")
            if problems:
                diags = [_diag("M06_PINNED_BINDING_INVALID_STAGE2", "; ".join(problems),
                               field=M05_ARTIFACT_KIND, key=(pinned_version_ref,))]
        if diags:
            raise Stage2M06Blocked(diags)
        if self._expected_view is None:
            self._expected_view = p.directory_view
        self._m05 = (pinned_version_ref, p, d)
        return p

    def preload_m04_track(self, *, track: M04EvidenceTrack, trade_date: date,
                          pinned_version_ref: str):
        key = (track, trade_date, pinned_version_ref)
        if key in self._tracks:
            return self._tracks[key][0]
        result = self._read(pinned_version_ref, "M04", track.value)
        diags = self._check_common(result, pinned_version_ref, "M04", track.value, trade_date)
        d, p = result.descriptor, result.payload_view
        if not diags:
            problems = []
            if type(p) is not _TRACK_TYPES[track]:
                problems.append(f"payload type {type(p).__name__}")
            else:
                if d.target_scope_key != "MARKET_WIDE":
                    problems.append("target_scope_key != MARKET_WIDE")
                if d.subject_ref != M04_ARTIFACT_SUBJECT_REFS[track.value]:
                    problems.append("subject_ref mismatch")
                if d.contract_version != M04_CONTRACT_FROZEN or p.contract_version != M04_CONTRACT_FROZEN:
                    problems.append(f"M04 contract must be {M04_CONTRACT_FROZEN!r} (DRAFT rejected)")
                if d.digest_schema_version != M04_DIGEST_SCHEMA:
                    problems.append("digest schema mismatch")
                if m04_engine.compute_content_digest(p) != p.content_digest:
                    problems.append("M04 digest recompute mismatch")
                usable = p.artifact_status.value in ("COMPLETE", "PARTIAL")
                if p.directory_view is not None and self._expected_view is not None \
                        and p.directory_view != self._expected_view:
                    problems.append("directory_view drift vs M05/assembly view")
                if p.directory_view is None and usable:
                    problems.append("usable M04 track with directory_view=None")
            if problems:
                diags = [_diag("M06_PINNED_BINDING_INVALID_STAGE2", "; ".join(problems),
                               field=track.value,
                               key=(trade_date.isoformat(), pinned_version_ref))]
        if diags:
            raise Stage2M06Blocked(diags)
        self._tracks[key] = (p, d)
        return p

    def preload_window(self, *, evaluation_window: EvaluationWindow,
                       refs_by_date: Sequence[DailyM04PinnedRefs]) -> tuple[VerifiedTrack, ...]:
        """装配预检：30 ref 全部真 SAVED 才进引擎。任一缺失/未保存/绑定
        不符整单 BLOCKED（批复第8项），不让 216 态误吞缺日。"""
        by_date = {r.trade_date: r for r in refs_by_date}
        if set(by_date) != set(evaluation_window.trading_dates) \
                or len(refs_by_date) != len(evaluation_window.trading_dates):
            raise Stage2M06Blocked([_diag(
                "M06_WINDOW_BLOCKED_STAGE2",
                "refs_by_date must cover window 1-to-1; no fabricated refs",
                field="m04_pinned_refs_by_date")])
        failures: list[Diagnostic] = []
        verified: list[VerifiedTrack] = []
        for day in evaluation_window.trading_dates:
            r = by_date[day]
            for track, ref in (
                    (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, r.jyhf_event_ref),
                    (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, r.jiuyan_event_ref),
                    (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE,
                     r.jiuyan_industry_logic_ref)):
                try:
                    artifact = self.preload_m04_track(
                        track=track, trade_date=day, pinned_version_ref=ref)
                    verified.append((track, day, ref, artifact))
                except Stage2M06Blocked as blocked:
                    failures.extend(blocked.diagnostics)
        if failures:
            raise Stage2M06Blocked(failures)
        return tuple(verified)

    @property
    def m05_descriptor(self):
        return self._m05[2] if self._m05 else None

    def track_descriptor(self, track: M04EvidenceTrack, trade_date: date, ref: str):
        bound = self._tracks.get((track, trade_date, ref))
        return bound[1] if bound else None

    # -- M06UpstreamReadPort -------------------------------------------
    def read_pinned_m04_track(self, *, track, trade_date, pinned_version_ref, purpose):
        bound = self._tracks.get((track, trade_date, pinned_version_ref))
        if purpose != self._purpose or bound is None:
            return PinnedM04TrackReadResult(
                track=track, trade_date=trade_date, read_status=PinnedReadStatus.BLOCKED,
                save_status=None, pinned_version_ref=None, artifact=None,
                diagnostics=(_diag("M06_PINNED_NOT_PRELOADED_STAGE2",
                                   "track not assembly-bound by true pinned read, or purpose mismatch",
                                   field=track.value,
                                   key=(trade_date.isoformat(), pinned_version_ref)),))
        # 成功读零信息性诊断，避免污染正式摘要；上游状态原样在产物内。
        return PinnedM04TrackReadResult(
            track=track, trade_date=trade_date, read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED, pinned_version_ref=pinned_version_ref,
            artifact=bound[0], diagnostics=())

    def read_pinned_m05_candidate_set(self, *, pinned_version_ref, purpose):
        if purpose != self._purpose or self._m05 is None or self._m05[0] != pinned_version_ref:
            return PinnedM05CandidateReadResult(
                read_status=PinnedReadStatus.BLOCKED, save_status=None,
                pinned_version_ref=None, candidate_set=None,
                diagnostics=(_diag("M06_PINNED_NOT_PRELOADED_STAGE2",
                                   "M05 not assembly-bound by true pinned read, or purpose mismatch",
                                   field="m05_pinned_version_ref", key=(pinned_version_ref,)),))
        return PinnedM05CandidateReadResult(
            read_status=PinnedReadStatus.COMPLETE, save_status=SaveStatus.SAVED,
            pinned_version_ref=pinned_version_ref, candidate_set=self._m05[1],
            diagnostics=())

    def read_live_mainline_scope(self, *, mainline_id, snapshot_version, trade_date, purpose):
        return LiveMainlineScopeReadResult(
            read_status=ArtifactStatus.BLOCKED, echoed_snapshot_version=None,
            trade_date=None, cutoff_at=None, read_semantics=READ_SEMANTICS_PHASE1A,
            is_verified_legal_empty=None, record=None,
            diagnostics=(_diag("M06_LIVE_SCOPE_UNAVAILABLE",
                               "LIVE_SCOPE not authorized/touched in stage 2",
                               field="m12_live_snapshot_version",
                               key=(mainline_id, snapshot_version)),))

    def verify_workshop_l1_roots(self, *, member_root_ids, l1_verification_refs,
                                 cutoff_at, purpose):
        return WorkshopL1ProofReadResult(
            read_status=ArtifactStatus.BLOCKED, directory_view=None, entries=(),
            diagnostics=(_diag("M06_L1_VERIFICATION_INVALID",
                               "workshop positive supply not enabled in stage 2 (OPEN-M06-08)",
                               field="l1_verification_refs"),))


# ---------------------------------------------------------------------------
# 窗口 / scope / 候选编排（B5/C5）
# ---------------------------------------------------------------------------


def build_m06_window(m01: Any, *, trade_date: date, purpose: str,
                     lookback_days: int = CALENDAR_LOOKBACK_DAYS,
                     ) -> tuple[EvaluationWindow, tuple[Diagnostic, ...]]:
    """SSE 日历含 T 共 10 交易日（批复第8项）。T 非开市/不足 10 日/重复/
    窗口内日历诊断即整跑 BLOCKED；SSE 非全市场已证明，披露由装配根
    limitations 承载（§4）。日期不硬编码。"""
    result = m01.read_calendar(
        exchange="SSE", start_date=trade_date - timedelta(days=lookback_days),
        end_date=trade_date, purpose=purpose)
    return window_from_calendar_rows(
        result.rows, result.diagnostics, trade_date=trade_date,
        lookback_days=lookback_days)


def window_from_calendar_rows(
    rows_in, diagnostics_in, *, trade_date: date,
    lookback_days: int = CALENDAR_LOOKBACK_DAYS,
) -> tuple[EvaluationWindow, tuple[Diagnostic, ...]]:
    """纯窗口定版（真 CalendarRow 行；build_m06_window 的全部判据）。"""
    rows = list(rows_in)
    calendar_diagnostics = tuple(diagnostics_in)
    if any(r.exchange != "SSE" for r in rows):
        raise Stage2M06Blocked([_diag("M06_WINDOW_BLOCKED_STAGE2",
                                      "non-SSE calendar rows", field="read_calendar")])
    open_days = sorted({r.trade_date for r in rows if r.is_open and r.trade_date <= trade_date})
    if len([r for r in rows if r.is_open]) != len({r.trade_date for r in rows if r.is_open}):
        raise Stage2M06Blocked([_diag("M06_WINDOW_BLOCKED_STAGE2",
                                      "duplicate calendar open days", field="read_calendar")])
    if not open_days or open_days[-1] != trade_date:
        raise Stage2M06Blocked([_diag(
            "M06_WINDOW_BLOCKED_STAGE2", f"T={trade_date} is not an SSE open day in read",
            field="read_calendar", key=(trade_date.isoformat(),)),
            *calendar_diagnostics])
    if len(open_days) < WINDOW_TRADING_DAYS:
        raise Stage2M06Blocked([_diag(
            "M06_WINDOW_BLOCKED_STAGE2",
            f"only {len(open_days)} SSE open days in {lookback_days}d lookback; no shrink",
            field="read_calendar"), *calendar_diagnostics])
    window_days = tuple(open_days[-WINDOW_TRADING_DAYS:])
    affecting = []
    for d in calendar_diagnostics:
        key_dates = [k for k in (d.key or ()) if isinstance(k, date)]
        if not key_dates or any(window_days[0] <= k <= trade_date for k in key_dates):
            affecting.append(d)
    if affecting:
        raise Stage2M06Blocked([_diag(
            "M06_WINDOW_BLOCKED_STAGE2",
            "calendar diagnostics affect window (excluded rows may shift window)",
            field="read_calendar"), *affecting])
    return (EvaluationWindow(start_date=window_days[0], end_date=trade_date,
                             trading_dates=window_days),
            tuple(calendar_diagnostics))


def derive_l1_verification_refs(
    *, candidate_set: FixedCandidateSet, cluster: CandidateCluster,
    m05_pinned_version_ref: str,
) -> tuple[str, ...]:
    """l1_verification_refs 生产派生（单一纯函数，交付登记）：逐
    RawHotspotRef 绑 M05 pinned ref + 双快照 content_hash + batch +
    raw subject + verified root + mapping_paths 摘要。未核根/根不在
    成员集/无 refs 即该候选 BLOCKED，不手填不造 ref。"""
    view = candidate_set.directory_view
    refs = cluster.aggregation_evidence.raw_hotspot_refs
    if view is None or not refs:
        raise Stage2M06Blocked([_diag(
            "M06_L1_VERIFICATION_INVALID", "directory_view or raw_hotspot_refs missing",
            field="l1_verification_refs", key=(cluster.representative_root_id,))])
    out = []
    for r in refs:
        if r.verified_l1_root_id is None or r.verified_l1_root_id not in cluster.member_root_ids:
            raise Stage2M06Blocked([_diag(
                "M06_L1_VERIFICATION_INVALID",
                f"raw hotspot {r.raw_subject_key!r} verified root "
                f"{r.verified_l1_root_id!r} not in member roots",
                field="l1_verification_refs", key=(cluster.representative_root_id,))])
        paths_sha = hashlib.sha256(json.dumps(
            [list(p) for p in r.mapping_paths], ensure_ascii=False,
            separators=(",", ":")).encode("utf-8")).hexdigest()
        out.append(
            f"{m05_pinned_version_ref}#l1:{view.catalog.content_hash}:"
            f"{view.taxonomy.content_hash}:{r.batch_id}:{r.raw_subject_key}:"
            f"{r.verified_l1_root_id}:{paths_sha}")
    return tuple(sorted(set(out)))


def build_m05_scope_ref(*, candidate_set: FixedCandidateSet, cluster: CandidateCluster,
                        m05_pinned_version_ref: str) -> LegalResearchScopeRef:
    return LegalResearchScopeRef(
        scope_source_type=ScopeSourceType.M05_CANDIDATE,
        scope_version=candidate_set.candidate_set_version,
        representative_root_id=cluster.representative_root_id,
        member_root_ids=tuple(sorted(cluster.member_root_ids)),
        mainline_id=cluster.resolved_mainline_id,
        m05_pinned_version_ref=m05_pinned_version_ref,
        m05_candidate_set_version=candidate_set.candidate_set_version,
        m05_identity_classification=cluster.identity_classification,
        l1_verification_refs=derive_l1_verification_refs(
            candidate_set=candidate_set, cluster=cluster,
            m05_pinned_version_ref=m05_pinned_version_ref))


def split_candidates(candidate_set: FixedCandidateSet,
                     ) -> tuple[tuple[CandidateCluster, ...], tuple[CandidateCluster, ...],
                                tuple[CandidateCluster, ...]]:
    """(eligible, live, other)。768/4 是实测锚不是判据，禁硬编码；
    Live 单列不触、不冒充 UNKNOWN、不从分母消失。"""
    eligible, live, other = [], [], []
    for c in candidate_set.candidates:
        if (c.identity_classification in (IdentityClassification.FIRST_TIME,
                                          IdentityClassification.HISTORICAL_RESTART)
                and c.downstream_dispatch_eligibility
                is DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION):
            eligible.append(c)
        elif c.identity_classification is IdentityClassification.LIVE_EXISTING:
            live.append(c)
        else:
            other.append(c)
    key = lambda c: c.representative_root_id  # noqa: E731
    return tuple(sorted(eligible, key=key)), tuple(sorted(live, key=key)), \
        tuple(sorted(other, key=key))


@dataclass(frozen=True)
class M06CandidateRunRecord:
    representative_root_id: str
    identity_classification: IdentityClassification
    request: IndustryLogicEvalRequest | None
    output: IndustryLogicEvalRunOutput | None
    blocked_diagnostics: tuple[Diagnostic, ...] = ()


def run_m06_formal_candidates(
    *, upstream: M12M06UpstreamAdapter, saver: "M12M06SaveAdapter | None",
    shadow_context: shadow.ExecutionContext, evaluation_window: EvaluationWindow,
    refs_by_date: Sequence[DailyM04PinnedRefs], candidate_set: FixedCandidateSet,
    m05_pinned_version_ref: str, run_id: str, purpose: str, cutoff_at: datetime,
    trade_date: date, persist_to_m12: bool = True,
) -> tuple[M06CandidateRunRecord, ...]:
    """逐 eligible 正式 M 腿：无 semantic port/grant/verifier（S 腿
    NOT_ENABLED），contract 显式冻结，evaluation_version=None。
    前置：upstream 已 preload M05 + 窗口 30 ref（未绑引擎读口 BLOCKED，
    但装配根应先 preload_window 整单预检）。逐候选失败隔离。"""
    if len(evaluation_window.trading_dates) != WINDOW_TRADING_DAYS:
        raise Stage2M06Blocked([_diag(
            "M06_WINDOW_BLOCKED_STAGE2",
            f"window must be {WINDOW_TRADING_DAYS} trading days incl. T",
            field="evaluation_window")])
    eligible, _live, _other = split_candidates(candidate_set)
    records = []
    for cluster in eligible:
        try:
            scope = build_m05_scope_ref(
                candidate_set=candidate_set, cluster=cluster,
                m05_pinned_version_ref=m05_pinned_version_ref)
        except Stage2M06Blocked as blocked:
            records.append(M06CandidateRunRecord(
                cluster.representative_root_id, cluster.identity_classification,
                None, None, blocked.diagnostics))
            continue
        request = IndustryLogicEvalRequest(
            trade_date=trade_date, cutoff_at=cutoff_at,
            evaluation_window=evaluation_window, scope_ref=scope,
            m04_pinned_refs_by_date=tuple(refs_by_date), run_id=run_id,
            purpose=purpose, read_semantics=READ_SEMANTICS_PHASE1A,
            strict_pit=False, m_leg_rule_version=M06_M_LEG_RULE_VERSION,
            contract_version=CONTRACT_VERSION_FROZEN, evaluation_version=None,
            persist_to_m12=persist_to_m12)
        output = evaluate_industry_logic(
            request, upstream_port=upstream, semantic_port=None,
            handover_port=saver, m12_context=shadow_context,
            parent_version_ref=None)
        records.append(M06CandidateRunRecord(
            cluster.representative_root_id, cluster.identity_classification,
            request, output))
    return tuple(records)


# ---------------------------------------------------------------------------
# 保存适配（正式 F 路径 + 研究独立 kind）
# ---------------------------------------------------------------------------


class M12M06SaveAdapter:
    """真 M12 RW 保存 + F-04 pinned 回读。正式面复用引擎影子映射派生，
    逐字段转真实、补 target 与 HANDOVER_EDGES_NOT_ISSUED_STAGE2；
    F5 等 NOT_ATTEMPTED 路径引擎根本不调本适配（照 F 路径保存面）。"""

    def __init__(self, service: Any, *, real_context: real.ExecutionContext,
                 shadow_context: shadow.ExecutionContext):
        self._service = service
        self._real_context = real_context
        self._shadow_context = shadow_context
        self.receipts: dict[str, Any] = {}   # natural key -> 真回执（含 persisted_at）
        self.readbacks: dict[str, Any] = {}

    def _save_and_readback(self, request: real.ArtifactSaveRequest):
        receipt = self._service.save_artifact(request)
        self.receipts[request.natural_version_key] = receipt
        if receipt.save_status is not SaveStatus.SAVED:
            return receipt, _cross(receipt.diagnostics)
        readback = self._service.read_pinned_asset(real.PinnedAssetReadRequest(
            context=self._real_context, operation_channel=real.OperationChannel.READ_PINNED,
            pinned_version_ref=receipt.pinned_version_ref,
            expected_asset_category=real.AssetCategory.CORE_AUTHORITATIVE,
            expected_authority_class=real.AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            expected_producer_module=M06_PRODUCER_MODULE,
            expected_artifact_kind=request.artifact_kind))
        self.readbacks[request.natural_version_key] = readback
        d, p = readback.descriptor, readback.payload_view
        ok = (readback.read_status is ArtifactStatus.COMPLETE
              and readback.save_status is SaveStatus.SAVED and d is not None
              and d.persisted_at == receipt.persisted_at
              and d.target_scope_key == request.target_scope_key
              and d.subject_ref == request.subject_ref
              and d.content_digest == request.content_digest
              and d.natural_version_key == request.natural_version_key
              and tuple(d.upstream_pinned_refs) == tuple(request.upstream_pinned_refs)
              and p == request.payload_envelope)
        if not ok:
            return None, (*_cross(readback.diagnostics), _diag(
                "M06_M12_SAVE_FAILED",
                "F-04 pinned readback mismatch (persisted_at/payload/descriptor)",
                field="pinned_version_ref", key=(request.natural_version_key,)))
        return receipt, _cross(receipt.diagnostics)

    def save_industry_logic_result(self, result: IndustryLogicEvaluationResult, *,
                                   m12_context, evidence_refs, upstream_pinned_refs,
                                   handover_edges=(), parent_version_ref=None,
                                   ) -> M06HandoverReceipt:
        def _failed(diags, code="M06_M12_SAVE_FAILED"):
            return M06HandoverReceipt(SaveStatus.SAVE_FAILED, None, None,
                                      error_code=code, diagnostics=tuple(diags))
        if result.contract_version != CONTRACT_VERSION_FROZEN:
            return _failed([_diag(
                "M06_CONTRACT_VERSION_DRAFT_REJECTED_STAGE2",
                f"contract_version {result.contract_version!r} != frozen "
                f"{CONTRACT_VERSION_FROZEN!r}; DRAFT rejected (stage-2 registration)",
                field="contract_version")],
                "M06_CONTRACT_VERSION_DRAFT_REJECTED_STAGE2")
        if handover_edges != ():
            return _failed([_diag("M06_M12_SAVE_FAILED",
                                  "stage-2 handover_edges must be empty",
                                  field="handover_edges")])
        pair = verify_context_pair(m12_context, self._real_context)
        if pair or m12_context != self._shadow_context:
            return _failed(pair or [_diag("M06_M12_SAVE_FAILED",
                                          "shadow context is not assembly-bound",
                                          field="m12_context")])
        if tuple(sorted(set(upstream_pinned_refs))) != derive_m06_upstream_pinned_refs(result):
            return _failed([_diag("M06_M12_SAVE_FAILED",
                                  "upstream_pinned_refs not full M05+window set",
                                  field="upstream_pinned_refs")])
        shadow_request = build_m12_artifact_save_request(
            result=result, m12_context=m12_context, evidence_refs=evidence_refs,
            upstream_pinned_refs=upstream_pinned_refs, handover_edges=(),
            parent_version_ref=parent_version_ref)
        request = _real_save_request(
            shadow_request, context=self._real_context,
            target_scope_key=result.scope_ref.representative_root_id,
            extra_limitations=(HANDOVER_EDGES_LIMITATION,
                               "FORMAL_S_LEG_NOT_ENABLED_STAGE2",
                               "SSE_CALENDAR_NOT_PROVEN_FULL_MARKET"))
        receipt, diags = self._save_and_readback(request)
        if receipt is None or receipt.save_status is not SaveStatus.SAVED:
            code = getattr(receipt, "error_code", None) or "M06_M12_SAVE_FAILED"
            return _failed(diags, code)
        return M06HandoverReceipt(
            SaveStatus.SAVED, receipt.pinned_version_ref, receipt.echoed_content_digest,
            idempotent_reused=receipt.idempotent_reused, diagnostics=diags)

    def save_research_evaluation(self, product: IndustryLogicResearchEvaluation):
        """研究保存：同 CORE 类别独立 kind/自然键；返回 (真回执|None, 诊断)。"""
        verified = compute_research_content_digest(product)
        if verified != product.content_digest:
            return None, (_diag("M06_RESEARCH_SAVE_FAILED_STAGE2",
                                "research digest recompute mismatch",
                                field="content_digest"),)
        natural = derive_research_natural_version_key(product, verified_digest=verified)
        upstream = tuple(sorted({*product.m04_pinned_refs,
                                 product.scope_ref.m05_pinned_version_ref}))
        evidence = [real.EvidenceRef(
            evidence_id=f"m06-research-ev:upstream:{ref}",
            source_system="M12_PINNED", source_original_id=ref,
            cutoff_at=product.cutoff_at, source_quality="PARTIAL",
            adapter_or_rule_version=ADAPTER_VERSION,
            license_and_retention_class="INTERNAL_CORE_RESEARCH",
            snapshot_or_stable_ref=ref,
            verification_limit_note="research-isolated; unconfirmed candidate evidence")
            for ref in upstream]
        evidence.append(real.EvidenceRef(
            evidence_id=f"m06-research-ev:draft:{product.draft_file_sha256}",
            source_system="CONTROLLED_DRAFT_FIXED_ASSET",
            source_original_id=product.draft_file_sha256,
            cutoff_at=product.cutoff_at, source_quality="PARTIAL",
            adapter_or_rule_version=ADAPTER_VERSION,
            license_and_retention_class="INTERNAL_CORE_RESEARCH",
            snapshot_or_stable_ref=product.evidence_ref_set_digest,
            content_hash=product.draft_file_sha256,
            verification_limit_note="file-pinned + deterministic validation only; "
                                    "no cryptographic authorization (OPEN-M06-07)"))
        request = real.ArtifactSaveRequest(
            context=self._real_context, operation_channel=real.OperationChannel.RW_SAVE,
            target_write_port=real.WritePortKind.RW,
            asset_category=real.AssetCategory.CORE_AUTHORITATIVE,
            authority_class=real.AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
            producer_module=M06_PRODUCER_MODULE,
            artifact_kind=M06_RESEARCH_ARTIFACT_KIND, natural_version_key=natural,
            subject_ref=derive_m06_subject_ref(product.scope_ref),
            target_scope_key=product.scope_ref.representative_root_id,
            trade_date=product.trade_date, cutoff_at=product.cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A,
            contract_version=product.contract_version, rule_version=product.rule_version,
            digest_schema_version=M06_RESEARCH_DIGEST_SCHEMA_VERSION,
            content_digest=product.content_digest, artifact_status=product.artifact_status,
            digest_publish_eligibility=product.digest_publish_eligibility,
            payload_envelope=product,
            evidence_refs=tuple(sorted(evidence, key=lambda e: e.evidence_id)),
            upstream_pinned_refs=upstream, handover_edges=(),
            scope_version=product.scope_ref.scope_version,
            parameter_version=f"RESEARCH_AGENT:{product.judge_id}:{product.judge_rule_version}",
            limitations_and_open_disclosures=tuple(sorted({
                *RESEARCH_LIMITATIONS, *(d.code for d in product.diagnostics)})))
        return self._save_and_readback(request)


# ---------------------------------------------------------------------------
# M12 verifier 归属清单（供子任务 A 在 m12_collaboration 注册时调用/复刻；
# 枚举比 .value，摘要调真实 compute，自然键在重算后独立派生）
# ---------------------------------------------------------------------------


def _problems(pairs) -> list[tuple[str, str]]:
    return [(n, f"{n}: {a!r} != {b!r}") for n, a, b in pairs if a != b]


def m06_formal_attribution_problems(request, p: IndustryLogicEvaluationResult,
                                    ) -> list[tuple[str, str]]:
    out = _problems([
        ("artifact_kind", request.artifact_kind, M06_ARTIFACT_KIND),
        ("subject_ref", request.subject_ref, derive_m06_subject_ref(p.scope_ref)),
        ("target_scope_key", request.target_scope_key, p.scope_ref.representative_root_id),
        ("contract_version", request.contract_version, CONTRACT_VERSION_FROZEN),
        ("payload.contract_version", p.contract_version, CONTRACT_VERSION_FROZEN),
        ("rule_version", request.rule_version, p.m_leg_rule_version),
        ("digest_schema_version", request.digest_schema_version, DIGEST_SCHEMA_VERSION),
        ("trade_date", request.trade_date, p.trade_date),
        ("cutoff_at", request.cutoff_at, p.cutoff_at),
        ("artifact_status", request.artifact_status.value, p.artifact_status.value),
        ("digest_publish", request.digest_publish_eligibility.value,
         p.digest_publish_eligibility.value),
        ("natural_version_key", request.natural_version_key, p.evaluation_version),
        ("scope_version", request.scope_version, p.scope_ref.scope_version),
        ("upstream_pinned_refs", tuple(sorted(set(request.upstream_pinned_refs))),
         derive_m06_upstream_pinned_refs(p)),
        ("handover_edges", tuple(request.handover_edges), ()),
    ])
    if p.scope_ref.scope_source_type is ScopeSourceType.WORKSHOP_SPECIFIED:
        out.append(("scope_ref", "workshop RW save unfrozen (OPEN-M06-08)"))
    if p.s_leg_producer_authority.authority_kind is SlegAuthorityKind.NOT_ENABLED \
            and request.parameter_version is not None:
        out.append(("parameter_version", "S-leg NOT_ENABLED requires None"))
    if HANDOVER_EDGES_LIMITATION not in request.limitations_and_open_disclosures:
        out.append(("limitations", f"missing {HANDOVER_EDGES_LIMITATION}"))
    return out


def m06_research_attribution_problems(request, p: IndustryLogicResearchEvaluation,
                                      ) -> list[tuple[str, str]]:
    verified = compute_research_content_digest(p)
    out = _problems([
        ("artifact_kind", request.artifact_kind, M06_RESEARCH_ARTIFACT_KIND),
        ("subject_ref", request.subject_ref, derive_m06_subject_ref(p.scope_ref)),
        ("target_scope_key", request.target_scope_key, p.scope_ref.representative_root_id),
        ("contract_version", request.contract_version, CONTRACT_VERSION_FROZEN),
        ("rule_version", request.rule_version, p.rule_version),
        ("digest_schema_version", request.digest_schema_version,
         M06_RESEARCH_DIGEST_SCHEMA_VERSION),
        ("trade_date", request.trade_date, p.trade_date),
        ("cutoff_at", request.cutoff_at, p.cutoff_at),
        ("artifact_status", request.artifact_status.value, p.artifact_status.value),
        ("digest_publish", request.digest_publish_eligibility.value, "WITHHELD"),
        ("natural_version_key", request.natural_version_key,
         derive_research_natural_version_key(p, verified_digest=verified)),
        ("scope_version", request.scope_version, p.scope_ref.scope_version),
        ("upstream_pinned_refs", tuple(sorted(set(request.upstream_pinned_refs))),
         tuple(sorted({*p.m04_pinned_refs, p.scope_ref.m05_pinned_version_ref}))),
        ("handover_edges", tuple(request.handover_edges), ()),
        ("evidence_ref_set_digest", p.evidence_ref_set_digest,
         compute_evidence_ref_set_digest(
             evaluation_window=p.evaluation_window, scope_ref=p.scope_ref,
             m04_pinned_refs=p.m04_pinned_refs,
             research_evidence_catalog=p.research_evidence_catalog,
             research_audit_catalog=p.research_audit_catalog)),
    ])
    ok, codes, _diags = validate_research_draft(
        draft=p.draft, research_evidence_catalog=p.research_evidence_catalog,
        research_audit_catalog=p.research_audit_catalog)
    if not ok:
        out.append(("draft", f"research draft validation failed: {codes}"))
    for item in RESEARCH_LIMITATIONS:
        if item not in request.limitations_and_open_disclosures:
            out.append(("limitations", f"missing {item}"))
    return out


# ---------------------------------------------------------------------------
# 研究证据包 / draft 固定资产载入（B6，批复第10项四绑定）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ResearchPack:
    request: IndustryLogicEvalRequest
    formal_evaluation_version: str | None
    formal_artifact_status: ArtifactStatus
    formal_pinned_version_ref: str | None
    m04_pinned_refs: tuple[str, ...]
    research_evidence_catalog: tuple[ResearchEvidenceRef, ...]
    research_audit_catalog: tuple[ResearchAuditRef, ...]
    evidence_ref_set_digest: str
    claim_texts: Mapping[str, str]  # evidence_ref_id -> claim_text（仅给判定者读）


def prepare_research_pack(*, record: M06CandidateRunRecord,
                          verified_tracks: Sequence[VerifiedTrack]) -> ResearchPack:
    if record.request is None or record.output is None or record.output.result is None:
        raise Stage2M06Blocked(record.blocked_diagnostics or [_diag(
            "M06_RESEARCH_DRAFT_INVALID_STAGE2", "no formal result to bind research pack",
            field="formal_result", key=(record.representative_root_id,))])
    request, result = record.request, record.output.result
    citable, audit = project_research_catalogs(
        scope_ref=request.scope_ref, verified_tracks=verified_tracks)
    texts: dict[str, str] = {}
    by_claim = {}
    for track, day, _ref, artifact in verified_tracks:
        records = []
        if isinstance(artifact, JiuyanEventEvidenceArtifact):
            records = artifact.candidate_queue
        elif isinstance(artifact, JiuyanIndustryLogicEvidenceArtifact):
            records = artifact.candidate_dataset
        for rec in records:
            by_claim[(track, day, rec.claim_id)] = rec.claim_text
    for ev in citable:
        texts[ev.evidence_ref_id] = by_claim[(ev.source_track, ev.trade_date, ev.claim_id)]
    m04_refs = tuple(sorted({ref for _t, _d, ref, _a in verified_tracks}))
    return ResearchPack(
        request=request, formal_evaluation_version=result.evaluation_version,
        formal_artifact_status=result.artifact_status,
        formal_pinned_version_ref=record.output.pinned_version_ref,
        m04_pinned_refs=m04_refs, research_evidence_catalog=citable,
        research_audit_catalog=audit,
        evidence_ref_set_digest=compute_evidence_ref_set_digest(
            evaluation_window=request.evaluation_window, scope_ref=request.scope_ref,
            m04_pinned_refs=m04_refs, research_evidence_catalog=citable,
            research_audit_catalog=audit),
        claim_texts=texts)


def research_pack_json(pack: ResearchPack) -> dict[str, Any]:
    """给 Julia 本人读的证据包（脚本不判定、不调 LLM）。"""
    from engines.theme_engine.m06_research import _jsonable
    return {
        "schema": "M06-RESEARCH-PACK-v1",
        "evidence_ref_set_digest": pack.evidence_ref_set_digest,
        "evaluation_window": _jsonable(pack.request.evaluation_window),
        "scope_ref": _jsonable(pack.request.scope_ref),
        "formal_evaluation_version": pack.formal_evaluation_version,
        "formal_artifact_status": pack.formal_artifact_status.value,
        "formal_pinned_version_ref": pack.formal_pinned_version_ref,
        "m04_pinned_refs": list(pack.m04_pinned_refs),
        "research_evidence_catalog": [
            {**_jsonable(ev), "claim_text": pack.claim_texts[ev.evidence_ref_id]}
            for ev in pack.research_evidence_catalog],
        "research_audit_catalog": _jsonable(pack.research_audit_catalog),
        "draft_envelope_schema": M06_RESEARCH_DRAFT_ENVELOPE_SCHEMA,
    }


def draft_path_for(directory: str | Path, representative_root_id: str) -> Path:
    return Path(directory) / f"m06-research-draft-{representative_root_id}.json"


_ENVELOPE_KEYS = {"schema", "judge_id", "judge_rule_version", "evidence_ref_set_digest",
                  "evaluation_window", "scope", "source_sha_verifications", "draft"}
_DRAFT_KEYS = {f.name for f in fields(SlegSemanticDraft)}


def _strict_keys(obj: Any, expected: set[str], label: str) -> dict:
    if not isinstance(obj, dict) or set(obj) != expected:
        raise ValueError(f"{label} keys {sorted(obj) if isinstance(obj, dict) else type(obj)} "
                         f"!= {sorted(expected)}")
    return obj


def _decode_draft(raw: Any) -> SlegSemanticDraft:
    d = _strict_keys(raw, _DRAFT_KEYS, "draft")

    def _enum(cls, value, *, optional=True):
        if value is None and optional:
            return None
        return cls(value)  # 非法值抛 ValueError，不补默认

    def _refs(value, label):
        if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise ValueError(f"{label} must be list[str]")
        return tuple(value)

    polarity = []
    for item in d["evidence_polarity_assessments"]:
        item = _strict_keys(item, {"evidence_ref_id", "polarity"}, "polarity")
        polarity.append(EvidencePolarityAssessment(
            item["evidence_ref_id"], EvidencePolarity(item["polarity"])))
    diagnostics = []
    for item in d["diagnostics"]:
        item = _strict_keys(item, {"code", "message", "field", "key"}, "diagnostic")
        diagnostics.append(Diagnostic(
            code=item["code"], message=item["message"], field=item["field"],
            key=tuple(item["key"]) if item["key"] is not None else None))
    return SlegSemanticDraft(
        status=_enum(ArtifactStatus, d["status"], optional=False),
        logic_state=_enum(LogicState, d["logic_state"]),
        logic_level=_enum(LogicLevel, d["logic_level"]),
        line_classification=_enum(LineClassification, d["line_classification"]),
        logic_type=d["logic_type"],
        evidence_polarity_assessments=tuple(polarity),
        supporting_evidence_refs=_refs(d["supporting_evidence_refs"], "supporting"),
        counter_evidence_refs=_refs(d["counter_evidence_refs"], "counter"),
        counter_evidence_sufficiency=_enum(
            CounterEvidenceSufficiency, d["counter_evidence_sufficiency"]),
        counter_evidence_sufficiency_rationale=d["counter_evidence_sufficiency_rationale"],
        has_pro_con_conflict=d["has_pro_con_conflict"],
        conflict_summary=d["conflict_summary"],
        drivers_and_cohesion=d["drivers_and_cohesion"],
        causality_summary=d["causality_summary"],
        reasoning_summary=d["reasoning_summary"],
        line_classification_rationale=d["line_classification_rationale"],
        calls_consumed=d["calls_consumed"], diagnostics=tuple(diagnostics))


@dataclass(frozen=True)
class LoadedResearchDraft:
    draft: SlegSemanticDraft
    draft_file_sha256: str
    judge_id: str
    judge_rule_version: str
    source_sha_verifications: tuple[JiuyanSourceShaVerification, ...]


def load_research_draft(path: str | Path, *, pack: ResearchPack,
                        expected_file_sha256: str | None = None) -> LoadedResearchDraft:
    """字节 SHA -> 严格解码 -> 四绑定（文件 SHA/证据集摘要/窗口/scope）
    -> 研究校验。未知/缺字段、类型漂移、任一绑定不符全部拒识。"""
    raw_bytes = Path(path).read_bytes()
    file_sha = hashlib.sha256(raw_bytes).hexdigest()
    problems: list[str] = []
    if expected_file_sha256 is not None and file_sha != expected_file_sha256:
        problems.append("draft file SHA-256 != manifest expected")
    try:
        envelope = _strict_keys(json.loads(raw_bytes.decode("utf-8")),
                                _ENVELOPE_KEYS, "envelope")
        if envelope["schema"] != M06_RESEARCH_DRAFT_ENVELOPE_SCHEMA:
            problems.append(f"envelope schema {envelope['schema']!r}")
        if envelope["evidence_ref_set_digest"] != pack.evidence_ref_set_digest:
            problems.append("evidence_ref_set_digest binding mismatch")
        window = _strict_keys(envelope["evaluation_window"],
                              {"start_date", "end_date", "trading_dates"}, "window")
        expected_window = {
            "start_date": pack.request.evaluation_window.start_date.isoformat(),
            "end_date": pack.request.evaluation_window.end_date.isoformat(),
            "trading_dates": [d.isoformat()
                              for d in pack.request.evaluation_window.trading_dates]}
        if window != expected_window:
            problems.append("evaluation_window binding mismatch")
        scope = _strict_keys(envelope["scope"],
                             {"representative_root_id", "member_root_ids", "scope_version",
                              "m05_pinned_version_ref"}, "scope")
        sr = pack.request.scope_ref
        if scope != {"representative_root_id": sr.representative_root_id,
                     "member_root_ids": list(sr.member_root_ids),
                     "scope_version": sr.scope_version,
                     "m05_pinned_version_ref": sr.m05_pinned_version_ref}:
            problems.append("scope binding mismatch")
        verifications = []
        for item in envelope["source_sha_verifications"]:
            item = _strict_keys(item, {f.name for f in fields(JiuyanSourceShaVerification)},
                                "source_sha_verification")
            verifications.append(JiuyanSourceShaVerification(
                **{**item, "trade_date": date.fromisoformat(item["trade_date"])}))
        draft = _decode_draft(envelope["draft"])
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise Stage2M06Blocked([_diag(
            "M06_RESEARCH_DRAFT_INVALID_STAGE2", f"strict draft decode failed: {exc}",
            field="draft", key=(str(path),))]) from exc
    citable_batches = {(ev.trade_date, ev.batch_id) for ev in pack.research_evidence_catalog}
    verified_batches = {(v.trade_date, v.batch_id) for v in verifications}
    if not citable_batches <= verified_batches:
        problems.append(f"source SHA verifications missing batches "
                        f"{sorted(citable_batches - verified_batches)}")
    ok, codes, diags = validate_research_draft(
        draft=draft, research_evidence_catalog=pack.research_evidence_catalog,
        research_audit_catalog=pack.research_audit_catalog)
    if problems or not ok:
        raise Stage2M06Blocked([
            *([_diag("M06_RESEARCH_DRAFT_INVALID_STAGE2", "; ".join(problems),
                     field="draft", key=(str(path),))] if problems else []),
            *diags])
    return LoadedResearchDraft(
        draft=draft, draft_file_sha256=file_sha, judge_id=envelope["judge_id"],
        judge_rule_version=envelope["judge_rule_version"],
        source_sha_verifications=tuple(verifications))


@dataclass(frozen=True)
class ResearchRunRecord:
    representative_root_id: str
    state: str  # SAVED / DRAFT_ABSENT / BLOCKED / SAVE_FAILED
    product: IndustryLogicResearchEvaluation | None
    pinned_version_ref: str | None
    diagnostics: tuple[Diagnostic, ...] = ()
    evidence_count: int = 0
    evidence_ref_set_digest: str | None = None


def run_research_for_candidate(
    *, pack: ResearchPack, draft_path: str | Path | None,
    saver: M12M06SaveAdapter | None, expected_file_sha256: str | None = None,
) -> ResearchRunRecord:
    """无 draft 固定资产 -> 如实缺席登记（DRAFT_ABSENT），不造判定/UNKNOWN
    产物；有 draft -> 四绑定+校验+组装+（saver 给定时）真保存回读。"""
    rep = pack.request.scope_ref.representative_root_id
    base = dict(evidence_count=len(pack.research_evidence_catalog),
                evidence_ref_set_digest=pack.evidence_ref_set_digest)
    if draft_path is None or not Path(draft_path).is_file():
        return ResearchRunRecord(
            rep, "DRAFT_ABSENT", None, None,
            (_diag("M06_RESEARCH_DRAFT_ABSENT_STAGE2",
                   "no controlled draft fixed asset; research product absent, "
                   "no judgment fabricated", field="draft", key=(rep,)),), **base)
    try:
        loaded = load_research_draft(draft_path, pack=pack,
                                     expected_file_sha256=expected_file_sha256)
    except Stage2M06Blocked as blocked:
        return ResearchRunRecord(rep, "BLOCKED", None, None, blocked.diagnostics, **base)
    product = assemble_research_evaluation(
        trade_date=pack.request.trade_date, cutoff_at=pack.request.cutoff_at,
        evaluation_window=pack.request.evaluation_window,
        scope_ref=pack.request.scope_ref, m04_pinned_refs=pack.m04_pinned_refs,
        formal_evaluation_version=pack.formal_evaluation_version,
        formal_artifact_status=pack.formal_artifact_status,
        formal_pinned_version_ref=pack.formal_pinned_version_ref,
        research_evidence_catalog=pack.research_evidence_catalog,
        research_audit_catalog=pack.research_audit_catalog,
        evidence_ref_set_digest=pack.evidence_ref_set_digest,
        draft=loaded.draft, draft_file_sha256=loaded.draft_file_sha256,
        judge_id=loaded.judge_id, judge_rule_version=loaded.judge_rule_version,
        source_sha_verifications=loaded.source_sha_verifications)
    if saver is None:
        return ResearchRunRecord(rep, "BLOCKED", product, None,
                                 (_diag("M06_RESEARCH_SAVE_FAILED_STAGE2",
                                        "saver not supplied; product assembled only",
                                        field="saver", key=(rep,)),), **base)
    receipt, diags = saver.save_research_evaluation(product)
    if receipt is None or receipt.save_status is not SaveStatus.SAVED:
        return ResearchRunRecord(rep, "SAVE_FAILED", product, None, diags, **base)
    return ResearchRunRecord(rep, "SAVED", product, receipt.pinned_version_ref,
                             diags, **base)


__all__ = [
    "ADAPTER_VERSION", "CALENDAR_LOOKBACK_DAYS", "HANDOVER_EDGES_LIMITATION",
    "LoadedResearchDraft", "M06CandidateRunRecord", "M12M06SaveAdapter",
    "M12M06UpstreamAdapter", "RESEARCH_LIMITATIONS", "ResearchPack",
    "ResearchRunRecord", "Stage2M06Blocked", "WINDOW_TRADING_DAYS",
    "build_m05_scope_ref", "build_m06_window", "cross_boundary_diagnostic",
    "derive_l1_verification_refs", "draft_path_for", "load_research_draft",
    "m06_formal_attribution_problems", "m06_research_attribution_problems",
    "make_m06_contexts", "prepare_research_pack", "research_pack_json",
    "run_m06_formal_candidates", "run_research_for_candidate",
    "split_candidates", "verify_context_pair", "window_from_calendar_rows",
]
