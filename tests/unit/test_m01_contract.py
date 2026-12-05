from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from core.contracts.m01 import (
    A_CLASS_INDICATORS,
    AvailabilityStatus,
    Scope,
    ScopeKind,
    indicator_availability,
)
from engines.market_state_engine.m01_facts import (
    Board,
    LimitRegimeEvidence,
    LimitStatus,
    compute_big_bull,
    compute_breadth,
    compute_limit_fact,
    compute_loss_effect,
    compute_streak,
    tushare_large_net,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter


class _Cursor:
    def __init__(self, rows):
        self.rows = rows
        self.executions = []
        self.description = []

    def execute(self, sql, params=()):
        self.executions.append((sql, params))

    def fetchall(self):
        return self.rows

    def close(self):
        pass


class _Connection:
    def __init__(self, rows):
        self.cursor_instance = _Cursor(rows)
        self.readonly = False
        self.rollbacks = 0

    def set_session(self, *, readonly, autocommit):
        self.readonly = readonly

    def cursor(self):
        return self.cursor_instance

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        pass


class M01ContractTests(unittest.TestCase):
    def test_a_class_registry_is_exactly_24(self):
        self.assertEqual(24, len(A_CLASS_INDICATORS))
        self.assertEqual(24, len(set(A_CLASS_INDICATORS)))
        self.assertIn("FLOW.F10.NET", A_CLASS_INDICATORS)

    def test_df01_capabilities_declare_units_and_evidence(self):
        capabilities = {item.capability_id: item for item in PostgresM01Adapter.capabilities()}
        self.assertEqual(12, len(capabilities))
        self.assertIn(("amount_yuan", "CNY"), capabilities["read_equity_daily"].units)
        self.assertIn(
            ("amounts", "CNY-already-converted"),
            capabilities["read_moneyflow"].units,
        )

    def test_b_and_c_indicators_fail_closed(self):
        for indicator in (
            "SECURITY.LIMIT_REGIME",
            "EQ.LIMIT_UP",
            "EQ.STREAK",
            "BREADTH.LOSS_EFFECT_RATIO",
            "FLOW.RANK",
            "EVENT.JYHF",
            "SERIES.PIT",
        ):
            availability = indicator_availability(indicator)
            self.assertIn(
                availability.status,
                {AvailabilityStatus.BLOCKED, AvailabilityStatus.UNKNOWN},
                indicator,
            )
            self.assertTrue(availability.reason)
        self.assertEqual(
            AvailabilityStatus.SOURCE_RETIRED,
            indicator_availability("FLOW.F10.NET").status,
        )

    def test_empty_scope_executes_no_sql(self):
        conn = _Connection([])
        adapter = PostgresM01Adapter(lambda: conn)
        result = adapter.read_equity_daily(
            start_date=date(2026, 12, 3),
            end_date=date(2026, 12, 3),
            scope=Scope.empty(),
            purpose="UNIT_TEST",
        )
        self.assertEqual((), result.rows)
        self.assertEqual([], conn.cursor_instance.executions)

    def test_bare_equity_code_is_rejected_before_sql(self):
        conn = _Connection([])
        adapter = PostgresM01Adapter(lambda: conn)
        result = adapter.read_equity_daily(
            start_date=date(2026, 12, 3),
            end_date=date(2026, 12, 3),
            scope=Scope(ScopeKind.IDS, ("000001",)),
            purpose="UNIT_TEST",
        )
        self.assertEqual(AvailabilityStatus.BLOCKED.value, result.quality)
        self.assertEqual("INVALID_SECURITY_ID", result.diagnostics[0].code)
        self.assertEqual([], conn.cursor_instance.executions)

    def test_equity_mapping_retains_source_and_converts_amount_once(self):
        conn = _Connection(
            [
                {
                    "trade_date": date(2026, 12, 3),
                    "stock_id": "000001.SZ",
                    "stock_name": "",
                    "open_price": Decimal("12.1800"),
                    "high_price": Decimal("12.2000"),
                    "low_price": Decimal("12.0200"),
                    "close_price": Decimal("12.1000"),
                    "pre_close": Decimal("12.1100"),
                    "pct_chg": Decimal("-0.0826"),
                    "volume": Decimal("966968.8400"),
                    "amount": Decimal("1170803.4249"),
                    "source_name": "tushare",
                    "created_at": None,
                    "updated_at": None,
                }
            ]
        )
        adapter = PostgresM01Adapter(lambda: conn)
        result = adapter.read_equity_daily(
            start_date=date(2026, 12, 3),
            end_date=date(2026, 12, 3),
            scope=Scope.ids("000001.SZ"),
            purpose="UNIT_TEST",
        )
        row = result.rows[0]
        self.assertEqual(Decimal("1170803424.9000"), row.amount_yuan)
        self.assertEqual(Decimal("966968.8400"), row.volume_shou)
        self.assertEqual("tushare", row.source)
        self.assertIsNone(row.name)
        self.assertTrue(conn.readonly)
        self.assertEqual(1, conn.rollbacks)

    def test_moneyflow_amounts_are_not_reconverted(self):
        values = (
            Decimal("282800200.00"),
            Decimal("269196200.00"),
            Decimal("266520300.00"),
            Decimal("270642000.00"),
        )
        self.assertEqual(Decimal("14834100.00"), tushare_large_net(*values).value)

    def test_breadth_and_big_loss_boundary(self):
        breadth = compute_breadth(
            (
                ("000001.SZ", Decimal("1")),
                ("000002.SZ", Decimal("-5")),
                ("000003.SZ", Decimal("0")),
                ("000004.SZ", None),
            ),
            expected_total=4,
            scope_complete=True,
        )
        self.assertEqual((1, 1, 1, 3, 1, 4, 1), (
            breadth.advance_count,
            breadth.decline_count,
            breadth.flat_count,
            breadth.known_count,
            breadth.unknown_count,
            breadth.total_count,
            breadth.big_loss_count,
        ))

    def test_limit_math_requires_explicit_regime(self):
        unknown = compute_limit_fact(
            stock_id="000001.SZ",
            trade_date=date(2026, 12, 3),
            close=Decimal("12.10"),
            pre_close=Decimal("12.11"),
            regime=None,
        )
        self.assertEqual(LimitStatus.UNKNOWN, unknown.status)
        fact = compute_limit_fact(
            stock_id="000001.SZ",
            trade_date=date(2026, 12, 3),
            close=Decimal("12.10"),
            pre_close=Decimal("12.11"),
            regime=LimitRegimeEvidence(
                board=Board.MAIN,
                ratio=Decimal("0.10"),
                source_ref="explicit-test-evidence",
            ),
        )
        self.assertEqual(Decimal("13.32"), fact.limit_up_price)
        self.assertEqual(Decimal("10.90"), fact.limit_down_price)
        self.assertEqual(LimitStatus.NORMAL, fact.status)

    def test_streak_exhausted_history_is_unknown_not_exact(self):
        streak = compute_streak(
            (LimitStatus.LIMIT_UP, LimitStatus.LIMIT_UP),
            chain_start_observed=False,
        )
        self.assertIsNone(streak.value)
        self.assertEqual(2, streak.lower_bound)
        self.assertEqual("HISTORY_EXHAUSTED", streak.reason)

    def test_loss_effect_incomplete_inputs_is_not_complete(self):
        result = compute_loss_effect(
            big_loss_count=117,
            limit_up_count=0,
            limit_unknown_count=1,
        )
        self.assertIsNone(result.value)
        self.assertEqual("LIMIT_FACTS_INCOMPLETE", result.reason)

    def test_big_bull_uses_owner_pending_greater_or_equal_interpretation(self):
        for board, pct, threshold in (
            (Board.MAIN, "6", "6"),
            (Board.CHINEXT, "12", "12"),
            (Board.STAR, "12", "12"),
            (Board.BSE, "18", "18"),
        ):
            fact = compute_big_bull(board, Decimal(pct))
            self.assertTrue(fact.is_big_bull)
            self.assertEqual(Decimal(threshold), fact.threshold_pct)
            self.assertEqual(">=", fact.comparison)


if __name__ == "__main__":
    unittest.main()
