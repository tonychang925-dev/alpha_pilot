"""Frozen M07 Contract v0.1 public contracts (Market Recognition Evaluation, RC-06).

Pure immutable dataclasses, enums, constants, invariants, and Protocol boundaries.
Zero SQL, zero database connections, zero modifications to M01/M02/M03/M04/M05,
zero fallback/mock/stub logic, zero invented thresholds, and strict Phase 1A
CURRENT_READ enforcement.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence

from core.contracts.m01 import Diagnostic, DirectorySnapshotView, ReadResult, Scope
from core.contracts.m03 import InputQuality
from core.contracts.m12 import (
    ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND,
    READONLY_EXECUTION_MODES,
    ArtifactSaveRequest,
    AssetCategory,
    AuthorityClass,
    CallerKind,
    EvidenceRef,
    ExecutionContext,
    ExecutionMode,
    M12AssetWritePort,
    M12DigestVerifierProtocol,
    OperationChannel,
    PayloadIntegrityCheckResult,
    SaveHandoverReceipt,
    SnapshotDomain,
    VerifiedCallerPrincipal,
    WritePortKind,
)
from core.contracts.m05 import (
    ArtifactStatus,
    CandidateCluster,
    DownstreamDispatchEligibility,
    FixedCandidateSet,
    IdentityClassification,
    PublishEligibility,
    SaveStatus,
)
from source_adapters.market.m01_postgres import (
    CalendarRow,
    EquityBasicRow,
    EquityDailyRow,
    MoneyflowRow as MoneyFlowRow,
    ThemeMemberRow,
)


# ---------------------------------------------------------------------------
# Version, Schema, Policy & Registered OPEN Constants (Contract §2.1 & §8.1)
# ---------------------------------------------------------------------------

CONTRACT_VERSION_DRAFT = "M07-v0.1-DRAFT"
CONTRACT_VERSION_FROZEN = "M07-v0.1"
M01_CONTRACT_VERSION_BOUND = "M01-v0.3"
M12_CONTRACT_VERSION_BOUND = "M12-v0.1"
M07_PRODUCER_MODULE = "M07"
M07_RULE_VERSION = "M07-RULES-v0.1"
M07_PARAMETER_VERSION_UNFROZEN = "M07-PARAMS-UNFROZEN-v0.1"
DIGEST_SCHEMA_VERSION = "M07-DIGEST-v2"
# 阶段2 B2 预登记绑定：一处全字面常量，装配/verifier/测试共用，禁三处拼。
# 源 CH1_PREREG_THRESHOLDS_v0.1.md SHA-256 见 spec-m07 §1.2。
M07_B2_PREREG_REF = "CH1_PREREG_THRESHOLDS_v0.1:57dfb50217e38dc682015dd8553c1f9bed2d50dca49be04088d91d65a5f3f42b"
M07_PARAMETER_VERSION_B2 = "M07-PARAMS-B2-v1+CH1_PREREG_THRESHOLDS_v0.1:57dfb50217e38dc682015dd8553c1f9bed2d50dca49be04088d91d65a5f3f42b"
THETA_COV_LO_HI_SENTINEL = "LO_HI_DUAL_SCENARIO"
# 登记（阶段2）：contract 用冻结常量 M07-v0.1 显式注入、verifier 拒 DRAFT；
# C3 语义纠偏是否连 contract 一并升版未裁，不工程自定新字面。
ARTIFACT_KIND_M07 = "MARKET_RECOGNITION_RESULT"
READ_SEMANTICS_PHASE1A = "CURRENT_READ"
BELIEF_PROXY_USAGE_MODE = "REFERENCE_DISPLAY_ONLY"
LOCAL_REP_ISOLATION_LABEL = "LOCAL_ONLY_NOT_CONCEPT_GRADE"
CROSS_ROOT_UNION_RULE = "DEDUPLICATED_STOCK_UNION_NO_SUM"
THETA_COV_STRUCTURAL_BASELINE = Decimal("1")  # 100%; never relaxed before OPEN-M07-03
WORKSHOP_REQUIRED_PERMISSION = "M07.WORKSHOP_SCOPE_EVALUATE"
WORKSHOP_CREDENTIAL_DIGEST_SCHEMA = "M07-WS-SCOPE-DIGEST-v1"

FORBIDDEN_IMPLICIT_VERSION_TOKENS: frozenset[str] = frozenset(
    {"latest", "current", "newest", "head", "default", "*"}
)

VERIFIABLE_SCOPE_CONFLICT_EVIDENCE_CODES: frozenset[str] = frozenset(
    {
        "M07_CONFLICT_MEMBER_RELATION",
        "M07_CONFLICT_DUPLICATE_KEY",
        "M07_CONFLICT_SCOPE_VERSION_CONTRADICTION",
        "M07_CONFLICT_CALENDAR_KEY",
    }
)

# Forbidden formal-write / CMD permissions on a workshop scope credential (Contract §2.2 / §3.1)
FORBIDDEN_WORKSHOP_WRITE_PERMISSION_KEYWORDS: tuple[str, ...] = (
    "cmd",
    "ap_r6",
    "ap-r6",
    "formal_write",
    "formal_state",
    "registry_write",
    "live_write",
    "scope_write",
    "rw_save",
    "m12.rw",
    "m12.cmd",
    ":write",
    ".write",
)

# Forbidden upstream payload keys/tags per AP-R5b(a)/(e), AP-R22(d) & Contract §1.2 / §3.1
FORBIDDEN_INPUT_TOKENS: frozenset[str] = frozenset(
    {
        "m06",
        "m06_logic",
        "m06_result",
        "m06_conclusion",
        "logic_level",
        "logic_state",
        "line_classification",
        "rc_02",
        "rc-02",
        "rc02",
        "rc02_gate",
        "industry_evidence_gate",
        "m08",
        "m08_adjudication",
        "m08_verdict",
        "raw[35]",
        "raw_35",
        "jiuyan_raw_35",
        "jyhf_raw_35",
    }
)

# Standard M01 B/C blocked indicators observed on Phase 1A baseline
M01_BC_BLOCKED_INDICATORS_CANONICAL: tuple[str, ...] = (
    "BREADTH.LIMIT_UP_COUNT",
    "BREADTH.MAX_STREAK",
    "BREADTH.STREAK_COUNT",
    "EQ.BIG_BULL_AMPLITUDE",
    "EQ.LIMIT_UP",
    "EQ.STREAK",
    "FLOW.RANK",
    "FLOW.TRADED_AMOUNT",
)

# Registered OPEN-M07-01..09 from Design v0.1.1 §9.2 & Contract v0.1 §8.1 (preserved verbatim)
M07_OPEN_ITEMS: tuple[tuple[str, str], ...] = (
    (
        "OPEN-M07-01",
        "Market grade criteria, core required dimension set, core vs auxiliary field boundary, three-tier composite thresholds, and core conflict arbitration rules pending Owner decision; unfrozen fails closed to NOT_EVALUABLE / UNKNOWN / WITHHELD",
    ),
    (
        "OPEN-M07-02",
        "K1-K7 numeric parameters and windows (K2 co-movement thresholds/top-performer policy, K5 W_act, K6 default benchmark/weighting/default return unit/multi-day window W_rel, K7 W_persist and persistence criteria) pending Owner decision; K6 enforces unit alignment and k=1 pairing while multi-day remains NOT_EVALUABLE",
    ),
    (
        "OPEN-M07-03",
        "Scope member market-data coverage threshold theta_cov, core partial tolerance, and authoritative halt handling pending Owner decision; structural baseline remains 100% (Decimal('1'))",
    ),
    (
        "OPEN-M07-04",
        "OQ-18 belief layer formal metric and presentation pending Owner decision; Phase 1A strictly enforces R-c9 Plan A (REFERENCE_DISPLAY_ONLY, formal_belief_metric_frozen=False, zero belief total score)",
    ),
    (
        "OPEN-M07-05",
        "OQ-19 capital participation remaining items (Tushare independent sample thresholds, additional capital sources, F10 historical alignment, M01 B-class FLOW.TRADED_AMOUNT/FLOW.RANK verification) pending Owner decision; F10 remains SOURCE_RETIRED",
    ),
    (
        "OPEN-M07-06",
        "M01 B/C market facts (EQ.LIMIT_UP, EQ.STREAK, EQ.BIG_BULL_AMPLITUDE, BREADTH.LIMIT_UP_COUNT, BREADTH.MAX_STREAK) and non-SSE calendar policy pending M01 supply and Owner decision (aligned with M03 OPEN #9)",
    ),
    (
        "OPEN-M07-07",
        "M04 official L1 directory entity backfill and computing-power nine-node cross-root exception pending M04 OPEN-M04-02 / OPEN-M04-05; L1=0 official root resolution fails closed to S4a UNRESOLVED_OR_CONFLICT (has_internal_scope_conflict=False)",
    ),
    (
        "OPEN-M07-08",
        "M07 S-leg RC-06(S) activation, producer authority type, and independent acceptance dataset pending Owner decision; Phase 1A freezes isolated slot only (NOT_ENABLED / NOT_EVALUABLE)",
    ),
    (
        "OPEN-M07-09",
        "M07 Phase 1A staging confirmation (Design §7) pending Owner decision",
    ),
)


# ---------------------------------------------------------------------------
# Unified Status & Domain Enums (Contract §2.1)
# ---------------------------------------------------------------------------


class FieldStatus(str, Enum):
    """Field-level status closed set (non-VALID numeric values must be None / NOT_COMPUTED)."""

    VALID = "VALID"
    UNKNOWN = "UNKNOWN"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    SOURCE_RETIRED = "SOURCE_RETIRED"


class ScopeSourceKind(str, Enum):
    """Three mutually exclusive authorized fixed research scope sources."""

    M05_CANDIDATE = "M05_CANDIDATE"
    M12_LIVE_EXISTING = "M12_LIVE_EXISTING"
    WORKSHOP_EXPLICIT = "WORKSHOP_EXPLICIT"


class ScopeGranularity(str, Enum):
    SINGLE_ROOT = "SINGLE_ROOT"
    AGGREGATE_CONCEPT = "AGGREGATE_CONCEPT"
    EXPLICIT_STOCK_BASKET = "EXPLICIT_STOCK_BASKET"


class ScopeCoverageState(str, Enum):
    """AP-R5b(b) mutually exclusive 4-state coverage classification (aligned with M08 v0.1.1)."""

    FULL_COVERED = "FULL_COVERED"  # S1
    LOCAL_REP_ONLY = "LOCAL_REP_ONLY"  # S2
    INSUFFICIENT_COVERAGE = "INSUFFICIENT_COVERAGE"  # S3
    UNRESOLVED_OR_CONFLICT = "UNRESOLVED_OR_CONFLICT"  # S4 (S4a unresolved ⊔ S4b conflict)


class LiveScopeReadStatus(str, Enum):
    """RS-05 LIVE_SCOPE closed 4-state read status (aligned with M12 Contract v0.1 §1.1)."""

    COMPLETE = "COMPLETE"
    UNKNOWN = "UNKNOWN"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class WorkshopCredentialVerifyStatus(str, Enum):
    """Closed verification result set for WORKSHOP_EXPLICIT credentials."""

    VALID = "VALID"
    INVALID_SIGNATURE_OR_FORMAT = "INVALID_SIGNATURE_OR_FORMAT"
    UNTRUSTED_ISSUER = "UNTRUSTED_ISSUER"
    EXPIRED_OR_NOT_YET_VALID = "EXPIRED_OR_NOT_YET_VALID"
    REVOKED = "REVOKED"
    BINDING_MISMATCH = "BINDING_MISMATCH"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    VERIFIER_UNAVAILABLE = "VERIFIER_UNAVAILABLE"


class RootResolutionStatus(str, Enum):
    RESOLVED = "RESOLVED"
    UNRESOLVED = "UNRESOLVED"
    CONFLICTED = "CONFLICTED"


class EffectiveMarketState(str, Enum):
    """Canonical downstream M08 AP-R5c 12-row matrix market state."""

    STRONG = "STRONG"
    MEDIUM = "MEDIUM"
    WEAK = "WEAK"
    UNKNOWN = "UNKNOWN"


class B2Grade(str, Enum):
    """B2 预登记档位（CH1_PREREG_THRESHOLDS_v0.1；0 只格 NONE 见 U02/原件代码）。"""

    LARGE_BOARD_EFFECT = "LARGE_BOARD_EFFECT"
    BOARD_EFFECT = "BOARD_EFFECT"
    SMALL_COHESION = "SMALL_COHESION"
    SINGLE_STOCK = "SINGLE_STOCK"
    NONE = "NONE"
    UNCLASSIFIED_N5_RANK_GT3 = "UNCLASSIFIED_N5_RANK_GT3"
    UNKNOWN = "UNKNOWN"


class B2MarketStateRaw(str, Enum):
    LARGE_BOARD_EFFECT = "LARGE_BOARD_EFFECT"
    BOARD_EFFECT = "BOARD_EFFECT"
    PARTIAL = "PARTIAL"
    SINGLE_OR_BELOW = "SINGLE_OR_BELOW"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class B2BasisResult:
    """单口径 lo/hi 双情形；n_hi=n_lo+unknown 唯一派生，不另存。"""

    n_lo: int
    unknown: int
    N_lo: int
    N_hi: int
    rank_lo: int
    rank_hi: int
    rank: int | None
    grade_lo: B2Grade
    grade_hi: B2Grade
    grade: B2Grade

    def __post_init__(self) -> None:
        for name in ("n_lo", "unknown", "N_lo", "N_hi", "rank_lo", "rank_hi"):
            v = getattr(self, name)
            if type(v) is not int or v < 0:
                raise ValueError(f"B2BasisResult.{name} must be a non-negative exact int")
        if self.N_hi < self.N_lo or self.rank_lo < 1 or self.rank_hi < 1:
            raise ValueError("B2BasisResult requires N_hi>=N_lo and ranks>=1")
        expected_rank = self.rank_lo if self.rank_lo == self.rank_hi else None
        if self.rank != expected_rank:
            raise ValueError("B2BasisResult.rank must be rank_lo when equal else None")
        if B2Grade.UNKNOWN in (self.grade_lo, self.grade_hi):
            raise ValueError("B2 scenario grades must never be UNKNOWN")
        expected_grade = self.grade_lo if self.grade_lo is self.grade_hi else B2Grade.UNKNOWN
        if self.grade is not expected_grade:
            raise ValueError("B2BasisResult.grade must fold lo/hi exactly")


@dataclass(frozen=True)
class B2MarketGradeRecord:
    root_id: str
    root_name: str
    rank_universe_ref: str  # f"{m04_pinned_version_ref}@{m04_content_digest}"
    rank_universe_root_count: int
    member_count_after_st_exclusion: int
    st_excluded_count: int
    has_market_evidence: bool
    raw: B2BasisResult
    dedup: B2BasisResult
    market_state_raw: B2MarketStateRaw
    q09_pending: bool
    local_only: bool
    isolation_label: str | None
    df07_content_hash: str
    ths_content_hash: str
    jiuyan_batch_id: str
    jiuyan_source_sha256: str
    diagnostics: tuple[Diagnostic, ...] = ()

    def __post_init__(self) -> None:
        if not self.root_id.strip() or not self.root_name.strip():
            raise ValueError("B2 record requires root_id and root_name")
        if self.rank_universe_root_count < 1:
            raise ValueError("B2 rank universe must be non-empty")
        if self.member_count_after_st_exclusion < 0 or self.st_excluded_count < 0:
            raise ValueError("B2 member counts must be non-negative")
        for name in ("has_market_evidence", "q09_pending", "local_only"):
            if type(getattr(self, name)) is not bool:
                raise ValueError(f"B2MarketGradeRecord.{name} must be exact bool")
        grades = (self.raw.grade_lo, self.raw.grade_hi, self.dedup.grade_lo, self.dedup.grade_hi)
        if self.q09_pending is not (B2Grade.UNCLASSIFIED_N5_RANK_GT3 in grades):
            raise ValueError("q09_pending must equal any-scenario UNCLASSIFIED (U02:96)")
        if not self.has_market_evidence and self.market_state_raw is not B2MarketStateRaw.UNKNOWN:
            raise ValueError("no market evidence must yield market_state_raw=UNKNOWN")
        if self.local_only:
            if self.isolation_label != LOCAL_REP_ISOLATION_LABEL:
                raise ValueError("local_only B2 must carry LOCAL_ONLY_NOT_CONCEPT_GRADE")
        elif self.isolation_label is not None:
            raise ValueError("non-local B2 isolation_label must be None")
        codes = {d.code for d in self.diagnostics}
        if (self.raw.rank is None or self.dedup.rank is None) and "M07_B2_RANK_UNDETERMINED" not in codes:
            raise ValueError("rank=None requires M07_B2_RANK_UNDETERMINED diagnostic")
        if self.q09_pending and "M07_B2_Q09_PENDING" not in codes:
            raise ValueError("q09_pending requires M07_B2_Q09_PENDING diagnostic")


class ReturnUnit(str, Enum):
    """K6 relative performance canonical return unit."""

    RATIO = "RATIO"
    PCT = "PCT"


class ReturnInterval(str, Enum):
    """K6 relative performance interval (only K1 adjacent trading day approved prior to OPEN-M07-02)."""

    K1_ADJACENT_TRADING_DAY = "K1_ADJACENT_TRADING_DAY"


class ProducerAuthorityKind(str, Enum):
    """S-leg producer authority kind closed set (Phase 1A locked to NOT_ENABLED)."""

    NOT_ENABLED = "NOT_ENABLED"
    DETERMINISTIC_RULE = "DETERMINISTIC_RULE"
    APPROVED_MODEL = "APPROVED_MODEL"
    HUMAN_AUTHORITY = "HUMAN_AUTHORITY"


class CoreEvidenceReadiness(str, Enum):
    """Stage B dimension E (5-state core evidence & threshold readiness, excluding A1 FAILED)."""

    CORE_VALID_FULL = "CORE_VALID_FULL"  # E1
    CORE_VALID_OPT_LIMITED = "CORE_VALID_OPT_LIMITED"  # E2
    CORE_BLOCKED = "CORE_BLOCKED"  # E3
    CORE_UNKNOWN = "CORE_UNKNOWN"  # E4
    CORE_NOT_EVALUABLE = "CORE_NOT_EVALUABLE"  # E5


class CoreEvidenceConsistency(str, Enum):
    """Stage B dimension C (2-state core quantitative evidence consistency)."""

    CONSISTENT = "CONSISTENT"  # C1
    CONFLICT = "CONFLICT"  # C2


# ---------------------------------------------------------------------------
# Upstream Read Port DTOs & Protocols (Contract §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M01BreadthFactView:
    """Direct pass-through of M01 m01_facts.compute_breadth deterministic output."""

    status: ArtifactStatus
    adv_count: int | None
    dec_count: int | None
    flat_count: int | None
    known_denom: int | None
    unknown_count: int | None
    total_count: int | None
    adv_ratio: Decimal | None
    big_loss_count: int | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M01LimitUpEchelonFactView:
    """M01 B/C DF-07 true limit-up and streak read-only view (BLOCKED on Phase 1A baseline)."""

    status: ArtifactStatus
    limit_up_count: int | None = None
    streak_count: int | None = None
    max_streak: int | None = None
    echelon_distribution: tuple[tuple[int, int], ...] = ()
    known_limit_denom: int | None = None
    big_bull_count: int | None = None
    big_bull_known_denom: int | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class M01RangeFlowFactView:
    """M01 B DF-08 range deduplicated traded amount and cross-section rank view (BLOCKED on baseline)."""

    traded_amount_status: FieldStatus
    traded_amount_yuan: Decimal | None = None
    rank_status: FieldStatus = FieldStatus.BLOCKED
    rank_value: int | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M07M01ReadPort(Protocol):
    """Sole authorized M01 read-only boundary for M07 (zero direct SQL/ATA, zero index B-fields, zero raw[35])."""

    def read_calendar(
        self,
        *,
        exchange: str,
        start_date: date,
        end_date: date,
        purpose: str,
    ) -> ReadResult[CalendarRow]: ...

    def read_theme_members(
        self,
        *,
        trade_date: date,
        subject_ids: Sequence[str],
        purpose: str,
    ) -> ReadResult[ThemeMemberRow]: ...

    def read_equity_daily(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
        strict_pit: bool = False,
    ) -> ReadResult[EquityDailyRow]: ...

    def read_equity_basic(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[EquityBasicRow]: ...

    def read_moneyflow(
        self,
        *,
        start_date: date,
        end_date: date,
        scope: Scope,
        purpose: str,
    ) -> ReadResult[MoneyFlowRow]: ...

    def compute_scope_breadth(
        self,
        *,
        trade_date: date,
        dedup_stock_ids: Sequence[str],
        equity_rows: Sequence[EquityDailyRow],
    ) -> M01BreadthFactView: ...

    def compute_tushare_large_net(
        self,
        *,
        row: MoneyFlowRow,
    ) -> tuple[Decimal | None, FieldStatus, str | None]: ...

    def read_limit_up_and_big_bull_facts(
        self,
        *,
        trade_date: date,
        scope: Scope,
        purpose: str,
    ) -> M01LimitUpEchelonFactView: ...

    def read_range_flow_and_rank_facts(
        self,
        *,
        trade_date: date,
        scope: Scope,
        scope_version: str,
        purpose: str,
    ) -> M01RangeFlowFactView: ...

    # 阶段2 DF-07/同花顺/韭研（DTO 真身在 source_adapters.market.m01_postgres，
    # 子任务A按 spec-m07 §3.4 生产；此处 Any 避免合同层运行时循环导入，
    # 引擎按规格字段逐项核验，不鸭子放行缺字段对象）。
    def read_df07_limit_facts(self, *, trade_date: date, purpose: str) -> Any: ...

    def read_ths_hot_reasons(
        self, *, trade_date: date, stock_codes: Sequence[str], purpose: str
    ) -> Any: ...

    def read_jiuyan_batch(
        self, *, trade_date: date, batch_id: str | None, purpose: str
    ) -> Any: ...


@dataclass(frozen=True)
class PinnedM05CandidateSetView:
    read_status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    save_status: SaveStatus | None
    pinned_version_ref: str | None
    candidate_set: FixedCandidateSet | None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class PinnedM04OfficialScopeView:
    """Aligned with M04 Contract v0.1 OfficialRootFundingScope (Layer 2); never Layer 1 Manifest or RC-02."""

    read_status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    save_status: SaveStatus | None
    pinned_version_ref: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str | None
    artifact_kind: str | None  # Must equal "OFFICIAL_ROOT_FUNDING_SCOPE"
    artifact_status: ArtifactStatus | None
    verified_root_stock_map: tuple[tuple[str, tuple[str, ...]], ...] = ()
    conflicted_root_ids: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    content_digest: str | None = None
    directory_view: DirectorySnapshotView | None = None
    root_name_map: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PinnedM03ResultView:
    """Aligned with M03 Contract v0.1.6 M03ObjectResult read-only projection."""

    read_status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    save_status: SaveStatus | None
    pinned_version_ref: str | None
    analysis_date: date | None
    cutoff_at: datetime | None
    read_semantics: str | None
    object_id: str | None
    object_type: str | None  # "EQUITY" / "MARKET_INDEX"
    exchange: str | None
    composite_status: ArtifactStatus | None
    index_period_return_status: FieldStatus = FieldStatus.NOT_APPLICABLE
    index_period_return_value: Decimal | None = None
    rs_metric_status: FieldStatus = FieldStatus.NOT_EVALUABLE
    rs_metric_value: Decimal | None = None
    volume_relative_ma_status: FieldStatus = FieldStatus.NOT_EVALUABLE
    volume_relative_ma_value: Decimal | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class LiveExistingScopeSnapshotView:
    """Aligned with M12 Contract v0.1 RS-05 SnapshotDomain.LIVE_SCOPE read-only snapshot."""

    read_status: LiveScopeReadStatus  # Closed 4 states; runtime out-of-range fails closed to A2 BLOCKED
    echoed_snapshot_version: str | None
    trade_date: date | None
    cutoff_at: datetime | None
    read_semantics: str | None
    mainline_id: str | None
    scope_version: str | None
    scope_granularity: ScopeGranularity | None
    representative_root_id: str | None
    member_root_ids: tuple[str, ...] = ()
    pinned_member_stock_ids: tuple[str, ...] | None = None
    is_verified_legal_empty: bool | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class HistoricalM07SliceView:
    """Read-only historical M07 slice strictly for K7 persistence; never substitutes day-T facts."""

    read_status: ArtifactStatus  # COMPLETE / BLOCKED / FAILED
    save_status: SaveStatus | None
    pinned_version_ref: str | None
    trade_date: date | None
    scope_id: str | None
    scope_version: str | None
    read_semantics: str | None
    k3_adv_ratio: Decimal | None = None
    k4_tushare_large_net_sum_yuan: Decimal | None = None
    k1_limit_up_count: int | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M07M12ReadPort(Protocol):
    """Explicit pinned-version and RS-05 LIVE_SCOPE read-only port (zero implicit latest queries)."""

    def read_pinned_m05_candidate_set(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM05CandidateSetView: ...

    def read_pinned_m04_official_root_scope(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM04OfficialScopeView: ...

    def read_pinned_m03_result(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> PinnedM03ResultView: ...

    def read_live_existing_scope_snapshot(
        self,
        *,
        snapshot_version: str,
        trade_date: date,
        mainline_id: str,
        purpose: str,
    ) -> LiveExistingScopeSnapshotView: ...

    def read_pinned_historical_m07_slice(
        self,
        *,
        pinned_version_ref: str,
        purpose: str,
    ) -> HistoricalM07SliceView: ...


@dataclass(frozen=True)
class VerifiedWorkshopCredentialClaims:
    """Verified claims issued by trusted authority for a WORKSHOP_EXPLICIT scope."""

    credential_id: str
    issuer_id: str
    authorized_principal_id: str
    bound_scope_id: str
    bound_scope_version: str
    bound_trade_date: date
    bound_scope_granularity: ScopeGranularity
    bound_scope_content_digest: str
    issued_at: datetime
    not_before: datetime
    expires_at: datetime
    revoked: bool
    allowed_permissions: frozenset[str]


@dataclass(frozen=True)
class WorkshopCredentialVerificationResult:
    """Verification receipt for WORKSHOP_EXPLICIT credential."""

    status: WorkshopCredentialVerifyStatus
    claims: VerifiedWorkshopCredentialClaims | None = None
    error_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M07WorkshopCredentialVerifierPort(Protocol):
    """Trusted verification port injected by controlled entry for WORKSHOP_EXPLICIT scopes."""

    def verify_workshop_scope_credential(
        self,
        *,
        credential_token: str,
        expected_principal_id: str,
        expected_scope_id: str,
        expected_scope_version: str,
        expected_trade_date: date,
        expected_scope_granularity: ScopeGranularity,
        expected_scope_content_digest: str,
        evaluation_cutoff_at: datetime,
        required_permission: str = WORKSHOP_REQUIRED_PERMISSION,
    ) -> WorkshopCredentialVerificationResult: ...


# ---------------------------------------------------------------------------
# Request, K1-K7 Evidence, Isolation, S-Leg, Core Output & Handover DTOs (§2.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TargetScopeRef:
    """Explicit authorized fixed research scope reference (3 mutually exclusive sources)."""

    scope_source_kind: ScopeSourceKind
    scope_id: str
    scope_version: str
    scope_granularity: ScopeGranularity
    representative_root_id: str | None = None
    member_root_ids: tuple[str, ...] = ()
    # Path 1 (M05_CANDIDATE)
    m05_pinned_version_ref: str | None = None
    # Path 2 (M12_LIVE_EXISTING)
    mainline_id: str | None = None
    live_snapshot_version: str | None = None
    # Path 3 (WORKSHOP_EXPLICIT)
    scope_source_credential: str | None = None
    explicit_stock_ids: tuple[str, ...] | None = None


@dataclass(frozen=True)
class MarketRecognitionRunRequest:
    """Sole public run request DTO for M07 (structurally excludes M06 / RC-02 / M08 / raw[35])."""

    trade_date: date
    cutoff_at: datetime  # Must be timezone-aware with utcoffset() is not None
    run_id: str
    purpose: str
    target_scope_ref: TargetScopeRef
    calendar_exchange: str = "SSE"
    m04_official_scope_pinned_ref: str | None = None
    m03_benchmark_pinned_ref: str | None = None
    m03_equity_pinned_refs: tuple[tuple[str, str], ...] = ()
    m12_history_m07_refs: tuple[str, ...] = ()
    requested_return_unit: ReturnUnit = ReturnUnit.RATIO
    requested_return_interval: ReturnInterval = ReturnInterval.K1_ADJACENT_TRADING_DAY
    requested_multi_day_window: int | None = None
    read_semantics: str = READ_SEMANTICS_PHASE1A
    rule_version: str = M07_RULE_VERSION
    parameter_version: str = M07_PARAMETER_VERSION_UNFROZEN
    contract_version: str = CONTRACT_VERSION_DRAFT
    persist_to_m12: bool = True
    persist_withheld: bool = False
    jiuyan_batch_id: str | None = None
    jiuyan_source_sha256: str | None = None


@dataclass(frozen=True)
class RootResolutionEntry:
    root_id: str
    resolution_status: RootResolutionStatus
    stock_count: int | None

    def __post_init__(self) -> None:
        if self.resolution_status is RootResolutionStatus.RESOLVED:
            if self.stock_count is None or self.stock_count < 0:
                raise ValueError(
                    "RESOLVED RootResolutionEntry requires non-negative integer stock_count"
                )
        else:
            if self.stock_count is not None:
                raise ValueError(
                    f"{self.resolution_status.value} RootResolutionEntry must have stock_count=None"
                )


@dataclass(frozen=True)
class ResolvedScopeSnapshot:
    """Immutable single-run scope resolution and coverage verification snapshot."""

    scope_id: str
    scope_version: str
    scope_granularity: ScopeGranularity
    representative_root_id: str | None
    member_root_ids: tuple[str, ...]
    root_resolution_statuses: tuple[RootResolutionEntry, ...]
    deduplicated_stock_ids: tuple[str, ...]
    scope_coverage_state: ScopeCoverageState
    total_dedup_stock_count: int | None
    valid_fact_stock_count: int | None
    member_coverage_ratio: str | None
    theta_cov_applied: str

    def __post_init__(self) -> None:
        if self.scope_coverage_state in (
            ScopeCoverageState.LOCAL_REP_ONLY,
            ScopeCoverageState.UNRESOLVED_OR_CONFLICT,
        ):
            if (
                self.deduplicated_stock_ids != ()
                or self.total_dedup_stock_count is not None
                or self.valid_fact_stock_count is not None
                or self.member_coverage_ratio is not None
            ):
                raise ValueError(
                    f"{self.scope_coverage_state.value} ResolvedScopeSnapshot must have empty deduplicated_stock_ids and None counts/ratio"
                )
        else:
            if (
                self.total_dedup_stock_count is None
                or self.total_dedup_stock_count <= 0
                or self.valid_fact_stock_count is None
                or self.valid_fact_stock_count < 0
            ):
                raise ValueError(
                    f"{self.scope_coverage_state.value} ResolvedScopeSnapshot requires positive total_dedup_stock_count and non-negative valid_fact_stock_count"
                )


@dataclass(frozen=True)
class TopPerformerFact:
    """Objective K2 top-performer stock evidence (never M10 leader role adjudication)."""

    stock_id: str
    pct_chg: str


@dataclass(frozen=True)
class K1LimitUpEchelonEvidence:
    status: ArtifactStatus
    limit_up_count: int | None
    streak_count: int | None
    max_streak: int | None
    echelon_distribution: tuple[tuple[int, int], ...]
    limit_up_ratio: str | None
    known_limit_denom: int | None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class K2SectorEffectEvidence:
    status: ArtifactStatus
    co_movement_strong_count: int | None
    co_movement_strong_ratio: str | None
    pct_chg_min: str | None
    pct_chg_median: str | None
    pct_chg_mean: str | None
    pct_chg_max: str | None
    big_loss_count: int | None
    big_loss_ratio: str | None
    top_performers_evidence: tuple[TopPerformerFact, ...] = ()
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class K3BreadthEvidence:
    status: ArtifactStatus
    adv_count: int | None
    dec_count: int | None
    flat_count: int | None
    known_denom: int | None
    unknown_count: int | None
    total_count: int | None
    adv_ratio: str | None
    big_loss_count: int | None
    breadth_coverage: str | None
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class K4CapitalParticipationEvidence:
    status: ArtifactStatus
    tushare_large_net_sum_yuan: str | None
    tushare_inflow_stock_ratio: str | None
    tushare_net_to_amount_ratio: str | None
    known_capital_count: int | None
    capital_missing_count: int | None
    capital_coverage_ratio: str | None
    f10_status: FieldStatus = FieldStatus.SOURCE_RETIRED
    f10_net_yuan: str | None = None
    reason_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.f10_status is not FieldStatus.SOURCE_RETIRED:
            raise ValueError("K4CapitalParticipationEvidence.f10_status must always be SOURCE_RETIRED")
        if self.f10_net_yuan is not None:
            raise ValueError("K4CapitalParticipationEvidence.f10_net_yuan must always be None")


@dataclass(frozen=True)
class K5TradingActivityEvidence:
    status: ArtifactStatus
    flow_traded_amount_status: FieldStatus
    flow_traded_amount_yuan: str | None
    cross_section_rank_status: FieldStatus
    cross_section_rank_value: int | None
    member_amount_min_yuan: str | None
    member_amount_median_yuan: str | None
    member_amount_max_yuan: str | None
    turnover_rate_pct_median: str | None
    turnover_rate_pct_mean: str | None
    turnover_rate_f_pct_median: str | None
    turnover_rate_f_pct_mean: str | None
    volume_ratio_valid_count: int | None
    volume_ratio_missing_count: int | None
    volume_ratio_mean: str | None
    m03_volume_relative_ma_status: FieldStatus
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class K6RelativePerformanceEvidence:
    status: ArtifactStatus
    return_unit: ReturnUnit | None
    return_interval: ReturnInterval | None
    scope_return_mean: str | None
    scope_return_median: str | None
    benchmark_id: str | None
    benchmark_return_m03_ref: str | None
    benchmark_return: str | None
    excess_return_mean: str | None
    excess_return_median: str | None
    multi_day_excess_status: FieldStatus
    multi_day_excess_return: str | None
    core_stocks_m03_status: FieldStatus
    reason_codes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.multi_day_excess_status is not FieldStatus.VALID and self.multi_day_excess_return is not None:
            raise ValueError(
                "multi_day_excess_return must be None when multi_day_excess_status is not VALID"
            )


@dataclass(frozen=True)
class K7RecognitionPersistenceEvidence:
    status: ArtifactStatus
    persistence_window_days: int | None
    observed_trading_days: int | None
    breadth_persist_days: int | None
    capital_persist_days: int | None
    activity_persist_days: int | None
    echelon_persist_days: int | None
    historical_slice_refs: tuple[str, ...] = ()
    reason_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class BeliefProxyReferenceView:
    """AP-R24 five market-recognition proxy references (Owner R-c9 Plan A; zero belief score)."""

    upward_breadth_ref: str
    trading_activity_ref: str
    capital_participation_ref: str
    core_stock_performance_ref: str
    persistence_ref: str
    usage_mode: str = BELIEF_PROXY_USAGE_MODE
    formal_belief_metric_frozen: bool = False

    def __post_init__(self) -> None:
        if self.usage_mode != BELIEF_PROXY_USAGE_MODE:
            raise ValueError(
                f"BeliefProxyReferenceView.usage_mode must be {BELIEF_PROXY_USAGE_MODE!r}"
            )
        if self.formal_belief_metric_frozen is not False:
            raise ValueError(
                "BeliefProxyReferenceView.formal_belief_metric_frozen must always be False in Phase 1A"
            )


@dataclass(frozen=True)
class MarketRecognitionEvidenceBundle:
    k1_limit_up_echelon: K1LimitUpEchelonEvidence
    k2_sector_effect: K2SectorEffectEvidence
    k3_breadth: K3BreadthEvidence
    k4_capital_participation: K4CapitalParticipationEvidence
    k5_trading_activity: K5TradingActivityEvidence
    k6_relative_performance: K6RelativePerformanceEvidence
    k7_recognition_persistence: K7RecognitionPersistenceEvidence
    belief_proxy_reference_view: BeliefProxyReferenceView


@dataclass(frozen=True)
class LocalRepresentativeDiagnostics:
    """Isolated local diagnostics strictly for S2: LOCAL_REP_ONLY (never concept grade)."""

    representative_root_id: str
    unresolved_non_rep_root_ids: tuple[str, ...]
    local_dedup_stock_count: int
    local_adv_ratio: str | None
    local_tushare_large_net_sum_yuan: str | None
    diagnostic_refs: tuple[str, ...]
    isolation_label: str = LOCAL_REP_ISOLATION_LABEL
    not_used_as_concept_grade: bool = True

    def __post_init__(self) -> None:
        if self.isolation_label != LOCAL_REP_ISOLATION_LABEL:
            raise ValueError(
                f"LocalRepresentativeDiagnostics.isolation_label must be {LOCAL_REP_ISOLATION_LABEL!r}"
            )
        if self.not_used_as_concept_grade is not True:
            raise ValueError(
                "LocalRepresentativeDiagnostics.not_used_as_concept_grade must be True"
            )
        if len(self.unresolved_non_rep_root_ids) < 1:
            raise ValueError(
                "LocalRepresentativeDiagnostics requires at least one unresolved non-representative root"
            )


@dataclass(frozen=True)
class SourceQualityEntry:
    source_id: str
    source_quality: str  # OK / PARTIAL / UNKNOWN / NOT_EVALUABLE / BLOCKED / FAILED / SOURCE_RETIRED


@dataclass(frozen=True)
class CredibilityDiagnostics:
    read_semantics: str
    strict_pit_claimed: bool
    calendar_exchange: str
    calendar_status: ArtifactStatus
    input_qualities: tuple[SourceQualityEntry, ...]
    missing_or_conflict_keys: tuple[str, ...]
    conflict_evidence_codes: tuple[str, ...]
    m01_bc_blocked_indicators: tuple[str, ...]
    f10_source_status: FieldStatus
    thresholds_frozen: bool
    diagnostic_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.read_semantics != READ_SEMANTICS_PHASE1A:
            raise ValueError(
                f"CredibilityDiagnostics.read_semantics must be {READ_SEMANTICS_PHASE1A!r}"
            )
        if self.strict_pit_claimed is not False:
            raise ValueError("CredibilityDiagnostics.strict_pit_claimed must be False")
        if self.f10_source_status is not FieldStatus.SOURCE_RETIRED:
            raise ValueError(
                "CredibilityDiagnostics.f10_source_status must be FieldStatus.SOURCE_RETIRED"
            )
        invalid_codes = [
            c
            for c in self.conflict_evidence_codes
            if c not in VERIFIABLE_SCOPE_CONFLICT_EVIDENCE_CODES
        ]
        if invalid_codes:
            raise ValueError(
                f"conflict_evidence_codes contains unrecognized codes: {invalid_codes!r}"
            )


@dataclass(frozen=True)
class ProducerAuthorityRef:
    authority_kind: ProducerAuthorityKind = ProducerAuthorityKind.NOT_ENABLED
    authority_id: str | None = None
    authority_version: str | None = None


@dataclass(frozen=True)
class SemanticEvaluationSlot:
    """Physically isolated S-leg RC-06(S) slot (Phase 1A NOT_ENABLED / NOT_EVALUABLE)."""

    producer_authority: ProducerAuthorityRef = ProducerAuthorityRef()
    semantic_status: ArtifactStatus = ArtifactStatus.NOT_EVALUABLE
    diagnostics: tuple[Diagnostic, ...] = ()


@dataclass(frozen=True)
class MarketRecognitionResult:
    """Sole immutable versioned M07 research artifact (Contract §2.3 & §2.4 invariants)."""

    artifact_kind: str
    trade_date: date
    cutoff_at: datetime
    contract_version: str
    rule_version: str
    parameter_version: str
    study_version: str
    read_semantics: str
    scope_source_kind: ScopeSourceKind
    scope_id: str
    scope_version: str
    representative_root_id: str | None
    member_root_ids: tuple[str, ...]
    resolved_scope: ResolvedScopeSnapshot | None
    scope_coverage_state: ScopeCoverageState | None
    has_internal_scope_conflict: bool | None
    effective_market_state: EffectiveMarketState
    artifact_status: ArtifactStatus
    digest_publish_eligibility: PublishEligibility
    publish_eligibility: PublishEligibility
    evidence_bundle_ref: str | None
    belief_proxy_reference_view_ref: str | None
    evidence_bundle: MarketRecognitionEvidenceBundle | None
    local_representative_diagnostics: LocalRepresentativeDiagnostics | None
    credibility_diagnostics: CredibilityDiagnostics
    semantic_evaluation_slot: SemanticEvaluationSlot
    upstream_pinned_refs: tuple[str, ...]
    content_digest: str
    b2_market_grade: B2MarketGradeRecord | None = None
    diagnostics: tuple[Diagnostic, ...] = ()
    digest_schema_version: str = DIGEST_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.artifact_kind != ARTIFACT_KIND_M07:
            raise ValueError(
                f"MarketRecognitionResult.artifact_kind must be {ARTIFACT_KIND_M07!r}"
            )
        # Invariant 1: CURRENT_READ & anti-PIT spoofing
        if self.read_semantics != READ_SEMANTICS_PHASE1A:
            raise ValueError(
                f"MarketRecognitionResult.read_semantics must be {READ_SEMANTICS_PHASE1A!r}"
            )
        # Invariant 6: digest_publish_eligibility vs publish_eligibility
        if self.digest_publish_eligibility is PublishEligibility.NOT_PUBLISHED:
            raise ValueError("digest_publish_eligibility must never be NOT_PUBLISHED")
        if (
            self.publish_eligibility is not PublishEligibility.NOT_PUBLISHED
            and self.publish_eligibility is not self.digest_publish_eligibility
        ):
            raise ValueError(
                "publish_eligibility must equal digest_publish_eligibility unless overwritten to NOT_PUBLISHED"
            )

        # Invariant 3: Stage A vs Stage B & coverage-unknown vs internal-conflict separation
        if self.scope_coverage_state is None:
            if self.has_internal_scope_conflict is not None:
                raise ValueError(
                    "Stage A2/A3 result (scope_coverage_state=None) must have has_internal_scope_conflict=None"
                )
            if self.resolved_scope is not None:
                raise ValueError(
                    "Stage A2/A3 result (scope_coverage_state=None) must have resolved_scope=None"
                )
        else:
            if not isinstance(self.has_internal_scope_conflict, bool):
                raise ValueError(
                    "Stage B result must have exact bool has_internal_scope_conflict"
                )
            if self.resolved_scope is None:
                raise ValueError("Stage B result requires non-None resolved_scope")
            if self.resolved_scope.scope_coverage_state is not self.scope_coverage_state:
                raise ValueError(
                    "resolved_scope.scope_coverage_state must match scope_coverage_state"
                )
            if self.scope_coverage_state in (
                ScopeCoverageState.FULL_COVERED,
                ScopeCoverageState.LOCAL_REP_ONLY,
                ScopeCoverageState.INSUFFICIENT_COVERAGE,
            ):
                if self.has_internal_scope_conflict is not False:
                    raise ValueError(
                        f"{self.scope_coverage_state.value} must have has_internal_scope_conflict=False"
                    )
                if self.credibility_diagnostics.conflict_evidence_codes != ():
                    raise ValueError(
                        f"{self.scope_coverage_state.value} must have empty conflict_evidence_codes"
                    )
            else:
                has_evidence = len(self.credibility_diagnostics.conflict_evidence_codes) >= 1
                if self.has_internal_scope_conflict is not has_evidence:
                    raise ValueError(
                        "S4 UNRESOLVED_OR_CONFLICT requires has_internal_scope_conflict == (len(conflict_evidence_codes) >= 1)"
                    )

        # Invariant 3: Positive grade hard conditions
        if self.effective_market_state in (
            EffectiveMarketState.STRONG,
            EffectiveMarketState.MEDIUM,
            EffectiveMarketState.WEAK,
        ):
            if (
                self.scope_coverage_state is not ScopeCoverageState.FULL_COVERED
                or self.has_internal_scope_conflict is not False
                or self.credibility_diagnostics.conflict_evidence_codes != ()
                or self.artifact_status not in (ArtifactStatus.COMPLETE, ArtifactStatus.PARTIAL)
                or self.digest_publish_eligibility
                not in (
                    PublishEligibility.PUBLISHABLE,
                    PublishEligibility.PUBLISHABLE_WITH_LIMITS,
                )
                or self.credibility_diagnostics.thresholds_frozen is not True
            ):
                raise ValueError(
                    "Positive effective_market_state requires FULL_COVERED, no conflict, COMPLETE/PARTIAL, PUBLISHABLE(_WITH_LIMITS), and thresholds_frozen=True"
                )

        # Invariant 4: AP-R5b(b) anti-local-impersonation isolation
        if self.local_representative_diagnostics is not None:
            if self.scope_coverage_state is not ScopeCoverageState.LOCAL_REP_ONLY:
                raise ValueError(
                    "local_representative_diagnostics may only be non-None when scope_coverage_state is LOCAL_REP_ONLY"
                )
            if self.effective_market_state is not EffectiveMarketState.UNKNOWN:
                raise ValueError(
                    "LOCAL_REP_ONLY with local_representative_diagnostics must have effective_market_state=UNKNOWN"
                )
            if self.artifact_status not in (
                ArtifactStatus.UNKNOWN,
                ArtifactStatus.BLOCKED,
                ArtifactStatus.FAILED,
            ):
                raise ValueError(
                    "LOCAL_REP_ONLY result must have artifact_status in {UNKNOWN, BLOCKED, FAILED}"
                )
            if self.resolved_scope is None or self.resolved_scope.deduplicated_stock_ids != ():
                raise ValueError(
                    "LOCAL_REP_ONLY must have empty concept deduplicated_stock_ids"
                )

        # 阶段2 B2 不变式：代表根绑定、多根封顶、单根正向映射
        if self.b2_market_grade is not None:
            b2 = self.b2_market_grade
            if b2.root_id != self.representative_root_id:
                raise ValueError("b2_market_grade.root_id must equal representative_root_id")
            if len(set(self.member_root_ids)) >= 2:
                if self.effective_market_state is not EffectiveMarketState.UNKNOWN:
                    raise ValueError("multi-root effective_market_state must be UNKNOWN (aggregate not authorized)")
                if not b2.local_only:
                    raise ValueError("multi-root representative B2 must be local_only")
            if (
                self.effective_market_state in (EffectiveMarketState.STRONG, EffectiveMarketState.MEDIUM, EffectiveMarketState.WEAK)
            ):
                mapping = {
                    B2MarketStateRaw.LARGE_BOARD_EFFECT: EffectiveMarketState.STRONG,
                    B2MarketStateRaw.BOARD_EFFECT: EffectiveMarketState.STRONG,
                    B2MarketStateRaw.PARTIAL: EffectiveMarketState.MEDIUM,
                    B2MarketStateRaw.SINGLE_OR_BELOW: EffectiveMarketState.WEAK,
                }
                if b2.local_only or not b2.has_market_evidence or mapping.get(b2.market_state_raw) is not self.effective_market_state:
                    raise ValueError("positive effective state must equal single-root B2 mapping")


@dataclass(frozen=True)
class M07HandoverReceipt:
    """100% isomorphic with M12 SaveHandoverReceipt."""

    save_status: SaveStatus
    pinned_version_ref: str | None
    echoed_content_digest: str | None
    idempotent_reused: bool = False
    error_code: str | None = None
    diagnostics: tuple[Diagnostic, ...] = ()


class M07M12HandoverPort(Protocol):
    """Append-only core research write port (RW): zero delete/revoke/overwrite/formal-ledger writes."""

    def save_market_recognition_result(
        self,
        result: MarketRecognitionResult,
        *,
        m12_context: object,
        run_id: str,
        cutoff_at: datetime,
    ) -> M07HandoverReceipt: ...


@dataclass(frozen=True)
class MarketRecognitionRunOutput:
    """External execution envelope returned by M07."""

    result: MarketRecognitionResult | None
    job_status: ArtifactStatus
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    pinned_version_ref: str | None
    handover_diagnostics: tuple[Diagnostic, ...] = ()


# ---------------------------------------------------------------------------
# Downstream M08 Read-Only Projection DTO (Contract §6.2 & M08 Contract v0.1.1 §2.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M07MarketResultView:
    """Exact 19-field lossless projection aligned with M08 Contract v0.1.1 §2.2 (zero default backfill)."""

    pinned_version_ref: str | None
    save_status: SaveStatus
    publish_eligibility: PublishEligibility
    artifact_status: ArtifactStatus
    trade_date: date
    cutoff_at: datetime
    read_semantics: str
    scope_source_kind: str
    scope_version: str | None
    representative_root_id: str | None
    member_root_ids: tuple[str, ...]
    scope_coverage_state: ScopeCoverageState | None
    effective_market_state: EffectiveMarketState
    has_internal_scope_conflict: bool | None
    credibility_diagnostic_refs: tuple[str, ...] = ()
    evidence_bundle_ref: str | None = None
    belief_proxy_reference_view_ref: str | None = None
    local_representative_diagnostic_refs: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()


# ---------------------------------------------------------------------------
# Pure Offline Input Bundle DTO (zero mocks/stubs/fakes in unit tests)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class M07PureInputBundle:
    """Immutable typed input bundle for pure offline deterministic M07 evaluation."""

    # Forbidden-input interception probe (Contract §3.1(1) / AP-R5b(a)/(e) / AP-R22(d))
    forbidden_input_markers: tuple[str, ...] = ()
    # Controlled caller identity & workshop credential verification result
    verified_caller_principal_id: str | None = None
    workshop_verifier_available: bool = True
    workshop_credential_result: WorkshopCredentialVerificationResult | None = None
    workshop_credential_exception: str | None = None
    # Upstream pinned M05 / M12 LIVE_SCOPE / M04 OfficialRootFundingScope
    m05_candidate_set_view: PinnedM05CandidateSetView | None = None
    m05_read_exception: str | None = None
    live_scope_snapshot_view: Any = None  # Accepts LiveExistingScopeSnapshotView or out-of-range runtime probe
    live_scope_read_exception: str | None = None
    m04_official_scope_view: PinnedM04OfficialScopeView | None = None
    m04_read_exception: str | None = None
    # M01 calendar & market/capital facts
    calendar_result: ReadResult[CalendarRow] | None = None
    calendar_read_exception: str | None = None
    equity_daily_result: ReadResult[EquityDailyRow] | None = None
    equity_daily_read_exception: str | None = None
    equity_basic_result: ReadResult[EquityBasicRow] | None = None
    equity_basic_read_exception: str | None = None
    moneyflow_result: ReadResult[MoneyFlowRow] | None = None
    moneyflow_read_exception: str | None = None
    limit_up_fact_view: M01LimitUpEchelonFactView | None = None
    limit_up_read_exception: str | None = None
    range_flow_fact_view: M01RangeFlowFactView | None = None
    range_flow_read_exception: str | None = None
    # Optional local-representative isolated facts (used only when S2: LOCAL_REP_ONLY)
    local_rep_equity_daily_result: ReadResult[EquityDailyRow] | None = None
    local_rep_moneyflow_result: ReadResult[MoneyFlowRow] | None = None
    # Optional pinned M03 benchmark & equity technical results
    m03_benchmark_view: PinnedM03ResultView | None = None
    m03_benchmark_read_exception: str | None = None
    m03_equity_views: tuple[tuple[str, PinnedM03ResultView], ...] = ()
    m03_equity_read_exception: str | None = None
    # Optional pinned historical M07 slices for K7
    historical_m07_views: tuple[HistoricalM07SliceView, ...] = ()
    historical_m07_read_exception: str | None = None
    # Optional scope version contradiction or member relation conflict flags from upstream
    explicit_conflict_evidence_codes: tuple[str, ...] = ()
    # M12 controlled context & handover receipt for pure handover testing
    m12_context: ExecutionContext | None = None
    handover_receipt: M07HandoverReceipt | None = None
    handover_exception: str | None = None
    # S-leg injection strictly for pure orthogonality testing (Phase 1A default NOT_ENABLED / NOT_EVALUABLE)
    semantic_evaluation_slot: SemanticEvaluationSlot | None = None
    # 阶段2 B2 类型化输入（真实 DTO 对象；零端口替身）
    df07_snapshot: Any = None
    df07_read_exception: str | None = None
    ths_snapshot: Any = None
    ths_read_exception: str | None = None
    jiuyan_batch_result: Any = None
    jiuyan_read_exception: str | None = None


__all__ = [
    "ALLOWED_WRITE_PORTS_UPPER_BOUND_BY_CALLER_KIND",
    "ARTIFACT_KIND_M07",
    "ArtifactSaveRequest",
    "ArtifactStatus",
    "AssetCategory",
    "AuthorityClass",
    "B2BasisResult",
    "B2Grade",
    "B2MarketGradeRecord",
    "B2MarketStateRaw",
    "BELIEF_PROXY_USAGE_MODE",
    "BeliefProxyReferenceView",
    "CONTRACT_VERSION_DRAFT",
    "CONTRACT_VERSION_FROZEN",
    "CROSS_ROOT_UNION_RULE",
    "CalendarRow",
    "CallerKind",
    "CandidateCluster",
    "CoreEvidenceConsistency",
    "CoreEvidenceReadiness",
    "CredibilityDiagnostics",
    "DIGEST_SCHEMA_VERSION",
    "Diagnostic",
    "DownstreamDispatchEligibility",
    "EffectiveMarketState",
    "EquityBasicRow",
    "EquityDailyRow",
    "EvidenceRef",
    "ExecutionContext",
    "ExecutionMode",
    "FORBIDDEN_IMPLICIT_VERSION_TOKENS",
    "FORBIDDEN_INPUT_TOKENS",
    "FORBIDDEN_WORKSHOP_WRITE_PERMISSION_KEYWORDS",
    "FieldStatus",
    "FixedCandidateSet",
    "HistoricalM07SliceView",
    "IdentityClassification",
    "InputQuality",
    "K1LimitUpEchelonEvidence",
    "K2SectorEffectEvidence",
    "K3BreadthEvidence",
    "K4CapitalParticipationEvidence",
    "K5TradingActivityEvidence",
    "K6RelativePerformanceEvidence",
    "K7RecognitionPersistenceEvidence",
    "LOCAL_REP_ISOLATION_LABEL",
    "LiveExistingScopeSnapshotView",
    "LiveScopeReadStatus",
    "LocalRepresentativeDiagnostics",
    "M01BreadthFactView",
    "M01LimitUpEchelonFactView",
    "M01RangeFlowFactView",
    "M01_BC_BLOCKED_INDICATORS_CANONICAL",
    "M01_CONTRACT_VERSION_BOUND",
    "M07HandoverReceipt",
    "M07M01ReadPort",
    "M07M12HandoverPort",
    "M07M12ReadPort",
    "M07MarketResultView",
    "M07PureInputBundle",
    "M07WorkshopCredentialVerifierPort",
    "M07_B2_PREREG_REF",
    "M07_OPEN_ITEMS",
    "M07_PARAMETER_VERSION_B2",
    "M07_PARAMETER_VERSION_UNFROZEN",
    "M07_PRODUCER_MODULE",
    "M07_RULE_VERSION",
    "M12AssetWritePort",
    "M12DigestVerifierProtocol",
    "M12_CONTRACT_VERSION_BOUND",
    "MarketRecognitionEvidenceBundle",
    "MarketRecognitionResult",
    "MarketRecognitionRunOutput",
    "MarketRecognitionRunRequest",
    "MoneyFlowRow",
    "OperationChannel",
    "PayloadIntegrityCheckResult",
    "PinnedM03ResultView",
    "PinnedM04OfficialScopeView",
    "PinnedM05CandidateSetView",
    "ProducerAuthorityKind",
    "ProducerAuthorityRef",
    "PublishEligibility",
    "READONLY_EXECUTION_MODES",
    "READ_SEMANTICS_PHASE1A",
    "ReadResult",
    "ResolvedScopeSnapshot",
    "ReturnInterval",
    "ReturnUnit",
    "RootResolutionEntry",
    "RootResolutionStatus",
    "SaveHandoverReceipt",
    "SaveStatus",
    "Scope",
    "ScopeCoverageState",
    "ScopeGranularity",
    "ScopeSourceKind",
    "SemanticEvaluationSlot",
    "SnapshotDomain",
    "SourceQualityEntry",
    "THETA_COV_LO_HI_SENTINEL",
    "THETA_COV_STRUCTURAL_BASELINE",
    "TargetScopeRef",
    "ThemeMemberRow",
    "TopPerformerFact",
    "VERIFIABLE_SCOPE_CONFLICT_EVIDENCE_CODES",
    "VerifiedCallerPrincipal",
    "VerifiedWorkshopCredentialClaims",
    "WORKSHOP_CREDENTIAL_DIGEST_SCHEMA",
    "WORKSHOP_REQUIRED_PERMISSION",
    "WorkshopCredentialVerificationResult",
    "WorkshopCredentialVerifyStatus",
    "WritePortKind",
]
