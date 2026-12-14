"""Stage-5a M03 v2: real functions on constructed inputs (not real-DB facts)."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import unittest

from core.contracts.m03 import FieldStatus
from engines.market_state_engine.m03_stage5a import (
    _Bar, compute_content_digest_v2, compute_cross_section, evaluate_equity_v2,
    group_status, high_group_status, high_volume_evidence, midrank_counts,
    round_half_even_fraction, trend_evidence, volume_relative,
)
from fractions import Fraction
from core.contracts.m01 import Scope
from core.contracts.m03 import M03ParameterSetV2
from engines.market_state_engine.m03_stage5a import cross_section_digest
from source_adapters.market.m01_postgres import (
    STAGE5A_M03_BACKFILL_LIMITATION, STAGE5A_M03_DAILY_SOURCE_IDENTITY,
    STAGE5A_M03_DAILY_SOURCES, AdjustmentFactorRow, CalendarRow,
    EquityBasicRow, EquityDailyRow, PostgresM01Adapter,
    psycopg2_connection_factory,
)

T = date(2026, 12, 3)
D = Decimal


def bars(n, *, close=lambda i: D(10 + i) / 10, volume=lambda i: D(100)):
    out = []
    for i in range(n):
        c = close(i)
        out.append(_Bar(T - timedelta(days=n - 1 - i), c - D("0.1"),
                        c + D("0.1"), c - D("0.2"), c, volume(i)))
    return out


def row(sid, day, close, volume=D(100)):
    c = D(str(close)) if close is not None else None
    return EquityDailyRow(sid, day, "x", c, c, c, c, c, D(0), volume,
                          D(1000), "tushare", None, None)


class Stage5aM03(unittest.TestCase):
    def test_midrank_ties_and_half_even(self):
        counts = midrank_counts({"a": D(1), "b": D(1), "c": D(2)})
        self.assertEqual(counts["a"], (0, 2, 3))
        self.assertEqual(counts["c"], (2, 1, 3))
        self.assertEqual(round_half_even_fraction(Fraction(5, 2)), 2)
        self.assertEqual(round_half_even_fraction(Fraction(7, 2)), 4)

    def test_group_status_declared_order_and_exemptions(self):
        self.assertIs(group_status(FieldStatus.VALID,
                                   (FieldStatus.NOT_EVALUABLE, FieldStatus.UNKNOWN)),
                      FieldStatus.NOT_EVALUABLE)
        self.assertIs(group_status(FieldStatus.BLOCKED, (FieldStatus.VALID,)),
                      FieldStatus.BLOCKED)

    def test_trend_boundaries(self):
        for n in (199, 200, 219, 220, 250):
            e = trend_evidence(bars(n), None, n)
            self.assertEqual(e.usable_bars, n)
            if n < 200:
                self.assertIs(e.template_status.status, FieldStatus.NOT_EVALUABLE)
            if 200 <= n < 220:
                self.assertIs(e.ma200_rising_1m.status, FieldStatus.NOT_EVALUABLE)
            if n >= 220:
                self.assertIs(e.ma200_rising_1m.status, FieldStatus.VALID)

    def test_high_volume_states_and_boundaries(self):
        self.assertIs(high_volume_evidence(bars(20), None, 20).column_status.status,
                      FieldStatus.NOT_EVALUABLE)
        flat = [_Bar(b.trade_date, b.close, b.high, b.low, b.close, b.volume)
                for b in bars(21)]
        e = high_volume_evidence(flat, None, 21)
        self.assertEqual(e.column_status.value, "NOT_FORMED")
        self.assertIs(high_group_status(e), FieldStatus.VALID)
        tied = bars(30, volume=lambda i: D(500) if i in (15, 20) else D(100))
        self.assertEqual(high_volume_evidence(tied, None, 30).column_date.value,
                         tied[15].trade_date)
        at_t = bars(30, volume=lambda i: D(900) if i == 29 else D(100))
        self.assertEqual(high_volume_evidence(at_t, None, 30).column_status.value,
                         "HOLDING")
        zero = bars(30, volume=lambda i: D(0))
        e = high_volume_evidence(zero, None, 30)
        self.assertEqual(e.volume_vs_prior20_avg.reason, "NO_POSITIVE_VOLUME_SAMPLE")
        empty = bars(30, volume=lambda i: None)
        self.assertEqual(high_volume_evidence(empty, None, 30).column_status.reason,
                         "EMPTY_VOLUME")
        neg = bars(30, volume=lambda i: D(-1) if i == 29 else D(100))
        self.assertEqual(high_volume_evidence(neg, None, 30).column_status.reason,
                         "NEGATIVE_VOLUME")
        # Effective break: big yang column, then three closes below its body.
        seq = bars(40, close=lambda i: D(10), volume=lambda i: D(900) if i == 30 else D(100))
        seq[30] = _Bar(seq[30].trade_date, D(10), D(12), D(10), D(12), D(900))
        for i in (31, 32, 33):
            seq[i] = _Bar(seq[i].trade_date, D(9), D(9), D(8), D(9), D(100))
        self.assertEqual(high_volume_evidence(seq, None, 40).column_status.value,
                         "EFFECTIVE_BREAK")
        # Equal low/close does not pierce or resume.
        seq = bars(40, close=lambda i: D(10), volume=lambda i: D(900) if i == 30 else D(100))
        seq[30] = _Bar(seq[30].trade_date, D(10), D(12), D(10), D(12), D(900))
        for i in range(31, 40):
            seq[i] = _Bar(seq[i].trade_date, D(10), D(12), D(10), D(12), D(100))
        self.assertEqual(high_volume_evidence(seq, None, 40).column_status.value,
                         "HOLDING")

    def test_volume_relative(self):
        start = T - timedelta(days=40)
        rows = [row("600000.SH", T - timedelta(days=24 - i), 10,
                    D(200) if i >= 20 else D(100)) for i in range(25)]
        value, n = volume_relative(rows, trade_date=T, window_start=start,
                                   duplicates=set())
        self.assertEqual((value.value, n), (D("2.00000000"), 25))
        self.assertEqual(volume_relative(rows[:-1], trade_date=T, window_start=start,
                                         duplicates=set())[0].reason,
                         "LAST_BAR_NOT_TRADE_DATE")
        zero = [row("600000.SH", r.trade_date, 10, D(0)) for r in rows]
        self.assertEqual(volume_relative(zero, trade_date=T, window_start=start,
                                         duplicates=set())[0].reason,
                         "SOURCE_VALUE_NONPOSITIVE")
        neg = rows[:-1] + [row("600000.SH", T, 10, D(-1))]
        self.assertEqual(volume_relative(neg, trade_date=T, window_start=start,
                                         duplicates=set())[0].reason,
                         "NEGATIVE_VOLUME")

    def _object(self, n=260, factor_gap=None, close="10"):
        start = T - timedelta(days=n - 1)
        dates = [start + timedelta(days=i) for i in range(n)]
        daily = {"600000.SH": [row("600000.SH", d, close) for d in dates],
                 "000001.SZ": [row("000001.SZ", d, 5) for d in dates]}
        factors = {s: [AdjustmentFactorRow(s, d, D(1)) for d in dates
                       if d != factor_gap] for s in daily}
        cross = compute_cross_section(trade_date=T, window_start=start,
                                      universe=sorted(daily), daily_by_id=daily,
                                      factors_by_id=factors)
        cal = [CalendarRow("SSE", d, True, None, None, None) for d in dates]
        basic = EquityBasicRow("600000.SH", T, D(1), D(2), D("1.5"), D(3),
                               "tushare.daily_basic", None, None)
        result = evaluate_equity_v2(
            stock_id="600000.SH", trade_date=T, window_start=start,
            cutoff_at=datetime(2026, 12, 3, 23, 59, 59,
                               tzinfo=timezone(timedelta(hours=8))),
            calendar_rows=cal, daily_rows=daily["600000.SH"],
            factor_rows=factors["600000.SH"], basic_row=basic, cross=cross)
        return result, cross

    def test_golden_typed_vector_ma20_equal_and_digest(self):
        result, cross = self._object()
        self.assertEqual(result.rc03_1.factual_metrics.ma20_position.value, "AT")
        self.assertEqual(result.digest_schema_version, "M03-DIGEST-v2")
        self.assertEqual(result.content_digest, compute_content_digest_v2(result))
        self.assertEqual(len(result.content_digest), 64)
        self.assertEqual(cross.evidence_by_id["600000.SH"].rs_rating.value, 50)
        again, _ = self._object()
        self.assertEqual(result.content_digest, again.content_digest)

    def test_history_and_factor_isolation(self):
        short, _ = self._object(n=30)
        self.assertIs(short.rc03_1.factual_metrics.relative_strength.rs_rating.status,
                      FieldStatus.NOT_EVALUABLE)
        # An old factor gap outside the core 120-day tail does not kill core MA.
        result, _ = self._object(n=260, factor_gap=T - timedelta(days=200))
        self.assertIs(dict(result.rc03_1.factual_metrics.ma_values)[120].status,
                      FieldStatus.VALID)
        self.assertEqual(
            result.rc03_1.factual_metrics.trend_template.template_status.reason,
            "FACTOR_CHAIN_BROKEN")


class Stage5aM03DualSource(unittest.TestCase):
    """Mira 7695241765: closed dual source, default unchanged, no doubles."""

    def test_default_no_parameter_is_exact_tushare(self):
        import inspect
        sig = inspect.signature(PostgresM01Adapter.read_equity_daily)
        self.assertIsNone(sig.parameters["daily_sources"].default)
        src = inspect.getsource(PostgresM01Adapter.read_equity_daily)
        self.assertIn("source_name = 'tushare'", src)
        self.assertIn(
            "source_name IN ('tushare', 'tushare_local_backfill')", src)
        # Default key still includes source_name: two sources for one
        # stock/day are two keys, exactly the pre-5a behaviour.
        rows = [{"trade_date": T, "stock_id": "600000.SH",
                 "source_name": "tushare"},
                {"trade_date": T, "stock_id": "600000.SH",
                 "source_name": "tushare_local_backfill"}]
        unique, conflicts = PostgresM01Adapter._equity_daily_unique_rows(
            rows, dual_source=False)
        self.assertEqual((len(unique), conflicts), (2, ()))

    def test_dual_overlap_duplicate_key_fail_closed(self):
        rows = [{"trade_date": T, "stock_id": "600000.SH",
                 "source_name": "tushare"},
                {"trade_date": T, "stock_id": "600000.SH",
                 "source_name": "tushare_local_backfill"},
                {"trade_date": T, "stock_id": "600001.SH",
                 "source_name": "tushare_local_backfill"}]
        unique, conflicts = PostgresM01Adapter._equity_daily_unique_rows(
            rows, dual_source=True)
        # Neither overlapping row is taken; the clean row survives.
        self.assertEqual([r["stock_id"] for r in unique], ["600001.SH"])
        self.assertEqual([d.code for d in conflicts],
                         ["CONFLICT_DUPLICATE_KEY"])
        self.assertEqual(conflicts[0].key, (T, "600000.SH"))

    def test_other_sources_blocked_before_any_connection(self):
        adapter = PostgresM01Adapter(
            psycopg2_connection_factory("postgresql://127.0.0.1:1/none"))
        for bad in (("tushare",), ("tushare_local_backfill", "tushare"),
                    ("tushare", "tushare_local_backfill", "other"),
                    ("tushare%",)):
            res = adapter.read_equity_daily(
                start_date=T, end_date=T, scope=Scope.all(),
                purpose="TEST", daily_sources=bad)
            self.assertEqual(res.rows, ())
            self.assertEqual(res.diagnostics[0].code,
                             "BLOCKED_SOURCE_PERMISSION")
        self.assertEqual(STAGE5A_M03_DAILY_SOURCES,
                         ("tushare", "tushare_local_backfill"))

    def test_cross_section_preimage_carries_dual_identity(self):
        import hashlib, json
        params = M03ParameterSetV2()
        got = cross_section_digest(
            trade_date=T, window_start=date(2025, 9, 29),
            universe=["600000.SH", "000001.SZ"], params=params)
        def digest(source):
            pre = {"formula_version": params.rs_formula_version,
                   "parameter_version": params.parameter_version,
                   "source_name": source,
                   "stock_ids": ["000001.SZ", "600000.SH"],
                   "trade_date": "2026-12-03",
                   "window_start": "2025-09-29"}
            return hashlib.sha256(json.dumps(
                pre, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        self.assertEqual(got, digest(STAGE5A_M03_DAILY_SOURCE_IDENTITY))
        self.assertEqual(STAGE5A_M03_DAILY_SOURCE_IDENTITY,
                         "stock_daily_snapshot:tushare+tushare_local_backfill")
        self.assertNotEqual(got, digest("tushare"))
        for day in ("2026-04-01:5120", "2026-04-15:5126",
                    "COMPLEMENTARY_PARTITION", "SAME_BATCH_2026-04-17"):
            self.assertIn(day, STAGE5A_M03_BACKFILL_LIMITATION)


if __name__ == "__main__":
    unittest.main()
