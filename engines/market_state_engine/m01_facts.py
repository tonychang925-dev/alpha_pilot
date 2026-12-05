"""Pure M01 fact-domain calculations (no I/O and no persistence)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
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


_CENT = Decimal("0.01")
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
    if regime is None:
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
    if not regime.source_ref:
        raise ValueError("limit-regime evidence must include a source reference")
    if regime.not_applicable:
        return LimitFact(
            stock_id,
            trade_date,
            LimitStatus.NOT_APPLICABLE,
            regime.board,
            regime.ratio,
            None,
            None,
            "NO_PRICE_LIMIT_REGIME",
            regime.source_ref,
        )
    c = _finite_decimal(close)
    p = _finite_decimal(pre_close)
    if c is None or p is None:
        return LimitFact(
            stock_id,
            trade_date,
            LimitStatus.UNKNOWN,
            regime.board,
            regime.ratio,
            None,
            None,
            "INVALID_OR_MISSING_PRICE",
            regime.source_ref,
        )
    if c <= 0 or p <= 0 or regime.ratio <= 0:
        return LimitFact(
            stock_id,
            trade_date,
            LimitStatus.UNKNOWN,
            regime.board,
            regime.ratio,
            None,
            None,
            "NON_POSITIVE_PRICE_OR_RATIO",
            regime.source_ref,
        )
    up = (p * (Decimal("1") + regime.ratio)).quantize(_CENT, rounding=ROUND_HALF_UP)
    down = (p * (Decimal("1") - regime.ratio)).quantize(_CENT, rounding=ROUND_HALF_UP)
    if c > up or c < down:
        status = LimitStatus.UNKNOWN
        reason = "PRICE_OUTSIDE_EVIDENCED_LIMITS"
    elif c == up:
        status = LimitStatus.LIMIT_UP
        reason = None
    elif c == down:
        status = LimitStatus.LIMIT_DOWN
        reason = None
    else:
        status = LimitStatus.NORMAL
        reason = None
    return LimitFact(
        stock_id,
        trade_date,
        status,
        regime.board,
        regime.ratio,
        up,
        down,
        reason,
        regime.source_ref,
    )


def compute_streak(
    newest_to_oldest: Sequence[LimitStatus], *, chain_start_observed: bool
) -> StreakFact:
    if not newest_to_oldest:
        return StreakFact(None, 0, "UNKNOWN", "CURRENT_STATUS_MISSING")
    current = newest_to_oldest[0]
    if current in (LimitStatus.NORMAL, LimitStatus.LIMIT_DOWN):
        return StreakFact(0, 0, "OK", None)
    if current in (LimitStatus.UNKNOWN, LimitStatus.NOT_APPLICABLE):
        return StreakFact(None, 0, "UNKNOWN", "CURRENT_STATUS_NOT_DECIDABLE")
    count = 0
    for status in newest_to_oldest:
        if status is LimitStatus.LIMIT_UP:
            count += 1
            continue
        if status in (LimitStatus.NORMAL, LimitStatus.LIMIT_DOWN, LimitStatus.NOT_APPLICABLE):
            return StreakFact(count, count, "OK", None)
        return StreakFact(None, count, "UNKNOWN", "CHAIN_CONTAINS_UNKNOWN")
    if chain_start_observed:
        return StreakFact(count, count, "OK", None)
    return StreakFact(None, count, "PARTIAL", "HISTORY_EXHAUSTED")


def compute_breadth(
    rows: Sequence[tuple[str, Decimal | None]],
    *,
    expected_total: int,
    scope_complete: bool,
) -> BreadthFact:
    if expected_total < 0:
        raise ValueError("expected_total cannot be negative")
    seen: set[str] = set()
    advance = decline = flat = unknown = big_loss = 0
    for stock_id, raw_pct in rows:
        if stock_id in seen:
            return BreadthFact(0, 0, 0, 0, expected_total, expected_total, 0, None, None, "UNKNOWN", "CONFLICT_DUPLICATE_KEY")
        seen.add(stock_id)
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
    missing_members = max(expected_total - len(seen), 0)
    unknown += missing_members
    total = expected_total
    advance_ratio = Decimal(advance) / Decimal(known) if known else None
    coverage = Decimal(known) / Decimal(total) if total else None
    complete = scope_complete and len(seen) == expected_total
    quality = "OK" if complete and unknown == 0 else "PARTIAL"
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
    )


def compute_loss_effect(
    *, big_loss_count: int, limit_up_count: int, limit_unknown_count: int
) -> NumericFact:
    if min(big_loss_count, limit_up_count, limit_unknown_count) < 0:
        raise ValueError("counts cannot be negative")
    if limit_unknown_count:
        return NumericFact(None, "PARTIAL", "LIMIT_FACTS_INCOMPLETE")
    if limit_up_count == 0:
        return NumericFact(None, "UNKNOWN", "ZERO_DENOMINATOR")
    return NumericFact(
        Decimal(big_loss_count) / Decimal(limit_up_count), "OK", None
    )


def compute_big_bull(board: Board, pct_chg: Decimal | None) -> BigBullFact:
    threshold = _BIG_BULL_THRESHOLDS[board]
    pct = _finite_decimal(pct_chg)
    if pct is None:
        return BigBullFact(board, None, threshold, None, ">=", "UNKNOWN", "PCT_CHG_MISSING_OR_INVALID")
    # Owner confirmation is pending; Contract v0.3 directs this technical >=
    # interpretation and requires it to be flagged in the delivery report.
    return BigBullFact(board, pct, threshold, pct >= threshold, ">=", "OK")


def compute_relay(members: Sequence[RelayMember]) -> RelayFact:
    ids = [member.stock_id for member in members]
    if len(ids) != len(set(ids)):
        raise ValueError("CONFLICT_DUPLICATE_KEY")
    observed = red = big_loss = up = one_to_two = not_up_green = 0
    for member in members:
        pct = _finite_decimal(member.current_pct_chg)
        status_known = member.current_limit_status not in (
            LimitStatus.UNKNOWN,
            LimitStatus.NOT_APPLICABLE,
        )
        if pct is None or not status_known:
            continue
        observed += 1
        red += int(pct > 0)
        big_loss += int(pct <= Decimal("-5"))
        up += int(member.current_limit_status is LimitStatus.LIMIT_UP)
        one_to_two += int(member.previous_streak == 1 and member.current_streak == 2)
        not_up_green += int(
            (member.previous_streak or 0) >= 2
            and member.current_limit_status is not LimitStatus.LIMIT_UP
            and pct < 0
        )
    size = len(members)
    ratio = lambda value: Decimal(value) / Decimal(size) if size else None
    return RelayFact(
        size,
        observed,
        size - observed,
        red,
        big_loss,
        up,
        one_to_two,
        not_up_green,
        ratio(red),
        ratio(big_loss),
        ratio(up),
        "OK" if observed == size else "PARTIAL",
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
