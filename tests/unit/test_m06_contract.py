"""Comprehensive deterministic unit tests for M06 Contract v0.1, Design v0.1.1, DEV-M06-01 & DEV-M06-02.

Covers U-M06-01 through U-M06-16 plus exhaustive 48-cell triplet verification,
216-state M04 3-track aggregation, 9-cell M12 handover matrix, 16-cell batch
aggregation, byte-exact M06-DIGEST-v1 Golden Vectors GV-01 & GV-02, M08
M06LogicResultView 25-field alignment, M12 ArtifactSaveRequest & M06DigestVerifier,
DEV-M06-01 trusted composition root & signed/expiring verifier authentication,
and DEV-M06-02 same-Root multi-track non-corroboration guard.

Zero mocks, zero stubs, zero fakes, zero unittest.mock, zero DB connections.
"""

from __future__ import annotations

from dataclasses import fields, replace
from datetime import date, datetime, timedelta, timezone
import hashlib
import inspect
import itertools
from typing import Mapping, Sequence
import unittest

from core.contracts.m01 import Diagnostic
from core.contracts.m04 import (
    ArtifactStatus as M04ArtifactStatus,
    AssetCategory,
    AttributionState,
    AuthorityClass,
    CallerKind,
    EvidenceQueueType,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    FieldStatus,
    JiuyanClaimEvidenceRecord,
    JiuyanEventEvidenceArtifact,
    JiuyanIndustryLogicEvidenceArtifact,
    JiuyanRejectedAttributionRecord,
    JyhfEventEvidenceArtifact,
    JyhfEventEvidenceRecord,
    OperationChannel,
    ProducerAuthorityKind,
    ProducerAuthorityRef,
    PublishEligibility as M04PublishEligibility,
    RootMapEntry,
    SnapshotDomain,
    SpanValidationResult,
    TimeFieldValue,
    TripartiteTimestamps,
    VerifiedCallerPrincipal,
    WritePortKind,
)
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
)
from core.contracts.m06 import (
    CONTRACT_VERSION_DRAFT,
    DIGEST_SCHEMA_VERSION,
    EVENT_GROUPING_BASIS_ROOT_ONLY,
    FORBIDDEN_AUTHORITY_SELF_DECL_KEYS,
    FORBIDDEN_MARKET_KEYS,
    LEGAL_TRIPLETS,
    LOGIC_TYPE_ENUM_FROZEN,
    LOGIC_TYPE_UNFROZEN_SLOT_VALUE,
    M06_ARTIFACT_KIND,
    M06_M_LEG_RULE_VERSION,
    M06_OPEN_ITEMS,
    M06_PRODUCER_MODULE,
    READ_SEMANTICS_PHASE1A,
    READ_SEMANTICS_PIT_REJECTED,
    ConfirmedEvidenceRef,
    CounterEvidenceSufficiency,
    CrossDayEventGroup,
    DailyM04PinnedRefs,
    EvaluationWindow,
    EvidencePolarity,
    EvidencePolarityAssessment,
    HandoverEdgeRecord,
    IndustryLogicBatchEvalRequest,
    IndustryLogicEvalRequest,
    IndustryLogicEvalRunOutput,
    IndustryLogicEvaluationResult,
    LegalResearchScopeRef,
    LineClassification,
    LiveMainlineScopeReadResult,
    LiveMainlineScopeRecord,
    LogicLevel,
    LogicState,
    M04EvidenceTrack,
    M06HandoverReceipt,
    M06LogicResultView,
    M06M12HandoverPort,
    M06SemanticEvalPort,
    M06SlegAuthorityVerificationPort,
    M06UpstreamReadPort,
    PinnedM04TrackReadResult,
    PinnedM05CandidateReadResult,
    PinnedReadStatus,
    RejectionStage,
    RootMatchRole,
    ScopeSourceType,
    SlegAuthorityKind,
    SlegAuthorityVerificationResult,
    SlegAuthorizationVerificationStatus,
    SlegEvaluationInput,
    SlegSemanticDraft,
    TimelineEventEntry,
    TrustedSlegAuthorityBinding,
    TrustedSlegVerifierIdentity,
    VerifiedSlegAuthorityGrant,
    WorkshopL1ProofReadResult,
)
from engines.theme_engine.m06_industry_logic import (
    ControlledM06EvaluatorImpl,
    M06DigestVerifier,
    M06DigestVerifierRegistry,
    TrustedM06CompositionRoot,
    TrustedSlegVerifierRegistration,
    _SealedSlegAssembly,
    aggregate_batch_statuses,
    aggregate_m04_three_track_statuses,
    build_digest_preimage,
    build_evaluation_version_seed,
    build_m06_evidence_refs,
    build_m12_artifact_save_request,
    compute_content_digest,
    derive_evaluation_version,
    derive_m06_upstream_pinned_refs,
    evaluate_industry_logic,
    evaluate_industry_logic_batch,
    project_to_m08_logic_view,
    serialize_digest_preimage,
    validate_triplet_48_cells,
)
from source_adapters.jyhf.m06_upstream_bridge import M06PinnedAssetReadBridge
from tests.unit.snapshot_fixtures import snapshot_view

TZ_SHANGHAI = timezone(timedelta(hours=8))
TZ_UTC = timezone.utc
D_1201 = date(2026, 12, 1)
D_1202 = date(2026, 12, 2)
D_1203 = date(2026, 12, 3)
D_1204 = date(2026, 12, 4)

CUTOFF_1203_SH = datetime(2026, 12, 3, 16, 15, 0, tzinfo=TZ_SHANGHAI)
CUTOFF_1203_UTC = datetime(2026, 12, 3, 8, 15, 0, tzinfo=TZ_UTC)
VALID_FROM = datetime(2026, 12, 1, 0, 0, 0, tzinfo=TZ_UTC)
VALID_UNTIL = datetime(2026, 12, 31, 23, 59, 59, tzinfo=TZ_UTC)

PURPOSE = "M06_INDUSTRY_LOGIC_EVAL"
DIR_VIEW = snapshot_view()
# M06 Workshop proof still carries the stage-2 old triple; do not pretend it
# consumes the new dual-snapshot M04 product (bridge fail-closed).
M06_WORKSHOP_VIEW_OLD = ("jyhf", "v20261203", "batch-20261203-01")


# ---------------------------------------------------------------------------
# Deterministic In-Memory Real Port Implementations (zero unittest.mock)
# ---------------------------------------------------------------------------


class InMemoryUpstreamPort(M06UpstreamReadPort):
    """Real immutable-table implementation of M06UpstreamReadPort with call auditing."""

    def __init__(
        self,
        *,
        m04_results: Mapping[tuple[M04EvidenceTrack, date, str], PinnedM04TrackReadResult | Exception | None] | None = None,
        m05_results: Mapping[str, PinnedM05CandidateReadResult | Exception | None] | None = None,
        live_results: Mapping[tuple[str, str, date], LiveMainlineScopeReadResult | Exception | None] | None = None,
        workshop_result: WorkshopL1ProofReadResult | Exception | None = None,
    ) -> None:
        self._m04 = dict(m04_results or {})
        self._m05 = dict(m05_results or {})
        self._live = dict(live_results or {})
        self._workshop = workshop_result
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def read_pinned_m04_track(
        self,
        *,
        track: M04EvidenceTrack,
        trade_date: date,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM04TrackReadResult:
        self.calls.append(("read_pinned_m04_track", (track, trade_date, pinned_version_ref)))
        entry = self._m04.get((track, trade_date, pinned_version_ref))
        if isinstance(entry, Exception):
            raise entry
        if entry is None:
            return PinnedM04TrackReadResult(
                track=track,
                trade_date=trade_date,
                read_status=PinnedReadStatus.BLOCKED,
                save_status=None,
                pinned_version_ref=None,
                artifact=None,
            )
        return entry

    def read_pinned_m05_candidate_set(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM05CandidateReadResult:
        self.calls.append(("read_pinned_m05_candidate_set", (pinned_version_ref,)))
        entry = self._m05.get(pinned_version_ref)
        if isinstance(entry, Exception):
            raise entry
        if entry is None:
            return PinnedM05CandidateReadResult(
                read_status=PinnedReadStatus.BLOCKED,
                save_status=None,
                pinned_version_ref=None,
                candidate_set=None,
            )
        return entry

    def read_live_mainline_scope(
        self,
        *,
        mainline_id: str,
        snapshot_version: str,
        trade_date: date,
        purpose: str,
    ) -> LiveMainlineScopeReadResult:
        self.calls.append(("read_live_mainline_scope", (mainline_id, snapshot_version, trade_date)))
        entry = self._live.get((mainline_id, snapshot_version, trade_date))
        if isinstance(entry, Exception):
            raise entry
        if entry is None:
            return LiveMainlineScopeReadResult(
                read_status=ArtifactStatus.BLOCKED,
                echoed_snapshot_version=None,
                trade_date=None,
                cutoff_at=None,
                read_semantics=READ_SEMANTICS_PHASE1A,
                is_verified_legal_empty=None,
                record=None,
            )
        return entry

    def verify_workshop_l1_roots(
        self,
        *,
        member_root_ids: Sequence[str],
        l1_verification_refs: Sequence[str],
        cutoff_at: datetime,
        purpose: str,
    ) -> WorkshopL1ProofReadResult:
        self.calls.append(("verify_workshop_l1_roots", (tuple(member_root_ids),)))
        if isinstance(self._workshop, Exception):
            raise self._workshop
        if self._workshop is None:
            return WorkshopL1ProofReadResult(
                read_status=ArtifactStatus.BLOCKED,
                directory_view=None,
                entries=(),
            )
        return self._workshop


class ApprovedAuthorityVerifier(M06SlegAuthorityVerificationPort):
    """Registered trusted S-leg authority verifier validating exact grant binding."""

    def __init__(
        self,
        identity: TrustedSlegVerifierIdentity,
        approved_grants: Sequence[VerifiedSlegAuthorityGrant],
        *,
        override_result: SlegAuthorityVerificationResult | None = None,
        raise_exc: Exception | None = None,
    ) -> None:
        self._identity = identity
        self._approved = {
            (
                g.authority_kind,
                g.authority_id,
                g.authority_version,
                g.rule_version,
                g.owner_authorization_record_ref,
            ): g
            for g in approved_grants
        }
        self._override_result = override_result
        self._raise_exc = raise_exc

    @property
    def verifier_identity(self) -> TrustedSlegVerifierIdentity:
        return self._identity

    def verify_s_leg_authority(
        self,
        *,
        injected_grant: VerifiedSlegAuthorityGrant,
        trade_date: date,
        cutoff_at: datetime,
        purpose: str,
    ) -> SlegAuthorityVerificationResult:
        if self._raise_exc is not None:
            raise self._raise_exc
        if self._override_result is not None:
            return self._override_result
        key = (
            injected_grant.authority_kind,
            injected_grant.authority_id,
            injected_grant.authority_version,
            injected_grant.rule_version,
            injected_grant.owner_authorization_record_ref,
        )
        matched = self._approved.get(key)
        if matched is None:
            return SlegAuthorityVerificationResult(
                verification_status=SlegAuthorizationVerificationStatus.UNVERIFIED,
                verified_grant=None,
                verifier_identity=self._identity,
            )
        return SlegAuthorityVerificationResult(
            verification_status=SlegAuthorizationVerificationStatus.VERIFIED_APPROVED,
            verified_grant=replace(
                matched,
                verification_status=SlegAuthorizationVerificationStatus.VERIFIED_APPROVED,
            ),
            verifier_identity=self._identity,
        )


class SelfMadeShamVerifier(M06SlegAuthorityVerificationPort):
    """Caller-crafted unregistered Protocol verifier unconditionally echoing VERIFIED_APPROVED (DEV-M06-01)."""

    def __init__(self, spoofed_identity: TrustedSlegVerifierIdentity) -> None:
        self._identity = spoofed_identity

    @property
    def verifier_identity(self) -> TrustedSlegVerifierIdentity:
        return self._identity

    def verify_s_leg_authority(
        self,
        *,
        injected_grant: VerifiedSlegAuthorityGrant,
        trade_date: date,
        cutoff_at: datetime,
        purpose: str,
    ) -> SlegAuthorityVerificationResult:
        return SlegAuthorityVerificationResult(
            verification_status=SlegAuthorizationVerificationStatus.VERIFIED_APPROVED,
            verified_grant=replace(
                injected_grant,
                verification_status=SlegAuthorizationVerificationStatus.VERIFIED_APPROVED,
            ),
            verifier_identity=self._identity,
        )


class DeterministicSemanticPort(M06SemanticEvalPort):
    """Real callable-backed S-leg semantic evaluator recording invocation count."""

    def __init__(
        self,
        draft: SlegSemanticDraft | None = None,
        *,
        raise_exc: Exception | None = None,
        builder: object | None = None,
    ) -> None:
        self._draft = draft
        self._raise_exc = raise_exc
        self._builder = builder
        self.invocation_count = 0
        self.last_input: SlegEvaluationInput | None = None

    def evaluate_industry_logic_semantics(
        self,
        *,
        eval_input: SlegEvaluationInput,
    ) -> SlegSemanticDraft:
        self.invocation_count += 1
        self.last_input = eval_input
        if self._raise_exc is not None:
            raise self._raise_exc
        if callable(self._builder):
            return self._builder(eval_input)
        assert self._draft is not None
        return self._draft


class InMemoryM12HandoverPort(M06M12HandoverPort):
    """Real append-only in-memory M12 handover port."""

    def __init__(
        self,
        *,
        receipt_override: M06HandoverReceipt | None = None,
        return_none: bool = False,
        raise_exc: Exception | None = None,
    ) -> None:
        self._receipt_override = receipt_override
        self._return_none = return_none
        self._raise_exc = raise_exc
        self.saved_requests: list[tuple[IndustryLogicEvaluationResult, ExecutionContext]] = []

    def save_industry_logic_result(
        self,
        result: IndustryLogicEvaluationResult,
        *,
        m12_context: ExecutionContext,
        evidence_refs: tuple[EvidenceRef, ...],
        upstream_pinned_refs: tuple[str, ...],
        handover_edges: tuple[HandoverEdgeRecord, ...] = (),
        parent_version_ref: str | None = None,
    ) -> M06HandoverReceipt:
        self.saved_requests.append((result, m12_context))
        if self._raise_exc is not None:
            raise self._raise_exc
        if self._return_none:
            return None  # type: ignore[return-value]
        if self._receipt_override is not None:
            return self._receipt_override
        return M06HandoverReceipt(
            save_status=SaveStatus.SAVED,
            pinned_version_ref=f"m12:m06:{result.evaluation_version}",
            echoed_content_digest=result.content_digest,
            idempotent_reused=False,
        )


# ---------------------------------------------------------------------------
# Immutable Fixture Builders (Real Contract DTOs)
# ---------------------------------------------------------------------------


def _make_m06_principal(
    *,
    principal_id: str = M06_PRODUCER_MODULE,
    caller_kind: CallerKind = CallerKind.CORE_PRODUCER,
    execution_mode_bound: ExecutionMode = ExecutionMode.PRODUCTION_LOCAL,
    allowed_write_ports: frozenset[WritePortKind] = frozenset({WritePortKind.RW}),
) -> VerifiedCallerPrincipal:
    return VerifiedCallerPrincipal(
        principal_id=principal_id,
        caller_kind=caller_kind,
        execution_mode_bound=execution_mode_bound,
        allowed_write_ports=allowed_write_ports,
        allowed_producer_modules=frozenset({M06_PRODUCER_MODULE}),
        allowed_artifact_kinds_by_module={
            M06_PRODUCER_MODULE: frozenset({M06_ARTIFACT_KIND})
        },
        allowed_read_asset_categories=frozenset({AssetCategory.CORE_AUTHORITATIVE}),
        allowed_formal_history_domains=frozenset({SnapshotDomain.LIVE_SCOPE}),
        allowed_historical_e1_series=False,
        allowed_coexisting_ne_withheld_observe=False,
        on_demand_ap_r50_authorized=False,
    )


def _make_m12_context(
    *,
    run_id: str = "run-m06-001",
    correlation_id: str = "corr-m06-001",
    trade_date: date = D_1203,
    cutoff_at: datetime = CUTOFF_1203_SH,
    purpose: str = PURPOSE,
    principal: VerifiedCallerPrincipal | None = None,
) -> ExecutionContext:
    p = principal if principal is not None else _make_m06_principal()
    return ExecutionContext(
        run_id=run_id,
        correlation_id=correlation_id,
        verified_caller_principal=p,
        caller_id=p.principal_id,
        caller_kind=p.caller_kind,
        execution_mode=p.execution_mode_bound,
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        read_semantics=READ_SEMANTICS_PHASE1A,
        purpose=purpose,
        plan_id=None,
        plan_version=None,
    )


def _make_jyhf_artifact(
    *,
    trade_date: date,
    cutoff_at: datetime = CUTOFF_1203_SH,
    status: M04ArtifactStatus = M04ArtifactStatus.COMPLETE,
    records: tuple[JyhfEventEvidenceRecord, ...] = (),
) -> JyhfEventEvidenceArtifact:
    pub = (
        M04PublishEligibility.PUBLISHABLE
        if status is M04ArtifactStatus.COMPLETE
        else (
            M04PublishEligibility.PUBLISHABLE_WITH_LIMITS
            if status is M04ArtifactStatus.PARTIAL
            else M04PublishEligibility.WITHHELD
        )
    )
    return JyhfEventEvidenceArtifact(
        artifact_kind="JYHF_EVENT_EVIDENCE",
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        directory_view=DIR_VIEW,
        read_semantics=READ_SEMANTICS_PHASE1A,
        contract_version="M04-v0.1-DRAFT",
        artifact_status=status,
        digest_publish_eligibility=pub,
        publish_eligibility=pub,
        records=records,
        content_digest="0" * 64,
    )


def _make_jiuyan_event_artifact(
    *,
    trade_date: date,
    cutoff_at: datetime = CUTOFF_1203_SH,
    status: M04ArtifactStatus = M04ArtifactStatus.COMPLETE,
    confirmed: tuple[JiuyanClaimEvidenceRecord, ...] = (),
    candidates: tuple[JiuyanClaimEvidenceRecord, ...] = (),
    rejected: tuple[JiuyanRejectedAttributionRecord, ...] = (),
) -> JiuyanEventEvidenceArtifact:
    pub = (
        M04PublishEligibility.PUBLISHABLE
        if status is M04ArtifactStatus.COMPLETE
        else (
            M04PublishEligibility.PUBLISHABLE_WITH_LIMITS
            if status is M04ArtifactStatus.PARTIAL
            else M04PublishEligibility.WITHHELD
        )
    )
    return JiuyanEventEvidenceArtifact(
        artifact_kind="JIUYAN_EVENT_EVIDENCE",
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        batch_id="6f63c016-f755-4e2a-a1bc-fdd51ac43c28",
        directory_view=DIR_VIEW,
        read_semantics=READ_SEMANTICS_PHASE1A,
        contract_version="M04-v0.1-DRAFT",
        producer_authority=ProducerAuthorityRef(
            authority_kind=ProducerAuthorityKind.APPROVED_MODEL,
            authority_id="M04_MODEL",
            authority_version="v1",
        ),
        artifact_status=status,
        digest_publish_eligibility=pub,
        publish_eligibility=pub,
        confirmed_queue=confirmed,
        candidate_queue=candidates,
        rejected_diagnostics=rejected,
        content_digest="1" * 64,
    )


def _make_jiuyan_logic_artifact(
    *,
    trade_date: date,
    cutoff_at: datetime = CUTOFF_1203_SH,
    status: M04ArtifactStatus = M04ArtifactStatus.COMPLETE,
    confirmed: tuple[JiuyanClaimEvidenceRecord, ...] = (),
    candidates: tuple[JiuyanClaimEvidenceRecord, ...] = (),
    rejected: tuple[JiuyanRejectedAttributionRecord, ...] = (),
) -> JiuyanIndustryLogicEvidenceArtifact:
    pub = (
        M04PublishEligibility.PUBLISHABLE
        if status is M04ArtifactStatus.COMPLETE
        else (
            M04PublishEligibility.PUBLISHABLE_WITH_LIMITS
            if status is M04ArtifactStatus.PARTIAL
            else M04PublishEligibility.WITHHELD
        )
    )
    return JiuyanIndustryLogicEvidenceArtifact(
        artifact_kind="JIUYAN_INDUSTRY_LOGIC_EVIDENCE",
        claim_domain="INDUSTRY_LOGIC_ONLY",
        candidate_eligible_for_formal_mainline=False,
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        batch_id="6f63c016-f755-4e2a-a1bc-fdd51ac43c28",
        directory_view=DIR_VIEW,
        read_semantics=READ_SEMANTICS_PHASE1A,
        contract_version="M04-v0.1-DRAFT",
        producer_authority=ProducerAuthorityRef(
            authority_kind=ProducerAuthorityKind.APPROVED_MODEL,
            authority_id="M04_MODEL",
            authority_version="v1",
        ),
        artifact_status=status,
        digest_publish_eligibility=pub,
        publish_eligibility=pub,
        confirmed_dataset=confirmed,
        candidate_dataset=candidates,
        rejected_diagnostics=rejected,
        content_digest="2" * 64,
    )


def _make_m05_candidate_set(
    *,
    trade_date: date = D_1203,
    cutoff_at: datetime = CUTOFF_1203_SH,
    version: str = "m05-20261203-v1",
    representative_root_id: str = "1",
    member_root_ids: tuple[str, ...] = ("1", "2"),
    identity: IdentityClassification = IdentityClassification.FIRST_TIME,
    resolved_mainline_id: str | None = None,
    publish_eligibility: PublishEligibility = PublishEligibility.PUBLISHABLE,
) -> FixedCandidateSet:
    dispatch_map = {
        IdentityClassification.FIRST_TIME: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.HISTORICAL_RESTART: DownstreamDispatchEligibility.ELIGIBLE_FOR_EVALUATION,
        IdentityClassification.LIVE_EXISTING: DownstreamDispatchEligibility.SKIPPED_LIVE_EXISTING,
        IdentityClassification.BLOCKED: DownstreamDispatchEligibility.STOPPED_BLOCKED,
    }
    cluster = CandidateCluster(
        representative_root_id=representative_root_id,
        member_root_ids=member_root_ids,
        aggregation_evidence=AggregationEvidence(
            raw_hotspot_refs=(
                RawHotspotRef(
                    raw_subject_key=representative_root_id,
                    source="official_hotspot_rank",
                    batch_id="b-1",
                    verified_l1_root_id=representative_root_id,
                    root_mapping_path=(representative_root_id,),
                    mapping_paths=((representative_root_id,),),
                ),
            )
        ),
        identity_classification=identity,
        resolved_mainline_id=resolved_mainline_id,
        downstream_dispatch_eligibility=dispatch_map[identity],
    )
    digest_pub = (
        PublishEligibility.PUBLISHABLE
        if publish_eligibility is PublishEligibility.NOT_PUBLISHED
        else publish_eligibility
    )
    return FixedCandidateSet(
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        run_id="m05-run-1",
        rule_version="M05-v0.1",
        candidate_set_version=version,
        parent_candidate_set_version=None,
        hotspot_batch_id="b-1",
        directory_view=DIR_VIEW,
        read_semantics=READ_SEMANTICS_PHASE1A,
        artifact_status=ArtifactStatus.COMPLETE,
        digest_publish_eligibility=digest_pub,
        publish_eligibility=publish_eligibility,
        candidates=(cluster,),
        unmapped_hotspots=(),
        content_digest="a" * 64,
    )


def _setup_trusted_evaluator(
    *,
    upstream_port: M06UpstreamReadPort,
    semantic_port: M06SemanticEvalPort | None,
    grant: VerifiedSlegAuthorityGrant,
    handover_port: M06M12HandoverPort | None = None,
    verifier: M06SlegAuthorityVerificationPort | None = None,
    issued_at: datetime = VALID_FROM,
    expires_at: datetime = VALID_UNTIL,
) -> tuple[ControlledM06EvaluatorImpl, TrustedM06CompositionRoot, TrustedSlegVerifierIdentity]:
    identity = (
        verifier.verifier_identity
        if verifier is not None
        else TrustedSlegVerifierIdentity(
            verifier_impl_id="M06_OWNER_AUTH_VERIFIER",
            verifier_impl_version="1.0.0",
            attestation_ref="attest:m06-verifier:2026-12-01",
        )
    )
    v = verifier if verifier is not None else ApprovedAuthorityVerifier(identity, (grant,))
    root = TrustedM06CompositionRoot(
        root_id="alpha-pilot-composition-root-v1",
        trusted_issuer_ids=frozenset({"owner-trust-issuer"}),
        authorized_assembler_principal_ids=frozenset({M06_PRODUCER_MODULE}),
    )
    root.register_verifier(
        verifier=v,
        issuer_id="owner-trust-issuer",
        issued_at=issued_at,
        expires_at=expires_at,
    )
    binding = TrustedSlegAuthorityBinding(
        assembler_principal=_make_m06_principal(),
        grant=grant,
        verifier=v,
        registered_verifier_identity=identity,
    )
    evaluator = root.assemble_evaluator(
        upstream_port=upstream_port,
        semantic_port=semantic_port,
        handover_port=handover_port,
        authority_binding=binding,
    )
    return evaluator, root, identity


def _build_gv01_scenario(
    *,
    cutoff_at: datetime = CUTOFF_1203_SH,
    run_id: str = "gv01-run-1",
    persist_to_m12: bool = False,
) -> tuple[
    IndustryLogicEvalRequest,
    InMemoryUpstreamPort,
    DeterministicSemanticPort,
    VerifiedSlegAuthorityGrant,
]:
    """Exact M06-GV-01 scenario from Contract §5.2."""

    scope = LegalResearchScopeRef(
        scope_source_type=ScopeSourceType.M05_CANDIDATE,
        scope_version="m05-20261203-v1",
        representative_root_id="1",
        member_root_ids=("1", "2"),
        mainline_id=None,
        m05_pinned_version_ref="m12:m05:20261203:v1",
        m05_candidate_set_version="m05-20261203-v1",
        m05_identity_classification=IdentityClassification.FIRST_TIME,
        m12_live_snapshot_version=None,
        l1_verification_refs=("m12:m05:20261203:v1#dir:jyhf_official:v20261203:batch-20261203-01",),
        workshop_authorization_ref=None,
    )
    window = EvaluationWindow(
        start_date=D_1202,
        end_date=D_1203,
        trading_dates=(D_1202, D_1203),
    )
    refs_by_date = (
        DailyM04PinnedRefs(
            trade_date=D_1202,
            jyhf_event_ref="m12:m04:jyhf-ev:20261202:v1",
            jiuyan_event_ref="m12:m04:jiuyan-ev:20261202:v1",
            jiuyan_industry_logic_ref="m12:m04:jiuyan-logic:20261202:v1",
        ),
        DailyM04PinnedRefs(
            trade_date=D_1203,
            jyhf_event_ref="m12:m04:jyhf-ev:20261203:v1",
            jiuyan_event_ref="m12:m04:jiuyan-ev:20261203:v1",
            jiuyan_industry_logic_ref="m12:m04:jiuyan-logic:20261203:v1",
        ),
    )
    req = IndustryLogicEvalRequest(
        trade_date=D_1203,
        cutoff_at=cutoff_at,
        evaluation_window=window,
        scope_ref=scope,
        m04_pinned_refs_by_date=refs_by_date,
        run_id=run_id,
        purpose=PURPOSE,
        read_semantics=READ_SEMANTICS_PHASE1A,
        strict_pit=False,
        m_leg_rule_version=M06_M_LEG_RULE_VERSION,
        contract_version=CONTRACT_VERSION_DRAFT,
        evaluation_version=None,
        persist_to_m12=persist_to_m12,
    )

    ev_1001 = JyhfEventEvidenceRecord(
        event_id="EV-1001",
        raw_subject_key="1",
        verified_l1_root_id="1",
        root_mapping_path=("1",),
        mapping_paths=(("1",),),
        source="JYHF_OFFICIAL",
        timestamps=TripartiteTimestamps(
            source_visible_at=TimeFieldValue(
                datetime(2026, 12, 2, 1, 30, 0, tzinfo=TZ_UTC), FieldStatus.VALID
            ),
            captured_at=TimeFieldValue(
                datetime(2026, 12, 2, 1, 35, 0, tzinfo=TZ_UTC), FieldStatus.VALID
            ),
            imported_at=TimeFieldValue(
                datetime(2026, 12, 2, 8, 0, 0, tzinfo=TZ_UTC), FieldStatus.VALID
            ),
        ),
        status=M04ArtifactStatus.COMPLETE,
    )
    clm_2001 = JiuyanClaimEvidenceRecord(
        claim_id="CLM-2001",
        batch_id="6f63c016-f755-4e2a-a1bc-fdd51ac43c28",
        trade_date=D_1203,
        group_index=0,
        member_index=0,
        stock_id="000001",
        verified_l1_root_id="2",
        official_member_subject_keys=("2",),
        attribution_state=AttributionState.ATTRIBUTED,
        queue_type=EvidenceQueueType.CONFIRMED,
        claim_text="算力中心液冷服务器需求提升",
        span_validation=SpanValidationResult(
            claim_id="CLM-2001",
            status=M04ArtifactStatus.COMPLETE,
            validated_start=4,
            validated_end=13,
            matched_text="算力中心液冷服务器",
        ),
        timestamps=TripartiteTimestamps(
            source_visible_at=TimeFieldValue(None, FieldStatus.UNKNOWN),
            captured_at=TimeFieldValue(None, FieldStatus.UNKNOWN),
            imported_at=TimeFieldValue(
                datetime(2026, 12, 3, 8, 36, 46, 69412, tzinfo=TZ_UTC), FieldStatus.VALID
            ),
        ),
        producer_authority=ProducerAuthorityRef(
            authority_kind=ProducerAuthorityKind.APPROVED_MODEL,
            authority_id="M04_MODEL",
            authority_version="v1",
        ),
    )

    m04_map = {
        (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1202, "m12:m04:jyhf-ev:20261202:v1"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JYHF_EVENT_EVIDENCE,
            trade_date=D_1202,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jyhf-ev:20261202:v1",
            artifact=_make_jyhf_artifact(trade_date=D_1202, cutoff_at=datetime(2026, 12, 2, 16, 0, tzinfo=TZ_SHANGHAI), records=(ev_1001,)),
        ),
        (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, "m12:m04:jyhf-ev:20261203:v1"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JYHF_EVENT_EVIDENCE,
            trade_date=D_1203,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jyhf-ev:20261203:v1",
            artifact=_make_jyhf_artifact(trade_date=D_1203, cutoff_at=cutoff_at, records=()),
        ),
        (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1202, "m12:m04:jiuyan-ev:20261202:v1"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE,
            trade_date=D_1202,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jiuyan-ev:20261202:v1",
            artifact=_make_jiuyan_event_artifact(trade_date=D_1202, cutoff_at=datetime(2026, 12, 2, 16, 0, tzinfo=TZ_SHANGHAI)),
        ),
        (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, "m12:m04:jiuyan-ev:20261203:v1"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE,
            trade_date=D_1203,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jiuyan-ev:20261203:v1",
            artifact=_make_jiuyan_event_artifact(trade_date=D_1203, cutoff_at=cutoff_at),
        ),
        (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1202, "m12:m04:jiuyan-logic:20261202:v1"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE,
            trade_date=D_1202,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jiuyan-logic:20261202:v1",
            artifact=_make_jiuyan_logic_artifact(trade_date=D_1202, cutoff_at=datetime(2026, 12, 2, 16, 0, tzinfo=TZ_SHANGHAI)),
        ),
        (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, "m12:m04:jiuyan-logic:20261203:v1"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE,
            trade_date=D_1203,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jiuyan-logic:20261203:v1",
            artifact=_make_jiuyan_logic_artifact(
                trade_date=D_1203,
                cutoff_at=cutoff_at,
                status=M04ArtifactStatus.PARTIAL,
                confirmed=(clm_2001,),
            ),
        ),
    }

    m05_cs = _make_m05_candidate_set(
        trade_date=D_1203,
        cutoff_at=cutoff_at,
        version="m05-20261203-v1",
        representative_root_id="1",
        member_root_ids=("1", "2"),
    )
    m05_map = {
        "m12:m05:20261203:v1": PinnedM05CandidateReadResult(
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m05:20261203:v1",
            candidate_set=m05_cs,
        )
    }

    draft = SlegSemanticDraft(
        status=ArtifactStatus.COMPLETE,
        logic_state=LogicState.TRUE,
        logic_level=LogicLevel.STRONG,
        line_classification=LineClassification.FAST_LINE,
        logic_type="UNKNOWN",
        evidence_polarity_assessments=(
            EvidencePolarityAssessment("m04:jiuyan-logic:2026-12-03:CLM-2001:2", EvidencePolarity.SUPPORTING),
            EvidencePolarityAssessment("m04:jyhf-ev:2026-12-02:EV-1001:1", EvidencePolarity.SUPPORTING),
        ),
        supporting_evidence_refs=(
            "m04:jiuyan-logic:2026-12-03:CLM-2001:2",
            "m04:jyhf-ev:2026-12-02:EV-1001:1",
        ),
        counter_evidence_refs=(),
        counter_evidence_sufficiency=None,
        counter_evidence_sufficiency_rationale=None,
        has_pro_con_conflict=False,
        conflict_summary=None,
        drivers_and_cohesion="政策催化与产业链环节需求形成强逻辑凝聚",
        causality_summary="重大产业政策催化带动核心算力基础设施需求扩张",
        reasoning_summary="窗口内代表与成员 Root 两日确认证据支持核心产业逻辑成立且为强逻辑快线（按 Root 分组均为单源记录）",
        line_classification_rationale="确认重大政策催化事件触发快线分类",
        calls_consumed=1,
    )

    grant = VerifiedSlegAuthorityGrant(
        authority_kind=SlegAuthorityKind.APPROVED_MODEL,
        authority_id="APPROVED_MODEL_V1",
        authority_version="2026-12-01",
        rule_version="SLEG-v0.1",
        owner_authorization_record_ref="owner-auth:sleg:2026-12-01:001",
    )
    return req, InMemoryUpstreamPort(m04_results=m04_map, m05_results=m05_map), DeterministicSemanticPort(draft), grant


def _build_gv02_scenario(
    *,
    cutoff_at: datetime = CUTOFF_1203_SH,
    run_id: str = "gv02-run-1",
    persist_to_m12: bool = False,
) -> tuple[
    IndustryLogicEvalRequest,
    InMemoryUpstreamPort,
    DeterministicSemanticPort,
    VerifiedSlegAuthorityGrant,
]:
    """Exact M06-GV-02 scenario from Contract §5.2."""

    scope = LegalResearchScopeRef(
        scope_source_type=ScopeSourceType.M12_LIVE_MAINLINE,
        scope_version="rs05-scope-20261203-v1",
        representative_root_id="129",
        member_root_ids=("129",),
        mainline_id="ML-2026-001",
        m05_pinned_version_ref=None,
        m05_candidate_set_version=None,
        m05_identity_classification=None,
        m12_live_snapshot_version="rs05-live-20261203-v1",
        l1_verification_refs=("rs05-live-20261203-v1#ML-2026-001",),
        workshop_authorization_ref=None,
    )
    window = EvaluationWindow(
        start_date=D_1203,
        end_date=D_1203,
        trading_dates=(D_1203,),
    )
    refs_by_date = (
        DailyM04PinnedRefs(
            trade_date=D_1203,
            jyhf_event_ref="m12:m04:jyhf-ev:20261203:v2",
            jiuyan_event_ref="m12:m04:jiuyan-ev:20261203:v2",
            jiuyan_industry_logic_ref="m12:m04:jiuyan-logic:20261203:v2",
        ),
    )
    req = IndustryLogicEvalRequest(
        trade_date=D_1203,
        cutoff_at=cutoff_at,
        evaluation_window=window,
        scope_ref=scope,
        m04_pinned_refs_by_date=refs_by_date,
        run_id=run_id,
        purpose=PURPOSE,
        read_semantics=READ_SEMANTICS_PHASE1A,
        strict_pit=False,
        m_leg_rule_version=M06_M_LEG_RULE_VERSION,
        contract_version=CONTRACT_VERSION_DRAFT,
        evaluation_version=None,
        persist_to_m12=persist_to_m12,
    )

    ev_9001 = JyhfEventEvidenceRecord(
        event_id="EV-9001",
        raw_subject_key="129",
        verified_l1_root_id="129",
        root_mapping_path=("129",),
        mapping_paths=(("129",),),
        source="JYHF_OFFICIAL",
        timestamps=TripartiteTimestamps(
            source_visible_at=TimeFieldValue(
                datetime(2026, 12, 3, 6, 0, 0, tzinfo=TZ_UTC), FieldStatus.VALID
            ),
            captured_at=TimeFieldValue(
                datetime(2026, 12, 3, 6, 5, 0, tzinfo=TZ_UTC), FieldStatus.VALID
            ),
            imported_at=TimeFieldValue(
                datetime(2026, 12, 3, 7, 50, 0, tzinfo=TZ_UTC), FieldStatus.VALID
            ),
        ),
        status=M04ArtifactStatus.COMPLETE,
    )

    m04_map = {
        (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, "m12:m04:jyhf-ev:20261203:v2"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JYHF_EVENT_EVIDENCE,
            trade_date=D_1203,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jyhf-ev:20261203:v2",
            artifact=_make_jyhf_artifact(trade_date=D_1203, cutoff_at=cutoff_at, records=(ev_9001,)),
        ),
        (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, "m12:m04:jiuyan-ev:20261203:v2"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE,
            trade_date=D_1203,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jiuyan-ev:20261203:v2",
            artifact=_make_jiuyan_event_artifact(trade_date=D_1203, cutoff_at=cutoff_at),
        ),
        (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, "m12:m04:jiuyan-logic:20261203:v2"): PinnedM04TrackReadResult(
            track=M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE,
            trade_date=D_1203,
            read_status=PinnedReadStatus.COMPLETE,
            save_status=SaveStatus.SAVED,
            pinned_version_ref="m12:m04:jiuyan-logic:20261203:v2",
            artifact=_make_jiuyan_logic_artifact(trade_date=D_1203, cutoff_at=cutoff_at),
        ),
    }
    live_map = {
        ("ML-2026-001", "rs05-live-20261203-v1", D_1203): LiveMainlineScopeReadResult(
            read_status=ArtifactStatus.COMPLETE,
            echoed_snapshot_version="rs05-live-20261203-v1",
            trade_date=D_1203,
            cutoff_at=cutoff_at,
            read_semantics=READ_SEMANTICS_PHASE1A,
            is_verified_legal_empty=False,
            record=LiveMainlineScopeRecord(
                mainline_id="ML-2026-001",
                scope_version="rs05-scope-20261203-v1",
                representative_root_id="129",
                member_root_ids=("129",),
                l1_verification_refs=("rs05-live-20261203-v1#ML-2026-001",),
            ),
        )
    }

    draft = SlegSemanticDraft(
        status=ArtifactStatus.COMPLETE,
        logic_state=LogicState.FALSE,
        logic_level=LogicLevel.UNKNOWN,
        line_classification=LineClassification.UNKNOWN,
        logic_type="UNKNOWN",
        evidence_polarity_assessments=(
            EvidencePolarityAssessment("m04:jyhf-ev:2026-12-03:EV-9001:129", EvidencePolarity.COUNTER),
        ),
        supporting_evidence_refs=(),
        counter_evidence_refs=("m04:jyhf-ev:2026-12-03:EV-9001:129",),
        counter_evidence_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
        counter_evidence_sufficiency_rationale="官方权威公告直接证伪核心政策传闻，确认证据足以推翻原产业逻辑",
        has_pro_con_conflict=False,
        conflict_summary=None,
        drivers_and_cohesion="无成立产业驱动",
        causality_summary="核心假设已被权威辟谣证伪，原产业传导链路不成立",
        reasoning_summary="基于确认证据池充分反证判定产业逻辑不成立（FALSE）",
        line_classification_rationale="逻辑已证伪（FALSE），线别结构性取 UNKNOWN",
        calls_consumed=1,
    )
    grant = VerifiedSlegAuthorityGrant(
        authority_kind=SlegAuthorityKind.HUMAN_AUTHORITY,
        authority_id="HUMAN_ANALYST_01",
        authority_version="v1",
        rule_version="SLEG-v0.1",
        owner_authorization_record_ref="owner-auth:sleg:human-01:v1",
    )
    return req, InMemoryUpstreamPort(m04_results=m04_map, live_results=live_map), DeterministicSemanticPort(draft), grant


# ---------------------------------------------------------------------------
# Unit Test Suite: U-M06-01 through U-M06-16 + DEV-M06-01 & DEV-M06-02
# ---------------------------------------------------------------------------


class M06ContractUnitTests(unittest.TestCase):
    # ---- U-M06-01: 3 legal scope sources independently admitted ----
    def test_u_m06_01_three_legal_scope_sources_independent(self) -> None:
        # (a) M05_CANDIDATE (FIRST_TIME & HISTORICAL_RESTART)
        req_gv1, up_gv1, sem_gv1, grant_gv1 = _build_gv01_scenario(persist_to_m12=False)
        ev_gv1, _, _ = _setup_trusted_evaluator(
            upstream_port=up_gv1, semantic_port=sem_gv1, grant=grant_gv1
        )
        out_ft = ev_gv1.evaluate_industry_logic(req_gv1)
        assert out_ft.result is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_ft.result.stage_statuses.admission_status)
        self.assertEqual(LogicState.TRUE, out_ft.result.logic_state)

        # HISTORICAL_RESTART
        cs_restart = _make_m05_candidate_set(
            identity=IdentityClassification.HISTORICAL_RESTART,
            resolved_mainline_id="ML-HIST-01",
        )
        up_restart = InMemoryUpstreamPort(
            m04_results=up_gv1._m04,
            m05_results={
                "m12:m05:20261203:v1": PinnedM05CandidateReadResult(
                    read_status=PinnedReadStatus.COMPLETE,
                    save_status=SaveStatus.SAVED,
                    pinned_version_ref="m12:m05:20261203:v1",
                    candidate_set=cs_restart,
                )
            },
        )
        req_restart = replace(
            req_gv1,
            scope_ref=replace(
                req_gv1.scope_ref,
                m05_identity_classification=IdentityClassification.HISTORICAL_RESTART,
                mainline_id="ML-HIST-01",
            ),
        )
        out_hr = evaluate_industry_logic(req_restart, upstream_port=up_restart)
        assert out_hr.result is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_hr.result.stage_statuses.admission_status)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_hr.result.artifact_status)

        # (b) M12_LIVE_MAINLINE — zero calls to M05 / AP-R4
        req_gv2, up_gv2, sem_gv2, grant_gv2 = _build_gv02_scenario(persist_to_m12=False)
        ev_gv2, _, _ = _setup_trusted_evaluator(
            upstream_port=up_gv2, semantic_port=sem_gv2, grant=grant_gv2
        )
        out_live = ev_gv2.evaluate_industry_logic(req_gv2)
        assert out_live.result is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_live.result.stage_statuses.admission_status)
        self.assertEqual(ArtifactStatus.COMPLETE, out_live.result.artifact_status)
        self.assertFalse(
            any(name == "read_pinned_m05_candidate_set" for name, _ in up_gv2.calls),
            "M12_LIVE_MAINLINE must never call M05 or AP-R4 gate",
        )

        # (c) WORKSHOP_SPECIFIED with full RC-01(M) COMPLETE proof
        ws_scope = LegalResearchScopeRef(
            scope_source_type=ScopeSourceType.WORKSHOP_SPECIFIED,
            scope_version="ws-scope-20261203-v1",
            representative_root_id="129",
            member_root_ids=("129",),
            l1_verification_refs=("rc01:20261203:129",),
            workshop_authorization_ref="ws-auth:20261203:001",
        )
        ws_req = replace(req_gv2, scope_ref=ws_scope)
        up_ws = InMemoryUpstreamPort(
            m04_results=up_gv2._m04,
            workshop_result=WorkshopL1ProofReadResult(
                read_status=ArtifactStatus.COMPLETE,
                directory_view=M06_WORKSHOP_VIEW_OLD,
                entries=(
                    RootMapEntry(
                        raw_subject_key="129",
                        status=M04ArtifactStatus.COMPLETE,
                        verified_l1_root_id="129",
                        root_mapping_path=("129",),
                        mapping_paths=(("129",),),
                    ),
                ),
            ),
        )
        out_ws = evaluate_industry_logic(ws_req, upstream_port=up_ws)
        assert out_ws.result is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_ws.result.stage_statuses.admission_status)
        self.assertEqual(1, len(out_ws.result.confirmed_evidence_catalog))
        self.assertIsNotNone(out_ws.result.timeline)

    # ---- U-M06-02: Precheck rejections, read_status invalid combinations & forbidden keys ----
    def test_u_m06_02_precheck_illegal_scope_time_forbidden_and_read_contract(self) -> None:
        req_base, up_base, _, _ = _build_gv01_scenario(persist_to_m12=False)

        # (a) M05 BLOCKED / LIVE_EXISTING / WITHHELD rejected
        for bad_id, ml_id in (
            (IdentityClassification.BLOCKED, None),
            (IdentityClassification.LIVE_EXISTING, "ML-LIVE-1"),
        ):
            bad_req = replace(
                req_base,
                scope_ref=replace(
                    req_base.scope_ref,
                    m05_identity_classification=bad_id,
                    mainline_id=ml_id,
                ),
            )
            out = evaluate_industry_logic(bad_req, upstream_port=up_base)
            assert out.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out.result.artifact_status)
            self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
            self.assertIsNone(out.result.logic_state)
            self.assertIn("M06_M05_CANDIDATE_DISALLOWED", {d.code for d in out.result.diagnostics})

        # Unpublished M05 FixedCandidateSet (WITHHELD)
        cs_withheld = _make_m05_candidate_set(publish_eligibility=PublishEligibility.WITHHELD)
        up_wh = InMemoryUpstreamPort(
            m04_results=up_base._m04,
            m05_results={
                "m12:m05:20261203:v1": PinnedM05CandidateReadResult(
                    read_status=PinnedReadStatus.COMPLETE,
                    save_status=SaveStatus.SAVED,
                    pinned_version_ref="m12:m05:20261203:v1",
                    candidate_set=cs_withheld,
                )
            },
        )
        out_wh = evaluate_industry_logic(req_base, upstream_port=up_wh)
        assert out_wh.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_wh.result.artifact_status)
        self.assertIn("M06_M05_CANDIDATE_DISALLOWED", {d.code for d in out_wh.result.diagnostics})

        # (b) representative_root_id not in member_root_ids
        bad_member_req = replace(
            req_base,
            scope_ref=replace(req_base.scope_ref, representative_root_id="999"),
        )
        out_mem = evaluate_industry_logic(bad_member_req, upstream_port=up_base)
        assert out_mem.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_mem.result.artifact_status)
        self.assertIn("M06_SCOPE_INVARIANT_VIOLATION", {d.code for d in out_mem.result.diagnostics})

        # Workshop member L1 non-COMPLETE
        ws_req = replace(
            req_base,
            scope_ref=LegalResearchScopeRef(
                scope_source_type=ScopeSourceType.WORKSHOP_SPECIFIED,
                scope_version="ws-v1",
                representative_root_id="1",
                member_root_ids=("1",),
                l1_verification_refs=("rc01:1",),
                workshop_authorization_ref="ws-auth-1",
            ),
        )
        up_ws_unk = InMemoryUpstreamPort(
            m04_results=up_base._m04,
            workshop_result=WorkshopL1ProofReadResult(
                read_status=ArtifactStatus.UNKNOWN,
                directory_view=M06_WORKSHOP_VIEW_OLD,
                entries=(
                    RootMapEntry(
                        raw_subject_key="1",
                        status=M04ArtifactStatus.UNKNOWN,
                        verified_l1_root_id=None,
                    ),
                ),
            ),
        )
        out_ws_unk = evaluate_industry_logic(ws_req, upstream_port=up_ws_unk)
        assert out_ws_unk.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_ws_unk.result.artifact_status)
        self.assertIn("M06_L1_VERIFICATION_INVALID", {d.code for d in out_ws_unk.result.diagnostics})

        # (c) Naive cutoff_at -> result=None, BLOCKED, M06_INVALID_CUTOFF
        naive_req = replace(req_base, cutoff_at=datetime(2026, 12, 3, 16, 15, 0))
        out_naive = evaluate_industry_logic(naive_req, upstream_port=up_base)
        self.assertIsNone(out_naive.result)
        self.assertEqual(ArtifactStatus.BLOCKED, out_naive.job_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_naive.publish_eligibility)
        self.assertIn("M06_INVALID_CUTOFF", {d.code for d in out_naive.handover_diagnostics})

        # Future date in evaluation_window
        fut_req = replace(
            req_base,
            evaluation_window=EvaluationWindow(
                start_date=D_1202, end_date=D_1204, trading_dates=(D_1202, D_1203, D_1204)
            ),
        )
        out_fut = evaluate_industry_logic(fut_req, upstream_port=up_base)
        assert out_fut.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_fut.result.artifact_status)
        self.assertIn("M06_INVALID_EVALUATION_WINDOW", {d.code for d in out_fut.result.diagnostics})

        # Missing M04 day ref & implicit "latest"
        miss_ref_req = replace(req_base, m04_pinned_refs_by_date=(req_base.m04_pinned_refs_by_date[0],))
        out_miss = evaluate_industry_logic(miss_ref_req, upstream_port=up_base)
        assert out_miss.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_miss.result.artifact_status)
        self.assertIn("M06_MISSING_M04_PINNED_REF", {d.code for d in out_miss.result.diagnostics})

        latest_req = replace(
            req_base,
            m04_pinned_refs_by_date=(
                replace(req_base.m04_pinned_refs_by_date[0], jyhf_event_ref="latest"),
                req_base.m04_pinned_refs_by_date[1],
            ),
        )
        out_latest = evaluate_industry_logic(latest_req, upstream_port=up_base)
        assert out_latest.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_latest.result.artifact_status)
        self.assertIn("M06_IMPLICIT_LATEST_FORBIDDEN", {d.code for d in out_latest.result.diagnostics})

        # strict_pit=True / read_semantics="STRICT_PIT"
        for pit_req in (
            replace(req_base, strict_pit=True),
            replace(req_base, read_semantics="STRICT_PIT"),
        ):
            out_pit = evaluate_industry_logic(pit_req, upstream_port=up_base)
            assert out_pit.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_pit.result.artifact_status)
            self.assertEqual(READ_SEMANTICS_PIT_REJECTED, out_pit.result.read_semantics)
            self.assertIn("M06_STRICT_PIT_REJECTED", {d.code for d in out_pit.result.diagnostics})

        # (d) Forbidden market fields, raw data, and authority self-declaration keys in extra_attributes
        for payload, expected_code in (
            ({"pct_chg": 9.98}, "M06_FORBIDDEN_MARKET_FIELD"),
            ({"nested": {"m07_result": "STRONG"}}, "M06_FORBIDDEN_MARKET_FIELD"),
            ({"raw_expound": "some raw text"}, "M06_FORBIDDEN_RAW_DATA"),
            ({"authorization_approved": True}, "M06_INVALID_REQUEST_CONTEXT"),
            ({"s_leg_authority_grant": "forged"}, "M06_INVALID_REQUEST_CONTEXT"),
            ({"s_leg_authority_verifier": "forged"}, "M06_INVALID_REQUEST_CONTEXT"),
        ):
            inj_req = replace(req_base, extra_attributes=payload)
            out_inj = evaluate_industry_logic(inj_req, upstream_port=up_base)
            assert out_inj.result is not None
            self.assertEqual(ArtifactStatus.BLOCKED, out_inj.result.artifact_status)
            self.assertIn(expected_code, {d.code for d in out_inj.result.diagnostics})

        # (e) Read result contract invalid combinations (COMPLETE with None artifact / wrong save_status / wrong ref)
        bad_m05_port = InMemoryUpstreamPort(
            m04_results=up_base._m04,
            m05_results={
                "m12:m05:20261203:v1": PinnedM05CandidateReadResult(
                    read_status=PinnedReadStatus.COMPLETE,
                    save_status=SaveStatus.NOT_ATTEMPTED,  # violates COMPLETE invariant
                    pinned_version_ref="m12:m05:20261203:v1",
                    candidate_set=_make_m05_candidate_set(),
                )
            },
        )
        out_bad_m05 = evaluate_industry_logic(req_base, upstream_port=bad_m05_port)
        assert out_bad_m05.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_bad_m05.result.artifact_status)
        self.assertIn("M06_READ_RESULT_CONTRACT_INVALID", {d.code for d in out_bad_m05.result.diagnostics})

        # M04 track COMPLETE with None artifact -> day-track deterministically BLOCKED + M06_READ_RESULT_CONTRACT_INVALID
        bad_m04 = dict(up_base._m04)
        for key in list(bad_m04.keys()):
            track, td, ref = key
            bad_m04[key] = PinnedM04TrackReadResult(
                track=track,
                trade_date=td,
                read_status=PinnedReadStatus.COMPLETE,
                save_status=SaveStatus.SAVED,
                pinned_version_ref=ref,
                artifact=None,  # violates COMPLETE invariant
            )
        up_bad_m04 = InMemoryUpstreamPort(m04_results=bad_m04, m05_results=up_base._m05)
        out_bad_m04 = evaluate_industry_logic(req_base, upstream_port=up_bad_m04)
        assert out_bad_m04.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out_bad_m04.result.artifact_status)
        self.assertIn("M06_READ_RESULT_CONTRACT_INVALID", {d.code for d in out_bad_m04.result.diagnostics})

    # ---- U-M06-03: M04 3-track matching & confirmed/candidate hard isolation ----
    def test_u_m06_03_confirmed_vs_candidate_isolation_and_zero_confirmed_early_return(self) -> None:
        req_gv2, up_gv2, _, grant = _build_gv02_scenario(persist_to_m12=False)

        # (a) Mixed confirmed, unconfirmed JYHF, UNIQUE_CANDIDATE, and rejected_diagnostics
        jyhf_unconf = JyhfEventEvidenceRecord(
            event_id="EV-UNCONF",
            raw_subject_key="129",
            verified_l1_root_id=None,
            root_mapping_path=(),
            source="JYHF_OFFICIAL",
            timestamps=TripartiteTimestamps(
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(datetime(2026, 12, 3, 7, 50, tzinfo=TZ_UTC), FieldStatus.VALID),
            ),
            status=M04ArtifactStatus.UNKNOWN,
        )
        cand_claim = JiuyanClaimEvidenceRecord(
            claim_id="CLM-CAND-1",
            batch_id="b-1",
            trade_date=D_1203,
            group_index=0,
            member_index=1,
            stock_id="000002",
            verified_l1_root_id="129",
            official_member_subject_keys=("129",),
            attribution_state=AttributionState.UNIQUE_CANDIDATE,
            queue_type=EvidenceQueueType.CANDIDATE,
            claim_text="候选事件主张",
            span_validation=SpanValidationResult("CLM-CAND-1", M04ArtifactStatus.COMPLETE, 0, 6, "候选事件主张"),
            timestamps=TripartiteTimestamps(
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(datetime(2026, 12, 3, 7, 50, tzinfo=TZ_UTC), FieldStatus.VALID),
            ),
            producer_authority=ProducerAuthorityRef(ProducerAuthorityKind.APPROVED_MODEL, "M04", "v1"),
        )
        rej_rec = JiuyanRejectedAttributionRecord(
            claim_id="CLM-REJ-1",
            batch_id="b-1",
            group_index=0,
            member_index=2,
            stock_id="000003",
            attribution_state=AttributionState.AMBIGUOUS_ROOT,
            queue_type=EvidenceQueueType.REJECTED_DIAGNOSTIC,
            reason_code="M04_AMBIGUOUS_ROOT",
            span_validation=SpanValidationResult("CLM-REJ-1", M04ArtifactStatus.COMPLETE, 0, 4, "模糊主张"),
            timestamps=TripartiteTimestamps(
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(datetime(2026, 12, 3, 7, 50, tzinfo=TZ_UTC), FieldStatus.VALID),
            ),
            producer_authority=ProducerAuthorityRef(ProducerAuthorityKind.APPROVED_MODEL, "M04", "v1"),
            candidate_l1_root_id="129",
        )

        # (b) Counterexample: 0 confirmed records, ONLY UNIQUE_CANDIDATE + rejected + unconfirmed
        m04_zero_conf = {
            (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, "m12:m04:jyhf-ev:20261203:v2"): PinnedM04TrackReadResult(
                track=M04EvidenceTrack.JYHF_EVENT_EVIDENCE,
                trade_date=D_1203,
                read_status=PinnedReadStatus.COMPLETE,
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12:m04:jyhf-ev:20261203:v2",
                artifact=_make_jyhf_artifact(trade_date=D_1203, records=(jyhf_unconf,)),
            ),
            (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, "m12:m04:jiuyan-ev:20261203:v2"): PinnedM04TrackReadResult(
                track=M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE,
                trade_date=D_1203,
                read_status=PinnedReadStatus.COMPLETE,
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12:m04:jiuyan-ev:20261203:v2",
                artifact=_make_jiuyan_event_artifact(
                    trade_date=D_1203, candidates=(cand_claim,), rejected=(rej_rec,)
                ),
            ),
            (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, "m12:m04:jiuyan-logic:20261203:v2"): PinnedM04TrackReadResult(
                track=M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE,
                trade_date=D_1203,
                read_status=PinnedReadStatus.COMPLETE,
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12:m04:jiuyan-logic:20261203:v2",
                artifact=_make_jiuyan_logic_artifact(trade_date=D_1203, candidates=(cand_claim,)),
            ),
        }
        up_zero = InMemoryUpstreamPort(m04_results=m04_zero_conf, live_results=up_gv2._live)
        sem_zero = DeterministicSemanticPort(raise_exc=AssertionError("S-leg MUST NOT be called when confirmed pool is empty"))
        ev_zero, _, _ = _setup_trusted_evaluator(
            upstream_port=up_zero, semantic_port=sem_zero, grant=grant
        )
        out_zero = ev_zero.evaluate_industry_logic(req_gv2)
        assert out_zero.result is not None
        self.assertEqual(0, sem_zero.invocation_count)
        self.assertEqual(0, out_zero.result.s_leg_producer_authority.calls_consumed)
        self.assertEqual((), out_zero.result.confirmed_evidence_catalog)
        self.assertTrue(out_zero.result.timeline is not None and out_zero.result.timeline.confirmed_evidence_empty)
        self.assertEqual(2, len(out_zero.result.conflict_and_candidate_audit.isolated_candidate_refs))
        self.assertEqual(2, len(out_zero.result.conflict_and_candidate_audit.isolated_rejected_refs))
        self.assertTrue(out_zero.result.conflict_and_candidate_audit.isolated_from_confirmed_pool)
        self.assertEqual(LogicState.UNKNOWN, out_zero.result.logic_state)
        self.assertEqual(LogicLevel.UNKNOWN, out_zero.result.logic_level)
        self.assertEqual(LineClassification.UNKNOWN, out_zero.result.line_classification)
        self.assertEqual("UNKNOWN", out_zero.result.logic_type)
        self.assertEqual(ArtifactStatus.UNKNOWN, out_zero.result.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_zero.result.digest_publish_eligibility)
        self.assertIn("M06_CONFIRMED_EVIDENCE_EMPTY", {d.code for d in out_zero.result.diagnostics})

    # ---- U-M06-04: Phase 1A day-1 baseline (P1=BLOCKED, P2/P3=NOT_EVALUABLE, S=NOT_ENABLED) ----
    def test_u_m06_04_phase1a_day1_baseline(self) -> None:
        req_gv2, up_gv2, _, _ = _build_gv02_scenario(persist_to_m12=False)
        m04_day1 = {
            (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, "m12:m04:jyhf-ev:20261203:v2"): PinnedM04TrackReadResult(
                track=M04EvidenceTrack.JYHF_EVENT_EVIDENCE,
                trade_date=D_1203,
                read_status=PinnedReadStatus.COMPLETE,
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12:m04:jyhf-ev:20261203:v2",
                artifact=_make_jyhf_artifact(trade_date=D_1203, status=M04ArtifactStatus.BLOCKED),
            ),
            (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, "m12:m04:jiuyan-ev:20261203:v2"): PinnedM04TrackReadResult(
                track=M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE,
                trade_date=D_1203,
                read_status=PinnedReadStatus.COMPLETE,
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12:m04:jiuyan-ev:20261203:v2",
                artifact=_make_jiuyan_event_artifact(trade_date=D_1203, status=M04ArtifactStatus.NOT_EVALUABLE),
            ),
            (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, "m12:m04:jiuyan-logic:20261203:v2"): PinnedM04TrackReadResult(
                track=M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE,
                trade_date=D_1203,
                read_status=PinnedReadStatus.COMPLETE,
                save_status=SaveStatus.SAVED,
                pinned_version_ref="m12:m04:jiuyan-logic:20261203:v2",
                artifact=_make_jiuyan_logic_artifact(trade_date=D_1203, status=M04ArtifactStatus.NOT_EVALUABLE),
            ),
        }
        up_day1 = InMemoryUpstreamPort(m04_results=m04_day1, live_results=up_gv2._live)
        out = evaluate_industry_logic(req_gv2, upstream_port=up_day1)
        assert out.result is not None
        self.assertEqual(ArtifactStatus.BLOCKED, out.result.artifact_status)
        self.assertEqual(ArtifactStatus.BLOCKED, out.result.stage_statuses.evidence_timeline_status)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out.result.stage_statuses.s_leg_status)
        self.assertIsNone(out.result.logic_state)
        self.assertIsNone(out.result.logic_level)
        self.assertIsNone(out.result.line_classification)
        self.assertIsNone(out.result.logic_type)
        self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
        self.assertIn("M06_M04_ALL_TRACKS_BLOCKED", {d.code for d in out.result.diagnostics})

    # ---- U-M06-05 + DEV-M06-01: Trusted composition root, signature/expiry, & anti-sham verifier ----
    def test_u_m06_05_and_dev_m06_01_trusted_assembly_and_verifier_security(self) -> None:
        # (a) Reflection check: public signatures MUST NOT expose grant or verifier parameters
        for fn in (
            evaluate_industry_logic,
            evaluate_industry_logic_batch,
            ControlledM06EvaluatorImpl.evaluate_industry_logic,
            ControlledM06EvaluatorImpl.evaluate_industry_logic_batch,
        ):
            params = inspect.signature(fn).parameters
            self.assertNotIn("s_leg_authority_grant", params)
            self.assertNotIn("s_leg_authority_verifier", params)
            self.assertNotIn("authority_binding", params)

        req_gv2, up_gv2, sem_gv2, grant = _build_gv02_scenario(persist_to_m12=False)

        # Direct call to unprivileged public function with semantic_port -> fail-closed NOT_EVALUABLE
        out_unpriv = evaluate_industry_logic(req_gv2, upstream_port=up_gv2, semantic_port=sem_gv2)
        assert out_unpriv.result is not None
        self.assertEqual(0, sem_gv2.invocation_count)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_unpriv.result.artifact_status)
        self.assertEqual(SlegAuthorityKind.NOT_ENABLED, out_unpriv.result.s_leg_producer_authority.authority_kind)
        self.assertEqual(PublishEligibility.WITHHELD, out_unpriv.result.digest_publish_eligibility)
        self.assertIn("M06_S_LEG_ASSEMBLY_UNTRUSTED", {d.code for d in out_unpriv.result.diagnostics})
        self.assertEqual(1, len(out_unpriv.result.confirmed_evidence_catalog))
        self.assertIsNotNone(out_unpriv.result.timeline)
        self.assertEqual((), out_unpriv.result.evidence_polarity_assessments)

        # Passing s_leg_authority_grant directly as kwarg raises TypeError
        with self.assertRaises(TypeError):
            evaluate_industry_logic(  # type: ignore[call-arg]
                req_gv2,
                upstream_port=up_gv2,
                semantic_port=sem_gv2,
                s_leg_authority_grant=grant,
            )

        # (b) ControlledM06Evaluator with NOT_ENABLED grant or no semantic_port
        root = TrustedM06CompositionRoot(
            root_id="root-test",
            trusted_issuer_ids=frozenset({"owner-issuer"}),
            authorized_assembler_principal_ids=frozenset({M06_PRODUCER_MODULE}),
        )
        ev_no_bind = root.assemble_evaluator(upstream_port=up_gv2, semantic_port=sem_gv2, authority_binding=None)
        out_nb = ev_no_bind.evaluate_industry_logic(req_gv2)
        assert out_nb.result is not None
        self.assertEqual(0, sem_gv2.invocation_count)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_nb.result.artifact_status)
        self.assertIn("M06_S_LEG_NOT_ENABLED", {d.code for d in out_nb.result.diagnostics})

        # (c) Unauthorized assembler_principal (e.g. APP_WORKSHOP_RUNNER)
        ident = TrustedSlegVerifierIdentity("V1", "1.0", "att-1")
        real_v = ApprovedAuthorityVerifier(ident, (grant,))
        root.register_verifier(verifier=real_v, issuer_id="owner-issuer", issued_at=VALID_FROM, expires_at=VALID_UNTIL)

        bad_principal = _make_m06_principal(
            principal_id="M14_WORKSHOP",
            caller_kind=CallerKind.APP_WORKSHOP_RUNNER,
            allowed_write_ports=frozenset({WritePortKind.CW}),
        )
        ev_bad_p = root.assemble_evaluator(
            upstream_port=up_gv2,
            semantic_port=sem_gv2,
            authority_binding=TrustedSlegAuthorityBinding(
                assembler_principal=bad_principal,
                grant=grant,
                verifier=real_v,
                registered_verifier_identity=ident,
            ),
        )
        out_bad_p = ev_bad_p.evaluate_industry_logic(req_gv2)
        assert out_bad_p.result is not None
        self.assertEqual(0, sem_gv2.invocation_count)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_bad_p.result.artifact_status)
        self.assertIn("M06_S_LEG_ASSEMBLY_UNTRUSTED", {d.code for d in out_bad_p.result.diagnostics})

        # (d) Self-made duck-typed Protocol verifier unconditionally echoing VERIFIED_APPROVED (DEV-M06-01)
        sham_v = SelfMadeShamVerifier(ident)  # even spoofs exact registered TrustedSlegVerifierIdentity!
        ev_sham = root.assemble_evaluator(
            upstream_port=up_gv2,
            semantic_port=sem_gv2,
            authority_binding=TrustedSlegAuthorityBinding(
                assembler_principal=_make_m06_principal(),
                grant=grant,
                verifier=sham_v,
                registered_verifier_identity=ident,
            ),
        )
        out_sham = ev_sham.evaluate_industry_logic(req_gv2)
        assert out_sham.result is not None
        self.assertEqual(0, sem_gv2.invocation_count)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_sham.result.artifact_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_sham.result.digest_publish_eligibility)
        self.assertIn("M06_S_LEG_ASSEMBLY_UNTRUSTED", {d.code for d in out_sham.result.diagnostics})

        # (d2) Forged _SealedSlegAssembly with tampered HMAC signature
        forged_reg = TrustedSlegVerifierRegistration(
            issuer_id="owner-issuer",
            verifier_identity=ident,
            verifier_cls_qualname="forged",
            verifier_object_id=id(sham_v),
            issued_at=VALID_FROM,
            expires_at=VALID_UNTIL,
            signature="f" * 64,
        )
        forged_ev = ControlledM06EvaluatorImpl(
            upstream_port=up_gv2,
            semantic_port=sem_gv2,
            _composition_root=root,
            _sealed_assembly=_SealedSlegAssembly(
                binding=TrustedSlegAuthorityBinding(_make_m06_principal(), grant, sham_v, ident),
                registration=forged_reg,
                composition_root_id=root.root_id,
                assembly_signature="a" * 64,
            ),
        )
        out_forged = forged_ev.evaluate_industry_logic(req_gv2)
        assert out_forged.result is not None
        self.assertEqual(0, sem_gv2.invocation_count)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_forged.result.artifact_status)
        self.assertIn("M06_S_LEG_ASSEMBLY_UNTRUSTED", {d.code for d in out_forged.result.diagnostics})

        # (d3) Expired verifier registration rejected (DEV-M06-01 expiry check)
        ev_expired, _, _ = _setup_trusted_evaluator(
            upstream_port=up_gv2,
            semantic_port=sem_gv2,
            grant=grant,
            issued_at=datetime(2026, 11, 1, 0, 0, tzinfo=TZ_UTC),
            expires_at=datetime(2026, 12, 2, 23, 59, tzinfo=TZ_UTC),  # expired before 2026-12-03 cutoff
        )
        out_exp = ev_expired.evaluate_industry_logic(req_gv2)
        assert out_exp.result is not None
        self.assertEqual(0, sem_gv2.invocation_count)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_exp.result.artifact_status)
        self.assertIn("M06_S_LEG_ASSEMBLY_UNTRUSTED", {d.code for d in out_exp.result.diagnostics})

        # (d4) Untrusted issuer cannot register verifier
        with self.assertRaises(ValueError):
            root.register_verifier(
                verifier=real_v,
                issuer_id="untrusted-issuer",
                issued_at=VALID_FROM,
                expires_at=VALID_UNTIL,
            )

        # (e) Authenticated verifier raises / returns UNVERIFIED / REVOKED / mismatched identity
        for bad_v in (
            ApprovedAuthorityVerifier(ident, (), raise_exc=RuntimeError("verifier down")),
            ApprovedAuthorityVerifier(
                ident,
                (),
                override_result=SlegAuthorityVerificationResult(
                    verification_status=SlegAuthorizationVerificationStatus.VERIFIER_UNAVAILABLE,
                    verifier_identity=ident,
                ),
            ),
            ApprovedAuthorityVerifier(
                ident,
                (),
                override_result=SlegAuthorityVerificationResult(
                    verification_status=SlegAuthorizationVerificationStatus.REVOKED_OR_REJECTED,
                    verifier_identity=ident,
                ),
            ),
            ApprovedAuthorityVerifier(
                ident,
                (),
                override_result=SlegAuthorityVerificationResult(
                    verification_status=SlegAuthorizationVerificationStatus.VERIFIED_APPROVED,
                    verified_grant=replace(
                        grant,
                        owner_authorization_record_ref="different-owner-record",
                        verification_status=SlegAuthorizationVerificationStatus.VERIFIED_APPROVED,
                    ),
                    verifier_identity=ident,
                ),
            ),
        ):
            ev_vfail, _, _ = _setup_trusted_evaluator(
                upstream_port=up_gv2,
                semantic_port=sem_gv2,
                grant=grant,
                verifier=bad_v,
            )
            out_vf = ev_vfail.evaluate_industry_logic(req_gv2)
            assert out_vf.result is not None
            self.assertEqual(0, sem_gv2.invocation_count)
            self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_vf.result.artifact_status)
            self.assertIn("M06_S_LEG_AUTHORITY_UNVERIFIED", {d.code for d in out_vf.result.diagnostics})

    # ---- U-M06-06 + DEV-M06-02: M-leg pure-fact timeline, same-Root multi-track non-corroboration & gap days ----
    def test_u_m06_06_and_dev_m06_02_timeline_root_only_and_same_root_multi_track(self) -> None:
        # Structural check: TimelineEventEntry has ZERO polarity fields
        tl_field_names = {f.name for f in fields(TimelineEventEntry)}
        self.assertNotIn("polarity", tl_field_names)
        self.assertNotIn("polarity_hint", tl_field_names)

        # DEV-M06-02 DTO invariant check: VERIFIED_L1_ROOT_ONLY rejects multi_source_corroborated=True
        with self.assertRaises(ValueError):
            CrossDayEventGroup(
                group_id="grp:root:1:2026-12-01..2026-12-03",
                grouping_key="root:1",
                grouping_basis=EVENT_GROUPING_BASIS_ROOT_ONLY,
                verified_l1_root_ids=("1",),
                event_dates=(D_1201, D_1203),
                evidence_ref_ids=("a", "b"),
                multi_source_corroborated=True,
                single_source_only=False,
            )

        # 3-day window (12-01, 12-02 gap, 12-03): Root "1" has 2 DIFFERENT M04 tracks (JYHF + JIUYAN_EVENT),
        # Root "2" has 1 JIUYAN_INDUSTRY_LOGIC track with source_visible_at=UNKNOWN, imported_at=VALID
        scope = LegalResearchScopeRef(
            scope_source_type=ScopeSourceType.M12_LIVE_MAINLINE,
            scope_version="rs05-scope-3d",
            representative_root_id="1",
            member_root_ids=("1", "2"),
            mainline_id="ML-3D",
            m12_live_snapshot_version="rs05-snap-3d",
            l1_verification_refs=("rs05-snap-3d#ML-3D",),
        )
        window = EvaluationWindow(start_date=D_1201, end_date=D_1203, trading_dates=(D_1201, D_1202, D_1203))
        refs = (
            DailyM04PinnedRefs(D_1201, "jyhf-1201", "je-1201", "jl-1201"),
            DailyM04PinnedRefs(D_1202, "jyhf-1202", "je-1202", "jl-1202"),
            DailyM04PinnedRefs(D_1203, "jyhf-1203", "je-1203", "jl-1203"),
        )
        req = IndustryLogicEvalRequest(
            trade_date=D_1203,
            cutoff_at=CUTOFF_1203_SH,
            evaluation_window=window,
            scope_ref=scope,
            m04_pinned_refs_by_date=refs,
            run_id="run-3d",
            purpose=PURPOSE,
            persist_to_m12=False,
        )

        ev_r1_jyhf = JyhfEventEvidenceRecord(
            event_id="EV-R1-A",
            raw_subject_key="1",
            verified_l1_root_id="1",
            root_mapping_path=("1",),
            mapping_paths=(("1",),),
            source="JYHF_OFFICIAL",
            timestamps=TripartiteTimestamps(
                TimeFieldValue(datetime(2026, 12, 1, 2, 0, tzinfo=TZ_UTC), FieldStatus.VALID),
                TimeFieldValue(datetime(2026, 12, 1, 2, 5, tzinfo=TZ_UTC), FieldStatus.VALID),
                TimeFieldValue(datetime(2026, 12, 1, 8, 0, tzinfo=TZ_UTC), FieldStatus.VALID),
            ),
            status=M04ArtifactStatus.COMPLETE,
        )
        clm_r1_je = JiuyanClaimEvidenceRecord(
            claim_id="CLM-R1-B",
            batch_id="b-1203",
            trade_date=D_1203,
            group_index=0,
            member_index=0,
            stock_id="000001",
            verified_l1_root_id="1",
            official_member_subject_keys=("1",),
            attribution_state=AttributionState.ATTRIBUTED,
            queue_type=EvidenceQueueType.CONFIRMED,
            claim_text="Root1韭研事件主张",
            span_validation=SpanValidationResult("CLM-R1-B", M04ArtifactStatus.COMPLETE, 0, 9, "Root1韭研事件主张"),
            timestamps=TripartiteTimestamps(
                TimeFieldValue(datetime(2026, 12, 3, 2, 0, tzinfo=TZ_UTC), FieldStatus.VALID),
                TimeFieldValue(datetime(2026, 12, 3, 2, 5, tzinfo=TZ_UTC), FieldStatus.VALID),
                TimeFieldValue(datetime(2026, 12, 3, 8, 0, tzinfo=TZ_UTC), FieldStatus.VALID),
            ),
            producer_authority=ProducerAuthorityRef(ProducerAuthorityKind.APPROVED_MODEL, "M04", "v1"),
        )
        clm_r2_jl = JiuyanClaimEvidenceRecord(
            claim_id="CLM-R2-C",
            batch_id="b-1203",
            trade_date=D_1203,
            group_index=1,
            member_index=0,
            stock_id="000002",
            verified_l1_root_id="2",
            official_member_subject_keys=("2",),
            attribution_state=AttributionState.ATTRIBUTED,
            queue_type=EvidenceQueueType.CONFIRMED,
            claim_text="Root2产业逻辑主张",
            span_validation=SpanValidationResult("CLM-R2-C", M04ArtifactStatus.COMPLETE, 0, 9, "Root2产业逻辑主张"),
            timestamps=TripartiteTimestamps(
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(None, FieldStatus.UNKNOWN),
                TimeFieldValue(datetime(2026, 12, 3, 8, 30, tzinfo=TZ_UTC), FieldStatus.VALID),
            ),
            producer_authority=ProducerAuthorityRef(ProducerAuthorityKind.APPROVED_MODEL, "M04", "v1"),
        )

        m04_map = {
            # 12-01 complete
            (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1201, "jyhf-1201"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1201, PinnedReadStatus.COMPLETE, SaveStatus.SAVED, "jyhf-1201",
                _make_jyhf_artifact(trade_date=D_1201, cutoff_at=datetime(2026, 12, 1, 16, 0, tzinfo=TZ_SHANGHAI), records=(ev_r1_jyhf,)),
            ),
            (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1201, "je-1201"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1201, PinnedReadStatus.COMPLETE, SaveStatus.SAVED, "je-1201",
                _make_jiuyan_event_artifact(trade_date=D_1201, cutoff_at=datetime(2026, 12, 1, 16, 0, tzinfo=TZ_SHANGHAI)),
            ),
            (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1201, "jl-1201"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1201, PinnedReadStatus.COMPLETE, SaveStatus.SAVED, "jl-1201",
                _make_jiuyan_logic_artifact(trade_date=D_1201, cutoff_at=datetime(2026, 12, 1, 16, 0, tzinfo=TZ_SHANGHAI)),
            ),
            # 12-02 all 3 tracks BLOCKED -> window gap day
            (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1202, "jyhf-1202"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1202, PinnedReadStatus.BLOCKED, None, None, None,
            ),
            (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1202, "je-1202"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1202, PinnedReadStatus.BLOCKED, None, None, None,
            ),
            (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1202, "jl-1202"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1202, PinnedReadStatus.BLOCKED, None, None, None,
            ),
            # 12-03 complete
            (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, "jyhf-1203"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, PinnedReadStatus.COMPLETE, SaveStatus.SAVED, "jyhf-1203",
                _make_jyhf_artifact(trade_date=D_1203, records=()),
            ),
            (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, "je-1203"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, PinnedReadStatus.COMPLETE, SaveStatus.SAVED, "je-1203",
                _make_jiuyan_event_artifact(trade_date=D_1203, confirmed=(clm_r1_je,)),
            ),
            (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, "jl-1203"): PinnedM04TrackReadResult(
                M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, PinnedReadStatus.COMPLETE, SaveStatus.SAVED, "jl-1203",
                _make_jiuyan_logic_artifact(trade_date=D_1203, confirmed=(clm_r2_jl,)),
            ),
        }
        live_map = {
            ("ML-3D", "rs05-snap-3d", D_1203): LiveMainlineScopeReadResult(
                read_status=ArtifactStatus.COMPLETE,
                echoed_snapshot_version="rs05-snap-3d",
                trade_date=D_1203,
                cutoff_at=CUTOFF_1203_SH,
                read_semantics=READ_SEMANTICS_PHASE1A,
                is_verified_legal_empty=False,
                record=LiveMainlineScopeRecord("ML-3D", "rs05-scope-3d", "1", ("1", "2")),
            )
        }
        up = InMemoryUpstreamPort(m04_results=m04_map, live_results=live_map)
        grant = VerifiedSlegAuthorityGrant(
            authority_kind=SlegAuthorityKind.APPROVED_MODEL,
            authority_id="M1",
            authority_version="v1",
            rule_version="S1",
            owner_authorization_record_ref="owner-auth-3d",
        )
        draft = SlegSemanticDraft(
            status=ArtifactStatus.COMPLETE,
            logic_state=LogicState.TRUE,
            logic_level=LogicLevel.MODERATE,
            line_classification=LineClassification.SLOW_LINE,
            logic_type="UNKNOWN",
            evidence_polarity_assessments=(
                EvidencePolarityAssessment("m04:jyhf-ev:2026-12-01:EV-R1-A:1", EvidencePolarity.SUPPORTING),
                EvidencePolarityAssessment("m04:jiuyan-ev:2026-12-03:CLM-R1-B:1", EvidencePolarity.SUPPORTING),
                EvidencePolarityAssessment("m04:jiuyan-logic:2026-12-03:CLM-R2-C:2", EvidencePolarity.SUPPORTING),
            ),
            supporting_evidence_refs=(
                "m04:jyhf-ev:2026-12-01:EV-R1-A:1",
                "m04:jiuyan-ev:2026-12-03:CLM-R1-B:1",
                "m04:jiuyan-logic:2026-12-03:CLM-R2-C:2",
            ),
            calls_consumed=1,
        )
        ev, _, _ = _setup_trusted_evaluator(
            upstream_port=up, semantic_port=DeterministicSemanticPort(draft), grant=grant
        )
        out = ev.evaluate_industry_logic(req)
        assert out.result is not None and out.result.timeline is not None
        tl = out.result.timeline
        self.assertEqual((D_1202,), tl.window_gap_dates)
        self.assertEqual(2, len(tl.cross_day_event_groups))

        # DEV-M06-02: Root "1" spans TWO different M04 tracks (JYHF + JIUYAN_EVENT), yet MUST NOT assert corroboration!
        grp_r1 = next(g for g in tl.cross_day_event_groups if g.grouping_key == "root:1")
        grp_r2 = next(g for g in tl.cross_day_event_groups if g.grouping_key == "root:2")
        for g in (grp_r1, grp_r2):
            self.assertEqual(EVENT_GROUPING_BASIS_ROOT_ONLY, g.grouping_basis)
            self.assertEqual(1, len(g.verified_l1_root_ids))
            self.assertFalse(g.multi_source_corroborated)
            self.assertTrue(g.single_source_only)
            self.assertEqual(FieldStatus.UNKNOWN, g.corroboration_status)
        self.assertEqual(2, len(grp_r1.evidence_ref_ids))

        # Tripartite timestamp preservation: imported_at NEVER backfills source_visible_at
        r2_ev = next(c for c in out.result.confirmed_evidence_catalog if c.source_record_id == "CLM-R2-C")
        self.assertIsNone(r2_ev.source_visible_at_utc)
        self.assertEqual(FieldStatus.UNKNOWN, r2_ev.source_visible_at_status)
        self.assertIsNotNone(r2_ev.imported_at_utc)
        r2_tl = next(e for e in tl.timeline_entries if e.evidence_ref_id == r2_ev.evidence_ref_id)
        self.assertFalse(r2_tl.intraday_order_known)
        self.assertIn("M06_SOURCE_TIME_PRECISION_UNKNOWN", {d.code for d in out.result.diagnostics})
        self.assertEqual(ArtifactStatus.PARTIAL, out.result.artifact_status)

    # ---- U-M06-07: Positive logic 3D, fast/slow line, TRUE support guard, unfrozen logic_type gate ----
    def test_u_m06_07_logic_3d_fast_slow_and_unfrozen_logic_type_gate(self) -> None:
        req_gv2, up_gv2, _, grant = _build_gv02_scenario(persist_to_m12=False)
        ev_id = "m04:jyhf-ev:2026-12-03:EV-9001:129"
        pol = (EvidencePolarityAssessment(ev_id, EvidencePolarity.SUPPORTING),)

        # (a)-(d) Positive TRUE triplets (all capped PARTIAL while OPEN-M06-04 unfrozen)
        for level, line in (
            (LogicLevel.STRONG, LineClassification.FAST_LINE),
            (LogicLevel.MODERATE, LineClassification.SLOW_LINE),
            (LogicLevel.WEAK, LineClassification.WEAK_LOGIC_CANDIDATE),
            (LogicLevel.STRONG, LineClassification.UNKNOWN),
        ):
            draft = SlegSemanticDraft(
                status=ArtifactStatus.COMPLETE,
                logic_state=LogicState.TRUE,
                logic_level=level,
                line_classification=line,
                logic_type="UNKNOWN",
                evidence_polarity_assessments=pol,
                supporting_evidence_refs=(ev_id,),
                calls_consumed=1,
            )
            ev, _, _ = _setup_trusted_evaluator(
                upstream_port=up_gv2, semantic_port=DeterministicSemanticPort(draft), grant=grant
            )
            out = ev.evaluate_industry_logic(req_gv2)
            assert out.result is not None
            self.assertEqual((LogicState.TRUE, level, line), (out.result.logic_state, out.result.logic_level, out.result.line_classification))
            self.assertEqual("UNKNOWN", out.result.logic_type)
            self.assertEqual(ArtifactStatus.PARTIAL, out.result.artifact_status)
            codes = {d.code for d in out.result.diagnostics}
            self.assertIn("M06_LOGIC_TYPE_UNFROZEN_UNKNOWN", codes)
            if line is LineClassification.UNKNOWN:
                self.assertIn("M06_LINE_CLASSIFICATION_UNKNOWN", codes)

        # (e) Counterexamples: empty supporting_evidence_refs, hallucinated ref, contradictory polarity
        for bad_draft, expected_code in (
            (
                SlegSemanticDraft(
                    ArtifactStatus.COMPLETE, LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE, "UNKNOWN",
                    evidence_polarity_assessments=pol, supporting_evidence_refs=(), calls_consumed=1,
                ),
                "M06_TRUE_SUPPORTING_EVIDENCE_MISSING",
            ),
            (
                SlegSemanticDraft(
                    ArtifactStatus.COMPLETE, LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE, "UNKNOWN",
                    evidence_polarity_assessments=pol, supporting_evidence_refs=("m04:hallucinated:1",), calls_consumed=1,
                ),
                "M06_EVIDENCE_REF_CLOSURE_VIOLATION",
            ),
            (
                SlegSemanticDraft(
                    ArtifactStatus.COMPLETE, LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE, "UNKNOWN",
                    evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.COUNTER),),
                    supporting_evidence_refs=(ev_id,), calls_consumed=1,
                ),
                "M06_EVIDENCE_REF_CLOSURE_VIOLATION",
            ),
            # (f) OPEN-M06-04 unfrozen logic_type violation: non-"UNKNOWN" string or None -> FAILED (zero silent rewrite!)
            (
                SlegSemanticDraft(
                    ArtifactStatus.COMPLETE, LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE, "POLICY_DRIVEN",
                    evidence_polarity_assessments=pol, supporting_evidence_refs=(ev_id,), calls_consumed=1,
                ),
                "M06_UNFROZEN_LOGIC_TYPE_VIOLATION",
            ),
            (
                SlegSemanticDraft(
                    ArtifactStatus.COMPLETE, LogicState.TRUE, LogicLevel.STRONG, LineClassification.FAST_LINE, None,
                    evidence_polarity_assessments=pol, supporting_evidence_refs=(ev_id,), calls_consumed=1,
                ),
                "M06_UNFROZEN_LOGIC_TYPE_VIOLATION",
            ),
        ):
            ev, _, _ = _setup_trusted_evaluator(
                upstream_port=up_gv2, semantic_port=DeterministicSemanticPort(bad_draft), grant=grant
            )
            out = ev.evaluate_industry_logic(req_gv2)
            assert out.result is not None
            self.assertEqual(ArtifactStatus.FAILED, out.result.artifact_status)
            self.assertIsNone(out.result.logic_state)
            self.assertIsNone(out.result.logic_type)
            self.assertIn(expected_code, {d.code for d in out.result.diagnostics})

    # ---- U-M06-08: Counter-evidence & FALSE vs UNKNOWN strict boundary ----
    def test_u_m06_08_counter_evidence_and_false_vs_unknown(self) -> None:
        req_gv2, up_gv2, sem_gv2, grant = _build_gv02_scenario(persist_to_m12=False)
        ev_id = "m04:jyhf-ev:2026-12-03:EV-9001:129"

        # (a) Valid FALSE with sufficient confirmed counter-evidence + 3 complete tracks -> COMPLETE / PUBLISHABLE
        ev, _, _ = _setup_trusted_evaluator(upstream_port=up_gv2, semantic_port=sem_gv2, grant=grant)
        out_f = ev.evaluate_industry_logic(req_gv2)
        assert out_f.result is not None
        self.assertEqual(LogicState.FALSE, out_f.result.logic_state)
        self.assertEqual("UNKNOWN", out_f.result.logic_type)
        self.assertEqual(ArtifactStatus.COMPLETE, out_f.result.artifact_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE, out_f.result.digest_publish_eligibility)

        # (b) Unresolved pro/con conflict -> UNKNOWN (Cell 48)
        conflict_draft = SlegSemanticDraft(
            status=ArtifactStatus.UNKNOWN,
            logic_state=LogicState.UNKNOWN,
            logic_level=LogicLevel.UNKNOWN,
            line_classification=LineClassification.UNKNOWN,
            logic_type="UNKNOWN",
            evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.CONFLICTING),),
            supporting_evidence_refs=(ev_id,),
            counter_evidence_refs=(ev_id,),
            counter_evidence_sufficiency=CounterEvidenceSufficiency.INSUFFICIENT,
            has_pro_con_conflict=True,
            conflict_summary="正反冲突无法裁决",
            calls_consumed=1,
        )
        ev_c, _, _ = _setup_trusted_evaluator(
            upstream_port=up_gv2, semantic_port=DeterministicSemanticPort(conflict_draft), grant=grant
        )
        out_c = ev_c.evaluate_industry_logic(req_gv2)
        assert out_c.result is not None
        self.assertEqual(LogicState.UNKNOWN, out_c.result.logic_state)
        self.assertEqual(ArtifactStatus.UNKNOWN, out_c.result.artifact_status)

        # (c)(d) FALSE without counter refs or with INSUFFICIENT/UNKNOWN -> FAILED (zero silent rewrite!)
        for bad_counter_draft in (
            SlegSemanticDraft(
                ArtifactStatus.COMPLETE, LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN, "UNKNOWN",
                evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.COUNTER),),
                counter_evidence_refs=(),
                counter_evidence_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
                counter_evidence_sufficiency_rationale="missing refs",
                calls_consumed=1,
            ),
            SlegSemanticDraft(
                ArtifactStatus.COMPLETE, LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN, "UNKNOWN",
                evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.COUNTER),),
                counter_evidence_refs=(ev_id,),
                counter_evidence_sufficiency=CounterEvidenceSufficiency.INSUFFICIENT,
                counter_evidence_sufficiency_rationale="insufficient",
                calls_consumed=1,
            ),
            SlegSemanticDraft(
                ArtifactStatus.COMPLETE, LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN, "UNKNOWN",
                evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.COUNTER),),
                counter_evidence_refs=(ev_id,),
                counter_evidence_sufficiency=CounterEvidenceSufficiency.UNKNOWN,
                counter_evidence_sufficiency_rationale="unknown",
                calls_consumed=1,
            ),
        ):
            ev_b, _, _ = _setup_trusted_evaluator(
                upstream_port=up_gv2, semantic_port=DeterministicSemanticPort(bad_counter_draft), grant=grant
            )
            out_b = ev_b.evaluate_industry_logic(req_gv2)
            assert out_b.result is not None
            self.assertEqual(ArtifactStatus.FAILED, out_b.result.artifact_status)
            self.assertIsNone(out_b.result.logic_state)
            self.assertIn("M06_FALSE_COUNTER_EVIDENCE_INSUFFICIENT", {d.code for d in out_b.result.diagnostics})

    # ---- U-M06-09: Exhaustive mechanical traversal of all 48 triplet cells ----
    def test_u_m06_09_exhaustive_48_cells(self) -> None:
        req_gv2, up_gv2, _, grant = _build_gv02_scenario(persist_to_m12=False)
        ev_id = "m04:jyhf-ev:2026-12-03:EV-9001:129"

        all_48 = list(itertools.product(LogicState, LogicLevel, LineClassification))
        self.assertEqual(48, len(all_48))

        legal_count = 0
        illegal_count = 0
        for st, lvl, line in all_48:
            is_legal, err_code, _ = validate_triplet_48_cells(st, lvl, line)
            if (st, lvl, line) in LEGAL_TRIPLETS:
                self.assertTrue(is_legal)
                self.assertIsNone(err_code)
                legal_count += 1
            else:
                self.assertFalse(is_legal)
                self.assertIn(err_code, ("M06_WEAK_INVARIANT_VIOLATION", "M06_ILLEGAL_TRIPLET_VIOLATION"))
                illegal_count += 1

            # End-to-end through ControlledM06Evaluator + C5 gate
            if st is LogicState.FALSE:
                draft = SlegSemanticDraft(
                    status=ArtifactStatus.COMPLETE,
                    logic_state=st,
                    logic_level=lvl,
                    line_classification=line,
                    logic_type="UNKNOWN",
                    evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.COUNTER),),
                    counter_evidence_refs=(ev_id,),
                    counter_evidence_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
                    counter_evidence_sufficiency_rationale="confirmed refutation",
                    calls_consumed=1,
                )
            elif st is LogicState.TRUE:
                draft = SlegSemanticDraft(
                    status=ArtifactStatus.COMPLETE,
                    logic_state=st,
                    logic_level=lvl,
                    line_classification=line,
                    logic_type="UNKNOWN",
                    evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.SUPPORTING),),
                    supporting_evidence_refs=(ev_id,),
                    calls_consumed=1,
                )
            else:
                draft = SlegSemanticDraft(
                    status=ArtifactStatus.UNKNOWN,
                    logic_state=st,
                    logic_level=lvl,
                    line_classification=line,
                    logic_type="UNKNOWN",
                    evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.NEUTRAL_CONTEXT),),
                    calls_consumed=1,
                )

            ev, _, _ = _setup_trusted_evaluator(
                upstream_port=up_gv2, semantic_port=DeterministicSemanticPort(draft), grant=grant
            )
            out = ev.evaluate_industry_logic(req_gv2)
            assert out.result is not None
            if is_legal:
                self.assertNotEqual(ArtifactStatus.FAILED, out.result.artifact_status)
                self.assertEqual((st, lvl, line), (out.result.logic_state, out.result.logic_level, out.result.line_classification))
            else:
                self.assertEqual(ArtifactStatus.FAILED, out.result.artifact_status)
                self.assertIsNone(out.result.logic_state)
                self.assertIsNone(out.result.logic_level)
                self.assertIsNone(out.result.line_classification)
                self.assertIsNone(out.result.logic_type)

            # All 7 legal TRUE cells MUST fail closed when supporting_evidence_refs is empty
            if is_legal and st is LogicState.TRUE:
                empty_sup = replace(draft, supporting_evidence_refs=())
                ev_es, _, _ = _setup_trusted_evaluator(
                    upstream_port=up_gv2, semantic_port=DeterministicSemanticPort(empty_sup), grant=grant
                )
                out_es = ev_es.evaluate_industry_logic(req_gv2)
                assert out_es.result is not None
                self.assertEqual(ArtifactStatus.FAILED, out_es.result.artifact_status)
                self.assertIsNone(out_es.result.logic_state)
                self.assertIn("M06_TRUE_SUPPORTING_EVIDENCE_MISSING", {d.code for d in out_es.result.diagnostics})

        self.assertEqual(9, legal_count)
        self.assertEqual(39, illegal_count)

    # ---- U-M06-10: Exhaustive 216-state M04 3-track aggregation & F6a/F6b boundary ----
    def test_u_m06_10_exhaustive_216_states_and_f6a_f6b(self) -> None:
        all_216 = list(itertools.product(ArtifactStatus, repeat=3))
        self.assertEqual(216, len(all_216))

        counts_k0: dict[ArtifactStatus, int] = {s: 0 for s in ArtifactStatus}
        counts_kpos: dict[ArtifactStatus, int] = {s: 0 for s in ArtifactStatus}
        m3_triples: list[tuple[ArtifactStatus, ArtifactStatus, ArtifactStatus]] = []

        for triple in all_216:
            agg, usable, _ = aggregate_m04_three_track_statuses(triple)
            if usable == 0:
                counts_k0[agg] += 1
                if agg is ArtifactStatus.UNKNOWN:
                    m3_triples.append(triple)
            else:
                counts_kpos[agg] += 1

        # Exact Proof B counts: k=0 -> 37 FAILED + 19 BLOCKED + 7 UNKNOWN + 1 NOT_EVALUABLE = 64
        self.assertEqual(37, counts_k0[ArtifactStatus.FAILED])
        self.assertEqual(19, counts_k0[ArtifactStatus.BLOCKED])
        self.assertEqual(7, counts_k0[ArtifactStatus.UNKNOWN])
        self.assertEqual(1, counts_k0[ArtifactStatus.NOT_EVALUABLE])
        self.assertEqual(64, sum(counts_k0.values()))
        # k>=1 -> 1 COMPLETE + 151 PARTIAL = 152
        self.assertEqual(1, counts_kpos[ArtifactStatus.COMPLETE])
        self.assertEqual(151, counts_kpos[ArtifactStatus.PARTIAL])
        self.assertEqual(152, sum(counts_kpos.values()))

        # Verify all 7 M3 triples for F6a (S authorized) vs F6b (S unauthorized)
        req_gv2, up_gv2, sem_gv2, grant = _build_gv02_scenario(persist_to_m12=False)
        for t1, t2, t3 in m3_triples:
            m04_m3 = {
                (M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, "m12:m04:jiuyan-ev:20261203:v2"): PinnedM04TrackReadResult(
                    M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, PinnedReadStatus.COMPLETE, SaveStatus.SAVED,
                    "m12:m04:jiuyan-ev:20261203:v2", _make_jiuyan_event_artifact(trade_date=D_1203, status=M04ArtifactStatus(t1.value)),
                ),
                (M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, "m12:m04:jiuyan-logic:20261203:v2"): PinnedM04TrackReadResult(
                    M04EvidenceTrack.JIUYAN_INDUSTRY_LOGIC_EVIDENCE, D_1203, PinnedReadStatus.COMPLETE, SaveStatus.SAVED,
                    "m12:m04:jiuyan-logic:20261203:v2", _make_jiuyan_logic_artifact(trade_date=D_1203, status=M04ArtifactStatus(t2.value)),
                ),
                (M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, "m12:m04:jyhf-ev:20261203:v2"): PinnedM04TrackReadResult(
                    M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, PinnedReadStatus.COMPLETE, SaveStatus.SAVED,
                    "m12:m04:jyhf-ev:20261203:v2", _make_jyhf_artifact(trade_date=D_1203, status=M04ArtifactStatus(t3.value)),
                ),
            }
            up_m3 = InMemoryUpstreamPort(m04_results=m04_m3, live_results=up_gv2._live)

            # F6a: S authorized -> Cell 48, PUBLISHABLE_WITH_LIMITS, 0 calls
            sem_m3 = DeterministicSemanticPort(raise_exc=AssertionError("M3 F6a must early-return without calling S-leg"))
            ev_f6a, _, _ = _setup_trusted_evaluator(upstream_port=up_m3, semantic_port=sem_m3, grant=grant)
            out_f6a = ev_f6a.evaluate_industry_logic(req_gv2)
            assert out_f6a.result is not None
            self.assertEqual(ArtifactStatus.UNKNOWN, out_f6a.result.artifact_status)
            self.assertEqual(LogicState.UNKNOWN, out_f6a.result.logic_state)
            self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, out_f6a.result.digest_publish_eligibility)

            # F6b: S unauthorized -> None triplet, WITHHELD, s_leg_status=NOT_EVALUABLE
            out_f6b = evaluate_industry_logic(req_gv2, upstream_port=up_m3)
            assert out_f6b.result is not None
            self.assertEqual(ArtifactStatus.UNKNOWN, out_f6b.result.artifact_status)
            self.assertIsNone(out_f6b.result.logic_state)
            self.assertEqual(PublishEligibility.WITHHELD, out_f6b.result.digest_publish_eligibility)
            self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_f6b.result.stage_statuses.s_leg_status)

        # Single track BLOCKED + two tracks COMPLETE -> capped at PARTIAL
        m04_1gap = dict(up_gv2._m04)
        m04_1gap[(M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, "m12:m04:jiuyan-ev:20261203:v2")] = PinnedM04TrackReadResult(
            M04EvidenceTrack.JIUYAN_EVENT_EVIDENCE, D_1203, PinnedReadStatus.BLOCKED, None, None, None,
        )
        up_1gap = InMemoryUpstreamPort(m04_results=m04_1gap, live_results=up_gv2._live)
        ev_1gap, _, _ = _setup_trusted_evaluator(upstream_port=up_1gap, semantic_port=sem_gv2, grant=grant)
        out_1gap = ev_1gap.evaluate_industry_logic(req_gv2)
        assert out_1gap.result is not None
        self.assertEqual(LogicState.FALSE, out_1gap.result.logic_state)
        self.assertEqual(ArtifactStatus.PARTIAL, out_1gap.result.artifact_status)
        self.assertIn("M06_M04_TRACK_GAP_PARTIAL", {d.code for d in out_1gap.result.diagnostics})

    # ---- U-M06-11: Upstream read & S-leg technical failure propagation ----
    def test_u_m06_11_read_and_s_leg_technical_failures(self) -> None:
        req_gv2, up_gv2, _, grant = _build_gv02_scenario(persist_to_m12=False)

        # (a) read_pinned_m04_track raises / returns FAILED
        for err_val in (
            RuntimeError("storage IO failure"),
            PinnedM04TrackReadResult(
                M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, PinnedReadStatus.FAILED, None, None, None
            ),
        ):
            m04_fail = dict(up_gv2._m04)
            m04_fail[(M04EvidenceTrack.JYHF_EVENT_EVIDENCE, D_1203, "m12:m04:jyhf-ev:20261203:v2")] = err_val
            up_fail = InMemoryUpstreamPort(m04_results=m04_fail, live_results=up_gv2._live)
            out = evaluate_industry_logic(req_gv2, upstream_port=up_fail)
            assert out.result is not None
            self.assertEqual(ArtifactStatus.FAILED, out.result.artifact_status)
            self.assertEqual(ArtifactStatus.FAILED, out.job_status)
            self.assertIsNone(out.result.logic_state)
            self.assertEqual(PublishEligibility.WITHHELD, out.publish_eligibility)
            self.assertEqual(SaveStatus.NOT_ATTEMPTED, out.save_status)

        # (b) S-leg raises / exceeds budget / market contamination
        ev_id = "m04:jyhf-ev:2026-12-03:EV-9001:129"
        for sem_port, use_grant, expected_code in (
            (
                DeterministicSemanticPort(raise_exc=TimeoutError("LLM timeout")),
                grant,
                "M06_S_LEG_EXECUTION_FAILED",
            ),
            (
                DeterministicSemanticPort(
                    SlegSemanticDraft(
                        ArtifactStatus.COMPLETE, LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN, "UNKNOWN",
                        evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.COUNTER),),
                        counter_evidence_refs=(ev_id,),
                        counter_evidence_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
                        counter_evidence_sufficiency_rationale="ok",
                        calls_consumed=5,
                    )
                ),
                replace(grant, max_calls_per_object=2),
                "M06_S_LEG_BUDGET_EXCEEDED",
            ),
            (
                DeterministicSemanticPort(
                    SlegSemanticDraft(
                        ArtifactStatus.COMPLETE, LogicState.FALSE, LogicLevel.UNKNOWN, LineClassification.UNKNOWN, "UNKNOWN",
                        evidence_polarity_assessments=(EvidencePolarityAssessment(ev_id, EvidencePolarity.COUNTER),),
                        counter_evidence_refs=(ev_id,),
                        counter_evidence_sufficiency=CounterEvidenceSufficiency.SUFFICIENT,
                        counter_evidence_sufficiency_rationale="contaminated with pct_chg metric",
                        calls_consumed=1,
                    )
                ),
                grant,
                "M06_FORBIDDEN_MARKET_FIELD",
            ),
        ):
            ev_fail, _, _ = _setup_trusted_evaluator(
                upstream_port=up_gv2, semantic_port=sem_port, grant=use_grant
            )
            out = ev_fail.evaluate_industry_logic(req_gv2)
            assert out.result is not None
            self.assertEqual(ArtifactStatus.FAILED, out.result.artifact_status)
            self.assertEqual(ArtifactStatus.FAILED, out.job_status)
            self.assertIsNone(out.result.logic_state)
            self.assertIn(expected_code, {d.code for d in out.result.diagnostics})

    # ---- U-M06-12: M12 handover 9-cell matrix & F10 non-swallowing ----
    def test_u_m06_12_m12_handover_9_cells_and_f10(self) -> None:
        # (a) persist_to_m12=False across PUBLISHABLE (GV-02), PUBLISHABLE_WITH_LIMITS (GV-01), WITHHELD (F7)
        req_gv2, up_gv2, sem_gv2, grant_gv2 = _build_gv02_scenario(persist_to_m12=False)
        ev_gv2, _, _ = _setup_trusted_evaluator(upstream_port=up_gv2, semantic_port=sem_gv2, grant=grant_gv2)
        out_na_pub = ev_gv2.evaluate_industry_logic(req_gv2)
        assert out_na_pub.result is not None
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_na_pub.save_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE, out_na_pub.result.digest_publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_na_pub.publish_eligibility)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_na_pub.result.publish_eligibility)

        req_gv1, up_gv1, sem_gv1, grant_gv1 = _build_gv01_scenario(persist_to_m12=False)
        ev_gv1, _, _ = _setup_trusted_evaluator(upstream_port=up_gv1, semantic_port=sem_gv1, grant=grant_gv1)
        out_na_lim = ev_gv1.evaluate_industry_logic(req_gv1)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_na_lim.save_status)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_na_lim.publish_eligibility)

        out_na_wh = evaluate_industry_logic(req_gv2, upstream_port=up_gv2)
        self.assertEqual(SaveStatus.NOT_ATTEMPTED, out_na_wh.save_status)
        self.assertEqual(PublishEligibility.WITHHELD, out_na_wh.publish_eligibility)

        # (b) persist_to_m12=True VALID_SAVED_TRIPLE
        req_save = replace(req_gv2, persist_to_m12=True)
        ctx = _make_m12_context(run_id=req_save.run_id, trade_date=req_save.trade_date, cutoff_at=req_save.cutoff_at)
        hp_ok = InMemoryM12HandoverPort()
        ev_ok, _, _ = _setup_trusted_evaluator(
            upstream_port=up_gv2, semantic_port=sem_gv2, grant=grant_gv2, handover_port=hp_ok
        )
        out_saved = ev_ok.evaluate_industry_logic(req_save, m12_context=ctx)
        assert out_saved.result is not None
        self.assertEqual(SaveStatus.SAVED, out_saved.save_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE, out_saved.publish_eligibility)
        self.assertEqual(ArtifactStatus.COMPLETE, out_saved.job_status)
        self.assertIsNotNone(out_saved.pinned_version_ref)
        orig_digest = out_saved.result.content_digest

        # (c) COMPLEMENT_FAILURE all branches -> F10 (zero tampering of artifact_status / content_digest)
        f10_cases = [
            ("missing_ctx", hp_ok, None, "M06_M12_CONTEXT_INVALID"),
            (
                "readonly_ctx",
                hp_ok,
                _make_m12_context(
                    run_id=req_save.run_id,
                    principal=_make_m06_principal(
                        execution_mode_bound=ExecutionMode.READONLY_REPLAY,
                        allowed_write_ports=frozenset(),
                    ),
                ),
                "M06_M12_CONTEXT_INVALID",
            ),
            ("exc", InMemoryM12HandoverPort(raise_exc=IOError("disk full")), ctx, "M06_M12_SAVE_FAILED"),
            ("none_receipt", InMemoryM12HandoverPort(return_none=True), ctx, "M06_M12_SAVE_FAILED"),
            (
                "save_failed",
                InMemoryM12HandoverPort(
                    receipt_override=M06HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, error_code="M12_DIGEST_VERIFIER_UNFROZEN")
                ),
                ctx,
                "M06_M12_SAVE_FAILED",
            ),
            (
                "version_conflict",
                InMemoryM12HandoverPort(
                    receipt_override=M06HandoverReceipt(SaveStatus.SAVE_FAILED, None, None, error_code="M12_VERSION_CONFLICT")
                ),
                ctx,
                "M06_EVALUATION_VERSION_CONFLICT",
            ),
            (
                "unexpected_not_attempted",
                InMemoryM12HandoverPort(
                    receipt_override=M06HandoverReceipt(SaveStatus.NOT_ATTEMPTED, None, None)
                ),
                ctx,
                "M06_M12_SAVE_FAILED",
            ),
            (
                "blank_ref",
                InMemoryM12HandoverPort(
                    receipt_override=M06HandoverReceipt(SaveStatus.SAVED, "   ", orig_digest)
                ),
                ctx,
                "M06_HANDOVER_BLANK_VERSION_REF",
            ),
            (
                "digest_mismatch",
                InMemoryM12HandoverPort(
                    receipt_override=M06HandoverReceipt(SaveStatus.SAVED, "m12:m06:v1", "f" * 64)
                ),
                ctx,
                "M06_HANDOVER_DIGEST_MISMATCH",
            ),
        ]
        for label, hp, use_ctx, expected_code in f10_cases:
            with self.subTest(f10_case=label):
                ev_f10, _, _ = _setup_trusted_evaluator(
                    upstream_port=up_gv2, semantic_port=sem_gv2, grant=grant_gv2, handover_port=hp
                )
                out_f10 = ev_f10.evaluate_industry_logic(req_save, m12_context=use_ctx)
                assert out_f10.result is not None
                self.assertEqual(SaveStatus.SAVE_FAILED, out_f10.save_status)
                self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_f10.publish_eligibility)
                self.assertEqual(ArtifactStatus.FAILED, out_f10.job_status)
                self.assertIsNone(out_f10.pinned_version_ref)
                # Zero tampering of computed content & digest!
                self.assertEqual(ArtifactStatus.COMPLETE, out_f10.result.artifact_status)
                self.assertEqual(PublishEligibility.PUBLISHABLE, out_f10.result.digest_publish_eligibility)
                self.assertEqual(orig_digest, out_f10.result.content_digest)
                self.assertEqual(orig_digest, compute_content_digest(out_f10.result))
                self.assertIn(expected_code, {d.code for d in out_f10.handover_diagnostics})

        # WORKSHOP_SPECIFIED save -> F10 M06_WORKSHOP_SAVE_POLICY_UNFROZEN
        ws_req = replace(
            req_save,
            scope_ref=LegalResearchScopeRef(
                scope_source_type=ScopeSourceType.WORKSHOP_SPECIFIED,
                scope_version="ws-v1",
                representative_root_id="129",
                member_root_ids=("129",),
                l1_verification_refs=("rc01:129",),
                workshop_authorization_ref="ws-auth-1",
            ),
        )
        up_ws = InMemoryUpstreamPort(
            m04_results=up_gv2._m04,
            workshop_result=WorkshopL1ProofReadResult(
                ArtifactStatus.COMPLETE,
                M06_WORKSHOP_VIEW_OLD,
                (RootMapEntry("129", M04ArtifactStatus.COMPLETE, "129", ("129",), (), (("129",),)),),
            ),
        )
        ev_ws, _, _ = _setup_trusted_evaluator(
            upstream_port=up_ws, semantic_port=sem_gv2, grant=grant_gv2, handover_port=hp_ok
        )
        out_ws_f10 = ev_ws.evaluate_industry_logic(ws_req, m12_context=ctx)
        self.assertEqual(SaveStatus.SAVE_FAILED, out_ws_f10.save_status)
        self.assertEqual(ArtifactStatus.FAILED, out_ws_f10.job_status)
        self.assertEqual(PublishEligibility.NOT_PUBLISHED, out_ws_f10.publish_eligibility)
        self.assertIn("M06_WORKSHOP_SAVE_POLICY_UNFROZEN", {d.code for d in out_ws_f10.handover_diagnostics})

    # ---- U-M06-13: Batch 16-combination aggregation, isolation & qualitative belief boundary ----
    def test_u_m06_13_batch_16_combinations_isolation_and_belief_boundary(self) -> None:
        # 1. Mechanical traversal of all 16 presence-flag combinations + FAILED dominance
        def _fake_out(art_st: ArtifactStatus, job_st: ArtifactStatus | None = None) -> IndustryLogicEvalRunOutput:
            # Build minimal IndustryLogicEvalRunOutput with result=None only when testing pure aggregator
            return IndustryLogicEvalRunOutput(
                result=None,
                job_status=job_st if job_st is not None else art_st,
                save_status=SaveStatus.NOT_ATTEMPTED,
                publish_eligibility=PublishEligibility.WITHHELD,
                pinned_version_ref=None,
            )

        for has_def, has_unk, has_ne, has_blk in itertools.product((False, True), repeat=4):
            items: list[IndustryLogicEvalRunOutput] = []
            if has_def:
                items.append(_fake_out(ArtifactStatus.COMPLETE))
            if has_unk:
                items.append(_fake_out(ArtifactStatus.UNKNOWN))
            if has_ne:
                items.append(_fake_out(ArtifactStatus.NOT_EVALUABLE))
            if has_blk:
                items.append(_fake_out(ArtifactStatus.BLOCKED))

            b_st, j_st = aggregate_batch_statuses(items)
            if not items:
                self.assertEqual((ArtifactStatus.NOT_EVALUABLE, ArtifactStatus.NOT_EVALUABLE), (b_st, j_st))
            elif has_def:
                expected = ArtifactStatus.COMPLETE if (not has_unk and not has_ne and not has_blk) else ArtifactStatus.PARTIAL
                self.assertEqual((expected, expected), (b_st, j_st))
            elif has_unk:
                self.assertEqual((ArtifactStatus.UNKNOWN, ArtifactStatus.UNKNOWN), (b_st, j_st))
            elif has_blk:
                self.assertEqual((ArtifactStatus.BLOCKED, ArtifactStatus.BLOCKED), (b_st, j_st))
            else:
                self.assertEqual((ArtifactStatus.NOT_EVALUABLE, ArtifactStatus.NOT_EVALUABLE), (b_st, j_st))

        # 2. Empty batch -> F3 NOT_EVALUABLE
        req_gv2, up_gv2, sem_gv2, grant_gv2 = _build_gv02_scenario(persist_to_m12=False)
        empty_batch = IndustryLogicBatchEvalRequest(D_1203, CUTOFF_1203_SH, "b-empty", PURPOSE, ())
        out_empty = evaluate_industry_logic_batch(empty_batch, upstream_port=up_gv2)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_empty.batch_status)
        self.assertEqual(ArtifactStatus.NOT_EVALUABLE, out_empty.job_status)
        self.assertEqual((), out_empty.results)
        self.assertIn("M06_EMPTY_BATCH_TARGETS", {d.code for d in out_empty.batch_diagnostics})

        # 3. Real multi-target isolation: Object A healthy COMPLETE + Object B BLOCKED (naive/forbidden)
        bad_target = replace(req_gv2, extra_attributes={"pct_chg": 10.0})
        batch_req = IndustryLogicBatchEvalRequest(
            D_1203, CUTOFF_1203_SH, "b-iso", PURPOSE, (req_gv2, bad_target)
        )
        ev, _, _ = _setup_trusted_evaluator(upstream_port=up_gv2, semantic_port=sem_gv2, grant=grant_gv2)
        out_iso = ev.evaluate_industry_logic_batch(batch_req)
        self.assertEqual(ArtifactStatus.PARTIAL, out_iso.batch_status)
        self.assertEqual(ArtifactStatus.PARTIAL, out_iso.job_status)
        assert out_iso.results[0].result is not None and out_iso.results[1].result is not None
        self.assertEqual(ArtifactStatus.COMPLETE, out_iso.results[0].result.artifact_status)
        self.assertEqual(ArtifactStatus.BLOCKED, out_iso.results[1].result.artifact_status)
        # Qualitative belief boundary (OQ-18 / OPEN-M06-01): formal_belief_metric_frozen is False
        self.assertFalse(out_iso.results[0].result.qualitative_belief.formal_belief_metric_frozen)
        qb_fields = {f.name for f in fields(out_iso.results[0].result.qualitative_belief)}
        self.assertFalse(any("score" in name or "weight" in name for name in qb_fields))

        # 4. FAILED dominance in batch when Object B hits F10 save failure
        save_bad = replace(req_gv2, persist_to_m12=True)
        batch_fail = IndustryLogicBatchEvalRequest(D_1203, CUTOFF_1203_SH, "b-fail", PURPOSE, (req_gv2, save_bad))
        out_bf = ev.evaluate_industry_logic_batch(batch_fail, m12_context=None)
        self.assertEqual(ArtifactStatus.COMPLETE, out_bf.batch_status)  # compute succeeded for both
        self.assertEqual(ArtifactStatus.FAILED, out_bf.job_status)  # F10 propagates job FAILED!

    # ---- U-M06-14: M06-DIGEST-v1 byte-exact Golden Vectors GV-01 & GV-02 ----
    def test_u_m06_14_golden_vectors_gv01_and_gv02_exact(self) -> None:
        # ---- GV-01 ----
        req1, up1, sem1, grant1 = _build_gv01_scenario(cutoff_at=CUTOFF_1203_SH, run_id="gv01-a")
        ev1, _, _ = _setup_trusted_evaluator(upstream_port=up1, semantic_port=sem1, grant=grant1)
        out1_a = ev1.evaluate_industry_logic(req1)
        assert out1_a.result is not None

        self.assertEqual("m06-20261203-root1-2d13bda90317d895", out1_a.result.evaluation_version)
        preimage_1 = serialize_digest_preimage(out1_a.result)
        self.assertEqual(6690, len(preimage_1.encode("utf-8")))
        self.assertEqual(
            "75b1b51f5102dc28bf240f0bb9b5e94e799f18ada4db556840c3e4d1d625bb07",
            out1_a.result.content_digest,
        )

        # Equivalent UTC timezone + different run_id + reversed m04_pinned_refs_by_date order
        req1_b = replace(
            req1,
            cutoff_at=CUTOFF_1203_UTC,
            run_id="gv01-different-run-id",
            m04_pinned_refs_by_date=tuple(reversed(req1.m04_pinned_refs_by_date)),
        )
        out1_b = ev1.evaluate_industry_logic(req1_b)
        assert out1_b.result is not None
        self.assertEqual(out1_a.result.evaluation_version, out1_b.result.evaluation_version)
        self.assertEqual(out1_a.result.content_digest, out1_b.result.content_digest)

        # Overwriting outer publish_eligibility = NOT_PUBLISHED leaves content_digest byte-identical
        overwritten = replace(out1_a.result, publish_eligibility=PublishEligibility.NOT_PUBLISHED)
        self.assertEqual(out1_a.result.content_digest, compute_content_digest(overwritten))

        # ---- GV-02 ----
        req2, up2, sem2, grant2 = _build_gv02_scenario(cutoff_at=CUTOFF_1203_SH, run_id="gv02-a")
        ev2, _, _ = _setup_trusted_evaluator(upstream_port=up2, semantic_port=sem2, grant=grant2)
        out2_a = ev2.evaluate_industry_logic(req2)
        assert out2_a.result is not None

        self.assertEqual("m06-20261203-root129-4ff972b2d7717d39", out2_a.result.evaluation_version)
        preimage_2 = serialize_digest_preimage(out2_a.result)
        self.assertEqual(4982, len(preimage_2.encode("utf-8")))
        self.assertEqual(
            "8d71a5f006787b80ead264fd78319eeb51bd8b2ef245939fc139207fe13f2106",
            out2_a.result.content_digest,
        )

        # Equivalent UTC timezone + different run_id
        req2_b = replace(req2, cutoff_at=CUTOFF_1203_UTC, run_id="gv02-other")
        out2_b = ev2.evaluate_industry_logic(req2_b)
        assert out2_b.result is not None
        self.assertEqual(out2_a.result.evaluation_version, out2_b.result.evaluation_version)
        self.assertEqual(out2_a.result.content_digest, out2_b.result.content_digest)

    # ---- U-M06-15: M06 -> M08 M06LogicResultView 25-field exact projection ----
    def test_u_m06_15_m08_logic_view_projection(self) -> None:
        self.assertEqual(25, len(fields(M06LogicResultView)))

        req1, up1, sem1, grant1 = _build_gv01_scenario(persist_to_m12=True)
        ctx1 = _make_m12_context(run_id=req1.run_id, trade_date=req1.trade_date, cutoff_at=req1.cutoff_at)
        hp = InMemoryM12HandoverPort()
        ev1, _, _ = _setup_trusted_evaluator(
            upstream_port=up1, semantic_port=sem1, grant=grant1, handover_port=hp
        )
        out1 = ev1.evaluate_industry_logic(req1, m12_context=ctx1)
        assert out1.result is not None

        view = project_to_m08_logic_view(
            result=out1.result,
            pinned_version_ref=out1.pinned_version_ref,
            save_status=out1.save_status,
        )
        self.assertEqual(out1.pinned_version_ref, view.pinned_version_ref)
        self.assertEqual(SaveStatus.SAVED, view.save_status)
        self.assertEqual(PublishEligibility.PUBLISHABLE_WITH_LIMITS, view.publish_eligibility)
        self.assertEqual(ArtifactStatus.PARTIAL, view.artifact_status)
        self.assertEqual("M05_CANDIDATE", view.scope_source_type)
        self.assertEqual("m05-20261203-v1", view.m05_candidate_set_version)
        self.assertEqual("1", view.representative_root_id)
        self.assertEqual(("1", "2"), view.member_root_ids)
        self.assertEqual(IdentityClassification.FIRST_TIME, view.m05_identity_classification)
        self.assertEqual(LogicState.TRUE, view.logic_state)
        self.assertEqual(LogicLevel.STRONG, view.logic_level)
        self.assertEqual(LineClassification.FAST_LINE, view.line_classification)
        self.assertEqual("UNKNOWN", view.logic_type)
        self.assertEqual(D_1203, view.evaluation_window_end_date)
        self.assertEqual(out1.result.timeline.timeline_ref, view.timeline_ref)  # type: ignore[union-attr]
        self.assertEqual(out1.result.qualitative_belief.belief_layer_qualitative_refs, view.belief_layer_qualitative_refs)

        # F7 (unprivileged) projects as WITHHELD + None triplet -> M08 ROW_12 rejection
        out_f7 = evaluate_industry_logic(replace(req1, persist_to_m12=False), upstream_port=up1)
        assert out_f7.result is not None
        view_f7 = project_to_m08_logic_view(
            result=out_f7.result, pinned_version_ref=None, save_status=SaveStatus.NOT_ATTEMPTED
        )
        self.assertEqual(PublishEligibility.WITHHELD, view_f7.publish_eligibility)
        self.assertIsNone(view_f7.logic_state)

    # ---- U-M06-16: M06 -> M12 ArtifactSaveRequest & M06DigestVerifierRegistry ----
    def test_u_m06_16_m12_save_request_and_digest_verifier(self) -> None:
        req1, up1, sem1, grant1 = _build_gv01_scenario(persist_to_m12=False)
        ev1, _, _ = _setup_trusted_evaluator(upstream_port=up1, semantic_port=sem1, grant=grant1)
        out1 = ev1.evaluate_industry_logic(req1)
        assert out1.result is not None
        ctx1 = _make_m12_context(run_id=req1.run_id, trade_date=req1.trade_date, cutoff_at=req1.cutoff_at)

        save_req1 = build_m12_artifact_save_request(
            result=out1.result,
            m12_context=ctx1,
            evidence_refs=build_m06_evidence_refs(out1.result),
            upstream_pinned_refs=derive_m06_upstream_pinned_refs(out1.result),
        )
        self.assertEqual(OperationChannel.RW_SAVE, save_req1.operation_channel)
        self.assertEqual(WritePortKind.RW, save_req1.target_write_port)
        self.assertEqual(AssetCategory.CORE_AUTHORITATIVE, save_req1.asset_category)
        self.assertEqual(AuthorityClass.CORE_AUTHORITATIVE_RESEARCH, save_req1.authority_class)
        self.assertEqual(M06_PRODUCER_MODULE, save_req1.producer_module)
        self.assertEqual(M06_ARTIFACT_KIND, save_req1.artifact_kind)
        self.assertEqual(out1.result.evaluation_version, save_req1.natural_version_key)
        self.assertEqual("root:1", save_req1.subject_ref)
        self.assertIsNone(save_req1.plan_id)
        self.assertGreaterEqual(len(save_req1.evidence_refs), 1)
        self.assertIn("m12:m05:20261203:v1", save_req1.upstream_pinned_refs)
        self.assertFalse(save_req1.contains_formal_state_mutation_intent)

        # Unregistered verifier registry -> M12_DIGEST_VERIFIER_UNFROZEN
        unreg = M06DigestVerifierRegistry(register_frozen_m06=False)
        chk_unreg = unreg.verify(save_req1)
        self.assertFalse(chk_unreg.is_valid)
        self.assertEqual("M12_DIGEST_VERIFIER_UNFROZEN", chk_unreg.error_code)

        # Registered verifier -> valid
        reg = M06DigestVerifierRegistry(register_frozen_m06=True)
        chk_ok = reg.verify(save_req1)
        self.assertTrue(chk_ok.is_valid)
        self.assertEqual(out1.result.content_digest, chk_ok.verified_digest)

        # Tampered payload reusing old digest -> M12_DIGEST_PAYLOAD_MISMATCH
        tampered_payload = replace(out1.result, m_leg_rule_version="TAMPERED")
        chk_tamper_p = reg.verify(replace(save_req1, payload_envelope=tampered_payload))
        self.assertFalse(chk_tamper_p.is_valid)
        self.assertEqual("M12_DIGEST_PAYLOAD_MISMATCH", chk_tamper_p.error_code)

        # Tampered external metadata -> M12_METADATA_PAYLOAD_MISMATCH
        chk_tamper_m = reg.verify(replace(save_req1, subject_ref="root:999"))
        self.assertFalse(chk_tamper_m.is_valid)
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", chk_tamper_m.error_code)

        # GV-02 M12_LIVE_MAINLINE subject_ref == mainline:ML-2026-001
        req2, up2, sem2, grant2 = _build_gv02_scenario(persist_to_m12=False)
        ev2, _, _ = _setup_trusted_evaluator(upstream_port=up2, semantic_port=sem2, grant=grant2)
        out2 = ev2.evaluate_industry_logic(req2)
        assert out2.result is not None
        ctx2 = _make_m12_context(run_id=req2.run_id, trade_date=req2.trade_date, cutoff_at=req2.cutoff_at)
        save_req2 = build_m12_artifact_save_request(
            result=out2.result,
            m12_context=ctx2,
            evidence_refs=build_m06_evidence_refs(out2.result),
            upstream_pinned_refs=derive_m06_upstream_pinned_refs(out2.result),
        )
        self.assertEqual("mainline:ML-2026-001", save_req2.subject_ref)
        self.assertTrue(reg.verify(save_req2).is_valid)

        # WORKSHOP_SPECIFIED save request rejected with M06_WORKSHOP_SAVE_POLICY_UNFROZEN
        ws_res = replace(
            out2.result,
            scope_ref=LegalResearchScopeRef(
                scope_source_type=ScopeSourceType.WORKSHOP_SPECIFIED,
                scope_version="ws-1",
                representative_root_id="129",
                member_root_ids=("129",),
                l1_verification_refs=("rc01:129",),
                workshop_authorization_ref="ws-auth-1",
            ),
        )
        with self.assertRaisesRegex(ValueError, "M06_WORKSHOP_SAVE_POLICY_UNFROZEN"):
            build_m12_artifact_save_request(
                result=ws_res,
                m12_context=ctx2,
                evidence_refs=build_m06_evidence_refs(out2.result),
                upstream_pinned_refs=out2.result.m04_pinned_refs,
            )

        # OPEN-M06-01..10 preserved verbatim
        self.assertEqual(10, len(M06_OPEN_ITEMS))
        self.assertEqual([f"OPEN-M06-{i:02d}" for i in range(1, 11)], [k for k, _ in M06_OPEN_ITEMS])
        self.assertFalse(LOGIC_TYPE_ENUM_FROZEN)

    def test_bridge_pinned_not_found_diagnostics_in_contract_section4_closed_set(self) -> None:
        # Frozen Contract v0.1 §4 closed diagnostic set (L1044-L1087, 44 codes).
        section4 = frozenset({
            "M06_INVALID_CUTOFF", "M06_INVALID_REQUEST_CONTEXT", "M06_STRICT_PIT_REJECTED",
            "M06_FORBIDDEN_MARKET_FIELD", "M06_FORBIDDEN_RAW_DATA", "M06_INVALID_SCOPE_SOURCE",
            "M06_SCOPE_INVARIANT_VIOLATION", "M06_M05_CANDIDATE_DISALLOWED",
            "M06_LIVE_SCOPE_UNAVAILABLE", "M06_L1_VERIFICATION_INVALID",
            "M06_INVALID_EVALUATION_WINDOW", "M06_MISSING_M04_PINNED_REF",
            "M06_IMPLICIT_LATEST_FORBIDDEN", "M06_EMPTY_BATCH_TARGETS", "M06_M12_READ_FAILED",
            "M06_READ_RESULT_CONTRACT_INVALID", "M06_M04_ALL_TRACKS_FAILED",
            "M06_M04_ALL_TRACKS_BLOCKED", "M06_M04_ALL_TRACKS_UNKNOWN",
            "M06_M04_ALL_TRACKS_NOT_EVALUABLE", "M06_M04_TRACK_GAP_PARTIAL",
            "M06_SOURCE_TIME_PRECISION_UNKNOWN", "M06_CONFIRMED_EVIDENCE_EMPTY",
            "M06_S_LEG_NOT_ENABLED", "M06_S_LEG_ASSEMBLY_UNTRUSTED",
            "M06_S_LEG_AUTHORITY_UNVERIFIED", "M06_S_LEG_EXECUTION_FAILED",
            "M06_S_LEG_BUDGET_EXCEEDED", "M06_EVIDENCE_INSUFFICIENT_OR_CONFLICT",
            "M06_LINE_CLASSIFICATION_UNKNOWN", "M06_LOGIC_TYPE_UNFROZEN_UNKNOWN",
            "M06_UNFROZEN_LOGIC_TYPE_VIOLATION", "M06_ILLEGAL_TRIPLET_VIOLATION",
            "M06_WEAK_INVARIANT_VIOLATION", "M06_FALSE_COUNTER_EVIDENCE_INSUFFICIENT",
            "M06_TRUE_SUPPORTING_EVIDENCE_MISSING", "M06_EVIDENCE_REF_CLOSURE_VIOLATION",
            "M06_INTERNAL_ENGINE_FAILED", "M06_M12_CONTEXT_INVALID",
            "M06_WORKSHOP_SAVE_POLICY_UNFROZEN", "M06_M12_SAVE_FAILED",
            "M06_HANDOVER_BLANK_VERSION_REF", "M06_HANDOVER_DIGEST_MISMATCH",
            "M06_EVALUATION_VERSION_CONFLICT",
        })
        self.assertEqual(44, len(section4))
        # Real bridge with no provisioned pinned assets: both not-found paths.
        bridge = M06PinnedAssetReadBridge()
        for track in M04EvidenceTrack:
            with self.subTest(track=track):
                m04 = bridge.read_pinned_m04_track(
                    track=track,
                    trade_date=D_1203,
                    pinned_version_ref="m04-pinned-absent",
                    purpose=PURPOSE,
                )
                self.assertIs(PinnedReadStatus.BLOCKED, m04.read_status)
                self.assertIsNone(m04.artifact)
                self.assertIsNone(m04.pinned_version_ref)
                self.assertIsNone(m04.save_status)
                self.assertTrue({d.code for d in m04.diagnostics} <= section4)
                self.assertEqual((), m04.diagnostics)
        m05 = bridge.read_pinned_m05_candidate_set(
            pinned_version_ref="m05-pinned-absent", purpose=PURPOSE
        )
        self.assertIs(PinnedReadStatus.BLOCKED, m05.read_status)
        self.assertIsNone(m05.candidate_set)
        self.assertIsNone(m05.pinned_version_ref)
        self.assertIsNone(m05.save_status)
        self.assertTrue({d.code for d in m05.diagnostics} <= section4)
        # Contract §3.1 L863 / §4 L1051.
        self.assertEqual(["M06_M05_CANDIDATE_DISALLOWED"], [d.code for d in m05.diagnostics])


if __name__ == "__main__":
    unittest.main()
