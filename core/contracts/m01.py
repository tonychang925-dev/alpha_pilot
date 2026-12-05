"""Frozen M01 v0.3 public contracts.

Business payloads are represented by dedicated dataclasses in the adapter module;
``ReadResult`` only carries common query metadata and diagnostics.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Generic, TypeVar


class AvailabilityStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    BLOCKED = "BLOCKED"
    UNKNOWN = "UNKNOWN"
    FAILED = "FAILED"
    PARTIAL = "PARTIAL"
    SOURCE_RETIRED = "SOURCE_RETIRED"


class ScopeKind(str, Enum):
    ALL = "ALL"
    IDS = "IDS"
    EMPTY = "EMPTY"


@dataclass(frozen=True)
class Scope:
    kind: ScopeKind
    identifiers: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.kind is ScopeKind.IDS and not self.identifiers:
            raise ValueError("IDS scope must contain at least one identifier")
        if self.kind is not ScopeKind.IDS and self.identifiers:
            raise ValueError(f"{self.kind.value} scope cannot contain identifiers")
        if len(self.identifiers) != len(set(self.identifiers)):
            raise ValueError("scope identifiers must be unique")

    @classmethod
    def all(cls) -> "Scope":
        return cls(ScopeKind.ALL)

    @classmethod
    def ids(cls, *identifiers: str) -> "Scope":
        return cls(ScopeKind.IDS, tuple(identifiers))

    @classmethod
    def empty(cls) -> "Scope":
        return cls(ScopeKind.EMPTY)


@dataclass(frozen=True)
class Diagnostic:
    code: str
    message: str
    field: str | None = None
    key: tuple[object, ...] | None = None


T = TypeVar("T")


@dataclass(frozen=True)
class ReadResult(Generic[T]):
    rows: tuple[T, ...]
    quality: str
    source: str
    scope: Scope
    requested_keys: tuple[str, ...] = ()
    returned_keys: tuple[str, ...] = ()
    diagnostics: tuple[Diagnostic, ...] = ()
    read_semantics: str = "CURRENT_READ"


@dataclass(frozen=True)
class IndicatorAvailability:
    indicator_id: str
    status: AvailabilityStatus
    reason: str | None
    definition_version: str = "M01-v0.3"


@dataclass(frozen=True)
class ProviderCapability:
    capability_id: str
    source_id: str
    fields: tuple[str, ...]
    units: tuple[tuple[str, str], ...]
    status: AvailabilityStatus
    evidence: str


# The 24 A-class rows in Contract v0.3 §2. FLOW.F10.NET is A-class as an
# explicitly retired source state; it is not a positive data capability.
A_CLASS_INDICATORS: tuple[str, ...] = (
    "CAL.OPEN",
    "CAL.PREV",
    "MEMBER.EDGE",
    "EQ.OPEN",
    "EQ.HIGH",
    "EQ.LOW",
    "EQ.CLOSE",
    "IDX.OPEN",
    "IDX.HIGH",
    "IDX.LOW",
    "IDX.CLOSE",
    "EQ.PREV_CLOSE",
    "EQ.VOLUME",
    "EQ.AMOUNT",
    "EQ.TURNOVER",
    "EQ.ADJ_FACTOR",
    "BREADTH.ADV",
    "BREADTH.DEC",
    "BREADTH.FLAT",
    "BREADTH.KNOWN_DENOM",
    "FLOW.F10.NET",
    "FLOW.TUSHARE.LARGE_NET",
    "EVENT.JIUYAN",
    "MATERIAL.JIUYAN",
)


# B/C indicators are deliberately represented only by their rejection path.
# Reasons are specific enough for callers to diagnose the missing evidence.
_BLOCKED_INDICATORS: dict[str, tuple[AvailabilityStatus, str]] = {
    "SECURITY.BOARD": (AvailabilityStatus.BLOCKED, "BLOCKED_HISTORICAL_BOARD_EVIDENCE"),
    "SECURITY.ST": (AvailabilityStatus.BLOCKED, "BLOCKED_HISTORICAL_ST_COVERAGE"),
    "SECURITY.HALT": (AvailabilityStatus.UNKNOWN, "UNKNOWN_AUTHORITATIVE_HALT_SOURCE"),
    "SECURITY.LIMIT_REGIME": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "ID.MAP": (AvailabilityStatus.BLOCKED, "BLOCKED_IDENTITY_AUTHORITY"),
    "SERIES.PROVIDER": (AvailabilityStatus.BLOCKED, "BLOCKED_SERIES_DEFINITION"),
    "SERIES.CURRENT": (AvailabilityStatus.BLOCKED, "BLOCKED_C3_SCOPE_WEIGHT_ANCHOR"),
    "SERIES.PIT": (AvailabilityStatus.BLOCKED, "UNKNOWN_KNOWN_AT"),
    "EQ.LIMIT_UP": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.LIMIT_DOWN": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.STREAK": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_AND_HALT_EVIDENCE"),
    "BREADTH.LIMIT_UP_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_FACT_COVERAGE"),
    "BREADTH.LIMIT_DOWN_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_FACT_COVERAGE"),
    "BREADTH.STREAK_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "BREADTH.MAX_STREAK": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "BREADTH.LOSS_EFFECT_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_FACT_COVERAGE"),
    "EQ.LIMIT_UP_PRICE": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.LIMIT_DOWN_PRICE": (AvailabilityStatus.BLOCKED, "BLOCKED_LIMIT_REGIME_EVIDENCE"),
    "EQ.BIG_BULL_AMPLITUDE": (AvailabilityStatus.BLOCKED, "OWNER_CONFIRMATION_PENDING_GE_COMPARISON"),
    "RELAY.FIRST_QUEUE": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "RELAY.STREAK_QUEUE": (AvailabilityStatus.BLOCKED, "BLOCKED_STREAK_FACT_COVERAGE"),
    "RELAY.RED_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.BIG_LOSS_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.UP_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.OBSERVED_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.MISSING_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.RED_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.BIG_LOSS_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.UP_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.ONE_TO_TWO_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.STREAK_RATIO": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "RELAY.NOT_UP_GREEN_COUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_RELAY_QUEUE_COVERAGE"),
    "FLOW.TRADED_AMOUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_SCOPE_COVERAGE"),
    "FLOW.RANK": (AvailabilityStatus.BLOCKED, "BLOCKED_RANK_TIE_POLICY"),
    "EVENT.JYHF": (AvailabilityStatus.UNKNOWN, "UNKNOWN_OFFICIAL_HOTSPOT_ENTRYPOINT"),
    "IDX.PREV_CLOSE": (AvailabilityStatus.BLOCKED, "BLOCKED_UPSTREAM_DEFAULT_ZERO"),
    "IDX.PCT_CHG": (AvailabilityStatus.BLOCKED, "BLOCKED_UPSTREAM_DEFAULT_ZERO"),
    "IDX.AMOUNT": (AvailabilityStatus.BLOCKED, "BLOCKED_NUMERIC_PROFILE"),
}


def indicator_availability(indicator_id: str) -> IndicatorAvailability:
    if indicator_id == "FLOW.F10.NET":
        return IndicatorAvailability(
            indicator_id,
            AvailabilityStatus.SOURCE_RETIRED,
            "SOURCE_RETIRED",
        )
    if indicator_id in A_CLASS_INDICATORS:
        return IndicatorAvailability(indicator_id, AvailabilityStatus.AVAILABLE, None)
    blocked = _BLOCKED_INDICATORS.get(indicator_id)
    if blocked is not None:
        return IndicatorAvailability(indicator_id, blocked[0], blocked[1])
    return IndicatorAvailability(
        indicator_id,
        AvailabilityStatus.BLOCKED,
        "UNSUPPORTED_INDICATOR",
    )
