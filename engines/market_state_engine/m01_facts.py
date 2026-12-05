"""Pure M01 fact-domain calculations (no I/O and no persistence)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum
from math import isfinite
from typing import Iterable, Sequence


class Board(str, Enum):
    MAIN = "MAIN"
    CHINEXT = "CHINEXT"
    STAR = "STAR"
    BSE = "BSE"


class LimitStatus(str, Enum):
    LIMIT_UP = "LIMIT_UP"
    LIMIT_DOWN = "LIMIT_DOWN"
    NORMAL = "NORMAL"
    UNKNOWN = "UNKNOWN"
    NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True)
class NumericFact:
    value: Decimal | None
    quality: str
    reason: str | None = None


@dataclass(frozen=True)
class LimitRegimeEvidence:
    board: Board
    ratio: Decimal
    source_ref: str
    not_applicable: bool = False


@dataclass(frozen=True)
class LimitFact:
    stock_id: str
    trade_date: date
    status: LimitStatus
    board: Board | None
    ratio: Decimal | None
    limit_up_price: Decimal | None
    limit_down_price: Decimal | None
    reason: str | None
    regime_source_ref: str | None


@dataclass(frozen=True)
class StreakFact:
    value: int | None
    lower_bound: int
    quality: str
    reason: str | None


@dataclass(frozen=True)
class BreadthFact:
    advance_count: int
    decline_count: int
    flat_count: int
    known_count: int
    unknown_count: int
    total_count: int
    big_loss_count: int
    advance_ratio: Decimal | None
    coverage: Decimal | None
    quality: str
    reason: str | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class BigBullFact:
    board: Board
    pct_chg: Decimal | None
    threshold_pct: Decimal
    is_big_bull: bool | None
    comparison: str
    quality: str
    reason: str | None = None


@dataclass(frozen=True)
class RelayMember:
    stock_id: str
    previous_streak: int | None
    current_pct_chg: Decimal | None
    current_limit_status: LimitStatus
    current_streak: int | None


@dataclass(frozen=True)
class RelayFact:
    queue_size: int
    observed_count: int
    missing_count: int
    red_count: int
    big_loss_count: int
    limit_up_count: int
    one_to_two_count: int
    not_up_green_count: int
    red_ratio: Decimal | None
    big_loss_ratio: Decimal | None
    limit_up_ratio: Decimal | None
    quality: str
    reason: str | None = None


_BIG_BULL_THRESHOLDS = {
    Board.MAIN: Decimal("6"),
    Board.CHINEXT: Decimal("12"),
    Board.STAR: Decimal("12"),
    Board.BSE: Decimal("18"),
}


def _finite_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    result = value if isinstance(value, Decimal) else Decimal(str(value))
    if not result.is_finite() or not isfinite(float(result)):
        return None
    return result


def classify_board(stock_id: str, *, proven_main_ids: Iterable[str] = ()) -> Board | None:
    """Classify only code-pattern boards; MAIN requires explicit evidence.

    This intentionally does not inherit ATA's old "everything else is MAIN"
    fallback.
    """

    code = stock_id.split(".", 1)[0]
    if len(code) != 6 or not code.isdigit() or "." not in stock_id:
        return None
    if code.startswith(("688", "689")):
        return Board.STAR
    if code.startswith(("300", "301")):
        return Board.CHINEXT
    if code.startswith(("4", "8", "92")):
        return Board.BSE
    return Board.MAIN if stock_id in set(proven_main_ids) else None


def compute_limit_fact(
    *,
    stock_id: str,
    trade_date: date,
    close: object,
    pre_close: object,
    regime: LimitRegimeEvidence | None,
) -> LimitFact:
    """Return only the frozen unavailable state for the unapproved B fact."""

    return LimitFact(
        stock_id,
        trade_date,
        LimitStatus.UNKNOWN,
        None,
        None,
        None,
        None,
        "BLOCKED_LIMIT_REGIME_EVIDENCE",
        None,
    )


def compute_streak(
    newest_to_oldest: Sequence[LimitStatus], *, chain_start_observed: bool
) -> StreakFact:
    return StreakFact(None, 0, "BLOCKED", "BLOCKED_LIMIT_AND_HALT_EVIDENCE")


def compute_breadth(
    rows: Sequence[tuple[str, Decimal | None]],
    *,
    legal_scope_members: Sequence[str],
    scope_complete: bool,
) -> BreadthFact:
    member_counts: dict[str, int] = {}
    for stock_id in legal_scope_members:
        member_counts[stock_id] = member_counts.get(stock_id, 0) + 1
    legal_members = set(member_counts)
    diagnostics = [
        f"CONFLICT_DUPLICATE_SCOPE_MEMBER:{stock_id}"
        for stock_id, count in sorted(member_counts.items())
        if count > 1
    ]
    rows_by_id: dict[str, list[Decimal | None]] = {}
    for stock_id, raw_pct in rows:
        rows_by_id.setdefault(stock_id, []).append(raw_pct)
    diagnostics.extend(
        f"CONFLICT_DUPLICATE_KEY:{stock_id}"
        for stock_id, values in sorted(rows_by_id.items())
        if len(values) > 1
    )
    diagnostics.extend(
        f"EXTRA_SCOPE_MEMBER:{stock_id}"
        for stock_id in sorted(set(rows_by_id) - legal_members)
    )
    diagnostics.extend(
        f"MISSING_SCOPE_MEMBER:{stock_id}"
        for stock_id in sorted(legal_members - set(rows_by_id))
    )
    if not scope_complete:
        diagnostics.append("INCOMPLETE_LEGAL_SCOPE_EVIDENCE")

    advance = decline = flat = unknown = big_loss = 0
    for stock_id in sorted(legal_members):
        values = rows_by_id.get(stock_id, ())
        if len(values) != 1:
            unknown += 1
            continue
        raw_pct = values[0]
        pct = _finite_decimal(raw_pct)
        if pct is None:
            unknown += 1
            continue
        if pct > 0:
            advance += 1
        elif pct < 0:
            decline += 1
        else:
            flat += 1
        if pct <= Decimal("-5"):
            big_loss += 1
    known = advance + decline + flat
    total = len(legal_members)
    advance_ratio = Decimal(advance) / Decimal(known) if known else None
    coverage = Decimal(known) / Decimal(total) if total else None
    membership_conflict = any(
        item.startswith(("CONFLICT_", "EXTRA_")) for item in diagnostics
    )
    quality = (
        "UNKNOWN"
        if membership_conflict
        else "OK" if scope_complete and unknown == 0 else "PARTIAL"
    )
    reason = None if quality == "OK" else "INCOMPLETE_SCOPE_OR_VALUES"
    return BreadthFact(
        advance,
        decline,
        flat,
        known,
        unknown,
        total,
        big_loss,
        advance_ratio,
        coverage,
        quality,
        reason,
        tuple(diagnostics),
    )


def compute_loss_effect(
    *, big_loss_count: int, limit_up_count: int, limit_unknown_count: int
) -> NumericFact:
    if min(big_loss_count, limit_up_count, limit_unknown_count) < 0:
        raise ValueError("counts cannot be negative")
    return NumericFact(None, "BLOCKED", "BLOCKED_LIMIT_FACT_COVERAGE")


def compute_big_bull(board: Board, pct_chg: Decimal | None) -> BigBullFact:
    threshold = _BIG_BULL_THRESHOLDS[board]
    pct = _finite_decimal(pct_chg)
    return BigBullFact(
        board,
        pct,
        threshold,
        None,
        "UNAVAILABLE",
        "BLOCKED",
        "OWNER_CONFIRMATION_PENDING_GE_COMPARISON",
    )


def compute_relay(members: Sequence[RelayMember]) -> RelayFact:
    return RelayFact(
        0, 0, 0, 0, 0, 0, 0, 0, None, None, None,
        "BLOCKED",
        "BLOCKED_STREAK_FACT_COVERAGE",
    )


def tushare_large_net(
    buy_elg_yuan: object,
    buy_lg_yuan: object,
    sell_elg_yuan: object,
    sell_lg_yuan: object,
) -> NumericFact:
    values = tuple(
        _finite_decimal(value)
        for value in (buy_elg_yuan, buy_lg_yuan, sell_elg_yuan, sell_lg_yuan)
    )
    if any(value is None for value in values):
        return NumericFact(None, "UNKNOWN", "MONEYFLOW_COMPONENT_MISSING_OR_INVALID")
    buy_elg, buy_lg, sell_elg, sell_lg = values
    return NumericFact((buy_elg + buy_lg) - (sell_elg + sell_lg), "OK")


def qfq_price(
    raw_price: object, factor_on_day: object, factor_at_anchor: object
) -> NumericFact:
    price = _finite_decimal(raw_price)
    factor = _finite_decimal(factor_on_day)
    anchor = _finite_decimal(factor_at_anchor)
    if price is None or factor is None or anchor is None:
        return NumericFact(None, "UNKNOWN", "ADJUSTMENT_INPUT_MISSING_OR_INVALID")
    if factor <= 0 or anchor <= 0:
        return NumericFact(None, "UNKNOWN", "ADJUSTMENT_FACTOR_NOT_POSITIVE")
    return NumericFact(price * factor / anchor, "CURRENT_READ")
