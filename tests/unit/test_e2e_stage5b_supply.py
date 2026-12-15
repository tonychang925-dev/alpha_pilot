"""Stage-5b supply pure functions: real DTO shapes, no substitutes.

Database assertions live in the environment-gated integration test; here
the real derivation, merge, hash and closed-sample functions run on
real contract dataclasses with measured 2026-12-07 calendar dates.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import inspect
import unittest

from core.contracts.m01 import Df07LimitFactRow, ReadResult, Scope
from runtime import e2e_stage5a_m03 as m03
from runtime import e2e_stage5b_supply as supply
from source_adapters.market.m01_postgres import (
    Df07HighRow, EquityBasicRow, EquityDailyRow, MoneyflowRow,
    STAGE5A_M03_BACKFILL_LIMITATION,
)

OPEN_DAYS = (date(2026, 12, 7), date(2026, 12, 4), date(2026, 12, 3),
             date(2026, 12, 2), date(2026, 12, 1), date(2026, 11, 30),
             date(2026, 11, 27), date(2026, 11, 26))
PLUS8 = timezone(timedelta(hours=8))


def row(day, status, *, stock_id="300001.SZ", board="CHINEXT",
        close=Decimal("12.00"), pre_close=Decimal("10.00"), has_bar=True,
        is_st=False, list_date=date(2020, 1, 2), reasons=()):
    return Df07LimitFactRow(
        stock_id=stock_id, code6=stock_id[:6], trade_date=day, status=status,
        is_st=is_st, board=board, has_bar=has_bar, close=close,
        pre_close=pre_close, list_date=list_date, new_listing=False,
        reason_codes=reasons)


def days(statuses, **kwargs):
    return tuple((day, "COMPLETE",
                  None if status is None else row(day, status, **kwargs))
                 for day, status in zip(OPEN_DAYS, statuses))


class ClosedM03SampleTest(unittest.TestCase):
    def test_closed_set_is_exactly_two_days(self):
        self.assertEqual(sorted(m03.M03_SAMPLES),
                         [date(2026, 12, 3), date(2026, 12, 7)])
        for other in (date(2026, 12, 4), date(2026, 12, 8), date(2026, 12, 2)):
            with self.assertRaises(ValueError):
                m03.m03_sample_spec(other)

    def test_stage5a_spec_is_verbatim_default(self):
        spec = m03.STAGE5A_M03_SPEC
        self.assertEqual(spec.purpose, "E2E_STAGE5A_M03_20261203_INTERNAL")
        self.assertEqual(spec.adapter_version, "e2e-stage5a-m03-adapters-v1")
        self.assertEqual(spec.limitations, m03.LIMITATIONS)
        self.assertIn(
            "EDGES_EMPTY_DOWNSTREAM_ASSEMBLY_GAP_M07_M11_NOT_CONNECTED",
            spec.limitations)
        self.assertEqual(spec.downstream_gap,
                         "M07/M11 not connected; no assembly claim")
        context = m03.m03_context(run_id="r", correlation_id="c")
        self.assertEqual((context.trade_date, context.cutoff_at, context.purpose),
                         (date(2026, 12, 3), spec.cutoff_at, spec.purpose))

    def test_stage5b_spec_literals(self):
        spec = m03.STAGE5B_M03_SPEC
        self.assertEqual(spec.cutoff_at,
                         datetime(2026, 12, 7, 23, 59, 59, tzinfo=PLUS8))
        self.assertEqual(spec.purpose, "E2E_STAGE5B_M03_20261207_SEED_INTERNAL")
        self.assertIn(STAGE5A_M03_BACKFILL_LIMITATION, spec.limitations)
        self.assertIn("MISSING_BARS_COMPRESSED_NOT_PROVEN_HALTS", spec.limitations)
        self.assertTrue(any("SEED_ISOLATED" in x for x in spec.limitations))
        self.assertTrue(any("NON_SSE_NO_M03_OBJECT" in x for x in spec.limitations))
        self.assertTrue(any("CURRENT_READ" in x for x in spec.limitations))
        self.assertFalse(any("NOT_CONNECTED" in x for x in spec.limitations))
        context = m03.m03_context(run_id="r", correlation_id="c", spec=spec)
        self.assertEqual((context.trade_date, context.purpose),
                         (date(2026, 12, 7), spec.purpose))
        self.assertEqual(context.verified_caller_principal.principal_id, "M03")

    def test_compute_refuses_other_date_and_wrong_cutoff_before_reads(self):
        with self.assertRaises(ValueError):
            m03.compute_stage5a_m03(None, window_start=date(2025, 9, 29),
                                    trade_date=date(2026, 12, 8),
                                    cutoff_at=supply.CUTOFF_AT)
        with self.assertRaises(ValueError):
            m03.compute_stage5a_m03(
                None, window_start=date(2025, 9, 29),
                trade_date=date(2026, 12, 7),
                cutoff_at=m03.STAGE5A_M03_SPEC.cutoff_at)


class SupplyConstantsTest(unittest.TestCase):
    def test_purposes_and_pending_marks(self):
        self.assertEqual(supply.PURPOSE, "E2E_STAGE5B_20261207_SEED_INTERNAL")
        self.assertEqual(supply.ALLOWED_ALL_PURPOSES,
                         frozenset({supply.PURPOSE, supply.M03_PURPOSE}))
        self.assertEqual(supply.M03_WINDOW_START,
                         date(2025, 9, 29))
        self.assertEqual(supply.ISOLATED_SCHEMA,
                         "e2e_20261207_stage5b_seed_internal_r2")
        # D2/D4: no table by default, no window default at all.
        self.assertIsNone(inspect.signature(
            supply.read_stage5b_df07_window).parameters["board_code_table"].default)
        self.assertIsNone(inspect.signature(
            supply.read_stage5b_stock_supply).parameters["board_code_table"].default)
        self.assertIs(inspect.signature(
            supply.compute_stage5b_m03).parameters["window_start"].default,
            inspect.Parameter.empty)

    def test_m02_context_is_5b_day_and_purpose(self):
        context = supply.stage5b_m02_context(run_id="r", correlation_id="c")
        self.assertEqual((context.trade_date, context.cutoff_at, context.purpose),
                         (supply.TRADE_DATE, supply.CUTOFF_AT, supply.PURPOSE))
        self.assertEqual(context.verified_caller_principal.principal_id, "M02")

    def test_source_hash_is_content_only(self):
        rows = [row(OPEN_DAYS[0], "NORMAL")]
        first = supply.source_content_hash("x", rows, quality="OK")
        self.assertEqual(first, supply.source_content_hash("x", rows, quality="OK"))
        self.assertNotEqual(first, supply.source_content_hash(
            "x", [row(OPEN_DAYS[0], "LIMIT_UP")], quality="OK"))
        self.assertNotEqual(first, supply.source_content_hash("x", rows,
                                                              quality="PARTIAL"))


class Df07DerivationTest(unittest.TestCase):
    def test_exact_streak_and_counts(self):
        fact = supply.derive_df07_stock_fact(
            "300001.SZ",
            days(("LIMIT_UP", "LIMIT_UP", "LIMIT_UP", "NORMAL",
                  "LIMIT_UP", "NORMAL", "LIMIT_DOWN", "NORMAL")),
            evidence_refs=("m01:df07:2026-12-07:abc",))
        self.assertEqual(fact.df07_status, "COMPLETE")
        self.assertEqual((fact.is_limit_up_t, fact.is_limit_down_t,
                          fact.is_limit_up_t_minus_1, fact.streak_days),
                         (True, False, True, 3))
        self.assertEqual((fact.lu_count_6d, fact.lu_window_6d_has_unknown,
                          fact.lu_count_7d, fact.lu_window_7d_has_unknown),
                         (4, False, 4, False))

    def test_limit_down_is_known_non(self):
        fact = supply.derive_df07_stock_fact(
            "300001.SZ", days(("LIMIT_DOWN",) + ("NORMAL",) * 6))
        self.assertEqual((fact.df07_status, fact.is_limit_up_t,
                          fact.is_limit_down_t, fact.streak_days),
                         ("COMPLETE", False, True, 0))

    def test_unknown_never_zero_and_counts_keep_flag(self):
        fact = supply.derive_df07_stock_fact(
            "300001.SZ",
            days(("LIMIT_UP", "LIMIT_UP", "UNKNOWN", "NORMAL",
                  "NORMAL", "NORMAL", "NORMAL")))
        # Streak unprovable: derived bools cleared, lower bounds kept.
        self.assertEqual(fact.df07_status, "UNKNOWN")
        self.assertIsNone(fact.streak_days)
        self.assertIsNone(fact.is_limit_up_t)
        self.assertEqual((fact.lu_count_6d, fact.lu_window_6d_has_unknown),
                         (2, True))
        self.assertEqual(fact.t_status, "LIMIT_UP")

    def test_unjudgable_t_has_no_counts(self):
        fact = supply.derive_df07_stock_fact(
            "600001.SH",
            days(("UNKNOWN",) * 7, stock_id="600001.SH", board=None,
                 reasons=("MAIN_BOARD_IDENTITY_UNPROVEN",)))
        self.assertEqual(fact.df07_status, "UNKNOWN")
        self.assertIsNone(fact.lu_count_6d)
        self.assertIsNone(fact.board)
        self.assertEqual(fact.broken_board_status, "UNKNOWN")
        self.assertIn("MAIN_BOARD_IDENTITY_UNPROVEN", fact.reason_codes)

    def test_no_bar_is_not_halt(self):
        fact = supply.derive_df07_stock_fact(
            "300001.SZ",
            days(("UNKNOWN",) + ("NORMAL",) * 6, has_bar=False,
                 close=None, reasons=("NO_BAR",)))
        self.assertEqual(fact.t_status, "UNKNOWN")
        self.assertFalse(fact.has_bar)
        self.assertIsNone(fact.close)

    def test_broken_board_provable_and_mismatch(self):
        # CHINEXT 20%: pre_close 10.00 -> limit 12.00; high touches, close below.
        base = days(("NORMAL",) * 7, close=Decimal("11.50"))
        fact = supply.derive_df07_stock_fact(
            "300001.SZ", base,
            high_row=Df07HighRow("300001.SZ", Decimal("11.50"),
                                 Decimal("12.00"), "tushare"))
        self.assertEqual(fact.broken_board_status, "TRUE")
        fact = supply.derive_df07_stock_fact(
            "300001.SZ", base,
            high_row=Df07HighRow("300001.SZ", Decimal("11.50"),
                                 Decimal("11.90"), "tushare"))
        self.assertEqual(fact.broken_board_status, "FALSE")
        fact = supply.derive_df07_stock_fact(
            "300001.SZ", base,
            high_row=Df07HighRow("300001.SZ", Decimal("11.40"),
                                 Decimal("12.00"), "tushare"))
        self.assertEqual(fact.broken_board_status, "UNKNOWN")
        self.assertEqual(fact.df07_status, "UNKNOWN")
        self.assertIsNone(fact.lu_count_6d)
        self.assertIn("BROKEN_BOARD_SOURCE_MISMATCH",
                      [d.code for d in fact.diagnostics])

    def test_open_chain_requires_earlier_days(self):
        with self.assertRaises(ValueError):
            supply.derive_df07_stock_fact("300001.SZ", days(("LIMIT_UP",) * 7))


class MergeTest(unittest.TestCase):
    def _window(self):
        fact = supply.derive_df07_stock_fact(
            "300001.SZ", days(("NORMAL",) * 7))
        return supply.Df07Window(
            status="COMPLETE", trade_date=supply.TRADE_DATE, snapshots=(),
            facts=(fact,), calendar_quality="UNKNOWN", calendar_diagnostics=(),
            calendar_open_days=OPEN_DAYS,
            calendar_basis="SSE_ONLY_UNPROVEN_FOR_SZSE_BSE",
            board_code_table_ref=None, high_rows=(), source_hashes={})

    def _flow(self, available_at):
        return MoneyflowRow(
            "300001.SZ", supply.TRADE_DATE, Decimal("100"), Decimal("50"),
            Decimal("30"), Decimal("20"), available_at, None, None,
            "tushare", "moneyflow", "tushare_moneyflow_v1",
            "order_size_flow", "OK", True)

    def _reads(self, flow):
        daily = ReadResult((EquityDailyRow(
            "300001.SZ", supply.TRADE_DATE, None, Decimal("10"), Decimal("11"),
            Decimal("9"), Decimal("10.5"), Decimal("10"), Decimal("5"),
            Decimal("1000"), Decimal("1000000"), "tushare", None, None),),
            "PARTIAL", "stock_daily_snapshot:tushare", Scope.all())
        basic = ReadResult((EquityBasicRow(
            "300001.SZ", supply.TRADE_DATE, Decimal("3.5"), Decimal("4.5"),
            Decimal("1.2"), Decimal("10000"), "tushare.daily_basic",
            None, None),), "OK", "basic", Scope.all())
        moneyflow = ReadResult((flow,) if flow else (), "OK", "flow", Scope.all())
        return daily, basic, moneyflow

    def test_large_net_only_when_available_by_cutoff(self):
        daily, basic, flow = self._reads(
            self._flow(datetime(2026, 12, 7, 18, 1, 35, tzinfo=PLUS8)))
        fact = supply.merge_stock_supply(self._window(), daily, basic,
                                         flow)["300001.SZ"]
        self.assertEqual(fact.tushare_large_net_yuan, Decimal("100"))
        self.assertEqual(fact.diagnostics, ())

        daily, basic, flow = self._reads(
            self._flow(datetime(2026, 12, 8, 18, 1, 35, tzinfo=PLUS8)))
        fact = supply.merge_stock_supply(self._window(), daily, basic,
                                         flow)["300001.SZ"]
        self.assertIsNone(fact.tushare_large_net_yuan)
        self.assertIn("MONEYFLOW_POST_CUTOFF", [d.code for d in fact.diagnostics])

    def test_missing_leg_named_not_zero_filled(self):
        daily, basic, flow = self._reads(None)
        fact = supply.merge_stock_supply(self._window(), daily, basic,
                                         flow)["300001.SZ"]
        self.assertIsNone(fact.moneyflow)
        self.assertIsNone(fact.tushare_large_net_yuan)
        self.assertIn("SUPPLY_MONEYFLOW_ROW_MISSING",
                      [d.code for d in fact.diagnostics])


if __name__ == "__main__":
    unittest.main()
