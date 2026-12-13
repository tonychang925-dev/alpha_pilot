"""Stage-2 fix items 1/2: index price normalization + equity hard anchor.

Zero doubles: real functions on measured 2026-12-03 source values
(5432 SELECT-only, 2026-12-13) and real DTOs; no connection, no port
stand-in.  Real save/readback is the formal-chain acceptance.
"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from core.contracts.m01 import Diagnostic, ReadResult, Scope
from engines.market_state_engine.m02_equity_anchor import (
    assemble_equity_daily_anchor,
    compute_equity_anchor_content_digest,
    derive_equity_anchor_natural_version_key,
)
from engines.support_engine.m12_collaboration import default_digest_verifiers
from engines.support_engine.rs05_internal_anchor import ANCHOR_CUTOFF_AT
from runtime.e2e_stage2_common import stage2_context
from runtime.e2e_stage2_m02m04 import build_equity_anchor_save_request
from source_adapters.market.m01_postgres import EquityDailyRow, normalize_index_price
from source_adapters.market.m12_postgres import decode_typed_json, encode_typed_json

DAY = date(2026, 12, 3)
# 5432 index_daily_kline 1:000001 2026-12-03 akshare 原值（unconstrained
# numeric 里的 float64 精确展开，2026-12-13 只读实测）。
SSE_RAW = {
    "open": Decimal("3657.99400000000014188117347657680511474609375"),
    "high": Decimal("3673.7629999999999199644662439823150634765625"),
    "low": Decimal("3649.46599999999989449861459434032440185546875"),
    "close": Decimal("3664.02100000000018553691916167736053466796875"),
}
SSE_EXPECTED = {"open": "3657.994", "high": "3673.763",
                "low": "3649.466", "close": "3664.021"}


class TestNormalizeIndexPrice(unittest.TestCase):
    def test_sse_float64_expansions_recover_exactly_3dp(self):
        for field, raw in SSE_RAW.items():
            with self.subTest(field=field):
                self.assertEqual(raw, Decimal(float(raw)))  # 确为 float64 展开
                got = normalize_index_price(raw)
                self.assertEqual(Decimal(SSE_EXPECTED[field]), got)
                self.assertEqual(SSE_EXPECTED[field], str(got))  # 恰 3 位字面
        self.assertIs(True, normalize_index_price(SSE_RAW["close"])
                      == Decimal("3664.021"))

    def test_plain_decimals_at_or_above_source_precision(self):
        self.assertEqual("3664.021", str(normalize_index_price(Decimal("3664.021"))))
        self.assertEqual("3664.020", str(normalize_index_price(Decimal("3664.02"))))
        self.assertEqual("3664.000", str(normalize_index_price(Decimal("3664"))))
        self.assertIsNone(normalize_index_price(None))

    def test_sub_milli_information_is_refused_not_rounded(self):
        for value in (Decimal("3664.0215"),
                      Decimal(float(Decimal("3664.0215"))),  # 其 float64 展开
                      Decimal("NaN"), Decimal("Infinity")):
            with self.subTest(value=str(value)):
                with self.assertRaises(ValueError):
                    normalize_index_price(value)


def _row(**changes) -> EquityDailyRow:
    # 5432 stock_daily_snapshot 000001.SZ 2026-12-03 tushare 真读原值
    # （numeric(12,4)，2026-12-13 经 read_equity_daily 实测；名称为空）。
    tz = timezone(timedelta(hours=8))
    row = EquityDailyRow(
        stock_id="000001.SZ", trade_date=DAY, name=None,
        open=Decimal("12.1800"), high=Decimal("12.2000"),
        low=Decimal("12.0200"), close=Decimal("12.1000"),
        pre_close=Decimal("12.1100"), pct_chg=Decimal("-0.0826"),
        volume_shou=Decimal("966968.8400"),
        amount_yuan=Decimal("1170803424.9000"), source="tushare",
        created_at=datetime(2026, 12, 3, 16, 34, 21, 278927, tzinfo=tz),
        updated_at=datetime(2026, 12, 3, 16, 34, 21, 278927, tzinfo=tz))
    return replace(row, **changes) if changes else row


def _result(rows, quality="PARTIAL", diagnostics=None) -> ReadResult:
    if diagnostics is None:
        diagnostics = (Diagnostic("UNKNOWN_NAME", "source stock_name is empty",
                                  "name", ("000001.SZ", DAY)),)
    return ReadResult(tuple(rows), quality, "stock_daily_snapshot:tushare",
                      Scope.ids("000001.SZ"), diagnostics=tuple(diagnostics))


def _product():
    product, diagnostics = assemble_equity_daily_anchor(
        _result([_row()]), stock_id="000001.SZ", trade_date=DAY,
        cutoff_at=ANCHOR_CUTOFF_AT)
    assert product is not None and diagnostics == ()
    return product


class TestEquityDailyAnchor(unittest.TestCase):
    def test_assemble_digest_and_strict_anchor_equality(self):
        product = _product()
        self.assertEqual("PARTIAL", product.artifact_status.value)  # UNKNOWN_NAME 如实
        self.assertEqual("WITHHELD", product.digest_publish_eligibility.value)
        self.assertEqual(("12.1800", "12.2000", "12.0200", "12.1000"),
                         tuple(str(getattr(product, f))
                               for f in ("open", "high", "low", "close")))
        for field, expected in (("open", "12.18"), ("high", "12.20"),
                                ("low", "12.02"), ("close", "12.10")):
            self.assertIs(True, getattr(product, field) == Decimal(expected))
        self.assertEqual(product.content_digest,
                         compute_equity_anchor_content_digest(product))
        self.assertEqual(
            f"m02-equity-anchor-20261203-000001.SZ-{product.content_digest}",
            derive_equity_anchor_natural_version_key(
                product, verified_digest=product.content_digest))
        # 同输入确定性：摘要/自然键不含 run_id
        self.assertEqual(product, _product())

    def test_typed_json_roundtrip_exact(self):
        product = _product()
        self.assertEqual(product, decode_typed_json(encode_typed_json(product)))

    def test_verifier_accepts_real_request_and_rejects_tampering(self):
        product = _product()
        context = stage2_context("M02", run_id="fix1-unit",
                                 correlation_id="fix1-unit", trade_date=DAY)
        registry = default_digest_verifiers()
        ok = registry.verify(build_equity_anchor_save_request(product, context=context))
        self.assertTrue(ok.is_valid, ok.diagnostics)
        self.assertEqual(product.content_digest, ok.verified_digest)
        tampered = replace(product, close=Decimal("12.1100"))  # 沿用旧摘要
        bad = registry.verify(build_equity_anchor_save_request(tampered, context=context))
        self.assertFalse(bad.is_valid)
        self.assertEqual("M12_DIGEST_PAYLOAD_MISMATCH", bad.error_code)
        request = build_equity_anchor_save_request(product, context=context)
        wrong_scope = registry.verify(replace(request, target_scope_key="MARKET_WIDE"))
        self.assertFalse(wrong_scope.is_valid)
        self.assertEqual("M12_METADATA_PAYLOAD_MISMATCH", wrong_scope.error_code)

    def test_fail_closed_no_asset(self):
        cases = {
            "M02_EQUITY_ANCHOR_ROW_COUNT": [_result([]), _result([_row(), _row()])],
            "M02_EQUITY_ANCHOR_READ_BLOCKED": [_result([_row()], quality="UNKNOWN")],
            "M02_EQUITY_ANCHOR_ROW_IDENTITY": [_result([_row(stock_id="000002.SZ")])],
            # 源零值经 M01 适配器为 None：缺字段不补值
            "M02_EQUITY_ANCHOR_FIELD_MISSING": [_result([_row(close=None)])],
        }
        for code, results in cases.items():
            for result in results:
                with self.subTest(code=code, rows=len(result.rows)):
                    product, diagnostics = assemble_equity_daily_anchor(
                        result, stock_id="000001.SZ", trade_date=DAY,
                        cutoff_at=ANCHOR_CUTOFF_AT)
                    self.assertIsNone(product)
                    self.assertIn(code, [d.code for d in diagnostics])


if __name__ == "__main__":
    unittest.main()
