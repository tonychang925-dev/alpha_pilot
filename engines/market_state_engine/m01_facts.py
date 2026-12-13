"""Pure M01 fact-domain calculations (no I/O and no persistence)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from math import isfinite
from typing import Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo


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


# ---------------------------------------------------------------------------
# DF-07 per-stock limit facts (stage 2, B8/B9).  Rules transcribed from:
#   /Users/admin/Documents/ai-theme-knowledge/project-control/pan-hou-fu-pan/
#     scripts/ch3_base/ch3_base.py (lu_status)
#     SHA-256 18ec1ec1872280faf74550d153dea595f2c4416d35d5e302e5d179c540ccf852
#   /Users/admin/Documents/ai-theme-knowledge/project-control/pan-hou-fu-pan/
#     scripts/market_feedback/market_feedback_calc.py L42-183
#     (KB origin/main 654a66a72e7e443323fbc624938c8c146c7c15d3)
#     SHA-256 0ab901c3e1db1a49bb3d934eddcd244907775aada01784d3a91a8fe1dac6e231
# No runtime cross-repo import.  The one ruled deviation: board identity is
# NOT the scripts' "else = MAIN" -- classify_board above only recognises
# code-pattern boards and MAIN needs explicit proven_main_ids evidence, so
# an unproven board is UNKNOWN + MAIN_BOARD_IDENTITY_UNPROVEN here, never
# washed into NOT_APPLICABLE via new-listing logic.  Streak / echelon /
# big-bull stay BLOCKED above; these DF-07 functions do not open them.
# ---------------------------------------------------------------------------


DF07_ST_RATIO_CHANGE_DATE = date(2026, 7, 6)
DF07_CALENDAR_OBSERVABLE_FROM = date(2025, 9, 1)
DF07_CALENDAR_OBSERVABLE_TO = date(2026, 12, 31)
DF07_SOURCE_ORDER = ("jiuyan", "ths", "eastmoney", "jyhf")
DF07_CALENDAR_BASIS = "SSE_ONLY_UNPROVEN_FOR_SZSE_BSE"
_DF07_TZ = ZoneInfo("Asia/Shanghai")
_DF07_CENT = Decimal("0.01")


def df07_st_matters(board: Board, trade_date: date) -> bool:
    return board is Board.MAIN and trade_date < DF07_ST_RATIO_CHANGE_DATE


def df07_limit_ratio(board: Board, is_st: bool | None, trade_date: date) -> Decimal | None:
    """mf limit_ratio; None (script raised) when MAIN pre-2026-07-06 needs ST."""
    if board in (Board.STAR, Board.CHINEXT):
        return Decimal("0.20")
    if board is Board.BSE:
        return Decimal("0.30")
    if df07_st_matters(board, trade_date):
        if is_st is None:
            return None
        return Decimal("0.05") if is_st else Decimal("0.10")
    return Decimal("0.10")


def df07_price_limits(pre_close: Decimal, ratio: Decimal) -> tuple[Decimal, Decimal]:
    up = (pre_close * (Decimal(1) + ratio)).quantize(_DF07_CENT, rounding=ROUND_HALF_UP)
    down = (pre_close * (Decimal(1) - ratio)).quantize(_DF07_CENT, rounding=ROUND_HALF_UP)
    return up, down


def df07_is_new_listing(
    *, board: Board, trade_date: date, list_date: date | None,
    listing_open_days: int | None, calendar_start: date,
) -> tuple[bool | None, str | None]:
    """mf is_new_listing; script ValueErrors become explicit UNKNOWN reasons."""
    if list_date is None:
        return None, "LIST_DATE_MISSING"
    if list_date > trade_date:
        return None, "LIST_DATE_AFTER_T"
    if listing_open_days is None:
        return None, "LISTING_OPEN_DAYS_MISSING"
    free_days = 1 if board is Board.BSE else 5
    if list_date >= calendar_start:
        return listing_open_days <= free_days, None
    if listing_open_days + 1 > free_days:
        return False, None
    return None, "LISTING_DAY_UNDECIDABLE"


def df07_is_st_name(name: str) -> bool:
    return "ST" in name.upper()


def _df07_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=_DF07_TZ)


def df07_resolve_st(
    name_change: Sequence[tuple[str, object]],
    sources: Mapping[str, tuple[Sequence[str], object, datetime | None]],
    cutoff: datetime,
) -> tuple[bool | None, str | None]:
    """mf resolve_st verbatim: name_change first, then jiuyan/ths/eastmoney/
    jyhf same-day names ingested by next SSE open day 09:00 Asia/Shanghai."""
    if name_change:
        flags = {df07_is_st_name(n) for n, _ in name_change}
        if len(flags) > 1:
            return None, "ST_CONFLICT_NAME_CHANGE"
        return flags.pop(), None
    present = [(src, sources[src]) for src in DF07_SOURCE_ORDER
               if src in sources and sources[src][0]]
    if not present:
        return None, "ST_NAME_MISSING"
    on_time = [(src, v) for src, v in present
               if _df07_aware(v[2]) is not None and _df07_aware(v[2]) <= cutoff]
    if not on_time:
        return None, "ST_NAME_INGESTED_AFTER_CUTOFF"
    flags = {df07_is_st_name(n) for _, (names, _, _) in on_time for n in names}
    if len(flags) > 1:
        return None, "ST_CONFLICT_SOURCES"
    return flags.pop(), None


def df07_lu_status(
    *, trade_date: date, board: Board | None, close: Decimal | None,
    pre_close: Decimal | None, is_st: bool | None, new_listing: bool | None,
    has_bar: bool, listing_problem: str | None = None,
    st_problem: str | None = None,
) -> tuple[LimitStatus, tuple[str, ...]]:
    """ch3_base lu_status / mf classify order, with the ruled board gate first.

    board=None -> UNKNOWN (identity unproven; free days depend on board, so
    new-listing logic must not turn it NOT_APPLICABLE).  No bar is only ever
    NO_BAR, never a halt claim.  Exact Decimal limit-price equality only.
    """
    extra = tuple(r for r in (st_problem,) if r)
    if board is None:
        reasons = ["MAIN_BOARD_IDENTITY_UNPROVEN"]
        if not has_bar:
            reasons.append("NO_BAR")
        return LimitStatus.UNKNOWN, tuple(reasons) + extra
    if not has_bar:
        return LimitStatus.UNKNOWN, ("NO_BAR",) + extra
    if not DF07_CALENDAR_OBSERVABLE_FROM <= trade_date <= DF07_CALENDAR_OBSERVABLE_TO:
        return LimitStatus.UNKNOWN, ("CALENDAR_OUT_OF_OBSERVABLE_RANGE",) + extra
    if new_listing is None:
        return LimitStatus.UNKNOWN, (listing_problem or "LISTING_UNKNOWN",) + extra
    if new_listing:
        return LimitStatus.NOT_APPLICABLE, extra
    if close is None:
        return LimitStatus.UNKNOWN, ("CLOSE_MISSING",) + extra
    if pre_close is None:
        return LimitStatus.UNKNOWN, ("PRE_CLOSE_MISSING",) + extra
    pre = pre_close if isinstance(pre_close, Decimal) else Decimal(str(pre_close))
    cls = close if isinstance(close, Decimal) else Decimal(str(close))
    if pre <= 0:
        return LimitStatus.UNKNOWN, ("PRE_CLOSE_NOT_POSITIVE",) + extra
    ratio = df07_limit_ratio(board, is_st, trade_date)
    if ratio is None:
        return LimitStatus.UNKNOWN, ("ST_UNKNOWN_RATIO_UNDECIDABLE",) + extra
    up, down = df07_price_limits(pre, ratio)
    if cls == up:
        return LimitStatus.LIMIT_UP, extra
    if cls == down:
        return LimitStatus.LIMIT_DOWN, extra
    return LimitStatus.NORMAL, extra
