"""Stage-5a M03 RS reconciliation, outside the production chain.

Float64 track replays the script arithmetic order on the same M01 rows to
prove universe/input/formula only; it writes no asset.  Decimal production
is the truth.  ROC/rs_raw use the pre-registered 1e-8 bound; rating/RPS
are zero-difference unless the appendix 9.2 A/B boundary proof holds.
"""

from __future__ import annotations

import argparse
from datetime import date
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from engines.market_state_engine.m03_stage5a import (
    midrank_counts, round_half_even_fraction,
)
from runtime.e2e_stage1 import SOURCE_DSN
from runtime.e2e_stage5a_m03 import PURPOSE, compute_stage5a_m03
from source_adapters.market.m01_postgres import (
    PostgresM01Adapter, psycopg2_connection_factory,
)

ORIGINAL = Path("/Users/admin/Documents/ai-theme-knowledge/project-control/"
                "pan-hou-fu-pan/scripts/rs/runs-2026-12-03/rs-facts-2026-12-03.json")
ORIGINAL_SHA256 = "30e24a068481bcec2f675bcbe0351c997de113356510fd1b3071ee5774c2b595"
PERIODS = (50, 63, 120, 126, 189, 250, 252)
WEIGHTS = ((63, 0.4), (126, 0.2), (189, 0.2), (252, 0.2))


def _float_track(comp, *, trade_date: date, window_start: date):
    roc_by, raw_by, bars_by = {}, {}, {}
    for sid in comp.cross.universe:
        rows = sorted((r for r in comp.daily_by_id.get(sid, ())
                       if window_start <= r.trade_date <= trade_date
                       and r.close is not None), key=lambda r: r.trade_date)
        factors = {r.trade_date: float(r.factor)
                   for r in comp.factors_by_id.get(sid, ())}
        anchor = factors.get(trade_date)
        broken = anchor is None or any(r.trade_date not in factors for r in rows)
        closes = [] if broken else [
            float(r.close) * (factors[r.trade_date] / anchor) for r in rows]
        bars_by[sid] = len(closes)
        roc_by[sid] = {}
        if not closes or rows[-1].trade_date != trade_date:
            continue
        for n in PERIODS:
            if len(closes) > n and closes[-1 - n]:
                roc_by[sid][n] = closes[-1] / closes[-1 - n] - 1.0
        if 252 in roc_by[sid] and all(n in roc_by[sid] for n, _ in WEIGHTS):
            raw_by[sid] = sum(w * roc_by[sid][n] for n, w in WEIGHTS)
    return roc_by, raw_by, bars_by


def _float_pct(values: Mapping[str, float]) -> dict[str, float]:
    items = sorted(values.items(), key=lambda kv: kv[1])
    out, i, n = {}, 0, len(items)
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        for k in range(i, j + 1):
            out[items[k][0]] = (i + 0.5 * (j - i + 1)) / n
        i = j + 1
    return out


def _sign(a, b) -> int:
    return (a > b) - (a < b)


def boundary_proof(sid, d_map, f_map, *, scale: int) -> dict[str, Any] | None:
    if sid not in d_map or sid not in f_map or set(d_map) != set(f_map):
        return None
    dc = midrank_counts(d_map)[sid]
    fc = midrank_counts({k: Decimal(v) for k, v in f_map.items()})[sid]
    p = Fraction(100 * (2 * dc[0] + dc[1]), 2 * dc[2])
    if dc == fc and (p * scale) % 1 == Fraction(1, 2):
        return {"type": "A_ROUNDING_BOUNDARY", "counts": dc, "p": str(p)}
    errors = {k: abs(d_map[k] - Decimal(f_map[k])) for k in d_map}
    flipped = [j for j in d_map if j != sid
               and _sign(d_map[sid], d_map[j]) != _sign(f_map[sid], f_map[j])]
    if not flipped:
        return None
    pairs = []
    for j in flipped:
        if abs(d_map[sid] - d_map[j]) > errors[sid] + errors[j] \
                or errors[sid] > Decimal("1e-12") or errors[j] > Decimal("1e-12"):
            return None
        pairs.append({"other": j, "d_i": str(d_map[sid]), "d_j": str(d_map[j]),
                      "f_i": f_map[sid], "f_j": f_map[j],
                      "e_i": str(errors[sid]), "e_j": str(errors[j])})
    return {"type": "B_NEAR_TIE_ORDER", "decimal_counts": dc,
            "float_counts": fc, "pairs": pairs}


def reconcile(comp, original: Mapping[str, Any], *, trade_date: date,
              window_start: date) -> dict[str, Any]:
    by_code = original["by_code"]
    f_roc, f_raw, f_bars = _float_track(comp, trade_date=trade_date,
                                        window_start=window_start)
    f_rating_pct = _float_pct(f_raw)
    f_rps_pct = {n: _float_pct({s: f_roc[s][n] for s in f_roc if n in f_roc[s]})
                 for n in (50, 120, 250)}
    d_raw = {s: d.unquantized_rs_raw for s, d in comp.cross.detail_by_id.items()
             if d.unquantized_rs_raw is not None}
    d_roc = {n: {s: dict(d.unquantized_roc)[n]
                 for s, d in comp.cross.detail_by_id.items()
                 if n in dict(d.unquantized_roc)} for n in PERIODS}
    diffs: list[dict[str, Any]] = []
    def diff(sid, field, ours, theirs, category, evidence):
        diffs.append({"stock_id": sid, "field": field, "alphapilot": str(ours),
                      "alphapilot_ref": comp.cross.digest, "original": str(theirs),
                      "original_key": sid[:6], "category": category,
                      "evidence": evidence, "disposition": "recorded; no tolerance widening"})
    if {s[:6] for s in comp.cross.universe} != set(by_code):
        diff("*", "universe_bare_codes",
             sorted({s[:6] for s in comp.cross.universe} - set(by_code)),
             sorted(set(by_code) - {s[:6] for s in comp.cross.universe}),
             "UNKNOWN/BLOCKED", "complete-id universe vs original bare codes")
    for sid in comp.cross.universe:
        rec, e = by_code.get(sid[:6]), comp.cross.evidence_by_id[sid]
        if rec is None:
            continue
        if e.bars.value != rec.get("bars"):
            diff(sid, "bars", e.bars.value, rec.get("bars"), "UNKNOWN/BLOCKED",
                 f"float_bars={f_bars[sid]} failure={comp.cross.detail_by_id[sid].failure_reason}")
        for n in PERIODS:
            j = (rec.get("roc") or {}).get(f"d{n}")
            q = dict(e.roc_values)[n]
            if (j is None) != (q.status.value != "VALID"):
                diff(sid, f"roc_d{n}_presence", q.status.value, j,
                     "UNKNOWN/BLOCKED", f"reason={q.reason} float={f_roc[sid].get(n)}")
            elif j is not None and abs(q.value - Decimal(j)) > Decimal("1e-8"):
                diff(sid, f"roc_d{n}", q.value, j, "BUG",
                     f"float_recompute={f_roc[sid].get(n)} exact_float_match={f_roc[sid].get(n) == j}")
            if j is not None and f_roc[sid].get(n) != j:
                diff(sid, f"float_roc_d{n}", f_roc[sid].get(n), j, "UNKNOWN/BLOCKED",
                     "float track differs from original; source correction not assumed")
        j = rec.get("rs_raw")
        if j is not None and e.rs_raw.status.value == "VALID" \
                and abs(e.rs_raw.value - Decimal(j)) > Decimal("1e-8"):
            diff(sid, "rs_raw", e.rs_raw.value, j, "BUG", f"float={f_raw.get(sid)}")
        if j is not None and f_raw.get(sid) != j:
            diff(sid, "float_rs_raw", f_raw.get(sid), j, "UNKNOWN/BLOCKED",
                 "float track differs; source correction not assumed")
        ours_rating = e.rs_rating.value
        if ours_rating != rec.get("rs_rating"):
            float_rating = (max(1, min(99, round(f_rating_pct[sid] * 100)))
                            if sid in f_rating_pct else None)
            proof = (boundary_proof(sid, d_raw, f_raw, scale=1)
                     if float_rating == rec.get("rs_rating") else None)
            diff(sid, "rs_rating", ours_rating, rec.get("rs_rating"),
                 "事前口径差" if proof else "BUG",
                 json.dumps({"float_rating": float_rating, "proof": proof}, default=str))
        for n in (50, 120, 250):
            j = (rec.get("rps") or {}).get(f"d{n}")
            q = dict(e.rps_values)[n]
            ours = float(q.value) if q.status.value == "VALID" else None
            if ours != j:
                float_rps = round(f_rps_pct[n][sid] * 100, 1) if sid in f_rps_pct[n] else None
                proof = (boundary_proof(
                    sid, d_roc[n],
                    {s: f_roc[s][n] for s in f_roc if n in f_roc[s]}, scale=10)
                    if float_rps == j else None)
                diff(sid, f"rps_d{n}", ours, j, "事前口径差" if proof else "BUG",
                     json.dumps({"float_rps": float_rps, "proof": proof}, default=str))
    from collections import Counter
    return {"difference_categories": dict(Counter(d["category"] for d in diffs)),
            "difference_fields": dict(Counter(d["field"] for d in diffs)),
            "original_summary": original.get("summary"),
            "production_summary": dict(comp.summary),
            "difference_count": len(diffs), "differences": diffs,
            "pre_registered_shape_differences": [
                "complete stock_id vs bare code",
                "stage5a dual source stock_daily_snapshot:tushare+tushare_local_backfill (Mira 7695241765) vs script unfiltered source_name",
                "split reason codes and constant evidence slots",
                "empty-close rows in universe but not usable bars",
                "duplicate/nonpositive fail-closed", "Decimal prec28 vs float64"],
            "trend_high_volume": "no 2026-12-03 full-market original; not claimed reconciled"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window-start", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--original", default=str(ORIGINAL))
    args = ap.parse_args()
    data = Path(args.original).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != ORIGINAL_SHA256:
        raise RuntimeError(f"original SHA-256 {sha} != {ORIGINAL_SHA256}")
    m01 = PostgresM01Adapter(psycopg2_connection_factory(SOURCE_DSN),
                             allowed_all_purposes={PURPOSE})
    start = date.fromisoformat(args.window_start)
    comp = compute_stage5a_m03(m01, window_start=start)
    report = reconcile(comp, json.loads(data), trade_date=date(2026, 12, 3),
                       window_start=start)
    report["original_sha256"] = sha
    report["original_bytes"] = len(data)
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2,
                                            default=str), encoding="utf-8")
    print(json.dumps({"difference_count": report["difference_count"],
                      "summary": report["production_summary"]},
                     ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
