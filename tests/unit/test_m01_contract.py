from __future__ import annotations

import unittest
from datetime import date
from decimal import Decimal

from core.contracts.m01 import (
    A_CLASS_INDICATORS,
    AvailabilityStatus,
    Scope,
    indicator_availability,
)
from engines.market_state_engine.m01_facts import (
    Board,
    LimitRegimeEvidence,
    LimitStatus,
    RelayMember,
    compute_big_bull,
    compute_breadth,
    compute_limit_fact,
    compute_loss_effect,
    compute_relay,
    compute_streak,
    tushare_large_net,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter


class M01ContractTests(unittest.TestCase):
    def test_a_class_registry_is_exactly_24(self):
        self.assertEqual(24, len(A_CLASS_INDICATORS))
        self.assertEqual(24, len(set(A_CLASS_INDICATORS)))
        self.assertIn("FLOW.F10.NET", A_CLASS_INDICATORS)

    def test_df01_capabilities_declare_units_and_evidence(self):
        capabilities = {item.capability_id: item for item in PostgresM01Adapter.capabilities()}
        self.assertEqual(18, len(capabilities))
        self.assertTrue({
            "discover_jiuyan_committed_batch",
            "read_df07_limit_facts",
            "read_ths_hot_reasons",
        } <= set(capabilities))
        self.assertIn(("amount_yuan", "CNY"), capabilities["read_equity_daily"].units)
        self.assertIn(
            ("amounts", "CNY-already-converted"),
            capabilities["read_moneyflow"].units,
        )

    def test_scoped_quality_is_unknown_for_no_data_and_partial_for_missing_key(self):
        scope = Scope.ids("000001.SZ", "000002.SZ")
        requested = ("000001.SZ@2026-12-03", "000002.SZ@2026-12-03")
        missing = PostgresM01Adapter._scoped_result(
            rows=(),
            source="test-source",
            scope=scope,
            requested_keys=requested,
            returned_keys=(),
        )
        partial = PostgresM01Adapter._scoped_result(
            rows=("one-row",),
            source="test-source",
            scope=scope,
            requested_keys=requested,
            returned_keys=("000001.SZ@2026-12-03",),
        )
        self.assertEqual("UNKNOWN", missing.quality)
        self.assertEqual("PARTIAL", partial.quality)
        self.assertEqual(requested, partial.requested_keys)
        self.assertEqual(("000001.SZ@2026-12-03",), partial.returned_keys)
        self.assertIn("MISSING_REQUESTED_KEY", {item.code for item in partial.diagnostics})

    def test_source_failure_is_failed_not_empty_success(self):
        result = PostgresM01Adapter._failed(
            "test-source", Scope.ids("000001.SZ"), RuntimeError("unavailable")
        )
        self.assertEqual("FAILED", result.quality)
        self.assertEqual("FAILED_SOURCE", result.diagnostics[0].code)

    def test_nonzero_index_b_fields_are_still_blocked(self):
        values = PostgresM01Adapter._blocked_index_b_fields(
            {
                "market": "1",
                "index_code": "000001",
                "trade_date": date(2026, 12, 3),
                "pre_close": Decimal("3667.755"),
                "pct_chg": Decimal("1.25"),
                "amount": Decimal("999"),
            }
        )
        self.assertEqual((None, None, None), values[:3])
        self.assertEqual(
            {"pre_close", "pct_chg", "amount"},
            {item.field for item in values[3]},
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
            legal_scope_members=("000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ"),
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
        self.assertEqual(Decimal("0.75"), breadth.coverage)

    def test_breadth_rejects_duplicates_extra_and_missing_members(self):
        breadth = compute_breadth(
            (
                ("000001.SZ", Decimal("1")),
                ("000001.SZ", Decimal("2")),
                ("000003.SZ", Decimal("1")),
            ),
            legal_scope_members=("000001.SZ", "000002.SZ"),
            scope_complete=True,
        )
        self.assertLessEqual(breadth.coverage or Decimal("0"), Decimal("1"))
        self.assertEqual("UNKNOWN", breadth.quality)
        self.assertIn("CONFLICT_DUPLICATE_KEY:000001.SZ", breadth.diagnostics)
        self.assertIn("EXTRA_SCOPE_MEMBER:000003.SZ", breadth.diagnostics)
        self.assertIn("MISSING_SCOPE_MEMBER:000002.SZ", breadth.diagnostics)

    def test_limit_math_requires_explicit_regime(self):
        unknown = compute_limit_fact(
            stock_id="000001.SZ",
            trade_date=date(2026, 12, 3),
            close=Decimal("12.10"),
            pre_close=Decimal("12.11"),
            regime=None,
        )
        self.assertEqual(LimitStatus.UNKNOWN, unknown.status)
        self.assertEqual("BLOCKED_LIMIT_REGIME_EVIDENCE", unknown.reason)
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
        self.assertIsNone(fact.limit_up_price)
        self.assertIsNone(fact.limit_down_price)
        self.assertEqual(LimitStatus.UNKNOWN, fact.status)
        self.assertEqual("BLOCKED_LIMIT_REGIME_EVIDENCE", fact.reason)

    def test_streak_exhausted_history_is_unknown_not_exact(self):
        streak = compute_streak(
            (LimitStatus.LIMIT_UP, LimitStatus.LIMIT_UP),
            chain_start_observed=False,
        )
        self.assertIsNone(streak.value)
        self.assertEqual(0, streak.lower_bound)
        self.assertEqual("BLOCKED", streak.quality)
        self.assertEqual("BLOCKED_LIMIT_AND_HALT_EVIDENCE", streak.reason)

    def test_loss_effect_incomplete_inputs_is_not_complete(self):
        result = compute_loss_effect(
            big_loss_count=117,
            limit_up_count=0,
            limit_unknown_count=1,
        )
        self.assertIsNone(result.value)
        self.assertEqual("BLOCKED", result.quality)
        self.assertEqual("BLOCKED_LIMIT_FACT_COVERAGE", result.reason)

    def test_big_bull_uses_owner_pending_greater_or_equal_interpretation(self):
        for board, pct, threshold in (
            (Board.MAIN, "6", "6"),
            (Board.CHINEXT, "12", "12"),
            (Board.STAR, "12", "12"),
            (Board.BSE, "18", "18"),
        ):
            fact = compute_big_bull(board, Decimal(pct))
            self.assertIsNone(fact.is_big_bull)
            self.assertEqual(Decimal(threshold), fact.threshold_pct)
            self.assertEqual("UNAVAILABLE", fact.comparison)
            self.assertEqual("BLOCKED", fact.quality)
            self.assertEqual("OWNER_CONFIRMATION_PENDING_GE_COMPARISON", fact.reason)

    def test_relay_has_no_positive_production_result(self):
        result = compute_relay(
            (
                RelayMember(
                    "000001.SZ",
                    1,
                    Decimal("10"),
                    LimitStatus.LIMIT_UP,
                    2,
                ),
            )
        )
        self.assertEqual("BLOCKED", result.quality)
        self.assertEqual("BLOCKED_STREAK_FACT_COVERAGE", result.reason)
        self.assertEqual(0, result.queue_size)


if __name__ == "__main__":
    unittest.main()
