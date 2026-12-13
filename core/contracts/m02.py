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
from core.contracts.m05 import ArtifactStatus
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

# 阶段2内部验收个股日线硬锚载体（Mira 2026-12-13 预审打回第2项：补资产
# 载体/生产面，硬锚须能从落库资产读出、禁 SQL 顶替）。归属 M02 第二 kind：
# M12 CORE_PRODUCER 字面为 M02-M11（core/contracts/m12.py CallerKind），
# M01 是只读事实层、非核心生产者，故不以 M01 落资产；M02 本就消费 M01
# read_equity_daily 全市场日线。以下 kind/schema/rule 字面为阶段2工程定形，
# 交付明文登记，不冒充 Owner/合同冻结字面（同 M06 研究 DTO 口径）。
M02_EQUITY_ANCHOR_ARTIFACT_KIND = "EQUITY_DAILY_ANCHOR_SNAPSHOT"
M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION = "M02-EQUITY-ANCHOR-DIGEST-v1"
M02_EQUITY_ANCHOR_RULE_VERSION = "M02-EQUITY-ANCHOR-v0.1"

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


@dataclass(frozen=True)
class EquityDailyAnchorSnapshot:
    """阶段2内部验收个股日线硬锚资产：一股一日、经 M01 真读口的原值快照。

    只承载调用方显式指定的一只股票一日的 ``read_equity_daily`` 真读结果
    （装配根当前只为合同 §11.1 硬锚指定 000001.SZ；本 DTO 与生产函数对
    股票代码无写死，但也不宣称全市场日线资产工程）。价格为源
    ``stock_daily_snapshot`` numeric(12,4) 原值 Decimal，不改精度；
    缺行/多行/必填字段缺失在组装层 fail-closed、不造资产，故本 DTO
    只存在 COMPLETE（无诊断）/PARTIAL（带读口诊断，如 UNKNOWN_NAME）
    两形。恒 WITHHELD，内部验收资产，不进正式消费与发布。
    """

    artifact_kind: str
    trade_date: date
    cutoff_at: datetime
    stock_id: str
    stock_name: str | None
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    pre_close: Decimal
    pct_chg: Decimal
    volume_shou: Decimal | None
    amount_yuan: Decimal | None
    source: str
    read_source: str
    read_quality: str
    read_semantics: str
    source_created_at: datetime | None
    source_updated_at: datetime | None
    contract_version: str
    rule_version: str
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    diagnostics: tuple[Diagnostic, ...]
    content_digest: str
    digest_schema_version: str = M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != M02_EQUITY_ANCHOR_ARTIFACT_KIND:
            raise ValueError(
                f"artifact_kind must be {M02_EQUITY_ANCHOR_ARTIFACT_KIND!r}")
        if self.read_semantics != "CURRENT_READ":
            raise ValueError("equity anchor read_semantics must be CURRENT_READ")
        if self.read_quality not in ("OK", "PARTIAL"):
            raise ValueError("equity anchor read_quality must be OK or PARTIAL")
        if self.contract_version != DEFAULT_RULE_VERSION:
            raise ValueError(f"equity anchor contract_version must be {DEFAULT_RULE_VERSION!r}")
        if self.rule_version != M02_EQUITY_ANCHOR_RULE_VERSION:
            raise ValueError("equity anchor rule_version mismatch")
        if self.digest_schema_version != M02_EQUITY_ANCHOR_DIGEST_SCHEMA_VERSION:
            raise ValueError("equity anchor digest_schema_version mismatch")
        if len(self.stock_id) != 9 or not self.stock_id[:6].isdigit() \
                or self.stock_id[6] != "." or self.stock_id[7:] not in ("SZ", "SH", "BJ"):
            raise ValueError(f"stock_id must be fully qualified: {self.stock_id!r}")
        for label in ("open", "high", "low", "close", "pre_close"):
            value = getattr(self, label)
            if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
                raise ValueError(f"{label} must be a positive finite Decimal")
        if not isinstance(self.pct_chg, Decimal) or not self.pct_chg.is_finite():
            raise ValueError("pct_chg must be a finite Decimal")
        for label in ("volume_shou", "amount_yuan"):
            value = getattr(self, label)
            if value is not None and (not isinstance(value, Decimal)
                                      or not value.is_finite()):
                raise ValueError(f"{label} must be a finite Decimal or None")
        if not self.source.strip() or not self.read_source.strip():
            raise ValueError("source / read_source must be non-blank")
        for label in ("cutoff_at", "source_created_at", "source_updated_at"):
            value = getattr(self, label)
            if value is not None and (value.tzinfo is None
                                      or value.utcoffset() is None):
                raise ValueError(f"{label} must be timezone-aware")
        expected_status = (ArtifactStatus.PARTIAL if self.diagnostics
                           else ArtifactStatus.COMPLETE)
        if self.artifact_status is not expected_status:
            raise ValueError(
                "equity anchor artifact_status is PARTIAL with read diagnostics, "
                "COMPLETE without")
        if self.digest_publish_eligibility is not PublishEligibility.WITHHELD \
                or self.publish_eligibility is not PublishEligibility.WITHHELD:
            raise ValueError("equity anchor is always WITHHELD; internal acceptance only")
