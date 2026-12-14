"""阶段4 D-content 抽取纯模块测试。

零 mock、零替身：全部用真实冻结 DTO 构造合成行（计数按 2026-12-14
字段清单的实测形状摆 768/772/33，只证形状与抽取纪律，不冒充真库数据，
生产代码不硬编码这些数）。数值锚取清单明示的原值字符串证标度不丢。
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import unittest

from core.contracts.m01 import (
    Diagnostic,
    DirectorySnapshotView,
    RUN_BOUND_SNAPSHOT_NOT_PUBLICATION,
    SnapshotContentIdentity,
)
from core.contracts import m02 as c02
from core.contracts.m05 import (
    AggregationEvidence,
    ArtifactStatus,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    PublishEligibility,
    RawHotspotRef,
    SaveStatus,
    UnmappedHotspotRecord,
)
from core.contracts import m06 as c06
from core.contracts import m07 as c07
from core.contracts import m08 as c08
from core.contracts.m12 import (
    AssetCategory,
    AssetDescriptor,
    AuthorityClass,
    DependencyHandoverVerdict,
    FormalHistorySnapshotEnvelope,
    SnapshotDomain,
    WritePortKind,
)
from core.contracts.m13 import (
    SlotCriticality,
    SlotVerificationRecord,
    SlotVerificationVerdict,
)
from core.contracts.m14 import (
    AssemblyNodeExecutionRecord,
    DeclaredNodeRole,
    FullMarketLiveAnchorProjection,
    LiveAnchorVerdict,
    NodeAssemblyDisposition,
)
from engines.support_engine.m13_stage4_content import (
    VerifiedSlotAsset,
    extract_hard_anchor,
    extract_m02_composite,
    extract_m05,
    extract_m06_rows,
    extract_m07_rows,
    extract_m08,
    build_stage4_disclosures,
    build_stage4_sections,
    extract_rs05,
)

TRADE = date(2026, 12, 3)
CUTOFF = datetime(2026, 12, 3, 23, 59, 59, tzinfo=timezone(timedelta(hours=8)))
SCOPE_VERSION = "m05-20261203-v1-9946ab9c0fffca16"


def _digest(seed: str) -> str:
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def _descriptor(*, producer, kind, target, digest, status, eligibility,
                contract, rule, limitations=(), scope_version=None,
                subject=None, ref=None):
    return AssetDescriptor(
        asset_category=AssetCategory.CORE_AUTHORITATIVE,
        authority_class=AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
        write_port=WritePortKind.RW, producer_module=producer,
        artifact_kind=kind, natural_version_key=f"{producer}:{target}",
        pinned_version_ref=ref or f"m12:CORE_AUTHORITATIVE:{producer}:{kind}:{target}",
        subject_ref=subject or f"subject:{target}", trade_date=TRADE,
        cutoff_at=CUTOFF, read_semantics="CURRENT_READ",
        contract_version=contract, rule_version=rule,
        digest_schema_version=f"{producer}-DIGEST-v1", content_digest=digest,
        artifact_status=status, digest_publish_eligibility=eligibility,
        persisted_at=CUTOFF, scope_version=scope_version,
        limitations_and_open_disclosures=tuple(limitations),
        target_scope_key=target)


def _asset(*, node, target, payload, descriptor, forward=True,
           verdict=SlotVerificationVerdict.VERIFIED_OK,
           disposition=NodeAssemblyDisposition.NODE_REUSED_PINNED_VALID,
           eligibility=None):
    eligibility = eligibility or descriptor.digest_publish_eligibility
    record = AssemblyNodeExecutionRecord(
        node_id=node, slot_id=node, track_id="TRACK_TEST",
        producer_module=descriptor.producer_module,
        entry_kind=descriptor.artifact_kind, target_scope_key=target,
        declared_role=DeclaredNodeRole.REQUIRED_IN_RECIPE,
        node_status=descriptor.artifact_status,
        node_assembly_disposition=disposition, forward_consumable=forward,
        rw_save_status=SaveStatus.SAVED,
        pinned_version_ref=descriptor.pinned_version_ref,
        upstream_artifact_status=descriptor.artifact_status,
        upstream_publish_eligibility=eligibility,
        upstream_has_coexisting_not_evaluable=False,
        upstream_content_digest=descriptor.content_digest,
        capability_contract_version=descriptor.contract_version,
        capability_rule_version=descriptor.rule_version)
    verification = SlotVerificationRecord(
        slot_id=node, target_scope_key=target,
        slot_criticality=SlotCriticality.REQUIRED_CORE,
        requested_ref=descriptor.pinned_version_ref,
        echoed_ref=descriptor.pinned_version_ref,
        ap_r26_expected_digest=descriptor.content_digest,
        asset_category=descriptor.asset_category,
        authority_class=descriptor.authority_class,
        producer_module=descriptor.producer_module,
        artifact_kind=descriptor.artifact_kind,
        read_status=ArtifactStatus.COMPLETE, save_status=SaveStatus.SAVED,
        upstream_artifact_status=descriptor.artifact_status,
        upstream_publish_eligibility=eligibility,
        upstream_content_digest=descriptor.content_digest,
        handover_edge_verdict=DependencyHandoverVerdict.HANDOVER_ALLOW_DEFINITIVE,
        handover_illegal_withheld=False, is_not_provided_in_ap_r26=False,
        verification_verdict=verdict)
    return VerifiedSlotAsset(node, node, target, descriptor, payload,
                             record, verification)


def _assert_plain(case, value):
    if isinstance(value, dict):
        for key, item in value.items():
            case.assertIs(type(key), str)
            _assert_plain(case, item)
    elif isinstance(value, list):
        for item in value:
            _assert_plain(case, item)
    else:
        case.assertIn(type(value), (str, int, bool, type(None)))


def _m02_asset():
    digest = _digest("m02")
    diag = lambda *codes: tuple(Diagnostic(c, f"message-{c}") for c in codes)
    payload = c02.MarketEnvironmentComposite(
        trade_date=TRADE, cutoff_at=CUTOFF, run_id="run-not-extracted",
        rule_version="M02-v0.3", content_digest=digest,
        composite_status=c02.CompositeStatus.PARTIAL,
        digest_publish_eligibility=c02.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=c02.PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        result_usage=c02.ResultUsage.VALID_RESEARCH,
        e01=c02.E01IndexSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.PARTIAL,
            (c02.IndexFieldRecord("1:000001", "close", Decimal("3664.021"),
                                  "point", c02.FieldStatus.VALID, None),
             c02.IndexFieldRecord("0:399001", "close", None, "point",
                                  c02.FieldStatus.BLOCKED, "missing")),
            c02.FieldStatus.BLOCKED,
            diag("M02_M03_UNAVAILABLE", "BLOCKED_INDEX_B_FIELD_EVIDENCE",
                 "BLOCKED_INDEX_B_FIELD_EVIDENCE")),
        e02=c02.E02BreadthSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.PARTIAL, False,
            3534, 1866, 176, 5576, 0, 5576, Decimal("0.6338"), Decimal("1"),
            "breadth-1", diag("UNKNOWN_NAME", "UNKNOWN_NAME")),
        e05=c02.E05LossEffectSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.PARTIAL, False,
            Decimal("-5"), 117, 5576, 5576, Decimal("1"), "breadth-1"),
        e08=c02.E08CapitalSubResult(
            c02.SubResultStatus.PARTIAL, c02.InputQuality.PARTIAL, False,
            Decimal("-24728938400.00"), 5166, 10, 0, None, ("v1",),
            CUTOFF, CUTOFF, "snap-1"),
        ext_references=(c02.ExtReferenceSubResult(
            "EXT-1", c02.SubResultStatus.PARTIAL,
            (("kpi", Decimal("1.5000")), ("none_kpi", None))),),
        deferred_gaps=(c02.DeferredGapRecord(
            "GAP-1", "high", "deferred", c02.SubResultStatus.BLOCKED,
            "NO_SOURCE", "note"),),
        provenance=c02.ProvenanceRecord(
            "M01-v0.3", None, False, False, False, None, None, (), ()),
        diagnostics=diag("Z_CODE", "A_CODE", "Z_CODE"))
    descriptor = _descriptor(
        producer="M02", kind="MARKET_ENVIRONMENT_COMPOSITE",
        target="MARKET_WIDE", digest=digest, status=ArtifactStatus.PARTIAL,
        eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        contract="M02-v0.3", rule="M02-v0.3", limitations=("CURRENT_READ",))
    return _asset(node="M02_MARKET_ENVIRONMENT", target="MARKET_WIDE",
                  payload=payload, descriptor=descriptor)


def _hard_anchor(stock_id="000001.SZ"):
    digest = _digest("anchor")
    payload = c02.EquityDailyAnchorSnapshot(
        artifact_kind=c02.M02_EQUITY_ANCHOR_ARTIFACT_KIND, trade_date=TRADE,
        cutoff_at=CUTOFF, stock_id=stock_id, stock_name=None,
        open=Decimal("12.1800"), high=Decimal("12.2000"),
        low=Decimal("12.0200"), close=Decimal("12.1000"),
        pre_close=Decimal("12.1100"), pct_chg=Decimal("-0.0826"),
        volume_shou=Decimal("966968.8400"),
        amount_yuan=Decimal("1170803424.9000"), source="m01",
        read_source="stock_daily_snapshot", read_quality="PARTIAL",
        read_semantics="CURRENT_READ", source_created_at=None,
        source_updated_at=None, contract_version="M02-v0.3",
        rule_version=c02.M02_EQUITY_ANCHOR_RULE_VERSION,
        artifact_status=ArtifactStatus.PARTIAL,
        digest_publish_eligibility=c02.PublishEligibility.WITHHELD,
        publish_eligibility=c02.PublishEligibility.WITHHELD,
        diagnostics=(Diagnostic("UNKNOWN_NAME", "name missing"),),
        content_digest=digest)
    limitations = ("WITHHELD internal acceptance asset; never formal "
                   "consumption or publication", "CURRENT_READ")
    descriptor = _descriptor(
        producer="M02", kind=c02.M02_EQUITY_ANCHOR_ARTIFACT_KIND,
        target=stock_id, digest=digest, status=ArtifactStatus.PARTIAL,
        eligibility=PublishEligibility.WITHHELD, contract="M02-v0.3",
        rule=c02.M02_EQUITY_ANCHOR_RULE_VERSION, limitations=limitations,
        subject=f"equity:{stock_id}")
    return descriptor, payload


def _candidate(index, identity, raw_count=1):
    root = f"root-{index:04d}"
    eligibility = {
        IdentityClassification.FIRST_TIME:
            DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.HISTORICAL_RESTART:
            DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.LIVE_EXISTING:
            DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
    }[identity]
    return CandidateCluster(
        representative_root_id=root, member_root_ids=(root,),
        aggregation_evidence=AggregationEvidence(tuple(
            RawHotspotRef(f"raw-{index}-{j}", "hotspot", "batch-1")
            for j in range(raw_count))),
        identity_classification=identity,
        resolved_mainline_id=None if identity is IdentityClassification.FIRST_TIME
        else f"mainline-{index:04d}",
        downstream_dispatch_eligibility=eligibility)


def _m05_asset():
    digest = _digest("m05")
    candidates = []
    for i in range(741):
        candidates.append(_candidate(i, IdentityClassification.FIRST_TIME,
                                     2 if i < 46 else 1))
    for i in range(741, 768):
        candidates.append(_candidate(i, IdentityClassification.HISTORICAL_RESTART))
    for i in range(768, 772):
        candidates.append(_candidate(i, IdentityClassification.LIVE_EXISTING))
    identity = lambda kind, rows, annotation=None: SnapshotContentIdentity(
        kind, f"{kind}-1", "hash-spec", rows, _digest(kind), "db-1",
        "CURRENT_READ", annotation, (Diagnostic("NOT_EXTRACTED", "x"),))
    payload = FixedCandidateSet(
        trade_date=TRADE, cutoff_at=CUTOFF, run_id="run", rule_version="M05-v0.1",
        candidate_set_version=SCOPE_VERSION, parent_candidate_set_version=None,
        hotspot_batch_id="batch-1",
        directory_view=DirectorySnapshotView(identity("official_root_catalog_v1", 778),
                                             identity("taxonomy_v1", 8795,
                                                   RUN_BOUND_SNAPSHOT_NOT_PUBLICATION)),
        read_semantics="CURRENT_READ", artifact_status=ArtifactStatus.PARTIAL,
        digest_publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        publish_eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        candidates=tuple(reversed(candidates)),
        unmapped_hotspots=tuple(
            UnmappedHotspotRecord(f"raw-u-{i}", "hotspot", "batch-1",
                                  ArtifactStatus.UNKNOWN, "M05_UNMAPPED_HOTSPOT")
            for i in range(95)),
        content_digest=digest,
        diagnostics=tuple(Diagnostic(c, "x") for c in
                          ("M05_UNMAPPED_HOTSPOT",) * 95
                          + ("M05_NO_PARENT",) * 95))
    descriptor = _descriptor(
        producer="M05", kind="FIXED_CANDIDATE_SET", target="MARKET_WIDE",
        digest=digest, status=ArtifactStatus.PARTIAL,
        eligibility=PublishEligibility.PUBLISHABLE_WITH_LIMITS,
        contract="M05-v0.1.2", rule="M05-v0.1")
    return _asset(node="M05_FIXED_CANDIDATES", target="MARKET_WIDE",
                  payload=payload, descriptor=descriptor)


def _m06_asset(index, *, contract="M06-v0.1", limitations=("S_LEG_NOT_ENABLED",),
               audit=True):
    root = f"root-{index:04d}"
    digest = _digest(f"m06-{root}-{contract}")
    payload = c06.IndustryLogicEvaluationResult(
        artifact_kind=c06.M06_ARTIFACT_KIND, evaluation_version="v1",
        trade_date=TRADE, cutoff_at=CUTOFF,
        evaluation_window=c06.EvaluationWindow(TRADE, TRADE, (TRADE,)),
        scope_ref=c06.LegalResearchScopeRef(
            c06.ScopeSourceType.M05_CANDIDATE, SCOPE_VERSION, root, (root,),
            m05_identity_classification=IdentityClassification.FIRST_TIME),
        m04_pinned_refs=("m04-ref",), read_semantics="CURRENT_READ",
        contract_version=contract, m_leg_rule_version="M06-RULES-v0.1",
        s_leg_producer_authority=c06.SlegProducerAuthorityMeta(
            c06.SlegAuthorityKind.NOT_ENABLED),
        logic_state=None, logic_level=None, line_classification=None,
        logic_type=None, supporting_evidence_refs=(), counter_evidence_refs=(),
        counter_evidence_sufficiency=None,
        counter_evidence_sufficiency_rationale=None,
        evidence_polarity_assessments=(), confirmed_evidence_catalog=(),
        conflict_and_candidate_audit=c06.ConflictAndCandidateAudit(
            False, None, (), (), True),
        timeline=None,
        qualitative_belief=c06.QualitativeBeliefOutput((), None, None, None, None),
        artifact_status=ArtifactStatus.NOT_EVALUABLE,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        rejection_info=c06.RejectionInfo(
            True, c06.RejectionStage.S_LEG_AUTHORIZATION,
            ("M06_S_LEG_NOT_ENABLED",), None),
        evidence_coverage_audit=c06.EvidenceCoverageAudit(
            (), 1, 1, 0, (date(2026, 12, 2),), False, True, False)
        if audit else None,
        stage_statuses=c06.StageStatusAudit(
            ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL,
            ArtifactStatus.NOT_EVALUABLE, ArtifactStatus.NOT_EVALUABLE),
        diagnostics=tuple(Diagnostic(c, "x") for c in
                          ("B_CODE", "A_CODE", "B_CODE")),
        content_digest=digest)
    descriptor = _descriptor(
        producer="M06", kind=c06.M06_ARTIFACT_KIND, target=root, digest=digest,
        status=ArtifactStatus.NOT_EVALUABLE,
        eligibility=PublishEligibility.WITHHELD, contract=contract,
        rule="M06-RULES-v0.1", limitations=limitations,
        scope_version=SCOPE_VERSION)
    return _asset(
        node="M06_INDUSTRY_LOGIC", target=root, payload=payload,
        descriptor=descriptor, forward=False,
        verdict=SlotVerificationVerdict.BLOCKED_CORE_STATUS_OR_LEGAL_WITHHELD,
        disposition=NodeAssemblyDisposition.NODE_REUSED_PINNED_UNKNOWN_OR_NE)


def _m07_bundle():
    valid = ArtifactStatus.PARTIAL
    return c07.MarketRecognitionEvidenceBundle(
        k1_limit_up_echelon=c07.K1LimitUpEchelonEvidence(
            valid, 2, 1, 2, ((1, 1), (2, 1)), "0.1000", 20, ()),
        k2_sector_effect=c07.K2SectorEffectEvidence(
            valid, 3, "0.1500", "-1.00", "0.50", "0.60", "9.90", 0, "0",
            (c07.TopPerformerFact("000001.SZ", "9.90"),), ()),
        k3_breadth=c07.K3BreadthEvidence(
            valid, 10, 8, 2, 20, 0, 20, "0.5000", 0, "1", ()),
        k4_capital_participation=c07.K4CapitalParticipationEvidence(
            valid, "-100.00", "0.4000", None, 20, 0, "1",
            c07.FieldStatus.SOURCE_RETIRED, None, ()),
        k5_trading_activity=c07.K5TradingActivityEvidence(
            valid, c07.FieldStatus.VALID, "1000.00", c07.FieldStatus.BLOCKED,
            None, "1.00", "2.00", "3.00", "1.5", "1.6", None, None, 20, 0,
            "1.10", c07.FieldStatus.BLOCKED, ()),
        k6_relative_performance=c07.K6RelativePerformanceEvidence(
            valid, c07.ReturnUnit.PCT, c07.ReturnInterval.K1_ADJACENT_TRADING_DAY,
            "0.60", "0.50", "SSE", None, None, None, None,
            c07.FieldStatus.BLOCKED, None, c07.FieldStatus.BLOCKED, ()),
        k7_recognition_persistence=c07.K7RecognitionPersistenceEvidence(
            valid, 5, 5, 3, 2, 4, 1, ("slice-1",), ()),
        belief_proxy_reference_view=c07.BeliefProxyReferenceView(
            "k3", "k5", "k4", "k2", "k7"))


_BUNDLE = _m07_bundle()


def _m07_asset(index, *, unknown=False):
    root = f"root-{index:04d}"
    digest = _digest(f"m07-{root}")
    coverage = (c07.ScopeCoverageState.UNRESOLVED_OR_CONFLICT if unknown
                else c07.ScopeCoverageState.FULL_COVERED)
    resolved = c07.ResolvedScopeSnapshot(
        scope_id=root, scope_version=SCOPE_VERSION,
        scope_granularity=c07.ScopeGranularity.SINGLE_ROOT,
        representative_root_id=root, member_root_ids=(root,),
        root_resolution_statuses=(c07.RootResolutionEntry(
            root, c07.RootResolutionStatus.UNRESOLVED if unknown
            else c07.RootResolutionStatus.RESOLVED, None if unknown else 20),),
        deduplicated_stock_ids=() if unknown else ("000001.SZ",),
        scope_coverage_state=coverage,
        total_dedup_stock_count=None if unknown else 20,
        valid_fact_stock_count=None if unknown else 20,
        member_coverage_ratio=None if unknown else "1",
        theta_cov_applied=c07.THETA_COV_LO_HI_SENTINEL)
    basis = c07.B2BasisResult(1, 0, 20, 20, 3, 3, 3,
                              c07.B2Grade.SINGLE_STOCK, c07.B2Grade.SINGLE_STOCK,
                              c07.B2Grade.SINGLE_STOCK)
    b2 = None if unknown else c07.B2MarketGradeRecord(
        root_id=root, root_name=f"name-{index}", rank_universe_ref="m04@digest",
        rank_universe_root_count=778, member_count_after_st_exclusion=20,
        st_excluded_count=0, has_market_evidence=True, raw=basis, dedup=basis,
        market_state_raw=c07.B2MarketStateRaw.SINGLE_OR_BELOW, q09_pending=False,
        local_only=False, isolation_label=None, df07_content_hash=_digest("df07"),
        ths_content_hash=_digest("ths"), jiuyan_batch_id="jy-1",
        jiuyan_source_sha256=_digest("jy"),
        diagnostics=(Diagnostic("B2_CODE", "x"),))
    status = ArtifactStatus.UNKNOWN if unknown else ArtifactStatus.PARTIAL
    eligibility = (PublishEligibility.WITHHELD if unknown
                   else PublishEligibility.PUBLISHABLE_WITH_LIMITS)
    payload = c07.MarketRecognitionResult(
        artifact_kind=c07.ARTIFACT_KIND_M07, trade_date=TRADE, cutoff_at=CUTOFF,
        contract_version="M07-v0.1", rule_version="M07-RULES-v0.1",
        parameter_version=c07.M07_PARAMETER_VERSION_B2, study_version="v1",
        read_semantics="CURRENT_READ",
        scope_source_kind=c07.ScopeSourceKind.M05_CANDIDATE, scope_id=root,
        scope_version=SCOPE_VERSION, representative_root_id=root,
        member_root_ids=(root,), resolved_scope=resolved,
        scope_coverage_state=coverage, has_internal_scope_conflict=False,
        effective_market_state=c07.EffectiveMarketState.UNKNOWN if unknown
        else c07.EffectiveMarketState.WEAK,
        artifact_status=status, digest_publish_eligibility=eligibility,
        publish_eligibility=eligibility, evidence_bundle_ref=None,
        belief_proxy_reference_view_ref=None,
        evidence_bundle=None if unknown else _BUNDLE,
        local_representative_diagnostics=None,
        credibility_diagnostics=c07.CredibilityDiagnostics(
            "CURRENT_READ", False, "SSE", ArtifactStatus.COMPLETE, (),
            ("k1", "k2") if unknown else (), (), (),
            c07.FieldStatus.SOURCE_RETIRED, True, ()),
        semantic_evaluation_slot=c07.SemanticEvaluationSlot(),
        upstream_pinned_refs=("a", "b", "c") if unknown else ("a", "b", "c", "d", "e"),
        content_digest=digest, b2_market_grade=b2,
        diagnostics=(Diagnostic("M07_CODE", "x"),))
    descriptor = _descriptor(
        producer="M07", kind=c07.ARTIFACT_KIND_M07, target=root, digest=digest,
        status=status, eligibility=eligibility, contract="M07-v0.1",
        rule="M07-RULES-v0.1",
        limitations=("UNKNOWN_COVERAGE",) if unknown else ("CURRENT_READ",),
        scope_version=SCOPE_VERSION)
    return _asset(
        node="M07_MARKET_RECOGNITION", target=root, payload=payload,
        descriptor=descriptor, forward=not unknown,
        verdict=SlotVerificationVerdict.BLOCKED_CORE_STATUS_OR_LEGAL_WITHHELD
        if unknown else SlotVerificationVerdict.VERIFIED_OK,
        disposition=NodeAssemblyDisposition.NODE_REUSED_PINNED_UNKNOWN_OR_NE
        if unknown else NodeAssemblyDisposition.NODE_REUSED_PINNED_VALID)


def _m08_asset(*, tamper_projection=False):
    decisions, projections = [], []
    for i in range(772):
        root = f"root-{i:04d}"
        skipped = i >= 768
        scope = c08.CandidateScopeSnapshot(
            m05_pinned_version_ref="m05-ref", m05_candidate_set_version=SCOPE_VERSION,
            representative_root_id=root, member_root_ids=(root,),
            identity_classification=IdentityClassification.LIVE_EXISTING if skipped
            else IdentityClassification.FIRST_TIME,
            resolved_mainline_id=f"mainline-{i:04d}" if skipped else None,
            downstream_dispatch_eligibility=
            DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING if skipped
            else DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION)
        decision = c08.MainlineEstablishmentDecision(
            decision_id=f"decision-{i:04d}", scope_snapshot=scope,
            adjudication_disposition=c08.AdjudicationDisposition.SKIPPED_LIVE_EXISTING
            if skipped else c08.AdjudicationDisposition.REJECTED_MATRIX_ROW_12,
            matched_matrix_row=None if skipped else c08.MatrixRowId.ROW_12,
            mainline_decision=None if skipped else c08.MainlineDecision.BLOCKED,
            one_day_tour_decision=None if skipped else c08.OneDayTourDecision.UNKNOWN,
            recommendation_action=c08.RecommendationAction.SKIPPED_EXISTING_LIVE
            if skipped else c08.RecommendationAction.BLOCKED_NO_RECOMMENDATION,
            candidate_status=ArtifactStatus.NOT_EVALUABLE if skipped
            else ArtifactStatus.BLOCKED,
            decision_reason_codes=("SKIPPED_LIVE_EXISTING",) if skipped
            else ("M06_NOT_EVALUABLE",),
            summary_rationale="产物原文",
            m06_pinned_version_ref=None if skipped else f"m06-{root}",
            m07_pinned_version_ref=None if skipped else f"m07-{root}")
        decisions.append(decision)
        projections.append(c08.DailyAdjudicationRowProjection(
            trade_date=TRADE, adjudication_version="m08-v1",
            decision_id=decision.decision_id, representative_root_id=root,
            member_root_ids=(root,),
            identity_classification=scope.identity_classification,
            resolved_mainline_id=scope.resolved_mainline_id,
            matched_matrix_row=decision.matched_matrix_row,
            mainline_decision=decision.mainline_decision,
            one_day_tour_decision=decision.one_day_tour_decision,
            recommendation_action=decision.recommendation_action,
            candidate_status=decision.candidate_status,
            m05_pinned_version_ref="m05-ref",
            m06_pinned_version_ref="tampered" if tamper_projection and i == 0
            else decision.m06_pinned_version_ref,
            m07_pinned_version_ref=decision.m07_pinned_version_ref))
    digest = _digest("m08")
    order = list(reversed(range(772)))
    payload = c08.MainlineAdjudicationBatchResult(
        trade_date=TRADE, cutoff_at=CUTOFF, run_id="run", rule_version="M08-v0.1",
        adjudication_version="m08-v1", m05_pinned_version_ref="m05-ref",
        m05_candidate_set_version=SCOPE_VERSION, read_semantics="CURRENT_READ",
        artifact_status=ArtifactStatus.BLOCKED,
        digest_publish_eligibility=PublishEligibility.WITHHELD,
        publish_eligibility=PublishEligibility.WITHHELD,
        decisions=tuple(decisions[i] for i in order),
        daily_row_projections=tuple(projections[i] for i in order),
        review_queue_proposals=(), content_digest=digest)
    descriptor = _descriptor(
        producer="M08", kind=c08.M08_ARTIFACT_KIND, target="MARKET_WIDE",
        digest=digest, status=ArtifactStatus.BLOCKED,
        eligibility=PublishEligibility.WITHHELD, contract="M08-v0.1.1",
        rule="M08-v0.1", limitations=("HANDOVER_EDGES_NOT_ISSUED_STAGE3",))
    return _asset(
        node="M08_MAINLINE_ADJUDICATION", target="MARKET_WIDE", payload=payload,
        descriptor=descriptor, forward=False,
        verdict=SlotVerificationVerdict.BLOCKED_CORE_STATUS_OR_LEGAL_WITHHELD,
        disposition=NodeAssemblyDisposition.NODE_REUSED_PINNED_BLOCKED_AUDIT)


def _rs05(*, live_ids=None, bad_is_live=False):
    version = "rs05-registry-live-20261203-dblive001-internal-v1"
    basis = "OWNER_ATTESTED_DB_LIVE_001_CURRENT_READ"
    records = []
    for i in range(33):
        live = i < 4
        records.append({
            "mainline_id": f"mainline-{i:02d}", "root_id": f"root-{32 - i:02d}",
            "mainline_name": f"name-{i}", "identity_status": "confirmed",
            "is_live": 1 if bad_is_live and i == 0 else live,
            "record_source": "OWNER_ATTESTED_DB_LIVE_001_INITIALIZATION" if live
            else "MAINLINE_REGISTRY_CONFIRMED",
            "is_confirmed": True, "is_cmd_effective": False,
            "cmd_applied_at": None,
            "attestation_id": "DB-LIVE-001" if live else None,
            "attested_at": "2026-11-26T15:39:24+08:00" if live else None,
            "member_set_sha256": _digest("members") if live else None,
            "valid_from": "2026-11-01", "valid_to": None})
    envelope = FormalHistorySnapshotEnvelope(
        read_status=ArtifactStatus.COMPLETE,
        snapshot_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
        echoed_snapshot_version=version, trade_date=TRADE, cutoff_at=CUTOFF,
        read_semantics="CURRENT_READ", snapshot_as_of_basis=basis,
        contains_same_day_t_cmd_changes=False, is_verified_legal_empty=False,
        records=tuple(records))
    projection = FullMarketLiveAnchorProjection(
        snapshot_domain=SnapshotDomain.REGISTRY_LIVE_IDENTITY,
        filter_scope="FULL_MARKET_UNFILTERED",
        requested_snapshot_version=version, echoed_snapshot_version=version,
        expected_trade_date=TRADE, echoed_trade_date=TRADE,
        expected_as_of_basis=None, echoed_as_of_basis=basis, cutoff_at=CUTOFF,
        read_semantics="CURRENT_READ", read_status=ArtifactStatus.COMPLETE,
        is_verified_legal_empty=False,
        verified_live_mainline_ids=tuple(f"mainline-{i:02d}" for i in range(4))
        if live_ids is None else live_ids,
        version_and_date_binding_verified=True,
        live_anchor_verdict=LiveAnchorVerdict.VERIFIED_HAS_LIVE)
    return envelope, projection


class Stage4ContentTest(unittest.TestCase):
    def test_m02_decimal_scale_counts_and_none_keys(self):
        out = extract_m02_composite(_m02_asset())
        _assert_plain(self, out)
        self.assertEqual(out["e01"]["fields"][0]["value"], "3664.021")
        self.assertIn("value", out["e01"]["fields"][1])
        self.assertIsNone(out["e01"]["fields"][1]["value"])
        # e01 fields 保持 DTO 原序，不按 index_id 重排。
        self.assertEqual([f["index_id"] for f in out["e01"]["fields"]],
                         ["1:000001", "0:399001"])
        self.assertEqual(out["e02"]["coverage"], "1")
        self.assertEqual(out["e05"]["big_loss_threshold_pct"], "-5")
        self.assertIsNone(out["e05"]["loss_effect_ratio"])
        self.assertEqual(out["e08"]["tushare_large_net_total_yuan"],
                         "-24728938400.00")
        self.assertIsNone(out["e08"]["tushare_scope_missing_stock_count"])
        self.assertEqual(out["diagnostic_code_counts"],
                         {"A_CODE": 1, "Z_CODE": 2})
        self.assertEqual(list(out["diagnostic_code_counts"]),
                         ["A_CODE", "Z_CODE"])
        self.assertEqual(out["ext_references"][0]["client_disclosable_kpis"],
                         [["kpi", "1.5000"], ["none_kpi", None]])
        self.assertEqual(out["scope_version"], None)
        self.assertEqual(out["save_status"], "SAVED")
        for excluded in ("provenance", "run_id", "message"):
            self.assertNotIn(excluded, str(out.keys()))

    def test_float_is_rejected_not_converted(self):
        asset = _m02_asset()
        bad = replace(asset.payload,
                      e02=replace(asset.payload.e02, advance_ratio=0.6338))
        with self.assertRaises(ValueError):
            extract_m02_composite(replace(asset, payload=bad))

    def test_digest_mismatch_is_rejected(self):
        asset = _m02_asset()
        with self.assertRaises(ValueError):
            extract_m02_composite(replace(
                asset, descriptor=replace(asset.descriptor,
                                          content_digest=_digest("other"))))

    def test_hard_anchor_restricted_face_and_limitations_verbatim(self):
        descriptor, payload = _hard_anchor()
        out = extract_hard_anchor(descriptor=descriptor, payload=payload)
        _assert_plain(self, out)
        self.assertIs(out["restricted_disclosure"], True)
        self.assertIs(out["pa4_restricted_disclosure_exception"], True)
        self.assertEqual(out["audience_scope"], "INTERNAL_PREVIEW")
        self.assertEqual(
            [out[k] for k in ("open", "high", "low", "close", "pre_close",
                              "pct_chg", "volume_shou", "amount_yuan")],
            ["12.1800", "12.2000", "12.0200", "12.1000", "12.1100",
             "-0.0826", "966968.8400", "1170803424.9000"])
        self.assertIsNone(out["stock_name"])
        self.assertEqual(out["limitations"],
                         list(descriptor.limitations_and_open_disclosures))
        self.assertEqual(out["diagnostic_codes"], ["UNKNOWN_NAME"])
        self.assertNotIn("save_status", out)

    def test_hard_anchor_rejects_other_stock(self):
        descriptor, payload = _hard_anchor("000002.SZ")
        with self.assertRaises(ValueError):
            extract_hard_anchor(descriptor=descriptor, payload=payload)

    def test_m05_universe_partition_and_skipped(self):
        out = extract_m05(_m05_asset())
        _assert_plain(self, out)
        self.assertEqual(out["candidate_count"], 772)
        self.assertEqual(out["eligible_count"], 768)
        self.assertEqual(out["skipped_live_existing_count"], 4)
        self.assertEqual(out["partition_counts"], {
            "FIRST_TIME|ELIGIBLE_FOR_EVALUATION": 741,
            "HISTORICAL_RESTART|ELIGIBLE_FOR_EVALUATION": 27,
            "LIVE_EXISTING|SKIPPED_LIVE_EXISTING": 4})
        self.assertEqual((out["mapped_raw_hotspot_ref_count"],
                          out["unmapped_hotspot_count"],
                          out["hotspot_total_derived"]), (818, 95, 913))
        self.assertEqual(out["directory"]["catalog"]["row_count"], 778)
        self.assertEqual(out["directory"]["taxonomy"]["row_count"], 8795)
        self.assertNotIn("diagnostics", out["directory"]["catalog"])
        self.assertEqual([r["representative_root_id"]
                          for r in out["skipped_records"]],
                         [f"root-{i:04d}" for i in range(768, 772)])

    def test_m06_768_rows_sorted_none_and_diagnostic_order(self):
        assets = tuple(_m06_asset(i, audit=i != 0) for i in reversed(range(768)))
        out = extract_m06_rows(assets)
        _assert_plain(self, out)
        self.assertEqual(out["row_count"], 768)
        self.assertEqual(len(out["rows"]), 768)
        self.assertEqual(out["status_counts"], {"NOT_EVALUABLE": 768})
        self.assertEqual(out["contract_version"], "M06-v0.1")
        self.assertEqual(out["rows"][0]["target_scope_key"], "root-0000")
        self.assertEqual(out["rows"][-1]["target_scope_key"], "root-0767")
        self.assertEqual(len(out["source_pinned_refs"]), 768)
        self.assertTrue(out["source_pinned_refs"][0].endswith("root-0000"))
        row = out["rows"][0]
        for key in ("logic_state", "logic_level", "line_classification",
                    "logic_type", "counter_evidence_sufficiency", "mainline_id",
                    "evidence_coverage"):
            self.assertIn(key, row)
            self.assertIsNone(row[key])
        self.assertEqual(row["s_leg_authority_kind"], "NOT_ENABLED")
        self.assertEqual(row["diagnostic_codes"], ["B_CODE", "A_CODE", "B_CODE"])
        self.assertNotIn("contract_version", row)
        self.assertEqual(len(out["limitations_by_exact_set"]), 1)
        self.assertEqual(
            len(out["limitations_by_exact_set"][0]["target_scope_keys"]), 768)

    def test_aggregate_inconsistent_contract_falls_back_to_rows(self):
        out = extract_m06_rows((_m06_asset(0), _m06_asset(1, contract="M06-v0.2")))
        self.assertIsNone(out["contract_version"])
        self.assertEqual(out["rule_version"], "M06-RULES-v0.1")
        self.assertEqual([r["contract_version"] for r in out["rows"]],
                         ["M06-v0.1", "M06-v0.2"])

    def test_m07_768_rows_evidence_b2_and_belief_reference_only(self):
        assets = tuple(_m07_asset(i, unknown=i >= 727)
                       for i in reversed(range(768)))
        out = extract_m07_rows(assets)
        _assert_plain(self, out)
        self.assertEqual(out["row_count"], 768)
        self.assertEqual(out["status_counts"], {"PARTIAL": 727, "UNKNOWN": 41})
        self.assertEqual(len(out["limitations_by_exact_set"]), 2)
        row = out["rows"][0]
        self.assertIs(row["has_internal_scope_conflict"], False)
        self.assertEqual(row["semantic_status"], "NOT_EVALUABLE")
        self.assertEqual(row["upstream_pinned_ref_count"], 5)
        evidence = row["evidence"]
        self.assertEqual(evidence["k1_limit_up_echelon"]["echelon_distribution"],
                         [[1, 1], [2, 1]])
        self.assertEqual(evidence["k1_limit_up_echelon"]["limit_up_ratio"],
                         "0.1000")
        self.assertEqual(evidence["k2_sector_effect"]
                         ["top_performers_evidence_count"], 1)
        self.assertNotIn("top_performers_evidence", evidence["k2_sector_effect"])
        self.assertEqual(evidence["belief_proxy"], {
            "usage_mode": "REFERENCE_DISPLAY_ONLY",
            "formal_belief_metric_frozen": False})
        self.assertEqual(row["b2"]["raw"]["rank"], 3)
        self.assertEqual(row["b2"]["diagnostic_codes"], ["B2_CODE"])
        self.assertEqual(row["credibility"]["missing_or_conflict_key_count"], 0)
        unknown = out["rows"][-1]
        self.assertIsNone(unknown["evidence"])
        self.assertIsNone(unknown["b2"])
        self.assertEqual(unknown["credibility"]["missing_or_conflict_key_count"], 2)

    def test_m08_772_rows_null_not_none_literal(self):
        out = extract_m08(_m08_asset())
        _assert_plain(self, out)
        self.assertEqual(out["decision_count"], 772)
        self.assertEqual(out["matrix_row_counts"], {"ROW_12": 768, "null": 4})
        self.assertEqual(out["review_queue_proposal_count"], 0)
        self.assertEqual(out["rows"][0]["representative_root_id"], "root-0000")
        skipped = out["rows"][-1]
        self.assertIsNone(skipped["matched_matrix_row"])
        self.assertIsNone(skipped["mainline_decision"])
        self.assertIsNone(skipped["m06_pinned_version_ref"])
        self.assertEqual(skipped["adjudication_disposition"],
                         "SKIPPED_LIVE_EXISTING")
        self.assertEqual(skipped["candidate_status"], "NOT_EVALUABLE")
        self.assertEqual(skipped["recommendation_action"], "SKIPPED_EXISTING_LIVE")
        self.assertEqual(out["limitations"],
                         ["HANDOVER_EDGES_NOT_ISSUED_STAGE3"])

    def test_m08_projection_mismatch_is_rejected(self):
        with self.assertRaises(ValueError):
            extract_m08(_m08_asset(tamper_projection=True))

    def test_rs05_exact_bool_live_only_and_unavailable_fields(self):
        envelope, projection = _rs05()
        out = extract_rs05(envelope=envelope, projection=projection)
        _assert_plain(self, out)
        self.assertEqual((out["record_count"], out["live_count"],
                          out["non_live_count"]), (33, 4, 29))
        self.assertIs(out["is_verified_legal_empty"], False)
        self.assertIsNone(out["coverage_status"])
        self.assertIsNone(out["content_digest"])
        self.assertEqual(out["envelope_unavailable_fields"],
                         ["content_digest", "coverage_status"])
        # Live 行按 root_id 升序（夹具 root 与 mainline 反序）。
        self.assertEqual([r["root_id"] for r in out["live_records"]],
                         ["root-29", "root-30", "root-31", "root-32"])
        self.assertTrue(all(r["is_live"] is True for r in out["live_records"]))
        self.assertEqual(len(out["live_records"][0]), 14)

    def test_rs05_rejects_int_is_live_and_projection_mismatch(self):
        envelope, projection = _rs05(bad_is_live=True)
        with self.assertRaises(ValueError):
            extract_rs05(envelope=envelope, projection=projection)
        envelope, projection = _rs05(live_ids=("mainline-00",))
        with self.assertRaises(ValueError):
            extract_rs05(envelope=envelope, projection=projection)

    def test_aggregate_rejects_duplicate_target_and_empty(self):
        with self.assertRaises(ValueError):
            extract_m06_rows(())
        with self.assertRaises(ValueError):
            extract_m06_rows((_m06_asset(0), _m06_asset(0)))


    def test_sections_disclosures_quality_and_render(self):
        from core.contracts.m13 import (
            AudienceView, GenerationMode, ReportDocumentModel, ReportType,
            SectionDomain)
        from core.contracts.m14 import FormalHistoryAnchorBundle
        from engines.support_engine.m13_report import T3LeakProbes, render_report
        from runtime import e2e_stage4_registry as reg
        from tests.unit.test_m13_contract import _stage4_read, _stage4_result_set
        envelope, projection = _rs05()
        rs = replace(_stage4_result_set(),
                     formal_history_anchors=FormalHistoryAnchorBundle(
                         projection, ()))
        root = _stage4_read(rs, status=ArtifactStatus.BLOCKED,
                            elig=PublishEligibility.WITHHELD)
        m02, m05, m08 = _m02_asset(), _m05_asset(), _m08_asset()
        m06 = tuple(_m06_asset(i) for i in range(2))
        m07 = tuple(_m07_asset(i) for i in range(2))
        hard_d, hard_p = _hard_anchor()
        hard_v = replace(
            m02.verification, slot_id=reg.HARD_ANCHOR_SLOT_ID,
            target_scope_key="000001.SZ",
            requested_ref=hard_d.pinned_version_ref,
            upstream_artifact_status=ArtifactStatus.PARTIAL,
            verification_verdict=
            SlotVerificationVerdict.RESTRICTED_HARD_ANCHOR_DISCLOSURE)
        verifications = tuple(a.verification for a in
                              (m02, m05, *m06, *m07, m08)) + (hard_v,)
        sections = build_stage4_sections(
            result_set=rs, root_ref=root.descriptor.pinned_version_ref,
            root_descriptor=root.descriptor, m02=m02,
            hard_anchor_descriptor=hard_d, hard_anchor_payload=hard_p,
            m05=m05, m06=m06, m07=m07, m08=m08, rs05_envelope=envelope,
            verifications=verifications)
        self.assertEqual(8, len(sections))
        self.assertNotIn(SectionDomain.CROSS_LAYER_SYNTHESIS,
                         {b.section_domain for b in sections})
        hard = next(b for b in sections if b.slot_id == reg.HARD_ANCHOR_SLOT_ID)
        self.assertIs(hard.structured_payload["restricted_disclosure"], True)
        self.assertEqual("12.1800", hard.structured_payload["open"])
        quality = sections[-1].structured_payload
        self.assertEqual(reg.TEMPLATE_DIGEST, quality["template_digest"])
        self.assertEqual(reg.POLICY_VERSION, quality["policy_version"])
        self.assertEqual(reg.RECIPE_DIGEST, quality["recipe_digest"])
        self.assertEqual("STALE_CHECK_UNKNOWN", quality["stale_status"])
        self.assertEqual(4, len(quality["optional_module_gaps"]))
        self.assertTrue(quality["dragon_tiger_no_supply_port"])
        disclosures = build_stage4_disclosures(
            result_set=rs, root_ref=root.descriptor.pinned_version_ref,
            verifications=verifications,
            descriptors=(root.descriptor, m02.descriptor, hard_d))
        self.assertTrue(set(reg.FIXED_DISCLOSURE_CODES)
                        <= {d.disclosure_code for d in disclosures})
        for item in reg.FIXED_DISCLOSURES:
            got = next(d for d in disclosures
                       if d.disclosure_code == item.disclosure_code)
            self.assertEqual((item.tier, item.reason_text),
                             (got.tier, got.reason_text))
        model = ReportDocumentModel(
            ReportType.POST_MARKET_REVIEW, AudienceView.INTERNAL_PREVIEW,
            TRADE, CUTOFF, "CURRENT_READ", sections, (), (),
            GenerationMode.DETERMINISTIC_TEMPLATE, None, None, disclosures)
        rendered = render_report(model, reg.TEMPLATE, T3LeakProbes((), ()))
        self.assertEqual("D1", rendered.d_rend, rendered.message)
        self.assertIn("12.1800".encode(), rendered.artifact.html_bytes)
        self.assertEqual(rendered.artifact.html_bytes,
                         render_report(model, reg.TEMPLATE,
                                       T3LeakProbes((), ())).artifact.html_bytes)


if __name__ == "__main__":
    unittest.main()
