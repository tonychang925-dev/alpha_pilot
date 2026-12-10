"""Frozen M03 Contract v0.1.6 public contracts (K-line technical pattern analysis, RC-03).

Pure immutable dataclasses, enums, constants, and Protocol boundaries.
Zero SQL, zero database connections, zero M01/M02 modifications, and zero M12 internal schemas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Generic, Protocol, TypeVar

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from source_adapters.market.m01_postgres import (
    AdjustmentFactorRow,
    CalendarRow,
    EquityBasicRow,
    EquityDailyRow,
    IndexDailyRow,
)

# Contract and schema version identifiers (Contract §1.1 & §4.3)
DEFAULT_CONTRACT_VERSION = "M03-v0.1.6"
DRAFT_CONTRACT_VERSION = "M03-v0.1.6-DRAFT"
M01_CONTRACT_VERSION = "M01-v0.3"
DIGEST_SCHEMA_VERSION = "M03-DIGEST-v1"
DEFAULT_PARAMETER_VERSION = "M03-PARAMS-PROPOSED-v0.1"

# Capability identifiers (Contract §1.2)
CAPABILITY_RC03_1 = "M03.RC03_1.MA_TREND"
CAPABILITY_RC03_2 = "M03.RC03_2.VOLUME_PRICE"
CAPABILITY_RC03_1_E01_MA20_CANDIDATE = "M03.RC03_1.E01_MA20_CANDIDATE"
CAPABILITY_RC03_3 = "M03.RC03_3.PLATFORM_SUPPORT"
CAPABILITY_RC03_4 = "M03.RC03_4.BREAKOUT_CONFIRMATION"
CAPABILITY_RC03_5 = "M03.RC03_5.WEEKLY_SWING"

REQUIRED_CORE_CAPABILITY_IDS: frozenset[str] = frozenset(
    {
        CAPABILITY_RC03_1,
        CAPABILITY_RC03_2,
    }
)

REQUIRED_DEFERRED_CAPABILITY_IDS: frozenset[str] = frozenset(
    {
        CAPABILITY_RC03_3,
        CAPABILITY_RC03_4,
    }
)

# Input source capability identifiers (Contract §2.2 & §4.1)
INPUT_CAP_CALENDAR = "M03.INPUT.CALENDAR"
INPUT_CAP_EQUITY_DAILY = "M03.INPUT.EQUITY_DAILY"
INPUT_CAP_EQUITY_ADJ_FACTOR = "M03.INPUT.EQUITY_ADJ_FACTOR"
INPUT_CAP_EQUITY_BASIC = "M03.INPUT.EQUITY_BASIC"
INPUT_CAP_INDEX_DAILY = "M03.INPUT.INDEX_DAILY"

ALLOWED_INPUT_SNAPSHOT_CAPABILITY_IDS: frozenset[str] = frozenset(
    {
        INPUT_CAP_CALENDAR,
        INPUT_CAP_EQUITY_DAILY,
        INPUT_CAP_EQUITY_ADJ_FACTOR,
        INPUT_CAP_EQUITY_BASIC,
        INPUT_CAP_INDEX_DAILY,
    }
)

# Contract §1.3(3) & §7.2 OPEN-M03-IDX-ID:
# ID.MAP is currently BLOCKED in M01; only evidenced SSE baseline 1:000001
# (market='1', index_code='000001') is approved for Phase 1A admission.
APPROVED_SSE_INDEX_IDENTITIES: frozenset[tuple[str, str, str]] = frozenset(
    {
        ("1:000001", "1", "000001"),
    }
)

PROPOSED_MA_PERIODS: tuple[int, ...] = (5, 10, 20, 30, 60, 120)


class InputQuality(str, Enum):
    OK = "OK"
    PARTIAL = "PARTIAL"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class FieldStatus(str, Enum):
    VALID = "VALID"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class SubResultStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class CompositeStatus(str, Enum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    UNKNOWN = "UNKNOWN"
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


class ResultUsage(str, Enum):
    VALID_RESEARCH = "VALID_RESEARCH"
    AUDIT_RECORD_ONLY = "AUDIT_RECORD_ONLY"


class ObjectType(str, Enum):
    EQUITY = "EQUITY"
    MARKET_INDEX = "MARKET_INDEX"
    THEME_INDEX = "THEME_INDEX"


class GateCategory(str, Enum):
    CORE_REQUIRED = "CORE_REQUIRED"
    NON_CORE = "NON_CORE"
    DEFERRED = "DEFERRED"
    OUT_OF_PHASE1A = "OUT_OF_PHASE1A"


@dataclass(frozen=True)
class M03ParameterSet:
    """Contract §2.5 parameter set.

    All TBD-03..TBD-10 items remain None/unfrozen until Owner approval;
    no unapproved thresholds or formulas may be invented.
    """

    parameter_version: str = DEFAULT_PARAMETER_VERSION
    ma_periods: tuple[int, ...] = PROPOSED_MA_PERIODS
    moving_average_method: str = "SMA"
    slope_window: int | None = None
    slope_formula_and_thresholds: object | None = None
    rs_method: str | None = None
    rs_benchmark: str | None = None
    rs_window: int | None = None
    ma20_position_tolerance: Decimal | None = None
    price_volume_method: str | None = None
    volume_ma_window: int | None = None
    high_volume_multiplier: Decimal | None = None
    semantic_tier_thresholds: object | None = None


@dataclass(frozen=True)
class M03TargetSpec:
    object_id: str
    object_type: ObjectType
    exchange: str
    price_basis_requested: str | None = None


@dataclass(frozen=True)
class M03AnalysisRequest:
    """Contract §5.2 analysis request.

    DEV-M03-02: window_start has no invented lookback default; omitting it
    (None) fails closed in C1 request validation.
    """

    analysis_date: date
    cutoff_at: datetime
    targets: tuple[M03TargetSpec, ...]
    purpose: str
    run_id: str
    window_start: date | None = None
    strict_pit: bool = False
    parameter_set: M03ParameterSet = M03ParameterSet()
    input_snapshot_refs: tuple[tuple[str, str], ...] = ()
    contract_version: str = DEFAULT_CONTRACT_VERSION


class M03M01ReadPort(Protocol):
    """Upstream read-only port matching alpha_pilot @ 19dea10 PostgresM01Adapter."""

    def read_calendar(
        self,
        *,
        exchange: str,
        start_date: date,
        end_date: date,
        purpose: str,
    ) -> ReadResult[CalendarRow]: ...

    def read_equity_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        strict_pit: bool = False,
    ) -> ReadResult[EquityDailyRow]: ...

    def read_adjustment_factor(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        strict_pit: bool = False,
    ) -> ReadResult[AdjustmentFactorRow]: ...

    def read_equity_basic(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[EquityBasicRow]: ...

    def read_index_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[IndexDailyRow]: ...


@dataclass(frozen=True)
class M03ObjectInputBundle:
    """Typed pure input bundle for a single target object (zero mocks/stubs)."""

    target: M03TargetSpec
    calendar_result: ReadResult[CalendarRow] | None = None
    equity_daily_result: ReadResult[EquityDailyRow] | None = None
    adj_factor_result: ReadResult[AdjustmentFactorRow] | None = None
    equity_basic_result: ReadResult[EquityBasicRow] | None = None
    index_daily_result: ReadResult[IndexDailyRow] | None = None


T = TypeVar("T")


@dataclass(frozen=True)
class MetricValue(Generic[T]):
    value: T | None
    status: FieldStatus
    reason: str | None = None
    unit: str | None = None


@dataclass(frozen=True)
class SemanticAssessment:
    status: FieldStatus
    summary_tags: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class ObjectWindowCheck:
    object_id: str
    metric_name: str
    required_window: int
    observed_trading_days: int
    satisfied: bool


@dataclass(frozen=True)
class CompletenessEvidence:
    capability_id: str
    expected_members: tuple[str, ...]
    expected_keys: tuple[str, ...]
    expected_key_count: int
    unique_returned_keys: tuple[str, ...]
    missing_keys: tuple[str, ...]
    duplicate_keys: tuple[str, ...]
    extra_keys: tuple[str, ...]
    source_quality: InputQuality
    window_checks: tuple[ObjectWindowCheck, ...] = ()


@dataclass(frozen=True)
class RC031FactualMetrics:
    close_value: MetricValue[Decimal]
    ma_values: tuple[tuple[int, MetricValue[Decimal]], ...]
    rc5_below_ma10: MetricValue[bool]
    index_period_return: MetricValue[Decimal]
    slope_metric: MetricValue[Decimal]
    rs_metric: MetricValue[Decimal]


@dataclass(frozen=True)
class RC031MaTrendSubResult:
    status: SubResultStatus
    input_quality: InputQuality
    price_basis: str
    completeness_evidences: tuple[CompletenessEvidence, ...]
    factual_metrics: RC031FactualMetrics
    semantic_assessment: SemanticAssessment
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class RC032FactualMetrics:
    volume_value: MetricValue[Decimal]
    amount_yuan: MetricValue[Decimal]
    turnover_rate_pct: MetricValue[Decimal]
    turnover_rate_f_pct: MetricValue[Decimal]
    volume_ratio: MetricValue[Decimal]
    volume_relative_ma: MetricValue[Decimal]
    high_volume_bar: MetricValue[bool]


@dataclass(frozen=True)
class RC032VolumePriceSubResult:
    status: SubResultStatus
    input_quality: InputQuality
    volume_unit: str
    turnover_applicability: str
    completeness_evidences: tuple[CompletenessEvidence, ...]
    factual_metrics: RC032FactualMetrics
    semantic_assessment: SemanticAssessment
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class CapabilityStatusEntry:
    capability_id: str
    gate_category: GateCategory
    status: SubResultStatus
    reason_code: str | None = None


@dataclass(frozen=True)
class DeferredGapRecord:
    capability_id: str
    gate_category: GateCategory
    sub_result_status: SubResultStatus
    reason_code: str
    disclosure_note: str


@dataclass(frozen=True)
class SynthesisDecision:
    composite_status: CompositeStatus
    publish_eligibility: PublishEligibility
    result_usage: ResultUsage
    core_aggregate: SubResultStatus
    non_core_aggregate: SubResultStatus
    all_core_unavailable: bool
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M03InputSourceProvenance:
    capability_id: str
    source: str
    source_versions: tuple[str, ...]
    pit_semantics: str
    input_quality: InputQuality
    row_count: int
    available_at_min: datetime | None
    available_at_max: datetime | None
    input_snapshot_ref: str | None
    provenance_limitation: str | None = None


@dataclass(frozen=True)
class M03ProvenanceRecord:
    m01_contract_version: str
    read_semantics: str
    strict_pit: bool
    input_sources: tuple[M03InputSourceProvenance, ...]


@dataclass(frozen=True)
class M03ObjectResult:
    analysis_date: date
    cutoff_at: datetime
    object_id: str
    object_type: ObjectType
    exchange: str
    price_basis: str
    contract_version: str
    parameter_version: str
    content_digest: str
    composite_status: CompositeStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    result_usage: ResultUsage
    rc03_1: RC031MaTrendSubResult
    rc03_2: RC032VolumePriceSubResult
    deferred_gaps: tuple[DeferredGapRecord, ...]
    provenance: M03ProvenanceRecord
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
class M03FrameworkAuditRecord:
    analysis_date: date | None
    cutoff_at_raw: str | None
    object_id: str | None
    object_type: ObjectType | None
    exchange: str | None
    run_id: str
    contract_version: str
    composite_status: CompositeStatus
    publish_eligibility: PublishEligibility
    result_usage: ResultUsage
    failure_code: str
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class HandoverReceipt:
    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    error_code: str | None = None


class M03M12HandoverPort(Protocol):
    def save_object_result(
        self,
        result: M03ObjectResult,
        *,
        run_id: str,
        cutoff_at: datetime,
    ) -> HandoverReceipt: ...


@dataclass(frozen=True)
class M03ObjectRunOutput:
    object_id: str
    result: M03ObjectResult | None
    audit_record: M03FrameworkAuditRecord | None
    save_status: SaveStatus
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if (self.result is None) == (self.audit_record is None):
            raise ValueError("exactly one of result or audit_record must be set")


@dataclass(frozen=True)
class M03BatchRunOutput:
    run_id: str
    results: tuple[M03ObjectRunOutput, ...]


PHASE1A_STANDARD_DEFERRED_GAPS: tuple[DeferredGapRecord, ...] = (
    DeferredGapRecord(
        capability_id=CAPABILITY_RC03_3,
        gate_category=GateCategory.DEFERRED,
        sub_result_status=SubResultStatus.NOT_EVALUABLE,
        reason_code="M03_PHASE1A_DEFERRED_RC03_3",
        disclosure_note="Phase 1A deferred; support/resistance validity criteria TBD",
    ),
    DeferredGapRecord(
        capability_id=CAPABILITY_RC03_4,
        gate_category=GateCategory.DEFERRED,
        sub_result_status=SubResultStatus.NOT_EVALUABLE,
        reason_code="M03_PHASE1A_DEFERRED_RC03_4",
        disclosure_note="Phase 1A deferred; breakout/pullback/breakdown thresholds TBD",
    ),
)
