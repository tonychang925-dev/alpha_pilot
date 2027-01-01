"""Customer-facing visual HTML renderer for post-market recap.

Renders ``M14RecapViewModel`` into a self-contained, result-only visual HTML
report aligned with client recap standards:
- 100% inline CSS & inline SVG charts (zero external resources / scripts).
- Result-only: zero internal JSON, zero internal limitation/audit blocks,
  zero internal engineering terminology.
- Tony's closed rulings verbatim:
  - Capital flow always labeled「Tushare 大单资金净额」, never「主力净流入」.
  - Cross-theme member overlap explicitly noted「各题材成员存在重叠，跨题材不可加总」.
  - Big-loss threshold strictly ≤ -5%.
  - Missing T-day indices marked「当日未更新」, never backfilled or zeroed.
  - No invented scores, thresholds, or trading advice.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import html as _html
from typing import Sequence

from apps.postmarket_recap.charts import (
    IndexChartInput,
    ThemeBarItem,
    ThemeBreadthReturnItem,
    render_market_breadth_svg,
    render_single_index_kline_svg,
    render_theme_breadth_return_svg,
    render_theme_capital_bar_svg,
)
from apps.postmarket_recap.consumer import M14RecapViewModel
from apps.postmarket_recap.redaction import (
    RedactionAuditResult,
    assert_client_html_clean,
    audit_client_html,
)
from runtime.e2e_stage4_adapters import THEME_FUND_SCOPE_ID

_WEEKDAYS_ZH = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


@dataclass(frozen=True)
class RenderedClientRecap:
    html_text: str
    html_bytes: bytes
    html_sha256: str
    audit: RedactionAuditResult
    redacted_theme_labels: tuple[dict[str, str], ...] = ()


def _safe_theme_display_label(
    theme_name: str,
    root_code: str,
    redacted_sink: dict[str, dict[str, str]],
) -> str:
    """Keep redaction gate unrelaxed while preventing false-positive market concept collisions."""
    check = audit_client_html(f"<svg></svg><p>{theme_name}</p>", require_charts=True)
    if not check.passed and all(
        v.startswith("internal_pattern:internal_repo_or_agent:") for v in check.violations
    ):
        safe_label = f"题材 {root_code}"
        redacted_sink[root_code] = {
            "subject_key": root_code,
            "display_label": safe_label,
            "matched_rule": "internal_pattern:internal_repo_or_agent",
        }
        return safe_label
    return theme_name


def _esc(val: object) -> str:
    return _html.escape(str(val), quote=True)


def _fmt_dec(val: Decimal | None, digits: int = 2, *, signed: bool = False, suffix: str = "") -> str:
    if val is None:
        return "—"
    sign = "+" if (signed and val > 0) else ""
    return f"{sign}{val:.{digits}f}{suffix}"


def _cls_sign(val: Decimal | None) -> str:
    if val is None:
        return ""
    if val > 0:
        return "up"
    if val < 0:
        return "down"
    return ""


_CSS = """
*{box-sizing:border-box}
:root{
  --bg:#f7f4ee;--surface:#fffdf8;--surface2:#f1ece1;--ink:#1d1a15;--ink2:#5c564a;--line:#ddd4c2;
  --up:#b3271e;--up-soft:#f9e9e4;--down:#1e7a4f;--down-soft:#e6f2ea;
  --gold:#9a6b1f;--gold-soft:#f6ecd4;--accent:#8c2f1b;
  --shadow:0 1px 2px rgba(40,30,10,.06),0 8px 24px rgba(40,30,10,.05);
}
html{scroll-behavior:smooth}
body{
  margin:0;background:var(--bg);color:var(--ink);
  font-family:"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans SC",-apple-system,sans-serif;
  font-size:15px;line-height:1.65;-webkit-font-smoothing:antialiased;
}
.wrap{max-width:1060px;margin:0 auto;padding:0 18px 64px}
.num{font-variant-numeric:tabular-nums;white-space:nowrap}
.up{color:var(--up);font-weight:700}.down{color:var(--down);font-weight:700}
header{padding:28px 0 8px}
.date-row{display:flex;flex-wrap:wrap;align-items:baseline;gap:10px 16px}
h1{font-weight:900;font-size:clamp(28px,5vw,40px);margin:0;letter-spacing:.02em}
.date-tag{font-size:14px;color:var(--ink2)}
.date-tag b{color:var(--ink)}
.lede{margin:10px 0 0;max-width:52em;font-size:15.5px;color:var(--ink)}
.kpis{display:grid;grid-template-columns:repeat(2,1fr);gap:10px;margin:20px 0 4px}
@media(min-width:780px){.kpis{grid-template-columns:repeat(5,1fr)}}
.kpi{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:12px 14px;box-shadow:var(--shadow)}
.kpi .k-label{font-size:12px;color:var(--ink2)}
.kpi .k-value{font-weight:800;font-size:22px;line-height:1.25;margin-top:3px}
.kpi .k-sub{font-size:12px;color:var(--ink2);margin-top:2px}
nav.toc{
  position:sticky;top:0;z-index:20;margin:18px -18px 0;padding:8px 18px;
  background:rgba(247,244,238,.94);border-bottom:1px solid var(--line);
  display:flex;gap:8px;overflow-x:auto;
}
nav.toc a{
  flex:0 0 auto;display:inline-flex;align-items:center;min-height:34px;padding:4px 14px;
  border:1px solid var(--line);border-radius:999px;background:var(--surface);
  color:var(--ink);text-decoration:none;font-size:13.5px;font-weight:500;
}
section{margin-top:34px;scroll-margin-top:60px}
.sec-head{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 14px;border-bottom:2px solid var(--ink);padding-bottom:8px;margin-bottom:14px}
.sec-no{font-weight:900;color:var(--accent);font-size:15px}
h2{font-weight:700;font-size:22px;margin:0}
.sec-note{font-size:13px;color:var(--ink2)}
.kline-grid{display:grid;grid-template-columns:1fr;gap:12px;margin-top:14px}
@media(min-width:780px){.kline-grid{grid-template-columns:repeat(2,1fr)}}
.chart-box{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:10px;box-shadow:var(--shadow);margin-top:12px}
.table-scroll{overflow-x:auto;border-radius:10px;margin-top:12px}
table.data{width:100%;border-collapse:collapse;background:var(--surface);border:1px solid var(--line);border-radius:10px;overflow:hidden;box-shadow:var(--shadow)}
table.data th,table.data td{padding:9px 11px;font-size:13.5px;border-bottom:1px solid var(--line);text-align:right}
table.data th{font-size:12.5px;color:var(--ink2);font-weight:600;background:var(--surface2);white-space:nowrap}
table.data td:first-child,table.data th:first-child{text-align:left;font-weight:600}
table.data tr:last-child td{border-bottom:0}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:600;background:var(--gold-soft);color:var(--gold)}
.pill-active{background:var(--up-soft);color:var(--up)}
.pill-inactive{background:var(--surface2);color:var(--ink2)}
.ruling-card{margin-top:12px;padding:16px 18px;border-radius:10px;background:var(--surface);border:1px solid var(--line);border-left:4px solid var(--accent);box-shadow:var(--shadow)}
.ruling-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;margin-bottom:8px}
.ruling-title{font-weight:800;font-size:16px;color:var(--ink)}
.ruling-quote{margin:0;font-size:15px;font-weight:600;color:var(--ink)}
.ruling-meta{display:flex;flex-wrap:wrap;gap:8px 14px;margin-top:10px;font-size:13.5px;color:var(--ink2)}
.ruling-meta b{color:var(--ink)}
.ruling-sep{margin-top:10px;padding-top:8px;border-top:1px dashed var(--line);font-size:12.5px;color:var(--ink2)}
.sub-head{margin:18px 0 4px;font-size:15px;font-weight:700;color:var(--ink)}
.note-box{margin-top:12px;padding:10px 14px;border-radius:8px;background:var(--surface2);font-size:13px;color:var(--ink2)}
footer{margin-top:42px;border-top:1px solid var(--line);padding-top:14px;font-size:12.5px;color:var(--ink2)}
"""


def render_client_recap_html(
    vm: M14RecapViewModel,
    *,
    top_n_themes: int = 15,
    extra_redaction_terms: Sequence[str] = (),
) -> RenderedClientRecap:
    """Render customer-facing visual HTML from ``M14RecapViewModel`` and audit it."""
    td = vm.trade_date
    wd = _WEEKDAYS_ZH[td.weekday()]
    date_zh = f"{td.year} 年 {td.month:02d} 月 {td.day:02d} 日 · {wd}"

    sse = next((x for x in vm.indices if x.index_code == "000001"), None)
    sse_val = _fmt_dec(sse.close, 2) if sse else "—"
    sse_sub = (
        f"当日涨跌 {_fmt_dec(sse.pct_chg_pct, 2, signed=True, suffix='%')}"
        if (sse and sse.pct_chg_pct is not None)
        else (f"开 {_fmt_dec(sse.open, 2)} / 高 {_fmt_dec(sse.high, 2)}" if sse and sse.has_t_day else "当日未更新")
    )

    b = vm.breadth
    cap = vm.capital
    adv_pct_str = _fmt_dec(b.advance_ratio_pct, 2, suffix="%")
    cap_yi_str = _fmt_dec(cap.tushare_large_net_yi, 2, signed=True, suffix=" 亿")

    lede = (
        f"全市场有效样本 {b.known_count:,} 只：上涨 {b.advance_count:,} 只（{adv_pct_str}）、"
        f"下跌 {b.decline_count:,} 只、平盘 {b.flat_count:,} 只，"
        f"跌幅达到 {abs(b.big_loss_threshold_pct):g}% 以上 {b.big_loss_count:,} 只；"
        f"全市场 Tushare 大单资金净额 {cap_yi_str}（覆盖 {cap.valid_stock_count:,} 只）。"
    )
    active_ruling = vm.active_mainline_ruling
    if active_ruling is not None:
        ruling_parts: list[str] = []
        for am in active_ruling.active_mainlines:
            anchors_fmt = "/".join(f"{a.name}（{a.stock_code}）" for a in am.anchors)
            role_label = (
                "正式主线且为唯一活跃主线"
                if am.status == "formal_sole_active"
                else "正式活跃主线"
            )
            ruling_parts.append(f"{am.mainline_name}为{role_label}（双锚：{anchors_fmt}）")
        lede += (
            f"主线口径（{active_ruling.effective_date.isoformat()} 起生效）："
            f"{'、'.join(ruling_parts)}；{active_ruling.other_mainlines_statement}。"
        )

    # Index table rows + K-line SVGs
    index_tr: list[str] = []
    kline_cards: list[str] = []
    for idx in vm.indices:
        if idx.has_t_day:
            pct_cls = _cls_sign(idx.pct_chg_pct)
            status_cell = f'<span class="num {pct_cls}">{_fmt_dec(idx.pct_chg_pct, 2, signed=True, suffix="%")}</span>'
            index_tr.append(
                f"<tr><td>{_esc(idx.display_name)} <span style='color:var(--ink2);font-weight:400'>{_esc(idx.index_code)}</span></td>"
                f"<td class='num'>{_fmt_dec(idx.close, 3)}</td>"
                f"<td>{status_cell}</td>"
                f"<td class='num'>{_fmt_dec(idx.open, 3)}</td>"
                f"<td class='num'>{_fmt_dec(idx.high, 3)}</td>"
                f"<td class='num'>{_fmt_dec(idx.low, 3)}</td>"
                f"<td class='num'>{_fmt_dec(idx.ma5, 2)}</td>"
                f"<td class='num'>{_fmt_dec(idx.ma10, 2)}</td>"
                f"<td class='num'>{_fmt_dec(idx.ma20, 2)}</td></tr>"
            )
            kline_cards.append(
                '<div class="chart-box" style="margin-top:0">'
                + render_single_index_kline_svg(
                    IndexChartInput(
                        index_code=idx.index_code,
                        display_name=idx.display_name,
                        has_t_day=idx.has_t_day,
                        last_trade_date=idx.last_trade_date,
                        bars=idx.bars,
                        t_close=idx.close,
                        pct_chg_pct=idx.pct_chg_pct,
                    )
                )
                + "</div>"
            )
        else:
            note = "当日未更新" + (f"（末行 {idx.last_trade_date}）" if idx.last_trade_date else "")
            index_tr.append(
                f"<tr><td>{_esc(idx.display_name)} <span style='color:var(--ink2);font-weight:400'>{_esc(idx.index_code)}</span></td>"
                f"<td colspan='8' style='text-align:left'><span class='pill'>{_esc(note)}</span></td></tr>"
            )

    breadth_svg = render_market_breadth_svg(
        advance_count=b.advance_count,
        flat_count=b.flat_count,
        decline_count=b.decline_count,
        big_loss_count=b.big_loss_count,
        big_loss_threshold_pct=b.big_loss_threshold_pct,
    )

    redacted_themes_map: dict[str, dict[str, str]] = {}
    is_snapshot_full = vm.theme_fund_scope == THEME_FUND_SCOPE_ID

    top_cap = vm.themes_by_capital[:top_n_themes]
    cap_bar_svg = render_theme_capital_bar_svg(
        [
            ThemeBarItem(
                label=_safe_theme_display_label(t.theme_name, t.root_code, redacted_themes_map),
                member_count=t.member_count,
                value=t.tushare_large_net_yi if t.tushare_large_net_yi is not None else Decimal("0"),
            )
            for t in top_cap
        ],
        footer_note=(
            "口径：官方一级题材 · 当日题材全成员 · Tushare 大单资金净额（元折亿元，保留两位小数）"
            if is_snapshot_full
            else "口径：Tushare 大单资金净额（元折亿元，保留两位小数）"
        ),
    )
    cap_table_rows: list[str] = []
    for t in top_cap:
        c_cls = _cls_sign(t.tushare_large_net_yi)
        r_cls = _cls_sign(t.mean_pct_chg)
        disp_name = _safe_theme_display_label(t.theme_name, t.root_code, redacted_themes_map)
        cap_table_rows.append(
            f"<tr><td>{_esc(disp_name)}</td>"
            f"<td class='num'>{t.member_count}</td>"
            f"<td class='num {c_cls}'>{_fmt_dec(t.tushare_large_net_yi, 2, signed=True)}</td>"
            f"<td class='num'>{_fmt_dec(t.inflow_stock_ratio_pct, 1, suffix='%')}</td>"
            f"<td class='num'>{t.adv_count} / {t.dec_count}</td>"
            f"<td class='num {r_cls}'>{_fmt_dec(t.mean_pct_chg, 2, signed=True, suffix='%')}</td>"
            f"<td class='num'>{t.limit_up_count if t.limit_up_count is not None else '—'}</td></tr>"
        )

    top_ret = vm.themes_by_return[:top_n_themes]
    ret_svg = render_theme_breadth_return_svg(
        [
            ThemeBreadthReturnItem(
                label=_safe_theme_display_label(t.theme_name, t.root_code, redacted_themes_map),
                adv_ratio_pct=t.adv_ratio_pct if t.adv_ratio_pct is not None else Decimal("0"),
                mean_pct_chg=t.mean_pct_chg if t.mean_pct_chg is not None else Decimal("0"),
            )
            for t in top_ret
        ]
    )

    has_live_metrics = any(
        ml.tushare_large_net_yi is not None
        or ml.adv_ratio_pct is not None
        or ml.mean_pct_chg is not None
        for ml in vm.live_mainlines
    )
    active_ruling_names = (
        {am.mainline_name for am in active_ruling.active_mainlines}
        if active_ruling is not None
        else set()
    )

    def _live_status_label(mainline_name: str) -> str:
        if active_ruling is None:
            return "在位主线（沿用已确认状态）"
        if mainline_name in active_ruling_names:
            return "正式主线 · 当前活跃"
        if active_ruling.other_mainlines_state == "not_faded_inactive":
            return "未退潮，当前不活跃（既有在位主线）"
        if active_ruling.other_mainlines_state == "faded":
            return "已退潮（既有在位主线）"
        return "在位主线（沿用已确认状态）"

    ruling_card_html = ""
    if active_ruling is not None:
        am_blocks: list[str] = []
        for am in active_ruling.active_mainlines:
            anchors_fmt = "/".join(f"{a.name}（{a.stock_code}）" for a in am.anchors)
            badge = (
                "正式主线 · 唯一活跃主线"
                if am.status == "formal_sole_active"
                else "正式活跃主线"
            )
            am_blocks.append(
                f'<span><b>主线：</b>{_esc(am.mainline_name)} '
                f'<span class="pill pill-active">{_esc(badge)}</span></span>'
                f'<span><b>双锚：</b>{_esc(anchors_fmt)}</span>'
            )
        sep_note = (
            "口径分离说明：本裁定为投研负责人最新正式主线口径，独立于下方既有在位主线列表单独标注，"
            "不混写进下方既有在位主线记录，亦不表示已完成底层主线登记库同步。"
            if not active_ruling.mainline_live_recorded
            else "口径说明：本裁定为投研负责人最新正式主线口径，独立标注于既有在位主线列表上方。"
        )
        ruling_card_html = (
            '<div class="ruling-card">'
            '<div class="ruling-head">'
            '<span class="ruling-title">正式主线最新裁定口径</span>'
            f'<span class="pill">{_esc(active_ruling.effective_date.isoformat())} 起生效 · 投研负责人裁定</span>'
            "</div>"
            f'<p class="ruling-quote">{_esc(active_ruling.ruling_text)}</p>'
            '<div class="ruling-meta">'
            f"{''.join(am_blocks)}"
            f'<span><b>其余主线口径：</b>{_esc(active_ruling.other_mainlines_statement)}</span>'
            "</div>"
            f'<div class="ruling-sep">{_esc(sep_note)}</div>'
            "</div>\n"
            '<h3 class="sub-head">既有已确认在位主线列表（与上方最新裁定分开标注）</h3>\n'
        )

    live_rows_html: list[str] = []
    for ml in vm.live_mainlines:
        status_label = _live_status_label(ml.mainline_name)
        status_pill_cls = (
            "pill pill-active"
            if ml.mainline_name in active_ruling_names
            else ("pill pill-inactive" if active_ruling is not None else "")
        )
        status_cell = (
            f'<span class="{status_pill_cls}">{_esc(status_label)}</span>'
            if status_pill_cls
            else _esc(status_label)
        )
        if has_live_metrics:
            c_cls = _cls_sign(ml.tushare_large_net_yi)
            r_cls = _cls_sign(ml.mean_pct_chg)
            status_td = f"<td>{status_cell}</td>" if active_ruling is not None else ""
            live_rows_html.append(
                f"<tr><td>{_esc(ml.mainline_name)}</td>"
                f"<td class='num'>{_esc(ml.valid_from)}</td>"
                f"<td class='num {c_cls}'>{_fmt_dec(ml.tushare_large_net_yi, 2, signed=True, suffix=' 亿') if ml.tushare_large_net_yi is not None else '—'}</td>"
                f"<td class='num'>{_fmt_dec(ml.adv_ratio_pct, 1, suffix='%') if ml.adv_ratio_pct is not None else '—'}</td>"
                f"<td class='num {r_cls}'>{_fmt_dec(ml.mean_pct_chg, 2, signed=True, suffix='%') if ml.mean_pct_chg is not None else '—'}</td>"
                f"{status_td}</tr>"
            )
        else:
            live_rows_html.append(
                f"<tr><td>{_esc(ml.mainline_name)}</td>"
                f"<td class='num'>{_esc(ml.valid_from)}</td>"
                f"<td>{status_cell}</td></tr>"
            )
    if not live_rows_html:
        colspan = (6 if active_ruling is not None else 5) if has_live_metrics else 3
        live_rows_html.append(
            f"<tr><td colspan='{colspan}' style='text-align:center;color:var(--ink2)'>当前无在位主线记录</td></tr>"
        )
    if has_live_metrics:
        live_thead = (
            "<th>主线名称</th><th>确认生效日</th><th>Tushare 大单资金净额</th><th>成员上涨比</th><th>当日均涨幅</th>"
            + ("<th>当前状态</th>" if active_ruling is not None else "")
        )
    else:
        live_thead = "<th>主线名称</th><th>确认生效日</th><th>当前状态</th>"

    mainlines_toc_label = "主线口径与在位主线" if active_ruling is not None else "在位主线"
    mainlines_sec_title = "主线口径与在位主线一览" if active_ruling is not None else "在位主线一览"
    mainlines_sec_note = (
        "最新正式主线裁定与既有已确认在位主线列表分开呈现"
        if active_ruling is not None
        else "当前已确认在位主线列表"
    )

    capital_sec_note = (
        "官方一级题材口径，成员为当日题材全成员，按当日 Tushare 大单资金净额排序，前 15 名"
        if is_snapshot_full
        else "按当日 Tushare 大单资金净额排序，前 15 名"
    )
    capital_note_box = (
        "口径说明：排行范围为官方一级题材，成员为当日题材全成员；资金指标为 Tushare 大单资金净额（元折亿元，保留两位小数）；"
        "各题材成分股存在重叠，跨题材不可加总。"
        if is_snapshot_full
        else "口径说明：资金指标为 Tushare 大单资金净额（元折亿元，保留两位小数）；"
        "各题材成分股存在重叠，跨题材不可加总。"
    )
    themes_sec_note = (
        "官方一级题材口径，成员为当日题材全成员（成员数不少于 5 只），按当日均涨幅排序前 15 名"
        if is_snapshot_full
        else "成员数不少于 5 只的活跃题材，按当日均涨幅排序前 15 名"
    )
    mainlines_note_box = (
        "说明：主线成立、延续与退潮裁决由投研负责人统一确认；在位主线资金与涨幅按当日题材全成员 "
        "Tushare 大单资金净额口径统计（各题材成分股存在重叠，跨题材不可加总），"
        "本页仅客观呈现当日行情与资金事实，不构成投资建议。"
        if (is_snapshot_full and has_live_metrics)
        else "说明：主线成立、延续与退潮裁决由投研负责人统一确认，本页仅客观呈现当日行情与资金事实，不构成投资建议。"
    )

    html_text = (
        "<!doctype html>\n"
        '<html lang="zh-CN">\n<head>\n<meta charset="utf-8" />\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1" />\n'
        f"<title>盘后复盘 · {td.isoformat()}</title>\n"
        f"<style>{_CSS}</style>\n</head>\n<body>\n"
        '<div class="wrap">\n'
        "<header>\n"
        '<div class="date-row">\n'
        "<h1>盘后复盘</h1>\n"
        f'<span class="date-tag"><b>{_esc(date_zh)}</b> · 客观行情与资金事实汇总</span>\n'
        "</div>\n"
        f'<p class="lede">{_esc(lede)}</p>\n'
        "</header>\n"
        '<div class="kpis">\n'
        f'<div class="kpi"><div class="k-label">上证指数收盘</div><div class="k-value num {_cls_sign(sse.pct_chg_pct if sse else None)}">{_esc(sse_val)}</div><div class="k-sub">{_esc(sse_sub)}</div></div>\n'
        f'<div class="kpi"><div class="k-label">全市场上涨比</div><div class="k-value num up">{_esc(adv_pct_str)}</div><div class="k-sub">上涨 {b.advance_count:,} / 下跌 {b.decline_count:,}</div></div>\n'
        f'<div class="kpi"><div class="k-label">跌幅≥{abs(b.big_loss_threshold_pct):g}% 家数</div><div class="k-value num down">{b.big_loss_count:,} 只</div><div class="k-sub">有效样本 {b.known_count:,} 只</div></div>\n'
        f'<div class="kpi"><div class="k-label">Tushare 大单资金净额</div><div class="k-value num {_cls_sign(cap.tushare_large_net_yi)}">{_esc(cap_yi_str)}</div><div class="k-sub">覆盖 {cap.valid_stock_count:,} 只个股</div></div>\n'
        f'<div class="kpi"><div class="k-label">活跃题材覆盖</div><div class="k-value num">{vm.candidate_overview.candidate_root_count} 个</div><div class="k-sub">热点映射 {vm.candidate_overview.mapped_hotspot_count} 条</div></div>\n'
        "</div>\n"
        '<nav class="toc" aria-label="目录">\n'
        '<a href="#indices">主要指数与K线</a>\n'
        '<a href="#breadth">市场宽度</a>\n'
        '<a href="#capital">题材资金排行</a>\n'
        '<a href="#themes">题材宽度与涨幅</a>\n'
        f'<a href="#mainlines">{_esc(mainlines_toc_label)}</a>\n'
        "</nav>\n"
        '<section id="indices">\n'
        '<div class="sec-head"><span class="sec-no">01</span><h2>主要指数与日线 K 线形态</h2>'
        '<span class="sec-note">日线蜡烛图含 MA5 / MA10 / MA20 均线参考，未更新指数如实标注</span></div>\n'
        '<div class="table-scroll"><table class="data"><thead><tr>'
        "<th>指数</th><th>收盘</th><th>涨跌幅</th><th>开盘</th><th>最高</th><th>最低</th><th>MA5</th><th>MA10</th><th>MA20</th>"
        f"</tr></thead><tbody>{''.join(index_tr)}</tbody></table></div>\n"
        f'<div class="kline-grid">{"".join(kline_cards)}</div>\n'
        "</section>\n"
        '<section id="breadth">\n'
        '<div class="sec-head"><span class="sec-no">02</span><h2>全市场宽度与风险结构</h2>'
        f'<span class="sec-note">大面口径为单日跌幅达到 {abs(b.big_loss_threshold_pct):g}% 及以上</span></div>\n'
        f'<div class="chart-box">{breadth_svg}</div>\n'
        "</section>\n"
        '<section id="capital">\n'
        '<div class="sec-head"><span class="sec-no">03</span><h2>活跃题材资金排行（Tushare 大单资金净额）</h2>'
        f'<span class="sec-note">{_esc(capital_sec_note)}</span></div>\n'
        f'<div class="chart-box">{cap_bar_svg}</div>\n'
        '<div class="table-scroll"><table class="data"><thead><tr>'
        "<th>题材</th><th>成员数</th><th>Tushare 大单资金净额（亿）</th><th>净流入个股占比</th><th>涨 / 跌</th><th>当日均涨幅</th><th>涨停家数</th>"
        f"</tr></thead><tbody>{''.join(cap_table_rows)}</tbody></table></div>\n"
        f'<div class="note-box">{_esc(capital_note_box)}</div>\n'
        "</section>\n"
        '<section id="themes">\n'
        '<div class="sec-head"><span class="sec-no">04</span><h2>活跃题材宽度与表现结构</h2>'
        f'<span class="sec-note">{_esc(themes_sec_note)}</span></div>\n'
        f'<div class="chart-box">{ret_svg}</div>\n'
        "</section>\n"
        '<section id="mainlines">\n'
        f'<div class="sec-head"><span class="sec-no">05</span><h2>{_esc(mainlines_sec_title)}</h2>'
        f'<span class="sec-note">{_esc(mainlines_sec_note)}</span></div>\n'
        f"{ruling_card_html}"
        '<div class="table-scroll"><table class="data"><thead><tr>'
        f"{live_thead}"
        f"</tr></thead><tbody>{''.join(live_rows_html)}</tbody></table></div>\n"
        f'<div class="note-box">{_esc(mainlines_note_box)}</div>\n'
        "</section>\n"
        "<footer>\n"
        f"<p>盘后复盘 · {td.isoformat()} · 数据口径严格对齐当日收盘行情与 Tushare 大单资金净额，不构成买卖建议。</p>\n"
        "</footer>\n"
        "</div>\n</body>\n</html>\n"
    )

    audit = assert_client_html_clean(
        html_text,
        extra_redaction_terms=extra_redaction_terms,
        require_charts=True,
    )
    html_bytes = html_text.encode("utf-8")
    return RenderedClientRecap(
        html_text=html_text,
        html_bytes=html_bytes,
        html_sha256=hashlib.sha256(html_bytes).hexdigest(),
        audit=audit,
        redacted_theme_labels=tuple(
            redacted_themes_map[k] for k in sorted(redacted_themes_map)
        ),
    )
