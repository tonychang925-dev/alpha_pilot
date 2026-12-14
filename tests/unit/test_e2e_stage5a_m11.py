"""Stage-5a M11 tests: real DTOs and real functions only.

No mock/stub/fake/fallback.  Constructed DTO inputs exercise the pure
adaptation; they are not claimed as real-database facts (the read-only real
run and reconciliation are reported separately).  A/B and the code-table
dates follow 7694640268 / 7695241765.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
import unittest

from core.contracts.m01 import Df07LimitFactRow, Df07LimitFactsSnapshot
from core.contracts.m05 import ArtifactStatus as A, PublishEligibility as P
from core.contracts.m11 import (
    CalendarDayView, IndependentTwoBoardObservationRequest,
    M11_CONTRACT_DIAGNOSTIC_CODES, M01StockBatchReadResult,
    READ_SEMANTICS_PHASE1A, SecurityBoard, TriStateEval)
from engines.theme_engine.m11_strong_stock import (
    evaluate_independent_two_board_observation)
from runtime.e2e_stage5a_m11 import (
    AP_R18F_GATE_EFFECTIVE_DATE, AP_R18F_RETROACTIVITY_DISCLOSURE,
    APPROVED_CODE_TABLE_ROWS, C_GATE_APPLIED, CODE_TABLE_DATE_DISCLOSURE,
    CUTOFF_AT, Df07Day, LEGAL_EMPTY_VERSION, PURPOSE,
    ISOLATED_SCHEMA, M11_DIGEST_ROUTE, M11_TYPED_JSON_EXISTING_CLASSES,
    M11_TYPED_JSON_NEW_CLASSES, SSE_ONLY_LIMITATIONS,
    STAGE5A_M11_EVIDENCE_DISCLOSURES, adapt_stock_facts,
    cap_publish_eligibility, classify_sse_board, code_table_content_sha256,
    code_table_ref, df07_window_status, legal_empty_row, m11_diagnostic,
    project_legal_empty_pool, require_sse_universe, split_df07_universe,
    code_table_preimage, make_universe_scope_ref, stock_set_sha256,
    universe_scope_preimage, validate_legal_empty_row,
)
from source_adapters.market.m12_postgres import FROZEN_TYPED_JSON_CLASSES

T = date(2026, 12, 3)
DAYS = tuple(T - timedelta(days=i) for i in range(10))  # shape only; calendar is caller's


def row(day, status="NORMAL", stock="688001.SH", **over):
    base = dict(stock_id=stock, code6=stock[:6], trade_date=day, status=status,
                is_st=False, board="STAR", has_bar=True, close=Decimal("10.00"),
                pre_close=Decimal("10.00"), list_date=date(2020, 1, 1),
                new_listing=False, reason_codes=())
    base.update(over)
    return Df07LimitFactRow(**base)


def days(statuses, stock="688001.SH", **over):
    out = []
    for day, status in zip(DAYS, statuses):
        out.append(Df07Day(day, "COMPLETE",
                           None if status is None else row(day, status, stock, **over)))
    return tuple(out)


class CodeTableTests(unittest.TestCase):
    def test_approved_rows_and_closed_unknown(self):
        self.assertEqual((SecurityBoard.STAR_688, None), classify_sse_board("688001.SH"))
        self.assertEqual((SecurityBoard.STAR_688, None), classify_sse_board("689001.SH"))
        for prefix in ("600", "601", "603", "605"):
            self.assertEqual((SecurityBoard.MAIN, None),
                             classify_sse_board(f"{prefix}001.SH"), prefix)
        for prefix in ("900", "300"):
            board, reason = classify_sse_board(f"{prefix}001.SH")
            self.assertIsNone(board, prefix)
            self.assertEqual("BOARD_CODE_TABLE_OUTSIDE", reason)
        self.assertEqual("BOARD_SUFFIX_CONFLICT", classify_sse_board("688001.SZ")[1])
        for bad in ("68801.SH", "6880011.SH", "68800A.SH", "688001", "688001.sh"):
            self.assertEqual((None, "BOARD_STOCK_ID_INVALID"), classify_sse_board(bad), bad)
        self.assertEqual({"600", "601", "603", "605", "688", "689"},
                         {r.prefix3 for r in APPROVED_CODE_TABLE_ROWS})
        self.assertTrue(all("7694640268" in r.basis_ref
                            for r in APPROVED_CODE_TABLE_ROWS))

    def test_hash_jcs_preimage_and_date_bound(self):
        self.assertTrue(all(r.effective_range_resolved
                            and r.effective_from == date(2025, 9, 1)
                            and r.effective_to is None
                            for r in APPROVED_CODE_TABLE_ROWS))
        preimage = code_table_preimage()
        parsed = json.loads(preimage)
        self.assertEqual({"version", "rows"}, set(parsed))
        self.assertEqual(6, len(parsed["rows"]))
        for row in parsed["rows"]:
            self.assertEqual({"exchange", "suffix", "prefix3", "board",
                              "effective_from", "effective_to", "basis_ref"},
                             set(row))
            self.assertIsNone(row["effective_to"])
        self.assertIn('"effective_to":null', preimage)
        self.assertEqual(hashlib.sha256(preimage.encode()).hexdigest(),
                         code_table_content_sha256())
        self.assertEqual(
            "SSE_BOARD_CODE_TABLE-v1:"
            "5eb402f0dd61f182ff9ce119521e8b0d3c0bc7a6b3dfba619ec742f8ef5d434d",
            code_table_ref())
        self.assertEqual((None, "BOARD_CODE_TABLE_OUTSIDE_EFFECTIVE_RANGE"),
                         classify_sse_board("600001.SH",
                                            trade_date=date(2025, 8, 31)))
        self.assertIn("only the stage5a authorised applicability lower bound",
                      CODE_TABLE_DATE_DISCLOSURE)

    def test_df07_default_hash_preimage_unchanged(self):
        from source_adapters.market.m01_postgres import _stage2_content_hash
        rows = [{"stock_id": "600001.SH", "status": "NORMAL"}]
        manual = hashlib.sha256(json.dumps(
            {"kind": "DF07_LIMIT_FACTS", "trade_date": "2026-12-03",
             "rows": rows}, ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False).encode()).hexdigest()
        self.assertEqual(manual, _stage2_content_hash(
            "DF07_LIMIT_FACTS", T, rows))
        self.assertNotEqual(manual, _stage2_content_hash(
            "DF07_LIMIT_FACTS", T, rows, board_code_table_ref=code_table_ref()))

    def test_b_retroactivity_disclosure_and_c_gate(self):
        self.assertEqual(date(2026, 12, 4), AP_R18F_GATE_EFFECTIVE_DATE)
        self.assertIs(False, C_GATE_APPLIED)
        self.assertIn(AP_R18F_RETROACTIVITY_DISCLOSURE, SSE_ONLY_LIMITATIONS)
        self.assertEqual((AP_R18F_RETROACTIVITY_DISCLOSURE,
                          CODE_TABLE_DATE_DISCLOSURE),
                         STAGE5A_M11_EVIDENCE_DISCLOSURES)
        self.assertIn(CODE_TABLE_DATE_DISCLOSURE, SSE_ONLY_LIMITATIONS)
        for text in ("2026-12-04", "2026-12-03", "retroactively applied with gates",
                     "internal replay only", "not rewritten", "no exemption",
                     "no extension beyond this package"):
            self.assertIn(text, AP_R18F_RETROACTIVITY_DISCLOSURE)


class LegalEmptyTests(unittest.TestCase):
    def test_exact_row_passes_only_isolated_m11(self):
        good = legal_empty_row()
        self.assertIsNone(validate_legal_empty_row(
            good, schema=ISOLATED_SCHEMA, principal_id="M11"))
        out = project_legal_empty_pool(good, schema=ISOLATED_SCHEMA, principal_id="M11")
        self.assertIs(A.COMPLETE, out.read_status)
        self.assertEqual((), out.active_records)
        self.assertIs(False, out.contains_same_day_t_cmd_changes)
        self.assertEqual(CUTOFF_AT, out.cutoff_at)

    def test_every_key_violation_refused(self):
        cases = [
            dict(snapshot_domain="ACTIVE_POOL_T_MINUS_1"),
            dict(snapshot_version="other"), dict(trade_date=date(2026, 12, 4)),
            dict(snapshot_as_of_basis="OTHER"),
            dict(contains_same_day_t_cmd_changes=True),
            dict(contains_same_day_t_cmd_changes=0),
            dict(coverage_status="UNKNOWN"),
            dict(is_verified_legal_empty=False), dict(is_verified_legal_empty=1),
            dict(seed_provenance="R_A3_20261204_FROZEN_SEED"),
            dict(records=[{"stock_id": "688001.SH"}]),
            dict(isolated_unconfirmed_candidates=[{"stock_id": "X"}]),
            dict(candidate_channel_status="OK"),
        ]
        for over in cases:
            bad = {**legal_empty_row(), **over}
            self.assertIsNotNone(validate_legal_empty_row(
                bad, schema=ISOLATED_SCHEMA, principal_id="M11"), over)
            self.assertIs(A.BLOCKED, project_legal_empty_pool(
                bad, schema=ISOLATED_SCHEMA, principal_id="M11").read_status)
        missing = legal_empty_row(); del missing["coverage_status"]
        self.assertIsNotNone(validate_legal_empty_row(
            missing, schema=ISOLATED_SCHEMA, principal_id="M11"))
        # public same literals and non-M11 principal are refused
        self.assertEqual("schema", validate_legal_empty_row(
            legal_empty_row(), schema="public", principal_id="M11"))
        self.assertEqual("principal_id", validate_legal_empty_row(
            legal_empty_row(), schema=ISOLATED_SCHEMA, principal_id="M08"))


class AdaptationTests(unittest.TestCase):
    def test_exact_streak_counts_and_attr(self):
        fact = adapt_stock_facts("688001.SH", days(
            ["LIMIT_UP", "LIMIT_UP", "LIMIT_UP", "NORMAL", "LIMIT_UP",
             "NORMAL", "LIMIT_UP"]))
        self.assertIs(A.COMPLETE, fact.df07_limit_status)
        self.assertEqual((True, True, 3), (fact.is_limit_up_t,
                                            fact.is_limit_up_t_minus_1, fact.streak_days))
        self.assertEqual((4, False, 5), (fact.lu_count_6d,
                                          fact.lu_window_6d_has_unknown, fact.lu_count_7d))
        self.assertIs(SecurityBoard.STAR_688, fact.board)
        self.assertIsNone(fact.halt_status)
        self.assertIsNone(fact.original_theme_attribution_ref)

    def test_earlier_unknown_voids_streak_keeps_lower_bound_counts(self):
        fact = adapt_stock_facts("688001.SH", days(
            ["LIMIT_UP", "LIMIT_UP", "UNKNOWN", "NORMAL", "NORMAL",
             "NORMAL", "NORMAL"]))
        self.assertIs(A.UNKNOWN, fact.df07_limit_status)
        self.assertIsNone(fact.streak_days)
        self.assertIsNone(fact.is_limit_up_t)
        self.assertEqual((2, True, 2), (fact.lu_count_6d,
                                         fact.lu_window_6d_has_unknown, fact.lu_count_7d))

    def test_t_or_prev_unjudgable_counts_none(self):
        for statuses in (["UNKNOWN"] + ["NORMAL"] * 6,
                         ["LIMIT_UP", "UNKNOWN"] + ["NORMAL"] * 5,
                         ["NORMAL", None] + ["NORMAL"] * 5,
                         ["NOT_APPLICABLE"] + ["NORMAL"] * 6):
            fact = adapt_stock_facts("688001.SH", days(statuses))
            self.assertIs(A.UNKNOWN, fact.df07_limit_status, statuses)
            self.assertEqual((None, None, None), (fact.lu_count_6d,
                                                   fact.lu_window_6d_has_unknown,
                                                   fact.lu_count_7d))

    def test_na_terminator_and_diagnostic_reason(self):
        fact = adapt_stock_facts("688001.SH", days(
            ["LIMIT_UP", "LIMIT_UP", "NOT_APPLICABLE", "NORMAL", "NORMAL",
             "NORMAL", "NORMAL"]))
        self.assertEqual(2, fact.streak_days)
        self.assertTrue(any(d.message.startswith("NOT_APPLICABLE:")
                            and d.code == "M11_M01_ROWS_MISSING_UNKNOWN"
                            and d.key == ("688001.SH",) for d in fact.diagnostics))

    def test_outside_table_attr_unknown_no_board_carry(self):
        fact = adapt_stock_facts("900001.SH", days(
            ["UNKNOWN"] * 7, stock="900001.SH", board=None,
            reason_codes=("MAIN_BOARD_IDENTITY_UNPROVEN",)))
        self.assertIs(A.UNKNOWN, fact.security_attr_status)
        self.assertIsNone(fact.board); self.assertIsNone(fact.is_st)
        self.assertIn("M11_ROLE_IDENTITY_UNKNOWN_HOLD",
                      {d.code for d in fact.diagnostics})
        self.assertTrue({d.code for d in fact.diagnostics}
                        <= M11_CONTRACT_DIAGNOSTIC_CODES)

    def test_approved_main_row_attr_complete_when_df07_supplies_status(self):
        # Constructed DTO only: current M01 default DF-07 still returns
        # MAIN_BOARD_IDENTITY_UNPROVEN; explicit table parameter is pending.
        fact = adapt_stock_facts("600001.SH", days(
            ["NORMAL"] * 7, stock="600001.SH", board=None))
        self.assertIs(A.COMPLETE, fact.security_attr_status)
        self.assertIs(SecurityBoard.MAIN, fact.board)
        self.assertIs(False, fact.is_st)

    def test_open_chain_above_bound_is_caller_error_and_window_propagation(self):
        with self.assertRaises(ValueError):
            adapt_stock_facts("688001.SH", days(["LIMIT_UP"] * 7))
        good = list(days(["NORMAL"] * 8))
        self.assertIsNone(df07_window_status(good))
        good[3] = Df07Day(good[3].trade_date, "BLOCKED", None)
        self.assertIs(A.BLOCKED, df07_window_status(good))
        good[3] = Df07Day(good[3].trade_date, "FAILED", None)
        self.assertIs(A.FAILED, df07_window_status(good))

    def test_unmapped_reason_raises(self):
        with self.assertRaises(ValueError):
            m11_diagnostic("SOMETHING_NEW", "688001.SH")
        d = m11_diagnostic("STREAK_COVERAGE_EXHAUSTED_2025-09-01", "688001.SH")
        self.assertEqual("M11_CALENDAR_UNKNOWN", d.code)


    def test_broken_board_mismatch_unknown_and_calendar_bound(self):
        diag = m11_diagnostic("BROKEN_BOARD_SOURCE_MISMATCH", "688001.SH")
        self.assertEqual("M11_M01_FACT_CONTRADICTION_BLOCKED", diag.code)
        fact = adapt_stock_facts(
            "688001.SH", days(["LIMIT_UP", "LIMIT_UP"] + ["NORMAL"] * 5),
            broken_board=(TriStateEval.UNKNOWN, diag))
        self.assertIs(A.UNKNOWN, fact.df07_limit_status)
        self.assertIsNone(fact.streak_days)
        bound = adapt_stock_facts(
            "688001.SH", days(["LIMIT_UP"] * 7), calendar_exhausted=True)
        self.assertIs(A.UNKNOWN, bound.df07_limit_status)
        self.assertTrue(any(
            d.code == "M11_CALENDAR_UNKNOWN"
            and d.message == "STREAK_COVERAGE_EXHAUSTED_2025-09-01"
            for d in bound.diagnostics))

    def test_market_df07_none_or_false_whole_batch_blocked(self):
        fact = adapt_stock_facts("688001.SH", days(["NORMAL"] * 7))
        request = IndependentTwoBoardObservationRequest(
            trade_date=T, cutoff_at=CUTOFF_AT, run_id="unit",
            purpose=PURPOSE,
            observation_pool_snapshot_version=LEGAL_EMPTY_VERSION,
            universe_scope_ref="m11-e2-sse-scope-v1:" + "0" * 64,
            universe_stock_ids=("688001.SH",), persist_to_m12=False)
        for available in (None, False):
            out = evaluate_independent_two_board_observation(
                request,
                calendar=CalendarDayView(A.COMPLETE, "SSE", T, True,
                                         date(2026, 12, 2)),
                pool_snapshot=project_legal_empty_pool(
                    legal_empty_row(), schema=ISOLATED_SCHEMA,
                    principal_id="M11"),
                stock_batch=M01StockBatchReadResult(
                    A.PARTIAL, T, READ_SEMANTICS_PHASE1A, available, (fact,)))
            self.assertIsNone(out.artifact)
            self.assertIs(A.BLOCKED, out.job_status)


class UniverseAndRegistrationTests(unittest.TestCase):
    def test_split_guard_hash_and_publish_cap(self):
        snap = Df07LimitFactsSnapshot("COMPLETE", T, (
            row(T, stock="688001.SH"), row(T, stock="000001.SZ"),
            row(T, stock="830001.BJ")), "h" * 64, "SSE_ONLY_UNPROVEN_FOR_SZSE_BSE")
        self.assertEqual((("688001.SH",), ("000001.SZ",), ("830001.BJ",)),
                         split_df07_universe(snap))
        require_sse_universe(("688001.SH",))
        with self.assertRaises(ValueError):
            require_sse_universe(("688001.SH", "000001.SZ"))
        self.assertEqual(stock_set_sha256(["b", "a"]), stock_set_sha256(["a", "b"]))
        self.assertEqual(64, len(stock_set_sha256([])))
        self.assertIs(P.PUBLISHABLE_WITH_LIMITS, cap_publish_eligibility(P.PUBLISHABLE))
        self.assertIs(P.WITHHELD, cap_publish_eligibility(P.WITHHELD))

    def test_scope_ref_exact_jcs_keys(self):
        kwargs = dict(trade_date=T, df07_content_hash="a" * 64,
                      sse=("600001.SH",), szse=("000001.SZ",), bse=(),
                      code_table=code_table_ref(),
                      calendar_basis="SSE_ONLY_UNPROVEN_FOR_SZSE_BSE")
        parsed = json.loads(universe_scope_preimage(**kwargs))
        self.assertEqual(
            {"trade_date", "sse_only", "df07_content_hash", "sse_set_sha256",
             "szse_excluded_set_sha256", "bse_excluded_set_sha256",
             "code_table_ref", "calendar_basis"}, set(parsed))
        self.assertIs(True, parsed["sse_only"])
        self.assertTrue(make_universe_scope_ref(**kwargs).startswith(
            "m11-e2-sse-scope-v1:"))

    def test_registration_inventory_against_real_whitelist(self):
        self.assertEqual(("M11", "M11-DIGEST-v1",
                          "INDEPENDENT_TWO_BOARD_OBSERVATION"), M11_DIGEST_ROUTE)
        self.assertEqual(17, len(M11_TYPED_JSON_NEW_CLASSES))
        self.assertTrue(set(M11_TYPED_JSON_EXISTING_CLASSES) <= FROZEN_TYPED_JSON_CLASSES)
        self.assertFalse(set(M11_TYPED_JSON_NEW_CLASSES)
                         & set(M11_TYPED_JSON_EXISTING_CLASSES))


if __name__ == "__main__":
    unittest.main()
