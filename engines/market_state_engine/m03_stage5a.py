"""Stage-5a M03 v2 pure computation (appendix M03, Mira 7694194962 1-11).

Dual series, kept distinct in every disclosure: core MA/R-c5 use the SSE
calendar contiguous tail (RAW for the index, QFQ for equities); RS uses
QFQ usable close bars, trend/high-volume QFQ usable OHLC bars, and the
5/20 volume ratio same-row date+volume bars.  Evidence bars compress
missing bars; no halt authority exists, so a missing bar is never called
a legal halt.  Missing or bad inputs keep explicit states and reasons.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date, datetime, timedelta, timezone
import decimal
from decimal import Decimal
from enum import Enum
from fractions import Fraction
import hashlib
import json
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Diagnostic
from core.contracts.m03 import (
    CAPABILITY_RC03_1, CAPABILITY_RC03_2, CONTRACT_VERSION_V2,
    DIGEST_SCHEMA_VERSION_V2, INPUT_CAP_CALENDAR, INPUT_CAP_EQUITY_ADJ_FACTOR,
    INPUT_CAP_EQUITY_BASIC, INPUT_CAP_EQUITY_DAILY, INPUT_CAP_INDEX_DAILY,
    M01_CONTRACT_VERSION, PHASE1A_STANDARD_DEFERRED_GAPS,
    CapabilityStatusEntry, CompletenessEvidence, FieldStatus, GateCategory,
    HighVolumeColumnEvidence, InputQuality, M03InputSourceProvenance,
    M03ObjectResultV2, M03ParameterSetV2, M03ProvenanceRecord, MetricValue,
    ObjectType, ObjectWindowCheck, RC031FactualMetricsV2,
    RC031MaTrendSubResultV2, RC032FactualMetricsV2,
    RC032VolumePriceSubResultV2, RelativeStrengthEvidence,
    SemanticAssessment, TrendTemplateEvidence,
)
from engines.market_state_engine.m03_kline_pattern import (
    _M03_DECIMAL_CONTEXT, _finite_decimal, _to_utc_iso,
    compute_index_adjacent_return, evaluate_sub_result_status,
    normalize_decimal, quantize_derived, synthesize_status,
)
from source_adapters.market.m01_postgres import (
    STAGE5A_M03_BACKFILL_LIMITATION, STAGE5A_M03_DAILY_SOURCE_IDENTITY,
    AdjustmentFactorRow, CalendarRow, EquityBasicRow, EquityDailyRow,
    IndexDailyRow,
)

V = FieldStatus.VALID
U = FieldStatus.UNKNOWN
NE = FieldStatus.NOT_EVALUABLE
NA = FieldStatus.NOT_APPLICABLE
RS_LIMITATION = (
    "RS_UNIVERSE=T_DAY_KLINE_OBSERVED_SNAPSHOT_NOT_AUTHORITATIVE_MEMBER_TABLE;"
    "CROSS_SECTION_DIGEST_PREIMAGE_EXCLUDES_ROW_CONTENT_CANNOT_PROVE_SOURCE_ROWS_UNCORRECTED;"
    "UPSTREAM_NO_SOURCE_VERSION_OR_KNOWN_AT"
)
DEFERRED_LIMITATIONS = (
    "AMOUNT_RELATIVE_MA_DEFERRED", "MA_ARRANGEMENT_AND_VOLUME_PRICE_HEALTH_TBD_DEFERRED",
    "SLOPE_PARAMETER_TBD_FIELD_DEFERRED",
)


def _mv(value: Any, unit: str | None = None) -> MetricValue[Any]:
    return MetricValue(value, V, None, unit)


def _bad(status: FieldStatus, reason: str, unit: str | None = None) -> MetricValue[Any]:
    return MetricValue(None, status, reason, unit)


def _q(value: Decimal) -> Decimal:
    return quantize_derived(value)


def _mean(values: Sequence[Decimal]) -> Decimal:
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        return sum(values, Decimal(0)) / Decimal(len(values))


def _div(a: Decimal, b: Decimal) -> Decimal:
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        return a / b


def cross_section_digest(*, trade_date: date, window_start: date,
                         universe: Sequence[str], params: M03ParameterSetV2) -> str:
    preimage = {
        "formula_version": params.rs_formula_version,
        "parameter_version": params.parameter_version,
        # Mira 7695241765 item 3: the fixed dual-source identity replaces
        # the appendix exact-tushare item; the rest of the preimage is
        # unchanged (no run_id/read_at, no row content).
        "source_name": STAGE5A_M03_DAILY_SOURCE_IDENTITY,
        "stock_ids": sorted(universe),
        "trade_date": trade_date.isoformat(),
        "window_start": window_start.isoformat(),
    }
    return hashlib.sha256(json.dumps(
        preimage, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def round_half_even_fraction(value: Fraction) -> int:
    floor = value.numerator // value.denominator
    rem = value - floor
    if rem < Fraction(1, 2):
        return floor
    if rem > Fraction(1, 2):
        return floor + 1
    return floor if floor % 2 == 0 else floor + 1


def midrank_counts(values: Mapping[str, Decimal]) -> dict[str, tuple[int, int, int]]:
    items = sorted(values.items(), key=lambda kv: (kv[1], kv[0]))
    out: dict[str, tuple[int, int, int]] = {}
    i = 0
    while i < len(items):
        j = i
        while j + 1 < len(items) and items[j + 1][1] == items[i][1]:
            j += 1
        for k in range(i, j + 1):
            out[items[k][0]] = (i, j - i + 1, len(items))
        i = j + 1
    return out


def _pct100(counts: tuple[int, int, int]) -> Fraction:
    below, equal, total = counts
    return Fraction(100 * (2 * below + equal), 2 * total)


@dataclass(frozen=True)
class RsStockDetail:
    stock_id: str
    usable_dates: tuple[date, ...]
    unquantized_roc: tuple[tuple[int, Decimal], ...]
    unquantized_rs_raw: Decimal | None
    rating_counts: tuple[int, int, int] | None
    rps_counts: tuple[tuple[int, tuple[int, int, int]], ...]
    failure_reason: str | None


@dataclass(frozen=True)
class CrossSection:
    digest: str
    universe: tuple[str, ...]
    evidence_by_id: Mapping[str, RelativeStrengthEvidence]
    detail_by_id: Mapping[str, RsStockDetail]


def _factor_map(rows: Sequence[AdjustmentFactorRow]) -> dict[date, Decimal | None]:
    return {r.trade_date: _finite_decimal(r.factor) for r in rows}


def _qfq(raw: Decimal, factor: Decimal, anchor: Decimal) -> Decimal:
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        return raw * factor / anchor


def _dup_hit(dates: set[date], start: date | None, trade_date: date) -> bool:
    return any((start is None or d >= start) and d <= trade_date for d in dates)


def compute_cross_section(
    *, trade_date: date, window_start: date, universe: Sequence[str],
    daily_by_id: Mapping[str, Sequence[EquityDailyRow]],
    factors_by_id: Mapping[str, Sequence[AdjustmentFactorRow]],
    duplicate_daily: Mapping[str, set[date]] | None = None,
    duplicate_factor: Mapping[str, set[date]] | None = None,
    params: M03ParameterSetV2 = M03ParameterSetV2(),
) -> CrossSection:
    duplicate_daily = duplicate_daily or {}
    duplicate_factor = duplicate_factor or {}
    ids = tuple(sorted(set(universe)))
    digest = cross_section_digest(trade_date=trade_date, window_start=window_start,
                                  universe=ids, params=params)
    roc_metric: dict[str, dict[int, MetricValue[Decimal]]] = {}
    roc_raw: dict[str, dict[int, Decimal]] = {}
    bars_by: dict[str, int] = {}
    dates_by: dict[str, tuple[date, ...]] = {}
    failure: dict[str, str | None] = {}
    for sid in ids:
        rows = sorted((r for r in daily_by_id.get(sid, ())
                       if window_start <= r.trade_date <= trade_date
                       and _finite_decimal(r.close) is not None),
                      key=lambda r: r.trade_date)
        factors = _factor_map(factors_by_id.get(sid, ()))
        anchor = factors.get(trade_date)
        usable = [r for r in rows if anchor is not None and anchor > 0
                  and (factors.get(r.trade_date) or Decimal(0)) > 0]
        bars_by[sid] = len(usable)
        dates_by[sid] = tuple(r.trade_date for r in usable)
        consumed = rows[-params.rs_minimum_bars:]
        start = consumed[0].trade_date if consumed else None
        reason = None
        if _dup_hit(duplicate_daily.get(sid, set()), start, trade_date) or \
                _dup_hit(duplicate_factor.get(sid, set()), start, trade_date):
            reason = "DUPLICATE_KEY"
        elif anchor is None or anchor <= 0 or any(
                (factors.get(r.trade_date) or Decimal(0)) <= 0 for r in consumed):
            reason = "FACTOR_CHAIN_BROKEN"
        elif not usable or usable[-1].trade_date != trade_date:
            reason = "LAST_BAR_NOT_TRADE_DATE"
        failure[sid] = reason
        roc_metric[sid], roc_raw[sid] = {}, {}
        if reason:
            for n in params.rs_roc_periods:
                roc_metric[sid][n] = _bad(U, reason, "ratio")
            continue
        closes = [_qfq(_finite_decimal(r.close), factors[r.trade_date], anchor)
                  for r in usable]  # type: ignore[arg-type]
        for n in params.rs_roc_periods:
            if len(closes) <= n:
                roc_metric[sid][n] = _bad(NE, "WINDOW_INSUFFICIENT", "ratio")
            elif closes[-1 - n] <= 0 or closes[-1] <= 0:
                roc_metric[sid][n] = _bad(U, "SOURCE_VALUE_NONPOSITIVE", "ratio")
            else:
                with decimal.localcontext(_M03_DECIMAL_CONTEXT):
                    value = closes[-1] / closes[-1 - n] - 1
                roc_raw[sid][n] = value
                roc_metric[sid][n] = _mv(_q(value), "ratio")
    raw_by: dict[str, Decimal] = {}
    raw_metric: dict[str, MetricValue[Decimal]] = {}
    for sid in ids:
        parts = [roc_metric[sid][n] for n, _ in params.rs_weights]
        if all(p.status is V for p in parts):
            with decimal.localcontext(_M03_DECIMAL_CONTEXT):
                value = sum((w * roc_raw[sid][n] for n, w in params.rs_weights), Decimal(0))
            raw_by[sid] = value
            raw_metric[sid] = _mv(_q(value), "ratio")
        else:
            status = U if any(p.status is U for p in parts) else NE
            raw_metric[sid] = _bad(status, "RS_COMPONENT_UNAVAILABLE", "ratio")
    rating_counts = midrank_counts(raw_by)
    rps_counts = {n: midrank_counts({s: roc_raw[s][n] for s in ids if n in roc_raw[s]})
                  for n in params.rps_periods}
    eligible = tuple((n, len(rps_counts[n])) for n in params.rps_periods)
    evidence, detail = {}, {}
    for sid in ids:
        if sid in rating_counts:
            rating: MetricValue[int] = _mv(
                max(1, min(99, round_half_even_fraction(_pct100(rating_counts[sid])))),
                "rating")
        else:
            rating = _bad(raw_metric[sid].status, "RS_COMPONENT_UNAVAILABLE", "rating")
        rps = []
        for n in params.rps_periods:
            if sid in rps_counts[n]:
                tenths = round_half_even_fraction(_pct100(rps_counts[n][sid]) * 10)
                rps.append((n, _mv((Decimal(tenths) / 10).quantize(Decimal("0.1")),
                                   "percentile_points")))
            else:
                m = roc_metric[sid][n]
                rps.append((n, _bad(m.status, m.reason or "WINDOW_INSUFFICIENT",
                                    "percentile_points")))
        evidence[sid] = RelativeStrengthEvidence(
            digest, window_start, len(ids), len(raw_by), eligible,
            _mv(bars_by[sid], "bars"),
            tuple((n, roc_metric[sid][n]) for n in params.rs_roc_periods),
            raw_metric[sid], rating, tuple(rps))
        detail[sid] = RsStockDetail(
            sid, dates_by[sid], tuple(sorted(roc_raw[sid].items())),
            raw_by.get(sid), rating_counts.get(sid),
            tuple((n, rps_counts[n][sid]) for n in params.rps_periods
                  if sid in rps_counts[n]), failure[sid])
    return CrossSection(digest, ids, evidence, detail)


@dataclass(frozen=True)
class _Bar:
    trade_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None


def _ohlc_bars(rows: Sequence[EquityDailyRow], factors: Mapping[date, Decimal | None],
               *, trade_date: date, window_start: date, consume: int,
               duplicates: set[date]) -> tuple[list[_Bar], str | None, int]:
    cand = sorted((r for r in rows if window_start <= r.trade_date <= trade_date and all(
        _finite_decimal(getattr(r, f)) is not None
        for f in ("open", "high", "low", "close"))), key=lambda r: r.trade_date)
    anchor = factors.get(trade_date)
    usable_rows = [r for r in cand if anchor is not None and anchor > 0
                   and (factors.get(r.trade_date) or Decimal(0)) > 0]
    consumed = cand[-consume:]
    start = consumed[0].trade_date if consumed else None
    if _dup_hit(duplicates, start, trade_date):
        return [], "DUPLICATE_KEY", len(usable_rows)
    if anchor is None or anchor <= 0 or any(
            (factors.get(r.trade_date) or Decimal(0)) <= 0 for r in consumed):
        return [], "FACTOR_CHAIN_BROKEN", len(usable_rows)
    bars = [_Bar(r.trade_date,
                 *(_qfq(_finite_decimal(getattr(r, f)), factors[r.trade_date], anchor)  # type: ignore[arg-type]
                   for f in ("open", "high", "low", "close")),
                 _finite_decimal(r.volume_shou)) for r in usable_rows]
    if not bars or bars[-1].trade_date != trade_date:
        return bars, "LAST_BAR_NOT_TRADE_DATE", len(bars)
    return bars, None, len(bars)


def trend_evidence(bars: Sequence[_Bar], failure: str | None, usable: int,
                   params: M03ParameterSetV2 = M03ParameterSetV2()) -> TrendTemplateEvidence:
    segment = min(params.trend_segment_bars, usable)
    def empty(status: FieldStatus, reason: str) -> TrendTemplateEvidence:
        b = lambda u=None: _bad(status, reason, u)  # noqa: E731
        return TrendTemplateEvidence(
            b(), usable, segment, b("bool"), b("bool"), b("bool"), b("bool"),
            b("CNY/share"), b("CNY/share"), b("CNY/share"), b("ratio"),
            b("ratio"), b("ratio"))
    if failure:
        return empty(U, failure)
    if len(bars) < 200:
        return empty(NE, "WINDOW_INSUFFICIENT")
    seg = bars[-params.trend_segment_bars:]
    closes = [b.close for b in bars]
    ma50, ma150, ma200 = (_mean(closes[-n:]) for n in params.trend_ma_periods)
    lo, hi, close = min(b.low for b in seg), max(b.high for b in seg), closes[-1]
    if min(lo, hi, close, ma50, ma150, ma200) <= 0:
        return empty(U, "SOURCE_VALUE_NONPOSITIVE")
    rising: MetricValue[bool]
    change: MetricValue[Decimal]
    if len(bars) >= 220:
        prior = _mean(closes[-220:-20])
        if prior <= 0:
            return empty(U, "SOURCE_VALUE_NONPOSITIVE")
        rising = _mv(ma200 > prior, "bool")
        with decimal.localcontext(_M03_DECIMAL_CONTEXT):
            change = _mv(_q((ma200 - prior) / prior), "ratio")
    else:
        rising = _bad(NE, "WINDOW_INSUFFICIENT", "bool")
        change = _bad(NE, "WINDOW_INSUFFICIENT", "ratio")
    items = (_mv(close > ma50 > ma150 > ma200, "bool"), rising,
             _mv(close >= lo * Decimal("1.25"), "bool"),
             _mv(close >= hi * Decimal("0.75"), "bool"))
    if any(m.status is V and m.value is False for m in items):
        status: MetricValue[str] = _mv("TEMPLATE_NOT_MET")
    elif all(m.status is V for m in items):
        status = _mv("TEMPLATE_MET")
    elif any(m.status is U for m in items):
        status = _bad(U, "SOURCE_VALUE_NONPOSITIVE")
    else:
        status = _bad(NE, "WINDOW_INSUFFICIENT")
    with decimal.localcontext(_M03_DECIMAL_CONTEXT):
        above, vs = _q(close / lo - 1), _q(close / hi - 1)
    return TrendTemplateEvidence(
        status, usable, len(seg), *items, _mv(_q(ma50), "CNY/share"),
        _mv(_q(ma150), "CNY/share"), _mv(_q(ma200), "CNY/share"), change,
        _mv(above, "ratio"), _mv(vs, "ratio"))


def high_volume_evidence(bars: Sequence[_Bar], failure: str | None, usable: int,
                         params: M03ParameterSetV2 = M03ParameterSetV2()
                         ) -> HighVolumeColumnEvidence:
    segment = min(params.high_volume_segment_bars, usable)
    def empty(main: MetricValue[str], status: FieldStatus, reason: str):
        b = lambda u=None: _bad(status, reason, u)  # noqa: E731
        return HighVolumeColumnEvidence(
            main, usable, segment, b("date"), b("bars"), b("shou"), b("ratio"),
            b("CNY/share"), b("CNY/share"), b("CNY/share"), b("CNY/share"),
            b("ratio"), b("bool"), b("bool"), b("bool"), b("bars"), b("ratio"))
    if failure:
        return empty(_bad(U, failure), U, failure)
    if len(bars) < params.high_volume_window + 1:
        return empty(_bad(NE, "WINDOW_INSUFFICIENT"), NE, "WINDOW_INSUFFICIENT")
    start = len(bars) - params.high_volume_window
    yang = [(i, b) for i, b in enumerate(bars[start:], start) if b.close > b.open]
    if not yang:
        return empty(MetricValue("NOT_FORMED", V, "NO_YANG_COLUMN_IN_WINDOW"),
                     NE, "NO_YANG_COLUMN_IN_WINDOW")
    if any(b.volume is not None and b.volume < 0 for _, b in yang):
        return empty(_bad(U, "NEGATIVE_VOLUME"), U, "NEGATIVE_VOLUME")
    with_vol = [(i, b) for i, b in yang if b.volume is not None]
    if not with_vol:
        return empty(_bad(U, "EMPTY_VOLUME"), U, "EMPTY_VOLUME")
    idx, col = max(with_vol, key=lambda p: (p[1].volume, -p[0]))
    shiding, shidi = max(col.open, col.close), min(col.open, col.close)
    after = bars[idx + 1:]
    seg = bars[-params.high_volume_segment_bars:]
    hi, lo = max(b.high for b in seg), min(b.low for b in seg)
    prior = [b.volume for b in bars[max(0, idx - 20):idx]
             if b.volume is not None and b.volume > 0]
    if col.volume == 0 or not prior:
        vol_vs: MetricValue[Decimal] = _bad(U, "NO_POSITIVE_VOLUME_SAMPLE", "ratio")
    else:
        vol_vs = _mv(_q(_div(col.volume, _mean(prior))), "ratio")  # type: ignore[arg-type]
    streak = best = 0
    for b in after:
        streak = streak + 1 if b.close < shidi else 0
        best = max(best, streak)
    pierced = any(b.low < shidi for b in after)
    resumed = any(b.close > shiding for b in after)
    if best >= params.high_volume_break_streak:
        name = "EFFECTIVE_BREAK"
    elif resumed:
        name = "RESUMED"
    elif pierced and bars[-1].close >= shidi:
        name = "PIERCED_RECOVERED"
    elif pierced:
        name = "PIERCED_UNRECOVERED"
    else:
        name = "HOLDING"
    pos = (_mv(_q(_div(col.close - lo, hi - lo)), "ratio") if hi > lo
           else _bad(U, "SOURCE_VALUE_NONPOSITIVE", "ratio"))
    last = (_mv(_q(_div(bars[-1].close - shidi, shidi)), "ratio") if shidi > 0
            else _bad(U, "SOURCE_VALUE_NONPOSITIVE", "ratio"))
    return HighVolumeColumnEvidence(
        _mv(name), usable, len(seg), _mv(col.trade_date, "date"),
        _mv(len(after), "bars"), _mv(col.volume, "shou"), vol_vs,
        _mv(_q(shidi), "CNY/share"), _mv(_q(col.low), "CNY/share"),
        _mv(_q(shiding), "CNY/share"), _mv(_q(col.high), "CNY/share"), pos,
        _mv(pierced, "bool"), _mv(any(b.low < col.low for b in after), "bool"),
        _mv(resumed, "bool"), _mv(best, "bars"), last)


def volume_relative(rows: Sequence[EquityDailyRow], *, trade_date: date,
                    window_start: date, duplicates: set[date],
                    params: M03ParameterSetV2 = M03ParameterSetV2()
                    ) -> tuple[MetricValue[Decimal], int]:
    usable = sorted((r for r in rows if window_start <= r.trade_date <= trade_date
                     and _finite_decimal(r.volume_shou) is not None),
                    key=lambda r: r.trade_date)
    need = params.volume_relative_short + params.volume_relative_prior
    consumed = usable[-need:]
    if _dup_hit(duplicates, consumed[0].trade_date if consumed else None, trade_date):
        return _bad(U, "DUPLICATE_KEY", "ratio"), len(usable)
    if not usable or usable[-1].trade_date != trade_date:
        return _bad(U, "LAST_BAR_NOT_TRADE_DATE", "ratio"), len(usable)
    if len(usable) < need:
        return _bad(NE, "WINDOW_INSUFFICIENT", "ratio"), len(usable)
    vols = [_finite_decimal(r.volume_shou) for r in consumed]
    if any(v < 0 for v in vols):  # type: ignore[operator]
        return _bad(U, "NEGATIVE_VOLUME", "ratio"), len(usable)
    prior = _mean(vols[:params.volume_relative_prior])  # type: ignore[arg-type]
    if prior <= 0:
        return _bad(U, "SOURCE_VALUE_NONPOSITIVE", "ratio"), len(usable)
    return _mv(_q(_div(_mean(vols[-params.volume_relative_short:]), prior)), "ratio"), len(usable)  # type: ignore[arg-type]


def group_status(main: FieldStatus, slots: Sequence[FieldStatus]) -> FieldStatus:
    """One F_opt unit; declared order only, never a severity pick."""
    if main in (FieldStatus.FAILED, FieldStatus.BLOCKED):
        return main
    if main is V and all(s is V for s in slots):
        return V
    if main is not V:
        return main
    return next(s for s in slots if s is not V)


def rs_group_status(e: RelativeStrengthEvidence) -> FieldStatus:
    return group_status(e.rs_rating.status, (
        e.bars.status, *(m.status for _, m in e.roc_values), e.rs_raw.status,
        *(m.status for _, m in e.rps_values)))


def trend_group_status(e: TrendTemplateEvidence) -> FieldStatus:
    return group_status(e.template_status.status, tuple(
        getattr(e, f).status for f in (
            "stack_price_ma50_ma150_ma200", "ma200_rising_1m",
            "above_52w_low_ge_25pct", "within_25pct_of_52w_high", "ma50",
            "ma150", "ma200", "ma200_change_20d_ratio",
            "ratio_above_52w_low", "ratio_vs_52w_high")))


def high_group_status(e: HighVolumeColumnEvidence) -> FieldStatus:
    if e.column_status.status is V and e.column_status.value == "NOT_FORMED":
        return V
    return group_status(e.column_status.status, tuple(
        getattr(e, f).status for f in (
            "column_date", "days_since_column", "column_volume", "shidi",
            "xudi", "shiding", "xuding", "column_close_pos_in_52w",
            "intraday_breach_shidi", "xudi_breached", "resumed_over_shiding",
            "max_close_breach_streak", "last_close_vs_shidi")))


def _evidence(cap: str, member: str, expected: Sequence[str], returned: Sequence[str],
              duplicate: Sequence[str], checks: Sequence[ObjectWindowCheck] = ()
              ) -> CompletenessEvidence:
    exp, ret = tuple(sorted(set(expected))), tuple(sorted(set(returned)))
    missing = tuple(sorted(set(exp) - set(ret)))
    extra = tuple(sorted(set(ret) - set(exp)))
    dup = tuple(sorted(set(duplicate)))
    quality = (InputQuality.UNKNOWN if dup or extra else
               InputQuality.PARTIAL if missing else InputQuality.OK)
    return CompletenessEvidence(cap, (member,), exp, len(exp), ret, missing,
                                dup, extra, quality, tuple(checks))


def _worst(qualities: Sequence[InputQuality]) -> InputQuality:
    order = [InputQuality.OK, InputQuality.PARTIAL, InputQuality.NOT_EVALUABLE,
             InputQuality.UNKNOWN, InputQuality.BLOCKED, InputQuality.FAILED]
    vals = [q for q in qualities if q is not InputQuality.NOT_APPLICABLE]
    return max(vals, key=order.index) if vals else InputQuality.NOT_APPLICABLE


def _check(sid: str, name: str, need: int, observed: int, ok: bool) -> ObjectWindowCheck:
    return ObjectWindowCheck(sid, name, need, observed, ok)


def _na_rs(cross: CrossSection, window_start: date,
           params: M03ParameterSetV2) -> RelativeStrengthEvidence:
    b = lambda u=None: _bad(NA, "INDEX_OBJECT_NOT_APPLICABLE", u)  # noqa: E731
    any_e = next(iter(cross.evidence_by_id.values()), None)
    return RelativeStrengthEvidence(
        cross.digest, window_start, len(cross.universe),
        any_e.rated_count if any_e else 0,
        any_e.rps_eligible_counts if any_e else tuple((n, 0) for n in params.rps_periods),
        b("bars"), tuple((n, b("ratio")) for n in params.rs_roc_periods),
        b("ratio"), b("rating"),
        tuple((n, b("percentile_points")) for n in params.rps_periods))


def _na_trend() -> TrendTemplateEvidence:
    b = lambda u=None: _bad(NA, "INDEX_OBJECT_NOT_APPLICABLE", u)  # noqa: E731
    return TrendTemplateEvidence(b(), 0, 0, b("bool"), b("bool"), b("bool"),
        b("bool"), b("index-point"), b("index-point"), b("index-point"),
        b("ratio"), b("ratio"), b("ratio"))


def _na_high() -> HighVolumeColumnEvidence:
    b = lambda u=None: _bad(NA, "INDEX_OBJECT_NOT_APPLICABLE", u)  # noqa: E731
    return HighVolumeColumnEvidence(b(), 0, 0, b("date"), b("bars"), b("UNKNOWN"),
        b("ratio"), b("index-point"), b("index-point"), b("index-point"),
        b("index-point"), b("ratio"), b("bool"), b("bool"), b("bool"),
        b("bars"), b("ratio"))


def _ma20(close: Decimal | None, mean20: Decimal | None, tail: int,
          failure: str | None = None) -> MetricValue[str]:
    if failure:
        return _bad(U, failure)
    if close is None:
        return _bad(U, "LAST_BAR_NOT_TRADE_DATE")
    if mean20 is None or tail < 20:
        return _bad(NE, "WINDOW_INSUFFICIENT")
    return _mv("ABOVE" if close > mean20 else "AT" if close == mean20 else "BELOW")


def _finish(*, trade_date, cutoff_at, object_id, object_type, price_basis,
            rc1, rc2, provenance, params) -> M03ObjectResultV2:
    decision = synthesize_status(entries=(
        CapabilityStatusEntry(CAPABILITY_RC03_1, GateCategory.CORE_REQUIRED, rc1.status),
        CapabilityStatusEntry(CAPABILITY_RC03_2, GateCategory.CORE_REQUIRED, rc2.status)),
        deferred_gaps=PHASE1A_STANDARD_DEFERRED_GAPS, enforce_phase1a_deferred=True)
    draft = M03ObjectResultV2(
        trade_date, cutoff_at.astimezone(timezone.utc), object_id, object_type,
        "SSE", price_basis, CONTRACT_VERSION_V2, params.parameter_version,
        DIGEST_SCHEMA_VERSION_V2, "", decision.composite_status,
        decision.publish_eligibility, decision.publish_eligibility,
        decision.result_usage, rc1, rc2, PHASE1A_STANDARD_DEFERRED_GAPS,
        provenance, decision.diagnostics)
    return replace(draft, content_digest=compute_content_digest_v2(draft))


def _source(cap, source, quality, count, limitation="UPSTREAM_NO_SOURCE_VERSION_OR_KNOWN_AT"):
    return M03InputSourceProvenance(cap, source, (), "CURRENT_READ", quality,
                                    count, None, None, None, limitation)


def evaluate_equity_v2(
    *, stock_id: str, trade_date: date, window_start: date, cutoff_at: datetime,
    calendar_rows: Sequence[CalendarRow], daily_rows: Sequence[EquityDailyRow],
    factor_rows: Sequence[AdjustmentFactorRow], basic_row: EquityBasicRow | None,
    cross: CrossSection, duplicate_daily: set[date] | None = None,
    duplicate_factor: set[date] | None = None, duplicate_basic: bool = False,
    params: M03ParameterSetV2 = M03ParameterSetV2(),
) -> M03ObjectResultV2:
    duplicate_daily, duplicate_factor = duplicate_daily or set(), duplicate_factor or set()
    open_dates = tuple(sorted(r.trade_date for r in calendar_rows if r.is_open
                              and window_start <= r.trade_date <= trade_date))
    all_dates = tuple(window_start + timedelta(days=i)
                      for i in range((trade_date - window_start).days + 1))
    cal_ev = _evidence(INPUT_CAP_CALENDAR, "SSE",
                       [f"SSE@{d}" for d in all_dates],
                       [f"SSE@{r.trade_date}" for r in calendar_rows], [])
    by_date = {r.trade_date: r for r in daily_rows}
    factors = _factor_map(factor_rows)
    anchor = factors.get(trade_date)
    tail_dates: list[date] = []
    for d in reversed(open_dates):
        r = by_date.get(d)
        if r is None or _finite_decimal(r.close) is None or anchor is None \
                or anchor <= 0 or (factors.get(d) or Decimal(0)) <= 0 \
                or d in duplicate_daily or d in duplicate_factor:
            break
        tail_dates.append(d)
    tail_dates.reverse()
    if not tail_dates or tail_dates[-1] != trade_date:
        tail_dates = []
    closes = [_qfq(_finite_decimal(by_date[d].close), factors[d], anchor)  # type: ignore[arg-type]
              for d in tail_dates]
    close = closes[-1] if closes else None
    core_failure = None
    if close is None:
        core_failure = ("DUPLICATE_KEY" if trade_date in duplicate_daily | duplicate_factor
                        else "FACTOR_CHAIN_BROKEN" if anchor is None or anchor <= 0
                        else "LAST_BAR_NOT_TRADE_DATE")
    close_m = _mv(_q(close), "CNY/share") if close is not None else _bad(U, core_failure, "CNY/share")
    ma_values, means = [], {}
    for p in params.ma_periods:
        if close is None:
            ma_values.append((p, _bad(U, core_failure, "CNY/share")))
        elif len(closes) < p:
            ma_values.append((p, _bad(NE, "WINDOW_INSUFFICIENT", "CNY/share")))
        else:
            means[p] = _mean(closes[-p:])
            ma_values.append((p, _mv(_q(means[p]), "CNY/share")))
    rc5 = (_mv(_q(close) < _q(means[10]), "bool") if close is not None and 10 in means
           else _bad(U if close is None else NE,
                     core_failure or "WINDOW_INSUFFICIENT", "bool"))
    dups = duplicate_daily | duplicate_factor
    tb, tf, tu = _ohlc_bars(daily_rows, factors, trade_date=trade_date,
                            window_start=window_start, consume=250, duplicates=dups)
    trend = trend_evidence(tb, tf, tu, params)
    hb, hf, hu = _ohlc_bars(daily_rows, factors, trade_date=trade_date,
                            window_start=window_start, consume=250, duplicates=dups)
    high = high_volume_evidence(hb, hf, hu, params)
    rs = cross.evidence_by_id[stock_id]
    vol_rel, vol_bars = volume_relative(daily_rows, trade_date=trade_date,
                                        window_start=window_start,
                                        duplicates=duplicate_daily, params=params)
    checks1 = tuple(
        [_check(stock_id, f"core_ma{p}_calendar_tail", p, len(tail_dates), len(tail_dates) >= p)
         for p in params.ma_periods]
        + [_check(stock_id, "rs_usable_close_bars", 253, rs.bars.value or 0,
                  (rs.bars.value or 0) >= 253 and rs.rs_rating.status is V),
           _check(stock_id, "trend_usable_ohlc_bars", 200, tu, tu >= 200 and tf is None)])
    checks2 = (_check(stock_id, "high_volume_usable_ohlc_bars", 21, hu, hu >= 21 and hf is None),
               _check(stock_id, "volume_relative_usable_bars", 25, vol_bars,
                      vol_bars >= 25 and vol_rel.status is V))
    exp = [f"{stock_id}@{d}" for d in open_dates]
    daily_ev = _evidence(INPUT_CAP_EQUITY_DAILY, stock_id, exp,
                         [f"{stock_id}@{r.trade_date}" for r in daily_rows],
                         [f"{stock_id}@{d}" for d in duplicate_daily], checks1)
    daily_ev2 = replace(daily_ev, window_checks=checks2)
    adj_ev = _evidence(INPUT_CAP_EQUITY_ADJ_FACTOR, stock_id, exp,
                       [f"{stock_id}@{r.trade_date}" for r in factor_rows],
                       [f"{stock_id}@{d}" for d in duplicate_factor])
    basic_ev = _evidence(INPUT_CAP_EQUITY_BASIC, stock_id, [f"{stock_id}@{trade_date}"],
                         [f"{stock_id}@{trade_date}"] if basic_row else [],
                         [f"{stock_id}@{trade_date}"] if duplicate_basic else [])
    ma20 = _ma20(close, means.get(20), len(closes), core_failure if close is None else None)
    slope = _bad(NE, "PARAMETER_TBD")
    rc1_status = evaluate_sub_result_status(
        f_req=(close_m.status, *(m.status for _, m in ma_values), rc5.status),
        f_opt=(ma20.status, rs_group_status(rs), trend_group_status(trend)),
        f_not_applicable=(NA,))
    rc1 = RC031MaTrendSubResultV2(
        rc1_status, _worst((cal_ev.source_quality, daily_ev.source_quality,
                            adj_ev.source_quality)),
        f"QFQ@{trade_date};CORE=SSE_CALENDAR_CONTIGUOUS_TAIL;EVIDENCE=USABLE_BAR_COMPRESSED",
        (cal_ev, adj_ev, daily_ev),
        RC031FactualMetricsV2(close_m, tuple(ma_values), rc5,
            _bad(NA, "EQUITY_OBJECT_NOT_APPLICABLE", "ratio"), ma20, rs, trend, slope),
        SemanticAssessment(NE, (), DEFERRED_LIMITATIONS + (
            "MA20_UNQUANTIZED_STRICT_8DP_DISPLAY_MAY_LOOK_EQUAL",
            "MISSING_BARS_COMPRESSED_NOT_PROVEN_HALTS", "TREND_FACT_LAYER_NOT_A_GATE"), ()),
        tuple(Diagnostic(c, c, key=(stock_id, trade_date))
              for c in dict.fromkeys(x for x in (core_failure, tf) if x)))
    anchor_row = by_date.get(trade_date)
    def raw(row, attr, unit, dup=False):
        if dup:
            return _bad(U, "DUPLICATE_KEY", unit)
        if row is None:
            return _bad(U, "MISSING_ON_ANCHOR_DATE", unit)
        value = _finite_decimal(getattr(row, attr))
        return _mv(value, unit) if value is not None else _bad(U, "SOURCE_VALUE_NULL", unit)
    vol = raw(anchor_row, "volume_shou", "shou", trade_date in duplicate_daily)
    amt = raw(anchor_row, "amount_yuan", "CNY", trade_date in duplicate_daily)
    tr = raw(basic_row, "turnover_rate_pct", "percent", duplicate_basic)
    trf = raw(basic_row, "turnover_rate_f_pct", "percent", duplicate_basic)
    vr = raw(basic_row, "volume_ratio", "dimensionless", duplicate_basic)
    rc2_status = evaluate_sub_result_status(
        f_req=(vol.status, amt.status, tr.status, trf.status),
        f_opt=(vr.status, vol_rel.status, high_group_status(high)))
    rc2 = RC032VolumePriceSubResultV2(
        rc2_status, _worst((cal_ev.source_quality, basic_ev.source_quality,
                            daily_ev2.source_quality)),
        "shou", "APPLICABLE_DUAL_BASIS", (cal_ev, basic_ev, daily_ev2),
        RC032FactualMetricsV2(vol, amt, tr, trf, vr, vol_rel, high),
        SemanticAssessment(NE, (), DEFERRED_LIMITATIONS, ()),
        tuple(Diagnostic(hf, hf, key=(stock_id, trade_date)) for _ in (1,) if hf))
    provenance = M03ProvenanceRecord(M01_CONTRACT_VERSION, "CURRENT_READ", False, (
        _source(INPUT_CAP_CALENDAR, "trade_calendar", cal_ev.source_quality, len(calendar_rows)),
        _source(INPUT_CAP_EQUITY_ADJ_FACTOR, "stock_adj_factor_daily:tushare",
                adj_ev.source_quality, len(factor_rows)),
        _source(INPUT_CAP_EQUITY_BASIC, "stock_daily_basic_snapshot:tushare.daily_basic",
                basic_ev.source_quality, 1 if basic_row else 0),
        _source(INPUT_CAP_EQUITY_DAILY, STAGE5A_M03_DAILY_SOURCE_IDENTITY,
                daily_ev.source_quality, len(daily_rows),
                RS_LIMITATION + ";" + STAGE5A_M03_BACKFILL_LIMITATION
                + f";CROSS_SECTION_DIGEST={cross.digest}"),
    ))
    return _finish(trade_date=trade_date, cutoff_at=cutoff_at, object_id=stock_id,
                   object_type=ObjectType.EQUITY, price_basis=f"QFQ@{trade_date}",
                   rc1=rc1, rc2=rc2, provenance=provenance, params=params)


def evaluate_index_v2(
    *, trade_date: date, window_start: date, cutoff_at: datetime,
    calendar_rows: Sequence[CalendarRow], index_rows: Sequence[IndexDailyRow],
    cross: CrossSection, duplicate_index: set[date] | None = None,
    params: M03ParameterSetV2 = M03ParameterSetV2(),
) -> M03ObjectResultV2:
    object_id, duplicate_index = "1:000001", duplicate_index or set()
    open_dates = tuple(sorted(r.trade_date for r in calendar_rows if r.is_open
                              and window_start <= r.trade_date <= trade_date))
    all_dates = tuple(window_start + timedelta(days=i)
                      for i in range((trade_date - window_start).days + 1))
    cal_ev = _evidence(INPUT_CAP_CALENDAR, "SSE", [f"SSE@{d}" for d in all_dates],
                       [f"SSE@{r.trade_date}" for r in calendar_rows], [])
    by_date = {r.trade_date: r for r in index_rows if r.index_id == object_id}
    closes = {d: _finite_decimal(by_date[d].close) if d in by_date else None
              for d in open_dates}
    close = closes.get(trade_date)
    if trade_date in duplicate_index:
        close = None
    close_m = (_mv(_q(close), "index-point") if close is not None
               else _bad(U, "DUPLICATE_KEY" if trade_date in duplicate_index
                         else "MISSING_ON_ANCHOR_DATE", "index-point"))
    ma_values, means = [], {}
    for p in params.ma_periods:
        dates = open_dates[-p:]
        if len(open_dates) < p:
            ma_values.append((p, _bad(NE, "WINDOW_INSUFFICIENT", "index-point")))
        elif any(d in duplicate_index for d in dates):
            ma_values.append((p, _bad(U, "DUPLICATE_KEY", "index-point")))
        elif any(closes[d] is None for d in dates):
            ma_values.append((p, _bad(U, "MISSING_WINDOW_VALUE", "index-point")))
        else:
            means[p] = _mean([closes[d] for d in dates])  # type: ignore[arg-type]
            ma_values.append((p, _mv(_q(means[p]), "index-point")))
    prev = closes.get(open_dates[-2]) if len(open_dates) >= 2 else None
    ret = compute_index_adjacent_return(prev, close)
    ma20 = _ma20(close, means.get(20), 20 if 20 in means else 0)
    if close is not None and 20 not in means:
        ma20 = _bad(U, dict(ma_values)[20].reason or "MISSING_WINDOW_VALUE") \
            if dict(ma_values)[20].status is U else ma20
    checks = tuple(_check(object_id, f"core_ma{p}_calendar", p, len(open_dates),
                          dict(ma_values)[p].status is V) for p in params.ma_periods)
    idx_ev = _evidence(INPUT_CAP_INDEX_DAILY, object_id,
                       [f"{object_id}@{d}" for d in open_dates],
                       [f"{object_id}@{d}" for d in by_date],
                       [f"{object_id}@{d}" for d in duplicate_index], checks)
    rc5 = _bad(NA, "INDEX_OBJECT_NOT_APPLICABLE", "bool")
    rs, trend, high = _na_rs(cross, window_start, params), _na_trend(), _na_high()
    rc1_status = evaluate_sub_result_status(
        f_req=(close_m.status, *(m.status for _, m in ma_values), ret.status),
        f_opt=(ma20.status,), f_not_applicable=(NA, NA, NA))
    rc1 = RC031MaTrendSubResultV2(
        rc1_status, _worst((cal_ev.source_quality, idx_ev.source_quality)),
        "RAW;CORE=SSE_CALENDAR", (cal_ev, idx_ev),
        RC031FactualMetricsV2(close_m, tuple(ma_values), rc5, ret, ma20, rs,
                              trend, _bad(NE, "PARAMETER_TBD")),
        SemanticAssessment(NE, (), DEFERRED_LIMITATIONS + (
            "MA20_UNQUANTIZED_STRICT_8DP_DISPLAY_MAY_LOOK_EQUAL",), ()), ())
    row = by_date.get(trade_date)
    raw_vol = _finite_decimal(row.volume_raw) if row and trade_date not in duplicate_index else None
    vol = (MetricValue(raw_vol, V, "VOLUME_UNIT_UNKNOWN", "UNKNOWN")
           if raw_vol is not None else _bad(U, "MISSING_ON_ANCHOR_DATE", "UNKNOWN"))
    amt = _bad(FieldStatus.BLOCKED, "BLOCKED_INDEX_B_FIELD_EVIDENCE", "CNY")
    rc2_status = evaluate_sub_result_status(
        f_req=(vol.status,), f_opt=(amt.status,),
        f_not_applicable=(NA, NA, NA, NA, NA))
    b = lambda u: _bad(NA, "INDEX_OBJECT_NOT_APPLICABLE", u)  # noqa: E731
    rc2 = RC032VolumePriceSubResultV2(
        rc2_status, _worst((cal_ev.source_quality, idx_ev.source_quality)),
        "UNKNOWN", "NOT_APPLICABLE", (cal_ev, replace(idx_ev, window_checks=())),
        RC032FactualMetricsV2(vol, amt, b("percent"), b("percent"),
                              b("dimensionless"), b("ratio"), high),
        SemanticAssessment(NE, (), DEFERRED_LIMITATIONS + ("INDEX_AMOUNT_BLOCKED",), ()), ())
    provenance = M03ProvenanceRecord(M01_CONTRACT_VERSION, "CURRENT_READ", False, (
        _source(INPUT_CAP_CALENDAR, "trade_calendar", cal_ev.source_quality, len(calendar_rows)),
        _source(INPUT_CAP_INDEX_DAILY, "index_daily_kline:akshare",
                idx_ev.source_quality, len(by_date),
                "INDEX_B_FIELDS_BLOCKED;UPSTREAM_NO_SOURCE_VERSION_OR_KNOWN_AT")))
    return _finish(trade_date=trade_date, cutoff_at=cutoff_at, object_id=object_id,
                   object_type=ObjectType.MARKET_INDEX, price_basis="RAW",
                   rc1=rc1, rc2=rc2, provenance=provenance, params=params)


def _project(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        return {"decimal": normalize_decimal(value)}
    if isinstance(value, datetime):
        return _to_utc_iso(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (tuple, list)):
        return [_project(v) for v in value]
    if is_dataclass(value):
        return {f.name: _project(getattr(value, f.name)) for f in fields(value)}
    raise ValueError(f"unsupported digest value {type(value).__name__}")


def canonical_digest_preimage_v2(result: M03ObjectResultV2) -> bytes:
    data = {f.name: _project(getattr(result, f.name)) for f in fields(result)
            if f.name not in ("content_digest", "publish_eligibility")}
    return json.dumps(data, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode()


def compute_content_digest_v2(result: M03ObjectResultV2) -> str:
    return hashlib.sha256(canonical_digest_preimage_v2(result)).hexdigest()
