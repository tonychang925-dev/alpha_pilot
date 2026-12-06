"""Frozen M02 Contract v0.3 public contracts (PR #16 commit 60a14ed).

Pure immutable dataclasses, enums, and Protocol boundaries.
No SQL, no database connections, no M03 DTOs, and no M12 internal schemas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Protocol, TypeAlias

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from source_adapters.market.m01_postgres import (
    CalendarRow,
    EquityDailyRow,
    IndexDailyRow,
    MoneyflowRow,
)

# M03 is not yet frozen (Design v0.4 §13): explicit opaque deferred placeholder.
M03DeferredRef: TypeAlias = object

DIGEST_SCHEMA_VERSION = "M02-DIGEST-v2"
M01_CONTRACT_VERSION = "M01-v0.3"
DEFAULT_RULE_VERSION = "M02-v0.3"

CORE_GATE_CAPABILITY_IDS: frozenset[str] = frozenset(
    {
        "M02.E01.BASE",
        "M02.E02.BREADTH",
        "M02.E05.BIG_LOSS",
        "M02.E08.TUSHARE_FLOW",
    }
)

ALLOWED_INPUT_SNAPSHOT_CAPABILITY_IDS: frozenset[str] = frozenset(
    {
        "M02.CALENDAR",
        "M02.E01.BASE",
        "M02.E02.BREADTH",
        "M02.E05.BIG_LOSS",
        "M02.E08.TUSHARE_FLOW",
    }
)

F01_FIELD_ORDER: tuple[str, ...] = (
    "open",
    "high",
    "low",
    "close",
    "pre_close",
    "pct_chg",
    "volume_raw",
    "amount_yuan",
    "ma20_position",
)


class InputQuality(str, Enum):
    OK = "OK"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    SOURCE_RETIRED = "SOURCE_RETIRED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class FieldStatus(str, Enum):
    VALID = "VALID"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    NOT_EVALUATED = "NOT_EVALUATED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    SOURCE_RETIRED = "SOURCE_RETIRED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class SubResultStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class CompositeStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class PublishEligibility(str, Enum):
    PUBLISHABLE = "PUBLISHABLE"
    PUBLISHABLE_WITH_LIMITS = "PUBLISHABLE_WITH_LIMITS"
    WITHHELD = "WITHHELD"
    NOT_PUBLISHED = "NOT_PUBLISHED"


class SaveStatus(str, Enum):
    SAVED = "SAVED"
    SAVE_FAILED = "SAVE_FAILED"
    NOT_ATTEMPTED = "NOT_ATTEMPTED"


class GateCategory(str, Enum):
    CORE_GATE = "CORE_GATE"
    NON_CORE_GATE = "NON_CORE_GATE"
    OUT_OF_PHASE1A_GATE = "OUT_OF_PHASE1A_GATE"


class ResultUsage(str, Enum):
    VALID_RESEARCH = "VALID_RESEARCH"
    AUDIT_RECORD_ONLY = "AUDIT_RECORD_ONLY"


@dataclass(frozen=True)
class LiveContextRef:
    """Opaque reference to optional Live context; never gates M02."""

    ref_id: str
    source_module: str = "OPAQUE"


@dataclass(frozen=True)
class MarketScopeEvidence:
    """External authoritative full-market member evidence (Contract §2.2 / §2.7)."""

    legal_scope_members: tuple[str, ...]
    scope_complete: bool
    authority_source: str
    evidence_version: str | None = None


@dataclass(frozen=True)
class MarketEnvironmentRequest:
    trade_date: date
    cutoff_at: datetime
    index_ids: tuple[str, ...]
    purpose: str
    run_id: str
    rule_version: str = DEFAULT_RULE_VERSION
    strict_pit: bool = True
    market_scope: MarketScopeEvidence | None = None
    input_snapshot_refs: tuple[tuple[str, str], ...] = ()
    live_context: LiveContextRef | None = None


class M01ReadPort(Protocol):
    """Read-only upstream port matching alpha_pilot 81c3d3e PostgresM01Adapter."""

    def read_calendar(
        self,
        *,
        exchange: str,
        start_date: date,
        end_date: date,
        purpose: str,
    ) -> ReadResult[CalendarRow]: ...

    def read_index_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[IndexDailyRow]: ...

    def read_equity_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        strict_pit: bool = False,
    ) -> ReadResult[EquityDailyRow]: ...

    def read_moneyflow(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[MoneyflowRow]: ...


@dataclass(frozen=True)
class CapabilityStatusEntry:
    capability_id: str
    gate_category: GateCategory
    status: SubResultStatus
    reason_code: str | None = None


@dataclass(frozen=True)
class SynthesisDecision:
    composite_status: CompositeStatus
    publish_eligibility: PublishEligibility
    result_usage: ResultUsage
    core_aggregate: SubResultStatus
    non_core_aggregate: SubResultStatus
    all_core_unavailable: bool
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True)
class IndexFieldRecord:
    index_id: str
    field_name: str
    value: Decimal | None
    unit: str
    status: FieldStatus
    reason: str | None


@dataclass(frozen=True)
class E01IndexSubResult:
    status: SubResultStatus
    input_quality: InputQuality
    f01_fields: tuple[IndexFieldRecord, ...]
    ma20_status: FieldStatus
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class E02BreadthSubResult:
    status: SubResultStatus
    input_quality: InputQuality
    scope_complete: bool
    advance_count: int
    decline_count: int
    flat_count: int
    known_count: int
    unknown_count: int
    total_count: int
    advance_ratio: Decimal | None
    coverage: Decimal | None
    shared_breadth_snapshot_id: str
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class E05LossEffectSubResult:
    status: SubResultStatus
    input_quality: InputQuality
    scope_complete: bool
    big_loss_threshold_pct: Decimal
    big_loss_count: int
    known_count: int
    total_count: int
    coverage: Decimal | None
    shared_breadth_snapshot_id: str
    loss_effect_ratio: Decimal | None = None
    loss_effect_ratio_status: FieldStatus = FieldStatus.BLOCKED
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class E08CapitalSubResult:
    status: SubResultStatus
    input_quality: InputQuality
    scope_complete: bool
    tushare_large_net_total_yuan: Decimal | None
    tushare_valid_stock_count: int
    tushare_missing_stock_count: int
    tushare_excluded_post_cutoff_count: int
    tushare_scope_missing_stock_count: int | None
    tushare_source_versions: tuple[str, ...]
    tushare_available_at_min: datetime | None
    tushare_available_at_max: datetime | None
    tushare_input_snapshot_ref: str | None
    f10_status: FieldStatus = FieldStatus.SOURCE_RETIRED
    index_turnover_status: FieldStatus = FieldStatus.BLOCKED
    stock_agg_turnover_status: FieldStatus = FieldStatus.BLOCKED
    capital_confluence_status: FieldStatus = FieldStatus.NOT_EVALUABLE
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class DeferredGapRecord:
    capability_id: str
    business_importance: str
    phase1a_scope: str
    sub_result_status: SubResultStatus
    reason_code: str
    disclosure_note: str


@dataclass(frozen=True)
class ExtReferenceSubResult:
    capability_id: str
    status: SubResultStatus
    client_disclosable_kpis: tuple[tuple[str, Decimal | None], ...] = ()
    internal_table_hidden_from_client: bool = True
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class InputSourceProvenance:
    capability_id: str
    source: str
    read_semantics: str
    input_quality: InputQuality
    row_count: int
    source_versions: tuple[str, ...]
    available_at_min: datetime | None
    available_at_max: datetime | None
    input_snapshot_ref: str | None
    provenance_limitation: str | None = None


@dataclass(frozen=True)
class ProvenanceRecord:
    m01_contract_version: str
    m03_version: str | None
    strict_pit: bool
    live_context_present: bool
    scope_complete: bool
    scope_evidence_authority: str | None
    scope_evidence_version: str | None
    input_qualities: tuple[tuple[str, InputQuality], ...]
    input_sources: tuple[InputSourceProvenance, ...]


@dataclass(frozen=True)
class MarketEnvironmentComposite:
    trade_date: date
    cutoff_at: datetime
    run_id: str
    rule_version: str
    content_digest: str
    composite_status: CompositeStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    result_usage: ResultUsage
    e01: E01IndexSubResult
    e02: E02BreadthSubResult
    e05: E05LossEffectSubResult
    e08: E08CapitalSubResult
    ext_references: tuple[ExtReferenceSubResult, ...]
    deferred_gaps: tuple[DeferredGapRecord, ...]
    provenance: ProvenanceRecord
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if self.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
            raise ValueError("digest_publish_eligibility cannot be NOT_PUBLISHED")
        if (
            self.publish_eligibility is not PublishEligibility.NOT_PUBLISHED
            and self.publish_eligibility is not self.digest_publish_eligibility
        ):
            raise ValueError(
                "publish_eligibility must equal digest_publish_eligibility unless NOT_PUBLISHED"
            )


@dataclass(frozen=True)
class FrameworkAuditRecord:
    trade_date: date | None
    cutoff_at_raw: str | None
    run_id: str
    rule_version: str
    composite_status: CompositeStatus
    publish_eligibility: PublishEligibility
    result_usage: ResultUsage
    failure_code: str
    diagnostics: tuple[Diagnostic, ...]


@dataclass(frozen=True)
class HandoverReceipt:
    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    error_code: str | None = None


class M12HandoverPort(Protocol):
    def save_core_research(
        self,
        composite: MarketEnvironmentComposite,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> HandoverReceipt: ...


@dataclass(frozen=True)
class MarketEnvironmentRunOutput:
    composite: MarketEnvironmentComposite | None
    audit_record: FrameworkAuditRecord | None
    save_status: SaveStatus
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if (self.composite is None) == (self.audit_record is None):
            raise ValueError("exactly one of composite or audit_record must be set")


PHASE1A_STANDARD_DEFERRED_GAPS: tuple[DeferredGapRecord, ...] = (
    DeferredGapRecord(
        capability_id="M02.CORE_STOCKS",
        business_importance="CORE",
        phase1a_scope="DEFERRED_PHASE1A",
        sub_result_status=SubResultStatus.NOT_EVALUABLE,
        reason_code="OQ_01_OPEN",
        disclosure_note="Phase 1A deferred",
    ),
    DeferredGapRecord(
        capability_id="M02.E03.LIMIT_ECOLOGY",
        business_importance="CORE",
        phase1a_scope="DEFERRED_PHASE1A",
        sub_result_status=SubResultStatus.BLOCKED,
        reason_code="BLOCKED_LIMIT_FACT_COVERAGE",
        disclosure_note="Phase 1A deferred",
    ),
    DeferredGapRecord(
        capability_id="M02.E04.RELAY",
        business_importance="CORE",
        phase1a_scope="DEFERRED_PHASE1A",
        sub_result_status=SubResultStatus.BLOCKED,
        reason_code="BLOCKED_STREAK_FACT_COVERAGE",
        disclosure_note="Phase 1A deferred",
    ),
    DeferredGapRecord(
        capability_id="M02.E05.LOSS_RATIO",
        business_importance="CORE",
        phase1a_scope="DEFERRED_PHASE1A",
        sub_result_status=SubResultStatus.BLOCKED,
        reason_code="BLOCKED_LIMIT_FACT_COVERAGE",
        disclosure_note="Phase 1A deferred",
    ),
    DeferredGapRecord(
        capability_id="M02.E08.TURNOVER",
        business_importance="CORE",
        phase1a_scope="DEFERRED_PHASE1A",
        sub_result_status=SubResultStatus.BLOCKED,
        reason_code="BLOCKED_NUMERIC_PROFILE",
        disclosure_note="Phase 1A deferred",
    ),
    DeferredGapRecord(
        capability_id="M02.PERSISTENCE",
        business_importance="CORE",
        phase1a_scope="DEFERRED_PHASE1A",
        sub_result_status=SubResultStatus.NOT_EVALUABLE,
        reason_code="OQ_01_OPEN",
        disclosure_note="Phase 1A deferred",
    ),
)
