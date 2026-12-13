"""M06 阶段2研究隔离面（纯函数，13项批复第9/10项）。

职责只限：从已核 M04 三轨产物投影研究可引证/审计目录、证据 ref 集
摘要、研究 draft 确定性校验、研究产物组装与摘要/自然键派生。
不查库、不读文件、不调用 LLM、不保存 M12、不启用 grant/verifier、
不接 TrustedM06CompositionRoot 或 semantic port。研究引证池与正式
确认池分命名空间（research: / research-audit:），校验复用 48 格与
市场污染守卫本体，但绝不把研究池塞进正式 confirmed_catalog。
"""

from __future__ import annotations

from dataclasses import fields, is_dataclass, replace
from datetime import date, datetime, timezone
from enum import Enum
import hashlib
import json
from typing import Any, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m04 import (
    AttributionState,
    JiuyanEventEvidenceArtifact,
    JiuyanIndustryLogicEvidenceArtifact,
    JyhfEventEvidenceArtifact,
)
from core.contracts.m05 import ArtifactStatus, PublishEligibility
from core.contracts.m06 import (
    CONTRACT_VERSION_FROZEN,
    LOGIC_TYPE_ENUM_FROZEN,
    LOGIC_TYPE_UNFROZEN_SLOT_VALUE,
    M04_TRACK_KEY_SLUGS,
    M06_RESEARCH_ARTIFACT_KIND,
    M06_RESEARCH_DIGEST_SCHEMA_VERSION,
    M06_RESEARCH_EVIDENCE_SET_SCHEMA,
    M06_RESEARCH_RULE_VERSION,
    READ_SEMANTICS_PHASE1A,
    CounterEvidenceSufficiency,
    EvaluationWindow,
    EvidencePolarity,
    EvidencePolarityAssessment,
    IndustryLogicResearchEvaluation,
    JiuyanSourceShaVerification,
    LegalResearchScopeRef,
    LogicState,
    M04EvidenceTrack,
    ResearchAuditRef,
    ResearchEvidenceRef,
    RootMatchRole,
    SlegSemanticDraft,
)
from engines.theme_engine.m06_industry_logic import (
    check_draft_market_contamination,
    is_non_blank_str,
    validate_triplet_48_cells,
)

M04TrackArtifact = (
    JyhfEventEvidenceArtifact
    | JiuyanEventEvidenceArtifact
    | JiuyanIndustryLogicEvidenceArtifact
)
# (track, trade_date, pinned_version_ref, 已核产物)
VerifiedTrack = tuple[M04EvidenceTrack, date, str, M04TrackArtifact]

_USABLE = ("COMPLETE", "PARTIAL")


def _canonical_json(obj: Any) -> str:
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    )


def _jsonable(value: Any) -> Any:
    """确定性序列化：dataclass/enum/date/datetime/序列/标量，其余拒识。"""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("naive datetime in research digest preimage")
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (tuple, list)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _jsonable(getattr(value, f.name)) for f in fields(value)}
    raise ValueError(f"unsupported type in research digest preimage: {type(value).__name__}")


def _sha256_json(obj: Any) -> str:
    return hashlib.sha256(_canonical_json(_jsonable(obj)).encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# 研究目录投影
# ---------------------------------------------------------------------------


def project_research_catalogs(
    *,
    scope_ref: LegalResearchScopeRef,
    verified_tracks: Sequence[VerifiedTrack],
) -> tuple[tuple[ResearchEvidenceRef, ...], tuple[ResearchAuditRef, ...]]:
    """从已核（真 SAVED pinned）三轨产物确定性投影。

    可引证：仅 COMPLETE/PARTIAL 韭研产物中 root 命中、span COMPLETE、
    带 claim_text 的 UNIQUE_CANDIDATE 候选记录。拒识与 JYHF 未确认
    只进审计目录。韭研 confirmed 队列非空 = 正式确认池内容混入研究
    面（阶段2 M04 研究腿 confirmed 恒空），fail-closed 抛错，不静默
    收编也不静默丢弃。BLOCKED 等不可用产物不投影记录（状态由正式
    216 态与对账承载）。
    """
    members = frozenset(scope_ref.member_root_ids)
    rep = scope_ref.representative_root_id
    citable: dict[str, ResearchEvidenceRef] = {}
    audit: dict[str, ResearchAuditRef] = {}

    def _role(root_id: str) -> RootMatchRole:
        return (
            RootMatchRole.REPRESENTATIVE_ROOT
            if root_id == rep
            else RootMatchRole.MEMBER_ROOT
        )

    for track, trade_date, pinned_ref, artifact in verified_tracks:
        if artifact.trade_date != trade_date or artifact.artifact_kind != track.value:
            raise ValueError(f"verified track binding mismatch: {track.value} {trade_date}")
        if artifact.artifact_status.value not in _USABLE:
            continue
        slug = M04_TRACK_KEY_SLUGS[track.value]
        if track is M04EvidenceTrack.JYHF_EVENT_EVIDENCE:
            assert isinstance(artifact, JyhfEventEvidenceArtifact)
            for rec in artifact.records:
                if rec.status.value == "COMPLETE":
                    continue  # 正式确认池内容，不进研究面
                if rec.verified_l1_root_id in members or rec.raw_subject_key in members:
                    key_root = rec.verified_l1_root_id or rec.raw_subject_key
                    audit_id = (
                        f"research-audit:jyhf_unconfirmed:{slug}:"
                        f"{trade_date.isoformat()}:{rec.event_id}:{key_root}"
                    )
                    audit.setdefault(audit_id, ResearchAuditRef(
                        audit_ref_id=audit_id, source_track=track,
                        trade_date=trade_date, m04_pinned_version_ref=pinned_ref,
                        source_record_id=rec.event_id, attribution_state=None,
                        reason_code=(rec.diagnostics[0].code if rec.diagnostics
                                     else rec.status.value),
                    ))
            continue
        if track is M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE:
            assert isinstance(artifact, JiuyanEventEvidenceArtifact)
            confirmed, candidates, rejected = (
                artifact.confirmed_queue, artifact.candidate_queue,
                artifact.rejected_diagnostics)
        else:
            assert isinstance(artifact, JiuyanIndustryLogicEvidenceArtifact)
            confirmed, candidates, rejected = (
                artifact.confirmed_dataset, artifact.candidate_dataset,
                artifact.rejected_diagnostics)
        if confirmed:
            raise ValueError(
                f"{track.value} {trade_date} confirmed queue non-empty "
                f"({len(confirmed)}); formal confirmed pool must not enter "
                "research projection (stage-2 M04 research leg confirmed is empty)"
            )
        for rec in candidates:
            if rec.verified_l1_root_id not in members:
                continue
            if rec.attribution_state is not AttributionState.UNIQUE_CANDIDATE:
                raise ValueError(f"candidate queue non-UNIQUE_CANDIDATE: {rec.claim_id}")
            if rec.span_validation.status.value != "COMPLETE" or not rec.claim_text:
                raise ValueError(f"candidate span/text incomplete: {rec.claim_id}")
            ev_id = (
                f"research:{slug}:{trade_date.isoformat()}:"
                f"{rec.claim_id}:{rec.verified_l1_root_id}"
            )
            citable.setdefault(ev_id, ResearchEvidenceRef(
                evidence_ref_id=ev_id, source_track=track, trade_date=trade_date,
                m04_pinned_version_ref=pinned_ref,
                m04_content_digest=artifact.content_digest,
                claim_id=rec.claim_id, batch_id=rec.batch_id,
                group_index=rec.group_index, member_index=rec.member_index,
                stock_id=rec.stock_id, verified_l1_root_id=rec.verified_l1_root_id,
                match_role=_role(rec.verified_l1_root_id),
                attribution_state=rec.attribution_state,
                official_member_subject_keys=rec.official_member_subject_keys,
                claim_text_sha256=hashlib.sha256(rec.claim_text.encode("utf-8")).hexdigest(),
                span_start=rec.span_validation.validated_start,
                span_end=rec.span_validation.validated_end,
                span_matched_text=rec.span_validation.matched_text,
                timestamps=rec.timestamps, producer_authority=rec.producer_authority,
            ))
        for rrec in rejected:
            hit_cand = rrec.candidate_l1_root_id in members
            hit_obs = any(r in members for r in rrec.observed_member_l1_root_ids)
            if not (hit_cand or hit_obs):
                continue
            key_root = rrec.candidate_l1_root_id or next(
                r for r in rrec.observed_member_l1_root_ids if r in members)
            audit_id = (
                f"research-audit:jiuyan_rejected:{slug}:"
                f"{trade_date.isoformat()}:{rrec.claim_id}:{key_root}"
            )
            audit.setdefault(audit_id, ResearchAuditRef(
                audit_ref_id=audit_id, source_track=track, trade_date=trade_date,
                m04_pinned_version_ref=pinned_ref, source_record_id=rrec.claim_id,
                attribution_state=rrec.attribution_state,
                reason_code=rrec.reason_code,
            ))
    return (
        tuple(citable[k] for k in sorted(citable)),
        tuple(audit[k] for k in sorted(audit)),
    )


def compute_evidence_ref_set_digest(
    *,
    evaluation_window: EvaluationWindow,
    scope_ref: LegalResearchScopeRef,
    m04_pinned_refs: Sequence[str],
    research_evidence_catalog: Sequence[ResearchEvidenceRef],
    research_audit_catalog: Sequence[ResearchAuditRef],
) -> str:
    """证据 ref 集摘要（四绑定之一）：schema + 窗口 + scope + M04 pinned
    refs + 可引证/审计目录全字段（含 M04 content_digest、claim_id、span
    坐标与 claim_text 哈希；claim_text 本体不入，靠 pinned 回读）。"""
    return _sha256_json({
        "schema": M06_RESEARCH_EVIDENCE_SET_SCHEMA,
        "evaluation_window": evaluation_window,
        "scope_ref": scope_ref,
        "m04_pinned_refs": tuple(sorted(m04_pinned_refs)),
        "research_evidence_catalog": tuple(research_evidence_catalog),
        "research_audit_catalog": tuple(research_audit_catalog),
    })


# ---------------------------------------------------------------------------
# 研究 draft 确定性校验（研究池语义，不冒充确认池）
# ---------------------------------------------------------------------------


def validate_research_draft(
    *,
    draft: SlegSemanticDraft,
    research_evidence_catalog: Sequence[ResearchEvidenceRef],
    research_audit_catalog: Sequence[ResearchAuditRef],
) -> tuple[bool, list[str], list[Diagnostic]]:
    """48 格/logic_type/证据闭包/极性 1-to-1/TRUE-FALSE 守卫，研究池版。

    与正式 validate_s_leg_draft_invariants 同判据思想、不同证据池与
    诊断语义；正式函数签名与行为不动。无研究证据时只许 UNKNOWN
    三元组（TRUE/FALSE 由证据守卫拒）。零静默修正/降格。
    """
    def _fail(code: str, field: str, message: str, key=None):
        return False, [code], [Diagnostic(code=code, field=field, key=key, message=message)]

    if type(draft) is not SlegSemanticDraft:
        return _fail("M06_S_LEG_EXECUTION_FAILED", "draft",
                     f"draft must be exactly SlegSemanticDraft, got {type(draft).__name__}")
    if isinstance(draft.calls_consumed, bool) or not isinstance(draft.calls_consumed, int) \
            or draft.calls_consumed < 0:
        return _fail("M06_S_LEG_EXECUTION_FAILED", "calls_consumed",
                     f"invalid calls_consumed: {draft.calls_consumed!r}")
    if draft.status not in (ArtifactStatus.COMPLETE, ArtifactStatus.UNKNOWN):
        return _fail("M06_S_LEG_EXECUTION_FAILED", "draft.status",
                     f"research draft status invalid: {draft.status!r}")
    market = check_draft_market_contamination(draft)
    if market:
        return False, ["M06_FORBIDDEN_MARKET_FIELD"], market
    ok, code, msg = validate_triplet_48_cells(
        draft.logic_state, draft.logic_level, draft.line_classification)
    if not ok:
        assert code is not None and msg is not None
        return _fail(code, "logic_triplet", msg)
    if draft.status is ArtifactStatus.UNKNOWN and draft.logic_state is not LogicState.UNKNOWN:
        return _fail("M06_S_LEG_EXECUTION_FAILED", "draft.status",
                     "UNKNOWN research draft must carry UNKNOWN triplet")
    if not LOGIC_TYPE_ENUM_FROZEN and draft.logic_type != LOGIC_TYPE_UNFROZEN_SLOT_VALUE:
        return _fail("M06_UNFROZEN_LOGIC_TYPE_VIOLATION", "logic_type",
                     f"OPEN-M06-04 logic_type must be {LOGIC_TYPE_UNFROZEN_SLOT_VALUE!r}, "
                     f"got {draft.logic_type!r}; rejected without silent rewrite",
                     key=(str(draft.logic_type),))
    citable = {r.evidence_ref_id for r in research_evidence_catalog}
    audit_ids = {r.audit_ref_id for r in research_audit_catalog}
    if draft.logic_state is LogicState.TRUE and (
        len(draft.supporting_evidence_refs) < 1
        or any(not is_non_blank_str(r) for r in draft.supporting_evidence_refs)
    ):
        return _fail("M06_TRUE_SUPPORTING_EVIDENCE_MISSING", "supporting_evidence_refs",
                     "research TRUE requires >= 1 citable research supporting ref")
    if draft.logic_state is LogicState.FALSE and (
        len(draft.counter_evidence_refs) < 1
        or any(not is_non_blank_str(r) for r in draft.counter_evidence_refs)
        or draft.counter_evidence_sufficiency is not CounterEvidenceSufficiency.SUFFICIENT
        or not is_non_blank_str(draft.counter_evidence_sufficiency_rationale)
    ):
        return _fail("M06_FALSE_COUNTER_EVIDENCE_INSUFFICIENT", "counter_evidence_refs",
                     "research FALSE requires >= 1 citable research counter ref, "
                     "SUFFICIENT, and non-blank rationale")
    for field_name, refs in (("supporting_evidence_refs", draft.supporting_evidence_refs),
                             ("counter_evidence_refs", draft.counter_evidence_refs)):
        for ref in refs:
            if ref not in citable or ref in audit_ids:
                return _fail("M06_EVIDENCE_REF_CLOSURE_VIOLATION", field_name,
                             f"{field_name} {ref!r} not in citable research catalog",
                             key=(ref,))
    polarity: dict[str, EvidencePolarity] = {}
    for assess in draft.evidence_polarity_assessments:
        if (not isinstance(assess, EvidencePolarityAssessment)
                or not isinstance(assess.polarity, EvidencePolarity)
                or assess.evidence_ref_id not in citable
                or assess.evidence_ref_id in audit_ids
                or assess.evidence_ref_id in polarity):
            return _fail("M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                         "evidence_polarity_assessments",
                         "invalid, duplicate, or non-citable research evidence_ref_id")
        polarity[assess.evidence_ref_id] = assess.polarity
    if set(polarity) != citable:
        return _fail("M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                     "evidence_polarity_assessments",
                     "polarity assessments must map citable research catalog 1-to-1")
    for ref in draft.supporting_evidence_refs:
        if polarity[ref] not in (EvidencePolarity.SUPPORTING, EvidencePolarity.CONFLICTING):
            return _fail("M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                         "evidence_polarity_assessments",
                         f"supporting ref {ref!r} contradicts polarity {polarity[ref].value}",
                         key=(ref, polarity[ref].value))
    for ref in draft.counter_evidence_refs:
        if polarity[ref] not in (EvidencePolarity.COUNTER, EvidencePolarity.CONFLICTING):
            return _fail("M06_EVIDENCE_REF_CLOSURE_VIOLATION",
                         "evidence_polarity_assessments",
                         f"counter ref {ref!r} contradicts polarity {polarity[ref].value}",
                         key=(ref, polarity[ref].value))
    return True, [], []


# ---------------------------------------------------------------------------
# 研究产物组装 / 摘要 / 自然键
# ---------------------------------------------------------------------------


def build_research_digest_preimage(
    product: IndustryLogicResearchEvaluation,
) -> dict[str, Any]:
    """除 content_digest 与外层 publish_eligibility 外的全部业务字段；
    自然键不入前镜像（自然键含全长 digest，防循环定义）。"""
    return {
        f.name: _jsonable(getattr(product, f.name))
        for f in fields(product)
        if f.name not in ("content_digest", "publish_eligibility")
    }


def compute_research_content_digest(product: IndustryLogicResearchEvaluation) -> str:
    return hashlib.sha256(
        _canonical_json(build_research_digest_preimage(product)).encode("utf-8")
    ).hexdigest()


def derive_research_natural_version_key(
    product: IndustryLogicResearchEvaluation, *, verified_digest: str,
) -> str:
    """批复第9项：m06-research-{yyyymmdd}-{rep}-{content_digest全长}。
    verified_digest 必须来自真实重算，禁拿请求自报摘要派生自证。"""
    return (
        f"m06-research-{product.trade_date:%Y%m%d}-"
        f"{product.scope_ref.representative_root_id}-{verified_digest}"
    )


def assemble_research_evaluation(
    *,
    trade_date: date,
    cutoff_at: datetime,
    evaluation_window: EvaluationWindow,
    scope_ref: LegalResearchScopeRef,
    m04_pinned_refs: Sequence[str],
    formal_evaluation_version: str | None,
    formal_artifact_status: ArtifactStatus,
    formal_pinned_version_ref: str | None,
    research_evidence_catalog: Sequence[ResearchEvidenceRef],
    research_audit_catalog: Sequence[ResearchAuditRef],
    evidence_ref_set_digest: str,
    draft: SlegSemanticDraft,
    draft_file_sha256: str,
    judge_id: str,
    judge_rule_version: str,
    source_sha_verifications: Sequence[JiuyanSourceShaVerification],
    diagnostics: Sequence[Diagnostic] = (),
) -> IndustryLogicResearchEvaluation:
    """状态映射（工程定形、交付登记）：draft COMPLETE -> PARTIAL（证据
    未确认且缺口仍在），draft UNKNOWN -> UNKNOWN；恒 WITHHELD。
    调用前必须已过 validate_research_draft 与四绑定；本函数再核证据
    集摘要重算一致，不符抛错。"""
    recomputed = compute_evidence_ref_set_digest(
        evaluation_window=evaluation_window, scope_ref=scope_ref,
        m04_pinned_refs=m04_pinned_refs,
        research_evidence_catalog=research_evidence_catalog,
        research_audit_catalog=research_audit_catalog)
    if recomputed != evidence_ref_set_digest:
        raise ValueError("evidence_ref_set_digest recompute mismatch")
    status = (ArtifactStatus.PARTIAL if draft.status is ArtifactStatus.COMPLETE
              else ArtifactStatus.UNKNOWN)
    product = IndustryLogicResearchEvaluation(
        artifact_kind=M06_RESEARCH_ARTIFACT_KIND, trade_date=trade_date,
        cutoff_at=cutoff_at, evaluation_window=evaluation_window,
        scope_ref=scope_ref, m04_pinned_refs=tuple(sorted(set(m04_pinned_refs))),
        formal_evaluation_version=formal_evaluation_version,
        formal_artifact_status=formal_artifact_status,
        formal_pinned_version_ref=formal_pinned_version_ref,
        research_evidence_catalog=tuple(research_evidence_catalog),
        research_audit_catalog=tuple(research_audit_catalog),
        evidence_ref_set_digest=evidence_ref_set_digest,
        evidence_ref_set_schema=M06_RESEARCH_EVIDENCE_SET_SCHEMA,
        draft=draft, draft_file_sha256=draft_file_sha256,
        judge_id=judge_id, judge_rule_version=judge_rule_version,
        source_sha_verifications=tuple(source_sha_verifications),
        read_semantics=READ_SEMANTICS_PHASE1A,
        contract_version=CONTRACT_VERSION_FROZEN,
        rule_version=M06_RESEARCH_RULE_VERSION,
        artifact_status=status,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        diagnostics=tuple(diagnostics), content_digest="",
        digest_schema_version=M06_RESEARCH_DIGEST_SCHEMA_VERSION,
    )
    return replace(product, content_digest=compute_research_content_digest(product))


__all__ = [
    "M04TrackArtifact", "VerifiedTrack", "assemble_research_evaluation",
    "build_research_digest_preimage", "compute_evidence_ref_set_digest",
    "compute_research_content_digest", "derive_research_natural_version_key",
    "project_research_catalogs", "validate_research_draft",
]
