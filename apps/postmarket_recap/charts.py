"""Pure inline SVG chart builders for customer post-market recap HTML.

All charts are 100% self-contained inline SVG (zero external links, scripts,
images or fonts), strictly plotting factual data from M14 result sets (and
M02-verified index OHLC series) without inventing business thresholds or
trading signals.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import html as _html
from typing import Sequence

_UP = "#c43025"       # A-share red (up / positive)
_UP_FILL = "#f7d9d5"
_DOWN = "#1d7a4c"     # A-share green (down / negative)
_DOWN_FILL = "#d5eee0"
_FLAT = "#8a8170"
_INK = "#1d1a15"
_INK2 = "#645d50"
_GRID = "#e5dfd2"
_BG = "#fffdf8"
_MA5 = "#c77d19"
_MA10 = "#2563eb"
_MA20 = "#7c3aed"


@dataclass(frozen=True)
class OhlcBar:
    trade_date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal


@dataclass(frozen=True)
class IndexChartInput:
    index_code: str
    display_name: str
    has_t_day: bool
    last_trade_date: str | None
    bars: tuple[OhlcBar, ...]
    t_close: Decimal | None
    pct_chg_pct: Decimal | None


@dataclass(frozen=True)
class ThemeBarItem:
    label: str
    member_count: int
    value: Decimal          # e.g. Tushare large-order net flow in 亿元
    sub_label: str = ""


@dataclass(frozen=True)
class ThemeBreadthReturnItem:
    label: str
    adv_ratio_pct: Decimal  # 0..100
    mean_pct_chg: Decimal   # percent, e.g. +3.08


def _esc(text: object) -> str:
    return _html.escape(str(text), quote=True)


def _moving_average(values: Sequence[Decimal], window: int) -> list[Decimal | None]:
    out: list[Decimal | None] = []
    for idx in range(len(values)):
        if idx + 1 < window:
            out.append(None)
        else:
            chunk = values[idx + 1 - window: idx + 1]
            out.append(sum(chunk, Decimal("0")) / Decimal(window))
    return out


def render_single_index_kline_svg(item: IndexChartInput, *, width: int = 470, height: int = 230) -> str:
    """Render one index Japanese candlestick K-line chart with MA5/MA10/MA20."""
    pad_l, pad_r, pad_t, pad_b = 58, 16, 36, 28
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="{_esc(item.display_name)}日线K线图">',
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="8" fill="{_BG}" stroke="{_GRID}" stroke-width="1"/>',
    ]

    # Header inside SVG
    title_text = f"{item.display_name}（{item.index_code}）"
    parts.append(
        f'<text x="14" y="22" font-size="13" font-weight="700" fill="{_INK}">{_esc(title_text)}</text>'
    )
    if item.has_t_day and item.t_close is not None:
        if item.pct_chg_pct is not None:
            sign = "+" if item.pct_chg_pct > 0 else ""
            color = _UP if item.pct_chg_pct > 0 else (_DOWN if item.pct_chg_pct < 0 else _FLAT)
            badge = f"{item.t_close:.2f}（{sign}{item.pct_chg_pct:.2f}%）"
        else:
            color = _INK
            badge = f"{item.t_close:.2f}"
        parts.append(
            f'<text x="{width - 14}" y="22" text-anchor="end" font-size="12.5" '
            f'font-weight="700" fill="{color}">{_esc(badge)}</text>'
        )
    else:
        note = "当日未更新" + (f"（末行 {item.last_trade_date}）" if item.last_trade_date else "")
        parts.append(
            f'<text x="{width - 14}" y="22" text-anchor="end" font-size="11.5" '
            f'font-weight="600" fill="{_MA5}">{_esc(note)}</text>'
        )

    bars = item.bars
    if not bars:
        parts.append(
            f'<text x="{width / 2:.1f}" y="{height / 2 + 6:.1f}" text-anchor="middle" '
            f'font-size="12.5" fill="{_INK2}">暂无可用日线序列</text>'
        )
        parts.append("</svg>")
        return "".join(parts)

    closes = [b.close for b in bars]
    ma5 = _moving_average(closes, 5)
    ma10 = _moving_average(closes, 10)
    ma20 = _moving_average(closes, 20)

    all_prices: list[float] = []
    for b in bars:
        all_prices.extend([float(b.high), float(b.low)])
    for series in (ma5, ma10, ma20):
        for v in series:
            if v is not None:
                all_prices.append(float(v))

    p_min = min(all_prices)
    p_max = max(all_prices)
    if p_max - p_min < 1e-6:
        p_min -= 1.0
        p_max += 1.0
    margin = (p_max - p_min) * 0.08
    y_min = p_min - margin
    y_max = p_max + margin

    def y_of(price: float) -> float:
        return pad_t + plot_h * (1.0 - (price - y_min) / (y_max - y_min))

    # Horizontal grid lines (4 levels)
    for step in range(4):
        frac = step / 3.0
        pval = y_min + (y_max - y_min) * frac
        yy = y_of(pval)
        parts.append(
            f'<line x1="{pad_l}" y1="{yy:.1f}" x2="{width - pad_r}" y2="{yy:.1f}" '
            f'stroke="{_GRID}" stroke-width="0.8" stroke-dasharray="3,3"/>'
        )
        parts.append(
            f'<text x="{pad_l - 6}" y="{yy + 3.5:.1f}" text-anchor="end" '
            f'font-size="10" fill="{_INK2}">{pval:.1f}</text>'
        )

    n = len(bars)
    slot_w = plot_w / max(n, 1)
    body_w = max(3.0, min(11.0, slot_w * 0.62))

    def x_of(idx: int) -> float:
        return pad_l + slot_w * (idx + 0.5)

    # Candlesticks
    for idx, b in enumerate(bars):
        cx = x_of(idx)
        yo = y_of(float(b.open))
        yc = y_of(float(b.close))
        yh = y_of(float(b.high))
        yl = y_of(float(b.low))
        is_up = b.close >= b.open
        color = _UP if is_up else _DOWN
        fill = _UP_FILL if is_up else _DOWN
        parts.append(
            f'<line x1="{cx:.1f}" y1="{yh:.1f}" x2="{cx:.1f}" y2="{yl:.1f}" '
            f'stroke="{color}" stroke-width="1.2"/>'
        )
        top = min(yo, yc)
        bh = max(1.6, abs(yc - yo))
        parts.append(
            f'<rect x="{cx - body_w / 2:.1f}" y="{top:.1f}" width="{body_w:.1f}" '
            f'height="{bh:.1f}" fill="{fill}" stroke="{color}" stroke-width="1"/>'
        )

    # MA lines (MA5 / MA10 / MA20)
    for series, color in ((ma5, _MA5), (ma10, _MA10), (ma20, _MA20)):
        pts = [
            f"{x_of(i):.1f},{y_of(float(v)):.1f}"
            for i, v in enumerate(series)
            if v is not None
        ]
        if len(pts) >= 2:
            parts.append(
                f'<polyline fill="none" stroke="{color}" stroke-width="1.35" '
                f'points="{" ".join(pts)}"/>'
            )

    # X-axis ticks (first, middle, last)
    tick_indices = sorted({0, n // 2, n - 1})
    for idx in tick_indices:
        cx = x_of(idx)
        lbl = bars[idx].trade_date[5:]  # MM-DD
        parts.append(
            f'<text x="{cx:.1f}" y="{height - 9}" text-anchor="middle" '
            f'font-size="10" fill="{_INK2}">{_esc(lbl)}</text>'
        )

    # Compact MA legend
    lx = pad_l + 6
    ly = pad_t + 11
    for text, color in (("MA5", _MA5), ("MA10", _MA10), ("MA20", _MA20)):
        parts.append(
            f'<line x1="{lx}" y1="{ly - 3}" x2="{lx + 11}" y2="{ly - 3}" '
            f'stroke="{color}" stroke-width="1.6"/>'
        )
        parts.append(
            f'<text x="{lx + 14}" y="{ly}" font-size="9.5" fill="{_INK2}">{text}</text>'
        )
        lx += 48

    parts.append("</svg>")
    return "".join(parts)


def render_market_breadth_svg(
    *,
    advance_count: int,
    flat_count: int,
    decline_count: int,
    big_loss_count: int,
    big_loss_threshold_pct: Decimal,
    width: int = 960,
    height: int = 165,
) -> str:
    """Render full-market advance/flat/decline distribution + big-loss SVG chart."""
    total = max(advance_count + flat_count + decline_count, 1)
    adv_pct = advance_count * 100.0 / total
    flat_pct = flat_count * 100.0 / total
    dec_pct = decline_count * 100.0 / total
    big_pct = big_loss_count * 100.0 / total

    bar_x, bar_y, bar_w, bar_h = 24, 52, width - 48, 30
    w_adv = bar_w * (advance_count / total)
    w_flat = bar_w * (flat_count / total)
    w_dec = max(0.0, bar_w - w_adv - w_flat)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="全市场涨跌分布与大面占比图">',
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="8" fill="{_BG}" stroke="{_GRID}" stroke-width="1"/>',
        f'<text x="24" y="28" font-size="14" font-weight="700" fill="{_INK}">全市场涨跌家数结构（有效样本 {total:,} 只）</text>',
        f'<text x="{width - 24}" y="28" text-anchor="end" font-size="12.5" fill="{_INK2}">'
        f'上涨 {advance_count:,}（{adv_pct:.2f}%） · 平盘 {flat_count:,}（{flat_pct:.2f}%） · 下跌 {decline_count:,}（{dec_pct:.2f}%）</text>',
        f'<rect x="{bar_x}" y="{bar_y}" width="{w_adv:.1f}" height="{bar_h}" fill="{_UP}" rx="4"/>',
        f'<rect x="{bar_x + w_adv:.1f}" y="{bar_y}" width="{w_flat:.1f}" height="{bar_h}" fill="{_FLAT}"/>',
        f'<rect x="{bar_x + w_adv + w_flat:.1f}" y="{bar_y}" width="{w_dec:.1f}" height="{bar_h}" fill="{_DOWN}" rx="4"/>',
    ]
    if w_adv >= 70:
        parts.append(
            f'<text x="{bar_x + w_adv / 2:.1f}" y="{bar_y + 20}" text-anchor="middle" '
            f'font-size="12" font-weight="700" fill="#ffffff">上涨 {adv_pct:.1f}%</text>'
        )
    if w_dec >= 70:
        parts.append(
            f'<text x="{bar_x + w_adv + w_flat + w_dec / 2:.1f}" y="{bar_y + 20}" '
            f'text-anchor="middle" font-size="12" font-weight="700" fill="#ffffff">下跌 {dec_pct:.1f}%</text>'
        )

    # Second bar: big-loss (<= -5%) proportion
    loss_y = 114
    loss_w = max(4.0, bar_w * min(1.0, big_loss_count / total))
    parts.extend([
        f'<text x="24" y="{loss_y - 8}" font-size="12.5" font-weight="600" fill="{_INK}">'
        f'跌幅达到 {abs(big_loss_threshold_pct):g}% 以上个股（大面）：{big_loss_count:,} 只（占有效样本 {big_pct:.2f}%）</text>',
        f'<rect x="{bar_x}" y="{loss_y}" width="{bar_w}" height="18" rx="4" fill="{_GRID}"/>',
        f'<rect x="{bar_x}" y="{loss_y}" width="{loss_w:.1f}" height="18" rx="4" fill="{_DOWN}"/>',
        "</svg>",
    ])
    return "".join(parts)


def render_theme_capital_bar_svg(
    items: Sequence[ThemeBarItem],
    *,
    title: str = "活跃题材 Tushare 大单资金净额排行（亿元）",
    footer_note: str = "口径：Tushare 大单资金净额（元折亿元，保留两位小数）",
    width: int = 960,
) -> str:
    """Horizontal bar chart of top themes by Tushare large-order net flow (亿元)."""
    row_h = 28
    pad_t, pad_b, pad_l, pad_r = 46, 36, 190, 96
    n = len(items)
    height = max(140, pad_t + pad_b + n * row_h)
    plot_w = width - pad_l - pad_r

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="{_esc(title)}">',
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="8" fill="{_BG}" stroke="{_GRID}" stroke-width="1"/>',
        f'<text x="20" y="26" font-size="14" font-weight="700" fill="{_INK}">{_esc(title)}</text>',
        f'<text x="{width - 20}" y="26" text-anchor="end" font-size="11.5" fill="{_INK2}">'
        f'各题材成员存在重叠，跨题材不可加总</text>',
    ]
    if not items:
        parts.append(
            f'<text x="{width / 2:.1f}" y="{height / 2:.1f}" text-anchor="middle" '
            f'font-size="12.5" fill="{_INK2}">暂无可展示题材资金数据</text></svg>'
        )
        return "".join(parts)

    vals = [float(x.value) for x in items]
    max_pos = max([0.0] + [v for v in vals if v > 0])
    min_neg = min([0.0] + [v for v in vals if v < 0])
    span = max(max_pos - min_neg, 1e-6)
    zero_x = pad_l + plot_w * (abs(min_neg) / span)

    parts.append(
        f'<line x1="{zero_x:.1f}" y1="{pad_t - 6}" x2="{zero_x:.1f}" '
        f'y2="{height - pad_b + 4}" stroke="{_INK2}" stroke-width="1"/>'
    )

    for idx, item in enumerate(items):
        cy = pad_t + idx * row_h + row_h / 2
        val = float(item.value)
        bar_len = abs(val) / span * plot_w
        if val >= 0:
            bx = zero_x
            color = _UP
            val_x = bx + bar_len + 6
            anchor = "start"
            sign = "+"
        else:
            bx = zero_x - bar_len
            color = _DOWN
            val_x = bx - 6
            anchor = "end"
            sign = ""
        name_txt = f"{item.label}（{item.member_count}只）"
        parts.append(
            f'<text x="{pad_l - 10}" y="{cy + 4:.1f}" text-anchor="end" '
            f'font-size="12" fill="{_INK}">{_esc(name_txt)}</text>'
        )
        parts.append(
            f'<rect x="{bx:.1f}" y="{cy - 8:.1f}" width="{max(2.0, bar_len):.1f}" '
            f'height="16" rx="3" fill="{color}" opacity="0.88"/>'
        )
        parts.append(
            f'<text x="{val_x:.1f}" y="{cy + 4:.1f}" text-anchor="{anchor}" '
            f'font-size="11.5" font-weight="700" fill="{color}">{sign}{item.value:.2f} 亿</text>'
        )

    parts.append(
        f'<text x="20" y="{height - 12}" font-size="11" fill="{_INK2}">'
        f'{_esc(footer_note)}</text></svg>'
    )
    return "".join(parts)


def render_theme_breadth_return_svg(
    items: Sequence[ThemeBreadthReturnItem],
    *,
    title: str = "活跃题材上涨比例与当日均涨幅对比",
    width: int = 960,
) -> str:
    """Dual-column SVG showing breadth (%) and average daily return (%) per theme."""
    row_h = 26
    pad_t, pad_b, pad_l, mid_gap, pad_r = 46, 26, 175, 42, 76
    n = len(items)
    height = max(140, pad_t + pad_b + n * row_h)
    half_w = (width - pad_l - mid_gap - pad_r) / 2.0
    col1_x = pad_l
    col2_x = pad_l + half_w + mid_gap

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" aria-label="{_esc(title)}">',
        f'<rect x="0" y="0" width="{width}" height="{height}" rx="8" fill="{_BG}" stroke="{_GRID}" stroke-width="1"/>',
        f'<text x="20" y="26" font-size="14" font-weight="700" fill="{_INK}">{_esc(title)}</text>',
        f'<text x="{col1_x:.1f}" y="40" font-size="11" fill="{_INK2}">成员上涨比例（0%–100%）</text>',
        f'<text x="{col2_x:.1f}" y="40" font-size="11" fill="{_INK2}">成员当日均涨幅（%）</text>',
    ]
    if not items:
        parts.append(
            f'<text x="{width / 2:.1f}" y="{height / 2:.1f}" text-anchor="middle" '
            f'font-size="12.5" fill="{_INK2}">暂无可展示题材宽度数据</text></svg>'
        )
        return "".join(parts)

    max_abs_ret = max([1.0] + [abs(float(x.mean_pct_chg)) for x in items])
    for idx, item in enumerate(items):
        cy = pad_t + idx * row_h + row_h / 2
        parts.append(
            f'<text x="{pad_l - 10}" y="{cy + 4:.1f}" text-anchor="end" '
            f'font-size="12" fill="{_INK}">{_esc(item.label)}</text>'
        )
        # Breadth bar (0..100%)
        bw = max(2.0, min(half_w, half_w * (float(item.adv_ratio_pct) / 100.0)))
        parts.append(
            f'<rect x="{col1_x:.1f}" y="{cy - 7:.1f}" width="{half_w:.1f}" height="14" rx="3" fill="{_GRID}"/>'
        )
        parts.append(
            f'<rect x="{col1_x:.1f}" y="{cy - 7:.1f}" width="{bw:.1f}" height="14" rx="3" fill="{_MA5}" opacity="0.85"/>'
        )
        parts.append(
            f'<text x="{col1_x + half_w + 5:.1f}" y="{cy + 4:.1f}" font-size="11" fill="{_INK}">'
            f'{item.adv_ratio_pct:.1f}%</text>'
        )
        # Return bar
        ret_f = float(item.mean_pct_chg)
        rw = max(2.0, min(half_w, half_w * (abs(ret_f) / max_abs_ret)))
        rcolor = _UP if ret_f >= 0 else _DOWN
        sign = "+" if ret_f > 0 else ""
        parts.append(
            f'<rect x="{col2_x:.1f}" y="{cy - 7:.1f}" width="{half_w:.1f}" height="14" rx="3" fill="{_GRID}"/>'
        )
        parts.append(
            f'<rect x="{col2_x:.1f}" y="{cy - 7:.1f}" width="{rw:.1f}" height="14" rx="3" fill="{rcolor}" opacity="0.85"/>'
        )
        parts.append(
            f'<text x="{col2_x + half_w + 5:.1f}" y="{cy + 4:.1f}" font-size="11" '
            f'font-weight="700" fill="{rcolor}">{sign}{item.mean_pct_chg:.2f}%</text>'
        )

    parts.append("</svg>")
    return "".join(parts)
