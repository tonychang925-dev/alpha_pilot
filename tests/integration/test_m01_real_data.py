from __future__ import annotations

import json
import os
import unittest
from datetime import date, datetime
from decimal import Decimal

from core.contracts.m01 import Scope
from engines.market_state_engine.m01_facts import (
    Board,
    LimitRegimeEvidence,
    LimitStatus,
    compute_breadth,
    compute_limit_fact,
    compute_streak,
    tushare_large_net,
)
from source_adapters.market.m01_postgres import PostgresM01Adapter, psycopg2_connection_factory


RUN_REAL = os.environ.get("M01_REAL_DB") == "1"
DB_DSN = os.environ.get("M01_DB_DSN", "dbname=stock_data_test host=127.0.0.1 port=5432")
PURPOSE = "M01_CONTRACT_V03_ACCEPTANCE"
DAY = date(2026, 12, 3)


@unittest.skipUnless(RUN_REAL, "set M01_REAL_DB=1 for SELECT-only acceptance")
class M01RealDataAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adapter = PostgresM01Adapter(
            psycopg2_connection_factory(DB_DSN),
            allowed_all_purposes={PURPOSE},
        )
        cls.actual = {}

    @classmethod
    def tearDownClass(cls):
        print("M01_REAL_ACTUAL=" + json.dumps(cls.actual, ensure_ascii=False, sort_keys=True))

    def test_t1_equity_calendar_and_empty_scope(self):
        calendar = self.adapter.read_calendar(
            exchange="SSE", start_date=DAY, end_date=DAY, purpose=PURPOSE
        )
        equity = self.adapter.read_equity_daily(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
        )
        empty = self.adapter.read_equity_daily(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.empty(),
            purpose=PURPOSE,
        )
        self.assertEqual(1, len(calendar.rows))
        self.assertTrue(calendar.rows[0].is_open)
        self.assertEqual(date(2026, 12, 2), calendar.rows[0].prev_trade_date)
        self.assertEqual(1, len(equity.rows))
        row = equity.rows[0]
        self.assertEqual(
            (
                Decimal("12.1800"),
                Decimal("12.2000"),
                Decimal("12.0200"),
                Decimal("12.1000"),
                Decimal("12.1100"),
                Decimal("-0.0826"),
                Decimal("966968.8400"),
                Decimal("1170803424.9000"),
            ),
            (
                row.open,
                row.high,
                row.low,
                row.close,
                row.pre_close,
                row.pct_chg,
                row.volume_shou,
                row.amount_yuan,
            ),
        )
        self.assertEqual((), empty.rows)
        self.actual["T1"] = {
            "is_open": calendar.rows[0].is_open,
            "prev_trade_date": str(calendar.rows[0].prev_trade_date),
            "ohlc": [str(row.open), str(row.high), str(row.low), str(row.close)],
            "pre_close": str(row.pre_close),
            "pct_chg": str(row.pct_chg),
            "volume_shou": str(row.volume_shou),
            "amount_yuan": str(row.amount_yuan),
            "empty_rows": len(empty.rows),
        }

    def test_t2_index_unknown_zeros_and_snapshot_breadth(self):
        indexes = self.adapter.read_index_daily(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("1:000001"),
            purpose=PURPOSE,
        )
        equities = self.adapter.read_equity_daily(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.all(),
            purpose=PURPOSE,
        )
        self.assertEqual(1, len(indexes.rows))
        index = indexes.rows[0]
        self.assertEqual(Decimal("3657.994"), index.open.quantize(Decimal("0.001")))
        self.assertEqual(Decimal("3664.021"), index.close.quantize(Decimal("0.001")))
        self.assertIsNone(index.pre_close)
        self.assertIsNone(index.pct_chg)
        self.assertIsNone(index.amount_yuan)
        self.assertEqual("PARTIAL", indexes.quality)
        self.assertEqual(
            {"pre_close", "pct_chg", "amount"},
            {
                item.field
                for item in indexes.diagnostics
                if item.code == "BLOCKED_INDEX_B_FIELD_EVIDENCE"
            },
        )
        breadth = compute_breadth(
            tuple((row.stock_id, row.pct_chg) for row in equities.rows),
            legal_scope_members=tuple(row.stock_id for row in equities.rows),
            scope_complete=True,
        )
        self.assertEqual(5576, len(equities.rows))
        self.assertEqual((3534, 1866, 176, 0, 117), (
            breadth.advance_count,
            breadth.decline_count,
            breadth.flat_count,
            breadth.unknown_count,
            breadth.big_loss_count,
        ))
        self.assertEqual(5576, sum(row.name is None for row in equities.rows))
        self.actual["T2"] = {
            "index_open": str(index.open),
            "index_close": str(index.close),
            "index_pre_close": index.pre_close,
            "index_pct_chg": index.pct_chg,
            "index_amount_yuan": index.amount_yuan,
            "rows": breadth.total_count,
            "advance": breadth.advance_count,
            "decline": breadth.decline_count,
            "flat": breadth.flat_count,
            "unknown": breadth.unknown_count,
            "big_loss": breadth.big_loss_count,
            "empty_names": sum(row.name is None for row in equities.rows),
            "advance_ratio": str(breadth.advance_ratio),
        }

    def test_t3_strict_pit_and_raw_event_rejections(self):
        factors = self.adapter.read_adjustment_factor(
            start_date=date(2026, 12, 2),
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
        )
        strict = self.adapter.read_adjustment_factor(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
            strict_pit=True,
        )
        batch = self.adapter.read_jiuyan_batch(
            trade_date=DAY,
            batch_id="6f63c016-f755-4e2a-a1bc-fdd51ac43c28",
            purpose=PURPOSE,
        )
        self.assertEqual([Decimal("142.0699"), Decimal("142.0699")], [r.factor for r in factors.rows])
        self.assertEqual((), strict.rows)
        self.assertEqual("UNKNOWN_KNOWN_AT", strict.diagnostics[0].code)
        self.assertEqual(15, len(batch.rows[0].groups))
        self.assertEqual(107, len(batch.rows[0].members))
        self.actual["T3"] = {
            "factors": [str(r.factor) for r in factors.rows],
            "strict_pit": strict.diagnostics[0].code,
            "jiuyan_groups": len(batch.rows[0].groups),
            "jiuyan_members": len(batch.rows[0].members),
        }

    def test_t4_limit_math_and_unknown_evidence_paths(self):
        bars = self.adapter.read_equity_daily(
            start_date=date(2026, 12, 2),
            end_date=DAY,
            scope=Scope.ids("000001.SZ", "000062.SZ"),
            purpose=PURPOSE,
        )
        by_key = {(row.stock_id, row.trade_date): row for row in bars.rows}
        pingan = by_key[("000001.SZ", DAY)]
        unknown = compute_limit_fact(
            stock_id=pingan.stock_id,
            trade_date=DAY,
            close=pingan.close,
            pre_close=pingan.pre_close,
            regime=None,
        )
        self.assertEqual(LimitStatus.UNKNOWN, unknown.status)
        unapproved_regime = LimitRegimeEvidence(
            board=Board.MAIN,
            ratio=Decimal("0.10"),
            source_ref="unapproved-input-must-not-enable-positive-B-indicator",
        )
        pingan_blocked = compute_limit_fact(
            stock_id=pingan.stock_id,
            trade_date=DAY,
            close=pingan.close,
            pre_close=pingan.pre_close,
            regime=unapproved_regime,
        )
        statuses = []
        for day in (DAY, date(2026, 12, 2)):
            row = by_key[("000062.SZ", day)]
            statuses.append(
                compute_limit_fact(
                    stock_id=row.stock_id,
                    trade_date=day,
                    close=row.close,
                    pre_close=row.pre_close,
                    regime=unapproved_regime,
                ).status
            )
        streak = compute_streak(tuple(statuses), chain_start_observed=False)
        self.assertIsNone(pingan_blocked.limit_up_price)
        self.assertIsNone(pingan_blocked.limit_down_price)
        self.assertEqual(LimitStatus.UNKNOWN, pingan_blocked.status)
        self.assertEqual([LimitStatus.UNKNOWN, LimitStatus.UNKNOWN], statuses)
        self.assertIsNone(streak.value)
        self.assertEqual("BLOCKED", streak.quality)
        self.actual["T4"] = {
            "without_regime": unknown.status.value,
            "with_unapproved_regime": pingan_blocked.status.value,
            "000062_statuses": [status.value for status in statuses],
            "streak_exact": streak.value,
            "streak_lower_bound": streak.lower_bound,
            "streak_reason": streak.reason,
        }

    def test_quality_keys_cover_missing_and_partial_security_requests(self):
        missing = self.adapter.read_equity_basic(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("999999.SZ"),
            purpose=PURPOSE,
        )
        partial = self.adapter.read_equity_basic(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ", "999999.SZ"),
            purpose=PURPOSE,
        )
        self.assertEqual("UNKNOWN", missing.quality)
        self.assertEqual(("999999.SZ@2026-12-03",), missing.requested_keys)
        self.assertEqual((), missing.returned_keys)
        self.assertEqual("PARTIAL", partial.quality)
        self.assertEqual(2, len(partial.requested_keys))
        self.assertEqual(("000001.SZ@2026-12-03",), partial.returned_keys)
        self.assertIn("MISSING_REQUESTED_KEY", {item.code for item in partial.diagnostics})

    def test_f1_equity_basic_expected_keys_use_sse_trading_days(self):
        result = self.adapter.read_equity_basic(
            start_date=date(2026, 11, 27),
            end_date=date(2026, 11, 30),
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
        )
        expected = ("000001.SZ@2026-11-27", "000001.SZ@2026-11-30")
        self.assertEqual("OK", result.quality)
        self.assertEqual(expected, result.requested_keys)
        self.assertEqual(expected, result.returned_keys)
        self.assertNotIn(
            "MISSING_REQUESTED_KEY", {item.code for item in result.diagnostics}
        )

    def test_f1_unavailable_calendar_is_explicit_unknown(self):
        unavailable = PostgresM01Adapter(
            psycopg2_connection_factory(
                "dbname=m01_intentionally_absent host=127.0.0.1 port=5432 connect_timeout=1"
            ),
            allowed_all_purposes={PURPOSE},
        )
        result = unavailable.read_equity_basic(
            start_date=date(2026, 11, 27),
            end_date=date(2026, 11, 30),
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
        )
        self.assertEqual("UNKNOWN", result.quality)
        self.assertEqual("UNKNOWN_TRADING_CALENDAR", result.diagnostics[0].code)

    def test_f2_every_read_path_requires_an_authorized_purpose(self):
        unauthorized_equity = self.adapter.read_equity_daily(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_index = self.adapter.read_index_daily(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("1:000001"),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_basic = self.adapter.read_equity_basic(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_factor = self.adapter.read_adjustment_factor(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_attributes = self.adapter.read_security_attributes(
            trade_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_moneyflow = self.adapter.read_moneyflow(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_calendar = self.adapter.read_calendar(
            exchange="SSE",
            start_date=DAY,
            end_date=DAY,
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_members = self.adapter.read_theme_members(
            trade_date=DAY,
            subject_ids=("1",),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_directory = self.adapter.read_theme_directory(
            scope=Scope.all(),
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_news = self.adapter.read_raw_news(
            start_date=DAY,
            end_date=DAY,
            source_name="cls",
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_jiuyan = self.adapter.read_jiuyan_batch(
            trade_date=DAY,
            batch_id="6f63c016-f755-4e2a-a1bc-fdd51ac43c28",
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        unauthorized_jyhf = self.adapter.read_jyhf_raw(
            start_at=datetime(2026, 12, 3),
            end_at=datetime(2026, 12, 4),
            endpoint_key="market",
            purpose="NONEMPTY_BUT_UNAUTHORIZED",
        )
        bare_id = self.adapter.read_equity_daily(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001"),
            purpose=PURPOSE,
        )
        for result in (
            unauthorized_equity,
            unauthorized_index,
            unauthorized_basic,
            unauthorized_factor,
            unauthorized_attributes,
            unauthorized_moneyflow,
            unauthorized_calendar,
            unauthorized_members,
            unauthorized_directory,
            unauthorized_news,
            unauthorized_jiuyan,
            unauthorized_jyhf,
        ):
            self.assertEqual("BLOCKED", result.quality)
            self.assertEqual("BLOCKED_SOURCE_PERMISSION", result.diagnostics[0].code)
        self.assertEqual("INVALID_SECURITY_ID", bare_id.diagnostics[0].code)

    def test_n01_source_faults_are_failed_not_raised(self):
        unavailable = PostgresM01Adapter(
            psycopg2_connection_factory(
                "dbname=m01_intentionally_absent host=127.0.0.1 port=5432 connect_timeout=1"
            ),
            allowed_all_purposes={PURPOSE},
        )
        results = (
            unavailable.read_theme_directory(scope=Scope.all(), purpose=PURPOSE),
            unavailable.read_raw_news(
                start_date=DAY,
                end_date=DAY,
                source_name="cls",
                purpose=PURPOSE,
            ),
            unavailable.read_jyhf_raw(
                start_at=datetime(2026, 12, 3),
                end_at=datetime(2026, 12, 4),
                endpoint_key="market",
                purpose=PURPOSE,
            ),
        )
        for result in results:
            self.assertEqual("FAILED", result.quality)
            self.assertEqual("FAILED_SOURCE", result.diagnostics[0].code)

    def test_t5_moneyflow_units_and_net(self):
        flows = self.adapter.read_moneyflow(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
        )
        self.assertEqual(1, len(flows.rows))
        row = flows.rows[0]
        values = (row.buy_elg_yuan, row.buy_lg_yuan, row.sell_elg_yuan, row.sell_lg_yuan)
        self.assertEqual(
            (
                Decimal("282800200.00"),
                Decimal("269196200.00"),
                Decimal("266520300.00"),
                Decimal("270642000.00"),
            ),
            values,
        )
        net = tushare_large_net(*values)
        self.assertEqual(Decimal("14834100.00"), net.value)
        self.actual["T5"] = {
            "buy_elg_yuan": str(row.buy_elg_yuan),
            "buy_lg_yuan": str(row.buy_lg_yuan),
            "sell_elg_yuan": str(row.sell_elg_yuan),
            "sell_lg_yuan": str(row.sell_lg_yuan),
            "large_net_yuan": str(net.value),
            "source": row.source,
            "endpoint": row.source_endpoint,
            "semantic_type": row.semantic_type,
            "quality": row.source_quality,
        }

    def test_a_class_auxiliary_read_surfaces(self):
        basic = self.adapter.read_equity_basic(
            start_date=DAY,
            end_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
        )
        attributes = self.adapter.read_security_attributes(
            trade_date=DAY,
            scope=Scope.ids("000001.SZ"),
            purpose=PURPOSE,
        )
        members = self.adapter.read_theme_members(
            trade_date=DAY,
            subject_ids=("1",),
            purpose=PURPOSE,
        )
        self.assertEqual(Decimal("0.4983"), basic.rows[0].turnover_rate_pct)
        self.assertEqual(Decimal("1.1849"), basic.rows[0].turnover_rate_f_pct)
        self.assertIsNone(basic.rows[0].volume_ratio)
        self.assertEqual("OK", basic.quality)
        self.assertEqual(("000001.SZ@2026-12-03",), basic.requested_keys)
        self.assertEqual(basic.requested_keys, basic.returned_keys)
        self.assertEqual(date(1991, 4, 3), attributes.rows[0].list_date)
        self.assertEqual("平安银行", attributes.rows[0].name)
        member = next(row for row in members.rows if row.stock_source_id == "002826")
        self.assertEqual("tushare_join_subject_stock_daily_20261203", member.source_batch)
        self.actual["A_aux"] = {
            "turnover_rate_pct": str(basic.rows[0].turnover_rate_pct),
            "turnover_rate_f_pct": str(basic.rows[0].turnover_rate_f_pct),
            "volume_ratio": basic.rows[0].volume_ratio,
            "list_date": str(attributes.rows[0].list_date),
            "historical_name": attributes.rows[0].name,
            "member_subject": member.subject_source_id,
            "member_stock": member.stock_source_id,
            "member_batch": member.source_batch,
        }


if __name__ == "__main__":
    unittest.main(verbosity=2)
