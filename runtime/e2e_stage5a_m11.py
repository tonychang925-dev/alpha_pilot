"""Stage-5a M11 independent two-board route (Mira #15 7691420108, 7693668654,
7694194962, 7694640268, 7695241765; appendix final 2026-12-14).

Exactly this route: the six-row SSE board code table (600/601/603/605 .SH ->
MAIN, 688/689 -> STAR_688; effective_from=2025-09-01 as the stage-5a
authorised applicability lower bound only, effective_to=null), its JCS
content hash, multi-day DF-07 in one read-only transaction with the table in
every snapshot hash preimage, the SSE-only universe scope reference, the
legal-empty internal baseline projection, and the pure E2 engine evaluation
with contract diagnostics carried into the artifact.  AP-R18(f) gates are
retroactively applied to the 2026-12-03 internal sample with disclosure;
``c_gate_applied`` stays False and halt stays unproven/UNKNOWN.

This module writes no database: 5432 is read-only, and the M12 save binding
is exposed as data for the shared close-out.  ``market_df07_available`` is
the restricted SSE-only meaning.  CURRENT_READ, never PIT.  No mock, no
fallback, no default backfill: missing facts stay UNKNOWN.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
import re
from typing import Any, Mapping, Sequence

from core.contracts.m01 import Df07LimitFactRow, Df07LimitFactsSnapshot, Diagnostic
from core.contracts.m05 import ArtifactStatus, PublishEligibility
from core.contracts.m11 import (
    CalendarDayView,
    IndependentTwoBoardObservationRequest,
    M11_CONTRACT_DIAGNOSTIC_CODES,
    M01StockAdmissionFactView,
    M01StockBatchReadResult,
    PinnedPoolSnapshotReadResult,
    READ_SEMANTICS_PHASE1A,
    SecurityBoard,
    TriStateEval,
)
from engines.market_state_engine.m01_facts import (
    Board, df07_limit_ratio, df07_price_limits)
from engines.theme_engine.m11_strong_stock import (
    compute_content_digest, evaluate_independent_two_board_observation)

TRADE_DATE = date(2026, 12, 3)
CUTOFF_AT = datetime(2026, 12, 3, 23, 59, 59,
                     tzinfo=timezone(timedelta(hours=8)))
ISOLATED_SCHEMA = "e2e_20261203_internal"
CALENDAR_OBSERVABLE_FROM = date(2025, 9, 1)

# ---------------------------------------------------------------------------
# 1. SSE board code table: A approved, dates ruled in 7695241765 item II
# ---------------------------------------------------------------------------

CODE_TABLE_VERSION = "SSE_BOARD_CODE_TABLE-v1"
_STAR_BASIS = ("stage5a appendix final 2026-12-14 M11 section II; "
               "Mira #15 7693668654; B1 688/689 STAR; Mira #15 7694640268")
_MAIN_BASIS = "Tony 2026-12-14 approval; Mira #15 7694640268"
_STOCK_ID = re.compile(r"^([0-9]{6})\.([A-Z]{2})$")


@dataclass(frozen=True)
class BoardCodeTableRow:
    exchange: str
    suffix: str
    prefix3: str
    board: SecurityBoard
    effective_from: date | None
    effective_to: date | None
    basis_ref: str
    # False means the range was not supplied.  It is distinct from a
    # resolved open-ended range (effective_to=None) and blocks hashing.
    effective_range_resolved: bool = False


# 7695241765 item II: 2025-09-01 is only the stage-5a authorised
# applicability lower bound (the approved calendar observable bound), not a
# claim about when a prefix mapping historically took effect.  null only
# means v1 sets no end date; future production reuse needs a new reviewed
# version and is never authorised by the null itself.
CODE_TABLE_EFFECTIVE_FROM = date(2025, 9, 1)
CODE_TABLE_DATE_DISCLOSURE = (
    "SSE_BOARD_CODE_TABLE-v1 effective_from=2025-09-01 is only the stage5a "
    "authorised applicability lower bound, not the historical effective "
    "date of any prefix mapping; classification before 2025-09-01 is "
    "UNKNOWN; effective_to=null only means v1 sets no end date and future "
    "production reuse requires a new reviewed version, never automatic "
    "extension of authorisation by null")
APPROVED_CODE_TABLE_ROWS: tuple[BoardCodeTableRow, ...] = tuple(
    BoardCodeTableRow("SSE", ".SH", prefix, SecurityBoard.MAIN,
                      CODE_TABLE_EFFECTIVE_FROM, None, _MAIN_BASIS, True)
    for prefix in ("600", "601", "603", "605")
) + tuple(
    BoardCodeTableRow("SSE", ".SH", prefix, SecurityBoard.STAR_688,
                      CODE_TABLE_EFFECTIVE_FROM, None, _STAR_BASIS, True)
    for prefix in ("688", "689")
)


def code_table_content_sha256(
        rows: Sequence[BoardCodeTableRow] = APPROVED_CODE_TABLE_ROWS) -> str:
    """JCS SHA-256 per 7694194962 item 3; refuse unresolved date ranges.

    The preimage object contains version and rows sorted by
    (exchange, suffix, prefix3); each row contains exactly exchange,
    suffix, prefix3, board, effective_from, effective_to and basis_ref.
    """
    unresolved = [r.prefix3 for r in rows if not r.effective_range_resolved]
    if unresolved:
        raise ValueError(
            "SSE_BOARD_CODE_TABLE-v1 effective_from/effective_to unresolved "
            f"for prefixes {unresolved!r}; hash not minted")
    preimage_rows = []
    for r in sorted(rows, key=lambda x: (x.exchange, x.suffix, x.prefix3)):
        if r.effective_from is None or (
                r.effective_to is not None and r.effective_to < r.effective_from):
            raise ValueError(f"invalid resolved effective range for {r.prefix3}")
        preimage_rows.append({
            "exchange": r.exchange, "suffix": r.suffix, "prefix3": r.prefix3,
            "board": r.board.value,
            "effective_from": r.effective_from.isoformat(),
            "effective_to": (r.effective_to.isoformat()
                             if r.effective_to is not None else None),
            "basis_ref": r.basis_ref})
    return hashlib.sha256(
        code_table_preimage(rows, _rows=preimage_rows).encode("utf-8")).hexdigest()


def code_table_preimage(
        rows: Sequence[BoardCodeTableRow] = APPROVED_CODE_TABLE_ROWS,
        *, _rows: list[dict[str, Any]] | None = None) -> str:
    """The exact JCS preimage string hashed by code_table_content_sha256."""
    if _rows is None:
        # Re-derive through the same validation by hashing first.
        code_table_content_sha256(rows)
        _rows = [{
            "exchange": r.exchange, "suffix": r.suffix, "prefix3": r.prefix3,
            "board": r.board.value,
            "effective_from": r.effective_from.isoformat(),  # type: ignore[union-attr]
            "effective_to": (r.effective_to.isoformat()
                             if r.effective_to is not None else None),
            "basis_ref": r.basis_ref}
            for r in sorted(rows, key=lambda x: (x.exchange, x.suffix, x.prefix3))]
    return json.dumps(
        {"version": CODE_TABLE_VERSION, "rows": _rows},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def code_table_ref(
        rows: Sequence[BoardCodeTableRow] = APPROVED_CODE_TABLE_ROWS) -> str:
    return f"{CODE_TABLE_VERSION}:{code_table_content_sha256(rows)}"


def classify_sse_board(
        stock_id: str,
        table: Sequence[BoardCodeTableRow] = APPROVED_CODE_TABLE_ROWS,
        *, trade_date: date = TRADE_DATE,
) -> tuple[SecurityBoard | None, str | None]:
    """Closed table lookup: (board, None) or (None, raw_reason).

    Only a 6-digit code with the exact ``.SH`` suffix enters the table.
    Outside-table prefixes, suffix conflicts and malformed ids are UNKNOWN
    (board None; ``SecurityBoard`` has no UNKNOWN member).  There is no
    else-branch classification of any kind.
    """
    match = _STOCK_ID.fullmatch(stock_id) if isinstance(stock_id, str) else None
    if match is None:
        return None, "BOARD_STOCK_ID_INVALID"
    code6, suffix = match.group(1), "." + match.group(2)
    if suffix != ".SH":
        return None, "BOARD_SUFFIX_CONFLICT"
    for row in table:
        if (row.exchange, row.suffix, row.prefix3) == ("SSE", suffix, code6[:3]):
            if row.effective_from is None or trade_date < row.effective_from \
                    or (row.effective_to is not None
                        and trade_date > row.effective_to):
                return None, "BOARD_CODE_TABLE_OUTSIDE_EFFECTIVE_RANGE"
            return row.board, None
    return None, "BOARD_CODE_TABLE_OUTSIDE"


# ---------------------------------------------------------------------------
# 2. Legal-empty internal baseline: exact row + closed narrow branch
# ---------------------------------------------------------------------------

LEGAL_EMPTY_DOMAIN = "OBSERVATION_POOL_T_MINUS_1"
LEGAL_EMPTY_VERSION = ("rs05-observation-pool-t-minus-1-20261203-"
                       "legal-empty-internal-v1")
LEGAL_EMPTY_BASIS = "T_MINUS_1_POOL_BASELINE"
LEGAL_EMPTY_SOURCE = "STAGE5A_AUTHORIZED_INTERNAL_BASELINE"  # audit/evidence only
LEGAL_EMPTY_PRINCIPAL_ID = "M11"


def legal_empty_row() -> dict[str, Any]:
    """The exact snapshot row shape (STAGE1_SHAPE columns, digest excluded).

    The internal-source literal is deliberately not a row field: it lives
    only in audit/evidence (7694194962 item 7), and schema binding is judged
    from service configuration, never from an in-row self-report.
    """
    return {
        "snapshot_domain": LEGAL_EMPTY_DOMAIN,
        "snapshot_version": LEGAL_EMPTY_VERSION,
        "trade_date": TRADE_DATE,
        "cutoff_at": CUTOFF_AT,
        "snapshot_as_of_basis": LEGAL_EMPTY_BASIS,
        "contains_same_day_t_cmd_changes": False,
        "coverage_status": "VERIFIED",
        "is_verified_legal_empty": True,
        "seed_provenance": None,
        "records": [],
        "isolated_unconfirmed_candidates": [],
        "candidate_channel_status": None,
    }


def validate_legal_empty_row(row: Mapping[str, Any], *, schema: str,
                             principal_id: str) -> str | None:
    """Closed predicate; returns the violation name or None.

    Every approved key must match exactly (exact bool, no defaults, no
    partial hit).  The branch holds only in the isolated schema and only
    for the M11 principal, so the same literals in ``public`` are refused.
    """
    if schema != ISOLATED_SCHEMA:
        return "schema"
    if principal_id != LEGAL_EMPTY_PRINCIPAL_ID:
        return "principal_id"
    expected = legal_empty_row()
    for key, want in expected.items():
        if key not in row:
            return f"missing:{key}"
        got = row[key]
        if key in ("contains_same_day_t_cmd_changes", "is_verified_legal_empty"):
            if type(got) is not bool or got is not want:
                return key
        elif key == "cutoff_at":
            if not isinstance(got, datetime) or got.tzinfo is None \
                    or got.utcoffset() is None or got != want:
                return key
        elif key in ("records", "isolated_unconfirmed_candidates"):
            if not isinstance(got, (list, tuple)) or len(got) != 0:
                return key
        elif got != want or type(got) is not type(want):
            return key
    return None


def project_legal_empty_pool(row: Mapping[str, Any], *, schema: str,
                             principal_id: str) -> PinnedPoolSnapshotReadResult:
    """Project a validated legal-empty row; any violation is BLOCKED with
    zero carry-over (legal empty and UNKNOWN empty stay strictly apart)."""
    violation = validate_legal_empty_row(row, schema=schema,
                                         principal_id=principal_id)
    if violation is not None:
        return PinnedPoolSnapshotReadResult(
            read_status=ArtifactStatus.BLOCKED, pool_snapshot_version=None,
            trade_date=None, cutoff_at=None,
            read_semantics=READ_SEMANTICS_PHASE1A, snapshot_as_of_basis=None,
            contains_same_day_t_cmd_changes=None, active_records=(),
            diagnostics=(Diagnostic(
                "M11_POOL_SNAPSHOT_BOUNDARY_VIOLATION",
                f"stage5a legal-empty closed predicate violation: {violation}"),))
    return PinnedPoolSnapshotReadResult(
        read_status=ArtifactStatus.COMPLETE,
        pool_snapshot_version=LEGAL_EMPTY_VERSION, trade_date=TRADE_DATE,
        cutoff_at=CUTOFF_AT, read_semantics=READ_SEMANTICS_PHASE1A,
        snapshot_as_of_basis=LEGAL_EMPTY_BASIS,
        contains_same_day_t_cmd_changes=False, active_records=(),
        diagnostics=())


# ---------------------------------------------------------------------------
# 3. Diagnostics: raw reason -> contract 58 codes (7694194962 item 8)
# ---------------------------------------------------------------------------

_ROWS_MISSING = "M11_M01_ROWS_MISSING_UNKNOWN"
_IDENTITY_HOLD = "M11_ROLE_IDENTITY_UNKNOWN_HOLD"
_RAW_REASON_CODES = {
    "NO_BAR": _ROWS_MISSING,
    "MISSING_ROW": _ROWS_MISSING,
    "CLOSE_MISSING": _ROWS_MISSING,
    "PRE_CLOSE_MISSING": _ROWS_MISSING,
    "PRE_CLOSE_NOT_POSITIVE": _ROWS_MISSING,
    "CALENDAR_OUT_OF_OBSERVABLE_RANGE": "M11_CALENDAR_UNKNOWN",
    "BOARD_CODE_TABLE_OUTSIDE": _IDENTITY_HOLD,
    "BOARD_CODE_TABLE_OUTSIDE_EFFECTIVE_RANGE": _IDENTITY_HOLD,
    "BOARD_SUFFIX_CONFLICT": _IDENTITY_HOLD,
    "BOARD_STOCK_ID_INVALID": _IDENTITY_HOLD,
    "MAIN_BOARD_IDENTITY_UNPROVEN": _IDENTITY_HOLD,
    "ST_NAME_MISSING": _IDENTITY_HOLD,
    "ST_NAME_INGESTED_AFTER_CUTOFF": _IDENTITY_HOLD,
    "ST_CONFLICT_NAME_CHANGE": _IDENTITY_HOLD,
    "ST_CONFLICT_SOURCES": _IDENTITY_HOLD,
    "ST_UNKNOWN_RATIO_UNDECIDABLE": _IDENTITY_HOLD,
    "LIST_DATE_MISSING": _IDENTITY_HOLD,
    "LIST_DATE_AFTER_T": _IDENTITY_HOLD,
    "LISTING_OPEN_DAYS_MISSING": _IDENTITY_HOLD,
    "LISTING_DAY_UNDECIDABLE": _IDENTITY_HOLD,
    "LISTING_UNKNOWN": _IDENTITY_HOLD,
    "BROKEN_BOARD_SOURCE_MISMATCH": "M11_M01_FACT_CONTRADICTION_BLOCKED",
    "STREAK_COVERAGE_EXHAUSTED_2025-09-01": "M11_CALENDAR_UNKNOWN",
}
assert set(_RAW_REASON_CODES.values()) <= M11_CONTRACT_DIAGNOSTIC_CODES


def m11_diagnostic(raw_reason: str, stock_id: str, *, detail: str = "") -> Diagnostic:
    """One contract diagnostic; the raw reason always survives in message."""
    if raw_reason.startswith("NOT_APPLICABLE"):
        code, message = _ROWS_MISSING, raw_reason
    elif raw_reason in _RAW_REASON_CODES:
        code, message = _RAW_REASON_CODES[raw_reason], raw_reason
    else:
        raise ValueError(f"unmapped raw DF-07 reason {raw_reason!r}; "
                         "register it instead of guessing a contract code")
    if detail:
        message = f"{message} {detail}"
    return Diagnostic(code=code, message=message, field="stock_id",
                      key=(stock_id,))


def merge_diagnostics(*groups: Sequence[Diagnostic]) -> tuple[Diagnostic, ...]:
    """Deduplicate (key, code, message) and sort deterministically."""
    seen: dict[tuple[Any, ...], Diagnostic] = {}
    for group in groups:
        for d in group:
            seen.setdefault((d.key, d.code, d.message, d.field), d)
    return tuple(sorted(seen.values(),
                        key=lambda d: (str(d.key), d.code, d.message)))


# ---------------------------------------------------------------------------
# 4. Universe split and stock-set hash (7694194962 items 5-6)
# ---------------------------------------------------------------------------

def stock_set_sha256(stock_ids: Sequence[str]) -> str:
    """Ascending ids, single LF join, UTF-8, no trailing LF."""
    return hashlib.sha256("\n".join(sorted(stock_ids)).encode("utf-8")).hexdigest()


def split_df07_universe(snapshot: Df07LimitFactsSnapshot
                        ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """(SSE .SH, SZSE .SZ, BSE .BJ) ascending; anything else fails closed.

    SZSE/BSE are out of scope and disclosed by count+hash, never silently
    dropped and never per-item BLOCKED.
    """
    buckets: dict[str, list[str]] = {".SH": [], ".SZ": [], ".BJ": []}
    for row in snapshot.rows:
        suffix = row.stock_id[6:] if len(row.stock_id) == 9 else ""
        if suffix not in buckets:
            raise ValueError(f"DF-07 universe stock_id {row.stock_id!r} has "
                             "no approved suffix; whole batch refused")
        buckets[suffix].append(row.stock_id)
    return tuple(tuple(sorted(buckets[s])) for s in (".SH", ".SZ", ".BJ"))  # type: ignore[return-value]


def require_sse_universe(stock_ids: Sequence[str]) -> None:
    """Assembly guard: any non-.SH id blocks the whole batch."""
    bad = [s for s in stock_ids if not (len(s) == 9 and s.endswith(".SH"))]
    if bad:
        raise ValueError(f"non-.SH ids in SSE-only universe: {bad[:5]!r}")


def cap_publish_eligibility(eligibility: PublishEligibility) -> PublishEligibility:
    """SSE-only ceiling: never PUBLISHABLE; WITHHELD stays WITHHELD."""
    if eligibility is PublishEligibility.PUBLISHABLE:
        return PublishEligibility.PUBLISHABLE_WITH_LIMITS
    return eligibility


AP_R18F_GATE_EFFECTIVE_DATE = date(2026, 12, 4)
AP_R18F_RETROACTIVITY_DISCLOSURE = (
    "AP-R18(f) category/low-price gates effective 2026-12-04; "
    "retroactively applied with gates to 2026-12-03 internal sample; "
    "internal replay only; historical qualification not rewritten and "
    "2026-12-03 formal qualification not claimed constrained; "
    "no exemption; no extension beyond this package or to formal chain")
C_GATE_APPLIED = False
SSE_ONLY_LIMITATIONS = (
    "CURRENT_READ_NOT_PIT", "SSE_ONLY", "MARKET_DF07_AVAILABLE_SSE_RESTRICTED",
    "SZSE_BLOCKED_NOT_EVALUATED", "BSE_NOT_EVALUATED", "C_GATE_NOT_APPLIED",
    "HALT_UNPROVEN", "LEGAL_EMPTY_INTERNAL_BASELINE", "THEME_UNATTRIBUTED",
    "NOT_IN_REPORT", "FORMAL_CHAIN_NOT_ENABLED",
    AP_R18F_RETROACTIVITY_DISCLOSURE,
    CODE_TABLE_DATE_DISCLOSURE,
)
# Same literals, not paraphrases, for evidence and the completion report.
STAGE5A_M11_EVIDENCE_DISCLOSURES = (
    AP_R18F_RETROACTIVITY_DISCLOSURE, CODE_TABLE_DATE_DISCLOSURE)


# ---------------------------------------------------------------------------
# 5. Multi-day DF-07 adaptation (appendix V-VII; 7694194962 items 8-11)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Df07Day:
    trade_date: date
    snapshot_status: str                    # COMPLETE / BLOCKED / FAILED
    row: Df07LimitFactRow | None            # this stock's row, if present


def df07_window_status(days: Sequence[Df07Day]) -> ArtifactStatus | None:
    """7-day window batch propagation: BLOCKED/FAILED whole batch.

    Returns None when the含 T 7 open days are all COMPLETE.  Failures
    outside the window only make affected stocks UNKNOWN (per-stock path).
    """
    window = days[:7]
    if len(window) < 7:
        return ArtifactStatus.BLOCKED
    if any(d.snapshot_status == "FAILED" for d in window):
        return ArtifactStatus.FAILED
    if any(d.snapshot_status != "COMPLETE" for d in window):
        return ArtifactStatus.BLOCKED
    return None


def _day_state(day: Df07Day, *, board: SecurityBoard | None,
               list_date: date | None) -> tuple[str, tuple[str, ...]]:
    """LU / NON / NA / PRE_LISTING / UNKNOWN plus raw reasons."""
    if day.snapshot_status != "COMPLETE":
        return "UNKNOWN", ("MISSING_ROW",)
    row = day.row
    if row is None:
        if list_date is not None and day.trade_date < list_date:
            return "PRE_LISTING", ("MISSING_ROW",)  # terminator, still unknown
        return "UNKNOWN", ("MISSING_ROW",)
    if row.status == "LIMIT_UP":
        return "LU", tuple(row.reason_codes)
    if row.status in ("NORMAL", "LIMIT_DOWN"):
        return "NON", tuple(row.reason_codes)
    if row.status == "NOT_APPLICABLE":
        # NA only when board and listing date are both proven (appendix V.3)
        if board is not None and row.list_date is not None:
            return "NA", (f"NOT_APPLICABLE: new-listing no-limit period "
                          f"{day.trade_date.isoformat()} board={board.value} "
                          f"list_date={row.list_date.isoformat()}",)
        return "UNKNOWN", ("LISTING_UNKNOWN",)
    return "UNKNOWN", tuple(row.reason_codes) or ("MISSING_ROW",)


def adapt_stock_facts(stock_id: str, days: Sequence[Df07Day], *,
                      df07_evidence_refs: tuple[str, ...] = (),
                      board_and_st_regime_ref: str | None = None,
                      table: Sequence[BoardCodeTableRow] = APPROVED_CODE_TABLE_ROWS,
                      broken_board: tuple[TriStateEval, Diagnostic | None] | None = None,
                      calendar_exhausted: bool = False,
                      ) -> M01StockAdmissionFactView:
    """One stock from descending open days (days[0] is T, at least 7).

    Streak is exact or the whole DF-07 fact is UNKNOWN (no lower-bound
    streak); 6/7-day counts are known-limit-up lower bounds with an unknown
    flag, kept when T/T-1 are judgable even if an earlier unknown voids the
    streak (7694194962 item 9), and None when T or T-1 is not judgable.
    Caller must keep fetching earlier open days while a chain is open;
    running out above the calendar bound is a caller error, not a fact.
    """
    if len(days) < 7 or [d.trade_date for d in days] != sorted(
            (d.trade_date for d in days), reverse=True):
        raise ValueError("days must be at least 7 descending SSE open days")
    board, board_reason = classify_sse_board(
        stock_id, table, trade_date=days[0].trade_date)
    t_row = days[0].row
    list_date = t_row.list_date if t_row is not None else None
    states = [_day_state(d, board=board, list_date=list_date) for d in days]
    diagnostics: list[Diagnostic] = []
    if board_reason:
        diagnostics.append(m11_diagnostic(board_reason, stock_id))
    for day, (state, reasons) in zip(days, states):
        if state in ("UNKNOWN", "NA", "PRE_LISTING"):
            diagnostics.extend(
                m11_diagnostic(r, stock_id, detail=day.trade_date.isoformat())
                for r in reasons)

    def judgable(state: str) -> bool:
        return state in ("LU", "NON", "NA")

    t_state, prev_state = states[0][0], states[1][0]
    df07_status = ArtifactStatus.UNKNOWN
    is_t = is_prev = None
    streak: int | None = None
    counts: tuple[int | None, bool | None, int | None] = (None, None, None)
    # T itself NA (new listing) or unknown, or T-1 unknown: not judgable.
    if t_state in ("LU", "NON") and judgable(prev_state):
        def lower(n: int) -> int:
            return sum(s == "LU" for s, _ in states[:n])
        has_unknown = any(s in ("UNKNOWN", "PRE_LISTING") for s, _ in states[:6])
        counts = (lower(6), has_unknown, lower(7))
        if not has_unknown and counts[2] not in (counts[0], counts[0] + 1):
            raise ValueError(f"6/7-day cross-window contradiction for {stock_id}")
        is_t, is_prev = t_state == "LU", prev_state == "LU"
        if t_state == "NON":
            streak = 0
        elif prev_state in ("NON", "NA"):
            streak = 1
        else:
            run = 0
            for index, (state, _) in enumerate(states):
                if state == "LU":
                    run += 1
                    continue
                if state in ("NON", "NA", "PRE_LISTING"):
                    streak = run
                break
            else:
                if not calendar_exhausted \
                        and days[-1].trade_date > CALENDAR_OBSERVABLE_FROM:
                    raise ValueError(
                        f"streak chain for {stock_id} still open at "
                        f"{days[-1].trade_date}; fetch earlier open days")
                diagnostics.append(m11_diagnostic(
                    "STREAK_COVERAGE_EXHAUSTED_2025-09-01", stock_id))
        if streak is not None:
            df07_status = ArtifactStatus.COMPLETE
        else:
            is_t = is_prev = None  # UNKNOWN fact carries no consumable bools

    broken_status = broken_board[0] if broken_board is not None else None
    if broken_board is not None and broken_board[1] is not None:
        diagnostics.append(broken_board[1])
        if "BROKEN_BOARD_SOURCE_MISMATCH" in broken_board[1].message:
            # Appendix VI.4: source contradiction makes this stock UNKNOWN,
            # never a whole-batch BLOCKED and never a picked source.
            df07_status = ArtifactStatus.UNKNOWN
            is_t = is_prev = streak = None
            counts = (None, None, None)
    is_st = t_row.is_st if t_row is not None else None
    if t_row is not None and is_st is None and not any(
            "ST_" in d.message for d in diagnostics):
        diagnostics.append(m11_diagnostic("ST_NAME_MISSING", stock_id))
    attr_complete = board is not None and type(is_st) is bool
    close = t_row.close if t_row is not None and t_row.has_bar else None
    price_ok = isinstance(close, Decimal) and close.is_finite() and close > 0
    return M01StockAdmissionFactView(
        stock_id=stock_id,
        m01_fact_status=(ArtifactStatus.COMPLETE if df07_status is ArtifactStatus.COMPLETE
                         and attr_complete and price_ok else ArtifactStatus.PARTIAL),
        security_attr_status=(ArtifactStatus.COMPLETE if attr_complete
                              else ArtifactStatus.UNKNOWN),
        board=board if attr_complete else None,
        is_st=is_st if attr_complete else None,
        halt_status=None,  # no authoritative halt source; never inferred
        price_daily_status=(ArtifactStatus.COMPLETE if price_ok
                            else ArtifactStatus.UNKNOWN),
        unadjusted_close_price=format(close, "f") if price_ok else None,
        df07_limit_status=df07_status,
        is_limit_up_t=is_t, is_limit_up_t_minus_1=is_prev, streak_days=streak,
        lu_count_6d=counts[0], lu_window_6d_has_unknown=counts[1],
        lu_count_7d=counts[2],
        broken_board_status=broken_status,
        board_and_st_regime_ref=board_and_st_regime_ref,
        attr_evidence_ref=board_and_st_regime_ref,
        df07_evidence_refs=tuple(sorted(set(df07_evidence_refs))),
        original_theme_attribution_ref=None,
        diagnostics=merge_diagnostics(diagnostics),
    )


# ---------------------------------------------------------------------------
# 6. Registration / whitelist inventory for the shared close-out (not applied)
# ---------------------------------------------------------------------------

M11_ARTIFACT_KIND = "INDEPENDENT_TWO_BOARD_OBSERVATION"
M11_DIGEST_ROUTE = ("M11", "M11-DIGEST-v1", M11_ARTIFACT_KIND)  # never kind=None
M11_SUBJECT_REF = "market:m11_independent_two_board_observation_sse"
M11_TARGET_SCOPE_KEY = "SSE"
M11_RULE_VERSION = "M11-v0.1.2"
M11_TYPED_JSON_NEW_CLASSES = tuple(
    ("core.contracts.m11", name) for name in (
        "ComponentStatusRecord", "E2SummaryCounts",
        "FormalPoolBoundaryDeclaration", "HardGateAudit", "HardGateOutcome",
        "HistoricalObservationStatus", "IndependentTwoBoardObservationItem",
        "IndependentTwoBoardObservationResult", "M11EntryKind", "M11StageId",
        "ObservationDisposition", "ObservationQualificationLayer",
        "QualificationDomainType", "QualificationKey", "SecurityBoard",
        "TwoBoardFactLayer", "TwoBoardFactStatus"))
M11_TYPED_JSON_EXISTING_CLASSES = (
    ("core.contracts.m01", "Diagnostic"),
    ("core.contracts.m05", "ArtifactStatus"),
    ("core.contracts.m05", "PublishEligibility"),
)


# ---------------------------------------------------------------------------
# 7. DF-07 / scope / E2 positive assembly (one read-only transaction)
# ---------------------------------------------------------------------------

PURPOSE = "E2E_STAGE5A_20261203_INTERNAL"
SOURCE_DSN = "dbname=stock_data_test host=127.0.0.1 port=5432"


class Stage5aM11Blocked(RuntimeError):
    """Whole-batch fail-closed state; never downgraded to a partial run."""


def universe_scope_preimage(*, trade_date: date, df07_content_hash: str,
                            sse: Sequence[str], szse: Sequence[str],
                            bse: Sequence[str], code_table: str,
                            calendar_basis: str) -> str:
    """7694194962 item 5: JCS object with exactly the eight approved keys."""
    return json.dumps({
        "trade_date": trade_date.isoformat(), "sse_only": True,
        "df07_content_hash": df07_content_hash,
        "sse_set_sha256": stock_set_sha256(sse),
        "szse_excluded_set_sha256": stock_set_sha256(szse),
        "bse_excluded_set_sha256": stock_set_sha256(bse),
        "code_table_ref": code_table, "calendar_basis": calendar_basis},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def make_universe_scope_ref(**kwargs: Any) -> str:
    digest = hashlib.sha256(
        universe_scope_preimage(**kwargs).encode("utf-8")).hexdigest()
    return f"m11-e2-sse-scope-v1:{digest}"


def _broken_board(stock_id: str, t_row: Df07LimitFactRow | None,
                  high_row: Any | None,
                  board: SecurityBoard | None,
                  ) -> tuple[TriStateEval, Diagnostic | None]:
    """Same-source high vs the DF-07 board/ST regime limit price."""
    if t_row is None or not t_row.has_bar or board is None \
            or t_row.status == "NOT_APPLICABLE" or t_row.close is None \
            or t_row.pre_close is None or t_row.pre_close <= 0:
        return TriStateEval.UNKNOWN, None
    if high_row is None or high_row.high is None:
        return TriStateEval.UNKNOWN, None
    if high_row.close != t_row.close:
        return TriStateEval.UNKNOWN, m11_diagnostic(
            "BROKEN_BOARD_SOURCE_MISMATCH", stock_id,
            detail=f"df07_close={t_row.close} high_row_close={high_row.close} "
                   f"source={high_row.source_name}")
    ratio = df07_limit_ratio(
        Board.STAR if board is SecurityBoard.STAR_688 else Board.MAIN,
        t_row.is_st, t_row.trade_date)
    if ratio is None:
        return TriStateEval.UNKNOWN, None
    up, _down = df07_price_limits(t_row.pre_close, ratio)
    return (TriStateEval.TRUE if high_row.high >= up and t_row.close < up
            else TriStateEval.FALSE), None


@dataclass(frozen=True)
class Stage5aM11Run:
    artifact: Any
    request: IndependentTwoBoardObservationRequest
    facts: tuple[M01StockAdmissionFactView, ...]
    snapshots: tuple[Df07LimitFactsSnapshot, ...]   # descending, T first
    sse: tuple[str, ...]
    szse: tuple[str, ...]
    bse: tuple[str, ...]
    code_table_ref: str
    scope_preimage: str
    high_rows: tuple[Any, ...]
    calendar_open_days: tuple[date, ...]

    @property
    def evidence_refs(self) -> tuple[str, ...]:
        return tuple(sorted({
            self.code_table_ref,
            f"legal-empty:{LEGAL_EMPTY_VERSION}",
            f"internal-source:{LEGAL_EMPTY_SOURCE}",
            f"szse-excluded:{len(self.szse)}:{stock_set_sha256(self.szse)}",
            f"bse-excluded:{len(self.bse)}:{stock_set_sha256(self.bse)}",
            *(f"m01:df07:{s.trade_date.isoformat()}:{s.content_hash}"
              for s in self.snapshots if s.content_hash),
        }))

    def save_binding(self) -> dict[str, Any]:
        """Exact M11-side save literals for the shared M12 close-out.

        DF-07/table/legal-empty references are evidence, never dressed up as
        M12 pinned refs; edges stay empty and study_version is the engine's
        derived value only.
        """
        return {
            "producer": "M11", "artifact_kind": M11_ARTIFACT_KIND,
            "digest_route": M11_DIGEST_ROUTE,
            "subject_ref": M11_SUBJECT_REF,
            "target_scope_key": M11_TARGET_SCOPE_KEY,
            "scope_version": self.artifact.universe_scope_ref,
            "rule_version": M11_RULE_VERSION,
            "natural_version_key": self.artifact.study_version,
            "study_version": self.artifact.study_version,
            "asset_category": "RW", "authority": "CORE_AUTHORITATIVE",
            "research_category": "CORE_AUTHORITATIVE_RESEARCH",
            "upstream_pinned_refs": (), "handover_edges": (),
            "evidence_refs": self.evidence_refs,
            "evidence_disclosures": STAGE5A_M11_EVIDENCE_DISCLOSURES,
            "limitations": SSE_ONLY_LIMITATIONS,
            "code_table_ref": self.code_table_ref,
            "legal_empty_version": LEGAL_EMPTY_VERSION,
            "principal_id": "M11", "schema": ISOLATED_SCHEMA,
            "trade_date": TRADE_DATE.isoformat(),
            "cutoff_at": "2026-12-03T23:59:59+08:00",
            "read_semantics": READ_SEMANTICS_PHASE1A,
        }


def run_stage5a_m11(*, run_id: str, m01: Any | None = None) -> Stage5aM11Run:
    """Real 2026-12-03 SSE E2 evaluation; reads 5432 only, writes nothing."""
    if m01 is None:
        from source_adapters.market.m01_postgres import (
            PostgresM01Adapter, psycopg2_connection_factory)
        m01 = PostgresM01Adapter(psycopg2_connection_factory(SOURCE_DSN),
                                 allowed_all_purposes={PURPOSE})
    from source_adapters.market.m01_postgres import (
        BoardCodeTableBinding, BoardCodeTableEntry)
    table_ref = code_table_ref()
    binding = BoardCodeTableBinding(table_ref, tuple(
        BoardCodeTableEntry(r.exchange, r.suffix, r.prefix3, r.board.value,
                            r.effective_from, r.effective_to)  # type: ignore[arg-type]
        for r in APPROVED_CODE_TABLE_ROWS))

    with m01.read_only_transaction() as connection:
        calendar = m01.read_calendar(
            exchange="SSE", start_date=CALENDAR_OBSERVABLE_FROM,
            end_date=TRADE_DATE, purpose=PURPOSE, connection=connection)
        open_days = tuple(sorted(
            (r.trade_date for r in calendar.rows if r.is_open), reverse=True))
        if not open_days or open_days[0] != TRADE_DATE or len(open_days) < 7:
            raise Stage5aM11Blocked(
                f"SSE calendar does not supply T plus 6 open days: "
                f"quality={calendar.quality} days={open_days[:8]}")
        snapshots: list[Df07LimitFactsSnapshot] = []

        def fetch(day: date) -> Df07LimitFactsSnapshot:
            snap = m01.read_df07_limit_facts(
                trade_date=day, purpose=PURPOSE, connection=connection,
                board_code_table=binding)
            if snap.trade_date != day:
                raise Stage5aM11Blocked(f"DF-07 echo mismatch for {day}")
            snapshots.append(snap)
            return snap

        for day in open_days[:7]:
            fetch(day)
        window = df07_window_status(tuple(
            Df07Day(s.trade_date, s.status, None) for s in snapshots))
        if window is not None:
            raise Stage5aM11Blocked(
                f"7-day DF-07 window {window.value}: "
                f"{[(s.trade_date.isoformat(), s.status) for s in snapshots]}")
        if any(s.content_hash is None for s in snapshots) or len(
                {s.calendar_basis for s in snapshots}) != 1:
            raise Stage5aM11Blocked("DF-07 hash/calendar_basis binding missing")
        sse, szse, bse = split_df07_universe(snapshots[0])
        require_sse_universe(sse)

        def rows_by_day() -> list[dict[str, Df07LimitFactRow]]:
            return [{r.stock_id: r for r in s.rows} for s in snapshots]

        # Keep fetching earlier open days while any SSE chain is still open.
        while len(snapshots) < len(open_days):
            by_day = rows_by_day()
            if not any(all((by_day[i].get(sid) is not None
                            and by_day[i][sid].status == "LIMIT_UP")
                           for i in range(len(snapshots))) for sid in sse):
                break
            fetch(open_days[len(snapshots)])
        high_rows = m01.read_df07_high_rows(
            trade_date=TRADE_DATE, purpose=PURPOSE, connection=connection)

    by_day = rows_by_day()
    highs = {r.stock_id: r for r in high_rows}
    facts = []
    for stock_id in sse:
        all_days = tuple(Df07Day(s.trade_date, s.status, by_day[i].get(stock_id))
                         for i, s in enumerate(snapshots))
        board, _reason = classify_sse_board(stock_id, trade_date=TRADE_DATE)
        list_date = all_days[0].row.list_date if all_days[0].row else None
        states = [_day_state(d, board=board, list_date=list_date)[0]
                  for d in all_days]
        consumed = 7
        while consumed < len(all_days) and all(
                state == "LU" for state in states[:consumed]):
            consumed += 1
        days = all_days[:consumed]
        facts.append(adapt_stock_facts(
            stock_id, days,
            df07_evidence_refs=tuple(
                f"m01:df07:{s.trade_date.isoformat()}:{s.content_hash}"
                for s in snapshots[:consumed] if s.content_hash),
            board_and_st_regime_ref=table_ref,
            broken_board=_broken_board(
                stock_id, all_days[0].row, highs.get(stock_id), board),
            calendar_exhausted=len(snapshots) >= len(open_days)))
    facts_t = tuple(facts)
    scope_kwargs = dict(
        trade_date=TRADE_DATE, df07_content_hash=snapshots[0].content_hash,
        sse=sse, szse=szse, bse=bse, code_table=table_ref,
        calendar_basis=snapshots[0].calendar_basis)
    request = IndependentTwoBoardObservationRequest(
        trade_date=TRADE_DATE, cutoff_at=CUTOFF_AT, run_id=run_id,
        purpose=PURPOSE, observation_pool_snapshot_version=LEGAL_EMPTY_VERSION,
        universe_scope_ref=make_universe_scope_ref(**scope_kwargs),
        universe_stock_ids=sse, rule_version=M11_RULE_VERSION,
        study_version=None, persist_to_m12=False)
    batch = M01StockBatchReadResult(
        read_status=(ArtifactStatus.COMPLETE if all(
            f.m01_fact_status is ArtifactStatus.COMPLETE for f in facts_t)
            else ArtifactStatus.PARTIAL),
        trade_date=TRADE_DATE, read_semantics=READ_SEMANTICS_PHASE1A,
        market_df07_available=True,  # restricted SSE-only meaning, see docstring
        stock_facts=facts_t,
        diagnostics=merge_diagnostics(*(f.diagnostics for f in facts_t)))
    output = evaluate_independent_two_board_observation(
        request,
        calendar=CalendarDayView(
            ArtifactStatus.COMPLETE, "SSE", TRADE_DATE, True, open_days[1]),
        pool_snapshot=project_legal_empty_pool(
            legal_empty_row(), schema=ISOLATED_SCHEMA, principal_id="M11"),
        stock_batch=batch)
    if output.artifact is None:
        raise Stage5aM11Blocked(
            f"E2 early {output.job_status}: {output.handover_diagnostics}")
    artifact = replace(
        output.artifact,
        diagnostics=merge_diagnostics(output.artifact.diagnostics,
                                      batch.diagnostics),
        digest_publish_eligibility=cap_publish_eligibility(
            output.artifact.digest_publish_eligibility),
        content_digest="")
    artifact = replace(artifact, content_digest=compute_content_digest(artifact))
    return Stage5aM11Run(
        artifact, request, facts_t, tuple(snapshots), sse, szse, bse,
        table_ref, universe_scope_preimage(**scope_kwargs), tuple(high_rows),
        open_days)
