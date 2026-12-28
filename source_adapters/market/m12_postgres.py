"""AlphaPilot M12 PostgreSQL repository (independent research database).

Storage only: this adapter implements the repository duck protocol defined
in ``engines.support_engine.m12_collaboration`` and contains no business
judgment (no authorisation, digest, idempotency-comparison or state
classification logic -- all of that lives in the service layer).

Contract anchors (M12 Contract v0.1):
- §4.2 red line 4: saved fixed versions are permanently read-only and
  concurrent submissions of the same IdempotencyKey
  ``(asset_category, producer_module, artifact_kind, natural_version_key)``
  must be made unique by a storage-layer atomic unique constraint (no
  cross-process global lock).  Here: a UNIQUE constraint on exactly that
  tuple plus ``INSERT ... ON CONFLICT DO NOTHING RETURNING`` (no conflict
  target: the pinned-ref UNIQUE constraint races the natural-key one for
  the same row, and a targeted ON CONFLICT would let the other index raise
  UniqueViolation -- measured on the real database, layer-2 concurrency);
  the loser of a concurrent race then SELECTs the committed authoritative row
  in the same transaction (READ COMMITTED, so the winner's commit that
  unblocked the ON CONFLICT wait is visible).  Immutability is enforced in
  the database itself by BEFORE UPDATE/DELETE triggers that raise.
- §4.2 red line 3: zero silent defaults.  Authoritative columns other than
  the natural key / pinned ref are nullable with no defaults, so a record
  that is missing a required authoritative field reads back with ``None``
  for the read port to reject -- this layer never backfills ``False`` /
  ``SAVED`` / ``""`` / ``()``.
- §4.1 / §4.2 red line 2: M12 never writes formal state.  The formal
  history snapshot table is therefore read-only from this adapter
  (``get_snapshot`` only; there is deliberately no snapshot insert/update
  method, and no delete/drop method for any table).

Credentials: only via the libpq password file named by the ``PGPASSFILE``
environment variable (set from the ``pgpassfile`` constructor parameter,
default ``/Users/admin/alphapilot-pg/credentials/pgpass``, when the
environment does not already provide one).  No password value is ever read
into code, a DSN, or a log line; a DSN carrying a password is rejected.

JSON shapes:
- ``payload_json`` / ``evidence_refs`` / audit ``record_json`` use the typed
  codec below (dataclasses and enums only from the explicit frozen class
  whitelist ``FROZEN_TYPED_JSON_CLASSES`` -- no module-prefix admission), so a
  frozen contract DTO round-trips exactly, including ``Decimal``, aware
  ``datetime`` offsets, tuples, frozensets and ``Diagnostic.key`` tuples.
- ``idempotency_meta`` (service-built comparable JSON), ``upstream_pinned_refs``
  / ``limitations_and_open_disclosures`` (lists of strings) and snapshot
  ``records`` / ``isolated_unconfirmed_candidates`` (lists of plain dicts,
  written by the formal-state side, not by M12) are stored as plain JSONB
  and returned as-is.

psycopg2 is imported lazily at connection time (same pattern as
``m01_postgres.py``); importing this module needs no driver and no database.
Every operation uses one fresh connection, static SQL with bound values,
and commits or rolls back before closing.  I/O failures raise
``M12StoreError`` carrying the original exception type; undecodable stored
records raise ``M12CorruptedRecord``.  Nothing is swallowed, retried, or
replaced by a fallback.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import importlib
import json
import math
import os
import re
import shlex
import shutil
from contextlib import contextmanager
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
from pathlib import Path
from typing import Any, Iterator, Mapping
from urllib.parse import parse_qsl, unquote, urlsplit

from core.contracts.m12 import AuditAccessRecord
from engines.support_engine.m12_collaboration import (
    BudgetCheck,
    M12CorruptedRecord,
    M12StoreError,
)

__all__ = [
    "PostgresM12Repository",
    "M12PostgresRepository",
    "bootstrap_m12",
    "encode_typed_json",
    "decode_typed_json",
    "FROZEN_TYPED_JSON_CLASSES",
    "DEFAULT_PGPASSFILE",
    "DEFAULT_DATA_DIRECTORY", "PUBLIC_SHAPE", "STAGE1_SHAPE",
    "DIRECTORY_AUDIT_TABLE", "ANCHOR_AUDIT_TABLE", "SEED_PACKAGE_AUDIT_TABLE",
]

DEFAULT_PGPASSFILE = "/Users/admin/alphapilot-pg/credentials/pgpass"
DEFAULT_DATA_DIRECTORY = "/Users/admin/alphapilot-pg/data"

# Operational storage budget gate (dispatch-mandated thresholds, kept as
# ruled): these are operations limits, not Contract v0.1 §3.3 normative
# error codes.  ``BudgetCheck.status`` (OK / ALERT / STOP) and the engine's
# ``BUDGET_ALERT`` diagnostic derived from ALERT are operational
# diagnostics only -- ``BUDGET_ALERT`` is deliberately not a member of
# ``core.contracts.m12.M12_ERROR_CODES`` and must never be reported as a
# normative ``M12_*`` error code; STOP / measurement failure map to the
# normative store-failure code in the service layer.
_GIB = 1024 ** 3
_DISK_STOP_BYTES = 15 * _GIB
_DB_ALERT_BYTES = 5 * _GIB
_DB_STOP_BYTES = 10 * _GIB

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DSN_PASSWORD = re.compile(r"(?i)(?:^|[\s?&])password\s*=|://[^/@\s]+:[^/@\s]+@")


def _dbname_from_dsn(dsn: str) -> str:
    """Extract one explicit database name from supported libpq DSN forms.

    A service-only DSN, an omitted database path, or an ambiguous DSN is
    rejected here: callers of the M12 seed gates must be able to prove the
    database identity without opening a connection.
    """
    if not isinstance(dsn, str) or not dsn.strip():
        raise ValueError("DSN must be a nonblank string")
    if dsn.startswith(("postgresql://", "postgres://")):
        parsed = urlsplit(dsn)
        path_name = unquote(parsed.path[1:]) if parsed.path.startswith("/") else ""
        if not path_name or "/" in path_name:
            raise ValueError("DSN URI must carry one explicit database name")
        query_names = [value for key, value in parse_qsl(parsed.query)
                       if key == "dbname"]
        if query_names and any(value != path_name for value in query_names):
            raise ValueError("DSN URI carries conflicting database names")
        return path_name
    try:
        tokens = shlex.split(dsn)
        if any("=" not in token for token in tokens):
            raise ValueError("DSN conninfo contains a field without '='")
        fields = dict(token.split("=", 1) for token in tokens)
    except (TypeError, ValueError) as exc:
        raise ValueError("DSN conninfo cannot be parsed") from exc
    dbname = fields.get("dbname")
    if not dbname:
        raise ValueError("DSN conninfo must carry an explicit dbname")
    return dbname

# Explicit frozen whitelist for the typed JSON codec: exact
# ``(module, qualname)`` pairs, no module-prefix admission.  Derived by
# transitive closure over the init-field type annotations of everything
# that can actually reach the three typed-JSON columns today:
# - ``payload_json``: only the payload types the frozen digest verifiers
#   accept (``m12_collaboration.default_digest_verifiers`` -- an
#   unregistered producer is rejected before insert): stage-2 M02
#   ``MarketEnvironmentComposite``; M04 five artifacts; M06 formal and
#   research evaluations; M07 ``MarketRecognitionResult``; M03
#   ``M03ObjectResult``; M05 ``FixedCandidateSet``; M08
#   ``MainlineAdjudicationBatchResult``; M09 ``SingleMainlineCycleResult``
#   / ``CrossMainlineComparisonResult`` / ``FadeR1StructuralResult`` /
#   ``FadeR2SentimentResult`` / ``MainlinePersistenceResult``; M10
#   ``PreCycleRoleFactsResult`` / ``PostCycleRoleStudyResult`` -- plus
#   every nested dataclass/enum reachable from their fields (including
#   ``core.contracts.m01.Diagnostic``; its ``key`` tuple carries plain
#   scalars in the producers, and any enum put there must itself be
#   whitelisted);
# - ``evidence_refs``: ``core.contracts.m12.EvidenceRef``;
# - audit ``record_json``: ``core.contracts.m12.AuditAccessRecord`` and
#   its enums.
# Stage 2 measured the nine new roots by transitive init-field closure:
# 105 classes total, 6 already present, 99 added below (M02 16, M04 21,
# M06 31, M07 31), with no unresolved annotation.  Registering any later
# frozen digest verifier (e.g. M11) must extend this set in the same
# change: until then such a payload fails closed at encode time rather
# than being admitted by a prefix rule.
# Stage 4 measured the two new roots the same way (2026-12-14, transitive
# init-field closure, no unresolved annotation): CW
# ``PostMarketReviewResultSet`` 27 classes, 3 already present, 24 added
# (m05.SaveStatus; m12.AssetCategory/AuthorityClass/SnapshotDomain; 20
# m14 classes); WR ``ReportDraftSavePayload`` 20 classes, all 20 added.
# 244 + 44 = 288.  Approval/publish payload classes are deliberately not
# in either closure and stay unlisted.
# Stage 5a approved lists (Mira #15 7695241765 item 5; appendix final
# M11 section VIII): M03 +8 exact classes (3 evidence groups + 5 V2
# wrappers), M11 +17 exact classes (E2 closure 20 = 3 already listed
# + 17).  288 + 8 + 17 = 313 by the approved lists; the close-out must
# re-measure the transitive closure from the final saved payload roots
# after M03 reconciliation and stop on any difference.
# Stage 5b re-measured 2026-12-15 by the same transitive init-field
# closure over the real saved roots: M09 E1/E3/E4 and M10 E1 add 0;
# M11 E1 adds 13, M11 E3 adds 14 (all core.contracts.m11).  313+27=340.
FROZEN_TYPED_JSON_CLASSES: frozenset[tuple[str, str]] = frozenset({
    # core.contracts.m01 (5; M05 closure + directory audit, stage 1)
    ("core.contracts.m01", "Diagnostic"),
    ("core.contracts.m01", "DirectorySnapshotView"),
    ("core.contracts.m01", "SnapshotContentIdentity"),
    ("core.contracts.m01", "DirectorySnapshotRunAuditRecord"),
    ("core.contracts.m01", "SnapshotRunAuditEntry"),
    # core.contracts.m03 (28; +8 stage-5a exact classes)
    ("core.contracts.m03", "CompletenessEvidence"),
    ("core.contracts.m03", "CompositeStatus"),
    ("core.contracts.m03", "DeferredGapRecord"), ("core.contracts.m03", "FieldStatus"),
    ("core.contracts.m03", "GateCategory"), ("core.contracts.m03", "InputQuality"),
    ("core.contracts.m03", "M03InputSourceProvenance"),
    ("core.contracts.m03", "M03ObjectResult"),
    ("core.contracts.m03", "M03ProvenanceRecord"), ("core.contracts.m03", "MetricValue"),
    ("core.contracts.m03", "ObjectType"),
    ("core.contracts.m03", "ObjectWindowCheck"),
    ("core.contracts.m03", "PublishEligibility"),
    ("core.contracts.m03", "RC031FactualMetrics"),
    ("core.contracts.m03", "RC031MaTrendSubResult"),
    ("core.contracts.m03", "RC032FactualMetrics"),
    ("core.contracts.m03", "RC032VolumePriceSubResult"),
    ("core.contracts.m03", "ResultUsage"), ("core.contracts.m03", "SemanticAssessment"),
    ("core.contracts.m03", "SubResultStatus"),
    ("core.contracts.m03", "HighVolumeColumnEvidence"),
    ("core.contracts.m03", "M03ObjectResultV2"),
    ("core.contracts.m03", "RC031FactualMetricsV2"),
    ("core.contracts.m03", "RC031MaTrendSubResultV2"),
    ("core.contracts.m03", "RC032FactualMetricsV2"),
    ("core.contracts.m03", "RC032VolumePriceSubResultV2"),
    ("core.contracts.m03", "RelativeStrengthEvidence"),
    ("core.contracts.m03", "TrendTemplateEvidence"),
    # core.contracts.m05 (13; +SaveStatus, stage-4 CW closure)
    ("core.contracts.m05", "AggregationEvidence"),
    ("core.contracts.m05", "AppliedInclusionRecord"),
    ("core.contracts.m05", "ArtifactStatus"),
    ("core.contracts.m05", "CandidateCluster"),
    ("core.contracts.m05", "DownstreamDispatchEligibility"),
    ("core.contracts.m05", "FixedCandidateSet"),
    ("core.contracts.m05", "IdentityClassification"),
    ("core.contracts.m05", "LivePresenceStatus"),
    ("core.contracts.m05", "MemberIdentityDiagnostic"),
    ("core.contracts.m05", "PublishEligibility"),
    ("core.contracts.m05", "RawHotspotRef"),
    ("core.contracts.m05", "SaveStatus"),
    ("core.contracts.m05", "UnmappedHotspotRecord"),
    # core.contracts.m08 (20)
    ("core.contracts.m08", "AdjudicationDisposition"),
    ("core.contracts.m08", "CandidateScopeSnapshot"),
    ("core.contracts.m08", "CounterEvidenceSufficiency"),
    ("core.contracts.m08", "DailyAdjudicationRowProjection"),
    ("core.contracts.m08", "EffectiveMarketState"),
    ("core.contracts.m08", "IsolatedDiagnosticsRef"),
    ("core.contracts.m08", "LineClassification"),
    ("core.contracts.m08", "LogicEvidenceRef"), ("core.contracts.m08", "LogicLevel"),
    ("core.contracts.m08", "LogicState"),
    ("core.contracts.m08", "MainlineAdjudicationBatchResult"),
    ("core.contracts.m08", "MainlineDecision"),
    ("core.contracts.m08", "MainlineEstablishmentDecision"),
    ("core.contracts.m08", "MarketEvidenceRef"), ("core.contracts.m08", "MatrixRowId"),
    ("core.contracts.m08", "OneDayTourDecision"),
    ("core.contracts.m08", "RecommendationAction"),
    ("core.contracts.m08", "ReviewQueueProposal"),
    ("core.contracts.m08", "ScopeCoverageState"),
    ("core.contracts.m08", "UnverifiedScopeEvidence"),
    # core.contracts.m09 (49)
    ("core.contracts.m09", "BeliefRefStatus"),
    ("core.contracts.m09", "ComparisonDimensionEvidence"),
    ("core.contracts.m09", "CrossMainlineComparisonResult"),
    ("core.contracts.m09", "ExcludedOrMissingMainlineDisclosure"),
    ("core.contracts.m09", "FadeR1StructuralResult"),
    ("core.contracts.m09", "FadeR2SentimentResult"),
    ("core.contracts.m09", "FormalZhongjunAnchorRef"),
    ("core.contracts.m09", "GapDayAuditEntry"),
    ("core.contracts.m09", "HistoryDayRecordClass"),
    ("core.contracts.m09", "IsolatedUnconfirmedCandidatesRef"),
    ("core.contracts.m09", "LeaderAnchorStatus"),
    ("core.contracts.m09", "LeaderFourState"),
    ("core.contracts.m09", "LiveAdmissionStatus"),
    ("core.contracts.m09", "M09EntryKind"),
    ("core.contracts.m09", "MainlinePersistenceResult"),
    ("core.contracts.m09", "MarketEnvAxisView"),
    ("core.contracts.m09", "OptionalTransitionComparisonView"),
    ("core.contracts.m09", "OptionalTransitionStatus"),
    ("core.contracts.m09", "ParticipatingMainlineRef"),
    ("core.contracts.m09", "PersistenceMetricValue"),
    ("core.contracts.m09", "PrimacyComparisonFacts"),
    ("core.contracts.m09", "PrimacyComparisonRow"),
    ("core.contracts.m09", "R1FormAEvidence"),
    ("core.contracts.m09", "R1FormAStructuralState"),
    ("core.contracts.m09", "R1FormBObservation"),
    ("core.contracts.m09", "R1FormBObservationState"),
    ("core.contracts.m09", "R1FormCPierceOnlyObservation"),
    ("core.contracts.m09", "R1NextStepAuthority"),
    ("core.contracts.m09", "R1SignalLayer"),
    ("core.contracts.m09", "R2ConfirmationAuthority"),
    ("core.contracts.m09", "R2CoverageAudit"),
    ("core.contracts.m09", "R2CoverageState"), ("core.contracts.m09", "R2PathAResult"),
    ("core.contracts.m09", "R2PathBResult"), ("core.contracts.m09", "R2PathBState"),
    ("core.contracts.m09", "R2SignalLayer"), ("core.contracts.m09", "RiskAxisView"),
    ("core.contracts.m09", "SectionStatusEntry"),
    ("core.contracts.m09", "SentimentAxisView"),
    ("core.contracts.m09", "SingleLineStyleAxisView"),
    ("core.contracts.m09", "SingleMainlineBeliefLayer"),
    ("core.contracts.m09", "SingleMainlineCycleResult"),
    ("core.contracts.m09", "SingleMainlineEvidenceLayer"),
    ("core.contracts.m09", "SingleMainlineMultiAxisState"),
    ("core.contracts.m09", "StrengthPersistenceStats"),
    ("core.contracts.m09", "StyleComparisonRow"),
    ("core.contracts.m09", "TrendAxisView"),
    ("core.contracts.m09", "ZhongjunAnchorSetStatus"),
    ("core.contracts.m09", "ZhongjunThreeTierEvidence"),
    # core.contracts.m10 (32)
    ("core.contracts.m10", "AnchorTDayPerformanceFacts"),
    ("core.contracts.m10", "CandidateChannelStatus"),
    ("core.contracts.m10", "ChannelAFormalAndObjectiveFacts"),
    ("core.contracts.m10", "ComponentStatusRecord"),
    ("core.contracts.m10", "E2FactualEvidenceLayer"),
    ("core.contracts.m10", "E2ResearchJudgmentLayer"),
    ("core.contracts.m10", "FactSectionState"),
    ("core.contracts.m10", "FormalAnchorIdentityRecord"),
    ("core.contracts.m10", "FormalAuthorityLevel"),
    ("core.contracts.m10", "FormalRoleType"),
    ("core.contracts.m10", "HeightSurpassChallengerFact"),
    ("core.contracts.m10", "HeightSurpassFacts"),
    ("core.contracts.m10", "IsolatedCandidateItem"),
    ("core.contracts.m10", "IsolatedUnconfirmedCandidatesChannel"),
    ("core.contracts.m10", "LeaderFourState"),
    ("core.contracts.m10", "LeaderFourStateStudy"),
    ("core.contracts.m10", "M09CycleDependency"),
    ("core.contracts.m10", "M10EntryKind"), ("core.contracts.m10", "M10StageId"),
    ("core.contracts.m10", "MultiMainlineIsolationAudit"),
    ("core.contracts.m10", "PostCycleRoleStudyResult"),
    ("core.contracts.m10", "PreCycleRoleFactsResult"),
    ("core.contracts.m10", "PriorAnchorAggregateState"),
    ("core.contracts.m10", "PriorFormalRoleAnchors"),
    ("core.contracts.m10", "PriorRoleAnchorState"),
    ("core.contracts.m10", "RoleCandidateProposal"),
    ("core.contracts.m10", "RoleCandidateProposalKind"),
    ("core.contracts.m10", "StockObjectivePerfFact"),
    ("core.contracts.m10", "TDayChallengeFacts"),
    ("core.contracts.m10", "ZhongjunContinuityState"),
    ("core.contracts.m10", "ZhongjunContinuityStudy"),
    ("core.contracts.m10", "ZhongjunEvidencePartition"),
    # core.contracts.m02 (17; stage-2 closure + equity hard anchor)
    ("core.contracts.m02", "CompositeStatus"),
    ("core.contracts.m02", "DeferredGapRecord"),
    ("core.contracts.m02", "E01IndexSubResult"),
    ("core.contracts.m02", "E02BreadthSubResult"),
    ("core.contracts.m02", "E05LossEffectSubResult"),
    ("core.contracts.m02", "E08CapitalSubResult"),
    ("core.contracts.m02", "EquityDailyAnchorSnapshot"),
    ("core.contracts.m02", "ExtReferenceSubResult"),
    ("core.contracts.m02", "FieldStatus"),
    ("core.contracts.m02", "IndexFieldRecord"),
    ("core.contracts.m02", "InputQuality"),
    ("core.contracts.m02", "InputSourceProvenance"),
    ("core.contracts.m02", "MarketEnvironmentComposite"),
    ("core.contracts.m02", "ProvenanceRecord"),
    ("core.contracts.m02", "PublishEligibility"),
    ("core.contracts.m02", "ResultUsage"),
    ("core.contracts.m02", "SubResultStatus"),
    # core.contracts.m04 (21; stage-2 closure)
    ("core.contracts.m04", "ArtifactStatus"),
    ("core.contracts.m04", "AttributionState"),
    ("core.contracts.m04", "CoverageScope"),
    ("core.contracts.m04", "EvidenceQueueType"),
    ("core.contracts.m04", "FieldStatus"),
    ("core.contracts.m04", "JiuyanClaimEvidenceRecord"),
    ("core.contracts.m04", "JiuyanEventEvidenceArtifact"),
    ("core.contracts.m04", "JiuyanIndustryLogicEvidenceArtifact"),
    ("core.contracts.m04", "JiuyanRejectedAttributionRecord"),
    ("core.contracts.m04", "JyhfEventEvidenceArtifact"),
    ("core.contracts.m04", "JyhfEventEvidenceRecord"),
    ("core.contracts.m04", "OfficialRootFundingScope"),
    ("core.contracts.m04", "ProducerAuthorityKind"),
    ("core.contracts.m04", "ProducerAuthorityRef"),
    ("core.contracts.m04", "PublishEligibility"),
    ("core.contracts.m04", "SpanValidationResult"),
    ("core.contracts.m04", "SubjectMembershipCoverageManifest"),
    ("core.contracts.m04", "SubjectStockMembershipRecord"),
    ("core.contracts.m04", "TimeFieldValue"),
    ("core.contracts.m04", "TripartiteTimestamps"),
    ("core.contracts.m04", "VerifiedRootMemberScope"),
    # core.contracts.m06 (31; stage-2 closure)
    ("core.contracts.m06", "ConfirmedEvidenceRef"),
    ("core.contracts.m06", "ConflictAndCandidateAudit"),
    ("core.contracts.m06", "CounterEvidenceSufficiency"),
    ("core.contracts.m06", "CrossDayEventGroup"),
    ("core.contracts.m06", "CrossDayLogicTimeline"),
    ("core.contracts.m06", "EvaluationWindow"),
    ("core.contracts.m06", "EvidenceCoverageAudit"),
    ("core.contracts.m06", "EvidencePolarity"),
    ("core.contracts.m06", "EvidencePolarityAssessment"),
    ("core.contracts.m06", "IndustryLogicEvaluationResult"),
    ("core.contracts.m06", "IndustryLogicResearchEvaluation"),
    ("core.contracts.m06", "IsolatedAuditEvidenceRef"),
    ("core.contracts.m06", "JiuyanSourceShaVerification"),
    ("core.contracts.m06", "LegalResearchScopeRef"),
    ("core.contracts.m06", "LineClassification"),
    ("core.contracts.m06", "LogicLevel"),
    ("core.contracts.m06", "LogicState"),
    ("core.contracts.m06", "M04EvidenceTrack"),
    ("core.contracts.m06", "QualitativeBeliefOutput"),
    ("core.contracts.m06", "RejectionInfo"),
    ("core.contracts.m06", "RejectionStage"),
    ("core.contracts.m06", "ResearchAuditRef"),
    ("core.contracts.m06", "ResearchEvidenceRef"),
    ("core.contracts.m06", "RootMatchRole"),
    ("core.contracts.m06", "ScopeSourceType"),
    ("core.contracts.m06", "SlegAuthorityKind"),
    ("core.contracts.m06", "SlegProducerAuthorityMeta"),
    ("core.contracts.m06", "SlegSemanticDraft"),
    ("core.contracts.m06", "StageStatusAudit"),
    ("core.contracts.m06", "TimelineEventEntry"),
    ("core.contracts.m06", "TrackCoverageSummary"),
    # core.contracts.m07 (31; stage-2 closure)
    ("core.contracts.m07", "B2BasisResult"),
    ("core.contracts.m07", "B2Grade"),
    ("core.contracts.m07", "B2MarketGradeRecord"),
    ("core.contracts.m07", "B2MarketStateRaw"),
    ("core.contracts.m07", "BeliefProxyReferenceView"),
    ("core.contracts.m07", "CredibilityDiagnostics"),
    ("core.contracts.m07", "EffectiveMarketState"),
    ("core.contracts.m07", "FieldStatus"),
    ("core.contracts.m07", "K1LimitUpEchelonEvidence"),
    ("core.contracts.m07", "K2SectorEffectEvidence"),
    ("core.contracts.m07", "K3BreadthEvidence"),
    ("core.contracts.m07", "K4CapitalParticipationEvidence"),
    ("core.contracts.m07", "K5TradingActivityEvidence"),
    ("core.contracts.m07", "K6RelativePerformanceEvidence"),
    ("core.contracts.m07", "K7RecognitionPersistenceEvidence"),
    ("core.contracts.m07", "LocalRepresentativeDiagnostics"),
    ("core.contracts.m07", "MarketRecognitionEvidenceBundle"),
    ("core.contracts.m07", "MarketRecognitionResult"),
    ("core.contracts.m07", "ProducerAuthorityKind"),
    ("core.contracts.m07", "ProducerAuthorityRef"),
    ("core.contracts.m07", "ResolvedScopeSnapshot"),
    ("core.contracts.m07", "ReturnInterval"),
    ("core.contracts.m07", "ReturnUnit"),
    ("core.contracts.m07", "RootResolutionEntry"),
    ("core.contracts.m07", "RootResolutionStatus"),
    ("core.contracts.m07", "ScopeCoverageState"),
    ("core.contracts.m07", "ScopeGranularity"),
    ("core.contracts.m07", "ScopeSourceKind"),
    ("core.contracts.m07", "SemanticEvaluationSlot"),
    ("core.contracts.m07", "SourceQualityEntry"),
    ("core.contracts.m07", "TopPerformerFact"),
    # core.contracts.m12 (9; anchor audit stage 1; +3 stage-4 CW closure)
    ("core.contracts.m12", "AssetCategory"),
    ("core.contracts.m12", "AuditAccessRecord"),
    ("core.contracts.m12", "AuthorityClass"),
    ("core.contracts.m12", "AuthorizationDecisionKind"),
    ("core.contracts.m12", "EvidenceRef"), ("core.contracts.m12", "ExecutionMode"),
    ("core.contracts.m12", "OperationChannel"),
    ("core.contracts.m12", "Rs05InternalAnchorAuditRecord"),
    ("core.contracts.m12", "SnapshotDomain"),
    # core.contracts.m13 (20; stage-4 WR closure, ReportDraftSavePayload)
    ("core.contracts.m13", "ApprovalState"),
    ("core.contracts.m13", "AssetDeliveryMode"),
    ("core.contracts.m13", "AudienceView"),
    ("core.contracts.m13", "DisclosureItem"),
    ("core.contracts.m13", "DisclosureTier"),
    ("core.contracts.m13", "EmbeddedChartEntry"),
    ("core.contracts.m13", "EpistemicLayer"),
    ("core.contracts.m13", "GenerationMode"),
    ("core.contracts.m13", "PinnedRefDigestAnchor"),
    ("core.contracts.m13", "PublishState"),
    ("core.contracts.m13", "ReportDocumentModel"),
    ("core.contracts.m13", "ReportDraftSavePayload"),
    ("core.contracts.m13", "ReportEditAuditPayload"),
    ("core.contracts.m13", "ReportGateStatus"),
    ("core.contracts.m13", "ReportSectionBlock"),
    ("core.contracts.m13", "ReportType"),
    ("core.contracts.m13", "SectionDomain"),
    ("core.contracts.m13", "StatementCategory"),
    ("core.contracts.m13", "T3SuppressionEntry"),
    ("core.contracts.m13", "WrRecordNamespace"),
    # core.contracts.m14 (20; stage-4 CW closure, PostMarketReviewResultSet)
    ("core.contracts.m14", "AssemblyEdgeClass"),
    ("core.contracts.m14", "AssemblyNodeExecutionRecord"),
    ("core.contracts.m14", "AssemblySafetyGuardrails"),
    ("core.contracts.m14", "AuditOnlyPinnedRefEntry"),
    ("core.contracts.m14", "CapabilityVersionSpec"),
    ("core.contracts.m14", "DeclaredNodeRole"),
    ("core.contracts.m14", "ExplicitGapDisclosureEntry"),
    ("core.contracts.m14", "FormalHistoryAnchorBundle"),
    ("core.contracts.m14", "FullMarketLiveAnchorProjection"),
    ("core.contracts.m14", "ImplicatedAnchorVerdict"),
    ("core.contracts.m14", "ImplicatedRs05AnchorProjection"),
    ("core.contracts.m14", "LiveAnchorVerdict"),
    ("core.contracts.m14", "M14DiagnosticCode"),
    ("core.contracts.m14", "M14ScopeTag"),
    ("core.contracts.m14", "NodeAssemblyDisposition"),
    ("core.contracts.m14", "ParameterComparisonBindingRecord"),
    ("core.contracts.m14", "PinnedModuleRefEntry"),
    ("core.contracts.m14", "PostMarketReviewResultSet"),
    ("core.contracts.m14", "RecipeKind"),
    ("core.contracts.m14", "SemanticHandoverEdgeProjection"),
    # core.contracts.m11 (17; stage-5a E2 closure, exact classes only)
    ("core.contracts.m11", "ComponentStatusRecord"),
    ("core.contracts.m11", "E2SummaryCounts"),
    ("core.contracts.m11", "FormalPoolBoundaryDeclaration"),
    ("core.contracts.m11", "HardGateAudit"),
    ("core.contracts.m11", "HardGateOutcome"),
    ("core.contracts.m11", "HistoricalObservationStatus"),
    ("core.contracts.m11", "IndependentTwoBoardObservationItem"),
    ("core.contracts.m11", "IndependentTwoBoardObservationResult"),
    ("core.contracts.m11", "M11EntryKind"),
    ("core.contracts.m11", "M11StageId"),
    ("core.contracts.m11", "ObservationDisposition"),
    ("core.contracts.m11", "ObservationQualificationLayer"),
    ("core.contracts.m11", "QualificationDomainType"),
    ("core.contracts.m11", "QualificationKey"),
    ("core.contracts.m11", "SecurityBoard"),
    ("core.contracts.m11", "TwoBoardFactLayer"),
    ("core.contracts.m11", "TwoBoardFactStatus"),
    # core.contracts.m11 stage-5b E1 (+13) / E3 (+14), exact classes
    ("core.contracts.m11", "AdmissionDisposition"),
    ("core.contracts.m11", "ChannelStateKind"),
    ("core.contracts.m11", "E1ExtendedHardGatesAudit"),
    ("core.contracts.m11", "E1SummaryCounts"),
    ("core.contracts.m11", "MainlinePoolAdmissionItem"),
    ("core.contracts.m11", "MainlinePoolAdmissionResult"),
    ("core.contracts.m11", "MainlineRoutePathKind"),
    ("core.contracts.m11", "PoolSizeDiagnostic"),
    ("core.contracts.m11", "RouteEvaluationAudit"),
    ("core.contracts.m11", "SignalOnlyKind"),
    ("core.contracts.m11", "SignalOnlyRecord"),
    ("core.contracts.m11", "StrongV17GateStatus"),
    ("core.contracts.m11", "TriStateEval"),
    ("core.contracts.m11", "E3DomainSummaryCounts"),
    ("core.contracts.m11", "FormalFadeDisclosureValue"),
    ("core.contracts.m11", "FormalFadeRuleEvalStatus"),
    ("core.contracts.m11", "FormalFadeRuleEvaluation"),
    ("core.contracts.m11", "GeneralLifecycleRuleEvalStatus"),
    ("core.contracts.m11", "GeneralLifecycleRuleEvaluation"),
    ("core.contracts.m11", "LifecycleRecommendation"),
    ("core.contracts.m11", "LifecycleRuleEvaluations"),
    ("core.contracts.m11", "Ma10RuleEvalStatus"),
    ("core.contracts.m11", "Ma10RuleEvaluation"),
    ("core.contracts.m11", "Obs10dRuleEvalStatus"),
    ("core.contracts.m11", "Obs10dRuleEvaluation"),
    ("core.contracts.m11", "PoolLifecycleItem"),
    ("core.contracts.m11", "PoolLifecycleStudyResult"),
})

_TYPE_MARKER = "__m12_type__"
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------------------
# Typed JSON codec
# ---------------------------------------------------------------------------
#
# Plain JSON scalars stay plain (None / bool / int / str).  Everything else
# -- including dict, list and float -- is a tagged object, so (a) a user dict
# can never collide with the marker, (b) non-string dict keys survive, and
# (c) float/Decimal never pass through JSONB's numeric type, which would
# lose the int/float distinction and decimal scale.


def encode_typed_json(value: Any) -> Any:
    """Encode a contract object graph into JSON-serialisable plain data.

    Raises ``TypeError`` for anything outside the supported set (dataclasses
    and enums in ``FROZEN_TYPED_JSON_CLASSES`` only, date, aware datetime, tuple,
    list, frozenset, dict/Mapping, Decimal, exact ``bytes``,
    str/int/float/bool/None) and ``ValueError`` for naive datetimes and
    non-finite numbers.  There is no best-effort fallback encoding.
    ``bytes`` carries no length limit here: any production limit belongs
    to the owning digest verifier and its registry, not to this codec.
    """
    if value is None or isinstance(value, bool):
        return value
    if type(value) is bytes:  # exact only: bytearray/memoryview/subclasses reject
        return {
            _TYPE_MARKER: "bytes",
            "base64": base64.b64encode(value).decode("ascii"),
            "sha256": hashlib.sha256(value).hexdigest(),
            "length": len(value),
        }
    if isinstance(value, Enum):  # before int/str: contract enums are str Enums
        _require_contract_class(type(value))
        return {
            _TYPE_MARKER: "enum",
            "module": type(value).__module__,
            "qualname": type(value).__qualname__,
            "value": encode_typed_json(value.value),
        }
    if isinstance(value, (str, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"non-finite float is not storable: {value!r}")
        return {_TYPE_MARKER: "float", "value": repr(value)}
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"non-finite Decimal is not storable: {value!r}")
        return {_TYPE_MARKER: "decimal", "value": str(value)}
    if isinstance(value, datetime):  # before date: datetime is a date
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(f"naive datetime is not storable: {value!r}")
        return {_TYPE_MARKER: "datetime", "value": value.isoformat()}
    if isinstance(value, date):
        return {_TYPE_MARKER: "date", "value": value.isoformat()}
    if is_dataclass(value) and not isinstance(value, type):
        _require_contract_class(type(value))
        return {
            _TYPE_MARKER: "dataclass",
            "module": type(value).__module__,
            "qualname": type(value).__qualname__,
            "fields": {
                f.name: encode_typed_json(getattr(value, f.name))
                for f in fields(value)
                if f.init
            },
        }
    if isinstance(value, tuple):
        return {_TYPE_MARKER: "tuple",
                "items": [encode_typed_json(v) for v in value]}
    if isinstance(value, list):
        return {_TYPE_MARKER: "list",
                "items": [encode_typed_json(v) for v in value]}
    if isinstance(value, frozenset):
        items = [encode_typed_json(v) for v in value]
        items.sort(key=lambda v: json.dumps(v, sort_keys=True, ensure_ascii=False))
        return {_TYPE_MARKER: "frozenset", "items": items}
    if isinstance(value, Mapping):
        return {
            _TYPE_MARKER: "dict",
            "entries": [
                [encode_typed_json(k), encode_typed_json(v)]
                for k, v in value.items()
            ],
        }
    raise TypeError(
        f"unsupported type for M12 typed JSON: {type(value).__module__}."
        f"{type(value).__qualname__}"
    )


def _require_contract_class(cls: type) -> None:
    if (cls.__module__, cls.__qualname__) not in FROZEN_TYPED_JSON_CLASSES:
        raise TypeError(
            f"class not in the frozen M12 typed-JSON whitelist, not storable: "
            f"{cls.__module__}.{cls.__qualname__}"
        )


def _corrupted(detail: str) -> M12CorruptedRecord:
    return M12CorruptedRecord(f"corrupted M12 typed JSON record: {detail}")


def _resolve_contract_class(module: Any, qualname: Any) -> type:
    if not isinstance(module, str) or not isinstance(qualname, str) \
            or (module, qualname) not in FROZEN_TYPED_JSON_CLASSES:
        raise _corrupted(
            f"class not in the frozen M12 typed-JSON whitelist: "
            f"{module!r}.{qualname!r}")
    try:
        obj: Any = importlib.import_module(module)
        for part in qualname.split("."):
            obj = getattr(obj, part)
    except (ImportError, AttributeError) as exc:
        raise _corrupted(f"unknown class {module}.{qualname}: {exc}") from exc
    if not isinstance(obj, type) or obj.__module__ != module \
            or obj.__qualname__ != qualname:
        raise _corrupted(f"{module}.{qualname} is not that module's class")
    return obj


def decode_typed_json(data: Any) -> Any:
    """Inverse of :func:`encode_typed_json`.

    Any unknown tag, non-whitelisted or unknown class, field-set mismatch,
    naive datetime, or value the contract DTO itself rejects raises
    ``M12CorruptedRecord`` -- a damaged record is never partially decoded.
    """
    if data is None or isinstance(data, (bool, str, int)):
        return data
    if not isinstance(data, dict) or _TYPE_MARKER not in data:
        raise _corrupted(f"untagged composite or scalar: {type(data).__name__}")
    tag = data[_TYPE_MARKER]

    if tag in ("tuple", "list", "frozenset"):
        items = data.get("items")
        if not isinstance(items, list):
            raise _corrupted(f"{tag} items is not a list")
        decoded = [decode_typed_json(v) for v in items]
        if tag == "tuple":
            return tuple(decoded)
        if tag == "list":
            return decoded
        try:
            return frozenset(decoded)
        except TypeError as exc:
            raise _corrupted(f"unhashable frozenset item: {exc}") from exc
    if tag == "dict":
        entries = data.get("entries")
        if not isinstance(entries, list):
            raise _corrupted("dict entries is not a list")
        result: dict[Any, Any] = {}
        for entry in entries:
            if not isinstance(entry, list) or len(entry) != 2:
                raise _corrupted(f"dict entry is not a pair: {entry!r}")
            key = decode_typed_json(entry[0])
            try:
                if key in result:
                    raise _corrupted(f"duplicate dict key: {key!r}")
                result[key] = decode_typed_json(entry[1])
            except TypeError as exc:
                raise _corrupted(f"unhashable dict key {key!r}: {exc}") from exc
        return result
    if tag == "bytes":
        if set(data) != {_TYPE_MARKER, "base64", "sha256", "length"}:
            raise _corrupted(
                f"bytes key set mismatch: {sorted(str(k) for k in data)}")
        encoded, digest, length = data["base64"], data["sha256"], data["length"]
        if type(length) is not int:  # exact int; bool is not a length
            raise _corrupted(f"bytes length is not an exact int: {length!r}")
        if type(encoded) is not str:
            raise _corrupted(f"bytes base64 is not a string: {type(encoded).__name__}")
        if type(digest) is not str or not _SHA256_HEX.fullmatch(digest):
            raise _corrupted(f"bytes sha256 is not lowercase 64-hex: {digest!r}")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise _corrupted(f"bytes base64 is not strictly decodable: {exc}") from exc
        if base64.b64encode(raw).decode("ascii") != encoded:
            raise _corrupted("bytes base64 is not in canonical form")
        if length != len(raw):
            raise _corrupted(
                f"bytes length mismatch: stored {length}, actual {len(raw)}")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise _corrupted("bytes sha256 mismatch")
        return raw
    if tag == "float":
        try:
            number = float(data["value"])
        except (KeyError, TypeError, ValueError) as exc:
            raise _corrupted(f"bad float {data.get('value')!r}: {exc}") from exc
        if not math.isfinite(number):
            raise _corrupted(f"non-finite float: {number!r}")
        return number
    if tag == "decimal":
        try:
            number_d = Decimal(data["value"])
        except (KeyError, TypeError, InvalidOperation) as exc:
            raise _corrupted(f"bad Decimal {data.get('value')!r}: {exc}") from exc
        if not number_d.is_finite():
            raise _corrupted(f"non-finite Decimal: {number_d!r}")
        return number_d
    if tag == "date":
        try:
            return date.fromisoformat(data["value"])
        except (KeyError, TypeError, ValueError) as exc:
            raise _corrupted(f"bad date {data.get('value')!r}: {exc}") from exc
    if tag == "datetime":
        try:
            moment = datetime.fromisoformat(data["value"])
        except (KeyError, TypeError, ValueError) as exc:
            raise _corrupted(f"bad datetime {data.get('value')!r}: {exc}") from exc
        if moment.tzinfo is None or moment.utcoffset() is None:
            raise _corrupted(f"stored datetime is naive: {moment!r}")
        return moment
    if tag == "enum":
        cls = _resolve_contract_class(data.get("module"), data.get("qualname"))
        if not issubclass(cls, Enum):
            raise _corrupted(f"{cls.__module__}.{cls.__qualname__} is not an Enum")
        if "value" not in data:
            raise _corrupted("enum without value")
        try:
            return cls(decode_typed_json(data["value"]))
        except ValueError as exc:
            raise _corrupted(
                f"unknown {cls.__qualname__} value {data['value']!r}") from exc
    if tag == "dataclass":
        cls = _resolve_contract_class(data.get("module"), data.get("qualname"))
        if not is_dataclass(cls):
            raise _corrupted(f"{cls.__module__}.{cls.__qualname__} is not a dataclass")
        stored = data.get("fields")
        if not isinstance(stored, dict):
            raise _corrupted(f"{cls.__qualname__} fields is not an object")
        expected = {f.name for f in fields(cls) if f.init}
        if set(stored) != expected:
            raise _corrupted(
                f"{cls.__qualname__} field set mismatch: "
                f"missing={sorted(expected - set(stored))} "
                f"extra={sorted(set(stored) - expected)}"
            )
        kwargs = {name: decode_typed_json(v) for name, v in stored.items()}
        try:
            return cls(**kwargs)
        except M12CorruptedRecord:
            raise
        except Exception as exc:  # DTO __post_init__ rejected its own record
            raise _corrupted(
                f"{cls.__qualname__} rejected stored fields: "
                f"{type(exc).__name__}: {exc}") from exc
    raise _corrupted(f"unknown type tag: {tag!r}")


# ---------------------------------------------------------------------------
# Repository
# ---------------------------------------------------------------------------

# Asset row keys (ARCH-BRIEF) that map 1:1 onto scalar columns.  Enum values
# arrive already as their .value strings; dates/datetimes stay native.
_ASSET_SCALAR_COLUMNS = (
    "asset_category", "authority_class", "write_port", "producer_module",
    "artifact_kind", "natural_version_key", "pinned_version_ref",
    "subject_ref", "trade_date", "cutoff_at", "read_semantics",
    "contract_version", "rule_version", "digest_schema_version",
    "content_digest", "artifact_status", "digest_publish_eligibility",
    "publish_eligibility", "save_status", "persisted_at", "scope_version",
    "parent_version_ref", "plan_id", "plan_version", "scope_tag",
)
_ASSET_JSON_COLUMNS = (
    "upstream_pinned_refs", "evidence_refs",
    "limitations_and_open_disclosures", "payload_json", "idempotency_meta",
)
_ASSET_COLUMNS = _ASSET_SCALAR_COLUMNS + _ASSET_JSON_COLUMNS
_NATURAL_KEY = ("asset_category", "producer_module", "artifact_kind",
                "natural_version_key")

_SNAPSHOT_COLUMNS = (
    "snapshot_domain", "snapshot_version", "trade_date", "cutoff_at",
    "snapshot_as_of_basis", "contains_same_day_t_cmd_changes",
    "coverage_status", "is_verified_legal_empty", "seed_provenance",
    "records", "isolated_unconfirmed_candidates", "candidate_channel_status",
)
PUBLIC_SHAPE = "public_v1"
STAGE1_SHAPE = "e2e_stage1_v1"
_STAGE1_ASSET_SCALAR_COLUMNS = (
    _ASSET_SCALAR_COLUMNS[:8] + ("target_scope_key",) + _ASSET_SCALAR_COLUMNS[8:]
)
_STAGE1_SNAPSHOT_COLUMNS = _SNAPSHOT_COLUMNS + ("content_digest",)
DIRECTORY_AUDIT_TABLE = "m12_directory_snapshot_run_audits"
ANCHOR_AUDIT_TABLE = "m12_rs05_internal_anchor_audits"
# Stage-5b D9 approved (Mira #15 7723940078): one whole-package
# audit row for the six seed snapshots, never the anchor table.
# The table exists ONLY in the 5b formal isolated schema and in the
# 5b probe temporary schemas the probes actually create
# (runtime.e2e_stage5b_seed_probe: e2e_stage5b_seed_test_<pid>_<ts>_<a-d>;
# runtime.e2e_stage5b_probe: e2e_stage5b_integration_test_<pid>_<ts>_<x>).
# public, the 5a schema and every other schema never get this table.
# This DDL gate does NOT widen any read predicate: production seed
# reads still recognise only the formal isolated schema (D10).
SEED_PACKAGE_AUDIT_TABLE = "m12_rs05_stage5b_seed_audits"
STAGE5B_FORMAL_SCHEMA = "e2e_20261207_stage5b_seed_internal_r2"
_STAGE5B_PROBE_SCHEMA = re.compile(
    r"^e2e_stage5b_(?:seed|integration)_test_\d+_\d+_[a-z]$")


def stage5b_seed_audit_schema(schema: str) -> bool:
    """D9 DDL gate: 5b whitelist schema (isolated or formal public)
    or 5b probe temporary schema only."""
    return (schema in (STAGE5B_FORMAL_SCHEMA, "public")
            or _STAGE5B_PROBE_SCHEMA.match(schema) is not None)


def stage1_add_column_migrations(schema: str) -> tuple[str, ...]:
    """Explicit additive migrations for pre-existing public-shape tables."""
    if not _IDENTIFIER.match(schema) or len(schema) > 63:
        raise ValueError(f"invalid schema identifier: {schema!r}")
    snapshots = f'"{schema}"."m12_formal_history_snapshots"'
    assets = f'"{schema}"."m12_assets"'
    return (
        f"ALTER TABLE {assets} ADD COLUMN IF NOT EXISTS "
        "target_scope_key text NOT NULL "
        "CHECK (btrim(target_scope_key) <> '')",
        f"ALTER TABLE {snapshots} "
        "ADD COLUMN IF NOT EXISTS content_digest text",
    )


class PostgresM12Repository:
    """Writable M12 repository on the independent AlphaPilot PG instance.

    ``dsn`` (without a password) or the individual connection parameters may
    be injected, as may ``schema`` -- integration tests isolate themselves
    in their own schema and clean up by dropping it, which is also the only
    way rows ever leave these immutable tables.
    """

    def __init__(
        self,
        dsn: str | None = None,
        *,
        schema: str,
        host: str = "127.0.0.1",
        port: int = 5434,
        dbname: str = "alphapilot_m12",
        user: str = "alphapilot",
        pgpassfile: str | None = DEFAULT_PGPASSFILE,
        data_directory: str = DEFAULT_DATA_DIRECTORY,
        shape: str = PUBLIC_SHAPE,
    ) -> None:
        if not _IDENTIFIER.match(schema) or len(schema) > 63:
            raise ValueError(f"invalid schema identifier: {schema!r}")
        if dsn is not None and _DSN_PASSWORD.search(dsn):
            raise ValueError(
                "DSN must not carry a password; credentials come only from "
                "the PGPASSFILE password file"
            )
        self._dsn = dsn
        self._schema = schema
        self._dbname = _dbname_from_dsn(dsn) if dsn is not None else dbname
        self._connect_params = {"host": host, "port": port,
                                "dbname": dbname, "user": user}
        if shape not in (PUBLIC_SHAPE, STAGE1_SHAPE):
            raise ValueError(f"unknown M12 repository shape: {shape!r}")
        self._pgpassfile = pgpassfile
        self._data_directory = data_directory
        self._shape = shape

    @property
    def schema(self) -> str:
        return self._schema

    @property
    def dbname(self) -> str:
        return self._dbname

    @property
    def shape(self) -> str:
        return self._shape

    @property
    def _asset_scalar_columns(self):
        return _STAGE1_ASSET_SCALAR_COLUMNS if self._shape == STAGE1_SHAPE else _ASSET_SCALAR_COLUMNS

    @property
    def _asset_columns(self):
        return self._asset_scalar_columns + _ASSET_JSON_COLUMNS

    @property
    def _snapshot_columns(self):
        return _STAGE1_SNAPSHOT_COLUMNS if self._shape == STAGE1_SHAPE else _SNAPSHOT_COLUMNS

    # -- connection plumbing ------------------------------------------------

    def _table(self, name: str) -> str:
        return f'"{self._schema}"."{name}"'

    @contextmanager
    def _connection(self) -> Iterator[Any]:
        # Credentials only via PGPASSFILE: an environment already providing
        # one wins over the default path; an explicitly passed different
        # path wins over the environment.  The file itself is never read here.
        if self._pgpassfile is not None and (
            "PGPASSFILE" not in os.environ
            or self._pgpassfile != DEFAULT_PGPASSFILE
        ):
            os.environ["PGPASSFILE"] = self._pgpassfile
        connection = None
        try:
            import psycopg2  # type: ignore[import-not-found]

            options = ("-c statement_timeout=30000 -c lock_timeout=10000 "
                       "-c timezone=UTC")
            if self._dsn is not None:
                connection = psycopg2.connect(self._dsn, options=options)
            else:
                connection = psycopg2.connect(options=options,
                                              **self._connect_params)
            yield connection
            connection.commit()
        except (M12StoreError, M12CorruptedRecord):
            if connection is not None:
                connection.rollback()
            raise
        except Exception as exc:
            if connection is not None:
                connection.rollback()
            raise M12StoreError(
                f"M12 store I/O failed: {type(exc).__name__}: {exc}"
            ) from exc
        finally:
            if connection is not None:
                connection.close()

    @staticmethod
    def _fetch_dicts(cursor: Any) -> list[dict[str, Any]]:
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    # -- DDL ------------------------------------------------------------------

    def ensure_schema(self) -> None:
        """Create schema, tables and immutability triggers if absent.

        Idempotent and additive only: it never drops tables or rows, so
        running it against a populated database is safe.  The one
        constraint it may add to a pre-existing table is the audit
        ``audit_id`` UNIQUE (below); if legacy rows already carry a
        duplicate ``audit_id`` that ALTER fails explicitly as
        ``M12StoreError`` -- duplicates are never silently cleaned up.
        Production assembly must reach this through :func:`bootstrap_m12`,
        not by calling it ad hoc.
        """
        assets = self._table("m12_assets")
        audit = self._table("m12_audit_records")
        snapshots = self._table("m12_formal_history_snapshots")
        directory_audit = self._table(DIRECTORY_AUDIT_TABLE)
        anchor_audit = self._table(ANCHOR_AUDIT_TABLE)
        seed_audit = self._table(SEED_PACKAGE_AUDIT_TABLE)
        reject = self._table("m12_reject_mutation")
        stage1 = self._shape == STAGE1_SHAPE
        target_column = ("target_scope_key text NOT NULL "
                         "CHECK (btrim(target_scope_key) <> ''),") if stage1 else ""
        digest_column = "content_digest text," if stage1 else ""
        statements = [
            f'CREATE SCHEMA IF NOT EXISTS "{self._schema}"',
            f"""
            CREATE TABLE IF NOT EXISTS {assets} (
                asset_category text NOT NULL,
                authority_class text,
                write_port text,
                producer_module text NOT NULL,
                artifact_kind text NOT NULL,
                natural_version_key text NOT NULL,
                pinned_version_ref text NOT NULL,
                subject_ref text,
                {target_column}
                trade_date date,
                cutoff_at timestamptz,
                read_semantics text,
                contract_version text,
                rule_version text,
                digest_schema_version text,
                content_digest text,
                artifact_status text,
                digest_publish_eligibility text,
                publish_eligibility text,
                save_status text,
                persisted_at timestamptz,
                scope_version text,
                parent_version_ref text,
                plan_id text,
                plan_version text,
                scope_tag text,
                upstream_pinned_refs jsonb,
                evidence_refs jsonb,
                limitations_and_open_disclosures jsonb,
                payload_json jsonb,
                idempotency_meta jsonb,
                CONSTRAINT m12_assets_natural_key_unique UNIQUE
                    (asset_category, producer_module, artifact_kind,
                     natural_version_key),
                CONSTRAINT m12_assets_pinned_ref_unique UNIQUE
                    (pinned_version_ref)
            )
            """,
            f"CREATE INDEX IF NOT EXISTS m12_assets_producer_date_idx "
            f"ON {assets} (producer_module, trade_date)",
            f"""
            CREATE TABLE IF NOT EXISTS {audit} (
                audit_seq bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                audit_id text NOT NULL,
                occurred_at timestamptz NOT NULL,
                run_id text NOT NULL,
                correlation_id text NOT NULL,
                verified_caller_principal_id text,
                declared_caller_id text NOT NULL,
                declared_producer_module text,
                execution_mode text NOT NULL,
                operation_channel text NOT NULL,
                target_asset_key text NOT NULL,
                auth_decision text NOT NULL,
                deny_reason_code text,
                record_json jsonb NOT NULL,
                CONSTRAINT m12_audit_records_audit_id_unique UNIQUE (audit_id)
            )
            """,
            # audit_id is the identity of a non-repudiation record
            # (Contract RS-04, append-only): a second row under the same
            # audit_id -- identical or not -- is rejected by the storage
            # layer, never appended as an ambiguous twin and never
            # silently deduplicated (append_audit raises M12StoreError,
            # so the service layer can fail closed).  Tables created
            # before this constraint existed (only a plain audit_id
            # index) get it added here, idempotently.
            f"""
            DO $m12$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'm12_audit_records_audit_id_unique'
                      AND conrelid = '{audit}'::regclass
                ) THEN
                    ALTER TABLE {audit} ADD CONSTRAINT
                        m12_audit_records_audit_id_unique UNIQUE (audit_id);
                END IF;
            END;
            $m12$
            """,
            f"""
            CREATE TABLE IF NOT EXISTS {snapshots} (
                snapshot_domain text NOT NULL,
                snapshot_version text NOT NULL,
                trade_date date,
                cutoff_at timestamptz,
                snapshot_as_of_basis text,
                contains_same_day_t_cmd_changes boolean,
                coverage_status text,
                is_verified_legal_empty boolean,
                seed_provenance text,
                records jsonb,
                isolated_unconfirmed_candidates jsonb,
                candidate_channel_status text,
                {digest_column}
                CONSTRAINT m12_formal_history_snapshots_unique UNIQUE
                    (snapshot_domain, snapshot_version)
            )
            """,
            f"""
            CREATE OR REPLACE FUNCTION {reject}() RETURNS trigger
            LANGUAGE plpgsql AS $m12$
            BEGIN
                RAISE EXCEPTION
                    'M12 immutable table %.%: % is forbidden (append-only; '
                    'a revision is a new natural_version_key)',
                    TG_TABLE_SCHEMA, TG_TABLE_NAME, TG_OP
                    USING ERRCODE = 'raise_exception';
            END;
            $m12$
            """,
        ]
        tables = [(assets, "m12_assets_immutable"),
                  (audit, "m12_audit_records_immutable"),
                  (snapshots, "m12_formal_history_snapshots_immutable")]
        if stage1:
            statements += [
                # CREATE TABLE IF NOT EXISTS never upgrades the pre-existing
                # PUBLIC_SHAPE tables.  Stage-1 asset reads/writes require
                # target_scope_key and stage-5b formal seed reads/inserts
                # require content_digest, so promote both explicitly.
                # Additive and idempotent; no compatibility fallback.
                *stage1_add_column_migrations(self._schema),
                f"""CREATE TABLE IF NOT EXISTS {directory_audit} (
                    run_id text PRIMARY KEY CHECK (btrim(run_id) <> ''),
                    correlation_id text NOT NULL CHECK (btrim(correlation_id) <> ''),
                    record_json jsonb NOT NULL)""",
                f"""CREATE TABLE IF NOT EXISTS {anchor_audit} (
                    snapshot_domain text NOT NULL,
                    snapshot_version text NOT NULL,
                    content_digest text NOT NULL,
                    record_json jsonb NOT NULL,
                    CONSTRAINT m12_rs05_internal_anchor_audits_unique
                        UNIQUE (snapshot_domain, snapshot_version))""",
            ]
            tables += [(directory_audit, "m12_directory_snapshot_run_audits_immutable"),
                       (anchor_audit, "m12_rs05_internal_anchor_audits_immutable")]
            if stage5b_seed_audit_schema(self._schema):
                # D9 (7723940078): 5b formal isolated / 5b probe only.
                statements.append(
                    f"""CREATE TABLE IF NOT EXISTS {seed_audit} (
                    package_id text PRIMARY KEY CHECK (btrim(package_id) <> ''),
                    record_json jsonb NOT NULL)""")
                tables.append(
                    (seed_audit, "m12_rs05_stage5b_seed_audits_immutable"))
        for table, trigger in tables:
            statements.append(f"DROP TRIGGER IF EXISTS {trigger} ON {table}")
            # Statement-level so TRUNCATE is covered too: a row-level
            # UPDATE/DELETE trigger alone would leave TRUNCATE as a
            # silent way to empty an "immutable" table.  (DROP remains
            # an owner/DDL act outside trigger reach.)
            statements.append(
                f"CREATE TRIGGER {trigger} "
                f"BEFORE UPDATE OR DELETE OR TRUNCATE ON {table} "
                f"FOR EACH STATEMENT EXECUTE FUNCTION {reject}()"
            )
        with self._connection() as connection:
            with connection.cursor() as cursor:
                for statement in statements:
                    cursor.execute(statement)

    # -- budget gate ------------------------------------------------------------

    def check_budget(self) -> BudgetCheck:
        """Measure disk headroom and database size; never estimate.

        STOP when the data volume has < 15 GiB free or the database is
        > 10 GiB; ALERT when the database is > 5 GiB; otherwise OK
        (dispatch-mandated operational thresholds; the status -- and the
        engine's ``BUDGET_ALERT`` diagnostic for ALERT -- is an
        operational diagnostic, not a Contract §3.3 normative error
        code).  A
        measurement failure raises ``M12StoreError`` (the service treats a
        failed check as fail-closed), it is never reported as OK.
        """
        path = self._data_directory if Path(self._data_directory).exists() else "/"
        try:
            disk_avail = shutil.disk_usage(path).free
        except OSError as exc:
            raise M12StoreError(
                f"M12 budget disk measurement failed for {path}: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_database_size(current_database())")
                db_bytes = int(cursor.fetchone()[0])
        if disk_avail < _DISK_STOP_BYTES or db_bytes > _DB_STOP_BYTES:
            status = "STOP"
        elif db_bytes > _DB_ALERT_BYTES:
            status = "ALERT"
        else:
            status = "OK"
        message = (
            f"budget {status}: disk_avail_bytes={disk_avail} "
            f"(stop < {_DISK_STOP_BYTES}, measured at {path}), "
            f"db_bytes={db_bytes} (alert > {_DB_ALERT_BYTES}, "
            f"stop > {_DB_STOP_BYTES})"
        )
        return BudgetCheck(status=status, disk_avail_bytes=disk_avail,
                           db_bytes=db_bytes, message=message)

    def acceptance_row_counts(self) -> dict[str, dict[str, int | None]]:
        """Read-only exact row counts for assembly reconciliation.

        Own-schema tables must exist.  Public is inspected only through
        ``information_schema`` and SELECT; this method never bootstraps,
        creates or writes public.  A missing public table is ``None``, not
        a fabricated zero.
        """
        own = ["m12_assets", "m12_audit_records",
               "m12_formal_history_snapshots"]
        if self._shape == STAGE1_SHAPE:
            own += [DIRECTORY_AUDIT_TABLE, ANCHOR_AUDIT_TABLE]
        public = ["m12_assets", "m12_audit_records",
                  "m12_formal_history_snapshots"]
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                own_counts: dict[str, int | None] = {}
                for table in own:
                    cursor.execute(f"SELECT count(*) FROM {self._table(table)}")
                    own_counts[table] = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT table_name FROM information_schema.tables "
                    "WHERE table_schema='public' AND table_name = ANY(%s)",
                    (public,))
                present = {row[0] for row in cursor.fetchall()}
                public_counts: dict[str, int | None] = {}
                for table in public:
                    if table not in present:
                        public_counts[table] = None
                        continue
                    cursor.execute(f'SELECT count(*) FROM "public"."{table}"')
                    public_counts[table] = int(cursor.fetchone()[0])
        return {self._schema: own_counts, "public": public_counts}

    # -- assets -----------------------------------------------------------------

    @staticmethod
    def _jsonb(value: Any) -> str | None:
        if value is None:
            return None
        return json.dumps(value, ensure_ascii=False, allow_nan=False)

    def _encode_asset(self, row: Mapping[str, Any]) -> list[Any]:
        for key in _NATURAL_KEY + ("pinned_version_ref",):
            if not isinstance(row.get(key), str) or not row[key]:
                raise M12StoreError(
                    f"asset row missing required key field {key!r}: "
                    f"{row.get(key)!r}"
                )
        try:
            evidence = row.get("evidence_refs")
            payload = row.get("payload")
            json_values = {
                "upstream_pinned_refs": self._string_list(
                    row.get("upstream_pinned_refs"), "upstream_pinned_refs"),
                "evidence_refs": None if evidence is None
                else encode_typed_json(tuple(evidence)),
                "limitations_and_open_disclosures": self._string_list(
                    row.get("limitations_and_open_disclosures"),
                    "limitations_and_open_disclosures"),
                "payload_json": None if payload is None
                else encode_typed_json(payload),
                "idempotency_meta": row.get("idempotency_meta"),
            }
            if json_values["idempotency_meta"] is not None and not isinstance(
                json_values["idempotency_meta"], dict
            ):
                raise TypeError("idempotency_meta must be a dict or None")
            encoded_json = {k: self._jsonb(v) for k, v in json_values.items()}
        except (TypeError, ValueError) as exc:
            raise M12StoreError(
                f"asset row is not storable: {type(exc).__name__}: {exc}"
            ) from exc
        return [row.get(c) for c in self._asset_scalar_columns] + [
            encoded_json[c] for c in _ASSET_JSON_COLUMNS
        ]

    @staticmethod
    def _string_list(value: Any, name: str) -> list[str] | None:
        if value is None:
            return None
        items = list(value)
        if not all(isinstance(v, str) for v in items):
            raise TypeError(f"{name} must contain only strings")
        return items

    @staticmethod
    def _decode_string_tuple(value: Any, name: str) -> tuple[str, ...] | None:
        if value is None:
            return None
        if not isinstance(value, list) or not all(
            isinstance(v, str) for v in value
        ):
            raise _corrupted(f"{name} is not a JSON list of strings")
        return tuple(value)

    def _decode_asset(self, stored: Mapping[str, Any]) -> dict[str, Any]:
        row = {c: stored[c] for c in self._asset_scalar_columns}
        row["upstream_pinned_refs"] = self._decode_string_tuple(
            stored["upstream_pinned_refs"], "upstream_pinned_refs")
        row["limitations_and_open_disclosures"] = self._decode_string_tuple(
            stored["limitations_and_open_disclosures"],
            "limitations_and_open_disclosures")
        row["evidence_refs"] = (
            None if stored["evidence_refs"] is None
            else decode_typed_json(stored["evidence_refs"])
        )
        row["payload"] = (
            None if stored["payload_json"] is None
            else decode_typed_json(stored["payload_json"])
        )
        meta = stored["idempotency_meta"]
        if meta is not None and not isinstance(meta, dict):
            raise _corrupted("idempotency_meta is not a JSON object")
        row["idempotency_meta"] = meta
        if self._shape == PUBLIC_SHAPE:
            # Public DDL is not migrated in stage 1.  New saves carry G5 in
            # service idempotency metadata; an old row without it remains
            # None and is rejected by the read classifier, never backfilled.
            row["target_scope_key"] = meta.get("target_scope_key") if isinstance(meta, dict) else None
        return row

    def insert_asset(self, row: dict) -> tuple[bool, dict]:
        """Atomically append one asset, or return the committed existing row.

        Returns ``(True, authoritative_row)`` for the unique winner and
        ``(False, existing_row)`` on a natural-key conflict; comparing the
        existing row's digest/attribution against the incoming request
        (idempotent reuse vs version conflict) is the service layer's job.
        A pinned-ref collision under a *different* natural key is not an
        idempotency conflict and surfaces as ``M12StoreError``.
        """
        values = self._encode_asset(row)
        columns = ", ".join(self._asset_columns)
        placeholders = ", ".join(
            "%s::jsonb" if c in _ASSET_JSON_COLUMNS else "%s"
            for c in self._asset_columns
        )
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {self._table('m12_assets')} ({columns}) "
                    f"VALUES ({placeholders}) "
                    # No conflict target: natural-key and pinned-ref UNIQUE
                    # indexes race for the same row; targeting one lets the
                    # other raise UniqueViolation under real concurrency.
                    # The SELECT below re-establishes which key collided.
                    f"ON CONFLICT DO NOTHING "
                    f"RETURNING {columns}",
                    values,
                )
                inserted = self._fetch_dicts(cursor)
                if inserted:
                    return True, self._decode_asset(inserted[0])
                cursor.execute(
                    f"SELECT {columns} FROM {self._table('m12_assets')} "
                    f"WHERE " + " AND ".join(f"{c} = %s" for c in _NATURAL_KEY),
                    [row[c] for c in _NATURAL_KEY],
                )
                existing = self._fetch_dicts(cursor)
        if len(existing) != 1:
            raise M12StoreError(
                f"unique conflict but {len(existing)} natural-key rows for "
                f"(a pinned-ref collision under a different natural key, or "
                f"a vanished row) "
                f"{tuple(row[c] for c in _NATURAL_KEY)!r}"
            )
        return False, self._decode_asset(existing[0])

    def get_asset_by_ref(self, pinned_version_ref: str) -> dict | None:
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT {', '.join(self._asset_columns)} "
                    f"FROM {self._table('m12_assets')} "
                    f"WHERE pinned_version_ref = %s",
                    (pinned_version_ref,),
                )
                rows = self._fetch_dicts(cursor)
        return self._decode_asset(rows[0]) if rows else None

    def list_assets(
        self, *, producer_module: str, date_from: date, date_to: date
    ) -> tuple[dict, ...]:
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT {', '.join(self._asset_columns)} "
                    f"FROM {self._table('m12_assets')} "
                    f"WHERE producer_module = %s "
                    f"AND trade_date >= %s AND trade_date <= %s "
                    f"ORDER BY trade_date, pinned_version_ref",
                    (producer_module, date_from, date_to),
                )
                rows = self._fetch_dicts(cursor)
        return tuple(self._decode_asset(r) for r in rows)

    # -- formal history snapshots (read-only) -----------------------------------

    @staticmethod
    def _decode_record_tuple(
        value: Any, name: str
    ) -> tuple[dict, ...] | None:
        if value is None:
            return None
        if not isinstance(value, list) or not all(
            isinstance(v, dict) for v in value
        ):
            raise _corrupted(f"snapshot {name} is not a JSON list of objects")
        return tuple(value)

    def get_snapshot(
        self, *, snapshot_domain: str, snapshot_version: str
    ) -> dict | None:
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT {', '.join(self._snapshot_columns)} "
                    f"FROM {self._table('m12_formal_history_snapshots')} "
                    f"WHERE snapshot_domain = %s AND snapshot_version = %s",
                    (snapshot_domain, snapshot_version),
                )
                rows = self._fetch_dicts(cursor)
        if not rows:
            return None
        row = dict(rows[0])
        row["records"] = self._decode_record_tuple(row["records"], "records")
        row["isolated_unconfirmed_candidates"] = self._decode_record_tuple(
            row["isolated_unconfirmed_candidates"],
            "isolated_unconfirmed_candidates")
        return row

    def get_stage5b_seed_package_audit(self, *, package_id: str) -> dict | None:
        """Read-only whole-package seed audit (loader writes, M12 reads).

        Plain JSONB returned as-is; shape, pins and confirmation are
        judged by the service-layer seed predicates, never here.  A
        schema bootstrapped before this table existed raises
        ``M12StoreError`` explicitly rather than reading as absent.
        """
        if self._shape != STAGE1_SHAPE:
            raise M12StoreError("seed package audit requires e2e_stage1_v1 shape")
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT record_json FROM {self._table(SEED_PACKAGE_AUDIT_TABLE)} "
                    "WHERE package_id=%s", (package_id,))
                rows = self._fetch_dicts(cursor)
        if not rows:
            return None
        record = rows[0]["record_json"]
        if not isinstance(record, dict):
            raise _corrupted("seed package audit record_json is not an object")
        return record

    def append_directory_snapshot_audit(self, record: Any) -> None:
        """Stage-1 run audit; unique run_id, every failure raises."""
        if self._shape != STAGE1_SHAPE:
            raise M12StoreError("directory snapshot audit requires e2e_stage1_v1 shape")
        try:
            record_json = self._jsonb(encode_typed_json(record))
        except (TypeError, ValueError) as exc:
            raise M12StoreError(f"directory audit is not storable: {type(exc).__name__}: {exc}") from exc
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {self._table(DIRECTORY_AUDIT_TABLE)} "
                    "(run_id, correlation_id, record_json) VALUES (%s, %s, %s::jsonb)",
                    (record.run_id, record.correlation_id, record_json))

    def get_directory_snapshot_audit(self, run_id: str) -> Any | None:
        if self._shape != STAGE1_SHAPE:
            raise M12StoreError("directory snapshot audit requires e2e_stage1_v1 shape")
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"SELECT record_json FROM {self._table(DIRECTORY_AUDIT_TABLE)} WHERE run_id=%s",
                    (run_id,))
                rows = self._fetch_dicts(cursor)
        return decode_typed_json(rows[0]["record_json"]) if rows else None

    # -- audit (append-only) ------------------------------------------------------

    def append_audit(self, record: AuditAccessRecord) -> None:
        """Append one immutable audit record; every failure raises.

        Immutability is enforced in the database (BEFORE UPDATE OR
        DELETE OR TRUNCATE trigger), ``audit_id`` is UNIQUE (a duplicate
        raises ``M12StoreError`` wrapping the UniqueViolation), and an
        unstorable record or any I/O failure likewise raises
        ``M12StoreError`` -- nothing is swallowed, retried, or
        deduplicated here, so a caller that must fail closed on audit
        failure can rely on the exception.
        """
        def enum_value(value: Any) -> Any:
            return value.value if isinstance(value, Enum) else value

        try:
            record_json = self._jsonb(encode_typed_json(record))
        except (TypeError, ValueError) as exc:
            raise M12StoreError(
                f"audit record is not storable: {type(exc).__name__}: {exc}"
            ) from exc
        with self._connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    f"INSERT INTO {self._table('m12_audit_records')} "
                    f"(audit_id, occurred_at, run_id, correlation_id, "
                    f"verified_caller_principal_id, declared_caller_id, "
                    f"declared_producer_module, execution_mode, "
                    f"operation_channel, target_asset_key, auth_decision, "
                    f"deny_reason_code, record_json) "
                    f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, "
                    f"%s, %s::jsonb)",
                    (
                        record.audit_id, record.occurred_at, record.run_id,
                        record.correlation_id,
                        record.verified_caller_principal_id,
                        record.declared_caller_id,
                        record.declared_producer_module,
                        enum_value(record.execution_mode),
                        enum_value(record.operation_channel),
                        record.target_asset_key,
                        enum_value(record.auth_decision),
                        record.deny_reason_code, record_json,
                    ),
                )


M12PostgresRepository = PostgresM12Repository


def bootstrap_m12(
    dsn: str | None = None,
    *,
    schema: str,
    host: str = "127.0.0.1",
    port: int = 5434,
    dbname: str = "alphapilot_m12",
    user: str = "alphapilot",
    pgpassfile: str | None = DEFAULT_PGPASSFILE,
    data_directory: str = DEFAULT_DATA_DIRECTORY,
    shape: str = PUBLIC_SHAPE,
) -> PostgresM12Repository:
    """Controlled production assembly entry point for the M12 store.

    This is the one supported way production code obtains a repository:
    it constructs :class:`PostgresM12Repository` from explicit connection
    parameters (never a hardcoded credential -- the password comes only
    from the ``PGPASSFILE`` file, and a DSN carrying one is rejected by
    the constructor) and runs the idempotent, additive
    :meth:`PostgresM12Repository.ensure_schema` before returning it, so
    schema, tables, the audit ``audit_id`` UNIQUE constraint and the
    immutability triggers are guaranteed present before the first save,
    read, or audit append.  Assembly is then, e.g.::

        service = M12Service(bootstrap_m12(schema="<explicit_schema>"))

    Direct construction without ``ensure_schema`` remains available only
    to tests that manage their own isolated schema.  Any failure --
    invalid schema identifier, password-bearing DSN, unreachable
    database, or a legacy duplicate ``audit_id`` blocking the UNIQUE
    constraint -- raises explicitly (``ValueError`` / ``M12StoreError``);
    there is no fallback repository and no partially-bootstrapped return.
    """
    repository = PostgresM12Repository(
        dsn,
        schema=schema,
        host=host,
        port=port,
        dbname=dbname,
        user=user,
        pgpassfile=pgpassfile,
        data_directory=data_directory,
        shape=shape,
    )
    repository.ensure_schema()
    return repository
