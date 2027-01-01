"""M14 result-set consumer for customer post-market recap rendering.

Consumes ONLY the pinned M14 ``PostMarketReviewResultSet`` and the exact
upstream pinned assets declared in its manifest (M02 / M05 / M07 / M08) plus
its anchored RS-05 ``REGISTRY_LIVE_IDENTITY`` snapshot.

Never invents business logic, scoring, thresholds, or trading recommendations.
When an optional daily-manifest-pinned index K-line OHLC series JSON is
supplied for multi-day candlestick plotting, every T-day OHLC point is
cross-checked against M02's exact Decimal values before acceptance.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Mapping, Sequence

from core.contracts.m02 import MarketEnvironmentComposite
from core.contracts.m05 import ArtifactStatus, FixedCandidateSet
from core.contracts.m07 import MarketRecognitionResult, ReturnUnit
from core.contracts.m08 import MainlineAdjudicationBatchResult
from core.contracts.m12 import (
    AssetCategory,
    AuthorityClass,
    ExecutionContext,
    FormalHistorySnapshotRequest,
    OperationChannel,
    SnapshotDomain,
)
from core.contracts.m14 import PostMarketReviewResultSet
from runtime import e2e_stage4_registry as REG
from runtime.e2e_stage4_adapters import (
    Stage4Blocked,
    THEME_FUND_RANKING_UNIVERSE_ID,
    THEME_FUND_SCOPE_ID,
    THEME_FUND_SNAPSHOT_SCHEMA,
    make_context,
    read_cw,
    read_pinned_checked,
)
from apps.postmarket_recap.charts import OhlcBar
from apps.postmarket_recap.rulings import (
    DEFAULT_MAINLINE_RULINGS_PATH,
    MainlineRulingRecord,
    MainlineRulingsRegistry,
    load_mainline_rulings,
    select_active_ruling,
)

INDEX_DISPLAY_NAMES: Mapping[str, tuple[str, str]] = {
    "1:000001": ("000001", "上证指数"),
    "1:000300": ("000300", "沪深300"),
    "1:000688": ("000688", "科创50"),
    "1:000905": ("000905", "中证500"),
    "1:000852": ("000852", "中证1000"),
    "0:399001": ("399001", "深证成指"),
    "0:399006": ("399006", "创业板指"),
}
INDEX_DISPLAY_ORDER: tuple[str, ...] = (
    "1:000001",
    "1:000300",
    "1:000688",
    "1:000905",
    "1:000852",
    "0:399001",
    "0:399006",
)
_ONE_YI = Decimal("100000000")
_SHA256_RE = re.compile(r"[0-9a-f]{64}\Z")
THEME_FUND_SCOPE_M07_LEGACY = "M07_VERIFIED_ROOT_SCOPES_LEGACY"


def _to_yi(yuan: Decimal | None) -> Decimal | None:
    if yuan is None:
        return None
    return (yuan / _ONE_YI).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _dec(value: Any) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str) and value.strip():
        return Decimal(value.strip())
    return None


def _require_exact_nonneg_int(obj: Mapping[str, Any], key: str, ctx: str) -> int:
    val = obj.get(key)
    if type(val) is not int or val < 0:
        raise Stage4Blocked(f"{ctx}: '{key}' must be non-negative int, got {val!r}")
    return val


def _require_optional_decimal_str(obj: Mapping[str, Any], key: str, ctx: str) -> Decimal | None:
    val = obj.get(key)
    if val is None:
        return None
    if not isinstance(val, str) or not val.strip():
        raise Stage4Blocked(f"{ctx}: '{key}' must be null or Decimal string, got {val!r}")
    try:
        dec = Decimal(val.strip())
    except InvalidOperation as exc:
        raise Stage4Blocked(f"{ctx}: '{key}' invalid Decimal string {val!r}") from exc
    if not dec.is_finite():
        raise Stage4Blocked(f"{ctx}: '{key}' must be finite Decimal, got {val!r}")
    return dec


def validate_theme_fund_snapshot_doc(
    doc: Any,
    *,
    expected_trade_date: date,
    expected_catalog_identity: Any | None = None,
    require_pinned_catalog_hash: bool = False,
) -> Mapping[str, Any]:
    """Strictly validate a pinned theme-fund-snapshot document (fail-closed)."""
    if type(expected_trade_date) is not date:
        raise Stage4Blocked("expected_trade_date must be exact date")
    if not isinstance(doc, Mapping):
        raise Stage4Blocked("theme fund snapshot document must be a JSON object")
    if doc.get("schema_version") != THEME_FUND_SNAPSHOT_SCHEMA:
        raise Stage4Blocked(
            f"theme fund snapshot schema_version={doc.get('schema_version')!r} "
            f"!= {THEME_FUND_SNAPSHOT_SCHEMA!r}"
        )
    if doc.get("scope_id") != THEME_FUND_SCOPE_ID:
        raise Stage4Blocked(
            f"theme fund snapshot scope_id={doc.get('scope_id')!r} "
            f"!= {THEME_FUND_SCOPE_ID!r}"
        )
    if doc.get("ranking_universe") != THEME_FUND_RANKING_UNIVERSE_ID:
        raise Stage4Blocked(
            f"theme fund snapshot ranking_universe={doc.get('ranking_universe')!r} "
            f"!= {THEME_FUND_RANKING_UNIVERSE_ID!r}"
        )
    if doc.get("trade_date") != expected_trade_date.isoformat():
        raise Stage4Blocked(
            f"theme fund snapshot trade_date={doc.get('trade_date')!r} "
            f"!= expected {expected_trade_date.isoformat()!r}"
        )
    if doc.get("cross_theme_summable") is not False:
        raise Stage4Blocked("theme fund snapshot must declare cross_theme_summable=false")

    cat_meta = doc.get("official_l1_catalog")
    if not isinstance(cat_meta, Mapping):
        raise Stage4Blocked(
            "theme fund snapshot missing required 'official_l1_catalog' pinning metadata"
        )
    if cat_meta.get("marker_field") != "in_official_l1_catalog":
        raise Stage4Blocked(
            f"theme fund snapshot official_l1_catalog.marker_field="
            f"{cat_meta.get('marker_field')!r} != 'in_official_l1_catalog'"
        )
    if cat_meta.get("source") != "pinned_official_l1_catalog":
        raise Stage4Blocked(
            f"theme fund snapshot official_l1_catalog.source="
            f"{cat_meta.get('source')!r} != 'pinned_official_l1_catalog'"
        )
    cat_subject_count = _require_exact_nonneg_int(
        cat_meta, "catalog_subject_count", "theme_fund_snapshot.official_l1_catalog"
    )
    if cat_subject_count <= 0:
        raise Stage4Blocked(
            "theme fund snapshot official_l1_catalog.catalog_subject_count must be > 0"
        )
    if "row_count" in cat_meta and cat_meta["row_count"] is not None:
        rc = _require_exact_nonneg_int(
            cat_meta, "row_count", "theme_fund_snapshot.official_l1_catalog"
        )
        if rc != cat_subject_count:
            raise Stage4Blocked(
                f"theme fund snapshot official_l1_catalog.row_count ({rc}) "
                f"!= catalog_subject_count ({cat_subject_count})"
            )
    if "content_hash" in cat_meta and cat_meta["content_hash"] is not None:
        ch = cat_meta["content_hash"]
        if not isinstance(ch, str) or _SHA256_RE.fullmatch(ch) is None:
            raise Stage4Blocked(
                f"theme fund snapshot official_l1_catalog.content_hash invalid: {ch!r}"
            )
    elif require_pinned_catalog_hash:
        raise Stage4Blocked(
            "theme fund snapshot official_l1_catalog missing required pinned 'content_hash'"
        )
    if expected_catalog_identity is not None:
        exp_hash = getattr(expected_catalog_identity, "content_hash", None)
        exp_rows = getattr(expected_catalog_identity, "row_count", None)
        exp_ver = getattr(expected_catalog_identity, "snapshot_version", None)
        exp_kind = getattr(expected_catalog_identity, "snapshot_kind", None)
        if require_pinned_catalog_hash and cat_meta.get("content_hash") != exp_hash:
            raise Stage4Blocked(
                f"theme fund snapshot official_l1_catalog.content_hash="
                f"{cat_meta.get('content_hash')!r} != pinned M05 catalog {exp_hash!r}"
            )
        if cat_meta.get("content_hash") is not None and exp_hash is not None:
            if cat_meta["content_hash"] != exp_hash:
                raise Stage4Blocked(
                    f"theme fund snapshot official_l1_catalog.content_hash="
                    f"{cat_meta['content_hash']!r} != pinned M05 catalog {exp_hash!r}"
                )
        if cat_meta.get("row_count") is not None and exp_rows is not None:
            if cat_meta["row_count"] != exp_rows:
                raise Stage4Blocked(
                    f"theme fund snapshot official_l1_catalog.row_count="
                    f"{cat_meta['row_count']!r} != pinned M05 catalog {exp_rows!r}"
                )
        if cat_meta.get("snapshot_version") is not None and exp_ver is not None:
            if cat_meta["snapshot_version"] != exp_ver:
                raise Stage4Blocked(
                    f"theme fund snapshot official_l1_catalog.snapshot_version="
                    f"{cat_meta['snapshot_version']!r} != pinned M05 catalog {exp_ver!r}"
                )
        if cat_meta.get("snapshot_kind") is not None and exp_kind is not None:
            if cat_meta["snapshot_kind"] != exp_kind:
                raise Stage4Blocked(
                    f"theme fund snapshot official_l1_catalog.snapshot_kind="
                    f"{cat_meta['snapshot_kind']!r} != pinned M05 catalog {exp_kind!r}"
                )

    themes = doc.get("themes")
    if not isinstance(themes, Mapping) or not themes:
        raise Stage4Blocked("theme fund snapshot 'themes' must be a non-empty object")

    official_l1_true_count = 0
    for key, entry in themes.items():
        ctx = f"theme_fund_snapshot.themes[{key!r}]"
        if not isinstance(key, str) or not key.strip():
            raise Stage4Blocked(f"{ctx}: subject_key key must be non-empty string")
        if not isinstance(entry, Mapping):
            raise Stage4Blocked(f"{ctx}: entry must be a JSON object")
        if entry.get("subject_key") != key:
            raise Stage4Blocked(f"{ctx}: subject_key field mismatch {entry.get('subject_key')!r}")
        tname = entry.get("theme_name")
        if not isinstance(tname, str) or not tname.strip():
            raise Stage4Blocked(f"{ctx}: theme_name must be non-empty string")
        in_l1 = entry.get("in_official_l1_catalog")
        if type(in_l1) is not bool:
            raise Stage4Blocked(
                f"{ctx}: 'in_official_l1_catalog' must be exact bool, got {in_l1!r}"
            )
        if in_l1:
            official_l1_true_count += 1
        member_count = _require_exact_nonneg_int(entry, "member_count", ctx)
        fund_cov = _require_exact_nonneg_int(entry, "fund_covered_count", ctx)
        inflow_cnt = _require_exact_nonneg_int(entry, "inflow_stock_count", ctx)
        adv_cnt = _require_exact_nonneg_int(entry, "adv_count", ctx)
        dec_cnt = _require_exact_nonneg_int(entry, "dec_count", ctx)
        flat_cnt = _require_exact_nonneg_int(entry, "flat_count", ctx)
        lu_cnt = _require_exact_nonneg_int(entry, "limit_up_count", ctx)
        if fund_cov > member_count:
            raise Stage4Blocked(f"{ctx}: fund_covered_count ({fund_cov}) > member_count ({member_count})")
        if inflow_cnt > fund_cov:
            raise Stage4Blocked(f"{ctx}: inflow_stock_count ({inflow_cnt}) > fund_covered_count ({fund_cov})")
        if adv_cnt + dec_cnt + flat_cnt > member_count:
            raise Stage4Blocked(
                f"{ctx}: adv+dec+flat ({adv_cnt + dec_cnt + flat_cnt}) > member_count ({member_count})"
            )
        if lu_cnt > member_count:
            raise Stage4Blocked(f"{ctx}: limit_up_count ({lu_cnt}) > member_count ({member_count})")
        net_yuan = _require_optional_decimal_str(entry, "tushare_large_net_yuan", ctx)
        if fund_cov > 0 and net_yuan is None:
            raise Stage4Blocked(f"{ctx}: fund_covered_count > 0 requires non-null tushare_large_net_yuan")
        if fund_cov == 0 and net_yuan is not None:
            raise Stage4Blocked(f"{ctx}: fund_covered_count == 0 requires null tushare_large_net_yuan")
        _require_optional_decimal_str(entry, "mean_pct_chg", ctx)

    if official_l1_true_count <= 0:
        raise Stage4Blocked(
            "theme fund snapshot contains zero subjects with in_official_l1_catalog=true"
        )
    if official_l1_true_count > cat_subject_count:
        raise Stage4Blocked(
            f"theme fund snapshot in_official_l1_catalog=true count ({official_l1_true_count}) "
            f"> official_l1_catalog.catalog_subject_count ({cat_subject_count})"
        )

    summary = doc.get("summary")
    if not isinstance(summary, Mapping):
        raise Stage4Blocked("theme fund snapshot missing required 'summary' object")
    sum_total = _require_exact_nonneg_int(summary, "subject_count", "theme_fund_snapshot.summary")
    if sum_total != len(themes):
        raise Stage4Blocked(
            f"theme fund snapshot summary.subject_count ({sum_total}) != len(themes) ({len(themes)})"
        )
    sum_l1 = _require_exact_nonneg_int(
        summary, "official_l1_catalog_subject_count", "theme_fund_snapshot.summary"
    )
    if sum_l1 != official_l1_true_count:
        raise Stage4Blocked(
            f"theme fund snapshot summary.official_l1_catalog_subject_count ({sum_l1}) "
            f"!= actual in_official_l1_catalog=true count ({official_l1_true_count})"
        )
    if "non_official_l1_subject_count" in summary and summary["non_official_l1_subject_count"] is not None:
        sum_non_l1 = _require_exact_nonneg_int(
            summary, "non_official_l1_subject_count", "theme_fund_snapshot.summary"
        )
        if sum_non_l1 != len(themes) - official_l1_true_count:
            raise Stage4Blocked(
                f"theme fund snapshot summary.non_official_l1_subject_count ({sum_non_l1}) "
                f"!= actual non-L1 count ({len(themes) - official_l1_true_count})"
            )
    return doc


def load_theme_fund_snapshot(
    path: Path,
    *,
    expected_trade_date: date,
    expected_sha256: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Read, SHA-verify, and strictly validate a pinned theme-fund-snapshot JSON."""
    snap_path = Path(path)
    if not snap_path.is_file():
        raise Stage4Blocked(f"pinned theme fund snapshot missing: {snap_path}")
    try:
        raw_bytes = snap_path.read_bytes()
    except OSError as exc:
        raise Stage4Blocked(f"failed to read theme fund snapshot {snap_path}: {exc}") from exc
    actual_sha = hashlib.sha256(raw_bytes).hexdigest()
    if expected_sha256 is not None:
        if _SHA256_RE.fullmatch(expected_sha256) is None or actual_sha != expected_sha256:
            raise Stage4Blocked(
                f"theme fund snapshot SHA-256 mismatch: actual={actual_sha} "
                f"expected={expected_sha256}"
            )
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Stage4Blocked(f"theme fund snapshot invalid JSON: {exc}") from exc
    validate_theme_fund_snapshot_doc(parsed, expected_trade_date=expected_trade_date)
    return parsed, actual_sha


@dataclass(frozen=True)
class IndexQuoteRow:
    index_id: str
    index_code: str
    display_name: str
    has_t_day: bool
    last_trade_date: str | None
    open: Decimal | None
    high: Decimal | None
    low: Decimal | None
    close: Decimal | None
    pct_chg_pct: Decimal | None
    ma5: Decimal | None
    ma10: Decimal | None
    ma20: Decimal | None
    bars: tuple[OhlcBar, ...]


@dataclass(frozen=True)
class MarketBreadthSummary:
    advance_count: int
    decline_count: int
    flat_count: int
    known_count: int
    unknown_count: int
    total_count: int
    advance_ratio_pct: Decimal | None
    big_loss_count: int
    big_loss_threshold_pct: Decimal


@dataclass(frozen=True)
class MarketCapitalSummary:
    tushare_large_net_total_yuan: Decimal | None
    tushare_large_net_yi: Decimal | None
    valid_stock_count: int
    missing_stock_count: int


@dataclass(frozen=True)
class ThemeSummaryRow:
    root_code: str
    theme_name: str
    member_count: int
    tushare_large_net_yuan: Decimal | None
    tushare_large_net_yi: Decimal | None
    inflow_stock_ratio_pct: Decimal | None
    adv_count: int
    dec_count: int
    flat_count: int
    adv_ratio_pct: Decimal | None
    mean_pct_chg: Decimal | None
    median_pct_chg: Decimal | None
    big_loss_count: int
    limit_up_count: int | None
    max_streak: int | None


@dataclass(frozen=True)
class LiveMainlineRow:
    root_code: str
    mainline_name: str
    valid_from: str
    tushare_large_net_yi: Decimal | None
    adv_ratio_pct: Decimal | None
    mean_pct_chg: Decimal | None


@dataclass(frozen=True)
class CandidateOverview:
    mapped_hotspot_count: int
    unmapped_hotspot_count: int
    total_hotspot_count: int
    candidate_root_count: int
    evaluated_root_count: int
    live_existing_count: int
    adjudication_decision_count: int


@dataclass(frozen=True)
class M14RecapViewModel:
    trade_date: date
    indices: tuple[IndexQuoteRow, ...]
    breadth: MarketBreadthSummary
    capital: MarketCapitalSummary
    themes_by_capital: tuple[ThemeSummaryRow, ...]
    themes_by_return: tuple[ThemeSummaryRow, ...]
    live_mainlines: tuple[LiveMainlineRow, ...]
    candidate_overview: CandidateOverview
    active_mainline_ruling: MainlineRulingRecord | None = None
    theme_fund_scope: str = THEME_FUND_SCOPE_M07_LEGACY
    theme_fund_subject_count: int = 0
    theme_fund_ranking_universe: str = THEME_FUND_SCOPE_M07_LEGACY
    theme_fund_snapshot_total_subject_count: int = 0


def _compute_ma(bars: Sequence[OhlcBar], window: int) -> Decimal | None:
    if len(bars) < window:
        return None
    tail = bars[-window:]
    avg = sum((b.close for b in tail), Decimal("0")) / Decimal(window)
    return avg.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _compute_pct_chg(bars: Sequence[OhlcBar]) -> Decimal | None:
    if len(bars) < 2:
        return None
    prev_close = bars[-2].close
    curr_close = bars[-1].close
    if prev_close == 0:
        return None
    pct = (curr_close - prev_close) / prev_close * Decimal("100")
    return pct.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_view_model_from_assets(
    *,
    result_set: PostMarketReviewResultSet,
    m02: MarketEnvironmentComposite,
    m05: FixedCandidateSet,
    m07_by_scope: Mapping[str, MarketRecognitionResult],
    m08: MainlineAdjudicationBatchResult,
    rs05_live_records: Sequence[Mapping[str, Any]],
    index_kline_series: Mapping[str, Any] | None = None,
    theme_fund_snapshot: Mapping[str, Any] | None = None,
    mainline_rulings: MainlineRulingsRegistry | None = None,
    mainline_rulings_path: Path | None = None,
) -> M14RecapViewModel:
    """Pure transformation from M14 + pinned slot DTOs into customer ViewModel."""
    if type(result_set) is not PostMarketReviewResultSet:
        raise Stage4Blocked("result_set must be exact PostMarketReviewResultSet")
    trade_date = result_set.trade_date

    # 1. Indices (T-day OHLC from M02; optional pinned historical series cross-checked against M02)
    m02_fields: dict[tuple[str, str], Decimal | None] = {
        (f.index_id, f.field_name): f.value for f in m02.e01.f01_fields
    }
    series_map = (
        index_kline_series.get("indices", {})
        if isinstance(index_kline_series, Mapping)
        else {}
    )
    index_rows: list[IndexQuoteRow] = []
    for idx_id in INDEX_DISPLAY_ORDER:
        code, name = INDEX_DISPLAY_NAMES[idx_id]
        t_open = m02_fields.get((idx_id, "open"))
        t_high = m02_fields.get((idx_id, "high"))
        t_low = m02_fields.get((idx_id, "low"))
        t_close = m02_fields.get((idx_id, "close"))
        t_pct_m02 = m02_fields.get((idx_id, "pct_chg"))
        has_t_day = t_close is not None

        bars_list: list[OhlcBar] = []
        last_td: str | None = trade_date.isoformat() if has_t_day else None
        raw_series = series_map.get(idx_id) if isinstance(series_map, Mapping) else None
        if isinstance(raw_series, Mapping) and isinstance(raw_series.get("bars"), list):
            for raw_bar in raw_series["bars"]:
                bo, bh, bl, bc = (
                    _dec(raw_bar.get("open")),
                    _dec(raw_bar.get("high")),
                    _dec(raw_bar.get("low")),
                    _dec(raw_bar.get("close")),
                )
                if None not in (bo, bh, bl, bc):
                    bars_list.append(
                        OhlcBar(str(raw_bar["trade_date"]), bo, bh, bl, bc)
                    )
            if bars_list:
                last_td = bars_list[-1].trade_date
            # Strictly verify T-day OHLC consistency against M02
            if has_t_day:
                t_bars = [b for b in bars_list if b.trade_date == trade_date.isoformat()]
                if len(t_bars) != 1:
                    raise Stage4Blocked(
                        f"pinned index K-line series missing T-day bar for {idx_id}"
                    )
                tb = t_bars[0]
                for field_name, m02_val, bar_val in (
                    ("open", t_open, tb.open),
                    ("high", t_high, tb.high),
                    ("low", t_low, tb.low),
                    ("close", t_close, tb.close),
                ):
                    if m02_val is not None and bar_val != m02_val:
                        raise Stage4Blocked(
                            f"index K-line T-day {idx_id}.{field_name} mismatch: "
                            f"{bar_val} != M02 {m02_val}"
                        )
        elif has_t_day and None not in (t_open, t_high, t_low, t_close):
            # M02-only mode when no optional multi-day series JSON is supplied:
            # render the exact T-day 1-bar OHLC from M02 (zero synthetic bars).
            bars_list.append(
                OhlcBar(trade_date.isoformat(), t_open, t_high, t_low, t_close)
            )

        bars_tuple = tuple(bars_list)
        pct_chg = (
            t_pct_m02.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if t_pct_m02 is not None
            else (_compute_pct_chg(bars_tuple) if has_t_day else None)
        )
        index_rows.append(
            IndexQuoteRow(
                index_id=idx_id,
                index_code=code,
                display_name=name,
                has_t_day=has_t_day,
                last_trade_date=last_td,
                open=t_open,
                high=t_high,
                low=t_low,
                close=t_close,
                pct_chg_pct=pct_chg,
                ma5=_compute_ma(bars_tuple, 5) if has_t_day else None,
                ma10=_compute_ma(bars_tuple, 10) if has_t_day else None,
                ma20=_compute_ma(bars_tuple, 20) if has_t_day else None,
                bars=bars_tuple,
            )
        )

    # 2. Breadth & Big-Loss (100% M02 e02 & e05)
    e02, e05, e08 = m02.e02, m02.e05, m02.e08
    adv_ratio_dec = _dec(e02.advance_ratio)
    adv_ratio_pct = (
        (adv_ratio_dec * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if adv_ratio_dec is not None
        else None
    )
    breadth = MarketBreadthSummary(
        advance_count=e02.advance_count,
        decline_count=e02.decline_count,
        flat_count=e02.flat_count,
        known_count=e02.known_count,
        unknown_count=e02.unknown_count,
        total_count=e02.total_count,
        advance_ratio_pct=adv_ratio_pct,
        big_loss_count=e05.big_loss_count,
        big_loss_threshold_pct=e05.big_loss_threshold_pct,
    )

    # 3. Capital (100% M02 e08, strictly Tushare 大单资金净额)
    capital = MarketCapitalSummary(
        tushare_large_net_total_yuan=e08.tushare_large_net_total_yuan,
        tushare_large_net_yi=_to_yi(e08.tushare_large_net_total_yuan),
        valid_stock_count=e08.tushare_valid_stock_count,
        missing_stock_count=e08.tushare_missing_stock_count,
    )

    # 4. Themes: single pure scope — NEVER mix snapshot full-member scope with M07 scope.
    #    Ranking/breadth/live-mainline theme rows MUST use ONLY official L1 catalog
    #    subject_keys (explicit boolean marker `in_official_l1_catalog is True` derived
    #    from the pinned official L1 catalog, never name-source string matching).
    theme_rows: list[ThemeSummaryRow] = []
    theme_by_root: dict[str, ThemeSummaryRow] = {}
    if theme_fund_snapshot is not None:
        validate_theme_fund_snapshot_doc(
            theme_fund_snapshot,
            expected_trade_date=trade_date,
            expected_catalog_identity=m05.directory_view.catalog,
        )
        theme_fund_scope = THEME_FUND_SCOPE_ID
        theme_fund_ranking_universe = THEME_FUND_RANKING_UNIVERSE_ID
        theme_fund_snapshot_total_subject_count = len(theme_fund_snapshot["themes"])
        for subject_key, entry in sorted(theme_fund_snapshot["themes"].items()):
            if entry["in_official_l1_catalog"] is not True:
                continue
            member_count = entry["member_count"]
            fund_cov = entry["fund_covered_count"]
            inflow_cnt = entry["inflow_stock_count"]
            adv_cnt = entry["adv_count"]
            dec_cnt = entry["dec_count"]
            flat_cnt = entry["flat_count"]
            pct_valid = entry.get("pct_chg_valid_count")
            if type(pct_valid) is not int:
                pct_valid = adv_cnt + dec_cnt + flat_cnt
            net_yuan = _dec(entry.get("tushare_large_net_yuan"))
            net_yi = _to_yi(net_yuan)
            inflow_pct = (
                (Decimal(inflow_cnt) / Decimal(fund_cov) * Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if fund_cov > 0
                else None
            )
            adv_pct = (
                (Decimal(adv_cnt) / Decimal(pct_valid) * Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if pct_valid > 0
                else None
            )
            raw_mean = _dec(entry.get("mean_pct_chg"))
            mean_ret = (
                raw_mean.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if raw_mean is not None
                else None
            )
            row = ThemeSummaryRow(
                root_code=subject_key,
                theme_name=entry["theme_name"].strip(),
                member_count=member_count,
                tushare_large_net_yuan=net_yuan,
                tushare_large_net_yi=net_yi,
                inflow_stock_ratio_pct=inflow_pct,
                adv_count=adv_cnt,
                dec_count=dec_cnt,
                flat_count=flat_cnt,
                adv_ratio_pct=adv_pct,
                mean_pct_chg=mean_ret,
                median_pct_chg=None,
                big_loss_count=0,
                limit_up_count=entry["limit_up_count"],
                max_streak=None,
            )
            theme_rows.append(row)
            theme_by_root[subject_key] = row
    else:
        theme_fund_scope = THEME_FUND_SCOPE_M07_LEGACY
        theme_fund_ranking_universe = THEME_FUND_SCOPE_M07_LEGACY
        theme_fund_snapshot_total_subject_count = 0
        for root_id, res in sorted(m07_by_scope.items()):
            b2 = res.b2_market_grade
            ev = res.evidence_bundle
            name = (b2.root_name.strip() if b2 and b2.root_name and b2.root_name.strip() else root_id)
            if ev is None:
                continue
            k1, k3, k4, k6 = (
                ev.k1_limit_up_echelon,
                ev.k3_breadth,
                ev.k4_capital_participation,
                ev.k6_relative_performance,
            )
            net_yuan = _dec(k4.tushare_large_net_sum_yuan)
            net_yi = _to_yi(net_yuan)
            inflow_r = _dec(k4.tushare_inflow_stock_ratio)
            inflow_pct = (
                (inflow_r * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if inflow_r is not None
                else None
            )
            adv_r = _dec(k3.adv_ratio)
            adv_pct = (
                (adv_r * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if adv_r is not None
                else None
            )
            mean_ret = _dec(k6.scope_return_mean)
            med_ret = _dec(k6.scope_return_median)
            scale = Decimal("100") if k6.return_unit is ReturnUnit.RATIO else Decimal("1")
            if mean_ret is not None:
                mean_ret = (mean_ret * scale).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if med_ret is not None:
                med_ret = (med_ret * scale).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            row = ThemeSummaryRow(
                root_code=root_id,
                theme_name=name,
                member_count=k3.total_count,
                tushare_large_net_yuan=net_yuan,
                tushare_large_net_yi=net_yi,
                inflow_stock_ratio_pct=inflow_pct,
                adv_count=k3.adv_count,
                dec_count=k3.dec_count,
                flat_count=k3.flat_count,
                adv_ratio_pct=adv_pct,
                mean_pct_chg=mean_ret,
                median_pct_chg=med_ret,
                big_loss_count=k3.big_loss_count,
                limit_up_count=k1.limit_up_count,
                max_streak=k1.max_streak,
            )
            theme_rows.append(row)
            theme_by_root[root_id] = row

    themes_by_capital = tuple(
        sorted(
            (t for t in theme_rows if t.tushare_large_net_yuan is not None and t.member_count > 0),
            key=lambda t: (-t.tushare_large_net_yuan, t.root_code),
        )
    )
    themes_by_return = tuple(
        sorted(
            (t for t in theme_rows if t.mean_pct_chg is not None and t.adv_ratio_pct is not None and t.member_count >= 5),
            key=lambda t: (-t.mean_pct_chg, -t.adv_ratio_pct, t.root_code),
        )
    )

    # 5. Live mainlines (100% RS-05 live records anchored in M14)
    live_rows: list[LiveMainlineRow] = []
    for rec in sorted(
        (r for r in rs05_live_records if r.get("is_live") is True),
        key=lambda r: str(r.get("root_id", "")),
    ):
        r_code = str(rec["root_id"])
        matched = theme_by_root.get(r_code)
        live_rows.append(
            LiveMainlineRow(
                root_code=r_code,
                mainline_name=str(rec["mainline_name"]),
                valid_from=str(rec["valid_from"]),
                tushare_large_net_yi=matched.tushare_large_net_yi if matched else None,
                adv_ratio_pct=matched.adv_ratio_pct if matched else None,
                mean_pct_chg=matched.mean_pct_chg if matched else None,
            )
        )

    # 6. Candidate overview (100% M05 + M08)
    mapped_hotspots = sum(len(c.aggregation_evidence.raw_hotspot_refs) for c in m05.candidates)
    unmapped_hotspots = len(m05.unmapped_hotspots)
    live_existing_count = len(result_set.formal_history_anchors.full_market_live_anchor.verified_live_mainline_ids)
    overview = CandidateOverview(
        mapped_hotspot_count=mapped_hotspots,
        unmapped_hotspot_count=unmapped_hotspots,
        total_hotspot_count=mapped_hotspots + unmapped_hotspots,
        candidate_root_count=len(m05.candidates),
        evaluated_root_count=len(m07_by_scope),
        live_existing_count=live_existing_count,
        adjudication_decision_count=len(m08.decisions),
    )

    # 7. Versioned mainline rulings (kept strictly separate from RS-05 live records)
    rulings_registry = (
        mainline_rulings
        if mainline_rulings is not None
        else load_mainline_rulings(mainline_rulings_path or DEFAULT_MAINLINE_RULINGS_PATH)
    )
    active_ruling = select_active_ruling(rulings_registry, trade_date)

    return M14RecapViewModel(
        trade_date=trade_date,
        indices=tuple(index_rows),
        breadth=breadth,
        capital=capital,
        themes_by_capital=themes_by_capital,
        themes_by_return=themes_by_return,
        live_mainlines=tuple(live_rows),
        candidate_overview=overview,
        active_mainline_ruling=active_ruling,
        theme_fund_scope=theme_fund_scope,
        theme_fund_subject_count=len(theme_rows),
        theme_fund_ranking_universe=theme_fund_ranking_universe,
        theme_fund_snapshot_total_subject_count=(
            theme_fund_snapshot_total_subject_count
            if theme_fund_snapshot is not None
            else len(theme_rows)
        ),
    )


def load_view_model_from_m14(
    service: Any,
    *,
    cw_ref: str,
    trade_date: date,
    cutoff_at: datetime,
    run_id: str,
    correlation_id: str,
    purpose: str,
    index_kline_series_path: Path | None = None,
    theme_fund_snapshot_path: Path | None = None,
    expected_theme_fund_snapshot_sha256: str | None = None,
    mainline_rulings_path: Path = DEFAULT_MAINLINE_RULINGS_PATH,
) -> tuple[M14RecapViewModel, dict[str, Any]]:
    """Read M14 CW + its manifest pinned slots + RS-05 via M12Service only."""
    ctx = make_context(
        REG.M13_M12_PRINCIPAL,
        run_id=run_id,
        correlation_id=correlation_id,
        trade_date=trade_date,
        cutoff_at=cutoff_at,
        purpose=purpose,
    )
    cw_read = read_cw(service, ctx, cw_ref)
    rs: PostMarketReviewResultSet = cw_read.payload_view
    if type(rs) is not PostMarketReviewResultSet:
        raise Stage4Blocked("CW payload is not PostMarketReviewResultSet")
    if rs.trade_date != trade_date:
        raise Stage4Blocked(f"CW trade_date {rs.trade_date} != requested {trade_date}")

    core = {
        "category": AssetCategory.CORE_AUTHORITATIVE,
        "authority": AuthorityClass.CORE_AUTHORITATIVE_RESEARCH,
    }
    m02_payload: MarketEnvironmentComposite | None = None
    m05_payload: FixedCandidateSet | None = None
    m07_by_scope: dict[str, MarketRecognitionResult] = {}
    m08_payload: MainlineAdjudicationBatchResult | None = None

    for rec in rs.result_set_manifest:
        if not rec.pinned_version_ref:
            continue
        if rec.node_id == "M02_MARKET_ENVIRONMENT":
            read = read_pinned_checked(
                service, ctx, rec.pinned_version_ref, **core,
                producer="M02", kind="MARKET_ENVIRONMENT_COMPOSITE",
                expected_digest=rec.upstream_content_digest,
            )
            m02_payload = read.payload_view
        elif rec.node_id == "M05_FIXED_CANDIDATES":
            read = read_pinned_checked(
                service, ctx, rec.pinned_version_ref, **core,
                producer="M05", kind="FIXED_CANDIDATE_SET",
                expected_digest=rec.upstream_content_digest,
            )
            m05_payload = read.payload_view
        elif rec.node_id == "M07_MARKET_RECOGNITION":
            read = read_pinned_checked(
                service, ctx, rec.pinned_version_ref, **core,
                producer="M07", kind="MARKET_RECOGNITION_RESULT",
                expected_digest=rec.upstream_content_digest,
            )
            m07_by_scope[rec.target_scope_key] = read.payload_view
        elif rec.node_id == "M08_MAINLINE_ADJUDICATION":
            read = read_pinned_checked(
                service, ctx, rec.pinned_version_ref, **core,
                producer="M08", kind="MAINLINE_ESTABLISHMENT_ADJUDICATION",
                expected_digest=rec.upstream_content_digest,
            )
            m08_payload = read.payload_view

    if m02_payload is None or m05_payload is None or m08_payload is None:
        raise Stage4Blocked("M14 result set missing required M02/M05/M08 pinned assets")

    rs05_proj = rs.formal_history_anchors.full_market_live_anchor
    rs05_env = service.read_formal_history_snapshot(
        FormalHistorySnapshotRequest(
            ctx,
            OperationChannel.READ_RS05_SNAPSHOT,
            SnapshotDomain.REGISTRY_LIVE_IDENTITY,
            rs05_proj.requested_snapshot_version,
            trade_date,
        )
    )
    if rs05_env.read_status is not ArtifactStatus.COMPLETE:
        raise Stage4Blocked(f"RS-05 read failed: {rs05_env.read_status}")

    series_doc = None
    if index_kline_series_path is not None:
        if not index_kline_series_path.is_file():
            raise Stage4Blocked(f"pinned index K-line series missing: {index_kline_series_path}")
        series_doc = json.loads(index_kline_series_path.read_text(encoding="utf-8"))

    theme_fund_doc: dict[str, Any] | None = None
    theme_fund_sha: str | None = None
    if theme_fund_snapshot_path is not None:
        theme_fund_doc, theme_fund_sha = load_theme_fund_snapshot(
            theme_fund_snapshot_path,
            expected_trade_date=trade_date,
            expected_sha256=expected_theme_fund_snapshot_sha256,
        )
        validate_theme_fund_snapshot_doc(
            theme_fund_doc,
            expected_trade_date=trade_date,
            expected_catalog_identity=m05_payload.directory_view.catalog,
            require_pinned_catalog_hash=True,
        )
    elif expected_theme_fund_snapshot_sha256 is not None:
        raise Stage4Blocked(
            "expected_theme_fund_snapshot_sha256 supplied without theme_fund_snapshot_path"
        )

    rulings_registry = load_mainline_rulings(mainline_rulings_path)

    vm = build_view_model_from_assets(
        result_set=rs,
        m02=m02_payload,
        m05=m05_payload,
        m07_by_scope=m07_by_scope,
        m08=m08_payload,
        rs05_live_records=rs05_env.records,
        index_kline_series=series_doc,
        theme_fund_snapshot=theme_fund_doc,
        mainline_rulings=rulings_registry,
    )
    active_ruling = vm.active_mainline_ruling
    provenance = {
        "cw_ref": cw_ref,
        "cw_digest": cw_read.descriptor.content_digest,
        "m07_consumed_count": len(m07_by_scope),
        "rs05_snapshot_version": rs05_proj.requested_snapshot_version,
        "index_kline_series_used": series_doc is not None,
        "theme_fund_scope": vm.theme_fund_scope,
        "theme_fund_ranking_universe": vm.theme_fund_ranking_universe,
        "theme_fund_snapshot_used": theme_fund_doc is not None,
        "theme_fund_snapshot_path": str(theme_fund_snapshot_path) if theme_fund_snapshot_path else None,
        "theme_fund_snapshot_sha256": theme_fund_sha,
        "theme_fund_snapshot_schema_version": (
            theme_fund_doc.get("schema_version") if theme_fund_doc else None
        ),
        "theme_fund_snapshot_official_l1_catalog": (
            theme_fund_doc.get("official_l1_catalog") if theme_fund_doc else None
        ),
        "theme_fund_snapshot_subject_count": vm.theme_fund_subject_count,
        "theme_fund_snapshot_total_subject_count": vm.theme_fund_snapshot_total_subject_count,
        "theme_fund_snapshot_excluded_non_l1_count": (
            vm.theme_fund_snapshot_total_subject_count - vm.theme_fund_subject_count
            if theme_fund_doc is not None
            else 0
        ),
        "theme_fund_snapshot_name_source_counts": (
            (theme_fund_doc.get("summary") or {}).get("name_source_counts")
            if theme_fund_doc
            else None
        ),
        "mainline_rulings_path": str(rulings_registry.source_path) if rulings_registry.source_path else None,
        "mainline_rulings_sha256": rulings_registry.content_sha256,
        "active_mainline_ruling_id": active_ruling.ruling_id if active_ruling else None,
        "active_mainline_ruling_effective_date": (
            active_ruling.effective_date.isoformat() if active_ruling else None
        ),
        "active_mainline_ruling_source": active_ruling.source if active_ruling else None,
        "active_mainline_live_recorded": (
            active_ruling.mainline_live_recorded if active_ruling else None
        ),
    }
    return vm, provenance
